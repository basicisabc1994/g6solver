# Review 1 of PR #32, finding F07: a budget under which no probe can ever run still spends a model round.
# The code's own rule: "Do not instantiate even an approved session if no work can start." A run needs
# ``verification_search.MIN_RUN_S`` (5) seconds, but ``InvestigationBudget`` accepts ``run_timeout_s`` from 1, and the
# checks before a round only ask whether the deadline has passed, not whether 5 seconds are left.
from __future__ import annotations

import pytest


@pytest.mark.parametrize("limits", [{"run_timeout_s": 4}, {"run_timeout_s": 1}, {"wall_s": 3.0}])
def test_finding_no_model_round_is_spent_when_no_probe_could_run(kit, limits):
    report, session = kit.investigate([kit.write_round([kit.probe()])] * 3, **limits)
    assert not kit.runs                                   # sound: nothing ran
    assert not session.requests, (len(session.requests), report.stop_reason, report.rounds, report.results)


def test_control_with_five_seconds_a_run_the_round_is_asked_and_the_probe_runs(kit):
    report, session = kit.investigate([kit.write_round([kit.probe()]), kit.write_round([])], run_timeout_s=5)
    assert len(session.requests) == 2 and len(kit.runs) == 2
    assert [timeout for *_, timeout in kit.runs] == [5, 5]


def test_control_a_budget_with_no_run_slot_asks_no_round(kit):
    report, session = kit.investigate([kit.write_round([kit.probe()])], max_runs=1)
    assert not session.requests and report.stop_reason == "run budget"
