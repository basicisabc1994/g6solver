# SPDX-License-Identifier: Apache-2.0
"""The self-improvement loop with nobody at the keyboard: ``python -P -B -X pycache_prefix=<an empty folder> -m
g6.metaharness.loop run <folder>``, which reads and writes no cached bytecode, so only the source the envelope pins runs.

The runner repeats one pass: stop check, tick, then wait until the next tick could be admitted or the next digest is due.
No sleep is longer than ``NAP``, so a waiting runner sees a ``STOP`` within a minute, and a tick meets it at its next model
call. Time comes in through ``now`` and ``sleep``, so a week can pass in a test. Everything it needs to carry on is in the folder's records, so it restarts safely:
a crashed tick is charged its worst case, a rest is read back from the log, and only one runner can hold a folder.

**Who may start it.** It runs only on a start that stands: of the starts and stops on record, the last is a start a person
agreed to in the client's dialog (``g6_improve_start``). So ``run`` from a shell starts nothing of its own, and it is
refused before any of the folder's code runs. A scheduled restart carries on a start until a stop ends it, and a stop ends
it for good, even if its file is later removed: a start records the journal of stops it saw, and any stop since closes
it, whether or not the records could be written at the time. What says so is ``stop_in_force``, as for every reader. A
start also records the enrolment its dialog showed, by digest, and it runs only that one: the run opens that enrolment's
bytes, and any other enrolment on record, read at the start of the run and before each request of a tick, ends it as a
stop does (``G6_E_LOOP_ENROLMENT_CHANGED``). This is a check and not a boundary: a process with the owner's rights can
reach this code, or write the records, which are hash-chained and not signed.

**What it never does.** It starts no engineer, pushes nothing, and spends only within the pacing rule. A pause, a changed
frozen item, records that do not check out or a spent held-out split stop the ticks until a person acts, and the runner
stays up, spends nothing and says so. A failed tick is recorded and the run goes on, so three in a row pause as they would
anywhere. Three in a row that could not be recorded end the run as a stop does, since nothing could show what they cost
(``ShadowLoop.lost_cycle``).

**Nothing to try.** A tick that found nothing to try was still paid for, so the runner rests: ``FIRST_REST`` after the
first, doubling to ``LONGEST_REST``, and the digest says so. A person enrolling or lifting a pause ends the rest.

**A folder** holds ``settings.json``: ``windows`` (``g6.self_maintenance.pacing``), ``read_account`` (false leaves the
meter on its own count), ``python`` (the interpreter ``g6_improve_start`` runs this on, where one is pinned) and
``domain_file``, a Python file the person owns, as ``G6_METAHARNESS`` names one. It lies
outside the folder, since the loop never writes what judges it, and defines ``LOOP = {"domain": ..., "proposer": ...}``,
with ``method``, ``seed``, ``audit_per_tick`` and ``eval_calls`` where they differ from ``LoopSettings``. All of a folder's
calls are billed to one provider, so with more than one window ``provider`` names the one they go to, and nothing runs
without it. Nothing else is read from it, so neither file can reach ``person_free_adoption_outside_shadow``. Enrolling pins
its digest, so an edit is a changed frozen item, and ``g6_improve_start`` refuses it before it could run.

Enrolling, lifting a pause and taking a generation back are a person's, given only in the client's dialog through
``g6_improve_enrol``, ``g6_improve_resume`` and ``g6_improve_demote`` (``g6.mcp.improve``). Each runs here (``act``), on the
interpreter the runner uses, bound to what the dialog showed (``person_terms``): it runs only the bytes that binding names
and checks it again under the folder's lock before it runs or records anything. ``enrol``, ``resume`` and ``demote`` on
the command line record nothing and say so: there is no terminal fallback and no agent answer.

Beta. Individual capabilities have been tested; general application-level improvements have not yet been
established.
"""
from __future__ import annotations

from g6.core import fs_probe as _fs_probe

from g6.core.decoder_limits import json_value as _decode_json

import argparse
import contextlib
import ctypes
import hashlib
import importlib.util
import json
import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from ctypes import wintypes
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any
from uuid import uuid4

import g6
from g6.core import stop
from g6.core.ledger import LedgerError, digest as digest_of
from g6.metaharness.api import _blocked, _envelope
from g6.metaharness.loop import (
    BUDGET_WAIT,
    BUSY,
    CANNOT_RECORD,
    CYCLE_FAILED,
    ENROLLED,
    FOLDER_STOPS,
    FROZEN_CHANGED,
    RESUMED,
    STATUS_LINE,
    LoopSettings,
    ShadowLoop,
    envelope_sha256,
    folder_lock,
    must_stop,
)
from g6.metaharness import reflex
from g6.metaharness.schema import CONSENT_DIALOG_ONLY
from g6.metaharness.shadow import DEMOTED, lineage, restores
from g6.self_maintenance import digest
from g6.self_maintenance.envelope import (
    CYCLE_LOG,
    ENDS_A_STREAK,
    STOP_UNREADABLE,
    STOPPED,
    ENROLMENT_CHANGED,
    CycleLog,
    Stop,
    admission,
    beat,
    beat_holding,
    end_start,
    enrolment_digest,
    enrolment_id,
    file_digest,
    record_stop,
    runner_lock,
    stop_in_force,
    utf8_text,
    writable,
)
from g6.operator.store import utc_clock
from g6.self_maintenance.pacing import SETTINGS_FILE, read_settings, utc, windows_from
from g6.self_maintenance.usage import AccountReader
from g6.workspace._envelope import BUSY as HELD_BY_ANOTHER
from g6.workspace._envelope import WorkspaceRefused

NAP = 60.0                              # the longest sleep, in seconds: a STOP is seen within this
LEAST_NAP = 1.0                         # the shortest, so nothing here can spin
FIRST_REST = timedelta(minutes=15)      # after the first tick that found nothing to try
LONGEST_REST = timedelta(hours=24)
AGAIN = timedelta(minutes=5)            # how soon to look again when only a person can move things on
BUSY_AGAIN = timedelta(seconds=30)
CANNOT_OPEN = "G6_E_LOOP_CANNOT_OPEN"
NOT_STARTED = "G6_E_LOOP_NOT_STARTED"
SETTINGS_CHANGED = "G6_E_LOOP_SETTINGS_CHANGED"
CACHED_BYTECODE = "G6_E_LOOP_CACHED_BYTECODE"
NOT_A_FOLDER = "G6_E_LOOP_NOT_A_FOLDER"
RUNNER_ALIVE = "G6_E_LOOP_RUNNER_ALIVE"
#: The stops a run ends on, each noted in the records as it ends (``_ending``): this folder's, and this process's own.
#: A run that a pass ended on an enrolment its start did not name notes that too (``Runner._end``); the gate, which
#: refuses such a start before anything ran, writes nothing, so a restart is refused again for the same reason.
ENDING_STOPS = (*FOLDER_STOPS, CANNOT_RECORD)
#: How a run stands to its folder's runner lock as it ends, which alone says whether its ending writes the folder's page
#: and terminal heartbeat (``_ending``): the lock's holder does (``HOLDS``), and so does a run whose try for the lock failed
#: for any reason but another holder (``UNTAKEN``), whose ending is its own since no holder can be shown. A run another
#: holder refused, one that has let the lock go, and one with no folder write neither (``NOT_HELD``).
HOLDS, UNTAKEN, NOT_HELD = "holds the runner lock", "could not take the runner lock", "does not hold the runner lock"
WRITES = (HOLDS, UNTAKEN)
#: What a tick is refused for that passes on its own: anything else with no cycle waits for a person.
_WAITS = (BUDGET_WAIT, BUSY, *FOLDER_STOPS, stop.STOPPED)
#: What a domain file may set beside its domain and proposer.
_TUNING = ("method", "seed", "audit_per_tick", "eval_calls", "provider")
_MODULE = "g6_loop_domain"


def _machine_now() -> datetime:
    """The machine's clock, as UTC. The days a digest is written for are still the machine's own (``Runner._day``)."""
    return utc(datetime.now(UTC))


def _machine_day(instant: datetime) -> date:
    """The day ``instant`` falls on in the machine's own calendar, which a digest's days are in when no zone is given."""
    return instant.astimezone().date()


def _in_job() -> bool | None:
    """Whether this process is in a Windows job, whose end ends it however it is detached, or ``None`` where that cannot be
    asked. A run from a venv's ``python.exe`` is: that program is a launcher, and ending it alone ends this process."""
    if os.name != "nt":
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.IsProcessInJob.argtypes = (wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL))
    found = wintypes.BOOL()
    return bool(found.value) if kernel.IsProcessInJob(kernel.GetCurrentProcess(), None, ctypes.byref(found)) else None


class DomainChanged(ValueError):
    """The Python file a folder names is not the one a person enrolled."""


def _domain_file(path: Any, pinned: str | None = None) -> dict[str, Any]:
    """What a domain file declares. With ``pinned`` its bytes are read once, checked, and run as they were read, so
    nothing can swap them between the check and the run. ``None`` is a person enrolling it: what they accept is what it
    is now. The pin holds this file, not what it imports."""
    if not path or not _fs_probe.is_file(Path(str(path))):
        raise ValueError(f"{SETTINGS_FILE} needs domain_file: the Python file that defines LOOP, not {path!r}")
    source = Path(str(path)).read_bytes()
    if pinned is not None and hashlib.sha256(source).hexdigest() != pinned:
        raise DomainChanged(f"{path} is not the file a person enrolled, so it did not run. A person checks it and enrols "
                            "again")
    spec = importlib.util.spec_from_file_location(_MODULE, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    exec(compile(source, str(path), "exec", dont_inherit=True), module.__dict__)
    declared = getattr(module, "LOOP", None)
    if not isinstance(declared, dict) or "domain" not in declared or "proposer" not in declared:
        raise ValueError(f"{path} must define LOOP = {{'domain': ..., 'proposer': ...}}")
    return declared


def _pinned(reading: Stop) -> str:
    """The digest of the domain file a person enrolled, from the records as ``reading`` read them and never from the file;
    ``""`` with none, or with records that could not be read, which no file's digest can then match."""
    enrolled = reading.log.enrolled() if reading.log is not None else None
    return (enrolled or {}).get("frozen", {}).get("domain_file") or ""


def open_loop(root: Path, *, now: Callable[[], datetime] = _machine_now, pinned: str | None = None,
              settings: dict[str, Any] | None = None) -> tuple[ShadowLoop, AccountReader | None]:
    """The loop a folder declares, and what reads its account, when the settings leave that on. ``settings``: what a
    caller already read and checked, so a later write to the file is not what runs."""
    settings = read_settings(root) if settings is None else settings
    windows = windows_from(settings)
    declared = _domain_file(settings.get("domain_file"), pinned)
    reader = AccountReader(windows) if settings.get("read_account", True) is not False else None
    tuned = LoopSettings(windows=windows, **{name: declared[name] for name in _TUNING if name in declared})
    return ShadowLoop(declared["domain"], root, tuned, proposer=declared["proposer"], now=now, read_account=reader,
                      read_now=reader.read_now if reader is not None else None, domain_file=settings["domain_file"]), reader


class Runner:
    def __init__(self, loop: ShadowLoop, *, now: Callable[[], datetime] = _machine_now,
                 sleep: Callable[[float], None] = time.sleep, nap: float = NAP, reader: Any = None,
                 calendar: tzinfo | None = None) -> None:
        """``now``: the runner's clock, read as UTC (``utc_clock``). ``calendar``: the zone a digest's days are in, the
        machine's own unless one is given."""
        self.loop, self.sleep, self.nap, self.reader, self.calendar = loop, sleep, nap, reader, calendar
        self.now = utc_clock(now)
        self.last: dict[str, Any] = {}              # the last tick's reply
        self.not_before: datetime | None = None     # what that reply asked for
        self.day: date | None = None                # the day the digest last covered
        loop.beat_fields = {"pid": os.getpid(), "in_job": _in_job()}

    def run(self) -> int:
        while True:
            try:
                wait = self.step()
            except Exception as exc:  # noqa: BLE001 - the bookkeeping around a tick broke: the next pass tries again
                self._note(state="error", code=CYCLE_FAILED, reason=f"{type(exc).__name__}: {exc}"[:500])
                wait = self.nap
            if wait is None:
                return 0
            self.sleep(wait)

    def _note(self, **fields: Any) -> None:
        """A heartbeat that needs nothing else to work."""
        beat(self.loop.root, **self.loop.beat_fields, **fields, domain=self.loop.domain.name, at=self.now().isoformat())

    def _end(self, now: datetime, halted: Stop) -> None:
        """The run's end on the reading that ended it, through the one ending every exit takes (``_ending``): the stop in
        the records, the last page and the heartbeat, all with that reading's code and reason, never a tick's before it."""
        _ending(self.loop.root, halted.code, halted.reason, now, status=0, state="stopped", lock=HOLDS,  # a Runner runs only
                fields=lambda: self._fields(now), page=lambda: self._pages(now, halted.reason),   # on a lock held (``run``)
                reading=halted, also=(ENROLMENT_CHANGED,))

    def _fields(self, now: datetime) -> dict[str, Any]:
        """What a heartbeat of this run says beside its state and code."""
        self.loop.beat_fields["use"] = self._use(now)
        return {**self.loop.beat_fields, "domain": self.loop.domain.name, "tick": len(self.loop.log.cycles()),
                "next_tick": now.isoformat(), "pause": self._pause()}

    def step(self) -> float | None:
        """One pass. The seconds to sleep, or ``None`` when a stop ended the run."""
        now = self.now()
        halted = self.loop._stop().reading
        if halted:
            return self._end(now, halted)
        if self.day != self._day(now):
            self._digest(now)               # before the tick, so the page of the day that ended holds that day and no more
        due, resting = self._due(now)
        if utc(now) >= utc(due):
            self._tick(now)
            now = self.now()
            due, resting = self._due(now)
            self._digest(now)
        self._beat(now, "resting" if resting else "waiting", due)
        return min(self.nap, max(LEAST_NAP, (utc(due) - utc(now)).total_seconds()))

    def _day(self, instant: datetime) -> date:
        """The day ``instant`` falls on in the digest's calendar: the zone given, or the machine's own."""
        return (instant.astimezone(self.calendar) if self.calendar is not None else instant.astimezone()).date()

    def _rest(self) -> tuple[int, datetime | None]:
        """How many cycles in a row found nothing to try, and when the rest they earned ends."""
        found = self.loop.quiet()
        quiet, last = found.get("quiet", 0), found.get("last_at", "")
        if not quiet or not last:
            return quiet, None
        return quiet, datetime.fromisoformat(last) + min(FIRST_REST * 2 ** min(quiet - 1, 16), LONGEST_REST)

    def _due(self, now: datetime) -> tuple[datetime, bool]:
        """When the next tick may run, and whether a rest is what it waits for. Compared as instants (``utc``), as what a
        budget wait asks for is an instant a reading or a reservation gave."""
        now = utc(now)
        rest = utc(self._rest()[1])
        asked = utc(self.not_before) or now
        return (rest, True) if rest is not None and rest > asked else (asked, False)

    def _tick(self, now: datetime) -> None:
        if self.reader is not None:
            self.reader.refresh(now)        # here and never inside a tick, which starts no process
        try:
            self.last = self.loop.tick()
        except Exception as exc:  # noqa: BLE001 - an unattended run records the failure and lives to its next tick
            self.last = self._fault(exc)
        self.not_before = self._after(self.last, self.now())

    def _fault(self, exc: Exception) -> dict[str, Any]:
        try:
            return self.loop.fault(exc)
        except Exception as second:  # noqa: BLE001 - it never reached the log, so the log can never count it
            return self.loop.lost_cycle(second)

    def _after(self, reply: dict[str, Any], now: datetime) -> datetime:
        """When the tick after ``reply`` may run. A cycle that reached a result is followed at once, for the budget and
        the rest to bound. A budget wait lasts until a ceiling can rise, or a reported limit ends if that is sooner."""
        now = utc(now)
        code = reply["warning_card"]["code"]
        if code in (*FOLDER_STOPS, ENROLMENT_CHANGED):
            return now                      # the next pass reads the stop and ends the run
        if code == BUDGET_WAIT:
            room = self.loop.meter.next_room(now)
            told = reply.get("wait_until")
            return min(utc(datetime.fromisoformat(told)), utc(room)) if told else utc(room)
        if code == BUSY:
            return now + BUSY_AGAIN
        return now if reply.get("outcome") in ENDS_A_STREAK else now + AGAIN

    def _use(self, now: datetime) -> list[dict[str, Any]]:
        """This week's use for each provider, with what its account figure rests on."""
        said = getattr(self.reader, "said", {})
        rows = [self.loop.meter.reading(provider, now) for provider in self.loop.meter.windows]
        return [{**{k: v for k, v in asdict(row).items() if k in ("provider", "day", "used", "target", "ceiling", "estimated")},
                 "account": said.get(row.provider, "not read: the meter counts model calls")} for row in rows]

    def _pause(self) -> dict[str, str] | None:
        """What holds the ticks until a person acts, whatever its kind."""
        paused = self.loop.log.paused()
        code = self.last.get("warning_card", {}).get("code", "")
        if self.last.get("outcome") or not code or code in _WAITS:
            return {"code": "G6_E_LOOP_PAUSED", "reason": f"the loop is paused: {paused}"} if paused else None
        return {"code": code, "reason": self.last.get("message", "")}

    def _beat(self, now: datetime, state: str, due: datetime, *, code: str | None = None, **said: Any) -> None:
        """A heartbeat: ``code`` when one is given, as a stop that ended the run gives its own, else the last tick's."""
        code = self.last.get("warning_card", {}).get("code", "") if code is None else code
        self.loop.beat_fields["use"] = self._use(now)         # so a heartbeat written during a long tick keeps it
        self.loop._beat(state, code, **{"reason": self.last.get("message", ""), "next_tick": due.isoformat(),
                                        "pause": self._pause(), **said})

    def _decisions(self) -> list[str]:
        """What only a person can settle."""
        found = []
        pause = self._pause()
        if pause is not None and self.loop.log.paused():
            found.append("The loop is paused. Read why below, then lift it with g6_improve_resume, which asks you in the "
                         "client's dialog.")
        elif pause is not None:
            found.append(f"{pause['reason']}. {self.last.get('next_action', '')}")
        return [*found, *(f"The allowance for {w.provider} is an estimate: put the real figure in {SETTINGS_FILE} when there "
                          "is one. A runner alive keeps what it read, and a restart is refused until a new g6_improve_start."
                          for w in self.loop.meter.windows.values() if w.estimated)]

    def _stops(self, now: datetime, halted: str, today: Sequence[dict[str, Any]]) -> list[str]:
        found = [f"The runner ended: {halted}."] if halted else []
        found += [f"A classifier or a permission stopped a request at tick {c['tick']} ({c['classifier_stop']['said']}). It is "
                  "not sent again." for c in today if c.get("classifier_stop")]
        found += [f"The outcome of a send at tick {c['tick']} is unknown ({c['unknown_hold']['said']}). Its inputs are held "
                  "and not sent again." for c in today if c.get("unknown_hold")]
        pause = self._pause()
        if pause is not None:
            found.append(pause["reason"])
        quiet, until = self._rest()
        if until is not None and until > now:
            found.append(f"Backing off: {quiet} tick{'s' if quiet != 1 else ''} in a row found nothing to try, so nothing more "
                         f"is spent on it. The next try is at {until.isoformat(timespec='minutes')}.")
        code = self.last.get("warning_card", {}).get("code")
        if code == BUDGET_WAIT:
            found.append(f"Waiting for the budget: {self.last.get('message', '')}")
        if code in (*FOLDER_STOPS, stop.STOPPED) and "charged" in self.last:
            found.append(self.last["message"])
        return found

    def _page(self, day: date, now: datetime, halted: str) -> str:
        cycles = self.loop.log.cycles()
        named = [c for c in cycles if c.get("constraint")]
        today = [c for c in cycles if c.get("at") and self._day(datetime.fromisoformat(c["at"])) == day]
        try:
            generations = lineage(self.loop.root / "workspace", last=5)
        except ValueError as exc:
            generations = {"current": "unreadable", "recent": []}
            halted = f"{halted} The generations could not be read: {exc}"[:200].strip()
        # read fresh: a row's own diagnosis opened that cycle, so it cannot know how that cycle ended
        return digest.render(day, domain=self.loop.domain.name, status=STATUS_LINE, cycles=today, use=self._use(now),
                             constraint=named[-1] if named else None, generations=generations,
                             decisions=self._decisions(), stops=self._stops(now, halted, today),
                             reflex=reflex.read(cycles) if any(c.get("reflex") for c in cycles) else None)

    def _digest(self, now: datetime, halted: str = "") -> None:
        """A pass's pages (``_pages``). A page that cannot be written is left for the next pass: it never ends the run."""
        try:
            self._pages(now, halted)
        except OSError:
            return

    def _pages(self, now: datetime, halted: str = "") -> None:
        """Today's page, and the day just ended, whole, when the date has moved on. A pass closes a day before its tick,
        and only a tick that began on that day can still add to it. What keeps a page from being made or written raises,
        so an ending can write its plain page instead (``_ending``)."""
        day = self._day(now)
        if self.day is not None and self.day != day:
            digest.write(self.loop.root, self.day, self._page(self.day, now, ""))
        digest.write(self.loop.root, day, self._page(day, now, halted))
        self.day = day


def _gate(root: Path, settings: dict[str, Any]) -> tuple[str, str]:
    """The code and reason that refuse ``settings`` a run on this folder, both empty when a person's start covers it."""
    return _gated(root, settings)[:2]


def _admission(root: Path, settings: dict[str, Any]) -> tuple[str, str, str]:
    """``_gate``'s code and reason, and the digest of the Python file the start's enrolment froze, from the same reading
    (``_gated``): the start records the enrolment its dialog showed (``g6.mcp.improve.start``), so a run opens only the
    bytes of that enrolment, and any other on record, or a start that names none, is refused."""
    code, why, reading = _gated(root, settings)
    return code, why, "" if code else _pinned(reading)


def _gated(root: Path, settings: dict[str, Any]) -> tuple[str, str, Stop]:
    """``_gate``'s code and reason, and the reading they stand on: ``stop_in_force``'s one reading of the stop's files, the
    canonical stops and the records, the start, any stop after it and the enrolment on record among them, so a start a
    stop on record ended stands no more, and one whose enrolment is no longer the one on record ends as a stop does. It
    runs nothing and opens none of those files itself."""
    halted = admission(root, stop_in_force(root))   # as every path that admits work decides: the stop lock beside it
    if halted.code == STOP_UNREADABLE:
        return (STOP_UNREADABLE, f"{halted.reason}, so nothing ran: a person makes it readable, then g6_improve_start"[:400],
                halted)
    if halted.code == ENROLMENT_CHANGED:    # the start covers another enrolment: its own code and reason, as it is
        return halted.code, halted.reason, halted
    if halted:                  # a stop in force keeps its own code: the gate never says it in other words
        return halted.code, (f"a stop is in force, so nothing ran ({halted.reason}): only a new g6_improve_start undoes "
                             "that")[:400], halted
    start = halted.start
    if start is None:
        return NOT_STARTED, ("no start stands on this folder, so nothing ran. Only a person starts the loop, in the client's "
                             "dialog, through g6_improve_start; after that a restart carries on until a stop"), halted
    if start.get("stops") is None and start.get("stops_sha256") is None:
        return NOT_STARTED, ("the start on record bound no journal of stops, so a stop since it could not be seen and nothing "
                             "ran: only a new g6_improve_start undoes that"), halted
    if start.get("settings") != digest_of(settings):
        return SETTINGS_CHANGED, (f"{SETTINGS_FILE} is not what the person agreed to at the last start, so nothing ran: "
                                  "g6_improve_start shows them what stands now"), halted
    if "enrolment" not in start:
        return ENROLMENT_CHANGED, ("the last start names no enrolment, so it covers none and nothing ran: g6_improve_start "
                                   f"shows the person the enrolment that stands ({ENROLMENT_CHANGED})"), halted
    return "", "", halted


def _not_started(root: Path) -> str:
    """Why no person's start covers this folder as it stands, or ``""`` when one does."""
    return _gate(root, read_settings(root))[1]


def _ending(root: Path, code: str, why: str, at: datetime, *, lock: str, status: int = 1, state: str = "not-running",
            fields: Callable[[], dict[str, Any]] = dict, page: Callable[[], None] | None = None,
            reading: Stop | None = None, also: tuple[str, ...] = ()) -> int:
    """The one way a run ends, whatever ended it: a stop at the preflight, the gate, a stop a pass read, this process's own
    cannot-record stop, a folder that cannot be opened or held, or anything that raised before the hand-off to ``Runner``.
    A stop is noted in the records (``record_stop``, which never raises; what it could not note, the heartbeat says), and
    written through the stop's own writer beside that note (``end_start``, which never raises either and needs no tick
    lock), so the start it ended stays ended whatever became of the note or of a file that could not be read; ``reading``
    is what that decides on, and what it could not write the heartbeat says (``stop_not_written``). Then
    the day's page, a running loop's own (``page``) or else the one ``reading`` gives of the folder, or, when that cannot be
    made or written, however it fails, a page that says only how the run ended and its code (``_plain_page``), never the
    old page left standing; what cannot be written even so, the heartbeat says (``page_not_written``). Only then the
    terminal heartbeat with the code and the reason of the reading that ended the run, never a tick's before it. Nothing
    here raises, so nothing keeps a stop from ending the run. ``lock``: how this run stands to the runner lock, which alone
    says whether it writes the page and the heartbeat at all (``WRITES``): only the lock's holder does, or a run that could
    not take it for any reason but another holder; one another runner refused, one that let it go and one with no folder
    write neither, and say how they ended on standard error alone. ``status``: the exit status; a refusal is also said on
    standard error."""
    said: dict[str, Any] = {"reason": why}
    if code in ENDING_STOPS or code in also:    # ``also``: what this ending notes beside them
        unnoted = record_stop(root, why, at=at.isoformat())
        if unnoted:
            said["not_noted"] = unnoted
        unwritten = end_start(root, code, why, reading)
        if unwritten:
            said["stop_not_written"] = unwritten
    if lock in WRITES:
        try:
            (page or (lambda: _folder_page(root, reading, at, why)))()
        except Exception as exc:  # noqa: BLE001 - a page that cannot be made, however, is the plain page instead
            try:
                digest.write(root, _machine_day(at), _plain_page(_machine_day(at), code, why, exc))
            except Exception as again:  # noqa: BLE001 - a page that cannot be written never keeps a run from ending
                said["page_not_written"] = f"the day's page could not be written ({type(again).__name__})"
        try:
            told = {"pid": os.getpid(), "in_job": _in_job(), **fields()}
        except Exception:  # noqa: BLE001 - what cannot be said beside the code is left out, never the code
            told = {"pid": os.getpid()}
        try:
            beat(root, **{**told, **said}, state=state, code=code, at=at.isoformat())
        except Exception:  # noqa: BLE001 - a heartbeat that cannot be written leaves the last one: the run still ends
            pass
    if status:
        print(writable(why), file=sys.stderr)           # as every write on a stop path makes bytes of text (``utf8``)
    return status


def _plain_page(day: date, code: str, why: str, failed: BaseException) -> str:
    """The day's page of an ending whose full page cannot be made: how the run ended, its code, and why there is no more.
    It reads nothing."""
    return "\n".join([f"# G6 improvement loop: {day.isoformat()}", "", STATUS_LINE, "", "## Stops and pauses",
                      f"- The runner ended ({code}): {' '.join(why.split())[:400]}.",
                      f"- The rest of this page could not be made from the records ({type(failed).__name__}).", ""])


def _folder_page(root: Path, reading: Stop | None, at: datetime, why: str) -> None:
    """The day's page of a run that ended before any loop was opened: what the records, as ``reading`` read them, say of
    the day, and why the run ended. It opens nothing."""
    log = reading.log if reading is not None else None
    day = _machine_day(at)
    cycles = [c for c in (log.cycles() if log is not None else ())
              if c.get("at") and _machine_day(datetime.fromisoformat(c["at"])) == day]
    enrolled = (log.enrolled() if log is not None else None) or {}
    digest.write(root, day, digest.render(day, domain=str(enrolled.get("domain") or root.name), status=STATUS_LINE,
                                          cycles=cycles, use=[], constraint=None,
                                          generations={"current": "not read: the run ended before its loop opened",
                                                       "recent": []},
                                          decisions=[], stops=[f"The runner ended: {why}."]))


def _launch_risk() -> str:
    """Why cached bytecode could run in this process in place of the source the envelope pins, or ``""``. Python runs a
    ``.pyc`` under ``__pycache__`` whose header matches its source, whatever its code, so the runner must read its cache
    from a folder that held none and write none (``g6.mcp.improve._spawn`` starts it so)."""
    prefix = sys.pycache_prefix
    if not sys.dont_write_bytecode or prefix is None:
        return (f"this runner could read cached bytecode in place of G6's source, so nothing ran: start it as python -B -X "
                f"pycache_prefix=<an empty folder> -P -m g6.metaharness.loop run <folder>, as g6_improve_start does "
                f"({CACHED_BYTECODE})")
    if any(Path(prefix).rglob("*.pyc")):
        return f"the folder this runner reads cached bytecode from holds some, so nothing ran: {prefix} ({CACHED_BYTECODE})"
    return ""


def run(root: Path, *, now: Callable[[], datetime] = _machine_now, sleep: Callable[[float], None] = time.sleep,
        unsafe: str = "") -> int:
    """Hold the folder and run until a stop. A ``STOP`` file already there ends it before anything is opened, so a restart
    after a reboot honours it, and a folder with no start in force, or any other stop in force (``stop_in_force``, in the
    gate), is refused before any of its code runs. ``unsafe``: why this process could run something other than the pinned
    source (``_launch_risk``), which refuses it once the folder is open, so its records say why. A stop in force, of any
    kind, ends it first, before its settings or anything else is read. Every way out goes through ``_ending``, with the
    day's page, an exception at any step before the hand-off to ``Runner`` included; a run handed to ``Runner`` ends
    through it too. Only the runner lock's holder writes the folder's page and heartbeat (``_ending``'s ``lock``): the
    preflight's reading comes first, and its stop ends the run once the lock is held; a starting beat is written only
    holding the lock for that moment (``beat_holding``); and an ending is made inside the lock, never once it is let go.
    Only the runner lock's own refusal for another holder is another runner, which owns the page and the heartbeat, so this
    one writes neither: a lock that cannot be taken for any other reason, and anything after it is held, the loop's opening
    included, is this runner's own ending."""
    now = utc_clock(now)                    # every instant the runner records is UTC, where its clock is taken in
    if not _fs_probe.is_dir(root):                   # no folder: nothing to note and no page or heartbeat to write in it
        return _ending(root, NOT_A_FOLDER, f"{root} is not a folder", now(), lock=NOT_HELD)
    reading = admission(root, stop_in_force(root))  # the preflight decides as every admission does, before anything else
    taken = False
    try:
        beat_holding(root, state="starting", pid=os.getpid(), in_job=_in_job(), at=now().isoformat())  # word, early
        with contextlib.ExitStack() as held:
            try:
                held.enter_context(runner_lock(root))
            except WorkspaceRefused as exc:  # only the lock's own refusal, and only for another holder, is another runner
                if exc.code == HELD_BY_ANOTHER:  # the live runner owns the page and the heartbeat: this one writes neither
                    code, why, status, _ = (_stopped(reading) if reading else (
                        RUNNER_ALIVE, "A runner is already alive on this folder; this one did nothing.", 1, ""))
                    return _ending(root, code, why, now(), status=status, lock=NOT_HELD, reading=reading)
                return _ending(root, CANNOT_OPEN, f"The runner's lock could not be taken: {exc}"[:500], now(),
                               lock=UNTAKEN, reading=reading)
            taken = True
            try:
                if reading:                 # a stop at the preflight ends the run first, now as the lock's holder
                    code, why, status, state = _stopped(reading)
                    return _ending(root, code, why, now(), status=status, state=state, lock=HOLDS, reading=reading)
                settings = read_settings(root)
                code, why, reading = _gated(root, settings)
                if code:
                    return _ending(root, code, why, now(), lock=HOLDS, reading=reading)
                loop, reader = open_loop(root, now=now, pinned=_pinned(reading), settings=settings)
                if unsafe:
                    return _ending(root, CACHED_BYTECODE, unsafe[:500], now(), lock=HOLDS, reading=reading)
                return Runner(loop, now=now, sleep=sleep, reader=reader).run()
            except DomainChanged as exc:
                return _ending(root, FROZEN_CHANGED, str(exc)[:500], now(), lock=HOLDS, reading=reading)
            except Exception as exc:  # noqa: BLE001 - the folder or the person's own code: say why, and leave word
                return _ending(root, CANNOT_OPEN, f"The loop could not be opened: {type(exc).__name__}: {exc}"[:500],
                               now(), lock=HOLDS, reading=reading)
    except Exception as exc:  # noqa: BLE001 - the lock could not be taken, or let go: this runner's own, said
        return _ending(root, CANNOT_OPEN, f"The runner's lock could not be {'let go' if taken else 'taken'}: "
                       f"{type(exc).__name__}: {exc}"[:500], now(), lock=NOT_HELD if taken else UNTAKEN, reading=reading)


def _stopped(reading: Stop) -> tuple[str, str, int, str]:
    """How a run ends on a stop in force at its preflight: the code, why, the exit status and the state. A STOP file a
    person wrote ends it as asked (status 0); any other stop in force is a refusal."""
    stopped = reading.code == STOPPED
    by_file = stopped and bool(reading.seen.by_file(reading.start))
    why = (reading.reason if by_file else f"a stop is in force, so nothing ran ({reading.reason}): only a new "
           "g6_improve_start undoes that"[:400] if stopped else f"{reading.reason}, so nothing ran"[:500])
    return reading.code, why, 0 if by_file else 1, "stopped" if stopped else "not-running"


#: A person's acts on a folder, each given only in the client's dialog, through its tool (``g6.mcp.improve``).
DIALOG = {"enrol": ("Enrolment", "g6_improve_enrol"), "resume": ("Lifting a pause", "g6_improve_resume"),
          "demote": ("Taking a generation back", "g6_improve_demote")}
#: The code ``g6_improve_start`` gives the same fact: what the person read no longer stands.
TERMS_CHANGED = "G6_E_LOOP_TERMS_CHANGED"


def _dialog_only(act_name: str) -> int:
    """The command line's answer to a person's act: it records nothing, and says where the act is done."""
    what, tool = DIALOG[act_name]
    print(f"{what} is done from a client session over MCP: {tool} asks the person in the client's dialog, and nothing "
          f"else records it. Nothing was recorded ({CONSENT_DIALOG_ONLY}).", file=sys.stderr)
    return 1


def enrol(root: Path, who: str = "") -> int:
    return _dialog_only("enrol")


def resume(root: Path, who: str = "") -> int:
    return _dialog_only("resume")


def demote(root: Path, generation: int = 0, who: str = "") -> int:
    return _dialog_only("demote")


def held(log: CycleLog | None) -> str:
    """What holds the ticks until a person lifts it: the pause on record, or what the cycles themselves say."""
    return (log.paused() or must_stop(log)) if log is not None else ""


#: The fields of a person's act's binding that the act itself uses: the bytes it runs, and the settings it runs on.
FILE_SHA = "Python file SHA-256"
SETTINGS_DIGEST = "Settings digest"
#: The fields of a demotion's binding that name what it restores (``g6.metaharness.shadow.restores``), by the name the
#: demotion gives each when it is about to write (``ShadowHarness.demote``).
RESTORING = {"generation": "Goes back to generation", "profile_digest": "Profile it goes back to (SHA-256)",
             "undoes": "Takes back the adoption of generation"}
#: The fields of a person's act's binding that name the G6 the act runs, on the Python of this server: the folder its
#: ``g6`` is loaded from, and that code by digest, by the rule an enrolment freezes it with (``envelope_sha256``).
G6_FOLDER = "G6 it runs"
G6_SHA = "G6 code SHA-256"


def _g6_terms(settings: Mapping[str, Any]) -> dict[str, str]:
    """What a person's act's binding names of the G6 it runs (``G6_FOLDER``, ``G6_SHA``), read of the ``g6`` this process
    imported. ``g6.mcp.improve`` starts the act on its own import path (``_import_path``), so the act's process imports
    G6 from the folder the server's was loaded from, and reading these again there, before it runs anything, refuses
    any other G6, or this one changed. A pinned interpreter imports the G6 installed for it, which the server cannot
    read without running it, so the binding names it by that interpreter."""
    if settings.get("python"):
        return {G6_FOLDER: "the G6 installed for the Python it runs on, isolated from PYTHONPATH and the folder"}
    return {G6_FOLDER: str(Path(g6.__file__).resolve().parent), G6_SHA: envelope_sha256()}


def person_terms(act_name: str, root: Path, *, generation: int | None = None) -> dict[str, Any]:
    """The binding of a person's act on ``root``: all its dialog shows and the act stands on, read once from the folder as
    it is now, as the fields the dialog shows (``g6.mcp.consent.question``). That is the folder, the Python file by path
    and digest (the only bytes the act runs), the interpreter and the G6 it runs (``_g6_terms``), the whole settings file
    by digest, the enrolment on record, what holds the ticks for a pause, and for one taken back the generation, the
    chain, and what taking it back restores, by the one rule that decides it (``g6.metaharness.shadow.restores``).
    ``g6.mcp.improve`` builds the dialog from it and passes it to the act, which reads it again under the folder's lock
    before it runs or records anything (``act``), so a change in between runs and records nothing."""
    settings = read_settings(root)
    path = root / CYCLE_LOG
    log = CycleLog(path) if _fs_probe.is_file(path) else None
    enrolled = log.enrolled() if log is not None else None
    domain_file = settings.get("domain_file")
    bound: dict[str, Any] = {"Folder": str(root), "Python file": str(domain_file), FILE_SHA: file_digest(domain_file),
                             "Runs on": settings.get("python") or "the Python of this server", **_g6_terms(settings),
                             SETTINGS_DIGEST: digest_of(settings), "Enrolment record id": enrolment_id(log)}
    if enrolled is not None and act_name == "enrol":
        bound |= {"It replaces the enrolment by": f"{enrolled['by']} (the name they gave)",
                  "Enrolment it replaces": enrolment_digest(log)}
    elif enrolled is not None:
        bound |= {"Domain": str(enrolled.get("domain", "")), "Enrolled by": f"{enrolled['by']} (the name they gave)",
                  "Enrolment on record": enrolment_digest(log)}
    if act_name == "resume":
        bound |= {"Paused because": held(log), "Cycles on record": len(log.cycles()) if log is not None else 0}
    if act_name == "demote":
        chain, found = lineage(root / "workspace"), restores(root / "workspace") or {}
        head = chain["recent"][-1] if chain["recent"] else {}
        bound |= {"Generation": generation, "Its change": str(head.get("change", "")),
                  "Measured": json.dumps(head.get("measured", {}), sort_keys=True, default=str),
                  **{label: found.get(name) for name, label in RESTORING.items()}, "Chain of generations": digest_of(chain)}
    return bound


_ABSENT = object()


def moved(act_name: str, root: Path, bound: Any, *, generation: int | None = None) -> list[str]:
    """The parts of a person's binding (``person_terms``) that no longer stand on ``root``, by name: each whose value
    moved, appeared or went, the whole folder when it no longer reads (a bound file that does not read has moved), or
    the binding itself when what was given is none. Empty while all the person read stands. It is the one rule for
    whether their agreement still stands: ``g6.mcp.improve`` applies it first once they have answered, before anything
    else it checks, so a change to what they read is named as one, and the act's process applies it again under the
    folder's lock (``act``)."""
    if not isinstance(bound, Mapping):
        return ["the binding its dialog was built from"]
    try:
        now = person_terms(act_name, root, generation=generation)
    except (OSError, ValueError, LedgerError) as exc:
        return [f"the folder, which no longer reads ({type(exc).__name__})"]
    return sorted(name for name in {*bound, *now} if bound.get(name, _ABSENT) != now.get(name, _ABSENT))


#: What each person's act replies when it is done (``g6.mcp.improve.ACT_DONE`` names the same), and the parts it
#: writes, as its reply names them in ``recorded``: the act's own effect first, which is what counts, then any note.
DONE = {"enrol": ENROLLED, "resume": RESUMED, "demote": DEMOTED}
#: The keys every reply's envelope carries, beside what a reply adds of its own.
_ENVELOPE_KEYS = frozenset(_blocked("G6_E_LOOP_STATUS", "", "-")) | {"recorded"}
ACT_PARTS = {"enrol": ("the enrolment",), "resume": ("the lifted pause",),
             "demote": ("the demotion", "its note in the constraint log")}


def on_record(request: Mapping[str, Any]) -> dict[str, bool]:
    """Each part of a person's act (``ACT_PARTS``) with whether its folder holds it now, read back from the folder's
    files afresh, as a reopened folder shows it, and never from which of the act's steps raised. The enrolment is a
    row written with the request's unique id; the lifted pause, a folder nothing holds; the demotion,
    a head one generation on from the one named, the person's rollback; its note, the constraint log's row of that
    demotion, by the person, at that generation. ``OSError``, ``ValueError`` or ``LedgerError`` when the request names no
    act on a folder or the records do not read, and then nothing can say what of the act counts."""
    name, folder, bound = request.get("act"), request.get("folder"), request.get("binding")
    if name not in ACT_PARTS or not folder or not isinstance(bound, Mapping):
        raise ValueError("the request names no person's act on a folder")
    root, who = Path(str(folder)).resolve(), utf8_text(str(request.get("who", ""))).strip()
    path = root / CYCLE_LOG
    log = CycleLog(path) if _fs_probe.is_file(path) else None
    if name == "enrol":
        row = log.record("enrolled", str(request.get("record_id", ""))) if log is not None else None
        return {"the enrolment": row is not None}
    if name == "resume":
        return {"the lifted pause": log is not None and not held(log)}
    after = int(request.get("generation") or 0) + 1
    chain = lineage(root / "workspace", last=1)
    head = chain["recent"][-1] if chain["recent"] else {}
    return {"the demotion": chain["current"] == after and head.get("kind") == "rollback" and head.get("asked_by") == who,
            "its note in the constraint log": log is not None and any(
                kind == "demoted" and body.get("by") == who and body.get("head_version") == after
                for kind, body in log._rows())}


def as_recorded(request: Mapping[str, Any], reply: dict[str, Any] | None, failed: BaseException | None = None) -> dict:
    """The reply to a person's act, decided by what its folder holds once the act is over (``on_record``), never by
    which of its steps raised. With the act's effect on record it is the act done, whatever failed after, naming any
    part that is not; without it, the act's own refusal as it was, or what failed, which says nothing counts only when
    no part of the act is on record. ``reply``: what the act returned, or ``None`` when it raised ``failed``. Records that
    do not read back say so, and claim nothing either way: the act's own reply keeps its code, done or refused, and one
    that raised says it did not finish. Either way the reply names each part in ``recorded``."""
    name = request["act"]
    why = f"{type(failed).__name__}: {failed}" if failed is not None else str((reply or {}).get("message", ""))
    done = reply is not None and reply.get("completion_state") == "qualified-draft" and reply.get("code") == DONE[name]
    try:
        found = on_record(request)
    except (OSError, ValueError, LedgerError) as exc:
        unknown = f"its folder's records do not read back now ({type(exc).__name__}), so what of it counts is not known"
        if done:
            return {**reply, "recorded": None}
        if reply is not None:                   # its refusal stands, and what of the act is on record is not known
            own = {key: value for key, value in reply.items() if key not in _ENVELOPE_KEYS}
            return _envelope(reply["completion_state"], reply["warning_card"]["code"], f"{why}; {unknown}"[:500],
                             next_action=reply.get("next_action") or "g6_improve_status says what the folder's records "
                             "hold.", **own, recorded=None)
        return _blocked(CANNOT_RECORD, f"the act did not finish ({why}), and {unknown}"[:500],
                        "g6_improve_status says what the folder's records hold.", recorded=None)
    effect = ACT_PARTS[name][0]
    stands = [part for part, held in found.items() if held]
    missing = [part for part, held in found.items() if not held]
    if found[effect] and done and not missing:
        return {**reply, "recorded": found}
    if found[effect]:
        late = f"; not on record: {', '.join(missing)}" if missing else ""
        return _envelope("qualified-draft", DONE[name], f"{effect} is on record, read back from its folder, so the act "
                         f"counts, though the act did not end as done ({why}){late}"[:500],
                         next_action="g6_improve_status shows where the loop stands.", recorded=found)
    if reply is not None and not done and not stands:
        return {**reply, "recorded": found}
    if not stands:
        return _blocked(CANNOT_RECORD, f"the act could not be recorded ({why}): read back from its folder, none of it is "
                        "on record"[:500], "Nothing counts. Free the folder, then call the tool again: the person agrees "
                        "again.", recorded=found)
    return _blocked(CANNOT_RECORD, f"the act could not be recorded ({why}): read back from its folder, {', '.join(stands)} "
                    f"is on record and {', '.join(missing)} is not"[:500], "g6_improve_status shows what stands.",
                    recorded=found)


def act(request: dict[str, Any]) -> dict[str, Any]:
    """A person's act that the client's dialog agreed to (``g6.mcp.improve``), in a process like the runner's, so what an
    enrolment freezes is what a tick on that interpreter compares. ``request["binding"]`` is what the dialog showed
    (``person_terms``). The act holds the folder's lock from reading that binding again, before it runs anything, to its
    write, and refuses on any difference. It runs only the Python file's bytes the binding names, by digest, never the
    current enrolment's, and the enrolment it records freezes those bytes. A demotion writes only the generation and the
    profile the binding names (``RESTORING``): what the harness would restore is checked against them just before its
    row is written. Every reply it gives, done, refused or failed, is decided by what the folder holds once it is over,
    read back (``as_recorded``), so none says what is on record from which step it reached. Like the start, this is a
    check and not a boundary: a process with the owner's rights can reach this code, and an editor that takes no lock
    can still write the folder's files between the last read and the write."""
    name, root, who = request["act"], Path(request["folder"]).resolve(), utf8_text(str(request["who"]))
    if name == "enrol":
        request.setdefault("record_id", uuid4().hex)
    generation, bound = request.get("generation"), request["binding"]
    again = "Call the tool again: the person reads what stands now, in the client's dialog."

    def unchanged(given: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        """``None`` while what the person read still stands (``moved``), and ``given``, what the act is about to write,
        is what it names: for an enrolment the bytes it freezes, for a demotion what it restores. A refusal otherwise,
        naming what moved, which reaches the person only through ``as_recorded``."""
        changed = moved(name, root, bound, generation=generation)
        if not changed and given is not None and not (
                given.get("domain_file") == bound[FILE_SHA] if name == "enrol" else
                all(given.get(field) == bound.get(label) for field, label in RESTORING.items())):
            changed = ["what it was about to write"]
        if not changed:
            return None
        return _blocked(TERMS_CHANGED, f"what the person read is no longer what stands ({', '.join(changed)}), so the act "
                        "went no further"[:500], again)

    try:
        with folder_lock(root):
            refused = unchanged()
            if refused is not None:
                return as_recorded(request, refused)
            try:
                settings = read_settings(root)
                if digest_of(settings) != bound[SETTINGS_DIGEST]:
                    return as_recorded(request, _blocked(TERMS_CHANGED, f"{SETTINGS_FILE} changed after the person read "
                                                         "it, so the act went no further", again))
                loop, _ = open_loop(root, pinned=bound[FILE_SHA], settings=settings)
                loop.beats = False          # only the runner lock's holder writes the heartbeat, and a person's is not it
            except DomainChanged as exc:
                return as_recorded(request, _blocked(FROZEN_CHANGED, str(exc)[:500], again))
            except Exception as exc:  # noqa: BLE001 - the domain file is the person's own code: say why
                return as_recorded(request, _blocked(CANNOT_OPEN, f"The loop could not be opened: {type(exc).__name__}: "
                                                     f"{exc}"[:500]))
            try:
                if name == "enrol":
                    reply = loop.enrol(who, last_check=unchanged, record_id=request["record_id"])
                elif name == "resume":
                    reply = loop.resume(who, last_check=unchanged)
                else:
                    reply = loop.demote(int(generation), who, last_check=unchanged)
            except Exception as exc:  # noqa: BLE001 - a step failed: what counts is what the folder holds, read back
                return as_recorded(request, None, exc)
            return as_recorded(request, reply)
    except WorkspaceRefused:
        return as_recorded(request, _blocked(BUSY, "another operation is running on this folder, so this act went no "
                                             "further", again))


def act_main() -> int:
    """The entry ``g6.mcp.improve`` starts: the request on standard input, the reply as the last line of standard output.
    It refuses, as ``run`` does, where cached bytecode could run in place of G6's source. Each reply it writes says what
    its folder holds of the act, read back (``as_recorded``), or, for a request that names no folder to read, that this
    is not known (``recorded`` is ``None``)."""
    unsafe = _launch_risk()
    try:
        request = _decode_json(sys.stdin.read())
        reply = as_recorded(request, _blocked(CACHED_BYTECODE, unsafe[:500])) if unsafe else act(request)
    except (ValueError, KeyError, TypeError, RecursionError, MemoryError) as exc:
        if isinstance(exc, (RecursionError, MemoryError)):
            exc = ValueError("a JSON record exceeds decoder limits")
        reply = _blocked(CANNOT_OPEN, f"the request could not be read: {type(exc).__name__}", recorded=None)
    sys.stdout.write(json.dumps(reply, default=str) + "\n")
    return 1 if reply["completion_state"] == "blocked-escalated" else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -P -m g6.metaharness.loop",
                                     description="Run G6's self-improvement loop on a folder, or act on it as a person.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run", help="run ticks until a STOP file appears").add_argument("folder")
    for name, (what, tool) in DIALOG.items():
        command = commands.add_parser(name, help=f"{what.lower()} is done over MCP, with {tool}: this records nothing")
        command.add_argument("folder")
        if name == "demote":
            command.add_argument("generation", nargs="?", help="not used")
        command.add_argument("--as", dest="who", default="", help="not used: a name comes only from the client's dialog")
    args = parser.parse_args(argv)
    if args.command == "run":
        return run(Path(args.folder).expanduser().resolve(), unsafe=_launch_risk())
    return _dialog_only(args.command)


__all__ = ["FIRST_REST", "LONGEST_REST", "NAP", "Runner", "act", "act_main", "as_recorded", "demote", "enrol", "held", "main",
           "moved", "on_record", "open_loop", "person_terms", "resume", "run"]
