"""(a): per-path evidence under aliases of the configured state path.

The ruling: evidence about a path includes "a state file observed at that path
(even unreadable, even if later deleted)" and "a save/write to THAT path".
The configured ABSTRACTION_MCP_STATE string never changes in these nodes.
"""
import ctypes
import json
import os
import shutil
import subprocess

import pytest

from support_r3 import CORRUPT, allow_files, call, envelope, restart, setup  # noqa: F401


def short_name(path):
    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, 1024)
    return buf.value if n else None


def junction(link, target):
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)


def write_once(monkeypatch, server):
    reply = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001})
    assert reply.get("n_records") == 41, reply


def test_8dot3_alias_of_saved_active_file_stays_evidence_after_deletion(monkeypatch, setup, tmp_path):
    """Same configured string, same physical file, saved in this session, then deleted."""
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    saved = call(monkeypatch, server, "save_state", {"path": "longstatefile.json"})
    assert saved.get("saved") == "longstatefile.json", saved
    alias = short_name(tmp_path / "longstatefile.json")
    if not alias or os.path.basename(alias).lower() == "longstatefile.json":
        pytest.skip("8.3 short names are not generated on this volume")
    monkeypatch.setenv(server.STATE_ENV, alias)
    restart(monkeypatch, server)
    assert original["entry_id"] in server._library.entries
    write_once(monkeypatch, server)  # an in-session write to THAT path (generation 2)
    assert json.loads((tmp_path / "longstatefile.json").read_bytes())["generation"] == 2
    (tmp_path / "longstatefile.json").unlink()
    for _ in range(2):
        reply = call(monkeypatch, server, "leaderboard", {})
        envelope(reply, "leaderboard", codes=(CORRUPT,))
        assert "Saved library missing" in reply.get("error", ""), reply


def test_control_long_name_of_saved_active_file_is_corrupt_after_deletion(monkeypatch, setup, tmp_path):
    """Control: the identical scenario under the long name refuses as the ruling says."""
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    saved = call(monkeypatch, server, "save_state", {"path": "longstatefile.json"})
    assert saved.get("saved") == "longstatefile.json", saved
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "longstatefile.json"))
    restart(monkeypatch, server)
    write_once(monkeypatch, server)
    (tmp_path / "longstatefile.json").unlink()
    reply = call(monkeypatch, server, "leaderboard", {})
    envelope(reply, "leaderboard", codes=(CORRUPT,))
    assert "Saved library missing" in reply.get("error", ""), reply


def test_junction_retarget_under_configured_path_keeps_its_evidence(monkeypatch, setup, tmp_path):
    """live -> real1 holds the saved active file; live is retargeted to an empty real2.

    The configured path live/state.json had a state file this session wrote; it now has none.
    """
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    (tmp_path / "real1").mkdir()
    (tmp_path / "real2").mkdir()
    junction(tmp_path / "live", tmp_path / "real1")
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "live" / "state.json"))
    write_once(monkeypatch, server)
    assert (tmp_path / "real1" / "state.json").exists()
    os.rmdir(tmp_path / "live")  # removes the junction only
    junction(tmp_path / "live", tmp_path / "real2")
    assert not (tmp_path / "live" / "state.json").exists()
    reply = call(monkeypatch, server, "leaderboard", {})
    envelope(reply, "leaderboard", codes=(CORRUPT,))
    assert "Saved library missing" in reply.get("error", ""), reply


def test_control_dangling_junction_keeps_its_evidence(monkeypatch, setup, tmp_path):
    """Control: the junction's target folder is removed; the resolved key is unchanged."""
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    (tmp_path / "real1").mkdir()
    junction(tmp_path / "live", tmp_path / "real1")
    monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "live" / "state.json"))
    write_once(monkeypatch, server)
    shutil.rmtree(tmp_path / "real1")  # the state file and its lock file
    reply = call(monkeypatch, server, "leaderboard", {})
    envelope(reply, "leaderboard", codes=(CORRUPT,))
    assert "Saved library missing" in reply.get("error", ""), reply
