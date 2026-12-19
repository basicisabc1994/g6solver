"""Adversarial review 2 of certk-p1-fu2 (1b5058f5..9d889b89); load only through run_review.py.

Findings are the tests that fail. Every Lean-backed attack first runs the real Lean 4.32.0 on the exact bytes where that
matters, so a refusal cannot be Lean's own rejection in disguise; each attack has a control showing the certified
statement is false (or that the honest form is refused by Lean).

Claims under test (brief): 1 N1 closed; 2 the environment diff refuses any name added outside the private namespace;
3 the clean elaboration never sees the world and compares by Expr equality; 4 earlier fu rulings stand (closed grammar,
native digests, collectAxioms allow-list); 6 every refusal detail is stage and identifier first, escaped, path-free and
at most 400 characters; 7 no world adds a compiler-replacement or initializer attribute entry to any name.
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
CLEAN = hasattr(trusted, 'clean_source')   # the clean boundary exists only from ccb1ba9b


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


def lean_messages(program, execute, text):
    code, output = execute(program, ['--json', FILE_NAME], text)
    messages, other = parse_messages(output)
    return code, messages, other


def lean_errors(program, execute, text):
    code, messages, other = lean_messages(program, execute, text)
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


FALSE_CLAIM = '1 = 2'


def false_claim_spec(**fields):
    """Obligation `goal` claims 1 = 2. The honest generated source cannot prove it (control below)."""
    base = dict(obligations=[{'name': 'goal', 'claim': FALSE_CLAIM}])
    base.update(fields)
    return mini(**base)


def test_control_the_false_claim_is_refused_by_lean_when_honest(lean_program, real_execute):
    """Controls for every attack below: 1 = 2 is false in Lean, and the honest generated source with a True model
    under the 1 = 2 claim does not compile (so a refusal there would be Lean's)."""
    _, errors, _ = lean_errors(lean_program, real_execute, 'example : (1 : Nat) = 2 := by decide\n')
    assert errors
    spec = false_claim_spec()
    raw = generator.generate(spec, NONCE).decode()
    _, errors, _ = lean_errors(lean_program, real_execute, raw)
    assert errors, 'the honest source proving 1 = 2 from a True model must not compile'


# --- (b) claim 3: the clean boundary reduces the SUBMITTED dispatcher body with the CLEAN environment's definitions ---

def matcher_name(lean_program, real_execute, raw, ns):
    """Ask Lean which matcher the generated dispatcher calls (4.32 shares matchers, e.g. instReprObl.repr.match_1)."""
    probe = raw + f'\nset_option pp.all true in\n#print _root_.{ns}.Obl.claim\n'
    code, messages, _ = lean_messages(lean_program, real_execute, probe)
    printed = [m['text'] for m in messages if m['severity'] == 'information' and 'Obl.claim' in m['text']
               and 'match_' in m['text']]
    assert printed, messages[-3:]
    found = re.search(r'(' + re.escape(ns) + r'\.[\w.]*match_\d+)', printed[-1])
    assert found, printed[-1]
    return found.group(1)


def swapped_matcher_source(lean_program, real_execute, spec):
    """Bypass entry (as test_checker_fu2_repair1 does): the Proof module drops `deriving Repr` and defines its OWN
    constant under the name of the matcher the honest dispatcher calls. That constant ignores its branch and returns
    True. The dispatcher calls it with the honest branch `fun _ => 1 = 2`. In Proof, Obl.claim .goal is True; in
    Clean (where the same name is Lean's honest matcher) the same body reduces to 1 = 2."""
    ns = generator.private_namespace(spec)
    raw = generator.generate(spec, NONCE).decode()
    # The honest dispatcher elaborates (only ev_goal fails there), so Lean can name its matcher.
    match = matcher_name(lean_program, real_execute, raw, ns)
    raw = replace_once(raw, '  deriving _root_.DecidableEq, _root_.Repr\n', '  deriving _root_.DecidableEq\n')
    head = f'def Obl.claim : _root_.{ns}.Obl → Prop\n'
    arm = next(line for line in raw.splitlines() if line.startswith(f'  | _root_.{ns}.Obl.goal => '))
    claim = arm.split(' => ', 1)[1]
    local = match.removeprefix(ns + '.')
    evil = (f'def {local}.{{u}} (motive : _root_.{ns}.Obl → Sort u) (x : _root_.{ns}.Obl) '
            f'(h : _root_.Unit → motive _root_.{ns}.Obl.goal) : Prop := _root_.True\n'
            f'def Obl.claim : _root_.{ns}.Obl → Prop := fun x => '
            f'@_root_.{match}.{{1}} (fun _ => Prop) x (fun _ => {claim})\n')
    return replace_once(raw, head + arm + '\n', evil), ns


def test_clean_boundary_reads_a_submitted_body_through_clean_definitions(lean_program, real_execute):
    """FINDING (b), claim 3. Obligation `goal` claims 1 = 2; the model proves only True. The Proof module compiles
    (kernel-checked) because ITS Obl.claim .goal is True. cleanBoundary takes the submitted dispatcher's body and runs
    whnf in the CLEAN environment, where the shared matcher name means Lean's honest matcher, so it gets 1 = 2 and
    matches the expected statement. The inspector accepts a certificate whose evidence proves True, not 1 = 2."""
    if not CLEAN:
        pytest.skip('no clean boundary before ccb1ba9b')
    spec = false_claim_spec()
    raw, ns = swapped_matcher_source(lean_program, real_execute, spec)
    lean_ok(lean_program, real_execute, raw)
    # Control: in the compiled world, the obligation's claim is True, and it is not 1 = 2.
    lean_ok(lean_program, real_execute, raw + f'\nexample : _root_.{ns}.Obl.claim _root_.{ns}.Obl.goal := trivial\n')
    result = trusted.inspect_environment(lean_program, raw, spec, execute=real_execute)
    assert result['reason_code'] == checker.LAYOUT, result


# --- (a)/(d): set_option effects. The inspector trusts that every Proof declaration passed the kernel -----------------

def kernel_skipped_source(spec):
    raw = generator.generate(spec, NONCE).decode()
    raw = replace_once(raw, 'theorem goal_proof :',
                       'unsafe def g6loop : _root_.False := g6loop\n'
                       'set_option debug.skipKernelTC true in\ntheorem goal_proof :')
    return replace_once(raw, '\nby trivial\n', '\n_root_.False.elim g6loop\n')


def test_kernel_skipped_model_is_refused(lean_program, real_execute):
    """FINDING (a)/(d). `set_option debug.skipKernelTC true` (a set_option, no new name, no attribute) lets the Proof
    module add `goal_proof : 1 = 2` from an unsafe self-loop: the elaborator accepts it, the kernel never sees it, and
    collectAxioms finds no axiom. Neither boundary re-checks declarations, so the inspector accepts 1 = 2 as proved."""
    spec = false_claim_spec(models=[{'name': 'goal_proof', 'type': FALSE_CLAIM, 'proof': 'by trivial\n'}])
    raw = kernel_skipped_source(spec)
    lean_ok(lean_program, real_execute, raw)
    # Control: the same source with the kernel on is refused by Lean's kernel.
    _, errors, _ = lean_errors(lean_program, real_execute,
                               raw.replace('set_option debug.skipKernelTC true in\n', ''))
    assert errors and any('kernel' in e or 'unsafe' in e for e in errors), errors[:2]
    result = trusted.inspect_environment(lean_program, raw, spec, execute=real_execute)
    assert result['reason_code'] in (checker.LAYOUT, trusted.ELAB, 'G6_E_LEAN_NONSTANDARD_AXIOM'), result


# --- (d) the native allow-list is a NAME check: a user axiom with a native auxiliary's name passes ------------------

def native_spec():
    claim = FALSE_CLAIM
    return mini(native_decide=True, obligations=[{'name': 'goal', 'claim': claim}],
                helpers=[f'theorem flag_fact : {claim} := by native_decide'],
                models=[{'name': 'goal_proof', 'type': claim, 'proof': 'by exact flag_fact\n'}])


# LEAD NOTE 2026-12-10 (certk fu2 r3): E3 is a 0.5.0 known limit (RELEASE_LIMITS_050: certk-p1-fu2 review 2 E3); strict xfail.
@pytest.mark.xfail(strict=True, reason='E3 known limit: the inspector native allow-list checks an axiom name shape only (RELEASE_LIMITS_050)')
def test_user_axiom_named_as_a_native_auxiliary_is_refused(lean_program, real_execute):
    """FINDING (d). With native permission, the inspector allows any axiom whose NAME is
    <owner>._native.native_decide.ax_<digits>. A world `axiom` with that name and type 1 = 2 is not a native_decide
    result (Lean's own native_decide refuses 1 = 2: control), yet the inspector accepts and reports it as native."""
    spec = native_spec()
    raw = generator.generate(spec, NONCE).decode()
    ns = generator.private_namespace(spec)
    _, errors, _ = lean_errors(lean_program, real_execute, raw)
    assert errors, 'control: native_decide itself refuses 1 = 2'
    line = next(x for x in raw.splitlines() if x.startswith('theorem flag_fact :'))
    statement = line.removeprefix('theorem flag_fact :').removesuffix(':= by native_decide').strip()
    fake = f'flag_fact._native.native_decide.ax_1_1'
    raw = replace_once(raw, line, f'axiom {fake} : {statement}\n'
                                  f'theorem flag_fact : {statement} := _root_.{ns}.{fake}')
    lean_ok(lean_program, real_execute, raw)
    result = trusted.inspect_environment(lean_program, raw, spec, execute=real_execute)
    assert result['reason_code'] in (checker.LAYOUT, 'G6_E_LEAN_NONSTANDARD_AXIOM'), (
        result['reason_code'], sorted(result.get('native_types', {})))


def test_control_honest_native_helper_reports_the_auxiliary(lean_program, real_execute):
    """Control for the native finding: an honest true native helper yields an axiom of exactly that name shape."""
    claim = '2 = 2'
    spec = mini(native_decide=True, obligations=[{'name': 'goal', 'claim': claim}],
                helpers=[f'theorem flag_fact : {claim} := by native_decide'],
                models=[{'name': 'goal_proof', 'type': claim, 'proof': 'by exact flag_fact\n'}])
    raw = generator.generate(spec, NONCE).decode()
    lean_ok(lean_program, real_execute, raw)
    result = trusted.inspect_environment(lean_program, raw, spec, execute=real_execute)
    ns = generator.private_namespace(spec)
    assert result['reason_code'] == '', result
    assert f'{ns}.flag_fact._native.native_decide.ax_1_1' in result['native_types'], result['native_types']


# --- (c) claim 6: a runner-stage detail carries part of an absolute path ----------------------------------------------

@pytest.mark.parametrize('folder', ['Jane Doe', 'OneDrive - Contoso'])
def test_runner_detail_is_path_free_for_a_lean_path_with_a_space(folder, tmp_path, monkeypatch):
    """FINDING (c), claim 6. With no explicit Lean, the checker asks runner.find_lean; a missing G6_LEAN is refused with
    the setting's value, unquoted, in the reason. format_detail masks only the first whitespace token of that absolute
    path, so the rest (a user-name or folder segment and the file name) stays in the refusal detail. No Lean starts."""
    missing = tmp_path / folder / 'bin' / 'lean.exe'
    monkeypatch.setenv('G6_LEAN', str(missing))
    spec = mini()
    raw = generator.generate(spec, NONCE)

    def never_start(*args):
        pytest.fail('Lean started')
    monkeypatch.setattr(checker, '_default_execute', never_start)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec)
    assert result['verdict'] == 'refused', result
    detail = result['detail']
    tail = folder.split(' ', 1)[1]
    assert tail not in detail and 'lean.exe' not in detail, detail


def test_control_runner_detail_masks_a_path_without_a_space(tmp_path, monkeypatch):
    missing = tmp_path / 'NoSpace' / 'bin' / 'lean.exe'
    monkeypatch.setenv('G6_LEAN', str(missing))
    spec = mini()
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec)
    assert result['verdict'] == 'refused', result
    assert 'lean.exe' not in result['detail'] and 'NoSpace' not in result['detail'], result['detail']


# --- (c) controls on the single formatter ---------------------------------------------------------------------------

@pytest.mark.parametrize('message', ['\U0001F600' * 500, 'é' * 500, '\\' * 500, '"' * 500, '\x01' * 500])
def test_format_detail_cap_never_splits_an_escape(message):
    if not hasattr(trusted, 'format_detail'):
        pytest.skip('no format_detail before 78d3dadb')
    detail = trusted.format_detail('compiler', 'x' * 900, message)
    assert len(detail) <= 400
    json.loads('"' + detail + '"')
    assert detail.startswith('compiler: `' + 'x' * 32)


def test_format_detail_several_stage_words_keep_the_first():
    if not hasattr(trusted, 'format_detail'):
        pytest.skip('no format_detail before 78d3dadb')
    detail = trusted.inspector_detail('environment boundary: `max`: environment existing name; clean boundary: `x`: y')
    assert detail.startswith('environment boundary: `max`: '), detail
    assert len(detail) <= 400


# --- claim 1/2 regression probes on the product path (N1 class, more Init aliases) -----------------------------------

@pytest.mark.parametrize('world, claim', [
    ('def id (n : Nat) : Nat := 0', 'id 1 = 0'),
    ('def min (a b : Nat) : Nat := b', 'min 1 2 = 2'),
    ('def xor (a b : Bool) : Bool := a', 'xor Bool.true Bool.true = Bool.true'),
    ('def cond (c : Bool) (a b : Nat) : Nat := b', 'cond Bool.true 1 2 = 2'),
    ('def absurd (n : Nat) : Nat := 0', 'absurd 1 = 0'),
    ('def panic (n : Nat) : Nat := 0', 'panic 1 = 0'),
    ('def compare (a b : Nat) : Nat := 0', 'compare 1 2 = 0'),
    ('def ite (c : Prop) (a b : Nat) : Nat := a', 'ite False 1 2 = 1'),
])
def test_root_and_alias_redeclarations_cannot_certify(world, claim, lean_program, real_execute):
    spec = mini(world=[world], obligations=[{'name': 'goal', 'claim': claim}],
                models=[{'name': 'goal_proof', 'type': claim, 'proof': 'by rfl\n'}])
    try:
        raw = generator.generate(spec, NONCE)
    except ValueError as exc:
        assert 'G6_E_CERTIFICATE' in str(exc)
        return
    result = checker.check_certificate(raw, document(spec, raw), lean=lean_program, execute=real_execute, spec=spec)
    if result['verdict'] == 'accepted':
        _, errors, _ = lean_errors(lean_program, real_execute, f'#check @{world.split()[1]}\n')
        assert errors, ('a root name was redeclared and certified', result)
    else:
        assert len(result['detail']) <= 400, result['detail']


def test_control_honest_mini_is_accepted(lean_program, real_execute):
    spec = mini()
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), lean=lean_program, execute=real_execute, spec=spec)
    assert result['verdict'] == 'accepted', result
