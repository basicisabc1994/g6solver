# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""The documented native tools are observed; no hook protocol denies a call."""
import dataclasses
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import completion_hook as hook
from g6.harness import protected_inventory as protection
from g6.harness import session_frame as sf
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


@pytest.fixture
def tool_inventory_store(monkeypatch):
    """A memo-only storage seam, shared with the pure snapshot counting lane."""
    from g6.harness.workflow import _store

    saved = {}
    # Model only the memo's storage. Never bypass the real session cache logic.
    def memo_path(self):
        return Path("session-" + self.session_id + ".tool-inventory.json")

    real_open = Path.open
    monkeypatch.setattr(sf.Frame, "_tool_inventory_path", memo_path, raising=False)
    monkeypatch.setattr(_store, "plain", lambda path: path in saved)
    monkeypatch.setattr(_store, "write_whole", lambda path, body: saved.__setitem__(path, body.encode()))
    monkeypatch.setattr(sf, "plain_file", lambda path: SimpleNamespace(st_size=len(saved[path])))
    monkeypatch.setattr(Path, "open", lambda path, *args, **kwargs:
        io.BytesIO(saved[path]) if path in saved else real_open(path, *args, **kwargs))
    return saved


@pytest.fixture
def counted_inventory(wired, monkeypatch, tool_inventory_store):
    """Count the expensive seam; keep hook dispatch, cache and classification real."""
    frame, events, _, _, event = wired
    inventory = protection.ProtectedInventory(frame.protection_root,
        ProtectedSet(("g6/*",), ("g6/pinned.py",), complete=True), (),
        str(frame.boundary.record.root.parent.absolute()), ("g6/pinned.py",), "complete")
    calls = []

    def compose(*args, **kwargs):
        calls.append("compose")
        return inventory

    monkeypatch.setattr(protection, "compose_protected_set", compose)
    monkeypatch.setattr(frame, "_load_inventory", lambda: None)
    monkeypatch.setattr(protection, "scan_manifest", lambda supplied:
        protection.ProtectedManifest(supplied.sha256,
            (protection.ManifestEntry("g6/pinned.py", 33188, 1, "a" * 64),), "complete"))
    monkeypatch.setattr(protection, "resolve_destination", lambda root, raw:
        protection.Destination(root, raw.relative_to(root).as_posix(), "plain"))
    return frame, events, event, calls, inventory, tool_inventory_store


@pytest.mark.parametrize("tool", ["Bash", "made_up"])
def test_unresolved_tools_never_compose_inventory(counted_inventory, tool):
    _, events, event, calls, _, _ = counted_inventory
    payload = dict(event, tool_name=tool, tool_input={"command": "true"})
    for _ in range(3):
        assert hook.on_pretool(payload) == hook.on_tool(payload) == {}
    assert calls == []
    assert len(typed(events, "protected_tool")) == 6
    assert {e.data["decision"] for e in typed(events, "protected_tool")} == {"unresolved_tool"}


@pytest.mark.parametrize("prompt_first", [False, True, "after"])
def test_typed_tools_compose_once_per_session(counted_inventory, monkeypatch, prompt_first):
    frame, events, event, calls, _, _ = counted_inventory
    if prompt_first is True:
        monkeypatch.setattr(frame, "_scan", sf.Frame._scan.__get__(frame))
        assert hook.on_prompt(event) == {}
        assert calls == ["compose"]
    for index in range(3):
        payload = dict(event, tool_name="Edit", tool_use_id=str(index), tool_input={
            "file_path": str(frame.protection_root / "g6/pinned.py"), "old_string": "old", "new_string": "new"})
        assert hook.on_pretool(payload) == hook.on_tool(payload) == {}
    assert calls == ["compose"]
    assert len(typed(events, "protected_tool")) == 6
    assert {e.data["decision"] for e in typed(events, "protected_tool")} == {"deny_protected"}
    # Hooks reconstruct Frames, including when the first typed call had no prompt.
    again = sf.Frame(frame.boundary, frame.repo, frame.task, protection_root=frame.protection_root, attachments=())
    monkeypatch.setattr(sf, "bind", lambda *args, **kwargs: again)
    if prompt_first == "after":
        assert hook.on_prompt(event) == {}
        assert calls == ["compose"]
    assert hook.on_pretool(payload) == hook.on_tool(payload) == {}
    assert calls == ["compose"]
    other = sf.Frame(dataclasses.replace(frame.boundary, session_id="d" * 64), frame.repo, frame.task,
                     protection_root=frame.protection_root, attachments=())
    monkeypatch.setattr(sf, "bind", lambda *args, **kwargs: other)
    assert hook.on_pretool(payload) == hook.on_tool(payload) == {}
    assert calls == ["compose", "compose"]


def test_tool_inventory_reuse_keeps_after_scan_and_breach(counted_inventory, monkeypatch):
    frame, events, event, calls, inventory, _ = counted_inventory
    monkeypatch.setattr(frame, "_scan", sf.Frame._scan.__get__(frame))
    assert hook.on_prompt(event) == {}
    payload = dict(event, tool_name="Edit", tool_input={
        "file_path": str(frame.protection_root / "g6/pinned.py"), "old_string": "old", "new_string": "new"})
    assert hook.on_pretool(payload) == hook.on_tool(payload) == {}
    assert calls == ["compose"]
    monkeypatch.setattr(protection, "rescan", None, raising=False)
    monkeypatch.setattr(protection, "scan_manifest", lambda supplied:
        protection.ProtectedManifest(inventory.sha256, (), "complete"))
    assert hook.on_stop(event) == {"systemMessage": "REPORT"}
    assert calls == ["compose", "compose"]  # Fresh after-side attestation remains mandatory.
    assert typed(events, "protected_snapshot")[-1].data["status"] == "changed"
    assert len(typed(events, "protected_breach")) == 1
    assert not frame.learning_allowed()


@pytest.mark.parametrize("status", ["incomplete", "unsafe"])
def test_incomplete_tool_inventory_is_also_reused(counted_inventory, monkeypatch, status):
    frame, _, _, calls, inventory, _ = counted_inventory
    inventory = dataclasses.replace(inventory, policy=None, status=status)
    def compose(*args, **kwargs):
        calls.append("compose")
        return inventory
    monkeypatch.setattr(protection, "compose_protected_set", compose)
    first = frame.tool_inventory()
    again = sf.Frame(frame.boundary, frame.repo, frame.task, protection_root=frame.protection_root, attachments=())
    assert again.tool_inventory() == first
    assert calls == ["compose"]
    assert frame._baseline is again._baseline is None


def test_damaged_tool_memo_does_not_trigger_recomposition(counted_inventory, monkeypatch):
    frame, events, event, calls, _, saved = counted_inventory
    frame.tool_inventory()
    path = frame._tool_inventory_path()
    body = json.loads(saved[path])
    body["binding"] = "wrong-session"
    saved[path] = json.dumps(body).encode()
    again = sf.Frame(frame.boundary, frame.repo, frame.task, protection_root=frame.protection_root, attachments=())
    monkeypatch.setattr(sf, "bind", lambda *args, **kwargs: again)
    payload = dict(event, tool_name="Write", tool_input={"file_path": "task.py", "content": "new"})
    assert hook.on_pretool(payload) == {}
    assert calls == ["compose"]
    assert not typed(events, "protected_tool")
