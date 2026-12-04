"""Follow-up calls are reply data and three report lines, never a changed decision."""
import time
from types import SimpleNamespace

from g6.harness import patch_review, resolution
from g6.mcp.review_reply import compact


def test_reply_follow_up_is_additive(monkeypatch):
    args = (SimpleNamespace(repo="repo", base_commit="b" * 40, files=[]),
            [{"id": "R", "text": "behaviour", "checks": [], "status": "not_established",
              "kind": "requirement", "provenance": "stated", "reason": "no stated check"}],
            [], [], [], [], [], {}, {}, [], "a" * 64, "", {}, time.monotonic())
    reply = patch_review._reply(*args, task="task")
    assessment = reply["assessment"]
    calls = assessment["completion"]["follow_up"]
    assert calls == resolution.build(assessment, repo="repo", task="task")
    assert calls[0] in compact(reply, "job", None)["assessment"]["next_actions"]
    assert "g6_review_patch" in assessment["report"]
    monkeypatch.setattr(resolution, "build", lambda *a, **kw: [])
    assert patch_review._reply(*args, task="task")["assessment"]["outcome"] == assessment["outcome"]
