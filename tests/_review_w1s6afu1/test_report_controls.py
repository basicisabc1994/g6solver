"""Recovery faults and reader controls at each report commit seam."""
import hashlib
from pathlib import Path
import pytest
from g6.core import cloud_consent, component_process
from g6.harness import model_free_probes as mf, patch_report
from tests.harness.test_model_free_followup1 import report_files
from tests.harness.test_model_free_repair3 import clock, run


@pytest.mark.parametrize('earlier', [False, True])
@pytest.mark.parametrize('failure', ['none', 'content-replace', 'receipt-replace', 'restore-write', 'restore-replace', 'remove'])
def test_report_recovery_and_declared_failure_limit(monkeypatch, clock, report_files, earlier, failure):
    folder, files = report_files
    old, new = b'earlier complete report', b'new complete readings'
    if earlier:
        files.update({'report.md': old, 'report.sha256': hashlib.sha256(old).hexdigest().encode()})
    replace, write, unlink = mf.os.replace, Path.write_bytes, Path.unlink
    reader_rejections, content_replacements = [], [0]

    def observed_replace(source, target):
        if target.name == 'report.md':
            content_replacements[0] += 1
            if failure == 'content-replace' or (failure == 'restore-replace' and content_replacements[0] == 2):
                raise OSError(failure)
        if target.name == 'report.sha256' and failure in ('receipt-replace', 'restore-write', 'restore-replace', 'remove'):
            raise OSError('receipt-replace')
        replace(source, target)
        if target.name == 'report.md' and content_replacements[0] == 1:
            try:
                cloud_consent.read_retained(Path('report.md'), files.get('report.sha256', b'').decode())
            except ValueError:
                reader_rejections.append(True)

    def observed_write(path, body):
        if failure == 'restore-write' and body == old:
            raise OSError(failure)
        return write(path, body)

    def observed_remove(path, **kwargs):
        if failure == 'remove':
            raise OSError(failure)
        return unlink(path, **kwargs)

    monkeypatch.setattr(mf.os, 'replace', observed_replace)
    monkeypatch.setattr(Path, 'write_bytes', observed_write)
    monkeypatch.setattr(Path, 'unlink', observed_remove)
    got = run(mf.Derived(), folder=folder)
    assert bool(got.not_reached) is (failure != 'none')
    restoration_failed = (earlier and failure in ('restore-write', 'restore-replace')) or (not earlier and failure == 'remove')
    if restoration_failed:
        assert files['report.md'] == new
        with pytest.raises(ValueError, match='no matching completion digest'):
            cloud_consent.read_retained(Path('report.md'), files.get('report.sha256', b'').decode())
    elif failure == 'none':
        assert cloud_consent.read_retained(Path('report.md'), files['report.sha256'].decode()) == new
    elif earlier:
        assert cloud_consent.read_retained(Path('report.md'), files['report.sha256'].decode()) == old
    else:
        assert 'report.md' not in files
    if failure != 'content-replace':
        assert reader_rejections == [True], 'an in-flight unmatched pair must never be accepted as complete'


@pytest.mark.parametrize('seam', ['render', 'old-content-read', 'old-receipt-read'])
@pytest.mark.parametrize('interruption', ['none', 'time', 'stop'])
def test_before_commit_guard_keeps_earlier_pair(monkeypatch, clock, report_files, seam, interruption):
    folder, files = report_files
    old = b'earlier complete report'
    files.update({'report.md': old, 'report.sha256': hashlib.sha256(old).hexdigest().encode()})
    stopped, reads, starts = [False], [], []
    render, read, write = patch_report.probe_report, Path.read_bytes, Path.write_bytes

    def trigger():
        if interruption == 'time':
            clock[0] = 1061
        elif interruption == 'stop':
            stopped[0] = True

    def rendering(*args):
        body = render(*args)
        if seam == 'render':
            trigger()
        return body

    def reading(path):
        body = read(path)
        reads.append(path.name)
        if (seam == 'old-content-read' and path.name == 'report.md') or (seam == 'old-receipt-read' and path.name == 'report.sha256'):
            trigger()
        return body

    monkeypatch.setattr(patch_report, 'probe_report', rendering)
    monkeypatch.setattr(Path, 'read_bytes', reading)
    monkeypatch.setattr(Path, 'write_bytes', lambda path, body: starts.append(clock[0]) or write(path, body))
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if interruption == 'stop':
            with pytest.raises(component_process.ExecutionInterrupted, match='operator requested stop'):
                run(mf.Derived(), folder=folder)
        else:
            run(mf.Derived(), folder=folder)
    assert bool(starts) is (interruption == 'none')
    assert all(at < 1060 for at in starts)
    expected = b'new complete readings' if interruption == 'none' else old
    assert cloud_consent.read_retained(Path('report.md'), files['report.sha256'].decode()) == expected


@pytest.mark.xfail(strict=True, reason="LEAD NOTE (2026-12-05): f86bd287 moved person-report publication after run()'s handler; stage(), which the review calls, still turns the error into a not_reached note and _person_report catches ordinary write errors itself, so only this direct run() expectation is overtaken")
def test_call_site_exposes_error_only_as_not_reached(monkeypatch, clock):
    from g6.harness import verification_templates as vt
    monkeypatch.setattr(vt, 'prepare', lambda *a, **kw: vt.Prepared())
    def obsolete_signature(folder, artifact, result):
        raise AssertionError('three-argument body must never be entered')
    monkeypatch.setattr(mf, '_person_report', obsolete_signature)
    got = run(mf.Derived(), folder=Path.cwd())
    assert got.not_reached and got.not_reached[0]['check'] == 'model-free probes'
    assert got.not_reached[0]['reason'].startswith('TypeError:')
    assert not got.search.reasons and not got.search.defects
