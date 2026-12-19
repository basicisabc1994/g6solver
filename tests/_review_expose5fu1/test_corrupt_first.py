"""(a) Corruption is classified first at every door, whatever floors the process holds.

Ruling 10: a corrupt library (missing file with evidence, invalid generation,
different content at a confirmed generation, or a record with no library)
stays G6_E_LIBRARY_CORRUPT at every site, and floor rules apply only to an
intact library. Every damaged record here is ALSO below its spelling's floor
where the cause allows it, so a floor refusal that came first would show as
G6_E_ABSTRACTION_NOT_TIGHTENED. The process holds floors for the damaged
spelling and for other spellings with the same basenames.
"""
import json
import os

import pytest

from support_x7 import (CORRUPT, allow_files, blocked, call, export, gen, key, floors, own_write,  # noqa: F401
                        replace_folder, restart, setup, summary)

pytestmark = pytest.mark.timeout(120)

CAUSES = ["missing", "missing_new_folder", "badgen", "badgen_new_folder", "boolgen",
          "nolib", "nolib_new_folder", "fork", "fork_new_folder"]


def world(monkeypatch, server, tmp_path):
    for name in ("act", "bk", "hi"):
        (tmp_path / name).mkdir()
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "act" / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    server._library.save(str(active), server._domains)
    own_write(monkeypatch, server, 0.31)
    for _ in range(4):
        export(monkeypatch, server, "hi/state.json")
        export(monkeypatch, server, "hi/backup.json")
    export(monkeypatch, server, "bk/backup.json")
    own_write(monkeypatch, server, 0.32)
    export(monkeypatch, server, "bk/backup.json")
    return active, tmp_path / "bk" / "backup.json"


def damage(server, path, cause):
    spelling = key(server, path)
    # 3c44af7d has no floor map: its receipt is the confirmed record there.
    floor = floors(server).get(spelling) or (server._library._saved_generations[spelling], None)
    state = json.loads(path.read_bytes())
    assert state["generation"] == floor[0] and floor[0] >= 2, (state["generation"], floor)
    if cause.endswith("new_folder"):
        replace_folder(str(path.parent))
    elif cause == "missing":
        path.unlink()
    if cause.startswith("missing"):
        return
    if cause.startswith("badgen"):
        state["generation"] = -1
    elif cause == "boolgen":
        state["generation"] = True
    elif cause.startswith("nolib"):
        state.pop("library")
        state["generation"] = 1
    elif cause.startswith("fork"):
        state["library"]["mu"] = 0.6
    path.write_text(json.dumps(state), encoding="utf-8")


ACTIVE_DOORS = {
    "describe_domain": lambda o: {"name": "toy"},
    "leaderboard": lambda o: {},
    "diagnose": lambda o: {},
    "find_counterexamples": lambda o: {"entry_id": o["entry_id"], "budget": 10},
    "record_evaluation": lambda o: {"domain": "toy", "config_json": '{"x":0.71}', "objective": -0.2},
    "save_state:active": lambda o: {"path": "act/state.json"},
    "save_state:export": lambda o: {"path": "bk/fresh.json"},
    "load_state:active": lambda o: {"path": "act/state.json"},
    "revalidate": lambda o: {"entry_id": o["entry_id"], "budget": 10},
}


@pytest.mark.parametrize("cause", CAUSES)
@pytest.mark.parametrize("door", sorted(ACTIVE_DOORS))
def test_damaged_active_is_corrupt_at_every_door(monkeypatch, setup, tmp_path, door, cause):
    server, original, _ = setup
    active, _ = world(monkeypatch, server, tmp_path)
    damage(server, active, cause)
    before = active.read_bytes() if active.exists() else None
    name = door.split(":")[0]
    replies = [call(monkeypatch, server, name, ACTIVE_DOORS[door](original)) for _ in range(2)]
    for reply in replies:
        blocked(reply, CORRUPT)
    assert (active.read_bytes() if active.exists() else None) == before
    assert not (tmp_path / "bk" / "fresh.json").exists()


@pytest.mark.parametrize("cause", CAUSES)
@pytest.mark.parametrize("door", ["load_state", "save_state"])
def test_damaged_export_target_is_corrupt(monkeypatch, setup, tmp_path, door, cause):
    server, _, _ = setup
    _, backup = world(monkeypatch, server, tmp_path)
    damage(server, backup, cause)
    before = backup.read_bytes() if backup.exists() else None
    replies = [call(monkeypatch, server, door, {"path": "bk/backup.json"}) for _ in range(2)]
    for reply in replies:
        blocked(reply, CORRUPT)
    assert (backup.read_bytes() if backup.exists() else None) == before


@pytest.mark.parametrize("cause", ["badgen", "boolgen", "nolib"])
def test_damaged_active_at_startup_is_corrupt(monkeypatch, setup, tmp_path, cause):
    server, _, _ = setup
    active, _ = world(monkeypatch, server, tmp_path)
    damage(server, active, cause)
    restart(monkeypatch, server)
    for door, args in (("describe_domain", {"name": "toy"}), ("leaderboard", {}),
                       ("save_state", {"path": "act/state.json"})):
        blocked(call(monkeypatch, server, door, args), CORRUPT)


@pytest.mark.parametrize("cause", CAUSES)
def test_restore_from_intact_backup_recovers_damaged_active(monkeypatch, setup, tmp_path, cause):
    """Recovery stays accessible: the explicit backup load writes a strictly newer active record."""
    server, _, _ = setup
    active, _ = world(monkeypatch, server, tmp_path)
    floor = (floors(server).get(key(server, active))
             or (server._library._saved_generations[key(server, active)],))[0]
    damage(server, active, cause)
    reply = call(monkeypatch, server, "load_state", {"path": "bk/backup.json"})
    assert reply.get("loaded") == "bk/backup.json", summary(reply)
    assert gen(active) > floor
    assert call(monkeypatch, server, "describe_domain", {"name": "toy"}).get("n_records") == 42
