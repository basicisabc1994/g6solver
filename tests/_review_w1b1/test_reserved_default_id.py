"""Candidate regression; a sandbox setup error is not a reproduced defect.

Python Requirement objects are already accepted and exercised by the committed
test_patch_review.py provenance tests. No host, git process or repository write.
"""
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import patch_review


def request(monkeypatch, requirements):
    monkeypatch.delenv("G6_W1_REVIEW", raising=False)
    monkeypatch.delenv("G6_DEFAULT_REQUIREMENT", raising=False)
    monkeypatch.setattr(patch_review.repo_tests, "checked_repo", lambda _: Path.cwd())
    monkeypatch.setattr(patch_review.repo_tests, "snapshot", lambda _: {})
    monkeypatch.setattr(patch_review.repo_tests, "change", lambda *a: SimpleNamespace())
    monkeypatch.setattr(patch_review, "_assess", lambda *a, **kw: {
        "default_preserve": kw["default_preserve"], "listed": kw["listed"], "stated": a[2]})
    return patch_review.review_patch(Path.cwd(), task="Preserve the baseline", requirements=requirements,
                                     search={"propose": False})


@pytest.mark.parametrize("provenance", ["inferred", "model_hypothesis"])
def test_non_normative_reserved_id_does_not_disable_default(monkeypatch, provenance):
    got = request(monkeypatch, [patch_review.Requirement(
        id="g6-default-preserve", text="An unconfirmed hypothesis", provenance=provenance)])
    # LEAD NOTE 2026-12-02 (ruling W1B1-1): a non-normative item may not take the built-in requirement's id; the
    # request is refused with the existing input code before any review, so it never suppresses the default.
    assert got["completion_state"] == "blocked-escalated", got
    assert got["warning_card"]["code"] == "G6_E_INPUT_VALIDATION"
    assert "default_preserve" not in got, "A listed hypothesis reached the review in place of the default"


@pytest.mark.parametrize("provenance", ["inferred", "model_hypothesis"])
def test_control_non_normative_ordinary_id_keeps_default(monkeypatch, provenance):
    got = request(monkeypatch, [patch_review.Requirement(
        id="hypothesis", text="An unconfirmed hypothesis", provenance=provenance)])
    assert got["default_preserve"] is True


def test_control_caller_stated_requirement_keeps_its_own_path(monkeypatch):
    got = request(monkeypatch, [{"id": "g6-default-preserve", "text": "Caller contract", "checks": []}])
    assert got["default_preserve"] is False and len(got["stated"]) == 1
