# Review 4 (last) of research-comp-fu3 (cd14cb8a..76ef01f7; new since review 3: be122d69..76ef01f7)

Rerun: `python tests/_review_rescompfu3r4/run_review.py REV [--suite S]`. It works like review 3's runner, and `--suite core/<file>.py` is also accepted. `regress.ps1 REV` runs every prior suite (it reads the interpreter from `G6_REVIEW_PYTHON`). `compare_runs.py` diffs the junit results.

## 1. Verdict

**ACCEPTED. The R3-1 correction holds for every mapped error class. One minor residual, R4-1, is inside the ruling and is a limit candidate, not must-close.**

My suite has 157 nodes:

| Revision | Pass | Fail |
|---|---|---|
| 76ef01f7 | 156 | 1 (R4-1) |
| be122d69 | 114 | 43 (the R3-1 classes in all three places, plus R4-1) |
| cd14cb8a | 14 | 143 |

## 2. Findings

**R4-1. The OS reports a vanished drive letter as winerror 3, so a dead run on removed media still counts as "removed by a peer" (minor; limit candidate under the 8350a88b ruling).**
- **Test:** `test_real_vanished_drive_is_not_peer_absence`.
- **Failure:** `dead run on a vanished drive counted removed by a peer: (0, 0)`.
- **Cause:** component.py:463-467 (`_is_absence` accepts winerror 3), reached from :480 (recheck) and :522 (unreadable after iterdir). Listing at :509 behaves the same way.
- **What the test does:** it takes the *real* OSError from `os.lstat` on an unused drive letter. The test reads the drive mask with GetLogicalDrives and creates nothing. On this machine that error is `FileNotFoundError`, errno 2, winerror 3, not winerror 15 (INVALID_DRIVE, R3-1's example). The test then supplies that error as the observation after a failed removal.
- **Effect:** after a removed USB stick, a detached VHD or a deleted SUBST, the run is counted neither removed nor pending, and doctor says "no abandoned research scratch".
- **Why it is narrow:** the volume has to vanish between the gate and the lstat. If the volume is already gone when doctor starts, the gate fails first. I probed this: `G6_HOME` on an absent drive gives doctor `fail`, "storage refused". Once the volume returns, the run is found again.
- **be122d69:** fails. **cd14cb8a:** not applicable (AttributeError: that revision has no `component.time`).
- **Suggested fix, if wanted:** a peer never removes the scratch folder, so winerror 3 on `folder/<run>` cannot be peer absence. Count winerror 3 as absence only while `run.anchor` still lstats.

## 3. Answers

**(a) Classifier.**
- This Python maps winerrors {2, 3, 15, 18, 53, 67, 161, 206} to ENOENT and {267} to ENOTDIR. The test `test_mapped_classes_are_what_the_classifier_assumes` pins that mapping.
- I ran each class, plus 13 non-absence errors, in all three places:
  - recheck after a failed removal;
  - lstat after iterdir, for each owner (dead, live, unknown);
  - listing, before and after the home exists.
- The errors were 5, 21 (NOT_READY), 23, 32 (sharing), 59, 64, 123 (INVALID_NAME), 303 (DELETE_PENDING), 1005, 1117, 1222, 1231 and 1920, plus errno-only errors.
- Only winerror None, 2 or 3 is read as absence. Everything else is pending, and doctor gives `warn` with "N unresolved", never `fail`.
- In this matrix (157 nodes in total), the only failure at head is R4-1.
- On true absence: no absent state stays pending forever. The real delete-pending and held-handle cases from review 3 still pass.
- On long paths: an entry over MAX_PATH could also return winerror 3. I could not reproduce that, because LongPathsEnabled is on here.

**(b) Unreadable after enumeration.**
- With all 23 error classes × 3 owners, no unreadable entry reaches `rmtree`, the `os.lstat` recheck or `sleep`.
- A dead owner with a non-absence error gives pending 1. Live and unknown owners add nothing, and the doctor verdict matches.
- A real junction named as a dead run, made unreadable: pending, never followed, and the outside file survives. Once readable, it is skipped, as before.
- A KeyboardInterrupt or SystemExit raised by `Path.lstat` escapes as itself, and the run survives.
- Ten unreadable plus ten failed-removal dead runs share one deadline: at most 11 rechecks per run and at most 1.0 s of waiting. Unreadable entries get no recheck.

**(c) Listing.**
- FileNotFoundError with winerror None, 2 or 3 is clean. Every other mapped or unmapped winerror is `warn`. So are NotADirectoryError, PermissionError, ValueError, RuntimeError and MemoryError. This holds both with and without an existing home, and none of them gives `fail`.
- A real missing scratch folder before the home exists gives `ok`.
- A real DACL on the test's own fixture that denies list-directory gives `warn` "1 unresolved". Both doors still return `qualified-draft`, and after the ACL is restored the run is swept.

**(d) Races.**
- A peer removing the run at each statement boundary (after iterdir, after lstat, after the owner check, inside rmtree) never produces pending.
- Four sweepers plus doctor over 80 dead runs and one real live-owned run: every dead run is removed, none is counted pending, nothing returns `fail`, and the live run and its files survive.
- The recheck matrix measured at most 1.0 s of waiting per sweep, with the attempt cap binding on the real clock.

**(e) Doctor and MCP.**
- A listing-pending result reads `warn` in both the structured and the text form. There is no `[FAIL]` and no "G6 is ready.", the text carries `G6_E_RESEARCH_CLEANUP_FAILED`, and no home path appears.
- Regressions: I ran 33 prior suites plus `core/test_doctor`, `core/test_mcp_invoke_envelope` and `core/test_invoke_parity` at both revisions. **No node fails at 76ef01f7 that passes at be122d69.**
  - fu3r3: 124/124 at head, against 121/3 at be122d69, so R3-1 is closed unrestated.
  - fu3_repair3c: 25/25.
  - mcp_invoke_envelope: 17/17.
- Failures common to both revisions are all already known: r1 3, r3 1, r4 1, fu1 8, fu2 1, fu3 1, fu4 1, test_research_component 2, fu_repair2 12, repair1 30, repair2 105, test_doctor 6.
  - The one exception is invoke_parity, which has 2 failures at both revisions; I did not diagnose them.
  - The large skip counts in some suites are identical at both revisions.

## 4. Unreproduced suspicions

- A path over MAX_PATH with long paths disabled could make an existing run return winerror 3, so it would be read as absence. Not reproducible here.
- A home on a OneDrive or cloud-files folder: if run directories carry a cloud reparse tag, the sweep skips them as reparse points, neither swept nor pending, and doctor reports clean. This predates the range and needs a cloud-files provider to prove.

## 5. Tests the sandbox stopped

None. The DACL and the junction were set on folders inside each test's own temp directory and were restored or removed there.
