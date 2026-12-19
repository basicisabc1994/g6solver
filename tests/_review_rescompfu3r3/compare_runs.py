"""Compare junit results of runs/<n> folders: python compare_runs.py (reads runs/regress.log beside this file).

Prints, per suite, pass/fail/skip counts at each revision and any node failing at the first revision
that passes at the second.
"""
from __future__ import annotations

from pathlib import Path
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"


def nodes(run: str, suite: str) -> dict[str, str]:
    found = {}
    for junit in (RUNS / run).glob("*-junit.xml"):
        for case in ET.parse(junit).getroot().iter("testcase"):
            name = case.get("classname", "") + "::" + case.get("name", "")
            state = "pass"
            for child in case:
                if child.tag in ("failure", "error"):
                    state = "fail"
                elif child.tag == "skipped" and state == "pass":
                    state = "skip"
            found[name] = state
    return found


table: dict[str, dict[str, str]] = {}
for line in (RUNS / "regress.log").read_text(encoding="utf-8-sig").splitlines():
    parts = line.split()
    if len(parts) >= 3 and parts[2].startswith("RUN="):
        table.setdefault(parts[1], {})[parts[0]] = parts[2][4:]
revs = []
for runs in table.values():
    for rev in runs:
        if rev not in revs:
            revs.append(rev)
head, base = revs[0], revs[1] if len(revs) > 1 else None
for suite, runs in table.items():
    counts = []
    results = {rev: nodes(run, suite) for rev, run in runs.items()}
    for rev in revs:
        got = results.get(rev, {})
        counts.append(f"{rev}: {sum(v == 'pass' for v in got.values())}p/"
                      f"{sum(v == 'fail' for v in got.values())}f/{sum(v == 'skip' for v in got.values())}s")
    new = sorted(n for n, s in results.get(head, {}).items()
                 if s == "fail" and base and results.get(base, {}).get(n) == "pass")
    print(suite, " | ".join(counts), ("NEW FAILS: " + ", ".join(new)) if new else "")
