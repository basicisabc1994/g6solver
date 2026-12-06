"""Pure wiring/report tests; synthetic review results claim no child execution."""
from copy import deepcopy
from pathlib import Path

import pytest

from g6.core.llm import FakeLLM, NoModel
from g6.harness import completion_loop as loop, patch_report, verification_proposer
from g6.mcp import review_standard
from g6.workforce import patch_checks


@pytest.fixture
def review(monkeypatch):
    calls = []
    assessment = {"outcome": "insufficient_evidence", "reasons": [], "scope": {}, "requirements": [],
                  "completion": {"activities": [], "test_adequacy": []}}

    def checked(repo, **kwargs):
        calls.append(kwargs)
        return {"assessment": deepcopy(assessment)}

    def bound(check, repo, task, **kwargs):
        return check(repo, task=task, confirmed="stored standard", **kwargs)

    monkeypatch.setattr(loop, "review_patch", checked)
    monkeypatch.setattr(review_standard, "reviewed", bound)   # the Stop review's lookup (since 0.5.0)
    monkeypatch.setattr(verification_proposer, "default_caller", lambda: FakeLLM("{}"))
    monkeypatch.setattr(patch_checks, "review_change", lambda *a, **k: {"status": "not_run", "reason": "fixture",
                                                                     "functions": []}, raising=False)
    monkeypatch.setattr(loop.repo_tests, "change", lambda *a: object())
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    return calls, assessment


def test_final_review_enables_search_and_report_only_adequacy(review):
    calls, _ = review
    loop._final_review(Path("."), "task", "HEAD")
    assert calls[0]["search"] == {"propose": True, "test_adequacy": True}
    assert 1 <= calls[0]["timeout_s"] <= loop.REVIEW_S


def test_final_review_uses_the_confirmed_standard_guard(review):
    calls, _ = review
    loop._final_review(Path("."), "exact task", "HEAD")
    assert calls[0]["confirmed"] == "stored standard"
    assert calls[0]["task"] == "exact task"


def test_final_review_preserves_the_existing_report_verbatim(review):
    _, assessment = review
    assessment["report"] = "Existing report.\nKeep this line."
    text = loop._final_review(Path("."), "task", "HEAD")
    assert text.startswith(assessment["report"] + "\n")
    assert "Old-vs-new" in text


@pytest.mark.parametrize("disabled", [False, True])
def test_final_review_names_why_no_proposer_ran(review, monkeypatch, disabled):
    calls, _ = review
    monkeypatch.setattr(verification_proposer, "default_caller", lambda: NoModel())
    if disabled:
        monkeypatch.setenv("G6_DISABLE_LLM", "1")
    text = loop._final_review(Path("."), "task", "HEAD")
    assert "G6_DISABLE_LLM" in text if disabled else "no model is configured or available" in text
    assert calls[0]["search"] == {"propose": False, "test_adequacy": True}
    assert "Old-vs-new" in text


def test_final_review_reports_a_latched_sharing_refusal_and_keeps_local_work(review, monkeypatch):
    from g6.core import cloud_consent as cloud
    from g6.core.llm import LLMError

    _, assessment = review
    assessment["completion"]["activities"] = [{"activity": "proposer stage", "result": "failed",
                                               "reason": "guard refused", "stage": "example.v1"}]
    told = LLMError(cloud.REQUIRED + ": fixture sharing refused")
    monkeypatch.setattr(loop, "_consent_told", lambda mark=0: told)
    text = loop._final_review(Path("."), "task", "HEAD")
    assert cloud.REQUIRED in text and "sharing" in text
    assert "Old-vs-new" in text


def test_neighbourhood_report_is_bounded_inert_and_keeps_legacy_lines(review):
    plain = {"outcome": "insufficient_evidence"}
    assessment = deepcopy(plain)
    assessment["completion"] = {"neighbourhood": {"targets": [
        {"kind": "sibling", "binding": f"words.caller{i}", "reason": "calls changed helper",
         "changed_symbols": ["words.normalise"]} for i in range(12)]}}
    assessment["completion"]["neighbourhood"]["targets"][0]["binding"] += "`\n## injected"
    _, reviewed = review
    reviewed.update(assessment)
    text = loop._final_review(Path("."), "task", "HEAD")
    assert all(line in text for line in patch_report.render(plain).splitlines())
    assert "words.caller0" in text and "words.normalise" in text
    assert "\n## injected" not in text
    section = text.split("## Callers and siblings", 1)[1].split("\n\n", 1)[0]
    assert len(section.splitlines()) <= 8 and "more" in section


def test_differential_and_adequacy_are_disclosures_and_never_decide(review, monkeypatch):
    assessment = {"outcome": "insufficient_evidence", "completion": {
        "old_vs_new": {"status": "not_run", "reason": "no supported inputs", "functions": [
            {"module": "words.py", "function": "normalise", "status": "not_run", "reason": "no supported inputs"}]},
        "test_adequacy": [{"requirement": "task", "result": "not_run", "reason": "no stated check names it"}]}}
    _, reviewed = review
    reviewed.update(assessment)
    monkeypatch.setattr(patch_checks, "review_change", lambda *a, **k: assessment["completion"]["old_vs_new"])
    text = loop._final_review(Path("."), "task", "HEAD")
    assert "Old-vs-new" in text and "normalise" in text and "no supported inputs" in text
    assert "Test adequacy" in text and "no stated check" in text
    assert assessment["outcome"] == "insufficient_evidence"


def test_default_report_keeps_its_text_when_only_advisory_neighbourhood_varies():
    plain = {"outcome": "insufficient_evidence", "unknowns": [
        "test_calc.py: changed-code loading unknown; not counted"]}
    assessment = deepcopy(plain)
    assessment["completion"] = {"neighbourhood": {"targets": [
        {"kind": "sibling", "binding": "calc.caller", "reason": "calls a changed symbol",
         "changed_symbols": ["calc.add"]}]}}
    assert patch_report.render(assessment) == patch_report.render(plain)
