# Review wlearn-fu 3 (claude/050-wire-learn-fu, e6e0d669..d6b7d5ac)

Rerun: `python tests/_review_wlearnfu3/run_review.py REV [--suite=fu3|fu2|fu1|lane|r1|r2|r3] [--only=NAME]`
(a snapshot of REV; one process per file; fresh per-run homes; no host, no model).

## 1. Verdict

**Not ready: 1 must-close finding.** There is also 1 limit, and 1 restated node is red, for the lead to fix.

## 2. Findings

### FU3-1 (must-close, regression): the bench's own test/runner gate is bypassed by Windows spellings
- Nodes:
  - `cases/test_fu3_bench_spellings.py::test_a_patch_cannot_plant_a_conftest_in_the_copy_the_runner_executes[backslash-dotdot-root-conftest | backslash-tests-conftest | trailing-dot-root-conftest | trailing-space-root-conftest]`
  - `::test_a_named_test_node_stays_inside_the_repository_copy[backslash-dotdot | drive-letter]`
- Failure lines (d6b7d5ac):
  - `the bench accepted the patch path 'x\\..\\conftest.py' and the runner was handed a copy holding 'conftest.py' (a pytest start-up file the original repository does not have)`. The other three spellings fail the same way (`tests\\conftest.py`, `conftest.py.`, `conftest.py `).
  - `the bench handed the runner the node '..\\outside\\test_out.py::test_out', whose file ... is outside the copy`. Same for `C:/outside/test_out.py`.
- Cause:
  - `src/g6/workforce/bench.py:374-379`. 914ae7a0 removed `_inside`'s backslash folding, its drive-letter refusal and `_windows_key`.
  - `bench.py:437-442`. `_files` judges test files and runner files on the exact POSIX spelling.
  - `bench.py:543`. `_write`'s `Path.resolve()` still uses Windows semantics. It strips the trailing dot or space and treats `\` as a separator.
  - `bench.py:417`. `_tests` accepts `..\` and `C:` nodes. `truth.run_isolated` (truth.py:344) only checks that the file exists.
  - `_tests_altered` compares only files the original has, so a new conftest is not caught.
- e6e0d669: all 6 pass. 9ec28191: the trailing-dot and trailing-space cases fail; the other 4 pass.
- Reach: the `workforce.run_tests` door (`calls._registry_invoke` -> `bench.run`, including `patch_checks` through `regression`).
  - Coding-mission patches are stopped earlier, by `check_submission`'s exact scope.
  - The bench's own stated guarantee ("a patch may not edit a test or configure the runner") is broken. A planted conftest can force tests to pass.

### FU3-2 (limit): the scope guard's alias code is decided by casefolding names, not by the filesystem
- Nodes:
  - `cases/test_fu3_scope_codes.py::test_an_8dot3_alias_of_the_scope_file_gets_the_alias_code`
  - `::test_a_name_ntfs_keeps_apart_from_the_scope_file_gets_the_outside_code[sharp_s | kelvin_sign]`
- Failure lines (d6b7d5ac):
  - `POLICY~1.PY` opens `policymodule.py` on this volume, but gets `G6_E_INPUT_VALIDATION`.
  - `straße.py` and `Kelvin.py` (Kelvin sign) are files NTFS keeps apart from the scope file, but get `G6_E_WORKFORCE_PROBE_CONTENT_CHANGED`.
- Cause: `src/g6/workforce/coding.py:772-773` (`alias_key` uses `casefold`).
- Every case is still refused; only the code is wrong.
- e6e0d669 and 9ec28191 also fail these nodes, because they give no code at all.

## 3. Answers

**(a) Pre-consent probe.**
- Every route builds its terms with `execution_terms`, and `_probe_tree` (coding.py:803, :821) runs before the question:
  - the Python API, for new and existing missions;
  - the MCP `execution` and `create` (patch and plain);
  - the CLI `decide allow`.
- `coding.allow_execution` probes `_tree` again and refuses terms that carry only a digest (coding.py:837-844). No `EXECUTION_ALLOWED` writer bypasses this.
- A forged `_tree` gains nothing, and the replay re-checks identity and the digest itself, so a time-of-check/time-of-use gap fails closed.
- Long paths are enabled on this machine, so the probe-versus-replay path-length difference could not be tested.

**(b) Identity.**
- Both kinds of capture compare literal `os.stat` with ordinary `fstat`, and `_materialize` ends with a full listing and byte comparison (`_digest(copy) == _tree_digest`). That comparison catches what identity alone misses: case-merged directories, 8.3 names and hard links.
- I found no capture or materialization path that skips these checks.
- Not covered: the `coding.start` path (`content_digest`, then `copytree`). It is outside the diff.

**(c) Freeze stand-ins.**
- The `frozen()` helpers restore `truth.run_suite` and `objective.preflight`, and assert that both are inactive afterwards. I found no leak.
- Rule 1 is not fully met in restated nodes:
  - `test_wire_learn_fu_repair3.py:135` and `:168` are restated rule-4 nodes, but still monkeypatch `coding.frozen`.
  - The rule-4b node fakes the filesystem's alias answer by patching `builtins.open`, so its probe outcome is simulated.

**(d) Scope guard and codes.** See FU3-2. Every refusal I tried carried a stable `G6_E` code. The aliases that reach the bench door without the guard are FU3-1.

**(e) Regressions in earlier nodes (d6b7d5ac).**
- Lane: repair1 17, repair2 20, repair3 33, fu_repair1 10, fu_repair2 25, fu_repair3 16 (3 skipped), 3c 24, 3f 32, 3g 13. All passed.
- fu1: 14 passed. fu2: 17 passed. r1 and r2: all passed (with skips).
- r3: the two stated limits fail (attempts, recovery). One more node is red: **the restated `test_replay.py::test_close_uses_approved_patch_digest_without_rewriting_frozen_baseline` fails at d6b7d5ac and passes at e6e0d669.**
  - Failure: `assert "learning" in got`.
  - Cause: `at_close` returns None because no probe is active for the mission's key. The lead's `active_for` patches `r1.KEY`, but `test_wire_learn_repair1._active(wf, key=KEY)` bound its default when the function was defined. So the approved probe has the fixture key, not the real freeze's key.
  - This is a defect in the lead note's test helper, not in src. As a result, the property this node guards goes unchecked at HEAD.

## 4. Unreproduced suspicions
- Before refusing device stems, `_probe_tree` opens each ordinary path, for example `...\COM1`. On a machine with that device, the probe touches it.
- After a commit, an open mission for an older baseline sends every `g6_mission_create` for that folder to the old mission's patch grant. A new mission cannot be created there until the old one is closed.
- A committed uppercase `__PYCACHE__` holding unchecked-hash `.pyc` files is outside `_IGNORED_PART`. A replay could then run bytecode instead of the patch.

## 5. Stopped tests
- None of mine.
- r3 `test_replay.py`: 1 skip because no AppContainer isolation is available, and 1 skip on symlink privilege (WinError 1314).
- fu_repair3: 3 skips, POSIX-only.
