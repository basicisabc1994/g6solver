# SPDX-License-Identifier: Apache-2.0
"""Leading dots do not grant alias spellings or traversal."""
import pytest

from g6.workforce.truth import _test_selection_error
from g6.workforce import truth


@pytest.mark.parametrize("node", [".g6_harness/test_replay_abc.py", "tests/.moved/test_x.py::test_x",
                                  ".hidden/test_x.py", "tests/..hidden/test_x.py"])
def test_leading_dot_component_is_selectable(node):
    assert _test_selection_error(node) == ""


@pytest.mark.parametrize("node", ["./test_x.py", "../test_x.py", "tests/./test_x.py", "tests/../test_x.py",
                                  "tests/.moved./test_x.py", "tests/nul.py", "tests/test_x.py ",
                                  "tests\\test_x.py", "tests//test_x.py", "tests/x.py::$DATA"])
def test_alias_spellings_still_refused(node):
    assert _test_selection_error(node).startswith("G6_E_INPUT_VALIDATION:")


def test_reserved_replay_check_runs_under_bubblewrap(tmp_path, bwrap_backend):
    replay = tmp_path / ".g6_harness" / "test_replay_abc.py"
    replay.parent.mkdir()
    replay.write_text("def test_replay():\n    assert 2 + 2 == 4\n", encoding="utf-8")
    node = ".g6_harness/test_replay_abc.py::test_replay"
    assert truth.run_isolated(node, tmp_path) is True, truth.LAST_RUN
    assert truth.LAST_RUN["started"] is True
    assert truth.LAST_RUN["isolation"]["backend"] == "bubblewrap"

