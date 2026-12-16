"""Repair 3 defensive boundaries, using only the pinned real Lean from the environment."""
from __future__ import annotations

import json
import subprocess

import pytest

from tests.completion_certificate.pinned_lean import require_pinned_lean

from g6.completion_certificate import checker, generator, spec_lean, trusted
from g6.completion_certificate.model_term import one_model_term
from g6.lean import runner
from g6.lean.envelope import Refusal
from g6.lean.lean_output import FILE_NAME, parse_messages
from tests.completion_certificate.test_checker import direct
from tests.completion_certificate.test_checker_fu_repair3 import NONCE, document, mini


@pytest.fixture(scope="module")
def real_lean():
    program = require_pinned_lean()
    run = subprocess.run([program, "--version"], capture_output=True, encoding="utf-8", timeout=30)
    assert run.returncode == 0 and "version 4.32.0," in run.stdout
    return program


def simple():
    spec = mini()
    spec["policy"] = ["def ok (_ : Nat) (_ : Obl) : Bool := Bool.true"]
    return spec


def assert_compiles(program, execute, source):
    code, output = execute(program, ["--json", FILE_NAME], source)
    messages, other = parse_messages(output)
    assert code == 0 and not other and not any(m["severity"] == "error" for m in messages)


@pytest.mark.parametrize("option,value", [
    ("debug.skipKernelTC", "true"), ("maxRecDepth", "1000"), ("autoImplicit", "true"),
])
def test_grammar_refuses_options(option, value, real_lean, tmp_path):
    # A true control checks the installed Lean; no skipped-kernel source is executed.
    assert_compiles(real_lean, direct(tmp_path), "example : True := by trivial\n")
    text = f"set_option {option} {value} in True"
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        spec_lean.expression(text)
    assert not one_model_term(f"by set_option {option} {value} in trivial\n")


def test_option_text_in_native_literal_is_refused(real_lean, tmp_path):
    assert_compiles(real_lean, direct(tmp_path), "example : True := by trivial\n")
    spec = simple()
    spec["native_decide"] = True
    spec["helpers"] = ['theorem label : "set_option" = "set_option" := by native_decide']
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(spec, NONCE)


@pytest.mark.parametrize("replacement", [
    "def Obl.claim : {root}.Obl → Prop := fun _ => _root_.True\n",
    "def submittedOnly : Prop := _root_.True\n"
    "def Obl.claim : {root}.Obl → Prop := fun _ => let unused := submittedOnly; _root_.True\n",
], ids=["dispatcher-identity", "missing-clean-constant"])
def test_submitted_dispatcher_is_bound_to_clean(real_lean, tmp_path, replacement):
    spec = simple()
    raw = generator.generate(spec, NONCE).decode()
    root = "_root_." + generator.private_namespace(spec)
    original = f"def Obl.claim : {root}.Obl → Prop\n  | {root}.Obl.goal => _root_.True\n"
    assert raw.count(original) == 1
    raw = raw.replace(original, replacement.format(root=root))
    execute = direct(tmp_path)
    assert_compiles(real_lean, execute, raw)
    result = trusted.inspect_environment(real_lean, raw, spec, execute=execute)
    assert result["reason_code"] == checker.LAYOUT, result


@pytest.mark.parametrize("declaration", [
    "structure Outside where\n  value : Nat\ninstance : Repr Outside where\n  reprPrec _ _ := Std.Format.nil",
    "def outside : Nat → Nat\n  | 0 => 0\n  | n + 1 => n",
    "def outside (n : Nat) : Nat := n\nexample (n : Nat) : outside n = n := by unfold outside; rfl",
    "def outside : Nat := (fun n : Nat => n) 0",
    "inductive Outside where\n  | item\n  deriving Repr, DecidableEq",
], ids=["instance", "matcher", "equation", "auxiliary", "deriving"])
def test_environment_refuses_all_outside_declarations(real_lean, tmp_path, declaration):
    # Ordinary true declarations exercise inventory without forging evidence.
    spec = simple()
    raw = generator.generate(spec, NONCE).decode() + "\n" + declaration + "\n"
    execute = direct(tmp_path)
    assert_compiles(real_lean, execute, raw)
    result = trusted.inspect_environment(real_lean, raw, spec, execute=execute)
    assert result["reason_code"] == checker.LAYOUT, result
    assert "environment" in result["detail"], result


@pytest.mark.parametrize("path", [
    r"Q:\Example Folder\tool\Proof.lean", r"\\example\Example Folder\Proof.lean",
    "/example/Example Folder/Proof.lean", "~/Example Folder/Proof.lean",
])
def test_position_paths_with_spaces_are_masked_on_every_line(path):
    detail = trusted.format_detail("compiler", "goal", f"first message\n{path}:12:3: diagnostic")
    assert "Example" not in detail and "Proof.lean" not in detail, detail
    assert "diagnostic" in detail and len(detail) <= 400
    json.loads('"' + detail + '"')


def test_runner_setting_with_spaces_is_masked_whole(tmp_path, monkeypatch):
    missing = tmp_path / "Example Folder" / "bin" / "lean.exe"
    monkeypatch.setenv("G6_LEAN", str(missing))
    with pytest.raises(Refusal) as caught:
        runner.find_lean()
    detail = trusted.format_detail("runner", "boundary", caught.value.reason)
    assert "Example" not in detail and "Folder" not in detail and "lean.exe" not in detail, detail


def test_relative_runner_setting_value_is_masked_whole(monkeypatch):
    monkeypatch.setenv("G6_LEAN", "missing program value")
    with pytest.raises(Refusal) as caught:
        runner.find_lean()
    detail = trusted.format_detail("runner", "boundary", caught.value.reason)
    assert "missing program value" not in detail, detail


def test_legitimate_spec_still_certifies(real_lean, tmp_path):
    spec = simple()
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec,
                                       lean=real_lean, execute=direct(tmp_path))
    assert result["verdict"] == "accepted", result


def test_legitimate_native_still_certifies_at_bounded_tier(real_lean, tmp_path):
    from tests.completion_certificate.test_checker import (
        bounded_pair, bounded_spec, check, inspected_native, with_native_digest,
    )

    raw, doc = bounded_pair()
    evidence = inspected_native(real_lean, raw, bounded_spec(), tmp_path)
    result = check(raw, with_native_digest(doc, evidence), tmp_path, real_lean, spec=bounded_spec())
    assert result["verdict"] == "accepted", result
    assert doc["known_discharged"][0]["strength"] == "bounded-checked"
