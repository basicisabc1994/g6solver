# SPDX-License-Identifier: Apache-2.0
"""Follow-up 2: grants, empty retrieval pools and surviving over-refusal mutants."""
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from g6.context.retrieve import Retriever
from g6.context.workspace import Workspace
from g6.core import cloud_consent as cloud, consent_callers, semantic
from g6.core.llm import FakeLLM


@pytest.fixture
def lane_files():
    root = Path(__file__).resolve().parents[2] / '.build' / 'tmp' / uuid4().hex
    root.mkdir(parents=True)
    return root


@pytest.fixture
def transport(monkeypatch):
    def make(roots):
        caller = FakeLLM(default='{"value":["0"]}')
        provider = 'endpoint:' + 'a' * 64
        destination = consent_callers.destination
        monkeypatch.setattr(consent_callers, 'destination', lambda c:
                            SimpleNamespace(local=False, provider=provider) if c is caller else destination(c))
        grants = {'model_inputs', *(cloud.repository_source(root) for root in roots)}
        monkeypatch.setattr(cloud, 'is_granted', lambda source, recipient:
                            source in grants and recipient == provider)
        sent = []

        def complete(system, user, **kwargs):
            sent.append(user)
            return '{"value":["0"]}'

        monkeypatch.setattr(consent_callers, 'guard', lambda c: SimpleNamespace(complete=complete))
        return caller, sent
    return make


def test_two_root_file_in_second_root_sends_once(lane_files, transport):
    first, second = lane_files / 'first', lane_files / 'second'
    first.mkdir()
    second.mkdir()
    text = 'ledger second root origin 2424'
    (second / 'note.md').write_text(text, encoding='utf-8')
    caller, sent = transport((first, second))
    with semantic.request(llm=caller):
        found = Retriever((first, second)).retrieve('ledger')
    assert len(sent) == 1 and text in sent[0]
    assert found.candidates


@pytest.mark.parametrize('reader', ['retriever', 'workspace'])
def test_bom_text_is_the_same_under_a_caller(lane_files, reader):
    directory = lane_files if reader == 'retriever' else lane_files / 'memory'
    directory.mkdir(exist_ok=True)
    text = 'ledger BOM origin 4747\r\nsecond line\r'
    (directory / 'note.md').write_text(text, encoding='utf-8-sig', newline='')
    if reader == 'retriever':
        def read():
            return [(h.identity, h.snippet) for h in Retriever(lane_files).retrieve('ledger').candidates]
    else:
        def read():
            return [item.value for item in Workspace(lane_files).memory_items('ledger')]
    offline = read()
    with semantic.request(llm=FakeLLM(default='invalid reply')):
        observed = read()
    assert observed == offline
    assert offline and '\ufeff' not in str(observed)


@pytest.mark.parametrize('reader', ['no-terms', 'no-files', 'no-notes'])
def test_empty_retrieval_pool_keeps_floor_without_sending(lane_files, transport, reader):
    if reader == 'no-notes':
        (lane_files / 'memory' / 'exemplars').mkdir(parents=True)

        def read():
            return Workspace(lane_files).memory_items('ledger')
    else:
        if reader == 'no-terms':
            (lane_files / 'note.md').write_text('ledger inside', encoding='utf-8')

        def read():
            return Retriever(lane_files).retrieve('ab' if reader == 'no-terms' else 'ledger').candidates
    offline = read()
    caller, sent = transport((lane_files,))
    with semantic.request(llm=caller) as scope:
        assert read() == offline
    assert not sent and scope.calls == scope.sends == 0


@pytest.mark.skipif(os.name != 'nt', reason='Windows drive-letter normalization')
def test_repository_id_preserves_folder_case_and_folds_only_drive(lane_files):
    repo = lane_files / 'Repo'
    repo.mkdir()
    words = str(repo)
    expected = 'repository:' + cloud.sha256(words[:1].upper() + words[1:])
    assert cloud.repository_source(repo) == expected
    assert cloud.repository_source(words[:1].lower() + words[1:]) == expected
