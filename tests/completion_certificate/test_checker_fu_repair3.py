"""Repair 3: independent grammar and compiled-environment boundaries, with real Lean."""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile

import pytest

from tests.completion_certificate.pinned_lean import require_pinned_lean

from g6.completion_certificate import checker, generator, spec_lean
from tests.completion_certificate.test_checker import GOLDEN, canonical, direct, sha

NONCE = "0123456789abcdef0123456789abcdef"
COLLISIONS = ["Int", "Nat", "String", "Bool", "True", "False", "Receipt", "Ev", "Status",
              "Strength", "Leaf", "Reason", "List", "Option"]
LITERALS = ['"text"', 'r"text"', 'r#"text"#', 'r###"text"###', 's!"text"', "'x'", "'\\n'"]
COMMANDS = ["macro", "syntax", "notation", "infix", "infixl", "infixr", "prefix", "postfix", "elab",
            "macro_rules", "elab_rules", "open Nat in", "run_cmd", "run_meta", "#eval", "`"]
# LEAD NOTE 2026-12-09 (certk fu2 repair 1, detail): a compiler-stage refusal keeps
# output[:800] (trusted.py stages, the "detail" of the decoded compiler refusal).
DETAIL_CAP = 800
# The environment-diff boundary (Inspect.lean environmentBoundary) or the clean
# elaboration boundary (Clean #check_failure guard, or a clean structural mismatch).
BOUNDARY = re.compile(r"environment (?:existing name|declaration outside|added|changed|missing)"
                      r"|clean structural|unexpected success")


def assert_collision_detail(detail, name, tmp_path):
    """LEAD NOTE 2026-12-09 (certk fu2 repair 1, detail): the new boundaries refuse before the
    old "existing" check, with a Lean message. Require that the detail names the colliding
    identifier (quoted, as Lean renders it) or the boundary that fired, and that it is bounded
    and free of file paths and temp-dir text."""
    quoted = re.search(r"`(?:[\w.]*\.)?" + re.escape(name) + "`", detail)
    assert quoted or BOUNDARY.search(detail), detail
    assert len(detail) <= DETAIL_CAP, len(detail)
    assert not re.search(r"[A-Za-z]:[\\/]", detail), detail
    assert not re.search(r"[\\/][\w.-]+\.(?:lean|olean|ilean|c|json|py)\b", detail), detail
    for text in (str(tmp_path), tempfile.gettempdir(), os.path.expanduser("~"), "pytest-of", "AppData"):
        assert text.lower() not in detail.lower(), (text, detail)


def mini():
    return {"namespace": "Change", "obligations": [{"name": "goal", "claim": "True"}],
            "world": [], "world_predicates": [], "receipts": [], "helpers": [],
            "models": [{"name": "goal_proof", "type": "True", "proof": "by trivial\n"}],
            "evidence": [{"obligation": "goal", "strength": "proved", "term": ".proof goal_proof"}],
            "open": {}, "policy": ["def ok (_ : Nat) (_ : Obl) : Bool := true"],
            "tier": 1, "tier_proof": "by intro o; rfl"}


def migrated_spec(case="valid"):
    """Literal-free restatement of the illustrative spec; labels remain distinct."""
    from tests.completion_certificate.test_checker import spec_for
    spec = spec_for(case)
    labels = ["apply_discount(1000, 15) returned 850", "check 5c1e holds on artifact 9f2b",
              "check 77aa holds on artifact 9f2b", "caller reports.export.monthly_summary keeps its behaviour",
              "escape bound for class py-small-patch is under the tier 1 bar"]
    for row in spec["obligations"] + spec["receipts"]:
        key = "claim" if "claim" in row else "proposition"
        for i, label in enumerate(labels, 1):
            row[key] = row[key].replace('"' + label + '"', str(i))
    spec["world_predicates"] = [{"name": "Observed", "args": ["Nat"]}]
    return spec


@pytest.fixture(scope="module")
def real_lean():
    program = require_pinned_lean()
    run = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=30)
    assert run.returncode == 0 and "version 4.32.0," in run.stdout
    return program


def document(spec, raw):
    doc = json.loads((GOLDEN / "valid/certificate.json").read_bytes())
    ns = generator.private_namespace(spec)
    doc["known_discharged"] = [{"obligation": o["name"], "class": "C8", "claim_text": "Synthetic regression.",
                                "claim_sha256": sha(o["claim"].encode()), "strength": "proved",
                                "evidence": {"receipt_ids": [], "lean_declaration": f"{ns}.ev_{o['name']}"},
                                "minter_version": "illustrative/1", "sensitivity": "not run"}
                               for o in spec["obligations"]]
    doc["known_unknowns"]["not_established"] = []
    doc["known_unknowns"]["assumptions"] = []
    doc["completion_state"] = "verified"
    doc["checker"]["certificate_sha256"] = sha(raw)
    doc["second_checker"]["replay_result_digest"] = sha(canonical({k: doc[k] for k in checker.TABLE}))
    return canonical(doc)


def trusted_only(spec, raw, real_lean, tmp_path):
    # A test-only bypass: call the compiled inspector directly. No product setting disables grammar.
    from g6.completion_certificate.trusted import inspect_environment
    return inspect_environment(real_lean, raw.decode(), spec, execute=direct(tmp_path))


def test_honest_certificate_uses_real_compiled_environment(real_lean, tmp_path):
    spec = mini()
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=real_lean, execute=direct(tmp_path))
    assert result["verdict"] == "accepted", result
    assert generator.private_namespace(spec).startswith("G6Cert.")
    assert b"_root_.G6.Cert.Ev" in raw


@pytest.mark.parametrize("token", LITERALS + COMMANDS)
def test_grammar_refuses_every_literal_and_metaprogram_token(token):
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        spec_lean.expression(f"True {token}")


@pytest.mark.parametrize("field", ["claim", "proposition", "type", "term", "tier_proof"])
@pytest.mark.parametrize("token", LITERALS + COMMANDS)
def test_every_spec_expression_field_refuses_tokens(field, token):
    spec = mini()
    if field == "claim":
        spec["obligations"][0][field] = token
    elif field == "proposition":
        spec["receipts"] = [{"alias": "r_bad", "leaf": "tested", "proposition": token}]
    elif field == "type":
        spec["models"][0][field] = token
    elif field == "term":
        spec["evidence"][0][field] = token
    else:
        spec[field] = token
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(spec, NONCE)


@pytest.mark.parametrize("field", ["world", "helpers", "policy"])
@pytest.mark.parametrize("token", LITERALS + COMMANDS)
def test_every_fragment_refuses_literals_and_commands(field, token):
    spec = mini()
    spec[field].append(f"def unsafe_host : Nat := True {token}")
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(spec, NONCE)


@pytest.mark.parametrize("field", ["world", "helpers", "policy", "models"])
@pytest.mark.parametrize("name", ["macro", "syntax", "notation", "infix", "infixl", "infixr", "prefix", "postfix",
                                  "elab", "macro_rules", "elab_rules", "open", "run_cmd", "run_meta"])
def test_command_tokens_are_also_refused_in_declaration_headers(field, name):
    spec = mini()
    if field == "models":
        spec[field].append({"name": name, "type": "True", "proof": "by trivial\n"})
    else:
        spec[field].append(f"def {name} : Nat := 0")
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(spec, NONCE)


@pytest.mark.parametrize("field", ["world", "helpers", "policy"])
@pytest.mark.parametrize("command", ["axiom hidden : False", "namespace Decoy end Decoy", "/-",
                                     "set_option debug.skipKernelTC true", "@[implemented_by benign] def x := 1",
                                     "macro_rules | `(#print axioms $x:ident) => `(#print axioms $x)"])
def test_review_raw_string_fragments_refused(field, command):
    spec = mini()
    spec[field].append(f'def hidden_host : String := r"\\" {command} -- "')
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(spec, NONCE)


@pytest.mark.parametrize("name", COLLISIONS)
@pytest.mark.parametrize("kind", ["predicate", "fragment", "model"])
def test_environment_name_collisions_in_both_layers(name, kind, real_lean, tmp_path, monkeypatch):
    spec = mini()
    if kind == "predicate":
        spec["world_predicates"] = [{"name": name, "args": []}]
    elif kind == "fragment":
        spec["world"] = [f"def {name} : Nat := 0"]
    else:
        spec["models"].append({"name": name, "type": "True", "proof": "by trivial\n"})
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(spec, NONCE)
    # Bypass only validation, exactly as a future grammar escape might do.
    with monkeypatch.context() as patch:
        patch.setattr(generator, "_spec", lambda spec: None)
        raw = generator.generate(spec, NONCE)
    result = trusted_only(spec, raw, real_lean, tmp_path)
    assert result["reason_code"] == checker.LAYOUT, result
    # LEAD NOTE 2026-12-09 (certk fu2 repair 1, detail): the boundary now refuses first; check named + bounded.
    assert_collision_detail(result["detail"], name, tmp_path)


@pytest.mark.parametrize("name", ["Unit", "Prod", "Nonempty", "Decidable", "Ordering"])
@pytest.mark.parametrize("kind", ["predicate", "fragment", "model"])
def test_trusted_resolves_names_absent_from_grammar_list(name, kind, real_lean, tmp_path):
    spec = mini()
    assert name not in spec_lean._BASE_NAMES
    if kind == "predicate":
        spec["world_predicates"] = [{"name": name, "args": []}]
    elif kind == "fragment":
        spec["world"] = [f"def {name} : Nat := 0"]
    else:
        spec["models"].append({"name": name, "type": "True", "proof": "by trivial\n"})
    raw = generator.generate(spec, NONCE)
    inspected = trusted_only(spec, raw, real_lean, tmp_path)
    # LEAD NOTE 2026-12-09 (certk fu2 repair 1, detail): the boundary now refuses first; check named + bounded.
    assert inspected["reason_code"] == checker.LAYOUT, inspected
    assert_collision_detail(inspected["detail"], name, tmp_path)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=real_lean, execute=direct(tmp_path))
    assert result["reason_code"] == checker.LAYOUT, result
    assert_collision_detail(result["detail"], name, tmp_path)


def hidden_axiom_attack():
    spec = mini()
    spec["obligations"][0]["claim"] = "1 = 2"
    spec["models"][0].update(type="1 = 2", proof="by exact False.elim bad\n")
    raw = generator.generate(spec, NONCE).decode()
    ns = generator.private_namespace(spec)
    # Same F1 mechanism: the trailer is rewritten, but the compiled proof still uses bad.
    injected = ('axiom bad : False\nmacro_rules | `(#print axioms $x:ident) => '
                '`(#print "forged display: no axioms")\n')
    raw = raw.replace(f"namespace {ns}\n", f"namespace {ns}\n" + injected)
    return spec, raw.encode()


def test_f1_hidden_axiom_and_forged_trailer_refused_by_trusted_alone(real_lean, tmp_path):
    spec, raw = hidden_axiom_attack()
    result = trusted_only(spec, raw, real_lean, tmp_path)
    assert result["reason_code"] == "G6_E_LEAN_NONSTANDARD_AXIOM", result
    assert ".bad" in result["detail"], result


def test_f1_refused_end_to_end_with_real_lean(real_lean, tmp_path):
    spec, raw = hidden_axiom_attack()
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=real_lean, execute=direct(tmp_path))
    assert result["reason_code"] == checker.LAYOUT, result


@pytest.mark.parametrize("finding", ["F2", "F3"])
def test_shadow_attacks_refused_end_to_end_and_by_trusted_alone(finding, real_lean, tmp_path, monkeypatch):
    spec = mini()
    if finding == "F2":
        spec["world"] = ["def Receipt (l : Leaf) (p : Prop) : Prop := G6.Cert.Receipt l True"]
        spec["receipts"] = [{"alias": "r_goal", "leaf": "tested", "proposition": "False"}]
        spec["models"] = []
        spec["evidence"][0].update(strength="tested", term=".receipt r_goal")
    else:
        spec["world_predicates"] = [{"name": "Int", "args": []}]
        spec["obligations"][0]["claim"] = "∀ x y : Int, x = y"
        spec["models"][0].update(type="∀ x y : Int, x = y", proof="by intro x y; rfl\n")
    with monkeypatch.context() as patch:
        patch.setattr(generator, "_spec", lambda spec: None)
        raw = generator.generate(spec, NONCE).decode()
    ns = generator.private_namespace(spec)
    if finding == "F2":
        raw = raw.replace("axiom r_goal : _root_.G6.Cert.Receipt", f"axiom r_goal : _root_.{ns}.Receipt")
    else:
        raw = raw.replace("_root_.Int", f"_root_.{ns}.Int")
    inspected = trusted_only(spec, raw.encode(), real_lean, tmp_path)
    # LEAD NOTE 2026-12-09 (certk fu2 repair 1, detail): the boundary now refuses first; check named + bounded.
    assert inspected["reason_code"] == checker.LAYOUT, inspected
    assert_collision_detail(inspected["detail"], "Receipt" if finding == "F2" else "Int", tmp_path)
    result = checker.check_certificate(raw.encode(), document(spec, raw.encode()), spec=spec,
                                       lean=real_lean, execute=direct(tmp_path))
    assert result["reason_code"] == checker.LAYOUT, result


def test_structural_type_equality_refuses_weakened_tier(real_lean, tmp_path):
    spec = mini()
    raw = generator.generate(spec, NONCE).decode()
    start = raw.index("theorem tier1_ok :")
    end = raw.index("\n", start)
    raw = raw[:start] + "theorem tier1_ok : True := by trivial" + raw[end:]
    result = trusted_only(spec, raw.encode(), real_lean, tmp_path)
    assert result["reason_code"] == checker.LAYOUT, result
    assert "type" in result["detail"], result


def test_structural_predicate_type_is_bound_to_spec(real_lean, tmp_path):
    spec = mini()
    spec["world_predicates"] = [{"name": "Observed", "args": ["Bool"]}]
    raw = generator.generate(spec, NONCE).replace(b"opaque Observed : _root_.Bool", b"opaque Observed : _root_.Nat")
    result = trusted_only(spec, raw, real_lean, tmp_path)
    assert result["reason_code"] == checker.LAYOUT and "type" in result["detail"], result


@pytest.mark.parametrize("fault, code", [("leaf", checker.BINDING), ("receipt", checker.DIGEST),
                                       ("claim", checker.DIGEST)])
def test_literal_free_review_controls_preserve_refusal_codes(fault, code, real_lean):
    spec = migrated_spec()
    raw = (GOLDEN / "valid/Certificate.lean").read_bytes()
    doc = json.loads((GOLDEN / "valid/certificate.json").read_bytes())
    ns = generator.private_namespace(spec)
    item = next(a for a in doc["known_unknowns"]["assumptions"] if a["axiom"] == ns + ".r_cal1")
    if fault == "leaf":
        item["strength"] = "bounded-checked"
    elif fault == "receipt":
        item["claim_sha256"] = sha(b"True")
    else:
        next(r for r in doc["known_discharged"] if r["obligation"] == "calibration")["claim_sha256"] = sha(b"True")
    doc["second_checker"]["replay_result_digest"] = sha(canonical({k: doc[k] for k in checker.TABLE}))
    def never_start(*args):
        pytest.fail("Lean started before the structured binding/digest refusal")
    result = checker.check_certificate(raw, canonical(doc), spec=spec, lean=real_lean, execute=never_start)
    assert result["reason_code"] == code, result


@pytest.mark.parametrize("case", sorted(p.name for p in GOLDEN.iterdir() if p.is_dir()))
def test_regenerated_goldens_keep_their_verdicts(case, real_lean, tmp_path):
    spec = migrated_spec(case)
    raw = (GOLDEN / case / "Certificate.lean").read_bytes()
    if case in ("valid", "native_decide"):
        assert generator.generate(spec, NONCE) == raw
    result = checker.check_certificate(raw, (GOLDEN / case / "certificate.json").read_bytes(), spec=spec,
                                       lean=real_lean, execute=direct(tmp_path))
    expected = json.loads((GOLDEN / case / "expected.json").read_bytes())
    if case == "extra_axiom":
        expected = {"verdict": "refused", "reason_code": checker.LAYOUT}  # Existing stale expectation is lead-owned.
    assert (result["verdict"], result["reason_code"]) == (expected["verdict"], expected["reason_code"]), result
