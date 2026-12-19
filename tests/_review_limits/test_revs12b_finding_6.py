# SPDX-License-Identifier: Apache-2.0
"""Review revs12b, finding 6: a complete deletion gives its receipt (``audit_copies: removed``) while files and rows
that hold the source's text or file names are still under G6's home.

The deletion finds what to remove from records (``dependents`` rows for saved contexts, ``retained`` rows for audit
copies, the registration id for registry rows). A holder with no such record is never looked for:

* a saved context is written to ``packs/<id>.json`` before ``store.depend`` records it, once per source in it. A
  process that stops between the write and the record (or between two sources' records) leaves a pack file the
  deletion of that source cannot find;
* an indexing job's record (``jobs``) lists the paths of the source's files that could not be read again, and
  ``ProjectStore.erase`` does not touch that table.

Correct behaviour (root (c) of the repair: "a deletion is a receipt only when every file and row is gone"): after a
receipt that says removed, no file under ``$G6_HOME/knowledge`` holds the source's text or one of its file names.
The holders are found by looking at the bytes of every file, as the author's own inventory does."""
from __future__ import annotations

import pytest

from g6.knowledge import _engine as engine
from g6.knowledge import _jobs
from g6.knowledge._registry import ProjectStore, Refused
from g6.knowledge.ctx_elastic import elastic, writer
from tests.knowledge.corpus.rig import NOW, make

TEXT, NAME = b"zyzzyva", b"okapi-ledger"


class Died(BaseException):
    """The process stopping at a step."""


def _project(tmp_path, monkeypatch, folders=("private",)):
    rig = make(tmp_path, monkeypatch, build=False)
    sources = {}
    for name in folders:
        folder = rig.project / name
        folder.mkdir()
        (folder / "okapi-ledger.md").write_text(f"# Ledger of {name}\n\nThe zyzzyva reserve of {name} is 40.\n",
                                                encoding="utf-8")
        sources[name] = rig.add(str(folder))["source"]
    return rig, sources


def holders(rig, *marks):
    """Every file under G6's knowledge folder whose bytes hold one of ``marks``."""
    return sorted(p.relative_to(rig.home).as_posix() for p in (rig.home / "knowledge").rglob("*")
                  if p.is_file() and any(mark in p.read_bytes() for mark in marks))


def _delete(rig, source):
    try:
        return engine.delete(rig.local("delete"), source, complete=True, attribution="Person")
    except Refused as exc:
        return {"refused": exc.code}


def test_control_an_undisturbed_complete_deletion_leaves_no_holder_of_the_text_or_the_name(tmp_path, monkeypatch):
    rig, sources = _project(tmp_path, monkeypatch)
    pack = engine.context(rig.local("context"), "zyzzyva reserve", clock=lambda: NOW)[0]["pack"]
    assert pack and any("packs/" in h for h in holders(rig, TEXT)) and any("lexical" in h for h in holders(rig, TEXT))
    assert any("registry.db" in h for h in holders(rig, NAME))
    assert _delete(rig, sources["private"])["audit_copies"] == "removed"
    assert holders(rig, TEXT, NAME) == [] and ProjectStore(rig.binding).pending_removals() == []


def test_a_saved_context_whose_record_was_never_written_survives_the_receipt(tmp_path, monkeypatch):
    rig, sources = _project(tmp_path, monkeypatch)
    real = ProjectStore.depend
    monkeypatch.setattr(ProjectStore, "depend", lambda self, dependent: (_ for _ in ()).throw(Died()))
    with pytest.raises(Died):                      # the process stops after the pack file is written
        engine.context(rig.local("context"), "zyzzyva reserve", clock=lambda: NOW)
    monkeypatch.setattr(ProjectStore, "depend", real)
    assert any("packs/" in h for h in holders(rig, TEXT)), "control: the saved context is on disk"
    receipt = _delete(rig, sources["private"])
    if "refused" in receipt:
        receipt = _delete(rig, sources["private"])
    assert receipt.get("audit_copies") == "removed", receipt
    assert holders(rig, TEXT) == [], (
        "the receipt says the source's copies are removed, and a saved context holding its text is still on disk")


def test_a_saved_context_recorded_for_one_of_its_two_sources_survives_the_deletion_of_the_other(tmp_path, monkeypatch):
    rig, sources = _project(tmp_path, monkeypatch, folders=("first", "second"))
    real, calls = ProjectStore.depend, []

    def depend(self, dependent):
        calls.append(dependent.registration_id)
        if len(calls) == 2:
            raise Died()                           # the process stops between the two sources' records
        return real(self, dependent)

    monkeypatch.setattr(ProjectStore, "depend", depend)
    with pytest.raises(Died):
        engine.context(rig.local("context"), "zyzzyva reserve", clock=lambda: NOW)
    monkeypatch.setattr(ProjectStore, "depend", real)
    assert len(set(calls)) == 2, "control: the saved context holds passages of both sources"
    unrecorded = calls[1]
    name = next(n for n, rid in sources.items() if rid == unrecorded)
    assert _delete(rig, unrecorded).get("audit_copies") == "removed"
    assert holders(rig, f"reserve of {name}".encode()) == [], (
        f"the source {name!r} has a removal receipt and its text is still in a saved context on disk")


@pytest.mark.parametrize("odd", [" ", "\x85"])
def test_a_listing_of_a_folder_whose_name_holds_a_line_separator_survives_the_receipt(tmp_path, monkeypatch, odd):
    """A listing is found again by reading its own first lines with ``splitlines``; a folder name may hold a
    character that method splits at (``contained`` refuses only the control characters below 32 and 127)."""
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / f"pri{odd}vate"
    try:
        folder.mkdir()
    except OSError:
        pytest.skip("not reached: this filesystem refuses the name")
    (folder / "okapi-ledger.md").write_text("# Ledger\n\nThe zyzzyva reserve is 40.\n", encoding="utf-8")
    engine.preview(rig.binding, str(folder))        # a preview that was not accepted (as in the author's inventory)
    source = rig.add(str(folder))["source"]
    assert len(holders(rig, NAME)) >= 3, "control: both listings and the registry name the file"
    assert _delete(rig, source).get("audit_copies") == "removed"
    assert holders(rig, NAME) == [], (
        "the receipt says removed, and a preview listing of the deleted folder still names its files")


def test_control_a_listing_of_a_plainly_named_folder_goes_with_the_deletion(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "private"
    folder.mkdir()
    (folder / "okapi-ledger.md").write_text("# Ledger\n\nThe zyzzyva reserve is 40.\n", encoding="utf-8")
    engine.preview(rig.binding, str(folder))
    source = rig.add(str(folder))["source"]
    assert _delete(rig, source).get("audit_copies") == "removed" and holders(rig, NAME, TEXT) == []


def test_an_indexing_jobs_record_keeps_the_sources_file_names_after_the_receipt(tmp_path, monkeypatch):
    rig, sources = _project(tmp_path, monkeypatch)
    source = sources["private"]
    (rig.project / "private" / "okapi-ledger.md").write_text("# Rewritten\n\nAfter it was indexed.\n", encoding="utf-8")

    def unreachable(project, caller=None):
        raise elastic.ElasticError(elastic.UNREACHABLE, "the test's server is not there")

    monkeypatch.setattr(writer, "pin", unreachable)   # no server and no socket: the copy does not happen
    job = _jobs.start(rig.binding, source, ["elastic_managed"], wait=True,
                      gate=lambda action: {"kind": "action_gate", "decision": "allow"})
    assert [e.relative for e in job.unread] == ["okapi-ledger.md"], "control: the job lists the file it could not read"
    assert _delete(rig, source).get("audit_copies") == "removed"
    assert holders(rig, NAME) == [], (
        "the receipt says removed, and the registry still holds the deleted source's file name in the job's record")
