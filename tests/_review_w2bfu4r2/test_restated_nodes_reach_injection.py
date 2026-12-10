"""Review 2 of w2b fu4, question (g): lead note d4d74eae restated
tests/harness/test_stop_ask_fu4_repair1.py::test_unexpected_stop_exception_is_a_refusal[admission|ask|decision|
decision-save] to stop_step_error. That test mounts no transport, so control.decide returns "defer" and the
pending_stop fixture's own `assert decided["action"] == "ask"` raises inside _advance: the nodes pass on the
fixture's AssertionError, never reaching their injection. This node is the [ask] row verbatim plus a reach check.
"""
import pytest

from g6.harness import completion_loop as loop, control
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink  # noqa: F401
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


# LEAD NOTE 2026-12-10 (w2b fu4 r3, Q1): evidence-only. This node is the OLD vacuous [ask] row verbatim (no transport
# mounted), so it cannot pass by design; it is superseded by the fixed row in 42a843cf
# (tests/harness/test_stop_ask_fu4_repair1.py::test_unexpected_stop_exception_is_a_refusal[ask], which mounts a
# transport and asserts the injection is reached). Strict xfail; assertions unchanged.
@pytest.mark.xfail(strict=True, reason="evidence-only: the old vacuous row, superseded by the fixed row in 42a843cf")
def test_restated_ask_row_reaches_its_injection(tmp_path, attributed_sink, monkeypatch):  # noqa: F811
    boundary, rows = attributed_sink
    pending_stop(tmp_path, boundary, monkeypatch)
    reached, fixture_errors = [], []
    real_advance = loop._advance

    def advance(*args):
        try:
            return real_advance(*args)
        except AssertionError as exc:
            fixture_errors.append(str(exc).splitlines()[0])
            raise

    def explode(*args, **kwargs):
        reached.append(True)
        raise RuntimeError("injected")

    monkeypatch.setattr(loop, "_advance", advance)
    monkeypatch.setattr(control, "_ask", explode)
    result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert result.code == "stop_step_error"  # what the restated node checks
    assert reached and not fixture_errors, f"injection reached={bool(reached)}; fixture error: {fixture_errors}"
