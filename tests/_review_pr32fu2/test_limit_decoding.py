"""The new Limit needs to describe the view in which boundaries are tested."""
from g6.harness import investigator as inv


def test_finding_limit_predicts_masking_before_a_literal_percent_suffix():
    text = '/api%78'
    assert text.startswith('/api') and not text[len('/api')].isalnum()
    assert "followed by anything but a Unicode alphanumeric character, `_`, `.` or `-`" in inv.__doc__
    # LEAD NOTE 2026-12-02 (ruling FU2-02, wording route): the Limit now states that the boundary is read in the
    # percent-decoded view, where '%78' is 'x' and continues the name; so the Limit and the behaviour agree on keeping it.
    assert "The boundary is read in the percent-decoded, lexically canonical view" in inv.__doc__
    assert inv._public_text(text, ('/api',), scrub=False) == '/api%78'


def test_control_literal_punctuation_matches_the_limit():
    assert inv._public_text('/api?', ('/api',), scrub=False) == '[LOCAL PATH]?'


def test_control_unicode_alphanumeric_really_continues_a_name():
    assert inv._public_text('/api\u00bd /api.\u00bd', ('/api',), scrub=False) == '/api\u00bd /api.\u00bd'
