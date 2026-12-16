"""Adversarial review 3 of certk-p1-fu4 (29487251..fcb8b465); load only through run_review.py.

Focus: fu4 repair 3's ASCII-only component character before a single separator (trusted._mask_paths, trusted.py:134,
tested after NFKC at trusted.py:54), at every public copy of a present Plan.non_path_reason (checker, runner.run,
runner.run_certificate, check_proof's three fields, every search candidate).
Harness and entry helpers copied from tests/_review_certk_fu4r2 (not imported: that folder is absent at 29487251).
Each entry test swaps confine.plan for a no-backend Plan under G6_REQUIRE_ISOLATION=1, so every run is refused before
Lean starts; no program is ever started. Rooted fixture inputs are assembled at run time from {D}, {U}, {H} and {B}.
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

# --- (a) F-1: characters NFKC folds INTO an ASCII component character before a spaced single-separator root -------
# trusted.py:54 applies NFKC before the scan, so trusted.py:134 sees the folded ASCII letter or digit and treats the
# separator as inside a relative token; nothing later (_ROOTED_PATH, trusted.py:34-37) has a general single-separator
# form, and the whole multi-segment path is shown. The folded output is identical to F-2's ASCII-glued input.

NFKC_INTO_ASCII = {
    'fullwidth-letter': 'cannot read Ａ/Shared Files/fixturesecret/bin',
    'fullwidth-digit': 'cannot read １/Shared Files/fixturesecret/bin',
    'superscript-two': 'cannot read ²/Shared Files/fixturesecret/bin',
    'ligature-fi': 'cannot read ﬁ/Shared Files/fixturesecret/bin',
    'kelvin-sign': 'cannot read K/Shared Files/fixturesecret/bin',
    'math-bold-a': 'cannot read \U0001d400/Shared Files/fixturesecret/bin',
    'roman-numeral-one': 'cannot read Ⅰ/Shared Files/fixturesecret/bin',
    'fullwidth-letter-backslash': 'cannot read Ａ{B}Program Files{B}fixturesecret{B}bin',
    'cjk-then-fullwidth-letter': '読めａ/Shared Files/fixturesecret/bin',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(NFKC_INTO_ASCII.values()), ids=list(NFKC_INTO_ASCII))
def test_nfkc_folded_ascii_before_spaced_root_is_hidden(entry, reason, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, form(reason))
    assert codes and all(code == CODE for code in codes), codes
    statement_kept(texts)
    no_secret(texts, whole)


# --- (a) F-2: an ASCII letter, digit or `_ -` glued to a spaced root (the ruled relative-looking token) ------------
ASCII_GLUED = {
    'letter': 'cannot read a/Shared Files/fixturesecret/bin',
    'word': 'cannot open file/Shared Files/fixturesecret/bin',
    'digit': 'exit status 2/Shared Files/fixturesecret/bin',
    'underscore': 'cannot read _/Shared Files/fixturesecret/bin',
    'letter-backslash': 'cannot read a{B}Program Files{B}fixturesecret{B}bin',
    'letter-mixed-separators': 'cannot read a/Shared Files{B}fixturesecret/bin',
    'letter-then-fullwidth-slash': 'cannot read x／Shared Files/fixturesecret/bin',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(ASCII_GLUED.values()), ids=list(ASCII_GLUED))
def test_ascii_glued_spaced_root_is_hidden(entry, reason, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, form(reason))
    assert codes and all(code == CODE for code in codes), codes
    statement_kept(texts)
    no_secret(texts, whole)


# --- (a) F-3: a left-elided path (`...` or U+2026, which NFKC folds to `...`) -------------------------------------
# `.` is a component character at trusted.py:134 and is excluded by the exact-root look-behind (trusted.py:40) and
# by the `..` residual's look-behind (trusted.py:37), so an elided absolute path shows every remaining component.
ELIDED = {
    'three-dots-unspaced': 'cannot read .../srv/fixturesecret/bin',
    'three-dots-spaced': 'cannot read .../Shared Files/fixturesecret/bin',
    'ellipsis-char': 'cannot read …/Shared Files/fixturesecret/bin',
    'three-dots-backslash': 'cannot read ...{B}Program Files{B}fixturesecret{B}bin',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(ELIDED.values()), ids=list(ELIDED))
def test_left_elided_root_is_hidden(entry, reason, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, form(reason))
    assert codes and all(code == CODE for code in codes), codes
    statement_kept(texts)
    no_secret(texts, whole)


# --- (a) controls: combining marks after an ASCII letter, mixed and fullwidth separators at a token start ----------
CLOSED = {
    'combining-acute-after-e': 'cannot read é/Shared Files/fixturesecret/bin',
    'combining-acute-after-q': 'cannot read q́/Shared Files/fixturesecret/bin',
    'combining-grave-after-a': 'cannot read à/Shared Files/fixturesecret/bin',
    'combining-dot-below-after-x': 'cannot read x̣/Shared Files/fixturesecret/bin',
    'combining-then-backslash': 'cannot read q́{B}Program Files{B}fixturesecret{B}bin',
    'mixed-separators-token-start': 'cannot read {B}Shared Files/fixturesecret{B}bin',
    'mixed-separators-after-e-acute': 'cannot read é/Shared Files{B}fixturesecret/bin',
    'fullwidth-separators': 'cannot read ／Shared Files／fixturesecret／bin',
    'fullwidth-backslashes': 'cannot read ＼Shared Files＼fixturesecret＼bin',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(CLOSED.values()), ids=list(CLOSED))
def test_closed_routes_stay_hidden(entry, reason, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, form(reason))
    assert codes and all(code == CODE for code in codes), codes
    statement_kept(texts)
    no_secret(texts, whole)


# --- (b) over-masking: the ASCII-only rule never removes code, statement or a lone visible word (guidance is only
# appended to a withheld field; the fu4r2 OVER pins cover it) -----------------------------------------------------
OVER = {
    'non-ascii-lone-word': ('cannot read é/single then more', ['/single then more']),
    'cjk-lone-word': ('読め/single です', ['/single']),
    'greek-division-chain': ('ratio α/β/γ here', ['ratio ']),
    'non-ascii-root-then-code': ('cannot read é/Shared Files/fixturesecret/bin [G6_E_FIXTURE_CODE]',
                                 ['[G6_E_FIXTURE_CODE]']),
    'non-ascii-root-then-newline': ('cannot read é/Shared Files/fixturesecret/bin\nsecond line kept',
                                    ['second line kept']),
    'fullwidth-letter-lone-word': ('cannot read Ａ/single', ['A/single']),
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason,kept', list(OVER.values()), ids=list(OVER))
def test_ascii_rule_keeps_code_statement_guidance_and_lone_words(entry, reason, kept, tmp_path, monkeypatch):
    texts = texts_of(entry, tmp_path, monkeypatch, form(reason))
    statement_kept(texts)
    no_secret(texts)
    for text in texts:
        for word in kept:
            assert word in text, (word, text)
