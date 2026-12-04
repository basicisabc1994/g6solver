"""Candidate: supported caller wrappers must pass the investigator timeout to the sender.

The recording wrapper never delegates to the host. This measures timeout propagation,
not confinement, consent admission, a real send or a timed-out host.
"""
import json

import pytest
from g6.core import consent_callers as consent, keys
from g6.harness import completion_defaults as defaults, investigator as inv


@pytest.fixture(autouse=True)
def synthetic_settings(monkeypatch):
    monkeypatch.setattr(keys, 'read', lambda: {})


def exercise(tmp_path, monkeypatch, seconds):
    seen = []

    class RecordingWrapper(consent.CallerWrapper):
        def complete(self, *args):
            seen.append(self.inner.timeout)
            return json.dumps({'probes': []})

    backend = consent.ConsentCodex(timeout=600)
    wrapper = RecordingWrapper(backend)
    # Selection is isolated; this does not stand in for send-time admission.
    monkeypatch.setattr(defaults, '_enabled', lambda: True)
    monkeypatch.setattr(defaults.cloud, 'is_granted', lambda *args: True)
    with defaults.client_scope('anthropic:claude_code', str(tmp_path), 'add returns the sum'):
        factory = defaults.investigator_factory('openai:codex', wrapper)
        assert factory is not None
        family, session = factory.choose('claude')
        assert family == 'codex' and session.caller is wrapper
        request = inv.RoundRequest(workspace=tmp_path, base=tmp_path / 'base', patch=tmp_path / 'patch',
            issue='add returns the sum', diff='', instruction='plan', round=1, seconds=seconds,
            results=[], refused=[], change_map={}, grep=[], context_cuts={}, repo=tmp_path, data={})
        session.run(request)
    assert seen == [seconds], 'the sender retained its 600-second critic timeout'
    assert backend.timeout == 600


def test_investigator_reduces_supported_wrapped_sender_timeout(tmp_path, monkeypatch):
    exercise(tmp_path, monkeypatch, 10)


def test_control_wrapper_with_matching_sender_timeout(tmp_path, monkeypatch):
    exercise(tmp_path, monkeypatch, 600)
