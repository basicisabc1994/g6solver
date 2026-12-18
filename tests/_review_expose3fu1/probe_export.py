"""Diagnostic probe (not a finding): trace the export-over-backup sequence."""
import json

import pytest

from support3 import call, persistence, records, restart, setup  # noqa: F401


@pytest.mark.timeout(120)
def test_probe(monkeypatch, setup, tmp_path):
    server, _, _ = setup
    active = persistence(monkeypatch, server, tmp_path)
    call(monkeypatch, server, "save_state", {"path": "backup.json"})
    call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x": 0.31}', "objective": -0.0001})
    restart(monkeypatch, server)
    lib = server._library
    trace = []

    def snap(label, reply=None):
        trace.append((label, len(lib.domains["toy"].records), dict(lib._saved_generations).values().__repr__(),
                      None if reply is None else (reply.get("completion_state"), reply.get("error"),
                                                  reply.get("n_records"), reply.get("saved"))))

    snap("after restart")
    r = call(monkeypatch, server, "describe_domain", {"name": "toy"}); snap("describe", r)
    r = call(monkeypatch, server, "save_state", {"path": "backup.json"}); snap("save1", r)
    r = call(monkeypatch, server, "save_state", {"path": "backup.json"}); snap("save2", r)
    r = call(monkeypatch, server, "describe_domain", {"name": "toy"}); snap("describe2", r)
    r = call(monkeypatch, server, "describe_domain", {"name": "toy"}); snap("describe3", r)
    print(json.dumps(trace, indent=1, default=str))
    print("active", records(active), "backup", records(tmp_path / "backup.json"))
    assert False, "probe"
