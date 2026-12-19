# SPDX-License-Identifier: Apache-2.0
"""Review revs12b, finding 9: a refresh asks "may this source be used" once, when it starts, and then reads,
indexes and retains the source's files without asking again.

``_refresh.refresh`` computes the scope with one reading of the clock; ``_stage_and_publish`` then re-reads each
changed file, adds its passages to the staged index, writes an audit copy and publishes, for the registrations of
that first reading. A search asks ``use`` three times; a refresh asks once. So:

* a source revoked while the refresh runs is opened and indexed after its revocation;
* a source whose complete deletion finished while the refresh runs (the person has the receipt: ``audit_copies:
  removed``) gets its changed file read again, indexed into a new published generation, listed in the registry by
  name and kept as a new audit copy: data on disk after the receipt, with nothing pending.

Correct behaviour (root (b): every reader asks the one predicate with the time of use; root (c): no state in which
a receipt exists and data remains): a file is not opened for a source that may no longer be used at that moment,
and after a removal receipt no file under G6's home holds the source's text or names.

The other call is run at ``engine.checkpoint("refresh:tombstoned")``, between the refresh's check and its reads."""
from __future__ import annotations

from g6.knowledge import _engine as engine
from g6.knowledge import _refresh
from g6.knowledge._registry import ProjectStore
from tests.knowledge.corpus.rig import NOW, make


def _project(tmp_path, monkeypatch, retention="none"):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "private"
    folder.mkdir()
    (folder / "okapi-ledger.md").write_text("# Ledger\n\nThe first reserve is 40.\n", encoding="utf-8")
    source = rig.add(str(folder), retention=retention)["source"]
    (folder / "okapi-ledger.md").write_text("# Ledger\n\nThe zyzzyva reserve is 41.\n", encoding="utf-8")
    return rig, source


def holders(rig, *marks):
    return sorted(p.relative_to(rig.home).as_posix() for p in (rig.home / "knowledge").rglob("*")
                  if p.is_file() and any(mark in p.read_bytes() for mark in marks))


def _refresh_with(rig, monkeypatch, meanwhile):
    """Run a refresh; ``meanwhile`` runs once between its scope check and its reads. Returns the reply and the
    files the refresh opened after that point."""
    opened, state = [], {"ran": False}
    real = _refresh.read_file

    def hook(name):
        if name == "refresh:tombstoned" and not state["ran"]:
            state["ran"] = True
            meanwhile()

    monkeypatch.setattr(engine, "checkpoint", hook)
    monkeypatch.setattr(_refresh, "read_file", lambda path, *a, **k: (opened.append(path.name), real(path, *a, **k))[1])
    done = engine.refresh(rig.local("refresh"), clock=lambda: NOW)
    monkeypatch.setattr(engine, "checkpoint", lambda name: None)
    monkeypatch.setattr(_refresh, "read_file", real)
    assert state["ran"], "control: the other call ran inside the refresh"
    return done, opened


def test_control_an_undisturbed_refresh_reads_the_changed_file_and_serves_it(tmp_path, monkeypatch):
    rig, source = _project(tmp_path, monkeypatch)
    done, opened = _refresh_with(rig, monkeypatch, lambda: None)
    assert done["state"] == "published" and opened == ["okapi-ledger.md"] and rig.items("zyzzyva")


def test_control_a_source_revoked_before_the_refresh_is_not_opened(tmp_path, monkeypatch):
    rig, source = _project(tmp_path, monkeypatch)
    engine.revoke(rig.local("revoke"), source)
    done, opened = _refresh_with(rig, monkeypatch, lambda: None)
    assert opened == [] and done["sources"] == [] and holders(rig, b"zyzzyva") == []


def test_a_source_revoked_while_the_refresh_runs_is_not_opened_afterwards(tmp_path, monkeypatch):
    rig, source = _project(tmp_path, monkeypatch)
    done, opened = _refresh_with(rig, monkeypatch, lambda: engine.revoke(rig.local("revoke"), source))
    assert rig.items("zyzzyva") == [], "control: the revoked source is not served"
    assert opened == [] and holders(rig, b"zyzzyva") == [], (
        f"after the revocation the refresh opened {opened} of the revoked source and wrote its new text to "
        f"{holders(rig, b'zyzzyva')} (reply state: {done['state']})")


def test_a_source_deleted_completely_while_the_refresh_runs_leaves_nothing_after_its_receipt(tmp_path, monkeypatch):
    rig, source = _project(tmp_path, monkeypatch, retention="audit")
    receipt = {}

    def delete():
        receipt.update(engine.delete(rig.local("delete"), source, complete=True, attribution="Person"))
        assert holders(rig, b"zyzzyva", b"first reserve", b"okapi-ledger") == [], "control: the deletion removed all"

    done, opened = _refresh_with(rig, monkeypatch, delete)
    assert receipt.get("audit_copies") == "removed", "control: the person holds the removal receipt"
    left = holders(rig, b"zyzzyva", b"okapi-ledger")
    assert opened == [] and left == [], (
        f"after the removal receipt the refresh opened {opened} of the deleted source and these files under G6's "
        f"home hold its text or file name: {left} (reply state: {done['state']}; pending removals: "
        f"{ProjectStore(rig.binding).pending_removals()})")
