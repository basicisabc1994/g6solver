"""Extra controls for guarded traversal, races, and closed custody errors."""
from pathlib import Path

import pytest

from g6.core.storage import PathRefused
from g6.harness import probe_custody as pc
from g6.workforce import receipt_store as rs
from tests.harness.test_model_free_followup1_repair1 import custody_transport
from tests.harness.test_model_free_followup1_repair3 import directory_transport
from tests.harness.test_model_free_repair3 import clock


@pytest.mark.parametrize('fault', ['none', 'io', 'unsafe_path', 'digest_mismatch', 'unreadable'])
def test_every_reached_guard_stays_in_closed_error_set(monkeypatch, clock, custody_transport, fault):
    root, files, writes, reads, state = custody_transport
    directories, mkdirs, stopped = directory_transport(monkeypatch, clock, root.parents[2], None, 'none')
    original_dirs = set(directories)
    manifest = dict(review_sha256='a'*64, artifact_sha256='b'*64, outputs={'out': b'output'})
    observed = []
    saved = pc.save(root, b'check', manifest, lambda: observed.append(len(mkdirs)))
    assert saved.status == 'saved' and pc.load(root, saved.check_sha256) == b'check'

    class UnreadableError(Exception):
        def __str__(self):
            raise RuntimeError('unreadable exception')

    for target in range(1, len(observed) + 1):
        files.clear()
        writes.clear()
        reads.clear()
        mkdirs.clear()
        directories.clear()
        directories.update(original_dirs)
        calls = [0]
        failure_mkdirs = []

        def guard():
            calls[0] += 1
            if calls[0] == target and fault != 'none':
                failure_mkdirs.append(len(mkdirs))
                raise {'io': RuntimeError('guard'), 'unsafe_path': PathRefused('guard'),
                       'digest_mismatch': ValueError('digest_mismatch'), 'unreadable': UnreadableError()}[fault]

        answer = pc.save(root, b'check', manifest, guard)
        assert calls[0] >= target, (target, calls)
        if fault == 'none':
            assert answer.status == 'saved'
        else:
            expected = fault if fault in ('unsafe_path', 'digest_mismatch') else 'io'
            assert (answer.status, answer.reason) == ('error', expected), (target, answer)
            assert answer.artifact_sha256 == 'b'*64
            assert (answer.source_bytes, answer.output_bytes, answer.artifacts) == (0, 0, 0)
            assert failure_mkdirs == [len(mkdirs)], 'no further mkdir after the failing guard'


@pytest.mark.parametrize('raced', [False, True])
def test_guarded_directory_rejects_file_collision(monkeypatch, clock, raced):
    base = Path.cwd() / '.review' / 'mut' / 'virtual'
    child = base / 'parent' / 'child'
    directories = {base}
    starts = []
    monkeypatch.setattr(Path, 'is_dir', lambda path: path in directories)

    def mkdir(path, **kwargs):
        starts.append(path)
        if path == child.parent:
            if raced:
                directories.add(path)
            raise FileExistsError('a directory raced us' if raced else 'a file occupies this name')
        directories.add(path)

    # Retain pathlib's FileExistsError handling rather than replacing Path.mkdir.
    import os
    def transport(path, mode=0o777):
        return mkdir(Path(path), mode=mode)
    monkeypatch.setattr(os, 'mkdir', transport)
    if raced:
        rs._mkdir_guarded(child, lambda: None)
        assert child in directories and starts == [child.parent, child]
    else:
        with pytest.raises(FileExistsError, match='file occupies'):
            rs._mkdir_guarded(child, lambda: None)
        assert starts == [child.parent] and child not in directories


def test_existing_directory_needs_no_creation(monkeypatch):
    monkeypatch.setattr(Path, 'is_dir', lambda path: True)
    monkeypatch.setattr(Path, 'mkdir', lambda *a, **k: pytest.fail('existing directory recreated'))
    rs._mkdir_guarded(Path('existing'), lambda: pytest.fail('no mkdir start to guard'))
