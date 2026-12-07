# SPDX-License-Identifier: Apache-2.0
"""Lead rulings F1 to F4 of review 2 (2026-12-02): receipts bind an accusation to G6's own runs, a lift needs
admission, a duplicated member refuses the admissions file, and the report says only what the lift rests on."""
import json
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import authority as a, patch_review as pr
from tests.harness import test_investigation_authority as lane
from tests.harness.test_investigation_authority import calibration, investigation, record

review_fixture = lane.review_fixture

#: The digests G6's own base and patch runs began on; the review fixture's working tree digests to PATCH.
BASE, PATCH = "1" * 64, digest({})
#: Failure states that accuse once a class is admitted and the receipts match.
ACCUSING = {"symptom": ("failed", "failed"), "variant": ("failed", "failed"), "sibling": ("passed", "failed"),
            "kept": ("passed", "failed")}


def stored(tmp_path, monkeypatch):
    """Two receipts in a real receipt store under tmp_path: one of a run that began on BASE, one on PATCH."""
    from g6.workforce import receipt_store

    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6-home"))
    return {"base": receipt_store._record({"schema": receipt_store.SCHEMA, "source_before": BASE, "run": "base"}),
            "patch": receipt_store._record({"schema": receipt_store.SCHEMA, "source_before": PATCH, "run": "patch"})}


def bound(tmp_path, value, kind="symptom", **digests):
    value = investigation(value, target_in_scope=False)
    value["classes_path"] = calibration(tmp_path, **{"class": kind})
    value.update(digests)
    return value


# --- F1: an admitted class accuses only when G6's receipt store matches both receipts --------------------------------

@pytest.mark.parametrize("kind", sorted(ACCUSING))
def test_invented_receipts_never_accuse_with_the_class_admitted(review_fixture, tmp_path, kind):
    got = review_fixture(investigation=bound(tmp_path, record(kind, *ACCUSING[kind]), kind))["assessment"]
    assert got["outcome"] == pr.INSUFFICIENT
    assert got["completion"]["investigation"][0]["disposition"] == "question"
    assert not got["completion"]["defects_reproduced"]["stated_and_repository_checks"]
    assert "receipts not matched to G6's own runs" in got["completion"]["investigation"][0]["detail"]


def test_invented_receipts_never_match_a_real_store(review_fixture, tmp_path, monkeypatch):
    stored(tmp_path, monkeypatch)   # the store holds two receipts, neither of them these
    value = bound(tmp_path, record("symptom", "failed", "failed"), base_digest=BASE, patch_digest=PATCH)
    got = review_fixture(investigation=value)["assessment"]
    assert got["outcome"] == pr.INSUFFICIENT
    assert got["completion"]["investigation"][0]["disposition"] == "question"


@pytest.mark.parametrize("kind", sorted(ACCUSING))
def test_a_matched_receipt_pair_accuses(review_fixture, tmp_path, monkeypatch, kind):
    receipts = stored(tmp_path, monkeypatch)
    value = bound(tmp_path, record(kind, *ACCUSING[kind], receipts=receipts), kind, base_digest=BASE,
                  patch_digest=PATCH)
    got = review_fixture(investigation=value)["assessment"]
    assert got["outcome"] == pr.DEFECT
    assert got["requirements"][0]["status"] == pr.FAILED
    assert got["completion"]["investigation"][0]["disposition"] == "finding"


@pytest.mark.parametrize("digests,expected", [
    ((BASE, PATCH), "finding"), ((None, None), "question"), ((BASE, None), "question"), ((None, PATCH), "question"),
    ((PATCH, BASE), "question"), ((BASE, BASE), "question"), ((PATCH, PATCH), "question"), (("", PATCH), "question")])
def test_each_receipt_matches_only_the_digest_its_run_began_on(tmp_path, monkeypatch, digests, expected):
    receipts = stored(tmp_path, monkeypatch)
    value = bound(tmp_path, record("symptom", "failed", "failed", receipts=receipts),
                  base_digest=digests[0], patch_digest=digests[1])
    assert a.prepare(value, ["R1"])[0]["disposition"] == expected


def test_one_receipt_of_no_run_is_no_match(tmp_path, monkeypatch):
    receipts = {**stored(tmp_path, monkeypatch), "patch": "0" * 64}
    value = bound(tmp_path, record("symptom", "failed", "failed", receipts=receipts), base_digest=BASE,
                  patch_digest=PATCH)
    assert a.prepare(value, ["R1"])[0]["disposition"] == "question"


def test_an_unadmitted_class_never_accuses_on_matched_receipts(tmp_path, monkeypatch):
    receipts = stored(tmp_path, monkeypatch)
    value = bound(tmp_path, record("symptom", "failed", "failed", receipts=receipts), "variant", base_digest=BASE,
                  patch_digest=PATCH)
    assert a.prepare(value, ["R1"])[0]["disposition"] == "question"


def test_every_error_while_checking_receipts_is_no_match(tmp_path, monkeypatch):
    from g6.workforce import receipt_store

    receipts = stored(tmp_path, monkeypatch)
    assert a.match_receipts(receipts, BASE, PATCH) is True   # the control: the same store and digests match
    for broken in (None, [], {"base": receipts["base"]}, {"base": 1, "patch": receipts["patch"]}):
        assert a.match_receipts(broken, BASE, PATCH) is False
    with receipt_store.store_path().open("a", encoding="utf-8") as handle:
        handle.write("not a ledger line\n")
    assert receipt_store.check(receipts["base"], artifact_digest=BASE)[0] == receipt_store.STORE_UNREADABLE
    assert a.match_receipts(receipts, BASE, PATCH) is False

    def raises(*args, **kwargs):
        raise RuntimeError("the store could not be read")
    monkeypatch.setattr(receipt_store, "check", raises)
    value = bound(tmp_path, record("symptom", "failed", "failed", receipts=receipts), base_digest=BASE,
                  patch_digest=PATCH)
    assert a.prepare(value, ["R1"])[0]["disposition"] == "question"


@pytest.mark.parametrize("kind", sorted(ACCUSING))
def test_classify_accuses_only_when_the_caller_matched_the_receipts(kind):
    value = record(kind, *ACCUSING[kind])
    assert a.classify(value, requirement="R1", admitted=True, target_in_scope=False)["disposition"] == "question"
    assert a.classify(value, requirement="R1", admitted=True, target_in_scope=False,
                      receipts_matched=True)["disposition"] == "finding"


# --- F2: a lift needs the class admitted, exactly as an accusation does ----------------------------------------------

def test_a_model_label_alone_never_lifts(review_fixture):
    symptom = review_fixture(investigation=investigation(record()))["assessment"]
    variant = review_fixture(investigation=investigation(record("variant")))["assessment"]
    assert symptom["outcome"] == variant["outcome"] == pr.INSUFFICIENT
    assert pr.SELF_CHECKED in {r["code"] for r in symptom["reasons"]}
    assert symptom["completion"]["investigation"][0]["disposition"] == "note"
    assert "investigation_evidence" not in symptom["requirements"][0]


def test_an_admitted_symptom_class_lifts_the_abstention(review_fixture, tmp_path):
    value = investigation(record())
    value["classes_path"] = calibration(tmp_path, **{"class": "symptom"})
    got = review_fixture(investigation=value)["assessment"]
    assert got["outcome"] == pr.SUPPORTED
    assert pr.SELF_CHECKED not in {r["code"] for r in got["reasons"]}


def test_classify_lifts_only_with_admission():
    assert a.classify(record(), requirement="R1")["disposition"] == "note"
    assert a.classify(record(), requirement="R1", admitted=True)["disposition"] == "positive"


def test_the_review_wiring_places_the_lift_under_class_admission():
    claim = "the review wiring places the lift under class admission"
    for module in (a, pr):
        assert claim in " ".join(module.__doc__.split())
    assert a.load_classes() == {}
    assert a.prepare(investigation(record()), ["R1"])[0]["disposition"] == "note"


def test_symptom_is_an_admissible_class_in_memory():
    entry = {"class": "symptom", "false_alarms": 1, "n": 60, "wilson_95_upper": .09,
             "calibration_digest": "a" * 64, "date": "2026-11-29"}
    assert set(a.parse_classes([entry])) == {"symptom"}


# --- F3: a duplicated member anywhere in the admissions file refuses all of it ---------------------------------------

def entry(kind, **changes):
    return {"class": kind, "false_alarms": 1, "n": 60, "wilson_95_upper": .09,
            "calibration_digest": "a" * 64, "date": "2026-11-29", **changes}


def duplicated(tmp_path, member, position, value=None):
    entries = [entry("variant"), entry("sibling")]
    again = json.dumps(entries[position][member] if value is None else value)
    texts = [json.dumps(e) for e in entries]
    texts[position] = "{" + json.dumps(member) + ": " + again + ", " + texts[position][1:]
    path = tmp_path / "duplicated_classes.json"
    path.write_text("[" + ", ".join(texts) + "]", encoding="utf-8", newline="\n")
    return path


@pytest.mark.parametrize("position", [0, 1])
@pytest.mark.parametrize("member", ["class", "false_alarms", "n", "wilson_95_upper", "calibration_digest", "date"])
def test_a_duplicated_member_anywhere_refuses_the_whole_admissions_file(tmp_path, member, position):
    with pytest.raises(ValueError, match="duplicate member"):
        a.load_classes(duplicated(tmp_path, member, position))


@pytest.mark.parametrize("hidden", [3, "symtpom", "variant"])
def test_a_hidden_earlier_class_refuses_the_whole_admissions_file(tmp_path, hidden):
    with pytest.raises(ValueError, match="duplicate member"):
        a.load_classes(duplicated(tmp_path, "class", 1, hidden))


def test_duplicate_control_the_same_file_without_the_repeat_admits_both(tmp_path):
    path = tmp_path / "classes.json"
    path.write_text(json.dumps([entry("variant"), entry("sibling")]), encoding="utf-8", newline="\n")
    assert set(a.load_classes(path)) == {"variant", "sibling"}


def test_a_duplicated_member_blocks_the_review(review_fixture, tmp_path):
    value = investigation(record("variant", "failed", "failed"))
    value["classes_path"] = duplicated(tmp_path, "class", 0)
    got = review_fixture(investigation=value)
    assert got["completion_state"] == "blocked-escalated"
    assert "duplicate member" in got["error"]


# --- F4: the report says whether a lift was used and why the checks were not independent -----------------------------

def lift_reply(readings, *, self_checked=("R1",), written=True, runs=()):
    """The real adapter, reply and report, on one requirement whose one stated check passed on the patch."""
    reqs = [{"id": "R1", "text": "Addition returns the sum.", "kind": "change", "provenance": "stated",
             "status": pr.PASSED_ON_CHECKS, "checks": [{"id": "test_calc.py", "provenance": "stated",
                                                        "verdict": "passed"}]}]
    reasons, defects = [], []
    remaining = pr._apply_investigation(readings, reqs, reasons, defects, list(self_checked))
    if remaining:
        reasons.append({"stage": "evidence", "code": pr.SELF_CHECKED,
                        "detail": pr.SELF_CHECKED_DETAIL.format(ids=", ".join(remaining))})
    return pr._reply(SimpleNamespace(repo="repo", files=("calc.py",), base_commit="a" * 40), reqs, reasons, [], list(runs), [],
                     [], {}, {}, [], "b" * 64, "", {}, pr.time.monotonic(), defects=defects,
                     issuer_inputs={"check_sha": {"test_calc.py": "c" * 64}, "written": lambda _: written,
                                    **({"investigation": readings} if readings else {})})["assessment"]


def lift():
    return a.classify(record(), requirement="R1", admitted=True)


def test_a_lift_that_was_not_used_claims_no_authorship():
    got = lift_reply([lift()], self_checked=(), written=False)
    assert got["outcome"] == pr.SUPPORTED
    assert "investigation_lift" not in got["requirements"][0]
    assert "stated checks were written with the patch" not in got["report"]
    assert "rests on investigator probe" not in got["report"]
    assert "every requirement passed a stated check the patch did not write" in got["report"]


def test_a_used_lift_on_checks_the_patch_wrote_says_so():
    got = lift_reply([lift()], written=True)
    assert got["outcome"] == pr.SUPPORTED
    assert got["requirements"][0]["investigation_lift"] == {
        "abstention": pr.SELF_CHECKED, "written_with_patch": ["test_calc.py"], "passes_at_base_too": []}
    assert ("`R1`: stated checks were written with the patch; each rests on an investigator probe that failed at the "
            "base commit and passes on the patch; no other problem was found") in got["report"]
    section = got["report"].split("## Demonstrated on the stated checks")[1].split("##")[0]
    assert "rests on investigator probe `test_probe.py`" in section


def test_a_used_lift_on_checks_passing_at_base_names_that_reason():
    at_base = {"tier": 2, "check": pr.AT_BASE, "command": "pytest", "verdict": "passed", "passed": 1, "failed": 0,
               "tests": ["test_calc.py"], "provenance": "stated", "seconds": 0.0,
               "outcomes": {"test_calc.py": "passed"}}
    got = lift_reply([lift()], written=False, runs=[at_base])
    assert got["requirements"][0]["investigation_lift"] == {
        "abstention": pr.SELF_CHECKED, "written_with_patch": [], "passes_at_base_too": ["test_calc.py"]}
    assert "`R1`: stated checks pass at the base commit too; each rests on an investigator probe" in got["report"]
    assert "stated checks were written with the patch" not in got["report"]


def test_a_used_lift_without_a_known_reason_claims_none():
    got = lift_reply([lift()], written=False)
    assert got["requirements"][0]["investigation_lift"]["written_with_patch"] == []
    assert "`R1`: no stated check is independent of the patch; each rests on an investigator probe" in got["report"]
    assert "stated checks were written with the patch" not in got["report"]


# --- surviving mutant F03: a receipt's text reaches the report only inside a code span ------------------------------

def test_receipt_text_is_fenced_in_the_finding():
    value = record("symptom", "failed", "failed", receipts={"base": "r`1 ## Gate", "patch": "<b>p</b>"})
    finding = a.classify(value, requirement="R1", admitted=True, receipts_matched=True)
    got = lift_reply([finding], self_checked=())
    assert got["outcome"] == pr.DEFECT
    section = got["report"].split("## Reproduced findings")[1].split("\n## ")[0]
    assert "(receipt ``r`1 ## Gate``)" in section and "(receipt `<b>p</b>`)" in section
    assert "(receipt r`1" not in section and "(receipt <b>" not in section
