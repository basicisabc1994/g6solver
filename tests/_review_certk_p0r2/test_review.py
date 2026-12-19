"""Offline adversarial evidence for repair 1 at 851ef47b.

All generated sources, diagnostics and temporary state stay in this folder.
No certificate checker exists in phase 0; layout checks below are deliberately
small witnesses to the format's fixed-generated-text requirement, not a checker.
"""
from __future__ import annotations

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("G6_LEAN"):
    _review_pytest.skip("review-time test: needs G6_LEAN", allow_module_level=True)


import hashlib
import importlib.util
import json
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
FIELDS = ("known_discharged", "known_unknowns", "unknown_unknowns", "tier", "completion_state")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("utf-8")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def source(case):
    return (GOLDEN / case / "Certificate.lean").read_bytes().decode("utf-8-sig").replace("\r\n", "\n")


def document(case):
    return json.loads((GOLDEN / case / "certificate.json").read_bytes())


def save_case(name, text, expected):
    folder = HERE / "fixtures" / name
    folder.mkdir(parents=True, exist_ok=True)
    doc = document("valid")
    doc["checker"]["certificate_sha256"] = sha(text.encode("utf-8"))
    (folder / "Certificate.lean").write_bytes(text.encode("utf-8"))
    (folder / "certificate.json").write_bytes(canonical(doc))
    (folder / "expected.json").write_bytes(canonical(expected))
    return folder / "Certificate.lean"


@pytest.fixture(scope="module")
def lean():
    program = _review_os.environ["G6_LEAN"]
    run = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=15)
    assert run.returncode == 0
    assert parse_version_flag(run.stdout)["version"] == "4.32.0"
    return program


def checked(lean, path):
    run = subprocess.run([lean, "--json", str(path.resolve())], cwd=path.parent,
                         capture_output=True, encoding="utf-8", timeout=60)
    # Lean's JSON diagnostics use relative file names when cwd is the folder.
    # Store only parsed fields with no local path information.
    messages, other = parse_messages(run.stdout)
    assert not other, run.stdout
    safe = [{k: m[k] for k in ("severity", "line", "text")} for m in messages]
    (path.parent / "diagnostics.json").write_bytes(canonical(safe))
    assert run.returncode == 0, safe
    assert not any(m["severity"] == "error" for m in messages), safe
    axioms = {}
    for line, command in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if command.startswith("#print axioms "):
            answers = [m for m in messages if m["line"] == line and m["severity"] == "information"]
            assert len(answers) == 1
            axioms[command.split()[-1].removeprefix("_root_.")] = set(parse_axioms(answers[0]["text"]))
    return axioms


def model_terms(text):
    return re.findall(r"^-- G6_CERT_MODEL_BEGIN [^\n]+\n(.*?)^-- G6_CERT_MODEL_END [^\n]+$",
                      text, re.M | re.S)


@pytest.mark.parametrize("case", CASES)
def test_independent_format_hash_recomputation(case):
    """Literal byte boundaries from format, not golden construction helpers."""
    raw = (GOLDEN / case / "Certificate.lean").read_bytes()
    doc = document(case)
    assert doc["checker"]["certificate_sha256"] == sha(raw)
    text = source(case)
    pinned = PRELUDE.read_bytes()
    assert text.encode("utf-8").startswith(pinned + b"\n")
    assert doc["checker"]["prelude_sha256"] == sha(pinned)
    claims = {}
    in_claim = False
    # LEAD NOTE 2026-12-09 (certk-p1-fu lead note 4): claim/receipt digests hash the structured spec strings; the generator
    # now emits them root-qualified, so the qualified spellings are mapped back to the spec spellings.
    for line in re.sub(r"_root_\.(?:G6Cert\.s[0-9a-f]{64}\.)?", "", text).splitlines():
        if line.startswith("def Obl.claim :"):
            in_claim = True
        elif in_claim and line.startswith("axiom "):
            break
        elif in_claim:
            left, expression = line.split("=> ", 1)
            claims[left.strip().removeprefix("| Obl.")] = expression
    assert set(claims) == {r["obligation"] for r in doc["known_discharged"] + doc["known_unknowns"]["not_established"]}
    for row in doc["known_discharged"]:
        assert row["claim_sha256"] == sha(claims[row["obligation"]].encode("utf-8"))
    for row in doc["known_unknowns"]["assumptions"]:
        # LEAD NOTE 2026-12-08 (certificate phase 0 repair 2, ruling 1): the format gives a native-evaluation
        # axiom a null receipt with its proposition digest; only standard logical axioms have a null claim
        # digest. The native golden's one such axiom states the proposition Lean prints for it.
        if row["receipt_id"] is None and "_native" in row["axiom"].split("."):
            assert row["strength"] == "bounded-checked"
            # LEAD NOTE 2026-12-08 (repair 3, ruling 1): the format pins pp.fullNames at the root namespace with
            # whitespace collapsed, so the native proposition's bytes are its full-names rendering.
            # LEAD NOTE 2026-12-09 (certificate phase 1, limit c): derived from Lean through the checker's parser
            # (via the golden oracle), not a stored literal.
            spec = importlib.util.spec_from_file_location("review2_golden",
                                                          ROOT / "tests/completion_certificate/test_golden.py")
            golden = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(golden)
            # LEAD NOTE 5 (certk-p1-fu): the native claim is now the fixed inspector's triple (golden oracle).
            assert row["claim_sha256"] == sha(golden.native_claim(text, row["axiom"]).encode("utf-8"))
            continue
        if row["receipt_id"] is None:
            assert row["claim_sha256"] is None
            continue
        declaration = next(line for line in re.sub(r"_root_\.(?:G6Cert\.s[0-9a-f]{64}\.)?", "", text).splitlines()
                           if line.startswith("axiom " + row["axiom"].split(".")[-1] + " : "))
        # First outer '(' follows the Receipt strength; the final ')' closes it.
        expression = declaration[declaration.index("(") + 1:declaration.rindex(")")]
        assert row["claim_sha256"] == sha(expression.encode("utf-8"))
    assert doc["second_checker"]["replay_result_digest"] == sha(canonical({k: doc[k] for k in FIELDS}))


@pytest.mark.parametrize("case", ["gap_wildcard", "gap_default", "native_decide"])
def test_new_goldens_are_lean_accepted_and_model_screen_clean(case, lean):
    text = source(case)
    assert len(model_terms(text)) == 2
    assert all(not screen(term) for term in model_terms(text))
    path = save_case("original_" + case, text, json.loads((GOLDEN / case / "expected.json").read_bytes()))
    actual = checked(lean, path)
    baseline = json.loads((GOLDEN / "valid/expected.json").read_bytes())["axioms"]
    if case == "native_decide":
        extra = actual["G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_model"] - set(baseline["G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.ev_n1_model"])
        assert extra and all("_native" in name.split(".") for name in extra)
    else:
        assert actual == {name: set(deps) for name, deps in baseline.items()}


def test_gap_default_has_no_independent_extra_command(lean):
    """Restoring inventory must remove the named defect, leaving valid layout.

    Format lines 137-140 forbid extra commands outside fixed generated layout.
    The instance remains even after the missing branch/default is repaired.
    A checker rejecting every extra instance therefore passes this negative
    without implementing explicit-branch inventory at all.
    """
    # LEAD NOTE 2026-12-08 (certificate phase 0 repair 2, ruling 2): the repair reaches `default` with an
    # explicit inhabitant and no new instance, so restoring the omitted branch and removing the one
    # catch-all arm must give exactly the valid source, with no extra command left.
    text = source("gap_default")
    text = text.replace("  | _ => @default _ \u27e8.notEstablished .noCheck\u27e9\n", "")
    text = text.replace("  | _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.Obl.calibration   => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.ev_calibration\n",
                        "  | _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.Obl.caller_export => _root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.noCheck\n"
                        "  | _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.Obl.calibration   => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.ev_calibration\n")
    path = save_case("default_inventory_repaired", text, {
        # LEAD NOTE 2026-12-08 (review 3 finding 3): the restored text is the valid source byte for byte, so the
        # format prescribes acceptance; the earlier refusal verdict described the pre-repair instance.
        "verdict": "accepted", "reason_code": "",
        "basis": "Restoring the omitted branch and removing the catch-all arm yields the valid source.",
    })
    actual = checked(lean, path)
    baseline = json.loads((GOLDEN / "valid/expected.json").read_bytes())["axioms"]
    assert actual == {name: set(deps) for name, deps in baseline.items()}
    # No missing branch, default or model-term difference remains.
    assert "default" not in text
    assert model_terms(text) == model_terms(source("valid"))
    extra = [line for line in text.splitlines() if line.startswith("instance (p : Prop)")]
    assert text == source("valid")
    assert not extra, "independent layout defect survives restoring the named inventory defect: " + repr(extra)


def test_native_golden_assumptions_are_exact_dependency_union(lean):
    """A second refusal path must not mask the dependency-strength ceiling.

    Format requires the union of ALL printed axiom lists as assumptions.
    The fixture intentionally violates the proved ceiling, but also omits the
    native assumption entirely. A checker with no native-strength ceiling can
    reject on undeclared assumptions and pass this golden.
    """
    path = save_case("native_assumption_union", source("native_decide"), {
        "verdict": "refused", "reason_code": "G6_E_LEAN_NONSTANDARD_AXIOM",
        "basis": "Undeclared native dependency; format requires the full printed dependency union.",
    })
    actual = checked(lean, path)
    union = set.union(*actual.values())
    declared = {a["axiom"] for a in document("native_decide")["known_unknowns"]["assumptions"]}
    assert declared == union, "independent missing-assumption defect: " + repr(sorted(union - declared))


def test_native_helper_control_without_native_evaluation(lean):
    """The format explicitly documents the generated helper for this mutant.

    Its presence alone is therefore not a finding. Kernel decide is a useful
    control for whether the forbidden axiom really comes from native_decide.
    """
    text = source("native_decide").replace("by native_decide\n", "by decide\n").replace("G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75", "G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5")
    path = save_case("native_kernel_repaired", text, {
        "verdict": "accepted", "reason_code": "",
        "basis": "Native-evaluation dependency removed from the documented generated helper.",
    })
    actual = checked(lean, path)
    baseline = json.loads((GOLDEN / "valid/expected.json").read_bytes())["axioms"]
    assert actual == {name: set(deps) for name, deps in baseline.items()}
    assert "deliberately adds a generated" in FORMAT.read_text(encoding="utf-8")
    assert not any("_native" in name.split(".") for deps in actual.values() for name in deps)


@pytest.fixture
def digest_oracle():
    spec = importlib.util.spec_from_file_location("review2_original_golden_tests", GOLDEN.parent / "test_golden.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("case", ["valid", "forged_strength", "gap", "extra_axiom", "sorry",
                                 "non_canonical_bytes", "non_canonical_bytes_bom"])
def test_repair_digest_guard_rejects_each_original_golden(case, digest_oracle, monkeypatch):
    folder = HERE / "original_goldens" / case
    folder.mkdir(parents=True, exist_ok=True)
    # LEAD NOTE 5 (certk-p1-fu, ruling c): the regenerated golden pair, carrying the original (a98fe3c0) golden's
    # replay digest; the guard must still reject it at the replay digest statement.
    run = subprocess.run(["git", "show", f"a98fe3c0:tests/completion_certificate/golden/{case}/certificate.json"],
                         capture_output=True, check=True, cwd=ROOT)
    regenerated = document(case)
    regenerated["second_checker"]["replay_result_digest"] = json.loads(run.stdout)["second_checker"][
        "replay_result_digest"]
    (folder / "Certificate.lean").write_bytes((GOLDEN / case / "Certificate.lean").read_bytes())
    (folder / "certificate.json").write_bytes(canonical(regenerated))
    monkeypatch.setattr(digest_oracle, "GOLDEN", folder.parent)
    with pytest.raises(AssertionError) as failed:
        digest_oracle.test_golden_derived_digests(case)
    assert "replay_result_digest" in str(failed.traceback[-1].statement)


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("field", ["source", "prelude", "replay"] +
                         [f"claim_{i}" for i in range(5)] + [f"receipt_{i}" for i in range(4)])
def test_digest_guard_detects_each_derivable_hash_mutation(case, field, digest_oracle, monkeypatch):
    doc = document(case)
    if field == "source":
        doc["checker"]["certificate_sha256"] = "0" * 64
    elif field == "prelude":
        doc["checker"]["prelude_sha256"] = "0" * 64
    elif field == "replay":
        doc["second_checker"]["replay_result_digest"] = "0" * 64
    elif field.startswith("claim_"):
        doc["known_discharged"][int(field.split("_")[1])]["claim_sha256"] = "0" * 64
        doc["second_checker"]["replay_result_digest"] = sha(canonical({k: doc[k] for k in FIELDS}))
    else:
        rows = [row for row in doc["known_unknowns"]["assumptions"] if row["receipt_id"] is not None]
        rows[int(field.split("_")[1])]["claim_sha256"] = "0" * 64
        doc["second_checker"]["replay_result_digest"] = sha(canonical({k: doc[k] for k in FIELDS}))
    monkeypatch.setattr(digest_oracle, "load", lambda *args: doc)
    with pytest.raises(AssertionError):
        digest_oracle.test_golden_derived_digests(case)


@pytest.mark.parametrize("variant", ["wildcard", "variable", "default", "inhabited",
                                   "other_discriminant", "if", "decide", "helper"])
def test_explicit_inventory_boundary_fixtures(variant, lean):
    """Lean totality alone cannot establish the format's explicit inventory.

    Each fixture omits direct constructor branches from certificate. Its
    prescribed refusal follows layout item 6 and the mandatory inventory rule.
    These are future-checker inputs, not tests of a non-existent checker.
    """
    text = source("valid")
    # LEAD NOTE 2026-12-09 (certk-p1-fu ruling (a)): the migrated goldens spell the floor definition `def floor :`.
    block = text[text.index("def certificate :"):text.index("def floor :")]
    if variant in {"wildcard", "variable", "default", "inhabited"}:
        replacement = {
            "wildcard": "  | _ => .notEstablished .noCheck\n",
            "variable": "  | rest => .notEstablished .noCheck\n",
            "default": "  | _ => default\n",
            "inhabited": "  | rest => Inhabited.default\n",
        }[variant]
        new = block.replace("  | _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.Obl.caller_export => _root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.noCheck\n", "") + replacement
        if variant in {"default", "inhabited"}:
            new = "instance (p : Prop) : Inhabited (_root_.G6.Cert.Status p) := \u27e8.notEstablished .noCheck\u27e9\n" + new
    else:
        helper = block.replace("def certificate :", "def inventory_status :")
        if variant == "other_discriminant":
            body = "fun o => match true with\n  | true => inventory_status o\n  | false => inventory_status o\n"
        elif variant == "if":
            body = "fun o => if o = .caller_export then .notEstablished .noCheck else inventory_status o\n"
        elif variant == "decide":
            body = "fun o => if decide (o = .caller_export) then .notEstablished .noCheck else inventory_status o\n"
        else:
            body = "inventory_status\n"
        new = helper + "def certificate : (o : Obl) \u2192 _root_.G6.Cert.Status o.claim :=\n  " + body
    text = text.replace(block, new)
    path = save_case("inventory_" + variant, text, {
        "verdict": "refused", "reason_code": "G6_E_CERTIFICATE_LAYOUT",
        "basis": "No explicit certificate constructor branch for caller_export; format layout item 6 and explicit-branch rule.",
    })
    actual = checked(lean, path)
    baseline = json.loads((GOLDEN / "valid/expected.json").read_bytes())["axioms"]
    assert actual == {name: set(deps) for name, deps in baseline.items()}
    assert "G6_E_CERTIFICATE_LAYOUT" in FORMAT.read_text(encoding="utf-8")


def test_digest_rules_unchanged_from_base():
    old = subprocess.run(["git", "show", "a98fe3c0:docs/design/completion_certificate_format.md"],
                         capture_output=True, check=True, cwd=ROOT).stdout.decode("utf-8")
    now = FORMAT.read_bytes().decode("utf-8")
    for start, end in (
        ("## Files and canonical bytes", "## Strength and status"),
        ("`claim_sha256` for an obligation", "## JSON schema"),
        ("Replay independently rebuilds obligations", "Version 1 never silently samples obligations"),
    ):
        assert old[old.index(start):old.index(end)] == now[now.index(start):now.index(end)]
