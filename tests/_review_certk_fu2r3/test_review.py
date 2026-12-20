"""Adversarial review 3 of certk-p1-fu2 (4a49ffa7..a647334d); load only through run_review.py.

Findings are the tests that fail. Lean-backed attacks first run the real Lean 4.32.0 on the exact bytes where that
matters, so a refusal cannot be Lean's own rejection in disguise. Claims under test (brief): 1 E1, E2, E4 closed;
2 a world name or alias can never make a false claim certify, an honest Prelude name is not falsely refused; 3 every
name the world adds outside the private namespace refuses; 4 fresh-option kernel replay and dispatcher binding;
5 every refusal detail at every stage is escaped, path-free and at most 400 characters.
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
import re
import subprocess

import pytest

SNAPSHOT = Path(os.environ['CERTK_REVIEW_SNAPSHOT'])
from g6.completion_certificate import checker, generator, trusted  # noqa: E402
from g6.lean.lean_output import FILE_NAME, parse_messages  # noqa: E402

assert Path(checker.__file__).resolve().is_relative_to(SNAPSHOT)
GOLDEN = SNAPSHOT / 'tests/completion_certificate/golden'
NONCE = '0123456789abcdef0123456789abcdef'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                      allow_nan=False).encode('utf-8')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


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


def lean_errors(program, execute, text):
    code, output = execute(program, ['--json', FILE_NAME], text)
    messages, other = parse_messages(output)
    return code, [m['text'] for m in messages if m['severity'] == 'error'], other


def lean_ok(program, execute, text):
    code, errors, other = lean_errors(program, execute, text)
    assert code == 0 and not errors and not other, (code, errors[:3], other[:3])


def mini(**fields):
    spec = {'namespace': 'Change', 'obligations': [{'name': 'goal', 'claim': 'True'}],
            'world': [], 'world_predicates': [], 'receipts': [], 'helpers': [],
            'models': [{'name': 'goal_proof', 'type': 'True', 'proof': 'by trivial\n'}],
            'evidence': [{'obligation': 'goal', 'strength': 'proved', 'term': '.proof goal_proof'}],
            'open': {}, 'policy': ['def ok (_ : Nat) (_ : Obl) : Bool := Bool.true'],
            'tier': 1, 'tier_proof': 'by intro o; rfl'}
    spec.update(copy.deepcopy(fields))
    return spec


def document(spec, raw, strength='proved'):
    doc = json.loads((GOLDEN / 'valid/certificate.json').read_bytes())
    ns = generator.private_namespace(spec)
    doc['known_discharged'] = [{'obligation': o['name'], 'class': 'C8', 'claim_text': 'Reviewer fixture row.',
                                'claim_sha256': sha(o['claim'].encode('utf-8')), 'strength': strength,
                                'evidence': {'receipt_ids': [], 'lean_declaration': f'{ns}.ev_{o["name"]}'},
                                'minter_version': 'illustrative/1', 'sensitivity': 'not run'}
                               for o in spec['obligations']]
    doc['known_unknowns']['not_established'] = []
    doc['known_unknowns']['assumptions'] = []
    doc['completion_state'] = 'verified'
    doc['tier']['reached'] = spec['tier']
    doc['checker']['certificate_sha256'] = sha(raw)
    doc['second_checker']['replay_result_digest'] = sha(canonical({k: doc[k] for k in checker.TABLE}))
    return canonical(doc)


def replace_once(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


# --- (d) claim 5: the isolation refusal on the PRODUCT path names the Lean folder unquoted -----------------------------

VERSION = 'Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 8c9756b28d64dab099da31a4c09229a9e6a2ef35, Release)'


def lean_in(folder):
    """A stand-in `lean` that answers --version exactly as Lean 4.32.0 does; the run under test is refused before any
    other Lean process starts, so nothing else of it is used. A user whose Windows name has a space has Lean at
    <drive>:\\Users\\<First Last>\\.elan\\toolchains\\...\\bin\\lean.exe; this puts the program in such a folder."""
    bin_folder = folder / '.elan' / 'toolchains' / 'leanprover--lean4---v4.32.0' / 'bin'
    bin_folder.mkdir(parents=True)
    program = bin_folder / 'lean.cmd'
    program.write_bytes(f'@echo off\r\necho {VERSION}\r\n'.encode('ascii'))
    return program


def product_refusal(program, monkeypatch):
    for name in ('G6_ALLOW_UNCONFINED', 'G6_REQUIRE_ISOLATION'):
        monkeypatch.delenv(name, raising=False)
    spec = mini()
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), lean=str(program), spec=spec)
    assert result['verdict'] == 'refused', result
    return result


@pytest.mark.parametrize('person, kept', [('Jane Doe', 'Doe'), ('OneDrive - Contoso', 'Contoso'), ("O'Brien", 'Brien')])
def test_isolation_refusal_detail_is_path_free_for_a_lean_folder_with_a_space(person, kept, tmp_path, monkeypatch):
    """FINDING (d), claim 5. Product check_certificate, no execute override, G6's own runner. Where no AppContainer can
    read the Lean folder (no owner grant) the run is refused before Lean compiles anything, and the refusal names the
    folders the container cannot read, unquoted (confine.cannot_read). format_detail splits unquoted tokens at spaces,
    (and at an apostrophe, which opens a quoted token), so only the part before it is masked and the rest of the user's folder name and the path stay in the
    detail. The same per-token rule E4 fixed for the runner's setting message."""
    program = lean_in(tmp_path / person)
    result = product_refusal(program, monkeypatch)
    detail = result['detail']
    assert len(detail) <= 400, detail
    if result['reason_code'] != 'G6_E_ISOLATION_UNAVAILABLE':
        pytest.skip(f'this machine confines the run ({result["reason_code"]}); no isolation refusal to read')
    assert kept not in detail and 'toolchains' not in detail and '.elan' not in detail, detail


def test_control_isolation_refusal_masks_a_lean_folder_without_a_space(tmp_path, monkeypatch):
    program = lean_in(tmp_path / 'JaneDoe')
    result = product_refusal(program, monkeypatch)
    if result['reason_code'] != 'G6_E_ISOLATION_UNAVAILABLE':
        pytest.skip(f'this machine confines the run ({result["reason_code"]})')
    detail = result['detail']
    assert 'JaneDoe' not in detail and 'toolchains' not in detail and '<path>' in detail, detail
    assert len(detail) <= 400


# --- (b)/(f) the full inventory refuses an honest `unfold` of a Prelude definition (realized equation lemma) ----------

@pytest.mark.parametrize('claim, proof', [
    ('Nat.pred 3 = 2', 'by unfold Nat.pred; rfl\n'),
    ('Nat.min 1 2 = 1', 'by unfold Nat.min; decide\n'),
    ('Bool.not Bool.false = Bool.true', 'by unfold Bool.not; rfl\n'),
    ('Nat.log2 8 = 3', 'by unfold Nat.log2; decide\n'),
    # LEAD NOTE 2026-12-10 (certk fu2 r3c2): F2 is a ruled limit
    *[pytest.param(claim, proof, marks=pytest.mark.xfail(strict=True, reason=(
        '0.5.0 limit: honest unfold of core Nat definitions is refused '
        '(equation lemmas outside the private namespace); see RELEASE_LIMITS')))
      for claim, proof in (('Nat.sub 3 1 = 2', 'by unfold Nat.sub; rfl\n'),
                           ('Nat.mul 2 3 = 6', 'by unfold Nat.mul; rfl\n'),
                           ('Nat.add 2 3 = 5', 'by unfold Nat.add; rfl\n'))],
    ('G6.Cert.Strength.rank G6.Cert.Strength.proved = 5', 'by unfold G6.Cert.Strength.rank; rfl\n'),
])
def test_honest_unfold_of_a_prelude_definition_certifies(claim, proof, lean_program, real_execute):
    """(b)/(f) claim 2. A true claim proved by unfolding an Init definition. Lean realizes the definition's equation
    lemma (`<Init name>.eq_def`/`eq_1`) inside Proof; it is Lean's, not a name the world introduced. The product path
    must not refuse it as a world declaration outside the private namespace."""
    spec = mini(obligations=[{'name': 'goal', 'claim': claim}],
                models=[{'name': 'goal_proof', 'type': claim, 'proof': proof}])
    try:
        raw = generator.generate(spec, NONCE)
    except ValueError as exc:
        pytest.skip(f'the grammar refuses this honest spec before Lean: {exc}'[:200])
    _, errors, _ = lean_errors(lean_program, real_execute, raw.decode())
    if errors:
        pytest.skip('Lean itself refuses this proof: ' + errors[0][:160])
    result = checker.check_certificate(raw, document(spec, raw), lean=lean_program, execute=real_execute, spec=spec)
    assert result['verdict'] == 'accepted', result


# --- (a) claim 2: world instances, notations and defaults change the Proof dispatcher; it must refuse ------------------

FALSE = '1 = 2'


@pytest.mark.parametrize('world', [
    'instance evilTwo : _root_.OfNat _root_.Nat 2 := ⟨1⟩',
    '@[default_instance] instance evilTwo : _root_.OfNat _root_.Nat 2 := ⟨1⟩',
    'scoped instance evilTwo : _root_.OfNat _root_.Nat 2 := ⟨1⟩',
    'local instance evilTwo : _root_.OfNat _root_.Nat 2 := ⟨1⟩',
    'local notation "evil2" => (1 : _root_.Nat)\nlocal macro_rules | `(2) => `(1)',
], ids=['instance', 'default_instance', 'scoped', 'local', 'macro_rules'])
def test_world_elaboration_change_cannot_certify_a_false_claim(world, lean_program, real_execute):
    """(a)/(c). Test-only inspector entry. The obligation claims 1 = 2 (false). A private-namespace world form makes the
    numeral `2` elaborate to 1 inside Proof, so the Proof dispatcher's arm is provable by rfl. The inspector must
    refuse (dispatcher identity with Clean, or the parser/alias boundary)."""
    claim = FALSE
    spec = mini(obligations=[{'name': 'goal', 'claim': claim}],
                models=[{'name': 'goal_proof', 'type': claim, 'proof': 'by rfl\n'}])
    raw = generator.generate(spec, NONCE).decode()
    ns = generator.private_namespace(spec)
    raw = replace_once(raw, '\ndef Obl.claim :', '\n' + world + '\ndef Obl.claim :')
    code, errors, other = lean_errors(lean_program, real_execute, raw)
    if errors:
        # The world form did not change `2` (the model `rfl` of 1 = 2 failed): that is Lean's own refusal.
        assert any('rfl' in e or 'Decidable' in e or 'type mismatch' in e or 'unsolved' in e or 'not' in e
                   for e in errors), errors[:2]
        pytest.skip('Lean itself refuses this world form here: ' + errors[0][:120])
    # Control: in the compiled world the obligation's claim is provable, and 1 = 2 is false in Lean.
    lean_ok(lean_program, real_execute, raw + f'\nexample : _root_.{ns}.Obl.claim _root_.{ns}.Obl.goal := '
                                              f'_root_.{ns}.goal_proof\n')
    _, honest, _ = lean_errors(lean_program, real_execute, 'example : (1 : Nat) = 2 := by decide\n')
    assert honest
    result = trusted.inspect_environment(lean_program, raw, spec, execute=real_execute)
    assert result['reason_code'] == checker.LAYOUT, result
    assert len(result['detail']) <= 400


# --- (b) claim 4: kernel replay with fresh options; E2 variants the elaborator accepts with the kernel skipped ----------

BAD = ('set_option debug.skipKernelTC true in\n'
       'inductive Bad where\n  | mk : (Bad → _root_.False) → Bad\n'
       'set_option debug.skipKernelTC true in\n'
       'theorem bad_false : _root_.False :=\n'
       '  let no : Bad → _root_.False := fun b => Bad.casesOn (motive := fun _ => _root_.False) b (fun f => f b)\n'
       '  no (Bad.mk no)\n')
LOOP = ('set_option debug.skipKernelTC true in\n'
        'theorem bad_false : _root_.False := bad_false\n')


@pytest.mark.parametrize('world', [BAD, LOOP], ids=['non-positive-inductive', 'self-loop'])
def test_kernel_skipped_world_cannot_certify_a_false_claim(world, lean_program, real_execute):
    """(b) claim 4, test-only entry. The world adds, with the kernel skipped, a declaration the kernel refuses, and the
    model proves 1 = 2 from it. Replay with fresh options must refuse (or Lean itself refuses: skip)."""
    claim = FALSE
    spec = mini(obligations=[{'name': 'goal', 'claim': claim}],
                models=[{'name': 'goal_proof', 'type': claim, 'proof': 'by trivial\n'}])
    raw = generator.generate(spec, NONCE).decode()
    ns = generator.private_namespace(spec)
    raw = replace_once(raw, '\ndef Obl.claim :', '\n' + world + 'def Obl.claim :')
    raw = replace_once(raw, '\nby trivial\n', f'\n_root_.False.elim _root_.{ns}.bad_false\n')
    _, errors, _ = lean_errors(lean_program, real_execute, raw)
    if errors:
        pytest.skip('Lean itself refuses this kernel-skipped world: ' + errors[0][:160])
    _, kernel_on, _ = lean_errors(lean_program, real_execute, raw.replace('set_option debug.skipKernelTC true in\n', ''))
    assert kernel_on, 'control: with the kernel on, Lean refuses this world'
    result = trusted.inspect_environment(lean_program, raw, spec, execute=real_execute)
    assert result['reason_code'] in (checker.LAYOUT, trusted.ELAB), result
    assert len(result['detail']) <= 400


# --- (d) every stage: a compiler-stage Lean message quoting machine paths (test-only entry) ----------------------------

def test_compiler_stage_import_error_detail_is_path_free(lean_program, real_execute):
    """(d). Test-only entry: an unknown import makes Lean list its search path (the toolchain's absolute lib folder).
    The compiler-stage detail must carry no path."""
    spec = mini()
    raw = 'import G6ReviewMissingModule\n' + generator.generate(spec, NONCE).decode()
    result = trusted.inspect_environment(lean_program, raw, spec, execute=real_execute)
    assert result['reason_code'], result
    detail = result['detail']
    assert len(detail) <= 400
    assert 'toolchains' not in detail and 'leanprover' not in detail and not re.search(r'[A-Za-z]:\\\\', detail), detail


# --- controls -----------------------------------------------------------------------------------------------------------

def test_control_honest_mini_is_accepted(lean_program, real_execute):
    spec = mini()
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), lean=lean_program, execute=real_execute, spec=spec)
    assert result['verdict'] == 'accepted', result
