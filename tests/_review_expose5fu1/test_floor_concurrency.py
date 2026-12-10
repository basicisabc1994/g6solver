"""(c) Concurrent exports, loads and reads never lower a floor, and the floor ends at the disk record."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import socket
import threading

import pytest

from support_x7 import allow_files, export, floors, key, setup  # noqa: F401

pytestmark = pytest.mark.timeout(120)


def loopback_only(real):
    """Event loops need Windows' internal loopback socketpair; anything else stays forbidden."""
    def connect(sock, address, *args):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError("Review forbids network")
        return real(sock, address, *args)
    return connect


def call(monkeypatch, server, name, arguments):
    loop = asyncio.new_event_loop()
    try:
        blocks = loop.run_until_complete(server.mcp.call_tool(name, arguments))
    except BaseException as exc:
        return {"escaped": type(exc).__name__, "message": str(exc)}
    finally:
        loop.close()
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    return json.loads(next(block.text for block in blocks if hasattr(block, "text")))


def test_concurrent_doors_keep_floors_monotonic(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    from support_x7 import REAL_CONNECT

    monkeypatch.setattr(socket.socket, "connect", loopback_only(REAL_CONNECT))
    server, _, _ = setup
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "state.json"))
    server._library.save(str(tmp_path / "state.json"), server._domains)
    export(monkeypatch, server, "bk/backup.json")
    spellings = [key(server, tmp_path / "bk" / "backup.json"), key(server, tmp_path / "state.json")]
    stop = threading.Event()
    lowered = []

    def watch():
        last = {}
        while not stop.is_set():
            now = floors(server)
            for spelling in spellings:
                if spelling in now and spelling in last and now[spelling][0] < last[spelling][0]:
                    lowered.append((spelling[-20:], last[spelling], now[spelling]))
                if spelling in now:
                    last[spelling] = now[spelling]

    def door(n):
        name, args = [("save_state", {"path": "bk/backup.json"}), ("load_state", {"path": "bk/backup.json"}),
                      ("leaderboard", {}), ("save_state", {"path": "state.json"}),
                      ("record_evaluation", {"domain": "toy", "config_json": json.dumps({"x": (n % 37) / 37}),
                                             "objective": -0.01})][n % 5]
        return call(monkeypatch, server, name, args)

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            replies = list(pool.map(door, range(25)))
    finally:
        stop.set()
        watcher.join(10)
    assert not lowered, lowered
    assert all("escaped" not in r for r in replies)
    for spelling in spellings:
        state = json.loads(open(spelling, encoding="utf-8").read())
        assert floors(server)[spelling] == (state["generation"], Library._state_digest(state)), spelling[-20:]
