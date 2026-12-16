# Research component adversarial review 1

All production imports come from a named git-archive snapshot, never the working tree.
No production file is patched. The `listed` fixture models the owner's deferred registry
listing exactly as the branch's existing tests do; its absence is not a finding.

Reproduce from the worktree root:

```powershell
python tests/_review_rescompr1/run_review.py 8eed8ed2 -q --tb=short
python tests/_review_rescompr1/run_review.py ecd8ea1a -q --tb=short
```

Each command archives `src tests pyproject.toml`, runs pytest with that snapshot's
`src` and root on `PYTHONPATH`, and saves output in `run-REV/output.txt`. The third
Python path entry contains only the review's pytest safety/temp plugin. Tests assert
that `g6` actually loaded from the snapshot. Any named revision can be supplied.
All temporary files, homes, archives, and snapshots remain inside this directory.
Network connects, subprocess starts, and actual host-model lookup are blocked.

Findings grouped by cause:

1. **Must-close:** `test_find_routes_to_the_door_describe_can_run` reproduces
   `runnable=False, via=python` although describe and invoke work. The lazy export
   is invisible to discovery's static runnable check. Baseline: not applicable.
2. **Must-close:** the adapter does not translate all input/storage errors into
   labelled research refusals. `test_malformed_standard_is_a_research_refusal`
   covers both ledger ops and both handlers (Python raises TypeError, MCP returns
   G6_E_INVOKE_FAILED); `test_oversized_cost_returns_input_refusal` covers a
   401-digit integer cost (Python raises OverflowError, MCP returns
   G6_E_INVOKE_FAILED); `test_static_link_returns_labelled_refusal` raises
   PathRefused. The two `test_underlying_*` tests fail on both revisions, showing
   the underlying ledger/cost bugs predate the adapter. Adapter/static-link tests
   cannot apply to the baseline, which lacks the component.
3. **Limit:** `test_scratch_link_swap_does_not_write_outside_home` replaces the
   scratch directory with a real Windows junction immediately before mkstemp.
   It observes a real file outside G6_HOME. Requires a concurrent local directory
   writer; the hook controls timing, not the filesystem's answer. All destinations
   remain inside this review. Baseline: no adapter scratch helper, not applicable.

Passing checks cover opt-in restoration after success, refusals, nested calls and
an injected exception; separation from another thread and an independent context;
preserving existing environment opt-ins; disabled direct imports; scratch cleanup
after success/refusal/error; rejection of a static junction without following it;
no caller-named-path read; seven real ops matching describe; the five new refusal
codes' layer/repair declarations; no promotion op; data-only replay and draft ceiling.
These checks are bounded examples, not proof of absence of other failures.

No production-reachable async child-context capture was reproduced. ContextVar
inheritance in a hypothetical future asynchronous callback remains untested.

Sandbox/constraint notes:

- The first invocation stopped all then-collected tests in pytest's private
  temporary-directory setup/cleanup with WinError 5. `review_tmp.py` uses ordinary
  mkdir instead; no ACL or sandbox permission was changed. Final custom runs have
  no setup errors or sandbox-stopped tests.
- `--shipped` also runs the branch's original suite. Two tests requiring full MCP
  transport were stopped by our no-network guard when Windows asyncio attempted
  a loopback self-pipe socket: `test_describe_lists_the_ops_and_the_research_maturity`
  and `test_each_op_answers_through_the_mcp_g6_invoke`. These are constraint stops,
  not product findings. Direct MCP handler calls remain covered by custom tests.
  Original test files and snapshots are retained.
