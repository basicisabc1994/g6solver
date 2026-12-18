"""(a) EX5R1-4 at every door: an OS error reply names no local path.

The active file's sibling lock (or an export target's lock) is made a
directory, a deterministic OS refusal on a floor-held spelling. Every
registered door that touches it must answer with a masked error text.
"""
import json
import os

import pytest

from support_fu2 import allow_files, call, export, setup, summary  # noqa: F401

pytestmark = pytest.mark.timeout(120)


def variants(folder):
    text = str(folder)
    forms = {text, text.lower(), text.replace("\\", "/"), text.lower().replace("\\", "/"),
             json.dumps(text)[1:-1], json.dumps(text.lower())[1:-1]}
    home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    forms |= {home, home.lower(), json.dumps(home)[1:-1], json.dumps(home.lower())[1:-1]}
    return {form for form in forms if len(form) > 3}


DOORS = {
    "describe_domain": {"name": "toy"},
    "leaderboard": {},
    "diagnose": {},
    "record_evaluation": {"domain": "toy", "config_json": json.dumps({"x": 0.37}), "objective": -0.0001},
    "evaluate_abstraction": {"spec_json": json.dumps({"kind": "quotient", "radius": .2, "lipschitz": 2}),
                             "domain": "toy", "budget": 20},
    "save_state_active": {"path": "act/state.json"},
    "save_state_export": {"path": "bk/backup.json"},
    "load_state_active": {"path": "act/state.json"},
    "load_state_export": {"path": "bk/backup.json"},
    "find_counterexamples": None,
    "revalidate": None,
}


@pytest.mark.parametrize("door", sorted(DOORS))
def test_os_error_reply_has_no_local_path(monkeypatch, setup, tmp_path, door):
    server, original, _ = setup
    (tmp_path / "act").mkdir()
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "act" / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    server._library.save(str(active), server._domains)
    export(monkeypatch, server, "bk/backup.json")
    lock = (tmp_path / "bk" / "backup.json.lock") if door.endswith("_export") else (tmp_path / "act" / "state.json.lock")
    if lock.exists():
        lock.unlink()
    lock.mkdir()
    try:
        name = door.rsplit("_", 1)[0] if door.startswith(("save_state", "load_state")) else door
        args = DOORS[door]
        if args is None:
            args = {"entry_id": original["entry_id"], "budget": 20}
            if door == "revalidate":
                args = {"entry_id": original["entry_id"]}
        reply = call(monkeypatch, server, name, args)
        assert "escaped" not in reply, reply
        if door != "load_state_export":  # reading a backup takes no lock on it; that load succeeds
            assert reply.get("completion_state") == "blocked-escalated", (door, summary(reply))
        text = json.dumps(reply)
        for form in variants(tmp_path):
            assert form not in text, (door, summary(reply))
    finally:
        lock.rmdir()
