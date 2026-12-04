"""W5-2 candidate: wire the execution-owned replay metadata, not its stripped view."""
import time
from types import SimpleNamespace

from g6.harness import patch_review, resolution, verification_search as vs
from g6.mcp.review_reply import compact


def case():
    requirement = {"id": "R", "text": "Keep edge behavior", "checks": [],
                   "status": "passed_on_stated_checks", "kind": "requirement", "provenance": "stated"}
    failure = {"check": "edge", "requirement": "R", "result": "counterexample", "evidence_class": "defect",
               "intent": "preserve", "reproduction": {"text": "def test_edge():\n    assert False\n",
               "node": "test_edge.py::test_edge", "base_commit": "b" * 40}}
    return requirement, failure


def test_reproduced_failure_has_follow_up_through_reply():
    requirement, failure = case()
    args = (SimpleNamespace(repo="synthetic", base_commit="b" * 40, files=[]), [requirement],
            [], [], [], [], [], {}, {}, [], "a" * 64, "", {}, time.monotonic())
    reply = patch_review._reply(*args, search=vs.Search(defects=[failure]), task="Keep edge behavior")
    findings = reply["assessment"]["completion"]["defects_reproduced"]["proposed_checks"]
    assert len(findings) == 1  # the finding reached completion
    calls = reply["assessment"]["completion"]["follow_up"]
    assert any(c.get("check") == "edge" for c in calls), calls
    # LEAD NOTE 2026-12-05 (ruling C3 of review 1): compact next_actions carry G6's own wording and a reference to the
    # full call in assessment.completion.follow_up, never the call's arguments; the reference must point at this call.
    refs = [a for a in compact(reply, "job", None)["assessment"]["next_actions"] if isinstance(a, dict)]
    assert any(r.get("follow_up_index") == 0 and r.get("tool") == calls[0].get("tool", "g6_review_patch") for r in refs), refs


def test_control_builder_with_original_execution_metadata_proposes_replay():
    requirement, failure = case()
    calls = resolution.build({"requirements": [requirement], "completion": {
        "defects_reproduced": {"proposed_checks": [failure]}}}, repo="synthetic", task="Keep edge behavior")
    assert len(calls) == 1 and calls[0]["check"] == "edge"
    assert calls[0]["cheapest_check"]["arguments"]["proposed_checks"][0]["test"] == "test_edge"
