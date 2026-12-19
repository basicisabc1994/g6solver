"""Follow-up 2 repair 1: two independent boundaries, using the real pinned Lean."""
from __future__ import annotations

import subprocess

import pytest

from tests.completion_certificate.pinned_lean import require_pinned_lean

from g6.completion_certificate import checker, generator, trusted
from g6.lean.envelope import Refusal, TIME_LIMIT
from tests.completion_certificate.test_checker import direct
from tests.completion_certificate.test_checker_fu_repair3 import NONCE, document, mini

# The pinned Lean 4.32.0 comes from G6_LEAN, as in test_checker_fu_repair3.py (no machine path here).


@pytest.fixture(scope="module")
def real_lean():
    program = require_pinned_lean()
    run = subprocess.run([program, "--version"], capture_output=True, encoding="utf-8", timeout=30)
    assert run.returncode == 0 and "version 4.32.0," in run.stdout
    return program


def execute_without(tmp_path, disabled):
    execute = direct(tmp_path)

    def run(program, args, source):
        if "Clean.olean" in args and disabled == "cleanBoundary":
            source = "\n".join(line for line in source.splitlines() if not line.startswith("#check_failure @")) + "\n"
        if args[:1] == ["--run"] and disabled:
            call = f"      {disabled} base env req\n"
            assert source.count(call) == 1, "the other boundary must actually be disabled"
            source = source.replace(call, "")
        return execute(program, args, source)
    return run


@pytest.mark.parametrize("disabled", [None, "environmentBoundary", "cleanBoundary"])
@pytest.mark.parametrize("owner", ["world", "helpers", "policy", "predicate", "model"])
def test_alias_shadow_refused_by_each_boundary(owner, disabled, real_lean, tmp_path):
    spec = mini()
    if owner == "predicate":
        spec["world_predicates"] = [{"name": "decide", "args": ["Nat"]}]
    elif owner == "model":
        spec["models"].append({"name": "decide", "type": "True", "proof": "by trivial\n"})
    else:
        spec[owner].append("def decide (p : Prop) : Bool := Bool.true")
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=real_lean,
                                       execute=execute_without(tmp_path, disabled))
    assert (result["verdict"], result["reason_code"]) == ("refused", checker.LAYOUT), result


ESCAPES = [
    "export Bool (true)",
    "open Bool in export Bool (false)",
    "def _root_.outside : Nat := 0",
    "end {ns}\ndef outside : Nat := 0\nnamespace {ns}",
    'notation "true" => Bool.false',
    'macro "true" : term => `(Bool.false)',
]


@pytest.mark.parametrize("fragment", ESCAPES)
def test_grammar_and_environment_diff_refuse_escape(fragment, real_lean, tmp_path, monkeypatch):
    spec = mini()
    spec["policy"] = ["def ok (_ : Nat) (_ : Obl) : Bool := Bool.true"]
    attack = fragment.replace("{ns}", generator.private_namespace(spec))
    spec["world"] = attack.splitlines()
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(spec, NONCE)
    # Same submitted text, bypassing grammar only in this test. Keep expected
    # structure honest and disable the other check to exercise the diff itself.
    spec = mini()
    spec["policy"] = ["def ok (_ : Nat) (_ : Obl) : Bool := Bool.true"]
    raw = generator.generate(spec, NONCE).decode()
    ns = generator.private_namespace(spec)
    attack = fragment.replace("{ns}", ns)
    raw = raw.replace(f"namespace {ns}\n", f"namespace {ns}\n{attack}\n", 1)
    result = trusted.inspect_environment(real_lean, raw, spec,
                                        execute=execute_without(tmp_path, "cleanBoundary"))
    assert result["reason_code"] == checker.LAYOUT, result
    assert "environment" in result["detail"], result


@pytest.mark.parametrize("proposition", [False, True])
def test_legitimate_spec_and_clean_process_has_no_world_text(proposition, real_lean, tmp_path):
    spec = mini()
    spec["world"] = ["def honest (n : Nat) : Nat := n + 714839"]
    spec["obligations"][0]["claim"] = "honest 0 = 714839"
    spec["models"][0].update(type="honest 0 = 714839", proof="by rfl\n")
    if proposition:
        spec["world"] = ["def honest (n : Nat) : Prop := n + 714839 = n + 714839"]
        spec["obligations"][0]["claim"] = "honest 0"
        spec["models"][0].update(type="honest 0", proof="by rfl\n")
    spec["helpers"] = ["theorem helper : True := by trivial"]
    raw = generator.generate(spec, NONCE)
    execute = direct(tmp_path)
    clean_sources = []

    def run(program, args, source):
        if "Clean.olean" in args:
            clean_sources.append(source)
            assert spec["world"][0] not in source
            assert "714839" not in source.split("axiom honest", 1)[0]
            assert spec["helpers"][0] not in source
            assert "by rfl" not in source
            assert "import Proof" not in source
        return execute(program, args, source)

    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=real_lean, execute=run)
    assert result["verdict"] == "accepted", result
    assert len(clean_sources) == 1


def test_clean_structural_comparison_uses_prelude_alias(real_lean, tmp_path):
    spec = mini()
    claim = "decide (1 = 2) = Bool.true"
    spec["obligations"][0]["claim"] = claim
    spec["models"][0].update(type=claim, proof="by rfl\n")
    raw = generator.generate(spec, NONCE).decode()
    ns = generator.private_namespace(spec)
    # Bypass source regeneration in-test, so the shadow is absent from the
    # structural spec. Only real clean elaboration and Expr comparison can
    # detect this; neither request-name checks nor the diff may help.
    raw = raw.replace(f"namespace {ns}\n", f"namespace {ns}\ndef decide (p : Prop) : Bool := Bool.true\n", 1)
    result = trusted.inspect_environment(real_lean, raw, spec,
                                        execute=execute_without(tmp_path, "environmentBoundary"))
    assert result["reason_code"] == checker.LAYOUT, result
    assert "clean structural claim mismatch" in result["detail"], result


@pytest.mark.parametrize("fault, expected", [("elaboration", trusted.ELAB), ("unknown", trusted.ELAB),
                                           ("malformed", trusted.OUTPUT), ("timeout", TIME_LIMIT)])
def test_clean_process_faults_refuse(fault, expected, real_lean, tmp_path):
    spec = mini()
    raw = generator.generate(spec, NONCE)
    execute = direct(tmp_path)
    seen = []

    def run(program, args, source):
        if "Clean.olean" in args:
            seen.append(args)
            if fault == "elaboration":
                source = source.replace("axiom claim0 : _root_.True", "example : False := by trivial")
            elif fault == "unknown":
                source = source.replace("axiom claim0 : _root_.True", "axiom claim0 : g6_missing_clean_constant")
            elif fault == "timeout":
                (tmp_path / "Proof.lean").write_bytes(source.encode())
                with pytest.raises(subprocess.TimeoutExpired):
                    subprocess.run([program, *args], cwd=tmp_path, capture_output=True, timeout=0.0001)
                raise Refusal(TIME_LIMIT, "real clean Lean process exceeded test deadline")
        code, output = execute(program, args, source)
        if "Clean.olean" in args and fault == "malformed":
            output += "malformed clean compiler reply\n"
        return code, output

    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=real_lean, execute=run)
    assert (result["verdict"], result["reason_code"]) == ("refused", expected), result
    assert len(seen) == 1


def test_structural_implicit_helper_keeps_existing_acceptance(real_lean, tmp_path):
    spec = mini()
    spec["helpers"] = ["theorem g6ImplicitHelper : a = a := by rfl"]
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=real_lean, execute=direct(tmp_path))
    assert result["verdict"] == "accepted", result
