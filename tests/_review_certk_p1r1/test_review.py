"""Phase 1 review: safe conformance cases against a named archived revision.

No model or network calls; synthetic runner replies are explicitly labelled.
An acceptance assertion uses real Lean unless the test name says transcript.
"""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("CERTK_REVIEW_SNAPSHOT"):
    _review_pytest.skip("review-time test: needs CERTK_REVIEW_SNAPSHOT", allow_module_level=True)

from pathlib import Path
import copy
import importlib.util
import json
import os
import subprocess
import pytest

SNAPSHOT = Path(os.environ['CERTK_REVIEW_SNAPSHOT'])
if not (SNAPSHOT / 'src/g6/completion_certificate/checker.py').is_file():
    pytest.skip('Phase 1 checker and generator do not exist at this revision (ee4433be: not applicable)', allow_module_level=True)
from g6.completion_certificate import checker, generator, trusted
from g6.lean.lean_output import FILE_NAME

assert Path(checker.__file__).resolve().is_relative_to(SNAPSHOT)
GOLDEN = SNAPSHOT / 'tests/completion_certificate/golden'
spec_module = importlib.util.spec_from_file_location('archived_generator_tests', SNAPSHOT / 'tests/completion_certificate/test_generator.py')
base = importlib.util.module_from_spec(spec_module)
spec_module.loader.exec_module(base)
NONCE = '0123456789abcdef0123456789abcdef'
NS = generator.private_namespace(base.SPEC)

def pair():
    return (GOLDEN / 'valid/Certificate.lean').read_bytes(), json.loads((GOLDEN / 'valid/certificate.json').read_bytes())

def encoded(raw, doc):
    doc = copy.deepcopy(doc)
    doc['checker']['certificate_sha256'] = checker._sha(raw)
    doc['second_checker']['replay_result_digest'] = checker._sha(checker._canonical({k: doc[k] for k in checker.TABLE}))
    return checker._canonical(doc)

def never_run(*args):
    pytest.fail('Lean was invoked before a required preflight refusal')

@pytest.fixture
def real_execute(tmp_path):
    program = os.environ['CERTK_REVIEW_LEAN']
    try:
        version = subprocess.run([program, '--version'], capture_output=True, text=True, timeout=15)
    except OSError as exc:
        pytest.skip(f'Sandbox stopped Lean version probe: {exc}')
    assert version.returncode == 0 and 'version 4.32.0,' in version.stdout, version.stdout + version.stderr
    def execute(lean, arguments, text):
        if text is not None:
            (tmp_path / FILE_NAME).write_bytes(text.encode('utf-8'))
        run = subprocess.run([lean, *arguments], cwd=tmp_path, capture_output=True, encoding='utf-8', timeout=120)
        return run.returncode, run.stdout + run.stderr
    return execute

@pytest.mark.parametrize('mutation', ['missing_branch', 'spec_drift'])
def test_layout_refused_before_any_lean_run(mutation):
    raw, doc = pair()
    text = raw.decode('utf-8')
    spec = base.SPEC  # LEAD NOTE 2026-12-09 (certk r3, ruling 1): the spec is mandatory
    if mutation == 'missing_branch':
        text = text.replace(f'  | _root_.{NS}.Obl.caller_export => _root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.noCheck\n', '  | _ => .notEstablished .noCheck\n')
    else:
        text = text.replace('def discount', 'def review_benign : Nat := 0\ndef discount')
        spec = base.SPEC
    raw = text.encode('utf-8')
    result = checker.check_certificate(raw, encoded(raw, doc), lean='unused', execute=never_run, spec=spec)
    assert result['reason_code'] == checker.LAYOUT, result

@pytest.mark.parametrize('field,value', [
    ('escape_rate', {'unexpected': True}),
    ('novelty_rate', None),
    ('capture_recapture', []),
    ('distance', {'in_range': True, 'out_of_range_features': [], 'similar_measured_tasks': -1}),
])
def test_nested_unknowns_schema_is_closed(field, value, real_execute):
    raw, doc = pair()
    doc['unknown_unknowns'][field] = value
    result = checker.check_certificate(raw, encoded(raw, doc), lean=os.environ['CERTK_REVIEW_LEAN'], execute=real_execute, spec=base.SPEC)
    assert (result['verdict'], result['reason_code']) == ('refused', checker.MALFORMED), result

@pytest.mark.parametrize('field,value', [('class', 'C12'), ('claim_text', ''), ('claim_text', 42)])
def test_open_row_schema_is_validated(field, value, real_execute):
    raw, doc = pair()
    doc['known_unknowns']['not_established'][0][field] = value
    result = checker.check_certificate(raw, encoded(raw, doc), lean=os.environ['CERTK_REVIEW_LEAN'], execute=real_execute, spec=base.SPEC)
    assert (result['verdict'], result['reason_code']) == ('refused', checker.MALFORMED), result

def test_lone_surrogate_is_malformed(real_execute):
    raw, doc = pair()
    doc['known_discharged'][0]['claim_text'] = '\ud800'
    result = checker.check_certificate(raw, encoded(raw, doc), lean=os.environ['CERTK_REVIEW_LEAN'], execute=real_execute, spec=base.SPEC)
    assert (result['verdict'], result['reason_code']) == ('refused', checker.MALFORMED), result

@pytest.mark.parametrize('field', ['not_established', 'assumptions'])
def test_wrong_container_type_is_refused_without_raising(field):
    raw, doc = pair()
    doc['known_unknowns'][field] = None
    result = checker.check_certificate(raw, encoded(raw, doc), lean='unused', execute=never_run, spec=base.SPEC)
    assert (result['verdict'], result['reason_code']) == ('refused', checker.MALFORMED), result

def test_model_region_contains_one_term_even_with_spec(real_execute):
    spec = copy.deepcopy(base.SPEC)
    # A harmless, unused definition tests term ownership without unproved facts or code execution.
    spec['models'][1]['proof'] = 'by decide\ndef review_benign : Nat := 0\n'
    raw = generator.generate(spec, NONCE)
    _, doc = pair()
    result = checker.check_certificate(raw, encoded(raw, doc), lean=os.environ['CERTK_REVIEW_LEAN'], execute=real_execute,
                                       spec=base.SPEC)
    assert result['verdict'] == 'refused', result

@pytest.mark.parametrize('mutation', ['duplicate_model', 'trailing_comment_in_type'])
def test_generator_refuses_invalid_specs(mutation):
    spec = copy.deepcopy(base.SPEC)
    if mutation == 'duplicate_model':
        spec['models'].append(copy.deepcopy(spec['models'][0]))
    else:
        spec['models'][1]['type'] = 'True -- unterminated generated header'
    with pytest.raises(ValueError):
        generator.generate(spec, NONCE)

def test_nonce_only_changes_reserved_trailer():
    first = generator.generate(base.SPEC, NONCE)
    second = generator.generate(base.SPEC, 'f' * 32)
    assert first.split(b'-- G6_CERT_AXIOMS_BEGIN')[0] == second.split(b'-- G6_CERT_AXIOMS_BEGIN')[0]
    assert first.replace(NONCE.encode(), b'f' * 32) == second

@pytest.mark.parametrize('fault', ['crlf', 'bom', 'trailing_blank', 'invalid_utf8'])
def test_byte_faults_are_refused_without_lean(fault):
    raw, doc = pair()
    raw = {'crlf': raw.replace(b'\n', b'\r\n'), 'bom': b'\xef\xbb\xbf' + raw,
           'trailing_blank': raw + b'\n', 'invalid_utf8': raw[:-1] + b'\xff\n'}[fault]
    result = checker.check_certificate(raw, encoded(raw, doc), execute=never_run, spec=base.SPEC)
    assert result['verdict'] == 'refused', result

@pytest.fixture
def valid_transcript(real_execute):
    raw, doc = pair()
    code, output = trusted.stages(os.environ['CERTK_REVIEW_LEAN'], raw.decode('utf-8'),
                                  trusted.canonical_json(trusted.request(base.SPEC)).decode(), real_execute)
    assert code == 0, output
    return raw, doc, [json.loads(line) for line in output.splitlines() if line.strip()]

@pytest.mark.parametrize('fault', ['wrong_file', 'extra_trailer_reply', 'empty_axiom_element'])
def test_malformed_transcript_is_refused(fault, valid_transcript):
    raw, doc, messages = valid_transcript
    messages = copy.deepcopy(messages)
    if fault == 'wrong_file':
        for message in messages:
            message['fileName'] = 'Different.lean'
    elif fault == 'extra_trailer_reply':
        extra = copy.deepcopy(messages[-1])
        extra['detail'] = 'unexpected answer on the reserved closing marker'
        messages.append(extra)
    else:
        message = next(m for m in messages if NS + '.ev_n1_model' in m['axioms'])
        message['axioms'][NS + '.ev_n1_model'].append('')
    def execute(lean, arguments, text):
        if arguments == ['--version']:
            return 0, 'Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 1234, Release)'
        if arguments[:1] != ['--run']:
            return 0, ''
        return 0, '\n'.join(json.dumps(m) for m in messages)
    result = checker.check_certificate(raw, encoded(raw, doc), lean=os.environ['CERTK_REVIEW_LEAN'], execute=execute, spec=base.SPEC)
    assert (result['verdict'], result['reason_code']) == ('refused', 'G6_E_LEAN_OUTPUT_UNRECOGNISED'), result

@pytest.mark.parametrize('fault', ['nonzero', 'timeout', 'missing_end', 'wrong_version'])
def test_failed_transcript_never_passes(fault, valid_transcript):
    from g6.lean.envelope import Refusal, TIME_LIMIT
    raw, doc, messages = valid_transcript
    def execute(lean, arguments, text):
        if arguments == ['--version']:
            return 0, 'Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 1234, Release)'
        if arguments[:1] != ['--run']:
            return 0, ''
        if fault == 'timeout':
            raise Refusal(TIME_LIMIT, 'test timeout')
        changed = copy.deepcopy(messages)
        if fault == 'missing_end':
            changed = [{k: v for k, v in m.items() if k != 'version'} for m in changed]
        if fault == 'wrong_version':
            for m in changed:
                if m['version'].startswith('4.'):
                    m['version'] = '4.31.0'
        return (1 if fault == 'nonzero' else 0), '\n'.join(json.dumps(m) for m in changed)
    result = checker.check_certificate(raw, encoded(raw, doc), lean=os.environ['CERTK_REVIEW_LEAN'], execute=execute, spec=base.SPEC)
    assert result['verdict'] == 'refused', result

def test_refusal_codes_are_declared():
    import g6.completion_certificate as package
    import g6.lean as lean_package
    for name in ('BOM', 'CRLF', 'MALFORMED', 'DIGEST', 'LAYOUT', 'BINDING', 'STRENGTH', 'DISAGREEMENT'):
        assert getattr(checker, name) in package.__g6_refusals__
    assert checker.LEAN_VERSION_MISMATCH in lean_package.__g6_refusals__

def test_character_quotes_are_not_string_delimiters(real_execute):
    from g6.lean.lean_output import parse_messages
    # A harmless Lean type, with a quote character and enough conjunctions to wrap the default printer.
    text = "axiom quote_type : ('\\\"' = '\\\"') " + ' \u2227 '.join([''] + ['True'] * 20) + '\n'
    text += 'set_option pp.fullNames true in\n#print quote_type\n'
    code, output = real_execute(os.environ['CERTK_REVIEW_LEAN'], ['--json', FILE_NAME], text)
    messages, other = parse_messages(output)
    assert code == 0 and not other, output
    printed, = [m['text'] for m in messages if m['severity'] == 'information']
    # There are no string literals here; every run of whitespace is outside a string.
    expected = ' '.join(printed.split(' : ', 1)[1].split())
    assert checker.axiom_type(printed, 'quote_type') == expected, printed

def test_native_character_digest_uses_the_canonical_type(real_execute):
    from g6.lean.lean_output import parse_messages
    text, doc = base.base.bounded_pair(
        "theorem native_zero : (Char.ofNat 34 = Char.ofNat 34) \u2227 discount 0 0 = 0",
        'exact Nat.le_of_eq native_zero.2\n')
    native = generator.private_namespace(base.base.bounded_spec(
        "theorem native_zero : (Char.ofNat 34 = Char.ofNat 34) \u2227 discount 0 0 = 0",
        'exact Nat.le_of_eq native_zero.2\n')) + '.native_zero._native.native_decide.ax_1_1'
    probe = text + f'set_option pp.fullNames true in\n#print _root_.{native}\n'
    code, output = real_execute(os.environ['CERTK_REVIEW_LEAN'], ['--json', FILE_NAME], probe)
    messages, other = parse_messages(output)
    assert code == 0 and not other, output
    answer, = [m['text'] for m in messages if m['line'] == text.count('\n') + 2]
    # Independent header cut: this controlled axiom has no binders/modifiers. There are no strings.
    header, typ = answer.split(' : ', 1)
    assert header == 'axiom ' + native, answer
    typ = ' '.join(typ.split())
    # LEAD NOTE 5 (certk-p1-fu): the native claim digest is the fixed inspector's triple; the printed type above
    # stays a diagnostic only.
    spec = base.base.bounded_spec("theorem native_zero : (Char.ofNat 34 = Char.ofNat 34) \u2227 discount 0 0 = 0",
                                  'exact Nat.le_of_eq native_zero.2\n')
    evidence = trusted.inspect_environment(os.environ['CERTK_REVIEW_LEAN'], text, spec,
                                           execute=real_execute)['native_types'][native]
    triple = {'full_name': evidence['full_name'], 'axioms': evidence['axioms'],
              'type_expr_sha256': checker._sha(evidence['type_expr'].encode('utf-8'))}
    next(a for a in doc['known_unknowns']['assumptions'] if a['axiom'] == native)['claim_sha256'] = checker._sha(
        checker._canonical(triple))
    raw = text.encode('utf-8')
    result = checker.check_certificate(raw, encoded(raw, doc), lean=os.environ['CERTK_REVIEW_LEAN'], execute=real_execute, spec=base.base.bounded_spec("theorem native_zero : (Char.ofNat 34 = Char.ofNat 34) \u2227 discount 0 0 = 0", 'exact Nat.le_of_eq native_zero.2\n'))
    assert result['verdict'] == 'accepted', result
