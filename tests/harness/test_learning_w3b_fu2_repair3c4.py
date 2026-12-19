# SPDX-License-Identifier: Apache-2.0
"""Collection groups retain full reports without lending repository authority to an import gap.

Widening import classification to every failed collection, or dropping group members
from the root capture, must fail the environment cases. The non-import control keeps
the prior collection class and catches a return to empty reports.
"""
from __future__ import annotations

import subprocess
import sys

import pytest

from g6.harness import patch_review, verification_search as vs
from g6.workforce import repo_tests as rt
from tests.harness import test_producer_report_paths as producers
from tests.harness.test_learning_w3b_fu2_repair3 import ABSENT, NODE, _launch, _write


@pytest.fixture
def process(tmp_path, monkeypatch):
    return producers.process.__wrapped__(tmp_path, monkeypatch)


@pytest.mark.parametrize("path", ["direct", "producer"])
@pytest.mark.parametrize("shape", ["mixed", "group", "nonimport"])
def test_collection_group_root_class_and_full_report(process, monkeypatch, tmp_path, shape, path):
    repo, scratch = process

    def launch(cmd, **kwargs):
        with kwargs["log"].open("wb") as output:
            child = subprocess.Popen(cmd, cwd=kwargs["cwd"], env=kwargs["env"],
                                     stdout=output, stderr=subprocess.STDOUT)
            kwargs["launched"]["pid"] = child.pid
            try:
                return child.wait(timeout=60)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise

    # Only substitute the OS boundary, retaining _run's real report producer.
    monkeypatch.setattr(rt, "_bounded", launch)
    source = "errors = []\n"
    if shape != "nonimport":
        source += (f"try:\n    import {ABSENT}\nexcept ImportError as error:\n"
                   "    errors.append(error)\n")
    if shape != "group":
        source += "errors.append(ValueError('ordinary collection failure'))\n"
    source += "raise ExceptionGroup('repository collection group', errors)\n"
    readings = {}
    for side in ("base", "patch"):
        _write(repo / "mylib" / "__init__.py", source)
        _write(repo / "test_added.py", "import mylib\n\ndef test_added():\n    pass\n")
        if path == "direct":
            found, _, raw = _launch(repo, tmp_path / ("direct-" + side))
        else:
            raw = rt._run(repo, [NODE], roots=(), timeout_s=60, network=False, copied=True,
                          python=sys.executable, scratch_dir=scratch)
            found = vs.reading(patch_review._confined(raw), NODE)
        assert rt.read_report(raw).valid, raw
        assert raw["test_outcomes"] == {}, raw
        assert raw["not_found_ids"] == [], raw
        assert raw["collection_stopped"] is True, raw
        assert "test_added.py" in raw["failure_messages"], raw
        assert raw["loaded_complete"] is True, raw
        if shape == "nonimport":
            assert raw["verdict"] == "failed", raw
            assert not raw.get("import_failure_reason"), raw
            assert vs._repository_noncollection(found), found
        else:
            assert raw["verdict"] == "collection_error", raw
            assert found.get("reason") == "environment", found
            assert not vs._repository_noncollection(found), found
            assert vs.evidence_class(found) == vs.CHECK_ERROR, found
        readings[side] = found
    result = vs.classify("preserve", readings["patch"], readings["base"])
    if shape == "nonimport":
        assert result["result"] == vs.FAILS_ON_BASE_TOO, result
    else:
        assert (result["result"], result.get("reason")) == (vs.CHECK_ERROR, "environment"), result
        done = vs.Search()
        check = vs.ProposedCheck(id="group", requirement_id="R", intent="preserve", file="test_added.py",
                                 source="def test_added():\n    pass\n", test="test_added")
        vs._found(done, check, {"node": NODE, "placed": "test_added.py", "sha256": "a" * 64},
                  readings["patch"], readings["base"], result, "d" * 64, "b" * 40)
        assert any(code == "environment" for code, _ in done.reasons), done
        assert not done.defects, done
