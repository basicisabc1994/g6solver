# SPDX-License-Identifier: Apache-2.0
"""Review revs12a: probes that are expected to pass (controls for the review's own fixtures and walks of claims that
held). A probe that fails here is a finding the reviewer did not expect."""
from __future__ import annotations

import json
import os

import pytest

from g6.core import cloud_consent as cloud
from g6.knowledge import _engine as engine
from g6.knowledge._envelope import SearchRequest
from g6.knowledge._registry import ProjectStore
from g6.knowledge._scope import ScopeDenied, consent_scope
from tests.knowledge.corpus import SECRET, SUBJECTS
from tests.knowledge.corpus.rig import NOW, link_out, make

CLAUDE = "anthropic:claude_code"
DOCS = SUBJECTS[0]


def _everything_under(home) -> dict[str, bytes]:
    return {p.relative_to(home).as_posix(): p.read_bytes() for p in home.rglob("*") if p.is_file()}


def test_probe_a_complete_deletion_after_search_refresh_and_snapshots_leaves_no_text_and_no_file_name(tmp_path,
                                                                                                    monkeypatch):
    """Two sources, one retaining audit copies; searches (snapshots, one mixing both sources), an observed change, a
    refresh, then the complete deletion: no file under G6's home holds the deleted source's text, its planted secret,
    or one of its file names."""
    rig = make(tmp_path, monkeypatch)
    source = rig.add(retention="audit")["source"]
    more = rig.project / "more"
    more.mkdir()
    (more / "extra.md").write_text(f"# The pangolin decision\n\nThe pangolin and the {DOCS} note.\n", encoding="utf-8")
    rig.add(str(more), retention="audit")
    assert rig.search(f"{DOCS} zebrafish pangolin", top_k=20).snapshot
    target = rig.folder / "docs" / f"{DOCS}.md"
    target.write_text(f"# The {DOCS} decision\n\nThe {DOCS} rewrite mentions capybara once.\n", encoding="utf-8")
    assert {d.why for d in rig.search(DOCS).denied} == {"changed"}
    assert engine.refresh(rig.local("refresh"))["state"] == "published"
    assert rig.search("capybara").snapshot
    done = engine.delete(rig.local("delete"), source, complete=True, attribution="Person")
    assert done["state"] == "deleted" and done["audit_copies"] == "removed"
    held = _everything_under(rig.home)
    for marker in (f"The {DOCS} convention must be followed".encode(), b"capybara once", SECRET.encode(),
                   f"{DOCS}.md".encode(), b"deploy-notes"):
        assert [name for name, data in held.items() if marker in data] == [], marker
    served = [i["passage_id"] for i in rig.items("pangolin")]                 # the other source is still served
    assert served and [i["passage_id"] for i in rig.items(DOCS, top_k=20)] == served


def test_probe_a_fetch_by_an_ungranted_provider_names_only_the_source_and_the_provider(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch)
    source = rig.add()["source"]
    passage = rig.items(DOCS)[0]["passage_id"]
    found, sources = engine.fetch(rig.to(CLAUDE, "fetch"), passage, raw=True, clock=lambda: NOW)
    # LEAD NOTE 2026-12-02 (ruling CE-1): the specification (using-g6 references/context.md) and the s12b#3 repair
    # answer an id of a source not shared with this provider as `unknown`, exactly like an id that does not exist,
    # because naming the source would confirm a guessed file. The probe now asserts that reply: nothing names the
    # source, and the reply equals a nonexistent id's reply but for the id itself.
    guessed, guessed_sources = engine.fetch(rig.to(CLAUDE, "fetch"), "f" * 64, raw=True, clock=lambda: NOW)
    assert sources == () and guessed_sources == () and found["passage"] is None and found["withheld"] == []
    assert [d["why"] for d in found["denied"]] == ["unknown"]
    assert found == {**guessed, "denied": [{**guessed["denied"][0], "passage_id": passage}]}
    assert source not in json.dumps(found)
    assert DOCS not in json.dumps(engine.sources(rig.to(CLAUDE, "list")))


def test_probe_a_granted_search_never_returns_the_planted_secret_or_a_machine_path(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch)
    source = rig.add()["source"]
    scope = consent_scope(source)
    assert cloud._grant(scope, CLAUDE, cloud.preview(scope, CLAUDE)[1], "Person") == "granted"
    response, sources = engine.search(rig.to(CLAUDE), SearchRequest(query="zebrafish deployment", top_k=20),
                                      clock=lambda: NOW)
    text = response.model_dump_json()
    assert response.payload["items"] and sources and SECRET not in text
    assert str(rig.project) not in text and str(rig.home) not in text and str(tmp_path) not in text


def test_probe_paths_that_leave_the_permitted_root_are_refused_before_anything_is_read(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret-notes.md").write_text("# outside\n\nThe pangolin note.\n", encoding="utf-8")
    opened: list[str] = []
    real = os.open

    def recording(path, flags, *args, **kwargs):
        if str(path).startswith(str(outside)):
            opened.append(str(path))
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", recording)
    candidates = [str(outside), str(rig.project / ".." / "outside"), "../outside", str(outside).upper(),
                  str(rig.project) + "\\..\\outside", str(rig.project / "knowledge:stream"), "knowledge::$DATA",
                  "\\\\?\\" + str(outside), "\\\\.\\" + str(outside), "//localhost/c$/", "NUL", "CON", "knowledge/nul.md",
                  str(rig.project / "knowledge" / "aux")]
    if link_out(rig.project / "linked", outside):
        candidates += [str(rig.project / "linked"), "linked"]
    for path in candidates:
        with pytest.raises(ScopeDenied):
            engine.preview(rig.binding, path)
    assert opened == [] and not ProjectStore(rig.binding).path.exists()
