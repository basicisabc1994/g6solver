"""Repair 2: complete version replies, exact quoted names and ordered claim arms.

Synthetic transcripts test recognition and preflight ordering, never kernel truth.
"""
from __future__ import annotations

import pytest

from g6.completion_certificate import checker
from g6.lean.lean_output import parse_axioms, parse_version_flag
from tests.completion_certificate.test_checker_repair1 import NS, encoded, pair, synthetic
from tests.completion_certificate.test_generator import SPEC  # LEAD NOTE 2026-12-09 (certk r3, ruling 1): the spec is mandatory

VERSION = "Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 1234, Release)"


@pytest.mark.parametrize("output", [
    "unexpected prefix\n" + VERSION,
    VERSION + "\nunexpected suffix",
    VERSION + "\n" + VERSION,
    VERSION + "\n" + VERSION.replace("4.32.0", "4.31.0") + "\n" + VERSION,
    "",
], ids=["prefix", "suffix", "duplicate", "interleaved_wrong_version", "empty"])
def test_version_fault_refused_before_proof_run(output):
    raw, doc = pair()

    def execute(program, arguments, text):
        if arguments != ["--version"]:
            pytest.fail("proof run started after an invalid version reply")
        return 0, output

    result = checker.check_certificate(raw, encoded(raw, doc), lean="unused", execute=execute, spec=SPEC)
    assert (result["verdict"], result["reason_code"]) == ("refused", "G6_E_LEAN_VERSION_MISMATCH"), result
    assert result["issued"] is False


@pytest.mark.parametrize("ending", ["", "\n", "\r\n"], ids=["no_newline", "lf", "crlf"])
def test_exact_single_version_reply_accepted(ending):
    output = VERSION + ending
    assert parse_version_flag(output) == {
        "version": "4.32.0", "target": "x86_64-w64-windows-gnu", "commit": "1234", "build": "Release",
    }
    raw, doc = pair()

    def execute(program, arguments, text):
        if arguments == ["--version"]:
            return 0, output
        return synthetic()(program, arguments, text)

    result = checker.check_certificate(raw, encoded(raw, doc), lean="unused", execute=execute, spec=SPEC)
    assert (result["verdict"], result["reason_code"]) == ("accepted", ""), result
    assert result["issued"] is False


@pytest.mark.parametrize("whitespace", ["  ", "\t", " \t  ", "\v", "\f", "\u00a0", "\u2003"],
                         ids=["two_spaces", "tab", "mixed", "vertical_tab", "form_feed", "nbsp", "em_space"])
def test_quoted_axiom_name_bytes_round_trip(whitespace):
    name = f"A.\u00aba{whitespace}b\u00bb"
    # Wrapping outside quotes must retain its existing whitespace handling.
    answer = f" \n'A.\u00abt{whitespace}x\u00bb'\t depends\n on axioms: [\n {name},\tpropext\n ]\t"
    parsed = parse_axioms(answer)
    assert parsed == [name, "propext"]
    assert parsed[0].encode("utf-8") == name.encode("utf-8")
    assert parse_axioms(f"'A.t' depends on axioms: [{', '.join(parsed)}]") == parsed


def test_distinct_quoted_names_do_not_become_duplicate_axioms():
    names = ["A.\u00aba b\u00bb", "A.\u00aba  b\u00bb", "A.\u00aba\tb\u00bb"]
    assert parse_axioms(f"'A.t' depends on axioms: [{', '.join(names)}]") == names


@pytest.mark.parametrize("fault", ["duplicate", "missing", "reordered", "extra"])
def test_claim_arm_inventory_refused_before_lean(fault):
    raw, doc = pair()
    head = f"def Obl.claim : _root_.{NS}.Obl \u2192 Prop\n".encode()
    before, block = raw.split(head, 1)
    arms, after = block.split(b"axiom r_", 1)
    lines = arms.splitlines(keepends=True)
    assert len(lines) == 6 and all(line.startswith(b"  | _root_.") for line in lines)
    if fault == "duplicate":
        lines.insert(1, lines[0])
    elif fault == "missing":
        del lines[0]
    elif fault == "reordered":
        lines[0], lines[1] = lines[1], lines[0]
    else:
        lines.append(b"  | .unexpected => True\n")
    changed = before + head + b"".join(lines) + b"axiom r_" + after
    assert changed != raw

    def never_start(*args):
        pytest.fail("Lean started before the claim-arm layout refusal")

    result = checker.check_certificate(changed, encoded(changed, doc), lean="unused", execute=never_start, spec=SPEC)
    assert (result["verdict"], result["reason_code"]) == ("refused", "G6_E_CERTIFICATE_LAYOUT"), result
    assert result["issued"] is False
