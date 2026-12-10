"""Review wlearn-fu3 1, (c): a live tree G6 cannot read after the grant is never "differs".

Lead ruling 12-11 (wlearn-fu3 completion): a live-snapshot error after the grant never turns a completed submission
into a refusal; it completes as qualified-draft with the captured digest and a disclosure that the live tree could not
be read. UNREADABLE is never "differs" and never ABSENT.

repo_tests.snapshot does not raise when it cannot open a changed file: _digest catches the OSError and records the
file as "unreadable" (repo_tests.py:2877-2878). mission.submit then compares that snapshot's digest with the captured
one (mission.py:471-477): the two differ, so the reply says "The captured patch differs from the live tree." although
nothing established a difference: the captured file was only unreadable.

Real mission.submit, MCP server, dialog and grant records; the Rig stands in for the review and the submission, as the
lane does.
"""
import os
import subprocess
from pathlib import Path

import pytest

from g6.workforce import repo_tests

import fu3r1_helpers as h

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


def _completed_with_unreadable_disclosure(helpers, rig, got, before, mid):
    assert rig.asked, f"no submission reached the consent dialog: {h.said(got)!r}"
    assert rig.submitted == [{"calc.py": helpers.FIXED}], f"no submission happened: {h.said(got)!r}"
    granted = [g["digest"] for g in h.new_grants(rig.wf, before, mid)]
    assert len(granted) == 1, granted
    assert got.get("completion_state") == "qualified-draft", h.said(got)
    mission = got.get("mission") or {}
    assert mission.get("completion_state") == "qualified-draft", h.said(mission)
    captured = mission.get("captured_patch") or {}
    assert captured.get("digest") == granted[0], captured
    text = str(got)
    assert "differs" not in text, (
        f"after the grant the captured file could not be read, which establishes no difference, yet the reply says: "
        f"{captured.get('note')!r}")
    assert "live tree could not be read" in captured.get("note", ""), captured
    assert "ABSENT" not in text


def test_a_captured_file_the_closing_read_cannot_open_is_not_reported_as_differing(tmp_path, monkeypatch):
    """The open of the captured file fails with a permission error after the grant (the OS-level failure _digest
    absorbs); nothing else about the tree changes."""
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    real_open = open
    armed = []

    def guarded(file, *args, **kwargs):
        path = Path(os.fspath(file)) if isinstance(file, (str, os.PathLike)) else None
        if armed and path is not None and path.name == "calc.py" and path.parent.name == rig.repo.name:
            raise PermissionError(13, "Permission denied", str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(repo_tests, "open", guarded, raising=False)
    h.after_grant(monkeypatch, lambda: armed.append(True))
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    assert armed, f"the grant was never recorded: {h.said(got)!r}"
    _completed_with_unreadable_disclosure(helpers, rig, got, before, mid)


@pytest.mark.skipif(os.name != "nt", reason="uses a Windows deny ACE on the fixture's own file")
def test_a_captured_file_denied_read_access_after_the_grant_is_not_reported_as_differing(tmp_path, monkeypatch,
                                                                                         request):
    """The same, with a real permission error: after the grant, the fixture's calc.py denies reading its data
    (a deny ACE on this test's own temp file, removed at teardown). Its bytes are still exactly the captured ones."""
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    target = rig.repo / "calc.py"
    effective = []

    def deny():
        subprocess.run(["icacls", str(target), "/deny", "*S-1-1-0:(RD)"], check=True, capture_output=True)
        try:
            with open(target, "rb"):
                effective.append(False)
        except PermissionError:
            effective.append(True)

    def restore():
        subprocess.run(["icacls", str(target), "/remove:d", "*S-1-1-0"], check=False, capture_output=True)

    request.addfinalizer(restore)
    h.after_grant(monkeypatch, deny)
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    assert effective == [True], f"the deny ACE did not stop reading the file ({effective}): the test does not apply"
    restore()
    assert target.read_bytes() == helpers.FIXED.encode(), "the captured file's bytes changed"
    _completed_with_unreadable_disclosure(helpers, rig, got, before, mid)


def test_control_an_untouched_tree_gets_neither_disclosure(tmp_path, monkeypatch):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    [grant] = h.new_grants(rig.wf, before, mid)
    note = got["mission"]["captured_patch"]["note"]
    assert got["mission"]["captured_patch"]["digest"] == grant["digest"]
    assert "differs" not in note and "could not be read" not in note, note


@pytest.mark.parametrize("error", ["refused", "oserror", "timeout"])
def test_control_a_closing_snapshot_that_raises_completes_with_the_disclosure(tmp_path, monkeypatch, error):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    real = repo_tests.snapshot
    armed = []

    def snapshot(repo, *args, **kwargs):
        if armed:
            raise {"refused": repo_tests.RepoRefused("G6_E_GIT_COMMAND_FAILED", "git could not read the repository"),
                   "oserror": FileNotFoundError(2, "No such file or directory", str(repo)),
                   "timeout": subprocess.TimeoutExpired(["git"], 1)}[error]
        return real(repo, *args, **kwargs)

    monkeypatch.setattr(repo_tests, "snapshot", snapshot)
    h.after_grant(monkeypatch, lambda: armed.append(True))
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    _completed_with_unreadable_disclosure(helpers, rig, got, before, mid)
