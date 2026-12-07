"""Review-3 contracts and independent additional path-shape controls."""
import ast
import ctypes
from pathlib import Path
import re
import subprocess
from urllib.parse import quote, unquote
import pytest
from g6.harness import investigator as inv
from tests.harness.test_investigator_fail_closed import surfaces

ROOT = 'C:/Review/Person(Name)/project'

@pytest.mark.parametrize('text', [
    'c:/review/PERSON(NAME)/project', 'C:/REVIEW/PERSO~1/project',
    r'\\?\UNC\server\share\project', r'\\.\C:\Review\Person(Name)\project',
    'C:/Review/unused/../Person(Name)/project', 'C:/Review./Person(Name)/project',
    'C:/Review/Person(Name)/project. ', 'Open\nC:/Review/Person(Name)/project',
])
@pytest.mark.parametrize('levels', [0, 1, 2])
def test_control_drive_unc_aliases_on_all_surfaces(monkeypatch, text, levels):
    for _ in range(levels):
        text = quote(text, safe='')
    observed = surfaces(monkeypatch, text, repo=ROOT)
    assert all('[LOCAL PATH]' in value or value == inv.WITHHELD_FIELD for value in observed), observed

@pytest.mark.parametrize('text', [
    'a // b', 'a /// b', 'and/or', 'tests/x.py', './x', '../x', '1/2',
    'https://example.test/a//b', 'http://example.test/a', '/api/users returns 500',
    '/Review/Other(Name)/project', 't:probe', 'C:Review/Person(Name)/project',
    'C\uff1a/Review/Person(Name)/project', 'C:\uff0fReview/Person(Name)/project',
])
@pytest.mark.parametrize('levels', [0, 1, 2])
def test_control_ordinary_text_on_all_surfaces(monkeypatch, text, levels):
    for _ in range(levels):
        text = quote(text, safe='')
    assert surfaces(monkeypatch, text, repo=ROOT) == (text,) * 4

@pytest.mark.parametrize('text', [
    '/api/users; /review/PERSON(NAME)/project',
    '/other, /Review/Person(Name)/project',
    '/other\n/Review/Person(Name)/project',
    'file:///C:/scratch /api/users /Review/Person(Name)/project',
])
@pytest.mark.parametrize('levels', [0, 1, 2, 'mixed'])
def test_control_independent_starts_with_punctuation(monkeypatch, text, levels):
    if levels == 'mixed':
        text = text.replace('/Review/', '/Review%252f').replace('(', '%28')
    else:
        for _ in range(levels):
            text = quote(text, safe='')
    observed = surfaces(monkeypatch, text, repo=ROOT)
    assert all('/review/person(name)/project' not in unquote(unquote(value)).casefold() for value in observed), observed


def test_control_public_contracts_and_certificate_bindings_at_head():
    def git(*args):
        return subprocess.run(['git', *args], check=True, capture_output=True, encoding='utf-8').stdout
    old = git('show', 'e95a2a2f:src/g6/harness/investigator.py')
    new = Path('src/g6/harness/investigator.py').read_text(encoding='utf-8')
    names = {'Probe', 'Receipts', 'ProbeResult', 'InvestigationBudget', 'InvestigationReport', 'RoundRequest'}
    def contracts(source):
        return {n.name: ast.dump(n) for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name in names}
    assert contracts(old) == contracts(new)
    assert re.findall(r'^State = .*$', old, re.M) == re.findall(r'^State = .*$', new, re.M)
    assert re.findall(r'G6_E_[A-Z0-9_]+', old) == re.findall(r'G6_E_[A-Z0-9_]+', new)
    assert ast.get_docstring(ast.parse(old)) == ast.get_docstring(ast.parse(new))
    certificates = list(Path('src').glob('**/certificate/certificate.json'))
    assert len(certificates) == 5
    changed = git('diff', '--name-only', 'e95a2a2f', '7227b5ef').splitlines()
    for certificate in certificates:
        content = certificate.read_text(encoding='utf-8')
        for path in changed:
            assert path.removeprefix('src/') not in content, (certificate, path)
    assert all('g6/harness/investigator.py' not in p.read_text(encoding='utf-8') for p in certificates)

@pytest.mark.parametrize('root,text', [
    ('C:/STRASSE/Person/project', '/Stra\u00dfe/Person/project'),
    ('C:/Stra\u00dfe/Person/project', '/STRASSE/Person/project'),
    ('C:/Review/\u0130sim/project', '/Review/i\u0307sim/project'),
])
@pytest.mark.parametrize('levels', [0, 1, 2])
def test_control_unicode_casefold_prefixes_on_all_surfaces(monkeypatch, root, text, levels):
    for _ in range(levels):
        text = quote(text, safe='')
    assert surfaces(monkeypatch, text, workspace=Path('//other/safe/scratch'), repo=root) == (inv.WITHHELD_FIELD,) * 4


def test_control_split_fields_follow_the_per_field_policy():
    parts = ['C:', '/Review', '/Person(Name)/project']
    assert [inv._public_text(part, (ROOT,), scrub=False) for part in parts] == parts