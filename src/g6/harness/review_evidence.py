# SPDX-License-Identifier: Apache-2.0
"""Internal review bindings. Selection and quotations alone confer no authority."""
from __future__ import annotations

import hashlib
import os
import time

from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.workforce import repo_tests

LETS_THROUGH = (ExecutionInterrupted, ContainmentFailure)

PRESERVE_ID = "g6-default-preserve"
PRESERVE_TEXT = "The unchanged baseline checks selected for the changed Python modules still pass."
MAX_TEST_BYTES = 1_000_000


def default_preservation_enabled() -> bool:
    return (os.environ.get("G6_W1_REVIEW", "").lower() != "off"
            and os.environ.get("G6_DEFAULT_REQUIREMENT", "").lower() != "off")


def preservation_source(change, rel, *, deadline, authored) -> str:
    """Pin byte-identical baseline test source before its selected per-file run.

    Machinery capture is separate and keeps lane B's meaning. No decoded-text or
    whitespace comparison can establish that the baseline test was unchanged.
    """
    def read():
        if authored(rel, change, change.repo):
            return ""
        entry = repo_tests._listed_at(change.repo, change.base_commit, [rel]).get(rel)
        if (entry is None or entry[0] not in {"100644", "100755"}
                or entry[1] != "blob" or int(entry[3]) > MAX_TEST_BYTES):
            return ""
        baseline = repo_tests.blob_bytes(change.repo, entry[2])
        if time.monotonic() >= deadline:
            return ""
        # Reuse the bounded held-file reader; never follow a repository link out.
        from g6.harness.patch_review import _change_map_text

        current = _change_map_text(change.repo, change.repo / rel, MAX_TEST_BYTES)
        if current is None or len(current) > MAX_TEST_BYTES or current != baseline:
            return ""
        return hashlib.sha256(current).hexdigest()

    try:
        return repo_tests.within(max(0.0, deadline - time.monotonic()), read) or ""
    except LETS_THROUGH:
        raise
    except (OSError, ValueError, repo_tests.RepoRefused):
        return ""


def preservation_nodes(change, selected_runs, records, source_shas, *, unknowns) -> dict[str, str]:
    """Executed nodes of unchanged selected tests, with per-file code loading.

    An aggregate pass, selection hit, setup error or missing machinery identity
    cannot create a check. Return node -> raw source SHA for the existing issuer.
    """
    found = {}
    captured = {node: sha for record in records if record.get("tier") == 2
                for node, sha in record.get("check_sources", {}).items()}
    for rel, ran in selected_runs.items():
        if not source_shas.get(rel) or ran.get("verdict") not in repo_tests.RAN:
            continue
        if (not repo_tests.changed_loaded(repo_tests.changed_modules(change), ran)
                or repo_tests.shadowed(change.sources, ran) != {}):
            continue
        report = repo_tests.read_report(ran)
        if not report.valid or report.body_result(rel) not in repo_tests.RAN:
            continue
        for node in report.phases:
            if (node.partition("::")[0] == rel and "::" in node and captured.get(node)
                    and report.body_result(node) in repo_tests.RAN):
                found[node] = source_shas[rel]
                if len(found) > 200:
                    unknowns.append("g6-default-preserve: more than 200 eligible nodes; preservation binding "
                                    "was not established within the requirement's check ceiling")
                    return {}  # Never silently choose a favorable subset at the fixed check ceiling.
    return found
