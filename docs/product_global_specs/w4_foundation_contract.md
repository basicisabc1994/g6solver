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
- `rescan(inventory: ProtectedInventory, *, attachments: tuple[str | Path, ...] = (),
  workflow_root: Path | None = None) -> Rescan`
- `Rescan(outcome: str, manifest: ProtectedManifest | None = None, reason: str = "")`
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
Roots one or more folders above the package's parent retain the same certificate members:
paths inside that parent are passed to the union relative to the package's parent.

G6 protects its own package and its attachments; it does not protect its dependencies.
Limit: the protected union also names root-relative paths outside `g6/` (for example
`.git/`, `tests/`, `certificates/`, `policies/`); with the documented roots none of G6's
own files live there, and such a path is attested only when it is given as an attachment.
Composition and every scan list only the installed `g6` package folder and the
attachments given, wherever the root is; nothing else under the root is listed,
tested for membership or hashed.
An attachment's path check reads the names in each folder on its way from the root;
nothing it reads there is stat'ed, tested for membership or hashed.
Limit: a file beside the `g6` package that is not an attachment is in no inventory
and no manifest, whatever its name, and a link, a second name or a refused name
there is not seen.
Cost: a changed dependency, or a module placed beside `g6`, changes no manifest;
attesting them needs a read-only installation.

The existing `distill.merge_evidence_gate.protected_set()` is the sole policy factory. Its
certificate set, merge policy, import suppliers and verdict consumers are retained. Each
`scan_manifest` calls that factory after checking the discovery volume for unsafe paths, and composes
the fresh scope with the frozen scope; removed imports cannot shrink protection. New consumers
with ordinary filenames are included. No function or module is imported to discover source
dependencies: the existing factory parses source. This is data composition, not merge authority.
The factory refreshes source import suppliers and consumers and rebuilds the policy union
per call. Its existing `certificate_bound()` reads the certificate-bound list once per process
and caches it; scans do not refresh that cached list.
No manifest is cached across scans and no digest is carried forward: every manifest is
made by reading and hashing every member's bytes in that call.

`rescan` reuses a saved composition without calling the policy factory or `package_sources`.
`Rescan` is frozen. Its outcome is `hashed` or `recompose`; its manifest is present exactly
when the outcome is `hashed`, and is then always complete. The checks run in this order:

1. Require a complete `ProtectedInventory`, a `ProtectedSet` policy and no unsafe names;
   otherwise return reason `inventory`.
2. Compute the workflow identity exactly as composition does (default `G6_HOME/workflow`),
   require it to equal the saved identity and not overlap the root. Resolve every supplied
   attachment as plain and compare its sorted, deduplicated relative identity with the saved
   attachments. Require the running package inside the saved root. Otherwise return
   `configuration`, before any listing.
3. Enumerate the package and attachments under one hash-pass clock. Any not-plain entry,
   or regular file with a refused name or second name, returns `unsafe`.
4. Compare the set of listed regular files, excluding only immediate generated bytecode,
   with `inventory.paths`. A mismatch, or an attachment neither found nor a directory,
   returns `set`. Steps 1 through 4 open no file content.
5. Hash every listed member with `_entry`, retaining every listing/open/read identity
   checkpoint. An exceeded time, file or byte allowance returns `bounds`; a refused or
   failed read returns `unreadable`.
6. Return `Rescan("hashed", ProtectedManifest(inventory.sha256, entries, "complete"))`,
   with entries sorted by path and reason `""`.

Every failure returns `Rescan("recompose", None, reason)`; invalid input or a vanished
root never raises out of `rescan`. For an unchanged installation whose regular-file set
equals the saved members, its manifest equals `scan_manifest(inventory)` as a value,
including set digest, entries, status and unsafe names, when `scan_manifest` is within
its allowances (its discovery reads also draw on the byte allowance, so above about
32 MiB of sources it is `partial` while `rescan` hashes). The caller compares the freshly
hashed manifest with the baseline; a different set or manifest requires full composition.
Every regular non-bytecode package file must be a member before reuse, so all factory
inputs (package Python sources and certificate manifests) are hashed. The caller compares
the saved inventory digest with the baseline's `set_sha256`; the configuration check
binds the current attachments and workflow identity. The caller constructs the inventory
with its own root, and the package-inside-root check binds that root to the running package.
Cost: a regular package file the union does not name always gives `set`, so that installation
pays full composition at every check until its membership is resolved.

`ProtectedInventory` is frozen and has `root`, `policy`, `attachments`, `workflow_root`,
`paths`, `status` (`complete`, `incomplete`, `unsafe`) and `unsafe` (name digests). `paths`
lists discovered regular members; attachments retain directory and missing path identities
separately. Its `sha256` hashes canonical data
`["g6.protected_set.v1", policy.sha256-or-null, attachments, workflow_root, status]`.
`workflow_root` is the absolute path identity of the given root, or `G6_HOME/workflow` by
default. It is retained in the set digest even when external; it excludes nothing from traversal.
A workflow-record root at, under or above the installation root makes the inventory incomplete.
Cost: an installation that keeps its record inside itself never has a complete inventory and
learning stays held until G6_HOME points outside it.
`protects(relative: str) -> bool` uses the existing union's `hits` plus attachments.

`Destination` is frozen, with `root`, `relative`, `status` (`plain`, `unsafe`). A missing
plain destination may be created. Root escapes, differently cased aliases, links, reparse
points and multiply named regular files are refused. An existing part must occur in its
parent's listing under exactly the supplied spelling: short names, trimmed names and
differently normalised spellings are refused. A backslash is refused where it is not a separator.
Secret names are refused before content reads of protected members, attachments and discovery
inputs. A file with a refused name outside those sets is not read, is not an entry, and does
not make the inventory unsafe. The closed policy, compared case-folded per
path component, is: `.codex`, `.claude`, `.g6-bot`, `.ssh`, `keys`, `keys.json`, `credentials`,
`credentials.json`, `auth.json`, `signin.json`, `sign-in`, `id_rsa`, `id_ed25519`,
`.credentials.json`, `secrets.json`, `secrets.yaml`, `secrets.yml`, `secrets.toml`,
`id_ecdsa`, `id_dsa`, `id_ecdsa_sk`, `id_ed25519_sk`, `.netrc`, `_netrc`, `.pypirc`, `.npmrc`,
`.git-credentials`, `.aws`, `.gnupg`; components starting with `.env` or ending with
`.pem`, `.key`, `.p12`, `.pfx` are also refused. There is no `id_` prefix rule.
This is a name policy, not content-based secret detection. Bootstrap supplies only nonsecret attachments.

`ProtectedManifest` is frozen, with `set_sha256`, `entries`, `status` (`complete`, `partial`,
`unreadable`) and `unsafe`. `ManifestEntry` has `path`, `mode`, `length`, `sha256`.
`canonical_bytes` is UTF-8 of the existing ledger's sorted-key, compact, strict JSON encoding
of the sorted list `[[relative_posix_path, mode, length, raw_byte_sha256], ...]`, without LF.
`mode` is `S_IFREG | S_IMODE(st_mode)`; Windows exposes fewer permission bits than POSIX.
`sha256` hashes exactly those canonical bytes; `bytes` sums entry lengths. Platform mode
differences are observable, so cross-platform manifests are not interchangeable attestations.

A composition stops claiming completeness at 30 seconds and a hash pass at 10 seconds;
each stops above 50,000 enumerated files or above 64 MiB of content reads.
`COMPOSE_SECONDS = 30.0` and `HASH_SECONDS = 10.0` are independent allowances;
`MAX_SECONDS` is removed. `_Scan()` defaults to a hash-pass clock; `_Scan(composition=True)`
uses the composition allowance, read from its module constant on every check.
Source/certificate discovery reads also consume the side's allowance, making
the limit conservative when bytes are read again for hashing. Composition's single clock
covers both listings and the policy factory; the file bound applies separately to each listing.
Each `scan_manifest` and `rescan` has one clock from entry to return, including listing,
the factory in `scan_manifest`, and content reads. Time stops at its value; file and byte
counts stop only above their values.
Measured on the package alone with freshly written files, composition was 8.65 seconds
median and 9.10 worst, and a hash pass was 2.23 median and 2.37 worst. Three times the worst
is 27.3 seconds and 7.11 seconds; the allowances are 30 and 10 seconds. Warm composition
was 3.24 median and 3.89 worst, and the warm hash pass was 0.94 median and 1.07 worst.
Limit: the hash-pass allowance was measured after a composition in the same process; a
`scan_manifest` that is the first call in a process also pays the policy factory's first
call (measured 8.6 to 9.0 seconds on freshly written files on one Windows desktop), so a
caller composes before it hashes, or uses `rescan`.
Limit: these allowances were measured on one Windows desktop under load; they are measured
again in the study image before any study run and may only be raised by a recorded ruling.
Alias, link and multiple-name checks use each folder's existing
listing once; root ancestors are checked once per walk. Metadata enumeration and OS reads cannot be interrupted inside a system call;
the elapsed check withholds completeness after a late return. No hard real-time latency is
claimed. The existing loader can race a same-user writer after preflight; an immutable
installation remains a prerequisite for a stronger boundary.
Each scan checks that all certificate members are listed and hashed, and that every required
attachment still exists, with file attachments hashed. A missing required member or attachment
gives `partial`, so comparisons hold learning through `missing_manifest`.

Path observations compare all identity fields with path observations; handle observations
compare all fields with handle observations. Across them, compare device, inode, file type from mode, size,
mtime and link count only. Windows Python 3.12 gives path ctime creation-time semantics and
handle ctime change-time semantics; those two values are never compared to each other.
Cost: a change of permission bits alone between the listing and the open is not seen by that cross-kind comparison.
Limit: a same-inode rewrite before the first handle observation can escape if size and mtime are restored and path ctime does not change.
Cost: that opening window requires a trusted immutable installation; handle ctime still detects change during the read.

Only a file whose name ends `.pyc` directly inside a folder named `__pycache__` is excluded
as generated bytecode. Other files under such folders, at any depth, are walked and hashed
when the union protects them. Discovery inputs there are checked before the loader reads them.

Limit: bytecode planted beside a protected source can run in its place, and no manifest sees it.
Cost: a process that must run only attested source needs a fresh empty bytecode folder of its own; this stage starts no such process.

Limit: an installation reached through a link in any folder above its root never has a complete inventory, under either spelling of the root.
Cost: learning stays held there until G6 is installed under a path with no link in it.

Limit: a protected file with more than one name is refused, so an installation whose installer hard-links from a package store never has a complete inventory.
Cost: learning stays held there until the package is installed as copies.
Whether an installation whose installer hard-links every file can be attested is an open question for the owner.
The second-name refusal in composition and scanning applies to protected members, attachments
and discovery inputs; an unrelated multiply named file does not make an inventory unsafe.

`ManifestDifference` has `kinds`, `additions`, `deletions`, `changed`, `hits` (counts).
Kinds are `path`, `addition`, `deletion`, `mode`, `bytes`, `missing_manifest`.
A rename is an addition/deletion with a matching mode/size/content identity; a scope digest
change is also `path`. Differing unsafe sets produce `path` plus `missing_manifest`;
the same nonempty unsafe set on both sides produces only `missing_manifest`. Other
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
Classification compares OS-resolved paths for the installation and target, so alternate
spellings, links to the root and parent/child resolution roots name the same files.
The installation root and every enclosing folder are protected mutations for write, edit,
delete and either rename endpoint. Folders containing a known protected member or attachment
are also protected mutations for those operations.
An unsafe typed mutation is `deny_unsafe_path`; otherwise a proven protected hit is
`deny_protected` whatever the inventory's status, a destination with no proven hit under an
incomplete or unsafe inventory is `observe_only`, and a permitted mutation is `allow`.
Shell/general operations are always `unresolved_tool`, even if an adapter
offers destinations: no shell schema or command parsing is admitted here. Every event says
protocol `unverified`; deny results are for a later consumer, not instructions sent to a client.
The target digest hashes the ordered list `[[digest(str(absolute_resolution_root)), relative], ...]`.

Limit: a folder renamed or moved into the installation is classified by its two endpoints, so the classifier does not see what the folder brings; the next manifest shows the additions. A folder moved beside the `g6` package, not into it or an attachment, is in no manifest (see the scope Limit above).

`SnapshotObservation` has `snapshot: WriteResult`, `breach: WriteResult | None`,
`difference: ManifestDifference | None`. Whenever `previous` is supplied, `difference` is
returned, including an empty comparison, even with record off, monitor off or either write
failing. `breach` remains the stored breach observation, or None. A snapshot status is
`changed` only when a kind other than `missing_manifest` is present.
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
  `PROMPT = Ceilings(60, 1, 0)`; `IMPROVEMENT = Ceilings(600, 2, 200)`
- `SharedBudget(ceilings: Ceilings, boundary: EventBoundary, *, scope: str = "review",
  clock: Callable[[], float] = time.monotonic)`
- `BudgetRefused`, a `reasoning.budget.BudgetExhausted` subclass
- `RequestReservation`, returned by `reserve_request`

`RequestReservation` retains `request_id`, `purpose`, `family`, `started`, `sent`, `settled`,
`observed`, `refused`; this repair adds `invoked: bool = False` and `noted_before: int = 0`
for per-ticket invocation and admission accounting, and the request accounting adds
`thread: threading.Thread | None = None`, the thread that admitted the ticket's note in a backend
context. Callers must retain the returned ticket
on its owning meter rather than constructing or changing accounting facts themselves.

`SharedBudget` exposes read-only `ceilings`, `deadline`, `requests`, `runs`, `elapsed_seconds`, `meter_id`, `scope`, `boundary`,
`token_capability` (always `unknown`), and `writes: list[WriteResult]`. Its original
deadline/counts are never refilled. Custom ceilings may only narrow the scope's fixed maximum:
prompt 60 seconds/1 request/0 runs; review 300/10/30; improvement 600/2/200.
Scope `session` raises ValueError; the typed schema literal remains unchanged.
Cost: no stage can open a session-wide budget until a specification gives it a maximum.
The clock argument is for deterministic offline tests; production uses monotonic time.
Every clock observation is clamped to the greatest value this meter has already seen,
including the clock passed to the local caller; a backward reading never refills time.

Methods:

- `work(*, minimum_seconds: float, cleanup_confirmed: bool = False)` is a context manager
  yielding this same budget. It writes before/end snapshots, including a refused start,
  installs the existing `counting(before_call)` guard, and propagates exceptions unchanged.
  The meter is active only while its own work scope is open. Exiting removes that meter
  from the active tuple by value, even when work scopes close out of entry order.
  Guards retained from a closed work scope are inert: they admit, charge and refuse nothing,
  including after a later opening. A later `work()` writes both snapshots again.
  A standalone backend context before any work opening remains supported.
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
yielded `MeteredCaller` inside that context. No new caller class is introduced. W1 must own this context
around each backend invocation; it cannot retain a new wrapper for later calls.

The existing `MeteredCaller` supplies character and call limits for the context; its wall
budget gets only the parent's remaining time, and its call limit gets the requests remaining
including this context's reservation. A deadline passing during context entry refuses and
settles the reservation with `BudgetRefused`. Its backend is unchanged, so existing consent
classification remains in force. The shared pre-send observer supplies the original counter
and deadline across stages. The backend must note each send through `core.model_calls`.
Each note this meter's guard admits has its own ticket: the context's own reservation, made and
charged at entry, for the first note admitted in it, and a new one, reserved and charged at admission,
for each further note; a later guard's refusal never returns a ticket's charge. Backend contexts
of one meter opened inside each other are one family: only the outermost opens a count, and each unit of that count is explained once, as
one admitted ticket's send or as a child's imported send. A ticket's fate is read from that count
when its thread notes again, when a later note finds that its thread has ended, and at the exit of
its context: a count that has not risen since the ticket was admitted records `refused`; a rise that
no other ticket's send and no charged import explains records `sent`; before the exit, a rise that
another waiting ticket could claim is left for the exit. What the count holds beyond the sent
tickets, and beyond the tickets still waiting in a context that is open, is charged as imported
sends at the first exit that reads it, once, whichever context of the family exits first. Local
attempts of the yielded caller beyond what the family charged while its context was open are charged
at that exit too, where overruns are observed. A note admitted where no open backend context of this
meter holds it (an outer meter around another meter's request, a note beside any context, a note
retained past its context) is reserved, recorded `sent` and settled at admission, and leaves nothing
pending. At the end of `work()`, what its count holds beyond those notes and beyond the counts of the
backend contexts opened in it is charged as imported sends.
An unnoted call settles without a sent fact or inferred provider usage.
A note refused by this meter's guard at the deadline records `refused` before `settled`.
Such a refusal preserves measured token totals, including when the caller was invoked.
When usage reading succeeds, only an invoked caller or a sent fact makes a missing token category unknown;
a context whose caller was never invoked preserves measured totals. Only a new `inner.last_usage`
mapping supplies token categories. Usage reads are guarded so a raising property leaves no pending
reservation or request context. If usage reading fails while a body exception is in flight,
the usage error is swallowed, token totals become unknown even without invocation, settlement
has no usage, and the body exception propagates unchanged;
without a body exception the usage error propagates after settlement.
While the work scope remains open, notes retained past a backend context are still admitted and
charged, each settled at admission. A yielded caller must not escape its context. No client
backend, tokenizer or provider-accounting service is introduced.

Limit: an outer meter counts a send its own guard admitted even when a later guard then refuses it.

Limit: the count rises the same way for an admitted request that passed every guard and for a child's imported send, and `core.model_calls` gives the meter no signal between a later guard's refusal and the next import; when a later guard refuses an admitted request and a child's send is imported into the same backend context before the meter next reads that ticket's fate, the meter records the ticket `sent` and charges one request fewer than it admitted and imported.

Limit: at the end of `work()`, each send counted under the first Limit that a later guard refused hides one imported send from that end's charge.

Limit: when requests admitted on different threads wait in one backend context together and fewer sends than requests are counted, the meter cannot tell which of them was refused; it records `sent` in the order they were admitted, and the charge is unaffected.

Limit: backend contexts of one meter left in another order than they were entered lose their count when the outermost one exits; a send or an import after that exit, in a context still open, is not read from it.

Limit: a backend whose last_usage is a new mapping on every read can have an earlier receipt counted for a failed send.

Only trusted supervisors may confirm process cleanup. Pending requests/runs, exceptions,
unconfirmed cleanup, any event this meter tried to write that was not stored, and observed
overruns prevent a complete end; elapsed time continues
after a context returns. Refusal (`limit_reached.action=refused`) and an observed overrun
(`action=breach`) are separate facts. There is no shared-budget off switch. Record failures
do not replenish a budget or modify a person's review outcome.

A hook-only monitor can be bypassed by a shell. Prevention needs a trusted read-only mount.
This stage establishes no whole-client token enforcement, process-send census, client denial
protocol, approval, activation, rollback or model quality claim.
