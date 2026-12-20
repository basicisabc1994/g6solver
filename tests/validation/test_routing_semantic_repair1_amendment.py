# SPDX-License-Identifier: Apache-2.0
"""S-6 rebinds only select and preserves the full frozen development task list."""

# restated (lead ruling, 0.5.1): historical amendments check their retained 0.5.0 snapshot;
# test_routing_051_repair_amendment checks the current route bytes and pins exactly.
from tests.validation.routing_history import integration_pins
from tests.validation.test_routing_release_skill_rebind_amendment import HERE, freeze


def test_repair1_rebinds_only_select_and_retains_every_task_and_bar():
    record = freeze.read(HERE / 'amendments/2026-11-30/routing_semantic_select_repair1.json')
    previous = freeze.read(HERE / 'amendments/2026-11-29/routing_semantic_select_rebind.json')
    assert record['date'] == '2026-11-30' and 'calls no model' in record['reason']
    assert record['previous_pins'] == previous['pins']
    rebind = freeze.read(HERE / 'amendments/2026-12-05/routing_consent_discover_rebind.json')
    assert record['pins'] == rebind['previous_pins']
    latest = freeze.read(HERE / 'amendments/2026-12-05/routing_every_route_rebind.json')
    assert rebind['pins'] == latest['previous_pins']
    newest = freeze.read(HERE / 'amendments/2026-12-06/routing_050_integration_rebind.json')
    assert latest['pins'] == newest['previous_pins']
    assert newest['pins'] == integration_pins()
    assert record['pins']['bars_digest'] == previous['pins']['bars_digest']
    before = freeze.read(HERE / record['retired']['tasks.json'])
    assert before['digest'] == freeze.digest(before['retired']) == previous['pins']['tasks_digest']
    assert freeze.read(HERE / record['retired']['frozen.json'])['retired'] == previous['pins']
    after = freeze.read(HERE / rebind['retired']['tasks.json'])['retired']
    assert freeze.digest(after) == record['pins']['tasks_digest']
    assert set(record['routes']) == {'select'}
    assert record['routes']['select'] == {'before': before['retired']['routes']['select'],
                                          'after': newest['routes']['select']['before']}
    assert after == {**before['retired'], 'routes': {**before['retired']['routes'],
                                                    'select': record['routes']['select']['after']}}
