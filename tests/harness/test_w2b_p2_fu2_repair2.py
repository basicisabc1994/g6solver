# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Fresh cold decisions and attribution through the Python and MCP doors.

The inherited disk rig scripts feature inputs and evaluation, while production
records, read-back, scope, allowances and replies remain in use. No git history
or provider process is required. Standard pytest temp fixtures are retained.
"""
from types import SimpleNamespace

import pytest

from g6.harness import control, trained_route
from g6.harness.shared_budget import SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2fu4.test_adversarial import REAL_APPEND, cell_kind, disk  # noqa: F401
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401


@pytest.fixture(autouse=True)
def _isolated_homes(tmp_path, monkeypatch):
    # Lead note (2026-12-10): each node gets its own G6_HOME, CLAUDE_CONFIG_DIR and
    # CODEX_HOME, so records written by one node never reach the next (test isolation
    # only; every assert is unchanged).
    for name in ("G6_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        home = tmp_path / ("isolated-" + name.lower())
        home.mkdir()
        monkeypatch.setenv(name, str(home))


def assert_unrecorded(reply, disk):
    scope = disk.host.observations[-1]
    assert scope.mode_result is None and scope.invoked is None
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert scope.mode == "slow" and scope.budget.ceilings == SLOW_REVIEW
    assert reply.get("warning_card")
    assert "unproven mode acknowledgement was ignored" in str(reply["warning_card"])
    compact = review_reply.compact(reply, "repair2", None)
    assert route(compact) == route(reply) and compact.get("warning_card")
    assert "unproven mode acknowledgement was ignored" in str(compact["warning_card"])


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fault", ["fabricated", "previous"])
@pytest.mark.parametrize("readable", [True, False], ids=["readable", "unreadable"])
def test_unavailable_cell_ignores_unproven_ack(disk, monkeypatch, door, fault, readable):
    disk.host.path.write_bytes(b"null")
    old = None
    if fault == "previous":
        disk.invoke(door)
        old, = [e for e in disk.events() if e.kind == "mode_selected"]
    disk.host.observations.clear()
    events = disk.held.events
    prior = {e.event_id for e in disk.events()}
    monkeypatch.setattr(control, "cell_inputs", lambda *args: None)

    def unreadable(**kwargs):
        raise OSError("cold audit unavailable")

    def append(*args, **kwargs):
        if args[3] == "mode_selected":
            if fault == "previous":
                return typed_writer.WriteResult("duplicate", event_id=old.event_id, seq=old.data["seq"])
            return typed_writer.WriteResult("written", event_id="f" * 64, seq=1000)
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == "competence_assessed" and not readable:
            monkeypatch.setattr(disk.held, "events", unreadable)
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = disk.invoke(door)
    added = [e for e in events(task=disk.frame.boundary.task, run=disk.frame.boundary.run)
             if e.event_id not in prior]
    assert not [e for e in added if e.kind in ("mode_selected", "review_invoked")]
    assert_unrecorded(reply, disk)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("mounted", [True, False], ids=["mounted", "unmounted"])
def test_unavailable_cell_links_only_one_fresh_record(disk, monkeypatch, door, mounted):
    disk.host.path.write_bytes(b"null")
    if not mounted:
        monkeypatch.setattr(trained_route, "source", lambda: None)
    monkeypatch.setattr(control, "cell_inputs", lambda *args: None)
    # Repeating the review must never reuse its predecessor's mode record.
    previous = None
    for _ in range(2):
        prior = {e.event_id for e in disk.events()}
        reply = disk.invoke(door)
        scope = disk.host.observations[-1]
        added = [e for e in disk.events() if e.event_id not in prior]
        selected, = [e for e in added if e.kind == "mode_selected"]
        invoked, = [e for e in added if e.kind == "review_invoked"]
        assert selected.event_id != previous
        assert scope.mode_result.event_id == invoked.data["mode_event"] == selected.event_id
        assert selected.task == scope.boundary.task and selected.run == scope.boundary.run
        assert selected.data["invocation_id"] == scope.boundary.invocation_id
        assert selected.data["phase"] == scope.boundary.phase
        assert selected.data["mode"] == scope.mode == "slow"
        assert scope.budget.ceilings == SLOW_REVIEW
        assert route(reply) == dict(router="cold_rule", mode="slow", reason="invalid")
        previous = selected.event_id


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("mounted", [True, False], ids=["mounted", "unmounted"])
@pytest.mark.parametrize("kind", ["ordinary", "high", "novel"])
@pytest.mark.parametrize("second", ["same", "opposite"])
def test_two_fresh_decisions_fail_safe(disk, monkeypatch, door, mounted, kind, second):
    disk.host.path.write_bytes(b"null")
    if not mounted:
        monkeypatch.setattr(trained_route, "source", lambda: None)
    cell_kind(disk, monkeypatch, kind)

    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == "mode_selected":
            data = dict(kwargs["data"])
            if second == "opposite":
                data["mode"] = "slow" if data["mode"] == "fast" else "fast"
            extra = REAL_APPEND(*args, **dict(kwargs, data=data))
            assert result.event_id != extra.event_id and result.seq != extra.seq
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = disk.invoke(door)
    assert len([e for e in disk.events() if e.kind == "mode_selected"]) == 2
    assert not [e for e in disk.events() if e.kind == "review_invoked"]
    assert_unrecorded(reply, disk)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("mounted", [True, False], ids=["mounted", "unmounted"])
@pytest.mark.parametrize("unavailable", [False, True], ids=["cell", "no-cell"])
@pytest.mark.parametrize("fault", ["task", "run", "invocation", "phase"])
def test_misattributed_mode_is_never_linked(disk, monkeypatch, door, mounted, unavailable, fault):
    disk.host.path.write_bytes(b"null")
    if not mounted:
        monkeypatch.setattr(trained_route, "source", lambda: None)
    if unavailable:
        monkeypatch.setattr(control, "cell_inputs", lambda *args: None)
    events = disk.held.events

    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == "mode_selected":
            def changed(**filters):
                found = list(events(**filters))
                index = next(i for i, e in enumerate(found) if e.event_id == result.event_id)
                values = dict(vars(found[index]), data=dict(found[index].data))
                if fault in ("task", "run"):
                    values[fault] = "9" * (32 if fault == "run" else 64)
                else:
                    values["data"]["invocation_id" if fault == "invocation" else "phase"] = (
                        "9" * 64 if fault == "invocation" else "observe")
                found[index] = SimpleNamespace(**values)
                return tuple(found)
            monkeypatch.setattr(disk.held, "events", changed)
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    reply = disk.invoke(door)
    assert not [e for e in events(task=disk.frame.boundary.task, run=disk.frame.boundary.run)
                if e.kind == "review_invoked"]
    assert_unrecorded(reply, disk)
