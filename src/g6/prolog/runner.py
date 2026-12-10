# SPDX-License-Identifier: Apache-2.0
"""SWI-Prolog out of process: the only module of g6.prolog that starts a program.

SWI-Prolog is yours, never installed by G6: ``G6_SWIPL`` names the ``swipl`` program (a path, or a name on PATH), or
``swipl`` is found on PATH. Caller code never runs in G6's process: there is no in-process bridge, and every program
runs in a fresh ``swipl``.

Each run gets a fresh temporary directory. G6 writes its fixed driver there as ``driver.pl``, with the caller's
program (``program.pl``), the caller's goal (``goal.pl``) and its own request (``request.json``), and runs
``swipl -f none -F none --no-packs --no-tty --no-pce -q --stack-limit=<n>m driver.pl`` from inside that directory: the
program and the goal never reach a command line. ``-f none`` and ``-F none`` load no user or site start-up file,
``--no-packs`` attaches no add-on, ``--no-pce`` leaves out the graphics toolkit, and the database is the fresh one of a
new process. SWI-Prolog gets a minimal environment (none of your settings), with its temporary directory and home
inside the run directory. It runs under :mod:`g6.core.component_process`: a time limit (the op's own, at most 600
seconds, plus a start-up allowance), an output cap (4 MiB by default) and the whole process tree killed when a limit is
passed; the directory is removed afterwards. Memory: SWI-Prolog's stacks are capped on every system by
``--stack-limit``, half of ``memory_mb`` and at least 64 MB (:func:`stack_limit_mb`); the whole process is capped at
``memory_mb`` only on Windows, through the Job Object.

A run of the caller's program and goal goes through :mod:`g6.core.confine`, like every run of untrusted code: where a
backend can confine it (bubblewrap on Linux, an AppContainer on Windows), SWI-Prolog reads only its own installation
(``confine.program_paths``) and writes only the run directory, with no network; the run's ``isolation`` says how it
ran, and where isolation is required and no backend can give it the run is refused before SWI-Prolog starts
(``G6_E_ISOLATION_UNAVAILABLE``). ``swipl --version`` runs nothing of the caller's and is not planned. Elsewhere this is
a resource bound, not a sandbox, and the driver's restricted syntax is not a security boundary either: SWI-Prolog
runs as you. That is also why the ops that run it are sensitive: callable from Python, and over MCP only when the
person who runs the server lists them in ``G6_MCP_SENSITIVE`` (owner, 2026-10-20).
"""
from __future__ import annotations

from g6.core import fs_probe as _fs_probe
from g6.core.guidance_builders import confine_not_started, confine_record, confine_refused

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from g6.core import component_process, confine
from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.core.outside import find_program
from g6.core.process_tree import ProcessTreeError
from g6.prolog.envelope import OUTPUT_TOO_LARGE, RUN_FAILED, SWIPL_ENV, SWIPL_MISSING, TIME_LIMIT, Refusal

DEFAULT_TIME_LIMIT_S = 60.0
MAX_TIME_LIMIT_S = 600.0
#: Added to the op's time limit for the process: SWI-Prolog's start-up and the driver's own reading and writing.
STARTUP_ALLOWANCE_S = 10.0
#: How long SWI-Prolog may take to exit once the driver's last record is written before G6 stops it and reads the run
#: (POSIX). SWI-Prolog 9.0.4 on Linux sometimes never returns from ``halt``: its time library deadlocks in its cleanup,
#: about one run in 300, after the run's work and records are complete.
HALT_GRACE_S = 2.0
DEFAULT_MEMORY_MB, MIN_MEMORY_MB, MAX_MEMORY_MB = 2048, 256, 32768
MAX_OUTPUT_BYTES = 4 * 1024 * 1024
OUTPUT_CAP_LIMIT = component_process.MAX_MESSAGE_BYTES
DRIVER_SOURCE = Path(__file__).with_name("driver.pl")
DRIVER_FILE = "driver.pl"
#: Every flag G6 passes besides the stack limit; nothing else ever reaches swipl's command line.
FLAGS = ("-f", "none", "-F", "none", "--no-packs", "--no-tty", "--no-pce", "-q")
_ENV_KEEP = ("SYSTEMROOT", "WINDIR", "LANG", "LC_ALL")
_TAIL = 8000


def find_swipl() -> str:
    """The ``swipl`` program: ``G6_SWIPL`` when it is set, else ``swipl`` on PATH. Refused when there is none. The
    refusal is the agent's to read, so it does not name the setting (the person's install steps, ``INSTALL_SWIPL``, do),
    as ``g6.lean.runner.find_lean``'s does not."""
    named = os.environ.get(SWIPL_ENV, "").strip()
    if named:
        found = find_program(named) or (named if _fs_probe.is_file(Path(named)) else None)
        if not found:
            raise Refusal(SWIPL_MISSING, f"a setting named in G6's documentation names {named}, which is not a program "
                                         "here; G6 never installs SWI-Prolog")
        return found
    found = find_program("swipl")
    if not found:
        raise Refusal(SWIPL_MISSING, "no swipl on PATH and no setting named in G6's documentation names one; G6 never "
                                     "installs SWI-Prolog")
    return found


def stack_limit_mb(memory_mb: int) -> int:
    """SWI-Prolog's stack limit for a memory cap: half of it, at least 64 MB. It holds on every system."""
    return max(64, memory_mb // 2)


def driver_arguments(memory_mb: int) -> list[str]:
    """The arguments that run G6's driver: :data:`FLAGS`, a Prolog stack limit of half the memory cap (so a search that
    builds too much ends in SWI-Prolog's own resource error, reported as the stack limit, before a process cap is
    reached), and the driver file."""
    return [*FLAGS, f"--stack-limit={stack_limit_mb(memory_mb)}m", DRIVER_FILE]


def _environment(root: Path) -> dict[str, str]:
    env = {k: os.environ[k] for k in _ENV_KEEP if k in os.environ}
    inside = {"TEMP": "tmp", "TMP": "tmp", "TMPDIR": "tmp", "HOME": "home", "APPDATA": "home", "LOCALAPPDATA": "home",
              "USERPROFILE": "home", "XDG_CONFIG_HOME": "home", "XDG_DATA_HOME": "home"}
    return env | {key: str(root / sub) for key, sub in inside.items()}


def _execute(argv: list[str], cwd: Path, env: dict[str, str], seconds: float, cap: int, memory_mb: int,
             record: dict[str, Any], end: bytes | None = None, confined: confine.Plan | None = None) -> tuple[int, str]:
    """Run ``argv`` under a time limit, an output cap and a memory cap, the process tree killed when one is passed.
    ``end``: the driver's last record; once it has stood :data:`HALT_GRACE_S` at the end of the output without the
    process exiting, the process is stopped and the run read as finished (POSIX only: the output is read in place with
    ``os.pread``, which leaves the offset SWI-Prolog writes at alone)."""
    with tempfile.TemporaryFile() as out:
        def too_much() -> bool:
            return os.fstat(out.fileno()).st_size > cap

        ended_at: list[float] = []

        def ended() -> bool:
            if end is None or not hasattr(os, "pread"):
                return False
            if not ended_at:
                size = os.fstat(out.fileno()).st_size
                tail = os.pread(out.fileno(), len(end) + 8, max(0, size - len(end) - 8))
                if end not in tail:
                    return False
                ended_at.append(time.monotonic())
            return time.monotonic() - ended_at[0] >= HALT_GRACE_S

        window = None
        halted = False
        try:
            with component_process.window(seconds, lambda: too_much() or ended()) as window:
                code = component_process.run_process(argv, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out,
                                                     stderr=subprocess.STDOUT, memory_bytes=memory_mb * 1024 * 1024,
                                                     confined=confined)
        except component_process.ExecutionInterrupted as exc:
            if exc.stopped and too_much():
                raise Refusal(OUTPUT_TOO_LARGE, f"SWI-Prolog's output passed its cap of {cap} bytes, so the run was "
                                                "stopped and its process tree killed") from None
            if not (exc.stopped and ended_at):
                raise Refusal(TIME_LIMIT, f"SWI-Prolog did not finish within {seconds:g} s, so it was stopped and its "
                                          "process tree killed") from None
            code, halted = 0, True
            record["halt"] = (f"SWI-Prolog wrote the driver's last record but did not exit within {HALT_GRACE_S:g} s, "
                              "so G6 stopped it and read the run as finished")
        except (OSError, ProcessTreeError) as exc:
            if isinstance(exc, confine.NotStarted) and "isolation" in record:
                record["isolation"] = confine_not_started(record["isolation"], exc)
            raise Refusal(RUN_FAILED, f"SWI-Prolog could not be run to the end: {exc}"[:500]) from None
        finally:
            if window is not None:
                record["execution"] = {k: window.execution.get(k) for k in ("cleanup_confirmed", "child_exited",
                                                                             "elapsed_seconds")}
        out.seek(0)
        raw = out.read(cap + 1)
    if len(raw) > cap:
        raise Refusal(OUTPUT_TOO_LARGE, f"SWI-Prolog's output passed its cap of {cap} bytes")
    text = raw.decode("utf-8", "replace")
    record |= {"exit_code": None if halted else code, "output_bytes": len(raw), "output_tail": text[-_TAIL:]}
    return code, text


def run(swipl: str, arguments: list[str], *, files: dict[str, str], seconds: float, memory_mb: int, cap: int,
        record: dict[str, Any], end: bytes | None = None) -> tuple[int, str]:
    """Run ``swipl`` (from :func:`find_swipl`) with ``arguments`` (:func:`driver_arguments`, or ``["--version"]``) in a
    fresh directory holding ``files`` (name to text) and, when the arguments name it, G6's driver; remove the
    directory. Returns the exit code and the output. ``end``: the driver's last record (``driver.end_record``), so a
    run that wrote it and then hangs in ``halt`` is stopped after :data:`HALT_GRACE_S` and read (exit code 0; its
    record's ``exit_code`` is None and ``halt`` says so)."""
    with confine.run_folder(prefix="g6_prolog_", ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        for sub in ("work", "tmp", "home"):
            (root / sub).mkdir()
        record["run_dir"] = str(root)
        work = root / "work"
        if DRIVER_FILE in arguments:
            shutil.copyfile(DRIVER_SOURCE, work / DRIVER_FILE)
        for name, text in files.items():
            (work / name).write_bytes(text.encode("utf-8"))
        argv = [swipl, *arguments]
        record["argv"] = list(argv)
        confined = None
        if DRIVER_FILE in arguments:   # the caller's program and goal: untrusted, so planned (a version run is not)
            confined = confine.plan(confine.Confinement(read_write=(tmp,), read_only=confine.program_paths(swipl)))
            record["isolation"] = confine_record(confined)
            said = confine_refused(confined)
            if said:   # refused before SWI-Prolog starts: it did not run, and the refusal carries how it would have
                raise Refusal(ISOLATION_UNAVAILABLE, said, swipl_ran=False, isolation=record["isolation"])
        try:
            return _execute(argv, work, _environment(root), seconds, cap, memory_mb, record, end, confined)
        finally:
            left = confined.release() if confined is not None else ""
            if left:
                record["isolation"] = {**record["isolation"], "cleanup": left}


def version_run(record: dict[str, Any]):  # noqa: ANN201 -- g6.core.outside's Runner
    """A runner for :func:`g6.core.outside.require` that starts ``swipl --version`` the way every other run starts:
    in a fresh directory, with a minimal environment, under the time limit and an output cap."""
    def bounded(argv: list[str], timeout: float) -> tuple[int, str]:
        try:
            return run(argv[0], list(argv[1:]), files={}, seconds=timeout, memory_mb=DEFAULT_MEMORY_MB,
                       cap=64 * 1024, record=record)
        except Refusal as refusal:
            if refusal.code == TIME_LIMIT:
                raise subprocess.TimeoutExpired(argv, timeout) from None
            raise OSError(refusal.reason) from None

    return bounded


__all__ = ["DEFAULT_MEMORY_MB", "DEFAULT_TIME_LIMIT_S", "DRIVER_FILE", "DRIVER_SOURCE", "FLAGS", "MAX_MEMORY_MB",
           "MAX_OUTPUT_BYTES", "MAX_TIME_LIMIT_S", "MIN_MEMORY_MB", "OUTPUT_CAP_LIMIT", "STARTUP_ALLOWANCE_S",
           "driver_arguments", "find_swipl", "run", "stack_limit_mb", "version_run"]
