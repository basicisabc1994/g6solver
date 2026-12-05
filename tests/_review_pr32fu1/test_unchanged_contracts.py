import ast
import re
import subprocess
from pathlib import Path


def before(path):
    return subprocess.run(['git', 'show', 'e377c030:' + path], check=True,
                          capture_output=True, encoding='utf-8').stdout


def test_control_public_schemas_reliability_states_and_codes_are_unchanged():
    path = 'src/g6/harness/investigator.py'
    old, new = before(path), Path(path).read_text(encoding='utf-8')
    names = {'Probe', 'Receipts', 'ProbeResult', 'InvestigationBudget', 'InvestigationReport', 'RoundRequest'}
    def contracts(source):
        return {n.name: ast.dump(n) for n in ast.parse(source).body
                if isinstance(n, ast.ClassDef) and n.name in names}
    assert contracts(old) == contracts(new)
    assert re.search(r'^State = .+$', old, re.M).group() == re.search(r'^State = .+$', new, re.M).group()
    for path in ('src/g6/harness/investigator.py', 'src/g6/workforce/repo_tests.py'):
        assert re.findall(r'G6_E_[A-Z0-9_]+', before(path)) == re.findall(
            r'G6_E_[A-Z0-9_]+', Path(path).read_text(encoding='utf-8'))


def test_control_changed_source_files_are_not_certificate_bound():
    certificates = list(Path('src').glob('**/certificate/certificate.json'))
    assert len(certificates) == 5
    for certificate in certificates:
        text = certificate.read_text(encoding='utf-8')
        assert 'g6/harness/investigator.py' not in text
        assert 'g6/workforce/repo_tests.py' not in text
