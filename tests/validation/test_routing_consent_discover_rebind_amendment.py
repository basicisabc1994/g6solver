# SPDX-License-Identifier: Apache-2.0
"""The 0.4.0 rebind changes only consent and discover, preserving the frozen trial."""

# restated (lead ruling, 0.5.1): historical amendments check their retained 0.5.0 snapshot;
# test_routing_051_repair_amendment checks the current route bytes and pins exactly.
from tests.validation.routing_history import integration_pins, integration_routes
from tests.validation.test_routing_release_skill_rebind_amendment import HERE, run, freeze


RECORD = HERE / 'amendments/2026-12-05/routing_consent_discover_rebind.json'
PREVIOUS = HERE / 'amendments/2026-11-30/routing_semantic_select_repair1.json'
EVERY_ROUTE_REBIND = HERE / 'amendments/2026-12-05/routing_every_route_rebind.json'
INTEGRATION_050 = HERE / 'amendments/2026-12-06/routing_050_integration_rebind.json'


def test_rebind_pins_chain_to_repair1_and_keep_the_bars():
    record, previous = freeze.read(RECORD), freeze.read(PREVIOUS)
    assert record['date'] == '2026-12-05'
    assert 'No model session was run' in record['reason']
    assert record['previous_pins'] == previous['pins']
    latest = freeze.read(EVERY_ROUTE_REBIND)
    assert record['pins'] == latest['previous_pins']
    newest = freeze.read(INTEGRATION_050)
    assert latest['pins'] == newest['previous_pins']
    assert newest['pins'] == integration_pins()
    assert record['pins']['bars_digest'] == previous['pins']['bars_digest']
    run.load_gates()


def test_rebind_keeps_its_retired_list_and_pins_with_the_reason():
    record = freeze.read(RECORD)
    for name, value in (('tasks.json', record['previous_pins']['tasks_digest']),
                        ('frozen.json', freeze.digest(record['previous_pins']))):
        retired = freeze.read(HERE / record['retired'][name])
        assert retired['digest'] == freeze.digest(retired['retired']) == value
        assert record['reason'] == retired['reason']
        assert record['retired'][name] == f'{name[:-5]}.retired-{value[:12]}.json'
    assert freeze.read(HERE / record['retired']['frozen.json'])['retired'] == record['previous_pins']


def test_only_consent_and_discover_are_rebound_as_they_stand():
    record = freeze.read(RECORD)
    before = freeze.read(HERE / record['retired']['tasks.json'])['retired']
    current = {**integration_routes(),
               **{route: row['before'] for route, row in freeze.read(INTEGRATION_050)['routes'].items()},
               **{route: row['before'] for route, row in freeze.read(EVERY_ROUTE_REBIND)['routes'].items()}}
    assert set(record['routes']) == {'consent', 'discover'}
    for route in record['routes']:
        assert record['routes'][route] == {'before': before['routes'][route], 'after': current[route]}
        assert record['routes'][route]['before'] != record['routes'][route]['after']
    later = freeze.read(EVERY_ROUTE_REBIND)
    after = freeze.read(HERE / later['retired']['tasks.json'])['retired']
    assert freeze.digest(after) == record['pins']['tasks_digest']
    assert after == {**before, 'routes': {**before['routes'],
                                        **{route: row['after'] for route, row in record['routes'].items()}}}
    assert after['routes'][run.EVERY_ROUTE] == before['routes'][run.EVERY_ROUTE]
