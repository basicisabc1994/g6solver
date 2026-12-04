"""Offline review-2 checks: operational root aliases, no host or model calls."""
from contextlib import nullcontext
import ntpath
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest

from g6.harness import investigator as inv


ROOT = 'C:/Review/Person Name/project'
WORKSPACE = Path(ROOT)


def request(value):
    return inv._request(SimpleNamespace(repo=Path('C:/repo')), WORKSPACE, value, '', 'plan', 1, 100,
                        inv.InvestigationReport(), ({}, [], {}))


@pytest.mark.parametrize('alias', [
    pytest.param('C:/Review//Person Name/project', id='repeated-separator'),
    pytest.param('C:/Review/./Person Name/project', id='dot-segment'),
    pytest.param('C:/Review/unused/../Person Name/project', id='parent-segment'),
    pytest.param(r'C:\\Review\\Person Name\\project', id='doubled-backslashes'),
])
def test_finding_equivalent_operational_root_reaches_prompt(alias):
    assert ntpath.normcase(ntpath.normpath(alias)) == ntpath.normcase(ntpath.normpath(ROOT))
    assert PureWindowsPath(alias).is_absolute()
    sent = request('Open ' + alias + '/module.py')
    assert '[LOCAL PATH]' in sent.issue, sent.issue
    assert 'Person Name' not in sent.prompt()


@pytest.mark.parametrize('root,alias', [
    ('//server/share/project', '//server/share/./project'),
    ('//server/share/project', '//server/share//project'),
])
def test_finding_unc_alias_reaches_prompt(root, alias):
    assert ntpath.normcase(ntpath.normpath(alias)) == ntpath.normcase(ntpath.normpath(root))
    sent = inv._request(SimpleNamespace(repo=Path(root)), Path('C:/scratch'), 'Open ' + alias, '',
                        'plan', 1, 100, inv.InvestigationReport(), ({}, [], {}))
    assert '[LOCAL PATH]' in sent.issue, sent.issue


def test_finding_encoded_dot_segment_in_scratch_file_url_reaches_prompt():
    sent = request('Open file:///C:/Review/%2e/Person%20Name/project/module.py')
    assert '[LOCAL PATH]' in sent.issue, sent.issue


@pytest.mark.parametrize('alias', [
    ROOT, r'\\?\C:\Review\Person Name\project', 'C:\\Review/Person Name\\project',
    'file:///C:/Review/Person%20Name/project',
])
def test_control_repaired_aliases_are_masked(alias):
    assert '[LOCAL PATH]' in request('Open ' + alias + '/module.py').issue


@pytest.mark.parametrize('text', ['C:/Review/Person Names/project', 'C:/Review/Person Name/projectile',
                                'C\uff1a/Review/Person Name/project', 'C:\uff0fReview/Person Name/project'])
def test_control_distinct_names_and_unicode_lookalikes_are_kept(text):
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): an unrelated rooted path stays visible, so the field is withheld
    # whole; the full-width look-alikes are not ASCII drive roots and stay as authored.
    expected = inv.WITHHELD_FIELD if text[1:3] == ':/' else text
    assert inv._public_text(text, (ROOT,), scrub=False) == expected


def test_finding_equivalent_scratch_root_is_stored_unmasked(monkeypatch):
    alias = 'C:/Review/./Person Name/project'
    record = inv.Probe(id='symptom', kind='symptom', path='tests/test_symptom.py', target='calc:add',
                       rationale='Used ' + alias, quotes=['add returns the sum'])
    monkeypatch.setattr(inv, '_workspace', lambda *a: nullcontext(WORKSPACE))
    monkeypatch.setattr(inv, '_inventory', lambda *a: {})
    monkeypatch.setattr(inv, '_prepare', lambda *a: ('add returns the sum', ''))
    monkeypatch.setattr(inv, '_context', lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, '_admit', lambda *a: ([(record, 'def test_probe(): pass\n')], False))
    monkeypatch.setattr(inv, '_run', lambda *a, **kw: ('passed', None))
    report = inv.investigate(SimpleNamespace(repo=Path('C:/repo')), 'add returns the sum',
                             session_factory=inv.SessionFactory({'codex': lambda: inv.ScriptedSession([])}),
                             budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    assert report.results, report.stop_reason
    assert 'Person Name' not in report.model_dump_json(), report.results[0]['probe']['rationale']


@pytest.mark.parametrize('text', ['T:/private/file.py', r'T:\private\file.py', r'\\?\T:\private\file.py',
                                'T%3a%2fprivate%2ffile.py', r'\\server\share\file.py',
                                '\n"/private/file.py"', 'x|/private/file.py'])
def test_control_absolute_refusals_are_masked(text):
    report = inv.InvestigationReport()
    inv._refuse(report, 1, 'invalid id', {'id': text, 'path': text})
    assert report.refused[0]['id'] == report.refused[0]['path'] == '[LOCAL PATH]'


@pytest.mark.parametrize('text', ['t:probe', 'T:relative', 'a:b', 'Z:'])
def test_control_drive_relative_ids_follow_the_ruling(text):
    assert not PureWindowsPath(text).is_absolute()
    report = inv.InvestigationReport()
    inv._refuse(report, 1, 'invalid id', {'id': text})
    assert report.refused[0]['id'] == text
