"""(a): an export whose target aliases the active autosave file, raced by another writer.

Another process publishes a newer active generation after this server's
pre-publication refresh and before its CAS. Whatever the target's spelling,
the active authority's newer record must survive (rule 1, rule 2).
"""
import json
import os

import pytest

from support_r2 import call, persistence, setup  # noqa: F401


def alias(tmp_path, spelling):
    if spelling == "plain":
        return "state.json"
    if spelling == "dot-relative":
        return "./state.json"
    if spelling == "dotdot":
        (tmp_path / "sub").mkdir()
        return "sub/../state.json"
    if spelling == "case":
        return "STATE.JSON"
    if spelling == "absolute":
        return str(tmp_path / "state.json")
    if spelling == "trailing-dot":
        return "state.json."
    if spelling == "junction":
        if os.name != "nt":
            pytest.skip("Windows junction")
        import _winapi
        _winapi.CreateJunction(str(tmp_path), str(tmp_path / "j"))
        return "j/state.json"
    raise AssertionError(spelling)


@pytest.mark.parametrize("spelling", ["plain", "dot-relative", "dotdot", "case", "absolute",
                                      "trailing-dot", "junction"])
def test_raced_export_to_active_alias_never_overwrites_newer_record(monkeypatch, setup, tmp_path, spelling):
    from g6.abstraction import Library
    server, _, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    target = alias(tmp_path, spelling)
    real_save = Library.save
    fired = []

    def racing_save(self, where, domains, **kwargs):
        if not fired:
            fired.append(kwargs)
            other, doms = Library.load(str(path))
            doms["toy"].append({"x": 0.555}, -0.0625)
            real_save(other, str(path), doms)
        return real_save(self, where, domains, **kwargs)

    monkeypatch.setattr(Library, "save", racing_save)
    reply = call(monkeypatch, server, "save_state", {"path": target})
    assert fired
    configs = [r["config"] for r in json.loads(path.read_bytes())["domains"]["toy"]["records"]]
    assert {"x": 0.555} in configs, {"reply": reply.get("error") or reply.get("saved"), "save_kwargs": fired}
