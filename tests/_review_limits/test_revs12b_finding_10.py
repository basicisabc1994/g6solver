# SPDX-License-Identifier: Apache-2.0
"""Review revs12b, finding 10 (finding 4 of review revs12a, in the code that followed the repair): the graph builder
opens and reads the files of a source past its expiry, and keeps their headings in the registry.

The repair's root (b) says ``may_use(registration, at)`` is the one answer, and that "use, invalidated, the scope,
refresh, the source list, snapshots, jobs and the graph all ask it". ``_graph.build`` asks ``is_kept`` instead (the
predicate for what an index holds, which has no time), takes no clock, and re-reads every member of every kept
registration. The inventory that holds readers to the time looks only at functions that build a model-bound view;
a function that opens a source file is not in it.

Correct behaviour (the repair's own for finding 4: "past its expiry a source is not re-read, not re-indexed"): no
file of an expired source is opened, and nothing new is recorded from it."""
from __future__ import annotations

from datetime import timedelta

from g6.knowledge import _engine as engine
from g6.knowledge import _graph, _refresh, _walk
from g6.knowledge._registry import ProjectStore
from tests.knowledge.corpus.rig import NOW, make


def _project(tmp_path, monkeypatch, **settings):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "private"
    folder.mkdir()
    (folder / "okapi-ledger.md").write_text("# Ledger\n\n## The zyzzyva reserve\n\nIt is 40.\n", encoding="utf-8")
    source = rig.add(str(folder), **settings)["source"]
    return rig, source, ProjectStore(rig.binding)


def _opened(monkeypatch):
    opened = []
    real = _walk.read_file
    for module in (engine, _refresh, _walk):           # every name a reader of source files is called by
        monkeypatch.setattr(module, "read_file", lambda path, *a, **k: (opened.append(path.name), real(path, *a, **k))[1])
    return opened


def test_control_the_graph_of_a_usable_source_is_built_from_its_files(tmp_path, monkeypatch):
    rig, source, store = _project(tmp_path, monkeypatch)
    opened = _opened(monkeypatch)
    report = _graph.build(store, store.published().number)
    nodes, _ = store.graph(store.published().number)
    assert opened == ["okapi-ledger.md"] and report and any("zyzzyva" in body for body in nodes)


def test_control_a_refresh_does_not_open_an_expired_source(tmp_path, monkeypatch):
    rig, source, store = _project(tmp_path, monkeypatch, expires_days=1, clock=lambda: NOW - timedelta(days=30))
    opened = _opened(monkeypatch)
    done = engine.refresh(rig.local("refresh"), clock=lambda: NOW)
    assert done["sources"] == [] and opened == []


def test_the_graph_builder_does_not_open_the_files_of_a_source_past_its_expiry(tmp_path, monkeypatch):
    rig, source, store = _project(tmp_path, monkeypatch, expires_days=1, clock=lambda: NOW - timedelta(days=30))
    row, = engine.sources(rig.local("list"))                 # the real clock: the source expired in October 2026
    assert row["usable"] is False and row["why_not"] == "expired", "control: the source is past its expiry now"
    opened = _opened(monkeypatch)
    _graph.build(store, store.published().number)
    nodes, _ = store.graph(store.published().number)
    kept = [body for body in (nodes or []) if "zyzzyva" in body]
    assert opened == [] and kept == [], (
        f"past the source's expiry the graph builder opened {opened} and recorded {len(kept)} node(s) holding "
        "its heading text")
