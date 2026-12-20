# SPDX-License-Identifier: Apache-2.0
"""The retained 0.5.0 snapshot used by its historical amendment checks."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[2] / "validation/routing"
REPAIR = HERE / "amendments/2026-12-20/routing_051_repair_rebind.json"


def integration_pins():
    return json.loads(REPAIR.read_text(encoding="utf-8"))["previous_pins"]


def integration_tasks():
    from tests.validation.test_routing_release_skill_rebind_amendment import freeze

    record = freeze.read(REPAIR)
    saved = freeze.read(HERE / record["retired"]["tasks.json"])
    assert saved["digest"] == freeze.digest(saved["retired"]) == record["previous_pins"]["tasks_digest"]
    return saved["retired"]


def integration_routes():
    return integration_tasks()["routes"]
