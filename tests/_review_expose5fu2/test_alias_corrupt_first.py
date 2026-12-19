"""(a) EX5R1-1 at the load door through a JOINED spelling (a junction to the held folder).

Ruling EX5R1-1: corruption is classified first; load field checks give
LIBRARY_CORRUPT before any other reply. Repair 2 added a precheck in
load_state that runs _check_saved_state for the requested spelling only.
A junction spelling of a held, live-evidence entry joins that entry
(design: "a request that names a spelling always joins it"), so the held
spelling's floor applies. The commit path honours that join
(_refreshed_receipts checks every alias), which is why the control row with
intact fields is LIBRARY_CORRUPT. With one broken field the precheck passes
(the junction spelling has no floor of its own) and Library.load's field
validation answers first, as G6_E_ABSTRACTION_NOT_TIGHTENED.
"""
import json
import os


import pytest

from support_fu2 import CORRUPT, allow_files, blocked, call, export, own_write, setup  # noqa: F401

pytestmark = [pytest.mark.timeout(120),
              pytest.mark.skipif(os.name != "nt", reason="Windows junctions are required")]


def edit(path, how):
    state = json.loads(path.read_bytes())
    if how == "intact_fields":
        state["library"]["entries"][0]["created"] = state["library"]["entries"][0]["created"] + 1.0
    elif how == "bad_entry_status":
        state["library"]["entries"][0]["status"] = "bogus"
    elif how == "bad_counter":
        state["library"]["counter"] = -1
    elif how == "version_2":
        state["version"] = 2
    path.write_text(json.dumps(state), encoding="utf-8")


def world(monkeypatch, server, tmp_path, which):
    import _winapi
    (tmp_path / "act").mkdir()
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "act" / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    server._library.save(str(active), server._domains)
    own_write(monkeypatch, server, 0.31)
    export(monkeypatch, server, "bk/backup.json")
    export(monkeypatch, server, "bk/backup.json")
    folder, name = ("act", "state.json") if which == "active" else ("bk", "backup.json")
    _winapi.CreateJunction(str(tmp_path / folder), str(tmp_path / "alias"))
    return tmp_path / folder / name, "alias/" + name, f"{folder}/{name}"


@pytest.mark.parametrize("how", ["intact_fields", "bad_entry_status", "bad_counter", "version_2"])
@pytest.mark.parametrize("which", ["active", "export"])
@pytest.mark.parametrize("spelling", ["held", "junction"])
def test_junction_spelling_load_is_corrupt_first(monkeypatch, setup, tmp_path, spelling, which, how):
    server, _, _ = setup
    record, alias, own = world(monkeypatch, server, tmp_path, which)
    try:
        edit(record, how)
        # "held" is review 1's pin (control). "junction" is the joined spelling
        # of the same directory entry: the same bytes must classify the same way.
        path = own if spelling == "held" else alias
        blocked(call(monkeypatch, server, "load_state", {"path": path}), CORRUPT)
    finally:
        os.rmdir(tmp_path / "alias")


@pytest.mark.parametrize("door", ["load_state", "save_state"])
@pytest.mark.parametrize("which", ["active", "export"])
@pytest.mark.parametrize("spelling", ["held", "junction"])
def test_junction_spelling_of_missing_record_is_corrupt(monkeypatch, setup, tmp_path, spelling, which, door):
    """Ruling 3/10: a missing file with evidence is "Saved library missing" at every door.

    The held spelling (control) is CORRUPT. The junction spelling names the same
    directory entry, whose lineage is held with live evidence.
    """
    server, _, _ = setup
    record, alias, own = world(monkeypatch, server, tmp_path, which)
    try:
        record.unlink()
        path = own if spelling == "held" else alias
        reply = call(monkeypatch, server, door, {"path": path})
        blocked(reply, CORRUPT)
        assert not record.exists(), "a refused door writes nothing"
    finally:
        os.rmdir(tmp_path / "alias")
