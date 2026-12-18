"""Unchanged prior assertions, explicitly regression evidence rather than findings."""
import importlib.util
import os
from pathlib import Path


def load(relative, name):
    spec = importlib.util.spec_from_file_location(name, Path(os.environ['REVIEW_SNAPSHOT']) / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prior = load('tests/_review_w3bfur2/test_regressions.py', 'fur2_regressions')
test_existing_regression = prior.test_existing_regression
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
