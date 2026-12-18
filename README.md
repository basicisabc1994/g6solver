# G6

Now your AI agents can check their own work with checks from outside the agent. G6 is an open-source
failure-engineering framework for Claude Code and Codex. Before your agent says a Python change is done, G6 runs
your tests on it inside an operating-system boundary and, if you allow it, asks a reviewer from the other model
family to reproduce what it suspects. A defect counts only when it reproduces as a failing test, and it goes back to
your agent to fix. Completion rests on that evidence, not on the agent's own report.

G6 improves itself under the same rule. It proposes changes to its own harness, tests each one against the current
version on held-out tasks, keeps a change only when it clearly wins, and changes nothing until you approve. Whether
such changes improve results in general is not yet established; measure them on your own work. Underneath is a
library of components for reasoning, evidence, checks and action control that you can combine into your own
applications.

**Beta. Individual capabilities have been tested; general application-level improvements have not yet been established.**

Before your agent (Claude Code or Codex) says a Python change is done, it calls `g6_review_patch`. G6 runs the
stated tests inside an operating-system boundary, looks for weakened tests and reports what ran and what remains
unknown. Your agent repairs what G6 reproduces and reviews again. Merging stays your decision.

With an installed sign-in, a review with no `search` setting also asks a model to propose checks. These never pass
a requirement. `search: {"propose": false}` turns the proposer off for that call. At Stop, G6 requests test adequacy,
tries retained checks and runs model-free repository-literal probes. After your repository review grant, it can
also run a tool-less investigator and critic from the other model family. Its report distinguishes reproductions,
questions and static leads. No investigator probe class is admitted to block in 0.4.0.

Results of G6's checks and work tools returned over G6's MCP server carry one of three labels, and G6 never upgrades a label it did not earn.
These replies carry `completion_state`; discovery replies such as `g6_components` and `g6_find` do not.

| Label | Meaning |
|---|---|
| `verified` | A registered check was independently reproduced for the stated artifact and claim scope; not complete correctness. |
| `qualified-draft` | Usable, but something is unproven, and the result says what. |
| `blocked-escalated` | Not safe to rely on; the result says what is needed. |

## What the checks establish

- **The rule for labels.** `verified` should need independent evidence: a check the producer did not write, frozen
  before the work, that G6 has seen fail a planted wrong answer. A check you or your agent wrote is not independent,
  so its result is `qualified-draft` at best, and a combined result takes the weakest label. At every door (the MCP
  server, `g6 invoke`, `g6.invoke` in Python, an agent's tool calls, a navigator plan's steps, a pipeline of steps, a
  bundle and the harness) a `verified` stands only when G6's own code re-runs a check there, against what you gave
  it, and reproduces it; any other is held at `qualified-draft`, a re-check that finds a mismatch blocks, and the
  reply says what was claimed. No component you can reach through those doors has such a re-check yet, so nothing that comes
  through them is `verified` today; the one path that can be is G6's file-integrity check (`g6.integrity`) called
  from Python with your own pin. `get_registry().invoke` is the raw library call beneath the doors: it returns a
  component's own answer, unchecked. In replies from the MCP server and Python's `g6.invoke`, `ok` is false whenever
  the state is `blocked-escalated`; a blocked result keeps its answer in `result`. The command line prints the result alone
  and exits with code 1 for a blocked reply. G6 re-checks artifacts with its own
  code; it does not defend against malicious code in its own process.
- **Checks are hashed first.** In the harness, each check's source text is hashed before the work runs, so editing a
  check afterwards is caught. The hash covers the source only, not values the check reads from outside it, and the
  check runs in the same process as the work: it catches mistakes, not code written to defeat it.
- **Results are published, misses included,** on the [Research](site/docs/research.md) page, as a worked example.
- **Local-first and open.** No telemetry and no server of ours. Tool-less completions use your calling host by default;
  cloud sharing follows the current-request own-provider exemption or your grant ([consent](#use-it)).
- **Small parts.** 40 components in the core harness, each usable on its own, extensions that join the library one at
  a time, and 11 bundles that package them for one problem each (intended as worked examples/illustrations not capabilities).

Grounding over `g6_invoke` reports advisory passage readings beside the lexical result as
`result.check.model_reading` (or one per entry in `result.checks`). The model must copy a whole source sentence;
G6 checks its offsets and reruns the lexical check on that quote. A reading never changes status or the gate.
Google's LangExtract adapter is optional: `pip install ".[langextract]"`, separate from `all`. Without it,
G6 reports `optional_library="not_installed"` and can use the registry's `ctx_langextract` backend through the
existing caller and consent rules. An installed library that fails to import or extract is reported without a
fallback send. `G6_GROUNDING_ENGINE=lexical` turns reading off; `engine_guidance` explains lexical limits when
reading is unavailable. A host must supply the reading caller through `g6.core.semantic.request(llm=caller)`;
ordinary MCP calls stay lexical even with a configured default model. Raw registry calls retain the lexical block.
Python callers can explicitly import
`GroundingBlock` and `GroundingInput` from `g6.grounding.advisory`.

## How the checks and limits work

The [essays](https://g6solver.com/essays/) describe the design. What a check establishes depends on its inputs and
scope. You still need to measure whether the application helps with your task.

- **Separate checking.** Patch review runs tests instead of relying on the agent's account. A useful check must
  state the property you care about; an incorrect check can support an incorrect answer. A model-written check
  stays a proposal until G6's authority rules admit it.
- **Changes to the harness.** `metaharness_propose` and `metaharness_evaluate` propose and test a change;
  `metaharness_approve` asks you, and `metaharness_rollback` can withdraw it. The loop cannot edit its gates,
  judges, held-out data or frozen files. A regression outside those tests can still get through.
- **Learning.** G6 retains checks, profiles and library entries outside a model's weights. You can inspect or
  withdraw learned checking methods. At Stop, G6 can reuse receipt-backed checks; `g6_learning_history` lists
  the local history and asks you in the client's dialog before forgetting it. Execution receipts remain.
- **Solvers.** `g6_invoke` exposes formal methods, optimisation and model checking. The answer depends on your
  formal statement matching the problem. Some operations need your explicit allowance; a solver answer does
  not check the model's own reasoning about how to use it.
- **Runtime limits.** Sensitive operations need permission, untrusted code needs the operating-system boundary,
  and model sends need the calling-client basis or your grant. `g6 doctor` reports whether the boundary is
  available. Code in G6's own process and programs running as your user remain outside that separation.

### Why this needs an architecture: metacognition, not a bigger model

Metacognition is a monitoring process paired with a control process. Monitoring judges how well the work is going,
and control acts on that judgement (Nelson & Narens, 1990; Flavell, 1979). Accurate self-assessment is the
monitoring half. Preventing overclaims is control acting on what the monitor reports. How good a system's
metacognition is depends on how reliably it judges its own performance (Fleming & Lau, 2014).

A language model is a stochastic generator, and it cannot supply reliable monitoring of itself:
- Models carry some knowledge of what they know, calibrated on average on suitably formatted questions (Kadavath et
  al., 2022), but not reliably for any given answer.
- Without outside feedback, they generally cannot correct their own reasoning, and sometimes get worse (Huang et
  al., 2024).
- When a model critiques its own answers, performance drops; a sound external checker helps (Stechly et al., 2024).
- Their written reasoning can leave out what actually drove the answer (Turpin et al., 2023).
- Under a formal definition, hallucination cannot be fully removed (Xu et al., 2024). Training and evaluation that
  reward guessing over admitting uncertainty encourage it (Kalai et al., 2025).

An LLM alone does not establish the accuracy of its self-assessment. The monitor and the control
have to sit outside the generator. That is G6's architecture:
- **Monitoring:** checks the producer did not write, run inside an operating-system boundary, with a record of what
  was observed. It never relies on the model's account of its own work.
- **Control:** labels G6 never upgrades on its own, held-out gates, and stopping to escalate to a person.

The model still does the reasoning. G6 makes what it claims answerable to evidence.

References:
- Flavell, J. H. (1979). Metacognition and cognitive monitoring: A new area of cognitive-developmental inquiry.
  *American Psychologist*, 34(10), 906–911.
- Nelson, T. O., & Narens, L. (1990). Metamemory: A theoretical framework and new findings. *Psychology of Learning
  and Motivation*, 26, 125–173.
- Fleming, S. M., & Lau, H. C. (2014). How to measure metacognition. *Frontiers in Human Neuroscience*, 8, 443.
- Kadavath, S., et al. (2022). Language models (mostly) know what they know. arXiv:2207.05221.
- Huang, J., Chen, X., Mishra, S., Zheng, H. S., Yu, A. W., Song, X., & Zhou, D. (2024). Large language models cannot
  self-correct reasoning yet. *ICLR 2024*. arXiv:2310.01798.
- Stechly, K., Valmeekam, K., & Kambhampati, S. (2024). On the limits of large language models critiquing their own
  answers on reasoning and planning tasks (title paraphrased). arXiv:2402.08115.
- Turpin, M., Michael, J., Perez, E., & Bowman, S. R. (2023). Language models don't always say what they think:
  Unfaithful explanations in chain-of-thought prompting. *NeurIPS 2023*. arXiv:2305.04388.
- Xu, Z., Jain, S., & Kankanhalli, M. (2024). Hallucination is inevitable: An innate limitation of large language
  models. arXiv:2401.11817.
- Kalai, A. T., Nachum, O., Vempala, S. S., & Zhang, E. (2025). Why language models hallucinate. arXiv:2509.04664.

### How an agent uses G6, and the agentic override

Two different things are easy to confuse here.

- **Your agent drives G6.** This is how G6 is used. Over MCP, your agent:
  - calls G6's tools (71 after `g6 setup`);
  - builds each next call from G6's own replies: the server's instructions, the call templates `g6_select` returns,
    and the `repair` step a refusal carries;
  - stops and tells you whenever a reply says only you can decide.

  The model reasoning is your agent's. G6 supplies the checks, the limits and the record around it.
  `tests/e2e/test_fresh_journey.py` runs a whole first session this way, from a client that has granted nothing.
- **The agentic override lets a model fill in part of G6's own computation.** It does this only where a component
  declares a part as replaceable. `g6_agentic_run`:
  1. runs the original operation first;
  2. when the operation refuses at a limit it declares, or fails in its own code, lets a model propose that one part,
     in a confined run;
  3. requires the proposal to pass the operation's own validator and checker.

  The answer is `qualified-draft` at best, is shown beside the original, and never counts as evidence. `g6_select`
  routes the agent there after such a refusal. Today one part opts in: synthesis's float-grid hole.

**Why the override is narrow.** G6 keeps the checker apart from what produced the
work. A model filling in part of a component sits inside that component. So:
- only a pure-computation part with its own validator may opt in;
- trust doors, permissions and the protected set can never be overridden;
- the original answer is kept beside the substitute, so a person can see what changed.

A wider override would trade away the separation the checks depend on. G6 widens it part by part, only where a
validator can still judge the result.

If your client lists only a few G6 tools, its registration predates this version: run `g6 setup` again from this
checkout (remove the old `g6` entry first) and restart the client.

**What decides how much G6 helps you.** The checks above shape how G6 is built; they do not set how much it helps
in your application. That depends heavily on what you give it: the quality of your data, of your requirements and
of the tests that state them. It also depends on the guidance a person gives: which checks matter, where the limits
sit, and what to approve. With weak tests or vague requirements, G6 checks the wrong thing correctly. Measure G6 on
your own work. G6's own studies, misses included, are on the [Research](site/docs/research.md) page.

### How G6 adapts itself: antifragility and second-order learning

G6's design principle is that a stressor becomes a governed adaptation, never a weaker gate. A stressor here is a
failure, a refusal, a false alarm or a defect a review reproduces.

**G6 diagnoses its own failures and finds what would have to change.**
- Every failure is reported with a stable `G6_E_*` code and a repair step. `g6_select` turns a refusal into the next
  valid call.
- Repeated failures are diagnosed into a cause and its remedies (`metaharness_diagnose`, `g6.metaharness.recovery`).
- What limits improvement is found by bottleneck analysis built on Eliyahu Goldratt's Theory of Constraints
  (`g6.self_maintenance.constraints`). The work is treated as a serial process, each stage is measured from
  independent observations rather than a model's estimate, and the five focusing steps are applied:
  1. identify the constraint;
  2. exploit it;
  3. subordinate everything else to it;
  4. elevate it;
  5. repeat, because the bottleneck moves.

  Safety and authorization are hard conditions, never traded for a score. Because the bottleneck shifts, one passing
  trial never establishes lasting improvement.

G6 adapts at three levels, and each level is reachable over MCP:

1. **The task.** In the review-and-repair loop, each defect G6 reproduces becomes a stated check for the next round,
   so a fix has to pass the original counterexample (`g6_review_patch`, `g6_review_until_clean`).
2. **The harness.**
   - **Failures become checks.** A failure you report (`g6_failure_record`) can be distilled into a candidate
     checking method (`g6_distill_start`). The method gains authority only through a held-out acceptance gate, with
     its precision measured, and you can demote or withdraw it (`g6_library_decide`).
   - **Workflows are fitted and gated.** A workflow is fitted by proposing a change, evaluating it on held-out
     cases, getting your approval, and keeping rollback available (`metaharness_*`).
   - **The self-improvement loop repeats the cycle on a folder you enrol** (`g6_improve_*`). Each tick:
     - measures the work;
     - identifies the constraint: the cause that costs the most cases, found by the Theory-of-Constraints analysis;
     - proposes changes within an editable schema;
     - gates the best one on held-out cases;
     - adopts it in its own workspace.
3. **Second order: the loop learning about its own learning.** Each tick first reads the loop's own records and says
   whether the work or the loop itself is what limits progress (`g6.metaharness.reflex`).
   - Each diagnosis is a prediction that the next tick scores (`g6.metaharness.tick_rca`).
   - Repeated mistakes are counted (`g6.metaharness.lessons`).
   - A constraint stuck for three cycles is named, with what must change: the method, then the level, then the
     frame.

   The loop may name its gates, judges, held-out data or stop as the constraint, but it can never edit them, because
   the cheapest way through a gate is to lower it. Today this second-order reading is recorded for a person to read.
   It does not yet change what the loop does next.

### Does G6 work in practice? What the evidence shows

- **The mechanics work, as tested.** CI runs a whole first session over MCP from a client that has granted nothing
  (`tests/e2e/test_fresh_journey.py`), and a smoke test of the installed server on Linux and Windows. Both pass on
  the release.
- **The observations are limited.** The meta-harness's first study approved one change that raised held-out
  success on one dataset of four from 10 of 60 to 42 of 60. Pooled over all four, the result is inconclusive.
  In an earlier worked example in October 2026, on ten recent bugs, G6 reproduced no defect and six patches failed the
  maintainers' tests. A round with a model proposing checks also reproduced none.
  [All ten runs](https://github.com/basicisabc1994/g6solver/blob/main/validation/worked_examples/RESULTS.md)
  and the published studies, misses included, are on the [Research](site/docs/research.md) page.

- **What the gains depend on.** They depend on the quality of the data, the requirements and the tests G6 is given.
  They also depend on a person checking the results, or on a benchmark whose answers people have checked. G6 checks
  what it is given; it cannot make up for weak tests or a requirement nobody stated.
- **Why an AI evaluating G6 cannot settle this on its own.** G6 was built with Claude Code and Codex, and models from
  the same families design and run its studies. A model judging a system built by its own kind is the circularity G6
  addresses: by G6's own rule, a check the producer wrote is not independent evidence. Valid evidence needs three things:
  - ground truth that people wrote, such as maintainers' own bug fixes and their tests;
  - an instrument that has been seen to fail a planted wrong answer;
  - a person who checks the results.

  G6's studies are now held to these rules. For your own work, measure G6 against results a person has checked.
- **Dogfooding has not reached its bar.** G6's own use on real tasks is logged against a bar set in advance: at
  least 10 tasks, with the action taken in the top 3 of G6's suggestions in at least 7. Too few tasks are logged to
  meet it, so no dogfooding claim is made.

Until a pre-registered study against human-checked ground truth confirms it, treat G6's benefit for your work as a
hypothesis to test on your own tasks.

## Install

Try the [staff-roster worked example](examples/roster/) for local G6 solves and independent rule checks.

You need Python 3.12 or 3.13, git, and Claude Code or Codex. Run these yourself, in a terminal, not through your
agent:

```bash
git clone https://github.com/basicisabc1994/g6solver && cd g6solver
python -m venv --copies .venv                           # G6's own environment, with a copy of Python
source .venv/bin/activate                               # PowerShell: .venv\Scripts\Activate.ps1
pip install ".[all]"
g6 doctor                                               # read-only: what this computer offers G6
g6 setup --client claude --allow patch_review.review    # or --client codex; give --client twice for both
```

G6 gets an environment of its own, made with `--copies`: on Linux, G6 cannot yet tell its own Python from a project
environment linked to the same one, and refuses to review then.

`g6 setup` registers this installation with the client (`claude mcp add` or `codex mcp add`, with this installation's
Python, started with `-P` so that the packages in the project's folder never replace G6's own), installs this
version's `using-g6` skill for it (replacing an earlier copy), and allows patch review, the one sensitive operation the
first review needs. Restart the client afterwards. Its last lines show the first review call.

Optional, off unless you choose it: `g6 setup --statusline` (or yes at setup's question) wraps your existing Claude Code
status line with G6's observer, so `g6_allowances` can read Claude's rate limits. Your command runs as before; G6 keeps
the original and `g6 setup --remove-statusline` puts it back. `--statusline-shell` and
`--statusline-invocation-shell` name the shells when the defaults (PowerShell inside cmd on Windows, sh elsewhere) do
not match yours.

Removal restores the receipt's original `statusLine` value, or deletes the key if it was originally absent, while
preserving your current other settings. If you already restored that value yourself, removal leaves `settings.json`
bytes and modification time unchanged, retires G6's receipt, journal and backup, and reports "already removed".
The following `g6 doctor` check is clean. If `statusLine` differs from both the installed and original values, or a
legacy receipt has only a digest and no installed value, setup and doctor report `G6_E_STATUSLINE_CHANGED` and the
same step: `Edit statusLine in <settings path> by hand.` G6 keeps the receipts and journal for that refusal.

An unmanaged G6 wrapper without installation evidence produces `G6_E_STATUSLINE_UNMANAGED` together with
`G6_E_STATUSLINE_CHANGED` and that same manual step; doctor reports a warning. `G6_E_STATUSLINE_IDENTITY` means
G6 could not establish the settings directory's filesystem identity or safely migrate old spelling-keyed evidence.
Check access to the named settings directory and inspect `G6_HOME/setup/statusline` by hand before retrying.
An old spelling-keyed receipt with an interrupted journal, or ambiguous records, is preserved with that refusal.

A missing Claude settings directory is a clean "not installed" state. Installation records store its device and
inode (volume and file index on Windows); the saved path is a hint. Renaming a directory retains its receipt;
a replacement at its old path cannot inherit it. Evidence for other directory identities is ignored. Before each
write or retirement step, G6 checks the locked directory again. A replacement or lost identity stops writes with
`G6_E_STATUSLINE_DIRECTORY_CHANGED`; inspect the settings directory and `G6_HOME/setup/statusline` before retrying.
JSON numbers retain their original tokens, including large decimals and exponents; NaN and Infinity are refused.

If the client already has an entry called `g6`, setup leaves it as it is and stops. See it with `claude mcp get g6` (or
`codex mcp get g6`). To replace it, remove it with `claude mcp remove --scope user g6` (or `codex mcp remove g6`), then
run `g6 setup` again.

G6 runs a patch and your repository's tests for you only inside an operating-system boundary: bubblewrap on Linux
(install the `bubblewrap` package), an AppContainer on Windows (after the one-time access grant `g6 doctor` prints).
`g6 doctor` says which you have. Where no operating-system boundary can confine it (macOS, Linux without bubblewrap,
and Windows before the one-time access grant), G6 refuses to run untrusted code for you (a patch, a generated script,
a repository's tests) unless you allow it once with g6 setup. Code you allow then has your own rights: it can read
your key file ~/.g6/.env and your other files, and its network guard works inside Python only. You are responsible for
what you run. `G6_ALLOW_UNCONFINED=1`, set where you start G6, does the same as allowing it; `G6_REQUIRE_ISOLATION=1`
refuses such code whatever you allowed. Patch review needs an operating-system boundary (Linux with bubblewrap,
Windows after the one-time access grant): allowing unconfined runs does not make it run, and on macOS it refuses.

## The first review

In a Python repository, ask your agent for a change, then ask it to review the change with G6 before it says the task
is done. The skill tells it how:

1. It turns the task into numbered requirements, each with the pytest tests that check it where such a test exists.
2. It calls `g6_review_patch` with the repository's folder, the task and the requirements, and polls
   `metaharness_job` until the review ends.
3. It shows you the reply's readable report (`assessment.report`) as it is: what G6 reproduced first, then what is not
   established, then what you decide. The reply is compact; the full assessment is saved in G6's state folder
   (`~/.g6/reviews/`).
4. When G6 reproduces a defect, it fixes it and reviews again, with each earlier reproduction added as a stated check,
   so you can see the fix pass the original counterexample. It stops after three rounds, when a round changes nothing,
   or when the report says only you can decide.

G6 runs the tests with the repository's own `.venv` or `venv`; without one, with the Python running G6, which then
needs pytest and the project's dependencies. For Poetry, conda or another environment, see `G6_REPO_PYTHON` in
[the workflow guide](docs/AI_FOR_AI_WORKFLOW.md#reference-application-review-a-python-patch).

The outcome is one of: test integrity compromised, defect detected, insufficient evidence, or supported within scope.
Supported within scope means every stated requirement passed its stated checks; it is not proof that the patch does
everything the task needs. Merging needs your separate decision. The patch's own code runs in pytest's own process,
in the repository's own environment (its `.venv`, which the agent can change): a patch written to defeat the checks
can make them report a pass, and G6 does not catch that.

The advisory change map reads static named calls from collected or explicitly selected test bodies. Its
`exercised` answer carries the same-process limit: repository code running inside the collection child can make
a check look exercised. The pre-launch read restores answers for ordinary repositories; it is not authority
against repository code written to deceive collection. A static named call can be reachable without running.

Not a programmer? Ready-made **bundles** (double-click apps) are described in the
[install guide](site/docs/install.md).

## Use it

**From a coding agent (MCP), the main surface:** after `g6 setup`, the agent gets 71 tools.

- Discovery and composition: `g6_help`, `g6_find`, `g6_components`, `g6_describe`, `g6_invoke`, `g6_compose`; `g6_agentic_run` lets a model stand in for a declared part after a declared limit or computation failure, or replace a successful answer when the caller names a part. Remote admission records provider consent; local admission records local model; process callers record allowed in code; refusal records refused by the consent check. The reply names the model and keeps the original answer beside it.
- Patch review and missions: `g6_review_patch`, `g6_review_until_clean`, `g6_premortem`, `g6_mission_*` (six).
- Consent: `g6_cloud_grant`, `g6_cloud_grants`, `g6_cloud_revoke`, `g6_disclosures`.
- The self-improvement loop: `g6_improve_*` (six). A person agrees in the client's dialog to each start, enrolment,
  resume and demotion; the stop needs none.
- Allowances: `g6_allowances`, both providers' quota windows and advisory pacing.
- Behaviour questions: `g6_confirm_behaviour` asks the person one question about a task; a confirmed answer is
  checked in every later review of that task.
- The Context Engine: `g6_knowledge_*` (11), a local index of folders under the roots listed in
  `G6_KNOWLEDGE_ROOTS` where the server is registered. Adding a folder asks the person to accept a preview.
- The workflow record: `g6_workflow_*`, `g6_suggestion_decide`, `g6_feedback`; on by default, off when
  `G6_WORKFLOW_RECORD=off` is set where the server is registered.
- The meta-harness: `metaharness_*` (13), for constructing, measuring and revising applications.
- Learning from failures: `g6_failure_record`, `g6_distill_start`, `g6_distill_job`, `g6_library`,
  `g6_library_decide`, `g6_self_model`, `g6_simulate`, `g6_extend`, and the research runner's `g6_research_*`
  (four), which refuse until research authority is turned on and a host runner is attached.

Long runs return job IDs; poll `metaharness_job`. A tool that runs code or starts the loop needs a permission given
with `g6 setup --allow` (the loop's: `metaharness.improve`). [AGENT_GUIDE.md](AGENT_GUIDE.md) is written for the agent.

**Consent.** Tool-less model sends to the calling MCP client's own Claude Code or Codex provider need no dialog for
the current request, repositories inside the client's declared workspace roots, the generic model-input scope,
and G6 operational data. These sends
are disclosed in the log. Other sources, including agent environments, knowledge and retained records, need a grant.
A recorded revoke or decline still wins. Other recipients, unknown clients and Python calls need the
person's source/provider grant in the client's dialog (`g6_cloud_grant`); without it, work stays local or the result
is withheld. Tool replies still require a grant or the current request's exact supplied bytes. The same admission
check covers model calls, tool replies, the Python API, the cognitive bridge and host sessions.

G6 uses the calling Claude Code / Codex sign-in by default when installed. It resolves the host for each call,
preferring the calling client, then the other installed host. With neither installed it uses plain code; steps
that need a model say so. Put `G6_LLM_PROVIDER=none` in your key file to opt out; environment settings cannot undo it.
`G6_DISABLE_LLM` in either the key file or environment stops model calls, even if the other sets an empty value.
The default covers tool-less completions. Scouts, tool sessions and agent runners need their host provider named
explicitly by the key file's `G6_LLM_PROVIDER` line, as well as any required source grants.
An explicit provider line keeps your choice, such as `claude_code`, `codex`, `ollama` or a provider with its key.
An environment-only host choice makes model calls fail without a default; explicit paid-provider settings retain their validation and need
keys from the key file. A different provider asks first.
Same-provider sends are logged with their basis; a recorded revoke or decline still wins. The MCP client name is
self-declared, and this policy assumes same-user processes. Installation alone does not establish a working sign-in.

**0.4.0 defaults.** Key-file controls belong in G6's key file; environment controls belong where you start
G6's server or hooks. These defaults describe what is requested, not a promise that every stage can run.

| Default | Control |
|---|---|
| Calling-host tool-less model | Key file: `G6_LLM_PROVIDER=none`; `G6_DISABLE_LLM` in the key file or environment stops model calls |
| Proposer when a model is available | Call: `search={"propose": false}` |
| Preservation requirement when none is supplied | Environment: `G6_DEFAULT_REQUIREMENT=off`; `G6_W1_REVIEW=off` also disables it |
| Other-family investigator and critic after your grant | Key file: `G6_LOOP_CRITIC=off` |
| Reproduced defects return to the agent at Stop, within its repair limit | Key file: `G6_LOOP_BLOCK=off` |
| Test adequacy at Stop, report only | Stop supplies `search.test_adequacy=true`; no dedicated Stop switch |
| Outcome retention and up to five retained checks at Stop | Environment: `G6_LEARNING=off`; installation protection can hold learning |
| Fixed session summary, at most 600 characters | Key file: `G6_HINTS=off` suppresses prompts; environment: `G6_WORKFLOW_RECORD=off` suppresses prompts and blocking Stops |
| Workflow record | Environment: `G6_WORKFLOW_RECORD=off` |
| Protected installation observations | Environment: `G6_PROTECTED_MONITOR=off` |
| Probe source custody when its conditions hold | Environment: `G6_PROBE_CUSTODY=off` |
| Model-free repository-literal probes | Environment: `G6_W1_MODEL_FREE_PROBES=off` or `G6_W1_REVIEW=off`; call: `search.templates=false` |
| Setup allows patch review | Setup: `--refuse-patch-review` |

For the other-family Stop review, `g6_cloud_grant` asks you once for `review:<repository hash>` and the other
sign-in provider, `openai:codex` or `anthropic:claude_code`. The dialog covers repository files, current and future
task text and G6-built review inputs. A decline withdraws earlier grants to that provider. This does not enrol
scouts; they still need the host named explicitly in the key file.

`g6_learning_history` lists counts and learning controls without check source. Forgetting asks you in the client's
dialog and refuses if the store changed; execution receipts remain. An ordinary MCP patch review does not opt into
retained checks automatically. Bound reviews record byte-exact quote checks and shared-budget readings, with slow
fallback when cell inputs are absent. Stages do not yet draw on that budget. Advisory calls in
`assessment.completion.follow_up` and compact `next_actions` grant no permission and change no outcome.

**From the command line:**

```bash
g6 find "check whether my sources support this claim"
g6 invoke grounding check_claim '{"claim": "Refunds take 30 days", "sources": {"policy": "Refunds take 14 days."}}'
g6 bundle                   # list bundles; g6 bundle safe-actions opens one in your browser
```

**From Python:**

```python
from g6.action_gating import evaluate_action

ev = evaluate_action({"action_type": "send_email", "target_resource": "all-customers",
                      "reversibility": "irreversible", "blast_radius": "public"})
print(ev.gate_decision.decision)    # block: irreversible and public, with no verification plan
```

## Build and test an application

Start with [the AI-for-AI workflow](docs/AI_FOR_AI_WORKFLOW.md). The loop is:
`metaharness_start` -> confirm -> diagnose -> propose code with a hypothesis -> evaluate -> decide -> client consent -> run.
A workflow's files live in the `.g6/` folder of the project G6 was started in, so start the meta-harness from a folder
outside any repository you review with patch review: a review there counts those files as part of the change.
Use `g6_compose` for explicit component connections. `g6_review_patch` is the first reference application
([the first review](#the-first-review)).

You can also give it the task's intent: its success criteria become requirements and its non-goals and failure
criteria behaviour the patch must keep, each not established until a requirement with the same text names the
tests that check it.

It runs the stated tests inside an operating-system boundary, compares the changed tests, test helpers and test-runner
files with the base commit for the signs of weakening G6 knows how to find (a static comparison: it cannot show
that the tests are as strong as before), then runs the other tests that touch the changed modules, and returns one
of the four outcomes above, each requirement with its own evidence.

You can also propose checks of your own (`proposed_checks`, at most 20 test files): G6 runs each inside the same
boundary on a copy of the patch and on one of the base commit's code, and says whether it found a counterexample,
or, for a check of what the change should bring, whether it fails on the patch, whatever the base gives. A
proposed check never passes a requirement, and a failing one gives at most insufficient evidence, with a
reproduction you can run with plain pytest: the repository's own command, without G6's boundary (with
`PYTHONPATH=src` where G6 put `src` on the import path).

G6 keeps its record of its own test runs (test receipts) in a file your user account owns: it stops a caller's
claimed results from counting as G6's, not a program running as you.

Fewer than 30 held-out cases means exploration only. Generated-code activation still requires independently
configured safety checks; source support and passing tests cannot replace them. A local file is not a human-only
authorization boundary: an agent with unrestricted same-user shell access can edit it. Use a trusted host or
separate account to enforce that separation.

The public `v0.1.0` tag is immutable. [The launch release notes](docs/releases/launch.md) say what ships, what does
not, and its limits; [the v0.1.1 release gates](docs/releases/v0.1.1.md) list the checks required before
recommending a new release. 0.4.0 is the second beta, installed from this repository (nothing on PyPI):
[its release notes](docs/releases/v0.4.0.md) and [known limits](docs/releases/v0.4.0-known-limits.md).
Patch review and the completion loop refuse on macOS.

## What is in it

- **Components** ([catalogue](site/docs/components.md), generated from the code). Each one works alone and declares
  any other component it imports. Those with an MCP block can be called over MCP and the CLI, and the catalogue's
  *surface* column says which; the coding mission has MCP tools of its own, `g6_mission_*`; the rest are Python-only
  for now.
  - Evidence and claims: `grounding`, `epistemic_integrity`, `evidence`, `invariants`.
  - Actions and runtime safety: `action_gating`, `action_logic`, `safety_engine`, `guards`, `goal_engine`.
  - Coding agents: `coding_agent_gate`, `workforce`, `complexity`.
  - Tasks, plans and context: `intent_engine`, `reliability_pipeline`, `solver`, `navigator`, `context`.
  - Reasoning and search: `reasoning`, `debate`, `abstraction`, `algorithm_design`, `cognitive_bridge`.
  - Formal methods, shown together on the Components page: `formal`, `algebra`, `lean`, `model_checking`,
    `datalog`, `prolog`, `cegis`, `csf`, `causal`, `optimisation`, `graph_reasoning`.
  - Governed learning: `learning`, `self_training`, `distillation`, `distill`, `self_model`, `metaharness`,
    `self_maintenance`.
- **The harness** (`g6.harness`): the one place components are composed. A standard (goal plus checks) runs through
  intake, plan, execute, adjudicate and remember.
- **Extensions**: components outside the core, each with its tests, its skill and the
  failures it guards against. The [catalogue](site/docs/components.md) lists the ones in the library now.
- **Bundles** (`g6.bundles`): 11 single-problem apps that open a private page on your computer.
- **The meta-harness** (`g6.metaharness`): tunes G6 to a task you repeat. It proposes changes to how G6 runs it, tests
  each on held-out examples you trust at equal compute, and activates nothing until a person approves. When a change
  fails, it says why and what to try next: root causes, and the G6 components that address them
  ([Tune it to your work](site/docs/metaharness.md)).
- **New on the 0.3 line**: the self-improvement loop (`g6_improve_*`), which runs on a folder a person enrolled until
  a stop, adopts changes in its own workspace only and pushes nothing; consent (`g6.core.cloud_consent`), with a
  record of what was sent; the Context Engine (`g6.knowledge`), search by words with each passage cited, its meaning
  route not ready in this build; and missions, allowances, behaviour questions and the workflow record (above).
- **A stop switch** (`g6.core.stop`): `G6_STOP`, or a `STOP` file in `$G6_HOME`.
- **Research** (`g6.research`): the evidence kernel, now an audit view over the evidence issuer's records with no
  flag; governed adaptation, off unless `G6_ECHA_RESEARCH=1`; and a bridge from missions to evidence certificates
  (partly ported), off unless `G6_MISSION_BRIDGE=1`. The specifications are in [docs/theory](docs/theory).

## Status of each capability

| Capability | Label |
|---|---|
| Result labels and envelopes for results of checks and work tools returned over the MCP server, checked by `g6.invariants` | `implemented` |
| Claim checking against your sources (`grounding.check_claim`) | `implemented`. Studied on one public dataset; the result is on the [Research](site/docs/research.md) page |
| Action gating: allow, ask a person, or block (`action_gating`) | `implemented`. Studied on a public agent benchmark; the result, its miss included, is on the [Research](site/docs/research.md) page |
| End-to-end harness: frozen checks, adjudication, memory of failed checks (`g6.harness`) | `implemented` |
| Checks on a coding agent's "fixed it" (`coding_agent_gate`, `workforce`, the agent-change-check bundle) | `implemented` |
| Patch review for a coding agent's Python patch (`g6_review_patch`) | `implemented`. Its two studies are registered and have not run |
| Governed learning: hints credited from paired runs, a promotion gate for harness changes | `implemented`. Earlier self-training benchmark gains are withdrawn pending re-validation |
| Bundles (11) | `implemented`. Downloads come with the first release; their study has not run (see [Research](site/docs/research.md)) |
| Research kernel (the evidence kernel's audit view, governed adaptation, the mission bridge) | `experimental`: one component, `research`, through `g6_invoke` and `g6.invoke`: the claim rule, the ledger check, the certificate audit view and the worked example; the mission screen and the recorded-value replay; local validation of a candidate guard (no promotion). The research component returns its answer labelled research and `qualified-draft` at most, and calling the component is the opt-in, so it needs no flag; a direct Python import still needs `G6_ECHA_RESEARCH=1` or `G6_MISSION_BRIDGE=1`. No product code calls it |
| G6 helps independent coding agents on held-out tasks | `aspirational`: protocol published, not run |
| Meta-harness: tune G6 to your own recurring work (`g6.metaharness`) | `implemented`. The studies run with it are on the [Research](site/docs/research.md) page, as a worked example |
| Completion loop (`g6_review_until_clean`) | `implemented`. Measured on seven training bugs only |
| Stop review: repository tests, retained checks and default model-free probes; other-family investigation and review after your grant | `implemented`. Not yet measured |
| Cloud sharing admission (`g6_cloud_*`) | `implemented`, `g6.invoke` included; calling-client exemption and source/provider grants, with revocation and disclosure. Not yet measured in a real client's dialog |
| Self-improvement loop (`g6_improve_*`) | `implemented`. Not yet measured: an unattended week, adoption |
| Design mission step: your agent's candidate through confined tests and a repair ladder (`algorithm_design.autonomous_step`) | `implemented`, sensitive: the person allows it. G6 writes no code; a pass is `qualified-draft`. Not yet measured |
| Maintenance controller (`self_maintenance.cycle`) | `implemented` as a dry run: it plans the next cycle and starts no engineer. A live cycle is refused until the mission container |
| Allowances; behaviour questions | `implemented`. Not yet measured against real provider windows, or with real people |
| Context Engine (`g6_knowledge_*`) | `implemented`, search by words. Retrieval quality not yet measured |
| Workflow record | `implemented`, on by default (`G6_WORKFLOW_RECORD=off` turns it off). Its suggestions not yet measured |
| `using-g6` routing to every tool | `implemented`. No routing session run yet |
| Learning from failures: the library of learned checking methods and G6's model of itself (`g6_failure_record`, `g6_distill_*`, `g6_library*`, `g6_self_model`) | `implemented`. Not yet measured: the distillation study has not run |
| Research runner (`g6_research_*`) | `implemented`, off until the owner turns research authority on; `g6-mcp` then attaches its research host (`g6.distill.host`). Its ticks hold, with the reason, until the owner's host supplies measured budget room, isolation and its executor and repository ports |
| Multi-agent debate and the staged solver (`debate`, `solver`, through `g6_invoke`) | `experimental`, research: no benefit has been measured. Nothing measures whether a debate answers better than one call, or than self-consistency at the same number of calls |
| G6 maintains its own repository through its self-improvement loop | `aspirational`: the loop runs but pushes nothing; opening pull requests is designed |

Application-level improvements remain unestablished. The published studies and their limits are on the
[Research](site/docs/research.md) page.

## Develop

```bash
pip install -e ".[dev,all]"
pytest -q && ruff check src tests && lint-imports
python tools/gen_catalog.py     # after changing a component
```

Licence: Apache-2.0 (see [LICENSE](LICENSE) and [NOTICE](NOTICE)).
