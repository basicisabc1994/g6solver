"""Diagnostics retain useful words while withholding each possible path token."""
from urllib.parse import quote, unquote

import pytest

from g6.core.external_data import component_failure_reply


def test_pydantic_diagnostic_keeps_field_names_code_and_help_url():
    message = ("[G6_E_ACTION_GATING_ACTION_INVALID] premises.0.stnace\n"
               "  Extra inputs are not permitted [type=extra_forbidden, input_value='neutral', input_type=str]\n"
               "  For further information visit https://errors.pydantic.dev/2/v/extra_forbidden")
    assert component_failure_reply(message)['error'] == message


@pytest.mark.parametrize("path", [
    "C:/r2-private/secret.json", r"C:\r2-private\secret.json", "C:secret.json",
    r"\\server\share\r2-private\secret.json", "/r2-private/secret.json",
    "../r2-private/secret.json", "~/r2-private/secret.json", "~private",
    quote(quote("C:/r2-private/secret.json", safe=""), safe=""),
])
def test_path_in_input_value_is_withheld_without_losing_other_words(path):
    message = f"[G6_E_INPUT_VALIDATION] field: invalid [input_value='{path}', input_type=str] next step"
    result = component_failure_reply(message)['error']
    assert result == "[G6_E_INPUT_VALIDATION] field: invalid [input_value='[withheld path]', input_type=str] next step"
    for _ in range(8):
        result = unquote(result)
    assert "r2-private" not in result


def test_multiple_paths_and_urls_are_handled_independently():
    message = "[G6_E_INPUT_VALIDATION] read /private/one then=relative/two or 'C:\\private\\three' see http://help.example/a"
    assert component_failure_reply(message)['error'] == (
        "[G6_E_INPUT_VALIDATION] read [withheld path] then=[withheld path] or '[withheld path]' see http://help.example/a")
