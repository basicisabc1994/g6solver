"""Review 1 of PR64: lexical API observations; no path is opened."""
from contextlib import nullcontext
import ctypes
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote
from urllib.request import url2pathname

import pytest
from g6.harness import investigator as inv

DRIVE = 'C:/Review/Person Name/project'
UNC = '//server/share/project'

def full(text):
    buf = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetFullPathNameW(text, len(buf), buf, None)
    assert 0 < size < len(buf), (text, size)
    return buf.value.replace('\\', '/')

def alias(text):
    text = full(text)
    if text[:4] in ('//?/', '//./'):
        text = '//' + text[8:] if text[4:8].lower() == 'unc/' else text[4:]
    return text.rstrip('/').lower()

def round_trip(monkeypatch, root, text):
    rationale = 'Used ' + text
    record = inv.Probe(id='symptom', kind='symptom', path='tests/test_symptom.py',
                       target='calc:add', rationale=rationale, quotes=['add returns the sum'])
    monkeypatch.setattr(inv, '_workspace', lambda *a: nullcontext(Path(root)))
    monkeypatch.setattr(inv, '_inventory', lambda *a: {})
    monkeypatch.setattr(inv, '_prepare', lambda *a: (rationale, ''))
    monkeypatch.setattr(inv, '_context', lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, '_admit', lambda *a: ([(record, 'def test_probe(): pass\n')], False))
    monkeypatch.setattr(inv, '_run', lambda *a, **kw: ('passed', None))
    session = inv.ScriptedSession([])
    report = inv.investigate(SimpleNamespace(repo=Path('C:/repo')), rationale,
        session_factory=inv.SessionFactory({'codex': lambda: session}),
        budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    assert report.results and len(session.requests) == 1
    return session.requests[0].issue, report.results[0]['probe']['rationale']

@pytest.mark.parametrize('root,text', [
    (DRIVE, '//?//C:/Review/Person Name/project'),
    (DRIVE, r'\\.\\C:\Review\Person Name\project'),
    (UNC, '//?//UNC/server/share/project'),
    (UNC, 'file:%2f%2f.%2f%2fUNC%2fserver%2fshare%2fproject'),
], ids=['extended-drive', 'device-drive', 'extended-unc', 'encoded-device-unc'])
def test_namespace_separator_alias_is_masked_in_prompt_and_storage(monkeypatch, root, text):
    path = url2pathname(unquote(text[5:])) if text.startswith('file:') else text
    assert alias(path) == alias(root)
    observed = round_trip(monkeypatch, root, text)
    assert all('[LOCAL PATH]' in value for value in observed), observed

@pytest.mark.parametrize('root,text', [
    (DRIVE, '//?/C:/Review/Person Name/project'),
    (DRIVE, '//./C:/Review/Person Name/project'),
    (UNC, '//?/UNC/server/share/project'),
    (UNC, '//./UNC/server/share/project'),
])
def test_control_single_namespace_separator(monkeypatch, root, text):
    assert alias(text) == alias(root)
    assert all('[LOCAL PATH]' in value for value in round_trip(monkeypatch, root, text))

@pytest.mark.parametrize('text', [
    'file:prefix\nfooC|/Review/Person Name/project',
    'file:prefix%0dfooC%7c/Review/Person Name/project',
], ids=['newline', 'encoded-carriage-return'])
def test_file_url_drive_after_line_break_is_masked(monkeypatch, text):
    assert alias(url2pathname(unquote(text[5:]))) == alias(DRIVE)
    observed = round_trip(monkeypatch, DRIVE, text)
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): unrelated `file:` text (`file:prefix`) stays visible after exact
    # masking, so the field is withheld whole; the protected path never appears.
    assert all(value == inv.WITHHELD_FIELD for value in observed), observed

def test_control_file_url_drive_after_same_line_prefix(monkeypatch):
    text = 'file:prefixfooC|/Review/Person Name/project'
    assert alias(url2pathname(text[5:])) == alias(DRIVE)
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): unrelated `file:` text stays visible, so the field is withheld whole.
    assert all(value == inv.WITHHELD_FIELD for value in round_trip(monkeypatch, DRIVE, text))

@pytest.mark.parametrize('text', ['///server/share/project/file.py',
                                 'file://////server/share/project/file.py'])
def test_distinct_three_separator_unc_anchor_is_kept(text):
    path = url2pathname(text[5:]) if text.startswith('file:') else text
    assert alias(path) != alias(UNC + '/file.py')
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): an unrelated rooted path stays visible, so the field is withheld whole.
    assert inv._public_text(text, (UNC,), scrub=False) == inv.WITHHELD_FIELD

def test_control_two_separator_unc_anchor_is_masked():
    assert inv._public_text(UNC + '/file.py', (UNC,), scrub=False) == '[LOCAL PATH]/file.py'

def test_current_drive_rooted_alias_is_masked(monkeypatch):
    text = '/Review/Person Name/project'
    # GetFullPathNameW proves the current drive binding rather than assuming it.
    root = full(text)
    assert root[1:3] == ':/'
    observed = round_trip(monkeypatch, root, text)
    assert all('[LOCAL PATH]' in value for value in observed), observed

def test_control_posix_root_against_posix_known_root():
    text = '/Review/Person Name/project'
    assert inv._public_text(text, (text,), scrub=False) == '[LOCAL PATH]'

def test_control_fully_qualified_current_drive_root(monkeypatch):
    root = full('/Review/Person Name/project')
    assert all('[LOCAL PATH]' in value for value in round_trip(monkeypatch, root, root))

def test_standing_parent_escape_pin_is_intentional():
    text = DRIVE + '/../else'
    assert alias(text) != alias(DRIVE)
    assert inv._public_text(text, (DRIVE,), scrub=False) == '[LOCAL PATH]/../else'

def test_standing_space_boundary_pin_is_intentional():
    text = DRIVE + ' /module.py'
    assert alias(text) != alias(DRIVE + '/module.py')
    assert inv._public_text(text, (DRIVE,), scrub=False) == '[LOCAL PATH] /module.py'

@pytest.mark.parametrize('text', ['t:probe', 'T:relative', 'a:b', 'Z:'])
def test_control_drive_relative_identifiers_remain_visible(text):
    report = inv.InvestigationReport()
    inv._refuse(report, 1, 'invalid id', {'id': text})
    assert report.refused[0]['id'] == text

@pytest.mark.parametrize('text', ['T:/private/file', r'T:\private\file', '//?/T:/private/file',
                                 'file:T|/private/file', 'file:%54%3a%2fprivate/file'])
def test_control_drive_absolute_identifiers_are_masked(text):
    report = inv.InvestigationReport()
    inv._refuse(report, 1, 'invalid id', {'id': text})
    assert report.refused[0]['id'] == '[LOCAL PATH]'
