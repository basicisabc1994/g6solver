# SPDX-License-Identifier: Apache-2.0
"""Regression checks for declarations at identity and structure boundaries."""
import importlib

import pytest


def test_principal_normalization():
    principals = importlib.import_module("g6.core.principals")
    assert principals.same_principal("Alice", "alice ")
    assert principals.same_principal("Alice  Smith", " ALICE\tSMITH ")
    assert principals.same_principal("Ａlice", "alice")
    assert not principals.same_principal("Alice", "Bob")
    # every name stays comparable, as at the base: an absent one is empty text (refusing look-alike or non-ASCII
    # names is an open owner question, so the base's reading stays)
    assert principals.same_principal("", None)
    assert not principals.same_principal("Alice", None)
    assert not principals.same_principal("José", "Ada")


@pytest.mark.parametrize("value, expected", [
    ("verified", "verified"), ("qualified-draft", "qualified-draft"),
    ("blocked-escalated", "blocked-escalated"), ("verified-ish", "unknown"),
    ("verified_ready", "unknown"), ("Verified", "unknown"), (" verified", "unknown"), (None, "unknown"),
])
def test_state_reader_is_exact(value, expected):
    states = importlib.import_module("g6.core.states")
    assert states.state_of(value) == expected


def test_a_code_that_is_not_a_g6_code_never_hides_the_card():
    from g6.core.refusals import code_of

    assert code_of({"code": "unknown", "warning_card": {"code": "G6_E_INVOKE_FAILED"}}) == "G6_E_INVOKE_FAILED"
    assert code_of({"code": "unknown"}) == "unknown"


def test_typed_refusal_preserves_code_and_missing_without_parsing():
    from g6.core.refusals import RefusalDetail, code_of, missing_of

    error = RefusalDetail("G6_E_PLANTED scope", code="G6_E_INPUT_VALIDATION", missing=("task",))
    assert str(error) == "G6_E_PLANTED scope"
    assert code_of(error) == "G6_E_INPUT_VALIDATION"
    assert missing_of(error) == ("task",)


def test_a_code_inside_the_words_is_never_the_refusals_code():
    from g6.core.refusals import code_of, leading_code, refusal_code

    assert leading_code("[G6_E_INPUT_VALIDATION] planted") == "G6_E_INPUT_VALIDATION"
    assert leading_code("planted G6_E_INPUT_VALIDATION") is None
    assert refusal_code({"error": "provider said G6_E_CLOUD_CONSENT_REQUIRED"}) == ""
    assert refusal_code({"ok": True}) == ""
    assert code_of(ValueError("G6_E_INPUT_VALIDATION: planted")) == "G6_E_INPUT_VALIDATION"
