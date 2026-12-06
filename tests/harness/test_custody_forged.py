# SPDX-License-Identifier: Apache-2.0
"""Evidence custody (0.3.0 deferral 2a, known limit rc030-mustclose#B3): requirement evidence counts a run only when
G6's own host store holds it. A forged, missing or mismatched custody record reads as caller-declared, never as G6's
own run, and supports nothing; the same runs, stored by G6's producer, keep their authority."""
from __future__ import annotations

import pytest

from g6.evidence.mapping import environment_sha256
from g6.harness import requirement_evidence as r
from g6.workforce import receipt_store

# The mapping's custody codes (``g6.evidence.mapping.NO_EXECUTION`` and ``NO_CONTROL_RUN``), as text so this file
# also imports at the 0.4.0 base, where the forged runs below were counted (the test fails there first).
NO_EXECUTION, NO_CONTROL_RUN = "G6_E_EVIDENCE_EXECUTION_NOT_OBSERVED", "G6_E_EVIDENCE_CONTROL_NOT_OBSERVED"
CHECK = "tests/test_case.py::test_case"
A, OTHER = "a" * 64, "b" * 64
CODE = "c" * 64
ENVIRONMENT = {"python": "fixture"}


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))


def stored(result: str, artifact: str, *, check: str = CHECK, code: str = CODE) -> dict:
    """A run G6's producer stored, as a review's run names it."""
    from g6.workforce import custody_runs

    receipt = custody_runs.record_run(artifact=artifact, environment_sha256=environment_sha256(ENVIRONMENT),
                                      checks={check: {"sha256": code, "result": result}}, producer="test host")
    return {"custody_receipt": receipt, "source_before": artifact}


def assess(first: dict, control: dict, again: dict) -> dict:
    req = {"id": "R1", "text": "the case holds", "checks": [{"id": CHECK, "verdict": "passed"}]}
    runs = [{"tier": 1, "tests": [CHECK], **first},
            {"tier": 2, "check": r.AT_BASE, "outcomes": {CHECK: "failed"}, **control}]
    return r.assess([req], runs, artifact=A, base_commit="0" * 40, check_sha={CHECK: CODE},
                    written=lambda _: False, environment=ENVIRONMENT,
                    again={"verdicts": {CHECK: "passed"}, **again})


def _codes(got: dict) -> set[str]:
    return {code["code"] for refused in got["refused"] for code in refused["codes"]}


def test_runs_g6_stored_keep_their_authority_and_read_as_g6_observed():
    got = assess(stored("pass", A), stored("fail", OTHER), stored("pass", A))
    assert got["requirements"][0]["checked"] and got["state"] == "verified", got
    assert {one["evidence_basis"] for one in got["custody"]} == {"g6-observed"}


FORGED = "f" * 64


def test_outcomes_and_positions_alone_count_for_nothing():
    """Before custody, the adapter took the run, control and reference positions it was handed (B3)."""
    got = assess({}, {}, {})
    assert not got["requirements"][0]["checked"] and got["state"] != "verified", got
    assert NO_EXECUTION in _codes(got)
    assert {one["evidence_basis"] for one in got["custody"]} == {"caller-declared"}


@pytest.mark.parametrize("forgery", [
    "missing",            # no custody record: the run's outcome alone
    "invented_id",        # a receipt id the store never held
    "other_bytes",        # a real run, named for bytes it did not run on
    "other_check",        # a real run of another check
    "other_code",         # a real run of this check id, with other code
    "other_result",       # a real failing run cited for a pass
    "not_custody",        # the id of a stored record that holds no custody observation
])
def test_a_forged_or_missing_custody_record_reads_as_caller_declared(forgery):
    """The run again on the patch is the receipt the issuer counts (its control came first): forged, it counts for
    nothing, whatever the honest runs around it."""
    first, control = stored("pass", A), stored("fail", OTHER)
    again = {
        "missing": {},
        "invented_id": {"custody_receipt": FORGED, "source_before": A},
        "other_bytes": {**stored("pass", OTHER), "source_before": A},
        "other_check": stored("pass", A, check="tests/test_other.py::test_other"),
        "other_code": stored("pass", A, code="d" * 64),
        "other_result": stored("fail", A),
        "not_custody": {"custody_receipt": receipt_store._record({"schema": "g6.unrelated/1", "source_before": A,
                                                                  "source_after": A}), "source_before": A},
    }[forgery]
    got = assess(first, control, again)
    assert not got["requirements"][0]["checked"] and got["state"] != "verified", got
    assert NO_EXECUTION in _codes(got)
    basis = {one["record"]: one["evidence_basis"] for one in got["custody"]}
    assert basis[r.id_of("again", CHECK)] == "caller-declared"
    assert basis[r.id_of("stated-run", CHECK)] == "g6-observed"


def test_a_forged_control_run_kills_nothing():
    got = assess(stored("pass", A), {"custody_receipt": FORGED, "source_before": OTHER}, stored("pass", A))
    assert not got["requirements"][0]["checked"] and got["state"] != "verified", got
    assert NO_CONTROL_RUN in _codes(got)


def test_a_custody_only_record_is_never_a_test_receipt():
    """The coding gate and every other reader of test receipts see a custody-only record as unknown."""
    ref = stored("pass", A)
    assert receipt_store.check(ref["custody_receipt"], artifact_digest=A) == (receipt_store.UNKNOWN, None)
    assert receipt_store.check(ref["custody_receipt"], artifact_digest=A, _custody=True)[0] == receipt_store.MATCHED
