"""The stated late-operation exception enumerates only the publishing replacements."""
from pathlib import Path

import pytest

from g6.core import component_process
from g6.harness import model_free_probes as mf
from tests.harness.test_model_free_followup1 import report_files
from tests.harness.test_model_free_repair3 import clock, run


@pytest.mark.parametrize('interruption', ['none', 'time', 'stop'])
@pytest.mark.parametrize('earlier', [False, True], ids=['new', 'earlier'])
def test_limit_accounts_for_recovery_starts(monkeypatch, clock, report_files, interruption, earlier):
    import hashlib
    folder, files = report_files
    if earlier:
        old = b'earlier complete report'
        files.update({'report.md': old, 'report.sha256': hashlib.sha256(old).hexdigest().encode()})
    late_recovery, stopped = [], [False]
    write, replace, unlink = Path.write_bytes, mf.os.replace, Path.unlink

    def record(kind):
        if clock[0] >= 1060 or stopped[0]:
            late_recovery.append(kind)

    def writing(path, body):
        record('recovery-spare-write')
        return write(path, body)

    def replacing(source, target):
        if target.name == 'report.sha256':
            if interruption == 'time':
                clock[0] = 1061
            elif interruption == 'stop':
                stopped[0] = True
            raise OSError('recorded receipt replacement failure')
        record('recovery-replace')
        return replace(source, target)

    def removing(path, **kwargs):
        record('recovery-unlink')
        return unlink(path, **kwargs)

    monkeypatch.setattr(Path, 'write_bytes', writing)
    monkeypatch.setattr(mf.os, 'replace', replacing)
    monkeypatch.setattr(Path, 'unlink', removing)
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if interruption == 'stop':
            with pytest.raises(component_process.ExecutionInterrupted, match='operator requested stop'):
                run(mf.Derived(), folder=folder)
        else:
            result = run(mf.Derived(), folder=folder)
            assert result.not_reached
    if earlier:
        assert files['report.md'] == old, 'control: authorised recovery succeeded'
    else:
        assert 'report.md' not in files, 'control: authorised removal succeeded'
    # Recovery is required by W1R4-1. Its late starts must also be disclosed in the limit.
    assert not late_recovery or 'recovery' in mf.__doc__.lower(), (
        f'undisclosed starts={late_recovery}; stated limit={mf.__doc__}')
