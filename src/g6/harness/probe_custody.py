# SPDX-License-Identifier: Apache-2.0
"""Bounded, content-addressed probe custody under an existing completion session.

The host supplies the folder and review/patch identities, never a model path. The existing session folder lock
serialises writers. Reservations precede publication: a failed save can consume budget, never replenish it.
"""
from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from g6.core.cloud_consent import read_retained, sha256, write_retained
from g6.core.decoder_limits import json_value
from g6.core.ledger import canonical
from g6.core.storage import PathRefused, contained, g6_home, plain_file
from g6.harness.workflow import typed_writer
from g6.harness.workflow_boundary import EventBoundary
from g6.workforce.receipt_store import _locked

MAX_SOURCES = 20
MAX_SOURCE_BYTES = 64 * 1024
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_ZERO = sha256(b"")


@dataclass(frozen=True)
class Saved:
    check_sha256: str
    manifest_sha256: str
    source_bytes: int
    artifacts: int
    status: str
    reason: str
    incomplete: bool = False
    output_bytes: int = 0
    artifact_sha256: str = ""


def _hash(value) -> bool:
    return type(value) is str and _HEX.fullmatch(value) is not None


def _session_folder(folder) -> Path:
    # completion_hook.folder() uses this namespace and a 32-hex session name. Do not resolve the supplied root first:
    # contained's refuse_links checks its original spelling, including any ancestors under G6_HOME.
    home = g6_home().absolute()
    root = contained(home, Path(folder).absolute(), refuse_links=True)
    relative = root.relative_to(home)
    if (len(relative.parts) != 2 or relative.parts[0] != "completion_loop"
            or re.fullmatch(r"[0-9a-f]{32}", relative.parts[1]) is None):
        raise PathRefused("not a completion session folder")
    return root


def _checked(root: Path, path: Path) -> Path:
    checked = contained(root, path, refuse_links=True)
    if checked.exists():
        plain_file(checked)
    return checked


def _read_bytes(path: Path, expected: str | None = None) -> bytes:
    path.stat()  # Preserve FileNotFoundError; plain_file deliberately wraps it as PathRefused.
    plain_file(path)
    if expected is None:
        receipt = path.with_suffix(".sha256")
        plain_file(receipt)
        expected = receipt.read_text(encoding="ascii")
    try:
        return read_retained(path, expected)
    except ValueError:
        raise ValueError("digest_mismatch") from None


def _publish(root: Path, path: Path, body: bytes) -> None:
    contained(root, path, refuse_links=True)  # Before mkdir: even directory creation must not follow a link.
    path.parent.mkdir(parents=True, exist_ok=True)
    for target in (path, path.with_name(path.name + ".new"), path.with_suffix(".sha256"),
                   path.with_suffix(".sha256").with_name(path.with_suffix(".sha256").name + ".new")):
        _checked(root, target)
    write_retained(path, body)


def _binding(name) -> None:
    if (type(name) is not str or not name or Path(name).anchor or PureWindowsPath(name).anchor
            or PureWindowsPath(name).drive or "\\" in name or ":" in name
            or any(part in ("", ".", "..") for part in name.split("/"))
            or any(ord(c) < 32 for c in name)):
        raise PathRefused("source binding is not relative")


def _index(path: Path, review: str) -> dict:
    try:
        value = json_value(_read_bytes(path))
    except FileNotFoundError:
        # A stale receipt or interrupted publication is not an empty review.
        if path.with_suffix(".sha256").exists():
            raise ValueError("incomplete index") from None
        return dict(version=1, review_sha256=review, sources=[], output_bytes=0)
    if (type(value) is not dict or set(value) != {"version", "review_sha256", "sources", "output_bytes"}
            or type(value["version"]) is not int or value["version"] != 1 or value["review_sha256"] != review
            or type(value["sources"]) is not list or len(value["sources"]) > MAX_SOURCES
            or any(not _hash(h) for h in value["sources"]) or len(set(value["sources"])) != len(value["sources"])
            or type(value["output_bytes"]) is not int or not 0 <= value["output_bytes"] <= MAX_OUTPUT_BYTES):
        raise ValueError("invalid index")
    return value


def save(folder, check_source: bytes, manifest: Mapping) -> Saved:
    """Save handed bytes; closed errors are io (including limits/off), unsafe_path or digest_mismatch.

    manifest requires host review_sha256 and artifact_sha256; optional sources/outputs map relative labels to bytes,
    and metadata is JSON data retained only in the artifact. See w1_custody_contract.md for exact layout.
    """
    check_hash = sha256(check_source) if type(check_source) is bytes else _ZERO
    patch = manifest.get("artifact_sha256", "") if isinstance(manifest, Mapping) else ""
    error = Saved(check_hash, _ZERO, 0, 0, "error", "io", artifact_sha256=patch if _hash(patch) else "")
    try:
        if (os.environ.get("G6_PROBE_CUSTODY", "").lower() == "off" or type(check_source) is not bytes
                or len(check_source) > MAX_SOURCE_BYTES or not isinstance(manifest, Mapping)
                or not _hash(manifest.get("review_sha256")) or not _hash(patch)
                or set(manifest) - {"review_sha256", "artifact_sha256", "sources", "outputs", "metadata"}):
            return error
        sources, outputs = manifest.get("sources", {}), manifest.get("outputs", {})
        if not isinstance(sources, Mapping) or not isinstance(outputs, Mapping):
            return error
        if len(sources) + 1 > MAX_SOURCES or len(outputs) > 50:
            return error
        for name, body in (*sources.items(), *outputs.items()):
            _binding(name)
            if type(body) is not bytes:
                return error
        if any(len(body) > MAX_SOURCE_BYTES for body in sources.values()):
            return error
        metadata = canonical(manifest.get("metadata", {})).encode("utf-8")
        if len(metadata) > MAX_SOURCE_BYTES:
            return error
        root = _session_folder(folder)
        custody = root / "probe_custody"
        custody.mkdir(parents=True, exist_ok=True)
        index = _checked(root, custody / (manifest["review_sha256"] + ".json"))
        _checked(root, index.with_name(index.name + ".lock"))
        with _locked(index):
            state = _index(index, manifest["review_sha256"])
            blobs = {check_hash: check_source, **{sha256(body): body for body in sources.values()}}
            names = set(state["sources"]) | set(blobs)
            if len(names) > MAX_SOURCES:
                return error
            remaining = MAX_OUTPUT_BYTES - state["output_bytes"]
            retained, output_blobs = {}, {}
            for name, body in outputs.items():
                part = body[:remaining]
                remaining -= len(part)
                retained_hash = sha256(part)
                retained[name] = dict(sha256=sha256(body), bytes=len(body), retained_sha256=retained_hash,
                                      retained_bytes=len(part), incomplete=len(part) != len(body))
                output_blobs[retained_hash] = part
            used = MAX_OUTPUT_BYTES - state["output_bytes"] - remaining
            # Reserve first. Interruption may waste budget but cannot allow an extra file/output through.
            state.update(sources=sorted(names), output_bytes=state["output_bytes"] + used)
            _publish(root, index, canonical(state).encode("utf-8"))
            for h, body in blobs.items():
                _publish(root, custody / "blobs" / (h + ".bin"), body)
            for h, body in output_blobs.items():
                _publish(root, custody / "outputs" / (h + ".bin"), body)
            body = dict(version=1, review_sha256=manifest["review_sha256"], artifact_sha256=patch,
                        check_sha256=check_hash, sources={name: sha256(body) for name, body in sources.items()},
                        outputs=retained, metadata=json_value(metadata))
            encoded = canonical(body).encode("utf-8")
            manifest_hash = sha256(encoded)
            _publish(root, custody / "manifests" / (manifest_hash + ".json"), encoded)
            return Saved(check_hash, manifest_hash, sum(len(b) for b in blobs.values()),
                         len(blobs) + len(output_blobs) + 1, "saved", "none",
                         any(row["incomplete"] for row in retained.values()), used, patch)
    except PathRefused:
        return Saved(check_hash, _ZERO, 0, 0, "error", "unsafe_path", artifact_sha256=error.artifact_sha256)
    except (OSError, ValueError, TypeError, RecursionError, MemoryError, TimeoutError) as exc:
        reason = "digest_mismatch" if isinstance(exc, ValueError) and str(exc) == "digest_mismatch" else "io"
        return Saved(check_hash, _ZERO, 0, 0, "error", reason, artifact_sha256=error.artifact_sha256)


def load(folder, check_sha256: str) -> bytes:
    """Return verified source bytes; raise ValueError with a closed reason on unavailable custody."""
    try:
        if not _hash(check_sha256):
            raise PathRefused("not a source digest")
        root = _session_folder(folder)
        path = _checked(root, root / "probe_custody" / "blobs" / (check_sha256 + ".bin"))
        body = _read_bytes(path, check_sha256)
        if len(body) > MAX_SOURCE_BYTES:
            raise ValueError("io")
        return body
    except PathRefused:
        raise ValueError("unsafe_path") from None
    except OSError:
        raise ValueError("io") from None


def record(boundary: EventBoundary, saved: Saved) -> typed_writer.WriteResult:
    """Write only registry metadata, including error results, with the patch binding."""
    return typed_writer.append_typed(boundary.record, boundary.task, boundary.run, "custody_saved",
        session_id=boundary.session_id, phase=boundary.phase, invocation_id=boundary.invocation_id,
        artifact_sha256=saved.artifact_sha256,
        data={k: getattr(saved, k) for k in ("check_sha256", "manifest_sha256", "source_bytes", "artifacts", "status", "reason")})
