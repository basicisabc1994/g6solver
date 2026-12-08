"""Write ``Certificate.lean`` from a generation spec: every byte except the model-written proof regions is generated.

The spec is a JSON-able dict (``namespace``, ``obligations``, ``world``, ``receipts``, ``helpers``, ``models``,
``evidence``, ``open``, ``policy``, ``tier``) assembled by G6 from the contract and inventory, never by a model. The
checker regenerates the source from the same spec and the submitted regions and compares bytes.
"""
from __future__ import annotations

import re
import secrets
from pathlib import Path
from typing import Any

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
        raise ValueError(f"generation spec refused: {what}")


def _line(text: Any, what: str) -> str:
    _check(isinstance(text, str) and bool(text) and "\n" not in text and "\r" not in text
           and "G6_CERT" not in text, f"{what} must be one line without marker text")
    return text


def _arms(names: list[str], bodies: list[str]) -> list[str]:
    width = max(map(len, names))
    return [f"  | .{name.ljust(width)} => {body}" for name, body in zip(names, bodies)]


def generate(spec: dict[str, Any], nonce: str) -> bytes:
    """The complete canonical source bytes for ``spec`` with trailer ``nonce``; ``ValueError`` for an unsafe spec."""
    _check(isinstance(nonce, str) and _NONCE.fullmatch(nonce) is not None, "nonce")
    ns = spec["namespace"]
    _check(isinstance(ns, str) and all(_IDENT.fullmatch(p) for p in ns.split(".")), "namespace")
    names = [o["name"] for o in spec["obligations"]]
    _check(bool(names) and all(isinstance(n, str) and _IDENT.fullmatch(n) for n in names)
           and len(set(names)) == len(names), "obligation names")
    claims = [_line(o["claim"], f"claim of {o['name']}") for o in spec["obligations"]]
    evidence, opened = spec["evidence"], spec["open"]
    proved = [e["obligation"] for e in evidence]
    _check(sorted(proved + list(opened)) == sorted(names) and len(set(proved)) == len(proved),
           "evidence and open rows must partition the obligations")
    _check(all(e["strength"] in STRENGTHS for e in evidence) and all(r in REASONS for r in opened.values()),
           "strengths and reasons")
    tier = spec["tier"]
    _check(type(tier) is int and 0 <= tier <= 3, "tier")
    lines = [f"namespace {ns}", "open G6.Cert", "inductive Obl where", "  | " + " | ".join(names),
             "  deriving DecidableEq, Repr"]
    lines += [_line(w, "world line") for w in spec["world"]]
    lines += ["def Obl.claim : Obl → Prop", *_arms(names, claims)]
    for receipt in spec["receipts"]:
        _check(_ALIAS.fullmatch(receipt["alias"]) is not None and receipt["leaf"] in STRENGTHS[:5], "receipt alias")
        lines.append(f"axiom {receipt['alias']} : Receipt .{receipt['leaf']} "
                     f"({_line(receipt['proposition'], 'receipt proposition')})")
    lines += [_line(h, "helper line") for h in spec["helpers"]]
    for model in spec["models"]:
        proof = model["proof"]
        _check(isinstance(model["name"], str) and _IDENT.fullmatch(model["name"]) is not None, "model name")
        _check(isinstance(proof, str) and proof.endswith("\n") and proof.strip() != "" and "G6_CERT" not in proof
               and "\r" not in proof, f"region of {model['name']}")
        marker = f"{ns}.{model['name']}"
        lines += [f"theorem {model['name']} : {_line(model['type'], 'model type')} :=",
                  f"-- G6_CERT_MODEL_BEGIN {marker}", proof[:-1], f"-- G6_CERT_MODEL_END {marker}"]
    for item in evidence:
        term = item["term"]
        _line(term.removeprefix("\n  "), "evidence term")
        separator = "" if term.startswith("\n  ") else " "
        lines.append(f"theorem ev_{item['obligation']} : Ev .{item['strength']} (Obl.claim .{item['obligation']}) :="
                     f"{separator}{term}")
    strength = {e["obligation"]: e["strength"] for e in evidence}
    bodies = [f".discharged .{strength[n]} ev_{n}" if n in strength else f".notEstablished .{opened[n]}"
              for n in names]
    lines += ["", "def certificate : (o : Obl) → Status o.claim", *_arms(names, bodies)]
    lines += [_line(p, "policy line") for p in spec["policy"]]
    lines += [f"end {ns}", ""]
    declarations = [f"{ns}.ev_{e['obligation']}" for e in evidence] + [f"{ns}.certificate", f"{ns}.tier{tier}_ok"]
    lines += [f"-- G6_CERT_AXIOMS_BEGIN {nonce}", f'#print "G6_CERT_CHECK_{nonce}_BEGIN"', "#version",
              *[f"#print axioms _root_.{d}" for d in declarations],
              f'#print "G6_CERT_CHECK_{nonce}_END"', f"-- G6_CERT_AXIOMS_END {nonce}"]
    return PRELUDE.read_bytes() + b"\n" + ("\n".join(lines) + "\n").encode("utf-8")


__all__ = ["fresh_nonce", "generate"]
