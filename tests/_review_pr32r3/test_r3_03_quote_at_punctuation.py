# Review 3 of PR #32, finding R3-03: a word-for-word quote that stops at punctuation is not verified.
# investigator.py 696: ``f" {q} " in f" {issue} "`` after whitespace normalisation. A quote must then be followed, and
# preceded, by a space in the issue. A quote of whole words that ends where the issue's sentence ends ("... than a" before
# "a."), before a comma, or that starts after an opening parenthesis or quote mark, is word for word in the issue, as the
# ProbeResult docstring and the prompt (line 23) promise, and is still reported ``quotes_verified: false``.
from __future__ import annotations

import pytest

ISSUE = ('add returns a negative result when b is larger than a. It must return the sum of a and b, '
         'as documented ("the sum of its two arguments").')


def verified(kit, quote):
    record = kit.probe("symptom", quotes=[quote])
    report, _ = kit.investigate([kit.write_round([record])], issue=ISSUE, max_rounds=1)
    assert len(report.results) == 1, report.refused
    return report.results[0]["quotes_verified"]


@pytest.mark.parametrize("quote", ["returns a negative result when b is larger than a",
                                   "It must return the sum of a and b",
                                   "the sum of its two arguments"])
def test_finding_whole_words_that_end_or_start_at_punctuation_are_a_verified_quote(kit, quote):
    # observed: False for each: the issue has "a." / "b," / '("the' where the rule wants a space
    assert verified(kit, quote) is True, f"{quote!r} is word for word in the issue"


@pytest.mark.parametrize("quote,expected", [("returns a negative result when b is larger than a.", True),
                                            ("It must return the sum", True),
                                            ("s a n", False), ("returns negative result", False)])
def test_control_quotes_with_their_punctuation_or_mid_sentence_count_and_fragments_do_not(kit, quote, expected):
    assert verified(kit, quote) is expected
