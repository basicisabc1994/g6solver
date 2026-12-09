"""Adversarial certificate phase 1 review 2, loaded only via run_review.py.

Synthetic transcript tests establish recognition only, never kernel truth.
Real Lean is used for acceptance and source interpretation experiments.
"""
from pathlib import Path
import copy
import hashlib
import importlib.util
import json
import os
import subprocess

import pytest

SNAPSHOT = Path(os.environ['CERTK_REVIEW_SNAPSHOT'])
from g6.completion_certificate import checker, generator
from g6.lean.lean_output import FILE_NAME, parse_axioms, parse_messages, parse_version_flag
assert Path(checker.__file__).resolve().is_relative_to(SNAPSHOT)
GOLDEN = SNAPSHOT / 'tests/completion_certificate/golden'
module_spec = importlib.util.spec_from_file_location('archived_generator_tests',
    SNAPSHOT / 'tests/completion_certificate/test_generator.py')
base = importlib.util.module_from_spec(module_spec)
module_spec.loader.exec_module(base)
NONCE = '0123456789abcdef0123456789abcdef'
VERSION = 'Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 1234, Release)'

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                      allow_nan=False).encode('utf-8')

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def pair(case='valid'):
    return (GOLDEN / case / 'Certificate.lean').read_bytes(), json.loads(
        (GOLDEN / case / 'certificate.json').read_bytes())

def encoded(raw, doc):
    doc = copy.deepcopy(doc)
    doc['checker']['certificate_sha256'] = sha(raw)
    doc['second_checker']['replay_result_digest'] = sha(canonical({k: doc[k] for k in checker.TABLE}))
    return canonical(doc)

def never_start(*args):
    pytest.fail('Lean started before the required preflight refusal')

def transcript(text):
    deps = json.loads((GOLDEN / 'valid/expected.json').read_bytes())['axioms']
    messages = []
    for line, command in enumerate(text.splitlines(), 1):
        if command.startswith('#print "'):
            data = command[len('#print "'):-1]
        elif command == '#version':
            data = 'Lean 4.32.0\nTarget: x86_64-w64-windows-gnu Windows'
        elif command.startswith('#print axioms _root_.'):
            name = command.removeprefix('#print axioms _root_.')
            data = f"'{name}' depends on axioms: [{', '.join(deps[name])}]"
        else:
            continue
        messages.append({'fileName': FILE_NAME, 'pos': {'line': line, 'column': 0},
                         'endPos': {'line': line, 'column': len(command)},
                         'severity': 'information', 'data': data})
    return messages

def synthetic(fault=None, version=VERSION):
    def execute(program, arguments, text):
        if arguments == ['--version']:
            return 0, version
        messages = transcript(text)
        if fault:
            fault(messages)
        return 0, '\n'.join(json.dumps(m) for m in messages)
    return execute

@pytest.fixture(scope='session')
def lean_program():
    program = os.environ['CERTK_REVIEW_LEAN']
    try:
        run = subprocess.run([program, '--version'], cwd=os.environ['CERTK_REVIEW_RUNTIME'],
                             capture_output=True, encoding='utf-8', timeout=15)
    except OSError as exc:
        pytest.skip(f'Sandbox stopped Lean 4.32.0: {exc}')
    assert run.returncode == 0 and 'version 4.32.0,' in run.stdout, run.stdout + run.stderr
    return program

@pytest.fixture
def real_execute(tmp_path):
    def execute(program, arguments, text):
        if text is not None:
            (tmp_path / FILE_NAME).write_bytes(text.encode('utf-8'))
        try:
            run = subprocess.run([program, *arguments], cwd=tmp_path, capture_output=True,
                                 encoding='utf-8', timeout=120)
        except OSError as exc:
            pytest.skip(f'Sandbox stopped Lean: {exc}')
        return run.returncode, run.stdout + run.stderr
    return execute

def test_valid_golden_real_lean(lean_program, real_execute):
    raw, doc = pair()
    result = checker.check_certificate(raw, canonical(doc), lean=lean_program,
                                       execute=real_execute, spec=base.SPEC)
    assert result['verdict'] == 'accepted', result

@pytest.mark.parametrize('fault', ['prefix', 'suffix', 'duplicate', 'interleaved_wrong_version'])
def test_version_probe_requires_one_complete_reply(fault):
    versions = {
        'prefix': 'unrecognised output\n' + VERSION,
        'suffix': VERSION + '\ntruncated output {',
        'duplicate': VERSION + '\n' + VERSION,
        'interleaved_wrong_version': VERSION.replace('4.32.0', '4.31.0') + '\n' + VERSION,
    }
    raw, doc = pair()
    result = checker.check_certificate(raw, encoded(raw, doc), lean='unused',
                                       execute=synthetic(version=versions[fault]), spec=base.SPEC)
    assert result['verdict'] == 'refused', result

@pytest.mark.parametrize('fault', ['truncated', 'duplicate', 'interleaved', 'spoof_on_model_line'])
def test_main_transcript_faults_are_refused(fault):
    raw, doc = pair()
    def mutate(messages):
        if fault == 'truncated':
            messages.pop()
        elif fault == 'duplicate':
            messages.append(copy.deepcopy(messages[-1]))
        elif fault == 'interleaved':
            messages[3]['data'] += '\n' + messages[4]['data']
        else:
            messages[3]['pos']['line'] = raw[:raw.index(b'by decide')].count(b'\n') + 1
    result = checker.check_certificate(raw, encoded(raw, doc), lean='unused', execute=synthetic(mutate), spec=base.SPEC)
    assert result['reason_code'] == 'G6_E_LEAN_OUTPUT_UNRECOGNISED', result

@pytest.mark.parametrize('name', ['A.«a  b»', 'A.«a\tb»'])
def test_axiom_parser_preserves_quoted_name_bytes(name):
    assert parse_axioms(f"'A.t' depends on axioms: [{name}]") == [name]

@pytest.mark.parametrize('field,value', [
    ('k', True), ('n', 1.0), ('alpha', False), ('upper_bound', True), ('tier', 1.0),
    ('task_class', []), ('measured_on', '2026-02-30'), ('record_digest', None),
])
def test_escape_schema_types_before_lean(field, value):
    raw, doc = pair()
    doc['unknown_unknowns']['escape_rate'][field] = value
    result = checker.check_certificate(raw, encoded(raw, doc), lean='unused', execute=never_start, spec=base.SPEC)
    assert result['reason_code'] == checker.MALFORMED, result

@pytest.mark.parametrize('field,value', [
    ('n1', True), ('n2', 1.5), ('overlap', -1), ('estimate', -0.1), ('se', False), ('unseen', []),
])
def test_capture_schema_types_before_lean(field, value):
    raw, doc = pair()
    doc['unknown_unknowns']['capture_recapture'][field] = value
    result = checker.check_certificate(raw, encoded(raw, doc), lean='unused', execute=never_start, spec=base.SPEC)
    assert result['reason_code'] == checker.MALFORMED, result

@pytest.mark.parametrize('field,value', [('completion_state', 'blocked-escalated'),
                                       ('completion_state', 'verified')])
def test_state_refusals_precede_lean(field, value):
    raw, doc = pair()
    doc[field] = value
    result = checker.check_certificate(raw, encoded(raw, doc), lean='unused', execute=never_start, spec=base.SPEC)
    assert result['reason_code'] == checker.DISAGREEMENT, result

@pytest.mark.parametrize('fault', ['duplicate_json_key', 'float_overflow', 'lone_surrogate', 'non_utf8',
                                  'noncanonical_float', 'huge_integer'])
def test_noncanonical_json_before_lean(fault):
    raw, doc = pair()
    payload = encoded(raw, doc)
    if fault == 'duplicate_json_key':
        payload = payload.replace(b'"tier":1', b'"tier":1,"tier":1')
    elif fault == 'float_overflow':
        payload = payload.replace(b'"alpha":0.05', b'"alpha":1e999')
    elif fault == 'lone_surrogate':
        payload = payload.replace(b'"why_not_next":"', b'"why_not_next":"\\ud800')
    elif fault == 'non_utf8':
        payload = b'\xff' + payload
    elif fault == 'noncanonical_float':
        payload = payload.replace(b'"alpha":0.05', b'"alpha":0.050')
    else:
        payload = payload.replace(b'"tier":1', b'"tier":' + b'9' * 5000)
    assert payload != encoded(raw, doc), 'mutation must apply'
    result = checker.check_certificate(raw, payload, lean='unused', execute=never_start, spec=base.SPEC)
    assert result['reason_code'] == checker.MALFORMED, result

@pytest.mark.parametrize('proof', ['by exact (by decide)\n', 'by exact (by rfl)\n',
                                  'by exact (by decide +kernel)\n'])
def test_embedded_tactic_boundary(proof, lean_program, real_execute):
    """Observation only: kernel-check harmless syntax admitted inside `exact`."""
    raw, doc = pair()
    raw = raw.replace(b'by decide\n-- G6_CERT_MODEL_END',
                      (proof + '-- G6_CERT_MODEL_END').encode())
    result = checker.check_certificate(raw, encoded(raw, doc), lean=lean_program,
                                       execute=real_execute, spec=base.SPEC)
    assert result['verdict'] == 'accepted', result

def test_duplicate_claim_branch_refused_before_lean():
    raw, doc = pair()
    line = next(line for line in raw.splitlines(keepends=True) if b'| .n1_model' in line)
    raw = raw.replace(line, line + line, 1)
    result = checker.check_certificate(raw, encoded(raw, doc), lean='unused', execute=never_start, spec=base.SPEC)
    assert result['reason_code'] == checker.LAYOUT, result

@pytest.mark.parametrize('proof', ['by native_decide\n', 'by exact (by native_decide)\n',
    'by exact (by decide +native)\n', 'by exact (by decide (native := true))\n',
    'by exact (by «native_decide»)\n', 'by exact (by decіde)\n',
    'by decide /- harmless -/\n', 'by decide\ndef harmless : Nat := 0\n'])
def test_unsupported_or_native_syntax_precedes_lean(proof):
    raw, doc = pair()
    raw = raw.replace(b'by decide\n-- G6_CERT_MODEL_END',
                      (proof + '-- G6_CERT_MODEL_END').encode())
    result = checker.check_certificate(raw, encoded(raw, doc), lean='unused',
                                       execute=never_start, spec=base.SPEC)
    assert result['verdict'] == 'refused', result

def test_generator_valid_goldens_unchanged():
    assert generator.generate(base.SPEC, NONCE) == pair()[0]
    spec = copy.deepcopy(base.SPEC)
    spec['helpers'] = ['theorem native_zero : discount 0 0 = 0 := by native_decide']
    spec['models'][0]['proof'] = base.NATIVE_PROOF
    assert generator.generate(spec, NONCE) == pair('native_decide')[0]
