# Review 4 of PR #32, finding R4-03: the R3-03 quote check (investigator.py 711-714) moved from ``str.__contains__``
# (linear in practice) to ``re.search`` with a leading lookbehind, which takes time proportional to issue length times
# quote length when the issue repeats the quote's start. Nothing on that line looks at the deadline (no ``_tick``), so
# one admitted probe can carry the investigation far past ``budget.wall_s``: the module promises a deadline that is
# "never extended" (InvestigationBudget.deadline). The manifest cap (128,000 bytes) bounds the quote; nothing bounds
# the issue here. The quote is the model's; the issue is the person's (a long repeated log line is enough).
# Measured on this machine with the bare expressions: issue 80,000 chars x quote 8,000 chars: ``in`` 0.0007 s,
# ``re.search`` 0.12 s; four times longer for each doubling of both.
from __future__ import annotations

import time

WALL_S = 12.0


def run_with_quote(kit, quote, issue):
    record = kit.probe("symptom") | {"quotes": [quote]}
    started = time.monotonic()
    report, _ = kit.investigate([kit.write_round([record])], issue=issue, max_rounds=1, wall_s=WALL_S)
    return report, time.monotonic() - started


def test_finding_one_long_quote_carries_the_investigation_past_its_wall_clock(kit):
    issue = "x " * 400_000                       # 800,000 characters, one repeated token
    quote = "x " * 60_000 + "y"                  # 120,001 characters; the manifest stays under 128,000 bytes
    report, took = run_with_quote(kit, quote, issue)
    assert report.results, report.refused        # the probe was admitted, so its quotes were checked
    # observed: about 18-20 s on this machine, against a 12 s wall clock
    assert took < WALL_S + 1, (round(took, 1), report.stop_reason)


def test_control_the_same_issue_with_a_short_quote_finishes_inside_the_wall_clock(kit):
    issue = "x " * 400_000
    report, took = run_with_quote(kit, "x x x", issue)
    assert report.results and report.results[0]["quotes_verified"] is True
    assert took < WALL_S, round(took, 1)
