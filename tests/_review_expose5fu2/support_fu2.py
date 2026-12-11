"""Review expose5fu2 helpers: real MCP dispatch, offline, state kept in the test folder."""
import asyncio
import importlib.util
import json
import os
import socket

import pytest

REAL_CONNECT = socket.socket.connect
NOT_TIGHTENED = "G6_E_ABSTRACTION_NOT_TIGHTENED"
CORRUPT = "G6_E_LIBRARY_CORRUPT"
REPLIES = []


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
        REPLIES.append(json.dumps(blocks))
        return blocks
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    text = next(block.text for block in blocks if hasattr(block, "text"))
    REPLIES.append(text)
    return json.loads(text)


def code(reply):
    return (reply.get("warning_card") or {}).get("code")


def summary(reply):
    return {"code": code(reply), "state": reply.get("completion_state"), "error": reply.get("error"),
            "superseded": reply.get("superseded"), "n_records": reply.get("n_records"),
            "saved": reply.get("saved"), "loaded": reply.get("loaded"), "escaped": reply.get("escaped")}


def blocked(reply, expected):
    """A full blocked envelope with exactly the expected stable code."""
    assert isinstance(reply, dict) and "escaped" not in reply, summary(reply)
    assert reply.get("completion_state") == "blocked-escalated", summary(reply)
    assert code(reply) == expected, summary(reply)
    assert reply.get("request_id") and reply.get("run_id"), summary(reply)


def toy():
    from g6.abstraction import ConcreteDomain
    return ConcreteDomain.from_rows(
        [{"x": k / 39, "score": -(k / 39 - .3) ** 2} for k in [(7 * i) % 40 for i in range(40)]],
        objective="score", param_spec={"x": {"kind": "float", "low": 0., "high": 1.}}, name="toy")


@pytest.fixture
def setup(monkeypatch):
    from g6.abstraction import Library, server
    REPLIES.clear()
    dom = toy()
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": dom})
    monkeypatch.delenv(server.STATE_ENV, raising=False)
    original = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps({"kind": "quotient", "radius": .1, "lipschitz": 2}),
        "domain": "toy", "budget": 20})
    assert original["status"] in {"checked", "provisional"}, original
    return server, original, dom


def allow_files(monkeypatch, server, folder):
    monkeypatch.setenv(server.DIR_ENV, str(folder))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")


def own_write(monkeypatch, server, x=0.31):
    before = len(server._library.domains["toy"].records) if "toy" in server._library.domains else None
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": json.dumps({"x": x}), "objective": -0.0001})
    assert reply.get("n_records") and (before is None or reply["n_records"] == before + 1), summary(reply)
    return reply


def export(monkeypatch, server, rel):
    reply = call(monkeypatch, server, "save_state", {"path": rel})
    assert reply.get("saved") == rel, summary(reply)
    return reply


def other_writer(monkeypatch, server, path, x=0.33):
    """Another server process following the same state file (its own module and facade)."""
    from g6.abstraction import Library
    spec = importlib.util.spec_from_file_location("g6.abstraction.review_fu2_writer", server.__file__)
    other = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(other)
    other._library, other._domains = Library.load(str(path))
    reply = call(monkeypatch, other, "record_evaluation", {
        "domain": "toy", "config_json": json.dumps({"x": x}), "objective": -0.0001})
    assert reply.get("n_records"), summary(reply)


def restart(monkeypatch, server, domains=None):
    """A fresh server process: new facade, then the real startup path."""
    from g6.abstraction import Library
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", server._LiveDomains() if domains is None else domains)
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    server.main()


def floors(server):
    return dict(getattr(server._library, "_receipt_floors", {}) or {})


def key(server, path):
    return server._library._state_key(str(path))


def gen(path):
    return json.loads(open(path, encoding="utf-8").read())["generation"]


def replace_folder(folder):
    """Rename the folder away and put a new, empty folder of the same name in its place."""
    n = 0
    while os.path.exists(f"{folder}_old{n}"):
        n += 1
    os.rename(folder, f"{folder}_old{n}")
    os.mkdir(folder)
