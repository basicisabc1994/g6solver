"""Review 2 of w2b fu5, look-hard (e)/(i): the live .state mirror key (owned_by("state_ledger")) and the readers' key
(dispatch/owe: (folder / SLOTS).resolve()) must match, and _HELD must match _store, when the session folder is reached
through a junction, a differently-cased spelling or a relative path. Repair 2's F1 node, run through each alias:
a transient .state verification read after question_received must still leave the owed record and repay it next Stop.
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink  # noqa: F401
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64


def alias(real, how, monkeypatch):
    if how == "junction":
        link = real.parent / (real.name + "-junction")
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(real)], capture_output=True, text=True)
        if made.returncode:
            pytest.skip(f"junction unavailable: {made.stdout} {made.stderr}")
        return link
    if how == "upper":
        return Path(str(real).upper())
    monkeypatch.chdir(real.parent)
    return Path(real.name)


@pytest.mark.skipif(os.name != "nt", reason="Windows aliases")
def test_direct_dispatch_mirror_key_through_junction(tmp_path, attributed_sink, monkeypatch):  # noqa: F811
    """advance answers G6_E_LOOP_BUSY for a junctioned session folder (pre-existing lock behaviour, nothing written),
    so the linked-folder mirror key is reachable only by a direct dispatch: the owed record must still be written."""
    boundary, rows = attributed_sink
    real_folder = tmp_path / "session"
    real_folder.mkdir()
    folder = alias(real_folder, "junction", monkeypatch)
    qt.mount(Respondent(qt.Reply("answered", b"intended fixture")))
    record = real_folder / (qt.SLOTS + ".state")
    real, failed = qt._evidence_bytes, []

    def unread(path):
        if (not failed and Path(path).name == record.name and os.path.samefile(Path(path).parent, real_folder)
                and any(r.kind == "question_received" for r in rows)):
            failed.append(True)
            raise qt.RecoveryUnknown("temporary sidecar read")
        return real(path)

    monkeypatch.setattr(qt, "_evidence_bytes", unread)
    try:
        qt.dispatch(boundary, folder, "q", candidate_event=H, pre_checkpoint_sha256=H)
    except OSError:
        pass  # A direct caller observes the failed verification; the record must exist regardless.
    received = [r for r in rows if r.kind == "question_received"]
    assert failed and len(received) == 1
    owed = json.loads(record.read_bytes()).get("owed_answer")
    assert owed and owed["answer_event"] == received[0].event_id, f"owed record missing via junction: {owed!r}"
    assert not qt._LIVE_STATES


@pytest.mark.skipif(os.name != "nt", reason="Windows aliases")
@pytest.mark.parametrize("how", ["upper", "relative"])
def test_owed_record_through_session_alias(tmp_path, attributed_sink, monkeypatch, how):  # noqa: F811
    boundary, rows = attributed_sink
    real_folder = tmp_path / "session"
    real_folder.mkdir()
    folder = alias(real_folder, how, monkeypatch)
    respondent = Respondent(qt.Reply("answered", b"intended fixture"))
    qt.mount(respondent)
    pending_stop(folder, boundary, monkeypatch)
    record = real_folder / (qt.SLOTS + ".state")
    real = qt._evidence_bytes
    failed = []

    def unread(path):
        if (Path(path).name == record.name and os.path.samefile(Path(path).parent, real_folder)
                and any(r.kind == "question_received" for r in rows)):
            failed.append(True)
            raise qt.RecoveryUnknown("temporary sidecar read")
        return real(path)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "_evidence_bytes", unread)
        first = loop.advance(folder, TASK, "HEAD", folder)
    received = [r for r in rows if r.kind == "question_received"]
    assert failed and len(received) == 1, (first, [r.kind for r in rows], how,
                                           sorted(p.name for p in real_folder.iterdir()))
    assert (first.action, first.code) == (loop.CONTINUE, ""), first
    owed = json.loads(record.read_bytes()).get("owed_answer")
    assert owed and owed["answer_event"] == received[0].event_id, f"owed record missing via {how}: {owed!r}"
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    assert loop.advance(folder, TASK, "HEAD", folder).code == ""
    assert json.loads((real_folder / qt.SLOTS).read_bytes())["pending"] == {
        "answer_event": received[0].event_id, "pre": H}
    assert not qt._LIVE_STATES
