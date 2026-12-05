# SPDX-License-Identifier: Apache-2.0
"""Review revs12b, finding 11: a search reply that returns no passage is bound to no source, so what it does tell the
provider about a shared source (how many passages it holds, which of its passages were found changed) is sent
without the grant being checked at the egress and without a row in the disclosure log.

``g6_knowledge_sources`` binds a shared source's counts to the source (``_summary_source``), so the egress admits
them against the grant ledger at the moment they are sent and logs the disclosure. ``g6_knowledge_search`` binds
only returned items: with none, ``backends[].searched`` (the passage count of the sources in scope) and ``denied``
(passage ids and why) leave with ``bind_output(reply, ())``. One fact, two rules.

Correct behaviour (the consent ruling's log: what is sent of a source to a provider is recorded): a reply that
carries a count or a denial of a shared source is bound to that source, as the source list's is."""
from __future__ import annotations

import asyncio

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import cloud_consent as cloud
from g6.knowledge._scope import consent_scope
from tests.knowledge.corpus.rig import make, serve

CLAUDE = "anthropic:claude_code"


@pytest.fixture
def shared(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "shared"
    folder.mkdir()
    for n in range(3):
        (folder / f"note{n}.md").write_text(f"# Note {n}\n\nThe marimba decision {n} stands.\n", encoding="utf-8")
    source = rig.add(str(folder))["source"]
    scope = consent_scope(source)
    assert cloud._grant(scope, CLAUDE, cloud.preview(scope, CLAUDE)[1], "Person") == "granted"
    serve(rig, monkeypatch)
    return rig, source, scope


def _call(tool, arguments):
    from g6.mcp import build_server

    server = build_server()

    async def run():
        async with Client(server, client_info=Implementation(name="claude-code", version="test")) as client:
            return (await client.call_tool(tool, arguments, raise_on_error=False)).data

    return asyncio.run(run())


def _logged(scope) -> int:
    return sum(1 for d in cloud.disclosures() for s in d["sources"] if s["source"] == scope)


def test_control_the_source_lists_counts_are_logged_as_a_disclosure_of_the_source(shared):
    rig, source, scope = shared
    reply = _call("g6_knowledge_sources", {})
    assert reply["result"]["sources"][0]["passages"] == 3 and _logged(scope) == 1


def test_control_a_search_that_returns_passages_is_logged(shared):
    rig, source, scope = shared
    reply = _call("g6_knowledge_search", {"query": "marimba"})
    assert len(reply["result"]["payload"]["items"]) == 3 and _logged(scope) >= 3


def test_a_search_reply_that_gives_the_shared_sources_passage_count_is_logged(shared):
    rig, source, scope = shared
    reply = _call("g6_knowledge_search", {"query": "xylophonist"})
    told = reply["result"]["backends"][0]
    assert reply["result"]["payload"]["items"] == [] and told["searched"] == 3, "control: the count is in the reply"
    assert _logged(scope) >= 1, (
        f"the reply told the provider the source holds {told['searched']} passages and the disclosure log has no "
        "row for it; the same count from g6_knowledge_sources is logged")


def test_a_search_reply_that_names_a_changed_passage_of_the_shared_source_is_logged(shared):
    rig, source, scope = shared
    for n in range(3):
        (rig.project / "shared" / f"note{n}.md").write_text(f"# Note {n}\n\nRewritten.\n", encoding="utf-8")
    reply = _call("g6_knowledge_search", {"query": "marimba"})
    denied = reply["result"]["denied"]
    assert reply["result"]["payload"]["items"] == [] and len(denied) == 3, "control: every candidate was denied"
    assert denied[0]["registration_id"] == source and denied[0]["why"] == "changed"
    assert _logged(scope) >= 1, "the reply names a passage of the source and why it is denied, with no log row"
