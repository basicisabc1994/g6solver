"""Review 2 of w2b fu4, claim 1/5: spent counters and the published decision stay together.

The typed writer reports a decision it did not store as a non-stored WriteResult (no exception). The repair-2
commit-boundary rows (tests/harness/test_stop_ask_fu4_repair2.py
test_stop_signal_at_commit_boundary_keeps_counters_and_decision_together) assert used == repairs == the number of
continued control_decision events. Here the decision is simply not stored.
"""
from g6.harness import completion_loop as loop, control, question_transport as qt
from g6.harness.workflow.typed_writer import WriteResult
from tests._review_w2bfu4r2.conftest import OLD, attributed, spent  # noqa: F401
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


def test_unstored_decision_spends_nothing(tmp_path, attributed, monkeypatch):  # noqa: F811
    boundary, rows = attributed
    (tmp_path / qt.SLOTS).write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    called = []

    def unstored(*args, **kwargs):
        called.append(True)
        return WriteResult("missing")

    with monkeypatch.context() as cut:
        cut.setattr(control.control_data, "write_decision", unstored)
        step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert called and not respondent.calls
    held = spent(tmp_path, rows)
    continued = [d for d in held["decisions"] if d[1] == 1]
    assert held["used"] == held["repairs"] == len(continued), f"{step.action}/{step.code}: {held}"
