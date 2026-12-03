# SPDX-License-Identifier: Apache-2.0
"""Repair 1: byte custody, transaction answers and walk boundaries."""
import base64
import hashlib
import os
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import memory_manifest as mm
from g6.harness.workflow.typed_writer import WriteResult

D = digest('repair scope')
OLD = '2025-01-01T00:00:00+00:00'


class Boundary:
    def __init__(self, answers=()):
        self.events = []
        self.answers = iter(answers)

    def write(self, kind, data):
        self.events.append((kind, data))
        return WriteResult(next(self.answers, 'written'))


def put(home, path, raw=b'a'):
    target = home / path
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


@pytest.fixture
def scope(tmp_path, monkeypatch):
    scope = mm.HomeScope(tmp_path / 'home', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    monkeypatch.delenv('G6_LEARNING', raising=False)
    return scope


def remove(scope, boundary, entries=None, anchor=None):
    entries = entries if entries is not None else [mm.RetainedEntry(D, ('evidence/checks/a.py',), OLD)]
    return mm.remove(scope, entries, [D], boundary=boundary, learning_allowed=lambda: True,
                     previous_after=anchor if anchor is not None else mm.snapshot(scope))


def test_appended_file_snapshots_five_times(scope):
    path = put(scope.home, 'evidence/test_receipts.jsonl')
    time.sleep(0.3)
    with path.open('ab') as stream:
        stream.write(b'second')
    assert [mm.snapshot(scope).status for _ in range(5)] == ['valid'] * 5


@contextmanager
def link_to(target, link):
    try:
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            link.symlink_to(target, target_is_directory=True)
    except OSError as error:
        pytest.skip(f'folder links unavailable: {error}')
    try:
        yield
    finally:
        if os.name == 'nt':
            os.rmdir(link)
        else:
            link.unlink()


def test_link_above_home_allows_restore_and_remove(tmp_path, monkeypatch):
    real = tmp_path / 'profile'
    real.mkdir()
    with link_to(real, tmp_path / 'alias'):
        scope = mm.HomeScope(tmp_path / 'alias' / 'home', D)
        monkeypatch.setenv('G6_HOME', str(tmp_path / 'alias' / 'home'))
        mm.restore(scope, bundle({'evidence/checks/a.py': b'a'}), boundary=Boundary(), learning_allowed=lambda: True)
        assert remove(scope, Boundary()).status == 'complete'


def test_link_at_home_is_contaminated_and_restore_refuses(tmp_path, monkeypatch):
    real = tmp_path / 'real'
    real.mkdir()
    with link_to(real, tmp_path / 'home'):
        scope = mm.HomeScope(tmp_path / 'home', D)
        monkeypatch.setenv('G6_HOME', str(scope.home))
        assert mm.snapshot(scope).status == 'contaminated'
        with pytest.raises(ValueError):
            mm.restore(scope, bundle({'evidence/checks/a.py': b'a'}), boundary=Boundary(),
                       learning_allowed=lambda: True)
        assert not (real / 'evidence/checks/a.py').exists()


def test_second_name_is_contaminated(scope, tmp_path):
    path = put(scope.home, 'evidence/checks/a.py')
    second = tmp_path / 'second'
    os.link(path, second)
    try:
        assert mm.snapshot(scope).status == 'contaminated'
    finally:
        second.unlink()


@pytest.mark.skipif(os.name == 'nt', reason='two case aliases require a case-sensitive filesystem')
def test_case_alias_listing_is_contaminated(scope):
    put(scope.home, 'evidence/checks/a.py')
    put(scope.home, 'evidence/checks/A.py')
    assert mm.snapshot(scope).status == 'contaminated'


def test_junction_member_is_contaminated(scope, tmp_path):
    folder = scope.home / 'distill'
    folder.mkdir(parents=True)
    target = tmp_path / 'elsewhere'
    target.mkdir()
    with link_to(target, folder / 'member'):
        assert mm.snapshot(scope).status == 'contaminated'


def test_listed_member_vanishing_is_unreadable(scope, monkeypatch):
    path = put(scope.home, 'evidence/checks/a.py')
    real = os.scandir

    @contextmanager
    def listing(folder):
        with real(folder) as stream:
            yield stream
        if Path(folder) == path.parent:
            path.unlink()

    monkeypatch.setattr(os, 'scandir', listing)
    assert mm.snapshot(scope).status == 'unreadable'


def test_file_limit_cut_has_incomplete_digest(scope, monkeypatch):
    for index in range(3):
        put(scope.home, f'evidence/checks/{index}.py')
    monkeypatch.setattr(mm, 'MAX_FILES', 2)
    cut = mm.snapshot(scope)
    assert cut.status == 'contaminated'
    complete = mm.Manifest(D, cut.files, 'valid' if cut.files else 'empty')
    assert cut.sha256 != complete.sha256


def test_oversized_removal_can_leave_an_oversized_store(scope, monkeypatch):
    for name in 'abc':
        put(scope.home, f'evidence/checks/{name}.py', b'x' * 60)
    anchor = mm.snapshot(scope)
    monkeypatch.setattr(mm, 'MAX_BYTES', 100)
    boundary = Boundary()
    result = remove(scope, boundary, anchor=anchor)
    assert result.status == 'complete'
    assert boundary.events[-2][1]['writable'] is False
    assert boundary.events[-1][1]['status'] == 'complete'


@pytest.mark.parametrize('missing', ['evidence/checks/unselected.py', 'distill/missing.jsonl'])
def test_every_inventory_dependency_must_exist(scope, missing):
    target = put(scope.home, 'evidence/checks/a.py')
    entries = [mm.RetainedEntry(D, ('evidence/checks/a.py',), OLD),
               mm.RetainedEntry(digest('unselected'), (missing,), OLD)]
    boundary = Boundary()
    with pytest.raises(ValueError, match='absent'):
        remove(scope, boundary, entries)
    assert target.exists() and boundary.events == []


@pytest.mark.parametrize('path', ['distill/FAILURE_RECORDS.LOCK', 'distill/AUTHORITY_INTENT.JSON',
                                'evidence/checks/.AUTHORITY-UNDO-ab'])
def test_coordination_bundle_names_are_refused_in_any_case(path):
    with pytest.raises(ValueError, match='coordination'):
        mm.validate_backup(bundle({path: b'x'}), D)


def test_restore_after_detects_an_unlisted_file_after_commit(scope, monkeypatch):
    real = mm._read

    def read(*args):
        result = real(*args)
        put(scope.home, 'evidence/checks/unlisted.py')
        return result

    monkeypatch.setattr(mm, '_read', read)
    boundary = Boundary()
    with pytest.raises(ValueError, match='restored store differs from its bundle'):
        mm.restore(scope, bundle({'evidence/checks/a.py': b'a'}), boundary=boundary, learning_allowed=lambda: True)
    assert (scope.home / 'evidence/checks/a.py').exists()
    assert boundary.events[-1][1]['files'] == 2


@pytest.mark.parametrize('operation', ['restore', 'remove'])
def test_missing_after_event_reports_committed_failure(scope, operation):
    boundary = Boundary(['written', 'missing'])
    if operation == 'restore':
        with pytest.raises(ValueError, match='restore committed; its after event is not recorded'):
            mm.restore(scope, bundle({'evidence/checks/a.py': b'a'}), boundary=boundary,
                       learning_allowed=lambda: True)
        assert (scope.home / 'evidence/checks/a.py').exists()
    else:
        put(scope.home, 'evidence/checks/a.py')
        assert remove(scope, boundary).status == 'error'
        assert boundary.events[-1][1]['status'] == 'error'


@pytest.mark.parametrize('operation', ['restore', 'remove'])
def test_real_record_off_refuses_without_changing_files(scope, monkeypatch, operation):
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary
    from tests.workflow.kit import PROJECT, TASK, started
    monkeypatch.setenv('G6_WORKFLOW_RECORD', 'on')
    record = ProjectRecord(PROJECT)
    boundary = EventBoundary(record, TASK, started(record), 'c' * 64, 'unknown')
    monkeypatch.setenv('G6_WORKFLOW_RECORD', 'off')
    if operation == 'remove':
        target = put(scope.home, 'evidence/checks/a.py')
        with pytest.raises(ValueError, match='learning event not recorded'):
            remove(scope, boundary)
        assert target.read_bytes() == b'a'
    else:
        with pytest.raises(ValueError, match='learning event not recorded'):
            mm.restore(scope, bundle({'evidence/checks/a.py': b'a'}), boundary=boundary,
                       learning_allowed=lambda: True)
        assert not (scope.home / 'evidence/checks/a.py').exists()


def test_restore_fortieth_read_rolls_back_sixty_files(scope, monkeypatch):
    real, calls = mm._read, []

    def read(*args):
        calls.append(args)
        if len(calls) == 40:
            raise OSError('fortieth read failed')
        return real(*args)

    monkeypatch.setattr(mm, '_read', read)
    rows = {f'evidence/checks/{i:02d}.py': b'x' for i in range(60)}
    with pytest.raises(OSError, match='fortieth'):
        mm.restore(scope, bundle(rows), boundary=Boundary(), learning_allowed=lambda: True)
    assert all(not (scope.home / path).exists() for path in rows)
    assert not (scope.home / 'distill/authority_intent.json').exists()


def test_unsorted_and_repeated_manifests_are_unwritable():
    a = mm.File('evidence/checks/a.py', 0o100644, 1, D)
    b = replace(a, path='evidence/checks/b.py')
    one = mm.Manifest(D, (a,), 'valid')
    assert not mm.Manifest(D, (b, a), 'valid').writable
    assert not mm.Manifest(D, (a, a), 'valid').writable
    assert mm.chain(one, mm.Manifest(D, (b, a), 'valid')).status == 'gap'


def test_read_size_bound_precedes_open(scope, monkeypatch):
    put(scope.home, 'evidence/checks/a.py', b'123')
    monkeypatch.setattr(mm, 'MAX_BYTES', 2)
    calls = []
    monkeypatch.setattr(os, 'open', lambda *a, **k: calls.append(a))
    with pytest.raises(ValueError, match='store size limit'):
        mm._read(scope, 'evidence/checks/a.py')
    assert calls == []


@pytest.mark.parametrize('changed', [2, 3])
def test_read_compares_identity_during_and_after(scope, monkeypatch, changed):
    put(scope.home, 'evidence/checks/a.py')
    real, seen = mm._identity, []

    def identity(info):
        # Each observation is compared with the original stat object.
        result = real(info)
        seen.append(info)
        if len(seen) == 2 * changed - 1:
            return result + ('changed',)
        return result

    monkeypatch.setattr(mm, '_identity', identity)
    with pytest.raises(ValueError, match='changed while reading'):
        mm._read(scope, 'evidence/checks/a.py')


def test_snapshot_total_bound_is_contaminated(scope, monkeypatch):
    put(scope.home, 'evidence/checks/a.py', b'12')
    put(scope.home, 'evidence/checks/b.py', b'34')
    monkeypatch.setattr(mm, 'MAX_BYTES', 3)
    assert mm.snapshot(scope).status == 'contaminated'


def test_restore_per_file_mismatch_rolls_back(scope, monkeypatch):
    real = mm._read

    def changed(*args):
        entry, raw = real(*args)
        return replace(entry, sha256=digest('changed')), raw

    monkeypatch.setattr(mm, '_read', changed)
    with pytest.raises(ValueError, match='restored file mode or bytes differ'):
        mm.restore(scope, bundle({'evidence/checks/a.py': b'a'}), boundary=Boundary(), learning_allowed=lambda: True)
    assert not (scope.home / 'evidence/checks/a.py').exists()


def test_reversed_bundle_cannot_supply_its_own_reversed_digest():
    value = bundle({'evidence/checks/a.py': b'a', 'evidence/checks/b.py': b'b'})
    value['files'].reverse()
    value['manifest_sha256'] = mm.Manifest(D, tuple(mm.File(f['path'], f['mode'], f['length'], f['sha256'])
                                                  for f in value['files']), 'valid').sha256
    with pytest.raises(ValueError, match='backup manifest differs'):
        mm.validate_backup(value, D)


def test_backup_contaminated_store_is_refused(scope, monkeypatch):
    monkeypatch.setattr(mm, 'snapshot', lambda scope: mm.Manifest(D, (), 'contaminated'))
    with pytest.raises(ValueError, match='not writable'):
        mm.backup(scope)


def test_backup_second_snapshot_must_agree(scope, monkeypatch):
    put(scope.home, 'evidence/checks/a.py')
    first = mm.snapshot(scope)
    values = iter([first, mm.Manifest(D, (), 'empty')])
    monkeypatch.setattr(mm, 'snapshot', lambda scope: next(values))
    with pytest.raises(ValueError, match='store changed during backup'):
        mm.backup(scope)


def test_dependency_changed_inside_transaction_is_not_deleted(scope, monkeypatch):
    target = put(scope.home, 'evidence/checks/a.py')
    real = mm._read

    def changed(*args):
        entry, raw = real(*args)
        return replace(entry, sha256=digest('changed')), raw

    monkeypatch.setattr(mm, '_read', changed)
    with pytest.raises(ValueError, match='deletion dependency changed'):
        remove(scope, Boundary())
    assert target.read_bytes() == b'a'


def test_unfit_after_gives_error_in_return_and_event(scope, monkeypatch):
    put(scope.home, 'evidence/checks/a.py')
    boundary = Boundary()

    def write(kind, data):
        boundary.events.append((kind, data))
        if kind == 'memory_manifest' and data['moment'] == 'before':
            put(scope.home, 'distill/authority_intent.extra')
        return WriteResult('written')

    boundary.write = write
    assert remove(scope, boundary).status == 'error'
    assert boundary.events[-1][1]['status'] == 'error'


def test_contaminated_event_is_not_writable():
    boundary = Boundary()
    answer = mm.record(boundary, mm.Manifest(D, (), 'contaminated'), 'before')
    assert answer.status == 'written'
    assert boundary.events[0][1]['writable'] is False


def test_repeated_entry_dependency_is_refused():
    with pytest.raises(ValueError, match='duplicate'):
        mm.RetainedEntry(D, ('evidence/checks/a.py',) * 2, OLD)


def test_identity_uses_the_six_portable_fields():
    found = SimpleNamespace(st_dev=1, st_ino=2, st_mode=3, st_nlink=4, st_size=5, st_mtime_ns=6, st_ctime_ns=7)
    assert mm._identity(found) == (1, 2, 3, 4, 5, 6)


@pytest.mark.parametrize('status', ['contaminated', 'unreadable'])
def test_incomplete_preimage_is_separate(status):
    a = mm.File('evidence/checks/a.py', 0o100644, 1, D)
    value = mm.Manifest(D, (a,), status)
    assert value.sha256 == digest(['g6.memory_manifest.incomplete.v1', D, status, [a.body()]])
    assert value.sha256 != replace(value, status='valid').sha256


@pytest.mark.parametrize('operation', ['restore', 'remove'])
@pytest.mark.parametrize('answer', ['missing', 'off', None])
def test_before_refusal_precedes_transaction_pure(monkeypatch, operation, answer):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    recovered = []

    @contextmanager
    def writer(*, reading=False):
        assert reading, 'transaction entered despite refused BEFORE'
        recovered.append(True)
        yield

    empty = mm.Manifest(D, (), 'empty')

    def scan(*a, **k):
        assert recovered, 'snapshot preceded recovery'
        return empty

    monkeypatch.setattr(mm, 'failure_writer', writer)
    monkeypatch.setattr(mm, 'snapshot', scan)
    monkeypatch.setattr(mm, '_scan', scan)
    boundary = SimpleNamespace(write=lambda *a: None if answer is None else WriteResult(answer))
    with pytest.raises(ValueError, match='learning event not recorded'):
        if operation == 'restore':
            mm.restore(scope, bundle({}), boundary=boundary, learning_allowed=lambda: True)
        else:
            mm.remove(scope, [], [], boundary=boundary, learning_allowed=lambda: True, previous_after=empty)
    assert recovered == [True]


@pytest.mark.parametrize('operation', ['restore', 'remove'])
def test_after_refusal_pure(monkeypatch, operation):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    monkeypatch.setattr(mm, 'failure_writer', lambda **k: __import__('contextlib').nullcontext())
    empty = mm.Manifest(D, (), 'empty')
    monkeypatch.setattr(mm, 'snapshot', lambda *a: empty)
    monkeypatch.setattr(mm, '_scan', lambda *a, **k: empty)
    boundary = Boundary(['duplicate', 'missing'])
    if operation == 'restore':
        with pytest.raises(ValueError, match='restore committed; its after event is not recorded'):
            mm.restore(scope, bundle({}), boundary=boundary, learning_allowed=lambda: True)
    else:
        assert mm.remove(scope, [], [], boundary=boundary, learning_allowed=lambda: True,
                         previous_after=empty).status == 'error'
        assert boundary.events[-1][1]['status'] == 'error'


def test_missing_removed_event_returns_error_pure(monkeypatch):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    monkeypatch.setattr(mm, 'failure_writer', lambda **k: __import__('contextlib').nullcontext())
    empty = mm.Manifest(D, (), 'empty')
    monkeypatch.setattr(mm, '_scan', lambda *a, **k: empty)
    boundary = Boundary(['written', 'written', 'missing'])
    assert mm.remove(scope, [], [], boundary=boundary, learning_allowed=lambda: True,
                     previous_after=empty).status == 'error'


@pytest.mark.parametrize('changed', [None, 2, 3, 'oversize'])
def test_reader_limits_and_identity_without_filesystem(monkeypatch, changed):
    import io
    import stat
    info = SimpleNamespace(st_dev=1, st_ino=2, st_mode=stat.S_IFREG | 0o644, st_nlink=1,
                           st_size=1, st_mtime_ns=3)
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setattr(mm, '_path', lambda *a: scope.home / 'a')
    opened, during, after = (SimpleNamespace(**vars(info)) for _ in range(3))
    path_stats, handle_stats = iter([info, after]), iter([opened, during])
    monkeypatch.setattr(mm, 'plain_file', lambda *a: next(path_stats))
    real_fstat = os.fstat
    monkeypatch.setattr(os, 'fstat', lambda fd: next(handle_stats) if fd == 123 else real_fstat(fd))
    calls = []

    class Stream(io.BytesIO):
        def fileno(self):
            return 123

    monkeypatch.setattr(os, 'fdopen', lambda *a: Stream(b'a'))
    monkeypatch.setattr(os, 'open', lambda *a: calls.append(a) or 123)
    real = mm._identity

    def identity(found):
        return real(found) + (('changed',) if (changed == 2 and found is during)
                             or (changed == 3 and found is after) else ())

    monkeypatch.setattr(mm, '_identity', identity)
    if changed == 'oversize':
        monkeypatch.setattr(mm, 'MAX_BYTES', 0)
        with pytest.raises(ValueError, match='store size limit'):
            mm._read(scope, 'evidence/checks/a.py')
        assert calls == []
    elif changed:
        with pytest.raises(ValueError, match='changed while reading'):
            mm._read(scope, 'evidence/checks/a.py')
    else:
        entry, raw = mm._read(scope, 'evidence/checks/a.py')
        assert entry.sha256 == hashlib.sha256(b'a').hexdigest() and raw == b'a'


@pytest.mark.parametrize('kind', ['plain', 'case', 'hardlink', 'junction', 'vanished', 'total', 'count',
                                'frozen', 'lock', 'intent', 'undo'])
def test_scan_members_and_bounds_pure(monkeypatch, kind):
    import stat
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    paths, listings = [], []
    names = {'case': ['a', 'A'], 'frozen': ['held_out'], 'lock': ['FAILURE_RECORDS.LOCK'],
             'intent': ['AUTHORITY_INTENT.JSON'], 'undo': ['.AUTHORITY-UNDO-ab']}.get(kind, ['a', 'b'])
    monkeypatch.setattr(mm, 'ROOTS', ('distill',))
    monkeypatch.setattr(mm, '_path', lambda scope, relative: paths.append(relative) or scope.home / relative)
    monkeypatch.setattr(mm, 'contained', lambda home, relative, **k: home / relative)

    def lstat(path):
        if path == scope.home / 'distill':
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0)
        if kind == 'vanished':
            raise FileNotFoundError('listed member vanished')
        return SimpleNamespace(st_mode=stat.S_IFREG, st_nlink=2 if kind == 'hardlink' else 1,
                               st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT if kind == 'junction' else 0)

    @contextmanager
    def listing(path):
        listings.append(path)
        yield iter(SimpleNamespace(name=n) for n in names)

    monkeypatch.setattr(os, 'lstat', lstat)
    monkeypatch.setattr(os, 'scandir', listing)
    monkeypatch.setattr(mm, '_read_member', lambda scope, relative, path:
                        (mm.File(relative, stat.S_IFREG | 0o644, 1, D), b'a'))
    if kind == 'total':
        monkeypatch.setattr(mm, 'MAX_BYTES', 1)
    if kind == 'count':
        monkeypatch.setattr(mm, 'MAX_FILES', 1)
    value = mm.snapshot(scope)
    assert value.status == ('valid' if kind == 'plain' else 'empty' if kind in ('frozen', 'lock') else
                            'unreadable' if kind in ('vanished', 'intent', 'undo') else 'contaminated')
    assert paths == ['distill'] and listings == [scope.home / 'distill']
    if kind in ('count', 'total'):
        assert value.sha256 != replace(value, status='valid' if value.files else 'empty').sha256


def test_removal_ignores_only_total_bound_pure(monkeypatch):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    before = mm.Manifest(D, (mm.File('distill/a', 0o100644, 60, D), mm.File('distill/b', 0o100644, 60, D)), 'valid')
    monkeypatch.setattr(mm, 'MAX_BYTES', 100)
    assert not before.writable
    scans = []

    def scan(scope, *, total_bound):
        scans.append(total_bound)
        return before

    monkeypatch.setattr(mm, '_scan', scan)
    monkeypatch.setattr(mm, 'failure_writer', lambda **k: __import__('contextlib').nullcontext())
    boundary = Boundary()
    entry = mm.RetainedEntry(D, ('distill/a',), OLD)
    result = mm.remove(scope, [entry], [D], boundary=boundary, learning_allowed=lambda: True, previous_after=before)
    assert result.status == 'partial' and result.retained == ('distill/a',)
    assert scans == [False, False]
    assert boundary.events[-2][1]['writable'] is False
    assert boundary.events[-1][1]['status'] == 'partial'


def test_absent_unselected_dependency_precedes_event_pure(monkeypatch):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    before = mm.Manifest(D, (mm.File('distill/a', 0o100644, 1, D),), 'valid')
    monkeypatch.setattr(mm, '_scan', lambda *a, **k: before)
    monkeypatch.setattr(mm, 'failure_writer', lambda **k: __import__('contextlib').nullcontext())
    rows = [mm.RetainedEntry(D, ('distill/a',), OLD),
            mm.RetainedEntry(digest('other'), ('distill/absent',), OLD)]
    boundary = Boundary()
    with pytest.raises(ValueError, match='deletion dependency absent from manifest'):
        mm.remove(scope, rows, [D], boundary=boundary, learning_allowed=lambda: True, previous_after=before)
    assert boundary.events == []


@pytest.mark.parametrize('mismatch', [False, True])
def test_restore_unplanned_declaration_and_after_equality_pure(monkeypatch, mismatch):
    import io
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    value = bundle({'evidence/checks/a.py': b'a'})
    entry, raw = mm.validate_backup(value, D)[0]
    after = mm.Manifest(D, (entry,), 'valid')
    snapshots = iter([mm.Manifest(D, (), 'empty'), after])
    monkeypatch.setattr(mm, 'snapshot', lambda *a: next(snapshots))
    monkeypatch.setattr(mm, 'failure_writer', lambda **k: __import__('contextlib').nullcontext())
    target = SimpleNamespace(parent=SimpleNamespace(mkdir=lambda **k: None), open=lambda *a: io.BytesIO())
    monkeypatch.setattr(mm, '_path', lambda *a: target)
    monkeypatch.setattr(os, 'fsync', lambda *a: None)

    class Stream(io.BytesIO):
        def fileno(self):
            return 123

    target.open = lambda *a: Stream()
    declarations = []
    monkeypatch.setattr(mm, 'retain_before_write', lambda path, **k: declarations.append(k))
    monkeypatch.setattr(mm, '_read', lambda *a: (replace(entry, sha256=digest('changed')) if mismatch else entry, raw))
    asks = []

    def allowed():
        asks.append(True)
        return True

    if mismatch:
        with pytest.raises(ValueError, match='restored file mode or bytes differ'):
            mm.restore(scope, value, boundary=Boundary(), learning_allowed=allowed)
    else:
        assert mm.restore(scope, value, boundary=Boundary(), learning_allowed=allowed) == after
    assert len(asks) == 2
    assert declarations == [{}]


def test_restore_after_mismatch_records_then_raises_pure(monkeypatch):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    values = iter([mm.Manifest(D, (), 'empty'),
                   mm.Manifest(D, (mm.File('distill/extra', 0o100644, 1, D),), 'valid')])
    monkeypatch.setattr(mm, 'snapshot', lambda *a: next(values))
    monkeypatch.setattr(mm, 'failure_writer', lambda **k: __import__('contextlib').nullcontext())
    boundary = Boundary()
    with pytest.raises(ValueError, match='restored store differs from its bundle'):
        mm.restore(scope, bundle({}), boundary=boundary, learning_allowed=lambda: True)
    assert boundary.events[-1][1]['moment'] == 'after'


def test_remove_unfit_after_is_error_pure(monkeypatch):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    empty = mm.Manifest(D, (), 'empty')
    values = iter([empty, mm.Manifest(D, (), 'unreadable')])
    monkeypatch.setattr(mm, '_scan', lambda *a, **k: next(values))
    monkeypatch.setattr(mm, 'failure_writer', lambda **k: __import__('contextlib').nullcontext())
    boundary = Boundary()
    assert mm.remove(scope, [], [], boundary=boundary, learning_allowed=lambda: True,
                     previous_after=empty).status == 'error'
    assert boundary.events[-1][1]['status'] == 'error'


def test_home_resolves_only_parent_pure(monkeypatch):
    parent = Path.cwd() / '.build' / 'resolved-parent'
    calls = []
    monkeypatch.setattr(Path, 'resolve', lambda path: calls.append(path) or parent)
    value = Path.cwd() / '.build' / 'unresolved-home'
    scope = mm.HomeScope(value, D)
    assert scope.home == parent / 'unresolved-home'
    assert calls == [value.parent]
    monkeypatch.setattr(mm, 'g6_home', lambda: value)
    mm._allowed(scope, lambda: True)
    assert calls == [value.parent, value.parent]


def test_lead_policy_limits_and_boundaries():
    policy = ' '.join((Path(mm.__file__).resolve().parents[3] / 'docs/product_global_specs/learning_store_policy.md')
                      .read_text(encoding='utf-8').split())
    sentences = [
        'A link above the home is the person\'s or the system\'s and is followed; the home itself and every path below '
        'it must hold no symbolic link, junction, reparse point, case alias or second name.',
        '`expired` selects nonactive history whose last genuine execution is 180 days or more before `now`, or library '
        'history whose last genuine execution is 365 days or more before it.',
        'A held check never authorizes a restore, an erasure, candidate evaluation or activation.',
        '`backup` and `Library.backup_local` only read the store: they take no boundary and no `learning_allowed`, and '
        'neither the hold nor `G6_LEARNING=off` stops them.',
        "Limit: `validate_backup` checks each file's decoded bytes against its length and SHA-256, not the text of its "
        'base64 encoding: a bundle whose encoding differs only in unused padding bits (`QR==` for `QQ==`) decodes to '
        'the same bytes and is accepted. What is restored is exactly the bytes the digest names.',
        'Limit: `ReplayMethodManifest.created_at` is free text that no rule checks to be a date, so the manifest is '
        'digest-only in every field but `schema` and `created_at`. The date is inside the content id: a changed date '
        'is a different manifest.',
        'Limit: `remove` writes its undo intent again before each deletion, holding the bytes of every file deleted '
        'so far, so its cost grows with the square of the bytes removed in one call.',
        # Review 2 lead rulings N4, N5 and N6: document the existing transaction limits.
        # review 3 N7 (2026-12-01): the N4 Limit now names restore
        'Limit: a process that dies after `remove` or `restore` commits and before it records AFTER (and, for removal, '
        '`memory_removed`) leaves the change unrecorded; a later `remove` given the last recorded AFTER reads it as a '
        '`gap` and refuses. `restore` takes no anchor: after an unrecorded removal that left the store empty, it proceeds.',
        'Limit: `restore` also rewrites its intent before each file, so its cost grows with the square of the file count.',
        # review 3 N9 (2026-12-01)
        'Limit: `restore` and `remove` act only when the workflow record stores their BEFORE event; with the record '
        "switched off, or on a run the record never started, they refuse and change nothing beyond taking the writers' "
        'lock and completing pending transaction recovery.',
    ]
    for sentence in sentences:
        assert sentence in policy


@pytest.mark.parametrize('path', ['distill/held_out/a', 'evidence/checks/.env.local'])
def test_noncarryable_dependency_pure(path):
    with pytest.raises(ValueError):
        mm.RetainedEntry(D, (path,), OLD)


@pytest.mark.parametrize('outside', [False, True])
def test_path_refusal_classification_pure(monkeypatch, outside):
    from g6.core.storage import PathRefused
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)

    def refused(*args):
        raise PathRefused('synthetic refusal', outside=outside)

    monkeypatch.setattr(mm, '_path', refused)
    assert mm.snapshot(scope).status == ('contaminated' if outside else 'unreadable')


@pytest.mark.parametrize('answer', [False, None, 1, 'yes', object()])
def test_hold_requires_literal_true_pure(monkeypatch, answer):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    with pytest.raises(ValueError, match='learning held'):
        mm._allowed(scope, lambda: answer)


def test_hold_switch_and_home_pure(monkeypatch):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    monkeypatch.setenv('G6_LEARNING', 'off')
    with pytest.raises(ValueError, match='learning held'):
        mm._allowed(scope, lambda: True)
    monkeypatch.delenv('G6_LEARNING')
    monkeypatch.setenv('G6_HOME', str(scope.home.parent / 'another'))
    with pytest.raises(ValueError, match='outside current G6_HOME'):
        mm._allowed(scope, lambda: True)


@pytest.mark.parametrize('anchor_kind', ['missing', 'stale', 'foreign', 'gap', 'empty', 'duplicate'])
def test_removal_requires_anchor_and_unique_inventory_pure(monkeypatch, anchor_kind):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    before = mm.Manifest(D, (mm.File('distill/a', 0o100644, 1, D),), 'valid')
    anchors = dict(missing=None, stale=replace(before, files=(replace(before.files[0], sha256=digest('stale')),)),
                   foreign=replace(before, scope_id=digest('foreign')), gap=replace(before, status='gap'),
                   empty=mm.Manifest(D, (), 'empty'), duplicate=before)
    monkeypatch.setattr(mm, '_scan', lambda *a, **k: before)
    monkeypatch.setattr(mm, 'failure_writer', lambda **k: __import__('contextlib').nullcontext())
    entry = mm.RetainedEntry(D, ('distill/a',), OLD)
    boundary = Boundary()
    with pytest.raises(ValueError, match='duplicate' if anchor_kind == 'duplicate' else 'not writable'):
        mm.remove(scope, [entry] * (2 if anchor_kind == 'duplicate' else 1), [D], boundary=boundary,
                  learning_allowed=lambda: True, previous_after=anchors[anchor_kind])
    assert boundary.events == []


def test_changed_dependency_precedes_delete_pure(monkeypatch):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    entry = mm.File('evidence/checks/a', 0o100644, 1, D)
    before = mm.Manifest(D, (entry,), 'valid')
    monkeypatch.setattr(mm, '_scan', lambda *a, **k: before)
    monkeypatch.setattr(mm, 'failure_writer', lambda **k: __import__('contextlib').nullcontext())
    monkeypatch.setattr(mm, '_read', lambda *a: (replace(entry, sha256=digest('changed')), b'a'))
    monkeypatch.setattr(mm, 'retain_before_write', lambda *a, **k: pytest.fail('changed file declared for deletion'))
    monkeypatch.setattr(mm, '_path', lambda *a: pytest.fail('changed dependency reached delete path'))
    with pytest.raises(ValueError, match='deletion dependency changed'):
        mm.remove(scope, [mm.RetainedEntry(D, (entry.path,), OLD)], [D], boundary=Boundary(),
                  learning_allowed=lambda: True, previous_after=before)


@pytest.mark.parametrize('status', ['contaminated', 'changed'])
def test_backup_rechecks_pure(monkeypatch, status):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    entry = mm.File('evidence/checks/a', 0o100644, 1, D)
    before = mm.Manifest(D, (entry,), 'valid')
    sequence = iter([replace(before, status='contaminated')] if status == 'contaminated' else
                    [before, mm.Manifest(D, (), 'empty')])
    monkeypatch.setattr(mm, 'snapshot', lambda *a: next(sequence))
    monkeypatch.setattr(mm, '_read', lambda *a: (entry, b'a'))
    with pytest.raises(ValueError, match='not writable' if status == 'contaminated' else 'store changed during backup'):
        mm.backup(scope)


def test_unsafe_destination_is_refused_pure(monkeypatch):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setattr(mm, 'contained', lambda *a, **k: scope.home / 'evidence/checks/a')
    monkeypatch.setattr(mm, 'resolve_destination', lambda *a: SimpleNamespace(status='unsafe'))
    with pytest.raises(ValueError, match='unsafe learning destination'):
        mm._path(scope, 'evidence/checks/a')


def test_restore_nonempty_scope_refuses_before_event_pure(monkeypatch):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    before = mm.Manifest(D, (mm.File('distill/a', 0o100644, 1, D),), 'valid')
    monkeypatch.setattr(mm, 'snapshot', lambda *a: before)
    monkeypatch.setattr(mm, 'failure_writer', lambda **k: __import__('contextlib').nullcontext())
    boundary = Boundary()
    with pytest.raises(ValueError, match='restore requires an empty learning store'):
        mm.restore(scope, bundle({}), boundary=boundary, learning_allowed=lambda: True)
    assert boundary.events == []


def test_remove_asks_before_each_delete_and_keeps_undo_pure(monkeypatch):
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused-pure', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    entry = mm.File('evidence/checks/a', 0o100644, 1, D)
    before = mm.Manifest(D, (entry,), 'valid')
    values = iter([before, mm.Manifest(D, (), 'empty')])
    monkeypatch.setattr(mm, '_scan', lambda *a, **k: next(values))
    monkeypatch.setattr(mm, 'failure_writer', lambda **k: __import__('contextlib').nullcontext())
    monkeypatch.setattr(mm, '_read', lambda *a: (entry, b'a'))
    removed, declarations, asks = [], [], []
    target = SimpleNamespace(unlink=lambda: removed.append(True))
    monkeypatch.setattr(mm, '_path', lambda *a: target)
    monkeypatch.setattr(mm, 'retain_before_write', lambda path, **k: declarations.append((path, k)))
    result = mm.remove(scope, [mm.RetainedEntry(D, (entry.path,), OLD)], [D], boundary=Boundary(),
                       learning_allowed=lambda: asks.append(True) or True, previous_after=before)
    assert result.status == 'complete' and result.removed == (entry.path,)
    assert asks == [True, True] and removed == [True] and declarations == [(target, {'after': None})]
