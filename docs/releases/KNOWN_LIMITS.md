# G6 known limits (0.5.0)

Each line below is a finding reproduced on G6's own code. Most were found by an independent reviewer, who wrote a
test that shows it; the `limit-` and `rc030-` lines were found in use, in G6's own tests, or in the release review.
Each one ships as a known limit. It fails in the safe direction (G6 refuses, withholds or reports less, or raises a
false alarm rather than a false pass), needs code already running in G6's own process or a second program running as
the same user, is a narrow platform edge that ends in an error, is a narrowed race, or sits in repository tooling
rather than the installed package.

Two marks are used:

- **(repair landed, not re-checked)**: a later repair touched this code, and no fresh review has run the finding's
  test again. Treat the finding as open.
- **(fix needs a certificate-bound file)**: the fix waits for G6's next certificate issuance window.

The machine-readable ledger, with each finding's evidence and follow-up, is
[`v0.3.0-ledger.tsv`](v0.3.0-ledger.tsv).

## Open before the tag

None. Each must-close finding on code that ships was closed before the tag:

- `review-sfu2#2`: the storage check followed a mount point to a named pipe and connected to it before refusing. It
  now refuses a link or mount point to a device or network target before following it (d24f40ac). The file is
  certificate-bound, and its certificates are issued again before the tag.
- `review-splitfu4#1`: the skill's safety census dropped a bold caption with no authority keyword. It now keeps it
  (22a7b1b3).
- `review-reply4#1`, `review-reply4#2`, `review-reply4#3`: deeply nested JSON read through the sharing check, or in a
  saved code configuration, ended in a bare error instead of G6's refusal. Closed by the reply follow-up (bb750f15)
  and by routing the release's other JSON readers through G6's guarded decoder (158eeefc). None of the follow-up's
  certificate-bound hunks was needed.
- A network-share path (`\\host\share` and its other spellings) given as a repository was checked on disk before it
  was refused, which on Windows opens the share. It is now refused on its words, before any file system call
  (cb107cba).
- The plugin's Stop hook tested nothing by default while its README said a reviewer reads the patch. The hook now runs
  G6's model-free patch review by default, and the README says what runs (12335883).
- A provider's error text could be read as a consent refusal, and a review refused after a request went out could be
  reported as not sent. G6 now reads a consent refusal from its own record, and says "not sent" only when no request
  was counted (705fd2d0).

## Platforms and scope

- `platform-macos`: macOS is out of scope for 0.3.0. G6 has no operating-system boundary there, so patch review and
  the completion loop refuse; other tools that run untrusted code refuse unless the person allows unconfined runs
  once, and code allowed that way runs with the person's own rights.
- `platform-python`: Patch review and the completion loop test Python repositories with pytest only.
- `platform-windows-ci`: Hosted Windows CI runners cannot create the AppContainer patch review needs, so the
  patch-review smoke test is skipped on Windows CI. Windows patch review was exercised on a local machine only.
- `platform-windows-git`: On Windows, tests that run git can fail inside G6's sandbox when it cannot read the
  folders above the temporary folder; git checks every folder from the drive down. `g6 doctor` warns of this and
  prints a one-time grant for each such folder, which the person runs (read-attributes only: no files, no listing,
  nothing inherited below the folder); G6 never runs it. A missing git or refused `git init` matching a separate
  G6-owned control in the same confinement is now `insufficient_evidence`, reason `environment`: the computer stopped
  the check, not the patch; run `g6 doctor`, then retry. A failure's text alone, an unrelated assertion, an ambiguous
  error, or a control that passes or cannot finish does not establish this diagnosis. Other defects still win.
  The failure's own line stays quoted as data (masked, at most 300 characters).
- `platform-trusted-host`: Local settings assume a trusted host. An agent with the account's unrestricted shell can
  change G6's settings, state and hooks.

## Patch review and behaviour checks (24)

- `limit-python-mounted-route`: A direct Python call that opens no review scope leaves the mounted route out of its reply. MCP is the surface of record, and a Python call with an explicit scope matches it.
- `limit-interleaved-review-links`: When two reviews overlap in one session, the first review's advisory check link can be dropped. Its outcome does not change.

- `limit-review-wire-cap`: MCP replies are capped at 1 MiB. A full assessment above that cap is refused with
  `G6_E_META_WORKFLOW_INVALID`; the complete value stays in the local review record. The compact reply preserves
  the whole report when it fits the cap. A full fetch does not bypass the cap.

- After exact masking, a field is withheld whole for (a) drive roots; (b) two or more separators followed by a non-separator, non-space character only at field start or after whitespace, one of `,;:([{<"'=|`, or `file:` (never after a letter, digit, `.`, `_` or `-`, and excluding non-file URL schemes); (c) residual `file:` text except prefixes before `[LOCAL PATH]` containing only separators (`/`, `\`, `%2f`, `%5c`, any case) and optionally `localhost` (any case) followed by separators, including when exact masking consumes the slash after `//localhost`; and (d) single-separator rooted paths whose first k components, compared case-folded on raw and decoded views, equal the first k components of a masking root after its drive or UNC anchor, where k = min(2, number of the root's components). The exact masking pass allows 128 * (n + 1) charged units for a field of length n. Exhausting that allowance replaces the whole field with WITHHELD_FIELD, even when no residual rooted path is present.
- `limit-environmental-failure`: G6 now classifies a runner-start missing-file or permission error it catches itself,
  and a missing git or refused `git init` reproduced by its own control inside the same confinement, as evidence
  missing (`insufficient_evidence`, reason `environment`): the computer stopped the check, not the patch; run
  `g6 doctor`, then retry. No fifth outcome was added. Other defects and integrity findings keep their precedence;
  default preservation is not established by an environmental failure. Failure text alone, assertions, arbitrary
  sandbox errors inside tests, other git operations, unknown causes and unfinished controls keep today's behaviour.
  The failure's own line stays quoted as data (masked, at most 300 characters).
- `limit-environment-same-process`: G6's observation that a git launch failed is made inside the test process, so test
  or conftest code there can imitate it (by replacing subprocess internals, or by rewriting the run's own report file).
  G6 still blames the computer only when its separate control, in the same confinement, also finds git missing or
  `git init` refused. The result is then `insufficient_evidence`, reason `environment`, never a pass. When git is
  unavailable in that confinement, a defect can be reported as an environment failure instead of `defect_detected`.
- `review-efu4#3`: A baseline run of the original code with no record of what it loaded can still establish a
  regression, so a defect can be claimed without that evidence (a false alarm, not a false pass).
- `review-maskfu2r1#3`: On Windows, a new file whose name holds two or more characters outside the Basic
  Multilingual Plane is misread, and the review refuses it as another file. (repair landed, not re-checked)
- `review-qs4#2`: Closed in 0.5.0 (the landed repair, re-checked): a control error after an observed confirmed
  defect keeps the defect (`defect_detected`), pinned by
  `tests/limits/test_review_honesty.py::test_confirmed_failure_survives_control_error`.
- `review-qs4#3`: Closed in 0.5.0 (the landed repair, re-checked): after a non-confirming answer the reply says how
  many earlier confirmed cases stay enforced, pinned by
  `tests/limits/test_review_honesty.py::test_nonconfirming_answer_keeps_enforcement_visible`.
- `review-qsfur4#3`: Recording an exception can run a metaclass hook from the repository, inside the child process
  that already runs the code under test.
- `review-tmfu3r2#9`: Closed in 0.5.0: when the code under test loads a module present only as compiled bytecode
  (`.pyc`, no source), the check's child process ends at once, so the check reads as unavailable
  (`G6_E_OBSERVATION_UNAVAILABLE`), never as passed or failed, even when the code catches the refusal. Pinned by
  `tests/limits/test_review_honesty.py::test_sourceless_refusal_cannot_decide_confirmed_outcome`. What remains: the
  refusal runs in the same Python process as the repository code, so a trace or profile hook, a replaced default or
  a signal handler the repository installs before the load can turn the refusal back into an exception, and
  repository code can end its own run the same way. Same-process code is not authenticated (as for the change map).
  Portable reproductions keep their earlier bootstrap and are reproductions, not evidence.
- `limit-change-map-collection`: The advisory change map's `exercised` answer can be shaped by repository code that
  runs during test collection. The map is a lead, never evidence or a decision, and a static named call can be
  reachable without running.
- `limit-change-map-hierarchy`: Without test collection, the change map does not check a file selection for
  hierarchy skips.
- `limit-collection-lookup-interpreter`: The change map's collection lookup inventory (the standard-library and
  pytest lookups that collection can run) is checked against CPython 3.12.11 only. On another interpreter its tests skip,
  so whether the inventory is complete there is not shown.
- `limit-changemap-abcmeta-uncertain`: On Linux, a test class whose metaclass is abc.ABCMeta may get the change
  map's uncertain instead of an answer. Uncertain is the conservative reading, never a wrong one; the likely cause,
  abc.ABCMeta missing from the modelled external bases, is unconfirmed.
- `limit-tier2-collection`: One test file that cannot be collected turns the whole batch of tests that touch the
  change into a collection error.
- `limit-receipt-path-tail`: G6 issues no test receipt when a module loaded from outside the repository has the same
  name as a file in it, such as a folder named like a standard-library or installed module. G6 matches the two by
  the end of their paths. The run then counts as caller-declared, never as observed by G6. This fails safe.
- `review-lpfu3#1`: When pytest's root is a folder below the repository, a learning receipt records the requested
  node with the root's prefix and the collected node without it, so G6 learns nothing from that honest passing
  reading. This fails safe: a reading is lost, never invented.
- `rc030-mustclose#B1`: The coding gate's `verify_answer` can return the verdict `pass` on a test run the caller
  reports. That pass is `qualified-draft` with the evidence basis `caller-declared`, never a result G6 observed.
- `rc030-mustclose#B3`: Closed in 0.5.0: requirement evidence counts a run, a control or a reference only when G6's
  own host store holds that run for these bytes, this check, this result and this environment (the custody receipt
  the patch review records for each run it makes). A missing, invented, edited or borrowed record reads as
  caller-declared and counts for nothing, with its own code (`G6_E_EVIDENCE_EXECUTION_NOT_OBSERVED`,
  `G6_E_EVIDENCE_CONTROL_NOT_OBSERVED`, `G6_E_EVIDENCE_REFERENCE_NOT_OBSERVED`,
  `G6_E_EVIDENCE_CHECKER_NOT_OBSERVED`). Pinned by
  `tests/harness/test_custody_forged.py::test_outcomes_and_positions_alone_count_for_nothing` and, over MCP,
  `tests/e2e/test_custody_review.py::test_over_mcp_a_forged_custody_receipt_reads_as_caller_declared_and_counts_for_nothing`.
  Not yet pinned through the Stop hook's review.
- `rc030-mustclose#B4`: The tests that "touch the changed modules" are the test files that name a changed module's
  file name anywhere in their text, and the run does not record whether a selected file loaded the module.
- `rc030-mustclose#B5`: Where pytest's console text and its JUnit report disagree, a run's class can follow one of
  them alone. Every such case gives a non-pass, and both come from the process under test.
- `rc030-mustclose#B6`: Closed in 0.5.0: a caller's proposed check or template instance whose id starts `g6p-` (the
  namespace G6's own proposer uses, compared after NFKC normalization and case folding and again as validated, so
  bytes or a string subclass cannot slip past) is refused with `G6_E_INPUT_VALIDATION` before the repository is read.
  Case variants such as `G6P-check-1` are refused too (`proposer_id` folds case, f7eeff4a). Pinned by
  `tests/limits/test_review_honesty.py::test_caller_proposer_id_refuses_before_repository_access` and
  `tests/_review_limhon2/test_namespace_candidates.py`.
- `limit-report-selected-tests-by-text`: Closed in 0.5.0: where the review adds the selection audit's lines to its
  unknowns (they stay there), it also writes each line with its kind (`not_loaded`, `loading_unknown`, `no_result`)
  into `assessment.scope.selection_audit`, and the patch report lists the two loading kinds under "Selected tests"
  from that field, never by searching the unknowns' text. An unknown that holds a check id with the audit's words,
  such as "extra test tests/test_a.py::test_x[selected files did not load] did not run to a pass: failed", is no
  longer listed there. A review saved without the field, as 0.4.0 and earlier wrote it, renders as it did then: its
  unknowns are still chosen by the audit's wording, so such a check id can still be listed in an old record's report.
  Pinned by
  `tests/harness/test_selected_tests_field.py::test_the_review_lists_its_audit_by_the_field_and_keeps_every_unknown`
  and, over MCP,
  `tests/harness/test_selected_tests_field.py::test_over_mcp_the_limit_s_example_is_not_listed_and_a_real_audit_line_is`.

## Completion loop and self-improvement loop (39)

- `limit-w3b-fu3r2-bdbquit-collection-check-error`: When a module the repository owns raises `bdb.BdbQuit` during pytest collection (directly or from a leftover `breakpoint()`), the check reads as `check_error`, not as the counterexample it is. It never reads as a false pass.
- `limit-improvement-approval-same-user`: A process running as your user can write an approval receipt straight into the local ledger. G6 records who approved but cannot authenticate it.

- `limit-wlearn-fu3r1-grant-state-atomicity`:
  any change of mission or unit state between submit's awaiting re-read and the execution evidence record can leave
  a grant even though the subsequent submission is refused. The re-read and record do not share a conditional
  transaction. The leftover grant still authorizes learned probes only for this mission's exact frozen snapshot
  plus patch. It cannot reopen or submit a cancelled mission, whose status is `cancelled` and whose submission
  reply is `blocked-escalated`. For a still-open mission, such as when another submission takes the patch unit,
  the leftover grant lets a retry of that exact patch skip the grant dialog once the unit waits again.
  The grant can be seen in the venture's saved `execution.allowed` evidence through the Python store interface;
  mission status shows the waiting state rather than the grant. There is no patch-grant revoke interface.
  Evidence: `tests/_review_wlearnfu3r1/cases/test_fu3r1_grant_atomicity.py::test_a_cancel_between_the_awaiting_reread_and_the_record_leaves_no_grant[cancel]`.
  Open-mission evidence: `tests/_review_wlearnfu3r2/cases/test_fu3r2_grant_window.py::test_a_unit_taken_between_the_reread_and_the_record_leaves_no_grant[taken]`.
- `limit-wlearn-fu3r1-grant-withdrawal`: A runtime failure after the execution evidence
  record and before an attempt opens can leave a grant for a submission that never happened. Evidence is append-only;
  the current grant and submission interfaces have no clean withdrawal transaction. Grant and attempt atomicity
  remains open. Evidence: `tests/_review_wlearnfu3r1/cases/test_fu3r1_grant_atomicity.py::test_a_runtime_failure_after_the_record_leaves_no_grant`.
  For a still-open mission, the leftover grant lets a retry of the same captured patch skip the grant dialog and
  authorizes learned probes for that mission's exact frozen snapshot plus patch, while mission status shows the
  waiting state rather than the grant and no patch-grant revoke interface exists.
  Follow-up (after 0.5.0): append a "withdrawn" evidence record when a runtime failure is caught.
- `limit-wlearn-fu3r2-unreadable-called-changed`:
  a captured file that is only unreadable at the record step is refused with
  "The working tree changed after its patch was captured" wording, even when
  its bytes have not changed. Nothing is granted or submitted. The guarantee that a completed submission never calls an unchanged tree changed covers the completed
  submission only; this earlier refusal can still call an unreadable tree changed.
  Evidence: `tests/_review_wlearnfu3r2/cases/test_fu3r2_refusal_replies.py::test_a_captured_file_unreadable_before_the_record_is_not_called_a_change`.

- `limit-template-provenance-question`: A template dumped with its internal provenance field is refused before a question is delivered.
- `limit-question-timeout-accounting`: A question timeout can finish before its full deadline is recorded.
- `limit-real-review-question-delivery`: A real differential review can finish without delivering its question.
- `limit-reply-validation-deadline`: In-process code returning a bytes subclass can stall reply validation and hold Stop beyond its deadline.
- `limit-multi-input-review-experiment`: A differential review with multiple input cases can spend more than one experiment.
- `limit-multi-input-headless-experiment`: A differential review without a workflow frame can also spend more than one experiment for multiple input cases.
- `limit-refused-planned-continuation`: A refused Stop can retain a planned continuation while its spent-slot count stays zero. No continuation is authorized by that field.

- `review-l4#3`: Through the plain Codex caller, a Codex usage limit during confirmation ends as a failed case and
  can spend an evaluation. The loop's watched Codex reads the limit and waits.
- `review-frzfu4#2`: A later pass that sent nothing can record an earlier refusal again and pause the loop again (a
  false pause). (repair landed, not re-checked)
- `review-frzfu4#3`: If writing a provider-limit note fails with an unexpected error, the limit is lost and one more
  request is sent into it. (closed by an independent test run, 2026-12-02;
  test: `tests/limits/test_loop_stop.py::test_provider_limit_precedes_its_optional_note`)
- `review-frzfu4#4`: An interrupt that lands while a pause is written on a failing tick can leave neither a pause nor
  a stop on disk (narrowed race). (repair landed, not re-checked)
- `review-frzfu4#5`: A file swapped for a folder between two reads is left out of the frozen-file listing, with no
  error, until the next reading (race). (repair landed, not re-checked)
- `review-frzfu4#6`: A folder swapped for a junction during the walk is followed, so a file from outside the root can
  be pinned (race). (repair landed, not re-checked)
- `review-refufu2r1#2`: Two spellings of the same input path collide while the private copy is built, so a valid
  request fails with FileExistsError before anything starts. (repair landed, not re-checked)
- `review-refufu2r3#2`: Private-copy cleanup checks a folder's identity and then deletes by name, so a folder swapped
  in between by a program running as the same user is deleted.
- `review-refufu2r4#2`: A reply whose outcome is unknown is recorded as a classifier refusal and pauses the loop; the
  same inputs are later described as refused. (closed by an independent test run, 2026-12-02;
  test: `tests/limits/test_loop_stop.py::test_unknown_outcome_has_its_own_latch_record_and_replay_words`)
- `review-refufu2r4#3`: The test guarding admission outside the lock names two facts and would not notice a third
  fact read outside the lock. (repair landed, not re-checked)
- `review-wksfu2#3`: An error raised while a usage callback's exception is rendered escapes the unread-account
  handling.
- `review-wksfu2#8`: A process status that cannot be rendered escapes the refusal reader as a RuntimeError.
- `review-wksfu2#9`: A process exception that cannot be rendered escapes the refusal reader as a RuntimeError.
- `review-wksfu2#12`: An error rendering a reservation callback escapes budget-refusal handling as a RuntimeError.
- `review-wksfu4#2`: A charge that another meter on the same file settles after a reading was taken is counted
  inside that reading (110 of 100); it needs a second process or meter. (closed in 0.5.0: a charge counts inside a reading only when the reading's capture was announced as it was taken (the loop's
  account reader does so; a caller's own reader calls `meter.tell`), bound to that one snapshot and to the settlement
  position its own fetch took before asking the account. Review 3's three candidates reproduced and are fixed: a figure
  kept through a reply with no week keeps its snapshot; overlapping fetches each keep their own position; two openers
  of an older table both migrate it. A callback's reading heard of only as it is delivered stays additive, high, never
  low. Tests: `tests/limits/test_loop_stop.py::test_capture_belongs_to_one_snapshot`,
  `test_capture_requires_an_unchanged_settlement_position`, `test_a_retained_exact_figure_keeps_its_capture`,
  `test_each_fetch_announces_with_its_own_settlement_position`,
  `test_two_openers_of_an_old_provenance_table_both_migrate`)
- `review-wksfu4#3`: The meter and the reader decide separately whether a figure with no reset time still stands, so
  the meter can refuse until a re-read the reader never makes. (repair landed, not re-checked)
- `review-wksfu4#4`: Amounts that overflow the exact sum raise OverflowError on every later reservation and reading,
  and the append-only ledger never clears it. (repair landed, not re-checked)
- `review-wksfu4#5`: One reservation reads the account twice, decides on the first reading and records the second.
  (closed by an independent test run, 2026-12-02;
  test: `tests/limits/test_loop_stop.py::test_one_reservation_decides_on_the_reading_it_records`)
- `review-wksfu4#6`: A reading stamped at the largest representable time makes every later look at that provider
  raise. (repair landed, not re-checked)
- `review-lr4#1`: A wrapped strategy's measured winner is counted as not kept, so the diagnosis can name tuning as
  the bottleneck when selection is.
- `review-lr4#2`: An exception during selection erases the candidates already raced, so the count reads zero.
- `review-lr4#3`: Generated strategies with the same name overwrite each other's counts.
- `review-lr4#4`: A refused later proposal hides the count of a valid earlier proposal.
- `review-maskfu2r1#4`: In the meta-harness coding check, a folder whose name ends in a dot, beside one without
  the dot, can make the mutation check read the wrong file version. (closed by an independent test run, 2026-12-02;
  test: `tests/limits/test_loop_stop.py::test_mutation_check_reads_only_the_listed_file`)
- `limit-record-tuple`: A test-run record handed to the reviewer loop in memory with a tuple where JSON has a list
  reads as valid; records that arrive as JSON cannot carry one.
- `limit-import-contract-stop-review`: Closed in 0.5.0: reviewed, enforced, identity_of and bound live in
  g6.mcp.review_standard, which never reaches g6.mcp.consent or the meta-harness, and the completion loop's Stop review
  imports that module. g6.mcp.behaviour names the four as its own, so its callers and the MCP tools are unchanged. The
  import-layer contract "the meta-harness is a layer on top" now holds with no exception for the Stop review, and a
  planted import of g6.mcp.consent into g6.mcp.review_standard breaks it. Pinned by
  `tests/metaharness/test_phase0_guardrails.py::test_the_stop_review_keeps_the_layer_with_no_exception_of_its_own`
  and, through the Stop hook,
  `tests/harness/test_completion_stop_default_review.py::test_the_stop_review_runs_the_functions_the_behaviour_tool_names`.
- `limit-import-improvement`: The between-round improvement step (g6.harness.improvement, a draft in 0.5.0) imports
  the meta-harness's API, schema, store and surface to read enrolment, the profile head and the judging digest and to
  build its workflow objects. The import-layer contract names these four edges as exceptions. Moving them behind an
  interface the meta-harness registers needs a stated result for a call made before that registration, so it is
  planned rather than done.

## Stopping and starting the loop (7)

- `review-cfufu2r1#1`: A stop reason that cannot be written can abort every stop write and leave the start live.
  (closed by an independent test run, 2026-12-02, and through the MCP tools in 0.5.0,
  2026-12-06: a stop made while a start's dialog is open, or while the start holds its locks, stands and starts
  nothing; tests: `tests/limits/test_loop_stop.py::test_stop_reason_cannot_keep_an_approved_start_live`,
  `tests/limits/test_loop_stop_mcp.py`)
- `review-stopfu4#2`: Printing a stop reason the terminal cannot show can replace the stop code with CANNOT_OPEN;
  the run still ends.
- `review-stopfu4#3`: Refusing a start with an invalid name changes the records and revokes an existing start.
- `review-stopfu4#4`: When the client's start dialog fails, the refusal leaves out that the stop file could not be
  read; the start stays refused.
- `rc030-mustclose#improve-stop`: A self-improvement runner enrolled on a network share by an earlier version cannot
  be stopped over MCP. Write its `STOP` file locally instead.
- `rc030-mustclose#stop-rereview`: Once the Stop hook's default model-free review has checked a patch, adding the
  reviewer line to the key file does not review that same patch again; the reviewer loop starts with the next change.
- `limit-stop-rereview-after-boundary`: Closed in 0.5.0: a patch the Stop hook's model-free review read while no
  operating-system boundary could confine tests is reviewed again, once, when a later Stop finds the boundary back
  and the patch unchanged. The loop's state names that read (`reviewed_unconfined`); a state 0.4.0 wrote has no
  such name and answers as before, and so do a boundary still missing, a changed patch and a patch first read with
  a boundary. Checked through the Stop hook with a stand-in boundary: before the fix a later Stop of the same turn
  answered that the loop had already ended, and one after a hook cut short in the loop's last step that a review
  had already read the patch; a Stop after a new prompt already reviewed it again. Pinned by
  `tests/harness/test_stop_rereview_after_boundary.py::test_a_patch_read_without_a_boundary_is_reviewed_again_once_when_the_boundary_returns` and
  `tests/harness/test_stop_rereview_after_boundary.py::test_a_hook_cut_short_after_an_unconfined_read_reviews_the_patch_again_once_the_boundary_returns`.
  No run with a real boundary lost and regained was made.

## Consent and cloud model calls (11)

- `limit-catalogue-unshared-extensions`: A component catalogue reply leaves out every installed extension the person
  has not shared with the calling client's provider, and does not say that anything was left out. A refusal code such
  as `G6_E_CLOUD_CONSENT_REQUIRED` would itself reveal that a hidden extension exists. Shipped components are always
  listed. Pinned by `tests/s16r1/test_roots.py::test_catalogue_refusal_keeps_only_shipped_results`.

- `review-mvp-consent#2`: The native urllib send route is resolved twice, so code in G6's process can make a route
  other than the one checked send the request.
- `review-mvp-consent#3`: A host hook running in G6's process can rewrite a request after consent recorded it, so
  the record shows the earlier request.
- `limit-runtime-lookup-order`: On a machine without the Claude Code or Codex program, an ungranted agent run says
  the program is missing, not that consent is needed. Nothing is sent either way.
- `limit-nested-send-wait`: A send made on another thread from inside an admitted send waits for that send's
  admission to end.
- `limit-observer-threads`: Admission and refusals reach threads and thread-pool tasks a backend starts during a
  call. They do not reach threads started with `_thread.start_new_thread`, threads already running, pool
  initializers, future callbacks, or tasks given to other kinds of executor.
- `limit-double-send`: A sender in G6's process that sends twice from one frame, the first refused and the second
  raising a new error, reads that error back to its second send, so the refused request is not the one barred.
- `limit-first-review-withheld`: The first review of a repository G6 has not seen before is withheld when the agent
  polls for it, until the person shares the repository in the dialog. The review then has to run again.
- `limit-consent-surrogate`: A model reply value that holds half of a UTF-16 character is refused
  (`blocked-escalated`), not returned. (fix needs a certificate-bound file)
- `limit-consent-held-target`: On Windows, a reader that holds a retained file open while it is published ends the
  run as unreadable or as a failed review. Nothing is sent. (fix needs a certificate-bound file)
- `limit-consent-library-recursion`: A model reply nested past Python's recursion limit raises a plain RecursionError
  to library code that catches only G6's model errors (bundles, agents), instead of a G6 refusal code. It fails
  closed: nothing is sent. (fix needs a certificate-bound file)

## Model overrides, `g6_agentic_run` (7)

- `review-agk3#L`: The host caller allows one session per override call and refuses a Retry-After over one second
  instead of waiting.
- `review-kf2r1#3`: A pending override reachable from its responder stays in memory until it leaves the 256-entry
  seal table.
- `review-kf2r1#4`: Named tuples and other tuple subclasses that `g6.invoke` accepts are refused for overrides.
- `review-kf2r2#3`: Swapping a bound method's owner, or changing a closure's container in place after prepare, is not
  caught (Python callers in G6's process).
- `review-kf2r3#1`: A function held in a default value, a dictionary value or a partial's arguments can be swapped
  after prepare and then run (Python callers in G6's process).
- `review-kf2r3#4`: Code in G6's process can reach and rewrite an override's seal through the garbage collector;
  module globals are not pinned either.
- `review-kfu1#6`: A proxy variable set in the person's own process between the last check and the connection could
  send a loopback request off the machine (in-process race).

## Allowances and the status line (11)

- `limit-meter-row-missing-fields`: A review meter row missing `runs`, `seconds`, `max_requests` or `max_runs` still reads as in effect. The writer check from 0.4.0 covers only `requests` and `max_seconds`.

- `review-allow1#1`: A profile name that starts with a hyphen stops the status-line renderer from starting.
- `review-allow1#4`: Writing to a stalled observer can delay the renderer past its time budget.
- `review-allow1#6`: Under PowerShell, the renderer's own exit code is replaced by 1.
- `review-allow2#2`: A renderer exit code of 2^31 or more is reported as 4294967295.
- `review-allow2#3`: After the clock is set back, a reading dated ahead outranks every current observation, and a
  later figure is discarded. (closed by an independent test run, 2026-12-02;
  test: `tests/limits/test_loop_stop.py::test_future_allowance_does_not_outrank_a_current_observation`)
- `review-allow2#4`: An interpreter in a folder whose name has a typographic quote passes the preview, but the
  installed PowerShell command does not parse and the renderer never starts. (repair landed, not re-checked)
- `review-allow2#5`: With the interpreter removed, the PowerShell form exits 0 with nothing rendered. (repair landed,
  not re-checked)
- `review-allow2#6`: The tests guarding the observer list spellings and this platform's branch only, so a changed
  copy can still pass them. (repair landed, not re-checked)
- `limit-wire-json-nesting`: The standard JSON parser's genuine nesting bound remains. Beyond that bound, install
  refuses up front and names the depth.
- `limit-wire-older-receipts`: Older receipts without raw original source bytes can reconstruct only the owned
  statusLine value, while preserving every surrounding current byte. With an older receipt, remove restores only
  the owned statusLine value and keeps all other current bytes.

## Context Engine, `g6_knowledge_*` (27)

All but the last are (repair landed, not re-checked), except the 14 rows marked Closed: 0.5.0 re-checked those with a test on the 0.4.0 tip, and closed the late-withdrawal and incomplete-search classes
its third review left unrun.

- `review-s12a#5`: An interrupted complete deletion can never finish: deleted text stays in the index and nothing
  more can be added.
- `review-s12a#6`: A snapshot of an expired source can still be reconstructed.
  Closed: an expired source's snapshot is unavailable; the unexpired control reconstructs exactly. Pin
  `tests/limits/test_context_engine.py::test_s12a_6_snapshot_honours_expiry`.
- `review-s12a#7`: A credential folder (`.git`, `.ssh`, `.claude`, `.aws`, `.g6`, `.codex`), or a folder inside one,
  named as the folder to add is walked and hashed.
  Closed: a credential folder, or a folder inside one, is refused before anything under it is read. Pin
  `tests/limits/test_context_engine.py::test_s12a_7_credential_root_is_never_read`.
- `review-s12a#8`: Passages the caller may not use can fill the candidate window, so a usable source's matches come
  back as none.
  Closed: revoked or ungranted sources cannot fill the window, and a source withdrawn while a search runs is searched
  again without it, so it neither orders nor counts the rest. Pins
  `tests/limits/test_context_engine.py::test_s12a_8_hidden_sources_do_not_fill_the_window`,
  `tests/limits/test_context_engine_050.py::test_p5_withdrawn_source_does_not_order_or_count_visible_passages`.
- `review-s12a#9`: A file that became an offline placeholder after indexing is opened again by search and fetch.
- `review-s12a#10`: A commit refused with "nothing was indexed" leaves staged passages and audit copies behind.
  Closed: a refused commit removes its staging, audit copies and listing, or queues them for checked removal. Pin
  `tests/limits/test_context_engine.py::test_s12a_10_refused_commit_removes_staging_and_audit_copies`.
- `review-s12a#11`: A snapshot stops reconstructing exactly after two unrelated publications.
  Closed: a snapshot keeps its rendering inputs through unrelated publications and rebuilds exactly. Pin
  `tests/limits/test_context_engine.py::test_s12a_11_snapshot_rebuilds_exactly_after_membership_pruning`.
- `review-s12a#12`: Engine errors other than G6's refusals (a non-Unicode file name, a full disk) reach the client as
  "Invalid tool call" with no G6 error code.
- `review-s12a#13`: Listings from declined or uncommitted previews are never removed, and survive complete deletion.
  Closed: a declined preview and a complete deletion remove the folder's listings. Pins
  `tests/limits/test_context_engine.py::test_s12a_13_declined_preview_removes_listing` (over MCP),
  `tests/limits/test_context_engine.py::test_s12a_13_s12b_6_complete_deletion_removes_all_listings`.
- `review-s12a#14`: Built-in ignored folders are matched case-sensitively, so `NODE_MODULES` is walked.
- `review-s12b#6`: A complete deletion gives its receipt while a saved context, a preview listing or a job record can
  still hold the source's text or file names.
  Closed: the receipt follows removal of saved contexts (recorded or not), listings and job records of unread names.
  Pins `tests/limits/test_context_engine.py::test_s12b_6_deletion_finds_unrecorded_contexts`,
  `tests/limits/test_context_engine.py::test_s12b_6_deletion_removes_job_unread_names`.
- `review-s12b#7`: A failed refresh leaves the audit copy it wrote; a refused commit leaves a listing it could not
  remove.
  Closed: a failed refresh removes only the audit copies it wrote; a refused listing goes through durable removal. Pins
  `tests/limits/test_context_engine.py::test_s12b_7_failed_refresh_removes_only_its_new_audit_copies`,
  `tests/limits/test_context_engine.py::test_s12b_7_refused_listing_uses_durable_removal`.
- `review-s12b#8`: A complete deletion can remove the index of a generation published meanwhile, so later searches
  answer empty; a refresh can publish over a source added while it ran.
- `review-s12b#9`: A refresh checks permission once, so a source revoked during it is indexed afterwards, and one
  completely deleted during it can reappear.
  Closed: a refresh asks again (registration and sharing) before each read, guards every write after it, and asks once
  more inside publication's transaction; a refused refresh keeps the earlier generation. Pins
  `tests/limits/test_context_engine.py::test_s12b_9_refresh_stop_between_reads_and_before_publication`,
  `tests/limits/test_context_engine.py::test_cer1_c1_publication_transaction`,
  `tests/limits/test_context_engine.py::test_cer1_c2_refresh_sharing_withdrawal`. Known limit (D1, still true): a
  source read already past its check when the person withdraws finishes; its result is refused after the read and never
  published (`tests/_review_limce3/test_known_limit.py`).
- `review-s12b#10`: The graph build checks permission on one path of several.
  Closed: the graph build asks before every read and filters inside the graph and dependency transaction, with the
  destination's sharing when an MCP tool builds it; a traversal opens no further file once its source is withdrawn.
  Pins `tests/limits/test_context_engine.py::test_s12b_10_s12c_8_graph_checks_each_read_and_storage`,
  `tests/limits/test_context_engine.py::test_cer1_c6_graph_transaction`,
  `tests/limits/test_context_engine_050.py::test_p4_traversal_reads_no_file_after_withdrawal`.
- `review-s12b#11`: A search reply with no passage is bound to no source, so its counts and change denials for a
  shared source leave with no disclosure row.
  Closed: search, context, plan, passage and paths replies carry the producing call's own sources to MCP egress, so an
  empty reply's counts and denials are a logged disclosure, and a withdrawal after the search is refused there;
  in-process, such a withdrawal leaves no count, denial or earlier graph path of the source. Pins
  `tests/limits/test_context_engine.py::test_s12b_11_empty_search_discloses_counts_and_denials`,
  `tests/limits/test_context_engine.py::test_cer2_c3_empty_search_binding`,
  `tests/limits/test_context_engine_050.py::test_p1_p2_final_use_rechecks_counts_and_denials`,
  `tests/limits/test_context_engine_050.py::test_p3_planner_rechecks_earlier_graph_paths`.
- `review-s12b#12`: Changed passages can fill a small result window, so an intact note is never returned while the
  backend reports an answer.
  Closed: lexical search refills past the changed candidates until it finds enough intact matches or stops progressing;
  any route whose window still holds denied hits reports partial, and a planned search over such a route answers a need
  unknown, never missing. Pins
  `tests/limits/test_context_engine.py::test_s12b_12_changed_candidates_do_not_hide_intact_match`,
  `tests/limits/test_context_engine.py::test_cer4_c7_search_beyond_round_budget`,
  `tests/limits/test_context_engine_050.py::test_p6_over_mcp_an_incomplete_search_never_says_missing`.
- `review-s12c#5`: A saved pack that holds some but not all passages of a file is refused at once (false refusal).
- `review-s12c#6`: A pack can return a changed file's old text as intact (no MCP tool reads a pack; in-process callers
  only).
- `review-s12c#7`: An empty list of retrieval routes asks no backend and returns an empty result, read as no match.
- `review-s12c#8`: The graph build re-reads files of an expired source and keeps their file and heading names; search
  does not return them.
  Closed: an expired source contributes no graph read, node or edge. Pin
  `tests/limits/test_context_engine.py::test_s12b_10_s12c_8_graph_checks_each_read_and_storage`.
- `review-s12c#10`: A grant that names one passage gives its authority to every passage of that file version.
  Closed: a normative grant gives authority to the one passage it names. Pin
  `tests/limits/test_context_engine.py::test_s12c_10_authority_belongs_to_one_passage`.
- `review-s12c#14`: The test inventory of time-checked reads misses four functions that return source content.
- `review-s12c#15`: A negative `top_k` returns hits instead of being refused.
- `review-s12c#17`: A lexical backend that returned nothing cancels the fallback's vote (not reachable until the
  meaning route ships).
- `review-s12c#18`: A job that a stopped server left running is reported as running by a new server, with nothing
  doing the work.
- `review-rfu4#1`: A saved context pack nested deeper than the JSON decoder allows is not used, but the reply gives
  a plain decoding error instead of G6's usual refusal code.

## Workflow record, on by default (22)

- `limit-unreadable-session-binding`: An unreadable session binding file reads as "no such task".
  Narrowed in 0.5.1: a task that one of this project's approval locator bindings still names is a deletion target,
  so its deletion ends unfinished instead.
- `limit-unreadable-run-blocks-deletion`: Another task's unreadable run file blocks deleting the project, and no warning names the file.

The record is on by default; `G6_WORKFLOW_RECORD=off`, set where the server is registered, turns it off. Its view in
review replies stays off unless the person names a level in `G6_WORKFLOW_VIEW` or sets `G6_WORKFLOW_RECORD=on`.

- `review-mvp-s17#1`: A feedback write can finish after its store was cleared but before deletion returns.
- `review-mvp-s17#2`: The writer inventory test still passes against a copied package that adds a writer it has not
  seen.
- `review-mvp-s17#3`: Feedback recorded by task alone cannot be deleted by task once its chain is unreadable.
- `review-mvp-s17#4`: Receipt totals count files plus entries removed from files that remain, as the published policy
  says.
- `review-s17a#3` (closed in 0.5.0): Event, annotation, receipt, feedback and decision readers, the card, the
  inspection export, RECORD.md and the export reply skip entries past their period; a chained file in use stays
  whole on disk under policy v6. Run identity uses checked internal opening bindings without publishing them;
  fresh corrections keep their export shells. Damaged annotations never erase a valid run's measurements on the
  card, the inspection export or RECORD.md: they are named as missing. Correction-file replays are idempotent
  across processes and after whole-store expiry (a digest-only `corrections.json.head` checkpoint that lives and
  is deleted with `corrections.json`), and an expired dismissal is never renewed. Pinned by
  `tests/limits/test_workflow_record.py`, `test_workflow_record_repair2.py`, `test_workflow_annotation_damage.py`,
  `test_workflow_correction_replay.py`, `test_workflow_export_snapshot.py` and, through `g6_workflow_export`,
  `test_workflow_record_surfaces.py`.
- `limit-workflow-export-snapshot` (WF1-C6): An export is a snapshot dated when it was made and keeps its own
  30-day life, so it can show an event for up to 30 days after that event expires. A new export applies entry
  retention when generated. Its regression test records this limit with a strict xfail.
- `limit-workflow-correction-checkpoint`: A decision or feedback correction whose write stopped part-way stays
  pending in the replay checkpoint, and later decision or feedback corrections are refused until the project's
  record is deleted; the checkpoint also refuses new choices once it reaches the corrections size cap. Both fail
  closed: no choice is applied twice and no expired dismissal is renewed.
- `review-s17a#4` (closed in 0.5.0): A loop span whose beginning G6 did not clock is recorded as missing, never as
  0.0 seconds; a caller-measured review duration is kept. Pinned by
  `tests/limits/test_workflow_record.py::test_unmeasured_first_step_and_later_steps_never_report_a_partial_span`
  and, through the Stop hook, `tests/limits/test_workflow_record_surfaces.py`.
- `review-s17a#5` (closed in 0.5.0): G6's own cost reads a real zero only for counters a recorded run observes;
  without a recorded run, or without an observation channel (provider calls and retries, wall time, unclocked G6
  time), the value is missing and named, never 0. A resumed or retained run without a measured span keeps the
  wall total missing. Unmeasured costs read `not measured (<fields>)`; mixed costs keep `; not measured: <fields>`.
  Pinned by `tests/limits/test_workflow_record.py::test_missing_counters_are_not_shown_as_zero` and its controls,
  `test_workflow_resumed_wall.py` and `test_workflow_record_surfaces.py`.
- `review-s17a#6` (closed in 0.5.0): A `report_returned` event is written once per report actually returned
  (keyed by the report text's digest), never for a stop with no report; an ended session replayed by a later
  Stop hook or MCP step adds no report and no resume. Pinned by
  `tests/limits/test_workflow_record.py::test_real_mcp_loop_boundary_records_only_new_reports` and, through the
  Stop hook, `tests/limits/test_workflow_record_surfaces.py`.
- `review-s17a#7`: The admitted level in `decisions.json` is taken on the file's word; the running code uses its own
  constant, and a test pins the shipped file.
- `review-s17a#8`: The slice gate reads a placeholder as an answer once another word stands beside it (repository
  tooling).
- `limit-export-opaque-source`: A withheld `g6_workflow_export` reply names its source only by a hash, and granting
  that hash does not release the reply. It fails closed: nothing is shared.
- `limit-no-g6-record`: 0.3.0 shows the card at done and an export writes `RECORD.md`, but there is no read-only
  `g6_record` tool for an agent to read a session's events back over MCP. It is planned for 0.3.1.
- `limit-card-withheld-over-mcp`: In an MCP reply, the card at done reads the workflow record only once the person
  has granted the `workflow:<project>` source to that client's provider. Until then it says the record is withheld
  and gives no counts. It fails closed: nothing is shared.
- `limit-card-collection-repair`: A repair that changes a product value from which a test's own parameters are
  built at collection counts as a new check, not a repair, so the card at done reports fewer repairs than were made.
- `review-w4b4#1`: If two prompt hooks of one session overlap and the older one binds last, the session's current
  task points at the older task, so later MCP review entries are recorded under it. Clients that handle one prompt at
  a time do not overlap their prompt hooks.
- `review-w4b4#2`: A Stop that asks for a repair in a session with no accepted prompt binds the transcript's last
  prompt as the task, so later MCP review entries are recorded under a task no prompt hook accepted.
- `review-lcfu2r4#R4-2`: Deleting a project whose pre-upgrade record holds only receipts removes that folder, yet the
  reply says `removed: 0` and "Nothing was deleted." It says less was deleted, never more.
- `limit-session-observation-signals`: Narrowed in 0.5.0. In `src/g6/harness/session_frame.py`, `bind`, `bound`,
  `turn_close` and the allowance probe `_observation_allowed` let `ExecutionInterrupted` and `ContainmentFailure`
  through. Ordinary observation failures remain missing data. A host stop or unconfirmed process cleanup raised
  inside these handlers is raised immediately, including a stop control that cannot be read once and would then
  read as not stopped. The Stop hook ends on a signal raised while binding as on its own work's: one line naming
  the signal, exit 1, and no review run after a cleanup G6 could not confirm. Pinned by
  `tests/harness/test_session_observation_signals.py::test_the_stop_hook_ends_on_a_signal_raised_while_it_binds_its_record` and
  `tests/harness/test_session_observation_signals.py::test_bind_lets_a_stop_and_a_containment_failure_through`.
  The other handlers are pinned in the same file by `test_bound_raises_a_stop_and_a_containment_failure`,
  `test_turn_close_raises_a_stop_and_a_containment_failure`,
  `test_the_allowance_probe_raises_a_signal_and_the_next_checkpoint_raises_it_again` (each for stop and containment),
  and `test_the_allowance_probe_raises_a_stop_whose_control_could_not_be_read_once`; the candidate's
  `tests/harness/test_execution_signals_pass4.py::test_an_optional_observation_never_turns_a_host_signal_into_missing`
  also pins the probe's propagation.
  Still open at callers: the prompt and tool hooks catch what `bind` lets through where they start their observer,
  as a prompt's task is written after it (prompt retention is pinned by
  `tests/harness/test_session_observation_signals.py::test_the_prompt_hook_keeps_the_persons_prompt_when_binding_raises_a_signal`).
  The MCP observer catches what `bound` raises before dispatch; the Stop hook catches what `turn_close` raises
  after making its reply. Those caller catches are checked in the code, not pinned by the handler tests above.
  The hooks and MCP observer run outside any process window, so no enclosing stop control reaches these handlers
  and a failed cleanup from their git commands has no enclosing window to retain it; the review's own windows
  have no stop control. Not checked: observations inside work run through the workforce Door, whose window polls
  a stop control, and any end-to-end run.

## Tool routing, the skill and the routing instrument (27)

The routing instrument under `validation/routing` ships in the repository and has not run a trial. Every line here
except `review-split3#pbr` and the three `review-mvp-s14` lines is (repair landed, not re-checked).

- `review-split3#pbr`: Without a model, lexical selection no longer offers the earlier top route for 10 reviewer
  tasks.
- `review-s14a#4`: The server scan finds MCP servers by the spelled name `FastMCP`, so an import alias, a subclass,
  the low-level server or a second construction is not seen.
- `review-s14a#5`: Stale tool names are caught only with a `g6_` or `metaharness_` prefix, so the separate
  abstraction server's tools are outside the check.
- `review-s14a#6`: The operation inventory is each component's own reply, not the operations its typed input accepts.
- `review-s14a#7`: The routing manifest decides what a route's own section is, so one section can own every mention.
- `review-s14a#9`: The routing manifest sets the ceiling its own version entries are checked against.
- `review-s14a#11`: The dialog word list is six hand-kept words, not the dialogs' fields.
- `review-s14b#11`: The server scan resolves names against four spelled module names.
- `review-s14b#12`: The stale-name check for the second server reads one file and one written form.
- `review-s14b#13`: Operations are checked against the typed input only where it is a plain literal; three shipped
  components rest on their own reply.
- `review-s14b#14`: Two routing checks decide by different rules whether text names a tool.
- `review-s14b#16`: The guidance checks read neither the tool descriptions nor the second server's instructions.
- `review-s14b#18`: The behaviour form's fields are read from a variable by its name.
- `review-mvp-s14#1`: In the instrument, a strategy that never ran can earn a successful trial using only appendable
  files.
- `review-mvp-s14#2`: In the instrument, authentic reply bytes can be graded again against another case's kept
  oracle.
- `review-mvp-s14#3`: The instrument's audit authenticates neither the split nor the critical-case flag.
- `review-s14a#3`: The pin of model-calling runners skips folders named `fixtures`, and two worked-example runners
  build a model caller outside it.
- `review-s14a#10`: A route's digest leaves out what the route says.
- `review-s14a#12`: The trial server cannot run what one positive review task expects, so a correct agent cannot
  complete it.
- `review-s14a#13`: Withholding a tool from the second trial server removes it from the product's own server object
  in the same process.
- `review-s14b#4`: The release reading can read pass for a report with unattributed rows or loosened bars (in-process
  calls).
- `review-s14b#6`: The event-log digest names bytes deleted with the session's temporary folder.
- `review-s14b#7`: Parts of the installed skill and `g6_help`'s text are in no digest.
- `review-s14b#8`: The trial home copies consent events without their checkpoint, so trial servers read every source
  as not granted.
- `review-s14b#9`: One G6 home serves every session of a run and its repeats.
- `review-s14b#15`: A session that ran can leave no row, and the cohort can then be started again.
- `review-s14b#17`: A trial server imports whichever G6 the interpreter has installed, and no transcript says which.

## Refusals, repair hints and the MCP transport (17)

- `review-wrp1#6`: A call the MCP framework refuses on type validation, before the tool runs, carries no repair
  block.
- `review-wrpfu1#3`: Exit can wait up to 10 seconds for the repair-log writer, and rows still queued when it gives up
  are lost without being counted.
- `review-wrpfu2#3`: A repair-log row dropped at the lock limit in a short-lived process is missing from another
  process's repair statistics.
- `review-wrpfu2r4#2`: A component value with a custom serializer is refused rather than returned (the fix for this
  finding is the refusal).
- `review-sel4#8`: The action gate's fill hint fills only what its next step names, not the act the gate covers (by
  design).
- `review-reply4#4`: Caller JSON nested too deep for the decoder does not get the input-refusal envelope in
  `g6_invoke`, `g6_compose` and two meta-harness tools.
- `review-reply4#5`: The decoder census misses two modules that decode JSON another way.
- `review-wcfu4r4#1`: When standard input is wrapped with `newline=""` and its text ends in a carriage return, G6's
  input cache refuses it.
- `review-wcfu4r4#2`: An interrupt at the moment the input placeholder file is opened leaks a file descriptor and its
  temporary name.
- `review-wcfu4r4#3`: When standard input is a regular file that G6 refuses, the refusal loses the record of earlier
  line ends.
- `limit-collection-compile-decoder`: The confined child that compiles a test collection reads its parent's JSON
  request with the plain JSON decoder. A request past the decoder's limits ends the child, and the parent reads that
  as a failed collection.
- `limit-source-reader-valueerror`: The certified components' source-record readers report a record nested past the
  JSON decoder's limits as a plain ValueError, not as a JSON decoding error, so a handler that catches only decoding
  errors does not turn it into G6's refusal. (fix needs a certificate-bound file)
- `limit-refused-request-id`: A refused reply can carry an empty `request_id`.
- `limit-wfb-middleware-failure-labelled-invalid`: During a valid call, an internal ValidationError (or a ToolError
  caused by one) from middleware or the observer, other than G6's consent step, is answered as the framework's
  "Invalid tool call", with no code or envelope, instead of the measured internal-error envelope. The call is
  refused either way; only the label is wrong. This is pre-existing in `src/g6/mcp/wire.py`'s type-based exemption.
- `limit-wfb-prepare-fallback-masked`: If the transport's prepare step fails permanently, the fallback's second
  prepare failure escapes and the client sees a masked "Invalid tool call". Nothing private leaks.
- `limit-wfb-roots-callback-no-deadline`: `src/g6/mcp/cloud_consent.py` awaits the client's list_roots answer with no
  deadline, so a call waits until the client answers; only that client's own call is held. Fix or restart the client
  so it answers; G6 has no setting or command to put a deadline on this wait.
- `limit-wfb-alias-defaults-remeasured`: Tools registered under an alias can have their expanded defaults
  measured again, so a call can be refused even when the caller's arguments fit the size limit.

## Setup and first-use hints (13)

- `limit-statusline-save-race`: During status-line installation, rollback or removal, another program can save
  settings after G6's final check and before G6 replaces the file. That save can be overwritten.
- `limit-statusline-doctor-recovery`: Recovery of settings replaced before the installation receipt is written remains a known limit for 0.5.0. Doctor attempts locked journal recovery, but evidence it cannot validate is preserved and requires the
  reported manual step. Do not assume every interrupted installation will acquire a receipt automatically.
- `limit-statusline-crash-tempfile`: A crash during a status-line write can leave a temporary file. Journal-named
  staging lives under G6_HOME/tmp/statusline and successful recovery cleans the staging it owns; unbound staging
  or refused recovery can leave files for manual inspection. Complete crash cleanup remains a known limit for 0.5.0.
- `limit-statusline-overlapping-aliases`: Overlapping status-line installations through different names for the
  same configuration folder remain a known limit for 0.5.0. Directory-identity locks and generation checks refuse
  stale installers; a refused overlap can require inspection of the retained installation evidence before retrying.
- `limit-statusline-legacy-migration-crash`: A crash while migrating an old status-line removal receipt remains a
  known limit for 0.5.0. Migration journals retirement steps, but interrupted or unprovable evidence can require
  manual inspection. Legacy receipts without an installed-value snapshot are refused before migration or removal;
  G6 preserves the receipt and current settings, including a user-edited wrapper, rather than inferring ownership.

- `review-ent1#11`: There is no first-call hint outside a git repository that has a commit.
- `review-ent2#6` (closed in 0.5.0): Accepting the `AGENTS.md` rewrite lost the file's hidden attribute and access
  control list. On Windows setup now gives the new file the old one's owner, group, access list and hidden
  attribute and reads them back, or leaves the file as it was and says why (`tests/limits/test_setup_distill.py`).
- `review-ent4#3`: Accepting the `AGENTS.md` rewrite does not keep NTFS alternate data streams, mode or other
  attributes.
- `review-ent4#1d`: A valid G6 block after a code fence G6 cannot read for certain is refused, never rewritten.
- `review-ent4#2`: If setup's temporary file became a read-only hard link, setup leaves it read-only and names it.
- `review-ent4#5a`: An operation that raises over MCP gives the transport's masked error, not a labelled G6
  envelope.
- `review-entfu1#3`: Another program writing in the Codex folder between setup's two calls on its temporary file can
  race its removal.
- `review-entfu4#3`: Output written below Python during `g6 invoke` (direct writes to the console, C extensions,
  child processes) is not captured.

## Paths and storage (12)

- `limit-ledger-growth-after-size-check`: A ledger file that grows after its size check can be read past the
  size limit. (fix needs a certificate-bound file)

- `limit-no-home-directory`: In 0.5.0, G6 needs `G6_HOME` or a resolvable user home. With neither (including
  empty or home-relative `G6_HOME`), importing `g6` raises `RuntimeError: Could not determine home directory.`
  from the home lookup instead of returning a coded refusal. This is core start-up behaviour before the research
  component runs; `core/keys.py` is certificate-bound. Pinned by the 18 strict RuntimeError xfails in
  `tests/_review_rescompfu1/test_adversarial.py::test_missing_default_home_is_storage_refusal`, with these parameter IDs:
  `echa_verify_ledger-unset-python`, `echa_verify_ledger-unset-mcp`,
  `echa_verify_ledger-empty-python`, `echa_verify_ledger-empty-mcp`,
  `echa_verify_ledger-home-relative-python`, `echa_verify_ledger-home-relative-mcp`,
  `echa_evaluate_claims-unset-python`, `echa_evaluate_claims-unset-mcp`,
  `echa_evaluate_claims-empty-python`, `echa_evaluate_claims-empty-mcp`,
  `echa_evaluate_claims-home-relative-python`, `echa_evaluate_claims-home-relative-mcp`,
  `echa_certificate_view-unset-python`, `echa_certificate_view-unset-mcp`,
  `echa_certificate_view-empty-python`, `echa_certificate_view-empty-mcp`,
  `echa_certificate_view-home-relative-python`, `echa_certificate_view-home-relative-mcp`.
  (fix needs a certificate-bound file)

- `review-stid2#1`: A declared root's own name is not checked; it is taken as the person's declaration.
- `review-stid2#4`: A path through an alias above the root is refused, never admitted.
- `review-stid3#f`: A hard link made between the walk and the read refuses the whole package.
- `review-stid4#2`: A rooted path with no drive letter is classified differently by different entry points. (fix
  needs a certificate-bound file)
- `review-sfu2#3`: A program running as the same user that swaps a folder during a write can make the write land
  outside the root.
- `review-sfu2#L4`: An outside file held open by another program is opened before it is refused.
- `review-sfu3#spelling`: A root declared through a junction, an 8.3 short name or another letter case is refused.
- `review-iss2#r4-2`: The rule for folders pending deletion assumes other file systems behave like the one it was
  built on.
- `review-hafx4#2`: A file whose name starts with `COM0` or `LPT0` (such as `COM0.py`) is refused as a Windows device
  name, although Windows and Linux can both hold such a file (a false refusal). (fix needs a certificate-bound file)
- `limit-store-journal-switch`: Two programs that open, at the same moment, a store file not yet in WAL mode (one G6
  did not make: G6 makes every store in WAL mode) can have the second refused with "database is locked" while the
  first switches the file's journal; opening again succeeds. Found by review 3 of the loop-stop limits. (fix needs a
  certificate-bound file)

## Component door, composition and the cognitive bridge (23)

- `review-pr8fu3r4#1`: An estimator's feature count is expanded into default feature names before the visit budget
  applies.
- `pr8fu4r1-offered#1`: A maker with no size contract runs once before its output's size is refused.
- `review-pr8fu4r3#7`: Releasing a pinned buffer runs an array subclass's own release code (Python 3.12).
- `review-pr8fu4r4#1`: The copier takes a whole collection before reading its size (16 to 32 MB before the refusal).
  (repair landed, not re-checked)
- `review-pr8fu4r4#2`: A declared bound spends the copier budget three to five times, so plans within the stated caps
  are refused. (repair landed, not re-checked)
- `review-pr8fu4r4#3`: Claim admission reads each model under its own budget. (repair landed, not re-checked)
- `review-pr8fu4r4#4`: Naming a refused type runs that class's own formatting code, or ends as AttributeError.
  (repair landed, not re-checked)
- `review-pr8fu4r4#5`: A Python caller passing a collection of the wrong kind gets AttributeError, not the boundary
  refusal. (repair landed, not re-checked)
- `review-pr8fu4r4#6`: An array of one-character items is refused where it converted before. (repair landed, not
  re-checked)
- `review-pr8fu4r4#7`: A model that grows between admission and the copy is copied and encoded once before the cap
  refuses it (in-process race). (repair landed, not re-checked)
- `review-pr8fu4r4#8`: A record type that declares slots cannot be made; no shipped record uses slots. (repair
  landed, not re-checked)
- `review-pr8fu5r1#1`: The documented plan size holds only for a model that is one long text; the binding limit is
  100,000 reaches per pass.
- `review-pr8fu5r1#2`: A claims or hypotheses list grown between admission and the copy is copied and encoded once
  before it is refused (in-process race).
- `review-pr8fu5r1#3`: A record type with slots under a base without them cannot be made.
- `review-pr8fu5r1#4`: A variant model of exactly 250,000 bytes with a non-default operation is refused by
  `compile`, though it compiles under the default operation.
- `review-pr8fu5r1#5`: Plain data where a record is due ends in AttributeError in four metacognition functions
  (Python callers only).
- `limit-navigator-copy`: The navigator copies a plan step's arguments before any size budget applies.
- `limit-record-id-subclass`: A record id that is a subclass of `str` stops evidence issuance as a whole instead of
  being refused alone. Nothing is issued.
- `limit-compose-typeerror`: Python's `compose()` raises a plain TypeError for a stage's `params` or `inputs` that is
  not a mapping; over MCP the same input is refused with `G6_E_INPUT_VALIDATION`.
- `limit-door-containers`: The checked door reads and corrects mappings, lists and tuples in an answer; a set, deque
  or dataclass passes as it is, so a `verified` word inside one is not corrected (the reply's own state still is).
- `limit-bytes-tool-names`: An agent tool call whose name or argument key is bytes, which only adapter code can
  pass, raises out of the gated call or fails as the tool runs.
- `limit-windows-confirmed-checks`: On the Windows machine the 0.3 line was tested on, confirmed behaviour checks
  ended `insufficient_evidence` or `not_run` in two test files, as they did before the line's changes; this has not
  been run on Linux.
- `limit-expose-certificate-bound-review-fix`: `g6_describe` still lists a check named `adjudication_at_tests`
  among the epistemic-integrity component's known failure modes, though no code registers that check any more. The
  line is in a file G6's evidence certificates cover, so the fix lands when the certificate is next issued.
  (fix needs a certificate-bound file)

## Distillation and the learning library (13)

- `limit-learning-import-capture-forgery`: Code running inside the collecting child process can read its nonce and process id and imitate a complete import capture. G6 does not detect that same-process forgery.

- `review-dfufu3r4#1`: After an interrupted restore, the reply can say recovery completed while G6's intent file is
  still on disk, so the next request is refused until it is cleared.
- `review-dfufu3r4#2` (closed in 0.5.0): A restore whose activation was already recorded could be answered as
  blocked, with no decision shown, when a later read failed. It now answers with its decision, `committed_steps`
  and `publication_committed` (`tests/limits/test_setup_distill.py`).
- `review-dfufu3r4#3`: A request that finishes an earlier deferred close and then cannot tidy up says its undo is
  incomplete about a refusal row that was already published.
- `review-dfufu3r4#4` (closed in 0.5.0): On the server's job path, a distillation that recorded its concept and then
  had a later write refused said it was blocked before any state change. It now names the rows it recorded in
  `committed_steps` (`tests/limits/test_setup_distill.py`).
- `review-dfufu3r4#5`: When no file can be written at all (a full disk), G6 cannot record a deferred close, and the
  reply still says recovery completed.
- `review-dfufu3r4#6`: After the first deferred close in a G6 home, every request opens the acceptance journal; while
  another program holds that file, failure intake is refused.
- `release-030#g6_distill_start`: `g6_distill_start` learns only from cases that carry the full case fields and that
  a confined oracle run labels; a record without them is refused (`G6_E_SYNTH_TRAINING_ONLY`), and proposing a
  concept needs a host model caller (`G6_E_SYNTH_NO_CALLER`).
- `release-030#g6_research_start`: `g6_research_start` refuses while research authority is off, the default, and
  while no host runner is attached (`G6_E_RESEARCH_AUTHORITY`, `G6_E_RESEARCH_HOST_REQUIRED`).
- `release-030#g6_simulate`: `g6_simulate` forecasts from G6's own import graph and recorded actions; with no
  earlier action of that kind, the forecast stays unknown.
- `limit-layer-learning-library`: The learning library (g6.distill) imports the meta-harness, and
  harness.library_review_gate reaches it lazily, so the import-layer contract names each of those edges as an
  exception. Moving the gate pieces below the layer is planned for 0.3.1.
- `limit-echa-field-fixture`: In the research evidence ledger, a receipt whose own fixture field names another
  fixture than its custody binding is refused (`NO_ENVIRONMENT`) and not counted, so a claim resting on it is
  inconclusive before any contamination is recorded. The 36 field-only cases of the contamination inventory, which
  expect that claim to be supported first, are marked as expected failures; rewriting them is planned for 0.3.1.
- `limit-crash-restore-windows`: The distill crash-kill test's restore case (kill after every durable step, then
  read and reply) runs on Linux CI only: on Windows its baseline child exceeds the 120 s step timeout on CI runners,
  so a Windows-only kill or restore defect would not be caught.

## Release copy checks, repository tooling (5)

- `limit-review-shallow-copy`: `copy.copy()` of a review object raises `TypeError`. It fails closed, and no G6 code copies a review this way.

- `review-copy4#2`: An unquoted Mermaid state label is refused as a prose claim (false refusal).
- `review-copy4#5`: A blank line hides later MkDocs extensions from the coverage guard.
- `review-copyfur1#2`: Copy after a sentence that ends in a single capital letter is read as one sentence with it,
  so independent copy can be refused along with the claim before it.
- `limit-ci-reviewer-evidence`: The reviewer-evidence folders (tests/_review_*) run in CI one folder per process and
  do not block CI in 0.3.0. Some hold platform-only probes. Each fix they reproduce has its own regression test in the
  main suite, which does block.

## Not yet measured

These are not findings; they are measurements that have not run or were too small to count, and no claim is made
from them:

- `release-030#routing-trials`: fresh-session routing trials, in which Claude Code and Codex meet tasks where G6
  could help without being told to call it. Before any session ran, the study's pins were re-recorded by dated
  amendments (2026-11-26, and 2026-11-27 for review) for the review, learn, question and workflow routes, and three
  development tasks were added for learn. No result changed, because none existed.
- `release-030#dogfood`: G6 used on ten patches from its own release work, by one person on one Windows machine
  (n=1 dogfooding, not a study). Before the one-time access grant, no review could run. With the grant, the bar of
  three catches was not met: G6 alone made one catch, on a branch deferred to 0.3.1, and with an agent's proposed
  checks one more, on code that ships. G6 alone also raised false alarms on correct patches: five from tests that
  fail only inside its Windows sandbox (`platform-windows-git`), and two that flagged test edits the change needed as
  weakened tests.
- `release-030#distill-study`: the three-arm distillation study (static checks, reflection only, compiled
  checks) on weakened tests. Two pilots stopped before a label could be read.

## Appendix A: deferred with 0.3.1

These findings belong to features that are not in 0.3.0. They ship with those features.

- **Template behaviour checks for methods (9):** `review-tmfu3r1#3`, `review-tmfu3r1#4`, `review-tmfu3r1#5`,
  `review-tmfu3r3#3`, `review-tmfu3r3#4`, `review-tmfu3r3#5`, `review-tmfu3r3#6`, `review-tmfu3r3#7`,
  `review-tmfu3r3#8`.
- **Typed completion-loop records and prompt reservations (6):** `review-wtffu4r4#1` to `review-wtffu4r4#6`. Not
  applicable to 0.5.0: the code they test is not in this release (different implementation). They belong to
  `claude/wire-typed-fu-4` (32c2c8a5: its completion storage, writer check and prompt reservation); 0.5.0's typed loop
  records are a separate change (494963c4), and the review-4 tests do not import at the 0.5.0 code.
- **Tool families and optional-dependency routing (1):** `review-rfu6r4#1`. Not applicable to 0.5.0: the code it
  tests is not in this release (different implementation). It belongs to `claude/wire-route-fu-6` (86de4df1, its
  `g6.mcp.dependencies`); 0.5.0's tool families (5e20a65a) do not include that module.
- **The record of which code each test depended on (1):** `review-evidfu3#5`. Still open in 0.5.0, where this code
  ships: `tests/_review_evidfu_3/test_graph.py::test_collection_graph_finishes[repeated_diamond]` still exceeds its
  8-second limit, because `class_order` (src/g6/harness/workflow/evidence.py:257-271) recomputes each base's order
  with no memoisation.
- **Learning from recorded outcomes (1, not measured):** `release-030#learning-loop`.
- **Model selection by meaning (1, must-close):** `review-wsemfu3#1`.
- **A model by default through the person's own sign-in (1, must-close):** `review-mdr3#sdk-retries`. Closed:
  G6's Anthropic clients are built with `max_retries=0` (src/g6/core/llm.py:578,
  src/g6/harness/verification_proposer.py:801). The unbound part landed in 874e6eb7, and the certificate-bound
  `core/llm.py` hunk arrived with the 0.4.0 release candidate (c3137236). Pinned by
  `tests/core/test_model_default_sdk_retry.py`.
- **No open findings listed:** `g6_record`, the tool that reads back the record of what G6 checked, evidence custody,
  the tests a change touches with the ones not reached named, LangExtract grounding, clarity reports, intent
  candidates, typed test-output parsers, and unknown costs in graph reasoning.
- **Discriminating diagnosis:** A tracked file outside the change that is edited before both of G6's capture reads and restored before its closing snapshot is not seen; a diagnosis reading may then be decided on those bytes. Readings are advisory; the assessment outcome is unaffected.

## Appendix B: code left out of 0.3.0

These findings are on code the installed package does not hold (it holds `src/g6` only), so they stay with that
code:

- **The worked-examples study's execution, capture and replay code** (the host-session runner, its watchdog and
  workspace packing, the container K loop, the replay cohort's capture, and the study's saved-row and change-identity
  checks): research tooling under `validation/worked_examples`, or not in the tree at all. `review-hafx4#1`,
  `review-ha1#23`, `review-hk34#9`, `review-k34#1`, `review-k34#2`, `review-k34#3`, `review-k34#4`, `review-k34#5`,
  `review-k34#6`, `review-replay4#1`, `review-replay4#2`, `review-replay4#3`, `review-replay4#4`, `review-rpf4#1`,
  `review-stfu3#2`, `review-stfu4#1`, `review-stfu4#2`, `review-stfu4#3`, `review-stfu4#4`, `review-v2#1`.
- **The intent-to-formal-property tool** (section 15): not built into 0.3.0; its code is not in the tree.
  `review-s15a#1`, `review-s15a#2`, `review-s15a#3`, `review-s15a#4`, `review-s15a#5`, `review-s15a#6`,
  `review-s15a#7`.

`review-hafx4#2` was found in the study's packing code, and the same device-name rule is in G6's shipped path check,
so it has its own entry under "Paths and storage".

## Clarity reports: the test method that checks the report (#68, ended at its review limit)

These are limits of the test code that reads G6's rendered report (`tests/harness/test_asserted_report.py`), not of
the report. Each is held by a strict expected failure in `tests/_review_clarityfu2r4/` until it is fixed.

- **A run name that ends in an assertion prefix** is read as that prefix's completion, so the extracted name is cut
  short and the inventory misses it. `review-clarityfu2r4#F2`.
- **The fixed explanations for `crashed` and `run_inconsistent`** can be removed without the check noticing, because the
  generic observed-verdict branch admits the bare verdict. The renderer always writes the explanations.
  `review-clarityfu2r4#F4`.
- **Two changed-line mutants** (prefix-only and section-only continuation checks) survive the committed controls.
  `review-clarityfu2r4#F5`.

Two must-close findings from the same review were fixed by its follow-up (PR #70), which is part of this release: a
wrong field label standing in for isolation (`#F1`) and repair 3's rejection of separately attributed extensions
(`#F3`). They are not limits of 0.4.0.
