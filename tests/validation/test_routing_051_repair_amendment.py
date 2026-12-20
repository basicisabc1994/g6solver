# SPDX-License-Identifier: Apache-2.0
"""One 0.5.1 amendment rebinds current inputs without changing any task or bar."""
from tests.validation.routing_history import REPAIR, integration_tasks
from tests.validation.test_routing_release_skill_rebind_amendment import HERE, freeze, run


def test_repair_keeps_tasks_bars_retirements_and_chain():
    record = freeze.read(REPAIR)
    previous = freeze.read(HERE / "amendments/2026-12-06/routing_050_integration_rebind.json")
    assert record["date"] == "2026-12-20" and record["before_any_arm"] is True
    assert record["previous_pins"] == previous["pins"]
    assert record["pins"] == freeze.read(run.PINS)
    assert record["pins"]["bars_digest"] == previous["pins"]["bars_digest"]
    before, after = integration_tasks(), run.load_tasks()
    assert {key: value for key, value in after.items() if key != "routes"} == {
        key: value for key, value in before.items() if key != "routes"}
    assert after["routes"] == run.route_digests()
    moved = {key for key in after["routes"] if before["routes"][key] != after["routes"][key]}
    assert moved == set(record["routes"]) == {"abstraction", "discover", "improve", "mission", "review", "select",
                                            run.EVERY_ROUTE}
    for key in moved:
        assert record["routes"][key] == {"before": before["routes"][key], "after": after["routes"][key]}
    for name in ("tasks.json", "frozen.json"):
        saved = freeze.read(HERE / record["retired"][name])
        assert saved["digest"] == freeze.digest(saved["retired"])
        assert saved["reason"] == record["reason"]
    assert freeze.read(HERE / record["retired"]["frozen.json"])["retired"] == previous["pins"]
    assert "No model session was run" in record["reason"]
    run.load_gates()
