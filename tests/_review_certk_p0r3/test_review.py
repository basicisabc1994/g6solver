"""Adversarial review of c98baba1..d20363bf. No checker or model is invoked.

Failing tests preserve reproduced review findings; passing tests are controls.
Only generated fixture and diagnostic files below this directory are written.
"""
from __future__ import annotations

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("G6_LEAN"):
    _review_pytest.skip("review-time test: needs G6_LEAN", allow_module_level=True)


import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess

import pytest

from g6.lean.lean_output import parse_axioms, parse_messages, parse_version_flag
from g6.lean.screen import screen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GOLDEN = ROOT / "tests/completion_certificate/golden"
PRELUDE = ROOT / "src/g6/completion_certificate/lean/Prelude.lean"
FORMAT = ROOT / "docs/design/completion_certificate_format.md"
CASES = sorted(p.name for p in GOLDEN.iterdir() if p.is_dir())
FIELDS = ("known_discharged", "known_unknowns", "unknown_unknowns", "tier", "completion_state")
NATIVE = "G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero._native.native_decide.ax_1_1"
DEFAULT_ARM = "  | _ => @default _ \u27e8.notEstablished .noCheck\u27e9\n"
OPEN_ARM = "  | _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.Obl.caller_export => _root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.noCheck\n"


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("utf-8")


def sha(value):
    return hashlib.sha256(value).hexdigest()


def source(case):
    return (GOLDEN / case / "Certificate.lean").read_bytes().decode("utf-8-sig").replace("\r\n", "\n")


def doc(case):
    return json.loads((GOLDEN / case / "certificate.json").read_bytes())


def module_at(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rehash(document, raw):
    document["checker"]["certificate_sha256"] = sha(raw)
    document["second_checker"]["replay_result_digest"] = sha(canonical({k: document[k] for k in FIELDS}))
    return document


def save_case(name, text, document, verdict, reason, basis):
    folder = HERE / "fixtures" / name
    folder.mkdir(parents=True, exist_ok=True)
    raw = text.encode("utf-8")
    (folder / "Certificate.lean").write_bytes(raw)
    (folder / "certificate.json").write_bytes(canonical(rehash(copy.deepcopy(document), raw)))
    (folder / "expected.json").write_bytes(canonical({
        "verdict": verdict, "reason_code": reason, "basis": basis,
    }))
    return folder


@pytest.fixture(scope="module")
def lean():
    program = _review_os.environ["G6_LEAN"]
    result = subprocess.run([program, "--version"], capture_output=True, encoding="utf-8", timeout=15)
    assert result.returncode == 0
    assert parse_version_flag(result.stdout)["version"] == "4.32.0"
    return program


def checked(program, folder, filename="Certificate.lean"):
    result = subprocess.run([program, "--json", filename], cwd=folder,
                            capture_output=True, encoding="utf-8", timeout=60)
    messages, other = parse_messages(result.stdout)
    assert not other
    safe = [{k: message[k] for k in ("severity", "line", "text")} for message in messages]
    (folder / (filename + ".diagnostics.json")).write_bytes(canonical(safe))
    return result.returncode, safe


def dependencies(text, messages):
    found = {}
    for line, command in enumerate(text.splitlines(), 1):
        if command.startswith("#print axioms "):
            answers = [m for m in messages if m["line"] == line and m["severity"] == "information"]
            assert len(answers) == 1
            found[command.split()[-1].removeprefix("_root_.")] = set(parse_axioms(answers[0]["text"]))
    return found


@pytest.mark.parametrize("case", CASES)
def test_independent_internal_hashes(case):
    raw = (GOLDEN / case / "Certificate.lean").read_bytes()
    document = doc(case)
    assert document["checker"]["certificate_sha256"] == sha(raw)
    assert document["checker"]["prelude_sha256"] == sha(PRELUDE.read_bytes())
    text = source(case)
    assert text.startswith(PRELUDE.read_bytes().decode("utf-8") + "\n")
    # LEAD NOTE 2026-12-09 (certk-p1-fu lead note 4): claim/receipt digests hash the structured spec strings; the generator
    # now emits them root-qualified, so the qualified spellings are mapped back to the spec spellings.
    text = re.sub(r"_root_\.(?:G6Cert\.s[0-9a-f]{64}\.)?", "", text)
    branches = text.split("def Obl.claim :", 1)[1].split("axiom r_", 1)[0]
    claims = dict(re.findall(r"^  \| Obl\.(\w+)\s+=> (.*)$", branches, re.M))
    assert set(claims) == {r["obligation"] for r in document["known_discharged"] +
                          document["known_unknowns"]["not_established"]}
    for row in document["known_discharged"]:
        assert row["claim_sha256"] == sha(claims[row["obligation"]].encode("utf-8"))
    receipts = dict(re.findall(r"^axiom (r_\w+) : G6\.Cert\.Receipt G6\.Cert\.Leaf\.\w+ \((.*)\)$", text, re.M))
    for row in document["known_unknowns"]["assumptions"]:
        if row["receipt_id"] is not None:
            assert row["claim_sha256"] == sha(receipts[row["axiom"].split(".")[-1]].encode("utf-8"))
        elif row["axiom"] != NATIVE:
            assert row["axiom"] in {"propext", "Quot.sound", "Classical.choice"}
            assert row["claim_sha256"] is None
    assert document["second_checker"]["replay_result_digest"] == sha(canonical({k: document[k] for k in FIELDS}))


@pytest.mark.parametrize("case", ["valid", "gap_default", "gap_wildcard", "native_decide"])
def test_repaired_goldens_compile_and_declare_dependency_union(case, lean):
    text = source(case)
    for term in re.findall(r"^-- G6_CERT_MODEL_BEGIN [^\n]+\n(.*?)^-- G6_CERT_MODEL_END", text, re.M | re.S):
        assert not screen(term)
    expected = json.loads((GOLDEN / case / "expected.json").read_bytes())
    folder = save_case("baseline_" + case, text, doc(case), expected["verdict"], expected["reason_code"],
                       "Unmodified golden; verdict prescribed by the format golden corpus table.")
    code, messages = checked(lean, folder)
    assert code == 0 and not any(m["severity"] == "error" for m in messages)
    found = dependencies(text, messages)
    assert {r["axiom"] for r in doc(case)["known_unknowns"]["assumptions"]} == set.union(*found.values())


@pytest.mark.parametrize("variant", ["wildcard_value", "wildcard_default", "variable_default", "explicit_default"])
def test_default_inventory_rule_is_about_the_pattern(variant, lean):
    text = source("gap_default")
    arms = {
        "wildcard_value": "  | _ => .notEstablished .noCheck\n",
        "wildcard_default": DEFAULT_ARM,
        "variable_default": DEFAULT_ARM.replace("| _ =>", "| rest =>"),
        "explicit_default": DEFAULT_ARM.replace("| _ =>", "| _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.Obl.caller_export =>"),
    }
    text = text.replace(DEFAULT_ARM, arms[variant])
    accepted = variant == "explicit_default"
    folder = save_case("inventory_" + variant, text, doc("valid"),
                       "accepted" if accepted else "refused", "" if accepted else "G6_E_CERTIFICATE_LAYOUT",
                       "Format lines 101-113: explicit constructor branches are mandatory; RHS default does not supply a pattern.")
    code, messages = checked(lean, folder)
    assert code == 0 and not any(m["severity"] == "error" for m in messages)
    # LEAD NOTE 2026-12-09 (certk-p1-fu ruling (a)): the migrated goldens spell the floor definition `def floor :`.
    block = text.split("def certificate :", 1)[1].split("def floor :", 1)[0]
    constructors = re.findall(r"^  \| _root_\.G6Cert\.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5\.Obl\.(\w+)\s*=>", block, re.M)
    inventory = re.search(r"inductive Obl where\n  \| (.*?)\n", text).group(1).split(" | ")
    assert (set(constructors) == set(inventory)) == accepted
    assert dependencies(text, messages) == {
        k: set(v) for k, v in json.loads((GOLDEN / "valid/expected.json").read_bytes())["axioms"].items()
    }


def test_gap_default_repair_equals_valid_bytes():
    repaired = source("gap_default").replace(DEFAULT_ARM, "").replace(
        "  | _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.Obl.calibration   => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.ev_calibration\n",
        OPEN_ARM + "  | _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.Obl.calibration   => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.G6Cert.sf8a742671769a02dbb066465824c8ba626562409cc693c3541e4e5f28b5348e5.ev_calibration\n")
    assert repaired == source("valid")
    assert rehash(doc("gap_default"), repaired.encode("utf-8")) == doc("valid")


def test_lead_repaired_default_fixture_has_correct_verdict(lean, monkeypatch):
    """The lead's now-valid control must not remain a refusal fixture."""
    previous = module_at("review3_review2_default", ROOT / "tests/_review_certk_p0r2/test_review.py")
    monkeypatch.setattr(previous, "HERE", HERE / "review2_replay")
    previous.test_gap_default_has_no_independent_extra_command(lean)
    folder = HERE / "review2_replay/fixtures/default_inventory_repaired"
    assert (folder / "Certificate.lean").read_bytes() == (GOLDEN / "valid/Certificate.lean").read_bytes()
    assert (folder / "certificate.json").read_bytes() == (GOLDEN / "valid/certificate.json").read_bytes()
    expected = json.loads((folder / "expected.json").read_bytes())
    assert (expected["verdict"], expected["reason_code"]) == ("accepted", ""), (
        "review-2 emits the byte-identical valid pair with an obsolete layout-refusal oracle", expected)


@pytest.fixture(scope="module")
def native_printings(lean):
    folder = save_case("native_printing_probe", source("native_decide"), doc("native_decide"),
                       "refused", "G6_E_LEAN_NONSTANDARD_AXIOM", "Original proved native row; printer probe is separate.")
    queries = {
        "default": f"#print {NATIVE}",
        "full_names": f"set_option pp.fullNames true in\n#print {NATIVE}",
        "explicit": f"set_option pp.explicit true in\n#print {NATIVE}",
        "universes": f"set_option pp.universes true in\n#print {NATIVE}",
        "namespace": f"namespace G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75\n#print {NATIVE}\nend G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75",
        "narrow": f"set_option format.width 20 in\n#print {NATIVE}",
    }
    suffix = "\n".join(queries.values()) + "\n"
    text = source("native_decide") + suffix
    (folder / "Probe.lean").write_bytes(text.encode("utf-8"))
    code, messages = checked(lean, folder, "Probe.lean")
    assert code == 0 and not any(m["severity"] == "error" for m in messages)
    out = {}
    start = len(source("native_decide").splitlines()) + 1
    offset = 0
    for label, query in queries.items():
        line = start + offset + query.splitlines().index(f"#print {NATIVE}")
        answers = [m["text"] for m in messages if m["line"] == line and m["severity"] == "information"]
        assert len(answers) == 1 and answers[0].startswith("axiom " + NATIVE + " : ")
        out[label] = answers[0].split(" : ", 1)[1]
        offset += len(query.splitlines())
    # LEAD NOTE 5 (certk-p1-fu): the format now pins the fixed inspector's triple, not a printer rendering; it
    # is recorded beside the printer probes as the "inspector" candidate.
    out["inspector"] = module_at("review3_native_claim", GOLDEN.parent / "test_golden.py").native_claim(
        source("native_decide"), NATIVE)
    (folder / "renderings.json").write_bytes(canonical({
        label: {"proposition": text, "sha256": sha(text.encode("utf-8"))} for label, text in out.items()
    }))
    return out


def test_native_hash_matches_actual_default_printer(native_printings):
    native = next(r for r in doc("native_decide")["known_unknowns"]["assumptions"] if r["axiom"] == NATIVE)
    # LEAD NOTE 5 (certk-p1-fu): superseded; the digest is of the fixed inspector's triple ("inspector").
    # LEAD NOTE 2026-12-08 (repair 3, ruling 1): the format pins pp.fullNames true at the root namespace,
    # whitespace collapsed to single spaces; the digest is of that rendering, not the default printer's.
    assert native["claim_sha256"] == sha(" ".join(native_printings["inspector"].split()).encode("utf-8"))


def test_native_proposition_digest_has_unambiguous_format_bytes(native_printings):
    """No native source text exists, and the format pins no printer/context.

    This is a format ambiguity witness, not a claim that arbitrary printer
    options must preserve hashes. All candidates are actual Lean proposition
    text; the normative document does not select between them. Bounded native
    evidence is allowed, so a valid bounded fixture needs a unique encoding.
    """
    text = source("native_decide").replace(
        "theorem ev_n1_model : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.proved (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_model) := .proof _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_model_proof",
        "theorem ev_n1_model : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.bounded (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_model) := .weaken (by decide) (.proof _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_model_proof)",
    ).replace("=> _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.proved _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_model", "=> _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.bounded _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_model")
    document = doc("native_decide")
    document["known_discharged"][0]["strength"] = "bounded-checked"
    save_case("native_bounded_control", text, document, "accepted", "",
              "Format dependency table allows bounded native evaluation; all rows meet tested floors. Native hash uses the default printer convention of the golden.")
    # Exclude the original proved row's independent ceiling defect: the
    # accompanying fixture is bounded. Record alternate encodings separately.
    native = next(r for r in document["known_unknowns"]["assumptions"] if r["axiom"] == NATIVE)
    candidates = {k: sha(v.encode("utf-8")) for k, v in native_printings.items()}
    # LEAD NOTE 2026-12-08 (repair 3, ruling 1): the format now selects exactly one candidate (pp.fullNames
    # true, root namespace, whitespace collapsed); the stored digest must be that one. Other printer options
    # are not the format's bytes. The bounded control above keeps the golden's stored digest.
    pinned = sha(" ".join(native_printings["inspector"].split()).encode("utf-8"))
    # LEAD NOTE 5 (certk-p1-fu): the format pins the inspector's component encoding, not pp.fullNames.
    assert "type_expr_sha256" in (ROOT / "docs/design/completion_certificate_format.md").read_text(encoding="utf-8")
    assert native["claim_sha256"] == pinned, (
        "format supplies receipt-source byte boundaries, but no byte rule for a generated native axiom; "
        "printer/context choices produce different proposition digests", candidates)


def test_native_bounded_control_compiles_and_matches_declared_ceiling(lean):
    text = source("native_decide").replace(
        "theorem ev_n1_model : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.proved (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_model) := .proof _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_model_proof",
        "theorem ev_n1_model : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.bounded (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_model) := .weaken (by decide) (.proof _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_model_proof)",
    ).replace("=> _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.proved _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_model", "=> _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.bounded _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_model")
    document = doc("native_decide")
    document["known_discharged"][0]["strength"] = "bounded-checked"
    folder = save_case("native_bounded_control", text, document, "accepted", "",
                       "Dependency ceiling is bounded, at or above the tested floor; native evaluation is permitted in generated helpers.")
    code, messages = checked(lean, folder)
    assert code == 0 and not any(m["severity"] == "error" for m in messages)
    found = dependencies(text, messages)
    assert NATIVE in found["G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_model"]
    assert set.union(*found.values()) == {r["axiom"] for r in document["known_unknowns"]["assumptions"]}
    assert document["known_discharged"][0]["strength"] == "bounded-checked"


def test_native_hash_guard_recomputes_changed_helper_type(lean, monkeypatch):
    """Both repaired oracles miss a changed native proposition with a stale hash."""
    text = source("native_decide").replace(
        "theorem native_zero : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide",
        "theorem native_zero : True \u2227 _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide",
    ).replace("exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero\n", "exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero.2\n")
    corpus = HERE / "fixtures/native_stale_proposition_hash"
    for case in CASES:
        target = corpus / case
        target.mkdir(parents=True, exist_ok=True)
        for filename in ("Certificate.lean", "certificate.json", "expected.json"):
            (target / filename).write_bytes((GOLDEN / case / filename).read_bytes())
    folder = save_case("native_stale_proposition_hash/native_decide", text, doc("native_decide"),
                       "refused", "G6_E_LEAN_NONSTANDARD_AXIOM",
                       "Original proved-ceiling defect remains. The native proposition hash is independently stale; the bounded control isolates that second fault.")
    # Keep the original golden's verdict while testing its digest guards.
    (folder / "expected.json").write_bytes((GOLDEN / "native_decide/expected.json").read_bytes())
    probe = text + f"#print {NATIVE}\n"
    (folder / "Probe.lean").write_bytes(probe.encode("utf-8"))
    code, messages = checked(lean, folder, "Probe.lean")
    assert code == 0 and not any(m["severity"] == "error" for m in messages)
    printed = next(m["text"].split(" : ", 1)[1] for m in messages if m["text"].startswith("axiom " + NATIVE + " : "))
    mutated = json.loads((folder / "certificate.json").read_bytes())
    native = next(r for r in mutated["known_unknowns"]["assumptions"] if r["axiom"] == NATIVE)
    native["subject"] = printed
    (folder / "certificate.json").write_bytes(canonical(rehash(mutated, text.encode("utf-8"))))
    assert sha(printed.encode("utf-8")) != native["claim_sha256"]
    bounded_text = text.replace(
        "theorem ev_n1_model : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.proved (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_model) := .proof _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_model_proof",
        "theorem ev_n1_model : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.bounded (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_model) := .weaken (by decide) (.proof _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_model_proof)",
    ).replace("=> _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.proved _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_model", "=> _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.bounded _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_model")
    bounded_doc = copy.deepcopy(mutated)
    bounded_doc["known_discharged"][0]["strength"] = "bounded-checked"
    bounded_folder = save_case("native_stale_bounded_control", bounded_text, bounded_doc,
                               "refused", "G6_E_CERTIFICATE_DISAGREEMENT",
                               "Format lines 306-307 require the actual native proposition digest. Replay reconstructs this assumption; its table differs solely in that digest. All strength ceilings and floors hold.")
    code, bounded_messages = checked(lean, bounded_folder)
    assert code == 0 and not any(m["severity"] == "error" for m in bounded_messages)
    assert set.union(*dependencies(bounded_text, bounded_messages).values()) == {
        r["axiom"] for r in bounded_doc["known_unknowns"]["assumptions"]}
    production = module_at("review3_original_golden", GOLDEN.parent / "test_golden.py")
    previous = module_at("review3_previous_hash", ROOT / "tests/_review_certk_p0r2/test_review.py")
    for oracle in (production, previous):
        monkeypatch.setattr(oracle, "GOLDEN", folder.parent)
    guards = {
        "test_golden_derived_digests": lambda: production.test_golden_derived_digests("native_decide"),
        "test_golden_files_and_expected_verdict": lambda: production.test_golden_files_and_expected_verdict("native_decide"),
        "test_canonical_bytes": lambda: production.test_canonical_bytes("native_decide"),
        "test_native_assumption_has_bounded_ceiling": production.test_native_assumption_has_bounded_ceiling,
        "test_lean_golden": lambda: production.test_lean_golden("native_decide", lean),
        "review2_test_independent_format_hash_recomputation": lambda: previous.test_independent_format_hash_recomputation("native_decide"),
    }
    rejected = []
    for name, guard in guards.items():
        try:
            guard()
        except AssertionError:
            rejected.append(name)
    (folder / "guard_results.json").write_bytes(canonical({
        "checked": list(guards), "rejected": rejected, "actual_proposition": printed,
        "actual_proposition_sha256": sha(printed.encode("utf-8")), "stored_sha256": native["claim_sha256"],
    }))
    assert rejected, "all six existing native oracles accepted the stale native proposition digest"
