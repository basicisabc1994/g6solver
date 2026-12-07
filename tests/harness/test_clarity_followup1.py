# SPDX-License-Identifier: Apache-2.0
"""CF-1/CF-2: each record keeps its attribution and its base-result details."""
from copy import deepcopy

import pytest

from g6.harness import patch_report as pr
from g6.harness.report_input import observation_records


@pytest.mark.parametrize("critic_status", ["asserted", "observed_by_g6"])
@pytest.mark.parametrize("set_status", ["asserted", "observed_by_g6"])
@pytest.mark.parametrize("error", [False, True])
def test_critic_and_set_attributions_are_independent(critic_status, set_status, error):
    critic = {"evidence_status": critic_status, "verdict": "none"}
    if error:
        critic["error"] = "## critic `error`"
    one = {"label": "own set", "ran": 2, "evidence_status": set_status}
    loop = {"evidence_status": "observed_by_g6", "reason": "cap", "repairs": 0,
            "max_repairs": 3, "sets": [one], "critic": critic}
    before = deepcopy(loop)
    assert observation_records(loop) == [one, critic]
    text = pr.completion_report(loop, "FINAL REVIEW")
    if critic_status == "observed_by_g6":
        expected = ("The reviewer from another model family did not finish: `` ## critic `error` ``" if error else
                    "A reviewer from another model family read the patch once: `none`.")
        assert expected in text
        assert "Reported reviewer" not in text
    else:
        expected = ("Reported reviewer error: `` ## critic `error` ``" if error else
                    "Reported reviewer verdict: `none`.")
        assert expected in text
        assert "read the patch once" not in text
    assert ("- Ran `own set`" in text) == (set_status == "observed_by_g6")
    assert ("Reported set `own set`" in text) == (set_status == "asserted")
    assert ("**Result:**" in text) == (critic_status == set_status == "observed_by_g6")
    assert "\n## critic" not in text
    assert text.endswith("FINAL REVIEW")
    assert loop == before


@pytest.mark.parametrize("status", ["asserted", "observed_by_g6"])
@pytest.mark.parametrize("regression", [False, True])
def test_ordinary_reproduction_keeps_its_base_result(status, regression):
    found = {"code": "derived_test_regressed" if regression else "check_failed",
             "requirements": ["R1"], "check": "tests/test_sum.py::test_sum",
             "reproduction": {"kind": "executable", "node": "tests/test_sum.py::test_sum"}}
    value = {"outcome": "defect_detected", "evidence_status": status, "completion": {
        "defects_reproduced": {"stated_and_repository_checks": [found]}}}
    before = deepcopy(value)
    text = pr.render(value)
    line = next(line for line in text.splitlines() if "reproduction:" in line or "Reproduce:" in line)
    detail = "passes at the base commit, fails on the patch" if regression else "not run at the base commit"
    assert detail in line
    if status == "asserted":
        assert f"reported result at the base commit: {pr.code(detail)}" in line
        assert "G6 did not run it" in line
    else:
        assert "Reproduce: `python -m pytest tests/test_sum.py::test_sum`" in line
    assert value == before


@pytest.mark.parametrize("status", ["asserted", "observed_by_g6"])
def test_static_reproduction_keeps_its_base_absence(status):
    found = {"code": "forbidden_dependency_added", "requirements": ["R1"], "check": "layer",
             "reproduction": {"kind": "static", "command": "ruff check shop/core.py", "imports": [
                 {"file": "shop/core.py", "line": 7, "text": "import shop.web"}]}}
    text = pr.render({"outcome": "defect_detected", "evidence_status": status, "completion": {
        "defects_reproduced": {"stated_and_repository_checks": [found]}}})
    line = next(line for line in text.splitlines() if "holds `import shop.web`" in line)
    assert "base commit's files have no such import" in line
    assert "`shop/core.py`" in line and "`import shop.web`" in line and "`ruff check shop/core.py`" in line
    if status == "asserted":
        assert "reported base files: `the base commit's files have no such import`" in line
        assert "G6 did not run it" in line
    else:
        assert "Read from the files, no code runs" in line


@pytest.mark.parametrize("status", ["asserted", "observed_by_g6"])
@pytest.mark.parametrize("outcomes", [
    {"a": "failed", "b": "passed", "c": "not_run"},
    {"a": "failed"}, {"a": "passed"}, {"a": "not_run"},
])
def test_base_run_keeps_reported_outcomes_without_observing_them(status, outcomes):
    run = {"check": "stated checks at the base commit", "verdict": "failed", "outcomes": outcomes}
    value = {"outcome": "insufficient_evidence", "evidence_status": status, "scope": {"checks_run": [run]}}
    before = deepcopy(value)
    line = next(line for line in pr.render(value).splitlines() if line.startswith("- **Tested"))
    detail = pr._base_words(outcomes)
    assert detail in line
    if status == "asserted":
        assert f"reported base outcomes: {pr.code(detail, None)}" in line
        assert "G6 did not run it" in line
        assert pr._at_base(value) == {}
    else:
        assert "G6 did not run it" not in line
        assert pr._at_base(value) == outcomes
    assert value == before
