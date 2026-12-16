"""Review 1 of w2b fu5, claim 2 and look-hard (b): the retry bound ends in REFUSED, and REFUSED is sticky.

A committed continuation whose cleanup is owed (decision_event set, cleanup_error set: CLEANUP_OWED) reaches the gate
on every Stop (T17). An owned recovery failure there is T9 and counts. control._recovery_failure, for CLEANUP_OWED
with a decision_event, writes the exhausted code into cleanup_error and never into status, so the third failure
answers question_recovery_refused ("Archive the session ...") while the persisted state stays retryable: the
refusal is nonsticky, it repeats on every further failing Stop, and the first Stop after the fault clears simply
continues. A definitive refusal must not arrive nonsticky (claim 2).
"""
from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK

H = "c" * 64


def test_refused_reply_from_cleanup_retry_bound_is_sticky(tmp_path, monkeypatch):
    control._save(tmp_path, {"used": 1, "status": "consumed", "pending": False, "decision_event": H,
                             "cleanup_error": control.RECOVERY_UNKNOWN, "recovery_failures": 0})
    monkeypatch.setattr(loop, "settle", lambda: None)
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    real = qt.owned_by

    def failing(artifact, *args):
        if artifact == "inventory":
            raise OSError("sharing violation (transient)")
        return real(artifact, *args)

    codes, states = [], []
    with monkeypatch.context() as cut:
        cut.setattr(qt, "owned_by", failing)
        for _ in range(4):
            codes.append(loop.advance(tmp_path, TASK, "HEAD", tmp_path).code)
            states.append(control._load(tmp_path))
    after = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    summary = [(c, s.get("status"), s.get("cleanup_error"), s.get("recovery_failures")) for c, s in zip(codes, states)]
    assert control.RECOVERY_REFUSED in codes, summary
    for code, state in zip(codes, states):
        if code == control.RECOVERY_REFUSED:
            assert state.get("status") == control.RECOVERY_REFUSED, (
                f"a refused reply left retryable state; per Stop (code, status, cleanup_error, failures): {summary}; "
                f"after the fault cleared the next Stop answered {after.code!r}")
    assert codes.count(control.RECOVERY_REFUSED) == 1 or all(
        s.get("status") == control.RECOVERY_REFUSED for c, s in zip(codes, states) if c == control.RECOVERY_REFUSED), (
        f"the bound ended in REFUSED more than once without a sticky state: {summary}")
