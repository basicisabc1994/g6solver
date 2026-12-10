"""Offline review 3 helpers, adapted from review 2's MCP/snapshot fixtures."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys

import pytest

REAL_CONNECT = socket.socket.connect


def call(monkeypatch, server, name, arguments):
    with monkeypatch.context() as patch:
        # Only event-loop construction needs Windows' internal socketpair.
        patch.setattr(socket.socket, "connect", REAL_CONNECT)
        loop = asyncio.new_event_loop()

    async def dispatch():
        try:
            return await server.mcp.call_tool(name, arguments)
        except BaseException as exc:
            # Test-only capture, so an escaped interrupt does not kill pytest.
            return {"escaped": type(exc).__name__, "message": str(exc)}

    try:
        blocks = loop.run_until_complete(dispatch())
    finally:
        loop.close()
    if isinstance(blocks, dict):
        return blocks
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    return json.loads(next(block.text for block in blocks if hasattr(block, "text")))


def nested(monkeypatch, server, name, arguments):
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(call, monkeypatch, server, name, arguments).result(timeout=15)


def other_instance(server):
    spec = importlib.util.spec_from_file_location("g6.abstraction.fu2_other", server.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# LEAD NOTE 2026-12-10 (expose-inert-fu3 GREEN): only the two corrupt causes carry LIBRARY_CORRUPT.
# LEAD NOTE 2026-12-10 (expose-fu3 r3, one evidence rule): a saved library that went missing is the third corrupt cause.
CORRUPT_CAUSES = ("Saved library content changed without a new generation", "invalid saved library generation",
                  "Saved library missing")


# LEAD NOTE 2026-12-10 (expose-inert-fu3 review 3, EX3R3-3, as R2-4): the expected code comes from the
# cause the test scenario names, never from the reply under test (its text is ignored).
def expected_code(reply=None, *, cause=None):
    if cause in CORRUPT_CAUSES:
        return "G6_E_LIBRARY_CORRUPT"
    return "G6_E_ABSTRACTION_NOT_TIGHTENED"


def blocked(reply, operation="tighten_abstraction", *, cause=None):
    assert "escaped" not in reply, reply
    assert reply["completion_state"] == "blocked-escalated", {
        "state": reply.get("completion_state"), "evidence": reply.get("evidence"),
        "new_entry": (reply.get("new_entry") or {}).get("entry_id")}
    # LEAD NOTE 2026-12-10 (EX3R3-3, as R2-4): NOT_TIGHTENED unless the caller names one of the corrupt causes.
    assert reply["warning_card"]["code"] == expected_code(cause=cause), reply
    if cause is not None:
        assert cause in str(reply.get("error") or ""), reply
    assert reply["request_id"] and reply["run_id"]
    assert reply["evidence"]["entry_id"] is None
    assert reply["evidence"]["module_status"] == ""
    assert reply["verification_report"]["operation"] == operation


@pytest.fixture
def setup(monkeypatch):
    from g6.abstraction import ConcreteDomain, Library, server
    dom = ConcreteDomain.from_rows(
        [{"x": k / 39, "score": -(k / 39 - .3) ** 2} for k in [(7 * i) % 40 for i in range(40)]],
        objective="score", param_spec={"x": {"kind": "float", "low": 0., "high": 1.}}, name="toy")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": dom})
    original = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps({"kind": "quotient", "radius": .1, "lipschitz": 2}),
        "domain": "toy", "budget": 20})
    assert original["status"] in {"checked", "provisional"}, original
    return server, original, dom


def persistence(monkeypatch, server, folder):
    path = folder / "state.json"
    monkeypatch.setenv(server.DIR_ENV, str(folder))
    monkeypatch.setenv(server.STATE_ENV, str(path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    server._library.save(str(path), server._domains)
    return path



