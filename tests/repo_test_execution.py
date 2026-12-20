# SPDX-License-Identifier: Apache-2.0
"""Unconfined fixture executor with the same launch identity and child artifacts as production."""
import subprocess


def execute(command, *, cwd, env, timeout_s, log, launched=None, **_):
    # restated (lead ruling, 0.5.1): the real bootstrap writes nonce-bound import receipts;
    # the parent double must retain the pid it actually launched.
    with log.open("wb") as output:
        with subprocess.Popen(command, cwd=cwd, env=env, stdout=output, stderr=subprocess.STDOUT) as child:
            if launched is not None:
                launched["pid"] = child.pid
            try:
                return child.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                return None
