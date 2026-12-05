"""Review-two acceptance probes; unexecuted after pytest's sandbox setup stop.

These are controls against regressions, not reproduced findings. All completions
are in-memory FakeLLM calls; the optional third-party library is substituted.
"""
import importlib
import json

import pytest

from g6.core import semantic
from g6.core.llm import FakeLLM
from g6.grounding.advisory import GroundingBlock, GroundingInput
from g6.mcp import invoke_reply
from tests.grounding.test_langextract_reading import (
    CLAIM,
    POLICY,
    extraction,
    library_with,
)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    backend = importlib.import_module("g6.sources.ctx_langextract.langextract_backend")
    monkeypatch.setattr(backend, "load_library", lambda: None)
    monkeypatch.setattr("g6.core.door.person_model", lambda: None)
    monkeypatch.setenv("G6_GROUNDING_ENGINE", "auto")
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)


def fields(source):
    return json.dumps({"value": {"supports": source, "contradicts": None, "unrelated": None}})


@pytest.mark.parametrize("op", ["check_claim", "check_claims"])
@pytest.mark.parametrize("state_prefix", [False, True])
def test_original_sources_and_claims_reach_reader(op, state_prefix):
    """Extend repair C1's control to state-like source text as well as claims."""
    claim = "verified_ready cats cannot enter" if state_prefix else CLAIM
    source = "verified_ready Cats can enter." if state_prefix else POLICY
    fake = FakeLLM(default=fields(source))
    with semantic.request(llm=fake):
        out = invoke_reply("grounding", op, json.dumps({
            "claim": claim, "text": claim + ".", "sources": {"record": source}}))
    check = out["result"]["check"] if op == "check_claim" else out["result"]["checks"][0]
    reading = check["model_reading"]
    assert len(fake.calls) == 1
    prompt = json.loads(json.loads(fake.calls[0][1])["text"])["user"]
    assert json.dumps(claim) in prompt.split("<<<TEXT", 1)[0]
    assert prompt.split("<<<TEXT\n", 1)[1].rsplit("\nTEXT>>>", 1)[0] == source
    assert reading["reading"] == ("unclear" if state_prefix else "supports")
    assert reading["passages"][0]["text_at_span"] == source


@pytest.mark.parametrize("quote,start", [(POLICY, 0), (POLICY.lower(), 0), (POLICY, 1)])
def test_library_quote_and_offset_controls_preserve_lexical_result(quote, start):
    library = library_with(extraction(quote=quote, start=start))
    fake = FakeLLM(default='{"value":{"extractions":[]}}')
    data = GroundingInput(claim=CLAIM, sources={"policy": POLICY})
    with semantic.request(llm=None):
        before = GroundingBlock().infer(data.model_copy(update={"judge": "lexical"})).unwrap()
    with semantic.request(llm=fake):
        after = GroundingBlock(langextract_module=library).infer(data).unwrap()
    reading = after["check"].pop("model_reading")
    before.pop("engine_guidance")
    assert after == before
    exact = quote == POLICY and start == 0
    assert reading["quote_found"] is exact
    assert reading["reading"] == ("supports" if exact else "unclear")
    assert (reading["lexical_on_quote"] is not None) is exact


@pytest.mark.parametrize("correct_interval", [False, True])
def test_exact_quote_cannot_move_between_complete_sentence_intervals(correct_interval):
    """Wrong offsets can themselves enclose a whole, different source sentence."""
    first = "Delivery is free."
    source = first + " " + POLICY
    start = len(first) + 1 if correct_interval else 0
    end = len(source) if correct_interval else len(first)
    library = library_with(extraction(start=start, end=end), text=source)
    fake = FakeLLM(default='{"value":{"extractions":[]}}')
    with semantic.request(llm=fake):
        out = GroundingBlock(langextract_module=library).infer(GroundingInput(
            claim=CLAIM, sources={"policy": source})).unwrap()
    reading = out["check"]["model_reading"]
    assert len(fake.calls) == 1
    assert reading["quote_found"] is correct_interval
    assert reading["reading"] == ("supports" if correct_interval else "unclear")
    if correct_interval:
        span = reading["passages"][0]
        assert (span["start"], span["end"]) == (start, end)


@pytest.mark.parametrize("route", ["mcp", "direct", "reader", "registry", "help"])
def test_explicit_caller_required_with_configured_ambient_control(monkeypatch, route):
    fake = FakeLLM(default=fields(POLICY))
    monkeypatch.setattr("g6.core.door.person_model", lambda: fake)
    monkeypatch.setattr(semantic, "resolve_caller", lambda: pytest.fail("ambient resolution"))
    with semantic.request():
        if route in ("mcp", "help"):
            invoke_reply("grounding", "help" if route == "help" else "check_claim", json.dumps({
                "claim": CLAIM, "sources": {"policy": POLICY}}))
        elif route == "direct":
            GroundingBlock().infer(GroundingInput(claim=CLAIM, sources={"policy": POLICY})).unwrap()
        elif route == "reader":
            reader = importlib.import_module("g6.grounding.model_reading")
            reader.model_reading(CLAIM, {"policy": POLICY})
        else:
            from g6.core.registry import get_registry
            get_registry().invoke("grounding", "check_claim", {
                "claim": CLAIM, "sources": {"policy": POLICY}}, llm=fake).unwrap()
    assert not fake.calls


@pytest.mark.parametrize("engine", ["lexical", "unknown", "auto"])
def test_calibration_absent_reading_and_enabled_control(monkeypatch, engine):
    monkeypatch.setenv("G6_GROUNDING_ENGINE", engine)
    api = importlib.import_module("validation.grounding.model_reading")
    row = {"pair_id": "review2", "stratum": "paraphrased", "claim": CLAIM,
           "source": POLICY, "label": "supported"}
    fake = FakeLLM(default=fields(POLICY))
    report = api.evaluate([row], llm=fake)
    enabled = engine == "auto"
    assert report["sets"]["paraphrase"]["abstentions"] == (0 if enabled else 1)
    assert report["rows"][0]["reading"] == ("supports" if enabled else "unclear")
    if not enabled:
        assert "model_reading absent" in report["rows"][0]["reason"]
    assert len(fake.calls) == int(enabled)
