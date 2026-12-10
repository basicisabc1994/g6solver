"""Review 1 of w2b fu4: errors that are not question recovery, at a Stop of a HEALTHY session that once asked.

advance() now wraps the whole step (settle, the review in _advance, stop_or_ask) in ``except OSError`` /
``except Exception`` -> control._recovery_step, which persists question_recovery_unknown / _refused and advances the
recovery retry counter. A session that sent one question keeps a completed, admitted ``.state`` sidecar, so
_question_recovery_check treats status REFUSED + present evidence as sticky: an unrelated review bug (RuntimeError) or
three unrelated I/O errors (git missing) make every later Stop question_recovery_refused until the operator archives
the session and deletes valid evidence. Claim 1: only definitive admission failure (or exhausted RECOVERY retries)
is sticky. Also: a transient Stop-state read, and a non-KeyboardInterrupt BaseException.
"""
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests._review_w2bfu4r1.conftest import REFUSED, attributed, evidence, send  # noqa: F401
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


def healthy(folder, boundary, monkeypatch):
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    assert send(boundary, folder).status == "sent" and len(respondent.calls) == 1
    qt.mount(None)
    monkeypatch.setattr(loop, "settle", lambda: None)
    assert sorted(n for n in evidence(folder) if n != qt.SLOTS) == [qt.SLOTS + ".state"]
    if hasattr(qt, "owned_by"):                            # absent before fu3: nothing to admit there
        qt.owned_by("inventory", folder / qt.SLOTS, None)


@pytest.mark.parametrize("error,times", [("runtime", 1), ("oserror", 3)])
def test_unrelated_step_error_does_not_make_valid_evidence_sticky(tmp_path, attributed, monkeypatch, error,
                                                                   times):  # noqa: F811
    boundary, rows = attributed
    healthy(tmp_path, boundary, monkeypatch)
    before = evidence(tmp_path)

    def broken(*args):
        if error == "runtime":
            raise RuntimeError("review bug unrelated to questions")
        raise FileNotFoundError(2, "git not found")

    for _ in range(times):
        with monkeypatch.context() as cut:
            cut.setattr(loop, "_advance", broken)
            try:
                loop.advance(tmp_path, TASK, "HEAD", tmp_path)
            except (RuntimeError, OSError):
                pass                                       # base: the hook raised
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    later = [loop.advance(tmp_path, TASK, "HEAD", tmp_path).code for _ in range(2)]
    assert evidence(tmp_path) == before
    assert later == ["", ""], (f"{error} x{times} in the review made a healthy session refuse: {later}, "
                               f"control={control._load(tmp_path)}")


def test_transient_stop_state_read_is_not_an_operator_refusal(tmp_path, attributed, monkeypatch):  # noqa: F811
    boundary, rows = attributed
    healthy(tmp_path, boundary, monkeypatch)
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    target = tmp_path / control.STATE
    real = Path.read_bytes

    def denied(path):
        if path == target:
            raise PermissionError(13, "sharing violation")
        return real(path)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "read_bytes", denied)
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert first.code != REFUSED, f"a transient Stop-state read told the operator to archive: {first}"
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""


class Injected(BaseException):
    """Neither Exception nor KeyboardInterrupt (as SystemExit/GeneratorExit/CancelledError are)."""


def test_base_exception_in_recovery_gate_does_not_escape_the_hook(tmp_path, attributed, monkeypatch):  # noqa: F811
    boundary, rows = attributed
    healthy(tmp_path, boundary, monkeypatch)
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    control._save(tmp_path, {"used": 0, "status": REFUSED})

    def boom(*args, **kwargs):
        raise Injected()

    # LEAD NOTE 2026-12-10 (w2b fu4 review 1 F-4, lead ruling 4): a stop request (a non-Exception
    # BaseException) propagating out of the Stop hook is correct under the exception-precedence ruling. It
    # must leave consistent state (every file byte-identical: no partial Stop state, no stray temporary, no
    # counter without its decision), and the next Stop with the injection removed runs normally. The only new
    # file allowed is the step lock's own empty lock file; the next Stop taking that lock (wait=0) proves it
    # was released.
    def snapshot():
        return {str(p.relative_to(tmp_path)): p.read_bytes() for p in sorted(tmp_path.rglob("*")) if p.is_file()}

    before, real = snapshot(), qt.owned_by
    monkeypatch.setattr(qt, "owned_by", boom)
    with pytest.raises(Injected):
        loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    after = snapshot()
    assert after.pop(str(Path(".step", "mutex")), b"") == b""
    assert after == before
    monkeypatch.setattr(qt, "owned_by", real)
    step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert step.action == loop.STOP and step.code == REFUSED
