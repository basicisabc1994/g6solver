"""(d)/(f): a held A whose folder really cannot be stat'ed never blocks B.

09de734b's lead note keeps the lane's deny-parent rows green by denying the
held FILE's data read; their folder stays stat-able, so _entry_aliases' OSError
branch is not reached. Here os.stat(A's folder) really fails (list denied on its
parent, read-attributes denied on the folder) while B, with the same final name,
follows another writer.
"""
import importlib.util
import json
import os

import pytest

from acl_fixture import control_rights, deny, restore
from support_x5 import allow_files, call, setup  # noqa: F401


def own_write(monkeypatch, server, x, count):
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": json.dumps({"x": x}), "objective": -0.0001})
    assert reply.get("n_records") == count, reply


def writer(monkeypatch, server, path, x, count):
    from g6.abstraction import Library
    spec = importlib.util.spec_from_file_location("g6.abstraction.review_x5_writer2", server.__file__)
    other = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(other)
    other._library, other._domains = Library.load(str(path))
    own_write(monkeypatch, other, x, count)


@pytest.mark.skipif(os.name != "nt", reason="Windows ACLs are required")
@pytest.mark.parametrize("door", ["describe_domain", "load_state"])
def test_unstatable_held_folder_never_blocks_b(monkeypatch, setup, tmp_path, door):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    own_write(monkeypatch, server, 0.31, 41)
    sub = tmp_path / "sub"
    held = sub / "held"
    held.mkdir(parents=True)
    saved = call(monkeypatch, server, "save_state", {"path": "sub/held/state.json"})
    assert saved.get("saved") == "sub/held/state.json", saved
    key = server._library._state_key(str(held / "state.json"))
    receipt = (server._library._saved_generations[key], server._library._saved_digests[key])
    control = control_rights()
    try:
        deny(held, "(RA)", control)
        deny(sub, "(RD)", control)
        with pytest.raises(OSError):
            os.stat(held)
        writer(monkeypatch, server, active, 0.32, 42)
        args = {"name": "toy"} if door == "describe_domain" else {"path": active.name}
        reply = call(monkeypatch, server, door, args)
        assert reply.get("completion_state") != "blocked-escalated", reply
        if door == "describe_domain":
            assert reply.get("n_records") == 42, reply
        else:
            assert reply.get("loaded") == active.name, reply
        assert (server._library._saved_generations[key], server._library._saved_digests[key]) == receipt
    finally:
        restore([sub, held], control)
