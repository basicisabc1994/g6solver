"""Custody's closed error reply must not erase a control already observed by the stage."""
import pytest

from g6.core import component_process
from g6.harness import model_free_probes as mf
from tests.harness.test_model_free_followup1 import retained_probe
from tests.harness.test_model_free_followup1_repair1 import custody_transport
from tests.harness.test_model_free_repair3 import clock, run


@pytest.mark.parametrize('retained', [False, True], ids=['new', 'retained'])
@pytest.mark.parametrize('signal', ['none', 'persistent', 'one-shot', 'read-error-once'])
def test_observed_outer_control_survives_custody(monkeypatch, clock, custody_transport, retained, signal):
    root, files, starts, reads, state = custody_transport
    tree, change, derived, old = retained_probe(monkeypatch)
    pending, observed = [False], []

    def hook(event):
        if event == 'lock' and signal != 'none':
            pending[0] = True

    def stop_requested():
        if not pending[0]:
            return False
        observed.append(signal)
        if signal != 'persistent':
            pending[0] = False
        if signal == 'read-error-once':
            raise OSError('recorded temporary failure reading enclosing stop')
        return True

    state['hook'] = hook
    with component_process.window(300, stop_requested=stop_requested):
        if signal == 'none':
            result = run(mf.Derived() if retained else derived, change, folder=root,
                         retained=[old] if retained else [])
            assert result.custody and result.custody[0].status == 'saved'
            assert starts, 'control: actual custody publication completed'
        else:
            caught = None
            try:
                run(mf.Derived() if retained else derived, change, folder=root,
                    retained=[old] if retained else [])
            except component_process.ExecutionInterrupted as error:
                caught = error
            assert observed, 'control: enclosing stop/error was actually observed'
            assert caught is not None, f'DID NOT RAISE ExecutionInterrupted; observed={observed}'
            assert caught.stopped
    if signal != 'none':
        assert observed, 'control: enclosing stop/error was actually observed'
