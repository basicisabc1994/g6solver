# SPDX-License-Identifier: Apache-2.0
"""The pre-coding requirement inventory (W2 steps 1 to 4): what a task asks for, listed before the prompt's context is
returned and kept as an immutable artifact in the session's folder.

``at_prompt`` is the prompt hook's one call. For a new task it runs the premortem's shared body (``premortem.
premortem_body``: no model), then one bounded intent request (``verification_proposer.Proposer.intent``: the calling
client's own model, the task's text only, 45 seconds, no retry, no test run), reads the reply as data, writes the
inventory events through ``g6.harness.control`` and returns the compact text the agent is given. A later prompt of the
same task asks no model: what it states is appended as a superseding record and an earlier inventory is never
rewritten. Every item is a proposed goal. Nothing here is an oracle, an approval or a confirmed requirement, nothing
changes a review's outcome, and a failure of any part leaves the prompt as it was (``partial`` or no inventory).

A proposed predicate is parsed with ``ast.parse(mode="eval")`` and never evaluated; only the digest of its syntax
tree is kept in an event. A proposed module and symbol are linked only when the base commit's own file defines that
public name exactly once at its top level; anything else is unknown, never matched by name. Requirement text,
predicates, alternatives and defeaters live only in the artifact; events carry digests and counts.

Off: ``G6_PRECODING=off`` (environment or the person's key file). With the workflow record off there is no session
frame, so there is no inventory either.
"""
from __future__ import annotations

import ast
import hashlib
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from g6.core.decoder_limits import json_value as _decode_json
from g6.core.ledger import canonical, digest

PRECODING_LINE = "G6_PRECODING"
MAX_REQUIREMENTS, MAX_HYPOTHESES, MAX_ALTERNATIVES, MAX_DEFEATERS, MAX_QUESTIONS = 12, 6, 3, 3, 3
MAX_INVENTORY_BYTES = 32 * 1024
#: The prompt's work and its recording, in seconds (W2's table): past either the inventory is ``partial``.
WORK_S, RECORD_S = 45.0, 15.0
MAX_CONTEXT_CHARS = 1_800
FOLDER = "precoding"
VERSION = 1
SOURCES = ("explicit", "repository", "inferred")
HEAD = ("G6's reading of the task, made before any code. Each line is a proposed goal, not an oracle or an approval: "
        "correct it where it is wrong.")


def switched_off(line: str) -> bool:
    """Whether the person turned one mechanism off: the environment first, then their key file."""
    try:
        value = os.environ.get(line)
        if value is None:
            from g6.core import keys

            value = keys.get(line)
        return (value or "").strip().lower() == "off"
    except Exception:  # noqa: BLE001 - a key file that cannot be read turns nothing off and stops no hook
        return False


def enabled() -> bool:
    return not switched_off(PRECODING_LINE)


def _same(text: str) -> str:
    return " ".join(str(text).split()).rstrip(". ").casefold()


def requirement_id(kind: str, text: str) -> str:
    """A requirement's identity, from its canonical bytes: its kind and its text without case, spacing or a closing
    full stop. Two wordings that differ only so are one requirement, and the earliest keeps the identity."""
    return digest(["g6.requirement.v1", kind, _same(text)])


def predicate_digest(text: str) -> str | None:
    """The SHA-256 of the expression's syntax tree, or None when it is not one Python expression. Parsed, never run."""
    if not isinstance(text, str) or not text.strip() or len(text) > 1_000:
        return None
    try:
        tree = ast.parse(text.strip(), mode="eval")
        return hashlib.sha256(ast.dump(tree, annotate_fields=True, include_attributes=False).encode("utf-8")).hexdigest()
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def binding_digest(tree, module: str, symbol: str) -> str | None:
    """The identity of a public top-level name the base commit's own file defines exactly once; None (unknown) for a
    private name, a name the base does not have, one bound more than once in its module, or a module G6 cannot
    find. ``tree``: ``verification_templates.Tree`` of the base, or None when there is none to read."""
    if tree is None or not module or not symbol or symbol.startswith("_") or not symbol.isidentifier():
        return None
    if not all(part.isidentifier() and not part.startswith("_") for part in module.split(".")):
        return None
    from g6.harness import verification_templates as vt

    try:
        target = vt.resolve(tree, f"{module}.{symbol}", vt.BASE)
        parsed = ast.parse(tree.text(target.file, vt.BASE))
    except Exception:  # noqa: BLE001 - Inapplicable, an unreadable file, a parser out of depth: all are unknown
        return None
    bound = 0
    for node in parsed.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound += node.name == symbol
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            bound += any(isinstance(n, ast.Name) and n.id == symbol for t in targets for n in ast.walk(t))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            bound += any((alias.asname or alias.name.split(".")[0]) == symbol or alias.name == "*"
                         for alias in node.names)
        else:   # a name bound under a condition, a loop or a try is not one plain definition
            bound += 2 * any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == symbol
                             or isinstance(n, ast.Name) and n.id == symbol and isinstance(n.ctx, ast.Store)
                             for n in ast.walk(node))
    if bound != 1 or not isinstance(target.node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Assign,
                                                  ast.AnnAssign)):
        return None
    try:
        return digest(["g6.binding.v1", module, symbol, str(target.file), ast.dump(target.node)])
    except Exception:  # noqa: BLE001 - a file name that cannot be put into text links nothing
        return None


@dataclass(frozen=True)
class Item:
    """One proposed requirement as the artifact keeps it. ``valid``: its text is usable and a predicate it gives
    parses. ``binding_sha256`` is set only for a link the base commit's file establishes."""
    text: str
    kind: str = "requirement"
    source: str = "inferred"
    predicate: str = ""
    module: str = ""
    symbol: str = ""
    literals: tuple = ()
    quotes: tuple[str, ...] = ()
    alternatives: tuple[str, ...] = ()
    defeaters: tuple[str, ...] = ()
    requirement_sha256: str = ""
    predicate_ast_sha256: str | None = None
    binding_sha256: str | None = None
    literals_sha256: str | None = None
    valid: bool = True

    def to_dict(self) -> dict:
        return {"requirement_sha256": self.requirement_sha256, "text": self.text, "kind": self.kind,
                "source": self.source, "predicate": self.predicate, "predicate_ast_sha256": self.predicate_ast_sha256,
                "module": self.module, "symbol": self.symbol, "binding_sha256": self.binding_sha256,
                "binding": "linked" if self.binding_sha256 else "unknown",
                "literals": list(self.literals), "literals_sha256": self.literals_sha256,
                "quotes": list(self.quotes), "alternatives": list(self.alternatives),
                "defeaters": list(self.defeaters), "valid": self.valid}


def item(raw: dict, *, source: str, task: str = "", tree=None) -> Item:
    """One reply item (or one explicit one) as an ``Item``: its lists cut to G6's caps, its predicate parsed, its
    binding resolved against the base, its quotes kept only where they are exact text of the task."""
    text = " ".join(str(raw.get("text") or "").split())[:600]
    kind = raw.get("kind") if raw.get("kind") in ("requirement", "preserve") else "requirement"
    predicate = str(raw.get("predicate") or "")[:1_000]
    parsed = predicate_digest(predicate) if predicate else None
    module, symbol = str(raw.get("module") or "")[:200], str(raw.get("symbol") or "")[:200]
    try:
        literals = tuple(_decode_json(canonical(list(raw.get("literals") or [])[:8])))
    except (TypeError, ValueError, RecursionError):
        literals = ()
    quotes = tuple(q for q in (str(q)[:300] for q in list(raw.get("quotes") or [])[:3]) if q and q in task)

    def cut(name: str, most: int) -> tuple[str, ...]:
        return tuple(" ".join(str(one).split())[:300] for one in list(raw.get(name) or [])[:most] if str(one).strip())

    return Item(text=text, kind=kind, source=source if source in SOURCES else "inferred", predicate=predicate,
                module=module, symbol=symbol, literals=literals, quotes=quotes,
                alternatives=cut("alternatives", MAX_ALTERNATIVES), defeaters=cut("defeaters", MAX_DEFEATERS),
                requirement_sha256=requirement_id(kind, text), predicate_ast_sha256=parsed,
                binding_sha256=binding_digest(tree, module, symbol),
                literals_sha256=digest(list(literals)) if literals else None,
                valid=bool(text) and (not predicate or parsed is not None))


@dataclass(frozen=True)
class Inventory:
    """What one prompt derived. ``status``: ``complete`` (the intent request replied and nothing was cut),
    ``partial`` (no reply, a cap or the time was reached) or ``unavailable`` (nothing could be derived)."""
    items: tuple[Item, ...] = ()
    hypotheses: tuple[dict, ...] = ()
    questions: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    status: str = "unavailable"
    activity: dict = field(default_factory=dict)
    contract: object = None
    #: How many of ``hypotheses`` an earlier inventory already recorded (``extend``): their events are not repeated.
    carried: int = 0

    def body(self, *, task_sha256: str, supersedes: str = "") -> dict:
        return {"version": VERSION, "task_sha256": task_sha256, "status": self.status,
                "supersedes": supersedes, "requirements": [one.to_dict() for one in self.items],
                "hypotheses": list(self.hypotheses), "questions": list(self.questions),
                "assumptions": list(self.assumptions),
                "request": {key: self.activity.get(key) for key in ("result", "reason", "model", "model_calls",
                                                                    "seconds") if key in self.activity},
                "note": "proposed goals only; nothing here is an oracle, an approval or a confirmed requirement"}


def derive(root: Path, task: str, base: str = "", *, caller=None, ask: bool = True, budget=None,
           family: str = "unknown", sources: tuple = (), seconds: float = WORK_S, why: str = "") -> Inventory:
    """The inventory for ``task``: the premortem's own reading (explicit items), then, with ``ask``, one intent
    request whose items are ``inferred``. ``base``: the commit a proposed symbol is resolved against ("" for none).
    ``why``: with ``ask`` false, the reason no request is made, for the artifact."""
    from g6.harness import premortem, verification_proposer

    started = time.monotonic()
    found = premortem.premortem_body(root, task)
    contract, mapped = found["contract"], found["mapped"]
    items = [item({"text": req.text, "kind": req.kind}, source="explicit", task=task)
             for req in mapped.requirements]
    hypotheses: list[dict] = []
    questions, status = list(found["questions"]), "partial"
    activity = {"result": "skipped", "reason": why or "no model request is made for this prompt"}
    if ask and os.environ.get("G6_DISABLE_LLM"):
        activity = {"result": "skipped", "reason": "model calls are disabled by G6_DISABLE_LLM"}
    elif ask:
        left = seconds - (time.monotonic() - started)
        data, activity = verification_proposer.Proposer.intent(task, llm=caller, seconds=max(1.0, left),
                                                              sources=sources, budget=budget, family=family)
        if data is not None:
            status = "complete"
            proposed = data.get("requirements") or []
            if (len(proposed) > MAX_REQUIREMENTS or len(data.get("hypotheses") or []) > MAX_HYPOTHESES
                    or len(data.get("questions") or []) > MAX_QUESTIONS):
                status = "partial"
            first, tree = len(items), None
            if base and any(raw.get("module") and raw.get("symbol") for raw in proposed):
                try:     # the base commit's files are read only when a reply names a symbol to look for
                    from g6.harness import verification_templates as vt
                    from g6.workforce import repo_tests

                    tree = vt.Tree.read(root, repo_tests.change(root, base))
                except Exception:  # noqa: BLE001 - no readable base: every binding stays unknown
                    tree = None
            for raw in proposed:
                if (len(raw.get("alternatives") or []) > MAX_ALTERNATIVES
                        or len(raw.get("defeaters") or []) > MAX_DEFEATERS):
                    status = "partial"
                items.append(item(raw, source="inferred", task=task, tree=tree))
            for one in data.get("hypotheses") or []:
                index = one.get("requirement")
                index = first + index if isinstance(index, int) and first + index < min(len(items), MAX_REQUIREMENTS) else None
                hypotheses.append({"failure_mode": one["failure_mode"], "text": " ".join(str(one["text"]).split())[:300],
                                   "requirement": index})
            questions = [*(" ".join(str(q).split())[:300] for q in data.get("questions") or []), *questions]
    seen: dict[str, Item] = {}
    for one in items:           # the earliest wording of a requirement is the one kept
        seen.setdefault(one.requirement_sha256, one)
    if len(seen) != len(items):
        hypotheses = [dict(one, requirement=None) for one in hypotheses]   # an index no longer names one item
        items = list(seen.values())
    if len(items) > MAX_REQUIREMENTS or time.monotonic() - started >= seconds:
        status = "partial"
    if not items and status != "complete":
        status = "unavailable"      # no reply and nothing stated: there is no inventory to speak of
    return Inventory(items=tuple(items[:MAX_REQUIREMENTS]), hypotheses=tuple(hypotheses[:MAX_HYPOTHESES]),
                     questions=tuple(dict.fromkeys(q for q in questions if q))[:MAX_QUESTIONS],
                     assumptions=tuple(str(a.get("statement", ""))[:300] for a in mapped.assumptions)[:6],
                     status=status, activity=activity, contract=contract)


_ROW = ("text", "kind", "source", "predicate", "module", "symbol", "requirement_sha256", "predicate_ast_sha256",
        "binding_sha256", "literals_sha256", "valid")


def held_items(body: dict | None) -> tuple[Item, ...]:
    """A kept inventory's requirements, exactly as its artifact holds them."""
    found = []
    for row in (body or {}).get("requirements") or []:
        try:
            found.append(Item(**{key: row[key] for key in _ROW}, literals=tuple(row.get("literals") or ()),
                              quotes=tuple(row.get("quotes") or ()), alternatives=tuple(row.get("alternatives") or ()),
                              defeaters=tuple(row.get("defeaters") or ())))
        except (KeyError, TypeError):
            continue
    return tuple(found)


def extend(body: dict | None, later: Inventory) -> Inventory:
    """The inventory that supersedes ``body`` once the task has changed: every earlier item first, exactly as it was
    kept, then what the changed task adds. A requirement already listed keeps its earliest form, and the earlier
    hypotheses, questions and assumptions stay ahead of the later ones."""
    earlier = held_items(body)
    if body is None:
        return later
    known = {one.requirement_sha256 for one in earlier}
    items = (*earlier, *(one for one in later.items if one.requirement_sha256 not in known))
    place = {one.requirement_sha256: index for index, one in enumerate(items[:MAX_REQUIREMENTS])}
    carried = [one for one in body.get("hypotheses") or [] if isinstance(one, dict)][:MAX_HYPOTHESES]
    texts = {one.get("text") for one in carried}
    added = [dict(one, requirement=place.get(later.items[one["requirement"]].requirement_sha256)
                  if isinstance(one.get("requirement"), int) and one["requirement"] < len(later.items) else None)
             for one in later.hypotheses if one.get("text") not in texts]

    def joined(name: str, new: tuple, most: int) -> tuple:
        return tuple(dict.fromkeys([*(body.get(name) or []), *new]))[:most]

    # The later request read the whole task as it now stands, so its reply alone says whether the list is whole.
    whole = (later.status == "complete" and len(items) <= MAX_REQUIREMENTS
             and len(carried) + len(added) <= MAX_HYPOTHESES)
    return Inventory(items=items[:MAX_REQUIREMENTS], hypotheses=tuple([*carried, *added][:MAX_HYPOTHESES]),
                     questions=joined("questions", later.questions, MAX_QUESTIONS),
                     assumptions=joined("assumptions", later.assumptions, 6),
                     status="complete" if whole else "partial", activity=later.activity, contract=later.contract,
                     carried=len(carried))


def artifact(inventory: Inventory, *, task: str, supersedes: str = "") -> tuple[bytes, Inventory]:
    """The artifact's canonical bytes, at most ``MAX_INVENTORY_BYTES``: items are dropped from the end, and the
    inventory then says ``partial``. The inventory returned is the one the bytes hold."""
    task_sha256 = hashlib.sha256(task.encode("utf-8")).hexdigest()
    while True:
        raw = canonical(inventory.body(task_sha256=task_sha256, supersedes=supersedes)).encode("utf-8")
        if len(raw) <= MAX_INVENTORY_BYTES:
            return raw, inventory
        if inventory.items:
            last = len(inventory.items) - 1
            inventory = Inventory(inventory.items[:-1], tuple(
                dict(one, requirement=None) if one.get("requirement") == last else one for one in inventory.hypotheses),
                inventory.questions, inventory.assumptions, "partial", inventory.activity, inventory.contract,
                inventory.carried)
        elif inventory.hypotheses or inventory.questions or inventory.assumptions:
            inventory = Inventory((), (), (), (), "partial", inventory.activity, inventory.contract)
        else:
            return raw[:0], inventory


def store(folder: Path, raw: bytes) -> str:
    """Keep ``raw`` under its own SHA-256 in the session's folder, written once: a file already there under that
    name is never opened for writing, so no later prompt can change an earlier inventory. The digest."""
    name = hashlib.sha256(raw).hexdigest()
    where = Path(folder) / FOLDER
    where.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        with (where / f"{name}.json").open("xb") as stream:
            stream.write(raw)
    except FileExistsError:
        pass
    return name


def read(folder: Path, name: str) -> dict | None:
    """One kept inventory, only when its bytes still have the digest it is named by."""
    try:
        if len(name) != 64 or any(c not in "0123456789abcdef" for c in name):
            return None
        path = Path(folder) / FOLDER / f"{name}.json"
        if path.stat().st_size > MAX_INVENTORY_BYTES:
            return None
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != name:
            return None
        from g6.core.decoder_limits import json_value

        held = json_value(raw)
        return held if isinstance(held, dict) else None
    except (OSError, ValueError, RecursionError, MemoryError):
        return None


def context_text(inventory: Inventory) -> str:
    """The compact inventory the agent is given: proposed requirements, assumptions, failure modes and what is not
    known, in at most ``MAX_CONTEXT_CHARS`` characters; "" when there is nothing to say."""
    shown = [one for one in inventory.items if one.valid]
    if not shown:
        return ""
    lines = [HEAD]
    for index, one in enumerate(shown, start=1):
        mark = "keep" if one.kind == "preserve" else "meet"
        origin = "stated in the task" if one.source == "explicit" else "inferred by a model"
        lines.append(f"{index}. [{mark}; {origin}] {one.text}")
    if inventory.assumptions:
        lines.append("Assumed: " + "; ".join(inventory.assumptions[:3]))
    modes = list(dict.fromkeys(one["failure_mode"] for one in inventory.hypotheses))
    if modes:
        lines.append("Ways this could fail, to check before stopping: " + ", ".join(modes) + ".")
    if inventory.questions:
        lines.append("Not known: " + " ".join(inventory.questions[:MAX_QUESTIONS]))
    if inventory.status != "complete":
        lines.append("This list is partial: G6 could not finish reading the task.")
    text = "\n".join(lines)
    return text if len(text) <= MAX_CONTEXT_CHARS else text[:MAX_CONTEXT_CHARS - 3].rstrip() + "..."


def session_folder(frame) -> Path:
    """The completion loop's folder for the frame's host session (``completion_hook.folder``: the same digest)."""
    from g6.core.storage import state_path

    return state_path("completion_loop", frame.session_id[:32])


def precoding_count(events) -> int:
    """How many valid, first-seen requirements were listed before any edit was observed: those of inventories whose
    event says no edit had been observed. A later inventory's additions after an edit are not pre-coding."""
    clean = {e.event_id for e in events if e.kind == "requirement_inventory"
             and e.data.get("first_edit_observed") is False}
    return sum(1 for e in events if e.kind == "intent_requirement" and e.data.get("inventory_event") in clean
               and e.data.get("valid") is True and "duplicate_of_event" not in e.data)


def _proposal(inventory: Inventory):
    """The contract the Stop review reads as proposals: the elicited one, with every listed requirement in it."""
    shown = [one for one in inventory.items if one.valid]
    met = list(dict.fromkeys(one.text for one in shown if one.kind != "preserve"))
    kept = list(dict.fromkeys(one.text for one in shown if one.kind == "preserve"))
    return inventory.contract.model_copy(update={"success_criteria": met, "non_goals": kept, "failure_criteria": []})


def chain(folder: Path, events) -> list:
    """The session's latest inventory event and those its artifact supersedes, oldest first."""
    held = sorted((e for e in events if e.kind == "requirement_inventory"), key=lambda e: e.data["seq"])
    found, name = [], held[-1].data["inventory_sha256"] if held else ""
    while name and len(found) < len(held):
        links = [e for e in held if e.data["inventory_sha256"] == name and e not in found]
        if not links:
            break
        found.extend(links)
        name = (read(folder, name) or {}).get("supersedes") or ""
    return sorted(found, key=lambda e: e.data["seq"])


def at_prompt(asked: dict | None, prompt: str, *, starting: bool, caller=None) -> str:
    """The prompt hook's call (the module's docstring): the text for the agent's context, "" for none. It needs the
    session frame the hook is using; it never raises and never holds the prompt past its bounds."""
    try:
        if not enabled() or not asked or not str(prompt).strip():
            return ""
        from g6.harness import control, session_frame
        from g6.harness.workflow import policy

        frame = session_frame.current() if policy.enabled()[0] else None
        if frame is None:
            return ""
        began = time.monotonic()
        root, task, base = Path(asked["repo"]), asked["task"], asked.get("base", "")
        events = frame._events()
        folder = session_folder(frame)
        if any(e.kind == "requirement_inventory" and e.task == frame.boundary.task for e in events):
            return ""     # derived once for a task as it stands: a replayed hook, or a later prompt that leaves
            #               the task as it was, asks no model again
        # A new task starts its own inventory. A prompt that adds to the task (the hook joined it to the task before
        # the loop began) is read once more, and what it adds goes into a superseding record after the earlier
        # items: the earlier inventory's file is never opened for writing.
        earlier = [] if starting else chain(folder, events)
        supersedes = earlier[-1].data["inventory_sha256"] if earlier else ""
        inventory = extend(read(folder, supersedes) if supersedes else None, _asked(frame, root, task, base, caller))
        raw, inventory = artifact(inventory, task=task, supersedes=supersedes)
        if not raw:
            return ""
        name = store(folder, raw)
        control.inventory(frame, inventory, inventory_sha256=name, events=events, chain=earlier, root=root, base=base,
                          deadline=began + WORK_S + RECORD_S)
        if any(one.valid for one in inventory.items):
            try:
                from g6.core import cloud_consent as cloud
                from g6.harness import premortem_store
                from g6.harness.completion_defaults import task_source

                with _scope(frame, root, task):
                    # The proposal comes from the task's text alone (what the one request was given), so that is
                    # the origin the Stop review reads back; saved with none, it would be refused as unrecorded.
                    cloud.record_sources((task_source(str(root), task),))
                    premortem_store.save(root, task, _proposal(inventory))
            except Exception:  # noqa: BLE001 - the Stop review then has no proposals from this prompt; nothing else changes
                pass
        # G6_HINTS=off turns delivery off: the inventory is kept and recorded, and nothing is added to the prompt.
        return "" if switched_off("G6_HINTS") else context_text(inventory)
    except Exception:  # noqa: BLE001 - optional context never prevents a prompt
        return ""


_PROVIDERS = {"claude_code": ("anthropic:claude_code", "claude"), "codex": ("openai:codex", "codex")}


def _scope(frame, root: Path, task: str):
    from contextlib import nullcontext

    provider = _PROVIDERS.get(frame.client)
    if provider is None:
        return nullcontext()
    from g6.harness.completion_defaults import client_scope

    return client_scope(provider[0], str(root), task)


def _asked(frame, root: Path, task: str, base: str, caller) -> Inventory:
    """A new task's inventory, with the one intent request under the calling client's own scope and the prompt's
    own allowance (``shared_budget.PROMPT``: one request, no test run). An unknown client is asked nothing, and
    with no model to ask no allowance is opened."""
    provider = _PROVIDERS.get(frame.client)
    if provider is None:
        return derive(root, task, base, ask=False, why="the calling client is not one G6 knows a model for")
    from g6.harness import verification_proposer
    from g6.harness.completion_defaults import task_source
    from g6.harness.shared_budget import PROMPT, SharedBudget

    with _scope(frame, root, task):
        try:
            caller = caller if caller is not None else verification_proposer.default_caller()
            why = ("model calls are disabled by G6_DISABLE_LLM" if os.environ.get("G6_DISABLE_LLM")
                   else verification_proposer.unavailable(caller))
        except Exception as exc:  # noqa: BLE001 - as the Stop review reads the same failure
            why = "the configured model cannot be used: " + " ".join(str(exc).split())[:300]
        if why:
            return derive(root, task, base, ask=False, why=why)
        sources = (task_source(str(root), task),)
        try:
            budget = SharedBudget(PROMPT, frame.boundary, scope="prompt")
            with budget.work(minimum_seconds=0.0, cleanup_confirmed=True):
                return derive(root, task, base, caller=caller, budget=budget, family=provider[1], sources=sources)
        except Exception as exc:  # noqa: BLE001 - the meter refused or the request failed: the explicit items stand
            return derive(root, task, base, ask=False,
                          why="the prompt's allowance refused the request: " + " ".join(str(exc).split())[:200])
