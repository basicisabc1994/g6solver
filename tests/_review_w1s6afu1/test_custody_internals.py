"""Follow-up review: real custody internals keep doing new writes after the stage ends."""
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.core import component_process
from g6.harness import model_free_probes as mf, probe_custody as pc
from tests.harness.test_model_free_repair2 import memory_probe
from tests.harness.test_model_free_repair3 import clock, run


@pytest.mark.parametrize('retained', [False, True], ids=['new', 'retained'])
@pytest.mark.parametrize('interruption', ['none', 'time', 'stop'])
def test_real_custody_writes_check_stage_end_after_lock(monkeypatch, clock, retained, interruption):
    tree, change, derived = memory_probe(monkeypatch)
    old = None
    if retained:
        from g6.harness import verification_templates as vt
        one = derived.instances[0]
        check = getattr(vt, 'prepare')(tree.root, change, [one], deadline=1002, bounded=True).checks[0]
        old = dict(check_sha256='d' * 64, base_commit=change.base_commit, instance=one.model_dump(),
                   base={'result': 'passed', 'observations': [{'input': {'args': [11], 'kwargs': {}}, 'output': 22}]},
                   metadata={})
        monkeypatch.setattr(pc, 'load', lambda *args: check.source.encode())
    from g6.harness import verification_templates as vt
    real_save, digest, preparing = mf._save, vt.instance_digest, [False]

    def saving(*args):
        preparing[0] = True
        return real_save(*args)

    def metadata(instance):
        value = digest(instance)
        if preparing[0]:
            clock[0] = 1059.75
        return value

    monkeypatch.setattr(mf, '_save', saving)
    monkeypatch.setattr(vt, 'instance_digest', metadata)
    root = Path.cwd() / '.review' / 'home' / 'completion_loop' / ('1' * 32)
    stopped, starts, files = [False], [], {}

    # LEAD NOTE 2026-12-02 (ruling FR2-2): custody now passes its guard to the lock; the stub accepts it, and
    # custody still checks the guard itself after acquiring the lock.
    @contextmanager
    def lock(index, guard=None):
        # A real lock can take time; model that only at its transport boundary.
        if interruption == 'time':
            clock[0] = 1060.25
        elif interruption == 'stop':
            stopped[0] = True
        yield

    def write(path, body):
        starts.append((path.name, clock[0], stopped[0]))
        files[str(path)] = body
        return len(body)

    monkeypatch.setattr(pc, 'state_path', lambda: root.parents[1])
    monkeypatch.setattr(mf, '_person_report', lambda *args: None)
    monkeypatch.setattr(pc, '_checked', lambda root, path: path)
    monkeypatch.setattr(pc, 'contained', lambda root, path, **kw: path)
    monkeypatch.setattr(pc, '_locked', lock)
    monkeypatch.setattr(pc, '_index', lambda path, review: dict(version=1, review_sha256=review,
                      sources=[], output_bytes=0, manifest_bytes=0))
    monkeypatch.setattr(Path, 'mkdir', lambda *a, **kw: None)
    monkeypatch.setattr(Path, 'write_bytes', write)
    monkeypatch.setattr(pc.os, 'replace', lambda source, target: files.update({str(target): files.pop(str(source))}))
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if interruption == 'stop':
            with pytest.raises(component_process.ExecutionInterrupted, match='operator requested stop'):
                run(mf.Derived() if retained else derived, change, folder=root, retained=[old] if retained else [])
        else:
            got = run(mf.Derived() if retained else derived, change, folder=root, retained=[old] if retained else [])
            # LEAD NOTE 2026-12-02 (ruling FR1-1): the save finishes and publishes only when nothing interrupts it;
            # after the end or a stop it must start no further write, so it cannot report itself saved.
            if interruption == 'none':
                assert got.custody and got.custody[0].status == 'saved', 'control: real custody.save finished'
            else:
                assert not (got.custody and got.custody[0].status == 'saved'), got.custody
    if interruption == 'none':
        assert starts, 'control: real custody.save reached filesystem publication'
    assert all(at < 1060 and not stop for _, at, stop in starts), f'late custody writes={starts}'


