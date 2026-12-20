# Research component adversarial review 3

1. **Verdict: defect detected; three must-close findings.**

Reviewed `e7cf7e96d7c74ef3fef9331c6a4fa93eabba70e5..40f46a730df442a6e968a1610e1aeaca0c80f9ea`
on 2026-12-09. Repair 2 closes review 2's reproduced event-shape failures and
static-file mkdir envelope failure. Its translated refusal exposes the path;
other scratch I/O failures still escape the research envelope. A separate,
inherited screen defect refuses valid Unicode ledger records.

Only `tests/_review_rescompr3/` was written. Production, prior-review tests and
commits are unchanged. No network connection, model call, Codex program or Claude
program was run. No optional agent fan-out was used.

## Reproduce and results

Run from the worktree root:

```powershell
python tests/_review_rescompr3/run_review.py 40f46a73 -q --tb=short
python tests/_review_rescompr3/run_review.py e7cf7e96 -q --tb=short
python tests/_review_rescompr3/run_review.py 40f46a73 --prior2 -q --tb=short
python tests/_review_rescompr3/run_review.py 40f46a73 --prior1 -q --tb=short -k 'not underlying and not scratch_link_swap'
python tests/_review_rescompr3/run_review.py 40f46a73 --shipped -q --tb=short -k 'not mcp and not describe_lists'
```

The runner resolves a named commit, archives its `src`, `tests`, and
`pyproject.toml` under this directory, and imports production from that snapshot.
An autouse assertion checks the imported package's location. Home, scratch,
temporary files, archives, snapshots and logs stay here. Bytecode and pytest's
cache plugin are disabled. The temp plugin uses ordinary mkdir, without pytest's
private-temp ACL operation. Child programs and socket connections are blocked in
tests, host-program lookup is disabled, and model selection returns `NoModel`.
`G6_CODEX` and `G6_CLAUDE` point to a missing program. The deferred registry listing
is modeled exactly as in the branch tests.

| Run | Product-test failures | Passed | Guard stops | Other |
| --- | ---: | ---: | ---: | --- |
| New tests, `40f46a73` | 28 | 480 | 1 | pytest reports 29 failed |
| New tests, `e7cf7e96` | 28 | 480 | 1 | pytest reports 29 failed |
| Review 2 regressions, `40f46a73` | 0 | 99 | 0 | unchanged tests |
| In-scope review 1 regressions, `40f46a73` | 0 | 20 | 0 | 3 excluded by owner direction |
| Shipped Python selection, `40f46a73` | 0 | 142 | 0 | 137 deselected; 1 expected registry-listing failure |

Logs are `run-40f46a73/custom-output.txt`, `run-e7cf7e96/custom-output.txt`, and
`run-40f46a73/{prior1,prior2,shipped}-output.txt`.

The `mcp` parameter in new tests means the real synchronous `invoke_reply`
handler used by `g6_invoke`; it does not claim full transport delivery. The full
transport attempt and its guard stop are detailed below.

2. **Findings.**

All test nodes below belong to `tests/_review_rescompr3/test_adversarial.py`.
Production cause lines refer to `40f46a73` (the archived production and worktree
agree at these lines).

### F1 — Must-close: scratch I/O failures after mkdir escape the research envelope

Representative nodes:

```text
test_scratch_oserror_is_labelled_storage_refusal[mkstemp-python]
test_scratch_oserror_is_labelled_storage_refusal[mkstemp-mcp]
test_scratch_oserror_is_labelled_storage_refusal[fdopen-python]
test_scratch_oserror_is_labelled_storage_refusal[write-mcp]
test_scratch_oserror_is_labelled_storage_refusal[read-python]
test_scratch_oserror_is_labelled_storage_refusal[unlink-mcp]
test_real_readonly_scratch_cleanup_keeps_envelope[python]
test_real_readonly_scratch_cleanup_keeps_envelope[mcp]
```

All five injected stages fail through both doors: **10 failures**. Each test
injects `PermissionError` only at the named OS boundary, leaving dispatch intact.
Python raises at test line **239**; MCP fails at line **49**, returning
`G6_E_INVOKE_FAILED`, rather than the labelled `G6_E_RESEARCH_INPUT_INVALID`
storage refusal with the op and caller IDs. The fdopen injection closes the real
descriptor itself to keep this review safe; this is not a descriptor-leak test.

The read-only cases give **2 further failures** using a real Windows filesystem
error: a wrapper first runs the actual `Ledger.audit`, then marks the generated
scratch file read-only. The production unlink raises `PermissionError: [WinError
5] Access is denied` in Python at test line **257**, while MCP fails the envelope
assertion at line **49**. Captured `READONLY_SCRATCH_LEFT_BEHIND` records the file
still present after the call. Test teardown then restores the attribute and
removes that test-created file. This WinError 5 is the intended read-only-file
condition, not a sandbox stop: creation, writing, audit, attribute change and
teardown all succeed.

Cause: `src/g6/research/component.py:211` (mkstemp), **214** (fdopen), **215**
(write), and **218** (unlink) lie outside the mkdir-only translation at
**207–210**. The read stage reaches `src/g6/core/ledger.py:124` through the
adapter's audit at `component.py:251`. The boundary at `component.py:476`
does not translate these `OSError`s. Cleanup failure replaces the computed
body result and leaves scratch behind. The must-close issue is the
missing storage-refusal envelope; deletion cannot be guaranteed while the OS
forbids it, and that residual state needs an honest response.

`e7cf7e96`: **all 12 fail**, with the same exceptions/generic MCP codes. These
are remaining inherited storage-boundary defects, not errors introduced by
repair 2. The actual non-writable-directory ACL condition was not manufactured;
mkstemp permission handling is demonstrated by explicit fault injection.

### F2 — Must-close: the new translated mkdir refusal discloses the scratch/home path

Nodes:

```text
test_mkdir_refusal_does_not_disclose_home_or_scratch[python]
test_mkdir_refusal_does_not_disclose_home_or_scratch[mcp]
test_oversize_home_path_is_sanitized[python]
test_oversize_home_path_is_sanitized[mcp]
```

An ordinary file at `$G6_HOME/research/scratch` now correctly produces
`G6_E_RESEARCH_INPUT_INVALID` and remains unchanged, but the reason includes
`[WinError 183] ... '<drive>:\Users\...\home\research\scratch'`. Both outer and inner
warning messages/why fields retain it, as do repeated envelope reason fields.
No caller supplied this scratch pathname as an op parameter. Test line **196**
fails on the full G6_HOME prefix after normalizing Windows repr/JSON escaping;
the same message contains the complete scratch path and Windows user-home prefix.

A 260-character home path component gets a correctly labelled translated
WinError 123 refusal, but still exposes the home prefix. Test line **279** fails
on that prefix, allowing for the door's reason truncation. These add **4 failures**.

Cause: `src/g6/research/component.py:210` interpolates the raw `OSError` into
`PathRefused`; **473–475** then copy it into the result. This bypasses storage's
existing convention of system-independent, path-free refusal reasons
(`src/g6/core/storage.py:43`, `_in_g6s_words`).

`e7cf7e96`: **all four nodes also fail**, but before the privacy assertion:
Python raises the original mkdir exception and MCP returns `G6_E_INVOKE_FAILED`.
The path-bearing *labelled PathRefused translation* is new in repair 2; the
baseline does not provide a passing private refusal.

### F3 — Must-close: valid Unicode episode records are falsely refused

Representative nodes:

```text
test_valid_unicode_episode_round_trip[NEL-echa_verify_ledger-python]
test_valid_unicode_episode_round_trip[NEL-echa_verify_ledger-mcp]
test_valid_unicode_episode_round_trip[LS-echa_evaluate_claims-python]
test_valid_unicode_episode_round_trip[PS-echa_evaluate_claims-mcp]
```

Each test creates a correctly sealed standard and episode ledger, with a short
event detail string containing U+0085, U+2028 or U+2029. The inner event chain is
resealed and the actual core builder seals the outer chain. Exact UTF-8 bytes,
serialized with `ensure_ascii=False`, pass the real `Ledger.audit` control at
test line **178**. Both component operations nevertheless return
`G6_E_RESEARCH_LEDGER_BROKEN` with `Unterminated string starting at...`.
The success assertion at test line **180** fails. **All 12 variants fail.**

Cause: `src/g6/research/component.py:128` uses `text.splitlines()`, which splits
inside valid JSON strings on these Unicode characters. Core's reader correctly
splits JSONL on `"\n"` only at `src/g6/core/ledger.py:127` and explicitly notes why.
No malformed event, stale hash or unsupported Python object is required.

`e7cf7e96`: **all 12 fail identically**. This is an inherited adapter-screen
defect, not a repair-2 regression and not the excluded underlying Python API
malformed-event limit.

3. **Answers to (a)–(d).**

- **(a) Event screen:** the five event fields actually consumed by
  `verify_episode_body`/`_builder_rules` are `seq`, `kind`, `detail`, `prev`, and
  `sha256`. The new screen checks all five. The verifier additionally reads
  `detail.state` for the outcome event, but compares that value rather than
  invoking a numeric/string API on it. Nested detail objects/lists and oversized
  detail texts/lists produce indexed ledger refusals; unknown kinds and broken
  sequence/prev/hash values do too. Extra event keys are ignored by the verifier;
  numeric strings and huge finite integers in detail remain allowable scalar
  values, since no numeric conversion of them occurs. The new tests exercise
  both ECHA ledger operations through both doors: 44 field/detail cases,
  20 non-finite/decoder-limit cases, and 416 deep-extra-value cases (depths 100,
  700, every depth 900–1000, and 1100). All 480 pass, including scratch cleanup
  for the field/deep-value cases. No screen-passing malformed event crash was
  reproduced. F3 is a valid-input false refusal. The certificate-view op uses
  the issuer's core `ChainLedger`, not ECHA episode verification; it makes no
  episode-validity promise.
- **(b) Scratch lifecycle:** mkdir conflict and long-name errors now get the
  storage code, but F1 reproduces escapes at creation, stream acquisition,
  writing, reading and unlink. The controlled real read-only case retains the
  scratch file until test teardown. Normal success, malformed-ledger refusal,
  exception cleanup and static-junction refusal regressions pass. No finding
  reopens the explicitly excluded junction-swap window.
- **(c) Disclosure:** yes, F2 reproduces scratch, G6_HOME and Windows home-prefix
  disclosure in translated refusal replies. The fault-injected generic MCP
  failures in F1 also include the raw OS reason.
- **(d) Regressions:** all 99 review-2 regressions pass, including eager adapter
  export without heavy research imports/work, discovery via existing
  `g6_invoke`, seven working ops, cost-cap bounds, standard screening, research
  refusal/repair-code routing, per-call opt-in, and recursive rejection of
  `verified` output including certificate views. All 20 in-scope review-1
  regressions pass, including flags restored across nested calls, exceptions,
  contexts and threads, plus unchanged environment opt-in. Shipped Python
  component and both repair suites: 142 pass and one expected deferred-listing
  failure. There is no new MCP tool and the explicitly deferred registry listing
  is not a finding. Full MCP transport remains unestablished in this sandbox.

4. **Unreproduced suspicions / limits.**

No additional event-shape escape reproduced, including the dense recursion
boundary sweep. Actual directory ACL denial, disk-full conditions, persistent
sharing locks and arbitrary memory exhaustion were not reproduced; the five
OS-error probes establish boundary behavior for injected PermissionError, not
that every OS condition was physically reproduced. No descriptor-leak finding
is claimed. Full transport behavior is also limited as follows. The owner's
excluded Python APIs, junction swap and deferred registry listing are not
reported as findings.

5. **Tests the sandbox / required safety guard stopped.**

`test_real_mcp_transport_storage_conflict` stopped on **both revisions** at test
line **294**, before `Client(build_server())` executes: Windows asyncio's
self-pipe uses `socket.socketpair()`'s loopback fallback; its `connect` is
rejected by `review_tmp.py:31` under the required no-network guard. It is retained
unchanged as a transport attempt, and full tracebacks are in both custom logs.
This accounts for one of pytest's 29 failed nodes on each revision, and is not a
product finding. The unawaited-coroutine/event-loop destructor messages are
secondary effects of that failed event-loop initialization.

No new test was stopped by private-temp ACLs or unrelated WinError 5. The
read-only test's WinError 5 is reproduced product behavior under a fixture-created
file attribute, as distinguished in F1.
