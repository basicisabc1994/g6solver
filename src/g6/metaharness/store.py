# SPDX-License-Identifier: Apache-2.0
"""The profile store (KS K7) and the run ledger (K3): two append-only, hash-chained files (``g6.core.ledger``).

The store's rules live in its validation hook, so they hold for every row, however it is appended:

* a ``profile`` row holds a profile's content under its digest, which the content must have; a ``version`` row moves
  the head;
* the first version is ``initial`` (written at confirmation); ``activate`` needs a decision digest and a named person
  who is not an automated (``auto:``) name; ``rollback`` and ``demote`` may only point at a version a person approved
  (``initial`` or ``activate``), and ``demote`` only at the one approved before the current head (MH-7, MH-8);
* versions are numbered 0, 1, 2... with no gap.

Nothing is ever deleted: a rollback is a new row. ``accepted_by`` is recorded as given: G6 cannot prove that a person
typed it (owner ruling Q16; a stronger channel arrives with the MCP surface).
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from g6.core.principals import same_principal

from g6.core.adaptation_gate import is_automated
from g6.core.ledger import LedgerError, ChainLedger
from g6.metaharness.schema import DATA_CAP_BYTES, Profile

VERSION_KINDS = ("initial", "activate", "rollback", "demote")
APPROVED_KINDS = ("initial", "activate")
UNAUTHENTICATED = "accepted_by is recorded as given; G6 cannot prove a person gave it"


class RetainedRecordTooLarge(LedgerError):
    """Safe byte counts for a retained record refused before decoding."""

    def __init__(self, measured_bytes: int) -> None:
        super().__init__("a retained record exceeds the wire byte cap; content withheld")
        self.measured_bytes = measured_bytes
        self.cap_bytes = DATA_CAP_BYTES


def _check_raw_records(path: Path | None) -> None:
    """Refuse whole raw rows before opening or reconstructing a retained ledger."""
    if path is None or not path.exists():
        return
    with path.open("rb") as source:
        for raw in source:
            if len(raw) > DATA_CAP_BYTES:
                raise RetainedRecordTooLarge(len(raw))


def _versions(seen: Mapping[tuple[str, str], dict]) -> list[dict]:
    return [b for (k, _), b in seen.items() if k == "version"]


def _resolve(versions: list[dict], number: int) -> dict:
    """The approved version a version row stands for (a rollback or demotion points at an approved one)."""
    row = versions[number]
    return row if row["kind"] in APPROVED_KINDS else versions[row["target_version"]]


def _store_rules(kind: str, ident: str, body: dict, seen: Mapping[tuple[str, str], dict]) -> list[str]:
    if kind == "workflow":
        return [] if body.get("workflow_digest") and body.get("accepted_by") else ["workflow: digest and accepted_by"]
    if kind == "profile":
        # the content too: a row named by one profile's digest and holding another would run that other's code under
        # an approval of the first (the fresh review of the second fix pass, I1)
        try:
            content = Profile.model_validate(body.get("profile")).digest()
        except ValueError:
            content = None
        return [] if body.get("digest") == ident == content else ["profile: id must be the profile's digest"]
    if kind != "version":
        return [f"unknown kind {kind!r}"]
    versions = _versions(seen)
    problems = []
    if not any(k == "workflow" for (k, _) in seen):
        problems.append("version: the workflow has not been confirmed")
    if body.get("version") != len(versions) or ident != str(len(versions)):
        problems.append(f"version: expected number {len(versions)}")
    if body.get("kind") not in VERSION_KINDS:
        return [*problems, f"version: kind must be one of {VERSION_KINDS}"]
    if ("profile", str(body.get("profile_digest"))) not in seen:
        problems.append("version: its profile is not in the store")
    who = str(body.get("accepted_by") or "")
    if body["kind"] == "initial" and versions:
        problems.append("version: initial must be the first")
    if body["kind"] != "initial" and not versions:
        problems.append("version: the first must be initial")
    if body["kind"] == "activate":
        if not body.get("decision_digest"):
            problems.append("activate: no decision digest")
        if not who.strip() or is_automated(who):
            problems.append("activate: a person must accept it (no empty or auto: name)")
        if same_principal(who, body.get("proposer")):
            problems.append("activate: the acceptor is the proposer")
    if body["kind"] in ("rollback", "demote"):
        target = body.get("target_version")
        if not isinstance(target, int) or not 0 <= target < len(versions):
            return [*problems, f"{body['kind']}: target_version must be an earlier version"]
        if versions[target]["kind"] not in APPROVED_KINDS:
            problems.append(f"{body['kind']}: the target was not approved by a person")
        elif versions[target]["profile_digest"] != body.get("profile_digest"):
            problems.append(f"{body['kind']}: profile_digest is not the target's")
        if body["kind"] == "rollback" and (not who.strip() or is_automated(who)):
            problems.append("rollback: a person must ask for it")
        if body["kind"] == "demote":
            approved = [n for n, v in enumerate(versions) if v["kind"] in APPROVED_KINDS]
            current = _resolve(versions, len(versions) - 1)
            earlier = [n for n in approved if versions[n] is not current and n < versions.index(current)]
            if not earlier or target != earlier[-1]:
                problems.append("demote: only to the version approved before the current one")
    return problems


class ProfileStore:
    def __init__(self, path: str | Path | None = None, *, expect_head: str | None = None) -> None:
        self._workspace = Path(path).parent if path is not None else None
        _check_raw_records(Path(path) if path is not None else None)
        try:
            self._chain = ChainLedger(path, expect_head=expect_head, validate=_store_rules)
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None

    def head_hash(self) -> str:
        try:
            return self._chain.head()
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None

    def confirmed(self) -> dict | None:
        try:
            rows = [e["body"] for e in self._chain.entries() if e["kind"] == "workflow"]
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None
        return rows[-1] if rows else None

    def confirm(self, *, workflow_digest: str, judging_sha256: str, held_out_digest: str, accepted_by: str,
                at: str) -> str:
        # each re-confirmation of the same workflow gets its own row id: after G6's judging code changed, and since F2
        # whenever a person confirms from a G6 state folder that has not recorded it (another client, a third time)
        try:
            taken = {e["id"] for e in self._chain.entries() if e["kind"] == "workflow"}
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None
        ident, again = workflow_digest, 1
        while ident in taken:
            ident = f"{workflow_digest}:{judging_sha256}" + (f":{again}" if again > 1 else "")
            again += 1
        try:
            return self._chain.append("workflow", ident, {
                "workflow_digest": workflow_digest, "judging_sha256": judging_sha256, "held_out_digest": held_out_digest,
                "accepted_by": accepted_by, "identity": UNAUTHENTICATED, "at": at})
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None

    def _put_profile(self, profile: Profile) -> str:
        d = profile.digest()
        try:
            if ("profile", d) not in {(e["kind"], e["id"]) for e in self._chain.entries()}:
                self._chain.append("profile", d, {"digest": d, "profile": profile.model_dump(mode="json")})
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None
        return d

    def versions(self) -> list[dict]:
        try:
            return [e["body"] for e in self._chain.entries() if e["kind"] == "version"]
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None

    def profile(self, profile_digest: str) -> Profile:
        try:
            return Profile.model_validate(self._chain.get("profile", profile_digest)["profile"])
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None

    def head(self) -> tuple[int, Profile] | None:
        versions = self.versions()
        if not versions:
            return None
        return versions[-1]["version"], self.profile(versions[-1]["profile_digest"])

    def approved(self) -> list[int]:
        return [v["version"] for v in self.versions() if v["kind"] in APPROVED_KINDS]

    def current_approved(self) -> int | None:
        versions = self.versions()
        return _resolve(versions, len(versions) - 1)["version"] if versions else None

    def append_version(self, kind: str, profile: Profile, *, at: str, accepted_by: str = "", decision_digest: str = "",
                       proposer: str = "", target_version: int | None = None, ledger_head: str = "",
                       snapshot: str = "", reason: str = "", project_id: str = "", workflow_digest: str = "") -> int:
        from g6.core.ledger import digest
        from g6.metaharness import credit_ledger

        versions = self.versions()
        number = len(versions)
        if self._workspace is not None:
            if kind == "initial" and not versions:
                credit_ledger.initialize(self._workspace)
            elif kind == "demote" and versions:
                # Persist revocation first: store replay and crashes must never resurrect approval credit.
                activation = digest(_resolve(versions, number - 1))
                credit_ledger.record(self._workspace, "demotion", activation, {"activation_digest": activation},
                                     required=True)
        digest_ = self._put_profile(profile)
        body: dict[str, Any] = {"version": number, "kind": kind, "profile_digest": digest_, "at": at,
                                "accepted_by": accepted_by, "identity": UNAUTHENTICATED if accepted_by else "",
                                "decision_digest": decision_digest, "proposer": proposer, "ledger_head": ledger_head,
                                "snapshot": snapshot, "reason": reason}
        if target_version is not None:
            body["target_version"] = target_version
        if project_id or workflow_digest:
            body.update(project_id=project_id, workflow_digest=workflow_digest)
        try:
            self._chain.append("version", str(number), body)
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None
        return number

    def verify(self) -> tuple[str, ...]:
        try:
            return self._chain.verify()
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None


class RunLedger:
    """One row per run (``purpose``: live, evaluation, control, shadow) and per evaluation and decision. A proposal
    (``candidate``) and a held-out report (``report``) are kept whole under their digests, and so is the MCP session
    that proposed a change (``proposed_by``), so another process can approve a decision they led to."""

    def __init__(self, path: str | Path | None = None, *, expect_head: str | None = None) -> None:
        self._workspace = Path(path).parent if path is not None else None
        _check_raw_records(Path(path) if path is not None else None)
        try:
            self._chain = ChainLedger(path, expect_head=expect_head, validate=self._rules)
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None

    @staticmethod
    def _rules(kind: str, ident: str, body: dict, seen: Mapping[tuple[str, str], dict]) -> list[str]:
        if kind == "run":
            need = ("workflow_digest", "profile_digest", "purpose", "completion_state")
            return [f"run: {k} is required" for k in need if not body.get(k)]
        if kind in ("evaluation", "decision", "ticket", "proposal", "selection", "tuning_run", "candidate", "report"):
            return []
        if kind == "proposed_by":
            return [] if body.get("proposal_digest") and body.get("session") else [
                "proposed_by: a proposal digest and a session are required"]
        if kind == "client_consent":
            from g6.core.ledger import digest
            decision = seen.get(("decision", body.get("decision_digest")), {})
            valid = (digest(body) == ident and decision
                     and body.get("candidate_digest") == decision.get("candidate_digest")
                     and body.get("proposal_digest") == decision.get("proposal_digest")
                     and body.get("method") == "mcp-elicitation"
                     and body.get("identity_authenticated") is False and body.get("accepted_by"))
            return [] if valid else ["client_consent: a recorded decision and its exact candidate are required"]
        if kind == "setting":
            return [] if body.get("accepted_by") else ["setting: a person must make it (accepted_by)"]
        if kind in ("vault", "incident"):
            return [] if body.get("digest") or body.get("fixture_digest") else [f"{kind}: a digest is required"]
        return [f"unknown kind {kind!r}"]

    # the g6.core.vault ledger protocol: a sealed held-out file and any incident against it are ledger rows
    def add_vault(self, vault_id: str, fixture_digest: str, *, files: int, roots: int) -> str:
        try:
            return self._chain.append("vault", vault_id, {"vault_id": vault_id, "digest": fixture_digest, "files": files,
                                                          "roots": roots})
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None

    def add_incident(self, kind: str, **fields: Any) -> str:
        ident = f"incident-{len(self.rows('incident')) + 1}"
        try:
            return self._chain.append("incident", ident, {**fields, "incident_id": ident, "type": kind})
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None

    def append(self, kind: str, ident: str, body: dict) -> str:
        try:
            result = self._chain.append(kind, ident, body)
            if kind == "proposal" and self._workspace is not None:
                from g6.metaharness import credit_ledger

                try:
                    content = self._chain.get("candidate", ident)
                except KeyError:
                    content = {}  # absent complete proposal content earns no credit
                credit_ledger.record(self._workspace, "proposal", ident,
                                     credit_ledger.proposal_record(body, content))
            return result
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None

    def has(self, kind: str, ident: str) -> bool:
        try:
            try:
                self._chain.get(kind, ident)
            except (RecursionError, MemoryError):
                raise LedgerError("a stored JSON record exceeds decoder limits") from None
        except KeyError:
            return False
        return True

    def check_raw_records(self) -> None:
        """Measure complete backing records before retrieval for reconstruction."""
        _check_raw_records(self._chain.path)

    def get(self, kind: str, ident: str) -> dict:
        """One row's body (``KeyError`` when there is none)."""
        try:
            return self._chain.get(kind, ident)
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None

    def rows(self, kind: str | None = None) -> list[dict]:
        try:
            return [e["body"] | {"_id": e["id"], "_kind": e["kind"]} for e in self._chain.entries()
                    if kind is None or e["kind"] == kind]
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None

    def head(self) -> str:
        try:
            return self._chain.head()
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None

    def verify(self) -> tuple[str, ...]:
        try:
            return self._chain.verify()
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None
