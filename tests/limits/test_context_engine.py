# SPDX-License-Identifier: Apache-2.0
"""Regression lane for the assigned Context Engine known limits.

These tests use synthetic source files and explicit clocks. Each refusal or removal
has an undisturbed control. No case needs a provider, service, link or host program.
"""
from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from mcp.types import Implementation

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine, _graph, _jobs, _refresh, _snapshots, _support, _walk
from g6._context_engine._envelope import SearchRequest
from g6._context_engine._lexical import ScopedLexical
from g6._context_engine._registry import KEPT_GENERATIONS, Dependent, ProjectStore, Refused
from g6._context_engine._scope import ScopeDenied, consent_scope
from g6.knowledge.ctx_elastic import elastic, writer
from tests.knowledge.corpus.rig import NOW, make, serve

PROVIDER = "anthropic:claude_code"
TEXT = b"zyzzyva"
NAME = b"ledger.md"


def project(tmp_path, monkeypatch, *, files=None, name="notes", **settings):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / name
    folder.mkdir()
    for relative, text in (files or {"ledger.md": "# Zyzzyva ledger\n\nThe zyzzyva reserve is 40.\n"}).items():
        path = folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    source = rig.add(str(folder), clock=lambda: NOW, **settings)["source"]
    return rig, folder, source, ProjectStore(rig.binding)


def holders(folder, *markers):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")
                  if p.is_file() and any(marker in p.read_bytes() for marker in markers))


def grant(source):
    scope = consent_scope(source)
    assert cloud._grant(scope, PROVIDER, cloud.preview(scope, PROVIDER)[1], "Person") == "granted"
    return scope


def delete(rig, source):
    done = engine.delete(rig.local("delete"), source, complete=True, attribution="Person")
    assert done["audit_copies"] == "removed"
    return done


@pytest.mark.parametrize("expired", [False, True])
def test_s12a_6_snapshot_honours_expiry(tmp_path, monkeypatch, expired):
    rig, _, _, _ = project(tmp_path, monkeypatch, expires_days=1, retention="audit")
    found = rig.search("zyzzyva")
    assert found.snapshot and found.payload["items"]
    rebuilt = _snapshots.reconstruct(rig.local("fetch"), found.snapshot,
                                     clock=lambda: NOW + timedelta(days=2 if expired else 0))
    if expired:
        assert rebuilt["state"] == "unavailable" and rebuilt["items"] == []
    else:
        assert rebuilt["state"] == "reconstructed" and rebuilt["exact"] and rebuilt["items"]


@pytest.mark.parametrize("name", sorted(_walk.CREDENTIAL_FOLDERS))
@pytest.mark.parametrize("nested", [False, True])
def test_s12a_7_credential_root_is_never_read(tmp_path, monkeypatch, name, nested):
    rig = make(tmp_path, monkeypatch, build=False)
    root = rig.project / name
    inner = root / "project" if nested else root
    inner.mkdir(parents=True)
    (inner / "memo.md").write_text("# private memo\n", encoding="utf-8")
    (rig.project / "readme.md").write_text("# public readme\n", encoding="utf-8")
    monkeypatch.setattr(_walk, "tracked", lambda *args: (None, "synthetic tree"))
    opened = []
    real = _walk.read_file

    def read(path, *args, **kwargs):
        opened.append(path.name)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(_walk, "read_file", read)
    assert [f.relative for f in _walk.walk(rig.binding, rig.project).files] == ["readme.md"]
    assert opened == ["readme.md"]  # control: ordinary files are readable
    opened.clear()
    with pytest.raises((ScopeDenied, Refused)):
        engine.preview(rig.binding, str(inner))
    assert opened == []


@pytest.mark.parametrize("answer", ["decline", "cancel"])
def test_s12a_13_declined_preview_removes_listing(tmp_path, monkeypatch, answer):
    from g6.mcp import build_server

    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "notes"
    folder.mkdir()
    (folder / "ledger.md").write_text("# Zyzzyva\n", encoding="utf-8")
    control = engine.preview(rig.binding, str(folder))
    assert NAME in Path(control.listing_path).read_bytes()
    assert engine.discard_preview(control)  # control: a preview produces a removable listing
    serve(rig, monkeypatch)

    async def person(*args):
        return ElicitResult(action=answer)

    async def run():
        async with Client(build_server(), client_info=Implementation(name="claude-code", version="test"),
                          elicitation_handler=person) as client:
            return (await client.call_tool("g6_knowledge_add", {"path": str(folder)}, raise_on_error=False)).data

    assert asyncio.run(run()).get("ok") is not True
    assert holders(rig.home / "knowledge" / "previews", NAME) == []
    assert not ProjectStore(rig.binding).path.exists()


@pytest.mark.parametrize("separator", ["", "\u2028", "\x85"])
def test_s12a_13_s12b_6_complete_deletion_removes_all_listings(tmp_path, monkeypatch, separator):
    rig, folder, source, _ = project(tmp_path, monkeypatch, name=f"pri{separator}vate")
    engine.preview(rig.binding, str(folder))  # an unaccepted preview, independent of registration
    listings = rig.home / "knowledge" / "previews"
    assert len(holders(listings, NAME)) == 2
    delete(rig, source)
    assert holders(rig.home / "knowledge", NAME, TEXT) == []


class Stopped(BaseException):
    pass


@pytest.mark.parametrize("stop_after", [None, 0, 1])
def test_s12b_6_deletion_finds_unrecorded_contexts(tmp_path, monkeypatch, stop_after):
    rig, folder, first, store = project(tmp_path, monkeypatch)
    other = rig.project / "other"
    other.mkdir()
    (other / "second.md").write_text("# Zyzzyva\n\nThe zyzzyva second reserve is 50.\n", encoding="utf-8")
    second = rig.add(str(other), clock=lambda: NOW)["source"]
    real = ProjectStore.depend
    recorded = []

    def depend(self, dependent):
        recorded.append(dependent.registration_id)
        if stop_after is not None and len(recorded) > stop_after:
            raise Stopped()
        return real(self, dependent)

    with monkeypatch.context() as patch:
        patch.setattr(ProjectStore, "depend", depend)
        if stop_after is None:
            assert engine.context(rig.local("context"), "zyzzyva", clock=lambda: NOW)[0]["pack"]
        else:
            with pytest.raises(Stopped):
                engine.context(rig.local("context"), "zyzzyva", clock=lambda: NOW)
    assert holders(store.folder / "packs", TEXT)
    source = first if stop_after is None else recorded[-1]
    assert source in (first, second)
    delete(rig, source)
    assert holders(store.folder / "packs", TEXT) == []
    assert rig.items("zyzzyva")  # control: the other registration is still usable


def test_s12b_6_deletion_removes_job_unread_names(tmp_path, monkeypatch):
    rig, folder, source, store = project(tmp_path, monkeypatch)
    (folder / "ledger.md").write_text("# Changed since indexing\n", encoding="utf-8")

    def unavailable(*args, **kwargs):
        raise elastic.ElasticError(elastic.UNREACHABLE, "synthetic server unavailable")

    monkeypatch.setattr(writer, "pin", unavailable)
    job = _jobs.start(rig.binding, source, ["elastic_managed"], wait=True,
                      gate=lambda action: {"kind": "action_gate", "decision": "allow"})
    assert [entry.relative for entry in job.unread] == ["ledger.md"]
    assert holders(store.folder, NAME)
    delete(rig, source)
    assert holders(rig.home / "knowledge", NAME) == []


@pytest.mark.parametrize("stop", [None, "revoke", "delete"])
def test_s12b_9_refresh_rechecks_before_each_index_read(tmp_path, monkeypatch, stop):
    rig, folder, source, store = project(tmp_path, monkeypatch, retention="audit")
    (folder / "ledger.md").write_text("# Zyzzyva\n\nThe zyzzyva reserve is 41.\n", encoding="utf-8")
    opened = []
    real = _refresh.read_file

    def checkpoint(name):
        if name == "refresh:tombstoned":
            if stop == "revoke":
                engine.revoke(rig.local("revoke"), source)
            elif stop == "delete":
                delete(rig, source)

    def read(path, *args, **kwargs):
        opened.append(path.name)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    monkeypatch.setattr(_refresh, "read_file", read)
    done = engine.refresh(rig.local("refresh"), clock=lambda: NOW)
    if stop is None:
        assert done["state"] == "published" and opened == ["ledger.md"] and rig.items("41")
    else:
        assert opened == [] and not rig.items("41")
        if stop == "delete":
            assert holders(store.folder, TEXT, NAME) == []


@pytest.mark.parametrize("stop_at", [None, "walk", "index", "publish"])
def test_s12b_9_refresh_stop_between_reads_and_before_publication(tmp_path, monkeypatch, stop_at):
    rig, folder, source, store = project(tmp_path, monkeypatch, retention="audit", files={
        "a.md": "# First\n\nThe old first reserve is 40.\n",
        "b.md": "# Second\n\nThe old second reserve is 50.\n"})
    for name in ("a.md", "b.md"):
        (folder / name).write_text(f"# Zyzzyva\n\nThe zyzzyva replacement for {name}.\n", encoding="utf-8")
    opened = {"walk": [], "index": []}
    readers = {"walk": _walk.read_file, "index": _refresh.read_file}

    def reader(phase):
        def read(path, *args, **kwargs):
            data = readers[phase](path, *args, **kwargs)
            opened[phase].append(path.name)
            if stop_at == phase and len(opened[phase]) == 1:
                engine.revoke(rig.local("revoke"), source)
            return data
        return read

    def checkpoint(name):
        if stop_at == "publish" and name == "refresh:read_back":
            engine.revoke(rig.local("revoke"), source)

    monkeypatch.setattr(_walk, "read_file", reader("walk"))
    monkeypatch.setattr(_refresh, "read_file", reader("index"))
    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    try:
        done = engine.refresh(rig.local("refresh"), clock=lambda: NOW)
    except Refused as exc:
        assert stop_at is not None and exc.code == _refresh.REFRESH_FAILED
        done = {"state": "unavailable"}
    if stop_at is None:
        assert done["state"] == "published" and opened == {"walk": ["a.md", "b.md"], "index": ["a.md", "b.md"]}
        assert rig.items("zyzzyva")
    else:
        assert done["state"] != "published" and store.published().number == 1
        if stop_at == "walk":
            assert opened == {"walk": ["a.md"], "index": []}
        elif stop_at == "index":
            assert opened["index"] == ["a.md"]
        assert not holders(store.folder, b"zyzzyva replacement")


@pytest.mark.parametrize("stop", [None, "between_files", "before_keep", "expired"])
def test_s12b_10_s12c_8_graph_checks_each_read_and_storage(tmp_path, monkeypatch, stop):
    rig, _, source, store = project(tmp_path, monkeypatch, expires_days=1, files={
        "a.md": "# Zyzzyva alpha\n\nThe reserve is 40.\n",
        "b.md": "# Zyzzyva beta\n\nThe vote passed.\n"})
    real = engine._reread
    opened = []

    def reread(*args):
        result = real(*args)
        opened.append(args[-1].relative)
        if (stop == "between_files" and len(opened) == 1) or (stop == "before_keep" and len(opened) == 2):
            engine.revoke(rig.local("revoke"), source)
        return result

    monkeypatch.setattr(engine, "_reread", reread)
    generation = store.published().number
    _graph.build(store, generation, clock=lambda: NOW + timedelta(days=2 if stop == "expired" else 0))
    nodes, edges = store.graph(generation)
    nodes = nodes or []  # ADAPTED: graph() represents a graph without nodes as None.
    if stop is None:
        assert opened == ["a.md", "b.md"] and nodes and edges
    else:
        assert nodes == [] and edges == []
        assert opened == {"between_files": ["a.md"], "before_keep": ["a.md", "b.md"], "expired": []}[stop]


@pytest.mark.parametrize("query,changed", [("zyzzyva", False), ("unmatchedxylophonist", False), ("zyzzyva", True)])
def test_s12b_11_empty_search_discloses_counts_and_denials(tmp_path, monkeypatch, query, changed):
    from g6.mcp import build_server

    rig, folder, source, _ = project(tmp_path, monkeypatch)
    scope = grant(source)
    if changed:
        (folder / "ledger.md").write_text("# Rewritten\n", encoding="utf-8")
    serve(rig, monkeypatch)

    async def run():
        async with Client(build_server(), client_info=Implementation(name="claude-code", version="test")) as client:
            return (await client.call_tool("g6_knowledge_search", {"query": query}, raise_on_error=False)).data

    result = asyncio.run(run())["result"]
    if query == "zyzzyva" and not changed:
        assert result["payload"]["items"]
    else:
        assert result["payload"]["items"] == [] and result["backends"][0]["searched"] == 1
        if changed:
            assert result["denied"][0]["why"] == "changed"
    assert any(s["source"] == scope for row in cloud.disclosures() for s in row["sources"])


def test_s12c_10_authority_belongs_to_one_passage(tmp_path, monkeypatch):
    rig, _, _, store = project(tmp_path, monkeypatch, files={
        "rules.md": "parse_limit convention applies to an empty value. " * 500})
    record = {"function": "pkg.parse_limit", "args": [""], "cited": "parse_limit convention",
              "outcomes": {"A": {"returns": 0}, "B": {"raises": "ValueError"}}}
    found = _support.support_for(rig.local(), record, top_k=20, clock=lambda: NOW)
    assert len(found) >= 2 and len({s.byte_match.reread_sha256 for s in found}) == 1
    assert all(s.authority == "none" for s in found)
    one = found[0]
    made = _support.NormativeGrant(
        id="ng-one-passage", registration_id=one.registration_id, repository=rig.binding.project,
        source_version=one.byte_match.reread_sha256, scenario_sha256=_support.scenario_sha256(record),
        scope="this scenario", granted_at=NOW.isoformat(), attribution_sha256="a" * 64,
        passage_id=one.passage_id, outcome="A")
    store.grant_normative(made.id, made.model_dump_json(), one.registration_id)
    # ADAPTED: a live grant needs the dependency record normally written by designate().
    store.depend(Dependent(kind="normative_grant", ident=made.id, registration_id=one.registration_id,
                           passage_ids=(one.passage_id,), generation=store.published().number))
    again = _support.support_for(rig.local(), record, top_k=20, clock=lambda: NOW)
    assert [(s.passage_id, s.grant_id) for s in again if s.authority == "normative"] == [(one.passage_id, made.id)]
    others = [s for s in again if s.passage_id != one.passage_id]
    assert others and all(not s.grant_id and not s.outcome for s in others)
    assert _support.may_suppress(others)[0] is False


@pytest.mark.parametrize("shared", [False, True])
@pytest.mark.parametrize("raw", [False, True])
def test_ungranted_fetch_does_not_confirm_a_passage_id(tmp_path, monkeypatch, shared, raw):
    rig, _, source, _ = project(tmp_path, monkeypatch)
    passage = rig.items("zyzzyva")[0]["passage_id"]
    if shared:
        grant(source)
    found, refs = engine.fetch(rig.to(PROVIDER, "fetch"), passage, raw=raw, clock=lambda: NOW)
    if shared:
        assert found["passage"]["passage_id"] == passage and refs
        assert found["passage"]["source"] == source
        assert ("text" in found["passage"]) is raw
    else:
        assert refs == () and found == {"passage": None, "withheld": [], "denied": [
            {"passage_id": passage, "registration_id": "", "why": "unknown"}]}
        guessed, guessed_refs = engine.fetch(rig.to(PROVIDER, "fetch"), "f" * 64, raw=raw, clock=lambda: NOW)
        assert guessed_refs == () and guessed == {**found, "denied": [
            {**found["denied"][0], "passage_id": "f" * 64}]}


@pytest.mark.parametrize("hidden", [None, "revoked", "ungranted"])
def test_s12a_8_hidden_sources_do_not_fill_the_window(tmp_path, monkeypatch, hidden):
    rig, _, large, _ = project(tmp_path, monkeypatch, files={
        f"draft{n}.md": "marimba marimba marimba\n" for n in range(6)})
    other = rig.project / "small"
    other.mkdir()
    (other / "decision.md").write_text("The marimba vote stands. " + "other words " * 150, encoding="utf-8")
    small = rig.add(str(other), clock=lambda: NOW)["source"]
    if hidden == "revoked":
        engine.revoke(rig.local("revoke"), large)
    elif hidden == "ungranted":
        grant(small)
    acc = rig.to(PROVIDER) if hidden == "ungranted" else rig.local()
    found, _ = engine.search(acc, SearchRequest(query="marimba", top_k=1), clock=lambda: NOW)
    assert [item["source"] for item in found.payload["items"]] == [large if hidden is None else small]


@pytest.mark.parametrize("changed", [False, True])
def test_s12b_12_changed_candidates_do_not_hide_intact_match(tmp_path, monkeypatch, changed):
    files = {f"draft{n}.md": "marimba marimba marimba\n" for n in range(5)}
    files["decision.md"] = "The marimba vote stands. " + "other words " * 150
    rig, folder, _, _ = project(tmp_path, monkeypatch, files=files)
    assert len(rig.items("marimba", top_k=20)) == 6
    if changed:
        for n in range(5):
            (folder / f"draft{n}.md").write_text("Rewritten\n", encoding="utf-8")
    for _ in range(2):
        found = rig.items("marimba", top_k=1)
        assert len(found) == 1
        assert (found[0]["path"] == "decision.md") is changed


@pytest.mark.parametrize("retention", ["none", "audit"])
def test_s12a_10_refused_commit_removes_staging_and_audit_copies(tmp_path, monkeypatch, retention):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "notes"
    folder.mkdir()
    for name in ("a.md", "z.md"):
        (folder / name).write_text("# Zyzzyva\n\nThe zyzzyva reserve is 40.\n", encoding="utf-8")
    shown = engine.preview(rig.binding, str(folder), retention=retention)
    real = engine.read_file
    opened = []

    def read(path, *args, **kwargs):
        data = real(path, *args, **kwargs)
        if not opened:
            (folder / "z.md").write_text("Changed during commit\n", encoding="utf-8")
        opened.append(path.name)
        return data

    with monkeypatch.context() as patch:
        patch.setattr(engine, "read_file", read)
        with pytest.raises(Refused) as refused:
            engine.commit(rig.binding, shown, "Person")
    assert refused.value.code == engine.PREVIEW_CHANGED
    store = ProjectStore(rig.binding)
    assert store.published() is None and not holders(store.folder, TEXT)
    assert not Path(shown.listing_path).exists()
    accepted = engine.preview(rig.binding, str(folder), retention=retention)
    assert engine.commit(rig.binding, accepted, "Person")["state"] == "active"  # control


@pytest.mark.parametrize("fail", [False, True])
def test_s12b_7_failed_refresh_removes_only_its_new_audit_copies(tmp_path, monkeypatch, fail):
    rig, folder, _, store = project(tmp_path, monkeypatch, retention="audit", files={
        "a.md": "The first reserve is 40.\n", "b.md": "The second reserve is 50.\n"})
    retained = store.folder / "retained"
    before = {p.name: p.read_bytes() for p in retained.glob("*")}
    (folder / "a.md").write_text("The zyzzyva reserve is 41.\n", encoding="utf-8")
    (folder / "b.md").write_text("The new second reserve is 51.\n", encoding="utf-8")

    def checkpoint(name):
        if fail and name == "refresh:pending":
            (folder / "b.md").write_text("Changed again\n", encoding="utf-8")

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    done = engine.refresh(rig.local("refresh"), clock=lambda: NOW)
    after = {p.name: p.read_bytes() for p in retained.glob("*")}
    if fail:
        assert done["state"] == "unavailable" and after == before
        assert not store.index_path("sqlite", 2).exists()
    else:
        assert done["state"] == "published" and any(TEXT in data for data in after.values())


@pytest.mark.parametrize("held", [False, True])
def test_s12b_7_refused_listing_uses_durable_removal(tmp_path, monkeypatch, held):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "notes"
    folder.mkdir()
    (folder / "ledger.md").write_text("# Zyzzyva\n", encoding="utf-8")
    shown = engine.preview(rig.binding, str(folder))
    listing = Path(shown.listing_path)
    (folder / "late.md").write_text("# Late\n", encoding="utf-8")
    real = Path.unlink

    def unlink(path, *args, **kwargs):
        if held and path == listing:
            raise PermissionError("synthetic open listing")
        return real(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", unlink)
        with pytest.raises(Refused) as refused:
            engine.commit(rig.binding, shown, "Person")
    assert refused.value.code == engine.PREVIEW_CHANGED
    store = ProjectStore(rig.binding)
    if held:
        assert listing.exists() and any(listing.name in key for key in store.pending_removals())
        assert store.retry_removals() == []
    assert not listing.exists()


@pytest.mark.parametrize("publications", [0, KEPT_GENERATIONS])
def test_s12a_11_snapshot_rebuilds_exactly_after_membership_pruning(tmp_path, monkeypatch, publications):
    rig, _, _, store = project(tmp_path, monkeypatch, retention="audit", files={
        "page.html": "<html><body><h1>Zyzzyva</h1><p>The <b>zyzzyva</b> convention applies.</p></body></html>"})
    found = rig.search("zyzzyva convention")
    assert found.snapshot and found.payload["items"] and "<b>" not in found.payload["items"][0]["view"]["text"]
    for number in range(publications):
        other = rig.project / f"other{number}"
        other.mkdir()
        (other / "note.md").write_text("# unrelated\n", encoding="utf-8")
        rig.add(str(other), clock=lambda: NOW)
    assert store.invalidated("snapshot", found.snapshot, at=NOW) == []
    rebuilt = _snapshots.reconstruct(rig.local("fetch"), found.snapshot, clock=lambda: NOW)
    assert rebuilt["state"] == "reconstructed" and rebuilt["exact"] is True
    assert [item["view_text"] for item in rebuilt["items"]] == [item["view"]["text"] for item in found.payload["items"]]


# CER-1..CER-4: maintained versions of the review schedules, with paired controls.
def _cer_refresh_or_refusal(rig, acc=None):
    try:
        return engine.refresh(acc or rig.local("refresh"), clock=lambda: NOW)
    except Refused as exc:
        assert exc.code == _refresh.REFRESH_FAILED
        return {"state": "unavailable", "sources": []}


@pytest.mark.parametrize("stop_at", ["none", "read_back", "publish"])
def test_cer1_c1_publication_transaction(tmp_path, monkeypatch, stop_at):
    rig, folder, source, store = project(tmp_path, monkeypatch, retention="audit")
    previous = store.published().number
    old_index = store.index_path("sqlite", previous).read_bytes()
    old_copies = {p.name: p.read_bytes() for p in (store.folder / "retained").glob("*")}
    (folder / "ledger.md").write_text("# Zyzzyva\n\nThe replacement reserve is 41.\n", encoding="utf-8")
    real_publish = ProjectStore.publish
    stopped = []

    def revoke():
        engine.revoke(rig.local("revoke"), source)
        stopped.append(True)
        assert store.registration(source).state == "revoked"

    def checkpoint(name):
        if stop_at == "read_back" and name == "refresh:read_back":
            revoke()

    def publish(self, *args, **kwargs):
        if stop_at == "publish":
            # A concurrent revoker commits after _stopped returns, before
            # publish enters its own BEGIN IMMEDIATE. No lock is held here.
            revoke()
        return real_publish(self, *args, **kwargs)

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    monkeypatch.setattr(ProjectStore, "publish", publish)
    done = _cer_refresh_or_refusal(rig)
    assert store.index_path("sqlite", previous).read_bytes() == old_index
    if stop_at == "none":
        assert done["state"] == "published" and store.published().number > previous
        assert rig.items("replacement")
    else:
        assert stopped == [True]
        assert done["state"] != "published", "a revoked registration was published after the final guard"
        assert store.published().number == previous
        assert {p.name: p.read_bytes() for p in (store.folder / "retained").glob("*")} == old_copies
        assert not store.index_path("sqlite", previous + 1).exists()


@pytest.mark.parametrize("stop", [False, True])
def test_cer1_c4_reread_stops_writes(tmp_path, monkeypatch, stop):
    rig, folder, source, store = project(tmp_path, monkeypatch, retention="audit")
    previous = store.published().number
    (folder / "ledger.md").write_text("# Zyzzyva\n\nThe replacement reserve is 41.\n", encoding="utf-8")
    real_read = _refresh.read_file
    real_add, real_retain, real_receipt = ScopedLexical.add, ProjectStore.retain, ProjectStore.receipt
    phase = {"after_read": False, "revoked": False}
    writes = []

    def read(*args, **kwargs):
        data = real_read(*args, **kwargs)
        phase["after_read"] = True
        if stop:
            engine.revoke(rig.local("revoke"), source)
            phase["revoked"] = True
        return data

    def add(self, *args, **kwargs):
        if phase["after_read"]:
            writes.append(("index.add", phase["revoked"]))
        return real_add(self, *args, **kwargs)

    def retain(self, *args, **kwargs):
        if phase["after_read"]:
            writes.append(("audit.retain", phase["revoked"]))
        return real_retain(self, *args, **kwargs)

    def receipt(self, item):
        if phase["after_read"] and item.action == "add":
            writes.append(("receipt.add", phase["revoked"]))
        return real_receipt(self, item)

    monkeypatch.setattr(_refresh, "read_file", read)
    monkeypatch.setattr(ScopedLexical, "add", add)
    monkeypatch.setattr(ProjectStore, "retain", retain)
    monkeypatch.setattr(ProjectStore, "receipt", receipt)
    done = _cer_refresh_or_refusal(rig)
    assert phase["after_read"]
    if stop:
        assert done["state"] != "published" and store.published().number == previous
        assert writes == [], f"source-derived writes after revoke returned: {writes}"
    else:
        assert done["state"] == "published"
        assert {op for op, revoked in writes if not revoked} == {"index.add", "audit.retain", "receipt.add"}


@pytest.mark.parametrize("stop", [False, True])
def test_cer1_c5_unchanged_stops_recording(tmp_path, monkeypatch, stop):
    rig, folder, source, store = project(tmp_path, monkeypatch)
    # An addition needs a new preview; it does not trigger staging. Its name
    # nevertheless goes in the summary returned by an unchanged refresh.
    name = "new-private-file.md"
    (folder / name).write_text("# New private file\n", encoding="utf-8")
    before = len(store.rereads(source))

    def checkpoint(point):
        if stop and point == "refresh:tombstoned":
            engine.revoke(rig.local("revoke"), source)

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    done = _cer_refresh_or_refusal(rig)
    if stop:
        assert store.registration(source).state == "revoked"
        assert len(store.rereads(source)) == before, "unchanged fast path records a receipt after revocation"
        assert done["state"] != "unchanged" and done.get("sources", []) == []
    else:
        assert done["state"] == "unchanged" and len(store.rereads(source)) == before + 1
        assert name in str(done["sources"])


@pytest.mark.parametrize("stop", [False, True])
def test_cer1_c2_refresh_sharing_withdrawal(tmp_path, monkeypatch, stop):
    rig, folder, source, store = project(tmp_path, monkeypatch)
    scope = grant(source)
    (folder / "ledger.md").write_text("# Zyzzyva\n\nThe replacement reserve is 41.\n", encoding="utf-8")
    opened = []
    real = _refresh.read_file

    def checkpoint(point):
        if stop and point == "refresh:tombstoned":
            cloud.revoke(scope, PROVIDER)
            assert not cloud.is_granted(scope, PROVIDER)

    def read(path, *args, **kwargs):
        opened.append(path.name)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    monkeypatch.setattr(_refresh, "read_file", read)
    done = _cer_refresh_or_refusal(rig, rig.to(PROVIDER, "refresh"))
    if stop:
        assert opened == [], f"refresh read files for a destination whose sharing grant was withdrawn: {opened}"
        assert done["state"] != "published"
    else:
        assert done["state"] == "published" and opened == ["ledger.md"]


@pytest.mark.parametrize("stop_at", ["none", "last_read", "put_graph"])
def test_cer1_c6_graph_transaction(tmp_path, monkeypatch, stop_at):
    rig, _, source, store = project(tmp_path, monkeypatch)
    real_read, real_put = engine._reread, ProjectStore.put_graph
    stopped = []

    def revoke():
        engine.revoke(rig.local("revoke"), source)
        stopped.append(True)

    def reread(*args, **kwargs):
        result = real_read(*args, **kwargs)
        if stop_at == "last_read":
            revoke()
        return result

    def put(self, *args, **kwargs):
        if stop_at == "put_graph":
            # The same unlocked interval as publish: between the last source
            # check and acquisition of the registry write transaction.
            revoke()
        return real_put(self, *args, **kwargs)

    monkeypatch.setattr(engine, "_reread", reread)
    monkeypatch.setattr(ProjectStore, "put_graph", put)
    generation = store.published().number
    _graph.build(store, generation, clock=lambda: NOW)
    nodes, edges = store.graph(generation)
    if stop_at == "none":
        assert nodes and edges
    else:
        assert stopped == [True]
        assert not nodes and not edges, "revoked source nodes/edges were stored after the final check"


@pytest.mark.parametrize("operation", ["fetch", "search", "graph", "support"])
@pytest.mark.parametrize("stop", [False, True])
def test_cer3_c8_late_sharing_withdrawal(tmp_path, monkeypatch, operation, stop):
    rig, _, source, store = project(tmp_path, monkeypatch)
    passage = rig.items("zyzzyva")[0]["passage_id"]
    scope = grant(source)
    if operation == "graph":
        _graph.build(store, store.published().number, clock=lambda: NOW)
    stopped = []

    def revoke():
        if stop and not stopped:
            cloud.revoke(scope, PROVIDER)
            assert not cloud.is_granted(scope, PROVIDER)
            stopped.append(True)

    def checkpoint(point):
        if point in {"fetch:checked", "search:checked"}:
            revoke()

    real_read = engine._reread

    def reread(*args, **kwargs):
        result = real_read(*args, **kwargs)
        if operation == "graph":
            revoke()
        return result

    monkeypatch.setattr(engine, "checkpoint", checkpoint)
    monkeypatch.setattr(engine, "_reread", reread)
    if operation == "fetch":
        found, refs = engine.fetch(rig.to(PROVIDER, "fetch"), passage, raw=True, clock=lambda: NOW)
        visible = found["passage"]
        if stop:
            guessed, guessed_refs = engine.fetch(rig.to(PROVIDER, "fetch"), "f" * 64, raw=True, clock=lambda: NOW)
            assert found == {**guessed, "denied": [{**guessed["denied"][0], "passage_id": passage}]}
            assert refs == guessed_refs == ()
    elif operation == "search":
        found, refs = engine.search(rig.to(PROVIDER), SearchRequest(query="zyzzyva"), clock=lambda: NOW)
        visible = found.payload["items"]
    elif operation == "graph":
        found, refs = _graph.traverse(rig.to(PROVIDER, "traverse"), "ledger.md", "contains", clock=lambda: NOW)
        visible = found.payload["paths"]
    else:
        visible = _support.support_for(rig.to(PROVIDER), {"function": "zyzzyva", "cited": "zyzzyva"},
                                       clock=lambda: NOW)
    if stop:
        assert stopped == [True]
        assert not visible, f"{operation} returns source content after sharing withdrawal (in-process API)"
    else:
        assert visible


@pytest.mark.parametrize("stop", [False, True])
def test_cer2_c3_empty_search_binding(tmp_path, monkeypatch, stop):
    from g6.mcp import build_server

    rig, _, source, _ = project(tmp_path, monkeypatch)
    scope = grant(source)
    serve(rig, monkeypatch)
    real = engine.search
    observed = []

    def search(*args, **kwargs):
        response, refs = real(*args, **kwargs)
        assert response.payload["items"] == [] and refs == ()
        assert response.backends[0].searched == 1
        if stop:
            cloud.revoke(scope, PROVIDER)
            assert not cloud.is_granted(scope, PROVIDER)
        observed.append(True)
        return response, refs

    monkeypatch.setattr(engine, "search", search)

    async def run():
        async with Client(build_server(), client_info=Implementation(name="claude-code", version="test")) as client:
            return (await client.call_tool("g6_knowledge_search", {"query": "unmatchedxylophonist"},
                                           raise_on_error=False)).data

    reply = asyncio.run(run())
    assert observed == [True]
    if stop:
        assert reply.get("ok") is not True, "CER-2 requires refusal with the original source binding retained"
    else:
        assert reply["ok"] and reply["result"]["backends"][0]["searched"] == 1
        assert any(s["source"] == scope for row in cloud.disclosures() for s in row["sources"])


@pytest.mark.parametrize("shared", [False, True])
def test_cer3_registration_metadata_control(tmp_path, monkeypatch, shared):
    # This records the explicit existing metadata policy. Registration ids in
    # withheld/source lists are not a confirmation of a guessed file/passage.
    rig, _, source, _ = project(tmp_path, monkeypatch)
    if shared:
        grant(source)
    rows = engine.sources(rig.to(PROVIDER, "list"), clock=lambda: NOW)
    assert rows[0]["source"] == source
    found, _ = engine.search(rig.to(PROVIDER), SearchRequest(query="zyzzyva"), clock=lambda: NOW)
    if shared:
        assert "ledger.md" in found.model_dump_json() and rows[0]["label"]
    else:
        assert found.payload["items"] == [] and found.withheld[0]["source"] == source
        assert "label" not in rows[0] and "ledger.md" not in json.dumps(rows)


@pytest.mark.parametrize("changed_count", [0, 5, engine.ROUNDS * engine.OVERSAMPLE + 1])
@pytest.mark.parametrize("top_k", [1, 20])
def test_cer4_c7_search_beyond_round_budget(tmp_path, monkeypatch, changed_count, top_k):
    files = {f"draft{n:03}.md": "marimba marimba marimba\n" for n in range(changed_count)}
    files["decision.md"] = "The marimba vote stands. " + "other words " * 150
    rig, folder, _, _ = project(tmp_path, monkeypatch, files=files)
    initial = rig.items("marimba", top_k=20)
    assert len(initial) == changed_count + 1 and initial[-1]["path"] == "decision.md"
    for n in range(changed_count):
        (folder / f"draft{n:03}.md").write_text("Rewritten\n", encoding="utf-8")
    first = rig.search("marimba", top_k=top_k)
    again = rig.search("marimba", top_k=top_k)
    paths = [[item["path"] for item in result.payload["items"]] for result in (first, again)]
    assert paths == [["decision.md"], ["decision.md"]], (
        f"{changed_count} changed files, k={top_k}: paths={paths}; "
        f"first backends={[(b.state, b.searched) for b in first.backends]}")
