"""Review expose3fu3 helpers: real MCP dispatch, offline, state kept in the test folder."""
import asyncio
import json
import socket

import pytest

REAL_CONNECT = socket.socket.connect
NOT_TIGHTENED = "G6_E_ABSTRACTION_NOT_TIGHTENED"
CORRUPT = "G6_E_LIBRARY_CORRUPT"


def call(monkeypatch, server, name, arguments):
    with monkeypatch.context() as patch:
        # Only event-loop construction needs Windows' internal socketpair.
        patch.setattr(socket.socket, "connect", REAL_CONNECT)
        loop = asyncio.new_event_loop()

    async def dispatch():
        try:
            return await server.mcp.call_tool(name, arguments)
        except BaseException as exc:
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


def envelope(reply, operation, codes=(NOT_TIGHTENED, CORRUPT)):
    """The full blocked envelope with a stable code."""
    assert isinstance(reply, dict) and "escaped" not in reply, reply
    assert reply.get("completion_state") == "blocked-escalated", reply
    assert isinstance(reply.get("warning_card"), dict), reply
    assert reply["warning_card"].get("code") in codes, reply
    assert reply.get("request_id") and reply.get("run_id"), reply
    assert isinstance(reply.get("evidence"), dict), reply
    assert reply["verification_report"]["operation"] == operation, reply


def records(path):
    return len(json.loads(path.read_text(encoding="utf-8"))["domains"]["toy"]["records"])


@pytest.fixture
def setup(monkeypatch):
    from g6.abstraction import ConcreteDomain, Library, server
    dom = toy()
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": dom})
    monkeypatch.delenv(server.STATE_ENV, raising=False)
    original = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps({"kind": "quotient", "radius": .1, "lipschitz": 2}),
        "domain": "toy", "budget": 20})
    assert original["status"] in {"checked", "provisional"}, original
    return server, original, dom


def toy():
    from g6.abstraction import ConcreteDomain
    return ConcreteDomain.from_rows(
        [{"x": k / 39, "score": -(k / 39 - .3) ** 2} for k in [(7 * i) % 40 for i in range(40)]],
        objective="score", param_spec={"x": {"kind": "float", "low": 0., "high": 1.}}, name="toy")


def allow_files(monkeypatch, server, folder):
    monkeypatch.setenv(server.DIR_ENV, str(folder))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")


def persistence(monkeypatch, server, folder):
    """Autosave on: the configured state file is the authority (generation 1)."""
    path = folder / "state.json"
    allow_files(monkeypatch, server, folder)
    monkeypatch.setenv(server.STATE_ENV, str(path))
    server._library.save(str(path), server._domains)
    return path


def restart(monkeypatch, server, domains=None):
    """A fresh server process: new facade, then the real startup path."""
    from g6.abstraction import Library
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", server._LiveDomains() if domains is None else domains)
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    server.main()
