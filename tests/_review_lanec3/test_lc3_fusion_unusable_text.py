"""Repair 2 (F2): ``fuse()`` again receives every backend hit, and S-2's ``refs`` are computed from the usable hits only.

But ``fuse()`` holds a semantic reading of its own (the ``conflict`` caution, ``_fuse.py`` lines 134-136) that sends
``first[pid].passage.text`` for the first 8 pairs of ALL ranked hits. A hit the engine could not use (its file changed
after indexing, or its registration was withdrawn during the run) is still ranked, so its indexed text goes to the
explicit caller while the request declares only the usable passages' sources.

Explicit caller: an ``OpenAICompatibleCaller`` at ``https://example.invalid/v1`` with ``g6.core.llm._post_json``
replaced (nothing can leave), put into ``semantic.request`` by the test as a host would. Grants are made through the
release's own dialog path. Local SQLite index only (``backends=()``); every non-loopback socket is refused.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

rig_module = pytest.importorskip("tests.knowledge.corpus.rig", reason="run from the tree's root: its rig is needed")

PLANTED = "payroll override code 4417 for Acme Pty"
OTHER = "the team reviews the change before it ships"


def _grant(source: str, provider: str) -> None:
    from g6.mcp.cloud_consent import request_grant

    class Session:
        async def elicit_form(self, **kwargs):
            return SimpleNamespace(action="accept", content={"value": "Fixture person"})

    result = asyncio.run(request_grant(SimpleNamespace(session=Session(), request_id="lc3-dialog"), source, provider))
    assert result["status"] == "granted", result


def _cloud(monkeypatch):
    from g6.core import consent_callers, llm

    sent: list[str] = []

    def post(url, body, headers, timeout):
        sent.append(json.dumps(body))
        return {"choices": [{"message": {"content": '{"value": false, "reason": ""}'}}]}

    monkeypatch.setattr(llm, "_post_json", post)
    caller = llm.OpenAICompatibleCaller("stand-in", base_url="https://example.invalid/v1", api_key="stand-in")
    return caller, consent_callers.destination(caller).provider, sent


def _registration(rig, path):
    from pathlib import PurePath

    from g6._context_engine._registry import ProjectStore

    found = [r.id for r in ProjectStore(rig.binding).registrations()
             if PurePath(r.root.replace("\\", "/")).name == path.name]
    assert len(found) == 1, (path, [(r.id, r.root) for r in ProjectStore(rig.binding).registrations()])
    return found[0]


def _setup(tmp_path, monkeypatch, *, change_other: bool):
    """``knowledge/`` holds two usable notes (granted to the cloud model); ``other/`` holds one note with PLANTED,
    a folder never shared with it. With ``change_other`` that note is changed after indexing (its text removed)."""
    rig = rig_module.make(tmp_path, monkeypatch, build=False)
    rig.folder.mkdir(parents=True, exist_ok=True)
    (rig.folder / "a.md").write_text(OTHER + " 1\n", encoding="utf-8")
    (rig.folder / "b.md").write_text(OTHER + " 2\n", encoding="utf-8")
    other = rig.project / "other"
    other.mkdir()
    (other / "c.md").write_text(OTHER + " 3. " + PLANTED + "\n", encoding="utf-8")
    rig.add(backends=())
    rig.add(str(other), backends=())
    if change_other:
        (other / "c.md").write_text("an unrelated line written after the folder was indexed\n", encoding="utf-8")
    from g6._context_engine._scope import consent_scope

    caller, provider, sent = _cloud(monkeypatch)
    _grant("model_inputs", provider)
    _grant(consent_scope(_registration(rig, rig.folder)), provider)
    return rig, caller, sent


def test_text_of_a_passage_the_search_could_not_use_does_not_reach_the_cloud_reading(tmp_path, monkeypatch):
    from g6.core import semantic

    rig, caller, sent = _setup(tmp_path, monkeypatch, change_other=True)
    with semantic.request(llm=caller) as scope:
        response = rig.search(OTHER, top_k=2)
    items = response.payload["items"]
    assert {i["path"].rsplit("/", 1)[-1] for i in items} == {"a.md", "b.md"}, items
    assert response.denied, "c.md was not seen as changed: the test shows nothing"
    assert sent, f"no reading went to the granted cloud model: the test shows nothing ({scope.mechanisms})"
    carrying = [body for body in sent if "4417" in body]
    assert not carrying, (
        f"{len(carrying)} of {len(sent)} request(s) to the cloud model carried the indexed text of other/c.md, a "
        "passage the search refused as changed, from a folder never shared with that model; the request declared "
        "only the usable passages of knowledge/")


def test_control_the_same_search_with_every_hit_usable_is_refused_for_the_unshared_folder(tmp_path, monkeypatch):
    """Control: when other/c.md is usable its source is declared, so no request carries it (the seam works)."""
    from g6.core import semantic

    rig, caller, sent = _setup(tmp_path, monkeypatch, change_other=False)
    with semantic.request(llm=caller) as scope:
        response = rig.search(OTHER, top_k=3)
    assert len(response.payload["items"]) == 3
    assert any(m["kind"] == "conflict" for m in scope.mechanisms), "no reading was attempted: the control shows nothing"
    assert not any("4417" in body for body in sent)
