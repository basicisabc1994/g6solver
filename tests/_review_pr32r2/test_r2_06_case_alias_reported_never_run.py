# Review 2 of PR #32, finding R2-06 (case-insensitive file systems): a probe whose manifest path differs only in case
# from the file on disk is run, and the same file is also refused as "unmanifested probe file; never run".
# investigator.py 533 records the claim by the manifest's text (``claimed.add(probe.path)``) and 557-559 compare the
# inventory's on-disk names with it exactly, while 544 (``path.is_file()``) finds the file without regard to case.
from __future__ import annotations

import pytest


def case_blind(tmp_path) -> bool:
    (tmp_path / "casecheck").write_text("", encoding="utf-8")
    return (tmp_path / "CASECHECK").exists()


def test_finding_a_probe_that_ran_is_not_also_reported_as_never_run(kit, tmp_path):
    if not case_blind(tmp_path):
        pytest.skip("case-sensitive file system: the second spelling is a missing file there")
    record = kit.probe("alpha")      # manifest: tests/test_alpha.py
    write = kit.write_round([record], files={"tests/test_ALPHA.py": "def test_probe():\n    assert True\n"})
    report, _ = kit.investigate([write], max_rounds=1)
    ran = len(kit.runs)
    never = [r for r in report.refused if "never run" in r["reason"]]
    # observed: ran == 2 and a refusal "unmanifested probe file; never run" for tests/test_ALPHA.py
    assert not (ran and never), (ran, never)


def test_control_the_same_spelling_runs_with_no_refusal(kit):
    report, _ = kit.investigate([kit.write_round([kit.probe("alpha")])], max_rounds=1)
    assert len(kit.runs) == 2 and report.refused == []
