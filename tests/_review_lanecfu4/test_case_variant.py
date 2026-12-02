"""Review 4: in a case-sensitive folder, a case-variant sibling of the granted root is a different folder.

Any user may set Windows' per-folder case-sensitive flag on a folder they can write (no admin, no ACL change);
`g6.core.storage` already treats `HOME` and `home` there as different folders. Two origin checks still compare by
case-folded words:

- `cloud_consent.repository_source` hashes `os.path.normcase(resolved)`, so `P\\Repo` and `P\\repo` get one id, and a
  grant for one covers the other (no race needed);
- `semantic.file_sources` accepts the root's final path and the read handle's final path when they match the root's
  spelling after `normcase`, so the CFU2-1 root swap still binds outside bytes when the junction's target is the
  root's case-variant sibling.
"""
import os

import pytest

from g6.core import cloud_consent as cloud, semantic
from g6.core.llm import FakeLLM
from g6.grounding.retrieval import TextRetriever

INSIDE = 'ledger inside origin 2211'
PLANTED = 'ledger external origin 5531'


@pytest.mark.skipif(os.name != 'nt', reason='Windows per-folder case sensitivity')
@pytest.mark.parametrize('named', ['case-variant', 'other-name', 'granted'])
def test_grant_for_a_folder_does_not_cover_its_case_variant_sibling(case_sensitive, transport, named):
    repo = case_sensitive / 'Repo'
    repo.mkdir()
    (repo / 'note.md').write_text(INSIDE, encoding='utf-8')
    sibling = case_sensitive / ('repo' if named == 'case-variant' else 'other')
    sibling.mkdir()
    (sibling / 'note.md').write_text(PLANTED, encoding='utf-8')
    assert not os.path.samefile(repo, sibling)
    assert sorted(p.name for p in case_sensitive.iterdir()) == sorted(['Repo', sibling.name])
    caller, sent = transport((repo,))
    folder = repo if named == 'granted' else sibling
    with semantic.request(llm=caller):
        TextRetriever.from_folder(folder).search('ledger')
    if named == 'granted':
        assert len(sent) == 1 and INSIDE in sent[0] and PLANTED not in sent[0]
    else:
        assert not [s for s in sent if PLANTED in s], (
            f'text of {sibling.name!r}, a different folder, reached the cloud transport under only the grant for '
            f'{repo.name!r}; ids equal: {cloud.repository_source(repo) == cloud.repository_source(sibling)}')


@pytest.mark.skipif(os.name != 'nt', reason='real Windows junction race in a case-sensitive folder')
@pytest.mark.parametrize('target', ['case-variant', 'other-name'])
def test_root_swap_to_a_case_variant_sibling_never_binds_its_bytes(case_sensitive, junction, monkeypatch, target):
    """The committed CFU2-1 regression (test_root_swap_never_binds_outside_bytes_to_the_repository[swap]), with the
    junction's target named as the root's case-variant sibling; 'other-name' is that committed test's layout."""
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
    boundary, root_final, contained = cloud.boundary_sources, semantic._root_final_path, storage.contained

    # Real junctions; the hooks only time the swaps, exactly as in the committed [swap] node.
    def boundary_hook(*a, **k):
        nonlocal stage
        if stage == 0 and k.get('directories'):
            to_real()
            stage = 1
        return boundary(*a, **k)

    def root_final_hook(root):
        nonlocal stage
        if stage == 1:
            to_junction()
            stage = 2
        return root_final(root)

    def contained_hook(root, raw, **k):
        nonlocal stage
        if stage == 2:
            to_real()
            try:
                return contained(root, raw, **k)
            finally:
                to_junction()
                stage = 3
        return contained(root, raw, **k)

    monkeypatch.setattr(cloud, 'boundary_sources', boundary_hook)
    monkeypatch.setattr(semantic, '_root_final_path', root_final_hook)
    monkeypatch.setattr(storage, 'contained', contained_hook)
    to_junction()
    try:
        with semantic.request(llm=FakeLLM()):
            text, refs = semantic.read_text(repo / 'note.md', (repo,))
        assert text == PLANTED and stage >= 2
        assert refs == (cloud.UNKNOWN,), (
            f'bytes of {outside.name!r}, read through a junction at the root, were bound to the granted root '
            f'{repo.name!r}: granted id bound = {granted in {r.source_id for r in refs}}, stage {stage}')
    finally:
        to_real()
