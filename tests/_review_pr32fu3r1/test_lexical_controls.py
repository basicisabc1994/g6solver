"""Additional controls for the specified closed grammar, without filesystem I/O."""
from urllib.parse import quote
import pytest
from g6.harness import investigator as inv

ROOT = 'C:/Review/Person Name/project'


@pytest.mark.parametrize('text', [
    'c:/review/PERSON NAME/project',
    'C:/REVIEW/PERSON~1/project',
    r'\\server\share\project',
    r'\\?\UNC\server\share\project',
    r'\\?\C:\Review\Person Name\project',
    r'\\.\C:\Review\Person Name\project',
    'C:/Review/unused/../Person Name/project',
    'C:/Review./Person Name/project',
    'C:/Review/Person Name/project. ',
    'Open (C:/Review/Person Name/project), failed',
    'Open\nC:/Review/Person Name/project',
    'C:/R\u00e9view/Person Name/project',
])
@pytest.mark.parametrize('encodings', [0, 1, 2])
def test_control_rooted_aliases_are_masked_or_withheld(text, encodings):
    for _ in range(encodings):
        text = quote(text, safe='')
    result = inv._public_text(text, (ROOT,), scrub=False, workspace_drive='C:')
    assert '[LOCAL PATH]' in result or result == inv.WITHHELD_FIELD, result


@pytest.mark.parametrize('text', [
    'a // b', 'a /// b', 'and/or', './Review/Person Name/project',
    '../Review/Person Name/project', 'tests/x.py',
    'https://example.test/a//b', 'http://example.test/a',
    '/api/users returns 500', '/Review/other',
    't:probe', 'C:Review/Person Name/project',
    'C\uff1a/Review/Person Name/project', 'C:\uff0fReview/Person Name/project',
])
@pytest.mark.parametrize('encodings', [0, 1, 2])
def test_control_ordinary_text_and_declared_nonrooted_forms_are_preserved(text, encodings):
    for _ in range(encodings):
        text = quote(text, safe='')
    assert inv._public_text(text, (ROOT,), scrub=False) == text


def test_control_field_splitting_is_not_reassembled_by_the_per_field_policy():
    # These are fragments, not a complete protected root in any checked field.
    parts = ['C:', '/Review', '/Person Name/project']
    assert [inv._public_text(part, (ROOT,), scrub=False) for part in parts] == parts
