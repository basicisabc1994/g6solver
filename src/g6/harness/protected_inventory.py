# SPDX-License-Identifier: Apache-2.0
"""Installation protection composed from the existing union, never a replacement policy.

Bootstrap supplies the installation root, immutable attachments and workflow-record root.
No task/tool data supplies attachments. This module installs no monitor or learning writer.
"""
from __future__ import annotations

from g6.core import fs_probe as _fs_probe

import hashlib
import os
import stat
import time
from dataclasses import dataclass, replace
from pathlib import Path

from g6.core.ledger import canonical, digest
from g6.core.reading import Listed, exact, walk
from g6.core.storage import PathRefused, contained, g6_home, plain_file
from g6.self_training.merge_gate import FileChange, ProtectedSet

COMPOSE_SECONDS = 30.0
HASH_SECONDS = 10.0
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
                     "credentials.json", "auth.json", "signin.json", "sign-in", "id_rsa", "id_ed25519",
                     ".credentials.json", "secrets.json", "secrets.yaml", "secrets.yml", "secrets.toml",
                     "id_ecdsa", "id_dsa", "id_ecdsa_sk", "id_ed25519_sk", ".netrc", "_netrc", ".pypirc",
                     ".npmrc", ".git-credentials", ".aws", ".gnupg"}
               or p.startswith(".env") or p.endswith((".pem", ".key", ".p12", ".pfx")) for p in parts)


def _destination_text(raw: str | Path, separator: str) -> str:
    text = os.fspath(raw)
    if separator != "\\" and "\\" in text:
        raise ValueError("backslash is not a separator")
    return text.replace("\\", "/") if separator == "\\" else text


def resolve_destination(root: Path, raw: str | Path) -> Destination:
    """No file content is read. Refuse indirection and case aliases, including existing parents."""
    base = Path(root).absolute()
    try:
        text = _destination_text(raw, os.sep)
        given = Path(text)
        relative = given.relative_to(base).as_posix() if given.is_absolute() else text
        if _secret(relative) or any(p in ("", ".", "..") for p in relative.split("/")):
            raise ValueError
        path = contained(base, raw, refuse_links=True)
        # pathlib/Windows can preserve a requested spelling rather than the directory's actual spelling.
        current = base
        for part in Path(relative).parts:
            if _fs_probe.exists(current):
                with os.scandir(current) as children:
                    names = [e.name for e in children]
                aliases = [name for name in names if name.casefold() == part.casefold()]
                if aliases and aliases != [part]:
                    raise ValueError
                try:
                    os.lstat(current / part)
                except FileNotFoundError:
                    pass  # a missing destination may be created, in this spelling
                else:
                    if part not in names:
                        raise ValueError("existing name is not listed in this spelling")
            current = current / part
        if _fs_probe.exists(path) and not _fs_probe.is_dir(path):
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
        # Policy, attachment and workflow-root identities, not a content digest.
        return digest(["g6.protected_set.v1", self.policy.sha256 if self.policy else None,
                       self.attachments, self.workflow_root, self.status])

    def protects(self, relative: str) -> bool:
        if any(relative == p or relative.startswith(p + "/") for p in self.attachments):
            return True
        import g6
        try:
            parent = Path(g6.__file__).absolute().parent.parent
            coordinate = (relative if parent == self.root else
                          Path(relative).relative_to(parent.relative_to(self.root)).as_posix())
        except ValueError:
            coordinate = relative  # outside the package parent: retain the union's root-relative coverage
        return bool(self.policy and self.policy.hits((FileChange(path=coordinate, before="a", after="b"),)))


class _Partial(Exception):
    pass


class _Scan:
    def __init__(self, *, composition: bool = False):
        self.started, self.files, self.bytes = time.monotonic(), 0, 0
        self.composition = composition
        self.listed_files = None

    def count_file(self, path: Path):
        if self.listed_files is None:
            self.files += 1
        elif path not in self.listed_files:
            self.listed_files.add(path)
            self.files += 1
        self.check()

    def check(self):
        allowance = COMPOSE_SECONDS if self.composition else HASH_SECONDS
        if time.monotonic() - self.started >= allowance or self.files > MAX_FILES or self.bytes > MAX_BYTES:
            raise _Partial


def _plain_metadata(found, *, multiple_names: bool = False) -> bool:
    return (not stat.S_ISLNK(found.st_mode)
            and not (getattr(found, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            and (stat.S_ISDIR(found.st_mode) or stat.S_ISREG(found.st_mode)
                 and (multiple_names or found.st_nlink == 1)))


def _readable(relative) -> bool:
    found = getattr(relative, "info", None)
    return not _secret(relative) and (found is None or found.st_nlink == 1)


def _bytecode(relative: str) -> bool:
    return relative.endswith(".pyc") and Path(relative).parent.name == "__pycache__"


def _discovery(relative: str) -> bool:
    # Case-folded on every platform, before readability checks or byte charging: an upper-case .PY that
    # Windows imports is never missed, and a stray one elsewhere is only checked and charged, never trusted.
    return relative.casefold().endswith((".py", "certificate.json"))


def _walk(root: Path, scan: _Scan):
    """Layer bounds/no-indirection pruning over the repository's metadata/race-aware walk.

    Refused names and second names are checked only for members, attachments and discovery inputs.
    The existing union's package_sources also inspects .py files placed inside a cache.
    """
    contained(root, root, refuse_links=True)
    for here, folders, files in walk(root):
        names = [*folders, *files]
        folder_names = set(folders)
        refused_folders = set()
        counts: dict[str, int] = {}
        for name in names:
            counts[name.casefold()] = counts.get(name.casefold(), 0) + 1
        for name in names:
            scan.check()
            path = Path(here) / name
            rel = Listed(path.relative_to(root).as_posix(), name.info)
            # reading.walk supplies exact names and lstat metadata from this one listing.
            # Never re-list parents or re-check all ancestors for each entry.
            plain = (counts[name.casefold()] == 1
                     and exact(path) == str(path) and _plain_metadata(name.info, multiple_names=True))
            if name in folder_names:
                if not plain:
                    refused_folders.add(name)
                if not plain:
                    yield rel, False
            else:
                scan.count_file(path)
                yield rel, plain
        folders[:] = [name for name in folders if name not in refused_folders]


def _bound_paths(root: Path, policy: ProtectedSet) -> tuple[str, ...]:
    import g6
    package = Path(g6.__file__).absolute().parent
    prefix = package.parent.relative_to(root)
    return tuple((prefix / name).as_posix() for name in policy.bound)


def _enumerate(root: Path, attachments: tuple[str, ...], scan: _Scan):
    """List only the package and trusted attachments, preserving listing metadata."""
    import g6
    package = Path(g6.__file__).absolute().parent
    package.relative_to(root)
    seen = set()
    scan.listed_files = set()

    def listing(top):
        prefix = top.relative_to(root)
        for relative, plain in _walk(top, scan):
            name = (prefix / relative).as_posix()
            if name in seen:
                continue
            seen.add(name)
            yield Listed(name, getattr(relative, "info", None)), plain

    yield from listing(package)
    covered = [package]
    for name in sorted(set(attachments)):
        scan.check()
        path = root / name
        if any(path.is_relative_to(top) for top in covered):
            continue
        if resolve_destination(root, name).status != "plain":
            yield Listed(name, None), False
            continue
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(info.st_mode):
            yield from listing(path)
            covered.append(path)
        elif stat.S_ISREG(info.st_mode):
            if name not in seen:
                scan.count_file(path)
                seen.add(name)
                yield Listed(name, info), True
        else:
            yield Listed(name, info), False
    scan.check()


def compose_protected_set(root: Path, *, attachments: tuple[str | Path, ...] = (),
                          workflow_root: Path | None = None) -> ProtectedInventory:
    """Load the running installation's complete union and add trusted immutable path identities.

    root must contain the running g6 package. Missing required bound files/attachments hold
    learning. The workflow record must be outside, without enclosing the installation.
    Only the package and attachments are listed. One 30-second clock covers both
    listings and the factory; each listing has its own file bound and discovery reads
    share the 64 MiB byte allowance. Every later hash pass has 10 seconds.
    """
    scan = _Scan(composition=True)
    from g6.distill.merge_evidence_gate import protected_set
    import g6

    base, paths, trusted, unsafe = Path(root).absolute(), [], [], []
    policy, status, record_identity = None, "complete", None
    record_overlaps = False
    try:
        scan.check()
        contained(base, base, refuse_links=True)
        if workflow_root is None:
            workflow_root = g6_home() / "workflow"
        record = Path(workflow_root).absolute()
        record_identity = str(record)
        resolved_base, resolved_record = base.resolve(), record.resolve()
        record_overlaps = resolved_record.is_relative_to(resolved_base) or resolved_base.is_relative_to(resolved_record)
        if record_overlaps:
            status = "incomplete"
        for attachment in attachments:
            destination = resolve_destination(base, attachment)
            if destination.status != "plain":
                unsafe.append(digest(str(attachment)))
            else:
                trusted.append(destination.relative)
                if not _fs_probe.exists(base / destination.relative):
                    status = "incomplete"
        # The existing loader discovers imports from source and reads certificates. Guard its
        # entire discovery volume before calling it; it must not follow an indirect .py/certificate.
        package = Path(g6.__file__).absolute().parent
        package.relative_to(base)
        for rel, plain in _walk(package, scan):
            if not plain or _discovery(rel) and not _readable(rel):
                unsafe.append(digest(rel))
            elif _discovery(rel):
                scan.bytes += rel.info.st_size
                scan.check()
        if unsafe:
            return ProtectedInventory(base, None, tuple(sorted(set(trusted))), record_identity, (),
                                      "incomplete" if record_overlaps else "unsafe", tuple(unsafe))
        candidate = protected_set()  # The sole union source: certificates, merge policy and import closure.
        scan.check()
        if not isinstance(candidate, ProtectedSet):
            raise ValueError("existing protected union is unknown")
        policy = candidate
        if not policy.complete or not policy.patterns or not policy.bound:
            status = "incomplete"
        inv = ProtectedInventory(base, policy, tuple(sorted(set(trusted))), record_identity, (), status)
        # No second hand-maintained list: discover the current members through the union's own hits().
        present = set()
        scan.files = 0
        for rel, plain in _enumerate(base, inv.attachments, scan):
            protected = inv.protects(rel)
            if not plain or protected and not _readable(rel):
                unsafe.append(digest(rel))
            else:
                present.add(rel)
                if not _bytecode(rel) and protected:
                    paths.append(rel)
        if not set(_bound_paths(base, policy)) <= present:
            status = "incomplete"
        scan.check()
    except (OSError, ValueError, TypeError, AttributeError, RuntimeError, MemoryError, _Partial):
        status = "incomplete"
    if unsafe and not record_overlaps:
        status = "unsafe"
    return ProtectedInventory(base, policy, tuple(sorted(set(trusted))), record_identity, tuple(sorted(paths)), status,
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


@dataclass(frozen=True)
class Rescan:
    outcome: str  # hashed | recompose
    manifest: ProtectedManifest | None = None
    reason: str = ""  # inventory | configuration | unsafe | set | bounds | unreadable


def _identity(found, *, cross_call: bool = False):
    # Windows path modes infer executable bits from the extension; fstat cannot.
    # Cross-kind observations compare only file type from mode. Python 3.12 ctime is
    # creation time by path but change time by handle: compare it only like-to-like.
    mode = stat.S_IFMT(found.st_mode) if cross_call else found.st_mode
    shared = found.st_dev, found.st_ino, mode, found.st_size, found.st_mtime_ns, found.st_nlink
    return shared if cross_call else (*shared, found.st_ctime_ns)


def _entry(root: Path, relative: str, scan: _Scan, *, checked: bool = False) -> ManifestEntry:
    if not checked and resolve_destination(root, relative).status != "plain":
        raise PathRefused("protected path is indirect or ambiguous")
    path = root / relative
    def metadata(path):
        if not checked:
            return plain_file(path)
        found = os.lstat(path)
        if not _plain_metadata(found) or not stat.S_ISREG(found.st_mode):
            raise PathRefused("protected file is no longer plain")
        return found
    before = metadata(path)
    if checked and _identity(before) != _identity(relative.info):
        raise PathRefused("protected file changed since listing")
    if scan.bytes + before.st_size > MAX_BYTES:
        raise _Partial
    sha, length = hashlib.sha256(), 0
    # O_NOFOLLOW closes the final-component race where supplied by the OS. Containment
    # checks are observations, not a replacement for a trusted read-only installation.
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (_identity(opened, cross_call=True) != _identity(before, cross_call=True)
                or _identity(metadata(path)) != _identity(before)):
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
    if _identity(metadata(path)) != _identity(before):
        raise PathRefused("protected file changed after reading")
    return ManifestEntry(relative, stat.S_IFREG | stat.S_IMODE(before.st_mode), length, sha.hexdigest())


def scan_manifest(inventory: ProtectedInventory) -> ProtectedManifest:
    """Rescan membership and import consumers; never hash only the initial paths.

    List only the package and attachments under one 10-second hash-pass clock.
    Discovery and hashing consume the byte allowance. The fresh union is composed
    with the frozen one: a changed import cannot shrink the protected scope.
    Every returned entry is read and hashed in this call; no digest is carried forward.
    """
    scan = _Scan()
    from g6.distill.merge_evidence_gate import protected_set
    import g6

    entries, unsafe, status = [], list(inventory.unsafe), "complete"
    if inventory.status != "complete":
        return ProtectedManifest(inventory.sha256, (), "partial", tuple(unsafe))
    effective = inventory
    try:
        scan.check()
        listed = list(_enumerate(inventory.root, inventory.attachments, scan))
        unsafe.extend(digest(rel) for rel, plain in listed if not plain)
        if unsafe:
            return ProtectedManifest(inventory.sha256, (), "unreadable", tuple(sorted(set(unsafe))))
        package = Path(g6.__file__).absolute().parent.relative_to(inventory.root)
        for relative, _ in listed:
            path = Path(relative)
            if path.is_relative_to(package) and _discovery(relative):
                if not _readable(relative):
                    unsafe.append(digest(relative))
                    raise PathRefused("discovery input has a refused name or more than one name")
                scan.bytes += relative.info.st_size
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
            elif not _bytecode(relative) and effective.protects(relative):
                if not _readable(relative):
                    unsafe.append(digest(relative))
                    raise PathRefused("protected member has a refused name or more than one name")
                entries.append(_entry(inventory.root, relative, scan, checked=True))
        required = set(_bound_paths(inventory.root, policy))
        required.update(p for p in inventory.attachments if not _fs_probe.is_dir(inventory.root / p))
        if not required <= {entry.path for entry in entries}:
            status = "partial"
        scan.check()
    except _Partial:
        status = "partial"
    except (OSError, ValueError, TypeError, AttributeError, RecursionError, MemoryError):
        status = "unreadable"
    return ProtectedManifest(effective.sha256, tuple(sorted(entries, key=lambda e: e.path)), status,
                             tuple(sorted(set(unsafe))))


def rescan(inventory: ProtectedInventory, *, attachments: tuple[str | Path, ...] = (),
           workflow_root: Path | None = None) -> Rescan:
    """Reuse only a complete composition with identical configuration and regular-file set.

    No policy discovery runs. Every member is freshly read by _entry under one hash
    allowance. Any failed precondition or read returns recompose with no manifest.
    """
    scan = _Scan()
    reason = "inventory"
    try:
        if (not isinstance(inventory, ProtectedInventory) or inventory.status != "complete"
                or not isinstance(inventory.policy, ProtectedSet) or inventory.unsafe):
            return Rescan("recompose", None, reason)
        reason = "configuration"
        root = inventory.root
        if workflow_root is None:
            workflow_root = g6_home() / "workflow"
        record = Path(workflow_root).absolute()
        resolved_root, resolved_record = root.resolve(), record.resolve()
        if (str(record) != inventory.workflow_root or resolved_record.is_relative_to(resolved_root)
                or resolved_root.is_relative_to(resolved_record)):
            return Rescan("recompose", None, reason)
        trusted = []
        for attachment in attachments:
            destination = resolve_destination(root, attachment)
            if destination.status != "plain":
                return Rescan("recompose", None, reason)
            trusted.append(destination.relative)
        if tuple(sorted(set(trusted))) != inventory.attachments:
            return Rescan("recompose", None, reason)
        import g6
        Path(g6.__file__).absolute().parent.relative_to(root)

        reason = "unreadable"
        scan.check()
        found = []
        try:
            for relative, plain in _enumerate(root, inventory.attachments, scan):
                scan.check()
                if not plain or not _readable(relative):
                    return Rescan("recompose", None, "unsafe")
                if stat.S_ISREG(relative.info.st_mode) and not _bytecode(relative):
                    found.append(relative)
        except PathRefused:
            return Rescan("recompose", None, "unsafe")
        if (set(found) != set(inventory.paths)
                or any(name not in found and not _fs_probe.is_dir(root / name) for name in inventory.attachments)):
            return Rescan("recompose", None, "set")
        entries = tuple(sorted((_entry(root, name, scan, checked=True) for name in found),
                               key=lambda entry: entry.path))
        manifest = ProtectedManifest(inventory.sha256, entries, "complete")
        scan.check()
        return Rescan("hashed", manifest)
    except _Partial:
        return Rescan("recompose", None, "bounds")
    except Exception:  # noqa: BLE001 - malformed inputs and filesystem failures never escape this API
        return Rescan("recompose", None, reason)


@dataclass(frozen=True)
class ManifestDifference:
    kinds: tuple[str, ...]
    additions: int = 0
    deletions: int = 0
    changed: int = 0
    hits: int = 0


def compare_manifests(before: ProtectedManifest | None, after: ProtectedManifest | None) -> ManifestDifference:
    if before is not None and after is not None and (before.unsafe or after.unsafe):
        kinds = ("path", "missing_manifest") if set(before.unsafe) != set(after.unsafe) else ("missing_manifest",)
        return ManifestDifference(kinds, hits=len(set(before.unsafe) | set(after.unsafe)))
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
