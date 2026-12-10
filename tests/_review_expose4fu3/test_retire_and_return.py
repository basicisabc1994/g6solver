"""(a)/(f): a retired junction spelling that points back at the active entry.

Repair 3 retires a junction spelling's receipt once its parent changes, and
the comment at library.py _entry_aliases says "Explicit use can bind it".
Here the junction is retargeted away (the receipt is retired, as the lane
asserts) and then pointed back at the active folder. An export to that
spelling is an export to the active entry, whose folder CAN be confirmed.
The owner direction: no functionality present but not accessible.
"""
import json
import os

import pytest

from support_x6 import allow_files, call, setup  # noqa: F401

pytestmark = pytest.mark.timeout(120)


def own_write(monkeypatch, server, x, count):
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": json.dumps({"x": x}), "objective": -0.0001})
    assert reply.get("n_records") == count, reply


def junction(target, alias):
    import _winapi
    _winapi.CreateJunction(str(target), str(alias))


@pytest.mark.parametrize("away_first", [True, False])
def test_export_to_junction_spelling_pointing_back_at_the_active_entry(monkeypatch, setup, tmp_path, away_first):
    if os.name != "nt":
        pytest.skip("Windows junctions are required")
    server, _, _ = setup
    real, other, alias = tmp_path / "real", tmp_path / "other", tmp_path / "junction"
    real.mkdir()
    other.mkdir()
    try:
        junction(real, alias)
        allow_files(monkeypatch, server, tmp_path)
        active = real / "state.json"
        monkeypatch.setenv(server.STATE_ENV, str(active))
        assert call(monkeypatch, server, "save_state", {"path": "real/state.json"}).get("saved")
        assert call(monkeypatch, server, "load_state", {"path": "junction/state.json"}).get("loaded")
        own_write(monkeypatch, server, 0.31, 41)
        lib = server._library
        alias_key = lib._state_key(str(alias / "state.json"))
        if away_first:
            alias.rmdir()
            junction(other, alias)
            # Any door on the active file inspects held receipts named state.json.
            assert call(monkeypatch, server, "describe_domain", {"name": "toy"}).get("n_records") == 41
            retired = alias_key not in lib._saved_generations
            alias.rmdir()
            junction(real, alias)  # back at the active folder
        else:
            retired = None
        before = json.loads(active.read_bytes())["generation"]
        reply = call(monkeypatch, server, "save_state", {"path": "junction/state.json"})
        assert reply.get("saved") == "junction/state.json", {
            "retired_before_export": retired, "error": reply.get("error"),
            "code": (reply.get("warning_card") or {}).get("code"),
            "active_generation": (before, json.loads(active.read_bytes())["generation"])}
        # Retry (as the refusal suggests) once the folder is plainly confirmable.
        assert json.loads(active.read_bytes())["generation"] == before + 1
    finally:
        if alias.is_junction():
            alias.rmdir()
