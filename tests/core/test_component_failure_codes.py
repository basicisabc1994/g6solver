"""A masked component diagnostic keeps its machine-readable leading code."""
import json

import pytest

from g6.core.external_data import component_failure_reply


@pytest.mark.parametrize("diagnostic", [
    "private path C:/full-run-private/secret.json",
    r"private path C:\full-run-private\secret.json",
    "private path %252Ffull-run-private%252Fsecret.json",
])
def test_private_component_failure_keeps_leading_code(diagnostic):
    code = "G6_E_INPUT_VALIDATION"
    reply = component_failure_reply(f"[{code}] {diagnostic}", request_id="fixture")
    assert reply["error"].startswith(f"[{code}] ")
    assert reply["warning_card"]["code"] == code
    assert "full-run-private" not in json.dumps(reply)
    assert diagnostic not in reply["error"]


def test_uncoded_private_component_failure_keeps_default_code():
    reply = component_failure_reply("private path /full-run-private/secret.json")
    assert reply["warning_card"]["code"] == "G6_E_INVOKE_FAILED"
    assert "full-run-private" not in json.dumps(reply)


def test_validation_diagnostic_keeps_fields_and_help_url_while_masking_input_path():
    message = ("[G6_E_ACTION_GATING_ACTION_INVALID] premises.0.stnace: Extra inputs are not permitted "
               "[type=extra_forbidden, input_value='C:/full-run-private/secret', input_type=str] "
               "For further information visit https://errors.pydantic.dev/2/v/extra_forbidden")
    reply = component_failure_reply(message)
    assert reply["error"].startswith("[G6_E_ACTION_GATING_ACTION_INVALID] premises.0.stnace:")
    assert "input_value='[withheld path]'" in reply["error"]
    assert "https://errors.pydantic.dev/2/v/extra_forbidden" in reply["error"]
    assert "full-run-private" not in json.dumps(reply)
