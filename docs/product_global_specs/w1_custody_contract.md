# W1a custody, exact quotes and calibration admission

These unused modules are prerequisites for W1b. They select no review outcome, open no session/run, execute no
probe, call no model and grant no source access. The host hands them bytes and frozen identities. W1b remains
responsible for consent, approved source routes, receipt authentication, scope and final review decisions.

## Custody API and layout

`probe_custody.save(folder, check_source: bytes, manifest: Mapping) -> Saved` accepts the folder returned by
`completion_hook.folder(session_id)` under the configured G6_HOME. The folder must be given as that function
returns it. Custody finds the home through the same `state_path`, so the folder is accepted however G6_HOME is
spelled, including through a link or a short name. A link or short name for the home or any folder above it is
`unsafe_path`; a short name or `..` of the two names below the home, once they exist, is read as that same folder,
and so (on Windows) is a case variant of them or of their short names unless the folder holding that name is
case-sensitive, when it is `unsafe_path`. A case variant of a name not yet made is `unsafe_path`; on POSIX a case variant is `unsafe_path`. Other folders, linked ancestors in the supplied spelling, reparse points, hard-linked files
and nonregular existing files are refused through the existing storage guards. A folder that is no path is `io`.
Limit: on Windows, a loop or session folder that was made on disk under another case (`Completion_Loop`, or a
session in upper-case hex) is `unsafe_path`, even as `completion_hook.folder()` returns it.
The host, rather than task/model/tool data, chooses the folder and identities. Product G6_HOME must be outside
the editable repository; tests intentionally use the owner-authorized in-tree home.

The input manifest is a closed mapping with:

- `review_sha256`: host-frozen review identity, shared by every save in that review. A new identity starts a new cap.
- `artifact_sha256`: the patch being reviewed, not the generated probe digest.
- Optional `sources`: mapping from relative POSIX source bindings to already-authorized bytes, in addition to
  `check_source`. No absolute, rooted, drive-qualified, backslash, colon, empty, dot or parent components.
- Optional `outputs`: mapping from relative labels (for example `base/stderr`) to raw runner-output bytes.
- Optional `metadata`: JSON data (at most 64 KiB in canonical UTF-8), for command/arguments, environment,
  source classes, quote offsets/lengths and other receipt bindings. This module neither obtains nor authenticates it.

A source binding or an output label is at most 256 characters.

All durable files live below `folder/probe_custody/`:

| Path | Bytes and identity |
| --- | --- |
| `blobs/<sha256>.bin` | Exact check/source bytes, SHA256 over raw bytes |
| `outputs/<sha256>.bin` | Exact retained runner-output prefix, SHA256 over that prefix |
| `manifests/<sha256>.json` | Canonical UTF-8 JSON, SHA256 over those serialized bytes |
| `<review_sha256>.json` | Mutable version-1 aggregate reservation index for that review |
| `*.sha256`, `*.new`, `<review_sha256>.json.lock` | Existing retained-writer completion sidecars, transient publication files, and existing lock convention |

The version-1 retained manifest has `version`, `review_sha256`, `artifact_sha256`, `check_sha256`, `sources`
(relative binding to raw-byte SHA256), `outputs` and `metadata`. Each output descriptor has `sha256` (full original
output), `bytes` (original length), `retained_sha256`, `retained_bytes` and `incomplete` (explicit boolean).
Truncated suffixes cannot be reconstructed from a digest. The index holds `version`, `review_sha256`, `sources`
(distinct source hashes), `output_bytes` and `manifest_bytes`. Index bytes and completion digest must agree before reuse.

One review may reserve at most 20 distinct source blobs, including the probe, each at most 64 KiB. A save may
supply at most 19 extra source bindings and 50 output labels. Retained output has its own 8 MiB budget per review,
reserved and cut across saves. Output may fill that budget; a later save is kept with zero retained output bytes
and the `incomplete` flag. Each descriptor keeps the whole output's digest and the retained prefix's digest.
Manifests have their own 2 MiB budget per review, reserved with sources and output in the same locked index write
before publication. A save whose manifest at its final, cut length does not fit the remaining manifest budget
answers `status=error, reason=io`, reserves nothing and publishes nothing. One manifest is at most 512 KiB.
A review therefore stores at most 20 sources of 64 KiB, 8 MiB of output and 2 MiB of manifests. Completion sidecars
(64 bytes beside each published file), the index and the lock file are not counted. Reservation precedes publication,
so interrupted writes can consume capacity but cannot refill it. Repeated saves of a source reuse its content
address; output and manifest reservations are charged again.
Only indices for the same review are serialised together. Retention/deletion of the enclosing completion session
is the integrator's responsibility; no new global store or cleanup policy is installed here.

Limit: a review whose reservation was interrupted between the index's two writes keeps no further custody; its later saves answer `io` (first reservation) or `digest_mismatch` (a later one).

`Saved` carries `check_sha256`, `manifest_sha256`, `source_bytes` (distinct source bytes in this save), `artifacts`
(distinct source/output blobs plus manifest in this save), `status`, `reason`, `incomplete`, `output_bytes`
(new reservation) and `artifact_sha256`. Counts exclude completion sidecars and index. Error results do not
authorize execution/reuse. Closed reasons are `unsafe_path`, `digest_mismatch` and `io`; limits, invalid inputs
and `G6_PROBE_CUSTODY=off` use `status=error, reason=io`, since the registry has no cap/off literal.
For an error result, byte and artifact counts are zero; it may still have consumed reservations before failing.
Absent manifest identities use SHA256(empty bytes) only as an unavailable sentinel, never fabricated evidence.

`load(folder, check_sha256) -> bytes` validates the digest spelling and session root, then returns a source only
if a published manifest in the folder names it as the check or as an extra source. A manifest's completion digest
and content-addressed name must agree with its bytes, and its decoded sources must be a mapping. A source that
no published manifest names is `io`. The plain source file is read at most 64 KiB plus one byte, with an extra
byte refused before hashing; the returned bytes must hash to the requested name. On refusal it raises only
`ValueError` with `unsafe_path`, `digest_mismatch` or `io`. It reads no repository path and does not attest that
the bytes were executed.

Limit: `load` reads the folder's published manifests until one names the source, each at most 512 KiB and at most 2 MiB for each review, and does not say which review saved it.

## Exact quotes

`source_quotes.check(source: bytes, quote: bytes, offset: int) -> bool` compares only the byte slice at that
offset. It performs no decoding, newline conversion, whitespace normalization or paraphrase matching. Negative,
boolean and out-of-range offsets do not match. Empty quotes match only valid byte positions, including EOF;
this adds no semantic support. `record(boundary, source, quote, offset, source_class, *, artifact_sha256,
requirement_sha256=None)` writes one `source_checked`. Optional absence is omitted, never null. Invalid registry
values produce the existing writer's missing result rather than a fabricated valid observation.

## Trusted calibration API and format

`signal_admission.load(path, *, expected: Expected | None = None) -> Admission` reads only a host-selected local
path, with linked ancestors, network/device paths and nonregular or hard-linked files refused before content
access. Reads are capped at 1 MiB. Parsing uses `decoder_limits.json_value`, rejecting duplicate keys, nonfinite
numbers and decoder resource failures. No tool/task/model field is accepted as a trusted path or binding.

A file over the 1 MiB cap is not read whole: its result carries the SHA256(empty) sentinel as `calibration_sha256`, never the digest of a prefix.
A calibration file over the size cap is refused unread past the cap, and its recorded digest is the digest of no bytes.

`Expected(signal, class_id, candidate_sha256, family, policy_sha256, dataset_sha256)` is supplied from frozen
host configuration. Family is codex or claude; unknown never admits. All four identity hashes must be lowercase
SHA256 strings. A one-argument `load(path)` still reads and returns a result, but cannot admit a self-asserted
artifact. Digests of candidate/policy/dataset must be independently pinned by the host; no referenced data is read.

The enclosing artifact is `{"version":1,"classes":[...]}`, with 1..50 class objects. The selected `class_id`
must occur exactly once. Each selected class has the six Expected fields, `n_correct`, `false_declines`,
`observed_rate`, `wilson_upper`, and, for `symptom_positive`, `n_defective`, `false_supports`. Optional positive
counts on any other signal are checked too. Class definition, source/scope rules and parser/runner version
belong in the independently pinned class/candidate/policy identities. The artifact's byte SHA256 is recorded
as `calibration_sha256`; hash spelling alone authenticates none of those claims.

Counts are nonboolean integers in 0..2^53-1, numerators cannot exceed denominators. Rate and two-sided Wilson95
upper endpoint are recomputed (z=1.959963984540054); stored rate and upper must reproduce within absolute 1e-12.
A stored rate or bound may be written as the integer 0 or 1.
Decisions use the recomputed values and the fixed bounds `rate <= 0.05` and `upper <= 0.10`, including the
false-support side of positive admission. Zero denominator gives `low_sample`; numerical bound breach gives
`bound`. Wrong/missing identities, malformed data, stored-number disagreement and unsafe/unreadable paths give
`provenance`. Missing file gives `missing`; unsupported/missing version gives `version`; success gives `pass`.
There is no separate arbitrary sample floor; Wilson's upper bound determines the necessary sample size.

Historical plain JSON lists remain decodable and return `admitted=false, reason=version`. This deliberately
narrow ruling preserves readability without treating a list as the trusted versioned envelope. W1b must reconcile
its legacy authority reader; legacy admission equivalence is not claimed. No existing reader is changed here.

Rejected results use the independently expected identities when available, otherwise explicit SHA256(empty)
sentinels, family unknown and signal variant. Invalid/unavailable counts are zero and optional measurements are
absent. Measurements are reported when valid matching counts were recomputed, including numeric bound rejection.

Limit: `signal_admission.load` checks that the file is a plain file and then opens it by path; a process of the same user that swaps the file between the two is not refused.
Limit: a calibration file reached through a linked folder at any level is refused. A caller gives the path under a root it has already resolved.
Limit: the admission bound is the Wilson score bound; for small samples it can admit a class that an exact binomial bound at the same level would refuse (for example 0 errors of 35).
The envelope and each class row are open mappings: members this version does not read change nothing.
An empty calibration file has the same digest as a file that was not read.

## Typed records and limits

`probe_custody.record(boundary, saved)` writes one `custody_saved` including patch-bound errors. `signal_admission.record(
boundary, admission, *, artifact_sha256)` writes one `signal_calibration`, including missing/rejected loads.
Caller must invoke record for every load decision. All three writers use `append_typed` with the supplied
EventBoundary's record/task/run/session/phase/invocation fields and the patch artifact digest as Q8 requires;
`EventBoundary.write` cannot pass that envelope field on I0. They open no sessions/runs and retain
the existing writer's result/off/failure semantics. No text, commands, environment or absolute path enters events.
`G6_WORKFLOW_RECORD=off` affects recording only; check/save/load still compute their normal results.

Each `record` answers the writer's `missing` result and writes nothing unless the patch digest is a lowercase
SHA256, whatever the record's setting. `source_quotes.record` also answers `missing` unless source and quote are
both bytes; no hashing precedes these checks. An error result of a save given no valid patch digest is not recorded.
`signal_admission.record` requires the exact `Admission` class and an `admitted` flag agreeing with `reason == "pass"`;
otherwise it answers `missing` with `field_type`. Events retain recomputed floating rates and bounds.
Limit: `record` does not check that an admission is one `load` could return; a hand-built `Admission(True, "pass")`
is stored as given. Only W1b's caller, which records what `load` returned, makes that hold.

Limit: an event alone does not show that retained output was cut; the manifest does.

A digest names bytes and shows nothing about their quality. A matching quote shows no entailment or scope.
Admission bounds a measured false-decline rate on tuning data; it does not show the current task is in that
distribution. Custody under one user's home is not protected from that user. Existing retained writers provide
completion-digest checks; this module adds no stronger power-loss durability or filesystem boundary against the
same user. Filesystem/real-link and record-store acceptance require the lead's host rerun.
