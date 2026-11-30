# Local replay learning custody

Replay selection chooses checks to rerun. It confers no verifier authority. A
`rule_derived` concept may omit its proposer; `model_proposed` still requires one.
A replay candidate names a `ReplayMethodManifest`, uses deterministic template
assembly without a model exchange, and makes zero model calls. Its library entry
has `purpose=replay_selection`, `status=proposed`, and authority A0. It cannot
enter generic verifier execution, admission, recheck, restore or promotion. The
existing registered held-out gate, including refusal with an empty registration,
continues to govern general verifiers.

## Home scope and byte manifests

The trusted bootstrap supplies `HomeScope(home, scope_id)`. The scope id is an
opaque SHA-256 identity supplied by the custodian, never inferred from task prose,
repository similarity, an arm name, or model/tool input. A writable operation
must target the current `G6_HOME`. Each new person's home starts empty. A copied
home has independent files; symbolic links, junctions, reparse points, case
aliases and multiply named regular files are refused. No personal learned bytes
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
pending authority intent or undo staging prevents a committed snapshot. Unknown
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
callable must recompute the complete protected check against the session's
baseline, using W4's `learning_held` rule, and must return the literal `True`.
It runs before entering the transaction and again before each file mutation.
`G6_LEARNING=off` holds writes. The owner's Q12 hold for linked or hard-linked
installations remains in effect. A held check never authorizes copying, erasure,
candidate evaluation or activation.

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

## Reference-counted cleanup and expiry

The owning stores supply a complete trusted `RetainedEntry` inventory, with each
row's known retrieval, source, receipt, binding, parent and exported-copy file
dependencies. `plan_removal` counts references from all rows left in that
inventory. `remove` purges unshared indexed artifacts, check sources and known
exports together, under the existing undo transaction, and emits `memory_removed`
after commit. It reports the exact retained paths locally and their count in
the typed event. An absent referenced file refuses cleanup before any erasure.

A shared JSONL is a shared file dependency, never a separately erasable line.
Distill chains and objects are immutable under this part's allowed ledger
semantics, so they and their entire dependency closure are explicitly retained.
Such a deletion reports `partial`; it must not be advertised as complete deletion
of a library version. Integration with outcome-row removal is stopped on this
base: `outcome_history` and its deletion transaction are absent. This helper
installs neither another outcome store nor an automatic retention engine. A
caller must not erase a source still referenced by a row it has not removed.

`expired` selects nonactive history older than 180 days since last genuine
execution, or library history older than 365 days. Reads, backup, indexing and
housekeeping do not refresh that timestamp. Active methods and their referenced
ancestry are retained. The caller applies the selected ids through the same
cleanup transaction with `reason=expiry`. Carryable bytes are bounded at 64 MiB;
logical live replay methods are bounded at 1,000. Byte scans and backup validation
enforce the byte bound; the future authenticated replay publisher must enforce
the live-method count. If retention would break required ancestry, refuse the
new addition and report storage limits rather than evicting dependencies.

Deletion covers G6-controlled stores and exported copies G6 knows. External
archives and custodian backups cannot be erased by this code. Report retained
shared evidence, immutable versions and deletion receipts honestly.

## Digest preimages

All structured digests use `g6.core.ledger.digest`: SHA-256 of its canonical UTF-8
JSON, with the core canonicalization unchanged.

- Stored-record content ids hash the JSON body excluding its own identity field,
  if one exists. New default/absent fields are omitted for historical concepts
  and verifier entries, preserving their ids. `purpose=verifier` is omitted even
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
- A memory manifest hashes
  `["g6.memory_manifest.v1", scope_id, [[path, mode, length, raw_byte_sha256], ...]]`
  with the entries in path order. Status, previous pointer, home absolute path,
  event attribution and row-count observation are outside that byte preimage.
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
