"""Review 3 reproductions; lexical Windows calls and scripted sessions only."""
from contextlib import nullcontext
import ctypes
import os
from pathlib import Path
from types import SimpleNamespace
from urllib.request import url2pathname

import pytest
from g6.harness import investigator as inv

ROOT = 'C:/Review/Person Name/project'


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


@pytest.mark.parametrize('tail', [' and t:probe', ' and C:relative', '\nthen t:probe'])
def test_file_url_before_drive_relative_prose_is_masked(monkeypatch, tail):
    url = 'file:///' + ROOT
    assert full(url2pathname(url[5:])) == ROOT
    text = url + tail
    observed = surfaces(monkeypatch, 'C:/scratch', ROOT, text)
    assert all(value == 'file:///[LOCAL PATH]' + tail for value in observed.values()), observed


@pytest.mark.parametrize('prefix', ['file:///', ''])
def test_control_file_url_without_later_drive_token(monkeypatch, prefix):
    text = prefix + ROOT + ' and probe'
    expected = prefix + '[LOCAL PATH] and probe'
    assert set(surfaces(monkeypatch, 'C:/scratch', ROOT, text).values()) == {expected}


@pytest.mark.parametrize('prefix', [
    '//?/C:/unrelated', '//./C:/unrelated',
    '//?/GLOBALROOT/Device/unrelated', 'file:///C:/unrelated',
])
@pytest.mark.parametrize('separator', [' and ', '\n'])
def test_rooted_path_after_namespace_or_url_is_masked(monkeypatch, prefix, separator):
    # The later spelling is independently a workspace-drive rooted path.
    rooted = '/Review/Person Name/project'
    assert full('C:' + rooted) == ROOT
    text = prefix + separator + rooted
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): the unrelated prefix stays visible, so the field is withheld whole.
    expected = inv.WITHHELD_FIELD
    observed = surfaces(monkeypatch, 'C:/scratch', ROOT, text)
    assert set(observed.values()) == {expected}, observed


def test_control_rooted_path_after_ordinary_path_is_masked(monkeypatch):
    text = 'C:/unrelated and /Review/Person Name/project'
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): `C:/unrelated` stays visible, so the field is withheld whole.
    assert set(surfaces(monkeypatch, 'C:/scratch', ROOT, text).values()) == {inv.WITHHELD_FIELD}


@pytest.mark.parametrize('spelling', ['review-relative-scratch', './review-relative-scratch',
                                      'unused/../review-relative-scratch'])
def test_absolute_spelling_of_relative_workspace_is_masked(monkeypatch, spelling):
    workspace = Path(spelling)
    concrete = full(str(workspace))
    assert concrete == os.path.abspath(workspace).replace('\\', '/')
    observed = surfaces(monkeypatch, workspace, 'C:/repo', 'Used ' + concrete)
    assert set(observed.values()) == {'Used [LOCAL PATH]'}, observed


def test_control_absolute_workspace_spelling_is_masked(monkeypatch):
    workspace = Path(os.path.abspath('review-relative-scratch'))
    observed = surfaces(monkeypatch, workspace, 'C:/repo', 'Used ' + workspace.as_posix())
    assert set(observed.values()) == {'Used [LOCAL PATH]'}


@pytest.mark.parametrize('root', ['C:/Review /Person Name/project',
                                 '//server /share/project', '//server/share /project'])
def test_known_root_with_intermediate_trailing_space_is_masked(monkeypatch, root):
    # Windows preserves this intermediate space, including inside UNC anchors.
    assert full(root).lower() == root.lower()
    observed = surfaces(monkeypatch, root, 'C:/repo', 'Used ' + root)
    assert set(observed.values()) == {'Used [LOCAL PATH]'}, observed


def test_control_known_root_with_internal_space_is_masked(monkeypatch):
    root = 'C:/Review Name/Person Name/project'
    assert set(surfaces(monkeypatch, root, 'C:/repo', 'Used ' + root).values()) == {'Used [LOCAL PATH]'}


@pytest.mark.parametrize('workspace', ['C:/junction-spelling', 'Q:/subst-spelling',
                                      '//server/share/scratch', '/scratch', 'relative-scratch'])
def test_control_workspace_drive_is_lexical_and_object_preserved(monkeypatch, workspace):
    # Synthetic junction/subst spellings: no link or drive is created or queried.
    workspace = Path(workspace)
    guarded = {workspace, Path(os.path.abspath(workspace))}
    def guard(original):
        def checked(path, *args, **kwargs):
            if isinstance(path, (str, bytes, os.PathLike)) and Path(os.fsdecode(path)) in guarded:
                raise AssertionError('workspace lookup: ' + original.__qualname__)
            return original(path, *args, **kwargs)
        return checked
    with monkeypatch.context() as protection:
        protection.setattr(Path, 'resolve', guard(Path.resolve))
        protection.setattr(os.path, 'realpath', guard(os.path.realpath))
        protection.setattr(os, 'stat', guard(os.stat))
        observed = surfaces(monkeypatch, workspace, ROOT, 'plain')
    assert set(observed.values()) == {'plain'}


@pytest.mark.parametrize('workspace', ['C:/scratch', 'Q:/subst-spelling',
                                      '//server/share/scratch', 'relative-scratch'])
@pytest.mark.parametrize('branch', ['admission', 'inventory-refusal'])
def test_control_investigate_threads_workspace_drive_to_both_refusal_paths(monkeypatch, workspace, branch):
    workspace = Path(workspace)
    drive = Path(os.path.abspath(workspace)).drive
    drive = drive if len(drive) == 2 and drive[1] == ':' else None
    calls = []
    inventories = []
    def inventory(*args):
        inventories.append(args)
        if branch == 'inventory-refusal' and len(inventories) == 2:
            raise ValueError('synthetic refused inventory')
        return {}
    def admit(*args):
        calls.append(('admission', args[-1]))
        return [], False
    def refuse(*args, **kwargs):
        calls.append(('inventory-refusal', kwargs['workspace_drive']))
    monkeypatch.setattr(inv, '_workspace', lambda *a: nullcontext(workspace))
    monkeypatch.setattr(inv, '_inventory', inventory)
    monkeypatch.setattr(inv, '_prepare', lambda *a: ('plain', ''))
    monkeypatch.setattr(inv, '_context', lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, '_admit', admit)
    monkeypatch.setattr(inv, '_refuse', refuse)
    report = inv.investigate(SimpleNamespace(repo=Path(ROOT)), 'plain',
        session_factory=inv.SessionFactory({'codex': lambda: inv.ScriptedSession([])}),
        budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    assert calls == [(branch, drive)], (calls, report.stop_reason)


def test_control_admission_threads_explicit_drive_to_refuse(monkeypatch):
    calls = []
    monkeypatch.setattr(inv, '_refuse', lambda *args, **kwargs: calls.append(kwargs['workspace_drive']))
    accepted, edited = inv._admit(Path('Q:/scratch'), {'old.py': 'old'}, {},
        inv.InvestigationReport(), 1, set(), set(), ('Q:/scratch', ROOT), workspace_drive='Q:')
    assert edited and accepted == [] and calls == ['Q:']
