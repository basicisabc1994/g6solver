"""Review 1 of "tests a change reaches" (commit aad1c86a).  Each finding: one failing test and a passing control.

Self-contained; real git in temporary folders only; no host program, no network.
"""
from __future__ import annotations

import ast
import gc
import json
import os
import subprocess
import sys
import weakref
from pathlib import Path
from types import ModuleType

import pytest

from g6.harness import patch_review as review
from g6.workforce import repo_tests as rt
from g6.workforce import verify

SRC = str(Path(rt.__file__).resolve().parents[2])
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           **{key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args],
                          check=True, capture_output=True, text=True, env=GIT_ENV).stdout


def make_repo(root: Path, files: dict[str, str]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "base")
    return root


def write(root: Path, files: dict[str, str | bytes]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))


# --- F1: a top-level __init__.py makes selection loop for ever -----------------------------------------------------

CHILD = """
import json, sys
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from g6.workforce import repo_tests as rt
selected, more = rt.derive_tests(rt.change(Path(sys.argv[2])))
print(json.dumps([str.__str__(rel) for rel in selected]))
"""


def _derive_in_child(repo: Path, seconds: int = 40) -> list[str]:
    """derive_tests on a real repository in a child of this test, killed at ``seconds`` (subprocess.run kills it)."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    got = subprocess.run([sys.executable, "-I", "-c", CHILD, SRC, str(repo)], capture_output=True, text=True,
                         timeout=seconds, env=env)
    assert got.returncode == 0, got.stderr[-2000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


PACKAGED = {"pkg/__init__.py": "", "pkg/calc.py": "def add(a, b):\n    return a - b\n",
            "tests/__init__.py": "", "tests/test_calc.py": "from pkg.calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"}


def test_f1_control_a_packaged_repository_without_a_top_level_init_is_selected_promptly(tmp_path):
    repo = make_repo(tmp_path / "repo", PACKAGED)
    (repo / "pkg" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    assert _derive_in_child(repo) == ["tests/test_calc.py"]


def test_f1_a_top_level_init_file_does_not_hang_selection(tmp_path):
    """verify.test_selection walks up ``folder.parent`` while ``parent/__init__.py`` is known; PurePosixPath(".").parent
    is ".", so with a tracked top-level ``__init__.py`` the walk never ends.  Nothing bounds selection in time."""
    repo = make_repo(tmp_path / "repo", {**PACKAGED, "__init__.py": ""})
    (repo / "pkg" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    try:
        found = _derive_in_child(repo)
    except subprocess.TimeoutExpired:
        pytest.fail("derive_tests did not return in 40 s on a repository with a top-level __init__.py")
    assert "tests/test_calc.py" in found


# --- F2 / F3: what a selected file that "did not load the changed code" does to the outcome ------------------------

PASSED_PHASES = {"setup": "passed", "call": "passed", "teardown": "passed"}
REAL_LEFT = review._left


def recorded(passed=(), failed=(), *, verdict=None, output="", messages=None, collection_stopped=None, **more):
    """One recorded ``repo_tests.run`` result (the shape of tests/harness/test_patch_review.py::result)."""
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


def assess(monkeypatch, *, tier_one, derived: dict[str, dict], replay: dict[str, dict] | None = None,
           selection: dict[str, list[dict]] | None = None, derive=None, spend_after: int | None = None):
    """patch_review._assess with every repository read replaced (the pattern of tests/harness/test_selection_followup2.py):
    ``tier_one``: the stated check's run; ``derived``: each selected file's own run; ``replay``: its base comparison."""
    from g6.harness import change_map, library_review_gate
    from g6.harness.workflow import evidence

    node = "tests/test_stated.py::test_sum"
    calls = []

    def execute(root, ids, *, change=None, **kw):
        calls.append(("base" if change is not None else "patch", list(ids)))
        if change is not None:
            return {rel: (replay or {})[rel] for rel in ids}
        return tier_one if ids == [node] else derived[ids[0]]

    reasons = selection or {rel: [{"rule": "imports", "distance": 1}] for rel in derived}
    monkeypatch.setattr(rt, "related_texts", lambda *a: ({}, {}))
    monkeypatch.setattr(rt, "test_related", lambda *a: [])
    monkeypatch.setattr(rt, "loadable_changes", lambda *a: {})
    monkeypatch.setattr(rt, "ignored_inputs", lambda *a: rt.Ignored((), {}, True))
    monkeypatch.setattr(rt, "diff_text", lambda *a: "")
    monkeypatch.setattr(rt, "derive_tests", derive or (lambda *a, **kw: (rt.TestSelection(reasons, rt.MAX_DERIVED), 0)))
    if spend_after is not None:   # the time budget is spent once this many runs on the patch have been made
        monkeypatch.setattr(review, "_left", lambda deadline: 0 if sum(1 for where, _ in calls if where == "patch")
                            >= spend_after else REAL_LEFT(deadline))
    monkeypatch.setattr(library_review_gate, "apply_review", lambda *a: None)
    monkeypatch.setattr(evidence, "capture_sources", lambda *a: {})
    monkeypatch.setattr(review, "_check_shas", lambda *a: {node: "c" * 64})
    monkeypatch.setattr(review, "_execute", execute)
    monkeypatch.setattr(review, "_at_base", lambda *a: [])
    monkeypatch.setattr(review, "_run_again", lambda *a: {})
    monkeypatch.setattr(review, "_closing", lambda *a, **kw: ({node: False}, [], {}))
    monkeypatch.setattr(review, "_gate", lambda *a: {"receipts": [], "findings": []})
    monkeypatch.setattr(review, "_change_neighbourhood", lambda *a, **kw: change_map.empty())
    monkeypatch.setattr(Path, "exists", lambda self: True)   # the stated check's file "is on the tree"
    root = Path.cwd()
    change = rt.Change(root, "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    req = review.Requirement(id="R1", text="The sum is preserved", checks=[node], kind="preserve")
    now = review.time.monotonic()
    assessment = review._assess(root, change, [req], [node], [node], {node: node}, {}, "a" * 64, "sum", "", {},
                                deadline=now + 30, limit=now + 40, started=now)["assessment"]
    return assessment, calls


NODE = "tests/test_stated.py::test_sum"
TIER_ONE = recorded([NODE], **LOADED_THE_CHANGE)
LEGACY = "tests/test_legacy.py"
REPLAY_REGRESSED = {"verdict": "not_run", "said": "recorded comparison", "baseline": "passed", "output": "", "rootdir": "",
                    "test_outcomes": None, "failed_ids": [], "setup_errors": {}, "collected_ids": [], "omitted_ids": []}


def _broken(verdict: str, loading: dict) -> dict:
    if verdict == "collection_error":
        return recorded(verdict=verdict, output=f"ERROR collecting {LEGACY}\n", messages={LEGACY: "ImportError"},
                        collection_stopped=True, **loading)
    return recorded([], [LEGACY + "::test_legacy"], **loading)


@pytest.mark.parametrize("verdict", ["failed", "collection_error"])
def test_f2_control_a_derived_file_that_regressed_is_a_defect_when_loading_is_not_recorded(monkeypatch, verdict):
    """The release's rule (patch_review's docstring, outcome 2), with a run that records nothing of what it loaded."""
    replay = {LEGACY: {**REPLAY_REGRESSED, "patched": verdict}}
    assessment, calls = assess(monkeypatch, tier_one=TIER_ONE, derived={LEGACY: _broken(verdict, {})}, replay=replay)
    assert assessment["outcome"] == "defect_detected", assessment["reasons"]
    assert ("base", [LEGACY]) in calls


@pytest.mark.parametrize("verdict", ["failed", "collection_error"])
def test_f2_a_derived_file_that_regressed_is_a_defect_when_the_changed_module_is_not_in_the_inventory(monkeypatch, verdict):
    """The same regression, in a run whose complete module inventory does not hold the changed module: what a real run
    records when the changed module raises while it is imported (see the next test), or is exercised in a child
    process.  patch_review's docstring: "a test that touches a changed module fails, or fails to collect, on the patch
    and passed at the base commit" is ``defect_detected``."""
    replay = {LEGACY: {**REPLAY_REGRESSED, "patched": verdict}}
    assessment, calls = assess(monkeypatch, tier_one=TIER_ONE,
                               derived={LEGACY: _broken(verdict, LOADED_NOTHING_CHANGED)}, replay=replay)
    assert ("base", [LEGACY]) in calls, f"never compared with the base commit: {calls}"
    assert assessment["outcome"] == "defect_detected", assessment["reasons"]


def test_f2_ground_a_changed_module_that_raises_on_import_is_absent_from_the_real_inventory(tmp_path, monkeypatch):
    """What F2 rests on, observed with the real ``_Loaded`` plugin of ``_BOOT``: a module whose import raised is not in
    ``sys.modules`` at session end, so ``changed_loaded`` reads "did not load the changed code"."""
    write(tmp_path, {"calc.py": "raise RuntimeError('the patch broke this module')\n", "other.py": "X = 1\n"})
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    import importlib

    with pytest.raises(RuntimeError):
        importlib.import_module("calc")
    monkeypatch.setitem(sys.modules, "other", importlib.import_module("other"))
    loader = next(node for node in ast.parse(rt._BOOT).body if isinstance(node, ast.ClassDef) and node.name == "_Loaded")
    output = tmp_path / "loaded.json"
    scope = {"json": json, "os": os, "sys": sys, "loaded": str(output), "limit": rt.LOADED_LIMIT}
    exec(compile(ast.Module(body=[loader], type_ignores=[]), "<loader>", "exec"), scope)
    scope["_Loaded"]().pytest_sessionfinish(None)
    inventory = rt._loaded_inside(output)
    assert inventory is not None and inventory.get("other") == "other.py"       # control: the inventory is whole
    run = recorded(verdict="collection_error", messages={"test_calc.py": "RuntimeError"}, collection_stopped=True,
                   loaded_complete=True, loaded_inside=inventory, loaded_outside={})
    assert rt.changed_loaded(("other.py",), run) == ["other.py"]
    assert rt.changed_loaded(("calc.py",), run) == []                           # the module the patch broke: "not loaded"


def test_f3_control_a_correct_patch_is_supported_when_every_selected_file_loaded_the_change(monkeypatch):
    other = "tests/test_other.py"
    assessment, _ = assess(monkeypatch, tier_one=TIER_ONE,
                           derived={other: recorded([other + "::test_ok"], **LOADED_THE_CHANGE)},
                           selection={other: [{"rule": "names"}]})
    assert assessment["outcome"] == "supported_within_scope", assessment["reasons"]


def test_f3_a_correct_patch_stays_supported_when_a_name_matched_file_passes_without_loading_the_change(monkeypatch):
    """A test file selected only because it holds a changed module's stem as a word, which passes and never imports
    the module, supported the patch at the release.  Here it is an evidence reason (``selection_not_tested``), which
    patch_review's docstring does not list among the causes of ``insufficient_evidence``, and ``selection_audit``'s
    own docstring says such a file is only "not counted"."""
    other = "tests/test_other.py"
    assessment, _ = assess(monkeypatch, tier_one=TIER_ONE,
                           derived={other: recorded([other + "::test_ok"], **LOADED_NOTHING_CHANGED)},
                           selection={other: [{"rule": "names"}]})
    assert assessment["outcome"] == "supported_within_scope", assessment["reasons"]


# --- F7: an unrun selected file counts differently by when the budget ran out --------------------------------------

TWO = {"tests/test_a.py": recorded(["tests/test_a.py::test_ok"], **LOADED_THE_CHANGE),
       "tests/test_b.py": recorded(["tests/test_b.py::test_ok"], **LOADED_THE_CHANGE)}


def _codes(assessment) -> set[str]:
    return {reason["code"] for reason in assessment["reasons"]}


def test_f7_control_with_time_left_both_selected_files_run_and_the_patch_is_supported(monkeypatch):
    assessment, calls = assess(monkeypatch, tier_one=TIER_ONE, derived=TWO)
    assert [ids for where, ids in calls if where == "patch"][1:] == [["tests/test_a.py"], ["tests/test_b.py"]]
    assert assessment["outcome"] == "supported_within_scope", assessment["reasons"]


def test_f7_selected_files_left_unrun_for_time_count_the_same_before_and_during_tier_two(monkeypatch):
    before, _ = assess(monkeypatch, tier_one=TIER_ONE, derived=TWO, spend_after=1)    # spent when tier 2 starts
    during, _ = assess(monkeypatch, tier_one=TIER_ONE, derived=TWO, spend_after=2)    # spent after its first file
    unrun = [{row["check"] for row in found["scope"]["checks_skipped"] if row.get("reason") == "time budget"}
             for found in (before, during)]
    assert unrun == [{"tests/test_a.py", "tests/test_b.py"}, {"tests/test_b.py"}]     # control: both name what was left
    assert (before["outcome"], sorted(_codes(before))) == (during["outcome"], sorted(_codes(during)))


# --- F8: a selection that stopped on an error is reported as "no test file touches a changed module" ---------------

NO_OTHER = "no other test file touches a changed module"


def _tier_two_rows(assessment) -> list[str]:
    return [row["reason"] for row in assessment["scope"]["checks_skipped"] if row.get("tier") == 2]


def test_f8_control_an_empty_selection_says_no_test_file_touches_the_change(monkeypatch):
    assessment, _ = assess(monkeypatch, tier_one=TIER_ONE, derived={}, selection={})
    assert NO_OTHER in _tier_two_rows(assessment)


def test_f8_a_selection_that_raised_is_not_reported_as_no_test_touching_the_change(monkeypatch):
    def unreadable(*a, **kw):
        raise PermissionError(13, "Permission denied", "src/pkg/locked.py")   # one Python file selection could not read

    assessment, calls = assess(monkeypatch, tier_one=TIER_ONE, derived={}, derive=unreadable)
    assert any(row.get("stage") == "selecting tests" for row in assessment["completion"]["activities"])   # control
    assert [where for where, _ in calls] == ["patch"]                    # tier 2 ran nothing
    assert NO_OTHER not in _tier_two_rows(assessment), (assessment["outcome"], _tier_two_rows(assessment))


# --- F4: a UTF-8 byte order mark drops a file's imports ------------------------------------------------------------

BOM = b"\xef\xbb\xbf"
REACH = {"src/pkg/__init__.py": "", "src/pkg/core.py": "VALUE = 1\n", "src/pkg/api.py": "from .core import VALUE\n",
         "tests/test_api.py": "from pkg.api import VALUE\n\n\ndef test_value():\n    assert VALUE == 1\n"}


@pytest.mark.parametrize("marked", [(), ("tests/test_api.py",), ("src/pkg/api.py",)],
                         ids=["control_no_mark", "test_file_marked", "module_between_marked"])
def test_f4_a_file_with_a_byte_order_mark_keeps_its_imports(tmp_path, marked):
    write(tmp_path, {rel: (BOM if rel in marked else b"") + text.encode() for rel, text in REACH.items()})
    for rel in marked:   # Python itself reads such a file
        compile((tmp_path / rel).read_bytes(), rel, "exec")
    selected = verify.test_selection(tmp_path, ["src/pkg/core.py"], candidates=list(REACH))
    assert selected == {"tests/test_api.py": [{"rule": "imports", "distance": 2}]}


# --- F5: every Python file's text is held until selection ends -----------------------------------------------------

class Text(str):
    """A text a weak reference can watch."""


def test_f5_the_texts_of_files_that_are_not_tests_are_not_all_held_at_once(tmp_path):
    files = {"src/pkg/__init__.py": "", "src/pkg/core.py": "VALUE = 1\n",
             **{f"src/pkg/big_{i:02}.py": f"# {i}\nX = {i}\n" for i in range(40)},
             "tests/test_core.py": "from pkg.core import VALUE\n"}
    write(tmp_path, files)
    watched: list[weakref.ref] = []
    most = [0]

    def reader(path: Path) -> str:
        gc.collect()
        most[0] = max(most[0], sum(1 for ref in watched if ref() is not None))
        text = Text(path.read_text(encoding="utf-8"))
        if not path.name.startswith("test_"):
            watched.append(weakref.ref(text))
        return text

    selected = verify.test_selection(tmp_path, ["src/pkg/core.py"], candidates=list(files), read_file=reader)
    # control: the reader is used, and the answer is right
    assert selected == {"tests/test_core.py": [{"rule": "imports", "distance": 1}, {"rule": "names"}]}
    assert len(watched) == 42
    assert most[0] <= 2, f"{most[0]} texts of files that are no test were alive at once; only test files' are read again"


# --- F9: selection's work grows with files x test folders, and nothing bounds it in time ---------------------------

def _root_checks(tmp_path, monkeypatch, folders: int) -> tuple[int, int, dict]:
    """Selection over ``folders`` test folders (each its own import root): the files, the (file, root) pairs looked at."""
    files = {"core.py": "VALUE = 1\n", **{f"area_{i:04}/tests/test_one.py": "import core\n" for i in range(folders)}}
    write(tmp_path, files)
    real, pairs = rt._import_names, [0]

    def counted(rel, roots):
        roots = list(roots)
        pairs[0] += len(roots)
        return real(rel, roots)

    monkeypatch.setattr(rt, "_import_names", counted)
    selected = verify.test_selection(tmp_path, ["core.py"], candidates=list(files), read_file=lambda path: "import core\n")
    return len(files), pairs[0], selected


def test_f9_control_every_test_folder_is_an_import_root_and_each_file_is_selected(tmp_path, monkeypatch):
    files, pairs, selected = _root_checks(tmp_path, monkeypatch, 5)
    assert len(selected) == 5 and all(why[0] == {"rule": "imports", "distance": 1} for why in selected.values())
    assert pairs > 0


def test_f9_the_work_of_selection_is_not_files_times_test_folders(tmp_path, monkeypatch):
    """Observed apart (scratch probe3.py, this machine): 500 test folders 1.5 s, 1,000: 8.4 s, 2,000: 34.8 s; the
    ceiling is 10,000 files and ``derive_tests`` takes no deadline."""
    files, pairs, selected = _root_checks(tmp_path, monkeypatch, 300)
    assert len(selected) == 300                                          # control
    assert pairs <= 20 * files, f"{pairs} (file, import root) pairs for {files} files"


# --- F6: pytest's other default name, *_test.py ---------------------------------------------------------------------

def test_f6_a_changed_or_reaching_star_test_file_is_selected_or_named_as_not_seen(tmp_path):
    files = {"src/pkg/__init__.py": "", "src/pkg/core.py": "VALUE = 1\n",
             "tests/core_test.py": "from pkg.core import VALUE\n\n\ndef test_value():\n    assert VALUE == 1\n",
             "tests/test_core.py": "from pkg.core import VALUE\n"}
    write(tmp_path, files)
    selected = verify.test_selection(tmp_path, ["src/pkg/core.py", "tests/core_test.py"], candidates=list(files))
    assert "tests/test_core.py" in selected                                            # control
    notes = " ".join(rt.selection_notes(rt.TestSelection(selected, rt.MAX_DERIVED)))
    assert "tests/core_test.py" in selected or "_test.py" in notes, (list(selected), notes)


# --- sound: the lead fix cannot make derive_tests return a file that is absent, ignored or a link out --------------

CALC = {"calc.py": "def add(a, b):\n    return a - b\n", "tests/test_calc.py": "from calc import add\n",
        "tests/test_gone.py": "from calc import add\n", ".gitignore": "tests/test_ignored.py\n"}


def test_sound_a_deleted_changed_test_is_named_by_the_rule_and_never_returned_by_derive_tests(tmp_path):
    repo = make_repo(tmp_path / "repo", CALC)
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "tests" / "test_gone.py").unlink()
    (repo / "tests" / "test_ignored.py").write_text("from calc import add\n", encoding="utf-8")
    (repo / "tests" / "test_new.py").write_text("from calc import add\n", encoding="utf-8")
    change = rt.change(repo)
    assert "tests/test_gone.py" in change.files and "tests/test_ignored.py" not in change.files
    named = verify.test_selection(repo, list(change.files), candidates=["calc.py", "tests/test_calc.py"])
    assert named["tests/test_gone.py"] == [{"rule": "changed"}]          # the lead fix, as at the release
    selected, more = rt.derive_tests(change)
    assert list(selected) == ["tests/test_new.py", "tests/test_calc.py"] and more == 0
    assert set(selected.reasons) == set(selected)


@pytest.mark.skipif(os.name != "nt", reason="a junction is Windows'; a symbolic link needs a privilege here")
def test_sound_a_test_file_below_a_junction_out_of_the_repository_is_never_returned(tmp_path):
    import _winapi

    repo = make_repo(tmp_path / "repo", CALC)
    outside = tmp_path / "outside"
    write(outside, {"test_out.py": "from calc import add\n"})
    link = repo / "linked"
    _winapi.CreateJunction(str(outside), str(link))
    try:
        (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        change = rt.change(repo)
        selected, _ = rt.derive_tests(change)
        assert "tests/test_calc.py" in selected                           # control
        assert not [rel for rel in [*selected, *selected.unreached] if rel.startswith("linked")]
    finally:
        os.rmdir(link)
