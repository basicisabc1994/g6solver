# Review W3a, finding F1: on Windows a file changed after its creation can never be snapshotted.
"""`memory_manifest._identity` compares `st_ctime_ns` of `os.lstat(path)` with that of `os.fstat(handle)`.

On this machine (Windows 11 build 26200, Python 3.12.11) the first is the file's creation time and the second its
change time, so they differ for every file written to after it was created: every appended JSONL ledger.
"""
import os
import time

import pytest

from g6.core.ledger import digest
from g6.harness import memory_manifest as mm

D = digest('scope')


def _appended(home, relative):
    target = home / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b'{"row": 1}\n')
    time.sleep(0.3)
    with target.open('ab') as stream:           # what every ledger append does
        stream.write(b'{"row": 2}\n')
    time.sleep(0.05)
    return target


def _without_ctime(found):
    return (found.st_dev, found.st_ino, found.st_mode, found.st_nlink, found.st_size, found.st_mtime_ns)


def test_f1_a_ledger_appended_after_creation_snapshots_valid(tmp_path):
    scope = mm.HomeScope(tmp_path / 'home', D)
    path = _appended(scope.home, 'evidence/test_receipts.jsonl')
    before, handle = os.lstat(path), os.open(path, os.O_RDONLY | getattr(os, 'O_BINARY', 0))
    try:
        during = os.fstat(handle)
    finally:
        os.close(handle)
    print('lstat ctime', before.st_ctime_ns, 'fstat ctime', during.st_ctime_ns)
    manifest = mm.snapshot(scope)
    # nothing touched the file between the two looks; the store is quiescent
    assert manifest.status == 'valid', (manifest.status, before.st_ctime_ns, during.st_ctime_ns)
    assert manifest.writable and len(manifest.files) == 1


def test_f1_control_same_store_is_valid_when_ctime_is_left_out(tmp_path, monkeypatch):
    scope = mm.HomeScope(tmp_path / 'home', D)
    _appended(scope.home, 'evidence/test_receipts.jsonl')
    monkeypatch.setattr(mm, '_identity', _without_ctime)
    manifest = mm.snapshot(scope)
    assert manifest.status == 'valid' and manifest.writable and len(manifest.files) == 1
    assert manifest.files[0].length == 22


def test_f1_backup_and_removal_of_an_appended_store_work(tmp_path, monkeypatch):
    """The consequence: a person's store with one appended ledger can be neither backed up nor cleaned."""
    scope = mm.HomeScope(tmp_path / 'home', D)
    monkeypatch.setenv('G6_HOME', str(scope.home))
    _appended(scope.home, 'evidence/test_receipts.jsonl')
    bundle = mm.backup(scope)                   # raises ValueError('learning manifest is not writable') here
    assert len(bundle['files']) == 1


def test_f1_two_records_put_by_g6s_own_store_snapshot_valid(tmp_path, monkeypatch):
    """No fixture file at all: the product's record store writes one failure, and later a second one."""
    from g6.distill import records as r
    from g6.distill.ledger import Stores
    from tests.distill.test_records import bodies
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    body = bodies()[0][1]
    Stores().for_model(r.FailureRecord).put(r.FailureRecord(**body))
    time.sleep(0.2)
    Stores().for_model(r.FailureRecord).put(r.FailureRecord(**(body | {'family': 'a second failure'})))
    manifest = mm.snapshot(mm.HomeScope(tmp_path / 'home', D))
    assert manifest.status == 'valid', manifest.status         # distill/failure.jsonl was appended to


@pytest.mark.parametrize('round_', range(3))
def test_f1_control_empty_store_is_always_empty(tmp_path, round_):
    scope = mm.HomeScope(tmp_path / 'home', D)
    assert mm.snapshot(scope).status == 'empty'
