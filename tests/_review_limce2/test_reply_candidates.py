"""Unrun candidates for reply provenance, with real ledger withdrawals."""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine
from tests.knowledge.corpus.rig import NOW, serve
from tests.limits.test_context_engine import PROVIDER, grant, project


def call(tool, arguments):
    from g6.mcp import build_server

    async def run():
        async with Client(build_server(), client_info=Implementation(name="claude-code", version="test")) as client:
            return (await client.call_tool(tool, arguments, raise_on_error=False)).data
    return asyncio.run(run())


def logged(scope):
    return any(s["source"] == scope for row in cloud.disclosures() for s in row["sources"])


@pytest.mark.parametrize("late_grant", [False, True])
@pytest.mark.parametrize("stop", [False, True])
def test_empty_search_keeps_sources_admitted_after_preflight(tmp_path, monkeypatch, late_grant, stop):
    rig, _, source, _ = project(tmp_path, monkeypatch)
    scope = None if late_grant else grant(source)
    serve(rig, monkeypatch)
    real_search = engine.search
    observed = []

    def search(*args, **kwargs):
        nonlocal scope
        if late_grant:
            scope = grant(source)  # after the tool's origins preflight, before actual scope/read
        response, refs = real_search(*args, **kwargs)
        assert response.payload["items"] == [] and refs == () and response.backends[0].searched == 1
        observed.append(True)
        if stop:
            cloud.revoke(scope, PROVIDER)
            assert not cloud.is_granted(scope, PROVIDER)
        return response, refs

    monkeypatch.setattr(engine, "search", search)
    reply = call("g6_knowledge_search", {"query": "unmatchedxylophonist"})
    assert observed == [True]
    if stop:
        assert reply.get("ok") is not True, "a newly admitted source's computed count escaped after withdrawal"
    else:
        assert reply["ok"] and reply["result"]["backends"][0]["searched"] == 1
        assert logged(scope), "empty count from a newly admitted source has no disclosure row"


@pytest.mark.parametrize("expired", [False, True])
@pytest.mark.parametrize("stop", [False, True])
def test_empty_search_keeps_expiry_denial_origins(tmp_path, monkeypatch, expired, stop):
    rig, _, source, _ = project(tmp_path, monkeypatch, expires_days=1 if expired else 0)
    scope = grant(source)
    serve(rig, monkeypatch)
    at = NOW + timedelta(days=2)
    monkeypatch.setattr(engine, "_utc", lambda: at)
    real_search = engine.search
    observed = []

    def search(*args, **kwargs):
        response, refs = real_search(*args, **{**kwargs, "clock": lambda: at})
        assert response.payload["items"] == [] and refs == ()
        if expired:
            assert any(d.registration_id == source and d.why == "expired" for d in response.denied)
        else:
            assert response.backends[0].searched == 1
        observed.append(True)
        if stop:
            cloud.revoke(scope, PROVIDER)
            assert not cloud.is_granted(scope, PROVIDER)
        return response, refs

    monkeypatch.setattr(engine, "search", search)
    reply = call("g6_knowledge_search", {"query": "unmatchedxylophonist"})
    assert observed == [True]
    if stop:
        assert reply.get("ok") is not True, "expiry denial escaped with its source binding omitted"
    else:
        assert reply["ok"]
        assert logged(scope), "the granted source's expiry denial was not logged"


@pytest.mark.parametrize("stop", [False, True])
def test_changed_fetch_does_not_confirm_id_after_withdrawal(tmp_path, monkeypatch, stop):
    rig, folder, source, _ = project(tmp_path, monkeypatch)
    pid = rig.items("zyzzyva")[0]["passage_id"]
    scope = grant(source)
    (folder / "ledger.md").write_text("# Rewritten after indexing\n", encoding="utf-8")
    serve(rig, monkeypatch)
    real_read = engine._reread
    observed = []

    def reread(*args, **kwargs):
        result = real_read(*args, **kwargs)
        assert result[0] is None  # the real hash comparison found a changed file
        observed.append(True)
        if stop:
            cloud.revoke(scope, PROVIDER)
            assert not cloud.is_granted(scope, PROVIDER)
        return result

    monkeypatch.setattr(engine, "_reread", reread)
    reply = call("g6_knowledge_passage", {"passage_id": pid, "raw": True})
    assert observed == [True]
    if stop:
        if reply.get("ok") is True:
            guessed = call("g6_knowledge_passage", {"passage_id": "f" * 64, "raw": True})
            expected = {**guessed["result"], "denied": [
                {**guessed["result"]["denied"][0], "passage_id": pid}]}
            assert reply["result"] == expected, "changed-fetch early return confirms an ungranted passage/source"
    else:
        assert reply["ok"] and reply["result"]["denied"] == [
            {"passage_id": pid, "registration_id": source, "why": "changed"}]
