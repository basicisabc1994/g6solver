"""Follow-up 2 repair 2: real Lean attribute and bounded diagnostic regressions."""
from __future__ import annotations

import json
import re
import subprocess

import pytest

from tests.completion_certificate.pinned_lean import require_pinned_lean

from g6.completion_certificate import checker, generator, trusted
from g6.lean.lean_output import FILE_NAME, parse_messages
from tests.completion_certificate.test_checker import (
    bounded_pair, bounded_spec, check, direct, inspected_native, with_native_digest,
)
from tests.completion_certificate.test_checker_fu_repair3 import NONCE, document, mini

LONG = "w" + "x" * 899
CAP = 400


@pytest.fixture(scope="module")
def real_lean():
    program = require_pinned_lean()
    run = subprocess.run([program, "--version"], capture_output=True, encoding="utf-8", timeout=30)
    assert run.returncode == 0 and "version 4.32.0," in run.stdout
    return program


def lean_ok(program, execute, text):
    code, output = execute(program, ["--json", FILE_NAME], text)
    messages, other = parse_messages(output)
    assert code == 0 and not other and not any(m["severity"] == "error" for m in messages), output


@pytest.mark.parametrize("attribute", ["implemented_by", "extern", "csimp", "init", "builtin_init", "export"])
@pytest.mark.parametrize("private", [False, True], ids=["world", "private"])
def test_compiler_attribute_entries_refused(attribute, private, real_lean, tmp_path):
    spec = mini()
    spec["policy"] = ["def ok (_ : Nat) (_ : Obl) : Bool := Bool.true"]
    ns = generator.private_namespace(spec)
    target = "private " if private else ""
    if attribute == "csimp":
        attack = (f"{target}def flag (n : Nat) : Nat := n\n"
                  "def flagImpl (n : Nat) : Nat := n\n"
                  "@[csimp] theorem flag_eq : flag = flagImpl := rfl")
    elif attribute in {"init", "builtin_init"}:
        attack = ("def boot : IO Nat := pure 0\n"
                  f"@[{attribute} boot] {target}def flag : Nat := 0")
    else:
        tag = {"extern": 'extern "g6_attr_probe"', "export": "export g6_attr_probe",
               "implemented_by": "implemented_by flagImpl"}[attribute]
        attack = ("def flagImpl (n : Nat) : Nat := n\n"
                  f"@[{tag}] {target}def flag (n : Nat) : Nat := n")
    raw = generator.generate(spec, NONCE).decode()
    raw = raw.replace(f"namespace {ns}\n", f"namespace {ns}\n{attack}\n", 1)
    execute = direct(tmp_path)
    lean_ok(real_lean, execute, raw)
    result = trusted.inspect_environment(real_lean, raw, spec, execute=execute)
    assert result["reason_code"] == checker.LAYOUT, result
    assert "environment" in result["detail"] and attribute in result["detail"], result


@pytest.mark.parametrize("attribute", ["implemented_by", "extern", "csimp", "init", "builtin_init", "export"])
def test_compiler_attribute_entry_on_prelude(attribute, real_lean, tmp_path):
    """An entry targeting a pre-existing name outside the submitted namespace."""
    spec = mini()
    spec["policy"] = ["def ok (_ : Nat) (_ : Obl) : Bool := Bool.true"]
    ns = generator.private_namespace(spec)
    target = "_root_.G6.Cert.Strength.rank"
    attack = f"def flagImpl : _root_.G6.Cert.Strength → Nat := {target}\n"
    if attribute == "csimp":
        attack += f"@[csimp] theorem flag_eq : {target} = flagImpl := rfl"
    elif attribute in {"init", "builtin_init"}:
        attack += (f"def boot : IO (_root_.G6.Cert.Strength → Nat) := pure {target}\n"
                   f"attribute [{attribute} boot] {target}")
    else:
        tag = {"extern": 'extern "g6_attr_probe"', "export": "export g6_attr_probe",
               "implemented_by": "implemented_by flagImpl"}[attribute]
        attack += f"attribute [{tag}] {target}"
    raw = generator.generate(spec, NONCE).decode()
    raw = raw.replace(f"namespace {ns}\n", f"namespace {ns}\n{attack}\n", 1)
    execute = direct(tmp_path)
    lean_ok(real_lean, execute, raw)
    result = trusted.inspect_environment(real_lean, raw, spec, execute=execute)
    assert result["reason_code"] == checker.LAYOUT, result
    assert "environment" in result["detail"] and attribute in result["detail"], result


def assert_detail(detail, stage, identifier, tmp_path):
    assert detail.startswith(f"{stage}: `{identifier[:32]}"), detail
    assert len(detail) <= getattr(trusted, "DETAIL_CAP", CAP) <= CAP, detail
    assert "\n" not in detail and "\r" not in detail and "\t" not in detail, detail
    assert not re.search(r"[A-Za-z]:[\\/]|[/\\][\w.-]+\.(?:lean|olean|py|json)\b", detail), detail
    assert str(tmp_path).lower() not in detail.lower()
    json.loads('"' + detail + '"')  # no partial or unescaped JSON escape unit


@pytest.mark.parametrize("collider", ["max", "not", "decide"])
def test_clean_collision_error_precedes_information(collider, real_lean, tmp_path):
    spec = mini()
    spec["world"] = [f"def aa{i} : Nat := {i}" for i in range(1, 5)]
    spec["world"].append(f"def {collider} (n : Nat) : Nat := n")
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=real_lean,
                                       execute=direct(tmp_path))
    assert result["reason_code"] == checker.LAYOUT, result
    assert_detail(result["detail"], "clean boundary", collider, tmp_path)


@pytest.mark.parametrize("stage", ["compiler", "inspector", "clean boundary", "environment boundary"])
@pytest.mark.parametrize("identifier", ["zz_problem", LONG], ids=["short", "long"])
def test_stage_details(stage, identifier, real_lean, tmp_path):
    spec = mini()
    spec["policy"] = ["def ok (_ : Nat) (_ : Obl) : Bool := Bool.true"]
    spec["world"] = [f"def aa{i} : Nat := {i}" for i in range(1, 5)]
    if stage == "compiler":
        spec["world"].append(f"def {identifier} : Nat := Bool.true")
    elif stage == "inspector":
        spec["world"].append("theorem hidden : True := (fun _ => True.intro) (sorryAx True Bool.false)")
        spec["models"][0]["name"] = identifier
        spec["models"][0]["proof"] = "by exact hidden\n"
        spec["evidence"][0]["term"] = f".proof {identifier}"
    elif stage == "clean boundary":
        spec["world"].append("def keep (n : Nat) (h : n = n) : Nat := n")
        spec["obligations"][0].update(name=identifier, claim="keep 1 (by rfl) = 1")
        spec["models"][0].update(type="keep 1 (by rfl) = 1", proof="by rfl\n")
        spec["evidence"][0]["obligation"] = identifier
    raw = generator.generate(spec, NONCE)
    base_execute = direct(tmp_path)

    def execute(program, args, source):
        code, output = base_execute(program, args, source)
        if args[:1] == ["--run"]:
            assert len(json.loads(output)["detail"]) <= CAP  # source cap, before the bridge
        return code, output

    if stage == "environment boundary":
        ns = generator.private_namespace(spec)
        text = raw.decode().replace(f"namespace {ns}\n",
                                  f"namespace {ns}\ndef _root_.{identifier} : Nat := 0\n", 1)
        lean_ok(real_lean, execute, text)
        result = trusted.inspect_environment(real_lean, text, spec, execute=execute)
    else:
        result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=real_lean, execute=execute)
    assert result["reason_code"], result
    assert_detail(result["detail"], stage, identifier, tmp_path)


def test_legitimate_spec_still_certifies(real_lean, tmp_path):
    spec = mini()
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=real_lean, execute=direct(tmp_path))
    assert result["verdict"] == "accepted", result


def test_legitimate_native_still_certifies_at_bounded_tier(real_lean, tmp_path):
    text, doc = bounded_pair()
    evidence = inspected_native(real_lean, text, bounded_spec(), tmp_path)
    doc = with_native_digest(doc, evidence)
    result = check(text, doc, tmp_path, real_lean, spec=bounded_spec())
    assert result["verdict"] == "accepted", result
    assert json.loads(json.dumps(doc))["known_discharged"][0]["strength"] == "bounded-checked"


def test_refusal_keeps_def_theorem():
    from tests.completion_certificate.test_checker import GOLDEN, spec_for

    def never_start(*args):
        pytest.fail("Lean started before the closed grammar refusal")

    result = checker.check_certificate(
        (GOLDEN / "extra_axiom/Certificate.lean").read_bytes(),
        (GOLDEN / "extra_axiom/certificate.json").read_bytes(),
        spec=spec_for("extra_axiom"), execute=never_start,
    )
    assert result["verdict"] == "refused" and result["reason_code"] == checker.LAYOUT, result
    assert "only def/theorem declarations" in result["detail"], result


@pytest.mark.parametrize("word", ["def/theorem", "a/b", "aliases/exports", "a/b/c", "/single"])
def test_formatter_keeps_slash_words(word):
    detail = trusted.format_detail("checker", "boundary", f"only {word} remains")
    assert detail == f"checker: `boundary`: only {word} remains"


@pytest.mark.parametrize("path", [
    r"C:\probe\source.lean", "C:/probe/source.lean", r"\\server\share\source.lean",
    "/probe/source.lean", "~/source.lean", r"~\source.lean", "~", "~fixture/source.lean",
])
def test_formatter_masks_absolute_path_token_only(path):
    detail = trusted.format_detail("compiler", "broken", f"opened {path} then stopped")
    # LEAD NOTE 12-11 certk mask pins: the unquoted path consumes its field.
    assert detail == "compiler: `broken`: opened <path>"
    assert not any(part in detail for part in ("C:", "probe", "source.lean", "server", "share", "~", "fixture"))


@pytest.mark.parametrize("file", ["Proof.lean", r"C:\probe\Proof.lean", "/probe/Proof.lean"])
def test_formatter_removes_lean_position_prefix(file):
    detail = trusted.format_detail("compiler", "broken", f"{file}:12:3: error: def/theorem refused")
    assert detail == "compiler: `broken`: error: def/theorem refused"


def test_formatter_removes_real_lean_position_prefix(real_lean, tmp_path):
    code, output = direct(tmp_path)(real_lean, [FILE_NAME], "def broken : Nat := Bool.true\n")
    assert code != 0 and re.match(re.escape(FILE_NAME) + r":\d+:\d+: error:", output), output
    detail = trusted.format_detail("compiler", "broken", output)
    assert detail.startswith("compiler: `broken`: error:"), detail
    assert FILE_NAME not in detail
    assert_detail(detail, "compiler", "broken", tmp_path)


@pytest.mark.parametrize("quote", ['"', "'", "`"])
def test_formatter_masks_quoted_path_with_spaces(quote):
    detail = trusted.format_detail("runner", "boundary", f"opened {quote}/probe/with spaces.lean{quote} then stopped")
    decoded = json.loads('"' + detail + '"')
    assert decoded == f"runner: `boundary`: opened {quote}<path>{quote} then stopped"


def test_formatter_masks_path_inside_quoted_explanation():
    detail = trusted.format_detail("runner", "boundary", "'only def/theorem from /probe/source.lean then a/b'")
    # LEAD NOTE 12-11 certk mask pins: only the opening quote's mate ends the path field.
    assert detail == "runner: `boundary`: 'only def/theorem from <path>'"
    assert "probe" not in detail and "source.lean" not in detail


def test_formatter_masks_identifier_before_shortening():
    detail = trusted.format_detail("runner", r"C:\probe\source.lean", "stopped")
    assert detail == "runner: `<path>`: stopped"


def test_formatter_caps_escaped_whole_detail_without_partial_units():
    detail = trusted.format_detail("compiler", "broken", ('é\n\t"' * CAP) + " /probe/source.lean")
    assert detail.startswith("compiler: `broken`: ")
    assert len(detail) <= CAP
    decoded = json.loads('"' + detail + '"')
    assert decoded.startswith('compiler: `broken`: é\n\t"')
    assert "\n" not in detail and "\t" not in detail
