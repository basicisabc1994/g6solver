# W1a custody, exact quotes and calibration admission

These unused modules are prerequisites for W1b. They select no review outcome, open no session/run, execute no
probe, call no model and grant no source access. The host hands them bytes and frozen identities. W1b remains
responsible for consent, approved source routes, receipt authentication, scope and final review decisions.

## Custody API and layout

`probe_custody.save(folder, check_source: bytes, manifest: Mapping) -> Saved` accepts the folder returned by
`completion_hook.folder(session_id)` under the configured G6_HOME. Other folders, linked ancestors, reparse
points, hard-linked files and nonregular existing files are refused through the existing storage guards.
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
(distinct source hashes) and `output_bytes`. Index bytes and completion digest must agree before reuse.

One review may reserve at most 20 distinct source blobs, including the probe, each at most 64 KiB. A save may
supply at most 19 extra source bindings and 50 output labels. Across saves, retained output reservations total
at most 8 MiB. Reservation is locked and precedes publication, so interrupted writes can consume capacity but
cannot refill it. Repeated saves of a source reuse its content address; output reservations are charged again.
Only indices for the same review are serialised together. Retention/deletion of the enclosing completion session
is the integrator's responsibility; no new global store or cleanup policy is installed here.

`Saved` carries `check_sha256`, `manifest_sha256`, `source_bytes` (distinct source bytes in this save), `artifacts`
(distinct source/output blobs plus manifest in this save), `status`, `reason`, `incomplete`, `output_bytes`
(new reservation) and `artifact_sha256`. Counts exclude completion sidecars and index. Error results do not
authorize execution/reuse. Closed reasons are `unsafe_path`, `digest_mismatch` and `io`; limits, invalid inputs
and `G6_PROBE_CUSTODY=off` use `status=error, reason=io`, since the registry has no cap/off literal.
Absent manifest identities use SHA256(empty bytes) only as an unavailable sentinel, never fabricated evidence.

`load(folder, check_sha256) -> bytes` validates the digest spelling, session root and plain source file, then
checks SHA256 on the same bytes returned. It raises `ValueError` with `unsafe_path`, `digest_mismatch` or `io`
on refusal. It reads no repository path and does not attest that the bytes were executed.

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

## Typed records and limits

`probe_custody.record(boundary, saved)` writes one `custody_saved` including errors. `signal_admission.record(
boundary, admission, *, artifact_sha256)` writes one `signal_calibration`, including missing/rejected loads.
Caller must invoke record for every load decision. All three writers use `append_typed` with the supplied
EventBoundary's record/task/run/session/phase/invocation fields and the patch artifact digest (Q8 assumed as
recommended); `EventBoundary.write` cannot pass that envelope field on I0. They open no sessions/runs and retain
the existing writer's result/off/failure semantics. No text, commands, environment or absolute path enters events.
`G6_WORKFLOW_RECORD=off` affects recording only; check/save/load still compute their normal results.

A digest names bytes and shows nothing about their quality. A matching quote shows no entailment or scope.
Admission bounds a measured false-decline rate on tuning data; it does not show the current task is in that
distribution. Custody under one user's home is not protected from that user. Existing retained writers provide
completion-digest checks; this module adds no stronger power-loss durability guarantee or race-proof filesystem
boundary against the same user. Filesystem/real-link and record-store acceptance require the lead's host rerun.
