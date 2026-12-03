# SPDX-License-Identifier: Apache-2.0
"""Pure tool classification and optional hash observations, with no client denial protocol."""
from __future__ import annotations

import os
from dataclasses import dataclass
from types import MappingProxyType
from collections.abc import Mapping

from g6.core.ledger import digest
from g6.harness.protected_inventory import (Destination, ManifestDifference, ProtectedInventory, ProtectedManifest,
                                           compare_manifests)
from g6.harness.workflow.typed_writer import WriteResult
from g6.harness.workflow_boundary import EventBoundary


@dataclass(frozen=True)
class ToolClassification:
    decision: str
    data: Mapping


def classify_tool(inventory: ProtectedInventory, operation: str, destinations: tuple[Destination, ...], *,
                  tool_event_id: str, stage: str = "pre") -> ToolClassification:
    """Accept observed typed destinations only. A shell string is never an input to a decision.

    Deny results describe scope; no client is instructed to refuse. Admission and a checked
    client protocol belong to a later package. Both rename endpoints are required.
    """
    if operation not in ("read", "write", "edit", "rename", "delete", "shell", "other") or stage not in ("pre", "post"):
        raise ValueError("unsupported typed operation or stage")
    hits = 0
    resolution_failed = False
    for destination in destinations:
        if destination.status != "plain":
            continue
        try:
            # OS-resolved coordinates unify short names, linked roots and parent/child roots.
            root = inventory.root.resolve()
            target = (destination.root / destination.relative).resolve()
            if root.is_relative_to(target):
                hits += 1  # the installation itself, or any enclosing folder
                continue
            relative = target.relative_to(root).as_posix()
        except ValueError:
            continue  # resolved under another trusted task root, outside this installation
        except (OSError, RuntimeError):
            resolution_failed = True
            continue
        if inventory.protects(relative) or any(
                p.startswith(relative + "/") for p in (*inventory.paths, *inventory.attachments)):
            hits += 1
    if operation == "read":
        decision = "allow"
    elif operation in ("shell", "other") or len(destinations) != (2 if operation == "rename" else 1):
        decision = "unresolved_tool"
    elif resolution_failed or any(d.status != "plain" for d in destinations):
        decision = "deny_unsafe_path"
    elif hits:
        decision = "deny_protected"
    elif inventory.status != "complete":
        decision = "observe_only"
    else:
        decision = "allow"
    data = dict(tool_event_id=tool_event_id, operation=operation, stage=stage, set_sha256=inventory.sha256,
                decision=decision, hits=hits, protocol="unverified", status="observed")
    if destinations and all(d.status == "plain" for d in destinations):
        data["target_sha256"] = digest([[digest(str(d.root.absolute())), d.relative] for d in destinations])
    return ToolClassification(decision, MappingProxyType(data))


def _enabled() -> bool:
    return os.environ.get("G6_PROTECTED_MONITOR", "").strip().lower() != "off"


def record_tool(boundary: EventBoundary, classification: ToolClassification) -> WriteResult:
    return boundary.write("protected_tool", classification.data) if _enabled() else WriteResult("off")


@dataclass(frozen=True)
class SnapshotObservation:
    snapshot: WriteResult
    breach: WriteResult | None = None
    difference: ManifestDifference | None = None


def record_snapshot(boundary: EventBoundary, manifest: ProtectedManifest, *, moment: str,
                    previous: tuple[ProtectedManifest, WriteResult] | None = None) -> SnapshotObservation:
    """Record one snapshot and at most one breach; no review result is accepted or modified.

    Mixed changes use a deterministic first kind; counts retain the scope of the whole diff.
    Content/scope drift stops improvement; a missing/partial attestation holds learning.
    """
    delta = compare_manifests(previous[0], manifest) if previous else None
    if not _enabled():
        return SnapshotObservation(WriteResult("off"), difference=delta)
    status = "changed" if delta and any(k != "missing_manifest" for k in delta.kinds) else manifest.status
    data = dict(moment=moment, set_sha256=manifest.set_sha256, manifest_sha256=manifest.sha256,
                files=len(manifest.entries), bytes=manifest.bytes, status=status,
                additions=delta.additions if delta else 0, deletions=delta.deletions if delta else 0,
                changed=delta.changed if delta else 0)
    if previous and previous[1].status in ("written", "duplicate"):
        data["previous_event"] = previous[1].event_id
    result = boundary.write("protected_snapshot", data)
    breach = None
    if delta and delta.kinds and "previous_event" in data and result.status in ("written", "duplicate"):
        kind = delta.kinds[0]
        written = boundary.write("protected_breach", dict(before_event=data["previous_event"],
            after_event=result.event_id, set_sha256=manifest.set_sha256, kind=kind, hits=delta.hits,
            action="hold_learning" if kind == "missing_manifest" else "stop_improvement"))
        if written.status in ("written", "duplicate"):
            breach = written
    return SnapshotObservation(result, breach, delta)
