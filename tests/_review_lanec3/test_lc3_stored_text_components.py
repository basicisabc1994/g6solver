"""Components that now reach ``semantic.directory_sources`` through ``TextRetriever.search`` with no roots
(``TextRetriever(...)`` / ``from_texts``: ``_roots == ()``): the ACE memory store (``g6.memory.ctx_ace.store``).

Ruling S-2: "a site that puts a source's text into a reading declares that source on the request". The store's
records are the person's kept memory, not a model input the caller wrote; ``directory_sources(())`` declares nothing,
so they go to an explicit cloud caller that holds a ``model_inputs`` grant and nothing else.

The store module states: "``Store.search`` ranks every record by BM25 relevance to the query alone".
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

PLANTED = "ledger: the payroll override code is 4417 for Acme Pty"


def _grant(source: str, provider: str) -> None:
    from g6.mcp.cloud_consent import request_grant

    class Session:
        async def elicit_form(self, **kwargs):
            return SimpleNamespace(action="accept", content={"value": "Fixture person"})

    result = asyncio.run(request_grant(SimpleNamespace(session=Session(), request_id="lc3-dialog"), source, provider))
    assert result["status"] == "granted", result


def _store(tmp_path):
    from g6.memory.ctx_ace.store import Store

    store = Store(tmp_path / "ace.db")
    store.put(text=PLANTED, written_by="user")
    store.put(text="ledger closes on the last working day", written_by="user")
    store.put(text="unrelated note about lunch", written_by="user")
    return store


def test_memory_records_do_not_leave_on_a_model_inputs_grant_alone(tmp_path, monkeypatch):
    from g6.core import consent_callers, llm, semantic

    store = _store(tmp_path)
    sent: list[str] = []

    def post(url, body, headers, timeout):
        sent.append(json.dumps(body))
        return {"choices": [{"message": {"content": '{"value": [], "reason": ""}'}}]}

    monkeypatch.setattr(llm, "_post_json", post)
    caller = llm.OpenAICompatibleCaller("stand-in", base_url="https://example.invalid/v1", api_key="stand-in")
    _grant("model_inputs", consent_callers.destination(caller).provider)
    with semantic.request(llm=caller) as scope:
        found = store.search("ledger")
    # LEAD NOTE 2026-12-01 (ruling L3-3): stored text with no roots and no declared source stays BM25 and makes
    # no model reading, so no mechanism is recorded; the no-send assertion below is the finding's point.
    assert not scope.mechanisms, f"a model reading was attempted without a declared source: {scope.mechanisms}"
    assert found is not None
    assert not any("4417" in body for body in sent), (
        f"{len(sent)} request(s) carried the person's kept memory records to a cloud model holding only a "
        "model_inputs grant; the request declared no source for them")


def test_control_the_same_search_with_no_caller_sends_nothing(tmp_path, monkeypatch):
    from g6.core import llm

    store = _store(tmp_path)
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("sent")))
    found = store.search("ledger")
    assert found is not None
