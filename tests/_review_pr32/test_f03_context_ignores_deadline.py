# Review 1 of PR #32, finding F03: the changed-name grep of ``_context`` has no deadline, no checkpoint and no cap on the
# names it looks for, and it runs again on every round. A patch that changes many function names, in a repository with
# ordinary amounts of Python text, holds ``investigate`` far past ``wall_s`` ("never extended") before any probe runs.
from __future__ import annotations

WALL_S = 2.0
TOLERANCE_S = 10.0
NAMES = [f"f{i:05d}" for i in range(5000)]            # 80 kB of source: inside change_map.MAX_FILE_BYTES
FILLER = ("f0x " * 100 + "\n") * 240                   # 96 kB a file: words that begin as the changed names do


def build(kit, changed: bool):
    source = "".join(f"def {name}():pass\n" for name in NAMES)
    (kit.root / "calc.py").write_text(source, encoding="utf-8")
    kit.base_files = {"calc.py": "" if changed else source}
    for index in range(60):
        (kit.root / f"text_{index:02d}.py").write_text(FILLER, encoding="utf-8")


def test_finding_the_changed_name_grep_keeps_to_the_wall_clock_limit(kit):
    build(kit, changed=True)
    report, session = kit.investigate([kit.write_round([])], wall_s=WALL_S)
    assert report.elapsed_s <= WALL_S + TOLERANCE_S, (report.elapsed_s, report.stop_reason, len(session.requests))


def test_control_the_same_repository_with_no_changed_name_keeps_to_the_limit(kit):
    build(kit, changed=False)
    report, session = kit.investigate([kit.write_round([])], wall_s=WALL_S)
    assert report.elapsed_s <= WALL_S + TOLERANCE_S, (report.elapsed_s, report.stop_reason)
