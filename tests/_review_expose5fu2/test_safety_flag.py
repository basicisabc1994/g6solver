"""(b) The active-file safety flag (_retained_disk_error) set by a refused load.

Ruling EX5R1-3: flagging live's own suspect state file is a safety flag
(_disk_error set, promotable()==[] and find_counterexamples blocked), not a
replacement. These rows check that no door publishes, exports or promotes
while it is set, that it never replaces content, and that it does not stay
set after a successful recovery (from a backup, or by restoring the bytes).
"""
import json

import pytest

from support_fu2 import (allow_files, blocked, call, export, own_write, setup, summary,  # noqa: F401
                         NOT_TIGHTENED, CORRUPT)

pytestmark = pytest.mark.timeout(120)


def flagged(monkeypatch, server, tmp_path):
    (tmp_path / "act").mkdir()
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "act" / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    server._library.save(str(active), server._domains)
    own_write(monkeypatch, server, 0.31)
    export(monkeypatch, server, "bk/backup.json")
    good = active.read_bytes()
    data = json.loads(good)
    del data["generation"]
    for entry in data["library"]["entries"]:
        entry.pop("evidence_key", None)
    active.write_text(json.dumps(data), encoding="utf-8")
    live = server._library
    before = live.to_state(live.domains)
    reply = call(monkeypatch, server, "load_state", {"path": "act/state.json"})
    assert "loaded" not in reply, summary(reply)
    assert live._disk_error is not None, "precondition: the refused load sets the safety flag"
    assert live.to_state(live.domains) == before
    return active, good, before


@pytest.mark.parametrize("door", ["save_state", "record_evaluation", "evaluate_abstraction", "leaderboard"])
def test_no_door_publishes_while_flagged(monkeypatch, setup, tmp_path, door):
    server, _, _ = setup
    active, _, before = flagged(monkeypatch, server, tmp_path)
    live = server._library
    backup = (tmp_path / "bk" / "backup.json").read_bytes()
    legacy = active.read_bytes()
    args = {"save_state": {"path": "bk/backup.json"},
            "record_evaluation": {"domain": "toy", "config_json": json.dumps({"x": 0.37}), "objective": -0.0001},
            "evaluate_abstraction": {"spec_json": json.dumps({"kind": "quotient", "radius": .2, "lipschitz": 2}),
                                     "domain": "toy", "budget": 20},
            "leaderboard": {}}[door]
    reply = call(monkeypatch, server, door, args)
    assert reply.get("completion_state") == "blocked-escalated", summary(reply)
    assert not reply.get("promotable_kinds"), reply
    assert live.to_state(live.domains) == before
    assert (tmp_path / "bk" / "backup.json").read_bytes() == backup
    assert active.read_bytes() == legacy
    assert live._disk_error is not None and live.promotable() == []


@pytest.mark.parametrize("recovery", ["load_backup", "restore_bytes_then_read", "restore_bytes_then_load"])
def test_flag_clears_after_successful_recovery(monkeypatch, setup, tmp_path, recovery):
    server, original, _ = setup
    active, good, _ = flagged(monkeypatch, server, tmp_path)
    live = server._library
    if recovery == "load_backup":
        reply = call(monkeypatch, server, "load_state", {"path": "bk/backup.json"})
        assert reply.get("loaded") == "bk/backup.json", summary(reply)
    else:
        active.write_bytes(good)
        if recovery.endswith("read"):
            call(monkeypatch, server, "describe_domain", {"name": "toy"})
        else:
            reply = call(monkeypatch, server, "load_state", {"path": "act/state.json"})
            assert reply.get("loaded") == "act/state.json", summary(reply)
    assert live._disk_error is None
    assert live.snapshot()._disk_error is None and live.fork()._disk_error is None
    reply = call(monkeypatch, server, "describe_domain", {"name": "toy"})
    assert "error" not in reply, summary(reply)
    assert live._disk_error is None
