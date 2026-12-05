"""Deterministic inverse-ledger comparators and scratch execution for v26 W4 §8.

The comparator functions do not trust sequence maxima, numeric contiguity, or
counts; the committed ordering evidence is the materialized `seq DESC` roster
and positions within that roster.  The lower half of this module also contains
the W4-03 real scratch-PostgreSQL execution matrix: measured calls use only the
frozen `w4ep_*` runtime entrypoints, fixture-control writes are completed before
each measurement window, and post-commit projection diffs are compared with the
frozen §8.4 write sets.  `run_scratch_inverse_matrix()` is the public machine
result entrypoint; `python -m v26.w4.harness.inverse_matrix` is the narrow CLI.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import threading
import time
from typing import Any, Callable, Iterable, Mapping, Sequence

ACTIVE_INTENT_STATUSES = frozenset({"planned", "claimed", "dispatched", "unknown"})
TERMINAL_INTENT_STATUSES = frozenset({"settled", "not_sent"})
INVERSE_STATUSES = frozenset({"pending", "consumed", "inverse_failed", "compensated_unknown"})
INVERSE_KINDS = frozenset({"restore_before_state"})
REQUIRED_DESCRIPTOR_FIELDS = (
    "fiber_id",
    "episode_id",
    "seq",
    "effect_id",
    "effect_version",
    "target_key",
    "observed_domain",
    "input_hash",
    "descriptor_digest",
    "descriptor_version",
    "before_owner_effect_id",
    "before_owner_effect_version",
    "before_state",
    "inverse_kind",
)
IDENTITY_FIELDS = (
    "owner_effect_id",
    "owner_effect_version",
    "observed_domain",
    "input_hash",
    "descriptor_digest",
    "descriptor_version",
)
ZERO_DELTA_OUTCOMES = frozenset(
    {
        "COMP_INTENT_REJECT",
        "INVALID_STATE_TRANSITION",
        "BLOCKED_INVERSE_FAILED",
        "CORRUPT_STOP",
        "IDENTITY_CONFLICT",
        "OUT_OF_ORDER_REJECT",
        "BLOCKED_COMPENSATION_DEBT",
        "EMPTY_LEDGER_CLOSE_ELIGIBLE",
        "LEDGER_EXHAUSTED_CLOSE_ELIGIBLE",
        "INVALID_ROOT",
        "POST_SEAL_REJECT",
    }
)


class InverseMatrixError(ValueError):
    pass


def decimal_text(value: Any, *, field: str = "bigint") -> str:
    if isinstance(value, bool):
        raise InverseMatrixError(f"{field} must be an integer decimal, got boolean")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str) and value and (value.isdigit() or (value.startswith("-") and value[1:].isdigit())):
        return str(int(value))
    raise InverseMatrixError(f"{field} must be an integer decimal string or int, got {value!r}")


def int_value(value: Any, *, field: str = "bigint") -> int:
    return int(decimal_text(value, field=field))


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_hex_utf8(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def derive_committed_view_digest(fiber_id: str, episode_id: str) -> str:
    """Frozen deterministic initial committed-view digest from interface §3."""
    return sha256_hex_utf8(f"{fiber_id}:{episode_id}:w4-spike-initial-view")


def normalize_inverse_row(row: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for field in ("seq", "effect_version", "descriptor_version", "before_owner_effect_version"):
        if field in out and out[field] is not None:
            out[field] = decimal_text(out[field], field=field)
    return out


def seq_desc_roster(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Materialize roster rows in descending seq order with 1-based positions."""
    normalized = [normalize_inverse_row(row) for row in rows]
    seen: set[str] = set()
    for row in normalized:
        seq = decimal_text(row.get("seq"), field="seq")
        if seq in seen:
            raise InverseMatrixError(f"duplicate inverse seq in roster input: {seq}")
        seen.add(seq)
    ordered = sorted(normalized, key=lambda row: int(row["seq"]), reverse=True)
    for index, row in enumerate(ordered, start=1):
        row["position"] = index
    return ordered


def roster_projection(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    projection: list[dict[str, Any]] = []
    for row in seq_desc_roster(rows):
        projection.append(
            {
                "position": row["position"],
                "seq": row["seq"],
                "status": row.get("status"),
                "effect_id": row.get("effect_id"),
                "effect_version": row.get("effect_version"),
                "target_key": row.get("target_key"),
                "input_hash": row.get("input_hash"),
                "descriptor_digest": row.get("descriptor_digest"),
                "descriptor_version": row.get("descriptor_version"),
                "consumed_receipt_id": row.get("consumed_receipt_id"),
            }
        )
    return projection


def descriptor_identity_complete(row: Mapping[str, Any]) -> bool:
    for field in REQUIRED_DESCRIPTOR_FIELDS:
        if field not in row or row[field] is None:
            return False
    if row.get("inverse_kind") not in INVERSE_KINDS:
        return False
    return True


def scan_seal(
    acquire_intents: Iterable[Mapping[str, Any]],
    compensation_intents: Iterable[Mapping[str, Any]],
    *,
    already_sealed: bool,
    inverse_failed_present: bool = False,
) -> dict[str, Any]:
    """Evaluate the §8.2 two-class seal scan without short-circuiting.

    Counts are total scanned row counts; blocker IDs are independently complete
    for acquisition and compensation active statuses.  `unknown` is intentionally
    active because W4 has no owner-authorized isolated-lost-intent release carrier.
    """
    acquire = list(acquire_intents)
    compensation = list(compensation_intents)
    blocking_acquire = [
        str(row.get("execution_id")) + ":" + str(row.get("attempt"))
        for row in acquire
        if str(row.get("settlement_status")) in ACTIVE_INTENT_STATUSES
    ]
    blocking_compensation = [
        str(row.get("execution_id")) + ":" + str(row.get("attempt"))
        for row in compensation
        if str(row.get("compensation_status")) in ACTIVE_INTENT_STATUSES
    ]
    unknown_or_unclassified = {
        "acquire": sorted(
            str(row.get("execution_id")) + ":" + str(row.get("attempt"))
            for row in acquire
            if str(row.get("settlement_status")) not in ACTIVE_INTENT_STATUSES | TERMINAL_INTENT_STATUSES
        ),
        "compensation": sorted(
            str(row.get("execution_id")) + ":" + str(row.get("attempt"))
            for row in compensation
            if str(row.get("compensation_status")) not in ACTIVE_INTENT_STATUSES | TERMINAL_INTENT_STATUSES
        ),
    }
    blockers = sorted(blocking_acquire) + sorted(blocking_compensation)
    if inverse_failed_present:
        outcome = "BLOCKED_INVERSE_FAILED"
    elif already_sealed:
        outcome = "ALREADY_SEALED"
    elif blockers or unknown_or_unclassified["acquire"] or unknown_or_unclassified["compensation"]:
        outcome = "DEFER_UNTIL_SEALED"
    else:
        outcome = "SEALABLE"
    return {
        "outcome": outcome,
        "already_sealed": bool(already_sealed),
        "sealed_in_this_tx": False,
        "sealable": outcome == "SEALABLE",
        "defer": outcome == "DEFER_UNTIL_SEALED",
        "acquire_scan_count": len(acquire),
        "compensation_scan_count": len(compensation),
        "active_acquire_count": len(blocking_acquire),
        "active_compensation_count": len(blocking_compensation),
        "blocking_acquire_ids": sorted(blocking_acquire),
        "blocking_compensation_ids": sorted(blocking_compensation),
        "unknown_or_unclassified_ids": unknown_or_unclassified,
        "scan_short_circuited": False,
    }


def _duplicate_values(values: Iterable[str]) -> list[str]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return sorted(value for value, count in counts.items() if count > 1)


def analyze_positional_prefix(
    rows: Iterable[Mapping[str, Any]],
    *,
    settlement_receipts: Iterable[Mapping[str, Any]] = (),
    settlement_progress: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Analyze the positional consumed prefix and persisted corruption shapes.

    Position 1 is the largest seq.  Only rows admitted as consumed at positions
    1..k count toward the prefix.  A consumed row at any later position is a
    persisted structural contradiction, never a caller ordering mistake.
    """
    roster = seq_desc_roster(rows)
    k = 0
    incomplete_consumed_positions: list[int] = []
    for row in roster:
        if row.get("status") == "consumed" and descriptor_identity_complete(row) and row["position"] == k + 1:
            k += 1
            continue
        if row.get("status") == "consumed" and not descriptor_identity_complete(row):
            incomplete_consumed_positions.append(int(row["position"]))
        break

    # The loop above intentionally stops at the first non-admitted frontier.
    # Corruption detection below still inspects the complete materialized roster.
    consumed_positions = [int(row["position"]) for row in roster if row.get("status") == "consumed"]
    consumed_after_frontier = sorted(position for position in consumed_positions if position > k)
    pending_positions = [int(row["position"]) for row in roster if row.get("status") == "pending"]
    failed_positions = [int(row["position"]) for row in roster if row.get("status") == "inverse_failed"]
    unknown_positions = [int(row["position"]) for row in roster if row.get("status") == "compensated_unknown"]

    effect_keys = [
        str(row.get("effect_id")) + "\x1f" + decimal_text(row.get("effect_version"), field="effect_version")
        for row in roster
        if row.get("effect_id") is not None and row.get("effect_version") is not None
    ]
    duplicate_effect_keys = _duplicate_values(effect_keys)

    consumed_receipt_ids = [
        str(row.get("consumed_receipt_id"))
        for row in roster
        if row.get("status") == "consumed" and row.get("consumed_receipt_id") is not None
    ]
    duplicate_consumed_receipt_ids = _duplicate_values(consumed_receipt_ids)

    receipt_identity_counts: dict[str, int] = {}
    for receipt in settlement_receipts:
        key = canonical_json(
            {
                "fiber_id": receipt.get("fiber_id"),
                "episode_id": receipt.get("episode_id"),
                "step_key": receipt.get("step_key"),
                "receipt_kind": receipt.get("receipt_kind"),
            }
        )
        receipt_identity_counts[key] = receipt_identity_counts.get(key, 0) + 1
    progress_identity_counts: dict[str, int] = {}
    for progress in settlement_progress:
        key = canonical_json(
            {
                "fiber_id": progress.get("fiber_id"),
                "episode_id": progress.get("episode_id"),
                "step_key": progress.get("step_key"),
                "result": progress.get("result"),
            }
        )
        progress_identity_counts[key] = progress_identity_counts.get(key, 0) + 1
    duplicate_external_settlement_evidence = sorted(
        [key for key, count in receipt_identity_counts.items() if count > 1]
        + [key for key, count in progress_identity_counts.items() if count > 1]
    )

    corruption_reasons: list[str] = []
    if consumed_after_frontier:
        corruption_reasons.append("consumed_after_frontier")
    if incomplete_consumed_positions:
        corruption_reasons.append("consumed_identity_incomplete")
    if duplicate_effect_keys:
        corruption_reasons.append("duplicate_effect_identity_across_seqs")
    if duplicate_consumed_receipt_ids or duplicate_external_settlement_evidence:
        corruption_reasons.append("duplicate_consumed_settlement_evidence")
    if any(position > k for position in failed_positions) and any(position > max(failed_positions or [0]) for position in consumed_positions):
        corruption_reasons.append("consumed_below_inverse_failed")
    if any(position > k for position in unknown_positions) and any(position > max(unknown_positions or [0]) for position in consumed_positions):
        corruption_reasons.append("consumed_below_compensated_unknown")

    frontier_position = k + 1 if roster else 0
    frontier_row = roster[frontier_position - 1] if roster and frontier_position <= len(roster) else None
    return {
        "seq_desc_roster": roster_projection(roster),
        "k": k,
        "frontier_position": frontier_position,
        "frontier_seq": frontier_row.get("seq") if frontier_row else None,
        "next_position": frontier_position if frontier_row else None,
        "next_seq": frontier_row.get("seq") if frontier_row else None,
        "consumed_positions": consumed_positions,
        "pending_positions": pending_positions,
        "inverse_failed_positions": failed_positions,
        "compensated_unknown_positions": unknown_positions,
        "consumed_after_frontier": consumed_after_frontier,
        "incomplete_consumed_positions": sorted(incomplete_consumed_positions),
        "duplicate_effect_identities": duplicate_effect_keys,
        "duplicate_consumed_receipt_ids": duplicate_consumed_receipt_ids,
        "duplicate_external_settlement_evidence": duplicate_external_settlement_evidence,
        "structural_corruption": bool(corruption_reasons),
        "corruption_reasons": corruption_reasons,
        "empty": not roster,
        "exhausted": bool(roster) and len(consumed_positions) == len(roster),
    }


def compare_request_identity(row: Mapping[str, Any], *, input_hash: str, descriptor_digest: str, descriptor_version: Any | None = None) -> dict[str, Any]:
    mismatches: list[str] = []
    if row.get("input_hash") != input_hash:
        mismatches.append("input_hash")
    if row.get("descriptor_digest") != descriptor_digest:
        mismatches.append("descriptor_digest")
    if descriptor_version is not None and row.get("descriptor_version") is not None:
        if decimal_text(row.get("descriptor_version"), field="descriptor_version") != decimal_text(descriptor_version, field="descriptor_version"):
            mismatches.append("descriptor_version")
    return {"exact": not mismatches, "mismatches": mismatches}


def evaluate_inverse_selection(
    rows: Iterable[Mapping[str, Any]],
    *,
    requested_seq: Any,
    input_hash: str,
    descriptor_digest: str,
    seal: Mapping[str, Any] | None = None,
    settlement_receipts: Iterable[Mapping[str, Any]] = (),
    settlement_progress: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Evaluate selector ordering and identity precedence for one request.

    The result `ELIGIBLE_FRONTIER_PENDING` is internal harness vocabulary meaning
    the row may proceed to inverse-row/target locking and ownership comparison;
    it is not an SQL outcome name.
    """
    roster = seq_desc_roster(rows)
    prefix = analyze_positional_prefix(
        roster,
        settlement_receipts=settlement_receipts,
        settlement_progress=settlement_progress,
    )
    requested_seq_text = decimal_text(requested_seq, field="requested_seq")
    row_by_seq = {row["seq"]: row for row in roster}
    requested_row = row_by_seq.get(requested_seq_text)
    inverse_failed_present = bool(prefix["inverse_failed_positions"])

    result: dict[str, Any] = {
        "requested_seq": requested_seq_text,
        "positional_prefix": prefix,
        "selection": None,
        "identity_comparison": None,
        "diagnostic": {},
    }

    if inverse_failed_present:
        result.update(
            {
                "outcome": "BLOCKED_INVERSE_FAILED",
                "selection": None,
                "diagnostic": {
                    "primary_precedence": "inverse_failed_before_structure",
                    "structural_corruption_also_present": bool(prefix["structural_corruption"]),
                    "corruption_reasons": list(prefix["corruption_reasons"]),
                },
            }
        )
        return result

    seal_state = dict(seal or {"outcome": "ALREADY_SEALED", "already_sealed": True})
    if seal_state.get("outcome") == "DEFER_UNTIL_SEALED" or seal_state.get("defer") is True:
        result.update({"outcome": "DEFER_UNTIL_SEALED", "diagnostic": {"seal": seal_state}})
        return result

    if prefix["structural_corruption"]:
        result.update({"outcome": "CORRUPT_STOP", "diagnostic": {"corruption_reasons": list(prefix["corruption_reasons"])}})
        return result
    if prefix["empty"]:
        result.update({"outcome": "EMPTY_LEDGER_CLOSE_ELIGIBLE", "diagnostic": {"close_performed": False}})
        return result
    if prefix["exhausted"]:
        result.update({"outcome": "LEDGER_EXHAUSTED_CLOSE_ELIGIBLE", "diagnostic": {"close_performed": False}})
        return result
    if requested_row is None:
        result.update({"outcome": "OUT_OF_ORDER_REJECT", "diagnostic": {"reason": "requested inverse row absent from materialized roster"}})
        return result

    identity = compare_request_identity(
        requested_row,
        input_hash=input_hash,
        descriptor_digest=descriptor_digest,
    )
    result["identity_comparison"] = identity
    if requested_row.get("status") == "consumed":
        if identity["exact"]:
            result.update(
                {
                    "outcome": "EXACT_RETRY_ADOPTED",
                    "selection": {
                        "position": requested_row["position"],
                        "seq": requested_row["seq"],
                        "settlement_receipt_id": requested_row.get("consumed_receipt_id"),
                        "zero_delta": True,
                    },
                }
            )
        else:
            result.update({"outcome": "IDENTITY_CONFLICT", "diagnostic": {"mismatches": identity["mismatches"], "zero_delta": True}})
        return result

    if int(requested_row["position"]) != int(prefix["k"]) + 1:
        result.update(
            {
                "outcome": "OUT_OF_ORDER_REJECT",
                "diagnostic": {
                    "requested_position": requested_row["position"],
                    "required_position": int(prefix["k"]) + 1,
                    "zero_delta": True,
                },
            }
        )
        return result

    if requested_row.get("status") == "compensated_unknown":
        result.update({"outcome": "BLOCKED_COMPENSATION_DEBT", "diagnostic": {"zero_delta": True, "counted_in_exact_prefix": False}})
        return result
    if requested_row.get("status") != "pending":
        result.update({"outcome": "CORRUPT_STOP", "diagnostic": {"corruption_reasons": ["frontier_status_not_pending"]}})
        return result
    if not identity["exact"]:
        result.update({"outcome": "IDENTITY_CONFLICT", "diagnostic": {"mismatches": identity["mismatches"], "zero_delta": True}})
        return result

    result.update(
        {
            "outcome": "ELIGIBLE_FRONTIER_PENDING",
            "selection": {
                "position": requested_row["position"],
                "seq": requested_row["seq"],
                "effect_id": requested_row.get("effect_id"),
                "effect_version": requested_row.get("effect_version"),
                "target_key": requested_row.get("target_key"),
            },
        }
    )
    return result


def compare_target_ownership(inverse_row: Mapping[str, Any], target_row: Mapping[str, Any] | None) -> dict[str, Any]:
    """Compare target ownership facts after mandatory row locks.

    A missing target or owner/version/domain mismatch is an ordinary inverse
    failure (`inverse_failed` write path), not an `IDENTITY_CONFLICT`.  The
    latter is reserved for request input_hash/descriptor identity mismatch.
    """
    if target_row is None:
        return {
            "exact": False,
            "failure_kind": "missing_target",
            "mismatches": ["target_missing"],
            "write_inverse_failed": True,
            "write_target": False,
        }
    comparisons = {
        "owner_effect_id": (target_row.get("owner_effect_id"), inverse_row.get("effect_id")),
        "owner_effect_version": (target_row.get("owner_effect_version"), inverse_row.get("effect_version")),
        "observed_domain": (target_row.get("observed_domain"), inverse_row.get("observed_domain")),
    }
    mismatches: list[str] = []
    details: dict[str, Any] = {}
    for field, (actual, expected) in comparisons.items():
        if field.endswith("version"):
            exact = decimal_text(actual, field=field) == decimal_text(expected, field=field)
        else:
            exact = actual == expected
        details[field] = {"expected": decimal_text(expected, field=field) if field.endswith("version") else expected, "observed": decimal_text(actual, field=field) if field.endswith("version") else actual, "exact": exact}
        if not exact:
            mismatches.append(field)
    return {
        "exact": not mismatches,
        "failure_kind": "target_ownership_mismatch" if mismatches else None,
        "mismatches": mismatches,
        "comparisons": details,
        "write_inverse_failed": bool(mismatches),
        "write_target": False if mismatches else True,
    }


def evaluate_consumption_after_locks(
    selection_result: Mapping[str, Any],
    inverse_row: Mapping[str, Any],
    target_row: Mapping[str, Any] | None,
    *,
    force_local_error: bool = False,
) -> dict[str, Any]:
    """Combine selector eligibility with ownership and deterministic local error."""
    if selection_result.get("outcome") != "ELIGIBLE_FRONTIER_PENDING":
        return dict(selection_result)
    ownership = compare_target_ownership(inverse_row, target_row)
    result: dict[str, Any] = {
        "positional_prefix": selection_result.get("positional_prefix"),
        "selection": selection_result.get("selection"),
        "identity_comparison": selection_result.get("identity_comparison"),
        "ownership_comparison": ownership,
    }
    if not ownership["exact"]:
        result.update(
            {
                "outcome": "inverse_failed",
                "failure": {
                    "failure_kind": ownership["failure_kind"],
                    "target_write": False,
                    "inverse_status": "inverse_failed",
                    "diagnostic_receipt": True,
                    "no_advance_progress": True,
                },
            }
        )
        return result
    if force_local_error:
        result.update(
            {
                "outcome": "inverse_failed",
                "failure": {
                    "failure_kind": "deterministic_local_inverse_error",
                    "compensation_dml_rolled_back": True,
                    "target_write": False,
                    "inverse_status": "inverse_failed",
                    "diagnostic_receipt": True,
                    "no_advance_progress": True,
                    "authority_lock_must_be_retained_through_failure_commit": True,
                },
            }
        )
        return result
    result.update(
        {
            "outcome": "CONSUMED",
            "failure": None,
            "success_write_set": {
                "inverse_status": "consumed",
                "target_restore_before_state": True,
                "compensation_receipt": True,
                "advance_progress": True,
                "atomic_same_top_level_transaction": True,
            },
        }
    )
    return result


def validate_effects_batch(effects: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Normalize a forward inverse-write batch before any lock/nextval side effect."""
    errors: list[str] = []
    if not effects:
        errors.append("effects array is empty")
    fibers = {row.get("fiber_id") for row in effects}
    episodes = {row.get("episode_id") for row in effects}
    if len(fibers) != 1 or len(episodes) != 1:
        errors.append("all effects must share one (fiber_id,episode_id)")
    target_keys: list[str] = []
    program_orders: list[int] = []
    effect_identities: list[str] = []
    required = (
        "fiber_id",
        "episode_id",
        "effect_id",
        "effect_version",
        "target_key",
        "observed_domain",
        "input_hash",
        "descriptor_digest",
        "descriptor_version",
        "before_owner_effect_id",
        "before_owner_effect_version",
        "before_state",
        "after_state",
        "program_order",
        "inverse_kind",
    )
    for index, row in enumerate(effects):
        for field in required:
            if field not in row or row[field] is None:
                errors.append(f"effects[{index}] missing {field}")
        if row.get("target_key") is not None:
            target_keys.append(str(row.get("target_key")))
        try:
            program_orders.append(int_value(row.get("program_order"), field="program_order"))
        except InverseMatrixError as exc:
            errors.append(f"effects[{index}] {exc}")
        effect_identities.append(str(row.get("effect_id")) + "\x1f" + str(row.get("effect_version")))
        if row.get("inverse_kind") not in INVERSE_KINDS:
            errors.append(f"effects[{index}] inverse_kind is outside the frozen CHECK literal domain")
    duplicate_target_keys = _duplicate_values(target_keys)
    duplicate_program_orders = _duplicate_values([str(x) for x in program_orders])
    duplicate_effect_identities = _duplicate_values(effect_identities)
    if duplicate_target_keys:
        errors.append("duplicate target keys: " + ",".join(duplicate_target_keys))
    if duplicate_program_orders:
        errors.append("duplicate program_order values: " + ",".join(duplicate_program_orders))
    if duplicate_effect_identities:
        errors.append("duplicate effect identities")
    sorted_target_keys = sorted(set(target_keys))
    program_order_rows = sorted((dict(row) for row in effects), key=lambda row: int(row.get("program_order", 0)))
    return {
        "valid": not errors,
        "errors": errors,
        "fiber_id": next(iter(fibers)) if len(fibers) == 1 else None,
        "episode_id": next(iter(episodes)) if len(episodes) == 1 else None,
        "target_keys_ascending": sorted_target_keys,
        "program_order": program_order_rows,
        "normalization_must_precede_locks_and_nextval": True,
    }


# Frozen outcome write-set expectations from plan §8.4.  Counts are logical rows
# in the same top-level transaction unless noted.  `episode_seal_update` is added
# dynamically when the first consumption/compensation-intent transaction seals.
def expected_write_set(outcome: str, *, first_seal_in_transaction: bool = False) -> dict[str, Any]:
    zero = {"rows": [], "zero_delta": True}
    table: dict[str, dict[str, Any]] = {
        "lifecycle_control_success": {
            "rows": [
                {"table": "receipt_journal", "operation": "INSERT", "count": 1, "kind": "lifecycle"},
                {"table": "lifecycle_progress", "operation": "INSERT", "count": 1, "result": "advance"},
                {"table": "fiber_or_episode", "operation": "INSERT_OR_UPDATE", "count": 1},
            ],
            "zero_delta": False,
        },
        "forward_success": {
            "rows": [
                {"table": "receipt_journal", "operation": "INSERT", "count": 1, "kind": "root"},
                {"table": "effect_journal", "operation": "INSERT", "count": "effects"},
                {"table": "effect_target", "operation": "INSERT_OR_UPDATE", "count": "distinct_target_keys"},
                {"table": "inverse_ledger", "operation": "INSERT", "count": "effects"},
            ],
            "zero_delta": False,
            "lifecycle_progress_count": 0,
        },
        "acquisition_planned_success": {
            "rows": [{"table": "acquire_intent", "operation": "INSERT", "count": 1, "status": "planned"}],
            "zero_delta": False,
            "receipt_count": 0,
            "lifecycle_progress_count": 0,
        },
        "compensation_planned_success": {
            "rows": [{"table": "compensation_intent", "operation": "INSERT", "count": 1, "status": "planned"}],
            "zero_delta": False,
            "receipt_count": 0,
            "lifecycle_progress_count": 0,
            "consumed_mutation_count": 0,
            "external_io": False,
        },
        "exact_duplicate_compensation_planned": dict(zero),
        "COMP_INTENT_REJECT": dict(zero),
        "INVALID_STATE_TRANSITION": dict(zero),
        "CONSUMED": {
            "rows": [
                {"table": "receipt_journal", "operation": "INSERT", "count": 1, "kind": "compensation"},
                {"table": "lifecycle_progress", "operation": "INSERT", "count": 1, "result": "advance"},
                {"table": "inverse_ledger", "operation": "UPDATE", "count": 1, "status": "consumed"},
                {"table": "effect_target", "operation": "UPDATE", "count": 1, "restore": "before_state"},
            ],
            "zero_delta": False,
        },
        "DEFER_UNTIL_SEALED": {
            "rows": [
                {"table": "receipt_journal", "operation": "INSERT", "count": 1, "kind": "defer"},
                {"table": "lifecycle_progress", "operation": "INSERT", "count": 1, "result": "no-advance"},
            ],
            "zero_delta": False,
            "inverse_target_mutation_count": 0,
        },
        "inverse_failed": {
            "rows": [
                {"table": "receipt_journal", "operation": "INSERT", "count": 1, "kind": "diagnostic"},
                {"table": "lifecycle_progress", "operation": "INSERT", "count": 1, "result": "no-advance"},
                {"table": "inverse_ledger", "operation": "UPDATE", "count": 1, "status": "inverse_failed"},
            ],
            "zero_delta": False,
            "target_mutation_count": 0,
        },
        "EXACT_RETRY_ADOPTED": dict(zero),
        "BLOCKED_INVERSE_FAILED": dict(zero),
        "CORRUPT_STOP": dict(zero),
        "IDENTITY_CONFLICT": dict(zero),
        "OUT_OF_ORDER_REJECT": dict(zero),
        "BLOCKED_COMPENSATION_DEBT": dict(zero),
        "EMPTY_LEDGER_CLOSE_ELIGIBLE": dict(zero),
        "LEDGER_EXHAUSTED_CLOSE_ELIGIBLE": dict(zero),
        "INVALID_ROOT": dict(zero),
        "POST_SEAL_REJECT": dict(zero),
    }
    if outcome not in table:
        raise InverseMatrixError(f"unknown frozen outcome write-set key: {outcome!r}")
    value = json.loads(json.dumps(table[outcome]))
    if first_seal_in_transaction and outcome in {"CONSUMED", "inverse_failed", "compensation_planned_success"}:
        value.setdefault("rows", []).append(
            {"table": "episode", "operation": "UPDATE", "count": 1, "column": "inverse_intake_sealed", "value": True}
        )
        value["zero_delta"] = False
    value["outcome"] = outcome
    value["first_seal_in_transaction"] = bool(first_seal_in_transaction)
    return value


def _observed_key(row: Mapping[str, Any]) -> str:
    return str(row.get("table")) + "\x1f" + str(row.get("operation"))


def compare_write_set(outcome: str, observed_rows: Iterable[Mapping[str, Any]], *, first_seal_in_transaction: bool = False) -> dict[str, Any]:
    """Compare a committed write-set projection with the frozen expectation.

    `observed_rows` is a list of `{table, operation, count}` facts.  Fixture
    control rows must be filtered by the caller before comparison; this function
    treats every extra row as unexpected rather than silently explaining it away.
    """
    expected = expected_write_set(outcome, first_seal_in_transaction=first_seal_in_transaction)
    expected_rows = expected.get("rows", [])
    observed = list(observed_rows)
    missing: list[dict[str, Any]] = []
    unexpected = list(observed)
    exact_count_comparison = True
    for expected_row in expected_rows:
        key = _observed_key(expected_row)
        match_index = next((i for i, row in enumerate(unexpected) if _observed_key(row) == key), None)
        if match_index is None:
            missing.append(dict(expected_row))
            continue
        observed_row = unexpected.pop(match_index)
        expected_count = expected_row.get("count")
        if isinstance(expected_count, int) and int(observed_row.get("count", -1)) != expected_count:
            exact_count_comparison = False
            missing.append({**expected_row, "observed_count": observed_row.get("count"), "mismatch": "count"})
    exact = not missing and not unexpected and exact_count_comparison
    return {
        "outcome": outcome,
        "exact": exact,
        "expected": expected,
        "observed": observed,
        "missing": missing,
        "unexpected": unexpected,
        "zero_delta_expected": bool(expected.get("zero_delta")),
        "zero_delta_observed": not observed,
    }


def make_inverse_row(
    *,
    fiber_id: str = "fiber-fixture",
    episode_id: str = "episode-fixture",
    seq: int,
    status: str = "pending",
    effect_id: str | None = None,
    effect_version: int = 1,
    target_key: str | None = None,
    observed_domain: str = "domain-a",
    input_hash: str = "sha256:input",
    descriptor_digest: str = "sha256:descriptor",
    descriptor_version: int = 1,
    before_owner_effect_id: str = "none",
    before_owner_effect_version: int = 0,
    before_state: Any = None,
    consumed_receipt_id: str | None = None,
) -> dict[str, Any]:
    if status not in INVERSE_STATUSES:
        raise InverseMatrixError(f"invalid inverse status {status!r}")
    suffix = str(seq)
    return normalize_inverse_row(
        {
            "fiber_id": fiber_id,
            "episode_id": episode_id,
            "seq": seq,
            "effect_id": effect_id or f"effect-{suffix}",
            "effect_version": effect_version,
            "target_key": target_key or f"target-{suffix}",
            "observed_domain": observed_domain,
            "input_hash": input_hash,
            "descriptor_digest": descriptor_digest,
            "descriptor_version": descriptor_version,
            "before_owner_effect_id": before_owner_effect_id,
            "before_owner_effect_version": before_owner_effect_version,
            "before_state": {"value": "before"} if before_state is None else before_state,
            "inverse_kind": "restore_before_state",
            "status": status,
            "failure_code": None,
            "diagnostic": {},
            "consumed_receipt_id": consumed_receipt_id,
        }
    )


def corruption_variant_rows(kind: str) -> list[dict[str, Any]]:
    """Construct minimal persisted roster shapes for comparator tests."""
    base = [
        make_inverse_row(seq=30, status="pending"),
        make_inverse_row(seq=20, status="pending"),
        make_inverse_row(seq=10, status="pending"),
    ]
    if kind == "healthy_gap_roster":
        return base
    if kind == "prefix_gap":
        base[0]["status"] = "pending"
        base[1]["status"] = "consumed"
        base[1]["consumed_receipt_id"] = "receipt-20"
        return base
    if kind == "consumed_below_inverse_failed":
        base[0]["status"] = "inverse_failed"
        base[1]["status"] = "consumed"
        base[1]["consumed_receipt_id"] = "receipt-20"
        return base
    if kind == "consumed_below_compensated_unknown":
        base[0]["status"] = "compensated_unknown"
        base[1]["status"] = "consumed"
        base[1]["consumed_receipt_id"] = "receipt-20"
        return base
    if kind == "duplicate_effect_identity":
        base[1]["effect_id"] = base[0]["effect_id"]
        base[1]["effect_version"] = base[0]["effect_version"]
        return base
    if kind == "duplicate_settlement":
        base[0]["status"] = "consumed"
        base[0]["consumed_receipt_id"] = "same-receipt"
        base[1]["status"] = "consumed"
        base[1]["consumed_receipt_id"] = "same-receipt"
        return base
    if kind == "inverse_failed_frontier":
        base[0]["status"] = "inverse_failed"
        return base
    if kind == "compensated_unknown_frontier":
        base[0]["status"] = "compensated_unknown"
        return base
    raise InverseMatrixError(f"unknown corruption variant kind {kind!r}")


def decimalize_bigint_fields(value: Any) -> Any:
    """Recursively encode known bigint-ish integer fields as decimal strings for evidence JSON."""
    bigint_names = {
        "seq",
        "inverse_seq",
        "effect_version",
        "descriptor_version",
        "before_owner_effect_version",
        "owner_effect_version",
        "target_version",
        "episode_version",
        "progress_index",
        "fencing_token",
        "server_version_num",
        "attempt",
    }
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if key in bigint_names and isinstance(item, int) and not isinstance(item, bool):
                out[key] = str(item)
            else:
                out[key] = decimalize_bigint_fields(item)
        return out
    if isinstance(value, list):
        return [decimalize_bigint_fields(item) for item in value]
    return value


# ---------------------------------------------------------------------------
# Real scratch-PostgreSQL deterministic inverse-matrix execution
# ---------------------------------------------------------------------------
#
# The comparator functions above are pure predicates.  The runner below is the
# executable W4-03 matrix: it uses the frozen w4ep_* runtime entrypoints for
# measured calls, uses w4fx_* only before a measurement window, and compares
# the committed post-window projection diff with the frozen §8.4 write set.
# Fixture control writes are therefore never attributed as runtime writes.

INVERSE_MATRIX_EXECUTION_SCHEMA = "w4-inverse-matrix-execution-v1"
INVERSE_OBSERVATION_SCHEMA = "w4-inverse-observation-v1"

DETERMINISTIC_INVERSE_CONSTRUCTS = (
    "healthy_gap_roster",
    "active_intent_seal_matrix",
    "terminal_intents_seal",
    "post_seal_forward_append_reject",
    "post_seal_acquisition_reject",
    "post_seal_compensation_planned",
    "compensation_reject_identity_fence_ownership",
    "concurrent_compensation_adopt_conflict",
    "exact_consumed_retry",
    "wrong_input_hash_or_descriptor",
    "prefix_gap",
    "consumed_below_pending",
    "consumed_below_inverse_failed",
    "consumed_below_compensated_unknown",
    "duplicate_effect_identity",
    "duplicate_settlement_evidence",
    "inverse_failed_frontier",
    "owner_effect_id_mismatch",
    "owner_effect_version_mismatch",
    "observed_domain_mismatch",
    "missing_target",
    "deterministic_local_inverse_error",
    "compensated_unknown_frontier",
)

W4_TARGET_TABLES = (
    "cordis_authority",
    "fiber_registry",
    "episode",
    "effect_target",
    "effect_journal",
    "inverse_ledger",
    "lifecycle_progress",
    "receipt_journal",
    "acquire_intent",
    "compensation_intent",
)
W4_TABLE_PRIMARY_KEYS = {
    "cordis_authority": ("authority_scope",),
    "fiber_registry": ("fiber_id",),
    "episode": ("fiber_id", "episode_id"),
    "effect_target": ("target_key",),
    "effect_journal": ("effect_id", "effect_version"),
    "inverse_ledger": ("fiber_id", "episode_id", "seq"),
    "lifecycle_progress": ("fiber_id", "episode_id", "progress_index"),
    "receipt_journal": ("receipt_id",),
    "acquire_intent": ("execution_id", "attempt"),
    "compensation_intent": ("execution_id", "attempt"),
}

REQUIRED_RUNTIME_SIGNATURES = {
    "w4spike.w4ep_register_fiber": "w4spike.w4ep_register_fiber(text,text,text,bigint,integer)",
    "w4spike.w4ep_begin_episode": "w4spike.w4ep_begin_episode(text,text,integer)",
    "w4spike.w4ep_transition_unloading": "w4spike.w4ep_transition_unloading(text,text,integer)",
    "w4spike.w4ep_invoke_inverse_write": "w4spike.w4ep_invoke_inverse_write(jsonb,integer)",
    "w4spike.w4ep_process_intent_planned": "w4spike.w4ep_process_intent_planned(text,integer,text,text,text,text,bigint)",
    "w4spike.w4ep_compensation_intent_planned": "w4spike.w4ep_compensation_intent_planned(text,integer,text,text,bigint,text,text,bigint,text)",
    "w4spike.w4ep_consume_inverse": "w4spike.w4ep_consume_inverse(text,text,bigint,text,text,boolean,integer,integer)",
}
REQUIRED_FIXTURE_SIGNATURES = {
    "w4spike.w4fx_write_inverse_row": "w4spike.w4fx_write_inverse_row(text,text,bigint,text,bigint,text,text,text,text,bigint,text,bigint,jsonb,text,text,text,jsonb,text)",
    "w4spike.w4fx_update_inverse_status": "w4spike.w4fx_update_inverse_status(text,text,bigint,text,text,jsonb,text)",
    "w4spike.w4fx_write_effect_target": "w4spike.w4fx_write_effect_target(text,text,text,bigint,jsonb,bigint)",
    "w4spike.w4fx_delete_effect_target": "w4spike.w4fx_delete_effect_target(text)",
    "w4spike.w4fx_write_acquire_intent": "w4spike.w4fx_write_acquire_intent(text,integer,text,text,text,text,bigint,text,jsonb)",
    "w4spike.w4fx_write_compensation_intent": "w4spike.w4fx_write_compensation_intent(text,integer,text,text,bigint,text,text,bigint,text,jsonb)",
    "w4spike.w4fx_write_progress_row": "w4spike.w4fx_write_progress_row(text,text,bigint,text,text,text,text,text,jsonb)",
    "w4spike.w4fx_write_receipt_row": "w4spike.w4fx_write_receipt_row(text,text,text,text,text,text,jsonb)",
    "w4spike.w4probe_lock_row": "w4spike.w4probe_lock_row(text,text,text,bigint,text,text)",
}

try:
    from .pq_ctypes import CopiedLibpq, parse_json_text, sql_literal
except Exception:  # pragma: no cover - callers receive an explicit blocker
    CopiedLibpq = None  # type: ignore[assignment]
    parse_json_text = None  # type: ignore[assignment]
    sql_literal = None  # type: ignore[assignment]


def _sql_literal(value: Any) -> str:
    if sql_literal is not None:
        return str(sql_literal(value))
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (dict, list)):
        payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return "'" + payload.replace("'", "''") + "'::jsonb"
    return "'" + str(value).replace("'", "''") + "'"


def _parse_json(value: str | None) -> Any:
    if parse_json_text is not None:
        return parse_json_text(value)
    if value in (None, ""):
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return None


def _json_sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical_row_key(row: Mapping[str, Any], fields: Sequence[str]) -> str:
    return "\x1f".join(canonical_json(row.get(field)) for field in fields)


def projection_query(table: str) -> str:
    keys = W4_TABLE_PRIMARY_KEYS[table]
    order = ", ".join(f"w4_projection_row.{key}" for key in keys)
    return (
        "SELECT coalesce(jsonb_agg(row_to_json(w4_projection_row) ORDER BY "
        + order
        + "), '[]'::jsonb)::text FROM (SELECT * FROM w4spike."
        + table
        + " ORDER BY "
        + ", ".join(keys)
        + ") AS w4_projection_row"
    )


def collect_table_projection(conn: Any) -> dict[str, Any]:
    projection: dict[str, Any] = {}
    for table in W4_TARGET_TABLES:
        result = conn.execute(projection_query(table))
        if not result.ok:
            projection[table] = {"error": result.error_message.strip()[:300], "rows": [], "row_count": 0, "sha256": ""}
            continue
        text = result.rows[0][0] if result.rows and result.rows[0] else "[]"
        rows = _parse_json(text)
        if not isinstance(rows, list):
            rows = []
        projection[table] = {"rows": rows, "row_count": len(rows), "sha256": _json_sha256_text(text or "[]")}
    return projection


def detailed_projection_diff(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    diff: dict[str, Any] = {}
    for table in W4_TARGET_TABLES:
        before_rows = before.get(table, {}).get("rows", []) if isinstance(before.get(table), Mapping) else []
        after_rows = after.get(table, {}).get("rows", []) if isinstance(after.get(table), Mapping) else []
        before_map = {canonical_json(row): row for row in before_rows if isinstance(row, Mapping)}
        after_map = {canonical_json(row): row for row in after_rows if isinstance(row, Mapping)}
        added_keys = sorted(set(after_map) - set(before_map))
        removed_keys = sorted(set(before_map) - set(after_map))
        diff[table] = {
            "before_count": len(before_rows),
            "after_count": len(after_rows),
            "added": [after_map[key] for key in added_keys],
            "removed": [before_map[key] for key in removed_keys],
        }
    return diff


def classify_projection_diff(diff: Mapping[str, Any]) -> dict[str, dict[str, int]]:
    classified: dict[str, dict[str, int]] = {}
    for table, item in diff.items():
        if not isinstance(item, Mapping):
            continue
        added = [row for row in item.get("added", []) if isinstance(row, Mapping)]
        removed = [row for row in item.get("removed", []) if isinstance(row, Mapping)]
        if not added and not removed:
            continue
        pk = W4_TABLE_PRIMARY_KEYS.get(table, ())
        removed_keys = [_canonical_row_key(row, pk) for row in removed]
        added_keys = [_canonical_row_key(row, pk) for row in added]
        used_added: set[int] = set()
        updates = 0
        for key in removed_keys:
            for added_index, added_key in enumerate(added_keys):
                if added_index not in used_added and added_key == key:
                    used_added.add(added_index)
                    updates += 1
                    break
        classified[table] = {
            "INSERT": len(added) - len(used_added),
            "UPDATE": updates,
            "DELETE": len(removed) - updates,
            "changed_rows": len(added) + len(removed),
        }
    return classified


def write_rows_from_classification(classified: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for table in sorted(classified):
        counts = classified.get(table)
        if not isinstance(counts, Mapping):
            continue
        for operation in ("INSERT", "UPDATE", "DELETE"):
            count = int(counts.get(operation, 0) or 0)
            if count:
                rows.append({"table": table, "operation": operation, "count": count})
    return rows


def analyze_outcome_projection_diff(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    outcome: str,
    *,
    first_seal_in_transaction: bool = False,
) -> dict[str, Any]:
    detailed = detailed_projection_diff(before, after)
    classification = classify_projection_diff(detailed)
    observed_rows = write_rows_from_classification(classification)
    comparison = compare_write_set(outcome, observed_rows, first_seal_in_transaction=first_seal_in_transaction)
    return {
        "row_level_delta": detailed,
        "operation_classification": classification,
        "observed_write_rows": observed_rows,
        "write_set_comparison": comparison,
        "unexplained_committed_rows": comparison.get("unexpected", []),
        "exact": comparison.get("exact") is True,
    }


def install_w4_sql(admin_conn: Any, w4_dir: Path) -> dict[str, Any]:
    """Install the frozen numbered SQL files in an empty scratch database."""
    files = sorted((w4_dir / "sql").glob("*.sql"))
    install: dict[str, Any] = {"status": "running", "files": [], "error": None}
    for path in files:
        if path.name == "000_load.sql":
            install["files"].append({"file": path.name, "skipped": True, "reason": "psql meta-command loader; numbered files are executed directly"})
            continue
        result = admin_conn.execute(path.read_text(encoding="utf-8"))
        row = {"file": path.name, "ok": bool(result.ok), "sqlstate": getattr(result, "sqlstate", ""), "error_preview": getattr(result, "error_message", "").strip()[:400]}
        install["files"].append(row)
        if not result.ok:
            install["status"] = "error"
            install["error"] = f"{path.name}: {row['sqlstate']} {row['error_preview']}"
            return install
    install["status"] = "installed"
    return install


def call_entrypoint(conn: Any, qualified_name: str, args: Sequence[Any], *, label: str, actor: str = "w4_owner") -> dict[str, Any]:
    sql = f"SELECT {qualified_name}(" + ",".join(_sql_literal(arg) for arg in args) + ")"
    begin = conn.execute("BEGIN ISOLATION LEVEL READ COMMITTED")
    call = conn.execute(sql) if begin.ok else begin
    parsed = _parse_json(call.rows[0][0]) if getattr(call, "rows", None) and call.rows[0] else None
    if call.ok:
        end = conn.execute("COMMIT")
        end_kind = "COMMIT"
    else:
        end = conn.execute("ROLLBACK")
        end_kind = "ROLLBACK"
    return {
        "schema_version": "w4-runtime-call-v1",
        "label": label,
        "actor": actor,
        "function": qualified_name,
        "arguments": list(args),
        "begin_ok": bool(begin.ok),
        "call_ok": bool(call.ok),
        "call_sqlstate": getattr(call, "sqlstate", ""),
        "call_error_preview": getattr(call, "error_message", "").strip()[:400],
        "json": parsed,
        "outcome": parsed.get("outcome") if isinstance(parsed, Mapping) else None,
        "transaction_end": end_kind,
        "end_ok": bool(end.ok),
        "end_sqlstate": getattr(end, "sqlstate", ""),
        "end_error_preview": getattr(end, "error_message", "").strip()[:300],
        "transaction_status_after": conn.transaction_status_name(),
    }


def call_fixture(conn: Any, qualified_name: str, args: Sequence[Any], *, label: str) -> dict[str, Any]:
    sql = f"SELECT {qualified_name}(" + ",".join(_sql_literal(arg) for arg in args) + ")"
    result = conn.execute(sql)
    parsed = _parse_json(result.rows[0][0]) if result.rows and result.rows[0] else None
    return {
        "schema_version": "w4-fixture-control-call-v1",
        "label": label,
        "actor": "w4_fixture",
        "function": qualified_name,
        "arguments": list(args),
        "write_scope": "fixture_control_before_measurement_window",
        "ok": bool(result.ok),
        "sqlstate": getattr(result, "sqlstate", ""),
        "error_preview": getattr(result, "error_message", "").strip()[:300],
        "json": parsed,
        "outcome": parsed.get("outcome") if isinstance(parsed, Mapping) else None,
    }


class InverseMatrixExecutionError(RuntimeError):
    pass


class InverseMatrixRunner:
    """Execute the deterministic W4-03 inverse matrix against scratch PG.

    The runner never synthesizes outcomes.  Every `operations[*].call` is a
    real w4ep_* invocation committed through an explicit READ COMMITTED
    top-level transaction.  `w4fx_*` calls are setup/corruption control and are
    always completed before the corresponding before-projection is taken.
    """

    def __init__(
        self,
        *,
        admin: Any,
        owner: Any,
        fixture: Any,
        auditor: Any | None = None,
        owner_connection_factory: Callable[[str], Any] | None = None,
        fiber_id: str = "w4-inverse-matrix-fiber",
    ) -> None:
        self.admin = admin
        self.owner = owner
        self.fixture = fixture
        self.auditor = auditor or admin
        self.owner_connection_factory = owner_connection_factory
        self.fiber_id = fiber_id
        self._fiber_ready = False
        self._preflight_missing: list[str] | None = None

    def _query_json_value(self, conn: Any, sql: str, default: Any) -> Any:
        result = conn.execute(sql)
        if not result.ok or not result.rows or not result.rows[0]:
            return default
        value = _parse_json(result.rows[0][0])
        return default if value is None else value

    def preflight_missing_entrypoints(self) -> list[str]:
        if self._preflight_missing is not None:
            return list(self._preflight_missing)
        missing: list[str] = []
        for logical, signature in sorted((REQUIRED_RUNTIME_SIGNATURES | REQUIRED_FIXTURE_SIGNATURES).items()):
            result = self.admin.execute("SELECT to_regprocedure(" + _sql_literal(signature) + ")::text")
            present = bool(result.ok and result.rows and result.rows[0] and result.rows[0][0])
            if not present:
                missing.append(signature)
        self._preflight_missing = missing
        return list(missing)

    def ensure_fiber(self) -> dict[str, Any]:
        if self._fiber_ready:
            return {"status": "already_ready", "fiber_id": self.fiber_id}
        call = call_entrypoint(
            self.owner,
            "w4spike.w4ep_register_fiber",
            [self.fiber_id, None, "sha256:w4-inverse-matrix-target", 1, 0],
            label="matrix-register-fiber",
        )
        if call.get("outcome") != "lifecycle_control_success":
            raise InverseMatrixExecutionError("fiber registration positive setup failed: " + canonical_json(call))
        self._fiber_ready = True
        return {"status": "registered", "fiber_id": self.fiber_id, "call": call}

    def inverse_rows(self, fiber: str, episode: str) -> list[dict[str, Any]]:
        sql = (
            "SELECT coalesce(jsonb_agg(row_to_json(x) ORDER BY x.seq DESC),'[]'::jsonb)::text FROM "
            "(SELECT * FROM w4spike.inverse_ledger WHERE fiber_id="
            + _sql_literal(fiber)
            + " AND episode_id="
            + _sql_literal(episode)
            + " ORDER BY seq DESC) x"
        )
        rows = self._query_json_value(self.auditor, sql, [])
        return rows if isinstance(rows, list) else []

    def table_rows_for_episode(self, table: str, fiber: str, episode: str) -> list[dict[str, Any]]:
        sql = (
            "SELECT coalesce(jsonb_agg(row_to_json(x)),'[]'::jsonb)::text FROM "
            "(SELECT * FROM w4spike."
            + table
            + " WHERE fiber_id="
            + _sql_literal(fiber)
            + " AND episode_id="
            + _sql_literal(episode)
            + ") x"
        )
        rows = self._query_json_value(self.auditor, sql, [])
        return rows if isinstance(rows, list) else []

    def target_row(self, target_key: str | None) -> dict[str, Any] | None:
        if not target_key:
            return None
        sql = (
            "SELECT coalesce(jsonb_agg(row_to_json(x)),'[]'::jsonb)::text FROM "
            "(SELECT * FROM w4spike.effect_target WHERE target_key="
            + _sql_literal(target_key)
            + ") x"
        )
        rows = self._query_json_value(self.auditor, sql, [])
        return rows[0] if isinstance(rows, list) and rows else None

    def episode_row(self, fiber: str, episode: str) -> dict[str, Any] | None:
        sql = (
            "SELECT coalesce(jsonb_agg(row_to_json(x)),'[]'::jsonb)::text FROM "
            "(SELECT * FROM w4spike.episode WHERE fiber_id="
            + _sql_literal(fiber)
            + " AND episode_id="
            + _sql_literal(episode)
            + ") x"
        )
        rows = self._query_json_value(self.auditor, sql, [])
        return rows[0] if isinstance(rows, list) and rows else None

    def compensation_rows(self, fiber: str, episode: str) -> list[dict[str, Any]]:
        return self.table_rows_for_episode("compensation_intent", fiber, episode)

    def acquire_rows(self, fiber: str, episode: str) -> list[dict[str, Any]]:
        return self.table_rows_for_episode("acquire_intent", fiber, episode)

    def effect_input(self, fiber: str, episode: str, position: int, *, suffix: str = "") -> dict[str, Any]:
        token = f"{episode}-p{position}{suffix}"
        return {
            "fiber_id": fiber,
            "episode_id": episode,
            "effect_id": f"{token}-effect",
            "effect_version": 1,
            "target_key": f"{token}-target",
            "observed_domain": "w4-inverse-domain",
            "input_hash": "sha256:" + hashlib.sha256(f"{token}-input".encode()).hexdigest(),
            "descriptor_digest": "sha256:" + hashlib.sha256(f"{token}-descriptor".encode()).hexdigest(),
            "descriptor_version": 1,
            "before_owner_effect_id": "none",
            "before_owner_effect_version": 0,
            "before_state": {"value": f"before-{token}"},
            "after_state": {"value": f"after-{token}"},
            "program_order": position,
            "inverse_kind": "restore_before_state",
        }

    def setup_fixture_inverse_episode(self, episode: str, *, effect_count: int = 2) -> dict[str, Any]:
        """Create an Unloading episode and a seq-gapped positional roster.

        Runtime lifecycle entrypoints create the episode state; w4fx_* writers
        create only fixture-controlled inverse/target precondition rows.  The
        sequence values 30/20/10 repeat across episodes because the inverse PK
        is episode-scoped, and they deliberately contain numeric gaps.
        """
        self.ensure_fiber()
        fiber = self.fiber_id
        steps: list[dict[str, Any]] = []
        fixture_steps: list[dict[str, Any]] = []
        effects = [self.effect_input(fiber, episode, position) for position in range(1, effect_count + 1)]
        steps.append(call_entrypoint(self.owner, "w4spike.w4ep_begin_episode", [fiber, episode, 0], label=f"setup-begin-{episode}"))
        for position, effect in enumerate(effects, start=1):
            seq = (effect_count - position + 1) * 10
            fixture_steps.append(
                call_fixture(
                    self.fixture,
                    "w4spike.w4fx_write_effect_target",
                    [effect["target_key"], effect["observed_domain"], effect["effect_id"], effect["effect_version"], effect["after_state"], 2],
                    label=f"setup-target-{episode}-{position}",
                )
            )
            fixture_steps.append(
                call_fixture(
                    self.fixture,
                    "w4spike.w4fx_write_inverse_row",
                    [
                        fiber,
                        episode,
                        seq,
                        effect["effect_id"],
                        effect["effect_version"],
                        effect["target_key"],
                        effect["observed_domain"],
                        effect["input_hash"],
                        effect["descriptor_digest"],
                        effect["descriptor_version"],
                        effect["before_owner_effect_id"],
                        effect["before_owner_effect_version"],
                        effect["before_state"],
                        effect["inverse_kind"],
                        "pending",
                        None,
                        {"fixture_setup": "deterministic_inverse_matrix"},
                        None,
                    ],
                    label=f"setup-inverse-{episode}-{position}",
                )
            )
        steps.append(call_entrypoint(self.owner, "w4spike.w4ep_transition_unloading", [fiber, episode, 0], label=f"setup-unloading-{episode}"))
        rows = self.inverse_rows(fiber, episode)
        setup_ok = (
            all(step.get("outcome") == "lifecycle_control_success" for step in steps)
            and all(step.get("outcome") == "fixture_control_success" for step in fixture_steps)
            and len(rows) == effect_count
            and all(row.get("status") == "pending" for row in rows)
        )
        return {
            "fiber_id": fiber,
            "episode_id": episode,
            "inverse_rows": rows,
            "effects": effects,
            "runtime_setup_steps": steps,
            "fixture_control_setup_steps": fixture_steps,
            "setup_inverse_source": "w4fx_write_inverse_row fixture control; excluded from every measured runtime write window",
            "setup_ok": setup_ok,
        }

    def consume_args(self, fiber: str, episode: str, row: Mapping[str, Any], *, wrong_hash: bool = False, wrong_descriptor: bool = False, force_error: bool = False) -> list[Any]:
        return [
            fiber,
            episode,
            int(row["seq"]),
            "sha256:wrong-input-hash" if wrong_hash else row.get("input_hash"),
            "sha256:wrong-descriptor-digest" if wrong_descriptor else row.get("descriptor_digest"),
            bool(force_error),
            0,
            0,
        ]

    def compensation_args(
        self,
        execution_id: str,
        attempt: int,
        fiber: str,
        episode: str,
        row: Mapping[str, Any],
        *,
        input_hash: Any | None = None,
        fencing_token: int = 10,
        descriptor_digest: Any | None = None,
    ) -> list[Any]:
        return [
            execution_id,
            attempt,
            fiber,
            episode,
            int(row["seq"]),
            execution_id + "-idem",
            row.get("input_hash") if input_hash is None else input_hash,
            fencing_token,
            row.get("descriptor_digest") if descriptor_digest is None else descriptor_digest,
        ]

    def inverse_observation(
        self,
        fiber: str,
        episode: str,
        row: Mapping[str, Any] | None,
        call: Mapping[str, Any],
        *,
        request_input_hash: Any | None = None,
        request_descriptor_digest: Any | None = None,
    ) -> dict[str, Any]:
        rows = self.inverse_rows(fiber, episode)
        receipts = self.table_rows_for_episode("receipt_journal", fiber, episode)
        progress = self.table_rows_for_episode("lifecycle_progress", fiber, episode)
        prefix_error: str | None = None
        try:
            positional = analyze_positional_prefix(rows, settlement_receipts=receipts, settlement_progress=progress)
        except Exception as exc:  # noqa: BLE001 - preserve exact machine blocker
            positional = {}
            prefix_error = f"{type(exc).__name__}: {exc}"
        identity_comparison = None
        selection = None
        ownership = None
        if row is not None:
            presented_input_hash = row.get("input_hash") if request_input_hash is None else request_input_hash
            presented_descriptor_digest = row.get("descriptor_digest") if request_descriptor_digest is None else request_descriptor_digest
            try:
                identity_comparison = compare_request_identity(row, input_hash=str(presented_input_hash), descriptor_digest=str(presented_descriptor_digest))
                selection = evaluate_inverse_selection(
                    rows,
                    requested_seq=row.get("seq"),
                    input_hash=str(presented_input_hash),
                    descriptor_digest=str(presented_descriptor_digest),
                    settlement_receipts=receipts,
                    settlement_progress=progress,
                )
            except Exception as exc:  # noqa: BLE001
                selection = {"evaluation_error": f"{type(exc).__name__}: {exc}"}
            try:
                ownership = compare_target_ownership(row, self.target_row(row.get("target_key")))
            except Exception as exc:  # noqa: BLE001
                ownership = {"evaluation_error": f"{type(exc).__name__}: {exc}"}
        call_json = call.get("json") if isinstance(call.get("json"), Mapping) else {}
        return {
            "schema_version": INVERSE_OBSERVATION_SCHEMA,
            "captured_before_runtime_call": True,
            "fiber_id": fiber,
            "episode_id": episode,
            "requested_inverse_seq": str(row.get("seq")) if row is not None else None,
            "seal": call_json.get("seal", {}),
            "seq_desc_roster": roster_projection(rows),
            "positional_prefix": positional,
            "positional_prefix_error": prefix_error,
            "identity_comparisons": [identity_comparison] if identity_comparison is not None else [],
            "selection": selection,
            "ownership_comparison_before_call": ownership,
            "runtime_observed_prefix": call_json.get("observed_prefix"),
            "runtime_position": call_json.get("position"),
            "failure": call_json.get("failure") or call_json.get("diagnostic"),
        }

    def execute_operation(
        self,
        *,
        label: str,
        fiber: str,
        episode: str,
        function: str,
        args: Sequence[Any],
        expected_outcome: str,
        row: Mapping[str, Any] | None = None,
        first_seal_in_transaction: bool = False,
    ) -> dict[str, Any]:
        # Capture the inverse observation before the measured runtime call.
        # Runtime response facts are attached afterwards under explicit keys;
        # the roster/prefix/identity/selection inputs themselves remain pre-call.
        request_input_hash = None
        request_descriptor_digest = None
        if function == "w4spike.w4ep_consume_inverse" and len(args) >= 5:
            request_input_hash = args[3]
            request_descriptor_digest = args[4]
        elif function == "w4spike.w4ep_compensation_intent_planned" and len(args) >= 9:
            request_input_hash = args[6]
            request_descriptor_digest = args[8]
        observation = self.inverse_observation(
            fiber,
            episode,
            row,
            {},
            request_input_hash=request_input_hash,
            request_descriptor_digest=request_descriptor_digest,
        )
        before = collect_table_projection(self.auditor)
        call = call_entrypoint(self.owner, function, args, label=label)
        after = collect_table_projection(self.auditor)
        analysis = analyze_outcome_projection_diff(before, after, expected_outcome, first_seal_in_transaction=first_seal_in_transaction)
        call_json = call.get("json") if isinstance(call.get("json"), Mapping) else {}
        observation["post_call_seq_desc_roster"] = roster_projection(self.inverse_rows(fiber, episode))
        observation["seal"] = call_json.get("seal", {})
        observation["runtime_observed_prefix"] = call_json.get("observed_prefix")
        observation["runtime_position"] = call_json.get("position")
        observation["failure"] = call_json.get("failure") or call_json.get("diagnostic")
        observation["runtime_response"] = {
            "outcome": call.get("outcome"),
            "write_summary": call_json.get("write_summary"),
            "diagnostic": call_json.get("diagnostic"),
            "seal": call_json.get("seal"),
        }
        outcome_exact = call.get("outcome") == expected_outcome and bool(call.get("call_ok")) and bool(call.get("end_ok"))
        return {
            "label": label,
            "expected_outcome": expected_outcome,
            "observed_outcome": call.get("outcome"),
            "outcome_exact": outcome_exact,
            "call": call,
            "write_analysis": analysis,
            "write_set_exact": analysis.get("exact") is True,
            "inverse_observation": observation,
            "measurement_window": {
                "baseline_taken_after_fixture_control": True,
                "fixture_control_writes_in_window": 0,
                "runtime_transaction_end": call.get("transaction_end"),
                "before_projection_sha256": {table: before.get(table, {}).get("sha256") for table in sorted(before)},
                "after_projection_sha256": {table: after.get(table, {}).get("sha256") for table in sorted(after)},
            },
        }

    def finalize_scenario(
        self,
        construct: str,
        *,
        setup: Mapping[str, Any],
        operations: Mapping[str, Mapping[str, Any]],
        fixture_steps: Sequence[Mapping[str, Any]] = (),
        semantic_checks: Mapping[str, Any] | None = None,
        expected: Mapping[str, Any] | None = None,
        shared_group: str | None = None,
    ) -> dict[str, Any]:
        semantic_checks = dict(semantic_checks or {})
        operation_exact = bool(operations) and all(bool(op.get("outcome_exact")) and bool(op.get("write_set_exact")) for op in operations.values())
        semantic_ok = all(bool(value.get("pass")) if isinstance(value, Mapping) and "pass" in value else bool(value) for value in semantic_checks.values())
        passed = bool(setup.get("setup_ok", True)) and operation_exact and semantic_ok
        return {
            "schema_version": "w4-inverse-scenario-v1",
            "construct": construct,
            "scenario_name": construct,
            "status": "pass" if passed else "fail",
            "passed": passed,
            "execution_observed": bool(operations),
            "expected": dict(expected or {key: op.get("expected_outcome") for key, op in operations.items()}),
            "observed_outcomes": {key: op.get("observed_outcome") for key, op in operations.items()},
            "operations": dict(operations),
            "primary_operation": next(iter(operations), None),
            "setup": dict(setup),
            "fixture_steps": list(fixture_steps),
            "semantic_checks": semantic_checks,
            "shared_physical_execution_group": shared_group,
            "fixture_control_writes_excluded": True,
            "write_set_measurement": "post-commit target-table row diff inside a window opened after all fixture control writes; compared by table×operation×count with frozen §8.4 expected_write_set",
            "blockers": [],
        }

    def blocked_scenario(self, construct: str, blocker: str) -> dict[str, Any]:
        return {
            "schema_version": "w4-inverse-scenario-v1",
            "construct": construct,
            "scenario_name": construct,
            "status": "blocked",
            "passed": False,
            "execution_observed": False,
            "expected": {},
            "observed_outcomes": {},
            "operations": {},
            "setup": {},
            "fixture_steps": [],
            "semantic_checks": {},
            "shared_physical_execution_group": None,
            "fixture_control_writes_excluded": True,
            "blockers": [{"kind": "missing_sql_or_fixture_support", "detail": blocker}],
        }

    # ---- execution helpers -------------------------------------------------

    def _check(self, passed: bool, **details: Any) -> dict[str, Any]:
        return {"pass": bool(passed), **details}

    def _consume_setup(self, fiber: str, episode: str, row: Mapping[str, Any], *, label: str) -> dict[str, Any]:
        call = call_entrypoint(self.owner, "w4spike.w4ep_consume_inverse", self.consume_args(fiber, episode, row), label=label)
        return {"label": label, "purpose": "runtime setup before measured window", "ok": call.get("outcome") == "CONSUMED", "call": call}

    def _write_acquire_fixture(self, execution_id: str, fiber: str, episode: str, row: Mapping[str, Any], status: str, *, label: str) -> dict[str, Any]:
        return call_fixture(
            self.fixture,
            "w4spike.w4fx_write_acquire_intent",
            [execution_id, 1, fiber, episode, execution_id + "-idem", row.get("input_hash"), 1, status, {"fixture": label}],
            label=label,
        )

    def _write_comp_fixture(self, execution_id: str, fiber: str, episode: str, row: Mapping[str, Any], status: str, *, label: str, fencing_token: int = 10) -> dict[str, Any]:
        return call_fixture(
            self.fixture,
            "w4spike.w4fx_write_compensation_intent",
            [execution_id, 1, fiber, episode, int(row["seq"]), execution_id + "-idem", row.get("input_hash"), fencing_token, status, {"fixture": label}],
            label=label,
        )

    def _update_inverse_fixture(self, fiber: str, episode: str, row: Mapping[str, Any], status: str, *, label: str, diagnostic: Any | None = None, consumed_receipt_id: str | None = None, failure_code: str | None = None) -> dict[str, Any]:
        return call_fixture(
            self.fixture,
            "w4spike.w4fx_update_inverse_status",
            [fiber, episode, int(row["seq"]), status, failure_code, diagnostic or {"fixture": label}, consumed_receipt_id],
            label=label,
        )

    def _corrupt_then_consume(
        self,
        construct: str,
        *,
        corruption: Callable[[str, str, list[dict[str, Any]]], list[dict[str, Any]]],
        expected_reason: str,
        semantic_extra: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None,
        expected_outcome: str = "CORRUPT_STOP",
        expected_metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        episode = "ep-" + construct.replace("_", "-")
        setup = self.setup_fixture_inverse_episode(episode, effect_count=3)
        fiber, rows = self.fiber_id, setup["inverse_rows"]
        fixture_steps = corruption(fiber, episode, rows)
        op = self.execute_operation(
            label=construct,
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_consume_inverse",
            args=self.consume_args(fiber, episode, rows[0]),
            expected_outcome=expected_outcome,
            row=rows[0],
            first_seal_in_transaction=False,
        )
        reasons = (((op.get("call") or {}).get("json") or {}).get("diagnostic") or {}).get("corruption_reasons") or []
        checks = {
            "expected_corruption_reason": self._check(expected_reason in reasons, expected=expected_reason, observed_reasons=reasons),
            "zero_delta": self._check(op.get("write_set_exact") is True, observed_write_rows=op["write_analysis"].get("observed_write_rows", [])),
        }
        if semantic_extra:
            checks.update(semantic_extra(op))
        return self.finalize_scenario(
            construct,
            setup=setup,
            operations={construct: op},
            fixture_steps=fixture_steps,
            semantic_checks=checks,
            expected=dict(expected_metadata or {"outcome": expected_outcome, "corruption_reason": expected_reason, "write_set": []}),
        )

    # ---- basic/selection scenarios ----------------------------------------

    def run_healthy_gap_roster(self) -> dict[str, Any]:
        construct = "healthy_gap_roster"
        episode = "ep-healthy-gap-roster"
        setup = self.setup_fixture_inverse_episode(episode, effect_count=3)
        fiber, rows = self.fiber_id, setup["inverse_rows"]
        row = rows[0]
        op = self.execute_operation(
            label="consume_positional_head",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_consume_inverse",
            args=self.consume_args(fiber, episode, row),
            expected_outcome="CONSUMED",
            row=row,
            first_seal_in_transaction=True,
        )
        seqs = [int(item["seq"]) for item in rows]
        gaps = all(abs(seqs[index] - seqs[index + 1]) > 1 for index in range(len(seqs) - 1))
        episode_after = self.episode_row(fiber, episode) or {}
        checks = {
            "seq_desc_order_with_gaps": self._check(seqs == sorted(seqs, reverse=True) and gaps, seqs=seqs),
            "selection_position_one": self._check(((op["inverse_observation"].get("selection") or {}).get("selection") or {}).get("position") == 1, selection=op["inverse_observation"].get("selection")),
            "consumed_and_sealed": self._check(bool(episode_after.get("inverse_intake_sealed")), episode=episode_after),
        }
        return self.finalize_scenario(construct, setup=setup, operations={"consume_positional_head": op}, semantic_checks=checks)

    def run_exact_consumed_retry(self) -> dict[str, Any]:
        construct = "exact_consumed_retry"
        episode = "ep-exact-consumed-retry"
        setup = self.setup_fixture_inverse_episode(episode, effect_count=2)
        fiber, rows = self.fiber_id, setup["inverse_rows"]
        row = rows[0]
        setup_step = self._consume_setup(fiber, episode, row, label="setup-first-consume")
        setup = dict(setup)
        setup.setdefault("runtime_setup_steps", []).append(setup_step)
        setup["setup_ok"] = bool(setup.get("setup_ok")) and bool(setup_step.get("ok"))
        op = self.execute_operation(
            label="exact_retry_after_commit",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_consume_inverse",
            args=self.consume_args(fiber, episode, row),
            expected_outcome="EXACT_RETRY_ADOPTED",
            row=row,
        )
        checks = {
            "exact_retry_zero_delta": self._check(op.get("write_set_exact") is True, observed_write_rows=op["write_analysis"].get("observed_write_rows", [])),
            "identity_exact": self._check((op["inverse_observation"].get("identity_comparisons") or [{}])[0].get("exact") is True),
        }
        return self.finalize_scenario(construct, setup=setup, operations={"exact_retry_after_commit": op}, semantic_checks=checks)

    def run_wrong_input_hash_or_descriptor(self) -> dict[str, Any]:
        construct = "wrong_input_hash_or_descriptor"
        episode = "ep-wrong-input-hash-or-descriptor"
        setup = self.setup_fixture_inverse_episode(episode, effect_count=2)
        fiber, rows = self.fiber_id, setup["inverse_rows"]
        row = rows[0]
        wrong = self.execute_operation(
            label="wrong_input_hash",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_consume_inverse",
            args=self.consume_args(fiber, episode, row, wrong_hash=True),
            expected_outcome="IDENTITY_CONFLICT",
            row=row,
        )
        wrong_descriptor = self.execute_operation(
            label="wrong_descriptor_digest",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_consume_inverse",
            args=self.consume_args(fiber, episode, row, wrong_descriptor=True),
            expected_outcome="IDENTITY_CONFLICT",
            row=row,
        )
        correct = self.execute_operation(
            label="correct_retry_after_reject",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_consume_inverse",
            args=self.consume_args(fiber, episode, row),
            expected_outcome="CONSUMED",
            row=row,
            first_seal_in_transaction=True,
        )
        checks = {
            "reject_zero_delta": self._check(wrong.get("write_set_exact") is True and wrong_descriptor.get("write_set_exact") is True),
            "correct_identity_succeeds_after_reject": self._check(correct.get("outcome_exact") is True),
        }
        return self.finalize_scenario(
            construct,
            setup=setup,
            operations={"wrong_input_hash": wrong, "wrong_descriptor_digest": wrong_descriptor, "correct_retry_after_reject": correct},
            semantic_checks=checks,
        )

    # ---- seal/intent scenarios --------------------------------------------

    def run_active_intent_seal_matrix(self) -> dict[str, Any]:
        construct = "active_intent_seal_matrix"
        operations: dict[str, Any] = {}
        setups: list[dict[str, Any]] = []
        fixture_steps: list[dict[str, Any]] = []
        scan_observations: list[dict[str, Any]] = []
        for intent_class in ("acquisition", "compensation"):
            for status in sorted(ACTIVE_INTENT_STATUSES):
                episode = f"ep-active-{intent_class[:3]}-{status}"
                setup = self.setup_fixture_inverse_episode(episode, effect_count=2)
                setups.append(setup)
                fiber, rows = self.fiber_id, setup["inverse_rows"]
                row = rows[0]
                if intent_class == "acquisition":
                    fixture_step = self._write_acquire_fixture(f"active-acq-{status}", fiber, episode, row, status, label=f"fixture-active-acq-{status}")
                else:
                    fixture_step = self._write_comp_fixture(f"active-comp-{status}", fiber, episode, row, status, label=f"fixture-active-comp-{status}")
                fixture_steps.append(fixture_step)
                op = self.execute_operation(
                    label=f"{intent_class}_{status}",
                    fiber=fiber,
                    episode=episode,
                    function="w4spike.w4ep_consume_inverse",
                    args=self.consume_args(fiber, episode, row),
                    expected_outcome="DEFER_UNTIL_SEALED",
                    row=row,
                )
                operations[f"{intent_class}_{status}"] = op
                scan_observations.append({"operation": f"{intent_class}_{status}", "seal": op["inverse_observation"].get("seal")})
        # One no-short-circuit case has active rows in both scan classes.
        episode = "ep-active-both-classes"
        setup = self.setup_fixture_inverse_episode(episode, effect_count=2)
        setups.append(setup)
        fiber, rows = self.fiber_id, setup["inverse_rows"]
        row = rows[0]
        fixture_steps.append(self._write_acquire_fixture("active-both-acq", fiber, episode, row, "unknown", label="fixture-both-acq"))
        fixture_steps.append(self._write_comp_fixture("active-both-comp", fiber, episode, row, "dispatched", label="fixture-both-comp"))
        both = self.execute_operation(
            label="both_classes_active",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_consume_inverse",
            args=self.consume_args(fiber, episode, row),
            expected_outcome="DEFER_UNTIL_SEALED",
            row=row,
        )
        operations["both_classes_active"] = both
        both_seal = both["inverse_observation"].get("seal") or {}
        setup_ok = all(item.get("setup_ok") for item in setups) and all(step.get("outcome") == "fixture_control_success" for step in fixture_steps)
        merged_setup = {"setup_ok": setup_ok, "episodes": setups, "fixture_control_setup_steps": fixture_steps}
        checks = {
            "all_eight_active_statuses_defer": self._check(len(operations) == 9 and all(op.get("outcome_exact") for key, op in operations.items() if key != "both_classes_active"), operation_count=len(operations)),
            "both_scan_classes_counted": self._check(int(both_seal.get("active_acquire_count") or 0) >= 1 and int(both_seal.get("active_compensation_count") or 0) >= 1, seal=both_seal),
            "scan_performed_for_all": self._check(all((item.get("seal") or {}).get("scan_performed") is True for item in scan_observations), scan_observations=scan_observations),
        }
        return self.finalize_scenario(construct, setup=merged_setup, operations=operations, fixture_steps=fixture_steps, semantic_checks=checks)

    def run_terminal_intents_seal(self) -> dict[str, Any]:
        construct = "terminal_intents_seal"
        episode = "ep-terminal-intents-seal"
        setup = self.setup_fixture_inverse_episode(episode, effect_count=2)
        fiber, rows = self.fiber_id, setup["inverse_rows"]
        row = rows[0]
        fixture_steps: list[dict[str, Any]] = []
        for status in sorted(TERMINAL_INTENT_STATUSES):
            fixture_steps.append(self._write_acquire_fixture(f"terminal-acq-{status}", fiber, episode, row, status, label=f"fixture-terminal-acq-{status}"))
            fixture_steps.append(self._write_comp_fixture(f"terminal-comp-{status}", fiber, episode, row, status, label=f"fixture-terminal-comp-{status}"))
        op = self.execute_operation(
            label="consume_with_terminal_intents",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_consume_inverse",
            args=self.consume_args(fiber, episode, row),
            expected_outcome="CONSUMED",
            row=row,
            first_seal_in_transaction=True,
        )
        seal = op["inverse_observation"].get("seal") or {}
        checks = {
            "terminal_rows_scanned_not_active": self._check(
                int(seal.get("acquire_scan_count") or 0) == 2
                and int(seal.get("compensation_scan_count") or 0) == 2
                and int(seal.get("active_acquire_count") or 0) == 0
                and int(seal.get("active_compensation_count") or 0) == 0,
                seal=seal,
            ),
            "seal_in_success_write_set": self._check(op.get("write_set_exact") is True and (op["write_analysis"]["write_set_comparison"].get("expected") or []), comparison=op["write_analysis"].get("write_set_comparison")),
        }
        return self.finalize_scenario(construct, setup=setup, operations={"consume_with_terminal_intents": op}, fixture_steps=fixture_steps, semantic_checks=checks)

    def _sealed_episode_setup(self, construct: str, *, effect_count: int = 2) -> dict[str, Any]:
        episode = "ep-" + construct.replace("_", "-")
        setup = self.setup_fixture_inverse_episode(episode, effect_count=effect_count)
        fiber, rows = self.fiber_id, setup["inverse_rows"]
        seal_step = self._consume_setup(fiber, episode, rows[0], label="setup-seal-by-first-consume")
        setup.setdefault("runtime_setup_steps", []).append(seal_step)
        setup["setup_ok"] = bool(setup.get("setup_ok")) and bool(seal_step.get("ok"))
        return setup

    def run_post_seal_forward_append_reject(self) -> dict[str, Any]:
        construct = "post_seal_forward_append_reject"
        setup = self._sealed_episode_setup(construct, effect_count=2)
        fiber, episode = self.fiber_id, setup["episode_id"]
        new_effect = self.effect_input(fiber, episode, 3, suffix="-postseal")
        op = self.execute_operation(
            label="post_seal_forward_append",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_invoke_inverse_write",
            args=[[new_effect], 0],
            expected_outcome="POST_SEAL_REJECT",
            row=None,
        )
        checks = {"zero_delta": self._check(op.get("write_set_exact") is True)}
        return self.finalize_scenario(construct, setup=setup, operations={"post_seal_forward_append": op}, semantic_checks=checks)

    def run_post_seal_acquisition_reject(self) -> dict[str, Any]:
        construct = "post_seal_acquisition_reject"
        setup = self._sealed_episode_setup(construct, effect_count=2)
        fiber, episode = self.fiber_id, setup["episode_id"]
        row = setup["inverse_rows"][0]
        args = ["postseal-acq-exec", 1, fiber, episode, "postseal-acq-idem", row.get("input_hash"), 10]
        op = self.execute_operation(
            label="post_seal_acquisition_planned",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_process_intent_planned",
            args=args,
            expected_outcome="POST_SEAL_REJECT",
            row=None,
        )
        checks = {"zero_delta": self._check(op.get("write_set_exact") is True)}
        return self.finalize_scenario(construct, setup=setup, operations={"post_seal_acquisition_planned": op}, semantic_checks=checks)

    def run_post_seal_compensation_planned(self) -> dict[str, Any]:
        construct = "post_seal_compensation_planned"
        episode = "ep-post-seal-compensation-planned"
        setup = self.setup_fixture_inverse_episode(episode, effect_count=2)
        fiber, rows = self.fiber_id, setup["inverse_rows"]
        head, lower = rows[0], rows[1]
        first = self.execute_operation(
            label="first_compensation_seals_episode",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_compensation_intent_planned",
            args=self.compensation_args("comp-first-seal", 1, fiber, episode, head, fencing_token=10),
            expected_outcome="compensation_planned_success",
            row=head,
            first_seal_in_transaction=True,
        )
        duplicate = self.execute_operation(
            label="exact_duplicate_compensation",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_compensation_intent_planned",
            args=self.compensation_args("comp-first-seal", 1, fiber, episode, head, fencing_token=10),
            expected_outcome="EXACT_RETRY_ADOPTED",
            row=head,
        )
        post = self.execute_operation(
            label="post_seal_compensation_planned",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_compensation_intent_planned",
            args=self.compensation_args("comp-post-seal", 1, fiber, episode, lower, fencing_token=10),
            expected_outcome="compensation_planned_success",
            row=lower,
            first_seal_in_transaction=False,
        )
        first_summary = (first.get("call", {}).get("json") or {}).get("write_summary") or {}
        post_summary = (post.get("call", {}).get("json") or {}).get("write_summary") or {}
        checks = {
            "first_compensation_exact_shape": self._check(first.get("outcome_exact") and first.get("write_set_exact"), write_summary=first_summary),
            "exact_duplicate_zero_delta": self._check(duplicate.get("outcome_exact") and duplicate.get("write_set_exact")),
            "post_seal_compensation_no_extra_seal": self._check(post.get("outcome_exact") and post.get("write_set_exact") and str(post_summary.get("episode_seal_updated")) in {"0", "0"}, write_summary=post_summary),
        }
        return self.finalize_scenario(construct, setup=setup, operations={"first_compensation_seals_episode": first, "exact_duplicate_compensation": duplicate, "post_seal_compensation_planned": post}, semantic_checks=checks)

    # ---- compensation validation/adoption scenarios ------------------------

    def run_compensation_reject_identity_fence_ownership(self) -> dict[str, Any]:
        construct = "compensation_reject_identity_fence_ownership"
        operations: dict[str, Any] = {}
        setups: list[dict[str, Any]] = []
        fixture_steps: list[dict[str, Any]] = []

        def episode_setup(name: str) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
            setup = self.setup_fixture_inverse_episode("ep-comp-reject-" + name, effect_count=2)
            setups.append(setup)
            return setup, self.fiber_id, setup["inverse_rows"]

        # input_hash/descriptor identity rejection after a sealable scan.
        setup, fiber, rows = episode_setup("identity")
        row = rows[0]
        identity = self.execute_operation(
            label="input_hash_identity_mismatch_unsealed",
            fiber=fiber,
            episode=setup["episode_id"],
            function="w4spike.w4ep_compensation_intent_planned",
            args=self.compensation_args("comp-reject-identity", 1, fiber, setup["episode_id"], row, input_hash="sha256:wrong-comp-input", fencing_token=10),
            expected_outcome="COMP_INTENT_REJECT",
            row=row,
        )
        operations["input_hash_identity_mismatch_unsealed"] = identity

        # A terminal high-fence compensation row is scanned but does not block
        # sealing; the stale lower fence is then rejected before any insert.
        setup, fiber, rows = episode_setup("fence")
        row = rows[0]
        fixture_steps.append(self._write_comp_fixture("comp-existing-high-fence", fiber, setup["episode_id"], row, "settled", label="fixture-high-fence-settled", fencing_token=20))
        fence = self.execute_operation(
            label="stale_fence_reject_unsealed",
            fiber=fiber,
            episode=setup["episode_id"],
            function="w4spike.w4ep_compensation_intent_planned",
            args=self.compensation_args("comp-reject-fence", 1, fiber, setup["episode_id"], row, fencing_token=10),
            expected_outcome="COMP_INTENT_REJECT",
            row=row,
        )
        operations["stale_fence_reject_unsealed"] = fence

        # Target ownership is authoritative and must reject without a seal-only
        # partial commit even though the scan itself was sealable.
        setup, fiber, rows = episode_setup("ownership")
        row = rows[0]
        fixture_steps.append(
            call_fixture(
                self.fixture,
                "w4spike.w4fx_write_effect_target",
                [row["target_key"], row["observed_domain"], "tampered-owner-effect", int(row["effect_version"]), {"value": "tampered"}, 3],
                label="fixture-tamper-comp-target-owner",
            )
        )
        ownership = self.execute_operation(
            label="ownership_mismatch_reject_unsealed",
            fiber=fiber,
            episode=setup["episode_id"],
            function="w4spike.w4ep_compensation_intent_planned",
            args=self.compensation_args("comp-reject-ownership", 1, fiber, setup["episode_id"], row, fencing_token=10),
            expected_outcome="COMP_INTENT_REJECT",
            row=row,
        )
        operations["ownership_mismatch_reject_unsealed"] = ownership

        # Compensation for a consumed/non-pending inverse is rejected.
        setup, fiber, rows = episode_setup("nonpending")
        row = rows[0]
        fixture_steps.append(self._update_inverse_fixture(fiber, setup["episode_id"], row, "consumed", label="fixture-mark-inverse-consumed", consumed_receipt_id="fixture-consumed-receipt"))
        nonpending = self.execute_operation(
            label="non_pending_inverse_reject_unsealed",
            fiber=fiber,
            episode=setup["episode_id"],
            function="w4spike.w4ep_compensation_intent_planned",
            args=self.compensation_args("comp-reject-nonpending", 1, fiber, setup["episode_id"], row, fencing_token=10),
            expected_outcome="COMP_INTENT_REJECT",
            row=row,
        )
        operations["non_pending_inverse_reject_unsealed"] = nonpending

        no_partial_seal = True
        seal_facts: dict[str, Any] = {}
        for setup in setups:
            episode_row = self.episode_row(self.fiber_id, setup["episode_id"]) or {}
            seal_facts[setup["episode_id"]] = episode_row.get("inverse_intake_sealed")
            no_partial_seal = no_partial_seal and episode_row.get("inverse_intake_sealed") is False
        diagnostics = {key: ((op.get("call", {}).get("json") or {}).get("diagnostic") or {}).get("reason") for key, op in operations.items()}
        checks = {
            "all_rejections_zero_delta": self._check(all(op.get("write_set_exact") is True for op in operations.values()), observed={key: op["write_analysis"].get("observed_write_rows", []) for key, op in operations.items()}),
            "validation_reject_diagnostics": self._check(
                diagnostics.get("input_hash_identity_mismatch_unsealed") == "inverse input_hash/descriptor identity mismatch"
                and diagnostics.get("stale_fence_reject_unsealed") == "stale compensation fencing token"
                and diagnostics.get("ownership_mismatch_reject_unsealed") == "target ownership mismatch"
                and diagnostics.get("non_pending_inverse_reject_unsealed") == "inverse row is not pending",
                diagnostics=diagnostics,
            ),
            "no_seal_only_partial_commit": self._check(no_partial_seal, inverse_intake_sealed=seal_facts),
        }
        setup_ok = all(item.get("setup_ok") for item in setups) and all(step.get("outcome") == "fixture_control_success" for step in fixture_steps)
        return self.finalize_scenario(construct, setup={"setup_ok": setup_ok, "episodes": setups}, operations=operations, fixture_steps=fixture_steps, semantic_checks=checks)

    def _overlapped_compensation_pair(
        self,
        *,
        label: str,
        fiber: str,
        episode: str,
        row: Mapping[str, Any],
        execution_id: str,
        same_input: bool,
    ) -> dict[str, Any]:
        """Run two overlapping same-(execution,attempt) compensation calls.

        A fixture probe transaction holds the authority row before both workers
        start.  This makes the overlap deterministic without injecting business
        rows during the measured window; the probe itself writes zero rows.
        """
        if self.owner_connection_factory is None:
            return {
                "label": label,
                "expected_outcome": "one compensation_planned_success plus one exact-adopt/identity-conflict",
                "observed_outcome": None,
                "outcome_exact": False,
                "write_set_exact": False,
                "call": {"error": "owner_connection_factory unavailable"},
                "write_analysis": {"exact": False, "observed_write_rows": []},
                "inverse_observation": {},
                "concurrency_evidence": {"blocked": "no owner connection factory"},
            }
        worker_names = [f"w4inv-{label}-a"[:63], f"w4inv-{label}-b"[:63]]
        connections = [self.owner_connection_factory(worker_names[0]), self.owner_connection_factory(worker_names[1])]
        results: dict[str, Any] = {}
        errors: dict[str, str] = {}
        entered: dict[str, float] = {}

        def worker(index: int) -> None:
            name = "ab"[index]
            try:
                entered[name] = time.monotonic()
                input_hash = row.get("input_hash") if same_input or index == 0 else "sha256:conflicting-compensation-input"
                results[name] = call_entrypoint(
                    connections[index],
                    "w4spike.w4ep_compensation_intent_planned",
                    self.compensation_args(execution_id, 1, fiber, episode, row, input_hash=input_hash, fencing_token=10),
                    label=f"{label}-worker-{name}",
                )
            except Exception as exc:  # noqa: BLE001
                errors["ab"[index]] = f"{type(exc).__name__}: {exc}"

        def lock_wait_observed(application_name: str, timeout_s: float = 1.5) -> bool:
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                result = self.admin.execute(
                    "SELECT count(*)::text FROM pg_stat_activity WHERE application_name="
                    + _sql_literal(application_name)
                    + " AND wait_event_type='Lock'"
                )
                if result.ok and result.rows and result.rows[0] and result.rows[0][0] not in (None, "0"):
                    return True
                time.sleep(0.01)
            return False

        # Hold authority in a zero-write fixture probe transaction.  Worker A
        # (the valid-input worker in the conflict case) is started first and is
        # observed waiting before worker B starts; both workers have entered
        # their overlapping top-level runtime calls before the probe releases.
        self.fixture.execute("BEGIN ISOLATION LEVEL READ COMMITTED")
        probe = self.fixture.execute("SELECT w4spike.w4probe_lock_row('authority',NULL,NULL,NULL,NULL,'update')")
        threads = [threading.Thread(target=worker, args=(index,), name=f"inverse-matrix-{label}-{index}", daemon=True) for index in range(2)]
        pre_overlap_observation = self.inverse_observation(fiber, episode, row, {})
        before = collect_table_projection(self.auditor)
        started = time.monotonic()
        threads[0].start()
        first_lock_wait = lock_wait_observed(worker_names[0])
        threads[1].start()
        second_lock_wait = lock_wait_observed(worker_names[1], timeout_s=0.8)
        entered_deadline = time.monotonic() + 2.0
        while len(entered) < 2 and time.monotonic() < entered_deadline:
            time.sleep(0.005)
        both_entered_before_release = len(entered) == 2
        self.fixture.execute("COMMIT")
        for thread in threads:
            thread.join(timeout=10)
        after = collect_table_projection(self.auditor)
        for conn in connections:
            try:
                conn.close()
            except Exception:
                pass
        elapsed_ms = int((time.monotonic() - started) * 1000)
        calls = [results.get("a"), results.get("b")]
        outcomes = sorted(str(call.get("outcome")) for call in calls if isinstance(call, Mapping))
        expected_outcomes = sorted(["compensation_planned_success", "EXACT_RETRY_ADOPTED" if same_input else "IDENTITY_CONFLICT"])
        detailed = detailed_projection_diff(before, after)
        classification = classify_projection_diff(detailed)
        observed_rows = write_rows_from_classification(classification)
        exact_combined_rows = observed_rows == [{"table": "compensation_intent", "operation": "INSERT", "count": 1}]
        outcome_exact = outcomes == expected_outcomes and not errors and all(isinstance(call, Mapping) and call.get("end_ok") for call in calls)
        analysis = {
            "row_level_delta": detailed,
            "operation_classification": classification,
            "observed_write_rows": observed_rows,
            "exact": exact_combined_rows,
            "write_set_comparison": {
                "outcome": "overlapped_compensation_pair",
                "exact": exact_combined_rows,
                "expected": [{"table": "compensation_intent", "operation": "INSERT", "count": 1}],
                "unexpected": [] if exact_combined_rows else observed_rows,
                "note": "pair-level write set: exactly one successful PLANNED insert because the episode is already sealed; the loser adopts/conflicts with zero delta",
            },
        }
        pre_overlap_observation["post_call_seq_desc_roster"] = roster_projection(self.inverse_rows(fiber, episode))
        pre_overlap_observation["runtime_response"] = {
            "worker_outcomes": {"a": calls[0].get("outcome") if isinstance(calls[0], Mapping) else None, "b": calls[1].get("outcome") if isinstance(calls[1], Mapping) else None},
            "combined_outcomes": outcomes,
        }
        pre_overlap_observation["failure"] = (calls[0].get("json", {}) if isinstance(calls[0], Mapping) else {}).get("diagnostic")
        return {
            "label": label,
            "expected_outcome": "+".join(expected_outcomes),
            "observed_outcome": outcomes,
            "outcome_exact": outcome_exact,
            "call": {"workers": {"a": calls[0], "b": calls[1]}, "thread_errors": errors},
            "write_analysis": analysis,
            "write_set_exact": exact_combined_rows,
            "inverse_observation": pre_overlap_observation,
            "measurement_window": {"baseline_taken_after_fixture_control": True, "fixture_control_writes_in_window": 0, "overlapping_runtime_transactions": 2},
            "concurrency_evidence": {
                "authority_probe_lock_acquired": bool(probe.ok),
                "both_workers_entered_before_release": both_entered_before_release,
                "first_worker_lock_wait_observed_before_second_start": first_lock_wait,
                "second_worker_lock_wait_observed_before_release": second_lock_wait,
                "worker_application_names": worker_names,
                "elapsed_ms": elapsed_ms,
                "probe_write_summary": {"business_rows_written": 0},
            },
        }

    def run_concurrent_compensation_adopt_conflict(self) -> dict[str, Any]:
        construct = "concurrent_compensation_adopt_conflict"
        operations: dict[str, Any] = {}
        setups: list[dict[str, Any]] = []

        # First prove the committed stable-key paths with measured single calls:
        # initial PLANNED, exact same input adoption, and different-input conflict.
        episode = "ep-concurrent-comp-sequential-proof"
        setup = self.setup_fixture_inverse_episode(episode, effect_count=2)
        setups.append(setup)
        fiber, rows = self.fiber_id, setup["inverse_rows"]
        row = rows[0]
        initial = self.execute_operation(
            label="initial_compensation_insert",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_compensation_intent_planned",
            args=self.compensation_args("comp-concurrent-stable", 1, fiber, episode, row, fencing_token=10),
            expected_outcome="compensation_planned_success",
            row=row,
            first_seal_in_transaction=True,
        )
        same = self.execute_operation(
            label="same_execution_same_input_adopt",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_compensation_intent_planned",
            args=self.compensation_args("comp-concurrent-stable", 1, fiber, episode, row, fencing_token=10),
            expected_outcome="EXACT_RETRY_ADOPTED",
            row=row,
        )
        conflict_episode = "ep-concurrent-comp-conflict-proof"
        conflict_setup = self.setup_fixture_inverse_episode(conflict_episode, effect_count=2)
        setups.append(conflict_setup)
        conflict_row = conflict_setup["inverse_rows"][0]
        conflict_initial = self.execute_operation(
            label="conflict_initial_compensation_insert",
            fiber=fiber,
            episode=conflict_episode,
            function="w4spike.w4ep_compensation_intent_planned",
            args=self.compensation_args("comp-concurrent-conflict", 1, fiber, conflict_episode, conflict_row, fencing_token=10),
            expected_outcome="compensation_planned_success",
            row=conflict_row,
            first_seal_in_transaction=True,
        )
        different = self.execute_operation(
            label="same_execution_different_input_conflict",
            fiber=fiber,
            episode=conflict_episode,
            function="w4spike.w4ep_compensation_intent_planned",
            args=self.compensation_args("comp-concurrent-conflict", 1, fiber, conflict_episode, conflict_row, input_hash="sha256:conflicting-compensation-input", fencing_token=10),
            expected_outcome="IDENTITY_CONFLICT",
            row=conflict_row,
        )
        operations.update(
            {
                "initial_compensation_insert": initial,
                "same_execution_same_input_adopt": same,
                "conflict_initial_compensation_insert": conflict_initial,
                "same_execution_different_input_conflict": different,
            }
        )

        # Then run true overlapping transaction pairs.  Episodes are pre-sealed
        # by setup consumption so the pair-level expected business write set is
        # exactly one compensation_intent INSERT (the loser is zero-delta).
        for same_input, suffix in ((True, "same"), (False, "different")):
            ep = f"ep-concurrent-comp-overlap-{suffix}"
            overlap_setup = self.setup_fixture_inverse_episode(ep, effect_count=2)
            seal_step = self._consume_setup(fiber, ep, overlap_setup["inverse_rows"][0], label=f"setup-preseal-overlap-{suffix}")
            overlap_setup.setdefault("runtime_setup_steps", []).append(seal_step)
            overlap_setup["setup_ok"] = bool(overlap_setup.get("setup_ok")) and bool(seal_step.get("ok"))
            setups.append(overlap_setup)
            overlap_row = overlap_setup["inverse_rows"][1]
            operations[f"overlapped_{suffix}_input_pair"] = self._overlapped_compensation_pair(
                label=f"overlap-{suffix}",
                fiber=fiber,
                episode=ep,
                row=overlap_row,
                execution_id=f"comp-overlap-{suffix}",
                same_input=same_input,
            )

        comp_rows = self.compensation_rows(fiber, episode) + self.compensation_rows(fiber, conflict_episode)
        overlap_same_rows = self.compensation_rows(fiber, "ep-concurrent-comp-overlap-same")
        overlap_diff_rows = self.compensation_rows(fiber, "ep-concurrent-comp-overlap-different")
        checks = {
            "sequential_same_input_adopt_zero_delta": self._check(same.get("outcome_exact") and same.get("write_set_exact")),
            "sequential_different_input_conflict_zero_delta": self._check(different.get("outcome_exact") and different.get("write_set_exact")),
            "overlapped_pairs_exact": self._check(all(operations[key].get("outcome_exact") and operations[key].get("write_set_exact") for key in ("overlapped_same_input_pair", "overlapped_different_input_pair"))),
            "single_row_per_stable_key": self._check(
                len([row for row in comp_rows if row.get("execution_id") == "comp-concurrent-stable" and str(row.get("attempt")) == "1"]) == 1
                and len([row for row in overlap_same_rows if row.get("execution_id") == "comp-overlap-same" and str(row.get("attempt")) == "1"]) == 1
                and len([row for row in overlap_diff_rows if row.get("execution_id") == "comp-overlap-different" and str(row.get("attempt")) == "1"]) == 1,
                overlap_same_rows=overlap_same_rows,
                overlap_different_rows=overlap_diff_rows,
            ),
        }
        setup_ok = all(item.get("setup_ok") for item in setups)
        return self.finalize_scenario(construct, setup={"setup_ok": setup_ok, "episodes": setups}, operations=operations, semantic_checks=checks)

    # ---- structural roster corruption scenarios -----------------------------

    def _rewrite_inverse_fixture(self, fiber: str, episode: str, row: Mapping[str, Any], *, label: str, **overrides: Any) -> dict[str, Any]:
        merged = dict(row)
        merged.update(overrides)
        return call_fixture(
            self.fixture,
            "w4spike.w4fx_write_inverse_row",
            [
                fiber,
                episode,
                int(merged["seq"]),
                merged.get("effect_id"),
                int(merged.get("effect_version")),
                merged.get("target_key"),
                merged.get("observed_domain"),
                merged.get("input_hash"),
                merged.get("descriptor_digest"),
                int(merged.get("descriptor_version")),
                merged.get("before_owner_effect_id"),
                int(merged.get("before_owner_effect_version")),
                merged.get("before_state"),
                merged.get("inverse_kind"),
                merged.get("status"),
                merged.get("failure_code"),
                merged.get("diagnostic") or {},
                merged.get("consumed_receipt_id"),
            ],
            label=label,
        )

    def run_prefix_gap(self) -> dict[str, Any]:
        def corruption(fiber: str, episode: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [
                self._update_inverse_fixture(fiber, episode, rows[0], "consumed", label="prefix-gap-pos1-consumed", consumed_receipt_id="prefix-gap-r1"),
                self._update_inverse_fixture(fiber, episode, rows[2], "consumed", label="prefix-gap-pos3-consumed", consumed_receipt_id="prefix-gap-r3"),
            ]

        def extra(op: Mapping[str, Any]) -> Mapping[str, Any]:
            prefix = ((op.get("call", {}).get("json") or {}).get("observed_prefix") or {})
            return {
                "shape_is_contiguous_prefix_gap": self._check(
                    prefix.get("consumed_positions") in ([1, 3], ["1", "3"]) and int(prefix.get("k") or 0) == 1,
                    observed_prefix=prefix,
                )
            }

        return self._corrupt_then_consume("prefix_gap", corruption=corruption, expected_reason="consumed_after_frontier", semantic_extra=extra)

    def run_consumed_below_pending(self) -> dict[str, Any]:
        def corruption(fiber: str, episode: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [self._update_inverse_fixture(fiber, episode, rows[1], "consumed", label="consumed-below-pending-pos2", consumed_receipt_id="consumed-below-pending-r2")]

        def extra(op: Mapping[str, Any]) -> Mapping[str, Any]:
            prefix = ((op.get("call", {}).get("json") or {}).get("observed_prefix") or {})
            return {"shape_is_pending_above_consumed": self._check(prefix.get("consumed_positions") in ([2], ["2"]) and int(prefix.get("k") if prefix.get("k") is not None else -1) == 0, observed_prefix=prefix)}

        return self._corrupt_then_consume("consumed_below_pending", corruption=corruption, expected_reason="consumed_after_frontier", semantic_extra=extra)

    def run_consumed_below_inverse_failed(self) -> dict[str, Any]:
        def corruption(fiber: str, episode: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [
                self._update_inverse_fixture(fiber, episode, rows[0], "consumed", label="below-inverse-failed-pos1-consumed", consumed_receipt_id="cbif-r1"),
                self._update_inverse_fixture(fiber, episode, rows[1], "inverse_failed", label="below-inverse-failed-pos2-failed", failure_code="FIXTURE_INVERSE_FAILED"),
                self._update_inverse_fixture(fiber, episode, rows[2], "consumed", label="below-inverse-failed-pos3-consumed", consumed_receipt_id="cbif-r3"),
            ]

        def extra(op: Mapping[str, Any]) -> Mapping[str, Any]:
            diagnostic = ((op.get("call", {}).get("json") or {}).get("diagnostic") or {})
            return {
                "inverse_failed_precedence_observed": self._check(
                    op.get("observed_outcome") == "BLOCKED_INVERSE_FAILED"
                    and diagnostic.get("primary_precedence") == "inverse_failed_before_structure"
                    and diagnostic.get("structural_corruption_also_present") is True,
                    outcome=op.get("observed_outcome"),
                    diagnostic=diagnostic,
                    note="plan §8.3 step 1 gives inverse_failed primary precedence even when structural corruption is also present; the corruption reason must remain diagnostic evidence",
                )
            }

        return self._corrupt_then_consume(
            "consumed_below_inverse_failed",
            corruption=corruption,
            expected_reason="consumed_below_inverse_failed",
            semantic_extra=extra,
            expected_outcome="BLOCKED_INVERSE_FAILED",
            expected_metadata={
                "outcome": "BLOCKED_INVERSE_FAILED",
                "primary_precedence": "inverse_failed_before_structure",
                "corruption_reason": "consumed_below_inverse_failed",
                "write_set": [],
                "plan_resolution_note": "§8.5 groups this shape under CORRUPT_STOP shorthand, while §8.3 step 1 explicitly requires BLOCKED_INVERSE_FAILED primary precedence whenever inverse_failed exists; this expectation follows the explicit precedence rule and requires the corruption reason in diagnostic",
            },
        )

    def run_consumed_below_compensated_unknown(self) -> dict[str, Any]:
        def corruption(fiber: str, episode: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [
                self._update_inverse_fixture(fiber, episode, rows[0], "consumed", label="below-comp-unknown-pos1-consumed", consumed_receipt_id="cbcu-r1"),
                self._update_inverse_fixture(fiber, episode, rows[1], "compensated_unknown", label="below-comp-unknown-pos2-unknown"),
                self._update_inverse_fixture(fiber, episode, rows[2], "consumed", label="below-comp-unknown-pos3-consumed", consumed_receipt_id="cbcu-r3"),
            ]

        return self._corrupt_then_consume("consumed_below_compensated_unknown", corruption=corruption, expected_reason="consumed_below_compensated_unknown")

    def run_duplicate_effect_identity(self) -> dict[str, Any]:
        def corruption(fiber: str, episode: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            source, duplicate = rows[0], rows[1]
            return [
                self._rewrite_inverse_fixture(
                    fiber,
                    episode,
                    duplicate,
                    label="duplicate-effect-identity-pos2",
                    effect_id=source.get("effect_id"),
                    effect_version=int(source.get("effect_version")),
                )
            ]

        return self._corrupt_then_consume("duplicate_effect_identity", corruption=corruption, expected_reason="duplicate_effect_identity_across_seqs")

    def run_duplicate_settlement_evidence(self) -> dict[str, Any]:
        def corruption(fiber: str, episode: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            receipt = "duplicate-consumed-receipt-shared"
            step_key = "inverse:" + fiber + ":" + episode + ":" + str(rows[0]["seq"])
            steps = [
                self._update_inverse_fixture(fiber, episode, rows[0], "consumed", label="duplicate-settlement-pos1-consumed", consumed_receipt_id=receipt),
                self._update_inverse_fixture(fiber, episode, rows[1], "consumed", label="duplicate-settlement-pos2-consumed", consumed_receipt_id=receipt),
                call_fixture(self.fixture, "w4spike.w4fx_write_receipt_row", [receipt + ":a", fiber, episode, step_key, rows[0].get("input_hash"), "compensation", {"duplicate_fixture": "a"}], label="duplicate-settlement-receipt-a"),
                call_fixture(self.fixture, "w4spike.w4fx_write_receipt_row", [receipt + ":b", fiber, episode, step_key, rows[0].get("input_hash"), "compensation", {"duplicate_fixture": "b"}], label="duplicate-settlement-receipt-b"),
                call_fixture(self.fixture, "w4spike.w4fx_write_progress_row", [fiber, episode, 1, "W4-Inverse-Consume", "RetirementTx", step_key, "advance", receipt + ":a", {"duplicate_fixture": "a"}], label="duplicate-settlement-progress-a"),
                call_fixture(self.fixture, "w4spike.w4fx_write_progress_row", [fiber, episode, 2, "W4-Inverse-Consume", "RetirementTx", step_key, "advance", receipt + ":b", {"duplicate_fixture": "b"}], label="duplicate-settlement-progress-b"),
            ]
            return steps

        return self._corrupt_then_consume("duplicate_settlement_evidence", corruption=corruption, expected_reason="duplicate_consumed_settlement_evidence")

    # ---- inverse_failed / compensated_unknown terminal frontier ------------

    def run_inverse_failed_frontier(self) -> dict[str, Any]:
        construct = "inverse_failed_frontier"
        episode = "ep-inverse-failed-frontier"
        setup = self.setup_fixture_inverse_episode(episode, effect_count=3)
        fiber, rows = self.fiber_id, setup["inverse_rows"]
        fixture_steps = [self._update_inverse_fixture(fiber, episode, rows[0], "inverse_failed", label="fixture-frontier-inverse-failed", failure_code="FIXTURE_INVERSE_FAILED")]
        head = self.execute_operation(
            label="consume_inverse_failed_frontier",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_consume_inverse",
            args=self.consume_args(fiber, episode, rows[0]),
            expected_outcome="BLOCKED_INVERSE_FAILED",
            row=rows[0],
        )
        lower = self.execute_operation(
            label="consume_lower_pending_after_failure",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_consume_inverse",
            args=self.consume_args(fiber, episode, rows[1]),
            expected_outcome="BLOCKED_INVERSE_FAILED",
            row=rows[1],
        )
        checks = {
            "no_auto_retry_or_skip": self._check(head.get("outcome_exact") and lower.get("outcome_exact") and head.get("write_set_exact") and lower.get("write_set_exact")),
            "failure_row_not_rewritten": self._check(head["write_analysis"].get("observed_write_rows") == [] and lower["write_analysis"].get("observed_write_rows") == []),
        }
        return self.finalize_scenario(construct, setup=setup, operations={"consume_inverse_failed_frontier": head, "consume_lower_pending_after_failure": lower}, fixture_steps=fixture_steps, semantic_checks=checks)

    def run_compensated_unknown_frontier(self) -> dict[str, Any]:
        construct = "compensated_unknown_frontier"
        episode = "ep-compensated-unknown-frontier"
        setup = self.setup_fixture_inverse_episode(episode, effect_count=3)
        fiber, rows = self.fiber_id, setup["inverse_rows"]
        fixture_steps = [self._update_inverse_fixture(fiber, episode, rows[0], "compensated_unknown", label="fixture-frontier-compensated-unknown")]
        op = self.execute_operation(
            label="consume_compensated_unknown_frontier",
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_consume_inverse",
            args=self.consume_args(fiber, episode, rows[0]),
            expected_outcome="BLOCKED_COMPENSATION_DEBT",
            row=rows[0],
        )
        prefix = ((op.get("call", {}).get("json") or {}).get("observed_prefix") or {})
        checks = {
            "zero_delta": self._check(op.get("write_set_exact") is True),
            "not_counted_in_exact_prefix": self._check(int(prefix.get("k") if prefix.get("k") is not None else -1) == 0 and prefix.get("compensated_unknown_positions") in ([1], ["1"]), observed_prefix=prefix),
        }
        return self.finalize_scenario(construct, setup=setup, operations={"consume_compensated_unknown_frontier": op}, fixture_steps=fixture_steps, semantic_checks=checks)

    # ---- ordinary inverse failure / ownership mismatch scenarios -----------

    def _run_inverse_failure_construct(
        self,
        construct: str,
        *,
        prepare: Callable[[str, str, Mapping[str, Any]], list[dict[str, Any]]] | None = None,
        force_error: bool = False,
        expected_failure_kind: str,
        expected_mismatch: str | None = None,
    ) -> dict[str, Any]:
        episode = "ep-" + construct.replace("_", "-")
        setup = self.setup_fixture_inverse_episode(episode, effect_count=2)
        fiber, rows = self.fiber_id, setup["inverse_rows"]
        row = rows[0]
        fixture_steps = prepare(fiber, episode, row) if prepare else []
        op = self.execute_operation(
            label=construct,
            fiber=fiber,
            episode=episode,
            function="w4spike.w4ep_consume_inverse",
            args=self.consume_args(fiber, episode, row, force_error=force_error),
            expected_outcome="inverse_failed",
            row=row,
            first_seal_in_transaction=True,
        )
        diagnostic = ((op.get("call", {}).get("json") or {}).get("diagnostic") or {})
        ownership = diagnostic.get("ownership_comparison") or {}
        mismatches = ownership.get("mismatches") or []
        inverse_after = [item for item in self.inverse_rows(fiber, episode) if int(item["seq"]) == int(row["seq"])]
        target_after = self.target_row(row.get("target_key"))
        checks = {
            "failure_kind_exact": self._check(diagnostic.get("failure_kind") == expected_failure_kind, diagnostic=diagnostic),
            "atomic_failure_write_set_exact": self._check(op.get("write_set_exact") is True, observed_write_rows=op["write_analysis"].get("observed_write_rows", []), comparison=op["write_analysis"].get("write_set_comparison")),
            "inverse_status_failed": self._check(bool(inverse_after) and inverse_after[0].get("status") == "inverse_failed", inverse_after=inverse_after),
            "target_not_mutated": self._check(not any(item.get("table") == "effect_target" for item in op["write_analysis"].get("observed_write_rows", [])), target_after=target_after),
        }
        if expected_mismatch is not None:
            checks["expected_identity_field_mismatch"] = self._check(expected_mismatch in mismatches, mismatches=mismatches, ownership_comparison=ownership)
        if force_error:
            checks["compensation_dml_rolled_back"] = self._check(diagnostic.get("compensation_dml_rolled_back") is True and diagnostic.get("compensation_error"), diagnostic=diagnostic)
        return self.finalize_scenario(construct, setup=setup, operations={construct: op}, fixture_steps=fixture_steps, semantic_checks=checks)

    def run_owner_effect_id_mismatch(self) -> dict[str, Any]:
        def prepare(fiber: str, episode: str, row: Mapping[str, Any]) -> list[dict[str, Any]]:
            return [call_fixture(self.fixture, "w4spike.w4fx_write_effect_target", [row["target_key"], row["observed_domain"], "tampered-owner-effect-id", int(row["effect_version"]), {"value": "tampered-owner-id"}, 3], label="fixture-owner-effect-id-mismatch")]

        return self._run_inverse_failure_construct("owner_effect_id_mismatch", prepare=prepare, expected_failure_kind="target_ownership_mismatch", expected_mismatch="owner_effect_id")

    def run_owner_effect_version_mismatch(self) -> dict[str, Any]:
        def prepare(fiber: str, episode: str, row: Mapping[str, Any]) -> list[dict[str, Any]]:
            return [call_fixture(self.fixture, "w4spike.w4fx_write_effect_target", [row["target_key"], row["observed_domain"], row["effect_id"], int(row["effect_version"]) + 1, {"value": "tampered-owner-version"}, 3], label="fixture-owner-effect-version-mismatch")]

        return self._run_inverse_failure_construct("owner_effect_version_mismatch", prepare=prepare, expected_failure_kind="target_ownership_mismatch", expected_mismatch="owner_effect_version")

    def run_observed_domain_mismatch(self) -> dict[str, Any]:
        def prepare(fiber: str, episode: str, row: Mapping[str, Any]) -> list[dict[str, Any]]:
            return [call_fixture(self.fixture, "w4spike.w4fx_write_effect_target", [row["target_key"], "tampered-observed-domain", row["effect_id"], int(row["effect_version"]), {"value": "tampered-domain"}, 3], label="fixture-observed-domain-mismatch")]

        return self._run_inverse_failure_construct("observed_domain_mismatch", prepare=prepare, expected_failure_kind="target_ownership_mismatch", expected_mismatch="observed_domain")

    def run_missing_target(self) -> dict[str, Any]:
        def prepare(fiber: str, episode: str, row: Mapping[str, Any]) -> list[dict[str, Any]]:
            return [call_fixture(self.fixture, "w4spike.w4fx_delete_effect_target", [row["target_key"]], label="fixture-delete-target")]

        return self._run_inverse_failure_construct("missing_target", prepare=prepare, expected_failure_kind="missing_target", expected_mismatch="target_missing")

    def run_deterministic_local_inverse_error(self) -> dict[str, Any]:
        return self._run_inverse_failure_construct("deterministic_local_inverse_error", force_error=True, expected_failure_kind="deterministic_local_inverse_error")

    # ---- dispatcher ----------------------------------------------------------

    def scenario_method(self, construct: str) -> Callable[[], dict[str, Any]] | None:
        methods: dict[str, Callable[[], dict[str, Any]]] = {
            "healthy_gap_roster": self.run_healthy_gap_roster,
            "active_intent_seal_matrix": self.run_active_intent_seal_matrix,
            "terminal_intents_seal": self.run_terminal_intents_seal,
            "post_seal_forward_append_reject": self.run_post_seal_forward_append_reject,
            "post_seal_acquisition_reject": self.run_post_seal_acquisition_reject,
            "post_seal_compensation_planned": self.run_post_seal_compensation_planned,
            "compensation_reject_identity_fence_ownership": self.run_compensation_reject_identity_fence_ownership,
            "concurrent_compensation_adopt_conflict": self.run_concurrent_compensation_adopt_conflict,
            "exact_consumed_retry": self.run_exact_consumed_retry,
            "wrong_input_hash_or_descriptor": self.run_wrong_input_hash_or_descriptor,
            "prefix_gap": self.run_prefix_gap,
            "consumed_below_pending": self.run_consumed_below_pending,
            "consumed_below_inverse_failed": self.run_consumed_below_inverse_failed,
            "consumed_below_compensated_unknown": self.run_consumed_below_compensated_unknown,
            "duplicate_effect_identity": self.run_duplicate_effect_identity,
            "duplicate_settlement_evidence": self.run_duplicate_settlement_evidence,
            "inverse_failed_frontier": self.run_inverse_failed_frontier,
            "owner_effect_id_mismatch": self.run_owner_effect_id_mismatch,
            "owner_effect_version_mismatch": self.run_owner_effect_version_mismatch,
            "observed_domain_mismatch": self.run_observed_domain_mismatch,
            "missing_target": self.run_missing_target,
            "deterministic_local_inverse_error": self.run_deterministic_local_inverse_error,
            "compensated_unknown_frontier": self.run_compensated_unknown_frontier,
        }
        return methods.get(construct)

    def run(self, constructs: Sequence[str] | None = None) -> dict[str, Any]:
        requested = list(constructs or DETERMINISTIC_INVERSE_CONSTRUCTS)
        unknown = sorted(set(requested) - set(DETERMINISTIC_INVERSE_CONSTRUCTS))
        selected = [construct for construct in requested if construct in DETERMINISTIC_INVERSE_CONSTRUCTS]
        missing_sql = self.preflight_missing_entrypoints()
        scenarios: dict[str, Any] = {}
        errors: list[dict[str, Any]] = []
        if missing_sql:
            blocker = "missing required SQL entrypoints: " + ", ".join(missing_sql)
            for construct in selected:
                scenarios[construct] = self.blocked_scenario(construct, blocker)
        else:
            self.ensure_fiber()
            for construct in selected:
                method = self.scenario_method(construct)
                if method is None:
                    scenarios[construct] = self.blocked_scenario(construct, "no inverse_matrix.py scenario implementation")
                    continue
                try:
                    scenarios[construct] = method()
                except Exception as exc:  # noqa: BLE001 - machine blocker, never a fake pass
                    scenarios[construct] = {
                        **self.blocked_scenario(construct, f"scenario harness exception: {type(exc).__name__}: {exc}"),
                        "status": "error",
                    }
                    errors.append({"construct": construct, "error_type": type(exc).__name__, "error": str(exc)})
        executed = [name for name, scenario in scenarios.items() if scenario.get("execution_observed") is True]
        passed = [name for name, scenario in scenarios.items() if scenario.get("passed") is True]
        failed = [name for name, scenario in scenarios.items() if scenario.get("execution_observed") is True and scenario.get("passed") is not True]
        blocked = [name for name, scenario in scenarios.items() if scenario.get("status") in {"blocked", "error"}]
        return decimalize_bigint_fields({
            "schema_version": INVERSE_MATRIX_EXECUTION_SCHEMA,
            "kind": "w4_inverse_deterministic_execution",
            "generated_at_epoch_ms": int(time.time() * 1000),
            "fiber_id": self.fiber_id,
            "requested_constructs": requested,
            "unknown_requested_constructs": unknown,
            "sql_entrypoint_preflight": {
                "required_runtime_signatures": sorted(REQUIRED_RUNTIME_SIGNATURES.values()),
                "required_fixture_signatures": sorted(REQUIRED_FIXTURE_SIGNATURES.values()),
                "missing": missing_sql,
                "passed": not missing_sql,
            },
            "scenario_count": len(scenarios),
            "executed_count": len(executed),
            "passed_count": len(passed),
            "failed_count": len(failed),
            "blocked_count": len(blocked),
            "scenarios": scenarios,
            "implemented_deterministic_constructs": executed,
            "passed_constructs": passed,
            "failed_constructs": failed,
            "blocked_constructs": blocked,
            "uncovered_constructs": sorted(set(DETERMINISTIC_INVERSE_CONSTRUCTS) - set(executed)),
            "not_run_constructs": sorted(set(DETERMINISTIC_INVERSE_CONSTRUCTS) - set(selected)),
            "scenario_errors": errors,
            "execution_integrity": {
                "real_scratch_sql_execution": not missing_sql,
                "outcomes_synthesized": False,
                "fixture_control_writes_excluded_from_measured_windows": True,
                "projection_diff_source": "post-commit row-level diff over all W4 target tables, classified by primary key into INSERT/UPDATE/DELETE and compared by table×operation×count",
                "write_set_rule": "v26 plan §8.4 expected_write_set; first success/ordinary-failure seal UPDATE included only when first_seal_in_transaction=true",
            },
        })


def run_scratch_inverse_matrix(
    *,
    repo_root: Path | None = None,
    constructs: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Boot a private scratch PostgreSQL 18.4 cluster and execute the matrix.

    This function returns the complete machine-readable result and writes no
    evidence file.  It is intentionally usable as a narrow validation entrypoint
    independent of the full W4 gate runner.
    """
    root = Path(repo_root or Path(__file__).resolve().parents[3])
    if CopiedLibpq is None:
        return {
            "schema_version": INVERSE_MATRIX_EXECUTION_SCHEMA,
            "kind": "w4_inverse_deterministic_execution",
            "status": "blocked",
            "blockers": [{"kind": "harness_import", "detail": "v26.w4.harness.pq_ctypes could not be imported; run as a package module"}],
            "scenario_count": 0,
            "scenarios": {},
            "implemented_deterministic_constructs": [],
            "uncovered_constructs": list(DETERMINISTIC_INVERSE_CONSTRUCTS),
            "execution_integrity": {"real_scratch_sql_execution": False, "outcomes_synthesized": False},
        }
    try:
        from .pg_scratch import ScratchPostgres
    except Exception as exc:  # noqa: BLE001
        return {
            "schema_version": INVERSE_MATRIX_EXECUTION_SCHEMA,
            "kind": "w4_inverse_deterministic_execution",
            "status": "blocked",
            "blockers": [{"kind": "harness_import", "detail": f"pg_scratch import failed: {type(exc).__name__}: {exc}"}],
            "scenario_count": 0,
            "scenarios": {},
            "implemented_deterministic_constructs": [],
            "uncovered_constructs": list(DETERMINISTIC_INVERSE_CONSTRUCTS),
            "execution_integrity": {"real_scratch_sql_execution": False, "outcomes_synthesized": False},
        }

    connections: list[Any] = []
    install: dict[str, Any] = {"status": "not_started", "files": [], "error": None}
    try:
        with ScratchPostgres() as pg:
            assert pg.socket_dir is not None and pg.port is not None
            libpq = CopiedLibpq(pg.copied_libpq_path())

            def connect(user: str, application_name: str) -> Any:
                conn = libpq.connect(socket_dir=pg.socket_dir, port=pg.port, dbname="postgres", user=user, application_name=application_name)
                connections.append(conn)
                return conn

            admin = connect("postgres", "w4-inverse-matrix-admin")
            install = install_w4_sql(admin, root / "v26/w4")
            if install.get("status") != "installed":
                return {
                    "schema_version": INVERSE_MATRIX_EXECUTION_SCHEMA,
                    "kind": "w4_inverse_deterministic_execution",
                    "status": "blocked",
                    "sql_install": install,
                    "blockers": [{"kind": "sql_install", "detail": install.get("error") or "SQL install incomplete"}],
                    "scenario_count": 0,
                    "scenarios": {},
                    "implemented_deterministic_constructs": [],
                    "uncovered_constructs": list(DETERMINISTIC_INVERSE_CONSTRUCTS),
                    "execution_integrity": {"real_scratch_sql_execution": False, "outcomes_synthesized": False},
                }

            owner = connect("w4_owner", "w4-inverse-matrix-owner")
            fixture = connect("w4_fixture", "w4-inverse-matrix-fixture")
            auditor = connect("w4_auditor", "w4-inverse-matrix-auditor")
            for conn in (admin, owner, fixture, auditor):
                conn.refresh_identity()

            def owner_factory(application_name: str) -> Any:
                # Worker connections are owned and closed by the concurrency
                # operation itself, so they are deliberately not appended to the
                # outer cleanup list.
                return libpq.connect(socket_dir=pg.socket_dir, port=pg.port, dbname="postgres", user="w4_owner", application_name=application_name)

            runner = InverseMatrixRunner(admin=admin, owner=owner, fixture=fixture, auditor=auditor, owner_connection_factory=owner_factory)
            result = runner.run(constructs)
            result["status"] = "executed" if result.get("executed_count") else "blocked"
            result["sql_install"] = install
            result["scratch_postgres"] = {
                "postgresql_version": pg.toolchain.pg_version,
                "private_unix_socket_only": True,
                "copy_mode": pg.copy_mode,
                "layout_facts": pg.layout_facts,
                "port_was_unix_socket_identity_only": pg.port,
            }
            result["connection_identity"] = {
                "admin": admin.identity(),
                "owner": owner.identity(),
                "fixture": fixture.identity(),
                "auditor": auditor.identity(),
            }
            result["role_expectation"] = {
                "owner_session_user": owner.session_user,
                "fixture_session_user": fixture.session_user,
                "auditor_session_user": auditor.session_user,
                "local_trust_auth_session_user_equals_user": True,
            }
            result["all_executed_scenarios_passed"] = result.get("failed_count") == 0 and result.get("blocked_count") == 0 and bool(result.get("executed_count"))
            return result
    except Exception as exc:  # noqa: BLE001 - exact infrastructure blocker in machine output
        return {
            "schema_version": INVERSE_MATRIX_EXECUTION_SCHEMA,
            "kind": "w4_inverse_deterministic_execution",
            "status": "error",
            "sql_install": install,
            "blockers": [{"kind": "scratch_or_runner_infrastructure", "error_type": type(exc).__name__, "detail": str(exc)}],
            "scenario_count": 0,
            "scenarios": {},
            "implemented_deterministic_constructs": [],
            "uncovered_constructs": list(DETERMINISTIC_INVERSE_CONSTRUCTS),
            "execution_integrity": {"real_scratch_sql_execution": False, "outcomes_synthesized": False},
        }
    finally:
        close_facts = []
        for conn in connections:
            try:
                close_facts.append(conn.safe_close())
            except Exception as exc:  # noqa: BLE001
                close_facts.append({"close_error": f"{type(exc).__name__}: {exc}"})


def compact_inverse_matrix_summary(result: Mapping[str, Any]) -> dict[str, Any]:
    scenarios = result.get("scenarios") if isinstance(result.get("scenarios"), Mapping) else {}
    rows: dict[str, Any] = {}
    for construct, scenario in scenarios.items():
        if not isinstance(scenario, Mapping):
            continue
        operations = scenario.get("operations") if isinstance(scenario.get("operations"), Mapping) else {}
        rows[construct] = {
            "status": scenario.get("status"),
            "passed": scenario.get("passed"),
            "execution_observed": scenario.get("execution_observed"),
            "observed_outcomes": scenario.get("observed_outcomes"),
            "operation_write_exact": {key: op.get("write_set_exact") for key, op in operations.items() if isinstance(op, Mapping)},
            "operation_outcome_exact": {key: op.get("outcome_exact") for key, op in operations.items() if isinstance(op, Mapping)},
            "semantic_checks_pass": {key: value.get("pass") for key, value in (scenario.get("semantic_checks") or {}).items() if isinstance(value, Mapping)},
            "blockers": scenario.get("blockers", []),
        }
    return {
        "schema_version": INVERSE_MATRIX_EXECUTION_SCHEMA + "-compact",
        "status": result.get("status"),
        "scenario_count": result.get("scenario_count"),
        "executed_count": result.get("executed_count"),
        "passed_count": result.get("passed_count"),
        "failed_count": result.get("failed_count"),
        "blocked_count": result.get("blocked_count"),
        "implemented_deterministic_constructs": result.get("implemented_deterministic_constructs"),
        "passed_constructs": result.get("passed_constructs"),
        "failed_constructs": result.get("failed_constructs"),
        "blocked_constructs": result.get("blocked_constructs"),
        "uncovered_constructs": result.get("uncovered_constructs"),
        "unknown_requested_constructs": result.get("unknown_requested_constructs"),
        "sql_preflight": result.get("sql_entrypoint_preflight"),
        "sql_install_status": (result.get("sql_install") or {}).get("status") if isinstance(result.get("sql_install"), Mapping) else None,
        "scenarios": rows,
        "blockers": result.get("blockers", []),
    }


def _parse_construct_args(values: Sequence[str] | None) -> list[str] | None:
    if not values:
        return None
    constructs: list[str] = []
    for value in values:
        constructs.extend(part.strip() for part in value.split(",") if part.strip())
    return constructs


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Execute the v26 W4 deterministic inverse matrix in scratch PostgreSQL.")
    parser.add_argument("--construct", action="append", help="construct name; repeatable or comma-separated (default: all deterministic constructs)")
    parser.add_argument("--list-constructs", action="store_true", help="print construct names without booting PostgreSQL")
    parser.add_argument("--full-json", action="store_true", help="print complete observations/write diffs instead of the compact summary")
    parser.add_argument("--strict", action="store_true", help="exit nonzero unless every executed requested scenario passes")
    args = parser.parse_args(argv)
    if args.list_constructs:
        print(json.dumps({"schema_version": INVERSE_MATRIX_EXECUTION_SCHEMA + "-construct-list", "constructs": list(DETERMINISTIC_INVERSE_CONSTRUCTS)}, indent=2, sort_keys=True))
        return 0
    constructs = _parse_construct_args(args.construct)
    result = run_scratch_inverse_matrix(constructs=constructs)
    payload = result if args.full_json else compact_inverse_matrix_summary(result)
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    if args.strict:
        requested = constructs or list(DETERMINISTIC_INVERSE_CONSTRUCTS)
        passed = set(result.get("passed_constructs") or [])
        return 0 if result.get("status") == "executed" and all(construct in passed for construct in requested) else 1
    return 0 if result.get("status") in {"executed", "blocked"} else 1


if __name__ == "__main__":  # pragma: no cover - exercised by the narrow CLI validation command
    raise SystemExit(main())
