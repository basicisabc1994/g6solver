"""Review 2 of PR #55: the root's final path is a second, later path-name resolution.

file_sources compares the read handle's final path with the final path of a NEW handle opened on the root
afterwards, and then checks the root's link walk (repository_source, contained) and the file's lstat identity at
three further moments. A root that is a junction to an outside folder at the read, at the root-final-path moment
and at the lstat, but a real folder at the two link walks, binds outside bytes to the root's repository source.
Real files, real junctions; the hooks only time the swaps, they fabricate no stat, path or read result.
"""
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud, consent_callers, semantic, storage
from g6.core.llm import FakeLLM
from g6.grounding.retrieval import TextRetriever

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows junctions')

PLANTED = 'ledger external origin 5531'
INSIDE = 'ledger inside origin 2211'


def transport(monkeypatch, roots, provider='endpoint:' + 'a' * 64):
    caller = FakeLLM(default='{"value":["0"]}')
    destination = consent_callers.destination
    monkeypatch.setattr(consent_callers, 'destination', lambda c:
        SimpleNamespace(local=False, provider=provider) if c is caller else destination(c))
    grants = {'model_inputs', *(cloud.repository_source(r) for r in roots)}
    monkeypatch.setattr(cloud, 'is_granted', lambda source, recipient: source in grants and recipient == provider)
    sent = []
    def complete(system, user, **kwargs):
        sent.append(user)
        return '{"value":["0"]}'
    monkeypatch.setattr(consent_callers, 'guard', lambda c: SimpleNamespace(complete=complete))
    return caller, sent


def junction(link, target):
    import _winapi
    try:
        _winapi.CreateJunction(str(target), str(link))
    except OSError as error:
        pytest.skip(f'sandbox-limited: {error}')


@pytest.mark.parametrize('mode', ['race', 'stable-junction', 'stable-real'])
def test_root_final_path_cannot_be_taken_from_a_swapped_root(real_files, monkeypatch, mode):
    repo, outside, parked = real_files / 'repo', real_files / 'outside', real_files / 'parked'
    repo.mkdir()
    outside.mkdir()
    (repo / 'note.md').write_text(INSIDE, encoding='utf-8')
    (outside / 'note.md').write_text(PLANTED, encoding='utf-8')
    caller, sent = transport(monkeypatch, (repo,))   # the user grants the real repository folder

    def to_junction():
        if not repo.is_junction():
            repo.rename(parked)
            junction(repo, outside)

    def to_real():
        if repo.is_junction():
            os.rmdir(repo)
            parked.rename(repo)

    stage = 0
    if mode == 'race':
        boundary, root_final, contained = cloud.boundary_sources, semantic._root_final_path, storage.contained

        def boundary_hook(*a, **k):
            nonlocal stage
            if stage == 0 and k.get('directories'):
                to_real()          # repository_source(root) walks a real folder
                stage = 1
            return boundary(*a, **k)

        def root_final_hook(root):
            nonlocal stage
            if stage == 1:
                to_junction()      # the root's final path is the outside folder
                stage = 2
            return root_final(root)

        def contained_hook(root, raw, **k):
            nonlocal stage
            if stage == 2:
                to_real()          # contained(refuse_links=True) walks a real folder
                try:
                    return contained(root, raw, **k)
                finally:
                    to_junction()  # the final os.lstat goes through the junction again
                    stage = 3
            return contained(root, raw, **k)

        monkeypatch.setattr(cloud, 'boundary_sources', boundary_hook)
        monkeypatch.setattr(semantic, '_root_final_path', root_final_hook)
        monkeypatch.setattr(storage, 'contained', contained_hook)
    if mode != 'stable-real':
        to_junction()              # the read itself goes through a junction to the outside folder
    try:
        with semantic.request(llm=caller) as scope:
            retriever = TextRetriever.from_folder(repo, patterns=('note.md',))
            to_real()
            found = retriever.search('ledger')
        assert found
        if mode == 'race':
            assert stage >= 2      # the root's final path was taken through the swapped-in junction
        if mode == 'stable-real':
            assert len(sent) == 1 and '2211' in sent[0] and '5531' not in sent[0]
        else:
            assert found[0].text == PLANTED
            assert not sent, (f'outside bytes reached the cloud transport under only the repository grant: '
                              f'{sent}; origins={retriever._origins}')
            assert scope.mechanisms[-1]['reason'] == 'consent not given'
    finally:
        to_real()
