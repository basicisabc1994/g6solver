"""Check a completion certificate (``Certificate.lean`` plus ``certificate.json``) against its format.

Phase 1 of the certificate kernel. The checker refuses byte faults before parsing, validates the closed JSON schema
(every required digest is mandatory), recomputes every digest derivable from the pair, compares the fixed generated
layout, screens the model-written regions, then runs Lean 4.32.0 (``G6_LEAN``, otherwise PATH) and reads the
per-declaration axiom replies on their exact trailer lines. A native-evaluation axiom's proposition digest is derived
here from Lean's own printing of its type. The G6 generation spec is mandatory. ``accepted`` means structurally
accepted under the pair's stated receipt bindings; nothing is issued until the minter and the independent replay
exist (later phases).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Any, Callable

from g6.completion_certificate import LEAN_VERSION, SCHEMA, generator
from g6.completion_certificate.canonical import canonical_json as _canonical
from g6.completion_certificate.canonical import strict_utf8
from g6.completion_certificate.model_term import one_model_term
from g6.lean import runner
from g6.lean.envelope import (ELABORATION_FAILED, IMPORT_REFUSED, INPUT_TOO_LARGE, NONSTANDARD_AXIOM,
                              OUTPUT_UNRECOGNISED, RUN_FAILED, SORRY, STANDARD_AXIOMS, VERSION_MISMATCH, Refusal)
from g6.lean.lean_output import FILE_NAME, parse_axioms, parse_messages, parse_version, parse_version_flag
from g6.lean.screen import screen

PRELUDE = Path(__file__).parent / "lean" / "Prelude.lean"
MAX_LINES = 20_000
LEAN_VERSION_MISMATCH = VERSION_MISMATCH
_C = "G6_E_CERTIFICATE_"
BOM, CRLF, MALFORMED, DIGEST, LAYOUT = _C + "BOM", _C + "CRLF", _C + "MALFORMED", _C + "DIGEST", _C + "LAYOUT"
BINDING, STRENGTH, DISAGREEMENT = _C + "BINDING", _C + "STRENGTH", _C + "DISAGREEMENT"
# Exact core names only. Generated native_decide auxiliaries are not core axioms,
# even when a component of their name starts with _native.
NATIVE_AXIOMS = frozenset({"Lean.ofReduceBool", "Lean.trustCompiler"})

STRENGTHS = ("assumed", "opinion", "judged", "tested", "bounded-checked", "proved")
RANK = {name: rank for rank, name in enumerate(STRENGTHS)}
LEAN_STRENGTH = {"assumed": "assumed", "opinion": "opinion", "judged": "judged", "tested": "tested",
                 "bounded": "bounded-checked", "proved": "proved"}
REASONS = ("noCheck", "checkNotRun", "insensitive", "outsideView", "unconfirmed", "contested", "unmeasured",
           "outOfRange")
STATES = ("verified", "qualified-draft", "blocked-escalated")
TABLE = ("known_discharged", "known_unknowns", "unknown_unknowns", "tier", "completion_state")
_KEYS = {
    "top": {"schema", "contract", "artifact", "catalogue", "checker", "known_discharged", "known_unknowns",
            "unknown_unknowns", "tier", "second_checker", "completion_state"},
    "checker": {"lean_version", "lean_sha256", "prelude_sha256", "certificate_sha256", "generator_sha256",
                "minter_sha256", "replay_sha256"},
    "row": {"obligation", "class", "claim_text", "claim_sha256", "strength", "evidence", "minter_version",
            "sensitivity"},
    "open": {"obligation", "class", "claim_text", "reason", "next_action"},
    "assumption": {"axiom", "receipt_id", "strength", "claim_sha256", "basis", "minter_version", "checker", "subject"},
    "unknowns": {"escape_rate", "novelty_rate", "capture_recapture", "distance"},
}
_IDENT = r"[A-Za-z][A-Za-z0-9_]*"
_HEADER = re.compile(r"\A(?:@\[[^\]\n]*\]\s*)*(?:(?:private|protected|noncomputable|unsafe|partial|nonrec)\s+)*"
                     r"axiom\s+(\S+?)(?:\.\{[^}]*\})?\s+:\s", re.DOTALL)
Execute = Callable[[str, list[str], "str | None"], "tuple[int, str]"]


class _Refused(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code, self.detail = code, detail


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def type_text(printed: str) -> str:
    """Collapse each whitespace run outside double-quoted string literals to one space and trim both ends. String
    literal bytes, escapes included, are kept exactly, so distinct strings keep distinct digests."""
    out, i, pending = [], 0, False
    while i < len(printed):
        char = printed[i]
        if char.isspace():
            pending, i = True, i + 1
            continue
        if pending and out:
            out.append(" ")
        pending = False
        # A quote character is a Char literal, not the start of a String. A prime
        # in an identifier (x') is not a Char literal either.
        literal = re.match(r"'(?:\\(?:u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|[^\n])|[^'\\\n])'", printed[i:])
        if literal:
            out.append(literal.group())
            i += literal.end()
            continue
        if char != '"':
            out.append(char)
            i += 1
            continue
        j = i + 1
        while j < len(printed) and printed[j] != '"':
            j += 2 if printed[j] == "\\" else 1
        if j >= len(printed):
            raise ValueError("unclosed string in Lean's printed type")
        out.append(printed[i:j + 1])
        i = j + 1
    return "".join(out)


def axiom_type(answer: str, name: str) -> str | None:
    """The canonical type text in a ``#print`` answer for axiom ``name``; one parser for every header shape
    (attributes, modifiers such as ``private``, universe parameters), or ``None`` when it is not that axiom."""
    match = _HEADER.match(answer or "")
    if not match or match.group(1) != name:
        return None
    try:
        return type_text(answer[match.end():]) or None
    except ValueError:
        return None


def _native(axiom: str) -> bool:
    return axiom in NATIVE_AXIOMS


def _digest(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _text(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError:
        return False
    return True


def _name(value: Any, *, qualified: bool = False) -> bool:
    pattern = rf"{_IDENT}(?:\.{_IDENT})*" if qualified else _IDENT
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def _integer(value: Any, low: int = 0, high: int | None = None) -> bool:
    return type(value) is int and value >= low and (high is None or value <= high)


def _number(value: Any, *, probability: bool = False) -> bool:
    return (type(value) in (int, float) and value >= 0 and
            (type(value) is int or math.isfinite(value)) and (not probability or value <= 1))


def _strings(value: Any, *, sorted_unique: bool = False) -> bool:
    return (isinstance(value, list) and all(map(_text, value)) and
            (not sorted_unique or value == sorted(set(value))))


def _need(ok: bool, code: str, detail: str) -> None:
    if not ok:
        raise _Refused(code, detail)


def _closed(value: Any, keys: set[str], where: str) -> None:
    _need(isinstance(value, dict) and set(value) == keys, MALFORMED, f"{where} must have exactly {sorted(keys)}")


def _load(raw: bytes) -> dict[str, Any]:
    _need(isinstance(raw, bytes), MALFORMED, "certificate.json must be bytes")
    _need(not raw.startswith(b"\xef\xbb\xbf"), BOM, "certificate.json begins with a byte order mark")
    _need(b"\r" not in raw, CRLF, "certificate.json contains CR bytes")

    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        _need(len({k for k, _ in items}) == len(items), MALFORMED, "certificate.json repeats a key")
        return dict(items)

    def constant(name: str) -> Any:
        raise _Refused(MALFORMED, f"certificate.json contains {name}")

    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant)
        strict_utf8(value)
        canonical = _canonical(value)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise _Refused(MALFORMED, f"certificate.json is not strict canonical JSON: {exc}"[:300]) from None
    _need(canonical == raw, MALFORMED, "certificate.json is not in canonical bytes")
    return value


def _schema(doc: dict[str, Any]) -> None:
    """The closed schema, with every required digest mandatory (a null or missing digest is malformed)."""
    _closed(doc, _KEYS["top"], "the certificate")
    _need(doc["schema"] == SCHEMA, MALFORMED, "unknown schema")
    _need(_digest(doc["contract"]), MALFORMED, "contract digest")
    _closed(doc["artifact"], {"base", "patch"}, "artifact")
    _need(all(_digest(v) for v in doc["artifact"].values()), MALFORMED, "artifact digests")
    _closed(doc["catalogue"], {"version", "inventory_receipt_ids"}, "catalogue")
    ids = doc["catalogue"]["inventory_receipt_ids"]
    _need(_digest(doc["catalogue"]["version"]) and isinstance(ids, list) and all(map(_digest, ids))
          and ids == sorted(set(ids)), MALFORMED, "catalogue digests")
    _closed(doc["checker"], _KEYS["checker"], "checker")
    _need(doc["checker"]["lean_version"] == LEAN_VERSION, MALFORMED, "checker.lean_version must be 4.32.0")
    _need(all(_digest(v) for k, v in doc["checker"].items() if k != "lean_version"), MALFORMED, "checker digests")
    _need(isinstance(doc["known_discharged"], list), MALFORMED, "known_discharged must be a list")
    for row in doc["known_discharged"]:
        _closed(row, _KEYS["row"], "a discharged row")
        _need(_name(row["obligation"]), MALFORMED, "discharged obligation name")
        _need(_digest(row["claim_sha256"]), MALFORMED, f"{row['obligation']}: claim_sha256 is required")
        _need(_text(row["strength"]) and row["strength"] in RANK and _text(row["claim_text"])
              and _text(row["minter_version"]) and _class(row["class"]), MALFORMED,
              f"{row['obligation']}: strength, class, claim text or minter version")
        _closed(row["evidence"], {"receipt_ids", "lean_declaration"}, "evidence")
        receipts = row["evidence"]["receipt_ids"]
        _need(isinstance(receipts, list) and all(map(_digest, receipts)) and receipts == sorted(set(receipts))
              and _name(row["evidence"]["lean_declaration"], qualified=True), MALFORMED,
              f"{row['obligation']}: evidence")
        sens = row["sensitivity"]
        if sens != "not run":
            _closed(sens, {"killed", "total", "surviving_mutants"}, "sensitivity")
            k, n, alive = sens["killed"], sens["total"], sens["surviving_mutants"]
            _need(all(type(x) is int for x in (k, n)) and 0 <= k <= n and isinstance(alive, list)
                  and _strings(alive, sorted_unique=True) and len(alive) == n - k and k >= 1, MALFORMED,
                  f"{row['obligation']}: sensitivity")
    unknowns = doc["known_unknowns"]
    _closed(unknowns, {"not_established", "assumptions", "standing"}, "known_unknowns")
    _need(isinstance(unknowns["not_established"], list) and isinstance(unknowns["assumptions"], list),
          MALFORMED, "not_established and assumptions must be lists")
    for row in unknowns["not_established"]:
        _closed(row, _KEYS["open"], "an open row")
        _need(_name(row["obligation"]) and _class(row["class"]) and _text(row["claim_text"])
              and row["reason"] in REASONS and _text(row["next_action"]), MALFORMED, "open row fields")
    _need(isinstance(unknowns["standing"], list) and all(map(_text, unknowns["standing"])), MALFORMED, "standing")
    for item in unknowns["assumptions"]:
        _closed(item, _KEYS["assumption"], "an assumption")
        name, receipt = item["axiom"], item["receipt_id"]
        _need(all(_text(item[k]) for k in ("axiom", "basis", "checker", "subject"))
              and _text(item["strength"]) and item["strength"] in RANK,
              MALFORMED, f"{name}: assumption text fields")
        if name in STANDARD_AXIOMS:
            _need(receipt is None and item["claim_sha256"] is None and item["minter_version"] is None
                  and item["strength"] == "proved", MALFORMED, f"{name}: a standard axiom has no receipt or digest")
        elif receipt is None:   # native evaluation: its proposition digest is still required
            _need(item["minter_version"] is None and _digest(item["claim_sha256"])
                  and item["strength"] == "bounded-checked", MALFORMED, f"{name}: native assumption fields")
            _need(_native(name), NONSTANDARD_AXIOM, f"{name}: not an allowlisted core axiom or a receipt")
        else:
            _need(_digest(receipt) and _digest(item["claim_sha256"]) and _text(item["minter_version"])
                  and item["strength"] != "proved", MALFORMED, f"{name}: minted assumption fields")
    names = [a["axiom"] for a in unknowns["assumptions"]]
    _need(names == sorted(set(names)), MALFORMED, "assumption axioms must be unique and sorted")
    _closed(doc["unknown_unknowns"], _KEYS["unknowns"], "unknown_unknowns")
    _measurements(doc["unknown_unknowns"])
    _closed(doc["tier"], {"reached", "why_not_next"}, "tier")
    _need(type(doc["tier"]["reached"]) is int and 0 <= doc["tier"]["reached"] <= 3
          and _text(doc["tier"]["why_not_next"]), MALFORMED, "tier")
    _closed(doc["second_checker"], {"replay_result_digest", "equal"}, "second_checker")
    _need(_digest(doc["second_checker"]["replay_result_digest"]) and type(doc["second_checker"]["equal"]) is bool,
          MALFORMED, "second_checker")
    _need(doc["completion_state"] in STATES, MALFORMED, "completion_state")


def _class(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"C([1-9]|1[01])", value) is not None


def _measurements(unknowns: dict[str, Any]) -> None:
    escape = unknowns["escape_rate"]
    if escape != "unmeasured":
        _closed(escape, {"k", "n", "alpha", "upper_bound", "tier", "task_class", "measured_on", "record_digest"},
                "escape_rate")
        _need(_integer(escape["n"], 1) and _integer(escape["k"], 0, escape["n"])
              and _number(escape["alpha"], probability=True) and 0 < escape["alpha"] < 1
              and _number(escape["upper_bound"], probability=True) and _integer(escape["tier"], 0, 3)
              and _text(escape["task_class"]) and _digest(escape["record_digest"]), MALFORMED, "escape_rate fields")
        stamp = escape["measured_on"]
        _need(isinstance(stamp, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", stamp) is not None,
              MALFORMED, "escape_rate.measured_on")
        try:
            date.fromisoformat(stamp)
        except ValueError:
            raise _Refused(MALFORMED, "escape_rate.measured_on is not a date") from None
    novelty = unknowns["novelty_rate"]
    if novelty != "unmeasured":
        _closed(novelty, {"outside", "window", "upper_bound", "record_digest"}, "novelty_rate")
        _need(_integer(novelty["window"], 1) and _integer(novelty["outside"], 0, novelty["window"])
              and _number(novelty["upper_bound"], probability=True) and _digest(novelty["record_digest"]),
              MALFORMED, "novelty_rate fields")
    capture = unknowns["capture_recapture"]
    if capture != "not run":
        _closed(capture, {"n1", "n2", "overlap", "estimate", "se", "unseen"}, "capture_recapture")
        _need(_integer(capture["n1"]) and _integer(capture["n2"])
              and _integer(capture["overlap"], 0, min(capture["n1"], capture["n2"]))
              and all(_number(capture[k]) for k in ("estimate", "se", "unseen")),
              MALFORMED, "capture_recapture fields")
    distance = unknowns["distance"]
    _closed(distance, {"in_range", "out_of_range_features", "similar_measured_tasks"}, "distance")
    _need(type(distance["in_range"]) is bool and _strings(distance["out_of_range_features"], sorted_unique=True)
          and _integer(distance["similar_measured_tasks"])
          and distance["in_range"] == (not distance["out_of_range_features"]), MALFORMED, "distance fields")


def _source(raw: bytes) -> str:
    _need(isinstance(raw, bytes), MALFORMED, "Certificate.lean must be bytes")
    _need(not raw.startswith(b"\xef\xbb\xbf"), BOM, "Certificate.lean begins with a byte order mark")
    _need(b"\r" not in raw, CRLF, "Certificate.lean contains CR bytes")
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        raise _Refused(MALFORMED, "Certificate.lean is not strict UTF-8") from None
    _need(text.endswith("\n") and not text.endswith("\n\n"), MALFORMED, "Lean source must end in exactly one LF")
    _need(text.count("\n") <= MAX_LINES, INPUT_TOO_LARGE, f"the source passes the {MAX_LINES}-line limit")
    return text


class _Layout:
    """The generated parts of the source, read and compared with the JSON before Lean runs."""

    def __init__(self, text: str, doc: dict[str, Any]) -> None:
        prelude = PRELUDE.read_text(encoding="utf-8")
        _need(text.startswith(prelude), LAYOUT, "the source does not begin with the exact prelude")
        body = text[len(prelude):]
        _need(not re.search(r"^\s*import\b", body, re.M), IMPORT_REFUSED, "the generated source imports a module")
        match = re.match(rf"\n*namespace ({_IDENT}(?:\.{_IDENT})*)\n", body)
        _need(match is not None, LAYOUT, "no generated namespace after the prelude")
        self.ns = match.group(1)
        found = re.search(r"^inductive Obl where\n((?:  \|[^\n]*\n)+)  deriving ", body, re.M)
        _need(found is not None, LAYOUT, "no generated Obl inventory")
        self.obligations = [c.strip().removeprefix(".") for c in found.group(1).replace("\n", "").split("|")[1:]]
        _need(all(re.fullmatch(_IDENT, o) for o in self.obligations) and len(set(self.obligations)) ==
              len(self.obligations), LAYOUT, "Obl constructors")
        claims = self._arms(body, "def Obl.claim : Obl → Prop\n", r"\.(\w+)\s+=> (.*)")
        _need([name for name, _ in claims] == self.obligations, LAYOUT,
              "Obl.claim must have one explicit branch per obligation in inventory order")
        self.claims = dict(claims)
        self.receipts = {m.group(1): (m.group(2), m.group(3)) for m in
                         re.finditer(r"^axiom (r_[A-Za-z0-9_]+) : Receipt \.(\w+) \((.*)\)$", body, re.M)}
        self.declared = {f"{self.ns}.{n}" for n in re.findall(r"^(?:private )?axiom (\S+?)(?:\.\{[^}]*\})? :", body,
                                                              re.M)}
        self.body = body
        self.regions = self._regions(text)
        self.trailer_lines = self._trailer(text, doc)

    @staticmethod
    def _arms(body: str, head: str, arm: str) -> list[tuple[str, str]]:
        _need(head in body, LAYOUT, f"missing generated {head.strip()}")
        rows = []
        for line in body.split(head, 1)[1].split("\n"):
            if not line.startswith("  |"):
                break
            match = re.fullmatch(r"  \| " + arm, line)
            _need(match is not None, LAYOUT, f"not an explicit inventory branch: {line.strip()}")
            rows.append(match.groups())
        return rows

    def _regions(self, text: str) -> list[str]:
        lines, regions, i = text.split("\n"), [], 0
        trailer = text.rfind("\n-- G6_CERT_AXIOMS_BEGIN ")
        last = text[:trailer].count("\n") + 1 if trailer >= 0 else len(lines)
        while i < last:
            line = lines[i]
            if "G6_CERT_" not in line:
                i += 1
                continue
            begin = re.fullmatch(r"-- G6_CERT_MODEL_BEGIN (\S+)", line)
            header = re.match(rf"(?:private )?theorem ({_IDENT})\b.* :=$", lines[i - 1]) if i else None
            _need(begin is not None and header is not None and begin.group(1) == f"{self.ns}.{header.group(1)}",
                  LAYOUT, f"line {i + 1}: marker text outside a generated region header")
            end = next((j for j in range(i + 1, last) if "G6_CERT_" in lines[j]), None)
            _need(end is not None and lines[end] == f"-- G6_CERT_MODEL_END {begin.group(1)}" and end > i + 1,
                  LAYOUT, f"line {i + 1}: unmatched or empty model region {begin.group(1)}")
            regions.append("\n".join(lines[i + 1:end]) + "\n")
            i = end + 1
        return regions

    def _trailer(self, text: str, doc: dict[str, Any]) -> list[str]:
        match = re.search(r"\nend " + re.escape(self.ns) + r"\n\n-- G6_CERT_AXIOMS_BEGIN ([0-9a-f]{32})\n", text)
        _need(match is not None, LAYOUT, "no generated namespace end and axiom trailer")
        nonce = match.group(1)
        declarations = [row["evidence"]["lean_declaration"] for row in doc["known_discharged"]]
        declarations += [f"{self.ns}.certificate", f"{self.ns}.tier{doc['tier']['reached']}_ok"]
        lines = [f"-- G6_CERT_AXIOMS_BEGIN {nonce}", f'#print "G6_CERT_CHECK_{nonce}_BEGIN"', "#version"]
        lines += [f"#print axioms _root_.{d}" for d in declarations]
        lines += [f'#print "G6_CERT_CHECK_{nonce}_END"', f"-- G6_CERT_AXIOMS_END {nonce}"]
        _need(text[match.start() + len(f"\nend {self.ns}\n\n"):] == "\n".join(lines) + "\n", LAYOUT,
              "the axiom trailer differs from the one generated for these rows and this tier")
        self.nonce, self.declarations = nonce, declarations
        return lines


def _derived_digests(raw: bytes, doc: dict[str, Any], layout: _Layout) -> None:
    _need(doc["checker"]["certificate_sha256"] == _sha(raw), DIGEST, "certificate_sha256")
    _need(doc["checker"]["prelude_sha256"] == _sha(PRELUDE.read_bytes()), DIGEST, "prelude_sha256")
    for row in doc["known_discharged"] + doc["known_unknowns"]["not_established"]:
        _need(row["obligation"] in layout.claims, DISAGREEMENT, f"{row['obligation']} is not in the inventory")
    for row in doc["known_discharged"]:
        _need(row["claim_sha256"] == _sha(layout.claims[row["obligation"]].encode("utf-8")), DIGEST,
              f"{row['obligation']}: claim_sha256")
    for item in doc["known_unknowns"]["assumptions"]:
        if item["receipt_id"] is None:
            continue
        alias = item["axiom"].removeprefix(layout.ns + ".")
        _need(alias in layout.receipts and item["axiom"] == f"{layout.ns}.{alias}", BINDING,
              f"{item['axiom']}: no receipt axiom declares it")
        leaf, proposition = layout.receipts[alias]
        _need(LEAN_STRENGTH.get(leaf) == item["strength"], BINDING, f"{item['axiom']}: leaf strength")
        _need(item["claim_sha256"] == _sha(proposition.encode("utf-8")), DIGEST, f"{item['axiom']}: claim_sha256")
    table = _canonical({key: doc[key] for key in TABLE})
    _need(doc["second_checker"]["replay_result_digest"] == _sha(table), DIGEST, "replay_result_digest")
    _need(doc["second_checker"]["equal"] is True, DISAGREEMENT, "the second checker did not agree")


def _default_execute(lean: str, arguments: list[str], file_text: str | None) -> tuple[int, str]:
    return runner.run(lean, arguments, file_text=file_text, seconds=180.0, memory_mb=runner.DEFAULT_MEMORY_MB,
                      cap=runner.MAX_OUTPUT_BYTES, record={})


def _lean(lean: str | None, execute: Execute) -> tuple[str, str]:
    program = lean or runner.find_lean()
    code, output = execute(program, ["--version"], None)
    found = parse_version_flag(output) if code == 0 else None
    _need(found is not None and found["version"] == LEAN_VERSION, LEAN_VERSION_MISMATCH,
          f"Lean {found['version'] if found else 'of unknown version'} is not the pinned {LEAN_VERSION}; "
          "no certificate is issued with it")
    try:
        digest = _sha(Path(program).read_bytes())
    except OSError:
        digest = ""
    return program, digest


def _answers(program: str, text: str, execute: Execute) -> dict[int, list[str]]:
    code, output = execute(program, ["--json", FILE_NAME], text)
    messages, other = parse_messages(output)
    errors = [f"line {m['line']}: {m['text']}" for m in messages if m["severity"] == "error"]
    _need(code == 0 and not errors, ELABORATION_FAILED, "; ".join(errors)[:800] or f"Lean exited {code}")
    _need(not other, OUTPUT_UNRECOGNISED, "Lean printed output that is not one of its messages")
    found: dict[int, list[str]] = {}
    trailer = text.find("\n-- G6_CERT_AXIOMS_BEGIN ")
    first_reserved = text[:trailer].count("\n") + 2 if trailer >= 0 else text.count("\n") + 1
    for message in messages:
        _need(message["file"] == FILE_NAME and type(message["line"]) is int
              and 1 <= message["line"] <= text.count("\n"), OUTPUT_UNRECOGNISED,
              "Lean reported a message for another file or outside the checked source")
        _need(_text(message["text"]), OUTPUT_UNRECOGNISED, "Lean reported an empty or non-UTF-8 message")
        _need(message["line"] < first_reserved or message["severity"] == "information", OUTPUT_UNRECOGNISED,
              "Lean reported something other than an answer on a reserved trailer or probe line")
        if message["severity"] == "information":
            found.setdefault(message["line"], []).append(message["text"])
    return found


def _one(answers: dict[int, list[str]], line: int, what: str) -> str:
    replies = answers.get(line, [])
    _need(len(replies) == 1, OUTPUT_UNRECOGNISED, f"{what}: expected one answer on line {line}, got {len(replies)}")
    return replies[0]


def _dependencies(text: str, layout: _Layout, answers: dict[int, list[str]]) -> dict[str, list[str]]:
    start = text.count("\n") - len(layout.trailer_lines) + 1   # the 1-based line of the first trailer line
    nonce = layout.nonce
    expected = set(range(start + 1, start + 4 + len(layout.declarations)))
    _need(set(answers) == expected, OUTPUT_UNRECOGNISED, "Lean's reply positions differ from the generated commands")
    _need(_one(answers, start + 1, "begin print").strip() == f"G6_CERT_CHECK_{nonce}_BEGIN", OUTPUT_UNRECOGNISED,
          "begin nonce reply")
    version = parse_version(_one(answers, start + 2, "#version"))
    _need(version is not None and version[0] == LEAN_VERSION, LEAN_VERSION_MISMATCH, "#version reply")
    deps = {}
    for offset, name in enumerate(layout.declarations, start + 3):
        axioms = parse_axioms(_one(answers, offset, name))
        _need(axioms is not None and answers[offset][0].startswith(f"'{name}' "), OUTPUT_UNRECOGNISED,
              f"{name}: unreadable axiom reply")
        deps[name] = sorted(set(axioms))
    _need(_one(answers, start + 3 + len(layout.declarations), "end print").strip() == f"G6_CERT_CHECK_{nonce}_END",
          OUTPUT_UNRECOGNISED, "end nonce reply")
    return deps


def _statuses(doc: dict[str, Any], layout: _Layout) -> None:
    arms = _Layout._arms(layout.body, "def certificate : (o : Obl) → Status o.claim\n", r"\.(\w+)\s+=> (.*)")
    _need([a for a, _ in arms] == layout.obligations, LAYOUT,
          "the certificate needs one explicit branch per obligation, in inventory order")
    discharged, open_rows = [], []
    for obligation, body in arms:
        done = re.fullmatch(r"\.discharged \.(\w+) (ev_\w+)", body)
        gap = re.fullmatch(r"\.notEstablished \.(\w+)", body)
        _need(done is not None or gap is not None, LAYOUT, f"{obligation}: not a generated status branch")
        if done:
            discharged.append((obligation, LEAN_STRENGTH.get(done.group(1)), f"{layout.ns}.{done.group(2)}"))
        else:
            open_rows.append((obligation, gap.group(1)))
    _need(discharged == [(r["obligation"], r["strength"], r["evidence"]["lean_declaration"])
                         for r in doc["known_discharged"]], DISAGREEMENT, "discharged rows differ from checked branches")
    _need(open_rows == [(r["obligation"], r["reason"]) for r in doc["known_unknowns"]["not_established"]],
          DISAGREEMENT, "open rows differ from checked branches")


def _ceilings(doc: dict[str, Any], layout: _Layout, deps: dict[str, list[str]], receipts: set[str]) -> set[str]:
    assumptions = {a["axiom"]: a for a in doc["known_unknowns"]["assumptions"]}
    for name, axioms in deps.items():
        _need("sorryAx" not in axioms, SORRY, f"{name} depends on sorryAx")
        for axiom in axioms:
            item = assumptions.get(axiom)
            allowed = axiom in STANDARD_AXIOMS or (item is not None and (
                (item["receipt_id"] is not None and axiom in receipts) or _native(axiom)))
            _need(allowed, NONSTANDARD_AXIOM, f"{name} depends on {axiom}, which no binding backs")
    for row in doc["known_discharged"]:
        name = row["evidence"]["lean_declaration"]
        used = [assumptions[a] for a in deps[name] if a in assumptions]
        native = [a for a in deps[name] if _native(a)]
        ceiling = min([RANK["proved"]] + [RANK[a["strength"]] for a in used if a["receipt_id"]]
                      + [RANK["bounded-checked"]] * bool(native))
        _need(RANK[row["strength"]] <= ceiling, NONSTANDARD_AXIOM if native else STRENGTH,
              f"{row['obligation']}: claimed {row['strength']} above its dependency ceiling {STRENGTHS[ceiling]}")
        receipts = sorted({a["receipt_id"] for a in used if a["receipt_id"]})
        _need(row["evidence"]["receipt_ids"] == receipts, BINDING, f"{row['obligation']}: receipt ids")
    union = set().union(*deps.values())
    _need(union == set(assumptions), MALFORMED, f"assumptions not in the dependency union: "
                                                f"{sorted(set(assumptions) - union)}")
    _need(layout.declared <= union, MALFORMED, f"unused axiom declarations: {sorted(layout.declared - union)}")
    return {a for a in union if _native(a)}


def _native_digests(program: str, text: str, doc: dict[str, Any], natives: set[str], execute: Execute,
                    layout: _Layout) -> None:
    """Derive each native axiom's proposition digest from Lean's printing of its type at the root."""
    if not natives:
        return
    order = sorted(natives)
    probe = text + "".join(f"set_option pp.fullNames true in\n#print _root_.{a}\n" for a in order)
    answers = _answers(program, probe, execute)
    _dependencies(text, layout, {k: v for k, v in answers.items() if k <= text.count("\n")})
    base = text.count("\n")
    expected = set(range(base + 2, base + 2 * len(order) + 1, 2))
    _need({line for line in answers if line > base} == expected, OUTPUT_UNRECOGNISED,
          "Lean's native-type reply positions differ from the generated probes")
    stated = {a["axiom"]: a["claim_sha256"] for a in doc["known_unknowns"]["assumptions"]}
    for index, axiom in enumerate(order):
        typ = axiom_type(_one(answers, base + 2 * index + 2, axiom), axiom)
        _need(typ is not None, OUTPUT_UNRECOGNISED, f"{axiom}: unreadable type reply")
        _need(stated[axiom] == _sha(typ.encode("utf-8")), DIGEST, f"{axiom}: claim_sha256 differs from Lean's type")


def _state(doc: dict[str, Any]) -> None:
    state = doc["completion_state"]
    _need(state != "blocked-escalated", DISAGREEMENT, "a blocked-escalated certificate is never issued")
    if state == "verified":
        _need(not doc["known_unknowns"]["not_established"] and all(
            RANK[r["strength"]] >= RANK["tested"] for r in doc["known_discharged"]), DISAGREEMENT,
            "verified needs no open rows and no row below tested")


def _generated(text: str, layout: _Layout, spec: dict[str, Any]) -> set[str]:
    """Regenerate the source from G6's spec and the submitted model regions; every other byte must match."""
    _need(isinstance(spec, dict) and isinstance(spec.get("models"), list), LAYOUT, "invalid generation spec models")
    models = spec["models"]
    _need(len(models) == len(layout.regions), LAYOUT, "model regions differ from the generation spec")
    try:
        regenerated = {**spec, "models": [{**m, "proof": r} for m, r in zip(models, layout.regions)]}
        expected = generator.generate(regenerated, layout.nonce)
    except (ValueError, KeyError, TypeError) as exc:
        raise _Refused(LAYOUT, f"the generation spec cannot be regenerated: {exc}"[:300]) from None
    _need(expected == text.encode("utf-8"), LAYOUT, "the source differs from the generator's output")
    return {f"{spec['namespace']}.{r['alias']}" for r in spec["receipts"]}


def check_certificate(lean_source: bytes, certificate_json: bytes, *, lean: str | None = None,
                      execute: Execute | None = None, spec: dict[str, Any] | None = None) -> dict[str, Any]:
    """Check the pair; return ``verdict`` (``accepted`` or ``refused``), ``reason_code`` (empty when accepted),
    ``detail``, the per-declaration ``axioms`` read from Lean, and ``issued`` (always false in phase 1). G6's
    generation ``spec`` is required: the whole layout is compared byte for byte with the generator's output
    before even the Lean version runs. An omitted spec is refused with ``G6_E_CERTIFICATE_LAYOUT``."""
    execute = execute or _default_execute
    result: dict[str, Any] = {"verdict": "refused", "reason_code": "", "detail": "", "axioms": {}, "issued": False,
                              "lean_version": "", "lean_sha256": ""}
    try:
        _need(spec is not None, LAYOUT, "the G6 generation spec is required")
        text = _source(lean_source)
        doc = _load(certificate_json)
        _schema(doc)
        layout = _Layout(text, doc)
        _derived_digests(lean_source, doc, layout)
        for region in layout.regions:
            findings = screen(region)
            _need(not findings, findings[0]["code"] if findings else "", "a model region is refused: "
                  + (findings[0].get("why", "") if findings else ""))
            _need(one_model_term(region), LAYOUT, "a model region is not one term in the closed proof grammar")
        _state(doc)
        _statuses(doc, layout)
        receipts = _generated(text, layout, spec)
        program, result["lean_sha256"] = _lean(lean, execute)
        result["lean_version"] = LEAN_VERSION
        deps = _dependencies(text, layout, _answers(program, text, execute))
        result["axioms"] = deps
        natives = _ceilings(doc, layout, deps, receipts)
        _native_digests(program, text, doc, natives, execute, layout)
    except _Refused as exc:
        return result | {"reason_code": exc.code, "detail": exc.detail}
    except Refusal as exc:
        return result | {"reason_code": exc.code or RUN_FAILED, "detail": exc.reason}
    return result | {"verdict": "accepted"}


__all__ = ["LEAN_VERSION_MISMATCH", "axiom_type", "check_certificate", "type_text"]
