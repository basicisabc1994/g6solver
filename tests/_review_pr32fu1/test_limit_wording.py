from pathlib import Path
import pytest
from g6.harness import investigator as inv


def test_finding_new_limit_does_not_describe_unicode_numeric_suffix():
    suffix = '\u00bd'  # 1/2: alphanumeric for Python's \w, neither a letter nor a digit.
    assert suffix.isalnum() and not suffix.isalpha() and not suffix.isdigit()
    # LEAD NOTE 2026-12-02 (FU1-04): a Unicode alphanumeric suffix continues the name (another name, not a path
    # under the root), so it is kept, and the Limit now says so word for word.
    assert 'followed by anything but a Unicode alphanumeric character, `_`, `.` or `-`' in ' '.join(inv.__doc__.split())
    assert inv._public_text('/api' + suffix, (Path('/api'),), scrub=False) == '/api' + suffix


@pytest.mark.parametrize('suffix,expected', [('?', '[LOCAL PATH]?'), ('.', '[LOCAL PATH].'),
                                           ('x', '/apix'), ('3', '/api3'), ('_', '/api_')])
def test_control_limit_describes_ascii_suffixes(suffix, expected):
    assert inv._public_text('/api' + suffix, (Path('/api'),), scrub=False) == expected
