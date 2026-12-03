"""A root ``repository_source`` refuses (a real folder below ``aux.project``, which Windows 11 lets a person make) is
declared UNKNOWN: every cloud recipient is refused, whatever it holds, and a local caller still gets its reading.

Explicit callers are opened with ``semantic.request(llm=...)`` as a host would; ``g6.core.llm._post_json`` is replaced.
"""
from __future__ import annotations

import asyncio
import json
import os
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the device-name rule of contained() is a Windows rule")


def _grant(source: str, provider: str) -> dict:
    from g6.mcp.cloud_consent import request_grant

    class Session:
        async def elicit_form(self, **kwargs):
            return SimpleNamespace(action="accept", content={"value": "Fixture person"})

    return asyncio.run(request_grant(SimpleNamespace(session=Session(), request_id="lc3-dialog"), source, provider))


def _caller(monkeypatch, base_url, reply):
    from g6.core import consent_callers, llm

    sent: list[str] = []

    def post(url, body, headers, timeout):
        sent.append(json.dumps(body))
        return {"choices": [{"message": {"content": reply}}]}

    monkeypatch.setattr(llm, "_post_json", post)
    caller = llm.OpenAICompatibleCaller("stand-in", base_url=base_url, api_key="stand-in")
    return caller, consent_callers.destination(caller), sent


def _root(tmp_path, parent):
    root = tmp_path / parent / "repo"
    (root / "memory").mkdir(parents=True)
    (root / "ledger.py").write_text("ledger_total = 1\nother = 2\n", encoding="utf-8")
    (root / "zeta.py").write_text("zeta = 3\n", encoding="utf-8")
    (root / "memory" / "ledger.md").write_text("ledger migration: close the period first\n", encoding="utf-8")
    (root / "memory" / "zeta.md").write_text("zeta note\n", encoding="utf-8")
    return root


def _run(component, root):
    from g6.context.retrieve import Retriever
    from g6.context.workspace import Workspace
    from g6.grounding.retrieval import TextRetriever

    if component == "retriever":
        return [h.file_path for h in Retriever(root).retrieve("ledger").candidates]
    if component == "workspace":
        return [i.source for i in Workspace(root).memory_items("ledger")]
    return [p.source for p in TextRetriever.from_folder(root / "memory").search("ledger migration")]


COMPONENTS = ["retriever", "workspace", "folder"]


@pytest.mark.parametrize("component", COMPONENTS)
@pytest.mark.parametrize("parent", ["aux.project", "plain-project"])
def test_every_cloud_recipient_is_refused_for_an_unknown_root(tmp_path, monkeypatch, component, parent):
    """``plain-project`` is the control: the same grants let the reading go."""
    from g6.core import cloud_consent as cloud, semantic

    root = _root(tmp_path, parent)
    fixed = _run(component, root)
    caller, to, sent = _caller(monkeypatch, "https://example.invalid/v1", '{"value": ["0"], "reason": ""}')
    assert not to.local
    assert _grant("model_inputs", to.provider)["status"] == "granted"
    _grant("unrecorded", to.provider)                     # whatever this answers, UNKNOWN must stay refused
    if parent.startswith("plain"):
        target = root / "memory" if component == "folder" else root
        assert _grant(cloud.repository_source(target.resolve()), to.provider)["status"] == "granted"
    with semantic.request(llm=caller) as scope:
        got = _run(component, root)
    if parent.startswith("plain"):
        assert len(sent) == 1, scope.mechanisms
    else:
        assert not sent, f"{len(sent)} request(s) left for {to.provider} with an UNKNOWN root"
        assert got == fixed
        assert scope.mechanisms[-1]["reason"] == "consent not given", scope.mechanisms


@pytest.mark.parametrize("component", COMPONENTS)
def test_a_local_caller_still_reads_below_an_unknown_root(tmp_path, monkeypatch, component):
    from g6.core import semantic

    root = _root(tmp_path, "com1.notes")
    caller, to, sent = _caller(monkeypatch, "http://127.0.0.1:9/v1", '{"value": [], "reason": ""}')
    assert to.local, to
    with semantic.request(llm=caller) as scope:
        _run(component, root)
    assert len(sent) == 1, scope.mechanisms
    assert scope.mechanisms[-1]["ran"] is True


@pytest.mark.parametrize("component", COMPONENTS)
def test_an_in_memory_caller_still_reads_below_an_unknown_root(tmp_path, component):
    from g6.core import semantic
    from g6.core.llm import FakeLLM

    root = _root(tmp_path, "nul.backup")
    caller = FakeLLM(default='{"value": [], "reason": ""}')
    with semantic.request(llm=caller):
        _run(component, root)
    assert len(caller.calls) == 1
