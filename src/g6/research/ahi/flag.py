# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 The G6 authors

"""AHI's research flag (founder decision A1, 2026-10-09): governed adaptation is OFF unless the environment says a plain
yes.

The flag gated the ECHA evidence kernel too until G6 0.3, which made ECHA a view over the issuer's records with no flag.
It stays here only for AHI's wrapper of the graduated gate, keeping its variable so nothing that sets it changes, until
that wrapper is retired as the G6 0.3 design's section 6 decides (``FailureCase`` and ``Funnel`` move to core for B).
AHI is not imported by any product module, and every entry point refuses with ``ResearchDisabled`` while the flag is off.
"""
from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar

FLAG = "G6_ECHA_RESEARCH"
_YES = frozenset({"1", "true", "yes", "on"})
#: Set only inside :func:`component_call`: a call through the ``research`` component is the opt-in for that call.
_COMPONENT_CALL: ContextVar[bool] = ContextVar("g6_research_component_call", default=False)


class ResearchDisabled(RuntimeError):
    """The research flag is off, so nothing was created, written or read."""


def research_enabled(env: Mapping[str, str] | None = None) -> bool:
    """True only for a plain yes in the flag; anything else, including a typo, is off. Never raises."""
    source = os.environ if env is None else env
    return str(source.get(FLAG, "")).strip().lower() in _YES


@contextmanager
def component_call() -> Iterator[None]:
    """Inside it, ``require_research`` lets the call through without the flag: the ``research`` component
    (``g6_invoke``, ``g6.invoke``) enters it for one op, as that call's explicit opt-in. The flag and
    ``research_enabled`` are unchanged, and a direct import still needs the flag."""
    token = _COMPONENT_CALL.set(True)
    try:
        yield
    finally:
        _COMPONENT_CALL.reset(token)


def require_research() -> None:
    if not research_enabled() and not _COMPONENT_CALL.get():
        raise ResearchDisabled(f"AHI's research code is off: set {FLAG}=1 to use it (research only)")
