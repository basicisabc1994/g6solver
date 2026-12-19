"""Closed, deliberately small model-proof grammar, checked before Lean starts.

Only an atomic expression or a `by` term with the tactics below is admitted.
Each physical line and semicolon-separated item in `by` is a tactic, never a Lean command. Comments, strings,
quoted identifiers, syntax quotations and extensible tactic forms are outside
this grammar. Lean still checks every admitted proof against its generated type.
"""
from __future__ import annotations

import re

_NAME = r"[A-Za-z_][A-Za-z0-9_']*(?:\.[A-Za-z_][A-Za-z0-9_']*|\.\{[0-9, ]+\}|\.[0-9]+)*"
_NAMES = rf"{_NAME}(?: +{_NAME})*"
_TOKEN = re.compile(rf"{_NAME}|[0-9]+|[()⟨⟩,:=+*/<>≤≥∧∨¬-]")
# Command keywords cannot be expression identifiers. All command *positions*
# are already excluded by the positive tactic grammar below.
_COMMAND = frozenset("""abbrev attribute axiom builtin_initialize class constant declare_syntax_cat def deriving
elab elab_rules end example export import inductive infix infixl infixr initialize instance local macro
macro_rules mutual namespace noncomputable nonrec notation opaque open partial postfix prefix prelude
private protected register_option scoped section set_option structure syntax theorem universe universes
unsafe variable variables where with include omit termination_by decreasing_by""".split())


def _expression(text: str) -> bool:
    """Atomic applications, grouping and the listed operators; no embedded commands."""
    tokens, at, brackets = [], 0, []
    for match in _TOKEN.finditer(text):
        if text[at:match.start()].strip():
            return False
        token = match.group()
        if token in _COMMAND:
            return False
        if token in ("(", "⟨"):
            brackets.append(token)
        elif token in (")", "⟩"):
            if not brackets or brackets.pop() != {")": "(", "⟩": "⟨"}[token]:
                return False
        tokens.append(token)
        at = match.end()
    return bool(tokens) and not brackets and not text[at:].strip()


def one_model_term(text: str) -> bool:
    """Whether the region is wholly in the closed model-proof grammar."""
    if any(mark in text for mark in ("set_option", "--", "/-", "-/", '"', "`", "«", "»", "#")):
        return False
    if not text.startswith("by") or text[2:3] not in (" ", "\n"):
        return "\n" not in text.strip() and _expression(text.strip())
    chunks = [part.strip() for part in re.split(r"\n|;|<;>", text[2:]) if part.strip()]
    if not chunks:
        return False
    for chunk in chunks:
        case = re.fullmatch(rf"case +{_NAME} *=> *(.*)", chunk)
        if case:
            chunk = case.group(1)
            if not chunk:
                continue
        if chunk in ("rfl", "decide", "omega", "trivial", "assumption", "constructor"):
            continue
        if re.fullmatch(rf"(?:intro|intros|unfold|rename_i) +{_NAMES}", chunk):
            continue
        expression = re.fullmatch(r"(?:exact|apply|cases) +(.+)", chunk)
        split = re.fullmatch(rf"by_cases +{_NAME} *: *(.+)", chunk)
        destruct = re.fullmatch(r"rcases +(.+) +with +(.+)", chunk)
        if expression and _expression(expression.group(1)):
            continue
        if split and _expression(split.group(1)):
            continue
        if destruct and all(_expression(part) for part in destruct.groups()):
            continue
        return False
    return True
