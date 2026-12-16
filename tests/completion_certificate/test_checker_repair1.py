"""Repair 1: closed input grammars, preflight ordering and strict runner replies.

Transcripts here are synthetic; they test recognition, never kernel truth.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from g6.completion_certificate import checker, generator
from g6.lean.lean_output import FILE_NAME, parse_axioms
from tests.completion_certificate.test_generator import NONCE, SPEC

GOLDEN = Path(__file__).parent / "golden/valid"
NS = generator.private_namespace(SPEC)  # LEAD NOTE 4 (certk-p1-fu): the honest private namespace


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("utf-8")


def pair():
    return (GOLDEN / "Certificate.lean").read_bytes(), json.loads((GOLDEN / "certificate.json").read_bytes())


def encoded(raw, doc):
    doc = copy.deepcopy(doc)
    doc["checker"]["certificate_sha256"] = hashlib.sha256(raw).hexdigest()
    doc["second_checker"]["replay_result_digest"] = hashlib.sha256(
        canonical({k: doc[k] for k in checker.TABLE})).hexdigest()
    return canonical(doc)


def message(line, data):
    return {"fileName": FILE_NAME, "pos": {"line": line, "column": 0},
            "endPos": {"line": line, "column": 6}, "severity": "information", "data": data}


def transcript(data):
    # LEAD NOTE 4 (certk-p1-fu): printed `#print axioms` text is no longer evidence. The synthetic reply is the fixed
    # inspector's JSON for the requested namespace: the golden dependencies of every generated declaration.
    golden = (GOLDEN / "expected.json").read_text(encoding="utf-8")
    deps = json.loads(golden.replace(NS, json.loads(data)["namespace"]))["axioms"]
    return {"schema": "g6.inspect/1", "version": "4.32.0", "reason_code": "", "detail": "", "axioms": deps,
            "native_types": {}}


def synthetic(fault=None):
    def execute(lean, arguments, text):
        if arguments == ["--version"]:
            return 0, "Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 1234, Release)"
        if arguments[0] != "--run":
            return 0, ""  # LEAD NOTE 4: the compile stages print nothing; only the inspector replies
        reply = transcript(arguments[2])
        output = fault(reply) if fault else None
        return 0, output if isinstance(output, str) else json.dumps(reply)
    return execute


def check(raw, doc, *, execute=None, spec=SPEC):  # LEAD NOTE 2026-12-09 (certk r3, ruling 1): the spec is mandatory
    return checker.check_certificate(raw, encoded(raw, doc), lean="unused", execute=execute or synthetic(), spec=spec)


def refused(result, code=checker.MALFORMED):
    assert (result["verdict"], result["reason_code"]) == ("refused", code), result


@pytest.mark.parametrize("extra", ["def extra : Nat := 0", "theorem extra : True := by trivial",
                                  "namespace Extra", "#check Nat"])
def test_f1_region_is_one_term_even_with_original_spec(extra):
    raw, doc = pair()
    raw = raw.replace(b"by decide\n-- G6_CERT_MODEL_END", ("by decide\n" + extra +
                      "\n-- G6_CERT_MODEL_END").encode())
    assert check(raw, doc, spec=SPEC)["verdict"] == "refused"


def test_f1_nested_inline_case_headers_are_a_refusal_not_python_recursion():
    raw, doc = pair()
    raw = raw.replace(b"by decide\n-- G6_CERT_MODEL_END",
                      ("by " + "case pos => " * 1200 + "decide\n-- G6_CERT_MODEL_END").encode())
    refused(check(raw, doc), checker.LAYOUT)


@pytest.mark.parametrize("section", ["escape_rate", "novelty_rate", "capture_recapture", "distance"])
def test_f2_unknown_measurement_keys_are_closed(section):
    raw, doc = pair()
    doc["unknown_unknowns"][section]["unexpected"] = True
    refused(check(raw, doc))


@pytest.mark.parametrize("field,value", [("class", "C12"), ("claim_text", 42), ("claim_text", "")])
def test_f2_open_row_fields_are_typed(field, value):
    raw, doc = pair()
    doc["known_unknowns"]["not_established"][0][field] = value
    refused(check(raw, doc))


@pytest.mark.parametrize("where", ["claim", "standing", "key"])
def test_f3_surrogates_are_never_canonical_utf8(where):
    raw, doc = pair()
    if where == "claim":
        doc["known_discharged"][0]["claim_text"] = "\ud800"
    elif where == "standing":
        doc["known_unknowns"]["standing"] = ["\udfff"]
    else:
        doc["unknown_unknowns"]["distance"]["\ud800"] = 0
    refused(check(raw, doc))


@pytest.mark.parametrize("field", ["not_established", "assumptions"])
@pytest.mark.parametrize("value", [None, 42, True, {}, "wrong"])
def test_f4_wrong_containers_are_refusals(field, value):
    raw, doc = pair()
    doc["known_unknowns"][field] = value
    refused(check(raw, doc))


def test_f5_character_quote_does_not_open_a_string():
    printed = r"('\"' = '\"')" + '  ∧\n  ("a  b" = "a  b")'
    expected = r"('\"' = '\"')" + ' ∧ ("a  b" = "a  b")'
    assert checker.axiom_type("axiom A.quote : " + printed, "A.quote") == expected


@pytest.mark.parametrize("mutation", ["missing_branch", "spec_drift"])
def test_f6_no_lean_start_before_layout_refusal(mutation):
    raw, doc = pair()
    if mutation == "missing_branch":
        raw = raw.replace(f"  | _root_.{NS}.Obl.caller_export => _root_.G6.Cert.Status.notEstablished "
                          "_root_.G6.Cert.Reason.noCheck\n".encode(), b"")
        spec = SPEC  # LEAD NOTE 2026-12-09 (certk r3, ruling 1): the spec is mandatory
    else:
        raw = raw.replace(b"def discount", b"def extra : Nat := 0\ndef discount")
        spec = SPEC

    def never_start(*args):
        pytest.fail("Lean started before the layout refusal")

    refused(check(raw, doc, execute=never_start, spec=spec), checker.LAYOUT)


@pytest.mark.parametrize("mutation", ["duplicate_model", "line_comment", "block_comment"])
def test_l1_generator_refuses_model_name_reuse_and_type_comments(mutation):
    spec = copy.deepcopy(SPEC)
    if mutation == "duplicate_model":
        spec["models"].append(copy.deepcopy(spec["models"][0]))
    else:
        spec["models"][0]["type"] += " -- comment" if mutation == "line_comment" else " /- comment -/"
    with pytest.raises(ValueError):
        generator.generate(spec, NONCE)


@pytest.mark.parametrize("fault", ["wrong_file", "extra_trailer_reply", "empty_axiom_element"])
def test_l2_malformed_transcripts_are_refused(fault):
    raw, doc = pair()

    def mutate(reply):  # LEAD NOTE 4: the same faults, on the fixed inspector's JSON reply
        if fault == "wrong_file":
            return json.dumps({**message(1, "a foreign diagnostic"), "fileName": "Different.lean"})
        elif fault == "extra_trailer_reply":
            return json.dumps(reply) + "\n" + json.dumps(message(raw.count(b"\n"), "unexpected trailer reply"))
        else:
            return json.dumps(reply).replace("]", ", ]", 1)

    refused(check(raw, doc, execute=synthetic(mutate)), "G6_E_LEAN_OUTPUT_UNRECOGNISED")


@pytest.mark.parametrize("items", ["propext,", ",propext", "propext,,Quot.sound"])
def test_l2_shared_axiom_parser_refuses_empty_elements(items):
    assert parse_axioms(f"'A.x' depends on axioms: [{items}]") is None


@pytest.mark.parametrize("fault", ["unknown_key", "severity_container", "column_bool", "warning_at_reply",
                                  "wrong_file_type"])
def test_l2_message_envelope_is_closed_and_typed(fault):
    raw, doc = pair()

    def mutate(item):  # LEAD NOTE 4: the same envelope faults, on the fixed inspector's JSON reply
        if fault == "unknown_key":
            item["unexpected"] = True
        elif fault == "severity_container":
            item["reason_code"] = []
        elif fault == "column_bool":
            item["axioms"][next(iter(item["axioms"]))] = True
        elif fault == "warning_at_reply":
            extra = copy.deepcopy(item)
            extra["severity"] = "warning"
            return json.dumps(item) + "\n" + json.dumps(extra)
        else:
            item["schema"] = [item["schema"]]

    refused(check(raw, doc, execute=synthetic(mutate)), "G6_E_LEAN_OUTPUT_UNRECOGNISED")


@pytest.mark.parametrize("name", ["«рropext»", "«unbacked' depends on axioms: [propext»", "«a,b»"])
def test_l2_quoted_axiom_is_preserved_as_one_unknown_name(name):
    assert parse_axioms(f"'A.t' depends on axioms: [{name}]") == [name]
