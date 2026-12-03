"""Pure policy tests: no host launch, filesystem, or external consent service."""
from g6.harness import completion_loop as loop


def test_only_authoritative_reproduced_failures_are_repair_feedback():
    from g6.harness.completion_defaults import repair_evidence

    for code in ("check_failed", "derived_test_regressed", "confirmed_expectation_failed"):
        assessment = {"completion": {"defects_reproduced": {"stated_and_repository_checks": [
            {"code": code, "check": "tests/test_x.py::test_x", "reproduction": {"node": "python -m pytest x"}}]}}}
        text = repair_evidence(assessment)
        assert code in text and "Reproduce: python -m pytest x" in text
    assert repair_evidence({"completion": {"defects_reproduced": {"proposed_checks": [
        {"code": "proposed_check_failed", "result": "counterexample"}]}}}) == ""
    assert repair_evidence({"outcome": "defect_detected", "report": "not established?"}) == ""


def test_scout_failures_include_reproduction():
    got = loop.ProbeRun(1, {"test_p.py::test_x": "failed"}, {"test_p.py::test_x": "assert False"}, "", "")
    failing, text = loop.failures_of([("held0", got, got)])
    assert failing and "Reproduce:" in text


def test_blocking_off_is_key_file_only(monkeypatch):
    from g6.harness.completion_defaults import blocking_enabled

    monkeypatch.setenv("G6_LOOP_BLOCK", "off")
    monkeypatch.setattr(loop.keys, "read", lambda: {})
    assert blocking_enabled()
    monkeypatch.setattr(loop.keys, "read", lambda: {"G6_LOOP_BLOCK": "off"})
    assert not blocking_enabled()


def test_other_family_is_symmetric():
    from g6.harness.completion_defaults import other_provider

    assert other_provider("anthropic:claude_code") == "openai:codex"
    assert other_provider("openai:codex") == "anthropic:claude_code"
    assert other_provider("cloud:unknown") == ""
