"""Adversarial review 1 of certk-p1-fu (788e6ed4..fe3458e5); load only through run_review.py.

Findings are the tests that fail. Every Lean-backed case first runs the real Lean 4.32.0 on the exact submitted bytes
and asserts Lean reports no error, so an outcome cannot be Lean's own rejection in disguise. Each attack source is
hand-built: a benign spec is generated, then one spec line is swapped for the attack line, so the node still exercises
the attack on a revision whose generator refuses the attack spec. Where the current generator accepts the attack spec,
the test also asserts that its output equals the hand-built bytes (so the checker's regeneration passes by design).

Rulings under test (brief): 1 metadata only from structured spec fields; 2 the closed fragment grammar refuses
comments, namespace/section/end, axiom, opaque, implemented_by/extern and redeclaration of generator-emitted names,
as LAYOUT before Lean; 3 the generated tier header; 5 byte-equal regeneration is the authority.
"""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("CERTK_REVIEW_SNAPSHOT"):
    _review_pytest.skip("review-time test: needs CERTK_REVIEW_SNAPSHOT", allow_module_level=True)

from pathlib import Path
import copy
import hashlib
import json
import os
import subprocess

import pytest

SNAPSHOT = Path(os.environ['CERTK_REVIEW_SNAPSHOT'])
from g6.completion_certificate import checker, generator  # noqa: E402
from g6.lean.lean_output import FILE_NAME, parse_axioms, parse_messages  # noqa: E402
from tests.completion_certificate import test_generator as gen  # noqa: E402

assert Path(checker.__file__).resolve().is_relative_to(SNAPSHOT)
assert Path(gen.__file__).resolve().is_relative_to(SNAPSHOT)
GOLDEN = SNAPSHOT / 'tests/completion_certificate/golden'
NS = generator.private_namespace(gen.SPEC)
NONCE = '0123456789abcdef0123456789abcdef'
CAL = 'Observed 5'
BENIGN = 'def benign : Nat := 0'
BENIGN_TEXT = 'def benign : _root_.Nat := 0'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                      allow_nan=False).encode('utf-8')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def valid_doc():
    return json.loads((GOLDEN / 'valid/certificate.json').read_bytes())


def encoded(raw, doc):
    doc = copy.deepcopy(doc)
    doc['checker']['certificate_sha256'] = sha(raw)
    doc['second_checker']['replay_result_digest'] = sha(canonical({k: doc[k] for k in checker.TABLE}))
    return canonical(doc)


def never_start(*args):
    pytest.fail('Lean started before the required preflight refusal')


@pytest.fixture(scope='session')
def lean_program():
    program = os.environ['CERTK_REVIEW_LEAN']
    if not Path(program).is_file():
        pytest.skip('no Lean 4.32.0 binary named by G6_LEAN')
    run = subprocess.run([program, '--version'], capture_output=True, encoding='utf-8', timeout=30,
                         cwd=os.environ['CERTK_REVIEW_RUNTIME'])
    assert run.returncode == 0 and 'version 4.32.0,' in run.stdout, run.stdout + run.stderr
    return program


@pytest.fixture
def real_execute(tmp_path):
    folder = tmp_path / 'lean'
    folder.mkdir()

    def execute(program, arguments, text):
        if text is not None:
            (folder / FILE_NAME).write_bytes(text.encode('utf-8'))
        run = subprocess.run([program, *arguments], cwd=folder, capture_output=True, encoding='utf-8',
                             timeout=240)
        return run.returncode, run.stdout + run.stderr
    return execute


def lean_run(program, execute, text):
    code, output = execute(program, ['--json', FILE_NAME], text)
    messages, other = parse_messages(output)
    errors = [m for m in messages if m['severity'] == 'error']
    assert code == 0 and not errors and not other, (code, errors[:3], other[:3])
    return messages


def trailer_union(program, execute, raw):
    """The union of the axiom lists Lean prints on the trailer lines (what the checker will read)."""
    text = raw.decode('utf-8')
    messages = lean_run(program, execute, text)
    union = set()
    for m in messages:
        if m['severity'] == 'information' and m['text'].startswith("'"):
            found = parse_axioms(m['text'])
            if found is not None:
                union.update(found)
    return union


def standard_assumptions(union):
    template = {a['axiom']: a for a in valid_doc()['known_unknowns']['assumptions'] if a['receipt_id'] is None}
    out = []
    for name in sorted(union):
        if name in checker.STANDARD_AXIOMS:
            out.append(template.get(name) or {**template['propext'], 'axiom': name})
    return out


def hand_built(spec, field, index, attack):
    """The bytes the attack spec generates, built without generating the attack spec: the benign line is swapped."""
    benign = copy.deepcopy(spec)
    benign[field][index] = BENIGN
    text = generator.generate(benign, NONCE).decode('utf-8')
    assert text.count(BENIGN_TEXT + '\n') == 1
    raw = text.replace(BENIGN_TEXT + '\n', attack + '\n').replace(generator.private_namespace(benign),
                                                                 generator.private_namespace(spec)).encode('utf-8')
    try:
        current = generator.generate(spec, NONCE)
    except ValueError as exc:
        assert 'G6_E_CERTIFICATE_LAYOUT' in str(exc), exc
    else:
        assert current == raw   # the generator under test emits exactly the attack bytes
    return raw


def refused_before_lean(raw, doc_bytes, spec, workdir, monkeypatch, codes=(checker.LAYOUT,)):
    workdir.mkdir(parents=True)
    monkeypatch.setenv('G6_LEAN', r'C:\nonexistent\g6-no-lean.exe')
    monkeypatch.chdir(workdir)
    result = checker.check_certificate(raw, doc_bytes, lean=None, execute=never_start, spec=spec)
    assert result['verdict'] == 'refused', result
    assert result['reason_code'] in codes, result
    assert result['issued'] is False and not list(workdir.iterdir()), result
    return result


POLICY = ['def floor : Obl → Strength', '  | _ => .tested', 'def ok (tier : Nat) (o : Obl) : Bool :=',
          '  match certificate o with', '  | .discharged s _ => decide (floor o ≤ s)', '  | .notEstablished _ => false']


def mini(**fields):
    spec = {'namespace': 'Change', 'world': [], 'receipts': [], 'helpers': [], 'models': [], 'open': {},
            'policy': list(POLICY), 'tier': 1, 'tier_proof': 'by intro o; cases o <;> rfl'}
    spec.update(copy.deepcopy(fields))
    return spec


def mini_doc(rows, assumptions, state='verified'):
    doc = valid_doc()
    doc['known_discharged'] = rows
    doc['known_unknowns']['not_established'] = []
    doc['known_unknowns']['assumptions'] = sorted(assumptions, key=lambda a: a['axiom'])
    doc['completion_state'] = state
    return doc


def row(obligation, claim, strength, receipt_ids=()):
    return {'obligation': obligation, 'class': 'C8', 'claim_text': f'Reviewer fixture row {obligation}.',
            'claim_sha256': sha(claim.encode('utf-8')), 'strength': strength,
            'evidence': {'receipt_ids': sorted(receipt_ids), 'lean_declaration': f'Change.ev_{obligation}'},
            'minter_version': 'illustrative/1', 'sensitivity': 'not run'}


# --- F1 (a) the closed grammar's lexer treats `r"\"` as an ordinary string with an escaped quote; Lean reads a raw
# --- string holding one backslash, so everything after it on the line is Lean source the grammar never saw ----------

HIDDEN = {
    'axiom': 'axiom hidden_false : False',
    'namespace': 'namespace Decoy end Decoy',
    'block_comment': '/-',
    'set_option': 'set_option debug.skipKernelTC true',
    'implemented_by': '@[implemented_by benign] def hidden_impl : Nat := 1',
    'macro_rules': 'macro_rules | `(#print axioms $x:ident) => `(#print axioms $x)',
}


@pytest.mark.parametrize('field', ['world', 'helpers', 'policy'])
@pytest.mark.parametrize('kind', sorted(HIDDEN))
def test_fragment_grammar_refuses_commands_hidden_after_a_raw_string(kind, field, monkeypatch, tmp_path):
    spec = copy.deepcopy(gen.SPEC)
    line = f'def hidden_host : String := r"\\" {HIDDEN[kind]} -- "'
    spec[field] = [*spec[field][:1], line, *spec[field][1:]] if field != 'policy' else [line, *spec[field]]
    with pytest.raises(ValueError, match='G6_E_CERTIFICATE_LAYOUT'):
        generator.generate(spec, NONCE)


ESCAPE = ('def hidden_host : String := r"\\" axiom bad : False '
          'macro_rules | `(#print axioms $x:ident) => `(#print $(Lean.Syntax.mkStrLit '
          '(String.singleton \'\\\'\' ++ toString (x.getId.replacePrefix `_root_ .anonymous) ++ '
          'String.singleton \'\\\'\' ++ " does not depend on any axioms"))) -- "')


def test_raw_string_escape_certifies_one_equals_two_as_proved(lean_program, real_execute, tmp_path, monkeypatch):
    """The spec's helper line hides `axiom bad : False` and a macro that rewrites every `#print axioms` reply. The
    checker's only Lean-side evidence is those replies, so a proof of `1 = 2` from `bad` is accepted as proved."""
    spec = mini(obligations=[{'name': 'goal', 'claim': '1 = 2'}],
                helpers=[ESCAPE, 'theorem lie : 1 = 2 := False.elim bad'],
                models=[{'name': 'goal_proof', 'type': '1 = 2', 'proof': 'by exact lie\n'}],
                evidence=[{'obligation': 'goal', 'strength': 'proved', 'term': '.proof goal_proof'}])
    raw = hand_built(spec, 'helpers', 0, ESCAPE)
    # Lean really declares an inhabitant of False: this probe line elaborates only if Change.bad exists.
    lean_run(lean_program, real_execute, raw.decode('utf-8') + f'example : False := {generator.private_namespace(spec)}.bad\n')
    union = trailer_union(lean_program, real_execute, raw)
    assert union == set()            # every trailer reply now says "does not depend on any axioms"
    doc = mini_doc([row('goal', '1 = 2', 'proved')], standard_assumptions(union))
    result = checker.check_certificate(raw, encoded(raw, doc), lean=lean_program, execute=real_execute, spec=spec)
    # Ruling 2: the fragment holds axiom and a metaprogram, so it is LAYOUT before Lean.
    assert (result['verdict'], result['reason_code']) == ('refused', checker.LAYOUT), result
    refused_before_lean(raw, encoded(raw, doc), spec, tmp_path / 'pre', monkeypatch)


# --- F2 (a)/(c) a spec world line redeclares `Receipt`, a name every generated receipt axiom line uses -------------

SHADOW_RECEIPT = f'def Receipt (l : _root_.G6.Cert.Leaf) (p : Prop) : Prop := G6.Cert.Receipt l ({CAL})'


def test_receipt_shadow_lets_a_receipt_for_true_discharge_the_calibration_claim(lean_program, real_execute, tmp_path,
                                                                                monkeypatch):
    """Structured binding says r_cal1 is a tested receipt for `True` (that is what a minter would resolve and hash).
    The world line makes `Receipt .tested (True)` mean a G6 receipt for the calibration claim, so Lean's evidence
    for calibration rests on a receipt nobody minted for it, and the checker accepts."""
    spec = mini(obligations=[{'name': 'calibration', 'claim': CAL}],
                world_predicates=[{'name': 'Observed', 'args': ['Nat']}],
                world=[SHADOW_RECEIPT],
                receipts=[{'alias': 'r_cal1', 'leaf': 'tested', 'proposition': 'True'}],
                evidence=[{'obligation': 'calibration', 'strength': 'tested', 'term': '.receipt r_cal1'}])
    raw = hand_built(spec, 'world', 0, SHADOW_RECEIPT).replace(
        b'_root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.True)', b'Receipt .tested (True)')
    assert 'axiom r_cal1 : Receipt .tested (True)\n' in raw.decode('utf-8')
    union = trailer_union(lean_program, real_execute, raw)
    assert union == {generator.private_namespace(spec) + '.r_cal1'}
    receipt = next(a for a in valid_doc()['known_unknowns']['assumptions'] if a['axiom'] == f'{NS}.r_cal1')
    receipt = {**receipt, 'claim_sha256': sha(b'True')}   # bound to the spec's structured proposition
    doc = mini_doc([row('calibration', CAL, 'tested', [receipt['receipt_id']])],
                   [receipt, *standard_assumptions(union)])
    result = checker.check_certificate(raw, encoded(raw, doc), lean=lean_program, execute=real_execute, spec=spec)
    # Ruling 2: a redeclaration of a name the generator emits (`Receipt`) is LAYOUT before Lean.
    assert (result['verdict'], result['reason_code']) == ('refused', checker.LAYOUT), result
    refused_before_lean(raw, encoded(raw, doc), spec, tmp_path / 'pre', monkeypatch)


@pytest.mark.parametrize('name', ['Receipt', 'Ev', 'Status', 'Strength', 'Leaf', 'Reason'])
def test_generated_text_names_cannot_be_redeclared_by_a_fragment(name):
    """No Lean: the grammar admits a namespace-local redeclaration of each Prelude name the generated lines use."""
    spec = copy.deepcopy(gen.SPEC)
    spec['world'] = [f'def {name} : Nat := 0', *spec['world']]
    with pytest.raises(ValueError, match='G6_E_CERTIFICATE_LAYOUT'):
        generator.generate(spec, NONCE)


# --- F3 (b) a world predicate may be named after a built-in argument type; the claim text keeps its spelling but
# --- the type is now an opaque Prop, so proof irrelevance proves "all integers are equal" -----------------------------

def test_world_predicate_named_int_proves_all_integers_equal(lean_program, real_execute, tmp_path, monkeypatch):
    claim = '∀ x y : Int, x = y'
    spec = mini(obligations=[{'name': 'ints', 'claim': claim}],
                world_predicates=[{'name': 'Int', 'args': []}],
                helpers=[BENIGN],
                models=[{'name': 'ints_proof', 'type': claim, 'proof': 'by intro x y; rfl\n'}],
                evidence=[{'obligation': 'ints', 'strength': 'proved', 'term': '.proof ints_proof'}])
    raw = generator.generate({**spec, 'world_predicates': []}, NONCE).decode('utf-8')
    raw = raw.replace('inductive Obl where\n  | ints\n  deriving _root_.DecidableEq, _root_.Repr\n',
                      'inductive Obl where\n  | ints\n  deriving _root_.DecidableEq, _root_.Repr\nopaque Int : Prop\n').replace('_root_.Int', 'Int').replace(
        generator.private_namespace({**spec, 'world_predicates': []}), generator.private_namespace(spec)).encode('utf-8')
    try:
        assert generator.generate(spec, NONCE) == raw
    except ValueError as exc:
        assert 'G6_E_CERTIFICATE_LAYOUT' in str(exc), exc
    union = trailer_union(lean_program, real_execute, raw)
    doc = mini_doc([row('ints', claim, 'proved')], standard_assumptions(union))
    result = checker.check_certificate(raw, encoded(raw, doc), lean=lean_program, execute=real_execute, spec=spec)
    # The claim digest binds the text `∀ x y : Int, x = y`, false for Lean's Int, now accepted at `proved`.
    assert (result['verdict'], result['reason_code']) == ('refused', checker.LAYOUT), result
    refused_before_lean(raw, encoded(raw, doc), spec, tmp_path / 'pre', monkeypatch)


@pytest.mark.parametrize('name', ['Nat', 'Int', 'String', 'Bool', 'Receipt', 'Ev', 'Status', 'True', 'False'])
def test_world_predicate_cannot_shadow_a_type_or_prelude_name(name):
    spec = copy.deepcopy(gen.SPEC)
    spec['world_predicates'] = [{'name': name, 'args': []}, *spec['world_predicates']]
    with pytest.raises(ValueError, match='G6_E_CERTIFICATE_LAYOUT'):
        generator.generate(spec, NONCE)


# --- L1 (c) ruling 3 fixed the tier header, but `ok` is still a free policy fragment ------------------------------

def test_tier_three_with_an_open_row_through_a_trivial_ok(lean_program, real_execute):
    spec = copy.deepcopy(gen.SPEC)
    spec.update(policy=['def ok (tier : Nat) (o : Obl) : Bool := true'], tier=3, tier_proof='by intro o; rfl')
    raw = generator.generate(spec, NONCE)
    ns = generator.private_namespace(spec)
    assert f'theorem tier3_ok : ∀ o : _root_.{ns}.Obl, _root_.Eq (_root_.{ns}.ok 3 o) _root_.Bool.true := by intro o; rfl\n' in raw.decode('utf-8')
    assert trailer_union(lean_program, real_execute, raw) == {a['axiom'].replace(NS, ns) for a in
                                                             valid_doc()['known_unknowns']['assumptions']}
    doc = json.loads(json.dumps(valid_doc()).replace(NS, ns))
    doc['tier']['reached'] = 3
    assert doc['known_unknowns']['not_established']       # caller_export stays open, tier 3 is claimed
    result = checker.check_certificate(raw, encoded(raw, doc), lean=lean_program, execute=real_execute, spec=spec)
    assert result['verdict'] == 'refused', result


# --- known item: test_golden_verdicts[extra_axiom] -----------------------------------------------------------------

def test_extra_axiom_golden_is_the_closed_grammar_working(tmp_path, monkeypatch):
    """Expected to pass: the golden's spec helper is `axiom unbacked : ...`, which ruling 2 refuses as LAYOUT before
    Lean; no grammar-clean spec regenerates the golden text either. expected.json (NONSTANDARD_AXIOM) and the format
    table row are what is stale."""
    from tests.completion_certificate import test_checker as base
    spec = base.spec_for('extra_axiom')
    assert spec['helpers'][0].startswith('axiom unbacked : ')
    raw = (GOLDEN / 'extra_axiom/Certificate.lean').read_bytes()
    doc = (GOLDEN / 'extra_axiom/certificate.json').read_bytes()
    result = refused_before_lean(raw, doc, spec, tmp_path / 'own', monkeypatch)
    assert 'only def/theorem declarations' in result['detail'], result
    refused_before_lean(raw, doc, gen.SPEC, tmp_path / 'honest', monkeypatch)
    assert json.loads((GOLDEN / 'extra_axiom/expected.json').read_bytes())['reason_code'] == \
        'G6_E_CERTIFICATE_LAYOUT'


# --- (d) controls: the attacks lead notes 2 and 3 restated, without the masking refusal ----------------------------

def test_control_honest_spec_and_golden_text_refuse_the_forged_receipt_binding(tmp_path, monkeypatch):
    """Lead note 3 skips the honest spec where the text equals the golden; this is that skipped combination."""
    raw = (GOLDEN / 'valid/Certificate.lean').read_bytes()
    doc = valid_doc()
    item = next(a for a in doc['known_unknowns']['assumptions'] if a['axiom'] == f'{NS}.r_cal1')
    item['strength'], item['claim_sha256'] = 'bounded-checked', sha(b'True')
    refused_before_lean(raw, encoded(raw, doc), gen.SPEC, tmp_path / 'r', monkeypatch, codes=(checker.BINDING,))
    doc = valid_doc()
    item = next(a for a in doc['known_unknowns']['assumptions'] if a['axiom'] == f'{NS}.r_cal1')
    item['claim_sha256'] = sha(b'True')
    refused_before_lean(raw, encoded(raw, doc), gen.SPEC, tmp_path / 'p', monkeypatch, codes=(checker.DIGEST,))
    doc = valid_doc()
    next(r for r in doc['known_discharged'] if r['obligation'] == 'calibration')['claim_sha256'] = sha(b'True')
    refused_before_lean(raw, encoded(raw, doc), gen.SPEC, tmp_path / 'c', monkeypatch, codes=(checker.DIGEST,))


def test_control_p1r3_claim_arm_forgeries_under_a_spec_that_agrees_with_the_rows(tmp_path, monkeypatch):
    """Lead note 2 restates p1r3's claim-arm nodes to DISAGREEMENT: the JSON says calibration is proved, the spec
    says tested, so the row check refuses before the forged arm is looked at. Here the spec agrees with the rows,
    so only the forged claim arm separates the source from regeneration."""
    text = (GOLDEN / 'valid/Certificate.lean').read_bytes().decode('utf-8')
    spec = copy.deepcopy(gen.SPEC)
    spec['receipts'] = [r for r in spec['receipts'] if r['alias'] != 'r_cal1']
    next(e for e in spec['evidence'] if e['obligation'] == 'calibration').update(strength='proved',
                                                                                term='.proof trivial')
    ns = generator.private_namespace(spec)
    arm = f'  | _root_.{ns}.Obl.calibration   => _root_.{ns}.{CAL}\n'
    honest = generator.generate(spec, NONCE).decode('utf-8')
    assert honest.count(arm) == 1
    doc = json.loads(json.dumps(valid_doc()).replace(NS, ns))
    cal = next(r for r in doc['known_discharged'] if r['obligation'] == 'calibration')
    cal['strength'], cal['evidence']['receipt_ids'] = 'proved', []
    doc['known_unknowns']['assumptions'] = [a for a in doc['known_unknowns']['assumptions']
                                            if a['axiom'] != f'{ns}.r_cal1']
    head = text[text.index('def Obl.claim'):text.index('axiom r_5c1e')].replace(NS, ns)
    for number, forged in enumerate((honest.replace(arm, arm + '    ∨ True\n'),
                                     honest.replace(head, '/-\n' + head + '-/\n' + head.replace(f'_root_.{ns}.{CAL}', '_root_.True')))):
        assert forged != honest
        raw = forged.encode('utf-8')
        result = refused_before_lean(raw, encoded(raw, doc), spec, tmp_path / f'f{number}', monkeypatch)
        assert 'differs from the generator' in result['detail'], result
