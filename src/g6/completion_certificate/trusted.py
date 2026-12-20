"""Data-only bridge to the fixed, out-of-process compiled-environment inspector.

No spec text is interpolated into the inspector program. Expected types are
elaborated in a separate compiler process from structural declarations only.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Callable

from g6.core.decoder_limits import json_value as _decode_json
from g6.completion_certificate import generator
from g6.completion_certificate.canonical import canonical_json, strict_utf8
from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.lean import runner
from g6.lean.envelope import Refusal
from g6.lean.lean_output import FILE_NAME, parse_messages

PROGRAM = Path(__file__).parent / "lean" / "Inspect.lean"
LAYOUT = "G6_E_CERTIFICATE_LAYOUT"
OUTPUT = "G6_E_LEAN_OUTPUT_UNRECOGNISED"
ELAB = "G6_E_LEAN_ELABORATION_FAILED"
DETAIL_CAP = 400
RAW_DETAIL_CAP = 65_536
PATH_WITHHELD = "G6_E_DIAGNOSTIC_PATH_WITHHELD"
WITHHELD_FIELD = f"[{PATH_WITHHELD}] [withheld: local path G6 could not mask exactly]"
ISOLATION_GUIDANCE = "; run `g6 doctor` to see why"
LIFTED_CODE_CAP = 64
_G6_CODE = re.compile(r"G6_E_[A-Z0-9_]+")
_BRACKETED_G6_CODE = re.compile(r"\[(G6_[A-Z0-9_]+)\]")
_POSITION = re.compile(r"^[^\r\n]+?:[0-9]+:[0-9]+:[ \t]*", re.MULTILINE)
_ROOTED_PATH = re.compile(
    r"[A-Za-z]:[^\s]|[/\\]{2}|(?i:file:[/]|[/\\](?:users|home)\b)"
    r"|(?<![\w./\\-])~|%[A-Za-z_][A-Za-z0-9_]*%|\$(?:\{[A-Za-z_][A-Za-z0-9_]*\}|[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?<![A-Za-z0-9_./\\-])\.\.[/\\]")
_PATH_FIELD_EVENT = re.compile(
    r'''(?P<delimiter>[`"'\r\n])|(?P<root>[A-Za-z]:[/\\]|[/\\]{2}[^\s/\\]+[/\\]|'''
    r"(?<![A-Za-z0-9_./\\-])[/\\][^\s/\\]+[/\\](?=[^\s/\\])|"
    r"(?P<home>(?<![\w./\\-])~))|(?P<short>~)|(?P<separator>[/\\])")
_PATH_TOKEN = re.compile(r'''[^\s/\\`"]+''')
Execute = Callable[[str, list[str], str | None], tuple[int, str]]
_TOKENS = re.compile(r"_root_\.[A-Za-z_][A-Za-z0-9_'.]*|[A-Za-z_][A-Za-z0-9_'.]*|\.[A-Za-z_][A-Za-z0-9_']*|"
                     r"[0-9]+|->|[∀→∧∨≤=+*/<(),:-]")
_OPS = {"→": 1, "->": 1, "∨": 2, "∧": 3, "=": 4, "≤": 4, "<": 4,
        "+": 5, "-": 5, "*": 6, "/": 6}


def _mask_paths(value: str) -> str:
    # Bound work before tokenisation, on whole raw characters. The investigator's
    # _withhold_rooted_paths uses a narrower, root-dependent grammar and no reason
    # code; this boundary must also reject drive-relative/home forms anywhere.
    value = unicodedata.normalize("NFKC", value[:RAW_DETAIL_CAP])
    value = "".join(char for char in value if unicodedata.category(char) != "Cf")
    # A Lean position field is structural: EVERYTHING before :line:column:
    # on each physical line belongs to the file name, including spaces.
    value = _POSITION.sub(lambda m: m.group() if _G6_CODE.search(m.group()) else "<path>: ", value)
    # The runner quotes the entire setting as JSON, including embedded escapes.
    # Its value is private even when it names a relative program rather than
    # an absolute path. Consume the structural value before generic tokens.
    value = re.sub(r'''(?<=a setting named in G6's documentation names )"(?:\\.|[^"\\\r\n])*"''',
                   '"<path>"', value)
    # Scan each token once. Searching again after every embedded apostrophe or
    # tilde could otherwise turn a long diagnostic into quadratic work.
    short_starts = {}
    for token in _PATH_TOKEN.finditer(value):
        if token.end() < len(value) and value[token.end()] in "/\\":
            stem = token.group().lstrip("'")
            begin = token.end() - len(stem)
            tilde = value.find("~", begin, token.end())
            if tilde > begin:
                short_starts[tilde] = begin

    def replacement(marker: str, field: str) -> str:
        # Only explicit bracketed codes are public structure. Bare or glued
        # code-shaped path components must never be lifted out of a mask.
        codes, size = [], 0
        seen = {ISOLATION_UNAVAILABLE, PATH_WITHHELD}
        for match in _BRACKETED_G6_CODE.finditer(field):
            code = match[1]
            unit = f" [{code}]"
            if code not in seen and size + len(unit) <= LIFTED_CODE_CAP:
                codes.append(unit)
                size += len(unit)
                seen.add(code)
        return marker + "".join(codes)

    # One forward event scan: once a root starts, only its opening quote's
    # closing mate at a field boundary, CR/LF or end of input can end the field.
    # An embedded quote cannot expose a component tail. A single token-start separator
    # remains tentative until another separator confirms it in this same field.
    parts, start, path_start, quote = [], 0, None, ""
    pending_root = None
    withheld = False
    for event in _PATH_FIELD_EVENT.finditer(value):
        delimiter = event["delimiter"]
        short_start = short_starts.get(event.start())
        home = event["home"] is not None and short_start is None
        closes_quote = (quote and delimiter == quote
                        and (event.end() == len(value) or value[event.end()].isspace()))
        ends_field = delimiter in ("\r", "\n") or closes_quote
        if pending_root is not None:
            if ends_field:
                pending_root = None
            elif event["separator"] or (event["root"] and not event["home"]) or short_start is not None:
                path_start, pending_root = pending_root, None
                continue
            elif home:
                path_start, pending_root = event.start(), None
                continue
            else:
                continue
        if path_start is not None:
            if ends_field:
                parts.append(value[start:path_start])
                parts.append(replacement("<path>", value[path_start:event.start()]))
                start, path_start = event.start(), None
            else:
                # A later home root remains ambiguous even inside the span we
                # would mask. Do not erase that signal before the residual pass.
                withheld |= home
                continue
        if delimiter in ("\r", "\n"):
            quote = ""
        elif delimiter:
            if closes_quote:
                quote = ""
            elif not quote and (event.start() == 0 or not (
                    value[event.start() - 1].isalnum() or value[event.start() - 1] == "_")):
                quote = delimiter
        elif event["separator"]:
            index = event.start()
            if (index == 0 or not ((value[index - 1].isascii() and value[index - 1].isalnum())
                                   or value[index - 1] in "_.~-/\\")) and (
                    index + 1 == len(value) or value[index + 1] not in "/\\"):
                pending_root = index
        elif short_start is not None:
            path_start = short_start
        elif not event["short"]:
            path_start = event.start()
    if path_start is not None:
        parts.append(value[start:path_start])
        parts.append(replacement("<path>", value[path_start:]))
    else:
        parts.append(value[start:])
    masked = "".join(parts)
    # Recognised roots, including token-start tildes, are already consumed.
    # Any unresolved rooted text still withholds the whole field.
    withheld = withheld or _ROOTED_PATH.search(masked)
    return replacement(WITHHELD_FIELD, value) if withheld else masked


def _escape_detail(value: str, budget: int, *, mask_paths: bool = True) -> str:
    """Mask before escaping, and never truncate within an escaped character."""
    if mask_paths:
        value = _mask_paths(value)
    units, size = [], 0
    for char in value:
        unit = json.dumps(char, ensure_ascii=True)[1:-1]
        if size + len(unit) > budget:
            break
        units.append(unit)
        size += len(unit)
    return "".join(units)


def _escape_isolation_reason(value: str, budget: int) -> str:
    """Reserve withheld-field guidance before applying any public isolation cap."""
    suffix = ISOLATION_GUIDANCE if PATH_WITHHELD in value else ""
    if suffix:
        value = value.removesuffix(suffix)
    return _escape_detail(value, budget - len(suffix), mask_paths=False) + suffix


def format_detail(stage: str, identifier: str, message: str, *, mask_paths: bool = True) -> str:
    """One public diagnostic format: context first, path-free, escaped, then capped.

    Reserve space for the explanation even for arbitrarily long legal names.
    The cap applies to the escaped *whole* string, not the raw compiler output.
    """
    def escape(value: str, budget: int) -> str:
        return _escape_detail(value, budget, mask_paths=mask_paths)

    # Lean's text diagnostics start with file:line:column:. Remove that field
    # by its message structure, even when the file is a relative name.
    position = _POSITION.match(message) if mask_paths else None
    if position and not _G6_CODE.search(position.group()):
        message = message[position.end():]
    identifier = _mask_paths(identifier).rsplit(".", 1)[-1]
    ident = escape(identifier, DETAIL_CAP // 4)
    prefix = f"{escape(stage, DETAIL_CAP // 4)}: `{ident}`: "
    return prefix + escape(message, DETAIL_CAP - len(prefix))


def runner_detail(refusal: Refusal) -> str:
    """Use only structured isolation metadata, including for legacy refusals."""
    if refusal.code == ISOLATION_UNAVAILABLE:
        prefix = "runner: `boundary`: "
        message = runner.isolation_reason(getattr(refusal, "isolation_folder_count", None),
                                          getattr(refusal, "non_path_reason", None))
        # The runner has already escaped each character without splitting units.
        # Decode once before adding context, so the final pass escapes only once.
        message = _decode_json('"' + message + '"')
        return prefix + _escape_isolation_reason(message, DETAIL_CAP - len(prefix))
    return format_detail("runner", "boundary", refusal.reason)


def inspector_detail(detail: str) -> str:
    match = re.fullmatch(r"(compiler|environment boundary|clean boundary|inspector): `([^`]+)`: (.*)",
                         detail, re.DOTALL)
    if not match:
        return format_detail("inspector", "boundary", detail)
    stage, identifier, message = match.groups()
    # Compiler refusals are formatted in stages, before transport. Decode their
    # escaped units before the common final validation/formatting, so there is
    # no double escaping. Lean's clean-boundary messages contain plain labels.
    if stage in {"compiler", "clean boundary"}:
        try:
            identifier, message = (_decode_json('"' + value + '"') for value in (identifier, message))
        except ValueError:
            pass
    return format_detail(stage, identifier, message)


def compiler_detail(source: str, error: dict, clean: bool) -> str:
    lines = source.splitlines()
    line = lines[error["line"] - 1]
    if clean and line.startswith("#check_failure @"):
        return format_detail("clean boundary", line.removeprefix("#check_failure @"), "unexpected success")
    # Select the declaration owning the error position, not informational
    # messages (which can precede the actual error by an arbitrary amount).
    identifier = "boundary"
    for candidate in reversed(lines[:error["line"]]):
        header = generator.spec_lean._HEADER.fullmatch(candidate)
        if header:
            identifier = header.group(3)
            break
    stage = "clean boundary" if clean else "compiler"
    return format_detail(stage, identifier, error["text"])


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
            "detail_cap": DETAIL_CAP,
            "clean_source": clean_source(spec),
            "names": sorted(generator.owned_names(spec)), "native": spec.get("native_decide", False),
            "native_owners": sorted(generator.declarations(spec)),
            "predicates": spec.get("world_predicates", []),
            "evidence": [{"name": e["obligation"], "strength": e["strength"]} for e in spec["evidence"]],
            "receipts": [{"name": r["alias"], "leaf": r["leaf"],
                          "proposition": expected_expression(r["proposition"], spec)} for r in spec["receipts"]],
            "models": [{"name": m["name"], "type": expected_expression(m["type"], spec)} for m in spec["models"]],
            "claims": [{"name": o["name"], "type": expected_expression(o["claim"], spec)}
                       for o in spec["obligations"]]}


def clean_source(spec: dict[str, Any]) -> str:
    """Declare signatures, never submitted definition bodies, policy or proofs.

    Executable definitions come only from the fixed Prelude and generated
    inventory/claim machinery. We do not truncate a generated world module:
    this module is built separately from the spec's structural fields.
    """
    ns = generator.private_namespace(spec)
    root = f"_root_.{ns}"

    def qualify(text: str) -> str:
        return generator.qualify(text, spec)

    lines = [generator.PRELUDE.read_text(encoding="utf-8"), "set_option autoImplicit false"]
    # Ask the clean elaborator itself whether each name already resolves. This
    # intentionally shares no alias-inventory logic with the environment diff.
    # @ prevents implicit insertion/typeclass search from hiding a resolved name.
    for n in sorted(generator.owned_names(spec)):
        lines += [f"#check_failure @{n}", f"#check_failure @G6.Cert.{n}"]
    # Match the generator's implicit binders in structural declarations. Only
    # expected statements below must reject undeclared, auto-bound names.
    lines += ["set_option autoImplicit true", f"namespace {ns}",
             "inductive Obl where", "  | " + " | ".join(o["name"] for o in spec["obligations"]),
             "  deriving _root_.DecidableEq, _root_.Repr"]
    lines += [f"opaque {p['name']} : " + " → ".join([*(qualify(a) for a in p["args"]), "Prop"])
              for p in spec.get("world_predicates", [])]

    def signatures(field: str) -> None:
        for line in spec[field]:
            match = generator.spec_lean._HEADER.fullmatch(line)
            if not match:
                continue  # match arms contain no declarations
            tail = match.group(4)
            # A default binder value can contain :=; only a top-level := ends
            # the signature. Literal tokens are opaque, as in the grammar.
            depth, end = 0, len(tail)
            for token in generator.spec_lean._TOKEN.finditer(tail):
                value = token.group()
                if value in ("(", "{", "[", "⟨"):
                    depth += 1
                elif value in (")", "}", "]", "⟩"):
                    depth -= 1
                elif value == ":=" and depth == 0:
                    end = token.start()
                    break
            # Preserve universe parameters and privacy in the typed header.
            header = line[:match.start(4)]
            header = re.sub(r"\b(?:def|theorem)\b", "axiom", header, count=1)
            lines.append(header + qualify(tail[:end].rstrip()))

    signatures("world")
    lines += [f"def Obl.claim : {root}.Obl → Prop"]
    lines += [f"  | {root}.Obl.{o['name']} => {qualify(o['claim'])}" for o in spec["obligations"]]
    for r in spec["receipts"]:
        lines.append(f"axiom {r['alias']} : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.{r['leaf']} "
                     f"({qualify(r['proposition'])})")
    signatures("helpers")
    # Models are type declarations only: neither model proof regions nor any
    # evidence term is available to this compiler process.
    lines += [f"axiom {m['name']} : {qualify(m['type'])}" for m in spec["models"]]
    lines += [f"end {ns}", "set_option autoImplicit false", "namespace G6Expected"]
    for kind, field, key in (("claim", "obligations", "claim"), ("model", "models", "type"),
                             ("receipt", "receipts", "proposition")):
        for i, item in enumerate(spec[field]):
            lines.append(f"axiom {kind}{i} : {qualify(item[key])}")
    lines += ["end G6Expected", ""]
    return "\n".join(lines)


def stages(program: str, text: str, data: str, execute: Execute) -> tuple[int, str]:
    # Compile the submitted module first. The fixed prelude and inspector are
    # written AFTER that process exits; no certificate command can rewrite them.
    payload = _decode_json(data)
    clean = payload.pop("clean_source")
    # Compiler-only structural source is not a command-line argument to the
    # inspector, and does not reduce the pre-existing request budget.
    data = canonical_json(payload).decode()
    for source, target in ((text, "Proof.olean"), (generator.PRELUDE.read_text(encoding="utf-8"), "G6Prelude.olean"),
                           (clean, "Clean.olean")):
        code, output = execute(program, ["--json", "-o", target, FILE_NAME], source)
        messages, other = parse_messages(output)
        if other or any(m["file"] != FILE_NAME or not 1 <= m["line"] <= source.count("\n") for m in messages):
            return 1, output
        errors = [m for m in messages if m["severity"] == "error"]
        if errors:
            # The bridge successfully decoded a compiler refusal. Transport
            # success preserves that refusal while nonzero INSPECTOR exits still
            # fail closed below, even if their output resembles a valid reply.
            guard_lines = {i for i, line in enumerate(source.splitlines(), 1)
                           if target == "Clean.olean" and line.startswith("#check_failure @")}
            guard_error = next((m for m in errors if m["line"] in guard_lines), None)
            reason = LAYOUT if guard_error else ELAB
            detail = compiler_detail(source, guard_error or errors[0], target == "Clean.olean")
            return 0, canonical_json({"schema": "g6.inspect/1", "version": "4.32.0", "reason_code": reason,
                                      "detail": detail, "axioms": {}, "native_types": {}}).decode()
        if code:
            return code, output
    return execute(program, ["--run", FILE_NAME, data], PROGRAM.read_text(encoding="utf-8"))


def inspect_environment(program: str, text: str, spec: dict[str, Any], *, execute: Execute | None = None) -> dict:
    """Compile, then inspect with a separate Lean process; also the test-only grammar-bypass entry point.

    This entry point does not issue certificates. Product acceptance always calls
    the grammar and regeneration first, and offers no bypass setting.
    """
    try:
        payload = request(spec)
        if len(canonical_json({k: v for k, v in payload.items() if k not in {"clean_source", "detail_cap"}})) > 24_000:
            raise ValueError("compiled inspector request exceeds the data limit")
        data = canonical_json(payload).decode()
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        return {"reason_code": LAYOUT, "detail": format_detail("inspector", "request", str(exc)),
                "axioms": {}, "native_types": {}}
    if execute is None:
        code, output = runner.run_certificate(program, text, data)
    else:
        code, output = stages(program, text, data, execute)
    try:
        def pairs(items):
            if len({k for k, _ in items}) != len(items):
                raise ValueError("duplicate inspector field")
            return dict(items)
        reply = _decode_json(output, object_pairs_hook=pairs)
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
        if reply["reason_code"]:
            reply["detail"] = inspector_detail(reply["detail"])
        return reply
    except (ValueError, TypeError, RecursionError):
        return {"reason_code": OUTPUT, "detail": format_detail("inspector", "reply", "invalid compiled inspector reply"),
                "axioms": {}, "native_types": {}}
