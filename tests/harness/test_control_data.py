"""W2a public control API acceptance; all observations are synthetic and offline."""
import importlib
import itertools
import json
from collections.abc import Mapping
from types import SimpleNamespace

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
    # R-C2 (D-7): advice reads a number only from a measured table cell, so the fixture is one.
    confidence = conf(None) if value is None else conf(confidence_table(n=100, correct=round(value * 100)))
    assert confidence.get("confidence_correct") == value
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
    # R-C4 (D-13): no demonstrated cell covers the change
    assert calls[-1][1]["outside_scope"] is True and calls[-1][1]["reason"] == "unknown"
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


# Repair 1 (review 1 of 8a8a758d)
def capturing_boundary():
    from types import SimpleNamespace
    calls, token = [], object()
    return SimpleNamespace(write=lambda kind, data: (calls.append((kind, data)), token)[1]), calls, token


def test_repair_T1_writers_contain_errors_and_preserve_interrupts():
    from g6.harness.workflow.typed_writer import WriteResult
    a = api()
    boundary, calls, _ = capturing_boundary()
    missing = WriteResult("missing", missing=("internal_error",))
    for cell in (None, (), 5):
        assert a.write_competence(boundary, cell, None) == missing
    for outcome in ("accept", None, []):
        assert a.write_confidence(boundary, outcome, "repair", "codex", "a" * 64, None) == missing
    assert calls == []
    cell = a.feature_cell("python", "function", "yes", "low", 1)
    for error in (RuntimeError, KeyboardInterrupt):
        def broken(*args):
            raise error
        boundary.write = broken
        writers = (lambda: a.write_competence(boundary, cell, None),
                   lambda: a.write_mode(boundary, "low", {}, False, competence_event="a" * 64),
                   lambda: a.write_confidence(boundary, "none", "repair", "codex", "a" * 64, None))
        for writer in writers:
            if error is KeyboardInterrupt:
                with pytest.raises(KeyboardInterrupt):
                    writer()
            else:
                assert writer() == missing


def test_repair_T2_stored_scope_means_no_demonstrated_cell():
    a = api()
    cell = a.feature_cell("python", "function", "yes", "low", 1)
    other = a.feature_cell("python", "method", "yes", "low", 1)
    cases = [(cell, scope_table(cell), False, "measured"),
             (cell, scope_table(other), True, "unseen"),
             (cell, scope_table(cell, n=19), True, "low_sample"),
             (cell, scope_table(cell, correct=15), True, "below_threshold"),
             (cell, None, True, "unknown"), (cell, a.read_registry(), True, "unknown"),
             ((cell[0], "f" * 64), scope_table(cell), True, "version_mismatch")]
    boundary, calls, token = capturing_boundary()
    for own, registry, outside, reason in cases:
        assert a.write_competence(boundary, own, registry) is token
        assert (calls[-1][1]["outside_scope"], calls[-1][1]["reason"]) == (outside, reason)
        if reason in ("unknown", "version_mismatch"):
            assert a.competence(own, registry)["outside_scope"] == "unknown"


def test_repair_T3_scope_rows_are_unique_and_current():
    a = api()
    cell = a.feature_cell("python", "function", "yes", "low", 1)
    good = scope_table(cell)["cells"][0]
    stale = dict(good, schema_sha256="f" * 64)
    for rows in ([good, stale], [stale, good], [stale], [good, dict(good, n=21)]):
        got = a.competence(cell, dict(scope_table(cell), cells=rows))
        assert (got["outside_scope"], got["reason"]) == ("unknown", "unknown")
    other = a.feature_cell("python", "method", "yes", "low", 1)
    table = dict(scope_table(cell), cells=[good, scope_table(other)["cells"][0]])
    assert all(a.competence(own, table)["reason"] == "measured" for own in (cell, other))


def test_repair_T4_only_false_is_an_observed_absent_contradiction():
    for value in (None, 0, "", [], True):
        assert api().cold_mode("low", "seen", value) == ("slow", "contradiction")
    assert api().cold_mode("low", "seen", False) == ("fast", "fallback")


def test_repair_T5_absent_task_never_calls_classifier(monkeypatch):
    from g6.core import risk_signals
    with monkeypatch.context() as m:
        m.setattr(risk_signals, "classify", lambda _: pytest.fail("absent task classified"))
        for value in (None, "", " \t\n", 5, b"task"):
            assert api().risk(value) == "unknown"
    assert api().risk("rename a helper") == "medium"


def test_repair_T6_advice_requires_measured_confidence_and_handles_junk():
    class Broken(dict):
        def get(self, *args):
            raise RuntimeError
    class Contradiction:
        def __bool__(self):
            raise RuntimeError
    measured = conf(confidence_table())
    no_digest = {key: value for key, value in measured.items() if key != "table_sha256"}
    junk = [dict(available=True, confidence_correct=.1), no_digest,
            dict(measured, n=19), dict(measured, n=True), dict(measured, reason="missing"),
            dict(measured, available=1), None, 5, [], Broken()]
    for value in junk:
        assert api().advice(value, False, False)["action"] == "advise"
        result = api().advice(value, True, False)
        assert (result["action"], result["needed"]) == ("slow", "scope")
    assert api().advice(measured, False, False)["action"] == "slow"
    result = api().advice(None, False, Contradiction())
    assert (result["action"], result["needed"]) == ("slow", "execution")
    assert api().advice(conf(confidence_table(n=25, correct=20)), False, None)["action"] == "advise"


def test_repair_T7_mode_uses_the_competence_result():
    from g6.harness.workflow.typed_writer import WriteResult
    class Broken(dict):
        def get(self, *args):
            raise RuntimeError
    a = api()
    assert a.novelty({"reason": "measured"}) == "seen"
    assert a.novelty({"reason": "unseen"}) == "unseen"
    for value in [*({"reason": reason} for reason in
                    ("low_sample", "below_threshold", "version_mismatch", "unknown")),
                  {}, None, "seen", 5, WriteResult("off"), Broken()]:
        assert a.novelty(value) == "unknown"
    cell = a.feature_cell("python", "function", "yes", "low", 1)
    other = a.feature_cell("python", "method", "yes", "low", 1)
    boundary, calls, token = capturing_boundary()
    for known, contradiction, expected in (
            (a.competence(cell, scope_table(cell)), False, ("fast", "fallback", "seen")),
            (a.competence(cell, a.read_registry()), False, ("slow", "novelty", "unknown")),
            (a.competence(cell, scope_table(other)), False, ("slow", "novelty", "unseen")),
            ("seen", False, ("slow", "novelty", "unknown")),
            ({"reason": "measured"}, None, ("slow", "contradiction", "seen"))):
        assert a.write_mode(boundary, "low", known, contradiction, competence_event="a" * 64) is token
        data = calls[-1][1]
        assert (data["mode"], data["choice_reason"], data["novelty"]) == expected
        assert data["mode"] == a.cold_mode("low", a.novelty(known), contradiction)[0]


def test_repair_T8_shared_decoder_and_reader_policy(monkeypatch):
    import ast
    from io import BytesIO
    from pathlib import Path
    a = api()
    tree = ast.parse(Path(a.__file__).read_text(encoding="utf-8"))
    assert not any(isinstance(node, ast.Import) and any(alias.name == "json" for alias in node.names)
                   or isinstance(node, ast.ImportFrom) and node.module == "json" for node in ast.walk(tree))
    assert not any(isinstance(node, ast.Call) and ast.unparse(node.func) in
                   ("json.loads", "json.load", "json.JSONDecoder") for node in ast.walk(tree))
    for raw, expected in ((b'{"a":1,"a":2}', None), (b'{"a":NaN}', None), (b'\xff', None),
                          (b'\xef\xbb\xbf{}', {})):
        monkeypatch.setattr(Path, "open", lambda *args, **kwargs: BytesIO(raw))
        assert a._read("unused", clock=lambda: 0) == expected


def test_repair_T9_schema_is_immutable_and_digest_stays_shipped():
    from types import MappingProxyType
    a = api()
    assert isinstance(a.FEATURE_SCHEMA, MappingProxyType)
    assert isinstance(a.FEATURE_SCHEMA["language"], tuple)
    with pytest.raises(TypeError):
        a.FEATURE_SCHEMA["language"] = ("rust",)
    assert a.SCHEMA_SHA256 == a.read_registry()["schema_sha256"] == (
        "b8457920a3dc144bcd6acefdac4f7ab1fd1fa4b319e39d80324aad99caf40bd8")
    with pytest.raises(ValueError, match="invalid_feature"):
        a.feature_cell("rust", "function", "yes", "low", 1)


def test_repair_T10_nonfinite_reader_clock_is_unavailable():
    for tick in (float("nan"), float("inf")):
        assert api()._read(api()._DATA / "scope_registry.json", clock=lambda: tick) is None


def test_repair_T24_contract_records_scope_and_delivery_rules():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[2] / "docs/product_global_specs/w2_control_contract.md").read_text(
        encoding="utf-8")
    assert ("`outside_scope` in the event means no demonstrated cell covers the change; read\n"
            "`reason` to tell an unseen cell from an unmeasured installation.") in text
    assert ("W2b passes the summary's own bytes, exactly as `summary(view)`\n"
            "returned them, and nothing around them: text joined before or after is refused and nothing is stored.") in text
    assert "encodes unknown as" not in text


def test_mutant_C05_R2_is_high(monkeypatch):
    from g6.core import risk_signals
    monkeypatch.setattr(risk_signals, "classify", lambda _: ("R2", []))
    assert api().risk("task") == "high"


def test_mutant_C06_one_mebibyte_is_the_exact_cap(monkeypatch):
    from io import BytesIO
    from pathlib import Path
    a = api()
    raw = b"{}" + b" " * (1048576 - 2)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", lambda *args, **kwargs: BytesIO(raw))
        exact = a._read("unused", clock=lambda: 0)
        raw += b" "
        oversized = a._read("unused", clock=lambda: 0)
    assert exact == {}
    assert oversized is None


def test_mutant_C08_correct_cannot_exceed_n():
    a = api()
    cell = a.feature_cell("python", "function", "yes", "low", 1)
    assert not conf(confidence_table(correct=21))["available"]
    assert a.competence(cell, scope_table(cell, correct=21))["outside_scope"] == "unknown"


def test_mutant_C10_empty_registry_is_unknown():
    a = api()
    cell = a.feature_cell("python", "function", "yes", "low", 1)
    assert a.competence(cell, a.read_registry()) == dict(outside_scope="unknown", n=0, reason="unknown")


def test_mutant_C12_scope_threshold_includes_sixteen_of_twenty():
    a = api()
    cell = a.feature_cell("python", "function", "yes", "low", 1)
    assert a.competence(cell, scope_table(cell, correct=16))["reason"] == "measured"
    assert a.competence(cell, scope_table(cell, correct=15))["reason"] == "below_threshold"


def test_mutant_C22_mode_link_requires_self_view_kind():
    from types import SimpleNamespace
    boundary, calls, _ = capturing_boundary()
    boundary.session_id, boundary.task, boundary.run = "a" * 64, "b" * 64, "c" * 32
    other = SimpleNamespace(event_id="d" * 64, kind="mode_selected", data={"session_id": boundary.session_id})
    boundary.record = SimpleNamespace(events=lambda **kwargs: [other])
    api().write_mode(boundary, "low", {"reason": "measured"}, False,
                     competence_event="e" * 64, self_view_event=other.event_id)
    assert "self_view_event" not in calls[-1][1]


def test_mutant_C23_unseen_is_outside_scope():
    a = api()
    cell = a.feature_cell("python", "function", "yes", "low", 1)
    assert a.competence(("f" * 64, cell[1]), scope_table(cell))["outside_scope"] is True


def test_mutant_C24_weak_scope_cells_are_outside_scope():
    a = api()
    cell = a.feature_cell("python", "function", "yes", "low", 1)
    for changes in (dict(n=19), dict(correct=15)):
        assert a.competence(cell, scope_table(cell, **changes))["outside_scope"] is True


# Repair 2: review 2 control for M2/R17.
def test_control_advice_exception_and_none_sentences():
    C = api()
    good = conf(confidence_table("supported_within_scope", n=25, correct=19), "supported_within_scope")
    assert C.advice(good, False, False)["action"] == "slow"  # 0.76 measured, below threshold

    class Raising(Mapping):
        def __init__(self, bad):
            self.bad = bad
        def __getitem__(self, key):
            if key == self.bad:
                raise RuntimeError
            return good[key]
        def __iter__(self):
            return iter(good)
        def __len__(self):
            return len(good)
    for key in ("available", "reason", "n", "table_sha256", "confidence_correct"):
        got = C.advice(Raising(key), False, False)
        assert (got["action"], got["needed"]) == ("advise", "unknown"), key

    class Bad:
        def __bool__(self):
            raise ValueError
    assert (C.advice(None, False, Bad())["action"], C.advice(None, False, Bad())["needed"]) == ("slow", "execution")
    assert C.advice(None, False, None)["action"] == "advise"
    assert C.advice(good, False, None)["action"] == "slow"
    assert C.advice(None, "yes", None)["action"] == "advise"
    assert C.advice(SimpleNamespace(get=dict(good).get), False, False)["action"] == "advise"
