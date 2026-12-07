"""Additive evolution independently protects every pre-W2a field."""
from copy import deepcopy

import pytest

from g6.harness.workflow import typed_schema as schema
from tests.workflow.w5_contract_fixture import EXPECTED, sample


ADDITIONS = {"mode_selected": {"self_view_event": "H?"},
             "control_decision": {"self_view_event": "H?"},
             "composition_selected": {"self_view_event": "H?", "score": "N?"}}


def assert_additive(registry):
    for kind, fields in EXPECTED.items():
        assert all(registry[kind].get(key) == spec for key, spec in fields.items()), kind
        assert all(spec.endswith("?") for key, spec in registry[kind].items() if key not in fields), kind


def test_every_old_event_still_validates_and_additions_validate():
    assert_additive(schema.REGISTRY)
    for kind in EXPECTED:
        assert schema.validate(kind, sample(kind, optional=True)) == ()
    assert "self_view" in schema.REGISTRY
    for kind, additions in ADDITIONS.items():
        data = sample(kind)
        data["self_view_event"] = "a" * 64
        if "score" in additions:
            data["score"] = 0.5
        assert schema.validate(kind, data) == ()


@pytest.mark.parametrize("kind", EXPECTED)
def test_tightened_copy_of_any_old_row_fails_guard(kind):
    registry = {key: dict(fields) for key, fields in schema.REGISTRY.items()}
    registry[kind] = deepcopy(registry[kind])
    registry[kind]["new_required_field"] = "H"
    with pytest.raises(AssertionError):
        assert_additive(registry)
