# SPDX-License-Identifier: Apache-2.0
"""The project-scoped workflow record (design 17.2 "The record"; 17.3 "Workflow data and consent").

``$G6_HOME/workflow/<project-id>/tasks/<task-id>/runs/<run-id>.jsonl`` holds one hash-chained file per run. Each
event carries its project, task, run and event identities, its sources and the provenance of the observation, the
baseline and artefact digests, references to the artefacts it speaks of, and what was and was not observed. An event
holds codes, counts, seconds, ids and digests. It never holds task text, patch text, test output or an answer's text:
those stay in the artefacts a ``Ref`` points to.

Identities: the project id is the hash in the consent ledger's ``repository:<hash>`` source for the same path; the
task id is ``question_store.task_identity``; a run id is minted (a uuid4) and bound to its origin in the run's first
entry, so a restart finds the same run and a second session is a second run; an event id is the digest of its run,
its kind and the id its origin gave it, so a retried call is one event.
"""
from __future__ import annotations

import errno
import math
import os
import re
import stat
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from g6.core.cloud_consent import repository_source, sha256
from g6.core.ledger import LedgerError, canonical, digest
from g6.core.storage import contained, plain_file, state_path
from g6.harness.confirmed_expectation import TIME_FORMAT
from g6.harness.workflow import policy
from g6.harness.workflow._store import (
    CODE, Chain, RecordOff, RecordUnreadable, _present, _settlement_seen, _settling, admit, on_disk, plain,
)
from g6.workforce.receipt_store import _locked

SCHEMA = "workflow.event.v1"
PROVENANCE = ("host_observed", "person_confirmed", "attributed_label", "model_inference", "rule_derived")
ORIGINS = ("loop_session", "review_job", "tool_calls")   # tool_calls: a task's calls that belong to no one review
REF_KINDS = ("review", "loop_state", "question", "receipt", "report")
TYPED_REF_KINDS = ("process_artifact", "inventory", "manifest", "calibration", "memory_entry", "candidate")
REF_KINDS += TYPED_REF_KINDS
RUN_STARTED = "run_started"
ANNOTATION_KINDS = ("annotation", "supersession")
MAX_TEXT = 200          # the longest string an event holds: a code, an id or a short label, never a document
MAX_ITEMS = 50
#: Names an event's data may not use: what they would hold belongs in the artefact a Ref points to.
TEXT_KEYS = frozenset({"text", "patch", "output", "answer", "task_text", "diff", "stdout", "stderr", "content",
                       "source", "report", "prompt"})
_HEX64, _HEX32 = re.compile(r"[0-9a-f]{64}\Z"), re.compile(r"[0-9a-f]{32}\Z")
_NAME = re.compile(r"[A-Za-z0-9_.:-]{1,200}\Z")
_FIELDS = ("project", "task", "run", "event_id", "kind", "at", "provenance", "sources", "baseline_sha256",
           "artifact_sha256", "refs", "observed", "missing", "data")


class EventRefused(ValueError):
    """An event the record does not take. The message says which rule, never the value."""


class ApprovalExists(EventRefused):
    """The receipt already has an approved event."""

    code = "G6_E_WORKFLOW_APPROVAL_EXISTS"

    def __init__(self) -> None:
        super().__init__(f"[{self.code}] a project can have only one approved event for a receipt")


class _InvalidApproval(EventRefused):
    """Use the typed writer's stable field-type refusal for an explicit invalid receipt."""

    code = "field_type"


class _EventIdConflict(EventRefused):
    """An approval identity cannot stand for different event bytes."""

    code = "G6_E_WORKFLOW_EVENT_ID_CONFLICT"


class _SessionHintUnreadable(RecordUnreadable):
    """The locator failed before the event append; an ordinary reservation may be withdrawn."""


def _check_approval_receipt(kind: str, data: Mapping) -> None:
    if kind == "candidate_approval" and "approval_sha256" in data:
        receipt = data["approval_sha256"]
        if type(receipt) is not str or not _HEX64.fullmatch(receipt):
            raise _InvalidApproval("an approval receipt is a non-empty SHA-256 id")


def _written_retry(entries: list[dict], event: Event) -> bool:
    for entry in entries:
        if entry["id"] == event.event_id:
            if (event.kind == "candidate_approval" or entry["kind"] == "candidate_approval") \
                    and canonical(entry["body"]) != canonical(event.to_body()):
                raise _EventIdConflict("an approval event id already names different bytes")
            return True
    return False


def legacy_project_id(repo: str | os.PathLike) -> str:
    """The repository id at 60e0fada, for removal only; never a consent or read fallback."""
    given = Path(repo)
    root = given.anchor if given.is_absolute() else Path.cwd()
    return sha256(os.path.normcase(str(contained(root, repo, refuse_links=True))))


class _ProjectId(str):
    """An ordinary source hash carrying the pre-upgrade hash only to local cleanup."""

    def __new__(cls, current: str, legacy: str):
        value = super().__new__(cls, current)
        value.legacy = legacy
        return value

    def __getnewargs__(self):
        return (str(self), self.legacy)


def cleanup_ids(project: str) -> tuple[str, ...]:
    """Current and pre-upgrade ids for a repository-bound deletion or expiry; no read uses this."""
    if isinstance(project, _ProjectId) and project.legacy != project:
        return (project, project.legacy)
    return (project,)


def project_id(repo: str | os.PathLike) -> str:
    """The project's id: the hash in ``cloud_consent.repository_source(repo)``, so consent and workflow mean one
    thing by "this repository". A second worktree of one repository is a second project.

    Limit: the exact-case upgrade re-keys workflow records, knowledge registrations and workflow grants; older
    records stay readable to deletion and expiry, not to new reads, and grants are asked again. Keep the returned
    id for cleanup: a serialized hash alone cannot recover the repository's pre-upgrade id.
    Folders whose paths differ only in case shared one pre-upgrade id, so deleting either one's record also removes
    that shared earlier record.
    """
    return _ProjectId(repository_source(repo).split(":", 1)[1], legacy_project_id(repo))


def workflow_source(project: str) -> str:
    """The consent source for everything the record holds about ``project``: its own grant, apart from the
    repository's."""
    if not isinstance(project, str) or not _HEX64.match(project):
        raise ValueError("a project id is the 64-hex hash project_id gives")
    return "workflow:" + project


def event_id(run: str, kind: str, native: str) -> str:
    return digest(["workflow.event", run, kind, native])


def now() -> str:
    return format_time(datetime.now(UTC))


def format_time(moment: datetime) -> str:
    """Canonical UTC components, including four year digits on every platform."""
    return (f"{moment.year:04d}-{moment.month:02d}-{moment.day:02d}T"
            f"{moment.hour:02d}:{moment.minute:02d}:{moment.second:02d}Z")


@dataclass(frozen=True)
class Ref:
    """A pointer to an artefact G6 already keeps: its kind, its id there, and the digest of what was read."""

    kind: str
    id: str
    sha256: str

    def __post_init__(self) -> None:
        if self.kind not in REF_KINDS or not isinstance(self.id, str) or not _NAME.match(self.id) \
                or not isinstance(self.sha256, str) or not _HEX64.match(self.sha256):
            raise EventRefused("a reference names a known kind, an id and a SHA-256")
        if self.kind in TYPED_REF_KINDS and not _HEX64.fullmatch(self.id):
            raise EventRefused("a new reference id is an opaque digest")


def _small(value: Any, depth: int = 0) -> bool:
    if value is None or isinstance(value, bool):
        return True
    if isinstance(value, int):
        return abs(value) < 2 ** 53
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, str):
        return len(value) <= MAX_TEXT
    if isinstance(value, (list, tuple)) and depth == 0:
        return len(value) <= MAX_ITEMS and all(_small(item, 1) for item in value)
    return False


def _names(values: Any, *, required: bool = False) -> bool:
    return isinstance(values, tuple) and (bool(values) or not required) and len(values) <= MAX_ITEMS \
        and all(isinstance(v, str) and _NAME.match(v) for v in values)


@dataclass(frozen=True)
class Event:
    project: str
    task: str
    run: str
    event_id: str
    kind: str
    at: str
    provenance: str
    sources: tuple[str, ...]
    baseline_sha256: str
    artifact_sha256: str
    refs: tuple[Ref, ...] = ()
    observed: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    data: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Raw observations may be constructed before append validates the
        # receipt. If another field already refuses construction, preserve the
        # receipt's stable refusal code rather than replacing it with that fault.
        try:
            self._validate()
        except EventRefused:
            if isinstance(self.data, Mapping):
                _check_approval_receipt(self.kind, self.data)
            raise

    def _validate(self) -> None:
        def hexes(pattern, *names):
            return all(isinstance(getattr(self, n), str) and pattern.match(getattr(self, n)) for n in names)
        if not hexes(_HEX64, "project", "task", "event_id") or not hexes(_HEX32, "run"):
            raise EventRefused("an event names its project, task, run and event by their ids")
        if not all(isinstance(getattr(self, n), str) and (not getattr(self, n) or _HEX64.match(getattr(self, n)))
                   for n in ("baseline_sha256", "artifact_sha256")):
            raise EventRefused("a baseline or artefact digest is a SHA-256, or empty when there is none")
        if not isinstance(self.kind, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", self.kind):
            raise EventRefused("an event's kind is a short lower-case name")
        try:
            parsed_at = datetime.strptime(self.at, TIME_FORMAT)
        except (TypeError, ValueError):
            raise EventRefused("an event's time is UTC, to the second") from None
        if not isinstance(self.provenance, str) or self.provenance not in PROVENANCE:
            raise EventRefused("an event has exactly one provenance: " + ", ".join(PROVENANCE))
        if not _names(self.sources, required=True):
            raise EventRefused("an event names at least one source; an observation with no source is not recorded")
        if not isinstance(self.refs, tuple) or not all(isinstance(ref, Ref) for ref in self.refs) \
                or len(self.refs) > MAX_ITEMS:
            raise EventRefused("an event's references are Ref records")
        if not _names(self.observed) or not _names(self.missing):
            raise EventRefused("what was and was not observed is listed by short names")
        if not isinstance(self.data, Mapping) or len(self.data) > MAX_ITEMS:
            raise EventRefused("an event's data is a small mapping")
        from g6.harness.workflow.typed_schema import REGISTRY, accepts, envelope_missing, validate

        typed = self.kind in REGISTRY and "w_version" in self.data
        if typed:
            _check_approval_receipt(self.kind, self.data)
        if typed and (validate(self.kind, self.data) or self.observed
                      or self.sources != (workflow_source(self.project),)
                      or format_time(parsed_at) != self.at
                      or any(name not in envelope_missing(self.kind) for name in self.missing)
                      or any(not accepts("H", ref.id) for ref in self.refs)):
            raise EventRefused("a typed event follows its closed data and envelope contract")
        for key, value in self.data.items():
            # Only registered source literals need an exception to the historical forbidden-name rule.
            registered = typed and type(self.data.get("w_version")) is int and self.data["w_version"] == 1 \
                and key in REGISTRY.get(self.kind, {}) and accepts(
                REGISTRY[self.kind][key], value)
            if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", key) or key in TEXT_KEYS:
                if not (key == "source" and registered):
                    raise EventRefused("an event's data uses short field names, and none that would hold text: "
                                       "task, patch, output and answer text stay in the artefact a reference points to")
            if not _small(value):
                # Receipts refused during construction have the same code as append's pre-store check.
                if key == "approval_sha256":
                    _check_approval_receipt(self.kind, self.data)
                raise EventRefused(f"an event's data holds codes, counts, seconds, ids and digests of at most "
                                   f"{MAX_TEXT} characters, never a document")
        object.__setattr__(self, "data", dict(self.data))

    def to_body(self) -> dict:
        body = {name: getattr(self, name) for name in _FIELDS}
        body.update(schema=SCHEMA, sources=list(self.sources), observed=list(self.observed),
                    missing=list(self.missing), refs=[[r.kind, r.id, r.sha256] for r in self.refs],
                    data={k: list(v) if isinstance(v, tuple) else v for k, v in self.data.items()})
        return body

    @classmethod
    def from_body(cls, body: Mapping) -> Event:
        try:
            if set(body) != {*_FIELDS, "schema"} or body["schema"] != SCHEMA:
                raise EventRefused("an entry of another schema")
            return cls(**{**{name: body[name] for name in _FIELDS}, "sources": tuple(body["sources"]),
                          "observed": tuple(body["observed"]), "missing": tuple(body["missing"]),
                          "refs": tuple(Ref(*ref) for ref in body["refs"])})
        except (TypeError, KeyError) as exc:
            raise EventRefused("an entry that does not read as an event") from exc


def _directory_entries(folder: Path) -> tuple[Path, ...]:
    """An unreadable inventory is unknown; only explicit name absence is empty."""
    try:
        info = os.lstat(folder)
    except OSError as failure:
        if failure.errno in (errno.ENOENT, errno.ENOTDIR):
            return ()
        raise RecordUnreadable("a record directory cannot be stated") from None
    if (not stat.S_ISDIR(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise RecordUnreadable("a record directory is not a directory")
    try:
        return tuple(folder.iterdir())
    except OSError:
        raise RecordUnreadable("a record directory cannot be read") from None


class ProjectRecord:
    """One project's record (the module's docstring). Reading creates nothing on disk."""

    def __init__(self, project: str) -> None:
        workflow_source(project)
        self.project = project
        for last in (False, False, True):
            try:
                self.root = state_path("workflow", project)
                break
            except ValueError:      # the state folder came into being between two looks at it: look again
                if last:
                    raise RecordUnreadable("G6's state folder could not be resolved") from None

    # -- where things are ---------------------------------------------------------------------------------------
    def _task_dir(self, task: str):
        if not isinstance(task, str) or not _HEX64.match(os.path.normcase(task)):
            raise EventRefused("a task id is the SHA-256 question_store.task_identity gives")
        return on_disk(self.root / "tasks" / task)

    def run_chain(self, task: str, run: str) -> Chain:
        if not isinstance(run, str) or not _HEX32.match(os.path.normcase(run)):
            raise EventRefused("a run id is the one start_run gave")
        return Chain(on_disk(self._task_dir(task) / "runs" / (run + policy.RUN_SUFFIX)),
                     lambda kind, ident, body, seen: self._rules(kind, ident, body, seen, task, run))

    def annotation_chain(self, task: str) -> Chain:
        return Chain(self._task_dir(task) / policy.ANNOTATIONS,
                     lambda kind, ident, body, seen: self._rules(kind, ident, body, seen, task, ""))

    def _rules(self, kind: str, ident: str, body: dict, seen: Mapping, task: str, run: str) -> list[str]:
        """An entry is an event bound to this project and task (and this run, in a run's file): a file copied from
        another project, task or run enforces nothing here."""
        try:
            event = Event.from_body(body)
        except EventRefused as refused:
            return [str(refused)]
        if (event.project, os.path.normcase(event.task), event.kind, event.event_id) != (
                self.project, os.path.normcase(task), kind, ident):
            return ["an entry bound to another project or task, or filed under another id: refused"]
        if run:
            if os.path.normcase(event.run) != os.path.normcase(run):
                return ["an entry bound to another run: refused"]
            if (kind == RUN_STARTED) != (not seen):
                return ["a run's file begins with its one run_started entry"]
        elif kind not in ANNOTATION_KINDS or event.provenance != "attributed_label":
            return ["a correction is an annotation or a supersession, attributed to who made it"]
        return []

    def tasks(self) -> tuple[str, ...]:
        folder = self.root / "tasks"
        return tuple(sorted({os.path.normcase(p.name): p.name for p in _directory_entries(folder)
                             if _HEX64.match(os.path.normcase(p.name))}.values()))

    def _run_ids(self, task: str, *, paths: tuple[Path, ...] | None = None) -> list[str]:
        folder = self._task_dir(task) / "runs"
        if paths is None:
            paths = _directory_entries(folder)
        found = []
        for path in sorted(paths):
            normal = os.path.normcase(path.name)
            if normal.endswith(policy.SIDECARS):
                continue
            name = path.name[:-len(policy.RUN_SUFFIX)]
            if not normal.endswith(policy.RUN_SUFFIX) or not _HEX32.match(os.path.normcase(name)) or not plain(path):
                raise RecordUnreadable("a run's place holds something that is not a run's file")
            found.append(name)
        return list({os.path.normcase(name): name for name in found}.values())

    # -- reading ------------------------------------------------------------------------------------------------
    def _read(self, chain: Chain, *, retained: bool = False, now: datetime | None = None) -> tuple[Event, ...]:
        events = tuple(Event.from_body(entry["body"]) for entry in chain.entries())
        if not retained:
            return events  # Internal run binding needs the original opening event, even in an active old file.
        kind = "annotations" if chain.path.name == policy.ANNOTATIONS else "events"
        moment = now or datetime.now(UTC)
        return tuple(event for event in events if policy.retained(event.at, kind, now=moment))

    def runs(self, task: str, *, now: datetime | None = None,
             notes: tuple[Event, ...] | None = None) -> tuple[str, ...]:
        """Retained runs and shells needed by retained annotations, oldest first.
        A projection can supply its already-read notes, including none when annotation coverage is missing."""
        moment = now or datetime.now(UTC)
        notes = self.annotations(task, now=moment) if notes is None else notes
        annotated = {os.path.normcase(note.run): note.run for note in notes}
        firsts = []
        known = {os.path.normcase(run): run for run in self._run_ids(task)}
        for key, run in known.items():
            held = self._read(self.run_chain(task, run))
            if key in annotated or any(policy.retained(e.at, "events", now=moment) for e in held):
                firsts.append((held[0].at if held else min(n.at for n in notes if os.path.normcase(n.run) == key), run))
        # Expiry may already have removed the whole run file; its correction still needs a shell.
        firsts.extend((min(n.at for n in notes if os.path.normcase(n.run) == key), annotated[key])
                      for key in annotated.keys() - known.keys())
        return tuple(run for _, run in sorted(firsts))

    def events(self, *, task: str | None = None, run: str | None = None,
               now: datetime | None = None, approval_task: str | None = None) -> tuple[Event, ...]:
        """Recorded run events, by run (oldest first) and then in the order written.
        Validate run chains independently of annotations; annotation damage cannot erase run measurements."""
        if approval_task is not None:
            return tuple(event for event in self._approval_scan(task=approval_task)
                         if (task is None or os.path.normcase(event.task) == os.path.normcase(task))
                         and (run is None or os.path.normcase(event.run) == os.path.normcase(run)))
        found: list[Event] = []
        moment = now or datetime.now(UTC)
        for one in (task,) if task is not None else self.tasks():
            runs = []
            for name in self._run_ids(one):
                held = self._read(self.run_chain(one, name))
                if held:
                    runs.append((held[0].at, name, held))
            for _, name, held in sorted(runs):
                if run is None or os.path.normcase(name) == os.path.normcase(run):
                    found.extend(e for e in held if policy.retained(e.at, "events", now=moment))
        return tuple(found)

    def annotations(self, task: str, *, now: datetime | None = None) -> tuple[Event, ...]:
        return self._read(self.annotation_chain(task), retained=True, now=now)

    def approval_events(self, receipt: str, *, task: str) -> tuple[Event, ...]:
        """Approved events for this receipt, read through the checked event reader."""
        return tuple(event for event in self.events(approval_task=task)
                     if event.kind == "candidate_approval" and event.data.get("result") == "approved"
                     and event.data.get("approval_sha256") == receipt)

    def session_approval_runs(self, session_id: str) -> tuple[tuple[str, str], ...]:
        """Receipt and session/run locators discover appends cut before state publication.

        A locator is only a hint. The caller checks the actual chain before using any position.
        Unrelated or damaged locators do not widen this session's read scope.
        """
        from g6.core.decoder_limits import json_value
        from g6.harness.workflow.session_store import load_accounting

        # Ordinary appends reserve and publish these locators before touching
        # the run chain. Reuse that record-owned inventory instead of creating
        # an improvement-store hint for each ordinary event.
        found = {(task, f"{run:032x}") for task, run in load_accounting(self, session_id)["runs"]}
        folder = state_path(*policy.LOCATOR_FOLDER)
        try:
            named = os.lstat(folder)
        except OSError as failure:
            if failure.errno in (errno.ENOENT, errno.ENOTDIR):
                return tuple(sorted(found))
            raise RecordUnreadable("the session locator directory cannot be stated") from None
        if (not stat.S_ISDIR(named.st_mode)
                or getattr(named, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise RecordUnreadable("the session locator directory is not a directory")
        try:
            # glob can suppress listing errors: an unreadable directory is never an empty inventory.
            paths = tuple(path for path in folder.iterdir() if path.name.endswith(policy.LOCATOR_SUFFIX))
        except OSError:
            raise RecordUnreadable("the session locator directory cannot be read") from None
        for path in paths:
            try:
                os.lstat(path)
            except OSError as failure:
                if failure.errno in (errno.ENOENT, errno.ENOTDIR):
                    continue
                raise RecordUnreadable("a session locator cannot be stated") from None
            try:
                if plain_file(path).st_size > 4 * 1024 * 1024:
                    continue
                content = path.read_bytes()
            except (OSError, ValueError, RecursionError, MemoryError):
                raise RecordUnreadable("a session locator cannot be read") from None
            try:
                stored = json_value(content)
                locator = stored.get("projects", {}).get(self.project, {})
                if (locator.get("session") == session_id and locator.get("project") == self.project
                        and isinstance(locator.get("task"), str) and _HEX64.fullmatch(locator["task"])
                        and isinstance(locator.get("run"), str) and _HEX32.fullmatch(locator["run"])):
                    found.add((locator["task"], locator["run"]))
            except (ValueError, TypeError, AttributeError, RecursionError, MemoryError):
                continue
        return tuple(sorted(found))

    def _approval_scan(self, *, task: str) -> tuple[Event, ...]:
        """One checked scan of approval history, including the required destination.

        A missing directory is unknown. Keep and use each listing, then re-stat
        every directory before returning evidence (including evidence of absence).
        General observation readers can still treat an unstarted record as empty.
        """
        folders: dict[Path, os.stat_result] = {}

        def listing(folder: Path) -> tuple[Path, ...]:
            info = folder.stat(follow_symlinks=False)
            if not stat.S_ISDIR(info.st_mode):
                raise RecordUnreadable("an approval destination is not a directory")
            folders[folder] = info
            return tuple(folder.iterdir())

        token = _settling.set(True)
        seen_token = _settlement_seen.set(set())
        try:
            self._task_dir(task)  # Validate the required task before scanning.
            tasks = listing(self.root / "tasks")
            names = {os.path.normcase(path.name): path.name for path in tasks
                     if _HEX64.match(os.path.normcase(path.name))}
            names.setdefault(os.path.normcase(task), task)
            found = []
            for name in sorted(names.values()):
                folder = self._task_dir(name)
                listing(folder)
                paths = listing(folder / "runs")
                for run in self._run_ids(name, paths=paths):
                    found.extend(self._read(self.run_chain(name, run)))
            for folder, before in folders.items():
                after = folder.stat(follow_symlinks=False)
                if ((before.st_dev, before.st_ino, before.st_mode)
                        != (after.st_dev, after.st_ino, after.st_mode)):
                    raise RecordUnreadable("an approval destination changed during its scan")
            return tuple(found)
        except OSError:
            raise RecordUnreadable("an approval destination cannot be read") from None
        finally:
            _settlement_seen.reset(seen_token)
            _settling.reset(token)

    # -- writing ------------------------------------------------------------------------------------------------
    def start_run(self, task: str, origin_kind: str, origin_id: str, *, baseline_sha256: str,
                  at: str | None = None, extra: Mapping[str, Any] | None = None) -> str:
        """The run for this origin: the one already started for it, or a new one. The origin (a loop session or a
        review job) is kept as a digest in the run's first entry; the run id is minted, never derived from it.
        ``extra``: small values for a new run's first entry (which process began it, for its clock)."""
        if origin_kind not in ORIGINS or not isinstance(origin_id, str) or not origin_id:
            raise EventRefused("a run starts from a loop session, a review job or a task's tool calls, named by its id")
        origin = sha256(origin_id)
        folder = self._task_dir(task) / "runs"
        admit(folder)                               # with the record off, not even the folder is made
        try:
            with _locked(folder / "runs"):         # one start at a time for a task: two callers get one run
                for run in self._run_ids(task):
                    first = self._read(self.run_chain(task, run))[:1]
                    if first and (first[0].data.get("origin_kind"), first[0].data.get("origin_sha256")) == (
                            origin_kind, origin):
                        return run
                run = uuid.uuid4().hex
                self.append(Event(project=self.project, task=task, run=run, kind=RUN_STARTED,
                                  event_id=event_id(run, RUN_STARTED, f"{origin_kind}:{origin}"), at=at or now(),
                                  provenance="host_observed", sources=(workflow_source(self.project),),
                                  baseline_sha256=baseline_sha256, artifact_sha256="",
                                  data={**(extra or {}), "origin_kind": origin_kind, "origin_sha256": origin}))
                return run
        except OSError:
            raise RecordUnreadable("it cannot be opened or written") from None

    def append(self, event: Event) -> bool:
        """Write one event; False for a recorded retry, with nothing written.

        Approval retries require identical event bytes as well as the same id; changed bytes are refused.
        """
        if isinstance(event, Event):
            _check_approval_receipt(event.kind, event.data)
        if not isinstance(event, Event) or event.project != self.project:
            raise EventRefused("an event is written to its own project's record")
        chain = self.run_chain(event.task, event.run)
        if event.kind != RUN_STARTED and not chain.exists():
            raise EventRefused("an event is written to a run that start_run began")
        if (event.kind == "candidate_approval" and event.data.get("result") == "approved"
                and "approval_sha256" in event.data):
            return self._append_approval(chain, event)
        return self._write(chain, event)

    def _append_approval(self, chain: Chain, event: Event) -> bool:
        """Serialize each (project, receipt) check and append, including raw record callers.

        This locator is independent of improvement's recovery journal: a stopped
        record append must remain discoverable even without an improvement call.
        Only ledger evidence establishes an approval; a pending locator is void
        only after a successful, empty scan of its original destination.
        Each write dates this project's binding (storage policy v7: it expires with the sessions period). A binding
        of another project written before v7 has no date; it keeps the file's previous time, so this write does not
        lengthen its life.
        """
        from g6.core.decoder_limits import json_value
        from g6.harness.workflow._store import write_whole

        admit(chain.path)
        receipt = event.data["approval_sha256"]
        path = state_path(*policy.LOCATOR_FOLDER, policy.locator(policy.RECEIPT_LOCATOR, receipt))
        with _locked(path):
            locators = {}
            scanned = {}
            if _present(path):
                try:
                    stamp = format_time(datetime.fromtimestamp(math.ceil(plain_file(path).st_mtime), UTC))
                    stored = json_value(path.read_bytes())
                    # Read legacy single-project locators without losing their protection on upgrade.
                    locators = stored["projects"] if "projects" in stored else {stored["project"]: stored}
                    if not isinstance(locators, dict) or not locators:
                        raise ValueError
                    for project, locator in locators.items():
                        if (not isinstance(project, str) or not _HEX64.fullmatch(project)
                                or locator["project"] != project):
                            raise ValueError
                        self.run_chain(locator["task"], locator["run"])
                    locators = {project: locator if "at" in locator else {**locator, "at": stamp}
                                for project, locator in locators.items()}
                    locator = locators.get(self.project)
                    if locator is not None:
                        task, run = locator["task"], locator["run"]
                        found = self.approval_events(receipt, task=task)
                        scanned[self.project, task] = found
                        if "event" in locator and not any(
                                (one.run, one.event_id) == (run, locator["event"]) for one in found):
                            raise RecordUnreadable("an approval locator has no matching event")
                except (OSError, ValueError, KeyError, TypeError):
                    raise RecordUnreadable("an approval locator cannot be read") from None
            found = scanned.get((self.project, event.task))
            if found is None:
                found = self.approval_events(receipt, task=event.task)
            # Keep retries behind the checked locator/record scan, but ahead of the receipt-use refusal.
            if _written_retry(chain.entries(), event):
                return False
            if found:
                raise ApprovalExists()
            locator = dict(project=self.project, task=event.task, run=event.run)
            session = event.data.get("session_id")
            if type(event.data.get("w_version")) is int and event.data["w_version"] == 1 and isinstance(session, str) \
                    and _HEX64.fullmatch(session):
                locator["session"] = session
            locators[self.project] = {**locator, "at": now()}
            write_whole(path, canonical({"projects": locators}))
            written = self._write(chain, event)
            if written:
                locators[self.project] = {**locator, "event": event.event_id, "at": now()}
                write_whole(path, canonical({"projects": locators}))
            return written

    def annotate(self, event: Event) -> bool:
        """Write one correction (an annotation or a supersession) beside the task's runs; it changes no run entry."""
        if not isinstance(event, Event) or event.project != self.project or event.kind not in ANNOTATION_KINDS:
            raise EventRefused("a correction is an annotation or a supersession for this project")
        return self._write(self.annotation_chain(event.task), event)

    @staticmethod
    def _write(chain: Chain, event: Event) -> bool:
        with chain.open() as held:
            if _written_retry(held.entries(), event):
                return False
            _write_session_hint(chain, event)
            try:
                return held.append(event.kind, event.event_id, event.to_body())
            except LedgerError as refused:
                raise EventRefused(str(refused)[:300]) from None


def _write_session_hint(chain: Chain, event: Event) -> None:
    """Locate every positioned append before writing it; the hint itself proves no event or position."""
    from g6.harness.workflow._store import write_whole
    from g6.harness.workflow.typed_schema import REGISTRY, validate

    if event.kind not in REGISTRY or validate(event.kind, event.data):
        return
    # A bound ordinary observation has already published its run in the active
    # session's accounting. Reuse that locator instead of mutating an unrelated
    # store during a review. Standalone record callers retain their documented
    # hint, and approvals still need discovery before state publication.
    if event.kind != "candidate_approval":
        from g6.harness.session_frame import current
        from g6.harness.workflow.session_store import load_accounting

        frame = current()
        if (frame is not None and frame.session_id == event.data["session_id"]
                and frame.boundary.record.project == event.project):
            usage = load_accounting(ProjectRecord(event.project), event.data["session_id"])
            if [event.task, int(event.run, 16)] in usage["runs"]:
                return
    admit(chain.path)
    session = event.data["session_id"]
    name = policy.locator(policy.SESSION_LOCATOR,
                          digest(["workflow.session_run", event.project, session, event.task, event.run]))
    locator = dict(project=event.project, session=session, task=event.task, run=event.run)
    path = state_path(*policy.LOCATOR_FOLDER, name)
    text = canonical({"projects": {event.project: locator}})
    try:
        try:
            os.lstat(path)
        except OSError as failure:
            if failure.errno not in (errno.ENOENT, errno.ENOTDIR):
                raise
        else:
            plain_file(path)
            if path.read_bytes() == text.encode("utf-8"):
                # A reader need not release an identical hint for replacement. Its time is its last write (policy
                # v7: expiry removes it 180 days on, under this run's lock), so mark the use where the system lets.
                try:
                    os.utime(path)
                except OSError:
                    pass
                return
        write_whole(path, text)
    except (OSError, ValueError, RecursionError, MemoryError):
        raise _SessionHintUnreadable("the session locator could not be written") from None


__all__ = ["ANNOTATION_KINDS", "ApprovalExists", "CODE", "Event", "EventRefused", "ORIGINS", "PROVENANCE", "ProjectRecord",
           "REF_KINDS", "RUN_STARTED", "RecordOff", "RecordUnreadable", "Ref", "SCHEMA", "TIME_FORMAT", "event_id", "now",
           "project_id", "workflow_source"]
