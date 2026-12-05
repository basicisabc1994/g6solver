# Review W3a: one bound finding (F11) and the checks of memory_manifest.py that were found sound (cfd4cf9e).
"""The `stable` fixture is the F1 workaround (see test_f1_windows_identity.py); nothing else of the product changes."""
import base64
import copy
import hashlib
import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from g6.core.ledger import digest
from g6.harness import memory_manifest as mm

D = digest('scope')
OLD = '2025-01-01T00:00:00+00:00'


@pytest.fixture(autouse=True)
def stable(monkeypatch):
    monkeypatch.setattr(mm, '_identity', lambda f: (f.st_dev, f.st_ino, f.st_mode, f.st_nlink, f.st_size,
                                                    f.st_mtime_ns))
    monkeypatch.delenv('G6_LEARNING', raising=False)


class Boundary:
    def __init__(self):
        self.events = []

    def write(self, kind, data):
        from g6.harness.workflow.typed_schema import validate
        assert validate(kind, {**data, 'w_version': 1, 'session_id': D, 'seq': 0, 'phase': 'repair'}) == ()
        self.events.append((kind, dict(data)))
        # LEAD NOTE 2026-12-01 (R-F12): the real boundary answers with a WriteResult.
        from g6.harness.workflow.typed_writer import WriteResult
        return WriteResult('written')


def put(home, path, content=b'check bytes'):
    target = Path(home) / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def scope_at(tmp_path, monkeypatch, name='home'):
    scope = mm.HomeScope(tmp_path / name, D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    return scope


def bundle_of(rows, mode=0o100666):
    files = [dict(path=path, mode=mode, length=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                  data=base64.b64encode(raw).decode('ascii')) for path, raw in sorted(rows.items())]
    manifest = mm.Manifest(D, tuple(mm.File(f['path'], f['mode'], f['length'], f['sha256']) for f in files),
                           'valid' if files else 'empty')
    return dict(schema='g6_local_learning_backup_v1', scope_id=D, manifest_sha256=manifest.sha256, files=files)


ROWS = {'evidence/checks/a.py': b'first', 'evidence/checks/b.py': b'second', 'evidence/index/c.json': b'{}'}


# --------------------------------------------------------------------------------------------------------------
# F11: the undo intent is rewritten whole, with every planned file's bytes, before each file

def _intent_bytes(monkeypatch):
    from g6.distill import ledger
    written, real = [], ledger._replace_intent

    def counting(content):
        written.append(len(content))
        return real(content)
    monkeypatch.setattr(ledger, '_replace_intent', counting)
    return written


def test_f11_restoring_n_files_does_not_write_the_store_n_times_over(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    rows = {f'evidence/checks/{index:03d}.py': bytes([65 + index % 26]) * 2000 for index in range(60)}
    payload = sum(len(raw) for raw in rows.values())
    written = _intent_bytes(monkeypatch)
    after = mm.restore(scope, bundle_of(rows), boundary=Boundary(), learning_allowed=lambda: True)
    assert after.status == 'valid' and len(after.files) == 60                # control: the restore itself is right
    total = sum(written)
    print(f'payload {payload} bytes in 60 files; intent rewritten {len(written)} times, {total} bytes, '
          f'{total / payload:.1f} x the payload; largest single intent {max(written)} bytes')
    assert total <= 10 * payload, total / payload


def test_f11_control_two_files_stay_within_the_same_bound(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    rows = {f'evidence/checks/{index:03d}.py': bytes([65 + index]) * 2000 for index in range(2)}
    written = _intent_bytes(monkeypatch)
    mm.restore(scope, bundle_of(rows), boundary=Boundary(), learning_allowed=lambda: True)
    assert sum(written) <= 10 * 4000


# --------------------------------------------------------------------------------------------------------------
# Sound: the manifest digest

def test_sound_digest_preimage_order_and_sensitivity(tmp_path):
    one, two = mm.HomeScope(tmp_path / 'one', D), mm.HomeScope(tmp_path / 'two', D)
    for path in sorted(ROWS):
        put(one.home, path, ROWS[path])
    for path in sorted(ROWS, reverse=True):
        put(two.home, path, ROWS[path])
    first, second = mm.snapshot(one), mm.snapshot(two)
    assert first.status == second.status == 'valid' and first.sha256 == second.sha256      # two homes, same bytes
    assert [f.path for f in first.files] == sorted(ROWS)
    recomputed = digest(['g6.memory_manifest.v1', D, [[f.path, f.mode, f.length, f.sha256] for f in first.files]])
    assert first.sha256 == recomputed
    assert all(f.sha256 == hashlib.sha256(ROWS[f.path]).hexdigest() and f.length == len(ROWS[f.path])
               for f in first.files)
    assert mm.snapshot(mm.HomeScope(one.home, digest('other scope'))).sha256 != first.sha256
    put(two.home, 'evidence/checks/a.py', b'firsu')                                         # one byte
    assert mm.snapshot(two).sha256 != first.sha256
    put(two.home, 'evidence/checks/a.py', ROWS['evidence/checks/a.py'])
    assert mm.snapshot(two).sha256 == first.sha256
    put(two.home, 'evidence/exports/empty.json', b'')                                       # an added empty file
    assert mm.snapshot(two).sha256 != first.sha256
    (two.home / 'evidence/exports/empty.json').unlink()
    os.replace(two.home / 'evidence/checks/b.py', two.home / 'evidence/checks/renamed.py')  # a rename
    assert mm.snapshot(two).sha256 != first.sha256
    # files outside the allowlist, the writers' lock and frozen evaluator data are not learning bytes
    three = mm.HomeScope(tmp_path / 'three', D)
    put(three.home, 'reviews/x.json', b'{}')
    put(three.home, 'distill/failure_records.lock', b'')
    put(three.home, 'distill/held_out/cases/x.json', b'{}')
    assert mm.snapshot(three).status == 'empty'
    put(three.home, 'evidence/checks/.env.local', b'KEY=1')
    assert mm.snapshot(three).status == 'contaminated'


def test_sound_chain_truth_table():
    file_a = mm.File('evidence/checks/a.py', 0o100644, 1, digest('a'))
    file_b = mm.File('evidence/checks/b.py', 0o100644, 1, digest('b'))
    empty, one, two = mm.Manifest(D, (), 'empty'), mm.Manifest(D, (file_a,), 'valid'), mm.Manifest(D, (file_a, file_b), 'valid')
    assert mm.chain(None, empty).status == 'empty' and mm.chain(None, empty).previous_after_sha256 is None
    assert mm.chain(None, one).status == 'gap'
    assert mm.chain(empty, empty).status == 'empty' and mm.chain(empty, empty).previous_after_sha256 == empty.sha256
    for previous, before in ((empty, one), (one, empty), (one, two), (two, one)):
        linked = mm.chain(previous, before)
        assert linked.status == 'gap' and not linked.writable
    assert mm.chain(one, one).status == 'valid' and mm.chain(one, one).writable
    assert mm.chain(replace(one, scope_id=digest('foreign')), one).status == 'contaminated'
    for status in ('gap', 'contaminated', 'unreadable'):
        assert not mm.chain(replace(one, status=status), one).writable
        assert not mm.chain(one, replace(one, status=status)).writable
    assert not mm.chain(one, mm.Manifest(D, (file_b, file_a), 'valid')).writable        # unsorted entries
    assert not mm.chain(one, mm.Manifest(D, (file_a, file_a), 'valid')).writable        # a duplicate path
    assert not mm.chain(one, mm.Manifest(D, (), 'valid')).writable                      # 'valid' with nothing in it
    assert not mm.chain(one, mm.Manifest(D, (file_a,), 'empty')).writable               # 'empty' with a file
    assert not mm.chain(one, replace(one, entries=mm.MAX_METHODS + 1)).writable


# --------------------------------------------------------------------------------------------------------------
# Sound: backup validation and restore

def test_sound_a_bundle_with_a_row_added_removed_renamed_or_changed_is_refused():
    bundle = bundle_of(ROWS)
    assert len(mm.validate_backup(bundle, D)) == 3
    extra = bundle_of({'evidence/checks/z.py': b'new'})['files'][0]
    changes = {
        'added': bundle['files'] + [extra],
        'removed': bundle['files'][:-1],
        'renamed': [dict(bundle['files'][0], path='evidence/checks/renamed.py')] + bundle['files'][1:],
        'reordered': list(reversed(bundle['files'])),
        'mode': [dict(bundle['files'][0], mode=0o100644)] + bundle['files'][1:],
        'length': [dict(bundle['files'][0], length=6)] + bundle['files'][1:],
        'bytes': [dict(bundle['files'][0], data=base64.b64encode(b'firsu').decode())] + bundle['files'][1:],
        'digest': [dict(bundle['files'][0], sha256=digest('x'))] + bundle['files'][1:],
        'held_out': [dict(bundle['files'][0], path='distill/held_out/a.json')] + bundle['files'][1:],
        'outside': [dict(bundle['files'][0], path='reviews/a.json')] + bundle['files'][1:],
        'secret': [dict(bundle['files'][0], path='evidence/checks/.env')] + bundle['files'][1:],
        'directory mode': [dict(bundle['files'][0], mode=0o040755)] + bundle['files'][1:],
        'bool mode': [dict(bundle['files'][0], mode=True)] + bundle['files'][1:],
    }
    for name, files in changes.items():
        with pytest.raises(ValueError):
            mm.validate_backup(dict(copy.deepcopy(bundle), files=files), D)
            pytest.fail(name)
    for name, changed in (('schema', dict(bundle, schema='v2')), ('extra key', dict(bundle, note='x')),
                          ('scope', dict(bundle, scope_id=digest('foreign'))), ('not a dict', [bundle])):
        with pytest.raises(ValueError):
            mm.validate_backup(changed, D)
            pytest.fail(name)


def test_sound_restore_refuses_a_nonempty_scope_another_home_and_a_linked_destination(tmp_path, monkeypatch):
    bundle = bundle_of(ROWS)
    scope = scope_at(tmp_path, monkeypatch)
    existing = put(scope.home, 'evidence/exports/kept.json', b'mine')
    boundary = Boundary()
    with pytest.raises(ValueError, match='empty'):
        mm.restore(scope, bundle, boundary=boundary, learning_allowed=lambda: True)
    assert existing.read_bytes() == b'mine' and boundary.events == []
    assert not (scope.home / 'evidence/checks').exists()
    elsewhere = mm.HomeScope(tmp_path / 'not_the_current_home', D)
    with pytest.raises(ValueError, match='outside current G6_HOME'):
        mm.restore(elsewhere, bundle, boundary=boundary, learning_allowed=lambda: True)
    assert not elsewhere.home.exists() and boundary.events == []
    if os.name == 'nt':
        import _winapi
        linked = scope_at(tmp_path, monkeypatch, 'linked')
        target = tmp_path / 'target_of_link'
        target.mkdir()
        (linked.home / 'evidence').mkdir(parents=True)
        _winapi.CreateJunction(str(target), str(linked.home / 'evidence' / 'checks'))
        try:
            with pytest.raises(ValueError):
                mm.restore(linked, bundle, boundary=boundary, learning_allowed=lambda: True)
            assert list(target.iterdir()) == [] and boundary.events == []
        finally:
            os.rmdir(linked.home / 'evidence' / 'checks')


def test_sound_a_failure_in_the_middle_of_restore_leaves_nothing(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    bundle = bundle_of(ROWS)
    real, seen = mm._read, []

    def failing(scope_, relative):
        seen.append(relative)
        if len(seen) == 2:
            raise OSError('disk went away')
        return real(scope_, relative)
    monkeypatch.setattr(mm, '_read', failing)
    boundary = Boundary()
    with pytest.raises(OSError):
        mm.restore(scope, bundle, boundary=boundary, learning_allowed=lambda: True)
    monkeypatch.setattr(mm, '_read', real)
    assert [path for path in ROWS if (scope.home / path).exists()] == []
    assert not (scope.home / 'distill' / 'authority_intent.json').exists()
    assert mm.snapshot(scope).status == 'empty'
    assert [(kind, data['moment']) for kind, data in boundary.events] == [('memory_manifest', 'before')]


# --------------------------------------------------------------------------------------------------------------
# Sound: the learning hold is asked before every write, and anything but True stops

@pytest.mark.parametrize('answer', [False, 1, 'yes', None, [True]])
def test_sound_only_the_literal_true_allows(tmp_path, monkeypatch, answer):
    scope = scope_at(tmp_path, monkeypatch)
    path = put(scope.home, 'evidence/checks/a.py')
    entry = mm.RetainedEntry(D, ('evidence/checks/a.py',), OLD)
    anchor, boundary = mm.snapshot(scope), Boundary()
    with pytest.raises(ValueError, match='held'):
        mm.remove(scope, [entry], [D], boundary=boundary, learning_allowed=lambda: answer, previous_after=anchor)
    with pytest.raises(ValueError, match='held'):
        mm.remove(scope, [entry], [D], boundary=boundary, learning_allowed=answer, previous_after=anchor)
    other = scope_at(tmp_path, monkeypatch, 'other')
    with pytest.raises(ValueError, match='held'):
        mm.restore(other, bundle_of(ROWS), boundary=boundary, learning_allowed=lambda: answer)
    with pytest.raises(TypeError):
        mm.restore(other, bundle_of(ROWS), boundary=boundary)             # the callable cannot be left out
    with pytest.raises(TypeError):
        mm.remove(scope, [entry], [D], boundary=boundary, previous_after=anchor)
    assert path.exists() and not other.home.exists() and boundary.events == []


@pytest.mark.parametrize('stop_at', [2, 3, 4])
def test_sound_the_hold_is_asked_afresh_before_each_file_and_a_no_undoes_everything(tmp_path, monkeypatch, stop_at):
    asked = []

    def allowed():
        asked.append(1)
        if len(asked) == stop_at:
            return False
        return True
    scope = scope_at(tmp_path, monkeypatch)
    for path, raw in ROWS.items():
        put(scope.home, path, raw)
    entries = [mm.RetainedEntry(digest(path), (path,), OLD) for path in sorted(ROWS)]
    boundary = Boundary()
    with pytest.raises(ValueError, match='held'):
        mm.remove(scope, entries, [e.entry_id for e in entries], boundary=boundary, learning_allowed=allowed,
                  previous_after=mm.snapshot(scope))
    assert len(asked) == stop_at                                   # once before the transaction, once per file
    assert all((scope.home / path).read_bytes() == raw for path, raw in ROWS.items())
    assert 'memory_removed' not in [kind for kind, _ in boundary.events]
    asked.clear()
    other = scope_at(tmp_path, monkeypatch, 'other')
    with pytest.raises(ValueError, match='held'):
        mm.restore(other, bundle_of(ROWS), boundary=Boundary(), learning_allowed=allowed)
    assert len(asked) == stop_at
    assert [path for path in ROWS if (other.home / path).exists()] == []


def test_sound_a_raising_hold_stops_and_undoes(tmp_path, monkeypatch):
    asked = []

    def allowed():
        asked.append(1)
        if len(asked) == 3:
            raise RuntimeError('protected check failed')
        return True
    scope = scope_at(tmp_path, monkeypatch)
    for path, raw in ROWS.items():
        put(scope.home, path, raw)
    entries = [mm.RetainedEntry(digest(path), (path,), OLD) for path in sorted(ROWS)]
    with pytest.raises(RuntimeError):
        mm.remove(scope, entries, [e.entry_id for e in entries], boundary=Boundary(), learning_allowed=allowed,
                  previous_after=mm.snapshot(scope))
    assert all((scope.home / path).read_bytes() == raw for path, raw in ROWS.items())


# --------------------------------------------------------------------------------------------------------------
# Sound: removal needs a true anchor; expiry

def test_sound_removal_refuses_a_missing_gapped_or_foreign_anchor_and_a_changed_file(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    path = put(scope.home, 'evidence/checks/a.py')
    entry = mm.RetainedEntry(D, ('evidence/checks/a.py',), OLD)
    anchor, boundary = mm.snapshot(scope), Boundary()
    stale = mm.Manifest(D, (mm.File('evidence/checks/a.py', 0o100666, 1, digest('older bytes')),), 'valid')
    for previous in (None, stale, replace(anchor, scope_id=digest('foreign')), replace(anchor, status='gap'),
                     mm.Manifest(D, (), 'empty')):
        with pytest.raises(ValueError, match='not writable'):
            mm.remove(scope, [entry], [D], boundary=boundary, learning_allowed=lambda: True,
                      previous_after=previous)
    with pytest.raises(ValueError):
        mm.remove(scope, [entry], [D], boundary=boundary, learning_allowed=lambda: True, previous_after=anchor,
                  reason='because')
    with pytest.raises(ValueError):
        mm.remove(scope, [entry, entry], [D], boundary=boundary, learning_allowed=lambda: True,
                  previous_after=anchor)
    assert path.exists() and boundary.events == []
    for bad in ('../outside.py', 'reviews/a.json', 'C:/x', 'evidence\\checks\\a.py', 'distill/held_out/x',
                '/evidence/checks/a.py', 'evidence/checks/../../x', 'evidence/checks/keys/a.py'):
        with pytest.raises(ValueError):
            mm.RetainedEntry(D, (bad,), OLD)


def test_sound_expiry_times():
    utc = timezone.utc
    now = datetime(2026, 11, 30, 12, 0, tzinfo=utc)

    def row(name, when, **more):
        return mm.RetainedEntry(digest(name), (), when, **more)
    india = timezone(timedelta(hours=5, minutes=30))
    same_instant = (now - timedelta(days=180)).astimezone(india).isoformat()
    assert '+05:30' in same_instant
    assert mm.expired([row('i', same_instant)], now=now) == (digest('i'),)
    assert mm.expired([row('i', same_instant)], now=now.astimezone(timezone(timedelta(hours=-8)))) == (digest('i'),)
    assert mm.expired([row('z', '2025-01-01T00:00:00Z')], now=now) == (digest('z'),)
    assert mm.expired([row('a', OLD, active=True), row('l', OLD, library=True)], now=now) == (digest('l'),)
    assert mm.expired([row('l', '2026-01-01T00:00:00+00:00', library=True)], now=now) == ()
    with pytest.raises(ValueError):
        mm.expired([row('n', '2025-01-01T00:00:00')], now=now)             # no zone on the record
    with pytest.raises(ValueError):
        mm.expired([row('o', OLD)], now=datetime(2026, 11, 30))            # no zone on the clock
    with pytest.raises(ValueError):                                        # the clock went backwards, or a future stamp
        mm.expired([row('o', OLD), row('f', (now + timedelta(seconds=1)).isoformat())], now=now)
    with pytest.raises(ValueError):                                        # a record with no time stops every expiry
        mm.expired([row('o', OLD), row('e', '')], now=now)
    assert mm.expired([], now=now) == ()
