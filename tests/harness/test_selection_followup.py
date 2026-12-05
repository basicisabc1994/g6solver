"""Recorded and in-memory controls for the per-file selection integration."""
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.git_name import GitName
from g6.harness import patch_report, patch_review as review
from g6.workforce import repo_tests as rt, verify
from tests.efu4.test_nothing_established_inventory import COUNTED, _bundle_first, clean
from tests.harness.efu2_cases import FAILED, report


def test_static_selection_survives_parser_resource_errors(monkeypatch):
    path = "tests/harness/test_selection_followup.py"
    monkeypatch.setattr(verify, "ast", SimpleNamespace(
        parse=lambda *a, **kw: (_ for _ in ()).throw(MemoryError("parser stack"))))
    selected = verify.test_selection(Path.cwd(), [path], candidates=[path], read_file=lambda p: "")
    assert selected == {path: [{"rule": "changed"}]}


def test_scheduler_uses_the_callers_clock(monkeypatch):
    monkeypatch.setattr(review, "time", SimpleNamespace(monotonic=lambda: 0.0))
    path = "tests/harness/test_selection_followup.py"
    assessment = recorded_assessment(monkeypatch,
                                     report({"setup": "passed", "call": "passed", "teardown": "passed"}),
                                     lambda *a, **kw: ([path], 0))
    assert any(row["tier"] == 2 and row["verdict"] == "passed" for row in assessment["scope"]["checks_run"])


def test_named_bundle_keeps_authoritative_test_results_without_claiming_loading(monkeypatch):
    assert _bundle_first(monkeypatch, None, clean("pass", **COUNTED))


def test_a_per_file_failure_replays_only_the_file_that_owns_it(monkeypatch):
    # A legacy injected runner may return a wider report. Its failure still belongs to the named file.
    from g6.harness.workflow import evidence

    monkeypatch.setattr(evidence, "capture_sources", lambda *a: {})
    replayed = []
    monkeypatch.setattr(review, "_execute", lambda root, ids, **kw: replayed.extend(ids) or {
        ids[0]: {"verdict": "not_run", "baseline": "failed"}})
    unknowns, reasons = [], []
    name = GitName(b"test_calc.py")
    review._on_base(Path.cwd(), SimpleNamespace(sources=()), [name], report(FAILED),
                    review.time.monotonic() + 30, [], unknowns, lambda *a, **kw: reasons.append(a), stated=[],
                    observed=[])
    assert replayed == [name]
    assert not reasons
    assert "did not pass at the base commit either" in unknowns[0]


def test_renderer_derives_the_complete_selection_ledger(monkeypatch):
    # LEAD NOTE (2026-12-05): the review's follow-up (716a4b2f) reads change.repo
    got = review._reply(SimpleNamespace(files=(), base_commit="a" * 40, repo=Path.cwd()), [], [], [], [],
                        [{"tier": 2, "check": "test_one.py", "reason": "time budget"}], [], {}, {}, [],
                        "a" * 64, "", {}, review.time.monotonic())
    assessment = got["assessment"]
    rendered = patch_report.render(assessment)
    assert assessment["report"] == rendered
    assert "test_one.py: not run (time budget)" in rendered
    assert "Selected tests (static imports;" in rendered


def recorded_assessment(monkeypatch, raw, select):
    """Keep the review's real selection, report and issuer paths; inject all repository I/O."""
    from g6.harness import change_map, library_review_gate
    from g6.harness.workflow import evidence

    path = "tests/harness/test_selection_followup.py"
    monkeypatch.setattr(rt, "related_texts", lambda *a: ({}, {}))
    monkeypatch.setattr(rt, "test_related", lambda *a: [])
    monkeypatch.setattr(rt, "loadable_changes", lambda *a: {})
    monkeypatch.setattr(rt, "ignored_inputs", lambda *a: rt.Ignored((), {}, True))
    monkeypatch.setattr(rt, "diff_text", lambda *a: "")
    monkeypatch.setattr(rt, "derive_tests", select)
    monkeypatch.setattr(library_review_gate, "apply_review", lambda *a: None)
    monkeypatch.setattr(evidence, "capture_sources", lambda *a: {})
    monkeypatch.setattr(review, "_check_shas", lambda *a: {})
    monkeypatch.setattr(review, "_execute", lambda *a, **kw: raw)
    monkeypatch.setattr(review, "_at_base", lambda *a: [])
    monkeypatch.setattr(review, "_run_again", lambda *a: {})
    monkeypatch.setattr(review, "_closing", lambda *a, **kw: ({}, [], {}))
    monkeypatch.setattr(review, "_gate", lambda *a: {"receipts": [], "findings": []})
    monkeypatch.setattr(review, "_change_neighbourhood", lambda *a, **kw: change_map.empty())
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    return review._assess(Path.cwd(), change, [], [path], [], {}, {}, "a" * 64, "sum", "", {},
                          deadline=review.time.monotonic() + 30, limit=review.time.monotonic() + 40,
                          started=review.time.monotonic())["assessment"]


def test_selection_read_errors_are_activity_errors(monkeypatch):
    def unreadable(*a, **kw):
        raise OSError("synthetic selection read failure")

    assessment = recorded_assessment(monkeypatch, report({"setup": "passed", "call": "passed", "teardown": "passed"}),
                                     unreadable)
    assert any(row.get("stage") == "selecting tests" and row["result"] == "error"
               for row in assessment["completion"]["activities"])


def test_repeated_foreign_loading_has_one_unknown_per_source(monkeypatch):
    raw = {**report({"setup": "passed", "call": "passed", "teardown": "passed"}),
           "loaded_complete": True, "loaded_outside": {"calc": "/elsewhere/calc.py"}}
    assessment = recorded_assessment(monkeypatch, raw,
                                     lambda *a, **kw: (["tests/harness/test_selection_followup.py"], 0))
    unknowns = [text for text in assessment["unknowns"] if "/elsewhere/calc.py" in text]
    assert len(unknowns) == 1


def test_inside_loading_field_is_classified_and_strict():
    from tests.harness.test_runner_report_schema import observation_fields
    from tests.harness.test_the_phase_reading_is_total import plugin_fields, producer_fields

    assert set(rt.REPORT_FIELDS) == producer_fields() | set(plugin_fields()) | observation_fields()
    raw = report({"setup": "passed", "call": "passed", "teardown": "passed"})
    assert rt.read_report({**raw, "loaded_inside": {"calc": "calc.py"}}).valid
    for wrong in (None, False, [], {"calc": False}, {1: "calc.py"}):
        assert not rt.read_report({**raw, "loaded_inside": wrong}).valid


def test_recorded_security_failure_belongs_to_its_selected_file(monkeypatch):
    from tests.harness.test_patch_review_security import FAILING, _tier2

    _tier2(monkeypatch, FAILING)
    calc = review._execute(Path.cwd(), ["test_calc.py"], timeout_s=5)
    more = review._execute(Path.cwd(), ["test_more.py"], timeout_s=5)
    assert rt.established(calc).of() == rt.PASSED
    assert rt.established(more).of() == rt.FAILED


@pytest.mark.parametrize("state", ["own", "degraded", "unreadable", "loading_unknown", "foreign_code",
                                   "no_result", "empty_pass", "incomplete"])
def test_followup_base_reserves_every_unestablished_reading(monkeypatch, state):
    from tests.harness.test_patch_review import result
    from tests.harness.test_selection_repair1 import PATH, assessment

    inventory = {"loaded_complete": True, "loaded_inside": {"calc": "calc.py"}, "loaded_outside": {}}
    baseline = {**result(failed=[PATH + "::test_bad"]), **inventory}
    if state == "degraded":
        baseline["degraded"] = True
    elif state == "unreadable":
        baseline["test_outcomes"] = None
    elif state == "loading_unknown":
        baseline["loaded_complete"] = False
    elif state == "foreign_code":
        baseline["loaded_outside"] = {"calc": "elsewhere/calc.py"}
    elif state == "no_result":
        baseline = {**result(verdict="timed_out"), **inventory, "degraded": False}
    elif state == "empty_pass":
        baseline = {**result(), **inventory}
    elif state == "incomplete":
        baseline = {**result(failed=[PATH + "::test_bad"], messages={"tests/test_stopped.py": "collection stopped"},
                             collection_stopped=True), **inventory}
    reading = rt.established(baseline, sources=("calc.py",))
    assert reading.of() == (rt.FAILED if state == "own" else "unknown")
    if state == "incomplete":
        assert reading.report.valid and reading.withheld == "incomplete"

    @contextmanager
    def copy(*args, **kwargs):
        yield Path.cwd()

    @contextmanager
    def restore(*args, **kwargs):
        yield

    monkeypatch.setattr(rt, "repository_copy", copy)
    monkeypatch.setattr(rt, "_base_revision", restore)
    monkeypatch.setattr(rt, "interpreter", lambda repo: "recorded-python")
    calls = []
    monkeypatch.setattr(rt, "_run", lambda *args, **kwargs: calls.append(args) or baseline)
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {PATH: "import calc\n"}, {},
                       ("calc.py",), ())
    replay = rt.run_before(change, timeout_s=3)[PATH]
    assert len(calls) == 1 and replay["verdict"] == "not_run"
    expected = "" if state == "own" else reading.withheld or "no_result"
    assert replay.get("baseline_withheld", "") == expected
    got, _ = assessment(monkeypatch, [PATH], {**result(failed=[PATH + "::test_bad"]), **inventory}, replay=replay)
    codes = {reason["code"] for reason in got["reasons"]}
    if state == "own":
        assert got["outcome"] == "supported_within_scope" and "derived_test_not_compared" not in codes
        assert any("did not pass at the base commit either" in text for text in got["unknowns"])
    else:
        assert got["outcome"] == "insufficient_evidence" and "derived_test_not_compared" in codes
        assert not any("did not pass at the base commit either" in text for text in got["unknowns"])


@pytest.mark.parametrize("omitted", [False, True], ids=["fully_read", "unread_file"])
def test_followup_empty_review_selection_qualifies_unread_files(monkeypatch, omitted):
    from tests.harness.test_selection_repair1 import assessment

    selected = rt.TestSelection({}, rt.MAX_DERIVED)
    selected.not_read = {"test_big.py": "exceeds 1000000 bytes; not read"} if omitted else {}
    got, _ = assessment(monkeypatch, selected, {})
    words = " ".join(row["reason"] for row in got["scope"]["checks_skipped"] if row["tier"] == 2)
    if omitted:
        assert "no test was selected" in words and "not read" in words
        assert "no other test file touches" not in words
        assert "test_big.py: exceeds 1000000 bytes; not read" in got["unknowns"]
    else:
        assert words == "no other test file touches a changed module"


@pytest.mark.parametrize("started", [False, True], ids=["never_started", "started_timeout"])
def test_followup_timeout_audit_names_unfinished_execution(started):
    from tests.harness.test_patch_review import result

    path = "tests/test_calc.py"
    raw = ({**result([path + "::test_ok"], verdict="timed_out"), "loaded_complete": True,
            "loaded_inside": {"calc": "calc.py"}, "loaded_outside": {}} if started else
           rt._not_run_report("time budget"))
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    assert rt.read_report(raw).valid and bool(rt.read_report(raw).started) == started
    notes = rt.selection_audit(change, {path: raw})
    assert notes == [f"{path}: unfinished; no result (time budget)" if started else
                     f"{path}: not run (time budget)"]


@pytest.mark.parametrize("passing_sibling", [False, True])
def test_followup_g6check_names_only_failing_selected_files(monkeypatch, passing_sibling):
    from tests.harness.test_patch_review import result
    from validation.v7_swebench import g6check

    good, bad, other_bad = "tests/test_good.py", "tests/test_bad.py", "tests/test_other_bad.py"
    selected = [good, bad, other_bad] if passing_sibling else [bad]
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, (), ())
    monkeypatch.setattr(rt, "checked_repo", lambda repo: Path.cwd())
    monkeypatch.setattr(rt, "change", lambda *args: change)
    monkeypatch.setattr(rt, "diff_text", lambda *args: "")
    monkeypatch.setattr(rt, "derive_tests", lambda *args: (selected, 0))

    def run(repo, ids, **kwargs):
        return result([good + "::test_ok"]) if ids == [good] else result(failed=[ids[0] + "::test_bad"])

    got = g6check.check(Path.cwd(), run_tests=run)
    words = next(finding["said"] for finding in got["findings"] if finding["check"] == "visible_tests")
    assert got["flag"] and bad in words and good not in words
    if passing_sibling:
        assert got["replies"]["selected_runs"][good]["verdict"] == rt.PASSED
        assert other_bad in words


@pytest.mark.parametrize("mode", ["owned", "wide", "later_pass", "prefixed"],
                         ids=["owned_control", "passing_file_in_failed_run", "failure_before_later_pass", "rootdir"])
def test_followup_failure_names_use_identities_from_every_report(monkeypatch, mode):
    from tests.harness.test_patch_review import result
    from validation.v7_swebench import g6check

    good, bad = "tests/test_good.py", "tests/test_bad.py"
    selected = [bad] if mode == "owned" else [good, bad]
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, (), ())
    monkeypatch.setattr(rt, "checked_repo", lambda repo: Path.cwd())
    monkeypatch.setattr(rt, "change", lambda *args: change)
    monkeypatch.setattr(rt, "diff_text", lambda *args: "")
    monkeypatch.setattr(rt, "derive_tests", lambda *args: (selected, 0))

    def run(repo, ids, **kwargs):
        if mode == "later_pass" and ids == [bad]:
            return result([bad + "::test_bad"])
        if mode == "prefixed":
            return {**result(["test_good.py::test_ok"], failed=["test_bad.py::test_bad"]), "rootdir": "tests"}
        return result([good + "::test_ok"] if ids == [good] else [], failed=[bad + "::test_bad"])

    got = g6check.check(Path.cwd(), run_tests=run)
    words = next(row["said"] for row in got["findings"] if row["check"] == "visible_tests")
    assert got["flag"] and bad in words
    assert good not in words


@pytest.mark.parametrize("state", ["empty", "setup", "timeout", "passed", "failed"])
def test_followup_reserved_base_words_preserve_recorded_result(monkeypatch, state):
    from tests.harness.test_patch_review import result
    from tests.harness.test_selection_repair1 import PATH, assessment

    node = PATH + "::test_bad"
    inventory = {"loaded_complete": True, "loaded_inside": {"calc": "calc.py"}, "loaded_outside": {}}
    baseline = {**result([node] if state == "passed" else [],
                         failed=[node] if state in {"setup", "failed"} else [],
                         verdict="timed_out" if state == "timeout" else None), **inventory}
    if state == "setup":
        baseline["test_outcomes"][node] = {"setup": "failed", "teardown": "passed"}
        baseline["failed_ids"] = []
        baseline["setup_errors"] = {node: "fixture failed"}
    assert rt.read_report(baseline).valid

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
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {PATH: "import calc\n"}, {},
                       ("calc.py",), ())
    replay = rt.run_before(change, timeout_s=3)[PATH]
    got, _ = assessment(monkeypatch, [PATH], {**result(failed=[node]), **inventory}, replay=replay)
    details = [row["detail"] for row in got["reasons"] if row["code"] == "derived_test_not_compared"]
    if state == "failed":
        assert got["outcome"] == "supported_within_scope" and not details
        assert any("did not pass at the base commit either" in text for text in got["unknowns"])
        return
    assert got["outcome"] == "insufficient_evidence" and len(details) == 1
    text = details[0]
    if state in {"empty", "setup"}:
        assert "passing run at the base commit" not in text
        assert "the run's verdict is neither a pass nor a failure" not in text
        assert "authoritatively" in text
        if state == "setup":
            assert "failure" in text
    elif state == "timeout":
        assert "the run's verdict is neither a pass nor a failure" in text
    else:
        assert "passed when replayed in a copy" in text
