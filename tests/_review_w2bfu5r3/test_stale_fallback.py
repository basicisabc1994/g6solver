"""Review 3 of w2b fu5, look-hard (b): the ledger fallback added by repair 3 (_fallback_owed_answer, reached from
owned_by's records loop when the .intent read is a RecoveryUnknown) keys only on the .state owner's dispatch.

After a completed question (answer merged into the primary, its answer_checkpoint published, the owed field removed),
.state still says start_outcome="started" for that finished owner. The next dispatch writes its own intent, then
reads the inventory again. One transient read of THAT new intent runs the fallback, which finds the finished
dispatch's single answered question_received row and writes it back into .state as owed_answer. The next Stop's
merge repays it into the primary, so the same answer is delivered (and checkpointed) a second time.
"""
import json
import sys
from pathlib import Path

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu3_repair3 import real_sink  # noqa: F401

H = "a" * 64


def test_unreadable_new_intent_cannot_resurrect_a_consumed_answer(tmp_path, real_sink, monkeypatch):  # noqa: F811
    boundary, events = real_sink
    folder = tmp_path / "s"
    qt.mount(Respondent(qt.Reply("answered", b"first answer"), qt.Reply("answered", b"second answer")))
    first = qt.dispatch(boundary, folder, "first", candidate_event=H, pre_checkpoint_sha256=H)
    assert first.status == "sent" and first.answer_event
    assert qt.checkpoint(boundary, folder, "b" * 64) == "changed"
    record = folder / (qt.SLOTS + ".state")
    finished = json.loads(record.read_bytes())
    assert finished["start_outcome"] == "started" and "owed_answer" not in finished
    assert "pending" not in json.loads((folder / qt.SLOTS).read_bytes())
    intent = folder / (qt.SLOTS + ".intent")
    real = qt._evidence_bytes
    faults = []

    def unread(path):
        # Fault the inventory's records-loop read (owned_by), not the writer's own verification read.
        if (Path(path) == intent and not faults and Path(path).exists()
                and sys._getframe(1).f_code.co_name == "owned_by"):
            faults.append(path)
            raise qt.RecoveryUnknown("new intent temporarily unreadable")
        return real(path)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_evidence_bytes", unread)
        try:
            qt.dispatch(boundary, folder, "second", candidate_event=H, pre_checkpoint_sha256=H)
        except OSError:
            pass  # pre-spend transient: the second question is not sent
    assert faults, "the new intent's read must be reached"
    revived = json.loads(record.read_bytes()).get("owed_answer")
    # What the next Stop's gate does when has_owed_answer is true.
    qt.merge_owed_answer(folder)
    status = qt.checkpoint(boundary, folder, "c" * 64)
    checkpoints = [e.data["answer_event"] for e in events() if e.kind == "answer_checkpoint"]
    assert checkpoints == [first.answer_event], (
        f"consumed answer revived as owed {revived!r}; second checkpoint status {status!r}; "
        f"answer_checkpoint rows {checkpoints!r}")
