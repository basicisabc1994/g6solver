"""W2a public control API acceptance; all observations are synthetic and offline."""
import importlib
import itertools
import json

import pytest


def api():
    return importlib.import_module("g6.harness.control_data")


def scope_table(cell, **changes):
    row = dict(scope_id=cell[0], schema_sha256=cell[1], n=20, correct=18)
    row.update(changes)
    return dict(version=1, schema_sha256=cell[1], cells=[row])


def confidence_table(outcome="defect_detected", **changes):
    row = dict(outcome=outcome, phase="repair", family="codex", candidate="a" * 64, n=20, correct=3)
    row.update(changes)
    return dict(version=1, target="locked_patch_oracle_correct", cells=[row])


def conf(table, outcome="defect_detected"):
    return api().confidence(outcome, "repair", "codex", "a" * 64, table)


def test_feature_cell_is_closed_stable_and_changes_with_every_feature():
    a = api()
    args = ["python", "function", "yes", "low", 1]
    cell = a.feature_cell(*args)
    assert cell == a.feature_cell(*args)
    assert all(len(part) == 64 for part in cell)
    for index, value in enumerate(["other", "method", "no", "medium", 2]):
        changed = args.copy()
        changed[index] = value
        assert a.feature_cell(*changed)[0] != cell[0]
        assert a.feature_cell(*changed)[1] == cell[1]
    for index, value in enumerate(["secret/path", "class", True, "R3", -1]):
        changed = args.copy()
        changed[index] = value
        with pytest.raises(ValueError):
            a.feature_cell(*changed)


@pytest.mark.parametrize("table", [None, {}, 0.99, {"confidence": 0.99}, {"version": 0, "cells": []},
                                   confidence_table(n=19), confidence_table(correct=True)])
def test_completeness_missing_stale_low_n_never_becomes_confidence(table):
    result = conf(table)
    assert result["available"] is False
    assert "confidence_correct" not in result and "outcome_hit_rate" not in result


def test_reject_correctness_is_not_inverted():
    result = conf(confidence_table())
    assert result["confidence_correct"] == 3 / 20
    assert result["outcome_hit_rate"] == 17 / 20
    assert result["target"] == "locked_patch_oracle_correct"


@pytest.mark.parametrize("outcome", ["supported_within_scope", "test_integrity_compromised", "insufficient_evidence", "none"])
def test_all_outcomes_get_correctness_but_only_verdicts_get_hit_rate(outcome):
    result = conf(confidence_table(outcome), outcome)
    assert result["confidence_correct"] == 3 / 20
    assert ("outcome_hit_rate" in result) == (outcome == "supported_within_scope")


def test_tables_are_exact_no_pooling_and_scope_unknown_is_not_a_refusal():
    a = api()
    cell = a.feature_cell("python", "function", "yes", "low", 1)
    for table in (None, {}, {"version": 0, "cells": []}):
        assert a.competence(cell, table)["outside_scope"] == "unknown"
    assert a.competence(cell, scope_table(cell))["outside_scope"] is False
    assert a.competence(cell, scope_table(cell, n=19))["reason"] == "low_sample"
    assert a.competence(cell, scope_table(cell, correct=1))["reason"] == "below_threshold"
    assert a.competence(("b" * 64, cell[1]), scope_table(cell))["reason"] == "unseen"
    assert conf(confidence_table(family="claude"))["available"] is False
    assert conf(confidence_table(candidate="b" * 64))["available"] is False
    assert a.competence(cell, scope_table(cell, schema_sha256="b" * 64))["outside_scope"] == "unknown"


def test_cold_rule_only_uses_its_three_inputs():
    for risk, novelty, contradiction in itertools.product(
            ["low", "medium", "high", "unknown"], ["seen", "unseen", "unknown"], [True, False]):
        mode, reason = api().cold_mode(risk, novelty, contradiction)
        assert mode == ("slow" if risk in ("high", "unknown") or novelty != "seen" or contradiction else "fast")
        assert (mode, reason) == api().cold_mode(risk, novelty, contradiction)


@pytest.mark.parametrize("value", [None, 0.0, 0.79, 0.80, 1.0])
def test_advice_has_no_enforcement_actions(value):
    confidence = {"available": value is not None}
    if value is not None:
        confidence["confidence_correct"] = value
    for scope, contradiction in itertools.product([True, False, "unknown"], [True, False]):
        result = api().advice(confidence, scope, contradiction)
        assert result["action"] in ("advise", "slow")
        assert result["threshold"] == 0.80 and result["calibrated"] is False
        assert result["action"] == ("slow" if value is not None and value < .8 or scope is True or contradiction else "advise")


def test_writers_make_one_typed_write_each():
    a = api()
    from g6.harness.workflow.typed_schema import validate
    token, calls = object(), []

    class Boundary:
        def write(self, kind, data):
            assert validate(kind, dict(data, w_version=1, session_id="c" * 64, seq=0, phase="repair")) == ()
            calls.append((kind, data))
            return token

    cell = a.feature_cell("python", "module", "unknown", "unknown", 0)
    assert a.write_competence(Boundary(), cell, None) is token
    assert calls[-1][1]["outside_scope"] is False and calls[-1][1]["reason"] == "unknown"
    assert a.write_mode(Boundary(), "unknown", "unknown", False, competence_event="d" * 64) is token
    assert a.write_confidence(Boundary(), "none", "repair", "codex", "a" * 64, None) is token
    assert [c[0] for c in calls] == ["competence_assessed", "mode_selected", "confidence_assessed"]
    assert calls[1][1]["router_kind"] == "cold_rule"


def test_shipped_tables_empty_and_bounded_reader(tmp_path):
    a = api()
    assert a.read_registry()["cells"] == [] and a.read_confidence_table()["cells"] == []
    path = tmp_path / "table.json"
    path.write_text(json.dumps(confidence_table()), encoding="utf-8")
    assert conf(a.read_confidence_table(path))["available"] is True
    path.write_bytes(b"x" * (1024 * 1024 + 1))
    assert a.read_confidence_table(path) is None
    path.write_text('{"version":1,"version":0}', encoding="utf-8")
    assert a.read_confidence_table(path) is None


def test_classified_risk_calls_shared_classifier(monkeypatch):
    from g6.core import risk_signals
    seen = []
    def classify(text):
        seen.append(text)
        return "R3", ["private reason"]
    monkeypatch.setattr(risk_signals, "classify", classify)
    assert api().risk("private task") == "high"
    assert seen == ["private task"]


def test_pure_frozen_reader_bounds_and_duplicate_keys(monkeypatch):
    from io import BytesIO
    from pathlib import Path
    a = api()
    assert a.read_registry()["schema_sha256"] == a.SCHEMA_SHA256
    for raw in (b"x" * (1024 * 1024 + 1), b'{"version":1,"version":0}', b'NaN'):
        monkeypatch.setattr(Path, "open", lambda *args, raw=raw, **kwargs: BytesIO(raw))
        assert a.read_confidence_table("unused") is None


def test_duplicate_cells_do_not_pool_and_version_is_exact_integer():
    table = confidence_table()
    table["cells"].append(dict(table["cells"][0]))
    assert conf(table)["available"] is False
    for version in (True, 1.0, 0):
        assert conf(dict(confidence_table(), version=version))["available"] is False


def test_mode_self_view_link_must_be_earlier_and_same_session():
    from types import SimpleNamespace
    calls = []
    session = "a" * 64
    existing = SimpleNamespace(event_id="b" * 64, kind="self_view", data={"session_id": session})
    boundary = SimpleNamespace(session_id=session, task="c" * 64, run="d" * 32,
                               record=SimpleNamespace(events=lambda **kwargs: [existing]),
                               write=lambda kind, data: calls.append(data))
    api().write_mode(boundary, "low", "seen", False, competence_event="e" * 64, self_view_event=existing.event_id)
    assert calls[-1]["self_view_event"] == existing.event_id
    existing.data["session_id"] = "f" * 64
    api().write_mode(boundary, "low", "seen", False, competence_event="e" * 64, self_view_event=existing.event_id)
    assert "self_view_event" not in calls[-1]
