# Review 3 of PR #32: pins for lines of the repair that carry a stated rule and that the named tests leave unpinned
# (see the report's mutation table). Each passes at 6c2cef28 and fails on its mutant.
from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from g6.workforce import repo_tests

WORKSPACE = Path("/var/scratch/g6_repo_copy_abc123")
REPO = Path("/home/person/projects/shop")


def note_for(kit, issue, diff):
    report = kit.mod.InvestigationReport()
    kit.mod._request(SimpleNamespace(repo=REPO), WORKSPACE, issue, diff, "plan", 1, 100.0, report, ({}, [], {}))
    return report.not_reached


def test_pin_a_scrub_of_the_diff_alone_is_noted(kit):
    assert note_for(kit, "plain issue", f"+ROOT = '{REPO.as_posix()}'\n") == ["path scrubbing changed the issue or diff"]


def test_pin_a_scrub_of_the_issue_alone_is_noted(kit):
    assert note_for(kit, f"fails under {REPO.as_posix()}", "+x = 1\n") == ["path scrubbing changed the issue or diff"]


def test_pin_no_scrub_no_note(kit):
    assert note_for(kit, "plain issue", "+x = 1\n") == []


def test_pin_on_windows_a_root_spelled_in_another_case_is_scrubbed(kit):
    import os

    import pytest

    if os.name != "nt":
        pytest.skip("not run: the case rule is Windows's")
    workspace = Path("C:/Scratch/G6_Repo_Copy_abc")
    report = kit.mod.InvestigationReport()
    request = kit.mod._request(SimpleNamespace(repo=REPO), workspace, "fails in c:\\scratch\\g6_repo_copy_abc\\patch",
                               "", "plan", 1, 100.0, report, ({}, [], {}))
    assert request.issue == "fails in [LOCAL PATH]\\patch"


def test_pin_the_base_revision_is_given_the_base_copy_s_materialised_links(tmp_path, monkeypatch):
    from g6.harness import investigator as inv

    given = []

    @contextmanager
    def copy(repo, *, deadline, report=None, **kw):
        folder = tmp_path / f"run{len(given)}_{id(report)}"
        (folder / "repo").mkdir(parents=True)
        if report is not None:
            report["links_materialised"] = {"docs/up": "docs"}
        given.append(("copy", report is not None))
        yield folder / "repo"

    @contextmanager
    def revision(change, copy, deadline, materialised=None, **kw):
        given.append(("revision", copy.name, materialised))
        yield

    monkeypatch.setattr(repo_tests, "repository_copy", copy)
    monkeypatch.setattr(repo_tests, "_base_revision", revision)
    change = SimpleNamespace(repo=tmp_path, base_commit="base")
    with inv._workspace(change, 1e18):
        pass
    assert ("revision", "base", {"docs/up": "docs"}) in given


def test_pin_a_mixed_case_claim_covers_its_own_file_in_another_case(kit, tmp_path):
    import hashlib
    import os

    import pytest

    if os.name != "nt":
        pytest.skip("not run: needs a case-insensitive file system")
    workspace = tmp_path / "ws"
    (workspace / "tests").mkdir(parents=True)
    record = kit.probe("alpha") | {"path": "tests/test_Alpha.py"}
    (workspace / "tests" / "test_ALPHA.py").write_text("def test_probe():\n    assert True\n", encoding="utf-8")
    (workspace / "probes.json").write_text(json.dumps([record]), encoding="utf-8")
    digest = hashlib.sha256(b"x").hexdigest()
    after = {"probes.json": digest, "tests/": "directory", "tests/test_ALPHA.py": digest}
    report = kit.mod.InvestigationReport()
    accepted, _ = kit.mod._admit(workspace, {"tests/": "directory"}, after, report, 1, set(), set())
    assert len(accepted) == 1 and report.refused == []


def test_pin_a_manifest_that_is_not_json_is_told_so_in_g6_s_words(kit):
    def write(request):
        (request.workspace / "probes.json").write_text("[{", encoding="utf-8")
    report, _ = kit.investigate([write], max_rounds=1)
    assert [row["reason"] for row in report.refused] == [
        "record refused (JSONDecodeError): manifest must be valid JSON"]
    assert json.dumps(report.refused)
