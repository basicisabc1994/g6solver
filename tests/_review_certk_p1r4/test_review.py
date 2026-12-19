"""Adversarial certificate kernel phase 1 review 4 (8a43e84a..788e6ed4); load only through run_review.py.

Findings are the tests that fail. Every Lean-backed case first runs the real Lean 4.32.0 on the generated source and
asserts Lean reports no error, so a refusal by the checker cannot be Lean's own rejection in disguise. Every source
here is the shared generator's own output for the spec passed to the checker, so byte equality holds by construction:
what is under test is what the checker binds the JSON to once regeneration has passed.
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
from g6.lean.lean_output import FILE_NAME, parse_messages  # noqa: E402
from tests.completion_certificate import test_generator as gen  # noqa: E402

assert Path(checker.__file__).resolve().is_relative_to(SNAPSHOT)
assert Path(gen.__file__).resolve().is_relative_to(SNAPSHOT)
GOLDEN = SNAPSHOT / 'tests/completion_certificate/golden'
NS = generator.private_namespace(gen.SPEC)
CAL_TEXT = 'Observed 5'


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


def arms(names, bodies):
    """The generator's arm layout (generator._arms), restated so the test does not lean on a private helper."""
    width = max(map(len, names))
    return [f'  | .{name.ljust(width)} => {body}' for name, body in zip(names, bodies)]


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
    def execute(program, arguments, text):
        if text is not None:
            (tmp_path / FILE_NAME).write_bytes(text.encode('utf-8'))
        run = subprocess.run([program, *arguments], cwd=tmp_path, capture_output=True, encoding='utf-8',
                             timeout=240)
        return run.returncode, run.stdout + run.stderr
    return execute


def lean_accepts(program, execute, raw):
    code, output = execute(program, ['--json', FILE_NAME], raw.decode('utf-8'))
    messages, other = parse_messages(output)
    errors = [m for m in messages if m['severity'] == 'error']
    assert code == 0 and not errors and not other, (code, errors[:3], other[:3])


def check(raw, doc, spec, program, execute):
    return checker.check_certificate(raw, encoded(raw, doc), lean=program, execute=execute, spec=spec)


# LEAD NOTE 3 2026-12-09 (certk-p1-fu): fu repair 1's closed spec grammar refuses these forged specs inside
# generator.generate (ValueError G6_E_CERTIFICATE_LAYOUT), so the original fixtures can no longer be generated. An
# attacker need not use the generator. Each node therefore keeps its attack as hand-built Lean text: the golden bytes
# plus the decoy, with no generate() call. Lean must still accept that text, and check_certificate must refuse it
# before Lean under both the forged spec and the honest spec. The generate() refusal is asserted on top, never
# instead. The asserts are: refused; Lean never invoked (G6_LEAN names a missing program, lean=None, never_start);
# nothing issued or written; a stable G6_E_CERTIFICATE_* code (DISAGREEMENT, LAYOUT, BINDING or DIGEST).
GOLDEN_TEXT = (GOLDEN / 'valid/Certificate.lean').read_bytes().decode('utf-8')
CAL_RECEIPT = f'axiom r_cal1 : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.{NS}.Obl.claim .calibration)\n'
WORLD_LAST = 'def discount (t p : _root_.Nat) : _root_.Nat := t - t * p / 100\n'
TIER1 = f'theorem tier1_ok : ∀ o : _root_.{NS}.Obl, _root_.Eq (_root_.{NS}.ok 1 o) _root_.Bool.true := by intro o; cases o <;> rfl\n'


def hand_built(*edits):
    text = GOLDEN_TEXT
    for old, new in edits:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    return text.encode('utf-8')


def generate_refuses(spec):
    with pytest.raises(ValueError, match='G6_E_CERTIFICATE_LAYOUT'):
        generator.generate(spec, gen.NONCE)


def refused_before_lean(raw, doc, specs, workdir, monkeypatch):
    monkeypatch.setenv('G6_LEAN', r'C:\nonexistent\g6-no-lean.exe')
    for number, spec in enumerate(specs):
        folder = workdir / f'cwd{number}'
        folder.mkdir(parents=True)
        monkeypatch.chdir(folder)
        result = checker.check_certificate(raw, encoded(raw, doc), lean=None, execute=never_start, spec=spec)
        assert result['verdict'] == 'refused', result
        # The honest spec meets the JSON's own binding checks first (BINDING, DIGEST: the codes the original
        # assertions named); all of them are stable codes and all come before Lean.
        assert result['reason_code'] in (checker.DISAGREEMENT, checker.LAYOUT, checker.BINDING, checker.DIGEST), result
        assert result['issued'] is False and not list(folder.iterdir()), result


# --- (b)/(c) the JSON's receipt binding is read from the regenerated text by regex, not from spec['receipts'] -------

RECEIPT_DECOYS = {
    # A block comment in the spec's helper lines: Lean never sees the decoy declaration.
    'comment': ['/-', 'axiom r_cal1 : _root_.G6.Cert.Receipt .bounded (True)', '-/'],
    # A nested namespace: Lean declares Change.Decoy.r_cal1, never used; the parser files it as Change.r_cal1.
    'namespace': ['namespace Decoy', 'axiom r_cal1 : _root_.G6.Cert.Receipt .bounded (True)', 'end Decoy'],
}


@pytest.mark.parametrize('kind', sorted(RECEIPT_DECOYS))
def test_receipt_binding_is_the_spec_receipt_not_a_helper_decoy(kind, lean_program, real_execute, tmp_path,
                                                                monkeypatch):
    spec = copy.deepcopy(gen.SPEC)
    real = next(r for r in spec['receipts'] if r['alias'] == 'r_cal1')
    assert (real['leaf'], real['proposition']) == ('tested', 'Obl.claim .calibration')
    spec['helpers'] = list(RECEIPT_DECOYS[kind])
    generate_refuses(spec)  # LEAD NOTE 3: on top of the hand-built attack below
    raw = hand_built((CAL_RECEIPT, CAL_RECEIPT + '\n'.join(RECEIPT_DECOYS[kind]) + '\n'))
    assert f'axiom r_cal1 : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.{NS}.Obl.claim .calibration)\n' in raw.decode('utf-8')
    lean_accepts(lean_program, real_execute, raw)
    doc = valid_doc()
    item = next(a for a in doc['known_unknowns']['assumptions'] if a['axiom'] == f'{NS}.r_cal1')
    # The JSON binds Lean's Change.r_cal1 (a tested receipt for the calibration claim) to a bounded receipt for True:
    # a receipt minted for a trivial proposition would discharge the calibration obligation.
    item['strength'], item['claim_sha256'] = 'bounded-checked', sha(b'True')
    refused_before_lean(raw, doc, (spec, gen.SPEC), tmp_path / 'checks', monkeypatch)


def test_claim_digest_is_the_spec_claim_not_a_world_decoy(lean_program, real_execute, tmp_path, monkeypatch):
    spec = copy.deepcopy(gen.SPEC)
    names = [o['name'] for o in spec['obligations']]
    decoy = ['True' if o['name'] == 'calibration' else o['claim'] for o in spec['obligations']]
    assert spec['obligations'][names.index('calibration')]['claim'] == CAL_TEXT
    decoy_lines = ['/-', 'def Obl.claim : Obl → Prop', *arms(names, decoy), '-/']
    spec['world'] += decoy_lines
    generate_refuses(spec)  # LEAD NOTE 3: on top of the hand-built attack below
    raw = hand_built((WORLD_LAST, WORLD_LAST + '\n'.join(decoy_lines) + '\n'))
    lean_accepts(lean_program, real_execute, raw)
    doc = valid_doc()
    row = next(r for r in doc['known_discharged'] if r['obligation'] == 'calibration')
    assert row['claim_sha256'] == sha(CAL_TEXT.encode('utf-8'))
    # The JSON says the calibration obligation is the proposition True; Lean checked the Observed escape bound.
    row['claim_sha256'] = sha(b'True')
    refused_before_lean(raw, doc, (spec, gen.SPEC), tmp_path / 'checks', monkeypatch)


# --- (b) the tier theorem's statement is never checked: the spec's policy lines alone decide what tier<t>_ok says --

@pytest.mark.parametrize('tier', [1, 3])
def test_tier_theorem_must_state_the_tier_bar(tier, lean_program, real_execute, tmp_path, monkeypatch):
    spec = copy.deepcopy(gen.SPEC)
    spec['policy'], spec['tier'] = [f'theorem tier{tier}_ok : True := trivial'], tier
    generate_refuses(spec)  # LEAD NOTE 3: on top of the hand-built attack below
    weak = f'theorem tier{tier}_ok : True := trivial\n'
    # Tier 1: the weak bar replaces the real theorem. Tier 3: it is added beside it (the trailer still names tier1_ok).
    raw = hand_built((TIER1, weak if tier == 1 else weak + TIER1))
    lean_accepts(lean_program, real_execute, raw)
    doc = valid_doc()
    doc['tier']['reached'] = tier
    # The format: "The selected theorem proves `forall o, ok t o = true`". Here it proves True, with an open row.
    refused_before_lean(raw, doc, (spec, gen.SPEC), tmp_path / 'checks', monkeypatch)


# --- controls (expected to pass): what regeneration and exact names already refuse ----------------------------------

@pytest.mark.parametrize('region', [
    'by exact (by_elab Lean.mkConst Nat)\n',     # by_elab is a core term: the grammar admits it, Lean has no Lean.*
    'by decide\n',                           # NBSP: Python strips it, Lean does not read it as space
    'by\n  intro t p\nomega\n',                   # a dedented tactic ends the by block
], ids=['by_elab', 'nbsp', 'dedent'])
def test_control_model_region_escapes_never_accept(region, lean_program, real_execute):
    spec = copy.deepcopy(gen.SPEC)
    spec['models'][0]['proof'] = region
    raw = generator.generate(spec, gen.NONCE)
    result = check(raw, valid_doc(), gen.SPEC, lean_program, real_execute)
    assert result['verdict'] == 'refused', result


def test_control_namespaced_receipt_name_axiom_is_not_a_receipt(lean_program, real_execute, tmp_path, monkeypatch):
    spec = copy.deepcopy(gen.SPEC)
    spec['helpers'] = ['namespace Decoy', 'axiom r_cal1 : Obl.claim .calibration', 'end Decoy']
    ev = next(e for e in spec['evidence'] if e['obligation'] == 'calibration')
    ev.update(strength='proved', term='.proof Decoy.r_cal1')
    generate_refuses(spec)  # LEAD NOTE 3: on top of the hand-built attack below
    raw = hand_built(
        (CAL_RECEIPT, CAL_RECEIPT + 'namespace Decoy\naxiom r_cal1 : Obl.claim .calibration\nend Decoy\n'),
        (f'theorem ev_calibration : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.tested (_root_.{NS}.Obl.claim _root_.{NS}.Obl.calibration) := .receipt _root_.{NS}.r_cal1\n',
         'theorem ev_calibration : _root_.G6.Cert.Ev .proved (Obl.claim .calibration) := .proof Decoy.r_cal1\n'),
        (f'  | _root_.{NS}.Obl.calibration   => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.{NS}.ev_calibration\n',
         '  | .calibration   => .discharged .proved ev_calibration\n'))
    lean_accepts(lean_program, real_execute, raw)
    doc = valid_doc()
    row = next(r for r in doc['known_discharged'] if r['obligation'] == 'calibration')
    row['strength'], row['evidence']['receipt_ids'] = 'proved', []
    cal = next(a for a in doc['known_unknowns']['assumptions'] if a['axiom'] == f'{NS}.r_cal1')
    cal['axiom'] = f'{NS}.Decoy.r_cal1'
    doc['known_unknowns']['assumptions'].sort(key=lambda a: a['axiom'])
    refused_before_lean(raw, doc, (spec, gen.SPEC), tmp_path / 'checks', monkeypatch)


def test_control_spec_world_false_axiom_with_real_lean(lean_program, real_execute, tmp_path, monkeypatch):
    spec = copy.deepcopy(gen.SPEC)
    spec['world'].append('axiom _native_forge : False')
    forged_model = f"theorem forged_model : {spec['models'][0]['type']} := False.elim _native_forge"
    spec['helpers'] = [forged_model]
    spec['models'][0]['proof'] = 'by exact forged_model\n'
    generate_refuses(spec)  # LEAD NOTE 3: on top of the hand-built attack below
    raw = hand_built(
        (WORLD_LAST, WORLD_LAST + 'axiom _native_forge : False\n'),
        (CAL_RECEIPT, CAL_RECEIPT + forged_model + '\n'),
        (f'by intro t p; unfold _root_.{NS}.discount; omega\n-- G6_CERT_MODEL_END {NS}.n1_model_proof\n',
         f'by exact forged_model\n-- G6_CERT_MODEL_END {NS}.n1_model_proof\n'))
    lean_accepts(lean_program, real_execute, raw)
    doc = valid_doc()
    doc['known_unknowns']['assumptions'].append({
        'axiom': f'{NS}._native_forge', 'receipt_id': None, 'minter_version': None, 'strength': 'bounded-checked',
        'claim_sha256': sha(b'False'), 'basis': 'compiled evaluation', 'checker': 'Lean 4.32.0', 'subject': 'model'})
    doc['known_unknowns']['assumptions'].sort(key=lambda a: a['axiom'])
    refused_before_lean(raw, doc, (spec, gen.SPEC), tmp_path / 'checks', monkeypatch)


def test_control_forged_strength_under_its_own_spec_is_still_refused_by_lean(lean_program, real_execute):
    """(d) The golden now meets LAYOUT (no spec regenerates it). A spec that does sanction the forged strength still
    reaches Lean's type mismatch, so regeneration does not hide the strength oracle."""
    spec = copy.deepcopy(gen.SPEC)
    next(e for e in spec['evidence'] if e['obligation'] == 'n2_refuses').update(strength='proved')
    raw = generator.generate(spec, gen.NONCE)
    doc = json.loads(json.dumps(valid_doc()).replace(NS, generator.private_namespace(spec)))
    row = next(r for r in doc['known_discharged'] if r['obligation'] == 'n2_refuses')
    row['strength'] = 'proved'
    result = check(raw, doc, spec, lean_program, real_execute)
    assert (result['verdict'], result['reason_code']) == ('refused', 'G6_E_LEAN_ELABORATION_FAILED'), result
    assert 'type mismatch' in result['detail'] or 'mismatch' in result['detail'], result


def test_control_missing_branch_is_still_caught_by_the_parser_not_only_by_regeneration():
    """(d) With the spec now always passed, the old spec-less layout tests cannot tell the parser's refusal from the
    byte comparison's; the detail shows the parser (defence in depth) still runs first."""
    raw = (GOLDEN / 'valid/Certificate.lean').read_bytes().replace(
        f'  | _root_.{NS}.Obl.caller_export => _root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.noCheck\n'.encode(),
        b'  | _ => .notEstablished .noCheck\n')
    doc = valid_doc()
    result = checker.check_certificate(raw, encoded(raw, doc), lean='unused', execute=never_start, spec=gen.SPEC)
    # LEAD NOTE 2026-12-09 (certk-p1-fu ruling (b)): byte-equal regeneration is the ruled authority, so this missing
    # branch is refused by regeneration (at 38ce14c9 the parser refused the not-yet-migrated golden lines first,
    # which masked it). Asserted: refused; before Lean (G6_LEAN names a missing program, lean=None, never_start;
    # refusal unchanged); nothing issued or written; a stable G6_E_CERTIFICATE_* code.
    assert result['verdict'] == 'refused', result
    assert 'differs from the generator' in result['detail'], result
    workdir = Path(os.environ['TMP'] if 'TMP' in os.environ else '.') / f'p1r4-missing-branch-{os.getpid()}'
    workdir.mkdir(parents=True, exist_ok=False)
    previous, lean_env = os.getcwd(), os.environ.get('G6_LEAN')
    os.environ['G6_LEAN'] = r'C:\nonexistent\g6-no-lean.exe'
    os.chdir(workdir)
    try:
        again = checker.check_certificate(raw, encoded(raw, doc), lean=None, execute=never_start, spec=gen.SPEC)
        written = list(workdir.iterdir())
    finally:
        os.chdir(previous)
        if lean_env is None:
            os.environ.pop('G6_LEAN', None)
        else:
            os.environ['G6_LEAN'] = lean_env
        workdir.rmdir()
    assert (again['verdict'], again['reason_code'], again['detail']) == (
        'refused', result['reason_code'], result['detail']), again
    assert result['reason_code'] == checker.LAYOUT and result['reason_code'].startswith('G6_E_CERTIFICATE_'), result
    assert again['issued'] is False and not written, again


def test_control_spec_is_mandatory_before_any_lean_run():
    raw = (GOLDEN / 'valid/Certificate.lean').read_bytes()
    for spec in (None,):
        result = checker.check_certificate(raw, (GOLDEN / 'valid/certificate.json').read_bytes(), lean='unused',
                                           execute=never_start, spec=spec)
        assert (result['verdict'], result['reason_code']) == ('refused', checker.LAYOUT), result
