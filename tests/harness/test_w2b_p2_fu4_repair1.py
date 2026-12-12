# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Opening-window, legacy-reading and observed-mode regressions at both doors."""
from dataclasses import replace
import inspect
import time

import pytest

from g6.harness import control, self_view, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW
from g6.harness.workflow import record, typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401

UNREADABLE = "G6_E_WORKFLOW_RECORD_UNREADABLE"


@pytest.fixture(autouse=True)
def isolated_homes(tmp_path, monkeypatch):
    for name in ("G6_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        home = tmp_path / name.lower()
        home.mkdir()
        monkeypatch.setenv(name, str(home))


def readings(disk):
    boundary = disk.frame.boundary
    return session_frame.effective_review_meters(
        record.ProjectRecord(disk.held.project), boundary.task, boundary.run)


def in_entry(disk, door):
    if door == "python":
        with control.reviewing("stop", disk.host.root, "HEAD", "Review routing"):
            return disk.host.evaluate(disk.host.root)
    return review_reply.review(disk.host.root, base="HEAD", task="Review routing", requirements=[])


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("trained", [True, False], ids=["trained", "cold"])
def test_direct_opening_read_keeps_unfinished_decision_in_window(disk, monkeypatch, door, trained):
    if trained:
        disk.host.mount("fast")
    else:
        monkeypatch.setattr(trained_route, "source", lambda: None)
    monkeypatch.setattr(session_frame.Frame, "open_review", lambda self, trigger, checkpoint, **kw:
                        session_frame.Review(self.boundary, trigger, checkpoint, **kw))
    original = disk.held.events
    injected = []

    def events(**filters):
        inside = any(frame.function == "__init__"
                     and isinstance(frame.frame.f_locals.get("self"), session_frame.Review)
                     for frame in inspect.stack())
        if inside and not injected:
            boundary = disk.frame.boundary
            result = REAL_APPEND(disk.held, boundary.task, boundary.run, "mode_selected",
                session_id=boundary.session_id, phase=boundary.phase, invocation_id=boundary.invocation_id,
                data=dict(mode="fast", router_kind="cold_rule", risk="medium", novelty="seen",
                          competence_event="f" * 64, choice_reason="fallback"))
            assert result.status == "written"
            injected.append(result.event_id)
        return original(**filters)

    monkeypatch.setattr(disk.held, "events", events)
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        reply = in_entry(disk, door)
    assert injected
    assert not [event for event in disk.events() if event.kind == "review_invoked"]
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("trained", [True, False], ids=["trained", "cold"])
def test_direct_completed_review_remains_durable_past(disk, monkeypatch, door, trained):
    if trained:
        disk.host.mount("fast")
    else:
        monkeypatch.setattr(trained_route, "source", lambda: None)
    monkeypatch.setattr(session_frame.Frame, "open_review", lambda self, trigger, checkpoint, **kw:
                        session_frame.Review(self.boundary, trigger, checkpoint, **kw))
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        in_entry(disk, door)
        in_entry(disk, door)
    assert len([event for event in disk.events() if event.kind == "review_invoked"]) == 2
    effective, status = readings(disk)
    assert status is None and len(effective) == 4


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("meter", ["fast", "slow"])
@pytest.mark.parametrize("field", ["requests", "runs", "seconds", "max_requests", "max_runs", "max_seconds",
                                    "input_tokens", "output_tokens", "max_input_tokens", "max_output_tokens"])
def test_legacy_list_counter_or_ceiling_is_unreadable(disk, door, meter, field):
    disk.host.mount(meter)
    disk.invoke(door)
    original = next(event for event in disk.events()
                    if event.kind == "budget_snapshot" and event.data.get("scope") == "review")
    payload = {key: value for key, value in original.data.items() if key != "w_version"}
    payload[field] = []
    assert disk.held.append(replace(original, event_id="f" * 64, data=payload, missing=()))
    assert readings(disk) == ((), UNREADABLE)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("failure", ["provisional-refused", "late-discard"])
def test_self_view_uses_effective_slow_review(disk, monkeypatch, door, failure):
    disk.host.mount("fast")
    if failure == "provisional-refused":
        monkeypatch.setattr(disk.held, "annotate", lambda event: False)
    else:
        decisions, injected = [], []

        def writes(*args, **kwargs):
            result = REAL_APPEND(*args, **kwargs)
            if args[3] == "mode_selected":
                decisions.append((args, kwargs))
            if args[3] == "budget_snapshot" and not injected:
                injected.append(REAL_APPEND(*decisions[0][0], **decisions[0][1]).event_id)
            return result

        monkeypatch.setattr(typed_writer, "append_typed", writes)
    reply = disk.invoke(door)
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert disk.host.observations[-1].mode == "slow"
    effective, status = readings(disk)
    assert status is None and effective
    assert all(event.data["max_requests"] != FAST_REVIEW.requests for event in effective)
    view = self_view.self_view(control.session_events(disk.frame), clock=time.monotonic)
    assert view.mode == "slow"
    assert "Mode slow;" in self_view.summary(view)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_self_view_still_reports_healthy_fast_review(disk, door):
    disk.host.mount("fast")
    disk.invoke(door)
    view = self_view.self_view(control.session_events(disk.frame), clock=time.monotonic)
    assert view.mode == "fast"
    assert "Mode fast;" in self_view.summary(view)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_truncated_chain_reply_keeps_unknown_route(disk, door):
    disk.host.mount("fast")
    disk.invoke(door)
    boundary = disk.frame.boundary
    with disk.held.run_chain(boundary.task, boundary.run).path.open("ab") as stream:
        stream.write(b'{"body":{"kind":"review_invo')
    assert readings(disk) == ((), UNREADABLE)
    reply = disk.invoke(door)
    assert reply["ok"] is True
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert readings(disk) == ((), UNREADABLE)
