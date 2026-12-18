"""(a)/(d): EX4R2-2 when the junction's receipt was issued while its folder could not be stat'ed.

_advance_receipts keeps `None` provenance when the parent cannot be stat'ed,
and _discard_retargeted_receipts never retires a receipt whose provenance is
None. A junction spelling that received its receipt while its target folder
was unstatable is therefore never retired after a retarget, and _entry_aliases
joins it to whatever entry the junction later reaches. Ruling 8: a retargeted
junction's receipt is discarded, never imported.
"""
import json
import os

import pytest

from acl_fixture import control_rights, deny, restore
from support_x6 import allow_files, call, setup  # noqa: F401

pytestmark = pytest.mark.timeout(120)


def junction(target, alias):
    import _winapi
    _winapi.CreateJunction(str(target), str(alias))


@pytest.mark.parametrize("unstatable_at_receipt", [True, False])
def test_retarget_after_receipt_issued_with_unstatable_folder(monkeypatch, setup, tmp_path, unstatable_at_receipt):
    if os.name != "nt":
        pytest.skip("Windows junctions and ACLs are required")
    server, _, _ = setup
    sub, other, alias = tmp_path / "sub", tmp_path / "other", tmp_path / "junction"
    real = sub / "real"
    real.mkdir(parents=True)
    other.mkdir()
    control = control_rights()
    denied = False
    try:
        junction(real, alias)
        allow_files(monkeypatch, server, tmp_path)
        # other/state.json at generation 1, sub/real/state.json at generation 2.
        assert call(monkeypatch, server, "save_state", {"path": "other/state.json"}).get("saved")
        for _ in range(2):
            assert call(monkeypatch, server, "save_state", {"path": "sub/real/state.json"}).get("saved")
        assert json.loads((real / "state.json").read_bytes())["generation"] == 2
        if unstatable_at_receipt:
            deny(real, "(RA)", control)
            deny(sub, "(RD)", control)
            denied = True
            with pytest.raises(OSError):
                os.stat(alias)  # the fixture really hides the junction's folder identity
        loaded = call(monkeypatch, server, "load_state", {"path": "junction/state.json"})
        assert loaded.get("loaded") == "junction/state.json", loaded
        lib = server._library
        alias_key = lib._state_key(str(alias / "state.json"))
        provenance = getattr(lib._publication, "_receipt_entries", {}).get(alias_key, "absent")
        if denied:
            restore([sub, real], control)
            denied = False
        alias.rmdir()
        junction(other, alias)
        reply = call(monkeypatch, server, "load_state", {"path": "other/state.json"})
        assert reply.get("loaded") == "other/state.json", {
            "error": reply.get("error"), "code": (reply.get("warning_card") or {}).get("code"),
            "junction_receipt": lib._saved_generations.get(alias_key),
            "junction_provenance": provenance}
        assert alias_key not in lib._saved_generations
    finally:
        try:
            if denied:
                restore([sub, real], control)
        finally:
            if alias.is_junction():
                alias.rmdir()
