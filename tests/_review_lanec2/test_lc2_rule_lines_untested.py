"""Tests for two rule lines whose single-line mutation no repair test kills (they pass at this commit).

* S-7 / the elicitor's own comment: "low to medium" names levels without choosing one: keep the words, not a guess;
  a reading may fill only what the fixed reading could not parse.
* S-9 / S-11 at ``Bank.nearest``: a reading that left the fixed result standing is listed in the result's mechanisms.
"""
from __future__ import annotations

from g6.core import semantic
from g6.core.llm import FakeLLM


def test_two_named_levels_keep_the_words_and_ask_no_model():
    from g6.intent_engine.elicitor import IntentElicitor

    caller = FakeLLM(default='{"value":"high"}')
    with semantic.request(llm=caller):
        session = IntentElicitor().elicit("draft a plan", answers={"risk_tolerance": "low to medium"})
    assert session.contract.risk_tolerance == "unknown"
    assert any("low to medium" in a.statement for a in session.contract.assumptions)
    assert caller.calls == []


def test_an_unparsed_answer_may_be_read_control():
    from g6.intent_engine.elicitor import IntentElicitor

    caller = FakeLLM(default='{"value":"high"}')
    with semantic.request(llm=caller):
        session = IntentElicitor().elicit("draft a plan", answers={"risk_tolerance": "whatever the auditors accept"})
    assert len(caller.calls) == 1 and session.contract.risk_tolerance == "high"


def test_exemplar_bank_lists_the_reading_that_kept_its_fixed_result():
    from types import SimpleNamespace

    from g6.metaharness.exemplars import Bank

    bank = Bank([SimpleNamespace(input=f"refund the ledger entry {w}", expected="finance")
                 for w in ("alpha", "beta", "gamma")])
    with semantic.request(llm=FakeLLM(default='{"value":[]}')):
        found = bank.nearest("refund the ledger entry 9", 1)
    assert found, "the fixed rule found no example: the test shows nothing"
    assert any(m["kind"] == "exemplars" and "empty" in m["reason"] for m in bank.mechanisms), bank.mechanisms
