# SPDX-License-Identifier: Apache-2.0
"""Client-dialog grants and the last MCP reply boundary for cloud coding clients."""
from __future__ import annotations

from g6.core.decoder_limits import json_value as _decode_json

import json
import re
from copy import deepcopy
import contextvars
import inspect
from functools import partial, wraps
from typing import get_origin, get_type_hints
from typing import Any

import anyio

from g6.core import cloud_consent as policy
from g6.core.llm import LLMError
from g6.mcp.consent import request_consent

_PROVIDER = policy.PROVIDER_ID
_PUBLIC = object()
_MIDDLEWARE_FAILURE = object()
_INSIDE: contextvars.ContextVar[bool] = contextvars.ContextVar('g6_tool_body', default=False)


class MiddlewareFailure(Exception):
    """A middleware failure; the exception type alone grants no consent exemption."""


def _consent_failure() -> MiddlewareFailure:
    """Mint an own-consent failure without retaining the underlying diagnostic."""
    failure = MiddlewareFailure("consent middleware failed")
    failure._g6_consent_failure = _MIDDLEWARE_FAILURE
    return failure


def _is_consent_failure(error: Exception) -> bool:
    """Recognize the marker minted only at ConsentEgress's own failure boundary."""
    return isinstance(error, MiddlewareFailure) and getattr(error, '_g6_consent_failure', None) is _MIDDLEWARE_FAILURE


#: What to record once this call's reply reaches the client (``g6.mcp.repair.observed``), kept by the call's middleware.
_DELIVERY: contextvars.ContextVar[list | None] = contextvars.ContextVar('g6_reply_delivery', default=None)


def public_tool(fn):
    """Host-declared program instructions or opaque consent metadata, never source content."""
    fn._g6_public = _PUBLIC
    return fn


def _in_thread(fn, *args, **kwargs):
    """A synchronous tool body, in its worker thread. It starts only if it claimed its start while its call's
    connection was open (``g6.mcp.consent_transport.claim_start``, under that connection's lock), and its call was not
    cancelled. Python cannot stop a thread, so a body already started runs on; its caller is abandoned
    (``abandon_on_cancel``): the connection does not wait for it, and what it returns is never sent, admitted or
    counted."""
    from g6.mcp.consent_transport import claim_start
    claim_start()
    return fn(*args, **kwargs)


def _source_function(fn):
    """Capture provenance before FastMCP serialises/copies the returned object."""
    identity = object()
    public = getattr(fn, '_g6_public', None) is _PUBLIC
    from g6.core.consent_declarations import tool_declaration
    declaration = tool_declaration(fn)

    @wraps(fn)
    async def invoke(*args, **kwargs):
        capture = policy.current_capture()
        root = capture is not None and capture.expected_tool is identity and not _INSIDE.get()
        token = _INSIDE.set(True)
        try:
            bound = inspect.signature(fn).bind(*args, **kwargs)
            arguments = {k: v for k, v in bound.arguments.items() if k != 'ctx'}
            # Only supplied arguments cross this ingress. Defaults and any prose
            # the handler constructs keep G6 ownership.
            from g6.core.external_data import caller_echo
            for name in tuple(bound.arguments):
                if name != 'ctx':
                    bound.arguments[name] = caller_echo(bound.arguments[name])
            declared = declaration.sources(arguments) if declaration is not None else ()
            with policy.request_sources(declared):
                value = fn(*bound.args, **bound.kwargs) if inspect.iscoroutinefunction(fn) else await anyio.to_thread.run_sync(
                    partial(_in_thread, fn, *bound.args, **bound.kwargs), abandon_on_cancel=True)
                if inspect.isawaitable(value):
                    value = await value
            if root:
                from g6.core.ledger import digest
                try:
                    from g6.core.external_data import detached
                    value, refs, metadata = detached(value)
                    # Match the producer's receipt first, then enrich only the detached
                    # snapshot. Evidence must not discard a receipt or erase UNKNOWN.
                    if capture.model_calls and isinstance(value, dict):
                        for field in ('evidence', 'limits'):
                            prior = value.get(field)
                            value[field] = prior if isinstance(prior, list) else [prior] if prior else []
                        value['evidence'].extend(capture.model_calls)
                        value['limits'].append(
                            'The MCP client name is self-declared; model selection assumes same-user processes. '
                            'A process controlling the server environment, including its search path, can decide '
                            'which program runs. '
                            'Installation does not establish a working sign-in.')
                    # A refused reply gains its repair block (g6.mcp.repair: G6's own words, codes and templates)
                    # on the frozen snapshot, so the sources it carries are exactly the snapshot's.
                    repaired = _repaired(fn.__name__, arguments, value, capture)
                    from g6.core.agent_guidance import reply_for_agent
                    value = reply_for_agent(repaired)
                    # Keep all original source refs. Filtering gives no source a
                    # grant, and the ticket must bind the filtered bytes.
                    body = json.dumps(value, separators=(',', ':'), allow_nan=False)
                    content_hash = digest(value)
                except (TypeError, ValueError, RecursionError, MemoryError):
                    # Unsupported serialization cannot establish source authority.
                    refs, metadata, content_hash, body = (policy.UNKNOWN,), {}, '', ''
                if declaration is not None and refs != ():
                    producer = declaration.sources(arguments, payload=content_hash)
                    carried = (*(refs if refs is not None else ()), *capture.sources)
                    refs = policy.boundary_sources(producer, carried=carried,
                                                   inherit=bool(producer or carried))
                return_type = hints.get('return')
                if return_type is list or get_origin(return_type) is list:
                    metadata['empty_result'] = []
                capture.returned = body, content_hash, refs, public and refs is None, metadata
            return value
        finally:
            _INSIDE.reset(token)

    # Signature/types stay those of the original tool; *args/**kwargs are private.
    hints = get_type_hints(fn)
    signature = inspect.signature(fn)
    invoke.__signature__ = signature.replace(parameters=[p.replace(annotation=hints.get(p.name, p.annotation))
        for p in signature.parameters.values()], return_annotation=hints.get('return', signature.return_annotation))
    invoke.__annotations__ = hints
    invoke._g6_tool_identity = identity
    invoke._g6_declaration = declaration
    return invoke


def _repaired(tool, arguments, value, capture):
    """``value`` (a frozen snapshot) with its repair block when it is a refusal; the same object otherwise, or when
    the repair cannot be made: the block never changes whether or how a call is answered. The attempt is counted
    only once the reply reaches the client, after the consent decision (the call's middleware hands the count to the
    transport); a reply withheld for consent was never seen, so it is not counted."""
    from g6.mcp.repair import observed, suppress_declined_dialogs
    try:
        session = capture.client[1] if capture.client else None
        value, record = observed(tool, arguments, value, session)
        delivery = _DELIVERY.get()
        if delivery is None:
            record()
        else:
            delivery.append(record)
        if tool != 'g6_select':
            return value
        return suppress_declined_dialogs(value, session, capture.client[0] if capture.client else '')
    except Exception:  # noqa: BLE001
        return value


def input_refusal(tool: str, fields, *, arguments=None, session=None, records=None) -> dict:
    """An undeclared argument is refused before executing or admitting any source.

    Only published field names and G6's program text are returned; no argument value is read back. With ``records``
    (the call's middleware), the refusal's ``Record`` is kept there and counted on delivery; else at once.
    """
    from g6.core.guidance_builders import blocked_reply
    from g6.mcp.repair import observe, observed

    reply = blocked_reply('[G6_E_INPUT_VALIDATION] Undeclared tool argument; use only the declared arguments.')
    reply['code'] = 'G6_E_INPUT_VALIDATION'
    reply['missing'] = sorted(fields)
    if records is None:
        reply = observe(tool, arguments, reply, session)
    else:
        reply, record = observed(tool, arguments, reply, session)
        records.append(record)
    if reply.get('repair') is not None and reply['repair']['by'] == 'agent':
        reply['repair']['fill'] = sorted(fields)
    from g6.core.agent_guidance import reply_for_agent
    return reply_for_agent(reply)


def input_error_result(tool: str, fields, *, arguments=None, session=None, records=None):
    """G6's public validation envelope, retaining the MCP protocol's error status."""
    from fastmcp.tools.tool import ToolResult
    from mcp import types

    class InputErrorResult(ToolResult):
        def to_mcp_result(self):
            return types.CallToolResult(content=self.content, structuredContent=self.structured_content, isError=True)

    return InputErrorResult(structured_content=input_refusal(tool, fields, arguments=arguments, session=session,
                                                             records=records))


#: The MCP client names G6 knows, each with the provider its replies reach. Any other client is ``cloud:unknown``,
#: which no grant covers.
CLIENTS = {'claude-code': 'anthropic:claude_code', 'claude code': 'anthropic:claude_code',
           'codex': 'openai:codex', 'codex-mcp-client': 'openai:codex'}
#: G6's catalogue and selector (the owner's decision 1, 2026-11-16): built-in text. A reply of one of them to a client
#: G6 cannot name is marked as the reply to the client's own request (``requester``), so admission may send that
#: client back the exact bytes it supplied, unless the person revoked them, recording the disclosure; every other
#: source of the reply still needs what admission always needs, and ``cloud:unknown`` has no grant.
CATALOGUE_TOOLS = frozenset({'g6_select', 'g6_find', 'g6_describe', 'g6_components', 'g6_help'})


def client_provider(ctx: Any) -> str:
    try:
        name = ctx.session.client_params.clientInfo.name.strip().lower()
    except (AttributeError, RuntimeError, TypeError):
        return 'cloud:unknown'
    # Exact protocol names, never a caller-supplied provider argument or a substring match.
    return CLIENTS.get(name, 'cloud:unknown')


async def client_roots(session) -> tuple:
    """Only protocol-declared workspace roots, never a tool argument or process cwd."""
    from pathlib import Path
    from urllib.parse import urlsplit
    from urllib.request import url2pathname
    try:
        capabilities = session.client_params.capabilities
        if capabilities.roots is None:
            return ()
    except AttributeError:
        return ()
    result = await session.list_roots()
    roots = []
    for root in result.roots:
        uri = urlsplit(str(root.uri))
        if uri.scheme != 'file' or uri.netloc not in ('', 'localhost') or uri.query or uri.fragment:
            continue
        path = Path(url2pathname(uri.path))
        if path.is_absolute():
            roots.append(path)
    return tuple(roots)


def _provider_error(provider: str, *, revoking: bool = False) -> dict | None:
    if _PROVIDER.fullmatch(provider) or (revoking and provider == 'cloud:unknown'):
        return None
    message = ('Use a provider id of the form openai:codex, anthropic:claude_code, openai:api, '
               'anthropic:api, openrouter:api, or endpoint:<64 lowercase hex digits>.')
    capture = policy.calling_capture()
    own = capture.client[0] if capture is not None and capture.client is not None else ''
    if policy.canonical_provider(provider) == own:
        message += f' For this calling client, use {own}.'
    return {'status': 'invalid', 'code': 'G6_E_CLOUD_CONSENT_INPUT', 'message': message}


async def request_grant(ctx: Any, source: str, provider: str, *, description: str = '', label: str = '') -> dict:
    invalid = _provider_error(provider)
    if invalid:
        return invalid
    capture = policy.current_capture()
    scope = policy.source_id(source)
    review = re.fullmatch(r'review:[0-9a-f]{64}', scope) is not None
    if scope.startswith('review:') and (not review or provider not in ('openai:codex', 'anthropic:claude_code')):
        return {'status': 'invalid', 'code': 'G6_E_CLOUD_CONSENT_INPUT',
                'message': 'A repository review grant needs review:<repository hash> and a sign-in host provider.'}
    if scope == policy.SUSPENSION_SOURCE:
        return {'status': 'invalid', 'code': 'G6_E_CLOUD_CONSENT_INPUT',
                'message': 'This source identifier is reserved for automatic-sharing suspension and cannot be granted.'}
    from g6.mcp.repair import declined
    session = getattr(ctx, 'session', None)     # no client context: no dialog can open, and no session holds a decision
    negative = policy.unsaved_negative(scope, provider)
    unsaved = {'status': 'declined', 'code': policy.STATE_UNAVAILABLE,
               'message': policy.unsaved_suspension_words(provider, negative or 'decline')}
    if negative:
        if not policy.unsaved_suspension(provider) and policy.suspended(provider):
            unsaved['message'] = policy.half_saved_words(provider, negative)
        return unsaved
    previous = declined(session, scope, provider)
    if previous:
        return {'status': previous, 'code': policy.REQUIRED}
    allowed, revision = await anyio.to_thread.run_sync(policy.preview, scope, provider)
    if allowed:
        return {'status': 'granted', 'source': scope, 'provider': provider}
    supplied = capture.supplied if capture is not None else ()
    caption = label if label and policy.input_source(label) in supplied else (
        source if policy.input_source(source) in supplied else scope)
    description = ('Exact task input: ' + description if description and policy.input_source(description) == scope
                   and scope in supplied else '')
    shown_scope = scope
    if capture is not None and capture.client is not None and capture.client[0] == 'cloud:unknown':
        caption = shown_scope = 'source:' + policy.sha256(scope)
        description = ''
    from g6.mcp.consent_transport import consent_form
    if review:
        name = {'openai:codex': 'Codex', 'anthropic:claude_code': 'Claude Code'}[provider]
        question = (f"Allow {name} ({provider}) for G6's reviews of this repository's changes? "
            f"Repository: repository:{scope.split(':', 1)[1]}. Purpose grant: {scope}. "
            "Every source this authorizes: this repository's files; each task's text in this repository, including "
            "future task texts; and the model inputs G6 builds for these reviews, including the agent's completion "
            "text and retained review results from these sources. "
            "One yes covers later reviews in this repository for this purpose without another dialog. "
            "Other repositories, purposes and unrelated carried sources are not covered. "
            "What is sent cannot be recalled. Revoke future sharing with g6_cloud_revoke; any no for this provider "
            "withdraws every earlier grant for it. Accept only if you want this sharing; your supplied name is an "
            "attribution, not authenticated identity.")
    else:
        question = (f'Share data from source {caption} ({shown_scope}) with {provider}? {description} '
            'This covers files, passages and anything derived from that source. '
            'What is sent cannot be recalled. You can revoke future sharing at any time with g6_cloud_revoke. '
            'Accept only if you want this sharing; your supplied name is an attribution, not authenticated identity.')
    with consent_form():
        consent = await request_consent(ctx, question)
    if consent.status != 'accepted':
        if consent.status == 'declined':
            try:
                recorded = []
                with anyio.CancelScope(shield=True):
                    status = await anyio.to_thread.run_sync(policy._decline, source, provider, revision, recorded)
            except policy.NegativeNameRefused as exc:
                return {'status': 'declined', 'code': 'G6_E_CLOUD_CONSENT_INPUT', 'message': str(exc)}
            except policy.NegativeNameUnsaved:
                return {'status': 'declined', 'code': policy.STATE_UNAVAILABLE, 'recorded': True,
                        'message': policy.half_saved_words(provider, 'decline')}
            except Exception:
                policy.unsaved_suspension(provider, remember='decline')
                policy.unsaved_decline(scope, provider, remember=True)
                return unsaved
            declined(session, scope, provider, consent.status)
            result = {'status': status, 'code': policy.REQUIRED, 'sources': recorded,
                      'message': policy.suspension_words(provider) + ' ' + policy.withdrawn_words(provider)}
            if len(recorded) > 1:
                result['message'] = 'A folder of that name was recorded too. ' + result['message']
            return result
        declined(session, scope, provider, consent.status)
        return {'status': consent.status, 'code': policy.REQUIRED}
    status = await anyio.to_thread.run_sync(policy._grant, scope, provider, revision, consent.answer)
    return {'status': status, 'source': scope, 'provider': provider}


def withheld_reply(result=None, *, job=None, metadata=None, provider='cloud:unknown', sources=(), session=None):
    from g6.core.guidance_builders import blocked_reply

    from g6.core.ledger import digest
    result = result if isinstance(result, dict) else {}
    control = dict(metadata or {})
    if job is not None and job.get('digest') == digest(result):
        control = dict(job.get('metadata') or control)
    code = control.pop('error_code', policy.REQUIRED)
    empty_result = control.pop('empty_result', None)
    review_provider = control.pop('review_provider', '')
    has_report, has_text = control.pop('has_report', False), control.pop('has_text', False)
    from g6.mcp.repair import consent_block, unnamed_client_step
    message = ('Results were withheld from a source not shared with this provider. Tell the person. ' +
               policy.withheld_message(provider, sources).removeprefix(policy.WITHHELD).lstrip())
    if not _PROVIDER.fullmatch(provider):           # no grant covers it: the dialog cannot help
        provider = 'cloud:unknown'
        message += ' ' + unnamed_client_step()
    refused = {**blocked_reply(f'[{code}] {message}'), **control}
    refused['cloud_consent_code'] = policy.REQUIRED
    refused['repair'] = consent_block(session, sources, provider)
    if empty_result is not None:
        refused['result'] = empty_result
    if has_report:
        refused['report'] = message
    if has_text:
        refused['text'] = message
    if job is not None and job.get('digest') == digest(result):
        if job.get('review_unsent'):
            recipient = f' to {review_provider}' if _PROVIDER.fullmatch(review_provider) else ''
            refused.update(action='stop', ending='untested', report=f'The review was not sent{recipient}. ' + message)
        if job['status'] == 'completed':
            return {'ok': True, 'job_id': job['job_id'], 'status': 'completed', 'result': refused,
                    'repair': refused['repair']}
        return {**refused, 'job_id': job['job_id'], 'status': job['status']}
    return refused


def protect_reply(ctx: Any, result: dict, sources, *, supplied=(), job=None, record=True) -> dict:
    metadata = {}
    try:
        from g6.core.external_data import detached
        try:
            result, known, metadata = detached(result)
        except (RecursionError, MemoryError):   # withheld below: never passed over for another reply
            raise json.JSONDecodeError("a JSON record exceeds decoder limits", "", 0) from None
        body = json.dumps(result, separators=(',', ':'), allow_nan=False)
        sources = policy.boundary_sources(sources, carried=known or ())
        payload = policy.sha256(body)
        with policy.admission(client_provider(ctx), sources, payload, supplied=supplied, disclose=record,
                              calling_client=False):
            return result
    except (LLMError, ValueError, RecursionError, MemoryError):
        return withheld_reply(result, job=job, metadata=metadata,
                              provider=client_provider(ctx), sources=sources, session=ctx.session)


def _matches_return(returned, result, wire=None):
    """Whether the rendered reply is the frozen return, read through one serialisation of that reply.

    ``wire`` is the serialisation the caller also cuts the ticket from. Matching the live ``result`` and then
    serialising it again for the ticket would let a change between the two go out under the matched sources.
    """
    from fastmcp.tools.tool import ToolResult
    from g6.core.ledger import digest
    from g6.mcp.consent_transport import call_body
    if returned is None or not returned[1]:
        return False
    try:
        wire = call_body(result) if wire is None else wire
        value = _decode_json(returned[0])
        if '_meta' in wire or digest(value) != returned[1]:
            return False
        if call_body(ToolResult(content=value))['content'] != wire['content']:
            return False
        expected = value if isinstance(value, dict) else {'result': value}
        return 'structuredContent' not in wire or digest(expected) == digest(wire['structuredContent'])
    except (KeyError, TypeError, ValueError, RecursionError, MemoryError):
        return False


def install(server) -> None:
    from fastmcp.server.middleware import Middleware
    from fastmcp.tools.tool import ToolResult
    original_tool = server.tool

    def source_tool(*args, **kwargs):
        if args and callable(args[0]):
            return original_tool(_source_function(args[0]), *args[1:], **kwargs)
        decorator = original_tool(*args, **kwargs)
        return lambda fn: decorator(_source_function(fn))

    server.tool = source_tool

    class ConsentEgress(Middleware):
        async def on_call_tool(self, context, call_next):
            downstream_failed = False

            async def downstream(context):
                nonlocal downstream_failed
                try:
                    return await call_next(context)
                except BaseException:
                    downstream_failed = True
                    raise

            try:
                return await self._call_tool(context, downstream)
            except Exception:
                if downstream_failed:
                    raise
                # Do not retain client details, exception text or attached data.
                raise _consent_failure() from None

        async def _call_tool(self, context, call_next):
            from g6.mcp.consent_transport import call_body, install as install_transport, prepare
            from g6.mcp.repair import Record
            ctx = context.fastmcp_context
            session = None
            try:
                session = ctx.session
                supported = install_transport(session)
            except (AttributeError, RuntimeError):
                supported = False
            if not supported:
                return ToolResult(structured_content=withheld_reply(session=session, provider=client_provider(ctx)))
            args = context.message.arguments or {}
            with policy.collect_sources() as capture:
                capture.client_arguments = deepcopy(args)
                tool = await server.get_tool(context.message.name)
                # The source wrapper has *args/**kwargs. FastMCP/Pydantic can
                # discard extra keys on that wrapper before signature.bind sees
                # them, including an agent's purported answer to a dialog.
                # Enforce the published argument names before that conversion.
                if set(args) - tool.parameters.get('properties', {}).keys():
                    refusals: list = []
                    result = input_error_result(context.message.name, tool.parameters.get('properties', {}),
                                                arguments=args, session=session, records=refusals)
                    wire = result.to_mcp_result().model_dump(mode='json', by_alias=True, exclude_none=True)
                    prepare(session, ctx.request_context.request_id, result, (), body=wire,
                            delivered=refusals[0] if refusals else None)
                    return result
                capture.expected_tool = getattr(getattr(tool, 'fn', None), '_g6_tool_identity', None)
                capture.client = client_provider(ctx), session
                # A revoke needs only its provider; roots must never prevent the no from reaching policy.
                capture.client_roots = () if context.message.name == 'g6_cloud_revoke' else await client_roots(session)
                def inputs(value):
                    if isinstance(value, str):
                        try:
                            capture.supplied.add(policy.input_source(value))
                        except UnicodeEncodeError:
                            # A lone surrogate has no UTF-8 bytes, so no exact input can be named: it is not counted
                            # as the client's own, and the tool gives its own stable refusal or answer.
                            pass
                    elif isinstance(value, dict):
                        for child in value.values():
                            inputs(child)
                    elif isinstance(value, list):
                        for child in value:
                            inputs(child)
                inputs(args)
                records: list = []
                token = _DELIVERY.set(records)
                try:
                    result = await call_next(context)
                finally:
                    _DELIVERY.reset(token)
                delivered = Record(lambda evidence: [record.sent(evidence) for record in records],
                                   lambda evidence: [record(evidence) for record in records])
                returned = capture.returned
                # The rendered reply is serialised once, here. The frozen return is
                # matched against that serialisation and the ticket is cut from it,
                # so a reply changed at any later moment no longer has its ticket's
                # digest when the transport takes it, and goes as an unknown source.
                wire = call_body(result)
                matches = _matches_return(returned, result, wire)
                public = matches and returned[3]
                refs = (() if public else returned[2]) if matches else None
                if refs == ():
                    prepare(session, ctx.request_context.request_id, result, (), body=wire, delivered=delivered)
                    return result
                sources = refs if refs is not None else (policy.UNKNOWN,)
                requester = capture.client[0] == 'cloud:unknown' and context.message.name in CATALOGUE_TOOLS
                prepare(session, ctx.request_context.request_id, result, sources, capture.supplied, capture.job,
                        metadata=returned[4] if matches else None, body=wire, delivered=delivered,
                        requester=requester)
                return result
    server.add_middleware(ConsentEgress())


def register(server, context_type):
    from g6.core.guidance_builders import blocked_reply
    from g6.core.guidance_builders import envelope_fields, warning_card
    from g6.mcp.consent_controls import public_instructions

    def after_no(value, provider):
        value['rollback_or_containment'] = (
            f'The "no" for {provider} was recorded before this reply; nothing needs to be rolled back.')
        return value

    def reply(operation, *, revoking="", status=False):
        try:
            result = operation()
            extra = {"suspended_providers": policy.suspensions()} if status else {}
        except policy.NegativeNameRefused as exc:
            refused = blocked_reply(f"[G6_E_CLOUD_CONSENT_INPUT] {exc}")
            return public_instructions(after_no(refused, revoking) if revoking != 'cloud:unknown' else refused)
        except policy.NegativeNameUnsaved:
            return public_instructions(after_no(blocked_reply(
                f'[{policy.STATE_UNAVAILABLE}] {policy.half_saved_words(revoking, "revocation")}'), revoking))
        except (LLMError, ValueError, RecursionError, MemoryError):
            message = ('The revocation could not be saved. This process will not return this source to a client '
                       'G6 cannot name until it ends. Tell the person.' if revoking == 'cloud:unknown' else
                       policy.unsaved_suspension_words(revoking, 'revocation') if revoking else
                       'Sharing state is unavailable; this operation could not be completed.')
            return public_instructions(blocked_reply(f'[{policy.STATE_UNAVAILABLE}] {message}'))
        capture = policy.current_capture()
        if isinstance(result, dict) and capture is not None and capture.client is not None \
                and capture.client[0] == 'cloud:unknown':
            result = dict(result)
            if isinstance(result.get('source'), str):
                result['source'] = 'source:' + policy.sha256(result['source'])
            if isinstance(result.get('sources'), list):
                result['sources'] = ['source:' + policy.sha256(scope) for scope in result['sources']]
            if 'provider' in result and not _PROVIDER.fullmatch(result['provider']):
                result['provider'] = 'cloud:unknown'
        value = {'ok': True, 'result': result, **extra, **envelope_fields(reliability_label='qualified-draft',
            warning_card=warning_card('G6_E_CLOUD_CONSENT', 'Sharing settings and attempted disclosures.',
                                      'Read the source/provider scope. Revocation stops later sends.'), evidence=[])}
        return after_no(value, revoking) if revoking else value

    async def g6_cloud_grant(source: str, provider: str, ctx) -> dict:
        """Ask in the client dialog before sharing a source/repository. review:<repository hash> covers that repository's
        files, current/future task texts and G6-built model inputs for reviews of its changes, in one sign-in-host dialog.
        Sent data cannot be recalled."""
        try:
            result = await request_grant(ctx, source, provider)
        except (LLMError, ValueError, RecursionError, MemoryError):
            return blocked_reply(f'[{policy.STATE_UNAVAILABLE}] Sharing state is unavailable; '
                                 'this sharing request could not be completed.')
        if result.get('code') == 'G6_E_CLOUD_CONSENT_INPUT':
            value = blocked_reply(f'[G6_E_CLOUD_CONSENT_INPUT] {result["message"]}')
            return after_no(value, provider) if result['status'] == 'declined' else value
        if result.get('code') == policy.STATE_UNAVAILABLE:
            value = blocked_reply(f'[{policy.STATE_UNAVAILABLE}] {result["message"]}')
            return after_no(value, provider) if result.get('recorded') else value
        if result['status'] == 'pending':
            return blocked_reply(f'[{policy.REQUIRED}] A "no" for {provider} was still being saved when G6 '
                                 'tried to record the answer; nothing was recorded and no data was sent. Ask again.')
        if result['status'] == 'stale':
            return blocked_reply(f'[{policy.REQUIRED}] The sharing state changed after this question was prepared; '
                                 'the answer was not applied, nothing was recorded and no data was sent. Ask again.')
        if result['status'] != 'granted':
            previous = result['status'] if result['status'] in ('declined', 'cancelled') else 'did not grant'
            scopes = result.get('sources', [])
            capture = policy.current_capture()
            if capture is not None and capture.client is not None and capture.client[0] == 'cloud:unknown':
                scopes = ['source:' + policy.sha256(scope) for scope in scopes]
            recorded = ' Recorded source identifiers: ' + ', '.join(scopes) + '.' if scopes else ''
            folder = ' ' + result['message'] if result.get('message') else ''
            value = blocked_reply(f'[{policy.REQUIRED}] The person {previous} sharing; no data was sent.'
                                  + recorded + folder)
            return after_no(value, provider) if result.get('message') else value
        return reply(lambda: result)
    g6_cloud_grant.__annotations__['ctx'] = context_type
    server.tool()(public_tool(g6_cloud_grant))

    @server.tool()
    @public_tool
    def g6_cloud_revoke(source: str, provider: str) -> dict:
        """Revoke a source/provider grant immediately, without a dialog. Data already sent cannot be recalled."""
        invalid = _provider_error(provider, revoking=True)
        if invalid:
            return public_instructions(blocked_reply(f'[G6_E_CLOUD_CONSENT_INPUT] {invalid["message"]}'))
        return reply(lambda: policy.revoke(source, provider), revoking=provider)

    @server.tool()
    @public_tool
    def g6_cloud_grants() -> dict:
        """List active source/provider grants, their times and attribution hashes."""
        return reply(policy.grants, status=True)

    @server.tool()
    @public_tool
    def g6_disclosures() -> dict:
        """Read attempted cloud disclosures by source/file/passage ids, hashes, provider and time; never text."""
        return reply(policy.disclosures, status=True)
