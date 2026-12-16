"""Adversarial review 2 of certk-p1-fu3 (f0849782..63e69219); load only through run_review.py.

Focus: the withhold rule after exact masking, mask/withhold/escape/cap order, the new additive code, every copy of a
present Plan.non_path_reason (refusal, check_proof, checker, search), stop signals and raising reason objects.
Each test swaps confine.plan for a no-backend Plan under G6_REQUIRE_ISOLATION=1, so every run is refused before Lean
starts. The checker's `lean --version` call is answered by a patched runner._execute; no program is ever started.
Rooted fixture inputs are assembled at run time from {D} (a drive), {U} and {H} (the user-root folder names), so this
file holds no literal rooted user path.
"""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("CERTK_REVIEW_SNAPSHOT"):
    _review_pytest.skip("review-time test: needs CERTK_REVIEW_SNAPSHOT", allow_module_level=True)

from dataclasses import dataclass
from pathlib import Path
import json
import os
import re
import tempfile
import time

import pytest

SNAPSHOT = Path(os.environ['CERTK_REVIEW_SNAPSHOT'])
from g6.completion_certificate import checker, generator, trusted  # noqa: E402
from g6.core import confine  # noqa: E402
from g6.lean import proof, runner, search  # noqa: E402
from g6.lean.envelope import Refusal  # noqa: E402
from tests.completion_certificate.test_checker_fu_repair3 import NONCE, document, mini  # noqa: E402

assert Path(checker.__file__).resolve().is_relative_to(SNAPSHOT)
CODE = 'G6_E_ISOLATION_UNAVAILABLE'
WITHHELD = 'G6_E_DIAGNOSTIC_PATH_WITHHELD'
INTERIM = 'the isolation backend is unavailable; run `g6 doctor` to see why'
STATEMENT = 'Lean was not run'
ENTRY = ['checker', 'run', 'run_certificate', 'check_proof', 'search']
SECRET = 'fixturesecret'
D, U, H = 'X' + ':', 'Us' + 'ers', 'ho' + 'me'


def form(text):
    return text.replace('{D}', D).replace('{U}', U).replace('{H}', H)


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
    if entry == 'search':
        result = search.prove('True', tactics=search.CORE_TACTICS[:1], budget=1).model_dump()
        assert result['candidates'] and all(c['code'] == CODE for c in result['candidates']), result['candidates']
        return [c['reason'] for c in result['candidates']]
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


def body(text):
    return text[len(CODE) + 2:] if text.startswith(CODE + ': ') else text


def cap_for(entry):
    return 300 if entry == 'search' else 400


def statement_kept(texts):
    for text in texts:
        assert f'[{CODE}]' in text and STATEMENT in text, text


def secret_free(texts):
    for text in texts:
        assert SECRET not in text.lower(), text


# --- (a) claim 1: an absolute path is masked only up to its first space or token delimiter --------------------------
# Exact masking stops at a space in the LAST component or at any of ' ( ) [ ] { } , ; = < > ` " inside a component,
# and the continuation check looks only for a following whitespace word with a separator. The rest is shown.

PARTIAL = {
    'final-space-backslash': r'cannot read {D}\{U}\Fixture fixturesecret',
    'final-space-forward': 'cannot read {D}/{U}/Fixture fixturesecret',
    'final-space-unc': r'cannot read \\host\share\Fixture fixturesecret',
    'final-space-verbatim': r'cannot read \\?\{D}\{U}\Fixture fixturesecret',
    'final-space-posix-root': 'cannot read /srv/data/Fixture fixturesecret',
    'final-ideographic-space': 'cannot read {D}/{U}/Fixture\u3000fixturesecret',
    'final-nel-posix-root': 'cannot read /srv/data/Fixture\x85fixturesecret',
    'two-spaces-forward': 'cannot read {D}/{U}/Mary Ann fixturesecret/.elan',
    'apostrophe-backslash': r"cannot read {D}\{U}\O'fixturesecret\.elan",
    'apostrophe-forward': "cannot read {D}/{U}/O'fixturesecret/.elan",
    'parenthesis': r'cannot read {D}\{U}\Fixture(fixturesecret)\.elan',
    'comma': r'cannot read {D}\{U}\Fixture,fixturesecret\.elan',
    'semicolon': r'cannot read {D}\{U}\Fixture;fixturesecret\.elan',
    'equals': r'cannot read {D}\{U}\Fixture=fixturesecret\.elan',
    'bracket': r'cannot read {D}\{U}\Fixture[fixturesecret]\.elan',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(PARTIAL.values()), ids=list(PARTIAL))
def test_absolute_path_is_never_partially_masked(entry, reason, tmp_path, monkeypatch):
    texts = copies(entry, tmp_path, monkeypatch, reason_plan(form(reason)))
    statement_kept(texts)
    secret_free(texts)


# --- (a) claim 1: a root of two separators is left unmasked for the residual pass, which never matches it -----------
# `absolute()` accepts //host/share (UNC with forward slashes), /\host\share and //srv/... (POSIX), so a following
# component with a separator makes `mask` return the token unchanged; _ROOTED_PATH's lookbehind excludes a separator
# before a separator and `[^\s/\\]+` needs a non-separator first, so neither slash of the leading pair can start a match.

DOUBLE = {
    'unc-forward-spaced': 'cannot read //fixturehost/share/Fixture fixturesecret/bin',
    'unc-mixed-spaced': r'cannot read /\fixturehost\share\Fixture fixturesecret\bin',
    'posix-double-slash-spaced': 'cannot read //fixturehost/data/Fixture fixturesecret/bin',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(DOUBLE.values()), ids=list(DOUBLE))
def test_double_separator_root_is_masked_or_withheld(entry, reason, tmp_path, monkeypatch):
    texts = copies(entry, tmp_path, monkeypatch, reason_plan(reason))
    statement_kept(texts)
    for text in texts:
        assert 'fixturehost' not in text.lower(), text
    secret_free(texts)


@pytest.mark.parametrize('entry', ['run', 'checker'])
def test_unc_host_and_share_are_never_shown(entry, tmp_path, monkeypatch):
    # f0849782 masked //fixturehost/share/Fixture to <path> here; only the words after the space were shown.
    texts = copies(entry, tmp_path, monkeypatch, reason_plan(DOUBLE['unc-forward-spaced']))
    for text in texts:
        assert 'fixturehost' not in text.lower() and '/share/' not in text, text


# --- (a) claim 1: rooted forms the residual check does not see (limit-eligible) ---------------------------------------

UNSEEN = {
    'dollar-home': 'cannot read $HOME/fixturesecret/.elan',
    'percent-var-one-component': r'cannot read %LOCALAPPDATA%\fixturesecret',
    'dotdot-to-root-posix': 'cannot read ../../../../../../../srv/fixturesecret/bin',
    'dotdot-to-root-windows': r'cannot read ..\..\..\..\..\..\data\fixturesecret\bin',
    'cjk-glued-posix-root': '\u30d5\u30a9\u30eb\u30c0/srv/fixturesecret/bin \u3092\u8aad\u3081\u307e\u305b\u3093',
    'cjk-glued-root-relative': '\u30d5\u30a9\u30eb\u30c0\\data\\fixturesecret\\bin',
    'filler-glued-posix-root': 'cannot read \u3164/srv/fixturesecret/bin',
    'fullwidth-solidus-user-root': 'cannot read \uff0f{H}\uff0ffixturesecret',
}


@pytest.mark.parametrize('entry', ['run', 'checker'])
@pytest.mark.parametrize('reason', list(UNSEEN.values()), ids=list(UNSEEN))
def test_rooted_form_is_masked_or_withheld(entry, reason, tmp_path, monkeypatch):
    texts = copies(entry, tmp_path, monkeypatch, reason_plan(form(reason)))
    statement_kept(texts)
    secret_free(texts)


# --- (a) controls: forms the repair claims (expected to pass) ---------------------------------------------------------

CONTROL = {
    'appdata-var': r'cannot read %APPDATA%\fixturesecret\.elan',
    'homepath-var': r'cannot read %HOMEPATH%\fixturesecret',
    'braced-home-var': 'cannot read ${HOME}/fixturesecret/.elan',
    'file-uri-single-slash': 'cannot read file' + ':/srv/fixturesecret/bin',
    'file-uri-upper': 'cannot read FILE' + ':///{D}/{U}/fixturesecret',
    'dotdot-user-root': r'cannot read ..\..\..\{U}\fixturesecret',
    'device-namespace': r'cannot read \Device\HarddiskVolume3\data\fixturesecret\bin',
    'zero-width-glued': 'cannot read \u200b/srv/fixturesecret/bin',
    'rtl-override-inside': 'cannot read {D}\\{U}\\\u202efixturesecret\\.elan',
    'control-split-backslash': 'cannot read {D}\\{U}\\fixture\x1csecret\\fixturesecret\\.elan',
    'line-separator-split': 'cannot read /srv/fixture\u2028secret/fixturesecret/x',
    'escaped-solidus-text': 'cannot read \\u002fsrv\\u002ffixturesecret\\u002fbin',
    'double-quoted-spaced': 'cannot read "{D}\\{U}\\Fixture fixturesecret"',
    'short-name-tilde': r'cannot read FIXTUR~1\fixturesecret',
}


@pytest.mark.parametrize('entry', ['run', 'checker', 'search'])
@pytest.mark.parametrize('reason', list(CONTROL.values()), ids=list(CONTROL))
def test_claimed_forms_are_masked_or_withheld(entry, reason, tmp_path, monkeypatch):
    texts = copies(entry, tmp_path, monkeypatch, reason_plan(form(reason)))
    statement_kept(texts)
    secret_free(texts)


@pytest.mark.parametrize('word,withheld', [
    ('/{H}', True), ('/{U}', True), ('/HOME', True), ('/users.', True), ('\\\\server', True), ('{D}x', True),
    ('/single', False), ('/root', False), ('/tmp', False), ('/etc', False), ('/var', False), ('/private', False),
    ('{D}', False), ('a/b', False), ('def/theorem', False)])
def test_single_segment_words(word, withheld, tmp_path, monkeypatch):
    word = form(word)
    for text in copies('run', tmp_path, monkeypatch, reason_plan(f'only {word} remains')):
        statement_kept([text])
        if withheld:
            assert WITHHELD in text and 'only' not in body(text).split(STATEMENT, 1)[1], text
        else:
            assert json.dumps(f'only {word} remains')[1:-1] in text and WITHHELD not in text, text


# --- (b) order: mask, withhold, escape, cap; each cap measured after escaping ----------------------------------------

PARTIAL_ESCAPE = re.compile(r'(?<!\\)(\\\\)*\\(u[0-9a-fA-F]{0,3})?$')


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', [
    '\u05d0\u202e\U0001f600\ud800"\\' * 300,
    'x' * 280 + '\\' * 200,
    '"' * 50 + '/srv/a/b ' + '\x01' * 200,
    '\U0001f600' * 30 + ' {D}\\{U}\\fixturesecret ' + '\u3000' * 100,
], ids=['mixed', 'backslash-run', 'quotes-then-controls', 'emoji-then-path'])
def test_every_copy_is_capped_after_escaping(entry, reason, tmp_path, monkeypatch):
    for text in copies(entry, tmp_path, monkeypatch, reason_plan(form(reason))):
        assert f'[{CODE}]' in text and STATEMENT in text, text
        part = body(text)
        assert len(part) <= cap_for(entry) and part.isascii(), (len(part), part[-40:])
        assert not PARTIAL_ESCAPE.search(part), part[-20:]
        json.loads('"' + part + '"')
        assert SECRET not in part


@pytest.mark.parametrize('entry', ENTRY)
def test_withheld_field_keeps_code_statement_and_guidance(entry, tmp_path, monkeypatch):
    reason = form('private-sentinel {D}\\{U}\\fixturesecret\\bin private-tail ~fixturesecret ') + '\u00e9' * 300
    for text in copies(entry, tmp_path, monkeypatch, reason_plan(reason)):
        assert f'[{CODE}]' in text and STATEMENT in text and WITHHELD in text and 'g6 doctor' in text, text
        assert 'private-sentinel' not in text and 'private-tail' not in text and SECRET not in text


# --- claim 2: G6_E lines are never stripped by position parsing, at any caller ----------------------------------------

@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', [
    'probe x:1:2:y:3:4: tail', 'a:1:2: b\nc:3:4: d', '[G6_E_SYNTHETIC] x:1:2: tail', 'G6_E_X:1:2: tail',
    '\n:1:2: lead', 'Lean was not run:1:2: x',
], ids=['two-positions', 'two-lines', 'coded-prefix', 'code-as-file', 'newline-led', 'statement-as-file'])
def test_isolation_statement_survives_position_parsing(entry, reason, tmp_path, monkeypatch):
    texts = copies(entry, tmp_path, monkeypatch, reason_plan(reason))
    statement_kept(texts)


@pytest.mark.parametrize('reason', ['probe x:1:2: y', '', None])
def test_legacy_isolation_refusal_keeps_the_statement_in_the_checker(reason):
    detail = trusted.runner_detail(Refusal(CODE, reason) if reason is not None else Refusal(CODE, 'x'))
    assert f'[{CODE}]' in detail and STATEMENT in detail and INTERIM in detail, detail


# --- claim 4: reason objects whose evaluation raises: code kept, interim shown, no exception text -------------------

class GetitemRaises(str):
    def __getitem__(self, index):
        raise ValueError('probe failed at fixturesecret')


class IterRaises(str):
    def __iter__(self):
        raise ValueError('probe failed at fixturesecret')


class StrRaises(str):
    def __str__(self):
        raise ValueError('probe failed at fixturesecret')

    def __repr__(self):
        raise ValueError('probe failed at fixturesecret')


class LooksLikeStr:
    """isinstance(x, str) is True through __class__, but nothing str does works."""
    __class__ = str

    def __bool__(self):
        return True


class RecursionReason(str):
    def __bool__(self):
        raise RecursionError('probe failed at fixturesecret')


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('kind', [GetitemRaises, IterRaises, StrRaises, RecursionReason],
                         ids=['__getitem__', '__iter__', '__str__', 'RecursionError'])
def test_raising_reason_keeps_code_and_interim(entry, kind, tmp_path, monkeypatch):
    try:
        texts = copies(entry, tmp_path, monkeypatch, reason_plan(kind('backend off')))
    except Exception as exc:  # noqa: BLE001 -- the finding is that it escapes
        pytest.fail(f'escaped the entry point: {type(exc).__name__}')
    statement_kept(texts)
    for text in texts:
        assert SECRET not in text and 'probe failed' not in text, text


@pytest.mark.parametrize('entry', ENTRY)
def test_object_that_only_claims_to_be_a_string(entry, tmp_path, monkeypatch):
    texts = copies(entry, tmp_path, monkeypatch, reason_plan(LooksLikeStr()))
    statement_kept(texts)
    for text in texts:
        assert INTERIM in text and 'LooksLikeStr' not in text and 'object' not in text, text


# --- claim 6: stop signals raised while the reason is masked propagate unchanged and leave nothing -------------------

@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('signal', [KeyboardInterrupt, SystemExit, GeneratorExit, BaseException])
def test_stop_signal_during_masking_propagates(entry, signal, tmp_path, monkeypatch):
    stop = signal('stop')

    class Stopping(str):
        def __getitem__(self, index):
            raise stop
    before = set(os.listdir(tempfile.gettempdir()))
    with pytest.raises(signal) as raised:
        copies(entry, tmp_path, monkeypatch, reason_plan(Stopping('backend off')))
    assert raised.value is stop
    assert [n for n in set(os.listdir(tempfile.gettempdir())) - before if n.startswith('g6')] == []
    assert not confine._MADE


# --- claim 5: the additive code is registered consistently and never replaces the primary code -----------------------

def test_withheld_code_registration_is_consistent():
    from g6 import completion_certificate, lean
    from g6.core import refusals, selector
    from g6.skills import corpus

    assert completion_certificate.__g6_refusals__.get(WITHHELD) == 'none'
    assert WITHHELD not in lean.__g6_refusals__
    owners = sorted(name for name, codes in refusals.component_declarations().items() if WITHHELD in codes)
    assert owners == ['completion_certificate'], owners
    package = refusals.package_declarations()['completion_certificate'][WITHHELD]
    cached = corpus.load()['refusals']['completion_certificate'][WITHHELD]
    assert cached == [package.fix_by, package.words, package.setup]
    assert WITHHELD not in refusals.LAYERS
    remedy = selector.remedy_for(WITHHELD)
    assert remedy['call'] is None and remedy['fix_by'] == 'none'
    words = json.dumps(remedy)
    assert not re.search(r'[A-Za-z]:[\\/]|/(?:users|home)\b|\\\\|~', words, re.IGNORECASE), words
    doc = (SNAPSHOT / 'docs' / 'design' / 'completion_certificate_format.md').read_text(encoding='utf-8')
    assert doc.count(WITHHELD) >= 2
    assert trusted.WITHHELD_FIELD.startswith(f'[{WITHHELD}]')


@pytest.mark.parametrize('entry', ['checker', 'check_proof', 'run'])
def test_withheld_never_replaces_the_primary_code(entry, tmp_path, monkeypatch):
    lean = setup(tmp_path, monkeypatch, reason_plan(form('cannot read {D}\\{U}\\x y\\z ~a')))
    if entry == 'checker':
        spec = mini()
        raw = generator.generate(spec, NONCE)
        result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=lean)
        assert result['reason_code'] == CODE and WITHHELD in result['detail'] and result.get('verdict') != 'accepted'
    elif entry == 'check_proof':
        result = proof.check_proof('theorem t : True := by trivial\n', 't').model_dump()
        assert result['code'] == CODE and result['warning_card']['code'] == CODE and WITHHELD in result['reason']
    else:
        with pytest.raises(Refusal) as caught:
            runner.run(lean, ['--json', 'Proof.lean'], file_text='x', seconds=1, memory_mb=256, cap=1024, record={})
        assert caught.value.code == CODE and WITHHELD in caught.value.reason


# --- (a) run time: pathological reasons at the raw cap ----------------------------------------------------------------

@pytest.mark.parametrize('reason', [
    "'" + ('a' * 10 + ' ') * 6000,
    ('%HOME' + 'a' * 50 + '\n') * 1100,
    ('/' + 'a' * 30 + ' ') * 2000,
    '{D}\\ ' * 16000,
    'x:1:' * 16000,
    '"\'`' * 22000,
    ('{D}/' + 'a' * 8 + ' ') * 5000,
], ids=['open-quote', 'home-var', 'slash-words', 'drive-runs', 'position-like', 'quote-mix', 'drive-forward'])
def test_pathological_reason_is_bounded(reason, tmp_path, monkeypatch):
    started = time.perf_counter()
    texts = copies('checker', tmp_path, monkeypatch, reason_plan(form(reason)))
    assert time.perf_counter() - started < 20
    statement_kept(texts)
