"""Retain the real lock body: its mkdir and writable open are separate starts."""
import io
import os
from pathlib import Path

import pytest

from g6.core import component_process
from g6.harness import probe_custody as pc
from g6.workforce import receipt_store
from tests.harness.test_model_free_followup1_repair1 import custody_transport
from tests.harness.test_model_free_repair3 import clock


@pytest.mark.parametrize('interruption', ['none', 'time', 'stop'])
def test_lock_open_rechecks_after_lock_directory(monkeypatch, clock, custody_transport, interruption):
    root, files, starts, reads, state = custody_transport
    lock_starts = []

    def mkdir(path, *args, **kwargs):
        lock_starts.append(('mkdir', path.name, clock[0], state['stopped']))
        # Only the mkdir inside the actual lock, after the custody directory mkdir.
        # LEAD NOTE 2026-12-02 (ruling FR3-1): the guarded lock now creates its folder one level at a time (no
        # `parents=True`), so the lock's own mkdir is recognised by being called from inside `_locked`.
        import inspect
        if path.name == 'probe_custody' and any(f.function == '_locked' for f in inspect.stack()):
            if interruption == 'time':
                clock[0] = 1061
            elif interruption == 'stop':
                state['stopped'] = True

    class Handle(io.BytesIO):
        def fileno(self):
            return 123

    def opening(path, mode='r', *args, **kwargs):
        assert mode == 'a+b' and path.name.endswith('.lock')
        lock_starts.append(('writable-open', path.name, clock[0], state['stopped']))
        return Handle()

    def guard():
        if clock[0] >= 1060 or state['stopped']:
            raise component_process.ExecutionInterrupted('recorded lock-boundary interruption')

    monkeypatch.setattr(pc, '_locked', receipt_store._locked)
    monkeypatch.setattr(Path, 'mkdir', mkdir)
    monkeypatch.setattr(Path, 'open', opening)
    if os.name == 'nt':
        import msvcrt
        monkeypatch.setattr(msvcrt, 'locking', lambda *args: None)
    else:
        import fcntl
        monkeypatch.setattr(fcntl, 'flock', lambda *args: None)
    saved = pc.save(root, b'check', dict(review_sha256='a' * 64, artifact_sha256='b' * 64), guard)
    assert saved.status == ('saved' if interruption == 'none' else 'error')
    # LEAD NOTE 2026-12-02 (ruling FR2-2): the writable open is reached only when nothing interrupts the lock;
    # after the end or a stop it must not start, which the assertion below checks.
    if interruption == 'none':
        assert any(row[0] == 'writable-open' for row in lock_starts), 'control: actual lock open reached'
    assert all(at < 1060 and not stop for _, _, at, stop in lock_starts), lock_starts
