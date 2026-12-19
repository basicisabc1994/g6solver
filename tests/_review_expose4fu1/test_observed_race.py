"""(c): a state file observed by a refused door stays evidence, even when another
MCP call that started earlier commits afterwards (its candidate was forked
before the observation). Ruling 3: observed even if unreadable or later deleted.
"""
from concurrent.futures import ThreadPoolExecutor
import threading

import pytest

from support_x4 import CORRUPT, allow_files, call, envelope, setup  # noqa: F401


@pytest.mark.parametrize("record", ["unreadable", "libraryless"])
def test_refused_observation_survives_a_concurrent_commit(monkeypatch, setup, tmp_path, record):
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    target = tmp_path / "t.json"
    target.write_text('{"version": 1,' if record == "unreadable"
                      else '{"version":1,"generation":2,"domains":{}}', encoding="utf-8")
    ready, resume = threading.Event(), threading.Event()
    evaluate = server._library.evaluate

    def pause(*args, **kwargs):
        # Pause AFTER the private candidate is built, before its commit.
        result = evaluate(*args, **kwargs)
        if kwargs.get("notes") == "revalidation":
            ready.set()
            assert resume.wait(15)
        return result

    monkeypatch.setattr(server._library, "evaluate", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(call, monkeypatch, server, "revalidate",
                              {"entry_id": original["entry_id"], "budget": 10})
        try:
            assert ready.wait(15)
            first = call(monkeypatch, server, "load_state", {"path": "t.json"})
            envelope(first, "load_state")
            assert first.get("loaded") is None, first
        finally:
            resume.set()
        concurrent = pending.result(timeout=30)
    assert "escaped" not in concurrent, concurrent
    # Probe: did the concurrent revalidation commit, or was it refused?
    assert concurrent.get("completion_state") != "blocked-escalated", {
        "error": concurrent.get("error"), "message": (concurrent.get("warning_card") or {}).get("message")}
    target.unlink()
    reply = call(monkeypatch, server, "load_state", {"path": "t.json"})
    envelope(reply, "load_state", codes=(CORRUPT,))
    assert "Saved library missing" in reply.get("error", ""), reply


@pytest.mark.parametrize("record", ["unreadable", "libraryless"])
def test_control_refused_observation_without_concurrent_commit(monkeypatch, setup, tmp_path, record):
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    target = tmp_path / "t.json"
    target.write_text('{"version": 1,' if record == "unreadable"
                      else '{"version":1,"generation":2,"domains":{}}', encoding="utf-8")
    first = call(monkeypatch, server, "load_state", {"path": "t.json"})
    envelope(first, "load_state")
    reply = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 10})
    assert "escaped" not in reply, reply
    target.unlink()
    reply = call(monkeypatch, server, "load_state", {"path": "t.json"})
    envelope(reply, "load_state", codes=(CORRUPT,))
    assert "Saved library missing" in reply.get("error", ""), reply
