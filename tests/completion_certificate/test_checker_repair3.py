"""Repair 3: mandatory generation authority and exact core axiom names.

Synthetic replies exercise admission and transcript recognition, never kernel truth.
"""
from __future__ import annotations

import copy
import json

import pytest

from g6.completion_certificate import checker, generator
from g6.lean.envelope import NONSTANDARD_AXIOM
from tests.completion_certificate.test_checker_repair1 import NS, encoded, pair, transcript
from tests.completion_certificate.test_generator import NATIVE_PROOF, NONCE, SPEC

CLAIM_HEAD = f"def Obl.claim : _root_.{NS}.Obl \u2192 Prop\n"
STATUS_HEAD = f"def certificate : (o : _root_.{NS}.Obl) \u2192 _root_.G6.Cert.Status (_root_.{NS}.Obl.claim o)\n"
CAL_ARM = (f"  | _root_.{NS}.Obl.calibration   => _root_.{NS}.Observed 5\n")
EXPORT_ARM = (f"  | _root_.{NS}.Obl.caller_export => _root_.G6.Cert.Status.notEstablished "
              "_root_.G6.Cert.Reason.noCheck\n")


def never_start(*args):
    pytest.fail("Lean started before the mandatory preflight refusal (including --version)")


def synthetic(extra=None):
    def execute(program, arguments, text):
        if arguments == ["--version"]:
            return 0, "Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 1234, Release)"
        if arguments[0] != "--run":
            return 0, ""  # LEAD NOTE 4: the compile stages print nothing; only the inspector replies
        reply = transcript(arguments[2])
        if extra:
            for name, deps in reply["axioms"].items():
                reply["axioms"][name] = sorted({*deps, extra})
        return 0, json.dumps(reply)
    return execute


def block(text, head):
    _, after = text.split(head, 1)
    arms = []
    for line in after.splitlines(keepends=True):
        if not line.startswith("  |"):
            break
        arms.append(line)
    return head + "".join(arms)


def forged(kind):
    raw, doc = pair()
    text = raw.decode("utf-8")
    if kind in ("continuation_line", "decoy_block_comment"):
        if kind == "continuation_line":
            text = text.replace(CAL_ARM, CAL_ARM + "    \u2228 True\n")
            proof = "Or.inr trivial"
        else:
            original = block(text, CLAIM_HEAD)
            text = text.replace(original, "/-\n" + original + "-/\n" + original.replace(CAL_ARM,
                                "  | .calibration   => True\n"))
            proof = "trivial"
        text = text.replace(f"axiom r_cal1 : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.{NS}.Obl.claim .calibration)\n", "")
        text = text.replace(f"theorem ev_calibration : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.tested (_root_.{NS}.Obl.claim _root_.{NS}.Obl.calibration) := .receipt _root_.{NS}.r_cal1",
                            f"theorem ev_calibration : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.proved (_root_.{NS}.Obl.claim _root_.{NS}.Obl.calibration) := .proof " +
                            (f"({proof})" if kind == "continuation_line" else proof))
        text = text.replace(f"=> _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.{NS}.ev_calibration",
                            f"=> _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.proved _root_.{NS}.ev_calibration")
        row = doc["known_discharged"][-1]
        row["strength"], row["evidence"]["receipt_ids"] = "proved", []
        doc["known_unknowns"]["assumptions"] = [a for a in doc["known_unknowns"]["assumptions"]
                                                if a["axiom"] != f"{NS}.r_cal1"]
    elif kind == "status_decoy":
        original = block(text, STATUS_HEAD)
        real = original.replace(EXPORT_ARM, "") + "  | _             => .notEstablished .noCheck\n"
        text = text.replace(original, "/-\n" + original + "-/\n" + real)
    else:
        assert kind == "receipt_continuation"
        declaration = f"axiom r_5c1e : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.{NS}.Obl.claim .n2_refuses)\n"
        text = text.replace(declaration, declaration + "  \u2227 Receipt .tested (Obl.claim .caller_export)\n")
        text = text.replace(f":= .receipt _root_.{NS}.r_5c1e\n", f":= .receipt _root_.{NS}.r_5c1e.1\n"
                            "theorem ev_caller_export : Ev .tested (Obl.claim .caller_export) := .receipt r_5c1e.2\n")
        text = text.replace(EXPORT_ARM, "  | .caller_export => .discharged .tested ev_caller_export\n")
        command = f"#print axioms _root_.{NS}.ev_caller_render\n"
        text = text.replace(command, command + f"#print axioms _root_.{NS}.ev_caller_export\n")
        opened = doc["known_unknowns"]["not_established"].pop()
        receipt = doc["known_unknowns"]["assumptions"][0]
        doc["known_discharged"].insert(4, {
            **opened, "claim_sha256": checker._sha(SPEC["obligations"][4]["claim"].encode()),
            "strength": "tested", "evidence": {"receipt_ids": [receipt["receipt_id"]],
                                                "lean_declaration": f"{NS}.ev_caller_export"},
            "minter_version": "illustrative/1", "sensitivity": "not run",
        })
        del doc["known_discharged"][4]["reason"]
        del doc["known_discharged"][4]["next_action"]
    return text.encode("utf-8"), doc


@pytest.mark.parametrize("explicit", [False, True], ids=["omitted", "explicit_none"])
def test_no_spec_is_refused_before_any_lean_run(explicit):
    raw, doc = pair()
    kwargs = {"spec": None} if explicit else {}
    result = checker.check_certificate(raw, encoded(raw, doc), lean="unused", execute=never_start, **kwargs)
    assert (result["verdict"], result["reason_code"]) == ("refused", checker.LAYOUT), result
    assert "generation spec" in result["detail"]


def test_regeneration_takes_only_the_submitted_model_regions():
    raw, doc = pair()
    raw = raw.replace(b"by decide\n-- G6_CERT_MODEL_END", b"by rfl\n-- G6_CERT_MODEL_END")
    result = checker.check_certificate(raw, encoded(raw, doc), spec=SPEC, lean="unused", execute=synthetic())
    assert result["verdict"] == "accepted", result


# LEAD NOTE 2026-12-09 (certk-p1-fu ruling (b)): byte-equal regeneration is the ruled authority; a forged pair whose
# rows deviate from the spec is refused DISAGREEMENT (the row check runs before regeneration); LAYOUT is for text
# that cannot be parsed. At 38ce14c9 the parser refused the not-yet-migrated golden lines first, which masked this.
# Restated nodes assert: refused; before Lean (G6_LEAN names a missing program, lean=None, never_start; refusal
# unchanged); nothing issued or written; a stable G6_E_CERTIFICATE_* code.
MISSING_LEAN = r"C:\nonexistent\g6-no-lean.exe"


def refused_before_lean(raw, doc_bytes, spec, code, workdir, monkeypatch):
    monkeypatch.setenv("G6_LEAN", MISSING_LEAN)
    monkeypatch.chdir(workdir)
    before = sorted(p.name for p in workdir.iterdir())
    result = checker.check_certificate(raw, doc_bytes, spec=spec, lean=None, execute=never_start)
    assert result["verdict"] == "refused", result
    assert result["reason_code"] == code and code.startswith("G6_E_CERTIFICATE_"), result
    assert result["issued"] is False and sorted(p.name for p in workdir.iterdir()) == before, result
    return result


# LEAD NOTE 3 2026-12-09 (certk-p1-fu): fu repair 1's closed spec grammar refuses these forged specs inside
# generator.generate (ValueError G6_E_CERTIFICATE_LAYOUT), so the original fixtures can no longer be generated. An
# attacker need not use the generator. Each node therefore keeps its attack as hand-built Lean text: the golden bytes
# plus the decoy, with no generate() call. check_certificate must refuse that text before Lean under the forged spec,
# and also under the honest spec wherever the text differs from the golden. The generate() refusal is asserted on
# top, never instead. The asserts are: refused; Lean never invoked (G6_LEAN names a missing program, lean=None,
# never_start); nothing issued or written; a stable DISAGREEMENT or LAYOUT code.
CAL_RECEIPT = f"axiom r_cal1 : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.{NS}.Obl.claim .calibration)\n"
WORLD_LAST = "def discount (t p : _root_.Nat) : _root_.Nat := t - t * p / 100\n"


def hand_built(*edits):
    text = pair()[0].decode("utf-8")
    for old, new in edits:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    return text.encode("utf-8")


def generate_refuses(spec):
    with pytest.raises(ValueError, match="G6_E_CERTIFICATE_LAYOUT"):
        generator.generate(spec, NONCE)


def hand_built_refused(raw, doc, specs, workdir, monkeypatch):
    monkeypatch.setenv("G6_LEAN", MISSING_LEAN)
    for number, spec in enumerate(specs):
        folder = workdir / f"hand{number}"
        folder.mkdir(parents=True)
        monkeypatch.chdir(folder)
        result = checker.check_certificate(raw, encoded(raw, doc), spec=spec, lean=None, execute=never_start)
        assert result["verdict"] == "refused", result
        assert result["reason_code"] in (checker.DISAGREEMENT, checker.LAYOUT), result
        assert result["issued"] is False and not list(folder.iterdir()), result


@pytest.mark.parametrize("kind", ["continuation_line", "decoy_block_comment", "status_decoy", "receipt_continuation"])
def test_f1_f3_forgery_refused_with_spec_before_any_lean_run(kind, tmp_path, monkeypatch):
    raw, doc = forged(kind)
    result = checker.check_certificate(raw, encoded(raw, doc), spec=SPEC, lean="unused", execute=never_start)
    if kind in ("continuation_line", "decoy_block_comment"):
        again = refused_before_lean(raw, encoded(raw, doc), SPEC, checker.DISAGREEMENT, tmp_path, monkeypatch)
        assert (result["verdict"], result["reason_code"], result["detail"]) == (
            "refused", again["reason_code"], again["detail"]), result
        return
    assert (result["verdict"], result["reason_code"]) == ("refused", checker.LAYOUT), result


@pytest.mark.parametrize("name", ["_native_forge", "\u00abx._native\u00bb", "unbacked", "\u00abpropext\u00bb",
                                 "Lean.ofReduceBool.extra", "Lean.trustCompiler_forge"])
def test_f4_and_every_non_allowlisted_non_receipt_axiom_is_refused(name, tmp_path, monkeypatch):
    spec = copy.deepcopy(SPEC)
    spec["world"].append(f"axiom {name} : False")
    forged_model = f"theorem forged_model : {spec['models'][0]['type']} := False.elim {name}"
    spec["helpers"] = [forged_model]
    spec["models"][0]["proof"] = "by exact forged_model\n"
    spec["evidence"][0].update(strength="bounded", term=".weaken (by decide) (.proof n1_model_proof)")
    generate_refuses(spec)  # LEAD NOTE 3: on top of the hand-built attack below
    raw = hand_built(
        (WORLD_LAST, WORLD_LAST + f"axiom {name} : False\n"),
        (CAL_RECEIPT, CAL_RECEIPT + forged_model + "\n"),
        (f"by intro t p; unfold _root_.{NS}.discount; omega\n-- G6_CERT_MODEL_END {NS}.n1_model_proof\n",
         f"by exact forged_model\n-- G6_CERT_MODEL_END {NS}.n1_model_proof\n"),
        (f"theorem ev_n1_model : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.proved (_root_.{NS}.Obl.claim "
         f"_root_.{NS}.Obl.n1_model) := .proof _root_.{NS}.n1_model_proof\n",
         f"theorem ev_n1_model : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.bounded (_root_.{NS}.Obl.claim "
         f"_root_.{NS}.Obl.n1_model) := .weaken (by decide) (.proof _root_.{NS}.n1_model_proof)\n"),
        (f"  | _root_.{NS}.Obl.n1_model      => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.proved "
         f"_root_.{NS}.ev_n1_model\n",
         f"  | _root_.{NS}.Obl.n1_model      => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.bounded "
         f"_root_.{NS}.ev_n1_model\n"))
    _, doc = pair()
    axiom = f"{NS}.{name}"
    doc["known_unknowns"]["assumptions"].append({
        "axiom": axiom, "receipt_id": None, "minter_version": None, "strength": "bounded-checked",
        "claim_sha256": checker._sha(b"False"), "basis": "compiled evaluation", "checker": "Lean 4.32.0",
        "subject": "model",
    })
    doc["known_unknowns"]["assumptions"].sort(key=lambda a: a["axiom"])
    doc["known_discharged"][0]["strength"] = "bounded-checked"
    # A trusted spec still cannot authorize an unbacked axiom by its spelling.
    hand_built_refused(raw, doc, (spec, SPEC), tmp_path, monkeypatch)


@pytest.mark.parametrize("name", [f"{NS}._native_forge", f"{NS}.\u00abx._native\u00bb", f"{NS}.unbacked",
                                 "\u00abpropext\u00bb", "Lean.ofReduceBool.extra", "Lean.trustCompiler_forge"])
def test_unlisted_dependency_in_print_axioms_is_refused(name):
    raw, doc = pair()
    result = checker.check_certificate(raw, encoded(raw, doc), spec=SPEC, lean="unused", execute=synthetic(name))
    assert (result["verdict"], result["reason_code"]) == ("refused", NONSTANDARD_AXIOM), result


def test_receipt_declared_only_in_helpers_is_not_a_spec_receipt(tmp_path, monkeypatch):
    spec = copy.deepcopy(SPEC)
    receipt = spec["receipts"].pop()
    spec["helpers"] = [f"axiom {receipt['alias']} : Receipt .{receipt['leaf']} ({receipt['proposition']})"]
    generate_refuses(spec)  # LEAD NOTE 3: on top of the hand-built attack below
    # Helpers follow the receipts, so the attacker's text is the golden text byte for byte: the attack is the spec
    # alone, and it is checked under the forged spec only (under the honest spec this text is the valid golden).
    raw, doc = pair()
    assert receipt["alias"] == "r_cal1" and CAL_RECEIPT.encode("utf-8") in raw
    hand_built_refused(raw, doc, (spec,), tmp_path, monkeypatch)


@pytest.mark.parametrize("name", ["_native", "Change._native_forge", "Change.\u00abx._native\u00bb",
                                 "Lean.ofReduceBool.extra", "\u00abLean.ofReduceBool\u00bb",
                                 "Lean.trustCompiler_forge"])
def test_native_name_recognition_has_no_prefix_or_component_rules(name):
    assert not checker._native(name)


@pytest.mark.parametrize("name", ["Lean.ofReduceBool", "Lean.trustCompiler"])
def test_documented_core_native_names_are_exact(name):
    assert checker._native(name)


@pytest.mark.parametrize("case", ["valid", "native_decide"])
def test_golden_verdict_with_its_spec(case):
    from tests.completion_certificate.test_checker import GOLDEN

    spec = copy.deepcopy(SPEC)
    if case == "native_decide":
        spec["native_decide"] = True  # LEAD NOTE 4: the golden native spec (its namespace covers this)
        spec["helpers"] = ["theorem native_zero : discount 0 0 = 0 := by native_decide"]
        spec["models"][0]["proof"] = NATIVE_PROOF
    raw = (GOLDEN / case / "Certificate.lean").read_bytes()
    doc = (GOLDEN / case / "certificate.json").read_bytes()
    assert generator.generate(spec, NONCE) == raw
    native = f"{generator.private_namespace(spec)}.native_zero._native.native_decide.ax_1_1" if case == "native_decide" else None
    result = checker.check_certificate(raw, doc, spec=spec, lean="unused", execute=synthetic(native))
    expected = json.loads((GOLDEN / case / "expected.json").read_bytes())
    assert (result["verdict"], result["reason_code"]) == (expected["verdict"], expected["reason_code"]), result


@pytest.mark.parametrize("case", ["valid", "native_decide"])
def test_golden_verdict_with_its_spec_real_lean(case, tmp_path):
    from tests.completion_certificate.test_checker import GOLDEN, direct
    from tests.completion_certificate.test_golden import lean432_program

    spec = copy.deepcopy(SPEC)
    if case == "native_decide":
        spec["native_decide"] = True  # LEAD NOTE 4: the golden native spec (its namespace covers this)
        spec["helpers"] = ["theorem native_zero : discount 0 0 = 0 := by native_decide"]
        spec["models"][0]["proof"] = NATIVE_PROOF
    expected = json.loads((GOLDEN / case / "expected.json").read_bytes())
    result = checker.check_certificate((GOLDEN / case / "Certificate.lean").read_bytes(),
                                       (GOLDEN / case / "certificate.json").read_bytes(), spec=spec,
                                       lean=lean432_program(), execute=direct(tmp_path))
    assert (result["verdict"], result["reason_code"]) == (expected["verdict"], expected["reason_code"]), result
