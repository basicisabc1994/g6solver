# SPDX-License-Identifier: Apache-2.0
"""The raw and typed event doors give the same receipt refusal before other faults."""
from dataclasses import replace

import pytest

from g6.harness.workflow.record import EventRefused
from tests.workflow.kit import event


@pytest.mark.parametrize("typed", [False, True])
@pytest.mark.parametrize("fault", ["time", "many", "long"])
def test_invalid_receipt_keeps_its_code_before_other_event_faults(typed, fault):
    valid = event("a" * 32, "candidate_approval", data={"result": "approved", "approval_sha256": "b" * 64})
    data = {"result": "approved", "approval_sha256": "bad"}
    if typed:
        data.update(w_version=1, session_id="c" * 64, seq=0, phase="unknown",
                    gate_event="d" * 64, candidate_sha256="e" * 64, actor="person", generation=0)
    if fault == "many":
        data.update({f"extra_{i}": 0 for i in range(51)})
    if fault == "long":
        data = {"other": "x" * 201, **data}
    with pytest.raises(EventRefused) as refused:
        replace(valid, data=data, **({"at": "bad"} if fault == "time" else {}))
    assert getattr(refused.value, "code", None) == "field_type"
