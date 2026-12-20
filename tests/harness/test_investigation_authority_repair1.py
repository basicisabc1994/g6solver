# SPDX-License-Identifier: Apache-2.0
"""Lead rulings for oracle observations, admission and review presentation."""
from copy import deepcopy
from itertools import product
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import authority as a, patch_review as pr, verification_search as vs
from g6.workforce import repo_tests
from tests.harness import test_investigation_authority as lane
from tests.harness.test_investigation_authority import (
    calibration, investigation, record,
)

review_fixture = lane.review_fixture


def readings(*values):
    return {"results": [{"requirement_id": "R1", "result": v} for v in values]}


def identified(kind="symptom", base="failed", patch="passed", pid="lift", **changes):
    value = record(kind, base, patch, **changes)
    value["probe"]["id"] = pid
    return value


def evaluated():
    return [{"id": rid, "text": "Addition returns the sum.", "kind": "change",
             "provenance": "stated", "status": pr.PASSED_ON_CHECKS,
             "checks": [{"id": "test_calc.py", "provenance": "stated", "verdict": "passed"}]}
            for rid in ("R1", "R2")]


def test_whole_oracle_grid_never_accuses_without_admission_or_drops_a_regression():
    for kind, base, patch, quotes, admitted, scope, matched in product(
            ("symptom", "variant", "sibling", "kept"), ("passed", "failed", "error", "not_run"),
            ("passed", "failed", "error", "not_run"), (False, True), (False, True), (None, False, True),
            (False, True)):
        got = a.classify(record(kind, base, patch, quotes_verified=quotes), requirement="R1",
                         admitted=admitted, target_in_scope=scope, receipts_matched=matched)
        state = (kind, base, patch, quotes, admitted, scope, matched)
        # LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched in G6's receipt store
        assert got["disposition"] != "finding" or (admitted and matched), state
        if base == "passed" and patch == "failed":
            assert got["disposition"] != "note", state
        # LEAD NOTE 2026-12-02 (ruling F2): a lift needs admission like an accusation
        assert (got["disposition"] == "positive") == (
            kind == "symptom" and base == "failed" and patch == "passed" and quotes and admitted), state


@pytest.mark.parametrize("kind", ["symptom", "variant", "sibling", "kept"])
def test_unquoted_regression_is_a_complete_question(kind):
    # LEAD NOTE 2026-12-02 (ruling F1): with the receipts matched, so only the missing quotes keep it a question
    got = a.classify(record(kind, "passed", "failed", quotes_verified=False), requirement="R1", admitted=True,
                     receipts_matched=True)
    assert got["disposition"] == "question"
    assert {"check", "intent", "result", "question", "competing_outcomes"} <= got.keys()


def test_admitted_symptom_regression_still_asks():
    # LEAD NOTE 2026-12-02 (ruling F1): with the receipts matched, so only the kind keeps it a question
    assert a.classify(record("symptom", "passed", "failed"), requirement="R1", admitted=True,
                      receipts_matched=True)["disposition"] == "question"


@pytest.mark.parametrize("count", [1, 4])
def test_questions_beside_a_lift_lower_the_outcome(review_fixture, tmp_path, count):
    lift = identified()
    # LEAD NOTE 2026-12-02 (ruling F2): a lift needs admission like an accusation
    admitting = {"classes_path": calibration(tmp_path, **{"class": "symptom"})}
    assert review_fixture(investigation={**readings(lift), **admitting})["assessment"]["outcome"] == pr.SUPPORTED
    questions = [identified("variant", "failed", "failed", pid=f"q{i}") for i in range(count)]
    got = review_fixture(investigation={**readings(lift, *questions), **admitting})["assessment"]
    assert got["outcome"] == pr.INSUFFICIENT
    assert any(r["stage"] == "evidence" and r["code"] == "investigator_question" for r in got["reasons"])
    assert len(got["completion"]["open_questions"]) == min(count, vs.MAX_QUESTIONS)
    assert len(got["completion"]["investigation"]) == count + 1


@pytest.mark.parametrize("admitted,outcome", [(False, pr.INSUFFICIENT), (True, pr.DEFECT)])
def test_symptom_admission_and_issuer_separation(review_fixture, tmp_path, monkeypatch, admitted, outcome):
    before = review_fixture()["assessment"]["requirement_evidence"]
    value = investigation(record("symptom", "failed", "failed"))
    if admitted:
        value["classes_path"] = calibration(tmp_path, **{"class": "symptom"})
        # LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched in G6's receipt store
        value = lane.bind_receipts(monkeypatch, value)
    got = review_fixture(investigation=value)["assessment"]
    assert got["outcome"] == outcome
    assert got["requirement_evidence"] == before
    if admitted:
        req = got["requirements"][0]
        assert req["status"] == pr.FAILED
        assert req["investigation_findings"][0]["code"] == a.INCOMPLETE
        assert all(c["provenance"] != "investigator" for c in req["checks"])
        report = got["report"]
        assert "Investigator probe failed" in report
        assert "base" in report and "base-receipt" in report and "patch-receipt" in report
        assert "probe's text is not in this reply" in report
        assert "not run at the base commit" not in report.split("## Reproduced findings")[1].split("##")[0]
    else:
        assert got["completion"]["open_questions"][0]["disposition"] == "question"


def test_finding_uses_binding_even_when_probe_path_collides():
    reqs, reasons, defects = evaluated(), [], []
    value = record("symptom", "failed", "failed")
    value["probe"]["path"] = "test_calc.py"
    # LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched in G6's receipt store
    reading = a.classify(value, requirement="R1", admitted=True, receipts_matched=True)
    checks = deepcopy([r["checks"] for r in reqs])
    pr._apply_investigation([reading], reqs, reasons, defects, [])
    assert [r["checks"] for r in reqs] == checks
    got = vs.completion(reqs, [], [], [], defects, None, artifact="a", base_commit="b")
    assert got["defects_reproduced"]["stated_and_repository_checks"][0]["requirements"] == ["R1"]


def test_lift_report_names_its_probe(review_fixture, tmp_path):
    # LEAD NOTE 2026-12-02 (ruling F2): a lift needs admission like an accusation
    got = review_fixture(investigation={**investigation(record()), "classes_path": calibration(
        tmp_path, **{"class": "symptom"})})["assessment"]
    assert "every requirement passed a stated check the patch did not write" not in got["report"]
    assert "stated checks were written with the patch" in got["report"]
    assert "investigator probe" in got["report"].split("## Demonstrated on the stated checks")[1].split("##")[0]


def test_positive_does_not_attach_to_a_requirement_that_did_not_pass():
    reqs, reasons = evaluated(), []
    reqs[0]["status"] = pr.NOT_ESTABLISHED
    # LEAD NOTE 2026-12-02 (ruling F2): a lift needs admission like an accusation
    pr._apply_investigation([a.classify(record(), requirement="R1", admitted=True)], reqs, reasons, [], ["R1"])
    assert "investigation_evidence" not in reqs[0]
    assert not any(r["code"] == a.FIXED for r in reasons)


def test_every_oracle_defect_code_is_a_review_defect():
    assert a.DEFECT_CODES <= pr.DEFECT_CODES


def test_unfinished_closing_applies_no_reading(review_fixture, monkeypatch):
    monkeypatch.setattr(pr, "_closing", lambda *args, **kwargs: ({}, [], None))
    got = review_fixture(investigation=readings(identified(), identified(
        "variant", "failed", "failed", pid="question")))["assessment"]
    assert not any(r["code"] in {a.FIXED, "investigator_question"} for r in got["reasons"])
    assert all("investigation_evidence" not in r for r in got["requirements"])
    assert got["completion"]["open_questions"] == []
    assert got["completion"]["defects_reproduced"]["stated_and_repository_checks"] == []


def test_non_normative_binding_is_refused(review_fixture, monkeypatch):
    original = pr._inputs
    def non_normative(*args, **kwargs):
        stated, *rest = original(*args, **kwargs)
        return [r.model_copy(update={"provenance": "model_hypothesis"}) for r in stated], *rest
    monkeypatch.setattr(pr, "_inputs", non_normative)
    assert review_fixture(investigation=investigation(record()))["completion_state"] == "blocked-escalated"


def test_unusable_counts_block_the_review(review_fixture, tmp_path):
    value = investigation(record())
    value["classes_path"] = calibration(tmp_path, n=10 ** 400)
    assert review_fixture(investigation=value)["completion_state"] == "blocked-escalated"


def test_huge_counts_are_value_errors_in_memory():
    entry = {"class": "variant", "false_alarms": 0, "n": 10 ** 400, "wilson_95_upper": .09,
             "calibration_digest": "a" * 64, "date": "2026-11-29"}
    with pytest.raises(ValueError):
        a.parse_classes([entry])


def test_notes_determine_the_next_action(review_fixture, monkeypatch):
    monkeypatch.setattr(pr, "_gate", lambda *args, **kwargs: {"receipts": [{"receipt_status": "matched"}],
                                                            "findings": []})
    got = review_fixture(investigation=investigation(record(base="error")))["assessment"]
    # LEAD NOTE 2026-12-06: a25c1c6a every review that selects tests first declares the static selection's
    # blind spots (repo_tests.selection_notes); the 0.4.0 merges joined it to this line, where it now stands first
    assert got["unknowns"] == [*repo_tests.selection_notes([]),
                               "example: base error; patch passed; unverified quotes or unavailable executed oracle/receipts"]
    assert any("Look into the unknowns yourself" in s for s in got["next_actions"])


def test_investigator_questions_share_the_stable_sort():
    reqs = evaluated()
    question = a.classify(record("variant", "failed", "failed"), requirement="R1")
    search_q = {**question, "check": "search"}
    proposer_q = {**question, "check": "proposer"}
    got = vs.completion(reqs, [], [], [], [], SimpleNamespace(questions=[search_q], activities=[], defects=[], notes=[]),
                        artifact="a", base_commit="b", proposals=SimpleNamespace(
                            questions=[proposer_q], activities=[], exchanges=[], built=True), investigation=[question] * 4)
    assert [q["check"] for q in got["open_questions"]] == ["search", "proposer", "example"]


def test_symptom_prepare_and_classify_agree(tmp_path, monkeypatch):
    value = investigation(record("symptom", "failed", "failed"))
    assert a.prepare(value, ["R1"])[0] == a.classify(value["results"][0]["result"], requirement="R1")
    value["classes_path"] = calibration(tmp_path, **{"class": "symptom"})
    # LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched in G6's receipt store
    value = lane.bind_receipts(monkeypatch, value)
    assert a.prepare(value, ["R1"])[0]["disposition"] == "finding"


def adapter_reply(readings=(), *, integrity=False):
    """The real reply and issuer, given synthetic stated observations; no filesystem input."""
    reqs, reasons, defects = evaluated(), [], []
    pr._apply_investigation(readings, reqs, reasons, defects, ["R1"], integrity=integrity)
    return pr._reply(SimpleNamespace(repo="repo", files=(), base_commit="a" * 40), reqs, reasons, [], [], [], [], {}, {}, [],
                     "b" * 64, "", {}, pr.time.monotonic(), defects=defects,
                     issuer_inputs={"check_sha": {"test_calc.py": "c" * 64}, "written": lambda _: True,
                                    **({"investigation": readings} if readings else {})})["assessment"]


def test_reply_question_after_lift_changes_the_outcome_and_is_cut_with_all_questions():
    # LEAD NOTE 2026-12-02 (ruling F2): a lift needs admission like an accusation
    lift = a.classify(record(), requirement="R1", admitted=True)
    assert adapter_reply([lift])["outcome"] == pr.SUPPORTED
    questions = [a.classify(identified("variant", "failed", "failed", pid=f"q{i}"), requirement="R1")
                 for i in range(4)]
    got = adapter_reply([lift, *questions])
    assert got["outcome"] == pr.INSUFFICIENT
    assert {"stage": "evidence", "code": "investigator_question", "detail": questions[0]["detail"]} in got["reasons"]
    assert len(got["completion"]["open_questions"]) == 3
    assert len(got["completion"]["investigation"]) == 5


def test_admitted_finding_preserves_the_whole_issuer_statement_and_reports_its_runs():
    before = adapter_reply()["requirement_evidence"]
    assert "certificate" in before
    # LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched in G6's receipt store
    finding = a.classify(record("symptom", "failed", "failed"), requirement="R1", admitted=True, receipts_matched=True)
    got = adapter_reply([finding])
    assert got["outcome"] == pr.DEFECT
    assert got["requirement_evidence"] == before
    assert got["requirements"][0]["status"] == pr.FAILED
    section = got["report"].split("## Reproduced findings")[1].split("##")[0]
    assert "Investigator probe failed" in section and a.INCOMPLETE in section
    assert "base `failed`" in section and "patch `failed`" in section
    assert "base-receipt" in section and "patch-receipt" in section
    assert "probe's text is not in this reply" in section
    assert "reproduction.command" not in section and "not run at the base commit" not in section
    assert "an admitted investigator probe failed" in got["report"]


def test_lifted_reply_reports_its_actual_support():
    # LEAD NOTE 2026-12-02 (ruling F2): a lift needs admission like an accusation
    lift = a.classify(record(), requirement="R1", admitted=True)
    got = adapter_reply([lift])
    assert "stated checks were written with the patch" in got["report"]
    assert "every requirement passed a stated check the patch did not write" not in got["report"]
    section = got["report"].split("## Demonstrated on the stated checks")[1].split("##")[0]
    assert "investigator probe `test_probe.py`" in section
    # LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched in G6's receipt store
    finding = a.classify(record("symptom", "failed", "failed"), requirement="R1", admitted=True, receipts_matched=True)
    got = adapter_reply([lift, finding])
    assert "rests on investigator probe" not in got["report"]


def test_reply_note_is_an_unknown_before_actions_are_derived():
    note = a.classify(record(base="error"), requirement="R1")
    got = adapter_reply([note])
    assert got["unknowns"] == [note["detail"]]
    assert any("Look into the unknowns yourself" in s for s in got["next_actions"])


def test_required_limits_are_stated_in_both_docstrings():
    limits = [
        "Limit: the lift of the authorship abstention still rests on a kind the model wrote; how often a lifted patch "
        "is wrong is not measured here, and the review wiring places the lift under class admission.",
        # LEAD NOTE 2026-12-02 (ruling F1): the receipt Limit now says what binds an accusation
        # LEAD NOTE 2026-12-04 (wave 3): the Stop review now computes the digests, so "no caller computes them yet"
        # became untrue; only that sentence changes, every limit stays.
        "Limit: an admitted class accuses (`defect_detected`) only when `g6.workforce.receipt_store.check` matches "
        "both receipts against the digests G6's own base and patch runs began on (`Investigation.base_digest` and "
        "`Investigation.patch_digest`). The Stop review takes these digests from G6's executor's `source_before`. When they are "
        "absent the probe never accuses: it stays a question (`insufficient_evidence`). Any error while checking "
        "counts as no match. `investigation` is internal wiring input and is never a tool argument.",
    ]
    for module in (a, pr):
        for limit in limits:
            assert limit in " ".join(module.__doc__.split())
    assert limits[1] in " ".join(pr.review_patch.__doc__.split())
    assert ("Limit: a probe that passed at the base commit and could not run to a result on the patch is a note and "
            "does not lower the outcome.") in " ".join(a.__doc__.split())


def test_suppressed_readings_stay_recorded_without_asking_or_accusing():
    question = a.classify(record("variant", "failed", "failed"), requirement="R1")
    got = adapter_reply([question], integrity=True)
    assert got["completion"]["open_questions"] == []
    assert got["completion"]["investigation"] == [question]


@pytest.mark.parametrize("value", [record(), record("symptom", "failed", "failed"),
    record("symptom", "passed", "failed"), record(base="error")])
def test_every_disposition_preserves_the_whole_issuer_statement(value):
    # LEAD NOTE 2026-12-02 (ruling F1): with the receipts matched, so the finding is still among the dispositions
    reading = a.classify(value, requirement="R1", admitted=True, receipts_matched=True)
    assert adapter_reply([reading])["requirement_evidence"] == adapter_reply()["requirement_evidence"]


def test_non_normative_binding_is_refused_before_repository_access(monkeypatch):
    req = pr.Requirement(id="R1", text="Addition returns the sum.", checks=[], provenance="model_hypothesis")
    # restated (lead ruling, 0.5.1): _inputs now receives candidate_ids; preserve the non-normative fixture.
    monkeypatch.setattr(pr, "_inputs", lambda *args, **_: ([req], [], [], [], [], None))
    def must_not_read(*args):
        raise AssertionError("a non-normative binding reached the repository")
    monkeypatch.setattr(repo_tests, "checked_repo", must_not_read)
    got = pr.review_patch("unused", task="Addition returns the sum.", requirements=[],
                          investigation=investigation(record()))
    assert got["completion_state"] == "blocked-escalated"
    assert "stated normative requirement" in got["error"]


def test_unfinished_closing_discards_authority_without_repository_runs(monkeypatch):
    change = repo_tests.Change(Path("."), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, (), ())
    monkeypatch.setattr(repo_tests, "test_related", lambda *args: [])
    monkeypatch.setattr(repo_tests, "related_texts", lambda *args: ({}, {}))
    monkeypatch.setattr(repo_tests, "loadable_changes", lambda *args: {})
    monkeypatch.setattr(repo_tests, "ignored_inputs", lambda *args: repo_tests.Ignored((), {}, True))
    monkeypatch.setattr(repo_tests, "diff_text", lambda *args: "")
    monkeypatch.setattr(repo_tests, "derive_tests", lambda *args: ([], 0))
    from g6.harness import change_map, library_review_gate
    monkeypatch.setattr(library_review_gate, "apply_review", lambda *args: None)
    monkeypatch.setattr(pr, "_change_neighbourhood", lambda *args, **kwargs: change_map.empty())
    monkeypatch.setattr(pr, "_closing", lambda *args, **kwargs: ({}, [], None))
    question = a.classify(record("variant", "failed", "failed"), requirement="R1")
    # LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched in G6's receipt store
    finding = a.classify(record("symptom", "failed", "failed"), requirement="R1", admitted=True, receipts_matched=True)
    req = pr.Requirement(id="R1", text="Addition returns the sum.", checks=[])
    start = pr.time.monotonic()
    got = pr._assess(Path("."), change, [req], [], [], {}, {}, "b" * 64,
                     "Addition returns the sum.", "", {}, deadline=start + 30, limit=start + 30, started=start,
                     investigation=[question, finding])["assessment"]
    assert not any(r["code"].startswith("investigator_") for r in got["reasons"])
    assert got["completion"]["open_questions"] == []
    assert not got["completion"]["defects_reproduced"]["stated_and_repository_checks"]
    assert "investigation_findings" not in got["requirements"][0]
