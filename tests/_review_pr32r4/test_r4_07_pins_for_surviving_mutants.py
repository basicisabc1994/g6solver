# Review 4 of PR #32: pins for ruled lines that every named test leaves unpinned (mutants M06, M07, M21 survive the
# named set). Each passes at e377c030 and fails on its mutant.
from __future__ import annotations

import json


def test_pin_round_two_masks_round_one_s_workspace_in_a_refused_row(kit):
    # R3-02, first half: every round's workspace is a root. A leading space keeps the drive rule of 491 away, so only
    # the roots of 677 mask round 1's path in round 2's request (M06/M07 drop round 1's workspace from them).
    seen = []

    def write(request):
        seen.append(request.workspace)
        bad = kit.probe("absolute") | {"path": " " + str(request.workspace / "tests" / "test_absolute.py")}
        good = kit.probe("symptom")
        (request.workspace / good["path"]).write_text("def test_probe():\n    assert True\n", encoding="utf-8")
        (request.workspace / "probes.json").write_text(json.dumps([good, bad]), encoding="utf-8")

    report, session = kit.investigate([write, lambda request: None], max_rounds=2)
    assert len(session.requests) == 2
    assert seen[0].name not in session.requests[1].prompt(), session.requests[1].refused


def test_pin_a_quote_that_stops_inside_a_word_is_not_verified(kit):
    # R3-03: the trailing word boundary (M21 drops it).
    record = kit.probe("symptom") | {"quotes": ["add returns the sum of integ"]}
    report, _ = kit.investigate([kit.write_round([record])], max_rounds=1)
    assert report.results and report.results[0]["quotes_verified"] is False
