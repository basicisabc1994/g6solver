# SPDX-License-Identifier: Apache-2.0
"""Source/provider admission shared by model callers and MCP egress (design 16).

The host is trusted. The ledger is not an authentication service against code
running as the same OS user. A process controlling the server environment, including
its search path, can still decide which program runs. An OS lock serialises reading, disclosure and sending
with revocation; an admitted in-flight send finishes before revocation returns.
"""
from __future__ import annotations

import contextvars
import errno
import hashlib
import json
import os
import re
import threading
import uuid
from copy import deepcopy
from collections.abc import Iterator, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from pydantic_core import to_jsonable_python

from g6.core.ledger import ChainLedger, digest
from g6.core.llm import LLMError
from g6.core.model_calls import carried_into_thread
from g6.core.storage import contained, g6_home, plain_file

REQUIRED = 'G6_E_CLOUD_CONSENT_REQUIRED'
STATE_UNAVAILABLE = 'G6_E_CLOUD_CONSENT_STATE'
# An ordinary revoke row for an identifier no producer sends; older readers accept it.
SUSPENSION_SOURCE = 'g6_calling_client_suspended'
PROVIDER_ID = re.compile(r'(?:anthropic:(?:claude_code|api)|openai:(?:codex|api)|openrouter:api|endpoint:[0-9a-f]{64})\Z')
PROVIDER_ALIASES = {'codex': 'openai:codex', 'openai': 'openai:codex',
                    'claude': 'anthropic:claude_code', 'claude-code': 'anthropic:claude_code',
                    'claude code': 'anthropic:claude_code', 'claude_code': 'anthropic:claude_code',
                    'anthropic': 'anthropic:claude_code'}


def canonical_provider(text: str) -> str | None:
    text = text.strip().lower()
    if PROVIDER_ID.fullmatch(text) or text == 'cloud:unknown':
        return text
    return PROVIDER_ALIASES.get(text)


class NegativeNameRefused(ValueError):
    """The provider suspension was saved, but the named source was refused."""


class NegativeNameUnsaved(LLMError):
    """The suspension was saved, but a later required named write failed."""


WITHHELD = ('Results were withheld from a source not shared with this provider. '
            'Use g6_cloud_grant with the source or repository and provider; '
            'only acceptance in the client dialog grants sharing.')
# Scope ids G6 tells a person to name are never relative folder names.
_PUBLIC_SCOPES = frozenset({'unrecorded', 'repositories', 'model_inputs', 'agent_environment', 'jobs', 'workflows',
    'missions', 'improvement', 'host_configuration', 'completion_history', 'component_catalogue',
    'component_data', 'consent_metadata', 'host:configuration', 'host:execution-boundary'})
_ID = re.compile(r'[A-Za-z0-9_.:-]{1,200}\Z')
_HASH = re.compile(r'[0-9a-f]{64}\Z')
#: Guards which taking of the lock is in force (``_CURRENT``) and who uses it; a thread waits on it for the lock.
_TAKEN = threading.Condition()
#: The short lock on the ledger's bytes: each append holds it (inside the lock) while it writes, and the read ahead of
#: a send (``refuse_unshared``) holds it alone, so that read never waits for a send that is out.
_WRITE = threading.RLock()
# Session guidance and failed-negative vetoes are separate process-local state.
# Neither can authorise a send; failed negatives are bound to the ledger folder and provider.
_DECLINE_LOCK = threading.Lock()
_LOCAL_CONSENT: dict = {}
_UNSAVED_NEGATIVES: dict[str, str] = {}
_NEGATIVES_IN_PROGRESS: dict[tuple[str | None, str], int] = {}
_NEGATIVE_GENERATIONS: dict[tuple[str | None, str], int] = {}
_FRESH_GRANTS: dict[tuple[str | None, str], set[str]] = {}
_PATIENT: contextvars.ContextVar[bool] = contextvars.ContextVar('g6_negative_patient_lock', default=False)
_SOURCES: contextvars.ContextVar[tuple[Source, ...]] = contextvars.ContextVar('g6_request_sources', default=())
_CAPTURE: contextvars.ContextVar[Capture | None] = contextvars.ContextVar('g6_source_capture', default=None)
_POLICY: contextvars.ContextVar[bool] = contextvars.ContextVar('g6_consent_io', default=False)
_REFUSAL_TELL: contextvars.ContextVar[tuple] = contextvars.ContextVar('g6_consent_refusal_observers', default=())
_PROMPT_STATE: contextvars.ContextVar[tuple] = contextvars.ContextVar('g6_prompt_state', default=())
#: The admitted send this context is inside of (``_Hold``). A host session's launch step is checked again inside its
#: session's admission, on the send's own thread or on a thread the send's step started with a copy of its context: it
#: is decided under the send's hold and never waits on the lock that send holds. A fresh thread, a thread started for
#: work of its own (one ``model_calls`` carried the context into, ``_Hold.here``), a context copied anywhere else, or
#: one still alive after the send ended takes the lock itself.
_HELD: contextvars.ContextVar[_Hold | None] = contextvars.ContextVar('g6_consent_held', default=None)


class _Lock:
    """One taking of the lock (one at a time in the process, and across processes by the file mutex it holds): the
    sharing state read under it; the guard every read, decision and append under it holds, so threads take turns; and,
    per thread, how many sends (or reads) under it are out. It is let go when the last of them ends, by whichever
    thread ends it: a send that ends never waits for the sends admitted under it, and revocation waits for them all."""

    def __init__(self) -> None:
        self.ledger: ChainLedger | None = None
        self.guard = threading.RLock()
        self.users: dict[int, int] = {}
        self.held = ExitStack()


_CURRENT: _Lock | None = None


@dataclass(eq=False)
class _Hold:
    """An admitted send: its lock, its terms (provider, sources, disclosed), whether it is still out, and the mark of
    the latest thread start its context was carried into (``model_calls.carried_into_thread``) when it was admitted."""
    lock: _Lock
    send: tuple[str, frozenset, bool]
    carried: object | None = None
    calling_client: bool = False
    supplied: tuple[str, ...] = ()
    requester: bool = False
    live: bool = True

    def here(self) -> bool:
        """Whether this context is inside the send: copied from inside it by the send's own step (an explicit copy, a
        pool task, an asyncio task), never one carried into a thread started for work of its own since it was
        admitted. Read under ``_TAKEN`` for an answer that holds."""
        return self.live and self.carried is carried_into_thread()


@contextmanager
def telling_refusals(tell):
    """Let a supervising loop latch a withheld send before a wrapper handles its error.

    This observes a refusal; it cannot authorise sending or alter its cause.
    A loop can end its tick here, as it does for a provider classifier refusal.
    """
    token = _REFUSAL_TELL.set((*_REFUSAL_TELL.get(), tell))
    try:
        yield
    finally:
        _REFUSAL_TELL.reset(token)


def _refusal(error):
    for tell in _REFUSAL_TELL.get():
        tell(error)
    return error


def sha256(data: str | bytes) -> str:
    return hashlib.sha256(data.encode('utf-8') if isinstance(data, str) else data).hexdigest()


def repository_source(repo: str | Path) -> str:
    """Repository ids keep the resolved folder's exact case, folding only the Windows drive letter.

    Limit: existing stored Windows repository grants stop matching once after this change, and G6 asks again.
    """
    given = Path(repo)
    root = given.anchor if given.is_absolute() else Path.cwd()
    resolved = contained(root, repo, refuse_links=True)
    words = str(resolved)
    if os.name == 'nt':
        words = words[:1].upper() + words[1:]
    return 'repository:' + sha256(words)


def input_source(text: str) -> str:
    """An exact caller-supplied input, never silently attributed to a repository."""
    return 'input:' + sha256(text)


def source_id(source: str) -> str:
    """Opaque source ids stay ids; a path becomes its canonical repository/file scope."""
    if not isinstance(source, str) or not source.strip():
        raise ValueError('a source or repository must be named')
    if _ID.fullmatch(source) and source not in ('.', '..'):
        return source
    return repository_source(source)


@dataclass(frozen=True)
class Source:
    source_id: str
    item_id: str
    content_sha256: str
    recorded: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.recorded, bool):
            raise ValueError('source provenance must state whether it was recorded')
        if not _ID.fullmatch(self.source_id) or not _HASH.fullmatch(self.item_id):
            raise ValueError('sources need an opaque scope id and a hashed file/passage id')
        if not _HASH.fullmatch(self.content_sha256):
            raise ValueError('sources need a content digest')

    @classmethod
    def text(cls, source: str, item: str, text: str | bytes) -> Source:
        return cls(source_id(source), sha256(item), sha256(text))


UNKNOWN = Source('unrecorded', sha256('unrecorded'), sha256('unrecorded'), False)


def withheld_message(provider: str, sources: Sequence[Source] = ()) -> str:
    """Only scope identifiers and recipient identity; never file names or source bytes."""
    recipient = provider if _ID.fullmatch(provider) else 'cloud:unknown'
    capture = _CAPTURE.get()
    supplied = capture.supplied if capture is not None else ()
    def label(scope):
        opaque = any(scope.startswith(prefix) and _HASH.fullmatch(scope[len(prefix):])
                     for prefix in ('repository:', 'input:'))
        return scope if scope in _PUBLIC_SCOPES or opaque or input_source(scope) in supplied else 'source:' + sha256(scope)
    scopes = ', '.join(dict.fromkeys(label(s.source_id) for s in sources)) or 'unrecorded'
    return f'{WITHHELD} Withheld source identifiers: {scopes}. Provider: {recipient}.'


@dataclass
class Capture:
    sources: list[Source] = field(default_factory=list)
    client: tuple[str, object] | None = None
    supplied: set[str] = field(default_factory=set)
    client_arguments: dict | None = None
    client_roots: tuple[Path, ...] = ()
    client_repositories: set[str] = field(default_factory=set)
    # Host-set only while reviewing this checked client repository. Ordinary tools have no purpose grant.
    review_repository: str = ''
    outputs: dict[int, tuple[object, str, tuple[Source, ...], dict]] = field(default_factory=dict)
    job: dict[str, str] | None = None
    expected_tool: object | None = None
    returned: tuple[object, str, tuple[Source, ...] | None, bool, dict] | None = None
    review_unsent: bool = False
    refused_provider: str = ''
    model_calls: list[dict] = field(default_factory=list)
    parent: Capture | None = field(default=None, repr=False, compare=False)
    live: bool = field(default=True, repr=False, compare=False)


def record_sources(sources: Sequence[Source]) -> None:
    capture = _CAPTURE.get()
    if capture is not None:
        capture.sources.extend(s for s in sources if s not in capture.sources)


def current_sources() -> tuple[Source, ...]:
    # Observing a read does not establish that a request contains no other data.
    # Only an explicit request construction can supply complete provenance.
    return _SOURCES.get()


def current_capture() -> Capture | None:
    return _CAPTURE.get()


def calling_capture() -> Capture | None:
    """Only a running request (or an owned job's running snapshot) supplies client authority."""
    capture = _CAPTURE.get()
    while capture is not None and capture.client is None:
        capture = capture.parent
    return capture if capture is not None and capture.live else None


def boundary_sources(declared: Sequence[Source] = (), *, carried: Sequence[Source] = (),
                     directories: Sequence[str | Path] = (), inherit: bool = True) -> tuple[Source, ...]:
    """Join origins at a boundary; a producer may add scope, never erase origin.

    ``carried`` is the provenance attached at entry (including UNKNOWN). Paths
    exposed to a process's file tools are data sources even before it reads them.
    Empty operational controls use ``inherit=False`` at their host factory;
    content sends always inherit the enclosing request.
    """
    refs = (*(_SOURCES.get() if inherit else ()), *carried, *declared,
            *(Source.text(repository_source(path), 'process-readable-directory', '') for path in directories))
    return tuple(dict.fromkeys(refs))


def client_repository(repo: str | Path) -> None:
    """Record a declared repository only inside a root supplied by this request's client.

    A tool's repo argument alone never declares workspace authority. Resolve without
    links using the same containment rule as repository_source; retain only scope ids.
    """
    capture = calling_capture()
    if capture is None:
        return
    for root in capture.client_roots:
        try:
            resolved = contained(root, repo, refuse_links=True)
            scope = repository_source(resolved)
        except (OSError, ValueError):
            continue
        capture.client_repositories.add(scope)
        return


def _output_digest(value):
    return digest(to_jsonable_python(value))


def bind_output(value, sources: Sequence[Source], *, metadata: dict | None = None):
    """Bind a reviewed producer's complete source set to this value and its exact JSON bytes.

    This is a host-code contract, never a tool argument. An empty source set is
    an explicit declaration that this value has no personal data (e.g. job status).
    Unannotated outputs remain UNKNOWN even if some reads were observed.
    """
    capture = _CAPTURE.get()
    if capture is not None:
        refs = boundary_sources(sources, inherit=bool(sources))
        old = capture.outputs.get(id(value))
        if old is not None and old[0] is value:
            refs = boundary_sources(refs, carried=old[2], inherit=False)
        content_hash = _output_digest(value)
        if metadata is None:
            metadata = old[3] if old is not None and old[0] is value and old[1] == content_hash else {}
        capture.outputs[id(value)] = (value, content_hash, refs, dict(metadata))
        record_sources(refs)
    return value


def output_sources(value) -> tuple[Source, ...] | None:
    capture = _CAPTURE.get()
    try:
        stored = capture.outputs.get(id(value)) if capture is not None else None
        if stored is None or stored[0] is not value:
            return None
        if stored[1] == _output_digest(value):
            return stored[2]
    except (ValueError, TypeError):
        if stored is None or stored[0] is not value:
            return None
    refs = boundary_sources((UNKNOWN,), carried=stored[2], inherit=False)
    capture.outputs[id(value)] = (stored[0], stored[1], refs, stored[3])
    record_sources(refs)
    # Preserve the public "no binding for these bytes" result. The capture and
    # any later rebind still retain UNKNOWN, so a declaration cannot bless the
    # mutation merely because callers observe this compatibility sentinel.
    return None


def output_metadata(value) -> dict:
    """Host-declared control fields for exactly this result, never a grant."""
    capture = _CAPTURE.get()
    try:
        stored = capture.outputs.get(id(value)) if capture is not None else None
        return dict(stored[3]) if stored is not None and stored[0] is value and stored[1] == _output_digest(value) else {}
    except (ValueError, TypeError):
        return {}


def freeze_output(value, *, snapshot=...):
    """Serialise once and match that snapshot to the existing receipt.

    Never re-read a live object to establish the provenance of frozen bytes:
    it could change between serialisation and the receipt check.
    """
    # Keep the producer's field order (compact reviews put the report first).
    body = json.dumps(to_jsonable_python(value if snapshot is ... else snapshot),
                      separators=(',', ':'), allow_nan=False)
    capture = _CAPTURE.get()
    stored = capture.outputs.get(id(value)) if capture is not None else None
    if stored is None or stored[0] is not value:
        return body, None, {}
    # Receipts use canonical JSON; compare only the already-frozen bytes.
    if stored[1] != digest(json.loads(body)):
        refs = boundary_sources(carried=(*stored[2], UNKNOWN), inherit=False)
        capture.outputs[id(value)] = (stored[0], stored[1], refs, stored[3])
        record_sources(refs)
        return body, refs, {}
    return body, stored[2], deepcopy(stored[3])


def read_retained(path: Path, expected: str) -> bytes:
    """One read supplies both the completion-digest check and the returned bytes."""
    body = path.read_bytes()
    if not isinstance(expected, str) or not _HASH.fullmatch(expected) or sha256(body) != expected:
        raise ValueError('retained content has no matching completion digest')
    return body


def write_retained(path: Path, body: bytes) -> None:
    """Publish serialized completion bytes and their digest, failing closed on interruption.

    Replacing the content first can leave a stale digest after a crash. Readers
    then withhold it; they never infer a new receipt from the replacement bytes.
    The producer owns synchronization and supplies bytes serialized once.
    """
    content_spare = path.with_name(path.name + '.new')
    receipt = path.with_suffix('.sha256')
    receipt_spare = receipt.with_name(receipt.name + '.new')
    content_spare.write_bytes(body)
    receipt_spare.write_bytes(sha256(body).encode('ascii'))
    os.replace(content_spare, path)
    os.replace(receipt_spare, receipt)


def _observed_sources(capture):
    refs = []
    while capture is not None:
        refs.extend(capture.sources)
        capture = capture.parent
    return tuple(dict.fromkeys(refs))


def prompt_sources() -> tuple[Source, ...]:
    """Union raw-state receipts and all reads observed before rendering.

    Frameworks hand over their raw state, never infer its origin from rendered
    text. A missing/stale receipt or an unreadable value is unknown. Reads remain
    attached even when a framework copies, formats or serialises a tool result.
    Reconstructed history without its receipts must be recorded again by its
    host producer before a non-local send.
    """
    capture = _CAPTURE.get()
    refs = [*_observed_sources(capture), *_PROMPT_STATE.get()]
    return boundary_sources(carried=refs)


@contextmanager
def prompt_state(*values) -> Iterator[tuple]:
    """Render only the yielded copies, carrying their complete state receipts.

    Copy before rendering so a concurrent update cannot borrow an earlier
    state's receipt. Missing receipts and unreadable copies stay unknown.
    """
    copies, refs = [], []
    for value in values:
        try:
            copied = deepcopy(value)
            if copied is None or type(copied) in (dict, list, tuple) and not copied:
                known = ()
            else:
                _, known, _ = freeze_output(value, snapshot=copied)
        except Exception:
            copied, known = value, None
        copies.append(copied)
        refs.extend(known if known is not None else (UNKNOWN,))
    token = _PROMPT_STATE.set((*_PROMPT_STATE.get(), *refs))
    record_sources(refs)
    try:
        yield tuple(copies)
    finally:
        _PROMPT_STATE.reset(token)


@contextmanager
def request_sources(sources: Sequence[Source]) -> Iterator[None]:
    refs = boundary_sources(sources)
    token = _SOURCES.set(refs)
    record_sources(sources)
    try:
        yield
    finally:
        _SOURCES.reset(token)


@contextmanager
def collect_sources() -> Iterator[Capture]:
    parent = _CAPTURE.get()
    capture = Capture(sources=list(_observed_sources(parent)),
                      outputs=dict(parent.outputs) if parent is not None else {}, parent=parent)
    token = _CAPTURE.set(capture)
    try:
        yield capture
    finally:
        capture.live = False  # copied contexts share the expiry marker, never extend this request/job
        _CAPTURE.reset(token)
        if parent is not None:
            record_sources(capture.sources)
            parent.model_calls.extend(capture.model_calls)
            for identity, stored in capture.outputs.items():
                old = parent.outputs.get(identity)
                if old is not None and old[0] is stored[0]:
                    refs = boundary_sources(carried=(*old[2], *stored[2]), inherit=False)
                    stored = (stored[0], stored[1], refs, stored[3])
                parent.outputs[identity] = stored
            if capture.refused_provider:
                parent.refused_provider = capture.refused_provider


def admitted(provider: str) -> bool:
    """Whether this context is inside an admitted send to ``provider`` that is still out: a host session's launch step
    sends only there."""
    hold = _HELD.get()
    return hold is not None and hold.here() and hold.send[0] == provider


def recheck_model_authority() -> None:
    """Re-read the live basis of an enclosing admission immediately before a model handoff.

    Preparation and model-count observers may end a request or change its inputs.
    A held send serialises revocation, but cannot keep an ended request's exemption.
    Raw Python backends without a consent admission borrow no calling-client basis.
    """
    hold = _HELD.get()
    if hold is not None and hold.here():
        with _locked() as ledger:
            _refuse_unshared(_decisions(ledger), hold.send[0], hold.send[1], hold.supplied,
                             hold.calling_client, hold.requester)


def ledger_path() -> Path:
    return contained(g6_home(), 'cloud_consent/events.jsonl', refuse_links=True)


def _validate(kind, ident, body, seen):
    fields = {'grant': {'source', 'provider', 'time', 'attribution_sha256'},
              'revoke': {'source', 'provider', 'time'},
              'disclosure': {'provider', 'time', 'status', 'payload_sha256', 'sources'}}
    try:
        if kind not in fields or set(body) != fields[kind]:
            return ['unknown consent record or fields']
        if not isinstance(body['provider'], str) or not _ID.fullmatch(body['provider']):
            return ['invalid provider id']
        if datetime.fromisoformat(body['time']).tzinfo is None:
            return ['time needs a timezone']
        if kind in ('grant', 'revoke'):
            if not _ID.fullmatch(body['source']):
                return ['invalid source id']
            if kind == 'grant' and not _HASH.fullmatch(body['attribution_sha256']):
                return ['invalid attribution digest']
        else:
            if body['status'] != 'attempted' or not _HASH.fullmatch(body['payload_sha256']) or not body['sources']:
                return ['invalid disclosure']
            for row in body['sources']:
                if set(row) != {'source', 'item_id', 'content_sha256', 'basis'} or not _ID.fullmatch(row['source']):
                    return ['invalid disclosure source']
                if not _HASH.fullmatch(row['item_id']) or not _HASH.fullmatch(row['content_sha256']):
                    return ['invalid disclosure digests']
                if row['basis'] not in ('client-supplied', 'grant', 'calling_client'):
                    return ['invalid disclosure basis']
    except (KeyError, TypeError, ValueError):
        return ['malformed consent record']
    return []


def _folder() -> Path:
    folder = contained(g6_home(), 'cloud_consent', refuse_links=True)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@contextmanager
def _mutex(folder: Path, name: str) -> Iterator[None]:
    """The OS lock on ``folder/name``, across processes; the caller holds the matching process lock."""
    mutex = contained(folder, name, refuse_links=True)
    descriptor = os.open(mutex, os.O_CREAT | os.O_RDWR, 0o600)
    locked = False
    try:
        opened = os.fstat(descriptor)
        checked = plain_file(mutex)
        if (opened.st_dev, opened.st_ino) != (checked.st_dev, checked.st_ino):
            raise OSError('consent mutex changed')
        if os.name == 'nt':
            import msvcrt
            # Only the required no waits past LK_LOCK's ten attempts; reads and optional writes keep their limit.
            while True:
                try:
                    msvcrt.locking(descriptor, msvcrt.LK_LOCK, 1)
                    break
                except OSError as exc:
                    if not (_PATIENT.get() and name == 'mutex' and exc.errno == errno.EDEADLOCK):
                        raise
        else:
            import fcntl
            fcntl.flock(descriptor, fcntl.LOCK_EX)
        locked = True
        yield
    finally:
        if locked:
            os.lseek(descriptor, 0, os.SEEK_SET)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def _open(folder: Path) -> ChainLedger:
    path = contained(folder, 'events.jsonl', refuse_links=True)
    head = contained(folder, 'head', refuse_links=True)
    if head.exists():
        plain_file(head)
        expected = head.read_text(encoding='ascii')
        if expected and not _HASH.fullmatch(expected):
            raise OSError('consent checkpoint is malformed')
    elif path.exists():
        raise OSError('consent checkpoint is missing')
    else:
        expected = ''
    if path.exists():
        plain_file(path)
    return ChainLedger(path, expect_head=expected, validate=_validate)


def _use(lock: _Lock) -> None:
    """Count one more use of ``lock`` by this thread; the caller holds ``_TAKEN``."""
    ident = threading.get_ident()
    lock.users[ident] = lock.users.get(ident, 0) + 1


def _joined() -> _Hold | None:
    """The admitted send this context is inside of, while that send is out, with this thread counted as a user of its
    lock (``_leave`` ends the use); else None, nothing counted."""
    hold = _HELD.get()
    if hold is None:
        return None
    with _TAKEN:
        if not hold.here():
            return None
        _use(hold.lock)
    return hold


def _take() -> _Lock:
    """The lock, with this thread counted as a user of it. A thread that already uses the lock in force decides under
    it (a thread never waits on a lock it holds itself, as an asyncio task of a loop whose other task's send is out);
    any other thread waits until that lock is let go, then takes the lock and reads the sharing state."""
    global _CURRENT
    with _TAKEN:
        while _CURRENT is not None and threading.get_ident() not in _CURRENT.users:
            _TAKEN.wait()
        lock = _CURRENT
        if lock is not None:
            _use(lock)
            return lock
        lock = _CURRENT = _Lock()
        _use(lock)
    try:
        folder = _folder()
        lock.held.enter_context(_mutex(folder, 'mutex'))
        lock.ledger = _open(folder)
    except BaseException as exc:
        _leave(lock)
        if isinstance(exc, (OSError, ValueError)):
            raise _refusal(LLMError(f'{STATE_UNAVAILABLE}: sharing state could not be read or written; '
                                    'nothing was sent')) from exc
        raise
    return lock


def _leave(lock: _Lock, ending: _Hold | None = None) -> None:
    """End one use of ``lock`` by this thread (and, with ``ending``, that send: a context copied inside it no longer
    counts as inside it). The last use lets the lock go, whichever thread ends it; nothing here waits for another."""
    global _CURRENT
    ident = threading.get_ident()
    with _TAKEN:
        if ending is not None:
            ending.live = False
        left = lock.users[ident] - 1
        if left:
            lock.users[ident] = left
        else:
            del lock.users[ident]
        if lock.users:
            return
    try:
        lock.held.close()
    finally:
        with _TAKEN:
            _CURRENT = None
            _TAKEN.notify_all()


@contextmanager
def _locked() -> Iterator[ChainLedger]:
    """The sharing state, read, decided on and appended to by one thread at a time: inside an admitted send that is
    out, under that send's hold (it never waits on the lock that send holds); anywhere else under the lock, taken."""
    hold = _joined()
    lock = hold.lock if hold is not None else _take()
    token = _POLICY.set(True)
    try:
        with lock.guard:
            yield lock.ledger
    finally:
        _POLICY.reset(token)
        _leave(lock)


def _written() -> dict:
    """The decisions of the sharing state as last written, read under the write lock alone (``_WRITE`` and its file
    mutex, which every append holds while it writes): unlike ``_locked`` it never waits for an admitted send that is
    out. It decides nothing by itself; a send is still let go only under ``_locked``."""
    hold = _joined()
    if hold is not None:
        try:
            with hold.lock.guard:
                return _decisions(hold.lock.ledger)
        finally:
            _leave(hold.lock)
    token = _POLICY.set(True)
    try:
        with _WRITE:
            folder = _folder()
            with _mutex(folder, 'write.mutex'):
                return _decisions(_open(folder))
    except (OSError, ValueError) as exc:
        raise _refusal(LLMError(f'{STATE_UNAVAILABLE}: sharing state could not be read or written; nothing was sent')) from exc
    finally:
        _POLICY.reset(token)


def _append(ledger: ChainLedger, kind: str, body: dict) -> None:
    try:
        with _WRITE, _mutex(ledger.path.parent, 'write.mutex'):
            ledger.append(kind, uuid.uuid4().hex, body)
            head = ledger.path.with_name('head')
            fresh = contained(head.parent, 'head.new', refuse_links=True)
            with fresh.open('w', encoding='ascii', newline='\n') as stream:
                stream.write(ledger.head())
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(fresh, head)
    except (OSError, ValueError) as exc:
        raise _refusal(LLMError(f'{STATE_UNAVAILABLE}: sharing state could not be written; nothing was sent')) from exc


def _time() -> str:
    return datetime.now(UTC).isoformat()


def _decisions(ledger: ChainLedger) -> dict:
    """A grant counts as made after a "no" by its ledger position, not by the moment the person accepted."""
    latest = {}
    grants_by_provider = {}
    for row in ledger.entries():
        body = row['body']
        provider = canonical_provider(body['provider'])
        key_provider = provider or body['provider']
        if row['kind'] == 'revoke':
            if provider and provider != 'cloud:unknown':
                # Ledger order alone withdraws prior grants. Keep an exact negative for supplied-byte admission.
                for key in grants_by_provider.pop(provider, ()):
                    latest[key] = {**latest[key], 'kind': 'withdrawn'}  # Read-only marker; never a ledger row kind.
                latest.setdefault((SUSPENSION_SOURCE, provider), row)
            elif provider is None:
                # An unattributable legacy no suspends both clients, but withdraws no provider's grants.
                for client in ('anthropic:claude_code', 'openai:codex'):
                    latest.setdefault((SUSPENSION_SOURCE, client), row)
        if row['kind'] in ('grant', 'revoke') and body['source'] != SUSPENSION_SOURCE:
            key = body['source'], key_provider
            latest[key] = row
            keys = grants_by_provider.setdefault(key_provider, set())
            if row['kind'] == 'grant':
                keys.add(key)
            else:
                keys.discard(key)
    return latest


def _decision(ledger: ChainLedger, source: str, provider: str) -> tuple[bool, str]:
    row = _decisions(ledger).get((source, provider))
    if row is None:
        return False, ''
    allowed = row['kind'] == 'grant'
    if allowed and unsaved_suspension(provider):
        with _DECLINE_LOCK:
            allowed = row['entry_sha256'] in _FRESH_GRANTS.get((_negative_home(), provider), ())
    with _DECLINE_LOCK:
        if (_NEGATIVES_IN_PROGRESS.get((_negative_home(), provider), 0)
                or _NEGATIVES_IN_PROGRESS.get((None, provider), 0)):
            allowed = False
    # Keep the revision so a dialog can replace an old grant refused by this process's veto.
    return allowed, row['entry_sha256']


def preview(source: str, provider: str) -> tuple[bool, str]:
    with _locked() as ledger:
        return _decision(ledger, source_id(source), provider)


def is_granted(source: str, provider: str) -> bool:
    try:
        return preview(source, provider)[0]
    except LLMError:
        return False


def _grant(source: str, provider: str, revision: str, attribution: str) -> str:
    """Only the elicitation adapter calls this; no MCP answer parameter grants sharing."""
    with _locked() as ledger:
        scope = source_id(source)
        if scope == SUSPENSION_SOURCE:
            raise ValueError('the automatic-sharing suspension identifier cannot be granted')
        if _decision(ledger, scope, provider)[1] != revision:
            return 'stale'
        with _DECLINE_LOCK:
            home = _negative_home()
            if (_NEGATIVES_IN_PROGRESS.get((home, provider), 0)
                    or _NEGATIVES_IN_PROGRESS.get((None, provider), 0)):
                return 'pending'
            keys = ((home, provider), (None, provider))
            generation = tuple(_NEGATIVE_GENERATIONS.get(key, 0) for key in keys)
        _append(ledger, 'grant', {'source': scope, 'provider': provider, 'time': _time(),
                                'attribution_sha256': sha256(attribution)})
        if unsaved_suspension(provider):
            row = _decisions(ledger)[scope, provider]
            with _DECLINE_LOCK:
                # A later no, including a veto without a home, must not make this earlier row fresh.
                if generation == tuple(_NEGATIVE_GENERATIONS.get(key, 0) for key in keys):
                    _FRESH_GRANTS.setdefault((home, provider), set()).add(row['entry_sha256'])
    return 'granted'


def _negative_sources(source: str) -> tuple[str, ...]:
    """Acceptance-pinned extra record for a relative folder under the server folder."""
    if source in _PUBLIC_SCOPES or source in ('g6_operational', SUSPENSION_SOURCE):
        return ()
    given = Path(source)
    if given.is_absolute() or given.drive or ':' in source:
        return ()
    try:
        resolved = contained(Path.cwd(), source, refuse_links=True)
        if resolved.is_dir():
            return (repository_source(resolved),)
    except Exception:
        pass  # An optional lookup never changes the required negative decisions.
    return ()


def _record_negative(source: str, provider: str, *, kind: str = 'revocation') -> tuple[str, ...]:
    scopes, home = [], None
    saved, counted, vetoed = False, False, False
    unnamed = provider == 'cloud:unknown'

    def finish_count():
        nonlocal counted
        if counted:
            with _DECLINE_LOCK:
                key = home, provider
                left = _NEGATIVES_IN_PROGRESS[key] - 1
                if left:
                    _NEGATIVES_IN_PROGRESS[key] = left
                else:
                    del _NEGATIVES_IN_PROGRESS[key]
            counted = False

    def veto():
        nonlocal vetoed
        if vetoed:
            return
        vetoed = True
        # Suspend before resolving the name. Unknown home means provider-only fallback.
        if not unnamed and not saved:
            _memo_negative(SUSPENSION_SOURCE, provider, home, remember=kind)
            with _DECLINE_LOCK:
                for key in tuple(_FRESH_GRANTS):
                    if key[1] == provider and (home is None or key[0] == home):
                        del _FRESH_GRANTS[key]
        try:
            named = scopes or [source_id(source)]
        except Exception:
            named = ()
        for scope in named:
            _memo_negative(scope, provider, home, remember=kind)

    try:
        try:
            home = _negative_home()
        finally:
            if not unnamed:
                with _DECLINE_LOCK:
                    key = home, provider
                    _NEGATIVE_GENERATIONS[key] = _NEGATIVE_GENERATIONS.get(key, 0) + 1
                    _NEGATIVES_IN_PROGRESS[key] = _NEGATIVES_IN_PROGRESS.get(key, 0) + 1
                counted = True
        patient = _PATIENT.set(True)
        try:
            with _locked() as ledger:
                try:
                    if not unnamed:
                        try:
                            _append(ledger, 'revoke', {'source': SUSPENSION_SOURCE, 'provider': provider, 'time': _time()})
                            saved = True
                        finally:
                            if saved:
                                finish_count()
                    try:
                        scopes.append(source_id(source))  # Exactly the release's named scope, after suspension.
                    except Exception as exc:
                        message = ('The source name was refused; nothing was recorded.' if unnamed else
                                   f'The source name was refused. Automatic sharing with {provider} '
                                   'is now off; each source now needs its own grant. ' + withdrawn_words(provider))
                        raise NegativeNameRefused(message) from exc
                    if unnamed or scopes[0] != SUSPENSION_SOURCE:
                        _append(ledger, 'revoke', {'source': scopes[0], 'provider': provider, 'time': _time()})
                    required_head = ledger.head()
                except NegativeNameRefused:
                    raise
                except BaseException:
                    veto()  # Before the consent lock is released to another send.
                    raise
        finally:
            _PATIENT.reset(patient)
    except NegativeNameRefused:
        raise
    except BaseException as exc:
        veto()  # Also covers failure to determine the folder or take/read the lock.
        if isinstance(exc, Exception):
            error = NegativeNameUnsaved if saved else LLMError
            raise _refusal(error(f'{STATE_UNAVAILABLE}: sharing decision could not be saved')) from exc
        raise
    finally:
        finish_count()

    # Acceptance-pinned extra records only. Lookup never holds the consent lock;
    # neither its refusal nor an extra write failure changes the required decisions.
    try:
        extra = () if unnamed else _negative_sources(source)
    except Exception:
        extra = ()
    for scope in extra:
        if scope in scopes:
            continue
        try:
            with _locked() as ledger:
                if ledger.head() != required_head:
                    continue  # Best effort only: never withdraw a grant recorded after the required rows.
                _append(ledger, 'revoke', {'source': scope, 'provider': provider, 'time': _time()})
                required_head = ledger.head()
        except Exception:
            continue
        scopes.append(scope)
    return tuple(scopes)


def revoke(source: str, provider: str) -> dict:
    scopes = _record_negative(source, provider)
    message = ('This source will not be returned to a client G6 cannot name.' if provider == 'cloud:unknown' else
               suspension_words(provider) + ' ' + withdrawn_words(provider))
    if len(scopes) > 1:
        message = 'A folder of that name was recorded too. ' + message
    return {'status': 'revoked', 'source': scopes[0], 'sources': list(scopes), 'provider': provider,
            'message': message}


def _decline(source: str, provider: str, revision: str, recorded: list[str] | None = None) -> str:
    """A person's later decline wins even if a grant arrived while the dialog was open."""
    scopes = _record_negative(source, provider, kind='decline')
    if recorded is not None:
        recorded.extend(scopes)
    return 'declined'


def _negative_home() -> str:
    return os.path.normcase(str(ledger_path().parent))


def _memo_negative(scope: str, provider: str, home: str | None, *, remember: str = '') -> str:
    pair = sha256(json.dumps((home, scope, provider), sort_keys=True))
    with _DECLINE_LOCK:
        if remember:
            if scope == SUSPENSION_SOURCE:
                # Every remembered suspension, the adapter's fallback included, ends earlier fresh grants; a veto
                # without a home ends them in every home.
                key = home, provider
                _NEGATIVE_GENERATIONS[key] = _NEGATIVE_GENERATIONS.get(key, 0) + 1
                for fresh in tuple(_FRESH_GRANTS):
                    if fresh[1] == provider and (home is None or fresh[0] == home):
                        del _FRESH_GRANTS[fresh]
            _UNSAVED_NEGATIVES[pair] = remember
        return _UNSAVED_NEGATIVES.get(pair, '')


def unsaved_negative(source: str, provider: str, *, remember: str = '') -> str:
    """A failed exact negative, independent of session guidance and of other homes."""
    try:
        home = _negative_home()
    except Exception:
        home = None
    scope = source_id(source)
    return (_memo_negative(scope, provider, home, remember=remember)
            or _memo_negative(scope, provider, None))


def unsaved_suspension(provider: str, *, remember: str = '') -> str:
    """Provider-wide exemption veto; use provider alone only when the home is unknown."""
    if provider == 'cloud:unknown':
        return ''
    fallback = _memo_negative(SUSPENSION_SOURCE, provider, None)
    return unsaved_negative(SUSPENSION_SOURCE, provider, remember=remember) or fallback


def suspended(provider: str, decisions: dict | None = None) -> bool:
    if decisions is None:
        decisions = _written()  # Failure to learn the history must never admit a send.
    return bool(unsaved_suspension(provider) or (SUSPENSION_SOURCE, provider) in decisions)


def suspension_words(provider: str) -> str:
    return (f'Automatic sharing with {provider} was switched off by an earlier "no"; '
            'each source now needs its own grant.')


def withdrawn_words(provider: str) -> str:
    return f'Every earlier grant for {provider} was withdrawn too.'


def half_saved_words(provider: str, kind: str) -> str:
    return (f'Automatic sharing with {provider} is now off; each source now needs its own grant. '
            + withdrawn_words(provider) + f' The {kind} of this source by name could not be saved; '
            'this process will refuse that source until it ends. Tell the person.')


def unsaved_suspension_words(provider: str, kind: str) -> str:
    sent = '; nothing was sent.' if kind == 'decline' else '.'
    return (f'The {kind} could not be saved{sent} '
            f'This process will refuse automatic sharing with {provider} until it ends. '
            f'It refuses earlier grants for {provider} too; a source the person grants again in this process can be shared. '
            'Tell the person.')


def suspension_notice(provider: str, decisions: dict | None = None) -> str:
    """Say only what is recorded, or explicitly describe the unsaved process veto."""
    if decisions is None:
        try:
            decisions = _written()
        except LLMError:
            decisions = {}
    if (SUSPENSION_SOURCE, provider) in decisions:
        return suspension_words(provider)
    negative = unsaved_suspension(provider)
    return unsaved_suspension_words(provider, negative) if negative else ''


def suspensions() -> list[dict]:
    with _locked() as ledger:
        return [{'provider': provider, 'since': row['body']['time']}
                for (source, provider), row in _decisions(ledger).items() if source == SUSPENSION_SOURCE]


def unsaved_decline(source: str, provider: str, *, remember: bool = False) -> bool:
    """Compatibility predicate: any failed negative vetoes this pair."""
    return bool(unsaved_negative(source, provider, remember='decline' if remember else ''))


def grants() -> list[dict]:
    with _locked() as ledger:
        return [row['body'] for row in _decisions(ledger).values() if row['kind'] == 'grant']


def disclosures() -> list[dict]:
    with _locked() as ledger:
        return [row['body'] for row in ledger.entries() if row['kind'] == 'disclosure']


def _basis(decisions: dict, provider: str, source: Source, supplied: Sequence[str], calling_client: bool,
           requester: bool = False) -> str:
    """The one admission rule and the disclosure basis it establishes for a source."""
    if not source.recorded:
        return ''
    if unsaved_decline(source.source_id, provider):
        return ''
    capture = calling_capture()
    row = decisions.get((source.source_id, provider))
    if provider == 'cloud:unknown':
        return ('client-supplied' if requester and row is None and source.source_id in supplied
                and source.source_id == 'input:' + source.content_sha256 else '')
    with _DECLINE_LOCK:
        home = _negative_home()
        pending = (_NEGATIVES_IN_PROGRESS.get((home, provider), 0)
                   or _NEGATIVES_IN_PROGRESS.get((None, provider), 0))
        fresh = row is not None and row.get('entry_sha256') in _FRESH_GRANTS.get((home, provider), ())
    if row is not None:
        if row['kind'] != 'grant':
            return ''  # An exact negative still wins over supplied bytes.
        if not pending and (not unsaved_suspension(provider) or fresh):
            return 'grant'
        if unsaved_suspension(provider) and not fresh:
            return ''
    if (calling_client and capture is not None and capture.client is not None
            and capture.client[0] in ('anthropic:claude_code', 'openai:codex')
            and capture.review_repository in capture.client_repositories
            and provider in ('anthropic:claude_code', 'openai:codex')):
        repository = capture.review_repository
        suffix = repository.removeprefix('repository:')
        if source.source_id in (repository, 'review-task:' + suffix, 'model_inputs'):
            # One existing-ledger grant for one repository and purpose. Check it through the same
            # negative/pending/fresh-grant rules; unrelated carried sources still need their own basis.
            purpose = Source.text('review:' + suffix, 'repository-review-purpose', '')
            basis = _basis(decisions, provider, purpose, (), False)
            if basis:
                return basis
    capture = capture if calling_client else None
    if (not pending and not suspended(provider, decisions)
            and provider in ('anthropic:claude_code', 'openai:codex') and capture is not None
            and capture.client is not None and capture.client[0] == provider
            and ((source.source_id in capture.supplied and source.source_id == 'input:' + source.content_sha256)
                 or source.source_id in capture.client_repositories
                 or (capture.review_repository in capture.client_repositories
                     and source.source_id == 'review-task:' + capture.review_repository.removeprefix('repository:'))
                 or source.source_id == 'model_inputs'
                 or source.source_id == 'g6_operational')):
        return 'calling_client'
    # Supplied means these exact argument bytes, never a path or repository handle.
    if (source.source_id in supplied and source.source_id.startswith('input:')
            and source.source_id == 'input:' + source.content_sha256):
        return 'client-supplied'
    return ''


def _refuse_unshared(decisions: dict, provider: str, refs: Sequence[Source], supplied: Sequence[str],
                    calling_client: bool = False, requester: bool = False) -> None:
    """Every source needs a basis at the same single send-time check."""
    if (provider == 'cloud:unknown' and not requester) or not all(
            _basis(decisions, provider, source, supplied, calling_client, requester) for source in refs):
        capture = _CAPTURE.get()
        if capture is not None:
            capture.refused_provider = provider
        notice = suspension_notice(provider, decisions)
        message = withheld_message(provider, refs) + (' ' + notice if notice else '')
        raise _refusal(LLMError(f'{REQUIRED}: {message}'))


def refuse_unshared(provider: str, sources: Sequence[Source], *, local: bool = False,
                    supplied: Sequence[str] = (), calling_client: bool = False) -> None:
    """Admission's decision taken ahead of a send's preparation, so a send its sources are not shared for is refused as
    admission would refuse it before anything else about the send is looked at (its program, its command). It holds
    nothing past its return and discloses nothing; passing it admits nothing: the send still takes ``admission``. It
    reads the grants as last written and does not wait for a send that is out; a grant revoked after it reads is
    refused by ``admission``."""
    refs = boundary_sources(sources, carried=prompt_sources()) or (UNKNOWN,)
    record_sources(refs)
    if local:
        return
    _refuse_unshared(_written(), provider, refs, supplied, calling_client)


@contextmanager
def admission(provider: str, sources: Sequence[Source], payload_sha256: str, *, local: bool = False,
              supplied: Sequence[str] = (), disclose: bool = True, calling_client: bool = False,
              model_selection: dict | None = None, requester: bool = False) -> Iterator[None]:
    """One check, at send time. Holding the lock through send gives revocation a single order. ``requester``
    marks only the reply to the incoming catalogue request, including an unnamed client.

    Disclosure is an attempt, durably logged first: a crash/transport error cannot say
    whether the recipient received it. Local computation needs no sharing state.
    Only tool-less model-send sites opt into ``calling_client``; other admissions need grants or exact supplied bytes.
    """
    refs = boundary_sources(sources, carried=prompt_sources()) or (UNKNOWN,)
    record_sources(refs)
    if local:
        yield
        return
    joined = _joined()
    lock = joined.lock if joined is not None else _take()
    policy = _POLICY.set(True)
    try:
        with lock.guard:
            decisions = _decisions(lock.ledger)
            _refuse_unshared(decisions, provider, refs, supplied, calling_client, requester)
            # A check inside an admitted send of this context to the same recipient, of no source that send did not
            # disclose, is that send's own step (a host session's launch): it is checked, and disclosed once.
            enclosing = joined.send if joined is not None else None
            repeated = (enclosing is not None and enclosing[0] == provider and enclosing[2]
                        and set(refs) <= enclosing[1])
            if disclose and not repeated:
                _append(lock.ledger, 'disclosure', {'provider': provider, 'time': _time(), 'status': 'attempted',
                    'payload_sha256': payload_sha256,
                    'sources': [{'source': s.source_id, 'item_id': s.item_id, 'content_sha256': s.content_sha256,
                                 'basis': _basis(decisions, provider, s, supplied, calling_client, requester)} for s in refs]})
            hold = _Hold(lock, (provider, frozenset(refs), disclose or repeated), carried_into_thread(),
                         calling_client=calling_client, supplied=tuple(supplied), requester=requester)
    except BaseException:
        _POLICY.reset(policy)
        _leave(lock)
        raise
    token = _HELD.set(hold)
    try:
        capture = _CAPTURE.get()
        if model_selection is not None and capture is not None:
            capture.model_calls.append(dict(model_selection, status='attempted'))
        yield
    finally:
        _HELD.reset(token)
        _POLICY.reset(policy)
        _leave(lock, hold)        # the lock is let go when the last send under it ends, whichever that is
