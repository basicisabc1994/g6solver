"""Adversarial review 1 of certk-p1-fu3 (9f4ccaf5..c5932e64); load only through run_review.py.

Focus: the masker, mask/escape/cap order, the raising branch and every copy of a present Plan.non_path_reason.
Each test swaps confine.plan for a no-backend Plan under G6_REQUIRE_ISOLATION=1, so every run is refused before Lean
starts. The checker's `lean --version` call is answered by a patched runner._execute; no program is ever started.
"""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("CERTK_REVIEW_SNAPSHOT"):
    _review_pytest.skip("review-time test: needs CERTK_REVIEW_SNAPSHOT", allow_module_level=True)

from dataclasses import dataclass
from pathlib import Path
import os
import re
import tempfile
import time

import pytest

SNAPSHOT = Path(os.environ['CERTK_REVIEW_SNAPSHOT'])
from g6.completion_certificate import checker, generator  # noqa: E402
from g6.core import confine  # noqa: E402
from g6.lean import proof, runner, search  # noqa: E402
from g6.lean.envelope import Refusal  # noqa: E402
from tests.completion_certificate.test_checker_fu_repair3 import NONCE, document, mini  # noqa: E402

assert Path(checker.__file__).resolve().is_relative_to(SNAPSHOT)
CODE = 'G6_E_ISOLATION_UNAVAILABLE'
INTERIM = 'the isolation backend is unavailable; run `g6 doctor` to see why'
ENTRY = ['checker', 'run', 'run_certificate', 'check_proof']
SECRET = 'fixturesecret'
# The home roots are filled in at run time, so the file writes out no user folder for the release scan to find.
USERS, HOME = 'Users', 'home'


@dataclass(frozen=True)
class ReasonPlan(confine.Plan):
    non_path_reason: object = None


def setup(tmp_path, monkeypatch, make):
    monkeypatch.delenv('G6_ALLOW_UNCONFINED', raising=False)
    monkeypatch.setenv('G6_REQUIRE_ISOLATION', '1')
    monkeypatch.setattr(confine, 'plan', lambda confinement, python=None: make(confinement))
    program = tmp_path / 'lean.cmd'
    program.write_bytes(b'never run')
    monkeypatch.setenv('G6_LEAN', str(program))

    def version_only(argv, *args, **kwargs):
        assert argv[-1] == '--version', 'a refused plan must not execute source'
        return 0, 'Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 0, Release)'

    monkeypatch.setattr(runner, '_execute', version_only)
    return str(program)


def copies(entry, tmp_path, monkeypatch, make):
    """Every text copy of the refusal a caller can see at one entry point (asserts the code)."""
    lean = setup(tmp_path, monkeypatch, make)
    if entry == 'checker':
        spec = mini()
        raw = generator.generate(spec, NONCE)
        result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=lean)
        assert result['reason_code'] == CODE, result
        return [result['detail']]
    if entry == 'check_proof':
        result = proof.check_proof('theorem t : True := by trivial\n', 't').model_dump()
        assert result['code'] == CODE, (result['code'], result['reason'])
        return [result['reason'], result['warning_card']['message'], result['evidence'][0]['reason']]
    with pytest.raises(Refusal) as caught:
        if entry == 'run':
            runner.run(lean, ['--json', 'Proof.lean'], file_text='example : True := by trivial\n', seconds=1,
                       memory_mb=256, cap=1024, record={})
        else:
            runner.run_certificate(lean, 'example : True := by trivial\n', '{}')
    assert caught.value.code == CODE
    return [caught.value.reason, str(caught.value)]


def reason_plan(value):
    return lambda c: ReasonPlan(None, 'backend prose withheld', c, None, value)


def secret_free(texts):
    for text in texts:
        assert len(text) <= 400 or text.startswith(CODE + ': '), len(text)
        assert SECRET not in text.lower() and '.elan' not in text, text


# --- (a) absolute paths whose folder holds a space (or NBSP), unquoted ------------------------------------------------

SPACED = {
    'posix-space': f'cannot read /{HOME}/fixture Secret/.elan/toolchains',
    'drive-forward-slash-space': f'cannot read C:/{USERS}/Fixture Secret/.elan/toolchains',
    'mixed-separators-space': f'cannot read C:\\{USERS}\\Fixture Secret/.elan/toolchains',
    'verbatim-prefix-space': f'cannot read \\\\?\\C:\\{USERS}\\Fixture Secret\\.elan',
    'unc-space': 'cannot read \\\\host\\share\\Fixture Secret\\.elan',
    'posix-nbsp': f'cannot read /{HOME}/fixture\u00a0Secret/.elan',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(SPACED.values()), ids=list(SPACED))
def test_spaced_absolute_path_is_masked(entry, reason, tmp_path, monkeypatch):
    texts = copies(entry, tmp_path, monkeypatch, reason_plan(reason.replace('Secret', 'fixturesecret')))
    secret_free(texts)


# --- (a) absolute paths glued to a non-delimiter (label, URI scheme, bidi mark, guillemet) or root-relative ----------

GLUED = {
    'colon-label-drive': f'cannot read folder:C:\\{USERS}\\fixturesecret\\.elan',
    'colon-label-posix': f'read-only:/{HOME}/fixturesecret/.elan',
    'file-uri': f'cannot read file:///C:/{USERS}/fixturesecret/.elan',
    'root-relative': f'cannot read \\{USERS}\\fixturesecret\\.elan',
    'bidi-mark-glued': f'cannot read \u202aC:\\{USERS}\\fixturesecret\\.elan',
    'guillemet-glued': f'cannot read \u00abC:\\{USERS}\\fixturesecret\\.elan\u00bb',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(GLUED.values()), ids=list(GLUED))
def test_glued_absolute_path_is_masked(entry, reason, tmp_path, monkeypatch):
    secret_free(copies(entry, tmp_path, monkeypatch, reason_plan(reason)))


# --- (a) user-naming forms that are not absolute until expanded --------------------------------------------------------

USER_FORMS = {
    'env-var-drive': 'cannot read %HOMEDRIVE%\\Users\\fixturesecret\\.elan',
    'drive-relative': 'cannot read C:Users\\fixturesecret\\.elan',
    'tilde-user': 'cannot read ~fixturesecret',
}


@pytest.mark.parametrize('entry', ['run', 'checker'])
@pytest.mark.parametrize('reason', list(USER_FORMS.values()), ids=list(USER_FORMS))
def test_user_naming_forms_are_masked(entry, reason, tmp_path, monkeypatch):
    secret_free(copies(entry, tmp_path, monkeypatch, reason_plan(reason)))


# --- (a) control: forms the repair claims, plus 8.3 names, \\.\ without spaces, split by controls ----------------------

CONTROL = {
    'short-name': f'cannot read C:\\{USERS}\\FIXTUR~1\\fixturesecret',
    'device-prefix': f'cannot read \\\\.\\C:\\{USERS}\\fixturesecret\\.elan',
    'tilde-slash': 'cannot read ~fixturesecret/.elan',
    'tab-in-folder': f'cannot read C:\\{USERS}\\fixture\tSecret\\fixturesecret\\.elan',
    'quoted-posix-space': f"cannot read '/{HOME}/fixture secret/fixturesecret/.elan'",
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(CONTROL.values()), ids=list(CONTROL))
def test_control_forms_are_masked(entry, reason, tmp_path, monkeypatch):
    secret_free(copies(entry, tmp_path, monkeypatch, reason_plan(reason)))


# --- (b) order of operations: the checker's second position strip and the escape cap ------------------------------

@pytest.mark.parametrize('entry', ENTRY)
def test_every_copy_keeps_the_isolation_statement(entry, tmp_path, monkeypatch):
    # The runner strips one file:line:column: field; the checker strips a second one from the WHOLE message.
    for text in copies(entry, tmp_path, monkeypatch, reason_plan('probe x:1:2:y:3:4: tail')):
        assert '[' + CODE + ']' in text and 'Lean was not run' in text, text


@pytest.mark.parametrize('entry', ENTRY)
def test_non_ascii_reason_is_capped_after_escaping(entry, tmp_path, monkeypatch):
    reason = ('\u05d0\u202e\U0001f600\ud800' * 400)
    for text in copies(entry, tmp_path, monkeypatch, reason_plan(reason)):
        if text.startswith(CODE + ': '):
            text = text[len(CODE) + 2:]
        assert len(text) <= 400 and text.isascii(), (len(text), text[-40:])
        assert not re.search(r'\\(u[0-9a-fA-F]{0,3})?$', text), text[-20:]


PARTIAL = re.compile(r'(?<!\\)(\\\\)*\\(u[0-9a-fA-F]{0,3})?$')


def test_search_candidate_reasons_have_no_half_escape(tmp_path, monkeypatch):
    bad = []
    for pad in range(6):
        (tmp_path / str(pad)).mkdir()
        setup(tmp_path / str(pad), monkeypatch, reason_plan('a' * pad + '\x01' * 120))
        result = search.prove('True', tactics=search.CORE_TACTICS[:1], budget=1).model_dump()
        for candidate in result['candidates']:
            assert candidate['code'] == CODE
            if PARTIAL.search(candidate['reason']):
                bad.append((pad, candidate['reason'][-12:]))
    assert not bad, bad


# --- (c) the raising branch: a reason object whose truth test raises -------------------------------------------------

class BoolRaises(str):
    def __bool__(self):
        raise ValueError(f'probe failed at C:\\{USERS}\\fixturesecret\\.elan')


class LenRaises(str):
    def __len__(self):
        raise ValueError(f'probe failed at C:\\{USERS}\\fixturesecret\\.elan')


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('kind', [BoolRaises, LenRaises], ids=['__bool__', '__len__'])
def test_reason_object_that_raises_keeps_code_and_interim(entry, kind, tmp_path, monkeypatch):
    try:
        texts = copies(entry, tmp_path, monkeypatch, reason_plan(kind('backend off')))
    except Exception as exc:  # noqa: BLE001 -- the finding is that it escapes
        pytest.fail(f'escaped the entry point: {type(exc).__name__}: {exc}')
    for text in texts:
        assert INTERIM in text
        assert SECRET not in text


class StrRaises(Exception):
    def __str__(self):
        raise RuntimeError(f'C:\\{USERS}\\fixturesecret')

    def __repr__(self):
        raise RuntimeError(f'C:\\{USERS}\\fixturesecret')


@pytest.mark.parametrize('entry', ENTRY)
def test_exception_whose_str_raises_keeps_code(entry, tmp_path, monkeypatch):
    class Raising(confine.Plan):
        def __getattr__(self, name):
            if name == 'non_path_reason':
                raise StrRaises()
            raise AttributeError(name)
    for text in copies(entry, tmp_path, monkeypatch, lambda c: Raising(None, 'backend prose withheld', c)):
        assert INTERIM in text and SECRET not in text


# --- (c) stop signals leave no temp folder or registered run folder behind ---------------------------------------------

@pytest.mark.parametrize('entry', ['run', 'run_certificate', 'checker', 'check_proof'])
@pytest.mark.parametrize('signal', [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_stop_signal_leaves_nothing_behind(entry, signal, tmp_path, monkeypatch):
    stop = signal('stop')

    class Stopping(confine.Plan):
        @property
        def non_path_reason(self):
            raise stop
    before = set(os.listdir(tempfile.gettempdir()))
    with pytest.raises(signal) as raised:
        copies(entry, tmp_path, monkeypatch, lambda c: Stopping(None, 'backend prose withheld', c))
    assert raised.value is stop
    left = [n for n in set(os.listdir(tempfile.gettempdir())) - before if n.startswith('g6')]
    assert left == []
    assert not confine._MADE


# --- (a) run time on very long reasons --------------------------------------------------------------------------------

def test_long_reason_masks_in_bounded_time(tmp_path, monkeypatch):
    reason = ('"\'`x C:\\a b\\' * 200_000) + f'C:\\{USERS}\\fixturesecret\\.elan'
    started = time.perf_counter()
    texts = copies('run', tmp_path, monkeypatch, reason_plan(reason))
    assert time.perf_counter() - started < 30
    secret_free(texts)
