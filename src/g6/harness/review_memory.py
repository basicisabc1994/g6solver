# SPDX-License-Identifier: Apache-2.0
"""What a review keeps and reuses: retrieval before the checks run, intake and tallies after they ran.

Everything here is a proposal under custody. A retained check is rerun before it says anything, and its result has
only the authority its own class earned; being retained, retrieved, ranked or consolidated grants none. A learned
item never edits a check in place (a replay adds a version with its parent), and nothing here judges the work that
produced it: intake reads only rows that their own receipts admit again, the replay selection stays ``proposed`` at
A0, and the routing policy is used only when a frozen admission names it.

Zero model calls. Every write needs the checked session frame's ``learning_allowed()``; ``G6_LEARNING=off`` stops
intake and retrieval, ``G6_LEARNED_ROUTER=off`` stops policy use. A failure in this module falls back to the
ordinary cold review: it never raises into a review and never adds a reason to one.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import time
import uuid
from collections import Counter
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from types import MappingProxyType

from g6.core.decoder_limits import json_value as _decode_json
from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.core.ledger import LedgerError, digest
from g6.core.storage import state_path
from g6.harness import outcome_history

LETS_THROUGH = (ExecutionInterrupted, ContainmentFailure)
#: At most this many base and patch attempts of retained checks in one review (five checks, two sides each).
ATTEMPTS = 10
#: Consolidation: once per this many completed review invocations in a home, within these bounds.
CONSOLIDATE_EVERY, CONSOLIDATE_ENTRIES, CONSOLIDATE_RECEIPTS, CONSOLIDATE_SECONDS = 5, 100, 10, 30.0
#: The most events of one kind a review writes from here (the record re-reads its run on each append).
MAX_EVENTS = 10
MAX_SOURCE_BYTES = 1024 * 1024
MAX_SYMBOLS, MAX_FEATURES, MAX_MODULES = 20, 64, 20
MAX_POLICY_BYTES = 1024 * 1024
STATE_SCHEMA, SCOPE_SCHEMA, POLICY_SCHEMA = 'g6.review_memory/1', 'g6.learning_scope/1', 'g6.mode_policy/1'
OBJECTIVE = 'cost_subject_to_catch_and_acceptance'
_ORDER = {'symbol': 0, 'module': 1, 'structure': 2, 'none': 3}
_DATA = Path(__file__).with_name('data')
#: The frozen fast or slow policy and its calibration, product data shipped with a release. Absent here: untrained.
POLICY_PATH, CALIBRATION_PATH = _DATA / 'mode_policy.json', _DATA / 'mode_policy_calibration.json'
#: The identities a release freezes for its admitted policy (``signal_admission.Expected``). None in this release:
#: no tuning artifact has been admitted through the improvement gate, so every policy file reads as untrained.
POLICY_EXPECTED = None
_SCOPE = ContextVar('g6_review_memory_scope', default='')
_BUILD: list[str] = []


def _hex(value) -> bool:
    return type(value) is str and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


# ---------------------------------------------------------------- identity: build, scope, state

def build_sha256() -> str:
    """The writer's build: G6's version and the bytes of the modules that record and admit learning. A digest of
    what runs here, not a git commit and not a signature."""
    if not _BUILD:
        from g6 import __version__
        from g6.distill import acceptance_gate, intake

        parts = [hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
                 for module in (outcome_history, intake, acceptance_gate)]
        parts.append(hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
        _BUILD.append(digest(['g6.build.v1', __version__, parts]))
    return _BUILD[0]


def build_label() -> str:
    from g6 import __version__

    return f'g6-{__version__}+{build_sha256()[:16]}'


@contextmanager
def use_scope(scope_id: str):
    """The trusted bootstrap's own scope identity for this work (Python only), in place of the home's."""
    if not _hex(scope_id):
        raise ValueError('a scope identity is a SHA-256 digest')
    token = _SCOPE.set(scope_id)
    try:
        yield scope_id
    finally:
        _SCOPE.reset(token)


def _index(name: str) -> Path:
    return state_path('evidence', 'index', name)


def _read_json(path: Path, schema: str, limit: int = MAX_POLICY_BYTES):
    try:
        with path.open('rb') as stream:
            raw = stream.read(limit + 1)
        value = _decode_json(raw.decode('utf-8')) if len(raw) <= limit else None
    except LETS_THROUGH:
        raise
    except (OSError, ValueError, RecursionError, MemoryError):
        return None
    return value if isinstance(value, dict) and value.get('schema') == schema else None


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(f'{path.name}.{uuid.uuid4().hex}.tmp')
    with scratch.open('w', encoding='utf-8', newline='\n') as stream:
        stream.write(json.dumps(value, sort_keys=True, allow_nan=False) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(scratch, path)


def scope_id(*, create: bool = False) -> str:
    """This home's learning scope: an opaque identity made once from random bytes, never from a task's words, a
    repository's likeness or an arm's name. A new home has none until its first permitted learning write; a copied
    home keeps its source's. ``use_scope`` replaces it for a custodian's own binding."""
    if _SCOPE.get():
        return _SCOPE.get()
    path = _index('learning_scope.json')
    found = _read_json(path, SCOPE_SCHEMA, 4096)
    if found is None and create and not outcome_history.learning_reason():
        from g6.workforce import receipt_store

        with receipt_store._locked(path):
            found = _read_json(path, SCOPE_SCHEMA, 4096)
            if found is None:
                found = {'schema': SCOPE_SCHEMA, 'nonce': uuid.uuid4().hex + uuid.uuid4().hex}
                _write_json(path, found)
    nonce = (found or {}).get('nonce')
    return digest(['g6.learning_scope.v1', nonce]) if type(nonce) is str and nonce else ''


def _state() -> dict:
    found = _read_json(_index('review_memory.json'), STATE_SCHEMA) or {}
    return {'schema': STATE_SCHEMA, 'invocations': found.get('invocations') if type(found.get('invocations')) is int
            else 0, 'consolidated': found.get('consolidated') if type(found.get('consolidated')) is int else 0,
            'pending': [one for one in found.get('pending', []) if _hex(one)][:50] if isinstance(
                found.get('pending'), list) else [],
            'tallies': found.get('tallies') if isinstance(found.get('tallies'), dict) else {}}


@contextmanager
def _updating():
    """Read, change and write this home's small counter file under its lock."""
    from g6.workforce import receipt_store

    path = _index('review_memory.json')
    with receipt_store._locked(path):
        state = _state()
        yield state
        _write_json(path, state)


def _frame():
    from g6.harness import session_frame

    return session_frame.current()


def _allowed(frame) -> bool:
    """The frame's protected permission, asked again before each learning write. No frame is a hold."""
    try:
        return bool(os.environ.get('G6_LEARNING', '').strip().lower() != 'off' and frame is not None
                    and frame.learning_allowed() is True)
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - a permission that cannot be read is a hold
        return False


def _write(frame, kind: str, data: dict):
    from g6.harness import session_frame

    return session_frame.write(frame.boundary, kind, data)


def _stored(result) -> bool:
    return result is not None and result.status in ('written', 'duplicate') and _hex(result.event_id)


# ---------------------------------------------------------------- symbols and ranking

def _dotted(node) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return '.'.join(reversed(parts))
    return parts[0] if parts else ''


_FLOW = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith, ast.Return, ast.Raise,
         ast.Yield, ast.YieldFrom, ast.Await, ast.Assert, ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp,
         ast.GeneratorExp, ast.Delete, ast.Global, ast.Nonlocal, ast.Subscript, ast.Starred, ast.JoinedStr)


def _features(node) -> list[str]:
    """A definition's typed features: its operators and control forms (counted, each count capped at four) and the
    names it calls. Structure, not meaning: two bodies with one shape are not thereby equivalent."""
    counts, calls = Counter(), set()
    for child in ast.walk(node):
        if isinstance(child, (ast.operator, ast.cmpop, ast.boolop, ast.unaryop)):
            counts['op:' + type(child).__name__] += 1
        elif isinstance(child, _FLOW):
            counts['cf:' + type(child).__name__] += 1
        elif isinstance(child, ast.Call):
            name = _dotted(child.func)
            if name:
                calls.add('api:' + name[:80])
    found = {f'{name}#{index}' for name, count in counts.items() for index in range(min(count, 4))}
    return sorted(found | calls)[:MAX_FEATURES]


def module_symbols(source: str, module: str) -> dict[str, dict]:
    """The functions, classes and methods one module defines at its top and class levels: qualified name to the
    digest of its signature's syntax tree, its kind and its typed features. Unparseable text defines nothing."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return {}
    found: dict[str, dict] = {}

    def visit(body, prefix):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found[prefix + node.name] = {'signature': _sha(ast.dump(node.args)), 'features': _features(node),
                                             'kind': 'method' if prefix else 'function'}
            elif isinstance(node, ast.ClassDef):
                bases = [ast.dump(base) for base in node.bases]
                found[prefix + node.name] = {'signature': _sha('class:' + json.dumps(bases)), 'features': [],
                                             'kind': 'class'}
                if not prefix:
                    visit(node.body, node.name + '.')

    visit(tree.body, '')
    return found


def symbol_key(repository: str, module: str, qualname: str, signature: str) -> str:
    return digest(['g6.symbol_key.v1', repository, module, qualname, signature])


class _Tree:
    """Bounded, cached reads of a working tree's Python modules, for one ranking or one recording."""

    def __init__(self, root):
        self.root, self.cache = Path(root), {}

    def defined(self, module: str) -> dict | None:
        """The module's symbols, or None when it is not a readable regular Python file inside the tree."""
        if module not in self.cache:
            found = None
            # ``module`` may be a name git listed (a ``str`` that only compares, and is never formatted): its path is
            # the disk rule's, so a name the system would read as another file's is not opened.
            if len(self.cache) < 200 and isinstance(module, str) and module.endswith('.py'):
                try:
                    path = outcome_history.module_path(self.root, module)
                    if (path is not None and path.is_file() and not path.is_symlink()
                            and path.stat().st_size <= MAX_SOURCE_BYTES
                            and path.resolve().is_relative_to(self.root.resolve())):
                        found = module_symbols(path.read_bytes().decode('utf-8'), module)
                except LETS_THROUGH:
                    raise
                except (OSError, UnicodeError, ValueError):
                    found = None
            self.cache[module] = found
        return self.cache[module]


def _names(source: str) -> set[str]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(alias.name.split('.')[-1] for alias in node.names)
    return names


def imported_modules(root, source: str) -> list[str]:
    """The files of this tree a check's import statements name, resolved by path only (``a.b`` is ``a/b.py`` or
    ``a/b/__init__.py``, at the root or under ``src``). Nothing is imported or run."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module)
            names.update(f'{node.module}.{alias.name}' for alias in node.names)
    found, root = [], Path(root)
    for name in sorted(names)[:200]:
        if not all(part.isidentifier() for part in name.split('.')):
            continue
        for prefix in ('', 'src/'):
            for candidate in (f"{prefix}{name.replace('.', '/')}.py", f"{prefix}{name.replace('.', '/')}/__init__.py"):
                try:
                    if candidate not in found and (root / candidate).is_file():
                        found.append(candidate)
                except OSError:
                    continue
    return found[:MAX_MODULES]


def referenced(root, repository: str, modules, source: str) -> tuple[list[dict], list[str]]:
    """The symbols of ``modules`` that a check's own syntax tree names, read statically, with their keys
    (repository identity, module, qualified name, signature digest), and the union of their typed features."""
    names, tree = _names(source), _Tree(root)
    symbols, features = [], set()
    for module in sorted(set(modules))[:MAX_MODULES]:
        for qualname, found in sorted((tree.defined(module) or {}).items()):
            if qualname.split('.')[-1] in names and len(symbols) < MAX_SYMBOLS:
                symbols.append({'key': symbol_key(repository, module, qualname, found['signature']),
                                'module': module, 'qualname': qualname, 'signature': found['signature']})
                features.update(found['features'])
    return symbols, sorted(features)[:MAX_FEATURES]


def rank(history, change) -> list[dict]:
    """The retained rows, best first: exact symbol keys of this repository, then module overlap, then structural
    overlap of rows whose symbols this tree still defines, then recency, then the row's digest. Within a class a row
    of this repository comes before a carried one, whatever its score. ``none`` (no overlap) is last.

    The structural score is the Jaccard overlap of typed feature sets (zero for an empty union). It orders
    candidates; it is not a confidence that a check is right, and it claims no equivalence between renamed APIs.
    """
    rows = list(enumerate(history.retained))
    by_digest = {digest(row): row for row in history.rows}
    changed = set(change.files)
    try:
        tree = _Tree(change.repo)
        current = set()
        for module in sorted(rel for rel in changed if rel.endswith('.py'))[:MAX_MODULES]:
            for found in (tree.defined(module) or {}).values():
                current.update(found['features'])
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - symbols unread: module overlap and recency still order the rows
        tree, current = None, set()
    items = []
    for index, row in rows:
        custody = outcome_history._read_custody(row)
        own = row.get('repository_id', history.repository) == history.repository
        match, score, hits = 'none', 0.0, 0
        # A rerun may no longer resolve its guard. Its authenticated parents still name it; keep the newest
        # signature for each name, without rewriting any row's custody or dropping an absent guard on the next review.
        guarded = {}
        for ancestor in outcome_history._lineage(row, by_digest) if tree else ():
            prior = outcome_history._read_custody(ancestor)
            prior_symbols = prior.get('symbols')
            for one in prior_symbols if isinstance(prior_symbols, list) else ():
                if isinstance(one, dict) and all(type(one.get(key)) is str
                                                for key in ('key', 'module', 'qualname', 'signature')):
                    guarded.setdefault((one['module'], one['qualname']), one)
        symbols = list(guarded.values())[:MAX_SYMBOLS]
        # The modules a check is bound to: its resolved symbols' files; with none, the files its row names (which
        # for a check without a resolvable import are only the files that had changed when it last ran).
        overlap = len(({one['module'] for one in symbols} or set(row.get('modules', []))) & changed)
        resolved, missing_symbols, missing_modules = [], [], []
        from g6.workforce.repo_tests import shown_name

        if symbols:
            present = [one for one in symbols if tree.defined(one['module']) is not None]
            resolved = [one for one in present if one['qualname'] in tree.defined(one['module'])]
            missing_symbols = sorted({shown_name(one['module']) + '::' + shown_name(one['qualname'])
                                      for one in symbols if one not in resolved})
            hits = sum(own and one['module'] in changed and one['key'] == symbol_key(
                history.repository, one['module'], one['qualname'],
                tree.defined(one['module'])[one['qualname']]['signature']) for one in resolved)
        else:
            # Legacy rows have no symbol custody. Their exercised files still name an absent guard.
            missing_modules = sorted({shown_name(module) for module in row.get('modules', [])
                                      if (path := outcome_history.module_path(change.repo, module)) is not None
                                      and not path.is_file()})
        if hits:
            match = 'symbol'
        elif overlap:
            match = 'module'
        elif resolved:
            theirs = {one for one in custody.get('structure', []) if type(one) is str}
            union = theirs | current
            score = round(len(theirs & current) / len(union), 6) if union else 0.0
            if score > 0:
                match = 'structure'
        items.append({'row': row, 'digest': digest(row), 'match': match, 'score': score,
                      'missing_symbols': missing_symbols, 'missing_modules': missing_modules,
                      'key': (_ORDER[match], not own, -hits, -overlap, -score, -index)})
    return sorted(items, key=lambda item: (*item['key'], item['digest']))


def row_custody(change, check, row: dict) -> dict:
    """The additive provenance of a new outcome row, or nothing when no checked session frame names the task."""
    frame = _frame()
    scope = scope_id(create=True) if frame is not None else ''
    if frame is None or not scope or not _hex(frame.boundary.task):
        return {}
    source = str(check.source or '')
    # Bound through the files the check's own imports name; only a check with no resolvable import falls back to
    # the changed files its row lists.
    symbols, structure = referenced(change.repo, row['repository_id'],
                                    imported_modules(change.repo, source) or row.get('modules', []), source)
    return {'custody': {'v': 1, 'scope_id': scope, 'origin_task_id': frame.boundary.task,
                        'build_sha256': build_sha256(), 'source_class': 'executed_public',
                        'symbols': symbols, 'structure': structure}}


# ---------------------------------------------------------------- retrieval

class _Attempts:
    """The run allowance of one review's retained checks: at most ``ATTEMPTS``, each reserved on the caller's
    budget when one was given, so reuse spends the same deadline and run cap as every other check."""

    def __init__(self, budget):
        self.budget, self.used, self._ticket = budget, 0, ''

    def settle(self) -> None:
        if self._ticket and self.budget is not None:
            try:
                self.budget.settle_run(self._ticket, cleanup_confirmed=True)
            except LETS_THROUGH:
                raise
            except Exception:  # noqa: BLE001 - the meter keeps the attempt as unsettled
                pass
        self._ticket = ''

    def __call__(self) -> bool:
        self.settle()   # the run before this one returned to its caller
        if self.used >= ATTEMPTS:
            return False
        if self.budget is not None:
            try:
                self._ticket = self.budget.reserve_run(minimum_seconds=0.0)
            except LETS_THROUGH:
                raise
            except Exception:  # noqa: BLE001 - spent time or runs: nothing more is started
                return False
        self.used += 1
        return True


class Retained(list):
    """The retained checks a review reruns, as a list, with their ``origins``, what was ``skipped`` and why, each
    ranked candidate's retrieval record, and the ``attempts`` allowance the search asks before every run."""

    def __init__(self, checks=(), origins=None, skipped=(), candidates=(), budget=None):
        super().__init__(checks)
        self.origins, self.skipped = dict(origins or {}), list(skipped)
        self.candidates, self.attempts = list(candidates), _Attempts(budget)
        self.events: dict[str, str] = {}


def retained(change, budget=None, *, requirement: str = '', scope_manifest=None) -> Retained:
    """Before the checks are chosen: this change's retained checks, ranked and validated again, at most five.

    ``budget``: the review's ``SharedBudget``, when the caller enforces one: each attempt then reserves a run on
    it. Omitted, only the ten-attempt cap and the review's own deadline bound the reruns (the open review's meter
    observes and is not charged here). Nothing runs here and no model is called; a check comes back as its exact
    stored bytes or not at all. ``scope_manifest`` is
    a Python-only argument from the trusted bootstrap (``outcome_history.ScopeManifest``): no tool or model field
    reaches it. Each validated candidate is recorded as ``memory_retrieved``."""
    checks, origins, skipped, candidates = outcome_history._retrieve(
        change, requirement or 'retained', scope_manifest=scope_manifest)
    found = Retained(checks, origins, skipped, candidates, budget)
    try:
        frame = _frame()
        scope = scope_id()
        if candidates and scope and _allowed(frame):
            for one in candidates[:MAX_EVENTS]:
                result = _write(frame, 'memory_retrieved', dict(
                    entry_sha256=one['entry_sha256'], check_sha256=one['check_sha256'], rank=one['rank'],
                    match=one['match'], score=one['score'], admitted=one['admitted'], reason=one['reason'],
                    scope_id=scope))
                if _stored(result):
                    found.events[one['check']] = result.event_id
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - an unrecorded retrieval still reruns its checks
        pass
    return found


# ---------------------------------------------------------------- after execution: intake, reuse, tallies

def failure_of(row: dict, *, round_number: int = 1):
    """One authenticated reproduced-defect row as the failure record and context its intake takes. ``independent``
    here means only that G6 observed the execution itself: it is not an independent truth label, and not another
    model family's judgement. The cause is not classified: it stays a named ``other``."""
    from g6.distill.intake import EventContext
    from g6.distill.records import Evidence, FailureRecord

    # The row is read against its own receipts again, here: its stored classification alone establishes nothing.
    if (not isinstance(row, dict) or row.get('classification') not in outcome_history.REPRODUCED
            or not outcome_history._admitted(row, row.get('repository_id'))):
        raise ValueError('not an authenticated reproduced defect')
    body = outcome_history._receipt(row) or {}
    ident, custody = digest(row), outcome_history._read_custody(row)
    origin = row.get('origin') if type(row.get('origin')) is str and row.get('origin') else 'proposed'
    kept = {'v': 1, 'row': ident, 'repository_id': row['repository_id'], 'check_sha256': row['check']['sha256'],
            'receipt': row['receipt'], 'classification': row['classification'], 'origin': origin,
            'source_class': 'executed_public',
            **{key: custody[key] for key in ('scope_id', 'origin_task_id') if _hex(custody.get(key))},
            **({'base_receipt': row['base_receipt']} if _hex(row.get('base_receipt')) else {})}
    evidence = [Evidence(kind='outcome_row', digest=ident, receipt='outcome:' + row['repository_id']),
                Evidence(kind='check_source', digest=row['check']['sha256'], receipt='sha256'),
                *(Evidence(kind=kind, digest=row[key], receipt='local:test-receipt:' + row[key])
                  for kind, key in (('test_receipt', 'receipt'), ('base_receipt', 'base_receipt'))
                  if _hex(row.get(key)))]
    family, other = 'check:' + origin, f'unclassified reproduced defect ({origin} check)'
    when = body.get('finished_at') if type(body.get('finished_at')) is str and body['finished_at'].strip() else ''
    record = FailureRecord(kind='missed_defect', family=family, source='outcome_history', observed_by='independent',
                           case_ref=ident, split='training', evidence=evidence, finding_class='other',
                           met_before=[], g6_commit=build_label(), observed_at=when or 'not recorded',
                           provenance={'custody': kept})
    context = EventContext(event_id=ident, family=family, loop='outcome_history:' + row['repository_id'],
                           round=max(1, round_number), finding_class='other', other=other,
                           g6_commit=build_label(), observed_at=when or 'not recorded')
    return record, context


def intake(row: dict, *, round_number: int = 1) -> tuple[str, str]:
    """Durable intake of one row: (``saved`` | ``duplicate`` | ``rejected`` | ``error``, the record's id or '').
    A second intake of the same source event returns the first record; the same event with other custody is
    refused and nothing is replaced."""
    from g6.distill.intake import FailureIntake
    from g6.distill.ledger import failure_writer

    try:
        record, context = failure_of(row, round_number=round_number)
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - not an authenticated reproduction: no entry
        return 'rejected', ''
    try:
        with failure_writer():
            taker = FailureIntake()
            known = any(old.provenance.get('channel') == 'execution'
                        and old.provenance.get('event_id') == context.event_id for old in taker.failures.list())
            stored = taker.execution(record, context)
        return ('duplicate' if known else 'saved'), stored.record_id
    except LETS_THROUGH:
        raise
    except LedgerError as exc:
        return ('rejected' if 'conflicting replay' in str(exc) else 'error'), ''
    except Exception:  # noqa: BLE001 - retried at the next entry
        return 'error', ''


def _check_events(frame) -> dict[tuple[str, str], str]:
    """(check digest, side) to the newest ``check_recorded`` event of this session's record."""
    found = {}
    for event in sorted(frame._events(), key=lambda e: e.data['seq']):
        if event.kind == 'check_recorded':
            found[event.data['check_sha256'], event.data['side']] = event.event_id
    return found


def _request_events(frame) -> list[str]:
    invocation = frame.boundary.invocation_id
    return [e.event_id for e in sorted(frame._events(), key=lambda e: e.data['seq'])
            if e.kind == 'request_observed' and e.data.get('stage') == 'settled'
            and (not invocation or e.data.get('invocation_id') == invocation)][-50:]


def _cell(change, task: str, tree: _Tree) -> str:
    """The fixed W2 feature cell of this change. Oracle bits are not inferred: the mask is zero."""
    from g6.harness import control_data

    python = [rel for rel in change.files if rel.endswith('.py')]
    kinds = {found['kind'] for rel in python[:MAX_MODULES] for found in (tree.defined(rel) or {}).values()} - {'class'}
    return control_data.feature_cell(
        'python' if python and len(python) == len(change.files) else 'other',
        'module' if not kinds else 'mixed' if len(kinds) > 1 else kinds.pop(), 'unknown',
        control_data.risk(task), 0)[0]


_TALLY = {'counterexample': 'reproduced', 'defect_detected': 'reproduced', 'not_refuted': 'passed',
          'unconfirmed_failure': 'failed', 'fails_on_base_too': 'failed', 'check_error': 'error'}
_REUSED = {'counterexample': 'finding', 'defect_detected': 'finding', 'not_refuted': 'passed',
           'unconfirmed_failure': 'error', 'fails_on_base_too': 'error', 'check_error': 'error',
           'stale': 'stale', 'skipped': 'not_run'}


def after_execution(frame, results) -> None:
    """After a review's authenticated runs: intake, reuse and tally records, the cost line and, once per five
    invocations, consolidation. ``results``: ``change``, ``search`` (the retained and proposed checks' ``Search``, or
    None), ``runs`` (the review's run records), ``retrieval`` (what ``retained`` returned, or None), ``task``.

    With learning held this writes nothing at all. It never raises into the review and never changes its reply."""
    retrieval = results.get('retrieval') if isinstance(results, Mapping) else None
    try:
        if isinstance(retrieval, Retained):
            retrieval.attempts.settle()
        if isinstance(results, Mapping) and _allowed(frame):
            _after(frame, results, retrieval if isinstance(retrieval, Retained) else Retained())
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - learning is optional; the review stands as it was
        pass


def _after(frame, results, retrieval: Retained) -> None:
    change, search = results['change'], results.get('search')
    scope = scope_id(create=True)
    if not scope:
        return
    with _updating() as state:
        state['invocations'] += 1
        round_number, pending = state['invocations'], list(state['pending'])
    history = outcome_history.read(change.repo)
    by_digest = {digest(row): row for row in history.rows}
    receipts = {run.get('receipt') for run in results.get('runs') or () if isinstance(run, Mapping)}
    outcomes = list(search.outcomes) if search is not None else []
    receipts |= {patch.get('receipt') for _, _, patch, *_ in outcomes if isinstance(patch, Mapping)}
    receipts.discard(None)
    receipts.discard('')
    mine = {ident: row for ident, row in by_digest.items() if row.get('receipt') in receipts}
    events = _check_events(frame)
    tree = _Tree(change.repo)
    cell = _cell(change, str(results.get('task') or ''), tree)

    # 1. intake: this review's authenticated reproductions, and the ones an earlier entry could not save. A
    # rerun that reproduces a defect already taken in is the same failure seen again (a tally below); one that
    # reproduces after its last run passed is a new failure.
    def fresh(row):
        reference = outcome_history._read_custody(row).get('parent_row')
        parent = by_digest.get(reference) if type(reference) is str else None
        return parent is None or parent['classification'] not in outcome_history.REPRODUCED

    wanted = [ident for ident in pending if ident in by_digest]
    wanted += [ident for ident, row in mine.items()
               if row['classification'] in outcome_history.REPRODUCED and fresh(row) and ident not in wanted]
    unsaved, novel = [ident for ident in pending if ident not in by_digest], []   # another repository's: kept
    for ident in wanted[:MAX_EVENTS]:
        row = by_digest[ident]
        if not _allowed(frame):
            unsaved.append(ident)
            continue
        status, record_id = intake(row, round_number=round_number)
        if status == 'error':
            unsaved.append(ident)
        if status == 'saved' and row.get('origin') != 'retained':
            novel.append(row)
        custody = outcome_history._read_custody(row)
        data = dict(source_event=events.get((row['check']['sha256'], 'patch'), ident),
                    check_sha256=row['check']['sha256'], source_class='executed_public',
                    finding_class='kept' if row.get('origin') == 'retained' else 'other', status=status,
                    build_sha256=build_sha256())
        if _hex(row.get('receipt')):
            data['receipt_sha256'] = row['receipt']
        if _hex(record_id):
            data['failure_sha256'] = record_id
        if _hex(custody.get('origin_task_id')):
            data['origin_task_id'] = custody['origin_task_id']
        _write(frame, 'failure_captured', data)
    unsaved += wanted[MAX_EVENTS:]

    # 2. reuse: a retained check counts as executed only with its own completed current receipt
    current = {(row['check']['sha256'], row.get('receipt')): row for row in mine.values()}
    activities = [a for a in (search.activities if search is not None else ()) if a.get('origin') == 'retained']
    patch_receipt = {one.id: (patch.get('receipt', '') if isinstance(patch, Mapping) else '')
                     for one, _, patch, *_ in outcomes}
    executed, findings, repaired, seconds, whole = set(), 0, 0, 0.0, True
    for activity in activities[:MAX_EVENTS]:
        sha = activity.get('sha256', '')
        row = current.get((sha, patch_receipt.get(activity.get('check'), '')))
        complete = row is not None
        result = _REUSED.get(row['classification'] if complete else activity.get('result'), 'error')
        if not complete and result in ('passed', 'finding'):
            result = 'error'   # a run without its completed receipt establishes neither
        seconds += float(activity.get('seconds') or 0.0)
        whole = whole and (complete or result in ('not_run', 'stale'))
        if complete:
            executed.add(sha)
            findings += result == 'finding'
            repaired += result == 'passed'
        candidate = next((c for c in retrieval.candidates if c['check'] == activity.get('check')), None)
        retrieved, checked = retrieval.events.get(activity.get('check'), ''), events.get((sha, 'patch'), '')
        if candidate and _hex(candidate['origin_task_id']) and retrieved and checked and _hex(sha):
            _write(frame, 'memory_reused', dict(retrieval_event=retrieved, check_event=checked, check_sha256=sha,
                                                result=result, complete=complete,
                                                origin_task_id=candidate['origin_task_id']))

    # 3. tallies: executed cases only. These count runs; they are not correctness and not calibration.
    counted, written = Counter(), 0
    for one, _, patch, _, classification, origin, _ in outcomes:
        sha = _sha(str(one.source or ''))
        if (sha, patch.get('receipt') if isinstance(patch, Mapping) else None) not in current:
            continue
        names = ['attempt', 'repaired' if origin == 'retained' and classification == 'not_refuted'
                 else _TALLY.get(classification, 'error')]
        counted.update(names)
        source = events.get((sha, 'patch'))
        if source and written < MAX_EVENTS:
            written += 1
            _write(frame, 'competence_tally', dict(scope_id=cell, source_event=source, tally=names[1],
                                                   source='execution'))
    matched = any(c['admitted'] and c['match'] in ('symbol', 'module') for c in retrieval.candidates)
    for row in novel if not matched else ():
        # A reproduced defect in code no retained check covered: a capability-gap seed, by digest only.
        counted['gap'] += 1
        source = events.get((row['check']['sha256'], 'patch'))
        if source and written < MAX_EVENTS:
            written += 1
            _write(frame, 'competence_tally', dict(scope_id=cell, source_event=source, tally='gap',
                                                   source='execution'))

    # 4. the cost line refers to the meter's own request events; it adds no cost of its own
    new_checks = {row['check']['sha256'] for row in mine.values() if row.get('origin') != 'retained'}
    _write(frame, 'memory_cost', dict(
        distinct_retrieved=len({c['check_sha256'] for c in retrieval.candidates}), distinct_executed=len(executed),
        reused_findings=findings, repaired_same_check=repaired, new_checks=len(new_checks),
        request_events=_request_events(frame), seconds=round(seconds, 3), complete=bool(whole)))
    # What the router may read, as it stands: admitted or untrained. Whether a review used it is the router's
    # own record to write, not this one's.
    policy = routing_policy()
    _write(frame, 'routing_policy', dict(
        policy_sha256=policy['policy_sha256'], dataset_sha256=policy['dataset_sha256'], version=policy['version'],
        trials=policy['trials'], status='admitted', objective=OBJECTIVE) if policy is not None else dict(
        policy_sha256=digest(['g6.mode_policy.untrained.v1']), dataset_sha256=digest(['g6.mode_policy.no_dataset.v1']),
        version=0, trials=0, status='untrained', objective=OBJECTIVE))

    due = False
    if _allowed(frame):
        with _updating() as state:
            state['pending'] = list(dict.fromkeys(unsaved))[:50]
            tallies = state['tallies'].setdefault(cell, {})
            for name, count in counted.items():
                tallies[name] = int(tallies.get(name, 0)) + count
            tallies['seconds'] = round(float(tallies.get('seconds', 0.0)) + seconds, 3)
            due = state['invocations'] - state['consolidated'] >= CONSOLIDATE_EVERY
            if due:
                state['consolidated'] = state['invocations']
    if due:
        consolidate(frame, change.repo)


# ---------------------------------------------------------------- consolidation

def _judge(row: dict) -> str:
    """The digest of the canonical original judge descriptor: the stored judging, or the default reading."""
    check = row['check']
    return digest({'judging': check.get('judging'), 'observation': check.get('observation') is not None,
                   'refuted_by_difference': bool(check.get('refuted_by_difference')),
                   'template': bool(check.get('template_instance'))})


def consolidate(frame, root, *, clock=time.monotonic) -> dict:
    """One bounded, deterministic pass over this repository's newest admitted rows; no model call and no run.

    Rows of one check with one judge, source class and scope are one method. Its consistency evidence is the
    receipts of the replays reviews already ran: a method whose newest replay did not complete is held and its
    selection head stays as it was. A changed expectation for the same test is a separate proposed entry, never a
    replacement. Each published version is ``proposed`` at A0 and names its parent."""
    from g6.distill import acceptance_gate
    from g6.distill.ledger import Stores
    from g6.distill.records import FailureRecord
    from g6.harness import memory_manifest

    started, counts, status = clock(), Counter(), 'complete'
    scope = scope_id()
    if not scope or not _allowed(frame):
        return {}   # held, or a home with no scope yet: nothing is read, published or recorded
    home = memory_manifest.HomeScope(state_path('evidence').parent, scope)
    before = memory_manifest.snapshot(home)
    memory_manifest.record(frame.boundary, before, 'before')
    try:
        history = outcome_history.read(root)
        rows = list(history.rows[-CONSOLIDATE_ENTRIES:])
        counts['examined'] = len(rows)
        methods: dict[tuple, list[dict]] = {}
        for row in rows:
            custody = outcome_history._read_custody(row)
            if custody.get('scope_id') != scope:
                counts['skipped'] += 1   # a row without this scope's custody stays local history
                continue
            methods.setdefault((row['check']['sha256'], _judge(row), custody.get('source_class', '')), []).append(row)
        failures: dict[str, list[str]] = {}   # each check's stored intake records, oldest first
        for one in Stores().for_model(FailureRecord).list():
            kept = one.provenance.get('custody')
            if one.source == 'outcome_history' and one.split == 'training' and isinstance(kept, dict):
                failures.setdefault(kept.get('check_sha256'), []).append(one.record_id)
        tests: dict[tuple, set] = {}
        for (sha, _, _), members in methods.items():
            tests.setdefault((members[-1]['check']['file'], outcome_history._selector(members[-1])), set()).add(sha)

        def first(item):   # selective encoding: reproduced methods with symbols first, then newest
            (sha, judge, source_class), members = item
            reproduced = [m for m in members if m['classification'] in outcome_history.REPRODUCED]
            return (not reproduced, not any(outcome_history._read_custody(m).get('symbols') for m in members),
                    -rows.index(members[-1]), sha, judge, source_class)

        validated = 0
        for (sha, judge, _), members in sorted(methods.items(), key=first):
            reproduced = [m for m in members if m['classification'] in outcome_history.REPRODUCED][-5:]
            counts['grouped'] += len(members) - 1
            if not reproduced:
                counts['skipped'] += 1
                continue
            needed = sum(1 + bool(m.get('base_receipt')) for m in reproduced)
            if clock() - started > CONSOLIDATE_SECONDS or validated + needed > CONSOLIDATE_RECEIPTS:
                status = 'partial'
                break
            validated += needed
            newest = members[-1]
            contradicted = len(tests[newest['check']['file'], outcome_history._selector(newest)]) > 1
            if newest['classification'] == 'check_error':
                answer = acceptance_gate.ReplaySelection('held', 'the newest replay did not complete')
            else:
                answer = acceptance_gate.publish_replay_selection(
                    scope_id=scope, rows=reproduced, judge_descriptor_digest=judge,
                    failures=failures.get(sha, [])[-5:],
                    derivation_digest=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    created_at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                    learning_allowed=lambda: _allowed(frame))
            if answer.status == 'published':
                counts['superseded'] += answer.previous is not None
                entry = answer.entry
                data = dict(entry_sha256=entry.entry_id, parents=list(entry.parents), version=entry.version,
                            status='proposed', form='replay_only', scope_id=scope,
                            provenance_sha256=answer.manifest_sha256,
                            reason='contradiction' if contradicted and answer.previous is None else
                            'replay_pass' if answer.previous is not None else 'new')
                if answer.previous is not None:
                    data['previous_sha256'] = answer.previous.entry_id
                _write(frame, 'knowledge_version', data)
            elif answer.status == 'held':
                counts['held'] += 1
                if answer.previous is not None:   # the old head, unchanged, with why nothing replaced it
                    _write(frame, 'knowledge_version', dict(
                        entry_sha256=answer.previous.entry_id, parents=list(answer.previous.parents),
                        version=answer.previous.version, status=answer.previous.status, form='replay_only',
                        scope_id=scope,
                        provenance_sha256=answer.manifest_sha256 or digest(['g6.replay.held.v1', sha, judge]),
                        reason='replay_fail'))
            else:
                counts['skipped'] += 1
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - what was published stays; the pass says it did not finish
        status = 'error'
    after = memory_manifest.snapshot(home)
    memory_manifest.record(frame.boundary, after, 'after')
    found = dict(before_manifest_sha256=before.sha256, after_manifest_sha256=after.sha256,
                 examined=counts['examined'], grouped=counts['grouped'], superseded=counts['superseded'],
                 held=counts['held'], skipped=counts['skipped'],
                 seconds=round(max(0.0, clock() - started), 3), status=status)
    _write(frame, 'consolidation_finished', found)
    return found


# ---------------------------------------------------------------- read functions other parts use

def routing_policy() -> Mapping | None:
    """The admitted frozen fast or slow policy, or None while untrained (and with ``G6_LEARNED_ROUTER=off``).

    A policy is used only when this release freezes its identities (``POLICY_EXPECTED``) and the calibration
    artifact beside it admits exactly those through ``signal_admission``. A policy file that is merely well formed
    is not trained: operational proxy ranking, or a file dropped into the folder, admits nothing. No model call."""
    if os.environ.get('G6_LEARNED_ROUTER', '').strip().lower() == 'off' or POLICY_EXPECTED is None:
        return None
    try:
        from g6.harness import signal_admission

        policy = _read_json(Path(POLICY_PATH), POLICY_SCHEMA)
        if policy is None:
            return None
        body = {key: value for key, value in policy.items() if key != 'policy_sha256'}
        if (policy.get('policy_sha256') != digest(body) or policy.get('objective') != OBJECTIVE
                or not _hex(policy.get('dataset_sha256')) or type(policy.get('version')) is not int
                or type(policy.get('trials')) is not int or policy['version'] < 1 or policy['trials'] < 1
                or policy.get('order') not in (['fast', 'slow'], ['slow', 'fast'])):
            return None
        expected = POLICY_EXPECTED
        if (getattr(expected, 'signal', '') != 'mode_policy' or expected.policy_sha256 != policy['policy_sha256']
                or expected.dataset_sha256 != policy['dataset_sha256']
                or expected.candidate_sha256 != policy.get('candidate_sha256')):
            return None
        if signal_admission.load(CALIBRATION_PATH, expected=expected).admitted is not True:
            return None
        return MappingProxyType(dict(policy))
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - an unreadable policy is the cold router
        return None


def round_summary(round_id) -> Sequence[Mapping]:
    """Bounded failure summaries of this home's executed intake, for the between-round improvement adapter: at most
    twenty classes, digests and counts only. No check text, path, task wording or receipt body leaves here.
    ``round_id`` labels the rows; the home holds one round's learning (a round change starts a new home)."""
    try:
        from g6.distill.intake import class_key
        from g6.distill.ledger import Stores
        from g6.distill.records import FailureRecord

        groups: dict[str, list] = {}
        for record in Stores().for_model(FailureRecord).list():
            if record.source == 'outcome_history' and record.provenance.get('channel') == 'execution':
                groups.setdefault(class_key(record), []).append(record)
        return tuple(MappingProxyType({
            'round_id': round_id if _hex(round_id) else '', 'class_sha256': digest(['g6.failure_class.v1', name]),
            'kind': rows[0].kind, 'finding_class': rows[0].finding_class, 'count': len(rows),
            'met_before': sum(bool(row.met_before) for row in rows),
            'failures': tuple(row.record_id for row in rows[-5:])})
            for name, rows in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))[:20])
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - no summary is an empty one
        return ()


__all__ = ['ATTEMPTS', 'Retained', 'after_execution', 'consolidate', 'retained', 'round_summary', 'routing_policy',
           'use_scope']
