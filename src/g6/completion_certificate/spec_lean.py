"""Closed grammar for spec-owned Lean fragments, checked before source generation.

Only def/theorem declarations, their match arms and a small expression/tactic
alphabet are accepted. This is a syntax boundary, not a Lean type checker.
"""
from __future__ import annotations

import re

_NAME = r"[A-Za-z_][A-Za-z0-9_']*"
_QUALIFIED = rf"{_NAME}(?:\.{_NAME}|\.[0-9]+|\.\{{[A-Za-z0-9_, ]+\}})*"
# Literals are single tokens: neither their words nor their whitespace are syntax.
_TOKEN = re.compile(
    rf'"(?:[^"\\\r\n]|\\[^\r\n])*"|'
    r"'(?:\\(?:u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|[^\r\n])|[^'\\\r\n])'|"
    rf"{_QUALIFIED}|[0-9]+|<;>|:=|=>|->|[(){{}}\[\]⟨⟩,:;.=+*/<>≤≥∧∨¬∀∃→↔|_-]"
)
_FORBIDDEN = frozenset("""abbrev attribute axiom builtin_initialize class constant declare_syntax_cat def deriving
elab elab_rules end example export extern import inductive infix infixl infixr initialize instance local macro
macro_rules mutual namespace noncomputable nonrec notation opaque open partial postfix prefix prelude
private protected register_option scoped section set_option structure syntax theorem universe universes
unsafe variable variables where include omit termination_by decreasing_by implemented_by
by_elab run_tac run_elab quote do sorry admit""".split())
_HEADER = re.compile(rf"(?:(private) )?(def|theorem) ({_NAME})(?:\.\{{[A-Za-z0-9_, ]+\}})?(?= |:)(.*)")
_PREDICATE_TYPES = frozenset({"Nat", "Int", "String", "Bool", "Prop"})


def _refuse(what: str) -> None:
    raise ValueError(f"G6_E_CERTIFICATE_LAYOUT: generation spec refused: {what}")


def world_predicates(value: object, reserved: set[str]) -> None:
    """Closed-schema opaque predicates; only built-in argument types, no Lean text."""
    if not isinstance(value, list):
        _refuse("world_predicates must be a list")
    names = set()
    for item in value:
        if not isinstance(item, dict) or set(item) != {"name", "args"}:
            _refuse("world predicate must have exactly name and args")
        name, args = item["name"], item["args"]
        if not isinstance(name, str) or re.fullmatch(_NAME, name) is None or name in _FORBIDDEN:
            _refuse("world predicate identifier")
        if name in reserved or name == "Obl" or name.startswith(("tier", "r_", "ev_")) or name in names:
            _refuse(f"reserved or repeated world predicate {name}")
        if not isinstance(args, list) or any(not isinstance(arg, str) or arg not in _PREDICATE_TYPES for arg in args):
            _refuse("world predicate args must be a list of Nat, Int, String, Bool or Prop")
        names.add(name)


def expression(text: str, *, empty: bool = False) -> None:
    """Lex a closed term alphabet; exclude every command and metaprogram form."""
    if not isinstance(text, str) or (not text.strip() and not empty):
        _refuse("empty or non-string Lean expression")
    at, stack = 0, []
    for match in _TOKEN.finditer(text):
        if text[at:match.start()].strip(" \n"):
            _refuse("Lean text outside the closed expression alphabet")
        token = match.group()
        if token in _FORBIDDEN:
            _refuse(f"command or elaborator {token} in an expression")
        if token in ("(", "{", "[", "⟨"):
            stack.append(token)
        elif token in (")", "}", "]", "⟩"):
            if not stack or stack.pop() != {")": "(", "}": "{", "]": "[", "⟩": "⟨"}[token]:
                _refuse("unbalanced expression")
        at = match.end()
    if stack or text[at:].strip(" \n"):
        _refuse("unbalanced or unrecognised expression")
    # Comments are not in the grammar (including ones composed of valid tokens).
    # Literal contents are excluded when checking the syntax.
    syntax = " ".join(m.group() for m in _TOKEN.finditer(text) if not m.group().startswith(('"', "'")))
    if re.search(r"- -|/ -|- /", syntax):
        _refuse("comments in Lean fragments")


def fragments(lines: list[str], reserved: set[str]) -> set[str]:
    """A sequence of single-line declarations or indented match/arm continuations."""
    names, active = set(), False
    for line in lines:
        if not isinstance(line, str) or not line or any(c in line for c in "\r\n\t"):
            _refuse("fragment must be one nonempty LF-free line")
        match = _HEADER.fullmatch(line)
        if match:
            name, tail = match.group(3), match.group(4)
            if name in reserved or name == "Obl" or name.startswith(("tier", "r_", "ev_")) or name in names:
                _refuse(f"reserved or repeated declaration {name}")
            if not tail.lstrip().startswith(("(", "{", ":")):
                _refuse("declaration needs a typed header")
            expression(tail)
            names.add(name)
            active = True
        elif active and (line.startswith("  | ") or line.startswith("  match ")):
            expression(line.strip())
        else:
            _refuse("only def/theorem declarations and explicit match arms are allowed")
    return names
