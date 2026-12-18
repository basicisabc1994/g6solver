"""(a)/(c): which observations count as evidence about a path, and the code they give.

Ruling (per path): evidence is "a durable token, a saved generation or digest
for that path, a state file observed at that path (even unreadable, even if
later deleted), or a save/write to THAT path".
"""
import json
import shutil

import pytest

from support_r3 import CORRUPT, NOT_TIGHTENED, allow_files, call, envelope, restart, setup  # noqa: F401


def libraryless(generation=2):
    return json.dumps({"version": 1, "generation": generation, "domains": {}})


@pytest.mark.parametrize("record", ["libraryless", "unreadable"])
@pytest.mark.parametrize("first_door", ["save_state", "load_state"])
def test_state_file_observed_by_a_refused_door_is_evidence_after_deletion(
        monkeypatch, setup, tmp_path, record, first_door):
    """A door reads t.json (and refuses it); t.json is deleted; a load of t.json must be corrupt.

    load_state is the control: its observation is kept. save_state's export reads and
    validates the same record under its CAS lock.
    """
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    target = tmp_path / "t.json"
    target.write_text(libraryless() if record == "libraryless" else '{"version": 1,', encoding="utf-8")
    first = call(monkeypatch, server, first_door, {"path": "t.json"})
    envelope(first, first_door)
    assert first.get("saved") is None and first.get("loaded") is None, first
    target.unlink()
    reply = call(monkeypatch, server, "load_state", {"path": "t.json"})
    envelope(reply, "load_state", codes=(CORRUPT,))
    assert "Saved library missing" in reply.get("error", ""), reply
    assert original["entry_id"] in server._library.entries


def test_directory_at_state_path_is_not_a_library_evidence(monkeypatch, setup, tmp_path):
    """No state file ever existed: a folder sat at the configured path at startup, then went away."""
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    (tmp_path / "state.json").mkdir()
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "state.json"))
    restart(monkeypatch, server)
    shutil.rmtree(tmp_path / "state.json")
    reply = call(monkeypatch, server, "leaderboard", {})
    assert reply.get("warning_card", {}).get("code") != CORRUPT, reply
    assert "Saved library missing" not in json.dumps(reply), reply


def test_switch_from_lost_a_to_fresh_b_keeps_the_corrupt_code(monkeypatch, setup, tmp_path):
    """A (written this session) is lost and refused as corrupt; the server then points at a fresh B.

    Either B is a first run (served normally) or the refusal still names the corrupt
    cause. It must not become an ordinary NOT_TIGHTENED refusal that tells the user to
    repair "the current state file" (B), which has nothing to repair.
    """
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "a.json"))
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001})
    assert reply.get("n_records") == 41, reply
    (tmp_path / "a.json").unlink()
    reply = call(monkeypatch, server, "leaderboard", {})
    envelope(reply, "leaderboard", codes=(CORRUPT,))
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "b.json"))
    replies = [call(monkeypatch, server, name, args) for name, args in (
        ("leaderboard", {}), ("save_state", {"path": "backup.json"}))]
    for reply in replies:
        if reply.get("completion_state") == "blocked-escalated":
            assert reply["warning_card"]["code"] == CORRUPT, reply
            assert "Saved library missing" in reply.get("error", ""), reply
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "a.json"))
    back = call(monkeypatch, server, "leaderboard", {})
    envelope(back, "leaderboard", codes=(CORRUPT,))
    assert "Saved library missing" in back.get("error", ""), back
