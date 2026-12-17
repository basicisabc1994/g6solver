# Review wlearn-fu2 2 (claude/050-wire-learn-fu2, 653483f9..142ee61b)

Rerun: `python tests/_review_wlearnfu2r2/run_review.py REV [--suite=fu2r2|fu2r1|fu4|fu3|fu2|fu1|lane|r1|r2|r3]`. It runs from a `git archive` snapshot of REV, one process per file, with fresh homes, no host and no model.

## 1. Verdict

**Not ready: 1 must-close finding (FU2R2-1).** It is a regression from 98dfe0a8. There are also two limit findings (FU2R2-2 and FU2R2-3). Nothing I found collects a test outside the copy.

## 2. Findings

### FU2R2-1 (must-close, regression): pytest's own collected ids are judged by the selection grammar
- Node: `cases/test_fu2r2_collected_nodes.py::test_ordinary_parametrize_ids_keep_a_collection_available`
- Failure line: `reads as {'status': 'uncertain', ...}`
- The refused ids are real `pytest --collect-only` ids: `test_ids[hello world]`, `[a,b]`, `[]`, `[x/y]` and `[caf\xe9]`.
- Cause:
  - `repo_tests.py:1121-1125`: `shape_problem` applies `_test_selection_error` to `"collected node"`.
  - `_read_collection` (`repo_tests.py:4045`) makes the whole answer "uncertain" on the first refused node.
- Effect: the change map of `g6_review_patch` loses collection evidence for any checked file that holds one such test.
- Status on other revisions: 653483f9 and 0f97041d pass.

### FU2R2-2 (limit): the device stem `nul` passes the grammar
- Nodes: `cases/test_fu2r2_device_node.py::test_{truth,in_place,bench}_door_*[nul|NUL]`
- Failure lines:
  - truth: `truth.run_isolated handed the device node 'nul::test_accepts' to the runner (grammar said ''; exists=True)`
  - in-place: the gate passes, and only `G6_E_ISOLATION_UNAVAILABLE` stops the run.
  - bench: `G6_E_WORKFORCE_PROBE_CONTENT_CHANGED: A device path cannot be granted as a file.`, not G6_E_INPUT_VALIDATION.
- Cause:
  - `truth.py:336`: `nul` fits the component alphabet.
  - `truth.py:408`: `exists()` is true for NUL.
  - Only `bench._inside` (`bench.py:653`) refuses it, and under the content-changed code.
- I saw nothing collected outside the copy.
- Status on other revisions: 653483f9 and 0f97041d fail the same way, so this predates the range.

### FU2R2-3 (limit): a patch grant is recorded, then submit refuses
- Nodes: `cases/test_fu2r2_grant_after_refusal.py`
  - `::test_a_tree_moved_after_the_grant_refuses_and_leaves_no_grant`
  - `::test_a_review_that_refuses_leaves_no_patch_grant`
- Failure lines:
  - `submit refused ('[G6_E_MISSION_REFUSED] The working tree changed after its patch was captured...') and submitted nothing, yet the patch grant it recorded first stays`
  - `the review refused ('[G6_E_ISOLATION_UNAVAILABLE] ...') ... yet the patch grant stays`
- Cause: `mission.py:409` records the grant before the freshness check (`:415`), the review (`:440`) and the post-review check (`:442`).
- Effect: the grant covers exactly the bytes shown, for this mission, so nothing unshown runs. But the next submit of those bytes asks no one. This is the FU2R1-4 pattern, beyond the two checks repair 2 moved.
- Status on other revisions:
  - 653483f9: the review node fails; the moved-tree node does not apply.
  - 0f97041d: neither node applies (there is no dialog).

## 3. Answers

**(a)**
- These are refused at every door before any write or runner, with G6_E_INPUT_VALIDATION and a named rule (lane 2c: 181 passed):
  - `@` anywhere, and a leading `-`
  - Unicode dashes and spaces
  - globs, `::$`/`:` streams
  - `~` (8.3 short names), empty nodes
  - traversal, absolute, drive and UNC paths
- Keyword and marker text cannot form a valid node.
- Gaps: FU2R2-1 and FU2R2-2.
- Cosmetic: `./x` and `\xe9` are reported as an "alias spelling".

**(b)**
- The key is mission plus digest, checked at preflight, submit and close.
- Neither a second mission on the same folder nor one with the same text can use another mission's grant.
- An edit made during the dialog is refused (`_bound`).
- Case and alias folders resolve to one name, and each mission has its own snapshot.
- A grant is still recorded when a later check refuses (FU2R2-3).

**(c)**
- Submit passes the captured `patch["files"]`.
- The review is pinned to the pre-capture snapshot digest and rechecked afterwards.
- CRLF and BOM rewrites change the bytes and are refused.

**(d)**
- `_replay` checks the capture, lexical aliases and frozen-scope identity before any grant lookup.
- `allow_execution` rechecks `_tree`.
- Close and status go through `replayer`.
- No mission grant gives `MISSION_NOT_ALLOWED`. CONTENT_CHANGED requires a grant held by this mission.

**(e) Results at 142ee61b**
- Lane, every file passed:

  | File | Passed |
  |---|---|
  | repair1 | 17 |
  | repair2 | 20 |
  | repair3 | 33 |
  | fu_repair1 | 10 |
  | fu_repair2 | 25 |
  | fu_repair3 | 19 (3 POSIX skips) |
  | 3c | 24 |
  | 3f | 32 |
  | 3g | 13 |
  | 3h | 31 |
  | fu2_repair1 | 54 |
  | 2c | 181 |
  | 2c3 | 5 |
  | core fu2_repair2 | 138 |

- Earlier reviews' suites:
  - fu2r1 5, fu4 4, fu3 9, fu2 17 and fu1 14: all passed.
  - r1 and r2: passed, with environment skips.
  - r3: only the two stated limits fail.
- No lead-note assert is weaker than its ruling. The 3c, 3h and fu1 notes keep every no-read, no-write and no-run assert.

## 4. Unreproduced suspicions

- **A→B→A race in the capture window.** The tree could change and change back between submit's first snapshot and the read in `_patch_execution`. The review would then see a tree other than the captured bytes.
- **Planted helper named as a node.** A patch can plant a non-test file (for example `helper.py`) and name it as a grammatical node, and pytest collects it. It stays inside the copy and the result names it.

## 5. Stopped tests

- None of mine. The device nodes skip off Windows.
- The in-place device node is stopped by `G6_E_ISOLATION_UNAVAILABLE` (no AppContainer backend). This happens after the gate.
- Earlier reviewers' skips: AppContainer and WinError 1314 (symlink privilege).
