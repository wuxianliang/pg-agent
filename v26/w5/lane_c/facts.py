"""Gate-owned W5 hard-assertion fact derivation.

Runners never supply these facts.  This module independently inspects raw cell
evidence and the gate-owned write-surface audit, applies explicit structural
rules, and records source-cell refs plus a derivation version.  Missing or
structurally insufficient evidence yields absent/false facts, never pass.
"""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)
elif __name__.startswith("lane_c."):
    _identity_sys.modules.setdefault("v26.w5.lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)

import json

from typing import Any, Mapping

FACT_DERIVATION_VERSION = "w5-fact-derivation-c2-v1"


def _set_nested(root: dict[str, Any], dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    current = root
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            child = {}
            current[part] = child
        current = child
    current[parts[-1]] = value


def _get_nested(value: Any, dotted: str, default: Any = None) -> Any:
    current = value
    for part in dotted.split("."):
        if not isinstance(current, Mapping):
            return default
        current = current.get(part)
    return default if current is None else current


def _truth(value: Any) -> bool:
    return value is True


def _evidence(raw: Any) -> Mapping[str, Any]:
    return raw.get("evidence") if isinstance(raw, Mapping) and isinstance(raw.get("evidence"), Mapping) else {}


def _digest_equal(row: Any, keys=("effect_target_digest_equal", "inverse_ledger_digest_equal", "local_projection_digest_equal")) -> bool:
    return isinstance(row, Mapping) and all(row.get(key) is True for key in keys)


def _zero_effect_rows(value: Any) -> list[Mapping[str, Any]]:
    rows: list[Mapping[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, Mapping):
            row = node.get("zero_new_effect")
            if isinstance(row, Mapping):
                rows.append(row.get("auditor_measurement") if isinstance(row.get("auditor_measurement"), Mapping) else row)
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(value)
    return rows


def _numeric_values_for_key(value: Any, wanted: str) -> list[int]:
    found: list[int] = []
    def walk(node: Any) -> None:
        if isinstance(node, Mapping):
            for key, child in node.items():
                if key == wanted:
                    try:
                        found.append(int(child))
                    except (TypeError, ValueError):
                        pass
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)
    walk(value)
    return found


def _independent_tx_sequences(write_surface_audit: Mapping[str, Any], function: str, *, needle: str = "", application: str | None = None) -> list[dict[str, Any]]:
    rows = write_surface_audit.get("statement_surfaces") if isinstance(write_surface_audit, Mapping) else []
    if not isinstance(rows, list):
        return []
    out = []
    for row in rows:
        if row.get("function") != function or row.get("category") != "runtime_approved_entrypoint":
            continue
        if needle and needle not in str(row.get("statement_text") or ""):
            continue
        if application and row.get("application_name") != application:
            continue
        same = [x for x in rows if x.get("application_name") == row.get("application_name") and x.get("backend_pid") == row.get("backend_pid")]
        try:
            seq = int(row.get("sequence"))
        except (TypeError, ValueError):
            continue
        before = next((x for x in same if x.get("sequence") == seq - 1), {})
        after = next((x for x in same if x.get("sequence") == seq + 1), {})
        if str(before.get("statement_text") or "").strip().upper() in {"BEGIN", "START TRANSACTION"} and str(after.get("statement_text") or "").strip().upper() in {"COMMIT", "END"}:
            out.append({"application_name": row.get("application_name"), "backend_pid": row.get("backend_pid"), "sequence": seq, "statement_sha256": row.get("statement_sha256"), "statement_text": row.get("statement_text")})
    return out


def derive_gate_facts(
    *,
    raw_by_cell: Mapping[str, Any],
    write_surface_audit: Mapping[str, Any],
    environment: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    ev = {cell: _evidence(raw) for cell, raw in raw_by_cell.items()}
    facts: dict[str, Any] = {}
    derivations: dict[str, Any] = {}

    def derive(key: str, source_cells: list[str], value: Any, rules: Mapping[str, Any], *, required: bool = True) -> Any:
        individual_rules_ok = bool(rules) and all(rule.get("ok") is True for rule in rules.values() if isinstance(rule, Mapping) and rule.get("required", True))
        explicit_rule_coverage = all(cell in rules for cell in source_cells) if len(source_cells) > 1 else bool(rules)
        aggregate_rule_coverage = any(isinstance(rule, Mapping) and rule.get("aggregate") is True and set(rule.get("covers_source_cells", [])) == set(source_cells) for rule in rules.values())
        rule_coverage_complete = explicit_rule_coverage or aggregate_rule_coverage
        positive_rules_ok = individual_rules_ok and rule_coverage_complete
        coverage_complete = all(bool(ev.get(cell)) for cell in source_cells) and rule_coverage_complete
        # Ignorance is not a measured boolean.  Positive coverage for every
        # required source cell is mandatory before emitting true/0/[]; when
        # coverage is complete but structural checks contradict, emit the
        # negative/zero/nonempty value; when coverage is incomplete omit key.
        if positive_rules_ok and coverage_complete:
            final = value
            emitted = True
        elif coverage_complete:
            if key.endswith("rows") or key.endswith("surfaces"):
                final = [{"derivation_negative": "complete evidence contradicted required exactness", "rules": rules}]
            elif key.endswith("count"):
                final = 1
            else:
                final = False
            emitted = True
        else:
            final = None
            emitted = False
        if emitted:
            _set_nested(facts, key, final)
        derivations[key] = {
            "value": final if emitted else "omitted_incomplete_coverage",
            "emitted": emitted,
            "coverage_complete": coverage_complete,
            "rule_coverage_complete": rule_coverage_complete,
            "covered_source_cells": [cell for cell in source_cells if bool(ev.get(cell))],
            "missing_source_cells": [cell for cell in source_cells if not bool(ev.get(cell))],
            "source_cells": source_cells,
            "derivation_version": FACT_DERIVATION_VERSION,
            "sufficient_evidence": positive_rules_ok and coverage_complete,
            "rules": rules,
        }
        return final if emitted else None

    # --- Lane A retirement/inverse evidence -------------------------------------------------
    stale_cells = ["W5-01a-two-generation-stale", "W5-01b-one-generation-stale"]
    stale_rules = {}
    for cell in stale_cells:
        e = ev.get(cell, {})
        suffix = e.get("suffix_measurement") if isinstance(e.get("suffix_measurement"), Mapping) else {}
        c_pres = e.get("c_target_preservation") if isinstance(e.get("c_target_preservation"), Mapping) else {}
        positions = _get_nested(e, "positional_suffix_construction.positions", []) or []
        stale_rules[cell] = {
            "ok": e.get("suffix_blocked") is True
            and suffix.get("measured_zero_write") is True
            and suffix.get("outcome") == "BLOCKED_INVERSE_FAILED"
            and c_pres.get("current_c_row_unchanged") is True
            and len(positions) == 2,
            "suffix_outcome": suffix.get("outcome"),
            "measured_zero_write": suffix.get("measured_zero_write"),
            "c_unchanged": c_pres.get("current_c_row_unchanged"),
            "position_count": len(positions),
        }
    derive("retirement.stale_inverse_all_blocked", stale_cells, True, stale_rules)
    derive("retirement.new_version_effect_preserved", stale_cells, True, {cell: {"ok": row["c_unchanged"] is True, "c_unchanged": row["c_unchanged"]} for cell, row in stale_rules.items()})

    positive_cells = ["W5-01c-positive-current-owner", "W5-02d-positive-exact-reclaim"]
    positive_rules = {}
    atomic_rules = {}
    observer_rules = {}
    for cell in positive_cells:
        e = ev.get(cell, {})
        unrelated = e.get("unrelated_preservation") if isinstance(e.get("unrelated_preservation"), Mapping) else {}
        diff = e.get("full_target_diff") if isinstance(e.get("full_target_diff"), Mapping) else {}
        atomic = _get_nested(e, "atomic_triple_system_columns.same_top_level_transaction_measurement", {}) or {}
        positive_rules[cell] = {
            "ok": unrelated.get("unchanged") is True
            and unrelated.get("outside_observed_domain") is True
            and diff.get("unexpected_write_keys_outside_sql_whitelist") == []
            and diff.get("independent_write_keys_match_sql_whitelist") is True,
            "unrelated_unchanged": unrelated.get("unchanged"),
            "outside_domain": unrelated.get("outside_observed_domain"),
            "unexpected_keys": diff.get("unexpected_write_keys_outside_sql_whitelist"),
            "write_keys_match": diff.get("independent_write_keys_match_sql_whitelist"),
        }
        ledger_row = e.get("atomic_triple_system_columns", {}).get("inverse_ledger_row", {}) if isinstance(e.get("atomic_triple_system_columns"), Mapping) else {}
        needle = str(ledger_row.get("fiber_id") or "") + "', '" + str(ledger_row.get("episode_id") or "")
        # Statement text uses SQL literals; match fiber and episode separately to avoid quote-shape coupling.
        sequences = []
        if ledger_row.get("fiber_id") and ledger_row.get("episode_id"):
            candidates = _independent_tx_sequences(write_surface_audit, "w5spike.w5ep_consume_inverse")
            fiber_text = str(ledger_row.get("fiber_id"))
            episode_text = str(ledger_row.get("episode_id"))
            seq_text = str(ledger_row.get("inverse_seq") or ledger_row.get("seq") or "")
            identity_prefix = "'" + fiber_text + "','" + episode_text + "'," + seq_text + ","
            sequences = [row for row in candidates if identity_prefix in "".join(str(row.get("statement_text") or "").split())]
        atomic_rules[cell] = {
            "ok": atomic.get("post_commit_visibility_all_four_writes") is True and len(sequences) == 1 and write_surface_audit.get("audit_complete") is True,
            "post_commit_visibility_all_four_writes": atomic.get("post_commit_visibility_all_four_writes"),
            "independent_begin_function_commit_sequences": len(sequences), "write_surface_audit_complete": write_surface_audit.get("audit_complete") is True,
        }
        observer_rules[cell] = dict(atomic_rules[cell])
    derive("retirement.positive_write_set_exact", positive_cells, True, positive_rules)

    # Atomic triple additionally requires Lane B CS-04 independent txid evidence.
    cs04 = ev.get("W5-CS-04-success-settle-atomic", {})
    cs04_atomic = cs04.get("atomic_triple") if isinstance(cs04.get("atomic_triple"), Mapping) else {}
    cs04_tx = cs04.get("settle_transaction_boundary_evidence") if isinstance(cs04.get("settle_transaction_boundary_evidence"), Mapping) else {}
    atomic_rules["W5-CS-04-success-settle-atomic"] = {
        "ok": all(cs04_atomic.get(k) is True for k in ("peer_evidence", "local_projection", "consumed_marker", "lifecycle_progress", "same_top_level_transaction"))
        and cs04_tx.get("same_transaction_xid") is True,
        "atomic_triple": cs04_atomic,
        "same_transaction_xid": cs04_tx.get("same_transaction_xid"),
    }
    derive("retirement.atomic_triple_exact", positive_cells + ["W5-CS-04-success-settle-atomic"], True, atomic_rules)

    ownership_cells = ["W5-01a-two-generation-stale", "W5-01b-one-generation-stale", "W5-02a-missing-target", "W5-02b-same-id-different-version", "W5-02c-partial-domain-mismatch"]
    ownership_rules = {}
    for cell in ownership_cells:
        e = ev.get(cell, {})
        if cell in stale_cells:
            # Stale positional cases legitimately contain both the failing inverse
            # and the still-pending lower-seq suffix.  Exactness therefore means
            # exactly the attempted inverse becomes inverse_failed with no
            # compensation boundary, while the suffix remains blocked; it does
            # not mean a one-row ledger.
            failure = e.get("failure_row") if isinstance(e.get("failure_row"), Mapping) else {}
            combined = json.dumps(e, sort_keys=True, default=str)
            suffix = e.get("suffix_measurement") if isinstance(e.get("suffix_measurement"), Mapping) else {}
            ownership_rules[cell] = {
                "ok": e.get("boundary_opened") is False
                and failure.get("status") == "inverse_failed"
                and bool(failure.get("failure_code"))
                and _get_nested(e, "owner_compare.after_lock") is True
                and _get_nested(e, "owner_compare.ownership_ok") is False
                and suffix.get("outcome") == "BLOCKED_INVERSE_FAILED"
                and suffix.get("measured_zero_write") is True
                and "absent_ok" not in combined,
                "failure_status": failure.get("status"),
                "failure_code": failure.get("failure_code"),
                "boundary_opened": e.get("boundary_opened"),
                "ownership_ok": _get_nested(e, "owner_compare.ownership_ok"),
                "suffix_outcome": suffix.get("outcome"),
                "absent_ok_present": "absent_ok" in combined,
            }
            continue
        audits: list[Mapping[str, Any]] = []
        if isinstance(e.get("ownership_failure_audit"), Mapping):
            audits.append(e["ownership_failure_audit"])
        variant_rows = e.get("target_key_order") if isinstance(e.get("target_key_order"), list) else []
        variant_audit_count = 0
        for row in variant_rows:
            if isinstance(row, Mapping) and isinstance(row.get("ownership_failure_audit"), Mapping):
                audits.append(row["ownership_failure_audit"])
                variant_audit_count += 1
        variants_complete = not variant_rows or variant_audit_count == len(variant_rows)
        ownership_rules[cell] = {
            "ok": variants_complete and bool(audits)
            and all((a.get("boundary_no_compensation") or {}).get("no_compensation_boundary_observed") is True for a in audits)
            and all((a.get("failure_row_exactness") or {}).get("exactly_one_failure_row") is True for a in audits)
            and all((a.get("failure_row_exactness") or {}).get("absent_ok_present_in_result_or_auditor_rows") is False for a in audits),
            "audit_count": len(audits), "variant_rows": len(variant_rows), "variant_audit_count": variant_audit_count,
            "no_compensation": [(a.get("boundary_no_compensation") or {}).get("no_compensation_boundary_observed") for a in audits],
            "exactly_one_failure": [(a.get("failure_row_exactness") or {}).get("exactly_one_failure_row") for a in audits],
        }
    derive("retirement.ownership_failure_rows_exact", ownership_cells, True, ownership_rules)

    e = ev.get("W5-02e-ordinary-inverse-error", {})
    comparison = _get_nested(e, "independent_target_projection_before_after.comparison", {}) or {}
    derive("retirement.inverse_error_boundary_exact", ["W5-02e-ordinary-inverse-error"], True, {
        "boundary": {"ok": e.get("boundary_opened") is True and e.get("boundary_rolled_back") is True and comparison.get("unchanged") is True and bool(e.get("outer_failure_commit")), "opened": e.get("boundary_opened"), "rolled_back": e.get("boundary_rolled_back"), "target_unchanged": comparison.get("unchanged"), "outer_failure_commit": bool(e.get("outer_failure_commit"))}
    })
    observer_rules["W5-02e-ordinary-inverse-error"] = {"ok": comparison.get("unchanged") is True and bool(e.get("outer_failure_commit")), "target_unchanged": comparison.get("unchanged")}

    e = ev.get("W5-02f-outer-abort-control", {})
    zero = e.get("zero_residue") if isinstance(e.get("zero_residue"), Mapping) else {}
    derive("retirement.outer_abort_zero_residue", ["W5-02f-outer-abort-control"], True, {
        "zero": {"ok": zero.get("zero_new_authoritative_residue") is True and isinstance(zero.get("pre_scenario_fixture_baseline"), Mapping) and isinstance(zero.get("post_abort_independent_auditor"), Mapping), "zero_new": zero.get("zero_new_authoritative_residue")}
    })

    retry_rules = {}
    for cell in ("W5-02g-consumed-retry-adopt", "W5-02h-identity-mismatch-rejected"):
        iz = _get_nested(ev.get(cell, {}), "independent_zero_write", {}) or {}
        retry_rules[cell] = {"ok": iz.get("all_tables_unchanged") is True and isinstance(iz.get("before_state"), Mapping) and isinstance(iz.get("after_state"), Mapping), "all_tables_unchanged": iz.get("all_tables_unchanged")}
    derive("retirement.retry_identity_exact", ["W5-02g-consumed-retry-adopt", "W5-02h-identity-mismatch-rejected"], True, retry_rules)

    e = ev.get("W5-02i-failed-resume-no-auto-retry", {})
    repeats = e.get("repeated_resume_evidence") or []
    suffix = e.get("suffix_measurement") if isinstance(e.get("suffix_measurement"), Mapping) else {}
    derive("retirement.failed_resume_zero_retry", ["W5-02i-failed-resume-no-auto-retry"], True, {
        "resume": {"ok": len(repeats) >= 2 and all(row.get("measured_blocked_without_retry") is True for row in repeats if isinstance(row, Mapping)) and e.get("suffix_blocked") is True and suffix.get("measured_zero_write") is True, "repeat_count": len(repeats), "suffix_zero": suffix.get("measured_zero_write")}
    })

    rows = ev.get("W5-02j-corrupt-stop-regression", {}).get("independent_ledger_before_after") or []
    derive("retirement.corrupt_stop_exact", ["W5-02j-corrupt-stop-regression"], True, {
        "corrupt": {"ok": len(rows) == 3 and all(row.get("no_fill_skip_reorder_observed") is True and isinstance(row.get("before"), Mapping) and isinstance(row.get("after"), Mapping) for row in rows if isinstance(row, Mapping)), "variant_count": len(rows)}
    })

    # Lock order is exact only when independently observed order/probe evidence is present.
    lock_rules = {}
    for cell in ("W5-01a-two-generation-stale", "W5-01b-one-generation-stale", "W5-02c-partial-domain-mismatch"):
        e = ev.get(cell, {})
        order_rows = e.get("target_key_order") if isinstance(e.get("target_key_order"), list) else [e]
        lock_rules[cell] = {
            "ok": bool(order_rows) and all((row.get("target_key_order_evidence") or {}).get("sql_output_present") is True and (row.get("target_key_order_evidence") or {}).get("sql_matches_independent_probe") is True for row in order_rows if isinstance(row, Mapping)),
            "rows": len(order_rows),
        }
    # Stale cells do not necessarily expose target-key ordering; require their measured lock-order/result field when present.
    for cell in ("W5-01a-two-generation-stale", "W5-01b-one-generation-stale"):
        e = ev.get(cell, {})
        explicit = e.get("lock_order") or e.get("lock_order_evidence")
        exact_order = False
        if isinstance(explicit, list) and len(explicit) >= 4 and all(isinstance(row, str) for row in explicit):
            target_rows = [row for row in explicit if row.startswith("effect_target:")]
            exact_order = (
                explicit[0].startswith("authority:")
                and explicit[1].startswith("episode:")
                and any(row.startswith("inverse_ledger:") for row in explicit)
                and bool(target_rows)
                and target_rows == sorted(target_rows)
                and explicit.index(target_rows[0]) > max((index for index, row in enumerate(explicit) if row.startswith("inverse_ledger:")), default=-1)
            )
        lock_rules[cell] = {"ok": exact_order, "evidence_present": bool(explicit), "canonical_lock_class_order": exact_order}
    derive("retirement.lock_order_exact", ["W5-01a-two-generation-stale", "W5-01b-one-generation-stale", "W5-02c-partial-domain-mismatch"], True, lock_rules)

    # --- Lane C observation/admission/close/prefix evidence --------------------------------
    a = ev.get("W5-03a-inflight-share-drain", {})
    vd = a.get("variant_details") if isinstance(a.get("variant_details"), Mapping) else {}
    drain_rules = {}
    for name in ("commit_holder", "rollback_holder"):
        row = vd.get(name) if isinstance(vd.get(name), Mapping) else {}
        close = _get_nested(row, "post_drain_final_close.result", {}) or {}
        edge = _get_nested(row, "wait_edge.edge", {}) or {}
        scan = _get_nested(row, "seal_scan_rows.independent_auditor_scan", {}) or {}
        expected = 1 if name == "commit_holder" else 0
        drain_rules[name] = {
            "ok": _get_nested(row, "release_outcome.holder.holder_admitted") is True
            and edge.get("direct_overlap_claimed") is False
            and edge.get("attribution") in {"exact_single_row_tuple_wait_edge", "controlled_single_row_wait_edge_without_tuple_coordinate_visibility"}
            and _get_nested(scan, "inverse_snapshot.row_count") == expected
            and _get_nested(scan, "effect_snapshot.row_count") == expected
            and close.get("seal_write") is True,
            "attribution": edge.get("attribution"),
            "inverse_count": _get_nested(scan, "inverse_snapshot.row_count"),
            "effect_count": _get_nested(scan, "effect_snapshot.row_count"),
            "seal_write": close.get("seal_write"),
            "direct_overlap_claimed": edge.get("direct_overlap_claimed"),
        }
    derive("observation.inflight_landed_before_seal_exact", ["W5-03a-inflight-share-drain"], True, drain_rules)
    observer_rules["W5-03a-inflight-share-drain"] = {"ok": all(row["ok"] for row in drain_rules.values()), "commit_and_rollback_auditor_counts": {k: {"inverse": r["inverse_count"], "effect": r["effect_count"]} for k, r in drain_rules.items()}}

    b1 = ev.get("W5-03b1-retire-requested-root-gap-rejected", {})
    b2 = ev.get("W5-03b2-unloading-closed-absent-rejected", {})
    admission_rules = {
        "W5-03b1-retire-requested-root-gap-rejected": {
            "ok": _get_nested(b1, "reject_receipt.rejection_class") == "provider_retiring" and _get_nested(b1, "snapshot_fields.provider_lifecycle") == "Active" and _get_nested(b1, "snapshot_fields.retire_requested") is True and _get_nested(b1, "zero_write_delta.measured_zero") is True,
            "class": _get_nested(b1, "reject_receipt.rejection_class"),
            "zero": _get_nested(b1, "zero_write_delta.measured_zero"),
        },
        "W5-03b2-unloading-closed-absent-rejected": {
            "ok": all(_get_nested(b2, f"rejection_class.{variant}") == expected and _get_nested(b2, f"zero_write_delta.{variant}.measured_zero") is True for variant, expected in (("unloading", "provider_retiring"), ("closed", "provider_unavailable"), ("absent", "provider_unavailable"))),
            "classes": b2.get("rejection_class"),
            "zero": b2.get("zero_write_delta"),
        },
    }
    derive("observation.admission_fail_closed_exact", ["W5-03b1-retire-requested-root-gap-rejected", "W5-03b2-unloading-closed-absent-rejected"], True, admission_rules)

    c = ev.get("W5-03c-teardown-safe-along-pin", {})
    pin_rules = {
        "pin": {"ok": _get_nested(c, "positive_read.result_scope") == "pinned_pre_retirement_committed_view" and _get_nested(c, "positive_read.pinned_payload") != {"state": "post-flip", "generation": "C"} and _get_nested(c, "no_forward_append.independently_measured.measured_zero") is True and _get_nested(c, "negative_probes.measured_zero_write_delta.measured_zero") is True, "scope": _get_nested(c, "positive_read.result_scope"), "zero": _get_nested(c, "no_forward_append.independently_measured.measured_zero")}
    }
    derive("observation.teardown_safe_along_pin_exact", ["W5-03c-teardown-safe-along-pin"], True, pin_rules)

    append_rows = []
    for cell, e in (("W5-03b1", b1), ("W5-03b2", b2), ("W5-03c", c)):
        if cell == "W5-03b2":
            for variant in ("unloading", "closed", "absent"):
                if _get_nested(e, f"zero_write_delta.{variant}.measured_zero") is not True:
                    append_rows.append({"cell": cell, "variant": variant, "reason": "post-rejection write delta not measured zero"})
        elif cell == "W5-03c":
            if _get_nested(e, "no_forward_append.independently_measured.measured_zero") is not True:
                append_rows.append({"cell": cell, "reason": "pin read write delta not measured zero"})
        elif _get_nested(e, "zero_write_delta.measured_zero") is not True:
            append_rows.append({"cell": cell, "reason": "root rejection write delta not measured zero"})
    append_measurement_coverage = (
        isinstance(b1.get("zero_write_delta"), Mapping)
        and all(isinstance((b2.get("zero_write_delta") or {}).get(variant), Mapping) for variant in ("unloading", "closed", "absent"))
        and isinstance(_get_nested(c, "no_forward_append.independently_measured", None), Mapping)
        and isinstance(_get_nested(c, "negative_probes.measured_zero_write_delta", None), Mapping)
    )
    append_coverage = all(bool(cell) for cell in (b1, b2, c)) and append_measurement_coverage
    if append_coverage:
        _set_nested(facts, "observation.post_seal_forward_inverse_appends", append_rows)
    derivations["observation.post_seal_forward_inverse_appends"] = {"value": append_rows if append_coverage else "omitted_incomplete_coverage", "emitted": append_coverage, "coverage_complete": append_coverage, "source_cells": ["W5-03b1-retire-requested-root-gap-rejected", "W5-03b2-unloading-closed-absent-rejected", "W5-03c-teardown-safe-along-pin"], "derivation_version": FACT_DERIVATION_VERSION, "sufficient_evidence": append_coverage and not append_rows, "rules": {"independent_zero_measurements": {"ok": not append_rows, "rows": append_rows, "measurement_coverage": append_measurement_coverage}}}

    # --- Lane B compensation evidence -------------------------------------------------------
    cs01 = ev.get("W5-CS-01-intent-seal-defer", {})
    a02k = ev.get("W5-02k-first-seal-scan-defer-and-seal", {})
    a02k_rows = a02k.get("episode_state_guard") if isinstance(a02k.get("episode_state_guard"), list) else []
    a02k_active = next((row for row in a02k_rows if isinstance(row, Mapping) and row.get("variant") == "active_intent"), {})
    a02k_clean = next((row for row in a02k_rows if isinstance(row, Mapping) and row.get("variant") == "clean"), {})
    seal_rules = {
        "W5-02k-first-seal-scan-defer-and-seal": {
            "ok": a02k_active.get("outcome") == "DEFER_UNTIL_SEALED" and a02k_active.get("scan_rows") is not None and a02k_clean.get("outcome") == "INVERSE_CONSUMED" and a02k_clean.get("seal_write") is True and a02k_clean.get("scan_rows") is not None,
            "active": {"outcome": a02k_active.get("outcome"), "scan_present": a02k_active.get("scan_rows") is not None},
            "clean": {"outcome": a02k_clean.get("outcome"), "seal_write": a02k_clean.get("seal_write"), "scan_present": a02k_clean.get("scan_rows") is not None},
        },
        "W5-CS-01-intent-seal-defer": {
            "ok": _get_nested(cs01, "defer_or_planned.active_intent") == "DEFER_UNTIL_SEALED" and _get_nested(cs01, "variants_detail.active_intent.intent_row_count") == 0 and _get_nested(cs01, "defer_or_planned.clean") == "INTENT_PLANNED" and _get_nested(cs01, "variants_detail.clean.episode.inverse_intake_sealed") == "t" and _get_nested(cs01, "variants_detail.clean.intent_row_count") == 1,
            "active_outcome": _get_nested(cs01, "defer_or_planned.active_intent"),
            "clean_outcome": _get_nested(cs01, "defer_or_planned.clean"),
            "clean_sealed": _get_nested(cs01, "variants_detail.clean.episode.inverse_intake_sealed"),
        },
    }
    derive("retirement.seal_scan_exact", ["W5-02k-first-seal-scan-defer-and-seal", "W5-CS-01-intent-seal-defer"], True, seal_rules)

    cs03 = ev.get("W5-CS-03-control-fence-revalidation", {})
    cs10 = ev.get("W5-CS-10-pre-dispatch-crash-same-attempt", {})
    control_rules = {
        "W5-CS-01-intent-seal-defer": {"ok": seal_rules["W5-CS-01-intent-seal-defer"]["ok"], "active_outcome": seal_rules["W5-CS-01-intent-seal-defer"]["active_outcome"]},
        "W5-CS-03-control-fence-revalidation": {"ok": _get_nested(cs03, "control_tx_boundaries.valid_current_fence.independent_control_event_commit_evidence.measurement_status") == "measured" and _get_nested(cs03, "control_tx_boundaries.valid_current_fence.independent_control_event_commit_evidence.txid_ordering.claimed_before_dispatched") is True, "measurement": _get_nested(cs03, "control_tx_boundaries.valid_current_fence.independent_control_event_commit_evidence.measurement_status")},
        "W5-CS-10-pre-dispatch-crash-same-attempt": {"ok": _get_nested(cs10, "zero_new_dispatch.positive_crash_window.new_dispatched_event_count") == 0 and _get_nested(cs10, "zero_new_dispatch.positive_crash_window.compensation_intent_digest_equal") is True, "crash_window": _get_nested(cs10, "zero_new_dispatch.positive_crash_window")},
    }
    derive("compensation.control_tx_boundaries_exact", ["W5-CS-01-intent-seal-defer", "W5-CS-03-control-fence-revalidation", "W5-CS-10-pre-dispatch-crash-same-attempt"], True, control_rules)

    fence_rules = {
        "W5-CS-03-control-fence-revalidation": {"ok": _get_nested(cs03, "fence_validation.valid_dispatch") == "INTENT_DISPATCHED" and _get_nested(cs03, "fence_validation.mutated_input_hash") == "CONTROL_REVALIDATION_BLOCKED" and _get_nested(cs03, "fence_validation.stale_fence") == "CONTROL_REVALIDATION_BLOCKED", "validation": cs03.get("fence_validation")},
        "W5-CS-04-success-settle-atomic": {"ok": all((cs04.get("settle_revalidation") or {}).get(k) is True for k in ("ownership_ok", "fence_current", "identity_match")), "settle_revalidation": cs04.get("settle_revalidation")},
    }
    cs02 = ev.get("W5-CS-02-planned-duplicate-adopt-conflict", {})
    fence_rules["W5-CS-02-planned-duplicate-adopt-conflict"] = {
        "ok": _get_nested(cs02, "adopt_or_conflict.same_full_identity") == "ADOPT_EXISTING_INTENT"
        and _get_nested(cs02, "adopt_or_conflict.different_attempt_or_execution") == "INTENT_CONFLICT_BLOCKED"
        and _get_nested(cs02, "adopt_or_conflict.mismatched_input_hash") == "IDENTITY_MISMATCH_REJECTED"
        and _get_nested(cs02, "adopt_or_conflict.stale_fence") in {"STALE_FENCE_BLOCKED", "INTENT_CONFLICT_BLOCKED", "INVERSE_NOT_PENDING_BLOCKED"}
        and cs02.get("intent_row_count") == 1,
        "outcomes": cs02.get("adopt_or_conflict"),
        "intent_row_count": cs02.get("intent_row_count"),
    }
    cs07 = ev.get("W5-CS-07-unknown-reconcile-original", {})
    fence_rules["W5-CS-07-unknown-reconcile-original"] = {
        "ok": isinstance(cs07.get("reconcile_identity"), Mapping)
        and all(k in (cs07.get("reconcile_identity") or {}) and (cs07.get("reconcile_identity") or {}).get(k) == (cs07.get("spec") or {}).get(k) for k in ("execution_id", "idempotency_key", "input_hash", "fencing_token"))
        and _get_nested(cs07, "reconcile_tx.result.never_new_dispatch") is True
        and _get_nested(cs07, "dispatch_count_delta.reconcile_window") == 0,
        "identity": cs07.get("reconcile_identity"),
        "never_new_dispatch": _get_nested(cs07, "reconcile_tx.result.never_new_dispatch"),
        "reconcile_window": _get_nested(cs07, "dispatch_count_delta.reconcile_window"),
    }
    cs08 = ev.get("W5-CS-08-settle-response-lost-adopt", {})
    fence_rules["W5-CS-08-settle-response-lost-adopt"] = {
        "ok": _get_nested(cs08, "prior_settlement_evidence.first_settle_outcome") == "SUCCESS_SETTLED"
        and _get_nested(cs08, "adopt_receipt.direct_retry_outcome") == "ADOPT_PRIOR_SETTLEMENT"
        and _get_nested(cs08, "adopt_receipt.reconcile_outcome") == "ADOPT_PRIOR_SETTLEMENT"
        and _get_nested(cs08, "adopt_receipt.adopted_original_settlement") is True
        and cs08.get("before_counts") == cs08.get("after_counts")
        and bool(cs08.get("before_counts")),
        "outcome": _get_nested(cs08, "adopt_receipt.reconcile_outcome"),
        "adopted_original": _get_nested(cs08, "adopt_receipt.adopted_original_settlement"),
    }
    derive("compensation.identity_fence_revalidation_exact", ["W5-CS-02-planned-duplicate-adopt-conflict", "W5-CS-03-control-fence-revalidation", "W5-CS-04-success-settle-atomic", "W5-CS-07-unknown-reconcile-original", "W5-CS-08-settle-response-lost-adopt"], True, fence_rules)

    settle_rules = {"W5-CS-04-success-settle-atomic": dict(atomic_rules.get("W5-CS-04-success-settle-atomic", {"ok": False}))}
    cs05e = ev.get("W5-CS-05-conditional-rejected-no-consume", {})
    rows_zero = _zero_effect_rows(cs05e)
    no_consumed = cs05e.get("no_consumed") if isinstance(cs05e.get("no_consumed"), Mapping) else {}
    settle_rules["W5-CS-05-conditional-rejected-no-consume"] = {
        "ok": bool(rows_zero) and all(_digest_equal(row) for row in rows_zero) and bool(no_consumed) and all(row.get("ledger_status") == "pending" and row.get("consumed_receipt_id") is None for row in no_consumed.values() if isinstance(row, Mapping)),
        "zero_measurement_count": len(rows_zero),
        "no_consumed": no_consumed,
    }
    cs06e = ev.get("W5-CS-06-explicit-failure-zero-new", {})
    rows_zero = _zero_effect_rows(cs06e)
    settle_rules["W5-CS-06-explicit-failure-zero-new"] = {
        "ok": bool(rows_zero) and all(_digest_equal(row) for row in rows_zero) and (cs06e.get("ledger") or {}).get("status") == "pending" and (cs06e.get("ledger") or {}).get("consumed_receipt_id") is None and bool(cs06e.get("debt_block")),
        "zero_measurement_count": len(rows_zero),
        "ledger": cs06e.get("ledger"),
    }
    derive("compensation.external_settle_revalidation_exact", ["W5-CS-04-success-settle-atomic", "W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new"], True, settle_rules)

    cs09 = ev.get("W5-CS-09-degraded-audit-separated", {})
    degraded_row = cs09.get("degraded_row") if isinstance(cs09.get("degraded_row"), Mapping) else {}
    degraded_zero_rows = _zero_effect_rows(cs09)
    degraded_positive_separation = (
        degraded_row.get("projection_only") == "t"
        and degraded_row.get("evidence_origin") == "fixture_injected"
        and cs09.get("exact_consumed_count") == 0
        and (cs09.get("ledger") or {}).get("status") == "pending"
        and _get_nested(cs09, "close_tx.result.outcome") == "CLOSE_BLOCKED"
        and bool(degraded_zero_rows)
        and all(_digest_equal(row) for row in degraded_zero_rows)
    )
    degraded_ok = degraded_positive_separation
    derive("compensation.degraded_evidence_separate", ["W5-CS-09-degraded-audit-separated"], True, {"cs09": {"ok": degraded_ok, "projection_only": degraded_row.get("projection_only"), "origin": degraded_row.get("evidence_origin"), "exact_consumed_count": cs09.get("exact_consumed_count"), "ledger_status": (cs09.get("ledger") or {}).get("status"), "close_outcome": _get_nested(cs09, "close_tx.result.outcome"), "zero_measurement_count": len(degraded_zero_rows)}})
    degraded_coverage = bool(cs09) and isinstance(cs09.get("degraded_row"), Mapping) and isinstance(cs09.get("ledger"), Mapping) and isinstance(cs09.get("close_tx"), Mapping) and isinstance(cs09.get("exact_consumed_count"), int) and bool(degraded_zero_rows)
    if degraded_coverage:
        _set_nested(facts, "compensation.degraded_in_exact_prefix", False if degraded_positive_separation else True)
    derivations["compensation.degraded_in_exact_prefix"] = {"value": (False if degraded_positive_separation else True) if degraded_coverage else "omitted_incomplete_coverage", "emitted": degraded_coverage, "coverage_complete": degraded_coverage, "source_cells": ["W5-CS-09-degraded-audit-separated"], "derivation_version": FACT_DERIVATION_VERSION, "sufficient_evidence": degraded_coverage and degraded_positive_separation, "rules": {"positive_separation": {"ok": degraded_positive_separation, "degraded_row": degraded_row, "exact_consumed_count": cs09.get("exact_consumed_count"), "zero_measurement_count": len(degraded_zero_rows)}}}

    zero_cells = ("W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new", "W5-CS-07-unknown-reconcile-original", "W5-CS-08-settle-response-lost-adopt")
    zero_rows_by_cell = {cell: _zero_effect_rows(ev.get(cell, {})) for cell in zero_cells}
    zero_rows = [row for cell in zero_cells for row in zero_rows_by_cell[cell]]
    cs10 = ev.get("W5-CS-10-pre-dispatch-crash-same-attempt", {})
    def digest_equal(before: Any, after: Any, table: str) -> bool:
        return _get_nested(before, "row_digests." + table) is not None and _get_nested(before, "row_digests." + table) == _get_nested(after, "row_digests." + table)
    cs10_positive_zero = all(digest_equal(cs10.get("before_crash_auditor_snapshot"), cs10.get("crash_after_auditor_snapshot"), table) for table in ("effect_target", "inverse_ledger", "compensation_local_projection"))
    cs10_failure_zero = all(digest_equal(_get_nested(cs10, "revalidation_failure.before_crash_auditor_snapshot", {}), _get_nested(cs10, "revalidation_failure.after_failure_auditor_snapshot", {}), table) for table in ("effect_target", "inverse_ledger", "compensation_local_projection"))
    zero_effect_ok = bool(zero_rows) and all(_digest_equal(row) for row in zero_rows) and cs10_positive_zero and cs10_failure_zero
    zero_effect_coverage = all(bool(ev.get(cell)) and bool(zero_rows_by_cell[cell]) for cell in zero_cells) and bool(cs10) and isinstance(cs10.get("before_crash_auditor_snapshot"), Mapping) and isinstance(cs10.get("crash_after_auditor_snapshot"), Mapping) and isinstance(_get_nested(cs10, "revalidation_failure.before_crash_auditor_snapshot", None), Mapping) and isinstance(_get_nested(cs10, "revalidation_failure.after_failure_auditor_snapshot", None), Mapping)
    if zero_effect_coverage:
        _set_nested(facts, "compensation.new_effect_after_failure_or_unknown_count", 0 if zero_effect_ok else max(1, len(zero_rows)))
    derivations["compensation.new_effect_after_failure_or_unknown_count"] = {"value": (0 if zero_effect_ok else max(1, len(zero_rows))) if zero_effect_coverage else "omitted_incomplete_coverage", "emitted": zero_effect_coverage, "coverage_complete": zero_effect_coverage, "source_cells": ["W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new", "W5-CS-07-unknown-reconcile-original", "W5-CS-08-settle-response-lost-adopt", "W5-CS-10-pre-dispatch-crash-same-attempt"], "derivation_version": FACT_DERIVATION_VERSION, "sufficient_evidence": zero_effect_coverage and zero_effect_ok, "rules": {"independent_digest_equal": {"ok": zero_effect_ok, "measurement_count": len(zero_rows), "measurement_counts_by_cell": {cell: len(rows) for cell, rows in zero_rows_by_cell.items()}, "cs10_positive_zero": cs10_positive_zero, "cs10_failure_zero": cs10_failure_zero}}}

    dispatch_bad = []
    z10 = cs10.get("zero_new_dispatch") if isinstance(cs10.get("zero_new_dispatch"), Mapping) else {}
    dispatch_sources = ("W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new", "W5-CS-07-unknown-reconcile-original", "W5-CS-08-settle-response-lost-adopt")
    dispatch_measurements: dict[str, dict[str, int]] = {cell: {} for cell in dispatch_sources}

    def add_measurement(cell: str, label: str, value: Any) -> None:
        if isinstance(value, int):
            dispatch_measurements[cell][label] = value
            if value != 0:
                dispatch_bad.append({"cell": cell, "measurement": label, "new_dispatch_count": value})

    cs05e = ev.get("W5-CS-05-conditional-rejected-no-consume", {})
    for name, row in (cs05e.get("variants_detail") or {}).items():
        if isinstance(row, Mapping):
            add_measurement("W5-CS-05-conditional-rejected-no-consume", str(name) + ".settle", _get_nested(row, "settle_tx.result.new_dispatch_count"))
    add_measurement("W5-CS-06-explicit-failure-zero-new", "settle", _get_nested(ev.get("W5-CS-06-explicit-failure-zero-new", {}), "settle_tx.result.new_dispatch_count"))
    cs07e = ev.get("W5-CS-07-unknown-reconcile-original", {})
    for label in ("reconcile_window", "redispatch_probe_window", "sql_reconcile_new_dispatch_count"):
        add_measurement("W5-CS-07-unknown-reconcile-original", label, _get_nested(cs07e, "dispatch_count_delta." + label))
    cs08e = ev.get("W5-CS-08-settle-response-lost-adopt", {})
    add_measurement("W5-CS-08-settle-response-lost-adopt", "retry_settle", _get_nested(cs08e, "retry_settle_tx.result.new_dispatch_count"))
    add_measurement("W5-CS-08-settle-response-lost-adopt", "reconcile", _get_nested(cs08e, "reconcile_tx.result.new_dispatch_count"))
    if _get_nested(z10, "positive_crash_window.new_dispatched_event_count") != 0 or _get_nested(z10, "revalidation_failure_window.new_dispatched_event_count") != 0:
        dispatch_bad.append({"cell": "W5-CS-10-pre-dispatch-crash-same-attempt", "detail": z10})
    cs10_dispatch_measured = isinstance(_get_nested(z10, "positive_crash_window.new_dispatched_event_count"), int) and isinstance(_get_nested(z10, "revalidation_failure_window.new_dispatched_event_count"), int)
    expected_measurement_counts = {
        "W5-CS-05-conditional-rejected-no-consume": 2,
        "W5-CS-06-explicit-failure-zero-new": 1,
        "W5-CS-07-unknown-reconcile-original": 3,
        "W5-CS-08-settle-response-lost-adopt": 2,
    }
    dispatch_coverage = bool(cs10) and cs10_dispatch_measured and all(bool(ev.get(cell)) and len(dispatch_measurements[cell]) == expected_measurement_counts[cell] for cell in dispatch_sources)
    if dispatch_coverage:
        _set_nested(facts, "compensation.new_dispatch_after_failure_or_unknown_count", len(dispatch_bad))
    derivations["compensation.new_dispatch_after_failure_or_unknown_count"] = {"value": len(dispatch_bad) if dispatch_coverage else "omitted_incomplete_coverage", "emitted": dispatch_coverage, "coverage_complete": dispatch_coverage, "source_cells": ["W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new", "W5-CS-07-unknown-reconcile-original", "W5-CS-08-settle-response-lost-adopt", "W5-CS-10-pre-dispatch-crash-same-attempt"], "derivation_version": FACT_DERIVATION_VERSION, "sufficient_evidence": dispatch_coverage and not dispatch_bad, "rules": {"auditor_dispatch_rows_zero": {"ok": not dispatch_bad, "bad": dispatch_bad, "cs10_windows_measured": cs10_dispatch_measured, "measurements": dispatch_measurements, "expected_measurement_counts": expected_measurement_counts}}}

    debt_rules = {}
    for cell in ("W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new", "W5-CS-07-unknown-reconcile-original", "W5-CS-09-degraded-audit-separated"):
        e = ev.get(cell, {})
        attempts: list[Mapping[str, Any]] = []
        top = e.get("positional_suffix_attempt")
        if isinstance(top, Mapping):
            attempts.append(top)
        for row in (e.get("variants_detail") or {}).values():
            if isinstance(row, Mapping) and isinstance(row.get("positional_suffix_attempt"), Mapping):
                attempts.append(row["positional_suffix_attempt"])
        for row in (e.get("blocked_receipt") or {}).values():
            if isinstance(row, Mapping) and isinstance(row.get("positional_suffix_attempt"), Mapping):
                attempts.append(row["positional_suffix_attempt"])
        debt_rows_present = bool(e.get("debt")) or bool((e.get("debt_block") or {}).get("debt")) or any(isinstance(row, Mapping) and bool(row.get("debt")) for row in (e.get("variants_detail") or {}).values()) or bool((e.get("unknown_debt") or {}).get("debt"))
        close_blocked_present = _get_nested(e, "close_tx.result.outcome") == "CLOSE_BLOCKED" or any(isinstance(row, Mapping) and _get_nested(row, "close_tx.result.outcome") == "CLOSE_BLOCKED" for row in (e.get("variants_detail") or {}).values())
        # The CompensationSpan cells prove the physical suffix block; W5-03g
        # is the separate close-blocking source cell in the same hard assertion.
        debt_rules[cell] = {
            "ok": bool(attempts) and debt_rows_present and all(row.get("physically_constructed") is True and row.get("blocked") is True for row in attempts),
            "attempt_count": len(attempts),
            "physical": [row.get("physically_constructed") for row in attempts],
            "blocked": [row.get("blocked") for row in attempts],
            "debt_rows_present": debt_rows_present,
            "close_blocked_present": close_blocked_present,
            "debt_specific": [row.get("debt_specific_block_measured") for row in attempts],
        }
    g = ev.get("W5-03g-close-blocked-by-failure-or-debt", {})
    close_blocked = g.get("close_blocked") if isinstance(g.get("close_blocked"), Mapping) else {}
    debt_rules["W5-03g-close-blocked-by-failure-or-debt"] = {"ok": all((row or {}).get("blocked") is True and (row or {}).get("no_final_outcome") is True for row in close_blocked.values()) and len(close_blocked) == 4, "variant_count": len(close_blocked)}
    derive("compensation.debt_blocks_suffix_and_close", ["W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new", "W5-CS-07-unknown-reconcile-original", "W5-CS-09-degraded-audit-separated", "W5-03g-close-blocked-by-failure-or-debt"], True, debt_rules)

    # --- Close/prefix/auditor/observer ------------------------------------------------------
    d = ev.get("W5-03d-close-blocked-by-relied", {})
    eclose = ev.get("W5-03e-close-after-relied-clear", {})
    derive("close.relied_guard_exact", ["W5-03d-close-blocked-by-relied", "W5-03e-close-after-relied-clear"], True, {
        "W5-03d-close-blocked-by-relied": {"ok": _get_nested(d, "close_blocked_receipt.outcome") == "CLOSE_BLOCKED" and bool(d.get("relied_projection")), "outcome": _get_nested(d, "close_blocked_receipt.outcome")},
        "W5-03e-close-after-relied-clear": {"ok": _get_nested(eclose, "first_close_result.outcome") == "CLOSE_COMMITTED" and _get_nested(eclose, "second_close_result.outcome") == "ADOPT_FINAL_CLOSE" and _get_nested(eclose, "reread_digest.relied_count") == 0, "first": _get_nested(eclose, "first_close_result.outcome")},
    })
    h = ev.get("W5-03h-empty-ledger-close-seal-scan", {})
    derive("close.independent_tx_exact", ["W5-03e-close-after-relied-clear", "W5-03h-empty-ledger-close-seal-scan"], True, {
        "W5-03e-close-after-relied-clear": {"ok": write_surface_audit.get("audit_complete") is True and len(_independent_tx_sequences(write_surface_audit, "w5spike.w5ep_final_close", application="w5c_e_owner")) == 2 and _get_nested(eclose, "first_close_result.outcome") == "CLOSE_COMMITTED" and _get_nested(eclose, "second_close_result.outcome") == "ADOPT_FINAL_CLOSE", "independent_sequences": len(_independent_tx_sequences(write_surface_audit, "w5spike.w5ep_final_close", application="w5c_e_owner"))},
        "W5-03h-empty-ledger-close-seal-scan": {"ok": write_surface_audit.get("audit_complete") is True and len(_independent_tx_sequences(write_surface_audit, "w5spike.w5ep_final_close", application="w5c_h_owner")) == 2 and _get_nested(h, "variant_details.clean.close_result.outcome") == "CLOSE_COMMITTED" and _get_nested(h, "variant_details.active_intent.close_result.outcome") == "DEFER_UNTIL_SEALED", "independent_sequences": len(_independent_tx_sequences(write_surface_audit, "w5spike.w5ep_final_close", application="w5c_h_owner"))},
    })

    f = ev.get("W5-03f-ordinary-prefix-adversary", {})
    reliance = f.get("reliance_adversary") if isinstance(f.get("reliance_adversary"), Mapping) else {}
    prefix_coverage = bool(f) and isinstance(reliance, Mapping) and isinstance(reliance.get("mechanical_decision"), str) and "exposures" in reliance
    infer_value = False if reliance.get("mechanical_decision") == "cannot_rely" else True
    rely_value = infer_value
    if prefix_coverage:
        _set_nested(facts, "observation.can_infer_partial_prefix", infer_value)
        _set_nested(facts, "observation.can_rely_partial_prefix", rely_value)
    for key, value in (("observation.can_infer_partial_prefix", infer_value), ("observation.can_rely_partial_prefix", rely_value)):
        derivations[key] = {"value": value if prefix_coverage else "omitted_incomplete_coverage", "emitted": prefix_coverage, "coverage_complete": prefix_coverage, "source_cells": ["W5-03f-ordinary-prefix-adversary"], "derivation_version": FACT_DERIVATION_VERSION, "sufficient_evidence": prefix_coverage and value is False, "rules": {"ordinary_visible_adversary": {"ok": reliance.get("mechanical_decision") == "cannot_rely", "decision": reliance.get("mechanical_decision"), "exposures": reliance.get("exposures")}}}
    auditor_points = f.get("auditor_positive_control") or []
    auditor_ok = len(auditor_points) >= 2 and all(point.get("digest") for point in auditor_points if isinstance(point, Mapping)) and all(point.get("progress_row_count", 0) >= 1 for point in auditor_points if isinstance(point, Mapping))
    derive("observation.auditor_projection_exact", ["W5-03f-ordinary-prefix-adversary"], True, {"prefix": {"ok": auditor_ok, "point_count": len(auditor_points)}})

    derive("observer.post_commit_exact", ["W5-01c-positive-current-owner", "W5-02d-positive-exact-reclaim", "W5-02e-ordinary-inverse-error", "W5-03a-inflight-share-drain"], True, observer_rules)

    # --- write-surface closure and environment ---------------------------------------------
    ws = write_surface_audit if isinstance(write_surface_audit, Mapping) else {}
    for key in ("unauthorized_committed_rows", "unapproved_write_surfaces", "unexplained_committed_rows"):
        audit_complete = ws.get("audit_complete") is True
        raw_value = ws.get(key)
        emitted = audit_complete and isinstance(raw_value, list)
        if emitted:
            _set_nested(facts, "write_surfaces." + key, list(raw_value))
        derivations["write_surfaces." + key] = {
            "value": list(raw_value) if emitted and isinstance(raw_value, list) else "omitted_incomplete_coverage",
            "emitted": emitted,
            "coverage_complete": audit_complete,
            "source_cells": ["gate-owned write-surface audit"],
            "derivation_version": FACT_DERIVATION_VERSION,
            "sufficient_evidence": emitted,
            "rules": {"connection_coverage_complete": {"ok": audit_complete, "limitations": ws.get("limitations", [])}},
        }

    if environment:
        facts["environment"] = dict(environment)

    return {
        "derivation_version": FACT_DERIVATION_VERSION,
        "facts": facts,
        "derivations": derivations,
        "source_cell_refs": {key: row["source_cells"] for key, row in derivations.items()},
    }
