# Review W3a: memory_manifest's events through the real EventBoundary and typed writer (commit cfd4cf9e).
"""The builder's tests give `restore` and `remove` a stand-in boundary whose write asserts. The real
`EventBoundary.write` never raises on an ordinary failure: it returns a WriteResult whose status is 'missing' or
'off'. Finding F12: `restore` and `remove` do not look at it.

The `stable` fixture is the F1 workaround (see test_f1_windows_identity.py).
"""
from pathlib import Path

import pytest

from g6.core.ledger import digest
from g6.harness import memory_manifest as mm
from tests.workflow.kit import PROJECT, TASK, started

D = digest('scope')
OLD = '2025-01-01T00:00:00+00:00'
SESSION = 'c' * 64


@pytest.fixture(autouse=True)
def stable(monkeypatch):
    monkeypatch.setattr(mm, '_identity', lambda f: (f.st_dev, f.st_ino, f.st_mode, f.st_nlink, f.st_size,
                                                    f.st_mtime_ns))
    monkeypatch.delenv('G6_LEARNING', raising=False)


@pytest.fixture
def real(tmp_path, monkeypatch):
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary
    home = tmp_path / 'home'
    monkeypatch.setenv('G6_HOME', str(home))
    monkeypatch.setenv('G6_WORKFLOW_RECORD', 'on')
    record = ProjectRecord(PROJECT)
    return home, record, EventBoundary(record, TASK, started(record), SESSION, 'unknown')


def put(home, path, content=b'check bytes'):
    target = Path(home) / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def typed(record):
    from g6.harness.workflow.typed_schema import validate
    events = [e for e in record.events() if 'w_version' in e.data]
    for event in events:
        assert validate(event.kind, event.data) == (), event.kind
    return events


def test_sound_real_boundary_records_before_after_and_removed_without_paths(real):
    home, record, boundary = real
    scope = mm.HomeScope(home, D)
    put(home, 'evidence/checks/a.py')
    put(home, 'evidence/test_receipts.jsonl', b'{"row": 1}\n')
    entries = [mm.RetainedEntry(digest('a'), ('evidence/checks/a.py', 'evidence/test_receipts.jsonl'), OLD),
               mm.RetainedEntry(digest('b'), ('evidence/test_receipts.jsonl',), OLD)]
    anchor = mm.snapshot(scope)
    assert anchor.status == 'valid' and len(anchor.files) == 2     # the workflow record is outside the allowlist
    result = mm.remove(scope, entries, [entries[0].entry_id], boundary=boundary, learning_allowed=lambda: True,
                       previous_after=anchor)
    assert result.removed == ('evidence/checks/a.py',) and result.status == 'partial'
    events = typed(record)
    assert [e.kind for e in events] == ['memory_manifest', 'memory_manifest', 'memory_removed']
    before, after, removed = (e.data for e in events)
    assert (before['moment'], before['status'], before['files'], before['writable']) == ('before', 'valid', 2, True)
    assert before['manifest_sha256'] == before['previous_after_sha256'] == anchor.sha256
    assert (after['moment'], after['status'], after['files']) == ('after', 'valid', 1)
    assert 'previous_after_sha256' not in after
    assert removed['manifest_sha256'] == after['manifest_sha256'] == mm.snapshot(scope).sha256
    assert (removed['removed'], removed['retained_dependencies'], removed['status']) == (1, 1, 'partial')
    text = repr([e.data for e in events])
    assert 'evidence' not in text and 'a.py' not in text and str(home) not in text and 'check bytes' not in text


def test_f12_a_before_event_that_was_not_written_stops_the_erasure(real):
    from g6.harness.workflow_boundary import EventBoundary
    home, record, good = real
    boundary = EventBoundary(record, TASK, 'f' * 32, SESSION, 'unknown')     # a run this record never started
    probe = boundary.write('memory_manifest', dict(moment='before', scope_id=D, manifest_sha256=D, files=0, bytes=0,
                                                   entries=0, status='empty', writable=True))
    assert probe.status == 'missing'            # control: this boundary writes nothing, and says so, without raising
    scope = mm.HomeScope(home, D)
    target = put(home, 'evidence/checks/a.py')
    entry = mm.RetainedEntry(digest('a'), ('evidence/checks/a.py',), OLD)
    try:
        result = mm.remove(scope, [entry], [entry.entry_id], boundary=boundary, learning_allowed=lambda: True,
                           previous_after=mm.snapshot(scope))
    except ValueError:
        result = None
    recorded = [e.kind for e in typed(record)]
    print('result', result, 'events recorded', recorded, 'file still there', target.exists())
    # no memory_manifest and no memory_removed event exists; then the file must still be there, or at least the
    # caller must be told the removal is not on record
    assert recorded == []
    assert target.exists() or (result is not None and result.status == 'error')


def test_f12_a_restore_whose_events_were_not_written_does_not_report_a_recorded_restore(real, tmp_path):
    import base64
    import hashlib
    from g6.harness.workflow_boundary import EventBoundary
    home, record, good = real
    boundary = EventBoundary(record, TASK, 'f' * 32, SESSION, 'unknown')
    raw = b'first'
    row = dict(path='evidence/checks/a.py', mode=0o100666, length=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
               data=base64.b64encode(raw).decode('ascii'))
    manifest = mm.Manifest(D, (mm.File(row['path'], row['mode'], row['length'], row['sha256']),), 'valid')
    bundle = dict(schema='g6_local_learning_backup_v1', scope_id=D, manifest_sha256=manifest.sha256, files=[row])
    scope = mm.HomeScope(home, D)
    try:
        after = mm.restore(scope, bundle, boundary=boundary, learning_allowed=lambda: True)
    except ValueError:
        after = None
    recorded = [e.kind for e in typed(record)]
    print('after', after and after.status, 'events recorded', recorded)
    assert recorded == []
    assert after is None and not (home / 'evidence/checks/a.py').exists()


def test_f12_control_with_the_record_switched_off_the_boundary_says_off(real, monkeypatch):
    home, record, boundary = real
    monkeypatch.setenv('G6_WORKFLOW_RECORD', 'off')
    answer = mm.record(boundary, mm.Manifest(D, (), 'empty'), 'before')
    assert answer.status == 'off'               # record() hands the writer's answer back; its callers drop it
