"""Ruling S-2 with an EXPLICIT caller: a cloud recipient that holds a ``model_inputs`` grant and nothing else.

The caller is put into the semantic request by the test, as a host would (``semantic.request(llm=...)``). The cloud
recipient is ``OpenAICompatibleCaller`` at ``https://example.invalid/v1`` with ``g6.core.llm._post_json`` replaced, so
nothing can leave; the grant is made through the release's own dialog path. Workspace notes and knowledge passages
must not reach it; the same call with every source granted is the control.
"""
from __future__ import annotations

import asyncio
import json
import socket
from types import SimpleNamespace

import pytest

PLANTED = "ledger migration 7781 belongs to Acme Pty"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    connect = socket.socket.connect

    def local_only(self, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) and address else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise ConnectionRefusedError(f"the lane-c2 review tests reach no network service: {address!r}")
        return connect(self, address, *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: (_ for _ in ()).throw(ConnectionRefusedError()))
    monkeypatch.setattr(socket.socket, "connect", local_only)


def _grant(source: str, provider: str) -> None:
    from g6.mcp.cloud_consent import request_grant

    class Session:
        async def elicit_form(self, **kwargs):
            return SimpleNamespace(action="accept", content={"value": "Fixture person"})

    result = asyncio.run(request_grant(SimpleNamespace(session=Session(), request_id="lc2-dialog"), source, provider))
    assert result["status"] == "granted", result


def _cloud(monkeypatch, reply):
    from g6.core import consent_callers, llm

    sent: list[str] = []

    def post(url, body, headers, timeout):
        sent.append(json.dumps(body))
        return {"choices": [{"message": {"content": reply}}]}

    monkeypatch.setattr(llm, "_post_json", post)
    caller = llm.OpenAICompatibleCaller("stand-in", base_url="https://example.invalid/v1", api_key="stand-in")
    provider = consent_callers.destination(caller).provider
    _grant("model_inputs", provider)
    return caller, provider, sent


def _workspace(tmp_path):
    root = tmp_path / "project"
    (root / "memory").mkdir(parents=True)
    (root / "memory" / "ledger.md").write_text(PLANTED + "\n", encoding="utf-8")
    (root / "memory" / "payroll.md").write_text("payroll run for March\n", encoding="utf-8")
    return root


@pytest.mark.parametrize("share_folder", [False, True])
def test_workspace_notes_leave_only_under_the_folders_grant(tmp_path, monkeypatch, share_folder):
    from g6.context.workspace import Workspace
    from g6.core import cloud_consent as cloud, semantic

    root = _workspace(tmp_path)
    caller, provider, sent = _cloud(monkeypatch, '{"value": ["0"], "reason": ""}')
    if share_folder:                                     # control: the folder shared too, so the reading may go
        _grant(cloud.repository_source(root.resolve()), provider)
    with semantic.request(llm=caller) as scope:
        items = Workspace(root).memory_items("ledger")
    assert [i.source for i in items] == ["memory/ledger.md"]
    if share_folder:
        assert len(sent) == 1, scope.mechanisms
    else:
        assert not sent, f"{len(sent)} request(s) carried workspace notes on a model_inputs grant alone"
        assert "consent" in scope.mechanisms[-1]["reason"]


rig_module = pytest.importorskip("tests.knowledge.corpus.rig", reason="run from the tree's root: its rig is needed")


def test_knowledge_passages_do_not_leave_on_a_model_inputs_grant_alone(tmp_path, monkeypatch):
    from g6.core import semantic

    rig = rig_module.make(tmp_path, monkeypatch, build=False)
    rig.folder.mkdir(parents=True, exist_ok=True)
    (rig.folder / "a.md").write_text(PLANTED + " first\n", encoding="utf-8")
    (rig.folder / "b.md").write_text(PLANTED + " second\n", encoding="utf-8")
    rig.add(backends=())
    caller, _, sent = _cloud(monkeypatch, '{"value": false, "reason": ""}')
    with semantic.request(llm=caller) as scope:
        items = rig.items("ledger migration")
    assert len(items) == 2
    assert any(m["kind"] == "conflict" for m in scope.mechanisms), "no reading was attempted: the test shows nothing"
    assert not sent, f"{len(sent)} request(s) carried passages of a folder shared with no one"
