# Review 2 of PR #32, finding R2-01: the path scrub of the request rewrites text that is not a local path.
# ``investigator._public_text`` (lines 406-417) replaces a WHOLE value with "[LOCAL PATH]" when it begins with "/", a
# drive or "\\", and replaces every occurrence of the text of three roots (the workspace, the repository and the
# workspace's parent) anywhere in every value. ``_request`` (445-474) applies it to the issue, the diff, the change map,
# the changed-name grep and the results. The workspace's parent is ``repo_tests.outside_temp(repo)``: the system temp
# folder (``repository_copy`` makes ``<outside_temp>/g6_repo_copy_*/repo`` and ``_workspace`` takes its parent).
from __future__ import annotations

from pathlib import Path

SLASH_ISSUE = "/api/users returns 500 when the name is empty. The handler must return 400 for an empty name."
WORD_ISSUE = "The /api/users endpoint returns 500 when the name is empty. The handler must return 400 for an empty name."


def test_finding_an_issue_that_begins_with_a_slash_reaches_the_model(kit):
    report, session = kit.investigate([lambda request: None], issue=SLASH_ISSUE, max_rounds=1)
    sent = session.requests[0]
    # observed: the whole issue is replaced by "[LOCAL PATH]", and nothing in the report says so
    assert sent.data["issue"] == SLASH_ISSUE, (sent.data["issue"], report.not_reached)


def test_control_the_same_issue_not_at_the_start_of_the_text_is_sent_whole(kit):
    report, session = kit.investigate([lambda request: None], issue=WORD_ISSUE, max_rounds=1)
    assert session.requests[0].data["issue"] == WORD_ISSUE
    assert WORD_ISSUE in session.requests[0].prompt()


DIFF = "--- a/src/tmp_utils.py\n+++ b/src/tmp_utils.py\n@@ -1 +1 @@\n-LIMIT = 1\n+LIMIT = 2\n"


def test_finding_the_temp_folder_s_path_is_rewritten_inside_the_names_of_the_diff(kit):
    # The workspace as it is on Linux: <outside_temp(repo) = /tmp>/g6_repo_copy_<random>. No disk access is made.
    workspace = Path("/tmp/g6_repo_copy_abc123")
    report = kit.mod.InvestigationReport()
    request = kit.mod._request(kit.change, workspace, kit.ISSUE, DIFF, "plan", 1, 100.0, report, ({}, [], {}))
    # observed: "--- a/src[LOCAL PATH]_utils.py": every "/tmp" in the patch is rewritten, file names included
    assert request.data["diff"] == DIFF, request.data["diff"]


def test_control_a_workspace_elsewhere_leaves_the_same_diff_whole(kit):
    workspace = Path("/var/scratch/g6_repo_copy_abc123")
    report = kit.mod.InvestigationReport()
    request = kit.mod._request(kit.change, workspace, kit.ISSUE, DIFF, "plan", 1, 100.0, report, ({}, [], {}))
    assert request.data["diff"] == DIFF


def test_control_the_workspace_s_own_path_is_still_scrubbed(kit):
    workspace = Path("/var/scratch/g6_repo_copy_abc123")
    report = kit.mod.InvestigationReport()
    issue = "It fails under /var/scratch/g6_repo_copy_abc123/patch/calc.py at line 2."
    request = kit.mod._request(kit.change, workspace, issue, DIFF, "plan", 1, 100.0, report, ({}, [], {}))
    assert "g6_repo_copy_abc123" not in request.prompt() and "[LOCAL PATH]" in request.data["issue"]
