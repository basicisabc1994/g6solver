"""Adversarial review 3: each case runs against archived production."""
import json
from copy import deepcopy

import pytest

from fu3_support import call, setup, persistence, blocked, nested


@pytest.mark.parametrize("point", ["builder", "serializer"])
def test_reentrant_successor_during_reply_must_invalidate_outer_evidence(monkeypatch, setup, point):
    """RLocks allow a same-thread instrumentation callback to supersede evidence."""
    server, original, _ = setup
    fired = []
    dependency = server.attach_abstraction_envelope if point == "builder" else server._j

    def instrument(*args, **kwargs):
        if not fired:
            # The outer entry is already published; use the actual handler that
            # self_debug also calls, without constructing a nested event loop.
            outer = next(e for e in server._library.entries.values()
                         if e.parent == original["entry_id"])
            fired.append(outer.entry_id)
            handler = getattr(server.revalidate, "fn", server.revalidate)
            inner = json.loads(handler(entry_id=outer.entry_id, budget=20))
            assert inner["completion_state"] == "qualified-draft", inner
            fired.append(inner["new_entry"]["entry_id"])
        return dependency(*args, **kwargs)

    monkeypatch.setattr(server, "attach_abstraction_envelope" if point == "builder" else "_j", instrument)
    reply = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
    assert len(fired) == 2, reply
    assert server._library.get(fired[0]).superseded_by == fired[1]
    blocked(reply, "revalidate")


def test_cached_evaluation_honours_explicit_replay_budget(monkeypatch, setup):
    server, original, _ = setup
    reply = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps(original["spec"]), "domain": "toy", "budget": 1})
    # A forced real evaluation is a check of the requested evaluator inputs,
    # rather than an assumption that the entry id must change.
    fresh = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 1})
    assert fresh["new_entry"]["replay"]["budget"] == 1, fresh
    assert (reply["replay"]["budget"], reply["status"], reply["robust"]["mean_benefit"]) == (
        1, fresh["new_entry"]["status"], fresh["new_entry"]["robust"]["mean_benefit"])


@pytest.mark.parametrize("operation", ["evaluate_abstraction", "revalidate", "refine_abstraction", "record_evaluation", "save_state", "load_state"])
def test_interrupt_before_publication_returns_complete_failure(monkeypatch, setup, tmp_path, operation):
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    saved = path.read_bytes()
    old = deepcopy(server._library.to_state(server._domains))
    fired = []

    def fail(*args, **kwargs):
        fired.append(True)
        raise KeyboardInterrupt("before publication")

    monkeypatch.setattr(server, "_commit_locked", fail)
    arguments = {"entry_id": original["entry_id"]}
    if operation == "evaluate_abstraction":
        arguments = {"spec_json": json.dumps(original["spec"]), "domain": "toy"}
    elif operation == "record_evaluation":
        arguments = {"domain": "toy", "config_json": '{"x": 0.3}', "objective": 0.}
    elif operation in {"save_state", "load_state"}:
        arguments = {"path": str(path)}
    reply = call(monkeypatch, server, operation, arguments)
    assert fired, reply
    assert path.read_bytes() == saved
    assert server._library.to_state(server._domains) == old
    from concurrent.futures import ThreadPoolExecutor
    def acquire():
        for lock in (server._commit_lock, server._library._lock):
            assert lock.acquire(timeout=2)
            lock.release()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(acquire).result(timeout=5)
    blocked(reply, operation)


def test_mcp_leaderboard_reads_one_publication(monkeypatch, setup):
    """A real MCP reader must not combine old rows with new selection counters."""
    server, original, _ = setup
    arguments = {"domain": "toy", "include_superseded": True}
    before = call(monkeypatch, server, "leaderboard", arguments)
    read = server._library.leaderboard
    fired = []

    def instrument(*args, **kwargs):
        rows = read(*args, **kwargs)
        if not fired:
            fired.append(True)
            winner = nested(monkeypatch, server, "revalidate", {
                "entry_id": original["entry_id"], "budget": 20})
            assert winner["completion_state"] == "qualified-draft", winner
        return rows

    monkeypatch.setattr(server._library, "leaderboard", instrument)
    observed = call(monkeypatch, server, "leaderboard", arguments)
    after = call(monkeypatch, server, "leaderboard", arguments)
    assert fired and before != after
    assert observed in (before, after), {"before": before, "observed": observed, "after": after}


def test_interrupt_selecting_precomputed_fallback_is_contained(monkeypatch, setup):
    """Two finite interrupts: normal serializer, then the precomputed fallback."""
    import linecache
    import sys

    server, _, _ = setup
    if not hasattr(server, "_guarded_reply"):
        pytest.skip("baseline has no guarded builder/precomputed fallback selector")
    fired = []
    code = server._guarded_reply.__code__

    def trace(frame, event, arg):
        if (frame.f_code is code and event == "line"
                and linecache.getline(frame.f_code.co_filename, frame.f_lineno).strip()
                == "return _MINIMAL_BLOCKED_JSON[operation]"):
            fired.append("fallback")
            raise KeyboardInterrupt("second interrupt selecting fallback")
        return trace

    def serializer(value):
        fired.append("serializer")
        # Install only after the first fault is armed, so the trace remains
        # enabled while the normal serializer's interrupt is handled.
        sys.settrace(trace)
        frame = sys._getframe().f_back
        while frame:
            frame.f_trace = trace
            frame = frame.f_back
        raise KeyboardInterrupt("first interrupt serializing error")

    monkeypatch.setattr(server, "_j", serializer)
    previous = sys.gettrace()
    try:
        reply = call(monkeypatch, server, "revalidate", {"entry_id": "missing"})
    finally:
        sys.settrace(previous)
    assert fired == ["serializer", "fallback"], reply
    blocked(reply, "revalidate")


def test_direct_python_append_after_commit_cannot_reaffirm_old_trace(monkeypatch, setup):
    """Scope probe: a Python host append bypasses publication generation checks."""
    server, original, _ = setup
    fired = []

    def notification():
        if not fired:
            fired.append(True)
            server._domains["toy"].append({"x": .05}, 100.)

    monkeypatch.setattr(server, "_autosave", notification)
    reply = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
    assert fired and len(server._domains["toy"].records) == 41
    fresh = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
    assert fresh["new_entry"]["status"] == "rejected", fresh
    blocked(reply, "revalidate")
