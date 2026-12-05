"""Check this review's complete four-commit range, not the prior review range."""
import ast
from pathlib import Path
import re
import subprocess


def test_control_public_contracts_and_all_current_certificate_bindings():
    def git(*args):
        return subprocess.run(['git', *args], check=True, capture_output=True,
                              encoding='utf-8').stdout
    old = git('show', 'e95a2a2f:src/g6/harness/investigator.py')
    new = Path('src/g6/harness/investigator.py').read_text(encoding='utf-8')
    names = {'Probe', 'Receipts', 'ProbeResult', 'InvestigationBudget', 'InvestigationReport', 'RoundRequest'}
    def contracts(text):
        return {n.name: ast.dump(n) for n in ast.parse(text).body
                if isinstance(n, ast.ClassDef) and n.name in names}
    assert contracts(old) == contracts(new)
    assert re.search(r'^State = .+$', old, re.M).group() == re.search(r'^State = .+$', new, re.M).group()
    assert re.findall(r'G6_E_[A-Z0-9_]+', old) == re.findall(r'G6_E_[A-Z0-9_]+', new)
    assert ast.get_docstring(ast.parse(old)) == ast.get_docstring(ast.parse(new))
    changed = git('diff', '--name-only', 'e95a2a2f', '66d6f772').splitlines()
    certificates = list(Path('src').glob('**/certificate/certificate.json'))
    assert len(certificates) == 5
    for certificate in certificates:
        content = certificate.read_text(encoding='utf-8')
        for path in changed:
            assert path.removeprefix('src/') not in content, (certificate, path)
