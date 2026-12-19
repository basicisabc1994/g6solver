"""Review 1 of w2b fu5, claim 2 and look-hard (b): a transient before the step's commit is nonsticky (T15, uncounted).

Lead note 1632523b restated four T15/T8 rows to recovery_failures 0. c03e79d9 added RecoveryAttemptFailed: the
reservation's _open_slots (question_transport, the no-marker _discard_slots_backup branch) turns any OSError there
into RecoveryAttemptFailed, and control._recovery_code counts it as T9 (owned=True) even when it is raised by the
Stop's own pre-spend dispatch (T15), where the design says recovery I/O sets UNKNOWN without counting.
"""
from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink  # noqa: F401
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


def test_pre_spend_reservation_cleanup_transient_is_not_counted(tmp_path, attributed_sink, monkeypatch):  # noqa: F811
    boundary, rows = attributed_sink
    pending_stop(tmp_path, boundary, monkeypatch)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    real, failed = qt._discard_slots_backup, []

    def once(path):
        if not failed:
            failed.append(path)
            raise PermissionError(13, "sharing violation (transient)")
        return real(path)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_discard_slots_backup", once)
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    held = control._load(tmp_path)
    assert failed, "the transient must be reached by the Stop's reservation"
    assert not respondent.calls and not [r for r in rows if r.kind == "control_decision"]
    assert first.code == control.RECOVERY_UNKNOWN, first
    assert held.get("recovery_failures", 0) == 0, (
        f"a pre-spend transient was counted toward the sticky bound: {held.get('status')!r}, "
        f"recovery_failures={held.get('recovery_failures')!r}")
