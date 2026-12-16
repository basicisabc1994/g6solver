"""Positive controls for the scope of the review's refusal assertions."""
import json
import threading

import pytest

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401
from tests._review_w2bfu2r3.test_owner_edges import H, OLD, send, cleanup  # noqa: F401


@pytest.mark.parametrize("sidecar", [False, True])
def test_unowned_legacy_primary_allows_ordinary_new_attempt(tmp_path, sink, sidecar):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    if sidecar:
        qt._mark_slots(slot, {"generation": 7, "mid_write": False})
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    assert qt.used(tmp_path) == 1
    assert send(sink[0], tmp_path).status == "sent"
    assert len(respondent.calls) == 1 and qt.used(tmp_path) == 2
    assert json.loads(slot.read_bytes())["extra"] == [7]


def test_own_unconfirmed_reopen_with_real_cancellation(tmp_path, monkeypatch):
    from g6.harness.workflow import record
    from g6.harness.workflow_boundary import EventBoundary

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    held = record.ProjectRecord("b" * 64)
    run = held.start_run("c" * 64, "tool_calls", "review-r3", baseline_sha256=H)
    boundary = EventBoundary(held, "c" * 64, run, "d" * 64, "repair")
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)

    def no_worker(worker):
        raise RuntimeError("worker capacity unavailable")

    with monkeypatch.context() as cut:
        cut.setattr(threading.Thread, "start", no_worker)
        cut.setattr(qt, "_recover_start", lambda path: None)
        assert send(boundary, tmp_path).status == "unavailable"
    intent = json.loads(qt._start_file(slot).read_bytes())
    qt._START_BOUNDARIES.pop(slot, None)
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert slot.read_bytes() == OLD and not respondent.calls
    if "owner" in intent:
        assert qt._slot_state(slot)["owner"] == intent["owner"]
    rows = held.events(task=boundary.task)
    assert len([row for row in rows if row.kind == "question_dispatch_cancelled"]) == 1
    assert not [row for row in rows if row.kind == "question_received"]
