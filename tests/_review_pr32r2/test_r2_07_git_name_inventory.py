# Review 2 of PR #32, finding R2-07: the investigator imports the git-name reader (``g6.workforce.repo_tests``) but is
# not one of the modules the git-name inventory starts from (``tests/harness/test_git_names.py`` ``ROOTS``), so the
# existing test ``tests/harness/test_listed_things_are_named.py::
# test_every_module_that_imports_the_reader_is_one_the_inventory_starts_from`` fails at this commit. Added to ROOTS, the
# inventory finds that ``_copy_visible`` (investigator.py 424-427) hands parts of a name git listed, as git gave them
# and not by the disk rule (``repo_tests._in``), to ``repo_tests._copy_ignored``, which joins them to a folder
# (repo_tests.py 3965-3966): ``repository_copy`` asks the same question with ``PurePosixPath(_in(rel)).parts`` (4307).
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
TREE = HERE.parents[2]
INV = "g6.harness.investigator"


@pytest.fixture(scope="module")
def flows():
    sys.path.insert(0, str(TREE))
    try:
        spec = importlib.util.spec_from_file_location("review_pr32r2_git_names",
                                                      TREE / "tests" / "harness" / "test_git_names.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(TREE))


def test_finding_the_investigator_is_a_module_the_git_name_inventory_starts_from(flows):
    assert INV in flows.ROOTS


def test_finding_with_the_investigator_in_the_inventory_repo_tests_still_has_no_name_to_path_crossing(flows):
    program = flows._Program(tuple(flows.ROOTS) + (INV,))
    # observed: ['g6.workforce.repo_tests:3965: Path(folder) / name', 'g6.workforce.repo_tests:3966: Path(folder) / name']
    assert flows._disk_sinks(program.flows["g6.workforce.repo_tests"]) == []


def test_control_without_the_investigator_repo_tests_has_no_crossing_and_the_text_inventory_holds(flows):
    program = flows._Program(flows.ROOTS)
    assert flows._disk_sinks(program.flows["g6.workforce.repo_tests"]) == []
    assert program.sinks(flows.ALLOWED) == []


def test_control_with_the_investigator_the_text_places_it_adds_are_the_ones_the_lead_listed(flows):
    found = flows._Program(tuple(flows.ROOTS) + (INV,)).sinks(flows.ALLOWED)
    # LEAD NOTE 2026-12-01 (ruling R2-07): the five text places this control listed (completion_loop:691 and :752,
    # investigator:323 and :471, repo_tests:1437) are now classified in ALLOWED, each with the reason the review's
    # table gives, so with the investigator as a root no unclassified place remains.
    assert found == []
    listed = " ".join(flows.ALLOWED)
    for module in ("g6.harness.investigator:", "g6.harness.completion_loop:", "g6.workforce.repo_tests:"):
        assert module in listed
