"""Review 4: new counterexamples only; production comes from run_review.py's archive."""
import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import sys

import pytest
from g6.cli import setup
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig
from tests._review_wimprover2.test_malformed import request
from tests._review_wimprover2.test_credit import approved


def settings():
    target = Path(os.environ['CLAUDE_CONFIG_DIR']) / 'settings.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    original = {'statusLine': {'type': 'command', 'command': 'echo original', 'padding': 0}, 'theme': 'dark'}
    target.write_text(json.dumps(original), encoding='utf-8')
    return target, original


def install():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    said = []
    setup.statusline(parser.parse_args(['--statusline']), lambda _: pytest.fail('unexpected prompt'), said.append)
    return said


def read(path):
    return json.loads(path.read_bytes())


class ProcessDied(BaseException):
    pass


def legacy_install(target, original):
    from g6._allowance.statusline import preview
    wrapped = preview(original, python=sys.executable, profile='claude', shell='sh', invocation_shell='sh')
    target.write_text(wrapped['settings_line'], encoding='utf-8')
    legacy = Path(os.environ['G6_HOME']) / 'setup/statusline.json'
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_text(json.dumps({'settings': str(target), 'original': original['statusLine']}), encoding='utf-8')
    return legacy


def test_legacy_removal_preserves_user_edited_wrapper():
    target, original = settings()
    legacy_install(target, original)
    # The person changes the wrapped renderer and options, retaining a real wrapper.
    import base64
    newer = read(target)
    old_token = base64.urlsafe_b64encode(original['statusLine']['command'].encode()).decode()
    new_token = base64.urlsafe_b64encode(b'echo user changed the renderer').decode()
    newer['statusLine']['command'] = newer['statusLine']['command'].replace('--renderer=' + old_token, '--renderer=' + new_token)
    newer['statusLine']['command'] = newer['statusLine']['command'].replace('--profile=claude', '--profile=personal')
    newer['statusLine']['padding'] = 7
    target.write_text(json.dumps(newer), encoding='utf-8')
    said = []
    code = setup.remove_statusline(said.append)
    assert read(target) == newer, f'legacy rollback overwrote a user-edited wrapper: code={code}; {said}'


# LEAD NOTE: 12-18 open findings as limits.
def test_crash_during_legacy_migration_does_not_leave_live_global_receipt(monkeypatch):
    if not hasattr(setup, '_statusline_receipt'):
        pytest.skip('legacy migration introduced by repair 3; no migration crash cut on baseline')
    target, original = settings()
    legacy = legacy_install(target, original)
    record = setup._statusline_record(target)[0]
    ordinary = setup.os.replace
    hit = []
    def crash(source, destination):
        ordinary(source, destination)
        if Path(destination) == record:
            hit.append(True)
            raise ProcessDied()
    # LEAD NOTE 2026-12-09 (wimp-fu A, item 3): ruling R-A, per the builder's proposed restatement of
    # lines 82/85. This fixture's legacy receipt has no installed-value evidence (unknown legacy
    # evidence), so setup and removal refuse with G6_E_STATUSLINE_CHANGED plus the operator step before
    # any migration starts: the injected migration crash is never reached and nothing changes. Was: the
    # crash fires mid-migration, then removal succeeds and restores the original.
    installed, receipt = target.read_bytes(), legacy.read_bytes()
    # LEAD NOTE 2026-12-10 (wimp-fu A, ruled (A)/(B) text): a pre-write refusal says "nothing was changed" and names the operator path relative to $CLAUDE_CONFIG_DIR, never absolute.
    step = 'Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand.'
    with monkeypatch.context() as patch:
        patch.setattr(setup.os, 'replace', crash)
        said = install()
    assert hit == [], 'migration started from unknown legacy evidence'
    assert any('G6_E_STATUSLINE_CHANGED' in line and 'nothing was changed' in line and step in line for line in said), said
    assert not record.exists()
    refused = []
    assert setup.remove_statusline(refused.append) == 2, refused
    assert any('G6_E_STATUSLINE_CHANGED' in line and step in line for line in refused), refused
    assert target.read_bytes() == installed and legacy.read_bytes() == receipt and not record.exists()
    # A later wrapper installed outside G6 setup must not resurrect that retired receipt.
    from g6._allowance.statusline import preview
    newer_original = {**original, 'statusLine': {'type': 'command', 'command': 'echo later original', 'padding': 9}}
    later = preview(newer_original, python=sys.executable, profile='personal', shell='sh', invocation_shell='sh')
    target.write_text(later['settings_line'], encoding='utf-8')
    newer = read(target)
    said = []
    code = setup.remove_statusline(said.append)
    assert read(target) == newer, f'global receipt resurrected after successful removal: code={code}; {said}'


class CallableList(list):
    def __call__(self):
        pass


def test_callable_json_container_over_cap_is_withheld_through_mcp(tmp_path):
    wf, _ = rig.build(7)
    value = CallableList(['WITHHELD_REVIEW4_' * 90_000])
    assert len(json.dumps(value).encode()) > 1_048_576
    case = replace(wf.suite.held_out[0], expected=value)
    wf = replace(wf, suite=replace(wf.suite, held_out=(case, *wf.suite.held_out[1:])))
    reply = request(Surface({'arith': {'workflow': wf, 'workspace': tmp_path / 'ws'}}),
                    'metaharness_inspect', {'workflow': 'arith'})
    assert {'completion_state', 'warning_card', 'evidence', 'request_id', 'run_id'} <= reply.keys()
    assert check_envelope(reply) == []
    assert reply['warning_card']['code'] == 'G6_E_META_WORKFLOW_INVALID', reply['warning_card']


def test_over_cap_workflow_name_is_withheld_through_mcp(tmp_path):
    wf, _ = rig.build(7)
    name = 'WITHHELD_REVIEW4_' * 90_000
    assert len(name.encode()) > 1_048_576
    reply = request(Surface({name: {'workflow': wf, 'workspace': tmp_path / 'ws'}}),
                    'metaharness_inspect', {'workflow': 'arith'})
    assert {'completion_state', 'warning_card', 'evidence', 'request_id', 'run_id'} <= reply.keys()
    assert check_envelope(reply) == []
    assert 'WITHHELD_REVIEW4_' not in json.dumps(reply), 'over-cap WORKFLOWS key echoed into MCP response'
    assert reply['warning_card']['code'] == 'G6_E_META_WORKFLOW_INVALID'


def test_replaying_pre_demotion_store_does_not_restore_strategy_credit(approved):
    from g6.metaharness import level2
    surface, wf, careful, brief, _, _ = approved
    mh = surface.harness('arith')
    path = mh.workspace / 'store.jsonl'
    approved_store = path.read_bytes()
    assert level2.credit(mh)['careful']['approved'] == 1
    # Synthetic audit observations drive the real monitor; no provider is called.
    from g6.metaharness import monitor
    for index in range(monitor.pairs_to_detect(1.0, wf.policy.demote_alpha) + 1):
        mh.ledger.append('run', f'review4-audit-{index}', {
            'workflow_digest': wf.digest(), 'profile_digest': mh.store.versions()[1]['profile_digest'],
            'purpose': 'audit', 'completion_state': 'qualified-draft', 'head_version': 1, 'difference': 1.0})
    assert mh.monitor()['warning_card']['code'] == 'G6_E_META_DRIFT_DEMOTED'
    assert level2.credit(mh)['careful']['approved'] == 0
    from g6.metaharness.api import versions_path
    anchors = versions_path(mh.workspace).read_bytes()
    assert read(versions_path(mh.workspace))[-1][0] == 2
    path.write_bytes(approved_store)
    fresh = Surface({'arith': {'workflow': wf, 'workspace': mh.workspace, 'strategies': [careful, brief]}})
    reply = request(fresh, 'metaharness_propose', {'workflow': 'arith'})
    assert {'completion_state', 'warning_card', 'evidence', 'request_id', 'run_id'} <= reply.keys()
    assert check_envelope(reply) == []
    assert versions_path(mh.workspace).read_bytes() == anchors, 'host anchors were not touched by replay'
    assert reply['strategy_choice']['credit']['careful']['approved'] == 0, 'replayed store resurrected demoted credit'
