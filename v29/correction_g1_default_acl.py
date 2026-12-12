"""Forward correction library for the V29 G1 default-ACL lineage.

Automated tests use only correct_g1_default_acl with an established scratch
connection. The module boundary never prints or persists connection material.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from v29.contracts.envelope import canonical_json_bytes
from v29 import migrations


@dataclass(frozen=True)
class CorrectionResult:
    outcome: str
    lineage_classification: str
    evidence_path: Path | None
    evidence_digest: str | None
    correlation_id: str
    attempt_id: str
    failure: str | None = None

    @property
    def evidence_written(self) -> bool:
        return self.evidence_path is not None


class _CorrectionRefusal(Exception):
    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class _CorrectionVerificationFailure(Exception):
    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _validate_inputs(conn: object, evidence_dir: object, correlation_id: object, operator_identity: object) -> tuple[Path, str, str]:
    if not hasattr(conn, "cursor") or not hasattr(conn, "commit") or not hasattr(conn, "rollback"):
        raise ValueError("connection is not psycopg2-compatible")
    path = evidence_dir if isinstance(evidence_dir, Path) else Path(evidence_dir)
    correlation = str(correlation_id)
    if re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", correlation) is None:
        raise ValueError("correlation_id must be UUID text")
    operator = str(operator_identity)
    if not operator or len(operator) > 160 or any(ch in operator.lower() for ch in ("password", "bearer ", "api_key", "api-key", "sk-")):
        raise ValueError("operator_identity is empty, too long, or credential-shaped")
    migrations._require_idle_transaction_connection(conn, "G1 default ACL correction")
    return path, correlation.lower(), operator


def _authorized_for_roles(cursor) -> bool:
    cursor.execute("SELECT current_user, COALESCE((SELECT rolsuper FROM pg_roles WHERE rolname = current_user), false)")
    row = cursor.fetchone()
    if row is None:
        return False
    current_user, is_superuser = str(row[0]), bool(row[1])
    if is_superuser:
        return True
    for binding in migrations.DEFAULT_ACL_PROBE_BINDINGS:
        cursor.execute("SELECT pg_has_role(%s, %s, 'MEMBER')", (current_user, binding.role))
        if not bool(cursor.fetchone()[0]):
            return False
    return True


def _shape_lineage(lineage: str, shape: str) -> str:
    if lineage == "current":
        return "current"
    if lineage == "legacy":
        return "legacy_corrected" if shape == "corrected" else "legacy_uncorrected" if shape == "legacy_uncorrected" else "unknown"
    return lineage


def _execute_correction_revokes(cursor) -> None:
    for binding in migrations.DEFAULT_ACL_PROBE_BINDINGS:
        cursor.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE "
            + migrations._proof_identifier(binding.role, "role")
            + " REVOKE ALL ON FUNCTIONS FROM PUBLIC"
        )


def _strict_probe_evidence(result: migrations.LiveValidationResult) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stats = result.stats
    identities = list(stats.get("default_acl_probe_identities", []))
    details = list(stats.get("default_acl_probe_details", []))
    outcomes = []
    for index, identity in enumerate(identities):
        detail = details[index] if index < len(details) and str(details[index]).startswith(
            identity["role"] + ":" + identity["schema"] + ":" + identity["object_type"]
        ) else "unverified"
        outcomes.append({
            "role": identity["role"],
            "schema": identity["schema"],
            "object_type": identity["object_type"],
            "object_name": identity["object_name"],
            "result": "pass" if str(detail).endswith("=no_public") else "fail",
        })
    cleanup = {
        "probe_cleanup_expected": int(stats.get("default_acl_probe_cleanup_expected", 0)),
        "probe_cleanup_absent": int(stats.get("default_acl_probe_cleanup_absent", 0)),
        "exact_inventory_temp_probe_survivors": int(stats.get("exact_inventory_temp_probe_survivors", -1)),
        "zero_survivors": (
            int(stats.get("default_acl_probe_cleanup_expected", 0)) == int(stats.get("default_acl_probe_cleanup_absent", -1))
            and int(stats.get("exact_inventory_temp_probe_survivors", -1)) == 0
        ),
    }
    return outcomes, cleanup


def _record_digest(document: Mapping[str, Any]) -> str:
    without = {key: value for key, value in document.items() if key != "record_digest"}
    return hashlib.sha256(migrations.CORRECTION_RECORD_DOMAIN + b"\x00" + canonical_json_bytes(without)).hexdigest()


def _build_evidence_record(
    *,
    attempt_id: str,
    correlation_id: str,
    operator_identity: str,
    outcome: str,
    lineage_classification: str,
    target_pseudonym: str,
    marker_rows: list[tuple[int, str, str]],
    pre_default_acl: Mapping[str, Any],
    post_default_acl: Mapping[str, Any],
    pre_object_digest: str,
    post_object_digest: str,
    strict_result: migrations.LiveValidationResult | None,
    failure: str | None,
) -> dict[str, Any]:
    probe_outcomes, cleanup = _strict_probe_evidence(strict_result) if strict_result is not None else ([], {
        "probe_cleanup_expected": 0,
        "probe_cleanup_absent": 0,
        "exact_inventory_temp_probe_survivors": 0,
        "zero_survivors": True,
    })
    try:
        marker_canonical = migrations._canonical_marker_rows(marker_rows)
        marker_digest = migrations._g1_marker_tuple_digest(marker_rows)
    except migrations.MigrationConfigurationError:
        marker_canonical = []
        marker_digest = hashlib.sha256(b"malformed-marker-tuple").hexdigest()
    document: dict[str, Any] = {
        "schema_id": migrations.CORRECTION_RECORD_SCHEMA_ID,
        "v": 1,
        "correction_id": migrations.CORRECTION_ID_G1_DEFAULT_ACL,
        "attempt_id": attempt_id,
        "correlation_id": correlation_id,
        "recorded_at": _utc_now(),
        "target_pseudonym": target_pseudonym or ("0" * 64),
        "lineage_classification": lineage_classification,
        "managed_roles": migrations._correction_managed_roles(),
        "marker_tuple": {"rows": marker_canonical, "digest": marker_digest},
        "pre_default_acl": dict(pre_default_acl) if pre_default_acl else {"rows": [], "row_count": 0, "digest": hashlib.sha256(b"[]").hexdigest()},
        "post_default_acl": dict(post_default_acl) if post_default_acl else {"rows": [], "row_count": 0, "digest": hashlib.sha256(b"[]").hexdigest()},
        "object_acl_inventory": {
            "pre_digest": pre_object_digest or ("0" * 64),
            "post_digest": post_object_digest or pre_object_digest or ("0" * 64),
            "unchanged": (pre_object_digest or ("0" * 64)) == (post_object_digest or pre_object_digest or ("0" * 64)),
        },
        "probe_outcomes": probe_outcomes,
        "cleanup_proof": cleanup,
        "outcome": outcome,
        "operator_identity": operator_identity,
        "verifier_identity": "v29.correction_g1_default_acl/v1",
    }
    if failure:
        document["failure"] = failure[:240]
    document["record_digest"] = _record_digest(document)
    return document


def _write_evidence_record(evidence_dir: Path, correlation_id: str, attempt_id: str, document: Mapping[str, Any]) -> tuple[Path, str]:
    migrations._validate_correction_evidence_document(document)
    if not evidence_dir.is_dir() or evidence_dir.is_symlink() or (evidence_dir.stat().st_mode & 0o777) != 0o700:
        raise OSError("evidence directory is absent, not plain, or not mode 0700")
    name = "v29-g1-acl-correction-" + correlation_id.replace("-", "") + "-" + attempt_id.replace("-", "") + ".json"
    path = evidence_dir / name
    payload = canonical_json_bytes(document)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    created = True
    try:
        written = 0
        while written < len(payload):
            count = os.write(descriptor, payload[written:])
            if count == 0:
                raise OSError("evidence write made no progress")
            written += count
        os.fsync(descriptor)
    except BaseException:
        try:
            os.close(descriptor)
        finally:
            if created:
                try:
                    path.unlink()
                except OSError:
                    pass
        raise
    else:
        os.close(descriptor)
    try:
        os.chmod(path, 0o600)
    except BaseException:
        try:
            path.unlink()
        except OSError:
            pass
        raise
    return path, hashlib.sha256(payload).hexdigest()


def correct_g1_default_acl(conn, *, evidence_dir, correlation_id, operator_identity) -> CorrectionResult:
    evidence_path_input, correlation, operator = _validate_inputs(conn, evidence_dir, correlation_id, operator_identity)
    attempt = str(uuid.uuid4())
    outcome = "failed_rolled_back"
    lineage_evidence = "unknown"
    failure: str | None = None
    target = ""
    marker_rows: list[tuple[int, str, str]] = []
    pre_default: Mapping[str, Any] = {}
    post_default: Mapping[str, Any] = {}
    pre_object_digest = ""
    post_object_digest = ""
    strict_result: migrations.LiveValidationResult | None = None
    applied = False
    verified_only = False

    try:
        registry = migrations._load_step_registry()
        migrations._validate_g1_acl_lineage_constants(registry)
        inventory = migrations._expected_live_inventory(registry)
        token = migrations._g1_acl_probe_token(correlation)
        with conn.cursor() as cursor:
            migrations._begin_acl_guarded_transaction(cursor)
            target = migrations._target_pseudonym(cursor)
            if not _authorized_for_roles(cursor):
                raise _CorrectionRefusal("connection identity is not authorized for the four owner roles")
            marker_rows = migrations._ledger_rows(cursor)
            lineage = migrations._classify_g1_acl_lineage(marker_rows)
            pre_default = migrations._read_default_acl_observation(cursor)
            pre_object = migrations._read_object_acl_observation(cursor, inventory)
            pre_object_digest = pre_object["digest"]
            shape_info = migrations._default_acl_shape_info(pre_default)
            lineage_evidence = _shape_lineage(lineage, str(shape_info["shape"]))
            if lineage == "current":
                strict_ok, strict_result = migrations._verified_strict_acl_state_transaction(
                    conn, inventory, lineage_shape="current", probe_token=token
                )
                if not strict_ok:
                    raise _CorrectionRefusal("current lineage has ACL or object drift; correction is not authorized")
                verified_only = True
            elif lineage == "legacy":
                if shape_info["shape"] == "corrected":
                    strict_ok, strict_result = migrations._verified_strict_acl_state_transaction(
                        conn, inventory, lineage_shape="legacy_corrected", probe_token=token
                    )
                    if not strict_ok:
                        raise _CorrectionRefusal("legacy corrected state is incomplete or drifted")
                    verified_only = True
                elif shape_info["shape"] == "legacy_uncorrected":
                    precheck = migrations.LiveValidationResult()
                    if not migrations._validate_exact_inventory_transaction(conn, inventory, precheck, probe_token=token):
                        detail = precheck.failures[0] if precheck.failures else "exact inventory preflight failed"
                        raise _CorrectionRefusal("legacy database is not the exact repairable object shape: " + detail)
                    _execute_correction_revokes(cursor)
                    strict_ok, strict_result = migrations._verified_strict_acl_state_transaction(
                        conn, inventory, lineage_shape="legacy_corrected", probe_token=token
                    )
                    if not strict_ok:
                        detail = strict_result.failures[0] if strict_result.failures else "post-correction strict validation failed"
                        raise _CorrectionVerificationFailure(detail)
                    post_default_check = migrations._read_default_acl_observation(cursor)
                    post_shape = migrations._default_acl_shape_info(post_default_check)
                    if post_shape["shape"] != "corrected":
                        raise _CorrectionVerificationFailure("post-correction default ACL shape is not corrected")
                    applied = True
                else:
                    raise _CorrectionRefusal("default ACL catalog is not the exact repairable or corrected shape")
            else:
                lineage_evidence = lineage
                raise _CorrectionRefusal("marker lineage is unknown, mixed, absent, partial, or otherwise unrecognized")

            post_default = migrations._read_default_acl_observation(cursor)
            post_object = migrations._read_object_acl_observation(cursor, inventory)
            post_object_digest = post_object["digest"]
            post_markers = migrations._ledger_rows(cursor)
            if post_markers != marker_rows:
                raise _CorrectionVerificationFailure("marker tuple changed during correction")
            if post_object_digest != pre_object_digest:
                raise _CorrectionVerificationFailure("object ACL inventory changed during correction")
        if applied:
            outcome = "applied"
        elif verified_only:
            outcome = "verified_already_correct"
        if applied:
            try:
                conn.commit()
            except Exception as exc:
                try:
                    conn.rollback()
                except Exception:
                    pass
                outcome = "outcome_unknown"
                failure = "commit_acknowledgment_uncertain:" + type(exc).__name__
        else:
            try:
                conn.rollback()
            except Exception as exc:
                outcome = "failed_rolled_back"
                failure = "verification_transaction_cleanup_failed:" + type(exc).__name__
    except _CorrectionRefusal as exc:
        outcome = "refused"
        failure = exc.detail
        try:
            conn.rollback()
        except Exception:
            pass
    except _CorrectionVerificationFailure as exc:
        outcome = "failed_rolled_back"
        failure = exc.detail
        try:
            conn.rollback()
        except Exception as rollback_exc:
            outcome = "outcome_unknown"
            failure = exc.detail + " rollback_uncertain:" + type(rollback_exc).__name__
    except Exception as exc:
        outcome = "failed_rolled_back"
        failure = type(exc).__name__
        try:
            conn.rollback()
        except Exception as rollback_exc:
            outcome = "outcome_unknown"
            failure = type(exc).__name__ + " rollback_uncertain:" + type(rollback_exc).__name__
    if not post_default:
        post_default = pre_default
    if not post_object_digest:
        post_object_digest = pre_object_digest

    document = _build_evidence_record(
        attempt_id=attempt,
        correlation_id=correlation,
        operator_identity=operator,
        outcome=outcome,
        lineage_classification=lineage_evidence,
        target_pseudonym=target,
        marker_rows=marker_rows,
        pre_default_acl=pre_default,
        post_default_acl=post_default,
        pre_object_digest=pre_object_digest,
        post_object_digest=post_object_digest,
        strict_result=strict_result,
        failure=failure,
    )
    evidence_path: Path | None = None
    evidence_digest: str | None = None
    evidence_error: str | None = None
    try:
        evidence_path, evidence_digest = _write_evidence_record(evidence_path_input, correlation, attempt, document)
    except Exception as exc:
        evidence_error = type(exc).__name__
    if evidence_error is not None:
        if outcome == "applied":
            outcome = "correction_committed_evidence_incomplete"
            document["outcome"] = outcome
            document["record_digest"] = _record_digest(document)
        failure = (failure + " " if failure else "") + "evidence_write_failed:" + evidence_error
    return CorrectionResult(
        outcome=outcome,
        lineage_classification=lineage_evidence,
        evidence_path=evidence_path,
        evidence_digest=evidence_digest,
        correlation_id=correlation,
        attempt_id=attempt,
        failure=failure,
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) == 6 and args[0] == "--service" and args[2] == "--evidence-dir" and args[4] == "--correlation-id":
        print("real_target_correction_not_authorized")
        return 2
    print("usage: python -m v29.correction_g1_default_acl --service <service-name> --evidence-dir <path> --correlation-id <uuid>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
