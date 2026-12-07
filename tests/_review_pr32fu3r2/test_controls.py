"""Review-2 full-range contracts and Windows lexical evidence controls."""
import ast
import ctypes
from pathlib import Path
import re
import subprocess
import time
import xml.etree.ElementTree as ET

from g6.harness import investigator as inv


def test_control_legal_punctuation_names_are_windows_rooted_paths():
    for name in ['Person(Name)', 'Person,Name', "Person'Name", 'Person;Name', 'Person=Name', 'Person[Name]']:
        text = f'C:/Review/{name}/project'
        buffer = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetFullPathNameW(text, len(buffer), buffer, None)
        assert 0 < size < len(buffer)
        assert buffer.value.replace('\\', '/') == text


def test_control_contracts_and_certificate_bindings_through_fa6837ce():
    def git(*args):
        return subprocess.run(['git', *args], check=True, capture_output=True, encoding='utf-8').stdout
    old = git('show', 'e95a2a2f:src/g6/harness/investigator.py')
    new = Path('src/g6/harness/investigator.py').read_text(encoding='utf-8')
    names = {'Probe', 'Receipts', 'ProbeResult', 'InvestigationBudget', 'InvestigationReport', 'RoundRequest'}
    def contracts(text):
        return {node.name: ast.dump(node) for node in ast.parse(text).body if isinstance(node, ast.ClassDef) and node.name in names}
    assert contracts(old) == contracts(new)
    assert re.search(r'^State = .+$', old, re.M).group() == re.search(r'^State = .+$', new, re.M).group()
    assert re.findall(r'G6_E_[A-Z0-9_]+', old) == re.findall(r'G6_E_[A-Z0-9_]+', new)
    assert ast.get_docstring(ast.parse(old)) == ast.get_docstring(ast.parse(new))
    changed = git('diff', '--name-only', 'e95a2a2f', 'fa6837ce').splitlines()
    certificates = list(Path('src').glob('**/certificate/certificate.json'))
    assert len(certificates) == 5
    for certificate in certificates:
        content = certificate.read_text(encoding='utf-8')
        for path in changed:
            assert path.removeprefix('src/') not in content, (certificate, path)


def test_control_existing_long_input_timings():
    for label, text in [('separators', '/' * 300_000), ('plain', 'x' * 300_000), ('starts', '/unrelated/x ' * 20_000)]:
        started = time.monotonic()
        inv._public_text(text, ('C:/Review/Person Name/project',), scrub=False)
        print(label, len(text), round(time.monotonic() - started, 6))


def test_control_budget_exhaustion_withholds_even_plain_prose(monkeypatch):
    text = 'plain prose without paths'
    assert inv._withhold_rooted_paths(text) == text
    monkeypatch.setattr(inv, '_EXACT_WORK_FACTOR', 0)
    assert inv._public_text(text, (), scrub=False) == inv.WITHHELD_FIELD


def test_control_plain_prose_keeps_text_with_default_budget():
    text = 'plain prose without paths'
    assert inv._public_text(text, (), scrub=False) == text
