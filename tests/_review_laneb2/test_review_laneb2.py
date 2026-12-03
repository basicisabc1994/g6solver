"""Review 2 of "tests a change reaches" (commit bcf308d1 against aad1c86a). Each finding: one failing test and a
passing control. Self-contained; real git in temporary folders only; no host program, no network, no test run.
"""
from __future__ import annotations

import os
import random
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest

from g6.harness import patch_review as review
from g6.workforce import repo_tests as rt
from g6.workforce import verify

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           **{key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args],
                          check=True, capture_output=True, text=True, env=GIT_ENV).stdout


def make_repo(root: Path, files: dict[str, str | bytes]) -> Path:
    write(root, files)
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "base")
    return root


def write(root: Path, files: dict[str, str | bytes]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))


# --- the recorded-run harness of tests/_review_laneb1 (copied: importlib mode, no sibling imports) -----------------

PASSED_PHASES = {"setup": "passed", "call": "passed", "teardown": "passed"}
REAL_LEFT = review._left


def recorded(passed=(), failed=(), *, verdict=None, output="", messages=None, collection_stopped=None, **more):
    outcomes = {**{node: dict(PASSED_PHASES) for node in passed},
                **{node: {"setup": "passed", "call": "failed", "teardown": "passed"} for node in failed}}
    verdict = verdict or ("failed" if failed else "passed")
    messages = messages or {}
    bad = len(failed) + len(set(messages) - set(outcomes))
    return {"verdict": verdict, "said": "", "rootdir": "", "passed": len(passed), "failed": bad, "not_passed": 0,
            "total": len(passed) + bad, "deselected": 0, "test_outcomes": outcomes, "collected_ids": sorted(outcomes),
            "omitted_ids": [], "changed": [], "output": output, "seconds": 0.25, "python": sys.executable,
            "interpreter_source": "g6", "command": "pytest", "isolation": {"backend": "synthetic-unit-fixture", "why": ""},
            "failed_ids": list(failed), "setup_errors": {}, "degraded": verdict not in ("passed", "failed"),
            "receipt": "", "failure_messages": messages, "collection_stopped": collection_stopped, **more}


LOADED_NOTHING_CHANGED = {"loaded_complete": True, "loaded_inside": {"conftest": "conftest.py"}, "loaded_outside": {}}
LOADED_THE_CHANGE = {"loaded_complete": True, "loaded_inside": {"calc": "calc.py"}, "loaded_outside": {}}
NODE = "tests/test_stated.py::test_sum"
TIER_ONE = recorded([NODE], **LOADED_THE_CHANGE)
LEGACY = "tests/test_legacy.py"
REPLAY_REGRESSED = {"verdict": "not_run", "said": "recorded comparison", "baseline": "passed", "patched": "failed",
                    "output": "", "rootdir": "", "test_outcomes": None, "failed_ids": [], "setup_errors": {},
                    "collected_ids": [], "omitted_ids": []}


def assess(monkeypatch, *, tier_one, derived: dict[str, dict], replay: dict[str, dict] | None = None,
           selection: dict[str, list[dict]] | None = None):
    from g6.harness import change_map, library_review_gate
    from g6.harness.workflow import evidence

    calls = []

    def execute(root, ids, *, change=None, **kw):
        calls.append(("base" if change is not None else "patch", list(ids)))
        if change is not None:
            return {rel: (replay or {})[rel] for rel in ids}
        return tier_one if ids == [NODE] else derived[ids[0]]

    reasons = selection or {rel: [{"rule": "imports", "distance": 1}] for rel in derived}
    monkeypatch.setattr(rt, "related_texts", lambda *a: ({}, {}))
    monkeypatch.setattr(rt, "test_related", lambda *a: [])
    monkeypatch.setattr(rt, "loadable_changes", lambda *a: {})
    monkeypatch.setattr(rt, "ignored_inputs", lambda *a: rt.Ignored((), {}, True))
    monkeypatch.setattr(rt, "diff_text", lambda *a: "")
    monkeypatch.setattr(rt, "derive_tests", lambda *a, **kw: (rt.TestSelection(reasons, rt.MAX_DERIVED), 0))
    monkeypatch.setattr(library_review_gate, "apply_review", lambda *a: None)
    monkeypatch.setattr(evidence, "capture_sources", lambda *a: {})
    monkeypatch.setattr(review, "_check_shas", lambda *a: {NODE: "c" * 64})
    monkeypatch.setattr(review, "_execute", execute)
    monkeypatch.setattr(review, "_at_base", lambda *a: [])
    monkeypatch.setattr(review, "_run_again", lambda *a: {})
    monkeypatch.setattr(review, "_closing", lambda *a, **kw: ({NODE: False}, [], {}))
    monkeypatch.setattr(review, "_gate", lambda *a: {"receipts": [], "findings": []})
    monkeypatch.setattr(review, "_change_neighbourhood", lambda *a, **kw: change_map.empty())
    monkeypatch.setattr(Path, "exists", lambda self: True)
    root = Path.cwd()
    change = rt.Change(root, "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    req = review.Requirement(id="R1", text="The sum is preserved", checks=[NODE], kind="preserve")
    now = review.time.monotonic()
    assessment = review._assess(root, change, [req], [NODE], [NODE], {NODE: NODE}, {}, "a" * 64, "sum", "", {},
                                deadline=now + 30, limit=now + 40, started=now)["assessment"]
    return assessment, calls


def _codes(assessment) -> set[str]:
    return {reason["code"] for reason in assessment["reasons"]}


# --- Q2: a base run cut off by the clock (or crashed) reads as "did not pass at the base commit either" ---------------

def _replay_through_run_before(monkeypatch, tmp_path, base_verdict: str) -> dict:
    """The real ``repo_tests.run_before`` (what ``patch_review._execute`` calls with ``change``), its copy and base
    restore replaced by no-ops and its one process seam (``_run``) by a recorded base run of ``base_verdict``."""
    copy = tmp_path / "copy"

    @contextmanager
    def no_copy(repo, *, deadline, before=None, report=None, base=None):
        write(copy, dict(before or {}))
        yield copy

    @contextmanager
    def no_restore(change, folder, deadline, keep=frozenset(), materialised=None):
        yield

    runs = []

    def base_run(folder, tests, **kw):
        runs.append(list(tests))
        said = "the tests did not finish within 3 seconds" if base_verdict == "timed_out" else "the process crashed"
        return {**recorded(verdict=base_verdict, **LOADED_THE_CHANGE), "said": said}

    monkeypatch.setattr(rt, "repository_copy", no_copy)
    monkeypatch.setattr(rt, "_base_revision", no_restore)
    monkeypatch.setattr(rt, "interpreter", lambda repo: sys.executable)
    monkeypatch.setattr(rt, "_run", base_run)
    change = rt.Change(tmp_path, "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    out = rt.run_before(replace(change, before={LEGACY: "from calc import add\n"}), timeout_s=3, require_isolation=True)
    assert runs == [[LEGACY]]                     # only the base run started; it never ran on the patch
    return out[LEGACY]


def test_q2_control_a_derived_file_failing_at_the_base_commit_too_is_an_unknown_not_a_defect(monkeypatch):
    replay = {LEGACY: {**REPLAY_REGRESSED, "baseline": "failed", "patched": None}}
    assessment, calls = assess(monkeypatch, tier_one=TIER_ONE,
                               derived={LEGACY: recorded([], [LEGACY + "::test_add"], **LOADED_THE_CHANGE)}, replay=replay)
    assert ("base", [LEGACY]) in calls
    assert assessment["outcome"] == "supported_within_scope", assessment["reasons"]
    assert any("did not pass at the base commit either" in text for text in assessment["unknowns"])


@pytest.mark.parametrize("base_verdict", ["timed_out", "crashed"])
def test_q2_a_base_run_that_gave_no_result_is_not_read_as_failing_there(monkeypatch, tmp_path, base_verdict):
    """patch_review's docstring, outcome 3: a test that touches a changed module failing on the patch "where G6 cannot
    say it passed at the base commit (... the time budget spent, ... a base run that never happened ...)" is
    ``derived_test_not_compared``.  A base run cut off by its timeout (or crashed) says nothing about the base commit,
    yet ``_on_base`` reads any baseline that is not "passed" as "did not pass at the base commit either ... so G6 does
    not count it as a defect of this patch" and raises no reason."""
    replay = _replay_through_run_before(monkeypatch, tmp_path, base_verdict)
    assert replay["verdict"] == "not_run" and replay["baseline"] == base_verdict          # ground: what run_before gives
    assessment, calls = assess(monkeypatch, tier_one=TIER_ONE,
                               derived={LEGACY: recorded([], [LEGACY + "::test_add"], **LOADED_THE_CHANGE)},
                               replay={LEGACY: replay})
    assert ("base", [LEGACY]) in calls
    said = [text for text in assessment["unknowns"] if "did not pass at the base commit either" in text]
    assert "derived_test_not_compared" in _codes(assessment), (assessment["outcome"], sorted(_codes(assessment)), said)


# --- W1: "this absence is information only" (patch_review docstring) against the issuer rewrite --------------------

STATED_FILE = "tests/test_stated.py"


@pytest.mark.parametrize("loading, expected", [(LOADED_THE_CHANGE, "failed")], ids=["control_loaded"])
def test_w1_control_a_failure_seen_in_a_tier_two_run_reaches_the_issuer_as_a_failure(monkeypatch, loading, expected):
    replay = {STATED_FILE: dict(REPLAY_REGRESSED)}
    assessment, _ = assess(monkeypatch, tier_one=TIER_ONE, derived={STATED_FILE: recorded([], [NODE], **loading)},
                           replay=replay)
    derived = [one for one in assessment["requirement_evidence"]["observed"] if one["run"] == ["derived"]]
    assert derived and derived[0]["verdicts"][NODE] == expected


def test_w1_the_absence_of_the_change_from_the_inventory_is_information_only(monkeypatch):
    """patch_review's docstring (added at bcf308d1): the inventory "cannot see a module whose import raised ...; this
    absence is information only", and (unchanged) "a failure seen between two passes reaches the issuer too".  The
    stated check failed in tier 2's run of its own file; that run's inventory lacks the changed module (what a real run
    records when the changed module raised on import), and the issuer is told ``changed_code_not_loaded``."""
    replay = {STATED_FILE: dict(REPLAY_REGRESSED)}
    assessment, _ = assess(monkeypatch, tier_one=TIER_ONE,
                           derived={STATED_FILE: recorded([], [NODE], **LOADED_NOTHING_CHANGED)}, replay=replay)
    assert assessment["outcome"] == "defect_detected"                                   # control: the regression found
    derived = [one for one in assessment["requirement_evidence"]["observed"] if one["run"] == ["derived"]]
    # LEAD NOTE 2026-12-02 (ruling W1): the code is as ruled (D-5 keeps the issuer rewrite); the sentence now says the
    # absence decides no outcome and a stated check's verdict in such a run reaches the issuer as changed_code_not_loaded.
    assert derived and derived[0]["verdicts"][NODE] == "changed_code_not_loaded", derived
    from g6.harness import patch_review
    doc = " ".join(patch_review.__doc__.split())
    assert "this absence decides no outcome" in doc and "information only" not in doc


# --- W2: repo_tests' docstring: oversized files "give no import edge or stem match" --------------------------------

BIG = 1_000_001


def test_w2_control_an_unchanged_oversized_module_between_test_and_change_breaks_the_chain_and_is_named(tmp_path):
    files = {"pkg/__init__.py": "", "pkg/core.py": "X = 1\n", "pkg/big.py": "from pkg.core import X\n" + "#" * BIG,
             "tests/test_api.py": "from pkg.big import X\n"}
    write(tmp_path, files)
    unread: dict[str, str] = {}
    selected = verify.test_selection(tmp_path, ["pkg/core.py"], candidates=list(files), not_read=unread)
    assert "tests/test_api.py" not in selected
    assert unread == {"pkg/big.py": "exceeds 1000000 bytes; not read"}


def test_w2_an_oversized_changed_module_gives_no_import_edge_or_stem_match(tmp_path):
    """repo_tests' module docstring (added at bcf308d1): "oversized and OS-unreadable files are named, not read, and
    give no import edge or stem match".  A changed oversized module is named and not read, but it still receives import
    edges and its stem still matches (the behaviour is right; the sentence is not true of it)."""
    files = {"pkg/__init__.py": "", "pkg/big.py": "X = 1\n" + "#" * BIG,
             "tests/test_api.py": "from pkg.big import X\n", "tests/test_words.py": "# the big table\n"}
    write(tmp_path, files)
    unread: dict[str, str] = {}
    selected = verify.test_selection(tmp_path, ["pkg/big.py"], candidates=list(files), not_read=unread)
    assert unread == {"pkg/big.py": "exceeds 1000000 bytes; not read"}                  # control: named, not read
    # LEAD NOTE 2026-12-02 (ruling W2): the sentence now says an oversized file gives no import edge from its own text
    # and no stem match in it, and tests which import or name it are still selected; pin that behaviour and the words.
    assert "tests/test_api.py" in selected and "tests/test_words.py" in selected, selected
    from g6.workforce import repo_tests
    doc = " ".join(repo_tests.__doc__.split())
    assert "no import edge from their own text and no stem match in it" in doc


# --- sound: the roots bound gives every file the names all roots give -------------------------------------------

def _random_tree(rng: random.Random) -> tuple[list[str], tuple[str, ...]]:
    folders = ["", "src", "lib", "src/pkg", "src/pkg/sub", "pkg", "pkg/sub", "pkg/sub/deep", "tests", "tests/unit",
               "lib/ns", "lib/ns/inner", "app-1", "app-1/pkg", "area/tests", "1bad", "src/1bad/pkg"]
    files = set()
    for folder in folders:
        prefix = f"{folder}/" if folder else ""
        if rng.random() < 0.5:
            files.add(prefix + "__init__.py")
        for name in rng.sample(["core.py", "util.py", "test_core.py", "test_util.py", "conftest.py"], rng.randint(0, 3)):
            files.add(prefix + name)
    roots = tuple(rng.sample(["lib", "lib/ns", "./lib", "src/", "app-1", "nowhere", "", "."], rng.randint(0, 3)))
    return sorted(files), roots


@pytest.mark.parametrize("seed", range(40))
def test_sound_ancestor_roots_give_every_file_the_names_all_roots_give(tmp_path, monkeypatch, seed):
    files, roots = _random_tree(random.Random(seed))
    real, seen = rt._import_names, {}

    def spy(rel, given):
        given = list(given)
        seen[rel] = given
        return real(rel, given)

    monkeypatch.setattr(rt, "_import_names", spy)
    verify.test_selection(tmp_path, [files[0]], candidates=files, roots=roots, read_file=lambda path: "")
    everything = sorted(set().union(*seen.values()) | set(roots) | {".", "src"})
    assert set(seen) == set(files)
    for rel, given in seen.items():
        assert real(rel, given) == real(rel, everything), (rel, given, everything)


# --- sound: the size bound never drops a reaching test file silently, and keeps a changed one ---------------------

def test_sound_an_oversized_reaching_test_is_named_and_an_oversized_changed_test_is_still_selected(tmp_path):
    base = {"calc.py": "def add(a, b):\n    return a - b\n", "tests/test_small.py": "from calc import add\n",
            "tests/test_big.py": "from calc import add\n" + "#" * BIG, "tests/test_edited.py": "from calc import add\n"}
    repo = make_repo(tmp_path / "repo", base)
    write(repo, {"calc.py": "def add(a, b):\n    return a + b\n",
                 "tests/test_edited.py": "from calc import add\n" + "#" * BIG})
    selected, more = rt.derive_tests(rt.change(repo))
    assert list(selected) == ["tests/test_edited.py", "tests/test_small.py"] and more == 0
    assert selected.completed is True
    assert selected.not_read == {"tests/test_big.py": "exceeds 1000000 bytes; not read",
                                 "tests/test_edited.py": "exceeds 1000000 bytes; not read"}
    notes = rt.selection_notes(selected)
    assert "tests/test_big.py: exceeds 1000000 bytes; not read" in notes


def test_sound_an_expired_clock_returns_an_incomplete_empty_selection_and_reads_nothing(tmp_path):
    repo = make_repo(tmp_path / "repo", {"calc.py": "X = 1\n", "tests/test_calc.py": "from calc import X\n"})
    write(repo, {"calc.py": "X = 2\n"})
    change = rt.change(repo)
    read = []
    ticks = iter([False, False, False, True])   # expires during selection, after the listing
    selected, more = rt.derive_tests(change, read_file=lambda path: read.append(path) or path.read_text(),
                                     time_up=lambda: next(ticks, True))
    assert (list(selected), more, selected.completed, selected.not_read) == ([], 0, False, {})
    full, _ = rt.derive_tests(change)                                                    # control
    assert list(full) == ["tests/test_calc.py"] and full.completed is True
