"""FU2 review 1: named-revision production, real MCP dispatch, offline faults."""
from copy import deepcopy
import json
import linecache
import os
import subprocess
import sys

import pytest

from fu3_support import setup, call, blocked, persistence, other_instance


def test_configured_saved_state_can_restart_mcp_server(monkeypatch, setup, tmp_path):
    """Exercise main's actual autoload before entering the MCP transport."""
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    saved = path.read_bytes()
    worker = '''
import asyncio, json, sys
from g6.abstraction import server
def run_transport():
    async def dispatch():
        return await server.mcp.call_tool('leaderboard', {'include_superseded': True})
    blocks = asyncio.run(dispatch())
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    reply = json.loads(next(block.text for block in blocks if hasattr(block, 'text')))
    assert sys.argv[1] in {r['entry_id'] for r in reply['leaderboard']}, reply
    print('MCP transport reached with saved library')
server.mcp.run = run_transport
server.main()
'''
    run = subprocess.run([sys.executable, "-c", worker, original["entry_id"]],
                         capture_output=True, text=True, timeout=25)
    assert path.read_bytes() == saved
    assert run.returncode == 0, run.stdout + run.stderr
    assert "MCP transport reached with saved library" in run.stdout


@pytest.mark.parametrize("point", ["durable-token", "candidate-selection", "facade-swap"])
def test_runtime_error_after_durable_cas_keeps_live_in_sync(monkeypatch, setup, tmp_path, point):
    """An ordinary Exception at a finite post-CAS boundary must finish publication."""
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    lines = {
        "durable-token": (Library.save.__code__, "self._saved_generations[path] = generation"),
        "candidate-selection": (server._commit_locked.__code__, "if candidate._saved_generations.get(key) != known:"),
        "facade-swap": (server._commit_locked.__code__, "library._publication = staged._publication"),
    }
    code, source = lines[point]
    if source not in open(code.co_filename, encoding="utf-8").read():
        pytest.skip("revision predates this candidate-selection boundary")
    fired = []

    def trace(frame, event, arg):
        if (frame.f_code is code and event == "line" and not fired
                and linecache.getline(frame.f_code.co_filename, frame.f_lineno).strip() == source
                and json.loads(path.read_text())["generation"] == 2):
            fired.append(frame.f_lineno)
            raise RuntimeError("finite ordinary exception after durable CAS")
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    finally:
        sys.settrace(previous)
    assert fired, reply
    blocked(reply, "tighten_abstraction")
    durable = json.loads(path.read_text())
    assert len(durable["library"]["entries"]) == 2
    assert server._library.to_state(server._domains)["library"] == durable["library"], {
        "fault_line": fired, "live_ids": list(server._library.entries),
        "durable_ids": [e["entry_id"] for e in durable["library"]["entries"]]}


def test_save_existing_export_does_not_heal_backwards(monkeypatch, setup, tmp_path):
    """A named export must not replace the current library with its older contents."""
    server, original, _ = setup
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    path = tmp_path / "export.json"
    first = call(monkeypatch, server, "save_state", {"path": str(path)})
    assert first.get("saved") == str(path), first
    next_entry = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
    child = next_entry["new_entry"]["entry_id"]
    # A second export path introduces another durable token without host mutation.
    second = tmp_path / "other.json"
    assert call(monkeypatch, server, "save_state", {"path": str(second)}).get("saved") == str(second)
    assert child in server._library.entries
    saved = call(monkeypatch, server, "save_state", {"path": str(path)})
    assert saved.get("saved") == str(path), saved
    assert child in server._library.entries, saved
    assert any(e["entry_id"] == child for e in json.loads(path.read_text())["library"]["entries"])


def test_healing_retains_other_saved_path_lineage(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    if not hasattr(Library, "refresh_from_disk"):
        pytest.skip("baseline has no automatic healing; saved-path-token loss is in the new healing mechanism")
    active = persistence(monkeypatch, server, tmp_path)
    backup = tmp_path / "backup.json"
    assert call(monkeypatch, server, "save_state", {"path": str(backup)}).get("saved") == str(backup)
    other = other_instance(server)
    other._library, other._domains = Library.load(str(active))
    winner = call(monkeypatch, other, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
    child = winner["new_entry"]["entry_id"]
    reply = call(monkeypatch, server, "leaderboard", {"include_superseded": True})
    assert child in {r["entry_id"] for r in reply["leaderboard"]}, reply
    # Retry the actual MCP save rather than asserting only an internal token.
    attempts = []
    for _ in range(3):
        reply = call(monkeypatch, server, "save_state", {"path": str(backup)})
        attempts.append({"error": reply.get("error"), "live_has_child": child in server._library.entries,
                         "known_paths": list(server._library._saved_generations)})
        if reply.get("saved") == str(backup):
            break
    assert reply.get("saved") == str(backup), {"attempts": attempts, "reply": reply}
    assert child in server._library.entries
    assert any(e["entry_id"] == child for e in json.loads(backup.read_text())["library"]["entries"])


@pytest.mark.parametrize("operation", ["leaderboard", "describe_domain"])
def test_process_successor_after_final_disk_read_is_not_served_as_current(monkeypatch, setup, tmp_path, operation):
    """Another process commits while the read reply has no durable lock."""
    server, original, _ = setup
    # The baseline has no post-serialization disk check: pause at its ordinary
    # serializer, after its complete reply dictionary has already been built.
    code = server._read_reply.__code__ if hasattr(server, "_read_reply") else server._j.__code__
    source = ("if library is _library and library._publication is view._publication:"
              if hasattr(server, "_read_reply") else 'return json.dumps(obj, indent=2, default=str)')
    path = persistence(monkeypatch, server, tmp_path)
    fired = []
    worker = '''
import json, sys
from g6.abstraction import server
from g6.abstraction.library import Library
server._library, server._domains = Library.load(sys.argv[1])
fn = getattr(server.record_evaluation, 'fn', server.record_evaluation)
reply = json.loads(fn(domain='toy', config_json='{"x": 0.3}', objective=0.))
if reply.get('completion_state') == 'blocked-escalated':
    print(json.dumps({'blocked': reply}))
else:
    assert reply.get('n_records') == 41, reply
    fn = getattr(server.revalidate, 'fn', server.revalidate)
    reply = json.loads(fn(entry_id=sys.argv[2], budget=20))
    assert reply['completion_state'] == 'qualified-draft', reply
    print(json.dumps({'child': reply['new_entry']['entry_id']}))
'''

    def trace(frame, event, arg):
        if (frame.f_code is code and event == "line" and not fired
                and linecache.getline(frame.f_code.co_filename, frame.f_lineno).strip()
                == source):
            fired.append(True)
            run = subprocess.run([sys.executable, "-c", worker, str(path), original["entry_id"]],
                                 capture_output=True, text=True, timeout=25)
            assert run.returncode == 0, run.stdout + run.stderr
            fired.append(json.loads(run.stdout.strip()))
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        arguments = {"include_superseded": False} if operation == "leaderboard" else {"name": "toy"}
        reply = call(monkeypatch, server, operation, arguments)
    finally:
        sys.settrace(previous)
    assert len(fired) == 2, reply
    if "blocked" in fired[1]:
        blocked(fired[1]["blocked"], "record_evaluation")
        assert json.loads(path.read_text())["generation"] == 1
        return  # A reader holding the durable lock may refuse the contender.
    assert json.loads(path.read_text())["generation"] == 3
    if reply.get("completion_state") == "blocked-escalated":
        blocked(reply, operation)
    elif operation == "leaderboard":
        assert fired[1]["child"] in {e["entry_id"] for e in reply["leaderboard"]}, reply
        assert original["entry_id"] not in {e["entry_id"] for e in reply["leaderboard"]}, reply
    else:
        assert reply["n_records"] == 41, reply
