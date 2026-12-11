# SPDX-License-Identifier: Apache-2.0
"""MCP pins for corruption priority, spelling floors and refused loads."""
from contextlib import contextmanager
from copy import deepcopy
import json
import os

import pytest

from tests.core.test_expose_inert_fu_repair2 import blocked, call, setup as setup
from tests.core.test_expose_inert_fu4_repair1 import CORRUPT, allow_files, refused
from tests.core.test_expose_inert_fu4_repair2 import own_write
from tests.core.test_expose_inert_fu5_repair1 import save


@pytest.mark.parametrize("active", [False, True])
@pytest.mark.parametrize("damage", ["status", "counter", "domain", "version"])
def test_load_same_generation_edit_is_corrupt(monkeypatch, setup, tmp_path, active, damage):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    path = tmp_path / "state.json"
    if active:
        monkeypatch.setenv(server.STATE_ENV, str(path))
    save(monkeypatch, server, path.name)
    state = json.loads(path.read_bytes())
    if damage == "status":
        state["library"]["entries"][0]["status"] = "bogus"
    elif damage == "counter":
        state["library"]["counter"] = -1
    elif damage == "domain":
        state["domains"]["toy"]["maximise"] = "yes"
    else:
        state["version"] = 2
    path.write_text(json.dumps(state), encoding="utf-8")
    reply = call(monkeypatch, server, "load_state", {"path": path.name})
    refused(reply, "load_state", CORRUPT)


@pytest.mark.skipif(os.name != "nt", reason="Windows alternate file spellings")
@pytest.mark.parametrize("suffix", ["::$DATA", ":name", ".", " "])
def test_alternate_spelling_cannot_import_rollback(monkeypatch, setup, tmp_path, suffix):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    path = tmp_path / "backup.json"
    save(monkeypatch, server, path.name)
    older = path.read_bytes()
    own_write(monkeypatch, server, 41)
    save(monkeypatch, server, path.name)
    path.write_bytes(older)
    if suffix == ":name":
        # A named stream is a separate record and must be refused as a spelling,
        # even when its bytes happen to be a valid older copy.
        with open(str(path) + suffix, "wb") as stream:
            stream.write(older)
    before = server._library.to_state(server._library.domains)
    reply = call(monkeypatch, server, "load_state", {"path": path.name + suffix})
    assert not reply.get("loaded"), reply
    assert "error" in reply and reply["completion_state"] == "blocked-escalated", reply
    assert server._library.to_state(server._library.domains) == before


@pytest.mark.parametrize("fault", ["directory", "lock-exit", "serializer"])
def test_refused_load_keeps_unsaved_live_work(monkeypatch, setup, tmp_path, fault):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    save(monkeypatch, server, "backup.json")
    own_write(monkeypatch, server, 41)
    library = server._library
    publication = library._publication
    settings = library.mu, library.kappa, library.k_permutations
    from g6.abstraction import library as module

    lock = tmp_path / "backup.json.lock"
    if fault == "directory":
        lock.unlink()
        lock.mkdir()
    elif fault == "lock-exit":
        original = module._state_lock

        @contextmanager
        def fail_on_exit(path):
            with original(path):
                yield
            raise OSError(5, "reply lock failed", path + ".lock")

        monkeypatch.setattr(module, "_state_lock", fail_on_exit)
    else:
        serialize = server._j

        def fail_loaded(payload):
            if "loaded" in payload:
                raise OSError(5, "reply serialization failed", str(lock))
            return serialize(payload)

        monkeypatch.setattr(server, "_j", fail_loaded)
    try:
        reply = call(monkeypatch, server, "load_state", {"path": "backup.json"})
        assert not reply.get("loaded") and reply["completion_state"] == "blocked-escalated", reply
        assert len(library.domains["toy"].records) == 41
        assert library._generation == publication._generation
        assert library.entries == publication.entries
        assert library.loaded_unverified == publication.loaded_unverified
        assert (library.mu, library.kappa, library.k_permutations) == settings
    finally:
        if fault == "directory":
            lock.rmdir()


@pytest.mark.parametrize("door", ["save_state", "load_state"])
def test_os_error_reply_masks_absolute_paths(monkeypatch, setup, tmp_path, door):
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    save(monkeypatch, server, "backup.json")
    lock = tmp_path / "backup.json.lock"
    lock.unlink()
    lock.mkdir()
    try:
        reply = call(monkeypatch, server, door, {"path": "backup.json"})
        assert reply["completion_state"] == "blocked-escalated", reply
        text = json.dumps(reply).lower()
        for form in (str(tmp_path).lower(), json.dumps(str(tmp_path).lower())[1:-1],
                     str(tmp_path).lower().replace("\\", "/")):
            assert form not in text, reply
        assert "backup.json.lock" in reply["error"]
    finally:
        lock.rmdir()


@pytest.mark.parametrize("active", [False, True])
@pytest.mark.parametrize("generation", [1, 2])
def test_refused_legacy_load_flags_only_active_state(monkeypatch, setup, tmp_path, active, generation):
    """A load precheck must quarantine suspect active bytes without importing them."""
    server, original, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    path = tmp_path / "state.json"
    if active:
        monkeypatch.setenv(server.STATE_ENV, str(path))
    for _ in range(generation):
        save(monkeypatch, server, path.name)
    saved = path.read_bytes()
    live = server._library
    publication = live._publication
    before = deepcopy(live.to_state(live.domains))
    floors = dict(live._receipt_floors)
    data = json.loads(path.read_bytes())
    del data["generation"]
    for entry in data["library"]["entries"]:
        entry.pop("evidence_key", None)
    path.write_text(json.dumps(data), encoding="utf-8")
    legacy = path.read_bytes()

    reply = call(monkeypatch, server, "load_state", {"path": path.name})
    blocked(reply, "load_state")
    assert "loaded" not in reply
    assert server._library is live
    assert live.to_state(live.domains) == before
    assert live._receipt_floors == floors
    if active:
        assert live._disk_error is not None
        assert live._publication is publication
        assert live.snapshot()._disk_error == live._disk_error
        assert live.fork()._disk_error == live._disk_error
        assert live.promotable() == []
        blocked(call(monkeypatch, server, "find_counterexamples", {
            "entry_id": original["entry_id"], "budget": 20}), "find_counterexamples")
    else:
        assert live._disk_error is None
        assert live._publication is publication
    assert path.read_bytes() == legacy
    if active:
        path.write_bytes(saved)
        loaded = call(monkeypatch, server, "load_state", {"path": path.name})
        assert loaded.get("loaded") == path.name, loaded
        assert live._disk_error is None


def test_disk_error_blocks_otherwise_promotable_entries():
    """The safety flag must suppress promotion even when trust metadata is retained."""
    from types import SimpleNamespace
    from g6.abstraction import Library
    from g6.abstraction.library import TOP_STATUS

    library = Library()
    library.entries = {
        domain: SimpleNamespace(entry_id=domain, status=TOP_STATUS,
                                spec={"kind": "quotient"}, domain_name=domain)
        for domain in ("first", "second")
    }
    assert library.promotable() == ["quotient"]
    library._disk_error = "Saved evidence cannot be confirmed."
    assert library.promotable() == []
