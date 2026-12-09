"""Tests import production only from run_review.py's named git-archive snapshot."""
import argparse
import json
import os
from pathlib import Path
import shutil

import pytest


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'state'))
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(tmp_path / 'claude'))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setenv('G6_CLAUDE', str(tmp_path / 'missing' / 'claude'))
    monkeypatch.setenv('G6_CODEX', str(tmp_path / 'missing' / 'codex'))
    import g6
    assert Path(g6.__file__).resolve().is_relative_to(Path(os.environ['REVIEW_SNAPSHOT']))


def setup_api():
    from g6.cli import setup
    if not hasattr(setup, 'statusline'):
        pytest.skip('status-line setup does not exist at this revision')
    return setup


def args(*flags):
    parser = argparse.ArgumentParser()
    setup_api().add_arguments(parser)
    return parser.parse_args(list(flags))


def settings(folder, command):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'settings.json'
    value = {'statusLine': {'type': 'command', 'command': command, 'padding': 0}, 'theme': 'dark'}
    path.write_text(json.dumps(value), encoding='utf-8')
    return path, value


def install(setup):
    said = []
    setup.statusline(args('--statusline'), lambda _: pytest.fail('explicit flag must not prompt'), said.append)
    return said


def test_remove_is_bound_to_the_settings_file_that_was_installed(tmp_path, monkeypatch):
    setup = setup_api()
    a, original_a = settings(tmp_path / 'claude', 'echo project-A')
    install(setup)
    assert 'g6._allowance.statusline' in json.loads(a.read_text())['statusLine']['command']
    b, original_b = settings(tmp_path / 'other-claude', 'echo project-B')
    # LEAD NOTE 2026-12-09 (wimp-fu A, item a): ruling 2026-12-09 (a). A remove under B's
    # CLAUDE_CONFIG_DIR finds nothing of G6's in B, so it returns 0 with a "nothing installed here" note
    # and writes nothing; A's settings, receipt and journal stay byte-identical, and a later remove under
    # A's CLAUDE_CONFIG_DIR restores A's original. Was: code 0 required A to be restored by B's remove.
    a_record = setup._statusline_record(a)[0]
    a_files = (a, a_record, *setup._statusline_files(a))
    a_bytes = [path.read_bytes() if path.exists() else None for path in a_files]
    assert a_record.exists()
    b_bytes = b.read_bytes()
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(b.parent))
    said = []
    code = setup.remove_statusline(said.append)
    assert json.loads(b.read_text()) == original_b, 'remove overwrote an unrelated configuration with A\'s command'
    assert code == 0, said
    assert any('no G6 observer is installed for this settings file' in line for line in said), said
    assert b.read_bytes() == b_bytes
    assert not setup._statusline_record(b)[0].exists()
    assert not any(path.exists() for path in setup._statusline_files(b))
    assert [path.read_bytes() if path.exists() else None for path in a_files] == a_bytes
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(a.parent))
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(a.read_text()) == original_a


def test_installing_two_config_dirs_retains_both_originals(tmp_path, monkeypatch):
    setup = setup_api()
    a, original_a = settings(tmp_path / 'claude', 'echo project-A')
    install(setup)
    b, original_b = settings(tmp_path / 'other-claude', 'echo project-B')
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(b.parent))
    install(setup)
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(a.parent))
    setup.remove_statusline(lambda _: None)
    assert json.loads(a.read_text()) == original_a, 'second install replaced the sole receipt; A restored B\'s command'


def test_failed_install_does_not_leave_an_armed_rollback_receipt(tmp_path, monkeypatch):
    setup = setup_api()
    path, original = settings(tmp_path / 'claude', 'echo original')
    ordinary = setup._write_json
    def fail_settings(target, value):
        if target == path:
            raise OSError('injected disk error at final settings replacement')
        return ordinary(target, value)
    with monkeypatch.context() as patch:
        patch.setattr(setup, '_write_json', fail_settings)
        said = install(setup)
    assert any('nothing was installed' in line for line in said)
    assert json.loads(path.read_text()) == original
    edited = {**original, 'statusLine': {'type': 'command', 'command': 'echo later-user-choice'}}
    path.write_text(json.dumps(edited), encoding='utf-8')
    setup.remove_statusline(lambda _: None)
    assert json.loads(path.read_text()) == edited, 'a failed install left a receipt that later destroys the user\'s edit'


def test_repeat_install_and_remove_preserve_original_and_other_settings(tmp_path):
    setup = setup_api()
    path, original = settings(tmp_path / 'claude', 'Write-Output "a;&|<>$() \'quoted\'"')
    install(setup)
    first = path.read_bytes()
    install(setup)
    assert path.read_bytes() == first
    changed = json.loads(path.read_text())
    changed['theme'] = 'light'
    path.write_text(json.dumps(changed), encoding='utf-8')
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(path.read_text()) == {**original, 'theme': 'light'}


def test_without_opt_in_nonterminal_does_not_write(tmp_path, monkeypatch):
    setup = setup_api()
    path, _ = settings(tmp_path / 'claude', 'echo untouched')
    before = path.read_bytes()
    monkeypatch.setattr(setup, '_terminal', lambda: False)
    setup.statusline(args(), input, lambda _: None)
    assert path.read_bytes() == before


def rig():
    import importlib.util
    import sys
    path = Path(os.environ['REVIEW_SNAPSHOT']) / 'tests/metaharness/_rig.py'
    spec = importlib.util.spec_from_file_location('review_rig', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class FixedStrategy:
    def __init__(self, name, prompt):
        self.name, self.prompt = name, prompt
        self.calls = 0
    def propose(self, view, runner):
        self.calls += 1
        return [{'routing': {'answer': 'local'}, 'prompt': self.prompt}]


def copied_project(tmp_path):
    from g6.metaharness.surface import Surface
    r = rig()
    wf, _ = r.build(7)
    strategies = [FixedStrategy('careful', 'CAREFUL: add the two numbers digit by digit.'),
                  FixedStrategy('brief', 'Be brief.')]
    a = Surface({'arith': {'workflow': wf, 'workspace': tmp_path / 'a', 'clock': r.Clock(),
                           'strategy': strategies[0], 'strategies': strategies}})
    mh = a.harness('arith')
    assert mh.confirm('Ada')['completion_state'] != 'blocked-escalated'
    p = a.propose('arith', session='a')
    pd = p['proposal_digests'][0]
    report = a.evaluate('arith', pd)
    decision = a.decide('arith', report['report_digest'], pd)
    assert decision['warning_card']['code'] == 'G6_E_META_RECOMMENDED'
    assert a.approve('arith', decision['decision_digest'], session='a', answer='Ada')['head_version'] == 1
    # The other arm has an unapproved proposal, so approval credit controls the next UCB choice.
    assert mh.propose(strategies[1])['warning_card']['code'] == 'G6_E_META_PROPOSED'
    shutil.copytree(tmp_path / 'a', tmp_path / 'b')
    b = Surface({'arith': {'workflow': wf, 'workspace': tmp_path / 'b', 'clock': r.Clock(),
                           'strategy': strategies[1], 'strategies': strategies[::-1]}})
    other = b.harness('arith')
    confirmed = other.confirm('Bob')
    assert confirmed['head_version'] == 0
    assert 1 in confirmed['versions_not_counted']  # G6 itself rejects A's copied activation for B
    return b, other, strategies


def test_foreign_project_activations_do_not_count_as_approved_strategy_credit(tmp_path):
    from g6.metaharness import level2
    _, other, _ = copied_project(tmp_path)
    counts = level2.credit(other)
    assert counts['careful']['approved'] == 0, 'unapproved-here activation from copied project history earned credit'


def test_surface_does_not_choose_a_strategy_using_foreign_approval(tmp_path):
    b, other, strategies = copied_project(tmp_path)
    for strategy in strategies:
        strategy.calls = 0
    reply = b.propose('arith', session='b')
    called = [s.name for s in strategies if s.calls]
    assert called == ['brief'], f'foreign approved credit displaced B\'s declared first arm: {reply.get("strategy_choice")}'


def test_propose_keeps_the_structured_refusal_when_the_workspace_ledger_is_invalid(tmp_path):
    from g6.metaharness.surface import Surface
    from g6.invariants import check_envelope
    r = rig()
    wf, _ = r.build(7)
    workspace = tmp_path / 'invalid-workspace'
    workspace.mkdir()
    (workspace / 'ledger.jsonl').write_text('{broken ledger\n', encoding='utf-8')
    surface = Surface({'arith': {'workflow': wf, 'workspace': workspace, 'clock': r.Clock(),
                                'strategy': FixedStrategy('careful', 'CAREFUL')}})
    assert surface.inspect('arith')['warning_card']['code'] == 'G6_E_META_WORKFLOW_INVALID'
    reply = surface.propose('arith', session='review')
    assert reply['warning_card']['code'] == 'G6_E_META_WORKFLOW_INVALID'
    assert check_envelope(reply) == []
