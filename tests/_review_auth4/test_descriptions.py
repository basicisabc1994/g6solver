"""Check repair 3's store-consultation sentence against the actual default-digest path."""
import json
from pathlib import Path

from g6.harness import authority
from g6.workforce import receipt_store
from tests.harness.test_investigation_authority import record


def prepare_admitted(monkeypatch, **digests):
    entry = {'class': 'symptom', 'false_alarms': 1, 'n': 60, 'wilson_95_upper': .09,
             'calibration_digest': 'a' * 64, 'date': '2026-11-29'}
    monkeypatch.setattr(Path, 'read_text', lambda *args, **kwargs: json.dumps([entry]))
    seen = []

    def matched(receipt, *, artifact_digest):
        seen.append((receipt, artifact_digest))
        return receipt_store.MATCHED, {}

    monkeypatch.setattr(receipt_store, 'check', matched)
    result = authority.prepare({'results': [{'requirement_id': 'R1', 'result': record()}], **digests}, ['R1'])
    assert result[0]['disposition'] == 'positive'  # It really is an admitted, valid supporting result.
    return seen


def test_every_admitted_result_sentence_covers_the_default_digest_path(monkeypatch):
    seen = prepare_admitted(monkeypatch)
    words = ' '.join(authority.__doc__.split())
    assert 'receipts of every admitted result' not in words or seen, (
        'The docstring says every admitted result is asked about, but no receipt_store.check call occurred', seen)


def test_store_consultation_control_with_both_run_digests(monkeypatch):
    seen = prepare_admitted(monkeypatch, base_digest='b' * 64, patch_digest='d' * 64)
    assert seen == [('base-receipt', 'b' * 64), ('patch-receipt', 'd' * 64)]
