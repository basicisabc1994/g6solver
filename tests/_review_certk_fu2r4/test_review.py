"""Adversarial review 4 of certk-p1-fu2 (2e8ff5e1..8f9d5691); load only through run_review.py.

Focus: the isolation refusal's non_path_reason channel (claims 2 and 3) and evidence fields on the same refusal (c).
Each test swaps confine.plan for a Plan (or Plan subclass) with no backend and requires isolation, so the run is
refused before any Lean process starts. The stand-in `lean` is never run.
"""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("CERTK_REVIEW_SNAPSHOT"):
    _review_pytest.skip("review-time test: needs CERTK_REVIEW_SNAPSHOT", allow_module_level=True)

from dataclasses import dataclass
from pathlib import Path
import copy
import hashlib
import json
import os

import pytest

SNAPSHOT = Path(os.environ['CERTK_REVIEW_SNAPSHOT'])
from g6.completion_certificate import checker, generator  # noqa: E402
from g6.core import confine  # noqa: E402
from g6.lean import runner  # noqa: E402
from g6.lean.envelope import Refusal  # noqa: E402

assert Path(checker.__file__).resolve().is_relative_to(SNAPSHOT)
GOLDEN = SNAPSHOT / 'tests/completion_certificate/golden'
NONCE = '0123456789abcdef0123456789abcdef'
CODE = 'G6_E_ISOLATION_UNAVAILABLE'
WIN_ELAN, POSIX_ELAN = '\\'.join(('C:', 'Users', 'Jane Doe', '.elan')), '/'.join(('', 'home', 'jane', '.elan'))
DRIVE, POSIX = WIN_ELAN + '\\toolchains\\bin', POSIX_ELAN + '/toolchains/bin'
WHY_PATH = f'the AppContainer cannot read {WIN_ELAN}, {POSIX_ELAN}'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def mini():
    return {'namespace': 'Change', 'obligations': [{'name': 'goal', 'claim': 'True'}],
            'world': [], 'world_predicates': [], 'receipts': [], 'helpers': [],
            'models': [{'name': 'goal_proof', 'type': 'True', 'proof': 'by trivial\n'}],
            'evidence': [{'obligation': 'goal', 'strength': 'proved', 'term': '.proof goal_proof'}],
            'open': {}, 'policy': ['def ok (_ : Nat) (_ : Obl) : Bool := Bool.true'],
            'tier': 1, 'tier_proof': 'by intro o; rfl'}


def document(spec, raw):
    doc = json.loads((GOLDEN / 'valid/certificate.json').read_bytes())
    ns = generator.private_namespace(spec)
    doc['known_discharged'] = [{'obligation': o['name'], 'class': 'C8', 'claim_text': 'Reviewer fixture row.',
                                'claim_sha256': sha(o['claim'].encode()), 'strength': 'proved',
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


@dataclass(frozen=True)
class ReasonPlan(confine.Plan):
    non_path_reason: object = None


class RaisingPlan(confine.Plan):
    @property
    def non_path_reason(self):
        raise ValueError('backend probe failed at ' + DRIVE)


def stub_lean(tmp_path):
    program = tmp_path / 'bin' / 'lean.cmd'
    program.parent.mkdir(parents=True)
    program.write_bytes(b'@echo off\r\necho Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 0, Release)\r\n')
    return str(program)


def install(monkeypatch, make):
    monkeypatch.delenv('G6_ALLOW_UNCONFINED', raising=False)
    monkeypatch.setenv('G6_REQUIRE_ISOLATION', '1')
    monkeypatch.setattr(confine, 'plan', lambda confinement, python=None: make(confinement))


def via_checker(tmp_path, monkeypatch, make):
    install(monkeypatch, make)
    spec = mini()
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=stub_lean(tmp_path))
    return result['reason_code'], result['detail']


def via_runner(tmp_path, monkeypatch, make, certificate):
    install(monkeypatch, make)
    lean = stub_lean(tmp_path)
    with pytest.raises(Refusal) as caught:
        if certificate:
            runner.run_certificate(lean, 'example : True := by trivial\n', '{}')
        else:
            runner.run(lean, ['--json', 'Proof.lean'], file_text='example : True := by trivial\n', seconds=1,
                       memory_mb=256, cap=1024, record={})
    return caught.value.code, caught.value.reason


def path_free(text):
    for piece in ('Jane', '.elan', 'toolchains', '/home/', 'C:\\', 'C:\\\\'):
        assert piece not in text, (piece, text)


REASONS = {
    'drive-and-posix-path': 'AppContainer could not read ' + DRIVE + ' or ' + POSIX,
    'quoted-path-with-space': f'cannot read "{WIN_ELAN}"',
    'lean-position-prefix': DRIVE + '\\Proof.lean:3:7: error',
}
ENTRY = ['checker', 'run', 'run_certificate']


def refuse(entry, tmp_path, monkeypatch, make):
    if entry == 'checker':
        return via_checker(tmp_path, monkeypatch, make)
    return via_runner(tmp_path, monkeypatch, make, entry == 'run_certificate')


# --- (a) claim 3: a present non_path_reason "cannot smuggle a path" -----------------------------------------------------

@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(REASONS.values()), ids=list(REASONS))
def test_present_reason_cannot_smuggle_a_path(entry, reason, tmp_path, monkeypatch):
    code, detail = refuse(entry, tmp_path, monkeypatch, lambda c: ReasonPlan(None, 'clean why', c, None, reason))
    assert code == CODE
    assert len(detail) <= 400
    path_free(detail)


# --- (a) claim 2: escaped at every entry point (control characters and ANSI) ------------------------------------------

@pytest.mark.parametrize('entry', ENTRY)
def test_present_reason_is_escaped(entry, tmp_path, monkeypatch):
    reason = 'backend off\x1b[31m red\r\nforged line\x00'
    code, detail = refuse(entry, tmp_path, monkeypatch, lambda c: ReasonPlan(None, 'clean why', c, None, reason))
    assert code == CODE
    assert not any(ord(ch) < 32 or ord(ch) == 127 for ch in detail), repr(detail)


@pytest.mark.parametrize('entry', ENTRY)
def test_present_reason_is_capped(entry, tmp_path, monkeypatch):
    code, detail = refuse(entry, tmp_path, monkeypatch,
                          lambda c: ReasonPlan(None, 'clean why', c, None, '\x01' * 5000))
    assert code == CODE and len(detail) <= 400, len(detail)


# --- (a)/(b) non-string or raising attributes: interim text, the code kept, never Plan.why -------------------------------

@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('value', [None, '', 7, b'bytes ' + DRIVE.encode(), ['C:\\x']], ids=repr)
def test_absent_or_non_string_reason_gives_interim_text(entry, value, tmp_path, monkeypatch):
    code, detail = refuse(entry, tmp_path, monkeypatch, lambda c: ReasonPlan(None, WHY_PATH, c, None, value))
    assert code == CODE
    assert 'the isolation backend is unavailable; run `g6 doctor` to see why' in detail
    path_free(detail)


@pytest.mark.parametrize('entry', ENTRY)
def test_raising_reason_attribute_keeps_the_code(entry, tmp_path, monkeypatch):
    code, detail = refuse(entry, tmp_path, monkeypatch, lambda c: RaisingPlan(None, WHY_PATH, c))
    assert code == CODE
    path_free(detail)


@pytest.mark.parametrize('entry', ENTRY)
def test_bound_plan_never_reads_why(entry, tmp_path, monkeypatch):
    code, detail = refuse(entry, tmp_path, monkeypatch, lambda c: confine.Plan(None, WHY_PATH, c))
    assert code == CODE
    path_free(detail)
    assert 'AppContainer' not in detail


# --- (c) check_proof's evidence on the same isolation refusal --------------------------------------------------------

# LEAD NOTE 2026-12-10 (certk-p1-fu2 review 4 F4, a 0.5.0 release limit, pre-existing): strict xfail until
# check_proof's evidence stops carrying run_dir, argv, executable and the isolation record on this refusal.
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="0.5.0 known limit: on an isolation refusal check_proof's evidence still carries run_dir, argv, "
    "executable and the isolation record, which can name local folders (the refusal text itself is path-free)",
)
def test_check_proof_evidence_on_isolation_refusal_is_path_free(tmp_path, monkeypatch):
    from g6.lean import proof
    monkeypatch.setenv('G6_LEAN', stub_lean(tmp_path))
    install(monkeypatch, lambda c: confine.Plan(None, WHY_PATH, c))
    result = proof.check_proof('theorem t : True := trivial\n', 't')
    data = result.model_dump() if hasattr(result, 'model_dump') else dict(result)
    evidence = data['evidence'][0]
    assert evidence['code'] == CODE
    leaks = {key: value for key, value in evidence.items()
             if any(p in json.dumps(value, ensure_ascii=False) for p in ('Jane', '.elan', json.dumps(str(tmp_path))[1:-1], 'g6-lean-'))}
    assert not leaks, sorted(leaks)
