"""(c) Equivalent Windows spellings of one directory entry must share its floor.

Ruling 4: evidence is keyed by the canonical named spelling, and one file
reached through several named spellings keeps ONE lineage; ruling 9: the
floor per spelling refuses a lower generation. R2-5: loading an older copy of
an export target is refused. "bk/backup.json::$DATA" names the same directory
entry and the same bytes as "bk/backup.json" (the NTFS default stream).
Library._state_key keeps the suffix, so it is a new spelling with no floor
and no join (its final name differs textually). The "\\\\?\\" prefix is refused
as outside the directory (PATH_REFUSED), so it is only a control here.
"""
import json
import os

import pytest

from support_x7 import (NOT_TIGHTENED, allow_files, blocked, call, export, own_write, setup,  # noqa: F401
                        summary, replace_folder)

pytestmark = [pytest.mark.timeout(120),
              pytest.mark.skipif(os.name != "nt", reason="NTFS stream and \\\\?\\ spellings are Windows-only")]


def records(path):
    return len(json.loads(open(path, encoding="utf-8").read())["domains"]["toy"]["records"])


def roll_back(monkeypatch, server, tmp_path, new_folder, active):
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    if active:
        monkeypatch.setenv(server.STATE_ENV, str(tmp_path / "state.json"))
        server._library.save(str(tmp_path / "state.json"), server._domains)
    export(monkeypatch, server, "bk/backup.json")
    older = (tmp_path / "bk" / "backup.json").read_bytes()
    own_write(monkeypatch, server, 0.31)
    export(monkeypatch, server, "bk/backup.json")
    assert records(tmp_path / "bk" / "backup.json") == 41
    if new_folder:
        replace_folder(str(tmp_path / "bk"))
    (tmp_path / "bk" / "backup.json").write_bytes(older)
    # Control: the plain spelling refuses the rollback (R2-5), on every revision.
    blocked(call(monkeypatch, server, "load_state", {"path": "bk/backup.json"}), NOT_TIGHTENED)
    return older


@pytest.mark.parametrize("active", [True, False])
@pytest.mark.parametrize("new_folder", [False, True])
def test_stream_spelling_cannot_load_a_rolled_back_copy(monkeypatch, setup, tmp_path, new_folder, active):
    server, _, _ = setup
    older = roll_back(monkeypatch, server, tmp_path, new_folder, active)
    assert open(str(tmp_path / "bk" / "backup.json") + "::$DATA", "rb").read() == older
    generation = server._library._generation
    reply = call(monkeypatch, server, "load_state", {"path": "bk/backup.json::$DATA"})
    live = len(server._library.domains["toy"].records)
    disk = records(tmp_path / "state.json") if active else None
    assert not reply.get("loaded") and live == 41 and disk in (None, 41), {
        "reply": summary(reply), "live_records": live, "active_disk_records": disk,
        "generation": (generation, server._library._generation)}


@pytest.mark.parametrize("new_folder", [False, True])
def test_verbatim_prefix_spelling_cannot_load_a_rolled_back_copy(monkeypatch, setup, tmp_path, new_folder):
    server, _, _ = setup
    roll_back(monkeypatch, server, tmp_path, new_folder, False)
    verbatim = "\\\\?\\" + os.path.abspath(str(tmp_path / "bk" / "backup.json"))
    reply = call(monkeypatch, server, "load_state", {"path": verbatim})
    assert not reply.get("loaded") and len(server._library.domains["toy"].records) == 41, summary(reply)
