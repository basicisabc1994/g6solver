# SPDX-License-Identifier: Apache-2.0
"""Intent candidates over MCP, as a person's agent reaches them (0.3.0 deferral 6b).

``g6_premortem`` returns candidate behaviours, each with its origin, and one behaviour question; the person's answer
through ``g6_confirm_behaviour`` (the client's own dialog) is the only thing that turns a candidate into a stated case.
``g6_review_patch`` with requirements omitted shows the same candidates and runs their checks as proposals only. A
model is asked only through G6's shared reader and only where the consent rules let the send through: FakeLLM stands
in for the model, and a caller G6 does not know is never sent to. No real model, network or dialog is used.
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import types
from pathlib import Path

import pytest

from g6.core.llm import FakeLLM
from g6.invariants import check_envelope

pytestmark = pytest.mark.usefixtures('declared_mcp_grants')

fastmcp = pytest.importorskip('fastmcp')
from fastmcp import Client  # noqa: E402

from g6.harness import patch_review, verification_proposer, verification_search as vs  # noqa: E402
from g6.mcp import build_server  # noqa: E402
from tests.harness.test_proposed_checks import result  # noqa: E402

TASK = 'Fix add(a, b) so that add(2, 3) == 5 and add(-2, -3) == -5 without changing the existing API'
CALC = 'def add(a, b):\n    return a + b\n'
TEST = 'from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n'
PROPOSAL = {'text': 'add returns zero when signs cancel', 'kind': 'example', 'function': 'calc.add',
            'cases': [{'args': [-2, 2], 'returns': 0}]}


def data(reply) -> dict:
    return reply.data if isinstance(reply.data, dict) else reply.structured_content


def answering(**content):
    async def handler(message, response_type, params, context):
        return dict(content)
    return handler


class Remote:
    """A model caller G6 does not know: the consent rules never let a send to it through."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def complete(self, system: str, user: str, *, max_tokens: int = 2048) -> str:
        self.calls.append(user)
        return json.dumps({'value': [PROPOSAL]})


class Rig:
    def __init__(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
        monkeypatch.delenv('G6_DISABLE_LLM', raising=False)
        self.monkeypatch = monkeypatch
        self.repo = tmp_path / 'project'
        for rel, text in {'calc.py': CALC, 'tests/test_calc.py': TEST}.items():
            (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / rel).write_text(text, encoding='utf-8', newline='\n')
        for args in (('init', '-q'), ('add', '.'), ('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.test',
                                                    'commit', '-q', '-m', 'base')):
            subprocess.run(['git', *args], cwd=self.repo, check=True, capture_output=True)
        self.server = build_server()

    def model(self, caller) -> None:
        """The caller G6 resolves as its default model (as the review's proposer resolves it)."""
        self.monkeypatch.setattr(verification_proposer, 'default_caller', lambda: caller)

    def call(self, tool: str, handler=None, **arguments) -> dict:
        async def flow():
            client = Client(self.server, elicitation_handler=handler) if handler else Client(self.server)
            async with client:
                return data(await client.call_tool(tool, arguments))
        return asyncio.run(flow())

    def premortem(self) -> dict:
        return self.call('g6_premortem', repo=str(self.repo), task=TASK)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    return Rig(tmp_path, monkeypatch)


def test_the_premortem_tool_returns_candidates_with_their_origin_and_one_behaviour_question(rig):
    rig.model(FakeLLM(default=json.dumps({'value': [PROPOSAL]})))
    got = rig.premortem()
    assert check_envelope(got) == [] and got['completion_state'] == 'qualified-draft'
    candidates = got['standard']
    assert {c['origin'] for c in candidates} >= {'task_text', 'model_proposal'}
    assert all(c['status'] == 'candidate' and 'confirmed_by' not in c for c in candidates)
    assert got['model_calls'] == 1
    assert any(m['kind'] == 'candidate_standard' and m['by'] == 'model' for m in got['mechanisms'])
    assert got['question']['candidate']['requirement_id'] in {c['id'] for c in candidates}
    assert got['questions'][0] == got['question']['text'] and len(got['questions']) <= 3


def test_the_premortem_never_sends_to_a_model_the_person_shared_nothing_with(rig):
    remote = Remote()
    rig.model(remote)
    got = rig.premortem()
    assert remote.calls == [] and got['model_calls'] == 0
    assert [m['reason'] for m in got['mechanisms']] == ['consent not given']
    assert got['standard'] and not any(c['origin'] == 'model_proposal' for c in got['standard'])


def test_only_the_persons_answer_in_the_dialog_states_a_candidate(rig):
    got = rig.premortem()
    question = got['question']['candidate']
    confirmed = rig.call('g6_confirm_behaviour', answering(choice='B', name='Ada'), repo=str(rig.repo), task=TASK,
                         candidates=[question])
    assert confirmed.get('status') == 'confirmed', confirmed
    after = rig.premortem()
    stated = [c for c in after['standard'] if c['status'] == 'stated']
    assert [c['id'] for c in stated] == [question['requirement_id']]
    assert stated[0]['confirmed_by'] == 'person:Ada' and stated[0]['cases'][0]['raises'] == 'TypeError'
    assert all(c['status'] == 'candidate' for c in after['standard'] if c['id'] != question['requirement_id'])


def _stub_runs(monkeypatch, repo: Path, code: str) -> None:
    """Every run answers from the code itself, in this process: no repository code is confined or spawned."""
    def execute(change, placed, source, node, *, at_base, **kwargs):
        module = types.ModuleType('calc')
        exec(compile(CALC if at_base else code, 'calc.py', 'exec'), module.__dict__)
        if 'ast.parse' in source:   # the signature check reads files; its real executor is covered elsewhere
            return result([node])
        with monkeypatch.context() as local:
            local.setitem(sys.modules, 'calc', module)
            namespace = {}
            exec(compile(source, placed, 'exec'), namespace)
            try:
                for name, check in namespace.items():
                    if name.startswith('test_'):
                        check()
            except (AssertionError, pytest.fail.Exception):
                return result(failed=[node], messages={node: 'AssertionError: add(-2, -3) differs from -5'})
        return result([node])

    monkeypatch.setattr(vs, '_run_check', execute)
    monkeypatch.setattr(patch_review, '_execute', lambda root, ids, **kw: result(ids))
    monkeypatch.setattr(patch_review, '_execute_at_base', lambda change, ids, **kw: result(ids))
    monkeypatch.setenv('G6_W1_MODEL_FREE_PROBES', 'off')


def test_the_review_tool_given_no_requirements_shows_candidates_and_runs_their_checks_as_proposals(rig, monkeypatch):
    monkeypatch.setenv('G6_MCP_SENSITIVE', 'patch_review.review')
    broken = 'def add(a, b):\n    return a + b if a > 0 else a - b\n'
    (rig.repo / 'calc.py').write_text(broken, encoding='utf-8', newline='\n')
    _stub_runs(monkeypatch, rig.repo, broken)

    async def flow():
        async with Client(rig.server) as client:
            job = data(await client.call_tool('g6_review_patch', {'repo': str(rig.repo), 'task': TASK}))
            assert 'job_id' in job, job
            for _ in range(3000):
                got = data(await client.call_tool('metaharness_job', {'job_id': job['job_id'], 'detail': 'full'}))
                if got.get('status') in ('completed', 'failed'):
                    return got
                await asyncio.sleep(0.02)
        raise AssertionError('the review did not finish')

    got = asyncio.run(flow())
    assert got.get('status') == 'completed', got
    assessment = got['result']['assessment']
    assert assessment['standard'] and all(c['status'] == 'candidate' for c in assessment['standard'])
    assert 'Still candidate:' in assessment['report'], assessment['report'][:1500]
    assert assessment['outcome'] != 'supported_within_scope'   # no candidate passes a requirement
    # no candidate became a requirement: only G6's own default preservation requirement can stand there
    assert not {r['id'] for r in assessment['requirements']} & {c['id'] for c in assessment['standard']}
    ran = [a for a in assessment['completion']['activities'] if a.get('candidate_id')]
    assert ran and {a['origin'] for a in ran} <= {'task_text', 'repository_test', 'model_proposal', 'caller'}
    defects = assessment['completion']['defects_reproduced']['proposed_checks']
    assert defects and defects[0]['requirement'] in {c['id'] for c in assessment['standard']}
