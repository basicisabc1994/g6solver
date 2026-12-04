"""Review 2 reproductions. Only Windows lexical APIs and scripted sessions."""
from contextlib import nullcontext
import ctypes
from pathlib import Path
from types import SimpleNamespace
from urllib.request import url2pathname

import pytest
from g6.harness import investigator as inv

UNC = '//server/share/project'
DRIVE = 'C:/Review/Person Name/project'

def full(text):
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetFullPathNameW(text, len(buffer), buffer, None)
    assert 0 < size < len(buffer), (text, size)
    return buffer.value.replace('\\', '/')

def alias(text):
    text = full(text)
    if text[:4] in ('//?/', '//./'):
        text = '//' + text[8:] if text[4:8].lower() == 'unc/' else text[4:]
    return text.lower().rstrip('/')

def surfaces(monkeypatch, workspace, repo, text):
    rationale = 'Used ' + text
    probe = inv.Probe(id='symptom', kind='symptom', path='tests/test_symptom.py',
        target='calc:add', rationale=rationale, quotes=['add returns the sum'])
    monkeypatch.setattr(inv, '_workspace', lambda *a: nullcontext(Path(workspace)))
    monkeypatch.setattr(inv, '_inventory', lambda *a: {})
    monkeypatch.setattr(inv, '_prepare', lambda *a: (rationale, rationale))
    monkeypatch.setattr(inv, '_context', lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, '_admit', lambda *a: ([(probe, 'def test_probe(): pass\n')], False))
    monkeypatch.setattr(inv, '_run', lambda *a, **kw: ('passed', None))
    session = inv.ScriptedSession([])
    report = inv.investigate(SimpleNamespace(repo=Path(repo)), rationale,
        session_factory=inv.SessionFactory({'codex': lambda: session}),
        budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    assert len(session.requests) == 1 and report.results, report.stop_reason
    refused = inv.InvestigationReport()
    # LEAD NOTE 2026-12-02 (ruling B2R-3): one explicit current drive, the workspace's resolved drive, is passed by the
    # caller (investigate does so for its own refusals); it is never inferred from root order.
    drive = full(workspace)[:2] if full(workspace)[1:2] == ':' else None
    inv._refuse(refused, 1, rationale, {'id': 'symptom'}, roots=(workspace, repo), workspace_drive=drive)
    return {'prompt': session.requests[0].issue,
            'record': report.results[0]['probe']['rationale'],
            'refused_reason': refused.refused[0]['reason']}

@pytest.mark.parametrize('text', [
    '//server//share./project',
    'file://server//share./project',
    '//server//../share/project',
    'file://server//../share/project',
    '////server./share/project',
], ids=['empty-share-dot', 'url-empty-share-dot', 'empty-share-parent',
        'url-empty-share-parent', 'four-leading-empty-share'])
def test_empty_unc_anchor_components_mask_alias(monkeypatch, text):
    root = '///server/share/project' if text.startswith('////') else UNC
    path = url2pathname(text[5:]) if text.startswith('file:') else text
    assert alias(path) == alias(root)
    observed = surfaces(monkeypatch, root, 'C:/repo', text)
    assert all('[LOCAL PATH]' in value for value in observed.values()), observed

def test_empty_unc_anchor_does_not_merge_distinct_share():
    root, text = '//server/share./project', '//server//share./project'
    assert alias(text) != alias(root)
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): an unrelated rooted path stays visible, so the field is withheld whole.
    assert inv._public_text(text, (root,), scrub=False) == inv.WITHHELD_FIELD

@pytest.mark.parametrize('root,text', [
    (UNC, '//server/share/project'),
    (UNC, '//server//share/project'),
    ('///server/share/project', '///server/share/project'),
])
def test_control_unc_alias(monkeypatch, root, text):
    assert alias(text) == alias(root)
    assert all('[LOCAL PATH]' in v for v in surfaces(monkeypatch, root, 'C:/repo', text).values())

def test_control_distinct_nonempty_unc_share():
    text = '//server/share./project'
    assert alias(text) != alias(UNC)
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): an unrelated rooted path stays visible, so the field is withheld whole.
    assert inv._public_text(text, (UNC,), scrub=False) == inv.WITHHELD_FIELD

@pytest.mark.parametrize('text', [
    '//?/UNC/server/./share/project',
    '//?//UNC//server/./share/project',
    '//.///UNC///server/./share/project',
    'file://?/UNC/server/./share/project',
    '//?/UNC/discard/../server/share/project',
], ids=['extended-dot', 'extended-runs-dot', 'device-runs-dot', 'url-dot', 'extended-parent'])
def test_namespace_unc_dot_components_mask_alias(monkeypatch, text):
    path = url2pathname(text[5:]) if text.startswith('file:') else text
    assert alias(path) == alias(UNC)
    observed = surfaces(monkeypatch, UNC, 'C:/repo', text)
    assert all('[LOCAL PATH]' in value for value in observed.values()), observed

@pytest.mark.parametrize('text', ['//?/UNC/server/share/project', '//?//UNC//server/share/project'])
def test_control_namespace_unc_alias(monkeypatch, text):
    assert alias(text) == alias(UNC)
    assert all('[LOCAL PATH]' in v for v in surfaces(monkeypatch, UNC, 'C:/repo', text).values())

def test_drive_qualified_spelling_of_rooted_known_repository_is_masked(monkeypatch):
    # GetFullPathNameW establishes the concrete current-drive spelling of this
    # Windows Path; this requires no directory to exist.
    repo = '/Review/Person Name/project'
    concrete = full(repo)
    workspace = concrete[:2] + '/scratch'
    assert alias(repo) == alias(concrete)
    observed = surfaces(monkeypatch, workspace, repo, concrete)
    assert all('[LOCAL PATH]' in value for value in observed.values()), observed

def test_control_rooted_known_repository_own_spelling_is_masked(monkeypatch):
    repo = '/Review/Person Name/project'
    workspace = full(repo)[:2] + '/scratch'
    assert all('[LOCAL PATH]' in v for v in surfaces(monkeypatch, workspace, repo, repo).values())

def test_rooted_workspace_does_not_borrow_repository_drive():
    workspace = '/scratch'
    text = '/Review/Person Name/project'
    workspace_drive = full(workspace)[:2]
    other_drive = 'D:' if workspace_drive.upper() != 'D:' else 'C:'
    repo = other_drive + text
    assert full(text)[:2] == workspace_drive and alias(text) != alias(repo)
    built = inv._request(SimpleNamespace(repo=Path(repo)), Path(workspace), text,
        '', 'plan', 1, 100, inv.InvestigationReport(), ({}, [], {}))
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D, B4R-D3): the driveless spelling of the repository root on another
    # drive is an unrelated rooted path that stays visible, so the field is withheld whole; it is never masked.
    assert built.issue == inv.WITHHELD_FIELD

def test_control_root_order_is_an_explicit_caller_dependency():
    # LEAD NOTE 2026-12-02 (ruling B2R-3): root order no longer changes any result. With no explicit drive the
    # driveless spelling stays as authored in both orders; with the workspace's drive it binds to that drive only.
    text = '/Review/Person Name/project'
    workspace, repository = 'C:/scratch', 'D:' + text
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D, B4R-D3): where the driveless spelling is not the bound drive's root,
    # it is an unrelated rooted path that stays visible, so the field is withheld whole.
    for drive, expected in ((None, inv.WITHHELD_FIELD), ('C:', inv.WITHHELD_FIELD), ('D:', '[LOCAL PATH]')):
        assert inv._public_text(text, (workspace, repository), scrub=False, workspace_drive=drive) == expected
        assert inv._public_text(text, (repository, workspace), scrub=False, workspace_drive=drive) == expected

def test_control_rooted_spelling_uses_workspace_not_repository_drive():
    # LEAD NOTE 2026-12-02 (ruling B2R-3): the caller passes the workspace's drive (C:) explicitly.
    text = '/Review/Person Name/project'
    assert inv._public_text(text, ('C:/scratch', DRIVE, 'D:/Review/Person Name/project'), scrub=False,
                            workspace_drive='C:') == '[LOCAL PATH]'
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D, B4R-D3): unbound, the spelling is an unrelated rooted path that stays
    # visible, so the field is withheld whole.
    assert inv._public_text(text, ('C:/scratch', 'D:/Review/Person Name/project'), scrub=False,
                            workspace_drive='C:') == inv.WITHHELD_FIELD
