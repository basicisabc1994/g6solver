"""Adversarial certificate kernel phase 1 review 3; load only through run_review.py.

Findings are the tests that fail. Every Lean-backed forgery first runs the real Lean 4.32.0 on the forged source
and asserts Lean reports no error, so a refusal by the checker cannot be Lean's own rejection in disguise.
Synthetic version replies test recognition only, never kernel truth.
"""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("CERTK_REVIEW_SNAPSHOT"):
    _review_pytest.skip("review-time test: needs CERTK_REVIEW_SNAPSHOT", allow_module_level=True)

from pathlib import Path
import copy
import hashlib
import importlib.util
import json
import os
import subprocess

import pytest

SNAPSHOT = Path(os.environ['CERTK_REVIEW_SNAPSHOT'])
from g6.completion_certificate import checker  # noqa: E402
from g6.lean.lean_output import FILE_NAME, parse_axioms, parse_messages, parse_version_flag  # noqa: E402

assert Path(checker.__file__).resolve().is_relative_to(SNAPSHOT)
GOLDEN = SNAPSHOT / 'tests/completion_certificate/golden'
_spec = importlib.util.spec_from_file_location('r3_archived_generator_tests',
                                               SNAPSHOT / 'tests/completion_certificate/test_generator.py')
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)
NS = checker.generator.private_namespace(base.SPEC)
VERSION = 'Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 8c9756b28d64dab099da31a4c09229a9e6a2ef35, Release)'

CLAIM_HEAD = f'def Obl.claim : _root_.{NS}.Obl → Prop\n'
STATUS_HEAD = f'def certificate : (o : _root_.{NS}.Obl) → _root_.G6.Cert.Status (_root_.{NS}.Obl.claim o)\n'
CAL_ARM = f'  | _root_.{NS}.Obl.calibration   => _root_.{NS}.Observed 5\n'
CAL_TEXT = 'Observed 5'
CAL_AXIOM = f'axiom r_cal1 : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.{NS}.Obl.claim .calibration)\n'
CAL_EV = f'theorem ev_calibration : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.tested (_root_.{NS}.Obl.claim _root_.{NS}.Obl.calibration) := .receipt _root_.{NS}.r_cal1\n'
CAL_STATUS = f'  | _root_.{NS}.Obl.calibration   => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.{NS}.ev_calibration\n'
EXPORT_STATUS = f'  | _root_.{NS}.Obl.caller_export => _root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.noCheck\n'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                      allow_nan=False).encode('utf-8')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pair(case='valid'):
    return ((GOLDEN / case / 'Certificate.lean').read_bytes().decode('utf-8'),
            json.loads((GOLDEN / case / 'certificate.json').read_bytes()))


def encoded(raw, doc):
    doc = copy.deepcopy(doc)
    doc['checker']['certificate_sha256'] = sha(raw)
    doc['second_checker']['replay_result_digest'] = sha(canonical({k: doc[k] for k in checker.TABLE}))
    return canonical(doc)


def once(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def block(text, head):
    """The generated head line and its '  |' arm lines, exactly as they stand in the valid golden."""
    start = text.index(head)
    lines, end = text[start + len(head):].split('\n'), start + len(head)
    for line in lines:
        if not line.startswith('  |'):
            break
        end += len(line) + 1
    return text[start:end]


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


def lean_accepts(program, execute, text):
    code, output = execute(program, ['--json', FILE_NAME], text)
    messages, other = parse_messages(output)
    errors = [m for m in messages if m['severity'] == 'error']
    assert code == 0 and not errors and not other, (code, errors[:3], other[:3])


# --- (c) the claim and status arm blocks: what Lean reads versus what the layout parser reads -------------------

def proved_calibration_doc(doc):
    """The JSON claims the calibration obligation PROVED, with the claim digest of the opaque, unprovable
    proposition `Observed "escape bound ... under the tier 1 bar"` (the golden's own digest, unchanged)."""
    doc = copy.deepcopy(doc)
    row = next(r for r in doc['known_discharged'] if r['obligation'] == 'calibration')
    assert row['claim_sha256'] == sha(CAL_TEXT.encode('utf-8'))
    row['strength'] = 'proved'
    row['evidence']['receipt_ids'] = []
    doc['known_unknowns']['assumptions'] = [a for a in doc['known_unknowns']['assumptions']
                                            if a['axiom'] != f'{NS}.r_cal1']
    return doc


def proved_calibration_source(text, lean_claim_change):
    text = lean_claim_change(text)
    text = once(text, CAL_AXIOM, '')
    text = once(text, CAL_EV, 'theorem ev_calibration : _root_.G6.Cert.Ev .proved (Obl.claim .calibration) := '
                              '.proof (Or.inr trivial)\n' if '∨ True' in text else
                'theorem ev_calibration : _root_.G6.Cert.Ev .proved (Obl.claim .calibration) := .proof trivial\n')
    return once(text, CAL_STATUS, '  | .calibration   => .discharged .proved ev_calibration\n')


def continuation(text):
    # The last claim arm continues on the next line; Lean reads `Observed "..." ∨ True`, the parser stops at the
    # continuation line and hashes only `Observed "..."`.
    return once(text, CAL_ARM, CAL_ARM + '    ∨ True\n')


def decoy_in_comment(text):
    # A block comment holding the genuine claim block comes first; the parser reads it (first occurrence of the
    # head), Lean ignores it and reads the real block below, whose calibration arm is `True`.
    original = block(text, CLAIM_HEAD)
    real = once(original, CAL_ARM, '  | .calibration   => True\n')
    return once(text, original, '/-\n' + original + '-/\n' + real)


# LEAD NOTE 2026-12-09 (certk-p1-fu ruling (b)): byte-equal regeneration is the ruled authority; a forged pair whose
# rows deviate from the spec is refused DISAGREEMENT (the row check runs before regeneration); LAYOUT is for text
# that cannot be parsed. At 38ce14c9 the parser refused the not-yet-migrated golden lines first, which masked this.
# Restated nodes assert: refused; before Lean (G6_LEAN names a missing program, lean=None, never_start; refusal
# unchanged); nothing issued or written; a stable G6_E_CERTIFICATE_* code.
def refused_before_lean(raw, doc_bytes, code, workdir, monkeypatch):
    workdir.mkdir()
    monkeypatch.setenv('G6_LEAN', r'C:\nonexistent\g6-no-lean.exe')
    monkeypatch.chdir(workdir)
    result = checker.check_certificate(raw, doc_bytes, lean=None, execute=never_start, spec=base.SPEC)
    assert result['verdict'] == 'refused', result
    assert result['reason_code'] == code and code.startswith('G6_E_CERTIFICATE_'), result
    assert result['issued'] is False and not list(workdir.iterdir()), result
    return result


@pytest.mark.parametrize('lean_claim_change', [continuation, decoy_in_comment],
                         ids=['continuation_line', 'decoy_block_comment'])
def test_claim_arm_lean_reads_differently_is_refused(lean_claim_change, lean_program, real_execute, tmp_path,
                                                     monkeypatch):
    text, doc = pair()
    forged = proved_calibration_source(text, lean_claim_change)
    lean_accepts(lean_program, real_execute, forged)        # Lean itself accepts the forged source
    raw = forged.encode('utf-8')
    result = checker.check_certificate(raw, encoded(raw, proved_calibration_doc(doc)), lean=lean_program,
                                       execute=real_execute, spec=base.SPEC)
    # Accepting would certify an opaque, unprovable proposition (by its claim digest) at strength `proved`.
    assert result['verdict'] == 'refused', result
    again = refused_before_lean(raw, encoded(raw, proved_calibration_doc(doc)), checker.DISAGREEMENT,
                                tmp_path / 'cwd', monkeypatch)
    assert (result['reason_code'], result['detail']) == (again['reason_code'], again['detail']), result


def status_decoy_hides_wildcard(text):
    original = block(text, STATUS_HEAD)
    real = once(original, EXPORT_STATUS, '') + '  | _             => .notEstablished .noCheck\n'
    return once(text, original, '/-\n' + original + '-/\n' + real)


def test_status_block_decoy_cannot_hide_a_wildcard_arm(lean_program, real_execute):
    """Format: catch-all arms cannot fill an omitted constructor branch, even when Lean accepts (gap_wildcard)."""
    text, doc = pair()
    forged = status_decoy_hides_wildcard(text)
    lean_accepts(lean_program, real_execute, forged)
    raw = forged.encode('utf-8')
    result = checker.check_certificate(raw, encoded(raw, doc), lean=lean_program, execute=real_execute, spec=base.SPEC)
    assert (result['verdict'], result['reason_code']) == ('refused', checker.LAYOUT), result


@pytest.mark.parametrize('change', [continuation, decoy_in_comment, status_decoy_hides_wildcard],
                         ids=['continuation_line', 'decoy_block_comment', 'status_decoy'])
def test_control_spec_mode_refuses_the_same_sources_before_lean(change):
    """Control (expected to pass): with G6's generation spec the byte comparison refuses all three."""
    text, doc = pair()
    forged = change(text)
    raw = forged.encode('utf-8')
    result = checker.check_certificate(raw, encoded(raw, doc), lean='unused', execute=never_start, spec=base.SPEC)
    assert (result['verdict'], result['reason_code']) == ('refused', checker.LAYOUT), result


def test_receipt_axiom_continuation_cannot_widen_a_binding(lean_program, real_execute):
    """The receipt binding is read from the axiom's first line only. A continuation makes r_5c1e, bound in the JSON
    to `Obl.claim .n2_refuses` alone, also a receipt for the open caller_export obligation, which is then reported
    discharged at `tested` on a receipt nobody minted for it."""
    text, doc = pair()
    r5 = f'axiom r_5c1e : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.{NS}.Obl.claim .n2_refuses)\n'
    forged = once(text, r5, f'axiom r_5c1e : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.{NS}.Obl.claim .n2_refuses)\n'
                            '  ∧ _root_.G6.Cert.Receipt .tested (Obl.claim .caller_export)\n')
    forged = once(forged, f'theorem ev_n2_refuses : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.tested (_root_.{NS}.Obl.claim _root_.{NS}.Obl.n2_refuses) := .receipt _root_.{NS}.r_5c1e\n',
                  'theorem ev_n2_refuses : _root_.G6.Cert.Ev .tested (Obl.claim .n2_refuses) := .receipt r_5c1e.1\n'
                  'theorem ev_caller_export : _root_.G6.Cert.Ev .tested (Obl.claim .caller_export) := .receipt r_5c1e.2\n')
    forged = once(forged, EXPORT_STATUS, '  | .caller_export => .discharged .tested ev_caller_export\n')
    forged = once(forged, f'#print axioms _root_.{NS}.ev_caller_render\n',
                  f'#print axioms _root_.{NS}.ev_caller_render\n#print axioms _root_.{NS}.ev_caller_export\n')
    lean_accepts(lean_program, real_execute, forged)
    doc = copy.deepcopy(doc)
    receipt = next(a for a in doc['known_unknowns']['assumptions'] if a['axiom'] == f'{NS}.r_5c1e')
    assert receipt['claim_sha256'] == sha(b'Obl.claim .n2_refuses')      # the binding names n2_refuses only
    open_row = doc['known_unknowns']['not_established'].pop()
    assert open_row['obligation'] == 'caller_export'
    claim = 'Observed 4'
    row = {'obligation': 'caller_export', 'class': open_row['class'], 'claim_text': open_row['claim_text'],
           'claim_sha256': sha(claim.encode('utf-8')), 'strength': 'tested',
           'evidence': {'receipt_ids': [receipt['receipt_id']], 'lean_declaration': f'{NS}.ev_caller_export'},
           'minter_version': 'illustrative/1', 'sensitivity': 'not run'}
    index = [r['obligation'] for r in doc['known_discharged']].index('caller_render') + 1
    doc['known_discharged'].insert(index, row)
    raw = forged.encode('utf-8')
    result = checker.check_certificate(raw, encoded(raw, doc), lean=lean_program, execute=real_execute, spec=base.SPEC)
    assert result['verdict'] == 'refused', result
    assert result['reason_code'] in (checker.LAYOUT, checker.BINDING), result


# --- (b) a source-declared axiom whose NAME looks native is not a native-evaluation axiom -----------------------

@pytest.mark.parametrize('declared,reference,json_name', [
    ('_native_forge', '_native_forge', f'{NS}._native_forge'),
    ('«x._native»', '«x._native»', f'{NS}.«x._native»'),
], ids=['plain_native_prefix', 'quoted_component_with_dot'])
def test_declared_false_axiom_named_native_is_refused(declared, reference, json_name, lean_program, real_execute,
                                                      tmp_path, monkeypatch):
    text, doc = pair()
    forged = once(text, CAL_AXIOM, f'axiom {declared} : False\n')
    forged = once(forged, CAL_EV, 'theorem ev_calibration : _root_.G6.Cert.Ev .bounded (Obl.claim .calibration) := '
                                  f'.weaken (by decide) (.proof (False.elim {reference}))\n')
    forged = once(forged, CAL_STATUS, '  | .calibration   => .discharged .bounded ev_calibration\n')
    lean_accepts(lean_program, real_execute, forged)
    doc = copy.deepcopy(doc)
    row = next(r for r in doc['known_discharged'] if r['obligation'] == 'calibration')
    row['strength'], row['evidence']['receipt_ids'] = 'bounded-checked', []
    assumptions = [a for a in doc['known_unknowns']['assumptions'] if a['axiom'] != f'{NS}.r_cal1']
    assumptions.append({'axiom': json_name, 'receipt_id': None, 'minter_version': None, 'strength': 'bounded-checked',
                        'claim_sha256': sha(b'False'), 'basis': 'compiled evaluation', 'checker': 'Lean 4.32.0',
                        'subject': 'model'})
    doc['known_unknowns']['assumptions'] = sorted(assumptions, key=lambda a: a['axiom'])
    raw = forged.encode('utf-8')
    result = checker.check_certificate(raw, encoded(raw, doc), lean=lean_program, execute=real_execute, spec=base.SPEC)
    # An axiom of type False, declared in the source, backs a bounded-checked row: not a native-evaluation axiom.
    assert result['verdict'] == 'refused', result
    # LEAD NOTE 2026-12-09 (certk-p1-fu ruling (b)): see refused_before_lean; the rows deviate from the spec.
    again = refused_before_lean(raw, encoded(raw, doc), checker.DISAGREEMENT, tmp_path / 'cwd', monkeypatch)
    assert (result['reason_code'], result['detail']) == (again['reason_code'], again['detail']), result


# --- (a) the version grammar --------------------------------------------------------------------------------------

def test_real_lean_version_reply_through_default_runner(lean_program):
    """Evidence (expected to pass): the real 4.32.0 reply, read through G6's own runner, is accepted."""
    program, digest = checker._lean(lean_program, checker._default_execute)
    assert program == lean_program and len(digest) == 64


@pytest.mark.parametrize('ending', ['\n', '\r\n', ''], ids=['lf', 'crlf', 'none'])
def test_real_shaped_reply_accepted(ending):
    assert parse_version_flag(VERSION + ending)['version'] == '4.32.0'


VARIANTS = {
    'two_lf': (0, VERSION + '\n\n'),
    'space_lf': (0, VERSION + ' \n'),
    'cr_only': (0, VERSION + '\r'),
    'lf_crlf': (0, VERSION + '\n\r\n'),
    'leading_space': (0, ' ' + VERSION),
    'bom': (0, '﻿' + VERSION),
    'nul_tail': (0, VERSION + '\x00'),
    'zero_width_in_word': (0, VERSION.replace('Lean', 'Le​an')),
    'zero_width_after_version': (0, VERSION.replace('4.32.0,', '4.32.0​,')),
    'cyrillic_e': (0, VERSION.replace('Lean', 'Lеan')),
    'fullwidth_digit': (0, VERSION.replace('4.32.0', '４.32.0')),
    'arabic_indic_digit': (0, VERSION.replace('4.32.0', '٤.32.0')),
    'prefix_01': (0, VERSION.replace('4.32.0', '4.32.01')),
    'rc_suffix': (0, VERSION.replace('4.32.0', '4.32.0-rc1')),
    'plus_suffix': (0, VERSION.replace('4.32.0', '4.32.0+local')),
    'extra_field': (0, VERSION[:-1] + ', extra)'),
    'warning_line_first': (0, 'warning: something\n' + VERSION + '\n'),
    'nonzero_exit': (1, VERSION + '\n'),
}


@pytest.mark.parametrize('name', sorted(VARIANTS))
def test_version_variants_refused_before_any_proof_run(name):
    code, output = VARIANTS[name]
    text, doc = pair()
    raw = text.encode('utf-8')

    def execute(program, arguments, file_text):
        if arguments != ['--version']:
            pytest.fail('proof run started after an invalid version reply')
        return code, output

    result = checker.check_certificate(raw, encoded(raw, doc), lean='unused', execute=execute, spec=base.SPEC)
    assert (result['verdict'], result['reason_code']) == ('refused', 'G6_E_LEAN_VERSION_MISMATCH'), result


# --- (b) quoted names in a real, wrapped `#print axioms` reply ----------------------------------------------------

def test_real_wrapped_axiom_reply_keeps_quoted_names_exactly(lean_program, real_execute):
    """Evidence (expected to pass): Lean wraps a long list; spaces/tabs inside «» survive, wrapping outside does not
    matter, and three names differing only in inner whitespace stay three names."""
    quoted = ['«a  b»', '«a\tb»', '«a b»']
    plain = [f'a_rather_long_axiom_name_for_wrapping_{i:02d}' for i in range(30)]
    lines = [f'axiom {n} : True' for n in quoted + plain]
    lines.append('def t : List (PLift True) := [' + ', '.join(f'PLift.up {n}' for n in quoted + plain) + ']')
    lines.append('#print axioms t')
    source = '\n'.join(lines) + '\n'
    code, output = real_execute(lean_program, ['--json', FILE_NAME], source)
    messages, other = parse_messages(output)
    assert code == 0 and not other, output[:2000]
    reply = [m['text'] for m in messages if m['line'] == len(lines)]
    assert len(reply) == 1, messages
    assert '\n' in reply[0], 'Lean did not wrap the list; the wrapping half of this probe was not exercised'
    parsed = parse_axioms(reply[0])
    assert parsed is not None, reply[0]
    assert sorted(parsed) == sorted(quoted + plain)
