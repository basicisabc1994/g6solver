"""Candidate C1: a wired follow-up must be a valid public g6_review_patch call.

No repository, provider, model, subprocess or network is touched. Validate the
exact returned arguments using the product's input validator, not a test schema.
"""
import inspect
import time
from types import SimpleNamespace

from g6.harness import patch_review


def reply():
    requirement = {"id": "R", "text": "Keep whitespace behavior", "checks": [],
                   "status": "not_established", "kind": "preserve", "provenance": "stated",
                   "reason": "no stated check"}
    return patch_review._reply(
        SimpleNamespace(repo="synthetic", base_commit="b" * 40, files=[]), [requirement],
        [], [], [], [], [], {}, {}, [], "a" * 64, "", {}, time.monotonic(), task="Keep whitespace behavior")


def validate(arguments):
    bound = inspect.signature(patch_review.review_patch).bind(**arguments)
    bound.apply_defaults()
    names = inspect.signature(patch_review._inputs).parameters
    return patch_review._inputs(**{key: bound.arguments[key] for key in names})


def test_wire_follow_up_is_accepted_by_public_input_schema():
    calls = reply()["assessment"]["completion"]["follow_up"]
    assert len(calls) == 1
    assert calls[0]["cheapest_check"]["tool"] == "g6_review_patch"
    # Expected to fail at 156b3a9d: _Refused says provenance/kind are set by G6.
    accepted = validate(calls[0]["cheapest_check"]["arguments"])
    assert accepted[0][0].id == "R"


def test_control_public_requirement_is_accepted_by_same_validator():
    accepted = validate({"repo": "synthetic", "task": "Keep whitespace behavior",
                         "requirements": [{"id": "R", "text": "Keep whitespace behavior", "checks": []}],
                         "base": "b" * 40, "search": {"propose": True}})
    assert accepted[0][0].id == "R"
    assert accepted[-1]["propose"] is True
