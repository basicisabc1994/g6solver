"""Read-only checks of the complete follow-up's public contracts and manifests."""
import ast
from pathlib import Path
import re
import subprocess


def git(*args):
    return subprocess.run(['git', *args], check=True, capture_output=True, encoding='utf-8').stdout


def test_control_complete_followup_contracts_and_certificate_bindings():
    old = git('show', '6af954d3:src/g6/harness/investigator.py')
    new = Path('src/g6/harness/investigator.py').read_text(encoding='utf-8')
    names = {'Probe', 'Receipts', 'ProbeResult', 'InvestigationBudget', 'InvestigationReport', 'RoundRequest'}
    def contracts(source):
        return {node.name: ast.dump(node) for node in ast.parse(source).body
                if isinstance(node, ast.ClassDef) and node.name in names}
    assert contracts(old) == contracts(new)
    assert re.search(r'^State = .+$', old, re.M).group() == re.search(r'^State = .+$', new, re.M).group()
    assert re.findall(r'G6_E_[A-Z0-9_]+', old) == re.findall(r'G6_E_[A-Z0-9_]+', new)
    assert ast.get_docstring(ast.parse(old)) == ast.get_docstring(ast.parse(new))
    changed = git('diff', '--name-only', '6af954d3', '73724865').splitlines()
    certificates = list(Path('src').glob('**/certificate/certificate.json'))
    assert len(certificates) == 5
    for certificate in certificates:
        contents = certificate.read_text(encoding='utf-8')
        for path in changed:
            assert path.removeprefix('src/') not in contents, (certificate, path)
