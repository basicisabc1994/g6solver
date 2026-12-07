"""Repair 2 lane checks: exact spans and explicit workspace-drive ownership."""
from contextlib import nullcontext
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from g6.harness import investigator as inv
from tests.harness.test_investigator_path_grammar import policy_expected


@pytest.mark.parametrize("root,text,want", [
    ("//server/share/project", "//server//share./project/leaf%20name.py",
     "[LOCAL PATH]/leaf%20name.py"),
    ("//server/share./project", "//server//share./project/leaf%20name.py",
     "//server//share./project/leaf%20name.py"),
    ("///server/share/project", "////server./share/project\\leaf.py", "[LOCAL PATH]\\leaf.py"),
    ("//server/share/project", "file://?/UNC/discard/../server/share/project/leaf%20name.py",
     "file:[LOCAL PATH]/leaf%20name.py"),
    ("//server/share/project", "//?/UNC/../server/share/project", "//?/UNC/../server/share/project"),
    ("/server/share/project", "//?/server/share/project", "//?/server/share/project"),
])
@pytest.mark.skipif(os.name != "nt", reason="Windows anchor rewriting")
def test_anchor_positions_keep_exact_authored_suffix(root, text, want):
    # B4R-D clause (b): retain exact suffixes, withhold residual UNC/namespace roots.
    assert inv._public_text(text, (root,), scrub=False) == policy_expected(want)


@pytest.mark.skipif(os.name != "nt", reason="Windows current drive")
@pytest.mark.parametrize("drive", [None, "C:", "D:"])
@pytest.mark.parametrize("reverse", [False, True])
def test_workspace_drive_binds_both_operands_independently_of_order(drive, reverse):
    root = "/Review/Person Name/project"
    roots = ("C:/scratch", root, "D:/elsewhere")
    if reverse:
        roots = roots[::-1]
    for text in (root, "C:" + root, "D:" + root):
        # B4R-D clause (a): a path on an unbound/different drive remains rooted.
        want = "[LOCAL PATH]" if text == root or drive and text == drive + root else inv.WITHHELD_FIELD
        assert inv._public_text(text, roots, scrub=False, workspace_drive=drive) == want
    qualified = ("C:/scratch", "D:" + root)
    # B4R-D3 clause (d): the unbound spelling shares the protected root prefix.
    assert inv._public_text(root, qualified, scrub=False) == inv.WITHHELD_FIELD
    assert inv._public_text(root, qualified[::-1], scrub=False) == inv.WITHHELD_FIELD


# LEAD NOTE 2026-12-03: Windows-only (CI runs this file on Linux); assertions unchanged.
@pytest.mark.skipif(sys.platform != "win32", reason="Windows ambient drive and Python 3.13 isabs semantics")
def test_unbound_root_does_not_acquire_ambient_drive(monkeypatch):
    root = "/Review/Person Name/project"
    drive = Path.cwd().drive
    original = os.path.isabs
    # Python 3.13 no longer calls a single-separator Windows root absolute.
    monkeypatch.setattr(os.path, "isabs", lambda value: False if str(value) == root else original(value))
    assert inv._public_text(drive + root, (root,), scrub=False) == inv.WITHHELD_FIELD


@pytest.mark.skipif(os.name != "nt", reason="Windows lexical workspace drive")
@pytest.mark.parametrize("reverse", [False, True])
def test_request_binds_refusals_and_feedback_to_lexical_workspace(reverse):
    workspace = Path("/scratch")
    root = "/Review/Person Name/project"
    drive = Path(os.path.abspath(workspace)).drive
    text = drive + root + "/leaf%20name.py"
    roots = (workspace, root, "D:/elsewhere")
    if reverse:
        roots = roots[::-1]
    report = inv.InvestigationReport(results=[{"probe": {"rationale": text}}])
    inv._refuse(report, 1, text, roots=roots, workspace_drive=drive)
    built = inv._request(SimpleNamespace(repo=Path(root)), workspace, text, text,
                         "plan", 1, 100, report, ({}, [], {}), roots=roots)
    want = "[LOCAL PATH]/leaf%20name.py"
    assert built.issue == built.diff == want
    assert built.results[0]["probe"]["rationale"] == want
    assert built.refused[0]["reason"] == report.refused[0]["reason"] == want


@pytest.mark.skipif(os.name != "nt", reason="Windows lexical workspace drive")
@pytest.mark.parametrize("workspace", ["/scratch", "C:/scratch", "//server/share/scratch"],
                         ids=["rooted", "local-drive", "unc"])
def test_investigate_binds_workspace_drive_without_filesystem_lookup(monkeypatch, workspace):
    workspace = Path(workspace)
    root = "/Review/Person Name/project"
    drive = os.path.splitdrive(os.getcwd())[0] if not workspace.drive else "C:"
    text = drive + root + "/leaf%20name.py"
    # B4R-D clause (a): the UNC workspace supplies no drive for this C: path.
    want = inv.WITHHELD_FIELD if workspace.drive.startswith("\\\\") else "[LOCAL PATH]/leaf%20name.py"
    probe = inv.Probe(id="symptom", kind="symptom", path="tests/test_symptom.py",
                      target="calc:add", rationale=text, quotes=["add returns the sum"])
    monkeypatch.setattr(inv, "_workspace", lambda *args: nullcontext(workspace))
    monkeypatch.setattr(inv, "_inventory", lambda *args: {})
    monkeypatch.setattr(inv, "_prepare", lambda *args: (text, text))
    monkeypatch.setattr(inv, "_context", lambda *args: ({}, [], {}))
    monkeypatch.setattr(inv, "_admit", lambda *args: ([(probe, "def test_probe(): pass\n")], False))
    monkeypatch.setattr(inv, "_run", lambda *args, **kwargs: ("passed", None))
    session = inv.ScriptedSession([])
    guarded_paths = {workspace, Path(os.path.abspath(workspace))}

    def reject_workspace_lookup(operation):
        def checked(path, *args, **kwargs):
            if isinstance(path, (str, bytes, os.PathLike)) and Path(os.fsdecode(path)) in guarded_paths:
                raise AssertionError(f"{operation.__qualname__} touched workspace")
            return operation(path, *args, **kwargs)
        return checked

    with monkeypatch.context() as guards:
        guards.setattr(Path, "resolve", reject_workspace_lookup(Path.resolve))
        guards.setattr(os.path, "realpath", reject_workspace_lookup(os.path.realpath))
        guards.setattr(os, "stat", reject_workspace_lookup(os.stat))
        report = inv.investigate(SimpleNamespace(repo=Path(root)), text,
                                session_factory=inv.SessionFactory({"codex": lambda: session}),
                                budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    assert report.stop_reason == "round limit"
    assert session.requests[0].workspace is workspace
    assert session.requests[0].issue == want
    assert report.results[0]["probe"]["rationale"] == want
