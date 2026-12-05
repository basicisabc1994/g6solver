# ADAPTED: removed UTF-8 BOM for the current source-test inventory parser.
# SPDX-License-Identifier: Apache-2.0
"""Finding 4 (review revmaskfu2a): a module that joins a listed name itself gives a verdict from another file's bytes.

The commit leaves other modules' own joins of a listed name off the disk rule, on the ground that those flows read the
patch too, and that read refuses. ``g6.metaharness.coding``'s oracle (``_mutants_killed``) never reads the patch: it takes
``change(repo).files`` (not ``sources``, which the disk rule filters), joins each name to the repository itself and reads
it. For ``dir./x.py``, which git lists wherever a folder ``dir.`` stands beside ``dir``, Win32 opens ``dir/x.py``: the
oracle's changed versions are made from that file's text and run under the listed name, and its answer (the tests pin
the change, or do not) is about bytes that are not the listed file's. Nothing refuses."""
import os
from pathlib import Path

import pytest

from g6.metaharness import coding
from g6.workforce import repo_tests as rt
from tests.workforce.test_repo_tests import git

_EXTENDED = "\\\\?\\"
OTHER = "def add(a, b):\n    return a + b\n"
LISTED = "LISTED = 'what is stored under the listed name'\n"


@pytest.mark.skipif(os.name != "nt", reason="Win32 rewrites a path before it opens it")
def test_the_mutation_oracle_never_answers_from_another_files_text_under_a_listed_name(tmp_path):
    repo = tmp_path / "repo"
    (repo / "dir").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "dir" / "x.py").write_text(OTHER)
    (repo / "tests" / "test_x.py").write_text("def test_x():\n    assert True\n")
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    folder = Path(_EXTENDED + str(repo / "dir."))
    folder.mkdir()
    (folder / "x.py").write_text(LISTED)
    tried, verdict = [], None
    try:
        assert (folder / "x.py").read_text() == LISTED and (repo / "dir" / "x.py").read_text() == OTHER    # two files
        change = rt.change(repo)
        assert change.files == ("dir./x.py",) and change.sources == ()      # git lists it; the disk rule gives it no path

        def run(where, tests, *, timeout_s, mutant=None):
            tried.append(mutant)
            return {"verdict": "failed", "passed": 0}      # every changed version is caught

        try:
            verdict = coding._mutants_killed(repo, ["tests/test_x.py"], timeout_s=60, run=run)
        except (rt.RepoRefused, OSError):
            return      # refused: no answer from another file's bytes
    finally:
        os.unlink(folder / "x.py")
        os.rmdir(folder)
    assert not tried, (
        f"the oracle answered {verdict} from {len(tried)} changed versions of dir/x.py's text, each run under the listed "
        f"name {str.__str__(tried[0][0])!r}; the file stored under that name was never read")
