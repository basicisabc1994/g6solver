# G6 for Claude Code

Beta. Individual capabilities have been tested; general application-level improvements have not yet been established.

Coding agents say a task is finished when the code handles the example they were given. This plugin tests that claim. When
Claude Code finishes a Python task, the Stop hook runs G6's model-free patch review of the change and shows you its report.
With the reviewer loop turned on, Codex reads the patch and must show a failure, not just name one. G6 sends what it shows
back to the agent, has the repair read again until a review reproduces nothing or the stop rule fires, and then tells you
what was found, what was fixed and what stayed open.

## Install

G6 must be installed for the `python` that Claude Code finds on its `PATH`. Start Claude Code with G6's virtual
environment active. If `python` cannot import G6, the hooks fail with a notice and your turn ends as usual.

```
/plugin marketplace add basicisabc1994/g6solver
/plugin install g6@g6solver
```

The plugin registers G6's MCP server, which refuses sensitive operations until you allow them: installing the plugin allows
nothing. The completion loop needs no such allowance. To let the agent call `g6_review_patch` itself, start Claude Code with
this in its environment:

```
G6_MCP_SENSITIVE=patch_review.review
```

Or run `g6 setup --client claude --allow patch_review.review`, which registers G6 with that allowance; a plain
`g6 setup --client claude` (or `--client codex`) now allows `patch_review.review` by default.
Review runs the repository's tests, confined. `--refuse-patch-review` declines that default allowance;
explicit `--allow` choices still apply. No other sensitive operation is allowed by default. An earlier registration
keeps its allowances until you remove it and register G6 anew. `g6 doctor` reports whether review is allowed in its own G6 process;
each client registration has its own environment. You then have two G6
servers, and only that one allows the review. To keep one, use `/plugin` to disable this plugin's server, or `claude mcp
remove --scope user g6` to remove the other.

## What runs by default

With no line in your key file, when the agent stops and Python files have changed against the base commit, the Stop hook
runs G6's model-free patch review of the change, with your task's text as its one requirement. It asks no model and spends
no sign-in. It runs the repository's own tests that touch the changed modules, inside an operating-system boundary with no
network, and a test that fails on the patch counts only if it passed at the base commit. It also compares the changed test,
test-runner and continuous-integration files with the base commit. So it can find a test of a changed module that the patch
breaks, a weakened test or a changed test runner, and an import that the repository's own import-linter contract forbids. It
cannot find a defect that no existing test exercises, and it cannot tell whether the change does what you asked: no check
states the task, so its outcome is at most `insufficient_evidence`. A test file counts as touching a changed module when it
names the module, so a file that only mentions it is run too. The report says how many seconds the review took and how to
turn the reviewer loop on. It goes to you only: nothing goes back to the agent, and your turn ends as usual. A stop with the
same patch as the last review runs no second review.

## Turn on the reviewer loop

The reviewer loop is the opt-in extra. Its reviewer is Codex, on your Codex sign-in, so it does nothing until you approve
that. Add this line to your key file, `~/.g6/.env`:

```
G6_LOOP_CRITIC=codex
```

Lines set only in an agent's environment do not count: an agent's environment is not your approval.

With that line, the review-until-clean loop runs, and the model-free review sits below its report. With no such line, and
`G6_LLM_PROVIDER=claude_code`, the scouts' loop below runs instead. With neither, only the model-free review runs, its
report says which line to add, and the loop's ending is `untested`, as no reviewer loop ran.

## What happens

With the reviewer loop on:

1. What you ask before G6 first tests the work is the task, and the commit you are on at your first prompt is the base.
   Uncommitted work you had then counts as part of the change.
2. When the agent finishes and Python files have changed, Codex reads the task, the patch and the files it touches, as they
   were at the base. When the agent is Claude Code's Claude, that is a reviewer from another model family; an agent that is
   itself Codex gets no reviewer from another family. It sees none of the agent's reasoning. It must state a rule, its
   reasons and a test, and it may find nothing.
3. G6 runs the reviewer's test on the patch and at the parent, the base commit's code, inside an operating-system boundary,
   with no network. A reviewer's test counts as a defect only when it fails both before and after the patch: at the parent
   and on the patch. A test that fails only on the patch, or whose run at the parent gave no usable result, is shown in the
   report as a note, with the case and the reason, and is never sent back as a defect. A test that will not run on the patch
   goes back to the reviewer once, with the error. If it still will not run, the loop ends with no clean review: a defect
   was claimed and could not be reproduced.
4. If a case fails at the parent and on the patch, the rule, the reasons and the test go back to the agent in the same
   session. The agent may reject the finding: the reviewer can be wrong. A fresh review then reads the new patch, at most three repairs and so four reviews.
   Each review's test stays and keeps running, to catch a repair that undoes it. If the agent changes nothing and its reply
   asks anything, by a question mark anywhere in it, that rejects nothing: the turn ends so you can answer, and the loop goes
   on when the agent next stops. A reply that asks with no question mark reads as a rejection, with its words in the report.
5. The loop ends when a review reproduces nothing, when the agent leaves the code as it was, when the repairs run out, or when
   a review fails or cannot be read. That last one is reported as no clean review, and never counts as clean. Neither does a
   review of a patch that changed after it was read.
6. The turn ends and you see the report, which is also saved beside the session's state.

If no hook saw your prompt, the task is read from the session's transcript and the base is the commit you are on then.

A new prompt after a loop has ended arms a new one, on the commit you are on at that prompt. If that is the same commit, the
earlier task stays in it, as the patch still holds that work, and a patch a loop has already come to a result on is not read
again, so a "thanks" spends nothing. On a new commit it is read again, even if the diff is the same, as its parent is not.
After a review that failed the next stop tries again. If a turn ends with nothing to test and the commit then moves, your
next prompt starts on the new commit. Wherever nothing ran, you get one line saying what did not run and why.

When a G6 tool refuses a call and its reply's `repair` block says the agent can fix the call itself, a hook gives the
agent one line saying so, once per refusal code in a session. A refusal only you can resolve gets no line: the reply
tells the agent to ask you. Set `G6_HINTS=off` in Claude Code's environment to turn the line off.

## What the report says, and what it does not

The report opens with a short card: what was checked, the reproduced findings, the repairs G6 observed, what was not
checked, and what needs you. Each number on it comes from an event in G6's local workflow record for this task, and the card
names those events. With the record off, or nothing recorded for the task, the card says so and gives no numbers.

Then the report says how the run ended, in one word: `clean`, when no reviewer's case fails at the parent and on the
patch; `fixed`, when each such case now passes and a fresh review found no new one; `contested`, when such a case fails and
the agent left the code as it was; `open`, when such a case has not been shown to pass; `untested`, when no reviewer loop
came to a result on this patch, as when only the model-free review ran: its own outcome is in its report. A tool's reply
gives the same word as `ending`.

Then come the reproduced findings: what was found, what was fixed, and what stayed open, and then the notes: each
reviewer's case that failed only on the patch, or whose parent run gave no usable result, with why. A finding is fixed only
when the case that failed has passed: a skip or a rename fixes nothing. It is open when the repairs ran out with its test
still failing, or when the agent rejected it, with the agent's reason if it gave one. On the training bugs, under the
earlier rule (a failure on the patch alone), an open finding did not always mean a wrong patch, so read it as a question for
you.

A review that reproduces nothing is not evidence the work is right, only that this reviewer found no failure it could show. A
model wrote the tests, so none of them passes a requirement, and they are never given to the patch review as evidence.

Merging stays your decision.

## What has been measured

Before optional fan-out, both agents can read `g6_allowances`. The prompt hook adds one line only when cached advice
changes; it never refreshes a provider. Advice blocks nothing and implies no provider switch or source disclosure grant.
Claude Code support is not established until a real sanitised capture is checked. The optional status-line wrapper is
installed only by the person after [previewing its settings and rollback](../../docs/allowances.md).

This loop is the worked examples' arm K, and it has been measured on seven training bugs only. It has no measurement on a bug
kept out of training. It also differs from what was measured:

- The parent rule: a reviewer's case is a defect only when it fails at the parent and on the patch. The measured runner sent
  back a test that failed on the patch, whatever it did at the parent.
- The reviewer here receives a text pack with no tools: the task, the patch, and the files the patch touches as they were at
  the base, up to 120,000 characters. Only those files may be cut: a task and patch too long to send whole get no review, and
  so no clean review. The measured reviewer read a folder holding the whole repository.
- The Stop hook replays the rounds: each hook is a new process that reads what is done from a file, where the measured runner
  held the session itself. A review repeats if a hook is cut short.
- G6 runs each review's test alone, so one that will not run hides no other. The measured runner ran them together.
- A test that will not run goes back to its reviewer once, and a defect no test could show ends with no clean review. The
  measured runner said nothing of such a test, and counted that review as clean.
- Earlier reviewers' tests run even when the latest review wrote none, and a failing one goes back in its own reviewer's words.
  The measured runner ran them only with a new test, and sent the latest reviewer's words.
- The agent has this plugin and G6's server. The measured agent was plain Claude Code. A patch review of the task's text sits
  below the report, and the loop has a two-hour limit.

## Which G6 step fits

The plugin also ships G6's `using-g6` skill, the same text `g6 skills install` copies, which says which G6 step fits each
point of a coding task. G6's server tells a connected agent the same in a few lines when it connects. When a task starts,
the prompt hook adds a hint of at most 60 words: the G6 calls that share the most words with the task, and when to call
G6. It never repeats your prompt, and `G6_HINTS=off` in your key file, `~/.g6/.env`, turns it off.

## From another client

Codex users can run `g6 setup --client codex` to see and choose the prompt and Stop hook commands. These call the same
completion functions as this plugin. Codex skips untrusted hooks without any message, including under `codex exec`.
Review and trust their exact definitions in `/hooks`; installation does not trust them. `g6 doctor` reports installation, without claiming trust.
To remove G6's hook edit, run `g6 setup --remove-codex-hooks`: while the file matches G6's write it offers to restore
the earlier bytes; once the file has changed it offers to remove only the entries that are exactly G6's, and leaves
every other byte. No Codex plugin manifest is shipped because its schema was not supplied.

The adapter follows the supplied live checks on codex-cli 0.165.0 and OpenAI's hooks documentation. Hooks are stable,
enabled and run under `codex exec`. Prompt context uses `hookSpecificOutput` with `hookEventName: UserPromptSubmit`
and `additionalContext`; a top-level `additionalContext` is accepted but ignored. A repair block continues the turn
with its reason as a new prompt; the next Stop carries `stop_hook_active: true`. A passing Stop returns `systemMessage`.
Under `codex exec`, that message is shown to neither the person nor the model. When a review saved one, it names the
saved `report.md` beside the run's state so the person can read it where the client shows `systemMessage`.
Whether interactive Codex shows `systemMessage`, and what a
non-interactive run does with MCP elicitation, remain unknown. An unavailable dialog grants no sharing.

Codex accepts only `description` and `hooks` at the top of `hooks.json`. Any other key makes Codex reject the whole
file; setup refuses it untouched and names the key. Doctor reads only that file's bytes in the Codex home, reports
installation or an unreadable/malformed/rejected file, and never infers trust.
The check is a warning only when G6's state folder holds its receipt for the hook file or its record of a
`g6 setup --client codex`; otherwise it is information. After `g6 setup --remove-codex-hooks` on a computer set up
for Codex, doctor warns that the hooks are not installed.

Limits. A Stop that G6 refuses before any review (no operating-system boundary, or no task) records `loop_ended`
with `hook_present` 0 and no `turn_unchecked`, for both clients, so a count of unchecked turns misses these turns.
Codex's Stop event names the model, and G6 does not record it: a Codex run records no agent model. A Codex Stop with
no prompt hook before it tests nothing, as G6 reads no Codex transcript to find the task. `g6 doctor` run in a
terminal says whether patch review is allowed in its own process only; each client registration keeps its own
allowance, which doctor does not read. `--refuse-patch-review` is not remembered: a later plain setup allows the
review again and says so when setup registers G6 anew; an entry Codex already holds keeps its allowances until you remove it.
`G6_E_CODEX_HOOK_OUTPUT_UNSUPPORTED` is not reached by G6's own hook results; it guards
against a result shape the adapter cannot express.

A project's `.codex/hooks.json` loads only in a trusted project; the user-level file loads everywhere.
G6 never passes or recommends a per-run trust bypass.

An agent without a trusted hook can run the same loop one step at a time
with `g6_review_until_clean`, which needs the same `patch_review.review` allowance as `g6_review_patch`. With no loop turned
on in your key file it runs the same model-free review as the Stop hook. Its reviewer is Codex too, so it is from another
model family only when the agent calling it is not Codex. It takes the
repository, the task, a session name and the base commit, and returns a job to poll with `metaharness_job`. The result says
continue, with the text for the agent, or stop, with the report. The first call fixes the session's repository, task and
base, and a call for another repository or task is refused. A session takes one step at a time: a call that finds another
running does nothing, and says wait. Over this tool only a stated reason rejects a finding, so a client that repeats a call
gets the same finding back, and nothing is spent. A reason that asks anything rejects nothing, and also says wait.

## The scouts' loop

`G6_LOOP_MODE=scouts` in your key file keeps the older loop, even with a critic set. So does having no critic and this line,
which approves your Claude Code subscription:

```
G6_LLM_PROVIDER=claude_code
```

Three scouts read the task and a scratch copy of the base. None can see the change, and none has a shell. Each writes tests of
the behaviour the task requires, and G6 runs those tests on that copy, inside an operating-system boundary, with no network. A
set of tests that exercised nothing is left out. G6 then runs the sets on the agent's code. Failures go back to it in the same
session, at most three times, the first time with G6's method and one scout's work. The other two sets stay hidden from it. The
loop ends sooner if nothing fails, or if the agent leaves the code as it was.

By default the scouts wait until the agent stops, and run only if the session changed Python. Nothing holds your prompt, and
a session that changes no Python spends nothing. This is a different, cheaper loop from the one the worked examples measured:
the agent makes its first attempt without the scouts' work, so no measurement of ours applies to it.

`G6_LOOP_SCOUTS=before_fix` in your key file runs the scouts before the agent starts. Of the scouts' two timings, this is the
configuration with measurements behind it, and its cost is plain: it holds the agent's first turn for as long as the scouts
take, at most 40 minutes, and it spends at each session's first prompt, whatever the prompt asks, in any repository that holds
Python. Only that prompt reaches the scouts. If they cannot run first (no boundary, no approval, their time ran out), the agent
starts anyway, the scouts still to run work on a copy of the base when it stops, and the report says what did not happen.

```
G6_LOOP_SCOUTS=before_fix
```

The report says which ran: when the scouts did not run first, it says so under "Not the loop the worked examples measured".

"No counterexample found in N probes" means those probes did not refute the patch. It does not show the patch is right. A
model wrote the probes, so none of them passes a requirement, and they are never given to the review as evidence.

Even with `G6_LOOP_SCOUTS=before_fix` this loop differs from the worked examples' arm L9 in two ways: G6 runs the scouts' tests
for them, as they have no shell, and the reviewer reads the patch and the changed files as text, with no tools.

## Limits

The hooks are a convenience, not a security boundary. Anything the agent can run with your account can turn them off,
change G6's state, or read G6's files.

Hidden probes live outside the repository, in G6's state folder, and the agent is never told where. That protects them from
the agent reading them by accident or habit, not against code running as the same user. The reviewers' tests live there too,
and one that fails at the parent and on the patch goes back to the agent.

Without an operating-system boundary, G6 runs no test at the stop, the model-free review's included, asks no model, and says
so. `g6 doctor` says what your computer needs.

The loop tests Python changes only.
