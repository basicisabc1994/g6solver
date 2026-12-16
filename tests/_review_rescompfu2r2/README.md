# Research component fu2 adversarial review 2

1. **Verdict: six must-close findings remain on c79bec11.**

Reviewed `1e78c13f..c79bec11`, concentrating on `8c693fc7..c79bec11`.
Read the commit messages, the initial repair diff through `b28fd237`, the
subsequent repair and lead notes, fu review 4's report/tests, component.py and
core/storage.py. `src/g6/research/storage.py` does not exist.

The final new suite has **50 failing nodes and 13 passing controls** on
`c79bec11a8a1aa759448bc31376c72922c17427a`. Every finding below has a newly
written failing test here, run against that archived revision. These are
inherited gaps rather than newly introduced regressions, except that the lock
does not exist at the branch base. Review 1's entire suite is green: **135
passed; no remaining failing node**.

Reproduce from the worktree root:

```powershell
python tests/_review_rescompfu2r2/run_review.py c79bec11 -q --tb=short
python tests/_review_rescompfu2r2/run_review.py 8c693fc7 -q --tb=short
python tests/_review_rescompfu2r2/run_review.py 1e78c13f -q --tb=short
```

| Final new-suite revision | Failed | Passed | Skipped |
| --- | ---: | ---: | ---: |
| c79bec11 | 50 | 13 | 0 |
| 8c693fc7 | 52 | 3 | 8 |
| 1e78c13f | 45 | 1 | 17 |

Older-revision totals include expected failures of positive controls for the
subsequently added code inventory/warning extension. They are not additional
findings. Skips identify owner/action seams absent from those revisions.

The runner archives a named commit, imports its production from
`snapshot-REV/src`, and asserts that import location. Each node has a **25-second
hard watchdog**; the whole pytest process also has a 600-second deadline. Logs
and JUnit XML are in `run-REV/`, with the new suite named `custom`.
HOME, USERPROFILE, CODEX_HOME, CLAUDE_CONFIG_DIR, G6_HOME, TEMP and TMP point into
this directory. Host programs point to missing paths, model use is disabled,
and tests prohibit socket connects and subprocess creation. The harness itself
uses only local git/Python processes. All test fixtures and created junction
targets stay here. No production/prior-review file was edited; no commit,
network request, model call, codex/claude program or agent delegation occurred.

**Process exception:** I read the installed `using-superpowers/SKILL.md` once
under real `~/.codex` before observing the worktree-only read restriction. No
user configuration was inspected or modified there, and no subsequent read
there occurred. Full compliance with that read restriction is not claimed.
The later `using-g6` guidance was read from this worktree's plugin copy.

As in the prior reviews, `listed` isolates deferred registry listing and
NoModel isolates the held pre-dispatch home lookup. Here “MCP” means the real
synchronous `invoke_reply` handler behind **g6_invoke**, not a successful MCP
transport session. No alternative MCP tool was added.

2. **Findings.**

All test nodes below are in `tests/_review_rescompfu2r2/test_adversarial.py`.
Production cause line numbers refer to **c79bec11**. Cancellation matrices use
CancelledError, KeyboardInterrupt, SystemExit and GeneratorExit through both
Python and the MCP handler.

**F1 — Must-close: interruption inside the underlying exit is treated as completed closure.**

- Representative node:
  `test_cancel_inside_underlying_exit_before_close[CancelledError-mcp]`.
  All 8 nodes fail at **test line 110**:
  `AssertionError: exit cancellation left stream open: closed=[False], exits=1, scratch=1`.
- Cause: `src/g6/research/component.py:383` inspects whether the underlying
  Python exit appears in the traceback; **:385** sets `_failed=True` on that
  basis. **:390-391** then mark the owner closed despite the underlying stream
  still being open. Later cleanup skips exit for this owner.
- The wrapper holds a real fdopen stream and interrupts once, immediately
  before real close inside `__exit__`. It exposes ordinary `closed` and `close`
  as well. The original abort object propagates, but the real stream remains
  open and Windows cannot unlink its scratch file. The test closes the stream
  and removes the file after measuring them. This is not an injected persistent
  unlink refusal: no unlink fault is installed.
- **1e78c13f: fails all 8**, same open-stream assertion. **8c693fc7: fails all
  8**, same assertion. A failed exit being invoked is not evidence that it
  released its resource. A fix must also retain the existing no-double-exit
  and descriptor-reuse guarantees.

**F2 — Must-close: a second cancellation before cleanup's close is swallowed without completing that close.**

- Representative node:
  `test_second_cancel_before_cleanup_close_still_closes[CancelledError-mcp]`.
  All 8 nodes fail at **test line 183**:
  `AssertionError: second cancellation skipped stream close: closed=[False], exits=0, scratch=1`.
- Cause: `src/g6/research/component.py:513` calls the owned exit inside
  `_cleanup_io(original, failures)`. A one-shot abort before this call is
  suppressed by **:454-457** when a primary exists. Cleanup then advances to
  deletion without retrying the close. Its outer recovery does not run because
  the original is already being propagated.
- A write raises the primary LEDGER_BROKEN refusal; a trace abort fires at the
  nested cleanup close call. The reply correctly keeps LEDGER_BROKEN on the tip,
  but no exit runs, the stream is open and the scratch file remains. No unlink
  refusal is injected. The diagnostic alone does not satisfy shielded cleanup.
- **1e78c13f: fails all 8**, first at **test line 182** because cleanup replaces
  LEDGER_BROKEN with INPUT_INVALID. **8c693fc7: fails all 8** at the same
  open-stream assertion as the tip. The probe selects each revision's actual
  finalizer seam; there is no unresolved StopIteration in the final new suite.

**F3 — Must-close: reserved console device homes pass the lexical home gate.**

- Representative node:
  `test_additional_device_home_stops_before_resolve[CONIN$-echa_verify_ledger-mcp]`.
  All 12 nodes fail at **test line 208**:
  `AssertionError: device home reached native resolution: [...\\home\\CONIN$]`.
- Cause: `src/g6/research/component.py:336` omits **CONIN$ and CONOUT$** from
  its reserved-name expression. On this Windows runtime the lexical abspath
  check leaves these names unchanged. **:356** forwards the home to contained;
  `src/g6/core/storage.py:373` reaches its native root resolver.
- The test first asserts that the Windows pathlib predicate classifies the
  fixture as reserved. It then intercepts root Path.resolve **before** the
  native implementation and raises OSError. Both console names, all three
  ledger-consuming ops and both doors are covered. Core storage's own
  `_DEVICES` already includes both names. Only bare console names are claimed;
  their extensions are not assumed to share DOS-device stem semantics.
- **1e78c13f and 8c693fc7: all 12 fail**, same resolver assertion. This is a
  missing device-root gate, not a completed console access or path disclosure.

**F4 — Must-close: local home reparse points are resolved before checking their network targets.**

- Representative node:
  `test_local_home_reparse_to_unc_checked_before_resolve[home-echa_verify_ledger-mcp]`.
  All 12 nodes fail at **test line 262**:
  `AssertionError: home resolver reached before network-link preflight: resolves=[...], inspected=[]`.
- Cause: `src/g6/research/component.py:356` passes a locally spelled home to
  contained without a root-link preflight. `src/g6/core/storage.py:373`
  resolves that root first; its subsequent `_link_elsewhere` call at **:377**
  checks only below the already-resolved base for a relative child. A home link
  or a link in its ancestors has already been traversed by then.
- The fixture creates a **real junction to another directory inside its own
  temp folder**, then substitutes a synthetic UNC value only at os.readlink.
  A control first proves `_link_elsewhere(home, 1)` detects that target using
  safe lstat/readlink inspection, without resolution. During research dispatch,
  the resolver is instead reached with neither inspection occurring. Its
  wrapper raises before native traversal. The junction is removed afterwards.
- Both a junction at home and an ancestor junction are covered, across all
  three consuming ops and both doors. **1e78c13f and 8c693fc7: all 12 fail**
  at the same ordering assertion. At base this happens through state_path.
- Evidence limit: this establishes missing preflight with a modeled UNC target;
  no UNC junction was created and no remote traversal/connection was attempted.
  The guarantee at issue is preventing such traversal, not merely refusing a
  resolved result afterwards. This is distinct from the excluded scratch link
  swap race.

**F5 — Must-close: the raw-descriptor branch silently discards a cleanup close error.**

- Representative node: `test_raw_descriptor_close_failure_is_reported[mcp]`.
  Both nodes fail at **test line 302**:
  `AssertionError: raw descriptor close failure missing diagnostics: reply=False, log=False`.
- Cause: `src/g6/research/component.py:517-518` suppresses every OSError from
  raw os.close, assuming fdopen may already have closed it. This discards real
  non-EBADF cleanup errors before `_cleanup_io` can record them.
- fdopen raises without transferring ownership. Cleanup's real os.close
  releases the descriptor, then the injected wrapper reports a CloseError with
  errno EIO. This models a close reporting delayed I/O failure. The scratch is
  successfully removed, and the original storage refusal remains correct, but
  neither reply nor log has CLEANUP_FAILED. Thus this finding does not depend
  on persistent unlink refusal or a descriptor leak.
- **1e78c13f and 8c693fc7: both nodes fail**, same missing-diagnostics assertion.
  Ignoring an already-closed descriptor can remain valid; ignoring every
  OSError does not meet the additive cleanup diagnostic ruling.

**F6 — Must-close: cancellation at the owner's lock-release boundary leaves the lock held.**

- Representative node:
  `test_cancel_at_owner_lock_release_does_not_keep_lock[CancelledError-mcp]`.
  All 8 nodes fail at **test line 351**:
  `AssertionError: owner lock retained after cancellation: [False]`.
- Cause: `src/g6/research/component.py:410`, the `with self._lock` exit
  boundary. A trace abort on the second event for that line occurs after the
  stream action finished, before the native context-manager release. Recovery
  reenters this RLock on the same thread, releases only its new recursion level
  and leaves the original acquisition held.
- A separate thread's nonblocking acquisition proves the lock is retained.
  The original abort object escapes. The test releases its own retained lock
  only after measuring it, so no test hangs or leaves a live blocked worker.
- **1e78c13f: not applicable**, no owned-stream lock (8 explicit skips).
  **8c693fc7: all 8 fail**, same retained-lock assertion. This directly violates
  the lock-free behavior asserted by the lead's after-exit ruling.

3. **Answers to (a)-(e).**

- **(a) Home gate:** F3 exposes two remaining reserved device names; F4 exposes
  root/ancestor reparse traversal before preflight. Review 1's drive-relative,
  mixed slash, UNC, environment/tilde, trailing dot/space, ordinary local,
  case-variant, local extended and 8.3 controls all pass on the tip. The three
  ledger-consuming operations share the gated home through both handlers;
  prior one-home-object and non-ledger independence controls pass. There is no
  reproduced second research home lookup. Actual mapped/subst-to-network
  drives were not configured or exercised.
- **(b) Cleanup:** F1, F2 and F6 violate the claimed ownership/shielding behavior
  at different points. Ordinary enter/write/reader/unlink cancellation,
  descriptor-reuse, idempotent/reentrant/concurrent exit and the shipped
  boundary matrices remain green. There are no awaits in this synchronous
  code; probes inject aborts at I/O calls or traceable Python boundaries.
  F1/F2 leftovers result from an open resource, with no injected unlink fault,
  and therefore are not the accepted persistent-unlink limit.
- **(c) Codes/privacy:** F5 is an uncoded cleanup failure in both Python and
  MCP replies and logs. The inventory control passes. Review 1's original-code,
  close-warning, guarded-add_note and warning-card tests pass. New controls
  prove all original certificate warning fields survive beside the additive
  cleanup_warning. No new path disclosure was reproduced in these diagnostics.
- **(d) Lead notes:** review 1's retargeted cleanup-entry probes all pass,
  including their fired/original/closed-once/no-scratch behavior assertions.
  Dot/space refusals and local/case/extended acceptance also pass. However,
  b28fd237's fu3 **after-exit** matcher still searches _OwnedStream.__exit__ for
  `self._state = "closed"`. That statement moved into _StreamExit and now
  spells `self._owner._state = "closed"`. Its 8 old nodes fail at fu3 test
  **:83 with StopIteration**, before fault injection. My new retargeted
  `test_lead_after_exit_probe_at_completion_seam` reaches that actual seam and
  all 8 nodes pass the original-abort, closed-once, no-scratch and free-lock
  assertions. This is a stale regression probe, not another production finding.
  Also, repair3's 2 unlink/certificate nodes fail its **:173 exact dictionary
  equality** solely because the required cleanup_warning is now additive. New
  controls confirm no original card field changed. Those expectations need to
  accommodate repair 2's ruling; neither stale assertion is concealed as green.
- **(e) Regressions/MCP:** **3,495 regression/repair nodes pass** in the runs
  below, plus 18 strict xfails and 3 skips. The 29 nonpassing regression nodes
  are 18 held pre-dispatch home failures, 8 stale fu3 probes, 2 card-equality
  expectations and the known FastMCP dependency stop. Review 1 has no failures.
  The real g6_invoke handler signature and prior all-seven-operation handler
  tests pass. No MCP registration or tool-signature production file changed.
  Dynamic inventory pins remain stopped by FastMCP 3.4.2; no transport success
  or new MCP tool is claimed.

| Tip regression suite | Passed | Other result |
| --- | ---: | --- |
| _review_rescompr1 | 20 | 3 owner exclusions |
| _review_rescompr2 | 99 | none |
| _review_rescompr3 | 508 | 1 transport exclusion |
| _review_rescompr4 | 116 | 1 transport exclusion |
| _review_rescompfu1 | 135 | 6 strict xfails; 18 held door failures; 8 excluded |
| _review_rescompfu2 | 384 | 1 dependency pin excluded |
| _review_rescompfu3 | 391 | 8 stale probe failures; 2 skips; 1 pin excluded |
| _review_rescompfu4 | 353 | 1 dependency stop |
| _review_rescompfu2r1 | 135 | no failures |
| research component fu repair 1 | 120 | none |
| research component fu repair 2 | 129 | 12 strict issuance xfails |
| research component fu repair 3 | 176 | none |
| research component fu2 repair 1 | 124 | 1 skip |
| research component fu2 repair 2 | 753 | none |
| research component repair 3 | 52 | 2 additive-card expectation failures |

Regression reruns use this runner to keep every generated file in the permitted
directory, for example:

```powershell
python tests/_review_rescompfu2r2/run_review.py c79bec11 --suite _review_rescompfu2r1 -q --tb=short
python tests/_review_rescompfu2r2/run_review.py c79bec11 --suite test_research_component_fu2_repair2 -q --tb=short
```

All other table rows use the same command with their directory name or research
test filename stem as `--suite`. Filters were:

```text
_review_rescompr1: not underlying_ledger_handles_malformed_standard and not underlying_proposal_rejects_oversized_cost and not scratch_link_swap_does_not_write_outside_home
_review_rescompr3, _review_rescompr4: not real_mcp_transport_storage_conflict
_review_rescompfu1: not benign_nonpath_content_is_retained and not mcp_exception_detail_also_masks_paths and not mcp_tool_names_and_invoke_schema_pins
_review_rescompfu2, _review_rescompfu3: not g6_invoke_registration_pins
```

The 18 fu1 `test_missing_default_home_is_storage_refusal` failures occur in
`core/door.py:354 -> person_model -> provider_from_env -> keys -> g6_home`,
before research dispatch, with `RuntimeError: Could not determine home
directory`. They remain evidence of the held pre-dispatch lookup, not new
research findings. Held/excluded tests were not rewritten or repaired here.

4. **Unreproduced suspicions and evidence limits.**

No new ordinary-local alias escape, descriptor-reuse damage, original-warning
field mutation or private-path diagnostic was reproduced. Actual UNC/device
access is deliberately untested; F3/F4 stop at the resolver boundary. F4's
network target is modeled, though the local reparse point and no-I/O preflight
control are real. Mapped drives, subst chains, DFS/reparse varieties beyond the
tested junction, physically timed native interrupts and repeated interruptions
at arbitrary bytecode gaps remain unestablished. No global device mapping was
changed. Persistent native close/unlink failure is not established by these
one-shot fault probes. All owner-held items stay held.

5. **Tests stopped by sandbox/environment.**

No new test was stopped by WinError 5, temp ACL setup or socketpair. Temporary
fixtures use ordinary mkdir and no ACL changes. The Windows sharing refusals
in F1/F2 are consequences of the measured open streams, not sandbox stops.
All final new nodes finish within their hard deadline.

The retained prior node
`_review_rescompfu4/test_adversarial.py::test_g6_invoke_registration_pins`
stops at test **:330**: `src/g6/mcp/families.py:108` calls
`FastMCP.get_tools`, absent from installed **FastMCP 3.4.2**. The repository
requires FastMCP `<3`. This is the known environment dependency stop, not a
new finding. No compatibility shim or dependency change was made. The owner
excluded real-transport nodes were not exercised.
