"""Deterministic clock/filesystem transports; all real stage control is retained."""
import hashlib
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.core import cloud_consent, component_process, storage
from g6.harness import model_free_probes as mf, patch_report
from g6.harness import verification_search as vs, verification_templates as vt
from tests.harness.test_model_free_repair2 import memory_probe


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(component_process.time, 'monotonic', lambda: now[0])
    for module in (mf, vs, vt):
        monkeypatch.setattr(module, '_clock', lambda: now[0])
    return now


def run(derived=None, change=None, folder=None):
    return mf.run(Path.cwd(), change or object(), derived or mf.Derived(), config={},
                  deadline=1300, artifact='e' * 64, before={}, started=1000, session_folder=folder)


@pytest.mark.parametrize('interruption', ['none', 'time', 'stop', 'io'])
def test_earlier_complete_report_survives_unfinished_receipt(monkeypatch, clock, interruption):
    home = Path.cwd() / '.review' / 'home'
    folder = home / 'completion_loop' / ('1' * 32)
    monkeypatch.setattr(storage, 'state_path', lambda: home)
    monkeypatch.setattr(storage, 'contained', lambda home, path, **kwargs: path)
    monkeypatch.setattr(Path, 'mkdir', lambda *a, **kw: None)
    monkeypatch.setattr(vt, 'prepare', lambda *a, **kw: vt.Prepared())
    monkeypatch.setattr(patch_report, 'probe_report', lambda *a: 'new complete readings')
    old = b'earlier complete report'
    old_hash = hashlib.sha256(old).hexdigest().encode('ascii')
    files = {'report.md': old, 'report.sha256': old_hash}
    stopped = [False]
    starts = []

    def write(path, body):
        starts.append((path.name, clock[0]))
        files[path.name] = body
        return len(body)

    def replace(source, target):
        starts.append((target.name, clock[0]))
        if target.name == 'report.sha256' and interruption == 'io':
            raise OSError('recorded receipt replacement failure')
        files[target.name] = files.pop(source.name)
        if target.name == 'report.md':
            if interruption == 'time':
                clock[0] = 1061
            if interruption == 'stop':
                stopped[0] = True

    monkeypatch.setattr(Path, 'write_bytes', write)
    monkeypatch.setattr(Path, 'read_bytes', lambda path: files[path.name])
    monkeypatch.setattr(mf.os, 'replace', replace)
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if interruption == 'stop':
            with pytest.raises(component_process.ExecutionInterrupted, match='operator requested stop'):
                run(folder=folder)
        else:
            result = run(folder=folder)
            # LEAD NOTE 2026-12-02 (ruling W1R4-1): a report that was published in full carries no unpublished note.
            if interruption == 'io':
                assert any(n.get('count') == 1 and n['check'] == 'person probe report'
                           for n in result.not_reached)
    # LEAD NOTE 2026-12-02 (ruling W1R4-1): the two replacements that publish a report are one commit. The local end
    # and the outer stop are checked before the commit starts; an expiry or stop arriving inside it takes effect once it
    # ends, and a failed receipt replacement puts the earlier content back. As written, this test asked both that the
    # reader reject the pair and that the earlier pair survive intact, which cannot hold together. What it now asks:
    # no operation outside a started commit starts at or after the local end, and a reader always finds one complete
    # pair (the new one after time or stop, the earlier one after an I/O failure).
    commit_started = next((i for i, (name, _) in enumerate(starts) if name == 'report.md'), len(starts))
    assert all(at < 1060 for _, at in starts[:commit_started + 1]), starts
    if interruption in ('none', 'time', 'stop'):
        assert cloud_consent.read_retained(Path('report.md'), files['report.sha256'].decode()) == b'new complete readings'
    else:
        assert files['report.md'] == old and files['report.sha256'] == old_hash, (
            f'earlier complete report lost after {interruption}; starts={starts}; '
            f'content={files["report.md"]!r}; receipt={files["report.sha256"]!r}')
        assert cloud_consent.read_retained(Path('report.md'), files['report.sha256'].decode()) == old


@pytest.mark.parametrize('interruption', ['none', 'time', 'stop'])
@pytest.mark.parametrize('retained', [False, True], ids=['new', 'retained'])
def test_actual_custody_save_checks_after_metadata_work(monkeypatch, clock, interruption, retained):
    tree, change, derived = memory_probe(monkeypatch)
    retained_rows = []
    if retained:
        one = derived.instances[0]
        prepared = vt.prepare(tree.root, change, [one], deadline=1002, bounded=True)
        check = prepared.checks[0]
        retained_rows = [dict(check_sha256='d' * 64, base_commit=change.base_commit,
            instance=one.model_dump(), base={'result': 'passed', 'observations': [
                {'input': {'args': [11], 'kwargs': {}}, 'output': 22}]}, metadata={})]
        monkeypatch.setattr(mf.probe_custody, 'load', lambda *args: check.source.encode())
        derived = mf.Derived()
    stopped = [False]
    digest = vt.instance_digest
    preparing_custody = [False]
    real_save = mf._save

    def saving(*args):
        preparing_custody[0] = True
        return real_save(*args)

    def metadata_digest(instance):
        value = digest(instance)
        if preparing_custody[0]:
            if interruption == 'time':
                clock[0] = 1061
            elif interruption == 'stop':
                stopped[0] = True
        return value

    starts = []

    def custody_save(*args):
        starts.append((clock[0], stopped[0]))
        return mf.probe_custody.Saved('d' * 64, 'f' * 64, 1, 1, 'saved', 'none')

    monkeypatch.setattr(mf, '_save', saving)
    monkeypatch.setattr(vt, 'instance_digest', metadata_digest)
    monkeypatch.setattr(mf.probe_custody, 'save', custody_save)
    def execute():
        return mf.run(tree.root, change, derived, config={}, deadline=1300, artifact='e' * 64,
                      before={}, started=1000, retained=retained_rows)

    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if interruption == 'stop':
            with pytest.raises(component_process.ExecutionInterrupted, match='operator requested stop'):
                execute()
        else:
            execute()
    assert bool(starts) is (interruption == 'none'), f'custody save starts={starts}; local end=1060'


@pytest.mark.parametrize('delayed', [False, True], ids=['prompt-window-control', 'delayed-window-entry'])
def test_report_checks_absolute_end_despite_relative_window_entry_delay(monkeypatch, clock, delayed):
    home = Path.cwd() / '.review' / 'home'
    folder = home / 'completion_loop' / ('1' * 32)
    monkeypatch.setattr(storage, 'state_path', lambda: home)
    monkeypatch.setattr(storage, 'contained', lambda home, path, **kw: path)
    monkeypatch.setattr(Path, 'mkdir', lambda *a, **kw: None)
    monkeypatch.setattr(vt, 'prepare', lambda *a, **kw: vt.Prepared())
    original_window = component_process.window
    entries = []

    @contextmanager
    def window(seconds, *args, **kwargs):
        # Model time between computing `end - _clock()` and the real window
        # sampling monotonic(). The production window and checkpoints stay real.
        if delayed and (seconds == 60 or (clock[0] == 1059.5 and seconds == 0.5)):
            clock[0] += 1
        with original_window(seconds, *args, **kwargs) as current:
            entries.append((clock[0], current.deadline))
            yield current

    def search(*args, **kwargs):
        clock[0] = 1059.5
        return vs.Search()

    starts = []
    monkeypatch.setattr(component_process, 'window', window)
    monkeypatch.setattr(vs, 'search', search)
    monkeypatch.setattr(Path, 'write_bytes', lambda path, body: starts.append((path.name, clock[0])))
    monkeypatch.setattr(mf.os, 'replace', lambda source, target: starts.append((target.name, clock[0])))
    with original_window(300):
        run(folder=folder)
    assert all(at < 1060 for _, at in starts), f'publication starts={starts}; local end=1060; windows={entries}'
    if not delayed:
        assert len(starts) == 4
