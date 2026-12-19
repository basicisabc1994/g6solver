"""Review 3 of w2b fu4, look-hard (g): a regression in what the person is shown.

Without a configured host, the review's model-free report travels in Step.note (completion_loop._advance:
``return Step(STOP, note=report, ending="untested")``), and completion_hook shows ``step.text or step.note``.
Repair 3 changed stop_or_ask's recovery gate from ``replace(step, code=code)`` to
``replace(step, code=code, note=_stop_note(code))`` (control.py, the gate after the step and the pending gate), so
whenever the gate returns a code after a review ran, the review's report is replaced by the one-line recovery note.
"""
from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink  # noqa: F401
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
REPORT = "The model-free patch review: 2 checks failed. No reviewer loop ran; loop ending: untested."


def test_recovery_gate_after_a_review_keeps_the_review_report(tmp_path, attributed_sink, monkeypatch):  # noqa: F811
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    assert qt.dispatch(boundary, tmp_path, "earlier", candidate_event=H, pre_checkpoint_sha256=H).status == "sent"
    qt.mount(None)
    slot = tmp_path / qt.SLOTS
    real_bytes, armed, failed = qt._evidence_bytes, [], []

    def once(path):
        if armed and not failed and path == slot:
            failed.append(path)
            raise qt.RecoveryUnknown("question_recovery_unknown: sharing violation (transient)")
        return real_bytes(path)

    def reviewed(*args):
        armed.append(True)  # the review ran; one transient read of the question ledger follows
        return loop.Step(loop.STOP, note=REPORT, ending="untested")

    monkeypatch.setattr(loop, "settle", lambda: None)
    monkeypatch.setattr(loop, "_advance", reviewed)
    monkeypatch.setattr(qt, "_evidence_bytes", once)
    step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert failed, "the transient read must be reached by the gate after the review"
    shown = step.text or step.note  # completion_hook._stop_bound: said = step.text or step.note
    assert (step.action, step.code) == (loop.STOP, control.RECOVERY_UNKNOWN)
    assert REPORT in shown, f"the person is shown {shown!r} instead of the review's report"
