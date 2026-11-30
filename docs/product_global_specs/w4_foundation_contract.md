# Protected manifests and shared bounds

These APIs are unused by product entry points in this stage. They install no hook, review,
loop, learning writer, activation path or client protocol. Later packages supply trusted
bootstrap paths and the existing workflow attribution. They must inspect the writer results.

`g6.harness.workflow_boundary.EventBoundary(record: ProjectRecord, task: str, run: str,
session_id: str, phase: str, invocation_id: str | None = None)` supplies attribution for an
already opened run. `write(kind: str, data: Mapping) -> WriteResult` calls only
`typed_writer.append_typed`. The existing record owns validation, sequence allocation,
storage limits and its nonfatal missing results. No events contain file content or paths.

## Protection

Public names in `g6.harness.protected_inventory`:

- `compose_protected_set(root: Path, *, attachments: tuple[str | Path, ...] = (),
  workflow_root: Path | None = None) -> ProtectedInventory`
- `resolve_destination(root: Path, raw: str | Path) -> Destination`
- `scan_manifest(inventory: ProtectedInventory) -> ProtectedManifest`
- `compare_manifests(before: ProtectedManifest | None,
  after: ProtectedManifest | None) -> ManifestDifference`
- `learning_held(current: ProtectedManifest | None, *,
  baseline: ProtectedManifest | None = None) -> bool`

The root contains the **running installation**, normally the parent of its `g6` package.
It is not an arbitrary task checkout. For this source layout that is `src`. Attachments are
trusted immutable bootstrap paths within that root, never fields copied from a task or
tool. A directory attachment includes its descendants and future additions. Missing required
attachments, missing certificate members and unknown unions withhold completeness. An absent
STOP attachment therefore holds learning; a later bootstrap must explicitly resolve its
intended absence policy rather than quietly omitting its identity.

The existing `distill.merge_evidence_gate.protected_set()` is the sole policy factory. Its
certificate set, merge policy, import suppliers and verdict consumers are retained. Each
scan refreshes that union after checking the discovery volume for unsafe paths, and composes
the fresh scope with the frozen scope; removed imports cannot shrink protection. New consumers
with ordinary filenames are included. No function or module is imported to discover source
dependencies: the existing factory parses source. This is data composition, not merge authority.

`ProtectedInventory` is frozen and has `root`, `policy`, `attachments`, `workflow_root`,
`paths`, `status` (`complete`, `incomplete`, `unsafe`) and `unsafe` (name digests). `paths`
lists discovered regular members; attachments retain directory and missing path identities
separately. Its `sha256` hashes canonical data
`["g6.protected_set.v1", policy.sha256-or-null, attachments, workflow_root, status]`.
`protects(relative: str) -> bool` uses the existing union's `hits` plus attachments.

`Destination` is frozen, with `root`, `relative`, `status` (`plain`, `unsafe`). A missing
plain destination may be created. Root escapes, differently cased aliases, links, reparse
points and multiply named regular files are refused. Secret names are refused before content
reads: environment files, key containers and common client sign-in paths. This is a name
policy, not content-based secret detection. Bootstrap must supply only nonsecret attachments.

`ProtectedManifest` is frozen, with `set_sha256`, `entries`, `status` (`complete`, `partial`,
`unreadable`) and `unsafe`. `ManifestEntry` has `path`, `mode`, `length`, `sha256`.
`canonical_bytes` is UTF-8 of the existing ledger's sorted-key, compact, strict JSON encoding
of the sorted list `[[relative_posix_path, mode, length, raw_byte_sha256], ...]`, without LF.
`mode` is `S_IFREG | S_IMODE(st_mode)`; Windows exposes fewer permission bits than POSIX.
`sha256` hashes exactly those canonical bytes; `bytes` sums entry lengths. Platform mode
differences are observable, so cross-platform manifests are not interchangeable attestations.

Each side stops claiming completeness at 2 seconds, 50,000 enumerated files or 64 MiB of
content reads. Source/certificate discovery reads also consume the side's allowance, making
the limit conservative when bytes are read again for hashing. Bootstrap composition is
separate work. Metadata enumeration and OS reads cannot be interrupted inside a system call;
the elapsed check withholds completeness after a late return. No hard real-time latency is
claimed. The existing loader can race a same-user writer after preflight; an immutable
installation remains a prerequisite for a stronger boundary.

Path observations compare all identity fields with path observations; handle observations
compare all fields with handle observations. Across them, compare device, inode, mode, size,
mtime and link count only. Windows Python 3.12 gives path ctime creation-time semantics and
handle ctime change-time semantics; those two values are never compared to each other.
Limit: a same-inode rewrite before the first handle observation can escape if size and mtime are restored and path ctime does not change.
Cost: that opening window requires a trusted immutable installation; handle ctime still detects change during the read.

Generated `__pycache__` entries are excluded using the existing integrity rule, but checked
before source discovery because the existing loader reads any `.py` placed there. The explicit
workflow root is excluded before traversal; absent an override, an in-root `G6_HOME/workflow`
is excluded. An external record is naturally outside the installation. Exclusion from an
immutable digest grants no write authority.

`ManifestDifference` has `kinds`, `additions`, `deletions`, `changed`, `hits` (counts).
Kinds are `path`, `addition`, `deletion`, `mode`, `bytes`, `missing_manifest`.
A rename is an addition/deletion with a matching mode/size/content identity; a scope digest
change is also `path`. An unsafe inventory produces `path` plus `missing_manifest`; other
missing/partial readings produce `missing_manifest`, without invented differences.
`learning_held` requires both complete matching manifests, including scope, and no unsafe
names. Omitting a baseline holds learning. This is independent of observation switches and
record availability. A caller must also require its own durable observation/transaction
conditions; matching digests are no evidence of quality, permission or authenticity.

Public names in `g6.harness.protected_observation`:

- `classify_tool(inventory: ProtectedInventory, operation: str,
  destinations: tuple[Destination, ...], *, tool_event_id: str,
  stage: str = "pre") -> ToolClassification`
- `record_tool(boundary: EventBoundary, classification: ToolClassification) -> WriteResult`
- `record_snapshot(boundary: EventBoundary, manifest: ProtectedManifest, *, moment: str,
  previous: tuple[ProtectedManifest, WriteResult] | None = None) -> SnapshotObservation`

`ToolClassification` has `decision` and immutable `data`, the matching typed event fields.
Native writes/edits/deletes require one destination; renames require both endpoints. Ordinary
reads are allowed. Resolution roots come from trusted bootstrap, including separate task
roots, never tool-selected roots. A plain destination in a separate task root remains allowed.
An enclosing root cannot hide a target inside the installation. Deleting or renaming a
directory containing a known protected member/attachment is also a protected mutation.
An unsafe typed mutation is `deny_unsafe_path`, a proven protected mutation
is `deny_protected`, and a permitted mutation is `allow`. An incomplete inventory gives
`observe_only`. Shell/general operations are always `unresolved_tool`, even if an adapter
offers destinations: no shell schema or command parsing is admitted here. Every event says
protocol `unverified`; deny results are for a later consumer, not instructions sent to a client.
The target digest hashes the ordered list `[[digest(str(absolute_resolution_root)), relative], ...]`.

`SnapshotObservation` has `snapshot: WriteResult`, `breach: WriteResult | None`.
Moments are `before`, `after`, `pre_learning`, `pre_activation`. A comparison writes one
breach after both referenced snapshots were stored. For mixed differences, the first kind
in the order above is recorded with whole-diff counts. A missing manifest uses action
`hold_learning`; observed content/scope/path drift uses `stop_improvement`. The caller
remains responsible for stopping later improvement; this module changes no review result.
`G6_PROTECTED_MONITOR=off` suppresses only these extra observations, never learning holds.

## Shared bounded work

Public names in `g6.harness.shared_budget`:

- `Ceilings(seconds: float, requests: int, runs: int)` (frozen)
- `SLOW_REVIEW = Ceilings(300, 10, 30)`; `FAST_REVIEW = Ceilings(60, 2, 6)`;
  `PROMPT = Ceilings(60, 1, 0)`
- `SharedBudget(ceilings: Ceilings, boundary: EventBoundary, *, scope: str = "review",
  clock: Callable[[], float] = time.monotonic)`
- `BudgetRefused`, a `reasoning.budget.BudgetExhausted` subclass
- `RequestReservation`, returned by `reserve_request`

`SharedBudget` exposes read-only `ceilings`, `deadline`, `requests`, `runs`, `elapsed_seconds`, `meter_id`,
`token_capability` (always `unknown`), and `writes: list[WriteResult]`. Its original
deadline/counts are never refilled. Custom ceilings may only narrow the fixed maximum.
The clock argument is for deterministic offline tests; production uses monotonic time.

Methods:

- `work(*, minimum_seconds: float, cleanup_confirmed: bool = False)` is a context manager
  yielding this same budget. It writes before/end snapshots, including a refused start,
  installs the existing `counting(before_call)` guard, and propagates exceptions unchanged.
- `stage(*, minimum_seconds: float)` requires the original active work scope and yields the same budget and deadline. Any escaping
  interruption taints the shared end, even if an outer caller subsequently catches it.
- `require_time(minimum_seconds: float) -> None` refuses below the caller's stated minimum.
- `reserve_request(*, purpose: str = "other", family: str = "unknown",
  minimum_seconds: float = 0.0) -> RequestReservation`
- `sent(ticket: RequestReservation) -> None`
- `settle_request(ticket: RequestReservation, *, usage: Mapping[str, int] | None = None) -> None`
- `refuse(ticket: RequestReservation) -> None`
- `reserve_run(*, minimum_seconds: float) -> str`
- `settle_run(ticket: str, *, cleanup_confirmed: bool) -> None`
- `snapshot(*, complete: bool = False) -> WriteResult`
- `observe_overruns() -> None`
- `backend_request(inner, *, max_output_chars: int, purpose: str = "other",
  family: str = "unknown")` is a context manager yielding the existing
  `g6.reasoning.budget.MeteredCaller`. It preserves exceptions from its body.

Reserve before a send or supervised runner attempt. Refused reservations have both refused
and settled observations; failed sends remain charged and settle too. A reservation refused
by this budget does not increment the admitted count. An already admitted reservation refused
later retains its charge. Purpose/family are only the registered closed literals. Settlement
accepts only provider-supplied input/output/cached-input/cache-write token counts. Unknown
categories are omitted, with their absence named by the typed writer, never estimated from
characters. A partially measured aggregate remains unknown for its missing category.

Enter `backend_request` once per actual backend attempt, inside the retry loop, and call the
yielded `MeteredCaller` inside that context. No new caller class is introduced. The previous
`wrap_backend` and `SharedCaller.complete` interfaces are removed. W1 must own this context
around each backend invocation; it cannot retain a new wrapper for later calls.

The existing `MeteredCaller` supplies character and call limits for the context; its wall
budget gets only the parent's remaining time. Its backend is unchanged, so existing consent
classification remains in force. The shared pre-send observer supplies the original counter
and deadline across stages. The backend must note each send through `core.model_calls`.
The context checks that counter's admitted total on exit before recording sent, since a later
observer can still refuse a note. An unnoted call settles without a sent fact or inferred
provider usage. Only a new `inner.last_usage` mapping supplies token categories. Late notes
remain charged and pending rather than inventing settlement. A yielded caller must not escape
its context; threads started inside retain the existing observer after it closes. No client
backend, tokenizer or provider-accounting service is introduced.

Only trusted supervisors may confirm process cleanup. Pending requests/runs, exceptions,
unconfirmed cleanup and observed overruns prevent a complete end; elapsed time continues
after a context returns. Refusal (`limit_reached.action=refused`) and an observed overrun
(`action=breach`) are separate facts. There is no shared-budget off switch. Record failures
do not replenish a budget or modify a person's review outcome.

A hook-only monitor can be bypassed by a shell. Prevention needs a trusted read-only mount.
This stage establishes no whole-client token enforcement, process-send census, client denial
protocol, approval, activation, rollback or model quality claim.
