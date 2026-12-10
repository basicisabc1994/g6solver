# SPDX-License-Identifier: Apache-2.0
"""Receipt races, entry retargeting and unknown export joins through MCP."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import threading

import pytest

from tests.core.test_expose_inert_fu_repair2 import call, setup as setup
from tests.core.test_expose_inert_fu4_repair1 import CORRUPT, allow_files, refused
from tests.core.test_expose_inert_fu4_repair2 import own_write, writer


def test_mcp_refused_receipt_survives_earlier_commit(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library

    server, original, domain = setup
    allow_files(monkeypatch, server, tmp_path)
    active = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    server._library.save(str(active), server._domains)
    target = tmp_path / "import.json"
    Library(k_permutations=4).save(str(target), {"toy": domain})
    changed = json.loads(target.read_bytes())
    changed["library"]["mu"] = 0.6
    ready, resume = threading.Event(), threading.Event()
    evaluate, load = server._library.evaluate, Library.load.__func__
    raced = []

    def pause(*args, **kwargs):
        result = evaluate(*args, **kwargs)
        if kwargs.get("notes") == "revalidation":
            ready.set()
            assert resume.wait(15)
        return result

    def racing_load(cls, path):
        result = load(cls, path)
        if not raced and str(path).lower() == str(target).lower():
            raced.append(True)
            target.write_text(json.dumps(changed), encoding="utf-8")
        return result

    monkeypatch.setattr(server._library, "evaluate", pause)
    monkeypatch.setattr(Library, "load", classmethod(racing_load))
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(call, monkeypatch, server, "revalidate",
                              {"entry_id": original["entry_id"], "budget": 10})
        try:
            assert ready.wait(15)
            refused(call(monkeypatch, server, "load_state", {"path": target.name}), "load_state", CORRUPT)
            assert raced
            key = server._library._state_key(str(target))
            receipt = (server._library._saved_generations[key], server._library._saved_digests[key])
        finally:
            resume.set()
        committed = pending.result(timeout=30)
    assert committed.get("completion_state") == "qualified-draft", committed
    assert (server._library._saved_generations.get(key), server._library._saved_digests.get(key)) == receipt
    refused(call(monkeypatch, server, "load_state", {"path": target.name}), "load_state", CORRUPT)


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions are required")
@pytest.mark.parametrize("follow_writer", [False, True])
def test_mcp_retarget_discards_foreign_receipt(monkeypatch, setup, tmp_path, follow_writer):
    import _winapi

    server, _, _ = setup
    real, other, alias = (tmp_path / name for name in ("real", "other", "junction"))
    real.mkdir()
    other.mkdir()
    try:
        _winapi.CreateJunction(str(real), str(alias))
        allow_files(monkeypatch, server, tmp_path)
        monkeypatch.setenv(server.STATE_ENV, str(real / "state.json"))
        assert call(monkeypatch, server, "save_state", {"path": "real/state.json"}).get("saved")
        assert call(monkeypatch, server, "load_state", {"path": "junction/state.json"}).get("loaded")
        own_write(monkeypatch, server, 41)
        assert call(monkeypatch, server, "save_state", {"path": "other/state.json"}).get("saved")
        lib = server._library
        alias_key, other_key = (lib._state_key(str(p / "state.json")) for p in (alias, other))
        receipt = (lib._saved_generations[other_key], lib._saved_digests[other_key])
        assert lib._saved_generations[alias_key] == 2 and receipt[0] == 1
        if follow_writer:
            monkeypatch.setenv(server.STATE_ENV, str(other / "state.json"))
            assert call(monkeypatch, server, "describe_domain", {"name": "toy"}).get("n_records") == 41
        alias.rmdir()
        _winapi.CreateJunction(str(other), str(alias))
        if follow_writer:
            writer(monkeypatch, server, other / "state.json", 42)
            reply = call(monkeypatch, server, "describe_domain", {"name": "toy"})
            assert reply.get("n_records") == 42, reply
        else:
            reply = call(monkeypatch, server, "load_state", {"path": "other/state.json"})
            assert reply.get("loaded") == "other/state.json", reply
            assert (lib._saved_generations[other_key], lib._saved_digests[other_key]) == receipt
        assert lib._disk_error is None
        # Visiting the target does not issue a new receipt to the retargeted name.
        assert alias_key not in lib._saved_generations and alias_key not in lib._saved_digests
    finally:
        if alias.is_junction():
            alias.rmdir()


def test_mcp_unknown_active_parent_refuses_export_before_write(monkeypatch, setup, tmp_path):
    """A deterministic stat fault also covers environments without fixture ACLs."""
    server, _, _ = setup
    allow_files(monkeypatch, server, tmp_path)
    real, other = tmp_path / "real", tmp_path / "other"
    real.mkdir()
    other.mkdir()
    active = real / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    own_write(monkeypatch, server, 41)
    before = active.read_bytes()
    lib = server._library
    receipts = (dict(lib._saved_generations), dict(lib._saved_digests))
    stat = os.stat

    def unstatable(path, *args, **kwargs):
        if os.path.normcase(os.path.abspath(path)) == os.path.normcase(str(real)):
            raise PermissionError("Fixture parent cannot be inspected")
        return stat(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "stat", unstatable)
        reply = call(monkeypatch, server, "save_state", {"path": "other/state.json"})
    refused(reply, "save_state", "G6_E_ABSTRACTION_NOT_TIGHTENED")
    assert active.read_bytes() == before and not (other / "state.json").exists()
    assert (lib._saved_generations, lib._saved_digests) == receipts


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions and ACLs are required")
def test_mcp_unstatable_active_junction_export_is_unchanged(monkeypatch, setup, tmp_path):
    import _winapi
    from tests._review_expose4fu2.acl_fixture import control_rights, deny, restore

    server, _, _ = setup
    sub = tmp_path / "sub"
    real, alias = sub / "real", tmp_path / "junction"
    real.mkdir(parents=True)
    control = control_rights()
    try:
        _winapi.CreateJunction(str(real), str(alias))
        allow_files(monkeypatch, server, tmp_path)
        active = real / "state.json"
        monkeypatch.setenv(server.STATE_ENV, str(active))
        own_write(monkeypatch, server, 41)
        lib = server._library
        before = active.read_bytes()
        receipts = (dict(lib._saved_generations), dict(lib._saved_digests))
        deny(real, "(RA)", control)
        deny(sub, "(RD)", control)
        with pytest.raises(OSError):
            os.stat(real)
        reply = call(monkeypatch, server, "save_state", {"path": "junction/state.json"})
        refused(reply, "save_state", "G6_E_ABSTRACTION_NOT_TIGHTENED")
        assert active.read_bytes() == before
        assert (lib._saved_generations, lib._saved_digests) == receipts
    finally:
        try:
            # restore checks every fixture DACL and asserts no DENY ACE remains.
            restore([sub, real], control)
        finally:
            if alias.is_junction():
                alias.rmdir()
