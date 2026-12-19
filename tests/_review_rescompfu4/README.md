# Research component follow-up adversarial review 4 (last)

1. **Verdict: one new-to-review must-close finding; carry it to `-fu2`.**

Reviewed `b8f8e3825641d29057e230a3a77dcae1ccb33f4d..b75f7d64d8847198add4fede7f269f70d67d7cc6`
on 2026-12-09. The new finding is inherited: the research home can be a network
or device path, and is passed to native resolution before any local-path gate.
This conflicts with the component's no-network guarantee. The tests establish
entry into that resolver, not a completed connection or device access.

The three known review 3 findings are not reported again. No repair was made.
Under the supplied final-review ruling this new leftover belongs on `-fu2`.

Read the three commit messages and `git diff b8f8e382 284a7346`, follow-up
review 2's report, the repair 3 test file, component.py, and core/storage.py.
`src/g6/research/storage.py` does not exist; research imports core/storage.py.
The replacement home-guard assertions and moved contained fault seams are
treated as the lead directed, without treating those changes as dropped tests.

All new tests and generated state are under this directory. The runner archives
the named commit and imports production from `snapshot-REV/src`; an autouse
assertion checks the import location. It redirects HOME, USERPROFILE, CODEX_HOME,
CLAUDE_CONFIG_DIR, G6_HOME, TEMP and TMP here, disables host-program discovery,
points G6_CODEX and G6_CLAUDE to a missing program, and disables model use.
Tests reject child-process creation and socket connects. No network requests,
model calls, host-program launches, commits, or agent delegation occurred.
No production or previous-review file was edited.

**Process limitation:** two installed skill instruction files, using-superpowers
and using-g6, were read under real `~/.codex`. Those reads fall outside the
requested read scope. No user configuration there was inspected or modified;
full compliance with the worktree-only read restriction is not claimed.

`listed` isolates the deferred research registry/catalogue listing, as in the
previous reviews. MCP means the actual synchronous `invoke_reply` handler
behind `g6_invoke`; it does not mean a successful real MCP transport session.
Home probes substitute NoModel to isolate research dispatch from the held
pre-dispatch provider/home lookup. No new MCP tool is introduced.

Reproduce from the worktree root:

```powershell
python tests/_review_rescompfu4/run_review.py b75f7d64 -q --tb=short
python tests/_review_rescompfu4/run_review.py b8f8e382 -q --tb=short
```

| Final run | Outcome |
| --- | --- |
| New suite, b75f7d64 | 48 finding failures, 1 known dependency stop, 281 passed |
| New suite, b8f8e382 | 93 failed, 237 passed |
| Prior review 1 selection | 20 passed, 3 owner exclusions |
| Prior review 2 | 99 passed |
| Prior review 3 selection | 508 passed, 1 owner transport exclusion |
| Prior review 4 selection | 116 passed, 1 owner transport exclusion |
| Follow-up review 1 selection | 135 passed, 6 strict xfails, 26 deselected |
| Follow-up review 2 selection | 384 passed, 1 known dependency pin excluded |
| Follow-up review 3 passing selection | 361 passed, 41 deselected |
| Follow-up repair 1 | 120 passed |
| Follow-up repair 2 | 129 passed, 12 strict issuance xfails |
| Follow-up repair 3 | 176 passed |

The prior-review and repair selections total **2,048 passes and 18 strict
xfails**. Prior tests are regression evidence only. Their logs and JUnit files
are under `run-b75f7d64/`, named by suite. New-suite logs are `custom-output.txt`
and `custom-junit.xml` under each revision's run directory. Ruff passes for the
three new Python files with `--no-cache`.

2. **Finding F1 — Must-close: a network/device home reaches native resolution.**

Representative exact new nodes, all in `test_adversarial.py` here:

```text
test_nonlocal_home_refused_before_native_resolution[unc-environment-echa_verify_ledger-mcp]
test_nonlocal_home_refused_before_native_resolution[unc-forward-default-home-echa_evaluate_claims-python]
test_nonlocal_home_refused_before_native_resolution[device-pipe-environment-echa_certificate_view-mcp]
```

All **48 nodes fail at line 105**:

```text
assert not resolves, f"prohibited home passed to native resolver: {resolves!r}"
AssertionError: prohibited home passed to native resolver: ['\\\\review.invalid\\share\\fu4-private']
```

The matrix covers the three ledger-consuming operations, Python and the MCP
handler, explicit G6_HOME and default Path.home, and UNC, forward-slash UNC,
extended local-device syntax and named-pipe device syntax. The default-home
case includes the normal `.g6` suffix. Destinations are synthetic strings.

The test wraps `Path.resolve` and records a prohibited root, then raises
OSError **before calling the native implementation**. It also prohibits scratch
allocation. The component's later response has the correct stable scratch
storage refusal, reveals no private marker, and allocates nothing. Those
assertions pass before the assertion about premature resolution fails.
Thus the finding is the too-late refusal, not a refusal-code or masking defect.

Cause on **b75f7d64**:

- `src/g6/research/component.py:315` checks only whether the home is nonempty
  and absolute. Windows considers the tested network/device roots absolute.
- `src/g6/research/component.py:322` passes that object as contained's root.
- `src/g6/core/storage.py:337` applies `_elsewhere` only to the **raw child**
  (`research/scratch`), so the network/device root bypasses that gate.
- `src/g6/core/storage.py:373` calls `Path(root).resolve()` before any equivalent
  check on the root. Resolving a Windows share/device path can open it; the
  storage module's own documentation explains why raw paths are gated first.

This requires a network/device host home configuration or default home, not an
arbitrary ledger parameter selecting a destination. It occurs inside research
after dispatch with the held provider lookup isolated. It is distinct from the
excluded scratch link-swap race and from the held certificate-bound door lookup.

**b8f8e382: all 48 nodes also fail at the same assertion.** Its
`_scratch_folder` instead reaches the root resolver via
`src/g6/core/storage.py:133`, `g6_home().resolve()` in state_path. This is an
inherited missing root gate, not a new regression introduced by repair 3.

**Disposition: must-close against the stated no-network behavior**, for `-fu2`.
No actual connection, pipe access, or write to any such location was attempted
or established. The extended local spelling is additional evidence that the
root bypasses the gate; the UNC cases establish the no-network concern.

3. **Answers to (a)–(e).**

- **(a) Detection-only decoding:** 180 new cases alternate percent-encoding
  depth character by character across UNC, extended, device, NT, drive-relative
  and 8.3 path forms, with keys, values and JSON nested in JSON, through both
  doors. Every path-bearing field is withheld whole. Eight round-cap controls
  retain the original through round seven and withhold at eight/nine. Six
  99,999/100,000/100,001-character controls enforce the field cap. Sixteen benign
  controls retain literal percent escapes, invalid UTF-8 octets, NUL escapes,
  Unicode, nested serialized text, keys and request/run identifiers unchanged.
  These **210 new controls pass**. Earlier key/value split controls, deeper
  caps and key-collision checks also pass. No new disclosure or decoded-evidence
  rewrite was reproduced. Independently path-free fragments are not established
  as safe under arbitrary later reconstruction.
- **(b) One home object and containment:** previous passing tests still observe
  exactly one research home lookup, the same checked object passed to contained,
  allocation inside that root, no research lookup for non-ledger operations,
  refusal of lexical escapes and local junctions outside the root, and private
  refusal text. F1 adds the missing network/device **root** gate. It does not
  contradict the corrected one-lookup assertions. The held provider lookup is
  not promoted to a finding.
- **(c) Guard and post-guard exceptions:** the shipped home Exception and
  BaseException matrices pass. Thirty new post-guard controls inject native
  FileNotFoundError, PermissionError, NotADirectoryError, UnicodeError and
  ValueError from actual contained root resolution, across all ledger ops and
  both doors. Each retains the stable component storage refusal and masks the
  path. Arbitrary programming defects after the guard are not assumed to be
  file-system errors. F1's intercepted OSError also produces the correct refusal;
  the prohibited resolver has already been reached by that point.
- **(d) Cleanup:** forty new controls inject KeyboardInterrupt, SystemExit,
  GeneratorExit and asyncio.CancelledError at fdopen, stream enter/write,
  reader dispatch and unlink. All preserve the original cancellation object,
  close every owned real stream, and exit it once (zero exits when fdopen never
  transferred ownership). A cancellation before unlink performs its deletion
  leaves the expected file, which the test removes after measuring it. Previous
  descriptor-transfer/reuse controls pass. No additional cleanup finding is
  claimed; the three already ruled review 3 defects are excluded from the
  passing regression selection and not reported again.
- **(e) Regressions and MCP pins:** the 2,048 prior/repair passing nodes and 18
  strict xfails are retained as tabulated. Earlier review 2 exercises all seven
  operations through both handlers and checks the g6_invoke discovery route.
  The diff changes no MCP registration/signature file, and the new handler
  signature pin passes. Dynamic tool-name/schema assertions cannot be reached
  with the installed dependency; see item 5. No new tool name or transport
  success is claimed.

Regression commands use this review's runner to keep writes here. Flags and
filters used were:

```text
--prior1 -k 'not underlying_ledger_handles_malformed_standard and not underlying_proposal_rejects_oversized_cost and not scratch_link_swap_does_not_write_outside_home'
--prior2
--prior3 -k 'not real_mcp_transport_storage_conflict'
--prior4 -k 'not real_mcp_transport_storage_conflict'
--priorfu1 -k 'not benign_nonpath_content_is_retained and not mcp_exception_detail_also_masks_paths and not mcp_tool_names_and_invoke_schema_pins and not missing_default_home_is_storage_refusal'
--priorfu2 -k 'not g6_invoke_registration_pins'
--priorfu3 -k 'not close_helper_cancellation_boundaries and not original_exception_survives_cleanup and not g6_invoke_registration_pins'
--fu-repair1
--fu-repair2
--fu-repair3
```

Each was appended to `python tests/_review_rescompfu4/run_review.py b75f7d64`
with `-q --tb=short`. The owner exclusions and issuance strict xfails were
not converted into findings or removed from prior suites.

4. **Unreproduced suspicions and evidence limits.**

No new benign percent rewrite, decoded-path disclosure, key-collision loss,
ordinary local containment escape, or descriptor-reuse damage was reproduced.
Actual network/device behavior beyond F1's intercepted resolver boundary was
deliberately not exercised. A local home junction whose target itself is a
network/device path was not constructed. Arbitrary reconstruction of independently
path-free fragments, encodings outside the tested percent/JSON forms, hostile
Python path objects, persistent native close failures and physically timed
interrupts remain unestablished. All stated held/excluded items remain held.

During harness development, JSON's default ASCII encoding of a benign snowman
introduced `\u2603`, triggering the already held blanket backslash/prose
withholding behavior. The benign-byte control now uses ensure_ascii=False.
That exploratory failure is not a new finding. Removing an unused import and
renaming the handler-signature control were followed by final runs on both
revisions; the logs refer to the final file's line numbers.

5. **Tests stopped by sandbox/environment.**

No newly written test was stopped by WinError 5, temp ACLs, or socketpair.
Ordinary mkdir fixtures avoid pytest's private-temp ACL setup. The F1 resolver
intercept is an intentional effect-prevention boundary, not a sandbox denial.
Known real-transport nodes remain in prior suites and were excluded as directed.

`test_g6_invoke_registration_pins` is retained and stops at **line 269** on both
revisions, before its tool-name or schema assertions:
`src/g6/mcp/families.py:108` calls `FastMCP.get_tools`, absent from installed
FastMCP **3.4.2**. The project requires **fastmcp>=2.14,<3**. This is the known
dependency stop, not a new product finding. No dependency or compatibility
shim was installed.
