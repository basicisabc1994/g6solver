# SPDX-License-Identifier: Apache-2.0
"""The 2026-11-26 rebind for the learn route is an amendment on record: it says why and when, before any arm, pins
what frozen.json pins, keeps what it replaced beside it, binds the learn route merge 5 adds and the every-route digest
it moves, as they stand, and changes no other route, no task and no bar."""
from __future__ import annotations

# restated (lead ruling, 0.5.1): historical amendments check their retained 0.5.0 snapshot;
# test_routing_051_repair_amendment checks the current route bytes and pins exactly.
from tests.validation.routing_history import integration_routes

import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[2] / "validation" / "routing"
spec = importlib.util.spec_from_file_location("routing_learn_rebind_amendment_run", HERE / "run.py")
run = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = run
spec.loader.exec_module(run)
freeze = run.freeze
RECORD = HERE / "amendments" / "2026-11-26" / "routing_learn_rebind.json"
REASON = ("merge 5 (claude/distill-reach-fu-3) adds the learn route to the using-g6 skill; no session has run; "
          "re-frozen before any arm")
#: The amendment before it: the list this one retired is the one that amendment froze.
EARLIER = HERE / "amendments" / "2026-11-26" / "routing_review_rebind.json"
REBOUND = {"learn", run.EVERY_ROUTE}
#: The amendment that followed it (the learn route's development tasks): it retired what this one froze, so this
#: one's pins and task list are read from there (tests/validation/test_routing_learn_development_amendment.py).
LATER = HERE / "amendments" / "2026-11-26" / "routing_learn_development_tasks.json"
#: The 2026-11-26 question rebind (tests/validation/test_routing_question_rebind_amendment.py): it moves the
#: question route's digest, so what stood before it is read from its record.
QUESTION = HERE / "amendments" / "2026-11-26" / "routing_question_rebind.json"
#: The 2026-11-26 workflow rebind (tests/validation/test_routing_workflow_rebind_amendment.py): it moves the
#: workflow route's digest, so what stood before it is read from its record.
WORKFLOW = HERE / "amendments" / "2026-11-26" / "routing_workflow_rebind.json"
#: The 2026-11-27 review rebind (tests/validation/test_routing_review_rebind_2026_11_27_amendment.py): it moves
#: the review route's digest again, so what stood before it is read from its record.
REVIEW27 = HERE / "amendments" / "2026-11-27" / "routing_review_rebind.json"
#: The 2026-11-27 release-skill rebind (tests/validation/test_routing_release_skill_rebind_amendment.py): it
#: moves the review and every-route digests, so what stood before it is read from its record.
RELEASE = HERE / "amendments" / "2026-11-27" / "routing_release_skill_rebind.json"


# Later semantic guidance changes only select; historical amendments bind its earlier digest.
SEMANTIC = HERE / "amendments" / "2026-11-29" / "routing_semantic_select_rebind.json"
CONSENT_DISCOVER = HERE / "amendments/2026-12-05/routing_consent_discover_rebind.json"
EVERY_ROUTE_REBIND = HERE / "amendments/2026-12-05/routing_every_route_rebind.json"
INTEGRATION_050 = HERE / "amendments/2026-12-06/routing_050_integration_rebind.json"


def _before_semantic() -> dict:
    return {**integration_routes(),
            **{route: row["before"] for route, row in freeze.read(INTEGRATION_050)["routes"].items()},
            **{route: row["before"] for route, row in freeze.read(EVERY_ROUTE_REBIND)["routes"].items()},
            **{route: row["before"] for route, row in freeze.read(CONSENT_DISCOVER)["routes"].items()},
            "select": freeze.read(SEMANTIC)["routes"]["select"]["before"]}


def _before_question() -> dict:
    """Every route's digest as it stands, the question and workflow routes' as they stood before their 2026-11-26
    rebinds."""
    return {**_before_semantic(), "question": freeze.read(QUESTION)["routes"]["question"]["before"],
            "workflow": freeze.read(WORKFLOW)["routes"]["workflow"]["before"],
            "review": freeze.read(REVIEW27)["routes"]["review"]["before"],
            run.EVERY_ROUTE: freeze.read(RELEASE)["routes"][run.EVERY_ROUTE]["before"]}


def test_the_rebind_is_recorded_before_any_arm_with_its_reason():
    record = freeze.read(RECORD)
    assert record["date"] == "2026-11-26" and record["before_any_arm"] is True and record["reason"] == REASON
    assert "lead ruling" in record["ruling"]
    assert record["pins"] == freeze.read(LATER)["previous_pins"]
    assert record["previous_pins"] == freeze.read(EARLIER)["pins"]
    assert record["pins"]["bars_digest"] == record["previous_pins"]["bars_digest"]       # no bar changes


def test_what_it_replaced_is_kept_beside_it_with_the_reason():
    record = freeze.read(RECORD)
    tasks = freeze.read(HERE / record["retired"]["tasks.json"])
    pins = freeze.read(HERE / record["retired"]["frozen.json"])
    assert pins["retired"] == record["previous_pins"] and REASON in pins["reason"]
    assert tasks["digest"] == record["previous_pins"]["tasks_digest"] == freeze.digest(tasks["retired"])
    assert REASON in tasks["reason"]


def test_only_the_learn_and_every_route_digests_are_bound_as_they_stand_and_no_task_changed():
    record = freeze.read(RECORD)
    now = freeze.read(HERE / freeze.read(LATER)["retired"]["tasks.json"])["retired"]     # the list as it froze it
    before = freeze.read(HERE / record["retired"]["tasks.json"])["retired"]
    assert freeze.digest(now) == record["pins"]["tasks_digest"]
    assert now["routes"] == _before_question()
    assert set(record["routes"]) == REBOUND
    assert record["routes"]["learn"] == {"before": None, "after": now["routes"]["learn"]} and "learn" not in \
        before["routes"]
    every = record["routes"][run.EVERY_ROUTE]
    assert every == {"before": before["routes"][run.EVERY_ROUTE], "after": now["routes"][run.EVERY_ROUTE]}
    assert every["before"] != every["after"]
    assert {route: found for route, found in now["routes"].items() if route not in REBOUND} == \
        {route: found for route, found in before["routes"].items() if route not in REBOUND}
    assert now["routes"]["review"] == freeze.read(EARLIER)["routes"]["review"]["after"]   # the review rebind holds
    assert now["tasks"] == before["tasks"]
