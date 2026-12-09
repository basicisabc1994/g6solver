"""Test disk-only intent admission using real workflow attribution."""
import json
import threading

import pytest

from g6.harness import question_transport as qt
from tests._review_w2bfu3r2.test_stop_paths import OLD, H, REFUSED, cleanup, evidence, send  # noqa: F401
from tests.harness.test_stop_ask import Respondent


@pytest.fixture
def real_sink(tmp_path, monkeypatch):
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = ProjectRecord("b" * 64)
    run = record.start_run("c" * 64, "tool_calls", "fu3-r2-schema", baseline_sha256=H)
    boundary = EventBoundary(record, "c" * 64, run, "d" * 64, "repair")
    return boundary, lambda: record.events(task=boundary.task)


def suspended(folder, boundary, monkeypatch):
    slot = folder / qt.SLOTS
    slot.write_bytes(OLD)
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
        fault.setattr(qt, "_recover_start", lambda path: None)
        assert send(boundary, folder).status == "unavailable"
    return folder / (qt.SLOTS + ".intent")


@pytest.mark.parametrize("field", ["project", "task", "run", "session_id", "phase"])
def test_null_required_boundary_refused_before_mutation(tmp_path, real_sink, monkeypatch, field):
    boundary, rows = real_sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    path = suspended(tmp_path, boundary, monkeypatch)
    intent = json.loads(path.read_bytes())
    intent["boundary"][field] = None
    path.write_bytes(json.dumps(intent).encode())
    qt._START_BOUNDARIES.pop(tmp_path / qt.SLOTS, None)
    before, count = evidence(tmp_path), len(rows())
    try:
        result = send(boundary, tmp_path).result
    except Exception as exc:
        result = f"{type(exc).__name__}: {exc}"
    after = evidence(tmp_path)
    assert result == REFUSED and after == before and len(rows()) == count, (
        f"null {field} admitted: result={result!r}, "
        f"primary_changed={after.get(qt.SLOTS) != before[qt.SLOTS]}, "
        f"changed={sorted(k for k in before.keys() & after.keys() if before[k] != after[k])}, "
        f"removed={sorted(before.keys() - after.keys())}, events={len(rows()) - count}, "
        f"calls={len(respondent.calls)}")
    assert not respondent.calls


@pytest.mark.parametrize("field", ["version", "request_id", "owner", "prior_owner", "ledger", "ledger_id",
                                  "reservation", "backup", "generation", "absent", "restore_sha256", "boundary",
                                  "channel", "reason", "published", "dispatch_event", "step"])
def test_each_missing_intent_field_refuses_without_effects(tmp_path, real_sink, monkeypatch, field):
    boundary, rows = real_sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    path = suspended(tmp_path, boundary, monkeypatch)
    intent = json.loads(path.read_bytes())
    intent.pop(field)
    path.write_bytes(json.dumps(intent).encode())
    qt._START_BOUNDARIES.pop(tmp_path / qt.SLOTS, None)
    before, count = evidence(tmp_path), len(rows())
    assert send(boundary, tmp_path).result == REFUSED
    assert qt.checkpoint(boundary, tmp_path, H) == REFUSED
    assert evidence(tmp_path) == before and len(rows()) == count and not respondent.calls
