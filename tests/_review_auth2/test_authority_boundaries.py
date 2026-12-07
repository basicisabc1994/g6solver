"""Review 2: authority checks with no host program, filesystem fixture or model.

Inputs below are synthetic proposed records.  The real prepare/apply/reply path
decides their authority; only the admissions file read is supplied in memory.
"""
from copy import deepcopy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import authority as a, change_map, patch_report, patch_review as pr
from g6.workforce import repo_tests


def record(kind="symptom", base="failed", patch="passed", **changes):
    value = {
        "probe": {"id": "example", "kind": kind, "path": "test_probe.py",
                  "quotes": [] if kind == "kept" else ["Addition returns the sum."],
                  "target": "calc.add", "rationale": "Exercise the stated example."},
        "quotes_verified": True, "base": base, "patch": patch,
        "receipts": {"base": "x", "patch": "x"}, "written_by": "investigator", "round": 0,
    }
    value.update(changes)
    return value


def entry(kind="symptom", **changes):
    return {"class": kind, "false_alarms": 1, "n": 60, "wilson_95_upper": .09,
            "calibration_digest": "a" * 64, "date": "2026-11-29", **changes}


def prepared(monkeypatch, value, table="[]"):
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: table)
    return a.prepare({"results": [{"requirement_id": "R1", "result": value}]}, ["R1"])


def reply(readings=(), *, written=True, self_checked=("R1",), check_verdict="passed"):
    reqs = [{"id": "R1", "text": "Addition returns the sum.", "kind": "requirement",
             "provenance": "stated", "status": pr.PASSED_ON_CHECKS if check_verdict == "passed" else pr.FAILED,
             "checks": [{"id": "test_calc.py", "provenance": "stated", "verdict": check_verdict}]}]
    reasons, defects = [], []
    remaining = pr._apply_investigation(readings, reqs, reasons, defects, list(self_checked))
    if remaining:
        reasons.append({"stage": "evidence", "code": pr.SELF_CHECKED,
                        "detail": pr.SELF_CHECKED_DETAIL.format(ids=", ".join(remaining))})
    got = pr._reply(SimpleNamespace(files=("calc.py",), base_commit="a" * 40), reqs, reasons, [], [], [], [],
                    {}, {}, [], "b" * 64, "", {}, pr.time.monotonic(), defects=defects,
                    issuer_inputs={"check_sha": {"test_calc.py": "c" * 64}, "written": lambda _: written,
                                   **({"investigation": readings} if readings else {})})
    assert got["completion_state"] == "qualified-draft"
    assert got["merge"]["status"] == "requires_separate_approval"
    return got["assessment"]


@pytest.mark.parametrize("kind", ["symptom", "variant", "sibling", "kept"])
def test_unbound_receipts_never_accuse_even_when_the_class_is_admitted(monkeypatch, kind):
    value = record(kind, "passed" if kind == "kept" else "failed", "failed")
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: json.dumps([entry(kind)]))
    readings = a.prepare({"results": [{"requirement_id": "R1", "result": value,
                                      "target_in_scope": False}]}, ["R1"])
    got = reply(readings)
    assert all(row.get("receipt") != "x" for row in got["scope"]["receipts"])
    assert got["outcome"] != pr.DEFECT, got["completion"]["defects_reproduced"]


def test_unbound_receipt_control_missing_receipt_never_accuses(monkeypatch):
    readings = prepared(monkeypatch, record(patch="failed", receipts={"base": "x", "patch": None}),
                        json.dumps([entry()]))
    assert reply(readings)["outcome"] == pr.INSUFFICIENT


def test_model_kind_alone_cannot_lift_support(monkeypatch):
    variant = reply(prepared(monkeypatch, record("variant")))
    symptom = reply(prepared(monkeypatch, record("symptom")))
    assert variant["outcome"] == pr.INSUFFICIENT
    assert symptom["outcome"] == variant["outcome"], symptom["report"]


def test_kind_control_non_symptom_labels_leave_the_abstention(monkeypatch):
    for kind in ("variant", "sibling"):
        assert reply(prepared(monkeypatch, record(kind)))["outcome"] == pr.INSUFFICIENT


def test_lift_report_does_not_say_unchanged_checks_were_written_with_patch(monkeypatch):
    got = reply(prepared(monkeypatch, record()), written=False, self_checked=())
    assert got["outcome"] == pr.SUPPORTED
    assert "stated checks were written with the patch" not in got["report"], got["report"]


def test_lift_report_control_patch_authored_checks_are_described_as_authored(monkeypatch):
    # LEAD NOTE 2026-12-02 (ruling F2): a lift needs admission like an accusation, so the control admits the class.
    got = reply(prepared(monkeypatch, record(), json.dumps([entry()])), written=True)
    assert "stated checks were written with the patch" in got["report"]


def test_deeply_nested_admissions_return_a_blocked_reply(monkeypatch):
    depth = sys.getrecursionlimit() + 100
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: "[" * depth + "]" * depth)
    got = pr.review_patch("unused", task="Addition returns the sum.",
                          requirements=[{"id": "R1", "text": "Addition returns the sum.", "checks": []}],
                          investigation={"results": [{"requirement_id": "R1", "result": record()}]})
    assert got["completion_state"] == "blocked-escalated"


def test_deep_admissions_control_invalid_json_returns_a_blocked_reply(monkeypatch):
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: "[")
    got = pr.review_patch("unused", task="Addition returns the sum.",
                          requirements=[{"id": "R1", "text": "Addition returns the sum.", "checks": []}],
                          investigation={"results": [{"requirement_id": "R1", "result": record()}]})
    assert got["completion_state"] == "blocked-escalated"
    assert "Expecting value" in got["error"]


@pytest.mark.parametrize("hidden", ['"variant"', '"symtpom"', '3'])
def test_duplicate_class_fields_refuse_the_entire_admissions_file(monkeypatch, hidden):
    text = json.dumps([entry()]).replace('"class": "symptom"', f'"class": {hidden}, "class": "symptom"')
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: text)
    with pytest.raises(ValueError):
        a.load_classes()


def test_duplicate_class_control_duplicate_entries_are_refused(monkeypatch):
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: json.dumps([entry(), entry()]))
    with pytest.raises(ValueError):
        a.load_classes()


def test_duplicate_class_control_one_valid_field_is_accepted(monkeypatch):
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: json.dumps([entry()]))
    assert set(a.load_classes()) == {"symptom"}


@pytest.mark.parametrize("table", ["[]", '[{"class":"symtpom"}]', '[{"class":3}]', '{}', 'null'])
def test_missing_misspelled_and_mistyped_classes_do_not_accuse(monkeypatch, table):
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: table)
    try:
        readings = a.prepare({"results": [{"requirement_id": "R1", "result": record(patch="failed")}]}, ["R1"])
    except ValueError:
        return
    assert reply(readings)["outcome"] != pr.DEFECT


@pytest.mark.parametrize("failure", [FileNotFoundError("missing table"), PermissionError("unreadable table"),
    UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")])
def test_unreadable_admissions_control_blocks_before_repository_access(monkeypatch, failure):
    def unreadable(*args, **kwargs):
        raise failure
    monkeypatch.setattr(Path, "read_text", unreadable)
    got = pr.review_patch("unused", task="Addition returns the sum.",
                          requirements=[{"id": "R1", "text": "Addition returns the sum.", "checks": []}],
                          investigation={"results": [{"requirement_id": "R1", "result": record()}]})
    assert got["completion_state"] == "blocked-escalated"
    assert str(failure) in got["error"]


@pytest.mark.parametrize("value", [record(), record(patch="failed"), record(base="passed", patch="failed"),
                                   record(base="error")])
def test_repository_checks_and_certificate_do_not_absorb_investigator_evidence(value):
    before = reply()
    got = reply([a.classify(value, requirement="R1", admitted=True)])
    assert got["requirements"][0]["checks"] == before["requirements"][0]["checks"]
    assert got["requirement_evidence"] == before["requirement_evidence"]


def test_repository_failure_is_not_lifted_by_an_investigator_pass():
    reqs = [{"id": "R1", "status": pr.FAILED, "checks": [{"id": "test_calc.py", "verdict": "failed"}]}]
    original = deepcopy(reqs)
    reasons, defects = [], []
    pr._apply_investigation([a.classify(record(), requirement="R1")], reqs, reasons, defects, [])
    assert reqs == original and not reasons and not defects


def test_report_is_additive_and_does_not_decide_fields(monkeypatch):
    readings = prepared(monkeypatch, record(patch="failed"), json.dumps([entry()]))
    got = reply(readings)
    original = deepcopy(got)
    patch_report.safe_render(got)
    assert got == original


@pytest.fixture
def public_review(monkeypatch):
    """The public entry with recorded repository runs; no scratch repo is made."""
    root = Path(__file__).resolve().parents[2]
    node = "tests/_review_auth2/test_authority_boundaries.py::test_kind_control_non_symptom_labels_leave_the_abstention"
    change = repo_tests.Change(root, "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, (), ())
    monkeypatch.setattr(repo_tests, "checked_repo", lambda _: root)
    monkeypatch.setattr(repo_tests, "snapshot", lambda _: {})
    monkeypatch.setattr(repo_tests, "change", lambda *args: change)
    monkeypatch.setattr(repo_tests, "test_related", lambda *args: [])
    monkeypatch.setattr(repo_tests, "related_texts", lambda *args: ({}, {}))
    monkeypatch.setattr(repo_tests, "loadable_changes", lambda *args: {})
    monkeypatch.setattr(repo_tests, "ignored_inputs", lambda *args: repo_tests.Ignored((), {}, True))
    monkeypatch.setattr(repo_tests, "diff_text", lambda *args: "")
    monkeypatch.setattr(repo_tests, "derive_tests", lambda *args: ([], 0))
    monkeypatch.setattr(pr, "_at_base", lambda *args: [])
    monkeypatch.setattr(pr, "_run_again", lambda *args: {})
    monkeypatch.setattr(pr, "_change_neighbourhood", lambda *args, **kwargs: change_map.empty())
    monkeypatch.setattr(pr, "_gate", lambda *args: {"receipts": [{"receipt_status": "matched"}], "findings": []})
    monkeypatch.setattr(pr, "_closing", lambda *args, **kwargs: ({node: True}, ["R1"], {}))
    run = {"verdict": "passed", "passed": 1, "failed": 0, "not_passed": 0, "total": 1,
           "said": "", "rootdir": "", "output": "", "seconds": 0.0, "command": "pytest",
           "test_outcomes": {node: {"setup": "passed", "call": "passed", "teardown": "passed"}},
           "collected_ids": [node], "omitted_ids": [], "failed_ids": [], "setup_errors": {}, "changed": []}
    monkeypatch.setattr(pr, "_execute", lambda *args, **kwargs: deepcopy(run))
    def review(value=None):
        return pr.review_patch(root, task="Addition returns the sum.",
            requirements=[{"id": "R1", "text": "Addition returns the sum.", "checks": [node]}],
            investigation=value)
    return review


def test_public_entry_does_not_accuse_on_invented_receipts(public_review, monkeypatch):
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: json.dumps([entry()]))
    got = public_review({"results": [{"requirement_id": "R1", "result": record(patch="failed")}]})
    assert got["completion_state"] == "qualified-draft", got
    assessment = got["assessment"]
    assert all(r.get("receipt") != "x" for r in assessment["scope"]["receipts"])
    assert assessment["outcome"] != pr.DEFECT, assessment["reasons"]


def test_public_entry_control_plain_review_retains_authorship_abstention(public_review):
    got = public_review()
    assert got["completion_state"] == "qualified-draft", got
    assert got["assessment"]["outcome"] == pr.INSUFFICIENT
    assert pr.SELF_CHECKED in {r["code"] for r in got["assessment"]["reasons"]}


def test_public_entry_does_not_let_model_kind_alone_raise_support(public_review, monkeypatch):
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: "[]")
    def review_as(kind):
        return public_review({"results": [{"requirement_id": "R1", "result": record(kind)}]})["assessment"]
    variant, symptom = review_as("variant"), review_as("symptom")
    assert variant["outcome"] == pr.INSUFFICIENT
    # LEAD NOTE 2026-12-02 (ruling F2): a model label alone never lifts, so the authorship abstention stays.
    assert pr.SELF_CHECKED in {r["code"] for r in symptom["reasons"]}
    assert symptom["outcome"] == variant["outcome"]


def test_public_off_and_empty_investigation_match_every_field(public_review, monkeypatch):
    from uuid import UUID
    monkeypatch.setattr(pr.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(pr.uuid, "uuid4", lambda: UUID(int=1))
    before = public_review()
    assert public_review({"results": []}) == before
