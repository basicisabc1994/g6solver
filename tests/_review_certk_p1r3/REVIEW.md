# certk-p1 review 3 (range 8641787d..8a43e84a)

## 1. Verdict

Not ready to close. Repair 2's three claims hold as stated, and nothing regressed.
But four must-close findings remain: the checker accepts forged certificates.
They all exist at 8641787d too, so repair 2 did not introduce them, but its
claim-arm check does not close them. All four occur when `check_certificate`
runs without G6's generation spec, and `spec=None` is the default of the public
signature. With the spec, the byte comparison refuses them before Lean starts
(a control test confirms this for F1 and F2). In every forgery test, real
Lean 4.32.0 first compiles the forged source with no error. So the checker's
`accepted` is not Lean's rejection in disguise.

Root cause shared by F1 to F3: `_Layout` reads Lean text with line regexes.
It takes the first textual occurrence of a head line, even inside a comment.
It stops at the first line that does not begin with `  |`, and it reads a
receipt axiom from its first line only. Lean reads these differently.

## 2. Findings (all fail at 8a43e84a and at 8641787d)

**F1 (must-close): the claim digest and Lean's claim differ, so an unprovable claim is accepted as proved.**
- Nodes: `test_claim_arm_lean_reads_differently_is_refused[continuation_line]` and `[decoy_block_comment]`.
- Failure: test_review.py:157 `assert result['verdict'] == 'refused'`. The checker returns `accepted`.
- What the forged pair does: the JSON reports `calibration` as **proved**. Its claim_sha256 is the golden's own digest of `Observed "escape bound ... tier 1 bar"`, an opaque proposition that cannot be proved.
  - continuation_line: Lean reads `Observed "..." ∨ True`, because the last arm continues on the next line `    ∨ True`.
  - decoy_block_comment: a `/- ... -/` copy of the genuine block comes first and the parser reads that copy. Lean reads the real block below it, where the arm is `True`.
  - In both, `ev_calibration := .proof (Or.inr trivial)` or `.proof trivial`, and the receipt axiom is removed.
- Cause:
  - checker.py:342 `body.split(head, 1)` takes the first textual occurrence of the head.
  - checker.py:343-344 stops at the first line that does not begin with `  |`. Nothing requires the block to end where the generator ends it.
  - Called from checker.py:326.
  - Doc line 220 says claim_sha256 hashes the branch expression "(one line ...)".

**F2 (must-close): a decoy status block in a comment hides a catch-all arm.**
- Node: `test_status_block_decoy_cannot_hide_a_wildcard_arm`.
- Failure: test_review.py:174. The checker returns `('accepted', '')`; the test expects `('refused', G6_E_CERTIFICATE_LAYOUT)`.
- What the forged source does: a commented copy of the explicit `def certificate` block comes before the real one. The real one drops `caller_export` and ends `| _ => .notEstablished .noCheck`.
- Why it matters: the format says catch-all arms must be refused "even if Lean accepts", which is the `gap_wildcard` golden.
- Cause: checker.py:474, which uses the same `_arms` (checker.py:342-344).

**F3 (must-close): a receipt axiom can be widened past its JSON binding.**
- Node: `test_receipt_axiom_continuation_cannot_widen_a_binding`.
- Failure: test_review.py:217. The checker returns `accepted`.
- What the forged source does: it declares `axiom r_5c1e : Receipt .tested (Obl.claim .n2_refuses)` and continues it with `\n  ∧ Receipt .tested (Obl.claim .caller_export)`.
- Result: the open `caller_export` obligation is reported discharged at `tested` on r_5c1e's receipt id. The JSON binding (claim_sha256 = sha("Obl.claim .n2_refuses")) still passes `G6_E_CERTIFICATE_BINDING`.
- Cause: checker.py:330-331. The receipt regex reads the first line only, and nothing ties the axiom's full type to that line.

**F4 (must-close): an axiom declared in the source counts as native evaluation because of its name.**
- Nodes: `test_declared_false_axiom_named_native_is_refused[plain_native_prefix]` and `[quoted_component_with_dot]`.
- Failure: test_review.py:245. The checker returns `accepted`.
- What the forged source does: it declares `axiom _native_forge : False`, or `axiom «x._native» : False`. It then reports `calibration` as `bounded-checked` through `False.elim`, with a JSON native assumption whose claim_sha256 = sha("False") (the checker derives this from Lean itself).
- Cause:
  - checker.py:117-119 (`_native`) recognises native evaluation by name only.
  - In the quoted variant, `axiom.split(".")` also splits inside `«»`.
  - checker.py:498-499 then allows the axiom with a `bounded-checked` ceiling.
- Why it matters: the format's table says "Any other axiom: refuse, G6_E_LEAN_NONSTANDARD_AXIOM". A source-declared axiom is not Lean's native-evaluation auxiliary.

Possible fix (the lead's choice): make the generation spec mandatory, so `check_certificate` always regenerates and compares bytes. That closes F1 to F4 in one rule. Otherwise:
- end each parsed block exactly where the generator ends it;
- refuse comments and continuation lines outside the regions;
- read receipt axioms as complete declarations;
- refuse any `_native`-named axiom declared in the source, and split names with `«»` respected.

## 3. Answers

**(a) Version grammar.** The real Lean 4.32.0 replies exactly `Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 8c9756b2..., Release)\n` on stdout, with exit code 0. It is accepted through G6's own runner (`_default_execute`; the version run is not confined, so no isolation backend is needed). The real reply is not wrongly refused. LF, CRLF and no line ending are all accepted.

All 18 adversarial variants are refused with `G6_E_LEAN_VERSION_MISMATCH` before any proof run:
- two LF, space before LF, CR only, LF then CRLF;
- a leading space, a BOM, a trailing NUL;
- a zero-width space inside the word or after the version, a Cyrillic `е`;
- fullwidth or Arabic-Indic digits;
- `4.32.01`, `-rc1`, `+local`;
- an extra field, a warning line first;
- a nonzero exit code.

At 8641787d, eight of these are accepted: two_lf, space_lf, cr_only, lf_crlf, leading_space, bom, nul_tail, warning_line_first. Repair 2 closes them.

The runner merges stderr into stdout (runner.py:88), so a reply on stderr cannot be told apart from one on stdout. This is harmless because it is the same binary. The target field `[^,\r\n]+` admits zero-width characters, NUL and `)`. It is only informational, never compared, so it is not a finding.

**(b) Quoted names.**
- Real Lean wraps a 33-axiom `#print axioms` list over several lines. `parse_axioms` still returns the exact set, keeping `«a  b»`, `«a<TAB>b»` and `«a b»` as three names. This passes at 8a43e84a and fails at 8641787d.
- Nested or escaped guillemets, or a name spanning lines, fall outside `«[^«»\r\n]+»` and are refused as unreadable (fail closed).
- Dependencies are matched to the JSON as exact strings. A JSON `Change.«r_5c1e»` against Lean's `Change.r_5c1e` is a set mismatch, so it is refused.
- The defect found is F4's quoted variant: `_native` splits inside `«»`.
- `_AXIOMS` admits leading whitespace and a newline after the name, but `_dependencies` requires `startswith("'name' ")`. This is stricter, which fails closed; real Lean does not wrap at that point.

**(c) Claim arms.**
- The ordered check refuses consecutive duplicate, missing, reordered and extra arms before Lean.
- A comment line between arms stops the parse, which then refuses (fail closed). Several arms on one line are refused.
- A `| _ =>` arm fails the `\.(\w+)` fullmatch, giving LAYOUT.
- But Lean reads differently from the parser after the last arm (a continuation line) and before the head (a decoy in a comment). That is F1. The status block has the same defect (F2), and so do receipt axioms (F3).

**(d) Lean starting before a refusal.** No path was found where Lean starts before a layout, shape, status or spec refusal. All `never_start` tests in p1r1, p1r2, repair1, repair2 and this review pass. The refusals that remain after Lean depend on dependencies by nature: the assumption union, unused declarations, ceilings and native digests. F1 to F4, though, are layout facts that spec-less mode never refuses at all.

**(e) Regressions.** No regressions at 8a43e84a; every suite passes:

| Suite | Passed |
|---|---|
| golden | 46 |
| checker | 34 |
| repair1 | 45 |
| repair2 | 20 |
| generator | 11 |
| p1r1 | 31 |
| p1r2 | 46 |
| p0 | 65 |
| p0r2 | 152 |
| p0r3 | 24 |
| p0r4 | 13 |

Two early red runs were artifacts of my runner, not regressions, and both were fixed in the runner:
- The snapshot lacked `tools/certificate_timing.py` (golden format test, p0).
- A path over 260 characters (Windows MAX_PATH) broke p0r3: it failed identically at 8641787d and with p0r3's own runner. The snapshot folder is now short.

## 4. Unreproduced suspicions

- Spec-less mode admits any extra command outside the regions: `notation`, `macro_rules`, `attribute` and so on. The format says such commands are refused. Other reinterpretations of generated terms are not tested here; F1 to F4 are instances of this.
- A claim arm ending in `-- comment`: the hash includes the comment, but Lean's claim does not, so the digest is no longer of "the exact generated proposition". Not tested.

## 5. Not run

- tests/lean/test_check_proof.py and test_search.py, and the end-to-end example: stated limits (they need an isolation backend).
- `uvx ruff`: not run, because it may need a download (no network or installs allowed).

## 6. Rerun

From the worktree root, in PowerShell with sandbox off, set these first:
- CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, TMP and TEMP, each to a fresh folder under tests/_review_certk_p1r3/runtime/;
- G6_CLAUDE and G6_CODEX to `C:\nonexistent\g6-no-host.exe`;
- G6_DISABLE_LLM=1;
- G6_LEAN to the real Lean 4.32.0 `lean.exe` (not the elan shim).

Then run:

    <venv python> -X utf8 -B tests/_review_certk_p1r3/run_review.py --rev 8a43e84a --suite review

- `--rev` takes any revision (for example 8641787d).
- `--suite` takes one of review, golden, checker, repair1, repair2, generator, p1r1, p1r2, p0, p0r2, p0r3, p0r4.
- Results are written to tests/_review_certk_p1r3/results/<suite>-<rev>.json, with local paths masked.
