"""Deterministic clock + persistence-transport witnesses; no actual slow I/O."""
from pathlib import Path

import pytest

from g6.core import cloud_consent, component_process, storage
from g6.harness import model_free_probes as mf, patch_report
from g6.harness import verification_search as vs, verification_templates as vt
from tests._review_w1s6a2.test_remaining_boundaries import in_memory_probe


@pytest.mark.parametrize('slow', [False, True], ids=['within-budget-control', 'expired-between-saves'])
def test_no_custody_save_starts_after_local_end(monkeypatch, slow):
    tree, change, derived = in_memory_probe(monkeypatch)
    one = derived.instances[0]
    derived = mf.Derived(instances=[one, one.model_copy(update={'id': 'g6-mf-second'})])
    now = [1000.]
    monkeypatch.setattr(component_process.time, 'monotonic', lambda: now[0])
    for module in (mf, vs, vt):
        monkeypatch.setattr(module, '_clock', lambda: now[0])
    real_search = vs.search

    def search(*args, **kwargs):
        got = real_search(*args, **kwargs)
        now[0] = 1059.75
        return got

    monkeypatch.setattr(vs, 'search', search)
    starts = []

    # LEAD NOTE 2026-12-02 (ruling FR1-1): custody.save also takes the stage's `guard`; the stub accepts it.
    def save(folder, source, manifest, guard=None):
        starts.append(now[0])
        now[0] += 0.5 if slow else 0.01
        return mf.probe_custody.Saved('d' * 64, 'f' * 64, len(source), 1, 'saved', 'none')

    monkeypatch.setattr(mf.probe_custody, 'save', save)
    monkeypatch.setattr(mf, '_person_report', lambda *args: None)
    folder = Path.cwd() / '.review' / 'home' / 'completion_loop' / ('1' * 32)
    got = mf.run(tree.root, change, derived, config={}, deadline=1300, artifact='e' * 64,
                 before={}, started=1000, session_folder=folder)
    assert got.search.notes and starts, 'control: differing readings were offered to custody'
    assert all(start < 1060 for start in starts), f'custody starts={starts}; local end=1060'


@pytest.mark.parametrize('stop', [False, True], ids=['no-stop-control', 'outer-stop-during-custody'])
def test_outer_stop_during_custody_reaches_enclosing_review(monkeypatch, stop):
    tree, change, derived = in_memory_probe(monkeypatch)
    stopped = [False]

    def save(*args):
        stopped[0] = stop
        return mf.probe_custody.Saved('d' * 64, 'f' * 64, 1, 1, 'error', 'io')

    monkeypatch.setattr(mf.probe_custody, 'save', save)
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if stop:
            with pytest.raises(component_process.ExecutionInterrupted, match='operator requested stop'):
                mf.run(tree.root, change, derived, config={}, deadline=mf._clock()+300,
                       artifact='e' * 64, before={})
        else:
            got = mf.run(tree.root, change, derived, config={}, deadline=mf._clock()+300,
                         artifact='e' * 64, before={})
            assert got.search.notes


@pytest.mark.parametrize('duration', [0.1, 61.], ids=['within-budget-control', 'expired-during-first-write'])
def test_report_stops_publication_when_first_write_exhausts_window(monkeypatch, duration):
    now = [1000.]
    monkeypatch.setattr(mf, '_clock', lambda: now[0])
    monkeypatch.setattr(component_process.time, 'monotonic', lambda: now[0])
    home = Path.cwd() / '.review' / 'home'
    folder = home / 'completion_loop' / ('1' * 32)
    monkeypatch.setattr(storage, 'state_path', lambda: home)
    monkeypatch.setattr(storage, 'contained', lambda home, path, **kwargs: path)
    monkeypatch.setattr(Path, 'mkdir', lambda *args, **kwargs: None)
    monkeypatch.setattr(vt, 'prepare', lambda *args, **kwargs: vt.Prepared())
    monkeypatch.setattr(patch_report, 'probe_report', lambda *args: 'held readings')
    writes, publications = [], []

    def write(path, body):
        writes.append((path.name, now[0]))
        now[0] += duration if len(writes) == 1 else 0
        return len(body)

    monkeypatch.setattr(Path, 'write_bytes', write)
    monkeypatch.setattr(cloud_consent.os, 'replace', lambda source, target: publications.append((target.name, now[0])))
    got = mf.run(Path.cwd(), object(), mf.Derived(), config={}, deadline=1300, artifact='e' * 64,
                 before={}, started=1000, session_folder=folder)
    assert writes, 'control: real _person_report and write_retained were reached'
    assert all(at < 1060 for _, at in [*writes, *publications]), (
        f'writes={writes}; publications={publications}; local end=1060; notes={got.not_reached}')
