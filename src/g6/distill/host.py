# SPDX-License-Identifier: Apache-2.0
"""The research host service's constructor: the ``Runner`` g6-mcp attaches when the owner's research authority is on.

``research_host`` builds a :class:`g6.distill.runner.Runner` from the ports the owner supplies (docs/research-runner.md)
and, for each one not supplied, G6's own refusing default. Nothing is discovered: no credential, container, command
executor, provider or network client.

* ``refresh``: by default G6's own measured admission state. The stop is measured; budget room and isolation stay
  unknown until the owner's host measures them, so a default tick holds with its reason and next time (never runs).
* ``budget``: by default admits nothing. The owner supplies the ``BudgetMeter`` with its provider windows.
* ``execute``: by default refuses (no container port). The owner's executor runs missions through
  :class:`g6.distill.missions.ContainerMissions`, built here from an injected ``container`` port.
* ``repository``: by default refuses every effect. With an injected argv ``command`` port and two session trailers it is
  :class:`g6.distill.repository_adapter.GhRepository`, which checks the stop and the push/draft authority on each call.
"""
from __future__ import annotations

import time
from pathlib import Path

from g6.core import stop as global_stop
from g6.distill.runner import Runner, TickInputs

NO_ROOM = 'no budget meter attached: the owner supplies its provider windows, caps and reserve'


class _Refused:
    admitted = False
    reason = NO_ROOM


class NoBudget:
    """Admits nothing; there is nothing to settle."""

    def reserve(self, provider, now, worst_case, *, tick=''):
        return _Refused()

    def settle(self, admission, used, now=None):
        return 0.


class NoRepository:
    """Every repository effect refuses; the stop is still read."""

    def __init__(self, stop):
        self._stop = stop

    def stopped(self):
        return bool(global_stop.engaged() or self._stop())

    def _refuse(self, *args, **kwargs):
        raise ValueError('no repository port attached: the owner supplies an argv command port and session trailers')

    propose = publish_digest = merge_exact = revert_pr = _refuse


def no_executor(choice, prediction, snapshot, *, stop):
    raise ValueError('no container port attached: the owner supplies the container port and its executor')


def measured_inputs(now):
    """G6's own reading of its admission state: the stop measured; budget room and isolation unknown, never invented."""
    from g6.self_model.model import Field, NamedField, SelfModel

    def field(name, value):
        return NamedField(name=name, field=Field.measured(value, source='g6.distill.host.measured_inputs',
                                                          observed_at=now, ttl_s=0.))
    snapshot = SelfModel(state=(field('stop', global_stop.engaged() is not None), field('budget_room', 'unknown'),
                                field('isolation', 'unknown')))
    return TickInputs(snapshot=snapshot, state=None, forecasts=(), actions={}, reference_actions=(),
                      relationships=None, protected_manifest=None, stages=(), power={}, provider='', worst_case=0.,
                      strategy='')


def research_host(config, *, home=None, clock=time.time, refresh=None, execute=None, budget=None, repository=None,
                  container=None, command=None, session_trailers=(), root=None, stop=None, meta=None, intake=None,
                  merge_gate=None) -> Runner:
    """The host service's runner for ``config`` (the owner's authority file or an ``Autonomy``); see the module."""
    stop = stop or (lambda: False)
    if repository is None and command is not None:
        from g6.distill.repository_adapter import GhRepository
        repository = GhRepository(root=root or Path.cwd(), command=command, stop=stop,
                                  session_trailers=session_trailers, config=config)
    runner = Runner(config=config, refresh=refresh or measured_inputs, execute=execute or no_executor,
                    budget=budget or NoBudget(), repository=repository or NoRepository(stop), clock=clock, home=home,
                    meta=meta, stop=stop, intake=intake, merge_gate=merge_gate)
    runner.missions = None
    if container is not None:
        from g6.distill.missions import ContainerMissions
        runner.missions = ContainerMissions(container, stop=runner.stopped, config=config)
    return runner
