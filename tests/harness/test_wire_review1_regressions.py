# SPDX-License-Identifier: Apache-2.0
"""Reproductions for review of b2251ee6; no disk or provider access."""
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from xml.etree.ElementTree import Element, SubElement, tostring

from _pytest.junitxml import mangle_test_address

from g6.harness import completion_loop as loop
from tests.import_capture_fixtures import bound_counts

from g6.workforce import repo_tests as rt


class MemoryXML:
    def __init__(self, root):
        self.data = tostring(root)

    def open(self, mode):
        assert mode == "rb"
        return BytesIO(self.data)


def test_junit_collision_does_not_hide_an_own_assertion(tmp_path):
    root = Element("testsuites")
    suite = SubElement(root, "testsuite")
    records = {}
    cases = [
        ("a/b.py::test_dep", "ModuleNotFoundError", "wpf1_absent_dep"),
        ("a.b.py::test_dep", "ModuleNotFoundError", "wpf1_absent_dep"),
        ("test_own.py::test_bad", "AssertionError", ""),
    ]
    for node, kind, module in cases:
        parts = mangle_test_address(node)
        case = SubElement(suite, "testcase",
                          classname=".".join(parts[:-1]), name=parts[-1])
        message = (f"{kind}: No module named '{module}'"
                   if module else "assert 0")
        SubElement(case, "failure", message=message)
        records[node] = [{"when": "call", "kind": kind,
                          "module": module, "file": "test.py"}]
    repo = Path.cwd()
    prose = bound_counts(MemoryXML(root), repo, (repo,), scratch=tmp_path, capture_records=records)
    typed = bound_counts(MemoryXML(root), repo, (repo,), records, scratch=tmp_path, capture_records=records)
    assert rt._judge(1, prose, "", []) == rt.FAILED
    verdict = rt._judge(1, typed, "", [])
    assert verdict == rt.FAILED, (verdict, typed)


def test_a_record_for_a_passing_phase_is_not_authoritative(monkeypatch):
    node = "test_x.py::test_cross"
    ran = {
        "verdict": "failed", "said": "", "output": "", "rootdir": "",
        "test_outcomes": {
            node: {"setup": "passed", "call": "failed", "teardown": "passed"}
        },
        "collected_ids": [node], "omitted_ids": [], "failed_ids": [node],
        "setup_errors": {}, "failure_messages": {node: "ValueError: crashed"},
        "failure_records": {
            node: [{"when": "setup", "kind": "AssertionError",
                    "module": "", "file": "test_x.py"}]
        },
        "passed": 0, "failed": 1, "not_passed": 0, "total": 1,
        "isolation": {"backend": "recorded"},
    }
    seen = {}
    monkeypatch.setattr(
        loop, "scout_gate",
        lambda text, **kwargs: seen.update(kwargs) or [],
    )
    got = loop._read(SimpleNamespace(repo=Path.cwd(), sources=()), [ran])
    loop._gate(SimpleNamespace(is_file=lambda: False), got)
    assert not rt.read_report(ran).valid, (
        "record for passed setup accepted; failing call classified with "
        f"broken={seen['broken']}"
    )
