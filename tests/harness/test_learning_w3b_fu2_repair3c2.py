# SPDX-License-Identifier: Apache-2.0
"""Import-root outcomes agree across direct captures and the real report producer.

These catch a producer losing root disposition, a reader assigning an import reason
to an ordinary collection error, and rejection of a complete legacy bound capture.
Only the OS confinement boundary is doubled; both paths execute the production boot.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import textwrap
from xml.etree import ElementTree as ET

import pytest

from g6.harness import patch_review, verification_search as vs
from g6.workforce import repo_tests as rt
from tests.harness.test_learning_w3b_fu2_repair3 import NODE, _launch, _source, _write
from tests.harness import test_producer_report_paths as producers


@pytest.fixture
def process(tmp_path, monkeypatch):
    return producers.process.__wrapped__(tmp_path, monkeypatch)


@pytest.mark.parametrize("phase,kind,want,reason", [
    (phase, kind, want, reason)
    for phase in ("collection", "body")
    for kind, want, reason in (
        ("environment", "check_error", "environment"),
        ("deleted", "counterexample", None),
        ("untouched", "fails_on_base_too", None),
        ("unclassifiable", "check_error", "check_error"),
    )
] + [("collection", "nonimport", "fails_on_base_too", None)])
def test_failure_class_parity(process, monkeypatch, tmp_path, phase, kind, want, reason):
    repo, scratch = process
    direct, produced = {}, {}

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

    monkeypatch.setattr(rt, "_bounded", launch)
    for side in ("base", "patch"):
        helper = repo / "helpers.py"
        if kind == "untouched" or kind == "deleted" and side == "base":
            _write(helper, "VALUE = 1\n")
        else:
            helper.unlink(missing_ok=True)
        statement = "raise ValueError('ordinary collection failure')\n" if kind == "nonimport" else _source(kind, "bare")
        source = (statement + "\ndef test_added():\n    pass\n" if phase == "collection" else
                  "def test_added():\n" + textwrap.indent(statement, "    "))
        _write(repo / "test_added.py", source)
        direct[side], _, _ = _launch(repo, tmp_path / ("direct-" + side))
        raw = rt._run(repo, [NODE], roots=(), timeout_s=60, network=False, copied=True,
                      python=sys.executable, scratch_dir=scratch)
        assert rt.read_report(raw).valid, raw
        produced[side] = vs.reading(patch_review._confined(raw), NODE)
        assert (produced[side]["result"], produced[side].get("reason")) == (
            direct[side]["result"], direct[side].get("reason")), (direct, produced)
        assert vs._repository_noncollection(produced[side]) == vs._repository_noncollection(direct[side])
        if kind in ("nonimport", "unclassifiable"):
            assert raw["verdict"] == direct[side]["verdict"] == "failed"
    for readings in (direct, produced):
        result = vs.classify("preserve", readings["patch"], readings["base"])
        assert (result["result"], result.get("reason")) == (want, reason), result


def test_nonimport_collection_error_keeps_change_outcome():
    # A valid collection-only diagnostic has no import-root disposition. The
    # collection_error verdict itself must never manufacture one in a reader.
    raw = {"verdict": "collection_error", "said": "", "output": "", "seconds": 0.0,
           "rootdir": "", "test_outcomes": {}, "collected_ids": [], "failed_ids": [],
           "setup_errors": {}, "omitted_ids": [], "failure_messages": {
               "test_added.py": "ValueError: ordinary collection failure"},
           "loaded_complete": True, "loaded_outside": {}}
    assert rt.read_report(raw).valid, raw
    base = {"result": "failed", "verdict": "failed", "detail": "AssertionError"}
    for report in (raw, patch_review._confined(raw)):
        found = vs.reading(report, NODE)
        assert found["result"] == "failed" and "reason" not in found, found
        assert vs.classify("change", found, base)["result"] == "check_error"
        unknown = vs.reading({**report, "import_failure_reason": "check_error"}, NODE)
        assert unknown["result"] == "error" and unknown.get("reason") == "check_error", unknown
        assert not vs._repository_noncollection(unknown)
        assert vs.evidence_class(unknown) == vs.CHECK_ERROR
    # An unavailable base run must not veto a failed change check by acquiring
    # an import reason merely from its process verdict.
    unavailable = vs.reading({"verdict": "collection_error", "said": "", "output": "", "seconds": 0.0}, NODE)
    assert vs.classify("change", base, unavailable)["result"] == "unconfirmed_failure"


# LEAD-ACCEPTED 2026-12-10: structured outcome mapping from .build/r2_report.md.
# | Old node | Structured replacement node | Equal or safer outcome |
# | --- | --- | --- |
# | tests/harness/test_learning_w3b_fu2_repair3c2.py::test_nonimport_collection_needs_no_import_capture | tests/harness/test_learning_w3b_fu3_repair2.py::test_real_generated_bootstrap_compiles_and_runs[nonimport-run] and [nonimport-collection], plus repair1::test_parent_classification_and_report_parity[nonimport-collection] | Real structured ValueError preserves failed with no import reason, and direct/producer fails_on_base_too. Printed exception/custody phrases cannot change type. A capture-free text fixture stays check_error, safer when type is unestablished. |

# REVERT PROOF (ops, 2026-12-10): with src/g6/workforce/repo_tests.py restored to 8ee44ddb (pre-fu3) the two
# test_real_generated_bootstrap_compiles_and_runs[nonimport-run]/[nonimport-collection] nodes FAIL at
# test_learning_w3b_fu3_repair2.py:122 (KeyError 'test_added.py') and PASS at c21a03a0.
# parity[nonimport-collection] passes at both. Retirement of test_complete_legacy_bound_capture_keeps_owned_failure
# was NOT accepted (lead 2026-12-10); that node stays below unchanged.
# Companion (lead note): test_learning_w3b_fu3_repair2.py::test_owned_collection_retirement_requires_structured_root,
# restated to raised_kind == "CollectError" with root failure.kind == "ImportError", FAILS with repo_tests.py from
# 8ee44ddb (:237 KeyError 'raised_kind') and PASSES at de890c54 plus this note.


def test_complete_legacy_bound_capture_keeps_owned_failure(tmp_path):
    report = tmp_path / "report.xml"
    _write(tmp_path / "calc.py", "VALUE = 1\n")
    suite = ET.Element("testsuite")
    case = ET.SubElement(suite, "testcase", name="test_added.py")
    ET.SubElement(case, "error", message="collection failure").text = (
        "ImportError: cannot import name 'added' from 'calc'")
    ET.ElementTree(suite).write(report, encoding="utf-8")
    owner = {"nonce": "parent-nonce", "pid": 12345, "ppid": 6789}
    _write(Path(str(report) + ".imports-owner.json"), json.dumps(owner))
    _write(Path(str(report) + ".imports.json"), json.dumps({**owner, "contexts": {
        "test_added.py": {"complete": True, "paths": [str(tmp_path)], "modules": {}}}}))
    counts = rt._counts(report, tmp_path, (tmp_path,), capture_nonce="parent-nonce", capture_pid=12345)
    assert not counts.get("import_custody_error"), counts
    assert rt._judge(2, counts, "", []) == "failed", counts
