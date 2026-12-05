# SPDX-License-Identifier: Apache-2.0
"""Review revs12b: probes that pass on the commit under review (controls). They show the fixtures of the finding
tests reach the code they say they reach, and record what was attacked without a finding."""
from __future__ import annotations

import os
from datetime import timedelta

import pytest

from g6.core import cloud_consent as cloud
from g6.knowledge import _engine as engine
from g6.knowledge._envelope import SearchRequest
from g6.knowledge._registry import ProjectStore, Refused
from g6.knowledge._scope import ScopeDenied, consent_scope
from tests.knowledge.corpus.rig import NOW, link_out, make

CLAUDE, CODEX = "anthropic:claude_code", "openai:codex"


def _grant(source, provider):
    scope = consent_scope(source)
    assert cloud._grant(scope, provider, cloud.preview(scope, provider)[1], "Person") == "granted"
    return scope


def _project(tmp_path, monkeypatch, **settings):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "private"
    (folder / "sub").mkdir(parents=True)
    (folder / "okapi-ledger.md").write_text("# Ledger\n\nThe zyzzyva reserve is 40.\n", encoding="utf-8")
    (folder / "sub" / "minutes.md").write_text("# Minutes\n\nThe marimba vote passed.\n", encoding="utf-8")
    return rig, folder, rig.add(str(folder), **settings)["source"]


def holders(rig, *marks):
    return sorted(p.relative_to(rig.home).as_posix() for p in (rig.home / "knowledge").rglob("*")
                  if p.is_file() and any(mark in p.read_bytes() for mark in marks))


def test_probe_a_grant_for_one_provider_serves_no_other_provider(tmp_path, monkeypatch):
    rig, _, source = _project(tmp_path, monkeypatch)
    _grant(source, CODEX)
    served, refs = engine.search(rig.to(CODEX), SearchRequest(query="zyzzyva"), clock=lambda: NOW)
    assert served.payload["items"] and refs
    passage = served.payload["items"][0]["passage_id"]
    for other in (CLAUDE, "cloud:unknown", "openai:api"):
        found, refs = engine.search(rig.to(other), SearchRequest(query="zyzzyva"), clock=lambda: NOW)
        assert found.payload["items"] == [] and refs == () and [w["source"] for w in found.withheld] == [source]
        assert [b.searched for b in found.backends] == [0]
        fetched, refs = engine.fetch(rig.to(other, "fetch"), passage, raw=True, clock=lambda: NOW)
        assert fetched["passage"] is None and refs == ()
        row, = engine.sources(rig.to(other, "list"), clock=lambda: NOW)
        assert "label" not in row and "files" not in row
        with pytest.raises(Refused):
            engine.refresh(rig.to(other, "refresh"), source, clock=lambda: NOW)


def test_probe_a_revoked_sharing_grant_stops_the_next_search_and_a_saved_context(tmp_path, monkeypatch):
    rig, _, source = _project(tmp_path, monkeypatch)
    scope = _grant(source, CLAUDE)
    saved, refs = engine.context(rig.to(CLAUDE, "context"), "zyzzyva reserve", clock=lambda: NOW)
    assert saved["pack"] and refs
    usable, refs = engine.pack(rig.to(CLAUDE, "context"), saved["pack"], clock=lambda: NOW)
    assert usable["state"] == "usable" and refs
    cloud.revoke(scope, CLAUDE)
    found, refs = engine.search(rig.to(CLAUDE), SearchRequest(query="zyzzyva"), clock=lambda: NOW)
    assert found.payload["items"] == [] and refs == ()
    denied, refs = engine.pack(rig.to(CLAUDE, "context"), saved["pack"], clock=lambda: NOW)
    assert denied["state"] == "denied" and denied["items"] == [] and refs == () and denied["why"] == ["not_shared"]
    assert engine.pack(rig.local("context"), saved["pack"], clock=lambda: NOW)[0]["state"] == "usable"


def test_probe_an_expiry_that_arrives_between_two_checks_of_one_call_is_honoured(tmp_path, monkeypatch):
    rig, _, source = _project(tmp_path, monkeypatch, expires_days=1, clock=lambda: NOW)
    before, after = NOW + timedelta(hours=1), NOW + timedelta(days=2)
    passage = rig.items("zyzzyva", clock=lambda: before)[0]["passage_id"]
    saved, _ = engine.context(rig.local("context"), "zyzzyva reserve", clock=lambda: before)
    ticks = iter([before, after])
    found, refs = engine.fetch(rig.local("fetch"), passage, clock=lambda: next(ticks))
    assert found["passage"] is None and refs == () and found["denied"][0]["why"] == "expired"
    assert engine.pack(rig.local("context"), saved["pack"], clock=lambda: after)[0]["state"] == "denied"
    assert engine.refresh(rig.local("refresh"), clock=lambda: after)["sources"] == []
    row, = engine.sources(rig.to(CLAUDE, "list"), clock=lambda: after)
    assert row["usable"] is False and "label" not in row


def test_probe_a_subfolder_swapped_for_a_link_out_of_the_root_is_never_followed(tmp_path, monkeypatch):
    rig, folder, source = _project(tmp_path, monkeypatch)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "minutes.md").write_text("# Minutes\n\nThe tamarind secret is outside the root.\n", encoding="utf-8")
    assert rig.items("marimba")
    os.replace(folder / "sub", folder / "sub-moved")
    if not link_out(folder / "sub", outside):
        pytest.skip("not reached: this account may not make a folder link")
    assert rig.items("marimba") == [], "the linked file is not read as the indexed one"
    done = engine.refresh(rig.local("refresh"), clock=lambda: NOW)
    assert done["state"] in ("published", "unchanged")
    assert rig.items("tamarind") == [] and holders(rig, b"tamarind") == []
    with pytest.raises(ScopeDenied):
        engine.preview(rig.binding, str(folder / "sub"))


@pytest.mark.parametrize("form", ["..", "../outside", "{outside}", "{outside}/missing", "{root}/../outside",
                                  "\\\\?\\{root}", "\\\\localhost\\c$", "C:private", "private/../../outside"])
def test_probe_a_path_that_leaves_the_root_gets_one_refusal_whether_or_not_it_exists(tmp_path, monkeypatch, form):
    rig, folder, _ = _project(tmp_path, monkeypatch)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "note.md").write_text("# outside\n", encoding="utf-8")
    with pytest.raises(ScopeDenied) as there:
        engine.preview(rig.binding, form.format(outside=outside, root=rig.project))
    with pytest.raises(ScopeDenied) as not_there:
        engine.preview(rig.binding, str(tmp_path / "no-such-folder"))
    assert there.value.reason == not_there.value.reason and "outside" not in there.value.reason.replace(
        "outside every permitted root", "")


class Died(BaseException):
    """The process stopping at a step."""


def _everything(tmp_path, monkeypatch):
    rig, folder, source = _project(tmp_path, monkeypatch, retention="audit")
    engine.preview(rig.binding, str(folder))                         # a preview that was not accepted
    assert rig.search("zyzzyva").snapshot
    assert engine.context(rig.local("context"), "zyzzyva reserve", clock=lambda: NOW)[0]["pack"]
    (folder / "sub" / "minutes.md").write_text("# Minutes\n\nThe marimba vote was repeated.\n", encoding="utf-8")
    assert engine.refresh(rig.local("refresh"), clock=lambda: NOW)["state"] == "published"
    return rig, source


def _methods():
    """Every plain method of the project store, read from the class: a deletion can stop at the start of any."""
    return sorted(name for name, value in vars(ProjectStore).items()
                  if callable(value) and not name.startswith("__") and name not in ("_reading", "_writing")
                  and name not in ("index_path", "_pending_key", "_pending_path")     # they compute a name only
                  and not isinstance(value, (staticmethod, classmethod)))


def _count_calls(monkeypatch, run, die_at=None):
    """Run ``run`` with every store method counted; stop the process (``Died``) at the ``die_at``-th call."""
    calls = {"n": 0}
    originals = {name: getattr(ProjectStore, name) for name in _methods()}

    def wrap(real):
        def inner(self, *args, **kwargs):
            calls["n"] += 1
            if calls["n"] == die_at:
                raise Died()
            return real(self, *args, **kwargs)
        return inner

    for name, real in originals.items():
        monkeypatch.setattr(ProjectStore, name, wrap(real))
    try:
        return run()
    except Died:
        return None
    finally:
        for name, real in originals.items():
            monkeypatch.setattr(ProjectStore, name, real)
        calls["total"] = calls["n"]
        _count_calls.last = calls["total"]


def test_probe_a_complete_deletion_stopped_at_any_call_into_the_store_is_finished_by_running_it_again(tmp_path, monkeypatch):
    """Not only at the steps ``delete`` names: at the start of every call any step makes into the registry (the
    inner steps of ``erase``, ``publish``, ``stage`` and the checked removal included)."""
    def delete(rig, source):
        return engine.delete(rig.local("delete"), source, complete=True, attribution="Person")

    rig, source = _everything(tmp_path / "count", monkeypatch)
    assert _count_calls(monkeypatch, lambda: delete(rig, source))["audit_copies"] == "removed"
    total = _count_calls.last
    assert total > 20 and holders(rig, b"zyzzyva", b"marimba", b"okapi-ledger", b"minutes.md") == []
    wrong = []
    for stop in range(1, total + 1):
        rig, source = _everything(tmp_path / f"stop{stop}", monkeypatch)
        first = _count_calls(monkeypatch, lambda: delete(rig, source), die_at=stop)
        state = ProjectStore(rig.binding).registration(source).state
        if state != "active" and rig.items("zyzzyva"):
            wrong.append((stop, "served although the registration is " + state))
        done = first
        for _ in range(2):
            if done is None or done.get("audit_copies") != "removed":
                try:
                    done = delete(rig, source)
                except Refused as exc:
                    done = {"refused": exc.code}
        left = holders(rig, b"zyzzyva", b"marimba", b"okapi-ledger", b"minutes.md")
        if done.get("audit_copies") != "removed" or left or ProjectStore(rig.binding).pending_removals():
            wrong.append((stop, done, left))
    assert not wrong, f"of {total} stopping points: {wrong!r}"
