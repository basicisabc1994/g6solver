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

H = "a" * 64
J = "b" * 64


def module():
    # Keep each missing-feature failure at the test, rather than collection.
    assert importlib.util.find_spec("g6.harness.session_frame"), "session_frame is not built"
    return importlib.import_module("g6.harness.session_frame")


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
    record = SimpleNamespace(project=J, events=lambda **kw: ())
    frame = sf.Frame(EventBoundary(record, H, "c" * 32, J, "repair"), Path.cwd(), H, client="codex")
    return frame, events


def install_control(monkeypatch, mode="fast", status="written"):
    sf = module()
    def competence(boundary, cell_inputs):
        return sf.write(boundary, "competence_assessed", dict(
            scope_id=H, outside_scope=True, n=0, reason="unseen"))
    def selected(boundary, competence_event):
        result = sf.write(boundary, "mode_selected", dict(mode=mode, router_kind="cold_rule", risk="unknown",
            novelty="unknown", competence_event=competence_event, choice_reason="fallback"))
        return mode, dataclasses.replace(result, status=status)
    monkeypatch.setitem(sys.modules, "g6.harness.control_data", SimpleNamespace(
        write_competence=competence, write_mode=selected))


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
            monkeypatch.setitem(sys.modules, "g6.harness.control_data", SimpleNamespace(write_competence=broken))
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
    frame = sf.bind("HOST-MARKER", Path.cwd(), "TASK-MARKER", "base", client="codex", phase="repair")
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
    other = sf.bind("HOST-MARKER", Path.cwd(), "TASK-MARKER", "base", client="codex", phase="repair")
    assert other.learning_allowed() is True
    changed = dataclasses.replace(before, set_sha256=J)
    monkeypatch.setattr(sf.Frame, "_scan", lambda self: changed)
    observed = other.snapshot("after")
    assert observed.breach.status == "written" and observed.difference.kinds == ("path",)
    assert other.learning_allowed() is False
    resumed = sf.bind("HOST-MARKER", Path.cwd(), "TASK-MARKER", "base", client="codex", phase="repair")
    resumed.snapshot("before")
    assert resumed.learning_allowed() is False  # a new hook must not bless the changed bytes


def test_corrupt_saved_manifest_holds_learning(bound, monkeypatch):
    sf = module()
    monkeypatch.setattr(sf.Frame, "_scan", lambda self: manifest())
    bound.snapshot("before")
    bound._state_path().write_text("{}", encoding="utf-8")
    resumed = sf.bind("HOST-MARKER", Path.cwd(), "TASK-MARKER", "base", client="codex", phase="repair")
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
    monkeypatch.setattr(sf.os.path, "lexists", lambda path: True)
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
    monkeypatch.setattr(sf.os.path, "lexists", lambda path: True)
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
