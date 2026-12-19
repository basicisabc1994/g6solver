"""Independent persisted-link and fail-closed probes, using archived production."""
from dataclasses import replace
import json
import os
import subprocess
import sys

import pytest

from g6.harness import control, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW
from g6.harness.workflow import record, typed_writer
from tests._review_w2bp2r4.test_adversarial import CELL, rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401


def reader():
    held = getattr(session_frame, "effective_review_meters", None)
    if held is None:
        pytest.skip("Completion reader does not exist at this revision")
    return held


def fast(events):
    return [e for e in events if e.kind == "budget_snapshot" and e.data.get("scope") == "review"
            and e.data.get("max_requests") == FAST_REVIEW.requests]


def read(disk, fresh=False):
    boundary = disk.frame.boundary
    held = record.ProjectRecord(disk.held.project) if fresh else disk.held
    return reader()(held, boundary.task, boundary.run)


def restart_read(disk):
    boundary = disk.frame.boundary
    script = (
        "import json,sys; from g6.harness.session_frame import effective_review_meters; "
        "from g6.harness.workflow.record import ProjectRecord; "
        "events,status=effective_review_meters(ProjectRecord(sys.argv[1]),sys.argv[2],sys.argv[3]); "
        "print(json.dumps([[e.event_id for e in events],status]))"
    )
    result = subprocess.run([sys.executable, "-B", "-c", script, disk.held.project,
                             boundary.task, boundary.run], env=dict(os.environ),
                            capture_output=True, text=True, check=True, timeout=30)
    return json.loads(result.stdout)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("link_kind", ["copied-invocation", "missing-mode", "slow-mode"])
@pytest.mark.parametrize("failure", ["stop", "discard-refused"])
def test_unrelated_link_cannot_commit_a_stopped_fast_review(disk, monkeypatch, door, link_kind, failure):
    reader()
    disk.host.mount("slow" if link_kind == "slow-mode" else "fast")
    disk.invoke(door)
    source_link, = [e for e in disk.events() if e.kind == "review_invoked"]
    source_mode = next(e for e in disk.events() if e.event_id == source_link.data["mode_event"])
    source_ids = {e.event_id for e in disk.events()}
    disk.host.mount("fast")
    append = disk.held.append

    def stop_before_commit(event):
        if event.kind == "review_invoked":
            raise KeyboardInterrupt("review stopped before its link")
        return append(event)

    if failure == "stop":
        monkeypatch.setattr(disk.held, "append", stop_before_commit)
        with pytest.raises(KeyboardInterrupt):
            disk.invoke(door)
        monkeypatch.setattr(disk.held, "append", append)
    else:
        annotate = disk.held.annotate
        modes, duplicated = [], []

        def writes(*args, **kwargs):
            result = REAL_APPEND(*args, **kwargs)
            if args[3] == "mode_selected":
                modes.append((args, kwargs))
            if args[3] == "budget_snapshot" and not duplicated:
                duplicated.append(REAL_APPEND(*modes[0][0], **modes[0][1]).event_id)
            return result

        monkeypatch.setattr(typed_writer, "append_typed", writes)
        monkeypatch.setattr(disk.held, "annotate", lambda event: (
            annotate(event) if event.data["note"] == "PROVISIONAL" else False))
        reply = disk.invoke(door)
        assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
        scope = disk.host.observations[-1]
        assert scope.invoked is None and scope.record_error == "G6_E_WORKFLOW_RECORD_UNREADABLE"
        monkeypatch.setattr(typed_writer, "append_typed", REAL_APPEND)
        monkeypatch.setattr(disk.held, "annotate", annotate)
    stopped = [e for e in fast(disk.events()) if e.event_id not in source_ids]
    assert stopped and not {e.event_id for e in stopped} & {e.event_id for e in read(disk)[0]}
    target = stopped[0]
    assert target.data["invocation_id"] != source_link.data["invocation_id"]
    payload = {k: source_link.data[k] for k in ("checkpoint_sha256", "trigger", "budget_event", "mode_event")}
    payload["budget_event"] = target.event_id
    if link_kind == "missing-mode":
        payload["mode_event"] = "f" * 64
    if link_kind == "slow-mode":
        assert source_mode.data["mode"] == "slow"
    # Valid typed write; no fabricated event object, modified ledger or fake reader.
    result = REAL_APPEND(disk.held, target.task, target.run, "review_invoked",
        session_id=target.data["session_id"], phase=source_link.data["phase"],
        invocation_id=(source_link.data["invocation_id"] if link_kind == "copied-invocation"
                       else target.data["invocation_id"]), data=payload)
    assert result.status == "written", result
    restarted_ids, status = restart_read(disk)
    assert status is None
    assert not set(restarted_ids) & {e.event_id for e in stopped}, (
        "a different invocation's copied/missing/slow mode link resurrected a stopped fast meter")


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_copied_meter_id_remains_the_same_logical_meter(disk, door):
    reader()
    disk.host.mount("fast")
    disk.invoke(door)
    anchor = fast(disk.events())[0]
    payload = {k: v for k, v in anchor.data.items()
               if k not in ("w_version", "seq", "session_id", "phase", "invocation_id")}
    # A copied snapshot with a new occurrence and invocation, never linked.
    result = REAL_APPEND(disk.held, anchor.task, anchor.run, "budget_snapshot",
        session_id=anchor.data["session_id"], phase=anchor.data["phase"],
        invocation_id="e" * 64, data=payload)
    assert result.status == "written", result
    effective, status = read(disk, fresh=True)
    assert status is None
    # Approved design groups snapshots by meter_id, rather than authenticating
    # their writers. Copying that id is the same logical meter, a recorded limit.
    assert result.event_id in {e.event_id for e in effective}


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("value", [None, 1, "true", [], {}])
def test_non_true_provisional_is_slow_before_snapshot(disk, monkeypatch, door, value):
    disk.host.mount("fast")
    monkeypatch.setattr(disk.held, "annotate", lambda event: value)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    assert scope.mode == "slow" and scope.mode_result is None and scope.invoked is None
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert not fast(disk.events()), "non-True receipt left a fast snapshot"


@pytest.mark.parametrize("field", ["meter_id", "budget_event", "target"])
def test_legacy_unhashable_record_returns_unreadable_status(disk, field):
    reader()
    disk.host.mount("fast")
    disk.invoke("mcp")
    events = disk.events()
    kind = {"meter_id": "budget_snapshot", "budget_event": "review_invoked", "target": "annotation"}[field]
    if kind == "annotation":
        original = disk.held.annotations(disk.frame.boundary.task)[0]
        payload = dict(target=[], note="DISCARDED", by="g6.review")
    else:
        original = next(e for e in events if e.kind == kind)
        payload = {k: v for k, v in original.data.items() if k != "w_version"}
        payload[field] = []
    legacy = replace(original, event_id="f" * 64, data=payload, missing=())
    assert (disk.held.annotate(legacy) if kind == "annotation" else disk.held.append(legacy))
    # The real record can parse this legacy row; a semantic error must fail closed too.
    record.ProjectRecord(disk.held.project).events(task=original.task, run=original.run)
    effective, status = read(disk, fresh=True)
    assert effective == () and status == "G6_E_WORKFLOW_RECORD_UNREADABLE"


@pytest.mark.parametrize("trained", [True, False], ids=["trained", "cold"])
def test_direct_review_preserves_past_record_window(disk, monkeypatch, trained):
    if trained:
        disk.host.mount("fast")
    else:
        monkeypatch.setattr(trained_route, "source", lambda: None)
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        with session_frame.Review(disk.frame.boundary, "stop", "b" * 64, cell_inputs=dict(CELL)) as first:
            assert first.mode == "fast" and first.invoked is not None
        past = {e.event_id for e in disk.events()}
        with session_frame.Review(disk.frame.boundary, "stop", "b" * 64, cell_inputs=dict(CELL)) as second:
            decisions = [e for e in disk.events() if e.kind == "mode_selected" and e.event_id not in past]
            assert len(decisions) == 1 and second.competence.event_id not in past
            assert second.mode == "fast" and second.mode_result is not None and second.invoked is not None, (
                "a completed past review was counted as a fresh conflicting decision")


# LEAD NOTE 2026-12-11 (w2bp2fu3 r3): L1 is a 0.5.0 LIMIT (RELEASE_LIMITS_050). ProjectRecord.events stays a
# public raw reader, so this source inventory is not comprehensive; strict xfail until it is closed.
@pytest.mark.xfail(strict=True, reason="LIMIT L1: ProjectRecord.events is an uncovered raw snapshot reader")
@pytest.mark.parametrize("source", [
    "BUDGET_KIND = 'budget_snapshot'\ndef bypass(events):\n    return [e for e in events if e.kind == BUDGET_KIND]",
    "def bypass(events):\n    return [e for e in events if getattr(e, 'kind') == 'budget_' + 'snapshot']",
    "effective = [e for e in events if e.kind == 'budget_snapshot']",
], ids=["alias", "getattr-split-literal", "module-comprehension"])
def test_inventory_recognizes_indirect_and_module_readers(source):
    reader()
    from tests.harness.test_w2b_p2_fu3_repair2c import reader_sites

    assert reader_sites(source), "raw snapshot reader bypassed the promised inventory"
