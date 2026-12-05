"""Review-specific base comparison, without changing production files."""
import ast
from pathlib import Path
import re
import subprocess


def git(*args):
    return subprocess.run(['git', *args], check=True, capture_output=True, encoding='utf-8').stdout


def test_base_contracts_and_all_certificate_bindings():
    old = git('show', '439ef309:src/g6/harness/investigator.py')
    new = Path('src/g6/harness/investigator.py').read_text(encoding='utf-8')
    names = {'Probe', 'Receipts', 'ProbeResult', 'InvestigationBudget', 'InvestigationReport', 'RoundRequest'}
    def contracts(source):
        return {node.name: ast.dump(node) for node in ast.parse(source).body
                if isinstance(node, ast.ClassDef) and node.name in names}
    assert contracts(old) == contracts(new)
    assert re.findall(r'^State = .*$', old, re.M) == re.findall(r'^State = .*$', new, re.M)
    assert re.findall(r'G6_E_[A-Z0-9_]+', old) == re.findall(r'G6_E_[A-Z0-9_]+', new)
    assert ast.get_docstring(ast.parse(old)) == ast.get_docstring(ast.parse(new))
    paths = git('diff', '--name-only', '439ef309', '5aaf5bbe').splitlines()
    certificates = git('ls-files', '*certificate/certificate.json').splitlines()
    assert len(certificates) == 5
    for certificate in certificates:
        content = Path(certificate).read_text(encoding='utf-8')
        for path in paths:
            assert path.removeprefix('src/') not in content, (certificate, path)
