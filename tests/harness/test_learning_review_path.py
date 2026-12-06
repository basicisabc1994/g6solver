# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Learning through the review itself (1.0 wave 3, part W3b): ``review_patch(..., reuse_checks=True)``, the call the
Stop review makes, in a real git repository.

G6's runs are replaced by recorded results with receipts (``test_learning_intake``'s stand-ins and
``test_proposed_checks``'s ``Tiers``), so these tests say nothing about confinement;
``tests/e2e/test_stop_hook_learning.py`` drives the hook with real confined runs. No model is called."""
from __future__ import annotations

import pytest

from g6.harness import review_memory as rm
from g6.harness import session_frame as sf
from g6.harness.patch_review import review_patch
from tests.harness.test_learning_intake import BUG, CALC, SCALE, rig  # noqa: F401
from tests.harness.test_proposed_checks import ADD, TESTS, Tiers, _repo

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")

R1 = [{"id": "R1", "text": "add returns the sum of two integers", "checks": [ADD]}]
KEPT = {"id": "c-scale", "requirement_id": "R1", "intent": "preserve", "file": "test_scale_kept.py", "source": SCALE,
        "test": "test_scale"}
DECIDED = ("outcome", "reasons", "requirements", "unknowns", "next_actions")


@pytest.fixture
def work(rig, tmp_path, monkeypatch):
    """A repository whose base commit is sound and whose working tree plants the defect in ``scale``."""
    rig.repo = _repo(tmp_path / "git", {"calc.py": CALC, "test_calc.py": TESTS})
    (rig.repo / "calc.py").write_text(BUG, encoding="utf-8", newline="\n")
    rig.frame = rig.session("a" * 64)
    Tiers(monkeypatch)

    def review(**kwargs):
        with sf.use(rig.frame):
            return review_patch(rig.repo, task="Keep scale as it is.", requirements=R1, reuse_checks=True, **kwargs)

    rig.ask = review
    return rig


def activities(got, origin="retained"):
    return [a for a in got["assessment"]["completion"]["activities"] if a.get("origin") == origin]


def test_a_review_takes_in_its_reproduction_and_the_next_review_reruns_it(work):
    first = work.ask(proposed_checks=[KEPT])
    assert first["assessment"]["outcome"] == "insufficient_evidence", first["assessment"]["reasons"]
    [row] = work.rows()
    assert row["classification"] == "counterexample" and row["custody"]["origin_task_id"] == "a" * 64
    [failure] = work.failures()
    assert failure.provenance["custody"]["receipt"] == row["receipt"]
    assert [e["status"] for e in work.of("failure_captured")] == ["saved"]
    assert activities(first) == [] and work.of("memory_retrieved") == []

    runs = len(work.runs)
    second = work.ask()   # nothing proposed: the retained reproduction is what runs
    [again] = activities(second)
    assert again["result"] == "counterexample" and again["sha256"] == row["check"]["sha256"]
    assert len(work.runs) == runs + 2 and second["assessment"]["outcome"] == "insufficient_evidence"
    [retrieved] = work.of("memory_retrieved")
    assert (retrieved["match"], retrieved["admitted"], retrieved["rank"]) == ("symbol", True, 0)
    [reused] = work.of("memory_reused")
    assert (reused["result"], reused["complete"]) == ("finding", True)
    assert len(work.failures()) == 1 and len(work.rows()) == 2   # seen again: a version of the row, no new failure
    assert [c["complete"] for c in work.of("memory_cost")] == [True, True]

    (work.repo / "calc.py").write_text(CALC, encoding="utf-8", newline="\n")
    (work.repo / "note.txt").write_text("repaired\n", encoding="utf-8", newline="\n")   # still a change to review
    third = work.ask()
    assert [a["result"] for a in activities(third)] == ["not_refuted"]
    assert [e["result"] for e in work.of("memory_reused")] == ["finding", "passed"]
    assert "repaired" in [t["tally"] for t in work.of("competence_tally")]


def test_learning_changes_no_decided_field_of_the_review(work):
    """Brief: with learning held, intake and consolidation write nothing and the review result is unchanged."""
    work.allowed = False
    held = work.ask(proposed_checks=[KEPT])
    assert work.rows() == () and work.failures() == [] and rm.scope_id() == ""
    # PROPOSED LEAD NOTE 2026-12-06: W2b merge (a511fdad) x W3b: a review with a session frame now writes W2b's
    # per-review control record (control.py), learning held or not; those kinds are no learning intake or consolidation,
    # so they are named here and every other kind stays refused.
    assert {e.kind for e in work.events} <= {"check_recorded", "self_view", "confidence_assessed", "overclaim_observed",
                                             "claim_fingerprint", "control_decision"}
    files = work.home_files()

    work.allowed = True
    learned = work.ask(proposed_checks=[KEPT])
    assert len(work.failures()) == 1 and work.home_files() != files
    for field in DECIDED:
        assert learned["assessment"][field] == held["assessment"][field], field
    assert learned["completion_state"] == held["completion_state"]


def test_a_fault_in_learning_leaves_the_review_as_it_was(work, monkeypatch):
    plain = work.ask(proposed_checks=[KEPT])

    def broken(*args, **kwargs):
        raise OSError("the learning store cannot be read")

    monkeypatch.setattr(rm, "_after", broken)
    monkeypatch.setattr(rm, "rank", broken)
    monkeypatch.setattr(rm, "row_custody", broken)
    got = work.ask(proposed_checks=[KEPT])
    assert got["assessment"]["outcome"] == plain["assessment"]["outcome"]
    assert [r["status"] for r in got["assessment"]["requirements"]] == [
        r["status"] for r in plain["assessment"]["requirements"]]
    assert got["completion_state"] == plain["completion_state"]
    assert [a["result"] for a in activities(got)] == ["counterexample"]   # the regression check still ran
    assert not [a for a in got["assessment"]["completion"]["activities"] if a.get("stopped")]
