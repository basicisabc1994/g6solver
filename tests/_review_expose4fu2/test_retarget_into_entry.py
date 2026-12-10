"""(a)/(d): a junction retargeted INTO another held entry's folder.

The design's own risk test: "A junction retargeted after an own save: the old
name is LIBRARY_CORRUPT, the new target unaffected." Here the new target is
itself a held file (other/state.json, exported by this server). After the
retarget, the junction spelling's receipt (from real/state.json's lineage)
is joined at use to other/state.json. Ruling 3 is per path: evidence about the
junction spelling must not block or corrupt other/state.json by its own name.
"""
import importlib.util
import json
import os

import pytest

from support_x5 import CORRUPT, NOT_TIGHTENED, allow_files, call, setup  # noqa: F401


def own_write(monkeypatch, server, x, count):
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": json.dumps({"x": x}), "objective": -0.0001})
    assert reply.get("n_records") == count, reply


def writer(monkeypatch, server, path, x, count):
    """Another server process following the same state file."""
    from g6.abstraction import Library
    spec = importlib.util.spec_from_file_location("g6.abstraction.review_x5_writer", server.__file__)
    other = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(other)
    other._library, other._domains = Library.load(str(path))
    own_write(monkeypatch, other, x, count)


def make_junction(target, alias):
    import _winapi
    _winapi.CreateJunction(str(target), str(alias))


@pytest.fixture
def two_entries(monkeypatch, setup, tmp_path):
    if os.name != "nt":
        pytest.skip("Windows junctions are required")
    server, original, _ = setup
    real, other, alias = tmp_path / "real", tmp_path / "other", tmp_path / "junction"
    real.mkdir()
    other.mkdir()
    make_junction(real, alias)
    try:
        allow_files(monkeypatch, server, tmp_path)
        active = real / "state.json"
        monkeypatch.setenv(server.STATE_ENV, str(active))
        assert call(monkeypatch, server, "save_state", {"path": "real/state.json"}).get("saved")
        assert call(monkeypatch, server, "load_state", {"path": "junction/state.json"}).get("loaded")
        own_write(monkeypatch, server, 0.31, 41)
        exported = call(monkeypatch, server, "save_state", {"path": "other/state.json"})
        assert exported.get("saved") == "other/state.json", exported
        lib = server._library
        keys = {name: lib._state_key(str(p)) for name, p in
                (("real", active), ("junction", alias / "state.json"), ("other", other / "state.json"))}
        receipts = {name: lib._saved_generations.get(k) for name, k in keys.items()}
        # The junction spelling holds real's lineage (2 after repair 2; 1 before
        # it, where own saves did not refresh held spellings: EX4R1-1).
        assert receipts["real"] == 2 and receipts["other"] == 1 and receipts["junction"] in (1, 2), receipts
        yield server, tmp_path, alias, other, keys
    finally:
        if alias.is_junction():
            alias.rmdir()


def retarget(alias, other):
    alias.rmdir()
    make_junction(other, alias)


@pytest.mark.parametrize("retargeted", [True, False])
def test_load_other_entry_by_its_own_name_after_junction_retarget(monkeypatch, two_entries, retargeted):
    server, folder, alias, other, keys = two_entries
    if retargeted:
        retarget(alias, other)
    else:
        alias.rmdir()  # control: the junction spelling is simply gone
    reply = call(monkeypatch, server, "load_state", {"path": "other/state.json"})
    assert reply.get("loaded") == "other/state.json", {
        "error": reply.get("error"), "code": (reply.get("warning_card") or {}).get("code"),
        "junction_receipt": server._library._saved_generations.get(keys["junction"]),
        "other_on_disk": json.loads((other / "state.json").read_bytes())["generation"]}


@pytest.mark.parametrize("retargeted", [True, False])
def test_active_other_entry_follows_a_legitimate_writer_after_junction_retarget(
        monkeypatch, two_entries, retargeted):
    server, folder, alias, other, keys = two_entries
    path = other / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(path))
    first = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    assert first.get("n_records") == 41, first
    if retargeted:
        retarget(alias, other)
    else:
        alias.rmdir()
    writer(monkeypatch, server, path, 0.32, 42)  # generation 1 -> 2, a normal successor
    assert json.loads(path.read_bytes())["generation"] == 2
    reply = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    assert reply.get("completion_state") != "blocked-escalated" and reply.get("n_records") == 42, {
        "error": reply.get("error"), "code": (reply.get("warning_card") or {}).get("code"),
        "junction_receipt": server._library._saved_generations.get(keys["junction"]),
        "disk_error": server._library._disk_error}
