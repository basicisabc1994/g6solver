"""Candidate: critic timeout installation still consumes a loop-clock absolute end."""
from types import SimpleNamespace

from g6.core import keys
from g6.harness import completion_loop as loop, investigator as inv


def exercise(tmp_path, monkeypatch, offset):
    sent = []
    monkeypatch.setattr(keys, "read", lambda: {})
    monkeypatch.setattr(loop, "_clock", lambda: 100.0)
    monkeypatch.setattr(inv.time, "monotonic", lambda: offset + 100.0)
    monkeypatch.setattr(loop, "_shown", lambda *a: SimpleNamespace(masked="diff"))
    monkeypatch.setattr(loop, "_pack", lambda *a: "pack")
    monkeypatch.setattr(loop, "_masked_pack", lambda *a: ("pack", False))
    monkeypatch.setattr(loop.consent, "guard", lambda caller: caller)
    monkeypatch.setattr(loop.cloud, "repository_source", lambda *a: "repository")
    monkeypatch.setattr(loop, "critic_report", lambda *a, **k:
                        dict(verdict="none", rule="", why="", test="", error=""))

    class Caller:
        timeout = 600

        def complete(self, *args):
            loop.component_process.checkpoint()
            sent.append(self.timeout)
            return "offline"

    record = loop.run_critic(SimpleNamespace(repo=tmp_path, sources=()), "rule", Caller(), "system", tmp_path,
                             patch=SimpleNamespace(text="diff"), deadline=130.0)
    return sent, record


def test_critic_converts_ceiling_before_monotonic_installer(tmp_path, monkeypatch):
    sent, record = exercise(tmp_path, monkeypatch, 10_000.0)
    assert sent == [30.0] and record["review_returned"], (sent, record)


def test_control_critic_with_common_clock_origin(tmp_path, monkeypatch):
    sent, record = exercise(tmp_path, monkeypatch, 0.0)
    assert sent == [30.0] and record["review_returned"]
