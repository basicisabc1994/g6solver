"""Review 3: a folder retriever with no passages still asks the model, and an id it returns crashes search.

`TextRetriever.search` goes to `semantic.decide` whenever `_roots` is set, even when `_docs` is empty. With no
candidates, `_checked_value` validates nothing, so a reply naming "0" is accepted and `offered[int(key)]` raises
IndexError out of `search`. The no-model path returns [] for the same folder.
"""
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud, consent_callers, semantic
from g6.core.llm import FakeLLM
from g6.grounding.retrieval import TextRetriever


@pytest.mark.parametrize('empty', [True, False])
def test_folder_search_survives_a_model_reply_when_there_are_no_passages(real_files, monkeypatch, empty):
    root = real_files / 'repo'
    root.mkdir()
    if not empty:
        (root / 'note.md').write_text('ledger inside origin 1122', encoding='utf-8')
    caller = FakeLLM(default='{"value":["0"]}')
    provider = 'endpoint:' + 'a' * 64
    destination = consent_callers.destination
    monkeypatch.setattr(consent_callers, 'destination', lambda c:
        SimpleNamespace(local=False, provider=provider) if c is caller else destination(c))
    grants = {'model_inputs', cloud.repository_source(root)}
    monkeypatch.setattr(cloud, 'is_granted', lambda s, r: s in grants and r == provider)
    sent = []
    monkeypatch.setattr(consent_callers, 'guard', lambda c: SimpleNamespace(
        complete=lambda system, user, **k: sent.append(user) or '{"value":["0"]}'))
    assert TextRetriever.from_folder(root).search('ledger') == ([] if empty else TextRetriever.from_folder(root).search('ledger'))
    with semantic.request(llm=caller):
        found = TextRetriever.from_folder(root).search('ledger')   # IndexError at 77255e9f when empty
    assert found == [] if empty else len(found) == 1
