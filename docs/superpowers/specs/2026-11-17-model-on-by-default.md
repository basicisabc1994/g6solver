# Model on by default

Status: implemented for lead review, awaiting outside-sandbox acceptance. The lead
reported all six original tests failing on unchanged base `3d5ab4d` for the intended
reasons (missing auto selection and same-client admission). Expanded tests and
follow-on regression tests were attempted as recorded in the build report; their
base/changed-tree assertion results require the lead's outside-sandbox run.
Sandbox basetemp access remains limited; no permission or runner workaround is used.

## Rule

Owner ruling, 2026-11-30, replacing negative name matching:

1. Any revoke or declined sharing dialog for provider P, recorded or attempted
   and failed, suspends the calling-client exemption for P throughout this G6 home.
   No source name, folder, root, parent or client comparison decides suspension.
2. Suspension follows the existence of any negative in the home's ledger history
   for P. Each revoke also withdraws every earlier grant for P, in ledger order,
   without adding a row per withdrawn source. A later exact grant admits only its
   source, on basis `grant`; it never resumes automatic sharing. One canonical
   provider table joins recognised legacy spellings. An unrecognised legacy revoke
   keeps its exact-source effect and suspends both calling-client providers, but
   withdraws no grant. A `cloud:unknown` revoke withdraws no grant and suspends nothing.
3. The policy first writes an ordinary revoke for the code-defined reserved source
   `g6_calling_client_suspended`, inside its failure-veto block, before computing the
   release's named scope. This id is never looked up as a folder and cannot be
   granted. Older G6 reads it as an ordinary revoke for a source nobody sends.
   A refused name leaves suspension recorded; the reply says the name was refused
   and automatic sharing with P is now off, without claiming nothing was shared.
   The revoke tool does not request client roots before reaching this policy path.
4. A failed suspension write, lock or ledger read sets a process-lifetime veto,
   keyed by ledger folder and provider, or provider alone if the folder is unknown.
   The veto also refuses earlier grants, except grants this process records after
   that failed no. A second failed no refuses those intervening grants too. The
   reply says the negative could not be saved. Unreadable state refuses sends.
5. The revoke tool accepts the same provider ids as the grant dialog and refuses
   other spellings with `G6_E_CLOUD_CONSENT_INPUT`, before recording anything.
   Its words give the id format and, for a recognisable spelling of the calling
   client's provider, the exact id to use. Only revoke also accepts `cloud:unknown`:
   it writes the named row alone, with an exact-source veto on failure and its own
   words about a client G6 cannot name. No grant covers that client.
6. Exact source revokes and withdrawn exact grants count as negatives for that
   source, winning over supplied bytes and the exemption. A withdrawn grant never
   reads as never decided for admission; its supplied input bytes are refused until
   a later exact grant. Exact grants retain their release meaning. Tool sessions always need grants. The four
   existing tool-less send opt-ins remain the only `calling_client=True` sites.
   Program lookup, key-file `none`, both disable sources and SDK retries stay unchanged.
7. Suspended send refusals retain the consent-required code. Their repair step
   explains the earlier "no" and the need for a grant for each source. Revoke and
   decline replies explain suspension too. The existing disclosure/status reply
   lists each suspended provider and the first recorded negative's time. Words
   distinguish recorded suspension from a process-local unsaved veto.
   Knowledge add retains a declined dialog's words even when its no was half saved
   or unsaved. Knowledge revoke attempts every provider separately, lists each
   provider whose no was fully or half recorded, and reports each unsaved no too.
   Over MCP the status reply is withheld without a grant of consent_metadata (see Limits).

Review-one ruling: the built-in default covers tool-less completions only. Every
host session with tools, file access, edits or a session spending budget needs its
provider explicitly named in the key file. `host_models.session_approved` is the
shared predicate; scout construction, direct/watched session admission and agent
runtime boundaries enforce it. Source admission remains a separate requirement.
The tool-less critic keeps its existing explicit critic setting.

Key-file `none` wins over every environment provider setting. Python's explicit
provider argument retains its separate meaning. An environment-only host setting
produces an unusable caller: calls fail and no default is used while it remains.
One `llm.model_calls_disabled` reader handles resolution, doctor and send checks;
a nonempty switch in either the file or environment wins over an empty override.

With no provider named in settings or a Python argument, resolve the built-in `auto`
default for each call. Prefer the MCP calling client's installed Claude Code or
Codex host, using its existing sign-in. Test availability through `locate()`;
automatic selection uses ordinary program lookup. `G6_CLAUDE` and `G6_CODEX`
overrides need the matching explicit key-file provider line.
Never start a program during selection. If the matching host is unavailable,
choose the other installed host; if neither is available, use the plain-code
path. Do not cache a choice between requests or sessions.

An explicit key-file `G6_LLM_PROVIDER=none` opts out. `G6_DISABLE_LLM` remains
the kill switch. Explicit provider configuration keeps its existing meaning.
Existing explicit provider settings retain their precedence and validation: unknown
providers refuse, paid providers need their named key, and an environment-only
host starts nothing. An environment value of `auto` cannot override a key-file choice.
Selection must preserve the existing credential, endpoint, process and provenance
checks. Do not add model calls to components that do not already make them.

Builder ruling: absent a recognised calling host, use a stable Claude Code then
Codex availability order. Unknown callers and Python API calls acquire no
same-provider exemption. If both hosts are installed, reply evidence should name
the selected host and give the reason: matching calling client, explicit setting,
or stable fallback order. Also report when the matching host was unavailable.
Installation alone does not establish that a sign-in works.

## One consent decision

At the existing send-time admission check, a recognised recipient equal to the
server-populated `capture.client[0]` can admit only current request bytes, a
declared repository inside protocol-declared client workspace roots, and G6's
operational data without a grant. Guarded model sends also carry `model_inputs`,
admitted on the calling-client basis only with no decision on record for it.
Coding-agent sessions carry the `agent_environment` scope instead, as in the release.
Missing roots authorize no repository. The
server obtains roots through MCP, never a tool argument or its own working folder.
Agent environments, folders outside the roots, retained records, knowledge and
other source classes still need a grant. A source id alone carries no authority
between requests: current supplied-byte and repository sets belong to the request.
Admission and `refuse_unshared` default to no model exemption; only tool-less
model-send sites opt in. The reply-path pre-check does not opt in. Keep the durable
disclosure before send, existing locks, source union and nested-send handling.
Record `calling_client` as the source's disclosure basis when this exemption
authorises it; update the existing strict basis validator for that one value.
An admitted exact grant has basis `grant`.

A recorded revoke or decline anywhere in the home's history suspends the exemption
for its provider and withdraws every earlier grant of that provider. Exact source
decisions still precede the exemption; grants recorded afterwards remain exact-scope.
The suspension write precedes the release's named-scope computation
and write. Extra relative-folder records remain solely for acceptance-pinned reply
identifiers: after those writes, outside the consent lock, look under the server
folder only. Refused or failed lookups and extra
writes are skipped; they cannot change suspension or the named decision, and never
withdraw a later grant. Save the ledger head immediately after the required named
write; under the extra write's new lock, skip that write if the head changed. G6 scope
ids, including the reserved suspension id, are never read as folders. A successfully
recorded extra folder is listed, with "A folder of that name was recorded too."
Dialog declines use the same policy path. Errors saving the required decisions
retain a home/provider veto only if the suspension row was not saved, as well as
any computable failed exact scope's veto. A half-saved no keeps the failed exact
name veto; the saved suspension permits later grants recorded by other processes.
Grant dialogs retain revision checks; an explicit decline is never dropped as stale,
even after a concurrent grant. A revoke or decline whose suspension write fails suspends
automatic sharing with that provider for one process lifetime. The reply says the decision
could not be saved; a decline says nothing was sent, and a revoke describes this process's
automatic-sharing veto. Cancellation,
unavailable dialogs and invalid answers do not record a person's negative decision.
Do not silently make an old decline a grant.

A no in progress is counted for the home and provider before taking the consent
lock. While it waits, this process refuses both grant and calling-client bases for
that provider; preview and the grant tool also refuse an old grant while either the
home/provider or unknown-home/provider count is positive, retaining its revision
so the dialog opens. Exact supplied bytes keep their existing rule. The count ends only
after the suspension append returns, or after a failed no has set its process veto.
The required no retries Windows lock contention without an upper bound, until the
holding process releases the lock when its admitted send ends or the process ends
(release on process exit follows the operating system's lock semantics). Optional
extra records, reads and sends keep their existing lock limits. Every send of this
process waits behind the no for the lock. Other processes use the ledger until the
suspension row lands. Meanwhile the revoke or decline call stays open in the client.
If the client gives up the call, a started revoke thread runs on and the received
decline's write is shielded from call cancellation: it completes or sets a failure
veto. Cancelling a dialog itself records nothing and withdraws no grant.

Keep unrecorded origins fail closed. `cloud:unknown`, absent captures, Python API
calls and different providers keep their existing consent path. No tool argument
may populate or replace the calling provider. A fallback to the other host still
needs a grant; choosing an installed program is not permission to disclose data.
Malformed or unreadable sharing state still refuses sends. MCP replies and transport
handoffs explicitly exclude the model-send exemption: retained literals still need
a grant when they were not supplied in the current request. Collectors carry source
observations and model evidence, never copied client authority; model resolution and
admission read the nearest capture owning the request's client through its parent chain.

## Limits

Limit: when a knowledge revoke reads an unknown provider spelling from a ledger grant row, its reply names that spelling, not the two calling-client providers its no suspends.
Cost: the person must infer which clients were suspended; the reply does not describe D-3's effect on those clients.

Limit: legacy `openai` and `anthropic` spellings map to the coding clients, not their API providers.

Limit: over MCP, g6_disclosures and g6_cloud_grants carry the source consent_metadata, so a client whose provider has no grant of it gets them withheld, suspended_providers included; the person learns of a suspension from the revoke and decline replies and from each refused send's repair step, and learns which provider and since when only after granting consent_metadata to that provider after the "no".
Cost: the client the person said "no" in cannot read the suspension's time without a grant to the provider they said "no" to.

Limit: a revoke or received decline can wait until the process holding the consent lock releases it; G6 sets no upper bound and the client's call stays open meanwhile.
Cost: a long admitted send can keep the no call open indefinitely; this process refuses later grant and calling-client sends while the no waits.

Limit: the cross-process consent lock does not serve waiters in arrival order; a send in another process that starts after a no can take the lock first.
Cost: that other process can admit a send from the old ledger before the suspension is written.

Limit: A grant counts as made after a "no" by its ledger position, not by the moment the person accepted. A dialog accepted just before a "no" whose grant is written after it shares that source.
Cost: the window lasts until the grant is written, including the time the grant waits
for a worker or for the consent lock.

Limit: an older G6 reading the same home still honours grants made before a no, because it does not apply the new withdrawal read rule or calling-client suspension.
Cost: sharing a home with an older G6 can send a source whose grant the new G6 withdrew.

Limit: deleting a knowledge source revokes sharing for every provider that held its grant, suspending automatic sharing and withdrawing every earlier grant of each such provider; the deletion dialog and reply do not yet say this.
Cost: deleting one source withdraws other grants too, and the person learns it only from a later refusal.

Limit: after a no whose suspension row was not saved, this process admits a new grant only if this process recorded it after that failure.
Cost: a grant made in another process after that unsaved no is refused here until this process ends; a half-saved no does not impose this limit.

The MCP client's name is self-declared, not authenticated. State that limitation
in reply limits. This policy assumes trusted server code and same-user processes;
it does not defend against arbitrary code running as that operating-system user.
It grants no provider switch, unrelated source disclosure or ability to change
permissions. The kernel and per-override dialogs remain outside this slice.

A process controlling the server's environment, including its search path, can
still decide which program runs; ordinary lookup does not authenticate a program.

An unsaved negative veto lasts only until this process ends.
Cost: another process cannot see the unsaved veto and can use recorded grants or an exemption with no recorded suspension.

One "no" brings back per-source sharing dialogs for that provider for the life of the home; no resume step is built.
Cost: a later exact grant cannot restore automatic sharing, so each additional source needs a grant.

A "no" from any client, or with no client, suspends P for every client of that G6 home.
Cost: another client's decision can bring back per-source dialogs in the person's current client too.

Suspension is as local and same-user as the rest of the sharing ledger.
Cost: another home does not inherit it, and arbitrary code running as the same OS user can alter the ledger.

A revoke reply can still reveal whether a one-part name is a folder under the server folder.
Cost: a caller can probe that existence even when G6 cannot name the client.

The unsaved-negative memo grows for distinct failed home/provider and computable exact-scope/provider entries.
Cost: repeated failed negatives across homes or names consume process memory until the process ends.

The former declared-network-share lookup limit is removed: negatives no longer look up client roots.
The remaining best-effort server-folder lookup decides no exemption and holds no consent lock.

Job snapshots retain the starting client's identity for the job's life.
Cost: disconnecting does not end that identity; current negative decisions still win.

Workspace roots are as self-declared as the client's name; a wide root makes everything under it eligible.
Cost: the client controls that breadth, and a failing or unanswered roots request can fail or hang the call.

A relative `repo` can resolve against the client root and server folder differently.
Cost: that mismatch only withholds a send; it supplies no additional authority.

W-1 to W-4 are closed by provider-wide suspension written before name resolution (W-1, W-2, W-4) and shared provider-id validation before any revoke record (W-3); outside-sandbox acceptance remains the lead's decision.

## Bound-file change inventory

These bound-file changes are for the issuance window:

| File | Intended change |
| --- | --- |
| `src/g6/core/llm.py` | Per-call auto resolution, existing explicit provider authority, opt-out and kill switch; provider/reason/availability metadata and guidance. |
| `src/g6/core/host_models.py` | Describe default host sign-in use and opt-out; preserve launch, environment and process checks. |
| `src/g6/core/consent_callers.py` | Carry selection evidence through existing guarded callers and owned-host admission terms without bypassing classification or admission. |
| `src/g6/core/cloud_consent.py` | Opt-in model exemption, generic scope, canonical provider table, historical suspension and grant withdrawal, home/provider failure veto and fresh grants, count of nos in progress and patient required writes; preserve strict bases, request-owner lookup, nested model evidence, send ordering and reply restrictions. |
| `src/g6/core/consent_declarations.py` | Preserve `model_inputs` beside `model_sources()`'s constructed origins. |

Discovery help text also changes in the merge, but is outside the computed bound-input set.

`door.py` needs no edit: the server-owned capture already supplies the calling provider.

Update discovery help, MCP instructions, the repository using-g6 skill, README,
setup and doctor wording together with the runtime behavior. Keep skill word caps.
Certificate, hash and manifest updates belong to a later owner issuance window.

## Acceptance and remaining work

Pending checks moved to `tests/core/test_model_default.py` cover calling-host
preference, unavailable-host fallback, and admission plus disclosure for both
recognised recipients. They exercise real resolution and admission with synthetic
inputs and fake availability, without a completion or process launch.
Their six parameterized cases failed on the base in the lead's run. Builder
attempts hit basetemp access denial; those are not claimed as assertion failures.

The expanded tests cover the client by availability by key-file by kill-switch
matrix, conflicting environment settings, unknown and absent captures, sequential
and nested sessions, grants, revokes, durable declines, stale dialogs, cross-provider
fallback, tool-argument rejection, reply evidence and preservation of source receipts.
Existing consent suites retain corrupted-state and transport checks. The lead runs
all sandbox-limited tests on the base and changed tree before committing. Inventory
pins, hashes and manifests stay untouched; conflicts are reported individually.

The follow-up build restores explicit-provider regression behavior, retains the
child collector authority boundary, and restricts the exemption to model sends.
Additional tests cover retained reply/transport refusal followed by an explicit
grant, a live request owner's changed identity, environment-auto opt-out protection,
and selection evidence from owned-host admission. Their execution remains pending
the lead's run: the builder stopped pytest after the temporary-directory denial.

## Repair 2: live authority at each send

`core.llm._check_model_send` is the shared final gate. It re-reads the key-file
opt-out, uses `model_calls_disabled` for either kill-switch source, and rechecks
the enclosing consent admission's live authority. Every HTTP attempt (including
Retry-After resends), SDK handoff/resource call, native host completion, watched
host completion/session, scout launch and coding-agent session reaches it.
Selection and preparation checks remain early refusals; they cannot replace the
final gate. Model-count observers run before the final recheck.

Each capture now expires when its owning scope exits. A copied context shares
that expiry marker. An anonymous collector cannot revive its ended parent.
`Jobs` already snapshots client identity, supplied inputs and workspace scopes
into a separate running capture; that snapshot expires when the job ends and is
still subject to the current opt-out. Grants keep their existing meaning and
negative decisions still win. The K-loop critic retains its guarded construction
and passes the same gate as every other host caller.

The physical-handoff census in `tests/core/test_model_default_send_gate.py`
discovers HTTP, SDK, host launcher and prompt-process sites across the source
tree. New sites require a reviewed route; each route must reach the common gate,
on every structural path to its handoff. A separate mutation control challenges
aliased new launches and a gate placed on only one branch.

Additional bound hunks are confined to `llm.py` (common gate, count-observer
recheck, HTTP attempts, SDK handoff), `host_models.py` (after command/environment
preparation), `consent_callers.py` (early checks and direct SDK resources), and
`cloud_consent.py` (capture expiry and admission-basis recheck). No certificate,
issuance hash or certificate manifest changes belong to this repair.

## Repair 3: conservative send census and SDK retries

The census discovers transport primitives throughout every source module,
including aliased HTTP helpers, SDK create/stream methods, process launchers
with arbitrary arguments and subprocess/os spawns. Computed executables remain
visible and need explicit reviewed dispositions. Non-model tool launches and
generic transport forwarding sites have named dispositions with exact call
counts and reviewed AST-body pins. Changing a computed program invalidates its
disposition; a new site cannot silently inherit an owner-name exclusion.

Only direct gate statements and direct context-manager entries establish
authority in the structural walk. Conditional expressions, short-circuiting,
comprehensions, lambdas, defaults and uncovered branches cannot establish it.
Shared gate helpers are checked at their continuations; the process helper's
documented local inspection path is outside the model-send analysis.

Both Anthropic clients G6 constructs need `max_retries=0`: the SDK's own
retries otherwise resend after G6's gate. A real SDK with an in-memory HTTP
transport reproduces that risk without network traffic. The study constructor
sets the option directly; the bound `core/llm.py` constructor change remains
a proposed issuance hunk until the lead applies the batch. G6's existing
retry/fallback paths continue to re-enter the backend's gate.
