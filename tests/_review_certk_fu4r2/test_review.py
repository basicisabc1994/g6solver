"""Adversarial review 2 of certk-p1-fu4 (915a345f..29487251); load only through run_review.py.

Focus: fu4 repair 2's widened token start for a tentative single-separator root (trusted._mask_paths, any character
before the separator other than a letter, digit, `_ . ~ -` or a separator), search._cap_reason's whole-escape cut and
runner.isolation_reason's bounded folder count, at every public copy of a present Plan.non_path_reason (checker,
runner.run, runner.run_certificate, check_proof's three fields, every search candidate).
Harness and entry helpers copied from tests/_review_certk_fu4r1 (not imported: that folder is absent at 915a345f).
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

# --- (a) F-1: a non-ASCII letter or digit glued before a single separator starts no span ---------------------------
# trusted.py:134 treats the character before a single separator as part of a component when str.isalnum() is true,
# which holds for every Unicode letter and digit. The exact root alternative (trusted.py:40) uses an ASCII-only
# look-behind, so after the same non-ASCII character the UNSPACED twin is masked (control below), but a first
# component holding a space matches neither rule, the residual _ROOTED_PATH (trusted.py:34-37) has no general
# single-separator form, and the whole path is shown. Scripts written without word spaces (CJK, Thai) glue a path
# straight to the text before it.

GLUED_NON_ASCII = {
    'latin-e-acute': 'cannot read \u00e9/Shared Files/fixturesecret/bin',
    'decomposed-e-acute': 'cannot read e\u0301/Shared Files/fixturesecret/bin',
    'greek-omega': 'cannot read \u03a9/Shared Files/fixturesecret/x',
    'arabic-indic-digit': 'cannot read \u0663/Shared Files/fixturesecret/x',
    'cjk-no-word-space': '\u8aad\u3081\u307e\u305b\u3093/Shared Files/fixturesecret/bin',
    'thai': '\u0e2d\u0e48\u0e32\u0e19\u0e44\u0e21\u0e48\u0e44\u0e14\u0e49\u0e01/Shared Files/fixturesecret/bin',
    'micro-sign-nfkc-mu': 'cannot read \u00b5/Shared Files/fixturesecret/bin',
    'backslash-e-acute': 'cannot read \u00e9{B}Program Files{B}fixturesecret{B}bin',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(GLUED_NON_ASCII.values()), ids=list(GLUED_NON_ASCII))
def test_spaced_root_after_non_ascii_letter_or_digit_is_hidden(entry, reason, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, form(reason))
    assert codes and all(code == CODE for code in codes), codes
    statement_kept(texts)
    no_secret(texts, whole)


@pytest.mark.parametrize('entry', ['run', 'checker', 'search'])
@pytest.mark.parametrize('reason', ['cannot read \u00e9/srv/fixturesecret/bin', 'cannot read \u0663/srv/fixturesecret/x',
                                    '\u8aad\u3081\u307e\u305b\u3093/srv/fixturesecret/bin'],
                         ids=['e-acute', 'arabic-indic', 'cjk'])
def test_control_unspaced_twin_after_non_ascii_is_hidden(entry, reason, tmp_path, monkeypatch):
    texts = texts_of(entry, tmp_path, monkeypatch, reason)
    statement_kept(texts)
    no_secret(texts)


# Combining marks, unlike letters, are not isalnum(): a mark before the separator starts the tentative root.
MARKS = {
    'mark-after-paren': 'cannot read (\u0301/Shared Files/fixturesecret/bin',
    'uncomposed-q-acute': 'cannot read q\u0301/Shared Files/fixturesecret/bin',
    'variation-selector': 'cannot read x\ufe0f/Shared Files/fixturesecret/bin',
    'spacing-mark': 'cannot read \u0915\u093e/Shared Files/fixturesecret/bin',
}


@pytest.mark.parametrize('entry', ['run', 'checker', 'search'])
@pytest.mark.parametrize('reason', list(MARKS.values()), ids=list(MARKS))
def test_combining_mark_before_separator_still_starts_the_root(entry, reason, tmp_path, monkeypatch):
    texts = texts_of(entry, tmp_path, monkeypatch, reason)
    statement_kept(texts)
    no_secret(texts)


# --- (b) punctuation and symbols that NFKC maps into or out of the component set ------------------------------------
NFKC = {
    'fullwidth-paren': 'cannot read \uff08/Shared Files/fixturesecret/bin\uff09',
    'fullwidth-bracket': 'cannot read \uff3b/Shared Files/fixturesecret/bin\uff3d',
    'fullwidth-equals': 'cannot read LEAN_PATH\uff1d/Shared Files/fixturesecret/lib',
    'fullwidth-comma': 'cannot read a\uff0c/Shared Files/fixturesecret/bin',
    'fullwidth-exclamation': 'cannot read \uff01USERPROFILE\uff01{B}Fixture fixturesecret{B}bin',
    'small-paren': 'cannot read \ufe59/Shared Files/fixturesecret/bin',
    'fullwidth-solidus-first': 'cannot read (\uff0fShared Files\uff0ffixturesecret\uff0fbin',
    'fullwidth-reverse-solidus-first': 'cannot read (\uff3cProgram Files\uff3cfixturesecret\uff3cbin',
    'fullwidth-colon-after-word': 'cannot read LEAN_PATH\uff1a/Shared Files/fixturesecret/lib',
    'fullwidth-tilde-to-home': 'cannot read \uff5e/Shared Files/fixturesecret/bin',
    'zero-width-after-paren': 'cannot read (\u200b/Shared Files/fixturesecret/bin',
    'soft-hyphen-after-paren': 'cannot read (\u00ad/Shared Files/fixturesecret/bin',
    'unicode-hyphen': 'cannot read \u2010/Shared Files/fixturesecret/bin',
    'minus-sign': 'cannot read \u2212/Shared Files/fixturesecret/bin',
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason', list(NFKC.values()), ids=list(NFKC))
def test_nfkc_punctuation_before_separator_is_hidden(entry, reason, tmp_path, monkeypatch):
    texts, whole, codes = replies(entry, tmp_path, monkeypatch, form(reason))
    assert codes and all(code == CODE for code in codes), codes
    statement_kept(texts)
    no_secret(texts, whole)


# --- (c) over-masking: the widened token start never removes code, statement, guidance or a lone visible word -------
OVER = {
    'lone-in-parens': ('cannot read (/single)', ['(/single)']),
    'lone-after-equals': ('LEAN_PATH=/single; fallback used', ['/single', 'fallback used']),
    'division-in-text': ('ratio (a+b)/2 kept', ['(a+b)/2 kept']),
    'quoted-lone-then-text': ("cannot read '/single' then more", ['/single', 'then more']),
    'code-before-root': ('[G6_E_FIXTURE_CODE] cannot read (/Shared Files/fixturesecret/bin)', ['[G6_E_FIXTURE_CODE]']),
    'code-inside-root': ('cannot read (/Shared Files/fixturesecret/bin) [G6_E_FIXTURE_CODE]', ['[G6_E_FIXTURE_CODE]']),
    'newline-ends-root': ('cannot read (/Shared Files/fixturesecret/bin)\nsecond line kept', ['second line kept']),
    # A later drive or UNC root inside the confirmed span is masked with it (to the field end), not withheld.
    'drive-inside-punct-span': ('cannot read (/a/b) and {D}fixturesecret', ['cannot read (<path>']),
    'unc-inside-punct-span': ('cannot read [/x/y] {B}{B}host{B}fixturesecret', ['cannot read [<path>']),
    'withheld-before-punct-root': ('cannot read {D}fixturesecret then (/a/b)', [WITHHELD, GUIDANCE]),
}


@pytest.mark.parametrize('entry', ENTRY)
@pytest.mark.parametrize('reason,kept', list(OVER.values()), ids=list(OVER))
def test_widened_token_start_keeps_code_statement_guidance_and_lone_words(entry, reason, kept, tmp_path, monkeypatch):
    texts = texts_of(entry, tmp_path, monkeypatch, form(reason))
    statement_kept(texts)
    no_secret(texts)
    for text in texts:
        for word in kept:
            assert word in text, (word, text)


# --- (d) search's whole-escape cut and the runner's bounded folder count --------------------------------------------
MIXED = ('a\\b"c\u00e9\U0001F600\n\t\u0001' + 'x' * 7 + '\ud7ff\uffff' + '\\' * 3 + '\U00010000"') * 12


def _whole(text):
    decoded = json.loads('"' + text + '"')
    decoded.encode('utf-8')   # a lone surrogate (half of a cut pair) raises here
    return decoded


def test_cap_reason_cuts_only_at_whole_escapes_at_every_budget():
    escaped = json.dumps(MIXED, ensure_ascii=True)[1:-1]
    assert len(escaped) > 300
    for budget in range(0, len(escaped) + 2):
        cut = search._cap_reason(escaped, budget)
        assert len(cut) <= budget and escaped.startswith(cut), budget
        assert not PARTIAL_ESCAPE.search(cut), (budget, cut[-12:])
        assert MIXED.startswith(_whole(cut)), budget
        rest = escaped[len(cut):]
        if rest:   # maximal: the next whole unit would not have fitted
            unit = re.match(r'\\u[dD][89aAbB][0-9a-fA-F]{2}\\u[dD][c-fC-F][0-9a-fA-F]{2}|\\(?:u[0-9a-fA-F]{4}|.)|.',
                            rest, re.DOTALL).group()
            assert len(cut) + len(unit) > budget, budget


@pytest.mark.parametrize('tail', ['\U0001F600' * 200, '\\' * 400, '"' * 400, '\u00e9' * 200, 'a\nb' * 150],
                         ids=['astral', 'backslash', 'quote', 'latin1', 'newline'])
@pytest.mark.parametrize('lead', range(0, 13))
def test_search_candidate_reason_is_never_cut_mid_escape(tail, lead, monkeypatch):
    from types import SimpleNamespace
    reason = json.dumps('x' * lead + tail, ensure_ascii=True)[1:-1]

    def check(source, theorem, **kwargs):
        return SimpleNamespace(code='G6_E_FIXTURE_REFUSED', reason=reason, evidence=[], completion_state='refused',
                               messages=[])

    result = search._prove('True', check=check, tactics=search.CORE_TACTICS[:1], budget=1).model_dump(mode='json')
    assert result['candidates']
    for candidate in result['candidates']:
        shown = candidate['reason']
        assert len(shown) <= 300 and reason.startswith(shown)
        assert not PARTIAL_ESCAPE.search(shown), shown[-12:]
        _whole(shown)


WITHHELD_REASON = 'cannot read {D}{B}fixturesecret{B}' + 'y' * 600
COUNTS = {'zero': 0, 'max-bounded': 999_999_999, 'just-over': 1_000_000_000, 'huge': 10 ** 5000,
          'u64': 2 ** 64, 'negative': -1, 'bool': True, 'none': None}


@pytest.mark.parametrize('reason', [None, WITHHELD_REASON, 'x' * 5000, '[G6_E_FIXTURE_A] ' * 300,
                                    '\U0001F600' * 3000],
                         ids=['absent', 'withheld', 'long-plain', 'many-codes', 'astral'])
@pytest.mark.parametrize('count', list(COUNTS.values()), ids=list(COUNTS))
def test_folder_count_never_pushes_statement_or_guidance_past_any_cap(count, reason, monkeypatch):
    if reason is not None:
        reason = form(reason)
    text = runner.isolation_reason(count, reason)
    detail = trusted.runner_detail(runner.IsolationRefusal(count, reason))
    searched = trusted._escape_isolation_reason(json.loads('"' + text + '"'), 300)
    for shown, cap in ((text, trusted.DETAIL_CAP), (detail, trusted.DETAIL_CAP), (searched, 300)):
        assert len(shown) <= cap, (cap, len(shown))
        assert f'[{CODE}]' in shown and STATEMENT in shown, shown
        assert SECRET not in shown.lower()
        if reason is None or WITHHELD in shown:
            assert shown.endswith('`g6 doctor` to see why'), shown[-60:]
        _whole(shown)
    if not (type(count) is int and 0 <= count <= 999_999_999):
        assert 'folder count unavailable' in text
    else:
        assert f'{count} read-only folders requested' in text
