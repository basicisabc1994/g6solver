"""(c) A spelling's floor cannot be lowered or bypassed within a process.

Case-only and 8.3 spellings share the canonical floor; a retargeted junction
spelling keeps its floor while the target's own spelling keeps its own; a
followed reload raises every held spelling's floor to the disk record.
"""
import ctypes
import json
import os

import pytest

from support_x7 import (CORRUPT, NOT_TIGHTENED, allow_files, blocked, call, export, floors, gen,  # noqa: F401
                        key, other_writer, own_write, setup, summary)

pytestmark = pytest.mark.timeout(120)


def short_name(path):
    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, len(buffer))
    return buffer.value if 0 < length < len(buffer) else None


def roll_back(monkeypatch, server, tmp_path, rel):
    export(monkeypatch, server, rel)
    older = (tmp_path / rel).read_bytes()
    export(monkeypatch, server, rel)
    (tmp_path / rel).write_bytes(older)
    return older


@pytest.mark.parametrize("door", ["load_state", "save_state"])
@pytest.mark.parametrize("spelling", ["BK/BACKUP.JSON", "Bk/Backup.Json", "./bk/../bk/backup.json"])
def test_case_and_dot_spellings_share_the_floor(monkeypatch, setup, tmp_path, door, spelling):
    server, _, _ = setup
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    older = roll_back(monkeypatch, server, tmp_path, "bk/backup.json")
    reply = call(monkeypatch, server, door, {"path": spelling})
    blocked(reply, NOT_TIGHTENED)
    assert "receipt" in reply["error"] and "restart" in reply["error"].lower(), summary(reply)
    assert (tmp_path / "bk" / "backup.json").read_bytes() == older


@pytest.mark.skipif(os.name != "nt", reason="8.3 names are a Windows feature")
@pytest.mark.parametrize("door", ["load_state", "save_state"])
def test_short_name_spelling_shares_the_floor(monkeypatch, setup, tmp_path, door):
    server, _, _ = setup
    folder = tmp_path / "longbackupfolder"
    folder.mkdir()
    short = short_name(folder)
    if not short or os.path.basename(short).lower() == folder.name:
        pytest.skip("8.3 short names are disabled on this volume (reported, not silent)")
    allow_files(monkeypatch, server, tmp_path)
    older = roll_back(monkeypatch, server, tmp_path, "longbackupfolder/backup.json")
    rel = os.path.basename(short) + "/backup.json"
    blocked(call(monkeypatch, server, door, {"path": rel}), NOT_TIGHTENED)
    assert (folder / "backup.json").read_bytes() == older
    (folder / "backup.json").unlink()
    blocked(call(monkeypatch, server, door, {"path": rel}), CORRUPT)


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions are required")
def test_retargeted_spelling_keeps_floor_and_target_keeps_its_own(monkeypatch, setup, tmp_path):
    import _winapi

    server, _, _ = setup
    a, b, alias = (tmp_path / name for name in ("a", "b", "junction"))
    a.mkdir()
    b.mkdir()
    allow_files(monkeypatch, server, tmp_path)
    try:
        _winapi.CreateJunction(str(a), str(alias))
        for _ in range(3):
            export(monkeypatch, server, "junction/backup.json")
        export(monkeypatch, server, "b/backup.json")
        jkey = key(server, alias / "backup.json")
        high = floors(server).get(jkey)
        assert gen(a / "backup.json") == 3 and gen(b / "backup.json") == 1
        alias.rmdir()
        _winapi.CreateJunction(str(b), str(alias))
        before = (b / "backup.json").read_bytes()
        # Through the retargeted spelling the lower record is a rollback.
        for door in ("load_state", "save_state"):
            blocked(call(monkeypatch, server, door, {"path": "junction/backup.json"}), NOT_TIGHTENED)
        assert (b / "backup.json").read_bytes() == before
        # Invariant 4: b's own spelling is never refused because of the junction's floor.
        loaded = call(monkeypatch, server, "load_state", {"path": "b/backup.json"})
        assert loaded.get("loaded") == "b/backup.json", summary(loaded)
        export(monkeypatch, server, "b/backup.json")
        assert floors(server).get(jkey, high) == high
        alias.rmdir()
        _winapi.CreateJunction(str(a), str(alias))
        loaded = call(monkeypatch, server, "load_state", {"path": "junction/backup.json"})
        assert loaded.get("loaded") == "junction/backup.json", summary(loaded)
    finally:
        if alias.is_junction():
            alias.rmdir()


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions are required")
@pytest.mark.parametrize("door", ["describe_domain", "leaderboard", "record_evaluation"])
def test_followed_reload_raises_every_held_spelling(monkeypatch, setup, tmp_path, door):
    import _winapi

    server, _, _ = setup
    act, alias = tmp_path / "act", tmp_path / "junction"
    act.mkdir()
    allow_files(monkeypatch, server, tmp_path)
    active = act / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    try:
        _winapi.CreateJunction(str(act), str(alias))
        server._library.save(str(active), server._domains)
        assert call(monkeypatch, server, "load_state", {"path": "junction/state.json"}).get("loaded")
        own_write(monkeypatch, server, 0.31)
        akey, jkey = key(server, active), key(server, alias / "state.json")
        assert floors(server).get(akey) == floors(server).get(jkey), (floors(server).get(akey), floors(server).get(jkey))
        other_writer(monkeypatch, server, active, 0.33)
        record = json.loads(active.read_bytes())
        from g6.abstraction import Library
        expected = (record["generation"], Library._state_digest(record))
        args = {"describe_domain": {"name": "toy"}, "leaderboard": {},
                "record_evaluation": {"domain": "toy", "config_json": '{"x":0.7}', "objective": -0.2}}[door]
        for _ in range(2):
            call(monkeypatch, server, door, args)
        record = json.loads(active.read_bytes())
        expected = max(expected, (record["generation"], Library._state_digest(record)))
        assert floors(server).get(akey) == expected and floors(server).get(jkey) == expected, {
            "active": floors(server).get(akey), "junction": floors(server).get(jkey), "disk": expected[0]}
    finally:
        if alias.is_junction():
            alias.rmdir()
