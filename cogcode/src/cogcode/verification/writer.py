"""Verification Result Writer (§13.1, §11.2)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from ..domain.errors import CogcodeError, ErrorCode
from ..storage.db import connect, jsonb, transaction
from .manifest import VerificationResultBundle, VerificationStatus

__all__ = ["VerificationWriter"]

_TERMINAL = {
    VerificationStatus.PASSED, VerificationStatus.FAILED,
    VerificationStatus.INTERRUPTED, VerificationStatus.RUNNER_ERROR,
    VerificationStatus.NO_TESTS, VerificationStatus.TIMEOUT,
}


def _uuid(value: object, path: str = "$") -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise CogcodeError(ErrorCode.INVALID_REQUEST, "invalid UUID",
                           path=path) from None


@dataclass(frozen=True)
class VerificationLease:
    verification_run_id: str
    attempt: int
    lease_token: str


class VerificationWriter:
    def __init__(self, dsn: str):
        if not isinstance(dsn, str) or not dsn:
            raise ValueError("dsn is required")
        self.dsn = dsn

    def ensure_run(self, *, snapshot_id: str, run_key: str, config_hash: str,
                   test_manifest_sha256: str,
                   verification_run_id: str | None = None) -> str:
        snapshot = _uuid(snapshot_id, "$.snapshot_id")
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select verification_run_id from verification_runs "
                        "where run_key = %s", (run_key,))
                    row = cur.fetchone()
                    if row is not None:
                        return str(row["verification_run_id"])
                    run_id = (str(uuid.UUID(str(verification_run_id)))
                              if verification_run_id is not None
                              else str(uuid.uuid4()))
                    cur.execute(
                        "select snapshot_hash from code_snapshots "
                        "where snapshot_id = %s", (snapshot,))
                    snapshot_row = cur.fetchone()
                    if snapshot_row is None:
                        raise CogcodeError(ErrorCode.NOT_FOUND,
                                           "snapshot not found")
                    cur.execute(
                        """
                        insert into verification_runs
                            (verification_run_id, snapshot_id, snapshot_hash,
                             run_key, config_hash, test_manifest_sha256,
                             status)
                        values (%s, %s, %s, %s, %s, %s, 'queued')
                        """,
                        (run_id, snapshot, snapshot_row["snapshot_hash"],
                         run_key, config_hash, test_manifest_sha256),
                    )
                    return run_id
        finally:
            conn.close()

    def claim(self, verification_run_id: str, *, owner: str,
              lease_ms: int = 30_000) -> VerificationLease:
        run_id = _uuid(verification_run_id, "$.verification_run_id")
        token = str(uuid.uuid4())
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        update verification_runs
                           set status = 'running',
                               lease_owner = %s,
                               lease_token = %s,
                               attempt = attempt + 1,
                               expires_at = now() + (%s::bigint * interval '1 millisecond')
                         where verification_run_id = %s
                           and (status in ('queued', 'expired')
                                or (status = 'running' and expires_at < now()))
                        returning attempt
                        """,
                        (owner, token, lease_ms, run_id),
                    )
                    row = cur.fetchone()
                    if row is None:
                        raise CogcodeError(
                            ErrorCode.STATE_CONFLICT,
                            "verification run is not claimable")
                    return VerificationLease(str(run_id), int(row["attempt"]),
                                              token)
        finally:
            conn.close()

    def write(self, bundle: VerificationResultBundle, *,
              lease_token: str | None = None,
              attempt: int | None = None) -> str:
        conn = connect(self.dsn)
        try:
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        "select * from verification_runs "
                        "where verification_run_id = %s for update",
                        (bundle.verification_run_id,))
                    run = cur.fetchone()
                    if run is None:
                        raise CogcodeError(ErrorCode.NOT_FOUND,
                                           "verification run not found")
                    if run["status"] in {item.value for item in _TERMINAL}:
                        if run["bundle_sha256"] == bundle.bundle_sha256:
                            return bundle.bundle_sha256
                        raise CogcodeError(
                            ErrorCode.RESULT_BUNDLE_INVALID,
                            "a different verification bundle was accepted",
                            path="$.bundle_sha256")
                    if (run["run_key"] != bundle.run_key
                            or run["snapshot_hash"] != bundle.snapshot_hash
                            or run["config_hash"] != bundle.config_hash
                            or run["test_manifest_sha256"]
                            != bundle.test_manifest_sha256):
                        raise CogcodeError(
                            ErrorCode.RESULT_BUNDLE_INVALID,
                            "verification bundle coordinates do not match the run")
                    if lease_token is not None:
                        if run["lease_token"] != lease_token:
                            raise CogcodeError(
                                ErrorCode.RESULT_BUNDLE_INVALID,
                                "late or stale verification lease token")
                        if attempt is not None and run["attempt"] != attempt:
                            raise CogcodeError(
                                ErrorCode.RESULT_BUNDLE_INVALID,
                                "stale verification attempt")
                    for case in bundle.cases:
                        cur.execute(
                            """
                            insert into verification_cases
                                (verification_run_id, testcase_id, status,
                                 duration_ms, contract_ids, evidence)
                            values (%s, %s, %s, %s, %s, %s)
                            """,
                            (bundle.verification_run_id, case.testcase_id,
                             case.status, case.duration_ms,
                             list(case.contract_ids), jsonb({})),
                        )
                        for contract in case.contract_ids:
                            cur.execute(
                                """
                                insert into verification_case_contracts
                                    (verification_run_id, testcase_id,
                                     contract_key, status, duration_ms, evidence)
                                values (%s, %s, %s, %s, %s, %s)
                                """,
                                (bundle.verification_run_id,
                                 case.testcase_id, contract, case.status,
                                 case.duration_ms,
                                 jsonb({"testcase_id": case.testcase_id})),
                            )
                    cur.execute(
                        """
                        update verification_runs
                           set status = %s,
                               exit_code = %s,
                               junit_xml_sha256 = %s,
                               stdout_sha256 = %s,
                               stderr_sha256 = %s,
                               truncated = %s,
                               bundle_sha256 = %s,
                               expires_at = null
                         where verification_run_id = %s
                        """,
                        (bundle.status.value, bundle.exit_code,
                         bundle.junit_xml_sha256, bundle.stdout_sha256,
                         bundle.stderr_sha256, bundle.truncated,
                         bundle.bundle_sha256, bundle.verification_run_id),
                    )
                    cur.execute(
                        """
                        insert into events
                            (event_id, project_id, event_type, payload)
                        select %s, cs.project_id, 'verification.completed', %s
                          from code_snapshots cs where cs.snapshot_id = %s
                        """,
                        (str(uuid.uuid4()), jsonb({
                            "verification_run_id": bundle.verification_run_id,
                            "snapshot_hash": bundle.snapshot_hash,
                            "status": bundle.status.value,
                            "bundle_sha256": bundle.bundle_sha256,
                        }), bundle.snapshot_id),
                    )
            return bundle.bundle_sha256
        finally:
            conn.close()
