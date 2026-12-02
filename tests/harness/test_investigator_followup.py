# SPDX-License-Identifier: Apache-2.0
"""Investigator follow-up: fixed refusal text, path boundaries and base restore lifetime."""
from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path
import time
from types import SimpleNamespace

import pytest

from g6.harness import investigator as inv
from g6.workforce import repo_tests

WORKSPACE = Path("/var/scratch/g6_repo_copy_abc123")
REPO = Path("/home/person/projects/shop")


@pytest.mark.parametrize("field", ["id", "path"])
@pytest.mark.parametrize("value", [["/private/file"], {"path": "/private/file"}, None, 12])
def test_refused_identifiers_keep_only_strings(field, value):
    report = inv.InvestigationReport()
    inv._refuse(report, 1, "fixed rule", {field: value})
    assert report.refused[0][field] == ""


@pytest.mark.parametrize("value", [" C:/private/file", "file:///C:/private/file", "value=/private/file",
                                   "C:/private/file", "C:\\private\\file", "/private/file", "\\private\\file"])
@pytest.mark.parametrize("field", ["id", "path"])
def test_refused_embedded_absolute_paths_are_masked(field, value):
    report = inv.InvestigationReport()
    inv._refuse(report, 1, "fixed rule", {field: value})
    assert report.refused[0][field] == "[LOCAL PATH]"


@pytest.mark.parametrize("value", ["t:probe", "a:b", "Z:", "probe:t", "tests/test_probe.py"])
def test_refused_relative_text_is_preserved(value):
    report = inv.InvestigationReport()
    inv._refuse(report, 1, "fixed rule", {"id": value, "path": value})
    assert report.refused[0]["id"] == report.refused[0]["path"] == value


@pytest.mark.parametrize("root", [WORKSPACE, REPO])
def test_refusal_masks_named_roots_before_retaining_the_row(root):
    report = inv.InvestigationReport()
    inv._refuse(report, 1, "fixed rule", {"path": "prefix|" + root.as_posix()}, roots=(WORKSPACE, REPO))
    assert report.refused[0]["path"] == "prefix|[LOCAL PATH]"


@pytest.mark.parametrize("issue", [f"I cloned the project to {REPO.as_posix()}.",
                                   f"I cloned the project to {REPO.as_posix()}. Then it failed.",
                                   f"Open file://{REPO.as_posix()}/app/views.py."])
def test_root_at_full_stop_or_in_file_url_is_masked(issue):
    assert REPO.as_posix() not in inv._public_text(issue, (REPO,), scrub=False)


# R4-02 controls ported from review 4, including /app.py, /apple and a/app/views.py.
@pytest.mark.parametrize("issue", ["diff --git a/app/views.py b/app/views.py", "the /app.py script", "/apple"])
def test_control_names_that_only_contain_a_short_root_stay_whole(issue):
    assert inv._public_text(issue, (Path("/app"),), scrub=False) == issue


@pytest.mark.parametrize("issue", [f"I cloned the project to {REPO.as_posix()} and ran it.",
                                   f"See {REPO.as_posix()}/app/views.py.", f'path = "{REPO.as_posix()}"'])
def test_control_the_repository_path_before_a_space_slash_or_quote_is_masked(issue):
    assert REPO.as_posix() not in inv._public_text(issue, (REPO,), scrub=False)


@pytest.mark.parametrize("quote,issue,found", [
    ("add returns the sum of integ", "add returns the sum of integers.", False),
    ("add returns the sum", "(add returns the sum).", True),
    ("add returns the sum", "xadd returns the sum; add returns the sum.", True),
    ("add returns the sum", "add returns the summary", False),
    ("s a n", "returns a negative result", False),
    ("a a " + "a" * 120_000 + "b", "a " * 400_000, False),
    ("a a a", "a a a_", False),
    ("a a a", "\u03bba a a; a a a\u03bb", False),
])
def test_quote_search_uses_whole_word_hits(quote, issue, found):
    assert inv._quoted(quote, issue) is found


def test_long_quote_stays_inside_the_investigation_wall_clock(monkeypatch):
    # Isolate admission/execution so this checks quote work through investigate without filesystem fixtures.
    issue = "x " * 400_000
    record = inv.Probe(id="symptom", kind="symptom", path="tests/test_symptom.py", target="calc:add",
                       rationale="Exercise the stated rule.", quotes=["x " * 60_000 + "y"])
    monkeypatch.setattr(inv, "_workspace", lambda *a: nullcontext(Path("unused-workspace")))
    monkeypatch.setattr(inv, "_inventory", lambda *a: {})
    monkeypatch.setattr(inv, "_prepare", lambda *a: (issue, ""))
    monkeypatch.setattr(inv, "_context", lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, "_admit", lambda *a: ([(record, "def test_probe(): pass\n")], False))
    monkeypatch.setattr(inv, "_run", lambda *a, **kw: ("passed", None))
    started = time.monotonic()
    report = inv.investigate(SimpleNamespace(repo=Path("unused-repo")), issue,
                             session_factory=inv.SessionFactory({"codex": lambda: inv.ScriptedSession([])}),
                             budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    took = time.monotonic() - started
    assert report.results
    assert took < 13, (took, report.stop_reason)
    assert report.results[0]["quotes_verified"] is False


@pytest.mark.parametrize("exception,rule", [
    (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid"), "probes.json must be UTF-8 JSON"),
    (PermissionError("private text"), "probes.json could not be read"),
])
def test_manifest_failures_name_the_manifest(exception, rule):
    class Manifest:
        def is_file(self):
            return True

        def stat(self):
            return SimpleNamespace(st_size=2)

        def read_text(self, **kwargs):
            raise exception

    class Workspace:
        def __truediv__(self, name):
            assert name == "probes.json"
            return Manifest()

    report = inv.InvestigationReport()
    assert inv._admit(Workspace(), {}, {}, report, 1, set(), set()) == ([], False)
    assert report.refused[0]["reason"] == f"record refused ({type(exception).__name__}): {rule}"


def test_limit_wording_names_secret_shapes_and_all_root_endings():
    assert ("Limit: masking finds only the secret shapes `g6.context.redact.scrub` knows; "
            "e-mail addresses, host names and IP addresses are not masked.") in inv.__doc__.splitlines()
    assert "followed by anything but a Unicode alphanumeric character, `_`, `.` or `-`" in inv.__doc__
    assert "by a `.` not followed by a Unicode alphanumeric character or `_`" in inv.__doc__
    assert "or by the end of the text" in inv.__doc__


@pytest.mark.parametrize("separate", [False, True])
def test_base_revision_restores_to_the_copy_or_a_fresh_folder(tmp_path, monkeypatch, separate):
    copy = tmp_path / "base"
    saved = tmp_path / "saved"
    (copy / "src").mkdir(parents=True)
    saved.mkdir()
    (copy / "src/changed.py").write_bytes(b"patch")
    (copy / "src/new.py").write_bytes(b"added")
    (copy / "src/kept.py").write_bytes(b"kept")
    change = SimpleNamespace(repo=tmp_path / "repo", base_commit="base", held=())
    monkeypatch.setattr(repo_tests, "_private", lambda *a: (b"src/changed.py\0src/deleted.py\0src/kept.py\0", b"src/new.py\0"))
    monkeypatch.setattr(repo_tests, "_tracked_new", lambda *a: set())
    monkeypatch.setattr(repo_tests, "_git", lambda repo, op, *a, **kw:
                        b"100644 blob abc 3\tsrc/changed.py\0" + b"100644 blob abc 3\tsrc/deleted.py\0"
                        if op == "ls-tree" else b"old")
    options = {"restore_to": saved} if separate else {}
    with repo_tests._base_revision(change, copy, 1e18, keep=frozenset({"src/kept.py"}), **options):
        assert (copy / "src/changed.py").read_bytes() == b"old"
        assert (copy / "src/deleted.py").read_bytes() == b"old"
        assert not (copy / "src/new.py").exists()
    restored = saved if separate else copy
    assert (restored / "src/changed.py").read_bytes() == b"patch"
    assert (restored / "src/new.py").read_bytes() == b"added"
    assert not (restored / "src/deleted.py").exists()
    assert (copy / "src/kept.py").read_bytes() == b"kept"
    if separate:
        assert (copy / "src/changed.py").read_bytes() == b"old"
        assert (copy / "src/deleted.py").read_bytes() == b"old"
        assert not (copy / "src/new.py").exists()
