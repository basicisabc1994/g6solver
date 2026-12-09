"""Follow-up repair 1: spec authority and pre-Lean closed fragments.

Synthetic transcripts exercise admission only; the real kernel remains Lean 4.32.0.
"""
from __future__ import annotations

import copy
import json

import pytest

from g6.completion_certificate import checker, generator
from g6.lean.envelope import NONSTANDARD_AXIOM
from tests.completion_certificate.test_checker_repair1 import NS, encoded, pair

NONCE = "0123456789abcdef0123456789abcdef"


def spec_for():
    return {
        "namespace": "Change",
        "obligations": [{"name": "calibration", "claim": "True"}],
        "world": [],
        "receipts": [{"alias": "r_cal1", "leaf": "tested", "proposition": "Obl.claim .calibration"}],
        "helpers": [], "models": [],
        "evidence": [{"obligation": "calibration", "strength": "tested", "term": ".receipt r_cal1"}],
        "open": {}, "policy": ["def ok (_ : Nat) (_ : Obl) : Bool := true"],
        "tier": 1, "tier_proof": "by intro o; cases o <;> rfl",
    }


def native_for(spec):
    """LEAD NOTE 4 (certk-p1-fu): a native auxiliary is owned by the spec's private namespace."""
    return generator.private_namespace(spec) + ".native_zero._native.native_decide.ax_1_1"


def tier_statement(spec, tier):
    """LEAD NOTE 4: the root-qualified tier statement the generator emits for ``spec``."""
    root = f"_root_.{generator.private_namespace(spec)}"
    return f"∀ o : {root}.Obl, _root_.Eq ({root}.ok {tier} o) _root_.Bool.true"


NATIVE_SPEC = {**spec_for(), "native_decide": True, "helpers": ["theorem native_zero : True := by native_decide"]}
NATIVE_NS = generator.private_namespace(NATIVE_SPEC)
NATIVE = native_for(NATIVE_SPEC)


def doc_for(spec):
    _, original = pair()
    ns = generator.private_namespace(spec)  # LEAD NOTE 4: the golden metadata, rebased to this spec's namespace
    original = json.loads(json.dumps(original).replace(NS, ns))
    doc = copy.deepcopy(original)
    row = copy.deepcopy(original["known_discharged"][-1])
    row["claim_sha256"] = checker._sha(spec["obligations"][0]["claim"].encode())
    doc["known_discharged"] = [row]
    doc["known_unknowns"]["not_established"] = []
    receipt = next(a for a in original["known_unknowns"]["assumptions"] if a["axiom"] == f"{ns}.r_cal1")
    doc["known_unknowns"]["assumptions"] = [copy.deepcopy(receipt)]
    doc["tier"]["reached"] = spec["tier"]
    return doc


def never_start(*args):
    pytest.fail("Lean started before mandatory preflight refusal, including --version")


def native_evidence(native, typ="True"):
    """LEAD NOTE 5 (certk-p1-fu): the fixed inspector's structured native evidence {full_name, type_expr, axioms};
    ``typ`` stands in for the type Expr representation in these synthetic replies."""
    return {"full_name": native, "type_expr": typ, "axioms": [native]}


def native_claim(native, typ="True"):
    """LEAD NOTE 5: the format's native claim digest, SHA-256 of canonical JSON {full_name, type_expr_sha256, axioms}."""
    evidence = native_evidence(native, typ)
    return checker._sha(json.dumps({"full_name": evidence["full_name"], "axioms": evidence["axioms"],
                                    "type_expr_sha256": checker._sha(evidence["type_expr"].encode("utf-8"))},
                                   sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8"))


def synthetic(native=None, typ="True"):
    def execute(program, arguments, text):
        if arguments == ["--version"]:
            return 0, "Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 1234, Release)"
        if arguments[0] != "--run":
            return 0, ""  # LEAD NOTE 4 (certk-p1-fu): only the fixed inspector's JSON reply is evidence
        request = json.loads(arguments[2])
        ns = request["namespace"]
        deps = sorted([f"{ns}.r_cal1"] + ([native] if native else []))
        names = [f"{ns}.ev_{e['name']}" for e in request["evidence"]]
        names += [f"{ns}.certificate", f"{ns}.tier{request['tier']}_ok"]
        return 0, json.dumps({"schema": "g6.inspect/1", "version": "4.32.0", "reason_code": "", "detail": "",
                              "axioms": {name: deps for name in names},
                              "native_types": {native: native_evidence(native, typ)} if native else {}})
    return execute


def check(spec, doc=None, raw=None, execute=never_start):
    raw = generator.generate(spec, NONCE) if raw is None else raw
    doc = doc_for(spec) if doc is None else doc
    return checker.check_certificate(raw, encoded(raw, doc), spec=spec, lean="unused", execute=execute)


BAD = [
    "-- axiom r_cal1 : Receipt .bounded (True)", "/-", "-/", "namespace Decoy", "section Decoy", "end Decoy",
    "axiom forged : False", "opaque forged : Prop", "@[implemented_by forged] def helper : Nat := 0",
    "@[extern bogus] def helper : Nat := 0", "extern forged", "def Obl.claim : Obl → Prop := fun _ => True",
    "def Obl.other : Nat := 0", "def r_cal1 : Nat := 0", "theorem tier1_ok : True := trivial",
    "theorem tier3_ok : True := trivial", "def certificate : Nat := 0", "theorem ev_calibration : True := trivial",
    "def helper : Nat := 0 axiom hidden : False", "def helper : Nat := 0; axiom hidden : False",
    "set_option debug.skipKernelTC true", "macro bogus : term => `(True)", "#check True",
]


@pytest.mark.parametrize("field", ["helpers", "world", "policy"])
@pytest.mark.parametrize("fragment", BAD)
def test_fragment_refused_before_lean(field, fragment):
    spec = spec_for()
    spec[field].append(fragment)
    # Use an independently valid source: spec validation must precede regeneration/Lean.
    clean = spec_for()
    clean_raw = generator.generate(clean, NONCE)
    result = check(spec, raw=clean_raw)
    assert (result["verdict"], result["reason_code"]) == ("refused", checker.LAYOUT), result
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(spec, NONCE)


@pytest.mark.parametrize("field", ["helpers", "world", "policy"])
def test_generator_closes_legacy_fragment_grammar(field):
    # Old schema: this previously generated a hidden receipt decoy without error.
    spec = spec_for()
    del spec["tier_proof"]
    spec["policy"].append("theorem tier1_ok : ∀ o, ok 1 o = true := by intro o; cases o <;> rfl")
    spec[field] += ["/-", "axiom r_cal1 : Receipt .bounded (True)", "-/"]
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(spec, NONCE)


def test_structured_metadata_accepts_matching_json():
    result = check(spec_for(), execute=synthetic())
    assert result["verdict"] == "accepted", result


@pytest.mark.parametrize("field, code", [("strength", checker.BINDING), ("proposition", checker.DIGEST),
                                         ("claim", checker.DIGEST)])
def test_metadata_is_bound_to_structured_spec(field, code):
    spec = spec_for()
    doc = doc_for(spec)
    if field == "claim":
        doc["known_discharged"][0]["claim_sha256"] = checker._sha(b"False")
    elif field == "strength":
        doc["known_unknowns"]["assumptions"][0]["strength"] = "bounded-checked"
    else:
        doc["known_unknowns"]["assumptions"][0]["claim_sha256"] = checker._sha(b"True")
    result = check(spec, doc)
    assert (result["verdict"], result["reason_code"]) == ("refused", code), result


@pytest.mark.parametrize("bar", ["True", "∃ o, ok 1 o = true", "∀ o, ok 0 o = true"])
def test_submitted_weaker_tier_statement_refused(bar):
    spec = spec_for()
    raw = generator.generate(spec, NONCE).replace(tier_statement(spec, 1).encode(), bar.encode())
    result = check(spec, raw=raw)
    assert (result["verdict"], result["reason_code"]) == ("refused", checker.LAYOUT), result


@pytest.mark.parametrize("tier", [0, 1, 2, 3])
def test_generator_owns_tier_statement(tier):
    spec = spec_for()
    spec["tier"] = tier
    raw = generator.generate(spec, NONCE)
    assert f"theorem tier{tier}_ok : {tier_statement(spec, tier)} := {spec['tier_proof']}\n".encode() in raw
    assert check(spec, execute=synthetic())["verdict"] == "accepted"


@pytest.mark.parametrize("enabled", [None, False, True])
@pytest.mark.parametrize("native", ["Lean.ofReduceBool", "Lean.trustCompiler", NATIVE])
def test_native_axioms_need_structured_permission(enabled, native):
    spec = spec_for()
    spec["helpers"] = ["theorem native_zero : True := by native_decide"]
    if enabled is not None:
        spec["native_decide"] = enabled
    doc = doc_for(spec)
    doc["known_unknowns"]["assumptions"].append({
        "axiom": native, "receipt_id": None, "minter_version": None, "strength": "bounded-checked",
        "claim_sha256": native_claim(native), "basis": "compiled evaluation", "checker": "Lean 4.32.0",  # LEAD NOTE 5
        "subject": "calibration",
    })
    doc["known_unknowns"]["assumptions"].sort(key=lambda a: a["axiom"])
    result = check(spec, doc, execute=synthetic(native) if enabled else never_start)
    if enabled:
        assert result["verdict"] == "accepted", result
    else:
        assert (result["verdict"], result["reason_code"]) == ("refused", NONSTANDARD_AXIOM), result


@pytest.mark.parametrize("native", [
    f"{NATIVE_NS}.missing._native.native_decide.ax_1_1",
    f"{NATIVE_NS}.native_zero_forge._native.native_decide.ax_1_1",
    f"{NATIVE_NS}.Decoy.native_zero._native.native_decide.ax_1_1",
    NATIVE + ".extra", NATIVE.replace("ax_1_1", "ax_x"), "Lean.ofReduceBool.extra",
])
def test_native_auxiliary_requires_regenerated_owner(native):
    spec = spec_for()
    spec["native_decide"] = True
    spec["helpers"] = ["theorem native_zero : True := by native_decide"]
    doc = doc_for(spec)
    doc["known_unknowns"]["assumptions"].append({
        "axiom": native, "receipt_id": None, "minter_version": None, "strength": "bounded-checked",
        "claim_sha256": checker._sha(b"True"), "basis": "compiled evaluation", "checker": "Lean 4.32.0",
        "subject": "calibration",
    })
    doc["known_unknowns"]["assumptions"].sort(key=lambda a: a["axiom"])
    result = check(spec, doc)
    assert (result["verdict"], result["reason_code"]) == ("refused", NONSTANDARD_AXIOM), result


def test_native_auxiliary_digest_is_derived_and_strength_is_capped():
    spec = spec_for()
    spec["native_decide"] = True
    spec["helpers"] = ["private theorem native_zero.{u} : True := by native_decide"]
    doc = doc_for(spec)
    doc["known_unknowns"]["assumptions"].append({
        "axiom": native_for(spec), "receipt_id": None, "minter_version": None, "strength": "bounded-checked",
        "claim_sha256": checker._sha(b"False"), "basis": "compiled evaluation", "checker": "Lean 4.32.0",
        "subject": "calibration",
    })
    doc["known_unknowns"]["assumptions"].sort(key=lambda a: a["axiom"])
    assert check(spec, doc, execute=synthetic(native_for(spec)))["reason_code"] == checker.DIGEST
    doc["known_discharged"][0]["strength"] = "proved"
    old = generator.private_namespace(spec)
    spec["evidence"][0]["strength"] = "proved"
    doc = json.loads(json.dumps(doc).replace(old, generator.private_namespace(spec)))  # LEAD NOTE 4: rebase
    # LEAD NOTE 5 (certk-p1-fu): the fresh claim digest is the inspector triple of the rebased native name.
    doc["known_unknowns"]["assumptions"][0]["claim_sha256"] = native_claim(native_for(spec))
    assert check(spec, doc, execute=synthetic(native_for(spec)))["reason_code"] == NONSTANDARD_AXIOM


@pytest.mark.parametrize("helper, typ", [
    ("private theorem native_zero : True := by native_decide", "True"),
    ("theorem native_zero.{u} : ULift.up.{u} (0 : Nat) = ULift.up.{u} (0 : Nat) := by native_decide",
     "ULift.up.{u} (0 : Nat) = ULift.up.{u} (0 : Nat)"),
    ('theorem native_zero : "alpha  β" = "alpha  β" := by native_decide', '"alpha  β" = "alpha  β"'),
    ("theorem native_zero : (Char.ofNat 34 = Char.ofNat 34) := by native_decide", "'\\\"' = '\\\"'"),
])
def test_native_header_and_literal_variants(helper, typ):
    spec = spec_for()
    spec["native_decide"] = True
    spec["helpers"] = [helper]
    doc = doc_for(spec)
    doc["known_unknowns"]["assumptions"].append({
        "axiom": native_for(spec), "receipt_id": None, "minter_version": None, "strength": "bounded-checked",
        "claim_sha256": native_claim(native_for(spec), typ), "basis": "compiled evaluation",  # LEAD NOTE 5
        "checker": "Lean 4.32.0", "subject": "calibration",
    })
    doc["known_unknowns"]["assumptions"].sort(key=lambda a: a["axiom"])
    result = check(spec, doc, execute=synthetic(native_for(spec), typ))
    assert result["verdict"] == "accepted", result


@pytest.mark.parametrize("mutation", [
    lambda s: s["receipts"].append(copy.deepcopy(s["receipts"][0])),
    lambda s: s["helpers"].append("def proof : Nat := 0"),
    lambda s: s["evidence"][0].update(strength="invented"),
    lambda s: s.update(native_decide="true"),
])
def test_invalid_structured_spec_refused_before_lean(mutation):
    spec = spec_for()
    raw = generator.generate(spec, NONCE)
    spec["models"] = [{"name": "proof", "type": "True", "proof": "by trivial\n"}]
    mutation(spec)
    result = check(spec, raw=raw)
    assert (result["verdict"], result["reason_code"]) == ("refused", checker.LAYOUT), result


@pytest.mark.parametrize("region", ["helpers", "world", "policy"])
def test_safe_definitions_and_explicit_match_arms_are_admitted(region):
    spec = spec_for()
    spec[region] += ["def helper (n : Nat) : Nat :=", "  match n with", "  | 0 => 0", "  | n + 1 => n"]
    result = check(spec, execute=synthetic())
    assert result["verdict"] == "accepted", result


@pytest.mark.parametrize("field, code", [("strength", checker.BINDING), ("proposition", checker.DIGEST),
                                         ("claim", checker.DIGEST)])
def test_spec_metadata_takes_precedence_over_stale_submitted_text(field, code):
    spec = spec_for()
    raw, doc = generator.generate(spec, NONCE), doc_for(spec)
    if field == "claim":
        spec["obligations"][0]["claim"] = "False"
    elif field == "strength":
        spec["receipts"][0]["leaf"] = "bounded"
    else:
        spec["receipts"][0]["proposition"] = "True"
    # Bind against the spec even before byte regeneration rejects the stale source.
    old, ns = generator.private_namespace(spec_for()), generator.private_namespace(spec)  # LEAD NOTE 4: rebase
    raw, doc = raw.replace(old.encode(), ns.encode()), json.loads(json.dumps(doc).replace(old, ns))
    result = check(spec, doc, raw=raw)
    assert (result["verdict"], result["reason_code"]) == ("refused", code), result


@pytest.mark.parametrize("native", ["Lean.ofReduceBool", "Lean.trustCompiler", NATIVE])
def test_native_permission_does_not_replace_an_assumption_binding(native):
    spec = spec_for()
    spec["native_decide"] = True
    spec["helpers"] = ["theorem native_zero : True := by native_decide"]
    result = check(spec, execute=synthetic(native))
    assert (result["verdict"], result["reason_code"]) == ("refused", NONSTANDARD_AXIOM), result
