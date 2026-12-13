# Both agents know both allowances

`g6_allowances` returns Codex and Claude Code windows, their age and headroom, and advice before optional fan-out.
It calls no model. It blocks nothing, starts no subagents and switches no providers. Mandatory checks and the person's
task keep their existing policy. Concurrent sessions can consume the same displayed room, and work already running
is still in flight. Unused allowance alone says nothing about useful work or tomorrow's capacity.

Claude Code support is **not established** until a real sanitised 2.1.319 status-line capture is checked. The adapter
and observer are built against the documented shape using synthetic fixtures. The tool always reports this limitation;
synthetic tests do not establish provider support. A background-only session may supply no current observation.
Codex uses the existing `account/rateLimits/read` app-server reader, without a conversation or model request. That
protocol can involve provider I/O. G6 reads no credentials or sign-in files.

## Settings and binding

The owner can create `G6_HOME/allowances/settings.json`. No settings file is created or changed by installation preview.
All fields below are optional. With no profile token a provider is unknown and is not refreshed.

```json
{"profiles":{"codex":"opaque-local-profile-token","claude":"another-opaque-local-profile-token"},"policy":{"reserve_share":0.2,"reserve_release_fraction":0.8571428571428571,"max_age_seconds":120,"refresh_seconds":60,"near_full_share":0.95,"pace_tolerance":0.05,"parallelism_cap":2},"semantics":{}}
```

Profile tokens are local random labels, never account or session identifiers. Rotate the token on every sign-in or
profile change; a different token cannot read the old token's cache. The raw readers do not establish account continuity.
Tokens accept one through 80 ASCII letters, digits, underscores and hyphens. Other characters are refused.
Therefore production advice never recommends increased optional spending from an unobserved sign-in binding. The pure
policy can evaluate an explicitly established binding; the shipped adapters do not claim to establish one.

Window semantics default to unknown. A percentage and reset do not establish fixed-window semantics. An owner who has
checked the provider's contract can declare `fixed`, `rolling` or `replenishing` by window identity under
`semantics.codex` or `semantics.claude`; only `fixed` weekly windows get a pace. Codex identities include
`default.primary` and `default.secondary`; extra limit sets get a digest rather than a raw label. Claude identities
are `five_hour` and `seven_day`. Every reported window stays separate, including malformed windows and extra limit sets.
Foreign label digests accept escaped surrogates without strict UTF-8 failure. Wrong-typed labels use a separate digest
domain; any remaining identity ambiguity retains separate failed windows and their known quota constraints. A malformed
label or metadata field cannot discard a valid sibling window or turn that field's failure into a new good time.

For fixed weekly elapsed fraction f, target is f and ceiling is min(1, 7f/5), capped at 1 minus reserve until f reaches
6/7. Five-hour windows get no weekly pacing rule. Near-full is inclusive at 95%, tolerance is inclusive at five percentage
points, and readings are fresh through 120 seconds inclusive. Reset at or before now is expired; future observation times
are unusable. A fixed window whose implied start is still in the future supplies no current headroom or pace.
Unknown or failed fields never become zero. All-window capacity, provider blocks, caps and reserve dominate
weekly advice. Behind pace permits an increase only with useful independent work and fresh usable room in every window.
On pace keeps the usual workload; ahead of pace conserves optional fan-out. Unknown data never increases the no-reading
recommendation, whose additional optional-agent count is zero. These counts are advice, never launch admission.

Settings accept reserve in [0,1), reserve release and tolerance in [0,1], near-full in (0,1], and an integer parallelism
cap from 0 through 32. Age must be positive; refresh must be at least 35 seconds and no greater than maximum age.
Numbers must be finite and booleans do not count as numbers. Useful independent work is a caller assertion, not a
measurement made by this tool. Unknown semantics, support or continuity cannot be overridden by that assertion.

Codex refresh runs in a background worker from the MCP tool, outside renderer and hook paths. The raw reader's timeout
is bounded; a durable refresh lease prevents duplicate refreshes and expires after a crashed worker. A failed read retains
the old good observation time. The cache keeps last-attempt and last-good times separately, and merges by window identity
under a transaction. Late older writes cannot replace newer observations. Equal-time conflicts retain the stronger
constraint and become unknown; an equal-time capture never replaces the first capture. Profile changes also fence late
writers and invalidate old rows, including when switching back. A failed provider or missing window is visible.
Each binding has a durable, increasing generation. Reports capture binding state before reading settings and compare
that generation when applying them; an older report cannot restore an obsolete binding. Removing a configured profile
also retires its generation. Workers capture their generation before input/provider reads and carry it through refresh
claims, observation writes and capture publication. Every such write checks it under the same SQLite writer transaction.
The internal database migration retains existing columns and adds the generation; public reading fields stay unchanged.
The normalised observation commits before the optional capture is published. An interrupted publication can leave an
older or absent capture; it cannot roll back the committed observation or freshen the old capture's time.

One rule holds for a date after the present of whoever holds it: it is from a clock that was ahead. A reader shows
nothing dated so as available. A writer does not order by it: a stored reading, capture or refresh lease dated after
the writer's own present is replaced, and holds nothing back. A reading that arrives dated after its writer's present
is kept as a constraint (the stronger figure stays) and is never a good reading, also once the clock reaches its date;
it publishes no capture. A reader that finds such a date marks it the same way, once. A late observer with an older
date is still dropped: only a date after the present is treated so.

## Status-line installation preview and rollback

Installation is the owner's choice. G6 never edits Claude Code settings. Preview supports an existing `statusLine`
object of type `command`, preserving its command and additional properties. Other forms, missing renderers and recursive
G6 wrappers are refused. Choose the same renderer shell the original command uses: `powershell`, `cmd` or `sh`.
The invocation shell used by Claude Code must also be explicitly matched. Every value in the generated command goes
through one quoting rule for that shell, and a value the form cannot carry is refused at preview: any control character
on every form, `%!^&|<>"` on `cmd`, and `"` on PowerShell. The PowerShell form doubles each of the five characters
PowerShell reads as a single quote (U+0027, U+2018, U+2019, U+201A, U+201B); the `cmd` form always quotes the
interpreter; the POSIX form uses the standard library's own quoting. Native Windows CMD and PowerShell forwarding are
checked with harmless renderers. POSIX preview quoting has structural checks only; POSIX execution has not been
established here. This is a bounded set of forms, not a promise for every shell or client version. Preview takes the
interpreter as the owner gives it: give its full path, since a bare name is looked for by the host's shell, which on
Windows starts with the folder it runs in.

In Python, with the existing configuration supplied by the owner:

```python
import json
import sys
from g6._allowance.statusline import preview, rollback

p = preview(original_config, python=sys.executable, profile="opaque-local-profile-token",
            shell="powershell", invocation_shell="cmd")
print(p["settings_line"])  # exact one-line JSON settings value for this preview
print(p["support"])
saved_original_config = p["original_config"]  # save separately before applying the preview
# Later: preserve other settings changed since installation.
print(json.dumps(rollback(current_config, saved_original_config), separators=(",", ":")))
```

Keep the original configuration separately. Apply only the previewed status-line property through the client's normal
settings mechanism. Rollback restores that property's saved value and preserves unrelated current settings. Preview
prints a complete JSON object so the exact property, padding and quoting can be inspected before applying it.
`g6 setup --statusline` optionally installs the observer around an existing Claude Code status line.
`g6 setup --remove-statusline` restores the exact original `statusLine` value recorded in the receipt, or deletes
the key if the receipt records that it was absent. Current unrelated settings survive removal. If the original
value is already restored (including an originally absent key that is still absent), removal writes nothing to
`settings.json`: its bytes and modification time stay unchanged. Putting the original statusLine back by hand is
the person's final decision, including after a completed installation (`state: installed`). Setup, removal,
recovery and doctor retire the receipt, backup and journal together; recovery reports "already removed". A completed
installation's saved pre-install allowance bytes never authorize undoing a later save. Retirement can resume
after an interruption, and a following `g6 doctor` check is clean. An explicit `g6 setup --statusline` can then
install a fresh observer.

A changed `statusLine`, or a legacy receipt with only a digest and no installed value, is refused with the stable
code `G6_E_STATUSLINE_CHANGED`. Setup and doctor both say `Edit statusLine in ~/.claude/settings.json by hand.`,
or name `$CLAUDE_CONFIG_DIR/settings.json` when that variable selects the directory.
Receipts and journal remain available; editing other settings alone does not cause this
refusal. A receipt's explicit `original: null` records an originally absent key; a missing `original` field is invalid.

Without installation evidence, a live G6 wrapper is an unmanaged G6 status line: setup and doctor report
`G6_E_STATUSLINE_UNMANAGED` together with `G6_E_STATUSLINE_CHANGED` and the same manual edit step. Doctor warns.
`G6_E_STATUSLINE_IDENTITY` refuses an unreadable filesystem directory identity or old spelling-keyed evidence
that cannot safely migrate (including an interrupted old journal or ambiguous receipts). Check access to the
settings directory and inspect `G6_HOME/setup/statusline` by hand before retrying. The old evidence is kept.

`G6_E_STATUSLINE_BUSY` means another operation holds the status-line lock. Wait for it to finish, then retry once.
Contention leaves settings and installation evidence unchanged; it is never an I/O or unknown-state diagnosis.

`G6_E_STATUSLINE_IO` reports an operating-system error during installation, rollback, removal or recovery,
including settings-path resolution, evidence writes, staging creation, write/flush/sync, replacement and cleanup. Check access to the settings
directory and inspect the status-line records in `G6_HOME/setup/statusline` by hand before retrying. Raw OS error
text is never displayed. Every status-line message, including success and identity guidance, names settings,
directories and backups relative to a named root: `~`, `$CLAUDE_CONFIG_DIR` or `$G6_HOME` (for example,
`$G6_HOME/setup/statusline/<file>.backup.json`). A path outside these roots uses only its root-free filename tail,
without a drive, share or absolute prefix. These names preserve manual recovery guidance without disclosing an
absolute path containing the person's name.

A refusal before any write says "nothing was changed" and names the cause: settings changed since read,
statusLine is not managed by G6, or the directory was replaced. Only an OS error, a partial removal or recovery, or a failed
rollback reports the state as unknown, since an earlier step may already have changed settings or evidence.
A successfully rolled-back installation says nothing was installed. Identity checks still precede every write.
An installation is completed once its owned settings change has landed, even if its receipt has not been written
yet. Staging is filled and synced under `stage` intent before `ready`; `ready` with no staging file means the
settings replacement completed only if its recorded file identity matches settings.json; older journals use absence alone, and hand restoration below means an in-place edit.
If the person then restores the original statusLine by hand, that is their final decision: recovery retires the
receipt, backup and journal together, keeps the restored settings and both the installation's own allowance save
and any later allowance save by another writer.
An interrupted installation that its journal cannot prove landed is rolled back from the journal's saved
allowance, receipt, backup and generation bytes before that journal is retired.
This includes a settings change that landed before an editor, sync tool or another program saved settings.json
atomically (replaced it with a new file) before recovery, including a hand restore saved that way: the file
identity no longer matches, so recovery rolls the install back and removes any still-present observer without
a message. Rollback intent survives repeated
interruptions. If rollback cannot finish, its inventory includes anonymous staging files allocated by that attempt
and still present, using masked names under `$G6_HOME/tmp/statusline`; unrelated temporary files are never claimed.
This inventory is reported by installation, removal, recovery and doctor. Shared allowance restoration precedes
receipt and backup retirement; a failed restoration keeps that evidence. A `Backup:` note names only a file still
present when the diagnostic is built. Evidence validation precedes retirement, including legacy receipt checks.
Malformed JSON, invalid snapshots or base64, invalid staging names, missing original-command receipt evidence,
or an unknown journal state refuses with `G6_E_STATUSLINE_CHANGED`,
keeps the evidence, and directs setup, recovery and doctor users to edit the settings file's statusLine by hand.
Removal gives the same code and manual step. Owned command strings that cannot be encoded also refuse with a
status-line code before installation writes, without displaying raw codec text.

An absent Claude settings directory is "not installed", with no identity refusal or directory creation during
setup, doctor or removal no-ops. A lock helper that needs a directory creates it before querying its identity.
Receipts and journals record device/inode (Windows volume/file index), using the saved settings path only as a hint.
Their identity follows a renamed directory and never grants ownership to a replacement at its former path.
Foreign identities and concurrently retired foreign evidence are ignored, including during legacy migration.
Old spelling receipts migrate only when their spelling key and directory match; ambiguous matching evidence refuses.
Legacy Windows spelling keys use the normalized path even when the receipt stores mixed case. Migration remains
under the directory identity lock and resumes after interruption while retiring the old receipt, backup and epoch.
The builder captures directory identity before reading settings and rechecks it under the lock before beginning
installation. Every write and retirement step rechecks the locked identity immediately before mutation, including journal writes,
staging writes, flush/sync, final replacement and cleanup. Staging streams have no pending buffer to flush on refusal.
The held identity is also checked before creating the lock's parent directory or opening its lock file.
A replaced directory or unreadable directory identity aborts with a specific explanation and
`G6_E_STATUSLINE_DIRECTORY_CHANGED`, preserving the other directory's journal. Inspect the settings directory and
`G6_HOME/setup/statusline` by hand before retrying. The documented final compare/replace user-save gap remains.
Settings and evidence use exact JSON number tokens. Canonical comparison preserves integer/float/boolean distinctions
without binary float rounding, and untouched numbers retain their original spelling when rewritten. Nonstandard
NaN and Infinity values refuse with `G6_E_STATUSLINE_CHANGED` when encountered in settings; writers never emit them.
Numeric normalization accepts exponents with at most six significant decimal digits, after stripping leading zeros.
Larger exponents refuse arithmetic comparison with `G6_E_STATUSLINE_UNMANAGED`; their values are never computed.
Identical opaque number tokens still compare equal, including within reordered objects, so an unchanged owned entry
can always be removed. Unrelated number tokens are preserved without ownership comparison, including every token
under duplicate keys. Foreign string and key tokens keep their original escapes, including lone-surrogate escapes.
Every status-line door splices the owned command or statusLine change into the existing settings bytes; foreign
whitespace, the UTF-8 BOM and newline bytes stay unchanged. Duplicate keys retain their order and last-wins parsed structure.
Foreign values nested 400 or 600 levels deep are preserved without blocking installation, removal, recovery or
doctor. Owned-value comparison, lossless token traversal and byte splicing do not impose a shallower recursion
limit than the JSON parser.
Nesting beyond the parser's real limit receives a coded refusal at every door that names the input's nesting depth;
it preserves the input and never escapes as an uncaught recursion error or a "settings changed since read" refusal.
If the allowance file exceeds that limit, installation names its depth and directs the person to edit
`$G6_HOME/allowances/settings.json` by hand.
When rollback can use the saved pre-install bytes, duplicate top-level statusLine pairs are restored byte-exactly;
current foreign bytes are still compared exactly before those saved bytes may replace settings. Older receipts
without a source snapshot encode only their owned original statusLine value; surrounding settings bytes are preserved.

All settings staging is under `$G6_HOME/tmp/statusline`, outside the Claude configuration directory. Installation
and removal each use one atomic replace into settings.json. A G6 home whose temporary directory resolves inside
the Claude configuration directory refuses staging. If the two directories are on different filesystems and atomic
replacement is unavailable, the operation refuses with `G6_E_STATUSLINE_IO`; it does not fall back to copying.

The wrapper starts the original command first and hands it the original stdin bytes exactly once. The command keeps
the caller's own stdout and stderr, so its bytes arrive as it writes them, and its exit code is the wrapper's. Every
option value in the generated command is attached to its option, so an accepted token such as `--` or `-local` is a
value on every shell. A renderer failure does not suppress a valid observation. A recursion marker prevents nested
wrappers.

Every program the wrapper starts, the renderer's shell and its own observer, is started by an absolute path that never
came from the folder the status line renders in. A shell's name is looked for in the absolute folders of `PATH` only:
an entry that is empty, `.` or relative is passed over, whatever Windows' own search order would do. `COMSPEC` is
followed when it names its own root, and refused when it is a relative path. When no such program is found the
wrapper starts nothing, says so in one line on stderr and exits 127. Codex's reader finds its own program, by G6's
shared finder, which follows a relative `PATH` entry or a relative `G6_CODEX`. The refresh asks the reader only when
what that finder names is what the rule above would start; otherwise nothing is started and the reading is a failed read.

The renderer's exit code is the wrapper's for every value a process can end with: on Windows all of 0 to 2^32-1, and
elsewhere a renderer ended by signal N goes out as 128 + N, as a shell reports it (not run on a Unix host here). The
PowerShell form passes the code on explicitly, and exits 1 when no program could be started at all. One value under
one host is not exact in what surrounds it: `cmd` writes `^C` on its own stderr whenever a child of its own ends with
0xC000013A, so a `cmd` host adds that text when the wrapper passes this code on. The code itself arrives whole.

The observer is a detached process of its own, started beside the renderer and never ahead of it. The wrapper's own
interpreter reads no binding, parses nothing and opens no cache. The observer is told the input's length, reads the
binding generation before it reads the input, and has 0.75 seconds from its start for the lookup, the input, parsing
and writing; then it ends itself. The wrapper never stops an observer. After the renderer has ended it stays at most
0.4 seconds for an observer that has not ended, then leaves it to finish by itself: the wrapper's exit, never the
renderer's output, can trail the renderer by up to that long. An observation that ends after the wrapper has left
is in the cache for the next report, carrying the time its input was read; a reading
past its age limit is shown as stale whenever it was written. If the wrapper ends before a large input was handed over
whole, the observer records nothing for that refresh, neither a reading nor a failure. An input over 1 MiB is recorded
as a failure and its bytes are not handed over.
The observer persists only allow-listed numbers and checked reset times from `rate_limits`, plus the read time in its
capture file. It never stores account or session identifiers, repository content or raw input.

The contract is that the wrapper's whole time stays within the renderer's own time plus 0.75 seconds. An inventory
compares the two on native Windows CMD, PowerShell and Git's `sh`, one run against one run. On a machine busy with
other work that comparison also misses for a command that adds nothing, and it has so far been run only on such a
machine: there it showed every byte and exit code unchanged, and timing misses at the rate of a command that adds
nothing. The bound is therefore the stated contract, not yet a measured result.

The observer's saved capture is under `G6_HOME/allowances/captures/<profile-digest>/claude-2.1.319.json` and contains
only `rate_limits` and `read_at`. It is replaced atomically under the cache's writer transaction, ordered by observation
time. Missing/malformed fields record failure without renewing last-good time. To check real support later, the owner
can inspect and copy a real sanitised capture to `tests/fixtures/claude_statusline_2_1_319.capture.json`. The admission test
skips until that file exists. Adding a file alone does not turn on a support claim; its provenance and version must be
checked and the adapter's support declaration deliberately updated.

## Agent guidance and limits

Both agents read the same MCP tool before optional fan-out. Claude's plugin emits one line of context only when the
recommendation changes. Hooks read cached state only; they never refresh Codex or call a model. Failure emits no context.
There is no automatic cross-provider suggestion: a configured executor, comparable task/tool support and a source-specific
disclosure grant would all be needed. This capability infers none of them and implements no optional launch control.

The deterministic tests measure normalisation, policy and failure handling. They do not measure usage benefit. Weekly
exhaustion, unused allowance, refused work, useful completed tasks, interruptions, uptake and added cost need equal-workload
periods or paired decisions under a separately frozen evaluation protocol, reporting missingness, in-flight work and
confounding. No efficiency or exhaustion-prevention claim follows from these fixtures.
