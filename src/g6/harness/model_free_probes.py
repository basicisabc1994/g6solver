# SPDX-License-Identifier: Apache-2.0
"""Bounded repository-literal probes. Every reading is held for the person, never authority.

Slice A uses the existing owned runner for module functions; slice B adds methods of a module's top-level classes, a
classmethod or staticmethod through its class, and an ordinary method on a fresh receiver built from the first
receiver literal the repository writes (``Class(...).method(...)``, or a name assigned once to ``Class(...)``), or from
the class's call without arguments where its own ``__init__`` takes none. It makes no model request,
performs no admission, and infers no intent from a function's name.
G6 bounds when work starts; a single filesystem operation, or the two replacements that publish one report, may finish after the window ends.
Recovery belonging to a report commit that has already started may start its own operations after the deadline or a stop: the unlink, or the spare write and replace.
Limit: after a failed report commit, its receipt may mismatch its content if restoring or removing the half-published content also fails.
"""
from __future__ import annotations

import ast
import configparser
import doctest
import hashlib
import io
import json
import os
import re
import time
import tokenize
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

from g6.core import component_process
from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.harness import change_map, probe_custody
from g6.harness import verification_search as vs, verification_templates as vt
from g6.harness.behaviour_runner import ExecutableSource, expanded
from g6.workforce import repo_tests

MAX_INSTANCES, MAX_DIFFERENTIAL, MAX_EXAMPLE = 6, 4, 2
MAX_ATTEMPTS, MAX_SAVES = 10, 4
MIN_LEFT_S, SHARE, CAP_S, ATTEMPT_S = 150, 0.20, 60, 20
#: Seconds for reading and parsing the files, once to derive the probes and once to prepare them.
READ_S = 2
RESERVED_REQUIREMENT = "g6-model-free"
_clock = time.monotonic
LETS_THROUGH = (component_process.ExecutionInterrupted, component_process.ContainmentFailure)


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False)


def _hash(body):
    return hashlib.sha256(body).hexdigest()


@dataclass(frozen=True)
class Derived:
    instances: list = field(default_factory=list)
    decisions: list[dict] = field(default_factory=list)
    inputs: dict = field(default_factory=dict)
    quotes: dict = field(default_factory=dict)
    not_reached: list[dict] = field(default_factory=list)
    room: int = 20


@dataclass
class Result:
    search: vs.Search = field(default_factory=vs.Search)
    prepared: vt.Prepared = field(default_factory=vt.Prepared)
    custody: list = field(default_factory=list)
    not_reached: list[dict] = field(default_factory=list)
    retained: list[dict] = field(default_factory=list)
    decisions: list[dict] = field(default_factory=list)


class ProbeNotes(dict):
    """Host-held readings with a count-only JSON view, like the runner's host-held Activity.

    The person renderer reads the explicit attributes/keys. Ordinary JSON/MCP serialization
    sees only the two public keys, so even callers without x-convert cannot expose readings.
    """
    def __init__(self, readings, not_reached):
        super().__init__(count=len(readings), held_for_person=True)
        self.readings, self.not_reached = readings, not_reached

    def __getitem__(self, key):
        if key in ("readings", "not_reached"):
            return getattr(self, key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        if key in ("readings", "not_reached"):
            return getattr(self, key)
        return super().get(key, default)


def enabled(config=None):
    """On by default; either review off control or disabled templates holds probes."""
    return (os.environ.get("G6_W1_MODEL_FREE_PROBES", "").lower() != "off"
            and os.environ.get("G6_W1_REVIEW", "").lower() != "off"
            and (config or {}).get("templates", True))


def candidates(change):
    """Cheap bind guard; actual public/changed/module-function filtering is static in derive."""
    return any(p.endswith(".py") and not change_map._is_test(p) for p in change.files)


def _record_quotes(tree, derived, artifact):
    """Observe the exact cached base bytes used to derive quotes, only in a bound frame."""
    from g6.harness import session_frame, source_quotes

    frame = session_frame.current()
    if frame is None:
        return
    for quotes in derived.quotes.values():
        for quote in quotes:
            try:
                component_process.checkpoint()
            except component_process.ExecutionInterrupted as exc:
                if exc.stopped:
                    raise
                return  # Optional observations stop here; keep the derived probes.
            try:
                raw = tree._model_free_blobs[(tree.change.base_commit, quote["path"])]
                offset, length = quote["offset"], quote["length"]
                # Repository import contracts are base documentation in the closed event schema.
                source_class = "base_documentation" if quote["source_class"] == "import_contract" else quote["source_class"]
                source_quotes.record(frame.boundary, raw, raw[offset:offset + length], offset,
                                     source_class, artifact_sha256=artifact)
            except LETS_THROUGH:
                raise
            except Exception:  # Missing observation cannot change derivation or review authority.
                pass


def _base_bytes(tree, rel):
    tree.in_time()
    cache = getattr(tree, "_model_free_blobs", {})
    key = (tree.change.base_commit, rel)
    if key in cache:
        return cache[key]
    left = max(0.001, (tree.deadline or (_clock() + 2)) - _clock())
    entry = repo_tests._listed_at(tree.root, tree.change.base_commit, [rel], timeout_s=left).get(rel)
    if not entry or entry[0] not in ("100644", "100755") or int(entry[3]) > change_map.MAX_FILE_BYTES:
        raise ValueError("source bytes unavailable")
    body = repo_tests.blob_bytes(tree.root, entry[2], timeout_s=max(0.001, left))
    cache[key] = body
    tree._model_free_blobs = cache
    return body


def _patch_bytes(tree, rel):
    from g6.harness.patch_review import _change_map_text

    tree.in_time()
    path = repo_tests._disk(tree.root, rel)
    raw = _change_map_text(tree.root.resolve(), path, change_map.MAX_FILE_BYTES) if path is not None else None
    if raw is None or len(raw) > change_map.MAX_FILE_BYTES:
        raise ValueError("patch source bytes unavailable")
    return raw


def _quote(tree, rel, node, source_class):
    """Byte offsets into the git blob, including CRLF, non-ASCII prefixes and a BOM."""
    return _blob_quote(_base_bytes(tree, rel), rel, node, source_class)


def _blob_quote(raw, rel, node, source_class):
    if node is None:
        offset, length = 0, len(raw)
    else:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
        codec = "utf-8" if encoding == "utf-8-sig" else encoding
        lines = raw.splitlines(keepends=True)
        bom = 3 if raw.startswith(b"\xef\xbb\xbf") else 0
        def position(line, column):
            body = lines[line-1]
            prefix = bom if line == 1 else 0
            text = body[prefix:].decode(codec)
            chars = len(text.encode("utf-8")[:column].decode("utf-8"))
            return sum(map(len, lines[:line-1])) + prefix + len(text[:chars].encode(codec))
        offset = position(node.lineno, node.col_offset)
        length = position(node.end_lineno, node.end_col_offset) - offset
    return dict(source_class=source_class, path=rel, source_sha256=_hash(raw), offset=offset, length=length)


def _doc_unchanged(tree, rel, before, after):
    if after is None:
        return False
    old, new = _base_bytes(tree, rel), _patch_bytes(tree, rel)
    a = _blob_quote(old, rel, before, "base_docstring")
    b = _blob_quote(new, rel, after, "base_docstring")
    return old[a["offset"]:a["offset"]+a["length"]] == new[b["offset"]:b["offset"]+b["length"]]


def _name(node):
    return node.id if isinstance(node, ast.Name) else (
        _name(node.value) + "." + node.attr if isinstance(node, ast.Attribute) else "")


def _literal(node):
    value = ast.literal_eval(node)
    if vt.literal_problem(value):
        raise ValueError("binding")
    return value


def _arguments(node, names=None):
    """A call's literal arguments; with ``names``, only a call of one of those spellings."""
    if not isinstance(node, ast.Call) or names is not None and _name(node.func) not in names:
        raise ValueError("binding")
    if any(k.arg is None for k in node.keywords):
        raise ValueError("binding")
    args = [_literal(n) for n in node.args]
    kwargs = {k.arg: _literal(k.value) for k in node.keywords}
    if len(kwargs) != len(node.keywords):
        raise ValueError("binding")
    return {"args": args, "kwargs": kwargs}


def _call(node, names, target):
    call = _arguments(node, names)
    vt._checked(target.module + "." + target.attribute, target, [(call["args"], call["kwargs"], "repository literal")])
    return call


def _method_call(node, names, target, assigned=None):
    """A repository literal call of a method: ``Class.method(...)`` for a classmethod or staticmethod, and for an
    ordinary method ``Class(...).method(...)`` or ``name.method(...)`` where ``name = Class(...)`` is the name's one
    assignment (``assigned``). Returns the call and the receiver's literal arguments (None without one)."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == target.attribute.rpartition(".")[2]):
        raise ValueError("binding")
    through, receiver = node.func.value, None
    if target.kind == "method":
        made = (assigned or {}).get(through.id) if isinstance(through, ast.Name) else through
        receiver = _arguments(made, names)
        vt.receiver_data(target, vt.Call(**receiver), vt.BASE)
    elif _name(through) not in names:
        raise ValueError("binding")
    call = _arguments(node)
    vt._checked(target.module + "." + target.attribute, target, [(call["args"], call["kwargs"], "repository literal")])
    return call, receiver


def _assigned(module):
    """Names a module binds exactly once, by ``name = <call>``, with that call; and how often each name is read."""
    stores, loads, made = {}, {}, {}
    for node in ast.walk(module):
        if isinstance(node, ast.Name):
            counts = loads if isinstance(node.ctx, ast.Load) else stores
            counts[node.id] = counts.get(node.id, 0) + 1
        elif isinstance(node, ast.arg):
            stores[node.arg] = stores.get(node.arg, 0) + 1
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            made[node.targets[0].id] = node.value
    return {name: value for name, value in made.items() if stores.get(name) == 1}, loads


def _doc_node(node):
    first = node.body[0] if node.body else None
    return first.value if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str) else None


def _doctests_run(tree):
    for rel in change_map.PYTEST_CONFIGS:
        if not tree.has(rel, vt.BASE):
            continue
        text = tree.text(rel, vt.BASE)
        try:
            if rel.endswith(".toml"):
                data = tomllib.loads(text)
                config = data.get("tool", {}).get("pytest", {}) if rel == "pyproject.toml" else data.get("pytest", {})
                options = config.get("ini_options", config).get("addopts", "")
            else:
                parser = configparser.ConfigParser(interpolation=None)
                parser.read_string(text)
                section = "tool:pytest" if rel == "setup.cfg" else "pytest"
                options = parser.get(section, "addopts", fallback="")
            options = " ".join(options) if isinstance(options, list) else options
            if "--doctest-modules" in options or "--doctest-glob" in options:
                return True
        except (ValueError, TypeError, configparser.Error):
            # Unknown configuration is not evidence its doctests are unexecuted.
            return True
    return False


def _test_names(module, binding):
    """Resolve explicit imports, and reject ambiguous/rebound aliases and local shadowing."""
    aliases, counts = {}, {}
    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            for a in node.names:
                name = a.asname or a.name.split(".")[0]
                aliases[name] = a.name if a.asname else name
                counts[name] = counts.get(name, 0) + 1
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            for a in node.names:
                name = a.asname or a.name
                aliases[name] = (node.module or "") + "." + a.name
                counts[name] = counts.get(name, 0) + 1
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            counts[node.id] = counts.get(node.id, 0) + 1
        elif isinstance(node, ast.arg):
            counts[node.arg] = counts.get(node.arg, 0) + 1
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            counts[node.name] = counts.get(node.name, 0) + 1
    return {name + binding[len(path):] for name, path in aliases.items()
            if counts[name] == 1 and (binding == path or binding.startswith(path + "."))}


def _boundaries(node, target):
    signature, _ = vt._signature(target.module + "." + target.attribute, target)
    if signature is None:
        return []
    required = [p for p in signature.parameters.values() if p.default is p.empty and p.kind in (
        p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    if len(required) != 1:
        return []
    param = required[0].name
    out = []
    for comp in ast.walk(node):
        if not isinstance(comp, ast.Compare):
            continue
        for a, b in zip([comp.left, *comp.comparators], comp.comparators):
            for name, literal in ((a, b), (b, a)):
                if isinstance(name, ast.Name) and name.id == param:
                    try:
                        value = ast.literal_eval(literal)
                    except (ValueError, TypeError):
                        continue
                    if type(value) in (int, float):
                        out.extend([value-1, value, value+1])
                    elif type(value) is str:
                        out.append(value)
    return out[:12]


def derive(tree: vt.Tree, change, *, requirement_id: str, executed: frozenset[str], deadline: float, room: int) -> Derived:
    """Bound git subprocesses as well as Python parsing; preserve enclosing stop signals."""
    found = repo_tests.within(max(0.001, min(READ_S, deadline-_clock())), lambda: _derive(
        tree, change, requirement_id=requirement_id, executed=executed, deadline=deadline, room=room))
    return found if found is not None else Derived(not_reached=[dict(check="derivation", reason="time")], room=room)


def _derive(tree: vt.Tree, change, *, requirement_id: str, executed: frozenset[str], deadline: float, room: int) -> Derived:
    """Read base statements and patch comparison literals. Rank deterministically, then apply shared and family caps."""
    result = Derived(room=max(0, room))
    end = min(deadline, _clock() + READ_S)
    prior_deadline = tree.deadline
    tree.deadline = min(prior_deadline, end) if prior_deadline is not None else end
    ranked = []
    executed = {p.partition("::")[0] for p in executed}

    def decision(binding, family, status, reason):
        result.decisions.append(dict(binding=binding, template=family.replace(".", "_"), status=status, reason=reason))

    def offer(binding, family, bindings, rank, tags, quotes):
        tree.in_time()
        definition = vt.REGISTRY[family]
        definition.bindings.model_validate(bindings)
        if vt.literal_problem(bindings):
            raise ValueError("binding")
        ident = "g6-mf-" + _hash(_json([family, binding, bindings]).encode())[:24]
        one = vt.TemplateInstance(id=ident, template=family, requirement_id=requirement_id,
                                  intent="preserve", bindings=bindings, provenance="g6_derived")
        ranked.append((rank, binding, vt.instance_digest(one), one))
        result.inputs[ident], result.quotes[ident] = tags, quotes

    try:
        base, patch = {}, {}
        test_paths = sorted(p for p in tree.at_base if change_map._is_test(p))[:50]
        tree.preload([p for p in sorted(set(change.files) | set(test_paths) | set(change_map.PYTEST_CONFIGS))
                      if tree.has(p, vt.BASE) and (p.endswith(".py") or p in change_map.PYTEST_CONFIGS)])
        for rel in sorted(change.files)[:change_map.MAX_FILES]:
            tree.in_time()
            if rel.endswith(".py") and not change_map._is_test(rel):
                for side, texts in ((vt.BASE, base), (vt.PATCH, patch)):
                    if tree.has(rel, side):
                        text = tree.text(rel, side)
                        if len(text) <= change_map.MAX_FILE_CHARS:
                            texts[rel] = text
        changed = change_map.changed_symbols(change, base, patch, roots=tree.roots)[:change_map.MAX_SYMBOLS]
        tests = []
        for rel in test_paths:
            tree.in_time()
            text = tree.text(rel, vt.BASE)
            if len(text) <= change_map.MAX_FILE_CHARS:
                tests.append((rel, text))
        doctests_run = _doctests_run(tree)
        for symbol in sorted(changed, key=lambda s: s["binding"]):
            tree.in_time()
            binding, rel, name, owner = symbol["binding"], symbol["file"], symbol["symbol"], symbol["owner"]
            # A method is ``Class.method`` with its class as owner; a nested function or a private name is not probed.
            if (symbol["change"] != "changed" or any(part.startswith("_") for part in name.split("."))
                    or name.rpartition(".")[0] != owner):
                continue
            try:
                target = vt.resolve_callable(tree, binding, vt.BASE)
                if not isinstance(target.node, ast.FunctionDef):
                    continue
                vt._signature(binding, target)
                new = vt.resolve_callable(tree, binding, vt.PATCH)
                if new.kind != target.kind:
                    raise vt.Inapplicable(f"{binding} changes kind")
                method = target.kind in vt.METHOD_KINDS
                member = name.rpartition(".")[2]
                spelled = {owner, binding.rpartition(".")[0]} if method else {name, binding}
                calls, tags, call_quotes, chosen = {}, {}, {}, []

                def add(call, tag, quote=None):
                    key = _json(call)
                    if key not in calls and len(calls) < vt.MAX_INPUTS and len(key) <= vt.MAX_CALL_CHARS:
                        calls[key], tags[key], call_quotes[key] = call, tag, quote

                def literal_call(node, names, assigned=None):
                    """The call and whether it shares the one receiver this method's probes use (the first seen)."""
                    if not method:
                        return _call(node, names, target), True
                    call, receiver = _method_call(node, names, target, assigned)
                    if receiver is not None and not chosen:
                        chosen.append(receiver)
                    return call, receiver is None or receiver == chosen[0]

                def receiver():
                    return {"receiver": chosen[0]} if target.kind == "method" else {}

                doc, new_doc = _doc_node(target.node), _doc_node(new.node)
                if doc and not _doc_unchanged(tree, rel, doc, new_doc):
                    decision(binding, "example.v1", "skipped", "changed_by_patch")
                elif doc and not doctests_run:
                    examples, quotes = [], []
                    for example in doctest.DocTestParser().get_examples(ast.get_docstring(target.node) or "")[:8]:
                        try:
                            parsed = ast.parse(example.source).body
                            if example.options or len(parsed) != 1 or not isinstance(parsed[0], ast.Expr):
                                raise ValueError("binding")
                            call, shared = literal_call(parsed[0].value, spelled)
                            if not shared:
                                continue
                            if example.exc_msg:
                                error = example.exc_msg.strip().splitlines()[-1].split(":")[0].removeprefix("builtins.")
                                if error not in vt.BUILTIN_ERRORS:
                                    raise ValueError("binding")
                                case = {**call, "raises": error}
                            else:
                                case = {**call, "returns": _literal(ast.parse(example.want.strip(), mode="eval").body)}
                            quote = _quote(tree, rel, doc, "base_docstring")
                            examples.append(case)
                            if quote not in quotes:
                                quotes.append(quote)
                            add(call, "docstring", quote)
                        except (ValueError, SyntaxError, TypeError, vt.Inapplicable):
                            decision(binding, "example.v1", "inapplicable", "binding")
                    if examples:
                        offer(binding, "example.v1", dict(function=binding, cases=examples, **receiver()), 0,
                              ["docstring"] * len(examples), quotes)
                test_cases, test_quotes = [], []
                for test_rel, text in tests:
                    tree.in_time()
                    if member not in text:
                        continue
                    if test_rel in change.files:
                        decision(binding, "example.v1", "skipped", "changed_by_patch")
                        continue
                    try:
                        module = ast.parse(text)
                    except SyntaxError:
                        continue
                    names = _test_names(module, binding.rpartition(".")[0] if method else binding)
                    assigned, loads = _assigned(module) if target.kind == "method" else ({}, {})
                    parents = {id(child): parent for parent in ast.walk(module) for child in ast.iter_child_nodes(parent)}
                    for node in ast.walk(module):
                        if not isinstance(node, ast.Call) or not method and _name(node.func) not in names:
                            continue
                        try:
                            call, shared = literal_call(node, names, assigned)
                            if not shared:
                                continue
                            quote = _quote(tree, test_rel, node, "base_test")
                            add(call, "test_literal", quote)
                            parent = parents.get(id(node))
                            through = node.func.value if method else None
                            # A stated result holds for a fresh receiver only when the test reads it in that call.
                            fresh = not isinstance(through, ast.Name) or target.kind != "method" or loads.get(
                                through.id) == 1
                            if (test_rel not in executed and fresh and isinstance(parent, ast.Compare) and
                                    len(parent.ops) == 1 and isinstance(parent.ops[0], ast.Eq) and
                                    isinstance(parents.get(id(parent)), ast.Assert) and parent.left is node):
                                case = {**call, "returns": _literal(parent.comparators[0])}
                                if case not in test_cases and len(test_cases) < vt.MAX_INPUTS:
                                    test_cases.append(case)
                                    test_quotes.append(_quote(tree, test_rel, parents[id(parent)], "base_test"))
                        except (ValueError, TypeError, SyntaxError, vt.Inapplicable):
                            continue
                if test_cases:
                    offer(binding, "example.v1", dict(function=binding, cases=test_cases, **receiver()), 1,
                          ["test_literal"] * len(test_cases), test_quotes)
                values = _boundaries(target.node, target) + _boundaries(new.node, target)
                if values and target.kind == "method" and not chosen:
                    # No repository literal builds a receiver: the class's call without arguments, where it takes none.
                    try:
                        chosen.append(vt.receiver_data(target, vt.Call(), vt.BASE))
                    except vt.Inapplicable:
                        decision(binding, "differential.v1", "inapplicable", "receiver")
                        values = []
                for value in values[:12]:
                    try:
                        add(_call(ast.parse(f"{name}({value!r})", mode="eval").body, {name}, target), "diff_literal")
                    except (ValueError, TypeError, vt.Inapplicable):
                        continue
                if calls:
                    keys = sorted(calls, key=lambda key: (tags[key] == "diff_literal", list(calls).index(key)))
                    offer(binding, "differential.v1", dict(function=binding, mode="outputs", calls=[calls[k] for k in keys],
                                                           **receiver()),
                          2 if any(tags[k] != "diff_literal" for k in keys) else 3, [tags[k] for k in keys],
                          [call_quotes[k] for k in keys if call_quotes[k] is not None])
            except (ValueError, TypeError, SyntaxError, vt.Inapplicable):
                decision(binding, "differential.v1", "inapplicable", "binding")
        declared = vt._declared(tree, vt.BASE)
        if declared:
            config_path, (packages, _, _) = declared
            if any(p.endswith(".py") and any(change_map._module(p, tree.roots).startswith(package + ".") or
                    change_map._module(p, tree.roots) == package for package in packages) for p in change.files):
                offer("repository", "forbidden_dependency.v1", {"contract": "repository"}, 4, [],
                      [_quote(tree, config_path, None, "import_contract")])
    except vt.Inapplicable:
        result.not_reached.append(dict(check="derivation", reason="time"))
    finally:
        tree.deadline = prior_deadline
    counts = {"example.v1": 0, "differential.v1": 0, "forbidden_dependency.v1": 0}
    caps = {"example.v1": MAX_EXAMPLE, "differential.v1": MAX_DIFFERENTIAL, "forbidden_dependency.v1": 1}
    for _, binding, _, one in sorted(ranked, key=lambda row: row[:3]):
        if len(result.instances) >= min(MAX_INSTANCES, max(0, room)) or counts[one.template] >= caps[one.template]:
            decision(binding, one.template, "skipped", "budget")
            result.not_reached.append(dict(check=one.id, reason="budget"))
        else:
            result.instances.append(one)
            counts[one.template] += 1
            decision(binding, one.template, "applicable", "scope_unknown" if one.template == "differential.v1" else "literal")
    return result


def _skip(result, instances, why):
    for one in instances:
        result.not_reached.append(dict(check=one.id, reason=why))
        result.decisions.append(dict(check=one.id, template=one.template.replace(".", "_"), status="skipped", reason=why))


def _save(result, note, check, instance, derived, activity, folder, artifact, change, in_time):
    if len(result.custody) >= MAX_SAVES:
        note["custody"] = {"status": "not persisted", "reason": "budget"}
        return
    base, patch = note.get("base") or {}, note.get("patch") or {}
    raw = getattr(activity, "probe_runs", [])
    outputs, base_count = {}, 0
    for run in raw:
        side = run["on"]
        if side == "base":
            side = "base" if not base_count else "base_again"
            base_count += 1
        outputs[side + ".out"] = _json(run["raw"]).encode()
    metadata = dict(instance=instance.model_dump(), instance_digest=vt.instance_digest(instance),
        sub_class="auto_template." + ("differential.v1" if instance.template == "differential.v1" else
            "docstring_example.v1" if "docstring" in derived.inputs.get(instance.id, []) else "test_literal.v1"),
        input_provenance=derived.inputs.get(instance.id, []), quotes=derived.quotes.get(instance.id, []),
        base_commit=change.base_commit, patched_tree_digest=patch.get("tree_digest", ""),
        base_tree_digest=base.get("tree_digest", ""), execution_artifact={"patch": patch.get("execution_artifact"),
        "base": base.get("execution_artifact")}, command=note.get("reproduction", {}).get("command", ""),
        at_base_command=note.get("reproduction", {}).get("at_base_command", ""),
        bootstrap_sha256=patch.get("bootstrap_sha256", ""), receipts_sha256=None, authenticated=False)
    source = check.source.encode()
    manifest = dict(review_sha256=artifact, artifact_sha256=artifact, outputs=outputs, metadata=metadata)
    interrupted = None

    def guard():
        nonlocal interrupted
        try:
            in_time()
        except LETS_THROUGH as exc:
            if interrupted is None:
                interrupted = exc
            raise

    in_time()
    saved = probe_custody.save(folder, source, manifest, guard)
    result.custody.append(saved)
    note.update(check_sha256=saved.check_sha256, custody=asdict(saved))
    note["persistence"] = "saved" if saved.status == "saved" else "not persisted"
    if saved.status == "saved":
        result.retained.append(dict(check_sha256=saved.check_sha256, base_commit=change.base_commit,
            base=base, instance=instance.model_dump(), metadata=metadata,
            raw_base_runs=[r for r in raw if r["on"] == "base"]))
    if interrupted is not None:
        raise interrupted
    in_time()


def structural_note(found):
    return dict(check=found["id"], template="forbidden_dependency.v1", result=found["verdict"],
        detail=f"{len(found.get('violations', []))} added forbidden import(s)", binding="repository",
        sub_class="auto_template.import_contract.v1", imports=[{key: item[key] for key in
            ("from", "to", "file", "line", "rule", "chain") if key in item} for item in found.get("violations", [])])


def _details(note, one, derived, raw_runs):
    if one.template == "differential.v1" and one.provenance == "g6_derived":
        note["scope"] = "unknown"
    note.update(binding=one.bindings.get("function", ""), provenance=derived.inputs.get(one.id, []),
                quotes=derived.quotes.get(one.id, []), inputs=[{key: call.get(key, [] if key == "args" else {})
                    for key in ("args", "kwargs")} for call in one.bindings.get("calls", one.bindings.get("cases", []))])
    outputs, bases = {}, 0
    for run in raw_runs:
        side, raw = run["on"], run["raw"]
        if side == "base":
            side = "base" if not bases else "base_again"
            bases += 1
        outputs[side] = dict(output=raw.get("output", ""), observation=raw.get("g6_observation", raw.get("observations")))
    note["outputs"] = outputs


def _person_report(folder, artifact, result, in_time):
    if folder is None:
        return
    from g6.core.storage import contained, state_path
    from g6.harness import patch_report

    published = False
    try:
        in_time()
        home = state_path()
        session = contained(home, Path(folder).absolute(), refuse_links=True)
        parts = session.relative_to(home).parts
        if (len(parts) != 2 or parts[0] != "completion_loop" or not re.fullmatch(r"[0-9a-f]{32}", parts[1])
                or not re.fullmatch(r"[0-9a-f]{64}", artifact)):
            raise ValueError("unsafe_path")
        path = contained(session, session / "model_free_probes" / artifact / "report.md", refuse_links=True)
        in_time()
        probe_custody._mkdir_guarded(path.parent, in_time)
        receipt = path.with_suffix(".sha256")
        for target in (path, path.with_name(path.name+".new"), receipt, receipt.with_name(receipt.name+".new")):
            contained(session, target, refuse_links=True)
        body = patch_report.probe_report({"completion": {"probe_notes": notes(result)}})
        content = body.encode("utf-8")
        digest = _hash(content).encode("ascii")
        content_spare = path.with_name(path.name + ".new")
        receipt_spare = receipt.with_name(receipt.name + ".new")
        earlier = None
        try:
            in_time()
            previous = path.read_bytes()
            in_time()
            if receipt.read_bytes() == _hash(previous).encode("ascii"):
                earlier = previous
        except FileNotFoundError:
            pass
        in_time()
        content_spare.write_bytes(content)
        in_time()
        receipt_spare.write_bytes(digest)
        in_time()
        # Both replacements and any recovery form one commit, with no checkpoint inside.
        os.replace(content_spare, path)
        try:
            os.replace(receipt_spare, receipt)
            published = True
        finally:
            if not published:
                if earlier is None:
                    path.unlink(missing_ok=True)
                else:
                    content_spare.write_bytes(earlier)
                    os.replace(content_spare, path)
    except LETS_THROUGH:
        raise
    except Exception:
        pass
    finally:
        if not published:
            result.not_reached.append(dict(check="person probe report", reason="not persisted", count=1))


def run(root, change, derived: Derived, *, config, deadline: float, artifact: str, before, roots=(),
        attempts=None, session_folder: Path | None = None, retained=(), started=None) -> Result:
    """Run on the existing runner with a hard local budget for work starts,
    except for recovery belonging to a report commit that has already started;
    local exhaustion is a note, controls propagate.
    """
    result = Result(not_reached=list(derived.not_reached), decisions=list(derived.decisions))
    started = _clock() if started is None else started
    left = deadline - started
    why = "fast mode" if config.get("mode") == "fast" else "time" if left < MIN_LEFT_S else ""
    if why:
        _skip(result, derived.instances, why)
        component_process.checkpoint()
        return result
    end = min(deadline, started + min(CAP_S, SHARE * left))
    used = 0

    def in_time():
        component_process.checkpoint()
        if _clock() >= end:
            raise component_process.ExecutionInterrupted("The model-free probe allowance expired")

    def reserve():
        nonlocal used
        if used >= MAX_ATTEMPTS or _clock() >= end:
            return False
        if attempts is not None and not attempts():
            return False
        used += 1
        return True

    def work():
        nonlocal retained
        # Retained checks have priority and share the same six slots and ten attempts.
        slots = min(MAX_INSTANCES, max(0, derived.room))
        retained = list(retained)
        for old in retained[min(MAX_SAVES, slots):]:
            result.not_reached.append(dict(check=old["check_sha256"], reason="budget"))
        for old in retained[:min(MAX_SAVES, slots)]:
            if old.get("base_commit") != change.base_commit:
                result.not_reached.append(dict(check=old.get("check_sha256", "retained"), reason="base changed"))
                continue
            if end - _clock() < 2 * vs.MIN_RUN_S or not reserve():
                result.not_reached.append(dict(check=old["check_sha256"], reason="budget"))
                continue
            in_time()
            body = probe_custody.load(session_folder, old["check_sha256"])
            source = body.decode("utf-8")
            program = ast.parse(expanded(source))
            data = next(ast.literal_eval(n.value) for n in program.body if isinstance(n, ast.Assign) and
                        any(isinstance(t, ast.Name) and t.id == "BINDINGS" for t in n.targets))
            one = vt.TemplateInstance.model_validate(old["instance"])
            check = vs.ProposedCheck(id=one.id, requirement_id=one.requirement_id, intent="preserve",
                                     file="test_g6_retained.py", source=source)
            placed = vs.placements(Path(root), [check])[check.id]
            node = vs._node(check, placed)
            ran = vs._run_check(change, placed, ExecutableSource(source, data), node, at_base=False,
                                 timeout_s=min(ATTEMPT_S, end-_clock()), artefact=before)
            patch = vs._guarded(change, ran, vs.reading(ran, node))
            verdict = vs.classify("preserve", patch, old["base"])
            note = dict(check=one.id, template=one.template, **verdict,
                patch=patch, base=old["base"], check_sha256=old["check_sha256"], binding=one.bindings.get("function"),
                provenance=old["metadata"].get("input_provenance", []), retained=True,
                reproduction={**vs.reproduce(node, patch), "node": node,
                    "at_base_command": vs.reproduce(node, old["base"])["command"],
                    "artifact_digest": artifact, "base_commit": change.base_commit,
                    "approximate": one.template == "differential.v1"})
            result.search.notes.append(note)
            earlier = Derived(inputs={one.id: old["metadata"].get("input_provenance", [])},
                              quotes={one.id: old["metadata"].get("quotes", [])})
            raw_runs = [{"on": "patch", "raw": ran}, *old.get("raw_base_runs", [])]
            _details(note, one, earlier, raw_runs)
            if verdict["result"] in (vs.BEHAVIOUR_CHANGED, vs.COUNTEREXAMPLE, vs.UNCONFIRMED_FAILURE) or (
                    verdict["result"] == vs.CHECK_ERROR and old["base"].get("result") == "passed"):
                from g6.harness.behaviour_runner import Activity

                activity = Activity()
                activity.probe_runs = raw_runs
                in_time()
                _save(result, note, check, one, earlier, activity, session_folder, artifact, change, in_time)
        instances = derived.instances[:max(0, slots-len(result.search.notes))]
        _skip(result, derived.instances[len(instances):], "budget")
        prepare_end = min(end, _clock() + READ_S)
        if _clock() >= prepare_end:
            _skip(result, instances, "time")
            return True
        prepared = repo_tests.within(prepare_end-_clock(), lambda: vt.prepare(
            Path(root), change, instances, deadline=prepare_end, roots=roots, bounded=True))
        if prepared is None:
            _skip(result, instances, "time")
            return True
        result.prepared = prepared
        for structural in prepared.structural:
            # This path never enters patch_review's structural evidence loop.
            result.search.notes.append({**structural_note(structural),
                "quotes": derived.quotes.get(structural["id"], [])})
        searched = vs.search(change, prepared.checks, prepared.placed, deadline=end, artifact=artifact,
            origins=prepared.origins, roots=roots, before=before, attempts=reserve, attempt_s=ATTEMPT_S)
        result.search.activities.extend(searched.activities)
        result.search.notes.extend(searched.notes)
        by_id = {one.id: one for one in instances}
        checks = {check.id: check for check in prepared.checks}
        activities = {a["check"]: a for a in searched.activities}
        for note in searched.notes:
            one = by_id[note["check"]]
            _details(note, one, derived, getattr(activities[one.id], "probe_runs", []))
            if note["result"] in (vs.BEHAVIOUR_CHANGED, vs.COUNTEREXAMPLE, vs.UNCONFIRMED_FAILURE) or (
                    note["result"] == vs.CHECK_ERROR and (note.get("base") or {}).get("result") == "passed"):
                in_time()
                _save(result, note, checks[one.id], one, derived, activities[one.id], session_folder, artifact,
                      change, in_time)
        for activity in [*prepared.activities, *searched.activities]:
            if activity.get("result") in ("skipped", "error", "refused") or any(
                    r.get("result") == "skipped" for r in activity.get("runs", [])):
                why = "budget" if any(r.get("reason") == "budget" for r in activity.get("runs", [])) else (
                    "time" if activity.get("reason") == vs.OUT_OF_TIME else activity.get("reason", "not compared"))
                result.not_reached.append(dict(check=activity["check"], reason=why))
                result.decisions.append(dict(check=activity["check"],
                    template=activity.get("template", "").replace(".", "_"), status="skipped", reason=why))
        if _clock() >= end:
            return None
        return True

    try:
        if _clock() >= end or repo_tests.within(end-_clock(), work) is None:
            _skip(result, derived.instances, "time")
            if not derived.instances:
                result.not_reached.append(dict(check="model-free probes", reason="time"))
    except LETS_THROUGH:
        raise
    except repo_tests.RepoRefused as exc:
        _skip(result, derived.instances, "unavailable" if exc.code == ISOLATION_UNAVAILABLE else vs.stopped(exc))
    except Exception as exc:
        result.not_reached.append(dict(check="model-free probes", reason=vs.stopped(exc)))
    finally:
        component_process.checkpoint()
    # Preparation and execution errors are reportable too, within the same local allowance.
    left = end - _clock()
    if left > 0:
        if session_folder is None:
            result.not_reached.append(dict(check="person probe report", reason="no session folder"))
        else:
            def report():
                in_time()
                _person_report(session_folder, artifact, result, in_time)
                return True
            if repo_tests.within(left, report) is None and not any(
                    note["check"] == "person probe report" and note["reason"] == "time"
                    for note in result.not_reached):
                result.not_reached.append(dict(check="person probe report", reason="time"))
    elif session_folder is not None:
        result.not_reached.append(dict(check="person probe report", reason="time"))
    component_process.checkpoint()
    return result


def stage(root, change, *, config, deadline, artifact, before, roots=(), executed=(), room=20, skip="", **kwargs):
    """Review seam: errors/skips remain notes; skip non-accepts before any static derivation."""
    if not enabled(config) or not candidates(change):
        return None
    if skip:
        return Result(not_reached=[dict(check="model-free probes", reason=skip)])
    started = _clock()
    why = "fast mode" if config.get("mode") == "fast" else "time" if deadline-started < MIN_LEFT_S else ""
    if why:
        return Result(not_reached=[dict(check="model-free probes", reason=why)])
    end = min(deadline, started + min(CAP_S, SHARE * (deadline-started)))
    try:
        def read():
            tree = vt.Tree.read(Path(root), change, min(end, started+READ_S), tuple(roots), bounded=True)
            derived = derive(tree, change, requirement_id=RESERVED_REQUIREMENT, executed=frozenset(executed),
                             deadline=min(deadline, started+READ_S), room=room)
            _record_quotes(tree, derived, artifact)
            return derived
        derived = repo_tests.within(max(0.001, min(READ_S, deadline-started)), read)
        if derived is None:
            return Result(not_reached=[dict(check="derivation", reason="time")])
        if (deadline-started >= MIN_LEFT_S and config.get("mode") != "fast" and derived.instances
                and any(i.template != "forbidden_dependency.v1" for i in derived.instances) and _clock() < end
                and not isinstance(before, vs.ExecutionSnapshot)):
            bound = repo_tests.within(max(0.001, end-_clock()), lambda: vs.bind_execution(change, before, deadline=end))
            if bound is None:
                result = Result()
                _skip(result, derived.instances, "time")
                return result
            before = bound
        return run(root, change, derived, config=config, deadline=deadline, artifact=artifact, before=before,
                   roots=roots, started=started, **kwargs)
    except LETS_THROUGH:
        raise
    except repo_tests.RepoRefused as exc:
        return Result(not_reached=[dict(check="model-free probes", reason=(
            "unavailable" if exc.code == ISOLATION_UNAVAILABLE else vs.stopped(exc)))])
    except Exception as exc:
        return Result(not_reached=[dict(check="model-free probes", reason=vs.stopped(exc))])


def notes(result):
    return ProbeNotes(result.search.notes, result.not_reached) if result is not None else {}


def leads(result, max_chars=1500):
    """Observation-only W1b pack of bounded repository-controlled literal data; no compiled source crosses."""
    found = []
    for note in result.search.notes:
        differences = list(note.get("differences", []))
        if (not differences and note.get("template") == "example.v1" and
                (note.get("base") or {}).get("result") == "passed" and
                (note.get("patch") or {}).get("result") in ("failed", "error")):
            def outcomes(side):
                frame = note.get("outputs", {}).get(side, {}).get("observation")
                if isinstance(frame, dict):
                    return frame.get("observed", {}).get("outcomes", [])
                return [o["output"] for o in frame if "output" in o] if isinstance(frame, list) else []
            base, patch = outcomes("base"), outcomes("patch")
            differences = [dict(input=_json(call), base=_json(base[i]), patch=_json(patch[i]))
                for i, call in enumerate(note.get("inputs", [])) if i < len(base) and i < len(patch)]
        for difference in differences:
            row = dict(binding=note.get("binding", ""), input=difference["input"], base=difference["base"],
                       patch=difference["patch"], provenance=note.get("provenance", []))
            if len(_json([*found, row])) <= min(1500, max_chars):
                found.append(row)
    return found
