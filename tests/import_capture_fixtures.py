# SPDX-License-Identifier: Apache-2.0
"""Explicit run-bound import context for synthetic report-writer tests."""
import ast
import json
import os
import re
from pathlib import Path
from xml.etree import ElementTree

from g6.workforce import repo_tests as rt


def contexts(records, nodes=(), *, repo):
    found = {}
    for node in set(nodes) | set(records):
        rows = records.get(node) or [{"kind": "AssertionError", "module": ""}]
        row = rows[0]
        failure = {"kind": row["kind"]}
        if row["kind"] in ("ImportError", "ModuleNotFoundError"):
            failure["name"] = row.get("module") or "fixture_missing_dependency"
        found[node] = {"complete": True, "paths": [str(repo)], "modules": {}, "failure": failure}
    return found


def write_capture(report, evidence, *, nonce, pid):
    owner = {"nonce": nonce, "pid": pid, "ppid": os.getppid()}
    Path(str(report) + ".imports-owner.json").write_text(json.dumps(owner), encoding="utf-8")
    Path(str(report) + ".imports.json").write_text(json.dumps({**owner, "contexts": evidence}), encoding="utf-8")


def bound_counts(report, repo, roots, records=None, *, scratch, capture_records=None):
    # restated (lead ruling, 0.5.1): diagnostic XML/phase records alone confer no import authority.
    target = scratch / "bound-report.xml"
    with report.open("rb") as stream:
        target.write_bytes(stream.read())
    rows = capture_records if capture_records is not None else records or {}
    nodes = []
    for case in ElementTree.fromstring(target.read_bytes()).iter("testcase"):
        if len(case):
            classname, name = case.get("classname", ""), case.get("name", "")
            nodes.append(classname.replace(".", "/") + ".py::" + name if classname else name)
    evidence = contexts(rows, nodes, repo=repo)
    write_capture(target, evidence, nonce="fixture-run", pid=os.getpid())
    return rt._counts(target, repo, roots, records, capture_nonce="fixture-run", capture_pid=os.getpid())


def bind_command_capture(command, log, launched, *, repo):
    """Pair the recorded process double with the exact nonce in its parent-built bootstrap."""
    program = next(Path(arg) for arg in command[1:] if arg.endswith(".py") and Path(arg).is_file())
    tree = ast.parse(program.read_text(encoding="utf-8"))
    nonce = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                 and any(isinstance(target, ast.Name) and target.id == "_g6_nonce" for target in node.targets))
    counted = log.parent / "counted.json"
    raw = json.loads(counted.read_text(encoding="utf-8")) if counted.is_file() else {}
    records = dict(raw.get("failure_records", {}))
    # The real child's exception hook also captures a collector's failure (its file node id); the recorded double
    # supplies the raised kind its report names, as the bootstrap would capture it.
    for node, message in raw.get("messages", {}).items():
        kind = re.search(r"\b([A-Z]\w*(?:Error|Exception))\b", str(message))
        if "::" not in node and node not in records and kind:
            records[node] = [{"kind": kind.group(1), "module": ""}]
    evidence = contexts(records, raw.get("collected_ids", ()), repo=repo)
    launched["pid"] = os.getpid()
    write_capture(log.parent / "report.xml", evidence, nonce=nonce, pid=launched["pid"])


def captured_process(execute):
    # restated (lead ruling, 0.5.1): a synthetic child supplies explicit launch and import-capture evidence.
    def run(command, **kwargs):
        code = execute(command, **kwargs)
        if kwargs.get("launched") is not None and (kwargs["log"].parent / "report.xml").is_file():
            bind_command_capture(command, kwargs["log"], kwargs["launched"], repo=kwargs["cwd"])
        return code

    return run
