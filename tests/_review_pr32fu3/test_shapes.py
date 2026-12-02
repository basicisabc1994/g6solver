"""Offline operational-root probes for follow-up review 3."""
from pathlib import Path
from types import SimpleNamespace
from contextlib import nullcontext
import ntpath
import os

import pytest
from g6.harness import investigator as inv


ROOT = 'C:/Review/Person Name/project'


@pytest.mark.skipif(os.name != 'nt', reason='Win32 component rewriting')
@pytest.mark.parametrize('text', [
    pytest.param('C:/Review./Person Name/project/module.py', id='intermediate-dot'),
    pytest.param('file:///C:/Review%2e/Person%20Name/project/module.py', id='encoded-dot-file-url'),
])
def test_finding_windows_component_alias_reaches_prompt(text):
    decoded = inv._path_text(text)[0].removeprefix('file:///')
    assert ntpath.normcase(ntpath.abspath(decoded)) == ntpath.normcase(ROOT + '/module.py')
    request = inv._request(SimpleNamespace(repo=Path(ROOT)), Path('C:/scratch'),
                           'Open ' + text, '', 'plan', 1, 100,
                           inv.InvestigationReport(), ({}, [], {}))
    assert '[LOCAL PATH]' in request.issue, request.issue
    assert 'Person Name' not in request.prompt()


@pytest.mark.parametrize('root,text', [
    (ROOT, ROOT + '/module.py'),
    (ROOT, 'C:/Review/Person Name/project./module.py'),
    (ROOT, 'C:/Review/Person Name/project /module.py'),
    ('/home/person/project', '///home/person/project/module.py'),
    ('//server/share/project', '//server//share/project/module.py'),
    # LEAD NOTE 2026-12-02 (ruling B1R-4): ('//server/share/project', '///server/share/project/module.py') moved
    # to test_lead_triple_separator_is_a_distinct_unc_anchor below: GetFullPathNameW keeps three leading separators
    # as an empty-server UNC anchor, distinct from //server/share, so it is not this root.
    ('/home/person/project', 'file://localhost/home/person/project/module.py'),
    ('//server/share/project', 'file://server/share/./project/module.py'),
])
def test_control_operational_root_shapes(root, text):
    request = inv._request(SimpleNamespace(repo=Path(root)), Path('C:/scratch'),
                           'Open ' + text, '', 'plan', 1, 100,
                           inv.InvestigationReport(), ({}, [], {}))
    assert '[LOCAL PATH]' in request.issue, request.issue


def test_lead_triple_separator_is_a_distinct_unc_anchor():
    # LEAD NOTE 2026-12-02 (ruling B1R-4): three leading separators are a different UNC anchor, left as authored.
    text = '///server/share/project/module.py'
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): an unrelated rooted path stays visible, so the field is withheld whole.
    assert inv._public_text(text, ('//server/share/project',), scrub=False) == inv.WITHHELD_FIELD


@pytest.mark.parametrize('text', [
    'C:/ReviewX/Person Name/project/module.py',
    'C:/Review/Person Name/projectile/module.py',
    'C:/Review/Person Name/project.py',
    'C:/Review/Person Name/project\u00bd',
    'C:/Review /Person Name/project/module.py',
    'C:/Review/unused/.. /Person Name/project/module.py',
    'C\uff1a/Review/Person Name/project/module.py',
    'C:\uff0fReview/Person Name/project/module.py',
])
def test_control_distinct_names(text):
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): an unrelated rooted path stays visible, so the field is withheld
    # whole; the full-width look-alikes are not ASCII drive roots and stay as authored.
    expected = inv.WITHHELD_FIELD if text[1:3] == ':/' else text
    assert inv._public_text(text, ('C:/Review/Person Name/project',), scrub=False) == expected


@pytest.mark.skipif(os.name != 'nt', reason='Win32 component rewriting')
@pytest.mark.parametrize('alias', ['C:/Review./Person Name/project', ROOT], ids=['trailing-dot', 'plain-control'])
def test_finding_windows_component_alias_is_retained_in_stored_probe(monkeypatch, alias):
    assert ntpath.normcase(ntpath.abspath(alias)) == ntpath.normcase(ROOT)
    record = inv.Probe(id='symptom', kind='symptom', path='tests/test_symptom.py', target='calc:add',
                       rationale='Used ' + alias, quotes=['add returns the sum'])
    monkeypatch.setattr(inv, '_workspace', lambda *a: nullcontext(Path(ROOT)))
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
