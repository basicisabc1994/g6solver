"""(b)/(c): evidence is per path. A held receipt for an unrelated, now-unresolvable
path A must not stop the server following another writer on its active file B.

fu4 repair 1c stats EVERY held spelling (os.path.samefile) on each reload to
find aliases of the reloaded file, and tolerates only FileNotFoundError.
"""
import json
import os
import shutil
import subprocess

import pytest

from support_x4 import allow_files, call, setup  # noqa: F401


def other_writer(server, path):
    from g6.abstraction import Library
    other, domains = Library.load(str(path))
    domains["toy"].append({"x": 0.555}, -0.0625)
    other.save(str(path), domains)


def icacls(*args):
    return subprocess.run(["icacls", *map(str, args)], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=30).returncode


@pytest.mark.skipif(os.name != "nt", reason="Windows ACLs")
@pytest.mark.parametrize("door", ["describe_domain", "load_state"])
def test_unreadable_held_path_does_not_block_following_writer_on_b(monkeypatch, setup, tmp_path, door):
    """A (an earlier export target) becomes unreadable: a deny ACE on this test's own
    fixture folder and file. Following another writer on B must still work."""
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001})
    assert reply.get("n_records") == 41, reply
    folder = tmp_path / "x"
    folder.mkdir()
    saved = call(monkeypatch, server, "save_state", {"path": "x/a.json"})
    assert saved.get("saved") == "x/a.json", saved
    held = folder / "a.json"
    try:
        if icacls(held, "/deny", "*S-1-1-0:(R,RA,REA)") or icacls(folder, "/deny", "*S-1-1-0:(RD)"):
            pytest.skip("this sandbox cannot set a deny ACE on its own fixture")
        try:
            os.stat(held)
        except PermissionError:
            pass
        else:
            pytest.skip("stat still succeeds under the deny ACEs")
        other_writer(server, active)
        assert json.loads(active.read_bytes())["generation"] == 2
        args = {"name": "toy"} if door == "describe_domain" else {"path": "state.json"}
        reply = call(monkeypatch, server, door, args)
        assert reply.get("completion_state") != "blocked-escalated", {
            "error": reply.get("error"), "message": (reply.get("warning_card") or {}).get("message")}
        if door == "describe_domain":
            assert reply.get("n_records") == 42, reply
    finally:
        icacls(folder, "/remove:d", "*S-1-1-0")
        icacls(held, "/remove:d", "*S-1-1-0")


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions are required")
@pytest.mark.parametrize("door", ["describe_domain", "load_state"])
def test_control_missing_held_path_does_not_block_following_writer_on_b(monkeypatch, setup, tmp_path, door):
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001})
    assert reply.get("n_records") == 41, reply
    (tmp_path / "x").mkdir()
    saved = call(monkeypatch, server, "save_state", {"path": "x/a.json"})
    assert saved.get("saved") == "x/a.json", saved
    shutil.rmtree(tmp_path / "x")
    other_writer(server, active)
    args = {"name": "toy"} if door == "describe_domain" else {"path": "state.json"}
    reply = call(monkeypatch, server, door, args)
    assert reply.get("completion_state") != "blocked-escalated", {
        "error": reply.get("error"), "message": (reply.get("warning_card") or {}).get("message")}
