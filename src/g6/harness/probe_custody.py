# SPDX-License-Identifier: Apache-2.0
"""Bounded, content-addressed probe custody under an existing completion session.

The host supplies the folder and review/patch identities, never a model path. The existing session folder lock
serialises writers. Reservations precede publication: a failed save can consume budget, never replenish it.
Limit: a review whose reservation was interrupted between the index's two writes keeps no further custody; its later saves answer `io` (first reservation) or `digest_mismatch` (a later one).
"""
from __future__ import annotations

from g6.core import fs_probe as _fs_probe

import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from g6.core.cloud_consent import sha256, write_retained
from g6.core.decoder_limits import json_value
from g6.core.ledger import canonical
from g6.core.storage import PathRefused, contained, plain_file, state_path
from g6.harness.workflow import typed_schema, typed_writer
from g6.harness.workflow_boundary import EventBoundary
from g6.workforce.receipt_store import _locked, _mkdir_guarded

MAX_SOURCES = 20
MAX_SOURCE_BYTES = 64 * 1024
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
MAX_NAME_CHARS = 256
MAX_MANIFEST_BYTES = 512 * 1024
MAX_MANIFEST_TOTAL_BYTES = 2 * 1024 * 1024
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


def _reason(exc) -> str:
    if isinstance(exc, PathRefused):
        return "unsafe_path"
    if isinstance(exc, ValueError) and str(exc) == "digest_mismatch":
        return "digest_mismatch"
    return "io"


def _session_folder(folder) -> Path:
    # completion_hook.folder() uses this namespace and a 32-hex session name. Do not resolve the supplied root first:
    # contained's refuse_links checks its original spelling, including any ancestors under G6_HOME.
    home = state_path()
    root = contained(home, Path(folder).absolute(), refuse_links=True)
    try:
        relative = root.relative_to(home)
    except PathRefused:
        raise
    except ValueError:
        raise PathRefused("not a completion session folder") from None
    if (len(relative.parts) != 2 or relative.parts[0] != "completion_loop"
            or re.fullmatch(r"[0-9a-f]{32}", relative.parts[1]) is None):
        raise PathRefused("not a completion session folder")
    return root


def _checked(root: Path, path: Path) -> Path:
    checked = contained(root, path, refuse_links=True)
    if _fs_probe.exists(checked):
        plain_file(checked)
    return checked


def _read_capped(path: Path, cap: int) -> bytes:
    path.stat()
    size = plain_file(path).st_size
    if size > cap:
        raise ValueError("io")
    with path.open("rb") as stream:
        body = stream.read(size + 1)
    if len(body) > cap:
        raise ValueError("io")
    return body


def _read_bytes(path: Path, expected: str | None = None, cap: int = MAX_SOURCE_BYTES) -> bytes:
    path.stat()  # Preserve FileNotFoundError; plain_file deliberately wraps it as PathRefused.
    if expected is None:
        receipt = path.with_suffix(".sha256")
        try:
            expected = _read_capped(receipt, 64).decode("ascii", errors="replace")
        except FileNotFoundError:
            raise ValueError("incomplete") from None
        except PathRefused:
            raise
        except ValueError:
            raise ValueError("digest_mismatch") from None
    body = _read_capped(path, cap)
    if not _hash(expected) or sha256(body) != expected:
        raise ValueError("digest_mismatch") from None
    return body


def _publish(root: Path, path: Path, body: bytes, guard: Callable[[], object] | None = None) -> None:
    contained(root, path, refuse_links=True)  # Before mkdir: even directory creation must not follow a link.
    if guard is not None:
        guard()
    if guard is None:
        path.parent.mkdir(parents=True, exist_ok=True)
    else:
        _mkdir_guarded(path.parent, guard)
    for target in (path, path.with_name(path.name + ".new"), path.with_suffix(".sha256"),
                   path.with_suffix(".sha256").with_name(path.with_suffix(".sha256").name + ".new")):
        _checked(root, target)
    if guard is None:
        write_retained(path, body)
        return
    # As write_retained: a missing/stale receipt withholds an interrupted publication.
    content_spare = path.with_name(path.name + ".new")
    receipt = path.with_suffix(".sha256")
    receipt_spare = receipt.with_name(receipt.name + ".new")
    receipt_body = sha256(body).encode("ascii")
    guard()
    content_spare.write_bytes(body)
    guard()
    receipt_spare.write_bytes(receipt_body)
    guard()
    os.replace(content_spare, path)
    guard()
    os.replace(receipt_spare, receipt)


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
        if _fs_probe.exists(path.with_suffix(".sha256")):
            raise ValueError("incomplete index") from None
        return dict(version=1, review_sha256=review, sources=[], output_bytes=0, manifest_bytes=0)
    if (type(value) is not dict or set(value) != {"version", "review_sha256", "sources", "output_bytes", "manifest_bytes"}
            or type(value["version"]) is not int or value["version"] != 1 or value["review_sha256"] != review
            or type(value["sources"]) is not list or len(value["sources"]) > MAX_SOURCES
            or any(not _hash(h) for h in value["sources"]) or len(set(value["sources"])) != len(value["sources"])
            or type(value["output_bytes"]) is not int or not 0 <= value["output_bytes"] <= MAX_OUTPUT_BYTES
            or type(value["manifest_bytes"]) is not int
            or not 0 <= value["manifest_bytes"] <= MAX_MANIFEST_TOTAL_BYTES):
        raise ValueError("invalid index")
    return value


def save(folder, check_source: bytes, manifest: Mapping, guard: Callable[[], object] | None = None) -> Saved:
    """Save handed bytes; closed errors are io (including limits/off), unsafe_path or digest_mismatch.

    manifest requires host review_sha256 and artifact_sha256; optional sources/outputs map relative labels to bytes,
    and metadata is JSON data retained only in the artifact. See w1_custody_contract.md for exact layout.
    An optional guard checks work starts; an operation already started may finish after its window ends.
    """
    check_hash = sha256(check_source) if type(check_source) is bytes else _ZERO
    try:  # a host object may raise anything from its own methods: save never raises (K13)
        patch = manifest.get("artifact_sha256", "") if isinstance(manifest, Mapping) else ""
    except Exception:
        patch = ""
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
            if len(name) > MAX_NAME_CHARS or type(body) is not bytes:
                return error
        if any(len(body) > MAX_SOURCE_BYTES for body in sources.values()):
            return error
        metadata = canonical(manifest.get("metadata", {})).encode("utf-8")
        if len(metadata) > MAX_SOURCE_BYTES:
            return error
        root = _session_folder(folder)
        custody = root / "probe_custody"
        if guard is not None:
            guard()
        if guard is None:
            root.mkdir(parents=True, exist_ok=True, mode=0o700)
        else:
            _mkdir_guarded(root, guard, mode=0o700)
        if guard is not None:
            guard()
        custody.mkdir(exist_ok=True)
        index = _checked(root, custody / (manifest["review_sha256"] + ".json"))
        _checked(root, index.with_name(index.name + ".lock"))
        if guard is not None:
            guard()
        with _locked(index) if guard is None else _locked(index, guard):
            if guard is not None:
                guard()

            def publish(path, body):
                if guard is None:
                    _publish(root, path, body)
                else:
                    guard()
                    _publish(root, path, body, guard)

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
            body = dict(version=1, review_sha256=manifest["review_sha256"], artifact_sha256=patch,
                        check_sha256=check_hash, sources={name: sha256(body) for name, body in sources.items()},
                        outputs=retained, metadata=json_value(metadata))
            encoded = canonical(body).encode("utf-8")
            m = len(encoded)
            if state["manifest_bytes"] + m > MAX_MANIFEST_TOTAL_BYTES:
                return error
            # Reserve first. Interruption may waste budget but cannot allow an extra file/output through.
            state.update(sources=sorted(names), output_bytes=state["output_bytes"] + used,
                         manifest_bytes=state["manifest_bytes"] + m)
            publish(index, canonical(state).encode("utf-8"))
            for h, body in blobs.items():
                publish(custody / "blobs" / (h + ".bin"), body)
            for h, body in output_blobs.items():
                publish(custody / "outputs" / (h + ".bin"), body)
            manifest_hash = sha256(encoded)
            publish(custody / "manifests" / (manifest_hash + ".json"), encoded)
            return Saved(check_hash, manifest_hash, sum(len(b) for b in blobs.values()),
                         len(blobs) + len(output_blobs) + 1, "saved", "none",
                         any(row["incomplete"] for row in retained.values()), used, patch)
    except Exception as exc:  # K13: any failure, a host object's own included, is a closed reason
        try:
            reason = _reason(exc)
        except Exception:
            reason = "io"
        return Saved(check_hash, _ZERO, 0, 0, "error", reason, artifact_sha256=error.artifact_sha256)


def _manifests(root: Path) -> list[Path]:
    folder = contained(root, root / "probe_custody" / "manifests", refuse_links=True)
    try:
        return sorted(path for path in folder.iterdir() if path.suffix == ".json" and _hash(path.stem))
    except FileNotFoundError:
        return []


def load(folder, check_sha256: str) -> bytes:
    """Return capped source bytes named by a published manifest; raise ValueError with a closed reason on refusal."""
    try:
        if not _hash(check_sha256):
            raise PathRefused("not a source digest")
        root = _session_folder(folder)
        named = False
        for manifest in _manifests(root):
            try:
                encoded = _read_bytes(manifest, cap=MAX_MANIFEST_BYTES)
                value = json_value(encoded)
                if (sha256(encoded) != manifest.stem or not isinstance(value, Mapping)
                        or not isinstance(value.get("sources"), Mapping)):
                    continue
            except PathRefused:
                raise
            except (FileNotFoundError, ValueError):
                continue
            if check_sha256 == value.get("check_sha256") or check_sha256 in value["sources"].values():
                named = True
                break
        if not named:
            raise ValueError("io")
        path = _checked(root, root / "probe_custody" / "blobs" / (check_sha256 + ".bin"))
        return _read_bytes(path, check_sha256)
    except Exception as exc:  # as save: a host object's own failure is a closed reason, read safely
        try:
            reason = _reason(exc)
        except Exception:
            reason = "io"
        raise ValueError(reason) from None


def record(boundary: EventBoundary, saved: Saved) -> typed_writer.WriteResult:
    """Write only registry metadata, including error results that carry a patch binding."""
    if not typed_schema.accepts("H", saved.artifact_sha256):
        return typed_writer.WriteResult("missing", missing=("envelope_invalid",))
    return typed_writer.append_typed(boundary.record, boundary.task, boundary.run, "custody_saved",
        session_id=boundary.session_id, phase=boundary.phase, invocation_id=boundary.invocation_id,
        artifact_sha256=saved.artifact_sha256,
        data={k: getattr(saved, k) for k in ("check_sha256", "manifest_sha256", "source_bytes", "artifacts", "status", "reason")})
