"""Independent FU4 boundary cases; no production parser derives expectations."""
from itertools import product
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from g6.harness import investigator as inv
from tests.harness.test_investigator_fail_closed import surfaces


def encoded(text, level):
    for _ in range(level):
        text = quote(text, safe='')
    return text


@pytest.mark.parametrize('level', [0, 1, 2])
@pytest.mark.parametrize('name', ['file', 'File', 'FILE', 'Profile', 'CaseFiLe', 'StraßeFile', 'İFile'])
@pytest.mark.parametrize('tail', [
    ':[LOCAL PATH]', ':///[LOCAL PATH]', ':%2f%5C[LOCAL PATH]',
    '://LOCALHOST/[LOCAL PATH]', '://localhost[LOCAL PATH]',
    ':[LOCAL PATH]file:[LOCAL PATH]FiLe:/[LOCAL PATH]',
    ':[LOCAL PATH]\nfile:[LOCAL PATH]',
    '|[LOCAL PATH]', '?[LOCAL PATH]', '*[LOCAL PATH]', '\n[LOCAL PATH]',
])
def test_protected_suffix_on_four_surfaces(monkeypatch, level, name, tail):
    text = encoded('/Review/' + name.swapcase() + tail, level)
    assert surfaces(monkeypatch, text, workspace=Path('//other/safe/scratch'),
                    repo='C:/Review/' + name + '/private') == (inv.WITHHELD_FIELD,) * 4


@pytest.mark.parametrize('level', [0, 1, 2])
@pytest.mark.parametrize('root', [
    'C:/Review/Profile/private', '//host/share/Review/Profile/private',
    '//?/C:/Review/Profile/private', '//?/UNC/host/share/Review/Profile/private',
    '//./C:/Review/Profile/private', 'file:///C:/Review/Profile/private',
    'C:/Review/Pro%66ile/private', 'C:/Review/Pro%2566ile/private',
])
@pytest.mark.parametrize('separator', ['/', '\\'])
def test_roots_encodings_and_anchors(monkeypatch, level, root, separator):
    text = encoded(separator + 'Review' + separator + 'Profile:[LOCAL PATH]', level)
    assert surfaces(monkeypatch, text, workspace=Path('//other/safe/scratch'),
                    repo=root) == (inv.WITHHELD_FIELD,) * 4


@pytest.mark.parametrize('level', [0, 1, 2])
@pytest.mark.parametrize('text', [
    'file:[LOCAL PATH]', 'FiLe:///[LOCAL PATH]',
    'FILE:%2F%5cLOCALHOST%2f[LOCAL PATH]',
    '/Other/file:[LOCAL PATH]', '/Review/Otherfile:[LOCAL PATH]',
    'file:[LOCAL PATH]file:[LOCAL PATH]FiLe:/[LOCAL PATH]',
    'file:[LOCAL PATH]\nfile:[LOCAL PATH]',
    'https://example.test/x', 'https://example.test/file:[LOCAL PATH]',
    'tests/Profile.py', './Review/Profile', '../Review/Profile',
    '/Review/Pro/file:[LOCAL PATH]', '/Review/Profi/le:[LOCAL PATH]',
])
def test_controls_keep_text(monkeypatch, level, text):
    text = encoded(text, level)
    assert surfaces(monkeypatch, text, workspace=Path('//other/safe/scratch'),
                    repo='C:/Review/Profile/private') == (text,) * 4


def test_other_request_text_and_refusal_fields():
    root = 'C:/Review/Profile/private'
    text = '/Review/Profile:[LOCAL PATH]'
    report = inv.InvestigationReport()
    inv._refuse(report, 1, text, {'id': text, 'path': text}, roots=(root,))
    assert all(report.refused[0][key] in (inv.WITHHELD_FIELD, '[LOCAL PATH]')
               for key in ('id', 'path', 'reason'))
    request = inv._request(SimpleNamespace(repo=Path(root)), Path('//other/safe/scratch'),
        text, text, 'plan', 1, 100, report,
        ({'nested': {text: text}}, [{'text': text, 'path': text}], {'custom': text}))
    assert request.issue == request.diff == inv.WITHHELD_FIELD
    assert request.change_map == {'nested': {inv.WITHHELD_FIELD: inv.WITHHELD_FIELD}}
    assert request.grep == [{'text': inv.WITHHELD_FIELD, 'path': inv.WITHHELD_FIELD}]
    assert request.context_cuts == {'custom': inv.WITHHELD_FIELD}


def test_first_component_with_file_suffix_and_single_component_root():
    for name, suffix, level in product(('file', 'Profile', 'StraßeFILE'),
                                      (':[LOCAL PATH]', ':///[LOCAL PATH]'), range(3)):
        text = encoded('/' + name.swapcase() + suffix, level)
        assert inv._public_text(text, ('C:/' + name,), scrub=False) == inv.WITHHELD_FIELD


def test_mixed_percent_encoding():
    for text in ('/Review/Pro%66ile%3A[LOCAL PATH]',
                 '/Review/Pro%2566ile%253A[LOCAL PATH]',
                 '%2fReview/Pro%66ile:[LOCAL PATH]',
                 '/Review%252fProfile:[LOCAL PATH]',
                 '/Review/Pro%46ILE%3a%2f[LOCAL PATH]'):
        assert inv._public_text(text, ('C:/Review/Profile/private',), scrub=False) == inv.WITHHELD_FIELD


def test_space_component_continuation_and_fresh_start():
    for text, root in [('/Review /file:[LOCAL PATH]', 'C:/Review /file/private'),
                       ('/other /Review/Profile:[LOCAL PATH]', 'C:/Review/Profile/private'),
                       ('file:[LOCAL PATH]\n/Review/Profile:[LOCAL PATH]', 'C:/Review/Profile/private')]:
        for level in range(3):
            assert inv._public_text(encoded(text, level), (root,), scrub=False) == inv.WITHHELD_FIELD
