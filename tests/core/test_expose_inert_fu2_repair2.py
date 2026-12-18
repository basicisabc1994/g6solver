# SPDX-License-Identifier: Apache-2.0
"""FU2 repair 2: startup, durable fault recovery, path tokens and reply freshness."""
import json
import linecache
import os
import subprocess
import sys

import pytest

from tests.core.test_expose_inert_fu_repair2 import blocked, call, setup as _setup, state


@pytest.fixture
def setup(monkeypatch):
    return _setup.__wrapped__(monkeypatch)


def test_saved_superseded_startup_serves_successor_with_warning(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    winner = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
    child = winner["new_entry"]["entry_id"]
    saved = path.read_bytes()
    worker = '''
import asyncio, json, os, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
async def dispatch():
    params = StdioServerParameters(command=sys.executable,
        args=['-P', '-m', 'g6.abstraction.server'], env=dict(os.environ))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool('leaderboard', {'include_superseded': True})
    reply = json.loads(next(b.text for b in result.content if hasattr(b, 'text')))
    old = next(e for e in reply['leaderboard'] if e['entry_id'] == sys.argv[1])
    assert old['superseded_by'] == sys.argv[2], reply
    assert sys.argv[2] in {e['entry_id'] for e in reply['leaderboard']}, reply
    assert reply.get('completion_state') != 'verified', reply
    print('served durable successor')
asyncio.run(dispatch())
'''
    run = subprocess.run([sys.executable, "-c", worker, original["entry_id"], child],
                         capture_output=True, text=True, timeout=25)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "served durable successor" in run.stdout
    assert "G6_E_ABSTRACTION_NOT_TIGHTENED" in run.stderr
    assert path.read_bytes() == saved


@pytest.mark.parametrize("fault", [RuntimeError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize("point", ["durable-token-check", "durable-token", "durable-token-repeat", "save-cleanup",
                                   "candidate-selection", "candidate-assignment", "operation-path", "facade-swap",
                                   "facade-recovery", "return-operation"])
def test_post_cas_fault_keeps_disk_and_live_equal(monkeypatch, setup, tmp_path, fault, point):
    from g6.abstraction import Library
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    code, source = {
        "durable-token-check": (Library.save.__code__, "if not os.path.exists(tmp):"),
        "durable-token": (Library.save.__code__, "self._saved_generations[path] = generation"),
        "durable-token-repeat": (Library.save.__code__, "self._saved_generations.update(dict.fromkeys(aliases, generation))"),
        "save-cleanup": (Library.save.__code__, "if os.path.exists(tmp):"),
        "candidate-selection": (server._commit_locked.__code__, "if candidate._saved_generations.get(key) != known:"),
        "candidate-assignment": (server._commit_locked.__code__, "staged = candidate"),
        "operation-path": (server._commit_locked.__code__, "operation.path = path"),
        "facade-swap": (server._commit_locked.__code__, "library._publication = staged._publication"),
        "facade-recovery": (server._commit_locked.__code__, "if (path and candidate._saved_generations.get(key) != known"),
        "return-operation": (server._commit_locked.__code__, "return operation"),
    }[point]
    fired = []

    def trace(frame, event, arg):
        if (frame.f_code is code and event == "line" and not fired
                and linecache.getline(frame.f_code.co_filename, frame.f_lineno).strip() == source
                and json.loads(path.read_text())["generation"] == 2):
            fired.append(frame.f_lineno)
            raise fault("finite post-CAS fault")
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    finally:
        sys.settrace(previous)
    assert fired, reply
    if fault is SystemExit:
        assert isinstance(reply, SystemExit)
    else:
        blocked(reply, "tighten_abstraction")
    durable = json.loads(path.read_text())
    assert len(durable["library"]["entries"]) == 2
    assert server._library.to_state(server._domains)["library"] == durable["library"]
    key = os.path.normcase(os.path.realpath(path))
    assert server._library._saved_generations[key] == durable["generation"] == 2


def test_heal_preserves_all_other_path_tokens(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    from g6.abstraction.abstractions import from_spec
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    backups = [tmp_path / f"backup-{i}.json" for i in range(3)]
    for backup in backups:
        assert call(monkeypatch, server, "save_state", {"path": str(backup)}).get("saved") == str(backup)
    tokens = dict(server._library._saved_generations)
    other, domains = Library.load(str(path))
    entry = other.get(original["entry_id"])
    child = other.evaluate(from_spec(entry.spec), domains["toy"], budget=20, force=True,
                           supersedes=entry.entry_id, expected_successor=None)
    other.save(str(path), domains)
    reply = call(monkeypatch, server, "leaderboard", {"include_superseded": True})
    assert child.entry_id in {e["entry_id"] for e in reply["leaderboard"]}
    for backup in backups:
        key = os.path.normcase(os.path.realpath(backup))
        assert server._library._saved_generations.get(key) == tokens[key]
        reply = call(monkeypatch, server, "save_state", {"path": str(backup)})
        assert reply.get("saved") == str(backup), reply
        assert server._library.get(entry.entry_id).superseded_by == child.entry_id


def test_read_retry_exhaustion_withdraws_evidence(monkeypatch, setup):
    server, _, _ = setup
    serialize = server._j
    attempts = []

    def supersede(payload):
        if "leaderboard" in payload:
            attempts.append(True)
            replacement = server._library.fork()
            replacement._generation += 1
            server._library._publication = replacement._publication
        return serialize(payload)

    monkeypatch.setattr(server, "_j", supersede)
    reply = call(monkeypatch, server, "leaderboard", {})
    assert len(attempts) == 2
    blocked(reply, "leaderboard")
    assert reply["superseded"] is True


@pytest.mark.parametrize("operation", ["leaderboard", "describe_domain"])
@pytest.mark.parametrize("boundary", ["post-serialization", "final-check"])
def test_process_successor_at_final_read_is_never_current(monkeypatch, setup, tmp_path, operation, boundary):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    fired = []
    worker = '''
import json, sys
from g6.abstraction import Library, server
server._library, server._domains = Library.load(sys.argv[1])
fn = getattr(server.record_evaluation, 'fn', server.record_evaluation)
reply = json.loads(fn(domain='toy', config_json='{"x": 0.3}', objective=0.))
if reply.get('completion_state') == 'blocked-escalated':
    print(json.dumps(reply))
    sys.exit(0)
fn = getattr(server.revalidate, 'fn', server.revalidate)
reply = json.loads(fn(entry_id=sys.argv[2], budget=20))
print(json.dumps(reply))
'''

    def trace(frame, event, arg):
        if (frame.f_code is server._read_reply.__code__ and event == "line" and not fired
                and linecache.getline(frame.f_code.co_filename, frame.f_lineno).strip()
                == ("with _commit_lock:" if boundary == "post-serialization" else
                    "if library is _library and library._publication is expected:")):
            fired.append(True)
            run = subprocess.run([sys.executable, "-c", worker, str(path), original["entry_id"]],
                                 capture_output=True, text=True, timeout=25)
            assert run.returncode == 0, run.stdout + run.stderr
            fired.append(json.loads(run.stdout))
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        args = {"include_superseded": False} if operation == "leaderboard" else {"name": "toy"}
        reply = call(monkeypatch, server, operation, args)
    finally:
        sys.settrace(previous)
    assert fired != []
    assert len(fired) == 2
    assert reply.get("generation_used") is not None
    if fired[1].get("completion_state") == "blocked-escalated":
        blocked(fired[1], "record_evaluation")
        assert json.loads(path.read_text())["generation"] == 1
    elif reply.get("completion_state") == "blocked-escalated":
        blocked(reply, operation)
        assert reply["superseded"] is True
    elif operation == "leaderboard":
        assert {e["entry_id"] for e in reply["leaderboard"]} == {fired[1]["new_entry"]["entry_id"]}
    else:
        assert reply["n_records"] == 41
