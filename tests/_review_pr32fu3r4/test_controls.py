"""Independent final-review controls, including the complete contract range."""
import ast
import ctypes
from itertools import product
from pathlib import Path
import re
import subprocess
from urllib.parse import quote, unquote

import pytest
from g6.harness import investigator as inv
from tests.harness.test_investigator_fail_closed import surfaces

ROOT = 'C:/Review/Person(Name)/project'


def test_full_range_contracts_and_certificate_bindings():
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
    changed = git('diff', '--name-only', 'e95a2a2f', '609db163').splitlines()
    certificates = git('ls-files', '*certificate/certificate.json').splitlines()
    assert len(certificates) == 5
    for certificate in certificates:
        content = Path(certificate).read_text(encoding='utf-8')
        for path in changed:
            assert path.removeprefix('src/') not in content, (certificate, path)


@pytest.mark.parametrize('levels', [0, 1, 2, 'mixed'])
@pytest.mark.parametrize('text', [
    r'\\?\UNC\server\share\project', r'\\.\C:\Review\Person(Name)\project',
    'C:/REVIEW/PERSO~1/project', 'C:/Review/unused/../Person(Name)/project',
    'C:/Review./Person(Name)/project. ', 'Open\nC:/Review/Person(Name)/project',
    '/api/users; /review/PERSON(NAME)/project',
    'file:///C:/scratch /api/users /Review/Person(Name)/project',
])
def test_path_forms_on_all_surfaces(monkeypatch, levels, text):
    if levels == 'mixed':
        text = text.replace('/Review/', '/Review%252f').replace('(', '%28')
    else:
        for _ in range(levels):
            text = quote(text, safe='')
    observed = surfaces(monkeypatch, text, repo=ROOT)
    assert all('[LOCAL PATH]' in value or value == inv.WITHHELD_FIELD for value in observed), observed
    assert all('/review/person(name)/project' not in unquote(unquote(value)).casefold() for value in observed)


@pytest.mark.parametrize('levels', [0, 1, 2])
@pytest.mark.parametrize('text', [
    'a // b', 'a /// b', 'and/or', 'tests/x.py', './x', '../x', '1/2',
    'https://example.test/a//b', 'http://example.test/a', '/api/users returns 500',
    '/Review/Other(Name)/project', 't:probe', 'C:Review/Person(Name)/project',
    'C\uff1a/Review/Person(Name)/project', 'C:\uff0fReview/Person(Name)/project',
])
def test_ordinary_text_on_all_surfaces(monkeypatch, levels, text):
    for _ in range(levels):
        text = quote(text, safe='')
    assert surfaces(monkeypatch, text, repo=ROOT) == (text,) * 4


def test_namespace_scan_preserves_predicate_for_short_inputs():
    alphabet = ['a', ' ', '\t', '\r', '\n', '\u2003', '\u00a0', '\u2028', '\x1c']
    for count in range(5):
        for chars in product(alphabet, repeat=count):
            text = ''.join(chars)
            expected = bool(re.search(r'[\r\n]|\s+\S', text.rstrip(' \t')))
            assert inv._namespace_field_break(text, inv._MaskWork(len(text))) == expected, repr(text)


def test_namespace_scan_full_unicode_whitespace_inventory():
    whitespace = [chr(i) for i in range(0x110000) if chr(i).isspace()]
    assert len(whitespace) == 29
    for char in whitespace:
        for tail in ['', 'word']:
            component = 'name' + char * 8000 + tail
            work = inv._MaskWork(len(component))
            initial = work.remaining
            assert inv._namespace_field_break(component, work) is (char in '\r\n' or bool(tail))
            assert 0 < initial - work.remaining <= len(component)


def test_split_fields_stay_independent():
    parts = ['C:', '/Review', '/Person(Name)/project']
    assert [inv._public_text(part, (ROOT,), scrub=False) for part in parts] == parts


def test_unicode_casefold_components():
    for root, text in [('C:/Stra\u00dfe/Person/project', '/STRASSE/Person/project'),
                       ('C:/STRASSE/Person/project', '/Stra\u00dfe/Person/project'),
                       ('C:/Review/\u0130sim/project', '/Review/i\u0307sim/project')]:
        for _ in range(3):
            assert inv._public_text(text, (root,), scrub=False) == inv.WITHHELD_FIELD
            text = quote(text, safe='')


def test_windows_lexical_punctuation_control():
    buffer = ctypes.create_unicode_buffer(32768)
    assert 0 < ctypes.windll.kernel32.GetFullPathNameW(ROOT, len(buffer), buffer, None) < len(buffer)
    assert buffer.value.replace('\\', '/') == ROOT
