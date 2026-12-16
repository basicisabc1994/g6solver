"""Review 2 of w2b fu6, look-hard (c)/(d): one transient backup-cleanup fault in the gate's owed-answer merge.

The Stop gate repays an owed answer with merge_owed_answer, whose own primary publication (_publish_slots) ends by
deleting its backup (.restore). One transient fault on that unlink sends _publish_slots to _restore_slots, which
refuses any rollback once the state says start_outcome == "started" (every session that has asked). The gate then
classifies that RecoveryRefused as definitive (T7): status question_recovery_refused, sticky until the operator
archives the session, although the published answer, its marker and its backup are all consistent and the next
open would clean them up. A single transient I/O fault thus reaches the operator step instead of unknown + retry.
The fault is at the OS call (Path.unlink); the merge is reached by one earlier .state owe fault (broken_owe).
"""
import sys
from pathlib import Path

from g6.harness import control, question_transport as qt
from tests.harness.test_stop_ask_fu3_repair3 import real_sink  # noqa: F401
from tests.harness.test_stop_ask_fu5_repair2 import run
from tests.harness.test_stop_ask_fu6_repair1 import broken_owe, read


def _inside(name):
    frame = sys._getframe(2)
    while frame is not None:
        if frame.f_code.co_name == name:
            return True
        frame = frame.f_back
    return False


def test_one_backup_cleanup_fault_in_gate_merge_is_not_sticky_refusal(tmp_path, real_sink, monkeypatch):  # noqa: F811
    boundary, _ = real_sink
    broken_owe(tmp_path, boundary, monkeypatch)  # Stop 1 continues; its .state owe write failed once
    original = Path.unlink
    failed = []

    def unlink(path, *args, **kwargs):
        if (path.name == qt.SLOTS + ".restore" and not failed and path.exists()
                and _inside("_publish_slots") and _inside("merge_owed_answer")):
            failed.append(True)
            raise OSError("transient sharing violation on the merge's backup cleanup")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "unlink", unlink)
        codes = [run(tmp_path).code]
    codes += [run(tmp_path).code for _ in range(control.MAX_RECOVERY_FAILURES + 1)]
    assert failed
    assert read(tmp_path)["pending"]["answer_event"]  # the answer itself was published and kept
    assert codes[-1] != control.RECOVERY_REFUSED, (
        f"one transient backup-cleanup fault in the gate's merge publication made every later Stop {codes}; "
        f"status={control._load(tmp_path).get('status')!r}")
