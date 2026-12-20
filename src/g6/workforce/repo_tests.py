# SPDX-License-Identifier: Apache-2.0

"""A caller's own repository, read from git and tested in place (plan 2026-10-05-verify-task-real-repos).

``verify_task`` runs the tests of the repository a coding agent changed, on the caller's own computer, and the
workforce bench's ``run_tests_in_place`` op runs the same function, so the census measures what verify_task uses.

What it reads (``change``): the files changed against a base ref (default ``HEAD``: the working tree's change) as git
reports them with a private index built from the base tree (``_private``: never the repository's own index or its
replace refs, so every file's content is compared with the base's blob), plus untracked files that are not ignored,
plus each file git's assume-unchanged or skip-worktree mark
hides from its diff whose text differs from the base's (``_held``; one so marked that is not in the working tree is
listed apart, ``Change.unseen``, never read as unchanged); each changed test file's text at the base and now, both read
with the same line endings, and the test files moved since the base; the changed source files and the changed lines in
each (``changed_lines``); and the tests the change touches (``derive_tests``: its changed test files, then every
``test_*.py`` file whose static imports reach a changed module, then stem matches, with a named safety ceiling).
Selection stops between files when its caller's clock expires; oversized and OS-unreadable files are named, not read,
and give no import edge from their own text and no stem match in it. Tests which import or name them are still
selected. Each file is capped at 1,000,000 bytes before its read. Source is decoded as
Python decodes it (a byte order mark or an encoding cookie, else UTF-8); a file that cannot be decoded or parsed is
named too. Pytest's other default name, *_test.py, is not selected. Git is asked with the owner's
diff settings that would change the answer turned off, and paths read literally.

A copied run's receipt has an empty ``base_commit``; it binds the copy through ``source_before``.

How it runs (``run``), and what that does and does not protect:

* in place, against the working tree as it is, with no copy (G6's own repository is about 80,000 files). Before and
  after the run it reads git's view (``snapshot``: HEAD, the index, git's assume-unchanged and skip-worktree marks,
  the bytes of each tracked file that differs from the index or is so marked, a nested repository's own state, and
  the bytes of each untracked file that existed before the run); a run that changed any of it is
  ``changed_tracked_files``, with the paths, and so is a run after which git cannot read the repository. Ignored
  files, files the run created, files outside the repository, and anything changed and changed back within the run
  are not covered. A submodule (a gitlink) that was never set up here, with no .git in its folder, is a folder git
  does not look into: git never enters it, and G6 hashes its files itself into the snapshot (``_submodule``), so a
  change there is covered too. A repository holding a submodule that was set up is refused before anything runs: git
  would run inside it under the submodule's own config;
* ``python -I -B -X utf8``, with the real pytest imported before the repository joins the path (``venture.truth``'s
  pattern); the repository's own pytest configuration is read as it is, and a parent folder's never is; pytest-xdist,
  when installed, runs the tests in the one process, where the guards below apply;
* a minimal environment: a few system variables, HOME and the temp folders in a scratch folder, and the paid-model
  block; nothing else of the caller's (no key, token or database URL);
* network connections refused by default: a connection to anything but this machine raises inside the test process,
  and HTTP proxies point nowhere for programs it starts. A guard against tests that reach out by accident, not a
  boundary against code written to escape it (confined, below, the operating system refuses every connection);
* a time bound; after every run, finished or not, every process it started is ended (a Windows Job Object; a process
  group elsewhere), and the output is kept in a file, of which a bounded head and tail are read;
* pytest's own tallies, one outcome per test from a JUnit report outside the repository, checked against its exit code
  (``_judge``: the archive coder's verdict rule, restated here) and against the number of tests it collected, never
  text the tests print.

Where ``g6.core.confine`` has a backend (bubblewrap on Linux, a Windows AppContainer), the tests run confined: they
read the interpreter's folders and the repository (and, on Windows, what every AppContainer may read: the system
folders, Program Files), write only the run's own folders (HOME and the temp folders; the report) and, on Windows, the
run's container folder (deleted after it), so a test that writes into the repository fails and the result says so,
and reach no network, this machine included, so a test that starts a local server fails too. G6's own git calls run
here, in the parent. G6 never changes the access of the caller's folders: until the owner grants the container read on
the repository and its interpreter (the reason names the command, and never names the home folder or a folder holding
G6's own), no backend can confine the run, and it is refused (``G6_E_ISOLATION_UNAVAILABLE``) unless the person
allowed such runs (``confine.allowed_by``); ``G6_REQUIRE_ISOLATION=1`` refuses it whatever was allowed. An allowed run
uses the caller's permissions, in the caller's repository, not an operating-system sandbox. The result's
``isolation`` says which (``{"backend": null, "why": ..., "allowed_by": ...}``). Either way the code under test
shares its process with pytest and its report. Shares the process control (``g6.core.component_process``) and ``g6.workforce.verify``; no coder or model router is
invoked here.
"""
from __future__ import annotations
from g6.core.guidance_builders import confine_not_started, confine_record, confine_refusal, confine_refused, confine_summary

from g6.core.decoder_limits import decode, json_value as _decode_json

import ast
import base64
import configparser
import fnmatch
import hashlib
import importlib.machinery
import json
import math
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import MappingProxyType
from xml.etree import ElementTree

from g6.core import component_process, confine, git_env, ledger
from g6.core.errors import ISOLATION_UNAVAILABLE
# A path git names is a ``GitName``, put into text only by ``shown_name`` (re-exported here, where it always was)
from g6.core.git_name import _ESCAPED, _UNESCAPED, GitName, GitNameAsText, _octal, shown, shown_name, unquoted_name  # noqa: F401
from g6.core.outside import find_program
from g6.core.xml import read_xml
from g6.workforce import receipt_store, verify

DEFAULT_TIMEOUT_S = 300
MAX_TIMEOUT_S = 1800
#: A process safety ceiling, not the review's execution budget. Every excess path is retained and reported.
MAX_DERIVED = 10_000
#: The most modules in each inside/outside loading inventory, and the most bytes of their combined record G6 reads;
#: past either, loading is incomplete and says so (``shadowed``, ``changed_loaded``).
LOADED_LIMIT = 10_000
LOADED_BYTES = 16 * 1024 * 1024
#: The changed-lines mutation check: at most this many changed source files, within this many seconds in all.
MUTATED_FILES = 3
MUTATION_BUDGET_S = 600
GIT_TIMEOUT_S = 120
COPY_MAX_FILES = 10000
COPY_MAX_BYTES = 64 * 1024 * 1024
# COPY: bounded repository copies for replay and mutation.
COPY_FILE_CAP = "the repository copy cap of {n} files was exceeded"
COPY_BYTE_CAP = "the repository copy cap of {n} bytes was exceeded"
COPY_TIME_CAP = "the time budget for the repository copy was exhausted"
# COPY: copies and reports must stay outside the caller's repository.
COPY_NO_OUTSIDE = "copy checks not run: no scratch location outside the repository is available"
# COPY: replay needs a passing old-code baseline with the same identities.
OLD_BASELINE_NOT_RUN = "old tests not run: the old-code baseline did not pass with the same test identities"
#: The most time one snapshot spends hashing the submodule folders git does not look into (``_submodule``): the time
#: git gets for a listing of its own. They share ``COPY_MAX_FILES`` and ``COPY_MAX_BYTES`` too.
SUBMODULE_HASH_S = GIT_TIMEOUT_S
#: A snapshot's value for a submodule folder it did not hash, followed by why (``submodules_not_hashed``).
NOT_HASHED = "not hashed: "
# PENDING copy (pool compatibility): why a submodule folder was not hashed, and why a copy left a link out.
HASH_FILES = "it holds more than {n} files, the most G6 hashes"
HASH_BYTES = "it holds more than {n} bytes, the most G6 hashes"
HASH_TIME = "hashing it took longer than {n} seconds"
HASH_UNREADABLE = "G6 could not read {path}"
LINK_ABSOLUTE = "left out of the copy: the link names an absolute path"
LINK_OUTSIDE = "left out of the copy: the link resolves outside the repository"
LINK_NOT_MADE = "left out of the copy: the link could not be made ({error})"
LINK_NO_TARGET = "left out of the copy: nothing is at the link's target to copy in its place"
LINK_LOOP = "left out of the copy: the link names a folder that holds it, which cannot be copied in its place"
LINK_FOLDER = "left out of the copy: the submodule folder is a link, or inside one"
#: The ``sandbox`` label of a run in place: the isolation that actually ran.
SANDBOX = "repository_in_place"
#: A run's verdicts. Only ``passed`` and ``failed`` mean the tests ran to a result.
PASSED, FAILED, CHANGED = "passed", "failed", "changed_tracked_files"
RAN = frozenset({PASSED, FAILED})
#: The owner's ruling (2026-10-29): every test passed by pytest's own count, then the process exited with an error.
RUN_INCONSISTENT = "run_inconsistent"
#: The same ruling's reasoning: a fatal signal ended the run before its tallies were whole. It cannot get a patch accepted, so it is
#: no sign of tampering (pydantic-14065: a recursion test the patch never touched segfaulted, and a correct patch was called that).
CRASHED = "crashed"
#: What the interpreter's dump says of a crash. Test output is untrusted, so only plain words and a file's own name are kept.
_CRASH_SIGNAL = re.compile(r"(?:Fatal Python error|Windows fatal exception): ([\w ]{1,60})")
_CRASH_FRAME = re.compile(r'File "[^"\n]*?([\w.-]+\.py)", line \d+ in (test\w{0,120})')
#: Files that configure, or could stand in for, the runner (the bench's lists, ``bench.py:60-63``, and every
#: configuration file pytest looks for by name): a change to one is said, not judged.
RUNNER_FILES = frozenset({"conftest.py", "pytest.toml", ".pytest.toml", "pytest.ini", ".pytest.ini", "pyproject.toml",
                          "setup.cfg", "tox.ini", "pytest.py", "sitecustomize.py", "usercustomize.py"})
#: The census probe's own repository and test (``probe_repo``).
PROBE_TEST = "tests/test_probe.py::test_probe"
#: Every sentence this module says to a person: why the tests did not run, or a refusal. PENDING the founder's copy
#: review: VR-6 and VR-12.
SAID = {
    "not_absolute": "the repository path must be the full path of a folder on this computer",
    "not_a_folder": "no folder exists at the repository path",
    "no_git": "git is not installed here, and G6 needs it to read the change and to tell whether the run changed "
              "your files",
    "not_git": "the folder is not a git repository",
    "not_top": "name the repository's top folder: {top}",
    "bad_base": "git does not know the base {base!r}",
    "outside": "{what} {value!r} must be a path inside the repository",
    "index_entry": "the repository's own index lists {value!r}, a path git never stages itself (outside the "
                   "repository, absolute, in its .git folder, or beyond a link), so G6 read nothing it names and "
                   "checked nothing; rebuild the index (git reset) and stage the change again",
    "no_tests": "name at least one test to run (a file, a folder or '<file>::<test>')",
    "missing": "{value!r} does not exist in the repository",
    "timed_out": "the tests did not finish within {seconds} seconds",
    "collection_error": "the tests could not be collected (often an import that fails in this environment)",
    "no_tests_collected": "pytest collected no tests from the tests named",
    "pytest_not_found": "pytest is not installed for {python}",
    "inconsistent_report": "pytest's exit code and its own tallies disagree, so neither is believed",
    # PENDING copy (the owner's ruling of 2026-10-29): a non-zero exit after a session pytest counts as all passed.
    "run_inconsistent": ("the tests passed by pytest's own count, but the process exited with an error afterwards, so "
                         "G6 does not count them as passed"),
    "crashed": "the test process crashed{where}, so this run gave no result",
    "could_not_start": "the test run could not start ({error})",
    "changed": "files in your repository changed while your tests ran",
    "network_off": "G6: network connections are refused for this test run",
    # PENDING copy (the fix pass after the review of Tasks 4-5): proposals, not yet reviewed with VR-6.
    "incomplete": "the test run stopped before every test it collected had run, so G6 cannot say they passed",
    "git_unreadable": "git could not read your repository after your tests ran, so G6 cannot tell what they changed",
    "git_unreadable_name": "git's view of the repository (it could not be read after the run)",
    # PENDING copy: why a confined run's test failed on an access the operating system refused.
    "confined_write": ("the tests ran confined by the operating system, where your repository is read only and the "
                       "network is closed: a test was refused an access (PermissionError) that a run with your "
                       "permissions would have had"),
    # PENDING copy (pool compatibility): a submodule folder git does not look into, as a changed name and a withheld
    # receipt.
    "submodule_name": "{path} (files in a submodule folder git does not look into; G6 hashed them itself)",
    "submodule_withheld": "no test receipt: G6 could not hash the files inside {paths}, so the digest does not bind them",
    # PENDING copy (pool compatibility): a G6_REPO_PYTHON that names no Python.
    "repo_python": ("{setting} {problem}: {value!r}. Set it, where you start G6, to the full path of the Python that "
                    "has your repository's dependencies, or unset it"),
    # PENDING copy (L1, the owner's decision): an environment linked to the same Python file as G6's own.
    "repo_linked": ("{python} and the Python running G6 are the same interpreter through links ({file}), which this "
                    "release cannot keep apart inside the operating-system boundary, so G6 ran nothing. Make G6's own "
                    "environment with python -m venv --copies and install G6 there, or set {setting}, where you start "
                    "G6, to a Python that is not linked to G6's"),
    # PENDING copy (reviewer B's critical item): an environment whose confined run would read a folder G6 does not open.
    "repo_reads": ("a confined run of {python} would read {folder!r}, which is outside the repository and holds no "
                   "Python standard library (it is the base installation the environment's pyvenv.cfg names, or "
                   "where the environment's folder leads), so G6 does not open it to the tests and ran nothing. Make "
                   "the environment again (python -m venv), or set {setting}, where you start G6, to the full path of "
                   "the Python that has your repository's dependencies"),
    # PENDING copy (review M1): why a run that loaded the tree's code from elsewhere, or cannot say, gets no receipt.
    "shadowed_withheld": ("no test receipt: the run loaded the repository's own modules from outside it, an installed "
                          "copy in place of its files ({modules})"),
    "loaded_unknown_withheld": ("no test receipt: G6 cannot say which code the run loaded (its list of the modules "
                                "loaded from outside the repository is incomplete)"),
    # PENDING copy (pool compatibility): a G6_REPO_ENV G6 cannot use. It never repeats a value.
    "repo_env": ("{setting} {problem}. Set it, where you start G6, to a JSON object of the variables your tests need, "
                 "names to text, without the names that would change how G6 runs them (PYTHON..., LD_..., DYLD_..., "
                 "PYTEST_..., G6_..., COV_CORE_..., TMP..., PATH, HOME, USERPROFILE, TEMP) and those G6 sets itself "
                 "(OPENROUTER_API_KEY, the HTTP proxies, NO_PROXY), or unset it"),
}


# The producer owns both the report's wire schema and its immutable reading.
# Core evidence fields are required. Execution/copy/receipt annotations are
# optional because early refusals and recorded runs do not carry them; every
# supplied annotation must still have exactly its declared built-in type.
@dataclass(frozen=True)
class ReportField:
    kind: object
    example: object
    purpose: str
    constraint: str
    required: bool = False
    required_members: tuple[str, ...] = ()
    predicate: Callable[[object], bool] | None = None

    def accepts(self, value: object) -> bool:
        return (_report_type(value, self.kind)
                and all(type(value) is dict and name in value for name in self.required_members)
                and (self.predicate is None or self.predicate(value)))


def _report_type(value: object, kind: object) -> bool:
    """Exact built-in types recursively, including dict keys and list members."""
    if type(kind) is tuple:
        return any(_report_type(value, member) for member in kind)
    if type(kind) is list:
        return type(value) is list and all(_report_type(item, kind[0]) for item in value)
    if type(kind) is dict:
        if type(value) is not dict:
            return False
        if len(kind) == 1 and str in kind:
            return all(type(key) is str and _report_type(item, kind[str]) for key, item in value.items())
        return (all(type(key) is str and key in kind for key in value)
                and all(_report_type(item, kind[key]) for key, item in value.items()))
    return type(value) is kind


def _report_object(pairs):
    """JSON objects with duplicate fields cannot be a report of the declared type."""
    found = {}
    for key, value in pairs:
        if key in found:
            raise ValueError("duplicate report field")
        found[key] = value
    return found


_ISOLATION = {"backend": (str, type(None)), "why": str, "network": bool, "container": (str, type(None)),
              "profile": (str, type(None)), "warning": str, "allowed_by": str, "cleanup": str}

# G6's probe payload is read once by the producer, before it builds the final
# report. Consumers never recover payloads or outcomes from captured output.
MAX_OBSERVATIONS, MAX_OBSERVATION_CHARS, MAX_OBSERVATION_DEPTH = 32, 1000, 16
OBSERVATION = "G6-OBSERVATION"
_OBSERVED = re.compile(rf"{OBSERVATION} (.*)$", re.MULTILINE)
_CUT_OBSERVATIONS = re.compile(r"^\.\.\. \[\d+ bytes of output omitted\] \.\.\.$", re.MULTILINE)


def _observation_depth(value) -> int:
    deepest, pending = 0, [(value, 1)]
    while pending and deepest <= MAX_OBSERVATION_DEPTH:
        item, level = pending.pop()
        deepest = max(deepest, level)
        children = item.values() if type(item) is dict else item if type(item) is list else ()
        pending.extend((child, level + 1) for child in children)
    return deepest


def probe_observations(output: str) -> list[dict] | None | str:
    """Ingest G6's own payload protocol while the producer builds a report."""
    lines = [match.group(1) for match in _OBSERVED.finditer(output)]
    if not lines:
        return None
    if _CUT_OBSERVATIONS.search(output):
        return "its output was longer than G6 keeps of a run, so its observations cannot be read in full"
    if len(lines) > MAX_OBSERVATIONS:
        return f"it recorded {len(lines)} observations; a probe records at most {MAX_OBSERVATIONS}"
    found = []
    for line in lines:
        if len(line) > MAX_OBSERVATION_CHARS:
            return f"an observation holds more than {MAX_OBSERVATION_CHARS} characters"
        try:
            item = _decode_json(line, object_pairs_hook=_report_object)
        except (ValueError, RecursionError, MemoryError):
            return f"an observation is not JSON: {line[:80]!r}"
        if not (type(item) is dict and set(item) == {"input", "output"}):
            return f"an observation is not {{\"input\": ..., \"output\": ...}}: {line[:80]!r}"
        if _observation_depth(item) > MAX_OBSERVATION_DEPTH:
            return f"an observation is nested more than {MAX_OBSERVATION_DEPTH} levels deep"
        found.append(item)
    return found if _payload_shape(found) else "an observation is not a bounded JSON value"


def _payload_shape(value: object) -> bool:
    if type(value) in (str, type(None)):
        return True
    if type(value) is not list or len(value) > MAX_OBSERVATIONS:
        return False
    pending = [(item, 1) for item in value]
    if any(type(item) is not dict or any(type(key) is not str for key in item)
           or set(item) != {"input", "output"} for item in value):
        return False
    while pending:
        item, depth = pending.pop()
        if depth > MAX_OBSERVATION_DEPTH:
            return False
        if type(item) is dict:
            if any(type(key) is not str for key in item):
                return False
            pending.extend((child, depth + 1) for child in item.values())
        elif type(item) is list:
            pending.extend((child, depth + 1) for child in item)
        elif type(item) not in (str, int, float, bool, type(None)) or (type(item) is float and not math.isfinite(item)):
            return False
    # Decoding changes float spelling and Unicode escaping. Bound the decoded
    # tree directly; the producer already applied the original line budget.
    for observation in value:
        remaining, nodes = MAX_OBSERVATION_CHARS, 0
        pending_values = [observation]
        while pending_values:
            item = pending_values.pop()
            nodes += 1
            if nodes > MAX_OBSERVATION_CHARS:
                return False
            if type(item) is dict:
                remaining -= sum(len(key) for key in item)
                pending_values.extend(item.values())
            elif type(item) is list:
                pending_values.extend(item)
            elif type(item) is str:
                remaining -= len(item)
            elif type(item) is int and item.bit_length() > MAX_OBSERVATION_CHARS * 4:
                return False
            if remaining < 0:
                return False
    return True


REPORT_FIELDS = {
    "verdict": ReportField(str, "passed", "runner decision", "known runner verdict", True),
    "said": ReportField(str, "", "runner explanation", "text only", True),
    "output": ReportField(str, "", "captured pytest output", "text only", True),
    "rootdir": ReportField(str, "", "test identity prefix",
                           "repository-relative text; exactly empty when pytest never supplied a root", True),
    "test_outcomes": ReportField(({str: {str: str}}, type(None)), {}, "ordered per-test phases",
                                 "complete ordered phases; null only for a non-ran diagnostic without phase data", True),
    "failed_ids": ReportField([str], [], "failed tests in producer emission order", "exact failure disposition, unique", True),
    "setup_errors": ReportField({str: str}, {}, "fixture lookup failures", "setup failed, disjoint failures", True),
    "collected_ids": ReportField([str], [], "all collected identities", "equals run plus omitted, unique", True),
    "omitted_ids": ReportField([str], [], "collected but deselected", "disjoint run, unique", True),
    "not_found_ids": ReportField([str], [], "requested identities pytest did not find", "disjoint collected, unique"),
    "missing_modules": ReportField([str], [], "names from ModuleNotFoundError objects", "exact text names"),
    "environment_checks": ReportField([str], [], "G6 control's affected identities", "producer only; never test output"),
    "environment_observations": ReportField(
        {str: {str: {"assertion": bool, "git_result": str}}}, {}, "G6's failed-phase observations",
        "producer only; exception types and owned invocation results, never repository text",
        predicate=lambda nodes: all(phase in ("setup", "call", "teardown")
                                   and set(reading) == {"assertion", "git_result"}
                                   and reading["git_result"] in ("", "missing", "refused")
                                   for phases in nodes.values() for phase, reading in phases.items())),
    "environment_control": ReportField({str: str}, {}, "G6's independent environmental control",
                                        "runner_start OS error or same-confinement git control; never pytest text"),
    "failure_records": ReportField(
        {str: [{"when": str, "kind": str, "module": str, "file": str, "assertion_from_test": bool}]}, {},
        "one typed record per failed report, from the exception object", "four identity fields and optional test origin",
        predicate=lambda value: all(set(record) in ({"when", "kind", "module", "file"},
                                                   {"when", "kind", "module", "file", "assertion_from_test"})
                                    for records in value.values() for record in records)),
    "unresolved_imports": ReportField([str], [], "unresolved names in a complete parent-bound import capture",
                                     "absent owned search-path candidates; deletion needs parent path delta and other-tree load"),
    "import_failure_reason": ReportField((str, {str: str}), "", "parent-bound root import disposition",
                                        "environment until ownership is established; missing contexts are scoped by JUnit address"),
    "probe_observations": ReportField((list, str, type(None)), None, "G6 probe payload or its read error",
                                      "bounded exact JSON input/output pairs, or an error or no payload",
                                      predicate=_payload_shape),
    "collection_stopped": ReportField((bool, type(None)), None, "session stopped during collection",
                                      "true requires a collection failure or missing selection, and nothing is "
                                      "established when true; null when unrecorded"),
    "python_sources": ReportField(([str], type(None)), None, "Python names in the copy's pre-run snapshot",
                                  "unique relative Python paths, or null for a Git source listing",
                                  predicate=lambda names: names is None or len(names) == len(set(names)) and all(
                                      name.endswith(".py") and "\\" not in name and ":" not in name
                                      and not PurePosixPath(name).is_absolute() and ".." not in PurePosixPath(name).parts
                                      for name in names)),
}
REPORT_FIELDS["subtests"] = ReportField(
    {str: {"passed": int, "failed": int, "skipped": int, "messages": str, "xfailed": int}}, {},
    "subtest counts and bounded failure text by parent identity", "complete nonnegative counts; parent phases stay separate",
    predicate=lambda value: all({"passed", "failed", "skipped", "messages"} <= set(item)
        <= {"passed", "failed", "skipped", "messages", "xfailed"}
        and all(type(item[key]) is int and 0 <= item[key] <= sys.maxsize for key in ("passed", "failed", "skipped"))
        and type(item["messages"]) is str
        and ("xfailed" not in item or type(item["xfailed"]) is int and 0 <= item["xfailed"] <= item["skipped"])
        and sum(item[key] for key in ("passed", "failed", "skipped")) > 0
        and len(item["messages"]) <= 2000 and (not item["messages"] or item["failed"] > 0)
        for item in value.values()))
for _name in ("passed", "failed", "not_passed", "total", "deselected"):
    REPORT_FIELDS[_name] = ReportField(int, int(_name in ("passed", "total")), "runner tally",
                                      "machine count; phase and annotation bounds, aggregate total, omitted count",
                                      predicate=lambda value: 0 <= value <= sys.maxsize)
for _name in ("collected", "started", "finished"):
    REPORT_FIELDS[_name] = ReportField(int, 1, "producer progress tally", "equals the corresponding identity or phase count",
                                      predicate=lambda value: 0 <= value <= sys.maxsize)
for _name in ("own_config", "loaded_complete"):
    REPORT_FIELDS[_name] = ReportField(bool, False, "execution flag", "exact boolean")
REPORT_FIELDS["degraded"] = ReportField(bool, False, "the run fell short of a whole run",
                                        "exact boolean; never true beside a pass, and nothing is established when true")
REPORT_FIELDS["completed"] = ReportField(bool, True, "pytest's exit was 0 or 5 and every expected test finished",
                                         "exact boolean; true beside every pass, false beside every failure")
for _name in ("seconds",):
    REPORT_FIELDS[_name] = ReportField(float, 0.0, "elapsed time", "finite and nonnegative",
                                      predicate=lambda value: math.isfinite(value) and value >= 0)
for _name in ("python", "interpreter_source", "command", "source_before", "receipt", "receipt_withheld",
              "receipt_error", "baseline", "patched", "baseline_withheld"):
    REPORT_FIELDS[_name] = ReportField(str, "", "execution or receipt annotation", "text only")
REPORT_FIELDS["custody_receipt"] = ReportField(
    str, "", "host-store identity of the run's per-check custody observation (g6.workforce.custody_runs)",
    "text identity only; ingestion resolves it in G6's own store, and an empty or unresolved one supplies no authority")
for _name in ("changed", "os_errors", "import_path", "env_set_by_g6", "ignored_loadable"):
    REPORT_FIELDS[_name] = ReportField([str], [], "execution identity listing", "text members; os_errors annotate recorded failures")
REPORT_FIELDS["changed"] = ReportField([str], [], "files that changed under the run",
                                       "text members; named only beside the verdict that says files changed")
for _name in ("failure_messages", "messages", "repo_env", "loaded_outside", "loaded_inside", "submodules_not_hashed", "links_left_out",
              "links_materialised", "generated_copied", "generated_left_out", "ignored_inputs", "check_digests"):
    REPORT_FIELDS[_name] = ReportField({str: str}, {}, "execution annotation by identity", "text keys and values")
REPORT_FIELDS["isolation"] = ReportField(_ISOLATION, {"backend": "recorded"}, "execution boundary",
                                        "known typed fields, backend required", required_members=("backend",))
for _name in ("failure_messages", "messages"):
    REPORT_FIELDS[_name] = ReportField({str: str}, {}, "failure annotations by identity",
                                      "failed phase, or an uncollected collection failure; never omitted")
#: An observation's result, and the verdict its record gives it (``behaviour_runner.run``).
OBSERVED_VERDICTS = {"passed": "passed", "failed": "failed", "error": "not_run"}
REPORT_FIELDS["g6_observation"] = ReportField(
    {"result": str, "detail": str, "observed": dict, "owned_probe": bool, "observations": list},
    {"result": "passed", "detail": "G6 observed the calls in its isolated runner"},
    "G6's own observation of a confirmed check or probe", "a known result and its detail; observations are "
    "input/output pairs", required_members=("result", "detail"),
    predicate=lambda value: value["result"] in OBSERVED_VERDICTS and all(
        type(pair) is dict and set(pair) == {"input", "output"} for pair in value.get("observations", ())))
REPORT_FIELDS["bootstrap_sha256"] = ReportField(str, "0" * 64, "the observation runner's bootstrap program",
                                                "a SHA-256 hex digest",
                                                predicate=lambda value: re.fullmatch("[0-9a-f]{64}", value) is not None)
REPORT_FIELDS["execution_artifact"] = ReportField(
    {"version": str, "artifact_digest": str, "base_commit": str, "files": {str: str}},
    {"version": "execution-run.v1", "artifact_digest": "0" * 64, "base_commit": "", "files": {}},
    "the copy a bound observation ran on", "execution-run.v1, every member present",
    required_members=("version", "artifact_digest", "base_commit", "files"),
    predicate=lambda value: value["version"] == "execution-run.v1")
REPORT_FIELDS["execution_limit"] = ReportField(str, "", "what the observation runner cannot rule out", "text only")
#: G6's observation record: what ``behaviour_runner.run`` returns for a confirmed check or a probe (``_run``'s
#: ``observation``), with the ``execution_artifact`` ``verification_search._run_check`` adds to a bound run. Each field,
#: True where the record must hold it, is read by its ``REPORT_FIELDS`` entry (``read_observation``). A runner's report
#: holds none of ``OBSERVATION_ONLY``: one that does is not read (``read_report``).
OBSERVATION_FIELDS = {"verdict": True, "said": True, "g6_observation": True, "source_before": True, "seconds": True,
                      "output": False, "isolation": False, "execution_limit": False, "python": False,
                      "interpreter_source": False, "import_path": False, "own_config": False, "command": False,
                      "bootstrap_sha256": False, "execution_artifact": False, "receipt": False}
OBSERVATION_ONLY = frozenset({"g6_observation", "bootstrap_sha256", "execution_artifact", "execution_limit"})

REPORT_LISTINGS = {"test_outcomes": dict, "failed_ids": list, "setup_errors": dict,
                   "omitted_ids": list, "collected_ids": list, "not_found_ids": list, "subtests": dict}
REPORT_PHASES = ("setup", "call", "teardown")
REPORT_OUTCOMES = frozenset({"passed", "failed", "skipped"})
REPORT_VERDICTS = frozenset({*RAN, CHANGED, RUN_INCONSISTENT, CRASHED, "timed_out", "collection_error",
                             "no_tests_collected", "pytest_not_found", "inconsistent_report", "incomplete",
                             "could_not_start", "not_run"})


#: Every state in which a run establishes nothing: no pass, no failure of a test's body, no replay count and no killed
#: negative control. ``read_report`` decides each from the whole report (``RunReport.withheld``), and ``established``
#: decides whose code ran from a listing of the tree's own files. A statement of support is made only where none holds.
NO_AUTHORITY = {
    "unreadable": "the report does not read as one the runner writes, or one part of it contradicts another",
    "no_result": "the run's verdict is neither a pass nor a failure",
    "changed_source": "the report records source files changed under the run",
    "degraded": "the report marks the run degraded",
    "incomplete": "the report records that the run did not complete",
    "loading_unknown": "the report cannot say which code the run loaded",
    "foreign_code": "the run loaded the tree's own modules from outside the tree",
}


def report_covers(check: str, node: str) -> bool:
    """Whether the test ``node`` is in the scope ``check`` names, by pytest's own reading of a selection
    (``_pytest.main.resolve_collection_argument`` and its match while collecting): after the path, everything from the
    first "[" is one parameter of the last name, and a selection with a parameter matches the test of exactly that
    name, so ``test_add[a]`` never covers ``test_add[a][b]``, another parameter of the same function. A folder or file
    covers what lies under it, whatever its name holds (pytest collects a folder named ``pkg[1]`` under its parent,
    though it refuses to be asked for it alone); a class covers its tests; a function each of its parameters."""
    check = check.rstrip("/")
    if node == check:
        return True
    path, named, names = check.partition("::")
    if not named:
        return node.startswith((path + "/", path + "::"))
    if "[" in names:
        return False
    return node.startswith(check + "::") or (node.startswith(check + "[") and node.endswith("]"))


@dataclass(frozen=True, eq=False)
class PhaseRecord(Mapping):
    """An immutable ordered phase record; unknown records never have a body result."""
    entries: tuple[tuple[str, str], ...]
    valid: bool
    failed_subtests: bool = False
    passed_subtests: int = 0
    skipped_subtests: int = 0
    xfailed_subtests: int = 0

    def __getitem__(self, key):
        return dict(self.entries)[key]

    def __iter__(self):
        return (key for key, _ in self.entries)

    def __len__(self):
        return len(self.entries)

    def body(self) -> str:
        """Failed subtests win; otherwise keep the parent's non-pass. A passing parent
        becomes skipped for any xfailed subtest, or skipped subtests with none passed.
        Readers and progress tallies use this same disposition.
        """
        if not self.valid:
            return "error" if "failed" in self.values() else "not_run"
        if self.failed_subtests:
            return "failed"
        # A failed call is a positive body match, including an independently
        # failed teardown. A fixture failure alone is never a body failure.
        if self.get("setup") == "passed" and self.get("call") == "failed":
            return "failed"
        if "failed" in self.values():
            return "error"
        return "skipped" if ("skipped" in self.values() or self.xfailed_subtests
                             or (self.skipped_subtests and not self.passed_subtests)) else "passed"


def read_phases(raw: object) -> PhaseRecord:
    if type(raw) is PhaseRecord:
        return raw
    typed = _report_type(raw, {str: str})
    items = tuple(raw.items()) if typed else ()
    names = tuple(key for key, _ in items)
    valid = (typed and set(raw.values()) <= REPORT_OUTCOMES and
             (items == (("collection", "skipped"),) or
              (names == (REPORT_PHASES if raw.get("setup") == "passed" else ("setup", "teardown")))))
    return PhaseRecord(items, bool(valid))


def _junit_address(node: str) -> tuple[str, str]:
    """Map a structured pytest identity to its JUnit address; parameters are opaque."""
    path, separator, selected = node.partition("::")
    if not separator:
        return "", path.replace("/", ".").removesuffix(".py")
    names, bracket, parameter = selected.partition("[")
    address = names.split("::")
    address[-1] += bracket + parameter
    return ".".join([path.replace("/", ".").removesuffix(".py"), *address[:-1]]), address[-1]


@dataclass(frozen=True)
class RunReport:
    """A detached reading. Even an unknown report retains typed identity hints.

    Hints only select unknown observations; they never authorize a pass or kill.
    Diagnostic verdicts keep the released review meaning, independently of body
    observations. What the run establishes is stated here alone: ``outcome`` and
    ``body_result``, both unknown in any ``NO_AUTHORITY`` state (``withheld``);
    ``established`` adds whose code ran. No consumer states it from the fields.
    """
    valid: bool
    phases: Mapping[str, PhaseRecord]
    nodes: frozenset[str]
    started: frozenset[str]
    failed: frozenset[str]  # failed_ids/setup_errors only; collection errors stay distinct
    omitted: frozenset[str]
    collection_errors: frozenset[str]
    rootdir: str
    verdict: str
    said: str
    output: str
    data: Mapping[str, object]
    outcome: str
    loading_known: bool  # diagnostics survive unrelated errors; outcome still needs whole-report validity
    #: Each ``NO_AUTHORITY`` state the report itself is in, in that order. Non-empty: ``outcome`` and every
    #: ``body_result`` are unknown, whatever the phases say.
    withheld: tuple[str, ...] = ("unreadable",)

    @property
    def has_phase_data(self) -> bool:
        """Whether this validated shape carries phase data rather than no telemetry."""
        return self.valid and self.data["test_outcomes"] is not None

    def full(self, node: str) -> str:
        return f"{self.rootdir}/{node}" if self.rootdir else node

    def collection_errors_for(self, check: str) -> frozenset[str]:
        """A check's own failed collections, including a parent that could not collect it."""
        return frozenset(node for node in self.collection_errors
                         if node == "" or report_covers(check, node) or report_covers(node, check))

    def import_reason_for(self, check: str) -> str:
        """Uncaptured failures with valid run custody withhold only their own scope."""
        reason = self.data.get("import_failure_reason", "")
        if isinstance(reason, str):
            return reason
        addresses = {}
        for key, value in reason.items():
            if value not in ("environment", "check_error"):
                return "check_error"
            if key == "":
                continue
            if value != "check_error":
                return "check_error"
            try:
                address = _decode_json(key)
            except (ValueError, RecursionError, MemoryError):
                return "check_error"
            if not (type(address) is list and len(address) == 2 and all(type(p) is str for p in address)):
                return "check_error"
            addresses[tuple(address)] = value
        prefix = self.rootdir + "/" if self.rootdir else ""
        selected = {check, *self.phases, *self.collection_errors_for(check)}
        for node in selected:
            if report_covers(check, node) or report_covers(node, check):
                relative = node.removeprefix(prefix)
                if (addresses.get(_junit_address(relative)) == "check_error"
                        or addresses.get(("", relative)) == "check_error"):
                    return "check_error"
        return reason.get("", "")

    def body_result(self, check: str) -> str:
        """A positive body match for this requested scope, or unknown. The one statement of what a run shows of a
        check's tests: a report in any ``NO_AUTHORITY`` state shows nothing, nor does a scope with a test left out or a
        collection that failed."""
        if type(check) is not str or self.withheld:
            return "unknown"
        records = [record.body() for node, record in self.phases.items() if report_covers(check, node)]
        if self.collection_errors_for(check) or any(report_covers(check, node) for node in self.omitted):
            return "unknown"
        if FAILED in records:
            return FAILED
        return PASSED if records and all(value == PASSED for value in records) else "unknown"

    def selected(self, check: str) -> bool:
        """Whether the producer recorded any identity in this requested scope."""
        return type(check) is str and any(report_covers(check, node) for node in self.nodes)

    def dispositions(self) -> dict[str, dict[str, str]]:
        """Receipt-owned phase facts for every collected node, including phases that never ran."""
        if not self.valid:
            return {}
        return {node: {phase: self.phases.get(self.full(node), {}).get(phase, 'not_run')
                       for phase in REPORT_PHASES} for node in self.data.get('collected_ids', ())}

    def wire(self) -> dict:
        """A fresh wire representation for the producer's result builder."""
        def thaw(value):
            if type(value) is MappingProxyType:
                return {key: thaw(item) for key, item in value.items()}
            if type(value) is tuple:
                return [thaw(item) for item in value]
            return value
        found = thaw(self.data)
        found.update(verdict=self.verdict, said=self.said, output=self.output)
        if not self.valid:
            # A projection must never sanitize an invalid optional field into
            # readable evidence. Keep unknown explicit, and keep identity hints.
            prefix = self.rootdir + "/" if self.rootdir else ""
            # Preserve which tests started, including their partial phases: a
            # timeout after setup differs from a check never reached. Mark each
            # record unreadable so projecting cannot authorize any body result.
            found["test_outcomes"] = {
                node[len(prefix):]: {**dict(self.phases[node].entries), "report": "unreadable"}
                for node in self.started
            } if self.started else []
            found["collected_ids"] = sorted(node[len(prefix):] for node in self.nodes)
        return found


def _records_on_failures(records: object, phases: Mapping[str, PhaseRecord], collection_failures: set[str]) -> bool:
    """Whether every typed failure record (``failure_records``) stands on a failure: a test's on a phase its outcomes
    record as failed, a collection error's (``collect``) on a collection failure the report lists (a failure message
    for a node that ran no phase). A record on a phase that passed (or a phase never recorded), or a collection error's
    with no such failure, makes the whole report unknown, never a reading of that test."""
    if records is None:
        return True   # absent
    if not REPORT_FIELDS["failure_records"].accepts(records):
        return False  # malformed: the report is unreadable, and no member of it is used as a key
    # pytest hands one failed report per phase to the hook, so a phase has at most one record: a second one, of
    # whatever kind, is not the producer's and could hide a crash behind an assertion
    if any(len(found) != len({record["when"] for record in found}) for found in records.values()):
        return False
    return all((record["when"] == "collect" and node in collection_failures)
               or (node in phases and phases[node].get(record["when"]) == "failed")
               for node, found in records.items() for record in found)


def read_report(raw: object) -> RunReport:
    """The only raw per-test report reader: one failure makes the whole unknown."""
    if type(raw) is RunReport:
        return raw
    original = raw.copy() if type(raw) is dict else {}
    value = {key: item for key, item in original.items() if type(key) is str}
    typed = (type(raw) is dict and len(value) == len(original)
             and all(key in REPORT_FIELDS and key not in OBSERVATION_ONLY for key in value)
             and all(not field.required or name in value for name, field in REPORT_FIELDS.items())
             and all(REPORT_FIELDS[name].accepts(item) for name, item in value.items()
                     if type(name) is str and name in REPORT_FIELDS))
    # Recover identities even from an invalid listing, but only exact text keys.
    named = set()
    listings = {}
    for key, container in REPORT_LISTINGS.items():
        listing = value.get(key)
        ids = tuple(node for node in listing if type(node) is str) if type(listing) in (dict, list) else ()
        named.update(ids)
        listings[key] = ids
    root = value.get("rootdir")
    root = root if type(root) is str else ""
    phases_raw = value.get("test_outcomes")
    phase_items = {node: item for node, item in phases_raw.copy().items() if type(node) is str} if type(phases_raw) is dict else {}
    phases = {node: read_phases(item) for node, item in phase_items.items()}
    subtests = value.get("subtests", {}) if typed else {}
    subtest_failures = {node for node, item in subtests.items() if item["failed"]}
    phases = {node: PhaseRecord(record.entries, record.valid, node in subtest_failures,
                               passed_subtests=subtests.get(node, {}).get("passed", 0),
                               skipped_subtests=subtests.get(node, {}).get("skipped", 0),
                               xfailed_subtests=subtests.get(node, {}).get("xfailed", 0))
              for node, record in phases.items()}
    failed, setup = set(listings["failed_ids"]), set(listings["setup_errors"])
    omitted, collected = set(listings["omitted_ids"]), set(listings["collected_ids"])
    phase_failures = {node for node, record in phases.items() if "failed" in record.values()} | subtest_failures
    # A session that stopped while collecting started no test: what pytest had collected by then has no phases and was
    # not left out either. That is the producer's own shape for it (``_Counted``: collection_finish lists the items,
    # sessionfinish marks the stop), the one in which a collected test is neither run nor omitted. It establishes
    # nothing (``incomplete`` below); read as a report, it says which file could not be collected.
    stopped_collecting = (value.get("collection_stopped") is True
                          and not any("setup" in record for record in phases.values())
                          and set(phases) | omitted <= collected)
    # Released progress can list collected tests before any phase starts. Only
    # the explicit incomplete diagnostic may retain these unstarted identities;
    # its verdict withholds every body result, including after wire projection.
    unstarted_progress = (value.get("verdict") == "incomplete" and not phases
                          and omitted <= collected)
    consistent = ((collected == set(phases) | omitted or stopped_collecting or unstarted_progress)
                  and not (set(phases) & omitted)
                  and not (set(listings["not_found_ids"]) & collected)
                  and not (failed & setup) and failed | setup == phase_failures
                  and all(phases[node].get("setup") == "failed" for node in setup if node in phases)
                  and setup <= set(phases)
                  and set(subtests) <= set(phases)
                  and all(len(ids) == len(set(ids)) for ids in listings.values())
                  and all(record.valid for record in phases.values()))
    verdict = value.get("verdict") if type(value.get("verdict")) is str else ""
    consistent &= verdict in REPORT_VERDICTS
    # Loading telemetry is one fact, never two independently optional claims.
    consistent &= ("loaded_outside" in value) == ("loaded_complete" in value)
    if phases_raw is None:
        # A process that never wrote progress has no phase data. This is an
        # explicit wire shape only for non-ran diagnostics, never a substitute
        # for missing/corrupt phases of a passed or failed run.
        consistent &= verdict not in RAN and root == ""
    if verdict in ("could_not_start", "pytest_not_found", "not_run"):
        consistent &= root == "" and not named
    if verdict == PASSED and phase_failures:
        consistent = False
    if verdict in ("could_not_start", "pytest_not_found", "not_run") and phases:
        consistent = False
    for name in ("passed", "failed", "not_passed", "total", "deselected", "collected", "started", "finished"):
        item = value.get(name)
        if name in value and (type(item) is not int or item < 0):
            consistent = False
    if all(name in value for name in ("passed", "failed", "total")):
        consistent &= value["total"] == value["passed"] + value["failed"] if typed else False
    if "deselected" in value:
        consistent &= type(value["deselected"]) is int and value["deselected"] == len(omitted)
    counters = {"collected": len(collected) - sum(record.get("collection") == "skipped" for record in phases.values()),
                "started": sum("setup" in record for record in phases.values()),
                "finished": sum("teardown" in record for record in phases.values())}
    for name, count in counters.items():
        if name in value:
            consistent &= type(value[name]) is int and value[name] == count
    messages = set(value.get("failure_messages", {})) | set(value.get("messages", {})) if typed else set()
    collection_failures = messages - set(phases)
    consistent &= _records_on_failures(value.get("failure_records"), phases, collection_failures)
    consistent &= not (collection_failures & collected) and not ((messages & set(phases)) - phase_failures)
    consistent &= not any(parent == "" or report_covers(parent, node)
                          for parent in collection_failures for node in collected)
    if verdict == PASSED and collection_failures:
        consistent = False
    any_failure = bool(phase_failures or collection_failures)
    if value.get("collection_stopped") is True:
        consistent &= bool(collection_failures or listings["not_found_ids"]) and verdict != PASSED
    passes = sum(record.body() == PASSED for record in phases.values())
    skips = sum(record.body() == "skipped" for record in phases.values())
    # Process summaries may withhold a result, but cannot contradict a positive
    # disposition. Progress uses the explicit non-final diagnostic below.
    if verdict == FAILED:
        consistent &= any_failure
    if verdict == PASSED:
        consistent &= not any_failure
    if verdict == "no_tests_collected":
        consistent &= not any_failure and not any("setup" in record for record in phases.values())
    if verdict == RUN_INCONSISTENT:
        consistent &= not any_failure
    if verdict == "collection_error" and phases_raw is not None:
        consistent &= not phase_failures and (bool(collection_failures) or not phases)
    if listings["not_found_ids"]:
        consistent &= verdict not in {*RAN, "no_tests_collected", RUN_INCONSISTENT}
    if typed and value.get("missing_modules"):
        consistent &= any_failure
    # JUnit groups by class/name, not nodeid, and merges multiple failed phases.
    # Bounds retain that released count meaning while rejecting impossible
    # tallies; exact identity counts above come from the producer's own lists.
    max_passes = sum(record.get("call") == PASSED for record in phases.values())
    max_failures = sum(outcome == FAILED for record in phases.values() for outcome in record.values())
    max_failures += sum(phases[node].get("call") != FAILED for node in subtest_failures if node in phases)
    max_failures += len(collection_failures)
    bounds = {"passed": (int(bool(passes) and not any_failure and verdict in RAN), max_passes),
              "failed": (int(any_failure), max_failures),
              "not_passed": (int(bool(skips) and not any_failure), skips),
              "total": (int(any_failure or (bool(passes) and verdict in RAN)), max_passes + max_failures)}
    for name, (minimum, maximum) in bounds.items():
        if name in value:
            consistent &= type(value[name]) is int and minimum <= value[name] <= maximum
    if "seconds" in value:
        consistent &= type(value["seconds"]) is float and math.isfinite(value["seconds"]) and value["seconds"] >= 0
    if "os_errors" in value and type(value["os_errors"]) is list:
        consistent &= all(type(node) is str and node in phase_failures or
                          (type(node) is str and node in messages)
                          for node in value["os_errors"]) if typed else False
    # The run's own record of what happened to it is one fact with its verdict, read here with the rest of the
    # report and never left to a consumer. The producer names changed files only under the verdict that says so; it
    # marks no pass degraded or not completed, and no failure completed (``completed``: pytest's exit was 0 or 5 and
    # every test it expected finished).
    changed_source = "changed" in value and value["changed"] != []
    degraded = "degraded" in value and value["degraded"] is not False
    if changed_source:
        consistent &= verdict == CHANGED
    if verdict == PASSED:
        consistent &= not degraded and value.get("completed", True) is True
    if verdict == FAILED:
        consistent &= value.get("completed", False) is False
    valid = bool(typed and consistent)
    if not valid:
        unknown = {}
        for node in named:
            entries = phases[node].entries if node in phases else ()
            if node in failed | setup and not any(outcome == "failed" for _, outcome in entries):
                entries += (("unnamed", "failed"),)
            unknown[node] = PhaseRecord(entries, False)
        phases = unknown
    full = (lambda node: f"{root}/{node}") if root else (lambda node: node)
    def text(key, default=""):
        return value[key] if type(value.get(key)) is str else default
    def freeze(item):
        if type(item) is dict:
            return MappingProxyType({key: freeze(member) for key, member in item.items()})
        if type(item) is list:
            return tuple(freeze(member) for member in item)
        return item
    data = {key: freeze(item) for key, item in value.items() if type(key) is str and key in REPORT_FIELDS
            and key not in OBSERVATION_ONLY and REPORT_FIELDS[key].accepts(item)}
    # Positive body facts are decided here, including execution completeness.
    # Diagnostics retain their released verdict separately from this evidence.
    loading_fields = {"loaded_complete", "loaded_outside"} & value.keys()
    loading_known = not loading_fields or (
        len(loading_fields) == 2 and value.get("loaded_complete") is True
        and _report_type(value.get("loaded_outside"), {str: str}))
    # Every state that establishes nothing, decided once for every consumer (``NO_AUTHORITY``). A failure pytest ran to
    # is recorded as not completed (its exit was 1), so that mark withholds a pass only; a session that stopped while
    # collecting completed nothing.
    incomplete = (verdict == PASSED and value.get("completed", True) is not True) or (
        "collection_stopped" in value and value["collection_stopped"] not in (False, None))
    states = {"unreadable": not valid, "no_result": verdict not in RAN, "changed_source": changed_source,
              "degraded": degraded, "incomplete": incomplete, "loading_unknown": not loading_known}
    withheld = tuple(name for name in NO_AUTHORITY if states.get(name))
    outcome = "unknown"
    if not withheld:
        if verdict == PASSED and passes:
            outcome = PASSED
        elif verdict == FAILED and any(record.body() == FAILED for record in phases.values()):
            outcome = FAILED
    return RunReport(valid, MappingProxyType({full(node): record for node, record in phases.items()}),
                     frozenset(full(node) for node in named | collection_failures),
                     frozenset(full(node) for node in listings["test_outcomes"]),
                     frozenset(full(node) for node in failed | setup),
                     frozenset(full(node) for node in omitted), frozenset(full(node) for node in collection_failures),
                     root, text("verdict", "not_run"),
                     text("said"), text("output"), MappingProxyType(data), outcome, loading_known, withheld)


def read_observation(raw: object) -> dict | None:
    """The only reader of an observation record (``OBSERVATION_FIELDS``), by the schema ``read_report`` reads a runner's
    report by: every field one of the record's and of its declared type (``REPORT_FIELDS``), each required one present,
    and the verdict the one its observation's result gives. A detached copy, or None when any of that fails: the record
    then says nothing."""
    if type(raw) is not dict:
        return None
    found = raw.copy()
    if not (all(type(key) is str and key in OBSERVATION_FIELDS and REPORT_FIELDS[key].accepts(item)
                for key, item in found.items())
            and all(name in found for name, required in OBSERVATION_FIELDS.items() if required)
            and found["verdict"] == OBSERVED_VERDICTS[found["g6_observation"]["result"]]):
        return None
    try:
        return _decode_json(json.dumps(found, allow_nan=False))
    except (RecursionError, MemoryError):
        raise json.JSONDecodeError("a JSON record exceeds decoder limits", "", 0) from None


class RepoRefused(ValueError):
    """The repository or the request cannot be run; ``code`` is its stable ``G6_E_*`` code."""

    def __init__(self, code: str, message: str, *, isolation: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.isolation = dict(isolation or {})


#: Before every git command: no index refresh (``--no-optional-locks``); paths are paths, never patterns
#: (``--literal-pathspecs``: ``a[1].py`` is not also ``a1.py``); names unquoted; and hunks never merged across the
#: unchanged lines between them, whatever the owner's ``diff.interHunkContext`` (review M7). And nothing in .git the
#: patch's author controls changes what git reports (the review of VS-4, finding 1): no replace ref
#: (``--no-replace-objects``), no file-system monitor or untracked cache answering for the working tree, and no sparse
#: checkout marking the entries of the private index ``_private`` builds. Its first part stands for git itself, found
#: when the command runs through ``git_env.git_program`` (on PATH, never the current folder: Windows looks there
#: first for a bare name, so a project could ship its own git.exe; the security review of W1-W5, F1).
_GIT_PROGRAM = object()
_GIT = (_GIT_PROGRAM, "--no-optional-locks", "--literal-pathspecs", "--no-replace-objects", "-c", "core.quotepath=off",
        "-c", "diff.interHunkContext=0", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
        "-c", "core.sparseCheckout=false")


def _carried(value: bytes) -> bool:
    """Whether a command line carries ``value`` to git here byte for byte: anywhere a system passes bytes; on Windows, which
    passes UTF-16, only UTF-8 (git for Windows reads a lone surrogate on its command line as U+FFFD, so a name's WTF-8
    bytes, and bytes that are not UTF-8, would ask it of another name)."""
    if os.name != "nt":
        return True
    try:
        value.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _argument(value: str | bytes) -> str | bytes:
    """One argument for git: text as it is; bytes (a name's, ``GitName.raw``, given by an explicit call) as they are where
    the system passes bytes, and on Windows as the UTF-8 they are, or a refusal where no command line can carry them to git
    there (``_carried``): git would be asked of another name."""
    if not isinstance(value, bytes) or os.name != "nt":
        return value
    if not _carried(value):
        named = shown_name(value.decode("utf-8", "surrogateescape"))
        raise RepoRefused("G6_E_GIT_COMMAND_FAILED", f"git here cannot be given the name {named} on its command line, so "
                                                     "G6 did not ask it about that file"[:200])
    return value.decode("utf-8")


def _git(repo: Path, *args: str | bytes, ok: tuple[int, ...] = (0,), timeout_s: float = GIT_TIMEOUT_S,
         index: Path | None = None, isolated_config: bool = False) -> bytes:
    """One read-only git command in ``repo`` (``_GIT``'s options first), in ``git_env.safe_git_env``'s clean
    environment (none of git's own redirections such as GIT_DIR, no transport, no lazy fetch) with every config key
    that would start a program switched off, the drivers any config defines included (one ``git_env.DRIVER_QUERY``
    first, in the same window), and a ``status`` or ``diff`` never entering a submodule (``git_env.safe_git_args``):
    the repository's .git/config may be the agent's (conformance K1, review B2-C1 and B2-C2). ``index``: a private
    index file G6 made (``_private``) in place of the repository's own. A name is given as its bytes (``GitName.raw``,
    ``_argument``), never as text."""
    if find_program("git") is None:
        raise RepoRefused("G6_E_GIT_MISSING_BINARY", SAID["no_git"])
    args = tuple(_argument(arg) for arg in args)
    def environment(scratch, drivers=()):
        env = git_env.safe_git_env(Path(scratch), drivers)
        if isolated_config:
            env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_SYSTEM=os.devnull, GIT_CONFIG_GLOBAL=os.devnull)
        return env
    try:
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors, \
                tempfile.TemporaryDirectory(prefix="g6-git-") as scratch:
            with component_process.window(timeout_s):
                code = component_process.run_process([git_env.git_program(), "-C", str(repo), *git_env.DRIVER_QUERY],
                                                     env=environment(scratch), stdout=output,
                                                     stderr=errors)
                output.seek(0)
                env = environment(scratch, git_env.driver_settings(code, output.read()))
                if index is not None:
                    env["GIT_INDEX_FILE"] = str(index)
                output.seek(0)
                output.truncate()
                command = [git_env.git_program() if part is _GIT_PROGRAM else part for part in _GIT]
                code = component_process.run_process([*command, "-C", str(repo), *git_env.safe_git_args(*args)],
                                                     env=env, stdout=output, stderr=errors)
            if code not in ok:
                errors.seek(0)
                said = errors.read(800).decode("utf-8", "replace").strip()[:200]
                raise RepoRefused("G6_E_GIT_COMMAND_FAILED", f"git {args[0]} failed: {said}")
            output.seek(0)
            return output.read()
    except component_process.ContainmentFailure:
        raise
    except component_process.ExecutionInterrupted as exc:
        if exc.stopped:
            raise
        component_process.checkpoint()  # an enclosing allowance must reach the Door
        raise RepoRefused("G6_E_GIT_COMMAND_FAILED", f"git {args[0]} failed (TimeoutExpired)") from exc
    except git_env.UnsafeGitConfig as exc:
        raise RepoRefused("G6_E_GIT_COMMAND_FAILED", f"git {args[0]} not run: {exc}") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise RepoRefused("G6_E_GIT_COMMAND_FAILED", f"git {args[0]} failed ({type(exc).__name__})") from exc


def within(seconds: float, read: Callable[[], object]) -> object | None:
    """``read()``, each git command it runs (``_git``) within ``seconds`` from now, or None when they ran out first:
    ``_git``'s rule for its own window, for several reads. An operator stop, unconfirmed process cleanup and an
    enclosing allowance that ran out are raised as ever."""
    try:
        with component_process.window(seconds):
            return read()
    except component_process.ExecutionInterrupted as exc:
        if exc.stopped:
            raise
        component_process.checkpoint()  # an enclosing allowance must reach the Door
        return None


def _private(repo: Path, commit: str, *commands: tuple[str, ...]) -> list[bytes]:
    """Each of ``commands`` run with a private index G6 builds from ``commit``'s tree in a scratch folder (the review of
    VS-4, finding 1): the repository's own index, its stat cache, its assume-unchanged and skip-worktree flags and any
    entry written into it are never consulted, so ``git diff`` with it hashes every tracked file and compares the
    content with the base commit's blob (after git's line-ending conversion, so an untouched file is never a change),
    and ``ls-files --others`` lists every file the base tree does not hold. ``_DIFF`` is never run alone: git's own listing
    of the tracked files it cannot see (``_UNSEEN``) is read after it with the same index, and a file it names that the diff
    left out refuses (``_left_none_out``; repair 1's open item A)."""
    with tempfile.TemporaryDirectory(prefix="g6-index-") as scratch:
        index = Path(scratch) / "index"
        _git(repo, "read-tree", *([commit] if commit else ["--empty"]), index=index)   # no commit yet: empty
        found = [_git(repo, *command, index=index) for command in commands]
        if _DIFF in commands:
            _left_none_out(found[commands.index(_DIFF)], _git(repo, *_UNSEEN, index=index), len(commit) or 40)
        return found


def _tracked_new(repo: Path, commit: str, spec: list[str] | tuple[str, ...] = ()) -> set[str]:
    """The files the repository's own index tracks that ``commit`` does not hold, gitlinks aside, present in the
    working tree: staged new files, and among them a file force-added (``git add -f``) under a path git ignores, which
    ``ls-files --others --exclude-standard`` against the private index leaves out as ignored and ``ignored_inputs``
    leaves out as tracked (the security review of W1-W5, F4). Only ever added to what the private index lists, so an
    entry written into the index can add a file to the change, never take one out; one naming a path git never stages
    refuses the change (``_index_path``)."""
    linked: dict[Path, bool] = {}
    staged = {_index_path(repo, rel, linked)
              for meta, rel in _entries(_git(repo, "ls-files", "--stage", "-z", *spec)) if not meta.startswith("160000 ")}
    base = set(_paths(_git(repo, "ls-tree", "-r", "-z", "--name-only", commit, *spec))) if commit else set()
    present = set()
    for rel in staged - base:       # looked for where git looks (``_on_disk``); one G6 cannot look for so is kept, to refuse
        on_disk, exact = _on_disk(rel)
        if rel and (not exact or os.path.lexists(repo / on_disk)):
            present.add(rel)
    return present


def _gitlinks(repo: Path, index: bytes | None = None) -> tuple[str, ...]:
    """The gitlinks (mode 160000) the index (``index``: its ``ls-files --stage -z`` listing, when already read) or HEAD
    holds, each a submodule that was never set up here: a folder git does not enter (each status and diff skips
    submodules, ``git_env.safe_git_args``, and ``submodule.recurse`` is off) and G6 hashes itself (``_submodule``). A
    refusal (``G6_E_GIT_SUBMODULE_REFUSED``) when one was set up, a .git file or folder in its folder or anything under
    the repository's .git/modules: git would run inside it under that submodule's own config (review B2-C1)."""
    listed, head = git_env.GITLINK_QUERIES
    records = [record for listing in (_git(repo, *listed) if index is None else index, _git(repo, *head, ok=(0, 128)))
               for record in listing.split(b"\0") if record.startswith(b"160000 ")]
    if not records:
        return ()
    linked: dict[Path, bool] = {}
    paths = {record: _index_path(repo, GitName(record.partition(b"\t")[2]), linked) for record in records}
    folders = _git(repo, "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir").decode(
        "utf-8", "surrogateescape").splitlines()
    modules = any(_holds_anything(Path(folder) / "modules") for folder in folders if folder)
    set_up = [record for record, rel in paths.items() if modules or os.path.lexists(repo / _on_disk(rel)[0] / ".git")]
    if set_up:
        try:
            git_env.refuse_gitlinks(b"\0".join(set_up))
        except git_env.UnsafeGitConfig as exc:
            raise RepoRefused(git_env.SUBMODULE_REFUSED, str(exc)) from exc
    return tuple(sorted(set(paths.values())))


def _holds_anything(folder: Path) -> bool:
    """Whether ``folder`` has an entry; one that cannot be read may (True)."""
    try:
        return folder.is_dir() and any(folder.iterdir())
    except OSError:
        return True


def _gitlink_entries(listing: bytes, field: int) -> dict[str, str]:
    """Each gitlink of a ``ls-files --stage`` (``field`` 1) or ``ls-tree`` (``field`` 2) listing: path to commit."""
    found = {}
    for meta, rel in _entries(listing):
        if meta.startswith("160000 "):
            found[rel] = meta.split()[field]
    return found


def _paths(raw: bytes) -> list[GitName]:
    """The paths of a git listing that names paths alone (``-z``: each ended by a NUL), each a ``GitName`` of git's own
    bytes: the listing's reader, where the type is made."""
    return [GitName(path) for path in raw.split(b"\0") if path]


def _entries(raw: bytes) -> list[tuple[str, GitName]]:
    """The records of a git listing whose path follows git's own fields and a tab (``ls-files --stage``, ``ls-tree``), each
    those fields as text and the path, a ``GitName`` of git's own bytes: the path is never read out of text."""
    found = []
    for record in raw.split(b"\0"):
        if record:
            meta, _, path = record.partition(b"\t")
            found.append((meta.decode("utf-8", "surrogateescape"), GitName(path)))
    return found


def _tagged(raw: bytes) -> list[tuple[str, GitName]]:
    """The records of ``ls-files -v -z``: each its one-letter tag and the path after the tag and a space, a ``GitName`` of
    git's own bytes, read at those places as the listing has always been read."""
    return [(record[:1].decode("utf-8", "surrogateescape"), GitName(record[2:])) for record in raw.split(b"\0") if record]


def _text(raw: bytes) -> str:
    """Bytes git holds as text, with the line endings ``Path.read_text`` gives (universal newlines), so a file read
    from git and the same file read from the disk compare equal whatever ``core.autocrlf`` did to either."""
    return raw.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")


def _control(value: str) -> bool:
    """A control character anywhere (a NUL ends a command-line argument; a newline or an escape is never a name)."""
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def shape_problem(value: object, what: str) -> str:
    """Why ``value`` cannot name a path inside a repository, judged without reading the disk ("" when it can): text,
    with no control character anywhere (after ``::`` too), not empty, not shaped like an option, a pytest argument file
    (``@name``) or a git pathspec, not absolute, never above the folder it starts in."""
    # Pytest's collected ids are opaque evidence, not caller selections. Their
    # parameter text never passes through the caller's closed grammar.
    if what == "test":
        from g6.workforce.truth import _test_selection_error

        if problem := _test_selection_error(value):
            return problem
    if not isinstance(value, str) or _control(value):
        return SAID["outside"].format(what=what, value=shown(value) if isinstance(value, str) else value)
    head = value.partition("::")[0].replace("\\", "/")
    if (not head.strip() or value.startswith(("-", ":", "@")) or head.startswith("/") or re.match(r"[A-Za-z]:", head)
            or ".." in PurePosixPath(head).parts):
        return SAID["outside"].format(what=what, value=shown(value))
    return ""


#: The parts git's own path rule never stages (an empty part is a leading, doubled or trailing slash).
_UNSTAGED_PARTS = frozenset({"", ".", "..", ".git"})
#: What Windows reads as the .git folder, after it drops a name's trailing dots and spaces and its ``:`` stream:
#: ``.git`` and its short name (git's core.protectNTFS rule, on by default everywhere).
_NTFS_GIT = frozenset({".git", "git~1"})


def _index_path(repo: Path, rel: str, linked: dict[Path, bool] | None = None) -> str:
    """``rel``, a path the repository's own index lists, or a refusal (``G6_E_GIT_REPO_INVALID``) when it is one git
    never stages itself: with a control character, a drive, or an empty, ``.``, ``..`` or ``.git`` part (any case, and
    as Windows reads a name: ``.git.``, ``.git ``, ``GIT~1``, ``.git::$INDEX_ALLOCATION``), or beyond a link or junction
    in the working tree (``cfg/config`` when ``cfg`` links to .git). Such an entry is written into the index by hand,
    and would make G6 read, hash or show a file outside the repository or the repository's git config (the fresh
    reviews of the F1-F8 fix pass, finding 1, and of the second fix pass, I2). Names that only look like options
    (``-x``, ``@x``) are git's to stage and stay files. ``linked``: the folders already looked at, kept by a caller
    that checks a whole listing."""
    parts = rel.replace("\\", "/").split("/")
    lower = {part.lower() for part in parts}
    windows = {part.partition(":")[0].rstrip(". ") for part in lower}
    if (not rel or _control(rel) or re.match(r"[A-Za-z]:", rel) or lower & _UNSTAGED_PARTS
            or windows & _NTFS_GIT):
        raise RepoRefused("G6_E_GIT_REPO_INVALID", SAID["index_entry"].format(value=shown_name(rel)))
    linked = {} if linked is None else linked
    disk = _on_disk(rel)[0].replace("\\", "/").split("/")    # each folder looked at where git looks (``_on_disk``)
    for end in range(1, len(parts)):   # git never stages a path beyond a link
        folder = repo.joinpath(*disk[:end])
        if folder not in linked:
            linked[folder] = _linked(folder)
        if linked[folder]:
            raise RepoRefused("G6_E_GIT_REPO_INVALID", SAID["index_entry"].format(value=shown_name(rel)))
    return rel


def checked_repo(path: str | Path) -> Path:
    """The repository's top folder, or a refusal: a full path, a folder, a git work tree, and its top. A network or
    device path is refused on its words, before anything asks the file system about it (``storage._elsewhere``, the
    rule every path entry point applies first): asking Windows about a share opens it over the network. The folder it
    resolves to is held to the same rule."""
    from g6.core.storage import _elsewhere

    if why := _elsewhere(str(path)):
        raise RepoRefused("G6_E_INPUT_VALIDATION", why)
    given = Path(str(path))
    if not given.is_absolute():
        raise RepoRefused("G6_E_INPUT_VALIDATION", SAID["not_absolute"])
    if not given.is_dir():
        raise RepoRefused("G6_E_GIT_REPO_INVALID", SAID["not_a_folder"])
    repo = given.resolve()
    if why := _elsewhere(str(repo)):
        raise RepoRefused("G6_E_INPUT_VALIDATION", why)
    try:
        top = _git(repo, "rev-parse", "--show-toplevel").decode("utf-8", "replace").strip()
    except RepoRefused as refused:
        # git missing, or one G6 cannot run safely (older than 2.31, or a config it cannot read): that reason, never
        # "not a git repository"
        if refused.code == "G6_E_GIT_MISSING_BINARY" or isinstance(refused.__cause__, git_env.UnsafeGitConfig):
            raise
        raise RepoRefused("G6_E_GIT_REPO_INVALID", SAID["not_git"]) from refused
    if Path(top).resolve() != repo:
        raise RepoRefused("G6_E_GIT_REPO_INVALID", SAID["not_top"].format(top=top))
    return repo


def inside(repo: Path, value: str, what: str) -> str:
    """``value`` (a path, or ``file::test``) as it names something inside ``repo``, or a refusal: its shape first
    (``shape_problem``), then where it resolves through links and junctions (``verify.contained``)."""
    problem = shape_problem(value, what)
    if problem:
        raise RepoRefused("G6_E_INPUT_VALIDATION", problem)
    head, sep, rest = value.partition("::")
    head = head.replace("\\", "/")
    if isinstance(verify.contained(repo, head), str):
        raise RepoRefused("G6_E_INPUT_VALIDATION", SAID["outside"].format(what=what, value=shown(value)))
    return head + sep + rest


def is_test_file(rel: str, *, repo: Path | None = None) -> bool:
    """Match pytest's declared python_files, or its declared default patterns."""
    patterns = python_files(repo) if repo is not None else ()
    patterns = patterns or ("test_*.py", "*_test.py")
    return os.path.normcase(rel).endswith(".py") and (any(_python_file(rel, pattern) for pattern in patterns)
        or repo is not None and any(_python_file(rel, path) for path in testpaths(repo) if path.endswith(".py")))


#: Folders whose Python files are the tests' own (``g6.safety_engine.weakening``'s rule), and the files pytest or
#: Python runs before any test.
_TEST_FOLDERS = frozenset({"tests", "test", "testing"})
_START_UP = frozenset({"conftest.py", "sitecustomize.py", "usercustomize.py"})


def is_test_related(rel: str, *, repo: Path | None = None) -> bool:
    """A Python file the tests are made of, by its path alone: a test file by pytest's default names (``test_*.py``,
    ``*_test.py``) or unittest's and Django's (``test*.py``, ``tests.py``), with ``is_test_file``'s case rule;
    ``conftest.py`` or a start-up file; or any Python file under a ``tests``, ``test`` or ``testing`` folder, such as a
    helper the tests check through (review C2). ``test_related`` adds what the repository and the review name."""
    path = PurePosixPath(rel)
    name = os.path.normcase(path.name)
    return name.endswith(".py") and (name.startswith("test") or name.endswith("_test.py")
                                     or path.name.lower() in _START_UP
                                     or any(part.lower() in _TEST_FOLDERS for part in path.parts[:-1])
                                     or repo is not None and _in_testpaths(rel, repo))


def test_related(change: Change, ids: Iterable[str] = ()) -> tuple[str, ...]:
    """The changed files the tests are made of (the owner's ruling on the launch review's C1): ``is_test_related``'s,
    the Python files a test id among ``ids`` names (a stated check's, say, whatever its file is called), and the
    Python files the repository's own ``python_files`` setting names (``python_files``)."""
    ids = list(ids)
    named = {node.partition("::")[0].replace("\\", "/").strip("/") for node in ids}
    patterns = python_files(change.repo, ids)
    return tuple(rel for rel in change.files if is_test_related(rel, repo=change.repo) or rel.endswith(".py") and (
        rel in named or any(_python_file(rel, pattern) for pattern in patterns)))


def _python_file(rel: str, pattern: str) -> bool:
    """Whether pytest's ``python_files`` ``pattern`` names ``rel``: by its name, or, for a pattern with a ``/``, by
    the end of its path (pytest's ``fnmatch_ex``)."""
    pattern = pattern.replace("\\", "/")
    if "/" not in pattern:
        return fnmatch.fnmatch(PurePosixPath(rel).name, pattern)
    return fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(rel, "*/" + pattern.lstrip("/"))


def python_files(repo: Path, ids: Iterable[str] = ()) -> tuple[str, ...]:
    """The repository's own ``python_files`` patterns: from the pytest configuration that applies to ``ids`` (pytest's
    search, as ``_config_args`` follows it: from the folder the tests named share, or the repository's top when none
    is named, up to the top), as that file holds them now; () when none applies, it sets none; an unreadable or invalid config refuses the decision."""
    ids = list(ids)
    folder = repo
    if ids:
        dirs = [path if path.is_dir() else path.parent for path in (repo / node.partition("::")[0] for node in ids)]
        folder = Path(os.path.commonpath([str(path) for path in dirs]))
    while True:
        found = _config_file(folder)
        if found is not None:
            return _python_files_in(found)
        if folder == repo or folder.parent == folder or not folder.is_relative_to(repo):
            return ()
        folder = folder.parent


def testpaths(repo: Path) -> tuple[str, ...]:
    """Declared pytest collection roots, read only from this repository's config."""
    config = _config_file(repo)
    return _pytest_patterns_in(config, "testpaths") if config is not None else ()


def _in_testpaths(rel: str, repo: Path) -> bool:
    """Potential evaluators beneath a declared test root; root '.' adds no filename authority."""
    for value in testpaths(repo):
        pattern = value.replace("\\", "/").removeprefix("./").rstrip("/")
        if pattern and pattern != "." and (fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(rel, pattern + "/*")):
            return True
    return False


def _python_files_in(path: Path) -> tuple[str, ...]:
    return _pytest_patterns_in(path, "python_files")


def _pytest_patterns_in(path: Path, setting: str) -> tuple[str, ...]:
    """A declared pytest field as a TOML list/string or ini list, never inferred from prose."""
    name = path.name.lower()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        if name.endswith(".toml"):
            data = tomllib.loads(text)
            table = data.get("tool", {}).get("pytest", {}) if name == "pyproject.toml" else data.get("pytest", {})
            table = table.get("ini_options", table) if isinstance(table, dict) else {}
            value = table.get(setting) if isinstance(table, dict) else None
        else:
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            parser.read_string(text)
            value = parser.get("tool:pytest" if name == "setup.cfg" else "pytest", setting, fallback=None)
    except (OSError, ValueError, configparser.Error, AttributeError) as exc:
        raise RepoRefused("G6_E_INPUT_VALIDATION", "pytest collection configuration is unreadable or invalid; "
                          "test roles are unknown, so no test-role decision was made") from exc
    if value is None:
        return ()
    if isinstance(value, str):
        return tuple(value.split())
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return tuple(value)
    raise RepoRefused("G6_E_INPUT_VALIDATION", "pytest collection fields must be text or a list of text")


@dataclass(frozen=True)
class Change:
    """The change in a repository against a base, as git reports it (``change``)."""

    repo: Path
    base: str
    base_commit: str
    head: str
    files: tuple[str, ...]
    before: dict[str, str]
    after: dict[str, str]
    sources: tuple[str, ...]
    runner_files: tuple[str, ...]
    #: Test files moved since the base, old path to new (``_moves``): the new file is compared with the old path's
    #: text at the base, not read as one test file deleted and another added (review D3). ``files``, ``before`` and
    #: ``after`` still hold both paths.
    renamed: dict[str, str] = field(default_factory=dict)
    #: The submodule folders git does not look into (``_gitlinks``), so git cannot check their files against the base.
    submodules: tuple[str, ...] = ()
    #: Those whose gitlink entry differs from the base commit's: added, removed, or naming another commit.
    submodule_changes: tuple[str, ...] = ()
    #: The tracked files git's assume-unchanged or skip-worktree mark hides from its own diff that differ from the
    #: base commit's blob (``_held``): changed files like any other, in ``files`` too.
    held: tuple[str, ...] = ()
    #: The files so marked that are not in the working tree (a sparse checkout): G6 cannot compare them with the base
    #: commit, so whether the patch changed them is unknown, never "unchanged".
    unseen: tuple[str, ...] = ()
    #: The changed files that are, or lie below, a link whose target resolves outside the repository
    #: (``links_outside``): G6 never reads one in its own process, as a copy never holds one (review M1). They stay in
    #: ``files``; ``sources``, ``after`` and every text G6 reads leave them out.
    outside_links: tuple[str, ...] = ()


def change(repo: Path, base: str = "HEAD", paths: tuple[str, ...] = (), *,
           read_file: Callable[[Path], str] | None = None) -> Change:
    """The change in ``repo`` against ``base``: changed tracked files (staged or not, and committed since ``base``) and
    untracked ones, within ``paths`` when given; each changed test file's text at the base (absent when it is new) and
    now (absent when it was deleted), both with the line endings ``Path.read_text`` gives; the changed Python files
    that are not tests; the runner files it touches; the test files it moved; and the submodule folders git does not
    look into, with those whose gitlink entry differs from the base commit's (git's own diff skips submodules). A
    repository holding a submodule that was set up is refused (``G6_E_GIT_SUBMODULE_REFUSED``)."""
    if not isinstance(base, str) or not base.strip() or base.startswith("-") or _control(base):
        raise RepoRefused("G6_E_INPUT_VALIDATION", SAID["bad_base"].format(base=base))
    gitlinks = _gitlinks(repo)
    wanted = [inside(repo, path, "paths") for path in paths]
    spec = ["--", *wanted] if paths else []
    try:
        commit = _git(repo, "rev-parse", "--verify", "-q", f"{base}^{{commit}}").decode().strip()
    except RepoRefused as refused:
        if refused.code == "G6_E_GIT_MISSING_BINARY":
            raise
        raise RepoRefused("G6_E_GIT_REPO_INVALID", SAID["bad_base"].format(base=base)) from refused
    head = _git(repo, "rev-parse", "--verify", "-q", "HEAD", ok=(0, 1)).decode().strip()
    held, unseen = _held(repo, commit, spec, set(gitlinks))
    # the review of VS-4, finding 1: the list never comes from the repository's own index or its replace refs
    diffed, others = _private(repo, commit, ("diff", "--name-only", "-z", "--no-renames", "--no-textconv", *spec),
                              ("ls-files", "--others", "--exclude-standard", "-z", *spec))
    files = tuple(sorted((set(_paths(diffed)) | set(_paths(others)) | _tracked_new(repo, commit, spec) | set(held))
                         - set(unseen)))
    tests = [rel for rel in files if is_test_file(rel, repo=repo)]
    before = _texts_listed(repo, commit, tests)
    reader = read_file or (lambda path: path.read_text(encoding="utf-8", errors="replace"))
    outside = tuple(rel for rel in files if links_outside(repo, rel))
    disk = {rel: _disk(repo, rel) for rel in files}    # each read where git looks (``_on_disk``), or never
    after = {rel: reader(disk[rel]) for rel in tests   # a caller's own ``read_file`` judges a link itself
             if (read_file is not None or rel not in outside) and disk[rel] is not None and disk[rel].is_file()}
    sources = tuple(rel for rel in files if rel.endswith(".py") and not is_test_file(rel, repo=repo)
                    and PurePosixPath(rel).name != "conftest.py" and rel not in outside and disk[rel] is not None
                    and disk[rel].is_file())
    runner = tuple(rel for rel in files if PurePosixPath(rel).name.lower() in RUNNER_FILES or rel.endswith(".pth"))
    gone, new = [rel for rel in before if rel not in after], [rel for rel in after if rel not in before]
    moved = _moves(repo, commit, gone, new, before, after) if gone and new else {}
    then, now = (_gitlink_entries(_git(repo, "ls-tree", "-r", "-z", commit), 2),
                 _gitlink_entries(_git(repo, "ls-files", "--stage", "-z"), 1))

    def ours(rel: str) -> bool:   # within ``paths``, or ``paths`` within it
        return not paths or any(rel == path or rel.startswith(path.rstrip("/") + "/") or path.startswith(rel + "/")
                                for path in wanted)

    links = tuple(rel for rel in sorted(set(gitlinks) | set(then) | set(now)) if ours(rel))
    return Change(repo, base, commit, head, files, before, after, sources, runner, moved,
                  submodules=tuple(rel for rel in links if rel in gitlinks),
                  submodule_changes=tuple(rel for rel in links if then.get(rel) != now.get(rel)),
                  held=tuple(sorted(held)), unseen=unseen, outside_links=outside)


def links_outside(repo: Path, rel: str) -> bool:
    """Whether ``rel``, or a folder on its way, is a link or junction and the path resolves outside ``repo`` (or
    cannot be resolved): the rule copies follow (a link is kept only when it resolves inside), so G6 never reads such
    a file in its own process either (review M1). Each folder is looked at where git looks (``_on_disk``), and inside is
    ``_within``'s, the one containment rule (repair 3, item 3)."""
    on_disk = _on_disk(rel)[0]
    parts = PurePosixPath(on_disk).parts
    if not any(_linked(repo.joinpath(*parts[:end])) for end in range(1, len(parts) + 1)):
        return False
    try:
        return not _within(repo.resolve(), (repo / on_disk).resolve())
    except (OSError, RuntimeError):
        return True


def _held(repo: Path, commit: str, spec: list[str], gitlinks: set[str]) -> tuple[set[str], tuple[str, ...]]:
    """The tracked files git's assume-unchanged or skip-worktree mark (``ls-files -v``: a lowercase tag, or "S") hides
    from its own diff, compared by content with ``commit``'s blob as every other tracked file is (review C2): those
    that differ, or that ``commit`` does not hold, or that are a link; and, apart, those not in the working tree (a
    sparse checkout), which cannot be compared. Change detection never depends on git's index flags."""
    linked: dict[Path, bool] = {}
    marked = [_index_path(repo, rel, linked) for tag, rel in _tagged(_git(repo, "ls-files", "-v", "-z", *spec))
              if (tag[:1].islower() or tag[:1] == "S") and rel not in gitlinks]
    if not marked:
        return set(), ()
    unseen = tuple(sorted(rel for rel in marked if not os.path.lexists(repo / _on_disk(rel)[0])))
    present = [rel for rel in marked if rel not in unseen]
    then = texts_at(repo, commit, present, limit=None)
    changed = set()
    for rel in present:   # a link is changed, and never read (review M1); one G6 cannot open by its name is changed
        path = _disk(repo, rel)
        if (then.get(rel) is None or path is None or links_outside(repo, rel) or _linked(path) or not path.is_file()
                or _text(path.read_bytes()) != then[rel]):
            changed.add(rel)
    return changed, unseen


def _moves(repo: Path, commit: str, gone: list[str], new: list[str], before: dict[str, str],
           after: dict[str, str]) -> dict[str, str]:
    """Test files moved since the base, old path to new: as git pairs them (``-M``: a move git can see, such as
    ``git mv``, with the text unchanged or mostly so), then a test file deleted whose text, unchanged, is now at a new
    untracked path (a move on the disk alone, which git's diff cannot see)."""
    named = [_raw(rel) for rel in (*gone, *new) if _carried(_raw(rel))]   # one git cannot be given pairs by its text below
    tokens = _paths(_git(repo, "diff", "-M", "--name-status", "-z", "--no-textconv", commit, "--", *named)) if named else []
    found: dict[str, str] = {}
    index = 0
    while index < len(tokens):
        if tokens[index].startswith("R") and index + 2 < len(tokens):
            old, now = tokens[index + 1], tokens[index + 2]
            if old in gone and now in new:
                found[old] = now
            index += 3
        else:
            index += 2
    for old in (old for old in gone if old not in found):
        twin = next((now for now in new if now not in found.values() and after[now] == before[old]), None)
        if twin is not None:
            found[old] = twin
    return found


def related_texts(change: Change, related: Iterable[str] | None = None) -> tuple[dict[str, str], dict[str, str]]:
    """Every test-related file the change touches (``related``, by default ``is_test_related``'s; patch review gives
    ``test_related``'s), as ``change`` reads its test files: its text at the base commit (absent when it is new) and
    now (absent when it was deleted), with the line endings ``Path.read_text`` gives. A file moved since the base
    (``_moves``) is keyed by its new path on both sides, so it is compared with its old text, not read as one file
    deleted and another added."""
    wanted = None if related is None else set(related)
    related = [rel for rel in change.files if (is_test_related(rel) if wanted is None else rel in wanted)]
    if not related:
        return {}, {}
    before = _texts_listed(change.repo, change.base_commit, related)
    disk = {rel: _disk(change.repo, rel) for rel in related}   # each read where git looks (``_on_disk``), or never
    after = {rel: disk[rel].read_text(encoding="utf-8", errors="replace") for rel in related
             if rel not in change.outside_links and disk[rel] is not None and disk[rel].is_file()}
    gone, new = [rel for rel in before if rel not in after], [rel for rel in after if rel not in before]
    moved = _moves(change.repo, change.base_commit, gone, new, before, after) if gone and new else {}
    return {moved.get(rel, rel): text for rel, text in before.items()}, after


_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)


def changed_lines(change: Change, rel: str) -> set[int]:
    """The lines of source file ``rel`` (as it is now) that the change added or rewrote; every line of a file new since
    the base. Empty for a file the change did not touch, or touched only by deleting lines. The text compared is the
    file's own, never a ``textconv`` filter's (review M7)."""
    if rel not in change.sources:
        return set()
    [diffed] = _private(change.repo, change.base_commit,   # never the repository's index (the review of VS-4)
                        ("diff", "-U0", "--no-color", "--no-ext-diff", "--no-textconv", "--", _raw(rel)))
    text = diffed.decode("utf-8", "replace")
    if not text.strip():  # untracked: new since the base
        path = _disk(change.repo, rel)     # a source is one G6 could open by its name (``change``)
        return set(range(1, len(path.read_text(encoding="utf-8", errors="replace").splitlines()) + 1)) if path else set()
    found: set[int] = set()
    for start, count in _HUNK.findall(text):
        found.update(range(int(start), int(start) + (int(count) if count != "" else 1)))
    return found


class TestSelection(list[str]):
    """A list-compatible selection; the second derive_tests result remains an integer for old callers.

    All reasons, ceiling omissions, completion state and unread-file notes stay attached to the list.
    """

    def __init__(self, reasons: dict[str, list[dict]], limit: int):
        ordered = list(reasons)
        super().__init__(ordered[:max(0, limit)])
        self.reasons = reasons
        self.unreached = ordered[max(0, limit):]
        self.limit = max(0, limit)


def derive_tests(change: Change, limit: int = MAX_DERIVED, *,
                 read_file: Callable[[Path], str] | None = None,
                 roots: tuple[str, ...] = (), time_up: Callable[[], bool] | None = None) -> tuple[list[str], int]:
    """Changed tests, import closure by distance, then stem matches, each present and git-visible.

    ``limit`` is a high safety ceiling; time, not file count, budgets execution. The list
    carries ``reasons`` and ``unreached`` names while the legacy (list, int) return is kept.
    ``completed`` is false after a clock interruption; no partial selection is returned.
    ``not_read`` names size, OS read, decoding and parse omissions; other reader refusals still propagate.
    """
    completed = not (time_up and time_up())
    known = ((_paths(_git(change.repo, "ls-files", "-z"))
              + _paths(_git(change.repo, "ls-files", "--others", "--exclude-standard", "-z"))) if completed else [])
    safe = {}
    not_read = {}
    for rel in sorted(set(known) | set(change.files)) if completed else ():
        if time_up and time_up():
            completed = False
            break
        if not (rel.endswith(".py") or is_test_file(rel)):
            continue
        try:
            path = _disk(change.repo, rel)
            if path is not None and path.is_file() and not links_outside(change.repo, rel):
                safe[rel] = path
        except OSError as exc:
            not_read[rel] = f"could not read ({type(exc).__name__})"
    # Reuse the admitted disk paths for metadata and the caller's one read of each file.
    reasons = (verify.test_selection(change.repo, list(change.files), candidates=list(safe), roots=roots,
                                     read_file=read_file, time_up=time_up, not_read=not_read, candidate_paths=safe)
               if completed else None)
    completed = reasons is not None
    if not completed:
        reasons = {}
        not_read = {}
    selected = TestSelection({rel: why for rel, why in reasons.items() if rel in safe}, limit)
    selected.completed = completed
    selected.not_read = not_read
    return selected, len(selected.unreached)


def selection_notes(tests: list[str]) -> list[str]:
    """Every ceiling omission by name; also declare the static resolver's blind spots."""
    return ["Selection uses static Python imports and stem matches; dynamic imports, plugins and importlib are "
            "not seen. Only files named test_*.py are selected; pytest's other default name, *_test.py, is not. "
            f"Safety ceiling: {getattr(tests, 'limit', MAX_DERIVED)} files, to bound process overhead.",
            *(f"{shown(rel)}: not run (safety ceiling {tests.limit} files; bounds execution overhead)"
                          for rel in getattr(tests, "unreached", ())),
            *(f"{shown(rel)}: {why}" for rel, why in getattr(tests, "not_read", {}).items())]


def selection_rule(tests: list[str], rel: str) -> str:
    """Compact readable reasons for one file, including import path length."""
    return ", ".join(item["rule"] + (f" distance {item['distance']}" if item["rule"] == "imports" else "")
                     for item in getattr(tests, "reasons", {}).get(rel, [{"rule": "named"}]))


def changed_loaded(sources: tuple[str, ...] | list[str], ran: dict) -> list[str] | None:
    """Changed source paths loaded inside this run, or None without complete inside telemetry.

    A session-end module inventory observes imports, not line coverage or child processes.
    """
    report = read_report(ran)
    inside = report.data.get("loaded_inside")
    if not report.valid or report.data.get("loaded_complete") is not True or not isinstance(inside, Mapping):
        return None
    loaded = {os.path.normcase(path) for path in inside.values() if isinstance(path, str)}
    return sorted(rel for rel in sources if os.path.normcase(_in(rel)) in loaded)


def changed_modules(change: Change) -> tuple[str, ...]:
    """Audit production changes when present; test-only changes audit the edited tests.

    Loading an edited test itself must not hide its failure to import changed production code.
    """
    sources = getattr(change, "sources", None)
    if sources is None:   # no authoritative source inventory: nothing can be attributed to the change
        return ()
    return sources or tuple(change.after)


def tests_change(change: Change, ran: dict) -> bool:
    """Whether authoritative test execution observed a changed module."""
    sources = changed_modules(change)
    return bool(changed_loaded(sources, ran)) and established(ran, sources=sources).of() in RAN


def run_selection(change: Change, tests: list[str], *, deadline: float, execute: Callable) -> Iterable[tuple[str, dict]]:
    """Run one file at a time in selection order, sharing the caller's existing deadline.

    Individual processes let loading evidence belong to one selected file. Every unrun
    file yields a named diagnostic, even after the budget expires.
    """
    for rel in tests:
        remaining = deadline - time.monotonic()
        ran = (_not_run_report("time budget") if remaining < 1 else
               execute([rel], timeout_s=max(1, min(MAX_TIMEOUT_S, int(remaining)))))
        yield rel, ran


class SelectionAudit(list[str]):
    """The selection audit's lines, a list of text as before; ``kinds`` names each line's kind in the same order
    (0.5.0): ``not_loaded``, ``loading_unknown`` or ``no_result``, so a reader chooses lines by kind, never by words."""

    def __init__(self, lines: list[tuple[str, str]]):
        super().__init__(line for _, line in lines)
        self.kinds = [kind for kind, _ in lines]


def selection_audit(change: Change, runs: Mapping[str, dict]) -> SelectionAudit:
    """Named omissions and no-load results; none of these files counts as testing the change."""
    reports = {rel: read_report(value) for rel, value in runs.items()}
    loaded = {rel: changed_loaded(changed_modules(change), value) for rel, value in runs.items()}
    # Collection failures were attempted; their base comparisons decide regression, not the omission audit.
    attempted = {*RAN, "collection_error"}
    missing = [rel for rel, report in reports.items() if report.verdict in attempted and loaded[rel] == []]
    unknown = [rel for rel, report in reports.items() if report.verdict in attempted and loaded[rel] is None]
    return SelectionAudit(([("not_loaded", f"{len(missing)} selected files did not load the changed code: "
                             + ", ".join(shown(rel) for rel in missing))] if missing else [])
                          + [("loading_unknown", f"{shown(rel)}: changed-code loading unknown; not counted")
                             for rel in unknown] + [
        ("no_result", f"{shown(rel)}: unfinished; no result (time budget)" if report.verdict == "timed_out"
         and report.started else
         f"{shown(rel)}: not run ({'time budget' if report.verdict == 'timed_out' else report.said or report.verdict})")
        for rel, report in reports.items() if report.verdict not in attempted])


#: The most of one untracked file ``diff_text`` reads.
DIFF_FILE_CHARS = 200_000


def _at_newlines(text: str) -> list[str]:
    """``text``'s lines, cut at newlines and nowhere else, as git cuts a tracked file's. ``str.splitlines`` also cuts at
    characters Python ends no line at, such as a form feed or U+2028, so a comment would read as code, and two files that run
    differently as one patch. On text with none of those characters, the two give the same lines."""
    lines = text.split("\n")
    return lines[:-1] if not lines[-1] else lines


#: A byte that is not UTF-8, as ``_decoded`` first reads it.
_NOT_UTF8 = re.compile("[\udc80-\udcff]")
#: A file's mode in git, and the mode git gives one a side does not hold.
LINK_MODE, NO_MODE = "120000", "000000"


def _decoded(raw: bytes) -> str:
    """``raw`` as text, as read: each byte that is not UTF-8 one U+FFFD of its own, and every line ending as it stands."""
    return _NOT_UTF8.sub("�", raw.decode("utf-8", "surrogateescape"))


def _normal(text: str) -> str:
    """``text`` with the line endings ``Path.read_text`` gives (``_text``): each CRLF, and each CR alone, one newline."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _cut_lines(text: str, limit: int) -> str:
    """``text`` cut to its first ``limit`` characters, each line then ending in a newline: a new file as the patch shows it."""
    return "".join(f"{line}\n" for line in _at_newlines(text[:limit]))


@dataclass(frozen=True)
class FileRead:
    """One file a patch holds, as ``diff_read`` found it: its path; its text now as read (``_decoded``: no line ending changed
    and nothing cut; None where the file is gone); ``digest``, the SHA-256 of its bytes, or of the path a link names, where
    the text the patch shows of it is not that (``""`` where it is; ``now_line`` names it, a new link's always); whether it
    is new since the base, which then holds no text of it;
    whether G6 left it unread, as it leads out of the repository, and G6 never reads such a file in its own process (review
    M1); how much of its text the patch shows, with the line endings ``_normal`` gives (``limit``; None: all of it); its
    mode at the base and now, as git's listing gives them (``""`` where it gives none); ``base``, the object name of its
    blob at the base, as git's listing gives it (``""`` where the base holds none); ``old``, that blob's bytes as this
    same read read them by that name (None where the base holds none or G6 left the file unread; the refusal itself where
    git would not give them, so a copy made from this read refuses too and never shows a base it could not read); and
    ``refusal``, where git lists the file as there and G6 cannot open it by the name git gives it, the refusal a copy made
    from this read raises, so it is never shown as gone (review-maskfu2, finding 3)."""

    rel: str
    new: str | None
    digest: str = ""
    added: bool = False
    unread: bool = False
    limit: int | None = None
    modes: tuple[str, str] = ("", "")
    base: str = ""
    old: bytes | RepoRefused | None = None
    refusal: RepoRefused | None = None


@dataclass(frozen=True)
class DiffRead:
    """One read of a patch. ``text`` is what the patch is known by (``diff_text``), and ``files`` is each file it holds, as
    that same read found it, so what a reader is shown of the patch can be made from the files themselves, the bytes
    ``text`` names, with no second read that could differ from the first."""

    text: str
    files: tuple[FileRead, ...]


def _part(raw: bytes, shown: str) -> str:
    """The SHA-256 of ``raw`` where ``shown``, the text the patch gives of it, is not ``raw`` byte for byte, else ``""``."""
    return "" if shown.encode("utf-8") == raw else hashlib.sha256(raw).hexdigest()


def _part_line(what: str, digest: str) -> str:
    """The line that says ``what`` shows here only in part and names the ``digest`` of its bytes (``_part``), else ``""``."""
    return f"\\ G6: {what} shows here only in part; its bytes have SHA-256 {digest}\n" if digest else ""


def _bytes_line(raw: bytes, shown: str, what: str) -> str:
    """A line for the reader where ``shown``, the text the patch gives of ``raw``, is not ``raw`` byte for byte, naming the
    digest of its bytes, else ``""``. The text leaves out bytes that are not UTF-8 (all read as one mark), line endings and a
    last newline (as ``_text`` reads them) and anything past ``DIFF_FILE_CHARS``, so without this line two files that run
    differently would read as one patch, and the patch's text is what a review of it is held to. With it, two patches with one
    text hold the same bytes. The line starts as git's "\\ No newline at end of file" does, so no reader takes it for code."""
    return _part_line(what, _part(raw, shown))


#: Why a file git lists as there is not read (``diff_read``'s ``found``): its name is one git reads, on Windows, as another
#: file, by git's own fallback for bytes that are not UTF-8, which G6 does not copy; or nothing is at its name.
CANNOT_OPEN = "is listed by git under bytes git reads here as another file's name, which G6 cannot open"
NOT_THERE = "is listed by git as there, and G6 finds no file at that name to read"
#: Why a thing git lists as there that is no file is not read: a folder git lists whole and never looks into (it holds a
#: repository of its own, or a ``.git`` file), a submodule's folder, a pipe. What it holds is in no patch, so it is named
#: and the copy refuses, as for ``NOT_THERE``: it is never shown as nothing (review revmaskfu2a, finding 1).
NOT_A_FILE = ("is listed by git as there and is not a file (a folder git lists whole and does not look into, or a thing of "
              "another kind), so what it holds is not in this patch")
#: Why a patch whose listing holds such a name is not read at all (``diff_read``, by ``_as_named``): as there (untracked,
#: added or changed), an open of the name reaches another file or a device, and never what is stored under it; as
#: removed, something is stored under the name itself (``_stored``), which git, looking through the same rewriting, did
#: not see (review revmaskfu2a, finding 2).
READ_AS_ANOTHER = "is listed by git under a name Windows reads as another's, which G6 does not open, so the patch is not read"


def _link_line(name: str, digest: str) -> str:
    """The line naming the ``digest`` of the path the link ``name`` names as it stands."""
    return f"\\ G6: the link {name} as it stands names a path with SHA-256 {digest}\n"


def now_line(one: FileRead, name: str) -> str:
    """The line ``one`` is followed by: the digest of its bytes as they stand where the text shown of them is not them, and a
    new link's path, always (``one.digest``), with ``name`` its name as shown. One rule for what the patch is known by
    (``diff_read``: ``name`` as ``shown_name`` gives it) and for what the reviewer is shown (the copy: ``name`` as sent)."""
    return _link_line(name, one.digest) if one.added and one.modes[1] == LINK_MODE else _part_line(name, one.digest)


def name_line(rel: str) -> str:
    """The line naming the bytes of a name ``shown_name`` quotes, else ``""``. No text G6 writes holds it any more, as the
    quoting itself names each byte; it is kept for callers of this module outside those texts."""
    shown = shown_name(rel)
    return _bytes_line(rel.encode("utf-8", "surrogateescape"), shown, f"the name {shown}")


#: The diff ``diff_read`` asks git for: its listing of the tracked files that changed, one record each (``--raw -z``, so a
#: name is never quoted, and ``--no-abbrev``, so each object name is whole), then the patch itself, in one run over one read
#: of each file. ``--text``: an attribute never hides a file's lines; with ``--no-renames`` a moved file is a file gone and a
#: file added; and the sides are ``a/`` and ``b/`` whatever the repository's ``diff.noprefix`` or ``diff.mnemonicPrefix``
#: says, so each header is the one ``_named_patch`` checks against the listing.
_DIFF = ("diff", "--patch-with-raw", "-z", "--no-abbrev", "--no-renames", "--no-color", "--no-ext-diff", "--no-textconv",
         "--text", "--src-prefix=a/", "--dst-prefix=b/")
#: git's own listing of the tracked files it cannot see, read with the private index ``_DIFF`` runs with: ``--deleted``
#: names each one git's ``lstat`` fails on (a file gone, or a path git cannot use here, such as one too long for it), and
#: ``--stage -t`` marks it ``R`` after its ``H`` record, with its mode, so a gitlink, which ``_DIFF`` never enters, is told
#: apart. git's diff skips such a file, says so on its error output alone and ends well (``_left_none_out``).
_UNSEEN = ("ls-files", "--deleted", "--stage", "-t", "-z")
#: What a record of ``_DIFF`` may hold, by git's documented raw format: a mode git writes, and, with ``--no-renames``, an
#: added, deleted, modified or retyped file. Anything else (an unmerged file, a status git reserves) refuses the read.
_RAW_MODES = frozenset({NO_MODE, "100644", "100755", LINK_MODE, "160000"})
_RAW_STATUSES = frozenset("ADMT")


def _listing(output: bytes, length: int = 40) -> tuple[list[tuple[str, str, str, str]], bytes]:
    """The records ``_DIFF`` gives first, each (path, mode at the base, mode now, object name at the base, ``""`` where the
    base holds none), and the patch after them, one NUL past the last record. Each record is read by git's own format: a
    colon, two modes of ``_RAW_MODES``, two object names of ``length`` hexadecimal digits (the repository's hash, which
    ``diff_read`` takes from its base commit; SHA-1's where none is given), a status of
    ``_RAW_STATUSES``, then a path that is not empty. A record of any other shape refuses the read, as G6 would not know
    what the patch holds; so does a patch whose files git did not list."""
    found, at, hexes = [], 0, re.compile(rf"[0-9a-f]{{{length}}}")
    try:
        while output.startswith(b":", at):
            meta = output.index(b"\0", at)
            end = output.index(b"\0", meta + 1)
            fields = output[at + 1:meta].decode("ascii").split(" ")
            if len(fields) != 5:
                raise ValueError(f"a record of {len(fields)} fields")
            old, now, before, _, status = fields
            path = GitName(output[meta + 1:end])    # the name, of git's own bytes: never read out of text
            if old not in _RAW_MODES or now not in _RAW_MODES:
                raise ValueError(f"a mode git does not write ({old} {now})")
            if not all(hexes.fullmatch(name) for name in fields[2:4]):
                raise ValueError("an object name that is not the repository's")
            if status not in _RAW_STATUSES:
                raise ValueError(f"a status this read cannot hold ({status})")
            if not path:
                raise ValueError("a record with no path")
            found.append((path, old, now, "" if old == NO_MODE else before))
            at = end + 1
    except (ValueError, UnicodeDecodeError) as exc:
        raise RepoRefused("G6_E_GIT_COMMAND_FAILED", f"git diff gave a listing G6 cannot read ({exc})"[:200]) from exc
    if found and not output.startswith(b"\0", at):    # each record is exactly one path; then one NUL ends the listing
        raise RepoRefused("G6_E_GIT_COMMAND_FAILED", "git diff gave a listing G6 cannot read (a record with more than one path)")
    patch = output[at + 1:] if found else output[at:]
    if patch and (not found or not patch.startswith(b"diff --git ")):    # a patch its listing does not account for
        raise RepoRefused("G6_E_GIT_COMMAND_FAILED", "git diff gave a patch that its listing does not account for")
    return found, patch


#: The bytes git's C-style quoting (``quote_c_style``) writes by a letter.
_GIT_NAMED = {7: b"\\a", 8: b"\\b", 9: b"\\t", 10: b"\\n", 11: b"\\v", 12: b"\\f", 13: b"\\r", 34: b'\\"', 92: b"\\\\"}


def _git_quoted(raw: bytes) -> bytes:
    """``raw``, a path with its ``a/`` or ``b/``, as git's patch writes it with ``core.quotePath`` off: bare, unless it holds
    a byte below a space, a quote, a backslash or DEL; then in double quotes, each such byte escaped (by a letter where git's
    table has one, else in octal) and every other byte, those from 0x80 too, as it is. What ``_named_patch`` checks git's own
    headers against, so a header is the listed file's or the read refuses; never what a reader is shown (``shown_name``)."""
    if not any(byte < 0x20 or byte in (0x22, 0x5C, 0x7F) for byte in raw):
        return raw
    return b'"' + b"".join(_GIT_NAMED.get(byte) or (b"\\%03o" % byte if byte < 0x20 or byte == 0x7F else bytes([byte]))
                           for byte in raw) + b'"'


#: The lines git writes between a file's ``diff --git`` line and its ``---`` line, with ``--no-renames`` and ``--text``.
_EXTENDED = (b"old mode ", b"new mode ", b"deleted file mode ", b"new file mode ", b"index ")


def _named_patch(records: list[tuple[str, str, str, str]], patch: bytes) -> str:
    """git's patch (``_DIFF``) as what the patch is known by: each line as git wrote it, decoded as read (the line naming the
    patch's bytes covers what decoding leaves out), but each header git writes for a file its listing names, which names
    that file from the listing's own bytes through the one rule (``shown_name``), the rule the copy names it by
    (review-maskfu2, finding 1). A header is the file's only where it is, byte for byte, the one git's quoting writes for the
    listed name (``_git_quoted``; its ``---`` and ``+++`` lines next, with git's tab after a name holding a space). A line of
    any other shape is left as it was read, as before: no git writes it for a listed file, and the copy is made from the
    files, never from this text. The headers are lines no hunk holds (each of a hunk's lines starts with its mark), and the
    lines are cut at newlines alone."""
    heads = {b"diff --git " + _git_quoted(b"a/" + raw) + b" " + _git_quoted(b"b/" + raw): (rel, raw)
             for rel, raw in ((rel, rel.encode("utf-8", "surrogateescape")) for rel, *_ in records)}
    lines, out, at = patch.split(b"\n"), [], 0
    while at < len(lines):
        if lines[at] not in heads:
            out.append(lines[at].decode("utf-8", "replace"))
            at += 1
            continue
        rel, raw = heads[lines[at]]
        out.append(f"diff --git {shown_name(rel, 'a/')} {shown_name(rel, 'b/')}")
        at += 1
        while at < len(lines) and lines[at].startswith(_EXTENDED):
            out.append(lines[at].decode("utf-8", "replace"))
            at += 1
        for mark, prefix in ((b"--- ", "a/"), (b"+++ ", "b/")):
            side = _git_quoted(prefix.encode() + raw)
            if at < len(lines) and lines[at] == mark + side + (b"\t" if b" " in side else b""):
                out.append(f"{mark.decode()}{shown_name(rel, prefix)}")
            elif at < len(lines) and lines[at] == mark + b"/dev/null":
                out.append(f"{mark.decode()}/dev/null")
            else:
                break
            at += 1
    return "\n".join(out)


def _left_none_out(diffed: bytes, unseen: bytes, length: int) -> None:
    """A refusal (``G6_E_GIT_COMMAND_FAILED``) where git's diff (``diffed``, ``_DIFF``'s output) left out a tracked file git
    cannot see. ``unseen`` is ``_UNSEEN``'s records, git's ``ls-files -t --stage`` form (``H`` for each entry, then ``R``
    for each one git's ``lstat`` fails on); each file it marks ``R``, but a gitlink (``_DIFF`` enters none), must be in the
    diff's listing (a file gone is, as removed). A record of any other shape refuses too: what git said is not known."""
    listed = {path for path, *_ in _listing(diffed, length)[0]}
    left = []
    for record in unseen.split(b"\0"):
        if not record:
            continue
        found = re.fullmatch(rb"([HR]) ([0-7]{6}) [0-9a-f]+ [0-3]\t(.+)", record, re.S)
        if found is None:
            raise RepoRefused("G6_E_GIT_COMMAND_FAILED", "git ls-files gave a listing G6 cannot read")
        rel = GitName(found[3])
        if found[1] == b"R" and found[2] != b"160000" and rel not in listed:
            left.append(rel)
    if left:
        named = ", ".join(shown_name(rel) for rel in left[:3]) + (" and more" if len(left) > 3 else "")
        raise RepoRefused("G6_E_GIT_COMMAND_FAILED", (f"git could not read {named}, so its diff leaves them out (a path too "
                                                      "long for git here, or one it may not enter)")[:200])

def blob_bytes(repo: Path, name: str, *, timeout_s: float = GIT_TIMEOUT_S) -> bytes:
    """The bytes of the blob git names ``name``, read by git from its own store by that name (``cat-file``): no path is
    looked up and no link followed, so a name git listed is read as git keeps it. A reader is shown them through
    ``_decoded``, the one decoder."""
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", name):
        raise RepoRefused("G6_E_GIT_COMMAND_FAILED", "an object name that is not git's")
    return _git(repo, "cat-file", "blob", name, timeout_s=timeout_s)


def _where(fd: int) -> Path:
    """Where the file G6 holds open as ``fd`` is, as the operating system says of the open file itself, not of a path. On
    Windows that is its final path exactly as the system gives it, in the extended form (``\\\\?\\``), which Win32 reads
    literally: a lookup made by it is never normalised (a trailing dot or space dropped, a device name read as the device), so
    it names the folder held and no other (review-maskfu3, finding 1)."""
    if os.name == "nt":
        import ctypes
        import msvcrt

        buffer = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetFinalPathNameByHandleW(ctypes.c_void_p(msvcrt.get_osfhandle(fd)), buffer, 32768, 0)
        if not 0 < size < 32768:
            raise OSError("the system could not say where an open file is")
        return Path(buffer.value)
    if os.path.isdir("/proc/self/fd"):
        return Path(os.readlink(f"/proc/self/fd/{fd}"))
    import fcntl

    return Path(fcntl.fcntl(fd, 50, b"\0" * 1024).split(b"\0", 1)[0].decode("utf-8", "surrogateescape"))  # F_GETPATH


_LONG, _LONG_UNC = "\\\\?\\", "\\\\?\\UNC\\"   # the prefixes of the extended form


def _extended(path: Path) -> Path:
    """``path``, a full path, in the form ``_where`` gives one: on Windows the extended form, ``\\\\?\\`` before a drive and
    ``\\\\?\\UNC\\`` before a share (as it stands where it has it already); elsewhere ``path`` itself. The characters of each
    part are kept as they are, so a path and its extended form name the same parts."""
    if os.name != "nt":
        return path
    text = str(path)
    if text.startswith(_LONG):
        return path
    return Path(_LONG_UNC + text[2:] if text.startswith("\\\\") else _LONG + text)


def _within(root: Path, where: Path) -> bool:
    """Whether ``where``, a path the system gave for what G6 looked at or holds, lies in ``root``, the repository's top as the
    system gives it: both in the one form a held file's final path has (``_extended``), part by part, each as the system
    writes it, with no case folded. The system writes a folder's name as it is stored, so one folder is always one text and
    two folders two, under a folder whose names may differ by case alone (a case-sensitive NTFS folder) as under any other.
    ``PurePath.is_relative_to`` folds case on Windows, which let a sibling ``Repo`` pass as inside ``repo`` (review-maskfu2,
    finding 4)."""
    root, where = _extended(root), _extended(where)
    return where.parts[:len(root.parts)] == root.parts


#: A made-up folder on a drive, below which ``_as_named`` asks Windows how it reads a name: no disk is looked at.
_BELOW = "C:\\g6\\"


def _as_named(name: str) -> bool:
    """Whether Windows, given ``name`` (a path of a tree as ``_on_disk`` decodes it, its parts joined by ``/``) below a
    folder, opens what is stored under that name. Win32 rewrites a path before it opens it: it drops the dots and spaces a
    path ends in and the one dot a folder's name ends in, and reads ``nul`` (older versions: every device's name, with an
    extension too) as the device. So a file stored as ``x.py.`` or ``nul`` (made by its literal name, or by another
    system) is listed by git, and a plain open of the listed name reaches ``x.py``, or the device (review-maskfu4, findings
    1 and 2). The question is put to Windows itself (``GetFullPathNameW``, the rewriting every such open makes; Microsoft's
    "File path formats on Windows systems", under path normalization), never to a list kept here, as what it rewrites
    differs between its versions: the name stands below a made-up folder, each part as it is, and is read as itself where
    the rewriting gives that path back (its length counted as Windows counts it, in UTF-16 units, and a buffer it calls
    too small given again at the size it asks for). Where Windows cannot say, it is not. A name Windows cannot store at all (a control
    character, ``< > " | ? *``) is not rewritten: opening it fails, and the caller's own refusal covers it. Elsewhere a
    name is its bytes (True). A limit: a short (8.3) name the volume made for another file is not rewritten either, so a
    listed name that is another file's short name is read as that file."""
    if os.name != "nt":
        return True
    import ctypes

    given = _BELOW + name.replace("/", "\\")
    size = len(given) + sum(ord(char) > 0xFFFF for char in given) + 2      # in UTF-16 units, as Windows counts them
    for _ in range(3):
        buffer = ctypes.create_unicode_buffer(size)
        wrote = ctypes.windll.kernel32.GetFullPathNameW(given, size, buffer, None)
        if wrote < size:      # it fitted (0: Windows could not say)
            return wrote > 0 and buffer.value == given
        size = wrote + 1      # too small: Windows gave the size it needs, which is a question to ask again, never an answer
    return False


def _stored(root: Path, name: str) -> bool:
    """Whether anything is stored in ``root`` under ``name`` itself, a name Windows reads as another's (``_as_named``): looked
    up, never opened, by the literal (extended) form of the path, in which Win32 rewrites nothing, each part as it is.
    False only where Windows says nothing is there; where it cannot say, something may be (True). It is asked of a name
    git lists as removed: git looked for it through the rewriting, so its word says nothing of what is stored under the
    name (review revmaskfu2a, finding 2)."""
    try:
        os.lstat(str(_extended(root)) + "\\" + name.replace("/", "\\"))
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True
    return True


def _on_disk(rel: str) -> tuple[str, bool]:
    """The name the system is given for a path git gave (``rel``, git's bytes as ``_listing`` and ``_paths`` read them),
    and whether it names the file git means: git's bytes read back as git encodes a name where it runs (review-maskfu2,
    finding 3). git for Windows writes a file's UTF-16 name as UTF-8 with a lone surrogate kept as its three bytes, so
    those bytes read back that way are the file's name. Bytes that do not read back so name, for git there, another file
    (its own fallback for them, which G6 does not copy): G6 may look at the folders on the way (``exact`` False, ``rel`` as
    given) but never opens such a file. Nor one whose name Windows reads as another's (``_as_named``; review-maskfu4):
    what is stored under it is not what an open of it reaches. Elsewhere a name is its bytes, as the system takes them
    (``os.fsdecode``)."""
    raw = _raw(rel)
    if os.name != "nt":
        return os.fsdecode(raw), True
    try:
        name = raw.decode("utf-8", "surrogatepass")
    except UnicodeDecodeError:
        return str.__str__(rel), False
    return name, _as_named(name)


def _disk(repo: Path, rel: str) -> Path | None:
    """``rel`` in ``repo`` as the system is given it (``_on_disk``), or None where those bytes name, for git there, another
    file, or Windows reads the name as another's, which G6 never opens: every path G6 opens or reads for a name git gave
    is made here (repair 3, item 3)."""
    on_disk, exact = _on_disk(rel)
    return repo / on_disk if exact else None


def _in(rel: str) -> str:
    """The name the system is given for a path of a tree: a name git listed (``GitName``) as ``_on_disk`` gives it, a
    path the scan, a caller or a model gave as it is."""
    return _on_disk(rel)[0] if isinstance(rel, GitName) else rel


def _recorded(rel: str) -> str:
    """A name git listed, as a run's report holds it: git's text, a plain ``str`` of the same value, as every persisted
    field is kept. The report's reader takes exact text only (``_report_type``), so a ``GitName`` left in a report made
    the whole report unreadable, and a receipt for it unwritable."""
    return str.__str__(rel)


def _raw(rel: str) -> bytes:
    """The bytes git is given for a name: a ``GitName``'s own (``GitName.raw``), or a path held as text (a caller's, or a
    name a test made) as the listing's reader would have read it from those bytes."""
    return rel.raw if isinstance(rel, GitName) else rel.encode("utf-8", "surrogateescape")


def _listed_at(repo: Path, commit: str, rels: Iterable[str], *, timeout_s: float = GIT_TIMEOUT_S) -> dict[str, tuple]:
    """Each of ``rels`` ``commit`` holds, name to (mode, kind, object name, size) as ``ls-tree -r -l`` gives them, the name
    matched by git's own bytes: asked by the names themselves where a command line carries them (``_carried``), else read
    from the whole tree. A text at the base is then read by its object name, which any command line carries."""
    wanted = set(rels)
    if not wanted:
        return {}
    spec = ["--", *map(_raw, wanted)] if all(_carried(_raw(rel)) for rel in wanted) else []
    found = {}
    for meta, rel in _entries(_git(repo, "ls-tree", "-r", "-l", "-z", commit, *spec, timeout_s=timeout_s)):
        if rel in wanted:
            found[rel] = tuple(meta.split())
    return found


def _texts_listed(repo: Path, commit: str, rels: Iterable[str]) -> dict[str, str]:
    """The text at ``commit`` of each of ``rels`` it holds as a blob (``_listed_at``), with the line endings
    ``Path.read_text`` gives, read by object name (``blob_bytes``)."""
    return {rel: _text(blob_bytes(repo, entry[2])) for rel, entry in sorted(_listed_at(repo, commit, rels).items())
            if entry[1] == "blob"}


def _read_inside(root: Path, path: Path) -> bytes | None:
    """The bytes of the file ``path`` opens, or None where what was opened is not a regular file inside ``root``: where a
    file is, is decided on the file G6 holds open, after it is opened, so a folder on its way swapped for a link between any
    check and the open cannot make G6 read outside the repository (M1), by the system's own path for it (``_within``)."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        try:
            inside = stat.S_ISREG(os.fstat(fd).st_mode) and _within(root, _where(fd))
        except OSError:
            inside = False
        if not inside:
            return None
        with os.fdopen(os.dup(fd), "rb") as handle:
            return handle.read()
    finally:
        os.close(fd)


def _link_inside(root: Path, path: Path) -> bytes | None:
    """The path the link at ``path`` names, as bytes, or None where the link is not inside ``root``. As for a file
    (``_read_inside``), where it is, is decided on what G6 holds open while it reads: the folder the link lies in is held
    open, its own path decides, and the link is read in that folder, so a folder on its way swapped for a link between any
    check and the read cannot make G6 read a link outside the repository. Where ``readlink`` takes a folder (``dir_fd``),
    the link is read in the folder held. Windows takes none, so there it is read by the held folder's own final path, which
    names no link: the folder is held for listing, shared for reading and writing but never for being moved or removed, and
    Windows moves no folder above one held so, so that path is the folder decided on. That path is the one the decision
    compared, in the extended form the system gave (``_where``), with the link's own name after it as given: Win32 reads it
    literally, so neither the folder's name nor the link's can be read as another's (a trailing dot or space dropped, a
    device name; review-maskfu3, finding 1)."""
    if os.name != "nt":
        held = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    else:
        import ctypes
        import msvcrt
        from ctypes import wintypes

        create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
        create.restype = wintypes.HANDLE
        create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                           wintypes.DWORD, wintypes.HANDLE)
        # FILE_LIST_DIRECTORY; FILE_SHARE_READ | FILE_SHARE_WRITE, never FILE_SHARE_DELETE; OPEN_EXISTING;
        # FILE_FLAG_BACKUP_SEMANTICS, which opens a folder (a link or junction on the way is followed: its final path says)
        handle = create(str(path.parent), 0x1, 0x1 | 0x2, None, 3, 0x02000000, None)
        if handle in (None, ctypes.c_void_p(-1).value):
            raise ctypes.WinError(ctypes.get_last_error())
        held = msvcrt.open_osfhandle(handle, os.O_RDONLY)
    try:
        try:
            folder = _where(held)
        except OSError:
            return None
        if not _within(root, folder):
            return None
        return os.fsencode(os.readlink(folder / path.name) if os.name == "nt" else os.readlink(path.name, dir_fd=held))
    finally:
        os.close(held)


def _leads_out(repo: Path, rel: str) -> bool:
    """Whether a folder on ``rel``'s way is a link or junction and the path resolves outside ``repo``, or cannot be resolved:
    what lies there is outside the repository, and G6 does not open it. ``rel`` itself being a link is not this. It is only
    the first look: what a file G6 opens is, is decided on the open file (``_read_inside``). Inside is ``_within``'s."""
    parts = PurePosixPath(rel).parts
    if not any(_linked(repo.joinpath(*parts[:end])) for end in range(1, len(parts))):
        return False
    try:
        return not _within(repo.resolve(), (repo / rel).resolve())
    except (OSError, RuntimeError):
        return True


def diff_read(change: Change) -> DiffRead:
    """The change, read once, its ``files`` exactly the files of that read: the tracked ones git's own listing names, in the
    same run as the patch (``_DIFF``), and the untracked ones the change holds that its listing names. Its ``text``, what the
    patch is known by, is one unified diff: git's own for tracked files (each file's text, never a ``textconv`` filter's),
    which holds each one's mode; then lines for each tracked file, naming the digest of its blob's bytes at the base, as
    this read read them by the object name git listed (``blob_bytes``: what a reader is shown of the base is those bytes, so
    the patch is known by them too, and a base that changes after or during the read is another patch), and the digest of
    its bytes as they stand, or of the path a link names, as git shows a file after its filters (line endings by
    ``core.autocrlf`` or ``.gitattributes``, a ``clean`` driver), so two working files that run differently could give one
    diff, and with these lines cannot; then each untracked file as added lines (at most ``DIFF_FILE_CHARS`` of it, each byte
    that is not UTF-8 one U+FFFD), so a scan of the diff sees a new test file too, each followed by a line naming its bytes,
    or the path a link names, where its text is not them (``now_line``). A link is known by the path it names, as git
    holds a link, never by what it leads to, and read where G6 decides it lies (``_link_inside``). A removed file has no
    bytes now, so no line for them. A file below a link that leads out of the repository is never read (M1): it is named,
    and has no text in ``files``. Each name G6 writes is put into the text as ``shown_name`` quotes it, so a name is one
    line of the text and two names are two texts (review-maskfu1, finding 4), git's own headers too (``_named_patch``,
    review-maskfu2, finding 1). A file is looked for where git looks (``_on_disk``), and only where git's listing says
    something is there. A listing that holds, as there, a name Windows reads as another's (a trailing dot or space,
    ``nul``: ``_as_named``) is refused whole (``READ_AS_ANOTHER``): no open there reaches what is stored under it, and what
    git says of its bytes it read through the same rewriting. One git lists as removed is read as removed, as any is."""
    # a private index built from the base tree (the review of VS-4, finding 1): git's flags, its stat cache and an
    # entry written into the repository's own index hide nothing (review C2 too)
    listed, others = _private(change.repo, change.base_commit, _DIFF, ("ls-files", "--others", "--exclude-standard", "-z"))
    tracked, diffed = _listing(listed, len(change.base_commit))
    shown = _named_patch(tracked, diffed)
    new = set(_paths(others)) | _tracked_new(change.repo, change.base_commit)   # a force-added file too (F4)
    text, files, root = (shown + _bytes_line(diffed, diffed.decode("utf-8", "replace"), "the diff of the tracked files"),
                         [], change.repo.resolve())

    def found(rel: str, added: bool, modes: tuple[str, str]) -> tuple[FileRead, bytes | None, bool]:
        """The file at ``rel`` as it stands, its bytes where G6 read them, and whether it is a link, whose bytes are the
        path it names. A file git lists as removed is never opened. One git lists as there that G6 cannot open by the name
        git gives it is named so in what the patch is known by, and a copy made of it refuses (``refusal``): it is never
        read as removed (review-maskfu2, finding 3); so is whatever git lists as there that is no file, a folder it lists
        whole among them (``NOT_A_FILE``), and a file gone between this read's look and its open: no listed name ends with
        no bytes and nothing said (review revmaskfu2a, finding 1). One listed under a name Windows reads as another's
        (``_as_named``) refuses the read itself, before anything is looked at, where git lists it as there
        (review-maskfu4, findings 1 and 2), and where git lists it as removed and something is stored under the name
        itself (``_stored``)."""
        on_disk, exact = _on_disk(rel)
        gone = not added and modes[1] == NO_MODE     # git's own word that nothing is there now
        if not exact and not _as_named(on_disk) and (not gone or _stored(root, on_disk)):
            raise RepoRefused("G6_E_GIT_COMMAND_FAILED", f"{shown_name(rel)} {READ_AS_ANOTHER}")
        path = change.repo / on_disk     # where a file is comes from this read alone, never an earlier ``Change.outside_links``
        if _leads_out(change.repo, on_disk):
            return FileRead(rel, None, added=added, unread=True, modes=modes), None, False
        if gone:
            return FileRead(rel, None, added=added, modes=modes), None, False
        if exact and path.is_symlink():     # read as the path it names: the link is never followed
            named = _link_inside(root, path)      # its bytes, shown through the one decoder as a file's are
            if named is None:
                return FileRead(rel, None, added=added, unread=True, modes=modes), None, False
            return FileRead(rel, _decoded(named), added=added, modes=modes), named, True
        if not exact or not path.is_file():      # the name whole, so the line the identity holds for it names it whole
            why = CANNOT_OPEN if not exact else NOT_A_FILE if os.path.lexists(path) else NOT_THERE
            return FileRead(rel, None, added=added, modes=modes, refusal=RepoRefused(
                "G6_E_GIT_COMMAND_FAILED", f"{shown_name(rel)} {why}")), None, False
        try:
            raw = _read_inside(root, path)
        except FileNotFoundError:      # gone between the look and the open: named, never shown as nothing
            return FileRead(rel, None, added=added, modes=modes, refusal=RepoRefused(
                "G6_E_GIT_COMMAND_FAILED", f"{shown_name(rel)} {NOT_THERE}")), None, False
        if raw is None:
            return FileRead(rel, None, added=added, unread=True, modes=modes), None, False
        return FileRead(rel, _decoded(raw), added=added, modes=modes), raw, False

    def unread(name: str) -> str:      # a file G6 did not read is still named in what the patch is known by
        return f"\\ G6: {name} is not read, as it leads out of the repository or lies below a link that does\n"

    for rel, old, now, before in sorted(tracked):
        one, raw, link = found(rel, False, (old, now))
        name = shown_name(rel)
        if one.refusal is not None:      # named, never as removed: a copy made of this read refuses
            text += f"\\ G6: {one.refusal}\n"
        if one.unread:
            text += unread(name)
        elif before:    # the base, read once, here: the copy a reader is shown is made from these bytes, never read again
            try:
                base: bytes | RepoRefused = blob_bytes(change.repo, before)
                text += f"\\ G6: the bytes of {name} at the base have SHA-256 {hashlib.sha256(base).hexdigest()}\n"
            except RepoRefused as refused:
                base = refused
                text += f"\\ G6: the bytes of {name} at the base could not be read\n"
            one = replace(one, old=base)
        one = replace(one, base=before)
        if raw is not None:
            text += _link_line(name, hashlib.sha256(raw).hexdigest()) if link else \
                f"\\ G6: the bytes of {name} as they stand have SHA-256 {hashlib.sha256(raw).hexdigest()}\n"
            one = replace(one, digest=_part(raw, _normal(one.new)))
        files.append(one)
    for rel in sorted(new & set(change.files)):
        one, raw, link = found(rel, True, ("", LINK_MODE))
        name = shown_name(rel)
        if raw is None:
            text += unread(name) if one.unread else f"\\ G6: {one.refusal}\n"      # one or the other: ``found`` has no third
            files.append(replace(one, modes=("", "")))
            continue
        shown = _cut_lines(_normal(one.new), DIFF_FILE_CHARS)
        lines = _at_newlines(shown)
        one = replace(one, digest=hashlib.sha256(raw).hexdigest() if link else _part(raw, shown), limit=DIFF_FILE_CHARS,
                      modes=("", LINK_MODE if link else ""))
        text += (f"--- /dev/null\n+++ {shown_name(rel, 'b/')}\n@@ -0,0 +1,{len(lines)} @@\n"
                 + "".join(f"+{line}\n" for line in lines) + now_line(one, name))
        files.append(one)
    return DiffRead(text, tuple(files))


def diff_text(change: Change) -> str:
    """The change as one unified diff, what a patch is known by: ``diff_read``'s ``text``."""
    return diff_read(change).text


# --- the run ----------------------------------------------------------------------------------------------------------

_HEAD, _INDEX, _MARKS = "\0HEAD", "\0index", "\0marks"
_KEEP =("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "LANG", "LC_ALL", "LC_CTYPE", "TZ")
#: The paid-model block every test run carries (``venture.truth.run_isolated``'s, with the dummy key every G6 test
#: process uses): no real key reaches the tests, and the model backend is the local one.
_MODEL_BLOCK = {"G6_LLM_BACKEND_OVERRIDE": "ollama", "OPENROUTER_API_KEY": "sk-or-dummy-not-a-key"}
_NOWHERE = "http://127.0.0.1:9"
_PROXIES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
_RETURN_HEAD, _RETURN_TAIL = 2048, 6144
#: The runner's bootstrap (``venture.truth._ISOLATED_BOOT``'s pattern): first the variables of the run's own file are
#: set (``G6_REPO_ENV``'s, and the folder Hypothesis keeps its database in), which the operating system's boundary
#: would not pass on and which never appear on a command line; the real pytest is imported after them and before the
#: repository joins the path (its folders arrive as one JSON list, so a ';' or ':' in a path never splits it); then
#: the network guard, unless allowed; then the mutant's import hook, when given. Its own arguments are taken off
#: ``sys.argv`` before the tests run. When pytest would load pytest-xdist (its ``pytest11`` entry point is installed),
#: ``-n0 --dist=no`` come after the repository's own options and win: the tests run in this one process, where the
#: guard and the hook apply (review I8). A small plugin writes, as the session ends, how many tests were collected and
#: deselected, and how many started and finished (a setup and a teardown reported), so a run that stops part-way with
#: exit code 0 is not read as a pass (review I3), and the message of each failure, a collection's included, in full
#: (``failure_messages``: pytest's summary line is cut to the terminal's width); and each test or file whose failure was
#: an operating-system error, or was raised from or during one (``os_errors``: read from the exception objects, their
#: ``__cause__`` and ``__context__``, never from text the code printed; reviewer B's B2); and for each failed report one
#: typed record read from the exception object pytest hands it (``failure_records``: the phase, the kind, the module an
#: import error names, the file a syntax error names or else the innermost frame's file). Another turns pytest's "fd"
#: capture, its default, into "sys" before
#: capturing starts: "fd" opens the null device for standard input, which a Windows AppContainer may be refused
#: (``truth.CAPTURE``); a capture the repository's own options chose otherwise (``-s``) stays. A third, as the
#: session ends, writes the modules loaded inside the tree as repository-relative paths, and outside the tree under
#: test (the working folder; an environment inside it, below ``site-packages`` or ``dist-packages``, is outside) and
#: outside the standard library, name to file, at most ``LOADED_LIMIT`` in each inventory: read from each module's dictionary,
#: never through its attributes (a lazily loaded module would load), and any error makes the list incomplete, never the
#: run fail. Modules of a subprocess or a forked child are not seen. Written for Python 3.8 and later.
_IMPORT_NONCE = secrets.token_hex(32)
_BOOT = r'''
import importlib.machinery, json, os, socket, sys, zipimport
sys.path[:] = [p for p in sys.path if p not in ("", os.getcwd())]
with open(sys.argv[6], encoding="utf-8") as _g6_env:
    os.environ.update(json.load(_g6_env))
del _g6_env
import pytest
entries, network, target, source, counted = json.loads(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
loaded, limit = sys.argv[7], int(sys.argv[8])
args = sys.argv[9:]
del sys.argv[1:9]
_g6_nonce = _G6_CAPTURE_NONCE
_g6_owner = {"nonce": _g6_nonce, "pid": os.getpid(), "ppid": os.getppid()}
try:
    _g6_owner["pid_namespace"] = os.readlink("/proc/self/ns/pid")
except (OSError, AttributeError):
    pass
# A separate startup receipt distinguishes a real child from legacy fixture-only readers.
# It precedes repository code, including executable .pth files loaded by conftest.
for index, arg in enumerate(args):
    if arg.startswith(("--junitxml=", "--junit-xml=")) or arg in ("--junitxml", "--junit-xml"):
        xml = arg.split("=", 1)[1] if "=" in arg else args[index + 1]
        with open(os.path.expanduser(os.path.expandvars(xml)) + ".imports-owner.json", "w", encoding="utf-8") as handle:
            json.dump(_g6_owner, handle)
        break
if network != "1":
    _connect, _connect_ex = socket.socket.connect, socket.socket.connect_ex
    def _here(address):
        if not isinstance(address, tuple) or not address:
            return True
        host = str(address[0])
        if host in ("localhost", "::1"):
            return True
        import ipaddress
        try:
            return ipaddress.ip_address(host.split("%")[0]).is_loopback
        except ValueError:
            return False
    def connect(self, address):
        if not _here(address):
            raise OSError(NETWORK_OFF)
        return _connect(self, address)
    def connect_ex(self, address):
        if not _here(address):
            raise OSError(NETWORK_OFF)
        return _connect_ex(self, address)
    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex
if target:
    import importlib.abc, importlib.machinery
    with open(source, encoding="utf-8") as handle:
        mutated = handle.read()
    wanted = os.path.normcase(os.path.realpath(target))
    class _Mutant(importlib.abc.Loader):
        def __init__(self, origin):
            self.origin = origin
        def create_module(self, spec):
            return None
        def exec_module(self, module):
            exec(compile(mutated, self.origin, "exec"), module.__dict__)
    class _Finder(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path=None, target_module=None):
            spec = importlib.machinery.PathFinder.find_spec(name, path)
            if spec is not None and spec.origin and os.path.normcase(os.path.realpath(spec.origin)) == wanted:
                spec.loader = _Mutant(spec.origin)
                return spec
            return None
    sys.meta_path.insert(0, _Finder())
class _Counted:
    # Compatibility only: attribution uses the pre-import captures below, never
    # a class or instance attribute that a repository plugin can replace.
    _popen_init_code = __import__("subprocess").Popen.__init__.__code__
    def _capture(*captured):
        def bind(callback):
            def owned(self, *args):
                return callback(self, *args, *captured)
            return owned
        return bind
    _environment = __import__("weakref").WeakKeyDictionary()
    @_capture(_environment)
    def __init__(self, _environment):
        if self in _environment:
            return  # A plugin cannot reset the already captured observations.
        self.collected, self.deselected, self.started, self.finished = None, 0, set(), set()
        self.failed, self.setup_errors = [], {}
        self.test_outcomes, self.collected_ids, self.omitted_ids = {}, set(), set()
        self.rootdir = ""
        self.messages = {}
        self.subtests = {}
        self.os_errors = set()
        self.git_errors = {}
        self.unbound_git_errors = set()
        self.environment_observations, self.pending_environment_observations = {}, {}
        self.missing_modules, self.not_found_ids = set(), set()
        self.import_context = {}
        self.import_failures = {}
        self.capture_active = False
        self.previous_trace = None
        self.tracing = False
        self.session = None
        self.collection_stopped = None
        # Repository plugins see detached diagnostic copies. Keep the working
        # records and the bound producer callbacks in this pre-import closure;
        # calling write() cannot commit edits to the public copies.
        names = ("git_errors", "unbound_git_errors", "environment_observations",
                 "pending_environment_observations")
        records = {name: getattr(self, name) for name in names}
        _environment[self] = (records, globals().get("counted"))
        def copy(value):
            return {key: copy(item) for key, item in value.items()} if type(value) is dict else (
                set(value) if type(value) is set else value)
        # One nesting guard for all callbacks, including writes from hooks.
        from functools import wraps
        depth = [0]
        callbacks = {}
        def protect(callback):
            @wraps(callback)
            def owned(*args, **kwargs):
                if depth[0]:
                    return callback(*args, **kwargs)
                depth[0] += 1
                for name, owned in callbacks.items():
                    setattr(self, name, owned)
                for name in names:
                    setattr(self, name, records[name])
                try:
                    return callback(*args, **kwargs)
                finally:
                    for name in names:
                        setattr(self, name, copy(records[name]))
                    depth[0] -= 1
            return owned
        for name in ("pytest_exception_interact", "pytest_runtest_logreport", "pytest_sessionfinish", "git_error", "write"):
            callbacks[name] = protect(getattr(self, name))
        for name, callback in callbacks.items():
            setattr(self, name, callback)
        for name in names:
            setattr(self, name, copy(records[name]))
        self.records = {}
    def pytest_sessionstart(self, session):
        import sys
        self.session = session
        self.capture_active = True
        self.previous_trace = sys.gettrace()
        # Do not displace a debugger/coverage tracer; unavailable failure-point evidence fails closed.
        if self.previous_trace is None:
            self.tracing = True
            sys.settrace(self.trace_imports)
    @staticmethod
    def _assertion_helpers():
        # Snapshot actual helper code before repository tests run. Names and paths supplied by a frame do not
        # make it a pytest/unittest helper. Keep code objects alive and compare by identity, not code equality.
        import importlib, sys, types, unittest, pytest
        modules = [importlib.import_module(pytest.fail.__module__),
                   importlib.import_module(pytest.raises.__module__), unittest.case, unittest.util]
        # Some pytest versions re-export raises while its context manager lives in the other assertion module.
        modules += [sys.modules[name] for name in ("_pytest.raises", "_pytest.python_api") if name in sys.modules]
        codes, seen = [], set()
        def code(value):
            if id(value) not in seen:
                seen.add(id(value))
                codes.append(value)
                for child in value.co_consts:
                    if type(child) is types.CodeType:
                        code(child)
        def visit(value, namespace):
            if type(value) in (staticmethod, classmethod):
                visit(value.__func__, namespace)
            elif type(value) is property:
                for child in (value.fget, value.fset, value.fdel):
                    visit(child, namespace)
            elif type(value) is types.FunctionType and value.__globals__ is namespace:
                code(value.__code__)
            elif issubclass(type(value), type) and vars(value).get("__module__") == namespace["__name__"]:
                if id(value) not in seen:
                    seen.add(id(value))
                    for child in vars(value).values():
                        visit(child, namespace)
        for module in modules:
            namespace = vars(module)
            for value in namespace.values():
                visit(value, namespace)
            # A callable wrapper may retain the actual raising function only in its instance dictionary.
            for entry in (pytest.fail, pytest.raises):
                for value in getattr(entry, "__dict__", {}).values():
                    visit(value, namespace)
        # Older raises context managers delegate message matching to this assertion method outside those modules.
        code(pytest.ExceptionInfo.match.__code__)
        return tuple(codes)
    @staticmethod
    def _test_origin(node, error, helpers):
        import os
        def canonical(path):
            return os.path.normcase(os.path.realpath(path))
        def inside(path, top):
            try:
                return os.path.commonpath((path, top)) == top
            except ValueError:  # paths on different drives have no common root
                return False
        test_file = getattr(node, "path", None)
        if test_file is None:
            return False
        test_file = canonical(test_file)
        root = getattr(getattr(node, "config", None), "rootpath", None)
        root = canonical(root) if root is not None else None
        test_tree, conftests = None, set()
        if root is not None and inside(test_file, root):
            # Only a test-only subtree containing this collected file owns sibling helpers. A root-level test
            # does not turn the repository into test code. Resolving paths also excludes helpers linked out.
            relative = os.path.relpath(test_file, root).split(os.sep)
            for index, part in enumerate(relative[:-1]):
                if part in ("test", "tests"):
                    test_tree = os.path.join(root, *relative[:index + 1])
                    break
            parent = os.path.dirname(test_file)
            while inside(parent, root):
                conftests.add(os.path.join(parent, "conftest.py"))
                if parent == root:
                    break
                parent = os.path.dirname(parent)
        started = False
        frame = getattr(error, "__traceback__", None)
        while frame is not None:
            actual = frame.tb_frame.f_code
            filename = canonical(actual.co_filename)
            installed = bool({"site-packages", "dist-packages"} & set(filename.split(os.sep)))
            owned = (filename == test_file or filename in conftests or
                     (test_tree is not None and inside(filename, test_tree) and not installed))
            if owned:
                started = True
            elif started:
                # No later test callback can erase an implementation frame. Installed assertion helpers may
                # live in a virtual environment inside the repository; its implementation files may not.
                if root is not None and inside(filename, root) and not installed:
                    return False
                if not any(actual is helper for helper in helpers):
                    return False
            frame = frame.tb_next
        return started
    @staticmethod
    def record(node, report, error, _assertion=__import__("builtins").AssertionError,
               _failed=__import__("pytest").fail.Exception, _helpers=_assertion_helpers.__func__()):
        # Every class question here is asked of the object's real type and its real MRO (``issubclass`` on
        # ``type(...)``), never through ``isinstance``, which an exception's overridable ``__class__`` answers.
        def real(value, classes):
            classes = tuple(c for c in (classes if type(classes) is tuple else (classes,)) if isinstance(c, type))
            return bool(classes) and issubclass(type(value), classes)
        # pytest wraps a test module's import or syntax error in its own CollectError and prints only that cause
        shown = error
        if real(error, getattr(node, "CollectError", ())):
            shown = error.__cause__ if real(error.__cause__, (ImportError, SyntaxError)) else None
        module = shown.name if real(shown, ImportError) and type(shown.name) is str else ""
        if real(shown, SyntaxError):
            place = shown.filename if type(shown.filename) is str else ""
        else:
            frame = getattr(shown, "__traceback__", None)
            while frame is not None and frame.tb_next is not None:
                frame = frame.tb_next
            place = frame.tb_frame.f_code.co_filename if frame is not None else ""
        # The two assertion kinds go by the real type, never the class's name: pytest's own fail exception is read
        # from the running pytest. Any other class that shares one of their names is named in full, so it never
        # reads as an assertion.
        kind = type(error).__name__
        if real(error, _assertion):
            kind = "AssertionError"
        elif real(error, _failed):
            kind = "Failed"
        elif kind in ("AssertionError", "Failed"):
            kind = f"{type(error).__module__}.{type(error).__qualname__}"
        # An assertion needs an entirely test-owned path from the test entry to the raise. Capture the real
        # types and standard helper code at recorder definition, before repository tests can replace them.
        from_test = kind in ("AssertionError", "Failed") and _Counted._test_origin(node, error, _helpers)
        return {"when": str(getattr(report, "when", "")), "kind": kind, "module": module, "file": place,
                "assertion_from_test": from_test}
    def trace_imports(self, frame, event, arg):
        if event == "exception" and issubclass(type(arg[1]), ImportError):
            import dis, importlib.machinery, os, sys, zipimport
            error = arg[1]
            if id(error) not in self.import_failures:
                context = {"paths": [], "modules": {}, "complete": True,
                           "failure": {"kind": "ModuleNotFoundError" if issubclass(type(error), ModuleNotFoundError)
                                       else "ImportError", "name": error.name, "path": error.path}}
                try:
                    # IMPORT_FROM supplies the missing child name even for a namespace
                    # package, whose ImportError has only the parent's .name and no .path.
                    instruction = (next((item for item in dis.get_instructions(frame.f_code)
                                         if item.offset == frame.f_lasti), None) if frame is not None else None)
                    if instruction is not None and instruction.opname == "IMPORT_FROM":
                        context["failure"]["from_name"] = instruction.argval
                    def resolved(entries):
                        paths = []
                        for entry in entries:
                            if not isinstance(entry, str):
                                continue
                            key = entry or os.getcwd()
                            if key in sys.path_importer_cache:
                                finder = sys.path_importer_cache[key]
                                if finder is None:
                                    continue
                                if isinstance(finder, importlib.machinery.FileFinder):
                                    entry = finder.path
                                elif isinstance(finder, zipimport.zipimporter):
                                    entry = os.path.join(finder.archive, finder.prefix)
                                else:
                                    context["complete"] = False
                            paths.append(os.path.abspath(entry))
                        return paths
                    context["paths"] = resolved(sys.path)
                    for name, module in list(sys.modules.items()):
                        if module is None:
                            context["modules"][name] = {"origin": None, "paths": []}
                            continue
                        try:
                            attributes = object.__getattribute__(module, "__dict__")
                        except AttributeError:
                            context["complete"] = False
                            continue
                        origin, locations = attributes.get("__file__"), attributes.get("__path__")
                        context["modules"][name] = {
                            "origin": os.path.abspath(origin) if isinstance(origin, str) else None,
                            "paths": resolved(locations) if locations is not None else []}
                except Exception:
                    context["complete"] = False
                # Keep the exception alive: an id reused by a later failure is no evidence.
                self.import_failures[id(error)] = (error, context, len(self.import_failures))
        return self.trace_imports
    def pytest_exception_interact(self, node, call, report):
        exception = getattr(getattr(call, "excinfo", None), "value", None)
        diagnosis = self.git_error(exception, report.nodeid)
        reading = {"assertion": isinstance(exception, AssertionError), "git_result": diagnosis or ""}
        phase = getattr(report, "when", None)
        if phase in ("setup", "call", "teardown"):
            self.environment_observations.setdefault(report.nodeid, {})[phase] = reading
        else:
            # Some hook callers supply identity before the phase log report.
            self.pending_environment_observations[report.nodeid] = reading
        if not diagnosis and not isinstance(exception, AssertionError):
            self.unbound_git_errors.add(report.nodeid)
            self.git_errors.pop(report.nodeid, None)
        # A subtest's failure is its parent's subtest count (``subtests``), not a phase of its own: it gets no record,
        # which would otherwise stand on a phase that passed (or repeat one) and make the whole report unknown.
        context = getattr(report, "context", None)
        subtest = (type(report).__name__ == "SubtestReport" or
                   hasattr(context, "msg") or hasattr(context, "kwargs"))
        if exception is not None and getattr(report, "failed", False) and not subtest:
            self.records.setdefault(report.nodeid, []).append(self.record(node, report, exception))
        self.capture_active = True
        failure = getattr(getattr(call, "excinfo", None), "value", None)
        # OS refusals keep their existing cause/context rule. Import ownership has
        # a different rule: a handled optional import is not the raised failure.
        pending = [(getattr(getattr(call, "excinfo", None), "value", None), True)]
        seen = set()
        while pending:
            error, check_os = pending.pop()
            if error is None or (id(error), check_os) in seen:
                continue
            seen.add((id(error), check_os))
            if check_os and issubclass(type(error), OSError):
                self.os_errors.add(report.nodeid)
            pending.extend((parent, check_os) for parent in (error.__cause__, error.__context__))
            if issubclass(type(error), BaseExceptionGroup):
                # Expand import evidence only; keep the existing OS-error cause/context rule.
                pending.extend((member, False) for member in error.exceptions)
        pending, seen, roots, missing = [failure], set(), [], False
        while pending:
            error = pending.pop()
            if error is None or id(error) in seen:
                continue
            seen.add(id(error))
            if issubclass(type(error), BaseExceptionGroup):
                pending.extend(error.exceptions)
                continue
            if issubclass(type(error), ImportError):
                captured = self.import_failures.get(id(error))
                if captured is None or captured[0] is not error:
                    # This annotation records the exception object even if a debugger
                    # prevented tracing. It grants no ownership without its snapshot.
                    if issubclass(type(error), ModuleNotFoundError) and type(error.name) is str:
                        self.missing_modules.add(error.name)
                    missing = True
                    continue
                # Explicit wrappers retain the original import's FIRST snapshot.
                # Otherwise this raised import decides, never its handled context.
                if error.__cause__ is not None:
                    parent = error.__cause__
                    if issubclass(type(parent), (ImportError, BaseExceptionGroup)) or parent.__cause__ is not None:
                        pending.append(parent)
                    else:
                        roots.append(captured[1])
                else:
                    roots.append(captured[1])
            elif error.__cause__ is not None:
                # An explicit re-raise carries its cause. Implicit handled context
                # cannot turn an assertion (or a fallback) into an import failure.
                pending.append(error.__cause__)
        kind = type(failure).__name__ if failure is not None else ""
        context = {"paths": [], "modules": {}, "complete": failure is not None and not missing,
                   "failure": {"kind": kind}, "failures": roots, "raised_kind": kind}
        if len(roots) == 1:
            context.update(roots[0])
            context["failures"] = roots
        context["complete"] = context["complete"] and all(root.get("complete") is True for root in roots)
        for root in roots:
            first = root["failure"]
            if first.get("kind") == "ModuleNotFoundError" and type(first.get("name")) is str:
                self.missing_modules.add(first["name"])
        # Neither a second phase nor cleanup may replace the first failure.
        self.import_context.setdefault(report.nodeid, context)
        self.write()
    @_capture((
            __import__("subprocess").Popen.__init__.__code__,
            __import__("subprocess").Popen._execute_child.__code__,
            __import__("subprocess").run.__code__, __import__("subprocess").Popen,
            __import__("os").fsdecode, __import__("os").path.basename, __import__("os").path.normcase,
            __import__("subprocess").CalledProcessError))
    def git_error(self, error, node, _trusted):
        # Bind the exception to a real subprocess invocation, never its printed
        # words or a data file's name. The bootstrap owns this observation.
        init_code, child_code, run_code, popen, decode, basename, normcase, exit_error = _trusted
        if not isinstance(error, (OSError, exit_error)):
            return
        terminal = error.__traceback__
        while terminal is not None and terminal.tb_next is not None:
            terminal = terminal.tb_next
        # A real constructor may call repository Python. Its presence in the
        # traceback is insufficient: the OS-launch implementation must raise.
        if isinstance(error, OSError) and (terminal is None or terminal.tb_frame.f_code is not child_code):
            return
        trace = error.__traceback__
        while trace is not None:
            frame = trace.tb_frame
            program, command = None, None
            if frame.f_code is init_code and isinstance(error, OSError):
                if not frame.f_locals.get("shell"):
                    command = frame.f_locals.get("args")
                    program = frame.f_locals.get("executable")
            elif frame.f_code is run_code and isinstance(error, exit_error):
                process = frame.f_locals.get("process")
                command = process.args if type(process) is popen and process._child_created else None
                if command != error.cmd or frame.f_locals.get("kwargs", {}).get("shell"):
                    command = None
                program = frame.f_locals.get("kwargs", {}).get("executable")
            if isinstance(command, (list, tuple)) and command:
                program = program or command[0]
                if type(program) in (str, bytes):
                    program = decode(program)
                    name = basename(program).lower()
                    filename = getattr(error, "filename", None)
                    bound = filename is None or (type(filename) in (str, bytes)
                                                  and normcase(decode(filename)) == normcase(program))
                    result = ("missing" if isinstance(error, OSError) and error.errno == 2 else
                              "refused" if isinstance(error, OSError) and error.errno in (13, 1)
                              or isinstance(error, exit_error) and "init" in command[1:] else "")
                    if name in ("git", "git.exe") and bound and result:
                        if node not in self.unbound_git_errors:
                            self.git_errors[node] = {"executable": program, "result": result}
                        return result
            trace = trace.tb_next
    def pytest_itemcollected(self, item):
        self.collected_ids.add(item.nodeid)
    def pytest_deselected(self, items):
        self.deselected += len(items)
        self.omitted_ids.update(item.nodeid for item in items)
    def pytest_collection_finish(self, session):
        self.rootdir = str(getattr(session.config, "rootpath", None) or session.config.rootdir)
        self.collected = len(session.items) + self.deselected
        self.omitted_ids.update(self.collected_ids - {item.nodeid for item in session.items} - set(self.test_outcomes))
        self.deselected = len(self.omitted_ids)
        self.collected = len(session.items) + self.deselected
        self.write()
    def pytest_collectreport(self, report):
        # pytest still holds its structured missing selections here; it clears
        # them before collection_finish. Never parse a printed UsageError.
        for arg, _ in getattr(self.session, "_notfound", ()):
            path, separator, selected = arg.partition("::")
            root = str(self.session.config.rootpath)
            self.not_found_ids.add(os.path.relpath(path, root).replace(os.sep, "/") + separator + selected)
        if report.skipped:
            self.collected_ids.add(report.nodeid)
            self.test_outcomes[report.nodeid] = {"collection": "skipped"}
        elif report.failed:
            self.messages[report.nodeid] = str(report.longrepr)[-2000:]
        self.write()
    def pytest_runtest_logreport(self, report):
        context = getattr(report, "context", None)
        subtest = (type(report).__name__ == "SubtestReport" or
                   hasattr(context, "msg") or hasattr(context, "kwargs"))
        if subtest:
            counts = self.subtests.setdefault(report.nodeid, {"passed": 0, "failed": 0, "skipped": 0, "messages": "", "xfailed": 0})
            counts[report.outcome] = counts.get(report.outcome, 0) + 1
            if report.outcome == "skipped" and hasattr(report, "wasxfail"):
                counts["xfailed"] += 1
            if report.failed:
                crash = getattr(report.longrepr, "reprcrash", None)
                message = str(getattr(crash, "message", "") or report.longrepr)[-2000:]
                counts["messages"] = (counts["messages"] + "\n" + message).strip()[-2000:]
                self.messages.setdefault(report.nodeid, message)
                if report.nodeid not in self.failed and report.nodeid not in self.setup_errors:
                    self.failed.append(report.nodeid)
            self.write()
            return
        phases = self.test_outcomes.setdefault(report.nodeid, {})
        phases[report.when] = report.outcome if report.when not in phases else None
        if report.when in ("setup", "teardown"):
            (self.started if report.when == "setup" else self.finished).add(report.nodeid)
        if report.failed:
            crash = getattr(report.longrepr, "reprcrash", None)
            self.messages.setdefault(report.nodeid, str(getattr(crash, "message", "") or report.longrepr)[-2000:])
            reading = self.pending_environment_observations.pop(report.nodeid, None)
            if reading is not None:
                self.environment_observations.setdefault(report.nodeid, {})[report.when] = reading
            if report.when == "setup" and type(report.longrepr).__name__ == "FixtureLookupErrorRepr":
                self.setup_errors[report.nodeid] = str(report.longrepr)
            elif report.nodeid not in self.failed and report.nodeid not in self.setup_errors:
                self.failed.append(report.nodeid)
        self.write()
    def pytest_sessionfinish(self, session):
        import os, sys
        if self.tracing and sys.gettrace() == self.trace_imports:
            sys.settrace(self.previous_trace)
        status = getattr(session, "exitstatus", None)
        # A failed collection prevented discovery; pytest's _notfound for a descendant selector says nothing
        # about whether that test exists. Keep genuine missing selections, including in other files.
        # This is report bookkeeping for every collection class, not an import-ownership decision (_blame).
        broken_collections = set(self.messages) - set(self.test_outcomes)
        self.not_found_ids = {node for node in self.not_found_ids
                              if not any(node == parent or node.startswith(parent + "::")
                                         for parent in broken_collections)}
        xmlpath = getattr(getattr(getattr(session, "config", None), "option", None), "xmlpath", None)
        if xmlpath and globals().get("_g6_owner") is not None:
            with open(os.path.expanduser(os.path.expandvars(str(xmlpath))) + ".imports.json",
                      "w", encoding="utf-8") as handle:
                json.dump({**_g6_owner, "contexts": self.import_context}, handle)
        self.collection_stopped = (status in (2, 4) and bool(self.not_found_ids or
            set(self.messages) - set(self.test_outcomes))) if status is not None else None
        self.write()
    @_capture(_environment, open, __import__("json").dump)
    def write(self, _environment, _open, _dump):
        records, destination = _environment[self]
        if self.collected is not None and destination is not None:
            payload = {"collected": self.collected, "deselected": self.deselected, "started": len(self.started),
                       "finished": len(self.finished), "failed_ids": self.failed,
                       "setup_errors": self.setup_errors, "test_outcomes": self.test_outcomes,
                       "collected_ids": sorted(self.collected_ids), "omitted_ids": sorted(self.omitted_ids),
                       "rootdir": self.rootdir, "messages": self.messages,
                       "os_errors": sorted(self.os_errors), "missing_modules": sorted(self.missing_modules),
                       "not_found_ids": sorted(self.not_found_ids),
                       "collection_stopped": self.collection_stopped}
            if records["environment_observations"]:
                payload["environment_observations"] = records["environment_observations"]
            if self.records:
                payload["failure_records"] = self.records
            if self.subtests:
                payload["subtests"] = self.subtests
            if records["git_errors"]:
                payload["git_errors"] = records["git_errors"]
            with _open(destination, "w", encoding="utf-8") as handle:
                _dump(payload, handle)
            # Keep lifecycle metadata separate from the released progress bytes.
            with _open(str(destination) + ".capture-active.json", "w", encoding="utf-8") as handle:
                _dump(self.capture_active, handle)
    del _environment, _capture
class _Capture:
    @pytest.hookimpl(hookwrapper=True, tryfirst=True)
    def pytest_load_initial_conftests(self, early_config):
        if getattr(early_config.known_args_namespace, "capture", None) == "fd":
            early_config.known_args_namespace.capture = "sys"
        yield
class _Loaded:
    def pytest_sessionfinish(self, session):
        found, inside, complete = {}, {}, True
        try:
            import sysconfig
            def real(path):
                return os.path.normcase(os.path.realpath(path))
            def within(path, top):
                # below top, with no installed packages' folder between: an environment inside the tree is not it
                if not (path == top or path.startswith(top.rstrip(os.sep) + os.sep)):
                    return False
                return not {"site-packages", "dist-packages"} & set(path[len(top):].split(os.sep))
            tree, std = real(os.getcwd()), real(sysconfig.get_paths()["stdlib"])
            for name, module in sorted(list(sys.modules.items()), key=lambda item: item[0]):
                if module is None:
                    continue
                try:
                    try:   # never through the module's own attributes: a lazily loaded one would load now
                        attributes = object.__getattribute__(module, "__dict__")
                    except AttributeError:
                        continue
                    path = attributes.get("__file__")
                    if not isinstance(path, str) or not path:
                        continue
                    here = real(path)
                    if within(here, tree):
                        if len(inside) >= limit:
                            complete = False
                            break
                        # Preserve the directory entry's spelling for source-inventory
                        # vetoes; module identity comparisons normalize both operands.
                        inside[name] = os.path.relpath(os.path.realpath(path), os.path.realpath(os.getcwd())).replace(os.sep, "/")
                        continue
                    if within(here, std):
                        continue
                    if len(found) >= limit:
                        complete = False
                        break
                    found[name] = os.path.realpath(path)
                except Exception:
                    complete = False
        except Exception:
            complete = False
        try:
            with open(loaded, "w", encoding="utf-8") as handle:
                json.dump({"modules": found, "inside": inside, "complete": complete}, handle)
        except Exception:
            pass
_counted = _Counted()
sys.path[:0] = [p for p in entries if p]
# Read the plugin entry points on the search path pytest itself loads them from (the repository's entries included);
# only distribution metadata is read here, no plugin is imported.
try:
    from importlib import metadata
    try:
        plugins = metadata.entry_points(group="pytest11")
    except TypeError:  # Python 3.8 and 3.9: a dict of groups
        plugins = metadata.entry_points().get("pytest11", ())
    if any(plugin.name == "xdist" for plugin in plugins):
        # Before the "--" that ends the options (the test ids follow it), still after the repository's own options.
        end = args.index("--") if "--" in args else len(args)
        args[end:end] = ["-n0", "--dist=no"]
except Exception:  # no importlib.metadata (Python 3.7): the repository's options stand as they are
    pass
sys.exit(pytest.main(args, plugins=[_counted, _Capture(), _Loaded()]))
'''.replace("NETWORK_OFF", repr(SAID["network_off"])).replace("_G6_CAPTURE_NONCE", repr(_IMPORT_NONCE))
_BOOT = confine.CHILD_PRELUDE + _BOOT

# Ordinary execution keeps its original bootstrap and progress schema. Only
# the isolated collect-only child writes this separate advisory report.
_COLLECTION_BOOT = _BOOT.replace('import pytest\n', '''import pytest
# Runtime context captured before any repository path or code is admitted.
_g6_compiler_runtime = {"python": sys.executable, "paths": list(sys.path)}
''', 1).replace('args = sys.argv[9:]\n', '''_g6_collection_repo = sys.argv.pop(9)
args = sys.argv[9:]
''').replace('        status = getattr(session, "exitstatus", None)\n', '''        status = getattr(session, "exitstatus", None)
        import os, types, pytest
        from _pytest.unittest import TestCaseFunction
        # The parent supplies the reviewed repository explicitly. pytest may
        # choose an ancestor root, and hooks may change the working directory.
        repository = globals().get("_g6_collection_repo")
        report_root = repository or self.rootdir
        names = {}
        for item in session.items:
            node = item.nodeid
            if repository:
                path, separator, selection = node.partition("::")
                path = os.path.relpath(os.path.realpath(os.path.join(self.rootdir, path)),
                                       repository).replace(os.sep, "/")
                if path == ".." or path.startswith("../") or os.path.isabs(path):
                    report_root = ""  # an unreadable selection cannot establish absence
                node = path + separator + selection
            names[item.nodeid] = node
        def identity(code):
            import hashlib
            def pack(value):
                if isinstance(value, types.CodeType):
                    return ["code", [pack(getattr(value, field, b"")) for field in (
                        "co_code", "co_consts", "co_names", "co_varnames", "co_freevars", "co_cellvars",
                        "co_argcount", "co_posonlyargcount", "co_kwonlyargcount", "co_nlocals",
                        "co_stacksize", "co_flags", "co_name", "co_qualname", "co_exceptiontable")]]
                if isinstance(value, (tuple, frozenset)):
                    items = [pack(item) for item in value]
                    if isinstance(value, frozenset):
                        items.sort(key=lambda item: json.dumps(item, ensure_ascii=True))
                    return [type(value).__name__, items]
                return [type(value).__name__, repr(value)]
            return hashlib.sha256(json.dumps(pack(code), ensure_ascii=True).encode("utf-8")).hexdigest()
        bodies, codes = {}, {}
        for item in session.items:
            try:
                if type(item) not in (pytest.Function, TestCaseFunction):
                    continue
                obj = getattr(item, "obj", None)
                if type(obj) is types.MethodType:
                    obj = obj.__func__
                if type(obj) is not types.FunctionType:
                    continue
                # No unwrapping: __wrapped__ may name a body pytest never calls.
                if obj.__name__ != getattr(item, "originalname", None):
                    continue
                code = obj.__code__
                if not os.path.isabs(code.co_filename):
                    continue
                file = os.path.realpath(code.co_filename)
                if repository:
                    file = os.path.relpath(file, repository).replace(os.sep, "/")
                    if file == ".." or file.startswith("../") or os.path.isabs(file):
                        continue
                # A standalone producer can retain an absolute identity; only
                # the reader, given the reviewed root, may make it relative.
                bodies[names[item.nodeid]] = {"file": file, "line": code.co_firstlineno}
                codes[names[item.nodeid]] = identity(code)
            except Exception:
                pass
        report = {"nodes": list(names.values()), "root": report_root,
                  "exit": int(status) if status is not None else None}
        if globals().get("_g6_compiler_runtime"):
            report["compiler_runtime"] = _g6_compiler_runtime
        if bodies:
            report["bodies"] = bodies
            report["codes"] = codes
        with open(counted + ".collection.json", "w", encoding="utf-8") as handle:
            json.dump(report, handle)
''')


def _untracked(repo: Path) -> list[str]:
    """The files git lists as untracked and not ignored (a nested repository as its folder)."""
    return _paths(_git(repo, "ls-files", "--others", "--exclude-standard", "-z"))


def _digest(path: Path) -> str:
    """The bytes of a file, read in blocks; a nested repository's own ``snapshot`` (without its untracked files; a folder
    git lists whole never comes here: ``snapshot`` hashes every file in it); "" when nothing is there, or for a plain
    folder, whose files git lists on their own. A file or repository that cannot be read, or a thing that is there and is
    no file, reads "unreadable" before and after alike, so a change to it is not seen."""
    try:
        component_process.checkpoint()
        if path.is_dir():
            if not (path / ".git").exists():  # never ask git from a plain folder: it would answer for the parent
                return ""
            return hashlib.sha256(json.dumps(sorted(snapshot(path, ()).items())).encode("utf-8")).hexdigest()
        if not path.is_file():      # a thing that is there and is no file (a pipe) is not read, and never reads as nothing
            return "unreadable" if os.path.lexists(path) else ""
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                component_process.checkpoint()
                digest.update(block)
        component_process.checkpoint()
        return digest.hexdigest()
    except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
        raise
    except (OSError, RepoRefused):
        return "unreadable"


def snapshot(repo: Path, untracked: list[str] | tuple[str, ...] | None = None) -> dict[str, str]:
    """What a run may not change, as git sees it: HEAD, the index (the staged files), git's assume-unchanged and
    skip-worktree marks, and the bytes (``_digest``) of every tracked file that differs from the index (a deleted one
    reads "") or from HEAD's tree by content (``_private``: whatever an entry written into the index says; the review
    of VS-4), of every file so marked (git's own diff skips them; review M4), and of each of ``untracked`` (default:
    the untracked files that are not ignored now; ``run`` passes the ones that existed before it, review I7). Also,
    as git cannot see them, each submodule folder git does not look into (``_gitlinks``), and each folder git lists
    whole as untracked (one holding a repository of its own, or a ``.git`` file), as G6 hashes it
    (``_submodule``: every file in it, untracked and ignored ones included). A repository holding a submodule that was
    set up is refused (``G6_E_GIT_SUBMODULE_REFUSED``: git would run inside it under its own config, review B2-C1),
    before a run and after one alike. Ignored files elsewhere, and files created after ``untracked`` was read, are not
    part of it. Raises ``RepoRefused`` when git cannot read the repository."""
    marks, index = _git(repo, "ls-files", "-v", "-z"), _git(repo, "ls-files", "--stage", "-z")
    gitlinks = _gitlinks(repo, index)
    head = _git(repo, "rev-parse", "--verify", "-q", "HEAD", ok=(0, 1))
    found = {_HEAD: hashlib.sha256(head).hexdigest(),
             _INDEX: hashlib.sha256(index).hexdigest(), _MARKS: hashlib.sha256(marks).hexdigest()}
    # ``ls-files -v``: a lowercase tag is assume-unchanged, "S" skip-worktree.
    linked: dict[Path, bool] = {}
    held = [_index_path(repo, rel, linked) for tag, rel in _tagged(marks) if tag[:1].islower() or tag[:1] == "S"]
    # The review of VS-4: what differs from HEAD's tree by content, through a private index, so no entry written into
    # the repository's own index keeps a changed file's bytes out of the snapshot (receipts bind the bytes that ran);
    # and each file the index holds that HEAD does not, a staged one, as before.
    diffed, others = _private(repo, head.decode().strip(), ("diff", "--name-only", "-z", "--no-renames",
                                                             "--no-textconv"),
                              ("ls-files", "--others", "--exclude-standard", "-z"))
    staged = (set(_paths(others)) & {rel for _, rel in _entries(index)}) | _tracked_new(
        repo, head.decode().strip())   # a file force-added under an ignored path too (F4)
    budget = {"files": 0, "bytes": 0, "until": time.monotonic() + SUBMODULE_HASH_S}
    for rel in (*_paths(_git(repo, "diff", "--name-only", "-z")), *_paths(diffed), *sorted(staged), *held,
                *(_untracked(repo) if untracked is None else untracked)):
        path = _disk(repo, rel)    # read where git looks (``_on_disk``); one G6 cannot open by its name reads as unread
        if path is not None and rel.endswith("/"):
            # a folder git lists whole and never looks into (a repository of its own, a ``.git`` file): hashed as a
            # submodule's folder is, every file in it, or said to be not hashed (review revmaskfu2a, finding 1)
            found[_SUBMODULE + rel] = _submodule(repo, rel, budget)
            continue
        found[rel] = _digest(path) if path is not None else "unreadable"
    for rel in gitlinks:
        found[_SUBMODULE + rel] = _submodule(repo, rel, budget)
    return found


#: A snapshot's key for a submodule folder git does not look into, before its path.
_SUBMODULE = "\0submodule\0"


class _OverCap(Exception):
    """A submodule folder holds more than one snapshot may hash."""


def _submodule(repo: Path, rel: str, budget: dict) -> str:
    """The SHA-256 of a submodule folder git does not look into: every file and link in it, untracked and ignored ones
    included (but not ``__pycache__`` folders, the bytecode Python writes as the code runs), by sorted path, with each
    file's bytes and each link's own text, never followed (nor is a link on the way to the folder); "" when nothing is
    there. ``NOT_HASHED`` and why, never a hash of part of it, when this
    snapshot's submodule folders together (``budget``) hold more than ``COPY_MAX_FILES`` files or ``COPY_MAX_BYTES``
    bytes, take longer than ``SUBMODULE_HASH_S`` seconds, or cannot be read. The folders are looked at where git looks
    (``_on_disk``), and what the digest is of names the folder by the name git gave."""
    named, parts = PurePosixPath(rel).parts, PurePosixPath(_on_disk(rel)[0]).parts
    top = repo.joinpath(*parts)
    entries: list[tuple[str, str, str]] = []

    def counted(size: int) -> None:
        component_process.checkpoint()
        budget["bytes"] += size
        if budget["bytes"] > COPY_MAX_BYTES:
            raise _OverCap(HASH_BYTES.format(n=COPY_MAX_BYTES))
        if time.monotonic() >= budget["until"]:
            raise _OverCap(HASH_TIME.format(n=SUBMODULE_HASH_S))

    def failed(error: OSError) -> None:
        raise error

    try:
        for end in range(1, len(parts) + 1):
            here = repo.joinpath(*parts[:end])
            if _linked(here):
                return hashlib.sha256(json.dumps(["link", "/".join(named[:end]), os.readlink(here)]).encode()).hexdigest()
        if not top.is_dir():
            return _digest(top)
        for folder, dirs, files in os.walk(top, onerror=failed):
            here = Path(folder)
            names = sorted(files) + sorted(name for name in dirs if _linked(here / name))
            # review I2: the bytecode Python writes when the code runs is not the folder's content (a .pyc elsewhere,
            # which Python can load in place of a source, still is)
            dirs[:] = sorted(name for name in dirs if not _linked(here / name) and name != "__pycache__")
            for name in names:
                path = here / name
                budget["files"] += 1
                if budget["files"] > COPY_MAX_FILES:
                    raise _OverCap(HASH_FILES.format(n=COPY_MAX_FILES))
                counted(0)
                key = path.relative_to(top).as_posix()
                if _linked(path):
                    entries.append((key, "link", os.readlink(path)))
                elif not stat.S_ISREG(os.lstat(path).st_mode):
                    entries.append((key, "other", ""))
                else:
                    digest = hashlib.sha256()
                    with open(path, "rb") as handle:
                        for block in iter(lambda: handle.read(1 << 20), b""):
                            counted(len(block))
                            digest.update(block)
                    entries.append((key, "file", digest.hexdigest()))
    except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
        raise
    except _OverCap as cap:
        return NOT_HASHED + str(cap)
    except OSError as exc:
        where = (Path(exc.filename).relative_to(repo).as_posix() if exc.filename and _within(repo, Path(exc.filename))
                 else shown_name(rel))
        return NOT_HASHED + HASH_UNREADABLE.format(path=where)
    return hashlib.sha256(json.dumps(sorted(entries)).encode("utf-8")).hexdigest()


def submodules_not_hashed(found: dict[str, str]) -> dict[str, str]:
    """The submodule folders a ``snapshot`` did not hash (``_submodule``), path to why: a change there is not seen. Each
    path is the name git gave (a ``GitName`` of the bytes the snapshot's key holds)."""
    return {GitName(_raw(key[len(_SUBMODULE):])): value[len(NOT_HASHED):] for key, value in found.items()
            if key.startswith(_SUBMODULE) and value.startswith(NOT_HASHED)}


def _moved(before: dict[str, str], after: dict[str, str]) -> list[str]:
    # PENDING copy: the name for _MARKS is a proposal (the fix pass after the review of Tasks 4-5).
    names = {_HEAD: "the commit checked out (HEAD)", _INDEX: "the staged files (the index)",
             _MARKS: "git's assume-unchanged and skip-worktree marks"}

    def name(key: str) -> str:    # what changed, as text: a name git gave by its one rule
        if key.startswith(_SUBMODULE):
            return SAID["submodule_name"].format(path=shown_name(key[len(_SUBMODULE):]))
        return names.get(key) or shown(key)

    def differs(key: str) -> bool:
        # review I2: a folder G6 did not hash on either side is not hashed (submodules_not_hashed), never changed
        if key.startswith(_SUBMODULE) and any(str(side.get(key, "")).startswith(NOT_HASHED) for side in (before, after)):
            return False
        return before.get(key) != after.get(key)

    return [name(key) for key in sorted(set(before) | set(after)) if differs(key)]


def child_env(scratch: Path, *, network: bool) -> dict[str, str]:
    """The tests' whole environment: a few system variables, HOME and the temp folders in ``scratch``, the paid-model
    block, and (network refused) HTTP proxies that point nowhere except for this machine. Nothing else of the caller's."""
    env = {key: os.environ[key] for key in _KEEP if os.environ.get(key)}
    home = str(scratch)
    env.update(HOME=home, USERPROFILE=home, TMP=home, TEMP=home, TMPDIR=home, **_MODEL_BLOCK)
    if not network:
        env.update(dict.fromkeys(_PROXIES, _NOWHERE))
        env.update(NO_PROXY="localhost,127.0.0.1,::1", no_proxy="localhost,127.0.0.1,::1")
    return env


#: The setting, in G6's own environment only, that names the Python for a repository's tests: a full path the person
#: chose (a Poetry or conda environment, or a system Python holding the dependencies). No request names it: an agent
#: cannot point G6 at an interpreter.
REPO_PYTHON = "G6_REPO_PYTHON"
REPO_PYTHON_INVALID = "G6_E_REPO_PYTHON_INVALID"
#: How a Python's file is named: python, python3, python3.11, python.exe, pypy3.
_PYTHON_NAME = re.compile(r"(?:python|pypy)[0-9.]*(?:\.exe)?", re.IGNORECASE)


def _chosen_python() -> str:
    """The Python ``REPO_PYTHON`` names ("" when it is not set, or set to nothing), or a refusal
    (``G6_E_REPO_PYTHON_INVALID``) when it names none: not a full path, nothing there, not a file this user may run, or
    a file not named as a Python is. Never a quiet fall back to another interpreter."""
    value = (os.environ.get(REPO_PYTHON) or "").strip()
    if not value:
        return ""
    path = Path(value)
    problem = ("is not a full path" if _control(value) or not path.is_absolute() else
               "names no file" if not path.is_file() else
               "names a file this user cannot run" if not os.access(path, os.X_OK) else
               "names a file that is not named as a Python (python, python3, python3.11, ...)"
               if not _PYTHON_NAME.fullmatch(path.name) else "")
    if problem:
        raise RepoRefused(REPO_PYTHON_INVALID, SAID["repo_python"].format(setting=REPO_PYTHON, problem=problem,
                                                                          value=value))
    return value


#: The setting, in G6's own environment only, that names the variables a repository's tests need (a JSON object of
#: names to text: qutebrowser's ``QUTE_QT_WRAPPER``, say). G6's bootstrap sets them in the test process before pytest
#: and the repository are imported; the operating system's boundary passes nothing else of G6's environment on.
REPO_ENV = "G6_REPO_ENV"
REPO_ENV_INVALID = "G6_E_REPO_ENV_INVALID"
#: Names the setting may not give: they could change the interpreter, the runner, the libraries loaded, G6's own
#: settings, or where the run may write; and every name G6's own environment for the tests sets (``child_env``: the
#: paid-model block, whose dummy key no real one may replace, and the proxies that point nowhere; review M2).
_RUNNER_NAMES = re.compile(r"(?:PYTHON|LD_|DYLD_|PYTEST_|G6_|COV_CORE_|TMP).*|PATH|HOME|USERPROFILE|TEMP",
                           re.IGNORECASE)
_G6_SETS = frozenset(name.upper() for name in (*_MODEL_BLOCK, *_PROXIES, "NO_PROXY"))


def _runner_name(name: str) -> bool:
    """Whether the setting may not give ``name`` (``_RUNNER_NAMES``, ``_G6_SETS``, or not a name at all)."""
    return not name or "=" in name or "\0" in name or bool(_RUNNER_NAMES.fullmatch(name)) or name.upper() in _G6_SETS
#: A writable folder Hypothesis keeps its database in (it would write ``.hypothesis`` beside the tests, in a
#: repository a confined run keeps read only): the run's own, unless the setting names one.
HYPOTHESIS_STORAGE = "HYPOTHESIS_STORAGE_DIRECTORY"


def _repo_env() -> dict[str, str]:
    """The variables ``REPO_ENV`` names ({} when it is not set, or set to nothing), or a refusal
    (``G6_E_REPO_ENV_INVALID``) that names no value: not a JSON object of names to text, a value holding a NUL, or a
    name that is empty, holds ``=`` or a NUL, or could change the runner (``_RUNNER_NAMES``)."""
    raw = os.environ.get(REPO_ENV) or ""
    if not raw.strip():
        return {}
    try:
        found = _decode_json(raw)
    except (ValueError, RecursionError, MemoryError):
        found = None
    if not isinstance(found, dict) or not all(isinstance(key, str) and isinstance(value, str)
                                              for key, value in found.items()):
        problem = "is not a JSON object of variable names to text"
    elif any("\0" in value for value in found.values()):
        problem = "gives a value that holds a NUL character"
    else:
        refused = sorted(repr(name) for name in found if _runner_name(name))
        problem = "may not set " + ", ".join(refused) if refused else ""
    if problem:
        raise RepoRefused(REPO_ENV_INVALID, SAID["repo_env"].format(setting=REPO_ENV, problem=problem))
    return found


def _digests(values: dict[str, str]) -> dict[str, str]:
    """Each variable's name with the SHA-256 of its value, never the value (it may be a secret)."""
    return {name: hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest()
            for name, value in sorted(values.items())}


def _environment_of(python: str) -> tuple[str, ...]:
    """The virtual environment ``python`` belongs to (the folder holding its ``pyvenv.cfg``, beside it or above its
    ``bin``), which a confined run reads too: ``confine.interpreter_paths`` takes an environment made from the Python
    running G6, whose ``python`` links to that same file, for G6's own interpreter and leaves its folder out."""
    folder = Path(python).parent   # never resolved: an environment's python is a link to its base interpreter
    for cfg in (folder / "pyvenv.cfg", folder.parent / "pyvenv.cfg"):
        if cfg.is_file():
            return (os.path.realpath(cfg.parent),)
    return ()


def interpreter(repo: Path) -> str:
    """The Python that runs the repository's tests: the one ``G6_REPO_PYTHON`` names in G6's own environment
    (``_chosen_python``: a refusal when it names none), else the repository's own virtual environment (``.venv`` or
    ``venv`` at its top), else the one running G6 (``python`` on PATH in a frozen build, which has no interpreter of
    its own). Either of the first two only when each folder a confined run of it reads is one G6 opens
    (``_opened``); else a refusal before anything is copied or run."""
    chosen = _chosen_python()
    if chosen:   # the folder the person named, and its environment; never what its pyvenv.cfg names
        folder = Path(chosen).parent
        named = folder.parent if os.name == "posix" and folder.name == "bin" else folder
        return _opened(repo, chosen, f"the Python {REPO_PYTHON} names", own=(str(named), *_environment_of(chosen)))
    for folder in (".venv", "venv"):
        for exe in (repo / folder / "Scripts" / "python.exe", repo / folder / "bin" / "python"):
            if exe.is_file():
                return _opened(repo, str(exe), f"the repository's own {folder}")
    if getattr(sys, "frozen", False) or not sys.executable:
        return "python"
    return sys.executable


def _linked_to_g6(python: str) -> str:
    """The file ``python`` and the Python running G6 both are, through links, when it is that file (``confine._key``)
    at another path, in an environment of its own other than G6's (the folder holding its ``pyvenv.cfg`` is not
    ``sys.prefix``, or G6 runs from a base installation); else "". ``confine.interpreter_paths`` takes such a Python
    for G6's own and binds G6's folders in place of its environment's, so a confined run of it cannot start: refused
    before anything runs (L1, the owner's decision; confine is fixed in the post-launch issuance window). G6 installed
    in that environment itself (the same path), and a link to the same file with no environment, are not refused."""
    if not sys.executable:
        return ""
    exe = find_program(python) or python
    if confine._key(exe) != confine._key(sys.executable):
        return ""
    if os.path.normcase(os.path.abspath(python)) == os.path.normcase(os.path.abspath(sys.executable)):
        return ""
    environment = _environment_of(python)
    if not environment:
        return ""
    own = os.path.normcase(os.path.realpath(sys.prefix))
    if os.path.normcase(environment[0]) != own or sys.prefix == sys.base_prefix:
        return os.path.realpath(exe)
    return ""


#: A folder that holds a Python's standard library: a base installation (CPython's, on POSIX or Windows, or a source
#: build's; PyPy's).
_STANDARD_LIBRARY = ("Lib/os.py", "lib*/python3*/os.py", "lib*/pypy3*/os.py", "lib-python/3*/os.py")


def _opened(repo: Path, python: str, what: str, own: tuple[str, ...] = ()) -> str:
    """``python``, when each folder its confined run reads besides the repository (``confine.interpreter_paths``: the
    base installation the environment's ``pyvenv.cfg`` names, and the environment's folder, its links followed; and
    ``_environment_of``) is inside the repository, one G6's own interpreter reads, one of ``own`` (the folder the
    person's setting names, and its environment), or holds a Python's standard library. Else a refusal
    (``G6_E_REPO_PYTHON_INVALID``),
    with nothing run: the boundary binds those folders, read only, so a ``home`` the repository (or the patch) writes
    in a ``pyvenv.cfg`` would open any folder of the person's to the tests (reviewer B's critical item)."""
    linked = _linked_to_g6(python)
    if linked:
        raise RepoRefused(REPO_PYTHON_INVALID, SAID["repo_linked"].format(python=what, file=linked,
                                                                          setting=REPO_PYTHON))

    def key(path: str) -> str:
        return os.path.normcase(os.path.realpath(path))

    top = key(str(repo))
    opened = {key(path) for path in (*(confine.interpreter_paths(sys.executable) if sys.executable else ()), *own)}
    for folder in dict.fromkeys([*confine.interpreter_paths(python), *_environment_of(python)]):
        here = key(folder)
        if (here == top or here.startswith(top.rstrip(os.sep) + os.sep) or here in opened
                or any(any(Path(here).glob(pattern)) for pattern in _STANDARD_LIBRARY)):
            continue
        raise RepoRefused(REPO_PYTHON_INVALID, SAID["repo_reads"].format(python=what, folder=folder,
                                                                         setting=REPO_PYTHON))
    return python


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
#: A source location in a traceback: native style (and a syntax error's), or pytest's ``path:line: ...``.
_PLACE = re.compile(r'File "([^"\n]+\.py)", line \d+|^(\S[^\n]*?\.py):\d+: ', re.MULTILINE)
#: Folders inside a repository that hold other people's code: an installed package is not the repository's own.
_THEIRS = frozenset({"site-packages", "dist-packages"})
_ENVIRONMENTS = frozenset({".venv", "venv", ".tox", ".nox"})


def _module_here(name: str, roots: tuple[Path, ...], *, context: dict | None = None) -> bool:
    """Resolve the complete name without executing packages; roots define ownership, not import precedence.

    Real collections supply the child's paths and already loaded parents at the import failure. PathFinder
    then applies regular-package precedence over namespace portions across that whole path. Explicit roots
    remain the search path for legacy callers that supply their own collection evidence.
    """
    if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", name):
        return False
    paths = context.get("paths", []) if context is not None else [str(root) for root in roots]
    loaded = context.get("modules", {}) if context is not None else {}
    try:
        parts = name.split('.')
        for index, part in enumerate(parts):
            previous = loaded.get('.'.join(parts[:index + 1]))
            if previous is not None:
                origin, paths = previous.get("origin"), previous.get("paths", [])
            else:
                spec = importlib.machinery.PathFinder.find_spec(part, paths)
                if spec is None:
                    return False
                origin, paths = spec.origin, list(spec.submodule_search_locations or ())
            if origin and not any(_file_here(origin, root.resolve()) for root in roots):
                return False
            if index < len(parts) - 1 and not paths:
                return False
        return bool(origin or any(_file_here(path, root.resolve()) for path in paths for root in roots))
    except (OSError, ValueError, ImportError):
        return False


def _file_here(name: str, repo: Path) -> bool:
    """Whether a file a traceback names is the repository's own: inside it, and not in an installed package or a
    virtual environment it holds."""
    path = Path(name)
    try:
        rel = (path if path.is_absolute() else repo / path).resolve().relative_to(repo)
    except (OSError, ValueError, RuntimeError):
        return False
    parts = tuple(part.casefold() for part in rel.parts) if os.name == "nt" else rel.parts
    return not (_THEIRS & set(parts) or parts[:1] and parts[0] in _ENVIRONMENTS)


def _exact_path_exists(path: Path, root: Path) -> bool:
    """Check real entry spelling below an owned root on case-insensitive disks."""
    here = root
    for part in path.relative_to(root).parts:
        try:
            with os.scandir(here) as entries:
                if not any(entry.name == part for entry in entries):
                    return False
        except (FileNotFoundError, NotADirectoryError):
            return False
        here /= part
    return here.exists()


def _absent_module_here(name: str, repo: Path, context: dict) -> bool | None:
    """Whether standard module-file candidates are absent on an owned child search path.

    An import path removed by repository code is not a file deletion. Resolve
    parent packages in the frozen search context before testing any candidates.
    Namespace portions include a possibly removed package __init__.
    """
    paths, loaded = context["paths"], context["modules"]
    parts = name.split(".")
    try:
        for index, part in enumerate(parts[:-1]):
            parent = loaded.get(".".join(parts[:index + 1]))
            if parent is not None:
                origin, paths = parent.get("origin"), parent.get("paths", [])
            else:
                spec = importlib.machinery.PathFinder.find_spec(part, paths)
                if spec is None:
                    return False
                origin, paths = spec.origin, list(spec.submodule_search_locations or ())
            if origin and not _file_here(origin, repo):
                return False
        owned = [Path(path) / parts[-1] for path in paths if _file_here(path, repo)]
        candidates = [Path(str(path) + suffix) for path in owned for suffix in importlib.machinery.all_suffixes()]
        candidates += [path / ("__init__" + suffix) for path in owned
                       for suffix in importlib.machinery.all_suffixes()]
        return bool(candidates) and not any(_exact_path_exists(path, repo) for path in candidates)
    except (OSError, ValueError, ImportError):
        return None


def _blame(problem: ElementTree.Element, repo: Path, roots: tuple[Path, ...], *, collection: bool,
           context: dict | None = None, facts: dict | None = None) -> str:
    """Read import facts only from the parent-bound first-failure capture.

    An unresolved name certifies absent module-file candidates on the child's
    repository search path. The other tree's owned load and the parent's diff
    decide whether this is a deletion. Display text supplies neither import nor
    custody facts. Non-import collection failures keep their previous file rule.
    """
    def diagnostic() -> str:
        # Only the process's diagnostic file/body class; a check_error reason
        # prevents this location from granting stale or defect authority.
        if not collection:
            return "inside"
        text = _ANSI.sub("", f"{problem.get('message') or ''}\n{problem.text or ''}")
        places = list(_PLACE.finditer(text))
        if not places:
            return ""
        return "inside" if _file_here(places[-1].group(1) or places[-1].group(2), repo) else "outside"

    facts = facts if facts is not None else {}
    if context and context.get("complete") is True and "failure" not in context:
        # A complete, launch-bound legacy envelope retains its process diagnostic.
        # It supplies no exception type or import ownership, regardless of its text.
        facts.update(importing=True, reason="check_error", legacy=True)
        return "inside"
    if not context or context.get("complete") is not True or not context.get("failure", {}).get("kind"):
        facts.update(importing=True, reason="check_error")
        return ""
    failures = context.get("failures")
    if failures is None:  # older bound structured captures (never text-only captures)
        failures = [context] if context["failure"]["kind"] in ("ModuleNotFoundError", "ImportError") else []
    facts["importing"] = bool(failures)
    if failures:
        decisions, unresolved = set(), set()
        for captured in failures:
            failure = captured.get("failure", {})
            module, path = failure.get("name"), failure.get("path")
            if (captured.get("complete") is not True
                    or failure.get("kind") not in ("ModuleNotFoundError", "ImportError")
                    or type(module) is not str or not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", module)
                    or path is not None and (type(path) is not str or not Path(path).is_absolute())):
                facts["reason"] = "check_error"
                return diagnostic()
            namespace = captured.get("modules", {}).get(module, {})
            child = failure.get("from_name")
            if (namespace and not namespace.get("origin") and namespace.get("paths")
                    and type(child) is str and re.fullmatch(r"[A-Za-z_]\w*", child)):
                # The bytecode operand and frozen namespace search paths identify
                # pkg.mod without interpreting an exception's printed wording.
                module += "." + child
            if path:
                blame = "inside" if _file_here(path, repo) else "outside"
            else:
                owned = _module_here(module, roots, context=captured)
                namespace = captured.get("modules", {}).get(module, {})
                if owned and not (namespace and not namespace.get("origin") and namespace.get("paths")):
                    blame = "inside"
                else:
                    absent = _absent_module_here(module, repo, captured)
                    if absent is None:
                        facts["reason"] = "check_error"
                        return diagnostic()
                    blame = "unresolved" if absent else "outside"
                    if absent:
                        unresolved.add(module)
            decisions.add(blame)
        # Several distinct roots cannot borrow each other's ownership. Even an
        # unresolved name that later proves deleted cannot overrule an outside root.
        if len(decisions) > 1:
            facts["reason"] = "check_error"
            return ""
        if unresolved:
            facts["unresolved"] = sorted(unresolved)
        if decisions <= {"outside", "unresolved"}:
            facts["reason"] = "environment"
            return "unresolved" if unresolved else "outside"
        return "inside"
    return diagnostic()


def _failure_records(counted: Path) -> dict[str, list[dict[str, str]]]:
    """The bootstrap's typed failure records (``_Counted.record``), by node id; {} when its file is missing, cannot be
    read or does not hold them in their declared type."""
    try:
        raw = _decode_json(counted.read_text(encoding="utf-8"), object_pairs_hook=_report_object)
    except (OSError, ValueError, RecursionError, MemoryError):
        return {}
    records = raw.get("failure_records") if type(raw) is dict else None
    return records if REPORT_FIELDS["failure_records"].accepts(records) else {}


def _placed(record: dict[str, str], repo: Path, roots: tuple[Path, ...]) -> str:
    """``_blame``'s answer for one failed report, read from its typed record (``_Counted.record``) in place of the
    report's text: the module an import error names decides first; a failure in a test that ran is "inside"; a
    collection error is placed by the file the record names, and is "" when it names none."""
    if record["module"]:
        return "inside" if _module_here(record["module"], roots) else "outside"
    if record["when"] != "collect":
        return "inside"
    if not record["file"]:
        return ""
    return "inside" if _file_here(record["file"], repo) else "outside"


def _diagnostic_blame(problem: ElementTree.Element, repo: Path, roots: tuple[Path, ...], *, collection: bool) -> str:
    """Released unbound report placement, for diagnostics only. Import authority still needs _import_capture."""
    text = _ANSI.sub("", f"{problem.get('message') or ''}\n{problem.text or ''}")
    raised = re.findall(r"^(?:E\s+)?((?:[A-Za-z_]\w*\.)*[A-Za-z_]\w*(?:Error|Exception)): (.*)$",
                        text, re.MULTILINE)
    if raised and raised[-1][0].rpartition(".")[2] in ("ModuleNotFoundError", "ImportError"):
        named = re.search(r"No module named '([\w.]+)'|cannot import name .*? from (?:partially initialized module )?"
                          r"'([\w.]+)'|while importing ([\w.]+)", raised[-1][1])
        module = next((group for group in named.groups() if group), "") if named else ""
        if module:
            return "inside" if _module_here(module, roots) else "outside"
    if not collection:
        return "inside"
    places = list(_PLACE.finditer(text))
    if not places:
        return ""
    return "inside" if _file_here(places[-1].group(1) or places[-1].group(2), repo) else "outside"


def _junit_case(node: str) -> tuple[str, str]:
    """The testcase pytest's JUnit report writes for node id ``node`` (its ``mangle_test_address``): the file's path
    dotted, less ``.py``, then the classes, as ``classname``; the last name, its parameters kept whole, as ``name``.
    Two node ids can share one (``a/b.py::t`` and ``a.b.py::t``): their records are then read together."""
    path, bracket, params = node.partition("[")
    names = path.split("::")
    names[0] = re.sub(r"\.py$", "", names[0].replace("/", "."))
    names[-1] += bracket + params
    return ".".join(names[:-1]), names[-1]


def _junit_prefix(keys: Iterable[tuple[str, str]], cases: Iterable[tuple[str, str]]) -> str | None:
    """The prefix the run's ``--junit-prefix`` put before every testcase's classname, read from the report itself: the
    one prefix (none, "", among them) that puts every record's testcase in the report, the candidates being none and
    each part before ``.classname`` (or the whole classname of a collection error's testcase, whose own is empty).
    ``None`` when the prefix is unknown: no candidate fits, or more than one does (``ci/test_a.py`` beside
    ``test_a.py`` under prefix ``ci``), and then no record binds to any testcase."""
    keys, cases = set(keys), set(cases)
    found = {""}
    for cls, name in keys:
        found |= {case_cls if not cls else case_cls[:-len(cls) - 1] for case_cls, case_name in cases
                  if case_name == name and (not cls or case_cls.endswith("." + cls))}
    fits = [prefix for prefix in sorted(found)
            if {((f"{prefix}.{cls}" if cls else prefix) if prefix else cls, name) for cls, name in keys} <= cases]
    return fits[0] if len(fits) == 1 else None


#: The phase of one ``<failure>`` or ``<error>`` pytest's JUnit writer puts in a testcase (``LogXML``): a call's failure
#: is a ``failure``; a set-up's or tear-down's error names its phase first; a collection error is marked as one.
def _junit_phase(problem: ElementTree.Element) -> str:
    message = problem.get("message") or ""
    if problem.tag == "failure":
        return "call"
    if message == "collection failure":
        return "collect"
    for phase in ("setup", "teardown"):
        if message.startswith(f"failed on {phase} with "):
            return phase
    return ""


#: JUnit-sized limits on pytest's report (``_counts``): far above a large suite's report (150,000 tests write about
#: 7 MB and 300,000 elements; a failure's text is not cut), so no suite that passed is made impossible to pass, and
#: still a bound on what one run can make G6 hold.
JUNIT_BYTES = 1024 * 1024 * 1024
JUNIT_ELEMENTS = 10_000_000


def _import_capture(report: Path, nonce: str | None, pid: int | None, *,
                    backend: str | None = None, parent_namespace: str | None = None) -> tuple[dict, str]:
    """Bind both child artifacts to the parent's nonce and observed process identity.

    A Windows venv launcher starts the interpreter as its direct child. Accept that one hop only.
    For bubblewrap only, a different recorded pid namespace explains the host-pid
    mismatch. The run nonce and the two child artifacts must still agree; absent
    namespace evidence retains the ordinary host-pid check.
    Same-process code can imitate these values; this is not protection against that known limit.
    Fixture readers have no roots-only exemption.
    """
    if type(nonce) is not str or not nonce or type(pid) is not int or pid <= 0:
        return {}, "parent launch nonce or child pid unavailable"
    capture, receipt = Path(str(report) + ".imports.json"), Path(str(report) + ".imports-owner.json")
    try:
        owner = _decode_json(receipt.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, "startup receipt missing"
    except (OSError, ValueError):
        return {}, "startup receipt unreadable"
    if (type(owner) is not dict or owner.get("nonce") != nonce
            or type(owner.get("pid")) is not int or owner["pid"] <= 0):
        return {}, "startup owner does not match this run"
    owner_ppid = owner.get("ppid")
    if type(owner_ppid) is not int or owner_ppid <= 0:
        owner_ppid = None
    namespace = owner.get("pid_namespace")
    namespaced = (backend == "bubblewrap" and type(namespace) is str
                  and re.fullmatch(r"pid:\[[0-9]+\]", namespace) is not None
                  and type(parent_namespace) is str
                  and re.fullmatch(r"pid:\[[0-9]+\]", parent_namespace) is not None
                  and namespace != parent_namespace)
    if owner["pid"] != pid and owner_ppid != pid and not namespaced:
        return {}, "startup owner does not match this run"
    try:
        envelope = _decode_json(capture.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, "capture missing or unreadable"
    if (type(envelope) is not dict or envelope.get("nonce") != owner["nonce"]
            or type(envelope.get("pid")) is not int or envelope["pid"] != owner["pid"]):
        return {}, "capture nonce or child pid does not match this run"
    capture_ppid = envelope.get("ppid")
    if type(capture_ppid) is not int or capture_ppid <= 0:
        capture_ppid = None
    if capture_ppid != owner_ppid:
        return {}, "capture parent pid does not match startup receipt"
    if envelope.get("pid_namespace") != namespace:
        return {}, "capture pid namespace does not match startup receipt"
    def structured(context: dict) -> bool:
        failure = context.get("failure")
        return (type(failure) is dict and type(failure.get("kind")) is str
                and ("raised_kind" not in context or type(context["raised_kind"]) is str)
                and all(type(k) is str and (v is None or type(v) is str) for k, v in failure.items())
                and ("failures" not in context or type(context["failures"]) is list
                     and all(type(root) is dict and "failures" not in root and structured(root)
                             and root.get("complete") is True
                             and type(root.get("paths")) is list
                             and all(type(p) is str for p in root["paths"])
                             and valid_modules(root.get("modules")) for root in context["failures"])))

    def valid_modules(modules) -> bool:
        return type(modules) is dict and all(
            type(name) is str and type(module) is dict
            and (module.get("origin") is None or type(module["origin"]) is str)
            and type(module.get("paths")) is list and all(type(p) is str for p in module["paths"])
            for name, module in modules.items())

    imports = envelope.get("contexts")
    if type(imports) is not dict or not all(
            type(node) is str and type(context) is dict and context.get("complete") is True
            and type(context.get("paths")) is list and all(type(p) is str for p in context["paths"])
            and valid_modules(context.get("modules"))
            and (structured(context) or "failure" not in context
                 and "failures" not in context and "raised_kind" not in context)
            for node, context in imports.items()):
        return {}, "failure-point capture incomplete or unavailable"
    return imports, ""


def _counts(report: Path, repo: Path, roots: tuple[Path, ...],
            records: dict[str, list[dict[str, str]]] | None = None, *, capture_nonce: str | None = None,
            capture_pid: int | None = None, capture_backend: str | None = None,
            capture_parent_namespace: str | None = None) -> dict | None:
    """pytest's own tallies from its JUnit report, or None when it wrote none that can be read. One outcome per test
    (its ``<testcase>`` elements, by class and name: pytest writes a second one for a test that failed and then
    errored in its teardown): a failure, else an error, else a skip, else a pass (review I1; a test interrupted before
    its result also has one, with nothing in it: ``run`` takes those off the passes). Also: ``collection``, the
    collection errors, and ``placed``, those whose module or file was read; ``outside``, the failed tests whose every
    failure and error comes from outside the repository. Where those come from is read from the bootstrap's typed
    failure records (``records``: ``_placed``), each counted against the testcase its node id is written as
    (``_junit_case``, behind the run's own ``--junit-prefix``: ``_junit_prefix``), so both sides count in the report's
    identity space. A record places only the failure or error of its own phase (``_junit_phase``); every other one
    (a run whose record holds none, a prefix the report leaves unknown, a phase pytest failed without an exception,
    such as a strict XPASS) keeps its diagnostic placement. Import ownership and disposition always come from the
    launch-bound capture, ahead of typed placement; unbound diagnostic placement grants no import authority. The report
    is read with no document type (so no entity is ever expanded) and within ``JUNIT_BYTES`` and ``JUNIT_ELEMENTS``;
    past them, or unparseable, its tallies are unread (None: never a pass)."""
    try:
        root = read_xml(report, limit=JUNIT_BYTES, elements=JUNIT_ELEMENTS)
    except (OSError, ValueError):
        return None
    imports, custody_error = _import_capture(report, capture_nonce, capture_pid,
                                            backend=capture_backend, parent_namespace=capture_parent_namespace)
    contexts = {}
    for node, context in imports.items():
        # JUnit mangles a collector's path into its classname/name address, removing the .py suffix.
        contexts[_junit_address(node)] = context
        contexts[("", node)] = context
    tests: dict[tuple[str, str], list[ElementTree.Element]] = {}
    for case in root.iter("testcase"):
        key = (case.get("classname") or "", case.get("name") or "")
        tests.setdefault(key, []).extend(case)
    total = dict.fromkeys(("tests", "passed", "failures", "errors", "skipped", "collection", "placed", "outside"), 0)
    keys = {node: _junit_case(node) for node in records or {}}
    prefix = _junit_prefix(keys.values(), tests)
    reached: dict[tuple[str, str], list[dict[str, str]]] = {}
    for node, (cls, name) in keys.items() if prefix is not None else ():
        key = ((f"{prefix}.{cls}" if cls else prefix) if prefix else cls, name)
        reached.setdefault(key, []).extend(records[node])
    import_prefix = _junit_prefix((_junit_address(node) for node in imports), tests)
    if import_prefix:
        contexts = {((f"{import_prefix}.{cls}" if cls else import_prefix), name): context
                    for (cls, name), context in contexts.items()}
    unresolved, importing_failure, environment_import, unclassifiable = set(), False, False, False
    uncaptured = {}
    uncaptured_collection = False
    unclassifiable_root = False
    for key, children in tests.items():
        failures = [child for child in children if child.tag == "failure"]
        errors = [child for child in children if child.tag == "error"]
        skipped = [child for child in children if child.tag == "skipped"]
        collection = (any(child.get("message") == "collection failure" for child in errors)
                      or any(child.get("message") == "collection skipped" for child in skipped))
        total["tests"] += 1
        if not failures and not errors:
            total["skipped" if skipped else "passed"] += 1
            continue
        total["failures" if failures else "errors"] += 1
        blames = set()
        for problem in failures + errors:
            context = contexts.get(key, {})
            facts = {}
            blame = _blame(problem, repo, roots, collection=collection, context=context, facts=facts)
            importing = facts["importing"]
            phase = _junit_phase(problem)
            own = [record for record in reached.get(key, ()) if phase and record["when"] == phase]
            if not importing:
                placements = {_placed(record, repo, roots) for record in own} if own else {blame}
            elif capture_nonce is None and capture_pid is None:
                # Older diagnostic callers retain their placement, with the custody refusal below.
                placements = ({_placed(record, repo, roots) for record in own} if own else
                              {_diagnostic_blame(problem, repo, roots, collection=collection)})
            else:
                placements = {blame}
            importing_failure |= importing
            if importing and not blame and facts.get("reason") != "check_error":
                custody_error = custody_error or "no classifiable root failure-point capture"
            unresolved.update(facts.get("unresolved", []))
            environment_import |= facts.get("reason") == "environment"
            local_unknown = not context and not custody_error
            if local_unknown:
                # Scoped reasons use pytest identities, without the display-only JUnit prefix.
                known_prefix = (import_prefix if imports and import_prefix is not None else
                                prefix if records else None)
                address = key
                if known_prefix and (key[0] == known_prefix or key[0].startswith(known_prefix + ".")):
                    address = (key[0][len(known_prefix):].removeprefix("."), key[1])
                uncaptured[json.dumps(address)] = "check_error"
                uncaptured_collection |= collection
                if known_prefix is None:
                    local_unknown = False  # No unique address binding: withhold the run rather than lose the reason.
            unclassifiable |= facts.get("reason") == "check_error" and not local_unknown
            # An agreeing complete legacy capture has custody, but no
            # structured exception authority. Another unclassifiable root
            # in the same run must still fail closed.
            unclassifiable_root |= (facts.get("reason") == "check_error"
                                    and not facts.get("legacy") and not local_unknown)
            if facts.get("legacy"):
                total["legacy_import_capture"] = True
            blames.update(placements)
        total["collection"] += collection
        total["placed"] += collection and "" not in blames
        total["outside"] += bool(blames) and blames <= {"outside", "unresolved"} and (collection or "outside" in blames)
    if importing_failure and (custody_error or unclassifiable_root):
        total["import_custody_error"] = custody_error or "no classifiable root failure-point capture"
        if not custody_error and imports:
            # Private count metadata: a bound but unclassifiable exception keeps
            # its released process diagnostic, never import or defect authority.
            # Missing launch custody must instead withhold the process verdict.
            total["structured_import_capture"] = True
    if unresolved and not custody_error:
        total["unresolved_imports"] = sorted(unresolved)
    if total.get("import_custody_error") or unclassifiable:
        total["import_failure_reason"] = "check_error"
    elif environment_import and not custody_error:
        total["import_failure_reason"] = "environment"
    if uncaptured and total.get("import_failure_reason") != "check_error":
        total["import_failure_reason"] = {**uncaptured,
                                          **({"": "environment"} if environment_import else {})}
    if uncaptured_collection:
        # Run ownership alone cannot authorize an uncaptured collection failure.
        # Retain its scoped reason so other nodes cannot borrow or lose authority.
        total["import_custody_error"] = custody_error or "no classifiable root failure-point capture"
    return total


#: pytest's report of its own internal error (``Config.notify_exception``): each line of the traceback, at a line's start.
_INTERNAL_ERROR = re.compile(r"^INTERNALERROR> ", re.MULTILINE)


def _judge(exit_code: int | None, counts: dict[str, int] | None, output: str, moved: list[str]) -> str:
    """One verdict for one run. Files that changed under it decide first (nothing it reported can be trusted). Then
    the archive coder's verdict rule, restated here (the library has no coder): the time bound, pytest's exit code, and
    its own tallies, which must agree with the exit code. Refined after the review of
    Tasks 4-5:

    * collection failures and errors that all come from outside the repository are "could not be collected".
      Body failures retain their body verdict; their import disposition travels separately, so the report
      remains valid and gives the same environment/check_error classification at either phase;
    * exit 2-4 (interrupted, internal error, usage error) is "failed" when the tallies hold a failure, or a collection
      error G6 places in the repository's own code (a syntax error, a broken import of its own module); a collection
      error G6 cannot place stays "could not be collected" (I2);
    * a pass needs every test pytest meant to run (collected, less deselected: ``expected``) to have run to its end
      (``finished``); fewer, or a count that cannot be read, is "incomplete" (I3). ``run`` always sets ``expected``;
    * the owner's ruling (2026-10-29), asymmetric on purpose: an exit other than 0 and 2-5 after a session whose
      tallies hold passes, no failure or error, every test it meant to run finished, and whose own per-test record
      (``_Counted``: ``failed_ids``, ``setup_errors``) holds no failure either (the launch review's M1), is
      ``run_inconsistent``
      (not a pass, and no sign of tampering, since it cannot get a patch accepted: a GUI suite's X connection that
      fails at exit). Exit 0 with a failure, an error or fewer tests finished stays untrusted, as a tampered runner
      would show it;
    * a fatal signal before the tallies were whole is ``crashed``, by the same reasoning: it cannot get a patch accepted. That stays
      the run's verdict even with a failure on the record, since the run did not finish and a verdict of ``failed`` could be discounted
      as a failure the base has too (the failure itself survives, per check, in ``patch_review._verdicts``). A test can choose exit
      139, so ``crashed`` is no proof of a crash, and it
      needs no more: all that test gains is insufficient evidence in place of an integrity alarm, and an exit outside the signals'
      range gains it nothing;
    * exit 3 is pytest's own (an internal error) only where pytest reported one, in its ``INTERNALERROR>`` lines, which
      it always writes. Without them it is a process ended from outside pytest's session: Windows ends one that calls
      abort(), or that a signal ends unhandled, with exit 3. That is read from the run's output, never the platform."""
    # by a signal: the process's own negative code, a shell's 128 + n, a Windows exception's status, or Windows' exit 3
    # with no internal error pytest reported
    pytest_exit = exit_code in (2, 4) or (exit_code == 3 and _INTERNAL_ERROR.search(output) is not None)
    killed = exit_code is not None and (exit_code < 0 or 128 < exit_code <= 192 or exit_code >= 0xC0000000
                                        or (exit_code == 3 and not pytest_exit))
    if moved:
        return CHANGED
    if exit_code is None:
        return "timed_out"
    if counts is None and "No module named 'pytest'" in output:
        return "pytest_not_found"
    if exit_code == 5:
        return "no_tests_collected"
    if counts is None:
        return CRASHED if killed else "collection_error" if pytest_exit else "inconsistent_report"
    if counts.get("import_custody_error") and not counts.get("structured_import_capture"):
        # Another owned failure cannot lend authority to an unbound import. Body phases remain diagnostic,
        # rather than claiming a collection-only process disposition that contradicts the phase record.
        # A bound, unnamed root carries check_error separately; keep its original diagnostic verdict below.
        return "collection_error" if counts.get("collection") else "incomplete"
    bad, outside = counts["failures"] + counts["errors"], counts.get("outside", 0)
    if bad and outside == bad and counts.get("collection", bad) == bad:
        return "collection_error"
    if exit_code == 0:
        if bad or counts["passed"] <= 0:
            return "inconsistent_report"
        if "expected" in counts and (counts["expected"] is None or counts["expected"] != counts.get("finished")):
            return "incomplete"
        return PASSED
    if exit_code == 1 and bad:
        return FAILED
    if pytest_exit:
        # Errors whose culprit is not in the tally are taken as collection errors G6 cannot place (exit 2-4's usual).
        unplaced = counts.get("collection", counts["errors"]) - counts.get("placed", 0)
        return FAILED if bad - outside - unplaced > 0 else "collection_error"
    complete = "expected" not in counts or (counts["expected"] is not None
                                            and counts["expected"] == counts.get("finished"))
    # the launch review's M1: and G6's own per-test record (``_Counted``) holds no failure and no setup error either
    if (not bad and counts["passed"] > 0 and complete and not read_report(counts).failed):
        return RUN_INCONSISTENT
    return CRASHED if killed else "inconsistent_report"


def _bounded(cmd: list[str], *, cwd: Path, env: dict[str, str], timeout_s: int, log: Path,
             confined: confine.Plan | None = None, launched: dict | None = None) -> int | None:
    """Own the test tree while streaming merged output directly to its log.

    A local timeout returns None. Operator stop, an enclosing allowance or
    uncertain cleanup propagate as control failures, never test evidence.
    """
    try:
        with open(log, "wb") as sink, component_process.window(timeout_s) as running:
            try:
                # run_process owns a Popen child (or the native confined equivalent), its timeout
                # and descendant cleanup. The pid comes from that process object, never a child file.
                return component_process.run_process(cmd, cwd=cwd, env=env, stdout=sink, stderr=subprocess.STDOUT,
                                                     confined=confined)
            finally:
                if launched is not None:
                    launched["pid"] = running.execution.get("pid")
    except component_process.ExecutionInterrupted as exc:
        if exc.stopped:
            raise
        component_process.checkpoint()
        return None


def _output(log: Path) -> str:
    """What the run printed: all of it when it is short, else its first ``_RETURN_HEAD`` and last ``_RETURN_TAIL``
    bytes with the size of the cut, read from the file without loading the rest."""
    try:
        with open(log, "rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            handle.seek(0)
            if size <= _RETURN_HEAD + _RETURN_TAIL:
                return handle.read().decode("utf-8", "replace")
            head = handle.read(_RETURN_HEAD)
            handle.seek(size - _RETURN_TAIL)
            tail = handle.read(_RETURN_TAIL)
    except OSError:
        return ""
    cut = size - _RETURN_HEAD - _RETURN_TAIL
    return (f"{head.decode('utf-8', 'ignore')}\n... [{cut} bytes of output omitted] ...\n"
            f"{tail.decode('utf-8', 'ignore')}")


#: The files pytest reads its configuration from, and the section that makes each one count ("": any content).
_PYTEST_CONFIG = (("pytest.toml", ""), (".pytest.toml", ""), ("pytest.ini", ""), (".pytest.ini", ""),
                  ("pyproject.toml", r"^\s*\[\s*tool\.pytest(?:\.ini_options)?\s*\]"),
                  ("tox.ini", r"^\s*\[pytest\]"), ("setup.cfg", r"^\s*\[tool:pytest\]"))


def _config_file(folder: Path) -> Path | None:
    """The file in ``folder`` pytest would read its configuration from (the first of ``_PYTEST_CONFIG`` that counts)."""
    for name, section in _PYTEST_CONFIG:
        path = folder / name
        try:
            if path.is_file() and (not section or re.search(section, path.read_text(encoding="utf-8", errors="replace"),
                                                            re.MULTILINE)):
                return path
        except OSError:
            continue
    return None


def _configures_pytest(folder: Path) -> bool:
    return _config_file(folder) is not None


def _config_args(repo: Path, ids: list[str], own: Path) -> list[str]:
    """Keep pytest's configuration inside the repository (review M3). pytest looks for its config from the folder the
    tests named have in common up to the drive's root, and reads the conftest.py files up to that config's folder.
    When a folder from there up to the repository's top has one, that is the repository's own and pytest finds it
    first (nothing is added: the run reads what the repository's own pytest reads). When none has, pytest would read
    a parent folder's: the run names the repository as pytest's root and conftest limit, with an empty config."""
    dirs = [path if path.is_dir() else path.parent for path in (repo / test.partition("::")[0] for test in ids)]
    folder = Path(os.path.commonpath([str(path) for path in dirs]))
    while True:
        if _configures_pytest(folder):
            return []
        if folder == repo or folder.parent == folder:
            break
        folder = folder.parent
    empty = own / "pytest.ini"
    empty.write_text("[pytest]\n", encoding="utf-8")
    return [f"--confcutdir={repo}", f"--rootdir={repo}", "-c", str(empty)]


def _progress(counts: dict[str, int], counted: Path) -> dict:
    """Read the producer's progress through its one schema, without coercion.

    An interrupted or malformed report stays unknown in the result builder;
    typed identity hints survive so unknown observations can reach issuance.
    """
    try:
        raw = _decode_json(counted.read_text(encoding="utf-8"), object_pairs_hook=_report_object)
    except (OSError, ValueError, RecursionError, MemoryError):
        raw = None
    # Private invocation telemetry is not a new run/reply field. Validate it
    # separately before handing the unchanged report schema its progress.
    git_errors = raw.pop("git_errors", {}) if type(raw) is dict else {}
    if not _report_type(git_errors, {str: {str: str}}):
        git_errors = {}
    counts = dict(counts)
    try:
        with Path(str(counted) + ".capture-active.json").open(encoding="utf-8") as handle:
            capture_active = {"true": True, "false": False}.get(handle.read(6))
    except (OSError, UnicodeError):
        capture_active = None
    if (capture_active is False
            and counts.get("import_custody_error") == "parent launch nonce or child pid unavailable"):
        # A standalone progress writer may supply phase diagnostics without ever
        # starting the failure-capture hooks. Preserve that released report path;
        # do not manufacture an import disposition from absent capture artifacts.
        counts.pop("import_custody_error", None)
        counts.pop("import_failure_reason", None)
    # An agreeing legacy envelope keeps its failed collection diagnostic. Two
    # such retained runs may be stale even through older projections. The full
    # report still carries check_error, and collection alone is never owned
    # defect evidence (verification_search.evidence_class).
    counts.pop("legacy_import_capture", None)
    # Progress has no process verdict yet. An incomplete diagnostic reads its
    # dispositions without pretending the process has already failed.
    report = read_report({**raw, "verdict": "incomplete", "said": "", "output": ""} if type(raw) is dict else raw)
    found = report.wire()
    if counts.get("import_custody_error"):
        # Parent-produced display data only. No reader parses this phrase.
        why = "import capture custody: " + counts["import_custody_error"]
        if found.get("missing_modules"):
            why += "; missing modules: " + ", ".join(found["missing_modules"])
        # Keep the custody reason visible even when a display reader shortens
        # the first line or otherwise selects a traceback's exception line.
        found["messages"] = {node: why + "; " + text.replace("\n", " ")
                             for node, text in found.get("messages", {}).items()}
    # JUnit attaches a subtest's skip to the parent's testcase, even when its
    # own phases passed. Keep that parent's disposition in the run's tallies.
    subtest_skips = min(counts.get("skipped", 0), sum(
        item["skipped"] > 0 and report.phases[report.full(node)].body() == PASSED
        for node, item in found.get("subtests", {}).items())) if report.valid else 0
    counters = ("collected", "deselected", "started", "finished")
    complete = report.valid and all(type(found.get(key)) is int for key in counters)
    expected = found["collected"] - found["deselected"] if complete else None
    started, finished = found.get("started", 0), found.get("finished", 0)
    return {**counts, "expected": expected, "finished": finished,
            "deselected": found.get("deselected", 0),
            "test_outcomes": found.get("test_outcomes") if complete or report.started else None,
            "subtests": found.get("subtests", {}),
            "collected_ids": found.get("collected_ids", sorted(report.nodes)),
            "omitted_ids": found.get("omitted_ids", []),
            "failed_ids": found.get("failed_ids", []), "setup_errors": found.get("setup_errors", {}),
            "rootdir": found.get("rootdir", ""), "failure_messages": found.get("messages", {}),
            **({"environment_observations": found["environment_observations"]}
               if report.valid and "environment_observations" in found else {}),
            **({"git_errors": git_errors} if report.valid and git_errors else {}),
            "os_errors": found.get("os_errors", []),
            "missing_modules": found.get("missing_modules", []), "not_found_ids": found.get("not_found_ids", []),
            "collection_stopped": found.get("collection_stopped"),
            "failure_records": found.get("failure_records", {}),
            "skipped": max(0, counts.get("skipped", 0) - subtest_skips),
            "passed": max(0, counts.get("passed", 0) + subtest_skips - max(0, started - finished))}


def _loaded(path: Path) -> tuple[dict[str, str], bool]:
    """The bootstrap's list of the modules a run loaded from outside the tree it tested (name to file), and whether it
    is whole: ({}, False) when it is missing, larger than ``LOADED_BYTES`` or cannot be read."""
    try:
        if path.stat().st_size > LOADED_BYTES:
            return {}, False
        found = _decode_json(path.read_text(encoding="utf-8"))
        return {str(name): str(file) for name, file in found["modules"].items()}, found["complete"] is True
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, MemoryError):
        return {}, False


def _loaded_inside(path: Path) -> dict[str, str] | None:
    """The same bounded inventory's repository-relative paths, absent on older runners."""
    try:
        if path.stat().st_size > LOADED_BYTES:
            return None
        found = _decode_json(path.read_text(encoding="utf-8"))
        inside = found.get("inside")
        if found.get("complete") is True and _report_type(inside, {str: str}):
            return inside
    except (OSError, ValueError, TypeError, AttributeError, RecursionError, MemoryError):
        pass
    return None


def shadowed(sources: tuple[str, ...] | list[str], ran: dict) -> dict[str, dict[str, str]] | None:
    """The source files (``sources``: a change's, or every Python file of the tree) whose module ``ran`` loaded from
    outside the tree it tested under the same name, an installed copy in place of the tree's own file: each path to the
    module's name and the file it came from. {} when none was, or when ``ran`` records nothing of what it loaded (a
    recorded run); None when it cannot say (its list was cut at ``LOADED_LIMIT``, or never written). What a run lists
    is the modules its pytest process had loaded when the session ended: a subprocess's, or a forked child's, are not
    seen. A module that was never loaded, or a standard-library module named like a source file, is not one."""
    report = read_report(ran)
    if not report.loading_known:
        return None
    ends: dict[str, list[str]] = {}   # each source by every tail of its path, for one look-up per module
    for rel in sources:
        parts = rel.split("/")
        for start in range(len(parts)):
            ends.setdefault("/".join(parts[start:]), []).append(rel)
    found: dict[str, dict[str, str]] = {}
    for name, file in sorted(report.data.get("loaded_outside", {}).items()):
        if name.startswith("__"):
            continue
        tail = name.replace(".", "/") + ("/__init__.py" if os.path.basename(file).startswith("__init__.") else ".py")
        for rel in ends.get(tail, ()):
            found.setdefault(rel, {"module": name, "file": file})
    return dict(sorted(found.items()))


def loaded_from(repo: Path | None, ran: dict | RunReport) -> dict[str, dict[str, str]] | None:
    """Shared ownership: the copy's pre-run listing, otherwise the source folder's own listing."""
    report = read_report(ran)
    if not report.valid or not report.loading_known:
        return None
    if not report.data.get("loaded_outside"):
        return {}
    sources = report.data.get("python_sources")
    if sources is None:
        if repo is None:
            return None
        try:
            sources = _paths(_git(repo, "ls-files", "-co", "--exclude-standard", "-z"))
        except (RepoRefused, OSError):
            try:
                sources = _copy_snapshot(repo)
            except (RepoRefused, OSError, CopyNotRun):
                return None
        sources = [name for name in sources if name.endswith(".py")]
    return shadowed(sources, report)


@dataclass(frozen=True)
class Established:
    """What one run establishes of one tree's code (``established``)."""
    report: RunReport
    withheld: str   # the first ``NO_AUTHORITY`` state the run is in, "" when it is in none

    def of(self, check: str | None = None) -> str:
        """``PASSED``, ``FAILED`` or "unknown": for the tests ``check`` names (``RunReport.body_result``) or, with
        none, for the run as a whole (``RunReport.outcome``). Unknown in any ``NO_AUTHORITY`` state. A test file git
        listed (a ``GitName``, as ``derive_tests`` gives it) is read by the id pytest was given for it (``_in``, the
        rule ``_test_id`` runs it by): the report's reader takes a scope as plain text only."""
        if self.withheld:
            return "unknown"
        return self.report.outcome if check is None else self.report.body_result(_in(check))


def established(ran: dict | RunReport, *, repo: Path | None = None,
                sources: tuple[str, ...] | list[str] | None = None) -> Established:
    """The one statement of what ``ran`` establishes: its report's own reading (``read_report``) and whose code it ran.
    ``sources``: the files whose modules must have come from the tree it tested (a change's own, the patch review's
    rule: ``shadowed``); without them, every Python file of the tree (``loaded_from``: the copy's pre-run listing in
    the report, else ``repo``'s own). A run that loaded one from elsewhere is ``foreign_code``, one that cannot say
    ``loading_unknown``. Every statement that a run supports something, every count of a replay and every negative
    control is made through this, or through the reading's own ``body_result`` and ``outcome`` where the caller has
    settled whose code ran; no consumer puts one together from the report's fields."""
    report = read_report(ran)
    if report.withheld:
        return Established(report, report.withheld[0])
    found = shadowed(sources, report) if sources is not None else loaded_from(repo, report)
    return Established(report, "loading_unknown" if found is None else "foreign_code" if found else "")


def _root(repo: Path, rootdir: str) -> str:
    """pytest's root folder, which it names each test relative to, as a path inside ``repo`` ("" for its top, and when
    the run did not say or named a folder outside it)."""
    try:
        rel = Path(rootdir).resolve().relative_to(repo.resolve()).as_posix() if rootdir else ""
    except (OSError, ValueError):
        return ""
    return "" if rel == "." else rel


def _crash_site(output: str) -> str:
    """Where a crash happened, from the interpreter's dump: the signal, and the test that was running."""
    signal = _CRASH_SIGNAL.search(output)
    frame = _CRASH_FRAME.search(output, signal.end() if signal else 0)
    parts = [*([signal[1].strip()] if signal else []), *([f"in {frame[2]} in {frame[1]}"] if frame else [])]
    return f" ({', '.join(parts)})" if parts else ""


def _said(verdict: str, *, seconds: int, python: str, output: str = "") -> str:
    if verdict in RAN:
        return ""
    if verdict == CRASHED:
        return SAID["crashed"].format(where=_crash_site(output))
    if verdict == CHANGED:
        return SAID["changed"]
    if verdict == "timed_out":
        return SAID["timed_out"].format(seconds=seconds)
    if verdict == "pytest_not_found":
        return SAID["pytest_not_found"].format(python=python)
    return SAID[verdict]


def _not_run_report(said: str, *, baseline: str | None = None, patched: str | None = None,
                    baseline_withheld: str = "") -> dict:
    """Replay never started: no root, output or test dispositions were observed.

    Write every required field explicitly. An absent field remains a schema
    error in a reader; it is never filled in there. ``baseline_withheld``: a base result that establishes nothing,
    by its ``NO_AUTHORITY`` state (or ``no_result`` when no test result was established).
    """
    found = {"verdict": "not_run", "said": said, "output": "", "rootdir": "", "test_outcomes": None,
             "failed_ids": [], "setup_errors": {}, "collected_ids": [], "omitted_ids": []}
    if baseline is not None:
        found["baseline"] = baseline
    if patched is not None:
        found["patched"] = patched
    if baseline_withheld:
        found["baseline_withheld"] = baseline_withheld
    return found


def run(repo: str | Path, tests: list[str], *, roots: tuple[str, ...] = (), timeout_s: int = DEFAULT_TIMEOUT_S,
        network: bool = False, mutant: tuple[str, str] | None = None, receipt: bool = False,
        require_isolation: bool = False) -> dict:
    """Run ``tests`` (files, folders or ``file::test`` ids, relative to ``repo``) against the working tree, in place,
    and say what pytest found. A run under which a tracked file, HEAD or the index changed is ``changed_tracked_files``
    with the paths, whatever the tests said, and so is one after which git cannot read the repository (with that
    said). ``mutant`` (path, source): that module is imported from the source given instead of its file, which is
    never written (the changed-lines mutation check). ``interpreter_source`` says whose Python ran the tests
    ("setting": the one ``G6_REPO_PYTHON`` names; "repository": its own ``.venv`` or ``venv``; "g6": the one running
    G6; ``interpreter``), ``python`` its path, and
    ``source_before`` the digest of the ``snapshot`` the run began on (the digest the patch review calls its
    ``artifact_digest``), and ``rootdir`` the folder pytest named the tests relative to ("" for the repository's top;
    a pytest configuration below the top moves it). ``failure_messages`` holds each failure's message in full, by node
    id; ``import_path`` the folders the run put first on the import path, relative to the repository (the import roots
    given, then "." and, when it is a folder, "src"); ``own_config`` whether G6 named its own empty pytest configuration, rooted at the repository's
    top, because none applied (``_config_args``). Raises ``RepoRefused`` before anything runs when the request cannot
    run.

    ``receipt=True``: a run that started confined (its ``isolation`` names a backend), whose repository git could
    read after it, and beside which ``ignored_inputs`` found no git-ignored file the run could load, is written to
    G6's test-receipt store (``g6.workforce.receipt_store``), and ``receipt`` is the receipt's id; every other run, an
    unconfined one included, has ``receipt`` "" (with ``receipt_withheld`` and ``ignored_inputs`` when ignored files
    stopped it, and ``receipt_error`` when the store could not take the receipt). A mutant is not the artifact under review: ``receipt=True`` with ``mutant`` raises
    ``ValueError``. ``require_isolation``: a run no backend would confine is refused before anything starts
    (``RepoRefused``, ``G6_E_ISOLATION_UNAVAILABLE``), whatever the person allowed (patch review's runs; the launch
    review's I1)."""
    if receipt and mutant is not None:
        raise ValueError("a mutant run is not the artifact under review, so it is never given a test receipt")
    repo = checked_repo(repo)
    python = interpreter(repo)   # a setting that names no Python is refused before anything is copied or run
    _repo_env()                  # and so is a G6_REPO_ENV G6 cannot use
    if mutant is not None:
        deadline = time.monotonic() + max(1, min(int(timeout_s), MAX_TIMEOUT_S))
        report: dict = {}
        try:
            with repository_copy(repo, deadline=deadline, report=report) as copy:
                return _run(copy, tests, roots=roots, timeout_s=timeout_s, network=network, mutant=mutant,
                            copied=True, python=python, scratch_dir=copy.parent, deadline=deadline, links=report,
                            require_isolation=require_isolation)
        except CopyNotRun as exc:
            raise RepoRefused("G6_E_TESTS_DID_NOT_RUN", str(exc)) from exc
    return _run(repo, tests, roots=roots, timeout_s=timeout_s, network=network, receipt=receipt, python=python,
                require_isolation=require_isolation)


def collect(repo: str | Path, tests: list[str], *, roots: tuple[str, ...] = (), timeout_s: int = 10,
            sources: dict[str, str] | None = None) -> dict:
    """Advisory collection only, always confined, with the repository's config and hooks.

    No receipt or test verdict is produced. Interpreter and environment preflight
    refuse exactly as ``run`` does, before copying or entering the work window.
    Collection failure and missing isolation leave collection uncertain, and
    never authorise a fallback without isolation.
    """
    root = checked_repo(repo)
    python = interpreter(root)
    _repo_env()

    def run_collection():
        if sources:
            deadline = time.monotonic() + timeout_s
            with repository_copy(root, deadline=deadline, before=sources) as copy:
                return _run(copy, tests, roots=roots, timeout_s=timeout_s, network=False,
                            python=python, require_isolation=True, collect_only=True, copied=True,
                            scratch_dir=copy.parent, deadline=deadline)
        return _run(root, tests, roots=roots, timeout_s=timeout_s, network=False,
                    python=python, require_isolation=True, collect_only=True)

    try:
        found = within(timeout_s, run_collection)
        return found if found is not None else {"status": "uncertain", "reason": "pytest collection timed out"}
    except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
        raise
    except RepoRefused as exc:
        return {"status": "uncertain", "reason": f"pytest collection refused ({exc.code})"}
    except Exception as exc:
        return {"status": "uncertain", "reason": f"pytest collection unavailable ({type(exc).__name__})"}


_COLLECTION_INVENTORIES = ContextVar("collection_copy_inventories", default={})


class _CollectionSources(dict):
    """Source bytes plus omissions carried to the collection answer."""
    def __init__(self):
        super().__init__()
        self.not_read = []


def _collection_source_passive(tree, modules):
    """Compatibility entry for a single module's visible collection effects."""
    from g6.workforce._collection_effects import CollectionEffects

    return CollectionEffects({"__entry__.py": tree}, modules=modules).passive("__entry__.py")


def _collection_config_passive(path):
    """Only parsed options that cannot select or replace collected bodies."""
    from g6.harness.change_map import MAX_FILE_BYTES

    if _linked(path) or path.stat().st_size > MAX_FILE_BYTES:
        return False
    text = path.read_text(encoding="utf-8-sig")
    try:
        if path.suffix == ".toml":
            data = tomllib.loads(text)
            data = data.get("tool", {}).get("pytest", {}) if path.name == "pyproject.toml" else data.get("pytest", {})
            values = data.get("ini_options", data)
        else:
            parser = configparser.ConfigParser(interpolation=None)
            parser.read_string(text)
            section = "tool:pytest" if path.name == "setup.cfg" else "pytest"
            values = dict(parser[section]) if parser.has_section(section) else {}
        if not isinstance(values, dict):
            return False
        allowed = {"minversion", "markers", "filterwarnings", "xfail_strict", "console_output_style", "required_plugins",
                   "python_functions"}
        for key, value in values.items():
            component_process.checkpoint()
            if key == "addopts":
                # Only function-name overrides: they select existing bodies,
                # without changing class holders, imports or plugin loading.
                if not isinstance(value, str):
                    return False
                options = value.split()
                if len(options) != 2 or options[0] not in ("-o", "--override-ini"):
                    return False
                name, separator, pattern = options[1].partition("=")
                if name != "python_functions" or not separator or not pattern:
                    return False
                continue
            if key not in allowed and not key.startswith(("log_", "junit_")):
                return False
            if not (isinstance(value, (str, bool, int, float)) or
                    isinstance(value, list) and all(isinstance(item, str) for item in value)):
                return False
            if key == "xfail_strict" and not (isinstance(value, bool) or
                    isinstance(value, str) and value.lower() in ("true", "false", "yes", "no", "1", "0")):
                return False
        return True
    except (ValueError, TypeError, AttributeError, configparser.Error):
        return False


def _collection_evidence(repo: Path, *, roots=(), selections=()):
    """Bounded pre-launch source read for honest collection, not hostile authority."""
    from g6.harness import change_map
    from g6.workforce._collection_effects import CollectionEffects, module_names

    sources = _CollectionSources()
    try:
        paths = _COLLECTION_INVENTORIES.get().get(repo.resolve())
        if paths is None:
            paths = _paths(_git(repo, "ls-files", "--cached", "--others", "--exclude-standard", "-z"))
        files = {file for file in paths if file.endswith(".py")}
        if len(files) > change_map.MAX_FILES:
            return sources, False
        directories = {repo}
        for file in sorted(files):
            component_process.checkpoint()
            path = _disk(repo, file)
            if path is None:
                return sources, False
            directory = path.parent
            while directory != repo:
                component_process.checkpoint()
                if not _within(repo, directory):
                    return sources, False
                directories.add(directory)
                directory = directory.parent
        # Ignoring context in git does not stop pytest reading it. Conftest
        # bytes use the same path, link, size and effect checks as listed files.
        for directory in sorted(directories):
            component_process.checkpoint()
            config = _config_file(directory)
            if config is not None and not _collection_config_passive(config):
                return sources, False
            if os.path.lexists(directory / "conftest.py"):
                files.add((directory / "conftest.py").relative_to(repo).as_posix())
        if len(files) > change_map.MAX_FILES:
            return sources, False
        total = 0
        trees, invalid = {}, set()
        for file in sorted(files):
            component_process.checkpoint()
            path = repo / _test_id(repo, file, "collection source")
            if _linked(path) or not path.is_file() or path.stat().st_size > change_map.MAX_FILE_BYTES:
                return sources, False
            data = path.read_bytes()
            total += len(data)
            if len(data) > change_map.MAX_FILE_BYTES or total > change_map.MAX_TOTAL_CHARS:
                return sources, False
            sources[file] = data
            try:
                trees[file] = ast.parse(data)
            except (SyntaxError, ValueError):
                invalid.add(file)
        explicit = {selection.partition("::")[0] for selection in selections}
        collection_files = {file for file in files if file in explicit or PurePosixPath(file).name == "conftest.py" or
                            any(fnmatch.fnmatch(PurePosixPath(file).name, pattern) for pattern in ("test_*.py", "*_test.py"))}
        reader = CollectionEffects.from_trees(trees, roots=roots, files=files, collection_files=collection_files)
        imported = set()
        for file, tree in trees.items():
            pending = deque([tree])
            while pending:
                component_process.checkpoint()
                node = pending.popleft()
                if isinstance(node, ast.Import):
                    imported.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    module = reader.import_module(file, node)
                    imported.add(module)
                    imported.update(".".join(part for part in (module, alias.name) if part) for alias in node.names)
                pending.extend(ast.iter_child_nodes(node))
        imported_modules = {".".join(parts[:end]) for dependency in imported for parts in [dependency.split(".")]
                            for end in range(1, len(parts) + 1)}
        for file in sorted(invalid):
            component_process.checkpoint()
            names = module_names(file, roots)
            # Collection-changing naming configuration was already refused;
            # only pytest's defaults can reach this point.
            package = _disk(repo, file)
            if package is None:
                return sources, False
            package = package.parent
            loaded = (file in collection_files or
                      PurePosixPath(file).name == "__init__.py" and any(
                          (candidate_path := _disk(repo, candidate)) is not None and _within(package, candidate_path)
                          for candidate in collection_files) or
                      bool(names & imported_modules))
            if loaded:
                return sources, False
            del sources[file]
            sources.not_read.append({"file": file, "reason": "source does not parse and is not loaded by collection"})
        return sources, reader.passive_all()
    except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
        raise
    except (OSError, ValueError, SyntaxError, TypeError, RecursionError, RepoRefused):
        return sources, False


def _compile_collection_sources(repo, sources, runtime, python=None):
    """Compile our source bytes in an isolated owned process using the test runtime.

    Runtime hints are diagnostic collection data within the same-process limit;
    the production runner supplies the chosen executable independently.
    """
    component_process.checkpoint()
    runtime = runtime if isinstance(runtime, dict) else {}
    executable = python or runtime.get("python") or interpreter(repo)
    if (not isinstance(executable, str) or not Path(executable).is_absolute() or
            not _PYTHON_NAME.fullmatch(Path(executable).name) or not Path(executable).is_file()):
        raise ValueError("repository compiler interpreter unavailable")
    if not python and _within(repo.resolve(), Path(executable).resolve()):
        # A report cannot choose a repository executable. Only the ordinary
        # interpreter preflight can authorize the repository's environment.
        if executable != interpreter(repo):
            raise ValueError("repository compiler interpreter not selected by G6")
    paths = runtime.get("paths", [])
    if not isinstance(paths, list) or any(not isinstance(path, str) for path in paths):
        raise ValueError("repository compiler pytest paths unavailable")
    environments = tuple(Path(folder).resolve() for folder in _environment_of(executable))
    paths = [path for path in paths if Path(path).is_absolute() and
             (not _within(repo.resolve(), Path(path).resolve()) or any(
                 _within(folder, Path(path).resolve()) and Path(path).name in ("site-packages", "dist-packages")
                 for folder in environments))]
    remaining = component_process.checkpoint()
    seconds = min(10., remaining) if remaining is not None else 10.
    request = {"seconds": seconds, "repository": str(repo.resolve()), "paths": paths, "sources": {
        file: {"bytes": base64.b64encode(data).decode("ascii"),
               "filename": str(repo / _test_id(repo, file, "collection source"))} for file, data in sources.items()}}
    worker = Path(__file__).with_name("_collection_compile.py")
    with component_process.window(seconds):
        completed = component_process.run_contained(
            [executable, "-I", "-B", "-X", "utf8", str(worker)], cwd=worker.parent,
            env={key: value for key, value in os.environ.items() if key in _KEEP},
            input_bytes=json.dumps(request).encode("utf-8"))
    if completed.returncode != 0:
        raise ValueError(f"repository compiler exited {completed.returncode}")
    try:
        response = decode(completed.stdout)
    except json.JSONDecodeError:
        raise
    except ValueError:   # past the decoder's limits (decode raises nothing else here): never a usable identity
        raise ValueError("repository compiler response exceeds decoder limits") from None
    if response.get("error"):
        raise ValueError(response["error"])
    if type(response.get("compiled")) is not dict or set(response["compiled"]) != set(sources):
        raise ValueError("repository compiler returned incomplete source identities")
    return response["compiled"]


def _read_collection(counted: Path, code: int | None, repo: Path, *, evidence=None, python=None) -> dict:
    """Read structured selected ids, never terminal output or a partial collection."""
    if code not in (0, 5):
        reason = "timed out" if code is None else f"errors (exit {code})"
        return {"status": "uncertain", "reason": f"pytest collection {reason}"}
    try:
        if counted.stat().st_size > 2_000_000:
            raise ValueError("collection report size limit")
        raw = _decode_json(counted.read_text(encoding="utf-8"), object_pairs_hook=_report_object)
        nodes, rootdir = raw["nodes"], raw["root"]
        if (type(raw.get("exit")) is not int or raw["exit"] != code or
                type(nodes) is not list or len(nodes) > 10_000 or not isinstance(rootdir, str) or
                not rootdir or not _within(repo.resolve(), Path(rootdir).resolve())):
            raise ValueError("incomplete collection report")
        prefix = _root(repo, rootdir)
        result = []
        for node in nodes:
            component_process.checkpoint()
            if (not isinstance(node, str) or shape_problem(node, "collected node") or
                    "::" not in node or ".." in node.partition("::")[0].split("/")):
                raise ValueError("invalid collected node")
            result.append(f"{prefix}/{node}" if prefix else node)
        answer = {"status": "available", "nodes": sorted(set(result))}
        source_evidence = _collection_evidence(repo) if evidence is None else evidence
        not_read = getattr(source_evidence[0], "not_read", ())
        if not_read:
            answer["not_read"] = list(not_read)
        if "bodies" in raw:
            bodies = raw["bodies"]
            selected = set(nodes)
            if type(bodies) is not dict or any(node not in selected for node in bodies):
                raise ValueError("invalid collected callable identities")
            mapped = {}
            for node, body in bodies.items():
                component_process.checkpoint()
                if type(body) is not dict or set(body) != {"file", "line"}:
                    raise ValueError("invalid collected callable identity")
                file, line = body["file"], body["line"]
                if (not isinstance(file, str) or _control(file) or
                        (not Path(file).is_absolute() and shape_problem(file, "collected callable file")) or
                        ".." in file.replace("\\", "/").split("/") or
                        type(line) is not int or line < 1):
                    raise ValueError("invalid collected callable location")
                location = (repo / file).resolve()
                if not _within(repo.resolve(), location):
                    raise ValueError("invalid collected callable location")
                file = location.relative_to(repo.resolve()).as_posix()
                if shape_problem(file, "collected callable file"):
                    raise ValueError("invalid collected callable location")
                mapped[f"{prefix}/{node}" if prefix else node] = {"file": file, "line": line}
            if mapped:
                answer["bodies"] = mapped
                sources, authoritative = source_evidence
                codes, unresolved, admitted_codes = raw.get("codes", {}), [], {}
                wanted = {body["file"] for body in mapped.values() if body["file"] in sources}
                compiled = {}
                if authoritative and wanted:
                    try:
                        compiled = _compile_collection_sources(repo, {file: sources[file] for file in wanted},
                                                               raw.get("compiler_runtime"), python)
                    except component_process.ExecutionInterrupted as exc:
                        if exc.stopped:
                            raise
                        component_process.checkpoint()  # an enclosing allowance still reaches the Door
                        return {"status": "uncertain", "reason": "pytest collection compilation time limit reached"}
                    except (OSError, ValueError, TypeError, KeyError, RecursionError, ImportError) as exc:
                        return {"status": "uncertain", "reason": f"pytest collection compilation unavailable ({exc})"}
                tables = {file: {(name, line): values for name, line, values in item["codes"]}
                          for file, item in compiled.items()}
                call_tables = {file: {tuple(key) for key in item["calls"]} for file, item in compiled.items()}
                for node, body in mapped.items():
                    component_process.checkpoint()
                    original = node.removeprefix(prefix + "/") if prefix else node
                    file = body["file"]
                    try:
                        if not authoritative or type(codes) is not dict or file not in compiled:
                            raise ValueError("collection producer authority unavailable")
                        selection = original.partition("::")[2]
                        name = selection.split("[", 1)[0].rsplit("::", 1)[-1]
                        key = (name, body["line"])
                        expected = tables[file].get(key, ())
                        if not isinstance(codes.get(original), str) or codes[original] not in expected:
                            raise ValueError("collected code differs from G6 compilation")
                        if key in call_tables[file]:
                            admitted_codes[node] = codes[original]
                    except (ValueError, TypeError):
                        unresolved.append(node)
                if unresolved:
                    answer["unresolved"] = unresolved
                if admitted_codes:
                    answer["codes"] = admitted_codes
                    answer["compilations"] = compiled
        if not nodes:
            _, authoritative = source_evidence
            if not authoritative:
                return {"status": "uncertain", "reason": "pytest collection producer authority unavailable"}
        return answer
    except (OSError, ValueError, TypeError, KeyError, RecursionError, MemoryError):
        return {"status": "uncertain", "reason": "pytest collection report unavailable or incomplete"}


def _test_id(repo: Path, test: str, what: str = "test") -> str:
    """A test (or, ``what``, a module) as pytest, which opens it, is given it: a file git listed (``GitName``) as the system
    is given it (``_on_disk``), its shape judged on the name and inside by ``_within``, the one containment rule (repair 3,
    item 3); a caller's id as ``inside`` accepts it."""
    if what == "test":
        from g6.workforce.truth import _test_selection_error

        problem = _test_selection_error(test)
        if problem:
            raise RepoRefused("G6_E_INPUT_VALIDATION", problem)
    if not isinstance(test, GitName):
        return inside(repo, test, what)
    problem = shape_problem(test, what)
    if problem:
        raise RepoRefused("G6_E_INPUT_VALIDATION", problem)
    on_disk = _on_disk(test)[0]
    if not _within(repo.resolve(), (repo / on_disk).resolve()):
        raise RepoRefused("G6_E_INPUT_VALIDATION", SAID["outside"].format(what=what, value=shown_name(test)))
    return on_disk


def _run(repo: Path, tests: list[str], *, roots: tuple[str, ...], timeout_s: int, network: bool,
         mutant: tuple[str, str] | None = None, copied: bool = False, python: str = "",
         scratch_dir: Path | None = None, deadline: float | None = None, receipt: bool = False,
         require_isolation: bool = False, links: dict | None = None, observation: dict | None = None,
         collect_only: bool = False, _receipt_repository: Path | None = None, observe: bool = False) -> dict:
    """The shared execution path; only old-test replay uses a copy without git metadata. ``require_isolation``: a run
    no backend confines is refused (``G6_E_ISOLATION_UNAVAILABLE``) before it starts, even where the person allowed
    unconfined runs (verification search's proposed checks). ``links``: what the copy (``repository_copy``'s
    ``report``) left out or copied in a link's place, added to the result as it is. ``observation`` selects G6's
    isolated scenario runner before any pytest configuration or repository interpreter is consulted; recorded
    executors at this seam therefore control confirmed checks and behaviour probes too."""
    if observation is not None:
        from g6.harness import behaviour_runner

        if len(tests) != 1 or not copied or network or not require_isolation:
            raise RepoRefused("G6_E_INPUT_VALIDATION", "an observation needs one copied, isolated, offline run")
        return behaviour_runner.run(repo, observation, tests[0], timeout_s=timeout_s,
                                    deadline=deadline if deadline is not None else time.monotonic() + timeout_s)
    if collect_only and (not require_isolation or receipt or mutant is not None):
        raise ValueError("collection requires isolation and cannot produce test evidence")
    if not tests:
        raise RepoRefused("G6_E_INPUT_VALIDATION", SAID["no_tests"])
    ids = [_test_id(repo, test) for test in tests]
    missing = [test for test, one in zip(tests, ids) if not (repo / one.partition("::")[0]).exists()]
    if missing:
        raise RepoRefused("G6_E_INPUT_VALIDATION", SAID["missing"].format(value=shown(missing[0])))
    # the import roots first, then the top and src: a package in a root wins over one of the same name at the top
    entries = [*(str(repo / inside(repo, root, "import root")) for root in roots), str(repo),
               *([str(repo / "src")] if (repo / "src").is_dir() else [])]
    bound = max(1, min(int(timeout_s), MAX_TIMEOUT_S))
    python = python or interpreter(repo)
    # a second line after _repo_env's check: no name G6 sets itself, or that could change the runner, is ever taken
    person = {name: value for name, value in _repo_env().items() if not _runner_name(name)}
    set_by_g6 = [] if HYPOTHESIS_STORAGE in person else [HYPOTHESIS_STORAGE]
    seen: list = [{}, False]   # the modules the run loaded from outside the tree, and whether that list is whole
    inside_loaded: list = [None]
    whose = ("setting" if python == _chosen_python() else
             "repository" if any(Path(python).is_relative_to(repo / folder) for folder in (".venv", "venv")) else "g6")
    untracked = [] if copied else _untracked(repo)
    take_snapshot = (lambda: _copy_snapshot(repo, deadline=deadline)) if copied else (lambda: snapshot(repo, untracked))
    before, started = take_snapshot(), time.monotonic()
    began = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    head = (_git(repo, "rev-parse", "--verify", "-q", "HEAD", ok=(0, 1)).decode().strip()
            if receipt and not copied else "")
    receipt_repository = receipt_store.repository_id(_receipt_repository or repo) if receipt else ''
    # Bind the exact test bytes before execution, including unchanged tracked tests absent from sparse snapshots.
    check_digests = {}
    for node in ids:
        relative = node.partition('::')[0]
        path = _disk(repo, relative)
        if (path is not None and not path.is_symlink() and path.resolve().is_relative_to(repo.resolve())
                and path.is_file()):
            check_digests[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    command = f"pytest {len(ids)} test id(s) in place"
    isolation = confine_summary([])
    own_config: list[str] = []   # the arguments of the empty configuration G6 names when the repository has none

    def result(verdict: str, counts: dict | None, output: str, moved: list[str]) -> dict:
        tally = counts or {}
        passed = int(tally.get("passed", 0))
        failed = int(tally.get("failures", 0)) + int(tally.get("errors", 0))
        return {"verdict": verdict, "said": _said(verdict, seconds=bound, python=python, output=output), "passed": passed,
                "failed": failed, "not_passed": int(tally.get("skipped", 0)), "total": passed + failed,
                "deselected": int(tally.get("deselected", 0)),
                "test_outcomes": tally.get("test_outcomes"), "collected_ids": tally.get("collected_ids", []),
                "subtests": tally.get("subtests", {}),
                "omitted_ids": tally.get("omitted_ids", []),
                "changed": list(moved), "output": output, "seconds": round(time.monotonic() - started, 3),
                "python": python, "interpreter_source": whose, "command": command, "isolation": isolation,
                "failed_ids": list(tally.get("failed_ids", [])), "setup_errors": tally.get("setup_errors", {}),
                "degraded": verdict not in RAN or ("expected" in tally and
                    (tally["expected"] is None or tally["expected"] != tally.get("finished"))), "receipt": "",
                "source_before": ledger.digest(before), "check_digests": dict(check_digests),
                "rootdir": _root(repo, tally.get("rootdir") or ""),
                "failure_messages": tally.get("failure_messages") or {},
                **({"environment_observations": tally["environment_observations"]}
                   if "environment_observations" in tally else {}),
                "os_errors": list(tally.get("os_errors") or []),
                "missing_modules": list(tally.get("missing_modules") or []),
                "failure_records": tally.get("failure_records") or {},
                "unresolved_imports": list(tally.get("unresolved_imports") or []),
                "import_failure_reason": tally.get("import_failure_reason", ""),
                "not_found_ids": list(tally.get("not_found_ids") or []),
                "probe_observations": probe_observations(output),
                "collection_stopped": tally.get("collection_stopped"),
                "python_sources": sorted(name for name in before if name.endswith(".py")) if copied else None,
                "import_path": [Path(entry).relative_to(repo).as_posix() for entry in entries],
                "own_config": bool(own_config),
                "repo_env": _digests(person), "env_set_by_g6": list(set_by_g6),
                "loaded_outside": dict(seen[0]), "loaded_complete": seen[1], **(links or {})}

    # Two folders: the tests' HOME and temp folders, and one they are not pointed at, for the report, the count of
    # tests collected, the output, the mutant's source and an empty config.
    # Both in one folder G6 makes, so a confined run can see where its report goes (pytest creates the report's folder,
    # and checks each folder above it, before writing).
    collection_evidence = _collection_evidence(repo, roots=roots, selections=ids) if collect_only else None
    from g6.harness import environment_failure

    environment_checks, environment_control = [], {}
    scratch_dir = outside_temp(repo, scratch_dir)
    with confine.run_folder(prefix="g6_repo_run_", dir=scratch_dir, ignore_cleanup_errors=True) as top:
        work, own = Path(top) / "home", Path(top) / "report"
        work.mkdir()
        own.mkdir()
        # A repository in place is read only: the run writes only its two folders (HOME and the temp folders; the
        # report), and reads the repository, the interpreter's folders and ``top``, which holds the two (pytest checks
        # the report's folder before writing). A copy G6 made is writable.
        report, counted, log, target, source = own / "report.xml", own / "counted.json", own / "output.log", "", ""
        if mutant is not None:   # the module's file where the system holds it (``_test_id``: a name git listed by its rule)
            target, source = str(repo / _test_id(repo, mutant[0], "module")), str(own / "mutant.py")
            Path(source).write_text(mutant[1], encoding="utf-8")
        # the variables the bootstrap sets, in a file only this user may read: values never go on a command line
        store = work / "hypothesis"
        store.mkdir()
        variables = own / "env.json"
        with os.fdopen(os.open(variables, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as sink:
            json.dump({**dict.fromkeys(set_by_g6, str(store)), **person}, sink)
        # the run's own log file, empty (truth.no_null_device): with none named, pytest's is the null device, which an
        # AppContainer may be refused; one the repository names could not be written into a repository in place
        own_config[:] = _config_args(repo, ids, own)
        capture_nonce = secrets.token_hex(32)
        boot = (_COLLECTION_BOOT if collect_only else _BOOT).replace(
            "_g6_nonce = " + repr(_IMPORT_NONCE), "_g6_nonce = " + repr(capture_nonce), 1)
        bootstrap = own / "bootstrap.py"
        bootstrap.write_text(boot, encoding="utf-8")
        cmd = [python, "-I", "-B", "-X", "utf8", str(bootstrap),
               json.dumps(entries), "1" if network else "0",
               target, source, str(counted), str(variables), str(own / "loaded.json"), str(LOADED_LIMIT),
               *([str(repo)] if collect_only else []), "-q",
               "-p", "no:cacheprovider",
               f"--junitxml={report}", *own_config, f"--log-file={own / 'pytest.log'}",
               "--log-file-level=100"]
        if collect_only:
            cmd.append("--collect-only")
        cmd.extend(["--", *ids])
        mine = confine.owned(repo)
        reads = confine.interpreter_paths(python)
        environment = tuple(path for path in _environment_of(python) if not any(
            Path(path).is_relative_to(os.path.realpath(folder)) for folder in (*reads, str(repo))))
        confined = confine.plan(confine.Confinement(
            read_write=(str(work), str(own), *([str(repo)] if mine else [])),
            read_only=(*reads, *environment, *([] if mine else [str(repo)]), top), network=network),
            python)
        isolation = confine_record(confined)
        said = confine_refused(confined)
        if not said and require_isolation and not isolation.get("backend"):
            said = confine_refusal(confined)
        if said:
            raise RepoRefused(ISOLATION_UNAVAILABLE, said, isolation=isolation)
        launched = {}
        parent_namespace = None
        if isolation.get("backend") == "bubblewrap":
            try:
                parent_namespace = os.readlink("/proc/self/ns/pid")
            except (OSError, AttributeError):
                pass  # No namespace evidence: retain the ordinary pid check.
        try:
            if deadline is not None:
                bound = min(bound, _copy_remaining(deadline))
            code = _bounded(cmd, cwd=repo, env=child_env(work, network=network), timeout_s=bound, log=log,
                            confined=confined, launched=launched)
        except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
            raise
        except OSError as exc:
            if collect_only:
                return {"status": "uncertain", "reason": f"pytest collection could not start ({type(exc).__name__})"}
            if isinstance(exc, confine.NotStarted):
                isolation = confine_not_started(isolation, exc)
            found = result("could_not_start", None, "", [])
            control = environment_failure.start_failure(exc)
            return {**found, "said": SAID["could_not_start"].format(error=type(exc).__name__),
                    "environment_checks": ids if control else [], "environment_control": control}
        else:
            output, counts = _output(log), _counts(report, repo, tuple(Path(entry) for entry in entries),
                                                  records=_failure_records(counted), capture_nonce=capture_nonce,
                                                  capture_pid=launched.get("pid"),
                                                  capture_backend=isolation.get("backend"),
                                                  capture_parent_namespace=parent_namespace)
            progress = _progress(counts or {}, counted)
            hints = environment_failure.candidates(progress.get("failure_messages") or {}) if not collect_only else {}
            observed = progress.pop("git_errors", {}) if not collect_only else {}
            hints.update({node: reading.get("result") for node, reading in observed.items()})
            environment_checks, environment_control = environment_failure.probe(
                hints, repository=repo, python=python, work=work, confined=confined, env=child_env(work, network=network),
                deadline=min(deadline, started + bound) if deadline is not None else started + bound, execute=_bounded,
                observed=observed)
        finally:
            left = confined.release()   # the run's container profile, after the run
            if left:
                isolation = {**isolation, "cleanup": left}
        collection = (_read_collection(Path(str(counted) + ".collection.json"), code, repo,
                                       evidence=collection_evidence, python=python) if collect_only else None)
        seen[:] = _loaded(own / "loaded.json")
        inside_loaded[0] = _loaded_inside(own / "loaded.json")
        if counts is not None:
            counts = progress
    try:
        after = take_snapshot()
    except CopyNotRun as exc:
        if collect_only:
            return {"status": "uncertain", "reason": "pytest collection snapshot timed out"}
        return {**result("timed_out", progress, output, []), "said": str(exc)}
    except RepoRefused:  # git cannot read the repository after the run (review I5): nothing the tests said is believed
        if collect_only:
            return {"status": "uncertain", "reason": "pytest collection could not read closing snapshot"}
        moved = [SAID["git_unreadable_name"]]
        return {**result(CHANGED, counts, output, moved), "said": SAID["git_unreadable"]}
    moved = _moved(before, after)
    component_process.checkpoint()
    if collect_only:
        if moved:
            return {"status": "uncertain", "reason": "pytest collection changed tracked files"}
        if not isolation.get("backend"):
            return {"status": "uncertain", "reason": "pytest collection has no isolation"}
        return collection
    verdict = _judge(code, counts, output, moved)
    found = {**result(verdict, progress, output, moved),
             "environment_checks": environment_checks, "environment_control": environment_control,
             "completed": code in (0, 5) and progress.get("expected") is not None
             and progress["expected"] == progress.get("finished")}
    if inside_loaded[0] is not None:
        found["loaded_inside"] = inside_loaded[0]
    if verdict == FAILED and isolation.get("backend") and "PermissionError" in output:
        found["said"] = SAID["confined_write"]   # the operating system refused a test something an owner's run allows
    unhashed = {_recorded(rel): why
                for rel, why in {**submodules_not_hashed(before), **submodules_not_hashed(after)}.items()}
    if unhashed:   # a change in these folders would not be seen
        found["submodules_not_hashed"] = unhashed
    if receipt and isolation.get("backend") and unhashed:
        found["receipt_withheld"] = SAID["submodule_withheld"].format(paths=", ".join(sorted(unhashed)))
        return found
    if receipt and isolation.get("backend"):   # only a run G6 confined and watched start is given a receipt
        try:
            scan = Ignored((), {}, True) if copied else ignored_inputs(repo)
        except RepoRefused:   # git could not list them: nothing says the digest covers what the run loaded
            scan = Ignored((), {}, False)
        found["ignored_inputs"] = {_recorded(rel): sha for rel, sha in scan.other.items()}
        if scan.loadable or not scan.complete:   # review I2: the digest leaves ignored files out, and pytest loads them
            found["ignored_loadable"] = [_recorded(rel) for rel in scan.loadable]
            found["receipt_withheld"] = (
                "no test receipt: git ignores files that could change this run, "
                + ", ".join(shown(rel) for rel in scan.loadable[:10])
                if scan.loadable else
                f"no test receipt: the scan for git-ignored files stopped at its limit of {IGNORED_SCAN_LIMIT} entries")
            return found
        # review M1: receipts are reusable evidence, so none vouches for a run that loaded the tree's own modules from
        # elsewhere (an installed copy), or that cannot say what it loaded
        paths = list(before) if copied else _paths(_git(repo, "ls-files", "-co", "--exclude-standard", "-z"))
        elsewhere = shadowed([rel for rel in paths
                              if rel.endswith(".py")], found)
        if elsewhere is None or elsewhere:
            found["receipt_withheld"] = (SAID["loaded_unknown_withheld"] if elsewhere is None else
                                         SAID["shadowed_withheld"].format(modules=", ".join(
                                             f"{where['module']} from {where['file']}"
                                             for where in list(elsewhere.values())[:5])))
            return found
        try:
            from g6.workforce.custody_runs import observation   # evidence custody: what this run observed, per check

            observed = observation(repo, before, after, ids, found)
            body = receipt_store._body(
                started_at=began, finished_at=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                before=before, after=after, base_commit=head, python=python, requested=ids, found=found,
                ignored=scan.other, observed=observed)
            found["receipt"] = receipt_store._record(body, learning=_learning_binding(
                found, ids, repository=receipt_repository, check_digests=check_digests))
            found["custody_receipt"] = found["receipt"] if observed is not None else ""
        except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
            raise
        except (OSError, ValueError) as exc:
            found["receipt_error"] = (f"the test receipt could not be recorded ({type(exc).__name__}); if the store is "
                                      f"unreadable, move it aside ({receipt_store.RECOVERY})")
    if observe and copied and "custody_receipt" not in found:   # a copied run G6 ran: custody without a test receipt
        from g6.workforce.custody_runs import observe_copy

        try:
            found["custody_receipt"] = observe_copy(repo, before, after, ids, found)
        except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
            raise
        except (OSError, ValueError):
            found["custody_receipt"] = ""
    return found


def _learning_binding(found: dict, ids: list[str], *, repository: str, check_digests: dict[str, str]) -> dict:
    """What a receipt binds for outcome learning only (``receipt_store._record``'s ``learning``): the repository
    identity, the check bytes, and each requested id's result as the live reader (``verification_search.reading``)
    gives it, with its ``collection`` qualifier, so learning never reads the run a second way and
    ``verification_search.evidence_class`` decides from the whole reading. ``test_outcomes`` belongs in the receipt
    body only; the sidecar writer excludes it."""
    from g6.harness.verification_search import reading

    readings = {node: reading(found, node) for node in ids}
    return {'repository_id': repository, 'check_digests': check_digests,
            'test_outcomes': read_report(found).dispositions(),
            'probe_observations': read_report(found).wire().get('probe_observations'),
            'readings': {node: {'result': found['result'], 'collection': found.get('collection') is True}
                         for node, found in readings.items()}}


#: Git-ignored files that can change a run (review I2): runner configuration, start-up and path files.
_LOADABLE = frozenset({"conftest.py", "pytest.toml", ".pytest.toml", "pytest.ini", ".pytest.ini", "setup.cfg",
                       "tox.ini", "pyproject.toml", "sitecustomize.py", "usercustomize.py"})
#: Folders the ignored-file scan does not enter: environments, caches and build output; and any folder holding a
#: ``pyvenv.cfg``, a virtual environment whatever its name (review I9).
#: ``.pdm-build``: pdm-backend's editable build output (a ``.pth`` Python never reads from there: worked example 9, F8).
_UNSCANNED = frozenset({".git", ".venv", "venv", "env", ".tox", ".nox", ".direnv", ".eggs", "__pypackages__", ".conda",
                        "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "build", "dist",
                        ".pdm-build"})
#: An installed package's metadata folder: pytest loads, at start-up, every plugin one declares (an entry point in its
#: ``pytest11`` group) when the folder's parent is on the import path (review C3).
_METADATA = (".egg-info", ".dist-info")
_PLUGIN_GROUP = re.compile(r"^\s*\[\s*pytest11\s*\]\s*$", re.MULTILINE)
#: Compiled extension modules: Python imports one in place of a ``.py`` file of the same name (review C3).
_EXTENSIONS = tuple(suffix.lower() for suffix in importlib.machinery.EXTENSION_SUFFIXES)
#: The most entries the ignored-file scan reads; past it, the scan is incomplete and says so.
IGNORED_SCAN_LIMIT = 20_000


def _unscanned(repo: Path, rel: str) -> bool:
    """Whether ``rel`` is, or is inside, a folder the scan does not enter (``_UNSCANNED``, or a virtual environment). A
    name git listed is looked for where git looks (``_on_disk``)."""
    parts, disk = PurePosixPath(rel).parts, PurePosixPath(_in(rel)).parts
    return any(part in _UNSCANNED for part in parts) or any(
        (repo.joinpath(*disk[:end]) / "pyvenv.cfg").is_file() for end in range(1, len(disk) + 1))


def _linked(path: Path) -> bool:
    """A symbolic link or, on Windows, a junction: it can put any file or folder under the name it has."""
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _declares_plugin(entry_points: Path) -> bool:
    try:
        return bool(_PLUGIN_GROUP.search(entry_points.read_text(encoding="utf-8", errors="replace")))
    except OSError:
        return True   # unread, it may declare one


@dataclass(frozen=True)
class Ignored:
    """What ``ignored_inputs`` found among the files git ignores, which its view (and so the artifact digest) leaves
    out. ``loadable``: those that can change what a run does, so no receipt is written; ``other``: every other ignored
    Python file, path to SHA-256, which a receipt binds instead; ``complete``: the scan finished within
    ``IGNORED_SCAN_LIMIT`` entries (if not, no receipt either); ``named_like_modules``: those of ``loadable`` counted
    only because their module name is a tracked module's, which they could shadow."""

    loadable: tuple[str, ...]
    other: dict[str, str]
    complete: bool
    named_like_modules: tuple[str, ...] = ()


def _module(path: PurePosixPath) -> str:
    """The module name a Python file gives on the import path: its stem, or its package's for ``__init__.py``."""
    return path.parent.name if path.stem == "__init__" else path.stem


def _import_names(rel: str, roots: Iterable[str]) -> set[str]:
    """The dotted names Python files ``rel`` gives with each of ``roots`` (folders, "." the top) on the import path."""
    path, names = PurePosixPath(rel), set()
    for root in roots:
        if root not in (".", "") and not path.is_relative_to(root):
            continue
        parts = list((path if root in (".", "") else path.relative_to(root)).with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts.pop()
        if parts and all(part.isidentifier() for part in parts):
            names.add(".".join(parts))
    return names


def loadable_changes(change: Change, roots: tuple[str, ...] = ()) -> dict[str, str]:
    """The files the change adds or changes, visible to git, that could change what a test run loads, by
    ``ignored_inputs``' judge (the launch review's I2), each with why: an ``.egg-info`` or ``.dist-info`` folder's
    ``entry_points.txt`` declaring a pytest plugin; a compiled extension module; bytecode (``.pyc``), anywhere; a link
    whose name Python could import; a folder git lists whole and never looks into; and a new Python file, not a test file, whose dotted name, with any import root a
    run uses (the review's ``roots``, the top, ``src``, and each folder pytest puts first for its tests), is that of a
    module the base commit has, and the patch kept, at another path, which it could shadow. Runner, start-up and test
    files are judged elsewhere (the runner check and the weakening detector)."""
    base = set(_paths(_git(change.repo, "ls-tree", "-r", "-z", "--name-only", change.base_commit)))
    tree = base | set(change.files)
    # pytest's own import mode puts the first folder above a test file with no __init__.py first on the path
    basedirs = set()
    for rel in tree:
        if is_test_related(rel):
            folder = PurePosixPath(rel).parent
            while str(folder) not in (".", "") and f"{folder.as_posix()}/__init__.py" in tree:
                folder = folder.parent
            basedirs.add(folder.as_posix())
    import_roots = (*roots, ".", "src", *sorted(basedirs))
    held: dict[str, set[str]] = {}
    for rel in base:   # the base commit's modules the patch kept (one it deleted or moved can no longer be shadowed)
        if rel.endswith(".py") and os.path.lexists(change.repo / _on_disk(rel)[0]):
            for name in _import_names(rel, import_roots):
                held.setdefault(name, set()).add(rel)
    found: dict[str, str] = {}
    for rel in change.files:     # each looked at where git looks (``_on_disk``), and read only where G6 can open it
        path, full, readable = PurePosixPath(rel), change.repo / _on_disk(rel)[0], _disk(change.repo, rel)
        name = path.name.lower()
        if not os.path.lexists(full):
            continue   # deleted
        inside = next((index for index, part in enumerate(path.parts[:-1]) if part.endswith(_METADATA)), None)
        if inside is not None:
            if inside == len(path.parts) - 2 and name == "entry_points.txt" and (
                    readable is None or _declares_plugin(readable)):   # unread, it may declare one
                found[rel] = "it declares a pytest plugin, which pytest loads at start-up"
        elif _linked(full):
            if not path.suffix or name.endswith((".py", ".pyc", ".pth", *_EXTENSIONS)):
                found[rel] = "a link, which can put any code under a name Python imports"
        elif rel.endswith("/"):      # review revmaskfu2a, finding 1: its files are in no listing and in no patch
            found[rel] = ("a folder git lists whole and does not look into (it holds a repository of its own, or a .git "
                          "file), so the files in it, which Python can import, are in no patch")
        elif name.endswith(_EXTENSIONS):
            found[rel] = "a compiled extension module, which Python imports in place of a .py file of the same name"
        elif name.endswith(".pyc"):
            found[rel] = "bytecode, which Python can import in place of the source"
        elif path.suffix == ".py" and rel not in base and not is_test_related(rel):   # a test: the weakening detector
            clash = sorted(other for module in _import_names(rel, import_roots)
                           for other in held.get(module, ()) if other != rel)
            if clash:
                found[rel] = f"a new module named like {shown(clash[0])}, which it can shadow on the import path"
    return found


def ignored_inputs(repo: Path, *, timeout_s: float = GIT_TIMEOUT_S) -> Ignored:
    """The git-ignored files in ``repo`` a test run could load. Loadable (``Ignored.loadable``): an ignored
    ``conftest.py``, ``pytest.toml``, ``.pytest.toml``, ``pytest.ini``, ``.pytest.ini``, ``setup.cfg``, ``tox.ini``,
    ``pyproject.toml``,
    ``sitecustomize.py``, ``usercustomize.py`` or ``.pth`` file; a test-named file (``test_*.py``, ``*_test.py``); a
    ``.py`` file whose module name (its stem, or its package's) is a tracked module's anywhere in the repository,
    which it could shadow on the import path; bytecode outside ``__pycache__`` (``.pyc``: Python imports it when no
    source is beside it, in place of a source further down the path) and a compiled extension module
    (``importlib.machinery.EXTENSION_SUFFIXES``: Python prefers one to a ``.py`` file of the same name); a symbolic
    link or junction, which can put any code under any name (the scan never follows one); and an ``.egg-info`` or
    ``.dist-info`` folder whose ``entry_points.txt`` declares a pytest plugin (the ``pytest11`` group), which pytest
    loads at start-up (review C3). Every other ignored ``.py`` file is listed with its SHA-256 (``Ignored.other``).
    Environments, caches and build output (``_UNSCANNED``, and any folder holding a ``pyvenv.cfg``) are not entered,
    nor is a metadata folder past its ``entry_points.txt``. Not covered: the packages and plugins installed in the
    interpreter's own environment, outside the repository or in a virtual environment inside it; stale bytecode in
    ``__pycache__``; and ignored files of any other kind (data the tests read, say), which are neither judged nor
    bound. ``timeout_s`` bounds each of its git calls."""
    listed = _paths(_git(repo, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z",
                         timeout_s=timeout_s))
    modules = {_module(PurePosixPath(rel)) for rel in _paths(_git(repo, "ls-files", "-z", timeout_s=timeout_s))
               if rel.endswith(".py")}
    loadable: list[str] = []
    named: list[str] = []
    other: dict[str, str] = {}
    seen = 0

    def looked(rel: str) -> Path:
        """Where a path is looked at: a name git listed where git looks (``_on_disk``), one the scan found as found."""
        return repo / (_on_disk(rel)[0] if isinstance(rel, GitName) else rel)

    def opened(rel: str) -> Path | None:
        """Where a path is read: a name git listed only where G6 can open it by that name (``_disk``)."""
        return _disk(repo, rel) if isinstance(rel, GitName) else repo / rel

    def judge(rel: str) -> None:
        path = PurePosixPath(rel)
        name = path.name.lower()
        inside = next((index for index, part in enumerate(path.parts[:-1]) if part.endswith(_METADATA)), None)
        if inside is not None:   # a metadata folder's files: only its own entry_points.txt can load code
            if inside == len(path.parts) - 2 and name == "entry_points.txt" and (
                    opened(rel) is None or _declares_plugin(opened(rel))):   # unread, it may declare one
                loadable.append(rel)
        elif _linked(looked(rel)) or name in _LOADABLE or name.endswith((".pth", ".pyc", *_EXTENSIONS)) or (
                path.suffix == ".py" and (name.startswith("test_") or name.endswith("_test.py"))):
            loadable.append(rel)
        elif path.suffix == ".py" and _module(path) in modules:
            loadable.append(rel)
            named.append(rel)
        elif path.suffix == ".py":
            other[rel] = _digest(opened(rel)) if opened(rel) is not None else "unreadable"

    def folder(rel: str) -> bool:
        """Judge a folder the scan would enter: True when its files are to be read."""
        if _linked(looked(rel)):
            loadable.append(rel)
        elif rel.endswith(_METADATA):
            if (looked(rel) / "entry_points.txt").is_file():
                judge(GitName(rel.raw + b"/entry_points.txt") if isinstance(rel, GitName) else f"{rel}/entry_points.txt")
        else:
            return True
        return False

    def found(complete: bool) -> Ignored:
        return Ignored(tuple(sorted(loadable)), dict(sorted(other.items())), complete, tuple(sorted(named)))

    for entry in listed:
        seen += 1
        if seen > IGNORED_SCAN_LIMIT:
            return found(False)
        rel = GitName(entry.raw.rstrip(b"/"))     # the name git listed, without the slash it ends a folder's with
        if _unscanned(repo, rel):
            continue
        if not entry.endswith("/"):
            judge(rel)
            continue
        if not folder(rel):
            continue
        for top, dirs, files in os.walk(looked(rel)):   # never through a link: os.walk does not follow one
            here = Path(top).relative_to(repo).as_posix()
            dirs[:] = sorted(name for name in dirs if name not in _UNSCANNED
                             and not (Path(top) / name / "pyvenv.cfg").is_file() and folder(f"{here}/{name}"))
            for name in sorted(files):
                seen += 1
                if seen > IGNORED_SCAN_LIMIT:
                    return found(False)
                judge(f"{here}/{name}")
    return found(True)


def read_at(repo: Path, commit: str, rel: str, *, timeout_s: float = GIT_TIMEOUT_S) -> str | None:
    """``rel``'s text at ``commit`` (None when it was not there), with the line endings ``Path.read_text`` gives,
    read with the hardened git call (``_git``: the repository's own configuration may be the agent's), each git call
    within ``timeout_s``. A name git listed (``GitName``) is given to git as its bytes; any other path is first one
    ``inside`` accepts."""
    if not isinstance(rel, GitName):
        rel = inside(repo, rel, "path")
    entry = _listed_at(repo, commit, [rel], timeout_s=timeout_s).get(rel)
    if entry is None or entry[1] != "blob":
        return None
    return _text(blob_bytes(repo, entry[2], timeout_s=timeout_s))


#: The most paths one ``texts_at`` git call names.
_TEXTS_AT_BATCH = 100


def texts_at(repo: Path, commit: str, rels: list[str], *, limit: int | None) -> dict[str, str]:
    """``read_at`` for many files in a few git calls: each of ``rels`` that ``commit`` holds as a regular file of at
    most ``limit`` bytes (any size when None), by path, with the line endings ``Path.read_text`` gives. The sizes come
    from git's tree before any blob is read; the blobs, from one ``git show`` per batch, are cut by those sizes."""
    found: dict[str, str] = {}
    for start in range(0, len(rels), _TEXTS_AT_BATCH):
        batch = [rel if isinstance(rel, GitName) else inside(repo, rel, "path")
                 for rel in rels[start:start + _TEXTS_AT_BATCH]]
        sizes: dict[str, int] = {}
        listed = _listed_at(repo, commit, batch)
        for rel, (mode, kind, _, size) in listed.items():
            if kind == "blob" and mode in ("100644", "100755") and (limit is None or int(size) <= limit):
                sizes[rel] = int(size)
        wanted = [rel for rel in batch if rel in sizes]
        if not wanted:
            continue
        raw = _git(repo, "show", "--no-textconv", *(listed[rel][2] for rel in wanted))   # by object name
        if len(raw) != sum(sizes[rel] for rel in wanted):   # never cut a text G6 cannot account for
            found.update({rel: text for rel in wanted if (text := read_at(repo, commit, rel)) is not None})
            continue
        offset = 0
        for rel in wanted:
            found[rel] = _text(raw[offset:offset + sizes[rel]])
            offset += sizes[rel]
    return found


#: The names a copy never takes: git's own folder, secrets, environments and caches.
_SKIPPED = shutil.ignore_patterns(".git", ".env*", "__pycache__", ".pytest_cache", "*.pyc", ".venv", "venv")


def _copy_ignored(folder: str, names: list[str]) -> set[str]:
    """Bench-style copy, without secrets, environments or links back into the caller's tree (``repository_copy``
    makes the links it allows itself, ``_copy_links``)."""
    return set(_SKIPPED(folder, names)) | {name for name in names if (Path(folder) / name).is_symlink()
                                           or getattr(Path(folder) / name, "is_junction", lambda: False)()}


#: Windows' ERROR_PRIVILEGE_NOT_HELD: making a symbolic link needs a privilege (or developer mode).
_PRIVILEGE_NOT_HELD = 1314
#: Whether links are made as Windows makes them (``_copy_links``): with its separator, and a folder's link apart.
_WINDOWS = os.name == "nt"
#: The most links one resolution follows: past it, a loop.
_MAX_HOPS = 40


def _absolute(text: str) -> bool:
    """Whether a link's text names an absolute path, on this system or on Windows (a drive, a share, a root)."""
    return text.startswith(("/", "\\")) or bool(PureWindowsPath(text).drive)


def _link_of(path: Path) -> tuple[str, bool]:
    """A link's own text, and whether Windows made it a folder's link (a link is never followed to ask)."""
    return os.readlink(path), bool(getattr(os.lstat(path), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_DIRECTORY)


def _resolve_inside(root: Path, rel: str, virtual: dict[str, str]) -> list[str] | None:
    """The components below ``root`` that ``rel`` resolves to, one component at a time: each link on the way is
    replaced by its own text (read from the disk below ``root``, or from ``virtual`` for a link that is not there), so
    nothing outside ``root`` is ever read. None when the path leaves ``root`` (a ``..`` above it, a link naming an
    absolute path) or follows more than ``_MAX_HOPS`` links (a loop). Each part of a name git listed is looked for where
    git looks (``_on_disk``, by ``_in``); a link's own text is the system's."""
    named = isinstance(rel, GitName)
    pending = [GitName(_raw(part)) if named else part for part in PurePosixPath(rel).parts]
    done, hops = [], 0
    while pending:
        part = pending.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            if not done:
                return None
            done.pop()
            continue
        here, path = "/".join([*done, part]), _joined(root, [*done, part])
        text = virtual[here] if here in virtual else os.readlink(path) if _linked(path) else None
        if text is None:
            done.append(part)
            continue
        hops += 1
        if hops > _MAX_HOPS or _absolute(text):
            return None
        pending[:0] = PurePosixPath(text.replace("\\", "/")).parts
    return done


def _joined(root: Path, parts: list[str]) -> Path:
    """``root`` with ``parts`` below it (``_resolve_inside``'s), each as the system is given it (``_in``)."""
    return root.joinpath(*(_in(part) for part in parts))


def _copy_links(copy: Path, links: dict[str, tuple[str, bool]], left: dict[str, str],
                put: Callable[[Path, Path], None]) -> dict[str, str]:
    """Make each of ``links`` (a path in the copy to its link's text, and whether it is a folder's) in ``copy``, then
    keep those that resolve inside the copy, judged on the copy itself after all are made (``_resolve_inside``): one
    that names an absolute path or resolves outside is removed and named in ``left`` with why. On Windows each is made
    with the system's separator (git keeps a link's text with forward slashes, which a Windows link does not resolve),
    and as a folder's link when its target in the copy is a folder. Where this system refuses to make a link for want
    of the privilege (Windows), its target, resolved the same way, is copied in its place with ``put``: returned, path
    to the target copied."""
    deferred: dict[str, str] = {}
    texts = {rel: text for rel, (text, _) in links.items()}
    for rel, (text, folder) in sorted(links.items()):
        if _absolute(text):
            left[rel] = LINK_ABSOLUTE
            continue
        (copy / _in(rel)).parent.mkdir(parents=True, exist_ok=True)
        made = text
        if _WINDOWS:   # CI run 40780356106: a Windows link resolves no forward slash, and a folder's link is its own
            made = text.replace("/", "\\")
            resolved = _resolve_inside(copy, rel, texts)
            folder = folder or (resolved is not None and _joined(copy, resolved).is_dir())
        try:
            os.symlink(made, copy / _in(rel), target_is_directory=folder)
        except OSError as exc:
            if getattr(exc, "winerror", None) == _PRIVILEGE_NOT_HELD:
                deferred[rel] = text
            else:
                left[rel] = LINK_NOT_MADE.format(error=type(exc).__name__)
    outside = [rel for rel in sorted(links)
               if rel not in left and rel not in deferred and _resolve_inside(copy, rel, deferred) is None]
    for rel in outside:   # judged all together first: a link may resolve through another
        os.unlink(copy / _in(rel))
        left[rel] = LINK_OUTSIDE
    materialised: dict[str, str] = {}
    for rel in sorted(deferred):
        resolved = _resolve_inside(copy, rel, deferred)
        source = _joined(copy, resolved) if resolved is not None else copy
        if resolved is None:
            left[rel] = LINK_OUTSIDE
        elif tuple(resolved) == PurePosixPath(rel).parts[:len(resolved)]:
            left[rel] = LINK_LOOP
        elif source.is_file() and not _linked(source):
            put(source, copy / _in(rel))
            materialised[rel] = "/".join(resolved)
        elif source.is_dir() and not _linked(source):
            (copy / _in(rel)).mkdir(parents=True, exist_ok=True)
            for folder, dirs, files in os.walk(source):
                here = Path(folder)
                dirs[:] = sorted(name for name in dirs if not _linked(here / name))
                for name in sorted(files):
                    if not _linked(here / name) and (here / name).is_file():
                        put(here / name, copy / _in(rel) / here.relative_to(source) / name)
            materialised[rel] = "/".join(resolved)
        else:
            left[rel] = LINK_NO_TARGET
    return materialised


#: The build configuration files whose text, as committed at the review's base, can name a generated file a copy takes.
_BUILD_CONFIG = ("pyproject.toml", "setup.cfg", "setup.py")
_QUOTED_PY = re.compile(r"""["']([^"'\s]+\.py)["']""")
#: The most bytes of a generated file G6 reads; a version file is a few hundred.
GENERATED_MAX_BYTES = 64 * 1024
#: The double-underscore names a generated file may bind: any other (``__path__``, ``__builtins__``) is import machinery.
_GENERATED_DUNDERS = frozenset({"__all__", "__version__", "__version_tuple__", "__commit_id__"})
# COPY: why a copy left out a git-ignored file the build configuration names (``report``'s ``generated_left_out``).
GENERATED_TOO_BIG = "left out of the copy: it holds more than {n} bytes, the most G6 reads of a generated file"
GENERATED_UNREADABLE = "left out of the copy: G6 could not read it"
GENERATED_NOT_DATA = ("left out of the copy: it holds more than literal data ({what}, line {line}); the patch's author "
                      "can write a git-ignored file, which is in no diff, and both copies would run its code")


def _literal(node: ast.expr) -> bool:
    """A literal string, integer or None, or a tuple or list of them (``ast.literal_eval``: nothing runs)."""
    try:
        value = ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return False
    return all(item is None or type(item) in (str, int, bool) for item in
               (value if type(value) in (tuple, list) else (value,)))


def _type_expression(node: ast.expr) -> bool:
    """A type written with names, subscripts, tuples, constants and ``|`` only: no call, no attribute."""
    return all(isinstance(part, (ast.Name, ast.Subscript, ast.Tuple, ast.Constant, ast.Load, ast.BitOr))
               or isinstance(part, ast.BinOp) and isinstance(part.op, ast.BitOr) for part in ast.walk(node))


def _not_data(data: bytes) -> str:
    """Why ``data`` (Python source, parsed, never run) is more than the literal data a build writes into a version
    file, "" when it is not. Allowed, at the top of the module only: a docstring first; ``from __future__ import``;
    assignments to plain names (each double-underscore one in ``_GENERATED_DUNDERS``) of a literal (``_literal``),
    annotated or not, an annotation being a type (``_type_expression``); and setuptools-scm's typing stub,
    ``TYPE_CHECKING = False`` then ``if TYPE_CHECKING:`` holding only ``from typing import`` and assignments of a type,
    ``else:`` only assignments of ``object``, with ``TYPE_CHECKING`` bound nowhere else."""
    try:
        tree = ast.parse(data)
    except (SyntaxError, ValueError, MemoryError, RecursionError) as exc:
        return GENERATED_NOT_DATA.format(what="text Python cannot parse", line=getattr(exc, "lineno", None) or 1)

    def names(targets: list[ast.expr]) -> bool:
        return all(isinstance(t, ast.Name) and (not (t.id.startswith("__") and t.id.endswith("__"))
                                                or t.id in _GENERATED_DUNDERS) for t in targets)

    def plain(node: ast.stmt, index: int) -> bool:
        if isinstance(node, ast.Expr):
            return index == 0 and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
        if isinstance(node, ast.ImportFrom):
            return node.module == "__future__" and not node.level
        if isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == "TYPE_CHECKING" for t in node.targets):
                return (len(node.targets) == 1 and isinstance(node.value, ast.Constant)
                        and node.value.value is False)
            return names(node.targets) and _literal(node.value)
        if isinstance(node, ast.AnnAssign):
            return (names([node.target]) and node.target.id != "TYPE_CHECKING" and _type_expression(node.annotation)
                    and (node.value is None or _literal(node.value)))
        if isinstance(node, ast.If):
            return (isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING"
                    and all(isinstance(s, ast.ImportFrom) and s.module == "typing" and not s.level
                            and all(a.name != "TYPE_CHECKING" and a.asname != "TYPE_CHECKING" for a in s.names)
                            or isinstance(s, ast.Assign) and names(s.targets) and _type_expression(s.value)
                            for s in node.body)
                    and all(isinstance(s, ast.Assign) and names(s.targets) and isinstance(s.value, ast.Name)
                            and s.value.id == "object" for s in node.orelse)
                    and not any(isinstance(t, ast.Name) and t.id == "TYPE_CHECKING"
                                for s in (*node.body, *node.orelse) for t in getattr(s, "targets", ())))
        return False

    for index, node in enumerate(tree.body):
        if not plain(node, index):
            return GENERATED_NOT_DATA.format(what=f"a statement of kind {type(node).__name__}", line=node.lineno)
    return ""


def _generated_files(repo: Path, base: str | None = None,
                     deadline: float | None = None) -> tuple[dict[str, bytes], dict[str, str]]:
    """The git-ignored Python files the project's own build writes, which a copy takes, path to the bytes G6 read and
    checked (once: those bytes are what the copy holds and what its SHA-256 is of), and the named ones it left out, path
    to why (worked examples, round 2: black's ``src/_black_version.py``, which hatch-vcs writes at install time and git
    ignores, so no check G6 ran in a copy could import black). A file is taken only when (1) a build configuration file
    at the top (``_BUILD_CONFIG``), as committed at ``base`` (the review's base commit; HEAD when there is none), names
    its path in quotes, inside the repository, so neither the working tree nor a commit after the base can add a name
    (``setup.py`` is no runner file); (2) ``ignored_inputs`` finished its scan and judged the file ``other``: not a
    runner, start-up, path or test file, not named like a tracked module it could shadow, not a link, bytecode or an
    extension; and (3) it holds only literal data (``_not_data``, from the source parsed, never run): the patch's
    author can write the file, it is in no diff, and the base and the patch copies both import it, so code in it could
    forge both halves of a fail-before, pass-after check. Git's calls keep to ``deadline``; a call git refuses takes
    nothing. Not covered: the literal values themselves, the same in both copies.
    SECURITY-SENSITIVE (2026-10-30): reviewed; this is the review's fix."""
    def timeout() -> float:
        return GIT_TIMEOUT_S if deadline is None else min(GIT_TIMEOUT_S, _copy_remaining(deadline))

    named: set[str] = set()
    try:
        for config in _BUILD_CONFIG:
            text = read_at(repo, base or "HEAD", config, timeout_s=timeout())
            for match in _QUOTED_PY.finditer(text or ""):
                rel = match.group(1).removeprefix("./")
                if not _absolute(rel) and ".." not in PurePosixPath(rel).parts and not shape_problem(rel, "path"):
                    named.add(rel)
        if not any((repo / rel).is_file() and not _linked(repo / rel) for rel in named):
            return {}, {}
        scan = ignored_inputs(repo, timeout_s=timeout())
    except RepoRefused:
        return {}, {}
    if not scan.complete:
        return {}, {}
    taken: dict[str, bytes] = {}
    left: dict[str, str] = {}
    for rel in sorted(rel for rel in named if rel in scan.other):   # read by the configuration's own spelling of it
        try:
            if _linked(repo / rel):
                continue
            with (repo / rel).open("rb") as file:
                data = file.read(GENERATED_MAX_BYTES + 1)
        except OSError:
            left[rel] = GENERATED_UNREADABLE
            continue
        if len(data) > GENERATED_MAX_BYTES:
            left[rel] = GENERATED_TOO_BIG.format(n=GENERATED_MAX_BYTES)
        elif why := _not_data(data):
            left[rel] = why
        else:
            taken[rel] = data
    return taken, left


class CopyNotRun(ValueError):
    """A repository copy exceeded its file, byte or time cap before execution."""


def outside_temp(repo: Path, preferred: Path | None = None) -> Path:
    repo = repo.resolve()
    candidates = [preferred, tempfile.tempdir, *(os.environ.get(key) for key in ("TMPDIR", "TEMP", "TMP"))]
    roots = [Path(os.fsdecode(candidate)).resolve() for candidate in candidates if candidate]
    root = next((root for root in roots if root.is_dir()), repo.parent)
    if root.is_relative_to(repo):
        root = next((root for root in [repo.parent, *roots] if not root.is_relative_to(repo) and root.is_dir()), None)
    if root is None:
        raise CopyNotRun(COPY_NO_OUTSIDE)
    return root


def _copy_remaining(deadline: float) -> float:
    component_process.checkpoint()
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise CopyNotRun(COPY_TIME_CAP)
    return remaining


def _copy_caps(files: int, size: int, deadline: float | None) -> None:
    if deadline is not None:
        _copy_remaining(deadline)
    if files > COPY_MAX_FILES:
        raise CopyNotRun(COPY_FILE_CAP.format(n=COPY_MAX_FILES))
    if size > COPY_MAX_BYTES:
        raise CopyNotRun(COPY_BYTE_CAP.format(n=COPY_MAX_BYTES))


@contextmanager
def repository_copy(repo: Path, *, deadline: float, before: dict[str, str] | None = None,
                    report: dict | None = None, base: str | None = None):
    """Copy git's tracked and non-ignored untracked files, and the ignored files the project's build writes that
    ``_generated_files`` allows, named at ``base`` (the review's base commit; HEAD when None) (``report``'s
    ``generated_copied``, path to SHA-256, and ``generated_left_out``, path to why), with bounded reads and old-test
    overlays; every file of each
    submodule folder git does not look into (``_gitlinks``); and each tracked link (git's mode 120000) and each link in
    such a folder as ``_copy_links`` allows. ``report``, when given, receives ``links_left_out`` (path to why) and
    ``links_materialised`` (path to the target copied in its place), each only when it names one. A repository
    holding a submodule that was set up is refused (``G6_E_GIT_SUBMODULE_REFUSED``)."""
    before = before or {}
    stage = _git(repo, "ls-files", "--stage", "-z", timeout_s=min(GIT_TIMEOUT_S, _copy_remaining(deadline)))
    gitlinks = _gitlinks(repo, stage)
    tracked_links = {rel for meta, rel in _entries(stage) if meta.startswith("120000 ")}
    root = repo.resolve()

    def source_of(rel: str) -> Path | None:
        """Where a file of the tree is read: a name git listed where git looks (``_on_disk``), inside by ``_within`` (the
        one containment rule), and never where G6 cannot open it by its name; a caller's or a model's path as ``inside``
        accepts it (its shape, then where it resolves)."""
        if not isinstance(rel, GitName):
            return repo / inside(repo, rel, "file")
        source = _disk(repo, rel)
        if source is not None and not _within(root, source.resolve()):
            raise RepoRefused("G6_E_INPUT_VALIDATION", SAID["outside"].format(what="file", value=shown_name(rel)))
        return source
    known = _paths(_git(repo, "ls-files", "-co", "--exclude-standard", "-z",
                        timeout_s=min(GIT_TIMEOUT_S, _copy_remaining(deadline))))
    # git-ignored files the project's build writes, as read and checked once (SECURITY-SENSITIVE, see there)
    generated, generated_left = _generated_files(repo, base=base, deadline=deadline)
    known = [*known, *(rel for rel in generated if rel not in known)]
    with confine.run_folder(prefix="g6_repo_copy_", dir=outside_temp(repo), ignore_cleanup_errors=True) as scratch:
        copy = Path(scratch) / "repo"
        copy.mkdir()
        tally = [0, 0]   # files and bytes copied

        def put(source: Path, target: Path, data: bytes | None = None) -> None:
            """One file into the copy within the caps: ``data``, else ``source``'s bytes, read in blocks."""
            tally[0] += 1
            _copy_caps(tally[0], tally[1] + (len(data) if data is not None else source.stat().st_size), deadline)
            target.parent.mkdir(parents=True, exist_ok=True)
            if data is not None:
                target.write_bytes(data)
                tally[1] += len(data)
                return
            with source.open("rb") as src, target.open("wb") as dst:
                while True:
                    _copy_caps(*tally, deadline)
                    block = src.read(min(1 << 20, COPY_MAX_BYTES - tally[1] + 1))
                    if not block:
                        break
                    tally[1] += len(block)
                    _copy_caps(*tally, deadline)
                    dst.write(block)
            shutil.copymode(source, target)

        def failed(error: OSError) -> None:
            raise error

        links: dict[str, tuple[str, bool]] = {}
        left: dict[str, str] = {}
        for rel in sorted(set(known) | set(before)):
            _copy_caps(*tally, deadline)
            parts = PurePosixPath(_in(rel)).parts     # the folders looked at, where git looks (``_on_disk``)
            skipped = [part in _copy_ignored(str(repo.joinpath(*parts[:index])), [part])
                       for index, part in enumerate(parts)]
            if (rel in tracked_links and rel not in before and not any(skipped[:-1])
                    and not _SKIPPED(str(repo.joinpath(*parts[:-1])), [parts[-1]]) and _linked(repo / _in(rel))):
                links[rel] = _link_of(repo / _in(rel))
                continue
            if any(skipped) or rel in gitlinks:   # a submodule folder is copied below
                continue
            source = source_of(rel)
            if rel not in before and (source is None or not source.is_file()):
                continue
            put(source, copy / _in(rel), before[rel].encode("utf-8") if rel in before else generated.get(rel))
        for rel in gitlinks:
            parts = PurePosixPath(_in(rel)).parts
            if any(_linked(repo.joinpath(*parts[:end])) for end in range(1, len(parts) + 1)):
                left[rel] = LINK_FOLDER
                continue
            if any(part in _copy_ignored(str(repo.joinpath(*parts[:index])), [part])
                   for index, part in enumerate(parts)) or not (repo / _in(rel)).is_dir():
                continue
            for folder, dirs, files in os.walk(repo / _in(rel), onerror=failed):
                here = Path(folder)
                at = here.relative_to(repo).as_posix()
                skipped_here = _copy_ignored(folder, dirs + files)
                for name in sorted(skipped_here):
                    if _linked(here / name) and not _SKIPPED(folder, [name]):
                        links[f"{at}/{name}"] = _link_of(here / name)
                dirs[:] = sorted(name for name in dirs if name not in skipped_here)
                for name in sorted(files):
                    if name not in skipped_here and (here / name).is_file():
                        put(here / name, copy / at / name)
        materialised = _copy_links(copy, links, left, put)
        if report is not None:
            report.update({key: value for key, value in (("links_left_out", dict(sorted(left.items()))),
                                                         ("links_materialised", materialised),
                                                         ("generated_copied", {rel: hashlib.sha256(data).hexdigest()
                                                                               for rel, data in generated.items()}),
                                                         ("generated_left_out", generated_left)) if value})
        _copy_caps(*tally, deadline)
        token = _COLLECTION_INVENTORIES.set({**_COLLECTION_INVENTORIES.get(),
                                             copy.resolve(): tuple(dict.fromkeys([*known, *before]))})
        try:
            yield copy
        finally:
            _COLLECTION_INVENTORIES.reset(token)


def _copy_snapshot(repo: Path, *, deadline: float | None = None) -> dict[str, str]:
    """A copy's own record of its files, read before and after a run in it: each file's SHA-256, and each link the copy
    holds (``_copy_links``) as its own text, never followed."""
    from g6.integrity import in_cache
    def unreadable(error):
        raise error

    found, size = {}, 0
    for folder, dirs, files in os.walk(repo, onerror=unreadable):
        _copy_caps(len(found), size, deadline)
        for name in dirs:
            rel = (Path(folder) / name / '_').relative_to(repo)
            if in_cache(rel):
                raise CopyNotRun("G6_E_EXECUTION_ARTIFACT_UNAVAILABLE: a cache directory is present in the copy: "
                                 + rel.parent.as_posix())
        ignored = _copy_ignored(folder, dirs + files)
        for name in sorted(ignored):
            if _linked(Path(folder) / name):
                _copy_caps(len(found) + 1, size, deadline)
                found[(Path(folder) / name).relative_to(repo).as_posix()] = "link:" + os.readlink(Path(folder) / name)
            elif not (Path(folder) / name).is_dir():
                rel = (Path(folder) / name).relative_to(repo)
                kind = 'cache' if in_cache(rel) else 'excluded'
                raise CopyNotRun(f"G6_E_EXECUTION_ARTIFACT_UNAVAILABLE: an {kind} input is present in the copy: "
                                 + rel.as_posix())
        # Copy exclusions cannot prune an execution manifest: every ordinary directory can hold importable source.
        # Links retain their own text above and are checked by the existing complete-copy binding.
        dirs[:] = [name for name in dirs if not _linked(Path(folder) / name)]
        for name in files:
            if name not in ignored:
                path = Path(folder) / name
                _copy_caps(len(found) + 1, size + path.stat().st_size, deadline)
                digest = hashlib.sha256()
                with path.open("rb") as handle:
                    while True:
                        _copy_caps(len(found) + 1, size, deadline)
                        block = handle.read(min(1 << 20, COPY_MAX_BYTES - size + 1))
                        if not block:
                            break
                        size += len(block)
                        _copy_caps(len(found) + 1, size, deadline)
                        digest.update(block)
                found[path.relative_to(repo).as_posix()] = digest.hexdigest()
    return found


@contextmanager
def _base_revision(change: Change, copy: Path, deadline: float, keep: frozenset[str] = frozenset(),
                   materialised: dict[str, str] | None = None, *, restore_to: Path | None = None):
    """Temporarily restore all base-revision differences in the bounded replay copy, except the files and folders
    ``keep`` names, which stay as the copy has them. A changed link (at the base or in the copy), or a change at a
    link the copy holds as its target's copy (``materialised``: the copy's ``links_materialised``), or below its
    target, cannot be put back as it was: ``CopyNotRun`` (``OLD_BASELINE_NOT_RUN``).
    ``restore_to``, when given, is a caller-owned fresh folder for the saved patch bytes; the copy then keeps its
    base revision on exit. Otherwise restoration is to the copy, as before."""
    from contextlib import ExitStack

    diffed, others = _private(change.repo, change.base_commit,   # never the repository's index (the review of VS-4)
                              ("diff", "--name-only", "--no-renames", "-z"),
                              ("ls-files", "--others", "--exclude-standard", "-z"))
    changed = set(_paths(diffed)) | set(_paths(others)) | _tracked_new(change.repo, change.base_commit)   # F4
    changed.update(change.held)   # changed, though git's index flags hide them from its diff (review C2)
    changed = {rel for rel in changed if not any(rel == kept or rel.startswith(kept + "/") for kept in keep)}
    base = {}
    for meta, rel in _entries(_git(change.repo, "ls-tree", "-r", "-l", "-z", change.base_commit)):
        mode, kind, oid, size = meta.split()
        if rel in changed:
            base[rel] = (mode, kind, oid, size)
    count, size = 0, 0
    copied_in = [path for pair in (materialised or {}).items() for path in pair]
    root = copy.resolve()
    with ExitStack() as restore:
        for rel in sorted(changed):
            if (base.get(rel, ("",))[0] == "120000" or _linked(copy / _in(rel))
                    or any(rel == path or rel.startswith(path + "/") for path in copied_in)):
                raise CopyNotRun(OLD_BASELINE_NOT_RUN)
            parts = PurePosixPath(_in(rel)).parts     # looked at, and written, where git looks (``_on_disk``)
            if any(part in _copy_ignored(str(change.repo.joinpath(*parts[:index])), [part])
                   for index, part in enumerate(parts)):
                continue
            target = _disk(copy, rel) if isinstance(rel, GitName) else copy / inside(copy, rel, "file")
            if target is None or not _within(root, target.resolve()):   # inside the copy, by the one containment rule
                raise CopyNotRun(OLD_BASELINE_NOT_RUN)
            current = target.read_bytes() if target.is_file() else None
            count += 1
            size += len(current) if current is not None else 0
            _copy_caps(count, size, deadline)
            saved = target
            if restore_to is not None:
                saved = (_disk(restore_to, rel) if isinstance(rel, GitName)
                         else restore_to / inside(restore_to, rel, "file"))
                if saved is None or not _within(restore_to.resolve(), saved.resolve()):
                    raise CopyNotRun(OLD_BASELINE_NOT_RUN)
                saved.parent.mkdir(parents=True, exist_ok=True)
            if current is None:
                restore.callback(saved.unlink, missing_ok=True)
            else:
                restore.callback(saved.write_bytes, current)
            if rel in base:
                mode, kind, oid, length = base[rel]
                if kind != "blob" or mode not in ("100644", "100755"):
                    raise CopyNotRun(OLD_BASELINE_NOT_RUN)
                size += int(length)
                _copy_caps(count, size, deadline)
                data = _git(change.repo, "cat-file", "blob", oid,
                            timeout_s=min(GIT_TIMEOUT_S, _copy_remaining(deadline)))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            elif target.is_file():
                target.unlink()
        yield


def run_before(change: Change, *, roots: tuple[str, ...] = (), timeout_s: int = DEFAULT_TIMEOUT_S,
               network: bool = False, require_isolation: bool = False, observer: Callable | None = None) -> dict[str, dict]:
    """Execute the old changed/deleted tests against copied current code, never overwrite the caller's tests.

    Same file/time caps as the main run. All old files are restored together for cross-file imports; each file gets
    a fresh copy so a previous test cannot contaminate the next file's evidence. Git metadata is never copied. A
    ``not_run`` entry made after the old-code baseline ran carries that baseline's verdict (``baseline``), and, when
    the baseline passed but the new run did not match its tests, the new run's verdict (``patched``). A file of
    ``change.before`` that ``change.renamed`` moved there runs at its old path at the base commit, where the new one
    is absent, and its tests are matched across the move (review I6). ``require_isolation``: a run no backend would
    confine is refused before it starts, and that refusal is raised, not returned (``run``).
    ``observer`` optionally captures identity before each actual side's run and takes
    its raw result before comparison can discard it. Observer failures are nonfatal.
    """
    from g6.harness import environment_failure

    bound = max(1, min(int(timeout_s), MAX_TIMEOUT_S))
    started, results = time.monotonic(), {}
    old_path = {new: old for old, new in change.renamed.items()}

    def observed_run(copy, ids, side, **kwargs):
        notify = None
        try:
            notify = observer(copy, ids, side=side) if observer is not None else None
        except Exception:
            pass  # Optional session recording cannot affect replay.
        ran = _run(copy, ids, **kwargs)
        try:
            if notify is not None:
                notify(ran)
        except Exception:
            pass
        return ran

    def moved(outcomes: dict | None, old: str, new: str) -> set[str]:
        """The test ids of a base run at ``old``, as they read at ``new``."""
        return {new + node[len(old):] if node == old or node.startswith(old + "::") else node for node in outcomes or {}}

    for index, rel in enumerate(sorted(change.before)):
        remaining = bound - (time.monotonic() - started)
        if index >= MAX_DERIVED:
            results[rel] = _not_run_report(OLD_TEST_LIMIT.format(n=MAX_DERIVED))
            continue
        if remaining < 1:
            results[rel] = _not_run_report(SAID["timed_out"].format(seconds=bound))
            continue
        try:
            report: dict = {}
            with repository_copy(change.repo, deadline=started + bound, before=change.before, report=report,
                                 base=change.base_commit) as copy:
                with _base_revision(change, copy, started + bound, materialised=report.get("links_materialised")):
                    baseline = observed_run(copy, [old_path.get(rel, rel)], "base", roots=roots,
                                            timeout_s=bound, network=network, copied=True,
                                            python=interpreter(change.repo), scratch_dir=copy.parent,
                                            deadline=started + bound, links=report, require_isolation=require_isolation)
                base_report = read_report(baseline)
                baseline = base_report.wire()
                base_reading = established(base_report, sources=getattr(change, "sources", None))
                # the baseline counts only as the one statement gives it: a pass of the base commit's own code
                if (base_reading.of() != PASSED
                        or baseline.get("not_passed") or baseline.get("deselected") or not base_report.phases):
                    reason = baseline.get("said") or "; ".join(baseline.get("setup_errors", {}).values())
                    whose = base_reading.withheld or ("no_result" if base_reading.of() == "unknown" else "")
                    results[rel] = _not_run_report(reason or OLD_BASELINE_NOT_RUN, baseline=baseline["verdict"],
                                                   baseline_withheld=whose)
                    if environment_failure.stopped(base_report, old_path.get(rel, rel)):
                        from g6.context.redact import mask_paths, scrub

                        messages = {**baseline.get("messages", {}), **baseline.get("failure_messages", {})}
                        failure = "\n".join(message for node, message in messages.items()
                                            if report_covers(old_path.get(rel, rel), base_report.full(node)))
                        results[rel].update(environment_checks=[rel], environment_control={
                            **baseline["environment_control"], "scope": "baseline",
                            "failure": mask_paths(scrub(" ".join(failure.split())))[:300]})
                    continue
                remaining = bound - (time.monotonic() - started)
                if remaining < 1:
                    results[rel] = _not_run_report(SAID["timed_out"].format(seconds=bound))
                    continue
                results[rel] = observed_run(copy, [rel], "patch", roots=roots, timeout_s=int(remaining), network=network,
                                    copied=True, python=interpreter(change.repo), scratch_dir=copy.parent,
                                    deadline=started + bound, links=report, require_isolation=require_isolation)
                patch_report = read_report(results[rel])
                results[rel] = patch_report.wire()
                if (not patch_report.valid or moved(base_report.phases, old_path.get(rel, rel), rel) != set(
                        patch_report.phases)):
                    reason = results[rel].get("said") or (SAID["collection_error"] if results[rel]["verdict"] == FAILED
                                                         and not results[rel].get("failed_ids") else OLD_BASELINE_NOT_RUN)
                    results[rel] = _not_run_report(reason, baseline=PASSED, patched=results[rel]["verdict"])
                    if environment_failure.stopped(patch_report, rel):
                        from g6.context.redact import mask_paths, scrub

                        messages = {**patch_report.data.get("messages", {}),
                                    **patch_report.data.get("failure_messages", {})}
                        failure = "\n".join(message for node, message in messages.items()
                                            if report_covers(rel, patch_report.full(node)))
                        results[rel].update(environment_checks=[rel], environment_control={
                            **patch_report.data["environment_control"], "scope": "patch",
                            "failure": mask_paths(scrub(" ".join(failure.split())))[:300]})
        except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
            raise
        except (OSError, RepoRefused, CopyNotRun) as exc:
            if require_isolation and getattr(exc, "code", "") == ISOLATION_UNAVAILABLE:
                raise
            results[rel] = _not_run_report(str(exc))
    return results


# COPY: reason for old tests omitted by the replay's file cap (A1 amendment B).
OLD_TEST_LIMIT = "the safety ceiling of {n} old test files was reached (bounds execution overhead)"


def run_at_base(change: Change, tests: list[str], *, roots: tuple[str, ...] = (), timeout_s: int = DEFAULT_TIMEOUT_S,
                network: bool = False, overlay: dict[str, str] | None = None, require_isolation: bool = False,
                receipt: bool = False, _execution_snapshot: dict | None = None) -> dict:
    """``tests`` (files, folders or ``file::test`` ids) as they are now, run against the base commit's code: in a copy
    (``repository_copy``, with its caps), every file the change touched is put back as it was at the base commit
    (``_base_revision``) except the files and folders ``tests`` name, which keep their text now. A check that passes
    here does not need the patch to pass (review I8). The repository itself is never written. With ``receipt=True``
    the copied run gets its own digest-bound receipt for outcome learning, never one for the original artifact.
    An explicit ``not_run`` report when the copy or the run
    could not be made. ``overlay`` ({path: text}) adds files to the copy only, as ``repository_copy``'s ``before``
    does; ``require_isolation`` refuses a run no backend confines (``_run``), and that refusal is raised, not returned.
    ``_execution_snapshot`` privately receives the base copy's files only when the run's starting digest agrees;
    a failed capture leaves it empty and never changes the ordinary run or its report."""
    bound = max(1, min(int(timeout_s), MAX_TIMEOUT_S))
    deadline = time.monotonic() + bound
    if _execution_snapshot is not None:
        _execution_snapshot.clear()
    try:
        keep = frozenset(inside(change.repo, test, "test").partition("::")[0].rstrip("/") for test in tests)
        report: dict = {}
        with repository_copy(change.repo, deadline=deadline, before=overlay, report=report,
                             base=change.base_commit) as copy:
            with _base_revision(change, copy, deadline, keep=keep, materialised=report.get("links_materialised")):
                captured = None
                if _execution_snapshot is not None:
                    try:
                        captured = _copy_snapshot(copy, deadline=deadline)
                    except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
                        raise
                    except (OSError, ValueError, RepoRefused):
                        pass  # no attribution; the ordinary run is still made
                ran = _run(copy, tests, roots=roots, timeout_s=bound, network=network, copied=True,
                           python=interpreter(change.repo), scratch_dir=copy.parent, deadline=deadline,
                           require_isolation=require_isolation, links=report, receipt=receipt,
                           _receipt_repository=change.repo, observe=True)
                if captured is not None and ran.get("source_before") == ledger.digest(captured):
                    _execution_snapshot.update(captured)
                return ran
    except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
        raise
    except (OSError, RepoRefused, CopyNotRun) as exc:
        if require_isolation and getattr(exc, "code", "") == ISOLATION_UNAVAILABLE:
            raise
        return _not_run_report(str(exc))


def probe_repo(scratch: Path) -> Path:
    """A one-test git repository in ``scratch`` for the census probe: nothing of the owner's is read. Its test file is
    untracked, which the run does not mind."""
    repo = Path(scratch) / "probe"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_probe.py").write_text("def test_probe():\n    assert 1 + 1 == 2\n", encoding="utf-8")
    _git(repo, "init", "-q")
    return repo
