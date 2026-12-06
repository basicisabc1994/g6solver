# SPDX-License-Identifier: Apache-2.0
"""Tool families: what keeps G6's ~70 MCP tools from flooding a client's context (0.3.0 deferral 9, ported from the
route work's families onto 0.5.0).

A connected client lists each ``g6`` tool with a short description that ends ``Details: g6_describe("<tool>")``
(``ShortDescriptions``, a listing middleware), and reads the families in the server's instructions
(``family_table``). ``g6_describe`` of a family name lists its members, one line each with a call template; of a tool
name it returns that tool's full description. Only the wire listing is shortened: each registered tool keeps its full
description and its input schema, so the routing check, the corpus and every reader of the built server see what they
saw before. Membership comes from the routing manifest's declared route of each tool and op, and, for a component's
op, from the package family it is registered under; never from words in a description.
"""
from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Family:
    purpose: str
    routes: tuple[str, ...]
    component_families: tuple[str, ...] = ()


#: Each route of the routing manifest, and each package family of ``g6.core.registry.FAMILIES``, is in one family.
FAMILIES: dict[str, Family] = {
    "discover": Family("Find the next call.", ("discover", "select")),
    "engineering": Family("Plan and build changes.", ("mission", "question"), ("code", "workspace")),
    "review": Family("Check patches before completion.", ("review",)),
    "consent": Family("Manage sharing consent.", ("consent",)),
    "retrieval": Family("Retrieve cited passages.", ("context",), ("knowledge", "memory", "sources")),
    "compose": Family("Connect typed operations.", ("compose",)),
    "logic": Family("Reason over rules and abstractions.", ("rules", "abstraction"), ("cogarch", "provers", "domains")),
    "fit": Family("Evaluate and improve applications.", ("fit", "improve"), ("ml",)),
    "learn": Family("Learn from failures and curate methods.", ("learn",)),
    "workflow": Family("Review records and feedback.", ("workflow",)),
    "media": Family("Process audio, images and video.", (), ("media",)),
    "automation": Family("Connect agents, integrations and devices.", (),
                         ("agents", "jobs", "deploy", "integrations", "embodied")),
}

#: Concise purposes for tools whose opening sentence also describes fields or a workflow.
_PURPOSES = {
    "g6_describe": "Describe a family, a tool's full guidance, or a component's operations and dependencies.",
    "g6_review_patch": "Assess a Python patch against stated requirements in confined runs.",
    "g6_review_until_clean": "Run one step of the patch review and repair loop.",
    "g6_knowledge_sources": "List indexed sources, their states and sharing status.",
    "g6_knowledge_revoke": "Revoke an indexed source and its sharing grants immediately.",
    "g6_knowledge_job": "Read an indexing job's state and publication outcome.",
    "metaharness_diagnose": "Diagnose failures on the development split and suggest recovery steps.",
    "g6_premortem": "Propose intent, completion criteria and failure hypotheses before a change.",
    "g6_confirm_behaviour": "Ask the person a concrete behaviour question in their client's dialog.",
    "g6_mission_create": "Freeze a coding mission's completion criteria before changes exist.",
    "g6_improve_start": "Start the enrolled self-improvement loop after the person's consent.",
    "g6_improve_enrol": "Ask the person to enrol a domain and freeze its evaluation contract.",
    "g6_improve_resume": "Ask the person to lift a self-improvement pause.",
    "g6_improve_demote": "Ask the person to restore the previous self-improvement generation.",
    "g6_agentic_run": "Run an operation and a confined model substitute for a declared part.",
    "g6_workflow_export": "Export the local review record for the person to inspect.",
    "g6_record": "Read back the events G6 recorded about its review work in a repository.",
    "g6_workflow_delete": "Ask the person to delete part of the local review record.",
    "g6_suggestion_decide": "Ask the person to adopt, dismiss or reopen a review suggestion.",
}


def family_table() -> str:
    return "\n".join(f"{name}: {family.purpose}" for name, family in FAMILIES.items())


def short_description(name: str, guidance: str) -> str:
    """The listing's description: the tool's purpose, the one rule it must not lose, and where its details are."""
    lead = re.split(r"(?<=[.!?])\s+", " ".join(guidance.split()), maxsplit=1)[0]
    purpose = _PURPOSES.get(name, lead)
    rule = "Do not upgrade reliability or answer consent dialogs."
    if name in {"g6_review_patch", "g6_review_until_clean"}:
        rule = "Never upgrade a patch's reliability."
    elif name == "g6_allowances":
        rule = "Unknown readings never justify increased use."
    description = f'{purpose} {rule} Details: g6_describe("{name}").'
    if not purpose or len(description.split()) > 40:
        raise ValueError(f"{name} needs a concise tool purpose")
    return description


def _only(matches: list[str], member: str) -> str:
    if len(matches) != 1:
        raise ValueError(f"{member} needs exactly one family; found {matches}")
    return matches[0]


def family_for(entry: dict[str, Any]) -> str:
    """The family of a corpus entry (``tool:``, ``route:``, ``op:``) or of an ``mcp:<server>/<tool>`` identity."""
    from g6.skills import routing

    kind, identity = entry["kind"], entry["id"]
    if kind == "route":
        route = identity[len("route:"):]
    else:
        if kind == "tool":
            key = f"mcp:g6/{identity[len('tool:'):]}"
        elif kind == "op":
            key = "op:" + identity[len("op:"):].replace(".", "/", 1)
        else:
            key = identity
        member = routing.load().entries.get(key)
        if member is None or not member.agent_facing:
            raise ValueError(f"{identity} has no declared family route")
        route = member.route
        if kind == "op":
            from g6.core.registry import FAMILIES as PACKAGE_FAMILIES
            from g6.mcp.catalogue import shipped

            module = shipped().get(identity[len("op:"):].split(".", 1)[0], "").split(".")
            if len(module) > 2:
                if module[1] not in PACKAGE_FAMILIES:
                    raise ValueError(f"{identity} has an unknown component family")
                return _only([name for name, f in FAMILIES.items() if module[1] in f.component_families], identity)
    return _only([name for name, f in FAMILIES.items() if route in f.routes], identity)


def _summary(text: str) -> str:
    return " ".join(text.split())[:160]


def inventory(family: str | None = None) -> list[dict[str, Any]]:
    """Every member, one line each with a call template: G6's tools, routes and ops from the built-in corpus, and
    the separate servers' tools from the routing manifest (each is described in full by its own server's listing)."""
    from g6.skills import corpus, routing

    rows = []
    for entry in corpus.entries():
        member = family_for(entry)
        if family is None or member == family:
            rows.append({"id": entry["id"], "kind": entry["kind"], "family": member,
                         "summary": _summary(entry["text"]), "call": deepcopy(entry["call"])})
    for key, entry in routing.load().entries.items():
        if not key.startswith("mcp:") or key.startswith("mcp:g6/") or not entry.agent_facing:
            continue
        member = family_for({"id": key, "kind": "mcp"})
        if family is None or member == family:
            server, tool = key[len("mcp:"):].split("/", 1)
            rows.append({"id": key, "kind": "tool", "family": member,
                         "summary": f"A tool of G6's separate {server} server, where the person registered it; "
                                    "that server's own listing describes it.",
                         "call": {"server": server, "tool": tool, "arguments": {}}})
    return sorted(rows, key=lambda row: row["id"])


def describe(name: str, tools: dict[str, Any]) -> dict[str, Any] | None:
    """``g6_describe`` of a family or of one of this server's tools (``tools``: name -> the registered tool, its full
    description kept); ``None`` for any other name, which goes on to the component catalogue as before."""
    if name in FAMILIES:
        return {"name": name, "available": True, "purpose": FAMILIES[name].purpose, "members": inventory(name)}
    tool = tools.get(name)
    if tool is None:
        return None
    required = (getattr(tool, "parameters", None) or {}).get("required", [])
    return {"name": name, "available": True, "family": family_for({"id": f"tool:{name}", "kind": "tool"}),
            "call": {"tool": name, "arguments": {key: f"<{key}>" for key in required}},
            "guidance": tool.description or ""}


def with_families(reply: dict[str, Any]) -> dict[str, Any]:
    """``g6_select``'s reply with one ``families`` line added to each candidate; nothing else changes."""
    if reply.get("ok") is True:
        for row in reply.get("candidates", []):
            if "id" in row:
                family = family_for(row)
                row["families"] = [f"{family}: {FAMILIES[family].purpose}"]
    return reply


def install(server: Any, registered: dict[str, Any]) -> None:
    """Shorten the descriptions a client lists, and fill ``registered`` (the dict ``g6_describe`` reads) with the
    server's tools as registered. Call it after the last tool is registered; the tools stay whole."""
    from fastmcp.server.middleware import Middleware

    listing = server.get_tools()
    try:    # FastMCP's own tool manager answers without waiting; the recorder reads it the same way, with no loop
        listing.send(None)
    except StopIteration as stop:
        registered.update(stop.value)
    else:
        listing.close()
        raise RuntimeError("listing the registered tools waited on an event loop")
    for name, tool in registered.items():
        short_description(name, tool.description or "")     # a tool without a concise purpose stops the build

    class ShortDescriptions(Middleware):
        async def on_list_tools(self, context, call_next):
            return [tool.model_copy(update={"description": short_description(tool.name, tool.description or "")})
                    for tool in await call_next(context)]

    server.add_middleware(ShortDescriptions())


__all__ = ["FAMILIES", "Family", "describe", "family_for", "family_table", "install", "inventory",
           "short_description", "with_families"]
