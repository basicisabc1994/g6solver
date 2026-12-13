"""Review 3 of w2b fu6, R2-F2 sibling: one transient fault on the merge's MARKER cleanup.

The gate's owed-answer merge publishes through _publish_slots, whose cleanup (_discard_slots_backup) deletes the
backup (.restore) FIRST and then the marker (.restore.state). Repair 3 made a fault on the first unlink retryable
(qt:1001-1005). A fault on the second unlink reaches _restore_slots with the backup already gone, so its
`held["previous"] != previous` guard (qt:992-995) raises RecoveryRefused before the new started branch is reached.
control.py:1014-1016 classifies that as definitive: question_recovery_refused, sticky until the operator step,
although the evidence (published primary, completed state, lone marker) is consistent and _open_slots would discard
the lone marker on the next open. The fault is at the OS call (Path.unlink); the merge is reached by one earlier
.state owe fault (broken_owe), as in review 2's R2-F2 test.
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


def test_one_merge_marker_cleanup_fault_is_not_sticky_refusal(tmp_path, real_sink, monkeypatch):  # noqa: F811
    boundary, _ = real_sink
    broken_owe(tmp_path, boundary, monkeypatch)  # Stop 1 continues; its .state owe write failed once
    original = Path.unlink
    failed = []

    def unlink(path, *args, **kwargs):
        if (path.name == qt.SLOTS + ".restore.state" and not failed and path.exists()
                and _inside("_publish_slots") and _inside("merge_owed_answer")):
            failed.append(True)
            raise OSError("transient sharing violation on the merge's cleanup")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "unlink", unlink)
        codes = [run(tmp_path).code]
    codes += [run(tmp_path).code for _ in range(control.MAX_RECOVERY_FAILURES + 1)]
    assert failed
    assert read(tmp_path)["pending"]["answer_event"]  # the answer itself was published and kept
    assert control.RECOVERY_REFUSED not in codes, (
        f"one transient marker (.restore.state) cleanup fault in the gate's merge publication gave Stop codes {codes}; "
        f"status={control._load(tmp_path).get('status')!r}")
