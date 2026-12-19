"""Additional review controls; no model, network, or real client programs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from test_adversarial import isolated, setup_api, args, settings, install, rig, FixedStrategy


def test_surface_diagnosis_proposal_and_declined_approval_preserve_gate_and_envelope(tmp_path):
    from g6.invariants import check_envelope
    from g6.metaharness.surface import Surface
    from g6.metaharness.method import Method, TuningRun
    r = rig()
    wf, _ = r.build(7, n_held=200)
    surface = Surface({'arith': {'workflow': wf, 'workspace': tmp_path / 'ws', 'clock': r.Clock(),
                                'strategy': FixedStrategy('careful', 'CAREFUL: add the two numbers digit by digit.')}})
    mh = surface.harness('arith')
    mh.confirm('Ada')
    before = mh.store.versions()
    row = TuningRun(Method().digest(), wf.digest(), 'base', cycles=[{'cycle': 2, 'new_champion': False}]).to_dict()
    mh.ledger.append('tuning_run', 'synthetic', row)
    diagnosis = surface.diagnose('arith')
    assert mh.store.versions() == before
    if 'method_diagnosis' in diagnosis:
        assert diagnosis['method_diagnosis']['applied'] is False
        assert diagnosis['method_diagnosis']['causes']
    proposal = surface.propose('arith', session='review')
    assert mh.store.versions() == before
    pd = proposal['proposal_digests'][0]
    without_evaluation = surface.decide('arith', 'not-a-report', pd)
    assert without_evaluation['completion_state'] == 'blocked-escalated'
    report = surface.evaluate('arith', pd)
    decision = surface.decide('arith', report['report_digest'], pd)
    assert decision['warning_card']['code'] == 'G6_E_META_RECOMMENDED'
    declined = surface.approve('arith', decision['decision_digest'], session='review', answer=None)
    assert declined['completion_state'] == 'blocked-escalated'
    assert mh.store.versions() == before
    for reply in (diagnosis, proposal, without_evaluation, report, decision, declined):
        assert check_envelope(reply) == []
        assert reply['completion_state'] != 'verified'


def test_research_host_refuses_with_authority_off_and_every_missing_port(tmp_path):
    host = pytest.importorskip('g6.distill.host')
    from g6.self_training.autonomy_gate import Autonomy
    from g6.mcp.distill_backend import Service
    calls = []
    def forbidden_refresh(now):
        calls.append(now)
        raise AssertionError('authority-off runner reached refresh')
    runner = host.research_host(Autonomy(), home=tmp_path, refresh=forbidden_refresh)
    assert runner.tick(now=1000).status == 'off'
    assert calls == []
    with pytest.raises(ValueError, match='container'):
        runner.execute(None, None, None, stop=lambda: False)
    for name in ('propose', 'publish_digest', 'merge_exact', 'revert_pr'):
        with pytest.raises(ValueError, match='repository'):
            getattr(runner.repository, name)(object())
    assert runner.budget.reserve('claude', None, 1).admitted is False
    service = Service(config=Autonomy(), host=lambda config: calls.append('host'))
    assert service.research_admission()['warning_card']['code'] == 'G6_E_RESEARCH_AUTHORITY'
    assert calls == []
    config = tmp_path / 'autonomy.json'
    config.write_text('{"level":"draft_pr","research":true}', encoding='utf-8')
    allowed = host.research_host(config, home=tmp_path)
    assert allowed.tick(now=2000).status == 'blocked'
    config.write_text('{"level":"off","research":false}', encoding='utf-8')
    assert allowed.tick(now=3000).status == 'off'


def test_research_registered_handlers_keep_consent_and_dialog(tmp_path, monkeypatch):
    pytest.importorskip('g6.distill.host')
    from fastmcp import FastMCP, Context
    from g6.mcp import distill, distill_backend, cloud_consent
    from g6.metaharness.jobs import Jobs
    from tests.distill.wire_declarations import issued
    from tests.distill.test_mcp_reach import _call, _grant
    config = tmp_path / 'autonomy.json'
    monkeypatch.setattr(distill_backend, 'AUTONOMY', config)
    monkeypatch.setenv('FASTMCP_CHECK_FOR_UPDATES', 'off')
    monkeypatch.setenv('FASTMCP_ENV_FILE', os.devnull)
    jobs = Jobs()
    with issued():
        server = FastMCP('isolated-review')
        cloud_consent.install(server)
        distill.register(server, Context, jobs)
        withheld = _call(server, 'g6_research_status', {})
        assert withheld['warning_card']['code'] == 'G6_E_CLOUD_CONSENT_REQUIRED'
        _grant('improvement')
        off = _call(server, 'g6_research_start', {})
        assert off['warning_card']['code'] == 'G6_E_RESEARCH_AUTHORITY'
        assert 'Next step' in off['error']
        config.write_text('{"level":"draft_pr","research":true}', encoding='utf-8')
        ready = _call(server, 'g6_research_status', {})
        assert ready['host_configured'] is True
        declined = _call(server, 'g6_research_start', {})
        assert declined['warning_card']['code'] == 'G6_E_DISTILL_DIALOG'
        assert not jobs._jobs
        async def owner(message, response_type, params, context):
            return response_type(confirm='change', name='Owner')
        started = _call(server, 'g6_research_start', {}, handler=owner)
        assert started['status'] == 'pending'
        jobs._jobs[started['job_id']].result(timeout=5)
        rows = [json.loads(line) for line in (tmp_path / 'state/distill/runner_ledger.jsonl').read_text().splitlines()]
        assert [row['kind'] for row in rows] == ['wait']
        assert rows[0]['body']['status'] == 'blocked'
        config.write_text('{"level":"off","research":false}', encoding='utf-8')
        denied = _call(server, 'g6_research_start', {}, handler=owner)
        assert denied['warning_card']['code'] == 'G6_E_RESEARCH_AUTHORITY'


def test_distill_registration_adds_no_mcp_tool_names():
    from g6.mcp import distill
    class Recorder:
        def __init__(self):
            self.names = []
        def tool(self):
            def record(fn):
                self.names.append(fn.__name__)
                return fn
            return record
    server = Recorder()
    distill.register(server, object, None)
    assert server.names == ['g6_failure_record', 'g6_distill_start', 'g6_distill_job', 'g6_library',
                            'g6_library_decide', 'g6_self_model', 'g6_simulate', 'g6_extend',
                            'g6_research_start', 'g6_research_stop', 'g6_research_status', 'g6_research_digest']


def test_setup_wrapper_preserves_shell_metacharacters_in_native_execution(tmp_path):
    if os.name != 'nt':
        pytest.skip('native Windows invocation')
    setup = setup_api()
    from g6._allowance.statusline import shell_argv
    original = "[Console]::Out.Write('literal & | < > ; $() ` % ! ^'); [Console]::Error.Write('stderr'); exit 7"
    path, _ = settings(tmp_path / 'claude', original)
    baseline = subprocess.run(shell_argv('powershell', original), input=b'{}', capture_output=True, timeout=10)
    install(setup)
    wrapped = json.loads(path.read_text())['statusLine']['command']
    done = subprocess.run(wrapped, shell=True, executable=os.environ['COMSPEC'], input=b'{}',
                          capture_output=True, timeout=10)
    assert (done.returncode, done.stdout, done.stderr) == (baseline.returncode, baseline.stdout, baseline.stderr)
    assert baseline.returncode == 7 and baseline.stdout.startswith(b'literal & |')


def test_observer_cannot_change_output_or_indefinitely_hold_renderer(tmp_path, capfdbinary):
    from g6._allowance.statusline import run_wrapper
    release = threading.Event()
    raw = b'{"synthetic":true}\r\n\x00\xff'
    renderer = [sys.executable, '-c', "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()); "
                                     "sys.stderr.buffer.write(b'error'); sys.exit(7)"]
    def observer(payload):
        assert payload == raw
        release.wait(5)
    start = time.monotonic()
    try:
        assert run_wrapper(raw, renderer, observer=observer) == 7
        elapsed = time.monotonic() - start
        out = capfdbinary.readouterr()
        assert (out.out, out.err) == (raw, b'error')
        assert elapsed < 3, 'observer blocked wrapper beyond bounded stay'
    finally:
        release.set()
