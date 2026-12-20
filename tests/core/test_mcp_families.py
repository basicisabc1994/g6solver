# SPDX-License-Identifier: Apache-2.0
"""Tool families over MCP (0.3.0 deferral 9): a connected client lists G6's tools with short descriptions, sees the
families in the server's instructions, and reads a family's members or a tool's full description on demand through
``g6_describe``. Nothing is renamed or removed: the input schemas and the registered tools' full descriptions stay as
they were, and ``g6_select`` only gains a ``families`` line per candidate."""
from __future__ import annotations

import asyncio
import json

import pytest

pytest.importorskip("fastmcp")
from fastmcp import Client  # noqa: E402
from mcp.types import Implementation  # noqa: E402

from g6.core.agent_guidance import text_for_agent  # noqa: E402
from g6.mcp import build_server, registrations  # noqa: E402
from g6.skills import corpus, routing  # noqa: E402


def _data(result):
    return result.structured_content or json.loads(result.content[0].text)


def _session(work):
    async def run():
        async with Client(build_server(), client_info=Implementation(name="codex", version="test")) as client:
            return await work(client)
    return asyncio.run(run())


def _registered() -> dict:
    return dict(registrations._listed(build_server()))


def test_third_party_tools_keep_their_description_without_a_g6_purpose():
    from g6.mcp.families import short_description

    assert short_description("third_party_tool", "") == ""
    description = "Third party guidance. " * 50
    assert short_description("third_party_tool", description) == description
    with pytest.raises(ValueError, match="concise tool purpose"):
        short_description("g6_find", "")


def test_a_connected_client_lists_short_descriptions_that_point_to_describe():
    full = _registered()

    async def work(client):
        return {tool.name: tool for tool in await client.list_tools()}
    listed = _session(work)
    assert set(listed) == set(full)                       # no tool renamed, added or removed
    for name, tool in listed.items():
        assert tool.inputSchema == full[name].parameters, name      # the schema is the registered one
        assert len(tool.description.split()) <= 40, (name, tool.description)
        assert tool.description.endswith(f'Details: g6_describe("{name}").'), name
    shown = sum(len(tool.description.split()) for tool in listed.values())
    whole = sum(len((tool.description or "").split()) for tool in full.values())
    assert shown <= whole * 0.3, (shown, whole)   # 1606 of 6203 words when families landed


def test_describe_gives_each_tools_full_description_over_mcp():
    from g6.mcp.families import FAMILIES

    full = _registered()

    async def work(client):
        return {name: _data(await client.call_tool("g6_describe", {"component": name})) for name in full}
    replies = _session(work)
    for name, reply in replies.items():
        assert reply["available"] is True, (name, reply)
        # the full description, through the reply filter every reply crosses (a setting only the person may use is
        # named in G6's words)
        assert reply["guidance"] == text_for_agent(full[name].description), name
        assert reply["call"]["tool"] == name and reply["family"] in FAMILIES, name
        assert set(reply["call"]["arguments"]) == set(full[name].parameters.get("required", [])), name


def test_each_family_lists_its_members_with_one_line_summaries_and_call_templates():
    from g6.mcp.families import FAMILIES, inventory

    rows = inventory()

    async def work(client):
        return {name: _data(await client.call_tool("g6_describe", {"component": name})) for name in FAMILIES}
    replies = _session(work)
    for name, family in FAMILIES.items():
        reply = replies[name]
        assert reply["available"] is True and reply["purpose"] == family.purpose, name
        assert reply["members"], name
        assert {row["id"] for row in reply["members"]} == {row["id"] for row in rows if row["family"] == name}
        assert all("\n" not in row["summary"] and row["call"] for row in reply["members"]), name


def test_every_registered_tool_route_and_op_has_exactly_one_family():
    from g6.mcp.families import FAMILIES, inventory

    rows = inventory()
    ids = [row["id"] for row in rows]
    assert len(ids) == len(set(ids))
    expected = {f"tool:{name}" for name in registrations.recorded()["g6"]}
    expected |= {key for key, entry in routing.load().entries.items()
                 if key.startswith("mcp:") and not key.startswith("mcp:g6/") and entry.agent_facing}
    expected |= {entry["id"] for entry in corpus.entries() if entry["kind"] in ("route", "op")}
    assert set(ids) == expected
    assert 6 <= len(FAMILIES) <= 12 and all(row["family"] in FAMILIES for row in rows)
    assert {row["family"] for row in rows} == set(FAMILIES)


def test_unknown_names_keep_the_existing_reply():
    from g6.mcp.families import family_for

    with pytest.raises(ValueError, match="family"):
        family_for({"id": "route:unregistered", "kind": "route"})

    async def work(client):
        return _data(await client.call_tool("g6_describe", {"component": "absent_family_or_tool"}))
    assert _session(work)["available"] is False


def test_families_and_tool_names_do_not_shadow_shipped_components():
    from g6.mcp.catalogue import shipped
    from g6.mcp.families import FAMILIES

    assert set(FAMILIES).isdisjoint(shipped())
    assert set(_registered()).isdisjoint(shipped())


def test_a_component_is_still_described_as_before():
    async def work(client):
        return _data(await client.call_tool("g6_describe", {"component": "grounding"}))
    reply = _session(work)
    assert "guidance" not in reply and "purpose" not in reply and reply.get("ops"), reply


def test_component_ops_follow_their_package_family():
    from g6.core.registry import FAMILIES as COMPONENT_FAMILIES
    from g6.mcp.catalogue import shipped
    from g6.mcp.families import FAMILIES, family_for

    assigned = [name for family in FAMILIES.values() for name in family.component_families]
    assert set(assigned) == COMPONENT_FAMILIES and len(assigned) == len(set(assigned))
    for entry in corpus.entries():
        if entry["kind"] != "op":
            continue
        module = shipped()[entry["component"]].split(".")
        if len(module) > 2 and module[1] in COMPONENT_FAMILIES:
            expected = next(name for name, f in FAMILIES.items() if module[1] in f.component_families)
            assert family_for(entry) == expected, entry["id"]


def test_the_instructions_lead_with_the_lead_then_the_families():
    from g6.mcp.families import family_table
    from g6.mcp.instructions import LEAD, SETUP_TEXT, TEXT, agents_block

    assert TEXT.startswith(LEAD) and family_table() in TEXT and 'g6_describe("' in TEXT
    assert len(TEXT.split()) <= 150
    # the frozen setup surface keeps the text it wrote before families
    assert SETUP_TEXT in agents_block() and family_table() not in SETUP_TEXT and SETUP_TEXT.startswith(LEAD)
