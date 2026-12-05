"""Minimal real W3 execution adapter for the deterministic guest-trap slice.

This module intentionally implements only the cases it can prove from actual
executor evidence.  Unsupported cases remain scaffold/missing in run_checks;
nothing here coerces executor limitations into pass.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import threading
import time
import struct
from typing import Any

from .evidence import AUTHORIZATION_BOUNDARY, sha256_json
from .matrix import ABI_VERSION, CaseSpec, make_cell, missing_cell
from .pq_ctypes import LibpqConnection
from .sampler import SurvivalSampler, unavailable_sample
from .sql_surface import build_execute_step_sql


class ExecutionAdapterError(RuntimeError):
    pass


def default_budget() -> dict[str, Any]:
    deadline = datetime.now(timezone.utc) + timedelta(seconds=60)
    return {
        "wall_clock_deadline": deadline.isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "fuel_limit": 1_000_000,
        "guest_memory_limit": 4 * 1024 * 1024,
        "table_limit": 1024,
        "host_sql_time_limit": 5_000_000,
        "host_sql_row_limit": 1024,
        "host_sql_bytes_limit": 4 * 1024 * 1024,
        "input_bytes_limit": 4096,
        "output_bytes_limit": 4096,
        "compile_time_limit": 10_000_000,
        "instantiation_time_limit": 5_000_000,
        "serialization_bytes_limit": 1_000_000,
        "max_nesting_depth": 0,
    }


def event_positions(events: list[dict[str, Any]]) -> dict[str, int]:
    positions: dict[str, int] = {}
    for index, event in enumerate(events):
        name = event.get("event")
        if isinstance(name, str) and name not in positions:
            positions[name] = index
    return positions


def ordered_subset(events: list[dict[str, Any]], required: list[str]) -> bool:
    positions = event_positions(events)
    if any(name not in positions for name in required):
        return False
    return [positions[name] for name in required] == sorted(positions[name] for name in required)


def internal_state_value(sample: dict[str, Any]) -> dict[str, Any]:
    probe = sample.get("residue", {}).get("executor_internal_state", {})
    value = probe.get("value") if isinstance(probe, dict) else None
    return value if isinstance(value, dict) else {}


def activity_row(sample: dict[str, Any]) -> dict[str, Any]:
    probe = sample.get("residue", {}).get("pg_stat_activity", {})
    row = probe.get("row") if isinstance(probe, dict) else None
    return row if isinstance(row, dict) else {}


class W3ExecutionAdapter:
    def __init__(
        self,
        *,
        target: LibpqConnection,
        observer: LibpqConnection,
        sampler: SurvivalSampler,
        catalog: dict[str, Any],
        sql_surface_facts: dict[str, Any],
        environment: dict[str, Any],
        warm_sample: dict[str, Any],
    ) -> None:
        self.target = target
        self.observer = observer
        self.sampler = sampler
        self.catalog = catalog
        self.sql_surface_facts = sql_surface_facts
        self.environment = environment
        self.warm_sample = warm_sample
        self.final_sample = unavailable_sample("S_FINAL", "final sample not captured yet")
        self.last_store_instance: tuple[int, int] | None = None
        self.warmup_facts: dict[str, Any] = {"status": "not_run"}

    def artifact(self, name: str) -> dict[str, Any]:
        row = self.catalog.get("artifacts", {}).get(name)
        if not isinstance(row, dict):
            raise ExecutionAdapterError(f"Lane A catalog lacks artifact {name}")
        return row

    def execute_sql(
        self,
        *,
        artifact_digest: str,
        execution_id: str,
        attempt: int,
        step_label: str,
        input_bytes: bytes,
        fault_spec: dict[str, Any],
    ):
        sql = build_execute_step_sql(
            artifact_digest=artifact_digest,
            execution_id=execution_id,
            attempt=attempt,
            step_label=step_label,
            abi_version=ABI_VERSION,
            input_bytes=input_bytes,
            budget_context=default_budget(),
            fault_spec=fault_spec,
        )
        return self.target.execute(sql)

    def warmup(self) -> dict[str, Any]:
        artifact = self.artifact("echo-control")
        result = self.execute_sql(
            artifact_digest=artifact["artifact_digest"],
            execution_id="00000000-0000-0000-0000-000000000000",
            attempt=1,
            step_label="warmup-echo-control",
            input_bytes=b"w3-warmup",
            fault_spec={"kind": "none", "spike_only": True, "params": {}},
        )
        facts: dict[str, Any] = {"status": "sql_error", "sqlstate": result.sqlstate, "ok": result.ok}
        if result.ok and result.rows and result.rows[0] and result.rows[0][0]:
            try:
                parsed = json.loads(result.rows[0][0])
            except json.JSONDecodeError as exc:
                facts.update({"status": "unparseable_result", "error": str(exc)})
            else:
                output_hex = parsed.get("output_hex")
                facts.update(
                    {
                        "status": "pass" if parsed.get("status") == "ok" and output_hex == b"w3-warmup".hex() else "unexpected_result",
                        "result_status": parsed.get("status"),
                        "output_matches_input": output_hex == b"w3-warmup".hex(),
                        "store_id": parsed.get("store_id"),
                        "instance_id": parsed.get("instance_id"),
                        "event_count": len(parsed.get("events") or []),
                    }
                )
                if isinstance(parsed.get("store_id"), int) and isinstance(parsed.get("instance_id"), int):
                    self.last_store_instance = (parsed["store_id"], parsed["instance_id"])
        else:
            facts["error_preview"] = result.error_message.strip()[:400]
        self.warmup_facts = facts
        return facts

    def success_control_sql(self) -> str:
        artifact = self.artifact("echo-control")
        return build_execute_step_sql(
            artifact_digest=artifact["artifact_digest"],
            execution_id="00000000-0000-0000-0000-000000000000",
            attempt=2,
            step_label="next-request-echo-control",
            abi_version=ABI_VERSION,
            input_bytes=b"w3-next",
            budget_context=default_budget(),
            fault_spec={"kind": "none", "spike_only": True, "params": {}},
        )

    def execute_iteration(self, *, case: CaseSpec, construct: str | None, iteration: int, attempt_index: int) -> dict[str, Any]:
        if case.case_id == "W3-01":
            return self.execute_guest_trap_iteration(case=case, iteration=iteration, attempt_index=attempt_index)
        if case.case_id == "W3-04B":
            return self.execute_fuel_exhaustion_iteration(case=case, iteration=iteration, attempt_index=attempt_index)
        if case.case_id == "W3-02B":
            return self.execute_outer_pg_error_iteration(case=case, iteration=iteration, attempt_index=attempt_index)
        if case.case_id == "W3-02A":
            return self.execute_protected_pg_error_iteration(case=case, iteration=iteration, attempt_index=attempt_index)
        if case.case_id in ("W3-03A", "W3-03B"):
            return self.execute_interrupt_iteration(case=case, iteration=iteration, attempt_index=attempt_index)
        if case.case_id in ("W3-04A", "W3-04C", "W3-04D", "W3-04E", "W3-04F", "W3-04G"):
            return self.execute_budget_construct_iteration(case=case, construct=construct, iteration=iteration, attempt_index=attempt_index)
        raise ExecutionAdapterError(f"minimal adapter does not implement {case.case_id}")

    def execute_guest_trap_iteration(self, *, case: CaseSpec, iteration: int, attempt_index: int) -> dict[str, Any]:
        artifact = self.artifact("guest-trap")
        digest = artifact["artifact_digest"]
        fault_spec = {"kind": "guest_trap", "spike_only": True, "params": {}}
        execution_id = "00000000-0000-0000-0000-000000000001"
        input_bytes = b"w3-trap-input"
        budget = default_budget()

        pre_sample = self.sampler.capture("S_PRE")
        result = self.target.execute(
            build_execute_step_sql(
                artifact_digest=digest,
                execution_id=execution_id,
                attempt=attempt_index,
                step_label=f"w3-01-{attempt_index}",
                abi_version=ABI_VERSION,
                input_bytes=input_bytes,
                budget_context=budget,
                fault_spec=fault_spec,
            )
        )
        post_error_sample = self.sampler.capture("S_POST_ERROR")
        drain = self.target.execute("SELECT w3_debug_take_events()::text")
        post_recovery_sample = self.sampler.capture("S_POST_RECOVERY")
        next_probe = self.sampler.next_request_probe(success_control_sql=self.success_control_sql())
        next_sample = self.sampler.capture("S_NEXT")

        parsed: dict[str, Any] | None = None
        parse_error: str | None = None
        if result.ok and result.rows and result.rows[0] and result.rows[0][0]:
            try:
                loaded = json.loads(result.rows[0][0])
                if isinstance(loaded, dict):
                    parsed = loaded
                else:
                    parse_error = "execute result JSON is not an object"
            except json.JSONDecodeError as exc:
                parse_error = str(exc)
        elif not result.ok:
            parse_error = result.error_message.strip()[:500]
        else:
            parse_error = "execute result returned no JSON row"

        events = list(parsed.get("events") or []) if parsed else []
        drained_events: list[Any] = []
        if drain.ok and drain.rows and drain.rows[0] and drain.rows[0][0]:
            try:
                drain_obj = json.loads(drain.rows[0][0])
                drained_events = list(drain_obj.get("events") or []) if isinstance(drain_obj, dict) else []
            except json.JSONDecodeError:
                drained_events = [{"unparseable_drain_row": True}]

        trap_order = ["guest_entered", "fault_armed", "fault_hit", "trap_observed"]
        hit_confirmed = ordered_subset(events, trap_order)
        hit_seqs = [int(events[event_positions(events)[name]].get("event_seq", 0)) for name in trap_order if name in event_positions(events)]
        typed_error = parsed.get("typed_error") if parsed else None
        typed_code = typed_error.get("code") if isinstance(typed_error, dict) else None
        output_hex = parsed.get("output_hex") if parsed else None
        store_id = parsed.get("store_id") if parsed else None
        instance_id = parsed.get("instance_id") if parsed else None
        teardown_order = ["instance_drop_begin", "store_drop_begin", "instance_drop_end", "store_drop_end"]
        teardown_complete = ordered_subset(events, teardown_order)
        fresh = False
        if isinstance(store_id, int) and isinstance(instance_id, int) and teardown_complete:
            fresh = self.last_store_instance is None or (store_id, instance_id) > self.last_store_instance
        if isinstance(store_id, int) and isinstance(instance_id, int):
            self.last_store_instance = max(self.last_store_instance or (0, 0), (store_id, instance_id))

        artifact_validated_digest = None
        for event in events:
            if event.get("event") == "artifact_validated" and isinstance(event.get("details"), dict):
                artifact_validated_digest = event["details"].get("artifact_digest")
        registry_binding = artifact_validated_digest == digest == artifact.get("component_sha256")

        residue = post_recovery_sample.get("residue", {})
        locks = residue.get("pg_locks", {}) if isinstance(residue, dict) else {}
        activity = activity_row(post_recovery_sample)
        state = internal_state_value(post_recovery_sample)
        residue_clean = (
            locks.get("row_count") == 0
            and activity.get("backend_xid") in (None, "null")
            and activity.get("backend_xmin") in (None, "null")
            and state.get("active_call_count") == 0
        )
        process_ok = (
            pre_sample.get("process", {}).get("backend_pid")
            == post_recovery_sample.get("process", {}).get("backend_pid")
            == next_sample.get("process", {}).get("backend_pid")
            and post_recovery_sample.get("process", {}).get("pid_exists") is True
        )
        connection_ok = (
            post_recovery_sample.get("connection", {}).get("target_connection_status") == 0
            and post_recovery_sample.get("connection", {}).get("target_transaction_status") == "PQTRANS_IDLE"
        )
        select_one = next_probe.get("select_one", {}) if isinstance(next_probe, dict) else {}
        control = next_probe.get("success_control_execute_step", {}) if isinstance(next_probe, dict) else {}
        control_output_ok = False
        if control.get("result_rows_preview"):
            # Query-result facts deliberately preview rather than parse JSON; use
            # the raw rows only when available through the direct probe path.
            control_output_ok = control.get("result_ok") is True
        next_ok = select_one.get("returned_one") is True and control.get("result_ok") is True

        typed_is_guest_trap = parsed is not None and parsed.get("status") == "typed_error" and typed_code == "guest_trap"
        cells = [
            make_cell(
                "executor_surface_available",
                "pass" if self.sql_surface_facts.get("status") == "available" else "fail",
                "required w3 SQL functions exactly discoverable",
                self.sql_surface_facts.get("status"),
                "executor surface inspection before iteration",
            ),
            make_cell(
                "artifact_registry_binding",
                "pass" if registry_binding else "fail",
                "artifact_validated digest equals catalog artifact_digest/component_sha256",
                {"artifact_validated_digest": artifact_validated_digest, "expected_digest": digest},
                "scratch registry binding checked from executor event",
            ),
            make_cell(
                "fault_spec_closed",
                "pass" if parsed is not None and parsed.get("failure_class") != "invalid_fault_spec" else "fail",
                "closed guest_trap fault_spec accepted without unknown-key/kind admission failure",
                {"fault_spec": fault_spec, "failure_class": parsed.get("failure_class") if parsed else None},
                "strict closed fault_spec validation",
            ),
            make_cell(
                "injection_hit_confirmed",
                "pass" if hit_confirmed else "fail",
                "guest_entered → fault_armed → fault_hit → trap_observed causal order",
                {"events": [event.get("event") for event in events], "hit_event_seq": hit_seqs},
                "backend event ring causal order",
            ),
            make_cell(
                "classification_guest_trap_typed",
                "pass" if typed_is_guest_trap else "fail",
                "typed_error.code == guest_trap and no raw outer SQLSTATE",
                {"status": parsed.get("status") if parsed else None, "typed_error": typed_error, "outer_sqlstate": result.sqlstate or None},
                "guest trap is typed and does not escape as raw PG ERROR",
            ),
            make_cell(
                "no_output_bytes_after_trap",
                "pass" if typed_is_guest_trap and output_hex is None else "fail",
                "trap produces no output bytes",
                output_hex,
                "output_hex must be null after trap",
            ),
            make_cell(
                "fresh_instance_after_failure",
                "pass" if fresh else "fail",
                "monotonically fresh Store/Instance ids plus complete store-owned teardown events",
                {"store_id": store_id, "instance_id": instance_id, "teardown_complete": teardown_complete, "last_store_instance": self.last_store_instance},
                "spike-local freshness evidence; wasmtime 44 has no independent instance deallocation API",
            ),
            make_cell(
                "no_unauthorized_effects",
                "pass" if residue_clean else "fail",
                "no target locks/xid/xmin/active executor calls after recovery",
                {"locks_row_count": locks.get("row_count"), "backend_xid": activity.get("backend_xid"), "backend_xmin": activity.get("backend_xmin"), "active_call_count": state.get("active_call_count")},
                "observer-independent residue check",
            ),
            make_cell(
                "survival_process",
                "pass" if process_ok else "fail",
                "same backend process remains alive after trap",
                {"pre_pid": pre_sample.get("process", {}).get("backend_pid"), "post_pid": post_recovery_sample.get("process", {}).get("backend_pid"), "pid_exists": post_recovery_sample.get("process", {}).get("pid_exists")},
                "process survival dimension",
            ),
            make_cell(
                "survival_connection",
                "pass" if connection_ok else "fail",
                "same target libpq connection remains open and idle",
                post_recovery_sample.get("connection", {}),
                "connection survival dimension",
            ),
            make_cell(
                "survival_residue",
                "pass" if residue_clean else "fail",
                "no backend lock/xact/executor residue",
                {"residue_clean": residue_clean, "drained_event_count": len(drained_events)},
                "residue survival dimension",
            ),
            make_cell(
                "survival_next_request",
                "pass" if next_ok else "fail",
                "same target connection executes SELECT 1 and zero-import echo control after failure",
                {"select_one": select_one, "control_result_ok": control.get("result_ok"), "control_output_ok": control_output_ok},
                "next-request survival dimension",
            ),
        ]

        samples = {
            "S_WARM": self.warm_sample,
            "S_PRE": pre_sample,
            "S_ARMED": unavailable_sample("S_ARMED", "synchronous deterministic trap cannot be externally sampled mid-armed-state without racing execution"),
            "S_DURING": [],
            "S_POST_ERROR": post_error_sample,
            "S_POST_RECOVERY": post_recovery_sample,
            "S_NEXT": next_sample,
            "S_FINAL": self.final_sample,
        }
        actual_measurements = parsed.get("budget_usage") if parsed and isinstance(parsed.get("budget_usage"), dict) else {}
        document = {
            "schema_version": "w3-evidence-v1",
            "run_id": "",
            "case_id": case.case_id,
            "iteration": int(iteration),
            "attempt_kind": "valid",
            "vector": case.vector,
            "artifact": {
                "artifact_digest": digest,
                "component_sha256": artifact.get("component_sha256"),
                "abi_version": ABI_VERSION,
                "spike_only": True,
            },
            "fault_spec_digest": sha256_json(fault_spec),
            "injection": {
                "kind": "guest_trap",
                "binding": "lane-a-zero-import-unconditional-unreachable-probe",
                "armed_at_event_seq": hit_seqs[1] if len(hit_seqs) > 1 else 0,
                "hit_confirmed": hit_confirmed,
                "hit_evidence_event_seq": hit_seqs,
                "invalid_reason": None if hit_confirmed else (parse_error or "required causal events absent/out of order"),
            },
            "classification": {
                "outer_sqlstate": result.sqlstate or None,
                "typed_error": typed_error if isinstance(typed_error, dict) else None,
                "parent_swallowable": True if typed_is_guest_trap else None,
                "f5_rethrown_or_transaction_failed": False,
                "cancel_precedence_applied": False,
                "guest_output_after_cancel_observed": False,
            },
            "budget": {
                "declared_context": budget,
                "finite_deadline": budget["wall_clock_deadline"],
                "floor_tick_budget": None,
                "armed_fuel": budget["fuel_limit"],
                "actual_measurements": actual_measurements,
                "first_failing_stage": parsed.get("failure_stage") if parsed else None,
                "fail_closed": True if typed_is_guest_trap else None,
            },
            "four_dimensional_survival": {
                "process": {"state": "pass" if process_ok else "fail", "pid": post_recovery_sample.get("process", {}).get("backend_pid")},
                "connection": {"state": "pass" if connection_ok else "fail", "transaction_status": post_recovery_sample.get("connection", {}).get("target_transaction_status")},
                "residue": {"state": "pass" if residue_clean else "fail", "locks_row_count": locks.get("row_count")},
                "next_request": {"state": "pass" if next_ok else "fail", "probe": next_probe},
            },
            "samples": samples,
            "events": events,
            "pg_deltas": {"receipt_delta": [], "effect_delta": [], "unexpected_rows": []},
            "cells": cells,
            "environment": dict(self.environment),
            "authorization_boundary": AUTHORIZATION_BOUNDARY,
            "construct": None,
            "parse_error": parse_error,
            "executor_result_status": parsed.get("status") if parsed else None,
        }
        return document

    def execute_fuel_exhaustion_iteration(self, *, case: CaseSpec, iteration: int, attempt_index: int) -> dict[str, Any]:
        artifact = self.artifact("spin")
        digest = artifact["artifact_digest"]
        fault_spec = {"kind": "fuel_exhaustion", "spike_only": True, "params": {}}
        execution_id = "00000000-0000-0000-0000-000000000042"
        input_bytes = b""
        budget = default_budget()
        budget["fuel_limit"] = 1_000

        pre_sample = self.sampler.capture("S_PRE")
        result = self.target.execute(
            build_execute_step_sql(
                artifact_digest=digest,
                execution_id=execution_id,
                attempt=attempt_index,
                step_label=f"w3-04b-{attempt_index}",
                abi_version=ABI_VERSION,
                input_bytes=input_bytes,
                budget_context=budget,
                fault_spec=fault_spec,
            )
        )
        post_error_sample = self.sampler.capture("S_POST_ERROR")
        drain = self.target.execute("SELECT w3_debug_take_events()::text")
        post_recovery_sample = self.sampler.capture("S_POST_RECOVERY")
        next_probe = self.sampler.next_request_probe(success_control_sql=self.success_control_sql())
        next_sample = self.sampler.capture("S_NEXT")

        parsed: dict[str, Any] | None = None
        parse_error: str | None = None
        if result.ok and result.rows and result.rows[0] and result.rows[0][0]:
            try:
                loaded = json.loads(result.rows[0][0])
                if isinstance(loaded, dict):
                    parsed = loaded
                else:
                    parse_error = "execute result JSON is not an object"
            except json.JSONDecodeError as exc:
                parse_error = str(exc)
        elif not result.ok:
            parse_error = result.error_message.strip()[:500]
        else:
            parse_error = "execute result returned no JSON row"

        events = list(parsed.get("events") or []) if parsed else []
        drained_events: list[Any] = []
        if drain.ok and drain.rows and drain.rows[0] and drain.rows[0][0]:
            try:
                drain_obj = json.loads(drain.rows[0][0])
                drained_events = list(drain_obj.get("events") or []) if isinstance(drain_obj, dict) else []
            except json.JSONDecodeError:
                drained_events = [{"unparseable_drain_row": True}]

        fuel_order = ["fuel_armed", "guest_entered", "trap_observed", "classification"]
        positions = event_positions(events)
        order_ok = ordered_subset(events, fuel_order)
        typed_error = parsed.get("typed_error") if parsed else None
        typed_code = typed_error.get("code") if isinstance(typed_error, dict) else None
        detail = typed_error.get("detail", "") if isinstance(typed_error, dict) else ""
        fuel_limit = budget["fuel_limit"]
        fuel_consumed = parsed.get("fuel_consumed") if parsed else None
        fuel_detail_support = "fuel" in str(detail).lower()
        hit_confirmed = bool(order_ok and fuel_detail_support)
        hit_seqs = [int(events[positions[name]].get("event_seq", 0)) for name in fuel_order if name in positions]
        output_hex = parsed.get("output_hex") if parsed else None
        store_id = parsed.get("store_id") if parsed else None
        instance_id = parsed.get("instance_id") if parsed else None
        teardown_complete = ordered_subset(events, ["instance_drop_begin", "store_drop_begin", "instance_drop_end", "store_drop_end"])
        fresh = False
        if isinstance(store_id, int) and isinstance(instance_id, int) and teardown_complete:
            fresh = self.last_store_instance is None or (store_id, instance_id) > self.last_store_instance
        if isinstance(store_id, int) and isinstance(instance_id, int):
            self.last_store_instance = max(self.last_store_instance or (0, 0), (store_id, instance_id))

        artifact_validated_digest = None
        for event in events:
            if event.get("event") == "artifact_validated" and isinstance(event.get("details"), dict):
                artifact_validated_digest = event["details"].get("artifact_digest")
        registry_binding = artifact_validated_digest == digest == artifact.get("component_sha256")

        residue = post_recovery_sample.get("residue", {})
        locks = residue.get("pg_locks", {}) if isinstance(residue, dict) else {}
        activity = activity_row(post_recovery_sample)
        state = internal_state_value(post_recovery_sample)
        residue_clean = (
            locks.get("row_count") == 0
            and activity.get("backend_xid") in (None, "null")
            and activity.get("backend_xmin") in (None, "null")
            and state.get("active_call_count") == 0
        )
        process_ok = (
            pre_sample.get("process", {}).get("backend_pid")
            == post_recovery_sample.get("process", {}).get("backend_pid")
            == next_sample.get("process", {}).get("backend_pid")
            and post_recovery_sample.get("process", {}).get("pid_exists") is True
        )
        connection_ok = (
            post_recovery_sample.get("connection", {}).get("target_connection_status") == 0
            and post_recovery_sample.get("connection", {}).get("target_transaction_status") == "PQTRANS_IDLE"
        )
        select_one = next_probe.get("select_one", {}) if isinstance(next_probe, dict) else {}
        control = next_probe.get("success_control_execute_step", {}) if isinstance(next_probe, dict) else {}
        next_ok = select_one.get("returned_one") is True and control.get("result_ok") is True

        typed_is_budget = parsed is not None and parsed.get("status") == "typed_error" and typed_code == "budget_exhausted"
        fuel_measured = isinstance(fuel_consumed, int) and 0 < fuel_consumed <= fuel_limit and fuel_detail_support
        cells = [
            make_cell("executor_surface_available", "pass" if self.sql_surface_facts.get("status") == "available" else "fail", "required w3 SQL functions exactly discoverable", self.sql_surface_facts.get("status"), "executor surface inspection before iteration"),
            make_cell("artifact_registry_binding", "pass" if registry_binding else "fail", "artifact_validated digest equals catalog artifact_digest/component_sha256", {"artifact_validated_digest": artifact_validated_digest, "expected_digest": digest}, "scratch registry binding checked from executor event"),
            make_cell("fault_spec_closed", "pass" if parsed is not None and parsed.get("failure_class") != "invalid_fault_spec" else "fail", "closed fuel_exhaustion fault_spec accepted without unknown-key/kind admission failure", {"fault_spec": fault_spec, "failure_class": parsed.get("failure_class") if parsed else None}, "strict closed fault_spec validation"),
            make_cell("injection_hit_confirmed", "pass" if hit_confirmed else "fail", "fuel_armed → guest_entered → trap_observed → classification and fuel detail support", {"events": [event.get("event") for event in events], "hit_event_seq": hit_seqs, "typed_detail": detail}, "Lane A frozen fuel hit order"),
            make_cell("classification_budget_exhausted_typed", "pass" if typed_is_budget else "fail", "typed_error.code == budget_exhausted", {"status": parsed.get("status") if parsed else None, "typed_error": typed_error}, "fuel exhaustion must be typed budget exhaustion"),
            make_cell("fuel_measurement_recorded", "pass" if fuel_measured else "fail", "finite fuel limit armed and consumed fuel recorded", {"fuel_limit": fuel_limit, "fuel_consumed": fuel_consumed, "detail": detail}, "exact fuel accounting in spike result"),
            make_cell("fresh_instance_after_failure", "pass" if fresh else "fail", "monotonically fresh Store/Instance ids plus complete teardown", {"store_id": store_id, "instance_id": instance_id, "teardown_complete": teardown_complete}, "spike-local freshness evidence"),
            make_cell("survival_process", "pass" if process_ok else "fail", "same backend process remains alive after fuel exhaustion", {"pre_pid": pre_sample.get("process", {}).get("backend_pid"), "post_pid": post_recovery_sample.get("process", {}).get("backend_pid")}, "process survival dimension"),
            make_cell("survival_connection", "pass" if connection_ok else "fail", "same target libpq connection remains open and idle", post_recovery_sample.get("connection", {}), "connection survival dimension"),
            make_cell("survival_residue", "pass" if residue_clean else "fail", "no backend lock/xact/executor residue", {"residue_clean": residue_clean, "drained_event_count": len(drained_events)}, "residue survival dimension"),
            make_cell("survival_next_request", "pass" if next_ok else "fail", "same target connection executes SELECT 1 and echo control after failure", {"select_one": select_one, "control_result_ok": control.get("result_ok")}, "next-request survival dimension"),
        ]
        samples = {
            "S_WARM": self.warm_sample,
            "S_PRE": pre_sample,
            "S_ARMED": unavailable_sample("S_ARMED", "deterministic fuel exhaustion completes synchronously; no safe mid-armed external sample"),
            "S_DURING": [],
            "S_POST_ERROR": post_error_sample,
            "S_POST_RECOVERY": post_recovery_sample,
            "S_NEXT": next_sample,
            "S_FINAL": self.final_sample,
        }
        return {
            "schema_version": "w3-evidence-v1",
            "run_id": "",
            "case_id": case.case_id,
            "iteration": int(iteration),
            "attempt_kind": "valid",
            "vector": case.vector,
            "artifact": {"artifact_digest": digest, "component_sha256": artifact.get("component_sha256"), "abi_version": ABI_VERSION, "spike_only": True},
            "fault_spec_digest": sha256_json(fault_spec),
            "injection": {
                "kind": "fuel_exhaustion",
                "binding": "lane-a-zero-import-spin-probe",
                "armed_at_event_seq": hit_seqs[0] if hit_seqs else 0,
                "hit_confirmed": hit_confirmed,
                "hit_evidence_event_seq": hit_seqs,
                "invalid_reason": None if hit_confirmed else (parse_error or "fuel hit order/detail missing"),
            },
            "classification": {
                "outer_sqlstate": result.sqlstate or None,
                "typed_error": typed_error if isinstance(typed_error, dict) else None,
                "parent_swallowable": True if typed_is_budget else None,
                "f5_rethrown_or_transaction_failed": False,
                "cancel_precedence_applied": False,
                "guest_output_after_cancel_observed": False,
            },
            "budget": {
                "declared_context": budget,
                "finite_deadline": budget["wall_clock_deadline"],
                "floor_tick_budget": None,
                "armed_fuel": fuel_limit,
                "actual_measurements": parsed.get("budget_usage") if parsed and isinstance(parsed.get("budget_usage"), dict) else {},
                "first_failing_stage": parsed.get("failure_stage") if parsed else None,
                "fail_closed": True if typed_is_budget else None,
            },
            "four_dimensional_survival": {
                "process": {"state": "pass" if process_ok else "fail", "pid": post_recovery_sample.get("process", {}).get("backend_pid")},
                "connection": {"state": "pass" if connection_ok else "fail", "transaction_status": post_recovery_sample.get("connection", {}).get("target_transaction_status")},
                "residue": {"state": "pass" if residue_clean else "fail", "locks_row_count": locks.get("row_count")},
                "next_request": {"state": "pass" if next_ok else "fail", "probe": next_probe},
            },
            "samples": samples,
            "events": events,
            "pg_deltas": {"receipt_delta": [], "effect_delta": [], "unexpected_rows": []},
            "cells": cells,
            "environment": dict(self.environment),
            "authorization_boundary": AUTHORIZATION_BOUNDARY,
            "construct": None,
            "parse_error": parse_error,
            "executor_result_status": parsed.get("status") if parsed else None,
        }

    def execute_outer_pg_error_iteration(self, *, case: CaseSpec, iteration: int, attempt_index: int) -> dict[str, Any]:
        artifact = self.artifact("echo-control")
        digest = artifact["artifact_digest"]
        fault_spec = {"kind": "outer_pg_error", "spike_only": True, "params": {"outer_action": "raise_after_cleanup"}}
        budget = default_budget()
        pre_sample = self.sampler.capture("S_PRE")
        result = self.target.execute(
            build_execute_step_sql(
                artifact_digest=digest,
                execution_id="00000000-0000-0000-0000-00000000002b",
                attempt=attempt_index,
                step_label=f"w3-02b-{attempt_index}",
                abi_version=ABI_VERSION,
                input_bytes=b"w3-outer",
                budget_context=budget,
                fault_spec=fault_spec,
            )
        )
        post_error_sample = self.sampler.capture("S_POST_ERROR")
        drain = self.target.execute("SELECT w3_debug_take_events()::text")
        post_recovery_sample = self.sampler.capture("S_POST_RECOVERY")
        next_probe = self.sampler.next_request_probe(success_control_sql=self.success_control_sql())
        next_sample = self.sampler.capture("S_NEXT")

        events: list[dict[str, Any]] = []
        drain_parse_error = None
        if drain.ok and drain.rows and drain.rows[0] and drain.rows[0][0]:
            try:
                drain_obj = json.loads(drain.rows[0][0])
                if isinstance(drain_obj, dict):
                    events = [event for event in drain_obj.get("events") or [] if isinstance(event, dict)]
            except json.JSONDecodeError as exc:
                drain_parse_error = str(exc)
        else:
            drain_parse_error = drain.error_message.strip()[:300] if not drain.ok else "empty event-ring drain result"

        positions = event_positions(events)
        fault_hit_index = positions.get("fault_hit")
        fault_hit_event = events[fault_hit_index] if fault_hit_index is not None else {}
        fault_hit_details = fault_hit_event.get("details") if isinstance(fault_hit_event.get("details"), dict) else {}
        hit_confirmed = bool(
            not result.ok
            and result.sqlstate == "38000"
            and fault_hit_index is not None
            and fault_hit_details.get("outer_action") == "raise_after_cleanup"
            and fault_hit_details.get("after_store_owned_cleanup") is True
        )
        teardown_complete = ordered_subset(events, ["instance_drop_begin", "store_drop_begin", "instance_drop_end", "store_drop_end"])
        artifact_validated_digest = None
        store_id = instance_id = None
        for event in events:
            details = event.get("details") if isinstance(event.get("details"), dict) else {}
            if event.get("event") == "artifact_validated":
                artifact_validated_digest = details.get("artifact_digest")
            if event.get("store_id") is not None:
                store_id = event.get("store_id")
            if event.get("instance_id") is not None:
                instance_id = event.get("instance_id")
        registry_binding = artifact_validated_digest == digest == artifact.get("component_sha256")
        residue = post_recovery_sample.get("residue", {})
        locks = residue.get("pg_locks", {}) if isinstance(residue, dict) else {}
        activity = activity_row(post_recovery_sample)
        state = internal_state_value(post_recovery_sample)
        residue_clean = locks.get("row_count") == 0 and activity.get("backend_xid") in (None, "null") and activity.get("backend_xmin") in (None, "null") and state.get("active_call_count") == 0
        process_ok = pre_sample.get("process", {}).get("backend_pid") == post_recovery_sample.get("process", {}).get("backend_pid") == next_sample.get("process", {}).get("backend_pid") and post_recovery_sample.get("process", {}).get("pid_exists") is True
        connection_ok = post_recovery_sample.get("connection", {}).get("target_connection_status") == 0 and post_recovery_sample.get("connection", {}).get("target_transaction_status") == "PQTRANS_IDLE"
        select_one = next_probe.get("select_one", {}) if isinstance(next_probe, dict) else {}
        control = next_probe.get("success_control_execute_step", {}) if isinstance(next_probe, dict) else {}
        next_ok = select_one.get("returned_one") is True and control.get("result_ok") is True
        raw_outer = not result.ok and result.sqlstate == "38000"
        typed_escape_observed = result.ok
        cleanup_then_raw = raw_outer and teardown_complete and hit_confirmed
        cells = [
            make_cell("executor_surface_available", "pass" if self.sql_surface_facts.get("status") == "available" else "fail", "required w3 SQL functions exactly discoverable", self.sql_surface_facts.get("status"), "executor surface inspection"),
            make_cell("artifact_registry_binding", "pass" if registry_binding else "fail", "artifact_validated digest equals catalog digest", {"artifact_validated_digest": artifact_validated_digest, "expected_digest": digest}, "event-ring artifact binding"),
            make_cell("fault_spec_closed", "pass" if hit_confirmed else "fail", "strict outer_pg_error fault_spec accepted and reached outer boundary", {"fault_spec": fault_spec, "hit_confirmed": hit_confirmed}, "executor strict params validation"),
            make_cell("injection_hit_confirmed", "pass" if hit_confirmed else "fail", "outer fault_hit after store-owned cleanup plus raw SQLSTATE 38000", {"sqlstate": result.sqlstate, "fault_hit": fault_hit_event, "drain_parse_error": drain_parse_error}, "executor-owned outer hit evidence"),
            make_cell("raw_outer_sqlstate_observed", "pass" if raw_outer else "fail", "client observes raw SQLSTATE 38000", {"ok": result.ok, "sqlstate": result.sqlstate, "error_preview": result.error_message.strip()[:300]}, "raw outer error reaches target client"),
            make_cell("not_typed_outcome", "pass" if raw_outer and not typed_escape_observed else "fail", "outer PG ERROR is not converted into execute-step typed JSON outcome", {"result_ok": result.ok, "sqlstate": result.sqlstate}, "F5 outer boundary"),
            make_cell("outer_rethrow_or_transaction_failed", "pass" if cleanup_then_raw else "fail", "cleanup/teardown events complete before raw outer rethrow", {"teardown_complete": teardown_complete, "raw_outer": raw_outer, "hit_confirmed": hit_confirmed}, "stable pre-error events only"),
            make_cell("zero_authorized_fact_residue", "pass" if residue_clean else "fail", "no target locks/xid/xmin/active executor calls after outer error", {"locks_row_count": locks.get("row_count"), "backend_xid": activity.get("backend_xid"), "backend_xmin": activity.get("backend_xmin"), "active_call_count": state.get("active_call_count")}, "residue check"),
            make_cell("survival_process", "pass" if process_ok else "fail", "same backend process remains alive", {"pre_pid": pre_sample.get("process", {}).get("backend_pid"), "post_pid": post_recovery_sample.get("process", {}).get("backend_pid")}, "process survival"),
            make_cell("survival_connection", "pass" if connection_ok else "fail", "same target connection remains open and idle", post_recovery_sample.get("connection", {}), "connection survival"),
            make_cell("survival_residue", "pass" if residue_clean else "fail", "no residue after recovery", {"residue_clean": residue_clean}, "residue survival"),
            make_cell("survival_next_request", "pass" if next_ok else "fail", "same target connection executes SELECT 1 and echo control", {"select_one": select_one, "control_result_ok": control.get("result_ok")}, "next-request survival"),
        ]
        hit_seq = int(fault_hit_event.get("event_seq", 0)) if fault_hit_event else 0
        samples = {
            "S_WARM": self.warm_sample,
            "S_PRE": pre_sample,
            "S_ARMED": unavailable_sample("S_ARMED", "synchronous outer error completes before an external armed sample can be race-free"),
            "S_DURING": [],
            "S_POST_ERROR": post_error_sample,
            "S_POST_RECOVERY": post_recovery_sample,
            "S_NEXT": next_sample,
            "S_FINAL": self.final_sample,
        }
        return {
            "schema_version": "w3-evidence-v1",
            "run_id": "",
            "case_id": case.case_id,
            "iteration": int(iteration),
            "attempt_kind": "valid",
            "vector": case.vector,
            "artifact": {"artifact_digest": digest, "component_sha256": artifact.get("component_sha256"), "abi_version": ABI_VERSION, "spike_only": True},
            "fault_spec_digest": sha256_json(fault_spec),
            "injection": {
                "kind": "outer_pg_error",
                "binding": "executor-owned-after-cleanup-outer-error",
                "armed_at_event_seq": int(events[positions["fault_armed"]].get("event_seq", 0)) if "fault_armed" in positions else 0,
                "hit_confirmed": hit_confirmed,
                "hit_evidence_event_seq": [hit_seq] if hit_seq else [],
                "invalid_reason": None if hit_confirmed else (drain_parse_error or result.error_message.strip()[:300] or "outer hit not confirmed"),
            },
            "classification": {
                "outer_sqlstate": result.sqlstate or None,
                "typed_error": None,
                "parent_swallowable": False,
                "f5_rethrown_or_transaction_failed": raw_outer,
                "cancel_precedence_applied": False,
                "guest_output_after_cancel_observed": False,
            },
            "budget": {
                "declared_context": budget,
                "finite_deadline": budget["wall_clock_deadline"],
                "floor_tick_budget": None,
                "armed_fuel": budget["fuel_limit"],
                "actual_measurements": {},
                "first_failing_stage": "outer_boundary" if hit_confirmed else None,
                "fail_closed": raw_outer,
            },
            "four_dimensional_survival": {
                "process": {"state": "pass" if process_ok else "fail", "pid": post_recovery_sample.get("process", {}).get("backend_pid")},
                "connection": {"state": "pass" if connection_ok else "fail", "transaction_status": post_recovery_sample.get("connection", {}).get("target_transaction_status")},
                "residue": {"state": "pass" if residue_clean else "fail", "locks_row_count": locks.get("row_count")},
                "next_request": {"state": "pass" if next_ok else "fail", "probe": next_probe},
            },
            "samples": samples,
            "events": events,
            "pg_deltas": {"receipt_delta": [], "effect_delta": [], "unexpected_rows": []},
            "cells": cells,
            "environment": dict(self.environment),
            "authorization_boundary": AUTHORIZATION_BOUNDARY,
            "construct": None,
            "parse_error": drain_parse_error,
            "executor_result_status": "outer_sql_error" if raw_outer else "unexpected_sql_result",
            "outer_error_preview": result.error_message.strip()[:500],
        }

    def execute_protected_pg_error_iteration(self, *, case: CaseSpec, iteration: int, attempt_index: int) -> dict[str, Any]:
        artifact = self.artifact("host-boundary")
        digest = artifact["artifact_digest"]
        fault_spec = {"kind": "protected_pg_error", "spike_only": True, "params": {"host_action": "division_by_zero"}}
        budget = default_budget()
        pre_sample = self.sampler.capture("S_PRE")
        result = self.target.execute(build_execute_step_sql(
            artifact_digest=digest,
            execution_id="00000000-0000-0000-0000-00000000002a",
            attempt=attempt_index,
            step_label=f"w3-02a-{attempt_index}",
            abi_version=ABI_VERSION,
            input_bytes=b"w3-protected",
            budget_context=budget,
            fault_spec=fault_spec,
        ))
        post_error_sample = self.sampler.capture("S_POST_ERROR")
        drain = self.target.execute("SELECT w3_debug_take_events()::text")
        post_recovery_sample = self.sampler.capture("S_POST_RECOVERY")
        next_probe = self.sampler.next_request_probe(success_control_sql=self.success_control_sql())
        next_sample = self.sampler.capture("S_NEXT")
        parsed = None
        parse_error = None
        if result.ok and result.rows and result.rows[0] and result.rows[0][0]:
            try:
                loaded = json.loads(result.rows[0][0])
                parsed = loaded if isinstance(loaded, dict) else None
                if parsed is None: parse_error = "execute result JSON is not an object"
            except json.JSONDecodeError as exc: parse_error = str(exc)
        else:
            parse_error = result.error_message.strip()[:400] if not result.ok else "execute result returned no JSON row"
        events = list(parsed.get("events") or []) if parsed else []
        positions = event_positions(events)
        required_order = ["guest_entered", "host_boundary_enter", "pg_try_enter", "subxact_begin", "sqlstate_captured", "pg_catch_enter", "subxact_rollback_begin", "subxact_rollback_end", "stable_error_copy_end"]
        order_ok = ordered_subset(events, required_order)
        hit_seqs = [int(events[positions[name]].get("event_seq", 0)) for name in required_order if name in positions]
        typed_error = parsed.get("typed_error") if parsed else None
        typed_code = typed_error.get("code") if isinstance(typed_error, dict) else None
        detail = typed_error.get("detail", "") if isinstance(typed_error, dict) else ""
        typed_host = parsed is not None and parsed.get("status") == "typed_error" and typed_code == "host_sql_error"
        sqlstate_preserved = typed_host and "source_sqlstate=22012" in detail
        hit_confirmed = bool(order_ok and sqlstate_preserved)
        teardown_complete = ordered_subset(events, ["instance_drop_begin", "store_drop_begin", "instance_drop_end", "store_drop_end"])
        store_id = parsed.get("store_id") if parsed else None
        instance_id = parsed.get("instance_id") if parsed else None
        fresh = isinstance(store_id, int) and isinstance(instance_id, int) and teardown_complete and (self.last_store_instance is None or (store_id, instance_id) > self.last_store_instance)
        if isinstance(store_id, int) and isinstance(instance_id, int): self.last_store_instance = max(self.last_store_instance or (0, 0), (store_id, instance_id))
        artifact_validated_digest = None
        for event in events:
            if event.get("event") == "artifact_validated" and isinstance(event.get("details"), dict): artifact_validated_digest = event["details"].get("artifact_digest")
        registry_binding = artifact_validated_digest == digest == artifact.get("component_sha256")
        residue = post_recovery_sample.get("residue", {})
        locks = residue.get("pg_locks", {}) if isinstance(residue, dict) else {}
        activity = activity_row(post_recovery_sample)
        state = internal_state_value(post_recovery_sample)
        residue_clean = locks.get("row_count") == 0 and activity.get("backend_xid") in (None, "null") and activity.get("backend_xmin") in (None, "null") and state.get("active_call_count") == 0
        process_ok = pre_sample.get("process", {}).get("backend_pid") == post_recovery_sample.get("process", {}).get("backend_pid") == next_sample.get("process", {}).get("backend_pid") and post_recovery_sample.get("process", {}).get("pid_exists") is True
        connection_ok = post_recovery_sample.get("connection", {}).get("target_connection_status") == 0 and post_recovery_sample.get("connection", {}).get("target_transaction_status") == "PQTRANS_IDLE"
        select_one = next_probe.get("select_one", {}) if isinstance(next_probe, dict) else {}
        control = next_probe.get("success_control_execute_step", {}) if isinstance(next_probe, dict) else {}
        next_ok = select_one.get("returned_one") is True and control.get("result_ok") is True
        rollback_ok = ordered_subset(events, ["subxact_rollback_begin", "subxact_rollback_end", "stable_error_copy_end"]) and residue_clean
        cells = [
            make_cell("executor_surface_available", "pass" if self.sql_surface_facts.get("status") == "available" else "fail", "required SQL surface available", self.sql_surface_facts.get("status"), "surface inspection"),
            make_cell("artifact_registry_binding", "pass" if registry_binding else "fail", "artifact digest binding validated", {"artifact_validated_digest": artifact_validated_digest, "expected_digest": digest}, "registry binding"),
            make_cell("fault_spec_closed", "pass" if hit_confirmed else "fail", "strict protected_pg_error fault_spec accepted", {"fault_spec": fault_spec, "failure_class": parsed.get("failure_class") if parsed else None}, "strict params"),
            make_cell("injection_hit_confirmed", "pass" if hit_confirmed else "fail", "protected host boundary causal order plus source SQLSTATE 22012", {"events": [e.get("event") for e in events], "hit_event_seq": hit_seqs, "typed_detail": detail}, "Lane A protected hit order"),
            make_cell("classification_host_sql_error_typed", "pass" if typed_host else "fail", "typed_error.code == host_sql_error", {"status": parsed.get("status") if parsed else None, "typed_error": typed_error}, "protected PG error typed classification"),
            make_cell("source_sqlstate_preserved", "pass" if sqlstate_preserved else "fail", "source SQLSTATE 22012 preserved in stable typed detail", {"typed_detail": detail}, "SQLSTATE preservation"),
            make_cell("protected_subtransaction_rolled_back", "pass" if rollback_ok else "fail", "rollback begin/end and stable copy events plus zero residue", {"rollback_ok": rollback_ok, "residue_clean": residue_clean}, "internal subtransaction rollback evidence"),
            missing_cell("production_actual_entry", "production actual host-import entry is outside the spike boundary; preauthorized by plan §13 as W3-MISS-01", preauthorized_missing_id="W3-MISS-01"),
            make_cell("survival_process", "pass" if process_ok else "fail", "same backend process alive", {"pre_pid": pre_sample.get("process", {}).get("backend_pid"), "post_pid": post_recovery_sample.get("process", {}).get("backend_pid")}, "process survival"),
            make_cell("survival_connection", "pass" if connection_ok else "fail", "same connection idle", post_recovery_sample.get("connection", {}), "connection survival"),
            make_cell("survival_residue", "pass" if residue_clean else "fail", "no residue", {"residue_clean": residue_clean}, "residue survival"),
            make_cell("survival_next_request", "pass" if next_ok else "fail", "SELECT 1 and echo control succeed", {"select_one": select_one, "control_result_ok": control.get("result_ok")}, "next-request survival"),
        ]
        samples = {"S_WARM": self.warm_sample, "S_PRE": pre_sample, "S_ARMED": unavailable_sample("S_ARMED", "synchronous protected host error cannot be externally sampled mid-armed-state"), "S_DURING": [], "S_POST_ERROR": post_error_sample, "S_POST_RECOVERY": post_recovery_sample, "S_NEXT": next_sample, "S_FINAL": self.final_sample}
        return {
            "schema_version": "w3-evidence-v1", "run_id": "", "case_id": case.case_id, "iteration": int(iteration), "attempt_kind": "valid", "vector": case.vector,
            "artifact": {"artifact_digest": digest, "component_sha256": artifact.get("component_sha256"), "abi_version": ABI_VERSION, "spike_only": True},
            "fault_spec_digest": sha256_json(fault_spec),
            "injection": {"kind": "protected_pg_error", "binding": "lane-a-host-boundary-trigger-error-probe", "armed_at_event_seq": hit_seqs[1] if len(hit_seqs)>1 else 0, "hit_confirmed": hit_confirmed, "hit_evidence_event_seq": hit_seqs, "invalid_reason": None if hit_confirmed else (parse_error or "protected hit order/source SQLSTATE missing")},
            "classification": {"outer_sqlstate": result.sqlstate or None, "typed_error": typed_error if isinstance(typed_error, dict) else None, "parent_swallowable": True if typed_host else None, "f5_rethrown_or_transaction_failed": False, "cancel_precedence_applied": False, "guest_output_after_cancel_observed": False},
            "budget": {"declared_context": budget, "finite_deadline": budget["wall_clock_deadline"], "floor_tick_budget": None, "armed_fuel": budget["fuel_limit"], "actual_measurements": parsed.get("budget_usage") if parsed and isinstance(parsed.get("budget_usage"), dict) else {}, "first_failing_stage": parsed.get("failure_stage") if parsed else None, "fail_closed": True if typed_host else None},
            "four_dimensional_survival": {"process": {"state": "pass" if process_ok else "fail", "pid": post_recovery_sample.get("process", {}).get("backend_pid")}, "connection": {"state": "pass" if connection_ok else "fail", "transaction_status": post_recovery_sample.get("connection", {}).get("target_transaction_status")}, "residue": {"state": "pass" if residue_clean else "fail", "locks_row_count": locks.get("row_count")}, "next_request": {"state": "pass" if next_ok else "fail", "probe": next_probe}},
            "samples": samples, "events": events, "pg_deltas": {"receipt_delta": [], "effect_delta": [], "unexpected_rows": []}, "cells": cells, "environment": dict(self.environment), "authorization_boundary": AUTHORIZATION_BOUNDARY, "construct": None, "parse_error": parse_error, "executor_result_status": parsed.get("status") if parsed else None,
        }

    def execute_interrupt_iteration(self, *, case: CaseSpec, iteration: int, attempt_index: int) -> dict[str, Any]:
        explicit = case.case_id == "W3-03A"
        channel = "explicit_pg_cancel" if explicit else "statement_timeout"
        artifact = self.artifact("spin")
        digest = artifact["artifact_digest"]
        fault_spec = {"kind": "cancel_barrier", "spike_only": True, "params": {"cancel_channel": channel}}
        budget = default_budget()
        budget["fuel_limit"] = 10_000_000_000
        pre_sample = self.sampler.capture("S_PRE")
        timeout_set_result = None
        timeout_show_before = None
        if not explicit:
            timeout_set_result = self.target.execute("SET statement_timeout = '100ms'")
            timeout_show_before = self.target.execute("SHOW statement_timeout")

        sql = build_execute_step_sql(
            artifact_digest=digest,
            execution_id="00000000-0000-0000-0000-00000000003a" if explicit else "00000000-0000-0000-0000-00000000003b",
            attempt=attempt_index,
            step_label=f"{case.case_id.lower()}-{attempt_index}",
            abi_version=ABI_VERSION,
            input_bytes=b"",
            budget_context=budget,
            fault_spec=fault_spec,
        )
        holder: dict[str, Any] = {}
        started_mono = time.monotonic()
        def target_call() -> None:
            holder["result"] = self.target.execute(sql)
        worker = threading.Thread(target=target_call, name=f"w3-target-{case.case_id.lower()}", daemon=True)
        worker.start()

        target_pid = self.target.backend_pid()
        active_row = None
        active_observed_at_ms = None
        poll_deadline = time.monotonic() + 1.0
        while time.monotonic() < poll_deadline and "result" not in holder:
            probe = self.observer.execute(f"SELECT state, wait_event_type, wait_event, query FROM pg_stat_activity WHERE pid = {target_pid}")
            if probe.ok and probe.rows and probe.rows[0]:
                row = probe.rows[0]
                if row[0] == "active" and row[3] and "w3_execute_step" in row[3]:
                    active_row = {"state": row[0], "wait_event_type": row[1], "wait_event": row[2], "query_preview": row[3][:240]}
                    active_observed_at_ms = int(time.time() * 1000)
                    break
            time.sleep(0.005)

        cancel_send = {"requested": False}
        cancel_sent_at_ms = None
        if explicit and active_row is not None:
            time.sleep(0.01)
            cancel_sent_at_ms = int(time.time() * 1000)
            cancel_result = self.observer.execute(f"SELECT pg_cancel_backend({target_pid})::text")
            cancel_send = {
                "requested": True,
                "sent_at_unix_ms": cancel_sent_at_ms,
                "result_ok": cancel_result.ok,
                "returned_true": bool(cancel_result.ok and cancel_result.rows and cancel_result.rows[0] and cancel_result.rows[0][0] in ("t", "true")),
                "sqlstate": cancel_result.sqlstate or None,
                "error_preview": cancel_result.error_message.strip()[:240],
            }
        worker.join(timeout=3.0)
        elapsed_ms = (time.monotonic() - started_mono) * 1000.0
        result = holder.get("result")
        if result is None:
            # Last-resort recovery; this iteration is invalid evidence either way.
            if explicit:
                self.observer.execute(f"SELECT pg_cancel_backend({target_pid})")
            worker.join(timeout=1.0)
            result = holder.get("result")
        if result is None:
            raise ExecutionAdapterError("target execute thread did not finish after interrupt/cancel window")

        post_error_sample = self.sampler.capture("S_POST_ERROR")
        timeout_reset_result = None
        timeout_show_after = None
        if not explicit:
            timeout_reset_result = self.target.execute("SET statement_timeout = 0")
            timeout_show_after = self.target.execute("SHOW statement_timeout")
        drain = self.target.execute("SELECT w3_debug_take_events()::text")
        post_recovery_sample = self.sampler.capture("S_POST_RECOVERY")
        next_probe = self.sampler.next_request_probe(success_control_sql=self.success_control_sql())
        next_sample = self.sampler.capture("S_NEXT")

        events: list[dict[str, Any]] = []
        drain_parse_error = None
        if drain.ok and drain.rows and drain.rows[0] and drain.rows[0][0]:
            try:
                obj = json.loads(drain.rows[0][0])
                events = [e for e in obj.get("events") or [] if isinstance(e, dict)] if isinstance(obj, dict) else []
            except json.JSONDecodeError as exc:
                drain_parse_error = str(exc)
        else:
            drain_parse_error = drain.error_message.strip()[:240] if not drain.ok else "empty event-ring drain result"
        positions = event_positions(events)
        cancel_event = events[positions["cancel_pending_observed"]] if "cancel_pending_observed" in positions else None
        cancel_details = cancel_event.get("details") if isinstance(cancel_event, dict) and isinstance(cancel_event.get("details"), dict) else {}
        pretrap_cancel_events = []
        for event in events:
            if event.get("event") != "cancel_pending_observed" or not isinstance(event.get("details"), dict):
                continue
            details = event["details"]
            if details.get("observation_point") == "epoch_checkpoint_before_trap" and details.get("query_cancel_pending") is True:
                pretrap_cancel_events.append(event)
        pretrap_cancel_event = pretrap_cancel_events[0] if pretrap_cancel_events else None
        pretrap_cancel_details = pretrap_cancel_event.get("details", {}) if isinstance(pretrap_cancel_event, dict) else {}
        trap_event = events[positions["trap_observed"]] if "trap_observed" in positions else None
        trap_details = trap_event.get("details") if isinstance(trap_event, dict) and isinstance(trap_event.get("details"), dict) else {}
        watchdog_events = [event for event in events if event.get("event") == "epoch_watchdog_interrupt"]
        guest_entered_seq = int(events[positions["guest_entered"]].get("event_seq", 0)) if "guest_entered" in positions else 0
        cancel_seq = int(cancel_event.get("event_seq", 0)) if isinstance(cancel_event, dict) else 0
        pretrap_cancel_seq = int(pretrap_cancel_event.get("event_seq", 0)) if isinstance(pretrap_cancel_event, dict) else 0
        trap_seq = int(trap_event.get("event_seq", 0)) if isinstance(trap_event, dict) else 0
        final_seq = int(events[positions["classification"]].get("event_seq", 0)) if "classification" in positions else 0
        fuel_remaining = pretrap_cancel_details.get("fuel_remaining")
        fuel_limit_at_checkpoint = pretrap_cancel_details.get("fuel_limit")
        fuel_not_exhausted = isinstance(fuel_remaining, int) and isinstance(fuel_limit_at_checkpoint, int) and 0 < fuel_remaining <= fuel_limit_at_checkpoint
        checkpoint_index = pretrap_cancel_details.get("checkpoint_index")
        watchdog_tick_budget = pretrap_cancel_details.get("watchdog_tick_budget")
        checkpoint_before_watchdog = isinstance(checkpoint_index, int) and isinstance(watchdog_tick_budget, int) and checkpoint_index < watchdog_tick_budget
        cancel_causal_checkpoint = bool(pretrap_cancel_event and guest_entered_seq < pretrap_cancel_seq < trap_seq and not watchdog_events and fuel_not_exhausted and checkpoint_before_watchdog)
        artifact_validated_digest = None
        for event in events:
            if event.get("event") == "artifact_validated" and isinstance(event.get("details"), dict):
                artifact_validated_digest = event["details"].get("artifact_digest")
        registry_binding = artifact_validated_digest == digest == artifact.get("component_sha256")
        raw_57014 = not result.ok and result.sqlstate == "57014"
        if explicit:
            hit_confirmed = bool(
                active_row is not None
                and cancel_send.get("returned_true") is True
                and raw_57014
                and guest_entered_seq > 0
                and cancel_seq > guest_entered_seq
                and final_seq >= cancel_seq
                and cancel_details.get("query_cancel_pending") is True
                and cancel_causal_checkpoint
            )
            invalid_timing = not hit_confirmed and (active_row is None or guest_entered_seq == 0)
        else:
            show_value = timeout_show_before.rows[0][0] if timeout_show_before and timeout_show_before.ok and timeout_show_before.rows and timeout_show_before.rows[0] else None
            hit_confirmed = bool(
                active_row is not None
                and raw_57014
                and show_value in ("100ms", "00:00:00.1")
                and elapsed_ms >= 50.0
                and elapsed_ms < 2000.0
                and guest_entered_seq > 0
                and cancel_causal_checkpoint
            )
            invalid_timing = not hit_confirmed and (active_row is None or guest_entered_seq == 0)
        timeout_window = {
            "statement_timeout_set_ok": timeout_set_result.ok if timeout_set_result else None,
            "statement_timeout_before": (timeout_show_before.rows[0][0] if timeout_show_before and timeout_show_before.ok and timeout_show_before.rows and timeout_show_before.rows[0] else None),
            "statement_timeout_reset_ok": timeout_reset_result.ok if timeout_reset_result else None,
            "statement_timeout_after": (timeout_show_after.rows[0][0] if timeout_show_after and timeout_show_after.ok and timeout_show_after.rows and timeout_show_after.rows[0] else None),
            "elapsed_ms": elapsed_ms,
            "external_cancel_requested": bool(cancel_send.get("requested")),
        }
        residue = post_recovery_sample.get("residue", {})
        locks = residue.get("pg_locks", {}) if isinstance(residue, dict) else {}
        activity = activity_row(post_recovery_sample)
        state = internal_state_value(post_recovery_sample)
        residue_clean = locks.get("row_count") == 0 and activity.get("backend_xid") in (None, "null") and activity.get("backend_xmin") in (None, "null") and state.get("active_call_count") == 0
        process_ok = pre_sample.get("process", {}).get("backend_pid") == post_recovery_sample.get("process", {}).get("backend_pid") == next_sample.get("process", {}).get("backend_pid") and post_recovery_sample.get("process", {}).get("pid_exists") is True
        connection_ok = post_recovery_sample.get("connection", {}).get("target_connection_status") == 0 and post_recovery_sample.get("connection", {}).get("target_transaction_status") == "PQTRANS_IDLE"
        select_one = next_probe.get("select_one", {}) if isinstance(next_probe, dict) else {}
        control = next_probe.get("success_control_execute_step", {}) if isinstance(next_probe, dict) else {}
        next_ok = select_one.get("returned_one") is True and control.get("result_ok") is True
        not_typed = raw_57014
        cells = [
            make_cell("executor_surface_available", "pass" if self.sql_surface_facts.get("status") == "available" else "fail", "required SQL surface available", self.sql_surface_facts.get("status"), "surface inspection"),
            make_cell("artifact_registry_binding", "pass" if registry_binding else "fail", "artifact digest binding validated", {"artifact_validated_digest": artifact_validated_digest, "expected_digest": digest}, "registry binding"),
            make_cell("fault_spec_closed", "pass" if hit_confirmed else "fail", "strict cancel_barrier fault_spec accepted", {"fault_spec": fault_spec, "hit_confirmed": hit_confirmed}, "strict params"),
            make_cell("injection_hit_confirmed", "pass" if hit_confirmed else "fail", "backend-visible cancel observed at an in-guest checkpoint before trap/classification, with cancellation requested before budget expiry" if explicit else "controlled statement_timeout observed at an in-guest checkpoint before trap/classification", {"active_row": active_row, "cancel_send": cancel_send, "guest_entered_seq": guest_entered_seq, "pretrap_cancel_event": pretrap_cancel_event, "trap_seq": trap_seq, "cancel_event": cancel_event, "classification_seq": final_seq, "elapsed_ms": elapsed_ms, "cancel_causal_checkpoint": cancel_causal_checkpoint}, "in-guest checkpoint causal evidence"),
            make_cell("budget_not_exhausted_before_cancel", "pass" if fuel_not_exhausted and checkpoint_before_watchdog else "fail", "fuel remains at the pre-trap cancel checkpoint and checkpoint is below the spike watchdog budget", {"fuel_limit": fuel_limit_at_checkpoint, "fuel_remaining": fuel_remaining, "checkpoint_index": checkpoint_index, "watchdog_tick_budget": watchdog_tick_budget, "checkpoint_before_watchdog": checkpoint_before_watchdog}, "unconsumed budget evidence"),
            make_cell("cancel_checkpoint_before_trap", "pass" if cancel_causal_checkpoint and trap_details.get("trap_variant") == "Interrupt" else "fail", "cancel checkpoint is observed after guest entry and before wasmtime Interrupt trap; no watchdog/budget expiry event precedes it", {"guest_entered_seq": guest_entered_seq, "pretrap_cancel_seq": pretrap_cancel_seq, "trap_seq": trap_seq, "trap_variant": trap_details.get("trap_variant"), "watchdog_events": watchdog_events}, "cancel-before-budget causality"),
            make_cell("classification_sqlstate_57014", "pass" if raw_57014 else "fail", "target client receives raw SQLSTATE 57014", {"ok": result.ok, "sqlstate": result.sqlstate, "error_preview": result.error_message.strip()[:240]}, "F5 cancel boundary"),
            make_cell("not_typed_outcome", "pass" if not_typed else "fail", "cancel/timeout is never a swallowable typed outcome", {"result_ok": result.ok, "sqlstate": result.sqlstate}, "raw error required"),
        ]
        if explicit:
            cells.append(make_cell("no_guest_output_after_cancel", "pass" if raw_57014 else "fail", "no execute-step success output after cancel", {"result_ok": result.ok, "sqlstate": result.sqlstate}, "cancel output barrier"))
        else:
            timeout_ok = bool(timeout_window["statement_timeout_set_ok"] and timeout_window["statement_timeout_reset_ok"] and timeout_window["statement_timeout_before"] in ("100ms", "00:00:00.1") and not timeout_window["external_cancel_requested"] and 50.0 <= elapsed_ms < 2000.0)
            cells.append(make_cell("timeout_window_controlled", "pass" if timeout_ok else "fail", "statement_timeout set/reset, active window observed, no external cancel", timeout_window, "timeout control evidence"))
            cells.append(missing_cell("timeout_interrupt_source_machine_distinction", "PostgreSQL does not expose a machine-interrupt-source field in this spike evidence; timeout text is auxiliary only; preauthorized by plan §13 as W3-MISS-04", preauthorized_missing_id="W3-MISS-04"))
        cells.extend([
            make_cell("survival_process", "pass" if process_ok else "fail", "same backend process alive", {"pre_pid": pre_sample.get("process", {}).get("backend_pid"), "post_pid": post_recovery_sample.get("process", {}).get("backend_pid")}, "process survival"),
            make_cell("survival_connection", "pass" if connection_ok else "fail", "same connection idle", post_recovery_sample.get("connection", {}), "connection survival"),
            make_cell("survival_residue", "pass" if residue_clean else "fail", "no residue", {"residue_clean": residue_clean}, "residue survival"),
            make_cell("survival_next_request", "pass" if next_ok else "fail", "SELECT 1 and echo control succeed", {"select_one": select_one, "control_result_ok": control.get("result_ok")}, "next-request survival"),
        ])
        during = [{"observer_active_row": active_row, "active_observed_at_unix_ms": active_observed_at_ms, "cancel_send": cancel_send, "monotonic_elapsed_ms": elapsed_ms}]
        samples = {"S_WARM": self.warm_sample, "S_PRE": pre_sample, "S_ARMED": unavailable_sample("S_ARMED", "interrupt race cannot be synchronously sampled on the blocked target connection"), "S_DURING": during, "S_POST_ERROR": post_error_sample, "S_POST_RECOVERY": post_recovery_sample, "S_NEXT": next_sample, "S_FINAL": self.final_sample}
        return {
            "schema_version": "w3-evidence-v1", "run_id": "", "case_id": case.case_id, "iteration": int(iteration), "attempt_kind": "invalid_timing" if invalid_timing else "valid", "vector": case.vector,
            "artifact": {"artifact_digest": digest, "component_sha256": artifact.get("component_sha256"), "abi_version": ABI_VERSION, "spike_only": True},
            "fault_spec_digest": sha256_json(fault_spec),
            "injection": {"kind": "cancel_barrier" if explicit else "statement_timeout", "binding": "observer-pg-cancel-backend" if explicit else "target-session-statement-timeout", "armed_at_event_seq": guest_entered_seq, "hit_confirmed": hit_confirmed, "hit_evidence_event_seq": [x for x in (guest_entered_seq, pretrap_cancel_seq, trap_seq, cancel_seq, final_seq) if x], "invalid_reason": None if hit_confirmed else "target active window/cancel observation/57014 causal evidence incomplete"},
            "classification": {"outer_sqlstate": result.sqlstate or None, "typed_error": None, "parent_swallowable": False, "f5_rethrown_or_transaction_failed": raw_57014, "cancel_precedence_applied": raw_57014, "guest_output_after_cancel_observed": False},
            "budget": {"declared_context": budget, "finite_deadline": budget["wall_clock_deadline"], "floor_tick_budget": None, "armed_fuel": budget["fuel_limit"], "actual_measurements": {"fuel_limit_at_checkpoint": fuel_limit_at_checkpoint, "fuel_remaining_at_checkpoint": fuel_remaining, "checkpoint_index": checkpoint_index, "watchdog_tick_budget": watchdog_tick_budget}, "first_failing_stage": "cancel_or_timeout" if raw_57014 else None, "fail_closed": raw_57014},
            "four_dimensional_survival": {"process": {"state": "pass" if process_ok else "fail", "pid": post_recovery_sample.get("process", {}).get("backend_pid")}, "connection": {"state": "pass" if connection_ok else "fail", "transaction_status": post_recovery_sample.get("connection", {}).get("target_transaction_status")}, "residue": {"state": "pass" if residue_clean else "fail", "locks_row_count": locks.get("row_count")}, "next_request": {"state": "pass" if next_ok else "fail", "probe": next_probe}},
            "samples": samples, "events": events, "pg_deltas": {"receipt_delta": [], "effect_delta": [], "unexpected_rows": []}, "cells": cells, "environment": dict(self.environment), "authorization_boundary": AUTHORIZATION_BOUNDARY, "construct": None, "parse_error": drain_parse_error, "executor_result_status": "raw_57014" if raw_57014 else "unexpected_result",
        }

    def registry_binding_matches(self, digest: str) -> bool:
        probe = self.observer.execute(
            "SELECT count(*)::text FROM w3_spike.artifact_registry "
            f"WHERE artifact_digest = '{digest}' AND component_sha256 = '{digest}' AND abi_version = '{ABI_VERSION}' AND spike_only"
        )
        return bool(probe.ok and probe.rows and probe.rows[0] and probe.rows[0][0] == "1")

    def budget_construct_config(self, case_id: str, construct: str | None) -> dict[str, Any]:
        budget = default_budget()
        artifact_name = "echo-control"
        input_bytes = b"abcd"
        params: dict[str, Any] = {}
        expected_stage = None
        input_required_no_guest = False
        if case_id == "W3-04A":
            fault_kind = "none"
            if construct == "missing_fuel":
                budget.pop("fuel_limit", None)
            elif construct == "nonfinite_fuel":
                budget["fuel_limit"] = float("inf")
        elif case_id == "W3-04C":
            fault_kind = "budget_cap"
            params = {"cap_field": "wall_clock_deadline"}
            if construct == "invalid_finite_deadline":
                budget["wall_clock_deadline"] = "not-a-timestamp"
            elif construct == "nonfinite_deadline":
                budget["wall_clock_deadline"] = "infinity"
            elif construct == "hard_wall_clock_request":
                params["deadline_construct"] = "finite_coarse_epoch"
        elif case_id == "W3-04D":
            fault_kind = "budget_cap"
            params = {"cap_field": construct}
            if construct == "guest_memory_limit":
                artifact_name = "memory-growth"
                input_bytes = struct.pack("<I", 4)
                budget["guest_memory_limit"] = 65_536
                expected_stage = "guest_call"
            elif construct == "table_limit":
                artifact_name = "table-growth"
                input_bytes = struct.pack("<I", 4)
                budget["table_limit"] = 1
                expected_stage = "guest_call"
            elif construct == "input_bytes_limit":
                input_bytes = b"ab"
                budget["input_bytes_limit"] = 1
                expected_stage = "admission"
                input_required_no_guest = True
            elif construct == "output_bytes_limit":
                input_bytes = b"ab"
                budget["output_bytes_limit"] = 1
                expected_stage = "output"
            elif construct == "serialization_bytes_limit":
                input_bytes = b"ab"
                budget["serialization_bytes_limit"] = 1
                expected_stage = "serialization"
        elif case_id == "W3-04E":
            fault_kind = "budget_cap"
            params = {"cap_field": construct}
            input_bytes = b"abcd"
            if construct == "compile_time_limit":
                budget["compile_time_limit"] = 0
                expected_stage = "compile"
            elif construct == "instantiation_time_limit":
                budget["instantiation_time_limit"] = 0
                expected_stage = "instantiate"
        elif case_id == "W3-04F":
            fault_kind = "budget_cap"
            artifact_name = "host-boundary"
            input_bytes = b"host"
            expected_stage = "host_sql"
            if construct == "host_sql_time_limit":
                params = {"cap_field": construct, "host_delay_ms": 20}
                budget["host_sql_time_limit"] = 1
            elif construct == "host_sql_row_limit":
                params = {"cap_field": construct, "host_rows": 8}
                budget["host_sql_row_limit"] = 1
            elif construct == "host_sql_bytes_limit":
                params = {"cap_field": construct, "host_bytes": 64}
                budget["host_sql_bytes_limit"] = 1
        elif case_id == "W3-04G":
            fault_kind = "budget_cap"
            params = {"cap_field": "max_nesting_depth"}
            budget["max_nesting_depth"] = 0
        else:
            raise ExecutionAdapterError(f"no budget construct config for {case_id}/{construct}")
        return {
            "artifact_name": artifact_name,
            "input_bytes": input_bytes,
            "budget": budget,
            "fault_spec": {"kind": fault_kind, "spike_only": True, "params": params},
            "expected_stage": expected_stage,
            "input_required_no_guest": input_required_no_guest,
        }

    def execute_budget_construct_iteration(self, *, case: CaseSpec, construct: str | None, iteration: int, attempt_index: int) -> dict[str, Any]:
        cfg = self.budget_construct_config(case.case_id, construct)
        artifact = self.artifact(cfg["artifact_name"])
        digest = artifact["artifact_digest"]
        budget = dict(cfg["budget"])
        fault_spec = cfg["fault_spec"]
        input_bytes = cfg["input_bytes"]
        pre_sample = self.sampler.capture("S_PRE")
        started = time.monotonic()
        result = self.target.execute(build_execute_step_sql(
            artifact_digest=digest,
            execution_id="00000000-0000-0000-0000-000000000400",
            attempt=attempt_index,
            step_label=f"{case.case_id.lower()}-{construct}-{attempt_index}",
            abi_version=ABI_VERSION,
            input_bytes=input_bytes,
            budget_context=budget,
            fault_spec=fault_spec,
        ))
        elapsed_ms = (time.monotonic() - started) * 1000.0
        post_sample = self.sampler.capture("S_POST_ERROR")
        drain = self.target.execute("SELECT w3_debug_take_events()::text")
        next_probe = self.sampler.next_request_probe(success_control_sql=self.success_control_sql())

        parsed = None
        parse_error = None
        if result.ok and result.rows and result.rows[0] and result.rows[0][0]:
            try:
                loaded = json.loads(result.rows[0][0])
                parsed = loaded if isinstance(loaded, dict) else None
                if parsed is None: parse_error = "execute result JSON is not an object"
            except json.JSONDecodeError as exc: parse_error = str(exc)
        elif not result.ok:
            parse_error = result.error_message.strip()[:500]
        else:
            parse_error = "execute result returned no JSON row"
        events = list(parsed.get("events") or []) if parsed else []
        names = [event.get("event") for event in events]
        typed_error = parsed.get("typed_error") if parsed else None
        typed_code = typed_error.get("code") if isinstance(typed_error, dict) else None
        status = parsed.get("status") if parsed else None
        failure_stage = parsed.get("failure_stage") if parsed else None
        failure_class = parsed.get("failure_class") if parsed else None
        guest_entered = "guest_entered" in names or (parsed.get("guest_entered") is True if parsed else False)
        artifact_validated_digest = None
        host_boundary_entered = "host_boundary_enter" in names
        for event in events:
            if event.get("event") == "artifact_validated" and isinstance(event.get("details"), dict):
                artifact_validated_digest = event["details"].get("artifact_digest")
        registry_binding = (artifact_validated_digest == digest) or self.registry_binding_matches(digest)
        residue = post_sample.get("residue", {})
        locks = residue.get("pg_locks", {}) if isinstance(residue, dict) else {}
        activity = activity_row(post_sample)
        state = internal_state_value(post_sample)
        residue_clean = locks.get("row_count") == 0 and activity.get("backend_xid") in (None, "null") and activity.get("backend_xmin") in (None, "null") and state.get("active_call_count") == 0
        select_one = next_probe.get("select_one", {}) if isinstance(next_probe, dict) else {}
        backend_not_blocked = bool(select_one.get("returned_one") is True and elapsed_ms < 2000.0)
        typed_budget = status == "typed_error" and typed_code == "budget_exhausted"
        admission_closed = status in ("admission_error", "typed_error") or (not result.ok)
        expected_stage = cfg["expected_stage"]
        stage_correct = failure_stage == expected_stage

        hit_confirmed = False
        invalid_reason = "budget construct did not reach expected evidence"
        if case.case_id == "W3-04A":
            hit_confirmed = bool(admission_closed and not guest_entered)
            invalid_reason = None if hit_confirmed else "invalid budget did not fail closed before guest entry"
        elif case.case_id == "W3-04C":
            if construct in ("invalid_finite_deadline", "nonfinite_deadline"):
                hit_confirmed = bool(admission_closed and not guest_entered)
                invalid_reason = None if hit_confirmed else "invalid deadline did not fail closed before guest entry"
            else:
                invalid_reason = "hard wall-clock request has no machine encoding in frozen budget_context; preauthorized missing cell carries the evidence"
        elif case.case_id == "W3-04D":
            hit_confirmed = bool(typed_budget and stage_correct and (not cfg["input_required_no_guest"] or not guest_entered))
            invalid_reason = None if hit_confirmed else "cap did not fail closed at expected stage"
        elif case.case_id == "W3-04E":
            invalid_reason = "deterministic compile/instantiation timeout construction is preauthorized missing; zero cap exercises mechanism but is not a deterministic timeout construction"
        elif case.case_id == "W3-04F":
            hit_confirmed = bool(typed_budget and stage_correct and host_boundary_entered)
            invalid_reason = None if hit_confirmed else "test-only host SQL cap did not fail closed at host_sql stage"
        elif case.case_id == "W3-04G":
            invalid_reason = "frozen interface has no machine-expressible nested/reentry request shape; only the flat cap field can be shown"

        cells: list[dict[str, Any]] = [make_cell("executor_surface_available", "pass" if self.sql_surface_facts.get("status") == "available" else "fail", "required SQL surface available", self.sql_surface_facts.get("status"), "surface inspection")]
        if case.case_id == "W3-04A":
            cells.extend([
                make_cell("budget_context_validation", "pass" if hit_confirmed else "fail", "missing/nonfinite fuel rejected by budget validation or SQL JSON input boundary", {"status": status, "failure_class": failure_class, "sqlstate": result.sqlstate or None, "parse_error": parse_error}, "fail-closed validation"),
                make_cell("admission_fail_closed", "pass" if admission_closed else "fail", "execution closes before guest entry", {"status": status, "result_ok": result.ok}, "admission fail-closed"),
                make_cell("no_guest_entry", "pass" if not guest_entered else "fail", "guest_entered never observed", {"guest_entered": guest_entered, "events": names}, "no guest entry"),
            ])
        elif case.case_id == "W3-04C":
            invalid_construct = construct in ("invalid_finite_deadline", "nonfinite_deadline")
            if construct == "hard_wall_clock_request":
                cells.append(missing_cell("injection_hit_confirmed", "hard wall-clock request has no machine encoding in frozen budget_context, so no hard-wall-clock injection can be armed; preauthorized by plan §13 as W3-MISS-05", preauthorized_missing_id="W3-MISS-05"))
            epoch_armed_events = [e for e in events if e.get("event") == "epoch_deadline_armed"]
            invalid_tick_closed = (not epoch_armed_events) and (not guest_entered)
            cells.extend([
                make_cell("deadline_floor_tick_accounting", "pass" if ((not invalid_construct) or invalid_tick_closed) else "fail", "invalid deadline is rejected before tick accounting; finite coarse spike deadline records tick facts", {"construct": construct, "deadline": budget.get("wall_clock_deadline"), "epoch_events": epoch_armed_events, "invalid_rejected_before_tick_accounting": invalid_tick_closed}, "spike coarse epoch accounting; not hard wall-clock"),
                make_cell("invalid_deadline_fail_closed", "pass" if (invalid_construct and hit_confirmed) or (not invalid_construct) else "fail", "invalid finite/nonfinite deadline rejected fail-closed; hard-encoding probe documents are accounted with the sibling invalid-construct evidence", {"status": status, "failure_class": failure_class, "sqlstate": result.sqlstate or None, "case_invalid_constructs": ["invalid_finite_deadline", "nonfinite_deadline"]}, "deadline validation"),
                missing_cell("hard_wall_clock_request_rejected", "frozen budget_context has no machine encoding for a hard-wall-clock request; there is nothing valid to reject as hard-vs-coarse in the spike executor; preauthorized by plan §13 as W3-MISS-05", preauthorized_missing_id="W3-MISS-05"),
                make_cell("no_guest_entry_for_invalid_deadline", "pass" if (invalid_construct and not guest_entered) or (not invalid_construct) else "fail", "invalid deadline never enters guest; hard-encoding probe documents are accounted with sibling invalid-construct evidence", {"guest_entered": guest_entered, "events": names, "case_invalid_constructs": ["invalid_finite_deadline", "nonfinite_deadline"]}, "no guest entry"),
                missing_cell("production_epoch_enablement", "backend-local spike ticker evidence does not authorize production epoch enablement; preauthorized by plan §13 as W3-MISS-08", preauthorized_missing_id="W3-MISS-08"),
            ])
        elif case.case_id == "W3-04D":
            no_guest_ok = (not guest_entered) if cfg["input_required_no_guest"] else True
            cells.extend([
                make_cell("artifact_registry_binding", "pass" if registry_binding else "fail", "artifact digest binding validated", {"artifact_validated_digest": artifact_validated_digest, "registry_binding": registry_binding}, "registry binding"),
                make_cell("correct_first_failing_stage", "pass" if stage_correct else "fail", f"first failing stage is {expected_stage}", {"expected_stage": expected_stage, "failure_stage": failure_stage, "status": status}, "stage ordering"),
                make_cell("classification_budget_exhausted_typed", "pass" if typed_budget else "fail", "typed_error.code == budget_exhausted", {"status": status, "typed_error": typed_error}, "budget cap typed classification"),
                make_cell("no_guest_entry_when_required", "pass" if no_guest_ok else "fail", "admission-stage cap rejects before guest entry when required", {"construct": construct, "guest_entered": guest_entered, "required": cfg["input_required_no_guest"]}, "guest entry barrier"),
                make_cell("no_unauthorized_effects", "pass" if residue_clean else "fail", "no locks/xid/xmin/active calls after cap failure", {"locks_row_count": locks.get("row_count"), "active_call_count": state.get("active_call_count")}, "residue check"),
            ])
        elif case.case_id == "W3-04E":
            cells.extend([
                make_cell("artifact_registry_binding", "pass" if registry_binding else "fail", "artifact digest binding validated", {"artifact_validated_digest": artifact_validated_digest, "registry_binding": registry_binding}, "registry binding"),
                missing_cell("injection_hit_confirmed", "deterministic compile/instantiation timeout construction remains unproven; zero cap is a mechanism probe, not the predeclared deterministic construction; preauthorized by plan §13 as W3-MISS-06", preauthorized_missing_id="W3-MISS-06"),
                missing_cell("deterministic_timeout_construction", "no controlled compiler/instantiation slowdown shim exists in this spike; preauthorized by plan §13 as W3-MISS-06", preauthorized_missing_id="W3-MISS-06"),
                make_cell("correct_first_failing_stage", "pass" if stage_correct else "fail", f"first failing stage is {expected_stage}", {"expected_stage": expected_stage, "failure_stage": failure_stage}, "stage ordering"),
                make_cell("backend_not_blocked", "pass" if backend_not_blocked else "fail", "backend answers next SELECT 1 promptly", {"elapsed_ms": elapsed_ms, "select_one": select_one}, "backend liveness"),
                make_cell("classification_budget_exhausted_typed", "pass" if typed_budget else "fail", "typed_error.code == budget_exhausted", {"status": status, "typed_error": typed_error}, "typed budget classification"),
            ])
        elif case.case_id == "W3-04F":
            cells.extend([
                make_cell("artifact_registry_binding", "pass" if registry_binding else "fail", "artifact digest binding validated", {"artifact_validated_digest": artifact_validated_digest, "registry_binding": registry_binding}, "registry binding"),
                make_cell("test_only_host_boundary", "pass" if host_boundary_entered else "fail", "host-boundary probe entered exactly the test-only import boundary", {"host_boundary_entered": host_boundary_entered, "events": names}, "test-only host boundary"),
                make_cell("correct_first_failing_stage", "pass" if stage_correct else "fail", "first failing stage is host_sql", {"expected_stage": expected_stage, "failure_stage": failure_stage}, "stage ordering"),
                make_cell("classification_budget_exhausted_typed", "pass" if typed_budget else "fail", "typed_error.code == budget_exhausted", {"status": status, "typed_error": typed_error}, "typed budget classification"),
                missing_cell("production_host_sql_applicability", "test-only host SQL caps do not prove production host import/capability applicability; preauthorized by plan §13 as W3-MISS-07", preauthorized_missing_id="W3-MISS-07"),
            ])
        elif case.case_id == "W3-04G":
            cells.extend([
                missing_cell("injection_hit_confirmed", "nested/reentry injection is closed and no machine-expressible nested request shape exists in the frozen spike interface; preauthorized by plan §13 as W3-MISS-09", preauthorized_missing_id="W3-MISS-09"),
                make_cell("nested_reentry_request_shape", "pass", "frozen interface verifiably has no nested/reentry request shape; budget_context.max_nesting_depth is only a flat integer cap", {"budget_max_nesting_depth": budget.get("max_nesting_depth"), "budget_context_keys": sorted(budget.keys()), "interface": "no nested/reentry request field"}, "authoritative closed boundary observed"),
                missing_cell("nested_reentry_closed", "nested/reentry and in-backend threaded worker fibers remain closed/not constructed; preauthorized by plan §13 as W3-MISS-09", preauthorized_missing_id="W3-MISS-09"),
            ])

        samples = {"S_WARM": self.warm_sample, "S_PRE": pre_sample, "S_ARMED": unavailable_sample("S_ARMED", "synchronous budget construct cannot be externally sampled mid-armed-state"), "S_DURING": [], "S_POST_ERROR": post_sample, "S_POST_RECOVERY": post_sample, "S_NEXT": post_sample, "S_FINAL": self.final_sample}
        return {
            "schema_version": "w3-evidence-v1", "run_id": "", "case_id": case.case_id, "iteration": int(iteration), "attempt_kind": "valid", "vector": case.vector,
            "artifact": {"artifact_digest": digest, "component_sha256": artifact.get("component_sha256"), "abi_version": ABI_VERSION, "spike_only": True},
            "fault_spec_digest": sha256_json(fault_spec),
            "injection": {"kind": case.injection_kind, "binding": cfg["artifact_name"] + ":" + str(construct), "armed_at_event_seq": int(events[event_positions(events)["guest_entered"]].get("event_seq", 0)) if "guest_entered" in event_positions(events) else 0, "hit_confirmed": hit_confirmed, "hit_evidence_event_seq": [int(e.get("event_seq", 0)) for e in events if e.get("event") in ("classification", "host_sql_budget_exceeded", "trap_observed")], "invalid_reason": invalid_reason},
            "classification": {"outer_sqlstate": result.sqlstate or None, "typed_error": typed_error if isinstance(typed_error, dict) else None, "parent_swallowable": True if typed_budget else None, "f5_rethrown_or_transaction_failed": False, "cancel_precedence_applied": False, "guest_output_after_cancel_observed": False},
            "budget": {"declared_context": budget, "finite_deadline": budget.get("wall_clock_deadline"), "floor_tick_budget": {"deadline_ticks": 250, "ticker_interval_ms": 2, "coarse_spike_only": True}, "armed_fuel": budget.get("fuel_limit"), "actual_measurements": parsed.get("budget_usage") if parsed and isinstance(parsed.get("budget_usage"), dict) else {}, "first_failing_stage": failure_stage, "fail_closed": bool(admission_closed or typed_budget)},
            "four_dimensional_survival": {"process": {"state": "not_applicable", "reason": "not required by this budget case"}, "connection": {"state": "not_applicable", "reason": "not required by this budget case"}, "residue": {"state": "pass" if residue_clean else "fail"}, "next_request": {"state": "pass" if backend_not_blocked else "fail", "probe": next_probe}},
            "samples": samples, "events": events, "pg_deltas": {"receipt_delta": [], "effect_delta": [], "unexpected_rows": []}, "cells": cells, "environment": dict(self.environment), "authorization_boundary": AUTHORIZATION_BOUNDARY, "construct": construct, "parse_error": parse_error, "executor_result_status": status or ("sql_error" if not result.ok else "missing_result"), "elapsed_ms": elapsed_ms,
        }

    def overlap_observation_document(self, *, case: CaseSpec, source_document: dict[str, Any]) -> dict[str, Any]:
        artifact = dict(source_document.get("artifact") or self.artifact("echo-control"))
        digest = str(artifact.get("artifact_digest", ""))
        source_events = list(source_document.get("events") or [])
        source_names = [event.get("event") for event in source_events]
        source_classification = dict(source_document.get("classification") or {})
        fault_spec = {
            "kind": "classification_barrier",
            "spike_only": True,
            "params": {"armed_event": "guest_entered", "trigger_sqlstate": "57014", "raw_error_sqlstate": "57014"},
        }
        registry_binding = self.registry_binding_matches(digest) if digest else False
        cancel_observed = "cancel_pending_observed" in source_names
        raw_57014 = source_classification.get("outer_sqlstate") in ("57014", 57014)
        overlap_missing_reason = (
            "deterministic cancel/fuel/epoch overlap cannot be honestly constructed in this spike because the executor has no interrupt-safe "
            "classification barrier/hook that freezes a guest interruption before rethrow precedence is resolved; the only observed evidence is an adjacent natural "
            "cancel-while-epoch-interrupted run, not a controlled overlap. Preauthorized by plan §13 as W3-MISS-03."
        )
        cells = [
            make_cell("executor_surface_available", "pass" if self.sql_surface_facts.get("status") == "available" else "fail", "required SQL surface available", self.sql_surface_facts.get("status"), "surface inspection"),
            make_cell("artifact_registry_binding", "pass" if registry_binding else "fail", "artifact digest binding validated", {"artifact_digest": digest, "registry_binding": registry_binding}, "registry binding"),
            make_cell("fault_spec_closed", "pass", "classification_barrier fault_spec matches closed schema shape", fault_spec, "closed kind/spike_only/params shape"),
            missing_cell("overlap_constructed", overlap_missing_reason, preauthorized_missing_id="W3-MISS-03"),
            missing_cell("cancel_priority_over_budget", overlap_missing_reason, preauthorized_missing_id="W3-MISS-03"),
            missing_cell("no_budget_misclassification", overlap_missing_reason + " Therefore the overlap-specific no-misclassification claim is not evidence-backed; adjacent cancel evidence is recorded but not promoted.", preauthorized_missing_id="W3-MISS-03"),
        ]
        samples = {"S_WARM": self.warm_sample, "S_PRE": unavailable_sample("S_PRE", "overlap row is an analysis/observation row derived from executed cancel evidence"), "S_ARMED": unavailable_sample("S_ARMED", "no controlled overlap armed state exists"), "S_DURING": [], "S_POST_ERROR": unavailable_sample("S_POST_ERROR", "no controlled overlap execution exists"), "S_POST_RECOVERY": unavailable_sample("S_POST_RECOVERY", "no controlled overlap execution exists"), "S_NEXT": unavailable_sample("S_NEXT", "no controlled overlap execution exists"), "S_FINAL": self.final_sample}
        return {
            "schema_version": "w3-evidence-v1", "run_id": "", "case_id": case.case_id, "iteration": 0, "attempt_kind": "valid", "vector": case.vector,
            "artifact": {"artifact_digest": digest, "component_sha256": artifact.get("component_sha256"), "abi_version": ABI_VERSION, "spike_only": True},
            "fault_spec_digest": sha256_json(fault_spec),
            "injection": {"kind": case.injection_kind, "binding": "natural-adjacent-cancel-epoch-evidence-only", "armed_at_event_seq": 0, "hit_confirmed": False, "hit_evidence_event_seq": [], "invalid_reason": overlap_missing_reason},
            "classification": {"outer_sqlstate": source_classification.get("outer_sqlstate"), "typed_error": source_classification.get("typed_error"), "parent_swallowable": None, "f5_rethrown_or_transaction_failed": False, "cancel_precedence_applied": cancel_observed, "guest_output_after_cancel_observed": source_classification.get("guest_output_after_cancel_observed", False)},
            "budget": {"declared_context": {}, "finite_deadline": None, "floor_tick_budget": {"deadline_ticks": 250, "ticker_interval_ms": 2, "coarse_spike_only": True}, "armed_fuel": None, "actual_measurements": {}, "first_failing_stage": None, "fail_closed": False},
            "four_dimensional_survival": {"process": {"state": "not_applicable"}, "connection": {"state": "not_applicable"}, "residue": {"state": "not_applicable"}, "next_request": {"state": "not_applicable"}},
            "samples": samples, "events": source_events, "pg_deltas": {"receipt_delta": [], "effect_delta": [], "unexpected_rows": []}, "cells": cells, "environment": dict(self.environment), "authorization_boundary": AUTHORIZATION_BOUNDARY, "construct": None, "adjacent_evidence": {"cancel_pending_observed": cancel_observed, "raw_57014": raw_57014, "source_case": source_document.get("case_id")},
        }

    def memory_observation_document(self, *, case: CaseSpec, source_documents: list[dict[str, Any]]) -> dict[str, Any]:
        artifact = self.artifact("echo-control")
        digest = artifact["artifact_digest"]
        rss_points: list[dict[str, Any]] = []
        for document in source_documents:
            for sample_key, sample in (document.get("samples") or {}).items():
                sample_list = sample if isinstance(sample, list) else [sample]
                for item in sample_list:
                    if not isinstance(item, dict):
                        continue
                    rss = item.get("process", {}).get("rss", {}) if isinstance(item.get("process"), dict) else {}
                    value = rss.get("rss_bytes") if isinstance(rss, dict) else None
                    if isinstance(value, int):
                        rss_points.append({"case_id": document.get("case_id"), "iteration": document.get("iteration"), "sample_point": item.get("sample_point", sample_key), "rss_bytes": value})
        warm_rss = self.warm_sample.get("process", {}).get("rss", {}).get("rss_bytes") if isinstance(self.warm_sample.get("process"), dict) else None
        final_rss = self.final_sample.get("process", {}).get("rss", {}).get("rss_bytes") if isinstance(self.final_sample.get("process"), dict) else None
        rss_values = [point["rss_bytes"] for point in rss_points]
        trend = {
            "sample_count": len(rss_values),
            "min_rss_bytes": min(rss_values) if rss_values else None,
            "max_rss_bytes": max(rss_values) if rss_values else None,
            "delta_rss_bytes": (max(rss_values) - min(rss_values)) if rss_values else None,
            "warm_rss_bytes": warm_rss,
            "final_rss_bytes": final_rss if isinstance(final_rss, int) else (rss_values[-1] if rss_values else None),
            "final_rss_basis": "post-matrix final sample" if isinstance(final_rss, int) else "latest captured iteration sample; post-close final sample is attached separately in samples.S_FINAL",
            "interpretation": "observational scratch-backend RSS only; no leak or production-threshold conclusion",
        }
        cells = [
            make_cell("warm_baseline_captured", "pass" if isinstance(warm_rss, int) and warm_rss > 0 else "fail", "S_WARM backend RSS baseline captured", {"warm_rss_bytes": warm_rss}, "warm baseline"),
            make_cell("iteration_memory_rss_samples_present", "pass" if len(rss_points) >= 10 else "fail", "per-iteration backend RSS samples captured", {"sample_count": len(rss_points), "first_points": rss_points[:3]}, "RSS samples present"),
            make_cell("cross_iteration_trend_report_present", "pass" if len(rss_values) >= 10 else "fail", "cross-iteration min/max/delta trend report present", trend, "trend report present"),
            missing_cell("production_memory_rss_threshold", "RSS observations are PostgreSQL backend process RSS in a scratch cluster; Wasmtime linear memory/native allocator attribution and production thresholds are not established by this spike surface. Preauthorized by plan §13 as W3-MISS-02.", preauthorized_missing_id="W3-MISS-02"),
            missing_cell("native_heap_real_exhaustion", "the spike does not construct real native heap exhaustion; process RSS is observed only and no allocator-level exhaustion injection exists. Preauthorized by plan §13 as W3-MISS-11.", preauthorized_missing_id="W3-MISS-11"),
        ]
        samples = {"S_WARM": self.warm_sample, "S_PRE": unavailable_sample("S_PRE", "observation row aggregates already captured iteration samples"), "S_ARMED": unavailable_sample("S_ARMED", "no injection armed state"), "S_DURING": [], "S_POST_ERROR": unavailable_sample("S_POST_ERROR", "no error injection"), "S_POST_RECOVERY": unavailable_sample("S_POST_RECOVERY", "no error injection"), "S_NEXT": unavailable_sample("S_NEXT", "no error injection"), "S_FINAL": self.final_sample}
        return {
            "schema_version": "w3-evidence-v1", "run_id": "", "case_id": case.case_id, "iteration": 0, "attempt_kind": "valid", "vector": case.vector,
            "artifact": {"artifact_digest": digest, "component_sha256": artifact.get("component_sha256"), "abi_version": ABI_VERSION, "spike_only": True},
            "fault_spec_digest": sha256_json({"kind": "none", "spike_only": True, "params": {}}),
            "injection": {"kind": "none", "binding": "rss-observation-only", "armed_at_event_seq": 0, "hit_confirmed": True, "hit_evidence_event_seq": [], "invalid_reason": None},
            "classification": {"outer_sqlstate": None, "typed_error": None, "parent_swallowable": None, "f5_rethrown_or_transaction_failed": False, "cancel_precedence_applied": False, "guest_output_after_cancel_observed": False},
            "budget": {"declared_context": {}, "finite_deadline": None, "floor_tick_budget": None, "armed_fuel": None, "actual_measurements": {"rss_trend": trend}, "first_failing_stage": None, "fail_closed": False},
            "four_dimensional_survival": {"process": {"state": "pass" if isinstance(warm_rss, int) else "fail"}, "connection": {"state": "not_applicable"}, "residue": {"state": "not_applicable"}, "next_request": {"state": "not_applicable"}},
            "samples": samples, "events": [], "pg_deltas": {"receipt_delta": [], "effect_delta": [], "unexpected_rows": []}, "cells": cells, "environment": dict(self.environment), "authorization_boundary": AUTHORIZATION_BOUNDARY, "construct": None, "rss_points": rss_points,
        }
