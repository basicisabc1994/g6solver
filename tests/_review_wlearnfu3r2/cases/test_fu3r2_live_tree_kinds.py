"""Review wlearn-fu3 2, (a): snapshot failure kinds after the grant that review 1 did not build for real.

missing-folder: the person's folder is moved away after the grant (git cannot run there).
vanished-mid-read: calc.py is gone for one open only (moved aside while the snapshot opens it, then put back with the
same bytes): the snapshot lists it in more than one git listing, so whichever value stands, it must never be ABSENT,
and "differs" only if the closing snapshot really saw different bytes (here it cannot: the bytes are restored).
Each completes as qualified-draft with the granted digest. Real mission.submit, MCP server, dialog, grant records and
repo_tests.snapshot.
"""
import os
from pathlib import Path

import pytest

from g6.workforce import repo_tests

import fu3r2_helpers as h

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


@pytest.mark.parametrize("kind", ["missing-folder", "vanished-mid-read"])
def test_a_live_tree_failure_after_the_grant_completes_with_the_disclosure(tmp_path, monkeypatch, request, kind):
    helpers, rig, mid = h.ready(tmp_path, monkeypatch)
    moved = rig.repo.with_name(rig.repo.name + "-moved")
    done = []

    def act():
        if kind == "missing-folder":
            rig.repo.rename(moved)
            request.addfinalizer(lambda: moved.exists() and moved.rename(rig.repo))
            done.append(True)
            return
        real_open = open

        def vanishing(file, *args, **kwargs):
            path = Path(os.fspath(file)) if isinstance(file, (str, os.PathLike)) else None
            if not done and path is not None and path.name == "calc.py" and path.parent.name == rig.repo.name:
                aside = path.with_name("calc.py.aside")
                path.rename(aside)
                done.append(True)
                try:
                    return real_open(file, *args, **kwargs)
                finally:
                    aside.rename(path)
            return real_open(file, *args, **kwargs)

        monkeypatch.setattr(repo_tests, "open", vanishing, raising=False)

    h.after_grant(monkeypatch, act)
    before = h.grants(rig.wf)
    got = h.submit(helpers, rig, mid)
    assert done, f"the failure was never staged: {h.said(got)!r}"
    assert rig.submitted == [{"calc.py": helpers.FIXED}], h.said(got)
    [grant] = h.new_grants(rig.wf, before, mid)
    assert got.get("completion_state") == "qualified-draft", h.said(got)
    mission = got.get("mission") or {}
    assert mission.get("completion_state") == "qualified-draft", h.said(mission)
    captured = mission.get("captured_patch") or {}
    assert captured.get("digest") == grant["digest"], captured
    text = str(got)
    assert "differs" not in text and "ABSENT" not in text, captured
    if kind == "missing-folder":
        assert "live tree could not be read" in captured.get("note", ""), captured
