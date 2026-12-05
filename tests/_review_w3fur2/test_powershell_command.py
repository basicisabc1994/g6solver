"""Parse generated argument text using Windows' actual default shell; execute no probe."""
import json
import os
import shutil
import subprocess

import pytest
from g6.harness import authority, completion_defaults as defaults, investigator as inv


def exercise(path):
    if os.name != 'nt':
        pytest.skip('Windows shell grammar')
    shell = shutil.which('powershell')
    assert shell is not None
    one = inv.ProbeResult(probe=inv.Probe(id='rule', path=path, kind='symptom',
        quotes=['add returns the sum'], target='calc.add', rationale='check'), quotes_verified=True,
        base='failed', patch='failed', receipts=inv.Receipts(base='b', patch='p'),
        written_by='investigator', round=1).model_dump(mode='json')
    text = defaults.repair_evidence({'outcome': 'defect_detected', 'completion': {
        'defects_reproduced': {'stated_and_repository_checks': [{
            'code': authority.INCOMPLETE, 'provenance': 'investigator', 'reproduction': one}]}}})
    argument = text.split('Reproduce: python -m pytest ', 1)[1]
    parsed = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-Command',
        'function Capture { ConvertTo-Json -Compress -InputObject @($args) }; Capture ' + argument],
        capture_output=True, text=True, timeout=10)
    assert parsed.returncode == 0, parsed.stderr
    assert json.loads(parsed.stdout) == [path], (parsed.stdout, argument)


def test_control_apostrophe_path_is_one_exact_powershell_argument():
    exercise("tests/it's here/test_rule.py")


def test_control_space_path_is_one_exact_powershell_argument():
    exercise('tests/one space/test_rule.py')
