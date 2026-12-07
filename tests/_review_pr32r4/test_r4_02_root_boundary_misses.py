# Review 4 of PR #32, finding R4-02: the R3-01 boundary regex (investigator.py 417) leaves a root whole where it is
# followed by a full stop (the lookahead ``(?![\w.-])`` refuses any "."), and where it is preceded by "/" (the
# lookbehind refuses any "/"), as in a file URL. At 6c2cef28 (bare substring) both were masked: this is a regression
# of the R3-01 repair. The R3-01 ruling wanted the boundary to protect names like ``a/app/views.py`` and ``/apiary``;
# a sentence that ends with the repository's path, or a ``file:///`` URL to a file in it, is neither.
# No disk access: ``_request`` is called directly, as review 3's R3-01 tests do.
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = "/home/person/projects/shop"
WORKSPACE = Path("/var/scratch/g6_repo_copy_abc123")


def sent(kit, issue, repo=REPO):
    report = kit.mod.InvestigationReport()
    request = kit.mod._request(SimpleNamespace(repo=Path(repo)), WORKSPACE, issue, "+x = 1\n", "plan", 1, 100.0,
                               report, ({}, [], {}))
    return request


@pytest.mark.parametrize("issue", [
    f"I cloned the project to {REPO}.",
    f"I cloned the project to {REPO}. Then the test failed.",
    f"Open file://{REPO}/app/views.py and look at line 2.",
])
def test_finding_the_repository_path_at_a_full_stop_or_in_a_file_url_is_sent_whole(kit, issue):
    request = sent(kit, issue)
    # observed: the issue is sent unchanged, the repository's absolute path in it
    assert REPO not in request.data["issue"] and REPO not in request.prompt(), request.data["issue"]


def test_finding_round_feedback_naming_the_scratch_folder_at_a_full_stop_is_sent_whole(kit):
    report = kit.mod.InvestigationReport()
    report.results.append({"probe": {"id": "a", "kind": "kept", "path": "tests/test_a.py", "quotes": [],
                                     "target": "calc:add",
                                     "rationale": f"I wrote the probe in {WORKSPACE.as_posix()}."},
                           "quotes_verified": False, "base": "passed", "patch": "passed",
                           "receipts": {"base": None, "patch": None}, "written_by": "investigator", "round": 1})
    request = kit.mod._request(SimpleNamespace(repo=Path(REPO)), WORKSPACE, "plain", "+x = 1\n", "plan", 2, 100.0,
                               report, ({}, [], {}))
    assert WORKSPACE.as_posix() not in request.prompt(), request.results[0]["probe"]["rationale"]


@pytest.mark.parametrize("issue", [f"I cloned the project to {REPO} and ran it.", f"See {REPO}/app/views.py.",
                                   f'path = "{REPO}"'])
def test_control_the_repository_path_before_a_space_slash_or_quote_is_masked(kit, issue):
    assert REPO not in sent(kit, issue).data["issue"]


@pytest.mark.parametrize("issue", ["diff --git a/app/views.py b/app/views.py", "the /app.py script", "/apple"])
def test_control_names_that_only_contain_a_short_root_stay_whole(kit, issue):
    assert sent(kit, issue, repo="/app").data["issue"] == issue
