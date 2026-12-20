# Workflow record: storage policy

Policy version: `workflow-storage.v7`. A change to any period or rule below is a new version.

## What this covers

When the workflow record is on, G6 keeps a record of its own review activity in a repository: which runs it made
for a task, their rounds, the questions it asked, its tool calls and their times, and later your decisions about its
suggestions and any feedback you give. It is your data. It is kept on this computer, under
`$G6_HOME/workflow/<project-id>/` and, for the approval locators below, in `$G6_HOME/improvement/record_approvals/`,
and nowhere else.

The record is **on by default** (owner ruling, 2026-11-25): to turn it off, set `G6_WORKFLOW_RECORD=off` where the
G6 server is registered. `G6_WORKFLOW_RECORD=on` keeps it on; any other value turns it off. An agent cannot set it. The
optional view of a task after a review report is shown only when you set `G6_WORKFLOW_RECORD=on` or name a level in
`G6_WORKFLOW_VIEW`. While the record is off, G6 adds nothing
to any part of the record, feedback included; you can still look at and delete what is already held, and it still
expires.

An entry holds codes, counts, seconds, ids and digests. It holds no task text, no code, no patch, no test output and
no answer text; it points to the review or question G6 already keeps by id and digest. A note you write in a
correction is kept as you wrote it, at most 200 characters.

A project is one repository folder as G6 was given it. The same folder written with another letter case or a
trailing separator is the same project. A second worktree is a second project: its record, its dismissals and its
feedback cooldown are its own.

## How long each part is kept

A period runs from the newest entry in a file. A chained file is removed whole once its newest entry is past its
period; an older entry in a file still in use is not read once it is past its period.

An export is a snapshot dated when it was made and keeps its own 30-day life. It can therefore show an event for
up to 30 days after that event expires. Newly generated exports apply entry retention when they are made.

The `corrections.json.head` sidecar keeps only file digests, entry numbers and replay progress. It shares the
corrections file's lifetime and is removed with project deletion, so expiry of a decision or feedback store
cannot make an unchanged corrections file apply those choices again. An interrupted or unreadable checkpoint
refuses further choice writes; it never renews a dismissal. G6 never changes the person's corrections file.

| What | Kept for | Where, under the project folder |
|---|---|---|
| `events`: what G6 observed in a run | 180 days | `tasks/<task-id>/runs/<run-id>.jsonl` |
| `sessions`: the typed event sequence index | 180 days | `sessions/<session-id>.json` |
| `sessions`: conservative typed event accounting, removed with the index | 180 days | `sessions/<session-id>.usage.json` |
| `sessions`: the versioned index and accounting in one document, replacing the pair above | 180 days | `sessions/<session-id>.state.json` |
| `annotations`: your corrections | 180 days | `tasks/<task-id>/annotations.jsonl` |
| `decisions`: suggestions you adopted, dismissed or reopened | 365 days | `decisions.jsonl`, `tasks/<task-id>/decisions.jsonl` |
| `feedback`: opt-in, invitations and what you answered | 180 days | `feedback.jsonl` |
| `exports`: the inspection and readable files | 30 days | `inspection.json`, `RECORD.md` |
| `receipts`: that something was deleted or expired | 365 days | `receipts.jsonl` |
| `locators`: approval and session locators, each binding dated from its own last write | 180 days | outside the project folder: `$G6_HOME/improvement/record_approvals/<receipt>.json`, `session-<digest>.json` |

Beside a file G6 may keep a `.head` (the last entry's hash), a `.lock` and, for a moment while writing, a `.part`.
The `.head` and `.part` are removed with the file they stand beside.
Limit: a `.lock` file holds no record data; project deletion keeps the lock files at the project's top, and
emptying a chain keeps its `.lock`, so each such lock stays as an empty file.
A task or run deletion, or an expiry, can also leave a session's empty lock files.

The session `.json` file contains only `schema`, `session_id`, `next_seq`, `current_task` and `closed`.
The index and its accounting are kept while a retained run holds an event of the session. After
that they are kept until 180 days after the session's own last write of the index: a reservation, also one that
was taken back, or a close. A rewrite G6 makes for another reason (a deletion's scrub, a restore after a failed
removal) gives the file back the time it had.
G6 reads that time from the file's modification time. If G6 cannot set it back
after such a rewrite, or another program rewrites or copies the file, the 180 days start again from then.
Cost: a session's files, with the task and run ids in them, can last up to 180 days longer; G6 itself never
sets the time earlier than it was.

A retained task's reference keeps a shared session index until that task's events expire. A current
task with no retained session events keeps its index at expiry only while the index itself is younger than
180 days. An emptied task folder still awaiting pruning cannot keep its own index after task deletion. Project
deletion removes the index; task deletion removes it only when no retained task refers to the session. The short
writer gate has only a `.lock` sidecar. A lock that another writer might be waiting on stays when its chain is emptied.
The `.usage.json` accounting file has the same lifetime and deletion rule as the index and is removed with it,
including its `.part`. Its closed body holds only schema and session identity, event and byte counters, and touched
task/run identities (task digest and integer representation of the 32-hex run id). It contains no event bodies.
The existing whole-file helper writes it under the session writer gate before reservation and append; crashes can
only overstate the count and bytes. A conservative 16 bytes per event covers chain-position growth by concurrent
sessions. The reservation helper writes valid accounting before advancing the index. Without supplied accounting,
it acquires the writer gate and charges one no-append position, preserving bytes and touched runs. An index
ahead of accounting, including missing accounting, represents reserved positions without events: the writer charges
the positions conservatively, preserves their gaps and permits later facts and an incomplete close. Malformed
accounting is refused; it is never rebuilt from unrelated tasks.
An accounting file left by a crash before the first index write ages from its own mtime, with the same 180-day
period; cleanup removes it even though no index exists yet.
Expiry and deletion use separate session steps. Both take one writer gate, then its index lock; neither holds
all session gates. Task and run deletion and expiry save exact bytes and restore the pair, with the time each file
had, if a removal or rewrite fails. Project deletion saves and restores nothing. The index is
removed first. Sidecars do not count as removed record files. Expiry needs no accounting or part to parse: it uses
the retained-event snapshot and the index's modification time (the representative file's when no index exists).
It reads project session times once, subtracts events of expired runs, and defers files changed since that scan.
An unreadable project event scan defers session expiry.
Limit: while a run of the project cannot be read, expiry of every session index and accounting file is deferred,
and expiry never removes an unreadable run, so the deferral lasts until that run is read again, deleted, or the
project is deleted.
To preserve an unreadable existing part, a removal-only rewrite stages a distinct opaque-id `.json.part` in the
same session folder; it is removed on return, and an interrupted stage is discoverable by ordinary session expiry.

A deletion takes the receipt lock first and
only then looks at what the record holds; a request that waited for another deletion of the same scope is
decided from what is left.
Task and run deletion first drops the inspection and readable export, then strips bound entries and removes the
scope's own files. Only then does it list sessions and take them one at a time, listing again until a pass finds no
readable reference to the scope, at most three passes. A reference that cannot be changed or removed leaves the
deletion unfinished; other sessions are still scrubbed. After the sessions step, task and run deletion drops the
exports once more before its final receipt. A session file or part that cannot be read or parsed is
left exactly as it is. A readable file not naming the scope is not rewritten, and its locks end with the read.
A busy gate is not file damage: a read-only observation can identify an unfinished target, but G6 changes no
session file until it has the gate and index lock and reads that file again.
Deletion scrubs matching accounting pairs and replaces a deleted current task from the remaining accounting tasks,
lexically first, else from retained typed events of that session. With neither, the readable pair goes whole.
Conservative counters and issued positions stay. Parts are checked independently; only readable matching parts go.
The one project event scan is needed only for an affected session with no remaining accounting task. If it cannot
be read, those sessions remain unfinished with fixed words; sessions with other tasks are still scrubbed.
Project deletion removes every file under `sessions/`, readable or not, plain or not, taking
known sessions one at a time after its other files. A link is removed as itself; what it leads to is not
touched. If a writer holds a session's gate, or a file is open elsewhere, the deletion is unfinished and asking
again finishes it. Before appending, a typed writer checks its run again after reservation, still under its gate.
If the run is gone, it withdraws its reservation and returns the existing envelope_invalid result. This also
covers project deletion. A writer checking before removal has its files present when deletion lists sessions;
a writer checking after removal takes its reservation back. No freeze of all sessions is needed.

A task or run deletion cannot scrub a session file G6 cannot read.
Cost: an id inside it stays until that file goes at expiry or with the project.
Expiry removes run/task files without scrubbing their ids from retained session accounting.
Cost: those ids last as long as that session's files.
A session file that is not a plain file (a link, a second name for a file kept
elsewhere, a folder) is not read, saved or restored: the not-plain file stays as it is; a task or run deletion
still scrubs its readable peers; expiry leaves the whole pair.
Cost: ids inside the not-plain file stay until the project record is deleted.

Ordinary typed facts stop permanently after the storage marker; only reserve markers and a close follow.
Writer-made budget anchors and storage markers use the writer's provenance and time and no refused artifact digest.
See [the typed event contract](workflow_typed_contract.md) for field types, sequence gaps and bounds.

**Approval locators.** Since v7 they are part of the record, with the sessions period. When the record holds a
person's approval, `<receipt>.json` keeps, for each project, the binding that lets only one approved event use
that receipt; `session-<digest>.json` is a hint that finds a session's run after a crash. Both are kept in
`$G6_HOME/improvement/record_approvals/`, a folder every project shares. A binding holds ids and a date only: the
project, task and run ids, a session id (in a hint, and in a receipt binding when the approval named its session),
the approved event's id once it is written, and a receipt binding's date. It holds no task text or other content.
A binding is kept for 180 days from its own last write. A receipt binding carries the date of its last write
(`at`). A session hint, and a binding written before v7, use the file's modification time; a writer that finds an
identical hint sets that time again where the system allows it.
Expiry removes this project's bindings that are past that period, and a locator once no binding is left in it.
It changes a receipt locator only under the lock that locator's writers take, and removes a session hint under
the lock of the run the hint names while that run is there. Deleting a run, a task or the project removes this
project's bindings that name it.
G6 changes only the current project's binding: another project's binding is never removed. When a receipt
locator is written again, a binding of another project written before v7 is written back dated with the file's
previous time, so it keeps its own period. A `.part` beside a locator goes with that locator; a `.part` that
cannot be parsed but holds this project's id goes with any deletion of this project and with expiry past the
period.
Deletion and expiry fail closed. A locator, or the shared folder, that cannot be read leaves a deletion
unfinished (asking again finishes it) and is reported as an unknown part of expiry, with nothing in it changed.
Bytes that do not parse are nobody's binding unless they hold this project's id; then that locator cannot be read.
Cost: after 180 days the record's own one-approval-per-receipt check and the crash-recovery hint lapse. The
improvement store's own approval rows still refuse a receipt that was used before.
Limit: a receipt locator's `.lock` file stays as an empty file. Its name holds the receipt's digest and no
project, session, task or run id.

`corrections.json` is yours: you write it, G6 reads it when asked and never writes it. G6 removes it only when you
delete the whole project record.

A dismissal lapses when its record expires, 365 days after it was made. The dismissal form says so.

## Looking, correcting, deleting

All three are done by local code, with no model and no network.
Export reads and writes under the receipt lock, and corrections holds that lock around checking and applying its
rows, except as below when that lock path is not a regular file. Corrections takes the corrections lock first; a
deletion row uses the existing receipt-lock hold when there is one.
Expiry holds each chain's lock from its age check through removal of the file and its head, leaving its lock file.
Limit: while an export or corrections run holds the receipt lock, a deletion or expiry started meanwhile waits up
to the lock's timeout and then replies `incomplete` or removes nothing; on a large record this can happen.
Likewise an export or corrections started while a deletion, an expiry, another export or corrections holds that
lock can reply `incomplete`. While the receipt lock stays busy, the lock waits total up to the lock's timeout for
a direct export, or up to twice the lock's timeout for direct corrections, which takes the corrections lock first.
They total up to twice the lock's timeout for g6_workflow_export, or up to three times the lock's timeout for
g6_workflow_correct, because their expiry waits first; asking again works.

- **Look.** G6 writes `inspection.json` in the project folder: every task, its runs in order, each entry with where
  it came from (observed by G6, confirmed by you, a label someone attributed, or derived by a rule), and repeated
  rounds marked as rework. Open it with any editor.
- **Correct.** Write `corrections.json` in the same folder and ask G6 to apply it. A correction is added beside the
  entry it speaks of, as an annotation or as a supersession. The entry itself is never changed, and a confirmed
  answer is never changed this way. A file G6 cannot read changes nothing; G6 says which line or entry is wrong and
  never repeats the file's content.
  If old inspection files cannot be removed now, corrections stay applied and the reply says expiry or the next
  export will remove them.
- **Delete.** One run, one task, or the whole project record. Deletion removes those files, every entry about that
  run or task in the record's other files (your corrections of it, decisions and feedback kept for that task), this
  project's approval locator bindings that name it, and the inspection file made from them. It leaves one receipt for that deletion. Your `corrections.json` is not changed unless you delete
  the whole project record.

## The receipt

A deletion or an expiry leaves one line in `receipts.jsonl` with these fields and no others: `policy_version`,
`scope` (run, task or project), `scope_id_sha256` (a digest of the id, not the id), `removed` (how many record files were removed, plus entries taken out of the annotations,
decisions and feedback files that stay; lock, head and part files are not counted, and a session file that is
rewritten is not counted),
`at`, and `reason` (`deletion_unfinished`, `deletion_requested` or `expired`). A count is an integer; bool is refused.
A line G6 cannot read as a receipt (other fields, a count that is not an integer, a
time it cannot read) is dropped the next time G6 writes the file; the other lines are kept.
Cost: that line is lost without notice.
A receipt cannot name a task's text. Before removal starts, deletion creates a deletion_unfinished line or merges
into the unfinished line for that scope and id digest. Each unfinished retry adds this request's removal count.
Completion changes that line to deletion_requested with the summed count and completion time. A completed line is
never rewritten or merged into by a later deletion, including a later project deletion. A deletion whose final
receipt write fails once but succeeds on the handler's second write reports deleted.
A task/run no longer held by its own files, readable bound entries or readable session files is
refused without writing record data, unless its own deletion_unfinished line is still in the receipts: the
request is then the retry of that deletion and completes it. A retry admitted only by its line keeps a later export
only if no entry of `tasks[]` has `task == ident` for a task scope, or no entry of any task's `runs[]` has
`run == ident` for a run scope. An export written no later than that unfinished line, an export that cannot be read
or parsed, or an export for any other scope (project) is dropped.
The retry completes the line with its earlier count plus any export files removed. A completed line never makes
a scope a target. If a file of the record is in use and G6 cannot tell whether anything holds the scope, nothing is removed or
written and the reply says to ask again. Discovery checks each committed index, accounting and part
independently under the same gate and index lock as removal. A scope named only by a readable stale part remains a
target. An absent project's refusal creates no folder, file or lock. Unreadable session data never admits a target
or passes decoder/OS words into a reply or corrections problem. Unfinished corrections are problems with ask-again
words, never already applied. A busy chain lock or failed rewrite leaves deletion unfinished and keeps the chain;
only a chain read and found unreadable is removed whole.
A rewrite that keeps some entries and stopped part-way is not damage: the chain reads as it did
before the rewrite or as it does after it, and the next request finishes it. If every entry of a decisions or
feedback file was being removed and G6 stopped between the file and its head, the head is left alone and reads
as unreadable until the next task or project deletion removes it.
Cost: until then that store gives nothing (no suggestion, or no feedback question); no kept entry is lost.
Removal and pruning never traverse links or reparse points.
Pruning empty task folders is housekeeping: if it fails, the deletion or expiry is complete all
the same.
Receipt retention and deletion's receipt updates share the same receipt lock. If the initial receipt write or lock
fails before removal begins, nothing is removed and no new line is required.
If receipts.jsonl cannot be read because of a file error or because it is not a plain file (for example, it has a
second name), deletion is incomplete before removal and expiry skips receipt retention; the earlier receipts are kept.
Cost: until receipts.jsonl is put right by hand (for example, its other name removed), deletion and expiry remove
nothing from it, receipt lines past their period stay, and a deletion replies `incomplete`; once it is put right,
asking again finishes the deletion.
Expiry takes the receipt lock before it removes anything; while the lock is busy it
removes nothing. A file it cannot remove is left for the next expiry, and its receipt counts what was removed.
If the G6 process ends during an expiry, or the receipt cannot be written after it, that expiry leaves no
receipt line.
Cost: receipts can miss an expiry; this alone keeps nothing longer, except for receipt lines kept when
receipts.jsonl cannot be read, as stated above.
If an existing receipt lock path is not a regular file, or the receipt lock file cannot be opened at all, neither
a deletion nor an expiry removes anything.
When that lock path exists and `lstat` says it is not a regular file (anything but a regular file: a folder or
junction, a device or pipe, or any symbolic link, even one to a regular file), export and corrections go on without
the receipt lock, and a delete row in corrections removes nothing.
In that state two exports, or an export and corrections, at the same moment can make one of them fail; asking again works.
If that lock file is put right while such an export or corrections run is going on, a deletion or expiry started
then can finish first, and that export or correction can still show or re-create what it removed; an expiry started
then can also make that export fail; asking again works.
Cost: deletion and expiry remove nothing until that lock file is put right by hand.
A regular receipt lock that cannot be opened (for example a read-only file) stops export and corrections too, with
their "ask again" replies, until the file is put right.
If both final receipt writes fail, or the G6 process ends during a deletion, or a rewrite of a
kept file stops between its two moves, the line stays deletion_unfinished and asking again completes it.
Cost: some or all of what that request removed is not counted, so the completed count can be lower than what
was removed.

## What deletion does not do

- It does not remove what G6 keeps under other rules: saved reviews (`reviews/`), the questions G6 asked and your
  answers (`questions/`), loop session folders, and the sharing ledger (`cloud_consent/`). Those are kept until you
  remove them or their own tool does. Stores that other parts of G6 add are listed here as they ship.
- It does not recall anything already shared with a provider you granted. Revoking a grant stops later sharing.

## Sharing

Nothing in the record is sent to a model by G6. A reply to your coding agent that would carry anything from the
record is checked first: without your grant for the source `workflow:<project-id>` and that agent's provider, the
reply is withheld and the record stays local. A grant for the repository does not cover the workflow record, and a
grant for the workflow record does not cover feedback (`workflow-feedback:<project-id>`). The inspection file is
always written locally, grant or no grant, so you can look without sharing.
