# SPDX-License-Identifier: Apache-2.0
"""Home-local byte custody and conservative deletion closure."""
import os
from dataclasses import replace

import pytest

from g6.core.ledger import digest
from g6.distill.library import Library

D = digest('scope')


class Boundary:
    def __init__(self):
        self.events = []

    def write(self, kind, data):
        from g6.harness.workflow.typed_schema import validate
        assert validate(kind, {**data, 'w_version': 1, 'session_id': D, 'seq': 0, 'phase': 'repair'}) == ()
        self.events.append((kind, data))
        # R-F12: the real boundary answers with a WriteResult
        from g6.harness.workflow.typed_writer import WriteResult
        return WriteResult('written')


def memory():
    from g6.harness import memory_manifest
    return memory_manifest


def put(home, path, content=b'check bytes'):
    target = home / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def test_empty_manifest_is_real_and_chain_refuses_gaps(tmp_path):
    mm = memory()
    scope = mm.HomeScope(tmp_path / 'home', D)
    empty = mm.snapshot(scope)
    assert empty.status == 'empty' and empty.writable and len(empty.sha256) == 64
    assert mm.chain(None, empty).status == 'empty'
    put(scope.home, 'evidence/checks/check.py')
    after = mm.snapshot(scope)
    assert mm.chain(empty, after).status == 'gap'
    assert not mm.chain(empty, after).writable
    assert mm.chain(after, mm.snapshot(scope)).status == 'valid'
    assert mm.chain(after, replace(empty, scope_id=digest('foreign'))).status == 'contaminated'
    assert not mm.chain(replace(after, status='gap'), after).writable


def test_manifest_sorts_and_records_closed_fields(tmp_path):
    mm = memory()
    scope = mm.HomeScope(tmp_path / 'home', D)
    put(scope.home, 'evidence/checks/z.py', b'z')
    put(scope.home, 'evidence/checks/a.py', b'a')
    value = mm.snapshot(scope)
    assert [row.path for row in value.files] == ['evidence/checks/a.py', 'evidence/checks/z.py']
    boundary = Boundary()
    mm.record(boundary, mm.chain(value, value), 'before')
    assert boundary.events[0][1]['previous_after_sha256'] == value.sha256
    assert boundary.events[0][1]['bytes'] == 2
    assert 'path' not in str(boundary.events)


def test_local_backup_restores_versions_and_check_bytes_to_isolated_home(tmp_path, monkeypatch):
    mm = memory()
    source = mm.HomeScope(tmp_path / 'source', D)
    original = put(source.home, 'evidence/checks/a.py')
    put(source.home, 'distill/objects/version.json', b'{"version":2}')
    bundle = Library().backup_local(source)
    target = mm.HomeScope(tmp_path / 'target', D)
    monkeypatch.setenv('G6_HOME', str(target.home))
    Library().restore_local(target, bundle, boundary=Boundary(), learning_allowed=lambda: True)
    copied = target.home / 'evidence/checks/a.py'
    assert copied.read_bytes() == original.read_bytes()
    assert (target.home / 'distill/objects/version.json').read_bytes() == b'{"version":2}'
    assert not os.path.samefile(original, copied)
    copied.write_bytes(b'sentinel change')
    assert original.read_bytes() == b'check bytes'


def test_delete_removes_index_sources_exports_and_reports_shared_receipts(tmp_path, monkeypatch):
    mm = memory()
    scope = mm.HomeScope(tmp_path / 'home', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    paths = ['evidence/index/a.json', 'evidence/checks/a.py', 'evidence/exports/a.json', 'evidence/test_receipts.jsonl']
    for path in paths:
        put(scope.home, path)
    entries = [mm.RetainedEntry(digest('a'), tuple(paths), '2025-01-01T00:00:00+00:00'),
               mm.RetainedEntry(digest('b'), ('evidence/test_receipts.jsonl',), '2026-11-30T00:00:00+00:00')]
    boundary = Boundary()
    result = mm.remove(scope, entries, [entries[0].entry_id], boundary=boundary, learning_allowed=lambda: True,
                       previous_after=mm.snapshot(scope))
    assert result.status == 'partial' and result.retained == ('evidence/test_receipts.jsonl',)
    assert len(result.removed) == 3 and (scope.home / 'evidence/test_receipts.jsonl').exists()
    assert all(not (scope.home / path).exists() for path in paths[:3])
    assert boundary.events[-1][0] == 'memory_removed'
    assert boundary.events[-1][1]['retained_dependencies'] == 1


def test_learning_hold_checked_before_each_file_write(tmp_path, monkeypatch):
    mm = memory()
    scope = mm.HomeScope(tmp_path / 'home', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    path = put(scope.home, 'evidence/checks/a.py')
    entry = mm.RetainedEntry(D, ('evidence/checks/a.py',), '2025-01-01T00:00:00+00:00')
    with pytest.raises(ValueError, match='held'):
        mm.remove(scope, [entry], [D], boundary=Boundary(), learning_allowed=lambda: False)
    assert path.read_bytes() == b'check bytes'


def test_expiry_keeps_active_dependencies_and_uses_genuine_execution_age():
    mm = memory()
    from datetime import datetime, timezone
    now = datetime(2026, 11, 30, tzinfo=timezone.utc)
    rows = [mm.RetainedEntry(digest('old'), ('evidence/checks/a.py',), '2025-01-01T00:00:00+00:00'),
            mm.RetainedEntry(digest('active'), ('evidence/checks/a.py',), '2025-01-01T00:00:00+00:00', active=True),
            mm.RetainedEntry(digest('library'), (), '2026-01-01T00:00:00+00:00', library=True)]
    assert mm.expired(rows, now=now) == (rows[0].entry_id,)


def test_pure_manifest_chain_and_event_schema():
    mm = memory()
    empty = mm.Manifest(D, (), 'empty')
    changed = mm.Manifest(D, (mm.File('evidence/checks/a.py', 0o100644, 1, digest('bytes')),), 'valid')
    assert mm.chain(None, empty).status == 'empty'
    assert mm.chain(None, changed).status == 'gap'
    assert mm.chain(empty, changed).status == 'gap'
    assert not mm.chain(empty, changed).writable
    assert mm.chain(changed, empty).status == 'gap'
    assert mm.chain(changed, replace(changed, scope_id=digest('foreign'))).status == 'contaminated'
    boundary = Boundary()
    mm.record(boundary, mm.chain(changed, changed), 'before')
    assert boundary.events[0][1]['previous_after_sha256'] == changed.sha256


def test_pure_removal_plan_counts_shared_files_and_keeps_append_only_history():
    mm = memory()
    rows = [mm.RetainedEntry(digest('a'), ('evidence/index/a.json', 'evidence/checks/a.py',
        'evidence/exports/a.json', 'evidence/test_receipts.jsonl'), '2025-01-01T00:00:00+00:00'),
        mm.RetainedEntry(digest('b'), ('evidence/test_receipts.jsonl',), '2026-11-30T00:00:00+00:00'),
        mm.RetainedEntry(digest('c'), ('distill/library.jsonl',), '2025-01-01T00:00:00+00:00')]
    remove, retained = mm.plan_removal(rows, [rows[0].entry_id, rows[2].entry_id])
    assert remove == ('evidence/checks/a.py', 'evidence/exports/a.json', 'evidence/index/a.json')
    assert retained == ('distill/library.jsonl', 'evidence/test_receipts.jsonl')
    with pytest.raises(ValueError):
        mm.plan_removal(rows, [digest('unknown')])


def test_immutable_history_retains_its_entire_dependency_closure():
    mm = memory()
    row = mm.RetainedEntry(D, ('distill/library.jsonl', 'evidence/checks/a.py'), '2025-01-01T00:00:00+00:00')
    removed, retained = mm.plan_removal([row], [D])
    assert removed == ()
    assert retained == ('distill/library.jsonl', 'evidence/checks/a.py')


def test_pure_backup_validation_checks_raw_bytes_and_manifest():
    mm = memory()
    import base64
    import hashlib
    row = dict(path='evidence/checks/a.py', mode=0o100644, length=1,
               sha256=hashlib.sha256(b'a').hexdigest(), data=base64.b64encode(b'a').decode('ascii'))
    manifest = mm.Manifest(D, (mm.File(row['path'], row['mode'], row['length'], row['sha256']),), 'valid')
    bundle = dict(schema='g6_local_learning_backup_v1', scope_id=D, manifest_sha256=manifest.sha256, files=[row])
    assert mm.validate_backup(bundle, D) == ((manifest.files[0], b'a'),)
    for bad in [bundle | {'scope_id': digest('foreign')}, bundle | {'manifest_sha256': digest('wrong')},
                bundle | {'files': [row | {'data': 'YmFk'}]}, bundle | {'files': [row | {'path': '../outside'}]},
                bundle | {'files': [row, row]}]:
        with pytest.raises(ValueError):
            mm.validate_backup(bad, D)


def test_foreign_or_corrupt_backup_refused_before_writes(tmp_path, monkeypatch):
    mm = memory()
    source = mm.HomeScope(tmp_path / 'source', D)
    put(source.home, 'evidence/checks/a.py')
    bundle = mm.backup(source)
    target = mm.HomeScope(tmp_path / 'target', digest('foreign'))
    monkeypatch.setenv('G6_HOME', str(target.home))
    with pytest.raises(ValueError):
        mm.restore(target, bundle, boundary=Boundary(), learning_allowed=lambda: True)
    assert not target.home.exists()
    target = mm.HomeScope(target.home, D)
    bundle['files'][0]['data'] = 'YmFk'
    with pytest.raises(ValueError):
        mm.restore(target, bundle, boundary=Boundary(), learning_allowed=lambda: True)
    assert not target.home.exists()


def test_pure_unreadable_snapshot_and_held_writes_are_fail_closed(monkeypatch):
    mm = memory()
    from pathlib import Path
    scope = mm.HomeScope(Path.cwd() / '.build' / 'unused', D)
    def unavailable(*args):
        raise PermissionError('synthetic unreadable store')
    monkeypatch.setattr(mm, '_path', unavailable)
    manifest = mm.snapshot(scope)
    assert manifest.status == 'unreadable' and not manifest.writable
    boundary = Boundary()
    mm.record(boundary, manifest, 'before')
    with pytest.raises(ValueError, match='held'):
        mm.remove(scope, [], [], boundary=boundary, learning_allowed=lambda: False)


def test_receipt_store_actual_location_is_in_the_portable_allowlist():
    mm = memory()
    assert 'evidence/test_receipts.jsonl' in mm.ROOTS
    assert 'evidence/test_learning_bindings.jsonl' in mm.ROOTS


# Review 4 of W3a, ruling R4-1: frozen evaluator data stays out of byte custody under every spelling Windows reads as
# `distill/held_out` (any case, trailing dots or spaces), and the rule is the same on every platform.
FROZEN_ALIASES = ['distill/HELD_OUT/cases.json', 'distill/Held_Out/cases.json', 'Distill/held_out/cases.json',
                  'distill/held_out./cases.json', 'distill/held_out /cases.json', 'distill/HELD_OUT. ']


def single_file_bundle(path, raw=b'frozen evaluator bytes'):
    import base64
    import hashlib
    sha = hashlib.sha256(raw).hexdigest()
    return dict(schema='g6_local_learning_backup_v1', scope_id=D,
                manifest_sha256=digest(['g6.memory_manifest.v1', D, [[path, 0o100644, len(raw), sha]]]),
                files=[dict(path=path, mode=0o100644, length=len(raw), sha256=sha,
                            data=base64.b64encode(raw).decode('ascii'))])


@pytest.mark.parametrize('path', FROZEN_ALIASES)
def test_frozen_aliases_are_refused_by_backup_validation_on_every_platform(path):
    mm = memory()
    with pytest.raises(ValueError, match='frozen evaluator'):
        mm.validate_backup(single_file_bundle(path), D)
    with pytest.raises(ValueError, match='frozen evaluator'):
        mm.RetainedEntry(D, (path,), '2025-01-01T00:00:00+00:00')


@pytest.mark.parametrize('path', ['distill/objects/check.json', 'distill/held_out_notes/a.json',
                                  'distill/objects/held_out'])
def test_control_nonfrozen_distill_paths_are_admitted(path):
    mm = memory()
    assert mm.validate_backup(single_file_bundle(path, b'learning'), D)[0][1] == b'learning'


@pytest.mark.parametrize('spelling', ['HELD_OUT', 'Held_Out'])
def test_frozen_case_variant_folder_is_not_scanned(tmp_path, spelling):
    mm = memory()
    scope = mm.HomeScope(tmp_path / 'home', D)
    put(scope.home, f'distill/{spelling}/cases.json', b'frozen')
    put(scope.home, 'distill/objects/check.json', b'learning')
    value = mm.snapshot(scope)
    assert value.status == 'valid'
    assert [f.path for f in value.files] == ['distill/objects/check.json']
