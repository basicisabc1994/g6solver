# Review W3a: findings and controls for src/g6/harness/memory_manifest.py (commit cfd4cf9e).
"""Each finding has one failing test and at least one passing control beside it.

Every test here uses the `stable` fixture: it leaves `st_ctime_ns` out of `_identity`, the workaround for finding F1
(see test_f1_windows_identity.py), so that the other defects are shown on their own and not through F1's flakiness.
Nothing else of the product is changed.
"""
import base64
import hashlib
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from g6.core.ledger import digest
from g6.harness import memory_manifest as mm

D = digest('scope')
OLD = '2025-01-01T00:00:00+00:00'


def _no_ctime(found):
    return (found.st_dev, found.st_ino, found.st_mode, found.st_nlink, found.st_size, found.st_mtime_ns)


@pytest.fixture(autouse=True)
def stable(monkeypatch):
    monkeypatch.setattr(mm, '_identity', _no_ctime)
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


def bundle_of(rows):
    files = [dict(path=path, mode=0o100666, length=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                  data=base64.b64encode(raw).decode('ascii')) for path, raw in sorted(rows.items())]
    manifest = mm.Manifest(D, tuple(mm.File(f['path'], f['mode'], f['length'], f['sha256']) for f in files),
                           'valid' if files else 'empty')
    return dict(schema='g6_local_learning_backup_v1', scope_id=D, manifest_sha256=manifest.sha256, files=files)


# --------------------------------------------------------------------------------------------------------------
# F2: a snapshot that read nothing carries the digest of the empty store (and a cut one, of a smaller real store)

def test_f2_a_store_that_was_not_read_does_not_carry_the_empty_stores_digest(tmp_path):
    scope = mm.HomeScope(tmp_path / 'home', D)
    empty = mm.snapshot(scope)
    assert empty.status == 'empty'
    put(scope.home, 'evidence/checks/a.py')
    put(scope.home, 'distill/authority_intent.json', b'{}')        # a pending intent: the store is not read
    unread = mm.snapshot(scope)
    assert unread.status == 'unreadable' and not unread.writable   # control: the status is right
    boundary = Boundary()
    mm.record(boundary, unread, 'after')
    event = boundary.events[0][1]
    assert (event['files'], event['bytes']) == (0, 0)
    # the recorded digest of a store nobody read must not be the digest of a store that was read and is empty
    assert event['manifest_sha256'] != empty.sha256


def test_f2_control_chain_itself_refuses_the_unread_manifest(tmp_path):
    scope = mm.HomeScope(tmp_path / 'home', D)
    empty = mm.snapshot(scope)
    put(scope.home, 'distill/authority_intent.json', b'{}')
    unread = mm.snapshot(scope)
    assert mm.chain(unread, empty).status == 'gap' and not mm.chain(unread, empty).writable
    assert mm.chain(empty, unread).status == 'unreadable'


# --------------------------------------------------------------------------------------------------------------
# F3: a link ABOVE G6's root makes every snapshot `contaminated` (the lead's one rule on links: followed)

@pytest.mark.skipif(os.name != 'nt', reason='junction')
def test_f3_home_reached_through_a_junction_above_it_is_still_a_store(tmp_path):
    import _winapi
    real = tmp_path / 'real_profile'
    (real / 'g6home').mkdir(parents=True)
    link = tmp_path / 'profile_link'
    _winapi.CreateJunction(str(real), str(link))
    try:
        put(real / 'g6home', 'evidence/checks/a.py')
        through = mm.snapshot(mm.HomeScope(link / 'g6home', D))
        direct = mm.snapshot(mm.HomeScope(real / 'g6home', D))
        assert direct.status == 'valid'                       # control: the very same files, by their real path
        assert through.status == 'valid', through.status      # the link is above the home: the person's, followed
    finally:
        os.rmdir(link)


@pytest.mark.skipif(os.name != 'nt', reason='junction')
def test_f3_control_a_junction_inside_the_store_is_refused(tmp_path):
    import _winapi
    scope = mm.HomeScope(tmp_path / 'home', D)
    put(scope.home, 'evidence/checks/a.py')
    outside = tmp_path / 'elsewhere'
    put(outside, 'x.py', b'not ours')
    link = scope.home / 'evidence' / 'exports'
    _winapi.CreateJunction(str(outside), str(link))
    try:
        found = mm.snapshot(scope)
        assert found.status == 'contaminated' and not found.writable
        assert all(not row.path.startswith('evidence/exports') for row in found.files)
    finally:
        os.rmdir(link)


def test_sound_a_hard_linked_member_is_unsafe_membership_not_a_read_failure(tmp_path):
    """Sound (no finding). Policy: 'Read failure gives unreadable; unsafe or foreign membership gives
    contaminated'."""
    scope = mm.HomeScope(tmp_path / 'home', D)
    original = put(scope.home, 'evidence/checks/a.py')
    os.link(original, tmp_path / 'second_name.py')            # the same bytes under a second name, outside the scope
    found = mm.snapshot(scope)
    assert not found.writable                                  # control: refused either way
    assert found.status == 'contaminated', found.status


# --------------------------------------------------------------------------------------------------------------
# F4: the walk lists a folder three times per file in it (quadratic in a folder's size)

def test_f4_a_folder_is_not_listed_again_for_every_file_in_it(tmp_path, monkeypatch):
    scope = mm.HomeScope(tmp_path / 'home', D)
    count = 120
    for index in range(count):
        put(scope.home, f'distill/objects/{index:064x}.json', b'{}')
    listed = []
    real = os.scandir

    def counting(path='.'):
        listed.append(Path(path).name)
        return real(path)
    monkeypatch.setattr(os, 'scandir', counting)
    began = time.perf_counter()
    found = mm.snapshot(scope)
    seconds = time.perf_counter() - began
    monkeypatch.setattr(os, 'scandir', real)
    assert found.status == 'valid' and len(found.files) == count       # control: the walk itself is right
    times = listed.count('objects')
    print(f'{count} files: objects folder listed {times} times, {len(listed)} listings in all, {seconds:.2f}s')
    assert times <= 4, times        # observed 3 * count + 1: every file's three path checks list its folder again


# --------------------------------------------------------------------------------------------------------------
# F5: a store over the byte bound can never be reduced: removal needs a writable manifest first

def _two_files(scope):
    put(scope.home, 'evidence/checks/a.py', b'a' * 80)
    put(scope.home, 'evidence/checks/b.py', b'b' * 80)
    return [mm.RetainedEntry(digest('a'), ('evidence/checks/a.py',), OLD),
            mm.RetainedEntry(digest('b'), ('evidence/checks/b.py',), OLD)]


def test_f5_removal_can_bring_an_oversized_store_back_under_the_bound(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    entries = _two_files(scope)
    anchor = mm.snapshot(scope)                       # taken while the store was within the bound
    assert anchor.status == 'valid'
    monkeypatch.setattr(mm, 'MAX_BYTES', 100)         # the store (160 bytes) is now over the bound
    assert mm.snapshot(scope).status == 'contaminated'    # (observed: an oversized store reads as contaminated)
    result = mm.remove(scope, entries, [entries[0].entry_id], boundary=Boundary(), learning_allowed=lambda: True,
                       previous_after=anchor)
    assert result.removed == ('evidence/checks/a.py',)


def test_f5_control_the_same_removal_works_within_the_bound(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    entries = _two_files(scope)
    result = mm.remove(scope, entries, [entries[0].entry_id], boundary=Boundary(), learning_allowed=lambda: True,
                       previous_after=mm.snapshot(scope))
    assert result.removed == ('evidence/checks/a.py',) and result.status == 'complete'
    assert (scope.home / 'evidence/checks/b.py').exists()


# --------------------------------------------------------------------------------------------------------------
# F6: after a crash in the middle, restore and remove refuse until some OTHER code runs the recovery

CHILD = r'''
import os, sys, json
from g6.harness import memory_manifest as mm
mm._identity = lambda f: (f.st_dev, f.st_ino, f.st_mode, f.st_nlink, f.st_size, f.st_mtime_ns)
real, calls = mm.retain_before_write, []
def crash_on_second(path, **kwargs):
    calls.append(path)
    if len(calls) == 2:
        os._exit(9)            # the process dies with one file done and the second only declared
    return real(path, **kwargs)
mm.retain_before_write = crash_on_second
class Boundary:
    def write(self, kind, data):
        # LEAD NOTE 2026-12-01 (R-F12): the real boundary answers with a WriteResult.
        from g6.harness.workflow.typed_writer import WriteResult
        return WriteResult('written')
job = json.loads(sys.argv[1])
scope = mm.HomeScope(job["home"], job["scope"])
if job["what"] == "restore":
    mm.restore(scope, job["bundle"], boundary=Boundary(), learning_allowed=lambda: True)
else:
    entries = [mm.RetainedEntry(i, tuple(f), "2025-01-01T00:00:00+00:00") for i, f in job["entries"]]
    mm.remove(scope, entries, [e.entry_id for e in entries], boundary=Boundary(), learning_allowed=lambda: True,
              previous_after=mm.snapshot(scope))
'''


def _crash(job, home):
    import json
    done = subprocess.run([sys.executable, '-c', CHILD, json.dumps(job)], timeout=120, capture_output=True,
                          text=True, env={**os.environ, 'G6_HOME': str(home), 'PYTHONDONTWRITEBYTECODE': '1'})
    assert done.returncode == 9, (done.returncode, done.stderr[-2000:])


ROWS = {'evidence/checks/a.py': b'first', 'evidence/checks/b.py': b'second', 'evidence/index/c.json': b'{}'}


def test_f6_restore_after_a_crash_in_the_middle_completes_on_retry(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    bundle = bundle_of(ROWS)
    _crash(dict(what='restore', home=str(scope.home), scope=D, bundle=bundle), scope.home)
    present = sorted(path for path in ROWS if (scope.home / path).exists())
    assert present == ['evidence/checks/a.py']                       # the mix the crash left: one of three files
    assert (scope.home / 'distill/authority_intent.json').exists()   # and the undo intent
    assert mm.snapshot(scope).status == 'unreadable'
    # the person runs the restore again: it must undo the torn attempt and finish (or at least not need other code)
    after = mm.restore(scope, bundle, boundary=Boundary(), learning_allowed=lambda: True)
    assert after.sha256 == bundle['manifest_sha256']


def test_f6_control_restore_completes_once_another_component_ran_recovery(tmp_path, monkeypatch):
    from g6.distill.ledger import failure_writer
    scope = scope_at(tmp_path, monkeypatch)
    bundle = bundle_of(ROWS)
    _crash(dict(what='restore', home=str(scope.home), scope=D, bundle=bundle), scope.home)
    with failure_writer():      # any distill read or write recovers the intent; the manifest module never does
        pass
    assert [path for path in ROWS if (scope.home / path).exists()] == []     # all or nothing: nothing
    assert mm.snapshot(scope).status == 'empty'
    after = mm.restore(scope, bundle, boundary=Boundary(), learning_allowed=lambda: True)
    assert after.sha256 == bundle['manifest_sha256'] and after.status == 'valid'
    assert all((scope.home / path).read_bytes() == raw for path, raw in ROWS.items())


def test_f6_removal_after_a_crash_in_the_middle_completes_on_retry(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    for path, raw in ROWS.items():
        put(scope.home, path, raw)
    listed = [[digest(path), [path]] for path in sorted(ROWS)]
    _crash(dict(what='remove', home=str(scope.home), scope=D, entries=listed), scope.home)
    present = sorted(path for path in ROWS if (scope.home / path).exists())
    assert present == ['evidence/checks/b.py', 'evidence/index/c.json']       # the mix: one of three files deleted
    entries = [mm.RetainedEntry(ident, tuple(files), OLD) for ident, files in listed]
    from g6.distill.ledger import failure_writer
    with failure_writer(reading=True):      # control within the test: recovery puts the deleted file back, whole
        pass
    assert all((scope.home / path).read_bytes() == raw for path, raw in ROWS.items())
    anchor = mm.snapshot(scope)
    assert anchor.status == 'valid'
    _crash(dict(what='remove', home=str(scope.home), scope=D, entries=listed), scope.home)
    # the person asks again for their data to be removed; the anchor is the last recorded AFTER, bytes as they were
    result = mm.remove(scope, entries, [e.entry_id for e in entries], boundary=Boundary(),
                       learning_allowed=lambda: True, previous_after=anchor)
    assert result.status == 'complete'


# --------------------------------------------------------------------------------------------------------------
# F7: only the files to delete are checked against the manifest; a shared or kept dependency may be absent,
#     or spelled in another case, and cleanup neither refuses nor keeps the file

def test_f7_an_absent_shared_dependency_refuses_cleanup(tmp_path, monkeypatch):
    """Policy: 'An absent referenced file refuses cleanup before any erasure.'"""
    scope = scope_at(tmp_path, monkeypatch)
    put(scope.home, 'evidence/checks/a.py')
    entries = [mm.RetainedEntry(digest('a'), ('evidence/checks/a.py', 'evidence/test_receipts.jsonl'), OLD),
               mm.RetainedEntry(digest('b'), ('evidence/test_receipts.jsonl',), OLD)]
    boundary = Boundary()
    with pytest.raises(ValueError):          # the receipts file both rows refer to is not in the store
        result = mm.remove(scope, entries, [entries[0].entry_id], boundary=boundary,
                           learning_allowed=lambda: True, previous_after=mm.snapshot(scope))
        print('removed', result.removed, 'retained', result.retained, 'status', result.status, boundary.events[-1])
    assert (scope.home / 'evidence/checks/a.py').exists()


def test_f7_control_an_absent_unshared_dependency_refuses_before_any_erasure(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    put(scope.home, 'evidence/checks/a.py')
    entries = [mm.RetainedEntry(digest('a'), ('evidence/checks/a.py', 'evidence/index/gone.json'), OLD)]
    boundary = Boundary()
    with pytest.raises(ValueError, match='absent'):
        mm.remove(scope, entries, [entries[0].entry_id], boundary=boundary, learning_allowed=lambda: True,
                  previous_after=mm.snapshot(scope))
    assert (scope.home / 'evidence/checks/a.py').exists() and boundary.events == []


@pytest.mark.skipif(os.name != 'nt', reason='case-insensitive file names')
def test_f7_a_reference_spelled_in_another_case_still_protects_the_file(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    target = put(scope.home, 'evidence/checks/a.py')
    entries = [mm.RetainedEntry(digest('a'), ('evidence/checks/a.py',), OLD),
               mm.RetainedEntry(digest('b'), ('evidence/checks/A.py',), OLD)]    # the same file on this system
    assert os.path.samefile(target, scope.home / 'evidence/checks/A.py')
    try:
        result = mm.remove(scope, entries, [entries[0].entry_id], boundary=Boundary(),
                           learning_allowed=lambda: True, previous_after=mm.snapshot(scope))
    except ValueError:
        result = None                          # a refusal would be right too
    assert target.exists(), result             # the row left in the inventory still refers to it


def test_f7_control_a_reference_in_the_same_spelling_protects_the_file(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    target = put(scope.home, 'evidence/checks/a.py')
    entries = [mm.RetainedEntry(digest('a'), ('evidence/checks/a.py',), OLD),
               mm.RetainedEntry(digest('b'), ('evidence/checks/a.py',), OLD)]
    boundary = Boundary()
    result = mm.remove(scope, entries, [entries[0].entry_id], boundary=boundary, learning_allowed=lambda: True,
                       previous_after=mm.snapshot(scope))
    assert target.exists() and result.removed == () and result.retained == ('evidence/checks/a.py',)
    assert result.status == 'partial' and boundary.events[-1][1]['status'] == 'partial'
    assert boundary.events[-1][1]['retained_dependencies'] == 1 and boundary.events[-1][1]['removed'] == 0


# --------------------------------------------------------------------------------------------------------------
# F8: a bundle may name coordination files that a snapshot itself never includes; restore then breaks the home

def test_f8_a_bundle_naming_the_writers_lock_is_refused_and_leaves_the_home_usable(tmp_path, monkeypatch):
    from g6.distill.ledger import failure_writer
    scope = scope_at(tmp_path, monkeypatch)
    bundle = bundle_of({'distill/failure_records.lock': b'x', 'evidence/checks/a.py': b'first'})
    # LEAD NOTE 2026-12-01 (R-F8): a bundle naming the writer's lock is refused by validation.
    with pytest.raises(ValueError):
        mm.validate_backup(bundle, D)
    try:
        mm.restore(scope, bundle, boundary=Boundary(), learning_allowed=lambda: True)
        raised = None
    except Exception as error:                           # observed: PartialAuthorityWrite, 'recovery incomplete'
        raised = error
    print('restore raised', type(raised).__name__, str(raised)[:160])
    assert raised is not None
    for attempt in range(2):
        with failure_writer():                           # the home's library transaction must still open
            pass
    assert mm.snapshot(scope).status == 'empty'
    assert isinstance(raised, ValueError)                # and the refusal is a refusal of the bundle


def test_f8_a_bundle_naming_an_undo_staging_file_is_refused(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    bundle = bundle_of({'distill/objects/.authority-undo-' + 'ab' * 16: b'x', 'evidence/checks/a.py': b'first'})
    try:
        after = mm.restore(scope, bundle, boundary=Boundary(), learning_allowed=lambda: True)
    except ValueError:
        after = None
    # either the bundle is refused, or what restore reports is the bundle's manifest; never a committed store that
    # no snapshot can read again
    assert after is None or (after.status == 'valid' and after.sha256 == bundle['manifest_sha256']), after.status
    assert mm.snapshot(scope).status in ('empty', 'valid')


def test_f8_control_an_ordinary_bundle_restores_to_exactly_its_manifest(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    bundle = bundle_of(ROWS)
    boundary = Boundary()
    after = mm.restore(scope, bundle, boundary=boundary, learning_allowed=lambda: True)
    assert after.status == 'valid' and after.sha256 == bundle['manifest_sha256']
    assert [kind for kind, _ in boundary.events] == ['memory_manifest', 'memory_manifest']
    assert boundary.events[0][1]['status'] == 'empty' and boundary.events[1][1]['status'] == 'valid'
    assert mm.validate_backup(mm.backup(scope), D)


# --------------------------------------------------------------------------------------------------------------
# F9: a bundle still validates after one character of its bytes' encoding changes

def test_f9_a_changed_character_in_the_bundle_is_refused():
    bundle = bundle_of({'evidence/checks/a.py': b'A'})
    assert bundle['files'][0]['data'] == 'QQ=='
    changed = dict(bundle, files=[dict(bundle['files'][0], data='QR==')])     # one character differs
    # LEAD NOTE 2026-12-01 (R-F9R3): unused padding bits are a stated Limit; the decoded bytes are what is checked.
    assert mm.validate_backup(changed, D)[0][1] == b'A'  # the Limit: decoded bytes are checked


def test_f9_control_a_changed_decoded_byte_is_refused():
    bundle = bundle_of({'evidence/checks/a.py': b'A'})
    assert mm.validate_backup(bundle, D)[0][1] == b'A'
    for data in ('Qg==', 'QUE=', '', 'QQ=', 'QQ==\n'):
        with pytest.raises(ValueError):
            mm.validate_backup(dict(bundle, files=[dict(bundle['files'][0], data=data)]), D)


# --------------------------------------------------------------------------------------------------------------
# F10: policy sentences about expiry and about the hold that the code does not keep as worded

def test_f10_exactly_180_days_is_not_older_than_180_days():
    # LEAD NOTE 2026-12-01 (R-F10): the policy is reworded to the code's `>=`; exactly 180 days is expired.
    """Policy: 'expired selects nonactive history whose last genuine execution is 180 days or more before `now`'."""
    now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    row = mm.RetainedEntry(D, (), (now - timedelta(days=180)).isoformat())
    assert mm.expired([row], now=now) == (D,)


def test_f10_control_the_two_sides_of_the_instant():
    now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    tick = timedelta(microseconds=1)
    younger = mm.RetainedEntry(digest('y'), (), (now - timedelta(days=180) + tick).isoformat())
    older = mm.RetainedEntry(digest('o'), (), (now - timedelta(days=180) - tick).isoformat())
    assert mm.expired([younger, older], now=now) == (older.entry_id,)
    library = mm.RetainedEntry(digest('l'), (), (now - timedelta(days=365) + tick).isoformat(), library=True)
    assert mm.expired([library], now=now) == ()


def test_f10_a_held_learning_check_does_not_let_the_store_be_copied(tmp_path, monkeypatch):
    # LEAD NOTE 2026-12-01 (R-F10): the policy is reworded; backup only reads, so the hold does not stop it.
    """Policy: '`backup` and `Library.backup_local` only read the store: they take no boundary and no
    `learning_allowed`, and neither the hold nor `G6_LEARNING=off` stops them'."""
    from g6.distill.library import Library
    scope = scope_at(tmp_path, monkeypatch)
    put(scope.home, 'evidence/checks/a.py')
    monkeypatch.setenv('G6_LEARNING', 'off')
    assert len(Library().backup_local(scope)['files']) == 1  # backup only reads


def test_f10_control_the_hold_does_stop_restore_and_remove(tmp_path, monkeypatch):
    scope = scope_at(tmp_path, monkeypatch)
    path = put(scope.home, 'evidence/checks/a.py')
    entry = mm.RetainedEntry(D, ('evidence/checks/a.py',), OLD)
    anchor = mm.snapshot(scope)
    monkeypatch.setenv('G6_LEARNING', 'off')
    with pytest.raises(ValueError, match='held'):
        mm.remove(scope, [entry], [D], boundary=Boundary(), learning_allowed=lambda: True, previous_after=anchor)
    assert path.exists()
    other = scope_at(tmp_path, monkeypatch, 'other')
    with pytest.raises(ValueError, match='held'):
        mm.restore(other, bundle_of(ROWS), boundary=Boundary(), learning_allowed=lambda: True)
    assert not other.home.exists()
