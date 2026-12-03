# SPDX-License-Identifier: Apache-2.0
"""Read-bound origins: real handles, owned scratch directories and no live transport."""
import os
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud, semantic
from g6.core.llm import FakeLLM
from g6.grounding.retrieval import TextRetriever

HERE = Path(__file__).absolute()
ROOT = HERE.parent
OTHER = ROOT / 'test_semantic_repair2.py'


@pytest.fixture
def origin_files():
    # Ordinary, owned scratch directories avoid pytest's owner-only ACL fixture.
    from uuid import uuid4

    base = ROOT.parents[1] / '.build' / 'tmp' / uuid4().hex
    base.mkdir(parents=True)
    return base


@pytest.mark.skipif(os.name != 'nt', reason='real Windows junction race')
def test_junction_swap_cannot_join_separate_containment_and_identity_walks(origin_files, monkeypatch):
    import _winapi
    from g6.core import storage

    repo, outside = origin_files / 'repo', origin_files / 'outside'
    repo.mkdir()
    outside.mkdir()
    planted = 'ledger external handle origin'
    (outside / 'note.md').write_text(planted, encoding='utf-8')
    plain, slot = repo / 'plain', repo / 'slot'
    plain.mkdir()
    (plain / 'note.md').write_text('ledger decoy', encoding='utf-8')

    def junction():
        try:
            _winapi.CreateJunction(str(outside), str(slot))
        except OSError as error:
            pytest.skip(f'sandbox-limited: {error}')

    junction()
    original_fstat, original_contained = os.fstat, storage.contained
    triggered = armed = False

    def fstat(fd):
        nonlocal triggered, armed
        result = original_fstat(fd)
        if not triggered:
            triggered = armed = True
            os.rmdir(slot)
            plain.rename(slot)
        return result

    def contained(root, raw, **kwargs):
        nonlocal armed
        result = original_contained(root, raw, **kwargs)
        if armed and Path(root) == repo and Path(raw) == slot / 'note.md':
            slot.rename(plain)
            junction()
            armed = False
        return result

    monkeypatch.setattr(os, 'fstat', fstat)
    monkeypatch.setattr(storage, 'contained', contained)
    try:
        with semantic.request(llm=FakeLLM()):
            text, refs = semantic.read_text(slot / 'note.md', (repo,))
        assert triggered and text == planted
        assert refs == (cloud.UNKNOWN,)
    finally:
        if slot.is_junction():
            os.rmdir(slot)


def junction_or_skip(link, target):
    import _winapi

    try:
        _winapi.CreateJunction(str(target), str(link))
    except OSError as error:
        pytest.skip(f'sandbox-limited: {error}')


@pytest.mark.skipif(os.name != 'nt', reason='real Windows junction race')
@pytest.mark.parametrize('mode', ['swap', 'junction-root'])
def test_root_swap_never_binds_outside_bytes_to_the_repository(origin_files, monkeypatch, mode):
    from g6.core import storage

    repo, outside, parked = origin_files / 'repo', origin_files / 'outside', origin_files / 'parked'
    repo.mkdir()
    outside.mkdir()
    planted = 'ledger external root origin'
    (repo / 'note.md').write_text('ledger inside', encoding='utf-8')
    (outside / 'note.md').write_text(planted, encoding='utf-8')
    granted = cloud.repository_source(repo)

    def to_junction():
        if not repo.is_junction():
            repo.rename(parked)
            junction_or_skip(repo, outside)

    def to_real():
        if repo.is_junction():
            os.rmdir(repo)
            parked.rename(repo)

    stage = 0
    if mode == 'swap':
        # Real junctions; the hooks only time the swaps: a real folder for the two link walks, the junction for the
        # read, the root's final path and the closing lstat.
        boundary, root_final, contained = cloud.boundary_sources, semantic._root_final_path, storage.contained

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
        assert text == planted
        assert granted not in {getattr(ref, 'source_id', None) for ref in refs}
        assert refs == (cloud.UNKNOWN,)
        assert mode != 'swap' or stage >= 2
    finally:
        to_real()


@pytest.mark.skipif(os.name != 'nt', reason='Windows directory handles')
def test_root_final_path_follows_a_junction_root(origin_files):
    target, link = origin_files / 'target', origin_files / 'link'
    target.mkdir()
    junction_or_skip(link, target)
    try:
        assert (os.path.normcase(semantic._root_final_path(link))
                == os.path.normcase(semantic._root_final_path(target)))
    finally:
        os.rmdir(link)


@pytest.mark.skipif(os.name != 'nt', reason='Windows directory handles')
def test_unavailable_root_handle_is_never_queried(origin_files, monkeypatch):
    monkeypatch.setattr(semantic, '_windows_final_path', lambda handle: pytest.fail('queried an invalid root handle'))
    with pytest.raises(OSError):
        semantic._root_final_path(origin_files / 'missing')


@pytest.mark.skipif(os.name != 'nt', reason='Windows handle count')
def test_root_directory_handle_is_closed(origin_files):
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetProcessHandleCount.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))

    def handles():
        count = wintypes.DWORD()
        assert kernel.GetProcessHandleCount(kernel.GetCurrentProcess(), ctypes.byref(count))
        return count.value

    semantic._root_final_path(origin_files)
    before = handles()
    for _ in range(200):
        semantic._root_final_path(origin_files)
    assert handles() - before < 100


@pytest.mark.skipif(os.name != 'nt', reason='Windows alternate data stream')
def test_stream_inside_the_root_is_refused_by_the_containment_walk(origin_files):
    # The handle path and identity of a file's stream agree with its spelling; only the containment walk's name gate
    # refuses a ':' below the root.
    stream = Path(str(origin_files / 'note.md') + ':s')
    (origin_files / 'note.md').write_text('ledger', encoding='utf-8')
    stream.write_text('ledger stream', encoding='utf-8')
    with semantic.request(llm=FakeLLM()):
        text, refs = semantic.read_text(stream, (origin_files,))
    assert text == 'ledger stream' and refs == (cloud.UNKNOWN,)


def test_identity_mismatch_alone_gives_unknown(origin_files, monkeypatch):
    # A supplied observation: the handle's identity differs from the name's while every path check agrees.
    path = origin_files / 'note.md'
    path.write_text('ledger', encoding='utf-8')
    original = os.fstat

    def fstat(fd):
        found = tuple(original(fd))
        return os.stat_result((found[0], found[1] + 1, *found[2:]))

    monkeypatch.setattr(os, 'fstat', fstat)
    with semantic.request(llm=FakeLLM()):
        text, refs = semantic.read_text(path, (origin_files,))
    assert text == 'ledger' and refs == (cloud.UNKNOWN,)


LIMIT = ("Limit: the root's final path is taken once, after the read, from a handle on the root directory, and must "
         "name the root's own spelling exactly (normalized, with the extended-length prefix removed, folding only "
         "the drive letter on Windows); for any caller passing an unresolved root, a root spelled in a case other than its "
         "on-disk case reads UNKNOWN. Aliased root spellings (8.3 name, subst drive, junction), \\\\?\\UNC\\, \\\\?\\ and "
         "volume-GUID root spellings read UNKNOWN. The read handle's raw normalized final path must start with the "
         "root's final path with a trailing os.sep (using an existing separator as it is), and its case-folded form must equal that path joined with the relative name, "
         "in addition to the "
         "link-refusing walk and identity check; unavailable handle paths or any mismatch give UNKNOWN; this is not "
         "an atomic filesystem snapshot, and hard links inside the root are treated as inside; content_sha256 records "
         "the raw bytes read from that handle.")


def test_file_sources_limit_sentence_is_pinned():
    assert LIMIT in ' '.join(semantic.file_sources.__doc__.split())


def test_file_origin_digest_records_raw_handle_bytes(origin_files):
    import hashlib

    raw = b'ledger\r\ninvalid: \xff\r'
    path = origin_files / 'note.md'
    path.write_bytes(raw)
    with semantic.request(llm=FakeLLM()):
        text, refs = semantic.read_text(path, (origin_files,))
    assert text == 'ledger\ninvalid: \ufffd\n'
    assert len(refs) == 1 and refs[0].recorded
    assert refs[0].source_id == cloud.repository_source(origin_files)
    assert refs[0].content_sha256 == hashlib.sha256(raw).hexdigest()


def folder(monkeypatch, path=HERE, root=ROOT):
    monkeypatch.setattr(Path, 'rglob', lambda *a: iter([path]))
    return TextRetriever.from_folder(root)


def test_offline_cached_text_stays_unknown_when_caller_arrives(monkeypatch):
    retriever = folder(monkeypatch)
    seen = []

    def observe(kind, text, floor, candidates=()):
        seen.extend(cloud.current_sources())
        return SimpleNamespace(value=floor, by='floor')

    monkeypatch.setattr(semantic, 'decide', observe)
    with semantic.request(llm=FakeLLM()):
        assert retriever.search('origin')
    assert cloud.UNKNOWN in seen


@pytest.mark.parametrize('legacy', [False, True])
def test_cached_origin_is_not_reconstructed_from_a_path(monkeypatch, legacy):
    with semantic.request(llm=FakeLLM()):
        retriever = folder(monkeypatch)
    if legacy:
        del retriever._origins
    inquiries = []
    for name in ('resolve', 'absolute'):
        original = getattr(Path, name)

        def observe_path(p, *a, _name=name, _original=original, **k):
            inquiries.append(_name)
            return _original(p, *a, **k)

        monkeypatch.setattr(Path, name, observe_path)
    seen = []

    def observe(kind, text, floor, candidates=()):
        seen.extend(cloud.current_sources())
        return SimpleNamespace(value=floor, by='floor')

    monkeypatch.setattr(semantic, 'decide', observe)
    with semantic.request(llm=FakeLLM()):
        assert retriever.search('origin')
    assert not inquiries
    if legacy:
        assert cloud.UNKNOWN in seen
    else:
        assert seen and cloud.UNKNOWN not in seen


@pytest.mark.parametrize('dotdot', [False, True])
def test_handle_identity_and_normalized_root_are_verified(dotdot):
    root = ROOT / '..' / ROOT.name if dotdot else ROOT
    with semantic.request(llm=FakeLLM()):
        text, refs = semantic.read_text(HERE, (root,))
    assert text == HERE.read_text(encoding='utf-8')
    assert {s.source_id for s in refs} == {cloud.repository_source(ROOT)}


@pytest.mark.parametrize('component', ['retriever', 'folder', 'workspace'])
def test_opened_other_file_is_unknown_even_when_path_is_inside(monkeypatch, component):
    from g6.context.retrieve import Retriever
    from g6.context.workspace import Workspace

    original = Path.open
    monkeypatch.setattr(Path, 'open', lambda p, *a, **k: original(OTHER if p == HERE else p, *a, **k))
    monkeypatch.setattr(Path, 'rglob', lambda *a: iter([HERE]))
    seen = []

    def observe(kind, text, floor, candidates=()):
        seen.extend(cloud.current_sources())
        return SimpleNamespace(value=floor, by='floor')

    monkeypatch.setattr(semantic, 'decide', observe)
    with semantic.request(llm=FakeLLM()):
        if component == 'folder':
            assert TextRetriever.from_folder(ROOT).search('origin')
        elif component == 'retriever':
            retriever = Retriever(ROOT)
            monkeypatch.setattr(retriever, '_files', lambda: ([HERE], False, (), 0))
            assert retriever.retrieve('origin')
        else:
            monkeypatch.setattr(Path, 'glob', lambda *a: iter([HERE]))
            assert Workspace(ROOT)._notes(ROOT, 'memory', 'operational', 'origin', '', 1)
    assert cloud.UNKNOWN in seen


@pytest.mark.parametrize('failure', [OSError, ValueError, RuntimeError])
def test_identity_failure_retains_text_as_unknown(monkeypatch, failure):
    def fail(*a):
        raise failure('supplied identity failure')

    with monkeypatch.context() as patch, semantic.request(llm=FakeLLM()):
        patch.setattr(os, 'fstat', fail)
        text, refs = semantic.read_text(HERE, (ROOT,))
    assert text and refs == (cloud.UNKNOWN,)


def test_offline_read_adds_no_identity_or_absolute_calls(monkeypatch):
    with monkeypatch.context() as patch:
        for name in ('absolute', 'resolve'):
            patch.setattr(Path, name, lambda *a, **k: pytest.fail('offline path inquiry'))
        patch.setattr(os, 'fstat', lambda *a: pytest.fail('offline identity inquiry'))
        text, refs = semantic.read_text(HERE, (ROOT,))
    assert text and refs is None


@pytest.mark.parametrize('ambient', [False, True])
@pytest.mark.parametrize('factory', ['constructor', 'from_texts'])
def test_stored_passages_ignore_ambient_sources(monkeypatch, ambient, factory):
    texts = {'a': 'ledger private stored text', 'b': 'lunch plans'}
    retriever = TextRetriever(list(texts.items())) if factory == 'constructor' else TextRetriever.from_texts(texts)
    fixed = retriever.search('ledger')
    caller = FakeLLM(default='{"value": ["1"]}')
    refs = (cloud.Source.text('model_inputs', 'query', 'ledger'),)
    with (cloud.request_sources(refs) if ambient else nullcontext()), semantic.request(llm=caller) as scope:
        assert retriever.search('ledger') == fixed
    assert not caller.calls and not scope.mechanisms


def test_file_helper_callers_are_inventoried(monkeypatch):
    from tests.s16r1.test_roots import source_sites, SOURCE_SITES

    path = Path('fresh.py')
    monkeypatch.setattr(Path, 'rglob', lambda *a: iter([]))
    monkeypatch.setattr(Path, 'read_text', lambda *a, **k:
                        'from g6.core import semantic\ndef fresh(path, roots):\n    semantic.file_sources(path, roots)\n')
    assert source_sites((path,)) == {'new.fresh'}
    assert 'g6.grounding.retrieval.TextRetriever.from_folder' in SOURCE_SITES

def test_file_sources_without_caller_is_unverified(monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(os, 'fstat', lambda *a: pytest.fail('no caller must not inspect identity'))
        assert semantic.file_sources(HERE, (ROOT,)) is None


def test_engine_excludes_unusable_backend_text_from_readings(monkeypatch):
    from g6._context_engine import _engine as engine
    from g6._context_engine._envelope import SearchRequest
    from tests.knowledge.test_fuse import A, B, C, hits, report, render

    source = 'src-' + '0' * 16
    members = [SimpleNamespace(registration_id=source, passage_ids=(p.id,), uri=p.id) for p in (A, B)]
    store = SimpleNamespace(published=lambda: SimpleNamespace(number=1),
                            registrations=lambda: [SimpleNamespace(id=source, authorisation_revision=1)],
                            use=lambda *a, **k: (members, []))
    monkeypatch.setattr(engine, 'ProjectStore', lambda *a: store)
    monkeypatch.setattr(engine, 'scope_of', lambda *a: ({source}, [], []))
    monkeypatch.setattr(engine, '_route_hits', lambda *a, **k: [(report('sqlite'), hits([A, B, C]), 1)])
    monkeypatch.setattr(engine, 'reread_passage', lambda binding, registration, member, pid, docs:
                        {A.id: A, B.id: B}[pid])
    monkeypatch.setattr(engine, '_source', lambda member, passage:
                        cloud.Source.text('fixture:passages', passage.id, passage.text))
    monkeypatch.setattr(engine, '_item', lambda passage, member, rank, contributions:
                        render(SimpleNamespace(passage=passage), rank, contributions))
    caller = FakeLLM(default='{"value": false}')
    with semantic.request(llm=caller):
        result = engine._fused(SimpleNamespace(binding=None, sources=None, local=True),
                               SearchRequest(query='ledger', top_k=2), clock=lambda: 'supplied')
    assert {i.passage_id for i in result[3].items} == {A.id, B.id}
    assert len(caller.calls) == 1
    assert C.text not in str(caller.calls)

@pytest.mark.parametrize('local', [False, True])
def test_cached_unknown_refuses_cloud_but_reads_locally(monkeypatch, local):
    from g6.core import consent_callers, llm

    retriever = folder(monkeypatch)
    fixed = retriever.search('origin')
    sent = []
    monkeypatch.setattr(cloud, 'is_granted', lambda *a: True)
    monkeypatch.setattr(consent_callers, 'guard', lambda *a: SimpleNamespace(
        complete=lambda *a, **k: sent.append(a) or '{"value": ["0"]}'))
    endpoint = 'http://127.0.0.1:9/v1' if local else 'https://example.invalid/v1'
    caller = llm.OpenAICompatibleCaller('stand-in', base_url=endpoint, api_key='stand-in')
    with semantic.request(llm=caller) as scope:
        found = retriever.search('origin')
    assert len(sent) == int(local)
    assert found
    if not local:
        assert found == fixed
        assert scope.mechanisms[-1]['reason'] == 'consent not given'


@pytest.mark.parametrize('observation', ['ancestor_link', 'file_link', 'hard_link'])
def test_link_walk_observations_are_fail_closed_except_hard_links(monkeypatch, observation):
    original = os.lstat
    target = ROOT if observation == 'ancestor_link' else HERE

    def lstat(path, *a, **k):
        found = original(path, *a, **k)
        if Path(str(path).removeprefix('\\\\?\\')) == target:
            return SimpleNamespace(st_dev=found.st_dev, st_ino=found.st_ino, st_mode=found.st_mode,
                                   st_file_attributes=1024 if observation != 'hard_link' else 0,
                                   st_nlink=2 if observation == 'hard_link' else 1)
        return found

    monkeypatch.setattr(os, 'lstat', lstat)
    with semantic.request(llm=FakeLLM()):
        text, refs = semantic.read_text(HERE, (ROOT,))
    assert text
    assert (cloud.UNKNOWN in refs) == (observation != 'hard_link')


def test_root_normalization_does_not_erase_a_link_step(monkeypatch):
    linked = ROOT / 'supplied-link'
    original = os.lstat
    directory = original(ROOT)

    def lstat(path, *a, **k):
        if Path(str(path).removeprefix('\\\\?\\')) == linked:
            return SimpleNamespace(st_dev=directory.st_dev, st_ino=directory.st_ino,
                                   st_mode=directory.st_mode, st_file_attributes=1024)
        return original(path, *a, **k)

    monkeypatch.setattr(os, 'lstat', lstat)
    with semantic.request(llm=FakeLLM()):
        text, refs = semantic.read_text(HERE, (linked / '..',))
    assert text and refs == (cloud.UNKNOWN,)
