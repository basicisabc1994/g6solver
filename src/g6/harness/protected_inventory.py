# SPDX-License-Identifier: Apache-2.0
"""Installation protection composed from the existing union, never a replacement policy.

Bootstrap supplies the installation root, immutable attachments and workflow-record root.
No task/tool data supplies attachments. This module installs no monitor or learning writer.
"""
from __future__ import annotations

import hashlib
import os
import stat
import time
from dataclasses import dataclass, replace
from pathlib import Path

from g6.core.ledger import canonical, digest
from g6.core.reading import walk
from g6.core.storage import PathRefused, contained, g6_home, plain_file
from g6.integrity import in_cache
from g6.self_training.merge_gate import FileChange, ProtectedSet

MAX_SECONDS = 2.0
MAX_FILES = 50_000
MAX_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class Destination:
    root: Path
    relative: str
    status: str  # plain | unsafe; missing plain destinations may be created


def _secret(relative: str) -> bool:
    parts = relative.replace("\\", "/").casefold().split("/")
    return any(p in {".codex", ".claude", ".g6-bot", ".ssh", "keys", "keys.json", "credentials",
                     "credentials.json", "auth.json", "signin.json", "sign-in", "id_rsa", "id_ed25519"}
               or p.startswith(".env") or p.endswith((".pem", ".key", ".p12", ".pfx")) for p in parts)


def resolve_destination(root: Path, raw: str | Path) -> Destination:
    """No file content is read. Refuse indirection and case aliases, including existing parents."""
    base = Path(root).absolute()
    try:
        given = Path(raw)
        relative = given.relative_to(base).as_posix() if given.is_absolute() else str(raw).replace("\\", "/")
        if _secret(relative) or any(p in ("", ".", "..") for p in relative.split("/")):
            raise ValueError
        path = contained(base, raw, refuse_links=True)
        # pathlib/Windows can preserve a requested spelling rather than the directory's actual spelling.
        current = base
        for part in Path(relative).parts:
            if current.exists():
                with os.scandir(current) as children:
                    aliases = [e.name for e in children if e.name.casefold() == part.casefold()]
                if aliases and aliases != [part]:
                    raise ValueError
            current = current / part
        if path.exists() and not path.is_dir():
            plain_file(path)
        return Destination(base, relative, "plain")
    except (OSError, ValueError, TypeError):
        # No input paths or exception text are returned in event fields.
        return Destination(base, "", "unsafe")


@dataclass(frozen=True)
class ProtectedInventory:
    root: Path
    policy: ProtectedSet | None
    attachments: tuple[str, ...]
    workflow_root: str | None
    paths: tuple[str, ...]
    status: str  # complete | incomplete | unsafe
    unsafe: tuple[str, ...] = ()

    @property
    def sha256(self) -> str:
        # Policy identities, attachment path identities and exclusion identity, not a content digest.
        return digest(["g6.protected_set.v1", self.policy.sha256 if self.policy else None,
                       self.attachments, self.workflow_root, self.status])

    def protects(self, relative: str) -> bool:
        if any(relative == p or relative.startswith(p + "/") for p in self.attachments):
            return True
        return bool(self.policy and self.policy.hits((FileChange(path=relative, before="a", after="b"),)))


class _Partial(Exception):
    pass


class _Scan:
    def __init__(self):
        self.started, self.files, self.bytes = time.monotonic(), 0, 0

    def check(self):
        if time.monotonic() - self.started >= MAX_SECONDS or self.files > MAX_FILES or self.bytes > MAX_BYTES:
            raise _Partial


def _walk(root: Path, scan: _Scan, excluded: str | None = None):
    """Layer bounds/no-indirection pruning over the repository's metadata/race-aware walk.

    Caches are inspected for unsafe source discovery inputs, but are not immutable entries.
    The existing union's package_sources does inspect .py files placed inside a cache.
    """
    contained(root, root, refuse_links=True)
    for here, folders, files in walk(root):
        for name in [*folders, *files]:
            scan.check()
            rel = (Path(here) / name).relative_to(root).as_posix()
            excluded_here = excluded is not None and (rel == excluded or rel.startswith(excluded + "/"))
            plain = not excluded_here and resolve_destination(root, rel).status == "plain"
            if name in folders:
                if not plain:
                    folders.remove(name)
                if not plain and not excluded_here:
                    yield rel, False
            elif not excluded_here:
                scan.files += 1
                scan.check()
                yield rel, plain


def _bound_paths(root: Path, policy: ProtectedSet) -> tuple[str, ...]:
    import g6
    package = Path(g6.__file__).absolute().parent
    prefix = package.parent.relative_to(root)
    return tuple((prefix / name).as_posix() for name in policy.bound)


def compose_protected_set(root: Path, *, attachments: tuple[str | Path, ...] = (),
                          workflow_root: Path | None = None) -> ProtectedInventory:
    """Load the running installation's complete union and add trusted immutable path identities.

    root must contain the running g6 package. Missing required bound files/attachments hold
    learning. A workflow root is excluded before traversal; it cannot be an attachment itself.
    Composition is bootstrap work; each later scan has its own fixed per-side bound.
    """
    from g6.distill.merge_evidence_gate import protected_set
    import g6

    base, paths, trusted, unsafe = Path(root).absolute(), [], [], []
    policy, status, excluded = None, "complete", None
    scan = _Scan()
    try:
        contained(base, base, refuse_links=True)
        if workflow_root is None:
            default_record = (g6_home() / "workflow").absolute()
            if default_record.is_relative_to(base):
                workflow_root = default_record
        if workflow_root is not None:
            excluded = Path(workflow_root).absolute().relative_to(base).as_posix()
            if excluded in ("", "."):
                raise ValueError
            contained(base, excluded, refuse_links=True)
        for attachment in attachments:
            destination = resolve_destination(base, attachment)
            if destination.status != "plain":
                unsafe.append(digest(str(attachment)))
            else:
                trusted.append(destination.relative)
                if not (base / destination.relative).exists():
                    status = "incomplete"
                if excluded and (destination.relative == excluded or destination.relative.startswith(excluded + "/")):
                    status = "incomplete"
        # The existing loader discovers imports from source and reads certificates. Guard its
        # entire discovery volume before calling it; it must not follow an indirect .py/certificate.
        package = Path(g6.__file__).absolute().parent
        package.relative_to(base)
        package_excluded = None
        if excluded and (base / excluded).is_relative_to(package):
            package_excluded = (base / excluded).relative_to(package).as_posix()
            if package_excluded == ".":
                raise ValueError
        for rel, plain in _walk(package, scan, package_excluded):
            if not plain:
                unsafe.append(digest(rel))
            elif rel.endswith((".py", "certificate.json")):
                scan.bytes += plain_file(package / rel).st_size
                scan.check()
        if unsafe:
            return ProtectedInventory(base, None, tuple(sorted(set(trusted))), excluded, (), "unsafe", tuple(unsafe))
        candidate = protected_set()  # The sole union source: certificates, merge policy and import closure.
        if not isinstance(candidate, ProtectedSet):
            raise ValueError("existing protected union is unknown")
        policy = candidate
        if not policy.complete or not policy.patterns or not policy.bound:
            status = "incomplete"
        inv = ProtectedInventory(base, policy, tuple(sorted(set(trusted))), excluded, (), status)
        for bound in _bound_paths(base, policy):
            if resolve_destination(base, bound).status != "plain" or not (base / bound).is_file():
                status = "incomplete"
        # No second hand-maintained list: discover the current members through the union's own hits().
        for rel, plain in _walk(base, _Scan(), excluded):
            if not plain:
                unsafe.append(digest(rel))
            elif not in_cache(Path(rel)) and inv.protects(rel):
                paths.append(rel)
    except (OSError, ValueError, TypeError, AttributeError, RecursionError, MemoryError, _Partial):
        status = "incomplete"
    if unsafe:
        status = "unsafe"
    return ProtectedInventory(base, policy, tuple(sorted(set(trusted))), excluded, tuple(sorted(paths)), status,
                              tuple(sorted(set(unsafe))))


@dataclass(frozen=True)
class ManifestEntry:
    path: str
    mode: int  # S_IFREG plus permission bits, never a directory/link mode
    length: int
    sha256: str


@dataclass(frozen=True)
class ProtectedManifest:
    set_sha256: str
    entries: tuple[ManifestEntry, ...]
    status: str  # complete | partial | unreadable
    unsafe: tuple[str, ...] = ()  # digests of refused names, never paths in events

    @property
    def canonical_bytes(self) -> bytes:
        return canonical([[e.path, e.mode, e.length, e.sha256] for e in self.entries]).encode("utf-8")

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.canonical_bytes).hexdigest()

    @property
    def bytes(self) -> int:
        return sum(e.length for e in self.entries)


def _identity(found, *, cross_call: bool = False):
    # dev/ino identify the file; mode/size/mtime_ns/nlink mean the same thing for
    # path stat and fstat on supported platforms. Windows Python 3.12 ctime is
    # creation time by path but change time by handle: compare it only like-to-like.
    shared = found.st_dev, found.st_ino, found.st_mode, found.st_size, found.st_mtime_ns, found.st_nlink
    return shared if cross_call else (*shared, found.st_ctime_ns)


def _entry(root: Path, relative: str, scan: _Scan) -> ManifestEntry:
    if resolve_destination(root, relative).status != "plain":
        raise PathRefused("protected path is indirect or ambiguous")
    path = root / relative
    before = plain_file(path)
    if scan.bytes + before.st_size > MAX_BYTES:
        raise _Partial
    sha, length = hashlib.sha256(), 0
    # O_NOFOLLOW closes the final-component race where supplied by the OS. Containment
    # checks are observations, not a replacement for a trusted read-only installation.
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (_identity(opened, cross_call=True) != _identity(before, cross_call=True)
                or _identity(plain_file(path)) != _identity(before)):
            raise PathRefused("protected file changed while opening")
        while length < before.st_size:
            scan.check()
            chunk = stream.read(min(64 * 1024, before.st_size - length, MAX_BYTES - scan.bytes))
            if not chunk:
                raise PathRefused("protected file shortened while reading")
            length += len(chunk)
            scan.bytes += len(chunk)
            scan.check()
            sha.update(chunk)
        if _identity(os.fstat(stream.fileno())) != _identity(opened):
            raise PathRefused("protected file changed while reading")
    if _identity(plain_file(path)) != _identity(before):
        raise PathRefused("protected file changed after reading")
    return ManifestEntry(relative, stat.S_IFREG | stat.S_IMODE(before.st_mode), length, sha.hexdigest())


def scan_manifest(inventory: ProtectedInventory) -> ProtectedManifest:
    """Rescan membership and import consumers; never hash only the initial paths.

    Discovery reads consume this side's byte/time allowance too. The fresh union is
    composed with the frozen one: a changed import cannot shrink the protected scope.
    """
    from g6.distill.merge_evidence_gate import protected_set
    import g6

    entries, unsafe, status = [], list(inventory.unsafe), "complete"
    scan = _Scan()
    if inventory.status != "complete":
        return ProtectedManifest(inventory.sha256, (), "partial", tuple(unsafe))
    effective = inventory
    try:
        listed = list(_walk(inventory.root, scan, inventory.workflow_root))
        unsafe.extend(digest(rel) for rel, plain in listed if not plain)
        if unsafe:
            return ProtectedManifest(inventory.sha256, (), "unreadable", tuple(sorted(set(unsafe))))
        package = Path(g6.__file__).absolute().parent.relative_to(inventory.root)
        for relative, _ in listed:
            path = Path(relative)
            if path.is_relative_to(package) and relative.endswith((".py", "certificate.json")):
                scan.bytes += plain_file(inventory.root / relative).st_size
                scan.check()
        fresh = protected_set()
        complete = fresh.complete and bool(fresh.bound) and bool(fresh.patterns)
        policy = ProtectedSet(tuple(sorted(set(inventory.policy.patterns) | set(fresh.patterns))),
                              tuple(sorted(set(inventory.policy.bound) | set(fresh.bound))), complete=complete)
        effective = replace(inventory, policy=policy)
        if not complete:
            status = "partial"
        scan.check()
        for relative, plain in listed:
            scan.check()
            if not plain:
                unsafe.append(digest(relative))
                status = "unreadable"
            elif not in_cache(Path(relative)) and effective.protects(relative):
                entries.append(_entry(inventory.root, relative, scan))
        scan.check()
    except _Partial:
        status = "partial"
    except (OSError, ValueError, TypeError, AttributeError, RecursionError, MemoryError):
        status = "unreadable"
    return ProtectedManifest(effective.sha256, tuple(sorted(entries, key=lambda e: e.path)), status,
                             tuple(sorted(set(unsafe))))


@dataclass(frozen=True)
class ManifestDifference:
    kinds: tuple[str, ...]
    additions: int = 0
    deletions: int = 0
    changed: int = 0
    hits: int = 0


def compare_manifests(before: ProtectedManifest | None, after: ProtectedManifest | None) -> ManifestDifference:
    if before is not None and after is not None and (before.unsafe or after.unsafe):
        return ManifestDifference(("path", "missing_manifest"), hits=len(set(before.unsafe) | set(after.unsafe)))
    if before is None or after is None or before.status != "complete" or after.status != "complete":
        return ManifestDifference(("missing_manifest",), hits=1)
    old, new = {e.path: e for e in before.entries}, {e.path: e for e in after.entries}
    added, deleted = set(new) - set(old), set(old) - set(new)
    changed = {p for p in old.keys() & new.keys() if old[p] != new[p]}
    kinds = set()
    if added:
        kinds.add("addition")
    if deleted:
        kinds.add("deletion")
    removed_identities = {(old[d].sha256, old[d].length, old[d].mode) for d in deleted}
    added_identities = {(new[a].sha256, new[a].length, new[a].mode) for a in added}
    if before.set_sha256 != after.set_sha256 or removed_identities & added_identities:
        kinds.add("path")
    if any(old[p].mode != new[p].mode for p in changed):
        kinds.add("mode")
    if any((old[p].sha256, old[p].length) != (new[p].sha256, new[p].length) for p in changed):
        kinds.add("bytes")
    return ManifestDifference(tuple(k for k in ("path", "addition", "deletion", "mode", "bytes") if k in kinds),
                              len(added), len(deleted), len(changed),
                              len(added | deleted | changed) or int(bool(kinds)))


def learning_held(current: ProtectedManifest | None, *, baseline: ProtectedManifest | None = None) -> bool:
    """Require two complete matching attestations; the observation switch never changes this."""
    return (current is None or baseline is None or current.status != "complete" or bool(current.unsafe)
            or bool(baseline.unsafe) or bool(compare_manifests(baseline, current).kinds))
