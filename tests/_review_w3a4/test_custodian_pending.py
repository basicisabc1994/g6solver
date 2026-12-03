"""Disk integration proposed from source review; NOT run after the sandbox denial.

This is a suspected counterexample, not a reproduced review finding.
"""
import pytest

from g6.harness import memory_manifest as mm
from tests._review_w3a3.test_w3a3_custodian import (
    A, N8_LIMIT, Dying, at_removed, bundle, custodian, policy,
)


def test_n8_emptying_removal_next_chain_has_the_documented_status(custodian):
    custodian.restore(bundle({'evidence/checks/a.py': b'first check'}))
    with pytest.raises(SystemExit):
        custodian.remove([A], [A.entry_id], boundary=Dying(custodian.boundary, at_removed))
    assert custodian.manifests()[-1]['moment'] == 'after'
    assert not any(e.kind == 'memory_removed' for e in custodian.record.events())
    rebuilt = custodian.anchor()
    assert rebuilt.sha256 == custodian.manifests()[-1]['manifest_sha256']
    # N8's literal promise: 'the next chain is valid'. Expected source result is empty.
    # LEAD NOTE 2026-12-02 (ruling R4-2): the sentence names the empty-store case
    assert mm.chain(rebuilt, mm.snapshot(custodian.scope)).status == 'empty'
    assert N8_LIMIT in policy()
