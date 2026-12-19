# SPDX-License-Identifier: Apache-2.0
"""Settings edits preserve bytes around the owned command and statusLine."""
import pytest

from g6.cli import setup


@pytest.mark.parametrize("depth", (0, 300, 600))
def test_install_and_restore_splice_only_owned_bytes(depth):
    nested = b'{"a":[' * depth + b'1E+400' + b']}' * depth
    status = b'{ "type":"command", "command" : "echo original", "extra":' + nested + b' }'
    original = (b'\xef\xbb\xbf{\r\n "foreign":1.0, "foreign":-0.0, "status\\u004cine" : ' + status
                + b', "text":"\xc3\xa9 [} \\\"", "escape":"\\ud800" }\r\n')
    installed = setup._statusline_install_data(original, "wrapped")
    assert installed == original.replace(b'"echo original"', b'"wrapped"')
    changed = installed.replace(b'"foreign":1.0', b'"foreign" : 1.00e+0')
    restored = setup._statusline_restore_data(changed, setup._json_loads(original)["statusLine"], original)
    assert restored == original.replace(b'"foreign":1.0', b'"foreign" : 1.00e+0')


def test_duplicate_owned_keys_and_commands_round_trip_without_collapsing():
    original = (b'{"statusLine":{"command":"shadow"},"x":1,"statusLine":'
                b'{"type":"command","command":"hidden","command":"original"}}')
    installed = setup._statusline_install_data(original, "wrapped")
    assert installed == original.replace(b'"original"', b'"wrapped"')
    assert setup._statusline_restore_data(installed, setup._json_loads(original)["statusLine"], original) == original


@pytest.mark.parametrize(("data", "want"), (
    (b'{"statusLine":{}, "x":1}', b'{ "x":1}'),
    (b'{"x":1, "statusLine":{}}', b'{"x":1 }'),
    (b'{"x":1, "statusLine":{}, "y":2}', b'{"x":1,  "y":2}'),
    (b'{"statusLine":{}, "statusLine":{}}', b'{ }'),
    (b'{"x":1,"statusLine":{},"statusLine":{}}', b'{"x":1}'),
    (b'{"statusLine":{},"x":1,"statusLine":{},"y":2}', b'{"x":1,"y":2}'),
))
def test_legacy_absent_original_removes_only_owned_pairs_and_commas(data, want):
    assert setup._statusline_restore_data(data, None) == want


def test_legacy_receipt_without_source_preserves_foreign_layout():
    data = b'{\r\n "foreign": 1E+400, "statusLine" : {"command":"wrapped"} }'
    original = setup._json_loads(b'{"type":"command","command":"original"}')
    restored = setup._statusline_restore_data(data, original)
    prefix, suffix = data.split(b'{"command":"wrapped"}')
    assert restored.startswith(prefix) and restored.endswith(suffix)
    assert setup._json_same(setup._json_loads(restored)["statusLine"], original)
