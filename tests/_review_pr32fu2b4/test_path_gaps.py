"""Review 4 reproductions: lexical Windows APIs and scripted surfaces only."""
from contextlib import nullcontext
import ctypes
import os
from pathlib import Path
from types import SimpleNamespace
from urllib.request import url2pathname

import pytest
from g6.harness import investigator as inv

DRIVE = 'C:/Review/Person Name/project'
UNC = '//server/share/project'


def full(text):
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetFullPathNameW(text, len(buffer), buffer, None)
    assert 0 < size < len(buffer), (text, size)
    return buffer.value.replace('\\', '/')


def surfaces(monkeypatch, workspace, repo, text):
    workspace = Path(workspace)
    probe = inv.Probe(id='symptom', kind='symptom', path='tests/test_symptom.py',
                      target='calc:add', rationale=text, quotes=['add returns the sum'])
    monkeypatch.setattr(inv, '_workspace', lambda *a: nullcontext(workspace))
    monkeypatch.setattr(inv, '_inventory', lambda *a: {})
    monkeypatch.setattr(inv, '_prepare', lambda *a: (text, text))
    monkeypatch.setattr(inv, '_context', lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, '_admit', lambda *a: ([(probe, 'def test_probe(): pass\n')], False))
    monkeypatch.setattr(inv, '_run', lambda *a, **kw: ('passed', None))
    session = inv.ScriptedSession([])
    report = inv.investigate(SimpleNamespace(repo=Path(repo)), text,
        session_factory=inv.SessionFactory({'codex': lambda: session}),
        budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    assert report.stop_reason == 'round limit', report.stop_reason
    assert session.requests[0].workspace is workspace
    drive = Path(os.path.abspath(workspace)).drive
    drive = drive if len(drive) == 2 and drive[1] == ':' else None
    refused = inv.InvestigationReport()
    inv._refuse(refused, 1, text, roots=(workspace, repo), workspace_drive=drive)
    feedback = inv._request(SimpleNamespace(repo=Path(repo)), workspace, text, text,
        'plan', 2, 100, report, ({}, [], {}))
    return {'prompt': session.requests[0].issue,
            'record': report.results[0]['probe']['rationale'],
            'feedback': feedback.results[0]['probe']['rationale'],
            'refused_reason': refused.refused[0]['reason']}


@pytest.mark.parametrize('separator', [' and ', '\n'])
@pytest.mark.parametrize('later', ['C:/other', 'file:///C:/other'])
def test_unc_url_before_later_drive_field_is_masked(monkeypatch, separator, later):
    assert full(url2pathname(UNC)) == UNC
    text = 'file:' + UNC + separator + later
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): the unrelated later root stays visible, so the field is withheld whole.
    expected = inv.WITHHELD_FIELD
    observed = surfaces(monkeypatch, 'C:/scratch', UNC, text)
    assert set(observed.values()) == {expected}, observed


@pytest.mark.parametrize('text,expected', [
    ('file:' + UNC, 'file:[LOCAL PATH]'),
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): `C:/other` stays visible, so the field is withheld whole.
    ('C:/other and file:' + UNC, inv.WITHHELD_FIELD),
])
def test_control_unc_url_alone_and_after_drive(monkeypatch, text, expected):
    assert set(surfaces(monkeypatch, 'C:/scratch', UNC, text).values()) == {expected}


@pytest.mark.parametrize('first', ['//?/C:/unrelated', '//./C:/unrelated', 'file:///C:/unrelated'])
@pytest.mark.parametrize('separator', [', ', '; ', ': '])
def test_punctuation_before_independent_root_is_not_consumed(monkeypatch, first, separator):
    rooted = '/Review/Person Name/project'
    assert full('C:' + rooted) == DRIVE
    text = first + separator + rooted
    observed = surfaces(monkeypatch, 'C:/scratch', DRIVE, text)
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): the unrelated first root stays visible, so the field is withheld whole.
    assert set(observed.values()) == {inv.WITHHELD_FIELD}, observed


@pytest.mark.parametrize('separator', [' and ', '\n'])
def test_control_word_and_newline_before_independent_root(monkeypatch, separator):
    text = '//?/C:/unrelated' + separator + '/Review/Person Name/project'
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): `//?/C:/unrelated` stays visible, so the field is withheld whole.
    assert set(surfaces(monkeypatch, 'C:/scratch', DRIVE, text).values()) == {inv.WITHHELD_FIELD}


@pytest.mark.parametrize('root,url', [(DRIVE, 'file:///' + DRIVE), (UNC, 'file:' + UNC)])
@pytest.mark.parametrize('tail', [': failed', ':\nfailed'])
def test_colon_prose_at_url_root_boundary_does_not_veto_mask(monkeypatch, root, url, tail):
    assert full(url2pathname(url[5:])) == root
    text = url + tail
    prefix = 'file:///' if root == DRIVE else 'file:'
    observed = surfaces(monkeypatch, 'C:/scratch', root, text)
    assert set(observed.values()) == {prefix + '[LOCAL PATH]' + tail}, observed


@pytest.mark.parametrize('tail', [', failed', ' and t:probe'])
def test_control_url_prose_boundary(monkeypatch, tail):
    text = 'file:///' + DRIVE + tail
    assert set(surfaces(monkeypatch, 'C:/scratch', DRIVE, text).values()) == {
        'file:///[LOCAL PATH]' + tail}


@pytest.mark.parametrize('spelling', ['%2fscratch', './%2fscratch', '%43%3a%2fscratch'])
def test_encoded_absolute_looking_relative_workspace_is_masked(monkeypatch, spelling):
    workspace = Path(spelling)
    concrete = full(str(workspace))
    assert concrete == os.path.abspath(workspace).replace('\\', '/')
    observed = surfaces(monkeypatch, workspace, 'C:/repo', 'Used ' + concrete)
    assert set(observed.values()) == {'Used [LOCAL PATH]'}, observed


@pytest.mark.parametrize('spelling', ['plain%20scratch', 'unused/../%2fscratch', '.'])
def test_control_other_relative_workspace_spellings(monkeypatch, spelling):
    concrete = full(str(Path(spelling)))
    assert set(surfaces(monkeypatch, Path(spelling), 'C:/repo', 'Used ' + concrete).values()) == {
        'Used [LOCAL PATH]'}
