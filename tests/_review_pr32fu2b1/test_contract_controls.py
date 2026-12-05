import ast
from pathlib import Path
import re
import subprocess

def before(path):
    return subprocess.run(['git', 'show', '6af954d3:' + path], check=True,
                          capture_output=True, encoding='utf-8').stdout

def test_control_public_contracts_and_codes_unchanged():
    path = 'src/g6/harness/investigator.py'
    old, new = before(path), Path(path).read_text(encoding='utf-8')
    names = {'Probe', 'Receipts', 'ProbeResult', 'InvestigationBudget', 'InvestigationReport', 'RoundRequest'}
    def contracts(source):
        return {n.name: ast.dump(n) for n in ast.parse(source).body
                if isinstance(n, ast.ClassDef) and n.name in names}
    assert contracts(old) == contracts(new)
    assert re.search(r'^State = .+$', old, re.M).group() == re.search(r'^State = .+$', new, re.M).group()
    assert re.findall(r'G6_E_[A-Z0-9_]+', old) == re.findall(r'G6_E_[A-Z0-9_]+', new)
    assert ast.get_docstring(ast.parse(old)) == ast.get_docstring(ast.parse(new))
    assert before('src/g6/workforce/repo_tests.py') == Path('src/g6/workforce/repo_tests.py').read_text(encoding='utf-8')

def test_control_no_changed_file_is_certificate_bound():
    changed = subprocess.run(['git', 'diff', '--name-only', '6af954d3', '190e0748'],
                             check=True, capture_output=True, encoding='utf-8').stdout.splitlines()
    certificates = list(Path('src').glob('**/certificate/certificate.json'))
    assert len(certificates) == 5
    for certificate in certificates:
        text = certificate.read_text(encoding='utf-8')
        for path in changed:
            assert path.removeprefix('src/') not in text, (certificate, path)
