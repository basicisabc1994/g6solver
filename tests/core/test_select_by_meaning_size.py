# SPDX-License-Identifier: Apache-2.0
"""wsemfu3#1 (review 3 of wire-semantic-followup, graded MUST-CLOSE), on this port.

The finding: when a reply had to be made smaller, the size step replaced what had to survive (the issued
``G6_E_CLOUD_CONSENT_REQUIRED``, its card and identity) with a synthesised ``G6_E_INPUT_VALIDATION``, so the agent
rerouted to fixing its input instead of the consent grant. Its ruling: what must survive is chosen first, optional
text is pruned around it, and no code is ever synthesised in place of an issued one.

This port has no MCP egress compaction (the source branch's ``reply_budget``); the class lives in ``g6_select``'s own
size step, which ``rerank="model"`` makes reachable: the model's text can push an answer that fits over the limit.
Every model here is scripted.
"""
from __future__ import annotations

import json

import pytest

from g6.core import llm, selector
from tests.core.test_select_by_meaning import _call, ids, stage, use

CODE = "G6_E_CLOUD_CONSENT_REQUIRED"
ARGS = {"task": "plan the change and check the summary's claims against the sources", "phase": "plan",
        "last_outcome": CODE, "limit": 8}


def wide() -> llm.FakeLLM:
    """A model that places every offered candidate, each with the longest reason G6 keeps, in characters a reply's
    JSON escapes widest. Its own reply is UTF-8 and within what G6 reads of a model (``semantic_proposals``), so the
    reasons are kept: it is G6's reply that grows past its limit, not the model's that is refused."""
    def answer(system: str, user: str) -> str:
        return json.dumps({"order": [{"key": c["key"], "reason": "\U0001f600" * selector.RERANK_REASON}
                                     for c in reversed(json.loads(user)["candidates"])]}, ensure_ascii=False)
    return llm.FakeLLM(answer)


def no_model_size(monkeypatch, request_id: str, surface: str = "python") -> int:
    """The size of the same selection when the person has no model: what the agent's own inputs come to."""
    use(monkeypatch, llm.NoModel())
    # PROPOSED LEAD NOTE 2026-12-06: families lane (5e20a65a) x meaning lane (c0d08b21): the MCP door adds a families
    # line to each candidate, so the same selection with no model is measured on the surface the answer is read on.
    alone = (selector.select(**ARGS, rerank="model", request_id=request_id) if surface == "python"
             else _call({**ARGS, "rerank": "model"}))
    assert alone["ok"] and stage(alone)["why"] == "no model configured; lexical order"
    return len(json.dumps(alone))


@pytest.mark.parametrize("limit", ["reasons", "order"])
@pytest.mark.parametrize("surface", ["python", "mcp"])
def test_model_text_over_the_limit_never_replaces_the_issued_code_or_its_reroute(tmp_path, monkeypatch, limit,
                                                                                 surface):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    rid = "" if surface == "python" else "r" * 12          # the MCP door gives every call a 12-character id
    lexical = selector.select(**ARGS, rerank="lexical", request_id=rid)
    assert lexical["ok"] and lexical["next"]["id"] == "tool:g6_cloud_grant"
    # the answer fits; with the model's text it does not: room for its order and not its reasons, or the very size
    # of the same selection with no model (so only the model's order and reasons can be what is over)
    bound = len(json.dumps(lexical)) + 4000 if limit == "reasons" else no_model_size(monkeypatch, rid, surface)
    monkeypatch.setattr(selector, "MAX_REPLY_BYTES", bound)
    fake = wide()
    use(monkeypatch, fake)
    reply = selector.select(**ARGS, rerank="model") if surface == "python" else _call({**ARGS, "rerank": "model"})
    assert reply["ok"] is True, json.dumps(reply)[:300]
    assert reply["warning_card"]["code"] != "G6_E_INPUT_VALIDATION"
    assert reply["completion_state"] == "qualified-draft"
    # what had to survive did: the issued code the agent passed back, and its reroute to the person's grant
    assert stage(reply, "facts")["facts"]["last_outcome"] == CODE
    assert reply["next"]["id"] == "tool:g6_cloud_grant" and reply["candidates"][0]["call"]["tool"] == "g6_cloud_grant"
    assert len(json.dumps(reply)) <= selector.MAX_REPLY_BYTES
    # the model was asked once, whatever was rebuilt; what was dropped for size is said
    step = stage(reply)
    assert len(fake.calls) == 1 and step["model_calls"] == 1
    assert "size" in step["why"] and "reasons" not in step
    if limit == "reasons":
        assert step["ran"] and step["order"] and ids(reply) != ids(lexical)
    else:
        assert not step["ran"] and "order" not in step and ids(reply) == ids(lexical)


def test_an_answer_over_the_limit_without_model_text_is_still_refused_as_before(monkeypatch):
    """The agent's own inputs, not optional model text, put this answer over the limit: the refusal stands."""
    monkeypatch.setattr(selector, "MAX_REPLY_BYTES", no_model_size(monkeypatch, "") - 100)
    alone = selector.select(**ARGS, rerank="model")            # still no model: refused on the agent's inputs alone
    assert not alone["ok"] and alone["warning_card"]["code"] == "G6_E_INPUT_VALIDATION"
    fake = wide()
    use(monkeypatch, fake)
    reply = selector.select(**ARGS, rerank="model")
    assert not reply["ok"] and reply["warning_card"]["code"] == "G6_E_INPUT_VALIDATION"
    assert len(fake.calls) == 1
