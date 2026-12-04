"""No model anywhere in this file (none configured, none injected): the fixed rules alone.

The merge is described as a shared way to ask a model to read text, with "the original matching logic" kept as the
floor (``g6.core.risk_signals``'s new docstring: "The original matching logic remains a reproducible floor"). The
floors themselves moved: the risk classifier, the mission standard derived from it and the coding-agent gate answer
differently for the same words with no model in play. Each expected value below is the release's answer.
"""
from __future__ import annotations

import subprocess
import sys


def test_the_risk_classifier_floor_is_the_releases(monkeypatch):
    from g6.core import risk_signals

    assert risk_signals.classify("fix the password strength meter colours") == (
        risk_signals.DEFAULT_TIER, [risk_signals.DEFAULT_REASON])
    assert risk_signals.classify("wipe the whiteboard notes into a summary")[0] == "R0"
    assert risk_signals.signals("fix the password strength meter colours") == ()


def test_the_public_vocabulary_is_the_releases():
    """``TIER_TERMS`` is exported (``__all__``) and read by callers as the classifier's word list."""
    from g6.core.risk_signals import TIER_TERMS

    words = {tier: set(terms) for tier, terms, _ in TIER_TERMS}
    assert "password" not in words["R3"] and "wipe" not in words["R3"] and "secret" not in words["R3"]


def test_a_missions_standard_is_derived_as_on_the_release():
    """``g6.workforce.acceptance.derive``: the stakes a mission is held to, from its objective's words. A mission
    declared R0 whose objective mentions "password" was R0 on the release; it is R3 here, with no model asked."""
    from g6.workforce import acceptance

    tier = acceptance.derive("fix the password strength meter colours", "R0")[0]
    assert tier == "R0"


def test_the_gate_reads_the_same_words_as_risk_terms():
    """``coding_agent_gate``: "Risk terms are words" (SKILL.md). "hiring", "send", "tax", "wipe" and "password" were
    not among them: these tasks read ``medium`` and ``needs_evidence`` on the release, ``high`` and ``needs_review``
    (a person must review) here."""
    from g6.coding_agent_gate.gate import preflight

    for task in ("summarise the hiring plan", "send a clearer error message when the tax form parser fails",
                 "wipe the whiteboard notes into a summary", "fix the password strength meter colours"):
        decision = preflight(task)
        assert (decision.risk_tier, decision.risk_terms, decision.verdict) == ("medium", (), "needs_evidence"), task


def test_the_risk_classifier_still_imports_only_the_standard_library():
    """The release's module docstring: "It lives here, standard library only, so the workforce can derive a standard
    from it without loading the design block (whose package imports the model router)". It now loads pydantic, the
    model callers and the code that starts host programs."""
    code = ("import sys, warnings; warnings.simplefilter('ignore'); import g6.core.risk_signals; "
            "print(sorted(m for m in ('pydantic', 'g6.core.llm', 'g6.core.host_models', 'g6.core.consent_callers', "
            "'urllib.request', 'subprocess') if m in sys.modules))")
    done = subprocess.run([sys.executable, "-X", "utf8", "-W", "ignore", "-c", code], capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 0, done.stderr[-600:]
    assert done.stdout.strip() == "[]"
