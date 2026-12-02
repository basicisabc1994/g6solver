from contextlib import nullcontext
import ctypes
import ntpath
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

import pytest
from g6.harness import investigator as inv

ROOT = 'C:/Review/Person Name/project'


def normal(value):
    buf = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetFullPathNameW(value.replace('/', '\\'), len(buf), buf, None)
    assert 0 < size < len(buf)
    return buf.value.replace('\\', '/')


@pytest.mark.parametrize('uri', [
    'file:/C:/Review/Person%20Name/project',
    'file:%2fC%3a%2fReview%2fPerson%20Name%2fproject',
    'file:///C:/Review/Person%20Name/project',
], ids=['single-slash', 'encoded-single-slash', 'three-slash-control'])
def test_file_url_operational_root_is_masked_in_prompt_and_storage(monkeypatch, uri):
    parsed = urlsplit(uri)
    assert parsed.scheme == 'file' and parsed.netloc == ''
    assert ntpath.normcase(url2pathname(unquote(parsed.path))) == ntpath.normcase(ROOT)
    rationale = 'Used ' + uri
    record = inv.Probe(id='symptom', kind='symptom', path='tests/test_symptom.py',
                       target='calc:add', rationale=rationale, quotes=['add returns the sum'])
    monkeypatch.setattr(inv, '_workspace', lambda *a: nullcontext(Path(ROOT)))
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
    observed = (session.requests[0].issue, report.results[0]['probe']['rationale'])
    assert all('[LOCAL PATH]' in text and 'Person%20Name' not in text for text in observed), observed


@pytest.mark.parametrize('text', [
    '//server./share/project/file.py',
    '//server/share./project/file.py',
    'file://server/share%2e/project/file.py',
    '//server/share/projectile/file.py',
], ids=['server-dot', 'share-dot', 'encoded-share-dot', 'name-control'])
def test_distinct_unc_anchor_is_kept(text):
    root = '//server/share/project'
    path = unquote(text.removeprefix('file:'))
    assert normal(path) != normal(root + '/file.py')
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): an unrelated rooted path stays visible, so the field is withheld whole.
    assert inv._public_text(text, (root,), scrub=False) == inv.WITHHELD_FIELD


def test_control_ordinary_unc_root_is_masked():
    assert inv._public_text('//server/share/project/file.py', ('//server/share/project',),
                            scrub=False) == '[LOCAL PATH]/file.py'
