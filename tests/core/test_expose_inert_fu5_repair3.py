# SPDX-License-Identifier: Apache-2.0
"""Joined entry spellings must share corruption-first and missing-file checks."""
from contextlib import contextmanager
import json
import os

import pytest

from tests.core.test_expose_inert_fu_repair2 import call, setup as setup
from tests.core.test_expose_inert_fu4_repair1 import CORRUPT, allow_files, refused
from tests.core.test_expose_inert_fu5_repair1 import save


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows junction spellings")


@contextmanager
def held_entry(monkeypatch, server, root, active, spelling):
    """Hold only the original name; request another name after issuing evidence."""
    import _winapi

    folder = root / "held"
    folder.mkdir()
    record = folder / "state.json"
    allow_files(monkeypatch, server, root)
    if active:
        monkeypatch.setenv(server.STATE_ENV, str(record))
    save(monkeypatch, server, "held/state.json")
    save(monkeypatch, server, "held/state.json")
    alias = root / "alias"
    _winapi.CreateJunction(str(folder), str(alias))
    try:
        request = {
            "held": "held/state.json",
            "junction": "alias/state.json",
            "case": "ALIAS/STATE.JSON",
        }[spelling]
        yield record, request
    finally:
        os.rmdir(alias)


@pytest.mark.parametrize("active", [False, True], ids=["export", "active"])
@pytest.mark.parametrize("spelling", ["held", "junction", "case"])
@pytest.mark.parametrize("damage", ["status", "counter", "version"])
def test_joined_load_checks_corruption_before_fields(monkeypatch, setup, tmp_path, active, spelling, damage):
    """A requested-only floor check lets field validation mask known corruption."""
    server, _, _ = setup
    with held_entry(monkeypatch, server, tmp_path, active, spelling) as (record, request):
        state = json.loads(record.read_bytes())
        if damage == "status":
            state["library"]["entries"][0]["status"] = "bogus"
        elif damage == "counter":
            state["library"]["counter"] = -1
        else:
            state["version"] = 2
        record.write_text(json.dumps(state), encoding="utf-8")
        damaged = record.read_bytes()
        before = server._library.to_state(server._library.domains)
        reply = call(monkeypatch, server, "load_state", {"path": request})
        refused(reply, "load_state", CORRUPT)
        assert record.read_bytes() == damaged
        assert server._library.to_state(server._library.domains) == before


@pytest.mark.parametrize("active", [False, True], ids=["export", "active"])
@pytest.mark.parametrize("spelling", ["held", "junction", "case"])
@pytest.mark.parametrize("door", ["load_state", "save_state"])
def test_joined_missing_record_is_never_recreated(monkeypatch, setup, tmp_path, active, spelling, door):
    """Requested-only evidence treats a lost held entry as a new export target."""
    server, _, _ = setup
    with held_entry(monkeypatch, server, tmp_path, active, spelling) as (record, request):
        record.unlink()
        before = server._library.to_state(server._library.domains)
        reply = call(monkeypatch, server, door, {"path": request})
        refused(reply, door, CORRUPT)
        assert "Saved library missing" in reply["error"]
        assert not record.exists()
        assert server._library.to_state(server._library.domains) == before
