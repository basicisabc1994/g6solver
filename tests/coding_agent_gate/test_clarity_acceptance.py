# SPDX-License-Identifier: Apache-2.0
"""Rule 1 W1/W2/W3: correctly receipted passing evidence retains the base pass floor."""
import subprocess
import sys
from pathlib import Path
import runpy
from types import ModuleType

import pytest

from g6.coding_agent_gate import CodingAgentGateBlock, CodingAgentGateInput
_fixtures = runpy.run_path(str(Path(__file__).with_name('test_receipt_evidence.py')))
ARTIFACT, TASK, _item, _receipt = (_fixtures[name] for name in ('ARTIFACT', 'TASK', '_item', '_receipt'))


@pytest.mark.parametrize('rule', ['W1-verdict', 'W2-item-report', 'W3-references'])
def test_rule1_receipted_success_keeps_base_verdict_and_accept_words(tmp_path, monkeypatch, rule):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    ident = _receipt()
    data = CodingAgentGateInput(**TASK, evidence=[_item(ident)])
    block = CodingAgentGateBlock(receipt_artifact_digest=ARTIFACT)
    actual = block.infer(data).unwrap()
    base = ModuleType('clarity_base_gate')
    monkeypatch.setitem(sys.modules, base.__name__, base)
    source = subprocess.check_output(['git', 'show', '2d9a37f6:src/g6/coding_agent_gate/gate.py']).decode('utf-8')
    exec(compile(source, '<2d9a37f6 gate>', 'exec'), vars(base))
    import g6.coding_agent_gate.coding_agent_gate_block as adapter
    with monkeypatch.context() as old:
        old.setattr(adapter, 'verify_answer', lambda *args, repo_root=None, **kwargs:
                    base.verify_answer(*args, **kwargs))
        expected = block.infer(data).unwrap()
    for field in ('verdict', 'completion_state', 'evidence_basis', 'findings'):
        assert actual[field] == expected[field], (rule, field)
    assert actual['warning_card']['code'] == expected['warning_card']['code'] == 'G6_E_CODING_AGENT_GATE_PASS'
    assert actual['verdict'] == 'pass'
    assert actual['completion_state'] == 'qualified-draft'
    assert actual['evidence_status'] == 'observed_by_g6'
    assert actual['evidence_counted'][0]['report'].startswith('G6 observed the test run:')
    assert 'G6 did not run it' not in actual['evidence_counted'][0]['report']
    # Receipt refs are store IDs, so an explicit root must not reinterpret them as paths.
    rooted = block.infer(data.model_copy(update={'repo_root': str(tmp_path)})).unwrap()
    assert rooted['verdict'] == 'pass'
    assert rooted['findings'] == []
