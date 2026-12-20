"""The discount example through the public review API; wiring arrives in phase 8."""
import os
from pathlib import Path

import pytest

from g6.harness.patch_review import review_patch


@pytest.fixture
def discount(tmp_path):
    source = tmp_path / "discount.py"
    source.write_text(
        "def apply_discount(total, percentage):\n"
        "    if not 0 <= percentage <= 100:\n"
        "        raise ValueError('percentage outside 0 to 100')\n"
        "    return total - total * percentage // 100\n", encoding="utf-8")
    # Load this local example only; no model, host program, or git mutation.
    import runpy
    return runpy.run_path(str(source))["apply_discount"]


def test_discount_never_increases(discount):
    assert discount(1000, 15) == 850
    for total in (0, 1, 99, 1000):
        for percentage in (0, 1, 15, 99, 100):
            assert discount(total, percentage) <= total


def test_out_of_range_refused(discount):
    for percentage in (-1, 101):
        with pytest.raises(ValueError):
            discount(1000, percentage)


@pytest.mark.xfail(strict=True, reason="phase 8 wires the certificate field", raises=AssertionError)
def test_end_to_end_example():
    root = Path(__file__).resolve().parents[2]
    prefix = "tests/completion_certificate/test_end_to_end_example.py::"
    reply = review_patch(
        root, task="Change apply_discount in billing/discount.py to integer cents.",
        requirements=[
            {"id": "N1", "text": "A discount never increases the total.",
             "checks": [prefix + "test_discount_never_increases"]},
            {"id": "N2", "text": "A percentage outside 0 to 100 is refused with ValueError.",
             "checks": [prefix + "test_out_of_range_refused"]},
        ], search={"propose": False, "templates": False}, timeout_s=30,
    )
    # restated (lead ruling, 0.5.1): a patch review runs only confined (BOUNDARY_HELP: G6_ALLOW_UNCONFINED does not
    # change this), so where no operating-system boundary exists the example cannot reach the certificate field; as in
    # tests/e2e/test_fresh_journey.py, a job that names its backend (G6_EXPECT_BACKEND) still fails instead.
    if (reply.get("warning_card") or {}).get("code") == "G6_E_ISOLATION_UNAVAILABLE":
        if os.environ.get("G6_EXPECT_BACKEND", "").strip():
            raise RuntimeError(f"G6_EXPECT_BACKEND is set, yet the review was refused for want of a boundary: "
                               f"{reply['warning_card'].get('message')}")
        pytest.skip("no operating-system boundary can confine the review here (G6_E_ISOLATION_UNAVAILABLE)")
    if not reply.get("ok") or "assessment" not in reply:
        raise RuntimeError(f"review did not produce an assessment: {reply.get('code')}")
    assert "certificate" in reply["assessment"], "certificate field is absent"
