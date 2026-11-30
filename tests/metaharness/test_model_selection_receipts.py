# SPDX-License-Identifier: Apache-2.0
"""Model evidence enrichment retains the release's external-text ownership."""
import pytest

from g6.core import cloud_consent as cloud
from g6.core.agent_guidance import is_external
from g6.core.external_data import external_value
from g6.metaharness.jobs import Jobs


@pytest.mark.parametrize('shape', ('scalar', 'list'))
@pytest.mark.parametrize('model_evidence', (False, True))
@pytest.mark.parametrize('detail', ('full', 'compact'))
def test_job_model_evidence_preserves_external_receipts(shape, model_evidence, detail):
    marker = 'EXTERNAL_RECEIPT_SAMPLE'
    jobs = Jobs()

    def operation():
        if model_evidence:
            cloud.current_capture().model_calls.append({
                'kind': 'model_selection', 'provider': 'codex', 'reason': 'calling_client',
                'available_hosts': ['codex'], 'status': 'attempted',
            })
        value = external_value({'evidence': marker if shape == 'scalar' else [marker]})
        return cloud.bind_output(value, ())

    try:
        pending = jobs.start(operation, compact=lambda value, ident: value)
        jobs.close()
        result = jobs.status(pending['job_id'], detail=detail)
        assert result['status'] == 'completed'
        evidence = result['result']['evidence']
        original = evidence[0] if isinstance(evidence, list) else evidence
        assert original == marker
        assert is_external(original), 'model evidence enrichment lost the producer external-text receipt'
        if model_evidence:
            assert evidence[-1]['kind'] == 'model_selection'
    finally:
        jobs.close()
