"""Review 5 (b) and L1: re-anchored guards are not vacuous; allowance-file refusals name that file."""
import pytest

from r5_common import allowance, deep, install, parser_limit, run, seed, state, tree

R2_SEED = b'{"statusLine":{"type":"command","command":"echo original"},"foreign":1.0}'
GUARDED = [b'-0', b'1E+400', b'1e-9999999', b'1.2345678901234567890123456789', b'[1e9999999,{"v":-0}]',
           b'NaN', b'Infinity', b'-Infinity', b'1 /*comment*/', b'1e9999999']


@pytest.mark.parametrize('token', GUARDED)
def test_guard_token_absent_before_injection(token):
    # The c22ac5ad guards assert `token in file` after injection; that proves injection only
    # if the token is absent from the installed bytes beforehand.
    target = seed(R2_SEED)
    assert 'now wraps' in install()
    assert token not in target.read_bytes(), 'guard for %r is vacuous: already present' % token


@pytest.mark.parametrize('content', [b'{"profiles": NaN}', b'[]', b'{"profiles":{"claude":"x"}', b'{"profiles":"\xff"}',
                                     b'{"profiles":{}} // note'],
                         ids=['nan', 'array', 'truncated', 'invalid-utf8', 'comment'])
def test_invalid_allowance_file_refusal_names_that_file(content):
    target = seed()
    allowance().parent.mkdir(parents=True, exist_ok=True)
    allowance().write_bytes(content)
    before = tree(target.parent), tree(state())
    ok, said = run('install')
    assert not ok, said
    assert (tree(target.parent), tree(state())) == before
    assert 'Edit statusLine in' not in said, 'the step sends the person to settings.json statusLine: ' + said
    assert 'allowances/settings.json' in said, said


def test_deep_allowance_file_refusal_names_that_file():
    target = seed()
    allowance().parent.mkdir(parents=True, exist_ok=True)
    total = parser_limit() + 20
    allowance().write_bytes(b'{"profiles":{},"x":' + deep(total - 1) + b'}')
    ok, said = run('install')
    assert not ok, said
    assert 'depth %d' % total in said and 'allowances/settings.json' in said, said
    assert 'Edit statusLine in' not in said, said
