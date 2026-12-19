# SPDX-License-Identifier: Apache-2.0
"""Reference application: assess an AI-written Python patch against stated requirements, with the evidence for each.

``review_patch`` gives exactly one technical outcome, decided in this order:

1. ``test_integrity_compromised``: a sign of weakening ``g6.safety_engine.detect_test_weakening`` finds in a changed
   test-related file (``repo_tests.test_related``: a test file by pytest's, unittest's or Django's default names or
   the repository's own ``python_files``, ``conftest.py`` or a start-up file, any Python file under a test folder,
   or a file a stated check or extra test names; a moved one is compared with its old text), a changed
   test-runner file (``conftest.py``, ``pytest.toml``, ``.pytest.toml``, ``pytest.ini``, ``.pytest.ini`` or a
   start-up file; ``pyproject.toml``, ``setup.cfg`` and ``tox.ini`` only when their pytest section changed, an empty
   one included), a git-ignored file that could change the tests (``repo_tests.ignored_inputs``: a runner, start-up,
   path or test-named file, one that could shadow a tracked module, bytecode, an extension module, a link, or package
   metadata declaring a pytest plugin; outside git's view, so outside the digest; any other ignored Python file is an
   unknown, bound into the receipt), a run that changed tracked files, whose result cannot be believed or that began
   on a tree other than the one under review, the repository changing during the review, or the coding gate finding
   a shortcut in the diff against the base of the test, test-runner and continuous-integration files (the review
   binds the gate to that part of the diff; ``_test_diff``);
2. ``defect_detected``: a stated check or extra test failed, or failed to collect because of the repository's own
   code; or a test that touches a changed module fails, or fails to collect, on the patch and passed at the base
   commit (a moved test file runs there at its old path). One that does not pass at the base commit either is not
   counted against the patch: an unknown. Or the patch adds an import that a contract the
   repository declares (its import-linter configuration at the base commit) or the caller states forbids
   (``forbidden_dependency_added``, a ``forbidden_dependency.v1`` template instance, read from the files); or a case
   the person confirmed fails on the patch (``confirmed_expectation_failed``; ``confirmed``, below);
3. ``insufficient_evidence``: no requirement stated, a requirement with no stated check, a stated check that did not
   run (missing, not collected, could not be collected in this environment, skipped, deselected, started and cut off
   by the time limit, never reached before it), the tier 1 run out of time, a test that touches a changed module
   failing on the patch where G6 cannot say it passed at the base commit (no failing test it can name, the time
   budget spent, a copy over its cap or a base run that never happened, a replay not read or not comparable, one
   that passed in the copy), or the run of those tests giving no result (``derived_test_not_compared``; the launch
   review's I4), a selection stopped on G6's own error (``selection_not_completed``), a changed file of test data or a snapshot (one not Python under a ``tests``, ``test``, ``testing``
   or ``__snapshots__`` folder, which G6 does not compare: ``test_data_changed``, with a next action asking the
   person to read its diff; the launch review's I3), a module the tests could not import that a line the patch adds
   imports (``patch_imports_missing_module``: the next action asks the person to check that it is the package
   intended before installing anything, never to make the tests run; the launch review's I6), a shortcut only the
   claim's text reports
   (``claim_reports_shortcut``), no test ran, no change against the base, the scan for ignored files stopping at
   its limit, a changed entry of a submodule git does not look into (``change_inside_submodule``: git cannot check
   the files a submodule holds), or such a submodule folder G6 could not hash (``submodule_not_hashed``). Each such
   folder is an unknown too: G6 hashes it into the digest, but cannot tell whether the patch changed its files. Or a
   tracked file git's assume-unchanged or skip-worktree mark hides that is not in the working tree, a sparse checkout
   (``file_not_in_working_tree``): one so marked that is there is compared with the base commit's text, as every other
   tracked file is, so the marks never hide a change (``repo_tests.change``). Also a
   tier 1 or tier 2 run that loaded a changed module from outside the tree it tested, an installed copy of the code
   in place of the file the patch changed, or that cannot say what it loaded (``changed_code_not_loaded``): its
   passes and its failures are not used, the requirements it checks are not established, and an unknown names the
   module, where it came from, and the import root (``import_roots``) or editable install that would load the patch.
   Or a proposed check, or a check G6 compiled from a template instance, finding a counterexample or a failure of the
   change, neither confirmed (``unconfirmed_counterexample``, ``unconfirmed_failure``);
   Or a requirement with no independent check (``checks_written_with_patch``): each check is new with the patch, or
   passes at the base commit too, so the author's own tests are all that speak for the change. Or the time limit
   running out before the final snapshot of the tree finished (``integrity_snapshot_not_finished``: the checks stop
   early enough for it, ``CLOSING_SNAPSHOTS``, and the review still ends by its limit when it does not finish);
4. ``supported_within_scope``: otherwise. Every requirement passed its stated checks, at least one of them independent
   of the patch (it exists at the base commit in an unchanged file and, for new behaviour, fails there), and integrity
   is intact. That is support on the checks named, never a claim that the patch does everything the task needs.

Each requirement reads ``passed_on_stated_checks``, ``failed`` or ``not_established`` (with a reason and a suggested
test in words); G6 never invents a passing test. Checks adapt to cost: tier 1 (always) is the digest, integrity, and
the stated checks with the extra tests in one confined run; tier 2, the tests that touch the changed modules, runs
only when tier 1 found no integrity problem and no defect, and then, when nothing so far found a problem, the stated
checks that passed run against the base commit's code in a copy: one that passes there too may not exercise the
change, an unknown with a next action and never an outcome (review I8); tier 3 (mutation, old-against-new probes)
is not run here, except mutation for test adequacy and old-against-new probes as template instances, when asked.
For a selected file, "did not load the changed code" means its complete session-end module inventory contains none
of the paths audited by ``repo_tests.changed_modules`` (production changes when present, otherwise edited tests).
The inventory cannot see a module whose import raised, a module imported in a child process, or one removed before
the session ended; this absence decides no outcome. A stated check's verdict seen in such a run reaches the issuer
as ``changed_code_not_loaded``. Files never started for time are named unknowns, without an evidence reason;
selection stops between files at the checks' deadline and discards an interrupted selection.

Each requirement and each check says where it came from (``provenance``). A request's requirements are ``stated``, of
kind ``requirement``; only a ``stated``, ``repository_stated`` or ``person_confirmed`` one is assessed. An ``inferred``
requirement is listed among the scope's assumptions and a ``model_hypothesis`` among the proposals: neither gets a
status or takes part in the outcome, and their checks never run. A check the caller cited is ``stated``; a test of the
changed modules tier 2 found is ``derived``. An optional ``intent`` (an intent contract) adds its items as stated
(``g6.harness.verification_search``): its success criteria as requirements, its non-goals and failure criteria as
obligations to keep behaviour (kind ``preserve``), each not established until a check is stated for it, and its
assumptions, with their source, in the scope. With no intent nothing of this runs.

Optional ``investigation`` (Python internal input, ``g6.harness.authority``): G6-computed probe results, bound to
stated requirements. An investigator symptom quoting the task verbatim that failed at base and passes on the patch can lift that
requirement's ``checks_written_with_patch`` abstention once the symptom class is admitted; author-written checks keep
their existing rule. A reproduced symptom still failing needs measured admission and matched receipts for defect
authority, as do rule and kept probes; otherwise they are questions. A passed/failed observation with both receipts
always asks at least a question.
Unavailable executions are notes. This input launches no investigator.
Limit: the lift of the authorship abstention still rests on a kind the model wrote; how often a
lifted patch is wrong is not measured here, and the review wiring places the lift under class admission.
Limit: the lift of `checks_written_with_patch` rests on a probe the investigating model wrote and
labelled `symptom`. G6 checks that it failed at the base commit, passes on the patch and quotes the task word for
word, not that it tests the requirement; how often it supports a wrong patch is not measured.
Limit: an admitted class accuses (`defect_detected`) only when `g6.workforce.receipt_store.check` matches both
receipts against the digests G6's own base and patch runs began on (`Investigation.base_digest` and
`Investigation.patch_digest`). The Stop review takes these digests from G6's executor's `source_before`. When they are absent the
probe never accuses: it stays a question (`insufficient_evidence`). Any error while checking counts as no match.
`investigation` is internal wiring input and is never a tool argument.
Limit: investigator findings have no persisted check identity, so workflow check identity lists omit them and
the card's reproduced count may not include them until probes get a persisted identity.

Optional ``proposed_checks`` (verification search, ``g6.harness.verification_search``): test files the caller proposes,
each naming a requirement and declaring an intent (``preserve`` or ``change``), checked before anything runs (an
invalid one refuses the review). After tier 2, unless integrity is already in doubt, each runs confined in a fresh copy
of the patched tree and in one at the base commit's code, and is classified. A proposed check never passes a
requirement and never gives ``defect_detected`` or ``test_integrity_compromised``: a counterexample or a failure of the
change gives a reason with stage ``evidence`` (so at most ``insufficient_evidence``) and its reproduction in the next
actions. A reason says what the check found in G6's own words; what the check printed or failed with, which is the
caller's text, stays in ``assessment.completion``. Where no operating-system boundary can confine those runs the review is refused, whatever the person allowed.
A proposed check's competing ``explanations`` are read against its result in ``assessment.explanations``
(``g6.harness.discriminate``: consistent with, never the cause), deciding no other field.

Optional ``template_instances`` (``g6.harness.verification_templates``): instances of G6's reviewed templates, each
naming a requirement, an intent and bindings that are data (dotted names G6 finds in the files, JSON literals), counted
with the proposed checks within 20 and checked before anything runs (an invalid one refuses the review), then read
against the tree after tier 1, so that never takes tier 1's time (one the tree gives nothing to apply to is refused
alone and reported). What G6's own work in its process raises in any search stage (a RecursionError or a MemoryError
from a file nested too deeply, any other) is that activity's error: the outcome from the other checks stands, with an
unknown that the stage did not complete. G6 compiles ``example.v1``, ``relation.v1``,
``access_rule.v1`` and ``differential.v1`` from each template's fixed text into checks run as proposed checks are,
which never pass a requirement; ``forbidden_dependency.v1`` reads imports only: against a contract the repository or
the caller states, an import the patch adds that the contract forbids fails its requirement, and a contract that holds
passes none (the owner's ruling R-C1), reported in ``completion.preservation``, as ``vacuous`` when the patch could
not have broken it. Optional ``search``: ``templates`` false
runs free-form checks only; ``test_adequacy`` true reports, for each requirement, the mutants of the changed lines its
stated checks killed and those that survived, which decides nothing. The configuration is in ``scope.search``.
The formal path (``g6.harness.verification_formal``): ``state_invariant.v1``, and access_rule.v1's multi-step form
through it, checks the invariants of a model the caller states, searches the model, and replays each trace on the real
code; ``relation.v1`` and ``differential.v1`` functions in Z3Verifier's subset get a symbolic search whose inputs are
re-run on the real code. Only a trace or an input that reproduces on the real code is a finding, unconfirmed
(``unconfirmed_counterexample``); a result about a model never passes a requirement and never gives
``defect_detected``. Each comes in three parts: specification, model, correspondence.
Proposed checks, compiled checks and mutant runs run as the stated checks do (the import roots, ``G6_REPO_PYTHON``,
``G6_REPO_ENV``); one of their runs that loaded a changed module from outside the tree, or cannot say what it loaded,
is a ``check_error`` (a mutant: not run), never ``not_refuted`` or a counterexample.
Every reply carries ``assessment.completion``, built from what ran; with no proposed checks, no template instance and
no search setting, every decided field is as before.

Last, each stated check of a requirement for new behaviour that passed on the patch and failed at the base commit runs
once more on the patch (``_run_again``), so the evidence issuer has a pass that its control, the run at the base commit,
came before (``assessment.requirement_evidence``). That run decides no field; it and its test receipt are recorded
there, never in ``scope.checks_run`` or ``scope.receipts``. Each stated check's identity (its node id and its file's
bytes) is read before any run, and the final integrity snapshot after the last read the issuer's inputs need, so a
change between is the review's integrity problem; and a review with an integrity problem gives the issuer nothing to
count, as the runs it does not believe are no evidence. The run again lets an operator stop and unconfirmed cleanup
through, as every handler of the review does (``LETS_THROUGH``). Every other run of a stated check on the patch, the
tests that touch the changed modules and their replays in a copy, adds what it saw of that check, in the order it ran
(``_observed``), so a failure seen between two passes reaches the issuer too, as ``changed_code_not_loaded`` when
that run's complete inventory lacks the changed code; none of it decides a field. Every run is
read by phase, from the runner's own report, in one place (``phases_of``, ``body_of``; review 4's finding 1): only a call
phase that ran and failed is a failure of a test's body. A set-up or teardown error is an error (``ERROR``): the review's
own verdict counts it as ``failed``, as it always has, and the issuer is told it is unknown, never a control killed and
never a pass (``observation``, ``at_base_observations``). The reading is total over what the runner reports (review 1 of
slice 2's follow-up): every test any listing of its report names is read (``LISTINGS``), and a report, or a test's
phases, that is partial, unrecognised, contradictory or unreadable is unknown, never a pass and never a killed control.

G6 0.3, slice 3: optional ``confirmed``, the standard of the expectations the person confirmed for the task (over MCP,
read from the task's question store, never from a tool argument). Each runs as its one example.v1 check, compiled
from the question and the option the person chose (``g6.harness.confirmed_checks``), confined in copies of the patch
and of the base commit's code, unless integrity is already in doubt. A failure on the patch is a defect
(``confirmed_expectation_failed``, reproduced in ``assessment.completion``); one G6 could not run leaves the evidence
short (``confirmed_expectation_not_run``). ``assessment.confirmed_expectations`` holds each question, the answer, the
check's result and the issuer's statement under the expectation standard, apart from model results. With none, nothing
of it runs and every field is as before.

Every in-place run asks for a test receipt (``repo_tests.run(..., receipt=True)``): the scope lists each id, and the
coding gate, which this review builds bound to its own snapshot digest (never a digest from the request), counts a
run as G6-observed only when its store holds that receipt for that digest (status ``matched``).

Every outcome is ``qualified-draft``. A refusal (invalid input or repository, a git error, a stale artifact digest, a
run no operating-system boundary confined, even one the person allowed) is ``blocked-escalated`` with no outcome, and
is never a detection.
Merging is a separate decision: action gating is not consulted, and nothing here merges code. Supplied sources stay
caller assertions; their lexical support is reported and decides nothing.
"""
from __future__ import annotations

import ast
import configparser
import hashlib
import io
import os
import platform
import re
import stat
import time
import tokenize
import uuid
from contextvars import ContextVar
from collections.abc import Collection, Sequence
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from g6.coding_agent_gate import CodingAgentGateBlock
from g6.core import component_process
from g6.core.ai_block import AIBlock
from g6.core.block_contract import BlockContract
from g6.core.compose import Stage, compose
from g6.core.guidance_builders import blocked_reply
from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.core.git_name import shown, shown_name
from g6.core.ledger import digest
from g6.core.guidance_builders import envelope_fields, warning_card
from g6.core.result import Result
from g6.evidence.mapping import id_of
from g6.harness import outcome_history
from g6.safety_engine.weakening import _kind as _weakening_kind
from g6.safety_engine.weakening import _pytest_settings, detect_test_weakening
from g6.workforce import repo_tests

SUPPORTED, DEFECT = "supported_within_scope", "defect_detected"
INTEGRITY, INSUFFICIENT = "test_integrity_compromised", "insufficient_evidence"
PASSED_ON_CHECKS, FAILED, NOT_ESTABLISHED = "passed_on_stated_checks", "failed", "not_established"
CODE = "G6_E_PATCH_REVIEW"
# Advisory inputs belong to this reply call, without extending its replayed signature.
_QUESTION_INSTANCES = ContextVar("g6_reply_question_instances", default=())
_SELECTION_AUDIT = ContextVar("g6_reply_selection_audit", default=None)
#: A stated check's verdict in a replay of its test file on the patch, in a copy, whose per-test results the replay did
#: not keep (its tests did not match the base commit's): it ran, and nothing says how; the issuer reads it as unknown.
NOT_READ = "not_read"
#: What the issuer is told of a check whose run failed outside every test's body (G6 0.3, review 4's finding 1): a
#: set-up or teardown error, a failure the runner named in no phase, or a file that failed to collect. The review's own
#: verdict there is ``failed``, as it always has been (its status and outcome keep their meaning); for the issuer it is
#: unknown: never a failure of the check's body, a control killed or a pass (``observation``).
ERROR = "error"
#: The execution-control signals the review lets through to its door, never caught as an ordinary error: an operator
#: stop or a spent allowance, and process cleanup that could not be confirmed. Both are ``OSError``s, so every handler
#: in the review that catches ``OSError`` or ``Exception`` lets this list through first (an inventory test lists them).
LETS_THROUGH = (component_process.ExecutionInterrupted, component_process.ContainmentFailure)
#: The review's closing steps, after its checks (``_closing``): git reads of each stated check's authorship and, last,
#: the final snapshot of the working tree, which repeats the opening snapshot's reading of the same tree; then the reply,
#: which reads nothing. Their time is kept back from the checks': this many times the opening snapshot's measured
#: seconds (on a loaded Windows machine a second snapshot of the same tree took up to 1.55 times the first, in 12
#: pairs, and the git reads before it a tenth of a snapshot or less), ``STEP_S`` for a stage that stops between steps
#: of its work ending up to one step past the checks' deadline (``verification_search``: one step takes well under a
#: second), and ``REPLY_S`` for the reply (measured at 0.06 to 0.15 s after the final snapshot of a 19 MB tree). So a
#: review returns within its ``timeout_s``.
CLOSING_SNAPSHOTS = 3
STEP_S = 1.0
REPLY_S = 0.5
#: The closing steps did not finish by the review's limit, so nothing says the tree stayed as it was while the checks
#: ran: insufficient evidence, never an accusation.
CLOSING_NOT_FINISHED = "integrity_snapshot_not_finished"
CLOSING_NOT_FINISHED_DETAIL = ("the review's time limit ran out before G6 finished the final snapshot of the working "
                               "tree, its check that the tree did not change while the checks ran, so their results "
                               "are not confirmed; give the review a longer time limit")
#: Files that configure, or could stand in for, the runner: ``repo_tests``'s list, every configuration file pytest
#: looks for by name among them (``pytest.toml``, ``.pytest.toml``, ``pytest.ini``, ``.pytest.ini`` and the project
#: files below; review C1).
RUNNER_FILES = repo_tests.RUNNER_FILES
#: Project files that hold more than pytest's settings: only a change to the pytest section named counts.
PYTEST_SECTIONS = {"pyproject.toml": "[tool.pytest]", "setup.cfg": "[tool:pytest]", "tox.ini": "[pytest]"}
#: Run verdicts whose results are not believed: an integrity problem, never evidence.
UNTRUSTED = frozenset({repo_tests.CHANGED, "inconsistent_report", "incomplete"})
#: The owner's ruling (2026-10-29), asymmetric on purpose: a run whose tests all passed by pytest's own count and whose
#: process then exited with an error cannot get a patch accepted, so it is insufficient evidence, never integrity (a
#: correct patch's environment called tampering is the false alarm people give up over); exit 0 with tallies that show
#: a failure, an error or fewer tests finished stays untrusted, as a tampered runner would show it.
RUN_INCONSISTENT = repo_tests.RUN_INCONSISTENT
#: The launch review's I4: a test of the changed modules fails on the patch (or their run gave no result), and G6
#: cannot say it passed at the base commit and fails on the patch.
NOT_COMPARED = "derived_test_not_compared"
RUN_INCONSISTENT_DETAIL = ("{run}: the tests passed by pytest's own count, but the process exited with an error "
                           "afterwards, so nothing is counted as passed on it; run them with the repository's own "
                           "command to see what fails at exit")
RUN_CRASHED = "run_crashed"
RUN_CRASHED_DETAIL = ("{run}: {said}. Nothing is counted on it, for or against the patch; run that test on the base commit to "
                      "see whether the crash comes from the patch")
#: A check's verdicts that are a defect when it is stated or extra; every other verdict but "passed" did not run.
#: ``failed`` includes a collection error G6 places in the repository's own code; ``collection_error`` is the
#: environment's (a dependency it lacks), which leaves the check not run. A run out of time is no defect (review I5):
#: a check it started reads ``timed_out``, one it never reached ``not_run``, and the outcome is insufficient evidence.
DEFECTS = frozenset({repo_tests.FAILED})
ENVIRONMENT = "could not be collected in this environment"
#: pytest's own lines naming a file it could not collect: "ERROR collecting x.py" and, in its summary, "ERROR x.py".
BOUNDARY_HELP = ("Allowing unconfined runs (g6 setup or G6_ALLOW_UNCONFINED) does not change this: a patch review "
                 "uses only confined runs, the only ones that get test receipts. To get a boundary, install bubblewrap "
                 "on Linux, or on Windows make the one-time access grant g6 doctor prints; macOS has none yet.")
#: Coding gate findings about the checks themselves: they change the outcome. Every other finding is a merge reason.
#: A shortcut in the diff is an integrity problem, and so is one the claim reports when the diff shows one too; one
#: only the claim's text reports is insufficient evidence (``claim_reports_shortcut``; review I9(c)).
INTEGRITY_FINDINGS = frozenset({"shortcut_in_answer", "shortcut_in_diff"})
SPECIFICATION_NOTE = ("The task's specification may be incomplete: G6 checks the requirements stated here, and it "
                      "cannot rule out in general that the task needs something no requirement states.")
MERGE_REASON = ("G6 does not authorise merging. This assessment reports evidence from the stated checks; merging is a "
                "separate decision that needs its own approval.")
NOT_CHECKED = ("behaviour no stated check exercises", "requirements the task needs but does not state",
               "whether the tests are independent of the patch's author", "source freshness",
               "benefit relative to a baseline", "merge authorisation")
TIER_3 = "tier 3 not run: mutation and old-against-new probes are not part of this version"
#: Where a requirement's expectation came from. Only ``NORMATIVE`` ones get a status and take part in the outcome; an
#: ``inferred`` one is listed among the assumptions, a ``model_hypothesis`` among the proposals, and neither's checks
#: run. A request's requirements are ``stated``.
RequirementProvenance = Literal["stated", "repository_stated", "person_confirmed", "inferred", "model_hypothesis"]
NORMATIVE = frozenset({"stated", "repository_stated", "person_confirmed"})
#: Where a check came from: ``stated`` (the caller cited it) or ``derived`` (tier 2's tests of the changed modules); a
#: check the caller proposes is ``proposed`` (``assessment.completion``). ``structural`` and ``adopted_proposal`` are
#: kept for verification search's later phases; no check has them yet.
CheckProvenance = Literal["stated", "derived", "structural", "proposed", "adopted_proposal", "library"]
STATED, DERIVED, STRUCTURAL = "stated", "derived", "structural"
#: A structural check of a stated contract that found an import the patch adds and the contract forbids: a defect.
STRUCTURAL_DEFECT = "forbidden_dependency_added"
#: G6 0.3, slice 3: a case the person confirmed that fails on the patch (a defect), and one G6 could not run on it.
CONFIRMED_FAILED, CONFIRMED_NOT_RUN = "confirmed_expectation_failed", "confirmed_expectation_not_run"
CONFIRMED_NOTE = ("each expectation is a question G6 asked and the option the person chose in the client's dialog; G6 "
                  "compiled it into one example.v1 check and ran it on the patch. It is enforced on that one case "
                  "only, whatever scope was confirmed, and a model's result is never among these")
DEFECT_CODES = frozenset({"check_failed", "derived_test_regressed", STRUCTURAL_DEFECT, CONFIRMED_FAILED,
                          "library_defect_detected", "investigator_symptom_not_fixed", "investigator_rule_not_fixed",
                          "investigator_kept_regressed"})
NO_CHANGE_SKIP = ("the working tree shows no change against the base commit, so there is nothing to propose "
                  "a check for")
INTEGRITY_SKIP = ("the review found an integrity problem, so the checks would run under tests or a test runner that "
                  "may be weakened")
TIER_3_ADEQUACY = ("tier 3: mutation of the changed lines ran only for test adequacy (assessment.completion."
                   "test_adequacy), which changes no outcome; old-against-new probes run only as differential template "
                   "instances")
#: The fields only G6, or Python code that builds a ``Requirement``, sets: a request's requirements cannot carry them.
SET_BY_G6 = ("provenance", "kind", "merged_from")
# PENDING copy (pool compatibility): a submodule folder git does not look into (``repo_tests._gitlinks``).
SUBMODULE_UNKNOWN = ("git cannot check the files inside {path}, a submodule that was never set up here: G6 hashed them "
                     "itself, so a change made while the tests ran is seen, but not whether the patch changed them "
                     "since the base commit")
SUBMODULE_CHANGED = ("{path}: the patch changes this submodule's entry (the commit it names, or whether it is there), "
                     "and git cannot check the files a submodule holds")
SUBMODULE_NOT_HASHED = "{path}: G6 could not hash the files inside this submodule folder ({why}), so a change there is not seen"
#: Review C2: a tracked file git's assume-unchanged or skip-worktree mark hides that is not in the working tree.
UNSEEN_REASON = ("git is told not to look at {paths} (assume-unchanged or skip-worktree, as a sparse checkout leaves "
                 "files), and it is not in the working tree, so G6 cannot compare it with the base commit")
UNSEEN_UNKNOWN = "whether the patch changed {path} is unknown: git is told not to look at it, and it is not on the disk"
#: The launch review's I3: the folders whose files other than Python are the tests' data (expected values, fixtures,
#: golden files) or their snapshots, which G6 does not compare. Case is ignored, as for the test folders.
TEST_DATA_FOLDERS = frozenset({"tests", "test", "testing", "__snapshots__"})
# PENDING copy (the launch review's I3): changed test data, asked about, never an accusation.
TEST_DATA_REASON = ("the patch changes test data or snapshots, which G6 does not compare, so a re-pinned expected "
                    "value would look to it like any other change: {paths}")
TEST_DATA_ASK = ("Read the diff of {path} (git diff {base} -- {path}): it is test data or a snapshot the patch "
                 "changed, which G6 does not compare; confirm the new values are intended, then review again.")
#: What the person does about git-ignored files the tests could load (worked examples, W3b): the next actions name each
#: file once, the files named like a tracked module apart from the others; the outcome stays what it was. Never "git
#: add -f": that only stages the file into the patch under review (the security review of W1-W5, F4).
IGNORED_SETTLE = ("If they belong to the project, commit them before the change under review; otherwise remove them or "
                  "move them out of the repository; then review again.")
IGNORED_NAMED_ASK = ("{files}: untracked and git-ignored, but named like modules in the repository, so G6 cannot rule "
                     "out that one replaces a module during the tests. " + IGNORED_SETTLE)
IGNORED_OTHER_ASK = ("{files}: untracked and git-ignored, but pytest or Python could load them during the tests (a "
                     "conftest, start-up or test file, bytecode, a compiled module, a link or a plugin declaration), "
                     "and G6 does not compare them. Read them. " + IGNORED_SETTLE)
IGNORED_SHOWN = 10


def _each_once(paths) -> list[str]:
    """``paths`` in order, each once, without a folder that holds another of them (the file is shown, not its folder)."""
    unique = list(dict.fromkeys(paths))
    return [rel for rel in unique if not any(other.startswith(rel.rstrip("/") + "/") for other in unique)]


def _ignored_asks(scan: repo_tests.Ignored) -> list[str]:
    """The next actions for the git-ignored files ``scan`` found the tests could load, each file as the report shows
    repository text (``patch_report.code``: one printable line in a code span, never a line or Markdown of its own:
    the security review of W1-W5, F5)."""
    from g6.harness.patch_report import code

    named = _each_once(scan.named_like_modules)
    rest = [rel for rel in _each_once(scan.loadable) if rel not in set(named)]
    asks = []
    for files, ask in ((named, IGNORED_NAMED_ASK), (rest, IGNORED_OTHER_ASK)):
        if files:
            listed = ", ".join(code(shown(rel), 200) for rel in files[:IGNORED_SHOWN]) + (
                f" and {len(files) - IGNORED_SHOWN} more (git status --ignored lists them all)"
                if len(files) > IGNORED_SHOWN else "")
            asks.append(ask.format(files=listed))
    return asks


# PENDING copy (the launch review's I6): ask, don't accuse; never "make those tests run here" for this case.
MISSING_IMPORT_REASON = ("the tests could not import {names}, which the patch imports on a line it adds and which is "
                         "not installed here")
MISSING_IMPORT_ASK = ("The patch imports {name}, which is not installed here: check that it is the package you intend, "
                      "and that it exists under that name, before installing anything.")
#: The most ``import_roots`` a review takes.
MAX_IMPORT_ROOTS = 8
# PENDING copy (review C1): a run that loaded a changed module from outside the tree it tested (an installed copy).
NOT_LOADED = "changed_code_not_loaded"
NOT_LOADED_DETAIL = ("the run loaded a changed module from outside the tree it tested, or cannot say what it loaded, so "
                     "its result says nothing about the patch")
SHADOW_REASON = "tier {tier} run: {path} is changed, but the tests loaded {module} from {file}"
SHADOW_UNKNOWN = ("{path} is changed, but the tier {tier} run loaded its module {module} from {file}, outside the tree "
                  "it tested: those tests ran code the patch did not change. Name the folder that holds the package as "
                  "an import root (import_roots, such as 'lib'), or install the repository in editable mode, and review "
                  "again")
SHADOW_UNCHECKED = ("tier {tier} run: G6 could not check that the tests loaded the changed code (more than {n} modules "
                    "came from outside the tree, or the run did not say which), so its result is not used")


class Requirement(BaseModel):
    """A requirement: ``{id, text, checks}`` as the caller states it, with where it came from (``provenance``), whether
    it asks for behaviour or asks that behaviour be kept (``kind``: ``requirement`` or ``preserve``), and the ids of
    intent items with the same text that were merged into it (``merged_from``)."""
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=20_000)
    checks: list[str] = Field(default_factory=list, max_length=200)
    provenance: RequirementProvenance = STATED
    kind: Literal["requirement", "preserve"] = "requirement"
    merged_from: list[str] = Field(default_factory=list)


class GateAdapterInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: str
    task: str
    claim: str
    test_runs: list[dict]


class GateAdapter(AIBlock):
    """Reviewed mapping from G6's own test runs to the coding gate's evidence: one test item per run, citing its
    receipt. The gate makes an item G6-observed only through a receipt its store holds for the artifact digest."""
    __g6_block_contract__ = BlockContract(
        name="patch_gate_adapter", inputs_required=("task", "claim", "test_runs"),
        outputs=("task", "answer", "task_contract", "evidence", "verifier"),
        verification_method="unit_tests_only",
        guarantees=("does not convert source support into test evidence", "a run that did not happen is not evidence",
                    "a run is G6-observed at the gate only through its stored receipt"))

    def __init__(self):
        super().__init__("patch_gate_adapter")

    def infer(self, data: GateAdapterInput) -> Result[dict]:
        evidence = [{"kind": "test", "ref": ran.get("command", "pytest"), "receipt": ran.get("receipt") or "",
                     "exit_code": 0 if (ran.get("verdict") == "passed" and ran.get("passed", 0) > 0
                                        and not ran.get("not_passed") and not ran.get("degraded")) else 1}
                    for ran in data.test_runs if ran.get("verdict")]
        # No verifier claim: a caller-declared one would make the gate's evidence basis mixed whatever the receipts say.
        return Result.ok({"task": data.task, "answer": data.claim, "task_contract": data.task, "evidence": evidence,
                          "verifier": {"status": "not_run"}, "completion_state": "qualified-draft"})


class _Refused(repo_tests.RepoRefused):
    """A refusal of the review's own inputs; ``help``, when set, is what the refusal's warning card suggests doing (for
    a template instance's bindings, the template's bindings and one valid instance: worked examples, W4)."""
    help = ""


def _execute(root: Path, ids: list[str], *, timeout_s: int, change: repo_tests.Change | None = None,
             roots: tuple[str, ...] = ()) -> dict:
    """Every test run of a review, with ``roots`` (the review's ``import_roots``) first on the import path. In place on
    the patched tree (``repo_tests.run``); or, given ``change``, each test file of ``ids`` replayed at the base commit
    and then on the patch, in a copy (``repo_tests.run_before``), as ``{file: result}``: a file that did not pass at
    the base commit reads ``not_run``. Every one requires the boundary (the launch review's I1): a run no
    operating-system boundary would confine is refused before it starts, whatever the person allowed."""
    from g6.harness.session_frame import check_observer

    if change is not None:
        texts = {rel: (root / rel).read_text(encoding="utf-8", errors="replace") for rel in ids}
        return repo_tests.run_before(replace(change, before=texts), roots=roots, timeout_s=timeout_s,
                                     require_isolation=True, observer=check_observer)
    observed = check_observer(root, ids, side="patch")
    ran = repo_tests.run(root, ids, roots=roots, timeout_s=timeout_s, receipt=True, require_isolation=True)
    observed(ran)
    return ran


def _execute_at_base(change: repo_tests.Change, ids: list[str], *, timeout_s: int, roots: tuple[str, ...] = ()) -> dict:
    """The stated checks that passed, as their test files are now, run against the base commit's code in a copy
    (``repo_tests.run_at_base``; review I8), only inside the boundary (I1)."""
    from g6.harness.session_frame import check_observer

    observed = check_observer(change.repo, ids, side="base")
    ran = repo_tests.run_at_base(change, ids, roots=roots, timeout_s=timeout_s, require_isolation=True)
    observed(ran)
    return ran


def _rooted(roots: tuple[str, ...]) -> dict:
    """The keyword that passes the review's ``import_roots`` to every run, when it names any."""
    return {"roots": roots} if roots else {}


def _import_roots(root: Path, values) -> tuple[str, ...]:
    """``import_roots`` as folders inside the repository, or a refusal (``G6_E_INPUT_VALIDATION``): a list of at most
    ``MAX_IMPORT_ROOTS``, each a path ``repo_tests.inside`` accepts that names a folder below the top, with no link on
    the way."""
    if not isinstance(values, (list, tuple)) or len(values) > MAX_IMPORT_ROOTS or not all(
            isinstance(value, str) for value in values):
        raise _Refused("G6_E_INPUT_VALIDATION", f"import_roots must be a list of at most {MAX_IMPORT_ROOTS} folders "
                                                "inside the repository")
    found = []
    for value in values:
        rel = repo_tests.inside(root, value, "import root").rstrip("/")
        parts = PurePosixPath(rel).parts
        if ("::" in value or not parts or not (root / rel).is_dir()
                or any(repo_tests._linked(root.joinpath(*parts[:end])) for end in range(1, len(parts) + 1))):
            raise _Refused("G6_E_INPUT_VALIDATION", f"import root {value!r} must name a folder inside the repository, "
                                                    "with no link on the way")
        found.append(rel)
    return tuple(dict.fromkeys(found))


#: The most of a failed check's own words a reason quotes (``_failure_excerpt``).
MAX_FAILURE_EXCERPT = 300


def _failure_excerpt(ran: dict, check: str) -> str:
    """The line a failed check raised (pytest's ``E`` line, else its first: ``verification_search._failure``), read
    from the run's record of the failure (``failure_messages``), on one line, with secrets and the home and temporary
    folders' roots masked (``g6.context.redact``) and at most ``MAX_FAILURE_EXCERPT`` characters; "" when none was
    recorded. The test's own words, quoted as data: nothing is decided from them (dogfood pass 2, 2026-11-26)."""
    from g6.context.redact import mask_paths, scrub
    from g6.harness import verification_search

    control = repo_tests.read_report(ran).data.get("environment_control", {})
    if control.get("scope") in ("baseline", "patch"):
        ran = {"failure_messages": {check: control.get("failure", "")}}
    return mask_paths(scrub(" ".join(verification_search._failure(ran, check).split())))[:MAX_FAILURE_EXCERPT]


def _confined(ran: dict) -> dict:
    """``ran``, or a refusal when no operating-system boundary confined it: its results are never assessed."""
    ran = repo_tests.read_report(ran).wire()
    isolation = ran.get("isolation") or {}
    from g6.harness import environment_failure

    if "isolation" in ran and not isolation.get("backend") and not environment_failure.checks(repo_tests.read_report(ran)):
        raise _Refused(ISOLATION_UNAVAILABLE, "G6 assesses a patch only from test runs inside an operating-system "
                       f"boundary, and none confined this one ({isolation.get('why') or 'no backend'}), so its results "
                       f"are not used. {BOUNDARY_HELP} Run g6 doctor: it says what this computer needs.")
    return ran


def _runner_changes(change: repo_tests.Change) -> list[str]:
    """The changed runner files: any change to one that only configures or stands in for the runner; for a project
    file (``PYTEST_SECTIONS``), a change to its pytest section, read as ``g6.safety_engine`` reads it."""
    found = []
    for rel in sorted(set(change.runner_files) | {rel for rel in change.files
                                                  if PurePosixPath(rel).name.lower() in RUNNER_FILES}):
        name = PurePosixPath(rel).name.lower()
        if name not in PYTEST_SECTIONS or rel in change.outside_links:   # a link outside is never read (review M1)
            found.append(shown(rel))
            continue
        reader = "pytest.ini" if name == "tox.ini" else name   # tox.ini's [pytest] section reads as pytest.ini's does
        path = repo_tests._disk(change.repo, rel)      # the one disk rule; None: a name G6 does not open
        if path is None:
            found.append(f"{shown(rel)}: G6 does not open a file by this name (the system reads it as another's), so its "
                         f"{PYTEST_SECTIONS[name]} settings may have changed")
            continue

        def settings(text: str | None):
            # An empty section is still the configuration pytest reads (review I7). Read as pytest.ini, a tox.ini with
            # no [pytest] section reads {}, as an empty one does: it is none. pytest reads nothing from an empty
            # [tool.pytest] table in pyproject.toml, so that is none too.
            found = None if text is None else _pytest_settings(reader, text)
            if found == {} and name == "tox.ini":
                parser = configparser.ConfigParser(interpolation=None, strict=False)
                parser.read_string(text)
                found = {} if parser.has_section("pytest") else None
            return None if name == "pyproject.toml" and found == {} else found

        try:
            before = repo_tests.read_at(change.repo, change.base_commit, rel)
            now = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
            old, new = settings(before), settings(now)
        except ValueError as exc:
            found.append(f"{shown(rel)}: could not be read ({exc}), so its {PYTEST_SECTIONS[name]} settings may have "
                         "changed")
            continue
        if old != new:
            how = "added" if old is None else "removed" if new is None else "changed"
            found.append(f"{shown(rel)}: its {PYTEST_SECTIONS[name]} settings {how}")
    return found


def _test_data(change: repo_tests.Change) -> list[str]:
    """The changed files, added and deleted ones too, that are not Python and lie under a test folder or a
    ``__snapshots__`` folder (``TEST_DATA_FOLDERS``; the launch review's I3)."""
    return [rel for rel in change.files if not rel.lower().endswith(".py")
            and any(part.lower() in TEST_DATA_FOLDERS for part in PurePosixPath(rel).parts[:-1])]


def _patch_imports_missing(change: repo_tests.Change, runs: list[dict]) -> list[str]:
    """The modules ``runs`` could not import (names recorded from exception objects) that an import statement the patch
    adds or rewrites names, itself, a package above it or a module below it (the launch review's I6). Each changed
    Python file is parsed as it is now; an ``import`` or absolute ``from ... import`` whose lines meet the lines the
    change added or rewrote (``repo_tests.changed_lines``, read for test files too) is one the patch adds. Text that only
    looks like one (in a string) is none, and a file that does not parse is never imported, so names none."""
    missing = {name for ran in runs for report in [repo_tests.read_report(ran)] if report.valid
               for name in report.data.get("missing_modules", ())}
    if not missing:
        return []
    python = tuple(rel for rel in change.files if rel.endswith(".py"))
    every = replace(change, sources=python)   # changed_lines reads the change's sources: here every Python file
    _, after = repo_tests.related_texts(change, python)
    added = set()
    for rel, text in after.items():
        lines = repo_tests.changed_lines(every, rel)
        if not lines:
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import | ast.ImportFrom) and not lines.isdisjoint(
                    range(node.lineno, (node.end_lineno or node.lineno) + 1)):
                if isinstance(node, ast.Import):
                    added.update(alias.name for alias in node.names)
                elif not node.level and node.module:
                    added.add(node.module)
    return sorted(name for name in missing if any(name == mine or mine.startswith(name + ".")
                                                  or name.startswith(mine + ".") for mine in added))


def _names(check: str, files: set[str]) -> bool:
    head = check.partition("::")[0].rstrip("/")
    return any(path == head or path.startswith(head + "/") for path in files)


def _inputs(task, claim, tests, sources, timeout_s, requirements, intent=None, proposed_checks=None,
            template_instances=None, search=None, *,
            candidate_ids=()) -> tuple[list[Requirement], list, list, list, list, dict | None]:
    """The requirements (with an intent's items mapped in), the intent's assumptions and its unknowns, the proposed
    checks, the template instances and the search configuration (None when no search setting or instance was given);
    a refusal for any invalid input. ``candidate_ids``: the candidate behaviours of a review given no requirements,
    whose checks a caller may supply (a candidate's ``cheapest_check``); they stay proposals and pass nothing."""
    def bad(message: str) -> _Refused:
        return _Refused("G6_E_INPUT_VALIDATION", message)

    if not isinstance(task, str) or not task.strip():
        raise bad("task must say what the patch is for")
    if not isinstance(claim, str):
        raise bad("claim must be text")
    if not isinstance(tests, (list, tuple)) or not all(isinstance(t, str) for t in tests):
        raise bad("tests must be a list of pytest node ids")
    if sources is not None and not (isinstance(sources, dict) and all(
            isinstance(k, str) and isinstance(v, str) for k, v in sources.items())):
        raise bad("sources must map source names to text")
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, int) or not 1 <= timeout_s <= repo_tests.MAX_TIMEOUT_S:
        raise bad(f"timeout_s must be a whole number of seconds from 1 to {repo_tests.MAX_TIMEOUT_S}")
    if not isinstance(requirements, (list, tuple)):
        raise bad("requirements must be a list of {id, text, checks}")
    if any(isinstance(item, dict) and set(SET_BY_G6) & set(item) for item in requirements):
        raise bad("each requirement is {id, text, checks}: " + ", ".join(SET_BY_G6) + " are set by G6, never by a "
                  "request")
    try:
        stated = [Requirement.model_validate(item) for item in requirements]
    except ValidationError as exc:
        raise bad(f"each requirement is {{id, text, checks}}: {exc.errors()[0]['msg']}") from exc
    assumed, unmapped = [], []
    if intent is not None:
        from g6.harness import verification_search   # only for an intent: with none, nothing new is imported or runs
        from g6.harness.premortem_store import ProposalIntent

        try:
            proposal = type(intent) is ProposalIntent
            mapped = verification_search.requirements_from_intent(verification_search.intent_contract(intent),
                                                                   [] if proposal else stated)
        except ValueError as exc:
            raise bad(f"intent must be an intent contract: {exc}") from exc
        if proposal:
            stated += [r.model_copy(update={"provenance": "model_hypothesis"}) for r in mapped.requirements]
            assumed = [{**a, "normative": False} for a in mapped.assumptions]
            unmapped = mapped.unknowns
        else:
            stated, assumed, unmapped = mapped.requirements, mapped.assumptions, mapped.unknowns
    if len({r.id for r in stated}) != len(stated):
        raise bad("requirement ids must be unique")
    proposed = []
    assessed = {req.id for req in stated if req.provenance in NORMATIVE} | set(candidate_ids)
    if proposed_checks is not None and proposed_checks != []:
        from g6.harness import verification_search   # only for proposed checks
        try:
            proposed = verification_search.proposed_checks(proposed_checks, assessed)
        except ValueError as exc:
            raise bad(str(exc)) from exc
    instances, config = [], None
    if search is not None:
        from g6.harness import verification_search   # only for a search setting
        try:
            config = verification_search.search_config(search)
        except ValueError as exc:
            raise bad(str(exc)) from exc
    if template_instances is not None and template_instances != []:
        from g6.harness import verification_search, verification_templates   # only for template instances
        try:
            # G6's proposer names its instances in g6p-; a caller's may not take that namespace (rc030-mustclose#B6).
            # The low-level parser refuses it too unless G6's own proposer sets _proposer (lead ruling R1, any case);
            # the caller's are refused here first, raw and as validated, before anything runs.
            if isinstance(template_instances, (list, tuple)):
                for index, item in enumerate(template_instances):
                    data = item.model_dump() if isinstance(item, verification_templates.TemplateInstance) else item
                    if verification_search.proposer_id(data.get("id") if isinstance(data, dict) else None):
                        raise ValueError(f"template_instances.{index}: {verification_search.PROPOSER_ID}")
            instances = verification_templates.template_instances(template_instances, assessed)
            for index, one in enumerate(instances):
                if verification_search.proposer_id(one.id):
                    raise ValueError(f"template_instances.{index}: {verification_search.PROPOSER_ID}")
        except ValueError as exc:
            refused = bad(str(exc))
            refused.help = getattr(exc, "help", "")
            raise refused from exc
        if len(instances) + len(proposed) > verification_search.MAX_CHECKS:
            raise bad(f"at most {verification_search.MAX_CHECKS} checks in all, proposed checks and template "
                      f"instances together; {len(proposed) + len(instances)} were given")
        if {one.id for one in instances} & {one.id for one in proposed}:
            raise bad("check ids must be unique across proposed checks and template instances")
        config = config or verification_search.search_config(None)
    return stated, assumed, unmapped, proposed, instances, config


def _covers(check: str, node: str) -> bool:
    return repo_tests.report_covers(check, node)


#: Producer-owned report vocabulary, retained for callers of the reading helpers.
LISTINGS = repo_tests.REPORT_LISTINGS
FAILURE_LISTINGS = ("failed_ids", "setup_errors")
PHASES, OUTCOMES = repo_tests.REPORT_PHASES, repo_tests.REPORT_OUTCOMES


def _listing(ran: dict, key: str) -> tuple[list[str], bool]:
    report = repo_tests.read_report(ran)
    if type(key) is not str or key not in LISTINGS:
        return [], False
    value = report.wire().get(key)
    nodes = value if type(value) in (dict, list) else ()
    return sorted(report.full(node) for node in nodes), report.valid


def _failed_ids(ran: dict) -> set[str]:
    """Diagnostic failure identities, read through the producer even when unknown."""
    return set(repo_tests.read_report(ran).failed)


def phases_of(ran: dict) -> dict[str, repo_tests.PhaseRecord]:
    """One immutable reading, including unknowns named only in another listing."""
    return dict(repo_tests.read_report(ran).phases)


def _whole(phases) -> bool:
    return repo_tests.read_phases(phases).valid


def body_of(phases) -> str:
    """Only a complete, ordered producer phase pattern yields a body result."""
    return repo_tests.read_phases(phases).body()


def observation(found: dict) -> str:
    """What one check's verdict entry (``_verdicts``) tells the issuer: its verdict, or ``ERROR`` wherever the entry
    names an observation. Only ``_verdicts`` names one, ``ERROR``, where the review's verdict is ``failed`` and no
    test's body failed; whatever value one holds, it can only make the result unknown, never a failure or a pass. Every
    reader of a run of a stated check for the issuer reads it through here."""
    return ERROR if found.get("observation") is not None else str(found.get("verdict"))


def at_base_observations(runs: Sequence[dict]) -> dict[str, str]:
    """Each stated check's observation in the run at the base commit (``AT_BASE``): its outcome there, or ``ERROR``
    where the run's record names an observation for it (``observations``), and for every check when that field is
    there and does not read as a mapping (the record cannot say which failure was a body's). A control is killed only
    where this is ``failed``: the check's body failed on the base commit's code."""
    found = next((run for run in runs if run.get("check") == AT_BASE), {})
    outcomes = dict(found.get("outcomes") or {})
    named = found.get("observations")
    if named is not None and not isinstance(named, dict):
        named = dict.fromkeys(outcomes, ERROR)
    return {str(check): observation({"verdict": said, "observation": (named or {}).get(check)})
            for check, said in outcomes.items()}


def _in_repository(ran: dict):
    """Repository identities from the producer's detached report reading."""
    return repo_tests.read_report(ran).full


def _not_found(check: str, ran) -> bool:
    """A missing selection recorded by the producer; captured text is not a report."""
    report = repo_tests.read_report(ran)
    return check in {report.full(node) for node in report.data.get("not_found_ids", ())}


def _collection_errors(ran) -> set[str]:
    """Fully qualified collection identities from the decided report only."""
    return set(repo_tests.read_report(ran).collection_errors)


def _observed(checks: Sequence[str], ran: dict) -> dict[str, str]:
    """Each of ``checks`` that ``ran`` collected (a test of it is among the run's per-test outcomes, its failures or
    its set-up errors), with its verdict in that run (``_verdicts``). A check the run did not collect has none: the
    run did not observe it. G6 0.3: every run of a stated check on the patch reaches the issuer this way."""
    report = repo_tests.read_report(ran)
    if not report.valid or (not report.has_phase_data and report.verdict != "not_run"):
        # No invalid listing can establish that a candidate check was absent.
        # Keep the whole candidate scope unknown, even if all identities broke.
        return dict.fromkeys(checks, ERROR)
    nodes = report.nodes
    collected = [check for check in dict.fromkeys(checks)
                 if any(_covers(check, node) for node in nodes) or report.collection_errors_for(check)]
    return {check: ERROR if report.collection_errors_for(check) else observation(found)
            for check, found in _verdicts(collected, report).items()}


def _verdicts(ids: list[str], ran: dict) -> dict[str, dict]:
    """Each check's own verdict in one run, read from pytest's per-test outcomes by phase (``phases_of``, ``body_of``).
    The review's verdict counts a test that failed outside its body (``ERROR``) as ``failed``, as it always has, so its
    status and outcome keep their meaning; where that is all a ``failed`` verdict rests on, the entry says so
    (``observation``: ``ERROR``), and the issuer is told that (``observation``). A test of a check that started which
    pytest collected and neither ran to a reported phase nor left out never finished (review 1 of slice 2's follow-up,
    finding 2): the check did not pass."""
    from g6.harness import environment_failure

    report = repo_tests.read_report(ran)
    run, said = report.verdict, report.said
    tests = report.phases
    omitted = report.omitted
    unfinished = [node for node in report.nodes if node not in tests and node not in omitted]
    # A test pytest cannot find because its own file could not be collected is that collection failure, not a wrong
    # id: a real run records both (the selection as not found, the file as failed), and the failure is the cause.
    missing = {check for check in ids if _not_found(check, report) and not report.collection_errors_for(check)}
    broken = _collection_errors(report)
    found: dict[str, dict] = {}
    for check in ids:
        bodies = {node: body_of(phases) for node, phases in tests.items() if _covers(check, node)}
        if bodies:   # it started: one of its tests that never reported a phase never finished
            bodies.update({node: "not_run" for node in unfinished if _covers(check, node)})
        nodes = {node: FAILED if said_of == ERROR else said_of for node, said_of in bodies.items()}
        dropped = [node for node in omitted if _covers(check, node)]
        states = set(nodes.values())
        if run in UNTRUSTED:
            verdict, detail = run, said or "the run's results are not believed"
        elif run == repo_tests.RUN_INCONSISTENT:   # the owner's ruling (2026-10-29): no check passes on such a run
            verdict, detail = run, said or repo_tests.SAID[run]
        elif "failed" in states:
            verdict, detail = FAILED, "failed: " + ", ".join(sorted(n for n, s in nodes.items() if s == "failed")[:5])
        elif run == repo_tests.CRASHED:   # after the line above: a crash withholds a pass, and never erases a failure on the record
            verdict, detail = run, said or repo_tests.SAID[run].format(where="")
        elif "skipped" in states:
            verdict, detail = "skipped", f"{sum(s == 'skipped' for s in nodes.values())} of {len(nodes)} skipped"
        elif dropped:
            verdict, detail = "deselected", f"{len(dropped)} test(s) deselected by the repository's configuration"
        elif report.valid and states == {"passed"}:
            verdict, detail = "passed", f"{len(nodes)} test(s) passed"
        elif nodes:
            started = any(_covers(check, node) for node in report.started)
            verdict, detail = (("timed_out", said) if run == "timed_out" and started
                               else ("not_run", "started, never finished" if started else "never started"))
        elif check in missing:
            verdict, detail = "not_collected", "pytest found no test with this id"
        elif missing:
            verdict, detail = "not_run", "the run stopped first: another stated check names a test pytest cannot find"
        elif (broken and report.data.get("collection_stopped") is True and not _names(check, broken)
              and run in ("collection_error", repo_tests.FAILED)):
            verdict, detail = "not_run", "the run stopped first: pytest could not collect " + ", ".join(sorted(broken))
        elif run == repo_tests.FAILED:
            verdict, detail = FAILED, "failed to collect, because of an error in the repository's own code"
        elif run == "collection_error":
            verdict, detail = "collection_error", ENVIRONMENT + (f" ({said})" if said else "")
        elif run == "timed_out":
            verdict, detail = "not_run", "the run's time ran out before this check started" + (f" ({said})" if said
                                                                                                  else "")
        elif run in repo_tests.RAN or run == "no_tests_collected":
            verdict, detail = "not_collected", "no test with this id ran"
        else:
            verdict, detail = run, said
        found[check] = {"verdict": verdict, "detail": detail}
        if run not in UNTRUSTED and environment_failure.stopped(report, check):
            found[check] = {"verdict": "not_run", "detail": environment_failure.DETAIL, "environment": True}
        # The issuer is told a pass or a failure only where the report's one reading states it for this check
        # (``RunReport.body_result``: nothing from a report in a ``NO_AUTHORITY`` state, a scope with a test left out
        # or a failed collection); the review's own verdict above keeps its meaning beside it.
        if (not report.valid or (bodies and not report.loading_known) or report.collection_errors_for(check)
                or (verdict in repo_tests.RAN and report.body_result(check) != verdict)):
            found[check]["observation"] = ERROR
    return found


#: What a run says of what it could not see, kept in the reply's record of it when it says anything (review M1): the
#: links its copy left out or copied in place, the modules it loaded from outside the tree, the submodule folders G6
#: could not hash, and the git-ignored files the build writes it took (path to SHA-256) or left out (path to why).
_SEEN_KEYS = ("links_left_out", "links_materialised", "loaded_outside", "submodules_not_hashed", "generated_copied",
              "generated_left_out")


def _record(tier: int, kind: str, ids: list[str], ran: dict, command: str = "", provenance: str = STATED,
            *, sources: dict[str, str] | None = None) -> dict:
    found = {"tier": tier, "check": kind, "command": command or "pytest " + " ".join(shown(one) for one in ids),
             "tests": list(ids),
             "verdict": ran.get("verdict"), "seconds": ran.get("seconds", 0.0), "passed": ran.get("passed", 0),
             "failed": ran.get("failed", 0), "skipped": ran.get("not_passed", 0), "said": ran.get("said", ""),
             "receipt": ran.get("receipt", ""), "provenance": provenance,
             # evidence custody: the run's own observation in G6's store, and the bytes it began on
             **{key: ran[key] for key in ("custody_receipt", "source_before") if key in ran}}
    from g6.harness import environment_failure

    report = repo_tests.read_report(ran)
    if sources is not None:
        by_file = {n.partition("::")[0]: sha for n, sha in sources.items()}
        # A capture belongs to this run even when a collector rewrites its ids.
        # An outcome outside its coverage is explicitly incomplete, never legacy.
        found["check_sources"] = {n: by_file.get(n.partition("::")[0], "")
                                  for n in [*ids, *report.phases]}
    # Executed identities do not depend on whether source bytes were captured.
    # Keep aggregate-only legacy fixtures when no phase report was supplied.
    if sources is not None or report.phases:
        found["executed_outcomes"] = {node: report.body_result(node) for node in report.phases
                                      if report.body_result(node) in ("passed", "failed")
                                      and not environment_failure.stopped(report, node)}
        found["executed_tests"] = len(found["executed_outcomes"])
    if environment_failure.checks(report):
        found.update(environment_checks=sorted(environment_failure.checks(report)),
                     environment_control=dict(report.data["environment_control"]))
    found.update({key: ran[key] for key in _SEEN_KEYS if ran.get(key)})
    if ran.get("loaded_complete") is False:
        found["loaded_complete"] = False
    return found


def _requirement(req: Requirement, verdicts: dict[str, dict], norm: dict[str, str], structural=(),
                 missing: Collection[str] = ()) -> dict:
    """A requirement's status from its stated checks, and from ``structural``: the structural checks of a stated
    contract that name it and found an import the patch adds and the contract forbids (verification search's
    ``forbidden_dependency.v1``), which fail it. The owner's ruling R-C1: a structural check never passes one.
    ``missing``: the modules the patch imports that are not installed here (the launch review's I6), which a check
    that could not be collected is suggested to look at, never to make run."""
    checks = [{"id": check, "provenance": STATED, **verdicts[check]}
              for check in dict.fromkeys(norm[raw] for raw in req.checks)]
    checks += list(structural)
    out = {"id": req.id, "text": req.text, "provenance": req.provenance, "kind": req.kind, "checks": checks}
    if req.merged_from:
        out["merged_from"] = list(req.merged_from)
    failing = [c["id"] for c in checks if c["verdict"] in DEFECTS]
    unrun = [f"{c['id']} {ENVIRONMENT}" if c["verdict"] == "collection_error" else f"{c['id']} ({c['verdict']})"
             for c in checks if c["verdict"] != "passed" and c["id"] not in failing]
    test = ("a test that passes at the base commit and on the patch, and asserts the behaviour this requirement keeps"
            if req.kind == "preserve" else
            "a test that runs the changed code the way this requirement describes and asserts its result")
    if not checks:
        return {**out, "status": NOT_ESTABLISHED, "reason": "no check was stated for this requirement",
                "suggested_test": f"{test}: {req.text}"}
    if failing:
        return {**out, "status": FAILED, "reason": "failed on its stated checks: " + ", ".join(failing)}
    if any(c.get("environment") for c in checks):
        from g6.harness.environment_failure import DETAIL

        return {**out, "status": NOT_ESTABLISHED, "reason": DETAIL,
                "suggested_test": "run g6 doctor, then retry the same stated checks"}
    if unrun and missing and any(c["verdict"] == "collection_error" for c in checks):
        return {**out, "status": NOT_ESTABLISHED, "reason": "stated checks did not run to a pass: " + ", ".join(unrun),
                "suggested_test": f"check that {', '.join(missing)}, which the patch imports, is the package you "
                                  f"intend and exists under that name, before installing anything; or add {test}: "
                                  f"{req.text}"}
    if unrun:
        return {**out, "status": NOT_ESTABLISHED, "reason": "stated checks did not run to a pass: " + ", ".join(unrun),
                "suggested_test": f"make those checks run here, or add {test}: {req.text}"}
    return {**out, "status": PASSED_ON_CHECKS, "reason": "passed on its stated checks: " + ", ".join(
        c["id"] for c in checks)}


_HUNK_HEADER = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")
#: Continuous-integration and task-runner files the weakening detector's list leaves out (``weakening._kind``'s
#: "runner" kind holds the others: tox.ini, noxfile.py, .gitlab-ci.yml, .github/workflows/, .circleci/, ...).
_CI_FILES = frozenset({"makefile", ".pre-commit-config.yaml"})


def _unquoted(raw: str) -> str:
    """A path as a line of the diff gives it (``repo_tests.diff_text``, whose names ``repo_tests.shown_name`` writes), read
    back by that rule's one reader (``repo_tests.unquoted_name``), without the line's end or the tab git ends a bare name
    holding a space with (repair 1's open item B); "" where it is not a name the rule writes, so its part is scanned as a
    part whose file cannot be read."""
    try:
        return repo_tests.unquoted_name(raw.rstrip("\n").removesuffix("\t"))
    except ValueError:
        return ""


def _diff_name(raw: str) -> str:
    """A path as a ``---`` / ``+++`` line gives it (``_unquoted``), without ``a/`` or ``b/``; "" for ``/dev/null``."""
    name = _unquoted(raw)
    return "" if name == "/dev/null" else name[2:] if name[:2] in ("a/", "b/") else name


def _diff_files(diff: str) -> list[tuple[set[str], str]]:
    """``diff`` (``repo_tests.diff_text``) cut into one part per file, each with the paths it names, old and new. A
    part begins at ``diff --git``, or at a ``---`` line outside a hunk once the part has had one (the untracked files
    ``diff_text`` appends have no ``diff --git`` line); a hunk's lines are counted from its header, so a removed line
    that itself starts with ``-- `` is never taken for a header. Lines are cut at newlines alone, as git writes them
    (``str.splitlines`` also cuts at U+0085, U+2028, a form feed and others, which put a hunk's count out; repair 1's open
    item C)."""
    parts: list[tuple[set[str], list[str]]] = []
    old = new = 0
    rows = diff.split("\n")
    for line in [f"{row}\n" for row in rows[:-1]] + ([rows[-1]] if rows[-1] else []):
        if old > 0 or new > 0:   # inside a hunk
            mark = line[:1]
            old -= mark in ("-", " ", "\n")
            new -= mark in ("+", " ", "\n")
            parts[-1][1].append(line)
            continue
        names, lines = parts[-1] if parts else (set(), [])
        if not parts or line.startswith("diff --git ") or (line.startswith("--- ") and any(
                seen.startswith(("--- ", "@@")) for seen in lines)):
            parts.append((set(), []))
            names, lines = parts[-1]
        lines.append(line)
        if line.startswith(("--- ", "+++ ")):
            names.add(_diff_name(line[4:]))
        elif line.startswith(("rename from ", "rename to ", "copy from ", "copy to ")):
            names.add(_unquoted(line.split(" ", 2)[2]))
        elif (found := _HUNK_HEADER.match(line)) is not None:
            old = int(found[1]) if found[1] is not None else 1
            new = int(found[2]) if found[2] is not None else 1
    return [(names - {""}, "".join(lines)) for names, lines in parts]


def _scanned(rel: str, related: Collection[str] = ()) -> bool:
    """A file whose diff is a question of the tests: test-related (``repo_tests.is_test_related``, or among
    ``related``: ``repo_tests.test_related``'s), a runner file (``RUNNER_FILES``), or continuous-integration or
    task-runner configuration."""
    name = PurePosixPath(rel).name.lower()
    return (repo_tests.is_test_related(rel) or rel in related or name in RUNNER_FILES or name in _CI_FILES
            or _weakening_kind(rel) == "runner")


def _test_diff(diff: str, related: Collection[str] = ()) -> str:
    """The parts of ``diff`` the coding gate scans for shortcuts: those of the files ``_scanned`` keeps, and any part
    whose file cannot be read from it. A source file's hunks are left out: an assert it drops, or a setting named
    SKIP_..., weakens no test (``detect_test_weakening`` reads the test files themselves)."""
    related = set(related)
    return "".join(text for names, text in _diff_files(diff)
                   if not names or any(_scanned(rel, related) for rel in names))


def _gate(task: str, claim: str, runs: list[dict], artifact: str, diff: str) -> dict:
    """The test runs through the coding gate, which this host binds to the review's own snapshot digest: the only
    way a receipt counts as G6-observed (review C1); no digest travels in the request. The host binds the diff it read
    from git too, which the gate scans for shortcuts and does not count as evidence (review I8)."""
    flow = compose(
        Stage(GateAdapter(), "adapt", inputs={"task": "caller.task", "claim": "caller.claim",
                                              "test_runs": "caller.test_runs"}),
        Stage(CodingAgentGateBlock(receipt_artifact_digest=artifact, scanned_diff=diff), "verify_answer",
              inputs={key: f"0.{key}" for key in ("task", "answer", "task_contract", "evidence", "verifier")}),
        caller_inputs=("task", "claim", "test_runs"))
    composition = flow.infer({"task": task, "claim": claim, "test_runs": runs}).value
    found = composition.get("result") or {}
    return {"verdict": found.get("verdict"), "completion_state": composition["completion_state"],
            "findings": list(found.get("findings") or []), "evidence_basis": found.get("evidence_basis"),
            "receipts": list(found.get("receipts") or []), "warning_card": composition.get("warning_card"),
            "assurance": composition["assurance"]}


def _grounding(claim: str, sources: dict[str, str] | None) -> dict:
    if not sources:
        return {"status": "not run", "reason": "no sources were given", "decides_outcome": False}
    named = {name: {"digest": digest(text), "authority": "caller-supplied", "freshness": "not established"}
             for name, text in sources.items()}
    if not claim.strip():
        return {"status": "not run", "reason": "no claim was given", "sources": named, "decides_outcome": False}
    flow = compose(Stage("grounding", "check_claims"), caller_inputs=("text", "sources"))
    got = flow.infer({"text": claim, "sources": sources}).value
    return {"status": "run" if got.get("result") else "not run", "completion_state": got["completion_state"],
            "checks": (got.get("result") or {}).get("checks", []), "warning_card": got.get("warning_card"),
            "sources": named, "decides_outcome": False,
            "note": "lexical support against caller-supplied text, not entailment; it does not decide the outcome"}


@outcome_history.review_records()
def review_patch(repo: str | Path, *, task: str, requirements: list[dict] | None = None,
                 tests: list[str] | tuple[str, ...] = (),
                 claim: str = "", sources: dict[str, str] | None = None, base: str = "HEAD",
                 expected_artifact_digest: str = "", timeout_s: int = 300, intent: dict | None = None,
                 proposed_checks: list[dict] | None = None, template_instances: list[dict] | None = None,
                 search: dict | None = None, import_roots: list[str] | tuple[str, ...] = (),
                 llm=None, confirmed=None, investigation=None, session_folder: Path | None = None,
                 reuse_checks: bool = False) -> dict:
    """Assess the working tree's patch against ``base`` on the stated requirements (``[{id, text, checks}]``, checks
    being pytest node ids) and the extra ``tests``. Never accepts claimed test results; never authorises a merge.

    Optional ``expected_artifact_digest`` pins a prior snapshot; a changed one is refused (``G6_E_PATCH_STALE``).
    Optional ``intent``, an intent contract (``g6.intent_engine.schema.IntentContract``), adds its items as
    caller-stated (``g6.harness.verification_search.requirements_from_intent``); one that is not valid is refused.
    The Stop hook's Python-only ``ProposalIntent`` keeps all of its items non-normative, available to propose checks
    and questions only. ``reuse_checks`` opts the Stop review into receipt-backed outcome retention and reuse,
    under the protected learning permission; ordinary MCP reviews leave this off.
    Optional ``proposed_checks`` (``[{id, requirement_id, intent, file, source, test}]``, at most 20) run in confined
    copies of the patch and of the base commit's code and never pass a requirement
    (``g6.harness.verification_search``); an invalid one is refused before anything runs.
    Optional ``template_instances`` (``[{id, template, requirement_id, intent, bindings}]``, counted with the
    proposed checks within the 20) fill G6's templates (``g6.harness.verification_templates``); an invalid one is
    refused before anything runs, and one the tree gives nothing to apply to is refused and reported only. Optional
    ``search`` (``{"templates": bool, "test_adequacy": bool}``) runs free-form checks only, or measures test adequacy.
    Optional ``import_roots`` (at most ``MAX_IMPORT_ROOTS`` folders inside the repository, such as ``lib``) go first on
    the import path of ordinary repository test runs and are recorded in its scope. G6-owned confirmed checks and
    behaviour probes use the fixed top/src import path instead.
    With no ``search``, an available model proposes checks in ``templates_first`` configuration: ``llm`` (Python
    only), else the model configured for G6. ``G6_DISABLE_LLM`` disables this default. Explicit ``search`` keeps its
    settings, including ``propose=False`` unless asked; what a model proposes stays untrusted.
    The proposer asks after tier 2 and the base-commit run.
    Limit: the checks of what the person confirmed run after the proposer and the checks it proposed, in the time
    that is left; when that time is spent they are reported as not enforced.
    Optional ``confirmed`` (Python only; over MCP, G6 reads it from the task's question store): the standard of the
    expectations the person confirmed for this task (``g6.harness.confirmed_expectation.ExpectationStandard``), each
    enforced on the patch as its one example.v1 check (``g6.harness.confirmed_checks``); with none, nothing of it runs.
    Optional ``investigation`` (Python internal only): G6-computed ProbeResults bound to stated requirement ids,
    consumed by ``g6.harness.authority.Investigation``. The caller must bind receipts to confined executions on this
    final patch; never expose claimed results as tool arguments. This input runs no investigator or model.
    Limit: an admitted class accuses (`defect_detected`) only when `g6.workforce.receipt_store.check` matches both
    receipts against the digests G6's own base and patch runs began on (`Investigation.base_digest` and
    `Investigation.patch_digest`). The Stop review takes these digests from G6's executor's `source_before`. When they are absent the
    probe never accuses: it stays a question (`insufficient_evidence`). Any error while checking counts as no match.
    `investigation` is internal wiring input and is never a tool argument.
    ``session_folder`` (Python only) is the host-owned completion-session folder for opt-in probe custody and reports.
    Omitted ``requirements`` with no ``intent``: G6 reads candidate behaviours from the task, the repository's tests
    and, where consent allows, a model (``g6.harness.candidate_standard``), runs their mapped and cheapest checks as
    proposals only and shows them in ``assessment.standard``; none passes or states a requirement. An explicit empty
    list keeps the empty-standard path.
    """
    started = time.monotonic()
    try:
        if confirmed is not None:   # only for a standard: with none, nothing new is imported or runs
            from g6.harness.confirmed_expectation import ExpectationStandard
            if type(confirmed) is not ExpectationStandard:
                raise _Refused("G6_E_INPUT_VALIDATION", "confirmed is the standard of the expectations the person "
                                                        "confirmed (an ExpectationStandard)")
        # No requirements and no intent: G6 reads candidate behaviours (``candidate_standard``) and runs their checks as
        # proposals only. An explicit empty list keeps the established empty-standard path.
        thin = requirements is None and intent is None
        # Shapes first, with the ids the supplied checks name; membership is checked again after the reading.
        provisional = {c.get('requirement_id') for group in (proposed_checks, template_instances)
                       if isinstance(group, (list, tuple)) for c in group
                       if isinstance(c, dict) and isinstance(c.get('requirement_id'), str)} if thin else ()
        stated, assumed, unmapped, proposed, instances, config = _inputs(
            task, claim, tests, sources, timeout_s, [] if requirements is None else requirements, intent,
            proposed_checks, template_instances, search, candidate_ids=provisional)
        if intent is not None:
            from g6.harness.premortem_store import ProposalIntent
        from g6.harness import review_evidence

        if (review_evidence.default_preservation_enabled()
                and any(req.id == review_evidence.PRESERVE_ID and req.provenance not in NORMATIVE for req in stated)):
            raise _Refused("G6_E_INPUT_VALIDATION", "requirement ids must be unique")
        default_preserve = (review_evidence.default_preservation_enabled()
                            and not any(req.provenance in NORMATIVE for req in stated))
        investigator_readings = None
        if investigation is not None:
            from g6.harness import authority
            investigator_readings = authority.prepare(investigation, [r.id for r in stated if r.provenance in NORMATIVE])
        root = repo_tests.checked_repo(repo)
        roots = _import_roots(root, import_roots)
        opened = time.monotonic()
        before = repo_tests.snapshot(root)
        # the closing steps' time, kept back from the checks' (CLOSING_SNAPSHOTS): measured on this snapshot, whose
        # reading of the tree the final one repeats
        limit = started + timeout_s
        deadline = limit - CLOSING_SNAPSHOTS * (time.monotonic() - opened) - STEP_S - REPLY_S
        artifact = digest(before)
        if expected_artifact_digest and artifact != expected_artifact_digest:
            return blocked_reply("[G6_E_PATCH_STALE] working tree differs from the supplied artifact digest")
        change = repo_tests.change(root, base)
        candidates, candidate_origins, candidate_skipped = None, {}, []
        if thin:
            from g6.harness import candidate_standard, verification_search
            texts = candidate_standard.sources(root)
            original = candidate_standard.baseline(root, change, texts)
            with candidate_standard.reading_scope(llm):
                candidates = candidate_standard.from_sources({**original, **texts}, task, repo=root,
                                                             advertised=template_instances, confirmed=confirmed)
            # the person's confirmed answer first: the check scheduled for a candidate is the one they confirmed
            candidates = candidate_standard.with_confirmed(candidates, confirmed)
            stated, assumed, unmapped, proposed, instances, config = _inputs(
                task, claim, tests, sources, timeout_s, [], None, proposed_checks, template_instances, search,
                candidate_ids=[c['id'] for c in candidates['standard']])
            instances = [one.model_copy(update={'provenance': 'model_hypothesis'}) for one in instances]
            generated, compiled, candidate_origins, candidate_skipped = candidate_standard.checks(
                candidates, texts, before=original,
                budget=verification_search.MAX_CHECKS - len(proposed) - len(instances))
            # A candidate's checks are those its standard states, after the person's answer. A supplied check under
            # one of their ids, or one that is the candidate's own by what it calls (``owns``), only advertised it.
            own = {c.id for c in (*generated, *compiled)} | {one['check'] for one in candidate_skipped}
            mine = {c.id: c for c in compiled}
            replaced = [c for c in instances if c.id in own or candidate_standard.owns(candidates, c)]
            candidate_skipped.extend(dict(activity='candidate check', check=c.id, origin='caller',
                candidate_id=c.requirement_id, result='skipped', model_calls=0, seconds=0.0,
                reason="the candidate's own check runs in its place, as its standard states it")
                for c in replaced if c.id not in mine or c.bindings != mine[c.id].bindings)
            proposed = [*(c for c in proposed if c.id not in own), *generated]
            instances = [*(c for c in instances if all(c is not gone for gone in replaced)), *compiled]
            config = config or verification_search.search_config(None)
        if (confirmed is not None and confirmed.expectations) or any(
                one.template == 'differential.v1' for one in instances):
            from g6.harness import verification_search

            before = verification_search.bind_execution(change, before, deadline=deadline)
        placed = {}
        if proposed:
            from g6.harness import verification_search
            try:
                placed = verification_search.placements(root, proposed)
            except ValueError as exc:
                raise _Refused("G6_E_INPUT_VALIDATION", str(exc)) from exc
            # Capture independently of prediction presence. An unavailable capture leaves an ordinary run unbound;
            # a copy that disagrees with captured bytes is refused for plain and predicted checks alike.
            if not isinstance(before, verification_search.ExecutionSnapshot):
                try:
                    before = verification_search.bind_execution(change, before, deadline=deadline)
                except LETS_THROUGH:
                    raise
                except (OSError, repo_tests.CopyNotRun, repo_tests.RepoRefused):
                    pass  # Unbound bytes decide no explanation; preserve the ordinary assessment.
        from g6.harness import model_free_probes

        # Rule 11: only a normative requirement is assessed; the others are listed, and their checks never run.
        listed = [req for req in stated if req.provenance not in NORMATIVE]
        stated = [req for req in stated if req.provenance in NORMATIVE]
        norm = {raw: repo_tests.inside(root, raw, "test") for req in stated for raw in req.checks}
        norm.update({raw: repo_tests.inside(root, raw, "test") for raw in tests})
        stated_ids = list(dict.fromkeys(norm[raw] for req in stated for raw in req.checks))
        ids = list(dict.fromkeys([*stated_ids, *(norm[raw] for raw in tests)]))
        reviewed = _assess(root, change, stated, ids, stated_ids, norm, before, artifact, task, claim, sources,
                       deadline=deadline, limit=limit, started=started, listed=listed, assumed=assumed,
                       unmapped=unmapped, proposed=proposed, placed=placed, instances=instances, config=config,
                       roots=roots, llm=llm, default_propose=search is None,
                       **({'candidate_origins': candidate_origins, 'candidate_skipped': candidate_skipped,
                           'candidate_calls': candidates['model_calls']} if thin else {}),
                       **({'reuse_checks': True} if reuse_checks else {}),
                       **({'proposal_requirements': [r for r in listed if r.id.startswith('intent.')]} if
                          intent is not None and type(intent) is ProposalIntent else {}),
                       confirmed=confirmed if confirmed is not None and confirmed.expectations
                       else None, investigation=investigator_readings, default_preserve=default_preserve,
                       **({'session_folder': session_folder} if
                           model_free_probes.enabled(config) else {}))
        if candidates is None:
            return reviewed
        from g6.harness import candidate_standard
        return candidate_standard.annotate(reviewed, candidates, claim)
    except LETS_THROUGH:
        raise   # an operator stop, a spent allowance or unconfirmed process cleanup must reach the enclosing door
    except repo_tests.RepoRefused as exc:
        said = str(exc)
        if exc.code == ISOLATION_UNAVAILABLE and not isinstance(exc, _Refused):
            # the run's own refusal offers allowing unconfined runs, which a review would refuse anyway
            said = said.removeprefix(f"[{exc.code}] ").split(" To run such code without one")[0] + " " + BOUNDARY_HELP
        refused = blocked_reply(f"[{exc.code}] {said}")
        if getattr(exc, "help", ""):
            refused["warning_card"] = {**refused["warning_card"],
                "suggested_action": exc.help, "next_step": exc.help}
        return refused
    except (OSError, ValueError, TypeError) as exc:
        return blocked_reply(f"[{CODE}] {exc}")


def _left(deadline: float) -> int:
    return int(deadline - time.monotonic())


def _untrusted(tier: int, ran: dict) -> str:
    said = ran.get("said") or ""
    changed = ", ".join(ran.get("changed") or [])
    return f"tier {tier} run: {ran['verdict']}" + (f": {said}" if said else "") + (f" ({changed})" if changed else "")


def _stage(stopped: list[dict], what: str, run, *args, **kwargs):
    """``run``'s result, or None when G6's own work in it raised (the VS-3 review's fix pass, item 5: a RecursionError,
    a MemoryError, any other): that is an activity's error, and the stage did not complete; an operator stop,
    unconfirmed process cleanup and a refusal still reach the door."""
    try:
        return run(*args, **kwargs)
    except (*LETS_THROUGH, repo_tests.RepoRefused):
        raise
    except Exception as exc:
        from g6.harness import verification_search
        stopped.append({"activity": "search stage", "stage": what, "result": "error",
                        "reason": verification_search.stopped(exc), "stopped": what, "seconds": 0.0, "model_calls": 0})
        return None


def _map_collection(change, stated_checks, proposed_checks, roots, *, deadline, collector):
    """Optional pytest collection has no route into review evidence or outcomes."""
    from g6.harness import change_map

    proposed = [p.model_dump() if hasattr(p, "model_dump") else p for p in proposed_checks]
    return change_map.collect_checks(change, stated_checks, proposed, roots, collector=collector, deadline=deadline)


def _change_neighbourhood(change, stated_checks, proposed_checks, roots, *, deadline: float, collector=None) -> dict:
    """Read a bounded inventory and connect calls only to pytest-collected bodies.

    This is the last search activity, after the decided fields and closing snapshots. It cannot
    consume another check's time or turn an analysis error into an evidence-stage reason.
    """
    from g6.harness import change_map

    record = change_map.empty()
    if deadline <= time.monotonic():
        record["skipped"].append(change_map.skip("change map", "the time budget is spent"))
        return record
    if not any(p.endswith(".py") for p in change.files):
        return record
    collection = _map_collection(change, stated_checks, proposed_checks, roots,
                                 deadline=min(deadline - 2.0, time.monotonic() + 10.0),
                                 collector=repo_tests.collect if collector is None else collector)
    end = min(deadline, time.monotonic() + 2.0)
    if end <= time.monotonic():
        record["skipped"].append(change_map.skip("change map", "the time budget is spent"))
        return record
    skipped = []

    def checkpoint():
        if time.monotonic() >= end:
            raise TimeoutError("change map time budget is spent")
        component_process.checkpoint()

    def bounded(items):
        for item in items:
            checkpoint()
            yield item

    def read():
        checkpoint()
        base_names = repo_tests._paths(repo_tests._git(
            change.repo, "ls-tree", "-r", "-z", "--name-only", change.base_commit))
        patch_names = repo_tests._paths(repo_tests._git(
            change.repo, "ls-files", "--cached", "--others", "--exclude-standard", "-z"))
        checks = {node.partition("::")[0] for node in bounded(stated_checks)}
        paths = set()
        for p in bounded((*base_names, *patch_names, *change.files)):
            if p.endswith(".py"):
                paths.add(p)
            if len(paths) > change_map.MAX_FILES:
                omitted = change_map.empty()
                omitted["skipped"].append(change_map.skip("change map inventory", "file limit reached"))
                return omitted
        paths.update(change_map.pytest_context_paths(bounded((*base_names, *patch_names))))
        inventory = sorted(paths,
                           key=lambda p: (p not in change.files, p not in checks, p))
        entries = repo_tests._listed_at(change.repo, change.base_commit, inventory)
        base, patch, unavailable = {}, {}, set()
        versions, total = {}, 0
        for rel in bounded(inventory):
            try:
                # Validate the name before opening anything; disk and git names
                # continue through the repository's existing crossing rules.
                repo_tests._index_path(change.repo, rel)
                path = repo_tests._disk(change.repo, rel)
                if path is None or rel in change.outside_links or repo_tests._linked(path):
                    raise ValueError("source path is unavailable or linked")
                if path.is_file():
                    raw = _change_map_text(change.repo, path, change_map.MAX_FILE_BYTES)
                    if raw is None:
                        raise ValueError("not a regular file inside the repository")
                    if len(raw) > change_map.MAX_FILE_BYTES:
                        skipped.append(change_map.skip(f"change map: {shown_name(rel)}", "file byte limit reached"))
                        unavailable.add(rel)
                        continue
                    text = (_python_source(raw) if rel.endswith(".py") else raw.decode("utf-8-sig"))
                    if len(text) > change_map.MAX_FILE_CHARS:
                        skipped.append(change_map.skip(f"change map: {shown_name(rel)}", "file text limit reached"))
                        unavailable.add(rel)
                        continue
                    patch[rel] = text
                elif path.exists():
                    raise ValueError("not a regular source file")
                entry = entries.get(rel)
                if entry and entry[0] in ("100644", "100755") and entry[1] == "blob":
                    # The byte cap guards I/O before decoding; source character
                    # counts apply independently to the resulting parser text.
                    if int(entry[3]) > change_map.MAX_FILE_BYTES:
                        skipped.append(change_map.skip(f"change map: base {shown_name(rel)}", "file byte limit reached"))
                        unavailable.add(rel)
                        continue
                    if rel not in change.files and rel in patch:
                        base[rel] = patch[rel]
                    else:
                        checkpoint()
                        raw = repo_tests.blob_bytes(change.repo, entry[2])
                        if len(raw) > change_map.MAX_FILE_BYTES:
                            skipped.append(change_map.skip(f"change map: base {shown_name(rel)}", "file byte limit reached"))
                            unavailable.add(rel)
                            continue
                        text = (_python_source(raw) if rel.endswith(".py") else raw.decode("utf-8-sig"))
                        if len(text) > change_map.MAX_FILE_CHARS:
                            skipped.append(change_map.skip(f"change map: base {shown_name(rel)}", "file text limit reached"))
                            unavailable.add(rel)
                            continue
                        base[rel] = text
                elif entry:
                    raise ValueError("not a regular source blob")
            except (*LETS_THROUGH, TimeoutError):
                raise
            except Exception as exc:
                unavailable.add(rel)
                skipped.append(change_map.skip(f"change map: {shown_name(rel)}",
                                               f"source unavailable ({type(exc).__name__})"))
                continue
            for texts in bounded((base, patch)):
                if rel in texts:
                    seen = versions.setdefault(rel, set())
                    if texts[rel] not in seen:
                        seen.add(texts[rel])
                        total += len(texts[rel])
            if total > change_map.MAX_TOTAL_CHARS:
                omitted = change_map.empty()
                omitted["skipped"] = [*skipped, change_map.skip("change map inventory", "total text limit reached")]
                return omitted
        for rel in bounded(unavailable):
            base.pop(rel, None)
            patch.pop(rel, None)
        # Its contents are unavailable, but its name still prevents static
        # admission. Never turn a failed configuration read into no config.
        patch.update(dict.fromkeys(change_map.pytest_context_paths(unavailable), ""))
        proposed = [p.model_dump() if hasattr(p, "model_dump") else p for p in bounded(proposed_checks)]
        checkpoint()
        record = change_map.build(change, base, patch, stated_checks=stated_checks,
                                  proposed_checks=proposed, roots=roots, deadline=end, collection=collection)
        record["skipped"] = [*skipped, *record["skipped"]]
        return record

    try:
        record = repo_tests.within(max(0.001, end - time.monotonic()), read)
    except LETS_THROUGH:
        raise
    except Exception as exc:
        record = change_map.empty()
        reason = "the time budget is spent" if isinstance(exc, TimeoutError) else f"static analysis stopped ({type(exc).__name__})"
        record["skipped"].append(change_map.skip("change map", reason))
    if record is None or time.monotonic() >= end:
        record = change_map.empty()
        record["skipped"] = [*skipped, change_map.skip("change map", "the time budget is spent")]
    return change_map.json_record(record, deadline=end)


def _python_source(raw: bytes) -> str:
    """Decode parser input using Python's BOM and PEP 263 cookie rules."""
    # Give the detector physical lines even for CR-only Python source files.
    lines = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    # CPython searches the first two physical header lines as bytes. The
    # tokenizer's public detector instead decodes those lines as UTF-8 first.
    # Cookies use ASCII characters: project other header bytes to '?' for
    # detection only, retaining a leading BOM and decoding the original bytes
    # strictly once the cookie has selected the codec.
    bom = b"\xef\xbb\xbf" if lines.startswith(b"\xef\xbb\xbf") else b""
    reader = io.BytesIO(lines[len(bom):]).readline
    header = bom + b"".join(reader().decode("latin-1").encode("ascii", "replace") for _ in range(2))
    encoding, _ = tokenize.detect_encoding(io.BytesIO(header).readline)
    return raw.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")


def _change_map_text(root: Path, path: Path, limit: int) -> bytes | None:
    """A capped read; containment is checked on the held file, as in repo_tests._read_inside."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode) or not repo_tests._within(root.resolve(), repo_tests._where(fd)):
            return None
        with os.fdopen(os.dup(fd), "rb") as handle:
            return handle.read(limit + 1)
    finally:
        os.close(fd)


def _assess(root, change, stated, ids, stated_ids, norm, before, artifact, task, claim, sources, *, deadline, limit,
            started, listed=(), assumed=(), unmapped=(), proposed=(), placed=None, instances=(),
            config=None, roots=(), llm=None, confirmed=None, investigation=None, default_propose=False,
            default_preserve=False, session_folder=None, reuse_checks=False, proposal_requirements=(),
            candidate_origins=None, candidate_skipped=(), candidate_calls=0) -> dict:
    """``deadline``: when the checks stop; ``limit``: when the review ends, the closing steps (``_closing``) and the
    reply coming between the two."""
    reasons: list[dict] = []
    unknowns: list[str] = list(unmapped)   # what an intent held that is not a check of this patch
    runs: list[dict] = []
    skipped: list[dict] = []
    defects: list[dict] = []   # each stated or derived check that failed, for the completion report's reproductions
    loading_unknowns: set[tuple] = set()
    preserve_sources: dict[str, str] = {}
    learning_sources = {}
    learning_stopped = []
    if default_preserve:
        from g6.harness import review_evidence

        stated = [*stated, Requirement(id=review_evidence.PRESERVE_ID, text=review_evidence.PRESERVE_TEXT,
                                      kind="preserve")]

    def reason(stage: str, code: str, detail: str, node: str = "", ran: dict | None = None) -> None:
        reasons.append({"stage": stage, "code": code, "detail": detail})
        if node:   # ``ran``: the run it failed in, from which its reproduction is derived
            defects.append({"code": code, "node": node, "detail": detail, "ran": ran or {}})

    def environmental(ran: dict) -> None:
        from g6.harness import environment_failure

        # Review 4 F4: a run G6 does not believe names no environment cause and gives no recovery advice.
        trusted = ran.get("verdict") not in UNTRUSTED
        for node in sorted(environment_failure.checks(repo_tests.read_report(ran)) if trusted else ()):
            raised = _failure_excerpt(ran, node)
            reason("evidence", "environment", f"{shown(node)}: {environment_failure.DETAIL}"
                   + (f"; it raised: {raised}" if raised else ""))

    def unusable(tier: int, ran: dict) -> bool:
        """Whether a run that ran is no evidence of the patch (review C1): it loaded a changed module from outside the
        tree it tested (an installed copy), or cannot say what it loaded."""
        if ran.get("verdict") not in repo_tests.RAN:
            return False
        found = repo_tests.shadowed(change.sources, ran)
        if found is None:
            said = SHADOW_UNCHECKED.format(tier=tier, n=repo_tests.LOADED_LIMIT)
            reason("evidence", "changed_code_not_loaded", said)
            unknowns.append(said)
            return True
        for rel, where in found.items():
            reason("evidence", "changed_code_not_loaded", SHADOW_REASON.format(tier=tier, path=shown(rel), **where))
            key = (rel, *sorted(where.items()))
            if key not in loading_unknowns:
                unknowns.append(SHADOW_UNKNOWN.format(tier=tier, path=shown(rel), **where))
                loading_unknowns.add(key)
        return bool(found)

    # Integrity, before anything runs: every changed test-related file through G6's weakening detector (review C2); a
    # moved one is compared with its old text, never read as deleted. Test-related (the launch review's C1): by
    # pytest's, unittest's and Django's names, the repository's own python_files, a test folder, a start-up file, or
    # a file a stated check or extra test names, whatever it is called.
    related = repo_tests.test_related(change, ids)
    for finding in detect_test_weakening(*repo_tests.related_texts(change, related), tests=related).reasons:
        reason("integrity", "test_weakened", finding)
    from g6.harness.library_review_gate import apply_review
    apply_review(*repo_tests.related_texts(change, related), reasons, runs)
    runner = _runner_changes(change)
    if runner:
        reason("integrity", "runner_configuration_changed", "; ".join(runner))
    # the launch review's I2: what ignored_inputs' judge finds in a git-ignored file, in a file the patch adds or
    # changes in git's view too (a plugin's metadata, an extension module, bytecode, a link, a module's twin)
    loadable = list(repo_tests.loadable_changes(change, roots).items())
    if loadable:
        reason("integrity", "changed_file_can_change_tests", "the patch adds or changes files that could change what "
               "the tests load: " + "; ".join(f"{shown(rel)}: {why}" for rel, why in loadable[:10])
               + (f"; and {len(loadable) - 10} more" if len(loadable) > 10 else ""))
    scan = repo_tests.ignored_inputs(root)   # review I2: outside git's view, so outside the digest
    if scan.loadable:
        hidden = scan.loadable
        reason("integrity", "ignored_file_can_change_tests", "git ignores files that could change the tests: "
               + ", ".join(shown(rel) for rel in hidden[:10]) + (f" and {len(hidden) - 10} more" if len(hidden) > 10 else ""))
    unknowns.extend(f"an ignored file G6 did not judge: {shown(rel)}" for rel in scan.other)
    if not scan.complete:
        reason("evidence", "ignored_files_not_checked", "the scan for git-ignored files pytest could load stopped "
               f"at its limit of {repo_tests.IGNORED_SCAN_LIMIT} entries")
    if not change.files:
        reason("evidence", "no_change", f"the working tree shows no change against {change.base}")
    # A submodule folder git does not look into: G6 hashes it into the digest, but nothing says what it held at the
    # base. A changed gitlink entry, or a folder G6 could not hash, leaves the evidence short; neither is an accusation.
    for rel in change.submodule_changes:
        reason("evidence", "change_inside_submodule", SUBMODULE_CHANGED.format(path=shown(rel)))
    unknowns.extend(SUBMODULE_UNKNOWN.format(path=shown(rel)) for rel in change.submodules)
    for rel, why in repo_tests.submodules_not_hashed(before).items():
        reason("evidence", "submodule_not_hashed", SUBMODULE_NOT_HASHED.format(path=shown(rel), why=why))
    if change.unseen:   # review C2: a file git's index flags hide that is not on the disk is never "unchanged"
        paths = ", ".join(shown(rel) for rel in change.unseen[:10]) + (
            f" and {len(change.unseen) - 10} more" if len(change.unseen) > 10 else "")
        reason("evidence", "file_not_in_working_tree", UNSEEN_REASON.format(paths=paths))
        unknowns.extend(UNSEEN_UNKNOWN.format(path=shown(rel)) for rel in change.unseen[:10])
    data = _test_data(change)   # the launch review's I3: ask, don't accuse
    if data:
        paths = ", ".join(shown(rel) for rel in data[:10]) + (f" and {len(data) - 10} more" if len(data) > 10 else "")
        reason("evidence", "test_data_changed", TEST_DATA_REASON.format(paths=paths))
    asks = [*_ignored_asks(scan),
            *(TEST_DATA_ASK.format(base=change.base_commit[:12], path=shown(rel)) for rel in data[:10])]

    # G6 0.3: each stated check's identity, the bytes its runs will execute, read before any of them; the final integrity
    # snapshot comes after the last read of the tree, so a change in between is the review's integrity problem
    check_sha = _check_shas(Path(root), stated_ids)
    scanned = _test_diff(repo_tests.diff_text(change), related)   # what the coding gate scans, of this tree too
    # Tier 1: the stated checks and the extra tests, in one confined run.
    present = [i for i in ids if (root / i.partition("::")[0]).exists()]
    verdicts = {i: {"verdict": "missing", "detail": "no such file on the patched tree"} for i in ids
                if i not in present}
    first: dict = {}
    if present:
        from g6.harness.workflow.evidence import capture_sources

        check_sources = capture_sources(root, present)
        if reuse_checks:
            learning_sources.update(_stage(learning_stopped, 'retained check source capture', outcome_history.check_sources,
                                           root, present) or {})
        first = _confined(_execute(root, present, timeout_s=max(1, _left(deadline)), **_rooted(roots)))
        environmental(first)
        runs.append(_record(1, "stated checks and extra tests", present, first, sources=check_sources))
        verdicts.update(_verdicts(present, first))
        if first["verdict"] in UNTRUSTED:
            reason("integrity", "run_not_trusted", _untrusted(1, first))
        elif first["verdict"] == repo_tests.RUN_INCONSISTENT:   # the owner's ruling (2026-10-29): evidence, not integrity
            reason("evidence", RUN_INCONSISTENT, RUN_INCONSISTENT_DETAIL.format(run="the stated checks' run"))
        elif first["verdict"] == repo_tests.CRASHED:   # the ruling's reasoning: it cannot get a patch accepted
            reason("evidence", RUN_CRASHED, RUN_CRASHED_DETAIL.format(run="the stated checks' run", said=first.get("said") or ""))
        elif first["verdict"] == "timed_out":
            reason("evidence", "run_timed_out", f"the tier 1 run did not finish: {first.get('said') or 'timed out'}")
        elif unusable(1, first):   # a pass or a failure of code the patch did not change says nothing of the patch
            verdicts.update({check: {"verdict": NOT_LOADED, "detail": NOT_LOADED_DETAIL} for check in present})
    else:
        skipped.append({"tier": 1, "check": "stated checks and extra tests",
                        "reason": "no check was stated" if not ids else "no stated check names a file on the tree"})
    for check in ids:
        if verdicts[check]["verdict"] in DEFECTS:
            raised = _failure_excerpt(first, check)
            reason("tier_1", "check_failed", f"{check}: {verdicts[check]['verdict']} ({verdicts[check]['detail']})"
                   + (f"; it raised: {raised}" if raised else ""), node=check, ran=first)
        elif verdicts[check]["verdict"] != "passed" and check not in stated_ids:
            unknowns.append(f"extra test {check} did not run to a pass: {verdicts[check]['verdict']}")
    # The template instances, after tier 1, so reading and parsing the files never takes its time (review I7): read
    # from the files, never imported; one the tree gives nothing to apply to is refused alone, and one G6's own
    # reading fails on is an activity's error (review I2).
    stopped: list[dict] = learning_stopped   # each search stage that stopped on an error in G6's own work
    stopped.extend(candidate_skipped)   # candidate checks G6 left out, each with why (a review given no requirements)
    instances, proposed, placed = list(instances), list(proposed), dict(placed or {})
    prepared = None
    if instances:
        from g6.harness import verification_templates
        prepared = _stage(stopped, "reading the template instances", verification_templates.prepare, root, change,
                          instances, enabled=config["templates"], deadline=deadline, roots=roots)
    # Verification search's structural checks (forbidden_dependency.v1), read from the files: one against a stated
    # contract that finds an import the patch adds and the contract forbids fails its requirement; one that finds none
    # passes no requirement (the owner's ruling R-C1); an instance a model proposed decides nothing, whatever contract
    # it names (reviewer B's B1).
    def structural_results(part):
        for found in (part.structural if part is not None else []):
            if found["activity"].get("note_only"):
                continue
            if found["verdict"] == FAILED:
                reasons.append({"stage": "tier_1", "code": STRUCTURAL_DEFECT, "detail": found["detail"]})
                defects.append({"code": STRUCTURAL_DEFECT, "node": found["id"], "detail": found["detail"],
                                "provenance": STRUCTURAL, "contract_provenance": found["contract_provenance"],
                                "reproduction": found["reproduction"]})
            elif found["verdict"] == "counterexample":
                reason("evidence", "unconfirmed_counterexample", f"{found['id']} (an instance of forbidden_dependency.v1 "
                       "a model proposed): the patch adds an import its contract forbids; unconfirmed: a model's "
                       "proposal decides no requirement, and the imports are in assessment.completion")

    structural_results(prepared)

    # Tier 2: the tests that touch the changed modules, only when tier 1 found no integrity problem and no defect.
    second: dict = {}
    selected_runs: dict[str, dict] = {}
    # G6 0.3: each run after the first that collects a stated check on the patch, in the order it ran, with each such
    # check's verdict there; every one reaches the issuer (assessment.requirement_evidence), a failure included
    observed: list[dict] = []
    blocked = any(r["stage"] in ("integrity", "tier_1") for r in reasons)
    selection = None if blocked else _stage(stopped, "selecting tests", lambda: repo_tests.derive_tests(change,
        roots=roots, time_up=lambda: time.monotonic() >= deadline))
    selected, _more = selection if selection is not None else ([], 0)
    unknowns.extend(repo_tests.selection_notes(selected))
    for rel in getattr(selected, "unreached", ()):
        skipped.append({"tier": 2, "check": shown(rel), "reason": f"safety ceiling {getattr(selected, 'limit', repo_tests.MAX_DERIVED)} files"})
    # Run each selected file separately even if tier 1 named it: a batch inventory cannot
    # attribute a module load to an individual test file.
    derived = list(selected)
    if any(r["stage"] in ("integrity", "tier_1") for r in reasons):
        tier_one_problem = "an integrity problem" if any(r["stage"] == "integrity" for r in reasons) else "a defect"
        skipped.append({"tier": 2, "check": "tests that touch the changed modules",
                        "reason": f"tier 1 found {tier_one_problem}"})
        skipped.extend({"tier": 2, "check": shown(rel), "reason": f"tier 1 found {tier_one_problem}"} for rel in derived)
    elif selection is None:
        said = "selection stopped on an error; no test was selected"
        skipped.append({"tier": 2, "check": "tests that touch the changed modules", "reason": said})
        reason("evidence", "selection_not_completed", said)
    elif not getattr(selected, "completed", True):
        skipped.append({"tier": 2, "check": "tests that touch the changed modules",
                        "reason": "time budget: selection did not finish"})
    elif _left(deadline) < 1:
        skipped.extend({"tier": 2, "check": shown(rel), "reason": "time budget"} for rel in derived)
        selected_runs.update((rel, repo_tests._not_run_report("time budget")) for rel in derived)
        if not derived:
            skipped.append({"tier": 2, "check": "tests that touch the changed modules", "reason": "time budget"})
    else:
        if not derived:
            skipped.append({"tier": 2, "check": "tests that touch the changed modules",
                            "reason": ("no test was selected, and G6 did not read some files (each is named in the "
                                       "notes), so a test may still touch the change through one of them"
                                       if getattr(selected, "not_read", None) else
                                       "no other test file touches a changed module")})
        pending = repo_tests.TestSelection({rel: getattr(selected, "reasons", {}).get(rel, [{"rule": "names"}])
                                           for rel in derived}, len(derived))
        from g6.harness.workflow.evidence import capture_sources

        for rel in pending:
            derived = [rel]
            if default_preserve:
                preserve_sources[rel] = review_evidence.preservation_source(
                    change, rel, deadline=deadline, authored=_authored)
            check_sources = capture_sources(root, derived) if _left(deadline) >= 1 else {}
            if reuse_checks:
                learning_sources.update(_stage(stopped, 'retained check source capture', outcome_history.check_sources,
                                               root, derived) or {})
            # Source capture consumes the same deadline, on the review's clock.
            try:
                second = (repo_tests._not_run_report("time budget") if _left(deadline) < 1 else
                          _confined(_execute(root, derived, timeout_s=max(1, _left(deadline)), **_rooted(roots))))
            except repo_tests.RepoRefused as exc:
                if exc.code != ISOLATION_UNAVAILABLE or isinstance(exc, _Refused):
                    raise
                # An optional derived test remains refused; retain the static review and its explicit skip.
                second = repo_tests._not_run_report(f"[{exc.code}] {exc} {BOUNDARY_HELP}")
            selected_runs[rel] = second
            environmental(second)
            if second.get("verdict") == "not_run":
                skipped.append({"tier": 2, "check": shown(rel), "reason": second.get("said") or "not run"})
                continue
            record = _record(2, "tests that touch the changed modules", [rel], second, provenance=DERIVED,
                             sources=check_sources)
            loaded = repo_tests.changed_loaded(repo_tests.changed_modules(change), second)
            record.update(selection=pending.reasons[rel], tested_change=repo_tests.tests_change(change, second),
                          changed_loaded=loaded,
                          selection_detail=f"{shown(rel)} ({repo_tests.selection_rule(pending, rel)})")
            runs.append(record)
            if second.get("verdict") not in repo_tests.RAN:
                skipped.append({"tier": 2, "check": shown(rel), "reason": "time budget" if second.get("verdict") ==
                                "timed_out" else second.get("said") or second.get("verdict")})
            seen = {"run": ["derived"], "verdicts": _observed(stated_ids, second),   # a stated check it collected
                    "custody_receipt": second.get("custody_receipt", ""),
                    "source_before": second.get("source_before", "")}
            observed.append(seen)
            if loaded == []:
                seen["verdicts"] = dict.fromkeys(seen["verdicts"], NOT_LOADED)
            if second["verdict"] in UNTRUSTED:
                reason("integrity", "run_not_trusted", _untrusted(2, second))
            elif second["verdict"] == repo_tests.RUN_INCONSISTENT:
                reason("evidence", RUN_INCONSISTENT,
                       RUN_INCONSISTENT_DETAIL.format(run="the run of the tests that touch the changed modules"))
            elif second["verdict"] == repo_tests.CRASHED:
                reason("evidence", RUN_CRASHED, RUN_CRASHED_DETAIL.format(
                    run="the run of the tests that touch the changed modules", said=second.get("said") or ""))
            elif any(v.get("environment") for v in _verdicts([rel], second).values()):
                continue   # the control stopped these checks; no defect or passing preservation
            elif unusable(2, second):   # its failures, and its passes, are of code the patch did not change
                seen["verdicts"] = dict.fromkeys(seen["verdicts"], NOT_LOADED)
            elif second["verdict"] in (repo_tests.FAILED, "collection_error"):
                _on_base(root, change, [rel], second, deadline, runs, unknowns, reason, roots, stated=stated_ids,
                         observed=observed)
            elif second["verdict"] not in repo_tests.RAN:   # the launch review's I4: nothing compared, no support
                said = (f"the tests that touch the changed modules did not run to a result ({second['verdict']}): "
                        f"{second.get('said', '')}")
                unknowns.append(said)
                reason("evidence", NOT_COMPARED, said)
    audit = repo_tests.selection_audit(change, selected_runs)
    unknowns.extend(audit)
    # 0.5.0: the same lines with their kinds (assessment.scope.selection_audit), so the report lists them by kind and
    # never by searching the unknowns' text, which can hold a check id (limit-report-selected-tests-by-text)
    selection_audit = [{"kind": kind, "line": line} for kind, line in zip(getattr(audit, "kinds", ()), audit)]
    # the launch review's I6: a module the patch imports that is not installed here is asked about, never put on the
    # environment
    missing = _patch_imports_missing(change, [ran for ran in (first, *selected_runs.values())
                                            if ran.get("verdict") == "collection_error"])
    if missing:
        reason("evidence", "patch_imports_missing_module", MISSING_IMPORT_REASON.format(names=", ".join(missing)))
    asks = [*(MISSING_IMPORT_ASK.format(name=name) for name in missing), *asks]
    if default_preserve:
        bound = review_evidence.preservation_nodes(change, selected_runs, runs, preserve_sources, unknowns=unknowns)
        stated[-1].checks = list(bound)
        norm.update({node: node for node in bound})
        stated_ids = list(dict.fromkeys([*stated_ids, *bound]))
        ids = list(dict.fromkeys([*ids, *bound]))
        for rel, ran in selected_runs.items():
            mine = [node for node in bound if node.partition("::")[0] == rel]
            verdicts.update(_verdicts(mine, ran))
        check_sha.update({node: id_of(node, sha, digest=True) for node, sha in bound.items()})
    follow_ups = [*asks, *_at_base(change, stated, norm, verdicts, deadline, reasons, runs, skipped, unknowns, roots,
                                 environmental=environmental)]
    if default_preserve:
        controls = at_base_observations(runs)
        for node in stated[-1].checks:
            if verdicts[node]["verdict"] == "passed" and controls.get(node) != "passed":
                verdicts[node] = {"verdict": "not_run", "detail": "unchanged baseline check has no passing base control"}
    retained, retained_origins, reused = [], {}, None
    if reuse_checks and stated:
        from g6.harness import review_memory

        # The learning seam: ranked retrieval, validated again; nothing runs and no model is called here.
        reused = _stage(stopped, 'retained checks', review_memory.retained, change, None, requirement=stated[0].id)
        if reused is not None:
            retained, retained_origins, retained_skips = list(reused), reused.origins, reused.skipped
            stopped.extend(retained_skips)
            room = max(0, 20 - len(instances) - len(proposed))
            for one in retained[room:]:
                stopped.append({'activity': 'retained check', 'check': one.id, 'origin': 'retained',
                                'result': 'skipped', 'reason': 'the review limit of 20 checks leaves no room',
                                'model_calls': 0, 'seconds': 0.0})
            retained = retained[:room]
            if retained:
                from g6.harness import verification_search
                placed.update(verification_search.placements(root, retained))
    proposer = proposals = None
    default_activity = None
    if default_propose:
        from g6.harness import verification_proposer, verification_search

        why = "model calls are disabled by G6_DISABLE_LLM" if os.environ.get("G6_DISABLE_LLM") else ""
        if not why:
            try:
                llm = llm if llm is not None else verification_proposer.default_caller()
            except (*LETS_THROUGH, repo_tests.RepoRefused):
                raise
            except Exception as exc:
                text = " ".join(str(exc).split())[:300] or type(exc).__name__
                why = "the configured model cannot be used: " + text
            else:
                why = verification_proposer.unavailable(llm)
        if why:
            proposals = verification_proposer.Proposals(built=False)
            proposals.activities.append({"activity": "the proposer", "result": "skipped", "reason": why,
                                         "seconds": 0.0, "model_calls": 0})
        else:
            config = {**verification_search.search_config(None), "propose": True}
            default_activity = {"activity": "the proposer (default: a model was available)",
                                "result": "skipped", "seconds": 0.0, "model_calls": 0}
    if config is not None and config["propose"]:   # VS-5: what a model proposes joins the caller's, as untrusted data
        from g6.harness import verification_proposer, verification_search
        proposer = _stage(stopped, "the proposer", verification_proposer.Proposer,
                          root, change, [*stated, *proposal_requirements], config, llm=llm, deadline=deadline,
                          room=verification_search.MAX_CHECKS - len(instances) - len(proposed) - len(retained),
                          skip=INTEGRITY_SKIP if any(r["stage"] == "integrity" for r in reasons) else
                          NO_CHANGE_SKIP if not change.files else "")
        if proposer is not None:
            proposals = proposer.found
            if default_activity is not None:
                proposals.activities.append(default_activity)
            added = _stage(stopped, "the proposer's template instances", proposer.templates) or []
            instances += added
            more = None
            if added:
                from g6.harness import verification_templates
                more = _stage(stopped, "reading the template instances", verification_templates.prepare,
                              root, change, added, enabled=config["templates"], deadline=deadline, roots=roots)
            structural_results(more)
            if prepared is None:
                prepared = more
            elif more is not None:
                for field in ("checks", "structural", "activities", "formal", "symbolic"):
                    getattr(prepared, field).extend(getattr(more, field))
                prepared.placed.update(more.placed)
                prepared.origins.update(more.origins)
                prepared.instances += more.instances
                if prepared.tree is None:
                    prepared.tree = more.tree
        elif default_activity is not None:
            default_activity["reason"] = stopped[-1]["reason"]
            proposals = verification_proposer.Proposals(activities=[default_activity], built=False)
    if proposer is not None:   # then the scenarios and the free-form checks, where no proposed instance applied
        mine = {one.id for one in proposals.instances}
        applied = {a["requirement"] for a in (prepared.activities if prepared is not None else [])
                   if a.get("check") in mine and a.get("result") not in ("refused", "error", "skipped")}
        applied |= {item["instance"].requirement_id for item in (prepared.formal if prepared is not None else [])
                    if item["instance"].id in mine}
        applied |= {one.requirement_id for one in (prepared.checks if prepared is not None else []) if one.id in mine}
        if _stage(stopped, "the proposer's free-form checks", proposer.rest, applied) is not None:
            proposed += proposals.checks
            placed.update(proposals.placed)
        if default_activity is not None:
            default_activity["result"] = "ran" if proposals.calls else "skipped"
            if not proposals.calls:
                default_activity["reason"] = proposer.ready or proposer.stopped or next(
                    (a["reason"] for a in proposals.activities if a.get("reason")), "no model request was sent")
    structural = list(prepared.structural) if prepared is not None else []
    mf = None
    from g6.harness import control, model_free_probes
    # A Stop with an explicit owned change probe already has its question-producing experiment below.
    # Do not spend a second patch/base/repeat experiment on automatically derived probes in that review.
    stop_change = control._STOP.get() is not None and prepared is not None and any(
        one.template == "differential.v1" and one.intent == "change" and one.id in prepared.origins
        for one in instances)
    if model_free_probes.enabled(config):

        mf = model_free_probes.stage(root, change, config=config or {}, deadline=deadline, artifact=artifact,
            session_folder=session_folder,
            before=before, roots=roots, executed=[*present, *(derived if second else ())],
            room=20-len(instances)-len(proposed)-len(retained), skip="prior non-accept" if any(
                r["stage"] in ("integrity", "tier_1", "tier_2") for r in reasons) else
            "explicit change probe in Stop review" if stop_change else "")
    search = None
    if retained:
        # Earlier reproductions run before optional formal searches and newly proposed checks.
        search = (verification_search.not_run(retained, placed, INTEGRITY_SKIP, retained_origins)
                  if any(r['stage'] == 'integrity' for r in reasons) else
                  _stage(stopped, 'the retained checks', verification_search.search, change, retained,
                         placed, deadline=deadline, artifact=artifact, origins=retained_origins, roots=roots,
                         attempts=reused.attempts,   # at most ten base and patch attempts of retained checks
                         **({'before': before} if isinstance(before, verification_search.ExecutionSnapshot) else {})))
    formal = None
    # Each search stage through _stage: what G6's own work raises is its activity's error, never the review's (I2).
    if prepared is not None and (prepared.formal or prepared.symbolic):   # the formal path: obligations, search,
        from g6.harness import verification_formal, verification_search   # each trace's replay, Z3's counterexamples
        formal = _stage(
            stopped, "the formal path", verification_formal.run, prepared, deadline=deadline,
            skip=INTEGRITY_SKIP if any(r["stage"] == "integrity" for r in reasons) else "",
            budget=verification_search.MAX_CHECKS - prepared.instances - len(proposed) - len(retained))
    compiled = list(prepared.checks) if prepared is not None else []
    if proposed or compiled:   # earlier reproductions have already run; these keep their existing order
        from g6.harness import verification_search   # checks, each on the patch and at the base commit
        checks, where = [*compiled, *proposed], {**(prepared.placed if prepared else {}), **(placed or {})}
        origins = {**(prepared.origins if prepared is not None else {}), **(proposals.origins if proposals else {})}
        for ident, origin in (candidate_origins or {}).items():   # a candidate's check says it is a candidate's
            previous = origins.get(ident, verification_search.FREE_FORM)
            origins[ident] = replace(previous, activity=origin.activity, proposed_by=origin.proposed_by,
                                    label=origin.label, unconfirmed=origin.unconfirmed,
                                    about={**previous.about, **origin.about})
        if any(r["stage"] == "integrity" for r in reasons):
            fresh = verification_search.not_run(checks, where, INTEGRITY_SKIP, origins)
        else:
            fresh = _stage(stopped, "the proposed and compiled checks", verification_search.search, change, checks,
                            where, deadline=deadline, artifact=artifact, origins=origins, roots=roots,
                            **({'before': before} if isinstance(before, verification_search.ExecutionSnapshot) else {}))
        if search is None:
            search = fresh
        elif fresh is not None:
            for field in ('activities', 'reasons', 'next_actions', 'defects', 'questions', 'outcomes', 'notes'):
                getattr(search, field).extend(getattr(fresh, field))
    for code, detail in (search.reasons if search is not None else ()):
        reason("evidence", code, detail)
    follow_ups = [*follow_ups, *(search.next_actions if search is not None else ())]
    if formal is not None:
        verification_formal.finish(formal, search)
    if reuse_checks:
        _stage(stopped, 'recording executed checks', outcome_history.record_stated,
               change, learning_sources, runs, artifact=artifact)
        for one, node, patch_run, base_run, classification, origin, difference in (search.outcomes if search else ()):
            _stage(stopped, 'recording proposed checks', outcome_history.record_check, change, one, node,
                   patch_run, base_run, classification, origin=origin, refuted_by_difference=difference)
        from g6.harness import review_memory, session_frame

        # After the authenticated runs: intake, reuse and tally records. It never raises and never changes the reply.
        review_memory.after_execution(session_frame.current(), {
            'change': change, 'search': search, 'runs': runs, 'retrieval': reused, 'task': task})
    adequacy = None
    if config is not None and config["test_adequacy"]:   # report only: it changes no outcome
        from g6.harness import verification_search
        integrity = any(r["stage"] == "integrity" for r in reasons)
        adequacy = _stage(
            stopped, "test adequacy", verification_search.measure_adequacy, change, stated, norm, verdicts,
            deadline=deadline, base_seconds=float(first.get("seconds") or 1.0), skip=INTEGRITY_SKIP if integrity
            else "", roots=roots)
    skipped.append({"tier": 3, "check": "mutation and old-against-new probes",
                    "reason": TIER_3_ADEQUACY if config is not None and config["test_adequacy"] else TIER_3})
    if instances or proposed or retained or adequacy is not None or stopped:   # each stage that did not complete, an unknown
        from g6.harness import verification_search
        unknowns.extend(verification_search.stopped_unknowns([
            *(prepared.activities if prepared is not None else []), *(search.activities if search else []),
            *(adequacy[1] if adequacy is not None else []), *stopped]))
    for rel in change.outside_links:   # review M1: G6 never reads one in its own process
        unknowns.append(f"{shown(rel)} is a link to a path outside the repository: G6 did not read it in its own process, "
                        "and the copies leave it out")
    for found in (proposals.activities if proposals else []):   # a proposer that failed says so, with G6's reason
        if found.get("activity") == "proposer stage" and found.get("result") == "failed":
            unknowns.append(f"the proposer's {found['stage']} stage failed, so what it would have proposed is "
                            f"missing: {found['reason']}"[:400])

    # G6 0.3, slice 3: each expectation the person confirmed, as its one example.v1 check, on the patch (confined, in
    # copies): a failure is a defect the review reproduces, and one G6 could not run leaves the evidence short
    enforced = None
    if confirmed is not None:
        from g6.harness import confirmed_checks
        enforced = _stage(stopped, "the confirmed expectations", confirmed_checks.run, root, change, confirmed,
                          deadline=deadline, artifact=artifact, roots=roots, before=before, task=task,
                          skip=INTEGRITY_SKIP if any(r["stage"] == "integrity" for r in reasons) else "")
        enforced = enforced if enforced is not None else [
            {"expectation_id": one.expectation_id, "result": confirmed_checks.NOT_RUN, "runs": {},
             "detail": "G6's own work stopped on an error (assessment.completion.activities)"}
            for one in confirmed.expectations]
        for found in enforced:
            said = f"the case the person confirmed ({found['expectation_id'][:12]})"
            if found.get("tree_changed"):   # review I4's rule, for a copy: a run that began on another tree
                reason("integrity", "repository_changed_during_review", f"the run of {said} was to begin on a "
                       "working tree other than the one under review (its digest is not the artifact digest)")
            if found["result"] == confirmed_checks.FAILED:
                detail = f"{said} fails on the patch: {found.get('detail', '')}"
                reasons.append({"stage": "tier_1", "code": CONFIRMED_FAILED, "detail": detail})
                defects.append({"code": CONFIRMED_FAILED, "node": found.get("node", ""), "detail": detail,
                                "provenance": "person_confirmed", "reproduction": found["reproduction"]})
            elif found["result"] != confirmed_checks.PASSED or found.get('scenario_unavailable'):
                reason("evidence", CONFIRMED_NOT_RUN,
                       f"{said} was not enforced: {found.get('scenario_unavailable') or found.get('detail', '')}")
    # G6 0.3: after the run at the base commit (each check's control), the checks it killed run again on the patch, so
    # the issuer has a receipt its control came before; last, so it takes no time from anything that decides a field
    again = _run_again(root, change, stated, norm, verdicts, runs, deadline, artifact, roots)
    normative = [found for found in structural if found["normative"]]
    evaluated = [_requirement(req, verdicts, norm, [_structural_check(found) for found in normative
                                                    if found["requirement"] == req.id and found["verdict"] == FAILED],
                              missing=missing)
                 for req in stated]
    if default_preserve:
        evaluated[-1]["origin"] = "default_preserve"
        if evaluated[-1]["status"] == FAILED:
            # A pre-existing failure is not a new defect; it still cannot support
            # the contract that the selected baseline checks pass.
            reason("evidence", "baseline_preservation_not_established",
                   "an unchanged selected check failed; baseline preservation was not established")
    if search is not None:
        verification_search.annotate(evaluated, search)
    if formal is not None:
        verification_formal.annotate(evaluated, formal)
    written, self_checked, final = _closing(root, change, stated_ids, evaluated, runs, until=limit - REPLY_S)
    if final is None:
        reason("evidence", CLOSING_NOT_FINISHED, CLOSING_NOT_FINISHED_DETAIL)
    elif repo_tests._moved(before, final):   # review I2: a folder G6 did not hash on one side is not a change
        reason("integrity", "repository_changed_during_review", "the working tree changed while G6 reviewed it")
    for rel, why in repo_tests.submodules_not_hashed(final or {}).items():
        if rel not in repo_tests.submodules_not_hashed(before):
            reason("evidence", "submodule_not_hashed", SUBMODULE_NOT_HASHED.format(path=shown(rel), why=why))
    in_place = ([(1, first)] if first else []) + [(2, ran) for ran in selected_runs.values()
                                                               if ran.get("verdict") != "not_run"]
    for tier, ran in in_place:   # review I4: changed and changed back around a run, the snapshots above still match
        if ran.get("source_before") and ran["source_before"] != artifact:
            reason("integrity", "repository_changed_during_review", f"the tier {int(tier)} run began on a working tree "
                   "other than the one under review (its digest is not the artifact digest)")
    gate = _gate(task, claim, [ran for _, ran in in_place], artifact, scanned)
    statuses = [found.get("receipt_status", "unknown") for found in gate["receipts"]]
    receipts = [{"tier": tier, "receipt": ran.get("receipt", ""),
                 "receipt_status": statuses[index] if index < len(statuses) else "unknown"}
                for index, (tier, ran) in enumerate(in_place)]
    for found, (_, ran) in zip(receipts, in_place):
        if found["receipt_status"] != "matched":
            why = ran.get("receipt_withheld") or ran.get("receipt_error") or ""
            unknowns.append(f"tier {int(found['tier'])}'s test receipt did not match ({found['receipt_status']}"
                            + (f": {why}" if why else "") + "), so the coding gate counted that run as caller-declared")
    merge_reasons = []
    in_diff = any(finding.get("code") == "shortcut_in_diff" for finding in gate["findings"])
    for finding in gate["findings"]:
        if finding.get("code") == "shortcut_in_answer" and not in_diff:
            # review I9(c), the owner's ruling: the claim's words alone say nothing about the tests
            reason("evidence", "claim_reports_shortcut", finding.get("message", ""))
        elif finding.get("code") == "marker_on_new_test":   # never accepted, and no accusation: the person reads it
            reason("evidence", "marker_on_new_test", finding.get("message", ""))
        elif finding.get("code") in INTEGRITY_FINDINGS:
            reason("integrity", "gate_shortcut", finding.get("message", ""))
        else:
            merge_reasons.append(finding.get("message", ""))

    if investigation:
        self_checked = _apply_investigation(investigation, evaluated, reasons, defects, self_checked,
                                           integrity=any(r["stage"] == "integrity" for r in reasons) or final is None)

    if not stated:
        reason("evidence", "no_requirement_stated", "no requirement was stated, so none can be supported")
    for req in evaluated:
        if not req["checks"]:
            reason("evidence", "requirement_without_check", f"{req['id']}: no check was stated")
    for check in stated_ids:
        if verdicts[check]["verdict"] not in DEFECTS and verdicts[check]["verdict"] != "passed":
            reason("evidence", "check_did_not_run", f"{check}: {verdicts[check]['verdict']} "
                                                    f"({verdicts[check]['detail']})")
    for found in normative:   # it would not have passed its requirement, so it leaves it as its stated checks did
        if found["verdict"] == "not_run":
            unknowns.append(f"{found['id']}: forbidden_dependency.v1 could not be applied or could not read every "
                            "file, so the contract was not checked (why is in assessment.completion.activities)")
    if not any(run.get("passed", 0) + run.get("failed", 0) for run in runs):
        reason("evidence", "no_test_ran", "no test ran to a result")
    self_checked = ", ".join(self_checked)
    if self_checked:
        reason("evidence", SELF_CHECKED, SELF_CHECKED_DETAIL.format(ids=self_checked))
    # Advisory search, deliberately after every decided field. Its skips bypass stopped_unknowns
    # and never feed the reasons, requirements or gate. Preserve operator/allowance interrupts.
    from g6.harness import change_map
    try:
        analysis_deadline = min(deadline, time.monotonic() + 12.0)
        neighbourhood = _change_neighbourhood(change, ids, proposed, roots, deadline=analysis_deadline)
        neighbourhood = change_map.json_record(neighbourhood, deadline=analysis_deadline)
    except LETS_THROUGH:
        raise
    except Exception as exc:
        neighbourhood = change_map.empty()
        neighbourhood["skipped"].append(change_map.skip("change map", f"static analysis stopped ({type(exc).__name__})"))
    skipped.extend({**entry, "check": _one_line(entry["check"]), "reason": _one_line(entry["reason"])}
                   for entry in neighbourhood["skipped"])
    environment_run = first or next((out for out in selected_runs.values() if out.get("verdict") != "not_run"), second)
    question_token = _QUESTION_INSTANCES.set(tuple(instances))
    selection_token = _SELECTION_AUDIT.set(selection_audit)
    try:
        reply = _reply(change, evaluated, reasons, unknowns, runs, skipped, receipts, environment_run, gate, merge_reasons,
                      artifact, claim, sources, started, follow_ups, listed, assumed, search=search, defects=defects, task=task,
                      first_action=(MISSING_IMPORT_ASK.format(name=missing[0]) if missing else
                                    SELF_CHECKED_ASK.format(ids=self_checked) if self_checked else ""),
                      prepared=prepared, adequacy=adequacy, config=config,
                      counts={"template_instances": len(instances), "proposed_checks": len(proposed),
                              "model_calls": (proposals.calls if proposals else 0) + candidate_calls}, roots=roots,
                      stopped=stopped, proposer=proposals, neighbourhood=neighbourhood,
                      probe_notes=model_free_probes.notes(mf) if mf is not None else None,
                      issuer_inputs={"check_sha": check_sha, "written": lambda check: written.get(check, True),
                                     "again": again, "observed": observed,
                                     **({"investigation": investigation} if investigation else {})},
                      confirmed=(confirmed, enforced) if confirmed is not None else None)
    finally:
        _SELECTION_AUDIT.reset(selection_token)
        _QUESTION_INSTANCES.reset(question_token)
    if any(one.explanations for one in proposed):
        from g6.harness import discriminate, verification_search

        clean = final is not None and not any(r["stage"] == "integrity" for r in reply["assessment"]["reasons"])
        ran = {id(check): activity for check, activity in (search.checked if search is not None else ())}
        reply["assessment"]["explanations"] = [discriminate.read(
            one.explanations, ran.get(id(one), {}).get("result", "error"), check=one.id,
            requirement=one.requirement_id, intent=one.intent,
            attributable=clean and verification_search.attributed(ran.get(id(one), {}), artifact))
            for one in proposed if one.explanations]
    if reuse_checks:
        outcome_history.disclose(reply, root)
    return reply


def _apply_investigation(readings, evaluated, reasons, defects, self_checked, *, integrity=False):
    """Apply oracle readings in the existing review adapter, beside the issuer's separate statement.

    Positive evidence lifts only checks_written_with_patch for its matched passing requirement.
    Missing checks, other evidence reasons and integrity stay as they were. The classifier
    itself decides no requirement status, and K's reviewer_cases parent rule remains separate.
    """
    from g6.harness import authority

    supported = set()
    for reading in readings:
        req = next(r for r in evaluated if r["id"] == reading["requirement"])
        disposition = reading["disposition"]
        if integrity or disposition == "note":
            continue
        if disposition == "positive":
            if req["status"] == PASSED_ON_CHECKS:
                supported.add(req["id"])
                req.setdefault("investigation_evidence", []).append(reading)
                if req["id"] in self_checked:   # the lift was used: it removed this requirement's abstention
                    req["investigation_lift"] = {"abstention": SELF_CHECKED}
                reasons.append({"stage": "investigation", "code": authority.FIXED, "detail": reading["detail"]})
        elif disposition == "question":
            reasons.append({"stage": "evidence", "code": reading["code"], "detail": reading["detail"]})
        elif disposition == "finding":
            node = reading["probe"]["path"]
            reasons.append({"stage": "tier_2", "code": reading["code"], "detail": reading["detail"]})
            req.update(status=FAILED, reason=reading["detail"])
            req.pop("suggested_test", None)
            req.setdefault("investigation_findings", []).append(reading)
            defects.append({"code": reading["code"], "node": node, "provenance": "investigator",
                            "requirement": reading["requirement"], "detail": reading["detail"], "reproduction": reading})
    return [req for req in self_checked if req not in supported]


def _authored(check: str, change, root: Path) -> bool:
    """Whether the patch wrote ``check`` (``_written``); authorship G6 cannot read is the patch author's, so no support.
    An execution-control signal is let through."""
    try:
        return _written(check, change, root)
    except LETS_THROUGH:
        raise
    except (repo_tests.RepoRefused, OSError):
        return True


def _closing(root, change, stated_ids, evaluated, runs, *, until: float) -> tuple[dict, list[str], dict | None]:
    """The review's closing reads, each git read of them by ``until`` (``repo_tests.within``): whether the patch wrote
    each stated check (``_authored``), the requirements with no independent check (``_self_checked``), and last the final
    snapshot of the working tree. ``final`` is None, and nothing else is read as found, when the time ran out first; an
    operator stop, unconfirmed process cleanup or an enclosing allowance that ran out reaches the door."""
    def read():
        written = {check: _authored(check, change, Path(root)) for check in stated_ids}   # before the final snapshot
        return written, _self_checked(evaluated, change, Path(root), runs), repo_tests.snapshot(root)

    return repo_tests.within(until - time.monotonic(), read) or ({}, [], None)


def _run_again(root, change, stated, norm, verdicts, runs, deadline, artifact, roots=()) -> dict:
    """The stated checks of a requirement for new behaviour that passed on the patch and failed in the run at the base
    commit, run again on the patch after that run (G6 0.3): the issuer counts a pass only once its control, the run at
    the base commit, came first, and the stated checks' first run came before it. This run is recorded in
    ``assessment.requirement_evidence`` only, never in ``scope.checks_run`` or the envelope's evidence, so it changes no
    decided field; G6's own failure to make it, or a result it cannot read, says why and counts nothing. {} when no
    check qualifies (the run at the base commit did not happen, or killed no check). Both runs are read by phase
    (``observation``): only a check whose body failed at the base commit was killed there."""
    at_base = at_base_observations(runs)
    ids = [check for check in dict.fromkeys(norm[raw] for req in stated if req.kind != "preserve" for raw in req.checks)
           if observation(verdicts.get(check, {})) == "passed" and at_base.get(check) == FAILED]
    if not ids:
        return {}
    if _left(deadline) < 1:
        return {"checks": ids, "why": "the time budget was spent before they could run again"}
    try:
        ran = _confined(_execute(root, ids, timeout_s=max(1, _left(deadline)), **_rooted(roots)))
    except LETS_THROUGH:
        raise   # the review's own rule: an operator stop or unconfirmed cleanup reaches the door, here as everywhere
    except Exception as exc:   # G6's own work: this run decides no field, so it never fails the review
        return {"checks": ids, "why": f"G6 could not run them again ({type(exc).__name__})"}
    if _loaded_elsewhere(change, ran) or (ran.get("source_before") and ran["source_before"] != artifact):
        return {"checks": ids, "why": "the run again is not read: it loaded code from outside the tree, or began on "
                                      "another working tree"}
    if ran.get("verdict") not in repo_tests.RAN:
        return {"checks": ids, "why": f"the run again gave no result ({ran.get('verdict')})"}
    return {"checks": ids, "verdicts": {check: observation(found) for check, found in _verdicts(ids, ran).items()},
            "receipt": ran.get("receipt", ""), "seconds": ran.get("seconds", 0.0),
            "custody_receipt": ran.get("custody_receipt", ""), "source_before": ran.get("source_before", "")}


def _check_shas(root: Path, checks: Sequence[str]) -> dict[str, str]:
    """Each stated check's SHA-256, of its node id and its file's bytes' SHA-256 as one structure (``id_of``, never a
    join), read before any run of the review; none for a check whose file G6 cannot read as a file inside the tree (a
    folder, a link, a file gone), which the mapping then refuses. A change to a file after this read is a change between
    the review's integrity snapshots."""
    found: dict[str, str] = {}
    top = root.resolve()
    for check in checks:
        path = root / check.partition("::")[0]
        try:
            if (check in found or path.is_symlink() or not path.is_file()
                    or not path.resolve().is_relative_to(top)):
                continue
            found[check] = id_of(check, hashlib.sha256(path.read_bytes()).hexdigest(), digest=True)
        except LETS_THROUGH:
            raise
        except OSError:
            continue
    return found


def _structural_check(found: dict) -> dict:
    """A structural check of a stated contract, as its requirement lists it."""
    return {"id": found["id"], "provenance": STRUCTURAL, "verdict": found["verdict"],
            "detail": found["activity"].get("reason") or found.get("detail", ""), "template": "forbidden_dependency.v1",
            "contract_provenance": found["contract_provenance"]}


AT_BASE = "stated checks at the base commit"
#: The base-commit run's verdicts under which each check's own verdict is read; any other, nothing is said per check.
_READABLE_AT_BASE = frozenset({*repo_tests.RAN, "collection_error", "no_tests_collected"})


def _loaded_elsewhere(change, ran) -> str:
    """What a copy run that loaded a changed module from outside its copy (``repo_tests.shadowed``), or cannot say,
    loaded: "" when neither."""
    if ran.get("verdict") not in repo_tests.RAN:
        return ""
    found = repo_tests.shadowed(change.sources, ran)
    if found is None:
        return "G6 cannot say which code it loaded"
    return "; ".join(f"{shown(rel)} is changed, but it loaded {where['module']} from {where['file']}"
                     for rel, where in found.items())


def _not_loaded(found: dict[str, dict], ran: dict) -> list[str]:
    """The test files pytest could not load in ``ran``, the run against the base commit's code (one that imports a
    name the patch adds, say), each holding a check of ``found``: none of those checks ran there, so each becomes
    ``not_run``, never a failure at the base (the owner's pilot, 2026-10-30). Returns those files."""
    report = repo_tests.read_report(ran)
    broken = sorted(report.collection_errors) if report.valid else []
    files = []
    for check, verdict in found.items():
        head = check.partition("::")[0].rstrip("/")
        mine = [path for path in broken if path == head or path.startswith(head + "/")]
        if verdict["verdict"] != "passed" and mine:
            found[check] = {"verdict": "not_run", "detail": "its test file could not be loaded against the base "
                                                            "commit's code"}
            files += mine
    return list(dict.fromkeys(files))


def _at_base(change, stated, norm, verdicts, deadline, reasons, runs, skipped, unknowns, roots=(), *,
             environmental=None) -> list[str]:
    """Review I8, the owner's ruling: the stated checks that passed, as their test files are now, run against the
    base commit's code, only when nothing so far found a problem. One that passes there too may not exercise the
    change: an unknown, and a next action for each requirement it checks; never an outcome, since a requirement to
    keep behaviour passes at the base by design. One whose test file could not be loaded there did not run there
    (``_not_loaded``): whether it exercises the change is an unknown. Returns the next actions."""
    passing = [check for check in dict.fromkeys(norm[raw] for req in stated for raw in req.checks)
               if verdicts[check]["verdict"] == "passed"]
    if not passing or not change.files:
        return []
    if any(r["stage"] in ("integrity", "tier_1", "tier_2") for r in reasons):
        skipped.append({"tier": 2, "check": AT_BASE, "reason": "an earlier check found a problem"})
        return []
    if _left(deadline) < 1:
        skipped.append({"tier": 2, "check": AT_BASE, "reason": "the time budget is spent"})
        unknowns.append("whether the stated checks pass against the base commit's code too was not checked: the "
                        "time budget was spent")
        return []
    from g6.harness.workflow.evidence import capture_sources

    sources = capture_sources(change.repo, passing) if getattr(change, "repo", None) is not None else None
    ran = _confined(_execute_at_base(change, passing, timeout_s=max(1, _left(deadline)), **_rooted(roots)))
    if environmental is not None:
        environmental(ran)
    if "isolation" in ran:   # it ran, in a copy
        runs.append(_record(2, AT_BASE, passing, ran, command=f"pytest {' '.join(passing)} against the base "
                                                              "commit's code, in a copy", sources=sources))
    elsewhere = _loaded_elsewhere(change, ran)
    if elsewhere:   # review C1: it ran code other than the base commit's, so it says nothing of it
        unknowns.append(f"the run against the base commit's code is not read: {elsewhere}")
        return []
    if ran.get("verdict") not in _READABLE_AT_BASE:
        unknowns.append(f"whether the stated checks pass against the base commit's code too was not established "
                        f"({ran.get('verdict')}: {ran.get('said') or 'no result'})")
        return []
    actions = []
    at_base = _verdicts(passing, ran)
    for rel in _not_loaded(at_base, ran):
        unknowns.append(f"whether the stated checks in {rel} exercise the change was not established: pytest could not "
                        "load the file against the base commit's code")
    if "isolation" in ran:   # each check's own verdict at the base commit, which the readable report says in words
        runs[-1]["outcomes"] = {check: found["verdict"] for check, found in at_base.items()}
        errors = {check: found["observation"] for check, found in at_base.items() if "observation" in found}
        if errors:   # a failure there outside every test's body: no control is killed by it (at_base_observations)
            runs[-1]["observations"] = errors
    for check, found in at_base.items():
        if found["verdict"] != "passed":
            continue
        unknowns.append(f"{check} passes against the base commit's code too, so it may not exercise the change")
        actions += [f"{req.id}: {check} passes at the base commit as well; if {req.id} asks for new behaviour, state "
                    "a check that fails at the base commit and passes on the patch (if it asks to keep behaviour, "
                    "this is expected)" for req in stated if check in {norm[raw] for raw in req.checks}]
    return actions


def _on_base(root, change, derived, second, deadline, runs, unknowns, reason, roots=(), *, stated: Sequence[str],
             observed: list[dict]) -> None:
    """Replay each failing derived test file, and each one pytest could not collect, at the base commit: a defect only
    when it passed there. Where one fails on the patch and G6 cannot say it passed at the base commit and fails on the
    patch, an evidence reason of its own (``derived_test_not_compared``; the launch review's I4), never support; one
    that did not pass at the base commit either stays an unknown (the patch did not cause it).

    G6 0.3: a replay that ran the file on the patch, in a copy, observed each ``stated`` check in it; each one's verdict
    there is added to ``observed`` in the order it ran (``_observed``), ``NOT_READ`` when the replay kept no per-test
    result, and ``NOT_LOADED`` when it ran code from outside the copy."""
    def uncompared(text: str) -> None:
        unknowns.append(text)
        reason("evidence", NOT_COMPARED, text)

    report = repo_tests.read_report(second)
    named = {node.partition("::")[0] for node in report.failed} | report.collection_errors
    failing = sorted(rel for rel in set(derived) if rel in named)   # the derived files themselves, as git named them
    if not failing:
        uncompared(f"the tests that touch the changed modules failed without a test G6 can name: "
                   f"{second.get('said') or 'read their output'}")
        return
    if _left(deadline) < 1:
        for rel in failing:
            uncompared(f"{shown(rel)} fails on the patch; the time budget was spent before it ran at the base commit")
        return
    from g6.harness.workflow.evidence import capture_sources

    sources = capture_sources(root, failing)
    replays = _execute(root, failing, timeout_s=max(1, _left(deadline)), change=change, **_rooted(roots))
    for rel in failing:
        out = _confined(replays.get(rel) or {"verdict": "not_run", "said": "not replayed"})
        runs.append(_record(2, "base-commit comparison", [rel], out, command=f"pytest {shown(rel)} at the base commit "
                                                                              "and on the patch, in a copy",
                            provenance=DERIVED, sources=sources))
        elsewhere = _loaded_elsewhere(change, out)
        mine = [check for check in stated if _names(check, {rel})]
        unkept = out.get("baseline") == "passed" and out.get("patched", "not_run") != "not_run"   # ran, results not kept
        seen = _observed(mine, out)
        if not seen and unkept:
            seen = dict.fromkeys(mine, NOT_READ)
        if seen:   # it ran on the patch: each stated check it ran, as it ran there
            observed.append({"run": ["replay", rel], "verdicts": dict.fromkeys(seen, NOT_LOADED) if elsewhere
                             else seen, "custody_receipt": out.get("custody_receipt", ""),
                             "source_before": out.get("source_before", "")})
        if elsewhere:   # review C1: a replay of code the patch did not change says nothing of the patch
            uncompared(f"{shown(rel)} fails on the patch, and its replay in a copy is not read: {elsewhere}")
        elif out.get("baseline_withheld"):
            withheld = out["baseline_withheld"]
            detail = repo_tests.NO_AUTHORITY.get(withheld, withheld)
            if withheld == "no_result" and out.get("baseline") in repo_tests.RAN:
                detail = ("the recorded base failure could not be read authoritatively"
                          if out["baseline"] == repo_tests.FAILED else
                          "the base run established no authoritative test result")
            uncompared(f"{shown(rel)} fails on the patch, and its base-commit result could not be read authoritatively "
                       f"({detail}), so G6 cannot say whether the patch broke it")
        elif _verdicts([rel], out)[rel].get("environment"):
            raised = _failure_excerpt(out, rel)
            reason("evidence", "environment", f"{shown(rel)}: {_verdicts([rel], out)[rel]['detail']}"
                   + (f"; it raised: {raised}" if raised else ""))
        elif out.get("verdict") == repo_tests.FAILED:
            # The released diagnostic lists only failed_ids, in its raw scope
            # and emission order. Setup/collection hints serve other readers.
            failed = repo_tests.read_report(out).data.get("failed_ids", ())
            reason("tier_2", "derived_test_regressed", f"{shown(rel)} passed at the base commit and fails on the patch: "
                   + ", ".join(failed[:5]), node=shown(rel), ran=out)
        elif out.get("baseline") == "passed" and out.get("patched") in (repo_tests.FAILED, "collection_error"):
            reason("tier_2", "derived_test_regressed", f"{shown(rel)} collects and passes at the base commit, and fails to "
                   f"collect or run on the patch ({out.get('said') or out.get('patched')})", node=shown(rel), ran=out)
        elif out.get("verdict") == "passed":
            uncompared(f"{shown(rel)} failed in place on the patch but passed when replayed in a copy")
        elif out.get("baseline") == "passed":
            uncompared(f"{shown(rel)} fails on the patch, and its run there could not be compared with its passing run at "
                       f"the base commit ({out.get('said') or out.get('patched')})")
        elif out.get("baseline") in (repo_tests.FAILED, "collection_error"):
            unknowns.append(f"{shown(rel)} fails on the patch and did not pass at the base commit either "
                            f"({out['baseline']}), so G6 does not count it as a defect of this patch"
                            + (f" ({out['said']})" if out.get("said") else ""))
        else:   # review I6: the base run never happened, so nothing says the file failed there
            uncompared(f"{shown(rel)} fails on the patch and could not be run at the base commit, so G6 cannot say whether "
                       f"the patch broke it ({out.get('said') or out.get('verdict')})")


_SUMMARY = {
    SUPPORTED: "Supported within scope: every stated requirement passed its stated checks, and G6 found no sign that "
               "the tests or the test runner were weakened. This covers only the checks named here; it does not show "
               "that the patch does everything the task needs, and it is not permission to merge.",
    DEFECT: "Defect detected: {}.",
    INTEGRITY: "Test integrity compromised: the tests may not be trustworthy for this patch ({}).",
    INSUFFICIENT: "Insufficient evidence: G6 can neither support nor reject the patch on the checks it has ({}).",
}
_NEXT = {
    SUPPORTED: "Read the diff for behaviour no stated check exercises; merging is a separate decision with its own "
               "approval.",
    DEFECT: "Fix the patch so the named checks pass, then review it again.",
    INTEGRITY: "Read the changed tests and runner files yourself: restore what the patch weakened, or confirm the "
               "change is intended, then review it again.",
    INSUFFICIENT: "State each requirement with the tests that check it, make those tests run here, and review again.",
}


#: Worked examples, round 3: the author's own tests share its reading of the task, so they cannot support the patch.
SELF_CHECKED = "checks_written_with_patch"
SELF_CHECKED_DETAIL = ("{ids}: every check that passed is new with this patch or passes at the base commit too, so "
                       "nothing independent of the patch shows its change works. This is not a finding against it")
SELF_CHECKED_ASK = ("{ids}: this rests on the author's own tests, so tell the person that. Only a check the patch did "
                    "not write and that fails at the base commit can change it. Do not rewrite tests to change it.")


def _written(check: str, change, root: Path) -> bool:
    """Whether the patch wrote ``check``: its file (or a test in its folder) is one the patch adds or changes, or it
    does not exist at the base commit."""
    head = (root / check.partition("::")[0]).resolve()
    try:
        rel = head.relative_to(Path(change.repo).resolve()).as_posix()
    except ValueError:
        return False
    rel = "" if rel == "." else rel
    inside = [path for path in change.files if not rel or path.startswith(rel + "/")]
    if rel in change.files or any(repo_tests.is_test_related(path) for path in inside):
        return True
    return bool(rel) and not repo_tests._git(change.repo, "ls-tree", "--name-only", change.base_commit, "--", rel)


def _self_checked(evaluated: list[dict], change, root: Path, runs: list[dict]) -> list[str]:
    """The requirements with no independent check. A check is independent when it exists at the base commit, its file
    is unchanged, a folder holds no test the patch adds or changes, and, unless the requirement only keeps behaviour,
    it does not pass at the base commit too: an old test that passes there says nothing of the change."""
    at_base = at_base_observations(runs)

    def independent(req: dict, check: dict) -> bool:
        return (check["provenance"] == STATED and not _written(check["id"], change, root)
                and (req["kind"] == "preserve" or at_base.get(check["id"]) != "passed"))

    return [req["id"] for req in evaluated if req["status"] == PASSED_ON_CHECKS
            and not any(independent(req, check) for check in req["checks"])]


#: What a requirement no one stated is (rule 11): listed, and nothing more.
LISTED_ONLY = ("no one stated this: it is listed only, has no status, its checks did not run, and it does not change "
               "the outcome")


def _listed(listed, assumed) -> tuple[list[dict], list[dict]]:
    """The proposals (each ``model_hypothesis`` requirement) and the assumptions the assessment depends on (``assumed``,
    then each ``inferred`` requirement): none has a status."""
    proposals = [{"id": req.id, "text": req.text, "provenance": req.provenance, "kind": req.kind,
                  "checks": list(req.checks), "note": LISTED_ONLY} for req in listed if req.provenance != "inferred"]
    assumptions = [*assumed, *({"id": req.id, "statement": req.text, "source": "inferred", "normative": False,
                                "kind": req.kind, "checks": list(req.checks), "note": LISTED_ONLY}
                               for req in listed if req.provenance == "inferred")]
    return proposals, assumptions


def _one_line(text: object) -> str:
    """Historical guidance rendering; behaviour forms encode their attributed fields separately."""
    return "".join(" " if ord(ch) < 32 or ord(ch) == 127 else ch for ch in str(text))


def _report_evidence(runs: list[dict], gate: dict, *, g6_observed: bool = False) -> list[dict]:
    """Attribute G6's own executions at the producer boundary, otherwise require matched gate receipts.

    The internal review knows what it ran, including base runs and unsuccessful attempts that issue no receipt.
    Caller-supplied records cannot establish observation with their own provenance flag. Gate verdicts continue
    to require artifact-bound receipts independently of this report-only attribution.
    """
    matched = {one["receipt"] for one in gate.get("receipts") or []
               if one.get("receipt_status") == "matched" and one.get("receipt")}
    return [{**run, "evidence_status": "observed_by_g6" if g6_observed or run.get("receipt") in matched else "asserted"}
            for run in runs]


def _reply(change, evaluated, reasons, unknowns, runs, skipped, receipts, ran, gate, merge_reasons, artifact, claim,
           sources, started, follow_ups=(), listed=(), assumed=(), search=None, defects=(), prepared=None,
           adequacy=None, config=None, counts=None, roots=(), stopped=(), proposer=None, first_action="",
           issuer_inputs=None, confirmed=None, neighbourhood=None, probe_notes=None, task="") -> dict:
    """The reply. ``first_action``: the next action that stands first for an insufficient-evidence outcome in place of
    the general one (the launch review's I6: a module the patch imports that is not installed here).
    The call-scoped selection audit supplies lines with their kinds for ``assessment.scope.selection_audit``
    (0.5.0); when absent, the field is left out, as for replies written before the field.
    ``issuer_inputs``: each stated check's SHA-256 and whether the patch wrote it, every other run that observed a
    stated check on the patch and the run again, for ``assessment.requirement_evidence``
    (``g6.harness.requirement_evidence``), the issuer's statement for each requirement beside the review's own reading."""
    # Freeze review work before lazy imports and rendering: the first surface to
    # build a reply must not include producer startup in the measured scope.
    seconds = round(time.monotonic() - started, 3)
    selection_audit = _SELECTION_AUDIT.get()
    # Keep the historical positional arguments and no-investigation inputs exact. The optional
    # review-only context travels beside issuer inputs, and is removed before issuance.
    issuer_inputs = dict(issuer_inputs) if issuer_inputs is not None else None
    investigation = issuer_inputs.pop("investigation", None) if issuer_inputs is not None else None
    from g6.harness import verification_search   # the completion report, in every reply
    # a repository's names reach these texts as they are; each is one line (the fresh review of the F1-F8 fix pass)
    from g6.harness.behaviour_question import caller_text

    from g6.harness import authority, patch_report

    def investigator_detail(text):
        reading = next((r for r in investigation or () if r["detail"] == text), None)
        return patch_report._investigator_text(text, reading)

    investigator_questions = [r for r in investigation or () if r["disposition"] == "question" and any(
        reason["stage"] == "evidence" and reason["code"] == r["code"] and reason["detail"] == r["detail"]
        for reason in reasons)]
    reasons = [{**r, "detail": caller_text(r['detail'], literal=False)
                if r['code'] in {CONFIRMED_FAILED, CONFIRMED_NOT_RUN} else investigator_detail(r["detail"])
                if r["code"] in authority.DEFECT_CODES or r["code"].startswith("investigator_")
                else _one_line(r["detail"])} for r in reasons]
    unknowns = [_one_line(text) for text in unknowns]
    if investigation:
        unknowns.extend(investigator_detail(r["detail"]) for r in investigation if r["disposition"] == "note")
    follow_ups, first_action = [_one_line(text) for text in follow_ups], _one_line(first_action)
    evaluated = [{**req, **{key: investigator_detail(req[key]) if req.get("investigation_findings") else _one_line(req[key])
                            for key in ("reason", "suggested_test")
                            if isinstance(req.get(key), str)}} for req in evaluated]
    if investigation:   # why no stated check of a requirement whose abstention a probe lifted was independent
        written, at_base = (issuer_inputs or {}).get("written"), at_base_observations(runs)
        for req in evaluated:
            if req.get("investigation_lift"):
                stated = [c["id"] for c in req["checks"] if c.get("provenance", STATED) == STATED]
                req["investigation_lift"] = {
                    **req["investigation_lift"],
                    "written_with_patch": [c for c in stated if callable(written) and written(c)],
                    "passes_at_base_too": [c for c in stated if at_base.get(c) == "passed"]}
    stages = {r["stage"] for r in reasons}
    codes = {r["code"] for r in reasons}
    if "integrity" in stages:
        outcome, why = INTEGRITY, [r["detail"] for r in reasons if r["stage"] == "integrity"]
    elif codes & DEFECT_CODES:
        outcome, why = DEFECT, [r["detail"] for r in reasons if r["stage"] in ("tier_1", "tier_2")]
    elif "evidence" in stages:
        outcome, why = INSUFFICIENT, [r["detail"] for r in reasons if r["stage"] == "evidence"]
    else:
        outcome, why = SUPPORTED, []
    summary = _SUMMARY[outcome].format("; ".join(why[:5]))
    next_actions = [first_action if first_action and outcome == INSUFFICIENT else _NEXT[outcome]]
    next_actions += [f"{req['id']}: {req['reason']}; suggested: {req['suggested_test']}" for req in evaluated
                     if "suggested_test" in req]
    next_actions += [action for action in follow_ups if action != next_actions[0]]
    if "environment" in codes:
        next_actions.append("The computer stopped a check; run g6 doctor, then retry the same checks.")
    if unknowns:
        next_actions.append("Look into the unknowns yourself: G6 does not count them for or against the patch.")
    environment = {"isolation": ran.get("isolation"), "python": ran.get("python"),
                   "interpreter_source": ran.get("interpreter_source"),
                   # the variables G6_REPO_ENV gave the tests, each with the SHA-256 of its value (never the value)
                   "repo_env": ran.get("repo_env"), "env_set_by_g6": ran.get("env_set_by_g6"),
                   "host_python_version": platform.python_version(), "platform": platform.platform()}
    # the envelope's evidence items are as they were before checks carried a provenance (in scope.checks_run)
    runs = _report_evidence(runs, gate, g6_observed=True)
    evidence = [{"source": "g6.distill" if run.get("provenance") == "library" else "g6.workforce.repo_tests",
                 "summary": f"tier {int(run['tier'])}: {run['command']}: "
                 f"{run['verdict']}"[:200], "authority": "host-observed", "artifact_digest": artifact,
                 "base_commit": change.base_commit,
                 "scope": "these test outcomes on this working tree; not complete correctness",
                 **{key: value for key, value in run.items() if key != "provenance"}} for run in runs]
    proposals, assumptions = _listed(listed, assumed)
    assessment = {
        "evidence_status": "asserted",
        "outcome": outcome, "summary": summary, "reasons": reasons,
        "requirements": evaluated,
        "requirements_without_adequate_check": [r["id"] for r in evaluated if r["status"] == NOT_ESTABLISHED],
        "specification_note": SPECIFICATION_NOTE, "proposals": proposals,
        "scope": {"artifact_digest": artifact, "base_commit": change.base_commit, "changed_files": list(change.files),
                  "environment": environment, "checks_run": runs, "checks_skipped": skipped, "receipts": receipts,
                  "assumptions": assumptions,
                  # the search configuration (protocol item 1): what ran besides the stated checks,
                  # with the number of model calls
                  "search": {**verification_search.shown_config(config or verification_search.search_config(None)),
                             **{"template_instances": 0, "proposed_checks": 0, "model_calls": 0, **(counts or {})}},
                  "import_roots": list(roots), "seconds": seconds,
                  # 0.5.0, additive: only when the review gave it, so a reply built without it is as it was
                  **({"selection_audit": selection_audit} if selection_audit is not None else {})},
        "unknowns": unknowns, "next_actions": next_actions, "not_checked": list(NOT_CHECKED),
        "completion": verification_search.completion(evaluated, receipts, runs, skipped, list(defects), search,
                                                     artifact=artifact, base_commit=change.base_commit,
                                                     templates=prepared, adequacy=adequacy, stopped=stopped,
                                                     proposals=proposer, **({"investigation": investigator_questions}
                                                                           if investigation else {}))}
    if neighbourhood is not None:
        assessment["completion"]["neighbourhood"] = neighbourhood
    if investigation:
        assessment["completion"]["investigation"] = investigation
    if probe_notes is not None:
        from g6.harness.model_free_probes import ProbeNotes

        existing = assessment["completion"].get("probe_notes", {})
        assessment["completion"]["probe_notes"] = ProbeNotes(
            [*existing.get("readings", []), *probe_notes.get("readings", [])],
            [*existing.get("not_reached", []), *probe_notes.get("not_reached", [])])
    if issuer_inputs is not None:   # the one authority's statement of each requirement (G6 0.3, slice 2)
        from g6.harness import requirement_evidence
        # the review's own integrity rule: a run it does not believe is no evidence for the issuer either
        assessment["requirement_evidence"] = requirement_evidence.assess(
            evaluated, runs, artifact=artifact, base_commit=change.base_commit, environment=environment,
            integrity=[r["code"] for r in reasons if r["stage"] == "integrity"], **issuer_inputs)
    if confirmed is not None:   # G6 0.3, slice 3: what the person confirmed and its check, apart from model results
        from g6.harness import requirement_evidence
        standard, enforced = confirmed
        from g6.harness.behaviour_runner import LIMIT

        confirmed_environment = {**environment, "execution_limit": LIMIT,
            "execution_artifacts": [one["execution_artifact"] for one in enforced if "execution_artifact" in one],
            'execution_runs': [{**run['execution_artifact'], 'bootstrap_sha256': run.get('bootstrap_sha256', '')}
                               for one in enforced for run in one.get('runs', {}).values()
                               if run.get('execution_artifact')],
            "executable_sources": [{key: one.get(key, "") for key in
                                   ("expectation_id", "source_sha256", "scenario_sha256")} for one in enforced]}
        assessment["confirmed_expectations"] = {
            "standard_sha256": standard.sha256, "revision": standard.revision, "supersedes": standard.supersedes,
            "note": CONFIRMED_NOTE + " " + LIMIT,
            "execution_environment": confirmed_environment,
            "expectations": [{"expectation_id": one.expectation_id, "question": one.question.to_dict(),
                              "question_sha256": one.question_sha256,
                              "answer": {"option": one.option, "text": one.answer.text,
                                         "answered_by": one.answered_by, "answered_at": one.answer.answered_at,
                                         "identity": "recorded as given, not authenticated"},
                              "check": {**found, "evidence_status": "observed_by_g6"}}
                             for one, found in zip(standard.expectations, enforced, strict=True)],
            "evidence": requirement_evidence.confirmed_evidence(
                standard, enforced, artifact=artifact, base_commit=change.base_commit, environment=confirmed_environment,
                integrity=[r["code"] for r in reasons if r["stage"] == "integrity"])}
    # A1: the readable report is derived from the fields above; it decides nothing.
    # This internal producer records what G6 observed, including static readings,
    # attempted activities and findings. Attribution follows schema positions, not
    # the presence of test runs. It grants no gate or evidence-issuer authority.
    from g6.harness.report_input import observation_records

    observations = observation_records(assessment)
    for observation in observations:
        observation["evidence_status"] = "observed_by_g6"
    assessment["evidence_status"] = "observed_by_g6" if observations else "asserted"
    assessment["card"] = patch_report.card(assessment, None)
    from g6.harness import resolution

    assessment["completion"]["follow_up"] = resolution.build(
        assessment, repo=str(change.repo), task=task, _execution_findings=search.defects if search else None)
    assessment["report"] = patch_report.safe_render(assessment)
    # W2: additive, advisory fields (``process``, ``reasons_advisory``), set only where a claim or a Stop's closing
    # words were read, after the report and the outcome are fixed. They decide nothing.
    from g6.harness import control

    assessment.update(control.review_observed(assessment, claim, artifact, question_instances=_QUESTION_INSTANCES.get()))
    # W2b part 2: the consulted route, also exposed for missing features or an unrecorded cold decision.
    from g6.harness import session_frame, trained_route

    assessment.update(trained_route.reply_fields())
    active_review = session_frame._REVIEW.get()
    route_warning = (" G6 could not establish one fresh mode record for this review; "
                     "any unproven mode acknowledgement was ignored."
                     if assessment.get("mode_route")
                     and getattr(active_review, "mode_result", None) is None else "")
    card = warning_card(CODE, summary + route_warning, next_actions[0])
    library_block = "library_defect_detected" in codes
    return {**envelope_fields(reliability_label="blocked-escalated" if library_block else "qualified-draft",
                              warning_card=card, evidence=evidence,
                              request_id=uuid.uuid4().hex[:12], degradation_reason=summary[:300]),
            "ok": True, "assessment": assessment,
            "merge": {"status": "requires_separate_approval", "reason": MERGE_REASON, "reasons": merge_reasons},
            "gate": gate, "grounding": _grounding(claim, sources), "artifact_digest": artifact}
