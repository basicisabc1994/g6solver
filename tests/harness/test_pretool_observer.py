# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""The documented native tools are observed; no hook protocol denies a call."""
import dataclasses

import pytest

from g6.harness import completion_hook as hook
from g6.harness import protected_inventory as protection
from g6.self_training.merge_gate import ProtectedSet
from tests.harness.test_hook_frame import wired, memory_writer, typed  # noqa: F401


def test_pretool_entry_is_observe_only_and_registered_nowhere():
    assert "pretool" in hook.HOOKS
    assert hook.HOOKS["pretool"]({}) == {}


def test_typed_schema_is_closed_to_documented_claude_tools():
    assert hook._typed_tool({"tool_name": "Write", "tool_input": {"file_path": "task.py", "content": "x"}}) == (
        "write", ("task.py",))
    assert hook._typed_tool({"tool_name": "Write", "tool_input": {"path": "task.py"}}) == ("other", ())
    assert hook._typed_tool({"tool_name": "Write", "tool_input": {
        "file_path": "task.py", "content": "x", "destinations": ["elsewhere"]}}) == ("other", ())
    assert hook._typed_tool({"tool_name": "Bash", "tool_input": {"command": "rm g6/core/stop.py"}}) == ("shell", ())


@pytest.mark.parametrize("stage", ["pre", "post"])
@pytest.mark.parametrize("tool,path,decision,operation", [
    ("Bash", None, "unresolved_tool", "shell"),
    ("made_up", "g6/pinned.py", "unresolved_tool", "other"),
    ("Write", "task.py", "allow", "write"),
    ("Edit", "g6/pinned.py", "deny_protected", "edit"),
])
def test_native_tool_classification_never_denies(wired, monkeypatch, stage, tool, path, decision, operation):
    frame, events, _, _, event = wired
    inventory = protection.ProtectedInventory(frame.repo, ProtectedSet(("g6/*",), ("g6/pinned.py",), complete=True), (),
                                               "outside", ("g6/pinned.py",), "complete")
    monkeypatch.setattr(frame, "tool_inventory", lambda: inventory, raising=False)
    monkeypatch.setattr(protection, "resolve_destination", lambda root, raw: protection.Destination(
        root, raw.relative_to(root).as_posix(), "plain"))
    given = {"file_path": path, "content": "new"} if tool == "Write" else {
        "file_path": path, "old_string": "old", "new_string": "new"}
    payload = dict(event, tool_name=tool, tool_input=given, tool_use_id="host-id")
    result = hook.HOOKS["pretool"](payload) if stage == "pre" else hook.on_tool(payload)
    assert result == {}, "No permissionDecision, decision, or invented denial field may escape"
    seen = typed(events, "protected_tool")[-1].data
    assert (seen["decision"], seen["operation"], seen["stage"], seen["protocol"]) == (
        decision, operation, stage, "unverified")


@pytest.mark.parametrize("change,kind", [("add", "addition"), ("delete", "deletion"), ("mode", "mode"),
                                        ("rename", "path"), ("link", "path"), ("case", "path")])
def test_manifest_comparison_keeps_all_protected_changes(change, kind):
    entry = protection.ManifestEntry("g6/a.py", 33188, 1, "a" * 64)
    before = protection.ProtectedManifest("b" * 64, (entry,), "complete", ())
    after = dataclasses.replace(before, **{
        "add": dict(entries=(entry, dataclasses.replace(entry, path="g6/b.py"))),
        "delete": dict(entries=()), "mode": dict(entries=(dataclasses.replace(entry, mode=33060),)),
        "rename": dict(entries=(dataclasses.replace(entry, path="g6/b.py"),)),
        "link": dict(status="partial", unsafe=("c" * 64,)),
        "case": dict(entries=(dataclasses.replace(entry, path="g6/A.py"),)),
    }[change])
    assert kind in protection.compare_manifests(before, after).kinds
