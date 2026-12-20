"""Review-only adapter: recorded observations test wiring, never claim real confinement."""
from contextlib import contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.workforce import patch_checks, repo_tests
from tests.host_guard import restore_host_guard


def change(before, after):
    # A real Change holds only test files in before/after (repo_tests.change); review_change reads the changed
    # sources itself (repo_tests.related_texts), which the ``sources_read`` fixture answers from ``read``.
    return SimpleNamespace(sources=["words.py"], before={}, after={}, read=({"words.py": before}, {"words.py": after}),
                           repo=Path("."), base="HEAD", base_commit="b" * 40)


@pytest.fixture(autouse=True)
def sources_read(monkeypatch):
    monkeypatch.setattr(repo_tests, "related_texts", lambda one, related: one.read)


def test_a_real_change_s_sources_are_compared(tmp_path, monkeypatch):
    # A changed source is compared from the repository itself: a real Change carries no source text.
    import subprocess

    monkeypatch.undo()
    restore_host_guard(monkeypatch)
    monkeypatch.setattr(patch_checks, "_observe", lambda *a, **k: pytest.fail("unsupported input executed"))

    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                        "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)

    (tmp_path / "words.py").write_text("def f(x):\n    return x.strip()\n", encoding="utf-8")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "base")
    (tmp_path / "words.py").write_text("def f(x):\n    return x.strip(' ')\n", encoding="utf-8")
    one = repo_tests.change(repo_tests.checked_repo(str(tmp_path)), "HEAD")
    assert list(one.sources) == ["words.py"] and one.before == one.after == {}
    got = patch_checks.review_change(one, deadline=float("inf"))
    assert [(item["module"], item["function"]) for item in got["functions"]] == [("words.py", "f")], got


def test_unsupported_inputs_are_named_without_starting_a_child(monkeypatch):
    monkeypatch.setattr(patch_checks, "_observe", lambda *a, **k: pytest.fail("unsupported input executed"))
    got = patch_checks.review_change(change("def f(x):\n    return x.strip()\n",
                                           "def f(x):\n    return x.strip(' ')\n"), deadline=float("inf"))
    assert got["status"] == "not_run"
    assert got["functions"][0]["function"] == "f" and got["functions"][0]["reason"]


def test_expired_deadline_reports_the_skip_without_copying(monkeypatch):
    monkeypatch.setattr(repo_tests, "repository_copy", lambda *a, **k: pytest.fail("expired review copied"))
    got = patch_checks.review_change(change("", ""), deadline=0)
    assert got["status"] == "not_run" and "deadline" in got["reason"]


@pytest.mark.parametrize("different", [False, True, None], ids=["same", "changed", "boundary-refused"])
def test_supported_functions_reuse_both_revision_runner_and_its_limit(monkeypatch, different):
    one = change("def f(x):\n    return x < 0\n", "def f(x):\n    return x < 1\n")
    calls, copies, baselines = [], [], []
    monkeypatch.setattr(patch_checks.time, "monotonic", lambda: 10)
    monkeypatch.setattr(patch_checks.truth, "LAST_RUN", {})
    monkeypatch.setattr(repo_tests, "diff_text", lambda *a: "same patch")
    monkeypatch.setattr(repo_tests, "change", lambda *a: one)
    monkeypatch.setattr(patch_checks.confine, "run_folder", lambda **k: nullcontext("."))

    @contextmanager
    def copy(*args, **kwargs):
        copies.append(kwargs)
        yield Path(".")

    @contextmanager
    def base(*args, **kwargs):
        baselines.append(True)
        yield

    def observe(repo, module, name, inputs, scratch, timeout):
        calls.append((module, name, inputs, timeout))
        if different is None:
            patch_checks.truth.LAST_RUN.clear()
            patch_checks.truth.LAST_RUN["refused"] = "fixture boundary unavailable"
            return None, {"executed": False, "started": False}
        return [different and len(calls) == 2] * len(inputs), {"executed": True, "started": True}

    monkeypatch.setattr(repo_tests, "repository_copy", copy)
    monkeypatch.setattr(repo_tests, "_base_revision", base)
    monkeypatch.setattr(patch_checks, "_observe", observe)
    got = patch_checks.review_change(one, deadline=20)
    assert len(calls) == len(copies) == 2 and baselines == [True]
    assert all(0 < call[3] <= 10 for call in calls)
    assert len(calls[0][2]) <= patch_checks.MAX_INPUTS
    if different is None:
        assert got["status"] == "not_run" and "fixture boundary unavailable" in got["functions"][0]["reason"]
    else:
        assert got["status"] == "observed"
        assert got["functions"][0]["status"] == ("changed" if different else "same")


def test_function_cap_names_the_unmeasured_remainder():
    before = "".join(f"def f{i}(x):\n    return x < 0\n" for i in range(patch_checks.MAX_FUNCTIONS + 1))
    after = before.replace("< 0", "< 1")
    got = patch_checks.review_change(change(before, after), deadline=float("inf"))
    assert got["status"] == "not_run" and len(got["functions"]) == patch_checks.MAX_FUNCTIONS
    assert "at most" in got["reason"]
