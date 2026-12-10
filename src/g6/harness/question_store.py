# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 The G6 authors

"""The questions G6 asked about a task and the answers it received (G6 0.3 design, section 3.2 steps 3 and 4; slice 3).

One store per task, keyed by the task's identity (``task_identity``: the repository's top folder and the task's text,
not the base commit, so a commit the agent makes keeps the budget): ``$G6_HOME/questions/<identity>.jsonl``, an
append-only, hash-chained ledger (``g6.core.ledger.ChainLedger``), one writer at a time (the receipt store's sidecar
lock). Its entries, in the order G6 wrote them:

- ``asked``: a question G6 is about to show, as slice 2's record (``Question``, its canonical JSON text), with the
  rule's record when the candidate offered a rule, the candidate it came from and when. Written before the dialog
  opens, under the lock that counts the budget, so two calls never both spend the last question.
- ``shown``: each time the form was shown, what came back (answered, declined, cancelled, skipped, unavailable,
  invalid) and the dialog's times, for the person's time.
- ``answer``: what the person chose, as slice 2's record (``Answer``), and the digest of the executable program the
  dialog showed (empty for answers recorded without that program). Sidecar presence never supplies this digest.
  The ledger's own rule refuses an answer whose
  question is not an ``asked`` entry before it, and a second answer to one question, on every write and every read:
  the store accepts answers only for questions G6 asked.
- ``more``: the person let G6 ask one more question on this task, in a form G6 showed them.

Every entry is bound to the task it was written for: its body names the task's identity (``task``), and an entry read
under another identity is refused, so a ledger copied to another task's or repository's name enforces nothing there.

The budget is one question per task by default (owner, 2026-11-06), persistent across retries and MCP calls: the
person sets another default where the server is registered (``G6_QUESTIONS_PER_TASK``, 0 for none; the agent cannot
set it, as the server reads it from its own environment), and asks for one more in the form. A value that is set and
cannot be read, a blank one included, allows none. A question asked and not answered (declined, cancelled, skipped, or
never shown) stays pending and is shown again before any new one, so it costs nothing more. The standard of confirmed
expectations is derived from the answers, in order, every time it is read: an answer that contradicts an accepted one
starts a superseding standard, as slice 2 decided.

After each write G6 keeps the chain's head beside the store (``<identity>.head``), and every open checks the chain
against it. A store whose chain does not check out (a torn last line after a crash, an edit), a file emptied or cut
back to an earlier valid prefix, a head with no store, or anything but a regular file where the store or its head
belongs (a folder, a link) is unreadable, never read as empty. The one gap allowed is a stop between a write and its
head: a chain one entry past the head it kept, from that head, is taken and the head catches up.

The limit, as the receipt store states its own: the store and its head are files on this computer, owned by the same
user as G6. They defend against a store damaged, cut back, replaced or copied from another task, not against a process
running as that user that rewrites the store and its head together (or removes both).
"""
from __future__ import annotations

from g6.core import fs_probe as _fs_probe

import os
import re
import stat
from dataclasses import dataclass, field
from datetime import UTC, datetime
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from uuid import uuid4

from g6.core.ledger import ChainLedger, LedgerError, digest
from g6.core.storage import state_path
from g6.harness.behaviour_question import Candidate, encoded
from g6.harness.confirmed_expectation import (
    NOT_CONFIRMING,
    TIME_FORMAT,
    Answer,
    ConfirmedExpectation,
    ContradictsStandard,
    ExpectationStandard,
    Question,
)
from g6.workforce.receipt_store import _locked

UNREADABLE = "G6_E_QUESTION_STORE_UNREADABLE"
REFUSED = "G6_E_QUESTION_ANSWER_REFUSED"
BUDGET_ENV = "G6_QUESTIONS_PER_TASK"
DEFAULT_BUDGET = 1
MAX_BUDGET = 10
ASKED, SHOWN, ANSWER, MORE = "asked", "shown", "answer", "more"
#: A slot of the task's one budget held for a question that is not a behaviour question (design 17.3: the optional
#: feedback question draws on the same budget). It counts against ``State.left`` like a question asked; only the
#: person's own ``more`` expands the budget.
RESERVED = "reserved"
PURPOSES = ("feedback",)
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")
_INPUT = re.compile(r"input:[0-9a-f]{64}\Z")
# Opaque, process-local custody: a persisted token cannot recreate a session after restart. Strong references
# prevent object-id reuse; bounded eviction withholds old pending questions rather than extending their custody.
_clients: dict[str, tuple[str, object]] = {}
_clients_lock = Lock()


def asking_sources() -> tuple:
    """The sources a question asked now records (``_provenance``): those held so far, including every input admitted
    from a review and this call's arguments. The caller checks them before anything is recorded or spent."""
    from g6.core import cloud_consent as cloud

    capture = cloud.current_capture()
    inputs = sorted(source for source in capture.supplied if _INPUT.fullmatch(source)) if capture is not None else []
    return tuple(dict.fromkeys((*cloud.prompt_sources(), *(cloud.Source(
        source, cloud.sha256('asking-call-input'), source.removeprefix('input:')) for source in inputs))))


def _provenance() -> dict | None:
    """Keep the sources held at ask time, including every input admitted from a review and this call's arguments."""
    from g6.core import cloud_consent as cloud

    capture = cloud.current_capture()
    if capture is None or capture.client is None:
        return None
    inputs = sorted(source for source in capture.supplied if _INPUT.fullmatch(source))
    sources = asking_sources()
    token = uuid4().hex
    with _clients_lock:
        if len(_clients) >= 64:
            del _clients[next(iter(_clients))]
        _clients[token] = capture.client
    return {'version': 'question-sources.v1', 'provider': capture.client[0], 'session': token, 'inputs': inputs,
            'sources': [{'source': s.source_id, 'item': s.item_id, 'content': s.content_sha256, 'recorded': s.recorded}
                        for s in sources]}


def pending_sources(asked: Asked) -> tuple:
    """Record a pending question's own sources before use; admit its inputs only to the provider that sent them.

    Consent is per source and provider (the owner's 11-08 rule): a question built from a call's own input may go back
    to that same provider in any later session (so the person can answer it later, after a reconnect), never to
    another provider or an unknown one. Legacy records and malformed provenance disclose nothing, even if a later
    caller supplies the same text. The consent check on the returned sources still makes every recorded revoke win.
    """
    from g6.core import cloud_consent as cloud
    from g6.harness.behaviour_question import CandidateRefused

    capture, record = cloud.current_capture(), asked.provenance
    try:
        if not isinstance(record, dict) or record.get('version') != 'question-sources.v1':
            raise ValueError('no provenance')
        sources = tuple(cloud.Source(s['source'], s['item'], s['content'], s['recorded']) for s in record['sources'])
        inputs = record['inputs']
        if not sources or not isinstance(inputs, list) or not all(
                isinstance(s, str) and _INPUT.fullmatch(s) for s in inputs) or not set(inputs) <= {
                    s.source_id for s in sources}:
            raise ValueError('incomplete provenance')
        cloud.record_sources(sources)
        provider = record['provider']
        if capture is None or capture.client is None or not isinstance(provider, str) \
                or provider == 'cloud:unknown' or provider != capture.client[0]:
            raise ValueError('another provider or no provider')
        capture.supplied.update(inputs)
        return sources
    except (KeyError, TypeError, ValueError, AttributeError):
        cloud.record_sources((cloud.UNKNOWN,))
        raise CandidateRefused('that pending question has no source custody for this client', cloud.REQUIRED) from None


class StoreUnreadable(Exception):
    """A task's store that cannot be read: its chain does not check out, or the file cannot be opened."""

    def __init__(self, path: Path, why: str) -> None:
        self.path, self.why = path, why
        super().__init__(f"[{UNREADABLE}] the questions G6 holds for this task cannot be read ({why}); move "
                         f"{path.name} aside under $G6_HOME/questions: G6 starts a new store for the task, and the "
                         "answers in the old one are no longer enforced")


class AnswerRefused(ValueError):
    """An answer the store does not take: its question is not one G6 asked, or it was answered already."""


class BudgetSpent(ValueError):
    """No question is left in this task's budget."""


def task_identity(root: Path, task: str) -> str:
    """A task's identity: the digest of its repository's top folder (resolved) and its text, exactly as given."""
    return digest({"repository": str(Path(root).resolve()), "task": task})


def default_budget() -> tuple[int, str]:
    """The questions per task the person allows by default (``G6_QUESTIONS_PER_TASK``, 0 to ``MAX_BUDGET``; one when
    unset), and why a value that is set could not be read. A value G6 cannot read, a blank one included, allows none:
    G6 never asks more than the person said."""
    raw = os.environ.get(BUDGET_ENV)
    if raw is None:
        return DEFAULT_BUDGET, ""
    if raw in tuple(str(value) for value in range(MAX_BUDGET + 1)):
        return int(raw), ""
    return 0, f"{BUDGET_ENV}={raw!r} is not a whole number from 0 to {MAX_BUDGET}, so G6 asks no question"


def _question(text: object) -> Question:
    if not isinstance(text, str):
        raise ValueError("a question is held as its canonical JSON text")
    return Question.from_record(text.encode("ascii"))


def _answer(text: object) -> Answer:
    if not isinstance(text, str):
        raise ValueError("an answer is held as its canonical JSON text")
    return Answer.from_record(text.encode("ascii"))


def _rules(kind: str, ident: str, body: dict, seen, identity: str) -> list[str]:
    """The store's own rules for an entry, given the entries before it (on every write and every read), and last
    that it is bound to this task's identity."""
    found = _kind_rules(kind, ident, body, seen)
    if not found and body.get("task") != identity:
        found = [f"a {kind} entry bound to another task (its task is not this store's identity), as a store copied "
                 "from another task or repository holds: refused"]
    return found


def _kind_rules(kind: str, ident: str, body: dict, seen) -> list[str]:
    """The rules for each kind of entry, given the entries before it."""
    try:
        if kind == ASKED:
            asked = _question(body.get("question"))
            if asked.sha256 != ident:
                return ["an asked entry's id is its question's digest"]
            if body.get("rule"):
                rule = _question(body["rule"])
                same = encoded({k: v for k, v in asked.to_dict().items() if k != "scope"})   # never Python's ==
                if encoded({k: v for k, v in rule.to_dict().items() if k != "scope"}) != same:
                    return ["a rule's question asks the case's question, with another scope only"]
            data = body.get("candidate")
            if not isinstance(data, str) or Candidate.from_record(data).data != data:
                return ["an asked entry holds the candidate it came from, as G6 made it"]
            return []
        if kind == RESERVED:
            ok = body.get("purpose") in PURPOSES and isinstance(body.get("reserved_at"), str) and body["reserved_at"]
            return [] if ok else ["a reservation names its purpose and when it was made"]
        asked = {one: entry for (k, one), entry in seen.items() if k == ASKED}
        shas = {sha: one for one, entry in asked.items() for sha in (one, *(
            [_question(entry["rule"]).sha256] if entry.get("rule") else []))}
        if kind == SHOWN:
            return [] if body.get("question_sha256") in asked else ["a showing names a question G6 asked"]
        if kind == ANSWER:
            answer = _answer(body.get("answer"))
            scenario_sha256 = body.get('scenario_sha256', '')
            if not isinstance(scenario_sha256, str) or scenario_sha256 and not _HEX64.fullmatch(scenario_sha256):
                return ["an answer's executable scenario is its shown program's digest, or empty"]
            if answer.sha256 != ident:
                return ["an answer entry's id is its answer's digest"]
            if answer.question_sha256 not in shas:
                return ["an answer to a question G6 did not ask"]
            done = {shas[_answer(entry["answer"]).question_sha256] for (k, _), entry in seen.items() if k == ANSWER}
            if shas[answer.question_sha256] in done:
                return ["a question G6 asked is answered once"]
            return []
        if kind == MORE:
            return [] if body.get("question_sha256") in asked else ["one more question is allowed in a form G6 showed"]
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        return [f"a {kind} entry does not read as one ({exc})"]
    return [f"the store holds no {kind} entries"]


@dataclass(frozen=True)
class Asked:
    """A question G6 asked: the case's record, the rule's (None when no rule was offered), the candidate, when, and
    its number on this task."""

    question: Question
    rule: Question | None
    candidate: Candidate
    asked_at: str
    number: int
    provenance: dict | None = None

    @property
    def shas(self) -> tuple[str, ...]:
        return (self.question.sha256, *((self.rule.sha256,) if self.rule is not None else ()))

    def for_answer(self, answer: Answer) -> Question:
        return self.rule if self.rule is not None and answer.question_sha256 == self.rule.sha256 else self.question


@dataclass(frozen=True)
class State:
    """What a task's store holds, read once: the questions asked, the answers, each showing, the questions the person
    allowed beyond the default, and the budget."""

    asked: tuple[Asked, ...] = ()
    answers: tuple[Answer, ...] = ()
    shown: tuple[dict, ...] = ()
    more: int = 0
    default: int = DEFAULT_BUDGET
    budget_note: str = ""
    superseded: tuple[dict, ...] = field(default=())
    answer_scenarios: dict[str, str] = field(default_factory=dict)
    reserved: tuple[dict, ...] = ()

    @property
    def allowance(self) -> int:
        return self.default + self.more

    @property
    def left(self) -> int:
        return max(0, self.allowance - len(self.asked) - len(self.reserved))

    def answer_to(self, asked: Asked) -> Answer | None:
        return next((one for one in self.answers if one.question_sha256 in asked.shas), None)

    @property
    def pending(self) -> Asked | None:
        """The first question asked and not answered: it is shown again before any new one."""
        return next((one for one in self.asked if self.answer_to(one) is None), None)

    def asked_for(self, answer: Answer) -> Asked:
        return next(one for one in self.asked if answer.question_sha256 in one.shas)

    def standard(self) -> ExpectationStandard:
        return _standard(self)[0]


def _standard(state: State) -> tuple[ExpectationStandard, tuple[dict, ...]]:
    """The standard the answers make, in the order they were given, and each supersession: an answer that confirms
    an outcome is added, and one that contradicts an accepted answer starts a superseding standard."""
    standard, superseded = ExpectationStandard(), []
    for answer in state.answers:
        if answer.option in NOT_CONFIRMING:
            continue
        one = ConfirmedExpectation(state.asked_for(answer).for_answer(answer), answer)
        try:
            standard = standard.with_expectation(one)
        except ContradictsStandard as exc:
            before = standard
            standard = standard.superseding(one)
            superseded.append({"standard": standard.sha256, "supersedes": before.sha256,
                               "replaced": list(exc.contradicted), "by": one.expectation_id})
    return standard, tuple(superseded)


def now() -> str:
    return datetime.now(UTC).strftime(TIME_FORMAT)


class TaskQuestions:
    """One task's store (the module's docstring)."""

    def __init__(self, identity: str) -> None:
        if not isinstance(identity, str) or not _HEX64.match(identity):
            raise ValueError("a task's identity is the SHA-256 task_identity gives")
        self.identity = identity
        self.path = state_path("questions", f"{identity}.jsonl")
        self.head = state_path("questions", f"{identity}.head")

    def exists(self) -> bool:
        """Whether anything is in the store's place or its head's: a store G6 opens (and refuses if it is not one)."""
        return _fs_probe.exists(self.path) or _fs_probe.exists(self.head)

    def _validate(self, kind: str, ident: str, body: dict, seen) -> list[str]:
        return _rules(kind, ident, body, seen, self.identity)

    def _regular(self, path: Path) -> bool:
        """Whether ``path`` holds a regular file (never followed through a link); False when nothing is there."""
        try:
            return stat.S_ISREG(os.lstat(path).st_mode)
        except FileNotFoundError:
            return False

    def _kept(self) -> str | None:
        """The head G6 kept after its last write: None when there is none; ``StoreUnreadable`` for anything else."""
        if not _fs_probe.exists(self.head):
            return None
        try:
            if not self._regular(self.head):
                raise OSError("its head's place holds something that is not a file")
            text = self.head.read_text(encoding="ascii").strip()
        except (OSError, UnicodeError) as exc:
            raise StoreUnreadable(self.path, f"its head cannot be read: {exc}"[:300]) from None
        if not _HEX64.match(text):
            raise StoreUnreadable(self.path, "its head is not the SHA-256 of a ledger entry")
        return text

    def _keep(self, head: str) -> None:
        """Keep ``head``, the chain's last entry, beside the store: written whole and then moved into place."""
        part = self.head.with_name(self.head.name + ".part")
        with part.open("w", encoding="ascii", newline="\n") as handle:
            handle.write(head + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(part, self.head)

    def _open(self) -> ChainLedger:
        """The store's chain, checked against the head G6 kept (the module's docstring); ``StoreUnreadable`` when it
        does not check out."""
        kept = self._kept()
        if _fs_probe.exists(self.path) and not self._regular(self.path):
            raise StoreUnreadable(self.path, "the store's place holds something that is not a file")
        try:
            ledger = ChainLedger(self.path, validate=self._validate)
        except (LedgerError, OSError, UnicodeError, RecursionError, MemoryError) as exc:
            if isinstance(exc, (RecursionError, MemoryError)):
                exc = ValueError("a JSON record exceeds decoder limits")
            raise StoreUnreadable(self.path, str(exc)[:300]) from None
        try:
            if ledger.head() != (kept or ""):
                entries = ledger.entries()
                before = entries[-2]["entry_sha256"] if len(entries) >= 2 else ""
                if not entries or before != (kept or ""):
                    raise StoreUnreadable(self.path, "its chain does not end at the head G6 kept after its last write: "
                                                     "it was emptied, cut back to an earlier prefix, or replaced")
                self._keep(ledger.head())   # a stop between a write and its head: the head catches up
        except (RecursionError, MemoryError):
            raise StoreUnreadable(self.path, "a stored JSON record exceeds decoder limits") from None
        return ledger

    def _append(self, ledger: ChainLedger, kind: str, ident: str, body: dict) -> None:
        """One entry, bound to this task, then its head kept."""
        try:
            ledger.append(kind, ident, {**body, "task": self.identity})
        except (RecursionError, MemoryError):
            raise StoreUnreadable(self.path, "a stored JSON record exceeds decoder limits") from None
        try:
            self._keep(ledger.head())
        except (RecursionError, MemoryError):
            raise StoreUnreadable(self.path, "a stored JSON record exceeds decoder limits") from None

    def state(self) -> State:
        """What the store holds now; ``StoreUnreadable`` when it cannot be read."""
        default, note = default_budget()
        if not self.exists():
            return State(default=default, budget_note=note)
        with _locked(self.path):   # never a line another writer has half written
            return self._read(self._open(), default, note)

    @contextmanager
    def counting(self, standard: ExpectationStandard):
        """Read the standard under the answer writer's lock, and keep it current through evidence issuance."""
        from g6.harness.standard_publication import StandardSuperseded

        default, note = default_budget()
        with _locked(self.path):
            current = self._read(self._open(), default, note).standard()
            if current.sha256 != standard.sha256:
                raise StandardSuperseded()
            yield

    @staticmethod
    def _read(ledger: ChainLedger, default: int, note: str) -> State:
        asked, answers, shown, more = [], [], [], 0
        answer_scenarios, reserved = {}, []
        try:
            for entry in ledger.entries():
                body = entry["body"]
                if entry["kind"] == ASKED:
                    asked.append(Asked(_question(body["question"]), _question(body["rule"]) if body.get("rule") else None,
                                       Candidate(body["candidate"]), body.get("asked_at", ""), len(asked) + 1,
                                       body.get('provenance')))
                elif entry["kind"] == ANSWER:
                    answer = _answer(body["answer"])
                    answers.append(answer)
                    answer_scenarios[answer.sha256] = body.get('scenario_sha256', '')
                elif entry["kind"] == SHOWN:
                    shown.append(dict(body))
                elif entry["kind"] == MORE:
                    more += 1
                elif entry["kind"] == RESERVED:
                    reserved.append(dict(body))
        except (RecursionError, MemoryError):
            raise StoreUnreadable(ledger.path, "a stored JSON record exceeds decoder limits") from None
        state = State(tuple(asked), tuple(answers), tuple(shown), more, default, note,
                      answer_scenarios=answer_scenarios)
        return State(state.asked, state.answers, state.shown, more, default, note, _standard(state)[1], answer_scenarios,
                     reserved=tuple(reserved))

    def ask(self, question: Question, rule: Question | None, candidate: Candidate, *, at: str | None = None) -> Asked:
        """Record ``question`` as asked, before it is shown, when the budget has room (``BudgetSpent`` when not); a
        question already asked is returned as it is, at no cost."""
        default, note = default_budget()
        with _locked(self.path):
            ledger = self._open()
            state = self._read(ledger, default, note)
            for one in state.asked:
                if one.question.sha256 == question.sha256:
                    return one
            if state.left < 1:
                raise BudgetSpent(note or f"the budget of {state.allowance} question(s) for this task is spent")
            Candidate.make(**candidate.to_dict())
            from g6.harness.behaviour_question import CandidateRefused, competition

            code, why = competition(question.outcomes)
            if code:
                raise CandidateRefused(f"the new question's outcomes do not compete: {why}", code)
            self._append(ledger, ASKED, question.sha256, {
                "question": question.record.decode("ascii"), "rule": rule.record.decode("ascii") if rule is not None
                else "", "candidate": candidate.data, "asked_at": at or now(), 'provenance': _provenance()})
            return self._read(ledger, default, note).asked[-1]

    def show(self, asked: Asked, result: str, *, shown_at: str, back_at: str, seconds: float) -> None:
        """Record one showing of ``asked``'s form and what came back."""
        with _locked(self.path):
            ledger = self._open()
            try:
                ident = digest(["shown", asked.question.sha256, len(ledger.entries())])
            except (RecursionError, MemoryError):
                raise StoreUnreadable(self.path, "a stored JSON record exceeds decoder limits") from None
            self._append(ledger, SHOWN, ident, {"question_sha256": asked.question.sha256, "result": result,
                                                "shown_at": shown_at, "back_at": back_at, "seconds": round(seconds, 3)})

    def answer(self, answer: Answer, *, scenario=None) -> State:
        """Record the answer and its shown program in one append; absence never gains custody on a later read.

        ``scenario`` is the program held by the dialog, never inferred from a sidecar. An answer's immutable record
        keeps its existing bytes and meaning. ``AnswerRefused`` when its question was not asked or was answered.
        """
        if type(answer) is not Answer:
            raise AnswerRefused("the store takes the record of what the person chose (an Answer)")
        default, note = default_budget()
        with _locked(self.path):
            ledger = self._open()
            scenario_sha256 = ''
            if scenario is not None:
                state = self._read(ledger, default, note)
                asked = next((one for one in state.asked if answer.question_sha256 in one.shas), None)
                if asked is None or not scenario.matches(asked.for_answer(answer)):
                    raise AnswerRefused('the executable scenario was not shown for this answer')
                scenario_sha256 = scenario.sha256
            try:
                self._append(ledger, ANSWER, answer.sha256, {"answer": answer.record.decode("ascii"),
                                                          'scenario_sha256': scenario_sha256})
            except LedgerError as exc:
                raise AnswerRefused(f"[{REFUSED}] {exc}") from None
            return self._read(ledger, default, note)

    def reserve(self, purpose: str, *, at: str | None = None) -> str:
        """Hold one slot of this task's budget for ``purpose`` (one of ``PURPOSES``), under the lock that counts the
        budget, before anything is shown: ``BudgetSpent`` when no question is left. The reservation's id."""
        if purpose not in PURPOSES:
            raise ValueError("a slot is reserved for a known purpose")
        default, note = default_budget()
        with _locked(self.path):
            ledger = self._open()
            state = self._read(ledger, default, note)
            if state.left < 1:
                raise BudgetSpent(note or f"the budget of {state.allowance} question(s) for this task is spent")
            try:
                ident = digest([RESERVED, purpose, len(ledger.entries())])
            except (RecursionError, MemoryError):
                raise StoreUnreadable(self.path, "a stored JSON record exceeds decoder limits") from None
            self._append(ledger, RESERVED, ident, {"purpose": purpose, "reserved_at": at or now()})
            return ident

    def allow_more(self, asked: Asked, *, by: str, at: str | None = None) -> None:
        """Record that the person, in ``asked``'s form, let G6 ask one more question on this task."""
        with _locked(self.path):
            ledger = self._open()
            try:
                ident = digest(["more", asked.question.sha256, len(ledger.entries())])
            except (RecursionError, MemoryError):
                raise StoreUnreadable(self.path, "a stored JSON record exceeds decoder limits") from None
            self._append(ledger, MORE, ident, {"question_sha256": asked.question.sha256, "by": by, "at": at or now()})


__all__ = ["ANSWER", "ASKED", "AnswerRefused", "Asked", "BUDGET_ENV", "BudgetSpent", "DEFAULT_BUDGET", "MAX_BUDGET",
           "MORE", "PURPOSES", "REFUSED", "RESERVED", "SHOWN", "State", "StoreUnreadable", "TaskQuestions", "UNREADABLE",
           "default_budget",
           "now", "task_identity"]
