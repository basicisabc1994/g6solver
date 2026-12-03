"""Additional passing controls for real run(), including exception exits."""
from pathlib import Path

import pytest

from g6.core import component_process, storage
from g6.harness import model_free_probes as mf, patch_report
from g6.harness import verification_search as vs, verification_templates as vt
from tests.harness.test_model_free_repair2 import memory_probe
from .test_persistence_edges import clock, run


@pytest.mark.parametrize('where', ['custody', 'render'])
@pytest.mark.parametrize('stop', [False, True])
def test_exception_exits_check_outer_stop(monkeypatch, clock, where, stop):
    _, change, derived = memory_probe(monkeypatch)
    stopped = [False]
    home = Path.cwd() / '.review' / 'home'
    folder = home / 'completion_loop' / ('1' * 32)
    monkeypatch.setattr(storage, 'state_path', lambda: home)
    monkeypatch.setattr(storage, 'contained', lambda home, path, **kw: path)
    monkeypatch.setattr(Path, 'mkdir', lambda *a, **kw: None)

    def broken(*args):
        stopped[0] = stop
        raise OSError('recorded I/O exception')

    if where == 'custody':
        monkeypatch.setattr(mf.probe_custody, 'save', broken)
    else:
        monkeypatch.setattr(vt, 'prepare', lambda *a, **kw: vt.Prepared())
        monkeypatch.setattr(patch_report, 'probe_report', broken)
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if stop:
            with pytest.raises(component_process.ExecutionInterrupted, match='operator requested stop'):
                run(derived, change, folder)
        else:
            result = run(derived, change, folder)
            assert result.not_reached


@pytest.mark.parametrize('after_write', [1, 2])
def test_stop_between_report_writes_preserves_old_pair(monkeypatch, clock, after_write):
    home = Path.cwd() / '.review' / 'home'
    folder = home / 'completion_loop' / ('1' * 32)
    monkeypatch.setattr(storage, 'state_path', lambda: home)
    monkeypatch.setattr(storage, 'contained', lambda home, path, **kw: path)
    monkeypatch.setattr(Path, 'mkdir', lambda *a, **kw: None)
    monkeypatch.setattr(vt, 'prepare', lambda *a, **kw: vt.Prepared())
    stopped, writes, replacements = [False], [], []

    def write(path, body):
        writes.append(path.name)
        if len(writes) == after_write:
            stopped[0] = True
        return len(body)

    monkeypatch.setattr(Path, 'write_bytes', write)
    monkeypatch.setattr(mf.os, 'replace', lambda *args: replacements.append(args))
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        with pytest.raises(component_process.ExecutionInterrupted, match='operator requested stop'):
            run(folder=folder)
    assert len(writes) == after_write
    assert not replacements
