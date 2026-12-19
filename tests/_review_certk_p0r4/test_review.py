"""Evidence for review 4 at acc83c1a. All mutations stay in this directory."""
from __future__ import annotations

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("G6_LEAN"):
    _review_pytest.skip("review-time test: needs G6_LEAN", allow_module_level=True)

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess

import pytest
from g6.lean.lean_output import parse_axioms, parse_messages, parse_version_flag
from g6.lean.screen import screen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GOLDEN = ROOT / 'tests/completion_certificate/golden'
FIELDS = ('known_discharged', 'known_unknowns', 'unknown_unknowns', 'tier', 'completion_state')
NATIVE = 'G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero._native.native_decide.ax_1_1'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode('utf-8')


def sha(value):
    return hashlib.sha256(value).hexdigest()


def source(case):
    return (GOLDEN / case / 'Certificate.lean').read_bytes().decode('utf-8-sig').replace('\r\n', '\n')


def document(case):
    return json.loads((GOLDEN / case / 'certificate.json').read_bytes())


def module_at(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def native_golden_spec(oracle):
    """LEAD NOTE 5 (certk-p1-fu): these fixtures copy the native golden's source, so every case name maps to the
    native golden's generation spec (its private namespace) in the oracle."""
    spec = oracle.spec_for('native_decide')
    return lambda *_: spec


@pytest.fixture
def oracle():
    return module_at('review4_golden', GOLDEN.parent / 'test_golden.py')


@pytest.fixture(scope='module')
def lean():
    program = _review_os.environ["G6_LEAN"]
    result = subprocess.run([program, '--version'], capture_output=True, encoding='utf-8', timeout=15)
    assert result.returncode == 0 and parse_version_flag(result.stdout)['version'] == '4.32.0'
    return program


def rehash(doc, text):
    doc['checker']['certificate_sha256'] = sha(text.encode('utf-8'))
    doc['second_checker']['replay_result_digest'] = sha(canonical({key: doc[key] for key in FIELDS}))
    return doc


def save_case(name, text, doc, verdict, basis):
    folder = HERE / 'fixtures' / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'Certificate.lean').write_bytes(text.encode('utf-8'))
    (folder / 'certificate.json').write_bytes(canonical(rehash(copy.deepcopy(doc), text)))
    (folder / 'expected.json').write_bytes(canonical({'verdict': verdict, 'basis': basis}))
    return folder


def checked(program, folder, filename='Certificate.lean'):
    run = subprocess.run([program, '--json', filename], cwd=folder, capture_output=True, encoding='utf-8', timeout=60)
    messages, other = parse_messages(run.stdout)
    safe = [{k: m[k] for k in ('severity', 'line', 'text')} for m in messages]
    (folder / (filename + '.diagnostics.json')).write_bytes(canonical(safe))
    assert not other and run.returncode == 0 and not any(m['severity'] == 'error' for m in safe), safe
    return safe


def dependencies(text, messages):
    found = {}
    for line, command in enumerate(text.splitlines(), 1):
        if command.startswith('#print axioms '):
            answers = [m['text'] for m in messages if m['line'] == line and m['severity'] == 'information']
            assert len(answers) == 1
            found[command.split()[-1].removeprefix('_root_.')] = set(parse_axioms(answers[0]))
    return found


def checked_type(program, folder, text, name):
    suffix = f'set_option pp.fullNames true in\n#print _root_.{name}\n'
    (folder / 'Certificate.lean').write_bytes((text + suffix).encode('utf-8'))
    messages = checked(program, folder)
    line = len(text.splitlines()) + 2
    answer, = [m['text'] for m in messages if m['severity'] == 'information' and m['line'] == line]
    (folder / 'type_query.diagnostics.json').write_bytes(canonical(messages))
    # This independent extractor also handles universe binders in the header.
    header, type_text = answer.split(' : ', 1)
    assert header.startswith('axiom ' + name)
    # LEAD NOTE 2026-12-09 (certificate phase 1, limit d): collapse whitespace outside string literals only.
    from g6.completion_certificate.checker import type_text as canonical_type
    return canonical_type(type_text), header


def bounded_pair():
    text = source('native_decide').replace(
        'theorem ev_n1_model : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.proved (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_model) := .proof _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_model_proof',
        'theorem ev_n1_model : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.bounded (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_model) := .weaken (by decide) (.proof _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_model_proof)',
    ).replace('=> _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.proved _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_model', '=> _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.bounded _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_model')
    doc = document('native_decide')
    doc['known_discharged'][0]['strength'] = 'bounded-checked'
    return text, doc


def test_native_universe_header_can_be_hashed(lean, oracle, monkeypatch):
    text, doc = bounded_pair()
    text = text.replace('theorem native_zero : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide',
                        'theorem native_zero.{u} : ULift.up.{u} (0 : Nat) = ULift.up.{u} (0 : Nat) := by native_decide')
    text = text.replace('exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero\n',
                        'exact Nat.le_of_eq (congrArg ULift.down native_zero.{0})\n')
    folder = save_case('native_universes', text, doc, 'accepted',
                       'Native dependency has bounded strength, all tested floors hold; format hashes only the printed type, excluding its universe-bearing declaration header.')
    typ, header = checked_type(lean, folder, text, NATIVE)
    assert header.endswith('.{u}')
    assert all(not screen(term) for term in re.findall(r'^-- G6_CERT_MODEL_BEGIN [^\n]+\n(.*?)^-- G6_CERT_MODEL_END', text, re.M | re.S))
    native = next(a for a in doc['known_unknowns']['assumptions'] if a['axiom'] == NATIVE)
    native['claim_sha256'] = sha(typ.encode('utf-8'))
    save_case('native_universes', text, doc, 'accepted',
              'The format permits bounded native evaluation. This pair has the pinned type digest and exact assumptions union.')
    found = dependencies(text, checked(lean, folder))
    assert set.union(*found.values()) == {a['axiom'] for a in doc['known_unknowns']['assumptions']}
    # A genuine native_decide axiom, not a manually named synthetic axiom.
    assert oracle.native_proposition(text, NATIVE) == typ


@pytest.mark.parametrize('variant', ['receipt_null', 'claim_missing'])
def test_all_required_derivable_digests_are_guarded(variant, oracle, monkeypatch):
    text = source('valid')
    doc = document('valid')
    if variant == 'receipt_null':
        receipt = next(a for a in doc['known_unknowns']['assumptions'] if a['receipt_id'] is not None)
        receipt['claim_sha256'] = None
    else:
        del doc['known_discharged'][0]['claim_sha256']
    folder = save_case(variant, text, doc, 'refused',
                       'Required proposition digest is missing/null; JSON schema requires it, and independent replay reconstructs a different five-field table. No certificate may issue.')
    monkeypatch.setattr(oracle, 'GOLDEN', folder.parent)
    # The production guard must reject missing as well as incorrect digests.
    # All other hashes, including the submitted replay table, are consistent.
    with pytest.raises((AssertionError, KeyError)):
        oracle.test_golden_derived_digests(variant)


@pytest.mark.parametrize('axiom', ['Lean.ofReduceBool', 'Lean.trustCompiler'])
def test_builtin_native_axiom_type_control(axiom, lean, oracle):
    # These are imported Init axioms explicitly listed by the format.
    text = source('valid')
    folder = save_case('builtin_' + axiom.split('.')[-1], text, document('valid'), 'accepted',
                       'Unmodified valid pair. Additional print query is an independent diagnostic, not part of the submitted source.')
    typ, header = checked_type(lean, folder, text, axiom)
    assert oracle.native_proposition(text, axiom) == typ
    assert header == 'axiom ' + axiom
    save_case('builtin_' + axiom.split('.')[-1], text, document('valid'), 'accepted',
              'Unmodified valid pair, independent diagnostic confirms the built-in native axiom prints with the expected header.')


@pytest.mark.parametrize('change', ['source', 'subject', 'hash'])
def test_native_oracle_checks_current_source_control(change, lean, oracle, monkeypatch):
    text = source('native_decide')
    doc = document('native_decide')
    if change == 'source':
        text = text.replace('theorem native_zero : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide',
                            'theorem native_zero : True \u2227 _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide')
        text = text.replace('exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero\n', 'exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero.2\n')
    elif change == 'subject':
        doc['known_unknowns']['assumptions'][0]['subject'] = 'unrelated subject text'
    else:
        doc['known_unknowns']['assumptions'][0]['claim_sha256'] = '0' * 64
    folder = save_case('current_' + change, text, doc, 'refused',
                       'Original proved-native ceiling defect persists; source/hash mutations also have stale native digests. Subject is not a hash input.')
    monkeypatch.setattr(oracle, 'GOLDEN', folder.parent)
    monkeypatch.setattr(oracle, 'spec_for', native_golden_spec(oracle))  # LEAD NOTE 5
    if change == 'subject':
        oracle.test_golden_derived_digests('current_' + change)
    else:
        with pytest.raises(AssertionError):
            oracle.test_golden_derived_digests('current_' + change)


def test_native_oracle_has_no_stale_result_cache_control(lean, oracle):
    original = source('native_decide')
    changed = original.replace('theorem native_zero : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide',
                               'theorem native_zero : True \u2227 _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide')
    changed = changed.replace('exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero\n', 'exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero.2\n')
    first = oracle.native_proposition(original, NATIVE)
    second = oracle.native_proposition(changed, NATIVE)
    third = oracle.native_proposition(original, NATIVE)
    assert first != second and first == third


def test_review2_native_oracle_accepts_correct_changed_digest(lean, oracle, monkeypatch):
    text, doc = bounded_pair()
    text = text.replace('theorem native_zero : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide',
                        'theorem native_zero : True \u2227 _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide')
    text = text.replace('exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero\n', 'exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero.2\n')
    folder = save_case('review2_changed_native', text, doc, 'accepted',
                       'Bounded native helper has an extra true conjunct. The digest is independently recomputed from Lean, and all floors and receipt assumptions hold.')
    typ, _ = checked_type(lean, folder, text, NATIVE)
    native = next(a for a in doc['known_unknowns']['assumptions'] if a['axiom'] == NATIVE)
    native['claim_sha256'] = sha(oracle.native_claim(text, NATIVE).encode('utf-8'))  # LEAD NOTE 5: inspector triple
    assert native['claim_sha256'] != document('native_decide')['known_unknowns']['assumptions'][0]['claim_sha256']
    save_case('review2_changed_native', text, doc, 'accepted',
              'Format dependency ceiling permits bounded native evaluation; native claim digest is the checked full-names type, all other internal hashes refreshed.')
    assert set.union(*dependencies(text, checked(lean, folder)).values()) == {a['axiom'] for a in doc['known_unknowns']['assumptions']}
    monkeypatch.setattr(oracle, 'GOLDEN', folder.parent)
    monkeypatch.setattr(oracle, 'spec_for', native_golden_spec(oracle))  # LEAD NOTE 5
    oracle.test_golden_derived_digests('review2_changed_native')
    previous = module_at('review4_review2', ROOT / 'tests/_review_certk_p0r2/test_review.py')
    monkeypatch.setattr(previous, 'GOLDEN', folder.parent)
    previous.test_independent_format_hash_recomputation('review2_changed_native')


def test_native_private_header_can_be_hashed(lean, oracle):
    text, doc = bounded_pair()
    text = text.replace('theorem native_zero :', 'private theorem native_zero :')
    folder = save_case('native_private', text, doc, 'accepted',
                       'Generated native helper is private; all discharged declarations remain public. Native ceiling is bounded and exact dependency union remains declared.')
    # Independent root-context query: Lean prefixes this with private axiom.
    query = f'set_option pp.fullNames true in\n#print _root_.{NATIVE}\n'
    (folder / 'Certificate.lean').write_bytes((text + query).encode('utf-8'))
    messages = checked(lean, folder)
    answer, = [m['text'] for m in messages if m['line'] == len(text.splitlines()) + 2 and m['severity'] == 'information']
    assert answer.startswith('private axiom ' + NATIVE + ' : ')
    typ = ' '.join(answer.split(' : ', 1)[1].split())
    native = next(a for a in doc['known_unknowns']['assumptions'] if a['axiom'] == NATIVE)
    native['claim_sha256'] = sha(typ.encode('utf-8'))
    save_case('native_private', text, doc, 'accepted',
              'Private generated helper with a genuine native_decide dependency. Type digest follows the format, and all floors hold. Diagnostic header is not part of the type.')
    assert set.union(*dependencies(text, checked(lean, folder)).values()) == {a['axiom'] for a in doc['known_unknowns']['assumptions']}
    assert oracle.native_proposition(text, NATIVE) == typ


def test_pinned_rendering_distinguishes_native_string_types(lean):
    # This is explicitly a LIMIT of ruling 1, not a deviation from that rule.
    # Both pairs have the ACCEPTED verdict prescribed for bounded evidence.
    values = []
    for label, spaces in [('one_space', ' '), ('two_spaces', '  ')]:
        text, doc = bounded_pair()
        literal = 'alpha' + spaces + chr(0x03b2)
        text = text.replace('theorem native_zero : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide',
                            f'theorem native_zero : ("{literal}" = "{literal}") \u2227 _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide')
        text = text.replace('exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero\n', 'exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero.2\n')
        folder = save_case('native_string_' + label, text, doc, 'accepted',
                           'Both native types are true and all rows have bounded/tested strengths. Ruling 1 collapses whitespace even inside printed string literals; this fixture records its consequent identity limit.')
        typ, _ = checked_type(lean, folder, text, NATIVE)
        native = next(a for a in doc['known_unknowns']['assumptions'] if a['axiom'] == NATIVE)
        native['claim_sha256'] = sha(typ.encode('utf-8'))
        save_case('native_string_' + label, text, doc, 'accepted',
                  'Format-prescribed verdict: bounded native evaluation with the pinned digest, all floors satisfied. Distinct string literal contents share a digest because the pinned rule collapses every whitespace run.')
        assert set.union(*dependencies(text, checked(lean, folder)).values()) == {a['axiom'] for a in doc['known_unknowns']['assumptions']}
        raw_type = next(m['text'].split(' : ', 1)[1] for m in json.loads((folder / 'type_query.diagnostics.json').read_bytes()) if m['line'] == len(text.splitlines()) + 2)
        (folder / 'rendering.json').write_bytes(canonical({'raw_type': raw_type, 'pinned_type': typ, 'sha256': native['claim_sha256']}))
        values.append((raw_type, native['claim_sha256']))
    assert values[0][0] != values[1][0]
    assert values[0][1] != values[1][1], 'ruling-1 encoding collapses different native proposition strings to the same digest'


def test_review2_native_oracle_rejects_stale_changed_digest(lean, oracle, monkeypatch):
    text, doc = bounded_pair()
    text = text.replace('theorem native_zero : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide',
                        'theorem native_zero : True \u2227 _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide')
    text = text.replace('exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero\n', 'exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero.2\n')
    folder = save_case('review2_stale_native', text, doc, 'refused',
                       'All floors hold; only native proposition digest is stale. Independent replay must reconstruct the changed native type and disagree.')
    typ, _ = checked_type(lean, folder, text, NATIVE)
    assert sha(typ.encode('utf-8')) != doc['known_unknowns']['assumptions'][0]['claim_sha256']
    save_case('review2_stale_native', text, doc, 'refused',
              'The stale native proposition digest causes replay disagreement; the row ceiling is bounded and every other internal digest has been refreshed.')
    monkeypatch.setattr(oracle, 'GOLDEN', folder.parent)
    monkeypatch.setattr(oracle, 'spec_for', native_golden_spec(oracle))  # LEAD NOTE 5
    with pytest.raises(AssertionError):
        oracle.test_golden_derived_digests('review2_stale_native')
    previous = module_at('review4_review2_stale', ROOT / 'tests/_review_certk_p0r2/test_review.py')
    monkeypatch.setattr(previous, 'GOLDEN', folder.parent)
    with pytest.raises(AssertionError):
        previous.test_independent_format_hash_recomputation('review2_stale_native')
