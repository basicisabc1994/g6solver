# Review 3 of PR #32, finding R3-02: an earlier round's absolute scratch path now reaches the model and the returned
# report.
# (a) investigator.py 479-491 (``_refuse``) cleans a refusal row with ``_public_text(plain)``: masking only, no roots.
#     Until 9afa46ae the whole-value rule (9afa46ae 411-412, removed) replaced a value that began with a drive, "/" or
#     "\\" by "[LOCAL PATH]". So a manifest record whose ``path`` is the absolute path of the round's scratch file (the
#     host tells the model the folder it runs in) is refused and RETURNED with that absolute path (the person's temp
#     folder, user name included).
# (b) ``_request`` (446) scrubs only ``(workspace, change.repo)``, and each round has a NEW workspace (``_workspace``,
#     a new ``repository_copy`` run folder). Round 1's refusal row, sent again in round 2, is scrubbed with round 2's
#     roots, so round 1's absolute scratch path enters round 2's prompt, against ``_request``'s docstring ("operational
#     paths never enter its data"). At 9afa46ae ``workspace.parent`` (the common temp folder) and the whole-value rule
#     covered it.
from __future__ import annotations

import json
from pathlib import Path


def round_with_an_absolute_record(kit, seen):
    def write(request):
        seen.append(request.workspace)
        absolute = str(request.workspace / "tests" / "test_absolute.py")
        good = kit.probe("symptom")
        bad = kit.probe("absolute") | {"path": absolute}
        (request.workspace / "tests" / "test_symptom.py").write_text("def test_probe():\n    assert True\n",
                                                                     encoding="utf-8")
        (request.workspace / "probes.json").write_text(json.dumps([good, bad]), encoding="utf-8")
    return write


def test_finding_a_refused_record_s_absolute_scratch_path_is_returned_whole(kit):
    seen = []
    report, session = kit.investigate([round_with_an_absolute_record(kit, seen), lambda request: None], max_rounds=2)
    row = next(one for one in report.refused if one["id"] == "absolute")
    # observed: row["path"] is "<tmp>\\...\\tests\\test_absolute.py" in full, the scratch folder's absolute path
    assert str(seen[0]) not in row["path"] and str(kit.tmp_path) not in row["path"], row


def test_finding_round_one_s_absolute_scratch_path_is_in_round_two_s_prompt(kit):
    seen = []
    report, session = kit.investigate([round_with_an_absolute_record(kit, seen), lambda request: None], max_rounds=2)
    assert len(session.requests) == 2 and seen[0] != session.requests[1].workspace
    sent = next(one for one in session.requests[1].refused if one["id"] == "absolute")
    # observed: sent["path"] is round 1's "<tmp>\\...\\tests\\test_absolute.py" in full, and so is the prompt's copy
    # (the prompt is JSON: a Windows path appears there with its backslashes escaped)
    assert str(seen[0]) not in sent["path"] and json.dumps(str(seen[0]))[1:-1] not in session.requests[1].prompt(), sent


def test_control_a_row_naming_the_round_s_own_workspace_is_scrubbed_in_its_request(kit, tmp_path):
    workspace = tmp_path / "g6_repo_copy_same"
    report = kit.mod.InvestigationReport(refused=[{"round": 1, "id": "absolute", "reason": "r",
                                                   "path": str(workspace / "tests" / "test_absolute.py")}])
    request = kit.mod._request(kit.change, workspace, kit.ISSUE, "", "plan", 2, 100.0, report, ({}, [], {}))
    assert request.refused[0]["path"].startswith("[LOCAL PATH]")
    assert json.dumps(str(workspace))[1:-1] not in request.prompt()


def test_mechanism_the_same_row_under_another_round_s_workspace_is_not_scrubbed_here(kit, tmp_path):
    # The mechanism of the finding, isolated: two sibling run folders, the row naming the first, the request the second.
    first, second = tmp_path / "g6_repo_copy_one", tmp_path / "g6_repo_copy_two"
    report = kit.mod.InvestigationReport(refused=[{"round": 1, "id": "absolute", "reason": "r",
                                                   "path": str(first / "tests" / "test_absolute.py")}])
    request = kit.mod._request(kit.change, second, kit.ISSUE, "", "plan", 2, 100.0, report, ({}, [], {}))
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): another round's absolute path is an unrelated rooted path that stays
    # visible after exact masking, so the field is withheld whole.
    assert request.refused[0]["path"] == kit.mod.WITHHELD_FIELD


def test_control_a_relative_refused_path_is_returned_as_written(kit):
    def write(request):
        bad = kit.probe("relative") | {"path": "tests/../test_relative.py"}
        (request.workspace / "probes.json").write_text(json.dumps([bad]), encoding="utf-8")
    report, _ = kit.investigate([write], max_rounds=1)
    assert report.refused[0]["path"] == "tests/../test_relative.py"
