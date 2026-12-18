"""New adversarial tests; all production imports come from run.py's named archive."""
from contextlib import nullcontext
from copy import deepcopy
import hashlib
import inspect
import json
import os
import secrets
import subprocess
import sys
from xml.etree import ElementTree as ET

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h
from g6.harness import review_memory as rm
from g6.harness import verification_search as vs
from g6.workforce import repo_tests
from support import REPOSITORY, change, prepare, report, row, search_pair, store


def runner_collection(root, node, text, *, roots=()):
    """Use the runner's real JUnit blame/tallies/verdict without starting a confined process."""
    suite = ET.Element("testsuite")
    case = ET.SubElement(suite, "testcase", classname="", name=node.partition("::")[0])
    ET.SubElement(case, "error", message="collection failure").text = text
    junit = root / ("junit-" + hashlib.sha256(text.encode()).hexdigest()[:12] + ".xml")
    ET.ElementTree(suite).write(junit, encoding="utf-8")
    counts = repo_tests._counts(junit, root, (root, root / "src", *(root / r for r in roots)))
    assert counts is not None
    verdict = repo_tests._judge(2, counts, "", [])
    return report(node, text, verdict=verdict)


@pytest.mark.parametrize("quoted", [False, True], ids=["identifier", "quoted-identifier"])
def test_third_party_short_importerror_is_not_stale(monkeypatch, tmp_path, quoted):
    """A short ImportError with an explicit installed-package traceback is an environment error."""
    name = "'added'" if quoted else "added"
    external = tmp_path / "site-packages" / "third_party" / "__init__.py"
    external.parent.mkdir(parents=True)
    external.write_text("raise ImportError(\"cannot import name added\")\n", encoding="utf-8")
    text = f'{external.as_posix()}:7: in <module>\nE   ImportError: cannot import name {name}'

    def reports(node, at_base):
        ran = runner_collection(tmp_path, node, text)
        assert ran["verdict"] == "collection_error", ran
        return ran

    done = search_pair(monkeypatch, tmp_path, reports)
    [activity] = done.activities
    assert (activity["result"], len(done.outcomes)) == ("check_error", 1), activity
    assert len(done.outcomes) == 1 and not done.defects
    assert "cannot import name" in activity["detail"]


def test_real_pytest_dependency_importerror_is_not_stale(monkeypatch, tmp_path):
    """Collect an actual local package failure; only confinement/execution is replaced in search."""
    app = tmp_path / "app"
    app.mkdir()
    dependency = tmp_path / "site-packages" / "third_party"
    dependency.mkdir(parents=True)
    (dependency / "__init__.py").write_text("raise ImportError('cannot import name added')\n", encoding="utf-8")
    (app / "calc.py").write_text("import third_party\n\ndef added():\n    return 1\n", encoding="utf-8")
    # A real pytest collection of the same source/selector the retained replay uses.
    value = row()
    test_file = app / value["check"]["file"]
    test_file.write_text(value["check"]["source"], encoding="utf-8")
    config = app / "pytest.ini"
    config.write_text("[pytest]\n", encoding="utf-8")
    junit = app / "real-junit.xml"
    # LEAD NOTE 2026-12-09 (w3b fu2 r2, ruling 1): launch the revision's own _BOOT with a fresh per-run nonce
    # by Popen, as _run does, and read the capture with that nonce and the parent-observed child pid.
    scratch = tmp_path / "run"
    scratch.mkdir()
    counted, envfile, loaded = (scratch / n for n in ("counted.json", "env.json", "loaded.json"))
    envfile.write_text("{}", encoding="utf-8")
    nonce = secrets.token_hex(32)
    boot = repo_tests._BOOT
    if hasattr(repo_tests, "_IMPORT_NONCE"):
        boot = boot.replace("_g6_nonce = " + repr(repo_tests._IMPORT_NONCE), "_g6_nonce = " + repr(nonce), 1)
    process = subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", "-c", boot,
                                json.dumps([str(app), str(dependency.parent)]), "0", "", "", str(counted),
                                str(envfile), str(loaded), str(repo_tests.LOADED_LIMIT),
                                str(test_file) + "::test_added", "-c", str(config),
                                "--confcutdir", str(app), "-p", "no:cacheprovider", "-q",
                                "--junitxml=" + str(junit)],
                               cwd=app, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                               env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
    try:
        stdout, stderr = process.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise
    assert process.returncode in (2, 4), stdout + stderr
    accepted = inspect.signature(repo_tests._counts).parameters
    kwargs = {"capture_nonce": nonce} if "capture_nonce" in accepted and hasattr(repo_tests, "_IMPORT_NONCE") else {}
    if "capture_pid" in accepted:
        kwargs["capture_pid"] = process.pid
    counts = repo_tests._counts(junit, app, (app,), **kwargs)
    verdict = repo_tests._judge(process.returncode, counts, stdout, [])
    assert verdict == "collection_error", (counts, stdout)
    [error] = list(ET.parse(junit).getroot().iter("error"))
    assert "third_party" in error.text and "ImportError: cannot import name added" in error.text
    done = search_pair(monkeypatch, app, lambda node, at_base: report(node, error.text, verdict=verdict))
    [activity] = done.activities
    assert (activity["result"], len(done.outcomes)) == ("check_error", 1), activity


@pytest.mark.parametrize("location", ["root-file", "src-file", "namespace", "import-root"])
def test_explicit_missing_dependency_survives_repository_name_collision(monkeypatch, tmp_path, location):
    """A collection_error report retains its environment meaning despite a colliding repository entry."""
    relative = {"root-file": "external_dependency.py", "src-file": "src/external_dependency.py",
                "namespace": "src/external_dependency/local.py",
                "import-root": "lib/external_dependency/__init__.py"}[location]
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Unrelated repository code shares an installed dependency's name.\n", encoding="utf-8")
    why = "ModuleNotFoundError: No module named 'external_dependency.optional'"
    done = search_pair(monkeypatch, tmp_path,
        lambda node, at_base: report(node, why, missing_modules=["external_dependency.optional"]),
        roots=("lib",) if location == "import-root" else ())
    [activity] = done.activities
    assert (activity["result"], len(done.outcomes)) == ("check_error", 1), activity
    assert len(done.outcomes) == 1 and "external_dependency.optional" in activity["detail"]


@pytest.mark.parametrize("environment_side", ["base", "patch"])
def test_module_present_on_only_one_tree_cannot_make_other_tree_stale(monkeypatch, tmp_path, environment_side):
    """The base report must be resolved against its tested tree, not the working patch's paths."""
    # Two local trees feed the runner's actual per-tree blame and verdict code.
    # Mirror the patch in change.repo too: the current-path lookup wrongly borrows
    # the added patch module for the base, but the reverse is a passing control.
    empty_tree = tmp_path / "empty-tree"
    module_tree = tmp_path / "module-tree"
    empty_tree.mkdir()
    module_tree.mkdir()
    if environment_side == "base":
        (tmp_path / "calc.py").write_text("def existing():\n    return 1\n", encoding="utf-8")
    (module_tree / "calc.py").write_text("def existing():\n    return 1\n", encoding="utf-8")
    external_text = "E   ModuleNotFoundError: No module named 'calc'"
    repository_text = "E   ImportError: cannot import name 'added' from 'calc'"

    def reports(node, at_base):
        environment = at_base if environment_side == "base" else not at_base
        ran = runner_collection(empty_tree if environment else module_tree, node,
                                external_text if environment else repository_text)
        assert ran["verdict"] == ("collection_error" if environment else "failed"), ran
        return ran

    done = search_pair(monkeypatch, tmp_path, reports)
    [activity] = done.activities
    assert (activity["result"], len(done.outcomes)) == ("check_error", 1), activity
    assert len(done.outcomes) == 1 and not done.defects
    assert "No module named 'calc'" in activity["detail"]
    assert "cannot import name 'added'" in activity["detail"]


@pytest.mark.parametrize("cause", ["repository", "third-party"])
def test_relative_import_noncollection_respects_its_traceback(monkeypatch, tmp_path, cause):
    failing = (tmp_path / "calc.py" if cause == "repository" else
               tmp_path / "site-packages" / "third_party" / "module.py")
    failing.parent.mkdir(parents=True, exist_ok=True)
    failing.write_text("from . import missing\n", encoding="utf-8")
    text = (f'{failing.as_posix()}:1: in <module>\n'
            'E   ImportError: attempted relative import with no known parent package')

    def reports(node, at_base):
        ran = runner_collection(tmp_path, node, text)
        assert ran["verdict"] == ("failed" if cause == "repository" else "collection_error")
        return ran

    done = search_pair(monkeypatch, tmp_path, reports)
    assert (done.activities[0]["result"], len(done.outcomes)) == (
        ("stale", 0) if cause == "repository" else ("check_error", 1)), done.activities
    assert not done.defects


@pytest.mark.parametrize("kind", ["boundary", "guarded", "timeout"])
@pytest.mark.parametrize("side", ["both", "base", "patch"])
def test_repository_looking_error_text_never_overrides_error_authority(monkeypatch, tmp_path, kind, side):
    (tmp_path / "calc.py").write_text("# repository\n", encoding="utf-8")
    why = "ImportError: cannot import name 'added' from 'calc'"
    affected = (True, False) if side == "both" else (side == "base",)

    def reports(node, at_base):
        active = at_base in affected
        return report(node, why, verdict="timed_out" if kind == "timeout" and active else "failed",
                      **({"os_errors": [node.partition("::")[0]]} if kind == "boundary" and active else {}))

    done = search_pair(monkeypatch, tmp_path, reports, guarded=affected if kind == "guarded" else ())
    assert done.activities[0]["result"] == "check_error", done.activities
    assert len(done.outcomes) == 1 and not done.defects


@pytest.mark.parametrize("side", ["base", "patch"])
@pytest.mark.parametrize("other", ["passed", "failed"])
def test_repository_noncollection_on_only_one_tree_still_appends_outcome(monkeypatch, tmp_path, side, other):
    (tmp_path / "calc.py").write_text("# repository\n", encoding="utf-8")

    def reports(node, at_base):
        if at_base == (side == "base"):
            return report(node, "ImportError: cannot import name 'added' from 'calc'", verdict="failed")
        return report(node, verdict=other, completed=other == "passed", collected_ids=[node],
                      test_outcomes={node: {"setup": "passed", "call": other, "teardown": "passed"}},
                      failed_ids=[node] if other == "failed" else [],
                      failure_messages={node: "AssertionError: result"} if other == "failed" else {})

    done = search_pair(monkeypatch, tmp_path, reports)
    assert done.activities[0]["result"] != "stale", done.activities
    assert len(done.outcomes) == 1


@pytest.mark.parametrize("path", ["initial-budget", "not-run", "attempt-base", "attempt-patch",
                                      "permission-base", "permission-patch", "deadline-after-base"])
def test_skip_paths_name_legacy_module_exactly_once(monkeypatch, tmp_path, path):
    changed, checks, origins, placed, node = prepare(tmp_path)
    calls = []
    attempts = iter([False] * 3 if path == "attempt-base" else [True, False] if path == "attempt-patch" else [True] * 3)
    held = iter(["held"] if path == "permission-base" else ["", "held"] if path == "permission-patch" else [""] * 3)
    monkeypatch.setattr(h, "learning_reason", lambda: next(held))

    def run(*args, at_base, **kwargs):
        calls.append(at_base)
        return report(node, "ImportError: cannot import name added", verdict="failed")

    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "_loaded_elsewhere", lambda *a: "")
    if path == "deadline-after-base":
        ticks = iter([0, 0, 100])
        monkeypatch.setattr(vs, "_clock", lambda: next(ticks))
    done = (vs.not_run(checks, placed, "budget", origins=origins) if path == "not-run" else
            vs.search(changed, checks, placed, deadline=0 if path == "initial-budget" else
                      20 if path == "deadline-after-base" else vs._clock() + 60,
                      artifact="d" * 64, origins=origins, attempts=lambda: next(attempts)))
    [activity] = done.activities
    assert activity["result"] == "skipped", activity
    assert activity["reason"].count("exercised module gone: calc.py") == 1, activity
    assert not done.outcomes and not done.defects


@pytest.mark.parametrize("path", ["cap", "empty-source", "stale-bytes", "original-file"])
def test_preflight_skip_reason_names_missing_legacy_module(tmp_path, path):
    value = row()
    if path == "empty-source":
        value["check"]["source"] = ""
    elif path == "stale-bytes":
        value["check"]["source"] += "#" * (64 * 1024)
    elif path == "original-file":
        value["origin"] = "stated"
    if path in {"empty-source", "stale-bytes"}:
        value["check"]["sha256"] = hashlib.sha256(value["check"]["source"].encode()).hexdigest()
    store(tmp_path, value)
    if path == "cap":
        for index in range(h.CAP):
            extra = row()
            extra["check"]["file"] = f"test_extra_{index}.py"
            extra["node"] = f"test_extra_{index}.py::test_added"
            store(tmp_path, extra)
    checks, origins, skipped = h.retained_checks(change(tmp_path), "R")
    [activity] = skipped
    assert activity["missing_modules"] == ["calc.py"]
    assert activity["reason"].count("exercised module gone: calc.py") == 1, activity
    assert len(checks) == (h.CAP if path == "cap" else 0)


@pytest.mark.parametrize("symbols", [None, False, 1, "text", {}, [None, False, 1, [], {}]])
def test_bad_symbols_keep_own_and_other_row_metadata(tmp_path, symbols):
    bad = store(tmp_path, row(custody={"symbols": symbols}))
    good = row(modules=["other.py"])
    good["check"]["file"] = "test_other.py"
    good["node"] = "test_other.py::test_added"
    store(tmp_path, good)
    ranked = rm.rank(h.read(tmp_path), change(tmp_path))
    assert len(ranked) == 2
    assert next(r for r in ranked if r["row"] == bad)["missing_modules"] == ["calc.py"]
    checks, origins, skipped = h.retained_checks(change(tmp_path), "R")
    assert len(checks) == 2 and not skipped
    assert sorted(tuple(o.about["missing_modules"]) for o in origins.values()) == [("calc.py",), ("other.py",)]


@pytest.mark.parametrize("parent", [None, [], {}, ["pretend"], 0, False, 1.5, "unknown"])
def test_unknown_parent_cannot_authenticate_forged_reproduction(tmp_path, parent):
    legitimate = store(tmp_path, row())
    forged = deepcopy(legitimate)
    forged["custody"] = {"parent_row": parent}
    forged["receipt"] = "0" * 64
    assert not h._admitted(forged, REPOSITORY)
    assert h._rows([{"kind": h.KIND, "id": digest(forged), "body": forged}], REPOSITORY) == ([], 1)
    assert rm.intake(forged)[0] == "rejected"


@pytest.mark.parametrize("parent", [None, [], {}, ["pretend"], 0, False, 1.5, "unknown"])
def test_unknown_parent_authenticated_intake_still_rechecks_receipt(monkeypatch, tmp_path, parent):
    value = store(tmp_path, row(custody={"parent_row": parent}))
    # Keep the production intake authenticator; only replace the optional event writer and state plumbing.
    seen = []
    original = rm.failure_of

    def authenticate(row, **kw):
        record, context = original(row, **kw)
        seen.append(row)
        return record, context

    monkeypatch.setattr(rm, "failure_of", authenticate)
    monkeypatch.setattr(rm, "scope_id", lambda **kw: "s" * 64)
    state = {"invocations": 0, "pending": []}
    monkeypatch.setattr(rm, "_updating", lambda: nullcontext(state))
    monkeypatch.setattr(rm, "_allowed", lambda frame: True)
    monkeypatch.setattr(rm, "_check_events", lambda frame: {})
    monkeypatch.setattr(rm, "_write", lambda *args, **kw: None)
    rm.after_execution(object(), {"change": change(tmp_path), "runs": [{"receipt": value["receipt"]}],
                                  "task": "keep added", "search": None})
    assert seen == [value]
