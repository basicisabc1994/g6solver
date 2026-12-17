# Review wlearn-fu 2 (claude/050-wire-learn-fu, f0a41637..114b0d41, follow-up repair 2)

Reviewer: fresh adversarial Opus reviewer. Rerun any revision with
`python tests/_review_wlearnfu2/run_review.py REV [--suite=fu2|fu1|lane|names|r1|r2|r3] [--only=NAME]`.
The runner archives `src tests pyproject.toml` at REV into `snapshot_<rev8>/`. Each file runs in its own process with fresh
CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, G6_WORKFORCE_DB_DIR, TMP and TEMP under `runs/`, with G6_CLAUDE and G6_CODEX
pointing at a missing program and G6_DISABLE_LLM=1. In the fu2 suite git reads no user or system configuration.
`names_sinks.py SNAPSHOT` prints the sinks `test_git_names.py` reports.

## 1. Verdict

**Not ready: 2 must-close findings and 2 findings for the lead to rule on.** F2 holds: the patch-tree digest and the
replay match byte for byte for CRLF, BOM, later patches, other ventures and other repositories (all tested).
F1 holds too: one canonical ordering is used. F3 (Windows alias normalization) fails in both directions:
- It misses a real NTFS alias (8.3 short names). A granted tree materializes as a different tree, and the module runs
  the patch bytes under another file's name.
- It refuses valid repositories. It runs inside every repository digest, not only at grant, replay and write, so
  ordinary coding missions are blocked with the learned-probe code.

Prior nodes show no regressions (see (f)).

## 2. Findings

### FU2-1 (must-close): an NTFS 8.3 short-name alias is merged at materialization
- Nodes: `tests/_review_wlearnfu2/cases/test_fu2_aliases.py::test_short_name_alias_is_refused_before_any_materialization[recorded]`
  and `[door]`.
- Failure line (114b0d41, both parameters):
  `AssertionError: the tree that ran is not the granted tree: an alias was merged on disk`.
  The tree on disk was `{'policymodule.py': PATCH}`; the granted tree was
  `{'policymodule.py': BASE, 'policy~1.py': PATCH}`.
- Cause:
  - `src/g6/workforce/bench.py:381-389`. `_windows_key` folds case and strips trailing dots and spaces. It knows nothing
    of 8.3 short names, so `_canonical_tree` (bench.py:392-410) accepts `policy~1.py` beside `policymodule.py`.
  - `src/g6/workforce/coding.py:783-784`. The door grants that tree; `[door]` shows `api.allow_execution(mission_id=,
    files=)` records it without refusal.
  - `src/g6/workforce/coding_learning.py:375-378`. The replay writes the captured names in str order: `policymodule.py`
    first, which takes the short name `POLICY~1.PY`, then `policy~1.py`, which opens that same file and overwrites it.
- The test skips when TEMP's volume makes no 8.3 names. Here (C:) it does.
- At f0a41637 and 9ec28191: `[recorded]` fails the same way. `[door]` cannot apply (there was no patch door).
- Reach: the alias name must be in the frozen scope, or in a snapshot made on a volume without 8.3 names (for example a
  `G6_WORKFORCE_DB_DIR` off C:) while TEMP is on C:. Low reach, but the letter of F2/F3 is broken: the tree run is not
  the tree granted, and a collision is merged instead of refused.
- Fix direction: after materializing, compare the run directory's own listing and bytes with `captured` before
  `_observe`. Or write each file with exclusive create (`open(..., "xb")`) and refuse with the stable code on
  `FileExistsError`.

### FU2-2 (must-close: regression, narrow): casefold refuses names NTFS keeps apart, blocking clean repositories
- Nodes: `test_fu2_aliases.py::test_names_ntfs_keeps_apart_do_not_block_a_clean_repository[sharp_s]` and
  `[kelvin_sign]`.
- Fixtures: a git repository with `strasse.py` + `straße.py`, or `kelvin.py` + `Kelvin.py`. On this machine both
  files exist side by side and git tracks 3 files.
- Failure line (114b0d41), on the plain grant door
  `api.allow_execution -> coding.py:798 -> coding.py:758 content_digest -> bench.py:503 -> bench.py:406`:
  `ValueError: G6_E_WORKFORCE_PROBE_CONTENT_CHANGED: Repository paths collide on Windows; nothing was written or run.`
- Cause: `bench.py:383` uses `str.casefold()`. That folds ß to "ss" and the Kelvin sign to "k", which NTFS's per-character
  upcase table does not do. `bench.py:503` (`_tree_digest` -> `_canonical_tree`) applies the check to every digest: the
  person's grant, `coding.start` (coding.py:854), `bench._digest` (bench.py:512, used by `_prepare`, `advance` and
  `snapshot_problem`) and `_snapshot` (coding.py:747).
- At f0a41637 and 9ec28191:
  - `[sharp_s]` passes.
  - `[kelvin_sign]` fails for an older reason, a digest-order mismatch (`assert 'ba26…' == '1731…'`, the Path-ordering
    defect F1 fixed). At 114b0d41 it now fails by refusal instead.
- Fix direction: compare per character with the simple uppercase mapping (`c.upper()` only when it is one character),
  not `casefold`. Apply the alias refusal only where bytes are written or replayed (grant, replay, `_write`), not inside
  every digest.

### FU2-3 (lead to rule: the literal F3 text asks for this refusal, but it now reaches every coding mission): a device-stem file blocks every clean-repository digest
- Nodes: `test_fu2_aliases.py::test_a_device_stem_file_does_not_block_every_coding_mission[aux.py]`, `[pkg/con.py]`
  and `[nul.txt]`.
- Failure line (114b0d41), on `coding.content_digest` -> `bench.py:503` -> `bench.py:400` -> `bench.py:377 _inside` ->
  `bench.py:387`:
  `ValueError: G6_E_WORKFORCE_PROBE_CONTENT_CHANGED: A repository path has a Windows alias or reserved name`.
- Cause: `bench.py:377`. `_inside` now calls `_windows_key` (regex at bench.py:386), and `_canonical_tree` runs it in
  every `_tree_digest`.
- On POSIX, a git repository holding `aux.py`, `con.py` or `nul.txt` is ordinary. It now cannot get a grant or start any
  coding mission, and it is refused with a learned-probe code that says nothing about the real reason. On this Windows
  11 the files are ordinary, but Git for Windows refuses to index `aux.py`, so the Windows user path is unaffected.
- At f0a41637 and 9ec28191: passes, so this is a regression.
- Recommendation: keep the F3 refusal at grant, replay and write only (as FU2-2).

### FU2-4 (limit): the reserved-name pattern misses COM0, LPT0 and the superscript devices
- Nodes: `test_fu2_aliases.py::test_grant_refuses_every_reserved_device_name[COM¹.py]`, `[lpt².txt]`, `[COM³]`,
  `[com0.py]` and `[LPT0]`. This is the lane's own `test_grant_refuses_device_and_stream_paths` with the names it omits.
- Failure line (114b0d41): `Failed: a device name reached the person` (the door's approver was called).
- Cause: `bench.py:386`. The pattern is `con|prn|aux|nul|com[1-9]|lpt[1-9]`, while Microsoft's list also has COM0, LPT0,
  COM¹-³ and LPT¹-³.
- On this Windows 11 these names make ordinary files, so no harm was reproduced here. On earlier Windows builds they
  open devices.
- At f0a41637 and 9ec28191: cannot apply (no patch door; skipped).

## 3. Causes of the known items

1. `test_fu1_grants.py::test_person_allowed_change_is_replayed_at_close` fails with
   `G6_E_WORKFORCE_PROBE_CONTENT_CHANGED` (test_fu1_grants.py:95). It fails the same way at f0a41637.
   - The reviewer's path commits the change and allows it through the plain door. That door records
     `(repository, NEW HEAD, content_digest)` (`coding.py:797-798`).
   - The replay checks `(repository, standard["baseline_revision"], digest)` (`coding_learning.py:369`).
   - The digests are equal (both `{policy.py: PATCH}`); only the revision differs. The baseline grant exists, so
     `coding_learning.py:370` reports MOVED (CONTENT_CHANGED).
   - The builder's path uses the mission-bound door (`coding.py:768-788`), which records `standard["baseline_revision"]`
     (`coding.py:784`).
   - After a commit no door can record the pair the replay needs. The MCP route only matches an open mission whose
     `baseline_revision == HEAD` with an uncommitted patch (`src/g6/mcp/mission.py:282`, `:291`). The plain door always
     binds the current HEAD.
2. `tests/harness/test_git_names.py::test_every_place_a_git_name_becomes_text_is_the_rule_or_its_bytes_or_ruled_on`
   fails at 114b0d41 and passes at f0a41637.
   - The new flow is `g6.mcp.mission._patch_execution`. Lines 298-302 key `files` by `repo_tests._in(rel)` over
     `_changed(repo_tests.change(...))` and hand them to `coding.execution_terms(wf, name, mission_id=mid,
     files=files)`, a module in ROOTS.
   - `create` (mission.py:311-316) unpacks that tuple, so the analyzer treats `mid` and `repository` as names too.
   - Before, the only git-name handoff here went to `api.submit_patch` (not traced).
   - Sinks seen (15 at my run; `names_sinks.py`):
     - bench:373, 374, 375 `str(relative)`; bench:376, 453, 457, 459 `relative`; bench:489, 496 `name`;
     - coding:545, 550 `mission_id`; coding:785, 799 `line.format(**terms)`; coding:786 `mission_id`;
     - view:503 `mission_id`.
   - bench:376/453/457/459 really do put a git-listed name into exception text (`{relative!r}`). That text reaches the
     client through `_guarded`, so this is not only an analyzer artefact.

## 4. Answers (a)-(f)

(a) **Patch-tree digest vs the bytes that run.**
- Grant (`coding.py:780-784`) and replay (`coding_learning.py:363-364`) both use `bench._replay_tree` /
  `_overlay_tree`, and the replay writes exactly `captured`. Tested:
  - CRLF and BOM bytes are granted and run byte for byte (`test_fu2_grants.py::test_crlf_and_bom_bytes_are_granted_and_run_exactly`).
  - A patch that changes after the grant is refused with nothing materialized
    (`test_a_patch_grant_does_not_authorize_a_later_different_patch`; the code is NOT_ALLOWED when the baseline itself
    is not granted).
- Deleted and renamed files: a patch cannot express a deletion. The MCP grant refuses an unreadable changed file
  (mission.py:299-300), and submit refuses it (mission.py:409-412).
- Binary or non-UTF-8 files: refused by decode (a ValueError, sent to `_guarded`).
- Empty directories are neither hashed nor materialized.
- Links: the grant refuses them (`_refuse_links`, coding.py:776). The replay hashes link targets' bytes and writes
  regular files, so only granted bytes run.
- Snapshot files added after the grant change the digest (the lane's and fu1's drift tests pass).
- Exception: FU2-1. An 8.3 alias makes the run tree differ from the granted tree.

(b) **Grant pair.** All of these are refused (`test_fu2_grants.py`, 5 passed):
- another venture's mission;
- another repository;
- a different patch after the grant.

The base HEAD recorded is the standard's (`test_a_grant_shows_both_values_it_records`).
- Grants carry no mission id. A grant for mission A also authorizes mission B when B's snapshot plus patch hash
  identically, which means the same bytes. Acceptable under ruling b.
- No revocation or supersession of execution grants exists anywhere in src (grep). An old grant stays valid for its
  exact tree forever. Not tested further: there is nothing to revoke.

(c) **MCP grant question.**
- The lines contain the EXECUTION_TERMS (Repository, Revision, Content digest) and "Mission: … Base HEAD: … Patch-tree
  digest: …". Both values are shown, and the lines recorded are the lines shown (tested at the API door). The builder's
  MCP test asserts both values in the dialog.
- `execution()`'s absolute `name` stays inside the tool (mcp/__init__.py:708-717 never returns it).
- The ambiguity refusal names no mission.
- The status and clarify replies after a grant were not tested by me (context budget): see section 5.

(d) **Windows normalization.**
- Still merged: 8.3 short names (FU2-1).
- Over-refused: casefold-only equivalences (FU2-2) and device stems in every digest (FU2-3).
- Missed reserved names: COM0, LPT0 and COM¹-³ / LPT¹-³ (FU2-4).
- Correctly handled:
  - `con.txt` and `nul.` are refused;
  - `policy .py` is allowed (a distinct NTFS name);
  - `::$DATA` is refused;
  - refusals write nothing (the builder's tests and my `[door]` evidence check).
- U+0131 (ı) vs `i` is not merged by this NTFS (checked by probe), so there is no gap there.

(e) **Canonical ordering.** The grant, `content_digest`, `bench._digest` and the replay all go through
`bench._tree_digest` / `_canonical_tree`. No other tree digest exists on the grant or replay path. `_ask_replay`
(coding.py:592) compares per file, and `repo_tests` artifact digests serve another purpose.

(f) **Regressions in prior nodes (114b0d41).**
- Lane: repair1 16, repair2 20, repair3 33, fu_repair1 10 and fu_repair2 25, all passed.
- fu1: 13 passed and 1 failed (known item 1).
- r1/r2: all passed (with skips).
- r3: 2 failures, both stated limits (expired live owner; substituted runner's isolation-coded exception).
- `test_git_names`: known item 2.
- New regressions: FU2-2 `[sharp_s]` and FU2-3 (they pass at f0a41637).

## 5. Unreproduced suspicions
- macOS (APFS/HFS+) treats NFC and NFD spellings as the same name, and `_windows_key` does not normalize Unicode, so a
  merge like FU2-1 is plausible there. Not testable on this machine.
- `g6_mission_create` on a dirty tree with exactly one open mission at HEAD:
  - it silently ignores `objective`, `module` and `function`, and returns that mission's status after a grant dialog;
  - an agent asking for a new mission gets a grant for the old one.

  The dialog does name the mission id.
- The EXECUTION_TERMS copy in the patch-grant dialog says G6 runs the repository's code "when a coding mission is created
  on this revision … and for every check after that", while this grant only authorizes learned-probe replay.
- `_patch_execution` skips only `done` and `cancelled` missions. Another finished status at the same HEAD could make the
  match ambiguous. Not traced.
- Not tested: whether `g6_mission_status` or `g6_mission_clarify` replies after a patch grant disclose the folder path or
  other missions.

## 6. Tests that were stopped
- None stopped by WinError 5, ACLs or isolation.
- FU2-1 skips by design on volumes without 8.3 names (here it ran).
- FU2-3 skips where the OS refuses the device name (here it ran).
- The `[door]` and grants tests skip at f0a41637 and 9ec28191 (no patch door).
