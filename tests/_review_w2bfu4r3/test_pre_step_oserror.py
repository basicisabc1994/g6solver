"""Review 3 of w2b fu4, claim 1 and look-hard (a): an error before the step is the nonsticky stop_step_error with
nothing persisted, and a transient/unrelated error never becomes sticky.

completion_loop.advance() now sends EVERY exception before the step (session lock, settle, mkdir) to
control._recovery_step(..., review=False). The table classifies any OSError there as recovery I/O
(question_recovery_unknown), _recovery_failure persists the durable retry count WITHOUT holding the session lock, and
the third one is "exhaustion": sticky question_recovery_refused. Once the session has a persistent
question_slots.json.state record (any earlier question), the next Stop after the fault is gone is still refused and
needs the operator archive step, although no question recovery evidence was ever involved.
"""
import contextlib

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink  # noqa: F401
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64


def files(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}


@pytest.mark.parametrize("where", ["lock", "settle"])
def test_pre_step_oserror_is_nonsticky_and_writes_nothing(tmp_path, attributed_sink, monkeypatch, where):  # noqa: F811
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    # An earlier, completed question: the persistent recovery record (.state) exists, as in any asked session.
    assert qt.dispatch(boundary, tmp_path, "earlier", candidate_event=H, pre_checkpoint_sha256=H).status == "sent"
    assert (tmp_path / (qt.SLOTS + ".state")).exists()
    qt.mount(None)
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    real_held, reached = loop._held, []

    @contextlib.contextmanager
    def busy_lock(session):
        reached.append(where)
        raise PermissionError(13, "sharing violation on the session lock file")
        yield

    def settle_fails():
        reached.append(where)
        raise PermissionError(13, "owing folder unreadable")

    with monkeypatch.context() as cut:
        if where == "lock":
            cut.setattr(loop, "settle", lambda: None)
            cut.setattr(loop, "_held", busy_lock)
        else:
            cut.setattr(loop, "settle", settle_fails)
        before = files(tmp_path)
        codes = [loop.advance(tmp_path, TASK, "HEAD", tmp_path).code for _ in range(3)]
        after = files(tmp_path)
    assert reached == [where] * 3
    monkeypatch.setattr(loop, "settle", lambda: None)
    monkeypatch.setattr(loop, "_held", real_held)
    again = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    written = sorted(name for name in after if after[name] != before.get(name))
    assert (codes, written, again.code) == (["stop_step_error"] * 3, [], ""), (
        f"pre-step OSError x3 -> codes {codes}, files written outside the session lock {written} "
        f"(control state {control._load(tmp_path)}); fault removed, next Stop {again.code!r}")
