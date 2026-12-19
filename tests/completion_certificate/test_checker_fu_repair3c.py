"""Correction 3c: stable failures and native evidence, exercised with pinned real Lean."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess

import pytest

from tests.completion_certificate.pinned_lean import require_pinned_lean

from g6.completion_certificate import checker, generator, trusted
from g6.lean import runner
from g6.lean.envelope import OUTPUT_TOO_LARGE, TIME_LIMIT
from g6.lean.lean_output import parse_messages
from tests.completion_certificate.test_checker import GOLDEN, canonical, direct, sha, spec_for
from tests.completion_certificate.test_checker_fu_repair3 import NONCE, document, mini

PINNED = os.environ.get("G6_LEAN")


@pytest.fixture(scope="module")
def real_lean():
    program = require_pinned_lean()
    run = subprocess.run([program, "--version"], capture_output=True, encoding="utf-8", timeout=30)
    assert run.returncode == 0 and "version 4.32.0," in run.stdout, run.stdout
    return program


@pytest.mark.parametrize("case, expected", [
    ("elaboration", "G6_E_LEAN_ELABORATION_FAILED"),
    ("sorry", "G6_E_LEAN_SORRY"),
    ("axiom", "G6_E_LEAN_NONSTANDARD_AXIOM"),
    ("timeout", TIME_LIMIT), ("cap", OUTPUT_TOO_LARGE),
    ("malformed", trusted.OUTPUT), ("foreign", trusted.OUTPUT),
    ("duplicate", trusted.OUTPUT), ("truncated", trusted.OUTPUT),
    ("nonzero_inspector", trusted.OUTPUT), ("wrong_reply_version", trusted.OUTPUT),
    ("unknown_reason", trusted.OUTPUT), ("malformed_native", trusted.OUTPUT),
    ("compile_foreign", trusted.OUTPUT), ("compile_duplicate", trusted.OUTPUT),
    ("compile_truncated", trusted.OUTPUT),
    ("wrong_version", "G6_E_LEAN_VERSION_MISMATCH"),
])
def test_real_lean_failure_code_matrix(case, expected, real_lean, tmp_path):
    spec = mini()
    if case == "elaboration":
        spec["models"][0]["proof"] = "by exact False.elim True.intro\n"
    raw = generator.generate(spec, NONCE)
    execute_real = direct(tmp_path)
    calls = []

    def execute(program, args, source):
        calls.append(args)
        if case in {"timeout", "cap"} and args != ["--version"]:
            # Exercise the real production limit runner, including its Refusal codes.
            (tmp_path / "Proof.lean").write_bytes(source.encode())
            return runner._execute([program, *args], tmp_path, dict(os.environ),
                                   0.001 if case == "timeout" else 120, 1 if case == "cap" else 2_000_000,
                                   runner.DEFAULT_MEMORY_MB, {})
        if case == "sorry" and args[:1] == ["--json"] and args[2] == "Proof.olean":
            source = source.replace("by trivial\n", "by sorry\n")
        if case == "axiom" and args[:1] == ["--json"] and args[2] == "Proof.olean":
            ns = generator.private_namespace(spec)
            source = source.replace(f"namespace {ns}\n", f"namespace {ns}\naxiom hidden : True\n")
            source = source.replace("by trivial\n", "by exact hidden\n")
        code, output = execute_real(program, args, source)
        if args[:1] == ["--json"] and args[2] == "Proof.olean":
            if case == "compile_foreign":
                output = output.replace('"fileName":"Proof.lean"', '"fileName":"Foreign.lean"')
            elif case == "compile_duplicate":
                output = output.replace('"severity":', '"severity":"error","severity":', 1)
            elif case == "compile_truncated":
                output = output[:len(output) // 2]
        if case == "wrong_version" and args == ["--version"]:
            output = output.replace("4.32.0", "4.31.0")
        if args[:1] == ["--run"]:
            if case == "malformed":
                output = "not-json\n"
            elif case == "foreign":
                output = "foreign\n" + output
            elif case == "duplicate":
                output = output.replace('"schema":', '"schema":"g6.inspect/1","schema":', 1)
            elif case == "truncated":
                output = output[:len(output) // 2]
            elif case == "nonzero_inspector":
                code = 1
            elif case == "wrong_reply_version":
                output = output.replace("4.32.0", "4.31.0")
            elif case == "unknown_reason":
                reply = json.loads(output)
                reply["reason_code"] = "foreign-code"
                output = canonical(reply).decode()
            elif case == "malformed_native":
                reply = json.loads(output)
                reply["native_types"] = {"foreign": {"full_name": "other", "type_expr": "x", "axioms": []}}
                output = canonical(reply).decode()
        return code, output

    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=real_lean, execute=execute)
    assert calls, "every case must run real Lean"
    assert (result["verdict"], result["reason_code"], result["issued"]) == ("refused", expected, False), result


def native_spec(literal='"alpha  β"', declared=True):
    spec = mini()
    spec["native_decide"] = declared
    spec["helpers"] = [f"theorem native_goal : ({literal} = {literal}) ∧ True := by native_decide"]
    spec["models"][0]["proof"] = "by exact native_goal.2\n"
    spec["evidence"][0].update(strength="bounded", term=".weaken (by decide) (.proof goal_proof)")
    return spec


def test_malformed_inspector_unicode_is_unrecognised(real_lean, tmp_path):
    spec = mini()
    raw = generator.generate(spec, NONCE)
    execute_real = direct(tmp_path)

    def execute(program, args, source):
        code, output = execute_real(program, args, source)
        if args[:1] == ["--run"]:
            reply = json.loads(output)
            reply["detail"] = "\ud800"
            output = canonical(reply).decode()
        return code, output

    reply = trusted.inspect_environment(real_lean, raw.decode(), spec, execute=execute)
    assert reply["reason_code"] == trusted.OUTPUT, repr(reply)


def native_document(spec, raw, inspection):
    doc = json.loads(document(spec, raw))
    doc["known_discharged"][0]["strength"] = "bounded-checked"
    doc["known_unknowns"]["assumptions"] = [
        {"axiom": name, "receipt_id": None, "minter_version": None, "strength": "bounded-checked",
         "claim_sha256": checker.native_digest(value), "basis": "compiled evaluation",
         "checker": "Lean 4.32.0", "subject": "goal"}
        for name, value in sorted(inspection["native_types"].items())]
    doc["second_checker"]["replay_result_digest"] = sha(canonical({k: doc[k] for k in checker.TABLE}))
    return canonical(doc)


@pytest.mark.parametrize("literal", ['"alpha  β"', "'x'", "'\\\"'", '"Nat  String"'])
def test_literal_native_helper_acceptance_and_permission(literal, real_lean, tmp_path, monkeypatch):
    spec = native_spec(literal)
    raw = generator.generate(spec, NONCE)
    inspection = trusted.inspect_environment(real_lean, raw.decode(), spec, execute=direct(tmp_path))
    assert inspection["reason_code"] == "", inspection
    doc = native_document(spec, raw, inspection)
    result = checker.check_certificate(raw, doc, spec=spec, lean=real_lean, execute=direct(tmp_path))
    assert result["verdict"] == "accepted", result
    # Changing only the spec permission must refuse before any Lean execution.
    denied = native_spec(literal, declared=False)
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(denied, NONCE)
    with monkeypatch.context() as patch:
        patch.setattr(generator, "_spec", lambda spec: None)
        denied_raw = generator.generate(denied, NONCE)
    result = checker.check_certificate(denied_raw, document(denied, denied_raw), spec=denied, lean=real_lean,
                                       execute=direct(tmp_path))
    assert result["reason_code"] == checker.LAYOUT, result


def test_literal_native_helper_still_has_bounded_strength(real_lean, tmp_path):
    spec = native_spec()
    spec["evidence"][0].update(strength="proved", term=".proof goal_proof")
    raw = generator.generate(spec, NONCE)
    inspection = trusted.inspect_environment(real_lean, raw.decode(), spec, execute=direct(tmp_path))
    assert not inspection["reason_code"], inspection
    doc = json.loads(native_document(spec, raw, inspection))
    doc["known_discharged"][0]["strength"] = "proved"
    doc["second_checker"]["replay_result_digest"] = sha(canonical({k: doc[k] for k in checker.TABLE}))
    result = checker.check_certificate(raw, canonical(doc), spec=spec, lean=real_lean, execute=direct(tmp_path))
    assert result["reason_code"] == "G6_E_LEAN_NONSTANDARD_AXIOM", result


def test_missing_lean_cannot_accept_after_real_pin_control(real_lean, monkeypatch):
    assert real_lean == PINNED
    spec = mini()
    raw = generator.generate(spec, NONCE)
    monkeypatch.setenv("G6_LEAN", r"C:\nonexistent\g6-no-lean.exe")
    result = checker.check_certificate(raw, document(spec, raw), spec=spec)
    assert (result["verdict"], result["reason_code"]) == ("refused", "G6_E_LEAN_LEAN_MISSING"), result


def test_native_literal_exception_keeps_proofs_and_prefixed_literals_closed(real_lean, tmp_path):
    spec = native_spec()
    raw = generator.generate(spec, NONCE)
    assert not trusted.inspect_environment(real_lean, raw.decode(), spec, execute=direct(tmp_path))["reason_code"]
    for helper in [
        'def literal_host : String := "text"',
        'theorem literal_host : "a" = "a" := by rfl',
        'theorem literal_host : True := by have h : "a" = "a" := by rfl; trivial',
        'theorem literal_host : r"a" = r"a" := by native_decide',
        'theorem literal_host : s!"a" = s!"a" := by native_decide',
        'theorem literal_host : r#"a"# = r#"a"# := by native_decide',
    ]:
        changed = copy.deepcopy(spec)
        changed["helpers"].append(helper)
        with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
            generator.generate(changed, NONCE)
    spec["models"][0]["proof"] = 'by exact (show True from ("a" = "a"))\n'
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=real_lean, execute=direct(tmp_path))
    assert result["reason_code"] == checker.LAYOUT, result


def test_native_string_spacing_changes_structural_type_hash(real_lean, tmp_path):
    values = []
    for literal in ['"alpha β"', '"alpha  β"']:
        spec = native_spec(literal)
        raw = generator.generate(spec, NONCE)
        reply = trusted.inspect_environment(real_lean, raw.decode(), spec, execute=direct(tmp_path))
        assert not reply["reason_code"], reply
        value, = reply["native_types"].values()
        values.append(value)
    assert generator.native_proposition(values[0])["type_expr_sha256"] != generator.native_proposition(values[1])[
        "type_expr_sha256"]


@pytest.mark.parametrize("field", ["world", "policy", "claim", "proposition", "type", "term"])
def test_native_permission_keeps_other_literal_fields_closed(field, real_lean, tmp_path):
    # Start from a real compiled native helper, then test the other grammar boundaries.
    spec = native_spec()
    raw = generator.generate(spec, NONCE)
    assert trusted.inspect_environment(real_lean, raw.decode(), spec, execute=direct(tmp_path))["reason_code"] == ""
    if field in {"world", "policy"}:
        spec[field].append('def literal_host : String := "text"')
    elif field == "proposition":
        spec["receipts"] = [{"alias": "r_bad", "leaf": "tested", "proposition": '"a" = "a"'}]
    else:
        container = {"claim": "obligations", "type": "models", "term": "evidence"}[field]
        spec[container][0][field] = '"a" = "a"'
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(spec, NONCE)


def test_native_digest_changes_for_each_compiled_component(real_lean, tmp_path):
    # Import the fixed inspector itself, so the test cannot use a second Expr encoder.
    (tmp_path / "Inspect.lean").write_bytes(trusted.PROGRAM.read_bytes())
    run = subprocess.run([real_lean, "-o", "Inspect.olean", "Inspect.lean"], cwd=tmp_path,
                         capture_output=True, encoding="utf-8", timeout=120)
    assert run.returncode == 0, run.stdout + run.stderr
    sources = [
        "theorem subject : True := True.intro",
        "theorem renamed : True := True.intro",
        "theorem subject : True ∧ True := ⟨True.intro, True.intro⟩",
        "theorem subject : True := Classical.choice (show Nonempty True from ⟨True.intro⟩)",
    ]
    values = []
    for i, declaration in enumerate(sources):
        name = "renamed" if i == 1 else "subject"
        source = ('import Inspect\n' + declaration + '\nopen Lean Meta in\nrun_meta do\n'
                  f'  logInfo (← G6Inspect.nativeEvidence `{name}).compress\n')
        (tmp_path / "Probe.lean").write_bytes(source.encode())
        run = subprocess.run([real_lean, "--json", "Probe.lean"], cwd=tmp_path, capture_output=True,
                             encoding="utf-8", timeout=120, env=dict(os.environ, LEAN_PATH=str(tmp_path)))
        assert run.returncode == 0, run.stdout + run.stderr
        messages, other = parse_messages(run.stdout)
        assert not other and len(messages) == 1, run.stdout
        values.append(json.loads(messages[0]["text"]))
    components = [generator.native_proposition(v) for v in values]
    assert components[0]["full_name"] != components[1]["full_name"]
    assert components[0]["type_expr_sha256"] == components[1]["type_expr_sha256"]
    assert components[0]["axioms"] == components[1]["axioms"] == []
    assert components[0]["full_name"] == components[2]["full_name"] == components[3]["full_name"]
    assert components[0]["type_expr_sha256"] != components[2]["type_expr_sha256"]
    assert components[0]["type_expr_sha256"] == components[3]["type_expr_sha256"]
    assert components[0]["axioms"] != components[3]["axioms"]
    baseline = checker.native_digest(values[0])
    assert all(checker.native_digest(value) != baseline for value in values[1:])


def test_native_golden_digest_recomputes_from_real_inspector_components(real_lean, tmp_path):
    spec = spec_for("native_decide")
    raw = generator.generate(spec, NONCE)
    assert raw == (GOLDEN / "native_decide/Certificate.lean").read_bytes()
    inspection = trusted.inspect_environment(real_lean, raw.decode(), spec, execute=direct(tmp_path))
    assert inspection["reason_code"] == "", inspection
    components = json.loads((GOLDEN / "native_decide/native_propositions.json").read_bytes())
    doc = json.loads((GOLDEN / "native_decide/certificate.json").read_bytes())
    native = {a["axiom"]: a for a in doc["known_unknowns"]["assumptions"]
              if a["receipt_id"] is None and a["claim_sha256"] is not None}
    assert set(native) == set(components) == set(inspection["native_types"])
    for name, value in inspection["native_types"].items():
        part = components[name]
        assert part == generator.native_proposition(value)
        assert set(part) == {"full_name", "type_expr_sha256", "axioms"}
        assert part["full_name"] == name and part["axioms"] == sorted(set(part["axioms"]))
        assert part["type_expr_sha256"] == hashlib.sha256(value["type_expr"].encode()).hexdigest()
        assert native[name]["claim_sha256"] == sha(canonical(part)) == checker.native_digest(value)
        for key in part:
            changed = copy.deepcopy(part)
            changed[key] = [] if key == "axioms" else "changed"
            assert sha(canonical(changed)) != native[name]["claim_sha256"]
