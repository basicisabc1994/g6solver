"""(c) The deferred load publication races an in-process commit or another process.

The hook runs while the load reply is serialised: after the commit's checks
and before the final locked check and the deferred publication. The load
must then be refused and never overwrite the newer live or disk record.
"""
import json

import pytest

from support_fu2 import allow_files, call, export, own_write, setup, summary  # noqa: F401

pytestmark = pytest.mark.timeout(120)


@pytest.mark.parametrize("racer", ["in_process_commit", "other_process_save", "none"])
def test_deferred_load_never_overwrites_a_racer(monkeypatch, setup, tmp_path, racer):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    export(monkeypatch, server, "backup.json")
    own_write(monkeypatch, server, 0.31)  # unsaved live work: 41 records, backup holds 40
    live = server._library
    path = tmp_path / "backup.json"
    serialize = server._j
    fired = []

    def hook(payload):
        if isinstance(payload, dict) and "loaded" in payload and not fired:
            fired.append(racer)
            if racer == "in_process_commit":
                server.record_evaluation(domain="toy", config_json=json.dumps({"x": 0.35}), objective=-0.0001)
            elif racer == "other_process_save":
                from g6.abstraction import Library
                other, domains = Library.load(str(path))
                other.save(str(path), domains)
        return serialize(payload)

    monkeypatch.setattr(server, "_j", hook)
    reply = call(monkeypatch, server, "load_state", {"path": "backup.json"})
    assert fired, "the hook must run inside the deferred window"
    records = len(live.domains["toy"].records)
    if racer == "none":
        assert reply.get("loaded") == "backup.json", summary(reply)
        assert records == 40
        return
    assert not reply.get("loaded"), summary(reply)
    if racer == "in_process_commit":
        assert records == 42
    else:
        assert records == 41
        assert json.loads(path.read_bytes())["generation"] > 1
