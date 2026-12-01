"""A ToolSession's second observation must retain the launch's identity."""
from g6.core import cloud_consent as cloud, host_models
from g6.core.consent_callers import CallerWrapper
from g6.core.llm import LLMError
from g6.harness.completion_loop import ToolSession
from g6.metaharness.loop import _Counted, _Requests
from g6.self_maintenance import usage


def test_session_reader_interruption_bars_the_actual_launch(review_host, monkeypatch, consented_provider_fakes,
                                                            accepted_cloud_dialog):
    root, launches = review_host
    # Enroll the synthetic tool session independently of its source grants.
    monkeypatch.setattr(host_models.key_file, "read", lambda: {"G6_LLM_PROVIDER": "claude_code"})
    session = ToolSession()
    usage.read_stops(session)
    original = host_models._result
    reads = 0
    interrupted = False

    def read(printed):
        nonlocal reads, interrupted
        reads += 1
        # Owned observation and the native reply have succeeded; ToolSession.run
        # now invokes its watched reply after _launch has released the record.
        if len(launches) == 1 and reads == 3:
            interrupted = True
            raise KeyboardInterrupt("transient second-observation failure")
        return original(printed)

    monkeypatch.setattr(host_models, "_result", read)

    class Caller(CallerWrapper):     # a domain's own caller, delegating through G6's published wrapper contract
        def complete(self, system, user, **kwargs):
            return self.inner.run(user, root, root, 1)

    for scope in (cloud.repository_source(root), "agent_environment"):   # what a scout session's run sends
        accepted_cloud_dialog(scope, "anthropic:claude_code", text="synthetic scout request")
    meter = _Requests()
    caller = _Counted(Caller(session), meter)
    errors = []
    for _ in range(2):
        try:
            caller.complete("system", "identical request")
        except LLMError as error:
            errors.append(str(error))
    if interrupted:
        assert errors and "G6_E_LOOP_HOST_UNKNOWN" in errors[0]
    # Removing the redundant read is also a valid repair: then no unknown was
    # observed, and two successful launches are permitted.
    assert len(launches) == (1 if interrupted else 2), (
        "unknown ToolSession inputs were launched again after their record was released"
    )
