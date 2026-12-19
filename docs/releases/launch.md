# G6 0.5.0: the third beta

Beta. Individual capabilities have been tested; general application-level improvements have not yet been established.

This version is not yet tagged or published: no tag, nothing on PyPI. The full release notes are
[v0.5.0.md](v0.5.0.md); the notes for 0.4.0 are [v0.4.0.md](v0.4.0.md), and those for 0.3.0 are
[v0.3.0.md](v0.3.0.md).

## What ships

Everything 0.3.0 shipped still ships. 0.5.0 connects more checks to your review. At Stop, G6 runs repository tests,
can propose checks through your sign-in, and can ask an investigator and reviewer from the other model family after
your repository review grant. It can reuse earlier check results and return a reproduced defect to your agent for
repair. The MCP server has 72 tools, including `g6_learning_history` and the new `g6_record`. Merging stays your decision.

Several of these are on by default. [v0.5.0.md](v0.5.0.md) lists each default, what it does and the setting that
turns it off.

## What does not ship

- **V9 and V10**, the studies of patch review: both are registered, and neither has run. Nothing here says how often
  patch review finds a defect, or whether it shortens a person's work.
- **The continuous integration check** that would run patch review on a pull request.
- **Not wired, on purpose:** `signal_admission` (no frozen expected configuration is supplied), the investigator's
  authority classes (the list is empty, so its probes remain questions), and an implicit model caller for selection
  by meaning.
- **Evidence certificate issuance:** the structural checker ships; receipt minting, independent replay and
  patch-review integration remain future work. [v0.5.0.md](v0.5.0.md) describes the checker and its scope.

## Not yet measured

These parts ship switched on, and their measurement has not run. A passing test establishes only the behaviour it
covers; none of these is claimed to improve outcomes: the checks proposed through your sign-in, the other-family
investigator and reviewer at Stop, learning from recorded outcomes, the self-improvement loop, allowance pacing
against real provider windows, consent in a real client's dialog across Claude Code and Codex, the `using-g6` routing,
the Context Engine's retrieval quality, the workflow record's suggestions, and behaviour questions with real people.

## Limits

[KNOWN_LIMITS.md](KNOWN_LIMITS.md) lists the current limits; [v0.4.0-known-limits.md](v0.4.0-known-limits.md) retains
the earlier additions.
Start with these:

- Patch review and the completion loop run Python repositories with pytest only.
- A missing git or refused git initialization that G6's control reproduces inside the same confinement ends as
  missing environment evidence; this does not establish the patch's behavior.
- The other-family investigator cannot browse your repository. With no admitted probe class, it cannot block Stop.
- A reviewer's own rule and reason text bypasses the shared secret masker. A secret it quotes can appear in the
  report or in feedback to your agent.

These still hold from 0.3.0:

- **Isolation depends on the platform.** Linux confines the code G6 runs with bubblewrap (install the `bubblewrap`
  package); Windows with an AppContainer, after the one-time access grant `g6 doctor` prints. Patch review needs an
  operating-system boundary (Linux with bubblewrap, Windows after the one-time access grant): allowing unconfined
  runs does not make it run, and on macOS it refuses. macOS has no boundary G6 can use; elsewhere in the library, G6
  refuses to run untrusted code there unless the person allows it once with `g6 setup`, and code allowed that way
  runs with the person's own rights.
- **The patch runs where its tests run.** The patch's own code runs in pytest's own process, in the repository's own
  environment (its `.venv`, which the agent can change): a patch written to defeat the checks can make them report a
  pass, and G6 does not catch that.
- **G6's own environment.** Install G6 into an environment of its own made with `python -m venv --copies`, then
  `pip install ".[all]"` into it, then `g6 setup`: on Linux, G6 cannot yet tell its own Python from a project
  environment linked to the same one, and refuses to review then (`G6_E_REPO_PYTHON_INVALID`, before anything
  runs).
- **Python first.** Patch review runs pytest on Python repositories only.
- **Files git ignores.** G6 does not compare files git ignores, so an untracked, git-ignored file the tests could load
  puts test integrity in doubt. The reply names each such file once; if they belong to the project, commit them before
  the change under review, otherwise remove them or move them out of the repository, then review again.
- **What an outcome means.** Supported within scope means every stated requirement passed its stated checks; it is
  not proof that the patch does everything the task needs. The comparison for weakened tests is static and cannot
  show that the tests are as strong as before.
- **A trusted host.** Local settings assume one: an agent with the account's unrestricted shell can change them.
