"""Keep a minimal diagnostic for the older review fixtures' unavailable session frame.

This is environment evidence, not a product finding. Run separately with --targets.
"""
import sys

from g6.harness import session_frame
from tests.harness.test_patch_review import _git


def test_real_session_frame_can_bind(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "inert.txt").write_text("fixture only\n")
    _git(repo, "init", "-q")
    _git(repo, "add", ".")
    _git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", "commit", "-qm", "base")
    failures = []

    def trace(frame, event, arg):
        if event == "exception" and isinstance(arg[1], (PermissionError, ValueError)) and len(failures) < 16:
            failures.append(f"{frame.f_code.co_filename}:{frame.f_lineno}: {arg[1]}")
        return trace

    previous = sys.gettrace()
    try:
        sys.settrace(trace)
        boundary = session_frame.bind("review-sandbox-diagnostic", repo, "inert task", "HEAD",
                                      client="codex", phase="repair")
    finally:
        sys.settrace(previous)
    assert boundary is not None, "\n".join(failures)
