"""A started report commit may start its receipt replacement late, without recovery."""
from pathlib import Path
import pytest
from g6.core import cloud_consent, component_process
from g6.harness import model_free_probes as mf
from tests.harness.test_model_free_followup1 import report_files
from tests.harness.test_model_free_repair3 import clock, run

@pytest.mark.parametrize('interruption', ['none', 'time', 'stop'])
def test_run_docstring_accounts_for_late_publishing_start(monkeypatch, clock, report_files, interruption):
    folder, files = report_files
    transport = mf.os.replace
    stopped, starts = [False], []

    def replace(source, target):
        starts.append((target.name, clock[0], stopped[0]))
        transport(source, target)
        if target.name == 'report.md':
            if interruption == 'time':
                clock[0] = 1061
            elif interruption == 'stop':
                stopped[0] = True

    monkeypatch.setattr(mf.os, 'replace', replace)
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if interruption == 'stop':
            with pytest.raises(component_process.ExecutionInterrupted, match='operator requested stop'):
                run(mf.Derived(), folder=folder)
        else:
            result = run(mf.Derived(), folder=folder)
            assert not any(n['check'] == 'person probe report' for n in result.not_reached)
    assert [row[0] for row in starts] == ['report.md', 'report.sha256']
    assert cloud_consent.read_retained(Path('report.md'), files['report.sha256'].decode()) == b'new complete readings'
    late = [row for row in starts if row[1] >= 1060 or row[2]]
    assert bool(late) is (interruption != 'none')
    # W1R4-1 defines these two replacements as one already-started commit.
    # The module discloses that commit; run separately discloses its recovery.
    assert 'two replacements that publish one report' in mf.__doc__
    assert 'recovery belonging to a report commit that has already started' in ' '.join(mf.run.__doc__.split())
