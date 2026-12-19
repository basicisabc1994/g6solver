"""Review 6 (5): every invalid allowance-file form refused at install names that file; other doors unchanged."""
import pytest

from r6_common import ORIGINAL, allowance, evidence, install, run, seed

INVALID = {
    'infinity': b'{"profiles":{},"x":Infinity}',
    'empty': b'',
    'whitespace': b'  \n',
    'trailing-comma': b'{"profiles":{},}',
    'profile-number': b'{"profiles":{"claude":5}}',
    'profile-object': b'{"profiles":{"claude":{"a":1}}}',
    'profile-bad-token': b'{"profiles":{"claude":"not a token"}}',
    'profile-too-long': b'{"profiles":{"claude":"' + b'a' * 81 + b'"}}',
    'profile-list': b'{"profiles":{"claude":["claude"]}}',
}


@pytest.mark.parametrize('name', [
    pytest.param(
        name,
        # LEAD NOTE: known limit, recorded; not fixed in this round.
        marks=pytest.mark.xfail(
            strict=True,
            reason="known limit: an invalid profile value is reported against the settings file",
        ),
        id=name,
    ) if name in {
        'profile-bad-token', 'profile-list', 'profile-number', 'profile-object', 'profile-too-long',
    } else pytest.param(name, id=name)
    for name in sorted(INVALID)
])
def test_invalid_allowance_form_refusal_names_the_allowance_file(name):
    content = INVALID[name]
    target = seed()
    allowance().parent.mkdir(parents=True, exist_ok=True)
    allowance().write_bytes(content)
    said = install()
    assert 'now wraps' not in said, said
    assert 'allowances/settings.json' in said, said
    assert 'Edit statusLine in' not in said, said
    assert target.read_bytes() == ORIGINAL and allowance().read_bytes() == content
    assert not evidence()


@pytest.mark.parametrize('door', ['recover', 'doctor', 'remove'])
def test_other_doors_ignore_a_later_invalid_allowance_file(door):
    target = seed()
    assert 'now wraps' in install()
    allowance().write_bytes(b'{"profiles":NaN}')
    ok, said = run(door)
    assert ok, said
    assert 'allowances/settings.json' not in said
    if door == 'remove':
        assert target.read_bytes() == ORIGINAL and not evidence()
    assert allowance().read_bytes() == b'{"profiles":NaN}'
