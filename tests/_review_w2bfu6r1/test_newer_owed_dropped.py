"""Review 1 of w2b fu6, look-hard (a) "drop one": merge_owed_answer's ``newer`` test compares the slot COUNT with
the owed ordinal, not the pending answer's age.

A newer answer (ordinal 2) is owed in .state after one transient read of the primary inside its merge. A later
non-answer dispatch (ordinal 3) spends a slot, so ``used`` (3) exceeds the owed ordinal (2) while the pending answer
is the OLDER one (ordinal 1). The next merge classifies the pending older answer as "newer", publishes nothing and
removes the owed field: the newer answer is dropped silently and the older one is checkpointed instead.
"""
import sys
from pathlib import Path

import pytest

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu3_repair3 import real_sink  # noqa: F401

H = "a" * 64


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H)


@pytest.mark.xfail(strict=True, reason="w2b reviewer limit; 0.5.0 known limit")
def test_newer_owed_answer_is_not_dropped_for_an_older_pending(tmp_path, real_sink, monkeypatch):  # noqa: F811
    boundary, events = real_sink
    respondent = Respondent(qt.Reply("answered", b"older"), qt.Reply("answered", b"newer"), qt.Reply("not_stated"))
    qt.mount(respondent)
    older = send(boundary, tmp_path)
    assert older.answer_event
    original = Path.read_bytes
    failed = []

    def unread(path):
        if (len(respondent.calls) == 2 and not failed and path.name == qt.SLOTS
                and sys._getframe(2).f_code.co_name == "_read_slots"):
            failed.append(True)
            raise OSError("merge primary read unavailable once")
        return original(path)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "read_bytes", unread)
        try:
            send(boundary, tmp_path)
        except OSError:
            pass
    assert failed
    newer = next(e for e in events() if e.kind == "question_received"
                 and e.data.get("result") == "answered" and e.event_id != older.answer_event)
    assert qt._slot_state(tmp_path / qt.SLOTS)["owed_answer"]["answer_event"] == newer.event_id
    assert send(boundary, tmp_path).result == "not_stated"
    qt.merge_owed_answer(tmp_path)
    status = qt.checkpoint(boundary, tmp_path, "b" * 64)
    rows = [e.data["answer_event"] for e in events() if e.kind == "answer_checkpoint"]
    owed = qt._slot_state(tmp_path / qt.SLOTS).get("owed_answer")
    assert rows == [newer.event_id], (
        f"newer answer {newer.event_id[:8]} dropped for older pending {older.answer_event[:8]}: checkpoint={status!r}; "
        f"rows={[r[:8] for r in rows]}; owed left={owed!r}")
