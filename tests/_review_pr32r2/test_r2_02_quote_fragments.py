# Review 2 of PR #32, finding R2-02: a quote of three fragments of words counts as a verbatim rule quote.
# investigator.py 669-670: a quote counts when it has three whitespace-separated tokens and is a SUBSTRING of the
# normalised issue. A substring may start and end inside words, so "s a n" (from "returns a negative") counts. The
# ProbeResult docstring and the prompt say "word for word".
from __future__ import annotations

import pytest

ISSUE = "add returns a negative result when b is larger than a. It must return the sum of a and b."


def one_probe(kit, quote):
    record = kit.probe("symptom", quotes=[quote])
    report, _ = kit.investigate([kit.write_round([record])], issue=ISSUE, max_rounds=1)
    assert len(report.results) == 1, report.refused
    return report.results[0]["quotes_verified"]


@pytest.mark.parametrize("quote", ["s a n", "d returns a", "n b i"])
def test_finding_three_fragments_of_words_are_not_a_verified_quote(kit, quote):
    assert one_probe(kit, quote) is False, f"{quote!r} counted as a word-for-word rule quote"


@pytest.mark.parametrize("quote,expected", [("returns a negative result", True), ("It must return the sum", True),
                                            ("returns negative result", False), ("a negative", False)])
def test_control_whole_words_count_and_a_non_quote_or_two_words_do_not(kit, quote, expected):
    assert one_probe(kit, quote) is expected
