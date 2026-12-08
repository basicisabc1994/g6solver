"""Phase 1: the certificate checker reaches each golden's verdict and reason code."""
from __future__ import annotations

import copy
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from g6.completion_certificate import checker
from g6.lean.lean_output import FILE_NAME, parse_messages
from g6.lean.runner import find_lean

GOLDEN = Path(__file__).parent / "golden"
FIELDS = ("known_discharged", "known_unknowns", "unknown_unknowns", "tier", "completion_state")
NATIVE = "Change.native_zero._native.native_decide.ax_1_1"
BYTE_CASES = {"non_canonical_bytes", "non_canonical_bytes_bom"}


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")


def direct(tmp: Path):
    """Run trusted golden input with Lean directly; the confined runner needs an isolation backend."""
    def execute(lean: str, arguments: list[str], file_text: str | None) -> tuple[int, str]:
        if file_text is not None:
            (tmp / FILE_NAME).write_bytes(file_text.encode("utf-8"))
        run = subprocess.run([lean, *arguments], cwd=tmp, capture_output=True, encoding="utf-8", timeout=120)
        return run.returncode, run.stdout + run.stderr
    return execute


@pytest.fixture(scope="module")
def lean():
    try:
        return find_lean()
    except Exception:
        pytest.skip("Lean 4.32.0 is absent; G6 never installs Lean")


def pair(case: str) -> tuple[bytes, bytes]:
    return (GOLDEN / case / "Certificate.lean").read_bytes(), (GOLDEN / case / "certificate.json").read_bytes()


def check(text: str | bytes, doc: dict | bytes, tmp_path, lean=None) -> dict:
    raw = text if isinstance(text, bytes) else text.encode("utf-8")
    if isinstance(doc, dict):
        doc = copy.deepcopy(doc)
        doc["checker"]["certificate_sha256"] = sha(raw)
        doc["second_checker"]["replay_result_digest"] = sha(canonical({k: doc[k] for k in FIELDS}))
        doc = canonical(doc)
    return checker.check_certificate(raw, doc, lean=lean, execute=direct(tmp_path))


@pytest.mark.parametrize("case", sorted(folder.name for folder in GOLDEN.iterdir() if folder.is_dir()))
def test_golden_verdicts(case, tmp_path, request):
    lean = None if case in BYTE_CASES else request.getfixturevalue("lean")
    expected = json.loads((GOLDEN / case / "expected.json").read_bytes())
    result = checker.check_certificate(*pair(case), lean=lean, execute=direct(tmp_path))
    assert (result["verdict"], result["reason_code"]) == (expected["verdict"], expected["reason_code"]), result
    if case == "valid":
        assert result["axioms"] == expected["axioms"]
        assert result["issued"] is False and result["lean_version"] == "4.32.0"


def test_no_lean_is_not_issued(monkeypatch, tmp_path):
    monkeypatch.setenv("G6_LEAN", str(tmp_path / "no-lean-here.exe"))
    result = checker.check_certificate(*pair("valid"))
    assert (result["verdict"], result["reason_code"]) == ("refused", "G6_E_LEAN_LEAN_MISSING")


def test_nonstandard_lean_version_is_refused():
    def execute(lean, arguments, file_text):
        assert arguments == ["--version"]
        return 0, "Lean (version 4.31.0, x86_64-w64-windows-gnu, commit 0123abcd, Release)"
    result = checker.check_certificate(*pair("valid"), lean="lean", execute=execute)
    assert (result["verdict"], result["reason_code"]) == ("refused", "G6_E_LEAN_VERSION_MISMATCH")


@pytest.mark.parametrize("variant", ["row_missing", "row_null", "receipt_null", "native_null", "replay_null"])
def test_every_required_digest_is_mandatory(variant, tmp_path):
    """Limit (b): a missing or null derivable digest is malformed, never skipped."""
    text, raw = pair("native_decide" if variant == "native_null" else "valid")
    doc = json.loads(raw)
    if variant == "row_missing":
        del doc["known_discharged"][0]["claim_sha256"]
    elif variant == "row_null":
        doc["known_discharged"][0]["claim_sha256"] = None
    elif variant == "receipt_null":
        next(a for a in doc["known_unknowns"]["assumptions"] if a["receipt_id"])["claim_sha256"] = None
    elif variant == "native_null":
        next(a for a in doc["known_unknowns"]["assumptions"] if a["axiom"] == NATIVE)["claim_sha256"] = None
    if variant == "replay_null":
        result = checker.check_certificate(text, canonical(doc | {"second_checker": {"equal": True,
                                                                                      "replay_result_digest": None}}))
    else:
        result = check(text, doc, tmp_path, lean="lean")
    assert (result["verdict"], result["reason_code"]) == ("refused", "G6_E_CERTIFICATE_MALFORMED"), result


@pytest.mark.parametrize("field", ["claim", "receipt", "replay"])
def test_stale_derived_digest_is_refused(field, tmp_path):
    text, raw = pair("valid")
    doc = json.loads(raw)
    if field == "claim":
        doc["known_discharged"][1]["claim_sha256"] = "0" * 64
    elif field == "receipt":
        doc["known_unknowns"]["assumptions"][0]["claim_sha256"] = "0" * 64
    if field == "replay":
        doc["second_checker"]["replay_result_digest"] = "0" * 64
        result = checker.check_certificate(text, canonical(doc), lean="lean")
    else:
        result = check(text, doc, tmp_path, lean="lean")
    assert (result["verdict"], result["reason_code"]) == ("refused", "G6_E_CERTIFICATE_DIGEST"), result


def test_type_text_collapses_whitespace_outside_strings_only():
    """Limit (d): whitespace inside a string literal is part of the proposition."""
    printed = '  ("alpha  β" = "a\\"  b")  ∧\n    discount 0 0 = 0 '
    assert checker.type_text(printed) == '("alpha  β" = "a\\"  b") ∧ discount 0 0 = 0'
    assert checker.type_text('"x y"') != checker.type_text('"x  y"')


@pytest.mark.parametrize("answer, name, typ", [
    ("axiom A.b : P", "A.b", "P"),
    ("axiom A.b.{u} : ULift.{u, 0} Nat", "A.b", "ULift.{u, 0} Nat"),
    ("private axiom A.b : x = y", "A.b", "x = y"),
    ("private axiom A.b.{u, v} :\n  T", "A.b", "T"),
])
def test_one_header_parser(answer, name, typ):
    """Limit (a): one parser reads the header, whatever modifiers and universes it carries."""
    assert checker.axiom_type(answer, name) == typ
    assert checker.axiom_type(answer, "A.c") is None


def bounded_pair(helper: str = "theorem native_zero : discount 0 0 = 0",
                 use: str = "exact Nat.le_of_eq native_zero\n") -> tuple[str, dict]:
    text = (GOLDEN / "native_decide/Certificate.lean").read_text(encoding="utf-8")
    text = text.replace("theorem ev_n1_model : Ev .proved (Obl.claim .n1_model) := .proof n1_model_proof",
                        "theorem ev_n1_model : Ev .bounded (Obl.claim .n1_model) := "
                        ".weaken (by decide) (.proof n1_model_proof)")
    text = text.replace("=> .discharged .proved ev_n1_model", "=> .discharged .bounded ev_n1_model")
    text = text.replace("theorem native_zero : discount 0 0 = 0", helper)
    text = text.replace("exact Nat.le_of_eq native_zero\n", use)
    doc = json.loads((GOLDEN / "native_decide/certificate.json").read_bytes())
    doc["known_discharged"][0]["strength"] = "bounded-checked"
    return text, doc


def with_native_digest(doc: dict, typ: str) -> dict:
    next(a for a in doc["known_unknowns"]["assumptions"] if a["axiom"] == NATIVE)["claim_sha256"] = sha(
        typ.encode("utf-8"))
    return doc


def printed_type(lean, text: str, tmp_path) -> str:
    """Independent of the checker: ask Lean, cut at the header's ' : ' and collapse (no strings here)."""
    probe = text + f"set_option pp.fullNames true in\n#print _root_.{NATIVE}\n"
    (tmp_path / "Probe.lean").write_bytes(probe.encode("utf-8"))
    run = subprocess.run([lean, "--json", "Probe.lean"], cwd=tmp_path, capture_output=True, encoding="utf-8",
                         timeout=120)
    messages, _ = parse_messages(run.stdout)
    answer, = [m["text"] for m in messages if m["line"] == len(text.splitlines()) + 2]
    return " ".join(answer.split(" : ", 1)[1].split())


def test_bounded_native_with_derived_digest_is_accepted(lean, tmp_path):
    """Limit (c): the checker derives the native digest; the golden digest is that derivation."""
    text, doc = bounded_pair()
    assert check(text, doc, tmp_path, lean)["verdict"] == "accepted"
    changed, doc = bounded_pair("theorem native_zero : True ∧ discount 0 0 = 0", "exact Nat.le_of_eq native_zero.2\n")
    stale = check(changed, doc, tmp_path, lean)
    assert (stale["verdict"], stale["reason_code"]) == ("refused", "G6_E_CERTIFICATE_DIGEST")
    fresh = check(changed, with_native_digest(doc, printed_type(lean, changed, tmp_path)), tmp_path, lean)
    assert fresh["verdict"] == "accepted", fresh


@pytest.mark.parametrize("helper, use", [
    ("theorem native_zero.{u} : ULift.up.{u} (0 : Nat) = ULift.up.{u} (0 : Nat)",
     "exact Nat.le_of_eq (congrArg ULift.down native_zero.{0})\n"),
    ("private theorem native_zero : discount 0 0 = 0", "exact Nat.le_of_eq native_zero\n"),
])
def test_universe_and_private_native_headers(helper, use, lean, tmp_path):
    text, doc = bounded_pair(helper, use)
    doc = with_native_digest(doc, printed_type(lean, text, tmp_path))
    result = check(text, doc, tmp_path, lean)
    assert result["verdict"] == "accepted", result


def test_native_string_whitespace_is_kept(lean, tmp_path):
    literal = "alpha  β"
    text, doc = bounded_pair(f'theorem native_zero : ("{literal}" = "{literal}") ∧ discount 0 0 = 0',
                             "exact Nat.le_of_eq native_zero.2\n")
    collapsed = printed_type(lean, text, tmp_path)
    assert literal not in collapsed
    refused = check(text, with_native_digest(copy.deepcopy(doc), collapsed), tmp_path, lean)
    assert refused["reason_code"] == "G6_E_CERTIFICATE_DIGEST"
    kept = collapsed.replace("alpha β", literal)
    assert check(text, with_native_digest(doc, kept), tmp_path, lean)["verdict"] == "accepted"


@pytest.mark.parametrize("mutation, code", [
    (("#print axioms _root_.Change.tier1_ok\n", "#print axioms _root_.Change.ok\n"), "G6_E_CERTIFICATE_LAYOUT"),
    (("-- G6_CERT_MODEL_END Change.n1_value\n", "-- G6_CERT_MODEL_END Change.n1_other\n"), "G6_E_CERTIFICATE_LAYOUT"),
    (("by decide\n-- G6_CERT_MODEL_END", "by sorry\n-- G6_CERT_MODEL_END"), "G6_E_LEAN_SORRY"),
    (("def discount", "import Lean\ndef discount"), "G6_E_LEAN_IMPORT_REFUSED"),
])
def test_layout_and_screen_refusals_before_lean(mutation, code, tmp_path):
    text = (GOLDEN / "valid/Certificate.lean").read_text(encoding="utf-8").replace(*mutation)
    result = check(text, json.loads(pair("valid")[1]), tmp_path, lean="lean")
    assert (result["verdict"], result["reason_code"]) == ("refused", code), result


def test_open_row_must_match_the_checked_branch(lean, tmp_path):
    doc = json.loads(pair("valid")[1])
    doc["known_unknowns"]["not_established"][0]["reason"] = "checkNotRun"
    result = check(pair("valid")[0], doc, tmp_path, lean)
    assert (result["verdict"], result["reason_code"]) == ("refused", "G6_E_CERTIFICATE_DISAGREEMENT"), result
