# SPDX-License-Identifier: Apache-2.0
"""Every Stop state status the code can set is named in the W2 control contract, and the reverse.

The code side is derived from the source with ``ast``: in ``g6/harness/control.py``, every status write
(a ``status=`` keyword, a ``["status"]`` store, a ``"status"`` dict key, or the status argument of
``_finish_decision``) inside a function that reads or writes the Stop state (calls ``_load``, ``_save``
or ``_finish_decision``). Names are resolved to their string values through module constants, local
assignments and conditional expressions; an unresolvable value fails the test. No other module may
write the Stop state.

The contract side is the ``Stop or ask`` section of ``w2_control_contract.md``: a backticked
``question_recovery_*`` code, or a definition line of the form ``` `name`: meaning ```.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONTROL = REPO / "src" / "g6" / "harness" / "control.py"
CONTRACT = REPO / "docs" / "product_global_specs" / "w2_control_contract.md"
STOP_STATE_CALLS = {"_load", "_save", "_finish_decision"}


def _called(node: ast.AST) -> set[str]:
    return {n.func.id for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}


def _constants(tree: ast.Module) -> dict[str, str]:
    return {target.id: node.value.value for node in tree.body if isinstance(node, ast.Assign)
            for target in node.targets if isinstance(target, ast.Name)
            and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)}


def _resolve(value: ast.AST, function: ast.FunctionDef, constants: dict[str, str]) -> set[str] | None:
    """String values ``value`` can take; None for the status parameter of ``_finish_decision`` (its callers count)."""
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return {value.value}
    if isinstance(value, ast.IfExp):
        return _resolve(value.body, function, constants) | _resolve(value.orelse, function, constants)
    if isinstance(value, ast.Name):
        if function.name == "_finish_decision" and value.id in {a.arg for a in function.args.args}:
            return None
        local = [n.value for n in ast.walk(function) if isinstance(n, ast.Assign)
                 for t in n.targets if isinstance(t, ast.Name) and t.id == value.id]
        if local:
            return set().union(*(_resolve(v, function, constants) for v in local))
        if value.id in constants:
            return {constants[value.id]}
    raise AssertionError(f"unresolvable Stop status in {function.name}:{value.lineno}: {ast.unparse(value)}")


def _writes(function: ast.FunctionDef):
    for node in ast.walk(function):
        if isinstance(node, ast.keyword) and node.arg == "status":
            yield node.value
        elif (isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store)
              and isinstance(node.slice, ast.Constant) and node.slice.value == "status"):
            yield node  # the assigned value is found below
        elif isinstance(node, ast.Dict):
            yield from (v for k, v in zip(node.keys, node.values)
                        if isinstance(k, ast.Constant) and k.value == "status")
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
              and node.func.id == "_finish_decision" and len(node.args) > 3):
            yield node.args[3]


def code_statuses() -> set[str]:
    tree = ast.parse(CONTROL.read_text(encoding="utf-8"))
    constants = _constants(tree)
    found: set[str] = set()
    for function in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
        if function.name not in STOP_STATE_CALLS and not _called(function) & STOP_STATE_CALLS:
            continue
        for value in _writes(function):
            if isinstance(value, ast.Subscript):
                assigned = [n.value for n in ast.walk(function) if isinstance(n, ast.Assign) and value in n.targets]
                value = assigned[0]
            resolved = _resolve(value, function, constants)
            if resolved is not None:
                found |= resolved
    return found


def contract_statuses() -> set[str]:
    text = CONTRACT.read_text(encoding="utf-8")
    section = text.split("### Stop or ask", 1)[1].split("\n### ", 1)[0]
    named = set(re.findall(r"`(question_recovery_[a-z_]+)`", section))
    named |= set(re.findall(r"^`([a-z_]+)`:", section, flags=re.MULTILINE))
    return named


def test_no_other_module_writes_the_stop_state():
    writers = [path.relative_to(REPO).as_posix() for path in (REPO / "src" / "g6").rglob("*.py")
               if path != CONTROL and re.search(r"control\.(_save|_finish_decision|STATE)\b",
                                                path.read_text(encoding="utf-8"))]
    assert writers == []


def test_code_statuses_are_found():
    # A derivation that finds nothing would make both directions below vacuous.
    assert {"question_recovery_refused", "question_recovery_unknown", "reconciled"} <= code_statuses()


def test_every_stop_status_the_code_sets_is_in_the_contract():
    missing = code_statuses() - contract_statuses()
    assert not missing, f"Stop statuses the code sets but the contract does not name: {sorted(missing)}"


def test_every_stop_status_the_contract_names_is_one_the_code_sets():
    extra = contract_statuses() - code_statuses()
    assert not extra, f"Stop statuses the contract names but the code cannot set: {sorted(extra)}"
