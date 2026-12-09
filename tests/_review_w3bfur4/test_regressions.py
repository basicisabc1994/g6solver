"""Unchanged prior assertions, explicitly regression evidence rather than findings."""
import importlib.util
import os
from pathlib import Path
import pytest


def load(relative, name):
    spec = importlib.util.spec_from_file_location(name, Path(os.environ['REVIEW_SNAPSHOT']) / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prior = load('tests/_review_w3bfur2/test_regressions.py', 'fur2_regressions')
@pytest.mark.parametrize('function,arguments', prior.REGRESSIONS)
def test_existing_regression(function, arguments, monkeypatch, tmp_path):
    if function.__name__ == 'test_one_side_or_timeout_never_claims_stale' and (
            arguments.get('base'), arguments.get('patch'), arguments.get('expected')) in (
                ('collection_error', 'failed', 'fails_on_base_too'),
                ('passed', 'collection_error', 'counterexample')):
        pytest.skip('superseded by lead ruling 6, 2026-12-09')
    prior.test_existing_regression(function, arguments, monkeypatch, tmp_path)
test_existing_outcome_history_base_collection = prior.test_existing_outcome_history_base_collection
test_prior1_guard_removal = prior.test_prior1_guard_removal
test_prior1_paired_trials = prior.test_prior1_paired_trials

review2 = load('tests/_review_w3bfur2/test_review.py', 'fur2_tests')
test_prior2_shadowed = review2.test_real_shadowed_missing_dependency_is_not_stale
test_prior2_two_tree = review2.test_real_two_tree_noncollection_outcomes
test_prior2_no_execution = review2.test_resolution_does_not_execute_package_code
test_prior2_external_origin = review2.test_real_external_origin_stays_environment

repair_path = Path(os.environ['REVIEW_SNAPSHOT']) / 'tests/harness/test_learning_w3b_fu_repair2.py'
if repair_path.exists():
    repair = load('tests/harness/test_learning_w3b_fu_repair2.py', 'repair2_added_tests')
    test_repair2_child_context = repair.test_child_import_context_beats_repository_namesake
    test_repair2_named = repair.test_named_import_failure_keeps_its_tree_verdict
    test_repair2_no_execution = repair.test_owned_resolution_never_executes_package_code

review3 = load('tests/_review_w3bfur3/test_review.py', 'fur3_tests')
for name, function in vars(review3).items():
    if name.startswith('test_'):
        globals()['test_prior3_' + name[5:]] = function

repair3_path = Path(os.environ['REVIEW_SNAPSHOT']) / 'tests/harness/test_learning_w3b_fu_repair3.py'
if repair3_path.exists():
    repair3 = load('tests/harness/test_learning_w3b_fu_repair3.py', 'repair3_added_tests')
    for name, function in vars(repair3).items():
        if name.startswith('test_'):
            globals()['test_repair3_' + name[5:]] = function
