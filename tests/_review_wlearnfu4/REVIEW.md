# Review wlearn-fu 4 (claude/050-wire-learn-fu, d6b7d5ac..0b6806f5)

Rerun: `python tests/_review_wlearnfu4/run_review.py REV [--suite=fu4|fu3|fu2|fu1|lane|r1|r2|r3] [--only=NAME]`. It runs from a snapshot of REV, one process per file, with fresh per-run homes and no host or model. The lane suite now includes `fu_repair3h`.

## 1. Verdict

**Not ready: 2 must-close findings.** FU4-1 is a lane regression (f7452597). FU4-2 was already present on every revision tested.

## 2. Findings

### FU4-1 (must-close, regression from f7452597): after a commit, an open older mission takes over every `g6_mission_create` for that folder
- Nodes: `cases/test_fu4_mission_create_after_commit.py::test_a_new_mission_can_be_created_after_a_commit_while_an_older_one_is_open[commit-outside-scope | commit-inside-scope]`
- Failure lines (0b6806f5):
  - outside-scope: `mission_id=None, code='G6_E_MISSION_OUT_OF_SCOPE', said='... The working tree changes files the frozen standard does not permit: README.md. Only calc.py may change ...'`. The working tree is clean: the change was committed.
  - inside-scope: `mission_id='<old id>'` (the same id as the old mission), and `person asked=['Folder: ...\nAllow G6 to run this repositor...']`. The new objective is dropped without a word. The person is asked to grant execution of the old mission's patch, and the old mission's status comes back.
- Cause:
  - `src/g6/mcp/mission.py:257-259`: any open mission whose `baseline_revision != HEAD` routes the call to `_patch_execution`.
  - `mission.py:321-327`: `create` then treats the folder path as that old mission's patch grant.
- Status on other revisions: d6b7d5ac fails both cases; e6e0d669 and 9ec28191 pass both (a new mission is created).
- Reach: MCP is the surface of record, and its six mission tools include no way to cancel a mission. So a mission left open, even one still at `eliciting`, blocks every new mission on that folder after any commit.

### FU4-2 (must-close; present at all four revisions): a test node spelled as a pytest option gets through the node gate and changes the runner's configuration
- Nodes: `cases/test_fu4_node_options.py::test_a_node_cannot_point_the_runner_at_tests_outside_the_copy` and `::test_a_node_cannot_make_the_runner_collect_only_a_file_the_patch_planted`
- Failure lines (0b6806f5):
  - outside: `the bench handed the runner the node '-otestpaths=/<drive-relative outside folder> q::z'; pytest reads it as an ini override and collects a test outside the copy: test_outside_fu4.py::test_outside_marker_fu4`
  - planted: `the bench accepted helper_fu4.py (not a test file by its gate) and the node '-opython_files=helper_fu4.py q::z'; pytest then collects the patch's planted test in place of the repository's: helper_fu4.py::test_planted_fu4  1 test collected`
- How it gets through:
  - The patch creates the file the existence check looks for, `-otestpaths=/.../x q`. Every part is lexically clean.
  - `testpaths` values are globbed, so a `tests` folder can be spelled `[t]ests`.
- Cause:
  - `src/g6/workforce/bench.py:466`: `_tests` checks only the text before `::` with `_inside`, and never refuses a leading `-`.
  - `src/g6/workforce/truth.py:344`: the runner checks only that the file exists.
  - `truth.py:363-365` and `:228`: the node is the first argument to `pytest.main`, with no `--` before it. The later `-c <empty>` does not undo `-o`.
- Status on other revisions: d6b7d5ac, e6e0d669 and 9ec28191 fail both nodes.
- Reach: the `workforce.run_tests` door (`calls._registry_invoke` -> `bench.run`).
  - This breaks the same guarantees as FU3-1, which was ruled must-close: a node stays inside the copy, and a patch may not configure the runner or plant a test.
  - The planted variant needs no outside read, so confinement does not stop it, and `run_isolated` would report the node as passed.
  - The evidence comes from pytest's own collect-only run on the exact argv `truth.run_isolated` builds. The real runner could not be used here, because no AppContainer backend is available.

## 3. Answers

**(a) Spelling gate.**
- Refused lexically, before any write or run:
  - mixed or backslash separators, `\\?\` and `\\.\` prefixes, NT `/??/` paths;
  - alternate data streams (`:`), trailing dots or spaces in any component, `./`, `//` and a trailing `/`;
  - case variants of `tests/` and `conftest.py`, and runner configuration files (by `.lower()`).
- NTFS on this volume does not merge `ı` with `i` or `ſ`/`K` with `s`/`k`, so Unicode lookalikes do not alias an ASCII name.
- 8.3 short names (enabled on this volume) are not lexical.
  - A short-name alias of an existing test file is written into the scratch copy, then refused by `_tests_altered` before anything runs.
  - `conftest.py`, `pytest.ini`, `tox.ini` and `setup.cfg` are valid 8.3 names already, so they have no separate alias.
  - `PYPROJ~1.TOM` can overwrite the copy's `pyproject.toml`, but the runner never reads it (`-c`).
- The one gap I found is FU4-2.

**(b) File-identity scope code.**
- A failure to establish identity always gives `G6_E_INPUT_VALIDATION` and never passes the candidate. This covers an OSError or ValueError, a missing scope file, and a frozen contract with no bound source.
- A scope file is always the frozen module, which exists at freeze.
- Snapshots are `copytree` copies, so they hold no hard links.
- A file replaced between check and use changes only which code is given. The check runs on code selection only; authorization stays exact-name.

**(c) Device stems and `__pycache__`.**
- Device stems, including superscript digits, `CONIN$`, `COM0` and trailing-dot forms, are refused before `mkdtemp`, the probe, `_ReplaySource.open` and consent. 3h passes 31/31.
- Copies exclude `__pycache__` in any case (fnmatch is case-insensitive on Windows), and a committed one is refused when the source is a git repository.
- The case-insensitive `_IGNORED_PART` only adds case variants to what `mission._changed` and `coding_certificate._sources` leave out, and git cannot track `.GIT` on Windows. I found no include or exclude that changes a grant.

**(d)** Reproduced: FU4-1.

**(e) Regressions at 0b6806f5.**
- Lane: repair1 17, repair2 20, repair3 33, fu_repair1 10, fu_repair2 25, fu_repair3 19 (3 skipped), 3c 24, 3f 32, 3g 13, 3h 31. All passed.
- fu3: 9 passed. fu2: 17 passed. fu1: 14 passed. r1 and r2: passed (with skips).
- r3: only the two stated limits fail (attempts, recovery). The `test_replay.py` close-digest node that was red in review 3 now passes.

## 4. Unreproduced suspicions

- `_refuse_device_path` now applies on every platform, including to snapshot files and `_ReplaySource.open`, which checks every part of the absolute path. On Linux or macOS, a repository holding `aux/`, `con.py` or `nul.c` may never get an execution grant, though it starts normally. This Windows 11 build also creates `aux.py`, `con.txt` and `com1.py` as ordinary files. Only a POSIX run can test this.
- On SMB or FAT volumes where `st_ino` is 0 or unstable, every existing outside name could get the alias code. It would still be refused.
- A node spelled as an option may also reach `run_tests_in_place` (`repo_tests.run`). That path is outside this diff and I did not test it.

## 5. Stopped tests

- None of mine were stopped.
- Earlier reviewers' skips:
  - r1: 1, AppContainer cannot read the snapshot's `src`.
  - r2: 2, a symlink needing WinError 1314 privilege and no AppContainer.
  - r3 `test_replay`: 2, the same causes.
  - fu_repair3: 3, POSIX-only.
