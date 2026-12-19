"""Targeted controls complementing unchanged prior review regression evidence."""
from concurrent.futures import ThreadPoolExecutor
import builtins
import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

from test_review import setup, call, nested, blocked, persistence


def wait_ready(process, marker):
    deadline = time.monotonic() + 12
    while not marker.exists() and time.monotonic() < deadline:
        assert process.poll() is None, process.communicate(timeout=2)
        time.sleep(.02)
    assert marker.exists(), "worker failed to signal its barrier"


def not_served_as_current(reply, operation):
    # LEAD NOTE 2026-12-09 (expose-fu2 repair 3, item B): a read of an entry whose
    # disk authority is unreadable, corrupt or rolled back is never served as current.
    assert "escaped" not in reply, reply
    assert reply["completion_state"] == "blocked-escalated", reply
    assert str(reply["warning_card"]["code"]).startswith("G6_E_"), reply
    assert reply["warning_card"].get("message"), reply
    assert reply["request_id"] and reply["run_id"]
    assert reply["verification_report"]["operation"] == operation


def worker(mode, path, folder):
    ready, resume = folder / "ready", folder / "resume"
    process = subprocess.Popen([sys.executable, str(Path(__file__).with_name("disk_worker.py")),
                                mode, str(path), str(ready), str(resume)],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return process, ready, resume


def test_real_process_stale_save_is_refused(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    process, ready, resume = worker("stale-save", path, tmp_path)
    try:
        wait_ready(process, ready)
        winner = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
        assert winner["completion_state"] == "qualified-draft", winner
        saved = path.read_bytes()
    finally:
        resume.write_text("go")
    output, _ = process.communicate(timeout=15)
    assert process.returncode == 0, output
    outcome = json.loads(output)
    assert outcome == {"saved": False, "error": "SupersededEvidenceError"}, outcome
    assert path.read_bytes() == saved


def test_held_lock_refuses_then_crash_releases_lock(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    if not hasattr(server, "_commit_locked"):
        pytest.skip("baseline has no state lock")
    path = persistence(monkeypatch, server, tmp_path)
    saved = path.read_bytes()
    entries = set(server._library.entries)
    process, ready, resume = worker("crash-lock", path, tmp_path)
    try:
        wait_ready(process, ready)
        reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
        blocked(reply)
        assert path.read_bytes() == saved
        assert set(server._library.entries) == entries
    finally:
        resume.write_text("crash")
        output, _ = process.communicate(timeout=15)
    assert process.returncode == 0, output
    # Persistent sibling lock is harmless after an actual os._exit while held.
    assert Path(str(path) + ".lock").exists()
    fresh = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    assert fresh["completion_state"] == "qualified-draft", fresh


@pytest.mark.parametrize("generation", [-1, True, "1", None, [], 0])
def test_malformed_or_backward_disk_generation_never_overwrites(monkeypatch, setup, tmp_path, generation):
    from g6.abstraction import Library
    server, original, _ = setup
    if not hasattr(server, "_commit_locked"):
        pytest.skip("baseline has no durable generations")
    path = persistence(monkeypatch, server, tmp_path)
    state = json.loads(path.read_text())
    state["generation"] = generation
    path.write_text(json.dumps(state))
    if type(generation) is not int or generation < 0:
        with pytest.raises(ValueError, match="invalid saved library generation"):
            Library.load(str(path))
    saved = path.read_bytes()
    entries = set(server._library.entries)
    live_generation = server._library._generation
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    blocked(reply)
    assert path.read_bytes() == saved
    # LEAD NOTE 2026-12-09 (expose-fu2 repair 3, item B): entries never silently
    # vanish. They stay visible (same ids), the live generation is not lowered, and
    # for a malformed or a lower (rollback, the [0] case) disk generation a following
    # read of the entry through the MCP tool path is served blocked-escalated, coded,
    # with a warning_card; a rollback is never adopted and live is never served as current.
    assert set(server._library.entries) == entries
    assert server._library._generation >= live_generation
    read = call(monkeypatch, server, "find_counterexamples", {"entry_id": original["entry_id"], "budget": 20})
    not_served_as_current(read, "find_counterexamples")
    assert path.read_bytes() == saved
    assert set(server._library.entries) == entries
    assert server._library._generation >= live_generation


@pytest.mark.parametrize("point", ["rename", "unwritable-lock"])
def test_io_failure_before_durable_commit_publishes_nothing(monkeypatch, setup, tmp_path, point):
    from g6.abstraction import library
    server, original, _ = setup
    if not hasattr(server, "_commit_locked"):
        pytest.skip("baseline publishes before autosave")
    path = persistence(monkeypatch, server, tmp_path)
    saved = path.read_bytes()
    entries = set(server._library.entries)
    generation = server._library._generation
    if point == "rename":
        def fail(*args, **kwargs):
            raise PermissionError("Windows rename denied (injected before replace)")
        monkeypatch.setattr(library.os, "replace", fail)
    else:
        real_open = builtins.open
        def fail(path, *args, **kwargs):
            if str(path).endswith(".lock"):
                raise PermissionError("lock file not writable (injected)")
            return real_open(path, *args, **kwargs)
        monkeypatch.setattr(builtins, "open", fail)
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    blocked(reply)
    assert path.read_bytes() == saved
    assert set(server._library.entries) == entries
    assert server._library._generation == generation
    assert not list(tmp_path.glob("state.json.tmp.*"))


@pytest.mark.parametrize("point", ["before-evaluation", "after-evaluation", "autosave-notification"])
def test_trace_append_freshness_boundaries(monkeypatch, setup, point):
    server, original, _ = setup
    fired = []
    args = {"domain": "toy", "config_json": json.dumps({"x": .3}), "objective": 0.}
    evaluate = server._library.evaluate

    def append():
        if not fired:
            fired.append(True)
            recorded = nested(monkeypatch, server, "record_evaluation", args)
            assert recorded["n_records"] == 41, recorded

    def boundary(*args, **kwargs):
        if point == "before-evaluation":
            append()
        prepared = evaluate(*args, **kwargs)
        if point == "after-evaluation":
            append()
        return prepared

    if point == "autosave-notification":
        monkeypatch.setattr(server, "_autosave", append)
    else:
        monkeypatch.setattr(server._library, "evaluate", boundary)
    reply = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
    assert fired
    assert len(server._domains["toy"].records) == 41
    if point == "before-evaluation":
        assert reply["completion_state"] == "qualified-draft", reply
        assert reply["new_entry"]["trace_len"] == 41
    else:
        blocked(reply, "revalidate")
        if point == "after-evaluation" and hasattr(server, "_commit_locked"):
            assert server._library.get(original["entry_id"]).superseded_by is None


@pytest.mark.parametrize("point", ["exception-string", "uuid", "adapter", "builder", "adapter-fallback", "serializer"])
@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt])
def test_tightening_failure_envelope_fault_points(monkeypatch, setup, point, fault):
    from g6.abstraction import g6_adapter
    server, original, _ = setup
    fired = []

    class BadString(RuntimeError):
        def __str__(self):
            fired.append(point)
            raise fault("exception string failed")

    def search(*args, **kwargs):
        raise BadString() if point == "exception-string" else RuntimeError("search failed")

    def fail(*args, **kwargs):
        fired.append(point)
        raise fault("failure envelope dependency failed")

    monkeypatch.setattr(server, "tighten_until", search)
    if point == "uuid":
        monkeypatch.setattr(server.uuid, "uuid4", fail)
    elif point == "adapter":
        monkeypatch.setattr(server, "attach_abstraction_envelope", fail)
    elif point == "builder":
        monkeypatch.setattr(g6_adapter, "_build_envelope", fail)
    elif point == "adapter-fallback":
        def failed_builder(*args, **kwargs):
            raise RuntimeError("force the older adapter's fallback path too")
        monkeypatch.setattr(g6_adapter, "_build_envelope", failed_builder)
        monkeypatch.setattr(g6_adapter, "_hard_blocked_envelope", fail)
    elif point == "serializer":
        monkeypatch.setattr(server, "_j", fail)
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    assert fired
    blocked(reply)
    # Failure translation releases both local locks, independently checked.
    def acquire():
        locks = [server._library._lock]
        if hasattr(server, "_commit_lock"):
            locks.insert(0, server._commit_lock)
        for lock in locks:
            assert lock.acquire(timeout=2)
            lock.release()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(acquire).result(timeout=5)
