# SPDX-License-Identifier: Apache-2.0
"""Narrow, model-free environmental diagnoses from G6's own runner controls.

Repository failure text selects a candidate only. A separate G6-owned command,
with no repository imports, must reproduce its missing/refused git operation in
the very same confinement. Ordinary assertions and ambiguous failures stay put.
"""
from __future__ import annotations

import errno
import re
import tempfile
import time
from pathlib import Path

from g6.core.outside import find_program

DETAIL = "the computer stopped the check, not the patch; run g6 doctor, then retry the check"

# These statuses belong only to the separate control process, never to pytest.
MISSING, REFUSED = 71, 72
GIT_CONTROL = r'''
import os, subprocess, sys
git = sys.argv[3]
if not git:
    sys.exit(71)
env = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=sys.argv[1])
try:
    version = subprocess.run([git, '--version'], env=env)
    if version.returncode:
        sys.exit(73)
    init = subprocess.run([git, '-c', 'init.templateDir=', 'init', '-q', sys.argv[2]], env=env)
except FileNotFoundError:
    sys.exit(71)
except PermissionError:
    sys.exit(72)
sys.exit(72 if init.returncode else 0)
'''


def candidates(messages: dict) -> dict[str, str]:
    """Hints only: a terminal git OS/subprocess error, never an assertion."""
    found = {}
    for node, message in messages.items():
        if (not isinstance(message, str) or "AssertionError" in message
                or re.search(r"^E[ \t]+assert\b", message, re.MULTILINE)):
            continue
        errors = re.findall(r"^(?:E[ \t]+)?(?:[\w.]+\.)?(\w*(?:Error|Exception)):([^\n]*)",
                            message, re.MULTILINE)
        if not errors or not re.search(r"\bgit(?:\.exe)?\b", errors[-1][1]):
            continue
        kind, detail = errors[-1]
        if kind == "FileNotFoundError":
            found[node] = "missing"
        elif kind in ("PermissionError", "CalledProcessError") and re.search(r"['\"]init['\"]", detail):
            found[node] = "refused"
    return found


def start_failure(exc: OSError) -> dict[str, str]:
    """Only an OS error caught by G6 before spawning repository code."""
    cause = exc.__cause__ if isinstance(exc.__cause__, OSError) else exc
    result = ("missing" if cause.errno == errno.ENOENT else
              "refused" if cause.errno in (errno.EACCES, errno.EPERM) else "")
    return {"phase": "runner_start", "result": result} if result else {}


def probe(hints, *, repository, python, work, confined, env, deadline, execute,
          observed=None) -> tuple[list[str], dict[str, str]]:
    """A fresh control after owned test descendants ended, inside the same plan.

    A failed/late control cannot erase an already observed repository failure.
    Control interruptions and uncertain process cleanup still propagate.
    """
    if not hints or not confined.backend or deadline - time.monotonic() < 1:
        return [], {}
    try:
        git = find_program("git", environ=env)
        if git and (Path(git).resolve().is_relative_to(repository.resolve())
                    or Path(git).resolve().is_relative_to(work.resolve())):
            return [], {}  # Never execute a repository program as an independent control.
        folder = Path(tempfile.mkdtemp(prefix="git_control_", dir=work))
        config = folder / "config"
        config.write_text("", encoding="utf-8")
        remaining = deadline - time.monotonic()
        if remaining < 1:
            return [], {}
        code = execute([python, "-I", "-B", "-c", GIT_CONTROL, str(config), str(folder / "repo"), git or ""],
                       cwd=folder, env=env, timeout_s=min(10, int(remaining)),
                       log=folder / "output.log", confined=confined)
    except OSError:
        return [], {}
    diagnosis = {MISSING: "missing", REFUSED: "refused"}.get(code)
    nodes = []
    for node, reading in (observed or {}).items():
        if (hints.get(node) != diagnosis or type(reading) is not dict
                or reading.get("result") != diagnosis or type(reading.get("executable")) is not str):
            continue
        program = Path(reading["executable"])
        if program.name.lower() not in ("git", "git.exe"):
            continue
        if not program.is_absolute() and str(program).lower() not in ("git", "git.exe"):
            continue
        if program.is_absolute() and (program.resolve().is_relative_to(repository.resolve())
                                      or program.resolve().is_relative_to(work.resolve())
                                      or not git or program.resolve() != Path(git).resolve()):
            continue
        nodes.append(node)
    # The independent control alone never attributes a repository failure.
    return ((nodes, {"phase": "git_control", "result": diagnosis})
            if diagnosis and diagnosis in hints.values() else ([], {}))


def checks(report) -> frozenset[str]:
    """Require G6's control and its invocation or legacy phase observation."""
    control = report.data.get("environment_control", {})
    if (not report.valid or control.get("phase") not in ("git_control", "runner_start")
            or control.get("result") not in ("missing", "refused")):
        return frozenset()
    nodes = frozenset(report.full(node) for node in report.data.get("environment_checks", ()))
    if control.get("scope") == "baseline":
        return nodes if report.verdict == "not_run" and report.data.get("baseline") in (
            "failed", "could_not_start", "collection_error") and not report.started else frozenset()
    if control.get("scope") == "patch":
        return nodes if (report.verdict == "not_run" and report.data.get("baseline") == "passed"
                         and report.data.get("patched") in ("failed", "could_not_start", "collection_error")
                         and not report.started) else frozenset()
    if control["phase"] == "runner_start" and (report.started or report.verdict != "could_not_start"):
        return frozenset()
    if control["phase"] == "git_control":
        # EFR-2b: G6 also observes the program it runs through pytest's phases.
        # A bare runner error can be diagnosed there without Popen telemetry.
        # Named OS failures (including repository file reads) still require
        # invocation binding; collection text supplies no runtime observation.
        messages = {**report.data.get("messages", {}), **report.data.get("failure_messages", {})}
        phase_hints = candidates({node: message for node, message in messages.items()
                                  if not re.search(r"\[(?:Errno|WinError)\b", message)})
        if "environment_checks" not in report.data:
            nodes |= frozenset(report.full(node) for node, diagnosis in phase_hints.items()
                               if diagnosis == control["result"] and report.full(node) in report.phases)
        nodes &= report.failed | report.collection_errors

        def covered_phases(node):
            failed = {phase for phase, value in report.phases.get(node, {}).items() if value == "failed"}
            readings = [phases for raw, phases in report.data.get("environment_observations", {}).items()
                        if report.full(raw) == node]
            if any(reading["assertion"] for phases in readings for reading in phases.values()):
                return False
            if len(failed) <= 1:
                return True
            if "environment_checks" not in report.data or len(readings) != 1:
                return False
            # Every failed phase needs its own producer-owned invocation record.
            # Repository messages cannot supply records or assertion type facts.
            return all(phase in readings[0] and readings[0][phase]["git_result"] == control["result"]
                       for phase in failed)

        nodes = frozenset(node for node in nodes
                          if covered_phases(node)
                          and not any(report.full(raw) == node and item.get("failed", 0)
                                      for raw, item in report.data.get("subtests", {}).items()))
    return nodes


def stopped(report, check: str) -> bool:
    """An aggregate with another failed node is still a defect."""
    from g6.workforce.repo_tests import report_covers

    def covers(parent, node):
        return report_covers(parent, node) or report_covers(node, parent)

    blocked = checks(report)
    failures = report.failed | report.collection_errors
    return (any(covers(check, node) for node in blocked)
            and not any(covers(check, node) for node in failures - blocked))
