"""Adversarial review 1 of certk-p1-fu4 (c1a1b32e..915a345f); load only through run_review.py.

Focus: fu4 repair 1's tentative single-separator root (trusted._mask_paths pending_root), field-boundary quotes,
bracketed-only code lifting and the reserved `g6 doctor` guidance, at every public copy of a present
Plan.non_path_reason (checker, runner.run, runner.run_certificate, check_proof's three fields, every search candidate).
Harness copied from tests/_review_certk_fu3r3: each test swaps confine.plan for a no-backend Plan under
G6_REQUIRE_ISOLATION=1, so every run is refused before Lean starts; no program is ever started.
Rooted fixture inputs are assembled at run time from {D} (a drive), {U} (a user-root folder name) and {B} (a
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


PARTIAL_ESCAPE = re.compile(r'(?<!\\)(\\\\)*\\(u[0-9a-fA-F]{0,3})?$')


def no_secret(texts, whole=None, extra=()):
    for text in texts:
        for leaked in (SECRET, *extra):
            assert leaked not in text.lower(), text
    if whole is not None:
        assert SECRET not in whole.lower(), whole[-400:]


# --- F-A: a rooted path with a spaced first component, glued to punctuation, starts no span -------------------------
# trusted.py:134 makes a single separator tentative (pending_root) only when the character before it is whitespace or a
# quote. After ( [ < = , | ; @ { and similar, the separator is not tentative, the exact root alternative
# (trusted.py:40, [^\s/\\]+ with no space) cannot match a spaced first component, and the residual _ROOTED_PATH
# (trusted.py:34-37) has no single-separator form except /users and /home, so the whole path is shown. The unspaced
# twin after the same punctuation IS masked (control below), so this is the F2 class reached through punctuation.

GLUED_SPACED_ROOT = {
    'parenthesis-forward': 'cannot read (/Shared Files/fixturesecret/bin)',
    'parenthesis-backslash': 'cannot read ({B}Program Files{B}fixturesecret{B}bin)',
    'assignment': 'cannot read LEAN_PATH=/Shared Files/fixturesecret/lib',
    'square-bracket': 'cannot read [/Shared Files/fixturesecret/bin]',
    'angle-bracket': 'cannot read <{B}Documents and Settings{B}fixturesecret{B}x>',
    'comma-list': 'cannot read a,/Shared Files/fixturesecret/bin',
    'delayed-env': 'cannot read !USERPROFILE!{B}Fixture fixturesecret{B}bin',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(GLUED_SPACED_ROOT.values()), ids=list(GLUED_SPACED_ROOT))
def test_spaced_root_after_punctuation_is_hidden(entry, reason, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, form(reason))
    assert codes and all(code == CODE for code in codes), codes
    statement_kept(texts)
    no_secret(texts, whole)


@pytest.mark.parametrize('entry', ['run', 'checker', 'search'])
@pytest.mark.parametrize('reason', ['cannot read (/srv/fixturesecret/bin)', 'cannot read LEAN_PATH=/srv/fixturesecret/lib',
                                    'cannot read [/srv/fixturesecret/bin]'], ids=['paren', 'assign', 'bracket'])
def test_control_unspaced_root_after_punctuation_is_hidden(entry, reason, tmp_path, monkeypatch):
    texts = texts_of(entry, tmp_path, monkeypatch, reason)
    statement_kept(texts)
    no_secret(texts)


# --- (a) the F2 narrowing: a later separator hidden by Cf, NFKC, a code bracket or an embedded quote ----------------

LATER_SEPARATOR = {
    'zero-width-before-separator': 'cannot read /Fixture fixturesecret​/bin tail',
    'fullwidth-solidus': 'cannot read /Fixture fixturesecret／bin tail',
    'small-reverse-solidus': 'cannot read /Fixture fixturesecret﹨bin tail',
    'code-bracket-before-separator': 'cannot read /Fixture fixturesecret[G6_E_SYNTHETIC]/bin tail',
    'closing-quote-glued-to-separator': 'cannot read "/Fixture fixturesecret"/bin tail',
    'apostrophe-in-first-component': "cannot read '/Fixture O'fixturesecret/bin' tail",
    'backtick-in-first-component': 'cannot read `/Fixture Fix`fixturesecret/bin` tail',
    'line-separator-u2028': 'cannot read /Fixture fixturesecret /bin tail',
    'tab-first': 'cannot read\t/Fixture fixturesecret/bin tail',
    'nbsp-first': 'cannot read /Fixture fixturesecret/bin tail',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(LATER_SEPARATOR.values()), ids=list(LATER_SEPARATOR))
def test_hidden_later_separator_still_confirms_the_root(entry, reason, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, reason)
    assert codes and all(code == CODE for code in codes), codes
    statement_kept(texts)
    no_secret(texts, whole)


# --- (b) a pending root that skips quote events only over-masks -----------------------------------------------------

LONE = {
    'lone-then-quotes': ("cannot read /single 'a' and \"b\" tail", '/single'),
    'lone-in-quotes': ("cannot read '/single' tail", '/single'),
    'lone-then-code': ('cannot read /single [G6_E_SYNTHETIC] tail', '/single'),
    'lone-then-newline-path': ('cannot read /single\n/srv/fixturesecret/bin', '/single'),
    'lone-closing-quote-then-path': ("cannot read '/single' /srv/fixturesecret/bin", '/single'),
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason,kept', list(LONE.values()), ids=list(LONE))
def test_pending_root_keeps_lone_word_code_statement(entry, reason, kept, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, reason)
    assert codes and all(code == CODE for code in codes), codes
    statement_kept(texts)
    no_secret(texts, whole)
    for text in texts:
        assert kept in text, text


OVER = {
    'pending-then-home': "cannot read /single 'x' ~fixturesecret tail",
    'pending-then-drive': "cannot read /single 'x' '{D}{B}a b{B}fixturesecret' tail",
    'pending-then-unc': 'cannot read /single "x" {B}{B}host{B}share{B}fixturesecret tail',
    'pending-then-short': 'cannot read /single "x" FIXTUR~1{B}fixturesecret tail',
    'pending-then-dollar': 'cannot read /single "x" $HOME{B}fixturesecret tail',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(OVER.values()), ids=list(OVER))
def test_pending_root_then_real_root_keeps_statement_and_guidance(entry, reason, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, form(reason))
    assert codes and all(code == CODE for code in codes), codes
    statement_kept(texts)
    no_secret(texts, whole, extra=('fixturehost', 'FIXTUR'.lower()))
    for text in texts:
        if WITHHELD in text:
            assert GUIDANCE in text, text


# --- (c) bracketed-only lifting carries only a bracketed code-shaped text, never neighbouring path text -------------

LIFT = {
    'code-then-text-in-component': 'cannot read {D}{B}data{B}[G6_E_A]fixturesecret{B}bin',
    'text-then-code-in-component': 'cannot read {D}{B}data{B}fixturesecret[G6_E_A]{B}bin',
    'space-inside-bracket': 'cannot read {D}{B}data{B}[G6_E_A fixturesecret]{B}bin',
    'nested-brackets': 'cannot read {D}{B}data{B}[[G6_E_A]fixturesecret]{B}bin',
    'fullwidth-brackets-lower': 'cannot read {D}{B}data{B}［G6_E_fixturesecret］{B}bin',
    'withheld-field': 'cannot read {D}{B}data{B}Fixture [G6_E_A]fixturesecret{B}bin ~x',
    'escape-shaped': 'cannot read {D}{B}data{B}[G6_E_A]\\u0066ixturesecret{B}bin',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(LIFT.values()), ids=list(LIFT))
def test_lifted_codes_carry_no_path_text(entry, reason, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, form(reason))
    assert codes and all(code == CODE for code in codes), codes
    statement_kept(texts)
    no_secret(texts, whole, extra=('ixturesecret', 'data'))


# --- (d) F3 under extreme input at every entry and every cap -------------------------------------------------------

EXTREME = {
    'many-spans-many-codes': '\n'.join(f'cannot read {{D}}{{B}}a{{B}}fixturesecret [G6_E_C{i:03d}] [G6_E_D{i:03d}]'
                                      for i in range(60)) + ' ~x',
    'long-code-in-span': 'cannot read {D}{B}a{B}fixturesecret [G6_E_' + 'L' * 5000 + '] ~x',
    'repeats-in-span': 'cannot read {D}{B}a{B}fixturesecret ' + ' '.join(['[G6_E_SAME]'] * 400) + ' ~x',
    'codes-outside-spans': ' '.join(f'[G6_E_FREE{i:03d}]' for i in range(80)) + ' {D}{B}a{B}fixturesecret ~x',
    'non-ascii-flood': 'é' * 3000 + ' {D}{B}a{B}fixturesecret ~x',
    'astral-flood': '\U0001f600' * 2000 + ' cannot read {D}{B}a{B}fixturesecret ~x',
    'guidance-literal-in-reason': 'cannot read {D}{B}a{B}fixturesecret ~x' + '; run `g6 doctor` to see why' * 30,
    'withheld-code-literal-flood': ' '.join([f'[{WITHHELD}]'] * 200) + ' cannot read {D}{B}a{B}fixturesecret ~x',
    'over-raw-cap': 'cannot read {D}{B}a{B}fixturesecret ~x ' + 'y' * 70000 + ' [G6_E_TAIL]',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(EXTREME.values()), ids=list(EXTREME))
def test_extreme_codes_never_cut_code_statement_or_guidance(entry, reason, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, form(reason))
    assert codes and all(code == CODE for code in codes), codes
    no_secret(texts, whole)
    for text in texts:
        assert text.find(f'[{CODE}]') >= 0 and STATEMENT in text, text[:200]
        assert WITHHELD in text and GUIDANCE in text, text[-200:]
        assert not PARTIAL_ESCAPE.search(text.removesuffix('; ' + GUIDANCE)), text[-80:]
