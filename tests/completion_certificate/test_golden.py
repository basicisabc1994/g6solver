"""Phase 0 oracles: bytes and Lean's own diagnostics, not a certificate checker."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import pytest

from g6.completion_certificate import checker, generator  # LEAD NOTE 2026-12-09 (certificate phase 1, limits a, b, d)
from g6.lean.envelope import STANDARD_AXIOMS, Refusal
from g6.lean.lean_output import parse_axioms, parse_messages, parse_version_flag
from g6.lean.runner import find_lean
from tests.completion_certificate.test_checker import spec_for  # LEAD NOTE 4: each golden's spec

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "src/g6/completion_certificate"
PRELUDE = PACKAGE / "lean/Prelude.lean"
GOLDEN = Path(__file__).parent / "golden"
CASES = {
    "valid": ("accepted", ""),
    # LEAD NOTE 2026-12-09 (certk r3, ruling 2): no generation spec regenerates it; refused before Lean starts.
    "forged_strength": ("refused", "G6_E_CERTIFICATE_LAYOUT"),
    # LEAD NOTE 2026-12-09 (certk-p1 r1, ruling F6): the missing explicit branch is refused before Lean starts.
    "gap": ("refused", "G6_E_CERTIFICATE_LAYOUT"),
    "gap_wildcard": ("refused", "G6_E_CERTIFICATE_LAYOUT"),
    "gap_default": ("refused", "G6_E_CERTIFICATE_LAYOUT"),
    "native_decide": ("refused", "G6_E_LEAN_NONSTANDARD_AXIOM"),
    # LEAD NOTE 2026-12-09 (certk-p1-fu lead note 4): the axiom fragment is outside the closed grammar;
    # refused before Lean starts.
    "extra_axiom": ("refused", "G6_E_CERTIFICATE_LAYOUT"),
    "sorry": ("refused", "G6_E_LEAN_SORRY"),
    "non_canonical_bytes": ("refused", "G6_E_CERTIFICATE_CRLF"),
    "non_canonical_bytes_bom": ("refused", "G6_E_CERTIFICATE_BOM"),
}
def declarations(ns: str) -> dict[str, set[str]]:
    """LEAD NOTE 4: the trailer declarations in the golden's private namespace ``ns``."""
    return {
    f"{ns}.ev_n1_model": {"propext", "Quot.sound"},
    f"{ns}.ev_n1_conforms": {f"{ns}.r_obs1"},
    f"{ns}.ev_n2_refuses": {f"{ns}.r_5c1e"},
    f"{ns}.ev_caller_render": {f"{ns}.r_77aa"},
    f"{ns}.ev_calibration": {f"{ns}.r_cal1"},
    f"{ns}.certificate": {
        "propext", "Quot.sound", f"{ns}.r_obs1", f"{ns}.r_5c1e", f"{ns}.r_77aa", f"{ns}.r_cal1",
    },
    f"{ns}.tier1_ok": {
        "propext", "Quot.sound", f"{ns}.r_obs1", f"{ns}.r_5c1e", f"{ns}.r_77aa", f"{ns}.r_cal1",
    },
}
NATIVE_AXIOM = "G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero._native.native_decide.ax_1_1"
DEFAULT_ARM = "  | _ => @default _ ⟨.notEstablished .noCheck⟩\n"


def load(case: str, name: str) -> dict:
    return json.loads((GOLDEN / case / name).read_bytes())


def native_proposition(source: str, axiom: str) -> str:
    """Probe the checked source at root, using the format's pinned printer."""
    program = lean432_program()
    # The generated source closes its namespaces and scoped opens before the
    # trailer. Append a scoped option so every other printer option is default.
    probe = source + f"set_option pp.fullNames true in\n#print _root_.{axiom}\n"
    line = len(source.splitlines()) + 2
    with tempfile.TemporaryDirectory(prefix="certificate-proposition-") as scratch:
        path = Path(scratch) / "Probe.lean"
        path.write_bytes(probe.encode("utf-8"))
        run = subprocess.run([program, "--json", path.name], cwd=scratch,
                             capture_output=True, encoding="utf-8", timeout=60)
    messages, other = parse_messages(run.stdout)
    assert run.returncode == 0 and not other, run.stdout
    assert not any(m["severity"] == "error" for m in messages), run.stdout
    answers = [m["text"] for m in messages if m["line"] == line and m["severity"] == "information"]
    assert len(answers) == 1, answers
    # LEAD NOTE 2026-12-09 (certificate phase 1, limits a and d): the checker's one header parser replaces the fixed
    # prefix, and whitespace collapses outside string literals only.
    proposition = checker.axiom_type(answers[0], axiom)
    assert proposition, answers
    return proposition


def native_claim(source: str, axiom: str) -> str:
    """LEAD NOTE 5 (certk-p1-fu): the native claim the format now pins, as canonical JSON text of
    {full_name, type_expr_sha256, axioms}. The fixed inspector's own evidence function runs on the compiled source
    (no spec, no printer); its SHA-256 is the claim digest."""
    program = lean432_program()
    with tempfile.TemporaryDirectory(prefix="certificate-native-claim-") as scratch:
        (Path(scratch) / "Inspect.lean").write_bytes((PACKAGE / "lean/Inspect.lean").read_bytes())
        (Path(scratch) / "Proof.lean").write_bytes(source.encode("utf-8"))
        for module in ("Inspect", "Proof"):
            subprocess.run([program, "-o", f"{module}.olean", f"{module}.lean"], cwd=scratch, capture_output=True,
                           encoding="utf-8", timeout=120, check=True)
        probe = ("import Proof\nimport Inspect\nopen Lean Meta in\nrun_meta do\n"
                 f"  logInfo (← G6Inspect.nativeEvidence `{axiom}).compress\n")
        (Path(scratch) / "Probe.lean").write_bytes(probe.encode("utf-8"))
        run = subprocess.run([program, "--json", "Probe.lean"], cwd=scratch, capture_output=True, encoding="utf-8",
                             timeout=120, check=True, env=dict(os.environ, LEAN_PATH=scratch))
    messages, _ = parse_messages(run.stdout)
    answer, = [m["text"] for m in messages if m["severity"] == "information"]
    evidence = json.loads(answer)
    return json.dumps({"full_name": evidence["full_name"], "axioms": evidence["axioms"],
                       "type_expr_sha256": hashlib.sha256(evidence["type_expr"].encode("utf-8")).hexdigest()},
                      sort_keys=True, separators=(",", ":"), ensure_ascii=True)


@pytest.mark.parametrize("case", sorted(folder.name for folder in GOLDEN.iterdir() if folder.is_dir()))
def test_golden_derived_digests(case):
    """Catch stale internal hashes even in a fixture refused for another reason."""
    raw = (GOLDEN / case / "Certificate.lean").read_bytes()
    document = load(case, "certificate.json")
    assert document["checker"]["certificate_sha256"] == hashlib.sha256(raw).hexdigest()
    assert document["checker"]["prelude_sha256"] == hashlib.sha256(PRELUDE.read_bytes()).hexdigest()

    # Byte-fault fixtures still declare claim hashes. Decode only to locate the
    # expressions; the source digest above always covers the unmodified bytes.
    source = raw.decode("utf-8-sig").replace("\r\n", "\n")
    ns = generator.private_namespace(spec_for(case))  # LEAD NOTE 4: the golden's private namespace
    # LEAD NOTE 4: claim and receipt digests stay SHA256 of the structured spec strings; read them from the
    # source with the generator's root qualification taken off (private namespace, prelude, builtins).
    spelled = source.replace(f"_root_.{ns}.", "").replace("_root_.G6.Cert.", "").replace("_root_.", "")
    claim_block = spelled.split("def Obl.claim :", 1)[1].split("axiom r_", 1)[0]
    claims = dict(re.findall(r"^  \| Obl\.(\w+)\s+=> (.*)$", claim_block, re.M))
    # LEAD NOTE 2026-12-09 (certificate phase 1, limit b): every required digest is mandatory; only open rows have
    # none, and only standard axioms have a null one.
    for row in document["known_discharged"]:
        assert row["claim_sha256"] == hashlib.sha256(
            claims[row["obligation"]].encode("utf-8")).hexdigest(), row["obligation"]
    receipt_claims = dict(re.findall(r"^axiom (r_\w+) : Receipt Leaf\.\w+ \((.*)\)$", spelled, re.M))
    for assumption in document["known_unknowns"]["assumptions"]:
        if assumption["axiom"] in STANDARD_AXIOMS:
            assert assumption["claim_sha256"] is None, assumption["axiom"]
        else:
            if assumption["receipt_id"] is None:
                expression = native_claim(source, assumption["axiom"])  # LEAD NOTE 5: the inspector triple
            else:
                expression = receipt_claims[assumption["axiom"].removeprefix(f"{ns}.")]
            assert assumption["claim_sha256"] == hashlib.sha256(expression.encode("utf-8")).hexdigest(), assumption["axiom"]

    table = {key: document[key] for key in (
        "known_discharged", "known_unknowns", "unknown_unknowns", "tier", "completion_state")}
    canonical = json.dumps(table, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True, allow_nan=False).encode("utf-8")
    assert document["second_checker"]["replay_result_digest"] == hashlib.sha256(canonical).hexdigest()


def lean432_program() -> str:
    try:
        lean = find_lean()
    except Refusal:
        pytest.skip("Lean is absent; certificate tests require Lean 4.32.0; G6 never installs Lean")
    run = subprocess.run([lean, "--version"], capture_output=True, text=True, timeout=15, check=True)
    version = parse_version_flag(run.stdout)
    if not version or version["version"] != "4.32.0":
        pytest.skip("Found Lean is not 4.32.0; no completion certificate can be issued with it")
    return lean


@pytest.fixture(scope="module")
def lean432() -> str:
    return lean432_program()


@pytest.mark.parametrize("case", CASES)
def test_golden_files_and_expected_verdict(case):
    assert set(CASES) == {folder.name for folder in GOLDEN.iterdir() if folder.is_dir()}
    folder = GOLDEN / case
    assert (folder / "Certificate.lean").is_file(), f"missing golden: {case}/Certificate.lean"
    expected = load(case, "expected.json")
    assert (expected["verdict"], expected["reason_code"]) == CASES[case]
    document = load(case, "certificate.json")
    assert document["schema"] == "g6.completion_certificate/1"
    assert {"known_discharged", "known_unknowns", "unknown_unknowns"} <= document.keys()
    assert set(document["known_unknowns"]) == {"not_established", "assumptions", "standing"}
    assert document["checker"]["certificate_sha256"] == hashlib.sha256(
        (folder / "Certificate.lean").read_bytes()).hexdigest()


def test_prelude_and_pin():
    raw = PRELUDE.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    text = raw.decode("utf-8")
    # Remove nested block comments, then line comments, before counting code.
    depth = 0
    code = []
    for token in re.split(r"(/-|-/)", text):
        if token == "/-":
            depth += 1
        elif token == "-/" and depth:
            depth -= 1
        elif not depth:
            code.append(token)
    assert sum(bool(line.split("--", 1)[0].strip()) for line in "".join(code).splitlines()) <= 150
    assert "opaque Receipt" in text
    assert (PACKAGE / "lean/lean-toolchain").read_bytes() == b"leanprover/lean4:v4.32.0\n"
    from g6.completion_certificate import LEAN_VERSION, SCHEMA, VERSION
    assert (SCHEMA, VERSION, LEAN_VERSION) == ("g6.completion_certificate/1", 1, "4.32.0")


@pytest.mark.parametrize("case", CASES)
def test_canonical_bytes(case):
    for name in ("Certificate.lean", "certificate.json", "expected.json"):
        raw = (GOLDEN / case / name).read_bytes()
        raw.decode("utf-8")
        if case == "non_canonical_bytes" and name == "Certificate.lean":
            assert b"\r\n" in raw and raw.replace(b"\r\n", b"\n").count(b"\r") == 0
        elif case == "non_canonical_bytes_bom" and name == "Certificate.lean":
            assert raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
        else:
            assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
            if name.endswith(".json"):
                assert raw == json.dumps(json.loads(raw), sort_keys=True, separators=(",", ":"),
                                         allow_nan=False, ensure_ascii=True).encode("utf-8")


def test_valid_layout_and_table():
    source = (GOLDEN / "valid/Certificate.lean").read_text(encoding="utf-8")
    assert source.startswith(PRELUDE.read_text(encoding="utf-8"))
    ns = generator.private_namespace(spec_for())  # LEAD NOTE 4
    for name in ("n1_model_proof", "n1_value"):
        assert f"-- G6_CERT_MODEL_BEGIN {ns}.{name}\n" in source
        assert f"-- G6_CERT_MODEL_END {ns}.{name}\n" in source
    assert '-- G6_CERT_AXIOMS_BEGIN 0123456789abcdef0123456789abcdef\n' in source
    assert '#print "G6_CERT_CHECK_0123456789abcdef0123456789abcdef_BEGIN"\n' in source
    assert '#print "G6_CERT_CHECK_0123456789abcdef0123456789abcdef_END"\n' in source
    document = load("valid", "certificate.json")
    assert document["completion_state"] == "qualified-draft"
    assert document["tier"]["reached"] == 1
    assert [r["obligation"] for r in document["known_unknowns"]["not_established"]] == ["caller_export"]
    assert {r["obligation"] for r in document["known_discharged"]} == {
        "n1_model", "n1_conforms", "n2_refuses", "caller_render", "calibration"}


def test_gap_default_only_omits_explicit_branch():
    """Restoring the named branch leaves exactly the accepted source."""
    source = (GOLDEN / "gap_default/Certificate.lean").read_text(encoding="utf-8")
    assert source.count(DEFAULT_ARM) == 1
    ns = generator.private_namespace(spec_for("gap_default"))  # LEAD NOTE 4
    repaired = source.replace(DEFAULT_ARM, "").replace(
        f"  | _root_.{ns}.Obl.calibration   => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.{ns}.ev_calibration\n",
        f"  | _root_.{ns}.Obl.caller_export => _root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.noCheck\n"
        f"  | _root_.{ns}.Obl.calibration   => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.{ns}.ev_calibration\n")
    assert repaired == (GOLDEN / "valid/Certificate.lean").read_text(encoding="utf-8")


def test_native_assumption_has_bounded_ceiling():
    """Declaring compiled evaluation cannot justify the row's proved claim."""
    document = load("native_decide", "certificate.json")
    assumptions = {a["axiom"]: a for a in document["known_unknowns"]["assumptions"]}
    native = assumptions[NATIVE_AXIOM]
    assert native["strength"] == "bounded-checked"
    assert native["receipt_id"] is None and native["minter_version"] is None
    source = (GOLDEN / "native_decide/Certificate.lean").read_text(encoding="utf-8")
    proposition = native_claim(source, native["axiom"])  # LEAD NOTE 5: the inspector triple
    assert native["claim_sha256"] == hashlib.sha256(proposition.encode("utf-8")).hexdigest()
    # LEAD NOTE 5 (ruled in): the generated sidecar records the same three digest components.
    assert json.loads(proposition) == load("native_decide", "native_propositions.json")[native["axiom"]]
    assert "compiled evaluation" in native["basis"]
    row = next(r for r in document["known_discharged"] if r["obligation"] == "n1_model")
    assert row["strength"] == "proved" and row["evidence"]["receipt_ids"] == []
    assert load("native_decide", "expected.json")["reason_code"] == "G6_E_LEAN_NONSTANDARD_AXIOM"


@pytest.mark.parametrize("case", ["valid", "forged_strength", "gap", "extra_axiom", "sorry",
                                 "gap_wildcard", "gap_default", "native_decide"])
def test_lean_golden(case, lean432):
    ns = generator.private_namespace(spec_for(case))  # LEAD NOTE 4: trailer names live in the golden's namespace
    DECLARATIONS = declarations(ns)
    source = GOLDEN / case / "Certificate.lean"
    run = subprocess.run([lean432, "--json", str(source)], cwd=source.parent,
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    messages, other = parse_messages(run.stdout)
    assert not other, run.stdout
    errors = [m["text"] for m in messages if m["severity"] == "error"]
    if case in {"forged_strength", "gap"}:
        assert run.returncode != 0 and errors, run.stdout
        diagnostic = " ".join(errors).lower()
        assert ("type mismatch" if case == "forged_strength" else "missing cases") in diagnostic
        if case == "gap":
            assert "caller_export" in diagnostic
        return
    assert run.returncode == 0 and not errors, run.stdout
    source_lines = source.read_text(encoding="utf-8").splitlines()
    found = {}
    for line, command in enumerate(source_lines, 1):
        if command.startswith("#print axioms "):
            answers = [m for m in messages if m["line"] == line and m["severity"] == "information"]
            assert len(answers) == 1, (command, messages)
            axioms = parse_axioms(answers[0]["text"])
            assert axioms is not None
            found[command.removeprefix("#print axioms ").removeprefix("_root_.")] = set(axioms)
    assert found.keys() == DECLARATIONS.keys()
    if case in {"gap_wildcard", "gap_default"}:
        text = source.read_text(encoding="utf-8")
        # LEAD NOTE 2026-12-09 (certk-p1-fu ruling, part 2): the migrated goldens define `floor` (was `Obl.floor`);
        # the branch block still ends at that definition.
        branches = text.split("def certificate :", 1)[1].split("def floor :", 1)[0]
        assert f"| _root_.{ns}.Obl.caller_export =>" not in branches
        arm = DEFAULT_ARM if case == "gap_default" else "  | _ => .notEstablished .noCheck\n"
        assert branches.endswith(arm)
    if case == "extra_axiom":
        assert f"{ns}.unbacked" in found[f"{ns}.ev_n1_model"]
        assert f"{ns}.unbacked" not in {a["axiom"] for a in load(case, "certificate.json")
                                        ["known_unknowns"]["assumptions"]}
    elif case == "sorry":
        assert "sorryAx" in found[f"{ns}.ev_n1_model"]
        assert any("sorry" in m["text"] for m in messages if m["severity"] == "warning")
    elif case == "native_decide":
        native_axioms = found[f"{ns}.ev_n1_model"] - DECLARATIONS[f"{ns}.ev_n1_model"]
        assert native_axioms == {NATIVE_AXIOM}, found
        assert native_axioms <= found[f"{ns}.certificate"]
        assert native_axioms <= found[f"{ns}.tier1_ok"]
        allowed = {a["axiom"] for a in load(case, "certificate.json")["known_unknowns"]["assumptions"]}
        assert allowed == set.union(*found.values())
        assert f"theorem ev_n1_model : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.proved (_root_.{ns}.Obl.claim _root_.{ns}.Obl.n1_model)" in source.read_text(encoding="utf-8")
    else:
        assert found == DECLARATIONS
        if case == "valid":
            assert load(case, "expected.json")["axioms"] == {k: sorted(v) for k, v in DECLARATIONS.items()}
        assert {a["axiom"] for a in load(case, "certificate.json")["known_unknowns"]["assumptions"]} == set.union(
            *found.values())


@pytest.mark.parametrize("arm", ["_", "o"])
def test_gap_wildcard_and_variable_are_lean_total(arm, lean432, tmp_path):
    """Both catch-all spellings conceal the same missing inventory branch."""
    source = (GOLDEN / "gap_wildcard/Certificate.lean").read_text(encoding="utf-8")
    source = source.replace("  | _ => .notEstablished .noCheck\n", f"  | {arm} => .notEstablished .noCheck\n")
    ns = generator.private_namespace(spec_for("gap_wildcard"))  # LEAD NOTE 4
    path = tmp_path / "Certificate.lean"
    path.write_bytes(source.encode("utf-8"))
    run = subprocess.run([lean432, "--json", str(path)], cwd=tmp_path,
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    messages, other = parse_messages(run.stdout)
    assert not other and run.returncode == 0, run.stdout
    assert not any(m["severity"] == "error" for m in messages), run.stdout
    assert f"  | _root_.{ns}.Obl.caller_export => _root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.noCheck\n" not in source


def test_prelude_checks(lean432):
    run = subprocess.run([lean432, "--json", str(PRELUDE)], capture_output=True, text=True,
                         encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr


def test_format_and_timing_contract():
    text = (ROOT / "docs/design/completion_certificate_format.md").read_text(encoding="utf-8")
    for required in ("g6.completion_certificate/1", "G6_E_CERTIFICATE_DISAGREEMENT", "blocked-escalated",
                     "G6_CERT_MODEL_BEGIN", "G6_CERT_MODEL_END", "G6_CERT_AXIOMS_BEGIN", "G6_CERT_AXIOMS_END",
                     '"unmeasured"', '"not run"', "Lean 4.32.0", "not issued"):
        assert required in text
    assert (ROOT / "tools/certificate_timing.py").is_file()
    timing = (ROOT / "docs/design/completion_certificate_timing.md").read_text(encoding="utf-8")
    assert "not run in phase 0" in timing
