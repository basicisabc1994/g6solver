"""Caller proposals cannot claim ids minted by G6's proposer."""
import pytest

from g6.harness import patch_review, verification_search as vs


def proposal(ident):
    return {"id": ident, "requirement_id": "R1", "intent": "change", "file": "test_case.py",
            "source": "def test_case():\n    assert True\n"}


@pytest.mark.parametrize("ident", ["g6p-check-1", "g6p-scenario-1", "g6p-example-1", "g6p-"])
def test_proposer_id_refuses_before_repository_or_execution(tmp_path, monkeypatch, ident):
    def unexpected(*args, **kwargs):
        pytest.fail("input validation must precede repository access and execution")

    monkeypatch.setattr(patch_review.repo_tests, "checked_repo", unexpected)  # ADAPTED: current repository boundary.
    monkeypatch.setattr(patch_review, "_execute", unexpected)
    got = patch_review.review_patch(
        tmp_path / "absent", task="Check the calculation.",
        requirements=[{"id": "R1", "text": "calculation", "checks": []}],
        proposed_checks=[proposal(ident)])
    assert got["ok"] is False
    assert got["warning_card"]["code"] == "G6_E_INPUT_VALIDATION", got
    assert "assessment" not in got
    assert ident in got["warning_card"]["message"]


def test_caller_namespace_control():
    [check] = vs.proposed_checks([proposal("caller-check-1")], {"R1"})
    assert check.id == "caller-check-1"
