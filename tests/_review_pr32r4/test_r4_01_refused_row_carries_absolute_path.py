# Review 4 of PR #32, finding R4-01: R3-02's repair masks a refused record's id or path only when the value BEGINS
# with a drive, "/" or "\\" (investigator.py 491, ``re.match``), and ``_refuse`` (482-496) passes no roots to
# ``_public_text``. So a model-written value that carries the round's absolute scratch path anywhere but at its first
# character is kept whole in ``report.refused`` (returned to the caller) and, for the shapes the boundary regex of 417
# skips (after a "/", or a backslash path doubled by ``str()`` of a list), also in the next round's prompt.
# Shapes used: the path as a one-item list (pydantic refuses it as "field must be text"; ``str(value)`` is the list's
# repr), the path after one space, and the path as a file URL. S-2 invariant 3 (lead, standing): no value in a request
# or a report is an absolute path.
from __future__ import annotations

import json

import pytest

SHAPES = {
    "list": lambda absolute: [absolute],
    "leading_space": lambda absolute: " " + absolute,
    "file_url": lambda absolute: "file:///" + absolute.replace("\\", "/").lstrip("/"),
}


def round_with(kit, seen, shape, field):
    def write(request):
        seen.append(request.workspace)
        absolute = str(request.workspace / "tests" / "test_absolute.py")
        good = kit.probe("symptom")
        bad = kit.probe("absolute") | {field: SHAPES[shape](absolute)}
        (request.workspace / "tests" / "test_symptom.py").write_text("def test_probe():\n    assert True\n",
                                                                     encoding="utf-8")
        (request.workspace / "probes.json").write_text(json.dumps([good, bad]), encoding="utf-8")
    return write


def private_parts(kit, seen):
    # The scratch run folder's own name and pytest's folder for this test: either one in a value means the absolute
    # scratch path (user name and temp folder included) is there, in whatever escaping.
    return (seen[0].name, kit.tmp_path.name)


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_finding_a_refused_record_s_absolute_path_in_another_shape_is_returned(kit, shape):
    seen = []
    report, _ = kit.investigate([round_with(kit, seen, shape, "path"), lambda request: None], max_rounds=2)
    rows = [row for row in report.refused if row["round"] == 1]
    assert rows, report.refused
    # observed (list): {'path': "['C:\\\\Users\\\\...\\\\tmpXXXX\\\\tests\\\\test_absolute.py']", ...}
    leaked = [row for row in rows if any(part in row["path"] for part in private_parts(kit, seen))]
    assert leaked == [], leaked


@pytest.mark.parametrize("shape", ["list", "file_url"])
def test_finding_the_same_value_reaches_round_two_s_prompt(kit, shape):
    seen = []
    report, session = kit.investigate([round_with(kit, seen, shape, "path"), lambda request: None], max_rounds=2)
    assert len(session.requests) == 2
    prompt = session.requests[1].prompt()
    # observed: round 1's run folder name and pytest's folder name are in round 2's prompt
    assert [part for part in private_parts(kit, seen) if part in prompt] == [], session.requests[1].refused


def test_finding_an_id_given_as_a_list_carries_the_path_into_the_report(kit):
    seen = []
    report, _ = kit.investigate([round_with(kit, seen, "list", "id"), lambda request: None], max_rounds=2)
    # An id is cut to 64 characters, so the run folder's name may fall past the cut; the drive and the first folders
    # (the user's home) do not.
    import re

    leaked = [row for row in report.refused if re.search(r"[A-Za-z]:[\\/]|(?<![\w.])/[A-Za-z]", row["id"])]
    assert leaked == [], leaked


def test_control_a_plain_absolute_path_is_masked_in_report_and_prompt(kit):
    seen = []

    def write(request):
        seen.append(request.workspace)
        bad = kit.probe("absolute") | {"path": str(request.workspace / "tests" / "test_absolute.py")}
        good = kit.probe("symptom")
        (request.workspace / "tests" / "test_symptom.py").write_text("def test_probe():\n    assert True\n",
                                                                     encoding="utf-8")
        (request.workspace / "probes.json").write_text(json.dumps([good, bad]), encoding="utf-8")

    report, session = kit.investigate([write, lambda request: None], max_rounds=2)
    row = next(one for one in report.refused if one["id"] == "absolute")
    assert row["path"] == "[LOCAL PATH]"
    assert not any(part in session.requests[1].prompt() for part in private_parts(kit, seen))


def test_control_the_shapes_do_hold_the_private_parts_before_the_refusal(kit, tmp_path):
    # The fixture reaches the defect: each shaped value, as written, holds the run folder's name.
    absolute = str(tmp_path / "tmpabc" / "tests" / "test_absolute.py")
    for make in SHAPES.values():
        assert "tmpabc" in str(make(absolute)) and tmp_path.name in str(make(absolute))
