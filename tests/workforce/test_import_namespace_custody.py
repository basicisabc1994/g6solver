# SPDX-License-Identifier: Apache-2.0
"""A bubblewrap pid namespace keeps nonce custody without relaxing other backends."""
import json

import pytest

from g6.workforce import repo_tests as rt


@pytest.mark.parametrize("backend,parent,child,nonce,accepted", [
    ("bubblewrap", "pid:[100]", "pid:[200]", "run", True),
    ("bubblewrap", "pid:[100]", "pid:[100]", "run", False),
    ("bubblewrap", None, "pid:[200]", "run", False),
    ("bubblewrap", "pid:[100]", "invalid", "run", False),
    (None, "pid:[100]", "pid:[200]", "run", False),
    ("appcontainer", "pid:[100]", "pid:[200]", "run", False),
    ("bubblewrap", "pid:[100]", "pid:[200]", "other-run", False),
])
def test_namespace_exception_requires_backend_nonce_and_distinct_namespace(
        tmp_path, backend, parent, child, nonce, accepted):
    report = tmp_path / "report.xml"
    owner = {"nonce": nonce, "pid": 2, "ppid": 1, "pid_namespace": child}
    context = {"test_x.py::test_x": {"complete": True, "paths": [], "modules": {}}}
    report.with_name(report.name + ".imports-owner.json").write_text(json.dumps(owner), encoding="utf-8")
    report.with_name(report.name + ".imports.json").write_text(
        json.dumps({**owner, "contexts": context}), encoding="utf-8")
    found, error = rt._import_capture(report, "run", 12345, backend=backend, parent_namespace=parent)
    assert (found, error == "") == (context if accepted else {}, accepted)


def test_namespace_mismatch_between_child_artifacts_is_refused(tmp_path):
    report = tmp_path / "report.xml"
    owner = {"nonce": "run", "pid": 2, "ppid": 1, "pid_namespace": "pid:[200]"}
    report.with_name(report.name + ".imports-owner.json").write_text(json.dumps(owner), encoding="utf-8")
    report.with_name(report.name + ".imports.json").write_text(
        json.dumps({**owner, "pid_namespace": "pid:[201]", "contexts": {}}), encoding="utf-8")
    found, error = rt._import_capture(report, "run", 12345, backend="bubblewrap", parent_namespace="pid:[100]")
    assert found == {} and error == "capture pid namespace does not match startup receipt"

