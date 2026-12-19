"""(d): a refused door's RECEIPT survives an earlier-started MCP call's commit.

Ruling 3 lists "a saved generation or digest" as evidence about a path, beside
an observed state file. load_state records the first-decoded receipt of its
source when the bytes change at the same generation between decode and commit
(server.py restore branch), then refuses LIBRARY_CORRUPT. Repair 2's EX4R1-5
fix unions only _observed_state_paths into a stale candidate before the swap.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import threading

from support_x5 import CORRUPT, call, envelope, persistence, setup, toy  # noqa: F401


def two_records(path):
    """Generation-1 record, and a different valid record at the same generation."""
    from g6.abstraction import Library
    Library(k_permutations=4).save(str(path), {"toy": toy()})
    first = path.read_bytes()
    state = json.loads(first)
    state["library"]["mu"] = 0.6
    assert state["generation"] == 1
    return first, json.dumps(state).encode("utf-8")


def racing_load(monkeypatch, path, changed):
    """Another writer replaces the source at the same generation after load decodes it."""
    from g6.abstraction import Library
    real = Library.load.__func__
    done = []

    def load(cls, source):
        result = real(cls, source)
        if not done and str(source).lower() == str(path).lower():
            done.append(True)
            path.write_bytes(changed)
        return result

    monkeypatch.setattr(Library, "load", classmethod(load))
    return done


def refused_same_generation_change(monkeypatch, server, path, changed):
    done = racing_load(monkeypatch, path, changed)
    first = call(monkeypatch, server, "load_state", {"path": path.name})
    assert done, "fixture never reached the race"
    envelope(first, "load_state", codes=(CORRUPT,))
    assert first.get("loaded") is None, first


def test_refused_same_generation_receipt_survives_earlier_candidate(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    persistence(monkeypatch, server, tmp_path)  # active state.json; x.json is another path
    target = tmp_path / "x.json"
    _, changed = two_records(target)
    ready, resume = threading.Event(), threading.Event()
    evaluate = server._library.evaluate

    def pause(*args, **kwargs):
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
            refused_same_generation_change(monkeypatch, server, target, changed)
            key = server._library._state_key(str(target))
            held = server._library._saved_digests.get(key)
            assert held, "precondition: the refused door holds the first-decoded receipt"
        finally:
            resume.set()
        committed = pending.result(timeout=30)
    assert committed.get("completion_state") != "blocked-escalated", committed
    # Nobody wrote since: the same same-generation change must still be refused.
    after = {"digest": server._library._saved_digests.get(key),
             "generation": server._library._saved_generations.get(key)}
    reply = call(monkeypatch, server, "load_state", {"path": target.name})
    assert reply.get("loaded") is None, {"reply_loaded": reply.get("loaded"), "receipt_before": held,
                                         "receipt_after_commit": after}
    envelope(reply, "load_state", codes=(CORRUPT,))


def test_control_refused_same_generation_receipt_without_concurrent_commit(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    persistence(monkeypatch, server, tmp_path)  # active state.json; x.json is another path
    target = tmp_path / "x.json"
    _, changed = two_records(target)
    refused_same_generation_change(monkeypatch, server, target, changed)
    reply = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 10})
    assert reply.get("completion_state") != "blocked-escalated", reply
    reply = call(monkeypatch, server, "load_state", {"path": target.name})
    assert reply.get("loaded") is None, reply
    envelope(reply, "load_state", codes=(CORRUPT,))
