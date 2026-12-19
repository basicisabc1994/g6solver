# SPDX-License-Identifier: Apache-2.0
"""Review 2 of W3a at 182e6f1a: the byte manifest walk and the transactions' crash points.

Self-contained (importlib mode). Every test uses tmp_path and sets G6_HOME to a folder inside it.
"""
from tests.host_guard import restore_host_guard  # LEAD NOTE 2026-12-06: undo() also undid the autouse no_real_host_program guard; restore it
import base64
import hashlib
import os
from collections import Counter
from pathlib import Path

import pytest

from g6.core.ledger import digest
from g6.harness import memory_manifest as mm
from g6.harness.workflow.typed_writer import WriteResult

D = digest('review two scope')
OLD = '2025-01-01T00:00:00+00:00'


class Boundary:
    def __init__(self, die_on=None):
        self.events = []
        self.die_on = die_on

    def write(self, kind, data):
        if self.die_on is not None and self.die_on(kind, data):
            raise SystemExit('simulated process death')
        self.events.append((kind, data))
        return WriteResult('written')


@pytest.fixture
def scope(tmp_path, monkeypatch):
    value = mm.HomeScope(tmp_path / 'home', D)
    monkeypatch.setenv('G6_HOME', str(value.home))
    monkeypatch.delenv('G6_LEARNING', raising=False)
    return value


def put(home, relative, raw=b'a'):
    target = home / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return target


def bundle(rows):
    files = [dict(path=p, mode=0o100666 if os.name == 'nt' else 0o100644, length=len(raw),
                  sha256=hashlib.sha256(raw).hexdigest(), data=base64.b64encode(raw).decode('ascii'))
             for p, raw in sorted(rows.items())]
    manifest = mm.Manifest(D, tuple(mm.File(f['path'], f['mode'], f['length'], f['sha256']) for f in files),
                           'valid' if files else 'empty')
    return dict(schema='g6_local_learning_backup_v1', scope_id=D, manifest_sha256=manifest.sha256, files=files)


def counted_listings(monkeypatch):
    seen = Counter()
    real = os.scandir

    def listing(path='.'):
        seen[os.path.normcase(os.path.abspath(os.fspath(path)))] += 1
        return real(path)

    monkeypatch.setattr(os, 'scandir', listing)
    return seen


def key(path):
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def policy():
    """The learning store policy, whitespace-normalised."""
    return ' '.join((Path(mm.__file__).resolve().parents[3] / 'docs/product_global_specs/learning_store_policy.md')
                    .read_text(encoding='utf-8').split())


# review 3 N7 (2026-12-01): the N4 Limit now names restore
N4_LIMIT = ('Limit: a process that dies after `remove` or `restore` commits and before it records AFTER (and, for '
            'removal, `memory_removed`) leaves the change unrecorded; a later `remove` given the last recorded AFTER '
            'reads it as a `gap` and refuses. `restore` takes no anchor: after an unrecorded removal that left the '
            'store empty, it proceeds.')
N5_LIMIT = 'Limit: `restore` also rewrites its intent before each file, so its cost grows with the square of the file count.'
# review 3 N9 (2026-12-01)
N6_LIMIT = ('Limit: `restore` and `remove` act only when the workflow record stores their BEFORE event; with the record '
            "switched off, or on a run the record never started, they refuse and change nothing beyond taking the writers' "
            'lock and completing pending transaction recovery.')


# ---------------------------------------------------------------------------------------------------------------
# N1. Policy: "Each root and entered directory is checked once per snapshot and listed once".
# `_scan` checks every entered non-root directory with `_path`, whose `resolve_destination` lists every parent
# folder again, so a folder holding N subfolders is listed N + 1 times (and the home and `evidence` as often).

def test_n1_a_folder_holding_subfolders_is_listed_once(scope, monkeypatch):
    count = 40
    for index in range(count):
        put(scope.home, f'evidence/checks/s{index:02d}/a.py')
    seen = counted_listings(monkeypatch)
    found = mm.snapshot(scope)
    monkeypatch.undo()
    restore_host_guard(monkeypatch)  # LEAD NOTE 2026-12-06: undo() also undid the autouse no_real_host_program guard; restore it
    assert found.status == 'valid' and len(found.files) == count      # control: the walk itself is right
    checks = seen[key(scope.home / 'evidence' / 'checks')]
    print('evidence/checks listed', checks, 'times; home listed', seen[key(scope.home)], 'times;',
          sum(seen.values()), 'listings in all')
    assert checks == 1, checks


def test_n1_control_a_folder_of_files_is_listed_once(scope, monkeypatch):
    for index in range(40):
        put(scope.home, f'evidence/checks/{index:02d}.py')
    seen = counted_listings(monkeypatch)
    found = mm.snapshot(scope)
    monkeypatch.undo()
    restore_host_guard(monkeypatch)  # LEAD NOTE 2026-12-06: undo() also undid the autouse no_real_host_program guard; restore it
    assert found.status == 'valid' and len(found.files) == 40
    assert seen[key(scope.home / 'evidence' / 'checks')] == 1


# ---------------------------------------------------------------------------------------------------------------
# N4. Crash points after the commit. `remove` and `restore` commit first and record afterwards; a process death
# between the commit and the events leaves the erasure (or the restored bytes) with no AFTER and no
# `memory_removed` on record. The policy's F12 Limit speaks only of the BEFORE event.

def test_n4_states_the_limit_a_death_after_the_removal_commits_leaves_it_unrecorded_and_the_next_chain_a_gap(scope):
    target = put(scope.home, 'evidence/checks/a.py')
    anchor = mm.snapshot(scope)
    boundary = Boundary(die_on=lambda kind, data: kind == 'memory_manifest' and data['moment'] == 'after')
    with pytest.raises(SystemExit):
        mm.remove(scope, [mm.RetainedEntry(D, ('evidence/checks/a.py',), OLD)], [D], boundary=boundary,
                  learning_allowed=lambda: True, previous_after=anchor)
    kinds = [kind for kind, _ in boundary.events]
    print('events on record:', kinds, 'file exists:', target.exists())
    # LEAD NOTE 2026-12-01 (ruling N4): a death between the commit and AFTER is a stated Limit; the erasure stays
    # unrecorded (BEFORE only, no `memory_removed`) and the next chain from the last record is a `gap`, failing closed.
    assert not target.exists()
    assert boundary.events == [('memory_manifest', boundary.events[0][1])]
    assert boundary.events[0][1]['moment'] == 'before' and boundary.events[0][1]['manifest_sha256'] == anchor.sha256
    following = mm.chain(anchor, mm.snapshot(scope))
    assert following.status == 'gap' and not following.writable
    with pytest.raises(ValueError, match='not writable'):
        mm.remove(scope, [], [], boundary=Boundary(), learning_allowed=lambda: True, previous_after=anchor)
    assert N4_LIMIT in policy()


def test_n4_states_the_limit_a_death_after_the_restore_commits_leaves_it_unrecorded_and_the_next_chain_a_gap(scope):
    value = bundle({'evidence/checks/a.py': b'a'})
    boundary = Boundary(die_on=lambda kind, data: kind == 'memory_manifest' and data['moment'] == 'after')
    with pytest.raises(SystemExit):
        mm.restore(scope, value, boundary=boundary, learning_allowed=lambda: True)
    moments = [data['moment'] for kind, data in boundary.events if kind == 'memory_manifest']
    exists = (scope.home / 'evidence/checks/a.py').exists()
    with pytest.raises(ValueError) as retry:
        mm.restore(scope, value, boundary=Boundary(), learning_allowed=lambda: True)
    print('moments on record:', moments, 'bytes stay:', exists, 'retry:', retry.value)
    # LEAD NOTE 2026-12-01 (ruling N4): a death between the commit and AFTER is a stated Limit; the restored bytes stay
    # unrecorded (an empty BEFORE only), the next chain from that record is a `gap`, and a retry is refused.
    empty = mm.Manifest(D, (), 'empty')
    assert exists and moments == ['before'] and boundary.events[0][1]['manifest_sha256'] == empty.sha256
    assert 'requires an empty learning store' in str(retry.value)
    following = mm.chain(empty, mm.snapshot(scope))
    assert following.status == 'gap' and not following.writable
    assert N4_LIMIT in policy()


def test_n4_control_an_ordinary_removal_records_before_after_and_removed(scope):
    target = put(scope.home, 'evidence/checks/a.py')
    boundary = Boundary()
    result = mm.remove(scope, [mm.RetainedEntry(D, ('evidence/checks/a.py',), OLD)], [D], boundary=boundary,
                       learning_allowed=lambda: True, previous_after=mm.snapshot(scope))
    assert result.status == 'complete' and not target.exists()
    assert [kind for kind, _ in boundary.events] == ['memory_manifest', 'memory_manifest', 'memory_removed']


# ---------------------------------------------------------------------------------------------------------------
# N5. R-F11 removed the after-bytes, but restore still rewrites the whole undo intent (every name declared so far)
# before each file, so the intent bytes written grow with the square of the file count. At the stated bound of
# 50,000 files that is on the order of 10^11 bytes written and fsynced. The policy states a quadratic Limit for
# `remove` only.

def _intent_bytes_for_restore(scope, monkeypatch, count):
    from g6.distill import ledger
    written = []
    real = ledger._replace_intent

    def replace_intent(content):
        written.append(len(content))
        return real(content)

    monkeypatch.setattr(ledger, '_replace_intent', replace_intent)
    rows = {f'evidence/checks/{i:04d}.py': b'x' for i in range(count)}
    mm.restore(scope, bundle(rows), boundary=Boundary(), learning_allowed=lambda: True)
    monkeypatch.setattr(ledger, '_replace_intent', real)
    return sum(written), len(written)


def test_n5_states_the_limit_restore_intent_bytes_grow_with_the_square_of_the_file_count(scope, monkeypatch):
    count = 300
    total, rewrites = _intent_bytes_for_restore(scope, monkeypatch, count)
    print(f'{count} one-byte files: {rewrites} intent rewrites, {total} intent bytes, {total / count:.0f} per file')
    # LEAD NOTE 2026-12-01 (ruling N5): quadratic restore-intent cost is a stated Limit; one rewrite per file, the
    # i-th holding at least the i names declared so far (each 23 bytes or more), so total >= 23 * n(n+1)/2.
    assert rewrites >= count, rewrites
    assert total >= 23 * count * (count + 1) // 2, total
    assert N5_LIMIT in policy()


def test_n5_control_two_files_stay_within_the_same_per_file_allowance(scope, monkeypatch):
    total, rewrites = _intent_bytes_for_restore(scope, monkeypatch, 2)
    assert total <= 2_000 * 2, total


# ---------------------------------------------------------------------------------------------------------------
# N6. Limit sentence: "`restore` and `remove` act only when the workflow record stores their BEFORE event; with the
# record switched off, or on a run the record never started, they refuse and change nothing." Both run pending
# transaction recovery (R-F6) before the BEFORE event, so with a crash-left intent a refused call changes the
# store (here it deletes the half-restored file) and still says it refused.

CHILD = r'''
import os, sys, json
from g6.harness import memory_manifest as mm
from g6.harness.workflow.typed_writer import WriteResult
real, calls = mm.retain_before_write, []
def crash_on_second(path, **kwargs):
    calls.append(path)
    if len(calls) == 2:
        os._exit(9)
    return real(path, **kwargs)
mm.retain_before_write = crash_on_second
class Boundary:
    def write(self, kind, data):
        return WriteResult('written')
job = json.loads(sys.argv[1])
mm.restore(mm.HomeScope(job["home"], job["scope"]), job["bundle"], boundary=Boundary(), learning_allowed=lambda: True)
'''


class Off:
    def __init__(self):
        self.events = []

    def write(self, kind, data):
        self.events.append(kind)
        return WriteResult('off')


def _crash_in_restore(scope, value):
    import json
    import subprocess
    import sys
    job = dict(home=str(scope.home), scope=D, bundle=value)
    done = subprocess.run([sys.executable, '-c', CHILD, json.dumps(job)], timeout=120, capture_output=True, text=True,
                          env={**os.environ, 'G6_HOME': str(scope.home), 'PYTHONDONTWRITEBYTECODE': '1'})
    assert done.returncode == 9, (done.returncode, done.stderr[-2000:])


@pytest.mark.parametrize('operation', ['restore', 'remove'])
def test_n6_a_refused_call_with_the_record_off_completes_pending_recovery_and_changes_nothing_else(scope, operation):
    value = bundle({'evidence/checks/a.py': b'first', 'evidence/checks/b.py': b'second'})
    _crash_in_restore(scope, value)
    half = scope.home / 'evidence/checks/a.py'
    assert half.exists() and (scope.home / 'distill/authority_intent.json').exists()   # the crash left an intent
    before = sorted(p.relative_to(scope.home).as_posix() for p in scope.home.rglob('*') if p.is_file())
    with pytest.raises(ValueError, match='learning event not recorded|requires an empty'):
        if operation == 'restore':
            mm.restore(scope, value, boundary=Off(), learning_allowed=lambda: True)
        else:
            mm.remove(scope, [], [], boundary=Off(), learning_allowed=lambda: True,
                      previous_after=mm.Manifest(D, (), 'empty'))
    after = sorted(p.relative_to(scope.home).as_posix() for p in scope.home.rglob('*') if p.is_file())
    print('files before the refused call:', before, 'after:', after)
    # LEAD NOTE 2026-12-01 (ruling N6): the Limit is reworded, not the code; a refused call completes pending recovery
    # (removing the intent and the half-restored file) and changes nothing else.
    assert after == sorted(set(before) - {'distill/authority_intent.json', 'evidence/checks/a.py'})
    assert N6_LIMIT in policy()


def test_n6_control_without_a_pending_intent_a_refused_call_changes_nothing(scope):
    target = put(scope.home, 'evidence/checks/a.py')
    with pytest.raises(ValueError, match='learning event not recorded'):
        mm.remove(scope, [mm.RetainedEntry(D, ('evidence/checks/a.py',), OLD)], [D], boundary=Off(),
                  learning_allowed=lambda: True, previous_after=mm.snapshot(scope))
    assert target.read_bytes() == b'a'


# ---------------------------------------------------------------------------------------------------------------
# Pins for the snapshot's own member reader `_read_member` (R-F4 item 3). The lane and repair tests pin these rules
# on `_read` only; these pass on the commit and kill mutants m05, m06, m07.

def test_pin_snapshot_member_over_the_file_bound_is_never_opened(scope, monkeypatch):
    put(scope.home, 'evidence/checks/a.py', b'123')
    monkeypatch.setattr(mm, 'MAX_BYTES', 2)
    opened = []
    real = os.open
    monkeypatch.setattr(os, 'open', lambda path, *a, **k: opened.append(os.fspath(path)) or real(path, *a, **k))
    assert mm._scan(scope, total_bound=False).status == 'contaminated'
    assert not [p for p in opened if p.endswith('a.py')]


@pytest.mark.parametrize('moment', ['during', 'after'])
def test_pin_snapshot_member_identity_is_compared_during_and_after_the_read(scope, monkeypatch, moment):
    put(scope.home, 'evidence/checks/a.py')
    real_fstat, real_plain = os.fstat, mm.plain_file
    fstats, plains = [], []

    def fstat(fd):
        found = real_fstat(fd)
        fstats.append(found)
        return found

    def plain_file(path):
        found = real_plain(path)
        plains.append(found)
        return found

    real_identity = mm._identity

    def identity(found):
        value = real_identity(found)
        if moment == 'during' and len(fstats) == 2 and found is fstats[1]:
            return value + ('changed',)
        if moment == 'after' and len(plains) == 2 and found is plains[1]:
            return value + ('changed',)
        return value

    monkeypatch.setattr(os, 'fstat', fstat)
    monkeypatch.setattr(mm, 'plain_file', plain_file)
    monkeypatch.setattr(mm, '_identity', identity)
    assert mm.snapshot(scope).status == 'contaminated'


# ---------------------------------------------------------------------------------------------------------------
# Sound checks of the repair (expected to pass).

def test_sound_a_rename_during_the_read_is_refused_and_a_rename_keeps_the_link_count(scope, monkeypatch):
    """The builder's R-F1 departure: an ordinary rename does not change st_nlink; the final path check refuses it."""
    source = put(scope.home, 'evidence/checks/a.py')
    nlink = os.lstat(source).st_nlink
    os.replace(source, source.with_name('b.py'))
    assert os.lstat(source.with_name('b.py')).st_nlink == nlink
    os.replace(source.with_name('b.py'), source)
    assert mm.snapshot(scope).status == 'valid'
    real, calls = mm.contained, []

    def contained(home, relative, **kwargs):
        calls.append(relative)
        if relative == 'evidence/checks/a.py' and calls.count(relative) == 2:
            os.replace(source, source.with_name('moved.py'))   # between the read and the final path check
        return real(home, relative, **kwargs)

    monkeypatch.setattr(mm, 'contained', contained)
    assert mm.snapshot(scope).status == 'unreadable'

def test_sound_a_generator_inventory_is_still_checked_whole(scope):
    put(scope.home, 'evidence/checks/a.py')
    anchor = mm.snapshot(scope)
    rows = (row for row in [mm.RetainedEntry(D, ('evidence/checks/a.py',), OLD),
                            mm.RetainedEntry(digest('other'), ('evidence/checks/absent.py',), OLD)])
    boundary = Boundary()
    with pytest.raises(ValueError, match='absent'):
        mm.remove(scope, rows, [D], boundary=boundary, learning_allowed=lambda: True, previous_after=anchor)
    assert boundary.events == [] and (scope.home / 'evidence/checks/a.py').exists()


def test_sound_an_anchor_from_restore_lets_removal_run_and_chains(scope):
    after = mm.restore(scope, bundle({'evidence/checks/a.py': b'a', 'evidence/checks/b.py': b'b'}),
                       boundary=Boundary(), learning_allowed=lambda: True)
    boundary = Boundary()
    result = mm.remove(scope, [mm.RetainedEntry(D, ('evidence/checks/a.py',), OLD),
                               mm.RetainedEntry(digest('b'), ('evidence/checks/b.py',), OLD)], [D],
                       boundary=boundary, learning_allowed=lambda: True, previous_after=after)
    assert result.status == 'complete'
    removed_after = boundary.events[1][1]
    assert removed_after['moment'] == 'after' and removed_after['manifest_sha256'] == mm.snapshot(scope).sha256
    assert mm.chain(mm.snapshot(scope), mm.snapshot(scope)).status == 'valid'


def test_sound_a_lock_named_member_folder_is_skipped_but_intent_folder_is_unreadable(scope):
    put(scope.home, 'evidence/checks/a.py')
    put(scope.home, 'distill/failure_records.lock', b'')
    assert mm.snapshot(scope).status == 'valid'
    put(scope.home, 'evidence/checks/.authority-undo-' + '0' * 32, b'x')
    assert mm.snapshot(scope).status == 'unreadable'


def test_sound_restore_in_the_repaired_order_asks_the_hold_once_per_file_plus_one(scope):
    asks = []
    mm.restore(scope, bundle({f'evidence/checks/{i}.py': b'x' for i in range(3)}), boundary=Boundary(),
               learning_allowed=lambda: asks.append(1) or True)
    assert len(asks) == 4
