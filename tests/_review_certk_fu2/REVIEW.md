# certk-p1-fu, follow-up review 2 (fe3458e5..4a3105f1)

Run with: `python -X utf8 -B tests/_review_certk_fu2/run_review.py --rev REV --suite review` (also `golden`,
`checker`, `repair1-3`, `fu_repair1-3`, `fu_repair3c`, `generator`, `end_to_end`, `p0`, `p0r2-4`, `p1r1-4`, `fu1`).
G6_LEAN = the Lean 4.32.0 toolchain `lean.exe`. 31 review nodes: 14 fail on 4a3105f1 (one finding, N1), 17 pass.
`ast_assert_compare.py ROOT OLD NEW` is the lead-note check used for (e).

## 1. Verdict

**Must-close findings: YES (one, N1).** Lean's root *aliases* (`decide`, `true`, `false`, `not`, `and`, `or`,
`max`, `min`, `some`, `none`, `default`, ... created by `export` in Init) are names the environment resolves, but
they are not constants. The inspector's existing-name check only asks `Environment.contains`, so a spec fragment,
world predicate or model can redeclare one. The claim text then means the spec's definition, not the Prelude's.
With this, a claim that is false under its Prelude meaning is accepted as `proved` / `verified`.

## 2. Findings

### N1 (must-close): redeclared Prelude aliases pass the environment-name boundary (F2/F3 class, ruling 4)

- **Test nodes** (all fail on 4a3105f1):
  - `test_fragment_redeclaring_a_prelude_alias_certifies_a_false_claim_as_proved[decide|max|not|true]`
    - Example: world `def decide (p : Prop) : Bool := Bool.true`, claim `decide (1 = 2) = Bool.true`, model `by rfl`.
    - Accepted at `proved` with state `verified`, and no axioms.
    - The control in the same node shows the claim text is false in a fresh Lean file: `by decide` fails.
    - `max 1 2 = 1`, `not Bool.true = Bool.true` and `true = Bool.false` behave the same way.
  - `test_world_alias_shadow_changes_the_unchanged_policy_text`
    - The policy text `decide (floor o ≤ s)` is unchanged and its floor is `.proved`.
    - Control: without the shadow, Lean refuses the tier proof for the `tested` row.
    - One world line, `def decide ...`, makes the same policy accept the row, and tier 1 is accepted.
  - `test_world_predicate_named_after_a_prelude_alias_is_refused[decide|true|not|some|default|max]`
    - Ruling 4 says Prelude names are refused as world predicates. All six are accepted.
  - `test_model_named_after_a_prelude_alias_is_refused[decide|max|not]`
    - Accepted. Repair 3 refuses `Unit`, `Prod`, ... for models, but not these.
- **Failure lines:**
  - `test_review.py:150` (fragment), `:182` (policy), `:194` (predicate), `:207` (model).
  - Each fails with `assert ('accepted', '') == ('refused', 'G6_E_CERTIFICATE_LAYOUT')`.
- **Cause:**
  - `src/g6/completion_certificate/lean/Inspect.lean:74-75`: `existing` is `base.contains (name s) || base.contains
    (G6.Cert.s)`. `Environment.contains` does not see aliases (`Lean.aliasExtension`), yet name resolution does.
  - This check is used at `Inspect.lean:112` (request names) and `:118` (actual declarations).
  - The defence-in-depth list `spec_lean.py:28` (`_BASE_NAMES`, used at `:47` and `:99`) has no alias either.
  - `generator.qualify` (`generator.py:155-157`) and the expected-expression parser (`trusted.py:82`) map an owned
    name to `ns.<name>`. Lean's reading and the inspector's expectation therefore agree, and the structural check
    passes by design.
- **Base fe3458e5:**
  - The same nodes fail there, all accepted, except `[true]` (fragment), where Lean itself refuses the policy.
  - Constant shadows (`Not`, `Iff`, private `Not`) are accepted at fe3458e5 and refused at 4a3105f1.
  - So repair 3 closed constant shadows but not alias shadows. N1 is the F2/F3 class surviving repair 3.
- **Classification: must-close.**
  - It contradicts ruling 4 directly (Prelude names as world predicates).
  - It gives a false `proved` claim through the F2 mechanism: a spec name shadows a Prelude name that the claim and
    policy text use.
  - It is not the L1-residual. The policy text is unchanged in the policy node, and the claim nodes do not involve
    `ok`.
- **Side note** (not a separate finding): an owned name equal to a tactic keyword (`decide`, `omega`) is also
  rewritten inside model proofs and evidence terms by `qualify`. `by decide` becomes `by _root_.<ns>.decide`, and
  Lean refuses it as an unknown tactic. This fails closed.

## 3. Answers

**(a) F1-F3 classes under the new architecture.**
- Raw, interpolated and prefixed strings stay refused. These pass: fu_repair3 (358 nodes, run in 3 chunks),
  fu_repair3c, and fu1's F1 nodes.
- These are refused before Lean (`test_control_grammar_refuses_namespace_escapes_before_lean`, 6 nodes pass):
  - `_root_` declaration headers, `protected`, `export`, `open ... renaming`;
  - a Cyrillic lookalike name and a `«Nat»` name.
- Constant shadows are refused by the inspector (`test_control_constant_shadows_refused`, 3 pass). This includes a
  `private def Not`, which the request `names` list catches although the ns-prefix scan skips `_private.*`.
- An auto-bound implicit in a model type is refused (control passes).
- Predicates named after built-in types and generated names are refused (fu_repair3 collision matrix).
- **Open: aliases (N1).**
- Hex and scientific numerals (`0x10`) tokenize differently in the grammar than in Lean. In claims this fails
  closed, because the parser then expects a missing constant. I found no escape from it.

**(b) Inspector trust boundary.**
- The submitted text reaches the inspector only as a compiled `.olean`, imported with `loadExts := false`.
- `initialize`, `builtin_initialize`, `elab`, `macro`, `#eval` and `run_*` are outside the grammar. Every
  fragment and region is regenerated byte for byte.
- The reply is parsed strictly. `test_inspector_reply_mutations_are_refused[suffix|doubled|bom|nan]` all give
  OUTPUT_UNRECOGNISED. fu_repair3c's 17-case matrix passes: foreign, duplicate, truncated, nonzero exit, wrong
  version, unknown reason, malformed native, compile-stage forgeries, timeout, cap.
- A name cannot collide with an output key: the keys are fixed and reported names come from the spec.
- Deep or huge expected expressions end LAYOUT, from the 24,000-byte request cap and `RecursionError`.
- An expensive `whnf` ends at the heartbeat limit or the time limit as a refusal. I did not see one accepted.

**(c) collectAxioms and the native allow-list.**
- `sorryAx` named directly (no `sorry` token) gives SORRY, and `Lean.ofReduceBool` without the spec permission gives
  NONSTANDARD_AXIOM (`test_control_named_axioms_in_a_world_theorem_are_refused`, both pass).
- `axiom` and `opaque` stay outside the grammar. World predicates are `opaque`, not axioms.
- The owner-prefix check (`Inspect.lean` `nativeAuxiliary`; Python `checker._native`) needs a regenerated owner
  plus `._native.native_decide.ax_` plus digit groups.
  - Fragment headers cannot be dotted, so no declaration can carry such a name except a `native_decide`
    auxiliary.
  - Nested auxiliaries (`ns.f.proof_1._native...`) fail both checks.
  - I found no way to fool it. The `_private` case is the ruled limit; it refuses.
- One fail-closed oddity (suspicion 2): the inspector collects native evidence over all checked names, models
  included. Python compares it with the natives of the *reported* declarations only.

**(d) Structural Expr equality.**
- The expected type is built only from `trusted.request(spec)`.
- Comparison is Lean's `BEq Expr` (`Expr.eqv`). It compares constants with their level lists, literals, mdata nodes
  and instance arguments structurally. **Binder info is ignored**, but no spec can produce a non-default binder:
  the expected-expression lexer refuses `{`, `[` and `⦃`. So this cannot be reached.
- Universe levels: `c n` builds `mkConst n []`. A universe-polymorphic constant in a claim (for example `List Nat`)
  can never match. This fails closed: a false refusal, not unsound.
- Claims are compared after `whnf` on both sides. That is defeq-preserving, and the source is pinned byte for byte by
  regeneration.

**(e) Lead notes 4 and 5.**
- `ast_assert_compare.py` (4e23f835 to 4a3105f1, string constants masked) shows that every assert and `raises` node
  is identical, except:
  - the documented name derivations (fu1, fu_repair1);
  - p0r2's `native_proposition` to `native_claim` oracle;
  - the ruled-in 3-component golden assertion;
  - the strict xfail.
- The only refusal-code string that changed is `extra_axiom` to LAYOUT, which is ruled.
- No verdict changed. Two restatements are narrower, and both are covered elsewhere (not findings):
  - p1r1 `test_native_character_digest_uses_the_canonical_type`
    - LN4 replaced the `'"'` char literal with `Char.ofNat 34`, because repair 3 refused literals then.
    - LN5 did not restore the literal after 3c re-allowed native-helper literals.
    - Char-literal coverage now lives in fu_repair3c `test_literal_native_helper_acceptance_and_permission['\"']`.
  - test_checker `test_native_string_whitespace_is_kept`
    - The stale control now collapses whitespace in the inspector's `type_expr`, not the literal's.
    - 3c `test_native_string_spacing_changes_structural_type_hash` pins literal spacing directly.
- p0r2's digest guard now checks a regenerated pair carrying the original replay digest. It still asserts the
  replay-digest statement.

**(f) Regressions at 4a3105f1.**

| Suites | Result |
| --- | --- |
| golden | 46 passed |
| checker | 34 passed, 1 xfailed (the ruled private-native limit) |
| repair1, repair2, repair3 | 45, 20, 32 passed |
| fu_repair1, fu_repair2 | 116, 80 passed |
| fu_repair3 | all passed in 3 chunks (whole file stopped, see section 5) |
| fu_repair3c | 34 passed |
| generator | 11 passed |
| p0, p0r2, p0r3, p0r4 | 65, 152, 24, 13 passed |
| p1r1 | 30 + 1 passed |
| p1r2, p1r3, p1r4 | 46, 32, 13 passed |
| fu1 | 39 passed, 1 failed (`test_tier_three_with_an_open_row_through_a_trivial_ok`, the L1-residual, known) |

- No regressions.
- The goldens regenerate and keep their verdicts.
- end_to_end was not run (known environment failure).

## 4. Unreproduced suspicions

1. `Inspect.lean` `main` calls `findSysroot`, which runs `lean --print-prefix` from PATH unless `LEAN_SYSROOT` is set.
   - `runner._environment` strips PATH.
   - On Windows, CreateProcess finds the pinned `lean.exe` in the parent's own folder first, so it works.
   - On Linux or macOS, the confined product run may find no `lean`, or a different-version `lean` on PATH. Then
     every certificate would be refused. That fails closed, but the pin is bypassed for the sysroot.
   - Not testable here: Windows, and no isolation backend.
2. A model that uses a native helper but backs no evidence row adds a native to the inspector's `native_types` that
   is absent from Python's `natives` set. The result would be OUTPUT_UNRECOGNISED, a misleading code that fails
   closed. Not tested.
3. Owned names equal to tactic keywords break model proofs through `qualify`. This fails closed; seen as a Lean
   error in an earlier draft of the policy node.

## 5. Stopped tests

- `fu_repair3` as one file passed the 300 s limit (STOPPED).
  - It was rerun as three `-k` chunks of at most 300 s each: 43 + 27 + 316 passed, covering every node.
- No WinError 5, temp-ACL or isolation-backend stops in this review's own tests.
- These ruled environment limits were not run: `tests/lean/test_check_proof.py`, `test_search.py` and
  `test_end_to_end_example.py`.
