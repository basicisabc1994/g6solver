"""Review 4 of w2b fu3: the sticky Stop state is rewritten IN PLACE on every refused Stop.

control._save truncates and rewrites control.json (Path.write_bytes, no temporary file, no rename).
Repair 3 calls it from _question_recovery_refused on EVERY refused Stop. A process killed inside that
write leaves a torn file; control._load then reads {} and the next refusal re-creates the state with
``used`` defaulted to 0: the session's already-spent continuation is forgotten. After the operator
step the same session is granted a second continuation (and question) beyond MAX_EXTRA_CONTINUATIONS.
Same-process crash simulation (a write that stops half way, then the process is gone); no model or network.
"""
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, control, control_data, question_transport as qt
from tests._review_w2bfu3r4.conftest import REFUSED, evidence, malformed
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import ADMITTED, Respondent
from tests.harness.test_stop_ask_repair1 import candidate
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


class Killed(BaseException):
    """The process ends here; nothing in it runs again."""


@pytest.fixture
def attributed(sink):  # noqa: F811
    boundary, rows = sink
    boundary.record = type("Record", (), {"project": "b" * 64})()
    boundary.run = "c" * 64
    boundary.phase = "repair"
    boundary.invocation_id = None
    return boundary, rows


def reviewing_ask(folder, boundary, monkeypatch):
    """Stand in for the review only, saving its pending ask the way control._events does (used from prior)."""
    chosen = candidate()
    monkeypatch.setattr(loop, "settle", lambda: None)
    monkeypatch.setattr(control, "_frame", lambda: type("Frame", (), {"boundary": boundary})())
    monkeypatch.setattr(loop, "_patch_now", lambda root, base: "a" * 64)

    def advance(*args):
        prior = control._load(folder)
        decided = control.decide({"outside_scope": True, "contradiction": True}, None, "defect_detected",
                                 admitted=ADMITTED, used=prior.get("used", 0), continuable=True,
                                 candidates=[chosen])
        control._STOP.get()[2].update(review_event="d" * 64, boundary=boundary, candidates=[chosen],
                                      review={"root": folder, "base": "HEAD"})
        control._save(folder, {"action": decided["action"], "calibrated": True, "needed": decided["needed"],
                               "used": prior.get("used", 0), "review_event": "d" * 64, "pending": True,
                               "decided": decided, "links": {"competence_event": "f" * 64},
                               "artifact": "e" * 64})
        return loop.Step(loop.STOP, "report")

    monkeypatch.setattr(loop, "_advance", advance)


def test_killed_refusal_write_keeps_the_spent_continuation(tmp_path, attributed, monkeypatch):
    boundary, rows = attributed
    respondent = Respondent(qt.Reply("not_stated"), qt.Reply("not_stated"))
    qt.mount(respondent)
    malformed(tmp_path, boundary, monkeypatch)
    # This session already took its one extra continuation earlier.
    control._save(tmp_path, {"used": control_data.MAX_EXTRA_CONTINUATIONS, "pending": False,
                             "status": "consumed", "decision_event": "f" * 64})
    reviewing_ask(tmp_path, boundary, monkeypatch)
    first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert (first.action, first.code) == (loop.STOP, REFUSED)
    assert control._load(tmp_path)["used"] == control_data.MAX_EXTRA_CONTINUATIONS

    real = Path.write_bytes
    killed = []

    def torn(self, data):
        if self.name == control.STATE and not killed:
            killed.append(self)
            with open(self, "wb") as stream:
                stream.write(data[: len(data) // 2])
            raise Killed()
        return real(self, data)

    monkeypatch.setattr(Path, "write_bytes", torn)
    try:
        loop.advance(tmp_path, TASK, "HEAD", tmp_path)                 # a refused Stop, killed mid-write
    except Killed:
        pass
    monkeypatch.setattr(Path, "write_bytes", real)

    third = loop.advance(tmp_path, TASK, "HEAD", tmp_path)               # the next process
    held = control._load(tmp_path)
    assert third.code == REFUSED
    remembered = held.get("used")

    # Operator step: archive, reconcile (primary kept), remove only the reconciled sidecars.
    for name in evidence(tmp_path):
        if name != qt.SLOTS:
            (tmp_path / name).unlink()
    count = len(rows)
    after = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert (remembered, after.action, len(respondent.calls)) == (control_data.MAX_EXTRA_CONTINUATIONS, loop.STOP, 0), (
        f"killed={bool(killed)}; used after the killed write={remembered}; then the session got a second "
        f"continuation: step={after.action}, asks={len(respondent.calls)}, "
        f"decisions={[r.data.get('extra_continuations') for r in rows[count:] if r.kind == 'control_decision']}")


def test_control_without_kill_the_spent_continuation_holds(tmp_path, attributed, monkeypatch):
    boundary, rows = attributed
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    malformed(tmp_path, boundary, monkeypatch)
    control._save(tmp_path, {"used": control_data.MAX_EXTRA_CONTINUATIONS, "pending": False,
                             "status": "consumed", "decision_event": "f" * 64})
    reviewing_ask(tmp_path, boundary, monkeypatch)
    for _ in range(3):
        assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == REFUSED
    assert control._load(tmp_path)["used"] == control_data.MAX_EXTRA_CONTINUATIONS
    for name in evidence(tmp_path):
        if name != qt.SLOTS:
            (tmp_path / name).unlink()
    after = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert after.action == loop.STOP and not respondent.calls