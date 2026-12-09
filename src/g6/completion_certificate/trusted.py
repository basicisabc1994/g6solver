"""Data-only bridge to the fixed, out-of-process compiled-environment inspector.

No spec text is interpolated into the trusted program. Expected expressions use
an intentionally small AST; unsupported expressions fail closed as LAYOUT.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from g6.completion_certificate import generator
from g6.completion_certificate.canonical import canonical_json, strict_utf8
from g6.lean import runner
from g6.lean.lean_output import FILE_NAME, parse_messages

PROGRAM = Path(__file__).parent / "lean" / "Inspect.lean"
LAYOUT = "G6_E_CERTIFICATE_LAYOUT"
OUTPUT = "G6_E_LEAN_OUTPUT_UNRECOGNISED"
ELAB = "G6_E_LEAN_ELABORATION_FAILED"
Execute = Callable[[str, list[str], str | None], tuple[int, str]]
_TOKENS = re.compile(r"_root_\.[A-Za-z_][A-Za-z0-9_'.]*|[A-Za-z_][A-Za-z0-9_'.]*|\.[A-Za-z_][A-Za-z0-9_']*|"
                     r"[0-9]+|->|[∀→∧∨≤=+*/<(),:-]")
_OPS = {"→": 1, "->": 1, "∨": 2, "∧": 3, "=": 4, "≤": 4, "<": 4,
        "+": 5, "-": 5, "*": 6, "/": 6}


class _Expression:
    def __init__(self, text: str, spec: dict[str, Any]):
        self.tokens = []
        at = 0
        for match in _TOKENS.finditer(text):
            if text[at:match.start()].strip():
                raise ValueError("unsupported expected expression alphabet")
            self.tokens.append(match.group())
            at = match.end()
        if text[at:].strip():
            raise ValueError("unsupported expected expression tail")
        self.at, self.locals, self.spec = 0, [], spec

    def peek(self):
        return self.tokens[self.at] if self.at < len(self.tokens) else ""

    def pop(self, expected=None):
        token = self.peek()
        if not token or (expected is not None and token != expected):
            raise ValueError("unsupported expected expression structure")
        self.at += 1
        return token

    def expr(self, priority=0):
        if self.peek() == "∀":
            self.pop()
            names = []
            while self.peek() != ":":
                names.append(self.pop())
            self.pop(":")
            typ = self.expr()
            self.pop(",")
            self.locals.extend(names)
            body = self.expr()
            del self.locals[-len(names):]
            for name in reversed(names):
                body = ["forall", name, typ, body]
            left = body
        elif self.peek() == "(":
            self.pop()
            left = self.expr()
            self.pop(")")
        else:
            name = self.pop()
            if name.isdecimal():
                left = ["nat", int(name)]
            elif name in self.locals:
                left = ["var", self.locals[::-1].index(name)]
            elif name == "Prop":
                left = ["prop"]
            elif name.startswith("."):
                left = ["const", f"{generator.private_namespace(self.spec)}.Obl{name}"]
            else:
                qualified = generator.qualify(name, self.spec).removeprefix("_root_.")
                # Unqualified unknown names are resolved only at the root.
                left = ["const", qualified]
        while self.peek() and self.peek() not in (")", ",", ":"):
            token = self.peek()
            if token in _OPS:
                prec = _OPS[token]
                if prec < priority:
                    break
                self.pop()
                right = self.expr(prec if prec == 1 else prec + 1)
                left = ["bin", token, left, right]
            else:
                if 8 < priority:
                    break
                left = ["app", left, self.expr(9)]
        return left


def expected_expression(text: str, spec: dict[str, Any]) -> list:
    parser = _Expression(text, spec)
    result = parser.expr()
    if parser.peek():
        raise ValueError("unconsumed expected expression")
    return result


def request(spec: dict[str, Any]) -> dict[str, Any]:
    return {"namespace": generator.private_namespace(spec), "tier": spec["tier"],
            "names": sorted(generator.owned_names(spec)), "native": spec.get("native_decide", False),
            "native_owners": sorted(generator.declarations(spec)),
            "predicates": spec.get("world_predicates", []),
            "evidence": [{"name": e["obligation"], "strength": e["strength"]} for e in spec["evidence"]],
            "receipts": [{"name": r["alias"], "leaf": r["leaf"],
                          "proposition": expected_expression(r["proposition"], spec)} for r in spec["receipts"]],
            "models": [{"name": m["name"], "type": expected_expression(m["type"], spec)} for m in spec["models"]],
            "claims": [{"name": o["name"], "type": expected_expression(o["claim"], spec)}
                       for o in spec["obligations"]]}


def stages(program: str, text: str, data: str, execute: Execute) -> tuple[int, str]:
    # Compile the submitted module first. The fixed prelude and inspector are
    # written AFTER that process exits; no certificate command can rewrite them.
    for source, target in ((text, "Proof.olean"), (generator.PRELUDE.read_text(encoding="utf-8"), "G6Prelude.olean")):
        code, output = execute(program, ["--json", "-o", target, FILE_NAME], source)
        messages, other = parse_messages(output)
        if other or any(m["file"] != FILE_NAME or not 1 <= m["line"] <= source.count("\n") for m in messages):
            return 1, output
        if any(m["severity"] == "error" for m in messages):
            # The bridge successfully decoded a compiler refusal. Transport
            # success preserves that refusal while nonzero INSPECTOR exits still
            # fail closed below, even if their output resembles a valid reply.
            return 0, canonical_json({"schema": "g6.inspect/1", "version": "4.32.0", "reason_code": ELAB,
                                      "detail": output[:800], "axioms": {}, "native_types": {}}).decode()
        if code:
            return code, output
    return execute(program, ["--run", FILE_NAME, data], PROGRAM.read_text(encoding="utf-8"))


def inspect_environment(program: str, text: str, spec: dict[str, Any], *, execute: Execute | None = None) -> dict:
    """Compile, then inspect with a separate Lean process; also the test-only grammar-bypass entry point.

    This entry point does not issue certificates. Product acceptance always calls
    the grammar and regeneration first, and offers no bypass setting.
    """
    try:
        data = canonical_json(request(spec)).decode()
        if len(data) > 24_000:
            raise ValueError("compiled inspector request exceeds the data limit")
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        return {"reason_code": LAYOUT, "detail": str(exc), "axioms": {}, "native_types": {}}
    if execute is None:
        code, output = runner.run_certificate(program, text, data)
    else:
        code, output = stages(program, text, data, execute)
    try:
        def pairs(items):
            if len({k for k, _ in items}) != len(items):
                raise ValueError("duplicate inspector field")
            return dict(items)
        reply = json.loads(output, object_pairs_hook=pairs)
        strict_utf8(reply)
        if (code != 0 or not isinstance(reply, dict)
                or set(reply) != {"schema", "version", "reason_code", "detail", "axioms", "native_types"}
                or reply["schema"] != "g6.inspect/1" or reply["version"] != "4.32.0"
                or not isinstance(reply["reason_code"], str)
                or reply["reason_code"] not in {"", LAYOUT, ELAB, "G6_E_LEAN_SORRY", "G6_E_LEAN_NONSTANDARD_AXIOM"}
                or not isinstance(reply["detail"], str)
                or not isinstance(reply["axioms"], dict) or not isinstance(reply["native_types"], dict)
                or (reply["reason_code"] and (reply["axioms"] or reply["native_types"]))
                or any(not isinstance(k, str) or not isinstance(v, list)
                       or any(not isinstance(a, str) for a in v) or v != sorted(set(v))
                       for k, v in reply["axioms"].items())
                or any(not isinstance(k, str) or not isinstance(v, dict)
                       or set(v) != {"full_name", "type_expr", "axioms"} or v["full_name"] != k
                       or not isinstance(v["type_expr"], str) or not v["type_expr"]
                       or not isinstance(v["axioms"], list) or any(not isinstance(a, str) for a in v["axioms"])
                       or v["axioms"] != sorted(set(v["axioms"]))
                       for k, v in reply["native_types"].items())):
            raise ValueError("invalid compiled inspector reply")
        return reply
    except (ValueError, TypeError, RecursionError):
        return {"reason_code": OUTPUT, "detail": output[:800], "axioms": {}, "native_types": {}}
