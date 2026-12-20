# SPDX-License-Identifier: Apache-2.0
"""The 2026-12-06 amendment (proposed for lead review) rebinds only the digests the 0.5.0 lanes moved, and keeps the
trial: every task and bar as it was."""

# restated (lead ruling, 0.5.1): historical amendments check their retained 0.5.0 snapshot;
# test_routing_051_repair_amendment checks the current route bytes and pins exactly.
from tests.validation.routing_history import integration_pins, integration_routes, integration_tasks
from tests.validation.test_routing_release_skill_rebind_amendment import HERE, run, freeze


RECORD = HERE / 'amendments/2026-12-06/routing_050_integration_rebind.json'
PREVIOUS = HERE / 'amendments/2026-12-05/routing_every_route_rebind.json'
MOVED = {'discover', 'mission', 'review', 'rules', 'select', 'workflow', run.EVERY_ROUTE}


def test_rebind_pins_chain_to_the_second_december_5_amendment_and_keep_the_bars():
    record, previous = freeze.read(RECORD), freeze.read(PREVIOUS)
    assert record['date'] == '2026-12-06'
    assert 'No model session was run' in record['reason'] and 'Proposed for lead review' in record['reason']
    assert record['previous_pins'] == previous['pins']
    assert record['pins'] == integration_pins()
    assert record['pins']['bars_digest'] == previous['pins']['bars_digest']
    assert any('2026-12-05' in ruling and 'unchanged' in ruling for ruling in record['rulings'])
    assert any('S-1' in ruling and 'owner decides' in ruling for ruling in record['rulings'])
    run.load_gates()


def test_rebind_keeps_the_retired_list_and_pins_with_the_reason():
    record = freeze.read(RECORD)
    for name, value in (('tasks.json', record['previous_pins']['tasks_digest']),
                        ('frozen.json', freeze.digest(record['previous_pins']))):
        retired = freeze.read(HERE / record['retired'][name])
        assert retired['digest'] == freeze.digest(retired['retired']) == value
        assert record['reason'] == retired['reason']
        assert record['retired'][name] == f'{name[:-5]}.retired-{value[:12]}.json'
    assert freeze.read(HERE / record['retired']['frozen.json'])['retired'] == record['previous_pins']


def test_only_moved_digests_are_rebound_and_every_task_is_unchanged():
    record = freeze.read(RECORD)
    before = freeze.read(HERE / record['retired']['tasks.json'])['retired']
    current = integration_routes()
    moved = {route for route in before['routes'] if before['routes'][route] != current[route]}
    assert set(record['routes']) == moved == MOVED
    for route in moved:
        assert record['routes'][route] == {'before': before['routes'][route], 'after': current[route]}
    after = integration_tasks()
    assert after == {**before, 'routes': {**before['routes'],
                                        **{route: row['after'] for route, row in record['routes'].items()}}}
    assert after['routes'] == current
    assert {**run.load_tasks(), 'routes': after['routes']} == after
