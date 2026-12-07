# SPDX-License-Identifier: Apache-2.0
"""Review 3 of W3a at 0645a164: the N4 Limit, checked with a custodian that rebuilds its anchor from its own record.

The N4 Limit (policy): "a process that dies after `remove` or `restore` commits and before it records AFTER (and,
for removal, `memory_removed`) leaves the change unrecorded; the next chain reads it as a `gap`, so it fails closed."

The lead's corrected review 2 nodes pass the anchor Manifest object straight into `chain`. Here the custodian keeps
the real workflow record (ProjectRecord + EventBoundary + typed writer) and its own catalogue of the file lists it
saw (outside the home), and before each operation rebuilds `previous_after` from the last AFTER the workflow record
holds. A process death is simulated by SystemExit raised from the boundary write it names.

Self-contained (importlib mode). Every test uses tmp_path; G6_HOME is a folder inside it.
"""
import base64
import hashlib
import json
import os

import pytest

from g6.core.ledger import digest
from g6.harness import memory_manifest as mm
from tests.workflow.kit import PROJECT, TASK, started

D = digest('review three scope')
OLD = '2025-01-01T00:00:00+00:00'
SESSION = 'd' * 64


class Dying:
    """The real boundary, except that the write `when` names kills the process (SystemExit) before it is stored."""

    def __init__(self, real, when=None):
        self.real, self.when = real, when

    def write(self, kind, data):
        if self.when is not None and self.when(kind, data):
            raise SystemExit('simulated process death')
        return self.real.write(kind, data)


def at_after(kind, data):
    return kind == 'memory_manifest' and data['moment'] == 'after'


def at_removed(kind, data):
    return kind == 'memory_removed'


class Custodian:
    """Rebuilds `previous_after` from the last AFTER on the workflow record, using its own file-list catalogue."""

    def __init__(self, scope, record, boundary, catalogue_path):
        self.scope, self.record, self.boundary, self.path = scope, record, boundary, catalogue_path

    def _catalogue(self):
        return json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {}

    def remember(self, manifest):
        catalogue = self._catalogue()
        catalogue[manifest.sha256] = [f.body() for f in manifest.files]
        self.path.write_text(json.dumps(catalogue), encoding='utf-8')

    def manifests(self):
        return [e.data for e in self.record.events() if e.kind == 'memory_manifest']

    def anchor(self):
        afters = [data for data in self.manifests() if data['moment'] == 'after']
        if not afters:
            return None   # the initial manifest has no previous pointer
        last = afters[-1]
        if last['manifest_sha256'] not in self._catalogue():
            # Died before cataloguing: accept the store only when it reads exactly as the recorded AFTER.
            now = mm._scan(self.scope, total_bound=False)
            if now.sha256 != last['manifest_sha256']:
                return None   # cannot rebuild; a nonempty store then chains as a gap
            self.remember(now)
        rows = self._catalogue()[last['manifest_sha256']]
        files = tuple(mm.File(*row) for row in rows)
        rebuilt = mm.Manifest(self.scope.scope_id, files, 'valid' if files else 'empty')
        assert rebuilt.sha256 == last['manifest_sha256']
        return rebuilt

    def restore(self, bundle, boundary=None):
        after = mm.restore(self.scope, bundle, boundary=boundary or self.boundary, learning_allowed=lambda: True)
        self.remember(after)
        return after

    def remove(self, entries, selected, boundary=None, reason='explicit_delete'):
        result = mm.remove(self.scope, entries, selected, boundary=boundary or self.boundary,
                           learning_allowed=lambda: True, previous_after=self.anchor(), reason=reason)
        # remove returns no manifest: the custodian catalogues the store it now sees, when it is the recorded AFTER.
        now = mm._scan(self.scope, total_bound=False)
        if self.manifests()[-1]['manifest_sha256'] == now.sha256:
            self.remember(now)
        return result


@pytest.fixture
def custodian(tmp_path, monkeypatch):
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary
    home = tmp_path / 'home'
    monkeypatch.setenv('G6_HOME', str(home))
    monkeypatch.setenv('G6_WORKFLOW_RECORD', 'on')
    monkeypatch.delenv('G6_LEARNING', raising=False)
    record = ProjectRecord(PROJECT)
    boundary = EventBoundary(record, TASK, started(record), SESSION, 'unknown')
    return Custodian(mm.HomeScope(home, D), record, boundary, tmp_path / 'custodian_catalogue.json')


def bundle(rows):
    files = [dict(path=p, mode=0o100666 if os.name == 'nt' else 0o100644, length=len(raw),
                  sha256=hashlib.sha256(raw).hexdigest(), data=base64.b64encode(raw).decode('ascii'))
             for p, raw in sorted(rows.items())]
    manifest = mm.Manifest(D, tuple(mm.File(f['path'], f['mode'], f['length'], f['sha256']) for f in files),
                           'valid' if files else 'empty')
    return dict(schema='g6_local_learning_backup_v1', scope_id=D, manifest_sha256=manifest.sha256, files=files)


ROWS = {'evidence/checks/a.py': b'first check', 'evidence/checks/b.py': b'second check'}
A = mm.RetainedEntry(digest('a'), ('evidence/checks/a.py',), OLD)
B = mm.RetainedEntry(digest('b'), ('evidence/checks/b.py',), OLD)


# ---------------------------------------------------------------------------------------------------------------
# Controls: the Limit holds for the next `remove` (the only operation that takes an anchor).

def test_control_the_custodian_chains_ordinary_operations(custodian):
    custodian.restore(bundle(ROWS))
    assert custodian.remove([A, B], [A.entry_id]).status == 'complete'
    assert custodian.remove([B], [B.entry_id]).status == 'complete'
    assert [d['moment'] for d in custodian.manifests()] == ['before', 'after'] * 3
    assert [d['status'] for d in custodian.manifests()][::2] == ['empty', 'valid', 'valid']


def test_control_death_after_a_removal_commits_makes_the_next_removal_a_gap(custodian):
    custodian.restore(bundle(ROWS))
    with pytest.raises(SystemExit):
        custodian.remove([A, B], [A.entry_id], boundary=Dying(custodian.boundary, at_after))
    assert not (custodian.scope.home / 'evidence/checks/a.py').exists()
    with pytest.raises(ValueError, match='not writable'):
        custodian.remove([B], [B.entry_id])
    assert (custodian.scope.home / 'evidence/checks/b.py').exists()


def test_control_death_after_a_restore_commits_makes_the_next_removal_a_gap(custodian):
    with pytest.raises(SystemExit):
        custodian.restore(bundle(ROWS), boundary=Dying(custodian.boundary, at_after))
    assert custodian.anchor() is None
    with pytest.raises(ValueError, match='not writable'):
        custodian.remove([A, B], [A.entry_id])


# ---------------------------------------------------------------------------------------------------------------
# N7 (finding). A removal that empties the store (e.g. `store_reset` before restoring a backup) and dies before
# AFTER: the next operation that chains is `restore`, which calls `chain(None, snapshot)`. That chain reads
# `empty`, not `gap`; the restore runs and records a BEFORE with no previous pointer. Nothing fails closed and
# the erasure never reaches the record.

def policy():
    from pathlib import Path
    return ' '.join((Path(mm.__file__).resolve().parents[3] / 'docs/product_global_specs/learning_store_policy.md')
                    .read_text(encoding='utf-8').split())


N7_LIMIT = ('Limit: a process that dies after `remove` or `restore` commits and before it records AFTER (and, for '
            'removal, `memory_removed`) leaves the change unrecorded; a later `remove` given the last recorded AFTER '
            'reads it as a `gap` and refuses. `restore` takes no anchor: after an unrecorded removal that left the '
            'store empty, it proceeds.')
# LEAD NOTE 2026-12-02 (ruling R4-2): the sentence names the empty-store case
N8_LIMIT = ('A death after AFTER is stored and before `memory_removed` leaves the erasure recorded only by its AFTER '
            'manifest; the next chain is `valid`, or `empty` when the removal left the store empty.')


# LEAD NOTE 2026-12-01 (ruling N7, stated limit): the lead chose the wording fix. The node now asserts what the code
# does (the next `restore` proceeds and records a BEFORE with no previous pointer) and the reworded N4 Limit, word
# for word. The erasure and anchored-chain `gap` controls are unchanged.
def test_n7_states_the_limit_after_an_unrecorded_emptying_removal_the_next_restore_proceeds(custodian):
    custodian.restore(bundle(ROWS))
    backup = mm.backup(custodian.scope)
    with pytest.raises(SystemExit):
        custodian.remove([A, B], [A.entry_id, B.entry_id], boundary=Dying(custodian.boundary, at_after),
                         reason='store_reset')
    assert not any((custodian.scope.home / p).exists() for p in ROWS)      # the erasure committed
    assert mm.chain(custodian.anchor(), mm.snapshot(custodian.scope)).status == 'gap'   # control: anchored chain
    outcome = 'refused'
    try:
        custodian.restore(backup)
        outcome = 'restored'
    except ValueError as error:
        outcome = f'refused: {error}'
    events = custodian.manifests()
    print('restore after the unrecorded erasure:', outcome)
    print('memory_manifest events:', [(d['moment'], d['status'], 'previous_after_sha256' in d) for d in events])
    assert outcome == 'restored', (outcome, [(d['moment'], d['status']) for d in events])
    assert [(d['moment'], d['status'], 'previous_after_sha256' in d) for d in events][-2:] == [
        ('before', 'empty', False), ('after', 'valid', False)]
    assert N7_LIMIT in policy()


# ---------------------------------------------------------------------------------------------------------------
# N8 (finding, wording). A death after AFTER is stored and before `memory_removed`: the erasure has its AFTER but
# no `memory_removed`. The next anchored chain is `valid`, not a `gap`. The Limit's parenthesis names
# `memory_removed` among what is unrecorded but does not say what the next chain does in this window.

# LEAD NOTE 2026-12-01 (ruling N8, stated limit): the lead chose to state this window. The node now asserts what the
# code does (the erasure's AFTER is stored, `memory_removed` is not, and the next anchored chain is `valid`) and the
# new policy sentence, word for word.
def test_n8_states_the_limit_a_death_between_after_and_memory_removed_leaves_a_valid_chain(custodian):
    custodian.restore(bundle(ROWS))
    with pytest.raises(SystemExit):
        custodian.remove([A, B], [A.entry_id], boundary=Dying(custodian.boundary, at_removed))
    kinds = [e.kind for e in custodian.record.events() if e.kind in ('memory_manifest', 'memory_removed')]
    following = mm.chain(custodian.anchor(), mm.snapshot(custodian.scope))
    print('events:', kinds, 'next chain:', following.status)
    assert 'memory_removed' not in kinds and not (custodian.scope.home / 'evidence/checks/a.py').exists()
    assert custodian.manifests()[-1]['moment'] == 'after'
    assert following.status == 'valid', following.status
    assert N8_LIMIT in policy()
