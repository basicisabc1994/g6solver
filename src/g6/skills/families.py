# SPDX-License-Identifier: Apache-2.0
"""Shared family metadata for selection replies and the MCP catalogue."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from functools import lru_cache
from pathlib import Path

from g6.core.decoder_limits import json_value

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

def family_table() -> str:
    return "\n".join(f"{name}: {family.purpose}" for name, family in FAMILIES.items())


def _only(matches: list[str], member: str) -> str:
    if len(matches) != 1:
        raise ValueError(f"{member} needs exactly one family; found {matches}")
    return matches[0]


@lru_cache(maxsize=1)
def _shipped() -> dict[str, str]:
    # Read the same checked-in catalogue as the MCP surface, without importing that surface.
    path = Path(__file__).resolve().parents[1] / "mcp" / "built_in.json"
    return dict(json_value(path.read_text(encoding="utf-8"))["components"])


def family_for(entry: dict[str, Any]) -> str:
    """The family of a corpus entry (``tool:``, ``route:``, ``op:``) or of an ``mcp:<server>/<tool>`` identity."""
    from g6.skills import routing

    kind, identity = entry["kind"], entry["id"]
    if kind == "library" and identity == "library:compose":
        route = "compose"
    elif kind == "route":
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
            module = _shipped().get(identity[len("op:"):].split(".", 1)[0], "").split(".")
            if len(module) > 2:
                if module[1] not in PACKAGE_FAMILIES:
                    raise ValueError(f"{identity} has an unknown component family")
                return _only([name for name, f in FAMILIES.items() if module[1] in f.component_families], identity)
    return _only([name for name, f in FAMILIES.items() if route in f.routes], identity)


def with_families(reply: dict[str, Any]) -> dict[str, Any]:
    """``g6_select``'s reply with one ``families`` line added to each candidate; nothing else changes."""
    if reply.get("ok") is True:
        for row in reply.get("candidates", []):
            if "id" in row:
                family = family_for(row)
                row["families"] = [f"{family}: {FAMILIES[family].purpose}"]
    return reply


