# SPDX-License-Identifier: Apache-2.0
"""Grounding supplied text stays offline unless the host declares its source and injects a caller."""
import json
from contextlib import nullcontext

import pytest

from g6.core import semantic
from g6.core.llm import FakeLLM
from g6.grounding import TextRetriever


@pytest.mark.parametrize("outer_scope", [False, True])
def test_supplied_text_does_not_resolve_a_host_model(monkeypatch, outer_scope):
    calls = []
    fake = FakeLLM(default='{"value":["0"]}')
    monkeypatch.setattr(semantic, "resolve_caller", lambda: calls.append(True) or fake)
    with semantic.use_request() if outer_scope else nullcontext():
        hits = TextRetriever([("dogs", "Dogs bark."), ("cats", "Felines nap.")]).search("felines")
    assert [hit.source for hit in hits] == ["cats"]
    assert calls == []
    assert fake.calls == []


def test_supplied_text_keeps_an_explicit_host_caller():
    from g6.core import cloud_consent as cloud

    fake = FakeLLM(default='{"value":["0"]}')
    sources = (cloud.Source.text("fixture:passages", "texts", "Dogs bark. Felines nap."),)
    # LEAD NOTE (rc040 tipfix): b0882e00 (Lane C review 4, closed by design) decides a text's origin at its read,
    # by file identity, so text supplied without a folder stays on its keyword ranking even with a declared
    # source and an explicit caller; the caller is never asked.
    with cloud.request_sources(sources), semantic.request(llm=fake):
        hits = TextRetriever([("dogs", "Dogs bark."), ("cats", "Felines nap.")]).search("felines")
    assert [hit.source for hit in hits] == ["cats"]
    assert fake.calls == []


def test_grounding_invoke_does_not_ask_the_fresh_persons_model(monkeypatch):
    from g6.core import llm
    from g6.mcp import invoke_reply

    fake = FakeLLM(default="unused")
    monkeypatch.setattr(llm, "provider_from_env", lambda *a, **k: fake)
    params = json.dumps({"claim": "add(-2, -3) == -5", "sources": {"test_calc.py":
        "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n\n\n"
        "def test_negative():\n    assert add(-2, -3) == -5\n"}})
    for _ in range(2):
        reply = invoke_reply("grounding", "check_claim", params)
        assert reply["ok"] is True
    assert fake.calls == []
