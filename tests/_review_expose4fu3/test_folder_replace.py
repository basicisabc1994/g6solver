"""(a)/(f): repair 3 discards a receipt whenever its parent folder's identity changes.

Ruling 8 discards the receipt of a RETARGETED JUNCTION. The code
(library.py _discard_retargeted_receipts) cannot tell a junction retarget from
an ordinary folder replacement (rename the folder away, put another folder
with the same name in its place: a restore from backup, a sync tool, a
checkout). Rulings 6 and R2-5 say the generation rises strictly, a
same-generation change is corrupt and blocked, and an export receipt is an
anti-rollback high-water mark. Each node has an in-place control that must
stay refused on every revision.
"""
import importlib.util
import json
import os

import pytest

from support_x6 import CORRUPT, NOT_TIGHTENED, allow_files, call, setup  # noqa: F401

pytestmark = pytest.mark.timeout(120)


def own_write(monkeypatch, server, x, count):
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": json.dumps({"x": x}), "objective": -0.0001})
    assert reply.get("n_records") == count, reply


def writer(monkeypatch, server, path, x, count):
    """Another server process following the same state file."""
    from g6.abstraction import Library
    spec = importlib.util.spec_from_file_location("g6.abstraction.review_x6_writer", server.__file__)
    other = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(other)
    other._library, other._domains = Library.load(str(path))
    own_write(monkeypatch, other, x, count)


def put_back(folder, name, data, replace_folder):
    """Put `data` at folder/name, either in place or in a NEW folder of the same name."""
    if replace_folder:
        os.rename(folder, folder.with_name(folder.name + "_old"))
        folder.mkdir()
    (folder / name).write_bytes(data)


def blocked(reply):
    return (reply.get("completion_state") == "blocked-escalated"
            and (reply.get("warning_card") or {}).get("code") in (NOT_TIGHTENED, CORRUPT))


@pytest.mark.parametrize("replace_folder", [True, False])
def test_active_rollback_through_a_replaced_folder_stays_refused(monkeypatch, setup, tmp_path, replace_folder):
    server, _, _ = setup
    act = tmp_path / "act"
    act.mkdir()
    allow_files(monkeypatch, server, tmp_path)
    active = act / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    server._library.save(str(active), server._domains)
    first = active.read_bytes()
    own_write(monkeypatch, server, 0.31, 41)
    assert json.loads(active.read_bytes())["generation"] == 2
    put_back(act, "state.json", first, replace_folder)
    replies = [call(monkeypatch, server, "describe_domain", {"name": "toy"}) for _ in range(2)]
    # Generation 1 after a receipt for generation 2 is a rollback: never served.
    assert all(r.get("n_records") != 40 for r in replies) and blocked(replies[-1]), {
        "replies": [(r.get("n_records"), r.get("completion_state"),
                     (r.get("warning_card") or {}).get("code"), r.get("error")) for r in replies],
        "receipt": server._library._saved_generations.get(server._library._state_key(str(active)))}


@pytest.mark.parametrize("replace_folder", [True, False])
def test_active_same_generation_fork_through_a_replaced_folder_is_corrupt(
        monkeypatch, setup, tmp_path, replace_folder):
    server, _, _ = setup
    act = tmp_path / "act"
    act.mkdir()
    allow_files(monkeypatch, server, tmp_path)
    active = act / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    server._library.save(str(active), server._domains)
    first = active.read_bytes()
    own_write(monkeypatch, server, 0.31, 41)
    ours = active.read_bytes()
    put_back(act, "state.json", first, replace_folder)
    writer(monkeypatch, server, active, 0.33, 41)  # a different generation 2
    theirs = json.loads(active.read_bytes())
    assert theirs["generation"] == 2 and active.read_bytes() != ours
    replies = [call(monkeypatch, server, "describe_domain", {"name": "toy"}) for _ in range(2)]
    # Ruling 6: a same-generation change is corrupt and blocked.
    assert all(blocked(r) for r in replies), {
        "replies": [(r.get("n_records"), r.get("completion_state"),
                     (r.get("warning_card") or {}).get("code"), r.get("error")) for r in replies],
        "disk_error": server._library._disk_error}


@pytest.mark.parametrize("replace_folder", [True, False])
def test_export_receipt_high_water_mark_survives_a_replaced_folder(monkeypatch, setup, tmp_path, replace_folder):
    server, _, _ = setup
    bk = tmp_path / "bk"
    bk.mkdir()
    allow_files(monkeypatch, server, tmp_path)
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "state.json"))
    server._library.save(str(tmp_path / "state.json"), server._domains)
    assert call(monkeypatch, server, "save_state", {"path": "bk/backup.json"}).get("saved")
    older = (bk / "backup.json").read_bytes()
    own_write(monkeypatch, server, 0.31, 41)
    assert call(monkeypatch, server, "save_state", {"path": "bk/backup.json"}).get("saved")
    assert json.loads((bk / "backup.json").read_bytes())["generation"] == 2
    put_back(bk, "backup.json", older, replace_folder)
    reply = call(monkeypatch, server, "load_state", {"path": "bk/backup.json"})
    # R2-5: the export receipt is an anti-rollback high-water mark.
    assert not reply.get("loaded") and blocked(reply), {
        "loaded": reply.get("loaded"), "code": (reply.get("warning_card") or {}).get("code"),
        "error": reply.get("error"), "active_records": json.loads(
            (tmp_path / "state.json").read_bytes())["domains"]["toy"]["records"].__len__()}
