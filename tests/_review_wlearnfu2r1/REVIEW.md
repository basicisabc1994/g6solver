# Review wlearn-fu2 1 (claude/050-wire-learn-fu2, 0f97041d..653483f9)

Rerun: `python tests/_review_wlearnfu2r1/run_review.py REV [--suite=fu2r1|fu4|fu3|fu2|fu1|lane|r1|r2|r3]`. It runs from a `git archive` snapshot of REV, one process per file, with fresh homes, no host and no model. The lane suite now includes `test_wire_learn_fu2_repair1.py`.

## 1. Verdict

**Not ready: 1 must-close finding (FU2R1-1).** It is a gap left in the FU4-2 fix, present on all three revisions. There are also two limit findings in the new submit consent path (FU2R1-2 and FU2R1-3) and one ordering limit (FU2R1-4).

## 2. Findings

### FU2R1-1 (must-close): a node spelled as a pytest argument file gets past the FU4-2 gate and collects outside the copy
- Nodes: `cases/test_fu2r1_argfile_node.py::test_an_argument_file_node_cannot_collect_a_test_outside_the_copy` and `::test_an_argument_file_node_cannot_swap_in_a_test_the_patch_planted`
- Failure lines (653483f9), argv tail `['--collect-only', '--', '@a.txt::$DATA']`:
  - Outside: `::test_outside_marker_fu2r1  1 test collected`
  - Planted: `helper_fu2r1.py::test_planted_fu2r1  1 test collected`
- How it gets through:
  - pytest's parser uses `fromfile_prefix_chars="@"`. argparse expands `@name` before it looks at `--`, so the new `--` does not stop it.
  - On Windows, `a.txt::$DATA` is the default data stream of `a.txt`. The patch plants `@a.txt`, which satisfies the existence check, and `a.txt`, which holds the paths to collect.
- Cause:
  - `src/g6/workforce/truth.py:324-329`: `_test_selection_error` refuses a leading `-` and globs, but not a leading `@`.
  - `bench.py:473` and `truth.py:357` check only that the file part exists.
  - The in-place gate, `repo_tests.shape_problem`, already refuses `@`.
- Status on other revisions: 0f97041d and 9ec28191 fail both nodes.
- Evidence: the real `bench.run` and the real `truth.run_isolated`, with only the child boundary stood in. pytest collect-only runs on the exact argv, because no AppContainer backend is available.

### FU2R1-2 (limit; must-close if the dialog's "Mission:" line is meant as authority): one mission's patch grant silently covers another mission
- Node: `cases/test_fu2r1_submit_grant.py::test_a_patch_grant_for_one_mission_is_not_silently_used_for_another`
- Failure line: `mission <B>'s patch was submitted with no dialog and no grant naming it ... asked=[]`
- Setup: two open missions on the same folder and base HEAD. The person grants A's patch ("Mission: A"). B then submits the same text and nobody is asked.
- Cause:
  - The grant is keyed by repository, revision and digest only (`coding.py:910`, `execution_allowed` at `:913`). The mission id is not part of the key.
  - Preflight (`mission.py:301`) and the job's recheck (`:399`) therefore accept A's grant for B.
  - Replay at close (`coding_learning.py:368`, revision `None`) does the same.
- Harm: the bytes are identical, so nothing unshown executes. But the recorded consent names a different mission than the one it authorizes.
- Status on other revisions: 0f97041d and 9ec28191 have no submit dialog (`assert 0 == 1`), so the test does not apply.

### FU2R1-3 (limit): the submitted patch can differ from the granted one
- Node: `::test_the_submitted_patch_is_the_one_the_person_granted`
- Failure line: `granted ['f61deb…'] ... submitted a different patch {'calc.py': 'def double(x):\n    return 2 * x\n'} (digest 274489…)`
- Cause: `mission.py:397` records the grant from `_patch_execution`'s read. `mission.py:424` then reads the tree again and submits that second read. The granted `patch["files"]` are not used.
- Effect: no unauthorized execution. Close replay finds no grant, and the result stays qualified-draft without saying why. The person's grant is wasted.
- Status on other revisions: not applicable on either (no dialog).

### FU2R1-4 (limit, new in d32cc703): an accepted dialog records a grant even when submit then refuses
- Node: `::test_an_accepted_dialog_records_no_grant_when_submit_then_refuses`
- Failure line: `submit to an unconfirmed mission was refused ([G6_E_HUMAN_APPROVAL_REQUIRED] ...) ... a patch grant was recorded: ['Mission: … Patch-tree digest: f61deb…']`
- Cause: the grant is recorded at `mission.py:396-398` before the confirmation and awaiting checks at `:401-404`. The lane's `_submit_grant` helper relies on this.
- Status on other revisions: passes on 0f97041d and 9ec28191.

## 3. Answers

**(a) FU4-1.**
- fu4's two nodes and the lane's create nodes pass.
- create no longer reads open missions. Every create goes through `register`, which raises `G6_E_GIT_REPO_DIRTY` before the dialog, before any record and before anything runs. This includes eliciting missions and missions at other baselines.
- Folder case variants and aliases: `checked_repo` resolves them, and `_patch_execution` requires `standard["repository"] == _name(root)`.
- One remaining cross-mission route, through the content-keyed grant: FU2R1-2.

**(b) Submit consent.**
- The dialog lines are exactly the ones passed to the job. The job recomputes the terms and `_bound` requires equality, so a change during the dialog records nothing (lane test).
- Decline, no dialog, and a probe refusal record and run nothing.
- There is no lock: after the grant, the file is read again (FU2R1-3).
- A grant for one mission covers an identical tree in another (FU2R1-2).
- A grant can be recorded for a submit that is then refused (FU2R1-4).

**(c) FU4-2.**
- Leading `-`, whitespace before `-`, Unicode dashes, `-c`/`-p`/`-o`/`--rootdir` forms, `::` suffixes and keyword text are all neutralized: everything after `--` is positional. `consider_preparse` ignores `--` but only matches args starting with `-p`, which the gate refuses.
- A very long node fails to spawn and is reported as not started.
- Remaining gap: `@argfile` (FU2R1-1).

**(d) Device stems.**
- Behaviour on Windows is unchanged: the `_inside`, `_files`, `_probe_tree`, `_materialize` and `_ReplaySource.open` guards all remain, and 3h passes 31/31.
- POSIX legitimacy is shown only by the lane's simulated-platform tests.
- Cosmetic: the `â` regex at `bench.py:652` is mojibake. It is harmless, because the superscripts are already translated.

**(e) Regressions at 653483f9.**
- Lane: repair1 17, repair2 20, repair3 33, fu_repair1 10, fu_repair2 25, fu_repair3 19 (3 skipped), 3c 24, 3f 32, 3g 13, 3h 31, fu2_repair1 52. All passed.
- Earlier reviews' suites:
  - fu4 4, fu3 9, fu2 17 and fu1 14: all passed.
  - r1 and r2: passed, with skips.
  - r3: only the two stated limits fail (attempts, recovery).

## 4. Unreproduced suspicions

- **Concurrent creates.** `register` resets one shared G6 copy per folder in the async handler. A second create at a new HEAD, made while the first create's job is still running, could freeze the first objective at the second revision. Both revisions were granted. `register` predates this diff.
- **POSIX variants of FU2R1-1.** `_files` refuses `:` in patch names. I found no route on POSIX that a patch alone can plant; a repository-owned `@x_test.py` is not agent-controlled.

## 5. Stopped tests

- None of mine. `test_fu2r1_argfile_node.py` skips off Windows by design.
- Earlier reviewers' skips:
  - r1: 1 (AppContainer).
  - r2: 2 (symlink privilege, no AppContainer).
  - r3: 2 (same causes).
  - fu_repair3: 3 (POSIX-only).
