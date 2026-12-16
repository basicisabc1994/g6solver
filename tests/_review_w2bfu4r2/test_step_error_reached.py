"""Review 2 of w2b fu4, claim 2 (F-2): an unrelated exception in the ask, the admission helper, the decision write or
the decision save is the nonsticky stop_step_error, records no refusal status, spends nothing, and the next Stop
proceeds normally.

tests/harness/test_stop_ask_fu4_repair1.py::test_unexpected_stop_exception_is_a_refusal[admission|ask|decision|
decision-save] (restated by lead note d4d74eae) never reaches its injection: it mounts no transport, so the
pending_stop fixture's own `assert decided["action"] == "ask"` raises AssertionError inside _advance, and THAT is what
returns stop_step_error. These nodes are the same rows with a transport mounted, so the review really asks, and with
an explicit check that the injection was reached.
"""
import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests._review_w2bfu4r2.conftest import OLD, REFUSED, UNKNOWN, attributed  # noqa: F401
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

STEP_ERROR = "stop_step_error"


def ordinary(monkeypatch):
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))


@pytest.mark.parametrize("primary", [False, True])
@pytest.mark.parametrize("where", ["admission", "ask", "decision", "decision-save"])
def test_unrelated_ask_error_is_the_nonsticky_step_error(tmp_path, attributed, monkeypatch, where, primary):  # noqa: F811
    boundary, rows = attributed
    if primary:
        (tmp_path / qt.SLOTS).write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    reached = []

    def explode(*args, **kwargs):
        reached.append(where)
        raise RuntimeError("injected unrelated error")

    with monkeypatch.context() as cut:
        if where == "admission":
            real_gate = qt.owned_by

            def gate(action, *args):
                if isinstance(action, tuple) and action[:2] == ("intent", "admit"):
                    explode()
                return real_gate(action, *args)

            cut.setattr(qt, "owned_by", gate)
        elif where == "ask":
            cut.setattr(control, "_ask", explode)
        elif where == "decision":
            cut.setattr(control.control_data, "write_decision", explode)
        else:
            real_save = control._save

            def save(folder, state, **kwargs):
                if state.get("status") == "consumed":
                    explode()
                return real_save(folder, state, **kwargs)

            cut.setattr(control, "_save", save)
        result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert reached, "the injection must be reached (the review must really ask)"
    assert not respondent.calls
    assert not [r for r in rows if r.kind == "control_decision"]
    assert loop._load(tmp_path).get("check_repairs", 0) == 0
    status = control._load(tmp_path).get("status")
    ordinary(monkeypatch)
    following = loop.advance(tmp_path, TASK, "HEAD", tmp_path).code
    refusal_recorded = status in (REFUSED, UNKNOWN)
    assert (result.action, result.code, refusal_recorded, following) == (loop.STOP, STEP_ERROR, False, ""), (
        f"code={result.code} status={status} next={following}")


@pytest.mark.parametrize("primary", [False, True])
def test_unrelated_inventory_error_on_an_ordinary_stop_is_nonsticky(tmp_path, attributed, monkeypatch, primary):  # noqa: F811
    """No decision pending: every ordinary Stop runs stop_or_ask's admission gate (control.py:751). An unexpected
    error from the admission helper (owned_by inventory) is caught at control.py:732-733 as a DEFINITIVE refusal."""
    boundary, rows = attributed
    if primary:
        (tmp_path / qt.SLOTS).write_bytes(OLD)
    monkeypatch.setattr(loop, "settle", lambda: None)
    ordinary(monkeypatch)
    real_gate, reached = qt.owned_by, []

    def gate(action, *args):
        if action == "inventory" and not reached:
            reached.append(action)
            raise RuntimeError("injected unrelated error")
        return real_gate(action, *args)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "owned_by", gate)
        result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert reached
    status = control._load(tmp_path).get("status")
    following = loop.advance(tmp_path, TASK, "HEAD", tmp_path).code
    assert not [r for r in rows if r.kind == "control_decision"]
    assert (result.action, result.code, status in (REFUSED, UNKNOWN), following) == (
        loop.STOP, STEP_ERROR, False, ""), f"code={result.code} status={status} next={following}"
