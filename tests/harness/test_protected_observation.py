# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""W4 (3,4): pure typed decisions and nonfatal typed observations."""
import dataclasses

import pytest

from g6.harness import protected_observation  # noqa: F401
from tests.harness.w4_kit import boundary, installation, typed_events  # noqa: F401


def fixture(root):
    from g6.harness.protected_inventory import compose_protected_set
    return compose_protected_set(root, attachments=("runtime/bounds.json",))


@pytest.mark.parametrize("operation,paths,decision", [
    ("shell", (), "unresolved_tool"), ("other", (), "unresolved_tool"),
    ("edit", ("task.py",), "allow"), ("write", ("g6/pinned.py",), "deny_protected"),
    ("write", ("../escape",), "deny_unsafe_path"), ("read", ("g6/pinned.py",), "allow"),
    ("rename", ("g6/pinned.py", "task.py"), "deny_protected"),
    ("rename", ("task.py", "g6/new_gate.py"), "deny_protected"),
    ("rename", ("task.py",), "unresolved_tool"), ("write", (), "unresolved_tool"),
])
def test_typed_destinations_are_classified_without_shell_parsing(installation, operation, paths, decision):
    """A blanket deny, shell allow, or changed protocol literal fails this."""
    from g6.harness.protected_inventory import resolve_destination
    from g6.harness.protected_observation import classify_tool
    destinations = tuple(resolve_destination(installation, p) for p in paths)
    got = classify_tool(fixture(installation), operation, destinations, tool_event_id="a" * 64)
    assert got.decision == decision
    assert got.data["protocol"] == "unverified"
    assert "safe" not in got.data.values()


def test_incomplete_set_is_observe_only_for_otherwise_permitted_edit(installation):
    """An incomplete policy cannot certify a permitted destination."""
    from g6.harness.protected_inventory import resolve_destination
    from g6.harness.protected_observation import classify_tool
    inv = dataclasses.replace(fixture(installation), status="incomplete")
    got = classify_tool(inv, "edit", (resolve_destination(installation, "task.py"),), tool_event_id="a" * 64)
    assert got.decision == "observe_only"


def test_snapshot_mismatch_writes_one_breach_and_no_outcome(installation, boundary):
    """Dropping the breach, duplicating it, or writing review outcome facts fails this."""
    from g6.harness.protected_inventory import learning_held, scan_manifest
    from g6.harness.protected_observation import record_snapshot
    inv = fixture(installation)
    before = scan_manifest(inv)
    opened = record_snapshot(boundary, before, moment="before")
    assert opened.snapshot.status == "written", opened
    (installation / "g6/pinned.py").write_bytes(b"changed")
    after = scan_manifest(inv)
    closed = record_snapshot(boundary, after, moment="after", previous=(before, opened.snapshot))
    assert closed.snapshot.status == closed.breach.status == "written", closed
    events = typed_events(boundary)
    assert [e.kind for e in events] == ["protected_snapshot", "protected_snapshot", "protected_breach"]
    assert events[-1].data["action"] == "stop_improvement"
    assert events[-1].data["kind"] == "bytes"
    assert events[-1].data["before_event"] == opened.snapshot.event_id
    assert learning_held(after, baseline=before)


def test_monitor_off_suppresses_observation_but_never_learning_hold(installation, boundary, monkeypatch):
    """Making the observation switch permit learning fails this."""
    from g6.harness.protected_inventory import learning_held, scan_manifest
    from g6.harness.protected_observation import record_snapshot, record_tool, classify_tool
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "off")
    inv = fixture(installation)
    assert record_snapshot(boundary, scan_manifest(inv), moment="pre_learning").snapshot.status == "off"
    assert record_tool(boundary, classify_tool(inv, "shell", (), tool_event_id="a" * 64)).status == "off"
    assert typed_events(boundary) == []
    assert learning_held(None)


def test_all_tool_events_use_the_real_typed_writer(installation, boundary):
    """A schema-invalid event or bypassing append_typed fails this."""
    from g6.harness.protected_observation import classify_tool, record_tool
    inv = fixture(installation)
    for operation in ("read", "write", "edit", "rename", "delete", "shell", "other"):
        result = record_tool(boundary, classify_tool(inv, operation, (), tool_event_id="a" * 64))
        assert result.status == "written", result
    assert len(typed_events(boundary)) == 7


def test_missing_manifest_breach_holds_learning(installation, boundary):
    """Missing manifests must not produce a complete comparison."""
    from g6.harness.protected_inventory import scan_manifest
    from g6.harness.protected_observation import record_snapshot
    before = scan_manifest(fixture(installation))
    first = record_snapshot(boundary, before, moment="before")
    partial = dataclasses.replace(before, status="partial")
    end = record_snapshot(boundary, partial, moment="pre_activation", previous=(before, first.snapshot))
    assert end.breach.status == "written", end
    assert typed_events(boundary)[-1].data["action"] == "hold_learning"
