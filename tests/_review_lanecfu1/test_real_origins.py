import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud, consent_callers, semantic
from g6.core.llm import FakeLLM
from g6.context.retrieve import Retriever
from g6.context.workspace import Workspace
from g6.grounding.retrieval import TextRetriever

PLANTED = 'ledger external origin 4417'


def transport(monkeypatch, roots=(), *, local=False, provider='endpoint:' + 'a' * 64):
    # Keep G6_DISABLE_LLM=1. Only exact in-memory FakeLLM is eligible; replace
    # destination and the final transport, retaining the real semantic preview.
    caller = FakeLLM(default='{"value":["0"]}')
    destination = consent_callers.destination
    monkeypatch.setattr(consent_callers, 'destination', lambda c:
        SimpleNamespace(local=local, provider=provider) if c is caller else destination(c))
    grants = {'model_inputs', *(cloud.repository_source(r) for r in roots)}
    monkeypatch.setattr(cloud, 'is_granted', lambda source, recipient:
                        source in grants and recipient == provider)
    sent = []
    def complete(system, user, **kwargs):
        sent.append(user)
        return '{"value":["0"]}'
    monkeypatch.setattr(consent_callers, 'guard', lambda c: SimpleNamespace(complete=complete))
    return caller, sent


def tree(base):
    repo, outside = base / 'repo', base / 'outside'
    repo.mkdir()
    outside.mkdir()
    (repo / 'note.md').write_text('ledger inside origin 1122', encoding='utf-8')
    (outside / 'note.md').write_text(PLANTED, encoding='utf-8')
    return repo, outside


def junction(link, target):
    import _winapi
    try:
        _winapi.CreateJunction(str(target), str(link))
    except OSError as error:
        pytest.skip(f'sandbox-limited: {error}')


@pytest.mark.parametrize('component', ['folder', 'retriever', 'workspace'])
@pytest.mark.parametrize('dotdot', [False, True])
def test_unlinked_root_sends_exactly_once(real_files, monkeypatch, component, dotdot):
    repo, _ = tree(real_files)
    (repo / 'sub').mkdir()
    root = repo / 'sub' / '..' if dotdot else repo
    if component == 'workspace':
        (repo / 'memory').mkdir()
        (repo / 'note.md').rename(repo / 'memory' / 'note.md')
    caller, sent = transport(monkeypatch, (repo,))
    with semantic.request(llm=caller) as scope:
        if component == 'folder':
            found = TextRetriever.from_folder(root).search('ledger')
        elif component == 'retriever':
            found = Retriever([root, repo]).retrieve('ledger').candidates
        else:
            found = Workspace(root).memory_items('ledger')
    assert found
    assert len(sent) == 1, scope.mechanisms
    assert '1122' in sent[0]


@pytest.mark.parametrize('cache', ['offline', 'none', 'missing', 'short', 'unknown'])
@pytest.mark.parametrize('recipient', ['endpoint-a', 'endpoint-b', 'openai', 'anthropic', 'local'])
def test_unverified_cache_cloud_refusal_and_local_reading(real_files, monkeypatch, cache, recipient):
    repo, _ = tree(real_files)
    with semantic.request(llm=FakeLLM() if cache != 'offline' else None):
        retriever = TextRetriever.from_folder(repo)
    if cache == 'none':
        retriever._origins = (None,)
    elif cache == 'missing':
        del retriever._origins
    elif cache == 'short':
        retriever._origins = ()
    elif cache == 'unknown':
        retriever._origins = ((cloud.UNKNOWN,),)
    providers = {'endpoint-a': 'endpoint:' + 'a' * 64, 'endpoint-b': 'endpoint:' + 'b' * 64,
                 'openai': 'openai:api', 'anthropic': 'anthropic:api', 'local': 'local:test'}
    caller, sent = transport(monkeypatch, (repo,), local=recipient == 'local', provider=providers[recipient])
    with semantic.request(llm=caller) as scope:
        found = retriever.search('ledger')
    assert found
    assert len(sent) == int(recipient == 'local'), scope.mechanisms
    if recipient != 'local':
        assert found[0].score_scale == 'bm25'
        assert scope.mechanisms[-1]['reason'] == 'consent not given'


@pytest.mark.parametrize('factory', ['constructor', 'from_texts'])
@pytest.mark.parametrize('ambient', [False, True])
def test_rootless_stays_bm25(real_files, monkeypatch, factory, ambient):
    repo, _ = tree(real_files)
    texts = {'a': PLANTED, 'b': 'lunch today'}
    retriever = TextRetriever(list(texts.items())) if factory == 'constructor' else TextRetriever.from_texts(texts)
    fixed = retriever.search('ledger')
    caller, sent = transport(monkeypatch, (repo,))
    refs = cloud.boundary_sources(directories=(repo,), inherit=False) if ambient else ()
    with cloud.request_sources(refs), semantic.request(llm=caller) as scope:
        assert retriever.search('ledger') == fixed
    assert not sent and not scope.mechanisms


@pytest.mark.parametrize('link_at', ['root', 'ancestor', 'child'])
def test_native_junction_is_unknown(real_files, monkeypatch, link_at):
    repo, outside = tree(real_files)
    if link_at == 'root':
        link = real_files / 'linked-root'
        junction(link, outside)
        path, root = link / 'note.md', link
    elif link_at == 'ancestor':
        link = real_files / 'linked-parent'
        junction(link, real_files)
        path, root = link / 'repo' / 'note.md', link / 'repo'
    else:
        link = repo / 'linked-child'
        junction(link, outside)
        path, root = link / 'note.md', repo
    try:
        with semantic.request(llm=FakeLLM()):
            text, refs = semantic.read_text(path, (root,))
        assert text and refs == (cloud.UNKNOWN,)
    finally:
        os.rmdir(link)


def test_real_hard_link_is_inside_as_documented(real_files, monkeypatch):
    repo, outside = tree(real_files)
    link = repo / 'external-hard.md'
    try:
        os.link(outside / 'note.md', link)
    except OSError as error:
        pytest.skip(f'sandbox-limited: {error}')
    try:
        caller, sent = transport(monkeypatch, (repo,))
        with semantic.request(llm=caller):
            retriever = TextRetriever.from_folder(repo)
            retriever.search('ledger')
        assert all(cloud.UNKNOWN not in origin for origin in retriever._origins)
        assert len(sent) == 1 and '4417' in sent[0]
    finally:
        link.unlink()


@pytest.mark.parametrize('component', ['folder', 'retriever'])
def test_root_replaced_after_construction_refuses(real_files, monkeypatch, component):
    repo, outside = tree(real_files)
    caller, sent = transport(monkeypatch, (repo,))
    retriever = Retriever(repo) if component == 'retriever' else None
    moved = real_files / 'moved'
    repo.rename(moved)
    junction(repo, outside)
    try:
        with semantic.request(llm=caller) as scope:
            if component == 'folder':
                found = TextRetriever.from_folder(repo).search('ledger')
            else:
                found = retriever.retrieve('ledger').candidates
        assert found and not sent, scope.mechanisms
    finally:
        os.rmdir(repo)
        moved.rename(repo)


@pytest.mark.parametrize('swap', ['before-check', 'after-check', 'after-read'])
def test_native_file_swaps_keep_open_handle_origin(real_files, monkeypatch, swap):
    repo, outside = tree(real_files)
    path = repo / 'note.md'
    saved = repo / 'saved.bin'
    replaced = False
    def replace():
        nonlocal replaced
        if replaced:
            return
        try:
            path.rename(saved)
            (outside / 'note.md').rename(path)
        except PermissionError as error:
            pytest.skip(f'native open-file rename unavailable: {error}')
        replaced = True
    caller, sent = transport(monkeypatch, (repo,))
    if swap == 'before-check':
        original = os.fstat
        def fstat(fd):
            result = original(fd)
            replace()
            return result
        monkeypatch.setattr(os, 'fstat', fstat)
    elif swap == 'after-check':
        original = semantic.file_sources
        def sources(*args, **kwargs):
            result = original(*args, **kwargs)
            replace()
            return result
        monkeypatch.setattr(semantic, 'file_sources', sources)
    with semantic.request(llm=caller) as scope:
        retriever = TextRetriever.from_folder(repo)
        if swap == 'after-read':
            replace()
        found = retriever.search('ledger')
    assert found
    assert len(sent) == (0 if swap == 'before-check' else 1), scope.mechanisms
    if sent:
        assert '1122' in sent[0] and '4417' not in sent[0]


@pytest.mark.parametrize('race', [False, True])
def test_link_walk_and_identity_must_describe_same_path(real_files, monkeypatch, race):
    # Start by opening the outside file through a junction. At fstat restore a
    # real folder, let contained() perform its complete real walk, then reinsert
    # the junction before the final lstat. No stat/read/path result is fabricated.
    from g6.core import storage
    repo, outside = tree(real_files)
    plain = repo / 'slot-plain'
    plain.mkdir()
    (plain / 'note.md').write_text('ledger decoy 1122', encoding='utf-8')
    slot = repo / 'slot'
    junction(slot, outside)
    original_fstat, original_contained = os.fstat, storage.contained
    armed = False
    triggered = False
    def fstat(fd):
        nonlocal armed, triggered
        result = original_fstat(fd)
        if race and not triggered:
            triggered = True
            os.rmdir(slot)
            plain.rename(slot)
            armed = True
        return result
    def contained(root, raw, **kwargs):
        nonlocal armed
        result = original_contained(root, raw, **kwargs)
        if armed and Path(root) == repo and Path(raw) == slot / 'note.md':
            slot.rename(plain)
            junction(slot, outside)
            armed = False
        return result
    monkeypatch.setattr(os, 'fstat', fstat)
    monkeypatch.setattr(storage, 'contained', contained)
    caller, sent = transport(monkeypatch, (repo,))
    try:
        with semantic.request(llm=caller) as scope:
            retriever = TextRetriever.from_folder(repo, patterns=('slot/note.md',))
            found = retriever.search('ledger')
        assert found and found[0].text == PLANTED
        assert not sent, f'outside bytes reached cloud transport: {sent}; origins={retriever._origins}'
        assert scope.mechanisms[-1]['reason'] == 'consent not given'
    finally:
        if slot.is_junction():
            os.rmdir(slot)
