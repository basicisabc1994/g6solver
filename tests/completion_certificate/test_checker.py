"""Phase 1: the certificate checker reaches each golden's verdict and reason code."""
from __future__ import annotations

import copy
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from g6.completion_certificate import checker, generator, trusted  # LEAD NOTE 5 (certk-p1-fu)
from g6.lean.lean_output import FILE_NAME, parse_messages
from g6.lean.runner import find_lean

GOLDEN = Path(__file__).parent / "golden"
FIELDS = ("known_discharged", "known_unknowns", "unknown_unknowns", "tier", "completion_state")
NATIVE = "G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero._native.native_decide.ax_1_1"
BYTE_CASES = {"non_canonical_bytes", "non_canonical_bytes_bom"}
NONCE = "0123456789abcdef0123456789abcdef"  # LEAD NOTE 5: the goldens' generation nonce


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


# LEAD NOTE 2026-12-09 (certk r3, ruling 1: the generation spec is mandatory): every call that should reach its own
# check passes the spec its source was generated from; a call without a spec is refused (see test_no_spec_is_refused).
def spec_for(case: str = "valid", helper: str | None = None, use: str | None = None) -> dict:
    """The generation spec of a golden (native helper variants: ``bounded_pair``'s helper and use)."""
    from tests.completion_certificate import test_generator as gen   # lazy: test_generator imports this module

    spec = copy.deepcopy(gen.SPEC)
    if case == "native_decide":
        spec["native_decide"] = True   # LEAD NOTE 2026-12-09 (certk-p1-fu ruling, part 1)
        spec["helpers"] = [(helper or "theorem native_zero : discount 0 0 = 0") + " := by native_decide"]
        spec["models"][0]["proof"] = gen.NATIVE_PROOF.replace("exact Nat.le_of_eq native_zero\n",
                                                              use or "exact Nat.le_of_eq native_zero\n")
    elif case == "extra_axiom":
        spec["helpers"] = ["axiom unbacked : " + spec["models"][0]["type"]]
        spec["models"][0]["proof"] = "unbacked\n"
    if helper is not None:   # bounded_pair weakens n1_model to bounded
        spec["evidence"][0].update(strength="bounded", term=".weaken (by decide) (.proof n1_model_proof)")
    return spec


def check(text: str | bytes, doc: dict | bytes, tmp_path, lean=None, spec: dict | None = None) -> dict:
    raw = text if isinstance(text, bytes) else text.encode("utf-8")
    if isinstance(doc, dict):
        doc = copy.deepcopy(doc)
        doc["checker"]["certificate_sha256"] = sha(raw)
        doc["second_checker"]["replay_result_digest"] = sha(canonical({k: doc[k] for k in FIELDS}))
        doc = canonical(doc)
    return checker.check_certificate(raw, doc, lean=lean, execute=direct(tmp_path),
                                     spec=spec_for() if spec is None else spec)


def test_no_spec_is_refused_before_lean_starts():
    """LEAD NOTE 2026-12-09 (certk r3): the spec-less success this module once relied on is now a refusal."""
    def execute(lean, arguments, file_text):
        pytest.fail("Lean started without a generation spec")
    for case in ("valid", "native_decide"):
        result = checker.check_certificate(*pair(case), lean="lean", execute=execute)
        assert (result["verdict"], result["reason_code"]) == ("refused", "G6_E_CERTIFICATE_LAYOUT"), result


@pytest.mark.parametrize("case", sorted(folder.name for folder in GOLDEN.iterdir() if folder.is_dir()))
def test_golden_verdicts(case, tmp_path, request):
    lean = None if case in BYTE_CASES else request.getfixturevalue("lean")
    expected = json.loads((GOLDEN / case / "expected.json").read_bytes())
    execute = direct(tmp_path)
    if case == "forged_strength":   # LEAD NOTE 2026-12-09 (certk r3, ruling 2): refused before Lean starts
        def execute(*args):
            pytest.fail("Lean started for a source its spec does not regenerate")
    result = checker.check_certificate(*pair(case), lean=lean, execute=execute, spec=spec_for(case))
    assert (result["verdict"], result["reason_code"]) == (expected["verdict"], expected["reason_code"]), result
    if case == "valid":
        assert result["axioms"] == expected["axioms"]
        assert result["issued"] is False and result["lean_version"] == "4.32.0"


def test_no_lean_is_not_issued(monkeypatch, tmp_path):
    monkeypatch.setenv("G6_LEAN", str(tmp_path / "no-lean-here.exe"))
    result = checker.check_certificate(*pair("valid"), spec=spec_for())
    assert (result["verdict"], result["reason_code"]) == ("refused", "G6_E_LEAN_LEAN_MISSING")


def test_nonstandard_lean_version_is_refused():
    def execute(lean, arguments, file_text):
        assert arguments == ["--version"]
        return 0, "Lean (version 4.31.0, x86_64-w64-windows-gnu, commit 0123abcd, Release)"
    result = checker.check_certificate(*pair("valid"), lean="lean", execute=execute, spec=spec_for())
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
    spec = spec_for("native_decide" if variant == "native_null" else "valid")
    if variant == "replay_null":
        result = checker.check_certificate(text, canonical(doc | {"second_checker": {"equal": True,
                                                                                      "replay_result_digest": None}}),
                                           spec=spec)
    else:
        result = check(text, doc, tmp_path, lean="lean", spec=spec)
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
        result = checker.check_certificate(text, canonical(doc), lean="lean", spec=spec_for())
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
    # LEAD NOTE 5 (certk-p1-fu): generated from bounded_pair's own spec, whose private namespace differs from the
    # golden's; the golden metadata is rebased to it. Its native claim digest stays the golden's (stale) until a
    # caller derives the fresh inspector triple with with_native_digest.
    spec = bounded_spec(helper, use)
    text = generator.generate(spec, NONCE).decode("utf-8")
    golden = (GOLDEN / "native_decide/certificate.json").read_text(encoding="utf-8")
    doc = json.loads(golden.replace(generator.private_namespace(spec_for("native_decide")),
                                    generator.private_namespace(spec)))
    doc["known_discharged"][0]["strength"] = "bounded-checked"
    return text, doc


def bounded_spec(helper: str = "theorem native_zero : discount 0 0 = 0",
                 use: str = "exact Nat.le_of_eq native_zero\n") -> dict:
    return spec_for("native_decide", helper, use)   # LEAD NOTE 2026-12-09 (certk r3): bounded_pair's own spec


def with_native_digest(doc: dict, evidence: dict) -> dict:
    """LEAD NOTE 5 (certk-p1-fu): the native claim digest is SHA-256 of canonical JSON of the inspector triple
    {full_name, type_expr_sha256, axioms}, recomputed here from the inspector's evidence."""
    triple = {"full_name": evidence["full_name"], "type_expr_sha256": sha(evidence["type_expr"].encode("utf-8")),
              "axioms": evidence["axioms"]}
    next(a for a in doc["known_unknowns"]["assumptions"] if a["axiom"] == evidence["full_name"])["claim_sha256"] = sha(
        canonical(triple))
    return doc


def printed_type(lean, text: str, tmp_path, spec: dict) -> str:
    """Independent of the checker: ask Lean, cut at the header's ' : ' and collapse (no strings here)."""
    native = f"{generator.private_namespace(spec)}.native_zero._native.native_decide.ax_1_1"  # LEAD NOTE 5
    probe = text + f"set_option pp.fullNames true in\n#print _root_.{native}\n"
    (tmp_path / "Probe.lean").write_bytes(probe.encode("utf-8"))
    run = subprocess.run([lean, "--json", "Probe.lean"], cwd=tmp_path, capture_output=True, encoding="utf-8",
                         timeout=120)
    messages, _ = parse_messages(run.stdout)
    answer, = [m["text"] for m in messages if m["line"] == len(text.splitlines()) + 2]
    return " ".join(answer.split(" : ", 1)[1].split())


def inspected_native(lean, text: str, spec: dict, tmp_path) -> dict:
    """LEAD NOTE 5 (certk-p1-fu): the fixed inspector's structured evidence for the one native auxiliary of
    ``text``, compiled with real Lean under ``spec``."""
    evidence, = trusted.inspect_environment(lean, text, spec, execute=direct(tmp_path))["native_types"].values()
    return evidence


def test_bounded_native_with_derived_digest_is_accepted(lean, tmp_path):
    """Limit (c): the checker derives the native digest; the golden digest is that derivation."""
    text, doc = bounded_pair()
    doc = with_native_digest(doc, inspected_native(lean, text, bounded_spec(), tmp_path))  # LEAD NOTE 5: its triple
    assert check(text, doc, tmp_path, lean, spec=bounded_spec())["verdict"] == "accepted"
    variant = ("theorem native_zero : True ∧ discount 0 0 = 0", "exact Nat.le_of_eq native_zero.2\n")
    changed, doc = bounded_pair(*variant)
    stale = check(changed, doc, tmp_path, lean, spec=bounded_spec(*variant))
    assert (stale["verdict"], stale["reason_code"]) == ("refused", "G6_E_CERTIFICATE_DIGEST")
    fresh = check(changed, with_native_digest(doc, inspected_native(lean, changed, bounded_spec(*variant), tmp_path)), tmp_path, lean,
                  spec=bounded_spec(*variant))
    assert fresh["verdict"] == "accepted", fresh


@pytest.mark.parametrize("helper, use", [
    ("theorem native_zero.{u} : ULift.up.{u} (0 : Nat) = ULift.up.{u} (0 : Nat)",
     "exact Nat.le_of_eq (congrArg ULift.down native_zero.{0})\n"),
    # LEAD NOTE 2026-12-09 (certk-p1-fu, 0.5.0 limit): real Lean names a private helper's native auxiliary
    # with the _private module prefix and the inspector's owner-prefix check refuses it (fails closed).
    pytest.param("private theorem native_zero : discount 0 0 = 0", "exact Nat.le_of_eq native_zero\n",
                 marks=pytest.mark.xfail(strict=True, reason=(
                     "0.5.0 limit (RELEASE_LIMITS_050, certk-p1-fu): a native_decide helper declared private is "
                     "refused (NONSTANDARD_AXIOM); declare it non-private"))),
])
def test_universe_and_private_native_headers(helper, use, lean, tmp_path):
    text, doc = bounded_pair(helper, use)
    doc = with_native_digest(doc, inspected_native(lean, text, bounded_spec(helper, use), tmp_path))  # LEAD NOTE 5
    result = check(text, doc, tmp_path, lean, spec=bounded_spec(helper, use))
    assert result["verdict"] == "accepted", result


def test_native_string_whitespace_is_kept(lean, tmp_path):
    literal = "alpha  β"
    variant = (f'theorem native_zero : ("{literal}" = "{literal}") ∧ discount 0 0 = 0',
               "exact Nat.le_of_eq native_zero.2\n")
    text, doc = bounded_pair(*variant)
    collapsed = printed_type(lean, text, tmp_path, bounded_spec(*variant))  # LEAD NOTE 5: the spec's native
    assert literal not in collapsed
    # LEAD NOTE 5 (certk-p1-fu): the claim is the inspector triple. The stale control collapses whitespace in the
    # inspector's type Expr text as the printer collapsed it; the kept one is the inspector's own evidence.
    kept = inspected_native(lean, text, bounded_spec(*variant), tmp_path)
    collapsed_evidence = {**kept, "type_expr": " ".join(kept["type_expr"].split())}
    refused = check(text, with_native_digest(copy.deepcopy(doc), collapsed_evidence), tmp_path, lean,
                    spec=bounded_spec(*variant))
    assert refused["reason_code"] == "G6_E_CERTIFICATE_DIGEST"
    assert check(text, with_native_digest(doc, kept), tmp_path, lean,
                 spec=bounded_spec(*variant))["verdict"] == "accepted"


@pytest.mark.parametrize("mutation, code", [
    (("#print axioms _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.tier1_ok\n", "#print axioms _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.ok\n"), "G6_E_CERTIFICATE_LAYOUT"),
    (("-- G6_CERT_MODEL_END G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.n1_value\n", "-- G6_CERT_MODEL_END G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.n1_other\n"), "G6_E_CERTIFICATE_LAYOUT"),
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
