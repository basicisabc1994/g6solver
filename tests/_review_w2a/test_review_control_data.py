"""Review 1 of W2a (8a8a758d), control_data.py. Tests named test_finding_* fail on this commit for the reason in
their docstring; tests named test_control_* pass and show the fixture reaches the code. Synthetic and offline."""
from tests.host_guard import restore_host_guard  # LEAD NOTE 2026-12-06: undo() also undid the autouse no_real_host_program guard; restore it
import importlib

import pytest


def api():
    return importlib.import_module("g6.harness.control_data")


class Boundary:
    """Stands in for EventBoundary.write: records each call and the registry's reading of its data."""

    def __init__(self):
        self.calls = []

    def write(self, kind, data):
        from g6.harness.workflow.typed_schema import validate
        reasons = validate(kind, dict(data, w_version=1, session_id="c" * 64, seq=0, phase="repair"))
        self.calls.append((kind, dict(data), reasons))
        return ("result", len(self.calls))


def cell():
    return api().feature_cell("python", "function", "yes", "low", 1)


def scope_registry(*rows):
    return dict(version=1, schema_sha256=api().SCHEMA_SHA256, cells=list(rows))


def scope_row(scope_id=None, **changes):
    row = dict(scope_id=scope_id or cell()[0], schema_sha256=api().SCHEMA_SHA256, n=20, correct=18)
    row.update(changes)
    return row


def confidence_table(**changes):
    row = dict(outcome="defect_detected", phase="repair", family="codex", candidate="a" * 64, n=20, correct=3)
    row.update(changes)
    return dict(version=1, target="locked_patch_oracle_correct", cells=[row])


# ---------------------------------------------------------------- C1: writers raise into the caller

@pytest.mark.parametrize("bad_cell", [None, (), 5, ("a" * 64,)], ids=["none", "empty", "int", "one_item"])
def test_finding_c1_write_competence_raises_into_the_caller(bad_cell):
    """A cell that is not a (scope_id, schema) pair makes write_competence raise TypeError/IndexError at
    `scope_id=cell[0]` after competence() itself had already answered 'unknown'. The contract says the writers
    'call EventBoundary.write exactly once and return its WriteResult'."""
    boundary = Boundary()
    api().write_competence(boundary, bad_cell, None)       # raises here
    assert len(boundary.calls) <= 1


@pytest.mark.parametrize("outcome", ["accept", None, ["defect_detected"]], ids=["raw_verdict", "none", "list"])
def test_finding_c1_write_confidence_raises_into_the_caller(outcome):
    """An outcome outside the closed set (a raw verdict such as 'accept', None before a terminal outcome exists,
    or a non-string) makes write_confidence raise ValueError/TypeError instead of returning a refused result."""
    boundary = Boundary()
    api().write_confidence(boundary, outcome, "repair", "codex", "a" * 64, None)       # raises here
    assert len(boundary.calls) <= 1


def test_control_c1_valid_arguments_write_exactly_one_registered_event_each():
    boundary = Boundary()
    a = api()
    assert a.write_competence(boundary, cell(), a.read_registry()) == ("result", 1)
    assert a.write_mode(boundary, "low", "seen", False, competence_event="d" * 64) == ("result", 2)
    assert a.write_confidence(boundary, "none", "repair", "codex", "a" * 64, a.read_confidence_table()) == ("result", 3)
    assert [(kind, reasons) for kind, _, reasons in boundary.calls] == [
        ("competence_assessed", ()), ("mode_selected", ()), ("confidence_assessed", ())]
    # A mode write with invalid closed values does not raise: the registry refuses it.
    a.write_mode(boundary, "R3", "novel", False, competence_event=None)
    assert boundary.calls[-1][2] == ("field_type",)


# ---------------------------------------------------------------- C2: advice takes a number with no table behind it

def test_finding_c2_advice_accepts_a_number_that_no_table_cell_produced():
    """advice() reads `confidence_correct` from any mapping that says available=True. A field-completeness number
    (or a model's own number) wrapped in a dict requests slow re-evaluation, with no table digest, no n and no
    'measured' reason. W2 test 4 / the brief: only a frozen table cell may be the source of confidence_correct."""
    forged = {"available": True, "confidence_correct": 0.1}     # e.g. IntentContract's field completeness
    assert api().advice(forged, False, False)["action"] == "advise"


def test_control_c2_a_measured_cell_below_threshold_requests_slow_and_unavailable_advises():
    a = api()
    measured = a.confidence("defect_detected", "repair", "codex", "a" * 64, confidence_table())
    assert measured["available"] is True and measured["reason"] == "measured" and measured["n"] == 20
    assert a.advice(measured, False, False)["action"] == "slow"
    missing = a.confidence("defect_detected", "repair", "codex", "a" * 64, None)
    assert a.advice(missing, False, False)["action"] == "advise"
    edge = a.confidence("supported_within_scope", "repair", "codex", "a" * 64,
                        confidence_table(outcome="supported_within_scope", n=25, correct=20))
    assert edge["confidence_correct"] == 0.80 and a.advice(edge, False, False)["action"] == "advise"
    under = a.confidence("supported_within_scope", "repair", "codex", "a" * 64,
                         confidence_table(outcome="supported_within_scope", n=25, correct=19))
    assert a.advice(under, False, False)["action"] == "slow"


# ---------------------------------------------------------------- C3: two rows for one scope id

def test_finding_c3_two_rows_for_one_scope_id_give_an_order_dependent_answer():
    """_rows keys a scope row by (scope_id, row schema), so a registry may hold two rows for ONE scope id.
    competence() then takes whichever comes first: the same set of rows answers 'measured, inside scope' in one
    order and 'unknown' in the other. The contract says it 'uses exactly one matching row'."""
    a = api()
    current = scope_row(n=20, correct=20)
    stale = scope_row(schema_sha256="b" * 64, n=20, correct=0)
    first = a.competence(cell(), scope_registry(current, stale))
    second = a.competence(cell(), scope_registry(stale, current))
    assert (first["outside_scope"], first["reason"]) == (second["outside_scope"], second["reason"])


def test_control_c3_exact_duplicates_are_refused_and_cells_are_never_pooled():
    a = api()
    assert a.competence(cell(), scope_registry(scope_row(), scope_row()))["outside_scope"] == "unknown"
    other = a.feature_cell("python", "method", "yes", "low", 1)[0]
    pooled = a.competence(cell(), scope_registry(scope_row(n=10, correct=10), scope_row(other, n=10, correct=10)))
    assert pooled["reason"] == "low_sample" and pooled["n"] == 10 and pooled["outside_scope"] is True
    assert a.competence(cell(), scope_registry(scope_row(n=20, correct=16)))["reason"] == "measured"
    assert a.competence(cell(), scope_registry(scope_row(n=20, correct=15)))["reason"] == "below_threshold"
    assert a.competence(cell(), scope_registry(scope_row(n=19, correct=19)))["reason"] == "low_sample"


# ---------------------------------------------------------------- C4: the stored event for an unmeasured registry

def test_finding_c4_the_event_for_the_shipped_empty_registry_says_inside_scope():
    """W2.md step 5: 'outside_scope=true when no matching demonstrated cell'. The registry ships empty, so no cell
    is demonstrated; the stored competence_assessed event nevertheless carries outside_scope=false. A scorer that
    counts the boolean reads every fresh installation as inside measured scope."""
    a, boundary = api(), Boundary()
    a.write_competence(boundary, cell(), a.read_registry())
    kind, data, reasons = boundary.calls[-1]
    assert (kind, reasons, data["reason"]) == ("competence_assessed", (), "unknown")
    assert data["outside_scope"] is True


def test_control_c4_measured_and_unseen_cells_are_written_as_the_boolean_they_are():
    a, boundary = api(), Boundary()
    a.write_competence(boundary, cell(), scope_registry(scope_row()))
    assert (boundary.calls[-1][1]["outside_scope"], boundary.calls[-1][1]["reason"]) == (False, "measured")
    a.write_competence(boundary, cell(), scope_registry(scope_row("b" * 64)))
    assert (boundary.calls[-1][1]["outside_scope"], boundary.calls[-1][1]["reason"]) == (True, "unseen")
    assert all(reasons == () for _, _, reasons in boundary.calls)
    assert a.competence(cell(), a.read_registry())["outside_scope"] == "unknown"   # the Python value, as briefed


# ---------------------------------------------------------------- C5: a contradiction that was not observed

def test_finding_c5_an_unobserved_contradiction_routes_fast():
    """cold_mode reads `contradiction` by truthiness. None (no contradiction observation exists) is read as
    'no contradiction' and the fast route is chosen, while unknown risk and unknown novelty both route slow."""
    assert api().cold_mode("low", "seen", None)[0] == "slow"


def test_control_c5_cold_rule_table():
    a = api()
    assert a.cold_mode("low", "seen", False) == ("fast", "fallback")
    assert a.cold_mode("medium", "seen", False) == ("fast", "fallback")
    assert a.cold_mode("low", "seen", True) == ("slow", "contradiction")
    assert a.cold_mode("low", "unknown", True) == ("slow", "novelty")
    assert a.cold_mode("unknown", "unseen", True) == ("slow", "risk")
    assert a.cold_mode("high", "seen", False) == ("slow", "risk")
    assert a.cold_mode(None, "seen", False) == ("slow", "risk")


# ---------------------------------------------------------------- C7: no task text is a known, fast-eligible risk

@pytest.mark.parametrize("absent", [None, ""], ids=["none", "empty"])
def test_finding_c7_absent_task_text_is_classified_medium_not_unknown(absent):
    """risk() hands a missing text to the classifier, which stringifies it and answers its default tier R1 ('a
    default is not a signal', risk_signals.py). The adapter records that as the known tier `medium`, which the
    cold rule may route fast; an absent input is not `unknown`."""
    assert api().risk(absent) == "unknown"


# ---------------------------------------------------------------- sound: risk adapter and bounded reader

def test_control_risk_maps_only_the_classifier_tier(monkeypatch):
    from g6.core import risk_signals
    a = api()
    for tier, expected in (("R0", "low"), ("R1", "medium"), ("R2", "high"), ("R3", "high"), ("R4", "unknown"),
                           ("", "unknown"), (None, "unknown"), (["R0"], "unknown"), (0, "unknown")):
        monkeypatch.setattr(risk_signals, "classify", lambda text, tier=tier: (tier, ["PLANTED reason"]))
        assert a.risk("any task") == expected, tier

    def broken(text):
        raise RuntimeError("PLANTED")
    monkeypatch.setattr(risk_signals, "classify", broken)
    assert a.risk("any task") == "unknown"
    monkeypatch.setattr(risk_signals, "classify", lambda text: "R0")       # not the documented pair
    assert a.risk("any task") == "unknown"
    monkeypatch.undo()
    restore_host_guard(monkeypatch)  # LEAD NOTE 2026-12-06: undo() also undid the autouse no_real_host_program guard; restore it
    assert a.risk("delete production data") == "high" and a.risk("a short summary") == "low"
    assert a.cold_mode(a.risk("delete production data"), "seen", False)[0] == "slow"


def test_control_reader_cap_is_one_mebibyte_of_valid_json(tmp_path):
    import json
    a = api()
    body = json.dumps(confidence_table()).encode("utf-8")
    path = tmp_path / "table.json"
    path.write_bytes(body + b" " * (1024 * 1024 - len(body)))
    assert path.stat().st_size == 1024 * 1024 and a.read_confidence_table(path) == confidence_table()
    path.write_bytes(body + b" " * (1024 * 1024 + 1 - len(body)))          # still valid JSON, one byte over
    assert a.read_confidence_table(path) is None
    assert a.read_confidence_table(tmp_path / "absent.json") is None
    assert a.read_confidence_table(tmp_path) is None                         # a folder
    for raw in (b"[]", b"null", b'{"version":1,"cells":[],"cells":[]}', b'{"version":NaN}', b"\xff\xfe", b""):
        path.write_bytes(raw)
        assert a.read_registry(path) is None, raw
    path.write_bytes(b"\xef\xbb\xbf" + body)                                 # a byte-order mark is not an error
    assert a.read_confidence_table(path) == confidence_table()
    slow = iter([0.0, 1.0])
    path.write_bytes(body)
    assert a._read(path, clock=lambda: next(slow, 1.0)) is None             # a read that took a second is unavailable
    assert a._read(path, clock=lambda: 0.0) == confidence_table()


# ---------------------------------------------------------------- sound: confidence numbers

@pytest.mark.parametrize("table,reason", [
    (None, "missing"), ({}, "missing"), (dict(version=2, target="locked_patch_oracle_correct", cells=[]), "version_mismatch"),
    (dict(version=1, target="other", cells=[]), "version_mismatch"), (confidence_table(n=19, correct=19), "low_sample"),
    (confidence_table(candidate="b" * 64), "missing"), (confidence_table(n=20, correct=21), "missing"),
    (confidence_table(n=20.0), "missing"), (0.99, "missing"), ({"confidence_correct": 0.99, "available": True}, "missing"),
])
def test_control_no_number_without_a_measured_cell(table, reason):
    result = api().confidence("defect_detected", "repair", "codex", "a" * 64, table)
    assert result["available"] is False and result["reason"] == reason
    assert (result["n"], result["correct"]) == (0, 0)
    assert "confidence_correct" not in result and "outcome_hit_rate" not in result and "table_sha256" not in result
    assert 0.5 not in result.values()


def test_control_reject_fraction_and_real_registry_types():
    a, boundary = api(), Boundary()
    for correct in (0, 3, 20):
        a.write_confidence(boundary, "defect_detected", "repair", "codex", "a" * 64, confidence_table(correct=correct))
        kind, data, reasons = boundary.calls[-1]
        assert reasons == () and data["confidence_correct"] == correct / 20
        assert data["outcome_hit_rate"] == (20 - correct) / 20
        assert type(data["confidence_correct"]) is float and type(data["outcome_hit_rate"]) is float
