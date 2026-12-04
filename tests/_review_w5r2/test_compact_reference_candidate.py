"""Candidate C5: legacy advice must not displace every wired follow-up reference."""
import time
from types import SimpleNamespace

from g6.harness import patch_review
from g6.mcp import review_reply


def exercise(count):
    requirements = [{"id": f"R{index}", "text": "Keep behavior", "checks": [],
                     "kind": "requirement", "provenance": "stated", "status": "not_established",
                     "reason": "no stated check", "suggested_test": "State a check"} for index in range(count)]
    result = patch_review._reply(SimpleNamespace(repo="synthetic", base_commit="b" * 40, files=[]),
        requirements, [], [], [], [], [], {}, {}, [], "a" * 64, "", {}, time.monotonic(), task="Keep behavior")
    calls = result["assessment"]["completion"]["follow_up"]
    actions = review_reply.compact(result, "job", None)["assessment"]["next_actions"]
    refs = [item for item in actions if isinstance(item, dict) and "follow_up_index" in item]
    return calls, refs


def test_compact_retains_a_follow_up_reference_with_many_legacy_actions():
    calls, refs = exercise(13)
    assert len(calls) == 13
    assert refs, "All follow-up references fell beyond the compact list's first 12 items"
    assert all(calls[item["follow_up_index"]]["requirement"] == item["requirement"] for item in refs)


def test_control_small_reply_keeps_the_reference_to_the_right_call():
    calls, refs = exercise(1)
    assert len(refs) == 1
    assert refs[0]["follow_up_index"] == 0 and refs[0]["requirement"] == calls[0]["requirement"]
