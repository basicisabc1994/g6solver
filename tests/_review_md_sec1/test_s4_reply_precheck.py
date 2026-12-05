"""S-4: the pre-dialog check of a retained question decides as the reply's own admission decides.

``g6.mcp.behaviour._shared`` calls ``cloud_consent.refuse_unshared``, which has no way to switch the model-send
exemption off, so it passes sources the reply and the dialog transport then withhold (``calling_client=False``).
Offline: no dialog, nothing is sent.
"""
import pytest

from g6.core import cloud_consent as policy
from g6.core import llm


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})


def test_the_question_precheck_refuses_what_the_reply_admission_refuses(tmp_path):
    from g6.mcp import behaviour

    provider = 'openai:codex'
    root = tmp_path / 'workspace'
    repo = root / 'repository'
    repo.mkdir(parents=True)
    retained = policy.Source.text(policy.repository_source(repo), 'saved-review', 'synthetic retained review')
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (root,)
        policy.client_repository(repo)
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):      # what the reply and the dialog are held to
            with policy.admission(provider, (retained,), policy.sha256('reply'), calling_client=False):
                pytest.fail('a retained source was released with no grant')
        with pytest.raises(behaviour.bq.CandidateRefused):            # so nothing may be recorded or spent first
            behaviour._shared((retained,))
