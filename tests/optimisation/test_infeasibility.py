# SPDX-License-Identifier: Apache-2.0
"""Named integer conflicts, checked on fresh models without overstating an unfinished search."""
from __future__ import annotations

import pytest

pytest.importorskip("ortools")

from g6.optimisation import programmes, solve_cp, solve_mip  # noqa: E402
from g6.optimisation.envelope import INFEASIBLE  # noqa: E402


def _impossible_roster():
    return {
        "variables": {"alice": {"lb": 0, "ub": 1}, "bob": {"lb": 0, "ub": 1}},
        "constraints": [
            {"name": "coverage_monday", "terms": {"alice": 1, "bob": 1}, "lb": 2},
            {"name": "availability_monday", "terms": {"alice": 1}, "ub": 0},
            {"name": "irrelevant", "terms": {"bob": 1}, "lb": 0},
        ],
        "objective": {"bob": 1},
    }


def test_named_roster_conflict_is_freshly_checked_and_minimal(monkeypatch):
    ordinary = programmes._cp_sat
    models = []

    def observed(problem, *args, **kwargs):
        models.append(problem)
        return ordinary(problem, *args, **kwargs)

    monkeypatch.setattr(programmes, "_cp_sat", observed)
    result = solve_cp(**_impossible_roster())
    assert result.code == INFEASIBLE, result.reason
    clash = result.certificate["infeasibility"]
    assert {row["name"] for row in clash["constraints"]} == {"coverage_monday", "availability_monday"}
    assert clash["core_status"] == "INFEASIBLE"
    assert clash["subset_status"] == "INFEASIBLE" and clash["subset_infeasible"] is True
    assert clash["minimal"] is True and not clash["unfinished"]
    assert len(clash["removals"]) == 2
    assert all(trial["status"] in ("OPTIMAL", "FEASIBLE") for trial in clash["removals"])
    assert result.check == {}  # Solver re-solves are not the pure-Python assignment check.
    assert result.completion_state == "blocked-escalated" and not result.solution
    assert result.evidence[0]["certificate"]["infeasibility"] == clash
    for phrase in ("coverage_monday", "availability_monday", "relax one", "fresh solve", "minimal"):
        assert phrase in result.reason
    assert "solver's own" in result.reason
    assert result.warning_card["message"] == result.reason
    # The fresh checks must drop the objective and unrelated rows, and keep the original variable bounds.
    assert len(models) == 5
    assert {row.name for row in models[2].constraints} == {"coverage_monday", "availability_monday"}
    assert {frozenset(row.name for row in model.constraints) for model in models[3:]} == {
        frozenset({"coverage_monday"}), frozenset({"availability_monday"}),
    }
    assert all(model.variables == models[0].variables and not model.objective for model in models[1:])


def test_feasible_cp_has_no_infeasibility_explanation():
    model = _impossible_roster()
    model["constraints"] = model["constraints"][:1]
    result = solve_cp(**model)
    assert result.check["passed"] is True, result.reason
    assert "infeasibility" not in result.certificate


def test_unnamed_rows_are_identified_by_original_index():
    model = _impossible_roster()
    for row in model["constraints"]:
        row.pop("name")
    result = solve_cp(**model)
    clash = result.certificate["infeasibility"]
    assert {row["index"] for row in clash["constraints"]} == {0, 1}
    assert "constraint[0]" in result.reason and "constraint[1]" in result.reason
    assert clash["minimal"] is True


@pytest.mark.parametrize("completed", [1, 2, 3, 4])
def test_explanation_deadline_reports_exactly_what_was_not_finished(monkeypatch, completed):
    # Real solver calls; a deterministic clock exhausts the shared budget after a chosen solve.
    clock = [0.0]
    ordinary = programmes._cp_sat
    calls = []

    def timed(*args, **kwargs):
        raw = ordinary(*args, **kwargs)
        calls.append(raw)
        if len(calls) == completed:
            clock[0] = 10.0
        return raw

    monkeypatch.setattr(programmes, "monotonic", lambda: clock[0], raising=False)
    monkeypatch.setattr(programmes, "_cp_sat", timed)
    result = solve_cp(**_impossible_roster(), time_limit=10)
    assert result.code == INFEASIBLE, result.reason
    clash = result.certificate["infeasibility"]
    assert len(calls) == completed
    assert clash["minimal"] is False and clash["unfinished"]
    assert "partial" in result.reason and "time limit" in result.reason
    assert "not shown minimal" in result.reason
    assert clash["subset_infeasible"] is (completed >= 3)
    assert len(clash["removals"]) == max(0, completed - 3)


def test_all_different_is_included_in_the_reported_set_not_hidden_background():
    result = solve_cp(
        {"alice": {"lb": 0, "ub": 1}, "bob": {"lb": 0, "ub": 1}},
        [{"name": "same_shift", "terms": {"alice": 1, "bob": -1}, "lb": 0, "ub": 0}],
        all_different=[["alice", "bob"]],
    )
    clash = result.certificate["infeasibility"]
    assert {row["name"] for row in clash["constraints"]} == {"same_shift", "all_different[0]"}
    assert clash["subset_infeasible"] is True and clash["minimal"] is True


def test_an_infeasible_single_removal_prevents_the_minimal_claim():
    model = _impossible_roster()
    model["variables"].update({"c": {"lb": 0, "ub": 1}, "d": {"lb": 0, "ub": 1}})
    result = solve_cp(**model, all_different=[["c", "d"]])
    clash = result.certificate["infeasibility"]
    assert clash["subset_infeasible"] is True and clash["minimal"] is False
    assert not clash["unfinished"]
    assert any(trial["constraint"]["name"] == "all_different[0]" and trial["status"] == "INFEASIBLE"
               for trial in clash["removals"])
    assert "not shown minimal" in result.reason


@pytest.mark.parametrize("interrupted", [2, 3, 4])
def test_unknown_from_an_explanation_solve_never_becomes_a_proof(monkeypatch, interrupted):
    ordinary = programmes._cp_sat
    calls = [0]

    def interrupted_solve(*args, **kwargs):
        calls[0] += 1
        if calls[0] == interrupted:
            return {"status": "UNKNOWN", "limit": "TIME"}
        return ordinary(*args, **kwargs)

    monkeypatch.setattr(programmes, "_cp_sat", interrupted_solve)
    result = solve_cp(**_impossible_roster())
    clash = result.certificate["infeasibility"]
    assert result.code == INFEASIBLE and clash["minimal"] is False
    assert clash["subset_infeasible"] is (interrupted == 4)
    assert clash["unfinished"] and "partial" in result.reason and "not shown minimal" in result.reason


def test_mip_explains_that_named_conflicts_require_cp():
    model = _impossible_roster()
    for variable in model["variables"].values():
        variable["integer"] = True
    result = solve_mip(**model)
    assert result.code == INFEASIBLE, result.reason
    assert "clash is not named for MIP in this version" in result.reason
    assert "solve_cp" in result.reason and "infeasibility" not in result.certificate
