# SPDX-License-Identifier: Apache-2.0
"""Base comparisons need the caller's exact source, bound to the run's starting bytes."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
import sys

import pytest

from g6.core.ledger import digest
from g6.harness import verification_search as vs
from g6.workforce import repo_tests


@pytest.mark.parametrize("mode", ["exact", "replaced", "missing", "other-start", "unreadable"])
def test_base_source_attribution_preserves_the_ordinary_run(monkeypatch, mode):
    source = "def test_case():\n    assert 'caf\N{LATIN SMALL LETTER E WITH ACUTE}'\n"
    placed = "tests/test_case.py"
    files = {"calc.py": "a" * 64}
    copied = {**files, placed: hashlib.sha256(source.encode("utf-8")).hexdigest()}
    if mode == "replaced":
        copied[placed] = "b" * 64
    if mode == "missing":
        del copied[placed]
    change = repo_tests.Change(Path("."), "HEAD", "a" * 40, "a" * 40, (), {}, {}, (), ())
    calls = []

    @contextmanager
    def copy_tree(*args, **kwargs):
        assert kwargs["before"] == {placed: source}
        yield Path("synthetic-copy")

    @contextmanager
    def base_revision(*args, **kwargs):
        assert kwargs["keep"] == frozenset({placed})
        copied["calc.py"] = "c" * 64
        yield

    def snapshot(*args, **kwargs):
        if mode == "unreadable":
            raise OSError("synthetic snapshot unavailable")
        return dict(copied)

    def run(*args, **kwargs):
        calls.append(args[1])
        return {"verdict": "failed", "source_before": "f" * 64 if mode == "other-start" else digest(copied)}

    monkeypatch.setattr(repo_tests, "repository_copy", copy_tree)
    monkeypatch.setattr(repo_tests, "_base_revision", base_revision)
    monkeypatch.setattr(repo_tests, "_copy_snapshot", snapshot)
    monkeypatch.setattr(repo_tests, "interpreter", lambda *a: sys.executable)
    monkeypatch.setattr(repo_tests, "_run", run)
    ran = vs._run_check(change, placed, source, placed + "::test_case", at_base=True,
                        timeout_s=60, artefact=vs.ExecutionSnapshot(files, files), attribution_only=True)
    assert calls == [[placed + "::test_case"]]
    record = ran.pop("execution_artifact", None)
    assert ran == {"verdict": "failed", "source_before": "f" * 64 if mode == "other-start" else digest(copied)}
    assert bool(record) == (mode == "exact")
    if record:
        assert record["files"] == copied
        assert record["base_commit"] == change.base_commit


@pytest.mark.parametrize("observed", ["counterexample", "fails_on_base_too", "not_refuted"])
def test_a_base_dependent_reading_requires_an_attributed_base_run(monkeypatch, observed):
    from g6.harness import behaviour_runner

    activity = behaviour_runner.Activity({"result": observed, "intent": "preserve"})
    patch = {"version": "execution-run.v1", "artifact_digest": "a" * 64, "base_commit": "", "files": {}}
    activity.execution_artifacts.append(patch)
    assert not vs.attributed(activity, "a" * 64)
    activity.execution_artifacts.append({**patch, "base_commit": "b" * 40})
    assert vs.attributed(activity, "a" * 64)


@pytest.mark.parametrize("patch_digest", [None, "a" * 64, "c" * 64])
@pytest.mark.parametrize("base_digest", [None, "a" * 64, "c" * 64])
def test_a_change_pass_needs_its_patch_record_without_borrowing_from_base(patch_digest, base_digest):
    from g6.harness import behaviour_runner

    activity = behaviour_runner.Activity({"result": "not_refuted", "intent": "change"})
    if patch_digest is not None:
        activity.execution_artifacts.append({"artifact_digest": patch_digest, "base_commit": ""})
    # A run_at_base adapter may provide no record or one belonging to other bytes.
    activity.execution_artifacts.append({"artifact_digest": base_digest, "base_commit": "b" * 40})
    assert vs.attributed(activity, "a" * 64) == (patch_digest == "a" * 64)
