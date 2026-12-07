# SPDX-License-Identifier: Apache-2.0
"""Review auth1, part 1 (probe authority): one failing test per finding, each beside a passing control.

Synthetic records only, through the public review entry with recorded runs (the fixture of
tests/harness/test_investigation_authority.py, repeated here because test files cannot import one another).
"""
from copy import deepcopy
import json

import pytest

from g6.harness import authority
from g6.harness import patch_review as pr
from g6.harness import verification_search
from g6.workforce import repo_tests

NODE = "test_calc.py::test_add"


def record(kind="symptom", base="failed", patch="passed", pid="example", path=None, **changes):
    value = {
        "probe": {"id": pid, "kind": kind, "path": path or f"test_probe_{pid}.py",
                  "quotes": [] if kind == "kept" else ["Addition returns the sum."],
                  "target": "calc.add", "rationale": "Exercise the stated example."},
        "quotes_verified": True, "base": base, "patch": patch,
        "receipts": {"base": "base-receipt", "patch": "patch-receipt"},
        "written_by": "investigator", "round": 0,
    }
    value.update(changes)
    return value


def bound(*values, requirement="R1"):
    return {"results": [{"requirement_id": requirement, "result": value} for value in values]}


# LEAD NOTE 2026-11-30 (ruling D-1, option b): a probe the model labelled `symptom` accuses only when a `symptom`
# class is admitted, exactly as a variant or a sibling does. The findings below that need an investigator DEFECT
# to exist (A4, A5, A8) therefore admit the class through the trusted fixture hook; what each asserts about the
# defect is unchanged.
def _admitting_symptom(tmp_path, *values, requirement="R1"):
    table = tmp_path / "lead_symptom_classes.json"
    table.write_text(json.dumps([_entry(**{"class": "symptom"})]), encoding="utf-8")
    value = bound(*values, requirement=requirement)
    value["classes_path"] = table
    # LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched in G6's receipt store
    value.update(_DIGESTS)
    return value


# LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched in G6's receipt store against the
# digests G6's own base and patch runs began on. The review fixture stands in for that store: it matches only the
# literal receipts of `record` against these two digests, which only the callers that admit a class pass.
_DIGESTS = {"base_digest": "b" * 64, "patch_digest": "d" * 64}


def _store_matching_the_literal_receipts(monkeypatch):
    from g6.workforce import receipt_store

    pairs = {("base-receipt", _DIGESTS["base_digest"]), ("patch-receipt", _DIGESTS["patch_digest"])}
    monkeypatch.setattr(receipt_store, "check", lambda receipt, *, artifact_digest: (
        (receipt_store.MATCHED, {}) if (receipt, artifact_digest) in pairs else (receipt_store.UNKNOWN, None)))


@pytest.fixture
def review(tmp_path, monkeypatch):
    (tmp_path / "calc.py").write_text("def add(a, b): return a + b\n", encoding="utf-8", newline="\n")
    (tmp_path / "test_calc.py").write_text("def test_add(): assert True\n", encoding="utf-8", newline="\n")
    change = repo_tests.Change(tmp_path, "HEAD", "a" * 40, "a" * 40, ("calc.py", "test_calc.py"), {}, {}, (), ())
    monkeypatch.setattr(repo_tests, "checked_repo", lambda _: tmp_path)
    monkeypatch.setattr(repo_tests, "snapshot", lambda _: {})
    monkeypatch.setattr(repo_tests, "change", lambda *_: change)
    monkeypatch.setattr(repo_tests, "test_related", lambda *_: [])
    monkeypatch.setattr(repo_tests, "related_texts", lambda *_: ({}, {}))
    monkeypatch.setattr(repo_tests, "loadable_changes", lambda *_: {})
    monkeypatch.setattr(repo_tests, "ignored_inputs", lambda _: repo_tests.Ignored((), {}, True))
    monkeypatch.setattr(repo_tests, "diff_text", lambda _: "")
    monkeypatch.setattr(repo_tests, "derive_tests", lambda _: ([], 0))
    monkeypatch.setattr(pr, "_at_base", lambda *args: [])
    monkeypatch.setattr(pr, "_run_again", lambda *args: {})
    monkeypatch.setattr(pr, "_change_neighbourhood", lambda *args, **kwargs: __import__(
        "g6.harness.change_map", fromlist=["empty"]).empty())
    run = {"verdict": "passed", "passed": 1, "failed": 0, "not_passed": 0, "total": 1, "said": "", "rootdir": "",
           "test_outcomes": {NODE: {"setup": "passed", "call": "passed", "teardown": "passed"}},
           "collected_ids": [NODE], "omitted_ids": [], "failed_ids": [], "setup_errors": {},
           "changed": [], "degraded": False, "seconds": 0.0, "command": "pytest", "output": ""}
    monkeypatch.setattr(pr, "_execute", lambda *args, **kwargs: deepcopy(run))
    _store_matching_the_literal_receipts(monkeypatch)   # LEAD NOTE 2026-12-02 (ruling F1): see _DIGESTS

    def call(requirements=None, **kwargs):
        return pr.review_patch(
            tmp_path, task="Addition returns the sum.",
            requirements=requirements or [{"id": "R1", "text": "Addition returns the sum.", "checks": [NODE]}],
            **kwargs)
    return call


# --- A1: a probe G6 saw pass at the base commit and fail on the patch is dropped when its kind says "symptom" -------

def test_a1_probe_that_regressed_on_the_patch_never_leaves_the_patch_supported(review):
    got = review(investigation=bound(record("symptom", "failed", "passed", pid="a"),
                                     record("symptom", "passed", "failed", pid="b")))
    assessment = got["assessment"]
    # b passed at the base commit and fails on the patch, on G6's own runs: a regression, at the least a question
    assert assessment["outcome"] != "supported_within_scope", assessment["unknowns"]


def test_a1_control_the_same_observation_under_another_kind_is_a_question(review):
    got = review(investigation=bound(record("symptom", "failed", "passed", pid="a"),
                                     record("variant", "passed", "failed", pid="b")))
    assert got["assessment"]["outcome"] == "insufficient_evidence"


# --- A2: the kind is a field the investigator writes, and it alone decides whether a failure accuses ---------------

def test_a2_a_field_the_model_writes_does_not_change_what_identical_runs_may_count_as():
    as_symptom = authority.classify(record("symptom", "failed", "failed"), requirement="R1")
    as_variant = authority.classify(record("variant", "failed", "failed"), requirement="R1")
    # same runs, same receipts, same verified quotes, nothing admitted (the shipped table is empty)
    assert as_symptom["disposition"] == as_variant["disposition"], (as_symptom["code"], as_variant["code"])


def test_a2_control_two_unadmitted_rule_kinds_read_alike():
    as_sibling = authority.classify(record("sibling", "failed", "failed"), requirement="R1")
    as_variant = authority.classify(record("variant", "failed", "failed"), requirement="R1")
    assert as_sibling["disposition"] == as_variant["disposition"] == "question"
    assert authority.load_classes() == {}


# --- A3: a receipt is any text; nothing ties it to a run of this review, yet it accuses -----------------------------

def test_a3_a_receipt_g6_cannot_tie_to_a_run_never_accuses(review):
    # LEAD NOTE 2026-11-30 (rulings D-1 option b, D-4 option a): this passes because nothing is admitted, so the
    # record is a question; no receipt check makes it pass. With a class admitted the same receipts accuse: that
    # is the stated Limit until the review wiring binds receipts to its own runs. The assertions are unchanged.
    # LEAD NOTE 2026-12-02 (ruling F1): superseded: with a class admitted these receipts do not accuse either, as
    # G6's receipt store matches neither of them (tests/harness/test_investigation_authority_repair2.py).
    value = record("symptom", "failed", "failed", receipts={"base": "x", "patch": "x"})
    got = review(investigation=bound(value))
    known = {r.get("receipt") for r in got["assessment"]["scope"]["receipts"]}
    assert "x" not in known   # the review itself holds no run with this receipt
    assert got["assessment"]["outcome"] != "defect_detected"


def test_a3_control_a_missing_receipt_never_accuses(review):
    value = record("symptom", "failed", "failed", receipts={"base": "x", "patch": None})
    assert review(investigation=bound(value))["assessment"]["outcome"] == "insufficient_evidence"


# --- A4: an investigator finding rewrites the issuer's standard and enters it as the repository's stated check ------

def _certificate(got):
    return got["assessment"]["requirement_evidence"]["certificate"]


def test_a4_an_investigator_finding_leaves_the_issuers_standard_as_stated(review, tmp_path):
    stated = _certificate(review())
    accused = _certificate(review(investigation=_admitting_symptom(tmp_path, record("symptom", "failed", "failed"))))
    # "the optional review-only context ... is removed before issuance" (patch_review._reply)
    assert accused["standard_sha"] == stated["standard_sha"]
    assert not [c for c in accused["checks"] if "test_probe_example.py" in c["check_id"]
                and c["author"] == "the repository"]


def test_a4_control_a_question_leaves_the_issuers_standard_as_stated(review):
    stated = _certificate(review())
    asked = _certificate(review(investigation=bound(record("variant", "failed", "failed"))))
    assert asked["standard_sha"] == stated["standard_sha"]
    assert asked["checks"] == stated["checks"]


# --- A5: the report says an investigator defect was "not run at the base commit" and names a command it lacks -------

def _finding_lines(got):
    report = got["assessment"]["report"]
    section = report.split("## Reproduced findings", 1)[1].split("##", 1)[0]
    return section


def test_a5_the_report_of_an_investigator_defect_says_what_ran(review, tmp_path):
    got = review(investigation=_admitting_symptom(tmp_path, record("symptom", "failed", "failed")))
    said = _finding_lines(got)
    found = got["assessment"]["completion"]["defects_reproduced"]["stated_and_repository_checks"][0]
    assert found["reproduction"]["base"] == "failed"          # G6 ran it at the base commit, and it failed there
    how = next(line for line in said.splitlines() if "Reproduce:" in line)   # the finding's own second line
    assert "; not run at the base commit" not in how, how
    assert "reproduction.command" not in how or "command" in found["reproduction"], sorted(found["reproduction"])


def test_a5_control_the_report_names_the_investigator_defect(review, tmp_path):
    got = review(investigation=_admitting_symptom(tmp_path, record("symptom", "failed", "failed")))
    assert got["assessment"]["outcome"] == "defect_detected"
    assert "investigator_symptom_not_fixed" in _finding_lines(got)


# --- A6: a support that rests on the investigator's probe is reported as resting on an independent stated check -----

def test_a6_the_report_does_not_claim_an_independent_stated_check_it_does_not_have(review, tmp_path):
    # LEAD NOTE 2026-12-02 (ruling F2): a lift needs admission like an accusation
    got = review(investigation=_admitting_symptom(tmp_path, record("symptom", "failed", "passed")))
    assessment = got["assessment"]
    assert assessment["outcome"] == "supported_within_scope"
    # R1's only stated check was written with the patch: without the probe the review abstains on exactly that
    assert "every requirement passed a stated check the patch did not write" not in assessment["report"]


def test_a6_control_without_the_probe_the_review_abstains_on_checks_written_with_the_patch(review):
    assessment = review()["assessment"]
    assert assessment["outcome"] == "insufficient_evidence"
    assert "checks_written_with_patch" in {r["code"] for r in assessment["reasons"]}


# --- A7: investigator questions are appended after the cut to MAX_QUESTIONS ------------------------------------------

def test_a7_open_questions_stay_within_the_stated_limit(review):
    got = review(investigation=bound(*(record("variant", "failed", "failed", pid=f"q{i}") for i in range(4))))
    questions = got["assessment"]["completion"]["open_questions"]
    assert len(questions) <= verification_search.MAX_QUESTIONS, len(questions)


def test_a7_control_three_questions_are_all_kept(review):
    got = review(investigation=bound(*(record("variant", "failed", "failed", pid=f"q{i}") for i in range(3))))
    assert len(got["assessment"]["completion"]["open_questions"]) == verification_search.MAX_QUESTIONS == 3


# --- A8: a probe path that equals a stated check's id attributes the defect to every requirement stating it ---------

TWO = [{"id": "R1", "text": "Addition returns the sum.", "checks": ["test_calc.py"]},
       {"id": "R2", "text": "Addition is commutative.", "checks": ["test_calc.py"]}]


def _attributed(got):
    return got["assessment"]["completion"]["defects_reproduced"]["stated_and_repository_checks"][0]["requirements"]


def test_a8_a_defect_is_attributed_only_to_the_requirement_its_probe_was_bound_to(review, tmp_path):
    got = review(requirements=TWO, investigation=_admitting_symptom(
        tmp_path, record("symptom", "failed", "failed", path="test_calc.py")))
    assert got["assessment"]["outcome"] == "defect_detected"
    assert _attributed(got) == ["R1"]


def test_a8_control_a_probe_path_no_requirement_states_is_attributed_to_its_own(review, tmp_path):
    got = review(requirements=TWO, investigation=_admitting_symptom(
        tmp_path, record("symptom", "failed", "failed", path="test_probe.py")))
    assert _attributed(got) == ["R1"]


# --- A9: a calibration count too large for a float leaves the loader by OverflowError, past the review's refusal -----

def _entry(**changes):
    return {"class": "variant", "false_alarms": 0, "n": 60, "wilson_95_upper": 0.09,
            "calibration_digest": "a" * 64, "date": "2026-11-29", **changes}


def test_a9_an_unusable_calibration_count_is_refused_as_the_loader_refuses_the_rest(tmp_path, review):
    path = tmp_path / "classes.json"
    path.write_text(json.dumps([_entry(n=10 ** 400)]), encoding="utf-8")
    with pytest.raises(ValueError):          # parse_classes: "Refuse the entire admissions file on malformed ... entries"
        authority.load_classes(path)


def test_a9_control_a_zero_count_is_refused_with_a_value_error(tmp_path, review):
    path = tmp_path / "classes.json"
    path.write_text(json.dumps([_entry(n=0)]), encoding="utf-8")
    with pytest.raises(ValueError):
        authority.load_classes(path)
    value = bound(record("variant", "failed", "failed"))
    value["classes_path"] = path
    assert review(investigation=value)["completion_state"] == "blocked-escalated"


# --- A10: a note is added to the unknowns after the next actions were decided from them -----------------------------

def test_a10_an_investigator_note_among_the_unknowns_has_its_next_action(review, monkeypatch):
    monkeypatch.setattr(pr, "_gate", lambda *args, **kwargs: {"receipts": [{"receipt_status": "matched"}],
                                                             "findings": []})
    assessment = review(investigation=bound(record("variant", "error", "failed")))["assessment"]
    assert assessment["unknowns"] == ["example: base error; patch failed; unverified quotes or unavailable executed "
                                      "oracle/receipts"]
    assert any("Look into the unknowns yourself" in action for action in assessment["next_actions"])


def test_a10_control_with_no_unknown_there_is_no_such_action(review, monkeypatch):
    monkeypatch.setattr(pr, "_gate", lambda *args, **kwargs: {"receipts": [{"receipt_status": "matched"}],
                                                             "findings": []})
    assessment = review()["assessment"]
    assert assessment["unknowns"] == []
    assert not any("Look into the unknowns yourself" in action for action in assessment["next_actions"])


# --- controls that pin lines the project's own tests leave unpinned (each kills a surviving mutant) -----------------

@pytest.mark.parametrize("false_alarms,n", [(0, 10), (6000, 100000)])
def test_pin_control_each_half_of_the_calibration_gate_refuses_alone(false_alarms, n):
    # (0, 10): point estimate 0, Wilson upper 0.28; (6000, 100000): point estimate 0.06, Wilson upper 0.0615
    with pytest.raises(ValueError):
        authority.parse_classes([_entry(false_alarms=false_alarms, n=n)])


def test_pin_control_a_duplicate_class_or_a_bad_later_entry_refuses_the_whole_file():
    good = _entry(false_alarms=1)
    with pytest.raises(ValueError):
        authority.parse_classes([good, dict(good)])
    with pytest.raises(ValueError):
        authority.parse_classes([good, _entry(**{"class": "sibling", "n": 0})])
    assert set(authority.parse_classes([good, _entry(**{"class": "sibling"})])) == {"variant", "sibling"}


def test_pin_control_a_blank_receipt_is_no_receipt():
    value = record("symptom", "failed", "failed", receipts={"base": "  ", "patch": "patch-receipt"})
    assert authority.classify(value, requirement="R1")["disposition"] == "note"


def test_pin_control_an_admitted_kept_regression_outside_the_rule_is_a_defect_in_the_review(review, tmp_path):
    path = tmp_path / "classes.json"
    path.write_text(json.dumps([_entry(**{"class": "kept", "false_alarms": 1})]), encoding="utf-8")
    value = {"results": [{"requirement_id": "R1", "result": record("kept", "passed", "failed"),
                          "target_in_scope": False}], "classes_path": path,
             **_DIGESTS}   # LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched
    assessment = review(investigation=value)["assessment"]
    assert assessment["outcome"] == "defect_detected"
    assert "investigator_kept_regressed" in {r["code"] for r in assessment["reasons"]}


def test_pin_control_a_note_reaches_the_unknowns(review):
    assessment = review(investigation=bound(record("variant", "error", "failed")))["assessment"]
    assert any(text.startswith("example: base error; patch failed") for text in assessment["unknowns"])
