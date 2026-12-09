"""Narrow PostgreSQL repository with fixed, parameterized SQL only.

The injected connection is the trusted composition's service connection.  No
constructor imports a driver, opens a socket, or accepts SQL from callers.
Domain authorization, canonicalization, and external IO live above this layer.
"""
from __future__ import annotations

import contextlib
import json
from typing import Any, Iterator, Protocol, Sequence, runtime_checkable


class Cursor(Protocol):
    description: Any
    def execute(self, query: str, params: Sequence[Any] | None = None) -> Any: ...
    def fetchone(self) -> Any: ...
    def fetchall(self) -> list[Any]: ...


class Connection(Protocol):
    autocommit: bool
    def cursor(self) -> Any: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...


class Transaction(Protocol):
    """Narrow injected database protocol; implementations remain outside V28."""
    def cursor(self) -> Cursor: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...
    @property
    def autocommit(self) -> bool: ...


def _mapping(cur: Cursor, row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    return {column.name: value for column, value in zip(cur.description, row)}


def _one(cur: Cursor) -> dict[str, Any] | None:
    return _mapping(cur, cur.fetchone())


def _many(cur: Cursor) -> list[dict[str, Any]]:
    return [_mapping(cur, row) for row in cur.fetchall()]


class Repository:
    """Fixed persistence operations for M1 setup and later control modules.

    Every method executes one constant statement.  The caller owns the short
    READ COMMITTED transaction and supplies values already validated by the
    domain boundary.  There is deliberately no generic execute/query escape.
    """

    def __init__(self, connection: Transaction):
        if getattr(connection, "autocommit", True):
            raise ValueError("repository requires a non-autocommit transaction connection")
        self._connection = connection

    @contextlib.contextmanager
    def transaction(self) -> Iterator["Repository"]:
        try:
            yield self
        except BaseException:
            self._connection.rollback()
            raise
        else:
            self._connection.commit()

    def lock_receipt(self, principal: str, request_key: str) -> None:
        # Identity text is canonical JSON supplied by the executor.  Hashes
        # serialize even colliding unrelated receipts; collision is harmless.
        import json
        identity = json.dumps([principal, request_key], ensure_ascii=False, separators=(",", ":"))
        with self._connection.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (identity,))

    def savepoint(self, name: str = "v28_domain") -> None:
        # Names are selected only by this class, never by callers.
        if name != "v28_domain":
            raise ValueError("fixed savepoint name required")
        with self._connection.cursor() as cur:
            cur.execute("SAVEPOINT v28_domain")

    def rollback_to_savepoint(self, name: str = "v28_domain") -> None:
        if name != "v28_domain":
            raise ValueError("fixed savepoint name required")
        with self._connection.cursor() as cur:
            cur.execute("ROLLBACK TO SAVEPOINT v28_domain")

    def release_savepoint(self, name: str = "v28_domain") -> None:
        if name != "v28_domain":
            raise ValueError("fixed savepoint name required")
        with self._connection.cursor() as cur:
            cur.execute("RELEASE SAVEPOINT v28_domain")

    def defer_constraints(self) -> None:
        with self._connection.cursor() as cur:
            cur.execute("SET CONSTRAINTS ALL DEFERRED")

    def insert_artifact(self, artifact_hash: bytes, media_type: str, content: bytes) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.artifact_blobs
                (artifact_hash, media_type, content, size_bytes)
                VALUES (%s, %s, %s, %s) ON CONFLICT (artifact_hash) DO NOTHING
                RETURNING artifact_hash""", (artifact_hash, media_type, content, len(content)))
            return cur.fetchone() is not None

    def artifact(self, artifact_hash: bytes) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT artifact_hash, media_type, content, size_bytes, created_at
                FROM v28.artifact_blobs WHERE artifact_hash=%s""", (artifact_hash,))
            return _one(cur)

    def insert_epic(self, epic_id: str, title: str, scope: dict, non_goals: list,
                    acceptance_policy: dict) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.epics
                (epic_id, title, status, scope, non_goals, acceptance_policy)
                VALUES (%s, %s, 'active', %s::jsonb, %s::jsonb, %s::jsonb)""",
                (epic_id, title, json.dumps(scope), json.dumps(non_goals), json.dumps(acceptance_policy)))

    def epic(self, epic_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT epic_id, title, status, revision, scope, non_goals,
                acceptance_policy, created_at, updated_at FROM v28.epics
                WHERE epic_id=%s FOR UPDATE""", (epic_id,))
            return _one(cur)

    def update_epic(self, epic_id: str, expected_revision: int, status: str) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""UPDATE v28.epics SET status=%s, revision=revision+1,
                updated_at=now() WHERE epic_id=%s AND revision=%s
                RETURNING epic_id""", (status, epic_id, expected_revision))
            return cur.fetchone() is not None

    def insert_spec_revision(self, spec_revision_id: str, epic_id: str,
                             parent_revision_id: str | None, artifact_hash: bytes,
                             git_uri: str | None, git_commit: str | None,
                             content_hash: bytes) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.spec_revisions
                (spec_revision_id, epic_id, parent_revision_id, artifact_hash,
                 git_uri, git_commit, content_hash)
                VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (spec_revision_id, epic_id, parent_revision_id, artifact_hash,
                 git_uri, git_commit, content_hash))

    def spec_revision(self, spec_revision_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT * FROM v28.spec_revisions
                WHERE spec_revision_id=%s""", (spec_revision_id,))
            return _one(cur)

    def insert_spec_approval(self, spec_revision_id: str, epic_id: str,
                             expected_epic_revision: int, approval_ref: dict,
                             reviewer_principal: str, review_evidence_ids: list[str]) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.spec_approvals
                (spec_revision_id, epic_id, expected_epic_revision, approval_ref,
                 reviewer_principal, review_evidence_ids)
                VALUES (%s,%s,%s,%s::jsonb,%s,%s::uuid[])""",
                (spec_revision_id, epic_id, expected_epic_revision, json.dumps(approval_ref),
                 reviewer_principal, review_evidence_ids))

    def spec_approval(self, spec_revision_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.spec_approvals WHERE spec_revision_id=%s",
                        (spec_revision_id,))
            return _one(cur)

    def insert_decision(self, decision_id: str, epic_id: str, supersedes_id: str | None,
                        actor_principal: str, reason: str, scope: dict,
                        content_hash: bytes, artifact_hash: bytes | None) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.decisions
                (decision_id, epic_id, supersedes_id, actor_principal, reason,
                 scope, content_hash, artifact_hash) VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s,%s)""",
                (decision_id, epic_id, supersedes_id, actor_principal, reason,
                 json.dumps(scope), content_hash, artifact_hash))

    def decision(self, decision_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.decisions WHERE decision_id=%s", (decision_id,))
            return _one(cur)

    def insert_gate_definition(self, gate_definition_id: str, version: int,
                               predicate_spec: dict, predicate_digest: bytes,
                               evaluator_digest: bytes) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.gate_definitions
                (gate_definition_id, version, predicate_spec, predicate_digest, evaluator_digest)
                VALUES (%s,%s,%s::jsonb,%s,%s)""",
                (gate_definition_id, version, json.dumps(predicate_spec), predicate_digest, evaluator_digest))

    def gate_definition(self, gate_definition_id: str, version: int) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT * FROM v28.gate_definitions
                WHERE gate_definition_id=%s AND version=%s""", (gate_definition_id, version))
            return _one(cur)

    def insert_card(self, card_id: str, epic_id: str, spec_revision_id: str, title: str,
                    acceptance_commands: list, *, stage: str = "implementation",
                    lane: str = "default", kind: str = "implementation",
                    severity: str = "normal", priority: int = 0) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.cards
                (card_id, epic_id, spec_revision_id, title, acceptance_commands,
                 stage, lane, kind, severity, priority)
                VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s)""",
                (card_id, epic_id, spec_revision_id, title, json.dumps(acceptance_commands),
                 stage, lane, kind, severity, priority))

    def card(self, card_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.cards WHERE card_id=%s FOR UPDATE", (card_id,))
            return _one(cur)

    def update_card(self, card_id: str, expected_revision: int, status: str,
                    current_claim_id: str | None = None) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""UPDATE v28.cards SET status=%s, revision=revision+1,
                current_claim_id=%s, updated_at=now()
                WHERE card_id=%s AND revision=%s RETURNING card_id""",
                (status, current_claim_id, card_id, expected_revision))
            return cur.fetchone() is not None

    def lock_repo_authority(self, repo_id: str) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.repo_path_authorities (repo_id)
                VALUES (%s) ON CONFLICT (repo_id) DO NOTHING""", (repo_id,))
            cur.execute("""SELECT repo_id FROM v28.repo_path_authorities
                WHERE repo_id=%s FOR UPDATE""", (repo_id,))

    def insert_owned_path(self, card_id: str, repo_id: str, normalized_path: str,
                          path_kind: str) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.card_owned_paths
                (card_id, repo_id, normalized_path, path_kind) VALUES (%s,%s,%s,%s)""",
                (card_id, repo_id, normalized_path, path_kind))

    def insert_claim(self, claim_id: str, card_id: str, card_revision: int,
                     owner_principal: str, owner_agent: str, claim_epoch: int,
                     lease_expires_at: Any) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.development_claims
                (claim_id, card_id, card_revision, owner_principal, owner_agent,
                 claim_epoch, lease_expires_at, state)
                VALUES (%s,%s,%s,%s,%s,%s,%s,'active')""",
                (claim_id, card_id, card_revision, owner_principal, owner_agent,
                 claim_epoch, lease_expires_at))

    def insert_claim_with_lease(self, claim_id: str, card_id: str, card_revision: int,
                               owner_principal: str, owner_agent: str,
                               claim_epoch: int, lease_ms: int) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.development_claims
                (claim_id, card_id, card_revision, owner_principal, owner_agent,
                 claim_epoch, lease_expires_at, state)
                VALUES (%s,%s,%s,%s,%s,%s,now()+%s*interval '1 millisecond','active')""",
                (claim_id, card_id, card_revision, owner_principal, owner_agent,
                 claim_epoch, lease_ms))

    def claim(self, claim_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.development_claims WHERE claim_id=%s FOR UPDATE",
                        (claim_id,))
            return _one(cur)

    def current_claim(self, card_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT * FROM v28.development_claims
                WHERE card_id=%s AND state IN ('active','quiescing')
                ORDER BY claim_epoch DESC LIMIT 1 FOR UPDATE""", (card_id,))
            return _one(cur)

    def current_claim_snapshot(self, card_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT * FROM v28.development_claims
                WHERE card_id=%s AND state IN ('active','quiescing')
                ORDER BY claim_epoch DESC LIMIT 1""", (card_id,))
            return _one(cur)

    def next_claim_epoch(self, card_id: str) -> int:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT coalesce(max(claim_epoch),0)+1
                FROM v28.development_claims WHERE card_id=%s""", (card_id,))
            return int(cur.fetchone()[0])

    def update_claim(self, claim_id: str, expected_epoch: int, state: str,
                     lease_expires_at: Any) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""UPDATE v28.development_claims SET state=%s,
                lease_expires_at=%s, updated_at=now() WHERE claim_id=%s AND claim_epoch=%s
                RETURNING claim_id""", (state, lease_expires_at, claim_id, expected_epoch))
            return cur.fetchone() is not None

    def renew_claim(self, claim_id: str, expected_epoch: int, lease_ms: int) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""UPDATE v28.development_claims
                SET lease_expires_at=now()+%s*interval '1 millisecond', updated_at=now()
                WHERE claim_id=%s AND claim_epoch=%s AND state='active'
                  AND lease_expires_at>now() RETURNING claim_id""",
                (lease_ms, claim_id, expected_epoch))
            return cur.fetchone() is not None

    def insert_path_claim(self, repo_id: str, normalized_path: str, claim_id: str,
                          card_id: str, claim_epoch: int, expires_at: Any) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.path_claims
                (repo_id, normalized_path, claim_id, card_id, claim_epoch, expires_at)
                VALUES (%s,%s,%s,%s,%s,%s)""",
                (repo_id, normalized_path, claim_id, card_id, claim_epoch, expires_at))

    def renew_path_claims(self, card_id: str, claim_id: str, claim_epoch: int,
                          lease_ms: int) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""UPDATE v28.path_claims
                SET expires_at=now()+%s*interval '1 millisecond'
                WHERE card_id=%s AND claim_id=%s AND claim_epoch=%s""",
                (lease_ms, card_id, claim_id, claim_epoch))

    def path_claims(self, card_id: str) -> list[dict[str, Any]]:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT * FROM v28.path_claims WHERE card_id=%s
                ORDER BY repo_id, normalized_path""", (card_id,))
            return _many(cur)

    def conflicting_path_claim(self, repo_id: str, normalized_path: str,
                               path_kind: str, exclude_claim_id: str | None = None) -> dict[str, Any] | None:
        # The caller holds the repo authority lock.  A PathClaim is ownership,
        # not a lease filter: expiry fences the owner but never releases paths.
        # strpos(..., owned || '/') = 1 is an exact segment-boundary prefix test;
        # unlike LIKE it treats '%' and '_' as ordinary path bytes.
        with self._connection.cursor() as cur:
            cur.execute("""SELECT p.* FROM v28.path_claims p
                JOIN v28.card_owned_paths o ON o.card_id=p.card_id
                  AND o.repo_id=p.repo_id AND o.normalized_path=p.normalized_path
                WHERE p.repo_id=%s AND (%s::uuid IS NULL OR p.claim_id<>%s) AND (
                  p.normalized_path=%s OR
                  (o.path_kind='prefix' AND strpos(%s, o.normalized_path || '/')=1) OR
                  (%s='prefix' AND strpos(o.normalized_path, %s || '/')=1))
                LIMIT 1""", (repo_id, exclude_claim_id, exclude_claim_id, normalized_path,
                              normalized_path, path_kind, normalized_path))
            return _one(cur)

    def append_event(self, aggregate_type: str, aggregate_id: str, seq: int,
                     event_kind: str, payload: dict, payload_digest: bytes) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.events
                (aggregate_type, aggregate_id, seq, event_kind, payload, payload_digest)
                VALUES (%s,%s,%s,%s,%s::jsonb,%s)""",
                (aggregate_type, aggregate_id, seq, event_kind, json.dumps(payload), payload_digest))

    def events(self, aggregate_type: str, aggregate_id: str,
               limit: int = 256) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 256:
            raise ValueError("event limit must be in 1..256")
        with self._connection.cursor() as cur:
            cur.execute("""SELECT * FROM v28.events
                WHERE aggregate_type=%s AND aggregate_id=%s
                ORDER BY seq LIMIT %s""", (aggregate_type, aggregate_id, limit))
            return _many(cur)

    def command_receipt(self, principal: str, request_key: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT * FROM v28.command_receipts
                WHERE principal=%s AND request_key=%s""", (principal, request_key))
            return _one(cur)

    def insert_command_receipt(self, principal: str, request_key: str, verb: str,
                               canonical_bytes: bytes, request_digest: bytes,
                               disposition: str, response: dict) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.command_receipts
                (principal, request_key, verb, canonical_bytes, request_digest,
                 disposition, response) VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb)
                ON CONFLICT (principal, request_key) DO NOTHING RETURNING principal""",
                (principal, request_key, verb, canonical_bytes, request_digest,
                 disposition, json.dumps(response)))
            return cur.fetchone() is not None

    def card_snapshot(self, card_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.cards WHERE card_id=%s", (card_id,))
            return _one(cur)

    def epic_snapshot(self, epic_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.epics WHERE epic_id=%s", (epic_id,))
            return _one(cur)

    def claim_snapshot(self, claim_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.development_claims WHERE claim_id=%s", (claim_id,))
            return _one(cur)

    def owned_paths(self, card_id: str) -> list[dict[str, Any]]:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT repo_id, normalized_path, path_kind
                FROM v28.card_owned_paths WHERE card_id=%s
                ORDER BY repo_id, normalized_path""", (card_id,))
            return _many(cur)

    def required_gates(self, card_id: str) -> list[dict[str, Any]]:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT gate_definition_id, gate_version
                FROM v28.card_required_gates WHERE card_id=%s
                ORDER BY gate_definition_id""", (card_id,))
            return _many(cur)

    def insert_required_gate(self, card_id: str, gate_definition_id: str,
                             gate_version: int) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.card_required_gates
                (card_id, gate_definition_id, gate_version) VALUES (%s,%s,%s)""",
                (card_id, gate_definition_id, gate_version))

    def update_card_resume_condition(self, card_id: str, expected_revision: int,
                                     status: str, resume_condition: dict | None) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""UPDATE v28.cards SET status=%s, revision=revision+1,
                resume_condition=%s::jsonb, updated_at=now()
                WHERE card_id=%s AND revision=%s RETURNING card_id""",
                (status, None if resume_condition is None else json.dumps(resume_condition), card_id, expected_revision))
            return cur.fetchone() is not None

    def delete_path_claims(self, card_id: str) -> None:
        with self._connection.cursor() as cur:
            cur.execute("DELETE FROM v28.path_claims WHERE card_id=%s", (card_id,))

    def delete_claim_path_claims(self, card_id: str, claim_id: str,
                                 claim_epoch: int) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""DELETE FROM v28.path_claims
                WHERE card_id=%s AND claim_id=%s AND claim_epoch=%s""",
                (card_id, claim_id, claim_epoch))

    def dispatch_ids_for_claim(self, card_id: str, claim_id: str,
                               claim_epoch: int) -> list[str]:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT dispatch_id FROM v28.dispatch_intents
                WHERE card_id=%s AND claim_id=%s AND claim_epoch=%s
                ORDER BY dispatch_id""", (card_id, claim_id, claim_epoch))
            return [row[0] for row in cur.fetchall()]

    def claim_has_blocking_debt(self, card_id: str, claim_id: str,
                                claim_epoch: int) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT
                EXISTS (SELECT 1 FROM v28.dispatch_intents d
                    WHERE d.card_id=%s AND d.claim_id=%s AND d.claim_epoch=%s
                      AND d.state NOT IN ('closed','cancelled'))
                OR EXISTS (SELECT 1 FROM v28.dispatch_attempts a
                    JOIN v28.dispatch_intents d ON d.dispatch_id=a.dispatch_id
                    WHERE d.card_id=%s AND d.claim_id=%s AND d.claim_epoch=%s
                      AND a.state IN ('permitted','unknown'))
                OR EXISTS (SELECT 1 FROM v28.quota_reservations q
                    JOIN v28.dispatch_intents d ON d.dispatch_id=q.dispatch_id
                    WHERE d.card_id=%s AND d.claim_id=%s AND d.claim_epoch=%s
                      AND q.state='held')""",
                (card_id, claim_id, claim_epoch, card_id, claim_id, claim_epoch,
                 card_id, claim_id, claim_epoch))
            return bool(cur.fetchone()[0])

    def active_intent(self, card_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT * FROM v28.dispatch_intents WHERE card_id=%s
                AND state NOT IN ('closed','cancelled') LIMIT 1""", (card_id,))
            return _one(cur)

    def evidence_rows(self, evidence_ids: list[str], card_id: str,
                      card_revision: int) -> list[dict[str, Any]]:
        if not evidence_ids:
            return []
        with self._connection.cursor() as cur:
            cur.execute("""SELECT evidence_id, card_id, card_revision, artifact_hash
                FROM v28.evidence_refs
                WHERE card_id=%s AND card_revision=%s AND evidence_id=ANY(%s::uuid[])
                ORDER BY evidence_id""", (card_id, card_revision, evidence_ids))
            return _many(cur)

    def epic_status_for_card(self, card_id: str) -> dict[str, Any] | None:
        """Single-read paused fast path; no Card/Claim/Path/Quota reads."""
        with self._connection.cursor() as cur:
            cur.execute("""SELECT e.epic_id, e.status FROM v28.epics e
                JOIN v28.cards c ON c.epic_id=e.epic_id WHERE c.card_id=%s""", (card_id,))
            return _one(cur)

    def operator_evidence_exists(self, evidence_id: str, card_id: str) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT EXISTS(SELECT 1 FROM v28.evidence_refs
                WHERE evidence_id=%s AND card_id=%s)""", (evidence_id, card_id))
            return bool(cur.fetchone()[0])

    def evidence_exists(self, evidence_ids: list[str]) -> bool:
        if not evidence_ids:
            return False
        with self._connection.cursor() as cur:
            cur.execute("""SELECT count(*) FROM v28.evidence_refs
                WHERE evidence_id=ANY(%s::uuid[])""", (evidence_ids,))
            return int(cur.fetchone()[0]) == len(set(evidence_ids))

    def epic_has_blocking_work(self, epic_id: str) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT
                EXISTS (SELECT 1 FROM v28.development_claims c JOIN v28.cards k
                    ON k.card_id=c.card_id WHERE k.epic_id=%s
                      AND c.state IN ('active','quiescing'))
                OR EXISTS (SELECT 1 FROM v28.dispatch_intents d JOIN v28.cards k
                    ON k.card_id=d.card_id WHERE k.epic_id=%s
                      AND d.state NOT IN ('closed','cancelled'))
                OR EXISTS (SELECT 1 FROM v28.dispatch_attempts a
                    JOIN v28.dispatch_intents d ON d.dispatch_id=a.dispatch_id
                    JOIN v28.cards k ON k.card_id=d.card_id WHERE k.epic_id=%s
                      AND a.state IN ('permitted','unknown'))
                OR EXISTS (SELECT 1 FROM v28.quota_reservations q JOIN v28.cards k
                    ON k.card_id=q.card_id WHERE k.epic_id=%s AND q.state='held')""",
                (epic_id, epic_id, epic_id, epic_id))
            return bool(cur.fetchone()[0])

    def lock_gate_definition(self, gate_definition_id: str) -> None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        ("v28:gate:" + gate_definition_id,))

    def gate_previous_version(self, gate_definition_id: str) -> int | None:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT max(version) FROM v28.gate_definitions
                WHERE gate_definition_id=%s""", (gate_definition_id,))
            value = cur.fetchone()[0]
            return None if value is None else int(value)

    def open_transfer(self, card_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT * FROM v28.claim_transfers
                WHERE card_id=%s AND state='quiescing' FOR UPDATE""", (card_id,))
            return _one(cur)

    def insert_transfer(self, transfer_id: str, card_id: str, old_claim_id: str,
                        old_claim_epoch: int, new_claim_id: str,
                        new_owner_principal: str, new_owner_agent: str,
                        initiated_by: str, lease_ms: int,
                        captured_dispatch_ids: list[str]) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.claim_transfers
                (transfer_id, card_id, old_claim_id, old_claim_epoch, new_claim_id,
                 new_owner_principal, new_owner_agent, initiated_by, lease_ms,
                 state, captured_dispatch_ids) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'quiescing',%s::uuid[])""",
                (transfer_id, card_id, old_claim_id, old_claim_epoch, new_claim_id,
                 new_owner_principal, new_owner_agent, initiated_by, lease_ms,
                 captured_dispatch_ids))

    def artifact_authorized(self, artifact_hash: bytes) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT
                EXISTS(SELECT 1 FROM v28.spec_revisions WHERE artifact_hash=%s)
                OR EXISTS(SELECT 1 FROM v28.decisions WHERE artifact_hash=%s)""",
                (artifact_hash, artifact_hash))
            return bool(cur.fetchone()[0])

    def quota_policy(self, epic_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.quota_policies WHERE epic_id=%s FOR UPDATE", (epic_id,))
            return _one(cur)

    def insert_quota_policy(self, epic_id: str, limit_units: int) -> None:
        with self._connection.cursor() as cur:
            cur.execute("INSERT INTO v28.quota_policies(epic_id,limit_units) VALUES (%s,%s)",
                        (epic_id, limit_units))

    def update_quota_policy(self, epic_id: str, expected_version: int,
                            limit_units: int) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""UPDATE v28.quota_policies SET limit_units=%s,
                version=version+1, updated_at=now() WHERE epic_id=%s AND version=%s
                RETURNING epic_id""", (limit_units, epic_id, expected_version))
            return cur.fetchone() is not None

    def insert_reservation(self, reservation_id: str, epic_id: str, card_id: str,
                           dispatch_id: str) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.quota_reservations
                (reservation_id,epic_id,card_id,dispatch_id,state) VALUES (%s,%s,%s,%s,'held')""",
                        (reservation_id, epic_id, card_id, dispatch_id))

    def reservation(self, reservation_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.quota_reservations WHERE reservation_id=%s FOR UPDATE",
                        (reservation_id,))
            return _one(cur)

    def reservation_snapshot(self, reservation_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.quota_reservations WHERE reservation_id=%s",
                        (reservation_id,))
            return _one(cur)

    def insert_quota_event(self, event_id: str, epic_id: str, reservation_id: str,
                           kind: str, effect_id: str) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.quota_events
                (quota_event_id,epic_id,reservation_id,kind,amount,effect_id)
                VALUES (%s,%s,%s,%s,1,%s)""", (event_id, epic_id, reservation_id, kind, effect_id))

    def release_reservation(self, reservation_id: str) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""UPDATE v28.quota_reservations SET state='released',settled_at=now()
                WHERE reservation_id=%s AND state='held' RETURNING reservation_id""", (reservation_id,))
            return cur.fetchone() is not None

    def insert_dispatch(self, dispatch_id: str, card_id: str, card_revision: int,
                        claim_id: str, claim_epoch: int, request_key: str,
                        cancel_request_key: str, client_session_key: str, session_id: str,
                        request_blob_hash: bytes, input_hash: bytes, reservation_id: str,
                        owner_principal: str) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.dispatch_intents
                (dispatch_id,card_id,card_revision,claim_id,claim_epoch,kind,request_key,
                 cancel_request_key,client_session_key,session_id,request_blob_hash,input_hash,
                 reservation_id,owner_principal,state) VALUES (%s,%s,%s,%s,%s,'implementation',
                 %s,%s,%s,%s,%s,%s,%s,%s,'created')""",
                (dispatch_id, card_id, card_revision, claim_id, claim_epoch, request_key,
                 cancel_request_key, client_session_key, session_id, request_blob_hash,
                 input_hash, reservation_id, owner_principal))

    def dispatch(self, dispatch_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.dispatch_intents WHERE dispatch_id=%s FOR UPDATE",
                        (dispatch_id,))
            return _one(cur)

    def dispatch_snapshot(self, dispatch_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.dispatch_intents WHERE dispatch_id=%s", (dispatch_id,))
            return _one(cur)

    def stored_start(self, dispatch_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT a.content FROM v28.artifact_blobs a
                JOIN v28.dispatch_intents d ON d.request_blob_hash=a.artifact_hash
                WHERE d.dispatch_id=%s""", (dispatch_id,))
            return _one(cur)

    def update_dispatch_fields(self, dispatch_id: str, expected_fence: int,
                               fields: dict[str, Any]) -> bool:
        allowed = {"state", "unknown_kind", "run_id", "binding_generation",
                   "driving_generation", "snapshot_status", "last_cursor", "fence"}
        if not fields or not set(fields) <= allowed:
            raise ValueError("closed dispatch update fields")
        columns = frozenset(fields)
        import json as _json
        params = []
        for column in ("state", "unknown_kind", "run_id", "binding_generation",
                       "driving_generation", "snapshot_status", "last_cursor", "fence"):
            if column in fields:
                value = fields[column]
                params.append(_json.dumps(value) if column == "last_cursor" and value is not None else value)
        params.extend((dispatch_id, expected_fence))
        params = tuple(params)
        with self._connection.cursor() as cur:
            if columns == frozenset({"fence"}):
                cur.execute("UPDATE v28.dispatch_intents SET owner_fence=%s,updated_at=now() WHERE dispatch_id=%s AND owner_fence=%s RETURNING dispatch_id", params)
            elif columns == frozenset({"state", "unknown_kind", "fence"}):
                cur.execute("UPDATE v28.dispatch_intents SET state=%s,unknown_kind=%s,owner_fence=%s,updated_at=now() WHERE dispatch_id=%s AND owner_fence=%s RETURNING dispatch_id", params)
            elif columns == frozenset({"state", "unknown_kind", "run_id", "binding_generation", "driving_generation", "snapshot_status", "last_cursor"}):
                cur.execute("UPDATE v28.dispatch_intents SET state=%s,unknown_kind=%s,run_id=%s,binding_generation=%s,driving_generation=%s,snapshot_status=%s,last_cursor=%s::jsonb,updated_at=now() WHERE dispatch_id=%s AND owner_fence=%s RETURNING dispatch_id", params)
            elif columns == frozenset({"state", "run_id", "binding_generation", "driving_generation", "snapshot_status", "last_cursor"}):
                cur.execute("UPDATE v28.dispatch_intents SET state=%s,run_id=%s,binding_generation=%s,driving_generation=%s,snapshot_status=%s,last_cursor=%s::jsonb,updated_at=now() WHERE dispatch_id=%s AND owner_fence=%s RETURNING dispatch_id", params)
            else:
                raise ValueError("unsupported dispatch update shape")
            return cur.fetchone() is not None

    def insert_attempt(self, attempt_id: str, dispatch_id: str, kind: str, fence: int,
                       incarnation_id: str, session_id: str, run_id: str | None = None,
                       binding_generation: int | None = None, driving_generation: int | None = None,
                       v27_request_key: str | None = None) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.dispatch_attempts
                (attempt_id,dispatch_id,kind,owner_fence,incarnation_id,state,session_id,
                 run_id,binding_generation,driving_generation,v27_request_key)
                VALUES (%s,%s,%s,%s,%s,'permitted',%s,%s,%s,%s,%s)""",
                (attempt_id, dispatch_id, kind, fence, incarnation_id, session_id,
                 run_id, binding_generation, driving_generation, v27_request_key))

    def attempt(self, attempt_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.dispatch_attempts WHERE attempt_id=%s FOR UPDATE",
                        (attempt_id,))
            return _one(cur)

    def attempts(self, dispatch_id: str) -> list[dict[str, Any]]:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.dispatch_attempts WHERE dispatch_id=%s ORDER BY created_at,attempt_id",
                        (dispatch_id,))
            return _many(cur)

    def unresolved_attempt(self, dispatch_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT * FROM v28.dispatch_attempts WHERE dispatch_id=%s
                AND state IN ('permitted','unknown') FOR UPDATE""", (dispatch_id,))
            return _one(cur)

    def resolve_attempt(self, attempt_id: str, expected_fence: int, state: str,
                        result_code: str, result_digest: bytes) -> bool:
        with self._connection.cursor() as cur:
            cur.execute("""UPDATE v28.dispatch_attempts SET state=%s,result_code=%s,
                result_digest=%s,resolved_at=CASE WHEN %s IN ('recorded','reconciled')
                THEN now() ELSE NULL END WHERE attempt_id=%s AND owner_fence=%s
                RETURNING attempt_id""", (state, result_code, result_digest, state,
                                          attempt_id, expected_fence))
            return cur.fetchone() is not None

    def insert_execution_receipt(self, receipt_id: str, dispatch_id: str, request_key: str,
                                 session_id: str, run_id: str | None, binding_generation: int | None,
                                 original_identity_digest: bytes | None, outcome_digest: bytes,
                                 disposition: str) -> None:
        with self._connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.execution_receipts
                (receipt_id,dispatch_id,request_key,session_id,run_id,binding_generation,
                 original_identity_digest,outcome_digest,disposition)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (dispatch_id) DO NOTHING""",
                (receipt_id, dispatch_id, request_key, session_id, run_id,
                 binding_generation, original_identity_digest, outcome_digest, disposition))

    def execution_receipt(self, dispatch_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT * FROM v28.execution_receipts WHERE dispatch_id=%s", (dispatch_id,))
            return _one(cur)

    def scan_dispatches(self, after_updated_at: Any = None, after_dispatch_id: str | None = None,
                        limit: int = 128, epic_ids: list[str] | None = None) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("scan limit")
        with self._connection.cursor() as cur:
            cur.execute("""SELECT d.*, q.state AS reservation_state, c.epic_id
                FROM v28.dispatch_intents d
                JOIN v28.quota_reservations q ON q.dispatch_id=d.dispatch_id
                JOIN v28.cards c ON c.card_id=d.card_id
                WHERE d.state NOT IN ('closed','cancelled')
                  AND (%s::uuid[] IS NULL OR c.epic_id=ANY(%s::uuid[]))
                  AND (%s::timestamptz IS NULL OR (d.updated_at,d.dispatch_id) > (%s,d.dispatch_id))
                ORDER BY d.updated_at,d.dispatch_id LIMIT %s""",
                        (epic_ids, epic_ids, after_updated_at, after_updated_at, limit))
            return _many(cur)

    def quota_used_units(self, epic_id: str) -> int:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT count(*) FROM v28.quota_reservations
                WHERE epic_id=%s AND state IN ('held','spent')""", (epic_id,))
            return int(cur.fetchone()[0])

    def quota_limit_units(self, epic_id: str) -> int:
        with self._connection.cursor() as cur:
            cur.execute("SELECT limit_units FROM v28.quota_policies WHERE epic_id=%s",
                        (epic_id,))
            row = cur.fetchone()
            return -1 if row is None else int(row[0])

    def lock_event_aggregate(self, aggregate_type: str, aggregate_id: str) -> None:
        """Serialize event sequence allocation for one aggregate/parent."""
        with self._connection.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        ("v28:event:" + aggregate_type + ":" + aggregate_id,))

    def lock_principal_aggregate(self, principal: str) -> None:
        with self._connection.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                        ("v28:event:principal:" + principal,))

    def next_event_seq(self, aggregate_type: str, aggregate_id: str) -> int:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT coalesce(max(seq),0)+1 FROM v28.events
                WHERE aggregate_type=%s AND aggregate_id=%s""",
                (aggregate_type, aggregate_id))
            return int(cur.fetchone()[0])

    def database_time(self) -> str:
        with self._connection.cursor() as cur:
            cur.execute("SELECT to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"')")
            return str(cur.fetchone()[0])

    def migration_marker(self) -> list[dict[str, Any]]:
        with self._connection.cursor() as cur:
            cur.execute("""SELECT version, name, ddl_sha256, catalog_sha256, applied_at
                FROM v28.schema_migrations ORDER BY version, name""")
            return _many(cur)
