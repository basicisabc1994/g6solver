"""Review 1 probes (expected to pass at 684bdd6c): no root spelling binds a file to a grant for a different folder,
and the ordinary spellings still bind."""
import ctypes
import os
from pathlib import Path

import pytest

from g6.core import cloud_consent as cloud, semantic
from g6.core.llm import FakeLLM

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows spellings')


def _short(path):
    buffer = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024):
        return None
    return buffer.value if buffer.value != str(path) else None


def _bind(note, root):
    with semantic.request(llm=FakeLLM()):
        text, refs = semantic.read_text(note, (root,))
    return text, {r.source_id for r in refs}


@pytest.fixture
def layout(real_files):
    repo = real_files / 'Repository'
    repo.mkdir()
    (repo / 'note.md').write_text('ledger inside 1', encoding='utf-8')
    (real_files / 'Repository2').mkdir()
    (real_files / 'Repository2' / 'note.md').write_text('ledger sibling 2', encoding='utf-8')
    return repo


@pytest.mark.parametrize('spelling', ['exact', 'forward-slashes', 'lower-drive', 'mixed-separators'])
def test_ordinary_spellings_bind_to_the_root(layout, spelling):
    words = str(layout)
    root = {'exact': words, 'forward-slashes': words.replace('\\', '/'),
            'lower-drive': words[:1].lower() + words[1:], 'mixed-separators': words.replace('\\', '/', 3)}[spelling]
    text, ids = _bind(Path(root) / 'note.md', root)
    assert text == 'ledger inside 1' and ids == {cloud.repository_source(layout)}


@pytest.mark.parametrize('spelling', ['upper-case', 'trailing-dot', 'trailing-space', 'extended', 'short-name',
                                      'prefix-sibling'])
def test_other_spellings_read_unknown_never_another_grant(layout, spelling):
    words = str(layout)
    note = Path(words) / 'note.md'
    if spelling == 'upper-case':
        root = words[:-len('Repository')] + 'REPOSITORY'
        note = Path(root) / 'note.md'
    elif spelling in ('trailing-dot', 'trailing-space'):
        root = words + ('.' if spelling == 'trailing-dot' else ' ')
        # Windows opens 'Repository.\\note.md'; it does not open 'Repository \\note.md', so that one reads exact
        note = Path(root) / 'note.md' if spelling == 'trailing-dot' else note
    elif spelling == 'extended':
        root = '\\\\?\\' + words
        note = Path(root) / 'note.md'
    elif spelling == 'short-name':
        root = _short(layout)
        if root is None:
            pytest.skip('no 8.3 name on this volume')
        note = Path(root) / 'note.md'
    else:
        root, note = words, layout.parent / 'Repository2' / 'note.md'
    text, ids = _bind(note, root)
    assert ids == {cloud.UNKNOWN.source_id}, (spelling, ids)


def test_volume_guid_root_reads_unknown(layout):
    buffer = ctypes.create_unicode_buffer(64)
    if not ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(layout.anchor, buffer, 64):
        pytest.skip('no volume GUID name')
    root = buffer.value + str(layout)[len(layout.anchor):]
    text, ids = _bind(Path(root) / 'note.md', root)
    assert text == 'ledger inside 1' and ids == {cloud.UNKNOWN.source_id}