# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Invocation-bound meter commits and durable opening history at both review doors."""
from dataclasses import replace

import pytest

from g6.harness import control, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW
from g6.harness.workflow import record, typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401


@pytest.fixture(autouse=True)
def isolated_homes(tmp_path, monkeypatch):
    for name in ("G6_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        home = tmp_path / name.lower()
        home.mkdir()
        monkeypatch.setenv(name, str(home))


def fast(events):
    return [event for event in events if event.kind == "budget_snapshot"
            and event.data.get("scope") == "review"
            and event.data.get("max_requests") == FAST_REVIEW.requests]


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
@pytest.mark.parametrize("failure", ["stop", "discard-refused"])
@pytest.mark.parametrize("link_kind", ["copied-invocation", "missing-mode", "slow-mode"])
def test_unrelated_link_does_not_commit_void_meter(disk, monkeypatch, door, failure, link_kind):
    disk.host.mount("slow" if link_kind == "slow-mode" else "fast")
    disk.invoke(door)
    source, = [event for event in disk.events() if event.kind == "review_invoked"]
    previous = {event.event_id for event in disk.events()}
    disk.host.mount("fast")
    append, annotate = disk.held.append, disk.held.annotate

    def stop(event):
        if event.kind == "review_invoked":
            raise KeyboardInterrupt("stopped before original link")
        return append(event)

    if failure == "stop":
        monkeypatch.setattr(disk.held, "append", stop)
        with pytest.raises(KeyboardInterrupt):
            disk.invoke(door)
        monkeypatch.setattr(disk.held, "append", append)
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
        monkeypatch.setattr(disk.held, "annotate", lambda event: (
            annotate(event) if event.data["note"] == "PROVISIONAL" else False))
        reply = disk.invoke(door)
        assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
        assert disk.host.observations[-1].invoked is None
        monkeypatch.setattr(typed_writer, "append_typed", REAL_APPEND)
        monkeypatch.setattr(disk.held, "annotate", annotate)
    stopped = [event for event in fast(disk.events()) if event.event_id not in previous]
    stopped_ids = {event.event_id for event in stopped}
    assert stopped_ids and not stopped_ids & {event.event_id for event in readings(disk)[0]}
    anchor = stopped[0]
    payload = {key: source.data[key] for key in ("checkpoint_sha256", "trigger", "mode_event")}
    payload["budget_event"] = anchor.event_id
    if link_kind == "missing-mode":
        payload["mode_event"] = "f" * 64
    result = REAL_APPEND(disk.held, anchor.task, anchor.run, "review_invoked", data=payload,
        session_id=anchor.data["session_id"], phase=anchor.data["phase"],
        invocation_id=(source.data["invocation_id"] if link_kind == "copied-invocation"
                       else anchor.data["invocation_id"]))
    assert result.status == "written"
    effective, status = readings(disk)
    assert status is None
    assert not stopped_ids & {event.event_id for event in effective}, "unrelated link committed a void fast meter"


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_own_original_fast_link_commits_meter(disk, door):
    disk.host.mount("fast")
    disk.invoke(door)
    scope = disk.host.observations[-1]
    link, = [event for event in disk.events() if event.kind == "review_invoked"]
    anchor = next(event for event in disk.events() if event.event_id == link.data["budget_event"])
    decision = next(event for event in disk.events() if event.event_id == link.data["mode_event"])
    assert link.data["invocation_id"] == anchor.data["invocation_id"] == decision.data["invocation_id"]
    assert link.data["mode_event"] == scope.mode_result.event_id and decision.data["mode"] == "fast"
    effective, status = readings(disk)
    assert status is None and fast(effective) == fast(disk.events())


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_past_mode_under_same_entry_cannot_commit_later_meter(disk, monkeypatch, door):
    disk.host.mount("fast")
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        in_entry(disk, door)
        source, = [event for event in disk.events() if event.kind == "review_invoked"]
        previous = {event.event_id for event in disk.events()}
        append = disk.held.append

        def stop(event):
            if event.kind == "review_invoked":
                raise KeyboardInterrupt("stopped before later link")
            return append(event)

        monkeypatch.setattr(disk.held, "append", stop)
        with pytest.raises(KeyboardInterrupt):
            in_entry(disk, door)
        monkeypatch.setattr(disk.held, "append", append)
        stopped = [event for event in fast(disk.events()) if event.event_id not in previous]
        anchor = stopped[0]
        assert source.data["invocation_id"] == anchor.data["invocation_id"]
        result = REAL_APPEND(disk.held, anchor.task, anchor.run, "review_invoked",
            session_id=anchor.data["session_id"], phase=anchor.data["phase"],
            invocation_id=anchor.data["invocation_id"], data={
                **{key: source.data[key] for key in ("checkpoint_sha256", "trigger", "mode_event")},
                "budget_event": anchor.event_id})
        assert result.status == "written"
        effective, status = readings(disk)
        assert status is None
        assert not {event.event_id for event in stopped} & {event.event_id for event in effective}


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("trained", [True, False], ids=["trained", "cold"])
def test_direct_constructor_uses_durable_history(disk, monkeypatch, door, trained):
    if trained:
        disk.host.mount("fast")
    else:
        monkeypatch.setattr(trained_route, "source", lambda: None)

    def direct(frame, trigger, checkpoint_sha256, **kwargs):
        return session_frame.Review(frame.boundary, trigger, checkpoint_sha256, **kwargs)

    monkeypatch.setattr(session_frame.Frame, "open_review", direct)
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        in_entry(disk, door)
        first = disk.host.observations[-1]
        assert first.mode == "fast" and first.invoked is not None
        previous = {event.event_id for event in disk.events()}
        in_entry(disk, door)
        second = disk.host.observations[-1]
        decisions = [event for event in disk.events() if event.kind == "mode_selected"
                     and event.event_id not in previous]
        assert len(decisions) == 1 and second.competence.event_id not in previous
        assert second.mode == "fast" and second.mode_result is not None and second.invoked is not None, (
            "direct construction counted past history as a fresh conflict")


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("field", ["meter_id", "budget_event", "target"])
def test_list_valued_legacy_key_returns_unreadable(disk, door, field):
    disk.host.mount("fast")
    disk.invoke(door)
    kind = {"meter_id": "budget_snapshot", "budget_event": "review_invoked", "target": "annotation"}[field]
    if kind == "annotation":
        original = disk.held.annotations(disk.frame.boundary.task)[0]
        payload = dict(target=[], note="DISCARDED", by="g6.review")
    else:
        original = next(event for event in disk.events() if event.kind == kind)
        payload = {key: value for key, value in original.data.items() if key != "w_version"}
        payload[field] = []
    legacy = replace(original, event_id="f" * 64, data=payload, missing=())
    assert (disk.held.annotate(legacy) if kind == "annotation" else disk.held.append(legacy))
    assert readings(disk) == ((), "G6_E_WORKFLOW_RECORD_UNREADABLE")
