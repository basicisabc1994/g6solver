"""The Context Engine (``g6_knowledge_search`` and its library form): a search over the person's own folders.

Uses the tree's own synthetic corpus and rig (``tests/knowledge/corpus``; run from the tree's root so ``tests`` is
importable). No backend but the local SQLite index is selected (``backends=()``), and every socket connection is
refused for the length of each test.

The release's rules held here:
* the planner runs "inside limits fixed before the run"; with ``Limits(model_calls=0)`` no model is asked, and the
  decision record's ``costs["model_calls"]`` is what was asked;
* a model request that carries retrieved passages "is sent under those sources' consent" (``_planner.run``), and a
  search made with ``destination="local"`` keeps its passages on this machine.
"""
from __future__ import annotations

import json
import socket

import pytest

from lc1_support import configured, grant, kinds

rig_module = pytest.importorskip("tests.knowledge.corpus.rig", reason="run from the tree's root: its test corpus is needed")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Nothing but this machine's own loopback (the event loop's self-pipe on Windows) may be connected to."""
    connect = socket.socket.connect

    def local_only(self, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) and address else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise ConnectionRefusedError(f"the lane-c1 review tests reach no network service: {address!r}")
        return connect(self, address, *args, **kwargs)

    def refuse(*args, **kwargs):
        raise ConnectionRefusedError("the lane-c1 review tests reach no network service")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", local_only)


def _rig(tmp_path, monkeypatch):
    rig = rig_module.make(tmp_path, monkeypatch)
    rig.add(backends=())
    return rig, "the team reviews the change before it ships"      # words every note of the corpus is made of


def test_a_local_search_asks_no_model(tmp_path, monkeypatch):
    rig, query = _rig(tmp_path, monkeypatch)
    fake = configured(monkeypatch, {"conflict": {"value": False, "reason": ""}})
    items = rig.items(query)
    assert len(items) >= 2, "the corpus no longer gives two passages for this query: the test shows nothing"
    assert kinds(fake) == [], f"a local knowledge search asked the configured model {len(fake.calls)} time(s)"


def test_a_plan_with_no_model_calls_allowed_makes_none_and_counts_what_it_made(tmp_path, monkeypatch):
    from g6._context_engine import _planner
    from g6._context_engine._planner import Limits

    rig, query = _rig(tmp_path, monkeypatch)
    fake = configured(monkeypatch, {"conflict": {"value": False, "reason": ""}})
    limits = Limits(model_calls=0)
    _, event, _ = _planner.run(rig.local("plan"), query, [query], limits=limits, clock=lambda: rig_module.NOW)
    assert event.costs["model_calls"] == len(fake.calls), (
        f"the decision record says {event.costs['model_calls']} model call(s); {len(fake.calls)} were made")
    assert len(fake.calls) <= limits.model_calls


def test_passages_of_a_folder_shared_with_no_one_do_not_leave_for_a_cloud_model(tmp_path, monkeypatch):
    """The folder was added with the default settings and shared with no provider; the search is a local one. The
    person's configured cloud model holds a ``model_inputs`` grant and nothing else."""
    from g6.core import consent_callers, llm
    from g6.core.cloud_consent import disclosures

    rig, query = _rig(tmp_path, monkeypatch)
    sent: list[str] = []

    def post(url, body, headers, timeout):
        sent.append(json.dumps(body))
        return {"choices": [{"message": {"content": '{"value": false, "reason": ""}'}}]}

    monkeypatch.setattr(llm, "_post_json", post)
    caller = llm.OpenAICompatibleCaller("stand-in", base_url="https://example.invalid/v1", api_key="stand-in")
    monkeypatch.setattr(llm, "provider_from_env", lambda *args, **kwargs: llm.EmptyRetry(caller))
    provider = consent_callers.destination(caller).provider
    grant("model_inputs", provider)

    items = rig.items(query)
    assert len(items) >= 2
    texts = [item["view"]["text"] if isinstance(item.get("view"), dict) else "" for item in items]
    carried = [text for text in texts if text and any(json.dumps(text)[1:-1] in body or text in body for body in sent)]
    assert not sent, (f"{len(sent)} request(s) left for {provider} during a local search; "
                      f"{len(carried)} of the {len(items)} returned passages are in them; the disclosure record names "
                      f"{sorted({s['source'] for row in disclosures() for s in row['sources']})}")
