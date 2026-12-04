"""Candidate: PowerShell also recognises smart single quotes as string delimiters.

Parse only: no generated command, pytest child, model, or host program is invoked.
"""
import json
import os
import subprocess

import pytest
from g6.harness import authority, completion_defaults as defaults, investigator as inv, patch_report


def parse_argument(path, tmp_path, monkeypatch):
    # Use the real platform parser; do not emulate shell quoting in the assertion.
    if os.name != "nt":
        pytest.skip("PowerShell parser check requires Windows PowerShell")
    record = inv.ProbeResult(probe=inv.Probe(id="rule", path=path, kind="symptom", target="calc.add",
        quotes=["add returns the sum"], rationale="check"), quotes_verified=True,
        base="failed", patch="failed", receipts=inv.Receipts(base="b", patch="p"),
        written_by="investigator", round=1).model_dump(mode="json")
    evidence = defaults.repair_evidence({"outcome": "defect_detected", "completion": {
        "defects_reproduced": {"stated_and_repository_checks": [{"code": authority.INCOMPLETE,
            "provenance": "investigator", "reproduction": record}]}}})
    command = evidence.split("Reproduce: ", 1)[1]
    assert command in "\n".join(patch_report._investigated({"results": [record]}))
    env = dict(os.environ, G6_REVIEW_PARSE_COMMAND=command)
    script = (
        "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); "
        "$tokens=$null; $errors=$null; "
        "$ast=[System.Management.Automation.Language.Parser]::ParseInput("
        "$env:G6_REVIEW_PARSE_COMMAND,[ref]$tokens,[ref]$errors); "
        "$cmd=$ast.EndBlock.Statements[0].PipelineElements[0]; "
        "[pscustomobject]@{errors=@($errors | ForEach-Object {$_.Message}); "
        "value=$cmd.CommandElements[-1].Value} | ConvertTo-Json -Compress"
    )
    ran = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                         cwd=tmp_path, env=env, text=True, encoding="utf-8", capture_output=True, timeout=20)
    assert ran.returncode == 0, ran.stderr
    return json.loads(ran.stdout)


def test_powershell_reproduction_preserves_smart_single_quote(tmp_path, monkeypatch):
    path = "tests/it\u2019s here/test_rule.py"
    parsed = parse_argument(path, tmp_path, monkeypatch)
    assert parsed["errors"] == [] and parsed["value"] == path, parsed


def test_control_powershell_reproduction_preserves_ascii_apostrophe(tmp_path, monkeypatch):
    path = "tests/it's here/test_rule.py"
    parsed = parse_argument(path, tmp_path, monkeypatch)
    assert parsed["errors"] == [] and parsed["value"] == path, parsed
