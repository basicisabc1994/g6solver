"""Independent boundary controls: MCP heal races, repeated lineage, lock contention."""
from concurrent.futures import ThreadPoolExecutor
import inspect
import json
import os
import subprocess
import sys
import threading
import time

import pytest

from fu2r2_support import setup, call, blocked, persistence, other_instance, nested


def test_sequential_heals_keep_three_saved_paths(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    active = persistence(monkeypatch, server, tmp_path)
    backups = [tmp_path / f"backup{i}.json" for i in range(3)]
    for path in backups:
        assert call(monkeypatch, server, "save_state", {"path": str(path)}).get("saved") == str(path)
    key = lambda p: os.path.normcase(os.path.realpath(p))
    successor = original["entry_id"]
    for i in range(3):
        tokens = dict(server._library._saved_generations)
        other = other_instance(server)
        other._library, other._domains = Library.load(str(active))
        reply = call(monkeypatch, other, "revalidate", {"entry_id": successor, "budget": 20})
        successor = reply["new_entry"]["entry_id"]
        reply = call(monkeypatch, server, "leaderboard", {})
        assert successor in {e["entry_id"] for e in reply["leaderboard"]}, reply
        for path in backups:
            assert server._library._saved_generations.get(key(path)) == tokens[key(path)]
        path = backups[i]
        assert call(monkeypatch, server, "save_state", {"path": str(path)}).get("saved") == str(path)
        assert successor in {e["entry_id"] for e in json.loads(path.read_text())["library"]["entries"]}


def test_two_healers_racing_keep_backup_tokens(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    active = persistence(monkeypatch, server, tmp_path)
    backup = tmp_path / "backup.json"
    assert call(monkeypatch, server, "save_state", {"path": str(backup)}).get("saved") == str(backup)
    writer = other_instance(server)
    writer._library, writer._domains = Library.load(str(active))
    child = call(monkeypatch, writer, "revalidate", {"entry_id": original["entry_id"], "budget": 20})["new_entry"]["entry_id"]
    start = threading.Barrier(2)

    def read():
        start.wait(timeout=10)
        return call(monkeypatch, server, "leaderboard", {})

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(read), pool.submit(read)]
        replies = [job.result(timeout=15) for job in jobs]
    for reply in replies:
        assert {e["entry_id"] for e in reply["leaderboard"]} == {child}, reply
    assert call(monkeypatch, server, "save_state", {"path": str(backup)}).get("saved") == str(backup)


@pytest.mark.parametrize("operation", ["leaderboard", "describe_domain", "tighten_abstraction"])
def test_process_lock_contention_is_bounded_complete_refusal(monkeypatch, setup, tmp_path, operation):
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    worker = '''
import sys
from g6.abstraction.library import _state_lock
with _state_lock(sys.argv[1]):
    print('locked', flush=True)
    sys.stdin.readline()
'''
    process = subprocess.Popen([sys.executable, "-c", worker, str(path)],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline().strip() == "locked"
        start = time.monotonic()
        arguments = {"leaderboard": {}, "describe_domain": {"name": "toy"},
                     "tighten_abstraction": {"entry_id": original["entry_id"], "budget": 20}}[operation]
        reply = call(monkeypatch, server, operation, arguments)
        elapsed = time.monotonic() - start
        blocked(reply, operation)
        assert elapsed < 5, elapsed
        assert json.loads(path.read_text())["generation"] == 1
    finally:
        stdout, stderr = process.communicate("release\n", timeout=10)
        assert process.returncode == 0, stdout + stderr


def test_retry_exhaustion_during_repeated_durable_heal_withdraws_evidence(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    backup = tmp_path / "backup.json"
    assert call(monkeypatch, server, "save_state", {"path": str(backup)}).get("saved") == str(backup)
    tokens = dict(server._library._saved_generations)
    serialize = server._j
    attempts = []
    successor = original["entry_id"]

    def race(payload):
        nonlocal successor
        if "leaderboard" in payload:
            attempts.append(True)
            writer = other_instance(server)
            writer._library, writer._domains = Library.load(str(path))
            result = nested(monkeypatch, writer, "revalidate", {"entry_id": successor, "budget": 20})
            successor = result["new_entry"]["entry_id"]
        return serialize(payload)

    monkeypatch.setattr(server, "_j", race)
    reply = call(monkeypatch, server, "leaderboard", {})
    assert len(attempts) == 2
    blocked(reply, "leaderboard")
    assert reply["superseded"] is True
    assert "leaderboard" not in reply
    key = os.path.normcase(os.path.realpath(backup))
    assert server._library._saved_generations.get(key) == tokens[key]


@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt, SystemExit])
def test_losing_cas_cannot_publish_its_candidate_after_fault(monkeypatch, setup, tmp_path, fault):
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    ordinary = Library.save
    fired = []

    def competing_save(self, *args, **kwargs):
        writer = other_instance(server)
        writer._library, writer._domains = Library.load(str(path))
        reply = nested(monkeypatch, writer, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
        fired.append(reply["new_entry"]["entry_id"])
        try:
            ordinary(self, *args, **kwargs)
        except Exception:
            raise fault("finite fault unwinding a losing CAS")

    # Avoid recursively instrumenting the contender's save.
    def one_contender(self, *args, **kwargs):
        monkeypatch.setattr(Library, "save", ordinary)
        return competing_save(self, *args, **kwargs)

    monkeypatch.setattr(Library, "save", one_contender)
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    assert len(fired) == 1
    if fault is not SystemExit:
        blocked(reply, "tighten_abstraction")
    durable = json.loads(path.read_text())
    assert durable["generation"] == 2
    durable_child = next(e for e in durable["library"]["entries"] if e["entry_id"] == fired[0])
    assert durable_child["notes"] == "revalidation"
    # Refusing stale work may leave the old view until the next read, but it
    # must never publish the losing tightened entry (which has the same id).
    assert all(e.notes != "tightened" for e in server._library.entries.values())


def test_process_replaces_startup_snapshot_before_transport_read(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    ordinary = Library._from_state.__func__
    fired = []
    worker = '''
import asyncio,json,sys
from g6.abstraction import Library,server
server._library,server._domains = Library.load(sys.argv[1])
async def dispatch():
    blocks = await server.mcp.call_tool('revalidate', {'entry_id':sys.argv[2], 'budget':20})
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    reply = json.loads(next(b.text for b in blocks if hasattr(b,'text')))
    assert reply['completion_state'] == 'qualified-draft', reply
    print(json.dumps(reply))
asyncio.run(dispatch())
'''

    def racing_restore(cls, state, source):
        restored = ordinary(cls, state, source)
        if not fired:
            run = subprocess.run([sys.executable, "-c", worker, str(path), original["entry_id"]],
                                 capture_output=True, text=True, timeout=25)
            assert run.returncode == 0, run.stdout + run.stderr
            fired.append(json.loads(run.stdout)["new_entry"]["entry_id"])
        return restored

    monkeypatch.setattr(server, "_library", Library())
    monkeypatch.setattr(server, "_domains", server._LiveDomains())
    monkeypatch.setattr(Library, "_from_state", classmethod(racing_restore))
    replies = []
    monkeypatch.setattr(server.mcp, "run", lambda: replies.append(call(monkeypatch, server, "leaderboard", {})))
    server.main()
    assert len(fired) == len(replies) == 1
    assert json.loads(path.read_text())["generation"] == 2
    assert replies[0].get("completion_state") != "verified"
    assert {e["entry_id"] for e in replies[0]["leaderboard"]} == {fired[0]}, replies[0]
    assert set(server._library.entries) == server._library.loaded_unverified
