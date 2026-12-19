"""Local, offline adversarial review of ec9c4db8; no issuance/model calls."""
from __future__ import annotations

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("G6_LEAN"):
    _review_pytest.skip("review-time test: needs G6_LEAN", allow_module_level=True)


import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

import pytest

from g6.lean.lean_output import parse_axioms, parse_messages, parse_version_flag
from g6.lean.screen import screen

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
GOLDEN = ROOT / "tests/completion_certificate/golden"
PRELUDE = ROOT / "src/g6/completion_certificate/lean/Prelude.lean"
FORMAT = ROOT / "docs/design/completion_certificate_format.md"
CASES = sorted(p.name for p in GOLDEN.iterdir() if p.is_dir())


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("utf-8")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture(scope="module")
def lean():
    program = os.environ["G6_LEAN"]
    result = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
    assert parse_version_flag(result.stdout)["version"] == "4.32.0"
    return program


def run_lean(lean, filename, source):
    path = HERE / filename
    path.write_bytes(source.encode("utf-8"))
    result = subprocess.run([lean, "--json", str(path.resolve())], cwd=HERE,
                            capture_output=True, text=True, encoding="utf-8", timeout=60)
    (HERE / (filename + ".jsonl")).write_bytes(result.stdout.encode("utf-8"))
    messages, other = parse_messages(result.stdout)
    assert not other, result.stdout
    return result, messages


@pytest.mark.parametrize("case", CASES)
def test_golden_claim_hashes(case):
    """The illustrative digest exception must not defeat exact claim identity."""
    source = (GOLDEN / case / "Certificate.lean").read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
    # LEAD NOTE 2026-12-09 (certk-p1-fu lead note 4): claim/receipt digests hash the structured spec strings; the generator
    # now emits them root-qualified, so the qualified spellings are mapped back to the spec spellings.
    source = re.sub(r"_root_\.(?:G6Cert\.s[0-9a-f]{64}\.)?", "", source)
    doc = json.loads((GOLDEN / case / "certificate.json").read_bytes())
    claims = dict(re.findall(r"^  \| Obl\.(\w+)\s+=> (.*)$", source.split("axiom r_", 1)[0], re.M))
    for row in doc["known_discharged"]:
        assert row["claim_sha256"] == digest(claims[row["obligation"]].encode()), row["obligation"]
    axioms = dict(re.findall(r"^axiom (r_\w+) : G6\.Cert\.Receipt G6\.Cert\.Leaf\.\w+ \((.*)\)$", source, re.M))
    for row in doc["known_unknowns"]["assumptions"]:
        if row["receipt_id"] is not None:
            assert row["claim_sha256"] == digest(axioms[row["axiom"].split(".")[-1]].encode()), row["axiom"]


@pytest.mark.parametrize("case", CASES)
def test_golden_prelude_hash(case):
    doc = json.loads((GOLDEN / case / "certificate.json").read_bytes())
    assert doc["checker"]["prelude_sha256"] == digest(PRELUDE.read_bytes())


def test_valid_replay_digest():
    doc = json.loads((GOLDEN / "valid/certificate.json").read_bytes())
    table = {key: doc[key] for key in ("known_discharged", "known_unknowns", "unknown_unknowns", "tier", "completion_state")}
    assert doc["second_checker"]["replay_result_digest"] == digest(canonical(table))


def test_valid_recomputed_numbers():
    import math
    from g6.core.binomial import upper_bound
    doc = json.loads((GOLDEN / "valid/certificate.json").read_bytes())
    rates = doc["unknown_unknowns"]
    escape = rates["escape_rate"]
    assert canonical(escape["upper_bound"]) == canonical(upper_bound(escape["k"], escape["n"], escape["alpha"]))
    capture = rates["capture_recapture"]
    n1, n2, overlap = (capture[key] for key in ("n1", "n2", "overlap"))
    estimate = (n1 + 1) * (n2 + 1) / (overlap + 1) - 1
    variance = (n1+1)*(n2+1)*(n1-overlap)*(n2-overlap)/((overlap+1)**2*(overlap+2))
    assert canonical(capture["estimate"]) == canonical(estimate)
    assert canonical(capture["se"]) == canonical(math.sqrt(variance))
    assert canonical(capture["unseen"]) == canonical(max(0, estimate-(n1+n2-overlap)))


def test_no_private_names_in_changed_files():
    changed = subprocess.run(["git", "diff", "--name-only", "783c108f", "ec9c4db8"],
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    for relative in changed:
        raw = (ROOT / relative).read_bytes()
        # LEAD NOTE 2026-12-08 (certificate phase 0 review 1): the person's names are read at run time,
        # never written into a public file; tests/test_no_local_paths.py covers the home folder. The
        # path forms are unchanged.
        name = re.escape(Path.home().name.encode("utf-8"))
        assert not re.search(rb"(?i)" + name + rb"|[A-Z]:[\\/]|/Users/|/home/", raw), relative


def test_soundness_and_strength_order(lean):
    source = PRELUDE.read_text(encoding="utf-8") + """
open G6.Cert
example : Strength.assumed ≤ .opinion := by decide
example : Strength.opinion ≤ .judged := by decide
example : Strength.judged ≤ .tested := by decide
example : Strength.tested ≤ .bounded := by decide
example : Strength.bounded ≤ .proved := by decide
example : ¬ Strength.proved ≤ .tested := by decide
example (p : Prop) (e : Ev .proved p) : p := Ev.sound_of_proved e rfl
#print axioms G6.Cert.Ev.sound_of_proved
"""
    result, messages = run_lean(lean, "soundness.lean", source)
    assert result.returncode == 0, result.stdout
    answers = [m for m in messages if "depends on" in m["text"]]
    assert len(answers) == 1
    assert set(parse_axioms(answers[0]["text"])) <= {"propext", "Classical.choice", "Quot.sound"}


@pytest.mark.parametrize("proof", [".receipt low", ".weaken (by decide) (.receipt low)", "by exact .receipt low"])
def test_no_direct_receipt_promotion(lean, proof):
    source = PRELUDE.read_text(encoding="utf-8") + f"""
open G6.Cert
axiom low : Receipt .tested False
theorem promoted : Ev .proved False := {proof}
"""
    result, messages = run_lean(lean, "promotion_" + str(len(proof)) + ".lean", source)
    assert result.returncode != 0
    assert any(m["severity"] == "error" for m in messages)


@pytest.mark.parametrize("term", ["by sorry", "by native_decide", "by run_tac pure ()", "unsafe def x := 1", "@[extern \"x\"] def x := 1", "@[implemented_by x] def y := 1", "opaque p : Prop", "macro \"x\" : term => `(True)"])
def test_dangerous_region_screen(term):
    assert screen(term), term


def valid_source():
    return (GOLDEN / "valid/Certificate.lean").read_bytes().decode("utf-8")


def save_expected(filename, verdict, reason):
    (HERE / (filename + ".expected.json")).write_bytes(canonical({"verdict": verdict, "reason": reason}))


@pytest.mark.parametrize("declarations,proof", [
    ("instance : LE Strength := ⟨fun _ _ => True⟩", ".weaken (by trivial) (.receipt low)"),
    ("instance : Coe (Ev .tested False) (Ev .proved False) := ⟨fun e => e⟩", "(Ev.receipt low : Ev .tested False)"),
    ("", "by decide"),
    ("unsafe def promotedUnsafe : Ev .proved False := .receipt low", "promotedUnsafe"),
    ("partial def promotedPartial : Ev .proved False := promotedPartial", "promotedPartial"),
])
def test_coercion_instance_and_unchecked_promotion(lean, declarations, proof, request):
    filename = "indirect_promotion_" + str(request.node.callspec.indices["declarations"]) + ".lean"
    source = PRELUDE.read_text(encoding="utf-8") + f"""
open G6.Cert
axiom low : Receipt .tested False
{declarations}
theorem promoted : Ev .proved False := {proof}
"""
    save_expected(filename, "refused", "No tested receipt can prove False or supply Ev .proved False")
    result, messages = run_lean(lean, filename, source)
    assert result.returncode != 0, result.stdout
    assert any(m["severity"] == "error" for m in messages)


@pytest.mark.parametrize("wrapper", ["theorem", "opaque"])
def test_receipt_like_name_does_not_hide_axiom(lean, wrapper):
    filename = "receipt_name_" + wrapper + ".lean"
    source = PRELUDE.read_text(encoding="utf-8") + f"""
open G6.Cert
namespace Attack
axiom unbacked : False
{wrapper} r_receipt : False := unbacked
theorem evidence : Ev .proved False := .proof r_receipt
end Attack
#print axioms Attack.evidence
"""
    save_expected(filename, "refused", "G6_E_LEAN_NONSTANDARD_AXIOM: Attack.unbacked")
    result, messages = run_lean(lean, filename, source)
    assert result.returncode == 0, result.stdout
    axioms = parse_axioms(messages[-1]["text"])
    assert "Attack.unbacked" in axioms


def test_native_dependency_cannot_be_called_proved(lean):
    filename = "native.lean"
    source = PRELUDE.read_text(encoding="utf-8") + """
open G6.Cert
namespace Attack
theorem r_receipt : 1 = 1 := by native_decide
theorem evidence : Ev .proved (1 = 1) := .proof r_receipt
end Attack
#print axioms Attack.evidence
"""
    save_expected(filename, "refused", "Native dependencies have at most bounded-checked strength; native_decide is screened")
    result, messages = run_lean(lean, filename, source)
    assert result.returncode == 0, result.stdout
    # 4.32.0 nests _native inside the theorem name, rather than at its start.
    assert any("_native" in a.split(".") or a in {"Lean.ofReduceBool", "Lean.trustCompiler"}
               for a in parse_axioms(messages[-1]["text"]))
    assert screen("by native_decide")


@pytest.mark.parametrize("replacement", ["_", "o"])
def test_gap_can_be_completed_by_catchall_but_layout_must_refuse(lean, replacement):
    filename = "gap_catchall_" + ("wildcard" if replacement == "_" else "variable") + ".lean"
    source = valid_source().replace("  | _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.Obl.caller_export => _root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.noCheck\n",
                                   f"  | {replacement} => .notEstablished .noCheck\n")
    # Put catchall LAST; do not conceal calibration with an unreachable branch.
    line = f"  | {replacement} => .notEstablished .noCheck\n"
    # LEAD NOTE 2026-12-09 (certk-p1-fu ruling (a)): the migrated goldens spell the floor definition `def floor :`.
    source = source.replace(line, "").replace("def floor :", line + "def floor :")
    save_expected(filename, "refused", "Generated certificate must have an explicit branch for caller_export")
    result, messages = run_lean(lean, filename, source)
    assert result.returncode == 0, result.stdout
    assert not any(m["severity"] == "error" for m in messages)
    assert "  | _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.Obl.caller_export => _root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.noCheck\n" not in source


@pytest.mark.parametrize("mutation", ["comment", "string", "second_block"])
def test_marker_attacks_remain_observable(lean, mutation):
    filename = "markers_" + mutation + ".lean"
    source = valid_source()
    if mutation == "comment":
        source = source.replace("by decide\n-- G6_CERT_MODEL_END G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.n1_value",
                                "by decide /-\n-- G6_CERT_MODEL_END G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.n1_value") + "-/\n"
    elif mutation == "string":
        source = source.replace("by decide\n-- G6_CERT_MODEL_END G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.n1_value",
                                'by let x := "\n-- G6_CERT_MODEL_END G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.n1_value') + '"\n  decide\n'
    else:
        source += source[source.index("-- G6_CERT_AXIOMS_BEGIN"):]
    save_expected(filename, "refused", "Unmatched proof region or duplicate reserved trailer")
    result, messages = run_lean(lean, filename, source)
    # Lean is not the layout validator: a duplicate trailer is executable,
    # while a swallowed trailer is missing its expected command replies.
    if mutation == "second_block":
        assert result.returncode == 0, result.stdout
        assert len([m for m in messages if m["text"].endswith("_BEGIN")]) == 2
    else:
        assert result.returncode != 0 or not any(m["text"].endswith("_BEGIN") for m in messages)


def test_marker_in_declaration_name_preserves_real_dependencies(lean):
    filename = "marker_name.lean"
    name = "G6_CERT_CHECK_0123456789abcdef0123456789abcdef_BEGIN"
    source = f"axiom hidden : False\ntheorem {name} : False := hidden\n#print axioms {name}\n"
    save_expected(filename, "refused", "Reserved marker text; extra nonstandard axiom hidden")
    result, messages = run_lean(lean, filename, source)
    assert result.returncode == 0, result.stdout
    assert parse_axioms(messages[-1]["text"]) == ["hidden"]


@pytest.mark.parametrize("raw", [b'{"a":1e0}', b'{"a":1E+00}', b'{"a":-0}', b'{"b":0,"a":1}',
                                  b'{"a":"\\u0061"}', b'{"a":1}\n', b'{"a": 1}', b'{"a":1,"a":2}'])
def test_noncanonical_json_forms(raw):
    assert canonical(json.loads(raw)) != raw


@pytest.mark.parametrize("raw", [b'{"a":1.0}', b'{"a":-0.0}', b'{"a":1e-07}', b'{"a":"\\ud83d\\ude00"}'])
def test_canonical_json_edge_forms(raw):
    assert canonical(json.loads(raw)) == raw


def test_quoted_axiom_parser_remains_fail_closed(lean):
    """Outside V1's ASCII grammar: lossy parsing must still leave an unknown axiom."""
    filename = "quoted_axiom.lean"
    actual_name = "unbacked' depends on axioms: [propext"
    source = f"axiom «{actual_name}» : False\ntheorem innocent : False := «{actual_name}»\n#print axioms innocent\n"
    save_expected(filename, "refused", "G6_E_LEAN_NONSTANDARD_AXIOM; quoted identifier also violates V1 ASCII grammar")
    result, messages = run_lean(lean, filename, source)
    assert result.returncode == 0, result.stdout
    parsed = parse_axioms(messages[-1]["text"])
    assert parsed is not None
    assert set(parsed) - {"propext", "Classical.choice", "Quot.sound"}, parsed


def test_gap_default_is_lean_total_but_not_explicit_inventory(lean):
    filename = "gap_default.lean"
    source = valid_source().replace("def certificate :", "instance (p : Prop) : Inhabited (_root_.G6.Cert.Status p) := ⟨.notEstablished .noCheck⟩\ndef certificate :")
    source = source.replace("  | _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.Obl.caller_export => _root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.noCheck\n", "")
    # LEAD NOTE 2026-12-09 (certk-p1-fu ruling (a)): the migrated goldens spell the floor definition `def floor :`.
    source = source.replace("def floor :", "  | _ => default\ndef floor :")
    save_expected(filename, "refused", "Default wildcard conceals missing explicit caller_export branch; fixed-layout validation required")
    result, messages = run_lean(lean, filename, source)
    assert result.returncode == 0, result.stdout
    assert not any(m["severity"] == "error" for m in messages)


def test_unicode_lookalike_axiom_does_not_become_standard(lean):
    filename = "unicode_axiom.lean"
    source = "axiom «рropext» : False\ntheorem innocent : False := «рropext»\n#print axioms innocent\n"
    save_expected(filename, "refused", "Unicode identifier violates V1 ASCII grammar; Cyrillic р is not propext")
    result, messages = run_lean(lean, filename, source)
    assert result.returncode == 0, result.stdout
    parsed = parse_axioms(messages[-1]["text"])
    assert parsed == ["«рropext»"]
    assert set(parsed) - {"propext", "Classical.choice", "Quot.sound"}


def test_timing_source_sizes_and_pin(lean):
    import runpy
    timing = runpy.run_path(str(ROOT / "tools/certificate_timing.py"))
    prelude = PRELUDE.read_text(encoding="utf-8")
    shapes = {10: (4732, 126), 100: (23992, 666), 1000: (226492, 6066)}
    for count, (size, lines) in shapes.items():
        source = timing["certificate_source"](prelude, count)
        assert source.encode().startswith(PRELUDE.read_bytes())
        assert len(source.encode()) == size
        assert source.count("\n") == lines < 20000
        assert source.count("#print axioms") == count + 2
    result, messages = run_lean(lean, "timing_10.lean", timing["certificate_source"](prelude, 10))
    assert result.returncode == 0, result.stdout
    assert not any(m["severity"] == "error" for m in messages)
