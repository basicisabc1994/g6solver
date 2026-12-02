"""Keep pathlib's real recursive mkdir; substitute only the OS directory transport."""
import os
from pathlib import Path
import pytest
from g6.core import component_process
from g6.harness import model_free_probes as mf, probe_custody as pc
from tests.harness.test_model_free_followup1 import report_files
from tests.harness.test_model_free_followup1_repair1 import custody_transport
from tests.harness.test_model_free_repair3 import clock, run

REAL_MKDIR = Path.mkdir


def directory_transport(monkeypatch, clock, existing, trigger, interruption):
    directories, starts, stopped = {existing}, [], [False]

    def mkdir(path, mode=0o777):
        path = Path(path)
        starts.append((path, clock[0], stopped[0]))
        if path in directories:
            raise FileExistsError(str(path))
        if path.parent not in directories:
            raise FileNotFoundError(str(path))
        directories.add(path)
        if path == trigger:
            if interruption == 'time':
                clock[0] = 1061
            elif interruption == 'stop':
                stopped[0] = True

    monkeypatch.setattr(Path, 'mkdir', REAL_MKDIR)
    monkeypatch.setattr(Path, 'is_dir', lambda path: path in directories)
    monkeypatch.setattr(os, 'mkdir', mkdir)
    return directories, starts, stopped


@pytest.mark.parametrize('interruption', ['none', 'time', 'stop'])
def test_custody_recursive_mkdir_checks_each_directory(monkeypatch, clock, custody_transport, interruption):
    root, files, writes, reads, state = custody_transport
    directories, starts, stopped = directory_transport(monkeypatch, clock, root.parents[1], root.parent, interruption)

    def guard():
        if clock[0] >= 1060 or stopped[0]:
            raise component_process.ExecutionInterrupted('recorded directory boundary', stopped=stopped[0])

    saved = pc.save(root, b'check', dict(review_sha256='a'*64, artifact_sha256='b'*64), guard)
    assert saved.status == ('saved' if interruption == 'none' else 'error')
    assert root.parent in directories, 'control: real pathlib recursion created the missing parent'
    if interruption == 'none':
        assert writes and saved.reason == 'none'
    else:
        assert not writes and saved.reason == 'io'
    late = [(str(path), at, stop) for path, at, stop in starts if at >= 1060 or stop]
    assert not late, f'OS mkdir STARTS after boundary={late}; end=1060'


@pytest.mark.parametrize('interruption', ['none', 'time', 'stop'])
def test_report_recursive_mkdir_checks_each_directory(monkeypatch, clock, report_files, interruption):
    folder, files = report_files
    target = folder / 'model_free_probes' / ('e'*64)
    directories, starts, stopped = directory_transport(monkeypatch, clock, folder, target.parent, interruption)
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if interruption == 'stop':
            with pytest.raises(component_process.ExecutionInterrupted, match='operator requested stop'):
                run(mf.Derived(), folder=folder)
        else:
            result = run(mf.Derived(), folder=folder)
            assert bool(result.not_reached) is (interruption != 'none')
    assert target.parent in directories, 'control: real pathlib recursion created the missing parent'
    assert ('report.md' in files) is (interruption == 'none')
    late = [(str(path), at, stop) for path, at, stop in starts if at >= 1060 or stop]
    assert not late, f'OS mkdir STARTS after boundary={late}; end=1060'

