"""(a)/(d)/(e): the active file's folder cannot be stat'ed, yet the file is fully usable.

Windows traverse bypass: with list denied on sub/ and read-attributes denied on
sub/real/, os.stat(sub/real) fails (WinError 5) while sub/real/state.json is
read and replaced by full path. _entry_aliases then calls every spelling of the
entry "unknown". An export to the junction spelling of the ACTIVE file is no
longer redirected to the active CAS: it writes the active file through the
junction, and its reply is then refused. Ruling 2: a refusal writes nothing.
"""
import json
import os

import pytest

from acl_fixture import control_rights, deny, restore
from support_x5 import allow_files, call, setup  # noqa: F401


def generation(path):
    return json.loads(path.read_bytes())["generation"]


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions and ACLs are required")
@pytest.mark.parametrize("denied", [True, False])
def test_export_to_junction_spelling_of_active_file_with_unstatable_folder(
        monkeypatch, setup, tmp_path, denied):
    import _winapi
    server, original, _ = setup
    sub = tmp_path / "sub"
    real = sub / "real"
    real.mkdir(parents=True)
    alias = tmp_path / "junction"
    _winapi.CreateJunction(str(real), str(alias))
    control = control_rights()
    try:
        allow_files(monkeypatch, server, tmp_path)
        path = real / "state.json"
        monkeypatch.setenv(server.STATE_ENV, str(path))
        reply = call(monkeypatch, server, "record_evaluation", {
            "domain": "toy", "config_json": '{"x":0.31}', "objective": -0.0001})
        assert reply.get("n_records") == 41, reply
        assert generation(path) == 1
        if denied:
            deny(real, "(RA)", control)
            deny(sub, "(RD)", control)
            with pytest.raises(OSError):
                os.stat(real)
            assert generation(path) == 1  # the file itself stays usable
        before = path.read_bytes()
        saved = call(monkeypatch, server, "save_state", {"path": "junction/state.json"})
        observed = {"saved": saved.get("saved"), "state": saved.get("completion_state"),
                    "message": (saved.get("warning_card") or {}).get("message"),
                    "active_generation": generation(path)}
        if saved.get("saved") is None:
            assert path.read_bytes() == before, {"refused export wrote the active file": observed}
        else:
            assert saved.get("saved") == "junction/state.json", observed
        # Nobody else wrote: the server's next own write is no reload.
        reply = call(monkeypatch, server, "record_evaluation", {
            "domain": "toy", "config_json": '{"x":0.52}', "objective": -0.0001})
        assert "error" not in reply and reply.get("n_records") == 42, {
            "error": reply.get("error"), **observed}
        assert original["entry_id"] not in server._library.loaded_unverified, observed
    finally:
        try:
            restore([sub, real], control)
        finally:
            alias.rmdir()
