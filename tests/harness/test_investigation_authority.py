# SPDX-License-Identifier: Apache-2.0
"""Synthetic, executed-oracle records; no model, corpus or real probe run is used here."""
from copy import deepcopy
from tests.harness.recorded_assessment import no_base_observations
import json
from types import SimpleNamespace
from uuid import UUID

import pytest

from g6.harness import patch_review as pr
from g6.workforce import repo_tests


def api():
    from g6.harness import authority
    return authority


def record(kind="symptom", base="failed", patch="passed", **changes):
    value = {
        "probe": {"id": "example", "kind": kind, "path": "test_probe.py",
                  "quotes": [] if kind == "kept" else ["Addition returns the sum."],
                  "target": "calc.add", "rationale": "Exercise the stated example."},
        "quotes_verified": True, "base": base, "patch": patch,
        "receipts": {"base": "base-receipt", "patch": "patch-receipt"},
        "written_by": "investigator", "round": 0,
    }
    value.update(changes)
    return value


def classify(value=None, **kwargs):
    return api().classify(value or record(), requirement="R1", **kwargs)


@pytest.mark.parametrize("kind,base,patch,admitted,scope,expected", [
    # LEAD NOTE 2026-12-02 (ruling F2): a lift needs admission like an accusation
    ("symptom", "failed", "passed", False, None, "note"),
    ("symptom", "failed", "passed", True, None, "positive"),
    ("symptom", "failed", "failed", False, None, "question"),  # R-A2
    ("symptom", "failed", "failed", True, None, "finding"),  # R-A2
    ("symptom", "passed", "failed", True, None, "question"),  # R-A1
    ("variant", "failed", "failed", False, None, "question"),
    ("variant", "passed", "failed", False, None, "question"),
    ("variant", "failed", "failed", True, None, "finding"),
    ("sibling", "passed", "failed", True, None, "finding"),
    ("sibling", "failed", "failed", False, None, "question"),
    ("kept", "passed", "failed", False, False, "question"),
    ("kept", "passed", "failed", True, False, "finding"),
    ("kept", "passed", "failed", True, True, "question"),
    ("kept", "passed", "failed", True, None, "question"),
    ("variant", "failed", "passed", True, None, "note"),
    ("kept", "failed", "failed", True, False, "question"),
])
def test_oracle_classes(kind, base, patch, admitted, scope, expected):
    # LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched in G6's receipt store; this table
    # reads every state with them matched (test_investigation_authority_repair2.py reads them unmatched)
    got = classify(record(kind, base, patch), admitted=admitted, target_in_scope=scope, receipts_matched=True)
    assert got["disposition"] == expected
    assert got["requirement"] == "R1"
    assert got["receipts"] == {"base": "base-receipt", "patch": "patch-receipt"}
    if expected == "question":
        assert got["competing_outcomes"] == {
            "base": base, "patch": patch, "quoted_rule": record(kind)["probe"]["quotes"]}
        assert f"base {base}" in got["question"] and f"patch {patch}" in got["question"]
        assert all(quote in got["question"] for quote in record(kind)["probe"]["quotes"])
    if expected == "positive":
        assert got["code"] == "investigator_reproduced_and_fixed"


@pytest.mark.parametrize("changes", [
    {"quotes_verified": False}, {"base": "error"}, {"patch": "error"},
    {"base": "not_run"}, {"patch": "not_run"}, {"written_by": "author"},
    {"receipts": {"base": None, "patch": "patch-receipt"}},
    {"receipts": {"base": "base-receipt", "patch": None}},
    {"quotes_verified": "true"}, {"round": True},
])
def test_unexecuted_unverified_or_author_records_never_have_authority(changes):
    assert classify(record(**changes), admitted=True)["disposition"] == "note"


@pytest.mark.parametrize("path", ["../test_probe.py", "/test_probe.py", "x\\test_probe.py",
                                 "conftest.py", "plugin.py", "test_probe.py::test_it", "C:/test_probe.py"])
def test_shared_schema_rejects_unsafe_probe_paths(path):
    value = record()
    value["probe"]["path"] = path
    with pytest.raises(ValueError):
        api().ProbeResult.model_validate(value)


def test_shared_schema_round_trips_the_binding_sample():
    # Exactly the shared interface, including a null receipt for a run that did not occur.
    value = record(base="not_run", receipts={"base": None, "patch": "patch-receipt"})
    assert api().ProbeResult.model_validate(value).model_dump(mode="json") == value


def test_prebuilt_model_is_revalidated_before_granting_authority():
    value = api().ProbeResult.model_validate(record())
    value.written_by = "author"
    assert classify(value)["disposition"] == "note"


def calibration(tmp_path, false_alarms=1, n=60, **changes):
    entry = {"class": "variant", "false_alarms": false_alarms, "n": n,
             "wilson_95_upper": 0.09, "calibration_digest": "a" * 64, "date": "2026-11-29"}
    entry.update(changes)
    path = tmp_path / "authority_classes.json"
    path.write_text(json.dumps([entry]), encoding="utf-8", newline="\n")
    return path


@pytest.mark.parametrize("false_alarms,n", [(6, 100), (1, 10), (0, 1)])
def test_loader_recomputes_and_refuses_unsafe_admissions(tmp_path, false_alarms, n):
    with pytest.raises(ValueError):
        api().load_classes(calibration(tmp_path, false_alarms, n))


def test_loader_accepts_one_false_alarm_in_sixty(tmp_path):
    loaded = api().load_classes(calibration(tmp_path))
    assert set(loaded) == {"variant"}
    assert loaded["variant"]["wilson_95_upper"] == pytest.approx(0.0885513, abs=1e-6)


def test_shipped_admissions_are_empty():
    assert api().load_classes() == {}


@pytest.mark.parametrize("false_alarms,n,accepted", [(6, 100, False), (1, 10, False),
                                                   (0, 1, False), (1, 60, True)])
def test_calibration_gate_in_memory(false_alarms, n, accepted):
    entry = {"class": "variant", "false_alarms": false_alarms, "n": n,
             "wilson_95_upper": 0.09, "calibration_digest": "a" * 64, "date": "2026-11-29"}
    if accepted:
        assert api().parse_classes([entry])["variant"]["wilson_95_upper"] == pytest.approx(0.0885513, abs=1e-6)
    else:
        with pytest.raises(ValueError):
            api().parse_classes([entry])


@pytest.mark.parametrize("integrity,expected", [(False, []), (True, ["R1"])])
def test_positive_evidence_only_lifts_its_requirement_with_intact_integrity(integrity, expected):
    evaluated = [{"id": "R1", "status": "passed_on_stated_checks", "checks": []},
                 {"id": "R2", "status": "not_established", "checks": []}]
    reasons, defects = [], []
    # LEAD NOTE 2026-12-02 (ruling F2): a lift needs admission like an accusation
    got = pr._apply_investigation([classify(admitted=True)], evaluated, reasons, defects, ["R1"], integrity=integrity)
    assert got == expected
    assert evaluated[1]["status"] == "not_established"


@pytest.mark.parametrize("changes", [{"n": 0}, {"n": True}, {"false_alarms": -1},
                                      {"calibration_digest": "missing"}, {"date": "yesterday"},
                                      {"wilson_95_upper": float("nan")}])  # R-A2: symptom is admissible
def test_loader_rejects_malformed_calibration(tmp_path, changes):
    with pytest.raises(ValueError):
        api().load_classes(calibration(tmp_path, **changes))


@pytest.fixture
def review_fixture(tmp_path, monkeypatch):
    """Exercise the public review entry with recorded runs and no git writes or subprocesses."""
    (tmp_path / "calc.py").write_text("def add(a, b): return a + b\n", encoding="utf-8", newline="\n")
    (tmp_path / "test_calc.py").write_text("def test_add(): assert True\n", encoding="utf-8", newline="\n")
    node = "test_calc.py::test_add"
    change = repo_tests.Change(tmp_path, "HEAD", "a" * 40, "a" * 40,
                              ("calc.py", "test_calc.py"), {}, {}, (), ())
    monkeypatch.setattr(repo_tests, "checked_repo", lambda _: tmp_path)
    monkeypatch.setattr(repo_tests, "snapshot", lambda _: {})
    monkeypatch.setattr(repo_tests, "change", lambda *_: change)
    monkeypatch.setattr(repo_tests, "test_related", lambda *_: [])
    monkeypatch.setattr(repo_tests, "related_texts", lambda *_: ({}, {}))
    monkeypatch.setattr(repo_tests, "loadable_changes", lambda *_: {})
    monkeypatch.setattr(repo_tests, "ignored_inputs", lambda _: repo_tests.Ignored((), {}, True))
    monkeypatch.setattr(repo_tests, "diff_text", lambda _: "")
    monkeypatch.setattr(repo_tests, "derive_tests", lambda *_, **__: ([], 0))
    monkeypatch.setattr(pr, "_at_base", no_base_observations)
    monkeypatch.setattr(pr, "_run_again", lambda *args: {})
    monkeypatch.setattr(pr, "_change_neighbourhood", lambda *args, **kwargs: __import__(
        "g6.harness.change_map", fromlist=["empty"]).empty())
    run = {"verdict": "passed", "passed": 1, "failed": 0, "not_passed": 0, "total": 1,
           "said": "", "rootdir": "",
           "test_outcomes": {node: {"setup": "passed", "call": "passed", "teardown": "passed"}},
           "collected_ids": [node], "omitted_ids": [], "failed_ids": [], "setup_errors": {},
           "changed": [], "degraded": False, "seconds": 0.0, "command": "pytest", "output": ""}
    monkeypatch.setattr(pr, "_execute", lambda *args, **kwargs: deepcopy(run))

    def review(**kwargs):
        return pr.review_patch(tmp_path, task="Addition returns the sum.",
                               requirements=[{"id": "R1", "text": "Addition returns the sum.", "checks": [node]}],
                               **kwargs)
    return review


def investigation(value, **changes):
    return {"results": [{"requirement_id": "R1", "result": value, **changes}]}


#: The digests the stand-in store below binds the literal receipts of ``record`` to.
BASE_DIGEST, PATCH_DIGEST = "b" * 64, "d" * 64


def bind_receipts(monkeypatch, value):
    # LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched in G6's receipt store against the
    # digests G6's own base and patch runs began on. This stands in for that store: it matches only the literal
    # receipts of ``record`` against the two digests above (test_investigation_authority_repair2.py uses a real one).
    from g6.workforce import receipt_store

    pairs = {("base-receipt", BASE_DIGEST), ("patch-receipt", PATCH_DIGEST)}
    monkeypatch.setattr(receipt_store, "check", lambda receipt, *, artifact_digest: (
        (receipt_store.MATCHED, {}) if (receipt, artifact_digest) in pairs else (receipt_store.UNKNOWN, None)))
    return {**value, "base_digest": BASE_DIGEST, "patch_digest": PATCH_DIGEST}


def test_off_preserves_every_reply_field(review_fixture, monkeypatch):
    monkeypatch.setattr(pr.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(pr, "uuid", SimpleNamespace(uuid4=lambda: UUID(int=1)))
    before = review_fixture()
    assert before["assessment"]["outcome"] == "insufficient_evidence"
    assert review_fixture(investigation=None) == before
    assert review_fixture(investigation={"results": []}) == before


@pytest.mark.parametrize("kind,base,patch,admitted,scope,outcome", [
    # LEAD NOTE 2026-12-02 (ruling F2): a lift needs admission like an accusation
    ("symptom", "failed", "passed", True, None, "supported_within_scope"),
    ("symptom", "failed", "failed", False, None, "insufficient_evidence"),  # R-A2
    ("symptom", "failed", "failed", True, None, "defect_detected"),  # R-A2
    ("variant", "failed", "failed", False, None, "insufficient_evidence"),
    ("variant", "failed", "failed", True, None, "defect_detected"),
    ("kept", "passed", "failed", True, True, "insufficient_evidence"),
])
def test_review_uses_probe_authority(review_fixture, tmp_path, monkeypatch, kind, base, patch, admitted, scope,
                                    outcome):
    value = investigation(record(kind, base, patch), target_in_scope=scope)
    if admitted:
        value["classes_path"] = calibration(tmp_path, **{"class": kind})
        # LEAD NOTE 2026-12-02 (ruling F1): an accusation needs both receipts matched in G6's receipt store
        value = bind_receipts(monkeypatch, value)
    got = review_fixture(investigation=value)
    assert got["completion_state"] == "qualified-draft"
    assessment = got["assessment"]
    assert assessment["outcome"] == outcome
    evidence = assessment["completion"]["investigation"][0]
    assert evidence["receipts"]["patch"] == "patch-receipt"
    if kind == "symptom" and patch == "passed":
        assert assessment["requirements"][0]["status"] == "passed_on_stated_checks"
        assert "checks_written_with_patch" not in {r["code"] for r in assessment["reasons"]}
    if outcome == "defect_detected":
        assert assessment["requirements"][0]["status"] == "failed"
    if outcome == "insufficient_evidence":
        assert assessment["completion"]["open_questions"][-1]["competing_outcomes"]["patch"] == "failed"


@pytest.mark.parametrize("changes", [{"written_by": "author"}, {"quotes_verified": False},
                                      {"base": "error"}, {"patch": "not_run"}])
def test_review_never_lifts_abstention_for_untrusted_probes(review_fixture, changes):
    got = review_fixture(investigation=investigation(record(**changes)))
    assert got["assessment"]["outcome"] == "insufficient_evidence"
    assert "checks_written_with_patch" in {r["code"] for r in got["assessment"]["reasons"]}


def test_unknown_requirement_and_duplicate_ids_are_refused(review_fixture):
    value = investigation(record())
    value["results"][0]["requirement_id"] = "unknown"
    assert review_fixture(investigation=value)["completion_state"] == "blocked-escalated"
    value = investigation(record())
    value["results"] *= 2
    assert review_fixture(investigation=value)["completion_state"] == "blocked-escalated"
