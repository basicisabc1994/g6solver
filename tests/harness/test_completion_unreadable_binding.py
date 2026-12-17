"""A refused binding is never permission to reuse retained completion fields."""
from g6.harness import completion_records as records


def test_a_binding_refusal_is_not_readable_or_writable():
    import pytest

    refused = {"binding_refused": True}
    assert not records.readable(refused)
    with pytest.raises(records.RecordError):
        records.encode_state(refused)
