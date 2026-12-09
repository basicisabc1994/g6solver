# Research component follow-up adversarial review 2

1. **Verdict: four reproduced must-close findings; do not sign off.**

Reviewed `2ed9b9b29af94db6f02a20ecbdce289a95625097..392c75cb4eeb6e2cf9ce4e1183ac8f4475eb6048`
on 2026-12-09. Read the five commit messages and diff, follow-up review 1's
report and harness, both follow-up repair test files, component.py, and the
shared redactor. `src/g6/research/storage.py` does not exist at either named
revision; the component imports `src/g6/core/storage.py`, which was inspected.

All finding tests below were written here, run on the tip, and observed failing.
Their base outcomes are recorded separately. Earlier tests are regression
evidence only. No production or previous-review file was edited; no commits,
network requests, model calls, Codex/Claude launches, or agent delegation occurred.
All writes, snapshots, archives, fake homes, and logs are inside this directory.

**Setup scope breach:** I read the installed `using-superpowers/SKILL.md` and
`verification-before-completion/SKILL.md` under the real `~/.codex` before
applying the task's explicit no-read restriction. Those two reads were outside
the permitted scope. There were no further reads there or to the real
`~/.claude`; no claim of full procedural compliance is made.

Reproduce from the worktree root:

```powershell
python tests/_review_rescompfu2/run_review.py 392c75cb -q --tb=short
python tests/_review_rescompfu2/run_review.py 2ed9b9b2 -q --tb=short
python tests/_review_rescompfu2/run_review.py 392c75cb --prior1 -q --tb=short -k 'not underlying_ledger_handles_malformed_standard and not underlying_proposal_rejects_oversized_cost and not scratch_link_swap_does_not_write_outside_home'
python tests/_review_rescompfu2/run_review.py 392c75cb --prior2 -q --tb=short
python tests/_review_rescompfu2/run_review.py 392c75cb --prior3 -q --tb=short -k 'not real_mcp_transport_storage_conflict'
python tests/_review_rescompfu2/run_review.py 392c75cb --prior4 -q --tb=short -k 'not real_mcp_transport_storage_conflict'
python tests/_review_rescompfu2/run_review.py 392c75cb --priorfu1 -q --tb=short -k 'not benign_nonpath_content_is_retained and not mcp_exception_detail_also_masks_paths and not mcp_tool_names_and_invoke_schema_pins and not missing_default_home_is_storage_refusal'
python tests/_review_rescompfu2/run_review.py 392c75cb --fu-repair1 -q --tb=short
python tests/_review_rescompfu2/run_review.py 392c75cb --fu-repair2 -q --tb=short -rx
python tests/_review_rescompfu2/run_review.py 392c75cb --shipped -q --tb=short -k 'not mcp and not describe_lists'
```

The runner uses review 1's named-commit archive/import method. It runs unchanged
prior test files via `--prior*`, while keeping their snapshots and logs here:
running their original scripts directly would write into the older review
directories, outside this task's edit scope. Production always imports from
`snapshot-REV/src`; the autouse fixture asserts that location. No working-tree
production is imported. The fixture models the same deferred certificate-bound
research listing as the earlier reviews; it does not establish issuance of that
listing. MCP probes use the real `invoke_reply` handler behind `g6_invoke`.

HOME, USERPROFILE, CODEX_HOME, CLAUDE_CONFIG_DIR, G6_HOME, TEMP and TMP point here.
G6_CODEX/G6_CLAUDE point to a missing program, host lookup is disabled, and
G6_DISABLE_LLM is set. The ordinary provider lookup still runs, using fake
storage; only F2 explicitly substitutes NoModel to isolate the research-side
lookup from the held provider lookup. Child processes and socket connections
are rejected inside tests. Automatic pytest plugin loading, bytecode writes,
pytest caching, and the FastMCP update check are disabled. Ordinary mkdir temp
fixtures avoid pytest's private-temp ACL operation. No ACL or dependency changed.

| Final run | Outcome |
| --- | --- |
| New tests, tip | 48 finding failures + 1 dependency stop; 336 passed |
| New tests, base | 207 failed, 170 passed, 8 explicitly inapplicable skips |
| Prior review 1 selection | 20 passed, 3 owner exclusions |
| Prior review 2 | 99 passed |
| Prior review 3 selection | 508 passed, 1 excluded transport node |
| Prior review 4 selection | 116 passed, 1 excluded transport node |
| Follow-up review 1 selection | 135 passed, 6 strict xfails, 26 deselected |
| Follow-up repair 1 | 120 passed |
| Follow-up repair 2 | 129 passed, 12 strict issuance xfails |
| Shipped Python selection and repairs 1–3 | 169 passed, 1 deferred-listing xfail, 164 deselected |

Logs and JUnit results are in `run-392c75cb/` and `run-2ed9b9b2/`, named for
the suite (`custom`, `prior1`–`prior4`, `priorfu1`, `fu-repair1`, `fu-repair2`,
`shipped`). The old follow-up home-default matrix is excluded from the final
regression selection because it reaches the pre-dispatch provider/keys lookup.
An exploratory six-node older home-relative selection reached that same
pre-dispatch lookup; its log is retained as `priorfu1-relative-door-output.txt`,
not counted as a research finding. The new component-only native home controls
and the shipped repair tests cover research-side behavior independently.

Ruff passes for all three new Python files with `--no-cache`. No tracked file
outside this directory changed. The existing git exclusion was not modified.

2. **Findings.**

All nodes are in `test_adversarial.py` here. Production cause lines below refer
to **392c75cb**. The parameter groups exercise both Python and MCP handlers.

**F1 — Must-close: decoding rewrites path-free evidence, and can break serialized JSON.**

Exact representative nodes:

```text
test_benign_percent_evidence_is_not_rewritten[value-label%41-mcp]
test_benign_percent_evidence_is_not_rewritten[key-confidence=95%25-python]
test_percent_quote_does_not_break_serialized_json[mcp]
```

All **26** nodes fail. The first 24 fail at **72**, `assert actual == detail`.
For example `label%41` becomes `labelA`, `confidence=95%25` becomes
`confidence=95%`, and `%FF` becomes the Unicode replacement character. Mapping
keys also gain a suffix despite containing no path: `label%41` becomes
`labelA#0`. A field holding valid JSON for `{"observed": "literal%22quote"}`
comes back as `{"observed": "literal"quote"}`. Both JSON tests fail at **81**
with `JSONDecodeError: Expecting ',' delimiter`. Every answer remains ok and
qualified-draft. These are path-free percent literals, not the excluded
slash-prose withholding limit.

Cause: `src/g6/research/component.py:199` unquotes a detection candidate, then
**209** returns the decoded candidate even when no path was detected. The
key-renaming logic at **249–250** treats this unnecessary change as masking.
The sanitizer should inspect decoded forms without silently changing benign
evidence or the syntax of a serialized document.

**2ed9b9b2: all 26 pass.** This is a repair 2 regression.

**F2 — Must-close: the guard validates one home; storage uses a second unchecked home.**

Exact decisive nodes:

```text
test_home_guard_checks_the_home_storage_actually_uses[relative-python]
test_home_guard_checks_the_home_storage_actually_uses[relative-mcp]
test_home_guard_checks_the_home_storage_actually_uses[empty-python]
test_home_guard_checks_the_home_storage_actually_uses[empty-mcp]
```

All **four** fail at **299**, `assert not allocations`. The home provider first
returns an absolute synthetic home, then returns `Path("relative-home")` or
`Path("")`. The guard accepts the first reading. The second reading is resolved
relative to the snapshot cwd, and a real mkstemp allocates outside the checked
home. `HOME_GUARD` records two lookups and
`allocated_outside_checked_home: [True]`. The resulting answer is ledger-broken,
because the text is parsed, rather than the required component storage refusal.
The component removes the allocated file. All paths remain in this review's
snapshot: the test does not write outside the worktree.

The four `none`/`oserror` second-reading controls pass with a storage refusal.
These are deterministic lookup fault sequences, not a claim of a physically
timed environment race. They exercise research dispatch behind both handlers;
the pre-dispatch provider is explicitly NoModel for this test only.

Cause: `src/g6/research/component.py:315` validates `home`, but **318** calls
`state_path` without using that validated value.
`src/g6/core/storage.py:133` independently calls `g6_home().resolve()` and
turns a relative/empty Path into an absolute cwd path. This bypass is inside
research scratch setup, distinct from the held certificate-bound door lookup.

**2ed9b9b2: inapplicable, all eight nodes explicitly skip.** That revision has
no `_scratch_folder` and no separate validation/use boundary. Its ordinary
relative-native-home refusal controls fail separately; it is not claimed to
have fixed home validation.

**F3 — Must-close: anticipated home faults escape the sanitizer and destroy a storage refusal.**

Exact representative nodes:

```text
test_home_fault_cannot_break_research_storage_refusal[echa_verify_ledger-TypeError-mcp]
test_home_fault_cannot_break_research_storage_refusal[echa_certificate_view-AttributeError-python]
```

All **12** nodes fail across the three ledger-consuming ops. G6_HOME remains
absolute and synthetic; an occupied scratch path produces a real PathRefused.
Path.home is fault-injected to raise TypeError or AttributeError. Python fails
at **97** with the original lookup exception while trying to build the component
answer. MCP reaches **98** but returns G6_E_INVOKE_FAILED instead of
G6_E_RESEARCH_INPUT_INVALID. The occupied scratch file stays unchanged.

Cause: `src/g6/context/redact.py:156` calls Path.home for every text field,
including path-free envelope keys. The fallback at
`src/g6/research/component.py:207` does not catch TypeError or AttributeError,
even though the new home guard explicitly anticipates both at **321**.
The failure is during research's own refusal serialization, after dispatch
with an absolute G6_HOME. It is neither the held early door lookup nor a
separate finding about the excluded generic MCP exception-detail limit.

**2ed9b9b2: all 12 fail.** Inherited incomplete home-error containment; the
cause is the older sanitizer's similarly incomplete catch at component.py:197.
The evidence establishes these two injected lookup fault types, not that the
native Path.home normally raises either for a standard string environment.

**F4 — Must-close against the explicit once-only claim: cancellation after close runs stream cleanup twice.**

Exact representative nodes:

```text
test_cancel_after_stream_close_runs_exit_once[KeyboardInterrupt-mcp]
test_cancel_after_stream_close_runs_exit_once[SystemExit-python]
test_cancel_after_stream_close_runs_exit_once[GeneratorExit-mcp]
```

All **six** fail at **153**, `assert len(exits) == 1`: two calls are observed.
A delegating stream wraps a real fdopen file and performs the real close on
its first exit. A line trace injects the original cancellation at the next
ledger-file line. Finally invokes __exit__ again, now with that cancellation.
The original exception is preserved, the actual file object is closed, and
the scratch file is removed; these assertions pass before the count fails.

Cause: `src/g6/research/component.py:350` closes the stream before **351** sets
`stream_closed`. Cancellation at that boundary leaves the flag false, so
**362** repeats the exit. Cleanup state should reflect the owning file object's
actual state at this boundary. This proves duplicate stream cleanup, **not**
descriptor corruption: ordinary real file close is idempotent, and no new
double raw-close or reused-descriptor damage was observed.

**2ed9b9b2: all six pass**, observing one exit each. This is a repair 2
regression in the explicitly claimed exactly-once invariant.

3. **Answers to (a)–(e).**

- **(a) Decoding:** 294 new path/cap cases pass on the tip: UNC, extended,
  device, NT, short-name, file URI and relative forms; zero, one, two, seven,
  eight, nine and sixteen percent-encoding rounds; keys, values, and JSON
  strings inside JSON strings; both handlers. Eight further mixed-depth/case
  percent cases pass. No decoded private marker escaped. F1 proves benign
  corruption, including invalidation of valid serialized JSON. On the base,
  168 of the main matrix and all eight mixed cases fail privacy checks.
- **(b) Home guard:** shared sequential error/empty/relative cases in repair 2
  pass, with its exact 12 issuance xfails retained. Six new component-only
  controls using native empty/relative USERPROFILE and HOME pass. F2 proves
  the research-side validation/use gap; F3 proves the remaining unguarded
  sanitizer lookup. Neither finding relies on the held provider lookup.
- **(c) Ownership:** the old cancellation matrices, fdopen-abort cases,
  cleanup-error precedence tests and reused-descriptor probes pass. The try
  now covers the previously exposed path-construction boundary. F4 is the
  new post-close bookkeeping boundary. It does not overturn the passing
  evidence that transferred descriptors stay file-object owned and the
  tested original cancellations propagate unchanged.
- **(d) Uniqueness/caps:** suffix reservation controls retain every value,
  remain deterministic, and reveal no path text. Depth 63/64/65/240/2000,
  field sizes 99,999/100,000/100,001, 100,001 list values, 50,001 mapping
  entries, and aggregate text beyond two million characters all keep bounded
  safe replies on both handlers. Oversized fields/subtrees are withheld.
  There is no reproduced collision loss or cap privacy bypass on the tip.
- **(e) Regressions/MCP pins:** selected previous reviews and shipped repairs
  pass as tabulated. Prior review 2 exercises all seven operations through
  both invoke handlers and checks discovery's g6_invoke route. No MCP tool
  registration or signature file changed in this range. The dynamic tool-name
  and g6_invoke-schema pin test is retained but stopped by FastMCP 3.4.2 on
  both revisions; no dynamic pin success or real-transport coverage is claimed.

4. **Unreproduced suspicions.**

No further decoded path disclosure, masked-key loss, cap leak, raw double-close,
or reused-descriptor corruption was reproduced on the tip. No physically timed
Ctrl-C or concurrent environment-change experiment was performed; the observed
boundaries use deterministic injected faults. Interruptions inside mkstemp
before it returns, persistent kernel close failures, disk-full behavior,
arbitrary Python objects with hostile methods, and encodings outside the
percent/serialized-JSON cases remain unestablished. No finding reopens the
owner's excluded underlying-ledger/proposal APIs, scratch link-swap race,
registry validation, generic MCP error-detail or slash-prose limits, or the
base one-authority failure.

5. **Tests stopped by sandbox/environment.**

No newly written test was stopped by WinError 5, temp ACL setup or socketpair.
The known real-MCP-transport nodes were excluded and remain in the older suites.

`test_g6_invoke_registration_pins` is retained. It fails at **314** on both
revisions before asserting the tool names or schema:
`src/g6/mcp/families.py:108` calls absent `FastMCP.get_tools`.
The installed version is **3.4.2**; the project requires **fastmcp>=2.14,<3**.
This is a dependency stop, not a new product finding or sandbox denial. No
dependency installation or production compatibility shim was attempted.

An initial priorfu1 collection attempt lacked that review's helper directory
on PYTHONPATH. The new runner was corrected and the unchanged test selection
then ran successfully. That was a harness setup error, not a product finding
or sandbox stop.
