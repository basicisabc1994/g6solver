"""Repair 3: independent path starts, exact spaced roots and relative workspaces."""
from contextlib import nullcontext
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import investigator as inv


ROOT = "C:/Review/Person Name/project"


@pytest.mark.parametrize("anchor", ["file:///C:/", "//?/C:/", "//./C:/"])
@pytest.mark.parametrize("tail", [" and t:probe", "\nthen C:relative"])
def test_prose_after_url_or_namespace_does_not_veto_root(anchor, tail):
    text = anchor + "Review/Person Name/project" + tail
    prefix = "file:///" if anchor.startswith("file:") else ""
    assert inv._public_text(text, (ROOT,), scrub=False) == prefix + "[LOCAL PATH]" + tail


@pytest.mark.skipif(os.name != "nt", reason="Windows current drive")
@pytest.mark.parametrize("first", ["file:///C:/unrelated", "//?/C:/unrelated",
                                  "//./C:/unrelated", "//?/GLOBALROOT/Device/unrelated"])
@pytest.mark.parametrize("separator", [" and ", "\n"])
def test_later_root_keeps_its_own_start(first, separator):
    text = first + separator + "/Review/Person Name/project"
    # B4R-D clauses (a)/(b)/(c): the independent drive/namespace/file: root remains.
    assert inv._public_text(text, (ROOT,), scrub=False, workspace_drive="C:") == inv.WITHHELD_FIELD


@pytest.mark.parametrize("root", ["C:/Review /Person Name/project", "//server /share/project",
                                 "//server/share /project"])
def test_trailing_space_components_belong_to_the_known_name(root):
    plain = root.replace(" /", "/")
    for known, text in ((root, root), (root, plain), (plain, root)):
        # B4R-D clauses (a)/(b): distinct drive/UNC roots withhold; exact names mask.
        expected = "Used [LOCAL PATH]" if known == text else inv.WITHHELD_FIELD
        assert inv._public_text("Used " + text, (known,), scrub=False) == expected


@pytest.mark.parametrize("spelling", ["relative-workspace", "./relative-workspace",
                                      "unused/../relative-workspace"])
def test_relative_workspace_masks_absolute_spelling_without_lookup(monkeypatch, spelling):
    workspace = Path(spelling)
    absolute = Path(os.path.abspath(workspace))
    text = "Used " + absolute.as_posix()
    probe = inv.Probe(id="symptom", kind="symptom", path="tests/test_symptom.py",
                     target="calc:add", rationale=text, quotes=["add returns the sum"])
    monkeypatch.setattr(inv, "_workspace", lambda *args: nullcontext(workspace))
    monkeypatch.setattr(inv, "_inventory", lambda *args: {})
    monkeypatch.setattr(inv, "_prepare", lambda *args: (text, text))
    monkeypatch.setattr(inv, "_context", lambda *args: ({}, [], {}))
    monkeypatch.setattr(inv, "_admit", lambda *args: ([(probe, "def test_probe(): pass\n")], False))
    monkeypatch.setattr(inv, "_run", lambda *args, **kwargs: ("passed", None))
    session = inv.ScriptedSession([])
    guarded_paths = {workspace, absolute}

    def guard(operation):
        def checked(path, *args, **kwargs):
            if isinstance(path, (str, bytes, os.PathLike)) and Path(os.fsdecode(path)) in guarded_paths:
                raise AssertionError(f"{operation.__qualname__} touched workspace")
            return operation(path, *args, **kwargs)
        return checked

    with monkeypatch.context() as guards:
        guards.setattr(Path, "resolve", guard(Path.resolve))
        guards.setattr(os.path, "realpath", guard(os.path.realpath))
        guards.setattr(os, "stat", guard(os.stat))
        report = inv.investigate(SimpleNamespace(repo=Path("C:/repo")), text,
                                 session_factory=inv.SessionFactory({"codex": lambda: session}),
                                 budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
        feedback = inv._request(SimpleNamespace(repo=Path("C:/repo")), workspace, text, text,
                                "plan", 2, 100, report, ({}, [], {}))
    assert report.stop_reason == "round limit"
    assert session.requests[0].workspace is workspace
    assert session.requests[0].issue == "Used [LOCAL PATH]"
    assert report.results[0]["probe"]["rationale"] == "Used [LOCAL PATH]"
    assert feedback.results[0]["probe"]["rationale"] == "Used [LOCAL PATH]"
