# Completion certificate format, version 1

This is the normative interchange contract for `g6.completion_certificate/1`.
The generator, receipt minter and independently authored structural replay work
from this document and the golden corpus. Phase 0 defined the format; phase 1
adds the checker (see "The phase 1 checker" below). Issuance, the minter,
replay and patch-review wiring come later. Golden data
are illustrative, including their digests, receipts and calibration figures;
they are not evidence about any real artifact or measured performance.

## Files and canonical bytes

A certificate consists of `Certificate.lean` and `certificate.json`.
Lean 4.32.0 is required, pinned by `leanprover/lean4:v4.32.0`. Discover the program
using `g6.lean.runner.find_lean` (`G6_LEAN`, otherwise PATH). G6 never installs
Lean, elan, Lake, libraries or updates. Missing Lean means **not issued**.
A different version also means not issued, rather than a weaker certificate.
Ordinary patch review continues to work without a certificate.

Both files use strict UTF-8, LF only, no byte order mark (BOM). Reject CR
bytes and an initial UTF-8 BOM before parsing or hashing; never normalize
them into acceptable bytes. Lean source ends in exactly one LF. JSON has
no trailing LF or other insignificant whitespace. Reject invalid UTF-8,
duplicate keys, NaN, infinities and lone Unicode surrogates. Version 1 objects
have exactly the keys defined below; unknown or missing keys are malformed.

Canonical JSON bytes are exactly Python's
`json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")`,
the representation used by `g6.core.ledger.canonical`. Unicode is escaped;
there is no Unicode normalization. A parsed value must re-encode byte for
byte to its input. JSON numbers must be finite; counters and ranks are
integers (booleans are not integers), measurement bounds are probabilities
in [0, 1], and alpha is strictly between 0 and 1. This specifies Python's
numeric serialization, including float exponent formatting and `-0.0`;
other implementations must reproduce these bytes.

A digest is 64 lowercase hexadecimal characters, SHA-256 without a prefix.
Hash source files as their complete canonical raw bytes. Hash JSON values
as their canonical JSON bytes. `checker.certificate_sha256` hashes all of
`Certificate.lean`, including its trailer. The JSON file's digest is external
to the two-file pair: there is no self-hash. Base and patch use the patch
review's artifact digests, not an invented git-commit hash convention.

Array order is significant. Discharged and open rows each follow the
generator's inventory order (contract rows first in contract order, then
catalogue classes in numeric order, within each class in inventory receipt
order). Receipt ids in sets and axiom names are unique and sorted lexically;
standing rows follow catalogue order. Mutant ids and out-of-range features
are sorted lexically. Comparisons preserve these orders, never sorting
away a disagreement. The two row arrays partition the inventory exactly:
each obligation occurs once across them, with no missing or extra row.

## Strength and status

| Rank | JSON strength | Lean constructor | Meaning |
|---|---|---|---|
| 0 | `assumed` | `.assumed` | Recorded premise without evidence |
| 1 | `opinion` | `.opinion` | Uncalibrated judgement |
| 2 | `judged` | `.judged` | Calibrated instrument and frozen rubric |
| 3 | `tested` | `.tested` | Confined, hash-bound observation on stated inputs |
| 4 | `bounded-checked` | `.bounded` | Bounded search or solver result not replayed by the kernel |
| 5 | `proved` | `.proved` | Kernel proof of the exact Lean proposition |

The order is a chain, used only for strength floors. `notEstablished` is a
status, never a strength. `Ev.weaken` only lowers strength; conjunction
requires both components at the same strength, so mixed components must
first be weakened to their minimum. A leaf receipt cannot have `proved`
strength. Keep each leaf's checker and subject explicit: tested observations
of real code and bounded results about a model have different scopes even
though the chain orders them.

The prelude is `src/g6/completion_certificate/lean/Prelude.lean`, copied
byte for byte at the start of each source. Its budget is at most 150
non-blank, non-comment lines. No imports are needed. `Receipt` is an opaque
constant indexed by leaf strength and proposition. It must never be an
empty inductive type: an axiom inhabiting an empty type would imply False.
`Ev.sound_of_proved` proves that `Ev .proved p` entails `p`.

`Status p` is either `discharged s (e : Ev s p)` or
`notEstablished reason`. Reason strings are exactly the Lean constructor
names: `noCheck`, `checkNotRun`, `insensitive`, `outsideView`, `unconfirmed`,
`contested`, `unmeasured`, `outOfRange`. A refutation or conflict blocks
issuance; it is not represented as a successful open row.

## Lean layout and ownership of text

The source has the following order:

1. Exact prelude, then a blank line.
2. Generated namespace and `inductive Obl` with one constructor per inventory
   obligation (including open rows).
3. Generated opaque world predicates, pure model definitions,
   `Obl.claim : Obl → Prop`, then receipt axioms.
   World atoms name check and artifact digests; the JSON claim text
   explains them. The illustrative golden uses the shorter atoms from the
   discount example.
4. Generated theorem headers for model properties and values, with only
   their proof terms supplied by a model inside the regions below.
5. One generated top-level evidence declaration for each discharged row,
   of type `Ev <strength> (Obl.claim .<obligation>)`. It can reference the
   model proof, receipt axioms, weakening and conjunction constructors.
6. Generated total `def certificate : (o : Obl) → Status o.claim`.
   Every constructor has one explicit branch; missing branches are Lean
   errors. Open rows have no evidence declaration.
7. Generated floor and open-row policy, `ok` and `tier<t>_ok` theorems.
   The selected theorem proves `∀ o, ok t o = true`. A failed candidate
   theorem for a higher tier is recorded as a reason, not left as a broken
   command in an accepted file. Close the generated namespace.
8. G6's axiom trailer, after all source and outside any namespace.

The certificate's explicit-branch inventory is mandatory: catch-all wildcard
or variable arms and `default` cannot fill an omitted constructor branch;
refuse such layouts with `G6_E_CERTIFICATE_LAYOUT` even if Lean accepts the
total function and tier theorem.

Lean identifiers used for obligations and model/evidence declarations are
ASCII letters followed by ASCII letters, digits or underscores; namespace
components obey the same rule. Fully qualified declaration names are
dot-separated components. Receipt axiom suffixes additionally may begin
with a digit after `r_`. Never interpolate arbitrary claim text as Lean
syntax: generated string literals escape quotes, backslashes and controls.

The exact proof-region lines, at column zero, are:

```lean
theorem n1_model_proof : ∀ t p : Nat, discount t p ≤ t :=
-- G6_CERT_MODEL_BEGIN Change.n1_model_proof
by intro t p; unfold discount; omega
-- G6_CERT_MODEL_END Change.n1_model_proof
```

Only the bytes between the two marker lines are model-written. The header,
type, `:=`, markers and all surrounding commands are generated. Each region
contains one proof term, not additional declarations. Its fully qualified
name must match its generated header. Regions cannot nest, overlap, repeat,
or contain any reserved marker text. Refuse unmatched markers, marker-like
comments anywhere else and extra commands outside the fixed generated
layout. The generator regenerates all other text; callers cannot submit it
as trusted text. Apply the existing model-source screen to every region,
and check each inserted term against its generated header with Lean.
`check_proof` keeps its existing whole-source screening semantics.

The exact trailer is:

```lean
-- G6_CERT_AXIOMS_BEGIN <nonce>
#print "G6_CERT_CHECK_<nonce>_BEGIN"
#version
#print axioms _root_.Change.ev_n1_model
#print axioms _root_.Change.ev_n1_conforms
#print axioms _root_.Change.ev_n2_refuses
#print axioms _root_.Change.ev_caller_render
#print axioms _root_.Change.ev_calibration
#print axioms _root_.Change.certificate
#print axioms _root_.Change.tier1_ok
#print "G6_CERT_CHECK_<nonce>_END"
-- G6_CERT_AXIOMS_END <nonce>
```

`<nonce>` is replaced everywhere by the same 32 lowercase hexadecimal
characters, freshly drawn by G6 after receiving all model text. The golden
nonce is fixed to `0123456789abcdef0123456789abcdef` only for reproducibility.
Evidence axiom commands follow discharged-row order; the certificate and
selected tier theorem follow them. Use `lean --json`; accept a reply only
on the exact generated command's line, with matching declaration name,
one complete answer, correct version, and both nonce-bearing print replies
on their exact lines. Do not trust text printed elsewhere or a submitted
transcript. Nonzero exit, any error, missing/extra/unreadable answers or a
version mismatch cannot yield acceptance. Comments delimit the saved
source; the print replies delimit the actual run output.

The union of all these axiom lists is the assumptions section; dependency
order in Lean's output has no significance, so normalize each axiom list
to a unique lexical list. Each per-row list limits that row's strength:

| Dependencies | Highest permitted strength |
|---|---|
| Only `propext`, `Classical.choice`, `Quot.sound` (including none) | `proved` |
| Standard axioms and resolved minted receipt axioms | Minimum strength of the used receipts |
| Native-evaluation axioms (`_native...`, `Lean.ofReduceBool`, `Lean.trustCompiler`) | At most `bounded-checked`, also limited by any receipts |
| `sorryAx` | Refuse, `G6_E_LEAN_SORRY` |
| Any other axiom | Refuse, `G6_E_LEAN_NONSTANDARD_AXIOM` |

A native-evaluation axiom never permits `proved`, including when hidden
behind a theorem. The normal model screen still refuses native execution
in model regions; this ceiling also applies to trusted generated/imported
dependencies. The evidence type itself cannot upgrade a receipt. A claimed
strength above the observed dependency ceiling is refused. Per-obligation
checks are required; a single aggregate axiom list would incorrectly mix
unrelated strengths. Reject unused extra receipt declarations as malformed,
as well as undeclared assumptions or unbacked dependencies.

A `proved` row reached through a `native_decide` auxiliary axiom is refused
with `G6_E_LEAN_NONSTANDARD_AXIOM`: the auxiliary axiom is outside the allowed
set for `proved`, including when its name contains a nested `_native` component.

When the structured spec sets `native_decide` to true, an ordinary string or
character literal is permitted in the statement of a helper theorem whose
complete proof is `by native_decide`. Its evidence remains capped at
`bounded-checked`. Literal contents are preserved during root qualification.
Without that spec permission the literal is refused as `G6_E_CERTIFICATE_LAYOUT`.
The exception does not extend to world or policy fragments, obligations,
receipts, models, evidence terms, helper proof bodies, or raw/interpolated strings.

## Receipt binding and claim identity

The phase 1 inspector enforces two independent, fail-closed boundaries. It
imports the fixed Prelude alone and compares it with the compiled submitted
environment. Every added constant must belong to the content-addressed
`G6Cert.s<digest>` namespace (private names are checked by their Lean user name).
This includes every generated instance, matcher, equation lemma, auxiliary
definition and deriving-handler output. The inventory combines the environment
constant map with imported module constant records and realized-name records;
it is never inferred from submitted source headers.
Existing Prelude constants must remain identical. Lean's persistent
`aliasExtension` entries, including exported names, also participate in name
collision checks; `Environment.contains` alone is insufficient. Any new alias,
export or parser declaration is refused. This inventory comes from Lean, not a
list of reserved Python names. Violations use `G6_E_CERTIFICATE_LAYOUT`.

The same diff reads the persistent module entries of Lean 4.32.0's
`Compiler.implementedByAttr`, `externAttr`, `Compiler.CSimp.ext`,
`regularInitAttr`, `builtinInitAttr`, and `exportAttr`. Added compiler
replacement, initialization or exported-symbol entries are forbidden on every
target, including existing Prelude names and private declarations. The check
reads the extensions even with `loadExts := false`; it never runs submitted
initializers. There is no target-name allow-list. These forbidden entries also
use `G6_E_CERTIFICATE_LAYOUT`, including on the test-only inspector entry.

Submitted fragments and proof regions cannot contain `set_option`, including
inside literals. No submitted option can change kernel or elaboration checking.
Independently of that grammar, the inspector replays added declarations through
Lean 4.32.0's kernel with fresh options, starting from the fixed Prelude.
Lean's dependency-ordered `Environment.replay` checks safe declarations and
inductive/mutual groups through `addDecl`; the inspector also re-adds any unsafe
or partial definitions omitted by that replay. A missing, changed or failed
replay refuses with `G6_E_CERTIFICATE_LAYOUT`. This also applies to the test-only
inspector entry. Importing an `.olean` is not evidence of kernel checking.

Every refusal detail uses the bridge's single `format_detail` function and
`DETAIL_CAP = 400`: stage first, then the quoted identifier (a bounded prefix
for a long identifier), then the explanation. Compiler diagnostics select an
actual error and its source declaration or clean guard, ignoring informational
messages. The whole detail, including its prefix, is capped after escaping;
escape sequences are never split, including when search applies its smaller
300-character candidate cap: escaped isolation text is decoded first and the
cap admits only whole characters before escaping them again. Withheld isolation
guidance has its room reserved before each cap; the primary isolation code and
the statement that Lean was not run precede the optional diagnostic. Lean's leading
`file:line:column:` position field is parsed and removed unless that prefix
carries a `G6_E_*` code. Already sanitised isolation messages are not parsed
again as Lean positions. Apply NFKC and strip Unicode format (`Cf`) characters
before detection, including zero-width glue and fullwidth separators. Masking
FAILS SAFE: once a rooted or UNC path starts, mask to the END OF ITS FIELD:
the closing mate of its opening quote at a field boundary, a newline, or the
end of the string. A quote followed by a component character never closes the
span, including an apostrophe produced by NFKC. Whitespace or end of text after
the quote establishes a boundary; ambiguous punctuation is masked further.
Never stop at a space or punctuation inside the span. Known absolute drive-letter
paths, double-separator UNC paths (including mixed separators), POSIX paths
containing at least two segments, and any token-start `~` (bare, named-home,
or followed by either separator) are masked to the end of the field; text
before the root survives and no part of the home name is exposed. A single separator
at token start (start of text, or after any character other than an ASCII letter
or digit, `_`, `.`, `~`, `-`, or another separator, after NFKC) begins a rooted
span when another separator follows in the same field. The first component
may contain spaces. A doubled separator never enters this tentative rule;
unresolved double-separator roots withhold the whole field. A token with an internal tilde followed by a separator,
such as `FIXTUR~1/`, starts a masked span at the token's beginning, including
stem characters such as parentheses, ampersands, apostrophes and exclamation
marks. Format characters are removed before finding that beginning.
Tilde words without a following separator,
such as `a~b`, stay unchanged. A later token-start home marker inside an active
path span remains ambiguous and withholds the whole field, including its prefix.
After masking, remaining rooted-path text withholds the
whole field, including quoted subfields: the fixed replacement is
`[G6_E_DIAGNOSTIC_PATH_WITHHELD] [withheld: local path G6 could not mask exactly]`.
Only explicit bracketed `[G6_*]` codes may be lifted from a masked or withheld
field. Bare and glued code-shaped path components stay hidden. Lifted codes
are de-duplicated, omit the primary isolation and withholding codes already
present as structure, and share a 64-character budget including brackets and
spaces. A code that does not fit is omitted whole. Bracketed text inside a
path is still treated as a code; this is a diagnostic masking limit.
Residual checks include drive-letter paths (including drive-relative forms),
device and UNC prefixes, file: URIs, `/Users` and `/home` (including those bare
roots), token-start tilde home forms, dollar variables (including braced forms), percent
variables (including one following component), and parent traversals to a root.
Single-segment slash words such as `/single` stay intact, as do relative slash
words. Raw fields are limited to 65,536 whole characters before masking;
masking and residual checks scan that bounded text in linear time.
On every diagnostic line, the whole prefix
before `:line:column:` is the file path, including spaces. A missing-Lean
message names `G6_LEAN` and gives the install guidance without echoing its value.
Isolation refusal text is built from the stable isolation code, a structured
count of distinct read-only folders requested by the confinement plan, and its
separately supplied `non_path_reason` when present. That reason is preserved
only after it is masked and escaped; a withheld reason keeps the isolation
code, the statement that Lean was not run, and the `g6 doctor` guidance outside
the withheld field. Room for that guidance is reserved before truncating the
optional diagnostic, including in the 300-character search candidate copy.
The public detail stays capped at 400
characters. Neither consumer extracts a reason from `Plan.why`. Until the bound
producer supplies that field, the refusal says "the isolation backend is
unavailable; run `g6 doctor` to see why". Both branches state that Lean was not
run and withhold folder names. The count describes requested folders, not the
unreadable subset, which the bound backend does not expose. Refusals lacking a
structured count report that the folder count is unavailable; unstructured
refusal prose is discarded. Ordinary exceptions while reading or evaluating
the optional reason select the interim doctor guidance without rendering the
exception. Non-Exception stop signals propagate unchanged.
Ordinary slash words such as `def/theorem`
and relative tokens such as `a/b` remain intact, as does text after a path.
The fixed Lean inspector also caps its detail at the source using that same
bridge-supplied cap. The checker passes inspector details through unchanged.
Diagnostic text does not change refusal codes or certificate acceptance.

Independently, expected obligation statements, model types and receipt
propositions are compiled in a separate Lean process. Its source contains the
fixed Prelude, the generated obligation inventory/claim dispatcher, opaque
world predicate declarations, and typed structural signatures represented as
axioms. It receives no world definition bodies, helper proofs, model regions,
evidence terms or policy definitions. Those axioms are placeholders in the
clean environment only; they never provide submitted certificate evidence.
The inspector imports this clean module into a separate environment and
compares its fully qualified `Expr` types structurally with the submitted
types. Before declaring structural signatures, the clean compiler independently
uses Lean's `#check_failure @name` to require that each owned name does not
already resolve in the Prelude, including aliases. It shares no alias-inventory
code with the environment diff. No submitted definition can supply a meaning for
an otherwise unknown expected name. Clean compilation errors, missing names,
malformed replies and resource limits refuse under the existing layout,
elaboration, output and runner codes.

Names and aliases already present in the Prelude remain usable in expected
statements. An alias introduced only by the submitted world cannot resolve
there. Dispatcher identity failures report a clean structural claim mismatch;
the dispatcher and executable dependency binding still applies before reduction.

Before normalization in Clean, the submitted claim dispatcher must have exactly
the clean dispatcher's type and value. Every referenced constant must exist in
Clean with the same type and universe parameters. Generated executable
dependencies, including shared matchers, must also have identical definitions;
this check follows their type/value dependencies transitively. Structural
signature axioms abstract submitted world bodies. A constant absent from Clean
is refused even if reduction would erase its reference.

These boundaries do not change the existing limit on a policy's own
definitions (the L1 residual), or the phase 1 refusal of a private native helper.
The test-only native-auxiliary allow-list remains a name-based limit (E3);
kernel replay does not authenticate a native axiom's origin. Reviewer tests
and their expected-failure markings are owned by the reviewer.

The minter alone declares `axiom r_<alias> : Receipt .<leaf> (<proposition>)`
inside the generated namespace. Each fully qualified axiom name has exactly
one JSON assumption entry with its full receipt id, leaf strength, exact
proposition digest, minter version, checker and subject. Aliases are local
identifiers, not receipt ids: `Change.r_obs1` can name a receipt whose id is
a full SHA-256 digest. A receipt reused by several obligations keeps one
axiom binding, not several invented evidence records.

The minter resolves ids in the chained receipt store, checks the body hash
and chain, and requires artifact binding to this patch. Pasted receipt
bodies and unknown ids are refused. Observation records alone do not count
as test receipts. For requirement support, the existing issuer's grounding
rule applies: independent author, frozen before the artifact, and a G6-made
negative control killed first. Replay independently repeats the resolution
and the issuer rule; Lean checks the resulting propositions and structure.

Absence of a failing receipt is a closed-world claim. It needs a tested
summary receipt bound to a ledger head, explicitly identifying all runs of
the check on the artifact at that head. Replay reconstructs this set from
the store; it cannot infer absence from a list of supporting axioms.

`claim_sha256` for an obligation hashes the exact UTF-8 Lean expression
after `=> ` in that obligation's generated `Obl.claim` branch (one line,
excluding the final LF). It does not hash the human-readable paraphrase or
the reducible name `Obl.claim .x`. For an assumption it hashes the exact
proposition text between the outer parentheses in its receipt axiom. Those
texts can differ: the sample observation supports one conjunct of the
conformance obligation. Standard logical axioms have no receipt or claim
digest. The replay reconstructs generated claims from the pinned contract
and inventory rather than trusting the submitted expression or its hash.

## JSON schema

The following tables specify every key. All keys are required, including
empty arrays and the three reporting sections `known_discharged`,
`known_unknowns`, `unknown_unknowns`. All nested objects are closed too.
`string` means a nonempty UTF-8 string, unless an explicit empty list is
allowed. `digest`, `integer`, `probability`, and `null` have the meanings
given above. There are no inferred defaults.

| Top-level key | Type and meaning |
|---|---|
| `schema` | Literal `g6.completion_certificate/1` |
| `contract` | Digest of the objective contract, including constraints, platforms, encodings, config paths |
| `artifact` | `{base: digest, patch: digest}`; patch review's artifact identity |
| `catalogue` | `{version: digest, inventory_receipt_ids: [digest]}`; pinned catalogue and complete inventory sources |
| `checker` | Object defined below |
| `known_discharged` | Array of discharged-row objects, defined below |
| `known_unknowns` | Object with exactly `not_established`, `assumptions`, `standing` |
| `unknown_unknowns` | Object with exactly `escape_rate`, `novelty_rate`, `capture_recapture`, `distance` |
| `tier` | `{reached: integer 0..3, why_not_next: string}`; highest proved permitted tier, or explanation that tier 3 is maximum |
| `second_checker` | `{replay_result_digest: digest, equal: boolean}` |
| `completion_state` | `verified`, `qualified-draft`, or `blocked-escalated` |

`checker` contains exactly:

| Key | Type and meaning |
|---|---|
| `lean_version` | Literal `4.32.0`, actually read from the program |
| `lean_sha256` | Digest of the executable actually run |
| `prelude_sha256` | Digest of the pinned prelude bytes |
| `certificate_sha256` | Digest of the complete Lean source bytes |
| `generator_sha256` | Digest of generator source |
| `minter_sha256` | Digest of minter source |
| `replay_sha256` | Digest of independent replay source |

For implementations spanning files, each source digest is the digest of
a canonical JSON array of `{path: string, sha256: digest}` entries sorted
by repository-relative POSIX path. For a single-file implementation it is
the raw file digest. The implementation's pinned manifest determines which
case applies; callers cannot choose a smaller file set.

Each `known_discharged` row has exactly:

| Key | Type and meaning |
|---|---|
| `obligation` | Obl constructor name, without namespace |
| `class` | Catalogue class `C1` through `C11` |
| `claim_text` | Readable statement, explicitly scoped to model or sampled code |
| `claim_sha256` | Digest of the exact generated proposition |
| `strength` | One of the six JSON strengths above |
| `evidence` | `{receipt_ids: [digest], lean_declaration: string}`; fully qualified evidence declaration, receipts it transitively uses (empty for pure proofs) |
| `minter_version` | Version of the pinned minter; present even for receipt-free rows |
| `sensitivity` | `{killed: integer, total: integer, surviving_mutants: [string]}` or literal `"not run"` |

Sensitivity counts obey `0 <= killed <= total`; each survivor is named and
the number of names is `total - killed`. At least one relevant killed mutant
is needed to call a row sensitive. A measured row with zero kills becomes
`notEstablished insensitive`, with survivors described in `next_action`;
it cannot remain discharged. If the budget ended, use `"not run"`, never
claim sensitivity. This reports unmeasured sensitivity without upgrading
evidence or a tier. For model properties, mutate code and re-observe
conformance samples; the row is sensitive when Lean rejects a sample.

`known_unknowns` has these required arrays:

| Key | Element type |
|---|---|
| `not_established` | `{obligation: string, class: C1..C11, claim_text: string, reason: Reason, next_action: string}` |
| `assumptions` | Assumption object below, one per axiom in the union of the printed dependency lists |
| `standing` | `[string]`, pinned catalogue limitations, including dynamic callers, undeclared platforms, model-to-code gap |

An assumption object has exactly `axiom` (fully qualified string),
`receipt_id` (digest or null), `strength` (strength string),
`claim_sha256` (digest or null), `basis` (who or what stands behind it),
`minter_version` (string or null), `checker` (string), and `subject` (string).
Standard logical axioms use null receipt, claim and minter fields and
`proved` as the ceiling, not an empirical strength assertion. Native
evaluation axioms use null receipt and minter fields, their proposition
digest, `bounded-checked`, and a basis naming compiled evaluation.
Minted assumptions require non-null receipt, proposition and minter fields
and one of the five leaf strengths. The `basis`, `checker` and `subject`
are resolved metadata, never a caller's authority to mint an axiom.

For a native-evaluation axiom, the fixed Lean 4.32.0 inspector emits JSON
evidence with `full_name` (the constant's full name), `type_expr` (Lean's
`reprStr` of the constant's actual type Expr), and `axioms` (the sorted,
unique full names returned by `collectAxioms` for that constant, including
the axiom itself). Expr representation preserves constructors, names,
universe levels and literal contents; it does not use proposition pretty
printing or whitespace normalization.

`claim_sha256` is SHA-256 of canonical JSON bytes for exactly
`{full_name, type_expr_sha256, axioms}`, where `type_expr_sha256` is SHA-256
of the inspector's `type_expr` string encoded as UTF-8. Canonical JSON uses
sorted keys, compact separators, ASCII escapes and no trailing newline.
The checker derives all three components from the compiled environment,
never from `subject` or a stored proposition literal. The native golden's
generator-produced `native_propositions.json` records those components
so its `certificate.json` digest can be independently recomputed.

`unknown_unknowns` is always present, with all four entries:

| Key | Object or literal |
|---|---|
| `escape_rate` | `{k, n, alpha, upper_bound, tier, task_class, measured_on, record_digest}` or `"unmeasured"` |
| `novelty_rate` | `{outside, window, upper_bound, record_digest}` or `"unmeasured"` |
| `capture_recapture` | `{n1, n2, overlap, estimate, se, unseen}` or `"not run"` |
| `distance` | `{in_range: boolean, out_of_range_features: [string], similar_measured_tasks: integer}` |

Escape `k,n` are integers with `0 <= k <= n`, `n > 0`; `alpha` and
`upper_bound` are probabilities; `tier` is 0..3; `task_class` is a string;
`measured_on` is an ISO `YYYY-MM-DD` date; `record_digest` resolves the
frozen calibration record and its independent ground truth. Recompute the
exact one-sided binomial upper bound from k, n, alpha using the existing
`g6.core.binomial.upper_bound(k, n, alpha)` numeric convention (conservative
bisection endpoint, tolerance 1e-12). This shared arithmetic primitive is
permitted; importing generator or minter helpers is not. Missing evidence is
`"unmeasured"`, not zero. Version changes invalidate measurements until
re-scoring on held-out records with the new pinned versions.

Novelty `outside,window` are integers with `0 <= outside <= window` and
`window > 0`. Its bound uses the alpha from the resolved incident-window
record. Never infer alpha from a nearby escape record. Capture-recapture
counts are nonnegative integers, `overlap <= min(n1,n2)`. Chapman estimate
is `(n1+1)*(n2+1)/(overlap+1)-1`, variance is
`(n1+1)*(n2+1)*(n1-overlap)*(n2-overlap)/((overlap+1)^2*(overlap+2))`,
`se` is its square root (`math.sqrt` on Python binary64 floats), and
`unseen = max(0, estimate-(n1+n2-overlap))`.
These three outputs are finite nonnegative numbers. The source records
must establish independent reviewers and reproduced defects; without them
use `"not run"`. Resolve measurement bases from the pinned records, never
from the illustrative golden data. A recomputed numerical field must
match its canonical JSON numeric representation exactly.

Distance features and their cutoffs come from the calibration record.
`in_range` is true exactly when no feature is out of range;
`similar_measured_tasks >= 0`. Missing range evidence conservatively gives
false, a named missing-evidence feature, and zero similar tasks. An
unmeasured escape rate or an out-of-range task forces tier 0 and an open
calibration row (`unmeasured` or `outOfRange`). An unmeasured novelty rate
caps tier at 1. Tier policy bars, alpha, allowed open rows and receipt
checker restrictions are frozen in the contract/calibration records,
not invented by the replay. Tier 3 additionally requires receipts minted
by a separate principal and a successful `leanchecker` check. No such
external-principal guarantee exists in a same-user install.

## State, replay and refusal

The issuer remains the authority for requirement status. Preserve the
existing exact state names. Mapping, in order:

1. A refuted obligation, conflict, doubtful integrity or checker disagreement
   gives `blocked-escalated`, and no certificate is issued.
2. `verified` is possible only if the existing issuer already gives it,
   there are no open rows and no leaf below `tested`.
3. Otherwise the state is `qualified-draft`, with the strength table beside it.

A checked model property is labelled proved for the model. Its sampled
Python conformance is a separate tested obligation. Do not combine these
labels or advertise Python correctness for all inputs.

Replay independently rebuilds obligations from contract and inventory
receipts, resolves each axiom, applies grounding and closed-world rules,
recomputes statuses, unknowns, tier and state. It must not import generator
or minter helpers. The comparison table is the canonical JSON object with
exactly `known_discharged`, `known_unknowns`, `unknown_unknowns`, `tier`,
`completion_state`, using the schemas and array orders above. The Lean-side
table uses actual checked status branches, per-declaration axiom replies
and checked tier theorem, enriched only with resolved pinned metadata.
The replay-side table is reconstructed independently. It is not sufficient
to hash or copy the submitted JSON and call that replay.

`second_checker.replay_result_digest` is SHA-256 of the replay table's
canonical bytes; `equal` reports exact byte equality of the two tables.
Unequal tables, missing replay, or a replay that cannot finish certifies
nothing. Disagreement gives `G6_E_CERTIFICATE_DISAGREEMENT` and
`blocked-escalated`. A false `equal` may describe a refusal diagnostic,
never an issued certificate. The second-checker metadata is excluded
from its own table digest to avoid a cycle.

Version 1 never silently samples obligations. The complete source must
fit the existing Lean limit of 20,000 lines and configured resource caps;
otherwise report not issued. No timeout, unreadable receipt or exhausted
budget counts as a proof or a passed check.

## The phase 1 checker

`g6.completion_certificate.checker.check_certificate(lean_source, certificate_json, spec=...)`
takes the two files' bytes and G6's generation spec and returns `verdict`, `reason_code`, `detail`,
the per-declaration `axioms` it read from Lean, and `issued`, which stays
false until the minter and the replay exist. Its steps, in order:

1. Byte faults: a BOM gives `G6_E_CERTIFICATE_BOM`, a CR byte gives
   `G6_E_CERTIFICATE_CRLF`; other non-canonical bytes, a schema breach or a
   missing or null required digest give `G6_E_CERTIFICATE_MALFORMED`. Every
   digest the schema requires is mandatory; null is allowed only where the
   schema allows it (standard axioms, and receipt fields of native axioms).
2. Digests derivable from the pair (source, prelude, claims, receipt
   propositions, replay table) are recomputed; a difference gives
   `G6_E_CERTIFICATE_DIGEST`. A receipt axiom whose leaf or name does not
   match its JSON entry gives `G6_E_CERTIFICATE_BINDING`.
3. The generated layout (prelude, namespace, inventory, claim branches,
   region markers and the exact trailer for these rows and this tier) is
   compared; a difference gives `G6_E_CERTIFICATE_LAYOUT`. An `import`
   gives `G6_E_LEAN_IMPORT_REFUSED`; more than 20,000 lines gives
   `G6_E_LEAN_INPUT_TOO_LARGE`. Model regions pass the model-source screen.
4. Status branches must be explicit and agree with the JSON rows
   (`G6_E_CERTIFICATE_LAYOUT`, `G6_E_CERTIFICATE_DISAGREEMENT`). The source is
   regenerated from G6's generation spec and compared (below); a missing spec
   gives `G6_E_CERTIFICATE_LAYOUT`. Every
   layout, shape, status and spec check runs before `lean --version`.
5. Lean: no program gives `G6_E_LEAN_LEAN_MISSING`, any version other than
   4.32.0 gives `G6_E_LEAN_VERSION_MISMATCH`; both mean not issued. Errors
   or a nonzero exit give `G6_E_LEAN_ELABORATION_FAILED`; a missing, extra
   or unreadable trailer reply gives `G6_E_LEAN_OUTPUT_UNRECOGNISED`.
6. Each row's dependencies set its ceiling as tabled above; a ceiling
   breach caused by a receipt gives `G6_E_CERTIFICATE_STRENGTH`.
7. Native-evaluation digests are derived by a second Lean run that prints
   each native axiom's type at the root, as specified above.

Diagnostics can additionally contain `G6_E_DIAGNOSTIC_PATH_WITHHELD` when
exact path masking cannot safely preserve a field. Its remedy class is `none`:
tell the person and keep the field withheld. This additive diagnostic code
does not replace the primary refusal code or change certificate acceptance.

`g6.completion_certificate.generator.generate(spec, nonce)` writes every
generated byte from G6's generation spec; only proof regions come from a
model. The spec is mandatory: the checker regenerates the source with the
submitted regions before Lean runs and refuses any byte difference, or a
missing spec, with `G6_E_CERTIFICATE_LAYOUT`.
The default runs Lean through G6's confined runner. Tests of trusted golden
input may pass their own runner where no isolation backend exists.

## Golden corpus contract

Each directory under `tests/completion_certificate/golden` contains both
files and canonical `expected.json`. The latter is a test oracle, not part
of the certificate schema. It has `verdict` (`accepted` or `refused`) and
`reason_code` (empty only for accepted); the valid case additionally has
`axioms`, a map from full declaration name to sorted exact dependencies.
Accepted means structurally accepted under the fixture's assumed receipt
bindings, not issuance against a real receipt store. These fixture ids do
not resolve to real measurements. A production minter must refuse them.

| Case | Expected reason | Observable fault |
|---|---|---|
| `valid` | Empty | Worked integer-cents example, tier 1, one open caller, qualified-draft |
| `forged_strength` | `G6_E_CERTIFICATE_LAYOUT` | Tested receipt supplied at proved strength: no generation spec regenerates it, refused before Lean (Lean alone reports a type mismatch) |
| `gap` | `G6_E_CERTIFICATE_LAYOUT` | Missing explicit `caller_export` status branch, refused before Lean (Lean alone reports Missing cases) |
| `gap_wildcard` | `G6_E_CERTIFICATE_LAYOUT` | Catch-all arm hides the missing explicit `caller_export` branch; Lean and tier theorem accept |
| `gap_default` | `G6_E_CERTIFICATE_LAYOUT` | `default` fills the missing explicit `caller_export` branch; Lean and tier theorem accept |
| `native_decide` | `G6_E_LEAN_NONSTANDARD_AXIOM` | Proved model evidence depends on a native-evaluation auxiliary axiom through a generated helper theorem |
| `extra_axiom` | `G6_E_LEAN_NONSTANDARD_AXIOM` | Proof depends on `Change.unbacked`, absent from the minted receipt bindings |
| `sorry` | `G6_E_LEAN_SORRY` | Lean accepts with warning but dependency list contains `sorryAx` |
| `non_canonical_bytes` | `G6_E_CERTIFICATE_CRLF` | Lean source uses CRLF |
| `non_canonical_bytes_bom` | `G6_E_CERTIFICATE_BOM` | Lean source begins with UTF-8 BOM |

Byte faults are refused before Lean. For otherwise canonical input, screen
model regions, status branches and the spec first (so sorry and a missing
branch are refused before Lean), then run Lean, then inspect
dependencies and receipt ceilings. The extra-axiom mutant deliberately
adds generated-region corruption: compare the fixed generated layout and
receipt bindings too. Even though Lean accepts its proof, it is refused.
Every digest derivable from a fixture's own bytes (source, prelude, claims
and the five-field replay comparison table) matches the rule above, unless
`expected.json` names that digest mismatch as the intended reason for refusal.
External artifact, receipt, measurement and implementation digests remain
illustrative. The native-evaluation mutant deliberately adds a generated
helper theorem so its dependency is observable outside model-region screening.
It declares that auxiliary axiom at the `bounded-checked` ceiling; only the
row's claimed `proved` strength violates the dependency rule.
The default-arm mutant supplies an explicit inhabitant to `default`, adding
no instance declaration or other command to the valid layout.
The other fixture metadata stays the same so each case isolates its stated defect.
