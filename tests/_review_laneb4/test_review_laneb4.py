"""Final lane B review: synthetic local selection and recorded execution seams."""
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest

from g6.workforce import repo_tests as rt
from tests._review_laneb2.test_review_laneb2 import (
    LEGACY, LOADED_THE_CHANGE, TIER_ONE, assess, recorded,
)
from tests.harness.test_selection_repair1 import assessment


@pytest.fixture
def folder():
    path = Path.cwd() / ".review" / ("laneb4-" + uuid4().hex)
    path.mkdir(parents=True)
    return path


@pytest.mark.parametrize("oversized", [False, True], ids=["control_no_reach", "unread_reaching_test"])
def test_empty_review_selection_does_not_claim_no_test_touches(folder, monkeypatch, oversized):
    files = {"calc.py": "VALUE = 1\n", "test_big.py":
             "import calc\n" + "#" * 1_000_001 if oversized else "def test_other(): pass\n"}
    for rel, text in files.items():
        (folder / rel).write_text(text, encoding="utf-8")
    listing = b"calc.py\0test_big.py\0"
    monkeypatch.setattr(rt, "_git", lambda repo, *args, **kw: b"" if "--others" in args else listing)
    change = rt.Change(folder, "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    selected, more = rt.derive_tests(change)
    assert selected == [] and selected.completed and more == 0
    got, _ = assessment(monkeypatch, selected, {})
    skipped = [row["reason"] for row in got["scope"]["checks_skipped"] if row.get("tier") == 2]
    if oversized:
        assert any("test_big.py: exceeds" in note for note in got["unknowns"])
        assert not any("no other test file touches" in words for words in skipped), skipped
    else:
        assert any("no other test file touches" in words for words in skipped)


@pytest.mark.parametrize("state", ["own", "degraded", "unreadable"],
                         ids=["control_established_failure", "degraded_base_failure", "unreadable_base_failure"])
def test_base_failure_without_authority_does_not_suppress_comparison(folder, monkeypatch, state):
    baseline = recorded([], [LEGACY + "::test_add"], degraded=state == "degraded", **LOADED_THE_CHANGE)
    if state == "unreadable":
        baseline["test_outcomes"] = None  # A failed diagnostic without the phase evidence required to read it.
    established = rt.established(baseline, sources=("calc.py",))
    assert established.of() == ("failed" if state == "own" else "unknown")
    assert rt.read_report(baseline).valid == (state != "unreadable")

    @contextmanager
    def copy(*args, **kw):
        yield folder

    @contextmanager
    def restore(*args, **kw):
        yield

    monkeypatch.setattr(rt, "repository_copy", copy)
    monkeypatch.setattr(rt, "_base_revision", restore)
    monkeypatch.setattr(rt, "interpreter", lambda repo: "recorded-python")
    monkeypatch.setattr(rt, "_run", lambda *args, **kw: baseline)
    change = rt.Change(folder, "HEAD", "a" * 40, "a" * 40, ("calc.py",),
                       {LEGACY: "import calc\n"}, {}, ("calc.py",), ())
    replay = rt.run_before(change, timeout_s=3)[LEGACY]
    assert replay["verdict"] == "not_run" and replay["baseline"] == "failed"
    got, _ = assess(monkeypatch, tier_one=TIER_ONE,
                    derived={LEGACY: recorded([], [LEGACY + "::test_add"], **LOADED_THE_CHANGE)},
                    replay={LEGACY: replay})
    codes = {reason["code"] for reason in got["reasons"]}
    if state != "own":
        assert "derived_test_not_compared" in codes, (established.withheld, got["outcome"], got["unknowns"])
    else:
        assert got["outcome"] == "supported_within_scope"
        assert any("did not pass at the base commit either" in text for text in got["unknowns"])


@pytest.mark.parametrize("started", [False, True], ids=["control_never_started", "timed_out_after_body"])
def test_selection_audit_does_not_call_an_attempted_run_not_run(started):
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    report = (recorded([], [LEGACY + "::test_add"], verdict="timed_out", **LOADED_THE_CHANGE)
              if started else rt._not_run_report("time budget"))
    assert rt.read_report(report).valid
    notes = rt.selection_audit(change, {LEGACY: report})
    if started:
        assert rt.read_report(report).started
        assert not any(": not run (" in text for text in notes), notes
    else:
        assert notes == [f"{LEGACY}: not run (time budget)"]


@pytest.mark.parametrize("two", [False, True], ids=["control_only_failure", "passing_sibling"])
def test_g6check_does_not_name_a_passing_file_as_failing(folder, monkeypatch, two):
    from validation.v7_swebench import g6check

    (folder / "calc.py").write_text("VALUE = 1\n", encoding="utf-8")
    change = rt.Change(folder, "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    good, bad = "tests/test_good.py", "tests/test_bad.py"
    selected = [good, bad] if two else [bad]
    monkeypatch.setattr(rt, "checked_repo", lambda *args: folder)
    monkeypatch.setattr(rt, "change", lambda *args: change)
    monkeypatch.setattr(rt, "diff_text", lambda *args: "")
    monkeypatch.setattr(rt, "derive_tests", lambda *args: (selected, 0))

    def run(repo, ids, **kwargs):
        return (recorded([good + "::test_good"], **LOADED_THE_CHANGE) if ids == [good]
                else recorded([], [bad + "::test_bad"], **LOADED_THE_CHANGE))

    got = g6check.check(folder, run_tests=run)
    words = next(finding["said"] for finding in got["findings"] if finding["check"] == "visible_tests")
    assert got["flag"] is True and bad in words
    if two:
        assert got["replies"]["selected_runs"][good]["verdict"] == "passed"
        assert good not in words, words
