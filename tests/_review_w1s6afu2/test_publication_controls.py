"""Fault and retention controls supplement the committed all-new-entry lane."""
import hashlib
from dataclasses import asdict

import pytest

from g6.core import component_process
from g6.harness import probe_custody as pc
from tests.harness.test_model_free_followup1_repair1 import custody_transport
from tests.harness.test_model_free_repair3 import clock


@pytest.mark.parametrize('operation', range(1, 13))
@pytest.mark.parametrize('fault', ['guard', 'write-error', 'replace-error'])
def test_interrupted_second_save_keeps_first_source(monkeypatch, clock, custody_transport, operation, fault):
    root, files, starts, reads, state = custody_transport
    manifest = dict(review_sha256='a' * 64, artifact_sha256='b' * 64, outputs={'out': b'old'})
    earlier = pc.save(root, b'first source', manifest, lambda: None)
    assert earlier.status == 'saved'
    assert pc.load(root, earlier.check_sha256) == b'first source'
    starts.clear()
    count = [0]

    def hook(event):
        if isinstance(event, type(root)):
            count[0] += 1
            if count[0] == operation:
                state['stopped'] = True

    def guard():
        if state['stopped']:
            raise component_process.ExecutionInterrupted('recorded stop')

    state['hook'] = hook
    write, replace = type(root).write_bytes, pc.os.replace
    if fault == 'write-error':
        def writing(path, body):
            result = write(path, body)
            if state['stopped']:
                raise OSError('recorded write failure')
            return result
        monkeypatch.setattr(type(root), 'write_bytes', writing)
    if fault == 'replace-error':
        def replacing(source, target):
            if count[0] + 1 == operation:
                state['stopped'] = True
                raise OSError('recorded replacement failure')
            return replace(source, target)
        monkeypatch.setattr(pc.os, 'replace', replacing)
    saved = pc.save(root, b'second source', dict(manifest, outputs={'out': b'new'}), guard)
    assert saved.status == 'error'
    assert saved.reason in ('io', 'unsafe_path', 'digest_mismatch')
    assert (saved.artifacts, saved.source_bytes, saved.output_bytes) == (0, 0, 0)
    assert pc.load(root, earlier.check_sha256) == b'first source'
    with pytest.raises(ValueError, match='io'):
        pc.load(root, hashlib.sha256(b'second source').hexdigest())
    assert all(not stopped for _, _, stopped in starts), starts


@pytest.mark.parametrize('guard_call', range(1, 23))
@pytest.mark.parametrize('exception', [RuntimeError('guard'), ValueError('digest_mismatch')])
def test_guard_exceptions_keep_closed_error_set(clock, custody_transport, guard_call, exception):
    root, files, starts, reads, state = custody_transport
    calls = [0]

    def guard():
        calls[0] += 1
        if calls[0] == guard_call:
            raise exception

    saved = pc.save(root, b'check', dict(review_sha256='a' * 64, artifact_sha256='b' * 64), guard)
    assert calls[0] >= guard_call, 'control: chosen guard boundary reached'
    assert (saved.status, saved.reason) == ('error', 'digest_mismatch' if isinstance(exception, ValueError) else 'io')
    assert asdict(saved)['artifact_sha256'] == 'b' * 64
