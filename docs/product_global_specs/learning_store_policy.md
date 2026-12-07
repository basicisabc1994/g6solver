# Local replay learning custody

Replay selection chooses checks to rerun. It gives no check-library authority. A
`rule_derived` concept may omit its proposer; `model_proposed` still requires one.
A replay candidate names a `ReplayMethodManifest`, uses deterministic template
assembly without a model exchange, and makes zero model calls. Its library entry
has `purpose=replay_selection`, `status=proposed`, and authority A0. It cannot
enter the general check library's execution, admission, recheck, restore or promotion. The
existing registered held-out gate, including refusal with an empty registration,
continues to govern the general check library.
The store itself refuses a replay candidate whose body does not name a stored
replay manifest, a manifest whose parent is not stored, and an entry whose
purpose disagrees with its candidate's form, on read as well as on write.

## Home scope and byte manifests

The trusted bootstrap supplies `HomeScope(home, scope_id)`. The scope id is an
opaque SHA-256 identity supplied by the custodian, never inferred from task prose,
repository similarity, an arm name, or model/tool input. A writable operation
must target the current `G6_HOME`. Each new person's home starts empty. A copied
home has independent files. A link above the home is the person's or the system's
and is followed; the home itself and every path below it must hold no symbolic
link, junction, reparse point, case alias or second name. No personal learned bytes
are distributed with G6.

This part scans a closed allowlist under that home:

- `distill/`: record chains and their `objects/`, including replay manifest
  versions and parent manifests; `held_out/` is excluded frozen evaluator data.
- `evidence/outcomes/`: original retained rows, when the outcome owner is present.
- `evidence/checks/`, `evidence/index/`, `evidence/exports/`: explicitly registered
  check artifacts, retrieval artifacts, and copies known to G6.
- `evidence/test_receipts.jsonl` and `evidence/test_learning_bindings.jsonl`: unchanged receipt and
  learning-binding bytes, when the receipt owner is present.

`distill/failure_records.lock` is coordination, excluded from learning bytes. A
pending authority intent or undo staging prevents a committed snapshot. These
coordination names are compared without regard to case, and backup validation
refuses the writers' lock, any `distill/authority_intent.` prefix and any path
part starting with `.authority-undo-`. Unknown
files inside an included subtree are scanned; secret-like paths are refused
before opening. Raw session transcripts, workflow Q answers and P requirement
artifacts, frozen calibration/held-out/product data, sentinel output and live
client sessions are not carryable. The workflow run chain is a separate audit
store and is not copied as learning. Completion-loop artifacts outside this
allowlist require their owner to expose an authenticated, nonsecret byte closure;
this part does not guess their location or read them.

`snapshot` reads sorted regular-file entries `(relative POSIX path, regular-file
mode including permission bits, byte length, SHA-256 of raw bytes)`. It checks
file identity and metadata before, during and after reading. An empty store has
a real digest and status `empty`. Read failure gives `unreadable`; unsafe or
foreign membership gives `contaminated`; neither is writable. Before hashing and
copying, the owning caller must quiesce its writers. Observational manifests do
not provide a filesystem-wide atomic snapshot against an arbitrary same-user
writer.
The identity fields are `st_dev`, `st_ino`, `st_mode`, `st_nlink`, `st_size` and
`st_mtime_ns`: a path stat and an open-handle stat report these the same way on
Windows and POSIX. A replacement changes device or inode, a second name changes
the link count, and a write changes size or modification time. Creation/change
time is excluded because Windows path and handle stats report it differently.
A rename that removes the name being read is refused by the final path check;
an ordinary rename does not itself change the link count.
Limit: a write that keeps the size within one tick of the modification time is
not seen by this comparison; the bytes hashed are the bytes read from one open handle.
Each root and entered directory is checked once per snapshot and listed once;
listed member files are checked and read without listing their parents again.

`chain(previous_after, before)` requires the same scope and byte digest. Changed,
gapped or reordered distinct manifests give `gap`, with `writable=false`.
The initial manifest has no previous pointer. Thereafter the custodian must pass
the actual previously recorded AFTER; passing `None` is not a history-recovery
mechanism. An unbound initial nonempty store is a `gap`. Deletion takes
`previous_after` and checks the fresh BEFORE against it; a missing anchor cannot
authorize erasure from a nonempty store. Identical manifests alone cannot prove temporal ordering. The caller
retains the typed event chain that establishes order.

`record(boundary, manifest, moment)` emits `memory_manifest` before/after without
file paths or content in event data. Optional fields are omitted rather than
null. `entries` defaults to zero because a byte scan does not authenticate logical
row counts; the owning caller may replace it with its authenticated inventory
count before recording. It must not describe that zero as a measured absence of
methods. A manifest shows bytes were unchanged, not that they are right.

## Protected writes and local backup

`restore` and `remove`, and `Library.restore_local`, require an `EventBoundary`
and a `learning_allowed` callable. Integration supplies `frame.boundary` and
`frame.learning_allowed`; no session-frame implementation is created here. The
callable must supply the frame's protected check against the session's baseline,
using W4's `learning_held` rule, and must return the literal `True`.
It runs before entering the transaction and again before each file mutation.
This module keeps no hold answer: any reuse within a window belongs to the frame
(W4a SC-7). After the first yes, both operations run pending transaction recovery
before reading their BEFORE, without another ask of the hold.
`G6_LEARNING=off` holds writes. The owner's Q12 hold for linked or hard-linked
installations remains in effect. A held check never authorizes a restore, an erasure,
candidate evaluation or activation. `backup` and `Library.backup_local` only read
the store: they take no boundary and no `learning_allowed`, and neither the hold
nor `G6_LEARNING=off` stops them.

Limit: `restore` and `remove` act only when the workflow record stores their
BEFORE event; with the record switched off, or on a run the record never started,
they refuse and change nothing beyond taking the writers' lock and completing pending transaction recovery.
Only `written` and `duplicate` count as stored;
`missing`, `off`, no answer and any other answer do not.

`Library.backup_local` returns a local data-only bundle of the allowlisted
versions and check bytes. It is separate from `Library.export`; public export
still refuses personal or unknown ancestors. The backup is JSON-compatible:
each file has its relative path, mode, length, byte digest and base64 raw bytes.
Restore validates every byte and the whole bundle's scope and manifest before
writing, requires an empty destination learning scope, creates files exclusively,
and uses the existing `failure_writer`/`retain_before_write` undo transaction.
It does not change permissions. If ordinary creation cannot reproduce a stored
mode, restoration fails and rolls back. Preserve a backup as a local private
artifact; it is not a public library bundle or proof of provenance authenticity.
Restore declares each target in the undo intent without its after-bytes, checks
each written file with `_read`, then commits and records AFTER. If the AFTER
event is not stored it raises `restore committed; its after event is not recorded`.
After that event, it requires a writable AFTER equal to the bundle's manifest;
otherwise it raises `restored store differs from its bundle`. Such a raise comes
after the commit: the bytes stay, and the AFTER event records them when stored.

Limit: a process that dies after `remove` or `restore` commits and before it
records AFTER (and, for removal, `memory_removed`) leaves the change unrecorded;
a later `remove` given the last recorded AFTER reads it as a `gap` and refuses.
`restore` takes no anchor: after an unrecorded removal that left the store empty, it proceeds.
A death after AFTER is stored and before `memory_removed` leaves the erasure
recorded only by its AFTER manifest; the next chain is `valid`, or `empty` when the removal left the store empty.

Limit: `restore` also rewrites its intent before each file, so its cost grows
with the square of the file count.

Limit: `validate_backup` checks each file's decoded bytes against its length and SHA-256, not the text of its
base64 encoding: a bundle whose encoding differs only in unused padding bits (`QR==` for `QQ==`) decodes to the same
bytes and is accepted. What is restored is exactly the bytes the digest names.

## Reference-counted cleanup and expiry

The owning stores supply a complete trusted `RetainedEntry` inventory, with each
row's known retrieval, source, receipt, binding, parent and exported-copy file
dependencies. `plan_removal` counts references from all rows left in that
inventory. `remove` purges unshared indexed artifacts, check sources and known
exports together, under the existing undo transaction, and emits `memory_removed`
after commit. It reports the exact retained paths locally and their count in
the typed event. An absent referenced file refuses cleanup before any erasure.
Every path from every inventory row, including unselected rows and retained
distill dependencies, must match the BEFORE manifest's spelling exactly.
Removal returns `error` if its AFTER does not fit without the total byte bound,
if AFTER is not stored, or if `memory_removed` is not stored; otherwise retained
dependencies give `partial` and no retained dependency gives `complete`.

Limit: `remove` writes its undo intent again before each deletion, holding the bytes of every file deleted so far,
so its cost grows with the square of the bytes removed in one call.

A shared JSONL is a shared file dependency, never a separately erasable line.
Distill chains and objects are immutable under this part's allowed ledger
semantics, so they and their entire dependency closure are explicitly retained.
Such a deletion reports `partial`; it must not be advertised as complete deletion
of a library version. Integration with outcome-row removal is stopped on this
base: `outcome_history` and its deletion transaction are absent. This helper
installs neither another outcome store nor an automatic retention engine. A
caller must not erase a source still referenced by a row it has not removed.

`expired` selects nonactive history whose last genuine execution is 180 days or
more before `now`, or library history whose last genuine execution is 365 days
or more before it. Reads, backup, indexing and
housekeeping do not refresh that timestamp. Active methods and their referenced
ancestry are retained. The caller applies the selected ids through the same
cleanup transaction with `reason=expiry`. Carryable bytes are bounded at 64 MiB;
logical live replay methods are bounded at 1,000. Byte scans and backup validation
enforce the byte bound; the future authenticated replay publisher must enforce
the live-method count. If retention would break required ancestry, refuse the
new addition and report storage limits rather than evicting dependencies.
A store over 64 MiB reads as `contaminated` to `snapshot`, `backup` and `restore`;
`remove` alone reads it without that total, so it can be reduced, and acts only
when what it reads equals its anchor. Per-file and file-count bounds and every
safety check still apply. An anchor recorded within the total bound still
anchors after that bound is lowered; a store that has grown since its anchor
still refuses. AFTER may remain over the total bound and record `writable=false`
without making the removal's status `error`.

Deletion covers G6-controlled stores and exported copies G6 knows. External
archives and custodian backups cannot be erased by this code. Report retained
shared evidence, immutable versions and deletion receipts honestly.

## Digest preimages

All structured digests use `g6.core.ledger.digest`: SHA-256 of its canonical UTF-8
JSON, with the core canonicalization unchanged.

- Stored-record content ids hash the JSON body excluding its own identity field,
  if one exists. New default/absent fields are omitted for historical concepts
  and entries with purpose `verifier`, preserving their ids. `purpose=verifier` is omitted even
  when explicitly supplied.
- `derivation_digest` is SHA-256 of the exact UTF-8 source bytes of the deterministic
  derivation implementation. It is not model provenance.
- A replay candidate body is the content id of its stored manifest. That manifest
  has exactly `schema` (`replay_method_v1`), `scope_id`, `outcome_row_digests`
  (1–5), `check_sha256`, `judge_descriptor_digest`, `symbol_key_digests` (0–50),
  `consistency_receipt_digests` (0–10), `parent_manifest_digests` (0–50), and
  `created_at`. Digest fields refer to their original owners' immutable records:
  raw UTF-8 check bytes; canonical original judge descriptor; canonical symbol
  key; original outcome-row digest; unchanged execution receipt digest; parent
  replay-manifest content id. This part never recomputes or alters receipt bodies.
  Limit: `ReplayMethodManifest.created_at` is free text that no rule checks to be a date, so the manifest is
  digest-only in every field but `schema` and `created_at`. The date is inside the content id: a changed date is a
  different manifest.
- A memory manifest hashes
  `["g6.memory_manifest.v1", scope_id, [[path, mode, length, raw_byte_sha256], ...]]`
  with the entries in path order when status is `valid`, `empty` or `gap`.
  For `contaminated` or `unreadable`, it hashes
  `["g6.memory_manifest.incomplete.v1", scope_id, status, [[path, mode, length, raw_byte_sha256], ...]]`.
  The second preimage also applies when `chain` marks a foreign scope `contaminated`;
  no store read whole can carry that digest. Previous pointer, home absolute path,
  event attribution and row-count observation are outside both byte preimages.
  A byte digest is SHA-256 of the file's exact raw bytes, including any newlines.
- A local backup's `manifest_sha256` is that same memory-manifest digest. Base64
  is transport encoding and is not substituted for raw bytes in the digest.
- `previous_after_sha256` references the previous AFTER manifest's byte digest.
  `memory_removed.manifest_sha256` references the post-commit remaining store.

W1's authenticated replay/contract validators are not present on this base. There
is therefore no successful replay publication adapter or `knowledge_version`
writer here; no digest or caller assertion is substituted for completed passing
consistency receipts. Partial/failing attempts cannot enter the generic publisher
or replace a selection head. Integrating the success path must validate every
original receipt, judge, source and current protected scope, commit a proposed A0
version through `failure_writer`, and only then emit `knowledge_version` with
  the committed entry/previous/parent/version/scope digests and the replay
  manifest's content id as `provenance_sha256`.
