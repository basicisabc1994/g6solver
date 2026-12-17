"""Keep the bind setup's swallowed sandbox error visible; never a product finding."""
import subprocess

from g6.harness import session_frame
from g6.harness.workflow import adapters


def test_bind_setup_diagnostic(monkeypatch, tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    adapters.identities(repo, "Review routing")
    assert session_frame.bind("fu2-bind", repo, "Review routing", "HEAD", client="codex", phase="repair") is not None
