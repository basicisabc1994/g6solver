"""CI regressions: refusal envelopes, execution signals and frozen mission replies."""

import pytest

from g6.harness import outcome_history, verification_templates

@pytest.mark.parametrize('signal', outcome_history.LETS_THROUGH)
def test_retained_template_reader_lets_execution_signals_through(monkeypatch, signal):
    def interrupted(*args, **kwargs):
        raise signal('execution ended')

    monkeypatch.setattr(verification_templates.TemplateInstance, 'model_validate', interrupted)
    with pytest.raises(signal):
        outcome_history._judged_its_own_way({})


