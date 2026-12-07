"""Review 1 of semantic seam follow-up 2 (684bdd6c).

- A drive root (``C:\\``) as the repository root: the new prefix check asks the read handle's final path to start
  with ``root_final + os.sep``; a drive root's final path already ends with a separator, so the prefix is ``C:\\\\``
  and no file can match. 60e0fada bound such files; 684bdd6c reads them UNKNOWN (over-refusal regression).
- Probes that pin the new prefix check (both pass at 684bdd6c; each fails when the check is removed).
"""
import os
import stat
from pathlib import Path

import pytest

from g6.core import cloud_consent as cloud, semantic
from g6.core.llm import FakeLLM

INSIDE = 'ledger inside origin 7101'
PLANTED = 'ledger external origin 7102'


def _no_reparse_on(path):
    for step in (*reversed(path.parents), path):
        if getattr(os.lstat(step), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            pytest.skip(f'a reparse point on the fixture path: {step}')


@pytest.mark.parametrize('root', ['drive-root', 'parent-control'])
def test_a_file_under_a_drive_root_binds_to_that_root(real_files, root):
    note = real_files / 'note.md'
    note.write_text(INSIDE, encoding='utf-8')
    _no_reparse_on(note)
    anchor = Path(note.anchor) if root == 'drive-root' else real_files
    with semantic.request(llm=FakeLLM()):
        text, refs = semantic.read_text(note, (anchor,))
    assert text == INSIDE
    assert {r.source_id for r in refs} == {cloud.repository_source(anchor)}, (
        f'a file under the root {str(anchor)!r} read UNKNOWN: refs {[r.source_id for r in refs]}')


@pytest.mark.skipif(os.name != 'nt', reason='Windows per-folder case sensitivity')
@pytest.mark.parametrize('second', ['case-variant', 'other-name'])
def test_second_root_named_as_a_case_variant_never_takes_the_first_roots_grant(case_sensitive, transport, second):
    """No race: two roots P\\Repo (granted) and P\\repo (not granted). pathlib's case-insensitive is_relative_to
    puts P\\repo\\note.md under P\\Repo, so only the raw prefix check keeps Repo's grant off repo's bytes."""
    repo = case_sensitive / 'Repo'
    other = case_sensitive / ('repo' if second == 'case-variant' else 'other')
    repo.mkdir()
    other.mkdir()
    (repo / 'note.md').write_text(INSIDE, encoding='utf-8')
    (other / 'note.md').write_text(PLANTED, encoding='utf-8')
    caller, sent = transport((repo,))
    with semantic.request(llm=caller):
        text, refs = semantic.read_text(other / 'note.md', (repo, other))
    assert text == PLANTED
    assert cloud.repository_source(repo) not in {r.source_id for r in refs}
    assert {r.source_id for r in refs} == {cloud.repository_source(other)}


@pytest.mark.skipif(os.name != 'nt', reason='real Windows junction race in a case-sensitive folder')
@pytest.mark.parametrize('target', ['case-variant', 'other-name'])
def test_junction_at_the_read_and_real_root_at_its_final_path_never_binds(case_sensitive, junction, monkeypatch,
                                                                          target):
    """The reverse of review 4's RV4-1 timing: a junction at the read and at the closing lstat, the real root at
    boundary_sources, _root_final_path and contained. Only the raw prefix check sees the read went elsewhere."""
    from g6.core import storage

    repo, parked = case_sensitive / 'Repo', case_sensitive / 'parked'
    outside = case_sensitive / ('repo' if target == 'case-variant' else 'outside')
    repo.mkdir()
    outside.mkdir()
    (repo / 'note.md').write_text(INSIDE, encoding='utf-8')
    (outside / 'note.md').write_text(PLANTED, encoding='utf-8')
    granted = cloud.repository_source(repo)

    def to_junction():
        if not repo.is_junction():
            repo.rename(parked)
            junction(repo, outside)

    def to_real():
        if repo.is_junction():
            os.rmdir(repo)
            parked.rename(repo)

    stage = 0
    boundary, contained = cloud.boundary_sources, storage.contained

    def boundary_hook(*a, **k):
        nonlocal stage
        if stage == 0 and k.get('directories'):
            to_real()
            stage = 1
        return boundary(*a, **k)

    def contained_hook(root, raw, **k):
        nonlocal stage
        if stage == 1 and Path(raw).name == 'note.md':
            try:
                return contained(root, raw, **k)
            finally:
                to_junction()
                stage = 2
        return contained(root, raw, **k)

    monkeypatch.setattr(cloud, 'boundary_sources', boundary_hook)
    monkeypatch.setattr(storage, 'contained', contained_hook)
    to_junction()
    try:
        with semantic.request(llm=FakeLLM()):
            text, refs = semantic.read_text(repo / 'note.md', (repo,))
        assert text == PLANTED
        assert refs == (cloud.UNKNOWN,), (
            f'bytes of {outside.name!r} bound to the granted root: granted id bound = '
            f'{granted in {r.source_id for r in refs}}, stage {stage}')
    finally:
        to_real()
