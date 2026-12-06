# SPDX-License-Identifier: Apache-2.0
"""Lead rulings of review 3 (2026-12-02): deeply nested admissions data blocks the review as invalid input (R3-1),
the module says the receipt store is consulted for every admitted result (R3-2), and the sampled mutants that
survived review 3 are killed with a stand-in receipt store, with no real store and no confined run."""
import json
from types import SimpleNamespace

import pytest

from g6.core import component_process
from g6.harness import authority as a, patch_review as pr
from tests.harness.test_investigation_authority import BASE_DIGEST, PATCH_DIGEST, calibration, investigation, record

#: The nesting the lead ruling names: deeper than the decoder reads on this interpreter.
DEPTH = 10_000


# --- R3-1: deeply nested admissions data is invalid input, never an exception ----------------------------------------

def nested(tmp_path, text):
    path = tmp_path / "authority_classes.json"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def review(path):
    value = investigation(record())
    value["classes_path"] = path
    return pr.review_patch("unused", task="Addition returns the sum.",
                           requirements=[{"id": "R1", "text": "Addition returns the sum.", "checks": []}],
                           investigation=value)


def test_a_deeply_nested_admissions_array_blocks_the_review(tmp_path):
    text = "[" * DEPTH + "]" * DEPTH
    with pytest.raises(RecursionError):   # the input really is past the decoder's limit
        json.loads(text)
    got = review(nested(tmp_path, text))
    assert got["completion_state"] == "blocked-escalated"
    assert "cannot be decoded" in got["error"]


def test_deep_control_invalid_admissions_json_blocks_the_review(tmp_path):
    got = review(nested(tmp_path, "["))
    assert got["completion_state"] == "blocked-escalated"


@pytest.mark.parametrize("text", ["[" * DEPTH + "]" * DEPTH, '{"a": ' * DEPTH + "1" + "}" * DEPTH])
def test_the_loader_refuses_deep_nesting_as_invalid_input(tmp_path, text):
    with pytest.raises(ValueError, match="cannot be decoded"):
        a.load_classes(nested(tmp_path, text))


# --- R3-2: the module says the store is consulted for every admitted result --------------------------------------------

def store(monkeypatch, *, matches=None):
    """A stand-in receipt store recording each question: with ``matches``, it matches those (receipt, digest) pairs;
    without, it matches every question it is asked."""
    from g6.workforce import receipt_store

    seen = []

    def check(receipt, *, artifact_digest):
        seen.append((receipt, artifact_digest))
        hit = matches is None or (receipt, artifact_digest) in matches
        return (receipt_store.MATCHED, {}) if hit else (receipt_store.UNKNOWN, None)
    monkeypatch.setattr(receipt_store, "check", check)
    return seen


RECORD_PAIRS = {("base-receipt", BASE_DIGEST), ("patch-receipt", PATCH_DIGEST)}
RECEIPTS = {"base": "base-receipt", "patch": "patch-receipt"}


def admitted(tmp_path, value, **digests):
    value = investigation(value, target_in_scope=False)
    value["classes_path"] = calibration(tmp_path, **{"class": value["results"][0]["result"]["probe"]["kind"]})
    value.update(digests)
    return value


def test_the_module_says_the_store_is_consulted_for_every_admitted_result(tmp_path, monkeypatch):
    words = " ".join(a.__doc__.split())
    assert "only before an accusation" not in words
    # LEAD NOTE 2026-12-02 (review 4, R4-1): the store is asked only when both run digests are supplied.
    assert "For each admitted result it tries to match the receipts" in words
    assert "asks G6's receipt store only when both run digests are supplied" in words
    seen = store(monkeypatch, matches=RECORD_PAIRS)   # as said: a supporting reading is matched too
    value = admitted(tmp_path, record(), base_digest=BASE_DIGEST, patch_digest=PATCH_DIGEST)
    assert a.prepare(value, ["R1"])[0]["disposition"] == "positive"
    assert seen == [("base-receipt", BASE_DIGEST), ("patch-receipt", PATCH_DIGEST)]


# --- surviving mutants A03 to A11: each receipt is matched against its own run's digest -------------------------------

def test_each_receipt_is_asked_about_against_its_own_runs_digest(monkeypatch):
    seen = store(monkeypatch, matches=RECORD_PAIRS)
    assert a.match_receipts(RECEIPTS, BASE_DIGEST, PATCH_DIGEST) is True
    assert seen == [("base-receipt", BASE_DIGEST), ("patch-receipt", PATCH_DIGEST)]


@pytest.mark.parametrize("digests", [(BASE_DIGEST, "0" * 64), ("0" * 64, PATCH_DIGEST), (BASE_DIGEST, BASE_DIGEST),
                                     (PATCH_DIGEST, PATCH_DIGEST), (PATCH_DIGEST, BASE_DIGEST)])
def test_one_unmatched_receipt_is_no_match(monkeypatch, digests):
    store(monkeypatch, matches=RECORD_PAIRS)
    assert a.match_receipts(RECEIPTS, *digests) is False


@pytest.mark.parametrize("digests", [(None, PATCH_DIGEST), (BASE_DIGEST, None), ("", PATCH_DIGEST),
                                     (BASE_DIGEST, ""), (None, None), (1, PATCH_DIGEST)])
def test_an_absent_digest_is_no_match_and_is_never_asked_about(monkeypatch, digests):
    seen = store(monkeypatch)   # this store would match anything it is asked
    assert a.match_receipts(RECEIPTS, *digests) is False
    assert all(isinstance(digest, str) and digest for _, digest in seen), seen


def test_an_error_while_checking_is_no_match(monkeypatch):
    from g6.workforce import receipt_store

    def broken(*args, **kwargs):
        raise RuntimeError("the store could not be read")
    monkeypatch.setattr(receipt_store, "check", broken)
    assert a.match_receipts(RECEIPTS, BASE_DIGEST, PATCH_DIGEST) is False


@pytest.mark.parametrize("signal", [component_process.ExecutionInterrupted("stopped", stopped=True),
                                    component_process.ContainmentFailure("cleanup unconfirmed")])
def test_an_execution_control_signal_while_checking_reaches_the_door(monkeypatch, signal):
    from g6.workforce import receipt_store

    def stopped(*args, **kwargs):
        raise signal
    monkeypatch.setattr(receipt_store, "check", stopped)
    with pytest.raises(type(signal)):
        a.match_receipts(RECEIPTS, BASE_DIGEST, PATCH_DIGEST)


# --- surviving mutants A15 and A18: prepare passes its own match, and absent digests never match ----------------------

def test_prepare_accuses_on_a_matched_admitted_failure(tmp_path, monkeypatch):
    store(monkeypatch, matches=RECORD_PAIRS)
    value = admitted(tmp_path, record("symptom", "failed", "failed"), base_digest=BASE_DIGEST,
                     patch_digest=PATCH_DIGEST)
    assert a.prepare(value, ["R1"])[0]["disposition"] == "finding"


def test_prepare_without_digests_never_accuses_even_on_a_store_that_matches_anything(tmp_path, monkeypatch):
    seen = store(monkeypatch)
    value = admitted(tmp_path, record("symptom", "failed", "failed"))
    assert a.prepare(value, ["R1"])[0]["disposition"] == "question"
    assert seen == []


# --- surviving mutants P03, P04, P07, P08 and R06: the lift's words and metadata read every stated check, only those ---

def requirement(rid, *checks):
    return {"id": rid, "text": "Addition returns the sum.", "kind": "change", "provenance": "stated",
            "status": pr.PASSED_ON_CHECKS,
            "checks": [{"id": name, "provenance": provenance, "verdict": "passed"} for name, provenance in checks]}


def lifted(reqs, *, written=(), at_base=()):
    """The real adapter, reply and report, on requirements whose checks passed on the patch, each lifted by an
    admitted probe."""
    readings = [a.classify(record(), requirement=r["id"], admitted=True) for r in reqs]
    reasons, defects = [], []
    assert pr._apply_investigation(readings, reqs, reasons, defects, [r["id"] for r in reqs]) == []
    runs = [{"tier": 2, "check": pr.AT_BASE, "command": "pytest", "verdict": "passed", "passed": len(at_base),
             "failed": 0, "tests": sorted(at_base), "provenance": "stated", "seconds": 0.0,
             "outcomes": dict.fromkeys(at_base, "passed")}] if at_base else []
    names = {c["id"] for r in reqs for c in r["checks"]}
    return pr._reply(SimpleNamespace(repo="repo", files=("calc.py",), base_commit="a" * 40), reqs, reasons, [], runs, [], [], {},
                     {}, [], "b" * 64, "", {}, pr.time.monotonic(), defects=defects,
                     issuer_inputs={"check_sha": dict.fromkeys(names, "c" * 64), "written": lambda c: c in written,
                                    "investigation": readings})["assessment"]


TWO = (("test_a.py", "stated"), ("test_b.py", "stated"))


def test_authorship_words_need_every_stated_check_written():
    got = lifted([requirement("R1", *TWO)], written={"test_a.py"})
    assert got["outcome"] == pr.SUPPORTED
    assert got["requirements"][0]["investigation_lift"]["written_with_patch"] == ["test_a.py"]
    assert "`R1`: no stated check is independent of the patch" in got["report"]
    assert "stated checks were written with the patch" not in got["report"]


def test_base_pass_words_need_every_stated_check_passing_at_base():
    got = lifted([requirement("R1", *TWO)], at_base={"test_a.py"})
    assert got["requirements"][0]["investigation_lift"]["passes_at_base_too"] == ["test_a.py"]
    assert "`R1`: no stated check is independent of the patch" in got["report"]
    assert "`R1`: stated checks pass at the base commit too" not in got["report"]


def test_the_lift_words_read_only_stated_checks():
    got = lifted([requirement("R1", ("test_a.py", "stated"), ("test_derived.py", "derived"))], written={"test_a.py"})
    assert "`R1`: stated checks were written with the patch" in got["report"]


def test_the_lift_metadata_lists_only_stated_checks():
    got = lifted([requirement("R1", ("test_a.py", "stated"), ("test_derived.py", "derived"))],
                 written={"test_a.py", "test_derived.py"}, at_base={"test_a.py", "test_derived.py"})
    assert got["requirements"][0]["investigation_lift"] == {
        "abstention": pr.SELF_CHECKED, "written_with_patch": ["test_a.py"], "passes_at_base_too": ["test_a.py"]}


def test_requirements_with_the_same_lift_words_are_all_named():
    got = lifted([requirement("R1", ("test_a.py", "stated")), requirement("R2", ("test_b.py", "stated"))],
                 written={"test_a.py", "test_b.py"})
    assert got["outcome"] == pr.SUPPORTED
    assert "`R1`, `R2`: stated checks were written with the patch" in got["report"]
