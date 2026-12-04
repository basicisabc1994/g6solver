"""Candidate: replay renaming chooses a placement the public review refuses.

Real input and placement validation; the assessment itself is a no-execution
sentinel. The original proposal is legal in the very same repository state.
"""
import time
from types import SimpleNamespace

from g6.harness import patch_review, verification_search as vs


def exercise(monkeypatch, tmp_path, *, collision):
    source = "def test_edge():\n    assert False\n"
    original = {"id": "edge", "requirement_id": "R", "intent": "preserve",
                "file": "tests/test_original.py", "source": source, "test": "test_edge"}
    requirement = {"id": "R", "text": "Keep edge behavior", "checks": []}
    replay = vs.ProposedCheck(id="settle-reproduction", requirement_id="R", intent="preserve",
                              file="test_settle_reproduction.py", source=source, test="test_edge")
    if collision:
        # A previous manually reproduced check can leave this folder at root.
        # It does not collide with the original proposal under tests/.
        (tmp_path / vs.placement(replay)).parent.mkdir(parents=True)
    monkeypatch.setattr(patch_review.repo_tests, "checked_repo", lambda root: tmp_path)
    monkeypatch.setattr(patch_review.repo_tests, "snapshot", lambda root: {})
    change = SimpleNamespace(repo=tmp_path, base_commit="b" * 40, files=[])
    monkeypatch.setattr(patch_review.repo_tests, "change", lambda *a, **kw: change)
    sentinel = {"ok": True, "assessment": {"outcome": "insufficient_evidence"}}
    monkeypatch.setattr(patch_review, "_assess", lambda *a, **kw: sentinel)
    # The public entry accepts the original, including its placement, first.
    assert patch_review.review_patch(tmp_path, task="Keep edge behavior", requirements=[requirement],
                                     proposed_checks=[original]) == sentinel
    one = vs.proposed_checks([original], {"R"})[0]
    failure = {"check": one.id, "requirement": "R", "result": "counterexample", "evidence_class": "defect",
               "reproduction": {"text": source, "file": vs.placement(one),
                                "node": vs.placement(one) + "::test_edge"}}
    assessed = {**requirement, "kind": "requirement", "provenance": "stated", "status": "passed_on_stated_checks"}
    reply = patch_review._reply(change, [assessed], [], [], [], [], [], {}, {}, [], "a" * 64,
                                "", {}, time.monotonic(), search=vs.Search(defects=[failure]),
                                task="Keep edge behavior")
    calls = reply["assessment"]["completion"]["follow_up"]
    assert len(calls) == 1 and calls[0]["check"] == "edge"
    return patch_review.review_patch(**calls[0]["cheapest_check"]["arguments"]), sentinel


def test_suggested_replay_is_accepted_when_original_proposal_is_accepted(monkeypatch, tmp_path):
    actual, sentinel = exercise(monkeypatch, tmp_path, collision=True)
    assert actual == sentinel, actual


def test_control_replay_is_accepted_without_the_new_root_placement_collision(monkeypatch, tmp_path):
    actual, sentinel = exercise(monkeypatch, tmp_path, collision=False)
    assert actual == sentinel
