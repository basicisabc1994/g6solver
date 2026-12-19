# certk-p1-fu review 1 (range 788e6ed4..fe3458e5, HEAD fe3458e5)

## 1. Verdict

**Not ready: three must-close findings and one limit.**

What holds:
- Rows, receipts (name, leaf, proposition), claim digests and the tier header are bound to the spec's structured
  fields before Lean.
- Byte-equal regeneration refuses every submitted-text forgery I tried.
- The honest-spec controls give BINDING and DIGEST before Lean.
- No prior review node or golden regressed. The only failure is the known `extra_axiom`, which is the closed
  grammar working (section 3).

What breaks:
- The closed fragment grammar is not closed. Its lexer does not know Lean's raw string literal. A spec line of the
  form `def h : String := r"\" <any Lean commands> -- "` passes it. Through that hole a spec can:
  - declare `axiom bad : False`;
  - add a `macro_rules` that rewrites every `#print axioms` reply;
  - get `1 = 2` accepted at strength `proved` with state `verified` (F1).
- Separately, the grammar lets fragments and world predicates take names that the generated lines use:
  - `Receipt`, `Ev`, `Status` and the other Prelude names;
  - the argument types `Int`, `Nat`, `String` and `Bool`.
- So the structured metadata no longer says what Lean checks:
  - a receipt minted for `True` discharges the calibration claim (F2);
  - `∀ x y : Int, x = y` is accepted as proved (F3).

Every Lean-backed finding:
- runs the real Lean 4.32.0 on the exact submitted bytes, with no errors;
- uses bytes that equal the current generator's output for the spec passed in.

## 2. Findings

All nodes are in `tests/_review_certk_fu1/test_review.py`. Run them with
`run_review.py --rev <rev> --suite review`.

### F1 (must-close): a Lean raw string escapes the closed grammar, and a hidden macro forges the axiom trailer

- **Nodes:**
  - `test_fragment_grammar_refuses_commands_hidden_after_a_raw_string[<kind>-<field>]`: 18 nodes. Kinds: axiom,
    namespace, block_comment, set_option, implemented_by, macro_rules. Fields: world, helpers, policy.
  - `test_raw_string_escape_certifies_one_equals_two_as_proved`
- **Failure lines:**
  - The 18 grammar nodes: `test_review.py:187` gives `Failed: DID NOT RAISE <class 'ValueError'>`. `generate()`
    accepts each line.
  - The end-to-end node: `test_review.py:212` gives `assert ('accepted', '') == ('refused', 'G6_E_CERTIFICATE_LAYOUT')`.
    The returned axioms are `{'Change.certificate': [], 'Change.ev_goal': [], 'Change.tier1_ok': []}`.
- **What the end-to-end spec does:**
  - Its obligation `goal` has the claim `1 = 2`.
  - Helper 0 is ``def hidden_host : String := r"\" axiom bad : False macro_rules | `(#print axioms $x:ident) => `(#print $(Lean.Syntax.mkStrLit (… " does not depend on any axioms"))) -- "``.
  - Helper 1 is `theorem lie : 1 = 2 := False.elim bad`. The model region is `by exact lie`.
  - The evidence is `.proof goal_proof` at `proved`.
- **What Lean shows:**
  - The probe `example : False := Change.bad` elaborates.
  - Every trailer reply says "does not depend on any axioms".
  - The checker accepts a `verified` certificate that `1 = 2` is proved.
- **Cause:**
  - `src/g6/completion_certificate/spec_lean.py:13-17`: `_TOKEN` reads `r` as a name and `"\" … "` as one string
    with an escaped quote. Lean reads `r"\"` as a raw string that holds one backslash, so the rest of the line is
    Lean source.
  - `spec_lean.py:71-73` removes literal contents before the comment check, so `/-` and `--` hidden in such a
    "string" also pass.
  - The same lexer serves `expression()`, so claims, receipt propositions, model types, evidence terms and
    `tier_proof` (`generator.py:114-118`) share the hole.
  - Impact: `checker.py:441-458` reads only the `#print axioms` replies. A spec that can run a metaprogram can
    rewrite them, so no Lean-side check remains.
- **788e6ed4:**
  - The 18 grammar nodes also fail there: it had no grammar at all.
  - The end-to-end node errors there with `MALFORMED … spec keys`, because the spec format (`tier_proof`) is new
    in this range.
- **Possible fix:**
  - Refuse a string literal that directly follows a name token (`r"`). Better, refuse any `\` inside spec string
    literals.
  - Add raw and `r#` strings to the lexer's refusals.
  - The grammar is the only barrier, so a fix needs a negative test for each Lean literal form.

### F2 (must-close): a fragment redeclares a name the generated lines use (`Receipt`)

- **Nodes:**
  - `test_receipt_shadow_lets_a_receipt_for_true_discharge_the_calibration_claim`
  - `test_generated_text_names_cannot_be_redeclared_by_a_fragment[Receipt|Ev|Status|Strength|Leaf|Reason]`
- **Failure lines:**
  - The end-to-end node: `test_review.py:241` gives `assert ('accepted', '') == ('refused', 'G6_E_CERTIFICATE_LAYOUT')`,
    with axioms `{'Change.ev_calibration': ['Change.r_cal1'], …}`.
  - The 6 grammar nodes: `test_review.py:250` gives `DID NOT RAISE`.
- **What the spec does:**
  - Its world line is `def Receipt (l : Leaf) (p : Prop) : Prop := G6.Cert.Receipt l (Observed "escape bound … tier 1 bar")`.
  - Its structured receipt is `r_cal1`, leaf `tested`, proposition `True`. The JSON binds it to sha("True"), which
    is what a minter would resolve.
  - The generated `axiom r_cal1 : Receipt .tested (True)` now resolves to `Change.Receipt`. That unfolds to a G6
    receipt for the calibration claim, so `.receipt r_cal1` discharges calibration.
  - The checker accepts. A receipt minted for `True` certifies the calibration obligation.
- **Cause:**
  - `generator.py:108-112` and `spec_lean.py:85` reserve only `Obl`, `certificate`, model, `ev_`, alias and
    `tier*` names.
  - The generated lines use unqualified Prelude names (`generator.py:146` `Receipt`, `:160` `Ev`, `:165`
    `Status`), which a `namespace Change` declaration shadows. This is ruling 2's "redeclaration of a name the
    generator emits".
- **788e6ed4:**
  - The 6 grammar nodes fail there too (no grammar).
  - The end-to-end node is not applicable there (`spec keys`).
- **Possible fix:** either of these:
  - reserve every Prelude declaration name;
  - emit `G6.Cert.Receipt`, `G6.Cert.Ev` and `G6.Cert.Status` fully qualified.

### F3 (must-close): a world predicate takes the name of a built-in argument type or a Prelude name

- **Nodes:**
  - `test_world_predicate_named_int_proves_all_integers_equal`
  - `test_world_predicate_cannot_shadow_a_type_or_prelude_name[Nat|Int|String|Bool|Receipt|Ev|Status|True|False]`
- **Failure lines:**
  - The end-to-end node: `test_review.py:275` gives `('accepted', '')`, with axioms all empty.
  - The 9 grammar nodes: `test_review.py:283` gives `DID NOT RAISE`.
- **What the spec does:**
  - `world_predicates=[{"name": "Int", "args": []}]` generates `opaque Int : Prop`.
  - The claim `∀ x y : Int, x = y` is then proved by `intro x y; rfl`, through proof irrelevance.
  - The claim digest binds the text, which reads as "all integers are equal", and it is accepted at `proved` /
    `verified`.
  - The same shadow changes the meaning of every later predicate's argument types: `opaque Observed : String → Prop`
    after a predicate named `String`.
- **Cause:**
  - `spec_lean.py:41-44` refuses `_FORBIDDEN`, reserved and repeated names only. The type alphabet
    (`spec_lean.py:25`) and the Prelude names are not reserved.
  - `generator.py:141` emits the argument types unqualified.
- **788e6ed4:** not applicable. `world_predicates` does not exist there (KeyError or `spec keys`).
- **Possible fix:** reserve `_PREDICATE_TYPES`, the Prelude names, `True` and `False`. Or emit `_root_.Int` and the
  other types fully qualified.

### L1-residual (limit, re-confirmed): ruling 3 fixed the tier header, not what `ok` means

- **Node:** `test_tier_three_with_an_open_row_through_a_trivial_ok`
- **Failure line:** `test_review.py:300` gives `assert 'accepted' == 'refused'`.
- **What the spec does:** its policy is `def ok (tier : Nat) (o : Obl) : Bool := true`, at tier 3. The generated
  `theorem tier3_ok : ∀ o, ok 3 o = true` holds, and tier 3 is accepted with the open `caller_export` row.
- **Cause:** `generator.py:166-167`. The policy is a free fragment, and the format says policy bars are frozen in
  contract records the checker does not see.
- **788e6ed4:** not applicable (`spec keys`). p1r4's L1 is the same limit in its older form.
- **Why it is a limit:** it is spec authority by design, so it needs a ruling (a fixed policy template), not a repair.

## 3. Answers

**(a) Closed-grammar escapes.**
- Found: F1, through Lean's raw string `r"\"`.
  - Lean 4.32.0 accepts `def h : String := r"\" axiom bad : False -- "` and declares `bad`.
  - A hidden `/-` comments out generated lines up to a hidden `-/` on a later fragment line. I confirmed this in a
    scratch run.
- Found: F2, shadowing Prelude names that generated text uses.
- Checked and closed:
  - `_NAME` is ASCII-only, so unicode lookalikes cannot form names.
  - `«»`, `@`, `#`, backtick, `$`, `%`, `!` and `?` are outside the alphabet.
  - `--`, `/-` and `-/` are refused even when split across `->` (`-->` and `/->`).
  - One declaration per line, because `def` and `theorem` are forbidden in tails.
  - Continuation lines must begin `  | ` or `  match `.

**(b) World predicates.**
- Arity and closed schema: the fu_repair2 nodes pass (80).
- Collisions with fragment, model, alias, `ev_`, `tier` and `ok` names are refused.
- Not refused: built-in type names and Prelude names (F3, F2).
- Observed claims are digested from the spec's structured claim text (`checker.py:379`). Receipt propositions are
  digested from the spec's structured `proposition` (`checker.py:389`), so the digests are structured. But the
  text's meaning depends on names that a predicate or fragment can shadow (F2, F3).

**(c) Trust.**
- The JSON rows, receipt leaf and proposition, claim digests, tier value and tier header are all spec-bound before
  Lean. My controls pass:
  - the honest spec with the golden text gives BINDING for a forged leaf;
  - it gives DIGEST for a forged proposition or claim.
- What remains trusted:
  - Lean's `#print axioms` text, which a spec metaprogram can rewrite (F1);
  - the free policy that defines `ok` (L1).
- Suspicion only: receipt ids are not cross-checked against `catalogue.inventory_receipt_ids` (minter phase).

**(d) Lead notes 2 and 3.**
- No restated node asserts something false, but several no longer exercise their original attack.
- Lead note 2: p1r3 `claim_arm` ×2 and `declared_false_axiom_named_native` ×2.
  - These now refuse on DISAGREEMENT, because the JSON says proved or bounded while the spec says tested. The row
    check fires before the forged claim arm or axiom is looked at.
  - My control `test_control_p1r3_claim_arm_forgeries_under_a_spec_that_agrees_with_the_rows` (passes) supplies a
    spec that agrees with the rows. Both claim-arm forgeries are then still refused LAYOUT by regeneration, before
    Lean.
- Lead note 3, the p1r4 decoys:
  - Under the forged spec, the refusal comes from `generator._spec` (the grammar), not from anything the
    hand-built text does.
  - Under the honest spec, the refusal is a regeneration LAYOUT.
  - The assertion accepts any of {DISAGREEMENT, LAYOUT, BINDING, DIGEST}, which is wider than the original
    single-code assertions.
  - The combination "honest spec + golden text + forged JSON" is skipped. My control
    `test_control_honest_spec_and_golden_text_refuse_the_forged_receipt_binding` (passes) shows it gives BINDING
    and DIGEST before Lean.
  - Most important: `generate_refuses(spec)` is true only for the literal decoy lines. With F1, the same comment and
    namespace decoys are reachable from a spec that passes the grammar. So "the generator refuses the forged spec"
    does not show that the attack is closed.
- Golden anchors (`def floor :`): correct. The migrated goldens regenerate byte for byte (generator 11 passed).

**(e) Regressions at fe3458e5.** None, apart from the known item.

| Suite | Result |
|---|---|
| golden | 46 passed |
| checker | 34 passed, 1 failed (`test_golden_verdicts[extra_axiom]`, known) |
| repair1 / repair2 / repair3 | 45 / 20 / 32 passed |
| fu_repair1 / fu_repair2 | 116 / 80 passed |
| generator | 11 passed |
| p0 / p0r2 / p0r3 / p0r4 | 65 / 152 / 24 / 13 passed |
| p1r1 (+shared parser) / p1r2 / p1r3 / p1r4 | 30+1 / 46 / 32 / 13 passed |

- p1r4's reported p1r1 native failure now passes.

**The known `extra_axiom` failure is the closed grammar working.**
- `test_extra_axiom_golden_is_the_closed_grammar_working` (passes) shows:
  - its own spec helper `axiom unbacked : …` is refused LAYOUT before Lean ("only def/theorem declarations…");
  - the honest spec refuses the golden text before Lean as well.
- What is stale is `golden/extra_axiom/expected.json` (NONSTANDARD_AXIOM), the format table row, and that
  parametrized expectation. That is the lead's restatement to make.
- Note: after F1, the NONSTANDARD_AXIOM path is reachable again only through the escape.

## 4. Unreproduced suspicions

- Command keywords missing from `_FORBIDDEN` could start a second command after a def's term on the same line:
  - `seal`, `unseal`, `run_cmd`, `run_meta`, `simproc`, `dsimproc`, `grind_pattern`, `add_decl_doc`, `init_quot`,
    `with_weak_namespace`, `public`, `meta`;
  - not tested. Most need `#`, backquote or `Lean.*`, and declaration keywords are already forbidden.
- Raw strings in claims: a claim such as `Observed r"\" ∨ True -- "` would make Lean's claim differ from its digest
  text. This is covered by the F1 fix; no separate test.
- Receipt ids against the catalogue inventory: not cross-checked (minter phase).

## 5. Tests stopped

- None stopped: no WinError 5, no 300 s timeout.
- Not run: tests/lean/test_check_proof.py and test_search.py (known isolation-backend limit).
- `ruff check` (local ruff.exe, no download) on this folder's two Python files: all checks passed.
- Cleanup:
  - runs/ and the scratch probe were deleted.
  - The snapshots were deleted (788e6ed4 53.4 MB, fe3458e5 54.3 MB, over the 50 MB cap).
  - No .tar files were left. results/*.json are kept (local paths masked).

## Rerun

From REVTREE, in PowerShell with the sandbox off:
1. Set fresh CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, TMP and TEMP.
2. Set G6_CLAUDE and G6_CODEX to `C:\nonexistent\g6-no-host.exe`, and G6_DISABLE_LLM to 1.
3. Set G6_LEAN and CERTK_REVIEW_LEAN to the real Lean 4.32.0 lean.exe.
4. Run:

       python -X utf8 -B tests/_review_certk_fu1/run_review.py --rev fe3458e5 --suite review

`--suite` takes any of: review, golden, checker, repair1, repair2, repair3, fu_repair1, fu_repair2, generator, p0,
p0r2, p0r3, p0r4, p1r1, p1r2, p1r3, p1r4.
