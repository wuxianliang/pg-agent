#!/usr/bin/env python3
"""V29 G2 M8-C successor-creation gate: seven real-concurrency lanes.

Scope: `G2-PARK-SUCCESSOR-CREATION` only.  The seven lanes are the M8-C half of
the historical 39-lane M8 split (32 belong to M8-R and are not repeated here):

  dual_steer.same_key_same_bytes
  dual_steer.same_key_different_bytes
  dual_steer.different_keys
  steer_order.steer_before_barrier
  steer_order.barrier_before_steer
  steer_order.steer_before_resolve
  steer_order.resolve_before_steer

Every lane drives the real production entrypoints on a disposable fresh `g4r`
chain: `v29_cordis.session_start`, the real `RuntimeWorker` over the frozen
`advance` writer, `v29_cordis.barrier_stage`, the operator writers
`v29_cordis.g4_report_execution_debt` / `v29_cordis.debt_resolve`, and
`v29_cordis.session_steer` (terminal-successor branch).  No test-only writer,
no Orafixture debt, no table DML from a business role, no synthetic locks.

The matrix must prove, collectively and per the mapping in LANE_PROOFS:

  unique_successor     the two concurrent parties produce exactly one successor
  atomic_generation    the successor run, its receipt and the binding switch are
                       one all-or-nothing authority transaction (generation +1)
  loser_zero_write     the losing party performs no write at all (exact replay,
                       stable conflict, or stable stale)
  not_ready_refusal    with no published `ready_for_successor` witness, or with a
                       mismatched terminal digest, the steer fails closed

Static mode opens no database.  Live mode creates exactly one disposable
cluster and destroys it with a recorded cleanup proof.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json
from v29.runtime.barrier import BARRIER_STAGES
from v29.runtime.gateway import FakeProviderGateway
from v29.runtime.session import SessionAPI, derive_session_id
from v29.runtime.worker import DriverStep, RunObservation, RuntimeWorker
import cordis_b5_fixture as fx
import v29.migrations as migrations

# ---------------------------------------------------------------------------
# Static lane contract
# ---------------------------------------------------------------------------

GATE_LABEL = "g2-m8c-successor-creation"
CLUSTER_LABEL = "a2-m8c-fresh"

M8C_LANES = (
    "dual_steer.same_key_same_bytes",
    "dual_steer.same_key_different_bytes",
    "dual_steer.different_keys",
    "steer_order.steer_before_barrier",
    "steer_order.barrier_before_steer",
    "steer_order.steer_before_resolve",
    "steer_order.resolve_before_steer",
)
DUAL_STEER_LANES = M8C_LANES[:3]
STEER_ORDER_LANES = M8C_LANES[3:]

PROOF_UNIQUE = "unique_successor"
PROOF_ATOMIC = "atomic_generation"
PROOF_ZERO_WRITE = "loser_zero_write"
PROOF_REFUSAL = "not_ready_refusal"
PROOF_CODES = (PROOF_UNIQUE, PROOF_ATOMIC, PROOF_ZERO_WRITE, PROOF_REFUSAL)

# Which of the four required proofs each lane asserts directly.  The union must
# cover all four; the static contract enforces that.
LANE_PROOFS: dict[str, tuple[str, ...]] = {
    "dual_steer.same_key_same_bytes": (PROOF_UNIQUE, PROOF_ATOMIC, PROOF_ZERO_WRITE),
    "dual_steer.same_key_different_bytes": (PROOF_UNIQUE, PROOF_ATOMIC, PROOF_ZERO_WRITE),
    "dual_steer.different_keys": (PROOF_UNIQUE, PROOF_ATOMIC, PROOF_ZERO_WRITE),
    "steer_order.steer_before_barrier": (PROOF_UNIQUE, PROOF_ATOMIC, PROOF_ZERO_WRITE,
                                         PROOF_REFUSAL),
    "steer_order.barrier_before_steer": (PROOF_UNIQUE, PROOF_ATOMIC),
    "steer_order.steer_before_resolve": (PROOF_UNIQUE, PROOF_ATOMIC, PROOF_ZERO_WRITE,
                                         PROOF_REFUSAL),
    "steer_order.resolve_before_steer": (PROOF_UNIQUE, PROOF_ATOMIC, PROOF_ZERO_WRITE,
                                         PROOF_REFUSAL),
}

# Concurrency witness expected per lane.  `run_row` waits are reported by
# PostgreSQL as an ungranted transactionid ShareLock; `advisory` waits as an
# ungranted advisory ExclusiveLock.  The two steer/resolve lanes share no lock
# by construction (see the report), so they carry an overlap witness instead.
LANE_EDGE = {
    "dual_steer.same_key_same_bytes": "advisory",
    "dual_steer.same_key_different_bytes": "advisory",
    "dual_steer.different_keys": "advisory",
    "steer_order.steer_before_barrier": "run_row",
    "steer_order.barrier_before_steer": "run_row",
    "steer_order.steer_before_resolve": "overlap",
    "steer_order.resolve_before_steer": "overlap",
}

# The exact canonical `session_steer` payload key set from
# v29/runtime/schema_v1.sql (terminal-successor branch).
STEER_PAYLOAD_KEYS = frozenset({
    "request_key", "session_id", "instruction", "expected_run_id",
    "expected_generation", "successor_input", "successor_budget",
})
STEER_SQL_PATH = ROOT / "v29" / "runtime" / "schema_v1.sql"
DESIGN_PATH = ROOT / "docs" / "designs" / "v29-g2-successor-ready-v1.md"
READY_STAGE = "ready_for_successor"

STATIC_MARKER = f"[passed] {GATE_LABEL}; live=no; lanes=0; cleanup=not_applicable"
FINAL_LIVE_MARKER = f"[passed] {GATE_LABEL}; live=yes; lanes=7; cleanup=pass"

LOCK_TIMEOUT_MS = 20000
STATEMENT_TIMEOUT_MS = 30000
OBSERVE_TIMEOUT_S = 10.0
THREAD_JOIN_S = 15.0
POLL_INTERVAL_S = 0.02

STATIC_CASES = 0
LIVE_CHECKS = 0
PASSED_LANES: list[str] = []
LANE_CHECKS: dict[str, int] = {}
LANE_EVIDENCE: dict[str, dict[str, Any]] = {}
CURRENT_LANE: str | None = None
CURRENT_PHASE = "startup"


class GateReject(Exception):
    def __init__(self, code: str, lane: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.lane = lane


class LiveFailure(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class IncompleteRun(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def static_check(condition: bool, code: str) -> None:
    global STATIC_CASES
    STATIC_CASES += 1
    if not condition:
        raise GateReject("static:" + code)


LAST_FAILED_CHECK = "none"


def live_check(condition: bool, label: str) -> None:
    global LIVE_CHECKS, LAST_FAILED_CHECK
    LIVE_CHECKS += 1
    if CURRENT_LANE is not None:
        LANE_CHECKS[CURRENT_LANE] = LANE_CHECKS.get(CURRENT_LANE, 0) + 1
    if not condition:
        LAST_FAILED_CHECK = label
        raise GateReject("live:" + label, CURRENT_LANE)


def lane_marker(lane_id: str) -> None:
    global PASSED_LANES
    if lane_id in PASSED_LANES:
        raise GateReject("lane_duplicate_marker", lane_id)
    PASSED_LANES = PASSED_LANES + [lane_id]
    print(f"[lane] {lane_id} pass", flush=True)


# ---------------------------------------------------------------------------
# Static contract
# ---------------------------------------------------------------------------

def _design_lane_block() -> tuple[str, ...]:
    """Extract the seven M8-C IDs from the tracked successor-ready design."""
    text = DESIGN_PATH.read_text(encoding="utf-8")
    ids: list[str] = []
    for match in re.finditer(r"^\s*(dual_steer|steer_order)\.([a-z_]+)\s*$", text,
                             flags=re.MULTILINE):
        ids.append(f"{match.group(1)}.{match.group(2)}")
    return tuple(dict.fromkeys(ids))


def _steer_sql_payload_keys() -> frozenset[str]:
    """Read the exact `exact_keys(payload, ARRAY[...])` set of session_steer."""
    text = STEER_SQL_PATH.read_text(encoding="utf-8")
    start = text.index("CREATE OR REPLACE FUNCTION v29_cordis.session_steer(")
    end = text.index("END $$;", start)
    body = text[start:end]
    match = re.search(r"exact_keys\(payload, ARRAY\[(.*?)\]\)", body, flags=re.DOTALL)
    if match is None:
        raise GateReject("static:steer_payload_keys_unreadable")
    return frozenset(re.findall(r"'([a-z_]+)'", match.group(1)))


def _static_contract() -> None:
    # 1. Fixed lane identity and order.
    static_check(len(M8C_LANES) == 7, "seven_lanes")
    static_check(len(set(M8C_LANES)) == 7, "lane_ids_unique")
    static_check(M8C_LANES == tuple(dict.fromkeys(M8C_LANES)), "lane_order_stable")
    static_check(len(DUAL_STEER_LANES) == 3, "dual_steer_three")
    static_check(len(STEER_ORDER_LANES) == 4, "steer_order_four")
    static_check(M8C_LANES == DUAL_STEER_LANES + STEER_ORDER_LANES, "lane_partition")
    static_check(_design_lane_block() == M8C_LANES, "lane_ids_match_design")

    # 2. Namespace disjointness from the M8-R half (32 lanes) without importing it.
    r_prefixes = ("ready.", "debt_barrier.")
    static_check(all(not lane.startswith(r_prefixes) for lane in M8C_LANES),
                 "r_namespace_disjoint")
    static_check({lane.split(".")[0] for lane in M8C_LANES} == {"dual_steer", "steer_order"},
                 "m8c_namespaces")
    # Historical 39 = 7 kinds x 4 states (28) + 4 debt/barrier + 3 dual + 4 order.
    static_check(7 * 4 + 4 + 3 + 4 == 39, "historical_39_arithmetic")
    static_check(7 * 4 + 4 == 32, "r_half_arithmetic")

    # 3. Proof mapping covers all four required proofs.
    static_check(set(LANE_PROOFS) == set(M8C_LANES), "proofs_cover_all_lanes")
    covered: set[str] = set()
    for lane in M8C_LANES:
        proofs = LANE_PROOFS[lane]
        static_check(len(set(proofs)) == len(proofs), "proofs_unique_per_lane")
        static_check(set(proofs) <= set(PROOF_CODES), "proofs_closed_set")
        static_check(len(proofs) >= 2, "proofs_minimum_two_per_lane")
        covered |= set(proofs)
    static_check(covered == set(PROOF_CODES), "proofs_union_complete")
    static_check(set(LANE_EDGE) == set(M8C_LANES), "edge_declared_per_lane")
    static_check({LANE_EDGE[lane] for lane in DUAL_STEER_LANES} == {"advisory"},
                 "dual_steer_edge_kind")
    static_check({LANE_EDGE[lane] for lane in STEER_ORDER_LANES} == {"run_row", "overlap"},
                 "steer_order_edge_kinds")

    # 4. Production steer request contract (no database).
    static_check(_steer_sql_payload_keys() == STEER_PAYLOAD_KEYS, "steer_payload_keys_match_sql")
    body = STEER_SQL_PATH.read_text(encoding="utf-8")
    steer_body = body[body.index("CREATE OR REPLACE FUNCTION v29_cordis.session_steer("):
                      body.index("CREATE OR REPLACE FUNCTION v29_cordis.session_respond(")]
    static_check("ready_for_successor" in steer_body, "steer_reads_ready_stage")
    static_check("'teardown_pending'" in steer_body, "steer_refusal_teardown_pending")
    static_check("'teardown_uncertain'" in steer_body, "steer_refusal_teardown_uncertain")
    static_check("g4_run_create" in steer_body, "steer_calls_production_run_create")
    static_check("binding_generation = new_binding" in steer_body,
                 "steer_updates_binding_generation")
    static_check("current_run_id = new_run" in steer_body, "steer_switches_current_run")

    # 5. Canonical request round trip for both request shapes used by the lanes.
    fixed_session = "11111111-1111-4111-8111-111111111111"
    fixed_run = "22222222-2222-4222-8222-222222222222"

    def build(key: str, instruction: str) -> bytes:
        return steer_request(
            request_key=key, session_id=fixed_session, instruction=instruction,
            expected_run_id=fixed_run, expected_generation=1,
            successor_input={"text": "next"}, successor_budget={"steps": 2},
        )

    one = build("a2m8c-static-key", "continue")
    two = build("a2m8c-static-key", "continue differently")
    static_check(one != two, "distinct_bytes_distinct_requests")
    static_check(build("a2m8c-static-key", "continue") == one, "request_bytes_deterministic")
    parsed = parse_canonical_json(one)
    static_check(set(parsed) == {"v", "method", "payload"}, "request_envelope_keys")
    static_check(parsed["v"] == 1 and parsed["method"] == "steer", "request_header")
    static_check(set(parsed["payload"]) == STEER_PAYLOAD_KEYS, "request_payload_keys")
    static_check(canonical_json_bytes(parsed) == one, "request_canonical_roundtrip")

    # 6. Profile and deterministic successor identity.
    static_check(13 in migrations.G4R_REQUIRED_VERSIONS, "g4r_includes_ready_step")
    static_check(migrations.G4R_REQUIRED_VERSIONS == tuple(sorted(
        set(migrations.G4V2_REQUIRED_VERSIONS) | {13})), "g4r_superset_of_g4v2")
    static_check("g4r" in migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS, "g4r_registered")
    principal = fx.principal_id("v29c_" + "0" * 20)
    successor = expected_successor_run_id(principal, "a2m8c-static-key")
    static_check(successor == expected_successor_run_id(principal, "a2m8c-static-key"),
                 "successor_id_deterministic")
    static_check(successor != expected_successor_run_id(principal, "a2m8c-static-key-2"),
                 "successor_id_key_sensitive")
    static_check(str(uuid.UUID(successor)) == successor, "successor_id_canonical_uuid")


# ---------------------------------------------------------------------------
# Deterministic successor identity (mirrors effect_id_for / run_id_for)
# ---------------------------------------------------------------------------

def expected_successor_run_id(principal: uuid.UUID, request_key: str) -> str:
    """`run_id_for(effect_id_for(principal, request_key, 'session_steer'))`."""
    effect_hex = hashlib.sha256(
        f"{principal}:session_steer:{request_key}".encode("utf-8")).hexdigest()[:32]
    effect = uuid.UUID(hex=effect_hex)
    run_hex = hashlib.sha256(f"run:{effect}".encode("utf-8")).hexdigest()[:32]
    return str(uuid.UUID(hex=run_hex))


def steer_request(*, request_key: str, session_id: str, instruction: str,
                  expected_run_id: str, expected_generation: int,
                  successor_input: Mapping[str, Any] | None = None,
                  successor_budget: Mapping[str, Any] | None = None) -> bytes:
    payload = {
        "request_key": request_key,
        "session_id": session_id,
        "instruction": instruction,
        "expected_run_id": expected_run_id,
        "expected_generation": int(expected_generation),
        "successor_input": dict(successor_input if successor_input is not None
                                else {"text": "successor input"}),
        "successor_budget": dict(successor_budget if successor_budget is not None
                                 else {"steps": 2}),
    }
    if set(payload) != STEER_PAYLOAD_KEYS:
        raise GateReject("steer_payload_keys_drift")
    return canonical_json_bytes({"v": 1, "method": "steer", "payload": payload})


def debt_resolve_request(*, request_key: str, debt_id: str, resolution_ref: str,
                         evidence_ref: str, resolution_kind: str = "resolved") -> bytes:
    return canonical_json_bytes({
        "schema": "v29-cordis-command-request/v1", "v": 1,
        "principal": "operator", "request_key": request_key,
        "method": "debt_resolve",
        "payload": {"debt_id": debt_id, "resolution_kind": resolution_kind,
                    "resolution_ref": resolution_ref, "evidence_ref": evidence_ref},
    })


# ---------------------------------------------------------------------------
# Scratch ownership, cleanup proofs and connections
# ---------------------------------------------------------------------------

class ScratchRegistry:
    """Owns the disposable cluster from creation onward."""

    def __init__(self) -> None:
        self.created = 0
        self.destroyed = 0
        self.proofs: dict[str, dict[str, Any]] = {}
        self._clusters: list[tuple[str, Any]] = []
        self.cleanup_errors: list[str] = []

    def create(self, label: str) -> Any:
        cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), label)
        self.created += 1
        self._clusters.append((label, cluster))
        return cluster

    def destroy_label(self, label: str) -> None:
        for index, (name, cluster) in enumerate(self._clusters):
            if name != label or label in self.proofs:
                continue
            self._clusters.pop(index)
            try:
                cluster.destroy()
            except BaseException:
                proof = dict(cluster.cleanup_proof)
                proof["cleanup_error"] = True
                self.cleanup_errors.append(label)
                self.proofs[label] = proof
                return
            self.proofs[label] = dict(cluster.cleanup_proof)
            self.destroyed += 1
            return

    def destroy_all(self) -> None:
        for label, _cluster in list(self._clusters):
            self.destroy_label(label)

    def proofs_ok(self) -> bool:
        if self.destroyed != self.created or self.cleanup_errors or self.created == 0:
            return False
        for proof in self.proofs.values():
            if not (proof.get("pg_ctl_returncode") == 0
                    and proof.get("postmaster_pid_absent") is True
                    and proof.get("root_removed") is True
                    and proof.get("socket_removed") is True
                    and proof.get("destroyed") is True):
                return False
        return True

    def all_ok(self) -> bool:
        return self.proofs_ok() and self.created == 1 and set(self.proofs) == {CLUSTER_LABEL}


class ConnectionBag:
    def __init__(self) -> None:
        self._connections: list[Any] = []

    def add(self, connection: Any) -> Any:
        self._connections.append(connection)
        return connection

    def close_all(self) -> None:
        for connection in reversed(self._connections):
            try:
                connection.close()
            except BaseException:
                pass


def open_login(cluster: Any, group: str, bag: ConnectionBag) -> Any:
    handle = fx.open_login(cluster, group)
    bag.add(handle.connection)
    return handle


def connect_bootstrap(cluster: Any, bag: ConnectionBag) -> Any:
    return bag.add(cluster.connect())


# ---------------------------------------------------------------------------
# 18-table ordered snapshot oracle
# ---------------------------------------------------------------------------

IDENTITY_KEYS: dict[str, tuple[str, ...]] = {
    "scopes": ("scope_id",),
    "installs": ("install_id",),
    "fibers": ("fiber_id",),
    "episodes": ("episode_id",),
    "contributions": ("contribution_id",),
    "pins": ("pin_id",),
    "runs": ("run_id",),
    "effects": ("effect_id",),
    "events": ("global_seq",),
    "event_allocator": ("singleton",),
    "requests": ("principal", "request_key"),
    "debts": ("debt_id",),
    "debt_resolutions": ("resolution_id",),
    "successor_readiness": ("run_id", "stage"),
    "session_bindings": ("session_id",),
    "compensation_policies": ("compensation_policy_id",),
    "operator_approvals": ("approval_ref",),
    "operator_reconcile_windows": ("window_id",),
}


def checked_snapshot(observer: Any) -> dict[str, list[dict[str, Any]]]:
    observer.rollback()
    try:
        with observer.cursor() as cursor:
            data = {name: fx._fetch_dicts(cursor, query)
                    for name, query in fx.SNAPSHOT_QUERIES.items()}
    finally:
        observer.rollback()
    if set(data) != set(IDENTITY_KEYS):
        raise GateReject("snapshot_table_set")
    return data


def row_key(table: str, row: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(row[field] for field in IDENTITY_KEYS[table])


def diff_detail(before: Mapping[str, list[dict[str, Any]]],
                after: Mapping[str, list[dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for table in sorted(before):
        old = {row_key(table, row): row for row in before[table]}
        new = {row_key(table, row): row for row in after[table]}
        inserted = new.keys() - old.keys()
        deleted = old.keys() - new.keys()
        updated = {key for key in old.keys() & new.keys() if old[key] != new[key]}
        if inserted or deleted or updated:
            out[table] = {"inserted": inserted, "deleted": deleted, "updated": updated}
    return out


def diff_counts(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, dict[str, int]]:
    return {table: {"inserted": len(parts["inserted"]), "deleted": len(parts["deleted"]),
                    "updated": len(parts["updated"])}
            for table, parts in diff_detail(before, after).items()}


def expect_no_change(before: Mapping[str, Any], after: Mapping[str, Any], code: str) -> None:
    live_check(before == after, code)


# ---------------------------------------------------------------------------
# SQL helpers
# ---------------------------------------------------------------------------

def sqlstate(exc: BaseException) -> str | None:
    return getattr(exc, "pgcode", None) or getattr(exc, "sqlstate", None)


def bootstrap_rows(connection: Any, sql: str,
                   params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            return fx._fetch_dicts(cursor, sql, params)
    finally:
        connection.rollback()


def bootstrap_one(connection: Any, sql: str,
                  params: tuple[Any, ...] = ()) -> dict[str, Any]:
    rows = bootstrap_rows(connection, sql, params)
    if len(rows) != 1:
        raise GateReject("singleton_read")
    return rows[0]


def read_in_tx(connection: Any, sql: str,
               params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    """Read inside the caller's transaction; never rollback or commit."""
    with connection.cursor() as cursor:
        return fx._fetch_dicts(cursor, sql, params)


def stage_connection(connection: Any) -> None:
    """Explicit READ COMMITTED transaction with bounded lock/statement waits."""
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
        cursor.execute(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT_MS}ms'")
        cursor.execute(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT_MS}ms'")
        cursor.execute("SHOW transaction_isolation")
        isolation = cursor.fetchone()[0]
        cursor.execute("SHOW transaction_read_only")
        read_only = cursor.fetchone()[0]
    live_check(connection.info.transaction_status == 2, "explicit_rc_tx_open")
    live_check(isolation == "read committed", "rc_isolation_effective")
    live_check(read_only == "off", "writer_not_read_only")


def begin_rc(connection: Any) -> None:
    live_check(connection.info.transaction_status == 0, "connection_was_idle")
    stage_connection(connection)


def reconnect(connection: Any) -> None:
    try:
        connection.rollback()
    except BaseException:
        pass


def open_readonly_observer(cluster: Any, bag: ConnectionBag) -> Any:
    observer = bag.add(cluster.connect())
    observer.set_session(readonly=True, isolation_level="READ COMMITTED")
    observer.commit()
    live_check(observer.info.transaction_status == 0, "observer_idle")
    live_check(bootstrap_one(observer, "SHOW transaction_read_only")["transaction_read_only"]
               == "on", "observer_default_read_only")
    return observer


# ---------------------------------------------------------------------------
# Production call wrappers
# ---------------------------------------------------------------------------

def call_steer(connection: Any, request: bytes, *, commit: bool = True) -> dict[str, Any]:
    """Execute the real `v29_cordis.session_steer(bytea)` authority."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.session_steer(%s::bytea)", (request,))
        raw = bytes(cursor.fetchone()[0])
    if commit:
        connection.commit()
    response = parse_canonical_json(raw)
    live_check(raw == canonical_json_bytes(response), "steer_response_canonical")
    if response.get("ok") is True:
        live_check(response["disposition"] in {"committed", "replay"},
                   "steer_success_disposition")
    else:
        live_check(response["disposition"] in {"stale", "conflict", "invalid"},
                   "steer_refusal_disposition")
    return response


def call_barrier_stage(connection: Any, run_id: str, stage: str,
                       *, commit: bool = True) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.barrier_stage(%s::uuid, %s)", (run_id, stage))
        raw = bytes(cursor.fetchone()[0])
    if commit:
        connection.commit()
    response = parse_canonical_json(raw)
    live_check(raw == canonical_json_bytes(response), "barrier_response_canonical")
    return response


def call_dispute(connection: Any, run_id: str, effect_id: str, outcome_digest: str,
                 evidence_ref: str, *, commit: bool = True) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT v29_cordis.g4_report_execution_debt(%s::uuid, %s::uuid, %s, %s)",
            (run_id, effect_id, outcome_digest, evidence_ref),
        )
        raw = bytes(cursor.fetchone()[0])
    if commit:
        connection.commit()
    response = parse_canonical_json(raw)
    live_check(raw == canonical_json_bytes(response), "dispute_response_canonical")
    return response


def call_debt_resolve(connection: Any, request: bytes, *,
                      commit: bool = True) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (request,))
        raw = bytes(cursor.fetchone()[0])
    if commit:
        connection.commit()
    response = parse_canonical_json(raw)
    live_check(raw == canonical_json_bytes(response), "resolve_response_canonical")
    return response


# ---------------------------------------------------------------------------
# Session/driver plumbing over the real production writer
# ---------------------------------------------------------------------------

class SqlSessionPort:
    """Canonical session command port over one LOGIN connection."""

    def __init__(self, connection: Any) -> None:
        self.connection = connection

    def send(self, request_canonical: bytes) -> bytes:
        request = parse_canonical_json(request_canonical)
        method = request["method"]
        if method not in {"start", "poll", "wait", "cancel", "respond"}:
            raise GateReject("session_method")
        with self.connection.cursor() as cursor:
            cursor.execute(f"SELECT v29_cordis.session_{method}(%s::bytea)",
                           (request_canonical,))
            raw = bytes(cursor.fetchone()[0])
        self.connection.commit()
        return raw


class SqlDriver:
    """Minimal DriverPort adapter: claims and settles through frozen advance."""

    def __init__(self, connection: Any, observer: Any) -> None:
        self.connection = connection
        self.observer = observer

    def _run_row(self, run_id: str) -> tuple[Any, ...]:
        self.observer.rollback()
        try:
            with self.observer.cursor() as cursor:
                cursor.execute(
                    "SELECT status, ended_at IS NOT NULL, interaction, cancel_intent, "
                    " (SELECT count(*) FROM v29_cordis.effects e WHERE e.run_id=r.run_id "
                    "   AND e.kind<>'barrier' AND e.status IN ('ready','claimed')) "
                    "FROM v29_cordis.runs r WHERE r.run_id=%s::uuid",
                    (run_id,),
                )
                row = cursor.fetchone()
        finally:
            self.observer.rollback()
        if row is None:
            raise GateReject("run_missing")
        return row

    def observe(self, run_id: str) -> RunObservation:
        row = self._run_row(run_id)
        status = str(row[0])
        interaction = row[2] if isinstance(row[2], Mapping) else None
        return RunObservation(
            run_id=run_id, status=status,
            terminal=status in {"terminal_success", "terminal_failure",
                                "terminal_cancelled", "terminal_blocked"},
            blocked_unknown=status == "blocked_unknown",
            cancel_requested=row[3] is not None,
            active_effects=int(row[4]),
            waiting_interaction_id=(interaction or {}).get("interaction_id"),
        )

    def _context(self, run_id: str, current_effect: str) -> dict[str, Any]:
        self.observer.rollback()
        try:
            with self.observer.cursor() as cursor:
                cursor.execute("SELECT input FROM v29_cordis.runs WHERE run_id=%s::uuid",
                               (run_id,))
                row = cursor.fetchone()
                cursor.execute(
                    "SELECT effect_id::text, kind, status, input, outcome "
                    "FROM v29_cordis.effects WHERE run_id=%s::uuid AND effect_id<>%s::uuid "
                    "AND kind IN ('model_call','tool_call') ORDER BY created_at, effect_id",
                    (run_id, current_effect),
                )
                history = [
                    {"effect_id": r[0], "kind": r[1], "status": r[2], "input": r[3],
                     "outcome": r[4]}
                    for r in cursor.fetchall()
                ]
        finally:
            self.observer.rollback()
        return {"run_input": row[0] if row else {}, "history": history}

    def step(self, run_id: str, *, allow_dispatch: bool = True) -> DriverStep | None:
        if not allow_dispatch:
            return None
        self.observer.rollback()
        try:
            with self.observer.cursor() as cursor:
                cursor.execute(
                    "SELECT effect_id::text, kind, input FROM v29_cordis.effects "
                    "WHERE run_id=%s::uuid AND kind IN ('model_call','tool_call') "
                    "AND status='ready' ORDER BY created_at, effect_id LIMIT 1",
                    (run_id,),
                )
                row = cursor.fetchone()
        finally:
            self.observer.rollback()
        if row is None:
            return None
        effect_id, kind, effect_input = row[0], row[1], row[2]
        _raw, response, _request = fx.advance(
            self.connection, effect_id, fx.claim(5000), label="claim",
        )
        if not isinstance(response.get("claim"), Mapping):
            raise GateReject("claim_failed")
        context = self._context(run_id, effect_id)
        return DriverStep(effect_id=effect_id, token=dict(response["claim"]),
                          kind=kind, input=effect_input, context=context)

    def settle(self, run_id: str, effect_id: str, token: Mapping[str, Any],
               outcome: Mapping[str, Any]) -> Mapping[str, Any]:
        if outcome.get("claim") != token:
            raise GateReject("settlement_token_drift")
        _raw, response, _request = fx.advance(
            self.connection, effect_id, dict(outcome), label="settle",
        )
        if response.get("disposition") not in {"committed", "replay"}:
            raise GateReject("settlement_refused")
        return response

    def refresh(self, run_id: str) -> Mapping[str, Any]:
        with self.connection.cursor() as cursor:
            cursor.execute("SELECT v29_cordis.session_refresh_run(%s::uuid)", (run_id,))
            value = cursor.fetchone()[0]
        self.connection.commit()
        return value if isinstance(value, Mapping) else {}


def idle_callback_check(world: Any) -> None:
    live_check(world.runtime.info.transaction_status == 0, "runtime_connection_idle")
    live_check(world.bootstrap.info.transaction_status == 0, "observer_connection_idle")


def session_start(world: Any, api: SessionAPI, *, steps: int, label: str) -> dict[str, Any]:
    client_key = f"a2m8c-client-{label}-{uuid.uuid4().hex}"
    request_key = f"a2m8c-start-{label}-{uuid.uuid4().hex}"
    started = api.start(
        principal=world.runtime_login, client_session_key=client_key,
        request_key=request_key, input={"text": "a2 m8c successor creation"},
        budget={"steps": steps}, catalog={"owner_fiber_id": world.runner_fiber},
    )
    live_check(started["ok"] is True and started["disposition"] == "committed",
               "session_start_committed")
    live_check(started["session_id"] == derive_session_id(world.runtime_login, client_key),
               "session_id_deterministic")
    return started


def drive_final(world: Any, driver: SqlDriver, run_id: str) -> dict[str, Any]:
    def model(dispatch: Any, context: Any) -> dict[str, Any]:
        idle_callback_check(world)
        return {"text": "done", "tool_calls": [], "interaction": None,
                "final": True, "usage": None}

    gateway = FakeProviderGateway(model_handler=model)
    result = RuntimeWorker(driver, gateway, max_steps=3).drive(run_id)
    live_check(result["terminal"] is True and result["status"] == "terminal_success",
               "run_terminal_success")
    live_check(result["blocked_unknown"] is False, "run_not_blocked")
    return result


def drive_tool_once(world: Any, driver: SqlDriver, run_id: str) -> dict[str, Any]:
    """Real model -> one tool call -> model final path (one succeeded tool effect)."""
    model_calls = {"n": 0}

    def model(dispatch: Any, context: Any) -> dict[str, Any]:
        idle_callback_check(world)
        model_calls["n"] += 1
        if model_calls["n"] == 1:
            return {
                "text": "single tool", "interaction": None, "final": False, "usage": None,
                "tool_calls": [{"call_id": "a2m8c-call-1", "key": "slot:tools:main",
                                "args": {"n": 7}}],
            }
        return {"text": "done", "tool_calls": [], "interaction": None, "final": True,
                "usage": None}

    def tool(dispatch: Any, context: Any) -> dict[str, Any]:
        idle_callback_check(world)
        return {"status": "ok", "output": {"value": dispatch.input["args"]["n"]},
                "usage": None}

    gateway = FakeProviderGateway(model_handler=model,
                                  tool_handlers={"slot:tools:main": tool})
    result = RuntimeWorker(driver, gateway, max_steps=5).drive(run_id)
    live_check(result["terminal"] is True and result["status"] == "terminal_success",
               "tool_run_terminal_success")
    live_check(result["steps"] == 3, "tool_run_three_steps")
    live_check(gateway.send_count == 3, "tool_run_three_dispatches")
    return result


def install_world(cluster: Any, bootstrap: Any, bag: ConnectionBag, prefix: str) -> Any:
    loader = open_login(cluster, "v29_loader_admin", bag)
    runtime = open_login(cluster, "v29_runtime", bag)
    operator = open_login(cluster, "v29_operator", bag)
    readonly = open_login(cluster, "v29_readonly", bag)
    root = fx.install_root(loader.connection, label=f"{prefix} root")
    root_owner = fx.activate(loader.connection, bootstrap, root.payload["fiber_id"],
                             max_steps=64, label=f"{prefix} root activation").owner
    model = fx.install_owned(
        loader.connection, bootstrap, root_owner,
        provides=[{"key": "slot:model:main", "descriptor": {"capability": "model_call"},
                   "contract_version": "a2m8c-model-v1"}],
        label=f"{prefix} model provider",
    )
    fx.activate(loader.connection, bootstrap, model.payload["fiber_id"], max_steps=64,
                label=f"{prefix} model activation")
    tools = fx.install_owned(
        loader.connection, bootstrap, root_owner,
        provides=[{"key": "slot:tools:main", "descriptor": {"capability": "tool_call"},
                   "contract_version": "a2m8c-tools-v1"}],
        label=f"{prefix} tool provider",
    )
    fx.activate(loader.connection, bootstrap, tools.payload["fiber_id"], max_steps=64,
                label=f"{prefix} tool activation")
    runner = fx.install_owned(
        loader.connection, bootstrap, root_owner,
        requires=["slot:model:main", "slot:tools:main"],
        label=f"{prefix} runner",
    )
    runner_owner = fx.activate(loader.connection, bootstrap, runner.payload["fiber_id"],
                               max_steps=64, label=f"{prefix} runner activation").owner
    return _LiveWorld(
        cluster=cluster, bootstrap=bootstrap, loader=loader.connection,
        runtime=runtime.connection, operator=operator.connection,
        readonly=readonly.connection, runtime_login=runtime.login,
        operator_login=operator.login, loader_login=loader.login,
        readonly_login=readonly.login, runner_fiber=runner_owner.fiber_id,
    )


@dataclass
class _LiveWorld:
    cluster: Any
    bootstrap: Any
    loader: Any
    runtime: Any
    operator: Any
    readonly: Any
    runtime_login: str
    operator_login: str
    loader_login: str
    readonly_login: str
    runner_fiber: str


# ---------------------------------------------------------------------------
# Live context, run facts, stage prefix and successor assertions
# ---------------------------------------------------------------------------

@dataclass
class LiveContext:
    cluster: Any
    bag: ConnectionBag
    world: Any
    api: SessionAPI
    driver: SqlDriver
    observer: Any

    def login(self, group: str) -> Any:
        return open_login(self.cluster, group, self.bag)

    def session_connection(self) -> Any:
        """A second connection authenticated as the session-owning runtime login.

        Session bindings and receipts are keyed by `(principal, session_id)` where
        the principal is the database login (`session_user`), so every steer
        participant must present the same identity that ran `session_start`.
        """
        return self.bag.add(self.cluster.connect(login=self.world.runtime_login))

    def operator_connection(self) -> Any:
        return self.bag.add(self.cluster.connect(login=self.world.operator_login))

    def principal(self) -> uuid.UUID:
        return fx.principal_id(self.world.runtime_login)


@dataclass
class Facts:
    run_id: str
    session_id: str
    driving_generation: int
    binding_generation: int
    terminal_digest: str | None
    tool_effect_id: str | None = None
    tool_outcome_digest: str | None = None
    prefix: dict[str, dict[str, Any]] = field(default_factory=dict)


def run_row_for(observer: Any, run_id: str) -> dict[str, Any]:
    return bootstrap_one(
        observer,
        "SELECT run_id::text AS run_id, status, scope_id::text AS scope_id, "
        " driving_generation, terminal_digest, ended_at::text AS ended_at, "
        " owner_fiber_id::text AS owner_fiber_id, result "
        "FROM v29_cordis.runs WHERE run_id=%s::uuid", (run_id,),
    )


def binding_row(observer: Any, session_id: str) -> dict[str, Any]:
    return bootstrap_one(
        observer,
        "SELECT session_id::text AS session_id, principal, current_run_id::text AS current_run_id, "
        " current_run_request_key, binding_generation "
        "FROM v29_cordis.session_bindings WHERE session_id=%s::uuid", (session_id,),
    )


def run_count(observer: Any) -> int:
    return int(bootstrap_one(observer, "SELECT count(*) AS n FROM v29_cordis.runs")["n"])


def table_count(observer: Any, table: str, where: str,
                params: tuple[Any, ...]) -> int:
    return int(bootstrap_one(observer, f"SELECT count(*) AS n FROM v29_cordis.{table} "
                                       f"WHERE {where}", params)["n"])


def tool_effect_for(observer: Any, run_id: str) -> dict[str, Any]:
    rows = bootstrap_rows(
        observer,
        "SELECT effect_id::text AS effect_id, status, outcome, outcome_digest "
        "FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='tool_call' "
        "ORDER BY created_at, effect_id", (run_id,),
    )
    if len(rows) != 1:
        raise GateReject("single_tool_effect_expected")
    return rows[0]


def publish_prefix(ctx: LiveContext, run_id: str, *, upto: int) -> dict[str, dict[str, Any]]:
    """Publish barrier stages 1..upto, skipping stages already published.

    Re-publishing an already published stage is the documented replay path; the
    lanes that need a *fresh* publication (stage 6 in the competition lanes) call
    `call_barrier_stage` directly so the replay branch can never mask a refusal.
    """
    already = {
        row["stage"] for row in bootstrap_rows(
            ctx.observer,
            "SELECT stage FROM v29_cordis.successor_readiness "
            "WHERE run_id=%s::uuid ORDER BY stage_seq", (run_id,),
        )
    }
    first: dict[str, dict[str, Any]] = {}
    for index, stage in enumerate(BARRIER_STAGES[:upto]):
        if stage in already:
            first[stage] = bootstrap_one(
                ctx.observer,
                "SELECT stage, stage_seq, effect_id::text AS effect_id, "
                " stage_input_digest, terminal_digest, ready, debt_ids "
                "FROM v29_cordis.successor_readiness "
                "WHERE run_id=%s::uuid AND stage=%s", (run_id, stage),
            )
            continue
        response = call_barrier_stage(ctx.world.runtime, run_id, stage)
        live_check(response["ok"] is True and response["disposition"] == "committed",
                   "prefix_stage_committed")
        live_check(response["stage_seq"] == index + 1, "prefix_stage_seq")
        if stage == READY_STAGE:
            live_check(response["ready"] is True, "ready_stage_flag")
            live_check(response["barrier_digest"] is not None, "ready_stage_barrier_digest")
        else:
            live_check(response["ready"] is False, "prefix_stage_not_ready")
            live_check(response["debt_ids"] == [], "prefix_stage_no_debt_ids")
            live_check(response["stage_input"]["blocking_debt_ids"] == [],
                       "prefix_stage_input_no_blocking")
        first[stage] = response
    row = run_row_for(ctx.observer, run_id)
    if upto >= 4:
        live_check(row["terminal_digest"] is not None
                   and row["terminal_digest"] == first["publish"]["terminal_digest"],
                   "publish_stage_sets_terminal_digest")
    else:
        live_check(row["terminal_digest"] is None, "no_terminal_digest_before_publish")
    live_check(table_count(ctx.observer, "successor_readiness", "run_id=%s::uuid",
                           (run_id,)) == upto, "prefix_stage_count")
    return first


def prepare(ctx: LiveContext, *, publish: int, with_tool: bool, label: str) -> Facts:
    world = ctx.world
    steps = 6 if with_tool else 3
    started = session_start(world, ctx.api, steps=steps, label=label)
    run_id = started["run_id"]
    if with_tool:
        drive_tool_once(world, ctx.driver, run_id)
    else:
        drive_final(world, ctx.driver, run_id)
    row = run_row_for(ctx.observer, run_id)
    live_check(row["status"] == "terminal_success" and row["ended_at"] is not None,
               "prepare_run_terminal_success")
    live_check(row["owner_fiber_id"] == world.runner_fiber, "prepare_owner_fiber")
    binding = binding_row(ctx.observer, started["session_id"])
    live_check(binding["current_run_id"] == run_id, "prepare_binding_points_at_run")
    prefix = publish_prefix(ctx, run_id, upto=publish) if publish else {}
    facts = Facts(
        run_id=run_id, session_id=started["session_id"],
        driving_generation=int(row["driving_generation"]),
        binding_generation=int(binding["binding_generation"]),
        terminal_digest=row["terminal_digest"], prefix=prefix,
    )
    if with_tool:
        tool = tool_effect_for(ctx.observer, run_id)
        live_check(tool["status"] == "succeeded", "prepare_tool_effect_succeeded")
        live_check(tool["outcome_digest"] is not None, "prepare_tool_outcome_digest")
        facts.tool_effect_id = tool["effect_id"]
        facts.tool_outcome_digest = tool["outcome_digest"]
    return facts


def assert_steer_committed(response: Mapping[str, Any], facts: Facts) -> None:
    error = response.get("error") or {}
    live_check(response["ok"] is True,
               "steer_ok[" + str(response.get("disposition")) + "/"
               + str(error.get("code")) + "/"
               + str((error.get("detail") or {}).get("reason")) + "]")
    live_check(response["disposition"] == "committed", "steer_committed")
    live_check(response["session_id"] == facts.session_id, "steer_session_identity")
    live_check(response["binding_generation"] == facts.binding_generation + 1,
               "steer_binding_generation_increment")
    live_check(response["run_id"] != facts.run_id, "steer_new_run_identity")
    live_check(response["snapshot"]["status"] == "running", "steer_successor_running")
    live_check(response["snapshot"]["driving_generation"] == 1,
               "steer_successor_generation_reset")


def assert_refusal(response: Mapping[str, Any], *, disposition: str, code: str,
                   retryable: bool, facts: Facts) -> None:
    live_check(response["ok"] is False, "refusal_not_ok")
    live_check(response["disposition"] == disposition, "refusal_disposition")
    live_check(response["error"]["code"] == code, "refusal_code")
    live_check(response["error"]["retryable"] is retryable, "refusal_retryable")
    if response.get("session_id") is not None:
        live_check(response["session_id"] == facts.session_id, "refusal_session_identity")


def assert_successor_committed(ctx: LiveContext, facts: Facts, response: Mapping[str, Any],
                               *, request_key: str) -> str:
    """Binding switch + successor run + receipt + first model effect, all committed."""
    successor = response["run_id"]
    expected = expected_successor_run_id(ctx.principal(), request_key)
    live_check(successor == expected, "successor_identity_deterministic")
    binding = binding_row(ctx.observer, facts.session_id)
    live_check(binding["current_run_id"] == successor, "binding_switched_to_successor")
    live_check(int(binding["binding_generation"]) == facts.binding_generation + 1,
               "binding_generation_advanced_once")
    live_check(binding["current_run_request_key"] == request_key,
               "binding_records_winning_request_key")
    row = run_row_for(ctx.observer, successor)
    live_check(row["status"] == "running" and row["ended_at"] is None,
               "successor_run_running")
    live_check(row["owner_fiber_id"] == ctx.world.runner_fiber, "successor_owner_fiber")
    live_check(int(row["driving_generation"]) == 1, "successor_driving_generation_one")
    request_rows = bootstrap_rows(
        ctx.observer,
        "SELECT verb, response_envelope->>'disposition' AS disposition "
        "FROM v29_cordis.requests WHERE principal=%s AND request_key=%s",
        (ctx.world.runtime_login, request_key),
    )
    live_check(len(request_rows) == 1, "successor_receipt_single")
    live_check(request_rows[0]["verb"] == "steer", "successor_receipt_verb")
    live_check(request_rows[0]["disposition"] == "committed",
               "successor_receipt_disposition")
    live_check(table_count(
        ctx.observer, "effects",
        "run_id=%s::uuid AND kind='model_call' AND status='ready'", (successor,)) == 1,
        "successor_first_model_effect")
    live_check(table_count(ctx.observer, "successor_readiness", "run_id=%s::uuid",
                           (successor,)) == 0, "successor_has_no_barrier_yet")
    return successor


def drain_successor(ctx: LiveContext, successor: str) -> None:
    """Drive the successor to terminal so the fiber has no open run afterwards."""
    drive_final(ctx.world, ctx.driver, successor)
    row = run_row_for(ctx.observer, successor)
    live_check(row["status"] == "terminal_success", "successor_drained_terminal")


# ---------------------------------------------------------------------------
# Concurrency witnesses
# ---------------------------------------------------------------------------

class WaiterThread:
    """Participant B's production call on an independent non-daemon thread."""

    def __init__(self, connection: Any, call: Callable[[], Any]) -> None:
        self.connection = connection
        self.box: dict[str, Any] = {}
        self._call = call
        self.thread = threading.Thread(target=self._run, daemon=False, name="a2m8c-waiter")

    def _run(self) -> None:
        try:
            self.connection.rollback()
            stage_connection(self.connection)
            self.box["result"] = self._call()
        except BaseException as exc:
            self.box["error"] = type(exc).__name__
            self.box["sqlstate"] = sqlstate(exc)

    def start(self) -> "WaiterThread":
        self.thread.start()
        return self

    def join(self) -> Any:
        self.thread.join(THREAD_JOIN_S)
        live_check(not self.thread.is_alive(), "waiter_settled_within_bound")
        live_check("error" not in self.box, "waiter_no_thread_exception")
        live_check(self.box.get("sqlstate") != "40P01", "waiter_no_deadlock")
        live_check("result" in self.box, "waiter_produced_result")
        live_check(self.connection.info.transaction_status == 2, "waiter_open_tx_after_return")
        return self.box["result"]

    def cleanup(self, *, primary: BaseException | None, holder: Any = None) -> None:
        errors: list[str] = []
        if holder is not None:
            try:
                holder.rollback()
            except BaseException as exc:
                errors.append("holder:" + type(exc).__name__)
        self.thread.join(THREAD_JOIN_S)
        if self.thread.is_alive():
            try:
                self.connection.cancel()
            except BaseException as exc:
                errors.append("cancel:" + type(exc).__name__)
            self.thread.join(THREAD_JOIN_S)
        if self.thread.is_alive():
            errors.append("waiter_still_running")
        try:
            self.connection.rollback()
        except BaseException as exc:
            errors.append("waiter:" + type(exc).__name__)
        if errors:
            self.box["cleanup_error"] = ",".join(errors)
            if primary is None:
                raise LiveFailure("waiter_cleanup_failed")


def connection_lock_facts(observer: Any, pid: int) -> dict[str, Any]:
    activity = bootstrap_rows(
        observer,
        "SELECT pid, state, wait_event_type, wait_event, backend_xid::text AS xid, query "
        "FROM pg_stat_activity WHERE pid = %s", (pid,),
    )
    locks = bootstrap_rows(
        observer,
        "SELECT locktype, coalesce(relation::regclass::text, '') AS rel, page, tuple, "
        "coalesce(transactionid::text, '') AS xid, mode, granted "
        "FROM pg_locks WHERE pid = %s", (pid,),
    )
    blockers = bootstrap_rows(observer, "SELECT pg_blocking_pids(%s) AS pids", (pid,))
    return {
        "activity": activity[0] if activity else None,
        "locks": locks,
        "blockers": list(blockers[0]["pids"]) if blockers else [],
    }


def observe_wait_edge(observer: Any, waiter_pid: int, holder_pid: int, *,
                      expected_locktype: str,
                      waiter_row_table: str | None = None) -> dict[str, Any]:
    """Wait up to 10 s for the real wait edge waiter -> holder; fail if unseen."""
    deadline = time.monotonic() + OBSERVE_TIMEOUT_S
    seen: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        facts = connection_lock_facts(observer, waiter_pid)
        activity = facts["activity"]
        if (activity is not None and activity["state"] == "active"
                and activity["wait_event_type"] == "Lock"):
            seen = facts
            break
        time.sleep(POLL_INTERVAL_S)
    live_check(seen is not None, "wait_edge_observed")
    assert seen is not None
    activity = seen["activity"]
    live_check(waiter_pid != holder_pid, "wait_edge_distinct_pids")
    live_check(seen["blockers"] == [holder_pid], "wait_edge_blocking_pids_direct_holder")
    ungranted = [lock for lock in seen["locks"] if lock["granted"] is False]
    live_check(len(ungranted) == 1, "wait_edge_single_ungranted_lock")
    lock = ungranted[0]
    live_check(lock["locktype"] == expected_locktype, "wait_edge_ungranted_lock_kind")
    live_check(all(item["locktype"] != "relation" for item in ungranted),
               "wait_edge_not_table_lock")
    holder = connection_lock_facts(observer, holder_pid)
    holder_activity = holder["activity"]
    live_check(holder_activity is not None, "wait_edge_holder_present")
    live_check(holder_activity["state"] in {"active", "idle in transaction"},
               "wait_edge_holder_in_transaction")
    if expected_locktype == "transactionid":
        live_check(lock["xid"] != "", "wait_edge_ungranted_xid_present")
        live_check(holder_activity["xid"] == lock["xid"],
                   "wait_edge_holder_txid_matches")
        held = [item for item in holder["locks"]
                if item["locktype"] == "transactionid" and item["granted"] is True
                and item["xid"] == lock["xid"]]
        live_check(len(held) == 1, "wait_edge_holder_owns_txid")
        if waiter_row_table is not None:
            tuple_rows = [item for item in seen["locks"]
                          if item["granted"] is True and item["rel"] == waiter_row_table]
            live_check(len(tuple_rows) >= 1, "wait_edge_waiter_row_lock_observed")
    else:
        live_check(lock["mode"] in {"ExclusiveLock", "ShareLock"},
                   "wait_edge_advisory_lock_mode")
    return {
        "waiter_pid": waiter_pid, "holder_pid": holder_pid,
        "wait_event_type": activity["wait_event_type"],
        "wait_event": activity["wait_event"],
        "blockers": seen["blockers"],
        "ungranted": {"locktype": lock["locktype"], "mode": lock["mode"]},
        "holder_state": holder_activity["state"],
        "query_text": activity["query"],
    }


def overlap_witness(context_label: str, holder: Any, other: Any,
                    *, holder_visible_count: Callable[[], int]) -> dict[str, Any]:
    """Both participants hold overlapping uncommitted transactions.

    Lanes 6/7 pit `session_steer` against operator `debt_resolve`.  By source
    inspection those two authorities share no row/advisory lock
    (`session_steer` locks requests/session_bindings/runs;
    `debt_resolve` locks debts/debt_resolutions), so no wait edge can exist and
    none is fabricated.  The witness is real overlap: two live backends, both
    inside explicit READ COMMITTED transactions, with the holder's write still
    invisible to every other session.
    """
    holder_pid = holder.get_backend_pid()
    other_pid = other.get_backend_pid()
    live_check(holder_pid != other_pid, "overlap_distinct_backends")
    live_check(holder.info.transaction_status == 2, "overlap_holder_in_transaction")
    live_check(holder_visible_count() == 0, "overlap_holder_write_invisible")
    return {"kind": "overlap", "holder_pid": holder_pid, "other_pid": other_pid,
            "holder_tx_status": holder.info.transaction_status,
            "other_tx_status": other.info.transaction_status,
            "shared_lock": "none",
            "note": context_label}


# ---------------------------------------------------------------------------
# Atomicity sub-test (prepended once; not a lane)
# ---------------------------------------------------------------------------

def atomicity_rollback_subtest(ctx: LiveContext) -> dict[str, Any]:
    """Successor run + receipt + binding switch are one all-or-nothing unit."""
    facts = prepare(ctx, publish=6, with_tool=False, label="atomic")
    key = "a2m8c-atomic-" + uuid.uuid4().hex
    request = steer_request(request_key=key, session_id=facts.session_id,
                            instruction="continue", expected_run_id=facts.run_id,
                            expected_generation=facts.driving_generation)
    successor = expected_successor_run_id(ctx.principal(), key)
    connection = ctx.session_connection()
    before = checked_snapshot(ctx.observer)
    begin_rc(connection)
    response = call_steer(connection, request, commit=False)
    assert_steer_committed(response, facts)
    live_check(response["run_id"] == successor, "atomic_successor_identity")
    inside = read_in_tx(connection, "SELECT count(*) AS n FROM v29_cordis.runs "
                                    "WHERE run_id=%s::uuid", (successor,))
    live_check(int(inside[0]["n"]) == 1, "atomic_row_visible_inside_tx")
    inside_binding = read_in_tx(
        connection,
        "SELECT current_run_id::text AS current_run_id, binding_generation "
        "FROM v29_cordis.session_bindings WHERE session_id=%s::uuid",
        (facts.session_id,))
    live_check(inside_binding[0]["current_run_id"] == successor,
               "atomic_binding_switched_inside_tx")
    inside_receipt = read_in_tx(
        connection,
        "SELECT count(*) AS n FROM v29_cordis.requests "
        "WHERE principal=%s AND request_key=%s", (ctx.world.runtime_login, key))
    live_check(int(inside_receipt[0]["n"]) == 1, "atomic_receipt_visible_inside_tx")
    live_check(table_count(ctx.observer, "runs", "run_id=%s::uuid", (successor,)) == 0,
               "atomic_run_invisible_before_commit")
    live_check(binding_row(ctx.observer, facts.session_id)["current_run_id"] == facts.run_id,
               "atomic_binding_unswitched_before_commit")
    live_check(table_count(ctx.observer, "requests", "principal=%s AND request_key=%s",
                           (ctx.world.runtime_login, key)) == 0,
               "atomic_receipt_invisible_before_commit")
    connection.rollback()
    expect_no_change(before, checked_snapshot(ctx.observer), "atomic_rollback_zero_write")
    live_check(table_count(ctx.observer, "runs", "run_id=%s::uuid", (successor,)) == 0,
               "atomic_rollback_no_run")
    live_check(binding_row(ctx.observer, facts.session_id)["current_run_id"] == facts.run_id,
               "atomic_rollback_binding_unchanged")
    retry_before = checked_snapshot(ctx.observer)
    retried = call_steer(connection, request, commit=True)
    assert_steer_committed(retried, facts)
    live_check(retried["run_id"] == successor, "atomic_retry_same_deterministic_id")
    assert_successor_committed(ctx, facts, retried, request_key=key)
    delta = diff_counts(retry_before, checked_snapshot(ctx.observer))
    live_check(set(delta) == {"runs", "pins", "effects", "requests", "session_bindings"},
               "atomic_retry_delta_tables")
    drain_successor(ctx, successor)
    return {"successor": successor, "delta": sorted(delta)}


# ---------------------------------------------------------------------------
# Lane implementations
# ---------------------------------------------------------------------------

def _two_participants(ctx: LiveContext) -> tuple[Any, Any]:
    return ctx.session_connection(), ctx.session_connection()


def lane_dual_same_bytes(ctx: LiveContext) -> dict[str, Any]:
    """Same request key, same canonical bytes: winner commits, loser replays."""
    facts = prepare(ctx, publish=6, with_tool=False, label="dual-same-bytes")
    key = "a2m8c-dual-same-" + uuid.uuid4().hex
    request = steer_request(request_key=key, session_id=facts.session_id,
                            instruction="continue", expected_run_id=facts.run_id,
                            expected_generation=facts.driving_generation)
    a, b = _two_participants(ctx)
    runs_before = run_count(ctx.observer)
    s0 = checked_snapshot(ctx.observer)
    begin_rc(a)
    first = call_steer(a, request, commit=False)
    assert_steer_committed(first, facts)
    successor = first["run_id"]
    # A's uncommitted successor is invisible to every other session.
    live_check(table_count(ctx.observer, "runs", "run_id=%s::uuid", (successor,)) == 0,
               "winner_run_invisible_before_commit")
    live_check(binding_row(ctx.observer, facts.session_id)["current_run_id"] == facts.run_id,
               "winner_binding_unswitched_before_commit")
    waiter = WaiterThread(b, lambda: call_steer(b, request, commit=False)).start()
    edge = observe_wait_edge(ctx.observer, b.get_backend_pid(), a.get_backend_pid(),
                             expected_locktype="advisory")
    try:
        a.commit()
        s1 = checked_snapshot(ctx.observer)
        assert_successor_committed(ctx, facts, first, request_key=key)
        live_check(run_count(ctx.observer) == runs_before + 1, "exactly_one_successor_run")
        loser = waiter.join()
        live_check(loser == {**first, "disposition": "replay"}, "loser_exact_replay")
        live_check(loser["binding_generation"] == first["binding_generation"],
                   "loser_replay_original_generation")
        b.commit()
        s2 = checked_snapshot(ctx.observer)
        expect_no_change(s1, s2, "loser_zero_write")
        live_check(run_count(ctx.observer) == runs_before + 1, "loser_created_no_run")
        live_check(binding_row(ctx.observer, facts.session_id)["current_run_id"] == successor,
                   "binding_still_points_at_single_successor")
    except BaseException as primary:
        waiter.cleanup(primary=primary, holder=a)
        raise
    live_check(s0 != s1, "winner_wrote_something")
    drain_successor(ctx, successor)
    return {"edge": edge, "successor": successor, "loser": "replay",
            "s1_tables": sorted(diff_counts(s0, s1))}


def lane_dual_same_key_diff_bytes(ctx: LiveContext) -> dict[str, Any]:
    """Same request key, different canonical bytes: winner commits, loser conflicts."""
    facts = prepare(ctx, publish=6, with_tool=False, label="dual-diff-bytes")
    key = "a2m8c-dual-diff-" + uuid.uuid4().hex
    request_a = steer_request(request_key=key, session_id=facts.session_id,
                              instruction="continue first", expected_run_id=facts.run_id,
                              expected_generation=facts.driving_generation)
    request_b = steer_request(request_key=key, session_id=facts.session_id,
                              instruction="continue second", expected_run_id=facts.run_id,
                              expected_generation=facts.driving_generation)
    live_check(request_a != request_b, "same_key_distinct_bytes")
    a, b = _two_participants(ctx)
    runs_before = run_count(ctx.observer)
    s0 = checked_snapshot(ctx.observer)
    begin_rc(a)
    first = call_steer(a, request_a, commit=False)
    assert_steer_committed(first, facts)
    successor = first["run_id"]
    waiter = WaiterThread(b, lambda: call_steer(b, request_b, commit=False)).start()
    edge = observe_wait_edge(ctx.observer, b.get_backend_pid(), a.get_backend_pid(),
                             expected_locktype="advisory")
    try:
        a.commit()
        s1 = checked_snapshot(ctx.observer)
        assert_successor_committed(ctx, facts, first, request_key=key)
        loser = waiter.join()
        assert_refusal(loser, disposition="conflict", code="request_conflict",
                       retryable=False, facts=facts)
        b.commit()
        s2 = checked_snapshot(ctx.observer)
        expect_no_change(s1, s2, "loser_zero_write")
        live_check(run_count(ctx.observer) == runs_before + 1, "exactly_one_successor_run")
        live_check(table_count(ctx.observer, "requests", "principal=%s AND request_key=%s",
                               (ctx.world.runtime_login, key)) == 1,
                   "single_receipt_for_contested_key")
    except BaseException as primary:
        waiter.cleanup(primary=primary, holder=a)
        raise
    drain_successor(ctx, successor)
    return {"edge": edge, "successor": successor, "loser": "conflict/request_conflict",
            "s1_tables": sorted(diff_counts(s0, s1))}


def lane_dual_diff_keys(ctx: LiveContext) -> dict[str, Any]:
    """Different request keys: winner switches the binding, loser is stale."""
    facts = prepare(ctx, publish=6, with_tool=False, label="dual-diff-keys")
    key_a = "a2m8c-dual-key-a-" + uuid.uuid4().hex
    key_b = "a2m8c-dual-key-b-" + uuid.uuid4().hex
    request_a = steer_request(request_key=key_a, session_id=facts.session_id,
                              instruction="continue a", expected_run_id=facts.run_id,
                              expected_generation=facts.driving_generation)
    request_b = steer_request(request_key=key_b, session_id=facts.session_id,
                              instruction="continue b", expected_run_id=facts.run_id,
                              expected_generation=facts.driving_generation)
    a, b = _two_participants(ctx)
    runs_before = run_count(ctx.observer)
    s0 = checked_snapshot(ctx.observer)
    begin_rc(a)
    first = call_steer(a, request_a, commit=False)
    assert_steer_committed(first, facts)
    successor = first["run_id"]
    waiter = WaiterThread(b, lambda: call_steer(b, request_b, commit=False)).start()
    edge = observe_wait_edge(ctx.observer, b.get_backend_pid(), a.get_backend_pid(),
                             expected_locktype="advisory")
    try:
        a.commit()
        s1 = checked_snapshot(ctx.observer)
        assert_successor_committed(ctx, facts, first, request_key=key_a)
        loser = waiter.join()
        assert_refusal(loser, disposition="stale", code="stale_generation",
                       retryable=True, facts=facts)
        b.commit()
        s2 = checked_snapshot(ctx.observer)
        expect_no_change(s1, s2, "loser_zero_write")
        live_check(run_count(ctx.observer) == runs_before + 1, "exactly_one_successor_run")
        live_check(table_count(ctx.observer, "requests", "principal=%s AND request_key=%s",
                               (ctx.world.runtime_login, key_b)) == 0,
                   "loser_wrote_no_receipt")
    except BaseException as primary:
        waiter.cleanup(primary=primary, holder=a)
        raise
    drain_successor(ctx, successor)
    return {"edge": edge, "successor": successor, "loser": "stale/stale_generation",
            "s1_tables": sorted(diff_counts(s0, s1))}


def lane_steer_before_barrier(ctx: LiveContext) -> dict[str, Any]:
    """Steer holds the run row first and refuses; the barrier then publishes ready."""
    facts = prepare(ctx, publish=3, with_tool=False, label="steer-before-barrier")
    key = "a2m8c-sbb-" + uuid.uuid4().hex
    request = steer_request(request_key=key, session_id=facts.session_id,
                            instruction="continue", expected_run_id=facts.run_id,
                            expected_generation=facts.driving_generation)
    a, b = _two_participants(ctx)
    s0 = checked_snapshot(ctx.observer)
    # (1) no publish witness yet: terminal_digest is NULL -> teardown_pending.
    begin_rc(a)
    early = call_steer(a, request, commit=False)
    assert_refusal(early, disposition="stale", code="teardown_pending", retryable=True,
                   facts=facts)
    a.rollback()
    expect_no_change(s0, checked_snapshot(ctx.observer), "early_refusal_zero_write")
    # (2) publish only the missing stages 4 and 5; stages 1-3 are already committed.
    for stage in BARRIER_STAGES[3:5]:
        published = call_barrier_stage(ctx.world.runtime, facts.run_id, stage)
        live_check(published["ok"] is True and published["disposition"] == "committed",
                   "remaining_prefix_stage_committed")
        live_check(published["stage_seq"] == BARRIER_STAGES.index(stage) + 1,
                   "remaining_prefix_stage_seq")
        live_check(published["ready"] is False, "remaining_prefix_stage_not_ready")
        live_check(published["stage_input"]["blocking_debt_ids"] == [],
                   "remaining_prefix_stage_input_no_blocking")
    live_check(table_count(ctx.observer, "successor_readiness", "run_id=%s::uuid",
                           (facts.run_id,)) == 5, "five_stage_prefix_complete")
    live_check(run_row_for(ctx.observer, facts.run_id)["terminal_digest"] is not None,
               "digest_published_before_competition")
    runs_before = run_count(ctx.observer)
    # (3) steer refuses again (teardown_uncertain) while still holding the run row.
    s1 = checked_snapshot(ctx.observer)
    begin_rc(a)
    refused = call_steer(a, request, commit=False)
    assert_refusal(refused, disposition="stale", code="teardown_uncertain", retryable=True,
                   facts=facts)
    live_check(table_count(ctx.observer, "successor_readiness",
                           "run_id=%s::uuid AND stage='ready_for_successor'",
                           (facts.run_id,)) == 0, "no_ready_witness_before_barrier")
    waiter = WaiterThread(b, lambda: call_barrier_stage(b, facts.run_id, READY_STAGE,
                                                        commit=False)).start()
    edge = observe_wait_edge(ctx.observer, b.get_backend_pid(), a.get_backend_pid(),
                             expected_locktype="transactionid",
                             waiter_row_table="v29_cordis.runs")
    try:
        a.rollback()
        expect_no_change(s1, checked_snapshot(ctx.observer), "steer_refusal_zero_write")
        ready = waiter.join()
        live_check(ready["ok"] is True and ready["disposition"] == "committed",
                   "barrier_committed_after_steer_release")
        live_check(ready["stage"] == READY_STAGE and ready["stage_seq"] == 6,
                   "barrier_stage_six")
        live_check(ready["ready"] is True and ready["debt_ids"] == [],
                   "barrier_ready_without_debt")
        b.commit()
    except BaseException as primary:
        waiter.cleanup(primary=primary, holder=a)
        raise
    live_check(table_count(ctx.observer, "successor_readiness",
                           "run_id=%s::uuid AND stage='ready_for_successor'",
                           (facts.run_id,)) == 1, "ready_witness_published")
    # (4) explicit retry now succeeds and creates exactly one successor.
    retry_before = checked_snapshot(ctx.observer)
    final = call_steer(a, request, commit=True)
    assert_steer_committed(final, facts)
    successor = assert_successor_committed(ctx, facts, final, request_key=key)
    live_check(run_count(ctx.observer) == runs_before + 1, "exactly_one_successor_run")
    delta = diff_counts(retry_before, checked_snapshot(ctx.observer))
    live_check(set(delta) == {"runs", "pins", "effects", "requests", "session_bindings"},
               "success_delta_tables")
    drain_successor(ctx, successor)
    return {"edge": edge, "successor": successor, "loser": "steer refusal (zero write)",
            "refusals": ["stale/teardown_pending", "stale/teardown_uncertain"],
            "delta": sorted(delta)}


def lane_barrier_before_steer(ctx: LiveContext) -> dict[str, Any]:
    """The barrier holds the run row and publishes; the waiting steer then commits."""
    facts = prepare(ctx, publish=5, with_tool=False, label="barrier-before-steer")
    key = "a2m8c-bbs-" + uuid.uuid4().hex
    request = steer_request(request_key=key, session_id=facts.session_id,
                            instruction="continue", expected_run_id=facts.run_id,
                            expected_generation=facts.driving_generation)
    a, b = _two_participants(ctx)
    pre = ctx.session_connection()
    begin_rc(pre)
    pre_refusal = call_steer(pre, request, commit=False)
    assert_refusal(pre_refusal, disposition="stale", code="teardown_uncertain",
                   retryable=True, facts=facts)
    pre.rollback()
    s0 = checked_snapshot(ctx.observer)
    runs_before = run_count(ctx.observer)
    begin_rc(a)
    ready = call_barrier_stage(a, facts.run_id, READY_STAGE, commit=False)
    live_check(ready["ok"] is True and ready["disposition"] == "committed",
               "barrier_committed_holding_run")
    live_check(ready["ready"] is True and ready["debt_ids"] == [], "barrier_ready_no_debt")
    live_check(table_count(ctx.observer, "successor_readiness",
                           "run_id=%s::uuid AND stage='ready_for_successor'",
                           (facts.run_id,)) == 0, "ready_invisible_before_commit")
    waiter = WaiterThread(b, lambda: call_steer(b, request, commit=False)).start()
    edge = observe_wait_edge(ctx.observer, b.get_backend_pid(), a.get_backend_pid(),
                             expected_locktype="transactionid",
                             waiter_row_table="v29_cordis.runs")
    live_check(run_row_for(ctx.observer, facts.run_id)["terminal_digest"] is not None,
               "digest_present_while_barrier_holds_run")
    try:
        a.commit()
        live_check(table_count(ctx.observer, "successor_readiness",
                               "run_id=%s::uuid AND stage='ready_for_successor'",
                               (facts.run_id,)) == 1, "ready_visible_after_commit")
        winner = waiter.join()
        assert_steer_committed(winner, facts)
        # The steer's writes are only observable after B commits its transaction.
        live_check(table_count(ctx.observer, "runs", "run_id=%s::uuid",
                               (winner["run_id"],)) == 0,
                   "steer_successor_invisible_before_commit")
        b.commit()
        s1 = checked_snapshot(ctx.observer)
        successor = assert_successor_committed(ctx, facts, winner, request_key=key)
        live_check(run_count(ctx.observer) == runs_before + 1, "exactly_one_successor_run")
        expect_no_change(s1, checked_snapshot(ctx.observer), "winner_commit_zero_extra_write")
        delta = diff_counts(s0, s1)
        live_check(set(delta) == {"runs", "pins", "effects", "requests",
                                  "session_bindings", "successor_readiness"},
                   "barrier_plus_steer_delta_tables")
        live_check(delta["successor_readiness"]["inserted"] == 1,
                   "single_ready_witness_in_delta")
    except BaseException as primary:
        waiter.cleanup(primary=primary, holder=a)
        raise
    drain_successor(ctx, successor)
    return {"edge": edge, "successor": successor, "loser": "steer refusal (zero write)",
            "refusal": "stale/teardown_uncertain", "delta": sorted(delta)}


def _open_execution_debt(ctx: LiveContext, facts: Facts, label: str) -> str:
    """Real operator dispute writer over the run's succeeded tool effect."""
    if facts.tool_effect_id is None or facts.tool_outcome_digest is None:
        raise GateReject("dispute_requires_tool_effect")
    operator = ctx.operator_connection()
    reconnect(operator)
    evidence_ref = f"a2m8c-{label}-evidence-" + uuid.uuid4().hex[:8]
    response = call_dispute(operator, facts.run_id, facts.tool_effect_id,
                            facts.tool_outcome_digest, evidence_ref)
    live_check(response["ok"] is True and response["disposition"] == "committed",
               "dispute_committed")
    debt_id = response["debt_id"]
    live_check(debt_id == expected_dispute_debt_id(facts.tool_effect_id),
               "dispute_debt_identity")
    debt = bootstrap_one(
        ctx.observer,
        "SELECT kind, state, reason_code, run_id::text AS run_id FROM v29_cordis.debts "
        "WHERE debt_id=%s::uuid", (debt_id,),
    )
    live_check(debt["kind"] == "execution" and debt["state"] == "open"
               and debt["reason_code"] == "execution_dispute_v1"
               and debt["run_id"] == facts.run_id, "dispute_debt_shape")
    live_check(table_count(ctx.observer, "successor_readiness",
                           "run_id=%s::uuid AND stage='ready_for_successor'",
                           (facts.run_id,)) == 0, "debt_blocks_ready_witness")
    return debt_id


def expected_dispute_debt_id(effect_id: str) -> str:
    return str(uuid.UUID(hex=hashlib.md5(
        f"v29.debt.execution_dispute.v1/{effect_id}".encode("utf-8")).hexdigest()))


def lane_steer_before_resolve(ctx: LiveContext) -> dict[str, Any]:
    """Steer overlaps an uncommitted resolve and refuses; the chain then completes."""
    facts = prepare(ctx, publish=5, with_tool=True, label="steer-before-resolve")
    debt_id = _open_execution_debt(ctx, facts, "sbr")
    key = "a2m8c-sbr-" + uuid.uuid4().hex
    request = steer_request(request_key=key, session_id=facts.session_id,
                            instruction="continue", expected_run_id=facts.run_id,
                            expected_generation=facts.driving_generation)
    resolver = ctx.operator_connection()
    steerer = ctx.session_connection()
    ref = "a2m8c-sbr-ref-" + uuid.uuid4().hex[:12]
    evidence = "a2m8c-sbr-evidence-" + uuid.uuid4().hex[:8]
    resolve_request = debt_resolve_request(
        request_key=f"a2m8c-sbr-resolve-{uuid.uuid4().hex}", debt_id=debt_id,
        resolution_ref=ref, evidence_ref=evidence,
    )
    s0 = checked_snapshot(ctx.observer)
    runs_before = run_count(ctx.observer)
    # Resolve first, but keep it uncommitted so the two participants overlap.
    reconnect(resolver)
    begin_rc(resolver)
    resolved = call_debt_resolve(resolver, resolve_request, commit=False)
    live_check(resolved["ok"] is True and resolved["disposition"] == "committed",
               "resolve_committed_inside_tx")
    resolution_id = resolved["result"]["resolution_id"]
    begin_rc(steerer)
    overlap = overlap_witness(
        "steer overlaps an uncommitted resolve", resolver, steerer,
        holder_visible_count=lambda: table_count(
            ctx.observer, "debt_resolutions", "debt_id=%s::uuid", (debt_id,)),
    )
    refusal = call_steer(steerer, request, commit=False)
    assert_refusal(refusal, disposition="stale", code="teardown_uncertain",
                   retryable=True, facts=facts)
    steerer.rollback()
    expect_no_change(s0, checked_snapshot(ctx.observer), "steer_refusal_zero_write")
    live_check(table_count(ctx.observer, "successor_readiness",
                           "run_id=%s::uuid AND stage='ready_for_successor'",
                           (facts.run_id,)) == 0, "refusal_published_no_ready")
    resolver.commit()
    live_check(table_count(ctx.observer, "debt_resolutions", "debt_id=%s::uuid",
                           (debt_id,)) == 1, "resolution_visible_after_commit")
    live_check(table_count(ctx.observer, "debts", "debt_id=%s::uuid AND state='resolved'",
                           (debt_id,)) == 1, "debt_resolved_state")
    ready = call_barrier_stage(ctx.world.runtime, facts.run_id, READY_STAGE)
    live_check(ready["ok"] is True and ready["ready"] is True, "ready_after_debt_resolved")
    live_check(ready["debt_ids"] == [debt_id], "ready_freezes_resolved_debt_id")
    live_check(ready["stage_input"]["blocking_debt_ids"] == [],
               "ready_sees_no_blocking_debt")
    retry_before = checked_snapshot(ctx.observer)
    final = call_steer(steerer, request, commit=True)
    assert_steer_committed(final, facts)
    successor = assert_successor_committed(ctx, facts, final, request_key=key)
    live_check(run_count(ctx.observer) == runs_before + 1, "exactly_one_successor_run")
    delta = diff_counts(retry_before, checked_snapshot(ctx.observer))
    live_check(set(delta) == {"runs", "pins", "effects", "requests", "session_bindings"},
               "success_delta_tables")
    live_check(resolution_id == bootstrap_one(
        ctx.observer, "SELECT resolution_id::text AS resolution_id "
                      "FROM v29_cordis.debt_resolutions WHERE debt_id=%s::uuid",
        (debt_id,))["resolution_id"], "single_resolution_identity")
    drain_successor(ctx, successor)
    return {"edge": overlap, "successor": successor, "loser": "steer refusal (zero write)",
            "refusal": "stale/teardown_uncertain", "debt_id": debt_id,
            "resolution_id": resolution_id, "delta": sorted(delta)}


def lane_resolve_before_steer(ctx: LiveContext) -> dict[str, Any]:
    """A committed resolve still does not satisfy the ready precondition."""
    facts = prepare(ctx, publish=5, with_tool=True, label="resolve-before-steer")
    debt_id = _open_execution_debt(ctx, facts, "rbs")
    key = "a2m8c-rbs-" + uuid.uuid4().hex
    request = steer_request(request_key=key, session_id=facts.session_id,
                            instruction="continue", expected_run_id=facts.run_id,
                            expected_generation=facts.driving_generation)
    resolver = ctx.operator_connection()
    steerer = ctx.session_connection()
    ref = "a2m8c-rbs-ref-" + uuid.uuid4().hex[:12]
    evidence = "a2m8c-rbs-evidence-" + uuid.uuid4().hex[:8]
    resolve_request = debt_resolve_request(
        request_key=f"a2m8c-rbs-resolve-{uuid.uuid4().hex}", debt_id=debt_id,
        resolution_ref=ref, evidence_ref=evidence,
    )
    reconnect(resolver)
    begin_rc(resolver)
    resolved = call_debt_resolve(resolver, resolve_request, commit=False)
    live_check(resolved["ok"] is True and resolved["disposition"] == "committed",
               "resolve_committed_inside_tx")
    resolution_id = resolved["result"]["resolution_id"]
    begin_rc(steerer)
    overlap = overlap_witness(
        "steer overlaps the same resolve before it commits", resolver, steerer,
        holder_visible_count=lambda: table_count(
            ctx.observer, "debt_resolutions", "debt_id=%s::uuid", (debt_id,)),
    )
    steerer.rollback()
    resolver.commit()
    live_check(table_count(ctx.observer, "debts", "debt_id=%s::uuid AND state='resolved'",
                           (debt_id,)) == 1, "debt_resolved_before_steer")
    # Baseline includes the committed resolve; only the steer may add nothing.
    s0 = checked_snapshot(ctx.observer)
    runs_before = run_count(ctx.observer)
    # The resolve is committed and visible, yet ready is still absent.
    begin_rc(steerer)
    refusal = call_steer(steerer, request, commit=False)
    assert_refusal(refusal, disposition="stale", code="teardown_uncertain",
                   retryable=True, facts=facts)
    steerer.rollback()
    expect_no_change(s0, checked_snapshot(ctx.observer), "steer_refusal_zero_write")
    live_check(run_count(ctx.observer) == runs_before, "refusal_created_no_run")
    live_check(table_count(ctx.observer, "successor_readiness",
                           "run_id=%s::uuid AND stage='ready_for_successor'",
                           (facts.run_id,)) == 0, "resolve_alone_does_not_publish_ready")
    ready = call_barrier_stage(ctx.world.runtime, facts.run_id, READY_STAGE)
    live_check(ready["ok"] is True and ready["ready"] is True, "ready_after_barrier")
    live_check(ready["debt_ids"] == [debt_id], "ready_freezes_resolved_debt_id")
    retry_before = checked_snapshot(ctx.observer)
    final = call_steer(steerer, request, commit=True)
    assert_steer_committed(final, facts)
    successor = assert_successor_committed(ctx, facts, final, request_key=key)
    live_check(run_count(ctx.observer) == runs_before + 1, "exactly_one_successor_run")
    delta = diff_counts(retry_before, checked_snapshot(ctx.observer))
    live_check(set(delta) == {"runs", "pins", "effects", "requests", "session_bindings"},
               "success_delta_tables")
    live_check(resolution_id == bootstrap_one(
        ctx.observer, "SELECT resolution_id::text AS resolution_id "
                      "FROM v29_cordis.debt_resolutions WHERE debt_id=%s::uuid",
        (debt_id,))["resolution_id"], "single_resolution_identity")
    drain_successor(ctx, successor)
    return {"edge": overlap, "successor": successor, "loser": "steer refusal (zero write)",
            "refusal": "stale/teardown_uncertain", "debt_id": debt_id,
            "resolution_id": resolution_id, "delta": sorted(delta)}


LANE_RUNNERS: dict[str, Callable[[LiveContext], dict[str, Any]]] = {
    "dual_steer.same_key_same_bytes": lane_dual_same_bytes,
    "dual_steer.same_key_different_bytes": lane_dual_same_key_diff_bytes,
    "dual_steer.different_keys": lane_dual_diff_keys,
    "steer_order.steer_before_barrier": lane_steer_before_barrier,
    "steer_order.barrier_before_steer": lane_barrier_before_steer,
    "steer_order.steer_before_resolve": lane_steer_before_resolve,
    "steer_order.resolve_before_steer": lane_resolve_before_steer,
}


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

_ACTIVE_REGISTRY: ScratchRegistry | None = None


def _live() -> int:
    global _ACTIVE_REGISTRY, CURRENT_PHASE, CURRENT_LANE
    registry = ScratchRegistry()
    _ACTIVE_REGISTRY = registry
    exit_code = 0
    failure_code: str | None = None
    failure_lane: str | None = None
    try:
        cluster = registry.create(CLUSTER_LABEL)
        bag = ConnectionBag()
        try:
            CURRENT_PHASE = "cluster_init"
            bootstrap = connect_bootstrap(cluster, bag)
            migrations._check_server_version(bootstrap)
            g4r = migrations._load_step_registry(profile="g4r")
            applied = migrations._apply_registered_steps(bootstrap, g4r)
            live_check(tuple(applied) == migrations.G4R_REQUIRED_VERSIONS, "g4r_fresh_applied")
            live_check(migrations._apply_registered_steps(bootstrap, g4r) == [],
                       "g4r_reapply_noop")
            CURRENT_PHASE = "world_install"
            world = install_world(cluster, bootstrap, bag, "a2m8c")
            api = SessionAPI(SqlSessionPort(world.runtime), incarnation_id="a2m8c-inc")
            driver = SqlDriver(world.runtime, world.bootstrap)
            observer = open_readonly_observer(cluster, bag)
            live_check(table_count(observer, "runs", "true", ()) == 0, "cluster_starts_empty")
            ctx = LiveContext(cluster=cluster, bag=bag, world=world, api=api,
                              driver=driver, observer=observer)
            CURRENT_PHASE = "atomicity_subtest"
            CURRENT_LANE = "atomicity_subtest"
            LANE_EVIDENCE["atomicity_subtest"] = atomicity_rollback_subtest(ctx)
            print(
                f"[evidence] atomicity_subtest checks={LANE_CHECKS.get('atomicity_subtest', 0)}"
                f" successor={LANE_EVIDENCE['atomicity_subtest']['successor']}"
                f" delta={','.join(LANE_EVIDENCE['atomicity_subtest']['delta'])}",
                flush=True,
            )
            for lane_id in M8C_LANES:
                CURRENT_LANE = lane_id
                CURRENT_PHASE = "lane"
                evidence = LANE_RUNNERS[lane_id](ctx)
                LANE_EVIDENCE[lane_id] = evidence
                print(
                    f"[evidence] {lane_id} checks={LANE_CHECKS.get(lane_id, 0)}"
                    f" edge={LANE_EDGE[lane_id]}"
                    f" successor={evidence.get('successor', 'none')}"
                    f" loser={evidence.get('loser', 'none')}",
                    flush=True,
                )
                lane_marker(lane_id)
            CURRENT_LANE = None
            CURRENT_PHASE = "cleanup"
        finally:
            bag.close_all()
    except IncompleteRun as exc:
        failure_code = exc.code
    except GateReject as exc:
        failure_code = exc.code
        failure_lane = exc.lane or CURRENT_LANE
    except migrations.PostgreSQLUnavailable:
        failure_code = "postgresql_unavailable"
        failure_lane = CURRENT_LANE
    except AssertionError as exc:
        failure_code = "live_check_failed"
        failure_lane = CURRENT_LANE
    except OSError:
        failure_code = "scratch_io_failed"
        failure_lane = CURRENT_LANE
    except Exception as exc:
        failure_code = "unexpected_" + type(exc).__name__
        failure_lane = CURRENT_LANE
    finally:
        registry.destroy_all()
    cleanup_ok = registry.all_ok()
    cleanup_reported = registry.proofs_ok()
    if not cleanup_ok:
        failure_code = failure_code or "cleanup_incomplete"
        exit_code = 1
    missing = [lane for lane in M8C_LANES if lane not in PASSED_LANES]
    complete = not missing and failure_code is None and cleanup_ok
    if failure_code is not None or not complete:
        if failure_code is None and missing:
            failure_code = "lanes_incomplete"
        print("; ".join([
            f"[incomplete] {GATE_LABEL}",
            "live=yes",
            f"passed={len(PASSED_LANES)}/7",
            f"first_failure={failure_code}",
            f"first_failure_lane={failure_lane or 'none'}",
            f"first_failure_check={LAST_FAILED_CHECK}",
            f"missing={','.join(missing) if missing else 'none'}",
            f"cleanup={'pass' if cleanup_reported else 'fail'}",
            f"clusters_created={registry.created}",
            f"clusters_destroyed={registry.destroyed}",
        ]), flush=True)
        return 1
    print(
        f"[evidence] total checks={LIVE_CHECKS} static_cases={STATIC_CASES} lanes=7"
        f" clusters_created={registry.created} clusters_destroyed={registry.destroyed}"
        f" cleanup={'pass' if cleanup_ok else 'fail'}",
        flush=True,
    )
    print(FINAL_LIVE_MARKER, flush=True)
    return exit_code


def main(argv: list[str] | None = None) -> int:
    global CURRENT_PHASE
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--lanes", action="store_true",
                        help="print the static seven-lane contract and exit")
    args = parser.parse_args(argv)
    CURRENT_PHASE = "static"
    try:
        _static_contract()
    except GateReject as exc:
        print(f"[incomplete] {GATE_LABEL}; live=no; failure={exc.code}", flush=True)
        return 1
    if args.lanes:
        for lane in M8C_LANES:
            print(f"{lane}\t{'+'.join(LANE_PROOFS[lane])}\t{LANE_EDGE[lane]}", flush=True)
        return 0
    if args.live:
        return _live()
    print(STATIC_MARKER, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
