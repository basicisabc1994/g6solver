# SPDX-License-Identifier: Apache-2.0
"""G6's execution-owned outcomes, one hash chain per root-commit repository identity.

Same-user local operational state, like test receipts: protects against caller JSON, not code
running as that user. No public tool writes this store. A missing receipt, changed digest or
unreadable chain admits nothing. Retention is evidence reuse, never strategy adoption.
"""
from __future__ import annotations

import ast
import hashlib
import os
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from g6.core.ledger import ChainLedger, LedgerError, digest
from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.core.storage import state_path
from g6.workforce import receipt_store

KIND = 'coding-outcome'
SCHEMA = 'g6.outcome/1'
CAP = 5
CLASSIFICATIONS = frozenset({'counterexample', 'unconfirmed_failure', 'defect_detected', 'not_refuted',
                             'fails_on_base_too', 'check_error'})
REPRODUCED = frozenset({'counterexample', 'defect_detected'})
#: The most trials ranking builds: the bridge refuses about 6,600 (``cognitive_bridge.snapshot.MAX_ITEMS``), so
#: older rows past it are cut from ranking, newest kept, and the reply says so (``CUT``).
MAX_TRIALS = 3000
CUT = ('{cut} older admitted row(s) were cut from ranking to stay within the selector\'s size limit; '
       'the newest {kept} were ranked')
repository_id = receipt_store.repository_id
LETS_THROUGH = (ExecutionInterrupted, ContainmentFailure)
_RECORDED = ContextVar('g6_review_recorded_outcomes', default=(None, 0))


@contextmanager
def review_records():
    """Isolate this review's successful appends, including nested/refused reviews."""
    token = _RECORDED.set((None, 0))
    try:
        yield
    finally:
        _RECORDED.reset(token)


def learning_reason(*, read_only=False) -> str:
    """Recheck the same protected permission used by memory_manifest at each mutation/reuse.

    No active checked installation frame is a hold, including direct Python calls.
    Linked and hard-linked installs cannot satisfy the frame's protected scan.
    read_only reports the recorded hold for metadata without admitting mutation/reuse.
    """
    if os.environ.get('G6_LEARNING', '').lower() == 'off':
        return 'Learning held: G6_LEARNING=off; no outcomes recorded or retained checks reused.'
    from g6.harness import session_frame

    try:
        frame = session_frame.current()
        if frame is not None and (frame.learning_held() is False if read_only else frame.learning_allowed() is True):
            return ''
    except LETS_THROUGH:
        raise
    except Exception:
        pass
    return ('Learning held: the installation protection check did not allow learning (linked or hard-linked '
            'installs require copies); no outcomes recorded or retained checks reused.')


def store_path(repository: str) -> Path:
    if len(repository) != 64 or any(c not in '0123456789abcdef' for c in repository):
        raise ValueError('a repository identity is a SHA-256 digest')
    return state_path('evidence', 'outcomes') / (repository + '.jsonl')


def _receipt(row: dict, *, base=False) -> dict | None:
    prefix = 'base_' if base else ''
    body = receipt_store.lookup_learning(row.get(prefix + 'receipt', ''),
                                artifact_digest=row.get(prefix + 'artifact_digest', ''), _observations=True)
    if not body or body.get('repository_id') != row.get('repository_id'):
        return None
    if body.get('source_after') != row.get(prefix + 'source_after'):
        return None
    check = row.get('check') or {}
    if body.get('check_digests', {}).get(row.get('node', '').partition('::')[0]) != check.get('sha256'):
        return None
    if check.get('observation') is not None and body.get('observation_digest') != digest(check['observation']):
        return None
    if not any(row.get('node') == req or row.get('node', '').startswith(req + '::')
               for req in body.get('tests', {}).get('requested', [])):
        return None
    if 'test' in check and check['test'] != row.get('node', '').partition('::')[2]:
        # A retained check replays its own selector (``retained_checks``): only the node this receipt ran.
        return None
    return body


def _selector(row: dict) -> str:
    """The test a retained check replays: its stored selector, else the one its receipt-backed node names, so a replay
    never selects more than its receipt ran. A node naming only a file selects the whole file, and ``_receipt`` admits
    that only on a receipt that ran the whole file."""
    check = row['check']
    return check['test'] if 'test' in check else row.get('node', '').partition('::')[2]


def _admitted(row: dict, repository: str) -> bool:
    if row.get('schema') != SCHEMA or row.get('repository_id') != repository:
        return False
    classification = row.get('classification')
    if classification not in CLASSIFICATIONS:
        return False
    check = row.get('check')
    if (not isinstance(check, dict) or not isinstance(check.get('source'), str)
            or not isinstance(check.get('file'), str) or not check['file']
            or not isinstance(row.get('node'), str) or not row['node']
            or not isinstance(row.get('modules'), list) or not all(isinstance(m, str) for m in row['modules'])
            or not isinstance(row.get('finding'), str) or not isinstance(row.get('method'), str)
            or not isinstance(check.get('sha256'), str) or len(check['sha256']) != 64
            or any(c not in '0123456789abcdef' for c in check['sha256'])):
        return False
    from g6.harness.verification_search import _NODE

    # The selector a retained check replays (``retained_checks``), as pytest names a test inside its file.
    test = _selector(row)
    if not isinstance(test, str) or (test and not _NODE.fullmatch(test)):
        return False
    if check['source'] and hashlib.sha256(check['source'].encode('utf-8')).hexdigest() != check.get('sha256'):
        return False
    body = _receipt(row)
    if body is None:
        return False
    passed, failed = _status(body, row['node'])
    if ('judging' in check or any(key in check and (check[key] is None or _judged_its_own_way(check[key]))
                                 for key in ('template_instance', 'template', 'template_id'))):
        restored = _judging(check.get('judging'))
        if not (restored and restored.get('judge') and restored['keep_observations']):
            # Any formal/custom-judged metadata rules out pytest fallback, even without its descriptor.
            return False
        intent = check.get('intent')
        base = None if restored['patch_only'] else _receipt(row, base=True)
        if restored['patch_only']:
            if classification != 'counterexample' or intent != 'change' or not failed:
                return False
        elif classification in {'counterexample', 'fails_on_base_too'}:
            if intent != 'preserve' or not failed or base is None:
                return False
        patch_reading = {'result': 'passed' if passed else 'failed' if failed else 'error', 'detail': '',
                         'observations': body.get('probe_observations',
                                                 body.get('result', {}).get('probe_observations'))}
        base_reading = None
        if base is not None:
            base_passed, base_failed = _status(base, row['node'])
            base_reading = {'result': 'passed' if base_passed else 'failed' if base_failed else 'error', 'detail': '',
                            'observations': base.get('probe_observations',
                                                     base.get('result', {}).get('probe_observations'))}
        try:
            return restored['judge'](intent, patch_reading, base_reading).get('result') == classification
        except LETS_THROUGH:
            raise
        except Exception:  # unreadable trace observations or judge arguments establish nothing
            return False
    if classification == 'not_refuted':
        return passed
    if classification in {'defect_detected', 'unconfirmed_failure'}:
        return failed
    if classification in {'counterexample', 'fails_on_base_too'}:
        base = _receipt(row, base=True)
        if check.get('refuted_by_difference') and base is not None:
            patch_observed, base_observed = body.get('result', {}).get('observations'), base.get('result', {}).get('observations')
            return (classification == 'counterexample' and passed and _status(base, row['node'])[0]
                    and isinstance(patch_observed, list) and bool(patch_observed)
                    and isinstance(base_observed, list) and bool(base_observed) and patch_observed != base_observed)
        if not failed or base is None:
            return False
        base_passed, base_failed = _status(base, row['node'])
        return base_passed if classification == 'counterexample' else base_failed
    return not passed and not failed


def _status(body: dict, node: str) -> tuple[bool, bool]:
    """(pass, defect) for ``node`` in a receipt, by the one rule (``verification_search.evidence_class``) over the
    reading the receipt binds, its qualifiers and the receipt's own verdict."""
    from g6.harness.verification_search import DEFECT, PASS, evidence_class

    result = body.get('result', {})
    if body.get('source_before') != body.get('source_after'):
        return False, False
    if body.get('schema') == receipt_store.OBSERVATION_SCHEMA:
        # The separate observation receipt has one result and no pytest phase report.
        complete = result.get('completed') is True and result.get('degraded') is False
        found = {'result': result.get('verdict') if complete else 'error'}
    else:
        readings = body.get('readings')
        bound = readings.get(node) if type(readings) is dict else None
        if type(bound) is dict:
            # The live reader's reading, bound when the run was read (``repo_tests._learning_binding``), with its
            # ``collection`` qualifier; one bound without it cannot rule a collection error out.
            found = {'result': bound.get('result'), 'collection': bound.get('collection') is not False}
        elif bound == 'passed':
            # A bare result, bound before qualifiers: a pass the live reader gave is still one; a bare failure cannot
            # say its file was collected, so it is an error.
            found = {'result': 'passed'}
        else:
            # A receipt bound before readings keeps neither failure text nor the probe record the live reader needs
            # (``probe_observations``), so it cannot say a failure or a pass: an error.
            found = {'result': 'error'}
    # The receipt's own verdict bounds the reading: a binding never makes a pass or a failure the run did not give.
    decided = evidence_class({**found, 'verdict': result.get('verdict')})
    return decided == PASS, decided == DEFECT


def _read_custody(row: dict) -> dict:
    """Object custody, or no custody; receipt admission does not validate additive provenance."""
    custody = row.get('custody')
    return custody if isinstance(custody, dict) else {}


def _lineage(row: dict, by_digest: dict):
    """A replay and its available authenticated parents, newest first; missing parents and cycles stop the walk."""
    def key(one):
        return (one.get('repository_id'), one['check']['sha256'], one['check']['file'], _selector(one))

    identity = key(row)
    seen = set()
    while row is not None:
        yield row
        parent = _read_custody(row).get('parent_row')
        if type(parent) is not str or not parent or parent in seen:
            break
        seen.add(parent)
        row = by_digest.get(parent)
        if row is not None and key(row) != identity:
            break


def _repository_test(row: dict, by_digest: dict) -> str:
    """The original repository test's path, including after replay; proposals have no live original to lose."""
    return next((one['check']['file'] for one in _lineage(row, by_digest)
                 if one.get('origin') in ('stated', 'derived')), '')


@dataclass(frozen=True)
class History:
    repository: str = ''
    rows: tuple[dict, ...] = ()
    rejected: int = 0
    unavailable: str = ''
    root: Path | None = None

    @property
    def note(self) -> str:
        return (f'history({len(self.rows)} admitted, {self.rejected} rejected)' if self.rows else
                'cold-start (no admitted history)')

    @property
    def retained(self) -> tuple[dict, ...]:
        unique = {}
        for row in self.rows:
            if row['classification'] in REPRODUCED and row.get('check', {}).get('sha256'):
                # Repeated executions refresh recency but never create duplicate regression checks.
                key = (row['check']['sha256'], row['check']['file'], _selector(row))
                unique.pop(key, None)
                unique[key] = row
        return tuple(unique.values())

    def learned(self, activities=(), *, cut: int = 0) -> dict:
        retained = [a for a in activities if a.get('origin') == 'retained']
        by_digest = {digest(row): row for row in self.rows}
        missing = sum(bool(file := _repository_test(row, by_digest)) and not (self.root / file).is_file()
                      for row in self.retained) if self.root is not None else 0
        return {'retained_checks': len(self.retained),
                'stale_checks': max(missing, sum(a.get('result') == 'stale' for a in retained)),
                'admitted_trials': len(self.rows), 'rejected_trials': self.rejected,
                'ran': [a['check'] for a in retained if any(r.get('on') == 'patch' for r in a.get('runs', []))],
                **({'history_unavailable': self.unavailable} if self.unavailable else {}),
                **({'history_cut': CUT.format(cut=cut, kept=len(self.rows) - cut)} if cut else {})}

    def ranked(self, variants) -> tuple[dict, ...]:
        """The newest admitted rows whose trials fit ``MAX_TRIALS`` with these variants (each row is at most one trial
        per variant), so ranking never passes the bridge's own size limit however long the history grows."""
        return self.rows[max(0, len(self.rows) - MAX_TRIALS // max(1, len(variants))):]

    def selector(self, context, variants):
        """Evaluator-owned translation; no caller-supplied trial, success flag or free text is read. Only ``ranked``
        rows become trials; the caller says how many were cut (``learned``'s ``cut``)."""
        from g6.cognitive_bridge import EvaluatedTrial, MetacognitiveMethodSelector

        trials = []
        admitted = set()
        for row in self.ranked(variants):
            for variant in variants:
                if row.get('method') != variant.method:
                    continue
                if row.get('engine') and (row['engine'], row.get('op')) != (variant.engine, variant.op):
                    continue
                ident = digest([row, variant.id, variant.definition_digest])
                trials.append(EvaluatedTrial(ident, row['artifact_digest'], self.repository,
                    'software_engineering', 'bug_fix', 'patch', variant.id,
                    row['classification'] in REPRODUCED, 1, 'local:test-receipt:' + row['receipt'],
                    row['artifact_digest'], split='shadow', variant_digest=variant.definition_digest))
                admitted.add(ident)
        return MetacognitiveMethodSelector(trials, admit_trial=lambda trial: trial.trial_id in admitted)

    def candidate_scores(self, entries: dict, phase: str) -> tuple[dict[str, float], int]:
        """Each review entry's score from admitted history, and how many older rows the bound cut from ranking."""
        from g6.cognitive_bridge import MethodVariant, ProblemSignature

        if not self.rows:
            return {}, 0
        variants = []
        for key, entry in entries.items():
            call = entry.get('call') or {}
            if call.get('tool') in {'g6_review_patch', 'g6_review_until_clean'}:
                variants.append(MethodVariant(key, 'review', 'pytest', call['tool'], 'review', 1, kind='reviewer'))
        if not variants:
            return {}, 0
        context = ProblemSignature('software_engineering', 'bug_fix', 'patch', 1, 100)
        decision = self.selector(context, variants).select(context, variants, required_methods=['review'],
                                                           max_optional=len(variants) - 1)
        return ({r['variant_id']: 2 * (r['smoothed_success_proxy'] - .5)
                 for r in decision.ordered_variants if r['training_cases']},
                len(self.rows) - len(self.ranked(variants)))


@dataclass(frozen=True)
class ScopeManifest:
    """A trusted portable-home manifest: the earlier source repositories of one learning scope, each with the head of
    its outcome chain as the custodian recorded it. Python only: the trusted bootstrap builds it, and no tool, hook
    or model field reaches ``read``'s or ``retained_checks``'s ``scope_manifest`` argument."""
    scope_id: str
    repositories: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        def hexed(value):
            return type(value) is str and len(value) == 64 and all(c in '0123456789abcdef' for c in value)

        if not hexed(self.scope_id) or type(self.repositories) is not tuple or len(self.repositories) > 50 or any(
                type(one) is not tuple or len(one) != 2 or not all(hexed(v) for v in one) for one in self.repositories):
            raise ValueError('a scope manifest is a scope digest and at most 50 (repository, chain head) digests')


def _rows(entries, repository: str, *, scope: str = '') -> tuple[list[dict], int]:
    rows, rejected = [], 0
    for entry in entries:
        row = entry['body']
        try:
            valid = (entry['kind'] == KIND and entry['id'] == digest(row) and _admitted(row, repository)
                     and (not scope or _read_custody(row).get('scope_id') == scope))
        except (ValueError, TypeError, KeyError, AttributeError):
            valid = False
        if valid:
            rows.append(row)
        else:
            rejected += 1
    return rows, rejected


def _carried(scope_manifest, repository: str) -> tuple[list[dict], int]:
    """Rows of the earlier repositories a ``ScopeManifest`` names. Each is admitted against ITS OWN repository
    identity and receipts (the current repository id is never substituted), inside the manifest's scope, and only
    while its chain still ends at the head the custodian recorded. A row without scope custody is not carried."""
    if scope_manifest is None:
        return [], 0
    if type(scope_manifest) is not ScopeManifest:
        return [], 1
    rows, rejected = [], 0
    for source, head in scope_manifest.repositories:
        if source == repository:
            continue
        try:
            entries = ChainLedger(store_path(source), expect_head=head).entries()
        except LETS_THROUGH:
            raise
        except (OSError, ValueError, RecursionError, MemoryError):
            rejected += 1
            continue
        found, refused = _rows(entries, source, scope=scope_manifest.scope_id)
        rows += found
        rejected += refused
    return rows, rejected


def read(root: Path, *, scope_manifest: ScopeManifest | None = None) -> History:
    """This repository's admitted rows. ``scope_manifest`` (Python only, from the trusted bootstrap) adds the rows of
    the earlier repositories it names, oldest first, before this repository's own; omitted, nothing else is read."""
    repository = repository_id(root)
    if not repository:
        return History()
    try:
        entries = ChainLedger(store_path(repository)).entries()
    except LETS_THROUGH:
        raise
    except (OSError, ValueError, RecursionError, MemoryError):
        return History(repository, rejected=1, unavailable='outcome chain unreadable; no history admitted', root=root)
    rows, rejected = _rows(entries, repository)
    carried, refused = _carried(scope_manifest, repository)
    return History(repository, tuple([*carried, *rows]), rejected + refused, root=root)


def _record(root: Path, row: dict) -> None:
    """Only execution call sites use this, after reading G6's own runner reports."""
    if learning_reason():
        return
    repository = repository_id(root)
    if not repository or not _admitted(row, repository):
        return
    path = store_path(repository)
    with receipt_store._locked(path):
        if learning_reason():
            return
        try:
            ledger = ChainLedger(path)
            entries = ledger.entries()
            custody = row.get('custody')
            if isinstance(custody, dict):
                # One row per execution; the newest earlier row of this same check is recorded as its parent. A
                # replay adds a version: no old row is rewritten, and none is given provenance it did not have.
                def key(body):
                    return (body['check'].get('sha256'), body['check'].get('file'), _selector(body))

                same = [e for e in entries if e['kind'] == KIND and isinstance(e['body'], dict)
                        and isinstance(e['body'].get('check'), dict) and isinstance(e['body'].get('node', ''), str)
                        and key(e['body']) == key(row)]
                if any(e['body'].get('receipt') == row['receipt'] and e['body'].get('node') == row['node']
                       for e in same):
                    return
                if same:
                    row = {**row, 'custody': {**custody, 'parent_row': same[-1]['id'], 'supersession': 'replay'}}
            ident = digest(row)
            if not any(e['id'] == ident for e in entries):
                ledger.append(KIND, ident, row)
                recorded_root, count = _RECORDED.get()
                _RECORDED.set((root, (count if recorded_root == root else 0) + 1))
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None


NOTICE = ('G6 keeps its own check results for this repository locally, including check source it already retains. '
          'Use g6_learning_history(repo, action="list" or "forget") to inspect counts or request deletion in the client dialog. '
          'Set G6_LEARNING=off in the environment where G6 runs to turn recording and retained-check reuse off. '
          'Retained checks decide no requirement; this is evidence reuse, never strategy adoption.')


def fingerprint(repository: str) -> str:
    path = store_path(repository)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ''


def take_notice(root: Path) -> str:
    """Once after the first persisted result; forget resets it. No check result is invented."""
    if learning_reason():
        return ''
    repository = repository_id(root)
    if not repository:
        return ''
    path = store_path(repository)
    with receipt_store._locked(path):
        if learning_reason():
            return ''
        marker = path.with_suffix('.notice')
        if not path.is_file() or not path.stat().st_size or marker.exists():
            return ''
        marker.write_text('local learning disclosed\n', encoding='utf-8')
    return NOTICE


class ForgetIncomplete(OSError):
    """The history chain was erased, but its disclosure marker could not be removed."""


def forget(root: Path, repository: str, *, expected: str | None = None) -> None:
    """Internal deletion, called only after the MCP client dialog. Receipts remain execution evidence."""
    if not repository or repository_id(root) != repository:
        raise ValueError('repository identity changed; nothing removed')
    path = store_path(repository)
    with receipt_store._locked(path):
        if expected is not None and fingerprint(repository) != expected:
            raise ValueError('history changed while the dialog was open; nothing removed')
        try:
            path.unlink()
        except FileNotFoundError:
            removed_chain = False
        else:
            removed_chain = True
        try:
            path.with_suffix('.notice').unlink(missing_ok=True)
        except LETS_THROUGH:
            raise
        except OSError as exc:
            if removed_chain:
                raise ForgetIncomplete('history erased; disclosure marker remains') from exc
            raise


def disclose(reply: dict, root: Path) -> dict:
    """Add the first-record disclosure to the existing warning card, without changing evidence authority."""
    completion = reply.get('assessment', {}).setdefault('completion', {})
    learning = completion.setdefault('learning', {})
    try:
        notice = take_notice(root)
    except LETS_THROUGH:
        raise
    except (OSError, ValueError):
        notice = ''
        if not learning_reason() and read(root).rows:
            # An unwritable marker never silently suppresses disclosure.
            notice = NOTICE
    if notice:
        card = reply.setdefault('warning_card', {})
        card['message'] = (card.get('message', '') + ' ' + notice).strip()
        learning['notice'] = notice
    held = learning_reason()
    recorded_root, count = _RECORDED.get()
    recorded = count if recorded_root == root else 0
    retained = [a for a in completion.get('activities', []) if a.get('origin') == 'retained']
    became_held = any(a.get('reason', '').startswith('Learning held:') for a in retained)
    if became_held or (held and (recorded or any(a.get('runs') for a in retained))):
        learning['note'] = ('Learning became held during the review; held learning prevents further recording '
                            'and retained-check reuse. Earlier runs retain their evidence.')
        if held:
            learning['note'] += ' ' + held.partition(';')[0] + '.'
    else:
        learning['note'] = held or 'Learning on: at most five retained checks, each deciding no requirement.'
    if recorded:
        learning['note'] += f' {recorded} outcome(s) recorded earlier in this review.'
    return reply


def exercised(source: str, changed=()) -> list[str]:
    """Import names from check bytes; changed modules are used only when no import is named."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, RecursionError, MemoryError):   # text too deep for the parser names no import either
        return []
    names = {alias.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    names |= {node.module.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module}
    found = [rel for rel in changed if rel.endswith('.py') and any(
        rel == name + '.py' or rel.endswith('/' + name + '.py') or rel.startswith(name + '/')
        or '/' + name + '/' in rel for name in names)]
    return sorted(found or [rel for rel in changed if rel.endswith('.py')])


def record_check(change, check, placed: str, patch: dict, base: dict | None, classification: str, *,
                 origin='proposed', engine='g6_review_patch', refuted_by_difference=False) -> None:
    if os.environ.get('G6_LEARNING', '').lower() == 'off' or classification not in CLASSIFICATIONS:
        return
    body = receipt_store.lookup_learning(patch.get('receipt', ''), artifact_digest=patch.get('source_before', ''),
                                _observations=True)
    if body is None:
        return
    row = {'schema': SCHEMA, 'repository_id': repository_id(change.repo), 'receipt': patch['receipt'],
           'artifact_digest': body['source_before'], 'source_after': body['source_after'],
           'classification': classification, 'origin': origin, 'node': placed,
           'method': 'review', 'engine': engine, 'op': 'review',
           'modules': exercised(check.source, change.files), 'finding': check.requirement_id,
           'check': {'file': check.file, 'source': check.source,
                     'sha256': hashlib.sha256(check.source.encode()).hexdigest() if check.source else
                               body.get('check_digests', {}).get(placed.partition('::')[0], ''),
                     'test': check.test, 'intent': check.intent}}
    from g6.harness.behaviour_runner import ExecutableSource

    if type(check.source) is ExecutableSource:
        row['check'].update(observation=check.source.observation, refuted_by_difference=refuted_by_difference)
    instance = getattr(check, '_instance', None)
    if isinstance(instance, dict):
        # A compiled template's instance, so a retained finding replays as the template does (``resolution``).
        row['check']['template_instance'] = instance
    judging = getattr(check, '_judging', None)
    if isinstance(judging, dict):
        # How its origin judged it, so a retained run is judged the same way or not run as evidence at all.
        row['check']['judging'] = judging
    if base is not None:
        other = receipt_store.lookup_learning(base.get('receipt', ''), artifact_digest=base.get('source_before', ''),
                                     _observations=True)
        if other is not None:
            row.update(base_receipt=base['receipt'], base_artifact_digest=other['source_before'],
                       base_source_after=other['source_after'])
    row.update(_custody(change, check, row))
    _record(change.repo, row)


def _custody(change, check, row: dict) -> dict:
    """The additive, versioned provenance of a new row (``review_memory.row_custody``): scope, original task,
    writer build, source class and symbol keys. Nothing here decides admission, which the receipts still do on
    every read; a row written without a checked session frame gets none and stays local; and failing to compute
    it never stops the recording."""
    try:
        from g6.harness import review_memory

        return review_memory.row_custody(change, check, row)
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - provenance is optional; the receipt-backed row is still recorded
        return {}


def module_path(root: Path, relative: str) -> Path | None:
    """A module of the working tree as the system is given it, by the disk rule (``repo_tests._disk``): None where a
    listed name's bytes would name another file."""
    from g6.workforce import repo_tests

    return repo_tests._disk(root, relative)


def check_sources(root: Path, nodes) -> dict[str, str]:
    """Capture bytes before execution; never follow an outside link or retain an oversized test."""
    from g6.workforce import repo_tests

    found = {}
    for node in nodes:
        relative = node.partition('::')[0]
        path = repo_tests._disk(root, relative)
        if (path is None or path.is_symlink() or not path.resolve().is_relative_to(root.resolve())
                or not path.is_file()):
            continue
        if path.stat().st_size > 64 * 1024:
            found[node] = ''   # retain its node and receipt-owned byte digest without raising the replay bound
            continue
        try:
            found[node] = path.read_bytes().decode('utf-8')
        except LETS_THROUGH:
            raise
        except (OSError, UnicodeError):
            continue
    return found


def record_stated(change, sources: dict[str, str], runs, *, artifact: str) -> None:
    """One row per executed stated/derived check, using only receipt-owned verdicts."""
    if os.environ.get('G6_LEARNING', '').lower() == 'off':
        return
    from types import SimpleNamespace
    from g6.workforce import repo_tests

    for run in runs:
        receipt = run.get('receipt', '')
        body = receipt_store.lookup_learning(receipt, artifact_digest=artifact)
        if body is None:
            continue
        for node, source in sources.items():
            requested = body.get('tests', {}).get('requested', [])
            if not any(node == req or node.startswith(req + '::') for req in requested):
                continue
            passed, failed = _status(body, node)
            classification = 'defect_detected' if failed else 'not_refuted' if passed else 'check_error'
            relative, _, test = node.partition('::')
            check = SimpleNamespace(file=relative, source=source, test=test, intent='preserve',
                                    requirement_id='stated check ' + repo_tests.shown_name(node))
            record_check(change, check, node, {'receipt': receipt, 'source_before': body['source_before']},
                         None, classification, origin=run.get('provenance', 'stated'))


def retained_checks(change, requirement: str, *, scope_manifest: ScopeManifest | None = None):
    """Exact symbols, then module overlap, then bounded structural overlap, then recency (``review_memory.rank``).
    No execution at preflight; a missing original repository test file or invalid replay bytes/placement is stale.
    Missing guarded files or symbols still rerun and are named in the activity. A reproduction with no overlap still
    runs, last, inside the same limit of five: ranking orders the reruns and never drops a regression check.
    ``scope_manifest`` (Python only): see ``read``. Being retained gives a check no authority."""
    return _retrieve(change, requirement, scope_manifest=scope_manifest)[:3]


def _ranked(history, change) -> list[dict]:
    """The retained rows in the order they are tried (``review_memory.rank``). Ranking is optional: when it cannot
    be computed the order is the plain one, module overlap then recency, and no row is dropped."""
    try:
        from g6.harness import review_memory

        return review_memory.rank(history, change)
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - an unreadable symbol or a ranking fault never costs a regression check
        changed = set(change.files)
        rows = sorted(enumerate(history.retained),
                      key=lambda pair: (-len(set(pair[1].get('modules', [])) & changed), -pair[0]))
        return [{'row': row, 'digest': digest(row), 'score': 0.0,
                 'match': 'module' if set(row.get('modules', [])) & changed else 'none'} for _, row in rows]


def _retrieve(change, requirement: str, *, scope_manifest: ScopeManifest | None = None):
    """``retained_checks``, and each ranked candidate's retrieval record (digests, rank, match and why)."""
    if learning_reason():
        return [], {}, [], []
    from g6.harness import verification_search as vs
    from g6.workforce import repo_tests

    history = read(change.repo, scope_manifest=scope_manifest) if scope_manifest is not None else read(change.repo)
    by_digest = {digest(row): row for row in history.rows}
    checks, origins, skipped, candidates = [], {}, [], []
    for rank, item in enumerate(_ranked(history, change)):
        row = item['row']
        check = row['check']
        ident = 'retained-' + digest([check['sha256'], check['file'], _selector(row)])[:20]
        activity = {'activity': 'retained check', 'check': ident, 'requirement': requirement,
                    'origin': 'retained', 'intent': 'preserve', 'provenance': 'proposed', 'model_calls': 0,
                    'seconds': 0.0, 'finding': row['finding']}
        found = {'entry_sha256': item['digest'], 'check_sha256': check['sha256'], 'rank': rank, 'check': ident,
                 'match': item['match'], 'score': item['score'], 'admitted': False, 'reason': 'invalid',
                 'origin_task_id': _read_custody(row).get('origin_task_id', '')}
        candidates.append(found)
        missing = {key: item[key] for key in ('missing_symbols', 'missing_modules') if item.get(key)}
        activity.update(missing)
        if 'custody' in row and not isinstance(row['custody'], dict):
            skipped.append({**activity, 'result': 'skipped',
                            'reason': 'retained row custody is not an object: read as no custody; row skipped'})
            continue
        if not isinstance(check.get('source'), str):
            skipped.append({**activity, 'result': 'skipped',
                            'reason': 'retained check source is missing or invalid: row not admitted'})
            continue
        original = _repository_test(row, by_digest)
        if original and not (change.repo / original).is_file():
            found['reason'] = 'stale'
            skipped.append({**activity, 'result': 'stale', 'reason': 'test file gone: ' +
                            repo_tests.shown_name(original)})
            continue
        if not check['source']:
            skipped.append({**activity, 'result': 'skipped',
                            'reason': 'retained node has no source bytes within the 64 KiB replay limit'})
            continue
        judged = (_judging(check['judging']) if 'judging' in check else
                  None if _judged_its_own_way(check.get('template_instance')) else {})
        if judged is None:
            skipped.append({**activity, 'result': 'skipped', 'reason': UNJUDGED})
            continue
        if len(checks) >= CAP:
            found['reason'] = 'cap'
            skipped.append({**activity, 'result': 'skipped', 'reason': 'retained check limit of 5; overlap then recency'})
            continue
        # A check its origin judged its own way keeps the intent that judge read; any other runs as preserve.
        intent = check.get('intent', 'preserve') if judged else 'preserve'
        try:
            # Apply all of the existing proposed-check byte and placement restrictions again.
            one = vs.proposed_checks([{'id': ident, 'requirement_id': requirement, 'intent': intent,
                                      'file': check['file'], 'source': check['source'], 'test': _selector(row)}],
                                     {requirement})[0]
            vs.placements(change.repo, [one])
        except ValueError:
            found['reason'] = 'stale'
            skipped.append({**activity, 'result': 'stale', 'reason': 'retained bytes or placement no longer apply'})
            continue
        checks.append(one)
        found.update(admitted=True, reason='matched')
        observed = check.get('observation')
        if observed is not None:
            from g6.harness.behaviour_runner import ExecutableSource

            checks[-1] = one.model_copy(update={'source': ExecutableSource(one.source, observed)})
        instance = check.get('template_instance')
        instance = instance if isinstance(instance, dict) else None
        checks[-1]._instance = instance   # its own re-run's record keeps it too
        checks[-1]._judging = check.get('judging') if judged else None
        origins[ident] = vs.Origin(activity='retained check', label='retained',
                                  about={'origin': 'retained', **missing},
                                  proposed_by='G6 retained a previously reproduced check',
                                  unconfirmed='a retained proposed check decides no requirement',
                                  template='differential.v1' if check.get('refuted_by_difference') else '',
                                  refuted_by_difference=check.get('refuted_by_difference', False),
                                  instance=instance, retained_check=checks[-1],
                                  retained_digest=digest(checks[-1].model_dump()), **judged)
    # The reader already admitted these rows against its repository identity. Lock
    # that store, rather than resolving a potentially different repository again.
    # An empty real History has no store and no rows to release.
    repository = getattr(history, 'repository', '')
    with receipt_store._locked(store_path(repository)) if repository else nullcontext():
        if learning_reason():
            return [], {}, [], []
        return checks, origins, skipped, candidates


#: The judges a retained check's origin may name and have restored (``verification_templates.compiled_check``).
JUDGES = frozenset({'g6.harness.verification_formal._judge'})
UNJUDGED = ('its origin judged it its own way, and that judge cannot be restored here, so it is not run as evidence: '
            'review the change again to run it as its template does')


def _judged_its_own_way(instance) -> bool:
    """Whether a row kept before judging descriptors names an instance whose check a template judges its own way (a
    formal template id, or a multi-step access rule, replayed by ``verification_formal``): such a row cannot be judged as
    it was, so it is never run as evidence. An instance that cannot be read again is treated the same way."""
    from g6.harness import verification_templates as vt

    if isinstance(instance, str):
        definition = vt.REGISTRY.get(instance)
        return definition is None or bool(definition.formal)
    if not isinstance(instance, dict):
        return instance is not None
    try:
        one = vt.TemplateInstance.model_validate({'id': 'retained', **instance})
        return bool(vt.REGISTRY[one.template].formal) or vt.multi_step(one)
    except LETS_THROUGH:
        raise
    except Exception:  # noqa: BLE001 - an instance G6 cannot read again is not judged generically either
        return True


def _judging(judging) -> dict | None:
    """The ``Origin`` fields a retained check's record restores (``judge``, ``keep_observations``, ``patch_only``), or
    None when any of them cannot be restored."""
    import functools
    import importlib

    if not isinstance(judging, dict) or not all(type(judging.get(key)) is bool
                                                for key in ('keep_observations', 'patch_only')):
        return None
    found = {'keep_observations': judging['keep_observations'], 'patch_only': judging['patch_only']}
    judge = judging.get('judge')
    if judge is None:
        return found
    # A stored name is checked as text before it is looked up: any other value names no judge and restores none.
    if (not isinstance(judge, dict) or type(judge.get('call')) is not str or judge['call'] not in JUDGES
            or type(judge.get('args')) is not list
            or not all(type(arg) in (int, str, bool) for arg in judge['args'])):
        return None
    module, _, name = judge['call'].rpartition('.')
    return {**found, 'judge': functools.partial(getattr(importlib.import_module(module), name), *judge['args'])}
