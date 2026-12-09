# Review wlearn-fu 1 (claude/050-wire-learn-fu, 9ec28191..d27f6481)

Reproduce from the review worktree root, using the venv interpreter named in the brief:

    python tests/_review_wlearnfu1/run_review.py d27f6481 [--suite=fu1|lane|r1|r2|r3] [--only=NAME] [pytest args]

The runner extracts `git archive REV src tests pyproject.toml` into `snapshot_<rev8>/`. It runs one test file per
process (300 s cap) with fresh CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, TMP and TEMP folders under `runs/`, with
G6_CLAUDE and G6_CODEX set to `C:\nonexistent\g6-no-host.exe` and G6_DISABLE_LLM=1. Logs are in
`results_<suite>_<rev8>.txt`. Grants in the F1/F2 tests are recorded through the product door
(`api.allow_execution` -> `coding.execution_terms` on a real, clean, committed git repository). The only stand-ins are
the execution adapter (`patch_checks._observe`) and, in F2, the latest-patch lookup.

## 1. Verdict

**CHANGES REQUESTED: two must-close findings (F1, F2) and one limit (F3).**

The follow-up's own change holds up. 0a979fa6 makes `last_review` return {} only for an artifact with no sha256, and
every real ledger artifact carries one (runs.py:433), so no real review is hidden. MCP status runs recovery first and
then shows the close's learning block. The wrong-content refusal executes and materializes nothing.

The defects are one level up. The grant a person gives through the only door that records one cannot match the
digest the replay (and the MCP clarification) compares it with:

- F1: the two digests hash the same tree in different orders. This is a regression from the parent lane's repair 3
  (2fdb2736).
- F2: no door can ever record a grant for a changed patch.

As a result, through the product, a learned probe never runs on any mission's patch.

Results:

- This review's cases (`--suite=fu1`):
  - d27f6481: 10 failed, 4 passed.
  - 9ec28191: 10 failed, 4 passed (the same nodes).
  - beb47758 (before parent repair 3), F1 nodes only: the digest-order invariant and the clarification **pass**. The
    replay node fails there for the old r3-F2 reason.
- The lane's own tests on d27f6481 (`--suite=lane`): repair1 16 passed, repair2 20 passed, repair3 33 passed,
  fu_repair1 10 passed. No WinError 5: `--basetemp` under `runs/` worked.
- Earlier reviewers' cases on d27f6481 (regression evidence only):
  - r1: 25 passed, 1 skipped.
  - r2: 20 passed, 2 skipped.
  - r3: 23 passed, 2 failed, 2 skipped. The two failures are the stated limits:
    `test_attempts.py::test_postlaunch_isolation_coded_exception_still_spends_attempt` (a substituted runner refunds an
    attempt) and `test_recovery.py::test_expired_live_owner_cannot_replay_after_abandonment` (an expired live owner
    replays). Neither is reported.

Node prefix: `tests/_review_wlearnfu1_cases/` inside the snapshot. The editable originals are in
`tests/_review_wlearnfu1/cases/` with the same line numbers.

## 2. Findings

### F1 [must-close] The product grant and the replay/clarification digests hash the same tree in different orders, so a person's grant is never recognized for a typical repository

Nodes:

- `test_fu1_grants.py::test_product_grant_digest_is_the_digest_replay_and_clarify_compare[readme]` and `[dir_prefix]`
- `test_fu1_grants.py::test_product_grant_replays_the_unchanged_baseline[readme]` and `[dir_prefix]`
- `test_fu1_grants.py::test_product_grant_lets_the_clarification_prepare`

Failure lines (d27f6481):

- test_fu1_grants.py:32: `coding.content_digest(source) == bench._digest(snapshot)`, `216ad608... != 8fd79003...`
  for an unchanged tree.
- test_fu1_grants.py:41: "the person's grant for this exact revision and content is not recognized"
  (`cl._allowed` is False).
- test_fu1_grants.py:70, via coding.py:653: `ValueError: G6 ran nothing: no person has allowed G6 to run the code of
  repository 'project' ... (code G6_E_HUMAN_APPROVAL_REQUIRED)`. This is raised right after `api.allow_execution`
  recorded the permission.

Cause:

- src/g6/workforce/coding.py:756. `content_digest`, which is what `execution_terms` records and every grant door uses
  (api.py:77, mcp/mission.py:252/267, decide.py:197), sorts `Path` objects. WindowsPath sorting folds case and
  compares by component.
- src/g6/workforce/bench.py:451. `_tree_digest`, and with it `bench._digest`, was changed by 2fdb2736 (parent
  repair 3) to sort POSIX name strings.

The two orders differ for:

- `README.md` beside `policy.py` (on Windows), which is nearly every repository.
- `extra.py` beside `extra/helper.py` (on every OS).

Consumers that compare a product grant with the string-order digest:

- coding.py:652. `clarify`, the MCP replay-clarification path (`g6_mission_create` -> clarify -> `service.accept` ->
  `coding.clarify`), refuses after the person allowed the repository.
- coding_learning.py:342 (`_allowed`), :350-353 and :369-371. The replay never recognizes the grant, so even an
  unchanged tree refuses.

`coding.start` (coding.py:830) still works because it compares `content_digest` with itself. That is why missions
still freeze.

Earlier revisions:

- 9ec28191 fails all five nodes.
- beb47758 passes the invariant and the clarification nodes, so this is a regression from 2fdb2736. r3-F2's test and
  the lane's tests build the grant with `bench._digest` or an in-test hash instead of the door, so they missed it.
- At beb47758 the replay node failed for the old r3-F2 reason.

The fix needs one canonical order shared by `content_digest`, `bench._digest` and the replay capture. The grant terms
do not change.

### F2 [must-close under the owner's direction, unless the lead rules it a 0.5.0 limit] No door can grant a changed patch, so the close's learned-probe replay never runs on a real mission

Node: `test_fu1_grants.py::test_person_allowed_change_is_replayed_at_close`. This uses a one-file tree, so F1's order
problem does not interfere.

Failure line: test_fu1_grants.py:95, `G6_E_WORKFORCE_PROBE_CONTENT_CHANGED: The captured replay content differs from
the approved digest; nothing ran.` The status is `not_run`.

The person did everything the product lets them do:

- allowed the baseline through `api.allow_execution`;
- tried to allow the change while it was uncommitted, which the door refuses (dirty tree, coding.py:771);
- committed the change and allowed it, which the door records at the new revision.

The close still cannot run the probe on the patch.

Cause: coding_learning.py:370 requires a grant at `standard["baseline_revision"]` for the captured patched tree.
`coding.execution_terms` (coding.py:763-775), the only source of grant terms for every door, records only a clean
checkout's HEAD. A changed file at the baseline revision is therefore never grantable. Exact-content grants for
patched trees exist only in tests that write the digest themselves (fu_repair1 `[patch_only]`, r3-F1).

Effect through MCP:

- Every approved probe on every mission ends `not_run` with `G6_E_WORKFORCE_LEARNED_PROBE_UNMEASURED`.
- A probe can never disagree, so the regression-catching path is present but not accessible.
- `validate` through `replayer` has the same limit, so no product-recorded variant ever executes either.

9ec28191: fails the same way.

Ruling 2 fixes the grant terms, and a fix does not need to change them. One option is an existing door (the allow
dialog or `g6_invoke`, no new MCP tool) that shows and records `{repository, baseline_revision, digest of the captured
replay tree, lines}`. If the lead rules this a limit instead, the learning block should say so plainly.

### F3 [limit now; must-close as soon as any door records a patched-tree grant, for example F2's fix] The tree that runs is not the granted tree when patch names alias on the file system

Node: `test_fu1_materialize.py::test_the_tree_that_runs_is_the_granted_tree[case|trailing_dot|trailing_space|data_stream]`.

Failure line: test_fu1_materialize.py:37. The run gives `[{'policy.py': b'...return False\n'}]`, but the granted tree
is `{'policy.py': <baseline bytes>, 'POLICY.py' | 'policy.py.' | 'policy.py ' | 'policy.py::$DATA': <patch bytes>}`.

Cause:

- `bench._inside` (bench.py:371) and `_files` accept these names.
- coding_learning.py:368 merges them as distinct keys, so the digest at :369 covers two files.
- :376-379 writes both into one file on Windows (the later patch write wins).

The bytes that execute at `policy.py` are not the bytes the grant names there. Ruling d-1 says the digest checked must
be the digest of the bytes that run.

Today this needs a grant for an alias tree, which no door records (see F2). So it is a limit now.

9ec28191: fails the same way.

## 3. Answers to (a)-(e)

**(a) Execution and materialization.**

Sound apart from F3:

- `_replay` captures every covered file's bytes once, links included, and hashes that capture. It writes only that
  capture into a fresh TemporaryDirectory after the grant check, so there is no TOCTOU between check and write.
- `.git`, `__pycache__` and `.pytest_cache` are excluded from both the capture and the copy, so source caches are
  never materialized.
- On refusal, neither `TemporaryDirectory` nor `_observe` is reached (lane repair1 and fu_repair1 pass).
- Control `test_fu1_materialize.py::test_junction_in_the_snapshot_never_materializes_its_target` passes. A junction
  planted in the snapshot is read for hashing, then refused with CONTENT_CHANGED. Nothing is written or executed.

Residual: name aliasing (F3).

**(b) The grant.**

Controls:

- Another venture's grant with identical terms does not authorize (`test_another_ventures_grant_does_not_authorize`
  passes; evidence is venture-scoped).
- Revision and content are exact matches.
- There is no revocation or supersession mechanism for `execution.allowed` at all.
- A grant recorded after the check is irrelevant: the check and the write are adjacent.

Defects: the product grant is never recognized (F1), and a changed patch is never grantable (F2).

**(c) The learning block on MCP status.**

- `api.status` calls `coding_learning.recover(wf, mission_id)` before reading (api.py:169), and `api.bind` recovers
  the venture (api.py:63).
- The block is the mission's own close row only. Control `test_fu1_status.py::test_status_learning_block_is_this_missions_only`
  passes: another mission's status has no block, and the root path does not appear. Error text is `mask_paths`-ed and
  limited to 300 characters.
- The 0a979fa6 guard cannot hide a real review: ledger artifacts always carry sha256 (runs.py:433). Control
  `test_a_real_patch_artifact_keeps_its_held_review` passes.
- Learned probes are shared per owner, not per venture (`store` scope `workforce.coding_probe:<owner>`). A probe
  learned in venture A can appear in venture B's block for the same repository identity. That is the same owner, so
  this is not reported.

**(d) Close and recovery.**

No new defect found. The r2/r3 crash, concurrency and recovery nodes pass on d27f6481, except r3's expired-live-owner
node, which is the stated limit. Repair 1 changed nothing in claim, finish or recover.

**(e) Regressions.**

- The lane's tests and r1/r2 all pass. r3 fails only its two stated-limit nodes.
- New regression: F1's clarification failure (coding.py:652) was introduced by parent repair 3 (2fdb2736). It passes at
  beb47758 and fails at 9ec28191 and d27f6481.

## 4. Unreproduced suspicions

- When the premortem constructs a replay check, `_freeze` writes the check into the scope copy before snapshotting
  (coding.py:955-981). `baseline_digest` then covers a file the person's grant never covered, so `_allowed` and the
  replay refuse even after F1 is fixed. This is reasoned from the code only; not tested.
- Windows `rglob` in Python 3.12 descends into junctions. A junction cycle in a snapshot would make the capture walk
  until an OSError, which is caught as CONTENT_CHANGED. That costs time but is not a safety issue. Not tested.

## 5. Tests that were stopped

- None of this review's own tests were stopped. The junction control created its junction with `mklink /J`.
- Skips inside earlier reviewers' suites on this machine:
  - r1 `test_step_review.py:149` and r2 `test_learning_review2.py:157`, r3 `test_replay.py:85`: no isolation
    backend. The Windows AppContainer cannot read the snapshot's src, and no ACL change was made.
  - r2 `test_learning_review2.py:75` and r3 `test_replay.py:97`: WinError 1314, symlink privilege.
- My first run hit git's "Filename too long" on long run paths. The runner now uses short `runs/<6 hex>` folders and
  `core.longpaths`.

No production, docs or other-test edits; no commits, network, model calls or host programs. The `runs/` folders are
deleted. The snapshot directories (`snapshot_d27f6481`, `snapshot_9ec28191`, `snapshot_beb47758`, each under 50 MB)
are kept, and the .tar files were removed after extraction.
