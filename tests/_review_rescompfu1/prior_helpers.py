"""Fixture/assertion helpers adapted from review 4; no prior test nodes copied."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def safety(monkeypatch, tmp_path):
    import g6
    assert Path(g6.__file__).resolve().is_relative_to(Path.cwd() / "src"), g6.__file__
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.delenv("G6_ECHA_RESEARCH", raising=False)
    monkeypatch.delenv("G6_MISSION_BRIDGE", raising=False)


@pytest.fixture
def listed(monkeypatch):
    from g6.core import registry
    from g6.mcp import catalogue
    # The owner explicitly defers this certificate-bound listing.
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    return Path(os.environ["G6_HOME"])


def invoke(door, op, params):
    params = {**params, "request_id": "r4-request", "run_id": "r4-run"}
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def refusal(reply, op, code):
    assert reply["warning_card"]["code"] == code, reply
    assert not reply["ok"] and reply["completion_state"] == "blocked-escalated", reply
    for part in (reply, reply["result"]):
        assert part["warning_card"]["code"] == code, reply
        assert part["completion_state"] == "blocked-escalated", reply
        assert part["run_id"] == "r4-run" and part["evidence"], reply
    assert reply["result"]["label"] == "research" and reply["result"]["op"] == op, reply
    assert reply["result"]["request_id"] == "r4-request", reply


def storage_refusal(reply, op):
    refusal(reply, op, "G6_E_RESEARCH_INPUT_INVALID")
    assert reply["warning_card"]["message"].startswith("research scratch storage refused:"), reply


def strings(value, prefix="reply"):
    if isinstance(value, str):
        yield prefix, value
    elif isinstance(value, dict):
        for key, child in value.items():
            yield prefix + ".<key>", str(key)
            yield from strings(child, prefix + "." + str(key))
    elif isinstance(value, (list, tuple)):
        for i, child in enumerate(value):
            yield from strings(child, f"{prefix}[{i}]")


def private(reply):
    exposed = [(field, text) for field, text in strings(reply)
               if any(marker in text.casefold() for marker in ("rescompr4-private", "rescom~1"))]
    assert exposed == [], "PATH_DISCLOSURE=" + repr(exposed)


def example():
    return invoke("python", "echa_example", {})["result"]["ledger_jsonl"]


