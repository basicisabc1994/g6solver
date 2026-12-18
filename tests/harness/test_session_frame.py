# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Session acceptance: chronology, shared bounds, durable protection and nonfatal observation.

Mutations caught: dispatch-before-start, reason-keyed hooks, child meters, baseline
replacement, swallowed interruption, and content copied into an event.
"""
import dataclasses
import hashlib
import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness.workflow import typed_schema
from g6.harness.workflow.typed_writer import WriteResult
from g6.harness.workflow_boundary import EventBoundary
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401
from tests.harness.test_pretool_observer import tool_inventory_store  # noqa: F401

H = "a" * 64
J = "b" * 64


def module():
    # Keep each missing-feature failure at the test, rather than collection.
    assert importlib.util.find_spec("g6.harness.session_frame"), "session_frame is not built"
    return importlib.import_module("g6.harness.session_frame")


def state_lstat(monkeypatch, path, present=lambda: True):
    """N3: model the state-file status check without touching disk or other paths."""
    sf = module()
    real = sf.os.lstat

    def lstat(candidate, *args, **kwargs):
        if candidate is path:
            if not present():
                raise FileNotFoundError
            return SimpleNamespace()
        return real(candidate, *args, **kwargs)

    monkeypatch.setattr(sf.os, "lstat", lstat)


@pytest.fixture
def capture(monkeypatch):
    sf = module()
    events = []
    monkeypatch.setattr(sf.Frame, "_restore", lambda self: None)

    def append(record, task, run, kind, **kw):
        data = dict(kw["data"], w_version=1, session_id=kw["session_id"], phase=kw["phase"], seq=len(events))
        if kw.get("invocation_id"):
            data["invocation_id"] = kw["invocation_id"]
        assert typed_schema.validate(kind, data) == (), (kind, data)
        occurrence = kw.get("occurrence_id") or hashlib.sha256(str(len(events)).encode()).hexdigest()
        for event in events:
            if event.kind == kind and event.occurrence == occurrence:
                return dataclasses.replace(event.result, status="duplicate")
        result = WriteResult("written", hashlib.sha256((kind + occurrence).encode()).hexdigest(), occurrence, len(events))
        events.append(SimpleNamespace(kind=kind, data=data, result=result, occurrence=occurrence, kw=kw))
        return result

    monkeypatch.setattr(sf.typed_writer, "append_typed", append)
    # LEAD NOTE 2026-12-10 (w2b-p2-fu2, completion ruling 1): fu2 repair 2's C2/F1 link a cold decision only to G6's
    # own read-back record. The stub reader now returns the written events with the boundary's task and run, so
    # the positive link path stays tested; an unattributed record giving NO link is covered by
    # tests/harness/test_w2b_p2_fu2_repair2c.py::test_unattributed_cold_route_has_no_link.
    record = SimpleNamespace(project=J, events=lambda **kw: tuple(SimpleNamespace(
        event_id=e.result.event_id, kind=e.kind, data=e.data, task=kw.get("task"), run=kw.get("run"))
        for e in events))
    # R-D13: an explicit empty attachment declaration configures the fixture.
    frame = sf.Frame(EventBoundary(record, H, "c" * 32, J, "repair"), Path.cwd(), H, client="codex", attachments=())
    return frame, events


def install_control(monkeypatch, mode="fast", status="written"):
    sf = module()
    # R-W2: replace the frame's adapter, leaving W2a's signatures at one seam.
    def control(boundary, cell_inputs):
        competence = sf.write(boundary, "competence_assessed", dict(
            scope_id=H, outside_scope=True, n=0, reason="unseen"))
        result = sf.write(boundary, "mode_selected", dict(mode=mode, router_kind="cold_rule", risk="unknown",
            novelty="unknown", competence_event=competence.event_id, choice_reason="fallback"))
        return mode, competence, dataclasses.replace(result, status=status)
    monkeypatch.setattr(sf, "_control", control)


def test_wave5_no_cell_inputs_records_explicit_slow_mode(capture):
    frame, events = capture
    with frame.open_review("stop", H) as review:
        assert review.mode == "slow"
    modes = [e for e in events if e.kind == "mode_selected"]
    assert len(modes) == 1 and modes[0].data["choice_reason"] == "fallback"
    assert any(e.kind == "review_invoked" for e in events)
    assert len([e for e in events if e.kind == "budget_snapshot"]) == 2


def test_refused_entry_starts_before_dispatch_and_finishes(capture):
    frame, events = capture
    result = {"outcome": "insufficient_evidence", "reason": "consent"}
    with frame.entry("tool_review_patch", H, J) as entry:
        assert [e.kind for e in events] == ["entry_started"]
        entry.status, entry.code = "refused", "consent"
        returned = result
    assert returned is result
    assert [e.kind for e in events] == ["entry_started", "entry_finished"]
    assert events[1].data["start_event"] == events[0].result.event_id
    assert events[1].data["status"] == "refused"
    assert events[0].data["invocation_id"] == events[1].data["invocation_id"]


@pytest.mark.parametrize("exception", [RuntimeError, KeyboardInterrupt, TimeoutError])
def test_entry_finally_preserves_exception(capture, exception):
    frame, events = capture
    error = exception("private error text")
    with pytest.raises(exception) as caught:
        with frame.entry("stop", H, J):
            raise error
    assert caught.value is error
    assert events[-1].kind == "entry_finished"
    assert "private" not in json.dumps(events[-1].data)


@pytest.fixture
def memory_frame(memory_writer, monkeypatch):
    """Real typed writer over its existing pure decision fixture, no filesystem."""
    sf = module()
    held, events, _, _ = memory_writer
    held.events = lambda **kwargs: tuple(events)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setattr(sf.Frame, "_restore", lambda self: None)
    frame = sf.Frame(EventBoundary(held, H, "c" * 32, J, "repair"), Path.cwd(), H, client="codex")
    return frame, events


def test_hook_replay_is_duplicate_but_identical_turn_is_new(memory_frame):
    frame, events = memory_frame
    first = frame.hook({"event": "stop", "occurrence_id": H, "stop_hook_active": False})
    again = frame.hook({"event": "stop", "occurrence_id": H, "stop_hook_active": False})
    new = frame.hook({"event": "stop", "occurrence_id": J, "stop_hook_active": False})
    assert (first.status, again.status, new.status) == ("written", "duplicate", "written")
    assert len(events) == 2


def test_hook_drops_content_and_rejects_unknown_event(capture):
    frame, events = capture
    assert frame.hook({"event": "prompt", "task": "SECRET", "path": "SECRET"}).status == "written"
    assert "SECRET" not in json.dumps(events[0].data)
    assert frame.hook({"event": "SECRET"}).status == "missing"


def test_two_stages_share_one_review_meter(capture, monkeypatch):
    sf = module()
    frame, events = capture
    install_control(monkeypatch)
    constructed = []
    original = sf.SharedBudget
    def counted(*args, **kwargs):
        budget = original(*args, **kwargs)
        constructed.append(budget)
        return budget
    monkeypatch.setattr(sf, "SharedBudget", counted)
    with frame.entry("stop", H, J):
        with frame.open_review("stop", H) as review:
            deadline = review.budget.deadline
            with review.budget.stage(minimum_seconds=0) as first:
                ticket = first.reserve_request()
                first.refuse(ticket)
            with review.budget.stage(minimum_seconds=0) as second:
                assert second is first is review.budget
                assert second.deadline == deadline and second.requests == 1
            assert review.mode == "fast" and review.budget.ceilings == sf.FAST_REVIEW
    assert constructed == [review.budget]
    invoked = [e for e in events if e.kind == "review_invoked"]
    assert len(invoked) == 1
    assert invoked[0].data["mode_event"] == next(e.result.event_id for e in events if e.kind == "mode_selected")
    assert invoked[0].data["budget_event"] == next(e.result.event_id for e in events if e.kind == "budget_snapshot")
    assert invoked[0].kw["artifact_sha256"] == H
    assert {e.data.get("invocation_id") for e in events} == {events[0].data["invocation_id"]}


@pytest.mark.parametrize("failure", ["absent", "missing", "raises"])
def test_control_unavailable_is_slow_without_invocation(capture, monkeypatch, failure):
    sf = module()
    frame, events = capture
    if failure == "absent":
        monkeypatch.setitem(sys.modules, "g6.harness.control_data", None)
    else:
        install_control(monkeypatch, status="missing")
        if failure == "raises":
            def broken(*args, **kwargs):
                raise OSError("do not disclose")
            # R-W2: failures attach at the same adapter as successful control facts.
            monkeypatch.setattr(sf, "_control", broken)
    with frame.open_review("mcp", H) as review:
        assert review.mode == "slow" and review.budget.ceilings == sf.SLOW_REVIEW
    assert not any(e.kind == "review_invoked" for e in events)


def test_interrupted_review_cannot_complete_end(capture, monkeypatch):
    frame, events = capture
    install_control(monkeypatch)
    error = RuntimeError("interrupted cleanup")
    with frame.open_review("mcp", H, cleanup_confirmed=True) as review:
        with pytest.raises(RuntimeError) as caught:
            with review.budget.stage(minimum_seconds=0):
                raise error
        assert caught.value is error
    assert events[-1].kind == "budget_snapshot" and events[-1].data["complete"] is False


def test_telemetry_failure_leaves_body_result_unchanged(capture, monkeypatch):
    sf = module()
    frame, _ = capture
    def denied(*args, **kwargs):
        raise PermissionError("private path")
    monkeypatch.setattr(sf.typed_writer, "append_typed", denied)
    monkeypatch.setattr(frame.boundary.record, "events", denied)
    result = {"outcome": "supported_within_scope", "reliability": "qualified-draft"}
    with frame.entry("tool_review_patch", H, J):
        returned = result
        assert frame.hook("stop").status == "missing"
        assert frame.open().status == "missing"
        assert frame.close().status == "missing"
        assert frame.bind_state(H, J, H, "new").status == "missing"
    assert returned is result
    assert frame.learning_allowed() is False


def test_context_restores_nested_invocations_and_frame(capture):
    sf = module()
    frame, events = capture
    assert sf.current() is None
    with sf.use(frame):
        assert sf.current() is frame
        with frame.entry("stop", H, J):
            frame.hook("stop")
            with frame.entry("tool_other", H, J):
                frame.hook("post_tool")
            frame.hook("stop")
        frame.hook("stop")
    assert sf.current() is None
    hooks = [e.data.get("invocation_id") for e in events if e.kind == "hook_observed"]
    assert hooks[0] == hooks[2] and hooks[1] != hooks[0] and hooks[3] is None


def test_write_passes_artifact_refs_and_occurrence(capture):
    sf = module()
    frame, events = capture
    from g6.harness.workflow.record import Ref
    refs = (Ref("manifest", H, J),)
    result = sf.write(frame.boundary, "hook_observed", dict(event="stop", input_schema="valid"),
                      artifact_sha256=H, refs=refs, occurrence_id=J)
    assert result.status == "written"
    assert events[0].kw["artifact_sha256"] == H and events[0].kw["refs"] == refs
    assert events[0].occurrence == J


@pytest.fixture
def bound(tmp_path, monkeypatch):
    sf = module()
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    # R-D13: the bound fixture declares its attachments.
    frame = sf.bind("HOST-MARKER", Path.cwd(), "TASK-MARKER", "base", client="codex", phase="repair", attachments=())
    assert frame is not None, "real workflow binding failed"
    return frame


def stored(frame):
    return [e for e in frame.boundary.record.events() if "w_version" in e.data]


def test_bind_finds_same_run_and_opens_session_once(bound):
    sf = module()
    other = sf.bind("HOST-MARKER", Path.cwd(), "TASK-MARKER", "base", client="codex", phase="repair")
    assert other.boundary.run == bound.boundary.run
    assert other.session_id == hashlib.sha256(b"HOST-MARKER").hexdigest()
    assert bound.open().status == "written"
    assert other.open().status == "duplicate"
    first = bound.boundary.record.events()[0]
    assert first.data["origin_kind"] == "tool_calls"
    assert first.data["origin_sha256"] == hashlib.sha256(("coding:" + bound.session_id).encode()).hexdigest()
    assert len([e for e in stored(bound) if e.kind == "session_open"]) == 1


def test_record_off_bind_creates_nothing(tmp_path, monkeypatch):
    sf = module()
    home = tmp_path / "off-home"
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    assert sf.bind("host", Path.cwd(), "task", "base", client="codex", phase="repair") is None
    assert not home.exists()


def test_record_unwritable_bind_is_nonfatal(tmp_path, monkeypatch):
    sf = module()
    home = tmp_path / "home-file"
    home.write_bytes(b"not a directory")
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    assert sf.bind("host", Path.cwd(), "task", "base", client="codex", phase="repair") is None


def test_no_paths_or_text_in_stored_bytes(bound, tmp_path, monkeypatch):
    sf = module()
    marker = "UNIQUE_PRIVATE_PATH_MARKER"
    repo = tmp_path / marker
    repo.mkdir()
    # Synthetic trusted folder: avoid creating a git repository in an acceptance test.
    from g6.workforce import repo_tests
    monkeypatch.setattr(repo_tests, "checked_repo", lambda path: Path(path))
    frame = sf.bind(marker, repo, marker, marker, client=marker, phase="repair")
    assert frame is not None
    frame.open()
    frame.hook({"event": "stop", "text": marker, "path": str(repo)})
    with frame.entry("tool_other", H, J) as entry:
        entry.status = "refused"
    frame.bind_state(H, J, H, "new")
    frame.close()
    raw = frame.boundary.record.run_chain(frame.boundary.task, frame.boundary.run).path.read_bytes()
    assert marker.encode() not in raw and str(repo).encode() not in raw


def manifest():
    from g6.harness.protected_inventory import ProtectedManifest, ManifestEntry
    return ProtectedManifest(H, (ManifestEntry("g6/pinned.py", 0o100644, 4, J),), "complete")


def test_learning_requires_baseline_complete_matching_set(capture, monkeypatch):
    sf = module()
    frame, _ = capture
    before = manifest()
    monkeypatch.setattr(frame, "_scan", lambda: before)
    monkeypatch.setattr(frame, "_persist", lambda: None)
    assert frame.learning_allowed() is False
    frame._baseline = (before, WriteResult("written", H))
    # SC-7: each changed scan in this test must be observed outside the reuse window.
    monkeypatch.setattr(sf, "PRE_LEARNING_REUSE_SECONDS", 0.0)
    assert frame.learning_allowed() is True
    for changed in (dataclasses.replace(before, status="partial"), dataclasses.replace(before, set_sha256=J),
                    dataclasses.replace(before, entries=())):
        monkeypatch.setattr(frame, "_scan", lambda value=changed: value)
        assert frame.learning_allowed() is False
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "off")
    assert frame.learning_allowed() is False
    assert sf is not None


def test_snapshot_baseline_survives_rebind_and_drift(bound, monkeypatch):
    sf = module()
    before = manifest()
    monkeypatch.setattr(sf.Frame, "_scan", lambda self: before)
    assert bound.snapshot("before").snapshot.status == "written"
    # R-D13: rebound hooks retain the explicit attachment declaration.
    other = sf.bind("HOST-MARKER", Path.cwd(), "TASK-MARKER", "base", client="codex", phase="repair", attachments=())
    assert other.learning_allowed() is True
    changed = dataclasses.replace(before, set_sha256=J)
    monkeypatch.setattr(sf.Frame, "_scan", lambda self: changed)
    observed = other.snapshot("after")
    assert observed.breach.status == "written" and observed.difference.kinds == ("path",)
    assert other.learning_allowed() is False
    # R-D13: rebound hooks retain the explicit attachment declaration.
    resumed = sf.bind("HOST-MARKER", Path.cwd(), "TASK-MARKER", "base", client="codex", phase="repair", attachments=())
    resumed.snapshot("before")
    assert resumed.learning_allowed() is False  # a new hook must not bless the changed bytes


def test_corrupt_saved_manifest_holds_learning(bound, monkeypatch):
    sf = module()
    monkeypatch.setattr(sf.Frame, "_scan", lambda self: manifest())
    bound.snapshot("before")
    bound._state_path().write_text("{}", encoding="utf-8")
    # R-D13: rebound hooks retain the explicit attachment declaration.
    resumed = sf.bind("HOST-MARKER", Path.cwd(), "TASK-MARKER", "base", client="codex", phase="repair", attachments=())
    assert resumed.learning_allowed() is False


def test_state_binding_retries_and_changed_checkpoint_parents(memory_frame):
    frame, _ = memory_frame
    first = frame.bind_state(H, J, H, "new")
    retry = frame.bind_state(H, J, H, "new")
    changed = frame.bind_state(J, J, H, "superseded")
    assert (first.status, retry.status, changed.status) == ("written", "duplicate", "written")
    states = [e for e in stored(frame) if e.kind == "state_bound"]
    assert len(states) == 2 and states[1].data["parent_state_event"] == first.event_id
    assert states[1].data["step_index"] == states[0].data["step_index"] + 1


def test_close_without_trustworthy_end_is_incomplete(memory_frame):
    frame, _ = memory_frame
    frame.open()
    with frame.entry("stop", H, J):
        pass
    assert frame.close(inventories_complete=True, meter_complete=True).status == "written"
    close = stored(frame)[-1]
    assert close.data["end"] == "unknown"
    assert close.data["inventories_complete"] is False and close.data["meter_complete"] is False
    assert "count_mismatch" not in close.missing


def test_observed_drift_stays_held_after_bytes_are_restored(capture, monkeypatch):
    frame, _ = capture
    before = manifest()
    monkeypatch.setattr(frame, "_persist", lambda: None)
    monkeypatch.setattr(frame, "_scan", lambda: before)
    frame.snapshot("before")
    assert frame.learning_allowed() is True
    monkeypatch.setattr(frame, "_scan", lambda: dataclasses.replace(before, set_sha256=J))
    frame.snapshot("after")
    monkeypatch.setattr(frame, "_scan", lambda: before)
    assert frame.learning_allowed() is False


def test_manifest_with_required_shape_but_no_ledger_anchor_is_rejected(monkeypatch):
    """Reject a valid JSON sidecar whose snapshot was removed from the record."""
    import io
    sf = module()
    before = manifest()
    pair = before, WriteResult("written", H)
    body = dict(schema="g6.session_frame.manifest.v1", baseline=sf.Frame._encode_manifest(pair),
                previous=sf.Frame._encode_manifest(pair))
    raw = json.dumps(body).encode()
    path = SimpleNamespace(open=lambda mode: io.BytesIO(raw))
    state_lstat(monkeypatch, path)
    monkeypatch.setattr(sf, "plain_file", lambda path: SimpleNamespace(st_size=len(raw)))
    frame = sf.Frame.__new__(sf.Frame)
    frame._baseline = frame._previous = None
    frame._state_valid, frame._breached = True, False
    frame._state_path = lambda: path
    frame._events = lambda: []
    frame._restore()
    assert frame._state_valid is False


@pytest.mark.parametrize("anchor_status,valid", [("complete", True), ("partial", False)])
def test_saved_manifest_cannot_upgrade_partial_ledger_snapshot(monkeypatch, anchor_status, valid):
    import io
    sf = module()
    before = manifest()
    pair = before, WriteResult("written", H)
    raw = json.dumps(dict(schema="g6.session_frame.manifest.v1", baseline=sf.Frame._encode_manifest(pair),
                          previous=sf.Frame._encode_manifest(pair))).encode()
    path = SimpleNamespace(open=lambda mode: io.BytesIO(raw))
    state_lstat(monkeypatch, path)
    monkeypatch.setattr(sf, "plain_file", lambda path: SimpleNamespace(st_size=len(raw)))
    frame = sf.Frame.__new__(sf.Frame)
    frame._baseline = frame._previous = None
    frame._state_valid, frame._breached = True, False
    frame._state_path = lambda: path
    frame._boundary = EventBoundary(None, H, "c" * 32, J, "repair")
    event = SimpleNamespace(kind="protected_snapshot", event_id=H, task=H, run="c" * 32,
        data=dict(set_sha256=before.set_sha256, manifest_sha256=before.sha256, files=1, bytes=4,
                  moment="before", seq=0, status=anchor_status))
    frame._events = lambda: [event]
    frame._restore()
    assert frame._state_valid is valid


def test_damaged_state_is_not_overwritten_into_a_fresh_baseline(capture, monkeypatch):
    from g6.harness.workflow import _store
    frame, _ = capture
    frame._state_valid = False
    monkeypatch.setattr(frame, "_state_path", lambda: Path("unused.frame.json"))
    monkeypatch.setattr(_store, "plain", lambda path: False)
    writes = []
    monkeypatch.setattr(_store, "write_whole", lambda path, text: writes.append(text))
    try:
        frame._persist()
    except ValueError:
        pass
    assert writes == []


# Repair 1 (review 1 of b868fca2)


def session_again(frame, *, task="TASK-MARKER", host="HOST-MARKER"):
    return module().bind(host, frame.repo, task, "base", client="codex", phase="repair", attachments=())


def snapshots(monkeypatch, value):
    monkeypatch.setattr(module().Frame, "_scan", lambda self: value)


def facts(frame, kind):
    return [e for e in frame._events() if e.kind == kind]


def fail_append(monkeypatch, kind):
    from g6.harness.workflow import record
    original = record.ProjectRecord.append
    def denied(self, event):
        if event.kind == kind:
            raise OSError("append failed")
        return original(self, event)
    monkeypatch.setattr(record.ProjectRecord, "append", denied)


def test_t01_unstored_start_has_no_finish(capture, monkeypatch):
    frame, events = capture
    original = module().typed_writer.append_typed
    def denied(*args, **kwargs):
        return WriteResult("missing", H) if args[3] == "entry_started" else original(*args, **kwargs)
    monkeypatch.setattr(module().typed_writer, "append_typed", denied)
    with frame.entry("stop", H, J) as observed:
        ran = True
    assert ran and observed.start.status == observed.finish.status == "missing"
    assert events == []


def test_t02_record_off_finish_is_missing(bound, monkeypatch):
    home = Path(module().os.environ["G6_HOME"])
    before = {p: p.read_bytes() for p in home.rglob("*") if p.is_file()}
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    with bound.entry("stop", H, J) as observed:
        pass
    assert (observed.start.status, observed.finish.status) == ("off", "missing")
    assert before == {p: p.read_bytes() for p in home.rglob("*") if p.is_file()}


@pytest.mark.parametrize("name,parent,attrs,status,code", [
    ("KeyboardInterrupt", KeyboardInterrupt, {}, "cancelled", "stopped"),
    ("SystemExit", SystemExit, {}, "cancelled", "stopped"),
    ("ExecutionInterrupted", TimeoutError, {"stopped": True}, "cancelled", "stopped"),
    ("ExecutionInterrupted", TimeoutError, {"stopped": False}, "timeout", "budget"),
    ("ContainmentFailure", RuntimeError, {}, "error", "isolation"),
    ("BudgetExhausted", RuntimeError, {}, "refused", "budget"),
    ("TimeoutError", TimeoutError, {}, "timeout", "budget"),
    # LEAD NOTE 2026-12-10 (w2b-p2-fu correction step 2): GeneratorExit is a stop, recorded cancelled/stopped.
    ("GeneratorExit", GeneratorExit, {}, "cancelled", "stopped"),
    ("RuntimeError", RuntimeError, {}, "error", "internal"),
])
@pytest.mark.parametrize("subclass", [False, True])
def test_t03_exception_rows(capture, name, parent, attrs, status, code, subclass):
    frame, events = capture
    cls = type(name, (parent,), attrs)
    if subclass:
        cls = type("Child", (cls,), {})
    error = cls()
    with pytest.raises(cls) as caught:
        with frame.entry("stop", H, J) as observed:
            raise error
    assert caught.value is error
    assert (observed.status, observed.code) == (status, code)
    assert (events[-1].data["status"], events[-1].data["code"]) == (status, code)


def test_t04_session_hold_crosses_task_and_deleted_state(bound, monkeypatch):
    snapshots(monkeypatch, manifest())
    bound.snapshot("before")
    snapshots(monkeypatch, dataclasses.replace(manifest(), entries=()))
    bound.snapshot("after")
    other = session_again(bound, task="another task")
    assert other.learning_allowed() is False
    other.snapshot("before")
    assert other.learning_allowed() is False
    bound._state_path().unlink()
    assert session_again(bound, task="third task").learning_allowed() is False


def test_t05_one_session_baseline_across_tasks(bound, monkeypatch):
    snapshots(monkeypatch, manifest())
    bound.snapshot("before")
    changed = dataclasses.replace(manifest(), entries=(dataclasses.replace(manifest().entries[0], sha256=H),))
    snapshots(monkeypatch, changed)
    other = session_again(bound, task="another task")
    # SC-5 suppresses later prompts; the next Stop observes bytes against the session baseline.
    assert other.snapshot("before").snapshot.status == "duplicate"
    assert other.snapshot("after").difference.kinds == ("bytes",)
    assert len(facts(other, "protected_breach")) == 1 and not other.learning_allowed()


def test_t06_new_host_alone_lifts_hold(bound, monkeypatch):
    snapshots(monkeypatch, manifest())
    bound.snapshot("before")
    snapshots(monkeypatch, dataclasses.replace(manifest(), entries=()))
    bound.snapshot("after")
    snapshots(monkeypatch, manifest())
    assert not session_again(bound, task="another task").learning_allowed()
    fresh = session_again(bound, host="new host")
    fresh.snapshot("before")
    assert fresh.learning_allowed()


def test_t07_save_failure_returns_observation(capture, monkeypatch):
    frame, events = capture
    monkeypatch.setattr(frame, "_persist", lambda: None)
    snapshots(monkeypatch, manifest())
    frame.snapshot("before")
    def denied():
        raise PermissionError("busy")
    monkeypatch.setattr(frame, "_persist", denied)
    snapshots(monkeypatch, dataclasses.replace(manifest(), entries=()))
    seen = frame.snapshot("after")
    assert seen.snapshot.status == "written" and seen.breach.status == "written"
    assert seen.difference.kinds == ("deletion",) and not frame.learning_allowed()
    frame.snapshot("after")
    frame.snapshot("after")
    assert len([e for e in events if e.kind == "protected_breach"]) == 1


def test_t08_new_frame_deduplicates_unsaved_drift(bound, monkeypatch):
    snapshots(monkeypatch, manifest())
    bound.snapshot("before")
    path = bound._state_path()
    path.with_name(path.name + ".part").mkdir()
    snapshots(monkeypatch, dataclasses.replace(manifest(), entries=()))
    bound.snapshot("after")
    newest = facts(bound, "protected_snapshot")[-1]
    other = session_again(bound)
    other.snapshot("after")
    assert facts(other, "protected_snapshot")[-1].data["previous_event"] == newest.event_id
    assert len(facts(other, "protected_breach")) == 1


@pytest.mark.parametrize("failures", [1, 3])
def test_t09_save_retries_and_recovers(capture, monkeypatch, failures):
    frame, _ = capture
    attempts = []
    def save():
        attempts.append(1)
        if len(attempts) <= failures:
            raise PermissionError("busy")
    monkeypatch.setattr(frame, "_persist", save)
    snapshots(monkeypatch, manifest())
    assert frame.snapshot("before").snapshot.status == "written"
    assert len(attempts) == min(3, failures + 1)
    assert frame._unsaved is (failures == 3)
    assert frame.learning_allowed() is True


@pytest.mark.skipif(sys.platform != "win32", reason="Windows open readers can prevent atomic replacement")
def test_t10_open_reader_preserves_observation(bound, monkeypatch):
    snapshots(monkeypatch, manifest())
    bound.snapshot("before")
    with bound._state_path().open("rb"):
        seen = bound.snapshot("after")
    assert seen.snapshot.status == "written" and bound.learning_allowed()


def test_t11_occurrence_replay_and_malformed_id(bound, monkeypatch):
    clock = iter((0, 1, 2, 4))
    monkeypatch.setattr(module().time, "monotonic", lambda: next(clock, 4))
    hook = {"event": "stop", "occurrence_id": J}
    with bound.entry("stop", H, J, occurrence_id=H) as first:
        one = bound.hook(hook)
    with bound.entry("stop", H, J, occurrence_id=H) as again:
        two = bound.hook(hook)
    assert (first.start.status, again.start.status, one.status, two.status) == (
        "written", "duplicate", "written", "duplicate")
    assert (again.finish.status, again.finish.missing) == ("missing", ("retry_mismatch",))
    assert len(facts(bound, "entry_started")) == len(facts(bound, "entry_finished")) == 1
    for _ in range(2):
        with bound.entry("stop", H, J):
            pass
    assert len({e.data["invocation_id"] for e in facts(bound, "entry_started")}) == 3
    with bound.entry("stop", H, J, occurrence_id="malformed") as bad:
        ran = True
    assert ran and bad.start.missing == ("envelope_invalid",) and bad.finish.status == "missing"


def test_t12_open_targets_first_event_with_stale_read(bound, monkeypatch):
    other = session_again(bound, task="second task")
    bound.hook("prompt")
    other.hook("prompt")
    stale = bound._events()
    first = other.open()
    monkeypatch.setattr(bound, "_events", lambda: stale)
    assert bound.open().status == "duplicate"
    third = session_again(bound, task="third task")
    assert third.open().event_id == first.event_id
    assert len(facts(third, "session_open")) == 1
    assert facts(third, "session_open")[0].run == bound.boundary.run


def test_t13_mismatched_open_recovers_duplicate(bound, monkeypatch):
    bound.hook("prompt")
    stale = bound._events()
    first = bound.open(settings_sha256=H)
    reads = iter((stale, bound._events()))
    monkeypatch.setattr(bound, "_events", lambda: next(reads))
    again = bound.open(settings_sha256=J)
    assert (again.status, again.event_id) == ("duplicate", first.event_id)


def test_t14_foreign_damage_is_not_read(bound, monkeypatch):
    snapshots(monkeypatch, manifest())
    foreign = session_again(bound, host="foreign")
    unrelated = session_again(bound, task="foreign task", host="foreign")
    for frame in (foreign, unrelated):
        frame.boundary.record.run_chain(frame.boundary.task, frame.boundary.run).path.write_bytes(b"damaged\n")
    assert bound.open().status == bound.bind_state(H, J, H, "new").status == "written"
    assert bound.snapshot("before").snapshot.status == "written"
    assert bound.close().status == "written"


def test_t15_reader_scope_and_off(memory_frame, monkeypatch):
    frame, _ = memory_frame
    held = frame.boundary.record
    original = held.run_chain
    calls = []
    def traced(task, run):
        calls.append((task, run))
        return original(task, run)
    monkeypatch.setattr(held, "run_chain", traced)
    frame.hook("prompt")
    calls.clear()
    frame._events()
    assert set(calls) == {(frame.boundary.task, frame.boundary.run)}
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    calls.clear()
    assert frame._events() == [] and calls == []
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setattr(held, "run_chain", lambda *args: SimpleNamespace(exists=lambda: False))
    monkeypatch.setattr(module().typed_writer, "_locked", lambda *args: pytest.fail("no gate for absent run"))
    assert frame._events() == []


def test_t16_active_entry_refuses_close(bound):
    import threading
    other = session_again(bound)
    seen = []
    with bound.entry("stop", H, J) as entry:
        assert bound.close().status == other.close().status == "missing"
        thread = threading.Thread(target=lambda: seen.append(bound.close().status))
        thread.start()
        thread.join()
        assert seen == ["missing"] and facts(bound, "session_close") == []
    assert entry.finish.status == "written" and bound.close().status == "written"


def test_t17_nested_review_joins_and_fresh_context_does_not(capture, monkeypatch):
    import contextvars
    frame, events = capture
    install_control(monkeypatch)
    with frame.open_review("stop", H, cleanup_confirmed=True) as outer:
        with frame.open_review("mcp", J, minimum_seconds=999) as inner:
            assert inner is outer and inner.trigger == "stop" and inner.checkpoint_sha256 == H
        with outer.budget.stage(minimum_seconds=0) as stage:
            assert stage is outer.budget
        fresh = contextvars.Context().run(frame.open_review, "mcp", J)
        assert fresh.budget is not outer.budget
    assert len([e for e in events if e.kind == "review_invoked"]) == 1
    assert len([e for e in events if e.kind == "budget_snapshot"]) == 2


def test_t18_interrupted_review_enter_leaves_scope(capture, monkeypatch):
    frame, events = capture
    install_control(monkeypatch)
    original = module().write
    def interrupted(boundary, kind, data, **kwargs):
        if kind == "review_invoked":
            raise KeyboardInterrupt
        return original(boundary, kind, data, **kwargs)
    monkeypatch.setattr(module(), "write", interrupted)
    review = frame.open_review("stop", H, cleanup_confirmed=True)
    with pytest.raises(KeyboardInterrupt):
        review.__enter__()
    budgets = [e for e in events if e.kind == "budget_snapshot"]
    assert len(budgets) == 2 and budgets[-1].data["complete"] is False
    with pytest.raises(ValueError):
        with review.budget.stage(minimum_seconds=0):
            pass
    assert frame.open_review("stop", H) is not review


def test_t19_interrupt_and_cross_context_reset(capture, monkeypatch):
    import contextvars
    frame, events = capture
    sf = module()
    original = sf.write
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt
    monkeypatch.setattr(sf, "write", interrupted)
    with pytest.raises(KeyboardInterrupt):
        with frame.entry("stop", H, J):
            pass
    assert frame.boundary.invocation_id is None and events == []
    assert sf._INVOCATION.get() is None
    monkeypatch.setattr(sf, "write", original)
    context = contextvars.Context()
    entry = frame.entry("stop", H, J)
    context.run(entry.__enter__)
    entry.__exit__(None, None, None)
    assert frame.boundary.invocation_id is None
    assert context.run(lambda: frame.boundary.invocation_id) is None
    used = sf.use(frame)
    context.run(used.__enter__)
    used.__exit__(None, None, None)
    assert sf.current() is None


@pytest.mark.parametrize("place", ["session", "completion_loop", "home"])
@pytest.mark.parametrize("platform", ["windows", "posix"])
def test_t20_links_below_home_refused(bound, monkeypatch, place, platform):
    import os
    from g6.core.storage import PathRefused
    if platform == "windows" and os.name != "nt":
        pytest.skip("junctions are Windows folder links")
    if platform == "posix" and os.name == "nt":
        pytest.skip("this Windows account cannot create symbolic links")
    snapshots(monkeypatch, manifest())
    bound.snapshot("before")
    assert bound.learning_allowed()
    home = Path(os.environ["G6_HOME"])
    folder = bound._state_path().parent
    source = folder if place == "session" else folder.parent if place == "completion_loop" else home
    target = source.with_name(source.name + "-moved")
    before = {p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()}
    source.rename(target)
    if platform == "windows":
        import _winapi
        _winapi.CreateJunction(str(target), str(source))
    else:
        os.symlink(target, source, target_is_directory=True)
    try:
        other = session_again(bound)
        if place == "home":
            assert other.learning_allowed()
        else:
            with pytest.raises(PathRefused):
                other._state_path()
            assert not other.learning_allowed()
            assert before == {p.relative_to(target): p.read_bytes() for p in target.rglob("*") if p.is_file()}
    finally:
        if platform == "windows":
            os.rmdir(source)
        else:
            source.unlink()
        target.rename(source)


def test_t21_unconfigured_is_not_observation(capture, monkeypatch):
    frame, events = capture
    frame.attachments = None
    monkeypatch.setattr(frame, "_scan", lambda: pytest.fail("unconfigured scan"))
    for moment in ("before", "after", "pre_learning"):
        assert frame.snapshot(moment).snapshot.status == "missing"
    assert not frame.learning_allowed() and events == []


@pytest.mark.parametrize("known,word,mode", [
    ({"reason": "measured"}, "seen", "fast"),
    ({"reason": "unseen"}, "unseen", "slow"),
    ({"reason": "missing"}, "unknown", "slow"),
    ({}, "unknown", "slow"),
])
def test_t22_adapter_uses_final_writer_signature(capture, monkeypatch, known, word, mode):
    sf = module()
    frame, events = capture
    registry = object()
    calls = []
    def write_competence(boundary, cell, supplied_registry):
        assert supplied_registry is registry and cell == (H, J)
        calls.append("write_competence")
        return sf.write(boundary, "competence_assessed", dict(scope_id=H, outside_scope=True, n=0, reason="unseen"))
    def competence(cell, supplied_registry):
        assert supplied_registry is registry and cell == (H, J)
        calls.append("competence")
        return known
    def novelty(assessed):
        try:
            return {"measured": "seen", "unseen": "unseen"}.get(assessed.get("reason"), "unknown")
        except Exception:
            return "unknown"
    def selected(boundary, risk, assessed, contradiction, *, competence_event, self_view_event=None):
        assert assessed is known
        assert competence_event == next(e.result.event_id for e in events if e.kind == "competence_assessed")
        assert risk == "low" and contradiction is False and self_view_event is None
        calls.append("write_mode")
        selected_mode, reason = cold(risk, novelty(assessed), contradiction)
        return sf.write(boundary, "mode_selected", dict(mode=selected_mode, router_kind="cold_rule", risk=risk,
            novelty=novelty(assessed), competence_event=competence_event, choice_reason=reason))
    def cold(risk, novelty_word, contradiction):
        assert risk == "low" and novelty_word == word and contradiction is False
        calls.append("cold_mode")
        if risk not in ("low", "medium"):
            return "slow", "risk"
        if novelty_word != "seen":
            return "slow", "novelty"
        if contradiction:
            return "slow", "contradiction"
        return "fast", "fallback"
    monkeypatch.setitem(sys.modules, "g6.harness.control_data", SimpleNamespace(
        feature_cell=lambda *args: (H, J), read_registry=lambda: registry,
        write_competence=write_competence, competence=competence, novelty=novelty,
        write_mode=selected, cold_mode=cold))
    inputs = dict(language="python", ast_kind="function", test_loading="known", risk="low", oracle_mask=0)
    with frame.open_review("mcp", H, cell_inputs=inputs) as review:
        assert review.mode == mode
    assert calls == ["write_competence", "competence", "write_mode", "cold_mode", "cold_mode"]
    assert len([e for e in events if e.kind == "review_invoked"]) == 1


def test_t22_unstored_competence_never_calls_write_mode(capture, monkeypatch):
    # R2-3: removing the adapter's competence gate must expose the orphan mode fact.
    sf = module()
    frame, events = capture
    refused = WriteResult("missing", H, missing=("append_failed",))
    mode_calls = []
    known = {"reason": "measured"}
    def selected(boundary, risk, assessed, contradiction, *, competence_event, self_view_event=None):
        mode_calls.append(competence_event)
        return sf.write(boundary, "mode_selected", dict(mode="fast", router_kind="cold_rule", risk=risk,
            novelty="seen", competence_event=competence_event, choice_reason="fallback"))
    monkeypatch.setitem(sys.modules, "g6.harness.control_data", SimpleNamespace(
        feature_cell=lambda *args: (H, J), read_registry=lambda: {},
        write_competence=lambda boundary, cell, registry: refused,
        competence=lambda cell, registry: known, novelty=lambda assessed: "seen",
        write_mode=selected, cold_mode=lambda risk, word, contradiction: ("fast", "fallback")))
    inputs = dict(language="python", ast_kind="function", test_loading="known", risk="low", oracle_mask=0)
    with frame.open_review("mcp", H, cell_inputs=inputs) as review:
        assert review.mode == "slow" and review.competence is refused
    assert mode_calls == []
    assert not any(e.kind == "mode_selected" for e in events)


def test_t23_decoder_and_name_inventory():
    source = Path(module().__file__).read_text(encoding="utf-8")
    for word in ("json.loads", "json.load", "isabs", "is_absolute", "PYTHONPATH", "sys.path",
                 "read_retained", "write_retained"):
        assert word not in source


def test_t24_contract_words():
    import re
    text = Path("docs/product_global_specs/w4_frame_contract.md").read_text(encoding="utf-8")
    assert "Limit: a closed session records nothing more; a host that resumes a session under the same id after its close is not recorded." in text.replace("\n", " ")
    assert not re.search(r"\b(?:re|un|pre|non|self|auto|co|counter)?verif\w*", text, re.I)


def test_m07_unstored_competence_selects_nothing(capture, monkeypatch):
    sf = module()
    frame, events = capture
    install_control(monkeypatch)
    original = sf._control
    def unstored(*args):
        mode, assessed, result = original(*args)
        return mode, dataclasses.replace(assessed, status="missing"), result
    monkeypatch.setattr(sf, "_control", unstored)
    with frame.open_review("stop", H) as review:
        assert review.mode == "slow" and review.mode_result is None and review.invoked is None
    assert not any(e.kind == "review_invoked" for e in events)


def test_m10_left_review_cannot_be_entered(capture):
    review = capture[0].open_review("stop", H)
    with review:
        pass
    with pytest.raises(ValueError):
        review.__enter__()


def test_m11_cleanup_must_be_confirmed(capture):
    frame, events = capture
    with frame.open_review("stop", H):
        pass
    assert events[-1].data["complete"] is False
    with frame.open_review("stop", H, cleanup_confirmed=True):
        pass
    assert events[-1].data["complete"] is True


def test_m12_unstored_budget_does_not_invoke(capture, monkeypatch):
    sf = module()
    frame, events = capture
    install_control(monkeypatch)
    original = sf.typed_writer.append_typed
    def refused(*args, **kwargs):
        return WriteResult("missing", H) if args[3] == "budget_snapshot" else original(*args, **kwargs)
    monkeypatch.setattr(sf.typed_writer, "append_typed", refused)
    with frame.open_review("stop", H) as review:
        assert review.invoked is None
    assert not any(e.kind == "review_invoked" for e in events)


def test_m13_only_own_frame_sees_invocation(capture):
    frame, _ = capture
    other = module().Frame(frame.boundary, frame.repo, frame.task)
    with frame.entry("stop", H, J):
        assert frame.boundary.invocation_id and other.boundary.invocation_id is None


def test_m13_same_occurrence_in_two_frames_keeps_context_owner(capture):
    frame, _ = capture
    other = module().Frame(frame.boundary, frame.repo, frame.task)
    with frame.entry("stop", H, J, occurrence_id=H):
        invocation = frame.boundary.invocation_id
        with other.entry("stop", H, J, occurrence_id=H):
            assert other.boundary.invocation_id == invocation
            assert frame.boundary.invocation_id is None
        assert frame.boundary.invocation_id == invocation


def test_m14_foreign_session_in_own_run_is_filtered(memory_frame, monkeypatch):
    frame, events = memory_frame
    frame.hook("prompt")
    events.append(dataclasses.replace(events[0], data={**events[0].data, "session_id": H}))
    assert len(frame._events()) == 1


def test_m15_open_in_later_run_is_found(bound):
    other = session_again(bound, task="second task")
    first = other.open()
    assert bound.open().event_id == first.event_id
    assert bound.open().status == "duplicate" and len(facts(other, "session_open")) == 1


def test_m15_existing_open_in_another_run(capture, monkeypatch):
    frame, events = capture
    existing = SimpleNamespace(kind="session_open", event_id=H, missing=(), task=H, run="d" * 32, data={"seq": 7})
    monkeypatch.setattr(frame, "_events", lambda: [existing])
    result = frame.open()
    assert (result.status, result.event_id) == ("duplicate", H) and events == []


def test_m18_failed_body_is_never_completed(capture):
    frame, events = capture
    with pytest.raises(RuntimeError):
        with frame.entry("stop", H, J) as observed:
            raise RuntimeError
    assert (observed.status, observed.code) == ("error", "internal")
    assert events[-1].data["status"] == "error"


def test_m19_timeout_is_budget(capture):
    frame, _ = capture
    with pytest.raises(TimeoutError):
        with frame.entry("stop", H, J) as observed:
            raise TimeoutError
    assert (observed.status, observed.code) == ("timeout", "budget")


def test_m24_changed_status_advances_state(memory_frame):
    frame, _ = memory_frame
    first = frame.bind_state(H, J, H, "new")
    second = frame.bind_state(H, J, H, "resumed")
    assert (first.status, second.status) == ("written", "written")
    state = facts(frame, "state_bound")[-1]
    assert state.data["step_index"] == 1 and state.data["parent_state_event"] == first.event_id


def test_m26_close_returns_held_event(memory_frame):
    frame, _ = memory_frame
    first, again = frame.close(), frame.close()
    assert (again.status, again.event_id) == ("duplicate", first.event_id)


def test_m28_untrusted_end_is_unknown(memory_frame):
    frame, _ = memory_frame
    frame.close(end="normal", inventories_complete=True, meter_complete=True)
    assert facts(frame, "session_close")[0].data["end"] == "unknown"


def test_m29_unconfigured_never_observes(capture, monkeypatch):
    test_t21_unconfigured_is_not_observation(capture, monkeypatch)


def test_m30_session_link_refused(bound, monkeypatch):
    test_t20_links_below_home_refused(bound, monkeypatch, "session", "windows" if sys.platform == "win32" else "posix")


def test_m30_unresolved_state_path_protocol(capture, monkeypatch):
    from g6.core.storage import PathRefused
    sf = module()
    frame, _ = capture
    home = Path.cwd() / ".build" / "path-protocol"
    monkeypatch.setattr(sf, "state_path", lambda: home)
    def checked(root, relative, *, refuse_links=False):
        assert root == home
        assert relative.parts[0] == "completion_loop"
        assert relative.parts[1] == hashlib.sha256(frame.session_id.encode()).hexdigest()[:32]
        if refuse_links:
            raise PathRefused("linked component")
        return root / relative
    monkeypatch.setattr(sf, "contained", checked)
    with pytest.raises(PathRefused):
        frame._state_path()


def test_m33_saved_baseline_needs_first_before(bound, monkeypatch):
    snapshots(monkeypatch, manifest())
    bound.snapshot("before")
    bound._state_path().unlink()
    snapshots(monkeypatch, dataclasses.replace(manifest(), entries=()))
    other = session_again(bound)
    other.snapshot("before")
    assert not session_again(bound).learning_allowed()


def test_m33_later_before_cannot_anchor_saved_baseline(monkeypatch):
    import io
    sf = module()
    frame = sf.Frame.__new__(sf.Frame)
    value = manifest()
    pair = value, WriteResult("written", J)
    raw = json.dumps(dict(schema="g6.session_frame.manifest.v1", baseline=sf.Frame._encode_manifest(pair),
        previous=sf.Frame._encode_manifest(pair))).encode()
    frame._baseline = frame._previous = None
    frame._state_valid, frame._breached = True, False
    path = SimpleNamespace(open=lambda mode: io.BytesIO(raw))
    frame._state_path = lambda: path
    data = dict(status="complete", set_sha256=value.set_sha256, manifest_sha256=value.sha256,
                files=1, bytes=4, moment="before")
    frame._events = lambda: [SimpleNamespace(kind="protected_snapshot", event_id=ident,
        data={**data, "seq": seq}) for ident, seq in ((H, 0), (J, 1))]
    state_lstat(monkeypatch, path)
    monkeypatch.setattr(sf, "plain_file", lambda path: SimpleNamespace(st_size=len(raw)))
    frame._restore()
    assert not frame._state_valid and frame._baseline is None


def test_m34_recorded_hold_survives_restored_bytes(bound, monkeypatch):
    test_t06_new_host_alone_lifts_hold(bound, monkeypatch)


def test_m34_hold_restores_before_missing_state(monkeypatch):
    sf = module()
    frame = sf.Frame.__new__(sf.Frame)
    frame._baseline = frame._previous = None
    frame._state_valid, frame._breached = True, False
    path = Path("missing.frame.json")
    frame._state_path = lambda: path
    frame._events = lambda: [SimpleNamespace(kind="protected_breach", data={"action": "stop_improvement"})]
    state_lstat(monkeypatch, path, lambda: False)
    frame._restore()
    assert frame._breached and frame._state_valid


def test_m38_unstored_baseline_is_not_replaced(capture, monkeypatch):
    frame, _ = capture
    snapshots(monkeypatch, manifest())
    monkeypatch.setattr(frame, "_persist", lambda: None)
    frame._baseline = (manifest(), WriteResult("missing", H))
    frame.snapshot("before")
    assert frame._baseline[1].status == "missing"


def test_m40_learning_switch_is_checked_inside_reuse(capture, monkeypatch):
    frame, _ = capture
    snapshots(monkeypatch, manifest())
    monkeypatch.setattr(frame, "_persist", lambda: None)
    frame.snapshot("before")
    assert frame.learning_allowed()
    monkeypatch.setenv("G6_LEARNING", "off")
    assert not frame.learning_allowed()


def test_m41_unstored_pre_learning_holds(capture, monkeypatch):
    sf = module()
    frame, _ = capture
    snapshots(monkeypatch, manifest())
    monkeypatch.setattr(frame, "_persist", lambda: None)
    frame.snapshot("before")
    monkeypatch.setattr(sf, "record_snapshot", lambda *args, **kwargs: sf.SnapshotObservation(WriteResult("missing", H)))
    assert not frame.learning_allowed()


def test_m43_unstored_baseline_holds(capture, monkeypatch):
    frame, _ = capture
    snapshots(monkeypatch, manifest())
    monkeypatch.setattr(frame, "_persist", lambda: None)
    frame._baseline = manifest(), WriteResult("missing", H)
    assert not frame.learning_allowed()


@pytest.fixture
def scan_frame(capture, monkeypatch, tool_inventory_store):
    """Counting foundation stand-ins; no real composition or package hashing."""
    from g6.self_training.merge_gate import ProtectedSet
    sf = module()
    frame, events = capture
    frame.boundary.record.root = Path.cwd() / ".build" / "scan-record"
    inventory = sf.protection.ProtectedInventory(frame.protection_root.absolute(),
        ProtectedSet(("g6/*",), (), complete=True), (), str(frame.boundary.record.root.parent.absolute()),
        ("g6/pinned.py",), "complete")
    value = dataclasses.replace(manifest(), set_sha256=inventory.sha256)
    calls = []
    def compose(*args, **kwargs):
        calls.append("compose")
        return inventory
    def scan(supplied):
        assert supplied is inventory
        calls.append("scan")
        return value
    def rescan(supplied, **kwargs):
        assert supplied == inventory
        calls.append("rescan")
        return SimpleNamespace(outcome="hashed", manifest=value)
    monkeypatch.setattr(sf.protection, "compose_protected_set", compose)
    monkeypatch.setattr(sf.protection, "scan_manifest", scan)
    monkeypatch.setattr(sf.protection, "rescan", rescan, raising=False)
    monkeypatch.setattr(frame, "_persist", lambda: None)
    # Inventory IO is tested separately with the real record and paths.
    monkeypatch.setattr(frame, "_load_inventory", lambda: frame._composition, raising=False)
    monkeypatch.setattr(frame, "_save_inventory", lambda *args: None, raising=False)
    return frame, events, calls, inventory, value


def test_sc_first_prompt_then_later_prompt(scan_frame):
    frame, events, calls, _, _ = scan_frame
    first = frame.snapshot("before")
    again = frame.snapshot("before")
    assert calls == ["compose", "scan"]
    assert (again.snapshot.status, again.snapshot.event_id) == ("duplicate", first.snapshot.event_id)
    assert len(events) == 1


def test_sc_stop_hashes_without_composition(scan_frame):
    frame, events, calls, _, value = scan_frame
    frame.snapshot("before")
    calls.clear()
    seen = frame.snapshot("after")
    assert calls == ["rescan"] and seen.snapshot.status == "written" and seen.breach is None
    assert events[-1].data["manifest_sha256"] == value.sha256


@pytest.mark.parametrize("outcome", ["recompose", "changed", "raises", "absent"])
def test_sc_stop_falls_back_to_fresh_composition(scan_frame, monkeypatch, outcome):
    frame, events, calls, _, value = scan_frame
    frame.snapshot("before")
    calls.clear()
    def fallback(*args, **kwargs):
        if outcome == "raises":
            raise OSError
        return SimpleNamespace(outcome="hashed" if outcome == "changed" else "recompose",
            manifest=dataclasses.replace(value, entries=()))
    if outcome == "absent":
        monkeypatch.delattr(module().protection, "rescan")
    else:
        monkeypatch.setattr(module().protection, "rescan", fallback)
    frame.snapshot("after")
    assert calls == ["compose", "scan"] and events[-1].data["manifest_sha256"] == value.sha256


def test_sc_latest_complete_composition_is_reused(scan_frame, monkeypatch):
    frame, _, calls, inventory, value = scan_frame
    frame.snapshot("before")
    changed = dataclasses.replace(value, entries=(dataclasses.replace(value.entries[0], sha256=H),))
    monkeypatch.setattr(module().protection, "scan_manifest", lambda supplied: changed)
    monkeypatch.setattr(module().protection, "rescan", lambda *args, **kwargs: SimpleNamespace(
        outcome="hashed", manifest=changed))
    assert frame.snapshot("after").breach.status == "written"
    assert frame._composition == (inventory, changed)
    calls.clear()
    assert frame.snapshot("after").breach is None and calls == []


def test_sc_learning_reuse_window_and_switches(scan_frame, monkeypatch):
    frame, events, calls, _, _ = scan_frame
    frame.snapshot("before")
    calls.clear()
    assert frame.learning_allowed() and frame.learning_allowed()
    assert calls == ["rescan"] and len([e for e in events if e.data.get("moment") == "pre_learning"]) == 1
    monkeypatch.setenv("G6_LEARNING", "off")
    assert not frame.learning_allowed() and calls == ["rescan"]
    monkeypatch.delenv("G6_LEARNING")
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "off")
    assert not frame.learning_allowed()
    monkeypatch.delenv("G6_PROTECTED_MONITOR")
    assert frame.learning_allowed() and calls == ["rescan", "rescan"]
    monkeypatch.setattr(module(), "PRE_LEARNING_REUSE_SECONDS", 0.0)
    assert frame.learning_allowed() and frame.learning_allowed()
    assert calls == ["rescan"] * 4
    frame.snapshot("after")
    assert frame.learning_allowed() and calls == ["rescan"] * 6


def test_sc_partial_baseline_speaks_once(capture, monkeypatch):
    frame, events = capture
    calls = []
    monkeypatch.setattr(frame, "_persist", lambda: None)
    monkeypatch.setattr(frame, "_scan", lambda: calls.append(1) or dataclasses.replace(manifest(), status="partial"))
    first = frame.snapshot("before")
    assert first.snapshot.status == "written"
    assert frame.snapshot("before").snapshot.status == "duplicate"
    assert frame.snapshot("after").snapshot.status == "missing"
    assert not frame.learning_allowed() and calls == [1] and len(events) == 1


def test_sc_monitor_off_first_before_keeps_learning_held(capture, monkeypatch):
    # Review 2's scoped Limit: switching the monitor on cannot replace the first baseline.
    frame, events = capture
    calls = []
    monkeypatch.setattr(frame, "_persist", lambda: None)
    monkeypatch.setattr(frame, "_scan", lambda: calls.append(1) or manifest())
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "off")
    first = frame.snapshot("before")
    assert first.snapshot.status == "off" and events == []
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "on")
    assert frame.snapshot("after").snapshot.status == "missing"
    assert frame.learning_allowed() is False and calls == [1]
    assert frame.snapshot("before").snapshot.status == "written"
    assert frame.learning_allowed() is False and calls == [1, 1]
    assert frame._baseline[1] is first.snapshot
    assert [e.data["moment"] for e in events if e.kind == "protected_snapshot"] == ["before"]


@pytest.mark.parametrize("damage", ["missing", "json", "seventh", "paths", "pattern", "oversize", "hardlink"])
def test_sc_inventory_is_anchored_and_optional(bound, monkeypatch, damage):
    from g6.self_training.merge_gate import ProtectedSet
    sf = module()
    inventory = sf.protection.ProtectedInventory(bound.protection_root.absolute(),
        ProtectedSet(("g6/*",), (), complete=True), (), str(bound.boundary.record.root.parent.absolute()),
        ("g6/pinned.py",), "complete")
    value = dataclasses.replace(manifest(), set_sha256=inventory.sha256)
    monkeypatch.setattr(sf.protection, "compose_protected_set", lambda *args, **kwargs: inventory)
    monkeypatch.setattr(sf.protection, "scan_manifest", lambda *args: value)
    bound.snapshot("before")
    path = bound._inventory_path()
    raw = path.read_bytes()
    assert str(bound.protection_root).encode() not in raw
    assert str(bound.boundary.record.root.parent).encode() not in raw
    extra = None
    try:
        if damage == "missing":
            path.unlink()
        elif damage == "json":
            path.write_bytes(b"{")
        elif damage == "oversize":
            monkeypatch.setattr(sf, "_MAX_MANIFEST_BYTES", len(raw) - 1)
        elif damage == "hardlink":
            extra = path.with_name("extra.json")
            sf.os.link(path, extra)
        else:
            body = json.loads(raw)
            if damage == "seventh":
                body["extra"] = []
            elif damage == "paths":
                body["paths"] = []
            else:
                body["patterns"] = ["other/*"]
            path.write_text(json.dumps(body), encoding="utf-8")
        monkeypatch.setattr(sf.protection, "rescan", lambda *args, **kwargs: pytest.fail("unanchored inventory"), raising=False)
        assert bound._load_inventory() is None
        # Restore the cap before reading manifest state; corrupt inventory alone never holds learning.
        monkeypatch.setattr(sf, "_MAX_MANIFEST_BYTES", 16 * 1024 * 1024)
        if damage == "oversize":
            # With the cap restored the saved inventory is valid and anchored again, so the frame may rescan: drop the
            # stand-in that pinned "never rescan an unanchored inventory" (the frame falls back to a full composition).
            monkeypatch.delattr(sf.protection, "rescan", raising=False)
        assert bound.learning_allowed()
    finally:
        if extra is not None and extra.exists():
            extra.unlink()


def test_t23_oversized_integer_holds_without_raising(monkeypatch):
    import io
    sf = module()
    frame = sf.Frame.__new__(sf.Frame)
    frame._baseline = frame._previous = None
    frame._state_valid, frame._breached = True, False
    prior = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(640)
    try:
        raw = b'{"schema":' + b'9' * 641 + b'}'
        frame._events = lambda: []
        path = SimpleNamespace(open=lambda mode: io.BytesIO(raw))
        frame._state_path = lambda: path
        state_lstat(monkeypatch, path)
        monkeypatch.setattr(sf, "plain_file", lambda path: SimpleNamespace(st_size=len(raw)))
        frame._restore()
        assert not frame._state_valid and frame._baseline is None
    finally:
        sys.set_int_max_str_digits(prior)


def test_t11_memory_replay_pairs_and_keeps_first_finish(memory_frame, monkeypatch):
    frame, events = memory_frame
    clock = iter((0, 1, 2, 4))
    monkeypatch.setattr(module().time, "monotonic", lambda: next(clock))
    hook = {"event": "stop", "occurrence_id": J}
    with frame.entry("stop", H, J, occurrence_id=H) as first:
        one = frame.hook(hook)
    with frame.entry("stop", H, J, occurrence_id=H) as again:
        two = frame.hook(hook)
    assert (first.start.status, again.start.status, one.status, two.status) == (
        "written", "duplicate", "written", "duplicate")
    assert (again.finish.status, again.finish.missing) == ("missing", ("retry_mismatch",))
    assert len(events) == 3
    assert len({e.data["invocation_id"] for e in events}) == 1


def test_t12_open_uses_first_session_event(capture, monkeypatch):
    frame, events = capture
    first = SimpleNamespace(kind="hook_observed", task=J, run="d" * 32, data={"seq": 0})
    later = SimpleNamespace(kind="hook_observed", task=H, run="c" * 32, data={"seq": 1})
    monkeypatch.setattr(frame, "_events", lambda: [later, first])
    assert frame.open().status == "written"
    assert events[-1].kw["occurrence_id"] == module().digest(["g6.session_frame.open.v1", frame.session_id])
    # Observe the actual boundary passed to the writer, independently of the event body.
    seen = []
    original = module().write
    def traced(boundary, *args, **kwargs):
        seen.append((boundary.task, boundary.run))
        return original(boundary, *args, **kwargs)
    monkeypatch.setattr(module(), "write", traced)
    frame.open()
    assert seen == [(J, "d" * 32)]


def test_t13_open_rereads_mismatch(capture, monkeypatch):
    frame, _ = capture
    existing = SimpleNamespace(kind="session_open", event_id=H, data={"seq": 0}, missing=())
    reads = iter(([], [existing]))
    monkeypatch.setattr(frame, "_events", lambda: next(reads))
    monkeypatch.setattr(module(), "write", lambda *args, **kwargs: WriteResult("missing", missing=("retry_mismatch",)))
    result = frame.open()
    assert (result.status, result.event_id) == ("duplicate", H)


def test_t16_active_entry_refuses_close_before_read(capture, monkeypatch):
    import contextvars
    frame, _ = capture
    other = module().Frame(frame.boundary, frame.repo, frame.task)
    monkeypatch.setattr(frame, "_events", lambda: pytest.fail("active entry must refuse before reading"))
    monkeypatch.setattr(other, "_events", lambda: pytest.fail("same context entry must refuse before reading"))
    with frame.entry("stop", H, J):
        assert frame.close().status == other.close().status == "missing"
        assert contextvars.Context().run(frame.close).status == "missing"


@pytest.mark.parametrize("fact", ["protected_snapshot", "protected_breach"])
def test_t04_hold_restored_before_absent_manifest(monkeypatch, fact):
    sf = module()
    frame = sf.Frame.__new__(sf.Frame)
    frame._baseline = frame._previous = None
    frame._state_valid, frame._breached = True, False
    path = Path("missing.frame.json")
    frame._state_path = lambda: path
    data = {"action": "stop_improvement"} if fact == "protected_breach" else {"status": "changed", "seq": 0}
    frame._events = lambda: [SimpleNamespace(kind=fact, data=data)]
    state_lstat(monkeypatch, path, lambda: False)
    frame._restore()
    assert frame._breached and frame._state_valid


@pytest.mark.parametrize("damage", ["none", "latest", "json", "seventh", "paths", "pattern", "oversize", "linked"])
def test_sc_inventory_decode_is_optional_and_anchored(scan_frame, monkeypatch, damage):
    import io
    sf = module()
    frame, _, _, inventory, value = scan_frame
    monkeypatch.setattr(frame, "_load_inventory", sf.Frame._load_inventory.__get__(frame))
    # A pure reader check, independent of the disk integration test above.
    frame._state_valid = True
    frame._baseline = frame._previous = (value, WriteResult("written", H))
    if damage == "latest":
        frame._baseline = (manifest(), WriteResult("written", J))
    body = dict(schema="g6.session_frame.inventory.v1", patterns=["g6/*"], bound=[],
                complete=True, attachments=[], paths=["g6/pinned.py"])
    if damage == "seventh":
        body["extra"] = []
    elif damage == "paths":
        body["paths"] = []
    elif damage == "pattern":
        body["patterns"] = ["other/*"]
    raw = b"{" if damage == "json" else json.dumps(body).encode()
    path = SimpleNamespace(open=lambda mode: io.BytesIO(raw))
    monkeypatch.setattr(frame, "_inventory_path", lambda: path)
    if damage == "linked":
        def refused(path):
            raise ValueError("not a plain file")
        monkeypatch.setattr(sf, "plain_file", refused)
    else:
        monkeypatch.setattr(sf, "plain_file", lambda path: SimpleNamespace(st_size=len(raw)))
    if damage == "oversize":
        monkeypatch.setattr(sf, "_MAX_MANIFEST_BYTES", len(raw) - 1)
    loaded = frame._load_inventory()
    assert (loaded == (inventory, value)) if damage in ("none", "latest") else loaded is None
    assert frame._state_valid and not frame._breached


def test_sc_inventory_save_roundtrip_without_io(scan_frame, monkeypatch):
    import io
    from g6.harness.workflow import _store
    sf = module()
    frame, _, _, inventory, value = scan_frame
    frame.snapshot("before")
    path = Path("optional.inventory.json")
    saved = []
    monkeypatch.setattr(frame, "_inventory_path", lambda: path)
    monkeypatch.setattr(_store, "plain", lambda path: False)
    monkeypatch.setattr(_store, "write_whole", lambda path, body: saved.append(body))
    monkeypatch.setattr(frame, "_save_inventory", sf.Frame._save_inventory.__get__(frame))
    frame._save_inventory(sf.SnapshotObservation(WriteResult("written", H)))
    assert len(saved) == 1
    body = json.loads(saved[0])
    assert set(body) == {"schema", "patterns", "bound", "complete", "attachments", "paths"}
    assert str(frame.protection_root) not in saved[0]
    assert str(frame.boundary.record.root.parent) not in saved[0]
    raw = saved[0].encode()
    monkeypatch.setattr(frame, "_inventory_path", lambda: SimpleNamespace(open=lambda mode: io.BytesIO(raw)))
    monkeypatch.setattr(sf, "plain_file", lambda path: SimpleNamespace(st_size=len(raw)))
    monkeypatch.setattr(frame, "_load_inventory", sf.Frame._load_inventory.__get__(frame))
    assert frame._load_inventory() == (inventory, value)


def test_sc_new_frame_later_prompt_preserves_saved_inventory(bound, monkeypatch):
    from g6.self_training.merge_gate import ProtectedSet
    sf = module()
    calls = []
    inventory = sf.protection.ProtectedInventory(bound.protection_root.absolute(),
        ProtectedSet(("g6/*",), (), complete=True), (), str(bound.boundary.record.root.parent.absolute()),
        ("g6/pinned.py",), "complete")
    value = dataclasses.replace(manifest(), set_sha256=inventory.sha256)
    monkeypatch.setattr(sf.protection, "compose_protected_set", lambda *args, **kwargs: calls.append("compose") or inventory)
    monkeypatch.setattr(sf.protection, "scan_manifest", lambda supplied: calls.append("scan") or value)
    monkeypatch.setattr(sf.protection, "rescan", lambda *args, **kwargs: calls.append("rescan") or
                        SimpleNamespace(outcome="hashed", manifest=value), raising=False)
    first = bound.snapshot("before")
    assert first.snapshot.status == "written" and calls == ["compose", "scan"]
    path = bound._inventory_path()
    raw = path.read_bytes()
    calls.clear()
    other = session_again(bound)
    again = other.snapshot("before")
    assert (again.snapshot.status, again.snapshot.event_id) == ("duplicate", first.snapshot.event_id)
    assert calls == [] and len(facts(other, "protected_snapshot")) == 1
    assert path.read_bytes() == raw
    assert other.snapshot("after").snapshot.status == "written" and calls == ["rescan"]


def test_t21_bind_forwards_configuration_and_keeps_old_call(bound, tmp_path):
    sf = module()
    root = tmp_path / "installation"
    configured = sf.bind("configured", bound.repo, bound.task, "base", client="codex", phase="repair",
                         protection_root=root, attachments=("a",))
    assert configured is not None and configured.protection_root == root and configured.attachments == ("a",)
    default = sf.bind("old-call", bound.repo, bound.task, "base", client="codex", phase="repair")
    assert default is not None and default.attachments is None


def test_t15_only_accounted_runs_are_read(memory_frame, monkeypatch):
    sf = module()
    frame, _ = memory_frame
    held = frame.boundary.record
    own = (frame.boundary.task, frame.boundary.run)
    accounted = (J, "d" * 32)
    usage = {"runs": [[task, int(run, 16)] for task, run in (own, accounted)]}
    monkeypatch.setattr(sf.typed_writer, "load_accounting", lambda *args: usage)
    calls = []
    original = held.run_chain
    def scoped(task, run):
        assert (task, run) in (own, accounted), "foreign run was opened"
        calls.append((task, run))
        return original(task, run)
    monkeypatch.setattr(held, "run_chain", scoped)
    monkeypatch.setattr(held, "events", lambda **kwargs: pytest.fail("project-wide read"))
    held.runs = lambda *args: ("e" * 32, "f" * 32, "0" * 32)
    assert frame._events() == []
    assert calls == [own, *sorted((own, accounted))]


# Repair 3 (review 3 of 43fdf9ea)


def test_r3_2_uncounted_interrupt_preserves_entry_counts(memory_frame, monkeypatch):
    frame, _ = memory_frame
    lock = frame._entry_lock

    class InterruptOnce:
        armed = True

        def __enter__(self):
            if self.armed:
                self.armed = False
                raise KeyboardInterrupt
            return lock.__enter__()

        def __exit__(self, *exc):
            return lock.__exit__(*exc)

    interrupted = InterruptOnce()
    monkeypatch.setattr(frame, "_entry_lock", interrupted)
    with pytest.raises(KeyboardInterrupt):
        with frame.entry("stop", H, J, occurrence_id=H):
            pytest.fail("interrupted entry dispatched")
    assert dict(frame._entries) == {}
    with frame.entry("stop", H, J, occurrence_id=H):
        invocation = frame.boundary.invocation_id
        interrupted.armed = True
        with pytest.raises(KeyboardInterrupt):
            with frame.entry("stop", H, J, occurrence_id=H):
                pytest.fail("interrupted nested entry dispatched")
        assert dict(frame._entries) == {invocation: 1}
        assert frame.close().status == "missing"
        assert frame.boundary.invocation_id == invocation
    assert dict(frame._entries) == {}
    assert frame.close().status == "written"


def test_r3_1_unstored_drift_hold_survives_state_roundtrip(memory_writer, monkeypatch):
    """Exercise real state encoding/restoring with byte IO stand-ins, no disk or scan."""
    import io
    from g6.harness.workflow import _store
    sf = module()
    held, events, _, _ = memory_writer
    saved = []
    path = SimpleNamespace(name="session.frame.json", with_name=lambda name: path,
                           open=lambda mode: io.BytesIO(saved[-1].encode()))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setattr(sf.Frame, "_state_path", lambda self: path)
    state_lstat(monkeypatch, path, lambda: bool(saved))
    monkeypatch.setattr(sf, "plain_file", lambda candidate: SimpleNamespace(st_size=len(saved[-1].encode())))
    monkeypatch.setattr(_store, "plain", lambda candidate: False)
    monkeypatch.setattr(_store, "write_whole", lambda candidate, body: saved.append(body))
    snapshots(monkeypatch, manifest())
    boundary = EventBoundary(held, H, "c" * 32, J, "repair")
    first = sf.Frame(boundary, Path.cwd(), H, attachments=())
    assert first.snapshot("before").snapshot.status == "written"
    snapshots(monkeypatch, dataclasses.replace(manifest(), entries=()))
    with monkeypatch.context() as failure:
        def denied(event):
            raise OSError("snapshot append failed")
        failure.setattr(held, "append", denied)
        seen = first.snapshot("after")
    assert seen.snapshot.status == "missing" and seen.difference.kinds
    assert first.learning_allowed() is False
    snapshots(monkeypatch, manifest())
    later = sf.Frame(boundary, Path.cwd(), H, attachments=())
    assert later.learning_allowed() is False
    assert json.loads(saved[-1])["held"] is True
    assert later.snapshot("after").snapshot.status == "written"
    assert json.loads(saved[-1])["held"] is True
    assert sf.Frame(boundary, Path.cwd(), H, attachments=()).learning_allowed() is False
    assert len([event for event in events if event.kind == "protected_snapshot"]) == 2


# Follow-up (review 4 of 67e74604)


@pytest.fixture
def unsaved_frames(memory_writer, monkeypatch):
    """Real frame/writer decisions and state encoding, with only byte IO in memory."""
    import io
    from g6.harness.workflow import _store

    sf = module()
    held, _, _, _ = memory_writer
    saved = []
    path = SimpleNamespace(name="session.frame.json", with_name=lambda name: path,
                           open=lambda mode: io.BytesIO(saved[-1].encode()))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setattr(sf.Frame, "_state_path", lambda self: path)
    state_lstat(monkeypatch, path, lambda: bool(saved))
    monkeypatch.setattr(sf, "plain_file", lambda candidate: SimpleNamespace(st_size=len(saved[-1].encode())))
    monkeypatch.setattr(_store, "plain", lambda candidate: False)
    monkeypatch.setattr(_store, "write_whole", lambda candidate, body: saved.append(body))
    snapshots(monkeypatch, manifest())
    boundary = EventBoundary(held, H, "c" * 32, J, "repair")

    def new_frame():
        return sf.Frame(boundary, Path.cwd(), H, attachments=())

    return new_frame, saved


@pytest.fixture
def persisted_frames(unsaved_frames):
    new_frame, saved = unsaved_frames
    first = new_frame()
    assert first.snapshot("before").snapshot.status == "written"
    return first, new_frame, saved


def test_r4_1_failed_save_cannot_clear_another_frames_saved_hold(persisted_frames, monkeypatch):
    """A stale unsaved frame must merge the saved hold before it writes again."""
    _, new_frame, saved = persisted_frames
    sf = module()
    server = new_frame()
    persist = server._persist
    calls = []

    def fails_three_times():
        calls.append(1)
        if len(calls) <= 3:
            raise OSError("simulated state save failure")
        return persist()

    monkeypatch.setattr(server, "_persist", fails_three_times)
    assert server.snapshot("after").snapshot.status == "written"
    assert calls == [1, 1, 1] and server._unsaved is True and server._held is False
    hook = new_frame()
    snapshots(monkeypatch, dataclasses.replace(manifest(), entries=()))
    with monkeypatch.context() as failure:
        original = sf.write

        def unstored(boundary, kind, data, **kwargs):
            if kind == "protected_snapshot":
                return WriteResult("missing", missing=("append_failed",))
            return original(boundary, kind, data, **kwargs)

        failure.setattr(sf, "write", unstored)
        seen = hook.snapshot("after")
    assert seen.snapshot.status == "missing" and seen.difference.kinds == ("deletion",)
    assert json.loads(saved[-1])["held"] is True
    snapshots(monkeypatch, manifest())
    assert server.snapshot("after").snapshot.status == "written"
    assert len(calls) == 4 and server._unsaved is False
    assert json.loads(saved[-1])["held"] is True, "stale frame cleared the saved hold"
    assert server._held is True and server._breached is True
    assert (server.learning_allowed(), new_frame().learning_allowed()) == (False, False)


def rewrite_saved_state(saved, edit):
    body = json.loads(saved[-1])
    edit(body)
    saved.append(json.dumps(body))


def test_pin_three_field_state_reads_as_not_held(persisted_frames):
    first, new_frame, saved = persisted_frames
    rewrite_saved_state(saved, lambda body: body.pop("held"))
    assert set(json.loads(saved[-1])) == {"schema", "baseline", "previous"}
    assert first._saved_held() is False
    later = new_frame()
    assert later._state_valid is True and later._held is False
    assert later.learning_allowed() is True


@pytest.mark.parametrize("value", [0, 1, None, "true", [], {}], ids=["0", "1", "null", "str", "list", "dict"])
def test_pin_non_boolean_held_is_damaged_state(persisted_frames, value):
    first, new_frame, saved = persisted_frames
    rewrite_saved_state(saved, lambda body: body.__setitem__("held", value))
    # F3 (2026-12-01): a damaged saved state now reads as held
    assert first._saved_held() is True
    later = new_frame()
    assert later._state_valid is False and later.learning_allowed() is False


def test_pin_extra_field_beside_held_is_damaged_state(persisted_frames):
    first, new_frame, saved = persisted_frames
    rewrite_saved_state(saved, lambda body: body.__setitem__("extra", False))
    # F3 (2026-12-01): a damaged saved state now reads as held
    assert first._saved_held() is True
    later = new_frame()
    assert later._state_valid is False and later.learning_allowed() is False


def test_pin_held_false_in_file_does_not_clear_memory(persisted_frames, monkeypatch):
    first, _, saved = persisted_frames
    snapshots(monkeypatch, dataclasses.replace(manifest(), entries=()))
    with monkeypatch.context() as failure:
        failure.setattr(module(), "write", lambda *args, **kwargs: WriteResult("missing"))
        seen = first.snapshot("after")
    assert seen.snapshot.status == "missing" and seen.difference.kinds == ("deletion",)
    assert first._held is True and json.loads(saved[-1])["held"] is True
    snapshots(monkeypatch, manifest())
    rewrite_saved_state(saved, lambda body: body.__setitem__("held", False))
    first._restore()
    assert first._held is True and first._breached is True and first.learning_allowed() is False


# Follow-up review 1 (2026-12-01): saved-state removal, serialization and fail-closed reads.


def test_f1_missing_state_invalidates_a_live_baseline(persisted_frames):
    first, new_frame, saved = persisted_frames
    saved.clear()
    assert first.snapshot("after").snapshot.status == "missing"
    assert first._state_valid is False and first._baseline is None
    assert first.learning_allowed() is False and saved == []
    assert new_frame().learning_allowed() is False


def test_f2_saved_hold_read_and_write_share_the_session_writer_lock(persisted_frames, monkeypatch):
    from contextlib import contextmanager
    from g6.harness.workflow import _store

    first, _, _ = persisted_frames
    sf = module()
    session = sf.typed_writer.session_path(first._boundary.record, first.session_id)
    expected = session.with_name(first.session_id + sf.policy.SESSION_WRITER)
    active, calls = [], []
    read, write = first._saved_held, _store.write_whole

    @contextmanager
    def lock(path):
        assert not active, "a state save must not nest another lock"
        active.append(path)
        try:
            yield
        finally:
            active.pop()

    def checked_read():
        assert active == [expected]
        calls.append("read")
        return read()

    def checked_write(path, body):
        assert active == [expected]
        calls.append("write")
        return write(path, body)

    monkeypatch.setattr(sf.typed_writer, "_locked", lock)
    monkeypatch.setattr(first, "_saved_held", checked_read)
    monkeypatch.setattr(_store, "write_whole", checked_write)
    first._persist()
    assert calls == ["read", "write"] and active == []


def test_f2_writer_timeout_keeps_unsaved_and_retries(persisted_frames, monkeypatch):
    from contextlib import contextmanager

    first, _, saved = persisted_frames
    sf = module()
    observation = first.snapshot("after")
    before = list(saved)
    first._unsaved = True
    attempts, waits = [], []

    @contextmanager
    def timed_out(path):
        attempts.append(path)
        raise TimeoutError("record lock wait expired")
        yield

    with monkeypatch.context() as failure:
        failure.setattr(sf.typed_writer, "_locked", timed_out)
        failure.setattr(sf, "record_snapshot", lambda *args, **kwargs: observation)
        failure.setattr(sf.time, "sleep", waits.append)
        assert first.snapshot("after") is observation
    assert len(attempts) == 3 and waits == [0.02, 0.05]
    assert first._unsaved is True and saved == before
    assert first.snapshot("after").snapshot.status == "written"
    assert first._unsaved is False and len(saved) > len(before)


def test_f2_state_path_does_not_take_the_entry_lock(capture, monkeypatch):
    first, _ = capture
    sf = module()

    class RefusedLock:
        def __enter__(self):
            pytest.fail("the session writer window must not take the earlier entry lock")

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(first, "_entry_lock", RefusedLock())
    monkeypatch.setattr(sf, "state_path", lambda: Path("synthetic-state"))
    monkeypatch.setattr(sf, "contained", lambda root, path, **kwargs: path)
    name = sf.digest(["g6.session_frame.manifest.v1", first._boundary.record.project, first.session_id])
    assert first._state_path().name == name + ".frame.json"


@pytest.mark.parametrize("damaged", ["json", "oversize", "baseline", "previous", "decode-error"])
def test_f3_invalid_saved_state_reads_as_held(persisted_frames, monkeypatch, damaged):
    first, _, saved = persisted_frames
    sf = module()
    assert first._saved_held() is False
    if damaged == "json":
        saved.append(saved[-1][:-7])
    elif damaged == "oversize":
        monkeypatch.setattr(sf, "_MAX_MANIFEST_BYTES", len(saved[-1].encode()) - 1)
    elif damaged == "decode-error":
        def deep(raw):
            raise RecursionError("synthetic decoder failure")
        monkeypatch.setattr(sf, "json_value", deep)
    else:
        # held stays False: each manifest decode must independently detect damage (m07/m08).
        rewrite_saved_state(saved, lambda body: body[damaged].__setitem__("status", "damaged"))
    assert first._saved_held() is True


def test_f3_non_os_read_error_is_absorbed_and_saved_as_held(persisted_frames, monkeypatch):
    first, _, saved = persisted_frames
    first._unsaved = True

    def deep(raw):
        raise RecursionError("synthetic decoder failure")

    monkeypatch.setattr(module(), "json_value", deep)
    assert first.snapshot("after").snapshot.status == "written"
    assert first._unsaved is False and first._held is True and first._breached is True
    assert json.loads(saved[-1])["held"] is True


def test_f3_read_oserror_never_overwrites_saved_state(persisted_frames, monkeypatch):
    first, _, saved = persisted_frames
    sf = module()
    observation = first.snapshot("after")
    before = list(saved)
    first._unsaved = True
    attempts = []

    def denied(path):
        attempts.append(path)
        raise PermissionError("synthetic sharing violation")

    with monkeypatch.context() as failure:
        failure.setattr(sf, "plain_file", denied)
        with pytest.raises(PermissionError):
            first._saved_held()
        failure.setattr(sf, "record_snapshot", lambda *args, **kwargs: observation)
        failure.setattr(sf.time, "sleep", lambda seconds: None)
        assert first.snapshot("after") is observation
    assert len(attempts) == 4 and first._unsaved is True and saved == before
    assert first.snapshot("after").snapshot.status == "written" and first._unsaved is False


def test_f3_missing_previously_saved_state_reads_as_held(persisted_frames):
    first, _, saved = persisted_frames
    saved.clear()
    # N1 (2026-12-01): a frame that saw or wrote state fails closed on removal.
    assert first._saved_held() is True


def test_n1_never_seen_missing_state_reads_as_not_held(persisted_frames):
    _, new_frame, saved = persisted_frames
    saved.clear()
    assert new_frame()._saved_held() is False


def test_f4_monitor_off_clause_is_scoped_to_drift():
    path = Path(__file__).resolve().parents[2] / "docs/product_global_specs/w4_frame_contract.md"
    contract = " ".join(path.read_text(encoding="utf-8").split())
    assert ("A drift (a difference other than `missing_manifest`) observed while the monitor is off "
            "(snapshot `off`) also sets the saved hold.") in contract


def test_repair3_contract_sentences():
    path = Path(__file__).resolve().parents[2] / "docs/product_global_specs/w4_frame_contract.md"
    contract = " ".join(path.read_text(encoding="utf-8").split())
    sentences = (
        # repair 3 (2026-12-02): contract reworded (ruling P1)
        "Limit: a process whose save has failed since before the saved state first existed reads a removed saved "
        "state as not held, so removing it can lift a hold that another process of the session saved.",
        "Corrupt/oversize/unreadable state holds learning; removing a saved state on purpose also holds learning "
        "until a new host session.",
        # repair 3 (2026-12-02): contract reworded (ruling P2); review 4 (2026-12-02): narrowed to the code's paths
        "A save merges the saved hold and replaces the state under the session writer lock; lock or read OS errors, "
        "including a status error from the first status read once the lock is held, leave the save pending and are "
        "retried; a refused file (such as a link or a hard link), or a status error from the plain-file check before "
        "the lock, leaves it pending without a retry (a status error the existence test before the lock absorbs reads "
        "as no file there, and the save goes on to the lock); a status error from the plain-file check once the lock "
        "is held reads as held.",
        # repair 3 (2026-12-02): contract reworded (ruling P3)
        "A snapshot under contention can take about 30 s (up to six writer-gate waits of 5 s each), and "
        "`learning_allowed` can add the same again.",
        # Review 3, section 3: reuse also hides saved-state changes.
        "Limit: inside one process, a call to `learning_allowed()` made less than 5 seconds after a stored, complete "
        "`pre_learning` observation that matched the baseline reuses that observation: it scans nothing and writes "
        "no event, so a protected file or the saved state changed inside those 5 seconds is not seen by that call.",
    )
    missing = [sentence for sentence in sentences if sentence not in contract]
    assert not missing, "Missing contract sentences:\n" + "\n".join(missing)


# Follow-up review 2 (2026-12-01): pending saves must fail closed.


@pytest.mark.parametrize("origin", ["written", "restored"])
def test_n1_pending_save_remembers_removed_state(persisted_frames, origin):
    first, new_frame, saved = persisted_frames
    server = first if origin == "written" else new_frame()
    server._unsaved = True
    saved.clear()
    assert server.snapshot("after").snapshot.status == "written"
    assert server._unsaved is False and json.loads(saved[-1])["held"] is True
    assert (server.learning_allowed(), new_frame().learning_allowed()) == (False, False)


@pytest.mark.parametrize("unavailable", ["record-off", "run-absent"])
def test_n2_pending_save_takes_no_gate_when_record_unavailable(persisted_frames, monkeypatch, unavailable):
    from contextlib import nullcontext

    first, _, saved = persisted_frames
    sf = module()
    observation = first.snapshot("after")
    before = list(saved)
    first._unsaved = True
    if unavailable == "record-off":
        monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    else:
        monkeypatch.setattr(first._boundary.record, "run_chain",
                            lambda *args: SimpleNamespace(exists=lambda: False))
    gates = []
    monkeypatch.setattr(sf.typed_writer, "_locked", lambda path: gates.append(path) or nullcontext())
    monkeypatch.setattr(sf, "record_snapshot", lambda *args, **kwargs: observation)
    assert first.snapshot("after") is observation
    assert gates == [] and saved == before and first._unsaved is True
    assert first.learning_allowed() is False


@pytest.mark.parametrize("site", ["lstat", "open"])
@pytest.mark.parametrize("error", [OSError, PermissionError])
def test_n3_non_permission_read_oserror_retries_without_writing(persisted_frames, monkeypatch, site, error):
    """The open case kills m15: an ordinary OSError must never become a saved hold."""
    first, _, saved = persisted_frames
    sf = module()
    observation = first.snapshot("after")
    before = list(saved)
    first._unsaved = True
    path = first._state_path()
    attempts, waits = [], []

    def failed(*args, **kwargs):
        attempts.append(1)
        raise error("synthetic read failure")

    with monkeypatch.context() as failure:
        if site == "lstat":
            real_lstat = sf.os.lstat

            def lstat(candidate, *args, **kwargs):
                if candidate is path:
                    return failed()
                return real_lstat(candidate, *args, **kwargs)

            failure.setattr(sf.os, "lstat", lstat)
        else:
            failure.setattr(path, "open", failed)
        failure.setattr(sf, "record_snapshot", lambda *args, **kwargs: observation)
        failure.setattr(sf.time, "sleep", waits.append)
        assert first.snapshot("after") is observation
    assert attempts == [1, 1, 1] and waits == [0.02, 0.05]
    assert first._unsaved is True and saved == before and first._held is False
    assert first.snapshot("after").snapshot.status == "written" and first._unsaved is False


def test_n1_first_failed_save_still_saves_and_learns(unsaved_frames, monkeypatch):
    from g6.harness.workflow import _store

    new_frame, saved = unsaved_frames
    first = new_frame()
    assert first._saved_held() is False
    attempts = []

    def failed(*args):
        attempts.append(1)
        raise OSError("synthetic first save failure")

    with monkeypatch.context() as failure:
        failure.setattr(_store, "write_whole", failed)
        failure.setattr(module().time, "sleep", lambda seconds: None)
        assert first.snapshot("before").snapshot.status == "written"
    assert attempts == [1, 1, 1] and first._unsaved is True and saved == []
    assert first._saved_held() is False
    assert first.snapshot("after").snapshot.status == "written" and first._unsaved is False
    assert (first.learning_allowed(), new_frame().learning_allowed()) == (True, True)


@pytest.mark.parametrize("cell", [None, {"language": "python", "ast_kind": "function", "test_loading": "unknown",
                                      "risk": "unknown", "oracle_mask": 0}])
def test_control_stops_optional_writes_after_allowance(monkeypatch, cell):
    from g6.core import component_process
    from g6.harness import control_data, session_frame as sf
    from g6.harness.workflow.typed_writer import WriteResult

    now, starts = [0.0], []
    monkeypatch.setattr(component_process.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(control_data, "feature_cell", lambda *args: ("a" * 64,))
    monkeypatch.setattr(control_data, "read_registry", lambda: {})
    # LEAD NOTE 2026-12-05 (wave 5 ruling E2): a real competence reading carries outside_scope; without it the cell path's
    # write_competence fails before any write, so the feature-cell case never reached the allowance it tests.
    monkeypatch.setattr(control_data, "competence", lambda *args: {"n": 0, "reason": "unknown", "outside_scope": True})

    def append(boundary, kind, data, **kwargs):
        starts.append((kind, now[0]))
        now[0] = 2.0
        return WriteResult("written", event_id="a" * 64)

    monkeypatch.setattr(sf, "write", append)
    boundary = SimpleNamespace()
    boundary.write = lambda kind, data: sf.write(boundary, kind, data)
    with component_process.window(1.0), pytest.raises(component_process.ExecutionInterrupted) as expired:
        sf._control(boundary, cell)
    assert expired.value.stopped is False
    assert starts == [("competence_assessed", 0.0)]


def test_n3_refused_file_status_is_saved_as_held(persisted_frames, monkeypatch):
    from g6.core.storage import PathRefused

    first, _, saved = persisted_frames
    first._unsaved = True
    attempts = []

    def refused(path):
        attempts.append(1)
        raise PathRefused("synthetic unreadable file status")

    monkeypatch.setattr(module(), "plain_file", refused)
    assert first.snapshot("after").snapshot.status == "written"
    assert attempts == [1] and first._unsaved is False
    assert first._held is True and json.loads(saved[-1])["held"] is True
