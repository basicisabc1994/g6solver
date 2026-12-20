# SPDX-License-Identifier: Apache-2.0
"""The 2026-11-27 rebind for the 0.3.0 using-g6 update is an amendment on record: it says why and when, before any
arm, pins what frozen.json pins, keeps what it replaced beside it, rebinds the review and every-route digests the
update moves, as they stand, and changes no other route, no task and no bar."""
from __future__ import annotations

# restated (lead ruling, 0.5.1): historical amendments check their retained 0.5.0 snapshot;
# test_routing_051_repair_amendment checks the current route bytes and pins exactly.
from tests.validation.routing_history import integration_pins, integration_routes

import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[2] / "validation" / "routing"
spec = importlib.util.spec_from_file_location("routing_release_skill_rebind_amendment_run", HERE / "run.py")
run = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = run
spec.loader.exec_module(run)
freeze = run.freeze
RECORD = HERE / "amendments" / "2026-11-27" / "routing_release_skill_rebind.json"
REASON = ("the 0.3.0 using-g6 update (the Stop hook's default review, the change map as a lead, the operating-system "
          "boundary and the Windows git grants) rewrites the review route's text and the root skill outside the routes; "
          "no session has run; re-frozen before any arm")
#: The amendment before it: the list this one retired is the one that amendment froze.
EARLIER = HERE / "amendments" / "2026-11-27" / "routing_workflow_rebind.json"
REBOUND = {"review", run.EVERY_ROUTE}
# The semantic guidance amendment retired the list this release amendment froze.
SEMANTIC = HERE / "amendments" / "2026-11-29" / "routing_semantic_select_rebind.json"
CONSENT_DISCOVER = HERE / "amendments/2026-12-05/routing_consent_discover_rebind.json"
EVERY_ROUTE_REBIND = HERE / "amendments/2026-12-05/routing_every_route_rebind.json"
INTEGRATION_050 = HERE / "amendments/2026-12-06/routing_050_integration_rebind.json"
REPAIR = HERE / "amendments" / "2026-11-30" / "routing_semantic_select_repair1.json"


def test_the_rebind_is_recorded_before_any_arm_with_its_reason():
    record = freeze.read(RECORD)
    assert record["date"] == "2026-11-27" and record["before_any_arm"] is True and record["reason"] == REASON
    assert "lead ruling" in record["ruling"]
    later = freeze.read(SEMANTIC)
    assert record["pins"] == later["previous_pins"]
    repair = freeze.read(REPAIR)
    assert later["pins"] == repair["previous_pins"]
    rebind = freeze.read(CONSENT_DISCOVER)
    assert repair["pins"] == rebind["previous_pins"]
    latest = freeze.read(EVERY_ROUTE_REBIND)
    assert rebind["pins"] == latest["previous_pins"]
    newest = freeze.read(INTEGRATION_050)
    assert latest["pins"] == newest["previous_pins"]
    assert newest["pins"] == integration_pins()
    assert later["pins"]["bars_digest"] == record["pins"]["bars_digest"]
    previous = freeze.read(HERE / later["retired"]["tasks.json"])
    assert previous["digest"] == freeze.digest(previous["retired"]) == record["pins"]["tasks_digest"]
    retired_pins = freeze.read(HERE / later["retired"]["frozen.json"])
    assert retired_pins["retired"] == record["pins"]
    assert later["reason"] in previous["reason"] and later["reason"] in retired_pins["reason"]
    latest = freeze.read(HERE / repair["retired"]["tasks.json"])["retired"]
    assert freeze.digest(latest) == later["pins"]["tasks_digest"]
    assert set(later["routes"]) == {"select"}
    assert later["routes"]["select"] == {
        "before": previous["retired"]["routes"]["select"], "after": repair["routes"]["select"]["before"]}
    assert latest == {**previous["retired"], "routes": {
        **previous["retired"]["routes"], "select": later["routes"]["select"]["after"]}}
    assert record["previous_pins"] == freeze.read(EARLIER)["pins"]
    assert record["pins"]["bars_digest"] == record["previous_pins"]["bars_digest"]       # no bar changes


def test_what_it_replaced_is_kept_beside_it_with_the_reason():
    record = freeze.read(RECORD)
    tasks = freeze.read(HERE / record["retired"]["tasks.json"])
    pins = freeze.read(HERE / record["retired"]["frozen.json"])
    assert pins["retired"] == record["previous_pins"] and REASON in pins["reason"]
    assert tasks["digest"] == record["previous_pins"]["tasks_digest"] == freeze.digest(tasks["retired"])
    assert REASON in tasks["reason"]


def test_only_the_review_and_every_route_digests_are_rebound_as_they_stand_and_no_task_changed():
    record = freeze.read(RECORD)
    now = freeze.read(HERE / freeze.read(SEMANTIC)["retired"]["tasks.json"])["retired"]
    before = freeze.read(HERE / record["retired"]["tasks.json"])["retired"]
    assert freeze.digest(now) == record["pins"]["tasks_digest"]
    assert now["routes"] == {**integration_routes(),
                             **{route: row["before"] for route, row in freeze.read(INTEGRATION_050)["routes"].items()},
                             **{route: row["before"] for route, row in freeze.read(EVERY_ROUTE_REBIND)["routes"].items()},
                             **{route: row["before"] for route, row in freeze.read(CONSENT_DISCOVER)["routes"].items()},
                             "select": freeze.read(SEMANTIC)["routes"]["select"]["before"]}
    assert set(record["routes"]) == REBOUND
    for route in REBOUND:
        assert record["routes"][route] == {"before": before["routes"][route], "after": now["routes"][route]}
        assert record["routes"][route]["before"] != record["routes"][route]["after"]
    assert {route: found for route, found in now["routes"].items() if route not in REBOUND} == \
        {route: found for route, found in before["routes"].items() if route not in REBOUND}
    assert now["tasks"] == before["tasks"]
