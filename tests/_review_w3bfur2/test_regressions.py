"""Existing assertions are regression evidence only, never new review findings."""
import importlib.util
import inspect
import os
from pathlib import Path
import subprocess

import pytest


def module(relative, name):
    path = Path(os.environ["REVIEW_SNAPSHOT"]) / relative
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def cases(relative, name, exclude=()):
    loaded = module(relative, name)
    found = []
    for node, function in vars(loaded).items():
        if not node.startswith("test_") or not inspect.isfunction(function) or node in exclude:
            continue
        combinations = [({}, "")]
        for mark in getattr(function, "pytestmark", []):
            if mark.name != "parametrize":
                continue
            names = [n.strip() for n in mark.args[0].split(",")]
            expanded = []
            for old, label in combinations:
                for index, values in enumerate(mark.args[1]):
                    if len(names) == 1:
                        values = (values,)
                    ids = mark.kwargs.get("ids")
                    one = ids[index] if isinstance(ids, list) else str(index)
                    expanded.append(({**old, **dict(zip(names, values))}, label + "-" + one))
            combinations = expanded
        found.extend(pytest.param(function, args, id=name + ":" + node + label) for args, label in combinations)
    return found


REGRESSIONS = cases("tests/_review_w3br3/test_review.py", "prior3", exclude=(
    "test_both_trees_missing_named_selector_is_stale", "test_missing_selector_on_both_trees_claims_no_outcome"))
REGRESSIONS += cases("tests/_review_w3br2/test_review.py", "prior2", exclude=(
    "test_synthetic_history_shape_never_crashes",))
REGRESSIONS += cases("tests/_review_w3bfur1/test_review.py", "prior-followup", exclude=(
    "test_preflight_skip_reason_names_missing_legacy_module",))
if (Path(os.environ["REVIEW_SNAPSHOT"]) / "tests/harness/test_learning_w3b_fu.py").exists():
    REGRESSIONS += cases("tests/harness/test_learning_w3b_fu.py", "followup")
REGRESSIONS += cases("tests/harness/test_learning_w3b_repair2.py", "repair2")
if (Path(os.environ["REVIEW_SNAPSHOT"]) / "tests/harness/test_learning_w3b_fu_repair1.py").exists():
    REGRESSIONS += cases("tests/harness/test_learning_w3b_fu_repair1.py", "repair1")


@pytest.mark.parametrize("function,arguments", REGRESSIONS)
def test_existing_regression(function, arguments, monkeypatch, tmp_path):
    if function.__name__ == 'test_real_installed_package_importerror_on_each_tree':
        original_run = subprocess.run
        def recorded_run(*args, **kwargs):
            result = original_run(*args, **kwargs)
            (tmp_path / 'builder-subprocess.txt').write_text(result.stdout + result.stderr, encoding='utf-8')
            print('Builder subprocess evidence:', tmp_path / 'builder-subprocess.txt')
            return result
        monkeypatch.setattr(subprocess, 'run', recorded_run)
    fixtures = {"monkeypatch": monkeypatch, "tmp_path": tmp_path, "retained_repo": None}
    if "retained_repo" in inspect.signature(function).parameters:
        from support import change
        fixtures["retained_repo"] = change(tmp_path)
    supplied = {key: arguments[key] if key in arguments else fixtures[key]
                for key in inspect.signature(function).parameters}
    function(**supplied)


@pytest.mark.parametrize("patch_collects", [True, False])
def test_existing_outcome_history_base_collection(monkeypatch, patch_collects):
    from tests.harness.test_outcome_history import test_retained_check_the_base_cannot_collect_still_runs_on_the_patch
    test_retained_check_the_base_cannot_collect_still_runs_on_the_patch(monkeypatch, patch_collects)


def test_prior1_guard_removal(monkeypatch, tmp_path):
    prior = module("tests/_review_w3br1/test_w3br1.py", "prior1")
    from tests.harness.test_learning_intake import Rig
    prior.test_a_patch_that_removes_the_symbol_a_regression_check_guards_still_reruns_that_check(Rig(tmp_path, monkeypatch))


def test_prior1_paired_trials():
    prior = module("tests/_review_w3br1/test_w3br1.py", "prior1")
    prior.test_a_mode_policy_is_not_fitted_from_unpaired_single_trials()
