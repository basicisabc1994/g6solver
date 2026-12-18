# SPDX-License-Identifier: Apache-2.0
"""Verification search for G6's patch review: what the task asks, what it must keep and what it assumes (part 1);
checks the caller proposes, run on the base commit's code and on the patch and classified (part 2); and the completion
report every reply carries (``completion``).

Part 1. ``requirements_from_intent`` maps an intent contract (``g6.intent_engine.schema.IntentContract``) that the caller
passes onto the review's requirements. Its items count as caller-stated:

- the caller's own requirements come first, unchanged (``stated``, of kind ``requirement``);
- each success criterion becomes a ``stated`` requirement, ``intent.success_criteria.<index>``, with no check, so it
  is not established until a check is stated for it (by a caller's requirement with the same text, below);
- each non-goal and each failure criterion becomes a ``stated`` obligation to keep behaviour (kind ``preserve``),
  ``intent.non_goals.<index>`` or ``intent.failure_criteria.<index>``, not established without a check;
- text that is the same as an earlier normative requirement's, up to case, spacing and a closing full stop, is merged
  into that requirement (its ``merged_from`` lists the item), never doubled; nothing is merged into a requirement no one
  stated;
- the success and failure checks are left out, each named in an unknown. The ruling: an intent's ``Check`` is a
  predicate on the text of an answer (contains, absent, a bounded regular expression, a word count). It names no
  repository test, so none is a check of the patch;
- each assumption keeps its source (``explicit``, ``inferred`` or ``fallback``) and goes into the scope as an
  assumption the assessment depends on. An ``explicit`` one is normative. None becomes a requirement or gets a status;
- the other fields that hold items (constraints, declared risks, guardrails, checkpoints, breakpoints, subtasks) are
  not mapped, and each that holds any is named in an unknown.

Ids come from the field and the index, so the same intent gives the same ids on every call. Nothing in part 1 calls a
model, runs a check or reads the task's text (``IntentElicitor`` is not used).

Part 2. ``proposed_checks`` validates the checks a caller proposes, ``{id, requirement_id, intent, file, source,
test}``, at most ``MAX_CHECKS`` in all and ``MAX_SOURCE_BYTES`` of text each; anything else is refused before anything
runs. ``file`` is a relative path whose name is ``test_<name>.py``: never a conftest, a pytest or tox configuration, a
``.pth`` file or an ``__init__.py``, a path with ``..`` or an absolute one, a folder G6's copy leaves out or one that
holds installed code, or a link (``placements``). G6 places each check in a folder of its own, ``g6_check_`` and the
first 12 hexadecimal digits of the SHA-256 of its text, inside the folder ``file`` names (``placement``), never where a
path already exists in the repository. Each check's provenance is ``proposed``: the calling agent is a model, and its
proposals are never taken as independent of the patch's author (VS-D2). Nothing here calls a model.

``search`` runs each check twice, confined with no network, each time in a fresh scratch copy that holds no repository
history (no ``.git``) and only that check overlaid: on the patched tree, then at the base commit's code
(``repo_tests.run_at_base``), even when its run on the patch gives no result (reviewer B's B2). Each run has its own time limit (``RUN_S``) inside the review's deadline; a check is started only
when both its runs could have ``MIN_RUN_S``, and the stage stops at the first that could not and lists the checks it
skipped. A run no operating-system backend confines is refused (``G6_E_ISOLATION_UNAVAILABLE``) before it
starts, whatever the person allowed: never run unconfined. The repository is never written.

``classify`` (plan rule 3), from what each run says (``reading``, which reads each failure from the message the run
recorded in full, ``repo_tests``'s ``failure_messages``, before pytest's output): a run that did not finish in time,
changed its copy, could not be believed, collected or set up, was skipped, or failed on an operating-system error or
one raised from or during one (a refusal a client library wrapped: G6's network refusal, a name that could not be
looked up, an unreachable network; inside the boundary that is what a refused access looks like), read only from G6's
own record of the run (``os_errors``, from the exception objects; never from text the check or the code printed), or
without saying how, is a ``check_error``, counted and never a finding. One that ends in a ``check_error`` on the patch
but runs to a pass or a failure at the base commit gives the reason ``check_error_on_patch`` (stage ``evidence``, so
at most ``insufficient_evidence``): the patch could make a check error on purpose (reviewer B's B2). A check whose own file could not be collected (an import the patch broke) has failed, as tier 2
reads a test file, and its run at the base commit decides. Otherwise:

- ``preserve``: passes at the base commit and fails on the patch, ``counterexample``; fails on both,
  ``fails_on_base_too`` (nobody is accused); passes on the patch, ``not_refuted``;
- ``change``: fails on the patch, ``unconfirmed_failure`` (the incomplete fix a filter at the base would hide),
  whatever the base gives (a new function cannot even be imported there), unless its file could not be collected for a
  reason outside the repository's own code, a ``check_error``; passes on both, ``not_refuted``, noted as not exercising
  the change; fails at the base commit and passes on the patch, ``not_refuted``;
- a probe, a check that records observations instead of asserting: each observation is one line of its output,
  ``G6-OBSERVATION`` and a space then a JSON object ``{"input": ..., "output": ...}``, printed to the real output (in a
  test, ``with capsys.disabled(): print(...)``), at most ``MAX_OBSERVATIONS``, all within the output G6 keeps of a run,
  each at most ``MAX_OBSERVATION_CHARS`` characters and ``MAX_OBSERVATION_DEPTH`` levels deep. When both runs pass and
  their observations differ, ``behaviour_changed``: a question only. The inputs and outputs that differ are reported as
  canonical JSON text, so nothing nested reaches the reply.

A proposed check never passes a requirement (plan rule 2): the requirement keeps its status from its stated checks, and
the reply says how many proposed checks did not refute it. A ``counterexample`` gives the reason
``unconfirmed_counterexample`` and an ``unconfirmed_failure`` the reason ``unconfirmed_failure``, both with stage
``evidence``, so the patch review's precedence makes the outcome at most ``insufficient_evidence``; never
``defect_detected`` or ``test_integrity_compromised``; the reason says what was found in G6's own words, and what the
check printed or failed with, the caller's text, stays in ``assessment.completion``. Each finding's reproduction is the
check's text, its SHA-256, the path and node identifier, the plain pytest run G6's run amounted to (``reproduce``:
``PYTHONPATH=src`` where G6 put ``src`` on the import path, G6's empty configuration where the repository has none),
which needs no G6, the interpreter and boundary each run had, the digests of the two copies it ran in (each as the run
began, the check included), and ``CAUTION``: the check is the caller's code. A stated check's reproduction is derived
from its run the same way. ``fails_on_base_too`` and ``behaviour_changed`` become questions that show the competing
behaviours, at most ``MAX_QUESTIONS``.

``completion`` builds ``assessment.completion`` for every reply, from what ran only: the requirements demonstrated on
their stated checks with the receipts, those not established with the activity that would settle them, the defects
reproduced kept apart by authority, each preservation obligation and what was checked for it, test adequacy, the open
questions, and every activity with its result, seconds and model calls. With no proposed checks, no template
instance and no proposer (``search`` without ``propose``, or no model available), nothing of part 2, 3 or 5 runs but
that report, and every decided field is as before.

Part 3. Template instances (``g6.harness.verification_templates``) compile to checks this executor runs exactly as it
runs a proposed check; each carries its ``Origin`` (the template, and how its activity, reasons and reproduction say
so). For a ``differential.v1`` instance whose intent is ``preserve``, observations that differ are a
``counterexample``, not a question. ``search_config`` reads the review's ``search``: ``templates`` (true unless set
false, which runs free-form checks only) and ``test_adequacy`` (false unless set). ``measure_adequacy`` (report only,
plan Part 4): for each requirement whose stated checks all passed on the patch, the mutants of the changed lines
(``mutation_check``'s operators, at most ``ADEQUACY_MUTANTS`` in each of at most ``ADEQUACY_FILES`` files), each run
once confined with no network in a fresh copy against every such requirement's stated checks, within the review's
deadline: how many each requirement's checks killed and how many survived, and each mutant not run with why. It changes
no outcome.
"""
from __future__ import annotations

from g6.core.decoder_limits import json_value as _decode_json

import hashlib
import json
import math
import os
import re
import shlex
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError

from g6.core import component_process
from g6.core.ledger import digest
from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.core.git_name import shown
from g6.harness import discriminate, verification_controller
from g6.harness.patch_review import (
    NORMATIVE,
    NOT_ESTABLISHED,
    PASSED_ON_CHECKS,
    Requirement,
    _covers,
    _loaded_elsewhere,
    _verdicts,
)
from g6.intent_engine.schema import Assumption, IntentContract
from g6.workforce import mutation_check, repo_tests

#: The intent fields mapped to requirements, with the kind each item becomes.
MAPPED = (("success_criteria", "requirement"), ("non_goals", "preserve"), ("failure_criteria", "preserve"))
#: The intent's checks: predicates on an answer's text, never a check of a patch (the ruling above).
CHECKS = ("success_checks", "failure_checks")
#: Fields that hold items but are not part of a patch's assessment: each that holds any is named in an unknown.
UNMAPPED = ("constraints", "declared_risks", "guardrails", "checkpoints", "breakpoints", "subtasks")
ASSUMED = "an assumption the assessment depends on: it is not a requirement, gets no status and decides nothing"


@dataclass(frozen=True)
class IntentMapping:
    """The requirements (the caller's, then the intent's), the assumptions for the scope, and the unknowns."""
    requirements: list[Requirement]
    assumptions: list[dict]
    unknowns: list[str]


def intent_contract(value) -> IntentContract:
    """``value`` as an ``IntentContract``, or a ``ValueError`` that says what is wrong. A field the contract does not
    have is refused (pydantic would drop it, and a misspelt ``non_goals`` would lose an obligation unseen)."""
    if isinstance(value, IntentContract):
        return value
    if not isinstance(value, dict):
        raise ValueError("an intent is an object (an intent contract)")
    unknown = sorted(set(value) - set(IntentContract.model_fields))
    if unknown:
        raise ValueError("unknown intent field(s): " + ", ".join(map(str, unknown)))
    for index, item in enumerate(value.get("assumptions") or []):
        extra = sorted(set(item) - set(Assumption.model_fields)) if isinstance(item, dict) else []
        if extra:
            raise ValueError(f"assumptions.{index}: unknown field(s): " + ", ".join(map(str, extra)))
    try:
        return IntentContract.model_validate(value)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise ValueError(".".join(str(part) for part in first["loc"]) + f": {first['msg']}") from exc


def _same(text: str) -> str:
    """Text as compared for merging: case, spacing and a closing full stop do not count."""
    return " ".join(text.split()).rstrip(". ").casefold()


#: What ``requirements_from_intent``'s Python-only ``provenance`` map may give an item. Never ``person_confirmed``:
#: only a person's own answer, through the question store, is that.
ITEM_PROVENANCE = frozenset({"stated", "repository_stated", "inferred", "model_hypothesis"})


def requirements_from_intent(intent: IntentContract, requirements: list[Requirement],
                             provenance: dict[str, str] | None = None) -> IntentMapping:
    """The review's requirements with ``intent``'s items mapped in (the module's rules); a ``ValueError`` when an item
    cannot be a requirement (empty, or too long). ``provenance`` (Python callers only, no tool argument reaches it):
    an item's id (``intent.<field>.<index>``) to where its text came from, one of ``ITEM_PROVENANCE``; an item it does
    not name is ``stated``, as every item is with no map."""
    if provenance is not None and not set(provenance.values()) <= ITEM_PROVENANCE:
        raise ValueError("an intent item's provenance is one of: " + ", ".join(sorted(ITEM_PROVENANCE)))
    found = list(requirements)
    seen: dict[str, int] = {}
    for index, req in enumerate(found):
        if req.provenance in NORMATIVE:
            seen.setdefault(_same(req.text), index)
    for name, kind in MAPPED:
        for index, text in enumerate(getattr(intent, name)):
            ident, key = f"intent.{name}.{index}", _same(text)
            if not key:
                raise ValueError(f"{ident} is empty")
            if key in seen:
                earlier = found[seen[key]]
                found[seen[key]] = earlier.model_copy(update={"merged_from": [*earlier.merged_from, ident]})
                continue
            try:
                found.append(Requirement(id=ident, text=text, kind=kind, **(
                    {"provenance": provenance[ident]} if provenance is not None and ident in provenance else {})))
            except ValidationError as exc:
                raise ValueError(f"{ident}: {exc.errors()[0]['msg']}") from exc
            seen[key] = len(found) - 1
    unknowns = [f"intent.{name} for {criterion!r} is a {check.kind} check on the text of an answer and names no "
                "repository test, so G6 did not use it as a check of this patch"
                for name in CHECKS for criterion, check in getattr(intent, name).items()]
    unknowns += [f"intent.{name} holds {len(items)} item(s) G6 does not assess a patch against: state any the patch "
                 "must meet as a requirement, with the checks that test it" for name in UNMAPPED
                 if (items := getattr(intent, name))]
    assumptions = [{"id": f"intent.assumptions.{index}", "statement": item.statement, "source": item.source,
                    "normative": item.source == "explicit", "note": ASSUMED}
                   for index, item in enumerate(intent.assumptions)]
    return IntentMapping(found, assumptions, unknowns)


# --- part 2: the checks a caller proposes -------------------------------------------------------------------------------

#: At most this many proposed checks in all, each with at most this many bytes of text (plan rule 7).
MAX_CHECKS = 20
MAX_SOURCE_BYTES = 64 * 1024
#: Each run's own time limit in seconds, inside the review's deadline, and the least time a run is started with.
RUN_S = 60
MIN_RUN_S = 5
MAX_QUESTIONS = 3
MAX_OBSERVATIONS = repo_tests.MAX_OBSERVATIONS
#: An observation line holds at most this many characters, and its JSON object at most this many levels of nesting
#: (the object itself is one level, and so is a value inside it); beyond either, the probe is not read.
MAX_OBSERVATION_CHARS = repo_tests.MAX_OBSERVATION_CHARS
MAX_OBSERVATION_DEPTH = repo_tests.MAX_OBSERVATION_DEPTH
#: Said with every reproduction: G6 hands back code it did not write.
CAUTION = ("The check is code the caller wrote: G6 ran it only inside its operating-system boundary, with no network. "
           "Read it before you run it, or run it in a container.")
#: How a probe's observation line begins.
OBSERVATION = "G6-OBSERVATION"
FOLDER = "g6_check_"
PROPOSED = "proposed"
#: Who proposed a caller's check (VS-D2): recorded, never authenticated, never taken as independent.
PROPOSED_BY = "the caller: a calling agent's proposal, never assumed independent of the patch's author"
COUNTEREXAMPLE, FAILS_ON_BASE_TOO, NOT_REFUTED = "counterexample", "fails_on_base_too", "not_refuted"
UNCONFIRMED_FAILURE, BEHAVIOUR_CHANGED, CHECK_ERROR = "unconfirmed_failure", "behaviour_changed", "check_error"
#: The reason each finding gives, always with stage ``evidence`` (plan rule 4), and what the reason says of it.
REASONS = {COUNTEREXAMPLE: "unconfirmed_counterexample", UNCONFIRMED_FAILURE: "unconfirmed_failure"}
SHAPE = {COUNTEREXAMPLE: "passes at the base commit and fails on the patch",
         UNCONFIRMED_FAILURE: "fails on the patch, where the change should make it pass"}
OUT_OF_TIME = "the review's time budget would be passed"
#: The VS-3 review's fix pass, item 5: what G6's own work in its process (reading and parsing the files, building an
#: import graph, making mutants, comparing observations) raised is an activity's error, with ``stopped`` naming what did
#: not complete, and never the review's.
STOPPED = ("verification search did not complete: {what} stopped on {error} in G6's own process, so its result is "
           "missing; the outcome is from the other checks")


def stopped(exc: BaseException) -> str:
    """An exception from G6's own work, as an activity's reason says it: its type and its first words (a
    RecursionError or a MemoryError says the text was nested too deeply for Python's parser or G6's reading)."""
    said = " ".join(str(exc).split())[:120]
    return type(exc).__name__ + (f": {said}" if said else "")


def stopped_unknowns(activities) -> list[str]:
    """An unknown for each activity that stopped on an error in G6's own work (``STOPPED``)."""
    return [STOPPED.format(what=a["stopped"], error=a["reason"]) for a in activities
            if a.get("result") == "error" and a.get("stopped") and not a.get("note_only")]


HOW = ("copy the tree without its .git folder (the working tree under review, or the base commit's tree to see the "
       "other result), write text to file inside the copy, and run command from the copy's top folder (python -m "
       "pytest with arguments, and environment set): that is what G6's run amounted to, and it needs the repository's "
       "own pytest, not G6. The two tree digests are of the copies G6 ran it in, each as its run began, the check "
       "included")
#: The arguments that stand for the empty configuration G6 names, rooted at the copy's top, when none applies.
OWN_CONFIG = ("--rootdir=.", "--confcutdir=.", "-c", "/dev/null")
_NAME = re.compile(r"test_[A-Za-z0-9_]+\.py")
_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
#: Folders a check is never placed in: G6's copy leaves them out (any whose name begins with a dot, ``__pycache__``,
#: ``venv``, a ``.pyc`` name), or they hold installed code or its metadata.
_NOT_A_PLACE = frozenset({"__pycache__", "venv", "site-packages", "dist-packages", "node_modules"})
_METADATA = (".egg-info", ".dist-info", ".pyc")
_NODE = re.compile(r"[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*(?:\[[^\]\x00-\x1f\x7f]*\])?")
_RAISED_LINE = re.compile(r"^E\s+(\S.*)$", re.MULTILINE)
#: ``repo_tests._output``'s mark where it cut a run's output.
#: G6's clock for the stage's deadline (a test replaces it).
_clock = time.monotonic


#: The suffix of the ids G6 gives its symbolic re-runs (``verification_formal.symbolic_id``): a caller's check or
#: instance id never ends in it, in any case (the review of VS-4, I3).
RESERVED_SUFFIX = ".symbolic"


#: The namespace G6's own proposer names its checks and instances in. A caller's id in it, in any case or Unicode
#: compatibility form, is refused by every validator before any repository access (lead ruling R1, 2026-12-06).
PROPOSER_PREFIX = "g6p-"


def proposer_id(ident: object) -> bool:
    """Whether ``ident`` is in the namespace G6's own proposer names its checks in, after NFKC normalization and case
    folding (lead ruling R1), without calling a str subclass's own methods (``str.__str__`` copies the stored text; no
    display hook runs)."""
    if not isinstance(ident, str):
        return False
    return unicodedata.normalize("NFKC", str.__str__(ident)).casefold().startswith(PROPOSER_PREFIX)


def reserved_id(ident: object, *, _proposer: bool = False) -> bool:
    """Whether ``ident`` is G6's own: it ends in ``RESERVED_SUFFIX``, or it is in the proposer's namespace and
    ``_proposer`` (set only by G6's own proposer after it assigns its own ids, never from a request) is not set."""
    if not isinstance(ident, str):
        return False
    return ident.lower().endswith(RESERVED_SUFFIX) or (not _proposer and proposer_id(ident))


RESERVED_ID = (f"ids ending in {RESERVED_SUFFIX} or beginning with {PROPOSER_PREFIX} are G6's own, for the re-runs "
               "of what Z3 finds and the checks G6's proposer adds")
#: The refusal of a caller's id in the proposer's namespace: the id would read as G6's own check.
PROPOSER_ID = (f"proposed check ids must be unique: ids beginning with {PROPOSER_PREFIX}, in any case, are G6's own, "
               "for the checks G6's proposer adds")


def reserved_message(ident: object) -> str:
    """Why ``reserved_id`` refused ``ident``: the proposer's namespace, or else the reserved suffix."""
    return PROPOSER_ID if proposer_id(ident) else RESERVED_ID


class ProposedCheck(BaseModel):
    """A check the caller proposes: ``{id, requirement_id, intent, file, source, test}`` (``proposed_checks``)."""
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}$")
    requirement_id: str = Field(min_length=1, max_length=200)
    intent: Literal["preserve", "change"]
    file: str = Field(min_length=1, max_length=300)
    source: str = Field(min_length=1)
    test: str = Field(default="", max_length=300)
    # Predictions are request-local advice, never a new persisted check-record field.
    explanations: Any = Field(default=None, exclude=True)
    #: The template instance a compiled check came from (``Origin.instance``), set only by G6's own code and never
    #: read from a request, so learning keeps it with the check it retains.
    _instance: dict | None = PrivateAttr(default=None)
    #: How its Origin judges it when that is not ``classify``'s way (``judge``, ``keep_observations``, ``patch_only``),
    #: described so learning can restore it or, when it cannot, never runs the retained check as evidence.
    _judging: dict | None = PrivateAttr(default=None)


def _file_problem(file: str) -> str:
    """Why ``file`` cannot name a proposed check ("" when it can)."""
    relative = "file must be a relative path inside the repository, with / between its folders"
    if (any(ord(ch) < 32 or ord(ch) == 127 for ch in file) or "\\" in file or file.startswith("/")
            or re.match(r"[A-Za-z]:", file)):
        return relative
    parts = file.split("/")
    if ".." in parts:
        return "file must not hold '..': a proposed check stays inside the repository"
    if any(part in ("", ".") for part in parts):
        return relative
    if not _NAME.fullmatch(parts[-1]):
        return (f"file's name must be test_<name>.py, of letters, digits and _ ({parts[-1]!r} is not): a conftest, a "
                "pytest or tox configuration, a .pth file or an __init__.py is never a proposed check")
    for part in parts[:-1]:
        if not _PART.fullmatch(part) or part.lower() in _NOT_A_PLACE or part.lower().endswith(_METADATA):
            return f"file names a folder G6 does not place a check in: {part!r}"
    return ""


def _source_problem(source: str) -> str:
    try:
        size = len(source.encode("utf-8"))
    except UnicodeEncodeError:
        return "source must be text UTF-8 can hold"
    return (f"source holds {size} bytes; a proposed check holds at most {MAX_SOURCE_BYTES} (64 kilobytes)"
            if size > MAX_SOURCE_BYTES else "")


def proposed_checks(value, requirement_ids, *, _proposer: bool = False) -> list[ProposedCheck]:
    """``value`` as the review's proposed checks, or a ``ValueError`` that names the check and what is wrong. Each
    names a requirement of the review (``requirement_ids``: the normative ones) and declares an intent.
    ``_proposer`` is set only by G6's own proposer after it assigns its own ids, never from a request."""
    if not isinstance(value, (list, tuple)):
        raise ValueError("proposed_checks must be a list of {id, requirement_id, intent, file, source, test}")
    if len(value) > MAX_CHECKS:
        raise ValueError(f"at most {MAX_CHECKS} proposed checks in all; {len(value)} were given")
    found: list[ProposedCheck] = []
    for index, item in enumerate(value):
        name = item.get("id") if isinstance(item, dict) else None
        where = f"proposed_checks.{index}" + (f" ({name})" if isinstance(name, str) and name else "")
        if not isinstance(item, dict):
            raise ValueError(f"{where} must be an object {{id, requirement_id, intent, file, source, test}}")
        if item.get("intent") not in ("preserve", "change"):
            raise ValueError(f"{where}: intent must be preserve (behaviour the patch must keep) or change (behaviour "
                             "the patch must bring); a check that declares neither is not run")
        if reserved_id(name, _proposer=_proposer):
            raise ValueError(f"{where}: {reserved_message(name)}")
        try:
            one = ProposedCheck.model_validate(item)
        except ValidationError as exc:
            first = exc.errors()[0]
            raise ValueError(f"{where}: {'.'.join(str(p) for p in first['loc']) or 'check'}: {first['msg']}") from exc
        # The id the check is known by is the validated one (bytes and the like are converted to text there).
        if reserved_id(one.id, _proposer=_proposer):
            raise ValueError(f"{where}: {reserved_message(one.id)}")
        # A proposal is always its Python text, including when a Python caller supplies a compiler-owned str subclass.
        one = one.model_copy(update={"source": str.__str__(one.source)})
        problem = _file_problem(one.file) or _source_problem(one.source) or (
            "source is still the template's placeholder: write the test's text"
            if discriminate.placeholder(one.source) else "") or (
            "test must name a test inside the file as pytest does: test_x, TestX::test_x or test_x[case]"
            if one.test and not _NODE.fullmatch(one.test) else "")
        if problem:
            raise ValueError(f"{where}: {problem}")
        if one.explanations is not None:
            try:
                one = one.model_copy(update={"explanations": discriminate.explanations(one.explanations, one.intent)})
            except ValueError as exc:
                raise ValueError(f"{where}: {exc}") from None
        if one.requirement_id not in requirement_ids:
            raise ValueError(f"{where}: requirement_id {one.requirement_id!r} names no requirement this review assesses")
        found.append(one)
    if len({one.id for one in found}) != len(found):
        raise ValueError("proposed check ids must be unique")
    return found


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def placement(check: ProposedCheck) -> str:
    """Where G6 puts ``check`` in a copy: in a folder of its own, named from its text's SHA-256, inside the folder its
    ``file`` names."""
    parts = check.file.split("/")
    return "/".join([*parts[:-1], FOLDER + _sha(check.source)[:12], parts[-1]])


def placements(root: Path, checks: list[ProposedCheck]) -> dict[str, str]:
    """Each check's place in the copies (``placement``), by id, or a ``ValueError``: a folder on the way is a link or a
    file in the repository, or the folder G6 would make already exists there."""
    if len({one.id for one in checks}) != len(checks):
        raise ValueError("proposed and retained check ids must be unique")
    found: dict[str, str] = {}
    for one in checks:
        placed = placement(one)
        parts = placed.split("/")
        for end in range(1, len(parts)):
            path, rel = root.joinpath(*parts[:end]), "/".join(parts[:end])
            if repo_tests._linked(path):
                raise ValueError(f"{one.id}: {rel} is a link in the repository; G6 places a check in real folders only")
            if end == len(parts) - 1 and path.exists():
                raise ValueError(f"{one.id}: the folder G6 would place it in, {rel}, already exists in the repository")
            if path.exists() and not path.is_dir():
                raise ValueError(f"{one.id}: {rel} is a file in the repository, not a folder")
        try:
            repo_tests.inside(root, placed, "proposed check")
        except repo_tests.RepoRefused as exc:
            raise ValueError(f"{one.id}: {exc}") from exc
        found[one.id] = placed
    return found


def _node(check: ProposedCheck, placed: str) -> str:
    return placed + (f"::{check.test}" if check.test else "")


#: What a run says about the interpreter, the boundary and what G6 gave pytest, kept with each run's reading.
RAN_WITH = ("python", "interpreter_source", "isolation", "import_path", "own_config")


def reproduce(node: str, ran: dict) -> dict:
    """The plain pytest run that stands for G6's run ``ran`` of ``node``, from the top of a copy of the tree:
    ``environment`` (``PYTHONPATH`` for each folder G6 put on the import path besides the top, which ``python -m``
    puts there itself), ``arguments`` (after ``python -m pytest``: G6's empty configuration, rooted at the top, when
    the repository had none) and the ``command`` that runs it in a POSIX shell. A run that does not say is read as one
    with the top alone on the path and the repository's own configuration. With import roots before the top folder
    (review M2), ``python -m`` would put the top first, so the command moves it after them before pytest starts, as
    G6's run had it: the import roots, the top folder, then ``src``. It works on Python 3.9 on (no ``-P``)."""
    path = list(ran.get("import_path") or ["."])
    folders = [rel for rel in path if rel != "."]
    environment = {"PYTHONPATH": os.pathsep.join(folders)} if folders else {}
    arguments = ["-p", "no:cacheprovider", *(OWN_CONFIG if ran.get("own_config") else ()), node]
    roots = path.index(".") if "." in path else 0   # the folders G6 put before the top
    runner = ("python -m pytest " if not roots else "python -c " + shlex.quote(
        f"import runpy, sys; sys.path.insert({roots}, sys.path.pop(0)); "
        "runpy.run_module('pytest', run_name='__main__', alter_sys=True)") + " ")
    command = (f"PYTHONPATH={shlex.quote(environment['PYTHONPATH'])} " if environment else "") + runner + \
        " ".join(shlex.quote(argument) for argument in arguments)
    return {"environment": environment, "arguments": arguments, "command": command,
            **{key: ran[key] for key in ("python", "interpreter_source") if key in ran}}


#: A run on the patch that was not made on the artefact's bytes (``_run_check``'s ``artefact``): what it says, and the
#: key its record holds, so the review reads it as the tree changing while it ran.
NOT_THE_ARTEFACT = ("the working tree changed while G6 copied it to run the check, so the copy is not the tree under "
                    "review (its digest is not the artifact digest): nothing was run on it")
NOT_THE_ARTEFACT_KEY = "not_the_artefact"


class ExecutionSnapshot(dict):
    """The unchanged sparse snapshot plus a separately versioned full executable-byte record."""

    def __init__(self, sparse: dict, files: dict[str, str]):
        super().__init__(sparse)
        self._execution = _canonical({"version": "execution-artifact.v1", "artifact_digest": digest(sparse),
                                      "files": files})
        self._complete = all(sparse.get(rel) == value for rel, value in files.items())

    @property
    def execution(self) -> dict:
        try:
            return _decode_json(self._execution)
        except (RecursionError, MemoryError):
            raise json.JSONDecodeError("a JSON record exceeds decoder limits", "", 0) from None

#: Why bytes are not bound: the full manifest disagrees with the reviewed snapshot, or the tree moved while it was read.
NOT_BOUND = ("G6_E_EXECUTION_ARTIFACT_UNAVAILABLE: the files read for the execution record are not the reviewed "
             "snapshot's ({what}), so no execution record is bound")


def bind_execution(change: repo_tests.Change, sparse: dict[str, str], *, deadline: float) -> ExecutionSnapshot:
    """Capture raw bytes before any review execution. Git-normalised blob bytes are never substituted for them.

    The full manifest is bound to the reviewed snapshot ``sparse`` only when it holds the snapshot's file set: each
    file the snapshot read (a SHA-256) is in the manifest with that digest, each the snapshot found absent ("") is
    absent from it, and no file the snapshot could not read ("unreadable") is bound; and the tree, read again once the
    manifest is read, is still ``sparse``. Otherwise it raises ``OSError`` (``NOT_BOUND``) and nothing is bound (the
    reviews of wire-diagnose, 4, and wire-diagnose-fu, 1: bytes changed, or a file removed, while the manifest was
    read and restored before the snapshots are never taken as the reviewed artifact). The real capture also holds
    an independent whole-tree raw-byte baseline in ``state``. Every baseline entry must agree, including tracked
    dependencies absent from the sparse snapshot. A sparse-only capture can bind its reviewed entries, but cannot
    authorize execution attribution for extra files without their reviewed digests (``_copy_manifest``).
    Authority is decided from the capture and from names only, never by a later look at the file system (the review
    of wire-diagnose-fu, 2): a reviewed file in the manifest is bound only by its digest, which nothing later excuses;
    one absent from it is excused only when its
    name is one the copy always leaves out (``_named_out``: a cache folder, say). No kind of entry the snapshot records
    is skipped (the review of wire-diagnose-fu, 3): git's own state (``repo_tests._HEAD``, ``_INDEX``, ``_MARKS``) is
    bound by the capture's own reading of it; a folder git does not look into (``repo_tests._SUBMODULE``), whose files
    neither the manifest nor the copy holds, and any other NUL-prefixed kind, is refused."""
    state: dict[str, str] = {}
    files = _copy_manifest(change, deadline=deadline, state=state)

    def agrees(rel: str, value: str) -> bool:
        if rel.startswith("\0"):
            return rel in state and state[rel] == value
        if rel in files:
            return bool(re.fullmatch("[0-9a-f]{64}", value)) and files[rel] == value
        return value == "" or _named_out(rel)

    reviewed = {**state, **sparse}
    differs = sorted({rel for baseline in (state, sparse) for rel, value in baseline.items()
                      if not agrees(rel, value)
                      and not (value == "unreadable" and sparse.get(rel) == "" and rel not in files)})
    if differs:
        raise OSError(NOT_BOUND.format(what="a reviewed entry is missing, unreadable or differs: "
                                            + ", ".join(_entry(rel) for rel in differs[:5])))
    if repo_tests._moved(sparse, repo_tests.snapshot(change.repo)):
        raise OSError(NOT_BOUND.format(what="the tree changed while they were read"))
    bound = ExecutionSnapshot(sparse, files)
    bound._complete = all(reviewed.get(rel) == value for rel, value in files.items())
    return bound

def _entry(rel: str) -> str:
    """A reviewed snapshot's entry as text: git's own state by its name, a folder git does not look into as ``_moved``
    names it, any other NUL-prefixed kind as such, and a file by the one rule (``shown``)."""
    if rel.startswith(repo_tests._SUBMODULE):
        return repo_tests.SAID["submodule_name"].format(path=repo_tests.shown_name(rel[len(repo_tests._SUBMODULE):]))
    state = {repo_tests._HEAD: "HEAD", repo_tests._INDEX: "the index", repo_tests._MARKS: "git's marks"}
    return state.get(rel) or ("an entry of a kind the binding does not hold" if rel.startswith("\0") else shown(rel))


def _named_out(rel: str) -> bool:
    """Whether the copy leaves ``rel`` out by its name alone (``repo_tests._SKIPPED``: a cache folder, an environment,
    a secret's file), read from the path's parts and never from the file system."""
    return any(repo_tests._SKIPPED("", [part]) for part in PurePosixPath(repo_tests._in(rel)).parts)


def _left_out(root: Path, rel: str) -> bool:
    """Whether the manifest's own read leaves ``rel`` out as the copy does (``repo_tests._copy_ignored``, applied to
    each folder on its path, where git looks: ``_on_disk``): part of that one capture, never a later look."""
    parts = PurePosixPath(repo_tests._in(rel)).parts
    return any(part in repo_tests._copy_ignored(str(root.joinpath(*parts[:i])), [part]) for i, part in enumerate(parts))


def _copy_manifest(change: repo_tests.Change, *, deadline: float,
                   artefact: dict[str, str] | None = None, state: dict[str, str] | None = None) -> dict[str, str]:
    if artefact is not None:
        if (not isinstance(artefact, ExecutionSnapshot) or not artefact._complete
                or artefact.execution["artifact_digest"] != digest(artefact)):
            raise OSError("G6_E_EXECUTION_ARTIFACT_UNAVAILABLE: no execution-artifact.v1 captured before execution")
        return artefact.execution["files"]
    root, top = change.repo, change.repo.resolve()
    stage = repo_tests._git(root, "ls-files", "--stage", "-z")
    if state is not None:
        # git's own state as this one capture reads it, keyed and hashed as ``repo_tests.snapshot`` records it
        marks = repo_tests._git(root, "ls-files", "-v", "-z")
        head = repo_tests._git(root, "rev-parse", "--verify", "-q", "HEAD", ok=(0, 1))
        state.update({repo_tests._HEAD: hashlib.sha256(head).hexdigest(),
                      repo_tests._INDEX: hashlib.sha256(stage).hexdigest(),
                      repo_tests._MARKS: hashlib.sha256(marks).hexdigest()})
    if repo_tests._gitlinks(root, stage) or any(one.startswith("120000 ") for one in repo_tests._paths(stage)):
        raise OSError("G6_E_EXECUTION_ARTIFACT_UNAVAILABLE: links need a materialised-byte adapter")
    known = repo_tests._paths(repo_tests._git(root, "ls-files", "-co", "--exclude-standard", "-z"))
    generated, _ = repo_tests._generated_files(root, base=change.base_commit, deadline=deadline)
    if state is not None:
        # Independently read the full loadable file set before the manifest, using the same raw-byte and cap rules.
        # A tracked name absent from this baseline is unknown, not an excused absence; sparse reviewed deletions
        # override it in bind_execution. Neither read substitutes normalized Git blob bytes.
        names = sorted(rel for rel in set(known) | set(generated) if not _named_out(rel))
        repo_tests._copy_caps(len(names), 0, deadline)
        baseline = _copy_manifest(change, deadline=deadline)
        state.update({rel: baseline.get(rel, "unreadable") for rel in names})
    found = {}
    size = 0
    for rel in sorted(set(known) | set(generated)):
        if _left_out(root, rel):
            continue
        # the one disk rule, as the copy reads the tree (``repository_copy``): a name the system reads as another
        # file's has no path, so the copy holds no file under it and none is recorded under it here
        path = repo_tests._disk(root, rel)
        if path is None or not path.is_file():
            continue
        if not repo_tests._within(top, path.resolve()):
            raise repo_tests.RepoRefused("G6_E_INPUT_VALIDATION", repo_tests.SAID["outside"].format(
                what="file", value=repo_tests.shown_name(rel)))
        size += path.stat().st_size
        repo_tests._copy_caps(len(found) + 1, size, deadline)
        value = hashlib.sha256(generated[rel]).hexdigest() if rel in generated else repo_tests._digest(path)
        if not re.fullmatch("[0-9a-f]{64}", value):
            raise OSError("G6_E_EXECUTION_ARTIFACT_UNAVAILABLE: unreadable executable bytes")
        found[rel] = value
    return found

def _same_copy(copied: dict[str, str], expected: dict[str, str], placed: str) -> bool:
    """Every copied file, including unchanged dependencies; the fixed generated overlay is bound separately."""
    return (all(re.fullmatch("[0-9a-f]{64}", value) for value in expected.values())
            and {k: v for k, v in copied.items() if k != placed} == expected)


def _copy_differs(copy: Path, artefact: dict[str, str], placed: str) -> bool:
    """The historical sparse comparison, only for ordinary, unconfirmed proposed tests."""
    return any(repo_tests._digest(copy / rel) != value for rel, value in artefact.items()
               if not rel.startswith("\0") and rel != placed)


def _run_check(change: repo_tests.Change, placed: str, source: str, node: str, *, at_base: bool,
               timeout_s: int, roots: tuple[str, ...] = (), artefact: dict[str, str] | None = None,
               deadline: float | None = None, attribution_only: bool = False) -> dict:
    """Ordinary proposed tests retain their executor; confirmed checks and probes use G6's observation runner.

    ``attribution_only`` permits an unbound ordinary run when capture was unavailable. Once captured, a copy
    that differs from the bound bytes is refused, independently of whether the caller supplied predictions.
    """
    from contextlib import nullcontext
    from g6.harness import behaviour_runner

    generated = source.observation if type(source) is behaviour_runner.ExecutableSource else None
    owned = generated is not None
    overlay = {} if owned else {placed: source}
    if at_base and not owned and deadline is None:
        # Only an attribution run captures the base copy (privately); a note-only probe's base run is unchanged.
        attributing = artefact is not None and attribution_only
        captured: dict = {}
        ran = repo_tests.run_at_base(change, [node], roots=roots, timeout_s=timeout_s, overlay=overlay,
                                    require_isolation=True, receipt=True,
                                    **({'_execution_snapshot': captured} if attributing else {}))
        if (attributing and captured.get(placed) == hashlib.sha256(source.encode("utf-8")).hexdigest()
                and ran.get('source_before') == digest(captured)):
            ran['execution_artifact'] = {'version': 'execution-run.v1', 'artifact_digest': digest(artefact),
                                        'base_commit': change.base_commit, 'files': captured}
        return ran
    deadline = min(time.monotonic() + timeout_s, deadline if deadline is not None else math.inf)
    if time.monotonic() >= deadline:
        return {"verdict": "not_run", "said": "no time left for this check"}
    refused = {"verdict": "not_run", "said": NOT_THE_ARTEFACT, NOT_THE_ARTEFACT_KEY: True}
    try:
        report: dict = {}
        try:
            expected = (_copy_manifest(change, deadline=deadline, artefact=artefact)
                        if artefact is not None and (owned or isinstance(artefact, ExecutionSnapshot)) else None)
        except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
            raise
        except (OSError, ValueError, repo_tests.RepoRefused):
            if not attribution_only:
                raise
            expected = None
        if (not attribution_only and artefact is not None
                and repo_tests._moved(artefact, repo_tests.snapshot(change.repo))):
            return refused
        with repo_tests.repository_copy(change.repo, deadline=deadline, before=overlay, report=report,
                                        base=change.base_commit) as copy:
            attributable = False
            if attribution_only:
                try:
                    copied = repo_tests._copy_snapshot(copy, deadline=deadline) if expected is not None else {}
                    if expected is not None and not _same_copy(copied, expected, placed):
                        return refused
                    attributable = (expected is not None and _same_copy(copied, expected, placed)
                                    and copied.get(placed) == hashlib.sha256(source.encode("utf-8")).hexdigest()
                                    and not repo_tests._moved(artefact, repo_tests.snapshot(change.repo)))
                except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
                    raise
                except (OSError, ValueError, repo_tests.RepoRefused):
                    copied = {}  # Readings lose attribution; the ordinary executor and its result are unchanged.
            else:
                copied = repo_tests._copy_snapshot(copy, deadline=deadline) if expected is not None else {}
            if not attribution_only and artefact is not None and (
                    repo_tests._moved(artefact, repo_tests.snapshot(change.repo))
                    or (not _same_copy(copied, expected, "" if owned else placed)
                        if expected is not None else _copy_differs(copy, artefact, placed))):
                return refused
            revision = (repo_tests._base_revision(change, copy, deadline, keep=frozenset({placed}),
                        materialised=report.get("links_materialised")) if at_base else nullcontext())
            with revision:
                if at_base and expected is not None:
                    copied = repo_tests._copy_snapshot(copy, deadline=deadline)
                if owned:
                    ran = repo_tests._run(copy, [node], roots=(), timeout_s=timeout_s, network=False, copied=True,
                                          deadline=deadline, require_isolation=True, observation=generated)
                else:
                    ran = repo_tests._run(copy, [node], roots=roots, timeout_s=timeout_s, network=False, copied=True,
                                          python=repo_tests.interpreter(change.repo), scratch_dir=copy.parent,
                                          deadline=deadline, require_isolation=True, links=report, receipt=True,
                                          _receipt_repository=change.repo)
            if (not attribution_only and expected is not None and ran.get("source_before")
                    and ran["source_before"] != digest(copied)):
                return refused
            if (not attribution_only and expected is not None and not ran.get('source_before')
                    and ran.get('verdict') in {'passed', 'failed'}):
                return {'verdict': 'not_run', 'said': 'G6_E_EXECUTION_ARTIFACT_UNAVAILABLE: '
                        'the run did not record its starting bytes'}
            if expected is not None and (not attribution_only or
                                        attributable and ran.get('source_before') == digest(copied)):
                ran['execution_artifact'] = {'version': 'execution-run.v1', 'artifact_digest': digest(artefact),
                    'base_commit': change.base_commit if at_base else '', 'files': copied}
            if owned:
                from g6.workforce import receipt_store

                try:
                    ran['receipt'] = receipt_store._record_observation(change.repo, node, source, ran)
                except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
                    raise
                except (OSError, ValueError):
                    pass   # no receipt means no admitted learning; the observation's existing authority is unchanged
            return ran
    except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
        raise
    except repo_tests.RepoRefused as exc:
        if exc.code == ISOLATION_UNAVAILABLE:
            raise
        return {"verdict": "not_run", "said": str(exc)}
    except (OSError, ValueError, repo_tests.CopyNotRun) as exc:
        return {"verdict": "not_run", "said": str(exc)}


def _messages(ran: dict, node: str) -> list[str]:
    """The failure messages the run recorded in full (``failure_messages``) for the tests of ``node`` or its file."""
    report, file = repo_tests.read_report(ran), node.partition("::")[0]
    return [text for named, text in report.data.get("failure_messages", {}).items()
            if _covers(node, report.full(named)) or report.full(named) == file]


def _failure(ran: dict, node: str) -> str:
    """How a check failed, from its structured failure annotation (empty when absent)."""
    for text in _messages(ran, node):
        raised = _RAISED_LINE.findall(text)
        line = raised[-1] if raised else next((part for part in text.splitlines() if part.strip()), "")
        if line.strip():
            return line.strip()[:300]
    return ""


def _refused_access(ran: dict, node: str) -> bool:
    """Whether the failure is an operating-system error, or was raised from or during one (a refusal a client library
    wraps): inside the boundary a refused access (a file outside the copy, the network, a name lookup) raises one, so
    G6 cannot tell it from a failure of the code. Read only from G6's own record of the run (``os_errors``, which its
    plugin reads from the exception objects) for the check, a test of it or its file; never from text the check or
    the code under test printed (reviewer B's B2)."""
    report, file = repo_tests.read_report(ran), node.partition("::")[0]
    return any(_covers(node, report.full(named)) or report.full(named) == file
               for named in report.data.get("os_errors", ()))


def _uncollected(ran: dict, node: str) -> bool:
    """Whether pytest could not collect the check's own file (a collection error named after it)."""
    report = repo_tests.read_report(ran)
    return bool(report.collection_errors_for(node))


def reading(ran: dict, node: str) -> dict:
    """What one run of a check says: ``result`` ``passed`` (every test of the check passed its call), ``failed`` (one
    failed its call, or the check's own file could not be collected, ``collection`` true; either way not on an
    operating-system error or a refusal, and its recorded messages say how) or ``error`` (anything else: not finished
    in time, its copy changed, its report not believed, nothing collected, a setup that failed or a skip, an
    operating-system error, a failure that does not say how); with the run's ``verdict``, ``detail``, ``seconds``,
    ``tree_digest`` (its copy as the run began), what it ran with (``RAN_WITH``) and, for a pass, its ``observations``
    (None when it recorded none)."""
    observed = repo_tests.read_observation(ran) if "g6_observation" in ran else None
    if observed is not None:   # G6's own runner's record, read by its schema; any other is unknown (below)
        ran = observed
        reading = ran["g6_observation"]
        return {"result": reading["result"], "detail": reading["detail"], "verdict": ran["verdict"],
                "seconds": ran["seconds"], "tree_digest": ran["source_before"],
                **{key: ran[key] for key in RAN_WITH if key in ran},
                'execution_artifact': ran.get('execution_artifact'),
                'bootstrap_sha256': ran.get('bootstrap_sha256', ''),
                "observations": reading.get("observations"), "owned_probe": reading.get("owned_probe", False)}
    report = repo_tests.read_report(ran)
    ran = report.wire()
    verdict = report.verdict
    found = {"verdict": verdict, "seconds": float(ran.get("seconds") or 0.0),
             "tree_digest": ran.get("source_before") or "", **{key: ran[key] for key in RAN_WITH if key in ran},
             **({"unresolved_imports": ran["unresolved_imports"]} if ran.get("unresolved_imports") else {}),
             **({"loaded_inside": ran["loaded_inside"]} if ran.get("loaded_inside") else {}),
             **({"python_sources": ran["python_sources"]}
                if ran.get("unresolved_imports") and ran.get("python_sources") is not None else {})}
    import_reason = report.import_reason_for(node)
    if import_reason in ("environment", "check_error"):
        found["reason"] = import_reason
    elif ran.get("unresolved_imports"):
        found["reason"] = "environment"

    def error(why: str) -> dict:
        return {**found, "result": "error", "detail": why}

    def failed(how: str, **extra) -> dict:
        if not how:   # the repository's options hid it (--tb=no -rN, say): a refused access cannot be ruled out
            return error("it failed, and nothing it recorded says how, so G6 cannot tell a failure of the code from "
                         "an access the boundary refused")
        if _refused_access(ran, node):
            return error("it failed on an operating-system error, which is how a boundary refuses an access (a file "
                         f"outside its copy, the network, a name lookup), or on such a refusal: {how}")
        return {**found, "result": "failed", "detail": how, **extra}

    if not report.valid:
        return error("the runner report is unknown")
    if found.get("reason") == "check_error":
        return error(_failure(ran, node) or "import capture custody unavailable or unclassifiable")
    if verdict == "timed_out":
        return error(f"it did not finish within its time limit ({ran.get('said') or 'timed out'})")
    if verdict == repo_tests.CHANGED:
        return error("it changed files in its copy, so its result is not believed: "
                     + ", ".join((ran.get("changed") or [])[:5]))
    mine = {n: phases for n, phases in report.phases.items() if _covers(node, n)}
    if not mine and verdict in (repo_tests.FAILED, "collection_error") and _uncollected(ran, node):
        # review 5, as tier 2 reads a test file: an import the patch broke fails the check where it is collected
        how = _failure(ran, node)
        return failed(f"could not be collected: {how}" if how else "", collection=True)
    if verdict not in repo_tests.RAN:
        return error(f"{verdict}: {ran.get('said') or 'no result'}")
    if not mine:
        return error("pytest ran no test of the check: it could not be collected, or names no test")
    if not report.loading_known:
        return error("the runner cannot say which code it loaded")
    if report.collection_errors_for(node):
        return error("a collection of the check failed beside its reported test bodies")
    if any(phases.get("setup") != "passed" or phases.get("teardown") == "failed" for phases in mine.values()):
        return error("a test of the check could not be set up, was skipped, or failed after its call")
    # A pass or a failure is the report's one reading of the check (``RunReport.body_result``), never a second rule over
    # its phases here: a test of the check pytest left out, or a report in any ``NO_AUTHORITY`` state, is no result.
    decided = report.body_result(node)
    if decided == repo_tests.PASSED and verdict == repo_tests.PASSED:
        observed = ran.get("probe_observations")
        if isinstance(observed, str):
            return error(observed)
        return {**found, "result": "passed", "detail": f"{len(mine)} test(s) passed", "observations": observed}
    if decided == repo_tests.FAILED and verdict == repo_tests.FAILED:
        return failed(_failure(ran, node))
    if any(_covers(node, left) for left in report.omitted):
        return error("pytest left out a test of the check (deselected), so the check did not run whole")
    return error(f"its tests did not run to a pass or a fail ({verdict})")


#: What one run's reading is evidence of (``evidence_class``).
DEFECT, PASS = "defect", "pass"


def evidence_class(found: dict) -> str:
    """What one run's reading (``reading``, or one rebuilt from a receipt) is evidence of, the one rule every learning
    and reproduction consumer reads it by: ``defect`` (its check failed in a run whose verdict is failed), ``pass``
    (it passed in a run whose verdict is passed) or ``check_error``. A check whose own file was not collected
    (``collection``), and any error, a probe's included, is ``check_error`` unless the other tree's successful owned
    load confirms a deleted repository dependency (lead ruling, 2026-12-09). Unresolved imports alone supply no
    defect evidence. The live search's classification (``classify``) is not this rule."""
    result, verdict = found.get("result"), found.get("verdict")
    if result == "passed" and verdict == repo_tests.PASSED:
        return PASS
    if result == "failed" and (found.get("repository_dependency_change") or
                              verdict == repo_tests.FAILED and found.get("collection") is not True
                              and not found.get("unresolved_imports")):
        return DEFECT
    return CHECK_ERROR


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True)


NOT_OBSERVED = "(not observed)"


def _differences(base: list[dict] | None, patch: list[dict] | None) -> list[dict]:
    """The inputs a probe observed differently at the base commit and on the patch, with both outputs, each as
    canonical JSON text (``NOT_OBSERVED`` where one run did not observe it), so nothing nested reaches the reply."""
    before = {_canonical(item["input"]): item for item in base or []}
    after = {_canonical(item["input"]): item for item in patch or []}
    found = []
    for key in dict.fromkeys([*before, *after]):
        old, new = before.get(key), after.get(key)
        if old is None or new is None or _canonical(old["output"]) != _canonical(new["output"]):
            found.append({"input": key, "base": _canonical(old["output"]) if old else NOT_OBSERVED,
                          "patch": _canonical(new["output"]) if new else NOT_OBSERVED})
    return found


#: Review I6: a difference G6 could not observe the base commit again for is never a finding.
NOT_REPEATED = ("observes input(s) differently at the base commit and on the patch, but the base commit's run could not "
                "be repeated to a pass ({why}), so G6 cannot say the difference is stable; it is not compared")
UNSTABLE = ("passes at the base commit and on the patch; each input it observed differently, the base commit observes "
            "differently on two runs too, so it is unstable (an order or a value that changes from run to run) and is "
            "not compared")


def _stable(verdict: dict, first: dict, again: dict | None) -> dict:
    """``verdict``'s differences, less each input the base commit observed differently on its second run (review I6):
    such an observation is unstable, listed as such and never a difference, so never a counterexample. With none left,
    ``not_refuted``; when the second run could not be made to a pass, a check error."""
    if again is None or again["result"] != "passed":
        why = OUT_OF_TIME if again is None else f"it gave {again['result']}: {again['detail']}"
        return {"result": CHECK_ERROR, "detail": NOT_REPEATED.format(why=why)}
    shaky = {item["input"]: item for item in _differences(first.get("observations"), again.get("observations"))}
    unstable = [{"input": key, "base": item["base"], "base_again": item["patch"]} for key, item in shaky.items()]
    kept = [item for item in verdict["differences"] if item["input"] not in shaky]
    if not kept:
        return {"result": NOT_REFUTED, "detail": UNSTABLE, "unstable": unstable}
    found = {**verdict, "differences": kept, **({"unstable": unstable} if unstable else {})}
    if found["result"] == BEHAVIOUR_CHANGED:
        found["detail"] = (f"passes at the base commit and on the patch, and observes {len(kept)} input(s) differently"
                           + (f"; {len(unstable)} other(s) are unstable at the base commit" if unstable else ""))
    return found


def classify(intent: str, on_patch: dict, at_base: dict | None) -> dict:
    """One check's result from its two runs (``reading``) and its intent (plan rule 3): ``{result, detail}``, with a
    ``note`` or the probe's ``differences`` where they apply."""
    # An absent dependency is attributable to the change only when the other tree actually
    # loaded that exact module from its own code. A path in the patch alone supplies no authority.
    if at_base is not None:
        on_patch, at_base = (_owned_dependency_change(on_patch, at_base),
                             _owned_dependency_change(at_base, on_patch))
    for where, found in (("on the patch", on_patch), ("at the base commit", at_base)):
        if found is not None and found.get("reason") in ("environment", "check_error"):
            return {"result": CHECK_ERROR, "reason": found["reason"], "detail": f"{where}: {found['detail']}"}
    if on_patch["result"] == "error":
        return {"result": CHECK_ERROR, "detail": f"on the patch: {on_patch['detail']}"}
    if intent == "preserve":
        for where, found in (("on the patch", on_patch), ("at the base commit", at_base)):
            if found is not None and found.get("collection") and not _to_a_result(found):
                return {"result": CHECK_ERROR, "detail": f"{where}: it could not be collected for a reason G6 cannot "
                        f"place in the repository's own code: {found['detail']}"}
    if intent == "change" and on_patch["result"] == "failed":
        # review 1: what the change must bring fails on the patch, whatever the base gives (a new function cannot
        # even be imported there); the base result is detail only
        if on_patch.get("collection") and on_patch["verdict"] != repo_tests.FAILED:
            return {"result": CHECK_ERROR, "detail": "on the patch: it could not be collected for a reason G6 places "
                                                     "outside the repository's own code (a module this environment "
                                                     f"lacks, say), so it says nothing of the change: "
                                                     f"{on_patch['detail']}"}
        base = (f"at the base commit it {'passed' if at_base['result'] == 'passed' else 'gave ' + at_base['result']}"
                f" ({at_base['detail']})" if at_base else "it was not run at the base commit")
        return {"result": UNCONFIRMED_FAILURE, "detail": f"fails on the patch ({on_patch['detail']}); {base}"}
    if at_base is None or at_base["result"] == "error":
        return {"result": CHECK_ERROR,
                "detail": "at the base commit: " + (at_base["detail"] if at_base else "it did not run")}
    patch, base = on_patch["result"], at_base["result"]
    if patch == base == "passed":
        differences = _differences(at_base.get("observations"), on_patch.get("observations"))
        if differences:
            return {"result": BEHAVIOUR_CHANGED, "differences": differences,
                    "detail": f"passes at the base commit and on the patch, and observes {len(differences)} input(s) "
                              "differently"}
        found = {"result": NOT_REFUTED, "detail": "passes at the base commit and on the patch"}
        if intent == "change":
            found["note"] = "does not exercise the change: it passes at the base commit too"
        return found
    if intent == "change":   # it passes on the patch and fails at the base commit: what the change should do
        return {"result": NOT_REFUTED, "detail": "fails at the base commit and passes on the patch"}
    if patch == "failed" and base == "passed":
        return {"result": COUNTEREXAMPLE,
                "detail": f"passes at the base commit and fails on the patch ({on_patch['detail']})"}
    if patch == "failed":
        return {"result": FAILS_ON_BASE_TOO, "detail": f"fails at the base commit ({at_base['detail']}) and on the "
                                                       f"patch ({on_patch['detail']})"}
    return {"result": NOT_REFUTED, "detail": "fails at the base commit and passes on the patch",
            "note": "it fails at the base commit, so it does not describe behaviour the base commit had"}


def _owned_dependency_change(missing: dict, other: dict) -> dict:
    names = missing.get("unresolved_imports", [])
    if (missing.get("result") != "failed"
            or missing.get("verdict") not in ("collection_error", repo_tests.FAILED) or not names):
        return missing
    loaded = other.get("loaded_inside", {})
    owned = []
    for name in names:
        relative = loaded.get(name)
        if not relative:
            # Frozen IMPORT_FROM can name either a submodule or an export from
            # a deleted initializer. The surviving namespace has no origin;
            # only this pair's own deletion can attribute the latter case.
            # Search supplies an exact delta; report pairs use the owned
            # counterpart load, vetoed by their source inventory when supplied.
            parent, _, _ = name.rpartition(".")
            initializer = loaded.get(parent)
            changed = missing.get("absent_changed_paths")
            if (isinstance(initializer, str) and initializer.endswith("/__init__.py")
                    and (changed is None or initializer in changed)):
                name, relative = parent, initializer
        if not isinstance(relative, str) or not relative:
            owned.append(False)
            continue
        path = PurePosixPath(relative.replace("\\", "/"))
        parts = tuple(part.casefold() for part in path.parts)
        if (path.is_absolute() or ":" in relative or ".." in parts or not parts
                or repo_tests._THEIRS.intersection(parts) or parts[0] in repo_tests._ENVIRONMENTS):
            owned.append(False)
            continue
        # The loaded path must be a candidate for this complete dotted name on
        # the run's repository import path. A different import path is not a deletion.
        module = PurePosixPath(*name.split("."))
        roots = missing.get("import_path", ["."])
        candidates = {str(PurePosixPath(root) / candidate) for root in roots
                      for candidate in (str(module) + ".py", str(module / "__init__.py"))}
        identity = os.path.normcase(str(path))
        if identity not in {os.path.normcase(candidate) for candidate in candidates}:
            return {**missing, "result": "error", "reason": "check_error"}
        # Production search has the parent's exact diff, including rename sources.
        # Standalone report pairs also check their pre-run source inventories.
        changed = missing.get("absent_changed_paths")
        sources = missing.get("python_sources")
        if (changed is not None and identity not in {os.path.normcase(p) for p in changed}
                or sources is not None and relative in sources):
            return {**missing, "result": "error", "reason": "check_error"}
        owned.append(True)
    if not all(owned):
        if any(owned):
            return {**missing, "result": "error", "reason": "check_error"}
        return missing
    if other.get("result") != "passed" or other.get("verdict") != repo_tests.PASSED:
        return missing
    return {**{key: value for key, value in missing.items() if key != "reason"},
            "result": "failed", "repository_dependency_change": True}


def _import_path_delta(change: repo_tests.Change) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Parent-computed removed/added paths among the diff's files (renames include both).

    Change.before/after hold test text only. Source membership must come from
    the base tree and the current disk, without executing either tree's code.
    """
    base = set(repo_tests._paths(repo_tests._git(change.repo, "ls-tree", "-r", "-z", "--name-only",
                                                change.base_commit)))
    removed, added = [], []
    for name in change.files:
        if name in change.unseen or name in change.outside_links:
            continue
        path = repo_tests._disk(change.repo, name)
        if path is None:
            continue
        if name in base and not repo_tests._exact_path_exists(path, change.repo):
            removed.append(name)
        elif name not in base and path.is_file():
            added.append(name)
    return tuple(removed), tuple(added)


@dataclass
class Search:
    """What the stage did: each check's activity, the reasons and next actions its findings give, the findings with
    their reproductions, and the questions (ranked and cut to ``MAX_QUESTIONS`` by ``completion``)."""
    activities: list[dict] = field(default_factory=list)
    reasons: list[tuple[str, str]] = field(default_factory=list)
    next_actions: list[str] = field(default_factory=list)
    defects: list[dict] = field(default_factory=list)
    questions: list[dict] = field(default_factory=list)
    # Private Python execution records, deliberately excluded from completion's wire fields.
    outcomes: list[tuple] = field(default_factory=list)
    notes: list[dict] = field(default_factory=list)
    # Bind a reading to its check object, never to the caller's chosen id.
    checked: list[tuple[ProposedCheck, dict]] = field(default_factory=list)


@dataclass(frozen=True)
class Origin:
    """Where a check ``search`` runs came from: by default a caller's free-form proposal; or a template instance G6
    compiled from the caller's bindings (``g6.harness.verification_templates``), which names its ``template``, says so
    in its activity, its reasons and its reproduction's caution, and, for a differential instance that keeps behaviour
    (``refuted_by_difference``), reads a difference between its observations as a counterexample."""
    activity: str = "proposed check"
    proposed_by: str = PROPOSED_BY
    about: dict = field(default_factory=dict)
    label: str = "proposed"
    unconfirmed: str = "the caller proposed it, a proposed check decides no requirement"
    caution: str = CAUTION
    template: str = ""
    refuted_by_difference: bool = False
    #: A replay of a formal trace (``g6.harness.verification_formal``): its observations are read whether it passed or
    #: failed; it runs on the patch only (an instance whose intent is change); and ``judge`` classifies it from its two
    #: readings instead of ``classify``.
    keep_observations: bool = False
    patch_only: bool = False
    judge: Callable[[str, dict, dict | None], dict] | None = None
    #: The template instance a compiled check came from, in its request form (``{template, requirement_id, intent,
    #: bindings}``): a finding's replay names it, so the replay compiles and judges it as the template does.
    instance: dict | None = None
    #: Retention binds the record G6 restored, including its source bytes; an id grants no origin.
    retained_check: ProposedCheck | None = None
    retained_digest: str = ""
    note_only: bool = False


FREE_FORM = Origin()
#: Why a patch-only check has no run at the base commit.
PATCH_ONLY = "an instance whose intent is change is replayed on the patch only"


def _origin(one: ProposedCheck, origins: dict[str, Origin] | None) -> Origin:
    origin = (origins or {}).get(one.id, FREE_FORM)
    if origin.label == 'retained' and (one is not origin.retained_check or
                                      digest(one.model_dump()) != origin.retained_digest):
        raise ValueError("a retained origin belongs only to its restored check record")
    return origin


def _activity(one: ProposedCheck, placed: str, origin: Origin = FREE_FORM) -> dict:
    from g6.harness import behaviour_runner

    node = _node(one, placed)
    return behaviour_runner.Activity({"activity": origin.activity, "check": one.id, "requirement": one.requirement_id, "intent": one.intent,
            "provenance": PROPOSED, "proposed_by": origin.proposed_by, "file": one.file, "placed": placed, "node": node,
            "sha256": _sha(one.source), "runs": [], "seconds": 0.0, "model_calls": 0, **origin.about})


def not_run(checks: list[ProposedCheck], placed: dict[str, str], why: str,
            origins: dict[str, Origin] | None = None) -> Search:
    """The stage, not run: every check listed as skipped, with why."""
    listed = [(one, {**_activity(one, placed[one.id], _origin(one, origins)),
                     "result": "skipped", "reason": _module_reason(why, _origin(one, origins))}) for one in checks]
    return Search(activities=[activity for _, activity in listed], checked=listed)


def _module_reason(reason: str, origin: Origin) -> str:
    """Keep the absent legacy guard visible even when no replay is started."""
    missing = origin.about.get('missing_modules')
    return ((reason + '; ' if reason else '') + 'exercised module gone: ' + ', '.join(missing)
            if missing else reason)


def _repository_noncollection(found: dict) -> bool:
    """Retained applicability only, never defect evidence: a repository collection failure.

    The runner resolves import ownership while the tested tree still exists. Keep that tree's verdict: looking
    up a base error in the patch can borrow a module added by the patch. A collection_error, including a legacy
    bare 'cannot import name', supplies no repository authority. Errors (guarded loading and boundary refusals
    included) can never establish staleness. The shortened display detail is never an ownership decision.
    """
    return (found.get('result') == 'failed' and not found.get('reason')
            and bool(found.get('collection')) and _to_a_result(found))


def _legacy_base_failure(base: dict | None, patch: dict) -> bool:
    """A short legacy base diagnostic can retain a failed-body comparison, never establish stale.

    Named dependencies, origins, custody diagnostics and any second collection failure are excluded.
    """
    return bool(base is not None and base.get("result") == "failed" and base.get("collection")
                and base.get("verdict") == "collection_error" and patch.get("result") == "failed"
                and patch.get("verdict") == repo_tests.FAILED and not patch.get("collection")
                and re.fullmatch(r"could not be collected: ImportError: cannot import name (?:[A-Za-z_]\w*|'[A-Za-z_]\w*')",
                                 base.get("detail", "")))


def _summary(found: dict) -> dict:
    """A run as its activity lists it: its result, and the interpreter, boundary and import path it ran with."""
    return {key: found[key] for key in ("result", "verdict", "detail", "seconds", "tree_digest", *RAN_WITH)
            if key in found}


def _bound(left: float) -> int:
    return max(1, int(min(RUN_S, left)))


def search(change: repo_tests.Change, checks: list[ProposedCheck], placed: dict[str, str], *, deadline: float,
           artifact: str, origins: dict[str, Origin] | None = None, roots: tuple[str, ...] = (),
           select: bool = False, before: dict[str, str] | None = None,
           attempts: Callable[[], bool] | None = None, attempt_s: float = RUN_S) -> Search:
    """Run each proposed check on the patch and at the base commit (``_run_check``, with the review's import
    ``roots``), classify it, and say what it found; the stage stops when the review's deadline would be passed.
    ``origins``: the checks G6 compiled from template instances, by id (the others are free-form proposals).

    ``select``: run the checks in the experiment selector's order (``verification_controller.order_checks``) instead
    of the order given. It is off by default, ``search_config`` has no key for it and no review sets it: Gate C (V11)
    must show the selector helps before any caller does."""
    if len({one.id for one in checks}) != len(checks):
        raise ValueError("proposed and retained check ids must be unique")
    admitted_origins = {one.id: _origin(one, origins) for one in checks}
    done = Search()
    # Execution records remain private to this invocation, never filled from tool arguments.
    observed_runs = {}
    import_deltas = None
    budget_exhausted = False
    exhausted_reason = OUT_OF_TIME
    reuse_held = ''
    rooted = {"roots": tuple(roots)} if roots else {}
    if select:
        checks = verification_controller.order_checks(
            checks, patch_only=lambda ident: admitted_origins[ident].patch_only)

    def read(at_base: bool) -> dict | None:
        nonlocal budget_exhausted, exhausted_reason, reuse_held, import_deltas
        from g6.harness.session_frame import check_observer

        kind = ("retained" if origin.label == "retained" else "formal_replay" if origin.keep_observations
                else "template" if origin.template else "suite")
        observed = check_observer(change.repo, [node], side="base" if at_base else "patch", kind=kind,
                                  check_sha256=_sha(one.source))
        if attempts is not None and not attempts():
            budget_exhausted, exhausted_reason = True, "budget"
            return None
        if origin.label == 'retained':
            from g6.harness.outcome_history import learning_reason

            reuse_held = reuse_held or learning_reason()
            if reuse_held:
                return None
        # A free-form check runs on the bound bytes only to attribute a reading (``attribution_only``); its
        # ordinary run and result stay as they were when nothing was bound.
        attributing = (before is not None and not origin.template and not origin.note_only
                       and isinstance(before, ExecutionSnapshot))
        bound = before is not None and (origin.template == 'differential.v1' or origin.note_only or attributing)
        ran = _run_check(change, activity["placed"], one.source, node, at_base=at_base,
                         timeout_s=(max(0.001, min(attempt_s, deadline - _clock())) if origin.note_only
                                    else min(attempt_s, _bound(deadline - _clock()))), **rooted,
                         **({'artefact': before, **({'attribution_only': True} if attributing else {})}
                            if bound else {}))
        if attributing and 'g6_observation' not in ran:
            record = ran.pop('execution_artifact', None)
            if record or at_base:
                activity.execution_artifacts.append(record or {'base_commit': change.base_commit})
        run_seconds.append(float(ran.get("seconds") or 0.0))
        observed(ran)
        observed_runs[at_base] = ran
        if origin.note_only:
            activity.probe_runs.append({"on": "base" if at_base else "patch", "raw": ran})
        found = _guarded(change, ran, reading(ran, node))
        if found.get("unresolved_imports") and isinstance(change, repo_tests.Change):
            # Compute only when relevant. The inverse delta preserves restoration.
            if import_deltas is None:
                import_deltas = _import_path_delta(change)
            found["absent_changed_paths"] = import_deltas[1 if at_base else 0]
        run_seconds[-1] = float(found.get("seconds", run_seconds[-1]))
        if origin.template == "differential.v1":   # the binding as the run's reading read it from its record
            activity.owned_runs.append(found.get("owned_probe") is True and bool(found.get('execution_artifact')))
            if found.get('execution_artifact'):
                activity.execution_artifacts.append(found['execution_artifact'])
        if origin.keep_observations and found["result"] == "failed":   # a replay says which traces broke
            found = {**found, "observations": repo_tests.read_report(ran).wire().get("probe_observations")}
        return found

    for one in checks:
        observed_runs.clear()
        run_seconds = []
        origin = admitted_origins[one.id]
        activity = _activity(one, placed[one.id], origin)
        if origin.note_only:
            activity["note_only"] = True
            activity.probe_runs = []
        done.activities.append(activity)
        done.checked.append((one, activity))
        if budget_exhausted or deadline - _clock() < 2 * MIN_RUN_S:
            budget_exhausted = True
            reason = (f"{reuse_held} {exhausted_reason}"
                      if origin.label == 'retained' and reuse_held else exhausted_reason)
            activity.update(result="skipped", reason=_module_reason(reason, origin))
            continue
        node = activity["node"]
        try:   # what G6's own reading of the runs raises is this check's error, never the review's (review I2)
            # a retained check is run at the base first, unless its own judging has no base run (patch_only)
            retained_base = read(at_base=True) if origin.label == 'retained' and not origin.patch_only else None
            if origin.label == 'retained' and reuse_held:
                activity.update(result='skipped', reason=reuse_held)
                continue
            if retained_base is not None:
                activity['runs'].append({'on': 'base commit', **_summary(retained_base)})
                if deadline - _clock() < MIN_RUN_S:
                    activity.update(result='skipped', reason=OUT_OF_TIME, seconds=retained_base.get('seconds', 0))
                    continue
            on_patch = read(at_base=False)
            if on_patch is None:
                if origin.label == 'retained' and reuse_held:
                    activity.update(result="skipped", reason=reuse_held)
                else:
                    budget_exhausted = True
                    activity.update(result="skipped", reason="budget")
                continue
            activity["runs"].append({"on": "patch", **_summary(on_patch)})
            both_uncollected = (retained_base is not None and retained_base.get('collection')
                                and on_patch.get('collection'))
            if (both_uncollected and _repository_noncollection(retained_base)
                    and _repository_noncollection(on_patch)):
                # One the base cannot collect still runs on the patch (a check of an API the change adds); one
                # neither tree can collect in repository code no longer applies. Environment failures and
                # guarded loading errors say nothing about applicability, even if they keep collection flags.
                activity.update(result='stale', reason='retained check no longer imports or applies at the base '
                                'or on the patch', seconds=round(sum(run.get('seconds', 0.0)
                                                                     for run in activity['runs']), 3))
                continue
            at_base, skip = None, ""
            if retained_base is not None:
                at_base = retained_base
            elif origin.patch_only:
                skip = PATCH_ONLY
            elif deadline - _clock() < MIN_RUN_S:   # a patch run that errored is run at the base too (B2)
                skip = OUT_OF_TIME
            else:
                at_base = read(at_base=True)
                if at_base is None:
                    budget_exhausted, skip = True, "budget"
                else:
                    activity["runs"].append({"on": "base commit", **_summary(at_base)})
            if skip:
                activity["runs"].append({"on": "base commit", "result": "skipped", "reason": skip})
            if both_uncollected:
                verdict = {'result': CHECK_ERROR,
                           'detail': f"at the base commit: {retained_base['detail']}; on the patch: {on_patch['detail']}",
                           'reason': ('environment' if on_patch.get('reason') == retained_base.get('reason')
                                      == 'environment' else 'check_error')}
            elif origin.label == "retained" and _legacy_base_failure(at_base, on_patch):
                verdict = {"result": FAILS_ON_BASE_TOO,
                           "detail": f"fails at the base commit ({at_base['detail']}) and on the patch "
                                     f"({on_patch['detail']})"}
            else:
                verdict = origin.judge(one.intent, on_patch, at_base) if origin.judge else classify(one.intent, on_patch,
                                                                                                     at_base)
            if verdict.get("differences") and not origin.judge:   # review I6: the base commit observed again
                again = read(at_base=True) if deadline - _clock() >= MIN_RUN_S else None
                repeat_held = reuse_held if origin.label == 'retained' else ''
                activity["runs"].append({"on": "base commit, again", **(_summary(again) if again else {
                    "result": "skipped", "reason": repeat_held or (exhausted_reason if budget_exhausted else OUT_OF_TIME)})})
                if again is None and repeat_held:
                    verdict = {"result": "skipped", "reason": repeat_held,
                               "detail": NOT_REPEATED.format(why=repeat_held)}
                else:
                    verdict = _stable(verdict, at_base, {"result": "skipped", "detail": "budget"}
                                      if again is None and exhausted_reason == "budget" else again)
            if skip == OUT_OF_TIME and verdict["result"] == CHECK_ERROR and on_patch["result"] != "error":
                # only where the base run would have decided the result
                verdict = {"result": CHECK_ERROR, "detail": f"its run at the base commit was not started: {OUT_OF_TIME}"}
            if origin.refuted_by_difference and verdict["result"] == BEHAVIOUR_CHANGED:
                # the differential rule: the instance declares this behaviour must not change, so a difference refutes
                verdict = {"result": COUNTEREXAMPLE, "differences": verdict["differences"],
                           "detail": f"observes {len(verdict['differences'])} input(s) differently at the base commit "
                                     "and on the patch, where the instance declares that behaviour must not change"}
            activity.update(verdict)
            activity["seconds"] = round(sum(run.get("seconds", 0.0) for run in activity["runs"]), 3)
            _found(done, one, activity, on_patch, at_base, verdict, artifact, change.base_commit, origin)
            done.outcomes.append((one, node, observed_runs.get(False, {}), observed_runs.get(True),
                                  verdict['result'], 'retained' if origin.label == 'retained' else
                                  'template' if origin.template else origin.label,
                                  origin.refuted_by_difference))
        except (component_process.ExecutionInterrupted, component_process.ContainmentFailure, repo_tests.RepoRefused):
            raise   # an operator stop, unconfirmed cleanup or a refusal (no boundary) still reaches the door
        except Exception as exc:
            if not origin.note_only:
                # 070c9285's local `stopped` boolean raised here. Preserve that stage output for ordinary checks.
                raise TypeError("'bool' object is not callable") from exc
            activity.update(result="error", reason=stopped(exc), stopped=f"the check {one.id}")
            if origin.note_only:
                done.notes.append({"check": one.id, "template": origin.template, "result": "error",
                                   "detail": activity["reason"]})
        finally:
            if origin.about.get('missing_modules'):
                activity['reason'] = _module_reason(activity.get('reason', ''), origin)
            # Skips and propagated stops still report the time of every run that returned.
            activity["seconds"] = round(sum(run_seconds), 3)
    return done


def attributed(activity: dict, artifact: str) -> bool:
    """Whether the runs deciding a check are shown to be on the reviewed bytes: the run's own record of the copy it ran
    in (``_run_check``'s ``execution_artifact``, made only when the copy's files were the bytes bound before anything
    ran and the run began on that copy) names the reviewed artifact's digest. No record, or another digest, is False:
    attribution is shown, never assumed (the review of wire-diagnose, 3). A base-dependent classification also needs
    the exact proposed source at the base; a change check's ordinary pass or failure needs only the patch record.
    Preserve readings and observation differences still need both records."""
    runs = getattr(activity, "execution_artifacts", None) or []
    if not runs or any(not isinstance(run, dict) for run in runs):
        return False
    needs_base = activity.get('result') != UNCONFIRMED_FAILURE and not (
        activity.get('intent') == 'change' and activity.get('result') == NOT_REFUTED)
    if not needs_base:
        runs = [run for run in runs if not run.get('base_commit')]
    return (all(run.get("artifact_digest") == artifact for run in runs)
            and any(not run.get('base_commit') for run in runs)
            and (not needs_base or any(run.get('base_commit') for run in runs)))


#: Pool compatibility's guard (``patch_review._loaded_elsewhere``), as a check's run reads it.
LOADED_ELSEWHERE = ("the run loaded changed code from outside the tree it tested, or cannot say what it loaded ({}), "
                    "so its result says nothing about the patch: name the folder that holds the package in "
                    "import_roots, or install the repository in editable mode, and review again")


def _guarded(change: repo_tests.Change, ran: dict, found: dict) -> dict:
    """A run's reading (``reading``), or an error when the run loaded a module the change touches from outside the
    tree it tested (an installed copy), or cannot say what it loaded: it tested code the patch did not change."""
    if "g6_observation" in ran:
        return found  # the G6 runner resolves the entry point in the copy, without installed repository code
    elsewhere = _loaded_elsewhere(change, ran)
    if not elsewhere:
        return found
    return {key: value for key, value in found.items() if key != "observations"} | {
        "result": "error", "detail": LOADED_ELSEWHERE.format(elsewhere)}


#: What a differential counterexample is, in its reason, and how its reproduction is read.
DIFFERS = ("observes behaviour that differs between the base commit and the patch, which the instance declares must "
           "not change")
COMPARE = ("the check passes on both trees: run it on each and compare the G6-OBSERVATION lines it prints (it prints "
           "them inside capsys.disabled, so they reach the output); the differences are listed here")


def _found(done: Search, one: ProposedCheck, activity: dict, on_patch: dict, at_base: dict | None, verdict: dict,
           artifact: str, base_commit: str, origin: Origin = FREE_FORM) -> None:
    """A finding's reason, reproduction and next action; a question for a check that fails at the base commit too or a
    probe whose observations differ."""
    if origin.note_only:
        node = activity["node"]
        done.notes.append({"check": one.id, "template": origin.template, **verdict,
                           "patch": on_patch, "base": at_base,
                           "reproduction": {**reproduce(node, on_patch),
                               "at_base_command": reproduce(node, at_base or {})["command"],
                               "node": node, "artifact_digest": artifact, "base_commit": base_commit,
                               "approximate": origin.template == "differential.v1"}})
        return
    result, about = verdict["result"], f"{one.id} ({origin.label} for {one.requirement_id}, intent {one.intent})"
    if at_base is not None:
        on_patch = _owned_dependency_change(on_patch, at_base)
    if result == CHECK_ERROR and verdict.get("reason") == "environment":
        done.reasons.append(("environment", f"{about}: {verdict['detail']}"))
    if result in REASONS:
        node = activity["node"]
        reproduction = {"check": one.id, "file": activity["placed"], "text": one.source, "sha256": activity["sha256"],
                        "node": node, **reproduce(node, on_patch), "how": HOW, "caution": origin.caution,
                        "patched_tree_digest": on_patch["tree_digest"],
                        "base_tree_digest": at_base["tree_digest"] if at_base else "",
                        "artifact_digest": artifact, "base_commit": base_commit,
                        "on_patch": f"{on_patch['result']}: {on_patch['detail']}",
                        "at_base": f"{at_base['result']}: {at_base['detail']}" if at_base else "not run"}
        if at_base is not None:
            reproduction["at_base_command"] = reproduce(node, at_base)["command"]
        if origin.template:
            reproduction["template"] = origin.template
        if "differences" in verdict:
            reproduction.update(differences=verdict["differences"], compare=COMPARE)
        shape = verdict.get("shape") or (DIFFERS if "differences" in verdict else SHAPE[result])
        # review 10: in G6's own words only; what the check printed or failed with stays in assessment.completion
        said = "observed" if "differences" in verdict else "failed with"
        done.reasons.append((REASONS[result], f"{about}: {shape}; unconfirmed: {origin.unconfirmed}, and what it "
                                              f"{said} is in assessment.completion"))
        done.defects.append({"check": one.id, "requirement": one.requirement_id, "provenance": PROPOSED,
                             "result": result, "code": REASONS[result], "detail": verdict["detail"],
                             "reproduction": reproduction, "evidence_class": evidence_class(on_patch),
                             **({"template": origin.template} if origin.template else {}),
                             **({"template_instance": origin.instance} if origin.instance else {})})
        done.next_actions.append(
            f"{about}: {result.replace('_', ' ')}, not confirmed. To reproduce it, copy the tree without its .git "
            f"folder, write the check's text (sha256 {activity['sha256']}) to {activity['placed']}, and run "
            f"{reproduction['command']} from the copy's top folder; the text and the digests of the trees it ran on "
            f"are in assessment.completion.defects_reproduced. {origin.caution}")
    elif result == CHECK_ERROR and not _to_a_result(on_patch) and at_base is not None and _to_a_result(at_base):
        # reviewer B's B2: an error on the patch alone may be the patch's doing (code that raises what a refused access
        # raises), so it is compared with the base commit's result and never read as nothing
        said = f"{about}: {ERROR_ON_PATCH_SAID.format(base=at_base['result'])}"
        done.reasons.append((ERROR_ON_PATCH, said))
        done.next_actions.append(f"{said}. Read what it errored with in assessment.completion.activities, and run it "
                                 f"on the patch yourself to see why. {origin.caution}")
    elif result == BEHAVIOUR_CHANGED:
        first = verdict["differences"][0]
        more = len(verdict["differences"]) - 1
        done.questions.append({
            "check": one.id, "requirement": one.requirement_id, "intent": one.intent, "result": result,
            "question": f"For input {first['input']} the base commit's code gives {first['base']} and the patch gives "
                        f"{first['patch']}"
                        + (f" ({more} more input(s) differ)" if more else "")
                        + f", observed by {about}. Which is intended for {one.requirement_id}?",
            "behaviours": {"differences": verdict["differences"]}})
    elif result == FAILS_ON_BASE_TOO:
        done.questions.append({
            "check": one.id, "requirement": one.requirement_id, "intent": one.intent, "result": result,
            "question": f"{about} fails at the base commit ({at_base['detail']}) and on the patch "
                        f"({on_patch['detail']}). Does what it expects describe the behaviour {one.requirement_id} "
                        "asks to keep, or is the check wrong?",
            "behaviours": {"base": at_base["detail"], "patch": on_patch["detail"]}})


#: Reviewer B's B2: a check that ends in a check error on the patch but runs to a result at the base commit, the
#: reason it gives (stage ``evidence``) and what it says, in G6's own words.
ERROR_ON_PATCH = "check_error_on_patch"
ERROR_ON_PATCH_SAID = ("ends in a check error on the patch but {base} at the base commit, and G6 cannot tell an access "
                       "the boundary refused from a patch that makes the check error, so it is not compared")


def _to_a_result(found: dict) -> bool:
    """Whether a run's reading (``reading``) ran to a pass or a failure, the check's own file failing to collect in the
    repository's own code included; a collection that failed outside it (a module this environment lacks) is not one."""
    if found.get("repository_dependency_change"):
        return found["result"] == "failed"
    return (found["result"] in ("passed", "failed") and not found.get("unresolved_imports")
            and not (found.get("collection") and found.get("verdict") != repo_tests.FAILED))


def annotate(evaluated: list[dict], done: Search) -> None:
    """Each requirement a proposed check names gets the checks and their results, and how many did not refute it.
    Its status is left as its stated checks made it."""
    for req in evaluated:
        mine = [a for a in done.activities if a["requirement"] == req["id"] and not a.get("note_only")]
        if not mine:
            continue
        req["proposed_checks"] = [{"id": a["check"], "intent": a["intent"], "result": a["result"]} for a in mine]
        clear = sum(a["result"] == NOT_REFUTED for a in mine)
        others = [f"{a['check']}: {a['result']}" for a in mine if a["result"] != NOT_REFUTED]
        req["proposed_note"] = (f"not refuted by {clear} proposed check{'' if clear == 1 else 's'}; a proposed check "
                                "never passes a requirement" + (f" ({', '.join(others)})" if others else ""))


# --- the search configuration -------------------------------------------------------------------------------------------

#: What ``search`` may set, and each setting's default: template instances run (``templates``; false runs free-form
#: checks only), and test adequacy is measured (``test_adequacy``, off unless asked: it adds mutation runs).
SEARCH_SETTINGS = {"templates": True, "test_adequacy": False}
#: The proposer's settings (``g6.harness.verification_proposer``): whether G6 asks a model for checks (``propose``,
#: off unless asked in an explicit ``search``; with no ``search`` the review turns it on when a model is available),
#: which configuration (``proposer``: ``templates_first``, or ``free_form`` alone), the model-call cap,
#: one call's limits on its request (characters) and its reply (tokens), and how much of the repository the context
#: holds (characters). Each limit is a whole number within ``PROPOSER_LIMITS``.
PROPOSER_FREE_FORM, PROPOSER_TEMPLATES_FIRST = "free_form", "templates_first"
PROPOSER_SETTINGS = {"propose": False, "proposer": PROPOSER_TEMPLATES_FIRST, "max_model_calls": 10,
                     "max_input_chars": 60_000, "max_output_tokens": 4_096, "max_context_chars": 24_000}
PROPOSER_LIMITS = {"max_model_calls": (1, 64), "max_input_chars": (2_000, 400_000), "max_output_tokens": (256, 32_000),
                   "max_context_chars": (1_000, 200_000)}


def search_config(value) -> dict:
    """``value`` (the review's ``search``) as its settings (``SEARCH_SETTINGS`` and ``PROPOSER_SETTINGS``, with their
    defaults), or a ``ValueError`` that says what is wrong; None gives the defaults."""
    settings = {**SEARCH_SETTINGS, **PROPOSER_SETTINGS}
    if value is None:
        return settings
    if not isinstance(value, dict):
        raise ValueError('search must be an object: {"templates": true or false, "test_adequacy": true or false, '
                         '"propose": true or false, ...}')
    unknown = [str(key)[:40] for key in value if key not in settings]
    if unknown:
        raise ValueError("search holds setting(s) G6 does not have: " + ", ".join(unknown) + " (it takes "
                         + ", ".join(settings) + ")")
    for key, given in value.items():
        if key == "proposer":
            if given not in (PROPOSER_TEMPLATES_FIRST, PROPOSER_FREE_FORM):
                raise ValueError(f"search.proposer must be {PROPOSER_TEMPLATES_FIRST} or {PROPOSER_FREE_FORM}")
        elif key in PROPOSER_LIMITS:
            low, high = PROPOSER_LIMITS[key]
            if type(given) is not int or not low <= given <= high:
                raise ValueError(f"search.{key} must be a whole number from {low} to {high}")
        elif not isinstance(given, bool):
            raise ValueError(f"search.{key} must be true or false")
    return {**settings, **value}


def shown_config(config: dict) -> dict:
    """The settings ``scope.search`` shows: the proposer's only when it was asked for, so a review without it reads as
    before."""
    return {key: value for key, value in config.items()
            if key in SEARCH_SETTINGS or (config.get("propose") and key in PROPOSER_SETTINGS)}


# --- test adequacy: mutants of the changed lines against each requirement's stated checks (report only) ------------------

#: At most this many changed files are mutated, and this many mutants of each (plan rule 7), by ``mutation_check``.
ADEQUACY_FILES = repo_tests.MUTATED_FILES
ADEQUACY_MUTANTS = mutation_check.MAX_MUTANTS
ADEQUACY_NOTE = ("reported only: it changes no outcome, and a mutant that survives may behave as the original does (an "
                 "equivalent change), so a survivor is a question about the checks, not a defect of the patch")
#: A stated check's verdicts on a mutant that say it caught the mutant.
_KILLED = frozenset({repo_tests.FAILED, "timed_out"})
#: The VS-3 review's fix pass, item 6: a changed file of more characters than this is left out of test adequacy, with
#: why. Making each mutant copies the file's whole syntax tree, so the work grows with the square of its size: a new
#: file of 450 lines (17,760 characters) took 41 seconds to mutate in G6's own process, and one of 900 lines 173. Below
#: the cap one step of that work takes well under a second, so the review's deadline, checked before each step, holds.
ADEQUACY_FILE_CHARS = 20_000
TOO_BIG = (f"{{rel}} holds {{size}} characters, more than the {ADEQUACY_FILE_CHARS} test adequacy mutates: making "
           "each mutant copies the whole file, so the work grows with the square of its size")
LINK_LEFT_OUT = "{rel} is a link to a path outside the repository, which G6 never reads in its own process"
MUTANTS_OUT_OF_TIME = "the review's time budget was spent while G6 made this file's mutants"


def _run_mutant(change: repo_tests.Change, rel: str, source: str, ids: list[str], timeout_s: int,
                roots: tuple[str, ...] = ()) -> dict:
    """``ids`` run confined, with no network, in a fresh scratch copy of the patched tree in which ``rel`` is imported
    from ``source`` (``repo_tests``'s mutant hook; the file is never written), as the stated checks run (the import
    ``roots``, ``G6_REPO_PYTHON``, ``G6_REPO_ENV``). A run no backend confines is not run."""
    deadline = time.monotonic() + timeout_s
    try:
        report: dict = {}
        with repo_tests.repository_copy(change.repo, deadline=deadline, report=report,
                                        base=change.base_commit) as copy:
            return repo_tests._run(copy, ids, roots=roots, timeout_s=timeout_s, network=False, mutant=(rel, source),
                                   copied=True, python=repo_tests.interpreter(change.repo), scratch_dir=copy.parent,
                                   deadline=deadline, require_isolation=True, links=report)
    except (component_process.ExecutionInterrupted, component_process.ContainmentFailure):
        raise
    except repo_tests.RepoRefused as exc:
        if exc.code == ISOLATION_UNAVAILABLE:
            return {"verdict": "refused", "said": "no operating-system boundary can confine it, so it was not run"}
        return {"verdict": "not_run", "said": str(exc)}
    except (OSError, repo_tests.CopyNotRun) as exc:
        return {"verdict": "not_run", "said": str(exc)}


def measure_adequacy(change: repo_tests.Change, requirements, norm: dict[str, str], verdicts: dict[str, dict], *,
                     deadline: float, base_seconds: float, skip: str = "",
                     roots: tuple[str, ...] = ()) -> tuple[list[dict], list[dict]]:
    """``assessment.completion.test_adequacy`` and its mutation runs, from what ran: for each requirement whose stated
    checks all passed on the patch, how many mutants of the changed lines (``mutation_check``'s operators, at most
    ``ADEQUACY_MUTANTS`` in each of at most ``ADEQUACY_FILES`` files) those checks killed and how many survived, each
    mutant run once against every such requirement's checks, confined; the mutants not run, with why. ``skip``: none
    is run, with that reason. It changes no outcome."""
    entries, measured = [], []
    for req in requirements:
        checks = list(dict.fromkeys(norm[raw] for raw in req.checks))
        why = skip or ("no stated check names it, so no check could fail a mutant" if not checks else
                       "its stated checks did not all pass on the patch, so a mutant they fail says nothing of them"
                       if any(verdicts[check]["verdict"] != "passed" for check in checks) else "")
        if why:
            entries.append({"requirement": req.id, "result": "not_run", "reason": why})
            continue
        entry = {"requirement": req.id, "checks": checks, "killed": 0, "survived": 0, "survivors": [],
                 "undecided": [], "skipped": [], "note": ADEQUACY_NOTE}
        entries.append(entry)
        measured.append(entry)
    if not measured:
        return entries, []
    ids = list(dict.fromkeys(check for entry in measured for check in entry["checks"]))
    activities = []

    def left_out(rel: str, why: str) -> None:
        for entry in measured:
            entry["skipped"].append({"file": rel, "mutant": "", "reason": why})

    for rel in change.outside_links:   # review M1: never read, as a copy never holds one
        if rel.endswith(".py"):
            left_out(rel, LINK_LEFT_OUT.format(rel=shown(rel)))
    files = [rel for rel in change.sources if repo_tests.changed_lines(change, rel)]
    for rel in files[ADEQUACY_FILES:]:
        left_out(rel, f"test adequacy mutates at most {ADEQUACY_FILES} changed files")
    for rel in files[:ADEQUACY_FILES]:
        text = (change.repo / rel).read_text(encoding="utf-8", errors="replace")
        if len(text) > ADEQUACY_FILE_CHARS:
            left_out(rel, TOO_BIG.format(rel=shown(rel), size=len(text)))
            continue
        lines = repo_tests.changed_lines(change, rel)
        try:   # the mutants are made in G6's own process, within the review's deadline (review I4)
            candidates = mutation_check.mutants(text, ADEQUACY_MUTANTS, lines, deadline=deadline, clock=_clock)
        except mutation_check.Unfinished:
            left_out(rel, MUTANTS_OUT_OF_TIME)
            continue
        except Exception as exc:   # RecursionError, MemoryError, any other: an activity's error (review I2)
            why = stopped(exc)
            activities.append({"activity": "mutation run", "file": rel, "mutant": "", "result": "error",
                               "reason": why, "stopped": f"test adequacy on {shown(rel)}", "seconds": 0.0, "model_calls": 0})
            left_out(rel, f"G6 could not make its mutants: {why}")
            continue
        runs: dict[str, dict] = {}
        why_stopped = [""]   # the guard's reason, for the mutants the check did not reach after it

        def run(source: str, timeout_s: int, rel: str = rel, runs: dict = runs,
                why_stopped: list = why_stopped) -> SimpleNamespace:
            ran = runs[source] = _run_mutant(change, rel, source, ids, timeout_s,
                                             **({"roots": tuple(roots)} if roots else {}))
            elsewhere = _loaded_elsewhere(change, ran)
            if elsewhere:   # the mutant in the copy's file was never loaded: no result, and why
                why_stopped[0] = LOADED_ELSEWHERE.format(elsewhere)
                ran = runs[source] = {"verdict": "not_run", "said": why_stopped[0]}
            executed = ran.get("verdict") in repo_tests.RAN
            return SimpleNamespace(execution_id="ran" if executed else "", passed=int(ran.get("passed") or 0),
                                   failed=int(ran.get("failed") or 0), not_passed=int(ran.get("not_passed") or 0),
                                   reason="" if executed else str(ran.get("verdict") or ""))

        record = mutation_check.check(text, run, budget_s=max(0.0, deadline - _clock()), base_duration_s=base_seconds,
                                      limit=ADEQUACY_MUTANTS, clock=_clock, lines=lines, candidates=candidates)
        for mutant in candidates:
            activity = {"activity": "mutation run", "file": rel, "mutant": mutant.describe(), "seconds": 0.0,
                        "model_calls": 0}
            activities.append(activity)
            ran = runs.get(mutant.source)
            if ran is None or ran.get("verdict") not in (*repo_tests.RAN, "timed_out"):
                reason = ((ran or {}).get("said") or why_stopped[0] or record["stopped"]
                          or "the mutation check stopped before it")
                activity.update(result="skipped", reason=reason)
                for entry in measured:
                    entry["skipped"].append({"file": rel, "mutant": mutant.describe(), "reason": reason})
                continue
            per = _verdicts(ids, ran)
            activity.update(result="ran", verdict=ran["verdict"], seconds=float(ran.get("seconds") or 0.0),
                            killed_for=[], survived_for=[])
            for entry in measured:
                states = [per[check]["verdict"] for check in entry["checks"]]
                if any(state in _KILLED for state in states):
                    entry["killed"] += 1
                    activity["killed_for"].append(entry["requirement"])
                elif all(state == repo_tests.PASSED for state in states):
                    entry["survived"] += 1
                    entry["survivors"].append({"file": rel, "mutant": mutant.describe()})
                    activity["survived_for"].append(entry["requirement"])
                else:
                    entry["undecided"].append({"file": rel, "mutant": mutant.describe(),
                                               "verdicts": dict(zip(entry["checks"], states))})
    return entries, activities


#: The patch review's tier 2 run of the tests that touch the changed modules (``patch_review._assess``).
_DERIVED_RUN = "tests that touch the changed modules"


def completion(evaluated: list[dict], receipts: list[dict], runs: list[dict], skipped: list[dict], defects: list[dict],
               done: Search | None, *, artifact: str, base_commit: str, templates=None,
               adequacy: tuple[list[dict], list[dict]] | None = None, stopped=(), proposals=None, investigation=()) -> dict:
    """``assessment.completion``, from what ran only (the module's rules). ``templates``: the review's prepared
    template instances (``verification_templates.Prepared``); ``adequacy``: test adequacy and its mutation runs;
    ``stopped``: each search stage that stopped on an error in G6's own work (``STOPPED``); ``proposals``: what the
    proposer did (``verification_proposer.Proposals``): its activities, its questions and every model request and
    reply (``model_exchanges``)."""
    tier_one = [found for found in receipts if found.get("tier") == 1]
    demonstrated = [{"requirement": req["id"], "text": req["text"], "kind": req["kind"],
                     "checks": [c["id"] for c in req["checks"]], "receipts": tier_one}
                    for req in evaluated if req["status"] == PASSED_ON_CHECKS]
    not_established = [{"requirement": req["id"], "text": req["text"], "kind": req["kind"], "reason": req["reason"],
                        "settle_by": req.get("suggested_test") or "make its stated checks run here to a pass",
                        **({"proposed_checks": req["proposed_note"]} if "proposed_note" in req else {})}
                       for req in evaluated if req["status"] == NOT_ESTABLISHED]
    stated = []
    for found in defects:
        named = found["code"] == "check_failed"
        reproduction = ({**found["reproduction"], "artifact_digest": artifact, "base_commit": base_commit}
                        if "reproduction" in found else   # a structural check's: the imports, read from the files
                        {"node": found["node"], **reproduce(found["node"], found.get("ran") or {}),
                         "on": "the working tree under review" + ("" if named else "; it passes at the base commit"),
                         "artifact_digest": artifact, "base_commit": base_commit})
        stated.append({"check": found["node"], "provenance": found.get("provenance") or ("stated" if named
                                                                                          else "derived"),
                       **({"contract_provenance": found["contract_provenance"]} if "contract_provenance" in found
                          else {}),
                       "requirements": ([found["requirement"]] if found.get("provenance") == "investigator" else
                                        [req["id"] for req in evaluated
                                         if any(c["id"] == found["node"] for c in req["checks"])]),
                       "code": found["code"], "detail": found["detail"], "reproduction": reproduction})
    proposed = [a for a in done.activities if not a.get("note_only")] if done else []
    structural = list(templates.structural) if templates is not None else []
    held_structural = [s for s in structural if s["activity"].get("note_only")]
    structural = [s for s in structural if not s["activity"].get("note_only")]
    held_activities = [a for a in [*(done.activities if done else []),
        *(templates.activities if templates is not None else [])] if a.get("note_only")]
    held_notes = list(done.notes if done else [])
    held_skips = [{"check": a["check"], "reason": a.get("reason", "not compared")} for a in held_activities
                  if a["result"] in ("error", "skipped", "refused")]
    probe_notes = {}
    if held_structural or held_notes or held_skips:
        from g6.harness import model_free_probes

        held_notes.extend(model_free_probes.structural_note(s) for s in held_structural)
        probe_notes = {"probe_notes": model_free_probes.ProbeNotes(held_notes, held_skips)}
    unconfirmed = [{"check": s["id"], "requirement": s["requirement"], "provenance": s["contract_provenance"],
                    "result": s["verdict"], "code": REASONS[COUNTEREXAMPLE], "detail": s["detail"],
                    "reproduction": {**s["reproduction"], "artifact_digest": artifact, "base_commit": base_commit}}
                   for s in structural if s["verdict"] == COUNTEREXAMPLE]
    preservation = [{"obligation": req["id"], "text": req["text"], "provenance": req["provenance"],
                     "status": req["status"], "stated_checks": [{"id": c["id"], "verdict": c["verdict"]}
                                                                for c in req["checks"]],
                     "proposed_checks": req.get("proposed_checks", [])}
                    for req in evaluated if req["kind"] == "preserve"]
    derived = next((run for run in runs if run["tier"] == 2 and run["check"] == _DERIVED_RUN), None)
    passed_over = next((s for s in skipped if s["tier"] == 2 and s["check"] == _DERIVED_RUN), None)
    preservation.append({"obligation": "the repository's tests that touch the changed modules",
                         "provenance": "repository_stated",
                         "result": derived["verdict"] if derived else f"not run: {passed_over['reason']}"
                         if passed_over else "not run",
                         "regressions": [d["node"] for d in defects if d["code"] == "derived_test_regressed"]})
    kinds = {req["id"]: req["kind"] for req in evaluated}
    preservation += [{"obligation": f"behaviour {a['requirement']} keeps, as {a['activity']} {a['check']} states it",
                      "provenance": PROPOSED, "check": a["check"], "result": a["result"]}
                     for a in proposed if a["intent"] == "preserve" and kinds.get(a["requirement"]) != "preserve"]
    preservation += [{"obligation": f"the layer rules of {s['activity'].get('contract_source') or 'its contract'}",
                      "provenance": s["contract_provenance"], "check": s["id"], "requirement": s["requirement"],
                      "result": s["activity"]["result"]} for s in structural]
    status = {req["id"]: req["status"] for req in evaluated}
    questions = sorted([*(done.questions if done else []), *(proposals.questions if proposals else []),
                        *(r for r in investigation if r["disposition"] == "question")],
                       # open obligations first, then behaviour to keep (safety); a run's question before a scenario
                       key=lambda q: (status.get(q["requirement"]) == PASSED_ON_CHECKS, q["intent"] != "preserve",
                                      q.get("result") == "scenario"))
    activities = [{"activity": "check run", "tier": run["tier"], "what": run["check"], "tests": run["tests"],
                   "provenance": run["provenance"], "result": run["verdict"], "seconds": float(run["seconds"] or 0.0),
                   "model_calls": 0} for run in runs]
    activities += [{"activity": "check run", "tier": s["tier"], "what": s["check"], "result": "skipped",
                    "reason": s["reason"], "seconds": 0.0, "model_calls": 0} for s in skipped]
    measured, mutations = adequacy or ([], [])
    # Learning replay metadata stays in Search, outside the released reply schema.
    findings = [{key: value for key, value in finding.items()
                 if key not in {"evidence_class", "template_instance"}} for finding in done.defects] if done else []
    return {"demonstrated": demonstrated, "not_established": not_established,
            "defects_reproduced": {"stated_and_repository_checks": stated,
                                   "proposed_checks": [*findings, *unconfirmed]},
            "preservation": preservation, "test_adequacy": list(measured), "open_questions": questions[:MAX_QUESTIONS],
            "activities": [*activities, *(proposals.activities if proposals else []), *proposed,
                           *((a for a in templates.activities if not a.get("note_only")) if templates is not None else ()),
                           *mutations, *stopped],
            **probe_notes,
            **({"model_exchanges": list(proposals.exchanges)} if proposals and proposals.built else {})}
