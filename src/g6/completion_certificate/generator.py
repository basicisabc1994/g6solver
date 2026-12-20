"""Write ``Certificate.lean`` from a generation spec: every byte except the model-written proof regions is generated.

The spec is a JSON-able dict (``namespace``, ``obligations``, ``world``, ``receipts``, ``helpers``, ``models``,
``evidence``, ``open``, ``policy``, ``tier``, ``tier_proof``; optional ``world_predicates`` list and boolean
``native_decide``) assembled by G6
from the contract and inventory, never by a model. The checker regenerates the source from the same spec and the
submitted regions and compares bytes.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from pathlib import Path
from typing import Any

from g6.core.decoder_limits import json_value as _decode_json
from g6.completion_certificate.canonical import canonical_json, strict_utf8
from g6.completion_certificate.spec_lean import expression, fragments, world_predicates
from g6.completion_certificate import spec_lean

PRELUDE = Path(__file__).parent / "lean" / "Prelude.lean"
STRENGTHS = ("assumed", "opinion", "judged", "tested", "bounded", "proved")
REASONS = ("noCheck", "checkNotRun", "insensitive", "outsideView", "unconfirmed", "contested", "unmeasured",
           "outOfRange")
_IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_ALIAS = re.compile(r"r_[A-Za-z0-9_]+")
_NONCE = re.compile(r"[0-9a-f]{32}")


def fresh_nonce() -> str:
    """32 lowercase hexadecimal characters, drawn after all model text is received."""
    return secrets.token_hex(16)


def _check(ok: bool, what: str) -> None:
    if not ok:
        raise ValueError(f"G6_E_CERTIFICATE_MALFORMED: generation spec refused: {what}")


def _line(text: Any, what: str) -> str:
    _check(isinstance(text, str) and bool(text) and "\n" not in text and "\r" not in text
           and "G6_CERT" not in text, f"{what} must be one line without marker text")
    return text


def _arms(names: list[str], bodies: list[str], root: str) -> list[str]:
    width = max(map(len, names))
    return [f"  | {root}.Obl.{name.ljust(width)} => {body}" for name, body in zip(names, bodies)]


def _closed(value: Any, keys: set[str], what: str) -> None:
    _check(isinstance(value, dict) and set(value) == keys, f"{what} keys")


def _spec(spec: Any) -> None:
    """Validate every container before use; every spec object has a closed schema."""
    try:
        # Round-trip first: arbitrary caller objects/cycles must not reach the
        # iterative UTF-8 validator. Both sides use this one serialization.
        strict_utf8(_decode_json(canonical_json(spec)))
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError(f"G6_E_CERTIFICATE_MALFORMED: generation spec is not canonical UTF-8 JSON: {exc}") from None
    _check(isinstance(spec, dict), "spec must be an object")
    # Unsafe fragments always get the layout refusal, including older spec shapes.
    for field in ("world", "helpers", "policy"):
        if isinstance(spec.get(field), list):
            fragments(spec[field], {"Obl", "certificate"},
                      native_helpers=field == "helpers" and spec.get("native_decide") is True)
    _closed({k: v for k, v in spec.items() if k not in {"native_decide", "world_predicates"}},
            {"namespace", "obligations", "world", "receipts", "helpers", "models", "evidence", "open",
             "policy", "tier", "tier_proof"}, "spec")
    _check(type(spec.get("native_decide", False)) is bool, "native_decide must be a boolean")
    for field in ("obligations", "world", "receipts", "helpers", "models", "evidence", "policy"):
        _check(isinstance(spec[field], list), f"{field} must be a list")
    for field, keys in (("obligations", {"name", "claim"}), ("receipts", {"alias", "leaf", "proposition"}),
                        ("models", {"name", "type", "proof"}), ("evidence", {"obligation", "strength", "term"})):
        for item in spec[field]:
            _closed(item, keys, field)
            _check(all(isinstance(value, str) and bool(value) for value in item.values()), f"{field} strings")
    _check(isinstance(spec["open"], dict) and all(isinstance(k, str) and isinstance(v, str)
                                                for k, v in spec["open"].items()), "open rows")
    ns = spec["namespace"]
    _check(isinstance(ns, str) and all(_IDENT.fullmatch(p) for p in ns.split(".")), "namespace")
    names = [o["name"] for o in spec["obligations"]]
    _check(bool(names) and all(isinstance(n, str) and _IDENT.fullmatch(n) for n in names)
           and len(set(names)) == len(names), "obligation names")
    evidence, opened = spec["evidence"], spec["open"]
    proved = [e["obligation"] for e in evidence]
    _check(sorted(proved + list(opened)) == sorted(names) and len(set(proved)) == len(proved),
           "evidence and open rows must partition the obligations")
    _check(all(e["strength"] in STRENGTHS for e in evidence) and all(r in REASONS for r in opened.values()),
           "strengths and reasons")
    tier = spec["tier"]
    _check(type(tier) is int and 0 <= tier <= 3, "tier")
    for receipt in spec["receipts"]:
        _check(_ALIAS.fullmatch(receipt["alias"]) is not None and receipt["leaf"] in STRENGTHS[:5], "receipt alias")
    for model in spec["models"]:
        name = model["name"]
        if name in spec_lean._BASE_NAMES | spec_lean._FORBIDDEN:
            spec_lean._refuse(f"existing model name {name}")
        _check(_IDENT.fullmatch(name) is not None and not name.startswith(("tier", "r_", "ev_")), "model name")
    aliases = [r["alias"] for r in spec["receipts"]]
    _check(len(aliases) == len(set(aliases)), "duplicate receipt alias")
    models = [m["name"] for m in spec["models"]]
    generated = ["Obl", "certificate", f"tier{spec['tier']}_ok", *aliases,
                 *(f"ev_{e['obligation']}" for e in spec["evidence"])]
    _check(not set(models).intersection(generated), "model redeclares a generated name")
    _check(len(models) == len(set(models)), "duplicate model name")
    for model in spec["models"]:
        _check(not any(mark in model["type"] for mark in ("--", "/-", "-/")), "model type comments")

    reserved = {"Obl", "certificate", *models, *(f"ev_{e['obligation']}" for e in spec["evidence"]),
                *(r["alias"] for r in spec["receipts"])}
    for field in ("world", "helpers", "policy"):
        declared = fragments(spec[field], reserved,
                             native_helpers=field == "helpers" and spec.get("native_decide") is True)
        reserved.update(declared)
    world_predicates(spec.get("world_predicates", []), reserved)
    for field, key in (("obligations", "claim"), ("receipts", "proposition"), ("models", "type"),
                       ("evidence", "term")):
        for item in spec[field]:
            expression(item[key])
    expression(_line(spec["tier_proof"], "tier proof"))


def private_namespace(spec: dict[str, Any]) -> str:
    """Content-addressed namespace, independent of the submitted proof regions.

    Regions are model input, not the G6 spec that assigns declaration identities.
    The logical namespace remains bound by the digest, but is never opened.
    """
    identity = {"native_decide": False, "world_predicates": [], **spec,
                "models": [{k: v for k, v in m.items() if k != "proof"} for m in spec["models"]]}
    return "G6Cert.s" + hashlib.sha256(canonical_json(identity)).hexdigest()


def owned_names(spec: dict[str, Any]) -> set[str]:
    """Read declaration headers without trusting fragment validation (also used by the inspector)."""
    names = {m["name"] for m in spec["models"]}
    names.update(p["name"] for p in spec.get("world_predicates", []))
    for field in ("world", "helpers", "policy"):
        for line in spec[field]:
            match = spec_lean._HEADER.fullmatch(line)
            if match:
                names.add(match.group(3))
    return names


def qualify(text: str, spec: dict[str, Any]) -> str:
    """Root-qualify G6-owned references; declaration headers are handled separately."""
    ns = private_namespace(spec)
    prelude = {n: f"_root_.G6.Cert.{n}" for n in ("Receipt", "Ev", "Status", "Strength", "Leaf", "Reason")}
    builtin = {n: f"_root_.{n}" for n in ("Nat", "Int", "String", "Bool", "Eq", "True", "False", "And", "Or")}
    own = {n: f"_root_.{ns}.{n}" for n in owned_names(spec) | {"Obl", "certificate"}
           | {r["alias"] for r in spec["receipts"]}}
    mapping = builtin | prelude | {k: v for k, v in own.items() if k not in builtin | prelude}
    def replace(match: re.Match[str]) -> str:
        name = match.group()
        if name.startswith(('"', "'")):
            return name
        head, _, tail = name.partition(".")
        if head == "G6":
            return "_root_." + name
        return mapping.get(head, head) + ("." + tail if tail else "")
    return re.sub(rf"{spec_lean._LITERAL}|(?<![\w.])[A-Za-z_][A-Za-z0-9_']*(?:\.[A-Za-z_][A-Za-z0-9_']*)*",
                  replace, text)


def native_proposition(evidence: dict[str, Any]) -> dict[str, Any]:
    """Digest components from the fixed inspector's structural native evidence."""
    return {"full_name": evidence["full_name"],
            "type_expr_sha256": hashlib.sha256(evidence["type_expr"].encode("utf-8")).hexdigest(),
            "axioms": evidence["axioms"]}


def native_propositions(evidence: dict[str, Any]) -> bytes:
    """Canonical generator output for the illustrative native evidence sidecar."""
    return canonical_json({name: native_proposition(value) for name, value in evidence.items()})


def _fragment(line: str, spec: dict[str, Any]) -> str:
    match = spec_lean._HEADER.fullmatch(line)
    if match:
        start = match.start(4)
        return line[:start] + qualify(line[start:], spec)
    return qualify(line, spec)


def declarations(spec: dict[str, Any]) -> set[str]:
    """Names owned by validated spec declarations, including helper native owners."""
    names = {"Obl.claim", "certificate", f"tier{spec['tier']}_ok"}
    names.update(m["name"] for m in spec["models"])
    names.update(f"ev_{e['obligation']}" for e in spec["evidence"])
    names.update(owned_names(spec))
    return {f"{private_namespace(spec)}.{name}" for name in names}


def generate(spec: dict[str, Any], nonce: str) -> bytes:
    """The complete canonical source bytes for ``spec`` with trailer ``nonce``; ``ValueError`` for an unsafe spec."""
    _spec(spec)
    _check(isinstance(nonce, str) and _NONCE.fullmatch(nonce) is not None, "nonce")
    ns = private_namespace(spec)
    root = f"_root_.{ns}"
    names = [o["name"] for o in spec["obligations"]]
    claims = [qualify(_line(o["claim"], f"claim of {o['name']}"), spec) for o in spec["obligations"]]
    evidence, opened, tier = spec["evidence"], spec["open"], spec["tier"]
    lines = [f"namespace {ns}", "inductive Obl where", "  | " + " | ".join(names),
             "  deriving _root_.DecidableEq, _root_.Repr"]
    lines += [f"opaque {p['name']} : " + " → ".join([*(qualify(a, spec) for a in p["args"]), "Prop"])
              for p in spec.get("world_predicates", [])]
    lines += [_fragment(_line(w, "world line"), spec) for w in spec["world"]]
    lines += [f"def Obl.claim : {root}.Obl → Prop", *_arms(names, claims, root)]
    for receipt in spec["receipts"]:
        lines.append(f"axiom {receipt['alias']} : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.{receipt['leaf']} "
                     f"({qualify(_line(receipt['proposition'], 'receipt proposition'), spec)})")
    lines += [_fragment(_line(h, "helper line"), spec) for h in spec["helpers"]]
    for model in spec["models"]:
        proof = model["proof"]
        _check(isinstance(proof, str) and proof.endswith("\n") and proof.strip() != "" and "G6_CERT" not in proof
               and "\r" not in proof, f"region of {model['name']}")
        marker = f"{ns}.{model['name']}"
        lines += [f"theorem {model['name']} : {qualify(_line(model['type'], 'model type'), spec)} :=",
                  f"-- G6_CERT_MODEL_BEGIN {marker}", qualify(proof[:-1], spec), f"-- G6_CERT_MODEL_END {marker}"]
    for item in evidence:
        term = item["term"]
        _line(term.removeprefix("\n  "), "evidence term")
        separator = "" if term.startswith("\n  ") else " "
        lines.append(f"theorem ev_{item['obligation']} : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.{item['strength']} "
                     f"({root}.Obl.claim {root}.Obl.{item['obligation']}) :={separator}{qualify(term, spec)}")
    strength = {e["obligation"]: e["strength"] for e in evidence}
    bodies = [f"_root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.{strength[n]} {root}.ev_{n}" if n in strength
              else f"_root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.{opened[n]}"
              for n in names]
    lines += ["", f"def certificate : (o : {root}.Obl) → _root_.G6.Cert.Status ({root}.Obl.claim o)",
              *_arms(names, bodies, root)]
    lines += [_fragment(_line(p, "policy line"), spec) for p in spec["policy"]]
    lines += [f"theorem tier{tier}_ok : ∀ o : {root}.Obl, _root_.Eq ({root}.ok {tier} o) _root_.Bool.true := "
              f"{qualify(spec['tier_proof'], spec)}"]
    lines += [f"end {ns}", ""]
    declarations = [f"{ns}.ev_{e['obligation']}" for e in evidence] + [f"{ns}.certificate", f"{ns}.tier{tier}_ok"]
    lines += [f"-- G6_CERT_AXIOMS_BEGIN {nonce}", f'#print "G6_CERT_CHECK_{nonce}_BEGIN"', "#version",
              *[f"#print axioms _root_.{d}" for d in declarations],
              f'#print "G6_CERT_CHECK_{nonce}_END"', f"-- G6_CERT_AXIOMS_END {nonce}"]
    return PRELUDE.read_bytes() + b"\n" + ("\n".join(lines) + "\n").encode("utf-8")


__all__ = ["fresh_nonce", "generate"]
