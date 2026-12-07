"""Lane B follow-up review: recorded local producer/consumer checks."""
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.workforce import repo_tests as rt
from tests._review_laneb2.test_review_laneb2 import (
    LEGACY, LOADED_THE_CHANGE, TIER_ONE, assess, recorded,
)


@pytest.mark.parametrize("mode", ["owned", "wide", "cross_run"],
                         ids=["control_owned_failure", "passing_selected_file", "missed_selected_failure"])
def test_g6check_failure_names_follow_failed_nodes(monkeypatch, mode):
    from validation.v7_swebench import g6check

    good, bad = "tests/test_good.py", "tests/test_bad.py"
    selected = [bad] if mode == "owned" else [good, bad]
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, (), ())
    monkeypatch.setattr(rt, "checked_repo", lambda repo: Path.cwd())
    monkeypatch.setattr(rt, "change", lambda *args: change)
    monkeypatch.setattr(rt, "diff_text", lambda *args: "")
    monkeypatch.setattr(rt, "derive_tests", lambda *args: (selected, 0))

    def execute(repo, ids, **kwargs):
        # The callable is a supported check() seam. Pytest collection plugins can
        # likewise produce a report wider than the originally requested file.
        if mode == "cross_run" and ids == [bad]:
            return recorded([bad + "::test_bad"], **LOADED_THE_CHANGE)
        return recorded([good + "::test_ok"] if ids == [good] else [],
                        [bad + "::test_bad"], **LOADED_THE_CHANGE)

    got = g6check.check(Path.cwd(), run_tests=execute)
    words = next(row["said"] for row in got["findings"] if row["check"] == "visible_tests")
    assert bad in words
    if mode != "owned":
        report = rt.read_report(got["replies"]["selected_runs"][good])
        assert report.valid and rt.established(report, sources=("calc.py",)).of(good) == "passed"
        if mode == "wide":
            assert good not in words, words


@pytest.mark.parametrize("state", ["timed_out", "empty_pass", "setup_failure"],
                         ids=["control_timed_out", "empty_base_pass", "setup_base_failure"])
def test_base_reservation_description_matches_the_recorded_verdict(monkeypatch, state):
    """A reservation must not describe a passed diagnostic as a non-pass verdict."""
    baseline = (recorded([], **LOADED_THE_CHANGE) if state == "empty_pass" else
                recorded(verdict="timed_out", **LOADED_THE_CHANGE))
    if state == "setup_failure":
        node = LEGACY + "::test_bad"
        baseline = recorded([], [node], **LOADED_THE_CHANGE)
        baseline["test_outcomes"][node] = {"setup": "failed", "teardown": "passed"}
        baseline["failed_ids"] = []
        baseline["setup_errors"] = {node: "fixture failed"}
    assert rt.read_report(baseline).valid
    assert rt.established(baseline, sources=("calc.py",)).of() == "unknown"

    @contextmanager
    def copy(*args, **kwargs):
        yield Path.cwd()

    @contextmanager
    def restore(*args, **kwargs):
        yield

    monkeypatch.setattr(rt, "repository_copy", copy)
    monkeypatch.setattr(rt, "_base_revision", restore)
    monkeypatch.setattr(rt, "interpreter", lambda repo: "recorded-python")
    monkeypatch.setattr(rt, "_run", lambda *args, **kwargs: baseline)
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",),
                       {LEGACY: "import calc\n"}, {}, ("calc.py",), ())
    replay = rt.run_before(change, timeout_s=3)[LEGACY]
    got, _ = assess(monkeypatch, tier_one=TIER_ONE,
                    derived={LEGACY: recorded([], [LEGACY + "::test_bad"], **LOADED_THE_CHANGE)},
                    replay={LEGACY: replay})
    text = next(row["detail"] for row in got["reasons"] if row["code"] == "derived_test_not_compared")
    assert got["outcome"] == "insufficient_evidence"
    if state == "empty_pass":
        assert baseline["verdict"] == "passed"
        assert "passing run at the base commit" not in text, text
    elif state == "setup_failure":
        assert baseline["verdict"] == "failed"
        assert "the run's verdict is neither a pass nor a failure" not in text, text
    else:
        assert "the run's verdict is neither a pass nor a failure" in text


def test_timeout_before_any_test_started_keeps_not_run_wording():
    raw = {**rt._not_run_report("time budget"), "verdict": "timed_out"}
    report = rt.read_report(raw)
    assert report.valid and not report.started
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    assert rt.selection_audit(change, {LEGACY: raw}) == [f"{LEGACY}: not run (time budget)"]


def test_cut_off_selection_does_not_reach_the_new_empty_selection_sentence(monkeypatch):
    from tests.harness.test_selection_repair1 import assessment

    selected = rt.TestSelection({}, rt.MAX_DERIVED)
    selected.completed = False
    got, _ = assessment(monkeypatch, selected, {})
    words = [row["reason"] for row in got["scope"]["checks_skipped"] if row["tier"] == 2]
    assert words == ["time budget: selection did not finish"]


@pytest.mark.parametrize("state", [
    "own", "timeout", "partial", "truncated", "unreadable", "collection", "setup", "omitted",
    "different_patch_node", "different_base_node",
])
def test_base_reading_reservations_and_authoritative_failure_controls(monkeypatch, tmp_path, state):
    node = LEGACY + "::test_bad"
    baseline = recorded([], [node], **LOADED_THE_CHANGE)
    if state == "timeout":
        baseline = recorded([node], verdict="timed_out", **LOADED_THE_CHANGE)
    elif state == "partial":
        baseline["test_outcomes"][node].pop("teardown")
    elif state == "truncated":
        path = tmp_path / "counted.json"
        path.write_text('{"test_outcomes":', encoding="utf-8")
        progress = rt._progress({}, path)
        baseline = {**baseline, **{key: progress[key] for key in (
            "test_outcomes", "collected_ids", "omitted_ids", "failed_ids", "setup_errors")}}
    elif state == "unreadable":
        baseline["test_outcomes"] = None
    elif state == "collection":
        baseline = recorded(verdict="collection_error", messages={LEGACY: "collection failed"},
                            degraded=False, **LOADED_THE_CHANGE)
    elif state == "setup":
        baseline["test_outcomes"][node] = {"setup": "failed", "teardown": "passed"}
        baseline["failed_ids"] = []
        baseline["setup_errors"] = {node: "fixture failed"}
    elif state == "omitted":
        baseline["omitted_ids"] = [LEGACY + "::test_omitted"]
        baseline["collected_ids"].append(LEGACY + "::test_omitted")
        baseline["deselected"] = 1
    elif state == "different_base_node":
        baseline = recorded([], [LEGACY + "::test_old"], **LOADED_THE_CHANGE)
    authoritative = rt.established(baseline, sources=("calc.py",)).of() == "failed"
    assert authoritative == (state in {"own", "omitted", "different_patch_node", "different_base_node"})

    @contextmanager
    def copy(*args, **kwargs):
        yield tmp_path

    @contextmanager
    def restore(*args, **kwargs):
        yield

    monkeypatch.setattr(rt, "repository_copy", copy)
    monkeypatch.setattr(rt, "_base_revision", restore)
    monkeypatch.setattr(rt, "interpreter", lambda repo: "recorded-python")
    monkeypatch.setattr(rt, "_run", lambda *args, **kwargs: baseline)
    change = rt.Change(tmp_path, "HEAD", "a" * 40, "a" * 40, ("calc.py",),
                       {LEGACY: "import calc\n"}, {}, ("calc.py",), ())
    replay = rt.run_before(change, timeout_s=3)[LEGACY]
    assert bool(replay.get("baseline_withheld")) != authoritative
    patch_node = LEGACY + "::test_new" if state == "different_patch_node" else node
    got, _ = assess(monkeypatch, tier_one=TIER_ONE,
                    derived={LEGACY: recorded([], [patch_node], **LOADED_THE_CHANGE)}, replay={LEGACY: replay})
    codes = {row["code"] for row in got["reasons"]}
    assert ("derived_test_not_compared" not in codes) == authoritative
