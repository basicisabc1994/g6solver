"""Review 4 of w2b fu3: the operator step on a session that had already asked a question.

The repair-3 operator step (tests/harness/test_stop_ask_fu3_repair3.py) archives the session, keeps the
reconciled primary byte for byte and removes every recovery sidecar, ``.state`` included. Its primary was a
legacy one, so the refused attempt left it at generation 1. A session that completed one question before
the refused attempt has a primary at generation 2. With ``.state`` removed the next dispatch numbers its
intent from generation 0 + 1 = 1, and owned_by's primary generation fence (question_transport.py, the
``generation < primary_generation`` check) refuses that fresh intent: the Stop is refused again, a new
intent sidecar is left behind, and the refusal is sticky once more. Same-process helpers; no model or network.
"""
import shutil
import threading
import json

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests._review_w2bfu3r4.conftest import REFUSED, evidence, send
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


@pytest.fixture
def attributed(sink):  # noqa: F811
    boundary, rows = sink
    boundary.record = type("Record", (), {"project": "b" * 64})()
    boundary.run = "c" * 64
    boundary.phase = "repair"
    boundary.invocation_id = None
    return boundary, rows


def operator_step(folder, before):
    archive = folder / "archived-session"
    archive.mkdir()
    for source in list(folder.iterdir()):
        if source == archive:
            continue
        if source.is_dir():
            shutil.copytree(source, archive / source.name)
        else:
            shutil.copyfile(source, archive / source.name)
    primary = (folder / qt.SLOTS).read_bytes()
    for name in before:
        if name != qt.SLOTS:
            (folder / name).unlink()
    assert (folder / qt.SLOTS).read_bytes() == primary
    return primary


@pytest.mark.parametrize("earlier_questions", [0, 1])
def test_operator_step_restores_ordinary_asks(tmp_path, attributed, monkeypatch, earlier_questions):
    boundary, rows = attributed
    respondent = Respondent(*[qt.Reply("not_stated")] * 4)
    qt.mount(respondent)
    for _ in range(earlier_questions):                  # an ordinary, completed earlier question
        assert send(boundary, tmp_path).status == "sent"
    with monkeypatch.context() as fault:                # then one failed start, recovery suspended
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
        fault.setattr(qt, "_recover_start", lambda path: None)
        assert send(boundary, tmp_path).status == "unavailable"
    qt._START_BOUNDARIES.pop(tmp_path / qt.SLOTS, None)
    path = tmp_path / (qt.SLOTS + ".intent")
    intent = json.loads(path.read_bytes())
    intent["owner"] = None                              # damaged: refused, as in the repair-3 tests
    path.write_bytes(json.dumps(intent).encode())
    calls = len(respondent.calls)

    pending_stop(tmp_path, boundary, monkeypatch)
    before = evidence(tmp_path)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == REFUSED

    primary = operator_step(tmp_path, before)
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code != REFUSED

    count = len(rows)
    pending_stop(tmp_path, boundary, monkeypatch)
    result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    left = sorted(name for name in evidence(tmp_path) if name != qt.SLOTS)
    assert (result.action, result.code, len(respondent.calls) - calls) == (loop.CONTINUE, "", 1), (
        f"after the operator step: step={result.action}/{result.code}, sends={len(respondent.calls) - calls}, "
        f"primary={json.loads(primary)}, sidecars left={left}, control={control._load(tmp_path).get('status')}, "
        f"decisions={[r.data.get('action') for r in rows[count:] if r.kind == 'control_decision']}")
