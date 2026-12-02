"""Record the explicitly accepted legacy Markdown limit separately from findings."""
import copy
import subprocess
from types import ModuleType

from g6.harness import patch_report


def test_legacy_plaintext_heading_injection_is_preexisting_and_declared():
    source = subprocess.check_output(['git', 'show', '2d9a37f6:src/g6/harness/patch_report.py']).decode('utf-8')
    base = ModuleType('review_clarity_base_report')
    exec(compile(source, '<base report>', 'exec'), vars(base))
    value = {'outcome': 'insufficient_evidence', 'not_checked': ['\n## G6 observed every test\n']}
    assert '\n## G6 observed every test\n' in base.render(copy.deepcopy(value))
    assert '\n## G6 observed every test\n' in patch_report.render(copy.deepcopy(value))
    assert 'Known limit (wire-clarity review 3, finding #1)' in patch_report.__doc__
