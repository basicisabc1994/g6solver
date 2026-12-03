"""Load an explicitly named source-copy mutant; log failures before tmpdir cleanup."""
import importlib
import ast
import os
from pathlib import Path


def pytest_configure(config):
    path = os.environ.get("G6_REVIEW_MUTANT")
    if path and os.environ.get("G6_REVIEW_MUTANT_MODE") != "ast":
        module = importlib.import_module("g6.harness.model_free_probes")
        source = Path(path).read_text(encoding="utf-8-sig")
        exec(compile(source, path, "exec"), module.__dict__)


def pytest_collection_modifyitems(session, config, items):
    path = os.environ.get("G6_REVIEW_MUTANT")
    if path and os.environ.get("G6_REVIEW_MUTANT_MODE") == "ast":
        checks = importlib.import_module("tests.harness.test_run_again_obeys_review")
        original = checks._tree

        def tree(rel):
            if rel == "harness/model_free_probes.py":
                return ast.parse(Path(path).read_text(encoding="utf-8-sig"))
            return original(rel)

        checks._tree = tree


def pytest_runtest_logreport(report):
    if report.failed:
        print("\nREVIEW EARLY FAILURE:", report.nodeid, "\n", report.longrepr)
