# Review 3 of PR #32, finding R3-01: the repository's path is replaced as a bare substring, with no path boundary.
# investigator.py 412-415 (``_public_text``) replaces every occurrence of each root's text anywhere in a value; ``_request``
# (446) passes ``(workspace, change.repo)``. A repository at a short path, as containers commonly use (``/app``, ``/src``,
# ``/code``, ``/repo``), has a path that is also a piece of the names in its own diff: ``a/app/views.py`` holds ``/app``.
# This is R2-01's mechanism, with the repository's path in place of the temp folder's. No disk access is made.
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

DIFF = ("diff --git a/app/views.py b/app/views.py\n--- a/app/views.py\n+++ b/app/views.py\n"
        "@@ -1 +1 @@\n-LIMIT = 1\n+LIMIT = 2\n")
ISSUE = "Posting to /api/users returns 500 when the name is empty; the handler must return 400."
WORKSPACE = Path("/var/scratch/g6_repo_copy_abc123")


def request_for(kit, repo, issue=ISSUE, diff=DIFF):
    report = kit.mod.InvestigationReport()
    request = kit.mod._request(SimpleNamespace(repo=Path(repo)), WORKSPACE, issue, diff, "plan", 1, 100.0, report,
                               ({}, [], {}))
    return request, report


@pytest.mark.parametrize("repo", ["/app"])
def test_finding_a_repository_at_a_short_path_rewrites_the_names_in_its_own_diff_and_issue(kit, repo):
    request, report = request_for(kit, repo)
    # observed: "diff --git a[LOCAL PATH]/views.py b[LOCAL PATH]/views.py" (repo /app) and
    # "Posting to [LOCAL PATH]/users ..." (repo /api); only the not_reached line says anything changed
    assert (request.data["diff"], request.data["issue"]) == (DIFF, ISSUE), (request.data["diff"][:60],
                                                                           request.data["issue"][:40],
                                                                           report.not_reached)


# LEAD NOTE 2026-12-01 (ruling R3-01, stated limit): the ruled boundary regex still masks text that begins with the
# repository's root followed by "/" (here the URL path /api/users when the repository is at /api). Masking errs toward
# privacy, so the code stays and the module states the limit. This node, formerly the [/api] case of the finding above,
# asserts the masking the code does and the Limit sentence, verbatim after whitespace normalisation.
@pytest.mark.parametrize("repo", ["/api"])
def test_limit_a_url_path_under_a_short_repository_root_is_masked_and_stated(kit, repo):
    from g6.harness import investigator as inv

    request, report = request_for(kit, repo)
    assert request.data["diff"] == DIFF
    assert request.data["issue"] == ISSUE.replace("/api/users", "[LOCAL PATH]/users")
    assert report.not_reached == ["path scrubbing changed the issue or diff"]
    # follow-up (2026-12-01): Limit reworded
    # LEAD NOTE 2026-12-02 (PR #58 FU1-04): the boundary now counts any Unicode alphanumeric character as part of a name.
    limit = ("Limit: text that begins with the repository's root path followed by anything but a Unicode alphanumeric "
             "character, `_`, `.` or `-`, by a `.` not followed by a Unicode alphanumeric character or `_`, or by the "
             "end of the text is masked "
             "even when it names something else, such as a URL path under a short root like `/api`.")
    assert " ".join(limit.split()) in " ".join((inv.__doc__ or "").split())


def test_control_a_repository_at_a_long_path_leaves_the_same_diff_and_issue_whole(kit):
    request, report = request_for(kit, "/home/person/projects/shop")
    assert (request.data["diff"], request.data["issue"]) == (DIFF, ISSUE) and report.not_reached == []


@pytest.mark.parametrize("repo", ["/app", "/home/person/projects/shop"])
def test_control_the_repository_s_own_path_is_still_scrubbed(kit, repo):
    issue = f"It fails when run from {repo}/app/views.py on line 2."
    request, _ = request_for(kit, repo, issue=issue)
    assert request.data["issue"].startswith("It fails when run from [LOCAL PATH]")
