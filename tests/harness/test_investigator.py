# SPDX-License-Identifier: Apache-2.0
"""Offline round protocol tests. Recorded runner results do not establish confinement."""
from __future__ import annotations

import json
import shutil
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.workforce import repo_tests

ISSUE = "add returns the sum of integers. For example add(2, 3) is 5."


def api():
    from g6.harness import investigator
    return investigator


def probe(ident="symptom", kind="symptom", **more):
    return {"id": ident, "kind": kind, "path": f"tests/test_{ident}.py",
            "quotes": [] if kind == "kept" else ["add returns the sum of integers."],
            "target": "calc:add", "rationale": "Exercise the stated arithmetic rule.", **more}


def write_round(records, sources=None):
    def write(request):
        for record in records:
            path = request.workspace / record["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text((sources or {}).get(record["id"], "def test_probe():\n    assert True\n"),
                            encoding="utf-8", newline="\n")
        (request.workspace / "probes.json").write_text(json.dumps(records), encoding="utf-8", newline="\n")
    return write


@pytest.fixture
def world(tmp_path, monkeypatch):
    root = tmp_path / "user"
    (root / "tests").mkdir(parents=True)
    (root / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (root / "tests/test_existing.py").write_text("# existing\n", encoding="utf-8")
    change = repo_tests.Change(root, "HEAD", "base", "head", ("calc.py",), {}, {}, ("calc.py",), ())
    copies, runs = [], []

    @contextmanager
    def copy(repo, *, deadline, **kw):
        # Only this test's synthetic repository; stand in for owner-only run_folder.
        with tempfile.TemporaryDirectory(dir=tmp_path) as folder:
            target = Path(folder) / "repo"
            shutil.copytree(repo, target)
            copies.append(target)
            yield target

    @contextmanager
    def revision(change, copy, deadline, **kw):
        (copy / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
        yield

    def run(change, placed, source, node, *, at_base, timeout_s, **kw):
        import sys

        runs.append((placed, at_base, source, timeout_s))
        result = "passed" if placed.endswith("test_kept.py") else (
            "failed" if at_base or placed.endswith("test_variant_bad.py") else "passed")
        outcomes = {node + "::test_probe": {"setup": "passed", "call": result, "teardown": "passed"}}
        failed = list(outcomes) if result == "failed" else []
        return {"verdict": result, "said": "", "passed": int(result == "passed"), "failed": len(failed),
                "not_passed": 0, "total": 1, "deselected": 0, "test_outcomes": outcomes,
                "collected_ids": list(outcomes), "omitted_ids": [], "changed": [], "output": "",
                "probe_observations": repo_tests.probe_observations(""), "seconds": 0.25, "python": sys.executable,
                "interpreter_source": "g6", "command": "pytest", "isolation": {"backend": "synthetic-unit-fixture",
                "why": ""}, "failed_ids": failed, "setup_errors": {}, "degraded": False,
                "receipt": f"receipt-{len(runs)}", "rootdir": "", "loaded_outside": {}, "loaded_complete": True,
                **({"failure_messages": {n: "AssertionError" for n in failed}} if failed else {})}

    monkeypatch.setattr(repo_tests, "repository_copy", copy)
    monkeypatch.setattr(repo_tests, "_base_revision", revision)
    from g6.harness import verification_search
    monkeypatch.setattr(verification_search, "_run_check", run)
    monkeypatch.setattr(repo_tests, "diff_text", lambda change: "-return a-b\n+return a+b")
    monkeypatch.setattr(repo_tests, "diff_read", lambda change: repo_tests.DiffRead(
        "-return a-b\n+return a+b",
        (repo_tests.FileRead("calc.py", "return a+b\n", base="0" * 40, old=b"return a-b\n"),)))
    return SimpleNamespace(change=change, runs=runs, copies=copies)


def investigate(world, rounds, **budget):
    mod = api()
    session = mod.ScriptedSession(rounds)
    factory = mod.SessionFactory({"codex": lambda: session})
    report = mod.investigate(world.change, ISSUE, session_factory=factory, budget=mod.InvestigationBudget(**budget))
    return report, session


@pytest.mark.parametrize("fails", [False, True])
@pytest.mark.parametrize("cycle", [False, True])
def test_completion_timeout_reaches_every_wrapper_and_restores_exactly(tmp_path, fails, cycle):
    mod = api()
    seen = []

    class Sender:
        timeout = 600
        inner_reads = 0

        @property
        def inner(self):
            self.inner_reads += 1
            assert self.inner_reads == 1, "wrapper cycle was revisited"
            return outer if cycle else None

        def complete(self, *args):
            seen.append([getattr(level, "timeout") for level in levels])
            if fails:
                raise RuntimeError("offline send failed")
            return '{"probes": []}'

    sender = Sender()
    middle = SimpleNamespace(inner=sender, timeout=None)
    outer = SimpleNamespace(inner=middle, timeout=1200, complete=sender.complete)
    levels = [outer, middle, sender]
    request = mod.RoundRequest(workspace=tmp_path, base=tmp_path, patch=tmp_path,
        issue=ISSUE, diff="", instruction="plan", round=1, seconds=10, results=[], refused=[],
        change_map={}, grep=[], context_cuts={}, repo=tmp_path, data={})
    session = mod.CompletionSession(outer, "codex")
    if fails:
        with pytest.raises(RuntimeError, match="offline send failed"):
            session.run(request)
    else:
        session.run(request)
    assert seen == [[10, 10, 10]]
    assert [level.timeout for level in levels] == [1200, None, 600]
    assert session.timeout_not_enforced == []


def test_completion_restores_absent_timeout(tmp_path):
    mod = api()
    caller = SimpleNamespace(complete=lambda *args: '{"probes": []}')
    request = mod.RoundRequest(workspace=tmp_path, base=tmp_path, patch=tmp_path,
        issue=ISSUE, diff="", instruction="plan", round=1, seconds=10, results=[], refused=[],
        change_map={}, grep=[], context_cuts={}, repo=tmp_path, data={})
    mod.CompletionSession(caller, "codex").run(request)
    assert not hasattr(caller, "timeout")


@pytest.mark.parametrize("unavailable", ["readonly", "slots", "getter", "ignored"])
@pytest.mark.parametrize("fails", [False, True])
def test_unsettable_timeout_still_runs_and_records_round_limit(world, unavailable, fails):
    mod = api()
    seen = []
    sender = SimpleNamespace(timeout=600)

    class Wrapper:
        __slots__ = ("inner",)

        def __init__(self):
            self.inner = sender

        def complete(self, *args):
            seen.append(sender.timeout)
            if fails:
                raise RuntimeError("offline send failed")
            return '{"probes": []}'

    class ReadOnly(Wrapper):
        @property
        def timeout(self):
            return 1200

    class BadGetter(Wrapper):
        @property
        def timeout(self):
            raise ValueError("offline getter unavailable")

    class IgnoredSetter(ReadOnly):
        @ReadOnly.timeout.setter
        def timeout(self, value):
            pass

    caller = {"readonly": ReadOnly, "slots": Wrapper, "getter": BadGetter,
              "ignored": IgnoredSetter}[unavailable]()
    session = mod.CompletionSession(caller, "codex")
    report = mod.investigate(world.change, ISSUE,
        session_factory=mod.SessionFactory({"codex": lambda: session}),
        budget=mod.InvestigationBudget(max_rounds=1, max_runs=2))
    assert len(seen) == 1 and 0 < seen[0] <= 180
    assert sender.timeout == 600
    assert "Investigator time limit was not enforceable at caller level 0 (round 1)" in report.not_reached
    assert report.rounds == 1 and not world.runs
    assert report.stop_reason == ("session failed (RuntimeError)" if fails else "no new probes")


def test_four_probe_results_and_round_feedback(world):
    records = [probe(), probe("variant_good", "variant"), probe("variant_bad", "variant"), probe("kept", "kept")]
    report, session = investigate(world, [write_round(records), write_round([])])
    assert [(r["base"], r["patch"]) for r in report.results] == [
        ("failed", "passed"), ("failed", "passed"), ("failed", "failed"), ("passed", "passed")]
    assert all(r["quotes_verified"] and r["written_by"] == "investigator" and r["round"] == 1 for r in report.results)
    assert report.results[0]["receipts"] == {"base": "receipt-1", "patch": "receipt-2"}
    assert session.requests[1].results == report.results
    assert report.rounds == 2 and report.runs_used == 8 and report.stop_reason == "no new probes"
    assert "outcome" not in json.dumps(report.model_dump(mode="json"))
    assert "4 probes" in report.markdown()
    assert report.elapsed_s >= 0


def test_nonverbatim_quote_is_recorded_but_runs_and_whitespace_is_normalised(world):
    report, _ = investigate(world, [write_round([probe(quotes=["sum of floats"]),
                                                probe("spaced", quotes=["add returns\n the sum of integers."])])])
    assert [r["quotes_verified"] for r in report.results] == [False, True]
    assert len(world.runs) == 4


@pytest.mark.parametrize("path,source,edit", [
    ("tests/conftest.py", "# forbidden", None),
    ("tests/test_plugin.py", "def pytest_configure(config):\n    pass\n", None),
    ("tests/test_plugin.py", "pytest_plugins = ['elsewhere']\n", None),
    ("test_outside.py", "# forbidden", None),
    ("tests/test_existing.py", "# replaced", None),
    ("tests/test_new.py", "# new", "patch/calc.py"),
    ("tests/test_new.py", "# new", "base/tests/test_existing.py"),
])
def test_unsafe_round_is_refused_and_never_run(world, path, source, edit):
    record = probe(path=path)
    def write(request):
        write_round([record], {"symptom": source})(request)
        if edit:
            (request.workspace / edit).write_text("# changed", encoding="utf-8")
    report, _ = investigate(world, [write])
    assert not report.results and not world.runs
    assert report.refused and all(r["reason"] for r in report.refused)


@pytest.mark.parametrize("limits,rounds,runs,reason", [
    ({"max_runs": 3}, 1, 2, "run budget"),
    ({"max_rounds": 2}, 2, 4, "round limit"),
    ({"max_runs": 0}, 0, 0, "run budget"),
    ({"deadline": 0}, 0, 0, "wall-clock limit"),
])
def test_limits_stop_an_endless_writer(world, limits, rounds, runs, reason):
    callbacks = [write_round([probe(f"probe_{i}")]) for i in range(10)]
    report, _ = investigate(world, callbacks, **limits)
    assert (report.rounds, report.runs_used, report.stop_reason) == (rounds, runs, reason)
    assert reason in report.not_reached


def test_empty_first_round_stops(world):
    report, _ = investigate(world, [write_round([])])
    assert (report.rounds, report.runs_used, report.stop_reason) == (1, 0, "no new probes")
    assert "no variant probes: no verbatim rule quote" in report.not_reached
    assert "could not reproduce" in report.not_reached


def test_other_family_selected_and_disclosed(world):
    mod = api()
    selected = []
    def build(family):
        selected.append(family)
        return mod.ScriptedSession([write_round([])])
    factory = mod.SessionFactory({"claude": lambda: build("claude"), "codex": lambda: build("codex")})
    report = mod.investigate(world.change, {"issue": ISSUE, "author_family": "claude_code"},
                            session_factory=factory, budget=mod.InvestigationBudget())
    assert selected == ["codex"]
    assert report.families == {"author": "claude", "investigators": ["codex"]}


def test_scratch_cleanup_and_user_bytes_unchanged(world):
    before = {p.relative_to(world.change.repo).as_posix(): p.read_bytes()
              for p in world.change.repo.rglob("*") if p.is_file()}
    report, session = investigate(world, [write_round([probe()])])
    assert report.results
    for request in session.requests:
        assert not request.workspace.is_relative_to(world.change.repo)
        assert not request.workspace.exists()
    assert all(not copy.exists() for copy in world.copies)
    assert before == {p.relative_to(world.change.repo).as_posix(): p.read_bytes()
                      for p in world.change.repo.rglob("*") if p.is_file()}


def test_hunting_instruction_and_context_are_supplied(world):
    report, session = investigate(world, [write_round([])])
    request = session.requests[0]
    plan = (Path(api().__file__).parent / "data/investigator.txt").read_text(encoding="utf-8")
    assert request.instruction == plan
    ordered = [plan.index(s) for s in ("1. Reproduce", "2. State the rule", "3. Siblings", "4. Kept")]
    assert ordered == sorted(ordered)
    assert all(s in plan for s in ("could not reproduce", "4-8", "probes.json", "no shell", "class 1"))
    assert request.issue == ISSUE and "+return a+b" in request.diff
    assert "targets" in request.change_map and "add" in json.dumps(request.grep)
    assert request.base != request.patch


def test_duplicate_id_or_edited_prior_probe_is_not_run_again(world):
    report, _ = investigate(world, [write_round([probe()]), write_round([probe()])])
    assert len(report.results) == 1 and len(world.runs) == 2
    assert report.refused


@pytest.mark.parametrize("update", [
    {"id": "BAD"}, {"kind": "unknown"}, {"quotes": []}, {"rationale": "a" * 401},
    {"extra": True}, {"path": "tests/../test_escape.py"}, {"path": "tests\\test_bad.py"},
    {"quotes": [""]}, {"kind": "kept", "quotes": ["rule"]},
])
def test_invalid_manifest_record_is_refused(world, update):
    # Invalid paths are only in the manifest, never created by this scripted writer.
    def write(request):
        (request.workspace / "probes.json").write_text(json.dumps([probe(**update)]), encoding="utf-8")
    report, _ = investigate(world, [write])
    assert not world.runs and report.refused


def test_session_error_is_reported_and_cleanup_still_occurs(world):
    def broken(request):
        raise RuntimeError("scripted failure")
    report, session = investigate(world, [broken])
    assert "session failed" in report.stop_reason and not world.runs
    assert not session.requests[0].workspace.exists()


def test_shared_authority_fixture_shape_validates():
    # Plain JSON fixture follows the binding shared interface; no authority import.
    record = {"probe": probe(), "quotes_verified": True, "base": "failed", "patch": "passed",
              "receipts": {"base": None, "patch": "fixture-receipt"}, "written_by": "investigator", "round": 1}
    assert api().ProbeResult.model_validate(record).model_dump(mode="json") == record


def test_factories_construct_without_keys_or_host_execution(monkeypatch):
    mod = api()
    from g6.core import host_models, keys
    def forbidden(*a, **kw):
        raise AssertionError("no key read or host process")
    monkeypatch.setattr(keys, "read", forbidden)
    monkeypatch.setattr(host_models, "_run", forbidden)
    assert mod.claude_factory().family == "claude"
    # LEAD NOTE 2026-11-30 (D-2): no Codex investigator session ships in this repair.


@pytest.mark.parametrize("ran,expected", [
    ({"verdict": "failed", "setup_errors": {"test_probe": "fixture failed"}}, "error"),
    ({"verdict": "passed", "test_outcomes": {
        "a": {"setup": "passed", "call": "passed", "teardown": "passed"},
        "b": {"setup": "skipped", "teardown": "passed"}}}, "error"),
    ({"verdict": "not_run"}, "not_run"),
    ({"verdict": "timed_out"}, "error"),
])
def test_run_errors_and_skips_are_not_reported_as_body_results(monkeypatch, ran, expected):
    mod = api()
    monkeypatch.setattr(mod.verification_search, "_run_check", lambda *a, **kw: ran)
    assert mod._run(None, mod.Probe.model_validate(probe()), "source", at_base=True, seconds=5)[0] == expected


def test_missing_receipt_id_is_null(monkeypatch):
    mod = api()
    monkeypatch.setattr(mod.verification_search, "_run_check", lambda *a, **kw: {"verdict": "passed", "receipt": ""})
    assert mod._run(None, mod.Probe.model_validate(probe()), "source", at_base=True, seconds=5)[1] is None


def test_real_confined_round_on_base_and_patch(bwrap_backend, tmp_path, monkeypatch):
    mod = api()
    from tests.workforce.test_repo_tests import make_repo, FIXED
    root = make_repo(tmp_path)
    (root / "calc.py").write_text(FIXED.replace("return a + b", "return a - b if a < 0 else a + b"),
                                  encoding="utf-8")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    records = [probe(), probe("variant_good", "variant"), probe("variant_bad", "variant"), probe("kept", "kept")]
    sources = {ident: f"from calc import add, sub\n\ndef test_probe():\n    assert {expression}\n"
               for ident, expression in {"symptom": "add(2, 3) == 5", "variant_good": "add(3, 4) == 7",
                                         "variant_bad": "add(-1, -2) == -3", "kept": "sub(5, 3) == 2"}.items()}
    session = mod.ScriptedSession([write_round(records, sources)])
    report = mod.investigate(repo_tests.change(root), ISSUE,
                            session_factory=mod.SessionFactory({"codex": lambda: session}),
                            budget=mod.InvestigationBudget(max_rounds=1, deadline=time.monotonic() + 90))
    assert [(r["base"], r["patch"]) for r in report.results] == [
        ("failed", "passed"), ("failed", "passed"), ("failed", "failed"), ("passed", "passed")]
    assert report.runs_used == 8 and all(r["quotes_verified"] for r in report.results)
