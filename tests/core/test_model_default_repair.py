"""Model-default repair regressions. All host execution is synthetic or forbidden."""
import ast
import asyncio
import json
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from g6.core import cloud_consent as policy, consent_callers, host_models, llm
from g6.core.consent_declarations import contract


@pytest.fixture
def tmp_path():
    # Same ordinary in-tree fixture as tests/s16r1/conftest.py.
    path = Path(__file__).resolve().parents[2] / '.build' / 'tmp' / uuid4().hex
    path.mkdir(parents=True)
    return path


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
    monkeypatch.delenv('G6_LLM_PROVIDER', raising=False)
    monkeypatch.delenv('G6_LLM_MODEL', raising=False)
    monkeypatch.setattr(llm.key_file, 'read', lambda: {})
    monkeypatch.setattr(host_models._HostCaller, 'locate', lambda self: 'synthetic-host')
    monkeypatch.setattr(host_models, '_run', lambda *a, **k: pytest.fail('unapproved host launched'))


@pytest.mark.parametrize('provider', ['claude_code', 'codex'])
def test_environment_only_host_remedy_survives_surface_cutoff(provider):
    text = host_models.not_approved(provider)
    assert f'G6_LLM_PROVIDER={provider}' in text[:200]


@pytest.mark.parametrize('filed', [{}, {'G6_LLM_PROVIDER': 'auto'}, {'G6_LLM_PROVIDER': 'codex'}])
def test_scout_requires_its_explicit_provider(monkeypatch, filed):
    """Auto availability and another provider's approval must never arm file tools."""
    from g6.harness.completion_loop import scout_host
    monkeypatch.setattr(llm.key_file, 'read', lambda: filed)
    with policy.collect_sources() as capture:
        capture.client = ('anthropic:claude_code', object())
        assert scout_host() is None


def test_direct_tool_session_and_agent_admission_require_provider(tmp_path, accepted_cloud_dialog):
    """A person-facing agent session needs its key-file provider. The loop's scout ToolSession keeps its own enrolment
    (scout_host, test_scout_requires_its_explicit_provider) and consent gate instead (lead ruling, owner F4 pending)."""
    from g6.agents._runtime.consent import process_admission
    from g6.agents._runtime.model import AgentRefusal
    for provider in ('anthropic:claude_code', 'openai:codex'):
        for source in ('model_inputs', 'agent_environment', policy.repository_source(tmp_path),
                       policy.input_source('synthetic')):
            accepted_cloud_dialog(source, provider, text='synthetic')
    with pytest.raises(AgentRefusal, match='G6_E_NO_MODEL'):
        with process_admission('openai:codex', 'synthetic', tmp_path):
            pytest.fail('unapproved agent session admitted')


@pytest.mark.parametrize('provider', ['claude_code', 'codex'])
def test_agent_model_needs_explicit_host_even_when_completion_is_available(provider):
    from g6.agents._runtime.consent import require_model_session
    from g6.agents._runtime.model import AgentRefusal
    caller = consent_callers.provider_from_env(env={}, provider=provider)
    with pytest.raises(AgentRefusal, match='G6_E_NO_MODEL'):
        require_model_session(caller)


def test_all_file_tool_host_entry_points_use_the_session_predicate():
    """Walk the session entry points, including the watched launch's admission terms."""
    root = Path(__file__).resolve().parents[2] / 'src/g6'
    expected = {
        'harness/completion_loop.py': {'scout_host'},
        'agents/_runtime/consent.py': {'process_admission'},
    }
    for relative, names in expected.items():
        tree = ast.parse((root / relative).read_text(encoding='utf-8'))
        for name in names:
            functions = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name]
            assert any(any(isinstance(n, ast.Attribute) and n.attr == 'session_approved'
                           for n in ast.walk(fn)) for fn in functions), (relative, name)
    # Every CLI adapter delegates to consent_run; direct CliAgentRunner uses process_admission.
    for relative in ('agents/agent_claude/adapter.py', 'agents/agent_codex/adapter.py'):
        tree = ast.parse((root / relative).read_text(encoding='utf-8'))
        assert any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'consent_run'
                   for n in ast.walk(tree)), relative
    tree = ast.parse((root / 'agents/_runtime/cli.py').read_text(encoding='utf-8'))
    assert any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'process_admission'
               for n in ast.walk(tree))
    # Walk every constructor in the host-code agent/session inventories. Each
    # class must reach the checked seam from its own run body, not merely import it.
    from g6.core.consent_declarations import AGENTS
    # Person-facing agent sessions only: the loop's cloud-tools ToolSession is enrolled by scout_host (above).
    sessions = set(AGENTS)
    checked = {'consent_run', 'process_admission', 'require_model_session', 'session_approved'}
    for qualified in sessions:
        module, _, name = qualified.rpartition('.')
        path = root.parent / (module.replace('.', '/') + '.py')
        tree = ast.parse(path.read_text(encoding='utf-8'))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
        run = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == 'run')
        assert any(isinstance(n, ast.Call)
                   and (n.func.id if isinstance(n.func, ast.Name) else n.func.attr
                        if isinstance(n.func, ast.Attribute) else '') in checked for n in ast.walk(run)), qualified


@pytest.mark.parametrize('kind', ['agent_environment', 'jobs', 'knowledge:synthetic'])
def test_same_client_never_exempts_unrelated_sources(kind):
    with policy.collect_sources() as capture:
        capture.client = ('openai:codex', object())
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            with policy.admission('openai:codex', (policy.Source.text(kind, 'item', 'synthetic'),), policy.sha256('p'), calling_client=True):
                pytest.fail('unrelated source admitted')
    assert policy.disclosures() == []


@pytest.mark.parametrize('arguments', [{}, {'text': 'CURRENT_LITERAL'}])
def test_nested_argument_snapshot_needs_no_client_identity(arguments):
    """Producer defaults cannot replace wire bytes in an unidentified request's child."""
    with policy.collect_sources() as parent:
        parent.client_arguments = arguments
        with policy.collect_sources() as child:
            refs = contract('client_request').sources({'default': 'PRIVATE_HOST_DEFAULT'})
            actual = json.dumps(arguments, sort_keys=True)
            assert {ref.source_id for ref in refs} == {policy.input_source(actual)}
            assert refs[0].content_sha256 == policy.sha256(actual)
            assert child.client is None and parent.client is None
        assert parent.supplied == {policy.input_source(actual)}


def test_current_request_and_rooted_repository_only(tmp_path):
    root = tmp_path / 'workspace'
    repo = root / 'repo'
    outside = tmp_path / 'outside'
    repo.mkdir(parents=True)
    outside.mkdir()
    with policy.collect_sources() as capture:
        capture.client = ('openai:codex', object())
        capture.client_roots = (root,)
        capture.client_arguments = {'repo': str(repo), 'task': 'synthetic'}
        refs = contract('client_request', 'client_repository').sources(capture.client_arguments)
        with policy.admission('openai:codex', refs, policy.sha256('p'), calling_client=True):
            pass
        assert {s['basis'] for s in policy.disclosures()[-1]['sources']} == {'calling_client'}
        for arguments in ({'repo': str(outside)}, {}):
            other = contract('client_repository').sources(arguments)
            with pytest.raises(llm.LLMError, match=policy.REQUIRED):
                policy.refuse_unshared('openai:codex', other, calling_client=True)
        policy.revoke(refs[0].source_id, 'openai:codex')
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            policy.refuse_unshared('openai:codex', refs, calling_client=True)
    with policy.collect_sources() as fresh:
        fresh.client = ('openai:codex', object())
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            policy.refuse_unshared('openai:codex', refs, calling_client=True)


@pytest.mark.parametrize('filed,env', [({'G6_DISABLE_LLM': '1'}, {'G6_DISABLE_LLM': ''}),
                                     ({'G6_DISABLE_LLM': ''}, {'G6_DISABLE_LLM': '1'})])
def test_either_kill_switch_disables_resolution_and_doctor(monkeypatch, filed, env):
    from g6.cli.doctor import _model
    monkeypatch.setattr(llm.key_file, 'read', lambda: filed)
    assert isinstance(llm.provider_from_env(env=env), llm.NoModel)
    assert _model(env, filed).detail.startswith('Model calls disabled')


def test_agent_send_checks_share_the_kill_switch_reader():
    root = Path(__file__).resolve().parents[2] / 'src/g6/agents'
    for path in root.rglob('*.py'):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'get':
                assert not (node.args and isinstance(node.args[0], ast.Constant)
                            and node.args[0].value == 'G6_DISABLE_LLM'), path.relative_to(root)


@pytest.mark.parametrize('path', ['critic', 'scout', 'selector', 'premortem', 'agent'])
def test_key_file_kill_switch_stops_every_host_path(monkeypatch, tmp_path, path, accepted_cloud_dialog):
    from g6.harness import completion_loop
    from g6.agents._runtime.consent import consent_run
    from g6.agents._runtime.model import AgentRefusal
    # Make source consent otherwise sufficient, so a refusal cannot hide a missing kill check.
    for source in ('model_inputs', 'agent_environment', policy.repository_source(tmp_path)):
        accepted_cloud_dialog(source, 'openai:codex', text='synthetic')
    # Construct first, then disable: send-time checks must reread the file.
    caller = consent_callers.provider_from_env(env={}, provider='codex')
    monkeypatch.setattr(llm.key_file, 'read', lambda: {
        'G6_DISABLE_LLM': '1', 'G6_LLM_PROVIDER': 'claude_code', 'G6_LOOP_CRITIC': 'codex'})
    if path == 'scout':
        assert completion_loop.scout_host() is None
    elif path == 'agent':
        runner = SimpleNamespace(run=lambda *a, **k: pytest.fail('agent launched'))
        with pytest.raises(AgentRefusal, match='G6_E_LLM_DISABLED'):
            consent_run(runner, [], provider='openai:codex', prompt='synthetic', cwd=tmp_path)
    elif path == 'selector':
        from g6.solver.agentic_runtime import SolverPlanner
        index, decision = SolverPlanner(caller).select_answer(goal='synthetic', candidates=['first', 'second'])
        assert index == 0 and not decision.llm_used
        assert 'G6_E_LLM_DISABLED' in decision.rationale
    elif path == 'premortem':
        from g6.bundles.premortem import run
        result = run({'plan': 'synthetic plan ' * 20}, caller)
        assert result.completion_state == 'blocked-escalated'
        assert 'G6_E_LLM_DISABLED' in result.summary
    else:
        if path == 'critic':
            caller = completion_loop.critic_host()
        with pytest.raises(llm.LLMError, match='G6_E_LLM_DISABLED'):
            caller.complete('synthetic', 'synthetic')


@pytest.mark.parametrize('environment', ['ollama', 'claude_code', 'codex', 'auto', 'openai'])
def test_key_file_opt_out_wins_every_environment_provider(monkeypatch, environment):
    from g6.cli.doctor import _model
    filed = {'G6_LLM_PROVIDER': 'none'}
    monkeypatch.setattr(llm.key_file, 'read', lambda: filed)
    assert isinstance(llm.provider_from_env(env={'G6_LLM_PROVIDER': environment}), llm.NoModel)
    assert _model({'G6_LLM_PROVIDER': environment}, filed).detail == 'Key-file opt-out: plain code only'


def test_environment_only_host_explains_that_calls_fail():
    from g6.cli.doctor import _model
    check = _model({'G6_LLM_PROVIDER': 'codex'}, {})
    assert 'no default' in check.detail.lower() and 'fail' in check.detail.lower()
    caller = llm.provider_from_env(env={'G6_LLM_PROVIDER': 'codex'})
    with pytest.raises(llm.LLMError, match='no default'):
        caller.complete('synthetic', 'synthetic')


def test_invalid_environment_model_does_not_crash_scout(monkeypatch):
    from g6.harness.completion_loop import scout_host
    monkeypatch.setenv('G6_LLM_MODEL', 'invalid model name')
    assert scout_host() is None


def test_invalid_auto_model_is_an_unusable_caller_instead_of_a_constructor_crash():
    caller = llm.provider_from_env(env={'G6_LLM_MODEL': 'invalid model name'})
    assert isinstance(caller, llm.UnusableModel)
    with pytest.raises(llm.LLMError, match='G6_E_LLM_BAD_MODEL'):
        caller.complete('synthetic', 'synthetic')


def test_invalid_environment_model_keeps_prepare_plain_code_path(monkeypatch, tmp_path):
    from g6.harness import completion_loop as loop
    monkeypatch.setenv('G6_LLM_MODEL', 'invalid model name')
    monkeypatch.setattr(loop, '_before_fix', lambda: True)
    monkeypatch.setattr(loop, 'critic_host', lambda: None)
    monkeypatch.setattr(loop.repo_tests, 'checked_repo', lambda repo: tmp_path)
    monkeypatch.setattr(loop.repo_tests, '_git', lambda *args: b'synthetic.py\0')
    monkeypatch.setattr(loop.proposer, 'boundary', lambda root: '')
    assert loop.prepare(tmp_path, 'synthetic', 'base', tmp_path) == ''


def test_native_and_watched_current_request_sends_have_identical_evidence(monkeypatch):
    import g6.self_maintenance.usage  # noqa: F401  install the real construction hook
    from tests.host_stand_in import stand_in_hosts
    stand_in_hosts(monkeypatch, lambda system, user: 'synthetic answer')
    source = policy.Source.text(policy.input_source('synthetic'), 'current-request', 'synthetic')
    seen = []
    for native in (True, False):
        with monkeypatch.context() as patch:
            if native:
                patch.setattr(host_models._HostCaller, '__new__',
                              staticmethod(lambda kind, *a, **k: object.__new__(kind)))
            before = len(policy.disclosures())
            with policy.collect_sources() as capture:
                capture.client = ('anthropic:claude_code', object())
                capture.supplied.add(source.source_id)
                caller = consent_callers.provider_from_env(env={})
                with policy.request_sources((source,)):
                    answer = caller.complete('synthetic', 'synthetic')
                rows = policy.disclosures()[before:]
                seen.append((answer, [s['basis'] for row in rows for s in row['sources']], capture.model_calls))
    assert seen[0] == seen[1]
    assert seen[0][1] == ['calling_client', 'calling_client']


def test_no_calling_client_keeps_solver_fallback_and_reason():
    from g6.solver.agentic_runtime import SolverPlanner
    from g6.solver.complexity_classifier import classify_task
    caller = consent_callers.provider_from_env(env={})
    assert policy.calling_capture() is None
    goal = 'synthetic task'
    level, decision = SolverPlanner(caller).assess_complexity(goal=goal)
    assert level == classify_task(goal)
    assert decision.degraded and not decision.llm_used
    assert policy.REQUIRED in decision.rationale


def test_images_record_selection_after_admission(monkeypatch):
    from g6.core.ledger import digest
    # A loopback model needs no sharing grant; HTTP itself stays stood in.
    caller = consent_callers.provider_from_env(env={}, provider='ollama')
    monkeypatch.setattr(llm, '_post_json', lambda *a, **k: {'message': {'content': 'synthetic'}})
    image = llm.Image(b'\x89PNG\r\n\x1a\nsynthetic', 'image/png')
    with policy.collect_sources() as capture:
        assert caller.complete_with_images('s', 'u', [image]) == 'synthetic'
        assert capture.model_calls == [dict(caller.model_selection, status='attempted')]
        assert digest(capture.model_calls)


def test_job_full_and_compact_results_keep_selection_evidence():
    from g6.metaharness.jobs import Jobs
    jobs = Jobs()
    selection = {'kind': 'model_selection', 'provider': 'codex', 'reason': 'calling_client',
                 'available_hosts': ['codex'], 'status': 'attempted'}
    def operation():
        policy.current_capture().model_calls.append(selection)
        return policy.bind_output({'ok': True, 'evidence': []}, ())
    try:
        pending = jobs.start(operation, compact=lambda value, ident: value)
        jobs.close()
        for detail in ('full', 'compact'):
            result = jobs.status(pending['job_id'], detail=detail)['result']
            assert result['evidence'] == [selection], json.dumps(result)
    finally:
        jobs.close()


def test_job_keeps_its_starting_workspace_scope_but_a_poll_acquires_none(tmp_path):
    from g6.metaharness.jobs import Jobs
    jobs = Jobs()
    def operation():
        with policy.admission('openai:codex', refs, policy.sha256('synthetic'), calling_client=True):
            return policy.bind_output({'ok': True}, refs)
    try:
        with policy.collect_sources() as capture:
            capture.client = ('openai:codex', object())
            capture.client_roots = (tmp_path,)
            refs = contract('client_repository').sources({'repo': str(tmp_path)})
            pending = jobs.start(operation)
        jobs.close()
        assert jobs.status(pending['job_id'])['status'] == 'completed'
        assert policy.disclosures()[-1]['sources'][0]['basis'] == 'calling_client'
        with policy.collect_sources() as poll:
            poll.client = ('openai:codex', object())
            with pytest.raises(llm.LLMError, match=policy.REQUIRED):
                policy.refuse_unshared('openai:codex', refs, calling_client=True)
    finally:
        jobs.close()


def test_generic_model_scope_always_joins_constructed_origins():
    from g6.core.consent_declarations import model_sources
    text = 'synthetic request'
    source = policy.Source.text(policy.input_source(text), 'argument', text)
    with policy.request_sources((source,)):
        assert {source.source_id, 'model_inputs'} <= {s.source_id for s in model_sources()}


@pytest.mark.parametrize('provider', ['openai:api', 'openrouter:api', 'anthropic:api'])
def test_other_provider_needs_generic_scope_grant(provider):
    from g6.core.consent_declarations import model_sources
    source = policy.Source.text(policy.input_source('synthetic'), 'argument', 'synthetic')
    assert policy._grant(source.source_id, provider, '', 'synthetic attribution') == 'granted'
    with policy.request_sources((source,)), pytest.raises(llm.LLMError, match=policy.REQUIRED):
        with policy.admission(provider, model_sources(), policy.sha256('payload'), calling_client=True):
            pytest.fail('generic grant missing')
    assert policy.disclosures() == []


@pytest.mark.parametrize('provider', ['openai:api', 'anthropic:claude_code', 'openai:codex'])
def test_generic_scope_revoke_stops_every_provider(provider):
    from g6.core.consent_declarations import model_sources
    source = policy.Source.text(policy.input_source('synthetic'), 'argument', 'synthetic')
    assert policy._grant(source.source_id, provider, '', 'synthetic attribution') == 'granted'
    policy.revoke('model_inputs', provider)
    with policy.collect_sources() as capture, policy.request_sources((source,)):
        capture.client = (provider, object())
        capture.supplied.add(source.source_id)
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            with policy.admission(provider, model_sources(), policy.sha256('payload'), calling_client=True):
                pytest.fail('generic revoke ignored')
    assert policy.disclosures() == []


def test_generic_scope_is_disclosed_on_calling_client_basis():
    from g6.core.consent_declarations import model_sources
    source = policy.Source.text(policy.input_source('synthetic'), 'argument', 'synthetic')
    with policy.collect_sources() as capture, policy.request_sources((source,)):
        capture.client = ('openai:codex', object())
        capture.supplied.add(source.source_id)
        with policy.admission('openai:codex', model_sources(), policy.sha256('payload'), calling_client=True):
            pass
    rows = {s['source']: s['basis'] for s in policy.disclosures()[0]['sources']}
    assert rows.get('model_inputs') == 'calling_client'


def test_scout_under_calling_capture_needs_repository_grant(tmp_path, monkeypatch):
    from g6.harness.completion_loop import ToolSession
    provider = 'anthropic:claude_code'
    monkeypatch.setattr(llm.key_file, 'read', lambda: {'G6_LLM_PROVIDER': 'claude_code'})
    root, extra = tmp_path / 'workspace', tmp_path / 'additional'
    repo, files = root / 'repo', tmp_path / 'files'
    repo.mkdir(parents=True)
    extra.mkdir()
    files.mkdir()
    for scope in ('model_inputs', 'agent_environment', policy.repository_source(extra)):
        assert policy._grant(scope, provider, '', 'synthetic attribution') == 'granted'

    @contextmanager
    def folders():
        yield tmp_path, files

    sent = []
    monkeypatch.setattr(host_models, '_folders', folders)
    monkeypatch.setattr(host_models, '_environment', lambda *a: {})
    monkeypatch.setattr(ToolSession, 'locate', lambda self: 'synthetic-host')
    monkeypatch.setattr(host_models, '_run', lambda *a: sent.append('sent') or (
        0, '{"type":"result","result":"synthetic answer"}', ''))
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (root,)
        policy.client_repository(repo)
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            ToolSession().run('synthetic scout', repo, extra, 1)
    assert sent == []
    assert policy.disclosures() == []


def test_agent_under_calling_capture_needs_repository_grant(tmp_path, monkeypatch):
    from g6.agents._runtime.consent import process_admission
    from g6.agents._runtime.model import AgentRefusal
    provider, text = 'openai:codex', 'synthetic agent'
    monkeypatch.setattr(llm.key_file, 'read', lambda: {'G6_LLM_PROVIDER': 'codex'})
    assert policy._grant('agent_environment', provider, '', 'synthetic attribution') == 'granted'
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (tmp_path,)
        capture.supplied.add(policy.input_source(text))
        policy.client_repository(tmp_path)
        with pytest.raises(AgentRefusal, match=policy.REQUIRED):
            with process_admission(provider, text, tmp_path):
                pass
    assert policy.disclosures() == []


def test_admission_defaults_to_no_model_exemption():
    text = 'synthetic default admission'
    source = policy.Source.text(policy.input_source(text), 'argument', text)
    with policy.collect_sources() as capture:
        capture.client = ('openai:codex', object())
        capture.supplied.add(source.source_id)
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            with policy.admission('openai:codex', (source,), policy.sha256('payload')):
                pass


def test_unsaved_decline_vetoes_later_sessions_and_says_nothing_sent(monkeypatch):
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent
    # Unique synthetic bytes: the failed-decline memo deliberately lives for the process.
    text = 'synthetic decline ' + uuid4().hex
    source = policy.Source.text(policy.input_source(text), 'argument', text)
    provider = 'openai:codex'

    class Session:
        pass

    async def decline(*a, **k):
        return Consent('declined')

    append = policy._append

    def cannot_write(ledger, kind, body):
        if kind == 'revoke':
            raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: synthetic write failure; nothing was sent')
        return append(ledger, kind, body)

    monkeypatch.setattr(adapter, 'request_consent', decline)
    monkeypatch.setattr(policy, '_append', cannot_write)
    try:
        reply = asyncio.run(adapter.request_grant(SimpleNamespace(session=Session()), source.source_id, provider))
    except llm.LLMError as exc:
        reply = {'message': str(exc)}
    assert policy._grant(source.source_id, provider, '', 'synthetic concurrent grant') == 'granted'
    with policy.collect_sources() as capture:
        capture.client = (provider, Session())
        capture.supplied.add(source.source_id)
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            with policy.admission(provider, (source,), policy.sha256('payload'), calling_client=True):
                pass
    assert 'decline could not be saved' in json.dumps(reply)
    assert 'nothing was sent' in json.dumps(reply)
    from g6.mcp.repair import declined
    from g6.mcp.repair import declined_block
    assert 'decline could not be saved' in declined_block(declined(Session(), source.source_id, provider))['step']
    assert policy.disclosures() == []


def test_behaviour_precheck_under_calling_capture_refuses_retained_repo(tmp_path):
    from g6.mcp import behaviour
    source = policy.Source.text(policy.repository_source(tmp_path), 'retained-review', 'synthetic')
    with policy.collect_sources() as capture:
        capture.client = ('openai:codex', object())
        capture.client_roots = (tmp_path,)
        policy.client_repository(tmp_path)
        with pytest.raises(behaviour.bq.CandidateRefused):
            behaviour._shared((source,))
    assert policy.disclosures() == []


@pytest.mark.parametrize('negative', ['revoke', 'decline'])
def test_containing_folder_negative_stops_calling_client(tmp_path, negative):
    repo = tmp_path / 'repo'
    repo.mkdir()
    provider = 'openai:codex'
    if negative == 'revoke':
        policy.revoke(str(tmp_path), provider)
    else:
        assert policy._decline(str(tmp_path), provider, '') == 'declined'
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (tmp_path,)
        policy.client_repository(repo)
        source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic')
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            with policy.admission(provider, (source,), policy.sha256('payload'), calling_client=True):
                pass


def test_automatic_default_ignores_environment_only_program(tmp_path, monkeypatch):
    # Exercise real locate, not this file's general synthetic availability fixture.
    monkeypatch.setattr(host_models._HostCaller, 'locate', _REAL_LOCATE)
    program = tmp_path / 'synthetic-program.exe'
    program.write_bytes(b'')
    monkeypatch.setenv('G6_CODEX', str(program))
    looked_up = []
    monkeypatch.setattr(host_models, 'find_program', lambda name: looked_up.append(name) or None)
    with policy.collect_sources() as capture:
        capture.client = ('openai:codex', object())
        caller = llm.provider_from_env(env={})
    assert isinstance(caller, llm.NoModel)
    assert str(program) not in looked_up


_REAL_LOCATE = host_models._HostCaller.locate


def test_decline_after_concurrent_grant_is_recorded():
    provider, source = 'openai:codex', 'source:concurrent-decline'
    _, revision = policy.preview(source, provider)
    assert policy._grant(source, provider, revision, 'synthetic attribution') == 'granted'
    assert policy._decline(source, provider, revision) == 'declined'
    assert not policy.preview(source, provider)[0]


def test_default_precheck_has_no_model_exemption():
    text = 'synthetic precheck'
    source = policy.Source.text(policy.input_source(text), 'argument', text)
    with policy.collect_sources() as capture:
        capture.client = ('openai:codex', object())
        capture.supplied.add(source.source_id)
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            policy.refuse_unshared('openai:codex', (source,))


def test_unsaved_decline_public_reply_names_the_failed_save(monkeypatch):
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent
    tools = {}

    class Server:
        def tool(self):
            return lambda fn: tools.setdefault(fn.__name__, fn)

    async def decline(*a, **k):
        return Consent('declined')

    def cannot_write(*a):
        raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: synthetic write failure')

    monkeypatch.setattr(adapter, 'request_consent', decline)
    monkeypatch.setattr(policy, '_decline', cannot_write)
    adapter.register(Server(), object)
    source = 'source:failed-save-' + uuid4().hex
    reply = asyncio.run(tools['g6_cloud_grant'](source, 'openai:codex', SimpleNamespace(session=object())))
    assert 'decline could not be saved' in json.dumps(reply)
    assert 'nothing was sent' in json.dumps(reply)


@pytest.mark.parametrize('filed', [{}, {'G6_LLM_PROVIDER': 'codex'}])
def test_program_override_needs_matching_key_file_and_default_uses_ordinary_lookup(tmp_path, monkeypatch, filed):
    monkeypatch.setattr(host_models._HostCaller, 'locate', _REAL_LOCATE)
    monkeypatch.setattr(llm.key_file, 'read', lambda: filed)
    named = str(tmp_path / 'synthetic-override.exe')
    ordinary = str(tmp_path / 'synthetic-ordinary.exe')
    monkeypatch.setenv('G6_CODEX', named)
    looked_up = []

    def lookup(name):
        looked_up.append(name)
        return ordinary if name == 'codex' else named if name == named else None

    monkeypatch.setattr(host_models, 'find_program', lookup)
    assert host_models.CodexCaller().locate() == (named if filed else ordinary)
    assert looked_up == [named if filed else 'codex']


def test_containing_folder_grant_keeps_exact_scope_meaning(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    provider = 'openai:codex'
    assert policy._grant(str(tmp_path), provider, '', 'synthetic attribution') == 'granted'
    source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic')
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        with policy.admission(provider, (source,), policy.sha256('payload')):
            pass


def test_job_snapshot_keeps_containing_folder_negative(tmp_path):
    from g6.metaharness.jobs import Jobs
    repo = tmp_path / 'repo'
    repo.mkdir()
    provider = 'openai:codex'
    policy.revoke(str(tmp_path), provider)
    source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic')

    def operation():
        with policy.admission(provider, (source,), policy.sha256('payload'), calling_client=True):
            return policy.bind_output({'sent': True}, (source,))

    jobs = Jobs()
    try:
        with policy.collect_sources() as capture:
            capture.client = (provider, object())
            capture.client_roots = (tmp_path,)
            policy.client_repository(repo)
            pending = jobs.start(operation)
        jobs.close()
        assert jobs.status(pending['job_id'])['status'] == 'failed'
        assert policy.disclosures() == []
    finally:
        jobs.close()


@pytest.mark.parametrize('negative', ['revoke', 'decline'])
@pytest.mark.parametrize('failure', ['append', 'lock'])
def test_repair2_policy_negative_write_failure_vetoes_every_adapter(monkeypatch, negative, failure):
    text = 'synthetic policy negative ' + uuid4().hex
    source = policy.Source.text(policy.input_source(text), 'argument', text)
    provider = 'openai:codex'

    def cannot_write(*a):
        raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: synthetic failed write')

    with monkeypatch.context() as patch:
        patch.setattr(policy, '_append' if failure == 'append' else '_take', cannot_write)
        with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
            if negative == 'revoke':
                policy.revoke(source.source_id, provider)
            else:
                policy._decline(source.source_id, provider, '')
    assert policy.preview(source.source_id, provider) == (False, '')
    assert policy._grant(source.source_id, provider, '', 'synthetic later grant') == 'granted'
    for captured in (False, True):
        with policy.collect_sources() as capture:
            if captured:
                capture.client = (provider, object())
                capture.supplied.add(source.source_id)
            with pytest.raises(llm.LLMError, match=policy.REQUIRED):
                with policy.admission(provider, (source,), policy.sha256('payload'), calling_client=True):
                    pass
    assert policy.disclosures() == []


def test_repair2_failed_revoke_tool_reply_and_veto(monkeypatch):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server

    text = 'synthetic revoke tool ' + uuid4().hex
    source = policy.Source.text(policy.input_source(text), 'argument', text)
    provider = 'openai:codex'
    append = policy._append

    def cannot_revoke(ledger, kind, body):
        if kind == 'revoke':
            raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: synthetic failed write')
        return append(ledger, kind, body)

    monkeypatch.setattr(policy, '_append', cannot_revoke)
    server = build_server()

    async def revoke_in_client():
        async with Client(server, client_info=Implementation(name='codex', version='test')) as client:
            return await client.call_tool('g6_cloud_revoke', {'source': source.source_id, 'provider': provider},
                                          raise_on_error=False)

    reply = asyncio.run(revoke_in_client())
    rendered = json.dumps(reply.structured_content)
    assert 'revocation could not be saved' in rendered
    assert reply.structured_content['error'] == (
        # N-4 (2026-12-01): a failed no refuses earlier grants too.
        '[G6_E_CLOUD_CONSENT_STATE] The revocation could not be saved. '
        'This process will refuse automatic sharing with openai:codex until it ends. '
        'It refuses earlier grants for openai:codex too; a source the person grants again in this process can be shared. '
        'Tell the person.')
    assert 'no sharing was authorized' not in rendered
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.supplied.add(source.source_id)
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            with policy.admission(provider, (source,), policy.sha256('payload'), calling_client=True):
                pass
    assert policy.disclosures() == []


@pytest.mark.parametrize('provider', ['openai:codex', 'anthropic:claude_code', 'openai:api'])
def test_repair2_exact_grant_after_folder_revoke_has_one_answer(tmp_path, provider):
    repo = tmp_path / 'repository'
    repo.mkdir()
    source = policy.Source.text(policy.repository_source(repo), 'file', 'synthetic')
    policy.revoke(str(tmp_path), provider)
    assert policy._grant(source.source_id, provider, '', 'synthetic exact grant') == 'granted'
    assert policy.preview(source.source_id, provider)[0]
    for captured in (False, True):
        with policy.collect_sources() as capture:
            if captured:
                capture.client = ('openai:codex', object())
                capture.client_roots = (tmp_path,)
                policy.client_repository(repo)
            with policy.admission(provider, (source,), policy.sha256('payload'), calling_client=True):
                pass
            assert policy.disclosures()[-1]['sources'][0]['basis'] == 'grant'


@pytest.mark.parametrize('negative', ['revoke', 'decline'])
@pytest.mark.parametrize('base', ['server', 'client', 'both'])
def test_repair2_relative_negative_records_name_and_folder(tmp_path, monkeypatch, negative, base):
    server, client = tmp_path / 'server', tmp_path / 'client'
    server.mkdir()
    client.mkdir()
    name = 'my-project.v2'
    roots = [server] if base == 'server' else [client] if base == 'client' else [server, client]
    for root in roots:
        (root / name).mkdir()
    monkeypatch.chdir(server)
    provider = 'openai:codex'
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (client,)
        if negative == 'revoke':
            reply = policy.revoke(name, provider)
        else:
            assert policy._decline(name, provider, '') == 'declined'
        assert not policy.preview(name, provider)[0]
        for root in roots:
            scope = policy.repository_source(root / name)
            if root == server:
                assert policy.preview(scope, provider)[1], 'server-folder record was not written'
            else:
                assert policy.preview(scope, provider) == (False, ''), 'a declared root was looked up'
            capture.client_roots = (root,)
            policy.client_repository(root / name)
            source = policy.Source.text(scope, 'file', 'synthetic')
            with pytest.raises(llm.LLMError, match=policy.REQUIRED):
                with policy.admission(provider, (source,), policy.sha256('payload'), calling_client=True):
                    pass
        if negative == 'revoke':
            assert set(reply['sources']) == {name, *(policy.repository_source(root / name)
                                                     for root in roots if root == server)}


def test_repair2_relative_grant_stays_exact_and_missing_name_stays_opaque(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'repository').mkdir()
    provider = 'openai:codex'
    assert policy._grant('repository', provider, '', 'synthetic attribution') == 'granted'
    assert policy.preview('repository', provider)[0]
    assert policy.preview(policy.repository_source(tmp_path / 'repository'), provider) == (False, '')
    reply = policy.revoke('absent-repository', provider)
    assert reply['sources'] == ['absent-repository']


def test_repair2_veto_does_not_pollute_unrelated_guidance(monkeypatch):
    from g6.mcp import repair
    source = 'source:unsaved-' + uuid4().hex
    provider = 'openai:codex'
    monkeypatch.setattr(policy, '_LOCAL_CONSENT', {})
    monkeypatch.setattr(repair, '_LOCAL', policy._LOCAL_CONSENT)
    policy.unsaved_decline(source, provider, remember=True)
    assert repair.declined(None, source, provider) == 'declined-unsaved'
    assert repair.declined(None, 'another-source', provider) == ''
    assert repair.declined(None, source, 'anthropic:claude_code') == ''
    template = {'call': {'tool': 'g6_cloud_grant', 'arguments': {'source': '<source>', 'provider': '<provider>'}}}
    assert repair.suppress_declined_dialogs(template, None) == template
    assert repair.suppress_declined_dialogs(template, object()) == template
    for session in (None, object()):
        assert repair.consent_block(session)['call'] == template['call']
        unrelated = policy.Source.text('another-source', 'file', 'synthetic')
        assert repair.consent_block(session, (unrelated,), provider)['call'] == template['call']


def test_repair2_relative_decline_reply_lists_recorded_scopes(tmp_path, monkeypatch):
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent

    monkeypatch.chdir(tmp_path)
    (tmp_path / 'repository').mkdir()
    tools = {}

    class Server:
        def tool(self):
            return lambda fn: tools.setdefault(fn.__name__, fn)

    async def decline(*a, **k):
        return Consent('declined')

    monkeypatch.setattr(adapter, 'request_consent', decline)
    adapter.register(Server(), object)
    with policy.collect_sources() as capture:
        capture.client = ('openai:codex', object())
        capture.client_roots = (tmp_path,)
        result = asyncio.run(tools['g6_cloud_grant']('repository', 'openai:codex', SimpleNamespace(session=object())))
    rendered = json.dumps(result)
    assert policy.repository_source(tmp_path / 'repository') in rendered
    assert 'repository' in rendered and 'Recorded source identifiers' in rendered


@pytest.mark.parametrize('negative', ['revoke', 'decline'])
def test_repair2_partial_relative_negative_failure_vetoes_all_scopes(tmp_path, monkeypatch, negative):
    monkeypatch.chdir(tmp_path)
    name = 'repository-' + uuid4().hex
    (tmp_path / name).mkdir()
    provider = 'openai:codex'
    scope = policy.repository_source(tmp_path / name)
    append = policy._append

    def fail_folder(ledger, kind, body):
        if kind == 'revoke' and body['source'] == scope:
            raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: synthetic folder write failure')
        return append(ledger, kind, body)

    with monkeypatch.context() as patch:
        patch.setattr(policy, '_append', fail_folder)
        if negative == 'revoke':
            assert policy.revoke(name, provider)['sources'] == [name]
        else:
            recorded = []
            assert policy._decline(name, provider, '', recorded) == 'declined'
            assert recorded == [name]
    assert policy.preview(name, provider)[1]
    assert policy.preview(scope, provider) == (False, '')
    assert policy.suspended(provider)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        _no_send(tmp_path, tmp_path / name)


@pytest.mark.parametrize('session', [None, object()])
def test_repair2_unsaved_dialog_does_not_change_other_guidance(monkeypatch, session):
    from g6.mcp import cloud_consent as adapter, repair
    from g6.mcp.consent import Consent

    monkeypatch.setattr(policy, '_LOCAL_CONSENT', {})
    monkeypatch.setattr(repair, '_LOCAL', policy._LOCAL_CONSENT)
    source = 'source:unsaved-dialog-' + uuid4().hex
    provider = 'openai:codex'

    async def decline(*a, **k):
        return Consent('declined')

    def cannot_write(*a):
        raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: synthetic failed write')

    monkeypatch.setattr(adapter, 'request_consent', decline)
    monkeypatch.setattr(policy, '_append', cannot_write)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=session), source, provider))
    assert 'decline could not be saved' in result['message']
    assert repair.declined(session, source, provider) == 'declined-unsaved'
    assert repair.consent_block(session)['call'] is not None
    other = policy.Source.text('another-source', 'file', 'synthetic')
    assert repair.consent_block(session, (other,), provider)['call'] is not None


@pytest.mark.parametrize('negative', ['revoke', 'decline'])
def test_repair2_write_failure_sets_veto_before_releasing_ledger(monkeypatch, negative):
    source = 'source:locked-negative-' + uuid4().hex
    provider = 'openai:codex'
    locked = policy._locked

    @contextmanager
    def witnessed_lock():
        with locked() as ledger:
            try:
                yield ledger
            except llm.LLMError:
                assert policy.unsaved_decline(source, provider), 'veto missing while failed writer still holds lock'
                raise

    def cannot_write(*a):
        raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: synthetic failed write')

    monkeypatch.setattr(policy, '_locked', witnessed_lock)
    monkeypatch.setattr(policy, '_append', cannot_write)
    with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
        if negative == 'revoke':
            policy.revoke(source, provider)
        else:
            policy._decline(source, provider, '')


@pytest.mark.parametrize('negative', ['revoke', 'decline'])
@pytest.mark.parametrize('provider', ['openai:codex', 'anthropic:claude_code', 'openai:api'])
@pytest.mark.parametrize('error', [ValueError, OSError, RuntimeError])
def test_repair3_named_negative_precedes_refusing_root_lookup(tmp_path, monkeypatch, negative, provider, error):
    """A refusing extra root cannot erase the named decision or an earlier folder match."""
    server, refused, later = (tmp_path / part for part in ('server', 'absent-drive-stand-in', 'later'))
    server.mkdir()
    later.mkdir()
    name = 'repository-' + uuid4().hex
    (server / name).mkdir()
    (later / name).mkdir()
    monkeypatch.chdir(server)
    scopes = [name, policy.repository_source(server / name)]
    append, resolve, events = policy._append, policy.contained, []

    def record(ledger, kind, body):
        if kind == 'revoke':
            events.append(('write', body['source']))
        return append(ledger, kind, body)

    def refusing(root, value, **kwargs):
        if str(value) == name:
            events.append(('lookup', str(root)))
            if root == refused:
                raise error('synthetic absent drive lookup refusal')
        return resolve(root, value, **kwargs)

    monkeypatch.setattr(policy, '_append', record)
    monkeypatch.setattr(policy, 'contained', refusing)
    with policy.collect_sources() as capture:
        capture.client = ('openai:codex', object())
        capture.client_roots = (refused, later)
        if negative == 'revoke':
            result = policy.revoke(name, provider)
            assert result['sources'] == scopes
        else:
            recorded = []
            assert policy._decline(name, provider, '', recorded) == 'declined'
            assert recorded == scopes
    assert events[:2] == [('write', policy.SUSPENSION_SOURCE), ('write', name)]
    assert ('lookup', str(refused)) not in events and ('lookup', str(later)) not in events
    for scope in scopes:
        allowed, revision = policy.preview(scope, provider)
        assert not allowed and revision, 'a negative was dropped'


@pytest.mark.parametrize('negative', ['revoke', 'decline'])
def test_repair3_opaque_negative_survives_refusing_server_folder(tmp_path, monkeypatch, negative):
    name, provider = 'notes-' + uuid4().hex, 'openai:api'
    assert policy._grant(name, provider, '', 'synthetic attribution') == 'granted'
    monkeypatch.chdir(tmp_path)
    resolve = policy.contained

    def refusing(root, value, **kwargs):
        if str(value) == name:
            raise ValueError('synthetic linked server folder')
        return resolve(root, value, **kwargs)

    monkeypatch.setattr(policy, 'contained', refusing)
    if negative == 'revoke':
        assert policy.revoke(name, provider)['sources'] == [name]
    else:
        assert policy._decline(name, provider, '') == 'declined'
    ref = policy.Source.text(name, 'record', 'synthetic')
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        with policy.admission(provider, (ref,), policy.sha256('payload')):
            pass


def test_repair3_relative_revoke_skips_real_linked_root(tmp_path, monkeypatch):
    import os
    target, link, server = (tmp_path / part for part in ('target', 'link', 'server'))
    target.mkdir()
    server.mkdir()
    name = 'repository-' + uuid4().hex
    (server / name).mkdir()
    monkeypatch.chdir(server)
    if os.name == 'nt':
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)
    try:
        with policy.collect_sources() as capture:
            capture.client = ('openai:codex', object())
            capture.client_roots = (link,)
            result = policy.revoke(name, 'openai:codex')
        assert result['sources'] == [name, policy.repository_source(server / name)]
    finally:
        (os.rmdir if os.name == 'nt' else os.unlink)(link)
    assert not link.exists()


@pytest.mark.parametrize('name', ['con', 'aux.v2', 'repository.'])
def test_repair3_refused_windows_name_still_records_opaque_negative(tmp_path, monkeypatch, name):
    monkeypatch.chdir(tmp_path)
    assert policy.revoke(name, 'openai:api')['sources'] == [name]
    assert policy.preview(name, 'openai:api')[1]


@pytest.mark.parametrize('name', ['unrecorded', 'repositories', 'model_inputs', 'agent_environment', 'jobs',
    'workflows', 'missions', 'improvement', 'host_configuration', 'completion_history', 'component_catalogue',
    'component_data', 'consent_metadata', 'g6_operational'])
@pytest.mark.parametrize('negative', ['revoke', 'decline'])
def test_repair3_g6_scope_names_are_never_folders(tmp_path, monkeypatch, name, negative):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / name
    folder.mkdir()
    scope, provider = policy.repository_source(folder), 'openai:api'
    assert policy._grant(scope, provider, '', 'synthetic exact repository grant') == 'granted'
    granted_revision = policy.preview(scope, provider)[1]
    assert policy._grant(name, provider, '', 'synthetic exact record grant') == 'granted'
    resolve, looked_up = policy.contained, []

    def observe(root, value, **kwargs):
        if str(value) == name:
            looked_up.append(value)
        return resolve(root, value, **kwargs)

    monkeypatch.setattr(policy, 'contained', observe)
    if negative == 'revoke':
        assert policy.revoke(name, provider)['sources'] == [name]
    else:
        recorded = []
        assert policy._decline(name, provider, '', recorded) == 'declined'
        assert recorded == [name]
    assert looked_up == [], 'a G6 scope name was read as a folder'
    allowed, revision = policy.preview(name, provider)
    assert not allowed and revision
    ref = policy.Source.text(scope, 'file', 'synthetic')
    # N-4 (owner ruling 2026-12-01): the no withdrew the folder's grant; the folder was never recorded.
    # LEAD NOTE 2026-12-01 (G-1): a withdrawn row keeps its own revision, so a grant accepted after a "no" is recorded.
    assert policy.preview(scope, provider) == (False, granted_revision)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        with policy.admission(provider, (ref,), policy.sha256('payload')):
            pass


@pytest.mark.parametrize('negative', ['revoke', 'decline'])
@pytest.mark.parametrize('failed_scope', ['name', 'first-folder'])
def test_repair3_failed_write_vetoes_even_later_intended_folders(tmp_path, monkeypatch, negative, failed_scope):
    name, provider = 'repository-' + uuid4().hex, 'openai:codex'
    server, client = tmp_path / 'server', tmp_path / 'client'
    for root in (server, client):
        (root / name).mkdir(parents=True)
    monkeypatch.chdir(server)
    scopes = [name, policy.repository_source(server / name), policy.repository_source(client / name)]
    failed = scopes[0 if failed_scope == 'name' else 1]
    append = policy._append

    def cannot_write(ledger, kind, body):
        if kind == 'revoke' and body['source'] == failed:
            raise RuntimeError('synthetic arbitrary writer error')
        return append(ledger, kind, body)

    monkeypatch.setattr(policy, '_append', cannot_write)
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (client,)
        if failed_scope == 'name':
            with pytest.raises(llm.LLMError, match=policy.STATE_UNAVAILABLE):
                if negative == 'revoke':
                    policy.revoke(name, provider)
                else:
                    policy._decline(name, provider, '')
            assert policy.unsaved_decline(name, provider)
            # F-4: the saved suspension covers the provider; only the failed exact name needs a memo.
            assert not policy.unsaved_suspension(provider)
        elif negative == 'revoke':
            assert policy.revoke(name, provider)['sources'] == [name]
        else:
            assert policy._decline(name, provider, '') == 'declined'
    assert not any(policy.unsaved_decline(scope, provider) for scope in scopes[1:])
    for root in (server, client):
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            _no_send(root, root / name)


@pytest.mark.parametrize('error', [ValueError, RuntimeError])
def test_repair3_dialog_any_negative_error_says_unsaved_and_vetoes(monkeypatch, error):
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent
    name, provider = 'notes-' + uuid4().hex, 'openai:codex'

    async def decline(*args, **kwargs):
        return Consent('declined')

    def cannot_decline(*args, **kwargs):
        raise error('synthetic adapter negative error')

    monkeypatch.setattr(adapter, 'request_consent', decline)
    monkeypatch.setattr(policy, '_decline', cannot_decline)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), name, provider))
    assert 'decline could not be saved' in result['message'] and 'nothing was sent' in result['message']
    assert policy.unsaved_decline(name, provider)


@pytest.mark.parametrize('negative', ['revoke', 'decline'])
def test_repair3_relative_negative_public_reply_explains_folder(tmp_path, monkeypatch, negative):
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent
    monkeypatch.chdir(tmp_path)
    name = 'repository-' + uuid4().hex
    (tmp_path / name).mkdir()
    tools = {}

    class Server:
        def tool(self):
            return lambda fn: tools.setdefault(fn.__name__, fn)

    async def decline(*args, **kwargs):
        return Consent('declined')

    monkeypatch.setattr(adapter, 'request_consent', decline)
    adapter.register(Server(), object)
    if negative == 'revoke':
        result = tools['g6_cloud_revoke'](name, 'openai:codex')
    else:
        result = asyncio.run(tools['g6_cloud_grant'](name, 'openai:codex', SimpleNamespace(session=object())))
    rendered = json.dumps(result).lower()
    assert 'folder of that name was recorded too' in rendered
    assert policy.repository_source(tmp_path / name) in rendered


def test_repair3_later_grant_names_unsaved_revocation(monkeypatch):
    from g6.mcp import cloud_consent as adapter
    name, provider = 'notes-' + uuid4().hex, 'openai:codex'

    def cannot_write(*args):
        raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: synthetic write failure')

    monkeypatch.setattr(policy, '_append', cannot_write)
    with pytest.raises(llm.LLMError):
        policy.revoke(name, provider)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), name, provider))
    assert 'revocation could not be saved' in result['message']


def test_repair3_failed_folder_revoke_blocks_exemption_but_exact_grant_wins(tmp_path, monkeypatch):
    folder = tmp_path / ('parent-' + uuid4().hex)
    child = folder / 'repository'
    child.mkdir(parents=True)
    provider = 'openai:codex'

    def cannot_write(*args):
        raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: synthetic write failure')

    with monkeypatch.context() as patch:
        patch.setattr(policy, '_append', cannot_write)
        with pytest.raises(llm.LLMError):
            policy.revoke(str(folder), provider)
    source = policy.Source.text(policy.repository_source(child), 'file', 'synthetic')
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (tmp_path,)
        policy.client_repository(child)
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            policy.refuse_unshared(provider, (source,), calling_client=True)
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            with policy.admission(provider, (source,), policy.sha256('payload'), calling_client=True):
                pass
        assert policy.disclosures() == []
        assert policy._grant(source.source_id, provider, '', 'synthetic exact grant') == 'granted'
        policy.refuse_unshared(provider, (source,), calling_client=True)
        with policy.admission(provider, (source,), policy.sha256('payload'), calling_client=True):
            pass
        assert policy.disclosures()[-1]['sources'][0]['basis'] == 'grant'


def test_repair3_dialog_decline_survives_refusing_root(tmp_path, monkeypatch):
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent
    monkeypatch.chdir(tmp_path)
    name = 'repository-' + uuid4().hex
    (tmp_path / name).mkdir()
    refused = tmp_path / 'absent-drive-stand-in'
    resolve = policy.contained

    def refusing(root, value, **kwargs):
        if root == refused:
            raise ValueError('synthetic absent drive')
        return resolve(root, value, **kwargs)

    async def decline(*args, **kwargs):
        return Consent('declined')

    monkeypatch.setattr(policy, 'contained', refusing)
    monkeypatch.setattr(adapter, 'request_consent', decline)
    with policy.collect_sources() as capture:
        capture.client = ('openai:codex', object())
        capture.client_roots = (tmp_path, refused)
        result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), name, 'openai:codex'))
        scope = policy.repository_source(tmp_path / name)
        assert result['sources'] == [name, scope]
        assert policy.preview(name, 'openai:codex')[1]
        policy.client_repository(name)
        source = policy.Source.text(scope, 'file', 'synthetic')
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            with policy.admission('openai:codex', (source,), policy.sha256('payload'), calling_client=True):
                pass


def test_repair3_revoke_tool_with_protocol_roots_skips_refused_root(tmp_path, monkeypatch):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server
    monkeypatch.chdir(tmp_path)
    name = 'repository-' + uuid4().hex
    (tmp_path / name).mkdir()
    refused = tmp_path / 'absent-drive-stand-in'
    resolve = policy.contained

    def refusing(root, value, **kwargs):
        if root == refused:
            raise ValueError('synthetic absent drive')
        return resolve(root, value, **kwargs)

    monkeypatch.setattr(policy, 'contained', refusing)
    server = build_server()

    async def revoke_in_client():
        async with Client(server, roots=[tmp_path.as_uri(), refused.as_uri()],
                          client_info=Implementation(name='codex', version='test')) as client:
            return await client.call_tool('g6_cloud_revoke', {'source': name, 'provider': 'openai:codex'},
                                          raise_on_error=False)

    result = asyncio.run(revoke_in_client())
    assert result.structured_content['result']['sources'] == [name, policy.repository_source(tmp_path / name)]
    with policy.collect_sources() as capture:
        capture.client = ('openai:codex', object())
        capture.client_roots = (tmp_path, refused)
        policy.client_repository(name)
        source = policy.Source.text(policy.repository_source(name), 'file', 'synthetic')
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            with policy.admission('openai:codex', (source,), policy.sha256('payload'), calling_client=True):
                pass


def test_repair3_revoke_followup_guidance_names_revocation(monkeypatch):
    from g6.mcp import cloud_consent as adapter, repair
    name, provider = 'notes-' + uuid4().hex, 'openai:codex'

    def cannot_write(*args):
        raise llm.LLMError(f'{policy.STATE_UNAVAILABLE}: synthetic write failure')

    monkeypatch.setattr(policy, '_append', cannot_write)
    with pytest.raises(llm.LLMError):
        policy.revoke(name, provider)
    tools = {}

    class Server:
        def tool(self):
            return lambda fn: tools.setdefault(fn.__name__, fn)

    adapter.register(Server(), object)
    session = object()
    reply = asyncio.run(tools['g6_cloud_grant'](name, provider, SimpleNamespace(session=session)))
    repaired, _ = repair.observed('g6_cloud_grant', {'source': name, 'provider': provider}, reply, session)
    assert 'revocation could not be saved' in repaired['repair']['step']
    assert 'decline' not in json.dumps(repaired).lower()


# Owner ruling 2026-11-30: a provider's entire negative history gates the exemption.
_NO_PROVIDER = 'openai:codex'
_NO_SENTINEL = 'g6_calling_client_suspended'
_NO_WORDS = ('Automatic sharing with openai:codex was switched off by an earlier "no"; '
             'each source now needs its own grant.')
_NO_REPLY = _NO_WORDS + ' Every earlier grant for openai:codex was withdrawn too.'  # N-4: owner ruling 2026-12-01


@pytest.fixture(autouse=True)
def isolated_no_memos(monkeypatch, request):
    if request.node.name.startswith('test_no_'):
        from g6.mcp import repair
        monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
        monkeypatch.setattr(policy, '_LOCAL_CONSENT', {})
        monkeypatch.setattr(repair, '_LOCAL', policy._LOCAL_CONSENT)


def _no_send(root, repo, provider=_NO_PROVIDER, *, supplied=(), calling_client=True):
    with policy.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (root,)
        policy.client_repository(repo)
        refs = (policy.Source.text(policy.repository_source(repo), 'file', 'synthetic'),)
        with policy.admission(provider, refs, policy.sha256('payload'), supplied=supplied,
                              calling_client=calling_client):
            pass
    return policy.disclosures()[-1]['sources'][0]['basis']


def _no_tools():
    from g6.mcp import cloud_consent as adapter
    tools = {}

    class Server:
        def tool(self):
            return lambda fn: tools.setdefault(fn.__name__, fn)

    adapter.register(Server(), object)
    return tools


@pytest.mark.parametrize('negative', ['revoke', 'decline', 'dialog'])
@pytest.mark.parametrize('shape', ['opaque', 'absent', 'refused', 'g6-scope', 'inside', 'own-name',
                                   'other-client', 'no-client'])
def test_no_r1_every_name_and_client_suspends_provider(tmp_path, monkeypatch, negative, shape):
    root, repo = tmp_path / 'root', tmp_path / 'root/project'
    (repo / 'secrets').mkdir(parents=True)
    monkeypatch.chdir(repo)
    assert _no_send(root, repo) == 'calling_client'
    name = {'opaque': 'unrelated', 'absent': str(root / 'absent'), 'refused': '..',
            'g6-scope': 'workflows', 'inside': './secrets', 'own-name': 'project',
            'other-client': 'unrelated', 'no-client': 'unrelated'}[shape]
    if negative == 'dialog':
        from g6.mcp import cloud_consent as adapter
        from g6.mcp.consent import Consent
        # The resolver may start refusing after a dialog has already opened.
        source_id = policy.source_id
        if shape == 'refused':
            monkeypatch.setattr(policy, 'source_id', lambda source: 'dialog-scope' if source == name else source_id(source))

        async def decline(*args, **kwargs):
            monkeypatch.setattr(policy, 'source_id', source_id)
            return Consent('declined')

        monkeypatch.setattr(adapter, 'request_consent', decline)
    with policy.collect_sources() as capture:
        capture.client = None if shape == 'no-client' else (
            'anthropic:claude_code' if shape == 'other-client' else _NO_PROVIDER, object())
        capture.client_roots = (repo,)
        try:
            if negative == 'revoke':
                policy.revoke(name, _NO_PROVIDER)
            elif negative == 'decline':
                policy._decline(name, _NO_PROVIDER, '')
            else:
                asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), name, _NO_PROVIDER))
        except ValueError:
            pass
    before = policy.disclosures()
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        _no_send(root, repo)
    assert policy.disclosures() == before


def test_no_r2_history_survives_grants_and_fresh_import(tmp_path):
    import importlib.util
    import sys
    root, repo, second = tmp_path, tmp_path / 'one', tmp_path / 'two'
    repo.mkdir()
    second.mkdir()
    policy.revoke('opaque', _NO_PROVIDER)
    # Even a later exact grant of the negative's own name cannot erase its history.
    assert policy._grant('opaque', _NO_PROVIDER, policy.preview('opaque', _NO_PROVIDER)[1], 'person') == 'granted'
    scope = policy.repository_source(repo)
    assert policy._grant(scope, _NO_PROVIDER, '', 'person') == 'granted'
    assert _no_send(root, repo) == 'grant'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        _no_send(root, second)
    # Fresh module state over the same ledger; do not reload live dataclasses in place.
    spec = importlib.util.spec_from_file_location('g6_no_fresh', policy.__file__)
    fresh = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = fresh
    try:
        spec.loader.exec_module(fresh)
        with fresh.collect_sources() as capture:
            capture.client = (_NO_PROVIDER, object())
            capture.client_roots = (root,)
            fresh.client_repository(second)
            ref = fresh.Source.text(fresh.repository_source(second), 'file', 'synthetic')
            with pytest.raises(llm.LLMError, match=policy.REQUIRED):
                with fresh.admission(_NO_PROVIDER, (ref,), fresh.sha256('payload'), calling_client=True):
                    pass
    finally:
        sys.modules.pop(spec.name)


def test_no_r2_old_history_not_only_the_reserved_row(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    with policy._locked() as ledger:
        policy._append(ledger, 'revoke', {'source': 'legacy', 'provider': _NO_PROVIDER, 'time': policy._time()})
    assert policy._grant('legacy', _NO_PROVIDER, policy.preview('legacy', _NO_PROVIDER)[1], 'person') == 'granted'
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        _no_send(tmp_path, repo)


def test_no_r3_suspension_precedes_refused_name_and_reply(tmp_path, monkeypatch):
    resolve = policy.source_id
    checked = []

    def refuse(source):
        if source == './refused':
            rows = [json.loads(line) for line in policy.ledger_path().read_text().splitlines()]
            assert rows[0]['body']['source'] == _NO_SENTINEL
            checked.append(True)
            raise ValueError('synthetic refused name')
        return resolve(source)

    monkeypatch.setattr(policy, 'source_id', refuse)
    reply = _no_tools()['g6_cloud_revoke']('./refused', _NO_PROVIDER)
    assert checked
    assert reply['error'] == ('[G6_E_CLOUD_CONSENT_INPUT] The source name was refused. '
        # N-4 (owner ruling 2026-12-01): the reply states the withdrawal.
        'Automatic sharing with openai:codex is now off; each source now needs its own grant. '
        'Every earlier grant for openai:codex was withdrawn too.')
    assert 'nothing was shared' not in json.dumps(reply)


def test_no_r3_reserved_id_never_granted_or_looked_up(tmp_path, monkeypatch):
    from g6.mcp import cloud_consent as adapter
    (tmp_path / _NO_SENTINEL).mkdir()
    monkeypatch.chdir(tmp_path)
    resolve, looked = policy.contained, []

    def observe(root, value, **kwargs):
        if str(value) == _NO_SENTINEL:
            looked.append(value)
        return resolve(root, value, **kwargs)

    async def no_dialog(*args, **kwargs):
        pytest.fail('reserved id opened a grant dialog')

    monkeypatch.setattr(policy, 'contained', observe)
    monkeypatch.setattr(adapter, 'request_consent', no_dialog)
    policy.revoke(_NO_SENTINEL, _NO_PROVIDER)
    result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), _NO_SENTINEL, _NO_PROVIDER))
    assert result == {'status': 'invalid', 'code': 'G6_E_CLOUD_CONSENT_INPUT',
                      'message': 'This source identifier is reserved for automatic-sharing suspension and cannot be granted.'}
    assert looked == []


@pytest.mark.parametrize('failure', ['lock', 'write', 'unreadable', 'unknown-folder'])
def test_no_r4_failed_suspension_veto_is_home_bound(tmp_path, monkeypatch, failure):
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    repo = tmp_path / 'repo'
    repo.mkdir()
    first, second = tmp_path / 'first-home', tmp_path / 'second-home'
    monkeypatch.setenv('G6_HOME', str(first))
    assert _no_send(tmp_path, repo) == 'calling_client'

    def fail(*args, **kwargs):
        raise OSError('synthetic suspension failure')

    with monkeypatch.context() as patch:
        patch.setattr(policy, {'lock': '_take', 'write': '_append', 'unreadable': '_open',
                               'unknown-folder': 'ledger_path'}[failure], fail)
        reply = _no_tools()['g6_cloud_revoke']('unrelated', _NO_PROVIDER)
    assert reply['error'] == ('[G6_E_CLOUD_CONSENT_STATE] The revocation could not be saved. '
        # N-4 (2026-12-01): a failed no refuses earlier grants too.
        'This process will refuse automatic sharing with openai:codex until it ends. '
        'It refuses earlier grants for openai:codex too; a source the person grants again in this process can be shared. '
        'Tell the person.')
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        _no_send(tmp_path, repo)
    monkeypatch.setenv('G6_HOME', str(second))
    if failure == 'unknown-folder':
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            _no_send(tmp_path, repo)
    else:
        assert _no_send(tmp_path, repo) == 'calling_client'


@pytest.mark.parametrize('provider', ['codex', 'openai', 'OPENAI:CODEX'])
def test_no_r5_invalid_provider_real_tool_records_nothing(tmp_path, provider):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server

    async def revoke_invalid_over_mcp():
        async with Client(build_server(), client_info=Implementation(name='codex', version='test')) as client:
            return (await client.call_tool('g6_cloud_revoke', {'source': 'unrelated', 'provider': provider},
                                          raise_on_error=False)).structured_content

    reply = asyncio.run(revoke_invalid_over_mcp())
    assert reply['error'] == ('[G6_E_CLOUD_CONSENT_INPUT] Use a provider id of the form '
        'openai:codex, anthropic:claude_code, openai:api, anthropic:api, openrouter:api, or endpoint:<64 lowercase hex digits>. '
        'For this calling client, use openai:codex.')
    assert not policy.ledger_path().exists()


@pytest.mark.parametrize('other', ['anthropic:claude_code', 'openai:api'])
def test_no_r6_provider_separation_exact_grants_and_supplied_bytes(tmp_path, other):
    repo = tmp_path / 'repo'
    repo.mkdir()
    scope = policy.repository_source(repo)
    policy.revoke('unrelated', other)
    assert _no_send(tmp_path, repo) == 'calling_client'
    for provider in (_NO_PROVIDER, other):
        assert policy._grant(scope, provider, '', 'person') == 'granted'
    policy.revoke('another-name', _NO_PROVIDER)
    # N-4 (owner ruling 2026-12-01): the no withdrew this provider's grant; the other provider's stays.
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        _no_send(tmp_path, repo, _NO_PROVIDER)
    assert _no_send(tmp_path, repo, other) == 'grant'
    # LEAD NOTE 2026-12-01 (G-1): a withdrawn row keeps its own revision, so a grant accepted after a "no" is recorded.
    assert policy._grant(scope, _NO_PROVIDER, policy.preview(scope, _NO_PROVIDER)[1], 'person') == 'granted'
    assert _no_send(tmp_path, repo, _NO_PROVIDER) == 'grant'
    text = 'exact task bytes'
    ref = policy.Source.text(policy.input_source(text), 'input', text)
    with policy.admission(_NO_PROVIDER, (ref,), policy.sha256(text), supplied=(ref.source_id,), calling_client=True):
        pass
    assert policy.disclosures()[-1]['sources'][0]['basis'] == 'client-supplied'
    policy.revoke(scope, _NO_PROVIDER)
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        _no_send(tmp_path, repo)


def test_no_r7_revoke_decline_status_and_refusal_whole_words(tmp_path, monkeypatch):
    from g6.mcp import cloud_consent as adapter, repair
    from g6.mcp.consent import Consent
    repo = tmp_path / 'repo'
    repo.mkdir()
    tools = _no_tools()
    result = tools['g6_cloud_revoke']('unrelated', _NO_PROVIDER)['result']
    assert result['message'] == _NO_REPLY  # N-4: owner ruling 2026-12-01
    with pytest.raises(llm.LLMError) as refused:
        _no_send(tmp_path, repo)
    assert str(refused.value) == (policy.REQUIRED + ': ' + policy.WITHHELD +
        f' Withheld source identifiers: {policy.repository_source(repo)}. Provider: {_NO_PROVIDER}. ' + _NO_WORDS)
    step = repair.consent_block(object(), (policy.Source.text(policy.repository_source(repo), 'file', 'synthetic'),),
                                _NO_PROVIDER)['step']
    assert step == (_NO_WORDS + ' Call g6_cloud_grant for each source; the person answers in the client dialog.')
    status = tools['g6_disclosures']()['suspended_providers']
    with policy._locked() as ledger:
        since = next(r['body']['time'] for r in ledger.entries() if r['kind'] == 'revoke')
    assert status == [{'provider': _NO_PROVIDER, 'since': since}]

    async def decline(*args, **kwargs):
        return Consent('declined')

    monkeypatch.setattr(adapter, 'request_consent', decline)
    reply = asyncio.run(tools['g6_cloud_grant']('dialog-name', _NO_PROVIDER, SimpleNamespace(session=object())))
    assert reply['error'] == ('[' + policy.REQUIRED + '] The person declined sharing; no data was sent. '
        'Recorded source identifiers: dialog-name. ' + _NO_REPLY)  # N-4: owner ruling 2026-12-01


def test_no_r1_real_declined_dialog_suspends_unrelated_repository(tmp_path, monkeypatch):
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent
    repo = tmp_path / 'repo'
    repo.mkdir()
    assert _no_send(tmp_path, repo) == 'calling_client'

    async def decline(*args, **kwargs):
        return Consent('declined')

    monkeypatch.setattr(adapter, 'request_consent', decline)
    reply = asyncio.run(_no_tools()['g6_cloud_grant']('unrelated', _NO_PROVIDER, SimpleNamespace(session=object())))
    assert _NO_WORDS in reply['error']
    before = policy.disclosures()
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        _no_send(tmp_path, repo)
    assert policy.disclosures() == before


def test_no_r3_extra_folder_lookup_is_outside_lock_and_cannot_fail_no(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'folder').mkdir()
    lookup = policy._negative_sources
    observed = []

    def witness(name):
        assert policy._CURRENT is None, 'optional folder lookup held the consent lock'
        assert policy.preview(name, _NO_PROVIDER)[1], 'named row not written before extra lookup'
        observed.append(True)
        return lookup(name)

    monkeypatch.setattr(policy, '_negative_sources', witness)
    result = policy.revoke('folder', _NO_PROVIDER)
    assert observed and result['sources'] == ['folder', policy.repository_source(tmp_path / 'folder')]
    monkeypatch.setattr(policy, '_negative_sources', lambda name: (_ for _ in ()).throw(ValueError('optional refusal')))
    assert policy.revoke('other', _NO_PROVIDER)['status'] == 'revoked'


@pytest.mark.parametrize('failure', ['lock', 'write', 'unreadable'])
def test_no_r4_dialog_failure_whole_words_and_provider_veto(tmp_path, monkeypatch, failure):
    from g6.mcp import cloud_consent as adapter
    from g6.mcp.consent import Consent
    monkeypatch.setattr(policy, '_UNSAVED_NEGATIVES', {})
    repo = tmp_path / 'repo'
    repo.mkdir()

    def fail(*args, **kwargs):
        raise OSError('synthetic failure after person declines')

    async def decline(*args, **kwargs):
        monkeypatch.setattr(policy, {'lock': '_take', 'write': '_append', 'unreadable': '_open'}[failure], fail)
        return Consent('declined')

    monkeypatch.setattr(adapter, 'request_consent', decline)
    with monkeypatch.context() as patch:
        # The error starts after preview, when the dialog returns its decline.
        take, append, opened = policy._take, policy._append, policy._open
        result = asyncio.run(adapter.request_grant(SimpleNamespace(session=object()), 'unrelated', _NO_PROVIDER))
        patch.setattr(policy, '_take', take)
        patch.setattr(policy, '_append', append)
        patch.setattr(policy, '_open', opened)
        assert result['message'] == ('The decline could not be saved; nothing was sent. '
            # N-4 (2026-12-01): a failed no refuses earlier grants too.
            'This process will refuse automatic sharing with openai:codex until it ends. '
            'It refuses earlier grants for openai:codex too; a source the person grants again in this process can be shared. '
            'Tell the person.')
        with pytest.raises(llm.LLMError, match=policy.REQUIRED):
            _no_send(tmp_path, repo)


def test_no_r7_model_refusal_keeps_suspension_in_public_repair(tmp_path):
    from g6.mcp import cloud_consent as adapter, repair
    repo = tmp_path / 'repo'
    repo.mkdir()
    policy.revoke('unrelated', _NO_PROVIDER)
    with policy.collect_sources() as capture:
        capture.client = (_NO_PROVIDER, object())
        with pytest.raises(llm.LLMError):
            _no_send(tmp_path, repo)
        refused = adapter.withheld_reply(provider=_NO_PROVIDER, sources=tuple(capture.sources))
        result, _ = repair.observed('g6_invoke', {}, refused, capture.client[1])
        assert result['repair']['step'] == (_NO_WORDS +
            ' Call g6_cloud_grant for each source; the person answers in the client dialog.')


def test_no_r3_negative_does_not_look_up_declared_roots(tmp_path, monkeypatch):
    server, root = tmp_path / 'server', tmp_path / 'declared-root'
    server.mkdir()
    root.mkdir()
    (root / 'folder').mkdir()
    monkeypatch.chdir(server)
    resolve, looked = policy.contained, []

    def witness(base, name, **kwargs):
        if base == root:
            looked.append(name)
        return resolve(base, name, **kwargs)

    monkeypatch.setattr(policy, 'contained', witness)
    with policy.collect_sources() as capture:
        capture.client = (_NO_PROVIDER, object())
        capture.client_roots = (root,)
        assert policy.revoke('folder', _NO_PROVIDER)['sources'] == ['folder']
    assert looked == [], 'a negative looked up a declared root'


def test_no_r7_suspended_repair_keeps_words_with_prior_session_decline():
    from g6.mcp import repair
    policy.revoke('unrelated', _NO_PROVIDER)
    repair.declined(None, 'other', 'anthropic:claude_code', 'declined')
    assert repair.consent_block(provider=_NO_PROVIDER)['step'] == (_NO_WORDS +
        ' The person declined sharing this source with this provider in this session. '
        'Tell the person and stop; do not reopen the dialog.')


def test_no_r3_real_revoke_needs_no_client_root_request(tmp_path, monkeypatch):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.mcp import build_server
    from g6.mcp import cloud_consent as adapter
    repo = tmp_path / 'repo'
    repo.mkdir()
    assert _no_send(tmp_path, repo) == 'calling_client'

    async def refusing_roots(session):
        raise RuntimeError('synthetic failed roots request')

    async def revoke_without_roots():
        async with Client(build_server(), client_info=Implementation(name='codex', version='test')) as client:
            return await client.call_tool('g6_cloud_revoke', {'source': 'unrelated', 'provider': _NO_PROVIDER},
                                          raise_on_error=False)

    monkeypatch.setattr(adapter, 'client_roots', refusing_roots)
    reply = asyncio.run(revoke_without_roots())
    before = policy.disclosures()
    with pytest.raises(llm.LLMError, match=policy.REQUIRED):
        _no_send(tmp_path, repo)
    assert policy.disclosures() == before
    assert reply.structured_content['result']['status'] == 'revoked'
