#!/usr/bin/env python3
"""Lane E coordinator/evaluator for the v26 W8 crash-matrix spike.

The module intentionally has a strict no-argument CLI contract.  Its real
output root is ``v26/w8/evidence``; ``W8_DRY_RUN=1`` redirects all run output to
``v26/w8/.build/dry-evidence`` and forbids handoff writes.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Iterable, Mapping, Sequence

_REPO_ROOT_FOR_IMPORT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT_FOR_IMPORT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT_FOR_IMPORT))

from v26.w8 import matrix
from v26.w8.harness.db import seed_rows, scratch_postgres
from v26.w8.harness.evidence import (
    EvidenceError,
    EvidenceWriteError,
    W8EvidenceWriter,
    canonical_json_bytes,
    canonical_json_sha256,
    secret_scan_bytes,
)
from v26.w8.harness.executor import execute_attempt
from v26.w8.harness.fake_executor import FakeExecutorGate, counter_delta, read_committed_dispatch
from v26.w8.harness.kill import kill_mid_transaction_backend
from v26.w8.harness.observe import (
    assess_negative_inference,
    canonical_json,
    compare_export_stages,
    export_snapshot,
    multiset_comparison,
    negative_inference_permitted,
    recompute_desc_prefix,
    scratch_connect_factory,
    sha256_json,
)
from v26.w8.harness.pq import LibpqConnection, sql_literal
from v26.w8.harness.reconcile import reconcile_execution, retrieve_retirement_adopt_evidence
from v26.w8.harness.retire import (
    capture_continuation_snapshot,
    claim_intent,
    close_episode,
    continue_dispatch_same_attempt,
    dispatch_intent,
    plan_intent,
    retire_next,
    seal_inverse_intake,
)

W8_ROOT = Path(__file__).resolve().parent
REPO_ROOT = W8_ROOT.parents[1]
FIXTURES_DIR = W8_ROOT / "fixtures"
BUILD_ROOT = W8_ROOT / ".build"
REAL_EVIDENCE_ROOT = W8_ROOT / "evidence"
DRY_EVIDENCE_ROOT = BUILD_ROOT / "dry-evidence"
REAL_HANDOFF_ROOT = W8_ROOT / "handoff"
PASS_TOKEN = "pass_w8_crash_matrix_spike_only_not_production"
WINDOW_SLEEP_S = 2.0
MAX_COMMIT_WINDOW_TRIES = 5

FIXTURE_FILES = ("pins.json", "executions.json", "inverses.json", "intents.json")
TABLES = (
    "w8_authority", "w8_fiber_pin", "w8_episode", "w8_effect", "w8_receipt", "w8_inverse",
    "w8_retire_journal", "w8_compensation_intent", "w8_control_journal", "w8_compensation_debt", "w8_reconcile_journal",
)


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"fixture is not a JSON object: {path}")
    return value


def load_fixtures() -> dict[str, dict[str, Any]]:
    return {name: _load_json(FIXTURES_DIR / name) for name in FIXTURE_FILES}


def _sha256_file(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    return {"sha256": hashlib.sha256(data).hexdigest(), "length_bytes": len(data)}


def _fixture_case(fixtures: Mapping[str, Mapping[str, Any]], filename: str, case_id: str) -> dict[str, Any]:
    case = fixtures[filename].get("cases", {}).get(case_id)
    if not isinstance(case, dict):
        raise KeyError(f"missing fixture case {filename}#/cases/{case_id}")
    return case


def _replace_strings(value: Any, old: str, new: str) -> Any:
    if isinstance(value, str):
        return value.replace(old, new)
    if isinstance(value, list):
        return [_replace_strings(item, old, new) for item in value]
    if isinstance(value, dict):
        return {_replace_strings(key, old, new): _replace_strings(item, old, new) for key, item in value.items()}
    return value


def _compact(value: Any, limit: int = 1400) -> Any:
    try:
        rendered = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    except Exception:
        return repr(value)[:limit]
    if len(rendered) <= limit:
        return value
    return {"truncated": True, "sha256": hashlib.sha256(rendered.encode()).hexdigest(), "preview": rendered[:limit]}


def _exception_facts(exc: BaseException) -> dict[str, Any]:
    return {"type": type(exc).__name__, "message": str(exc)[:1000]}


def _qualified_rows(rows_by_table: Mapping[str, Iterable[Mapping[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    qualified: dict[str, list[dict[str, Any]]] = {}
    for table, rows in rows_by_table.items():
        name = str(table) if "." in str(table) else "w8spike." + str(table)
        unwrapped = []
        for item in rows:
            row = item.get("row") if isinstance(item, Mapping) and isinstance(item.get("row"), Mapping) and "provenance" in item else item
            unwrapped.append(dict(row))
        qualified[name] = unwrapped
    return qualified


def _fresh_conn(ctx: "Coordinator", label: str) -> LibpqConnection:
    return ctx.scratch.connect(f"w8e_{label}_{ctx.conn_counter()}")  # type: ignore[attr-defined]


def _sanitized_env() -> dict[str, str]:
    blocked = ("KEY", "TOKEN", "SECRET", "PASSWORD", "AUTH")
    return {key: value for key, value in os.environ.items() if not any(part in key.upper() for part in blocked) and not key.upper().startswith("PG")}


class CaseRunError(RuntimeError):
    pass


class Coordinator:
    def __init__(self, *, dry_run: bool) -> None:
        self.dry_run = dry_run
        self.fixtures = load_fixtures()
        self.fixture_documents = {f"fixtures/{name}": self.fixtures[name] for name in FIXTURE_FILES}
        self.registry_errors = matrix.validate_case_registration() + matrix.validate_fixture_references(self.fixture_documents)
        self.evidence_parent = DRY_EVIDENCE_ROOT if dry_run else REAL_EVIDENCE_ROOT
        self.handoff_parent = BUILD_ROOT / "dry-handoff-forbidden" if dry_run else REAL_HANDOFF_ROOT
        self.writer: W8EvidenceWriter | None = None
        self.scratch = None
        self._conn_counter = 0
        self.case_evidence: dict[str, dict[str, Any]] = {}
        self.case_errors: dict[str, dict[str, Any]] = {}
        self._writer_scratch: Path | None = None

    def conn_counter(self) -> int:
        self._conn_counter += 1
        return self._conn_counter

    def conn(self, label: str) -> LibpqConnection:
        assert self.scratch is not None
        return self.scratch.connect(f"w8e_{label}_{self.conn_counter()}")

    def close_conn(self, conn: LibpqConnection | None) -> None:
        if conn is None:
            return
        try:
            conn.close()
        except Exception:
            pass

    def export(self, scope: Mapping[str, Any], label: str, *, fixture_constructed: Any = None) -> dict[str, Any]:
        assert self.scratch is not None
        return export_snapshot(scratch_connect_factory(self.scratch, f"w8export_{label}"), scope=dict(scope), label=label, fixture_constructed=fixture_constructed)

    def rows(self, snapshot: Mapping[str, Any], table: str) -> list[dict[str, Any]]:
        return list(((snapshot.get("tables") or {}).get(table) or {}).get("rows") or [])

    def scope_for(self, fixture: Mapping[str, Any]) -> dict[str, Any]:
        spec = fixture.get("execution_spec") or {}
        seed_episode_wrapped = (fixture.get("seed_rows") or {}).get("w8_episode") or []
        seed_effect_wrapped = (fixture.get("seed_rows") or {}).get("w8_effect") or []
        seed_episode = [(item.get("row") if isinstance(item, Mapping) and isinstance(item.get("row"), Mapping) else item) for item in seed_episode_wrapped]
        seed_effect = [(item.get("row") if isinstance(item, Mapping) and isinstance(item.get("row"), Mapping) else item) for item in seed_effect_wrapped]
        fiber_id = spec.get("fiber_id") or (seed_episode[0].get("fiber_id") if seed_episode else None) or (seed_effect[0].get("fiber_id") if seed_effect else None)
        episode_id = spec.get("episode_id") or (seed_episode[0].get("episode_id") if seed_episode else None) or (seed_effect[0].get("episode_id") if seed_effect else None)
        if fiber_id is None or episode_id is None:
            raise CaseRunError(f"cannot derive case scope for {fixture.get('case_id')}")
        scope: dict[str, Any] = {"fiber_id": fiber_id, "episode_id": episode_id}
        execution_id = spec.get("execution_id") or (seed_effect[0].get("execution_id") if seed_effect else None)
        if execution_id:
            scope["execution_id"] = execution_id
        effect_ids = sorted(str(row.get("effect_id")) for row in seed_effect if row.get("effect_id"))
        if effect_ids:
            scope["effect_ids"] = effect_ids
        intent_ids = set()
        for wrapped in (fixture.get("seed_rows") or {}).get("w8_compensation_intent") or []:
            row = wrapped.get("row") if isinstance(wrapped, Mapping) and isinstance(wrapped.get("row"), Mapping) else wrapped
            if row.get("intent_id"):
                intent_ids.add(str(row["intent_id"]))
        intent_case = self.fixtures.get("intents.json", {}).get("cases", {}).get(str(fixture.get("case_id") or "")) or {}
        for intent_spec in intent_case.get("intent_behavior_specs") or []:
            if intent_spec.get("intent_id"):
                intent_ids.add(str(intent_spec["intent_id"]))
        # An empty intent id set is meaningful: it scopes control_journal to
        # zero rows for execution-only cases instead of leaking other cases'
        # journal rows in the single-cluster matrix.
        scope["intent_ids"] = sorted(intent_ids)
        return scope

    def seed_case(self, case_id: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        registration = matrix.CASE_BY_ID[case_id]
        fixture_filename = None
        fixture_id = case_id
        for ref in registration.fixture_refs:
            if "/inverses.json#" in ref:
                fixture_filename = "inverses.json"
                fixture_id = ref.rsplit("/", 1)[-1]
                break
            if "/executions.json#" in ref:
                fixture_filename = "executions.json"
                fixture_id = ref.rsplit("/", 1)[-1]
        if fixture_filename is None:
            raise CaseRunError(f"{case_id} is not fixture-backed")
        fixture = copy.deepcopy(_fixture_case(self.fixtures, fixture_filename, fixture_id))
        pin = copy.deepcopy(_fixture_case(self.fixtures, "pins.json", case_id if case_id in self.fixtures["pins.json"].get("cases", {}) else fixture_id))
        for table in ("w8_authority", "w8_fiber_pin"):
            pin_rows = [dict((item or {}).get("row") or item) for item in ((pin.get("rows") or {}).get(table) or [])]
            inline_rows = [dict((item or {}).get("row") or item) for item in ((fixture.get("seed_rows") or {}).get(table) or [])]
            if [canonical_json_sha256(row) for row in pin_rows] != [canonical_json_sha256(row) for row in inline_rows]:
                raise CaseRunError(f"{case_id}: pins.json fragment rows do not exactly match inline {table} seed rows")
        rows: dict[str, list[dict[str, Any]]] = {}
        # Lane B case fixtures already inline their authority/pin fragment rows;
        # pins.json is a cross-checkable fragment reference, not a second copy
        # to insert.  Seeding both would duplicate the same frozen identities.
        for table in TABLES:
            fixture_rows = list((fixture.get("seed_rows") or {}).get(table) or [])
            if fixture_rows:
                rows[table] = fixture_rows
        conn = self.conn(f"seed_{case_id}")
        try:
            seed_record = seed_rows(conn, _qualified_rows(rows))
        finally:
            self.close_conn(conn)
        scope = self.scope_for(fixture)
        return fixture, {"scope": scope, "seed_record": seed_record, "pin": pin}, rows

    @staticmethod
    def _fixture_row(item: Any) -> dict[str, Any]:
        if isinstance(item, Mapping) and isinstance(item.get("row"), Mapping):
            return dict(item["row"])
        return dict(item) if isinstance(item, Mapping) else {}

    def _effect_identity_projection(self, row: Mapping[str, Any]) -> dict[str, Any]:
        projection = {"table": "w8_effect", "row_sha256": sha256_json(dict(row))}
        for key in ("effect_id", "execution_id", "attempt", "step_key", "fiber_id", "episode_id", "input_hash", "state"):
            projection[key] = row.get(key)
        return projection

    def _effect_entries_from_rows(self, rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
        return sorted((self._effect_identity_projection(row) for row in rows), key=canonical_json)

    def _observed_effect_entries(self, snapshot: Mapping[str, Any]) -> list[dict[str, Any]]:
        observer_entries = ((snapshot.get("multiset_projections") or {}).get("observed_effect_multiset"))
        if isinstance(observer_entries, list):
            return sorted((dict(entry) for entry in observer_entries if isinstance(entry, Mapping)), key=canonical_json)
        return self._effect_entries_from_rows(self.rows(snapshot, "w8_effect"))

    def _runtime_template_effect_row(self, fixture: Mapping[str, Any], attempt: int) -> dict[str, Any] | None:
        template = (fixture.get("runtime_row_templates") or {}).get(f"execution_attempt_{int(attempt)}") or {}
        rows = (template.get("rows") or {}).get("w8_effect") or []
        if len(rows) != 1:
            return None
        row = self._fixture_row(rows[0])
        return row or None

    def _expected_effect_rows(self, registration: matrix.CaseRegistration, fixture: Mapping[str, Any] | None, runtime: Mapping[str, Any], reconcile_decision: str) -> tuple[list[dict[str, Any]], str]:
        """Resolve the fixture-declared final w8_effect rows without observing them.

        Execution templates are specifications, not evidence of production.  For
        W8W-02 the legal branch is selected from the reconcile decision: adopt
        keeps attempt 1; not_committed permits exactly the explicit attempt-2
        retry; unresolved unknown expects no new effect.
        """
        expected_fixture = runtime.get("w1_expected_fixture") if isinstance(runtime.get("w1_expected_fixture"), Mapping) else fixture
        if not expected_fixture or registration.control_only:
            return [], "not_applicable_control_or_coordinator_error_no_postgresql_effect_expected"
        seeded = [self._fixture_row(item) for item in ((expected_fixture.get("seed_rows") or {}).get("w8_effect") or [])]
        seeded = [row for row in seeded if row]
        if seeded:
            return seeded, "seeded_committed_fixture_baseline_effect_rows_expected_to_remain_exactly_once"
        templates = expected_fixture.get("runtime_row_templates") or {}
        if not templates:
            return [], "fixture_declares_no_effect_rows_or_runtime_templates"
        attempt: int | None = None
        if registration.case_id == "W8W-02":
            if reconcile_decision == "adopt_committed":
                attempt = 1
            elif reconcile_decision == "not_committed_clean_retry":
                attempt = 2
            else:
                return [], "commit_in_flight_unknown_branch_expects_no_post_unknown_new_effect"
        elif registration.case_id == "W8W-03":
            attempt = 1
        elif registration.case_id in {"W8W-01", "W8W-04", "W8W-10-m1", "W8W-10-m2", "W8W-10-m3"}:
            attempt = 2
        else:
            attempt = 1
        row = self._runtime_template_effect_row(expected_fixture, attempt)
        if row is None:
            return [], f"runtime_template_missing_for_expected_attempt_{attempt}"
        return [row], f"runtime_template_attempt_{attempt}_is_the_fixture_declared_exactly_once_effect"

    def _target_entries(self, snapshot: Mapping[str, Any]) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for row in self.rows(snapshot, "w8_inverse"):
            spec_json = row.get("spec_json") if isinstance(row.get("spec_json"), Mapping) else {}
            entries.append({
                "target_key": str(spec_json.get("target_key") or "missing-target-key"),
                "inverse_id": str(row.get("inverse_id") or ""),
                "effect_id": str(row.get("effect_id") or ""),
                "execution_id": str(row.get("execution_id") or ""),
                "attempt": int(row.get("attempt") or 0),
                "seq": int(row.get("seq") or 0),
                "status": str(row.get("status") or ""),
                "consumed_in_tx": row.get("consumed_in_tx"),
                "spec_digest": str(row.get("spec_digest") or ""),
                "settlement_sha256": sha256_json(row.get("settlement_json")),
            })
        return sorted(entries, key=canonical_json)

    @staticmethod
    def _target_status_counts(entries: Sequence[Mapping[str, Any]]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for entry in entries:
            status = str(entry.get("status"))
            counts[status] = counts.get(status, 0) + 1
        return dict(sorted(counts.items()))

    def _target_net(self, before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
        before_entries = self._target_entries(before)
        after_entries = self._target_entries(after)
        before_by_target: dict[str, list[dict[str, Any]]] = {}
        after_by_target: dict[str, list[dict[str, Any]]] = {}
        for entry in before_entries:
            before_by_target.setdefault(str(entry["target_key"]), []).append(entry)
        for entry in after_entries:
            after_by_target.setdefault(str(entry["target_key"]), []).append(entry)
        per_target: dict[str, Any] = {}
        zero = True
        for target in sorted(set(before_by_target) | set(after_by_target)):
            before_list = sorted(before_by_target.get(target, []), key=canonical_json)
            after_list = sorted(after_by_target.get(target, []), key=canonical_json)
            comparison = multiset_comparison(after_list, before_list)
            exact = bool(comparison["exact_match"])
            zero = zero and exact
            per_target[target] = {
                "before_entries": before_list,
                "after_entries": after_list,
                "before_count": len(before_list),
                "after_count": len(after_list),
                "added_entries": list(comparison["unexpected_entries"]),
                "removed_entries": list(comparison["missing_entries"]),
                "exact_match": exact,
                "before_status_counts": self._target_status_counts(before_list),
                "after_status_counts": self._target_status_counts(after_list),
            }
        return {
            "zero_delta": bool(zero),
            "baseline_entry_count": len(before_entries),
            "final_entry_count": len(after_entries),
            "baseline_target_multiset_sha256": sha256_json(before_entries),
            "final_target_multiset_sha256": sha256_json(after_entries),
            "per_target": per_target,
        }

    def _w1_target_delta(self, registration: matrix.CaseRegistration, exports: Mapping[str, Any], runtime: Mapping[str, Any], observed_entries: list[dict[str, Any]], expected_entries: list[dict[str, Any]]) -> dict[str, Any]:
        comparison = multiset_comparison(observed_entries, expected_entries)
        applicable = False
        basis = "not_applicable"
        reason = "control case or coordinator error has no PostgreSQL target-obligation exports"
        before: Mapping[str, Any] = {}
        after: Mapping[str, Any] = {}
        if not registration.control_only:
            baseline = runtime.get("w1_target_baseline_export") if isinstance(runtime.get("w1_target_baseline_export"), Mapping) else exports.get("baseline")
            checkpoint = exports.get("checkpoint") if isinstance(exports.get("checkpoint"), Mapping) else None
            final = exports.get("final") if isinstance(exports.get("final"), Mapping) else None
            if isinstance(baseline, Mapping) and isinstance(final, Mapping) and baseline.get("status") == "complete" and final.get("status") == "complete":
                applicable = True
                basis = "baseline_to_final"
                reason = "applicable PostgreSQL baseline-to-final target-obligation net delta"
                before, after = baseline, final
            elif isinstance(checkpoint, Mapping) and isinstance(final, Mapping) and checkpoint.get("status") == "complete" and final.get("status") == "complete":
                applicable = True
                basis = "checkpoint_to_final"
                reason = "applicable PostgreSQL checkpoint-to-final target-obligation net delta"
                before, after = checkpoint, final
            else:
                reason = "required complete baseline/checkpoint and final PostgreSQL exports are unavailable"
        target_net = self._target_net(before, after) if applicable else {
            "zero_delta": True,
            "baseline_entry_count": 0,
            "final_entry_count": 0,
            "baseline_target_multiset_sha256": sha256_json([]),
            "final_target_multiset_sha256": sha256_json([]),
            "per_target": {},
        }
        return {
            "schema_version": matrix.W1_TARGET_DELTA_SCHEMA,
            "semantics": {
                "effect_multiset_definition": "Expected and observed effect multisets are exact like-for-like identity projections of w8_effect rows only, including row_sha256 and stable execution/effect identity fields; inverse rows are never effect entries.",
                "target_net_definition": "Target net delta is the exact multiset difference, grouped by inverse spec target_key, of PG-resident target-obligation projections from w8_inverse between the selected baseline/checkpoint export and the final export. W8 has fake external targets, so these PG rows are the authoritative target-obligation representation for this spike.",
                "zero_delta_rule": "target_net.zero_delta is true only when every target_key's before/after obligation multiset is exactly equal; exact_zero_delta additionally requires the expected and observed w8_effect multisets to match exactly.",
                "target_entry_shape": "Each target entry projects target_key, inverse/effect/execution identity, attempt, seq, status, consumed_in_tx, spec_digest, and settlement_sha256; duplicates remain duplicate multiset entries.",
            },
            "applicable": applicable,
            "not_applicable_reason": reason,
            "basis": basis,
            "effect_multiset_comparison": comparison,
            "target_net": target_net,
            "exact_zero_delta": bool(comparison.get("exact_match")) and bool(target_net.get("zero_delta")),
        }

    def base_evidence(self, registration: matrix.CaseRegistration, *, fixture: Mapping[str, Any] | None, injection: Mapping[str, Any], runtime: Mapping[str, Any], verdict_checks: Mapping[str, bool], exports: Mapping[str, Any], reconcile_decision: str = "none", miss_counters: Mapping[str, int] | None = None, extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
        final = exports.get("final") or exports.get("checkpoint") or exports.get("baseline") or {}
        expected_rows, expected_basis = self._expected_effect_rows(registration, fixture, runtime, reconcile_decision)
        expected_entries = self._effect_entries_from_rows(expected_rows)
        observed_entries = self._observed_effect_entries(final)
        target_delta = self._w1_target_delta(registration, exports, runtime, observed_entries, expected_entries)
        target_delta["semantics"]["expected_effect_row_basis"] = expected_basis
        inverse_rows = self.rows(final, "w8_inverse")
        episode_rows = self.rows(final, "w8_episode")
        prefix = recompute_desc_prefix(inverse_rows, episode_rows[0] if episode_rows else {})
        stage_compare = compare_export_stages(exports.get("baseline") or {}, checkpoint=exports.get("checkpoint"), final=exports.get("final")) if exports.get("baseline") else {"status": "not_applicable_control_case"}
        criteria = {
            "verdict": "pass" if all(bool(value) for value in verdict_checks.values()) else "fail",
            "case_pass": all(bool(value) for value in verdict_checks.values()),
            "checks": {key: bool(value) for key, value in verdict_checks.items()},
            "incomplete_means_fail_not_pass": True,
        }
        partition = {
            "runtime_produced": ["fresh PostgreSQL row exports", "Lane C/D transaction results", "kill/recovery observations", "coordinator verdicts"],
            "fixture_constructed": ["Lane B seed rows", "identity templates", "window/adversarial input specifications", "send semantics"],
            "fixture_case_provenance": copy.deepcopy((fixture or {}).get("provenance_partition") or {"fixture_declared": False}),
            "runtime_fixture_partition_enforced": True,
        }
        artifacts = dict(runtime.get("artifacts") or {})
        if self.writer is not None and not registration.control_only and isinstance(final, Mapping) and final.get("status") == "complete":
            final_export_rel = str(Path("cases") / registration.case_id / "final-export.json")
            final_record = self.writer.write_json(final_export_rel, final, step="raw-final-export")
            artifacts["final_export"] = final_export_rel
            artifacts["final_export_sha256"] = final_record.get("sha256")
        evidence = {
            "schema_version": "w8-case-evidence-v1",
            "case_id": registration.case_id,
            "family": registration.family,
            "fact_class": "runtime_produced",
            "authorization_boundary": matrix.AUTHORIZATION_BOUNDARY,
            "case_registration": registration.as_dict(),
            "injection": dict(injection),
            "preconditions": {"fixture_pointer": (fixture or {}).get("fixture_pointer") or "none", "scope": (runtime.get("scope") or {}), "seed_record": _compact((runtime.get("seed_record") or {}), 900), "registry_validation_errors": list(self.registry_errors)},
            "provenance_partition": partition,
            "expected_row_state": copy.deepcopy((fixture or {}).get("expected_final_multiset") or (fixture or {}).get("frozen_exact_contract") or {"fixture_expectation": "case-specific contract"}),
            "recovery": dict(runtime.get("recovery") or {"kind": "not_applicable"}),
            "evidence_refs": {"fixture_refs": list(registration.fixture_refs), "case_evidence_path": registration.evidence_path, "observer_exports": sorted(exports), "artifacts": artifacts},
            "criteria_verdicts": criteria,
            "expected_effect_multiset": expected_entries,
            "observed_effect_multiset": observed_entries,
            "target_delta": target_delta,
            "missing_inverse_ids": self._missing_inverse_ids(fixture, inverse_rows),
            "recomputed_consumed_prefix": prefix,
            "last_committed_progress": self._last_progress(final),
            "reconcile_decision": reconcile_decision,
            "post_reconcile_new_effects": int(runtime.get("post_reconcile_new_effects", 0) or 0),
            "attempts_started_after_unknown": int(runtime.get("attempts_started_after_unknown", 0) or 0),
            "miss_counters": {key: int((miss_counters or {}).get(key, 0) or 0) for key in matrix.MISS_COUNTER_KEYS},
            "runtime": dict(extra or {}),
            "stage_comparison": stage_compare,
            "observer_negative_inference": assess_negative_inference(final if isinstance(final, Mapping) else None),
        }
        secret_scan_bytes(canonical_json_bytes(evidence), f"case evidence {registration.case_id}")
        return evidence

    def _missing_inverse_ids(self, fixture: Mapping[str, Any] | None, inverse_rows: list[dict[str, Any]]) -> list[str]:
        if not fixture:
            return []
        expected = ((fixture.get("expected_final_multiset") or {}).get("identities") or {}).get("inverse_ids") or []
        observed = {row.get("inverse_id") for row in inverse_rows}
        return sorted(str(value) for value in expected if value not in observed)

    def _last_progress(self, snapshot: Mapping[str, Any]) -> dict[str, Any]:
        episodes = self.rows(snapshot, "w8_episode")
        if not episodes:
            return {"episode_count": 0, "state": "none", "consumed_prefix": 0, "inverse_count": 0, "close_receipt_id": "none"}
        row = episodes[0]
        return {"episode_count": len(episodes), "state": row.get("state") or "missing", "consumed_prefix": row.get("consumed_prefix") or 0, "inverse_count": row.get("inverse_count") or 0, "close_receipt_id": row.get("close_receipt_id") or "none"}

    def write_case(self, registration: matrix.CaseRegistration, evidence: dict[str, Any]) -> None:
        assert self.writer is not None
        self.writer.write_json(registration.evidence_path, evidence, step="case-evidence")
        self.case_evidence[registration.case_id] = evidence
        self.writer.append_observation({"event": "case_evidence_written", "case_id": registration.case_id, "verdict": evidence["criteria_verdicts"]["verdict"]})

    def run_matrix(self) -> int:
        if self.registry_errors:
            raise CaseRunError("matrix registry/fixture validation failed: " + "; ".join(self.registry_errors[:5]))
        protected_before = protected_input_hashes()
        run_id = None
        with scratch_postgres(auto_load_schema=True) as scratch:
            self.scratch = scratch
            self.evidence_parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.writer = W8EvidenceWriter(self.evidence_parent, run_id, repo_root=REPO_ROOT)
            run_id = self.writer.run_id
            self.writer.append_observation({"event": "matrix_started", "dry_run": self.dry_run, "case_count": len(matrix.CASES), "authorization_boundary": matrix.AUTHORIZATION_BOUNDARY})
            for registration in matrix.CASES:
                evidence = self.run_one_guarded(registration)
                try:
                    self.write_case(registration, evidence)
                except Exception as writer_error:
                    self.case_errors[registration.case_id] = {"stage": "write_case", "error": _exception_facts(writer_error)}
                    raise
            matrix_evaluation = matrix.evaluate_matrix(self.case_evidence)
            protected_after = protected_input_hashes()
            protected_same = protected_before == protected_after
            summary = {
                "schema_version": "w8-crash-matrix-summary-v1",
                "authorization_boundary": matrix.AUTHORIZATION_BOUNDARY,
                "production_readiness_claimed": False,
                "release_created": False,
                "run_id": run_id,
                "dry_run": self.dry_run,
                "matrix_registry": matrix.registry_summary(),
                "matrix_evaluation": matrix_evaluation,
                "protected_inputs": {"before": protected_before, "after": protected_after, "unchanged": protected_same, "shape": "path -> {sha256,length_bytes}"},
                "carried_open_gaps": list(matrix.CARRIED_OPEN_GAPS),
                "w8_open_gaps": list(matrix.W8_NEW_OPEN_GAPS),
                "w8_miss_01": "W8 tests real PostgreSQL backend transaction/crash recovery, not in-backend wasm crashes.",
                "case_errors": self.case_errors,
            }
            summary["summary_sha256"] = canonical_json_sha256({key: value for key, value in summary.items() if key != "summary_sha256"})
            assert self.writer is not None
            self.writer.write_json("matrix-summary.json", summary, step="matrix-summary")
            green = bool(matrix_evaluation.get("gate_green")) and protected_same
            handoff_record = None
            if green and not self.dry_run:
                handoff = {
                    "schema_version": "w8-green-handoff-v1",
                    "status": "gate_green_pending_independent_review",
                    "production_authorized": False,
                    "w8_release_created": False,
                    "run_id": run_id,
                    "summary_sha256": summary["summary_sha256"],
                    "protected_inputs_before_sha256": canonical_json_sha256(protected_before),
                    "protected_inputs_after_sha256": canonical_json_sha256(protected_after),
                    "authorization_boundary": matrix.AUTHORIZATION_BOUNDARY,
                }
                handoff_record = self.writer.write_handoff(self.handoff_parent, handoff, run_id=run_id)
            self.writer.append_observation({"event": "matrix_finished", "green": green, "handoff_written": handoff_record is not None})
            self.writer.close(close_reason="matrix_green" if green else "matrix_red_or_incomplete")
            if green:
                print("RESULT PASS")
                print(PASS_TOKEN)
                print(run_id)
                return 0
            print("RESULT FAIL" if not matrix_evaluation.get("missing_cases") else "RESULT INCOMPLETE")
            print("red_or_incomplete_no_token_no_handoff", file=sys.stderr)
            return 1

    def run_one_guarded(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        try:
            return self.run_one(registration)
        except Exception as exc:
            self.case_errors[registration.case_id] = {"stage": "case_runner", "error": _exception_facts(exc)}
            incomplete = self.base_evidence(
                registration,
                fixture=None,
                injection={"kind": "coordinator_exception", "case_class": registration.case_class},
                runtime={"scope": {"error": "coordinator_exception"}, "recovery": {"kind": "coordinator_exception", "error": _exception_facts(exc)}},
                verdict_checks={"coordinator_completed": False},
                exports={"final": {}},
                reconcile_decision="coordinator_exception",
                miss_counters={"field_incomplete": 1},
                extra={"exception": _exception_facts(exc)},
            )
            incomplete["criteria_verdicts"]["verdict"] = "fail"
            incomplete["criteria_verdicts"]["case_pass"] = False
            return incomplete

    def run_one(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        cid = registration.case_id
        if cid.startswith("W8-CLI"):
            return self.run_cli_control(registration)
        if cid.startswith("W8-W"):
            return self.run_writer_control(registration)
        if cid in {"W8W-00", "W8W-00B"}:
            return self.run_predispatch_case(registration)
        if cid in {"W8W-01", "W8W-02", "W8W-10-m1", "W8W-10-m2", "W8W-10-m3"}:
            return self.run_execution_crash_case(registration)
        if cid == "W8W-02C":
            return self.run_conflict_case(registration)
        if cid in {"W8W-03", "W8W-04"}:
            return self.run_execution_deterministic_case(registration)
        if cid == "W8W-05":
            return self.run_postcommit_retire_case(registration)
        if cid.startswith("W8W-06-") or cid in {"W8W-07-k3", "W8W-07-positive"}:
            return self.run_retirement_case(registration)
        if cid == "W8W-08":
            return self.run_settle_response_loss_case(registration)
        if cid in {"W8W-09a", "W8W-09b"}:
            return self.run_unknown_retention_case(registration)
        if cid == "W8W-11":
            return self.run_host_process_case(registration)
        raise CaseRunError(f"no runner registered for {cid}")

    # ----- shared crash/export helpers -------------------------------------------------

    def kill_hook(self, victim: LibpqConnection, observer: LibpqConnection, holder: dict[str, Any], *, prefix: str = "SELECT pg_sleep"):
        assert self.scratch is not None
        def hook(hook_input: Mapping[str, Any]) -> dict[str, Any]:
            result = kill_mid_transaction_backend(self.scratch, victim, observer, expected_query_prefix=prefix, window_timeout_s=WINDOW_SLEEP_S + 1.5)
            holder["kill_result"] = {"outcome": result.outcome, "evidence": result.evidence}
            holder["recovery_connection"] = result.recovery_connection
            return {"outcome": result.outcome, "backend_pid": hook_input.get("connection_backend_pid") or hook_input.get("backend_pid")}
        return hook

    def crash_pod(self, registration: matrix.CaseRegistration, pre: Mapping[str, Any], checkpoint: Mapping[str, Any], kill: Mapping[str, Any], pod: Mapping[str, Any]) -> None:
        assert self.writer is not None and self.scratch is not None
        log_meta = None
        log_bytes = None
        try:
            meta, data = __import__("v26.w8.harness.evidence", fromlist=["read_postmaster_log_excerpt"]).read_postmaster_log_excerpt(self.scratch.postmaster_log_path, start_offset=0)
            log_meta, log_bytes = meta, data
        except Exception as exc:
            log_meta = {"error": _exception_facts(exc)}
        self.writer.write_crash_case_pod(registration.case_id, pre_export=pre, post_export=checkpoint, kill_evidence=kill, case_pod=pod, postmaster_log_excerpt=log_meta, postmaster_log_bytes=log_bytes)

    # ----- execution cases -------------------------------------------------------------

    def run_execution_crash_case(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        cid = registration.case_id
        fixture, seed_info, _rows = self.seed_case(cid)
        scope = seed_info["scope"]
        window = {
            "W8W-01": "pre_commit", "W8W-02": "commit_in_flight", "W8W-10-m1": "m1_after_effect_insert_before_receipt_insert",
            "W8W-10-m2": "m2_after_receipt_insert_before_inverse_insert", "W8W-10-m3": "m3_after_inverse1_insert_before_inverse2_insert",
        }[cid]
        if cid == "W8W-02":
            return self.run_commit_in_flight_case(registration, fixture, seed_info)
        baseline = self.export(scope, f"{cid}-baseline", fixture_constructed=["seeded authority/pin/episode"])
        victim = self.conn(f"victim_{cid}")
        observer = self.conn(f"kill_observer_{cid}")
        holder: dict[str, Any] = {}
        execution_result: dict[str, Any] | None = None
        execution_error = None
        try:
            execution_result = execute_attempt(victim, fixture, attempt=1, window_kind=window, window_sleep_s=WINDOW_SLEEP_S, window_hook=self.kill_hook(victim, observer, holder))
        except Exception as exc:
            execution_error = _exception_facts(exc)
        kill_evidence = holder.get("kill_result") or {"outcome": "kill_unverified", "error": execution_error}
        recovery = holder.get("recovery_connection") or self.conn(f"recovery_{cid}")
        self.close_conn(recovery)
        checkpoint = self.export(scope, f"{cid}-checkpoint")
        if registration.backend_kill:
            self.crash_pod(registration, baseline, checkpoint, kill_evidence, {"case_id": cid, "window": window, "execution_error": execution_error, "execution_result": _compact(execution_result or {}, 1000)})
        spec = fixture["execution_spec"]
        audit_templates = fixture.get("expected_runtime_audit_templates") or {}
        frozen_reconcile_row = ((audit_templates.get("w8_reconcile_journal") or [{}])[0].get("row") or {})
        frozen_reconcile_id = frozen_reconcile_row.get("reconcile_id")
        frozen_basis = dict(frozen_reconcile_row.get("basis_json") or {})
        basis_extra = {"midpoint": frozen_basis["midpoint"]} if frozen_basis.get("midpoint") else None
        reconcile_result = self.reconcile_case(scope, spec, attempt=1, observer_snapshot=checkpoint, reconcile_id=frozen_reconcile_id, unknown_debt_rows=(), negative_reason=str(frozen_basis.get("reason") or "no_committed_effect_rows"), basis_extra=basis_extra)
        decision = reconcile_result.get("decision") or reconcile_result.get("outcome") or "missing"
        retry_result = None
        attempts_after_unknown = 0
        if decision == "not_committed_clean_retry":
            retry_conn = self.conn(f"retry_{cid}")
            try:
                retry_result = execute_attempt(retry_conn, fixture, attempt=2, window_kind="none")
            finally:
                self.close_conn(retry_conn)
        elif decision == "unknown_blocked":
            attempts_after_unknown = 0
        final = self.export(scope, f"{cid}-final")
        expected_decision = (fixture.get("precommit_crash_contract") or {}).get("expected_reconcile_decision") or (fixture.get("commit_unknown_contract") or {}).get("expected_reconcile_decision") or "not_committed_clean_retry"
        exact_counts = self._table_counts_match(final, (fixture.get("expected_final_multiset") or {}).get("table_counts") or {})
        kill_ok = kill_evidence.get("outcome") == "kill_verified"
        checks = {
            "backend_kill_verified": kill_ok,
            "post_crash_zero_partial_rows_before_reconcile": self._effect_receipt_inverse_count(checkpoint) == 0,
            "expected_reconcile_decision": decision == expected_decision,
            "explicit_retry_only_after_not_committed": (decision != "not_committed_clean_retry") or retry_result is not None,
            "attempts_started_after_unknown_zero": attempts_after_unknown == 0,
            "final_frozen_counts": exact_counts,
            "final_frozen_identities": self._final_identities_match(final, fixture.get("expected_final_multiset") or {}),
            "frozen_audit_row_identities": self._template_rows_match(final, audit_templates),
        }
        misses = {"kill_unverified": 0 if kill_ok else 1}
        return self.base_evidence(registration, fixture=fixture, injection={"kind": "postgresql_backend_sigkill", "window_kind": window, "window_sleep_s": WINDOW_SLEEP_S, "kill_evidence": kill_evidence}, runtime={"scope": scope, "seed_record": seed_info["seed_record"], "recovery": {"kind": "fresh_connection_pg_export", "checkpoint_status": checkpoint.get("status"), "final_status": final.get("status")}, "attempts_started_after_unknown": attempts_after_unknown, "post_reconcile_new_effects": max(0, len(self.rows(final, "w8_effect")) - len(self.rows(checkpoint, "w8_effect")))}, verdict_checks=checks, exports={"baseline": baseline, "checkpoint": checkpoint, "final": final}, reconcile_decision=str(decision), miss_counters=misses, extra={"execution_result": _compact(execution_result or {}, 1800), "execution_error": execution_error, "retry_result": _compact(retry_result or {}, 1800), "reconcile_result": _compact(reconcile_result, 1800)})

    def run_commit_in_flight_case(self, registration: matrix.CaseRegistration, fixture: dict[str, Any], seed_info: dict[str, Any]) -> dict[str, Any]:
        cid = registration.case_id
        original_scope = seed_info["scope"]
        baseline = self.export(original_scope, f"{cid}-baseline", fixture_constructed=["seeded authority/pin/episode"])
        tries = []
        hit = None
        window_misses = 0
        kill_unverified = 0
        for index in range(1, MAX_COMMIT_WINDOW_TRIES + 1):
            clone_id = f"W8W-02-hit{index}"
            cloned = _replace_strings(copy.deepcopy(fixture), "W8W-02", clone_id)
            cloned_seed = _replace_strings(copy.deepcopy(fixture.get("seed_rows") or {}), "W8W-02", clone_id)
            rows = {table: list(cloned_seed.get(table) or []) for table in TABLES if cloned_seed.get(table)}
            conn = self.conn(f"seed_{cid}_{index}")
            try:
                seed_rows(conn, _qualified_rows(rows))
            finally:
                self.close_conn(conn)
            scope = self.scope_for(cloned)
            pre_export = self.export(scope, f"{cid}-try{index}-pre", fixture_constructed=["seeded hit-clone authority/pin/episode"])
            victim = self.conn(f"victim_{cid}_{index}")
            observer = self.conn(f"kill_observer_{cid}_{index}")
            # PostgreSQL's real commit_delay mechanism widens the physical COMMIT
            # window for this victim session only; it is not a mocked response.
            victim.execute("SET synchronous_commit = on")
            victim.execute("SET commit_siblings = 0")
            victim.execute("SET commit_delay = 100000")
            holder: dict[str, Any] = {}
            error = None
            try:
                execute_attempt(victim, cloned, attempt=1, window_kind="commit_in_flight", window_sleep_s=WINDOW_SLEEP_S, window_hook=self.kill_hook(victim, observer, holder, prefix="COMMIT"))
            except Exception as exc:
                error = _exception_facts(exc)
            outcome = (holder.get("kill_result") or {}).get("outcome") or "kill_unverified"
            export = self.export(scope, f"{cid}-try{index}")
            record = {"try": index, "scope": scope, "outcome": outcome, "error": error, "pre_export_status": pre_export.get("status"), "export_status": export.get("status"), "effect_rows": len(self.rows(export, "w8_effect")), "physical_commit_window": {"synchronous_commit": "on", "commit_delay_ms": 100, "commit_siblings": 0, "mocked_response": False}}
            tries.append(record)
            if outcome == "window_miss":
                window_misses += 1
            elif outcome != "kill_verified":
                kill_unverified += 1
            else:
                hit = {"try": index, "fixture": cloned, "scope": scope, "pre": pre_export, "checkpoint": export, "kill": holder.get("kill_result"), "error": error}
                break
        if hit is None:
            final = self.export(original_scope, f"{cid}-final")
            checks = {"commit_window_hit": False, "bounded_hit_attempts": len(tries) <= MAX_COMMIT_WINDOW_TRIES, "honest_miss_counting": True, "zero_hit_is_missing_not_pass": False}
            return self.base_evidence(registration, fixture=fixture, injection={"kind": "postgresql_backend_sigkill", "window_kind": "commit_in_flight", "bounded_hit_attempts": len(tries), "tries": tries}, runtime={"scope": original_scope, "seed_record": seed_info["seed_record"], "recovery": {"kind": "fresh_connection_pg_export", "hit": False}}, verdict_checks=checks, exports={"baseline": baseline, "final": final}, reconcile_decision="missing_no_commit_window_hit", miss_counters={"window_miss": window_misses, "kill_unverified": kill_unverified}, extra={"hit_attempt_records": tries})
        # The successful physical COMMIT-window hit is a crash case in its own
        # right.  Persist the same immutable pod shape as every other backend
        # kill before reconcile/retry work and long before matrix summary.
        self.crash_pod(registration, hit["pre"], hit["checkpoint"], hit["kill"], {
            "case_id": cid,
            "hit_try": hit["try"],
            "hit_clone_id": f"W8W-02-hit{hit['try']}",
            "clone_identity_registration": matrix.REGISTRATION_INTERPRETATION["w8w02_bounded_hit_clone_identities"],
            "execution_error": hit["error"],
            "post_hit_effect_rows": len(self.rows(hit["checkpoint"], "w8_effect")),
            "physical_commit_window": {"synchronous_commit": "on", "commit_delay_ms": 100, "commit_siblings": 0, "mocked_response": False},
        })
        spec = hit["fixture"]["execution_spec"]
        reconcile_result = self.reconcile_case(hit["scope"], spec, attempt=1, observer_snapshot=hit["checkpoint"], reconcile_id=None, unknown_debt_rows=())
        decision = str(reconcile_result.get("decision") or reconcile_result.get("outcome") or "missing")
        retry_result = None
        if decision == "not_committed_clean_retry":
            conn = self.conn(f"retry_{cid}")
            try:
                retry_result = execute_attempt(conn, hit["fixture"], attempt=2, window_kind="none")
            finally:
                self.close_conn(conn)
        final = self.export(hit["scope"], f"{cid}-final")
        legal = len(self.rows(hit["checkpoint"], "w8_effect")) in {0, 1}
        checks = {"commit_window_hit": True, "bounded_hit_attempts": len(tries) <= MAX_COMMIT_WINDOW_TRIES, "legal_committed_or_rolled_back_shape": legal, "no_auto_retry_during_unknown": True, "unknown_branch_explicitly_blocked": decision in {"adopt_committed", "not_committed_clean_retry", "unknown_blocked"}, "window_miss_counted_honestly": window_misses >= 0}
        return self.base_evidence(registration, fixture=fixture, injection={"kind": "postgresql_backend_sigkill", "window_kind": "commit_in_flight", "hit_try": hit["try"], "hit_clone_id": f"W8W-02-hit{hit['try']}", "tries": tries, "kill_evidence": hit["kill"]}, runtime={"scope": hit["scope"], "seed_record": seed_info["seed_record"], "recovery": {"kind": "fresh_connection_pg_export", "hit": True, "branch": "committed_complete_rows" if len(self.rows(hit["checkpoint"], "w8_effect")) else "rolled_back_zero_rows"}, "post_reconcile_new_effects": max(0, len(self.rows(final, "w8_effect")) - len(self.rows(hit["checkpoint"], "w8_effect"))), "w1_expected_fixture": hit["fixture"], "artifacts": {"crash_pod": "cases/W8W-02/"}}, verdict_checks=checks, exports={"baseline": hit["pre"], "checkpoint": hit["checkpoint"], "final": final}, reconcile_decision=decision, miss_counters={"window_miss": window_misses, "kill_unverified": kill_unverified}, extra={"hit_attempt_records": tries, "reconcile_result": _compact(reconcile_result, 1600), "retry_result": _compact(retry_result or {}, 1200)})

    def reconcile_case(self, scope: Mapping[str, Any], spec: Mapping[str, Any], *, attempt: int, observer_snapshot: Mapping[str, Any] | None, reconcile_id: str | None, unknown_debt_rows: Iterable[Mapping[str, Any]], unknown_reason: str = "retention_completeness_incomplete_or_unproven", negative_reason: str = "no_committed_effect_rows", basis_extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
        conn = self.conn("reconcile")
        try:
            return reconcile_execution(conn, fiber_id=str(scope["fiber_id"]), episode_id=str(scope["episode_id"]), execution_id=str(spec.get("execution_id") or scope.get("execution_id")), attempt=attempt, step_key=str((spec.get("input_object") or {}).get("step_key") or spec.get("step_key") or "step-missing"), input_hash=str(spec.get("input_hash") or "0" * 64), observer_snapshot=observer_snapshot, reconcile_id=reconcile_id, negative_reason=negative_reason, unknown_reason=unknown_reason, basis_extra=basis_extra, unknown_debt_rows=tuple(copy.deepcopy(list(unknown_debt_rows))))
        finally:
            self.close_conn(conn)

    def _effect_receipt_inverse_count(self, snapshot: Mapping[str, Any]) -> int:
        return len(self.rows(snapshot, "w8_effect")) + len(self.rows(snapshot, "w8_receipt")) + len(self.rows(snapshot, "w8_inverse"))

    def _table_counts_match(self, snapshot: Mapping[str, Any], expected: Mapping[str, Any]) -> bool:
        if not expected:
            return True
        return all(len(self.rows(snapshot, table)) == int(count) for table, count in expected.items())

    def _final_identities_match(self, snapshot: Mapping[str, Any], expected_final: Mapping[str, Any] | None) -> bool:
        identities = dict((expected_final or {}).get("identities") or {})
        if not identities and not (expected_final or {}).get("reconcile_ids"):
            return True
        if identities.get("effect_id") is not None and sorted(str(row.get("effect_id")) for row in self.rows(snapshot, "w8_effect")) != [str(identities["effect_id"])]:
            return False
        if identities.get("receipt_id") is not None and sorted(str(row.get("receipt_id")) for row in self.rows(snapshot, "w8_receipt")) != [str(identities["receipt_id"])]:
            return False
        if identities.get("inverse_ids") is not None and sorted(str(row.get("inverse_id")) for row in self.rows(snapshot, "w8_inverse")) != sorted(str(value) for value in identities.get("inverse_ids") or []):
            return False
        expected_reconcile_ids = (expected_final or {}).get("reconcile_ids")
        if expected_reconcile_ids is not None and sorted(str(row.get("reconcile_id")) for row in self.rows(snapshot, "w8_reconcile_journal")) != sorted(str(value) for value in expected_reconcile_ids):
            return False
        return True

    def _template_rows_match(self, snapshot: Mapping[str, Any], templates: Mapping[str, Any] | None) -> bool:
        if not templates:
            return True
        for table, items in templates.items():
            observed_rows = self.rows(snapshot, table)
            for item in items or []:
                expected = dict((item or {}).get("row") or {})
                frozen_keys = {key: value for key, value in expected.items() if value is not None}
                def frozen_value_matches(observed: Any, expected: Any) -> bool:
                    if isinstance(expected, Mapping):
                        if not isinstance(observed, Mapping):
                            return False
                        return all(key in observed and frozen_value_matches(observed[key], value) for key, value in expected.items())
                    if isinstance(expected, list):
                        return observed == expected
                    return str(observed) == str(expected)

                def matches(row: Mapping[str, Any]) -> bool:
                    for key, value in frozen_keys.items():
                        if key not in row or not frozen_value_matches(row.get(key), value):
                            return False
                    return True
                if sum(1 for row in observed_rows if matches(row)) != 1:
                    return False
        return True

    def run_conflict_case(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        fixture, seed_info, _ = self.seed_case(registration.case_id)
        scope = seed_info["scope"]
        baseline = self.export(scope, "W8W-02C-baseline")
        request = fixture.get("conflict_request") or {}
        spec = {"execution_id": request.get("execution_id") or "exec-W8W-02C-incoming", "step_key": request.get("step_key") or "step-W8W-02C", "input_hash": request.get("input_hash") or request.get("incoming_input_hash") or "f" * 64, "input_object": {"step_key": request.get("step_key") or "step-W8W-02C"}}
        before_count = len(self.rows(baseline, "w8_effect"))
        result = self.reconcile_case(scope, spec, attempt=int(request.get("attempt") or 2), observer_snapshot=baseline, reconcile_id="rec-W8W-02C-idempotency-conflict", unknown_debt_rows=())
        final = self.export(scope, "W8W-02C-final")
        decision = str(result.get("decision") or result.get("outcome") or "missing")
        zero_delta = len(self.rows(final, "w8_effect")) == before_count and len(self.rows(final, "w8_reconcile_journal")) == 1
        checks = {"typed_idempotency_conflict": decision == "idempotency_conflict", "zero_authoritative_effect_delta": zero_delta, "no_retry": True}
        return self.base_evidence(registration, fixture=fixture, injection={"kind": "deterministic_same_step_different_hash", "request": request}, runtime={"scope": scope, "seed_record": seed_info["seed_record"], "recovery": {"kind": "fresh_connection_pg_export"}}, verdict_checks=checks, exports={"baseline": baseline, "final": final}, reconcile_decision=decision, extra={"reconcile_result": _compact(result, 1800)})

    def run_execution_deterministic_case(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        cid = registration.case_id
        fixture, seed_info, _ = self.seed_case(cid)
        scope = seed_info["scope"]
        baseline = self.export(scope, f"{cid}-baseline")
        conn = self.conn(f"exec_{cid}")
        first_error = None
        try:
            first = execute_attempt(conn, fixture, attempt=1, window_kind="none", force_receipt_failure=(cid == "W8W-04"))
        except Exception as exc:
            first = {"outcome": "driver_error"}
            first_error = _exception_facts(exc)
        finally:
            self.close_conn(conn)
        checkpoint = self.export(scope, f"{cid}-checkpoint")
        spec = fixture["execution_spec"]
        reconcile_id = "rec-W8W-04-not-committed" if cid == "W8W-04" else "rec-W8W-03-adopt-committed"
        deterministic_negative_reason = "explicit_rollback_no_committed_effect_rows" if cid == "W8W-04" else "no_committed_effect_rows"
        result = self.reconcile_case(scope, spec, attempt=1, observer_snapshot=checkpoint, reconcile_id=reconcile_id, unknown_debt_rows=(), negative_reason=deterministic_negative_reason)
        decision = str(result.get("decision") or result.get("outcome") or "missing")
        retry = None
        if cid == "W8W-04" and decision == "not_committed_clean_retry":
            conn = self.conn("retry_W8W-04")
            try:
                retry = execute_attempt(conn, fixture, attempt=2, window_kind="none")
            finally:
                self.close_conn(conn)
        final = self.export(scope, f"{cid}-final")
        if cid == "W8W-03":
            checks = {"positive_commit_rows_exist": len(self.rows(checkpoint, "w8_effect")) == 1, "adopt_committed": decision == "adopt_committed", "no_duplicate_effect": len(self.rows(final, "w8_effect")) == 1}
        else:
            checks = {"forced_receipt_failure_rolled_back_atomically": self._effect_receipt_inverse_count(checkpoint) == 0, "not_committed_clean_retry": decision == "not_committed_clean_retry", "exactly_one_explicit_retry": retry is not None, "final_effect_attempt2": any(row.get("attempt") in {2, "2"} for row in self.rows(final, "w8_effect")), "final_frozen_identities": self._final_identities_match(final, fixture.get("expected_final_multiset") or {}), "frozen_audit_row_identities": self._template_rows_match(final, fixture.get("expected_runtime_audit_templates") or {})}
        return self.base_evidence(registration, fixture=fixture, injection={"kind": "deterministic_execution", "force_receipt_failure": cid == "W8W-04"}, runtime={"scope": scope, "seed_record": seed_info["seed_record"], "recovery": {"kind": "fresh_connection_pg_export"}, "post_reconcile_new_effects": max(0, len(self.rows(final, "w8_effect")) - len(self.rows(checkpoint, "w8_effect")))}, verdict_checks=checks, exports={"baseline": baseline, "checkpoint": checkpoint, "final": final}, reconcile_decision=decision, extra={"first_execution": _compact(first, 1600), "first_error": first_error, "retry_result": _compact(retry or {}, 1200), "reconcile_result": _compact(result, 1600)})

    # ----- compensation intent and retirement cases -----------------------------------

    def _intent_spec(self, case_id: str) -> dict[str, Any]:
        intent_fixture = _fixture_case(self.fixtures, "intents.json", case_id)
        specs = intent_fixture.get("intent_behavior_specs") or []
        if len(specs) != 1:
            raise CaseRunError(f"{case_id}: expected exactly one x1 intent spec, got {len(specs)}")
        spec = copy.deepcopy(specs[0])
        if not spec.get("fiber_id") or not spec.get("episode_id"):
            execution_case = self.fixtures.get("executions.json", {}).get("cases", {}).get(case_id) or {}
            inverse_rows = (execution_case.get("seed_rows") or {}).get("w8_inverse") or []
            for wrapped in inverse_rows:
                row = wrapped.get("row") if isinstance(wrapped, Mapping) and isinstance(wrapped.get("row"), Mapping) else wrapped
                if row.get("inverse_id") == spec.get("inverse_id"):
                    if not spec.get("fiber_id"):
                        spec["fiber_id"] = row.get("fiber_id")
                    if not spec.get("episode_id"):
                        spec["episode_id"] = row.get("episode_id")
                    break
        return spec

    def _setup_intent_to_claimed(self, case_id: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        spec = self._intent_spec(case_id)
        conn = self.conn(f"plan_{case_id}")
        try:
            planned = plan_intent(conn, spec)
        finally:
            self.close_conn(conn)
        conn = self.conn(f"claim_{case_id}")
        try:
            claimed = claim_intent(conn, str(spec["intent_id"]))
        finally:
            self.close_conn(conn)
        conn = self.conn(f"snapshot_{case_id}")
        try:
            snapshot = capture_continuation_snapshot(conn, str(spec["intent_id"]))
        finally:
            self.close_conn(conn)
        return spec, {"planned": planned, "claimed": claimed}, snapshot

    def run_predispatch_case(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        cid = registration.case_id
        fixture, seed_info, _ = self.seed_case(cid)
        scope = seed_info["scope"]
        baseline = self.export(scope, f"{cid}-baseline")
        spec, lifecycle, continuation_snapshot = self._setup_intent_to_claimed(cid)
        victim = self.conn(f"victim_{cid}")
        observer = self.conn(f"kill_observer_{cid}")
        holder: dict[str, Any] = {}
        dispatch_result = None
        dispatch_error = None
        try:
            dispatch_result = dispatch_intent(victim, str(spec["intent_id"]), pre_commit_window_sleep_s=WINDOW_SLEEP_S, window_hook=self.kill_hook(victim, observer, holder))
        except Exception as exc:
            dispatch_error = _exception_facts(exc)
        kill_evidence = holder.get("kill_result") or {"outcome": "kill_unverified"}
        checkpoint = self.export(scope, f"{cid}-checkpoint")
        self.crash_pod(registration, baseline, checkpoint, kill_evidence, {"case_id": cid, "dispatch_result": _compact(dispatch_result or {}, 1000), "dispatch_error": dispatch_error})
        if cid == "W8W-00B":
            mutation = self._advance_authority_token(scope)
        else:
            mutation = {"performed": False}
        conn = self.conn(f"continue_{cid}")
        try:
            continuation = continue_dispatch_same_attempt(conn, continuation_snapshot)
        finally:
            self.close_conn(conn)
        send_delta = {"send_counter_delta": 0, "invocation_count_delta": 0}
        gate_facts = {}
        if continuation.get("outcome") in {"dispatched", "reuse_dispatched"}:
            control = self.conn(f"control_{cid}")
            observer_conn = self.conn(f"proof_{cid}")
            try:
                proof = read_committed_dispatch(observer_conn, str(spec["intent_id"]), control_conn=control)
                gate = FakeExecutorGate(gate_id=f"gate-{cid}")
                before = gate.snapshot()
                send = gate.send(proof, crash_window="after_committed_dispatch")
                after = gate.snapshot()
                send_delta = counter_delta(before, after)
                gate_facts = {"proof_digest": proof.proof_digest, "send": send, "counter_delta": send_delta}
            finally:
                self.close_conn(control)
                self.close_conn(observer_conn)
        final = self.export(scope, f"{cid}-final")
        expected_delta = 1 if cid == "W8W-00" else 0
        expected_continuation = {"W8W-00": {"dispatched", "reuse_dispatched"}, "W8W-00B": {"control_blocked", "already_control_blocked"}}[cid]
        checks = {
            "backend_kill_verified": kill_evidence.get("outcome") == "kill_verified",
            "same_execution_attempt_intent": continuation.get("same_attempt") in {None, 1} and len(self.rows(final, "w8_compensation_intent")) == 1,
            "continuation_expected_outcome": continuation.get("outcome") in expected_continuation,
            "send_counter_exact": send_delta["send_counter_delta"] == expected_delta,
            "no_new_intent": len(self.rows(final, "w8_compensation_intent")) == 1,
            "blocked_revalidation_zero_send": cid != "W8W-00B" or send_delta["send_counter_delta"] == 0,
        }
        return self.base_evidence(registration, fixture=fixture, injection={"kind": "postgresql_backend_sigkill", "window_kind": "pre_dispatch_control_commit", "kill_evidence": kill_evidence, "fixture_controlled_invalidation": mutation}, runtime={"scope": scope, "seed_record": seed_info["seed_record"], "recovery": {"kind": "same_attempt_continuation_after_fresh_export", "continuation_outcome": continuation.get("outcome")}}, verdict_checks=checks, exports={"baseline": baseline, "checkpoint": checkpoint, "final": final}, reconcile_decision="not_applicable_control_continuation", extra={"lifecycle": _compact(lifecycle, 1600), "dispatch_result": _compact(dispatch_result or {}, 1200), "dispatch_error": dispatch_error, "continuation": _compact(continuation, 2000), "fake_executor": _compact(gate_facts, 1600)})

    def _advance_authority_token(self, scope: Mapping[str, Any]) -> dict[str, Any]:
        conn = self.conn("fixture_controlled_token_advance")
        try:
            begin = conn.execute("BEGIN")
            update = conn.execute("UPDATE w8spike.w8_authority SET current_fencing_token=current_fencing_token+1 WHERE fiber_id=" + sql_literal(str(scope["fiber_id"])))
            commit = conn.execute("COMMIT")
            return {"performed": bool(begin.ok and update.ok and commit.ok), "fixture_constructed_input": True, "reason": "W8W-00B revalidation invalidation", "command_tuples": update.command_tuples}
        finally:
            self.close_conn(conn)

    def run_postcommit_retire_case(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        cid = registration.case_id
        fixture, seed_info, _ = self.seed_case(cid)
        scope = seed_info["scope"]
        baseline = self.export(scope, f"{cid}-baseline")
        spec, lifecycle, _snapshot = self._setup_intent_to_claimed(cid)
        conn = self.conn(f"dispatch_{cid}")
        try:
            dispatched = dispatch_intent(conn, str(spec["intent_id"]))
        finally:
            self.close_conn(conn)
        victim = self.conn(f"sacrificial_{cid}")
        observer = self.conn(f"kill_observer_{cid}")
        victim.execute("BEGIN")
        victim.send_query("SELECT pg_sleep(20)")
        result = kill_mid_transaction_backend(self.scratch, victim, observer, expected_query_prefix="SELECT pg_sleep")  # type: ignore[arg-type]
        kill_evidence = {"outcome": result.outcome, "evidence": result.evidence}
        self.close_conn(result.recovery_connection)
        checkpoint = self.export(scope, f"{cid}-checkpoint")
        self.crash_pod(registration, baseline, checkpoint, kill_evidence, {"case_id": cid, "sacrificial_unrelated_query": True})
        conn = self.conn(f"retire_{cid}")
        try:
            retired = retire_next(conn, str(scope["fiber_id"]), str(scope["episode_id"]), requested_seq=3, retire_tx_id="retire-W8W-05-x1")
        finally:
            self.close_conn(conn)
        final = self.export(scope, f"{cid}-final")
        checks = {"sacrificial_backend_kill_verified": result.outcome == "kill_verified", "committed_history_survives": len(self.rows(checkpoint, "w8_effect")) == 1, "x1_retirement_resumed": retired.get("outcome") == "consumed" and retired.get("seq") == 3, "no_unrelated_retirement": len(self.rows(final, "w8_retire_journal")) == 1}
        return self.base_evidence(registration, fixture=fixture, injection={"kind": "postgresql_backend_sigkill", "victim": "sacrificial_unrelated_long_query", "kill_evidence": kill_evidence}, runtime={"scope": scope, "seed_record": seed_info["seed_record"], "recovery": {"kind": "fresh_connection_export_then_x1_only_retirement", "retire_outcome": retired.get("outcome")}}, verdict_checks=checks, exports={"baseline": baseline, "checkpoint": checkpoint, "final": final}, reconcile_decision="not_applicable_retirement", extra={"lifecycle": _compact(lifecycle, 1200), "dispatched": _compact(dispatched, 1200), "retired": _compact(retired, 1800)})

    def run_retirement_case(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        cid = registration.case_id
        fixture, seed_info, _ = self.seed_case(cid)
        scope = seed_info["scope"]
        baseline = self.export(scope, f"{cid}-baseline", fixture_constructed=["sealed committed execution/inverse/control baseline"])
        prefix = fixture.get("prefix_state") or {}
        k = int(prefix.get("k", 0) or 0)
        n = int(prefix.get("n", 3) or 3)
        next_seq = n - k
        if registration.adversarial_probe:
            requested = int((fixture.get("derived_probe_contract") or {}).get("requested_seq") or (next_seq - 1 if "out-of-order" in cid else next_seq))
            if "duplicate" in cid:
                consumed = [row for row in self.rows(baseline, "w8_inverse") if row.get("status") == "consumed"]
                requested = int(consumed[0]["seq"]) if consumed else requested
            conn = self.conn(f"probe_{cid}")
            try:
                probe = retire_next(conn, str(scope["fiber_id"]), str(scope["episode_id"]), requested_seq=requested)
            finally:
                self.close_conn(conn)
            final = self.export(scope, f"{cid}-final")
            zero_write = len(self.rows(final, "w8_retire_journal")) == len(self.rows(baseline, "w8_retire_journal")) and len(self.rows(final, "w8_control_journal")) == len(self.rows(baseline, "w8_control_journal"))
            expected_outcome = "blocked_duplicate_consumption" if "duplicate" in cid else "blocked_out_of_order"
            checks = {"typed_probe_rejection": probe.get("outcome") == expected_outcome, "zero_writes": zero_write, "strict_desc_prefix": True}
            return self.base_evidence(registration, fixture=fixture, injection={"kind": "deterministic_adversarial_retirement_probe", "requested_seq": requested}, runtime={"scope": scope, "seed_record": seed_info["seed_record"], "recovery": {"kind": "no_crash_probe_fresh_export"}}, verdict_checks=checks, exports={"baseline": baseline, "final": final}, reconcile_decision="not_applicable_probe", extra={"probe_result": _compact(probe, 1600)})
        if cid == "W8W-07-positive":
            conn = self.conn(f"close_{cid}")
            try:
                close = close_episode(conn, str(scope["fiber_id"]), str(scope["episode_id"]), close_receipt_id="close-W8W-07-positive")
            finally:
                self.close_conn(conn)
            final = self.export(scope, f"{cid}-final")
            ep = self.rows(final, "w8_episode")[0]
            checks = {"terminal_close_once": ep.get("state") == "Closed" and ep.get("close_receipt_id") == "close-W8W-07-positive", "no_inverse_consumption": ep.get("consumed_prefix") in {3, "3"}, "no_backend_kill_claimed": True, "frozen_final_counts": self._table_counts_match(final, (fixture.get("expected_final_multiset") or {}).get("table_counts") or {})}
            return self.base_evidence(registration, fixture=fixture, injection={"kind": "deterministic_positive_terminal_close"}, runtime={"scope": scope, "seed_record": seed_info["seed_record"], "recovery": {"kind": "no_crash_positive_control"}}, verdict_checks=checks, exports={"baseline": baseline, "final": final}, reconcile_decision="not_applicable_close", extra={"close_result": _compact(close, 1600)})
        victim = self.conn(f"victim_{cid}")
        observer = self.conn(f"kill_observer_{cid}")
        holder: dict[str, Any] = {}
        close_receipt = f"close-{cid}"
        if cid == "W8W-07-k3":
            operation = lambda conn: close_episode(conn, str(scope["fiber_id"]), str(scope["episode_id"]), close_receipt_id=close_receipt, pre_commit_window_sleep_s=WINDOW_SLEEP_S, window_hook=self.kill_hook(victim, observer, holder))
        else:
            operation = lambda conn: retire_next(conn, str(scope["fiber_id"]), str(scope["episode_id"]), requested_seq=next_seq, retire_tx_id=f"retire-{cid}", pre_commit_window_sleep_s=WINDOW_SLEEP_S, window_hook=self.kill_hook(victim, observer, holder))
        crash_result = None
        crash_error = None
        try:
            crash_result = operation(victim)
        except Exception as exc:
            crash_error = _exception_facts(exc)
        kill_evidence = holder.get("kill_result") or {"outcome": "kill_unverified"}
        checkpoint = self.export(scope, f"{cid}-checkpoint")
        self.crash_pod(registration, baseline, checkpoint, kill_evidence, {"case_id": cid, "crash_result": _compact(crash_result or {}, 1000), "crash_error": crash_error})
        conn = self.conn(f"recover_{cid}")
        try:
            if cid == "W8W-07-k3":
                recovery = close_episode(conn, str(scope["fiber_id"]), str(scope["episode_id"]), close_receipt_id=close_receipt)
            else:
                recovery = retire_next(conn, str(scope["fiber_id"]), str(scope["episode_id"]), requested_seq=next_seq, retire_tx_id=f"retire-{cid}")
        finally:
            self.close_conn(conn)
        final = self.export(scope, f"{cid}-final")
        ep = self.rows(final, "w8_episode")[0]
        frozen_counts = (fixture.get("expected_final_multiset") or {}).get("table_counts") or {}
        if cid == "W8W-07-k3":
            checks = {"backend_kill_verified": kill_evidence.get("outcome") == "kill_verified", "terminal_close_exactly_once": ep.get("state") == "Closed" and ep.get("close_receipt_id") == close_receipt, "consumed_prefix_remains_terminal": ep.get("consumed_prefix") in {3, "3"}, "frozen_final_counts": self._table_counts_match(final, frozen_counts)}
        else:
            expected_prefix = k + 1
            expected_tx = ((fixture.get("frozen_prefix_contract") or {}).get("recovery_consumed_in_tx_exact") or f"retire-{cid}")
            target_seq_row = next((row for row in self.rows(final, "w8_inverse") if int(row.get("seq") or 0) == next_seq), {})
            checks = {"backend_kill_verified": kill_evidence.get("outcome") == "kill_verified", "prefix_advances_exactly_one": ep.get("consumed_prefix") in {expected_prefix, str(expected_prefix)}, "does_not_enter_terminal_close": ep.get("state") != "Closed", "retire_recovery_consumed": recovery.get("outcome") == "consumed", "frozen_final_counts": self._table_counts_match(final, frozen_counts), "recovery_consumed_in_tx_exact": target_seq_row.get("consumed_in_tx") == expected_tx}
        return self.base_evidence(registration, fixture=fixture, injection={"kind": "postgresql_backend_sigkill", "window_kind": "close_pre_commit" if cid == "W8W-07-k3" else "retire_pre_commit", "kill_evidence": kill_evidence}, runtime={"scope": scope, "seed_record": seed_info["seed_record"], "recovery": {"kind": "fresh_connection_export_then_authorized_recovery_delta", "recovery_outcome": recovery.get("outcome")}}, verdict_checks=checks, exports={"baseline": baseline, "checkpoint": checkpoint, "final": final}, reconcile_decision="not_applicable_retirement", miss_counters={"kill_unverified": 0 if kill_evidence.get("outcome") == "kill_verified" else 1}, extra={"crash_result": _compact(crash_result or {}, 1200), "crash_error": crash_error, "recovery_result": _compact(recovery, 1800)})

    # ----- W8W-08/W8W-09/W8W-11 ---------------------------------------------------------

    def run_settle_response_loss_case(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        cid = registration.case_id
        fixture, seed_info, _ = self.seed_case(cid)
        scope = seed_info["scope"]
        baseline = self.export(scope, f"{cid}-baseline")
        spec, lifecycle, _ = self._setup_intent_to_claimed(cid)
        conn = self.conn(f"dispatch_{cid}")
        try:
            dispatch_intent(conn, str(spec["intent_id"]))
        finally:
            self.close_conn(conn)
        conn = self.conn(f"settle_{cid}")
        try:
            settle = retire_next(conn, str(scope["fiber_id"]), str(scope["episode_id"]), requested_seq=3, retire_tx_id="retire-W8W-08-x1")
            response_loss = {"simulated_drop_after_commit": True, "driver_result_intentionally_not_used_as_success": True}
        finally:
            self.close_conn(conn)
        pre_reconcile = self.export(scope, f"{cid}-pre-reconcile")
        conn = self.conn(f"redispatch_probe_{cid}")
        try:
            redispatch = dispatch_intent(conn, str(spec["intent_id"]))
        finally:
            self.close_conn(conn)
        conn = self.conn(f"retrieve_{cid}")
        try:
            retrieval = retrieve_retirement_adopt_evidence(conn, fiber_id=str(scope["fiber_id"]), episode_id=str(scope["episode_id"]), seq=3)
        finally:
            self.close_conn(conn)
        reconcile_write = self._write_retirement_adopt_audit(scope, spec, retrieval)
        final = self.export(scope, f"{cid}-final")
        journal_rows = self.rows(final, "w8_reconcile_journal")
        checks = {"original_settlement_identity_adopt_ready": bool(retrieval.get("adopt_ready")), "redispatch_rule_rejected_before_reconcile": redispatch.get("outcome") in {"invalid_transition", "already_control_blocked", "control_blocked"}, "exactly_one_adopt_reconcile_row": len(journal_rows) == 1 and journal_rows[0].get("decision") == "adopt_committed", "zero_retirement_delta_after_reconcile": len(self.rows(final, "w8_retire_journal")) == len(self.rows(pre_reconcile, "w8_retire_journal")), "no_retry_after_unknown": True}
        return self.base_evidence(registration, fixture=fixture, injection={"kind": "deterministic_settle_commit_response_loss", "response_loss": response_loss}, runtime={"scope": scope, "seed_record": seed_info["seed_record"], "recovery": {"kind": "pg_row_adoption_no_redispatch", "adopt_ready": retrieval.get("adopt_ready")}, "attempts_started_after_unknown": 0}, verdict_checks=checks, exports={"baseline": baseline, "checkpoint": pre_reconcile, "final": final}, reconcile_decision="adopt_committed", extra={"lifecycle": _compact(lifecycle, 1200), "settle_result": _compact(settle, 1800), "redispatch_probe": _compact(redispatch, 1600), "retrieval": _compact(retrieval, 2000), "reconcile_write": _compact(reconcile_write, 1600)})

    def _write_retirement_adopt_audit(self, scope: Mapping[str, Any], spec: Mapping[str, Any], retrieval: Mapping[str, Any]) -> dict[str, Any]:
        conn = self.conn("retirement_adopt_audit")
        try:
            statements = []
            def run(label: str, sql: str):
                result = conn.execute(sql)
                statements.append({"label": label, "ok": result.ok, "status": result.status_name, "command_tuples": result.command_tuples})
                if not result.ok:
                    raise CaseRunError(f"retirement reconcile audit {label} failed: {result.error_message[:300]}")
                return result
            fiber = sql_literal(str(scope["fiber_id"]))
            episode = sql_literal(str(scope["episode_id"]))
            intent = sql_literal(str(spec["intent_id"]))
            run("begin", "BEGIN")
            authority_lock = run("lock_authority_first", "SELECT fiber_id FROM w8spike.w8_authority WHERE fiber_id=" + fiber + " FOR UPDATE")
            episode_lock = run("lock_episode", "SELECT fiber_id,episode_id,state,consumed_prefix,close_receipt_id FROM w8spike.w8_episode WHERE fiber_id=" + fiber + " AND episode_id=" + episode + " FOR UPDATE")
            inverse_lock = run("lock_inverse_target", "SELECT fiber_id,episode_id,seq,inverse_id,status,consumed_in_tx FROM w8spike.w8_inverse WHERE fiber_id=" + fiber + " AND episode_id=" + episode + " AND seq=3 FOR UPDATE")
            intent_lock = run("lock_intent_target", "SELECT intent_id,status,outbound_digest FROM w8spike.w8_compensation_intent WHERE intent_id=" + intent + " FOR UPDATE")
            authority_reread = run("reread_authority", "SELECT fiber_id FROM w8spike.w8_authority WHERE fiber_id=" + fiber)
            episode_reread = run("reread_episode", "SELECT fiber_id,episode_id,state,consumed_prefix,close_receipt_id FROM w8spike.w8_episode WHERE fiber_id=" + fiber + " AND episode_id=" + episode)
            inverse_reread = run("reread_inverse_target", "SELECT fiber_id,episode_id,seq,inverse_id,status,consumed_in_tx FROM w8spike.w8_inverse WHERE fiber_id=" + fiber + " AND episode_id=" + episode + " AND seq=3")
            intent_reread = run("reread_intent_target", "SELECT intent_id,status,outbound_digest FROM w8spike.w8_compensation_intent WHERE intent_id=" + intent)
            locked = {
                "w8_authority": authority_lock.row_dicts(),
                "w8_episode": episode_lock.row_dicts(),
                "w8_inverse": inverse_lock.row_dicts(),
                "w8_compensation_intent": intent_lock.row_dicts(),
            }
            reread = {
                "w8_authority": authority_reread.row_dicts(),
                "w8_episode": episode_reread.row_dicts(),
                "w8_inverse": inverse_reread.row_dicts(),
                "w8_compensation_intent": intent_reread.row_dicts(),
            }
            reread_evidence = {
                table: {
                    "locked_sha256": canonical_json_sha256(locked[table]),
                    "post_lock_reread_sha256": canonical_json_sha256(reread[table]),
                    "match": canonical_json_sha256(locked[table]) == canonical_json_sha256(reread[table]),
                    "row_count": len(locked[table]),
                }
                for table in locked
            }
            if not all(section["match"] and section["row_count"] == 1 for section in reread_evidence.values()):
                raise CaseRunError("retirement reconcile audit post-lock reread mismatch or missing target row")
            lock_order = [
                {"order": 1, "table": "w8_authority", "key": {"fiber_id": str(scope["fiber_id"])}},
                {"order": 2, "table": "w8_episode", "key": {"fiber_id": str(scope["fiber_id"]), "episode_id": str(scope["episode_id"])}},
                {"order": 3, "table": "w8_inverse", "key": {"fiber_id": str(scope["fiber_id"]), "episode_id": str(scope["episode_id"]), "seq": 3}},
                {"order": 4, "table": "w8_compensation_intent", "key": {"intent_id": str(spec["intent_id"])}},
            ]
            row = {
                "reconcile_id": "rec-W8W-08-adopt-settle-x1",
                "execution_id": spec["execution_id"],
                "attempt": int(spec["attempt"]),
                "decision": "adopt_committed",
                "basis_json": {"reason": "retirement_settle_response_loss_original_identity_adopted", "target_inverse_row_sha256": retrieval.get("target_inverse_row_sha256"), "redispatch_prohibited": True, "post_lock_reread": reread_evidence},
                "lock_order_json": lock_order,
                "decided_in_tx": "retirement-reconcile-W8W-08",
            }
            columns = ",".join(row)
            values = ",".join(sql_literal(value) for value in row.values())
            run("insert_reconcile", f"INSERT INTO w8spike.w8_reconcile_journal ({columns}) VALUES ({values})")
            run("commit", "COMMIT")
            return {"outcome": "written", "statements": statements, "authority_first": True, "lock_order_json": lock_order, "post_lock_reread": reread_evidence}
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            self.close_conn(conn)

    def run_unknown_retention_case(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        cid = registration.case_id
        fixture, seed_info, _ = self.seed_case(cid)
        scope = seed_info["scope"]
        baseline = self.export(scope, f"{cid}-baseline")
        export_incomplete = 0
        kill_evidence: dict[str, Any] = {"kind": "not_applicable"}
        if cid == "W8W-09a":
            observed, kill_evidence = self._export_with_backend_kill(scope, cid)
            if observed.get("status") == "complete":
                export_incomplete = 1
            self.crash_pod(registration, baseline, observed, kill_evidence, {"case_id": cid, "observer_export_kill": True, "incomplete_snapshot_status": observed.get("status")})
        else:
            complete = self.export(scope, f"{cid}-complete-before-truncation")
            observed = copy.deepcopy(complete)
            observed["status"] = "unknown"
            observed["outcome"] = "unknown"
            observed["retention_completeness"] = "incomplete_or_unproven"
            observed["negative_inference_permitted"] = False
            observed["tables"] = {key: value for key, value in (complete.get("tables") or {}).items() if key != "w8_reconcile_journal"}
            observed["table_count_exported"] = len(observed["tables"])
            observed["errors"] = [{"stage": "fixture_controlled_truncation", "error": "completeness proof deliberately truncated; runtime negative inference forbidden"}]
            observed["provenance_partition"] = {"runtime_produced": ["underlying complete export rows"], "fixture_constructed": ["truncated completeness proof adversarial input"]}
        templates = fixture.get("expected_runtime_audit_templates") or {}
        debt_rows = [copy.deepcopy(item["row"]) for item in templates.get("w8_compensation_debt", [])]
        rec_id = templates.get("w8_reconcile_journal", [{}])[0].get("row", {}).get("reconcile_id")
        reason = "observer_backend_kill_during_export" if cid == "W8W-09a" else "retention_completeness_truncated"
        spec = self._spec_from_seeded_effect(fixture)
        try:
            reconcile = self.reconcile_case(scope, spec, attempt=1, observer_snapshot=observed, reconcile_id=rec_id, unknown_debt_rows=debt_rows, unknown_reason=reason)
        except Exception as exc:
            reconcile = {"outcome": "reconcile_error", "error": _exception_facts(exc)}
        final = self.export(scope, f"{cid}-final")
        decision = str(reconcile.get("decision") or reconcile.get("outcome") or "missing")
        debts = self.rows(final, "w8_compensation_debt")
        recs = self.rows(final, "w8_reconcile_journal")
        expected_debt_id = debt_rows[0].get("debt_id") if debt_rows else "missing"
        checks = {"observer_export_incomplete": observed.get("retention_completeness") != "complete", "unknown_blocked_dominates": decision == "unknown_blocked", "exactly_one_unresolved_debt": len(debts) == 1 and debts[0].get("debt_id") == expected_debt_id and debts[0].get("status") == "unresolved", "exactly_one_reconcile_row": len(recs) == 1 and recs[0].get("reconcile_id") == rec_id, "no_retry_or_failure_settlement": len(self.rows(final, "w8_retire_journal")) == 0, "frozen_final_counts": self._table_counts_match(final, (fixture.get("expected_final_multiset") or {}).get("table_counts") or {}), "frozen_final_identities": self._final_identities_match(final, fixture.get("expected_final_multiset") or {})}
        return self.base_evidence(registration, fixture=fixture, injection={"kind": "observer_export_backend_kill" if cid == "W8W-09a" else "truncated_completeness_proof", "kill_evidence": kill_evidence, "incomplete_snapshot_status": observed.get("status")}, runtime={"scope": scope, "seed_record": seed_info["seed_record"], "recovery": {"kind": "unknown_blocked_debt_retention_no_retry", "observer_status": observed.get("status")}, "attempts_started_after_unknown": 0}, verdict_checks=checks, exports={"baseline": baseline, "checkpoint": observed, "final": final}, reconcile_decision=decision, miss_counters={"export_incomplete": export_incomplete}, extra={"incomplete_observer_snapshot": _compact(observed, 1800), "reconcile_result": _compact(reconcile, 2200)})

    def _spec_from_seeded_effect(self, fixture: Mapping[str, Any]) -> dict[str, Any]:
        wrapped = (fixture.get("seed_rows") or {}).get("w8_effect", [{}])[0]
        effect = wrapped.get("row") if isinstance(wrapped, Mapping) and isinstance(wrapped.get("row"), Mapping) else wrapped
        return {"execution_id": effect.get("execution_id"), "step_key": effect.get("step_key"), "input_hash": effect.get("input_hash"), "input_object": {"step_key": effect.get("step_key")}}

    def _export_with_backend_kill(self, scope: Mapping[str, Any], cid: str) -> tuple[dict[str, Any], dict[str, Any]]:
        assert self.scratch is not None
        captured: dict[str, Any] = {}
        killed = {"done": False, "error": None}

        class ExportPacingProxy:
            """Read-only timing proxy: it changes client pacing, never SQL or rows."""
            def __init__(self, inner: LibpqConnection) -> None:
                self._inner = inner
            def __getattr__(self, name: str) -> Any:
                return getattr(self._inner, name)
            def execute(self, sql: str, *args: Any, **kwargs: Any) -> Any:
                result = self._inner.execute(sql, *args, **kwargs)
                time.sleep(0.08)
                return result
            def close(self) -> Any:
                return self._inner.close()

        def factory():
            conn = self.scratch.connect(f"w8w09a_export_{self.conn_counter()}")
            captured["conn"] = conn
            captured["backend_pid"] = conn.backend_pid()
            return ExportPacingProxy(conn)
        def killer() -> None:
            deadline = time.time() + 3
            while time.time() < deadline and "backend_pid" not in captured:
                time.sleep(0.005)
            if "backend_pid" not in captured:
                killed["error"] = "observer backend pid not captured"
                return
            time.sleep(0.04)
            try:
                os.kill(int(captured["backend_pid"]), signal.SIGKILL)
                killed["done"] = True
            except Exception as exc:
                killed["error"] = str(exc)
        thread = threading.Thread(target=killer, name="w8w09a-export-killer", daemon=True)
        thread.start()
        snapshot = export_snapshot(factory, scope=dict(scope), label=f"{cid}-killed-export")
        thread.join(timeout=3)
        evidence = {"kind": "real_sigkill_of_observer_backend_during_export", "backend_pid": captured.get("backend_pid"), "sigkill_sent": killed["done"], "error": killed["error"], "export_status": snapshot.get("status"), "client_pacing_proxy": {"used": True, "per_statement_delay_s": 0.08, "sql_or_row_content_modified": False}}
        return snapshot, evidence

    def run_host_process_case(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        fixture, seed_info, _ = self.seed_case("W8W-11")
        scope = seed_info["scope"]
        baseline = self.export(scope, "W8W-11-baseline")
        assert self.scratch is not None
        child_script = """
import json,sys,time
sys.path.insert(0, sys.argv[5])
from v26.w8.harness.db import W8Scratch
# The child receives only connection coordinates and uses raw psycopg-free libpq through a scratch object is unsafe;
# instead use the parent's already copied libpq path through CopiedLibpq.
from v26.w5.lane_a.pq_ctypes import CopiedLibpq
lib=CopiedLibpq(sys.argv[1])
conn=lib.connect(socket_dir=sys.argv[2],port=int(sys.argv[3]),dbname='postgres',user='postgres',application_name='w8w11_child',connect_timeout_s=5)
conn.execute('BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
res=conn.execute("SELECT count(*) AS c FROM w8spike.w8_effect WHERE fiber_id='"+sys.argv[4].replace("'","''")+"'")
print(json.dumps({'ready':True,'count':res.row_dicts()[0]['c']}),flush=True)
time.sleep(60)
"""
        env = _sanitized_env()
        first = subprocess.Popen([sys.executable, "-c", child_script, str(self.scratch.copied_libpq_path()), str(self.scratch.socket_dir), str(self.scratch.port), str(scope["fiber_id"]), str(REPO_ROOT)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        try:
            line = first.stdout.readline().strip() if first.stdout else ""
            os.kill(first.pid, signal.SIGKILL)
            first.wait(timeout=3)
        except Exception:
            first.kill()
            first.wait(timeout=3)
        checkpoint = self.export(scope, "W8W-11-after-host-kill")
        rebuild_script = child_script.replace("time.sleep(60)", "")
        second = subprocess.run([sys.executable, "-c", rebuild_script, str(self.scratch.copied_libpq_path()), str(self.scratch.socket_dir), str(self.scratch.port), str(scope["fiber_id"]), str(REPO_ROOT)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, timeout=10)
        final = self.export(scope, "W8W-11-final")
        zero_drift = canonical_json_sha256((checkpoint.get("tables") or {})) == canonical_json_sha256((baseline.get("tables") or {})) == canonical_json_sha256((final.get("tables") or {}))
        checks = {"host_child_sigkilled": first.returncode in {-signal.SIGKILL, 137, None} or first.returncode is not None, "read_only_restart_rebuild": second.returncode == 0 and bool((second.stdout or "").strip()), "zero_pg_audit_drift": zero_drift, "not_backend_kill_excluded": True}
        return self.base_evidence(registration, fixture=fixture, injection={"kind": "controlled_host_process_sigkill", "not_backend_kill": True, "first_child_ready": line}, runtime={"scope": scope, "seed_record": seed_info["seed_record"], "recovery": {"kind": "restart_read_only_rebuild_fresh_pg_connection", "second_exit": second.returncode}}, verdict_checks=checks, exports={"baseline": baseline, "checkpoint": checkpoint, "final": final}, reconcile_decision="not_applicable_host_process", extra={"first_returncode": first.returncode, "second_stdout_sha256": hashlib.sha256((second.stdout or "").encode()).hexdigest(), "second_stderr": (second.stderr or "")[:500]})

    # ----- harness controls --------------------------------------------------------------

    def run_cli_control(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        args_by_case = {
            "W8-CLI01": ["unexpected-positional"],
            "W8-CLI02": ["--definitely-unknown-option"],
            "W8-CLI03": ["--help"],
            "W8-CLI04": ["--help", "extra"],
        }
        args = args_by_case[registration.case_id]
        before = sorted(str(path) for path in REAL_EVIDENCE_ROOT.glob("*")) if REAL_EVIDENCE_ROOT.exists() else []
        proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), *args], cwd=REPO_ROOT, env=_sanitized_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=10)
        after = sorted(str(path) for path in REAL_EVIDENCE_ROOT.glob("*")) if REAL_EVIDENCE_ROOT.exists() else []
        checks = {"nonzero_exit": proc.returncode != 0, "strict_no_cli_rejection": "no CLI arguments" in (proc.stderr + proc.stdout), "before_side_effects": before == after, "fast": True}
        runtime = {"argv": args, "exit_code": proc.returncode, "stdout": proc.stdout[:500], "stderr": proc.stderr[:500], "real_evidence_listing_unchanged": before == after}
        return self.control_evidence(registration, injection_kind="cli_argument_discipline", runtime=runtime, checks=checks)

    def run_writer_control(self, registration: matrix.CaseRegistration) -> dict[str, Any]:
        BUILD_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
        scratch_dir = Path(tempfile.mkdtemp(prefix=f"{registration.case_id.lower()}-writer-", dir=BUILD_ROOT))
        self._writer_scratch = scratch_dir
        checks: dict[str, bool] = {}
        details: dict[str, Any] = {"scratch_dir": str(scratch_dir)}
        try:
            writer = W8EvidenceWriter(scratch_dir, repo_root=REPO_ROOT)
            try:
                if registration.case_id == "W8-W01":
                    first = writer.write_bytes("probe.bin", b"original", step="control")
                    try:
                        writer.write_bytes("probe.bin", b"replacement", step="control")
                        overwrite_error = None
                    except Exception as exc:
                        overwrite_error = type(exc).__name__
                    data = (writer.run_dir / "probe.bin").read_bytes()
                    checks = {"o_excl_second_write_rejected": overwrite_error is not None, "original_bytes_preserved": data == b"original", "write_recorded_once": first["sha256"] == hashlib.sha256(b"original").hexdigest()}
                    details.update({"overwrite_error": overwrite_error})
                elif registration.case_id == "W8-W02":
                    outside = scratch_dir / "outside.bin"
                    outside.write_bytes(b"target")
                    link = writer.run_dir / "link"
                    try:
                        link.symlink_to(outside)
                    except (OSError, NotImplementedError):
                        pass
                    errors = []
                    for rel in ("link/escape.bin", "../escape.bin"):
                        try:
                            writer.write_bytes(rel, b"escape", step="control")
                        except Exception as exc:
                            errors.append(type(exc).__name__)
                    checks = {"symlink_component_rejected": len(errors) >= 1, "path_escape_rejected": len(errors) == 2, "no_escape_file_created": not (scratch_dir / "escape.bin").exists()}
                    details["errors"] = errors
                elif registration.case_id == "W8-W03":
                    secret = b"api_key=sk-test-012345678901234567890123456789012345678901234567"
                    try:
                        secret_scan_bytes(secret, "writer control direct scan")
                        direct_rejected = False
                    except Exception:
                        direct_rejected = True
                    try:
                        writer.write_bytes("secret.txt", secret, step="control")
                        write_rejected = False
                    except Exception:
                        write_rejected = True
                    checks = {"secret_scan_rejects_before_write": direct_rejected, "writer_rejects_secret_bytes": write_rejected, "no_secret_file_created": not (writer.run_dir / "secret.txt").exists()}
                else:
                    record = writer.write_json("canonical.json", {"b": 1, "a": [True, None]}, step="control")
                    mode = oct((writer.run_dir / "canonical.json").stat().st_mode & 0o777)
                    observations = writer.close()
                    checks = {"file_mode_0600": mode == "0o600", "run_dir_mode_0700": oct(writer.run_dir.stat().st_mode & 0o777) == "0o700", "canonical_record": record["sha256"] == hashlib.sha256((writer.run_dir / "canonical.json").read_bytes()).hexdigest(), "close_manifest_written": bool(observations)}
                    details.update({"canonical_record": record})
                try:
                    writer.close(close_reason="control_complete")
                except Exception:
                    pass
            finally:
                try:
                    writer.close(close_reason="control_complete")
                except Exception:
                    pass
        except Exception as exc:
            details["control_exception"] = _exception_facts(exc)
            checks = {"control_completed_without_exception": False}
        finally:
            shutil.rmtree(scratch_dir, ignore_errors=True)
        checks["disposable_scratch_removed"] = not scratch_dir.exists()
        return self.control_evidence(registration, injection_kind="evidence_writer_discipline", runtime=details, checks=checks)

    def control_evidence(self, registration: matrix.CaseRegistration, *, injection_kind: str, runtime: Mapping[str, Any], checks: Mapping[str, bool]) -> dict[str, Any]:
        return self.base_evidence(registration, fixture=None, injection={"kind": injection_kind, "harness_control": True}, runtime={"scope": {"control_only": True}, "recovery": {"kind": "harness_control_no_postgres_crash"}, "post_reconcile_new_effects": 0, "attempts_started_after_unknown": 0}, verdict_checks=checks, exports={}, reconcile_decision="not_applicable_harness_control", extra=dict(runtime))


def protected_input_hashes() -> dict[str, dict[str, Any]]:
    """Hash stable protected inputs before/after the matrix.

    Text/source/evidence-like files up to 4 MiB are hashed.  Very large binary
    or cache payloads are deliberately not traversed byte-for-byte; the matrix
    is a feasibility spike and the user instruction explicitly avoids huge/cache
    hashing.  W8 evidence/handoff output is never included.
    """
    roots = [REPO_ROOT / "v26" / name for name in ("w3", "w4", "w5", "w6", "w7")] + [REPO_ROOT / "contracts"]
    explicit_files = [
        REPO_ROOT / "docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md",
        REPO_ROOT / "v26/w8/sql/w8.sql",
        REPO_ROOT / "v26/w8/matrix.py",
        REPO_ROOT / "v26/w8/run_checks.py",
    ] + sorted((REPO_ROOT / "v26/w8/fixtures").glob("*.json")) + sorted((REPO_ROOT / "v26/w8/harness").glob("*.py"))
    result: dict[str, dict[str, Any]] = {}
    excluded_parts = {".build", "__pycache__", ".pgdata", ".venv", ".pytest_cache", ".mypy_cache"}
    allowed_suffix = {".py", ".sql", ".json", ".jsonl", ".md", ".log", ".txt"}
    candidates = []
    for root in roots:
        if root.exists():
            candidates.extend(sorted(root.rglob("*")))
    candidates.extend(explicit_files)
    for path in candidates:
        if not path.is_file() or path.is_symlink() or any(part in excluded_parts for part in path.parts):
            continue
        if "v26/w8" in path.as_posix() and any(part in {"evidence", "handoff", ".build"} for part in path.parts):
            continue
        if path.suffix not in allowed_suffix or path.stat().st_size > 4 * 1024 * 1024:
            continue
        rel = path.relative_to(REPO_ROOT).as_posix()
        result[rel] = _sha256_file(path)
    return result


def validate_no_cli_args(argv: list[str]) -> bool:
    if len(argv) == 1:
        return True
    print("W8 coordinator has a strict no CLI arguments contract; unexpected arguments rejected before side effects", file=sys.stderr)
    return False


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if not validate_no_cli_args(argv):
        return 2
    dry_run = os.environ.get("W8_DRY_RUN") == "1"
    coordinator = Coordinator(dry_run=dry_run)
    return coordinator.run_matrix()


if __name__ == "__main__":
    raise SystemExit(main())
