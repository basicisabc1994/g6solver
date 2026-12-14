"""Owner-round review of w2b fu6: R3-F2 when the state's start_outcome is not "started".

The fix's lone-marker branch in _restore_slots (qt:1007-1011) applies only when state start_outcome == "started".
The gate's merge publishes through _publish_slots, whose _prepare_slots carries the state's CURRENT outcome. If a
newer reservation was cancelled after the owed answer reached .state (here: one direct-API dispatch whose worker
cannot start), the outcome is "cancelled". One transient marker unlink fault in the merge then reaches the old
`held["previous"] != previous` guard and raises RecoveryRefused: a sticky question_recovery_refused, although the
evidence is the same consistent lone marker the fix now retries.
Reached only through a direct-API dispatch between Stops (the Stop path merges before it dispatches).
"""
import sys
import threading
from pathlib import Path

from g6.harness import control, question_transport as qt
from tests.harness.test_stop_ask_fu3_repair3 import real_sink  # noqa: F401
from tests.harness.test_stop_ask_fu5_repair2 import run
from tests.harness.test_stop_ask_fu6_repair1 import broken_owe, read

H = "a" * 64


def _inside(name):
    frame = sys._getframe(2)
    while frame is not None:
        if frame.f_code.co_name == name:
            return True
        frame = frame.f_back
    return False


def test_marker_fault_after_cancelled_newer_start_is_not_sticky(tmp_path, real_sink, monkeypatch):  # noqa: F811
    boundary, events = real_sink
    broken_owe(tmp_path, boundary, monkeypatch)  # the answered question's .state owe write failed once
    with monkeypatch.context() as cut:
        cut.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError("no worker")))
        newer = qt.dispatch(boundary, tmp_path, "inert", candidate_event=H, pre_checkpoint_sha256=H)
    assert newer.status == "unavailable"
    state = read(tmp_path, ".state")
    assert state.get("owed_answer") and state["start_outcome"] == "cancelled"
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
    assert read(tmp_path)["pending"]["answer_event"]
    assert control.RECOVERY_REFUSED not in codes, (
        f"one transient marker cleanup fault after a cancelled newer start gave Stop codes {codes}; "
        f"status={control._load(tmp_path).get('status')!r}")
