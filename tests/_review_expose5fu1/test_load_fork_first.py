"""(a) A same-generation edit is corrupt at the load door too, even when it also breaks a field.

Ruling 10: different content at a confirmed generation stays
G6_E_LIBRARY_CORRUPT at every site, save, export, LOAD, startup, recovery and
restore; corruption is classified first. Here a state record keeps its
confirmed (floor) generation but its bytes were edited, and the edit also
breaks one ordinary field. The read and export doors call it corrupt
(library.py _check_saved_state runs before _from_state). The load door
decodes with Library.load -> _from_state first (server.py load_state), so the
same file is refused as an ordinary NOT_TIGHTENED failure instead.
"""
import json

import pytest

from support_x7 import (CORRUPT, allow_files, blocked, call, export, floors, key, own_write,  # noqa: F401
                        setup, summary)

pytestmark = pytest.mark.timeout(120)


def edit(path, how):
    state = json.loads(path.read_bytes())
    if how == "bad_entry_status":
        state["library"]["entries"][0]["status"] = "bogus"
    elif how == "bad_counter":
        state["library"]["counter"] = -1
    elif how == "bad_domain":
        state["domains"]["toy"]["maximise"] = "yes"
    elif how == "version_2":
        state["version"] = 2
    path.write_text(json.dumps(state), encoding="utf-8")
    return state["generation"]


def world(monkeypatch, server, tmp_path):
    (tmp_path / "act").mkdir()
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "act" / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    server._library.save(str(active), server._domains)
    own_write(monkeypatch, server, 0.31)
    export(monkeypatch, server, "bk/backup.json")
    export(monkeypatch, server, "bk/backup.json")
    return active, tmp_path / "bk" / "backup.json"


HOW = ["bad_entry_status", "bad_counter", "bad_domain", "version_2"]


@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("door", ["describe_domain", "save_state", "load_state"])
def test_edited_active_at_confirmed_generation(monkeypatch, setup, tmp_path, door, how):
    server, _, _ = setup
    active, _ = world(monkeypatch, server, tmp_path)
    confirmed = floors(server).get(key(server, active))
    generation = edit(active, how)
    assert confirmed is None or confirmed[0] == generation
    args = {"describe_domain": {"name": "toy"}, "save_state": {"path": "act/state.json"},
            "load_state": {"path": "act/state.json"}}[door]
    blocked(call(monkeypatch, server, door, args), CORRUPT)


@pytest.mark.parametrize("how", HOW)
@pytest.mark.parametrize("door", ["save_state", "load_state"])
def test_edited_export_at_confirmed_generation(monkeypatch, setup, tmp_path, door, how):
    server, _, _ = setup
    _, backup = world(monkeypatch, server, tmp_path)
    before_floor = floors(server).get(key(server, backup))
    generation = edit(backup, how)
    assert before_floor is None or before_floor[0] == generation
    blocked(call(monkeypatch, server, door, {"path": "bk/backup.json"}), CORRUPT)
