# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Learning through the real Stop hook (1.0 wave 3, part W3b): a person edits, the hook reviews, and the reproduction
it ran is taken in and rerun on the next change. Real hooks, real confined runs, the real typed record; only
scripted providers, never a host program. Where this machine cannot confine a run the test skips, with the reason."""
from __future__ import annotations

import pytest

from g6.distill.ledger import Stores
from g6.distill.records import FailureRecord
from g6.harness import outcome_history, review_memory
from g6.harness import verification_proposer as proposer
from tests.e2e.test_stop_hook_learning_intent import rig, session_events  # noqa: F401
from tests.e2e.test_stop_hook_review_wiring import PATCH, git

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


def kinds(rig):
    return [e.kind for e in session_events(rig)]


def test_a_stop_review_takes_in_its_reproduction_and_reruns_it_on_the_next_change(rig):
    (rig.repo / "test_words.py").write_text(
        "from words import normalise\n\ndef test_tab():\n    assert normalise('a\\tb') == 'a b'\n", encoding="utf-8")
    git(rig.repo, "add", ".")
    git(rig.repo, "commit", "-qm", "baseline regression check")
    rig.prompt()
    rig.patch()
    rig.stop()
    if why := proposer.boundary(rig.repo):
        pytest.skip(why)

    history = outcome_history.read(rig.repo)
    assert history.retained
    reproduced = [row for row in history.rows if row["classification"] in outcome_history.REPRODUCED]
    assert all(row["custody"]["scope_id"] == review_memory.scope_id() for row in reproduced)
    failures = [f for f in Stores().for_model(FailureRecord).list() if f.source == "outcome_history"]
    assert {f.case_ref for f in failures} == {outcome_history.digest(row) for row in reproduced}
    first = kinds(rig)
    assert first.count("failure_captured") == len(failures) >= 1
    assert "memory_cost" in first and "routing_policy" in first and "memory_retrieved" not in first

    git(rig.repo, "add", ".")
    git(rig.repo, "commit", "-qm", "first patch")
    rig.prompt()
    (rig.repo / "words" / "__init__.py").write_text(PATCH + "\n# another change\n", encoding="utf-8")
    _, assessment = rig.stop()
    retained = [a for a in assessment["completion"]["activities"] if a.get("origin") == "retained"]
    assert retained and any(run["on"] == "patch" for run in retained[0]["runs"])
    events = session_events(rig)
    assert [e.data["admitted"] for e in events if e.kind == "memory_retrieved"].count(True) >= 1
    reused = [e.data for e in events if e.kind == "memory_reused"]
    assert reused and all(e["complete"] for e in reused)
    assert len([f for f in Stores().for_model(FailureRecord).list() if f.source == "outcome_history"]) == len(failures)


def test_a_held_stop_review_writes_no_learning(rig):
    rig.monkeypatch.setenv("G6_LEARNING", "off")
    rig.prompt()
    rig.patch()
    rig.stop()
    assert not outcome_history.read(rig.repo).rows and review_memory.scope_id() == ""
    assert not Stores().for_model(FailureRecord).list()
    assert not {"failure_captured", "memory_retrieved", "memory_reused", "memory_cost", "routing_policy",
                "competence_tally", "knowledge_version", "consolidation_finished"} & set(kinds(rig))
