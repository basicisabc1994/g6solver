"""Adversarial review 3 of certk-p1-fu3 (87beba2d..02848f98); load only through run_review.py.

Focus: fu3 repair 3's mask-to-end-of-field scanner (trusted._mask_paths), its 8.3 short-name rule, the withhold
replacement that now carries the field's G6 codes, and every public copy of a present Plan.non_path_reason
(checker, runner.run, runner.run_certificate, check_proof's three fields, every search candidate).
Each test swaps confine.plan for a no-backend Plan under G6_REQUIRE_ISOLATION=1, so every run is refused before Lean
starts. The checker's `lean --version` call is answered by a patched runner._execute; no program is ever started.
Rooted fixture inputs are assembled at run time from {D} (a drive), {U}/{H} (user-root folder names) and {B} (a
backslash), so this file holds no literal rooted user path.
"""

import os as _review_os
import pytest as _review_pytest

if not _review_os.environ.get("CERTK_REVIEW_SNAPSHOT"):
    _review_pytest.skip("review-time test: needs CERTK_REVIEW_SNAPSHOT", allow_module_level=True)

from dataclasses import dataclass
from pathlib import Path
import inspect
import json
import os
import re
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
STATEMENT = 'Lean was not run'
GUIDANCE = 'run `g6 doctor` to see why'
ENTRY = ['checker', 'run', 'run_certificate', 'check_proof', 'search']
SECRET = 'fixturesecret'
D, U, H, B = 'X' + ':', 'Us' + 'ers', 'ho' + 'me', chr(92)


def form(text):
    return text.replace('{D}', D).replace('{U}', U).replace('{H}', H).replace('{B}', B)


@dataclass(frozen=True)
class ReasonPlan(confine.Plan):
    non_path_reason: object = None


def setup(tmp_path, monkeypatch, reason):
    monkeypatch.delenv('G6_ALLOW_UNCONFINED', raising=False)
    monkeypatch.setenv('G6_REQUIRE_ISOLATION', '1')
    monkeypatch.setattr(confine, 'plan', lambda c, python=None: ReasonPlan(None, 'backend prose withheld', c, None,
                                                                          reason))
    program = tmp_path / 'lean.cmd'
    program.write_bytes(b'never run')
    monkeypatch.setenv('G6_LEAN', str(program))

    def version_only(argv, *args, **kwargs):
        assert argv[-1] == '--version', 'a refused plan must not execute source'
        return 0, 'Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 0, Release)'

    monkeypatch.setattr(runner, '_execute', version_only)
    return str(program)


def replies(entry, tmp_path, monkeypatch, reason):
    """(texts a caller reads, the whole serialised reply, primary codes) at one entry point."""
    lean = setup(tmp_path, monkeypatch, reason)
    if entry == 'checker':
        spec = mini()
        raw = generator.generate(spec, NONCE)
        result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=lean)
        assert result.get('verdict') != 'accepted'
        return [result['detail']], json.dumps(result, default=str), [result['reason_code']]
    if entry == 'check_proof':
        result = proof.check_proof('theorem t : True := by trivial\n', 't').model_dump(mode='json')
        texts = [result['reason'], result['warning_card']['message'], result['evidence'][0]['reason']]
        return texts, json.dumps(result), [result['code'], result['warning_card']['code']]
    if entry == 'search':
        result = search.prove('True', tactics=search.CORE_TACTICS[:1], budget=1).model_dump(mode='json')
        assert result['candidates']
        return ([c['reason'] for c in result['candidates']], json.dumps(result),
                [c['code'] for c in result['candidates']])
    with pytest.raises(Refusal) as caught:
        if entry == 'run':
            runner.run(lean, ['--json', 'Proof.lean'], file_text='example : True := by trivial\n', seconds=1,
                       memory_mb=256, cap=1024, record={})
        else:
            runner.run_certificate(lean, 'example : True := by trivial\n', '{}')
    refusal = caught.value
    public = {'code': refusal.code, 'reason': refusal.reason, 'str': str(refusal), 'keep': refusal.keep}
    return [refusal.reason, str(refusal)], json.dumps(public, default=str), [refusal.code]


def texts_of(entry, tmp_path, monkeypatch, reason):
    texts, _, codes = replies(entry, tmp_path, monkeypatch, reason)
    assert codes and all(code == CODE for code in codes), codes
    return texts


def body(text):
    return text[len(CODE) + 2:] if text.startswith(CODE + ': ') else text


def statement_kept(texts):
    for text in texts:
        assert f'[{CODE}]' in text and STATEMENT in text, text


# --- F1: a same-kind quote INSIDE a path component is taken as the field's closing mate -----------------------------
# trusted.py:72 ends an active path span at ANY later character equal to the open quote. The opener rule (line 86-87)
# refuses an apostrophe glued to a letter, but the closer has no such rule, so O'Brien inside a quoted path, or an
# unbalanced earlier opener ('90s) before an unquoted path, ends the span inside a component and the rest is shown.

QUOTE_MATE = {
    'quoted-apostrophe-backslash': "error: '{D}{B}{U}{B}O'fixturesecret{B}Proof.lean' not found",
    'quoted-apostrophe-forward': "error: '{D}/{U}/O'fixturesecret/Proof.lean' not found",
    'quoted-apostrophe-posix': "error: '/srv/data/O'fixturesecret/bin' not found",
    'quoted-apostrophe-unc': "error: '{B}{B}fixturehost{B}share{B}O'fixturesecret{B}bin' not found",
    'stray-opener-then-unquoted': "since '90s: cannot read {D}{B}data{B}Fixture O'fixturesecret{B}bin",
    'fullwidth-apostrophe-nfkc': "error: '{D}{B}{U}{B}O＇fixturesecret{B}bin' not found",
    'backtick-in-component': "opened `{D}{B}data{B}Fix`fixturesecret{B}bin` here",
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(QUOTE_MATE.values()), ids=list(QUOTE_MATE))
def test_quote_inside_a_component_does_not_end_the_field(entry, reason, tmp_path, monkeypatch):
    texts = texts_of(entry, tmp_path, monkeypatch, form(reason))
    statement_kept(texts)
    for text in texts:
        assert SECRET not in text.lower(), text


# --- F2: a rooted path whose FIRST component holds a space is never recognised as rooted -----------------------------
# _PATH_FIELD_EVENT's single-separator root (trusted.py:37) needs [^\s/\\]+ then a separator, so `/First Last/...` and
# root-relative `\Documents and Settings\<user>` start no span; the residual _ROOTED_PATH (trusted.py:31-34) has no
# single-separator form except /users and /home, so the whole path is shown.

FIRST_SPACE = {
    'posix-first-component-space': 'cannot read /Fixture fixturesecret/bin',
    'posix-first-component-space-deep': 'cannot read /Shared Files/fixturesecret/.elan/bin',
    'root-relative-documents-and-settings': 'cannot read {B}Documents and Settings{B}fixturesecret{B}Application Data',
    'root-relative-program-files': 'cannot read {B}Program Files{B}fixturesecret{B}bin',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(FIRST_SPACE.values()), ids=list(FIRST_SPACE))
def test_rooted_path_with_a_spaced_first_component_is_hidden(entry, reason, tmp_path, monkeypatch):
    texts = texts_of(entry, tmp_path, monkeypatch, form(reason))
    statement_kept(texts)
    for text in texts:
        assert SECRET not in text.lower(), text


# --- F3: the withheld field now carries every G6 code of the field BEFORE the guidance, so the cap cuts the guidance -
# trusted.py:100 returns WITHHELD_FIELD + one " [code]" per G6_E_ match in the field (duplicates and any length kept);
# runner.py:66-67 appends the guidance after it and runner.py:70 / search.py:237 / format_detail cap the whole text.
# 87beba2d returned WITHHELD_FIELD alone, so the guidance always fit.

CODED = {
    'twelve-codes': 'cannot read {D}{B}data{B}Fixture fixturesecret ~x '
                    + ' '.join(f'[G6_E_SYNTHETIC_{i:02d}]' for i in range(12)),
    'one-long-code': 'cannot read {D}{B}data{B}Fixture fixturesecret ~x [G6_E_' + 'A' * 260 + ']',
    'repeated-primary-code': 'cannot read {D}{B}data{B}Fixture fixturesecret ~x ' + ' '.join([f'[{CODE}]'] * 9),
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(CODED.values()), ids=list(CODED))
def test_withheld_field_keeps_the_guidance_under_every_cap(entry, reason, tmp_path, monkeypatch):
    texts = texts_of(entry, tmp_path, monkeypatch, form(reason))
    for text in texts:
        assert f'[{CODE}]' in text and STATEMENT in text and WITHHELD in text, text
        assert SECRET not in text.lower() and 'Fixture' not in text
        assert 'g6 doctor' in text, text[-120:]


# --- L1 (limit-eligible): a G6_E_-shaped path component is lifted out of the masked span as a "code" ----------------
# trusted.py:62 appends _G6_CODE.findall(field) after <path>; the regex is unanchored, so path text matching
# G6_E_[A-Z0-9_]+ is shown. 87beba2d masked the token to <path> with no codes.

@pytest.mark.parametrize('entry', ['run', 'checker', 'search'])
@pytest.mark.parametrize('reason', [
    'cannot read {D}{B}data{B}G6_E_FIXTURESECRET{B}bin',
    'cannot read {D}{B}data{B}Fixture G6_E_FIXTURESECRET{B}bin ~x',
    'cannot read /srv/data/PROJECTG6_E_FIXTURESECRET/bin',
], ids=['masked', 'withheld', 'glued'])
def test_path_component_is_not_lifted_as_a_code(entry, reason, tmp_path, monkeypatch):
    for text in texts_of(entry, tmp_path, monkeypatch, form(reason)):
        assert SECRET.upper() not in text, text


# --- F4 / (b): 8.3 short names whose stem holds a legal non-word character, or a zero-width glue ---------------------
# The 8.3 rule (trusted.py:38, `(?<![\w.~\-])[\w.-]+~`) needs the whole stem to be word characters. A stem with ( & ' !
# (legal in short names: "Smith (John)" -> SMITH(~1) matches only from the last word run, or not at all, so the home
# rule (`(?<![\w./\\-])~`) starts the span AT the tilde and the stem before it is shown. 87beba2d withheld any ~.

SHORT_STEM = {
    'parenthesis': 'cannot read FIXSE(~1{B}fixturesecret tail',
    'ampersand': 'cannot read FIX&SE~1{B}fixturesecret tail',
    'apostrophe': "cannot read FIX'SE~1{B}fixturesecret tail",
    'exclamation': 'cannot read FIX!SE~1/fixturesecret tail',
    'zero-width': 'cannot read FIXSEC​~1{B}fixturesecret tail',
    'soft-hyphen': 'cannot read FIXSEC­~1{B}fixturesecret tail',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(SHORT_STEM.values()), ids=list(SHORT_STEM))
def test_short_name_stem_is_never_shown(entry, reason, tmp_path, monkeypatch):
    texts = texts_of(entry, tmp_path, monkeypatch, form(reason))
    statement_kept(texts)
    for text in texts:
        assert SECRET not in text.lower(), text
        assert 'FIX' not in text, text


# --- (b) controls: 8.3 forms the repair claims ----------------------------------------------------------------------

SHORT_OK = {
    'plain-backslash': 'cannot read FIXTUR~1{B}fixturesecret tail',
    'plain-forward': 'cannot read FIXTUR~1/fixturesecret tail',
    'double-backslash-escape': 'cannot read FIXTUR~1{B}{B}fixturesecret tail',
    'extension': 'cannot read FIXTUR~1.DIR{B}fixturesecret tail',
    'hyphen-dot-stem': 'cannot read FIX-T.R~1{B}fixturesecret tail',
    'fullwidth-tilde-and-solidus': 'cannot read FIXTUR～1＼fixturesecret tail',
    'double-quoted': 'cannot read "FIXTUR~1{B}fixturesecret tail" after',
    'single-quoted': "cannot read 'FIXTUR~1{B}fixturesecret tail' after",
    'backtick-quoted': 'cannot read `FIXTUR~1{B}fixturesecret tail` after',
    'inside-drive-path': 'cannot read {D}{B}{U}{B}FIXTUR~1{B}fixturesecret tail',
    'after-paren': 'cannot read (FIXTUR~1{B}fixturesecret) tail',
    'zero-width-after-tilde': 'cannot read FIXTUR~1​{B}fixturesecret tail',
    'token-start-tilde-zero-width': 'cannot read ~​fixturesecret/x tail',
    'nfkc-tilde-home': 'cannot read ～fixturesecret{B}x tail',
}


@pytest.mark.parametrize('entry', ['run', 'checker', 'search'])
@pytest.mark.parametrize('reason', list(SHORT_OK.values()), ids=list(SHORT_OK))
def test_claimed_short_name_forms_hide_the_stem_and_tail(entry, reason, tmp_path, monkeypatch):
    texts = texts_of(entry, tmp_path, monkeypatch, form(reason))
    statement_kept(texts)
    for text in texts:
        assert SECRET not in text.lower() and 'FIXTUR' not in text and 'FIX-T' not in text, text
        assert 'cannot read' in text or WITHHELD in text, text


@pytest.mark.parametrize('word', ['FIXTUR~1', 'a~b', 'a~b c/d', 'x~', 'FIXTUR~1.DIR', 'v1.0~rc1'])
def test_tilde_word_without_a_separator_is_kept_and_nothing_else_leaks(word, tmp_path, monkeypatch):
    # Answer to (b): words with ~ but no following separator stay as written (the ruled behaviour).
    for text in texts_of('run', tmp_path, monkeypatch, f'before {word} after'):
        assert json.dumps(f'before {word} after')[1:-1] in text and WITHHELD not in text, text


# --- (a) repair 3's own changed tests: home after an exact root is WITHHELD; nothing of the path leaks anywhere ------

HOME_AFTER = {
    'own-test-form': 'cannot read {D}{B}data{B}Fixture fixturesecret ~fixturesecret',
    'home-slash': 'cannot read {D}{B}data{B}Fixture fixturesecret ~/fixturesecret/x',
    'home-backslash': 'cannot read {D}{B}data{B}Fixture fixturesecret ~{B}fixturesecret{B}x',
    'bare-home': 'cannot read {D}{B}data{B}Fixture fixturesecret ~',
    'home-in-middle': 'cannot read {D}{B}data{B}Fixture ~fixturesecret{B}bin tail-secret',
    'unc-then-home': 'cannot read {B}{B}fixturehost{B}share{B}Fixture fixturesecret ~fixturesecret',
    'posix-then-home': 'cannot read /srv/data/Fixture fixturesecret ~fixturesecret',
    'quoted-then-home': "cannot read '{D}{B}data{B}Fixture fixturesecret ~fixturesecret' tail-secret",
    'nfkc-home': 'cannot read {D}{B}data{B}Fixture fixturesecret ～fixturesecret',
    'home-then-coded': 'cannot read {D}{B}data{B}Fixture fixturesecret ~fixturesecret [G6_E_SYNTHETIC]',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(HOME_AFTER.values()), ids=list(HOME_AFTER))
def test_home_after_exact_root_leaks_nothing_in_the_whole_reply(entry, reason, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, form(reason))
    assert codes and all(code == CODE for code in codes), codes
    for leaked in (SECRET, 'Fixture', 'fixturehost', 'tail-secret', D + B, D + B + B, 'data' + B, '/srv/'):
        assert leaked not in whole, (leaked, [t[-160:] for t in texts])
    for text in texts:
        assert text.find(f'[{CODE}]') < text.find(WITHHELD), text
        assert STATEMENT in text and GUIDANCE in text and 'cannot read' not in text, text


# --- (c) withholding never replaces the primary code, the statement or the guidance, at every surface ---------------

@pytest.mark.parametrize('entry', ENTRY)
def test_withheld_reply_keeps_primary_code_first_class(entry, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, form('cannot read {D}{B}{U}{B}x y{B}z ~a'))
    assert codes and all(code == CODE for code in codes), codes
    assert WITHHELD not in codes
    for text in texts:
        assert text.find(f'[{CODE}]') < text.find(WITHHELD), text
        assert STATEMENT in text and GUIDANCE in text, text
    if entry == 'check_proof':
        result = json.loads(whole)
        assert result['warning_card']['code'] == CODE and result['code'] == CODE
        assert result['evidence'][0].get('code', CODE) == CODE


def test_doctor_never_reads_or_withholds_the_reason():
    from g6.cli import doctor
    source = inspect.getsource(doctor)
    for name in ('non_path_reason', 'isolation_reason', '_mask_paths', 'WITHHELD_FIELD', 'PATH_WITHHELD'):
        assert name not in source, name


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
    remedy = selector.remedy_for(WITHHELD)
    assert remedy['call'] is None and remedy['fix_by'] == 'none'
    assert not re.search(r'[A-Za-z]:[\\/]|/(?:users|home)\b|\\\\|~', json.dumps(remedy), re.IGNORECASE)
    doc = (SNAPSHOT / 'docs' / 'design' / 'completion_certificate_format.md').read_text(encoding='utf-8')
    assert doc.count(WITHHELD) >= 2
    assert trusted.WITHHELD_FIELD.startswith(f'[{WITHHELD}]')


# --- order of operations: NFKC, mask, withhold, escape, cap -----------------------------------------------------------

PARTIAL_ESCAPE = re.compile(r'(?<!\\)(\\\\)*\\(u[0-9a-fA-F]{0,3})?$')


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', [
    'ﷺ' * 40 + ' {D}{B}data{B}Fixture fixturesecret',
    '㎒' * 200 + ' /srv/data/fixturesecret/x',
    '"' + '\U0001f600' * 50 + ' {D}{B}{U}{B}Fixture fixturesecret" ' + '\x01' * 300,
    '{D}{B}data{B}Fixture fixturesecret ~x ' + 'é' * 400,
    'pre ' + '\\' * 150 + ' {D}{B}data{B}fixturesecret',
], ids=['nfkc-expanding-ligature', 'nfkc-expanding-squared', 'emoji-quoted', 'withheld-then-accents',
        'backslash-run'])
def test_every_copy_is_capped_whole_and_path_free(entry, reason, tmp_path, monkeypatch):
    for text in texts_of(entry, tmp_path, monkeypatch, form(reason)):
        assert f'[{CODE}]' in text and STATEMENT in text, text
        part = body(text)
        assert len(part) <= (300 if entry == 'search' else 400) and part.isascii(), (len(part), part[-40:])
        assert not PARTIAL_ESCAPE.search(part), part[-20:]
        json.loads('"' + part + '"')
        assert SECRET not in part and 'Fixture' not in part


@pytest.mark.parametrize('reason', [
    'ﷺ' * 65_536 + ' {D}{B}a b',
    ('(/' + 'a' * 8) * 7000,
    ('a~' * 30_000) + '{B}x',
    ('{D}{B}' + "'" * 3) * 9000,
    ('"' + '／' + 'x ') * 15_000,
], ids=['nfkc-18x', 'paren-roots', 'tilde-run', 'drive-quote-runs', 'fullwidth-solidus-runs'])
def test_pathological_reason_is_bounded(reason, tmp_path, monkeypatch):
    started = time.perf_counter()
    texts = texts_of('checker', tmp_path, monkeypatch, form(reason))
    assert time.perf_counter() - started < 20
    statement_kept(texts)
