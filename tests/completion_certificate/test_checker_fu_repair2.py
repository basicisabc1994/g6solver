"""Follow-up repair 2: structured world predicates, never free-text opaque commands.

Synthetic replies test checker admission only; the real Lean test checks dependencies.
"""
from __future__ import annotations

import copy
import json

import pytest

from g6.completion_certificate import checker, generator
from g6.lean.envelope import NONSTANDARD_AXIOM
from tests.completion_certificate import test_golden as oracle
from tests.completion_certificate.test_checker import direct
from tests.completion_certificate.test_checker_fu_repair1 import (
    NONCE, check, never_start, spec_for, synthetic,
)
from tests.completion_certificate.test_checker_repair1 import encoded
from tests.completion_certificate.test_generator import SPEC

GOLDEN, lean432 = oracle.GOLDEN, oracle.lean432


def migrated_spec():
    spec = copy.deepcopy(SPEC)
    spec["world_predicates"] = [{"name": "Observed", "args": ["Nat"]}]
    # LEAD NOTE 2026-12-09 (certk-p1-fu ruling (a)): SPEC is already migrated, so drop only a free-text Observed
    # fragment if one is present (never `def discount`).
    spec["world"] = [w for w in spec["world"] if not w.startswith("opaque Observed")]
    return spec


@pytest.mark.parametrize("args, line", [
    ([], "opaque Observed : Prop\n"),
    (["String"], "opaque Observed : _root_.String → Prop\n"),
    (["Nat", "Bool"], "opaque Observed : _root_.Nat → _root_.Bool → Prop\n"),
])
def test_predicate_emission_byte_for_byte(args, line):
    spec = spec_for()
    spec["world"] = ["def world_value : Nat := 0"]
    baseline = generator.generate(spec, NONCE)
    old = generator.private_namespace(spec)
    spec["world_predicates"] = [{"name": "Observed", "args": args}]
    baseline = baseline.replace(old.encode(), generator.private_namespace(spec).encode())  # LEAD NOTE 4: rebase
    expected = baseline.replace(b"def world_value : _root_.Nat := 0\n",
                                (line + "def world_value : _root_.Nat := 0\n").encode())
    assert generator.generate(spec, NONCE) == expected


def test_predicate_list_order_and_empty_default():
    spec = spec_for()
    baseline = generator.generate(spec, NONCE)
    spec["world_predicates"] = []
    assert generator.generate(spec, NONCE) == baseline
    spec["world_predicates"] = [{"name": "Later", "args": []}, {"name": "Earlier", "args": ["Int"]}]
    baseline = baseline.replace(generator.private_namespace(spec_for()).encode(),
                                generator.private_namespace(spec).encode())  # LEAD NOTE 4: rebase
    expected = baseline.replace(b"def Obl.claim :", b"opaque Later : Prop\nopaque Earlier : _root_.Int \xe2\x86\x92 Prop\ndef Obl.claim :")
    assert generator.generate(spec, NONCE) == expected


@pytest.mark.parametrize("typ", ["Nat", "Int", "String", "Bool", "Prop"])
def test_closed_builtin_argument_types(typ):
    spec = spec_for()
    spec["world_predicates"] = [{"name": "Observed", "args": [typ]}]
    assert f"opaque Observed : {typ if typ == 'Prop' else '_root_.' + typ} → Prop\n".encode() in generator.generate(spec, NONCE)
    assert check(spec, execute=synthetic())["verdict"] == "accepted"


@pytest.mark.parametrize("name", ["_Observed", "Observed'", "Observed_2"])
def test_predicate_uses_fragment_identifier_grammar(name):
    spec = spec_for()
    spec["world_predicates"] = [{"name": name, "args": []}]
    assert f"opaque {name} : Prop\n".encode() in generator.generate(spec, NONCE)


def assert_refused(spec):
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(spec, NONCE)
    # The submitted pair is independently valid; even --version must not start.
    result = check(spec, raw=generator.generate(spec_for(), NONCE), execute=never_start)
    assert (result["verdict"], result["reason_code"]) == ("refused", checker.LAYOUT), result


@pytest.mark.parametrize("name", [
    "", "9Observed", "has space", "Observed.name", "Obl.claim", "Obl.calibration",
    "Observed\naxiom forged : False", "Observed--", "Observed;", "Ω", "opaque", "def", None, 3,
])
def test_bad_predicate_identifier_refused_before_lean(name):
    spec = spec_for()
    spec["world_predicates"] = [{"name": name, "args": []}]
    assert_refused(spec)


@pytest.mark.parametrize("name", [
    "Obl", "certificate", "r_cal1", "r_unused", "tier0_ok", "tier1_ok", "tier3_ok", "tierOther",
    "ev_calibration", "ev_unused", "model_proof", "world_value", "helper_value", "ok",
])
def test_predicate_name_collisions_refused_before_lean(name):
    spec = spec_for()
    spec["world"] = ["def world_value : Nat := 0"]
    spec["helpers"] = ["def helper_value : Nat := 0"]
    spec["models"] = [{"name": "model_proof", "type": "True", "proof": "by trivial\n"}]
    spec["world_predicates"] = [{"name": name, "args": []}]
    assert_refused(spec)


def test_duplicate_predicate_refused_before_lean():
    spec = spec_for()
    spec["world_predicates"] = [{"name": "Observed", "args": []}, {"name": "Observed", "args": ["String"]}]
    assert_refused(spec)


@pytest.mark.parametrize("typ", [
    "Unknown", "Obl", "Observed", "List Nat", "Nat → False", "Nat\naxiom forged : False", "Nat--", "", None, 3, {}, [],
])
def test_unknown_or_non_string_argument_type_refused_before_lean(typ):
    spec = spec_for()
    spec["world_predicates"] = [{"name": "Observed", "args": [typ]}]
    assert_refused(spec)


@pytest.mark.parametrize("args", [None, "String", {"type": "String"}, 1, True])
def test_non_list_arguments_refused_before_lean(args):
    spec = spec_for()
    spec["world_predicates"] = [{"name": "Observed", "args": args}]
    assert_refused(spec)


@pytest.mark.parametrize("predicates", [
    None, {}, "Observed", 1, [None], ["Observed"],
    [{"name": "Observed"}], [{"args": []}],
    [{"name": "Observed", "args": [], "body": "False"}],
])
def test_predicate_closed_schema_refused_before_lean(predicates):
    spec = spec_for()
    spec["world_predicates"] = predicates
    assert_refused(spec)


@pytest.mark.parametrize("field", ["world", "helpers", "policy"])
@pytest.mark.parametrize("fragment", ["opaque Observed (what : String) : Prop", "opaque Hidden : Prop"])
def test_free_text_opaque_stays_refused(field, fragment):
    spec = spec_for()
    spec["world_predicates"] = [{"name": "Structured", "args": []}]
    spec[field].append(fragment)
    assert_refused(spec)


def test_checker_accepts_regeneration_without_new_axiom_bindings():
    spec = spec_for()
    baseline = check(spec, execute=synthetic())
    spec["world_predicates"] = [{"name": "Observed", "args": ["Nat"]}]
    spec["obligations"][0]["claim"] = "Observed 1"
    result = check(spec, execute=synthetic())
    assert baseline["verdict"] == result["verdict"] == "accepted", result
    baseline = json.loads(json.dumps(baseline).replace(generator.private_namespace(spec_for()),
                                                        generator.private_namespace(spec)))  # LEAD NOTE 4: rebase
    assert result["axioms"] == baseline["axioms"]
    assert result["issued"] is False


@pytest.mark.parametrize("replacement", [
    "", "opaque Observed (what : String) : Prop\n", "opaque Observed : _root_.Nat → Prop\n",
    "opaque Observed : _root_.String → Prop \n",
])
def test_checker_refuses_changed_predicate_bytes_before_lean(replacement):
    spec = spec_for()
    spec["world_predicates"] = [{"name": "Observed", "args": ["String"]}]
    raw = generator.generate(spec, NONCE).replace(b"opaque Observed : _root_.String \xe2\x86\x92 Prop\n", replacement.encode())
    result = check(spec, raw=raw)
    assert (result["verdict"], result["reason_code"]) == ("refused", checker.LAYOUT), result


def test_predicate_does_not_become_an_allowed_axiom():
    spec = spec_for()
    spec["world_predicates"] = [{"name": "Observed", "args": []}]
    result = check(spec, execute=synthetic(f"{generator.private_namespace(spec)}.Observed"))
    assert (result["verdict"], result["reason_code"]) == ("refused", NONSTANDARD_AXIOM), result


def test_generate_and_check_real_lean_preserves_certificate_axioms(lean432, tmp_path):
    # Trusted fixture source uses the direct runner, as in existing certificate tests.
    # Compare against the original golden with the same kernel, then the frozen oracle.
    execute = direct(tmp_path)
    original = (GOLDEN / "valid/Certificate.lean").read_bytes()
    original_doc = json.loads((GOLDEN / "valid/certificate.json").read_bytes())
    spec = migrated_spec()
    raw = generator.generate(spec, NONCE)
    before = checker._Layout(original.decode(), original_doc, spec)
    before_deps = checker._dependencies(original.decode(), before, checker._answers(lean432, original.decode(), execute))
    result = checker.check_certificate(raw, encoded(raw, original_doc), spec=spec, lean=lean432, execute=execute)
    assert result["verdict"] == "accepted" and result["issued"] is False, result
    expected = json.loads((GOLDEN / "valid/expected.json").read_bytes())["axioms"]
    assert result["axioms"] == before_deps == expected
    assert all(f"{generator.private_namespace(spec)}.Observed" not in deps for deps in result["axioms"].values())

