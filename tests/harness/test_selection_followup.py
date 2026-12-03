"""Recorded and in-memory controls for the per-file selection integration."""
from pathlib import Path
from types import SimpleNamespace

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
    got = review._reply(SimpleNamespace(files=(), base_commit="a" * 40), [], [], [], [],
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
