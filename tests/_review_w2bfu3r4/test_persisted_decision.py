"""Review 4 of w2b fu3: what a refused Stop leaves in control.json.

Review 3 suspected that a refusal persists decided.extra_continuations = 1 while used stays 0. No code
reads that field after a refusal (only _finish_decision overwrites it), so this records the state only.
"""
import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests._review_w2bfu3r4.conftest import REFUSED, malformed
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


@pytest.mark.xfail(strict=True, reason="known limit: a refused Stop can retain a planned continuation with no spent slot")
def test_refused_stop_persists_no_planned_continuation(tmp_path, sink, monkeypatch):  # noqa: F811
    boundary, rows = sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    malformed(tmp_path, boundary, monkeypatch)
    pending_stop(tmp_path, boundary, monkeypatch)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == REFUSED
    state = control._load(tmp_path)
    assert state["used"] == 0 and not [r for r in rows if r.kind == "control_decision"]
    assert state.get("decided", {}).get("extra_continuations", 0) == state["used"], state
