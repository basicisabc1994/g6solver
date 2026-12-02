"""Review 4: RV3-2's crash remains at the two sibling directory readers.

Repair 3 returns early from `TextRetriever.search` when it has no passages. `Retriever.retrieve` and
`Workspace._notes` still call `semantic.decide` with no candidates; `_checked_value` validates nothing then, so a
reply naming "0" is accepted and `choices[int(key)]` / `items[int(key)]` raises IndexError. The no-model path
returns an empty result for the same input.
"""
import pytest

from g6.context.retrieve import Retriever
from g6.context.workspace import Workspace
from g6.core import semantic


@pytest.mark.parametrize('case', ['no-terms', 'no-files', 'control'])
def test_retriever_survives_a_model_reply_when_nothing_is_offered(real_files, transport, case):
    repo = real_files / 'repo'
    repo.mkdir()
    if case != 'no-files':
        (repo / 'note.md').write_text('ledger inside origin 1122\n', encoding='utf-8')
    query = 'ab' if case == 'no-terms' else 'ledger'
    offline = Retriever(repo).retrieve(query)
    caller, sent = transport((repo,))
    with semantic.request(llm=caller):
        found = Retriever(repo).retrieve(query)   # IndexError at 60e0fada for no-terms / no-files
    if case == 'control':
        assert len(sent) == 1 and found.candidates
    else:
        assert found.candidates == offline.candidates == ()


@pytest.mark.parametrize('case', ['no-notes', 'control'])
def test_workspace_notes_survive_a_model_reply_when_nothing_is_offered(real_files, transport, case):
    root = real_files / 'ws'
    (root / 'memory' / 'exemplars').mkdir(parents=True)
    if case == 'control':
        (root / 'memory' / 'note.md').write_text('ledger inside origin 1122\n', encoding='utf-8')
    offline = Workspace(root).memory_items('ledger')
    caller, sent = transport((root,))
    with semantic.request(llm=caller):
        found = Workspace(root).memory_items('ledger')   # IndexError at 60e0fada for no-notes
    if case == 'control':
        assert len(sent) == 1 and len(found) == 1
    else:
        assert found == offline == []
