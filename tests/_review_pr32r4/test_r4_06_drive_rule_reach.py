# Review 4 of PR #32: how far the finisher's note reaches ("an id like t:probe is over-redacted as a drive").
# investigator.py 491: ``re.match(r"(?:[A-Za-z]:|[/\\])", plain)`` replaces a refused row's id or path. These nodes pin
# what is observed (they pass at e377c030); they are observations, not findings.
from __future__ import annotations

import pytest


def refused_row(kit, **fields):
    report = kit.mod.InvestigationReport()
    kit.mod._refuse(report, 1, "r", fields)
    return report.refused[0], report.masked_values


@pytest.mark.parametrize("value", ["t:probe", "a:b", "/probe", "\\probe", "Z:"])
def test_reach_a_refused_id_starting_like_a_drive_or_root_is_replaced_and_not_counted(kit, value):
    row, masked = refused_row(kit, id=value)
    # LEAD NOTE 2026-12-02 (ruling t:probe): only a path-like id (a leading root) is replaced; an id that merely
    # starts like a drive letter ("t:probe", "a:b", "Z:") is kept as written.
    if value in ("/probe", "\\probe"):
        assert row["id"] == "[LOCAL PATH]" and masked == 0
    else:
        assert row["id"] == value


@pytest.mark.parametrize("value", ["probe:t", "ab:c", "1:2", "_:x"])
def test_reach_a_colon_anywhere_else_is_kept(kit, value):
    row, _ = refused_row(kit, id=value)
    assert row["id"] == value


def test_reach_no_valid_id_or_path_can_match_the_rule(kit):
    # The Probe schema refuses ":", "/" and "\\" in an id and a ":" or leading "/" in a path, so only records that
    # are refused anyway can meet the rule; admission, runs and results are untouched.
    for value in ("t:probe", "/probe"):
        with pytest.raises(Exception):
            kit.mod.Probe.model_validate(kit.probe("x") | {"id": value})
    with pytest.raises(Exception):
        kit.mod.Probe.model_validate(kit.probe("x") | {"path": "t:tests/test_x.py"})


def test_reach_the_model_sees_the_placeholder_in_place_of_its_id(kit):
    import json

    record = kit.probe("x") | {"id": "t:probe"}
    good = kit.probe("symptom")

    def write(request):
        (request.workspace / good["path"]).write_text("def test_probe():\n    assert True\n", encoding="utf-8")
        (request.workspace / "probes.json").write_text(json.dumps([good, record]), encoding="utf-8")

    report, session = kit.investigate([write, lambda request: None], max_rounds=2)
    # LEAD NOTE 2026-12-02 (ruling t:probe): an id that only starts like a drive letter reaches the model as written.
    assert [row["id"] for row in report.refused] == ["t:probe"]
    assert report.refused[0]["reason"].endswith("id must match [a-z0-9_-]{1,64} (field: id)")
    assert [row["id"] for row in session.requests[1].refused] == ["t:probe"]
