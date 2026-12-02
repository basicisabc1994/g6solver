"""Review 1: independent rooted paths must not hide behind earlier route text."""
from urllib.parse import quote, unquote
import ctypes

import pytest

from g6.harness import investigator as inv
from tests.harness.test_investigator_fail_closed import surfaces

ROOT = 'C:/Review/Person Name/project'
ROOTED = '/Review/Person Name/project'


@pytest.mark.parametrize('encoding', [0, 1, 2, 'mixed'])
@pytest.mark.parametrize('first', ['file:///C:/scratch', '//?/C:/scratch'])
def test_independent_protected_root_after_route_is_withheld(monkeypatch, first, encoding):
    later = ROOTED
    if encoding == 'mixed':
        later = '/Review%252fPerson%20Name/project'
    else:
        for _ in range(encoding):
            later = quote(later, safe='')
    text = first + ' /api/users ' + later
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetFullPathNameW(unquote(unquote(later)), len(buffer), buffer, None)
    assert 0 < size < len(buffer)
    assert buffer.value.replace('\\', '/').casefold() == ROOT.casefold()
    observed = surfaces(monkeypatch, text)
    # The first path is masked; the second is a workspace-drive spelling of ROOT.
    # If exact masking misses it, the independent D3 match must withhold the field.
    assert all(ROOTED.casefold() not in unquote(unquote(value)).casefold()
               for value in observed), observed


@pytest.mark.parametrize('separator', ['; ', '\n', '\t'])
def test_control_explicit_delimiter_withholds_or_masks_protected_root(monkeypatch, separator):
    text = 'file:///C:/scratch /api/users' + separator + ROOTED
    observed = surfaces(monkeypatch, text)
    assert all(ROOTED not in value and ('[LOCAL PATH]' in value or value == inv.WITHHELD_FIELD)
               for value in observed), observed


def test_control_route_followed_by_distinct_root_prefix_is_preserved(monkeypatch):
    text = 'file:///C:/scratch /api/users /Review/other/project'
    assert surfaces(monkeypatch, text) == ('file:///[LOCAL PATH] /api/users /Review/other/project',) * 4


@pytest.mark.parametrize('encoding', [0, 1, 2])
def test_d3_restarts_at_an_independent_root_boundary(encoding):
    text = '/other ' + ROOTED
    for _ in range(encoding):
        text = quote(text, safe='')
    assert inv._public_text(text, (ROOT,), scrub=False) == inv.WITHHELD_FIELD


def test_control_isolated_d3_root_is_withheld():
    assert inv._public_text(ROOTED, (ROOT,), scrub=False) == inv.WITHHELD_FIELD
