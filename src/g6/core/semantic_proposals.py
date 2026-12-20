# SPDX-License-Identifier: Apache-2.0
"""One guarded, bounded completion for non-authoritative semantic proposals (``g6_select``'s ``rerank="model"``).

Only the explicit payload is rendered: never repository context, exceptions or caller state. The caller is the
person's configured model through G6's consent-guarded factory (``consent_callers.provider_from_env``: by default the
calling host's own sign-in), so the send takes the same admission every guarded send takes. Before sending, the
admission that send would get, and the admission the reply carrying its sources would then get, are read from the
sharing state as last written (``_admitted``): advice that either would refuse is not sent, so a refused optional
send never withholds or taints the local answer. A provider failure leaves the caller's deterministic work intact.
"""
from __future__ import annotations

import json
import os
from typing import Any

from g6.core.decoder_limits import json_value as _decode_json
from g6.core import cloud_consent as cloud, consent_callers, llm
from g6.core.consent_declarations import contract, model_sources
from g6.core.model_calls import counting

MAX_TOKENS = 2048
MAX_REPLY_BYTES = 32 * 1024
TIMEOUT_S = 15
CONSENT_WITHHELD = "consent withheld: the send, or the reply carrying it, is not shared with this model; lexical order"


def _one_call(caller):
    # The factory's empty-answer retries are inappropriate for optional advice.
    while isinstance(caller, llm.EmptyRetry):
        caller = caller._inner
    if isinstance(caller, llm.NoModel):
        return caller
    if isinstance(caller, llm.AnthropicCaller):
        # The SDK's native client keeps its recipient; disable retries/fallbacks
        # and give each request the same finite timeout as the HTTP/host callers.
        caller._client = caller._get_client().with_options(timeout=TIMEOUT_S, max_retries=0)
        caller.fallbacks = False
    elif hasattr(caller, "timeout"):
        caller.timeout = min(caller.timeout, TIMEOUT_S)
    elif not isinstance(caller, (llm.FakeLLM, llm.UnusableModel, llm._NoKey)):
        raise llm.LLMError("optional proposals need a caller with a bounded timeout")
    return consent_callers.guard(caller)


def _admitted(caller, declared) -> bool:
    """Whether the guarded send of ``caller`` and then the reply that carries its sources would both be admitted.

    The send's sources are what its admission computes (``model_sources`` with the request's carried origins); only a
    caller G6 runs in process (``FakeLLM``) takes no admission and adds only ``declared``; every other caller, a
    watched host included, is taken to be admitted. The send is checked as ``_Consent.complete`` and
    ``host_admission`` admit it (``calling_client``); the reply as the MCP transport admits it (never
    ``calling_client``; the request's own supplied inputs), and only for the sources the send adds. Read-only: the
    sharing state as last written, nothing recorded. A revocation between this read and the send is still refused by
    the send's own admission."""
    to = consent_callers.destination(caller)
    admitted_send = consent_callers.caller_kind(caller) not in ("process", "no-send")
    if admitted_send:
        refs = cloud.boundary_sources(model_sources(), carried=cloud.prompt_sources()) or (cloud.UNKNOWN,)
    else:
        refs = cloud.boundary_sources(declared)
    decisions = cloud._written()
    if admitted_send and not to.local:
        if to.provider == "cloud:unknown" or not all(
                cloud._basis(decisions, to.provider, source, (), True) for source in refs):
            return False
    capture = cloud.calling_capture()
    if capture is None or capture.client is None:
        return True                     # no MCP reply to admit: a direct Python call returns to its own caller
    client = capture.client[0]
    if client == "cloud:unknown":
        added = set(refs) - set(cloud.prompt_sources())
        return not added
    supplied = tuple(capture.supplied)
    carried = set(cloud.prompt_sources())
    return all(cloud._basis(decisions, client, source, supplied, False) for source in refs if source not in carried)


def model_json(payload: dict[str, Any], system: str, *, enabled: bool = True,
               disabled_reason: str = "not requested", auto: bool = False,
               auto_reason: str = 'skipped: rerank=auto stays lexical until consent can be checked without '
                                  'acting; rerank="model" asks the person\'s model') -> tuple[dict | None, dict]:
    """JSON object or a skipped step. Reasons never echo a provider's private error."""
    step: dict[str, Any] = {"ran": False, "why": disabled_reason, "model_calls": 0}
    if not enabled:
        return None, step
    if os.environ.get("G6_DISABLE_LLM"):
        step["why"] = "disabled by G6_DISABLE_LLM"
        return None, step
    if auto:
        step["why"] = auto_reason
        return None, step
    try:
        caller = consent_callers.provider_from_env()
        while isinstance(caller, llm.EmptyRetry):
            caller = caller._inner
        if isinstance(caller, llm.NoModel):
            step["why"] = "no model configured; lexical order"
            return None, step
        # The model's name is a fact about the host, which a selection reply never says.
        sources = contract("client_request").sources(payload)
        caller = _one_call(caller)
        with cloud.request_sources(sources):
            if not _admitted(caller, sources):
                step["why"] = CONSENT_WITHHELD
                return None, step
            with counting() as sent:
                try:
                    text = caller.complete(system, json.dumps(payload, ensure_ascii=True), max_tokens=MAX_TOKENS)
                finally:
                    step["model_calls"] = sent()
    except Exception as exc:  # Optional advice never prevents the local answer.
        if cloud.REQUIRED in str(exc) or cloud.STATE_UNAVAILABLE in str(exc):
            step["why"] = CONSENT_WITHHELD
        elif "G6_E_LLM_DISABLED" in str(exc):
            step["why"] = "disabled by G6_DISABLE_LLM"
        elif "G6_E_LLM_TIMEOUT" in str(exc) or isinstance(exc, TimeoutError):
            step["why"] = f"model timeout (configured bound: {TIMEOUT_S} s); lexical order"
        else:
            step["why"] = "model failed; lexical order"
        return None, step
    try:
        if not isinstance(text, str) or len(text) > MAX_REPLY_BYTES or len(text.encode("utf-8")) > MAX_REPLY_BYTES:
            raise ValueError("reply size")
        value = _decode_json(text)
        if not isinstance(value, dict):
            raise ValueError("reply shape")
    except (ValueError, TypeError, RecursionError, MemoryError, UnicodeError):
        step["why"] = "model reply unreadable; lexical order"
        return None, step
    step.update(ran=True, why="one model proposal; advice only")
    return value, step
