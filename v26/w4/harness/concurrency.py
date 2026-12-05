"""Threaded multi-connection lock/concurrency harness for the v26 W4 spike.

Lane B owns this module (plan §4 of
``docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md``; protocol
in §7, inverse-concurrency rows of §8; frozen signatures in
``v26/w4/INTERFACE-FROZEN.md``).  It merges the prior threaded
actor/barrier/sampler scaffolding with the schedule drivers and the evidence
rules below.  It separates three concerns:

1. **Execution** - every actor (A/B/C holder-waiters, P fixture probe) owns one
   physical libpq connection driven by one worker thread fed by an explicit
   command queue.  The harness controls explicit ``BEGIN``/``COMMIT``/
   ``ROLLBACK``; no business write is hidden inside a schedule.  A statement
   is handed to the server with ``PQsendQuery`` and the worker publishes a
   ``dispatched`` marker once the bytes are flushed, so "waiter dispatched" is
   a barrier rather than a thread-start guess.  The worker polls its own
   connection (never blocked inside ``PQexec``), so cancellation is performed
   by the owning thread and no ``PGconn`` is ever touched from another thread.
2. **Observation** - an independent observer connection samples one statement
   per sample (one READ COMMITTED snapshot): ``pg_blocking_pids(waiter)`` (full
   array), ``pg_stat_activity`` state/wait_event_type/wait_event/backend_xid/
   backend_xmin/query digest, the complete ``pg_locks`` rows of waiter and
   blocker (locktype, relation oid, page, tuple, mode, granted, fastpath,
   virtualxid, transactionid, advisory classid/objid, waitstart), and the
   bracketed ``ctid``/``xmin``/``xmax`` of every logical row the schedule
   watches.  Sampling is paced only by bounded ``time.monotonic()`` deadlines.
3. **Attribution** - samples are machine-readable evidence, never a verdict.
   ``visible_tuple_lock`` is emitted only when an ungranted waiter ``pg_locks``
   tuple row carries relation/page/tuple coordinates equal to the watched row's
   bracketed ``ctid``.  ``controlled_single_row_xact_wait`` is emitted only
   when no tuple coordinates are visible, the waiter shows a transactionid/Lock
   wait, the holder's bracketed ``ctid``/``xmax`` proves it locked the target
   row, the schedule declares a single conflicting key, and the edge is bound
   by an independent fixture probe/controlled schedule.  Anything else is a
   structured ``missing``; this module never turns a missing attribution into
   a pass and never fabricates an edge or an outcome.

Timing windows come only from the entrypoints' server-side ``pg_sleep``
(``prewrite_delay_ms`` / ``postfailure_precommit_delay_ms``) and from explicit
barriers (holder-armed = holder call returned with an open transaction;
waiter-dispatched; released).  ``invalid_timing`` is produced only when the
holder never formed the target lock; a formed lock without an attributable edge
is ``missing``/``fail`` and is not retried away.

Public API (machine-readable: ``python -m v26.w4.harness.concurrency --api``)
---------------------------------------------------------------------------
- ``HarnessEndpoint(socket_dir, port, dbname)``; ``TimingPolicy``;
  ``OutcomePolicy``.
- ``W4ConcurrencyHarness(libpq, endpoint, case_id, iteration, observer_user)``
  context manager: ``make_actor(name, role, schedule)``, ``observer(role)``,
  ``superuser()`` (bootstrap observer for brackets/projections),
  ``connections()`` (for the evidence writer), ``close()``.
- ``ActorDriver``: ``begin(label, isolation)``, ``execute(label, sql)``,
  ``call(label, invocation)``, ``release(label, "commit"|"rollback")``,
  ``wait_result(label, deadline)``, ``wait_dispatched(label, deadline)``,
  ``cancel()``, ``close()``, ``report()``, ``backend_pid``.
- ``invocation(function, *args)`` / ``entrypoint_call(function, **kwargs)`` build
  whitelisted ``w4ep_*`` / ``w4probe_lock_row`` / authorised ``w4fx_*`` fixture
  statements.
- ``TargetSpec(kind, ...)``: logical row for coordinate evidence;
  ``WatchSpec``: a set of watched rows (authority/fiber/episode/inverse/target).
- ``WaitEdgeSampler(observer)``: ``snapshot(...)``, ``sample_until_edges(...)``,
  ``wait_for_wait_event(...)``, ``target_coordinates(...)``, ``projection(...)``.
- ``analyze_wait_edges(window, ...)``: attribution.
- Schedules (registry ``SCHEDULES``): ``run_authority_reread``,
  ``run_invalid_root``, ``run_unloading_transition_matrix``,
  ``run_inverse_consumers``, ``run_inverse_error_lock_retention``,
  ``run_consumer_episode_share``, ``run_canonical_key_order``,
  ``run_lower_tier_lock_probes``, ``run_append_vs_seal``, ``run_intent_vs_seal``,
  ``run_valid_concurrent_roots``; ``run_schedule(name, ...)``;
  ``run_series(name, ...)``, ``required_lock_tier_coverage(results)``.
- Helpers: ``normalize_json`` (bigints -> decimal strings), ``sql_literal``,
  ``structured_missing``, ``MonotonicDeadline``.

Lane C remains responsible for comparing committed deltas against the frozen
outcome write sets and assigning matrix states pass/fail/not-applicable/missing.
Observation dictionaries use schema ``w4-concurrency-observation-v1``.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import queue
import re
import threading
import time
from typing import Any, Callable, Mapping, Sequence

from .pq_ctypes import (
    CONNECTION_OK,
    LibpqConnection,
    PQTRANS_IDLE,
    PQTRANS_INERROR,
    PQTRANS_INTRANS,
    QueryResult,
    query_result_fields,
    query_result_fields_with_rows,
)

API_VERSION = "w4-concurrency-v1"
CONCURRENCY_SCHEMA_VERSION = "w4-concurrency-observation-v1"
SCHEDULE_RESULT_SCHEMA_VERSION = "w4-lock-schedule-v1"
SERIES_SCHEMA_VERSION = "w4-lock-schedule-series-v1"
AUTHORIZATION_BOUNDARY = "spike_only_not_production"

AUTHORITY_SCOPE = "w4-spike-cordis"
ROLE_CATALOG_OWNER = "w4_catalog_owner"
ROLE_OWNER = "w4_owner"
ROLE_FIXTURE = "w4_fixture"
ROLE_CALLER = "w4_caller"
ROLE_OBSERVER = "w4_observer"
ROLE_AUDITOR = "w4_auditor"
RUNTIME_ROLES = frozenset({ROLE_OWNER, ROLE_FIXTURE, ROLE_CALLER, ROLE_OBSERVER, ROLE_AUDITOR})

RUNTIME_ENTRYPOINTS = frozenset(
    {
        "w4ep_register_fiber",
        "w4ep_begin_episode",
        "w4ep_change_target",
        "w4ep_transition_unloading",
        "w4ep_invoke_inverse_write",
        "w4ep_process_intent_planned",
        "w4ep_compensation_intent_planned",
        "w4ep_consume_inverse",
    }
)
FIXTURE_ENTRYPOINTS = frozenset({"w4probe_lock_row", "w4fx_write_acquire_intent", "w4fx_write_compensation_intent"})
ENTRYPOINT_NAMES = RUNTIME_ENTRYPOINTS | FIXTURE_ENTRYPOINTS

# Exact positional argument order frozen by INTERFACE-FROZEN.md §3/§6 and the
# coordinator manifest.  ``entrypoint_call`` validates keyword arguments against
# this table so a renamed/missing argument fails closed before touching SQL.
ENTRYPOINT_ARGS: dict[str, tuple[str, ...]] = {
    "w4ep_register_fiber": ("p_fiber_id", "p_parent_fiber_id", "p_target_digest", "p_target_version", "p_prewrite_delay_ms"),
    "w4ep_begin_episode": ("p_fiber_id", "p_episode_id", "p_prewrite_delay_ms"),
    "w4ep_change_target": ("p_fiber_id", "p_expected_target_version", "p_new_target_digest", "p_prewrite_delay_ms"),
    "w4ep_transition_unloading": ("p_fiber_id", "p_episode_id", "p_prewrite_delay_ms"),
    "w4ep_invoke_inverse_write": ("p_effects", "p_prewrite_delay_ms"),
    "w4ep_process_intent_planned": (
        "p_execution_id",
        "p_attempt",
        "p_fiber_id",
        "p_episode_id",
        "p_idempotency_key",
        "p_input_hash",
        "p_fencing_token",
    ),
    "w4ep_compensation_intent_planned": (
        "p_execution_id",
        "p_attempt",
        "p_fiber_id",
        "p_episode_id",
        "p_inverse_seq",
        "p_idempotency_key",
        "p_input_hash",
        "p_fencing_token",
        "p_descriptor_digest",
    ),
    "w4ep_consume_inverse": (
        "p_fiber_id",
        "p_episode_id",
        "p_inverse_seq",
        "p_input_hash",
        "p_descriptor_digest",
        "p_force_local_error",
        "p_prewrite_delay_ms",
        "p_postfailure_precommit_delay_ms",
    ),
    "w4probe_lock_row": ("p_row_kind", "p_fiber_id", "p_episode_id", "p_seq", "p_target_key", "p_lock_mode"),
    "w4fx_write_acquire_intent": (
        "p_execution_id",
        "p_attempt",
        "p_fiber_id",
        "p_episode_id",
        "p_idempotency_key",
        "p_input_hash",
        "p_fencing_token",
        "p_settlement_status",
        "p_evidence",
    ),
    "w4fx_write_compensation_intent": (
        "p_execution_id",
        "p_attempt",
        "p_fiber_id",
        "p_episode_id",
        "p_inverse_seq",
        "p_idempotency_key",
        "p_input_hash",
        "p_fencing_token",
        "p_compensation_status",
        "p_evidence",
    ),
}

# Root-entry advisory xact marker as implemented by Lane A's backend-scoped
# runtime SQL (pg_locks self-check with objsubid=2, then
# ``pg_try_advisory_xact_lock(1463025665, pg_backend_pid())``).  A caller that
# pre-holds its own backend-scoped marker uses the blocking acquisition form
# below; the entrypoint must reject that caller as a second logical root.
ROOT_MARKER_LOCK_CALL = "pg_advisory_xact_lock(1463025665, pg_backend_pid())"

RELEASE_MODES = frozenset({"commit", "rollback"})
ISOLATION_SQL = {
    "read committed": "READ COMMITTED",
    "repeatable read": "REPEATABLE READ",
    "serializable": "SERIALIZABLE",
}
ATTEMPT_KINDS = frozenset({"valid", "invalid_timing", "repair_rerun"})

# Observed outcome vocabulary (plan §5/§8 + Lane A SQL as of 2026-12-05).  The
# raw outcome string is always recorded; this policy only classifies it.
SUCCESS_OUTCOMES = frozenset(
    {
        "lifecycle_control_success",
        "forward_success",
        "acquisition_planned_success",
        "compensation_planned_success",
        "CONSUMED",
        "EXACT_RETRY_ADOPTED",
    }
)
INVALID_ROOT_OUTCOMES = frozenset({"INVALID_ROOT"})
ZERO_DELTA_OUTCOMES = frozenset(
    {
        "INVALID_ROOT",
        "INVALID_INPUT",
        "INVALID_STATE_TRANSITION",
        "IDENTITY_CONFLICT",
        "OUT_OF_ORDER_REJECT",
        "CORRUPT_STOP",
        "BLOCKED_INVERSE_FAILED",
        "BLOCKED_COMPENSATION_DEBT",
        "DEFER_UNTIL_SEALED",
        "EMPTY_LEDGER_CLOSE_ELIGIBLE",
        "LEDGER_EXHAUSTED_CLOSE_ELIGIBLE",
        "COMP_INTENT_REJECT",
        "POST_SEAL_REJECT",
    }
)
PRIVILEGE_SQLSTATE = "42501"
LOCK_NOT_AVAILABLE_SQLSTATE = "55P03"
DEADLOCK_SQLSTATE = "40P01"
SERIALIZATION_SQLSTATES = frozenset({"40001", "40P02"})

# Lock tiers named by the coordinator manifest ``required_lock_tiers`` and the
# probe row kind / TargetSpec kind that can hold each tier for a lower-tier probe.
LOCK_TIER_PROBE_KIND: dict[str, str] = {
    "authority": "authority",
    "fiber": "fiber",
    "episode": "episode",
    "episode_share": "episode",
    "inverse_row": "inverse",
    "target_key_ascending": "target",
}


class HarnessError(RuntimeError):
    """Local harness misuse or infrastructure failure (not a contract verdict)."""


class HarnessTimeout(HarnessError):
    """A monotonic wait deadline expired."""


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def projection_digest(value: Any) -> str:
    """Stable digest of a normalized projection (before/after comparisons)."""
    return sha256_text(canonical_json(value))


def normalize_json(value: Any) -> Any:
    """Evidence projection: every JSON integer becomes a decimal string
    (plan §10: all bigint/sequence values are decimal strings); booleans,
    strings, null and object structure are preserved."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, Mapping):
        return {str(key): normalize_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [normalize_json(item) for item in value]
    return str(value)


def structured_missing(reason: str, **details: Any) -> dict[str, Any]:
    """Machine-readable missing shape used throughout this module."""
    return {"status": "missing", "reason": reason, **details}


def structured_error(reason: str, **details: Any) -> dict[str, Any]:
    return {"status": "error", "reason": reason, **details}


def is_success_outcome(outcome: Any, policy: "OutcomePolicy | None" = None) -> bool:
    if not isinstance(outcome, str):
        return False
    names = policy.success_outcomes if policy is not None else SUCCESS_OUTCOMES
    return outcome in names


class MonotonicDeadline:
    """Bounded monotonic deadline; no wall-clock synchronization is implied."""

    def __init__(self, timeout_seconds: float) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.timeout_seconds = float(timeout_seconds)
        self.started = time.monotonic()
        self.expires = self.started + self.timeout_seconds

    @staticmethod
    def at(expires: float) -> "MonotonicDeadline":
        deadline = MonotonicDeadline.__new__(MonotonicDeadline)
        deadline.timeout_seconds = max(0.0, expires - time.monotonic())
        deadline.started = time.monotonic()
        deadline.expires = expires
        return deadline

    def remaining(self) -> float:
        return max(0.0, self.expires - time.monotonic())

    def expired(self) -> bool:
        return self.remaining() <= 0.0

    def child(self, timeout_seconds: float) -> "MonotonicDeadline":
        """Return a deadline no later than this deadline."""
        child = MonotonicDeadline(timeout_seconds)
        child.expires = min(child.expires, self.expires)
        return child

    def sleep_interval(self, requested_seconds: float) -> None:
        remaining = self.remaining()
        if remaining > 0:
            time.sleep(min(requested_seconds, remaining))


def validate_release(release: str) -> str:
    normalized = release.lower()
    if normalized not in RELEASE_MODES:
        raise ValueError(f"release must be one of {sorted(RELEASE_MODES)}, got {release!r}")
    return normalized


def application_name(case_id: str, schedule: str, actor: str, iteration: int) -> str:
    """Stable application_name (<= 63 bytes) carrying case/schedule/actor/iteration."""
    raw = f"w4.{case_id}.{schedule}.{actor}.i{iteration}"
    if len(raw) <= 63:
        return raw
    digest = sha256_text(raw)[:12]
    return f"{raw[:49]}.{digest}"


def sql_literal(value: Any) -> str:
    """Render a controlled SQL literal for frozen entrypoint arguments.

    ``dict``/``list`` become JSONB literals; other types are restricted so
    accidental expression interpolation cannot occur.
    """
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, (dict, list)):
        return sql_literal(json.dumps(value, ensure_ascii=False, separators=(",", ":"))) + "::jsonb"
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    raise TypeError(f"unsupported SQL literal type: {type(value).__name__}")


@dataclass(frozen=True)
class TimingPolicy:
    """Bounded monotonic waits and server-side windows (plan §7.2)."""

    edge_timeout_s: float = 10.0
    result_timeout_s: float = 30.0
    step_timeout_s: float = 30.0
    dispatched_timeout_s: float = 5.0
    sample_interval_ms: int = 20
    post_edge_samples: int = 2
    holder_prewrite_delay_ms: int = 300
    postfailure_precommit_delay_ms: int = 300
    setup_timeout_s: float = 30.0
    barrier_timeout_s: float = 5.0


@dataclass(frozen=True)
class OutcomePolicy:
    """Outcome classification (raw outcome strings are always recorded)."""

    success_outcomes: frozenset[str] = SUCCESS_OUTCOMES
    invalid_root_outcomes: frozenset[str] = INVALID_ROOT_OUTCOMES
    zero_delta_outcomes: frozenset[str] = ZERO_DELTA_OUTCOMES
    reject_isolation_levels: tuple[str, ...] = ("repeatable read", "serializable")
    root_marker_lock_call: str = ROOT_MARKER_LOCK_CALL


@dataclass(frozen=True)
class EntrypointInvocation:
    """One frozen SQL entrypoint call.

    ``args`` are positional arguments in the exact order frozen by
    INTERFACE-FROZEN.md.  Lists/dicts are passed as JSONB; strings as text;
    ints as integer literals; booleans as boolean literals.
    """

    function: str
    args: tuple[Any, ...] = ()

    def __post_init__(self) -> None:
        if self.function not in ENTRYPOINT_NAMES:
            raise ValueError(f"entrypoint {self.function!r} is not in the frozen W4 whitelist")
        expected = ENTRYPOINT_ARGS[self.function]
        if len(self.args) != len(expected):
            raise ValueError(
                f"{self.function} expects {len(expected)} arguments {expected}, got {len(self.args)}"
            )

    def sql(self) -> str:
        rendered = ",".join(sql_literal(arg) for arg in self.args)
        return f"SELECT w4spike.{self.function}({rendered})::text"


def invocation(function: str, *args: Any) -> EntrypointInvocation:
    return EntrypointInvocation(function=function, args=tuple(args))


def entrypoint_call(function: str, **kwargs: Any) -> EntrypointInvocation:
    """Build a frozen call from keyword arguments (fail-closed on unknown names)."""
    expected = ENTRYPOINT_ARGS[function]
    unknown = sorted(set(kwargs) - set(expected))
    missing = [name for name in expected if name not in kwargs]
    if unknown or missing:
        raise ValueError(f"{function}: unknown arguments {unknown}, missing arguments {missing}")
    return EntrypointInvocation(function=function, args=tuple(kwargs[name] for name in expected))


def probe_lock(
    *,
    row_kind: str,
    lock_mode: str,
    fiber_id: str | None = None,
    episode_id: str | None = None,
    seq: int | None = None,
    target_key: str | None = None,
) -> EntrypointInvocation:
    """``w4probe_lock_row`` call (fixture-only lock probe; holds no business write)."""
    return EntrypointInvocation(
        "w4probe_lock_row",
        (row_kind, fiber_id, episode_id, seq, target_key, lock_mode),
    )


def effect_payload(
    *,
    fiber_id: str,
    episode_id: str,
    effect_id: str,
    target_key: str,
    observed_domain: str = "domain-a",
    input_hash: str | None = None,
    descriptor_digest: str | None = None,
    before_owner_effect_id: str = "none",
    before_owner_effect_version: int = 0,
    before_state: Any = None,
    after_state: Any = None,
    program_order: int = 1,
    effect_version: int = 1,
    descriptor_version: int = 1,
) -> dict[str, Any]:
    """One element of ``w4ep_invoke_inverse_write``'s ``p_effects`` (frozen §4)."""
    if input_hash is None:
        input_hash = "sha256:" + hashlib.sha256(f"{effect_id}|{target_key}".encode()).hexdigest()
    if descriptor_digest is None:
        descriptor_digest = "sha256:" + hashlib.sha256(f"descriptor|{effect_id}".encode()).hexdigest()
    return {
        "fiber_id": fiber_id,
        "episode_id": episode_id,
        "effect_id": effect_id,
        "effect_version": effect_version,
        "target_key": target_key,
        "observed_domain": observed_domain,
        "input_hash": input_hash,
        "descriptor_digest": descriptor_digest,
        "descriptor_version": descriptor_version,
        "before_owner_effect_id": before_owner_effect_id,
        "before_owner_effect_version": before_owner_effect_version,
        "before_state": {"value": "before"} if before_state is None else before_state,
        "after_state": {"value": "after"} if after_state is None else after_state,
        "program_order": program_order,
        "inverse_kind": "restore_before_state",
    }


_TARGET_COLUMNS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    # kind -> (relation, ordered key columns used in WHERE/ORDER BY, key json columns)
    "authority": ("w4spike.cordis_authority", ("authority_scope",), ("authority_scope",)),
    "fiber": ("w4spike.fiber_registry", ("fiber_id",), ("fiber_id", "target_version")),
    "episode": ("w4spike.episode", ("fiber_id", "episode_id"), ("fiber_id", "episode_id", "lifecycle_state", "episode_version")),
    "inverse": ("w4spike.inverse_ledger", ("fiber_id", "episode_id", "seq"), ("fiber_id", "episode_id", "seq", "effect_id", "status")),
    "target": ("w4spike.effect_target", ("target_key",), ("target_key", "owner_effect_id", "target_version")),
}
_CTID_RE = re.compile(r"^\((\d+),(\d+)\)$")


def parse_ctid(ctid: str | None) -> tuple[int, int] | None:
    match = _CTID_RE.match(ctid or "")
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


@dataclass(frozen=True)
class TargetSpec:
    """Logical row target for wait-edge and ctid coordinate evidence.

    ``kind`` ∈ {authority, fiber, episode, inverse, target}.  ``seq`` is a
    decimal string or int.  ``controlled_single_conflicting_key`` and
    ``independent_fixture_probe_bound`` are schedule declarations used only for
    the ``controlled_single_row_xact_wait`` standard; set them truthfully.
    """

    kind: str
    fiber_id: str | None = None
    episode_id: str | None = None
    seq: int | str | None = None
    target_key: str | None = None
    controlled_single_conflicting_key: bool = True
    independent_fixture_probe_bound: bool = False

    def __post_init__(self) -> None:
        if self.kind not in _TARGET_COLUMNS:
            raise ValueError(f"unsupported target kind {self.kind!r}")

    @property
    def relation(self) -> str:
        return _TARGET_COLUMNS[self.kind][0]

    def where_sql(self) -> str:
        if self.kind == "authority":
            return f"authority_scope = {sql_literal(AUTHORITY_SCOPE)}"
        if self.kind == "fiber":
            return f"fiber_id = {sql_literal(self.fiber_id)}"
        if self.kind == "episode":
            return f"fiber_id = {sql_literal(self.fiber_id)} AND episode_id = {sql_literal(self.episode_id)}"
        if self.kind == "inverse":
            seq = int(self.seq) if self.seq is not None else 0
            return (
                f"fiber_id = {sql_literal(self.fiber_id)} AND episode_id = {sql_literal(self.episode_id)} "
                f"AND seq = {int(seq)}"
            )
        return f"target_key = {sql_literal(self.target_key)}"

    def logical_key(self) -> dict[str, Any]:
        if self.kind == "authority":
            return {"authority_scope": AUTHORITY_SCOPE}
        if self.kind == "fiber":
            return {"fiber_id": self.fiber_id}
        if self.kind == "episode":
            return {"fiber_id": self.fiber_id, "episode_id": self.episode_id}
        if self.kind == "inverse":
            return {"fiber_id": self.fiber_id, "episode_id": self.episode_id, "seq": str(self.seq)}
        return {"target_key": self.target_key}

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "relation": self.relation,
            "logical_key": self.logical_key(),
            "controlled_single_conflicting_key": self.controlled_single_conflicting_key,
            "independent_fixture_probe_bound": self.independent_fixture_probe_bound,
        }


@dataclass(frozen=True)
class WatchSpec:
    """Ordered set of logical rows bracketed (ctid/xmin/xmax/key columns) in
    every snapshot so lock-order progress can be read from tuple headers."""

    rows: tuple[TargetSpec, ...] = ()

    @staticmethod
    def of(*rows: TargetSpec) -> "WatchSpec":
        return WatchSpec(rows=tuple(rows))

    def as_list(self) -> list[dict[str, Any]]:
        return [row.as_dict() for row in self.rows]


@dataclass
class StepRecord:
    """One actor-thread statement, including libpq diagnostics and timing."""

    actor: str
    label: str
    kind: str
    sequence: int
    sql: str
    sql_sha256: str
    sql_preview: str
    submitted_monotonic_ns: int
    dispatched_monotonic_ns: int | None
    started_monotonic_ns: int | None
    finished_monotonic_ns: int | None
    transaction_status_before: str
    transaction_status_after: str
    backend_pid: int
    barrier_wait_ms: float | None = None
    barrier_outcome: str = "not_used"
    result: dict[str, Any] | None = None
    cancel_requested: bool = False
    error: str = ""

    @property
    def sql_md5(self) -> str:
        return hashlib.md5(self.sql.encode("utf-8")).hexdigest()  # noqa: S324 - matches server md5(query)

    def returned_json(self) -> Any:
        rows = (self.result or {}).get("rows")
        if (
            isinstance(rows, list)
            and len(rows) == 1
            and isinstance(rows[0], list)
            and len(rows[0]) == 1
            and isinstance(rows[0][0], str)
        ):
            try:
                return json.loads(rows[0][0])
            except json.JSONDecodeError:
                return None
        return None

    def outcome(self) -> str | None:
        payload = self.returned_json()
        if isinstance(payload, dict) and isinstance(payload.get("outcome"), str):
            return payload["outcome"]
        return None

    def sqlstate(self) -> str | None:
        return (self.result or {}).get("sqlstate") or None

    def to_dict(self) -> dict[str, Any]:
        payload = self.returned_json()
        return {
            "actor": self.actor,
            "label": self.label,
            "kind": self.kind,
            "sequence": self.sequence,
            "sql_sha256": self.sql_sha256,
            "sql_md5": self.sql_md5,
            "sql_length": len(self.sql),
            "sql_preview": self.sql_preview,
            "submitted_monotonic_ns": self.submitted_monotonic_ns,
            "dispatched_monotonic_ns": self.dispatched_monotonic_ns,
            "started_monotonic_ns": self.started_monotonic_ns,
            "finished_monotonic_ns": self.finished_monotonic_ns,
            "transaction_status_before": self.transaction_status_before,
            "transaction_status_after": self.transaction_status_after,
            "backend_pid": self.backend_pid,
            "barrier_wait_ms": self.barrier_wait_ms,
            "barrier_outcome": self.barrier_outcome,
            "cancel_requested": self.cancel_requested,
            "result": self.result,
            "outcome": self.outcome(),
            "returned_json": payload,
            "returned_json_normalized": normalize_json(payload),
            "error": self.error,
        }


@dataclass
class _ActorCommand:
    label: str
    kind: str
    sql: str
    submitted_monotonic_ns: int
    barrier: threading.Barrier | None = None
    barrier_timeout_seconds: float = 5.0


class ActorDriver:
    """Serialize one actor's SQL on one background thread/connection.

    The main thread submits commands and waits for labelled results.  The worker
    dispatches each statement with ``PQsendQuery`` (publishing a ``dispatched``
    marker once the bytes are flushed) and then polls its own connection, so a
    statement may block server-side on a row lock for as long as needed while
    the connection is still only ever touched by its owning thread.  A
    ``cancel()`` request is honoured by the owning thread (libpq ``PQcancel``).
    """

    _POLL_INTERVAL_S = 0.004

    def __init__(self, *, name: str, role: str, connection: LibpqConnection, application_name: str) -> None:
        self.name = name
        self.role = role
        self.connection = connection
        self.application_name = application_name
        self.backend_pid = connection.backend_pid()
        self._commands: queue.Queue[_ActorCommand | None] = queue.Queue()
        self._condition = threading.Condition()
        self._records: dict[str, StepRecord] = {}
        self._dispatched: dict[str, int] = {}
        self._sequence = 0
        self._phase_lock = threading.Lock()
        self._phase = "starting"
        self._current_label: str | None = None
        self._active_barrier: threading.Barrier | None = None
        self._last_transaction_status_name = connection.transaction_status_name()
        self._stop_requested = False
        self._close_lock = threading.Lock()
        self._close_report: dict[str, Any] | None = None
        self.thread = threading.Thread(target=self._worker, name=f"w4-{name}-actor", daemon=True)
        self.thread.start()

    # ------------------------------------------------------------------ info
    def _set_phase(self, phase: str, current_label: str | None = None) -> None:
        with self._phase_lock:
            self._phase = phase
            self._current_label = current_label

    def phase(self) -> dict[str, Any]:
        with self._phase_lock:
            return {
                "phase": self._phase,
                "current_label": self._current_label,
                "last_transaction_status": self._last_transaction_status_name,
            }

    def transaction_status_name(self) -> str:
        """Last transaction status observed by the owning thread (never reads a
        busy ``PGconn`` from another thread)."""
        with self._phase_lock:
            return self._last_transaction_status_name

    def _publish(self, record: StepRecord) -> None:
        with self._condition:
            self._records[record.label] = record
            self._condition.notify_all()

    def _publish_dispatched(self, label: str, monotonic_ns: int) -> None:
        with self._condition:
            self._dispatched[label] = monotonic_ns
            self._condition.notify_all()

    # ---------------------------------------------------------------- worker
    def _worker(self) -> None:
        self._set_phase("ready")
        close_error = ""
        while True:
            command = self._commands.get()
            if command is None:
                break
            self._sequence += 1
            sequence = self._sequence
            dispatched_ns: int | None = None
            finished_ns: int | None = None
            before = self.connection.transaction_status_name()
            after = before
            barrier_wait_ms: float | None = None
            barrier_outcome = "not_used"
            result_fields: dict[str, Any] | None = None
            error = ""
            cancel_requested = False
            try:
                if command.barrier is not None:
                    self._set_phase("waiting_barrier", command.label)
                    with self._phase_lock:
                        self._active_barrier = command.barrier
                    barrier_started = time.monotonic()
                    try:
                        command.barrier.wait(timeout=command.barrier_timeout_seconds)
                        barrier_outcome = "released"
                    except threading.BrokenBarrierError as exc:
                        barrier_outcome = "broken"
                        raise HarnessError(f"barrier broken for {command.label}: {exc}") from exc
                    finally:
                        barrier_wait_ms = round((time.monotonic() - barrier_started) * 1000, 3)
                        with self._phase_lock:
                            self._active_barrier = None
                self._set_phase("executing", command.label)
                dispatched_ns = self.connection.send_query(command.sql)
                self._publish_dispatched(command.label, dispatched_ns)
                while True:
                    result = self.connection.poll_result()
                    if result is not None:
                        finished_ns = result.monotonic_ns
                        result_fields = query_result_fields_with_rows(result)
                        break
                    if self._stop_requested and not cancel_requested:
                        cancel_requested = True
                        self.connection.cancel()
                    time.sleep(self._POLL_INTERVAL_S)
            except Exception as exc:  # noqa: BLE001 - actor errors are evidence data
                finished_ns = time.monotonic_ns()
                error = f"{type(exc).__name__}: {exc}"
            finally:
                try:
                    after = self.connection.transaction_status_name()
                except Exception as exc:  # noqa: BLE001
                    after = f"status_unavailable:{type(exc).__name__}"
                with self._phase_lock:
                    self._last_transaction_status_name = after
                record = StepRecord(
                    actor=self.name,
                    label=command.label,
                    kind=command.kind,
                    sequence=sequence,
                    sql=command.sql,
                    sql_sha256=sha256_text(command.sql),
                    sql_preview=command.sql[:240],
                    submitted_monotonic_ns=command.submitted_monotonic_ns,
                    dispatched_monotonic_ns=dispatched_ns,
                    started_monotonic_ns=dispatched_ns,
                    finished_monotonic_ns=finished_ns,
                    transaction_status_before=before,
                    transaction_status_after=after,
                    backend_pid=self.backend_pid,
                    barrier_wait_ms=barrier_wait_ms,
                    barrier_outcome=barrier_outcome,
                    result=result_fields,
                    cancel_requested=cancel_requested,
                    error=error,
                )
                self._publish(record)
                self._set_phase("ready")
        self._set_phase("closing")
        try:
            self.connection.close()
        except Exception as exc:  # noqa: BLE001
            close_error = f"{type(exc).__name__}: {exc}"
        with self._phase_lock:
            self._last_transaction_status_name = "PQTRANS_IDLE"
        self._set_phase("closed" if not close_error else "close_error")
        if close_error:
            with self._condition:
                self._close_report = {"closed": False, "worker_close_error": close_error}
                self._condition.notify_all()

    # -------------------------------------------------------------- commands
    def submit(
        self,
        label: str,
        sql: str,
        *,
        kind: str = "execute",
        barrier: threading.Barrier | None = None,
        barrier_timeout_seconds: float = 5.0,
    ) -> None:
        with self._condition:
            if label in self._records or label in self._dispatched:
                raise ValueError(f"duplicate step label for actor {self.name}: {label}")
        self._commands.put(
            _ActorCommand(
                label=label,
                kind=kind,
                sql=sql,
                submitted_monotonic_ns=time.monotonic_ns(),
                barrier=barrier,
                barrier_timeout_seconds=barrier_timeout_seconds,
            )
        )

    def execute(
        self,
        label: str,
        sql: str,
        *,
        kind: str = "execute",
        barrier: threading.Barrier | None = None,
        barrier_timeout_seconds: float = 5.0,
    ) -> None:
        self.submit(label, sql, kind=kind, barrier=barrier, barrier_timeout_seconds=barrier_timeout_seconds)

    def call(self, label: str, call: EntrypointInvocation, *, barrier: threading.Barrier | None = None) -> None:
        self.execute(label, call.sql(), kind="entrypoint_call", barrier=barrier)

    def dispatch(self, label: str, sql: str, *, timeout_seconds: float | None = None) -> int:
        """Submit raw SQL and wait until it is flushed to the server; returns the
        ``dispatched`` monotonic timestamp (barrier for a statement that is
        expected to block server-side)."""
        self.execute(label, sql, kind="dispatch")
        return self.wait_dispatched(label, timeout_seconds=timeout_seconds)

    def begin(self, label: str, isolation: str = "read committed") -> None:
        normalized = isolation.lower()
        if normalized not in ISOLATION_SQL:
            raise ValueError(f"unsupported isolation {isolation!r}")
        self.submit(label, f"BEGIN ISOLATION LEVEL {ISOLATION_SQL[normalized]}", kind="begin")

    def release(self, label: str, release: str) -> None:
        normalized = validate_release(release)
        self.submit(label, normalized.upper(), kind=normalized)

    # ------------------------------------------------------------------ waits
    @staticmethod
    def _timeout_from(timeout_seconds: float | None, deadline: MonotonicDeadline | None) -> float:
        timeout = timeout_seconds
        if deadline is not None:
            remaining = deadline.remaining()
            timeout = remaining if timeout is None else min(timeout, remaining)
        if timeout is None:
            timeout = 10.0
        return max(timeout, 0.0)

    def wait_dispatched(
        self,
        label: str,
        *,
        timeout_seconds: float | None = None,
        deadline: MonotonicDeadline | None = None,
    ) -> int:
        """Wait until the worker flushed the statement to the server; returns
        the ``dispatched`` monotonic nanosecond timestamp (a barrier)."""
        expires = time.monotonic() + self._timeout_from(timeout_seconds, deadline)
        with self._condition:
            while label not in self._dispatched:
                remaining = expires - time.monotonic()
                if remaining <= 0:
                    raise HarnessTimeout(f"timed out waiting for dispatch of {self.name}.{label}")
                self._condition.wait(timeout=remaining)
            return self._dispatched[label]

    def wait_result(
        self,
        label: str,
        *,
        timeout_seconds: float | None = None,
        deadline: MonotonicDeadline | None = None,
    ) -> StepRecord:
        expires = time.monotonic() + self._timeout_from(timeout_seconds, deadline)
        with self._condition:
            while label not in self._records:
                remaining = expires - time.monotonic()
                if remaining <= 0:
                    raise HarnessTimeout(f"timed out waiting for {self.name}.{label}")
                self._condition.wait(timeout=remaining)
            return self._records[label]

    def run_sync(
        self,
        label: str,
        sql: str,
        *,
        kind: str = "execute",
        deadline: MonotonicDeadline | None = None,
        timeout_seconds: float | None = None,
    ) -> StepRecord:
        """Submit and wait for the result (for statements that cannot block on
        another session's lock)."""
        self.execute(label, sql, kind=kind)
        return self.wait_result(label, deadline=deadline, timeout_seconds=timeout_seconds)

    def records(self) -> list[StepRecord]:
        with self._condition:
            return sorted(self._records.values(), key=lambda item: item.sequence)

    def record(self, label: str) -> StepRecord | None:
        with self._condition:
            return self._records.get(label)

    # ------------------------------------------------------------- lifecycle
    def cancel(self) -> dict[str, Any]:
        """Ask the owning thread to cancel the running statement (thread-safe:
        only sets a flag; the worker performs the libpq cancel)."""
        self._stop_requested = True
        return {"actor": self.name, "cancel_requested": True, "phase": self.phase()["phase"]}

    def close(self, timeout_seconds: float = 3.0) -> dict[str, Any]:
        """Stop the worker and close its connection; never unsafe-close mid-query.

        If a schedule failed and the worker is still blocked, cancellation is
        requested first (and honoured by the owning thread).  Failure to exit is
        explicit machine evidence; the libpq handle is not raced.
        """
        with self._close_lock:
            if self._close_report is not None and "worker_close_error" not in self._close_report:
                return self._close_report
            phase = self.phase()
            cancel_facts: dict[str, Any] | None = None
            if self.thread.is_alive() and phase["phase"] in {"executing", "waiting_barrier"}:
                cancel_facts = self.cancel()
            with self._phase_lock:
                active_barrier = self._active_barrier
            if active_barrier is not None:
                active_barrier.abort()
            self._commands.put(None)
            self.thread.join(timeout=timeout_seconds)
            if self.thread.is_alive():
                second_cancel = self.cancel()
                self.thread.join(timeout=2.0)
            else:
                second_cancel = None
            worker_close_error = ""
            with self._condition:
                if self._close_report and "worker_close_error" in self._close_report:
                    worker_close_error = self._close_report["worker_close_error"]
            report = {
                "actor": self.name,
                "thread_alive_after_close": self.thread.is_alive(),
                "cancel_requested_before_close": cancel_facts,
                "second_cancel": second_cancel,
                "connection_closed": self.connection.closed,
                "worker_close_error": worker_close_error,
            }
            report["closed_cleanly"] = bool(
                not self.thread.is_alive() and self.connection.closed and not worker_close_error
            )
            self._close_report = report
            return report

    def report(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "role": self.role,
            "application_name": self.application_name,
            "backend_pid": self.backend_pid,
            "thread_alive": self.thread.is_alive(),
            **self.phase(),
            "steps": [record.to_dict() for record in self.records()],
        }


class W4ConcurrencyHarness:
    """Connection/application-name factory for one case iteration.

    A separate harness instance per iteration is recommended.  Actor
    connections are owned by their ``ActorDriver`` threads; observer
    connections are used only by the calling thread.  ``close()`` is idempotent
    and reports stuck actors rather than hiding them.
    """

    def __init__(
        self,
        libpq: Any,
        endpoint: "HarnessEndpoint",
        *,
        case_id: str = "W4-02",
        iteration: int = 0,
        schedule: str = "w4",
        observer_user: str = "postgres",
        timing: TimingPolicy | None = None,
        outcomes: OutcomePolicy | None = None,
        connect_timeout_s: int = 5,
    ) -> None:
        self.libpq = libpq
        self.endpoint = endpoint
        self.case_id = case_id
        self.iteration = iteration
        self.schedule = schedule
        self.observer_user = observer_user
        self.timing = timing or TimingPolicy()
        self.outcomes = outcomes or OutcomePolicy()
        self.connect_timeout_s = connect_timeout_s
        self._actors: dict[str, ActorDriver] = {}
        self._connections: list[LibpqConnection] = []
        self._observers: dict[str, LibpqConnection] = {}
        self._closed = False
        self._lock = threading.Lock()

    def deadline(self, timeout_seconds: float) -> MonotonicDeadline:
        return MonotonicDeadline(timeout_seconds)

    def connect(self, *, role: str, actor: str, schedule: str | None = None) -> LibpqConnection:
        if role not in RUNTIME_ROLES and role != self.observer_user:
            raise ValueError(f"role {role!r} is not a W4 runtime role nor the bootstrap observer")
        app_name = application_name(self.case_id, schedule or self.schedule, actor, self.iteration)
        conn = self.libpq.connect(
            socket_dir=self.endpoint.socket_dir,
            port=self.endpoint.port,
            dbname=self.endpoint.dbname,
            user=role,
            application_name=app_name,
            connect_timeout_s=self.connect_timeout_s,
        )
        with self._lock:
            self._connections.append(conn)
        return conn

    def make_actor(self, name: str, *, role: str, schedule: str | None = None) -> ActorDriver:
        if name in self._actors:
            raise ValueError(f"actor {name!r} already exists")
        conn = self.connect(role=role, actor=name, schedule=schedule)
        driver = ActorDriver(name=name, role=role, connection=conn, application_name=conn.application_name)
        with self._lock:
            self._actors[name] = driver
        return driver

    def actor(self, name: str) -> ActorDriver:
        with self._lock:
            return self._actors[name]

    def observer(self, *, role: str = ROLE_AUDITOR, schedule: str = "observer") -> LibpqConnection:
        """Observer connection for a role (default ``w4_auditor``: can SELECT
        base tables but cannot read other roles' ``pg_stat_activity.query``)."""
        key = f"role:{role}"
        with self._lock:
            existing = self._observers.get(key)
            if existing is not None and not existing.closed:
                return existing
        conn = self.connect(role=role, actor=f"O-{role}", schedule=schedule)
        with self._lock:
            self._observers[key] = conn
        return conn

    def bootstrap_observer(self) -> LibpqConnection:
        """Bootstrap superuser connection used only for independent observation
        (brackets, projections, ``pg_stat_activity`` of other roles).  It never
        performs runtime writes and is labelled as harness infrastructure."""
        key = "bootstrap"
        with self._lock:
            existing = self._observers.get(key)
            if existing is not None and not existing.closed:
                return existing
        conn = self.connect(role=self.observer_user, actor="O-bootstrap", schedule="observer")
        with self._lock:
            self._observers[key] = conn
        return conn

    # Kept for callers that prefer the shorter name.
    superuser = bootstrap_observer

    def actor_close_reports(self) -> dict[str, Any]:
        with self._lock:
            actors = list(self._actors.values())
        return {actor.name: actor.close() for actor in actors}

    def connections(self) -> list[Any]:
        """All live connections (actors + observers) for ``EvidenceWriter``."""
        with self._lock:
            return list(self._connections)

    def connection_facts(self) -> list[dict[str, Any]]:
        with self._lock:
            connections = list(self._connections)
        facts: list[dict[str, Any]] = []
        for conn in connections:
            try:
                facts.append(conn.facts())
            except Exception as exc:  # noqa: BLE001
                facts.append({"closed": conn.closed, "error": f"{type(exc).__name__}: {exc}"})
        return facts

    def close(self) -> dict[str, Any]:
        with self._lock:
            if self._closed:
                return {"already_closed": True}
            self._closed = True
            actors = list(self._actors.values())
            connections = list(self._connections)
            self._actors.clear()
        actor_reports = {actor.name: actor.close() for actor in actors}
        connection_reports = []
        for conn in connections:
            connection_reports.append(
                {
                    "user": conn.user,
                    "application_name": conn.application_name,
                    **conn.safe_close(),
                }
            )
        return {"actor_close": actor_reports, "connection_close": connection_reports}

    def __enter__(self) -> "W4ConcurrencyHarness":
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()


@dataclass(frozen=True)
class HarnessEndpoint:
    """Private scratch PostgreSQL endpoint used for all actor connections."""

    socket_dir: Path
    port: int
    dbname: str = "postgres"


# ---------------------------------------------------------------------------
# Observation
# ---------------------------------------------------------------------------

_EXTRA_BRACKET_COLUMNS: dict[str, str] = {
    "authority": "authority_scope",
    "fiber": "fiber_id, retired, target_digest, target_version",
    "episode": "fiber_id, episode_id, lifecycle_state, episode_version, inverse_intake_sealed, (outcome IS NULL) AS outcome_is_null",
    "inverse": "fiber_id, episode_id, seq, effect_id, effect_version, status, input_hash, descriptor_digest, consumed_receipt_id",
    "target": "target_key, observed_domain, owner_effect_id, owner_effect_version, target_version",
}


def _target_label(target: TargetSpec) -> str:
    key = target.logical_key()
    return target.kind + ":" + ",".join(f"{name}={value}" for name, value in key.items())


def _watch_union_sql(targets: Sequence[TargetSpec]) -> str:
    parts: list[str] = []
    for target in targets:
        relation, key_columns, _ = _TARGET_COLUMNS[target.kind]
        key_json = ", ".join(f"'{column}', {column}" for column in key_columns)
        parts.append(
            "SELECT "
            f"{sql_literal(_target_label(target))} AS label, {sql_literal(target.kind)} AS kind, "
            f"{sql_literal(relation)} AS relation_name, tableoid, ctid::text AS ctid, "
            f"xmin::text AS xmin, xmax::text AS xmax, jsonb_build_object({key_json}) AS key, "
            f"to_jsonb(src) AS row "
            f"FROM {relation} src WHERE {target.where_sql()}"
        )
    return "\nUNION ALL\n".join(parts)


_FAILURE_SNAPSHOT_TIMEOUT_S = 1.0
_FAILURE_SNAPSHOT_DRAIN_TIMEOUT_S = 0.5
_FAILURE_SNAPSHOT_POLL_INTERVAL_S = 0.01


class WaitEdgeSampler:
    """Read-only, one-statement-per-sample observer of lock waits.

    ``snapshot`` issues a single SELECT on the observer connection so the
    ``pg_blocking_pids`` array, both backends' ``pg_stat_activity`` rows, both
    backends' ``pg_locks`` rows and the watched rows' ``ctid``/``xmin``/``xmax``
    all come from one READ COMMITTED snapshot.
    """

    def __init__(self, observer: LibpqConnection, *, sample_interval_ms: int = 20) -> None:
        self.observer = observer
        self.sample_interval_ms = sample_interval_ms

    # ------------------------------------------------------------ primitives
    @staticmethod
    def _json_value_and_facts(result: QueryResult) -> tuple[Any, dict[str, Any]]:
        """Parse the single JSON text column produced by an observer statement."""
        value: Any = None
        if result.ok and result.rows and result.rows[0]:
            raw = result.rows[0][0]
            try:
                value = json.loads(raw) if raw is not None else None
            except json.JSONDecodeError:
                value = {"raw_text": raw}
        return value, query_result_fields(result)

    @staticmethod
    def _json_probe(conn: LibpqConnection, sql: str) -> tuple[Any, dict[str, Any]]:
        try:
            result = conn.execute(sql)
        except Exception as exc:  # noqa: BLE001 - observer failures are missing evidence
            return None, {"result_ok": False, "error_preview": f"{type(exc).__name__}: {exc}"}
        return WaitEdgeSampler._json_value_and_facts(result)

    @staticmethod
    def _snapshot_document(
        *,
        value: Any,
        facts: Mapping[str, Any],
        started_ns: int,
        sample_index: int,
        targets: Sequence[TargetSpec],
        phase_provider: Callable[[], Mapping[str, Any]] | None,
    ) -> dict[str, Any]:
        """Normalize one observer-statement JSON value into the shared snapshot shape.

        Synchronous and bounded/asynchronous snapshot paths intentionally use
        this one builder so downstream evidence consumers cannot distinguish
        (or be confused by) two different row/backend normalization formats.
        """
        phases: Mapping[str, Any] | dict[str, Any]
        if phase_provider is None:
            phases = {}
        else:
            try:
                phases = dict(phase_provider())
            except Exception as exc:  # noqa: BLE001
                phases = {"phase_provider_error": f"{type(exc).__name__}: {exc}"}
        out: dict[str, Any] = {
            "sample_index": sample_index,
            "monotonic_ns": started_ns,
            "duration_ms": round((time.monotonic_ns() - started_ns) / 1_000_000, 3),
            "targets": [target.as_dict() for target in targets],
            "actor_phases": phases,
            "query": dict(facts),
        }
        if not isinstance(value, dict):
            out["status"] = "missing"
            out["reason"] = "snapshot statement failed or returned no JSON"
            out["backends"] = {}
            out["watch_rows"] = structured_missing("snapshot statement failed", query=dict(facts))
            return out
        out["status"] = "observed"
        out["db_clock"] = value.get("db_clock")
        out["observer_pid"] = value.get("observer_pid")
        backends: dict[str, Any] = {}
        for entry in value.get("backends") or []:
            if not isinstance(entry, dict):
                continue
            pid = entry.get("pid")
            activity = entry.get("activity")
            backends[str(pid)] = {
                "pid": pid,
                "blocking_pids": [int(item) for item in (entry.get("blocking_pids") or [])],
                "activity": (
                    {"status": "observed", "row": normalize_json(activity)}
                    if isinstance(activity, dict)
                    else structured_missing("backend row absent or unreadable in pg_stat_activity", pid=pid)
                ),
                "locks": {"status": "observed", "rows": normalize_json(entry.get("locks") or [])},
            }
        out["backends"] = backends
        rows = value.get("watch_rows")
        if isinstance(rows, list):
            out["watch_rows"] = {"status": "observed", "rows": normalize_json(rows)}
        else:
            out["watch_rows"] = structured_missing("watch-row bracket failed", query=dict(facts))
        return out

    @staticmethod
    def _sql_or_missing(sql: str) -> Any:
        return sql

    # -------------------------------------------------------------- snapshot
    def snapshot_sql(self, *, pids: Sequence[int], targets: Sequence[TargetSpec]) -> str:
        pid_array = ",".join(str(int(pid)) for pid in pids) or ""
        watch_sql = _watch_union_sql(targets)
        if targets:
            watch_expression = "(SELECT coalesce(jsonb_agg(jsonb_build_object(\n" \
                "        'label', r.label, 'kind', r.kind, 'relation', r.relation_name, 'relation_oid', r.tableoid::text, " \
                "'ctid', r.ctid, 'xmin', r.xmin, 'xmax', r.xmax, 'key', r.key, 'row', r.row)), '[]'::jsonb)\n" \
                "      FROM (" + watch_sql + ") r)"
        else:
            # Activity-only probes (used by wait-event barriers) have no watched
            # row.  Emit an empty array rather than forming the invalid SQL
            # fragment ``FROM () r``.
            watch_expression = "'[]'::jsonb"
        return (
            "SELECT jsonb_build_object(\n"
            "  'db_clock', clock_timestamp()::text,\n"
            "  'observer_pid', pg_backend_pid(),\n"
            "  'backends', (SELECT coalesce(jsonb_agg(jsonb_build_object(\n"
            "        'pid', p.pid,\n"
            "        'blocking_pids', (SELECT coalesce(jsonb_agg(x ORDER BY x), '[]'::jsonb) FROM unnest(pg_blocking_pids(p.pid)) AS x),\n"
            "        'activity', (SELECT to_jsonb(a) FROM (SELECT pid, application_name, backend_type, state, wait_event_type, wait_event, "
            "backend_xid::text AS backend_xid, backend_xmin::text AS backend_xmin, xact_start::text AS xact_start, query_start::text AS query_start, "
            "length(query) AS query_length, md5(query) AS query_md5, left(query, 300) AS query_preview "
            "FROM pg_stat_activity s WHERE s.pid = p.pid) a),\n"
            "        'locks', (SELECT coalesce(jsonb_agg(jsonb_build_object(\n"
            "              'locktype', l.locktype, 'relation_oid', l.relation::text, "
            "'relation_name', CASE WHEN l.relation IS NULL THEN NULL ELSE (SELECT c.relname FROM pg_class c WHERE c.oid = l.relation) END, "
            "'page', l.page::text, 'tuple', l.tuple::text, 'virtualxid', l.virtualxid, 'transactionid', l.transactionid::text, "
            "'mode', l.mode, 'granted', l.granted, 'fastpath', l.fastpath, 'classid', l.classid::text, 'objid', l.objid::text, "
            "'objsubid', l.objsubid::text, 'database', l.database::text, 'waitstart', l.waitstart::text) "
            "ORDER BY l.locktype, l.mode, l.granted, l.relation::text, l.page NULLS LAST, l.tuple NULLS LAST), '[]'::jsonb) "
            "FROM pg_locks l WHERE l.pid = p.pid)\n"
            "     ) ORDER BY p.pid), '[]'::jsonb) FROM unnest(ARRAY[" + pid_array + "]::int[]) AS p(pid)),\n"
            "  'watch_rows', " + watch_expression + "\n"
            ")::text"
        )

    def snapshot(
        self,
        *,
        pids: Sequence[int],
        targets: Sequence[TargetSpec] = (),
        sample_index: int = 0,
        phase_provider: Callable[[], Mapping[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """One observer statement -> one snapshot dictionary (see module doc)."""
        started_ns = time.monotonic_ns()
        value, facts = self._json_probe(self.observer, self.snapshot_sql(pids=pids, targets=targets))
        return self._snapshot_document(
            value=value,
            facts=facts,
            started_ns=started_ns,
            sample_index=sample_index,
            targets=targets,
            phase_provider=phase_provider,
        )

    def snapshot_bounded(
        self,
        *,
        pids: Sequence[int],
        targets: Sequence[TargetSpec] = (),
        sample_index: int = 0,
        phase_provider: Callable[[], Mapping[str, Any]] | None = None,
        timeout_seconds: float = _FAILURE_SNAPSHOT_TIMEOUT_S,
        drain_timeout_seconds: float = _FAILURE_SNAPSHOT_DRAIN_TIMEOUT_S,
    ) -> dict[str, Any]:
        """Best-effort diagnostic snapshot using nonblocking libpq primitives.

        The polling budget is bounded by ``timeout_seconds`` after dispatch;
        ``send_query`` itself retains libpq harness's pre-existing flush upper
        bound, and cancellation/drain timings are reported separately.  The
        returned evidence therefore records real elapsed time rather than
        claiming a strict one-second wall-clock bound.
        """
        started_ns = time.monotonic_ns()
        sql = self.snapshot_sql(pids=pids, targets=targets)
        capture: dict[str, Any] = {
            "timeout_seconds": float(timeout_seconds),
            "drain_timeout_seconds": float(drain_timeout_seconds),
            "poll_interval_seconds": _FAILURE_SNAPSHOT_POLL_INTERVAL_S,
            "strict_total_wall_clock_bound": False,
            "wall_clock_note": "send_query flush has a separate pre-existing 5s upper bound; cancel/drain timings are measured below",
            "send": {"attempted": False, "ok": False, "duration_ms": None, "error": ""},
            "poll": {"poll_count": 0, "duration_ms": None, "timed_out": False, "errors": []},
            "cancel": {"attempted": False, "duration_ms": None, "result": None, "error": ""},
            "drain": {"attempted": False, "duration_ms": None, "completed": False, "errors": [], "result": None},
        }
        value: Any = None
        result: QueryResult | None = None
        facts: dict[str, Any] = {"result_ok": False, "error_preview": "bounded snapshot not attempted"}

        if self.observer.closed:
            facts = {"result_ok": False, "error_preview": "observer connection is closed"}
            capture["send"]["error"] = "connection_closed"
        elif self.observer.pending:
            facts = {"result_ok": False, "error_preview": "observer connection already has a pending statement"}
            capture["send"]["error"] = "pending_statement"
        elif self.observer.broken:
            facts = {"result_ok": False, "error_preview": "observer connection is broken"}
            capture["send"]["error"] = "connection_broken"
        else:
            send_started = time.monotonic()
            capture["send"]["attempted"] = True
            try:
                dispatched_ns = self.observer.send_query(sql)
                capture["send"].update({"ok": True, "dispatched_monotonic_ns": dispatched_ns})
            except Exception as exc:  # noqa: BLE001 - diagnostic capture must not raise
                capture["send"]["error"] = f"{type(exc).__name__}: {exc}"
                facts = {"result_ok": False, "error_preview": capture["send"]["error"]}
            finally:
                capture["send"]["duration_ms"] = round((time.monotonic() - send_started) * 1000, 3)

        if capture["send"].get("ok"):
            poll_started = time.monotonic()
            poll_deadline = poll_started + max(0.0, float(timeout_seconds))
            while True:
                remaining = poll_deadline - time.monotonic()
                if remaining <= 0:
                    capture["poll"]["timed_out"] = True
                    break
                capture["poll"]["poll_count"] += 1
                try:
                    result = self.observer.poll_result()
                except Exception as exc:  # noqa: BLE001 - diagnostic capture must not raise
                    capture["poll"]["errors"].append(f"{type(exc).__name__}: {exc}")
                    break
                if result is not None:
                    break
                if not self.observer.pending:
                    capture["poll"]["errors"].append("pending statement cleared without a result")
                    break
                time.sleep(min(_FAILURE_SNAPSHOT_POLL_INTERVAL_S, max(0.0, poll_deadline - time.monotonic())))
            capture["poll"]["duration_ms"] = round((time.monotonic() - poll_started) * 1000, 3)

            if result is not None:
                value, facts = self._json_value_and_facts(result)
            else:
                cancel_started = time.monotonic()
                capture["cancel"]["attempted"] = True
                try:
                    capture["cancel"]["result"] = self.observer.cancel()
                except Exception as exc:  # noqa: BLE001 - diagnostic capture must not raise
                    capture["cancel"]["error"] = f"{type(exc).__name__}: {exc}"
                finally:
                    capture["cancel"]["duration_ms"] = round((time.monotonic() - cancel_started) * 1000, 3)

                drain_started = time.monotonic()
                drain_deadline = drain_started + max(0.0, float(drain_timeout_seconds))
                capture["drain"]["attempted"] = True
                drain_result: QueryResult | None = None
                while self.observer.pending and time.monotonic() < drain_deadline:
                    try:
                        drain_result = self.observer.poll_result()
                    except Exception as exc:  # noqa: BLE001 - diagnostic capture must not raise
                        capture["drain"]["errors"].append(f"{type(exc).__name__}: {exc}")
                        break
                    if drain_result is not None:
                        break
                    time.sleep(min(_FAILURE_SNAPSHOT_POLL_INTERVAL_S, max(0.0, drain_deadline - time.monotonic())))
                capture["drain"]["duration_ms"] = round((time.monotonic() - drain_started) * 1000, 3)
                capture["drain"]["completed"] = drain_result is not None or not self.observer.pending
                if drain_result is not None:
                    capture["drain"]["result"] = query_result_fields(drain_result)
                    if drain_result.ok:
                        late_value, late_facts = self._json_value_and_facts(drain_result)
                        if isinstance(late_value, dict):
                            value = late_value
                            facts = {**late_facts, "late_result_after_poll_timeout": True}
                            capture["drain"]["result_used"] = True
                if value is None:
                    reason = "snapshot poll deadline exceeded" if capture["poll"]["timed_out"] else "snapshot poll ended without a result"
                    if capture["poll"]["errors"]:
                        reason += "; " + capture["poll"]["errors"][-1]
                    facts = {"result_ok": False, "error_preview": reason}

        observer_reusable = not self.observer.closed and not self.observer.pending and not self.observer.broken
        capture["observer_reusable"] = observer_reusable
        capture["observer_state"] = {"closed": self.observer.closed, "pending": self.observer.pending, "broken": self.observer.broken}
        capture["elapsed_ms"] = round((time.monotonic_ns() - started_ns) / 1_000_000, 3)
        document = self._snapshot_document(
            value=value,
            facts=facts,
            started_ns=started_ns,
            sample_index=sample_index,
            targets=targets,
            phase_provider=phase_provider,
        )
        document["bounded_capture"] = capture
        if not observer_reusable:
            document["observer_reusable"] = False
            if document.get("status") == "observed":
                document["observer_note"] = "snapshot value was obtained, but the observer connection is not reusable"
        return document

    @staticmethod
    def bind_query(backend: Mapping[str, Any] | None, sql_text: str) -> dict[str, Any]:
        """Bind an observed ``pg_stat_activity.query`` to the exact statement
        the harness dispatched (md5 when the server kept the full text, else a
        prefix match; ``query_not_visible`` for non-superuser observers)."""
        if not backend:
            return {"binding": "backend_absent"}
        activity = backend.get("activity") or {}
        row = activity.get("row") if isinstance(activity, dict) else None
        if not isinstance(row, dict):
            return {"binding": "activity_missing"}
        if row.get("query_md5") is None and row.get("query_preview") is None:
            return {"binding": "query_not_visible"}
        expected_md5 = hashlib.md5(sql_text.encode("utf-8")).hexdigest()  # noqa: S324
        if row.get("query_md5") == expected_md5:
            return {"binding": "md5", "query_md5": expected_md5, "query_length": row.get("query_length")}
        preview = row.get("query_preview")
        if isinstance(preview, str) and preview and sql_text.startswith(preview[: min(len(preview), 300)]):
            return {
                "binding": "prefix",
                "reason": "pg_stat_activity.query truncated by track_activity_query_size",
                "query_length": row.get("query_length"),
                "expected_length": len(sql_text),
            }
        return {"binding": "none", "query_md5": row.get("query_md5"), "expected_md5": expected_md5}

    # ------------------------------------------------------- compatibility API
    def activity(self, pid: int) -> dict[str, Any]:
        snapshot = self.snapshot(pids=[pid])
        backend = snapshot.get("backends", {}).get(str(pid))
        if not backend:
            return structured_missing("target backend row absent or unreadable in pg_stat_activity", query=snapshot.get("query"))
        return backend["activity"]

    def blocking_pids(self, pid: int) -> dict[str, Any]:
        snapshot = self.snapshot(pids=[pid])
        backend = snapshot.get("backends", {}).get(str(pid))
        if not backend:
            return structured_missing("pg_blocking_pids probe failed", query=snapshot.get("query"))
        return {"status": "observed", "pids": backend["blocking_pids"], "query": snapshot.get("query")}

    def lock_rows(self, pid: int) -> dict[str, Any]:
        snapshot = self.snapshot(pids=[pid])
        backend = snapshot.get("backends", {}).get(str(pid))
        if not backend:
            return structured_missing("pg_locks probe failed", query=snapshot.get("query"))
        rows = backend["locks"]["rows"]
        return {"status": "observed", "rows": rows, "row_count": len(rows), "query": snapshot.get("query")}

    def bracket(self, targets: Sequence[TargetSpec]) -> dict[str, Any]:
        """ctid/xmin/xmax/key bracket of several logical rows in one statement."""
        sql = (
            "SELECT coalesce(jsonb_agg(jsonb_build_object(\n"
            "    'label', r.label, 'kind', r.kind, 'relation', r.relation_name, 'relation_oid', r.tableoid::text,\n"
            "    'ctid', r.ctid, 'xmin', r.xmin, 'xmax', r.xmax, 'key', r.key, 'row', r.row)), '[]'::jsonb)::text\n"
            "FROM (" + _watch_union_sql(targets) + ") r"
        )
        value, facts = self._json_probe(self.observer, sql)
        rows: dict[str, Any] = {}
        if isinstance(value, list):
            for entry in value:
                rows[entry["label"]] = {
                    **normalize_json(entry),
                    "status": "observed",
                    "page": (parse_ctid(entry.get("ctid")) or (None, None))[0],
                    "tuple": (parse_ctid(entry.get("ctid")) or (None, None))[1],
                }
        present = {label for label, row in rows.items()}
        for target in targets:
            label = _target_label(target)
            if label not in present:
                rows[label] = structured_missing("target row absent or not visible to observer", target=target.as_dict(), query=facts)
        return {
            "status": "observed" if value is not None else "missing",
            "monotonic_ns": time.monotonic_ns(),
            "rows": rows,
            "query": facts,
        }

    def target_coordinates(self, target: TargetSpec) -> dict[str, Any]:
        """Single-target bracket (compatibility shape)."""
        bracket = self.bracket([target])
        row = bracket["rows"].get(_target_label(target), {})
        if row.get("status") != "observed":
            return structured_missing(
                "target row absent or not visible to observer" if bracket["status"] == "observed" else "target coordinate query failed",
                target=target.as_dict(),
                query=bracket.get("query"),
            )
        return {
            "status": "observed",
            "target": target.as_dict(),
            "row": row.get("row"),
            "ctid": row.get("ctid"),
            "relation_oid": row.get("relation_oid"),
            "relation_name": row.get("relation"),
            "page": row.get("page"),
            "tuple": row.get("tuple"),
            "monotonic_ns": bracket["monotonic_ns"],
            "query": bracket.get("query"),
        }

    def wait_for_wait_event(
        self,
        pid: int,
        *,
        wait_event_type: str,
        wait_event: str,
        deadline: MonotonicDeadline,
    ) -> dict[str, Any]:
        """Poll until a backend exposes the requested wait event.

        Used as a database-visible barrier for the frozen prewrite/postfailure
        ``pg_sleep`` windows (``Timeout``/``PgSleep``): the SQL contract places
        those sleeps only after the relevant locks (and, for the postfailure
        delay, failure facts) have been reached.
        """
        samples: list[dict[str, Any]] = []
        while not deadline.expired():
            snapshot = self.snapshot(pids=[pid])
            backend = snapshot.get("backends", {}).get(str(pid), {})
            row = (backend.get("activity") or {}).get("row", {})
            samples.append(
                {
                    "monotonic_ns": snapshot["monotonic_ns"],
                    "pid": pid,
                    "state": row.get("state"),
                    "wait_event_type": row.get("wait_event_type"),
                    "wait_event": row.get("wait_event"),
                    "activity_status": (backend.get("activity") or {}).get("status"),
                }
            )
            if row.get("wait_event_type") == wait_event_type and row.get("wait_event") == wait_event:
                return {
                    "status": "observed",
                    "pid": pid,
                    "wait_event_type": wait_event_type,
                    "wait_event": wait_event,
                    "monotonic_ns": snapshot["monotonic_ns"],
                    "samples": samples,
                    "backend": backend,
                }
            deadline.sleep_interval(self.sample_interval_ms / 1000.0)
        return structured_missing(
            "database-visible wait-event barrier deadline expired",
            pid=pid,
            wait_event_type=wait_event_type,
            wait_event=wait_event,
            samples=samples,
        )

    # ------------------------------------------------------------- windows
    @staticmethod
    def _edges_from_snapshot(
        snapshot: dict[str, Any],
        *,
        waiter_pids: Sequence[int],
        holder_pids: Sequence[int],
        accepted_blockers: Mapping[int, Sequence[int]] | None,
    ) -> dict[str, Any]:
        edges: dict[str, Any] = {}
        for pid in waiter_pids:
            backend = snapshot.get("backends", {}).get(str(pid))
            blocking = backend["blocking_pids"] if backend else []
            allowed = set(int(item) for item in (accepted_blockers.get(pid) if accepted_blockers and pid in accepted_blockers else holder_pids))
            matched = sorted(set(blocking) & allowed)
            edges[str(pid)] = {
                "waiter_pid": pid,
                "blocking_pids": blocking,
                "expected_holder_pids": sorted(allowed),
                "holder_intersection": matched,
                "holder_edge_observed": bool(matched),
            }
        return edges

    def sample_once(
        self,
        *,
        waiter_pids: Sequence[int],
        holder_pids: Sequence[int],
        target: TargetSpec | None = None,
        targets: Sequence[TargetSpec] = (),
        sample_index: int = 0,
        phase_provider: Callable[[], Mapping[str, Any]] | None = None,
        accepted_blockers: Mapping[int, Sequence[int]] | None = None,
        include_target_coordinates: bool = True,
    ) -> dict[str, Any]:
        """One snapshot shaped like the earlier multi-probe sample (waiters /
        holders / edges / target_coordinates) but taken with ONE statement."""
        watch = list(targets) + ([target] if target is not None else [])
        snapshot = self.snapshot(pids=list(waiter_pids) + list(holder_pids), targets=watch if include_target_coordinates else (), sample_index=sample_index, phase_provider=phase_provider)
        backends = snapshot.get("backends", {})
        waiters = {str(pid): backends.get(str(pid)) for pid in waiter_pids}
        holders = {str(pid): backends.get(str(pid)) for pid in holder_pids}
        edges = self._edges_from_snapshot(snapshot, waiter_pids=waiter_pids, holder_pids=holder_pids, accepted_blockers=accepted_blockers)
        rows = (snapshot.get("watch_rows") or {}).get("rows") if isinstance(snapshot.get("watch_rows"), dict) else None
        target_row = None
        if target is not None and isinstance(rows, list):
            for row in rows:
                if row.get("label") == _target_label(target):
                    target_row = row
        snapshot.update(
            {
                "waiters": waiters,
                "holders": holders,
                "edges": edges,
                "target": None if target is None else target.as_dict(),
                "target_coordinates": target_row,
            }
        )
        return snapshot

    def sample_until_edges(
        self,
        *,
        waiter_pids: Sequence[int],
        holder_pids: Sequence[int],
        target: TargetSpec | None = None,
        targets: Sequence[TargetSpec] = (),
        deadline: MonotonicDeadline,
        require_all_waiters: bool = True,
        post_edge_samples: int = 2,
        phase_provider: Callable[[], Mapping[str, Any]] | None = None,
        accepted_blockers: Mapping[int, Sequence[int]] | None = None,
    ) -> dict[str, Any]:
        """Sample until required waiter->holder edges are seen or the monotonic
        deadline expires.  Every sample is kept; nothing is inferred from time."""
        required = set(int(pid) for pid in waiter_pids) if require_all_waiters else set()
        seen: set[int] = set()
        first_edge: dict[str, Any] = {}
        samples: list[dict[str, Any]] = []
        post_edge_count = 0
        termination_reason = "deadline_exceeded"
        sample_index = 0
        while not deadline.expired() or sample_index == 0:
            sample = self.sample_once(
                waiter_pids=waiter_pids,
                holder_pids=holder_pids,
                target=target,
                targets=targets,
                sample_index=sample_index,
                phase_provider=phase_provider,
                accepted_blockers=accepted_blockers,
            )
            sample_index += 1
            samples.append(sample)
            current_seen: set[int] = set()
            for waiter_key, edge in sample["edges"].items():
                if edge.get("holder_edge_observed"):
                    pid = int(waiter_key)
                    current_seen.add(pid)
                    first_edge.setdefault(str(pid), {"sample_index": sample["sample_index"], "monotonic_ns": sample["monotonic_ns"]})
            seen.update(current_seen)
            requirement_met = seen.issuperset(required) if require_all_waiters else bool(seen)
            if requirement_met:
                post_edge_count += 1
                if post_edge_count >= post_edge_samples:
                    termination_reason = "required_edges_observed"
                    break
            if deadline.expired():
                break
            deadline.sleep_interval(self.sample_interval_ms / 1000.0)
        return {
            "samples": samples,
            "sample_count": len(samples),
            "termination_reason": termination_reason,
            "waiter_pids": sorted(int(pid) for pid in waiter_pids),
            "holder_pids": sorted(int(pid) for pid in holder_pids),
            "required_waiters": sorted(required) if require_all_waiters else sorted(int(pid) for pid in waiter_pids),
            "waiters_with_any_holder_edge": sorted(seen),
            "first_edge": first_edge,
            "all_required_edges_seen": (seen.issuperset(required) if require_all_waiters else bool(seen)),
            "require_all_waiters": require_all_waiters,
            "accepted_blockers": {str(pid): sorted(int(x) for x in pids) for pid, pids in (accepted_blockers or {}).items()},
        }

    # ----------------------------------------------------------- projections
    def projection(self, relation: str, *, where_sql: str = "TRUE", order_sql: str | None = None) -> dict[str, Any]:
        """Stable ordered JSON projection of committed rows (observer's own
        READ COMMITTED snapshot; never the writer's transaction snapshot)."""
        if relation not in {target_relation for target_relation, _order in _PROJECTION_RELATIONS.values()}:
            raise ValueError(f"relation {relation!r} is not a W4 projection target")
        sql = (
            "SELECT coalesce(jsonb_agg(to_jsonb(r)), '[]'::jsonb)::text FROM ("
            f"SELECT * FROM {relation} WHERE {where_sql}"
            + (f" ORDER BY {order_sql}" if order_sql else "")
            + ") r"
        )
        value, facts = self._json_probe(self.observer, sql)
        if not isinstance(value, list):
            return {"status": "missing", "reason": "projection query failed", "query": facts}
        rows = normalize_json(value)
        return {"status": "observed", "rows": rows, "row_count": len(rows), "digest": projection_digest(rows), "query": facts}

    def sequence_state(self) -> dict[str, Any]:
        value, facts = self._json_probe(self.observer, "SELECT jsonb_build_object('last_value', last_value::text, 'is_called', is_called)::text FROM w4spike.inverse_seq")
        if not isinstance(value, dict):
            return {"status": "missing", "reason": "inverse_seq state unreadable", "query": facts}
        return {"status": "observed", **normalize_json(value)}


_PROJECTION_RELATIONS: dict[str, tuple[str, str]] = {
    # name -> (relation, ordered pk columns)
    "cordis_authority": ("w4spike.cordis_authority", "authority_scope"),
    "fiber_registry": ("w4spike.fiber_registry", "fiber_id"),
    "episode": ("w4spike.episode", "fiber_id, episode_id"),
    "effect_target": ("w4spike.effect_target", "target_key"),
    "effect_journal": ("w4spike.effect_journal", "fiber_id, episode_id, program_order, effect_id, effect_version"),
    "inverse_ledger": ("w4spike.inverse_ledger", "fiber_id, episode_id, seq"),
    "lifecycle_progress": ("w4spike.lifecycle_progress", "fiber_id, episode_id, progress_index"),
    "receipt_journal": ("w4spike.receipt_journal", "fiber_id, episode_id, receipt_id"),
    "acquire_intent": ("w4spike.acquire_intent", "fiber_id, episode_id, execution_id, attempt"),
    "compensation_intent": ("w4spike.compensation_intent", "fiber_id, episode_id, execution_id, attempt"),
}


def projection_sql_filters(**keys: Any) -> str:
    return " AND ".join(f"{name} = {sql_literal(value)}" for name, value in keys.items()) or "TRUE"


def project(sampler: WaitEdgeSampler, name: str, **keys: Any) -> dict[str, Any]:
    """``project(sampler, "fiber_registry", fiber_id="f")`` -> rows/digest."""
    relation, order = _PROJECTION_RELATIONS[name]
    return sampler.projection(relation, where_sql=projection_sql_filters(**keys), order_sql=order)


def project_episode(sampler: WaitEdgeSampler, fiber_id: str, episode_id: str) -> dict[str, Any]:
    """All committed rows that a W4 outcome for one episode may touch."""
    out: dict[str, Any] = {}
    for name in ("episode", "inverse_ledger", "lifecycle_progress", "receipt_journal", "effect_journal", "acquire_intent", "compensation_intent"):
        out[name] = project(sampler, name, fiber_id=fiber_id, episode_id=episode_id)
    return out


def projection_digests(projection: Mapping[str, Any]) -> dict[str, str | None]:
    return {name: (value.get("digest") if isinstance(value, dict) else None) for name, value in projection.items()}


def diff_projections(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    """Row-level committed delta between two projections (by canonical JSON)."""
    deltas: dict[str, Any] = {}
    for name in sorted(set(before) | set(after)):
        before_rows = (before.get(name) or {}).get("rows") or []
        after_rows = (after.get(name) or {}).get("rows") or []
        before_keys = [canonical_json(row) for row in before_rows]
        after_keys = [canonical_json(row) for row in after_rows]
        before_set, after_set = set(before_keys), set(after_keys)
        deltas[name] = {
            "before_count": len(before_rows),
            "after_count": len(after_rows),
            "added": [json.loads(key) for key in after_keys if key not in before_set],
            "removed": [json.loads(key) for key in before_keys if key not in after_set],
        }
    return deltas


class Timeline:
    """Monotonic + wall-clock ordered events for one schedule iteration."""

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def event(self, kind: str, **facts: Any) -> dict[str, Any]:
        entry = {"kind": kind, "monotonic_ns": time.monotonic_ns(), "at": utc_now(), **facts}
        self.events.append(entry)
        return entry

    def to_list(self) -> list[dict[str, Any]]:
        return list(self.events)


# ---------------------------------------------------------------------------
# Attribution
# ---------------------------------------------------------------------------


def _lock_rows(lock_probe: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(lock_probe, Mapping):
        return []
    rows = lock_probe.get("rows")
    if lock_probe.get("status") == "observed" and isinstance(rows, list):
        return [row for row in rows if isinstance(row, dict)]
    return []


def _coordinate(row: Mapping[str, Any] | None) -> tuple[str, int, int] | None:
    try:
        return str(row.get("relation_oid")), int(row.get("page")), int(row.get("tuple"))
    except (TypeError, ValueError, AttributeError):
        return None


def _coordinate_set(bracket: Mapping[str, Any] | None) -> set[tuple[str, int, int]]:
    """Coordinates observed in a bracket (single-target or multi-row shape)."""
    if not isinstance(bracket, Mapping):
        return set()
    out: set[tuple[str, int, int]] = set()
    rows = bracket.get("rows")
    if isinstance(rows, Mapping):
        for row in rows.values():
            if isinstance(row, Mapping) and row.get("status") == "observed":
                coordinate = _coordinate(row)
                if coordinate:
                    out.add(coordinate)
    elif bracket.get("status") == "observed":
        coordinate = _coordinate(bracket)
        if coordinate:
            out.add(coordinate)
    return out


def _bracket_observed(bracket: Mapping[str, Any] | None) -> bool:
    if not isinstance(bracket, Mapping):
        return False
    rows = bracket.get("rows")
    if isinstance(rows, Mapping):
        return any(isinstance(row, Mapping) and row.get("status") == "observed" for row in rows.values())
    return bracket.get("status") == "observed"


def _xmax_set(bracket: Mapping[str, Any] | None) -> set[str]:
    if not isinstance(bracket, Mapping):
        return set()
    rows = bracket.get("rows")
    if isinstance(rows, Mapping):
        return {str(row.get("xmax")) for row in rows.values() if isinstance(row, Mapping) and row.get("status") == "observed"}
    return {str(bracket.get("xmax"))} if bracket.get("status") == "observed" else set()


def analyze_wait_edges(
    window: Mapping[str, Any],
    *,
    target: TargetSpec,
    before_coordinates: Mapping[str, Any] | None,
    after_coordinates: Mapping[str, Any] | None,
    holder_release_outcome: Mapping[str, Any] | None,
    holder_backend_xid: str | None = None,
) -> dict[str, Any]:
    """Classify row-edge attribution without overstating PostgreSQL visibility.

    ``visible_tuple_lock``: a waiter ``pg_locks`` row with ``locktype='tuple'``
    (granted OR waiting) whose relation/page/tuple equals the target row's
    bracketed ctid.  ``controlled_single_row_xact_wait``: no such row, but the
    waiter shows a transactionid lock wait or Lock/transactionid|tuple|tuplelock
    wait event, the before/after brackets are observed, the schedule declares a
    single conflicting key and the holder bracket shows the holder locked the
    row.  Otherwise ``missing`` with the unmet requirements listed.
    """
    samples = window.get("samples", []) if isinstance(window.get("samples"), list) else []
    coordinate_set = _coordinate_set(before_coordinates) | _coordinate_set(after_coordinates)
    before_observed = _bracket_observed(before_coordinates)
    after_observed = _bracket_observed(after_coordinates)
    after_xmax = _xmax_set(after_coordinates) - {"0", "None"}
    holder_pids = {int(pid) for pid in window.get("holder_pids", [])} if isinstance(window.get("holder_pids"), list) else set()

    edge_observations: list[dict[str, Any]] = []
    tuple_hits: list[dict[str, Any]] = []
    tuple_candidates: list[dict[str, Any]] = []
    xact_evidence: list[dict[str, Any]] = []
    per_waiter: dict[str, Any] = {}
    waiter_query_bindings: dict[str, Any] = {}

    for sample in samples:
        if not isinstance(sample, Mapping):
            continue
        sample_index = sample.get("sample_index")
        edges = sample.get("edges", {}) if isinstance(sample.get("edges"), Mapping) else {}
        waiters = sample.get("waiters", {}) if isinstance(sample.get("waiters"), Mapping) else {}
        for waiter_key, edge in edges.items():
            if not isinstance(edge, Mapping) or not edge.get("holder_edge_observed"):
                continue
            waiter_pid = edge.get("waiter_pid")
            holders_hit = edge.get("holder_intersection", [])
            edge_observations.append(
                {
                    "sample_index": sample_index,
                    "monotonic_ns": sample.get("monotonic_ns"),
                    "waiter_pid": waiter_pid,
                    "blocking_pids": edge.get("blocking_pids"),
                    "holder_intersection": holders_hit,
                }
            )
            waiter_probe = waiters.get(waiter_key, {}) if isinstance(waiters.get(waiter_key), Mapping) else {}
            waiter_locks = _lock_rows(waiter_probe.get("locks", {}))
            waiter_activity = waiter_probe.get("activity", {})
            waiter_row = waiter_activity.get("row", {}) if isinstance(waiter_activity, Mapping) else {}
            slot = per_waiter.setdefault(
                str(waiter_pid),
                {
                    "waiter_pid": waiter_pid,
                    "edge_samples": 0,
                    "tuple_hits": 0,
                    "xact_wait_evidence": 0,
                    "wait_events": [],
                    "blocking_pids_union": set(),
                    "holder_intersection_union": set(),
                    "first_edge_sample_index": None,
                },
            )
            slot["edge_samples"] += 1
            slot["first_edge_sample_index"] = slot["first_edge_sample_index"] if slot["first_edge_sample_index"] is not None else sample_index
            slot["blocking_pids_union"].update(int(pid) for pid in edge.get("blocking_pids", []))
            slot["holder_intersection_union"].update(int(pid) for pid in holders_hit)
            wait_event_pair = (waiter_row.get("wait_event_type"), waiter_row.get("wait_event"))
            if wait_event_pair not in slot["wait_events"]:
                slot["wait_events"].append(wait_event_pair)
            for lock in waiter_locks:
                locktype = lock.get("locktype")
                # PostgreSQL exposes the waiter's tuple lock as a not-yet-granted
                # pg_locks row.  A granted tuple row is not evidence that this
                # backend is currently waiting for the target row, so it must
                # not be upgraded into direct tuple-lock visibility.
                if locktype == "tuple" and lock.get("granted") is False:
                    coordinate = _coordinate(lock)
                    candidate = {
                        "sample_index": sample_index,
                        "waiter_pid": waiter_pid,
                        "lock": lock,
                        "coordinate": coordinate,
                        "granted": lock.get("granted"),
                        "target_coordinate_match": coordinate in coordinate_set if coordinate else False,
                    }
                    tuple_candidates.append(candidate)
                    if coordinate is not None and coordinate in coordinate_set:
                        tuple_hits.append(candidate)
                        slot["tuple_hits"] += 1
                if locktype == "transactionid" and lock.get("granted") is False:
                    xact_evidence.append(
                        {
                            "sample_index": sample_index,
                            "waiter_pid": waiter_pid,
                            "kind": "transactionid_lock_row",
                            "transactionid": lock.get("transactionid"),
                            "waiter_lock": lock,
                        }
                    )
                    slot["xact_wait_evidence"] += 1
            if waiter_row.get("wait_event_type") == "Lock" and waiter_row.get("wait_event") in {"transactionid", "tuple", "tuplelock"}:
                xact_evidence.append(
                    {
                        "sample_index": sample_index,
                        "waiter_pid": waiter_pid,
                        "kind": "activity_lock_wait_event",
                        "wait_event": waiter_row.get("wait_event"),
                        "wait_event_type": waiter_row.get("wait_event_type"),
                    }
                )
                slot["xact_wait_evidence"] += 1

    for key, slot in per_waiter.items():
        slot["blocking_pids_union"] = sorted(slot["blocking_pids_union"])
        slot["holder_intersection_union"] = sorted(slot["holder_intersection_union"])
        slot["attribution"] = "visible_tuple_lock" if slot["tuple_hits"] else ("xact_wait_only" if slot["xact_wait_evidence"] else "none")

    edge_observed = bool(edge_observations)
    visible_tuple = bool(tuple_hits)
    xact_wait_evidence = bool(xact_evidence)
    bracketed_coordinates = before_observed and after_observed
    controlled_shape = bool(target.controlled_single_conflicting_key)
    fixture_probe_bound = bool(target.independent_fixture_probe_bound)
    holder_locked_target_row = bool(holder_backend_xid) and holder_backend_xid in after_xmax

    if visible_tuple:
        attribution = "visible_tuple_lock"
        attribution_status = "observed"
        attribution_reason = "waiter tuple lock coordinates match bracketed target relation/page/tuple"
    elif edge_observed and controlled_shape and fixture_probe_bound and xact_wait_evidence and bracketed_coordinates and holder_locked_target_row:
        attribution = "controlled_single_row_xact_wait"
        attribution_status = "observed"
        attribution_reason = (
            "pg_blocking_pids edge plus controlled single-row schedule, independent fixture-probe binding, "
            "transactionid/Lock wait evidence and bracketed ctid"
        )
    else:
        attribution = "missing"
        attribution_status = "missing"
        missing_requirements = []
        if not edge_observed:
            missing_requirements.append("pg_blocking_pids holder edge not observed")
        if not controlled_shape:
            missing_requirements.append("schedule is not declared controlled-single-conflicting-key")
        if not fixture_probe_bound:
            missing_requirements.append("independent fixture-probe/controlled-schedule binding absent")
        if not xact_wait_evidence:
            missing_requirements.append("transactionid/tuple lock wait evidence not observed")
        if not bracketed_coordinates:
            missing_requirements.append("before/after ctid coordinates not both observed")
        if not holder_locked_target_row:
            missing_requirements.append("holder backend_xid not visible in target row xmax after the holder armed")
        attribution_reason = "; ".join(missing_requirements) or "tuple coordinates were not directly visible"

    return {
        "status": "observed" if edge_observed else "missing",
        "edge_observed": edge_observed,
        "edge_observation_count": len(edge_observations),
        "edge_observations": edge_observations,
        "attribution": attribution,
        "attribution_status": attribution_status,
        "attribution_reason": attribution_reason,
        "visible_tuple_lock_samples": tuple_hits,
        "tuple_lock_candidates": tuple_candidates,
        "xact_wait_evidence": xact_evidence,
        "per_waiter": per_waiter,
        "independent_fixture_probe_bound": fixture_probe_bound,
        "holder_backend_xid": holder_backend_xid,
        "holder_locked_target_row": holder_locked_target_row,
        "holder_xmax_seen_after_lock": sorted(after_xmax),
        "target_coordinate_bracket": {
            "before_observed": before_observed,
            "after_observed": after_observed,
            "before": before_coordinates,
            "after": after_coordinates,
        },
        "holder_release_outcome": holder_release_outcome,
        "honesty_note": (
            "pg_blocking_pids proves blocker PID but not row/mode; controlled_single_row_xact_wait "
            "is not direct tuple-lock visibility"
        ),
    }


# ---------------------------------------------------------------------------
# Schedule drivers
# ---------------------------------------------------------------------------


class InvalidTiming(HarnessError):
    """The holder never formed the target lock, so no edge could exist this
    round (the only legitimate ``invalid_timing`` reason)."""


class InfrastructureOrderingError(HarnessError):
    """Authority queue ordering required by the inverse schedule was not proven."""

    def __init__(
        self,
        reason: str,
        *,
        stage: str,
        authority_ordering: Mapping[str, Any] | None = None,
        coordinate: Mapping[str, Any] | None = None,
        a_pid: int | None = None,
        b_pid: int | None = None,
        p_pid: int | None = None,
        a_xid: str | None = None,
        deadline_remaining_s: float | None = None,
        **details: Any,
    ) -> None:
        super().__init__(reason)
        self.details = {
            "reason": reason,
            "stage": stage,
            "authority_ordering": dict(authority_ordering or {}),
            "coordinate": dict(coordinate or {}) if coordinate is not None else None,
            "a_pid": a_pid,
            "b_pid": b_pid,
            "p_pid": p_pid,
            "a_xid": a_xid,
            "deadline_remaining_s": deadline_remaining_s,
            **details,
        }


class ScheduleFailure(HarnessError):
    """Infrastructure/observation failure inside a schedule (never a verdict)."""

    def __init__(self, reason: str, **details: Any) -> None:
        super().__init__(reason)
        self.details = {"reason": reason, **details}


@dataclass
class ScheduleSpec:
    name: str
    case_id: str
    releases: tuple[str, ...]
    lock_tiers: tuple[str, ...]
    status: str = "implemented"
    default_valid_iterations: int = 10
    plan_ref: str = ""
    notes: str = ""
    missing_reason: str = ""


SCHEDULES: dict[str, ScheduleSpec] = {
    "authority-reread": ScheduleSpec(
        "authority-reread", "W4-02", ("commit", "rollback"), ("authority",), plan_ref="§7.3 row 1",
        notes="A locks authority and changes the fiber target; B (post-lock expectation) and C (stale expectation) wait on A.",
    ),
    "invalid-root": ScheduleSpec(
        "invalid-root", "W4-02", ("not-applicable",), ("authority",), default_valid_iterations=1, plan_ref="§7.3 row 2",
        notes="Deterministic probes: same-transaction second root through the same and a different entrypoint, caller-preheld backend-scoped root marker, wrong isolation, unauthorized roles, direct lock/DML/nextval attempts.",
    ),
    "unloading-transition-matrix": ScheduleSpec(
        "unloading-transition-matrix", "W4-02", ("not-applicable",), ("episode",), default_valid_iterations=1, plan_ref="§7.3 row 3",
        notes="Deterministic state matrix for w4ep_transition_unloading; states without a frozen fixture writer are built by labelled bootstrap setup DML.",
    ),
    "inverse-consumers": ScheduleSpec(
        "inverse-consumers", "W4-03", ("commit", "rollback"), ("authority",), plan_ref="§7.3 row 9 / §9 W4-03",
        notes="B and C race for the same head inverse; the loser's waiting edge is recorded before the winner is released.",
    ),
    "inverse-error-lock-retention": ScheduleSpec(
        "inverse-error-lock-retention", "W4-03", ("commit", "rollback"), ("authority",), plan_ref="§7.3 row 10",
        notes="A writes inverse_failed (forced ordinary error) and holds the authority lock through the postfailure delay; B waits on A until A commits/rolls back.",
    ),
    "consumer-episode-share": ScheduleSpec(
        "consumer-episode-share", "W4-02", ("commit", "rollback"), ("episode_share",), plan_ref="§7.3 row 5",
        notes="Forward writer holds episode FOR SHARE; fixture FOR SHARE probe is compatible, fixture FOR UPDATE probe waits on the exact episode row.",
    ),
    "canonical-key-order": ScheduleSpec(
        "canonical-key-order", "W4-02", ("commit", "rollback"), ("target_key_ascending", "episode_share"), plan_ref="§7.3 row 6",
        notes="Out-of-order batch; fixture probes hold the low and high key; first edge must be the low key and the high key only after the low key is released.",
    ),
    "lower-tier-lock-probes": ScheduleSpec(
        "lower-tier-lock-probes", "W4-02", ("commit", "rollback"), tuple(LOCK_TIER_PROBE_KIND), plan_ref="§7.3 row 8",
        notes="One probe-held waiting edge per manifest (entrypoint, lock_tier) pair; see required_lock_tier_coverage().",
    ),
    "append-vs-seal": ScheduleSpec(
        "append-vs-seal", "W4-02", ("commit", "rollback"), ("episode_share", "episode"), status="implemented", plan_ref="§7.3 row 7",
        notes="Real runtime append-holder -> transition_unloading drain -> seal causal chain in COMMIT/ROLLBACK, plus the reverse seal-holder episode-row race; no literal successful holder/seal overlap is fabricated.",
    ),
    "intent-vs-seal": ScheduleSpec(
        "intent-vs-seal", "W4-02", ("commit", "rollback"), ("authority", "episode"), status="implemented", plan_ref="§7.3 row 7",
        notes="Runtime PLANNED holder -> transition_unloading drain -> seal scan causal chain, fixture-labelled four-state scan matrix, real reverse episode lock race, and post-seal compensation facts.",
    ),
    "valid-concurrent-roots": ScheduleSpec(
        "valid-concurrent-roots", "W4-02", ("commit", "rollback"), ("episode_share",), status="implemented", plan_ref="Oracle adjudication 2026-12-05 backend-scoped root marker",
        notes="Two distinct backend-scoped legal runtime roots on one episode; neither may be rejected as INVALID_ROOT merely because the other backend holds its own root marker.",
    ),
}


@dataclass
class ScheduleRun:
    """Per-iteration bookkeeping shared by all schedule drivers."""

    name: str
    harness: W4ConcurrencyHarness
    timeline: Timeline = field(default_factory=Timeline)
    steps: dict[str, StepRecord] = field(default_factory=dict)
    setup_counter: int = 0

    def unique_label(self, base: str) -> str:
        self.setup_counter += 1
        return f"{base}-{self.setup_counter}"

    def event(self, kind: str, **facts: Any) -> dict[str, Any]:
        return self.timeline.event(kind, **facts)

    @property
    def timing(self) -> TimingPolicy:
        return self.harness.timing

    def deadline(self, seconds: float) -> MonotonicDeadline:
        return MonotonicDeadline(seconds)

    def keep(self, record: StepRecord) -> StepRecord:
        self.steps[f"{record.actor}.{record.label}"] = record
        return record

    def actor(self, name: str) -> ActorDriver:
        return self.harness.actor(name)

    def phases(self) -> dict[str, Any]:
        return {name: driver.phase() for name, driver in self._actors().items()}

    def _actors(self) -> dict[str, ActorDriver]:
        with self.harness._lock:  # noqa: SLF001 - driver is part of the harness
            return dict(self.harness._actors)

    def run_step(self, actor: ActorDriver, label: str, sql: str, *, kind: str = "execute", timeout_s: float | None = None) -> StepRecord:
        record = self.keep(actor.run_sync(label, sql, kind=kind, timeout_seconds=timeout_s or self.timing.step_timeout_s))
        self.event("step", actor=actor.name, label=label, outcome=record.outcome(), sqlstate=record.sqlstate(), ok=bool((record.result or {}).get("result_ok")))
        return record

    def run_call(self, actor: ActorDriver, label: str, call: EntrypointInvocation, *, timeout_s: float | None = None) -> StepRecord:
        return self.run_step(actor, label, call.sql(), kind="entrypoint_call", timeout_s=timeout_s)

    def run_atomic_call(self, actor: ActorDriver, base_label: str, call: EntrypointInvocation, *, timeout_s: float | None = None) -> StepRecord:
        """Run one setup/probe entrypoint inside explicit harness-controlled
        BEGIN/COMMIT and return the entrypoint step record."""
        label = self.unique_label(base_label)
        self.begin(actor, label + "-begin")
        record = self.run_call(actor, label, call, timeout_s=timeout_s)
        self.commit(actor, label + "-commit")
        return record

    def begin(self, actor: ActorDriver, label: str, isolation: str = "read committed") -> StepRecord:
        record = self.keep(actor.run_sync(label, f"BEGIN ISOLATION LEVEL {ISOLATION_SQL[isolation.lower()]}", kind="begin", timeout_seconds=self.timing.step_timeout_s))
        if not (record.result or {}).get("result_ok"):
            raise ScheduleFailure("BEGIN failed", actor=actor.name, sqlstate=record.sqlstate())
        return record

    def release(self, actor: ActorDriver, label: str, release: str, *, wait: bool = True) -> StepRecord:
        normalized = validate_release(release)
        actor.release(label, normalized)
        if not wait:
            record = actor.record(label)
            if record is not None:
                self.keep(record)
            return record  # type: ignore[return-value]
        record = self.keep(actor.wait_result(label, timeout_seconds=self.timing.step_timeout_s))
        self.event("release", actor=actor.name, release=normalized, ok=bool((record.result or {}).get("result_ok")), sqlstate=record.sqlstate())
        if not (record.result or {}).get("result_ok"):
            raise ScheduleFailure("COMMIT/ROLLBACK failed", actor=actor.name, release=normalized, sqlstate=record.sqlstate())
        return record

    def commit(self, actor: ActorDriver, label: str) -> StepRecord:
        return self.release(actor, label, "commit")

    def rollback(self, actor: ActorDriver, label: str) -> StepRecord:
        return self.release(actor, label, "rollback")

    def arm_holder(self, actor: ActorDriver, label: str, call: EntrypointInvocation) -> tuple[StepRecord, dict[str, Any]]:
        """Run the holder's entrypoint synchronously and require that it
        returned inside an open transaction (holder-armed barrier)."""
        actor.call(label, call)
        record = self.keep(actor.wait_result(label, timeout_seconds=self.timing.result_timeout_s))
        result_ok = bool((record.result or {}).get("result_ok"))
        payload = record.returned_json()
        outcome = record.outcome()
        in_open_tx = record.transaction_status_after == "PQTRANS_INTRANS"
        self.event("holder_armed", actor=actor.name, label=label, outcome=outcome, result_ok=result_ok, transaction_status=record.transaction_status_after)
        if not result_ok or not isinstance(payload, dict):
            raise InvalidTiming(
                "holder entrypoint did not form the target lock",
                actor=actor.name,
                label=label,
                sqlstate=record.sqlstate(),
                error=record.error,
            )
        if not in_open_tx or not is_success_outcome(outcome, self.harness.outcomes):
            raise ScheduleFailure(
                "holder entrypoint returned without an open transaction or without a success outcome",
                outcome=outcome,
                transaction_status=record.transaction_status_after,
            )
        return record, payload

    def dispatch_waiter(self, actor: ActorDriver, label: str, call: EntrypointInvocation | str) -> int:
        sql = call.sql() if isinstance(call, EntrypointInvocation) else str(call)
        actor.execute(label, sql, kind="dispatch" if isinstance(call, str) else "entrypoint_call")
        dispatched_ns = actor.wait_dispatched(label, timeout_seconds=self.timing.dispatched_timeout_s)
        self.event("waiter_dispatched", actor=actor.name, label=label)
        return dispatched_ns

    def finish(self, actor: ActorDriver, label: str, *, sql_binding: str | None = None) -> tuple[StepRecord, dict[str, Any] | None]:
        record = self.keep(actor.wait_result(label, timeout_seconds=self.timing.result_timeout_s))
        self.event(
            "actor_finished",
            actor=actor.name,
            label=label,
            outcome=record.outcome(),
            sqlstate=record.sqlstate(),
            ok=bool((record.result or {}).get("result_ok")),
        )
        return record, record.returned_json()

    def envelope(self, extra: dict[str, Any]) -> dict[str, Any]:
        close_report = self.harness.close()
        return {
            "schema_version": SCHEDULE_RESULT_SCHEMA_VERSION,
            "api_version": API_VERSION,
            "authorization_boundary": AUTHORIZATION_BOUNDARY,
            "schedule": self.name,
            "case_id": SCHEDULES[self.name].case_id,
            "actors": self.actor_reports(),
            "timeline": self.timeline.to_list(),
            "steps": {key: record.to_dict() for key, record in sorted(self.steps.items())},
            "actor_close": close_report,
            **extra,
        }

    def steps_key(self, name: str) -> list[str]:
        return [key for key in self.steps if key.startswith(name + ".")]

    def actor_reports(self) -> dict[str, Any]:
        return {name: driver.report() for name, driver in self._actors().items()}

    def sampler(self) -> WaitEdgeSampler:
        return WaitEdgeSampler(self.harness.bootstrap_observer(), sample_interval_ms=self.timing.sample_interval_ms)


def _pid(actor: ActorDriver) -> int:
    return actor.backend_pid


def _backend_xid(snapshot: dict[str, Any], pid: int) -> str | None:
    backend = snapshot.get("backends", {}).get(str(pid), {})
    row = (backend.get("activity") or {}).get("row") or {}
    value = row.get("backend_xid")
    return str(value) if value not in (None, "") else None


def _holder_facts(sampler: WaitEdgeSampler, holder: ActorDriver, waiters: Sequence[ActorDriver], targets: Sequence[TargetSpec], run: ScheduleRun) -> tuple[dict[str, Any], str | None]:
    snapshot = sampler.snapshot(pids=[_pid(holder)] + [_pid(w) for w in waiters], targets=targets)
    run.event("holder_snapshot", holder=holder.name, backends=sorted(snapshot.get("backends", {})))
    return snapshot, _backend_xid(snapshot, _pid(holder))


def _waiter_summary(record: StepRecord, payload: dict[str, Any] | None, binding: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "outcome": record.outcome(),
        "sqlstate": record.sqlstate(),
        "result_ok": bool((record.result or {}).get("result_ok")),
        "returned_json": normalize_json(payload),
        "dispatched_monotonic_ns": record.dispatched_monotonic_ns,
        "finished_monotonic_ns": record.finished_monotonic_ns,
        "transaction_status_after": record.transaction_status_after,
        "sql_sha256": record.sql_sha256,
        "query_binding": binding,
    }


def _finish_first_available(
    run: ScheduleRun,
    actors: Sequence[ActorDriver],
    label_for: Callable[[ActorDriver], str],
    *,
    timeout_s: float,
) -> tuple[ActorDriver, StepRecord, dict[str, Any] | None]:
    """Wait for whichever already-dispatched waiter finishes first.

    Runtime entrypoints deliberately return while their harness transaction is
    still open.  Even an ``IDENTITY_CONFLICT`` return can therefore continue to
    hold the row lock until the harness releases that actor.  Polling for the
    first completion and releasing that actor before waiting for the others is
    required schedule control; it is not a wall-clock guess.
    """
    deadline = run.deadline(timeout_s)
    while not deadline.expired():
        for actor in actors:
            label = label_for(actor)
            record = actor.record(label)
            if record is not None:
                run.keep(record)
                run.event(
                    "actor_finished",
                    actor=actor.name,
                    label=label,
                    outcome=record.outcome(),
                    sqlstate=record.sqlstate(),
                    ok=bool((record.result or {}).get("result_ok")),
                    completion_order="first_available",
                )
                return actor, record, record.returned_json()
        deadline.sleep_interval(0.005)
    names = ", ".join(f"{actor.name}.{label_for(actor)}" for actor in actors)
    raise ScheduleFailure("timed out waiting for any waiter entrypoint to return", waiters=names)


def _binding_for(window: dict[str, Any], pid: int, sql: str) -> dict[str, Any] | None:
    """Query-digest binding of the first edge sample that showed the waiter."""
    for sample in window.get("samples", []):
        backend = (sample.get("waiters") or {}).get(str(pid))
        edge = (sample.get("edges") or {}).get(str(pid), {})
        if backend and edge.get("holder_edge_observed"):
            return WaitEdgeSampler.bind_query(backend, sql)
    return None


def _causality(edge_monotonic_ns: int | None, release_submitted_ns: int, release_finished_ns: int, waiter_finished_ns: int | None) -> dict[str, Any]:
    return {
        "edge_observed_monotonic_ns": edge_monotonic_ns,
        "release_submitted_monotonic_ns": release_submitted_ns,
        "release_finished_monotonic_ns": release_finished_ns,
        "waiter_finished_monotonic_ns": waiter_finished_ns,
        "edge_before_release": edge_monotonic_ns is not None and edge_monotonic_ns < release_submitted_ns,
        "waiter_finished_after_edge": waiter_finished_ns is not None and edge_monotonic_ns is not None and waiter_finished_ns > edge_monotonic_ns,
        "waiter_finished_after_release_submitted": waiter_finished_ns is not None and waiter_finished_ns > release_submitted_ns,
    }


def _edge_gone(sampler: WaitEdgeSampler, waiter_pid: int) -> dict[str, Any]:
    snapshot = sampler.snapshot(pids=[waiter_pid])
    backend = snapshot.get("backends", {}).get(str(waiter_pid), {})
    row = (backend.get("activity") or {}).get("row") or {}
    return {
        "monotonic_ns": snapshot["monotonic_ns"],
        "blocking_pids": backend.get("blocking_pids"),
        "state": row.get("state"),
        "wait_event_type": row.get("wait_event_type"),
        "wait_event": row.get("wait_event"),
        "edge_gone": not backend.get("blocking_pids"),
    }


def _phase_provider(run: ScheduleRun) -> Callable[[], Mapping[str, Any]]:
    return run.phases


def _coordinate_component(value: Any) -> str | None:
    """Normalize a relation/page/tuple component as a decimal string."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    text = str(value)
    if re.fullmatch(r"\d+", text):
        return str(int(text))
    return None


def _normalize_coordinate(coordinate: Mapping[str, Any] | None) -> dict[str, str] | None:
    if not isinstance(coordinate, Mapping):
        return None
    relation_oid = _coordinate_component(coordinate.get("relation_oid"))
    page = _coordinate_component(coordinate.get("page"))
    tuple_no = _coordinate_component(coordinate.get("tuple"))
    ctid = coordinate.get("ctid")
    parsed = parse_ctid(ctid if isinstance(ctid, str) else None)
    if parsed is not None:
        ctid_page, ctid_tuple = str(parsed[0]), str(parsed[1])
        page = page or ctid_page
        tuple_no = tuple_no or ctid_tuple
    if relation_oid is None or page is None or tuple_no is None:
        return None
    out = {"relation_oid": relation_oid, "page": page, "tuple": tuple_no}
    if isinstance(ctid, str):
        out["ctid"] = ctid
    return out


def _same_coordinate(left: Mapping[str, Any] | None, right: Mapping[str, Any] | None) -> bool:
    normalized_left = _normalize_coordinate(left)
    normalized_right = _normalize_coordinate(right)
    if normalized_left is None or normalized_right is None:
        return False
    return all(normalized_left[key] == normalized_right[key] for key in ("relation_oid", "page", "tuple"))


def _sample_authority_coordinate(sample: Mapping[str, Any]) -> dict[str, Any]:
    """Extract the singleton authority row coordinate from one sample only."""
    try:
        sample_status = sample["status"]
        rows = sample["watch_rows"]["rows"]
    except (TypeError, KeyError):
        return {"status": "missing", "reason": "sample watch_rows.rows path is absent"}
    if sample_status != "observed":
        return {"status": "missing", "reason": "sample status is not observed"}
    if not isinstance(rows, list):
        return {"status": "missing", "reason": "sample watch_rows.rows is not a list"}
    authority_rows = [row for row in rows if isinstance(row, dict) and row.get("kind") == "authority"]
    if len(authority_rows) != 1:
        return {"status": "missing", "reason": "authority watch row is not unique", "authority_watch_row_count": len(authority_rows)}
    row = authority_rows[0]
    ctid = row.get("ctid")
    parsed = parse_ctid(ctid if isinstance(ctid, str) else None)
    relation_oid = _coordinate_component(row.get("relation_oid"))
    if parsed is None or relation_oid is None:
        return {"status": "missing", "reason": "authority ctid or relation_oid could not be parsed", "ctid": ctid, "relation_oid": row.get("relation_oid"), "authority_watch_row_count": 1}
    coordinate = {
        "relation_oid": relation_oid,
        "page": str(parsed[0]),
        "tuple": str(parsed[1]),
        "ctid": ctid,
        "label": row.get("label"),
    }
    return {"status": "observed", "coordinate": coordinate, "row": row, "authority_watch_row_count": 1}


def _sample_backend_evidence(sample: Mapping[str, Any], pid: int) -> tuple[dict[str, Any] | None, str | None]:
    """Read the fixed backend evidence paths required by the ordering predicates."""
    try:
        backend = sample["backends"][str(pid)]
        blocking_pids = backend["blocking_pids"]
        lock_rows = backend["locks"]["rows"]
    except (TypeError, KeyError):
        return None, f"backend {pid} blocking_pids/locks.rows path is absent"
    if not isinstance(blocking_pids, list):
        return None, f"backend {pid} blocking_pids is not a list"
    if not isinstance(lock_rows, list):
        return None, f"backend {pid} locks.rows is not a list"
    normalized_blocking: list[int] = []
    for item in blocking_pids:
        try:
            normalized_blocking.append(int(item))
        except (TypeError, ValueError):
            return None, f"backend {pid} blocking_pids contains a non-integer pid"
    normalized_locks: list[dict[str, Any]] = []
    for row in lock_rows:
        if not isinstance(row, dict):
            return None, f"backend {pid} locks.rows contains a non-object row"
        normalized_locks.append(row)
    return {"backend": backend, "blocking_pids": normalized_blocking, "lock_rows": normalized_locks}, None


def _lock_on_coordinate(row: Mapping[str, Any], coordinate: Mapping[str, Any]) -> bool:
    return _same_coordinate(
        {"relation_oid": row.get("relation_oid"), "page": row.get("page"), "tuple": row.get("tuple")},
        coordinate,
    )


def _predicate_missing(missing: list[str]) -> str | None:
    return "; ".join(item for item in missing if item) or None


def _inverse_first_waiter_facts(
    sample: Mapping[str, Any],
    *,
    coordinate: Mapping[str, Any] | None,
    waiter_pid: int,
    holder_pid: int,
    a_xid: str | int | None,
) -> dict[str, Any]:
    """Atomic first-waiter facts from exactly one observer sample.

    ``satisfied`` means the waiter owns the tuple queue position (granted tuple
    lock) and is waiting for the holder xid in that same evidence object.  A
    false condition is evidence; malformed/non-unique input is structured
    missing, never an exception.
    """
    missing: list[str] = []
    try:
        sample_status = sample["status"]
    except (TypeError, KeyError):
        sample_status = None
        missing.append("sample status path is absent")
    if sample_status != "observed":
        missing.append("sample status is not observed")

    coordinate_facts = _sample_authority_coordinate(sample)
    sample_coordinate = coordinate_facts.get("coordinate") if coordinate_facts.get("status") == "observed" else None
    if coordinate_facts.get("status") != "observed":
        missing.append(str(coordinate_facts.get("reason") or "authority coordinate missing"))
    expected_coordinate = _normalize_coordinate(coordinate) if coordinate is not None else sample_coordinate
    if coordinate is not None and expected_coordinate is None:
        missing.append("expected authority coordinate could not be normalized")
    coordinate_matches = bool(sample_coordinate and expected_coordinate and _same_coordinate(sample_coordinate, expected_coordinate))

    waiter_evidence, waiter_missing = _sample_backend_evidence(sample, int(waiter_pid))
    if waiter_missing:
        missing.append(waiter_missing)
    holder_evidence, holder_missing = _sample_backend_evidence(sample, int(holder_pid))
    if holder_missing:
        missing.append(holder_missing)
    if a_xid in (None, ""):
        missing.append("holder backend xid is missing")

    tuple_lock_rows: list[dict[str, Any]] = []
    xid_lock_rows: list[dict[str, Any]] = []
    blocking_pids: list[int] = []
    granted_tuple_lock = False
    ungranted_xid_share_lock = False
    blocking_includes_holder = False
    if waiter_evidence is not None and expected_coordinate is not None:
        blocking_pids = list(waiter_evidence["blocking_pids"])
        for row in waiter_evidence["lock_rows"]:
            if row.get("locktype") == "tuple" and row.get("mode") == "AccessExclusiveLock" and _lock_on_coordinate(row, expected_coordinate):
                tuple_lock_rows.append(row)
            if row.get("locktype") == "transactionid" and row.get("mode") == "ShareLock" and str(row.get("transactionid")) == str(a_xid):
                xid_lock_rows.append(row)
        granted_tuple_lock = any(row.get("granted") is True for row in tuple_lock_rows)
        ungranted_xid_share_lock = any(row.get("granted") is False for row in xid_lock_rows)
        blocking_includes_holder = int(holder_pid) in blocking_pids

    satisfied = bool(
        not missing
        and coordinate_matches
        and granted_tuple_lock
        and ungranted_xid_share_lock
        and blocking_includes_holder
    )
    return {
        "status": "missing" if missing else "observed",
        "missing_reason": _predicate_missing(missing),
        "satisfied": satisfied,
        "all_conditions": satisfied,
        "waiter_pid": int(waiter_pid),
        "holder_pid": int(holder_pid),
        "a_xid": None if a_xid in (None, "") else str(a_xid),
        "coordinate": sample_coordinate or expected_coordinate,
        "expected_coordinate": expected_coordinate,
        "coordinate_matches_watch_row": coordinate_matches,
        "authority_watch_row_unique": coordinate_facts.get("authority_watch_row_count") == 1,
        "granted_tuple_lock_on_authority": granted_tuple_lock,
        "ungranted_xid_share_lock": ungranted_xid_share_lock,
        "blocking_pids_include_holder": blocking_includes_holder,
        "holder_backend_present": holder_evidence is not None,
        "blocking_pids": blocking_pids,
        "matching_tuple_locks": tuple_lock_rows,
        "matching_xid_locks": xid_lock_rows,
    }


def _inverse_second_waiter_facts(
    sample: Mapping[str, Any],
    *,
    coordinate: Mapping[str, Any] | None,
    first_pid: int,
    second_pid: int,
) -> dict[str, Any]:
    """Atomic second-waiter facts from exactly one observer sample."""
    missing: list[str] = []
    try:
        sample_status = sample["status"]
    except (TypeError, KeyError):
        sample_status = None
        missing.append("sample status path is absent")
    if sample_status != "observed":
        missing.append("sample status is not observed")

    coordinate_facts = _sample_authority_coordinate(sample)
    sample_coordinate = coordinate_facts.get("coordinate") if coordinate_facts.get("status") == "observed" else None
    if coordinate_facts.get("status") != "observed":
        missing.append(str(coordinate_facts.get("reason") or "authority coordinate missing"))
    expected_coordinate = _normalize_coordinate(coordinate) if coordinate is not None else sample_coordinate
    if coordinate is not None and expected_coordinate is None:
        missing.append("expected authority coordinate could not be normalized")
    coordinate_matches = bool(sample_coordinate and expected_coordinate and _same_coordinate(sample_coordinate, expected_coordinate))

    first_evidence, first_missing = _sample_backend_evidence(sample, int(first_pid))
    if first_missing:
        missing.append(first_missing)
    second_evidence, second_missing = _sample_backend_evidence(sample, int(second_pid))
    if second_missing:
        missing.append(second_missing)

    first_holds_tuple_queue = False
    second_waits_on_tuple = False
    second_blocking_exact_first = False
    first_matching_locks: list[dict[str, Any]] = []
    second_matching_locks: list[dict[str, Any]] = []
    second_blocking_pids: list[int] = []
    if first_evidence is not None and expected_coordinate is not None:
        first_matching_locks = [
            row
            for row in first_evidence["lock_rows"]
            if row.get("locktype") == "tuple" and row.get("mode") == "AccessExclusiveLock" and row.get("granted") is True and _lock_on_coordinate(row, expected_coordinate)
        ]
        first_holds_tuple_queue = bool(first_matching_locks)
    if second_evidence is not None and expected_coordinate is not None:
        second_blocking_pids = list(second_evidence["blocking_pids"])
        second_matching_locks = [
            row
            for row in second_evidence["lock_rows"]
            if row.get("locktype") == "tuple" and row.get("mode") == "AccessExclusiveLock" and row.get("granted") is False and _lock_on_coordinate(row, expected_coordinate)
        ]
        second_waits_on_tuple = bool(second_matching_locks)
        second_blocking_exact_first = second_blocking_pids == [int(first_pid)]

    satisfied = bool(
        not missing
        and coordinate_matches
        and first_holds_tuple_queue
        and second_waits_on_tuple
        and second_blocking_exact_first
    )
    return {
        "status": "missing" if missing else "observed",
        "missing_reason": _predicate_missing(missing),
        "satisfied": satisfied,
        "all_conditions": satisfied,
        "first_pid": int(first_pid),
        "second_pid": int(second_pid),
        "coordinate": sample_coordinate or expected_coordinate,
        "expected_coordinate": expected_coordinate,
        "coordinate_matches_watch_row": coordinate_matches,
        "authority_watch_row_unique": coordinate_facts.get("authority_watch_row_count") == 1,
        "first_holds_granted_tuple_lock": first_holds_tuple_queue,
        "second_has_ungranted_tuple_lock": second_waits_on_tuple,
        "second_blocking_pids_exact_first": second_blocking_exact_first,
        "second_blocking_pids": second_blocking_pids,
        "first_matching_tuple_locks": first_matching_locks,
        "second_matching_tuple_locks": second_matching_locks,
    }


def _window_has_atomic_inverse_edges(
    window: Mapping[str, Any],
    *,
    coordinate: Mapping[str, Any] | None,
    first_pid: int,
    second_pid: int,
    holder_pid: int,
    a_xid: str | int | None,
) -> bool:
    """True only when one single window sample satisfies both inverse barriers.

    The predicates are deliberately re-evaluated for every sample; a B fact in
    one sample and a P fact in another sample cannot be stitched into ordering
    evidence.
    """
    samples = window.get("samples") if isinstance(window, Mapping) else None
    if not isinstance(samples, list):
        return False
    for sample in samples:
        if not isinstance(sample, Mapping):
            continue
        first = _inverse_first_waiter_facts(sample, coordinate=coordinate, waiter_pid=first_pid, holder_pid=holder_pid, a_xid=a_xid)
        second = _inverse_second_waiter_facts(sample, coordinate=coordinate, first_pid=first_pid, second_pid=second_pid)
        if first.get("satisfied") and second.get("satisfied"):
            return True
    return False


def _missing_sample(sample_index: int, exc: Exception) -> dict[str, Any]:
    return {
        "status": "missing",
        "reason": f"sampler raised {type(exc).__name__}: {exc}",
        "sample_index": sample_index,
        "monotonic_ns": time.monotonic_ns(),
        "backends": {},
        "watch_rows": {"status": "missing", "rows": []},
    }


def _barrier_result(
    *,
    status: str,
    termination_reason: str,
    barrier: dict[str, Any] | None,
    samples: list[dict[str, Any]],
    next_sample_index: int,
    missing: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "status": status,
        "termination_reason": termination_reason,
        "barrier": barrier,
        "samples": samples,
        "next_sample_index": next_sample_index,
        "missing": missing,
    }


def _unsatisfied_predicate_reason(facts: Mapping[str, Any], condition_keys: Sequence[str]) -> str:
    if facts.get("missing_reason"):
        return str(facts["missing_reason"])
    unmet = [key for key in condition_keys if facts.get(key) is not True]
    return "unsatisfied conditions: " + (",".join(unmet) if unmet else "none")


def _wait_for_inverse_first_authority_barrier(
    sampler: WaitEdgeSampler,
    *,
    waiter_pid: int,
    holder_pid: int,
    a_xid: str | int | None,
    authority_target: TargetSpec | None,
    deadline: MonotonicDeadline,
    phase_provider: Callable[[], Mapping[str, Any]] | None,
    sample_index_start: int = 0,
) -> dict[str, Any]:
    """Bounded poll for the first authority tuple-queue position (B->A in production)."""
    if authority_target is None or a_xid in (None, ""):
        return _barrier_result(
            status="missing",
            termination_reason="missing_prerequisite",
            barrier=None,
            samples=[],
            next_sample_index=sample_index_start,
            missing={"reason": "authority target or holder xid is missing", "a_xid": a_xid},
        )
    samples: list[dict[str, Any]] = []
    sample_index = int(sample_index_start)
    last_reason = "deadline expired before any sample could be taken"
    while not deadline.expired():
        current_index = sample_index
        try:
            sample = sampler.sample_once(
                waiter_pids=[int(waiter_pid)],
                holder_pids=[int(holder_pid)],
                target=authority_target,
                sample_index=current_index,
                phase_provider=phase_provider,
            )
        except Exception as exc:  # noqa: BLE001 - observation failure is missing evidence
            sample = _missing_sample(current_index, exc)
        samples.append(sample)
        sample_index += 1
        facts = _inverse_first_waiter_facts(sample, coordinate=None, waiter_pid=waiter_pid, holder_pid=holder_pid, a_xid=a_xid)
        if facts.get("satisfied"):
            return _barrier_result(
                status="observed",
                termination_reason="required_edges_observed",
                barrier={
                    "sample_index": sample.get("sample_index"),
                    "monotonic_ns": sample.get("monotonic_ns"),
                    "coordinate": facts.get("coordinate"),
                    "blocking_pids": facts.get("blocking_pids"),
                },
                samples=samples,
                next_sample_index=sample_index,
                missing=None,
            )
        last_reason = _unsatisfied_predicate_reason(
            facts,
            ("coordinate_matches_watch_row", "granted_tuple_lock_on_authority", "ungranted_xid_share_lock", "blocking_pids_include_holder"),
        )
        if deadline.expired():
            break
        deadline.sleep_interval(sampler.sample_interval_ms / 1000.0)
    return _barrier_result(
        status="missing",
        termination_reason="deadline_exceeded",
        barrier=None,
        samples=samples,
        next_sample_index=sample_index,
        missing={"reason": "first authority barrier was not observed before the shared deadline", "last_reason": last_reason, "deadline_remaining_s": deadline.remaining()},
    )


def _wait_for_inverse_second_authority_barrier(
    sampler: WaitEdgeSampler,
    *,
    first_pid: int,
    second_pid: int,
    authority_target: TargetSpec | None,
    deadline: MonotonicDeadline,
    phase_provider: Callable[[], Mapping[str, Any]] | None,
    sample_index_start: int,
) -> dict[str, Any]:
    """Bounded poll for the second authority tuple-queue position (P behind B in production)."""
    if authority_target is None:
        return _barrier_result(
            status="missing",
            termination_reason="missing_prerequisite",
            barrier=None,
            samples=[],
            next_sample_index=sample_index_start,
            missing={"reason": "authority target is missing"},
        )
    samples: list[dict[str, Any]] = []
    sample_index = int(sample_index_start)
    last_reason = "deadline expired before any sample could be taken"
    while not deadline.expired():
        current_index = sample_index
        try:
            sample = sampler.sample_once(
                waiter_pids=[int(second_pid)],
                holder_pids=[int(first_pid)],
                target=authority_target,
                sample_index=current_index,
                phase_provider=phase_provider,
            )
        except Exception as exc:  # noqa: BLE001 - observation failure is missing evidence
            sample = _missing_sample(current_index, exc)
        samples.append(sample)
        sample_index += 1
        facts = _inverse_second_waiter_facts(sample, coordinate=None, first_pid=first_pid, second_pid=second_pid)
        if facts.get("satisfied"):
            return _barrier_result(
                status="observed",
                termination_reason="required_edges_observed",
                barrier={
                    "sample_index": sample.get("sample_index"),
                    "monotonic_ns": sample.get("monotonic_ns"),
                    "coordinate": facts.get("coordinate"),
                    "blocking_pids": facts.get("second_blocking_pids"),
                },
                samples=samples,
                next_sample_index=sample_index,
                missing=None,
            )
        last_reason = _unsatisfied_predicate_reason(
            facts,
            ("coordinate_matches_watch_row", "first_holds_granted_tuple_lock", "second_has_ungranted_tuple_lock", "second_blocking_pids_exact_first"),
        )
        if deadline.expired():
            break
        deadline.sleep_interval(sampler.sample_interval_ms / 1000.0)
    return _barrier_result(
        status="missing",
        termination_reason="deadline_exceeded",
        barrier=None,
        samples=samples,
        next_sample_index=sample_index,
        missing={"reason": "second authority barrier was not observed before the shared deadline", "last_reason": last_reason, "deadline_remaining_s": deadline.remaining()},
    )


def _initial_inverse_authority_ordering() -> dict[str, Any]:
    return {
        "status": "missing",
        "termination_reason": "missing_prerequisite",
        "b_before_p": False,
        "p_waits_behind_b": False,
        "b_barrier": None,
        "p_barrier": None,
        "b_edge_before_p_dispatch": False,
        "p_dispatched_monotonic_ns": None,
        "a_release_submitted_monotonic_ns": None,
        "p_edge_before_a_release": None,
        "samples": [],
        "sample_index_strictly_increasing": True,
    }


def _ordering_indexes_strict(samples: Sequence[Mapping[str, Any]]) -> bool:
    indexes: list[int] = []
    for sample in samples:
        try:
            indexes.append(int(sample.get("sample_index")))
        except (TypeError, ValueError):
            return False
    return all(right > left for left, right in zip(indexes, indexes[1:]))


def _merge_inverse_first_ordering(ordering: dict[str, Any], first: Mapping[str, Any]) -> dict[str, Any]:
    ordering["samples"] = list(first.get("samples") or [])
    ordering["b_barrier"] = first.get("barrier")
    ordering["b_before_p"] = first.get("status") == "observed"
    ordering["termination_reason"] = first.get("termination_reason") or "missing_prerequisite"
    ordering["status"] = "missing"
    if first.get("status") == "observed":
        ordering["termination_reason"] = "missing_prerequisite"
        ordering["p_barrier"] = {"status": "missing", "reason": "not_attempted: second authority barrier has not run"}
    else:
        ordering["p_barrier"] = {"status": "missing", "reason": "not_attempted: first authority barrier was not observed"}
    ordering["sample_index_strictly_increasing"] = _ordering_indexes_strict(ordering["samples"])
    return ordering


def _merge_inverse_second_ordering(ordering: dict[str, Any], second: Mapping[str, Any]) -> dict[str, Any]:
    ordering["samples"].extend(list(second.get("samples") or []))
    ordering["p_barrier"] = second.get("barrier")
    ordering["p_waits_behind_b"] = second.get("status") == "observed"
    both_observed = bool(ordering.get("b_before_p")) and second.get("status") == "observed"
    ordering["status"] = "observed" if both_observed else "missing"
    ordering["termination_reason"] = "required_edges_observed" if both_observed else (second.get("termination_reason") or "missing_prerequisite")
    ordering["sample_index_strictly_increasing"] = _ordering_indexes_strict(ordering["samples"])
    if not ordering["sample_index_strictly_increasing"]:
        ordering["status"] = "missing"
        ordering["termination_reason"] = "missing_prerequisite"
    return ordering


def _capture_inverse_failure_evidence_impl(
    run: ScheduleRun,
    sampler: WaitEdgeSampler | None,
    *,
    actors: Mapping[str, ActorDriver | None],
    targets: Sequence[TargetSpec],
    ordering: Mapping[str, Any] | None,
    window: Mapping[str, Any] | None,
    stage: str,
) -> dict[str, Any]:
    """Capture once-only pre-close diagnostic evidence without masking a failure."""
    existing = getattr(run, "_inverse_failure_diagnostic", None)
    if isinstance(existing, dict):
        return existing
    started_ns = time.monotonic_ns()
    errors: list[str] = []
    actor_reports: dict[str, Any] = {}
    actor_phases: dict[str, Any] = {}
    published_not_kept: dict[str, Any] = {}
    pids: list[int] = []
    actor_map = dict(actors or {})

    try:
        live_actor_reports = run.actor_reports()
    except Exception as exc:  # noqa: BLE001
        errors.append(f"run.actor_reports: {type(exc).__name__}: {exc}")
        live_actor_reports = {}

    for name in ("A", "B", "P"):
        actor = actor_map.get(name)
        if actor is None:
            actor_reports[name] = {"status": "missing", "reason": "actor_not_created"}
            actor_phases[name] = {"status": "missing", "reason": "actor_not_created"}
            published_not_kept[name] = []
            continue
        try:
            pids.append(int(actor.backend_pid))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}.backend_pid: {type(exc).__name__}: {exc}")
        if name in live_actor_reports:
            actor_reports[name] = live_actor_reports[name]
        else:
            actor_reports[name] = {"status": "missing", "reason": "actor absent from run.actor_reports"}
        try:
            actor_phases[name] = actor.phase()
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}.phase: {type(exc).__name__}: {exc}")
            actor_phases[name] = {"status": "missing", "reason": f"phase capture failed: {type(exc).__name__}: {exc}"}
        try:
            unpublished: list[dict[str, Any]] = []
            for record in actor.records():
                if f"{record.actor}.{record.label}" not in run.steps:
                    unpublished.append(record.to_dict())
            published_not_kept[name] = unpublished
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}.records: {type(exc).__name__}: {exc}")
            published_not_kept[name] = []

    observer_snapshot: dict[str, Any]
    if sampler is None:
        observer_snapshot = structured_missing("sampler was not created")
    else:
        try:
            observer_snapshot = sampler.snapshot_bounded(pids=pids, targets=targets, phase_provider=_phase_provider(run))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"observer_snapshot: {type(exc).__name__}: {exc}")
            observer_snapshot = structured_missing("bounded observer snapshot raised", error=f"{type(exc).__name__}: {exc}")

    bounded_capture = observer_snapshot.get("bounded_capture") if isinstance(observer_snapshot, Mapping) else None
    if isinstance(bounded_capture, Mapping):
        for phase in ("send", "poll", "cancel", "drain"):
            phase_evidence = bounded_capture.get(phase)
            if not isinstance(phase_evidence, Mapping):
                continue
            if phase_evidence.get("error"):
                errors.append(f"bounded snapshot {phase} error: {phase_evidence['error']}")
            for error in phase_evidence.get("errors") or []:
                errors.append(f"bounded snapshot {phase} error: {error}")
        cancel_evidence = bounded_capture.get("cancel") if isinstance(bounded_capture.get("cancel"), Mapping) else {}
        cancel_result = cancel_evidence.get("result")
        if isinstance(cancel_result, Mapping) and cancel_result.get("cancel_requested") is False:
            errors.append("bounded snapshot cancel failed: " + str(cancel_result.get("error") or cancel_result.get("reason") or "cancel not requested"))
        drain = bounded_capture.get("drain") if isinstance(bounded_capture.get("drain"), Mapping) else {}
        if drain.get("attempted") and drain.get("completed") is not True:
            errors.append("bounded snapshot drain incomplete")

    window_map = dict(window or {}) if isinstance(window, Mapping) else {}
    window_samples = window_map.get("samples") if isinstance(window_map.get("samples"), list) else []
    window_summary = {key: value for key, value in window_map.items() if key != "samples"}
    capture_errors = bool(errors)
    observer_missing = observer_snapshot.get("status") != "observed"
    report_missing = any(isinstance(report, dict) and report.get("status") == "missing" and report.get("reason") != "actor_not_created" for report in actor_reports.values())
    captured_any = observer_snapshot.get("status") == "observed" or any(isinstance(report, dict) and "steps" in report for report in actor_reports.values())
    if capture_errors or observer_missing or report_missing:
        capture_status = "partial" if captured_any else "missing"
    else:
        capture_status = "observed"

    diagnostic = {
        "capture": {
            "status": capture_status,
            "captured_before_close": True,
            "duration_ms": round((time.monotonic_ns() - started_ns) / 1_000_000, 3),
            "errors": errors,
        },
        "stage": stage,
        "observer_snapshot": observer_snapshot,
        "actor_reports": actor_reports,
        "actor_phases": actor_phases,
        "published_not_kept_records": published_not_kept,
        "authority_ordering": dict(ordering or {}),
        "window": {"summary": window_summary, "samples": window_samples},
    }
    try:
        setattr(run, "_inverse_failure_diagnostic", diagnostic)
    except Exception:  # noqa: BLE001 - caching must never mask the original failure
        pass
    return diagnostic


def _capture_inverse_failure_evidence(
    run: ScheduleRun,
    sampler: WaitEdgeSampler | None,
    *,
    actors: Mapping[str, ActorDriver | None],
    targets: Sequence[TargetSpec],
    ordering: Mapping[str, Any] | None,
    window: Mapping[str, Any] | None,
    stage: str,
) -> dict[str, Any]:
    started_ns = time.monotonic_ns()
    try:
        return _capture_inverse_failure_evidence_impl(
            run,
            sampler,
            actors=actors,
            targets=targets,
            ordering=ordering,
            window=window,
            stage=stage,
        )
    except Exception as exc:  # noqa: BLE001 - capture must never mask the original failure
        diagnostic = {
            "capture": {
                "status": "missing",
                "captured_before_close": True,
                "duration_ms": round((time.monotonic_ns() - started_ns) / 1_000_000, 3),
                "errors": [f"capture implementation raised {type(exc).__name__}: {exc}"],
            },
            "stage": stage,
            "observer_snapshot": structured_missing("failure diagnostic capture raised", error=f"{type(exc).__name__}: {exc}"),
            "actor_reports": {name: {"status": "missing", "reason": "capture implementation raised"} for name in ("A", "B", "P")},
            "actor_phases": {name: {"status": "missing", "reason": "capture implementation raised"} for name in ("A", "B", "P")},
            "published_not_kept_records": {name: [] for name in ("A", "B", "P")},
            "authority_ordering": ordering if isinstance(ordering, dict) else {},
            "window": {"summary": {}, "samples": []},
        }
        try:
            setattr(run, "_inverse_failure_diagnostic", diagnostic)
        except Exception:  # noqa: BLE001
            pass
        return diagnostic


def _inverse_infrastructure_envelope(
    run: ScheduleRun,
    exc: Exception,
    *,
    release: str,
    fiber_id: str,
    episode_id: str,
    sampler: WaitEdgeSampler | None,
    actors: Mapping[str, ActorDriver | None],
    targets: Sequence[TargetSpec],
    ordering: Mapping[str, Any],
    window: Mapping[str, Any] | None,
    stage: str,
) -> dict[str, Any]:
    failure_diagnostic = _capture_inverse_failure_evidence(
        run,
        sampler,
        actors=actors,
        targets=targets,
        ordering=ordering,
        window=window,
        stage=stage,
    )
    reason = str(exc) if isinstance(exc, HarnessError) else f"{type(exc).__name__}: {exc}"
    return run.envelope(
        {
            "attempt_kind": "infrastructure_error",
            "status": "infrastructure_error",
            "release": release,
            "fiber_id": fiber_id,
            "episode_id": episode_id,
            "failure": {"kind": "infrastructure", "reason": reason, "details": getattr(exc, "details", {})},
            "failure_diagnostic": failure_diagnostic,
            "actors": failure_diagnostic["actor_reports"],
            "evaluation": None,
            "missing": None,
        }
    )


def _window_targets(*targets: TargetSpec) -> list[TargetSpec]:
    return list(targets)


def _evaluation_flags(window: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    return {
        "window_termination_reason": window.get("termination_reason"),
        "all_required_edges_seen": window.get("all_required_edges_seen"),
        "attribution": analysis.get("attribution"),
        "attribution_status": analysis.get("attribution_status"),
        "attribution_reason": analysis.get("attribution_reason"),
    }


def _require_success(run: ScheduleRun, record: StepRecord, what: str) -> dict[str, Any]:
    payload = record.returned_json()
    if not (record.result or {}).get("result_ok") or not is_success_outcome(record.outcome(), run.harness.outcomes):
        raise ScheduleFailure(
            f"{what} did not succeed",
            outcome=record.outcome(),
            sqlstate=record.sqlstate(),
            error=(record.result or {}).get("error_preview"),
        )
    return payload if isinstance(payload, dict) else {}


def _setup_fiber(run: ScheduleRun, owner: ActorDriver, fiber_id: str, target_version: int = 1, *, digest: str = "sha256:w4-initial") -> None:
    record = run.run_atomic_call(
        owner,
        "setup-register",
        entrypoint_call("w4ep_register_fiber", p_fiber_id=fiber_id, p_parent_fiber_id=None, p_target_digest=digest, p_target_version=target_version, p_prewrite_delay_ms=0),
    )
    _require_success(run, record, "register_fiber setup")


def _setup_episode(run: ScheduleRun, owner: ActorDriver, fiber_id: str, episode_id: str, *, register: bool = True) -> None:
    if register:
        _setup_fiber(run, owner, fiber_id)
    record = run.run_atomic_call(
        owner,
        "setup-begin",
        entrypoint_call("w4ep_begin_episode", p_fiber_id=fiber_id, p_episode_id=episode_id, p_prewrite_delay_ms=0),
    )
    _require_success(run, record, "begin_episode setup")


def _setup_unloading_with_inverse(
    run: ScheduleRun,
    owner: ActorDriver,
    sampler: WaitEdgeSampler,
    *,
    fiber_id: str,
    episode_id: str,
    effect_id: str | None = None,
    target_key: str = "ta",
) -> dict[str, str]:
    """Active episode -> forward inverse-bearing write -> Unloading.  Returns
    the ledger identity of the appended inverse (seq/input_hash/descriptor)."""
    effect_id = effect_id or f"effect-{fiber_id}-{episode_id}"
    _setup_episode(run, owner, fiber_id, episode_id)
    record = run.run_atomic_call(
        owner,
        "setup-forward",
        entrypoint_call("w4ep_invoke_inverse_write", p_effects=[effect_payload(fiber_id=fiber_id, episode_id=episode_id, effect_id=effect_id, target_key=target_key)], p_prewrite_delay_ms=0),
    )
    _require_success(run, record, "invoke_inverse_write setup")
    record = run.run_atomic_call(
        owner,
        "setup-unloading",
        entrypoint_call("w4ep_transition_unloading", p_fiber_id=fiber_id, p_episode_id=episode_id, p_prewrite_delay_ms=0),
    )
    _require_success(run, record, "transition_unloading setup")
    ledger = project(sampler, "inverse_ledger", fiber_id=fiber_id, episode_id=episode_id)
    rows = [row for row in ledger.get("rows", []) if row.get("effect_id") == effect_id]
    if len(rows) != 1:
        raise ScheduleFailure("forward setup did not leave exactly one inverse row for the effect", rows=ledger.get("rows"))
    row = rows[0]
    return {"seq": str(row["seq"]), "input_hash": str(row["input_hash"]), "descriptor_digest": str(row["descriptor_digest"])}


def _fiber_control_projection(sampler: WaitEdgeSampler, fiber_id: str) -> dict[str, Any]:
    return {
        "fiber_registry": project(sampler, "fiber_registry", fiber_id=fiber_id),
        "lifecycle_progress": project(sampler, "lifecycle_progress", fiber_id=fiber_id),
        "receipt_journal": project(sampler, "receipt_journal", fiber_id=fiber_id),
        "episode": project(sampler, "episode", fiber_id=fiber_id),
        "inverse_seq": sampler.sequence_state(),
    }


def _iteration_prefix(harness: W4ConcurrencyHarness, base: str) -> str:
    return f"{base}-i{harness.iteration}"


# --------------------------------------------------------------------------- 1
def run_authority_reread(
    harness: W4ConcurrencyHarness,
    *,
    fiber_id: str,
    release: str,
    initial_target_version: int = 1,
    holder_digest: str = "sha256:w4-authority-reread-holder",
    waiter_b_digest: str = "sha256:w4-authority-reread-b",
    waiter_c_digest: str = "sha256:w4-authority-reread-c",
    prewrite_delay_ms: int | None = None,
) -> dict[str, Any]:
    """Plan §7.3 ``authority-reread``.

    A (holder) takes the authority lock through ``w4ep_change_target`` and
    keeps its transaction open.  B is dispatched with ``p_expected_target_version``
    equal to A's *post-commit* value (only a post-lock reread can match it) and
    C with the stale pre-A value.  COMMIT must let B succeed and reject C;
    ROLLBACK must reject B and let C succeed.  No committed delta may be
    visible while B/C wait.
    """
    release = validate_release(release)
    run = ScheduleRun("authority-reread", harness)
    delay = harness.timing.holder_prewrite_delay_ms if prewrite_delay_ms is None else int(prewrite_delay_ms)
    try:
        a = harness.make_actor("A", role=ROLE_OWNER)
        b = harness.make_actor("B", role=ROLE_OWNER)
        c = harness.make_actor("C", role=ROLE_OWNER)
        sampler = run.sampler()
        _setup_fiber(run, a, fiber_id, initial_target_version)
        targets = _window_targets(TargetSpec("authority"), TargetSpec("fiber", fiber_id=fiber_id))
        before = _fiber_control_projection(sampler, fiber_id)
        bracket_before = sampler.bracket(targets)
        run.begin(a, "A-begin")
        holder_record, holder_json = run.arm_holder(
            a,
            "A-change",
            entrypoint_call(
                "w4ep_change_target",
                p_fiber_id=fiber_id,
                p_expected_target_version=initial_target_version,
                p_new_target_digest=holder_digest,
                p_prewrite_delay_ms=delay,
            ),
        )
        bracket_after = sampler.bracket(targets)
        snapshot, holder_xid = _holder_facts(sampler, a, [b, c], targets, run)
        b_call = entrypoint_call(
            "w4ep_change_target",
            p_fiber_id=fiber_id,
            p_expected_target_version=initial_target_version + 1,
            p_new_target_digest=waiter_b_digest,
            p_prewrite_delay_ms=0,
        )
        c_call = entrypoint_call(
            "w4ep_change_target",
            p_fiber_id=fiber_id,
            p_expected_target_version=initial_target_version,
            p_new_target_digest=waiter_c_digest,
            p_prewrite_delay_ms=0,
        )
        run.begin(b, "B-begin")
        run.dispatch_waiter(b, "B-change", b_call)
        run.begin(c, "C-begin")
        run.dispatch_waiter(c, "C-change", c_call)
        accepted = {_pid(b): {_pid(a)}, _pid(c): {_pid(a), _pid(b)}}
        window = sampler.sample_until_edges(
            waiter_pids=[_pid(b), _pid(c)],
            holder_pids=[_pid(a)],
            targets=targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers=accepted,
            phase_provider=_phase_provider(run),
        )
        during = _fiber_control_projection(sampler, fiber_id)
        during_bracket = sampler.bracket(targets)
        a_release = run.release(a, "A-release", release)
        first_actor, first_record, first_json = _finish_first_available(
            run,
            [b, c],
            lambda actor: f"{actor.name}-change",
            timeout_s=harness.timing.result_timeout_s,
        )
        # The first return still owns its explicit transaction and may hold the
        # authority row even when its outcome is a controlled conflict.  Release
        # it before waiting for the other waiter; otherwise the schedule itself
        # serializes incorrectly and can wait forever behind that open transaction.
        run.commit(first_actor, f"{first_actor.name}-commit")
        second_actor = c if first_actor is b else b
        second_record, second_json = run.finish(second_actor, f"{second_actor.name}-change")
        run.commit(second_actor, f"{second_actor.name}-commit")
        if first_actor is b:
            b_record, b_json = first_record, first_json
            c_record, c_json = second_record, second_json
        else:
            c_record, c_json = first_record, first_json
            b_record, b_json = second_record, second_json
        after = _fiber_control_projection(sampler, fiber_id)
        analysis = analyze_wait_edges(
            window,
            target=TargetSpec("authority"),
            before_coordinates=bracket_before,
            after_coordinates=bracket_after,
            holder_release_outcome={"release": release, "ok": bool((a_release.result or {}).get("result_ok"))},
            holder_backend_xid=holder_xid,
        )
        post_rows = after["fiber_registry"].get("rows") or []
        post_row = post_rows[0] if post_rows else {}
        b_success = is_success_outcome(b_record.outcome(), harness.outcomes)
        c_success = is_success_outcome(c_record.outcome(), harness.outcomes)
        conflict = "IDENTITY_CONFLICT"
        expected_version = str(initial_target_version + (2 if release == "commit" else 1))
        expected_digest = waiter_b_digest if release == "commit" else waiter_c_digest
        lock_after_reread = (
            (b_success and c_record.outcome() == conflict)
            if release == "commit"
            else (b_record.outcome() == conflict and c_success)
        ) and post_row.get("target_version") == expected_version and post_row.get("target_digest") == expected_digest
        evaluation = {
            **_evaluation_flags(window, analysis),
            "no_committed_delta_while_waiting": all(
                (during[name] or {}).get("digest") == (before[name] or {}).get("digest") for name in ("fiber_registry", "lifecycle_progress", "receipt_journal")
            ),
            "holder_xid": holder_xid,
            "holder_locked_authority_row": bool(holder_xid) and holder_xid in _xmax_set(bracket_after),
            "release_causality": {
                "B": _causality((window.get("first_edge") or {}).get(str(_pid(b)), {}).get("monotonic_ns"), a_release.submitted_monotonic_ns, a_release.finished_monotonic_ns or 0, b_record.finished_monotonic_ns),
                "C": _causality((window.get("first_edge") or {}).get(str(_pid(c)), {}).get("monotonic_ns"), a_release.submitted_monotonic_ns, a_release.finished_monotonic_ns or 0, c_record.finished_monotonic_ns),
            },
            "edge_gone_after_release": {"B": _edge_gone(sampler, _pid(b)), "C": _edge_gone(sampler, _pid(c))},
            "lock_after_reread": bool(lock_after_reread),
            "expected": {
                "commit": "B succeeds with expected=A's committed version; C rejected IDENTITY_CONFLICT; post version = initial+2, digest = B's",
                "rollback": "B rejected IDENTITY_CONFLICT; C succeeds with the pre-A version; post version = initial+1, digest = C's",
            },
            "observed": {
                "release": release,
                "B": {"outcome": b_record.outcome(), "observed_target_version": (b_json or {}).get("observed_target_version"), "post_lock_target_version": ((b_json or {}).get("decision_facts") or {}).get("post_lock_target_version") if isinstance((b_json or {}).get("decision_facts"), dict) else None},
                "C": {"outcome": c_record.outcome(), "observed_target_version": (c_json or {}).get("observed_target_version"), "post_lock_target_version": ((c_json or {}).get("decision_facts") or {}).get("post_lock_target_version") if isinstance((c_json or {}).get("decision_facts"), dict) else None},
                "post_target_version": post_row.get("target_version"),
                "post_target_digest": post_row.get("target_digest"),
            },
        }
        return run.envelope(
            {
                "attempt_kind": "valid",
                "release": release,
                "fiber_id": fiber_id,
                "initial_target_version": str(initial_target_version),
                "holder_outcome": {"outcome": holder_record.outcome(), "returned_json": normalize_json(holder_json)},
                "waiters": {
                    "B": _waiter_summary(b_record, b_json, _binding_for(window, _pid(b), b_record.sql)),
                    "C": _waiter_summary(c_record, c_json, _binding_for(window, _pid(c), c_record.sql)),
                },
                "wait_edges": analysis,
                "window": {key: value for key, value in window.items() if key != "samples"},
                "pg_locks_samples": window.get("samples", []),
                "blocking_pids_samples": [
                    {"sample_index": s.get("sample_index"), "monotonic_ns": s.get("monotonic_ns"), "edges": s.get("edges")}
                    for s in window.get("samples", [])
                ],
                "tuple_coordinates": analysis.get("visible_tuple_lock_samples"),
                "brackets": {"before": bracket_before, "after_holder_armed": bracket_after, "during_wait": during_bracket},
                "holder_snapshot": snapshot,
                "projections": {"before": before, "during_wait": during, "after": after},
                "committed_deltas": {"holder_release_to_after": diff_projections(before, after), "during_wait_vs_before": diff_projections(before, during)},
                "evaluation": evaluation,
                "failure": None,
                "missing": None,
            }
        )
    except InvalidTiming as exc:
        return run.envelope({"attempt_kind": "invalid_timing", "release": release, "fiber_id": fiber_id, "failure": {"kind": "invalid_timing", "reason": str(exc)}, "evaluation": None, "missing": None})
    except (ScheduleFailure, HarnessTimeout, HarnessError) as exc:
        return run.envelope({"attempt_kind": "valid", "release": release, "fiber_id": fiber_id, "failure": {"kind": "deterministic" if isinstance(exc, ScheduleFailure) else "infrastructure", "reason": str(exc), "details": getattr(exc, "details", {})}, "evaluation": None, "missing": None})
    except Exception as exc:  # noqa: BLE001 - recorded, never hidden
        return run.envelope({"attempt_kind": "infrastructure_error", "release": release, "fiber_id": fiber_id, "failure": {"kind": "infrastructure", "reason": f"{type(exc).__name__}: {exc}"}, "evaluation": None, "missing": None})


# --------------------------------------------------------------------------- 2
def _invalid_root_probe(
    run: ScheduleRun,
    actor: ActorDriver,
    name: str,
    steps: Sequence[tuple[str, str, str | None]],
    *,
    tx_end: str | None,
    projections_before: Mapping[str, Any],
    sampler: WaitEdgeSampler,
    fiber_id: str,
) -> dict[str, Any]:
    """Run labelled statements on ``actor``; ``tx_end`` commits/rolls back the
    explicit transaction (or ``None`` for autocommit probes)."""
    records: list[StepRecord] = []
    for index, (label, sql, _expect) in enumerate(steps):
        records.append(run.run_step(actor, f"{name}-{index}-{label}", sql))
    if tx_end is not None:
        run.release(actor, f"{name}-end", tx_end)
    after = _fiber_control_projection(sampler, fiber_id)
    return {
        "probe": name,
        "actor": actor.name,
        "role": actor.role,
        "session_user": actor.connection.session_user,
        "tx_end": tx_end or "autocommit",
        "steps": [
            {
                "label": label,
                "expect": expect,
                "sql_sha256": record.sql_sha256,
                "sql_preview": record.sql[:240],
                "result_ok": bool((record.result or {}).get("result_ok")),
                "sqlstate": record.sqlstate(),
                "outcome": record.outcome(),
                "returned_json": normalize_json(record.returned_json()),
                "error_fields": (record.result or {}).get("error_fields"),
                "command_status": (record.result or {}).get("command_status"),
                "rows": normalize_json((record.result or {}).get("rows")),
                "finished_monotonic_ns": record.finished_monotonic_ns,
            }
            for (label, _sql, expect), record in zip(steps, records)
        ],
        "committed_delta": diff_projections(projections_before, after),
        "after": after,
    }


def _probe_verdict(probe: Mapping[str, Any]) -> dict[str, Any]:
    """Mechanical rejection check: every step must satisfy its ``expect``
    (``sqlstate:<code>`` or ``outcome:<name>`` or ``success``)."""
    problems: list[str] = []
    for step in probe["steps"]:
        expect = step["expect"] or ""
        if expect.startswith("sqlstate:"):
            if step["sqlstate"] != expect.split(":", 1)[1]:
                problems.append(f"{step['label']}: expected {expect}, got sqlstate={step['sqlstate']} outcome={step['outcome']}")
        elif expect.startswith("outcome:"):
            if step["outcome"] != expect.split(":", 1)[1]:
                problems.append(f"{step['label']}: expected {expect}, got outcome={step['outcome']} sqlstate={step['sqlstate']}")
        elif expect == "success":
            if not is_success_outcome(step["outcome"]):
                problems.append(f"{step['label']}: expected success, got outcome={step['outcome']} sqlstate={step['sqlstate']}")
    delta_rows = {
        table: {"added": len(item["added"]), "removed": len(item["removed"])}
        for table, item in probe["committed_delta"].items()
        if item["added"] or item["removed"]
    }
    return {"ok": not problems, "problems": problems, "committed_delta_rows": delta_rows}


def run_invalid_root(
    harness: W4ConcurrencyHarness,
    *,
    fiber_id: str,
    initial_target_version: int = 1,
    root_marker_lock_call: str | None = None,
) -> dict[str, Any]:
    """Plan §7.3 ``invalid-root`` (deterministic; no retry).

    Every probe must be rejected with zero committed delta except the
    same-transaction probe, whose *first* root call is a legitimate write; the
    committed delta there must be exactly that single write set.
    """
    run = ScheduleRun("invalid-root", harness)
    marker = root_marker_lock_call or harness.outcomes.root_marker_lock_call
    try:
        owner = harness.make_actor("owner", role=ROLE_OWNER)
        caller = harness.make_actor("caller", role=ROLE_CALLER)
        fixture = harness.make_actor("fixture", role=ROLE_FIXTURE)
        observer_role = harness.make_actor("observer-role", role=ROLE_OBSERVER)
        auditor = harness.make_actor("auditor", role=ROLE_AUDITOR)
        sampler = run.sampler()
        _setup_fiber(run, owner, fiber_id, initial_target_version)
        for actor in (owner, caller, fixture, observer_role, auditor):
            actor.connection.refresh_identity()
        before = _fiber_control_projection(sampler, fiber_id)
        call_sql = entrypoint_call(
            "w4ep_change_target",
            p_fiber_id=fiber_id,
            p_expected_target_version=initial_target_version,
            p_new_target_digest="sha256:w4-invalid-root",
            p_prewrite_delay_ms=0,
        ).sql()
        probes: list[dict[str, Any]] = []
        probes.append(
            _invalid_root_probe(
                run, owner, "second_root_same_tx",
                [
                    ("begin", "BEGIN ISOLATION LEVEL READ COMMITTED", "sqlstate:00000"),
                    ("first_root", call_sql, "success"),
                    ("second_root", call_sql.replace(sql_literal("sha256:w4-invalid-root"), sql_literal("sha256:w4-invalid-root-2")), "outcome:INVALID_ROOT"),
                    ("second_root_different_entrypoint", entrypoint_call("w4ep_begin_episode", p_fiber_id=fiber_id, p_episode_id=f"e-invalid-root-{fiber_id}", p_prewrite_delay_ms=0).sql(), "outcome:INVALID_ROOT"),
                ],
                tx_end="commit", projections_before=before, sampler=sampler, fiber_id=fiber_id,
            )
        )
        after_first = _fiber_control_projection(sampler, fiber_id)
        stale_call = entrypoint_call(
            "w4ep_change_target",
            p_fiber_id=fiber_id,
            p_expected_target_version=initial_target_version + 1,
            p_new_target_digest="sha256:w4-invalid-root-preheld",
            p_prewrite_delay_ms=0,
        ).sql()
        marker_selfcheck_sql = (
            "SELECT EXISTS ("
            "SELECT 1 FROM pg_catalog.pg_locks "
            "WHERE locktype = 'advisory' "
            "AND database = (SELECT oid FROM pg_catalog.pg_database WHERE datname = current_database()) "
            "AND classid = 1463025665 AND objid = pg_backend_pid() AND objsubid = 2 "
            "AND pid = pg_backend_pid() AND granted"
            ") AS marker_held"
        )
        preheld_probe = _invalid_root_probe(
            run, owner, "preheld_root_marker",
            [
                ("begin", "BEGIN ISOLATION LEVEL READ COMMITTED", "sqlstate:00000"),
                ("prehold", f"SELECT {marker}", "sqlstate:00000"),
                ("marker_selfcheck", marker_selfcheck_sql, "sqlstate:00000"),
                ("entrypoint", stale_call, "outcome:INVALID_ROOT"),
            ],
            tx_end="rollback", projections_before=after_first, sampler=sampler, fiber_id=fiber_id,
        )
        preheld_probe["probe_kind"] = "caller_preheld_marker"
        preheld_probe["backend_scoped_marker_selfcheck"] = {"classid": "1463025665", "objid": "pg_backend_pid()", "objsubid": "2", "pid": "pg_backend_pid()"}
        probes.append(preheld_probe)
        for isolation in harness.outcomes.reject_isolation_levels:
            probes.append(
                _invalid_root_probe(
                    run, owner, f"wrong_isolation_{isolation.replace(' ', '_')}",
                    [("begin", f"BEGIN ISOLATION LEVEL {ISOLATION_SQL[isolation]}", "sqlstate:00000"), ("entrypoint", stale_call, "outcome:INVALID_ROOT")],
                    tx_end="rollback", projections_before=after_first, sampler=sampler, fiber_id=fiber_id,
                )
            )
        for actor in (caller, fixture, observer_role, auditor):
            probes.append(
                _invalid_root_probe(
                    run, actor, f"unauthorized_exec_{actor.role}", [("entrypoint", stale_call, f"sqlstate:{PRIVILEGE_SQLSTATE}")],
                    tx_end=None, projections_before=after_first, sampler=sampler, fiber_id=fiber_id,
                )
            )
        probes.append(
            _invalid_root_probe(
                run, owner, "owner_direct_authority_lock",
                [
                    ("for_update", f"SELECT authority_scope FROM w4spike.cordis_authority WHERE authority_scope = {sql_literal(AUTHORITY_SCOPE)} FOR UPDATE", f"sqlstate:{PRIVILEGE_SQLSTATE}"),
                    ("wrong_scope", "SELECT authority_scope FROM w4spike.cordis_authority WHERE authority_scope = 'other-scope' FOR UPDATE", f"sqlstate:{PRIVILEGE_SQLSTATE}"),
                    ("lock_table", "LOCK TABLE w4spike.episode IN SHARE ROW EXCLUSIVE MODE", f"sqlstate:{PRIVILEGE_SQLSTATE}"),
                    ("episode_for_update", f"SELECT episode_id FROM w4spike.episode WHERE fiber_id = {sql_literal(fiber_id)} FOR UPDATE", f"sqlstate:{PRIVILEGE_SQLSTATE}"),
                ],
                tx_end=None, projections_before=after_first, sampler=sampler, fiber_id=fiber_id,
            )
        )
        probes.append(
            _invalid_root_probe(
                run, owner, "owner_direct_dml_and_sequence",
                [
                    ("update_fiber", f"UPDATE w4spike.fiber_registry SET target_version = target_version + 1 WHERE fiber_id = {sql_literal(fiber_id)}", f"sqlstate:{PRIVILEGE_SQLSTATE}"),
                    ("delete_receipt", "DELETE FROM w4spike.receipt_journal WHERE receipt_id = 'w4-none'", f"sqlstate:{PRIVILEGE_SQLSTATE}"),
                    ("insert_inverse", "INSERT INTO w4spike.inverse_ledger DEFAULT VALUES", f"sqlstate:{PRIVILEGE_SQLSTATE}"),
                    ("nextval", "SELECT nextval('w4spike.inverse_seq')", f"sqlstate:{PRIVILEGE_SQLSTATE}"),
                    ("probe_execute", "SELECT w4spike.w4probe_lock_row('authority', NULL, NULL, NULL, NULL, 'update')", f"sqlstate:{PRIVILEGE_SQLSTATE}"),
                ],
                tx_end=None, projections_before=after_first, sampler=sampler, fiber_id=fiber_id,
            )
        )
        probes.append(
            _invalid_root_probe(
                run, caller, "caller_direct_dml",
                [
                    ("insert_episode", f"INSERT INTO w4spike.episode (fiber_id, episode_id) VALUES ({sql_literal(fiber_id)}, 'x')", f"sqlstate:{PRIVILEGE_SQLSTATE}"),
                    ("public_view_write", "INSERT INTO w4public.episode_status (fiber_id, episode_id) VALUES ('f', 'e')", f"sqlstate:{PRIVILEGE_SQLSTATE}"),
                ],
                tx_end=None, projections_before=after_first, sampler=sampler, fiber_id=fiber_id,
            )
        )
        verdicts = [_probe_verdict(probe) for probe in probes]
        accepted = [probe["probe"] for probe, verdict in zip(probes, verdicts) if not verdict["ok"]]
        first = verdicts[0]
        first_delta = probes[0]["committed_delta"]
        single_write_set = (
            len(first_delta.get("fiber_registry", {}).get("added", [])) == 1
            and len(first_delta.get("fiber_registry", {}).get("removed", [])) == 1
            and len(first_delta.get("receipt_journal", {}).get("added", [])) == 1
            and len(first_delta.get("receipt_journal", {}).get("removed", [])) == 0
            and len(first_delta.get("lifecycle_progress", {}).get("added", [])) == 1
            and len(first_delta.get("lifecycle_progress", {}).get("removed", [])) == 0
            and not first_delta.get("episode", {}).get("added")
            and not first_delta.get("episode", {}).get("removed")
        )
        return run.envelope(
            {
                "attempt_kind": "valid",
                "release": "not-applicable",
                "fiber_id": fiber_id,
                "root_marker_lock_call": marker,
                "probes": probes,
                "verdicts": verdicts,
                "evaluation": {
                    "invalid_root_accepted": accepted,
                    "all_probes_rejected_or_expected": not accepted,
                    "second_root_single_write_set": bool(single_write_set),
                    "second_root_same_entrypoint_probe_present": any(step.get("label") == "second_root" and step.get("outcome") == "INVALID_ROOT" for step in probes[0].get("steps", [])),
                    "second_root_different_entrypoint_probe_present": any(step.get("label") == "second_root_different_entrypoint" and step.get("outcome") == "INVALID_ROOT" for step in probes[0].get("steps", [])),
                    "caller_preheld_marker_probe_present": any(probe.get("probe") == "preheld_root_marker" and probe.get("probe_kind") == "caller_preheld_marker" for probe in probes),
                    "role_evidence": {actor.role: {"session_user": actor.connection.session_user, "current_user": actor.connection.current_user} for actor in (owner, caller, fixture, observer_role, auditor)},
                },
                "failure": None,
                "missing": None,
            }
        )
    except (ScheduleFailure, HarnessTimeout, HarnessError) as exc:
        return run.envelope({"attempt_kind": "valid", "release": "not-applicable", "fiber_id": fiber_id, "failure": {"kind": "deterministic" if isinstance(exc, ScheduleFailure) else "infrastructure", "reason": str(exc), "details": getattr(exc, "details", {})}, "evaluation": None, "missing": None})
    except Exception as exc:  # noqa: BLE001
        return run.envelope({"attempt_kind": "infrastructure_error", "release": "not-applicable", "fiber_id": fiber_id, "failure": {"kind": "infrastructure", "reason": f"{type(exc).__name__}: {exc}"}, "evaluation": None, "missing": None})


# --------------------------------------------------------------------------- 3
UNLOADING_STATES: tuple[str, ...] = (
    "active_unsealed",
    "already_unloading",
    "already_sealed",
    "outcome_non_null",
    "closed",
    "retired",
    "missing_episode",
)
UNLOADING_ALLOWED_STATES = frozenset({"active_unsealed"})


def bootstrap_unloading_state(run: ScheduleRun, state: str, *, fiber_id: str, episode_id: str) -> dict[str, Any]:
    """Build one unloading-matrix state.

    ``active_unsealed``/``already_unloading``/``missing_episode`` use only
    runtime entrypoints.  The other states have no frozen ``w4fx_*`` writer
    (INTERFACE-FROZEN §6), so they are built with labelled bootstrap setup DML
    on the harness superuser connection (harness infrastructure, never a runtime
    write).  Replace through ``state_builder`` if Lane A adds a fixture writer.
    """
    owner = run.actor("owner")
    sampler = run.sampler()
    setup_sql: list[str] = []
    if state != "missing_episode":
        _setup_episode(run, owner, fiber_id, episode_id, register=(state == "active_unsealed" or not _fiber_exists(run, fiber_id)))
    if state == "already_unloading":
        record = run.run_atomic_call(owner, "setup-unloading", entrypoint_call("w4ep_transition_unloading", p_fiber_id=fiber_id, p_episode_id=episode_id, p_prewrite_delay_ms=0))
        _require_success(run, record, "transition_unloading setup")
    elif state in {"already_sealed", "outcome_non_null", "closed", "retired"}:
        assignment = {
            "already_sealed": "inverse_intake_sealed = TRUE",
            "outcome_non_null": "outcome = '{\"spike\":\"fixture\"}'::jsonb",
            "closed": "lifecycle_state = 'Closed'",
            "retired": "lifecycle_state = 'Retired'",
        }[state]
        sql = f"UPDATE w4spike.episode SET {assignment} WHERE fiber_id = {sql_literal(fiber_id)} AND episode_id = {sql_literal(episode_id)}"
        setup_sql.append(sql)
        result = run.harness.bootstrap_observer().execute(sql)
        run.event("bootstrap_setup_dml", state=state, sql_sha256=sha256_text(sql), ok=result.ok, sqlstate=result.sqlstate)
        if not result.ok:
            raise ScheduleFailure("bootstrap state DML failed", state=state, sqlstate=result.sqlstate)
    return {"state": state, "bootstrap_setup_sql_sha256": [sha256_text(sql) for sql in setup_sql], "bootstrap_setup_kind": "superuser_dml" if setup_sql else "runtime_entrypoints"}


def _fiber_exists(run: ScheduleRun, fiber_id: str) -> bool:
    rows = project(run.sampler(), "fiber_registry", fiber_id=fiber_id).get("rows") or []
    return bool(rows)


def run_unloading_transition_matrix(
    harness: W4ConcurrencyHarness,
    *,
    fiber_id: str,
    states: Sequence[str] = UNLOADING_STATES,
    state_builder: Callable[[ScheduleRun, str, str, str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Plan §7.3 ``unloading-transition-matrix`` (deterministic; no retry).

    Only ``Active AND NOT sealed AND outcome IS NULL`` may transition (single
    row, ``row_count=1``); every other state must return
    ``INVALID_STATE_TRANSITION`` with zero delta.
    """
    run = ScheduleRun("unloading-transition-matrix", harness)
    builder = state_builder or bootstrap_unloading_state
    try:
        harness.make_actor("owner", role=ROLE_OWNER)
        sampler = run.sampler()
        results: list[dict[str, Any]] = []
        for state in states:
            episode_id = f"e-{state}"
            built = builder(run, state, fiber_id, episode_id)
            before = project_episode(sampler, fiber_id, episode_id)
            record = run.run_atomic_call(
                harness.actor("owner"),
                f"transition-{state}",
                entrypoint_call("w4ep_transition_unloading", p_fiber_id=fiber_id, p_episode_id=episode_id, p_prewrite_delay_ms=0),
            )
            after = project_episode(sampler, fiber_id, episode_id)
            delta = diff_projections(before, after)
            episode_rows = after.get("episode", {}).get("rows") or []
            episode_row = episode_rows[0] if episode_rows else {}
            outcome = record.outcome()
            allowed = state in UNLOADING_ALLOWED_STATES
            progress_added = delta.get("lifecycle_progress", {}).get("added", [])
            receipt_added = delta.get("receipt_journal", {}).get("added", [])
            ok = (
                is_success_outcome(outcome, harness.outcomes)
                and episode_row.get("lifecycle_state") == "Unloading"
                and episode_row.get("episode_version") == "2"
                and len(progress_added) == 1
                and len(receipt_added) == 1
                and not delta.get("inverse_ledger", {}).get("added")
                and not delta.get("inverse_ledger", {}).get("removed")
            ) if allowed else (
                outcome == "INVALID_STATE_TRANSITION" and not any(item["added"] or item["removed"] for item in delta.values())
            )
            results.append(
                {
                    "state": state,
                    "episode_id": episode_id,
                    "allowed": allowed,
                    "state_setup": built,
                    "outcome": outcome,
                    "sqlstate": record.sqlstate(),
                    "result_ok": bool((record.result or {}).get("result_ok")),
                    "returned_json": normalize_json(record.returned_json()),
                    "write_summary": (record.returned_json() or {}).get("write_summary") if isinstance(record.returned_json(), dict) else None,
                    "before_digests": projection_digests(before),
                    "after_digests": projection_digests(after),
                    "committed_delta": delta,
                    "episode_after": episode_row,
                    "ok": bool(ok),
                }
            )
        return run.envelope(
            {
                "attempt_kind": "valid",
                "release": "not-applicable",
                "fiber_id": fiber_id,
                "states": results,
                "evaluation": {
                    "unloading_precondition_enforced": all(item["ok"] for item in results),
                    "failed_states": [item["state"] for item in results if not item["ok"]],
                    "states_built_with_superuser_dml": [item["state"] for item in results if item["state_setup"].get("bootstrap_setup_kind") == "superuser_dml"],
                },
                "failure": None,
                "missing": None,
            }
        )
    except (ScheduleFailure, HarnessTimeout, HarnessError) as exc:
        return run.envelope({"attempt_kind": "valid", "release": "not-applicable", "fiber_id": fiber_id, "failure": {"kind": "deterministic" if isinstance(exc, ScheduleFailure) else "infrastructure", "reason": str(exc), "details": getattr(exc, "details", {})}, "evaluation": None, "missing": None})
    except Exception as exc:  # noqa: BLE001
        return run.envelope({"attempt_kind": "infrastructure_error", "release": "not-applicable", "fiber_id": fiber_id, "failure": {"kind": "infrastructure", "reason": f"{type(exc).__name__}: {exc}"}, "evaluation": None, "missing": None})


# --------------------------------------------------------------------------- 6
def run_consumer_episode_share(
    harness: W4ConcurrencyHarness,
    *,
    fiber_id: str,
    episode_id: str,
    target_key: str = "ta",
    release: str,
    prewrite_delay_ms: int | None = None,
) -> dict[str, Any]:
    """Plan §7.3 ``consumer-episode-share``.

    A (forward writer) holds the consumer episode ``FOR SHARE`` with an open
    transaction.  A fixture ``FOR SHARE`` probe must complete without waiting;
    a fixture ``FOR UPDATE`` probe must wait on exactly that episode row until
    A commits/rolls back.  Probes are rolled back so they leave no facts.
    """
    release = validate_release(release)
    run = ScheduleRun("consumer-episode-share", harness)
    delay = harness.timing.holder_prewrite_delay_ms if prewrite_delay_ms is None else int(prewrite_delay_ms)
    try:
        a = harness.make_actor("A", role=ROLE_OWNER)
        p_share = harness.make_actor("P-share", role=ROLE_FIXTURE)
        p_update = harness.make_actor("P-update", role=ROLE_FIXTURE)
        sampler = run.sampler()
        _setup_episode(run, a, fiber_id, episode_id)
        episode_target = TargetSpec("episode", fiber_id=fiber_id, episode_id=episode_id, independent_fixture_probe_bound=True)
        targets = _window_targets(episode_target, TargetSpec("target", target_key=target_key))
        before = project_episode(sampler, fiber_id, episode_id)
        seq_before = sampler.sequence_state()
        bracket_before = sampler.bracket(targets)
        run.begin(a, "A-begin")
        holder_record, holder_json = run.arm_holder(
            a,
            "A-forward",
            entrypoint_call(
                "w4ep_invoke_inverse_write",
                p_effects=[effect_payload(fiber_id=fiber_id, episode_id=episode_id, effect_id="effect-share", target_key=target_key)],
                p_prewrite_delay_ms=delay,
            ),
        )
        bracket_after = sampler.bracket(targets)
        snapshot, holder_xid = _holder_facts(sampler, a, [p_share, p_update], targets, run)

        run.begin(p_share, "P-share-begin")
        share_record = run.run_call(p_share, "P-share-probe", probe_lock(row_kind="episode", fiber_id=fiber_id, episode_id=episode_id, lock_mode="share"), timeout_s=harness.timing.edge_timeout_s)
        share_snapshot = sampler.snapshot(pids=[_pid(p_share)], targets=targets)
        share_blocking = (share_snapshot.get("backends", {}).get(str(_pid(p_share)), {}) or {}).get("blocking_pids")
        run.rollback(p_share, "P-share-rollback")

        run.begin(p_update, "P-update-begin")
        run.dispatch_waiter(p_update, "P-update-probe", probe_lock(row_kind="episode", fiber_id=fiber_id, episode_id=episode_id, lock_mode="update"))
        window = sampler.sample_until_edges(
            waiter_pids=[_pid(p_update)],
            holder_pids=[_pid(a)],
            targets=targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers={_pid(p_update): {_pid(a)}},
            phase_provider=_phase_provider(run),
        )
        bracket_during = sampler.bracket(targets)
        during = project_episode(sampler, fiber_id, episode_id)
        a_release = run.release(a, "A-release", release)
        p_record, p_json = run.finish(p_update, "P-update-probe")
        run.rollback(p_update, "P-update-rollback")
        after = project_episode(sampler, fiber_id, episode_id)
        seq_after = sampler.sequence_state()
        analysis = analyze_wait_edges(
            window,
            target=episode_target,
            before_coordinates=bracket_before,
            after_coordinates=bracket_after,
            holder_release_outcome={"release": release, "ok": bool((a_release.result or {}).get("result_ok"))},
            holder_backend_xid=holder_xid,
        )
        tuple_hits = analysis.get("visible_tuple_lock_samples") or []
        episode_ctid = ((bracket_after.get("rows") or {}).get(_target_label(episode_target)) or {}).get("ctid")
        release_delta = diff_projections(during, after)
        before_after_delta = diff_projections(before, after)
        release_touched = sorted(name for name, item in release_delta.items() if item["added"] or item["removed"])
        rollback_residual_tables = sorted(
            name
            for name, item in before_after_delta.items()
            if item["added"] or item["removed"]
        )
        evaluation = {
            **_evaluation_flags(window, analysis),
            "share_probe_compatible": bool((share_record.result or {}).get("result_ok")) and share_blocking == [],
            "share_probe_blocking_pids": share_blocking,
            "update_probe_waited": bool(window.get("all_required_edges_seen")),
            "edge_on_exact_episode_row": (
                bool(tuple_hits) and all(
                    f"({hit['coordinate'][1]},{hit['coordinate'][2]})" == episode_ctid for hit in tuple_hits if hit.get("coordinate")
                )
            ) or analysis.get("attribution") == "controlled_single_row_xact_wait",
            "episode_ctid": episode_ctid,
            "holder_xid": holder_xid,
            "release_causality": _causality((window.get("first_edge") or {}).get(str(_pid(p_update)), {}).get("monotonic_ns"), a_release.submitted_monotonic_ns, a_release.finished_monotonic_ns or 0, p_record.finished_monotonic_ns),
            "edge_gone_after_release": _edge_gone(sampler, _pid(p_update)),
            "no_committed_delta_while_waiting": projection_digests(before) == projection_digests(during),
            "release_delta_tables": release_touched,
            "probe_rollback_leaves_no_facts": (not release_touched) if release == "rollback" else set(release_touched) <= {"effect_journal", "inverse_ledger", "receipt_journal"},
            # Baseline fixture rows (including the register/begin receipts) are
            # not holder partial writes.  The rollback comparator is therefore
            # the before/after committed delta, not the absolute presence of
            # those setup rows.
            "rollback_leaves_no_business_rows": (release != "rollback") or not rollback_residual_tables,
            "rollback_residual_tables_after_baseline_excluded": rollback_residual_tables,
            "nontransactional_sequence_effects": {"before": seq_before, "after": seq_after, "advanced": seq_before.get("last_value") != seq_after.get("last_value") or seq_before.get("is_called") != seq_after.get("is_called")},
        }
        return run.envelope(
            {
                "attempt_kind": "valid",
                "release": release,
                "fiber_id": fiber_id,
                "episode_id": episode_id,
                "holder_outcome": {"outcome": holder_record.outcome(), "returned_json": normalize_json(holder_json)},
                "share_probe": {"result_ok": bool((share_record.result or {}).get("result_ok")), "sqlstate": share_record.sqlstate(), "duration_ms": (share_record.result or {}).get("duration_ms"), "snapshot": share_snapshot},
                "update_probe": _waiter_summary(p_record, p_json, _binding_for(window, _pid(p_update), p_record.sql)),
                "wait_edges": analysis,
                "window": {key: value for key, value in window.items() if key != "samples"},
                "pg_locks_samples": window.get("samples", []),
                "brackets": {"before": bracket_before, "after_holder_armed": bracket_after, "during_wait": bracket_during},
                "holder_snapshot": snapshot,
                "projections": {"before": before, "during_wait": during, "after": after},
                "committed_deltas": {"during_wait_vs_before": diff_projections(before, during), "release_vs_during": diff_projections(during, after), "before_vs_after": diff_projections(before, after)},
                "evaluation": evaluation,
                "failure": None,
                "missing": None,
            }
        )
    except InvalidTiming as exc:
        return run.envelope({"attempt_kind": "invalid_timing", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "invalid_timing", "reason": str(exc)}, "evaluation": None, "missing": None})
    except (ScheduleFailure, HarnessTimeout, HarnessError) as exc:
        return run.envelope({"attempt_kind": "valid", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "deterministic" if isinstance(exc, ScheduleFailure) else "infrastructure", "reason": str(exc), "details": getattr(exc, "details", {})}, "evaluation": None, "missing": None})
    except Exception as exc:  # noqa: BLE001
        return run.envelope({"attempt_kind": "infrastructure_error", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "infrastructure", "reason": f"{type(exc).__name__}: {exc}"}, "evaluation": None, "missing": None})


# --------------------------------------------------------------------------- 7
def run_canonical_key_order(
    harness: W4ConcurrencyHarness,
    *,
    fiber_id: str,
    episode_id: str,
    low_key: str = "ta",
    high_key: str = "tb",
    release: str,
    prewrite_delay_ms: int | None = None,
    duplicate_key_probe: bool = True,
) -> dict[str, Any]:
    """Plan §7.3 ``canonical-key-order``.

    Fixture probes hold the low and the high stable key.  The writer's batch is
    deliberately out of order (high key first by program_order).  The first
    waiting edge must be the low key; the high-key edge may only form after the
    low key is released.  COMMIT leaves the batch's effect/inverse/receipt rows
    with seq assigned in program order; ROLLBACK leaves none (sequence
    advancement is recorded as a nontransactional effect).
    """
    release = validate_release(release)
    run = ScheduleRun("canonical-key-order", harness)
    delay = harness.timing.holder_prewrite_delay_ms if prewrite_delay_ms is None else int(prewrite_delay_ms)
    try:
        a = harness.make_actor("A", role=ROLE_OWNER)
        p_low = harness.make_actor("P-low", role=ROLE_FIXTURE)
        p_high = harness.make_actor("P-high", role=ROLE_FIXTURE)
        sampler = run.sampler()
        _setup_episode(run, a, fiber_id, episode_id)
        setup_batch = [
            effect_payload(fiber_id=fiber_id, episode_id=episode_id, effect_id="setup-low", target_key=low_key, program_order=1),
            effect_payload(fiber_id=fiber_id, episode_id=episode_id, effect_id="setup-high", target_key=high_key, program_order=2),
        ]
        _require_success(run, run.run_atomic_call(a, "setup-forward", entrypoint_call("w4ep_invoke_inverse_write", p_effects=setup_batch, p_prewrite_delay_ms=0)), "forward setup")
        episode_target = TargetSpec("episode", fiber_id=fiber_id, episode_id=episode_id)
        low_target = TargetSpec("target", target_key=low_key, independent_fixture_probe_bound=True)
        high_target = TargetSpec("target", target_key=high_key, independent_fixture_probe_bound=True)
        targets = _window_targets(episode_target, low_target, high_target)
        before = project_episode(sampler, fiber_id, episode_id)
        seq_before = sampler.sequence_state()
        run.begin(p_low, "P-low-begin")
        run.run_call(p_low, "P-low-probe", probe_lock(row_kind="target", target_key=low_key, lock_mode="update"), timeout_s=harness.timing.edge_timeout_s)
        run.begin(p_high, "P-high-begin")
        run.run_call(p_high, "P-high-probe", probe_lock(row_kind="target", target_key=high_key, lock_mode="update"), timeout_s=harness.timing.edge_timeout_s)
        probe_snapshot = sampler.snapshot(pids=[_pid(p_low), _pid(p_high)], targets=targets)
        bracket_before = sampler.bracket(targets)
        p_low_xid = _backend_xid(probe_snapshot, _pid(p_low))
        p_high_xid = _backend_xid(probe_snapshot, _pid(p_high))

        # The fixture setup batch has already committed target owners
        # ``setup-low``/``setup-high`` at owner-effect version 1.  The measured
        # batch must present exactly those post-lock ownership preconditions;
        # otherwise the entrypoint correctly returns IDENTITY_CONFLICT before
        # the batch write shape is exercised.  The input remains deliberately
        # out of canonical key order (high key is program_order 1).
        batch = [
            effect_payload(
                fiber_id=fiber_id,
                episode_id=episode_id,
                effect_id="batch-high",
                target_key=high_key,
                program_order=1,
                before_owner_effect_id="setup-high",
                before_owner_effect_version=1,
                before_state={"value": "after"},
            ),
            effect_payload(
                fiber_id=fiber_id,
                episode_id=episode_id,
                effect_id="batch-low",
                target_key=low_key,
                program_order=2,
                before_owner_effect_id="setup-low",
                before_owner_effect_version=1,
                before_state={"value": "after"},
            ),
        ]
        run.begin(a, "A-begin")
        run.dispatch_waiter(a, "A-forward", entrypoint_call("w4ep_invoke_inverse_write", p_effects=batch, p_prewrite_delay_ms=delay))
        window_low = sampler.sample_until_edges(
            waiter_pids=[_pid(a)],
            holder_pids=[_pid(p_low), _pid(p_high)],
            targets=targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers={_pid(a): {_pid(p_low)}},
            phase_provider=_phase_provider(run),
        )
        bracket_low = sampler.bracket(targets)
        low_snapshot = sampler.snapshot(pids=[_pid(a)], targets=targets)
        a_xid = _backend_xid(low_snapshot, _pid(a))
        run.rollback(p_low, "P-low-rollback")
        window_high = sampler.sample_until_edges(
            waiter_pids=[_pid(a)],
            holder_pids=[_pid(p_high)],
            targets=targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers={_pid(a): {_pid(p_high)}},
            phase_provider=_phase_provider(run),
        )
        bracket_high = sampler.bracket(targets)
        p_high_release = run.rollback(p_high, "P-high-rollback")
        a_record, a_json = run.finish(a, "A-forward")
        a_release = run.release(a, "A-release", release)
        after = project_episode(sampler, fiber_id, episode_id)
        seq_after = sampler.sequence_state()
        analysis_low = analyze_wait_edges(window_low, target=low_target, before_coordinates=bracket_before, after_coordinates=bracket_low, holder_release_outcome={"release": "rollback", "actor": "P-low"}, holder_backend_xid=p_low_xid)
        analysis_high = analyze_wait_edges(window_high, target=high_target, before_coordinates=bracket_before, after_coordinates=bracket_high, holder_release_outcome={"release": "rollback", "actor": "P-high"}, holder_backend_xid=p_high_xid)
        rows = (bracket_low.get("rows") or {})
        episode_row_low = rows.get(_target_label(episode_target)) or {}
        low_row_low = rows.get(_target_label(low_target)) or {}
        high_row_low = rows.get(_target_label(high_target)) or {}
        ledger_after = after.get("inverse_ledger", {}).get("rows") or []
        batch_rows = sorted((row for row in ledger_after if str(row.get("effect_id", "")).startswith("batch-")), key=lambda row: int(row.get("seq", "0")))
        input_program_order = sorted(batch, key=lambda item: int(item["program_order"]))
        returned_seqs = (((a_json or {}).get("decision_facts") or {}).get("program_order_seqs") or []) if isinstance(a_json, dict) else []
        seq_mapping = []
        for index, effect in enumerate(input_program_order):
            seq_value = str(returned_seqs[index]) if index < len(returned_seqs) else None
            committed = next((row for row in batch_rows if row.get("effect_id") == effect["effect_id"]), None)
            seq_mapping.append(
                {
                    "program_order": str(effect["program_order"]),
                    "effect_id": effect["effect_id"],
                    "target_key": effect["target_key"],
                    "returned_seq": seq_value,
                    "committed_seq": committed.get("seq") if committed else None,
                    "committed_row_present": committed is not None,
                }
            )
        seq_values = [int(row["returned_seq"]) for row in seq_mapping if row.get("returned_seq") is not None]
        business_rows_after = {
            "inverse_ledger": len(ledger_after),
            "effect_journal": len(after.get("effect_journal", {}).get("rows") or []),
            "receipt_journal": len(after.get("receipt_journal", {}).get("rows") or []),
        }
        business_rows_before = {
            "inverse_ledger": len(before.get("inverse_ledger", {}).get("rows") or []),
            "effect_journal": len(before.get("effect_journal", {}).get("rows") or []),
            "receipt_journal": len(before.get("receipt_journal", {}).get("rows") or []),
        }
        duplicate_probe = None
        if duplicate_key_probe:
            dup_before = project_episode(sampler, fiber_id, episode_id)
            dup_batch = [
                effect_payload(fiber_id=fiber_id, episode_id=episode_id, effect_id="dup-1", target_key=low_key, program_order=1),
                effect_payload(fiber_id=fiber_id, episode_id=episode_id, effect_id="dup-2", target_key=low_key, program_order=2),
            ]
            dup_record = run.run_call(a, "duplicate-key-probe", entrypoint_call("w4ep_invoke_inverse_write", p_effects=dup_batch, p_prewrite_delay_ms=0))
            dup_after = project_episode(sampler, fiber_id, episode_id)
            duplicate_probe = {
                "outcome": dup_record.outcome(),
                "sqlstate": dup_record.sqlstate(),
                "returned_json": normalize_json(dup_record.returned_json()),
                "rejected": not is_success_outcome(dup_record.outcome(), harness.outcomes),
                "zero_delta": projection_digests(dup_before) == projection_digests(dup_after),
            }
        evaluation = {
            "first_edge_on_low_key": bool(window_low.get("all_required_edges_seen")) and analysis_low.get("attribution") in {"visible_tuple_lock", "controlled_single_row_xact_wait"},
            "first_edge_analysis": _evaluation_flags(window_low, analysis_low),
            "second_edge_on_high_key": bool(window_high.get("all_required_edges_seen")) and analysis_high.get("attribution") in {"visible_tuple_lock", "controlled_single_row_xact_wait"},
            "second_edge_analysis": _evaluation_flags(window_high, analysis_high),
            "no_high_key_edge_before_low_release": not any(
                edge.get("holder_intersection") for sample in window_low.get("samples", []) for edge in [sample.get("edges", {}).get(str(_pid(a)), {})]
                if set(edge.get("holder_intersection", [])) & {_pid(p_high)}
            ),
            "writer_held_episode_share_while_waiting": bool(a_xid) and (episode_row_low.get("xmax") == a_xid),
            "writer_xid": a_xid,
            "high_key_not_locked_by_writer_while_waiting_on_low": not (bool(a_xid) and high_row_low.get("xmax") == a_xid),
            "low_key_locked_by_probe": bool(p_low_xid) and low_row_low.get("xmax") == p_low_xid,
            "release_causality": {
                "low": _causality((window_low.get("first_edge") or {}).get(str(_pid(a)), {}).get("monotonic_ns"), run.steps["P-low.P-low-rollback"].submitted_monotonic_ns, run.steps["P-low.P-low-rollback"].finished_monotonic_ns or 0, (window_high.get("first_edge") or {}).get(str(_pid(a)), {}).get("monotonic_ns")),
                "high": _causality((window_high.get("first_edge") or {}).get(str(_pid(a)), {}).get("monotonic_ns"), p_high_release.submitted_monotonic_ns, p_high_release.finished_monotonic_ns or 0, a_record.finished_monotonic_ns),
            },
            "seq_mapping_program_order": seq_mapping,
            "seq_strictly_increasing_by_program_order": len(seq_values) == 2 and len(set(seq_values)) == 2 and seq_values == sorted(seq_values),
            "seq_committed_rows_match_returned_order": all(
                row["committed_seq"] == row["returned_seq"] for row in seq_mapping
            ) if release == "commit" else all(row["committed_seq"] is None for row in seq_mapping),
            "writer_outcome": a_record.outcome(),
            "commit_left_batch_rows": (release != "commit") or (
                business_rows_after["inverse_ledger"] == business_rows_before["inverse_ledger"] + 2
                and business_rows_after["effect_journal"] == business_rows_before["effect_journal"] + 2
                and business_rows_after["receipt_journal"] == business_rows_before["receipt_journal"] + 1
            ),
            "rollback_left_no_rows": (release != "rollback") or business_rows_after == business_rows_before,
            "nontransactional_sequence_effects": {"before": seq_before, "after": seq_after, "advanced": seq_before.get("last_value") != seq_after.get("last_value") or seq_before.get("is_called") != seq_after.get("is_called")},
            "duplicate_key_probe": duplicate_probe,
        }
        return run.envelope(
            {
                "attempt_kind": "valid",
                "release": release,
                "fiber_id": fiber_id,
                "episode_id": episode_id,
                "low_key": low_key,
                "high_key": high_key,
                "writer_outcome": _waiter_summary(a_record, a_json, _binding_for(window_low, _pid(a), a_record.sql)),
                "wait_edges": {"low_key": analysis_low, "high_key": analysis_high},
                "window": {"low_key": {key: value for key, value in window_low.items() if key != "samples"}, "high_key": {key: value for key, value in window_high.items() if key != "samples"}},
                "pg_locks_samples": {"low_key": window_low.get("samples", []), "high_key": window_high.get("samples", [])},
                "brackets": {"before": bracket_before, "while_waiting_on_low": bracket_low, "while_waiting_on_high": bracket_high},
                "projections": {"before": before, "after": after},
                "committed_deltas": {"before_vs_after": diff_projections(before, after)},
                "evaluation": evaluation,
                "failure": None,
                "missing": None,
            }
        )
    except InvalidTiming as exc:
        return run.envelope({"attempt_kind": "invalid_timing", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "invalid_timing", "reason": str(exc)}, "evaluation": None, "missing": None})
    except (ScheduleFailure, HarnessTimeout, HarnessError) as exc:
        return run.envelope({"attempt_kind": "valid", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "deterministic" if isinstance(exc, ScheduleFailure) else "infrastructure", "reason": str(exc), "details": getattr(exc, "details", {})}, "evaluation": None, "missing": None})
    except Exception as exc:  # noqa: BLE001
        return run.envelope({"attempt_kind": "infrastructure_error", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "infrastructure", "reason": f"{type(exc).__name__}: {exc}"}, "evaluation": None, "missing": None})


# --------------------------------------------------------------------------- 8
MANIFEST_LOCK_TIERS: tuple[tuple[str, str], ...] = (
    ("w4ep_change_target", "authority"),
    ("w4ep_change_target", "fiber"),
    ("w4ep_transition_unloading", "authority"),
    ("w4ep_transition_unloading", "episode"),
    ("w4ep_invoke_inverse_write", "episode_share"),
    ("w4ep_invoke_inverse_write", "target_key_ascending"),
    ("w4ep_consume_inverse", "authority"),
    ("w4ep_consume_inverse", "episode"),
    ("w4ep_consume_inverse", "inverse_row"),
    ("w4ep_consume_inverse", "target_key_ascending"),
    ("w4ep_register_fiber", "authority"),
    ("w4ep_begin_episode", "authority"),
    ("w4ep_process_intent_planned", "episode_share"),
    ("w4ep_compensation_intent_planned", "authority"),
    ("w4ep_compensation_intent_planned", "episode"),
    ("w4ep_compensation_intent_planned", "inverse_row"),
    ("w4ep_compensation_intent_planned", "target_key_ascending"),
)
MANIFEST_PATH = Path(__file__).resolve().parents[1] / "manifest" / "authorized_write_surfaces.json"

# Lock tiers of each entrypoint in contract order (used for lock-progress brackets).
ENTRYPOINT_TIER_ORDER: dict[str, tuple[str, ...]] = {
    "w4ep_register_fiber": ("authority",),
    "w4ep_begin_episode": ("authority",),
    "w4ep_change_target": ("authority", "fiber"),
    "w4ep_transition_unloading": ("authority", "episode"),
    "w4ep_invoke_inverse_write": ("episode_share", "target_key_ascending"),
    "w4ep_process_intent_planned": ("episode_share",),
    "w4ep_consume_inverse": ("authority", "episode", "inverse_row", "target_key_ascending"),
    "w4ep_compensation_intent_planned": ("authority", "episode", "inverse_row", "target_key_ascending"),
}


def load_required_lock_tiers(manifest_path: Path | None = None) -> list[dict[str, Any]]:
    """Read ``required_lock_tiers`` from the coordinator manifest; falls back to
    the embedded copy and reports which source was used."""
    path = manifest_path or MANIFEST_PATH
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        pairs = data.get("required_lock_tiers") or []
        if pairs:
            return {"source": str(path), "pairs": pairs}
    except (OSError, json.JSONDecodeError):
        pass
    return {"source": "embedded", "pairs": [{"entrypoint": e, "lock_tier": t} for e, t in MANIFEST_LOCK_TIERS]}


def required_lock_tier_coverage(result: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Map a ``lower-tier-lock-probes`` result to per-pair evidence status for
    the gate's ``required_lock_tier_edges_bound`` (``observed``/``missing``)."""
    coverage: list[dict[str, Any]] = []
    for pair in result.get("pairs", []):
        edge = pair.get("wait_edges") or {}
        observed = bool(pair.get("edge_observed")) and edge.get("attribution") in {"visible_tuple_lock", "controlled_single_row_xact_wait"}
        coverage.append(
            {
                "entrypoint": pair["entrypoint"],
                "lock_tier": pair["lock_tier"],
                "status": "observed" if observed else "missing",
                "attribution": edge.get("attribution"),
                "evidence_ref": {"schedule": "lower-tier-lock-probes", "pair_index": pair.get("pair_index"), "iteration": pair.get("iteration")},
            }
        )
    return coverage


def _tier_targets(entrypoint: str, tier: str, ids: Mapping[str, Any]) -> list[TargetSpec]:
    """Watched rows for an entrypoint in contract tier order."""
    targets: list[TargetSpec] = []
    for name in ENTRYPOINT_TIER_ORDER[entrypoint]:
        if name == "authority":
            targets.append(TargetSpec("authority"))
        elif name == "fiber":
            targets.append(TargetSpec("fiber", fiber_id=ids["fiber_id"]))
        elif name in {"episode", "episode_share"}:
            targets.append(TargetSpec("episode", fiber_id=ids["fiber_id"], episode_id=ids["episode_id"]))
        elif name == "inverse_row":
            targets.append(TargetSpec("inverse", fiber_id=ids["fiber_id"], episode_id=ids["episode_id"], seq=ids["seq"]))
        elif name == "target_key_ascending":
            targets.append(TargetSpec("target", target_key=ids["target_key"]))
    return targets


def _lower_tier_setup(run: ScheduleRun, owner: ActorDriver, sampler: WaitEdgeSampler, entrypoint: str, ids: dict[str, Any]) -> EntrypointInvocation:
    fiber_id = ids["fiber_id"]
    episode_id = ids["episode_id"]
    if entrypoint == "w4ep_register_fiber":
        return entrypoint_call("w4ep_register_fiber", p_fiber_id=ids["new_fiber_id"], p_parent_fiber_id=None, p_target_digest="sha256:w4-lower-tier", p_target_version=1, p_prewrite_delay_ms=0)
    if entrypoint in {"w4ep_begin_episode", "w4ep_process_intent_planned"}:
        _setup_fiber(run, owner, fiber_id)
        if entrypoint == "w4ep_process_intent_planned":
            _setup_episode(run, owner, fiber_id, episode_id, register=False)
            return entrypoint_call("w4ep_process_intent_planned", p_execution_id=ids["execution_id"], p_attempt=1, p_fiber_id=fiber_id, p_episode_id=episode_id, p_idempotency_key="lower-tier", p_input_hash="sha256:w4-lower-tier", p_fencing_token=1)
        return entrypoint_call("w4ep_begin_episode", p_fiber_id=fiber_id, p_episode_id=episode_id, p_prewrite_delay_ms=0)
    if entrypoint == "w4ep_change_target":
        _setup_fiber(run, owner, fiber_id)
        rows = project(sampler, "fiber_registry", fiber_id=fiber_id).get("rows") or []
        version = int(rows[0]["target_version"]) if rows else 1
        return entrypoint_call("w4ep_change_target", p_fiber_id=fiber_id, p_expected_target_version=version, p_new_target_digest="sha256:w4-lower-tier", p_prewrite_delay_ms=0)
    if entrypoint == "w4ep_transition_unloading":
        _setup_episode(run, owner, fiber_id, episode_id)
        return entrypoint_call("w4ep_transition_unloading", p_fiber_id=fiber_id, p_episode_id=episode_id, p_prewrite_delay_ms=0)
    if entrypoint == "w4ep_invoke_inverse_write":
        _setup_episode(run, owner, fiber_id, episode_id)
        _require_success(
            run,
            run.run_atomic_call(owner, "setup-forward", entrypoint_call("w4ep_invoke_inverse_write", p_effects=[effect_payload(fiber_id=fiber_id, episode_id=episode_id, effect_id="setup-target", target_key=ids["target_key"])], p_prewrite_delay_ms=0)),
            "forward setup",
        )
        return entrypoint_call(
            "w4ep_invoke_inverse_write",
            p_effects=[effect_payload(fiber_id=fiber_id, episode_id=episode_id, effect_id="lower-tier-effect", target_key=ids["target_key"])],
            p_prewrite_delay_ms=0,
        )
    if entrypoint in {"w4ep_consume_inverse", "w4ep_compensation_intent_planned"}:
        identity = _setup_unloading_with_inverse(run, owner, sampler, fiber_id=fiber_id, episode_id=episode_id, target_key=ids["target_key"])
        ids["seq"] = identity["seq"]
        if entrypoint == "w4ep_consume_inverse":
            return entrypoint_call("w4ep_consume_inverse", p_fiber_id=fiber_id, p_episode_id=episode_id, p_inverse_seq=int(identity["seq"]), p_input_hash=identity["input_hash"], p_descriptor_digest=identity["descriptor_digest"], p_force_local_error=False, p_prewrite_delay_ms=0, p_postfailure_precommit_delay_ms=0)
        return entrypoint_call("w4ep_compensation_intent_planned", p_execution_id=ids["execution_id"], p_attempt=1, p_fiber_id=fiber_id, p_episode_id=episode_id, p_inverse_seq=int(identity["seq"]), p_idempotency_key="lower-tier", p_input_hash=identity["input_hash"], p_fencing_token=1, p_descriptor_digest=identity["descriptor_digest"])
    raise ValueError(f"no lower-tier setup for {entrypoint}")


def _lower_tier_pair(harness: W4ConcurrencyHarness, run: ScheduleRun, index: int, entrypoint: str, tier: str, *, fiber_id: str, waiter_tx_end: str, release_probe: str) -> dict[str, Any]:
    owner = run.actor("owner")
    probe = run.actor("probe")
    sampler = run.sampler()
    ids: dict[str, Any] = {
        "fiber_id": fiber_id,
        "episode_id": f"e-lt-{index}",
        "new_fiber_id": f"{fiber_id}-new-{index}",
        "execution_id": f"exec-lt-{index}",
        "target_key": f"ta-lt-{index}",
        "seq": None,
    }
    call = _lower_tier_setup(run, owner, sampler, entrypoint, ids)
    targets = _tier_targets(entrypoint, tier, ids)
    tier_target = replace(targets[ENTRYPOINT_TIER_ORDER[entrypoint].index(tier)], independent_fixture_probe_bound=True)
    before = project_episode(sampler, fiber_id, ids["episode_id"]) if ids["seq"] is not None or entrypoint not in {"w4ep_register_fiber"} else {}
    run.begin(probe, f"P{index}-begin")
    probe_kind = LOCK_TIER_PROBE_KIND[tier]
    probe_call = probe_lock(row_kind=probe_kind, fiber_id=ids["fiber_id"], episode_id=ids["episode_id"], seq=int(ids["seq"]) if ids["seq"] else None, target_key=ids["target_key"] if probe_kind == "target" else None, lock_mode="update")
    probe_record = run.run_call(probe, f"P{index}-probe", probe_call, timeout_s=harness.timing.edge_timeout_s)
    if not (probe_record.result or {}).get("result_ok"):
        raise ScheduleFailure("fixture probe did not acquire the tier row", entrypoint=entrypoint, lock_tier=tier, sqlstate=probe_record.sqlstate(), error=(probe_record.result or {}).get("error_preview"))
    bracket_before = sampler.bracket(targets)
    probe_snapshot = sampler.snapshot(pids=[_pid(probe)], targets=targets)
    probe_xid = _backend_xid(probe_snapshot, _pid(probe))
    run.begin(owner, f"W{index}-begin")
    run.dispatch_waiter(owner, f"W{index}-call", call)
    window = sampler.sample_until_edges(
        waiter_pids=[_pid(owner)],
        holder_pids=[_pid(probe)],
        targets=targets,
        deadline=run.deadline(harness.timing.edge_timeout_s),
        accepted_blockers={_pid(owner): {_pid(probe)}},
        phase_provider=_phase_provider(run),
    )
    bracket_during = sampler.bracket(targets)
    during_snapshot = sampler.snapshot(pids=[_pid(owner), _pid(probe)], targets=targets)
    waiter_xid = _backend_xid(during_snapshot, _pid(owner))
    probe_release = run.release(probe, f"P{index}-release", release_probe)
    waiter_record, waiter_json = run.finish(owner, f"W{index}-call")
    run.release(owner, f"W{index}-end", waiter_tx_end)
    analysis = analyze_wait_edges(window, target=tier_target, before_coordinates=bracket_before, after_coordinates=bracket_during, holder_release_outcome={"release": release_probe, "actor": "probe"}, holder_backend_xid=probe_xid)
    tier_rows = bracket_during.get("rows") or {}
    progress = []
    for name in ENTRYPOINT_TIER_ORDER[entrypoint]:
        target = targets[ENTRYPOINT_TIER_ORDER[entrypoint].index(name)]
        row = tier_rows.get(_target_label(target)) or {}
        progress.append(
            {
                "lock_tier": name,
                "label": _target_label(target),
                "ctid": row.get("ctid"),
                "xmax": row.get("xmax"),
                "locked_by_waiter": bool(waiter_xid) and row.get("xmax") == waiter_xid,
                "locked_by_probe": bool(probe_xid) and row.get("xmax") == probe_xid,
                "is_probed_tier": name == tier,
            }
        )
    tier_position = ENTRYPOINT_TIER_ORDER[entrypoint].index(tier)
    lower_tiers_locked_by_waiter = all(item["locked_by_waiter"] for item in progress[:tier_position])
    return {
        "pair_index": index,
        "iteration": harness.iteration,
        "entrypoint": entrypoint,
        "lock_tier": tier,
        "probe": {"kind": probe_kind, "lock_mode": "update", "sqlstate": probe_record.sqlstate(), "backend_xid": probe_xid},
        "edge_observed": bool(window.get("all_required_edges_seen")),
        "wait_edges": analysis,
        "window": {key: value for key, value in window.items() if key != "samples"},
        "pg_locks_samples": window.get("samples", []),
        "lock_progress": progress,
        "waiter_xid": waiter_xid,
        "lower_tiers_locked_by_waiter": lower_tiers_locked_by_waiter,
        "waiter": _waiter_summary(waiter_record, waiter_json, _binding_for(window, _pid(owner), waiter_record.sql)),
        "release_causality": _causality((window.get("first_edge") or {}).get(str(_pid(owner)), {}).get("monotonic_ns"), probe_release.submitted_monotonic_ns, probe_release.finished_monotonic_ns or 0, waiter_record.finished_monotonic_ns),
        "edge_gone_after_release": _edge_gone(sampler, _pid(owner)),
        "brackets": {"before": bracket_before, "during_wait": bracket_during},
        "waiter_tx_end": waiter_tx_end,
        "release_probe": release_probe,
    }


def run_lower_tier_lock_probes(
    harness: W4ConcurrencyHarness,
    *,
    fiber_id: str = "f-lower-tier",
    pairs: Sequence[tuple[str, str]] | None = None,
    waiter_tx_end: str = "commit",
    release_probe: str = "rollback",
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    """Plan §7.3 ``lower-tier-lock-probes``.

    For every manifest ``(entrypoint, lock_tier)`` pair a fixture probe holds
    the tier's row and the legal entrypoint is dispatched; its waiting edge
    must bind to that row, every lower tier must already be locked by the
    waiter (tuple-header ``xmax``), and the release must be causal.
    """
    validate_release(waiter_tx_end)
    validate_release(release_probe)
    run = ScheduleRun("lower-tier-lock-probes", harness)
    loaded = load_required_lock_tiers(manifest_path)
    pair_list = list(pairs) if pairs is not None else [(item["entrypoint"], item["lock_tier"]) for item in loaded["pairs"]]
    try:
        harness.make_actor("owner", role=ROLE_OWNER)
        harness.make_actor("probe", role=ROLE_FIXTURE)
        results: list[dict[str, Any]] = []
        for index, (entrypoint, tier) in enumerate(pair_list):
            if entrypoint not in ENTRYPOINT_TIER_ORDER or tier not in ENTRYPOINT_TIER_ORDER[entrypoint]:
                raise ScheduleFailure("pair is not a known (entrypoint, lock_tier)", entrypoint=entrypoint, lock_tier=tier)
            results.append(_lower_tier_pair(harness, run, index, entrypoint, tier, fiber_id=fiber_id, waiter_tx_end=waiter_tx_end, release_probe=release_probe))
        coverage = required_lock_tier_coverage({"pairs": results})
        return run.envelope(
            {
                "attempt_kind": "valid",
                "release": waiter_tx_end,
                "release_probe": release_probe,
                "fiber_id": fiber_id,
                "tier_source": loaded["source"],
                "pairs": results,
                "coverage": coverage,
                "evaluation": {
                    "required_lock_tier_edges_bound": all(item["status"] == "observed" for item in coverage),
                    "missing_pairs": [item for item in coverage if item["status"] != "observed"],
                    "lock_progress_consistent": all(pair["lower_tiers_locked_by_waiter"] for pair in results),
                    "release_causal": all(pair["release_causality"]["waiter_finished_after_release_submitted"] for pair in results),
                },
                "failure": None,
                "missing": None,
            }
        )
    except InvalidTiming as exc:
        return run.envelope({"attempt_kind": "invalid_timing", "release": waiter_tx_end, "fiber_id": fiber_id, "failure": {"kind": "invalid_timing", "reason": str(exc)}, "evaluation": None, "missing": None})
    except (ScheduleFailure, HarnessTimeout, HarnessError) as exc:
        return run.envelope({"attempt_kind": "valid", "release": waiter_tx_end, "fiber_id": fiber_id, "failure": {"kind": "deterministic" if isinstance(exc, ScheduleFailure) else "infrastructure", "reason": str(exc), "details": getattr(exc, "details", {})}, "evaluation": None, "missing": None})
    except Exception as exc:  # noqa: BLE001
        return run.envelope({"attempt_kind": "infrastructure_error", "release": waiter_tx_end, "fiber_id": fiber_id, "failure": {"kind": "infrastructure", "reason": f"{type(exc).__name__}: {exc}"}, "evaluation": None, "missing": None})


# --------------------------------------------------------------------------- 4
def _consume_setup_identity(run: ScheduleRun, actor: ActorDriver, sampler: WaitEdgeSampler, *, fiber_id: str, episode_id: str, target_key: str) -> tuple[dict[str, str], list[TargetSpec]]:
    identity = _setup_unloading_with_inverse(run, actor, sampler, fiber_id=fiber_id, episode_id=episode_id, target_key=target_key)
    ids = {"fiber_id": fiber_id, "episode_id": episode_id, "seq": identity["seq"], "target_key": target_key}
    return identity, _tier_targets("w4ep_consume_inverse", "target_key_ascending", ids)


def _consume_call(fiber_id: str, episode_id: str, identity: Mapping[str, str], *, force_local_error: bool, prewrite_delay_ms: int, postfailure_delay_ms: int) -> EntrypointInvocation:
    return entrypoint_call(
        "w4ep_consume_inverse",
        p_fiber_id=fiber_id,
        p_episode_id=episode_id,
        p_inverse_seq=int(identity["seq"]),
        p_input_hash=identity["input_hash"],
        p_descriptor_digest=identity["descriptor_digest"],
        p_force_local_error=force_local_error,
        p_prewrite_delay_ms=prewrite_delay_ms,
        p_postfailure_precommit_delay_ms=postfailure_delay_ms,
    )


def _ledger_facts(after: Mapping[str, Any], seq: str) -> dict[str, Any]:
    ledger = [row for row in (after.get("inverse_ledger", {}).get("rows") or []) if str(row.get("seq")) == str(seq)]
    progress = after.get("lifecycle_progress", {}).get("rows") or []
    receipts = after.get("receipt_journal", {}).get("rows") or []
    return {
        "ledger_rows_for_seq": ledger,
        "consumed_count": sum(1 for row in ledger if row.get("status") == "consumed"),
        "inverse_failed_count": sum(1 for row in ledger if row.get("status") == "inverse_failed"),
        "progress_rows": len(progress),
        "advance_rows": sum(1 for row in progress if row.get("result") == "advance"),
        "consume_advance_rows": sum(1 for row in progress if row.get("result") == "advance" and row.get("rule_id") == "W4-Inverse-Consume"),
        "no_advance_rows": sum(1 for row in progress if row.get("result") == "no-advance"),
        "compensation_receipts": sum(1 for row in receipts if row.get("receipt_kind") == "compensation"),
        "diagnostic_receipts": sum(1 for row in receipts if row.get("receipt_kind") == "diagnostic"),
        "target_rows": after.get("effect_target", {}).get("rows") if "effect_target" in after else None,
    }


def run_inverse_consumers(
    harness: W4ConcurrencyHarness,
    *,
    fiber_id: str,
    episode_id: str,
    target_key: str | None = None,
    release: str,
    prewrite_delay_ms: int | None = None,
) -> dict[str, Any]:
    """Plan §7.3 ``inverse-consumers``.

    B and C are dispatched with identical ``w4ep_consume_inverse`` requests for
    the head inverse.  Whichever acquires the authority lock first holds it in
    an open transaction; the other must show a waiting edge on it.  COMMIT of
    the winner must make the loser ``EXACT_RETRY_ADOPTED`` with no second target
    mutation/progress; ROLLBACK must let the loser consume, leaving exactly one
    compensation.
    """
    release = validate_release(release)
    target_key = target_key or f"ta-{fiber_id}-{episode_id}"
    run = ScheduleRun("inverse-consumers", harness)
    delay = harness.timing.holder_prewrite_delay_ms if prewrite_delay_ms is None else int(prewrite_delay_ms)
    try:
        b = harness.make_actor("B", role=ROLE_OWNER)
        c = harness.make_actor("C", role=ROLE_OWNER)
        probe = harness.make_actor("P", role=ROLE_FIXTURE)
        sampler = run.sampler()
        identity, targets = _consume_setup_identity(run, b, sampler, fiber_id=fiber_id, episode_id=episode_id, target_key=target_key)
        before = project_episode(sampler, fiber_id, episode_id)
        before["effect_target"] = project(sampler, "effect_target", target_key=target_key)
        call = _consume_call(fiber_id, episode_id, identity, force_local_error=False, prewrite_delay_ms=delay, postfailure_delay_ms=0)
        bracket_before = sampler.bracket(targets)
        run.begin(b, "B-begin")
        run.dispatch_waiter(b, "B-consume", call)
        run.begin(c, "C-begin")
        run.dispatch_waiter(c, "C-consume", call)
        deadline = run.deadline(harness.timing.result_timeout_s)
        winner: ActorDriver | None = None
        loser: ActorDriver | None = None
        while winner is None and not deadline.expired():
            for candidate, other in ((b, c), (c, b)):
                if candidate.record(f"{candidate.name}-consume") is not None:
                    winner, loser = candidate, other
                    break
            if winner is None:
                deadline.sleep_interval(0.01)
        if winner is None or loser is None:
            raise ScheduleFailure("neither consumer returned while holding its transaction open")
        winner_label = f"{winner.name}-consume"
        winner_record = run.keep(winner.record(winner_label))  # type: ignore[arg-type]
        winner_json = winner_record.returned_json()
        run.event("winner_armed", actor=winner.name, outcome=winner_record.outcome(), transaction_status=winner_record.transaction_status_after)
        if not (winner_record.result or {}).get("result_ok") or winner_record.transaction_status_after != "PQTRANS_INTRANS" or not is_success_outcome(winner_record.outcome(), harness.outcomes):
            raise ScheduleFailure("first consumer did not return inside an open transaction with a success outcome", outcome=winner_record.outcome(), sqlstate=winner_record.sqlstate())
        bracket_after = sampler.bracket(targets)
        snapshot = sampler.snapshot(pids=[_pid(winner), _pid(loser)], targets=targets)
        winner_xid = _backend_xid(snapshot, _pid(winner))
        # Independent fixture-probe causality: the probe bypasses the runtime
        # lock order and directly requests the same authority row.  It queues
        # behind the already-waiting loser, so it cannot change who wins; after
        # the loser is released the probe is rolled back without a write.
        probe_call = probe_lock(row_kind="authority", lock_mode="update")
        run.begin(probe, "P-begin")
        run.dispatch_waiter(probe, "P-authority-probe", probe_call)
        window = sampler.sample_until_edges(
            waiter_pids=[_pid(loser), _pid(probe)],
            holder_pids=[_pid(winner)],
            targets=targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers={_pid(loser): {_pid(winner)}, _pid(probe): {_pid(winner), _pid(loser)}},
            phase_provider=_phase_provider(run),
        )
        probe_edge_observed = bool((window.get("first_edge") or {}).get(str(_pid(probe))))
        during = project_episode(sampler, fiber_id, episode_id)
        during["effect_target"] = project(sampler, "effect_target", target_key=target_key)
        winner_release = run.release(winner, f"{winner.name}-release", release)
        loser_record, loser_json = run.finish(loser, f"{loser.name}-consume")
        run.commit(loser, f"{loser.name}-commit")
        probe_record, probe_json = run.finish(probe, "P-authority-probe")
        run.rollback(probe, "P-rollback")
        after = project_episode(sampler, fiber_id, episode_id)
        after["effect_target"] = project(sampler, "effect_target", target_key=target_key)
        analysis = analyze_wait_edges(window, target=replace(TargetSpec("authority"), independent_fixture_probe_bound=probe_edge_observed), before_coordinates=bracket_before, after_coordinates=bracket_after, holder_release_outcome={"release": release, "actor": winner.name}, holder_backend_xid=winner_xid)
        facts = _ledger_facts(after, identity["seq"])
        loser_outcome = loser_record.outcome()
        exactly_one = facts["consumed_count"] == 1 and facts["consume_advance_rows"] == 1 and facts["compensation_receipts"] == 1
        evaluation = {
            **_evaluation_flags(window, analysis),
            "winner": winner.name,
            "loser": loser.name,
            "winner_outcome": winner_record.outcome(),
            "loser_outcome": loser_outcome,
            "no_committed_delta_while_waiting": projection_digests(before) == projection_digests(during),
            "release_causality": _causality((window.get("first_edge") or {}).get(str(_pid(loser)), {}).get("monotonic_ns"), winner_release.submitted_monotonic_ns, winner_release.finished_monotonic_ns or 0, loser_record.finished_monotonic_ns),
            "edge_gone_after_release": _edge_gone(sampler, _pid(loser)),
            "fixture_probe_edge_observed": probe_edge_observed,
            "commit_outcome_exact_retry_adopted": (release != "commit") or loser_outcome == "EXACT_RETRY_ADOPTED",
            "rollback_loser_consumed": (release != "rollback") or loser_outcome == "CONSUMED",
            "exactly_one_compensation": exactly_one,
            "ledger_facts": facts,
        }
        return run.envelope(
            {
                "attempt_kind": "valid",
                "release": release,
                "fiber_id": fiber_id,
                "episode_id": episode_id,
                "inverse_identity": identity,
                "winner": _waiter_summary(winner_record, winner_json, _binding_for(snapshot, _pid(winner), winner_record.sql)),
                "loser": _waiter_summary(loser_record, loser_json, _binding_for(window, _pid(loser), loser_record.sql)),
                "fixture_probe": _waiter_summary(probe_record, probe_json, _binding_for(window, _pid(probe), probe_record.sql)),
                "wait_edges": analysis,
                "window": {key: value for key, value in window.items() if key != "samples"},
                "pg_locks_samples": window.get("samples", []),
                "brackets": {"before": bracket_before, "after_winner_armed": bracket_after},
                "projections": {"before": before, "during_wait": during, "after": after},
                "committed_deltas": {"during_wait_vs_before": diff_projections(before, during), "before_vs_after": diff_projections(before, after)},
                "evaluation": evaluation,
                "failure": None,
                "missing": None,
            }
        )
    except InvalidTiming as exc:
        return run.envelope({"attempt_kind": "invalid_timing", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "invalid_timing", "reason": str(exc)}, "evaluation": None, "missing": None})
    except (ScheduleFailure, HarnessTimeout, HarnessError) as exc:
        return run.envelope({"attempt_kind": "valid", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "deterministic" if isinstance(exc, ScheduleFailure) else "infrastructure", "reason": str(exc), "details": getattr(exc, "details", {})}, "evaluation": None, "missing": None})
    except Exception as exc:  # noqa: BLE001
        return run.envelope({"attempt_kind": "infrastructure_error", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "infrastructure", "reason": f"{type(exc).__name__}: {exc}"}, "evaluation": None, "missing": None})


# --------------------------------------------------------------------------- 5
def run_inverse_error_lock_retention(
    harness: W4ConcurrencyHarness,
    *,
    fiber_id: str,
    episode_id: str,
    target_key: str | None = None,
    release: str,
    arm_mode: str = "returned",
    postfailure_precommit_delay_ms: int | None = None,
) -> dict[str, Any]:
    """Plan §7.3 ``inverse-error-lock-retention``.

    A consumes the head inverse with ``p_force_local_error=TRUE`` and a
    postfailure pre-commit delay, so ``inverse_failed`` facts are written but
    uncommitted while A still holds the authority lock.  B's identical
    authority entrypoint must wait on A.  ``arm_mode='in_postfailure_sleep'``
    dispatches B while A is still inside the entrypoint's database-visible
    ``pg_sleep`` (a stronger ``B waits before A's failure-commit`` proof);
    ``arm_mode='returned'`` waits for A's call to return first.  COMMIT must let
    B observe ``inverse_failed`` and block; ROLLBACK must make the failure
    vanish and let B consume.

    R1 ordering repair: B must first prove its singleton-authority tuple queue
    position behind A in one atomic observer sample.  Only then is P dispatched;
    P must likewise prove that it is queued directly behind B before the shared
    edge deadline.  If either barrier, the Lane C window, or the atomic
    pre-release re-check is missing, A is never released and the iteration is
    classified as infrastructure_error with pre-close diagnostic evidence.
    """
    release = validate_release(release)
    target_key = target_key or f"ta-{fiber_id}-{episode_id}"
    if arm_mode not in {"returned", "in_postfailure_sleep"}:
        raise ValueError("arm_mode must be 'returned' or 'in_postfailure_sleep'")
    run = ScheduleRun("inverse-error-lock-retention", harness)
    delay = harness.timing.postfailure_precommit_delay_ms if postfailure_precommit_delay_ms is None else int(postfailure_precommit_delay_ms)

    a: ActorDriver | None = None
    b: ActorDriver | None = None
    probe: ActorDriver | None = None
    sampler: WaitEdgeSampler | None = None
    targets: list[TargetSpec] = []
    authority_target: TargetSpec | None = None
    authority_ordering = _initial_inverse_authority_ordering()
    window: dict[str, Any] = {"samples": []}
    edge_deadline: MonotonicDeadline | None = None
    capture_stage = "unknown"

    try:
        a = harness.make_actor("A", role=ROLE_OWNER)
        b = harness.make_actor("B", role=ROLE_OWNER)
        probe = harness.make_actor("P", role=ROLE_FIXTURE)
        sampler = run.sampler()
        identity, targets = _consume_setup_identity(run, a, sampler, fiber_id=fiber_id, episode_id=episode_id, target_key=target_key)
        authority_target = next((target for target in targets if target.kind == "authority"), None)
        before = project_episode(sampler, fiber_id, episode_id)
        bracket_before = sampler.bracket(targets)
        a_call = _consume_call(fiber_id, episode_id, identity, force_local_error=True, prewrite_delay_ms=0, postfailure_delay_ms=delay)
        b_call = _consume_call(fiber_id, episode_id, identity, force_local_error=False, prewrite_delay_ms=0, postfailure_delay_ms=0)
        run.begin(a, "A-begin")
        a.call("A-consume", a_call)
        run.event("a_dispatched", actor="A")
        effective_mode = arm_mode
        sleep_barrier: dict[str, Any] | None = None
        if arm_mode == "in_postfailure_sleep":
            sleep_barrier = sampler.wait_for_wait_event(_pid(a), wait_event_type="Timeout", wait_event="PgSleep", deadline=run.deadline(harness.timing.result_timeout_s))
            run.event("postfailure_sleep_barrier", observed=sleep_barrier.get("status") == "observed")
            if sleep_barrier.get("status") != "observed":
                effective_mode = "returned"
        a_record: StepRecord | None = None
        if effective_mode == "returned":
            a_record, _a_json = run.finish(a, "A-consume")
            if not (a_record.result or {}).get("result_ok") or a_record.transaction_status_after != "PQTRANS_INTRANS":
                raise ScheduleFailure("A's forced-error consume did not return inside an open transaction", outcome=a_record.outcome(), sqlstate=a_record.sqlstate())
        bracket_after = sampler.bracket(targets)
        snapshot = sampler.snapshot(pids=[_pid(a)], targets=targets)
        a_xid = _backend_xid(snapshot, _pid(a))
        initial_coordinate_facts = _sample_authority_coordinate(snapshot)
        initial_coordinate = initial_coordinate_facts.get("coordinate") if initial_coordinate_facts.get("status") == "observed" else None
        if not a_xid:
            raise InfrastructureOrderingError(
                "A backend xid is missing; inverse authority queue ordering cannot be verified",
                stage="missing_a_xid",
                authority_ordering=authority_ordering,
                coordinate=initial_coordinate,
                a_pid=_pid(a),
                b_pid=_pid(b),
                p_pid=_pid(probe),
                a_xid=a_xid,
                deadline_remaining_s=None,
            )

        capture_stage = "b_barrier"
        run.begin(b, "B-begin")
        run.dispatch_waiter(b, "B-consume", b_call)
        edge_deadline = run.deadline(harness.timing.edge_timeout_s)
        first_barrier = _wait_for_inverse_first_authority_barrier(
            sampler,
            waiter_pid=_pid(b),
            holder_pid=_pid(a),
            a_xid=a_xid,
            authority_target=authority_target,
            deadline=edge_deadline,
            phase_provider=_phase_provider(run),
            sample_index_start=0,
        )
        authority_ordering = _merge_inverse_first_ordering(authority_ordering, first_barrier)
        run.event("inverse_first_authority_barrier", status=first_barrier.get("status"), termination_reason=first_barrier.get("termination_reason"))
        if first_barrier.get("status") != "observed":
            raise InfrastructureOrderingError(
                "B did not prove the first authority tuple-queue position before the shared deadline; A will not be released",
                stage="b_barrier",
                authority_ordering=authority_ordering,
                coordinate=(authority_ordering.get("b_barrier") or {}).get("coordinate") or initial_coordinate,
                a_pid=_pid(a),
                b_pid=_pid(b),
                p_pid=_pid(probe),
                a_xid=a_xid,
                deadline_remaining_s=edge_deadline.remaining(),
                barrier_missing=first_barrier.get("missing"),
            )

        capture_stage = "p_barrier"
        probe_call = probe_lock(row_kind="authority", lock_mode="update")
        run.begin(probe, "P-begin")
        p_dispatched_monotonic_ns = run.dispatch_waiter(probe, "P-authority-probe", probe_call)
        authority_ordering["p_dispatched_monotonic_ns"] = p_dispatched_monotonic_ns
        b_barrier_ns = (authority_ordering.get("b_barrier") or {}).get("monotonic_ns")
        authority_ordering["b_edge_before_p_dispatch"] = isinstance(b_barrier_ns, int) and b_barrier_ns < p_dispatched_monotonic_ns
        run.event("inverse_p_dispatched_after_b_barrier", observed=authority_ordering["b_edge_before_p_dispatch"])
        if not authority_ordering["b_edge_before_p_dispatch"]:
            raise InfrastructureOrderingError(
                "B authority barrier timestamp is not before P dispatch; ordering control flow is inconsistent",
                stage="pre_release",
                authority_ordering=authority_ordering,
                coordinate=(authority_ordering.get("b_barrier") or {}).get("coordinate"),
                a_pid=_pid(a),
                b_pid=_pid(b),
                p_pid=_pid(probe),
                a_xid=a_xid,
                deadline_remaining_s=edge_deadline.remaining(),
            )

        second_barrier = _wait_for_inverse_second_authority_barrier(
            sampler,
            first_pid=_pid(b),
            second_pid=_pid(probe),
            authority_target=authority_target,
            deadline=edge_deadline,
            phase_provider=_phase_provider(run),
            sample_index_start=int(first_barrier.get("next_sample_index") or 0),
        )
        authority_ordering = _merge_inverse_second_ordering(authority_ordering, second_barrier)
        run.event("inverse_second_authority_barrier", status=second_barrier.get("status"), termination_reason=second_barrier.get("termination_reason"))
        if second_barrier.get("status") != "observed" or authority_ordering.get("status") != "observed":
            raise InfrastructureOrderingError(
                "P did not prove that it queued directly behind B on the authority tuple before the shared deadline; A will not be released",
                stage="p_barrier",
                authority_ordering=authority_ordering,
                coordinate=(authority_ordering.get("p_barrier") or {}).get("coordinate") or (authority_ordering.get("b_barrier") or {}).get("coordinate"),
                a_pid=_pid(a),
                b_pid=_pid(b),
                p_pid=_pid(probe),
                a_xid=a_xid,
                deadline_remaining_s=edge_deadline.remaining(),
                barrier_missing=second_barrier.get("missing"),
            )

        capture_stage = "pre_release"
        if edge_deadline.expired():
            window = {
                "samples": [],
                "sample_count": 0,
                "termination_reason": "deadline_exceeded",
                "all_required_edges_seen": False,
                "waiter_pids": sorted([_pid(b), _pid(probe)]),
                "holder_pids": [_pid(a)],
                "shared_deadline_exhausted_before_window": True,
            }
        else:
            window = sampler.sample_until_edges(
                waiter_pids=[_pid(b), _pid(probe)],
                holder_pids=[_pid(a)],
                targets=targets,
                deadline=edge_deadline,
                accepted_blockers={_pid(b): {_pid(a)}, _pid(probe): {_pid(a), _pid(b)}},
                phase_provider=_phase_provider(run),
            )
        ordering_coordinate = (authority_ordering.get("b_barrier") or {}).get("coordinate")
        atomic_inverse_edges = _window_has_atomic_inverse_edges(
            window,
            coordinate=ordering_coordinate,
            first_pid=_pid(b),
            second_pid=_pid(probe),
            holder_pid=_pid(a),
            a_xid=a_xid,
        )
        pre_release_checks = {
            "window_all_required_edges_seen": window.get("all_required_edges_seen") is True,
            "window_termination_required_edges_observed": window.get("termination_reason") == "required_edges_observed",
            "atomic_inverse_edges": atomic_inverse_edges,
            "authority_ordering_observed": authority_ordering.get("status") == "observed",
            "b_edge_before_p_dispatch": authority_ordering.get("b_edge_before_p_dispatch") is True,
            "sample_index_strictly_increasing": authority_ordering.get("sample_index_strictly_increasing") is True,
        }
        run.event("inverse_pre_release_ordering_check", **pre_release_checks)
        if not all(pre_release_checks.values()):
            raise InfrastructureOrderingError(
                "pre-release inverse ordering/window evidence is incomplete; A will not be released",
                stage="pre_release",
                authority_ordering=authority_ordering,
                coordinate=ordering_coordinate,
                a_pid=_pid(a),
                b_pid=_pid(b),
                p_pid=_pid(probe),
                a_xid=a_xid,
                deadline_remaining_s=edge_deadline.remaining(),
                pre_release_checks=pre_release_checks,
                window_summary={key: value for key, value in window.items() if key != "samples"},
            )

        probe_edge_observed = bool((window.get("first_edge") or {}).get(str(_pid(probe)))) and bool(authority_ordering.get("p_waits_behind_b"))
        bracket_during = sampler.bracket(targets)
        during = project_episode(sampler, fiber_id, episode_id)
        if a_record is None:
            a_record, _a_json = run.finish(a, "A-consume")
            if not (a_record.result or {}).get("result_ok") or a_record.transaction_status_after != "PQTRANS_INTRANS":
                raise ScheduleFailure("A's forced-error consume did not return inside an open transaction", outcome=a_record.outcome(), sqlstate=a_record.sqlstate())
        a_release = run.release(a, "A-release", release)
        capture_stage = "post_release"
        p_barrier_ns = (authority_ordering.get("p_barrier") or {}).get("monotonic_ns")
        authority_ordering["a_release_submitted_monotonic_ns"] = a_release.submitted_monotonic_ns
        authority_ordering["p_edge_before_a_release"] = isinstance(p_barrier_ns, int) and p_barrier_ns < a_release.submitted_monotonic_ns
        if not authority_ordering["p_edge_before_a_release"]:
            raise InfrastructureOrderingError(
                "P authority barrier timestamp is not before A release submission",
                stage="post_release",
                authority_ordering=authority_ordering,
                coordinate=ordering_coordinate,
                a_pid=_pid(a),
                b_pid=_pid(b),
                p_pid=_pid(probe),
                a_xid=a_xid,
                deadline_remaining_s=edge_deadline.remaining(),
                a_release_submitted_monotonic_ns=a_release.submitted_monotonic_ns,
            )

        b_record, b_json = run.finish(b, "B-consume")
        run.commit(b, "B-commit")
        probe_record, probe_json = run.finish(probe, "P-authority-probe")
        run.rollback(probe, "P-rollback")
        after = project_episode(sampler, fiber_id, episode_id)
        analysis = analyze_wait_edges(window, target=replace(TargetSpec("authority"), independent_fixture_probe_bound=probe_edge_observed), before_coordinates=bracket_before, after_coordinates=bracket_after, holder_release_outcome={"release": release, "actor": "A"}, holder_backend_xid=a_xid)
        facts = _ledger_facts(after, identity["seq"])
        during_rows = (bracket_during.get("rows") or {})
        inverse_row_during = next((row for label, row in during_rows.items() if label.startswith("inverse:")), {})
        b_outcome = b_record.outcome()
        evaluation = {
            **_evaluation_flags(window, analysis),
            "arm_mode_requested": arm_mode,
            "arm_mode_effective": effective_mode,
            "postfailure_sleep_barrier": sleep_barrier,
            "a_outcome": a_record.outcome(),
            "b_outcome": b_outcome,
            "a_xid": a_xid,
            "a_held_inverse_row_while_b_waited": bool(a_xid) and inverse_row_during.get("xmax") == a_xid,
            "failure_facts_invisible_while_uncommitted": projection_digests(before) == projection_digests(during),
            "b_waited_before_failure_commit": bool(window.get("all_required_edges_seen")) and analysis.get("attribution") in {"visible_tuple_lock", "controlled_single_row_xact_wait"},
            "release_causality": _causality((window.get("first_edge") or {}).get(str(_pid(b)), {}).get("monotonic_ns"), a_release.submitted_monotonic_ns, a_release.finished_monotonic_ns or 0, b_record.finished_monotonic_ns),
            "edge_gone_after_release": _edge_gone(sampler, _pid(b)),
            "fixture_probe_edge_observed": probe_edge_observed,
            "commit_b_blocked_inverse_failed": (release != "commit") or b_outcome == "BLOCKED_INVERSE_FAILED",
            "commit_inverse_failed_persisted": (release != "commit") or facts["inverse_failed_count"] == 1,
            "rollback_inverse_failed_vanished": (release != "rollback") or facts["inverse_failed_count"] == 0,
            "rollback_b_consumed_exactly_once": (release != "rollback") or (b_outcome == "CONSUMED" and facts["consumed_count"] == 1 and facts["consume_advance_rows"] == 1),
            "ledger_facts": facts,
        }
        return run.envelope(
            {
                "attempt_kind": "valid",
                "release": release,
                "fiber_id": fiber_id,
                "episode_id": episode_id,
                "inverse_identity": identity,
                "holder_outcome": {"outcome": a_record.outcome(), "returned_json": normalize_json(a_record.returned_json())},
                "waiter": _waiter_summary(b_record, b_json, _binding_for(window, _pid(b), b_record.sql)),
                "fixture_probe": _waiter_summary(probe_record, probe_json, _binding_for(window, _pid(probe), probe_record.sql)),
                "wait_edges": analysis,
                "window": {key: value for key, value in window.items() if key != "samples"},
                "pg_locks_samples": window.get("samples", []),
                "authority_ordering": authority_ordering,
                "brackets": {"before": bracket_before, "after_a_armed": bracket_after, "during_wait": bracket_during},
                "holder_snapshot": snapshot,
                "projections": {"before": before, "during_wait": during, "after": after},
                "committed_deltas": {"during_wait_vs_before": diff_projections(before, during), "before_vs_after": diff_projections(before, after)},
                "evaluation": evaluation,
                "failure": None,
                "missing": None,
            }
        )
    except InvalidTiming as exc:
        return run.envelope({"attempt_kind": "invalid_timing", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "invalid_timing", "reason": str(exc)}, "evaluation": None, "missing": None})
    except ScheduleFailure as exc:
        return run.envelope({"attempt_kind": "valid", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "deterministic", "reason": str(exc), "details": getattr(exc, "details", {})}, "evaluation": None, "missing": None})
    except (HarnessTimeout, HarnessError) as exc:
        details = getattr(exc, "details", {})
        stage = details.get("stage") if isinstance(details, Mapping) and details.get("stage") else capture_stage
        return _inverse_infrastructure_envelope(
            run,
            exc,
            release=release,
            fiber_id=fiber_id,
            episode_id=episode_id,
            sampler=sampler,
            actors={"A": a, "B": b, "P": probe},
            targets=targets,
            ordering=authority_ordering,
            window=window,
            stage=stage,
        )
    except Exception as exc:  # noqa: BLE001
        return _inverse_infrastructure_envelope(
            run,
            exc,
            release=release,
            fiber_id=fiber_id,
            episode_id=episode_id,
            sampler=sampler,
            actors={"A": a, "B": b, "P": probe},
            targets=targets,
            ordering=authority_ordering,
            window=window,
            stage=capture_stage,
        )


# ---------------------------------------------------------------------------
# append-vs-seal / intent-vs-seal helpers and drivers
# ---------------------------------------------------------------------------

ACTIVE_INTENT_STATUSES = ("planned", "claimed", "dispatched", "unknown")
TERMINAL_INTENT_STATUSES = ("settled", "not_sent")
SQL_ADMISSION_STATE_BLOCKER = (
    "w4ep_invoke_inverse_write and w4ep_process_intent_planned admit only Active/unsealed episodes, "
    "while w4ep_consume_inverse and w4ep_compensation_intent_planned require a locked Unloading episode; "
    "no committed episode state satisfies both sides of the requested successful-append/intent versus actual-seal-scan race"
)
SQL_INTENT_STATUS_BLOCKER = (
    "w4ep_process_intent_planned has no runtime transition writer for claimed/dispatched/unknown; those states can only be "
    "constructed through the authorized w4fx_write_acquire_intent fixture injector in W4"
)


def _require_outcome(run: ScheduleRun, record: StepRecord, expected: str, what: str) -> dict[str, Any]:
    payload = record.returned_json()
    if not (record.result or {}).get("result_ok") or record.outcome() != expected:
        raise ScheduleFailure(
            f"{what} did not return {expected}",
            outcome=record.outcome(),
            sqlstate=record.sqlstate(),
            error=(record.result or {}).get("error_preview"),
        )
    return payload if isinstance(payload, dict) else {}


def _inverse_identity(row: Mapping[str, Any]) -> dict[str, str]:
    return {
        "seq": str(row["seq"]),
        "input_hash": str(row["input_hash"]),
        "descriptor_digest": str(row["descriptor_digest"]),
    }


def _inverse_head_identity(projection: Mapping[str, Any], what: str) -> dict[str, str]:
    rows = projection.get("inverse_ledger", {}).get("rows") or []
    if not rows:
        raise ScheduleFailure(f"{what}: no inverse ledger row is committed")
    return _inverse_identity(max(rows, key=lambda row: int(row["seq"])))


def _inverse_identities_by_seq(projection: Mapping[str, Any]) -> list[dict[str, str]]:
    rows = sorted(projection.get("inverse_ledger", {}).get("rows") or [], key=lambda row: int(row["seq"]))
    return [_inverse_identity(row) for row in rows]


def _setup_active_inverse_batch(
    run: ScheduleRun,
    owner: ActorDriver,
    sampler: WaitEdgeSampler,
    *,
    fiber_id: str,
    episode_id: str,
    target_keys: Sequence[str],
    effect_prefix: str,
    register_fiber: bool = False,
) -> list[dict[str, str]]:
    """Committed Active episode with one pending inverse per target key.

    All target keys are new in each independent iteration, so the default
    before-owner triple ``none/0`` is the correct ownership precondition.
    """
    _setup_episode(run, owner, fiber_id, episode_id, register=register_fiber)
    effects = [
        effect_payload(
            fiber_id=fiber_id,
            episode_id=episode_id,
            effect_id=f"{effect_prefix}-{index}",
            target_key=target_key,
            program_order=index,
        )
        for index, target_key in enumerate(target_keys, 1)
    ]
    record = run.run_atomic_call(
        owner,
        "setup-forward-inverse-batch",
        entrypoint_call("w4ep_invoke_inverse_write", p_effects=effects, p_prewrite_delay_ms=0),
    )
    _require_success(run, record, "active inverse-batch setup")
    projection = project_episode(sampler, fiber_id, episode_id)
    effect_ids = {effect["effect_id"] for effect in effects}
    rows = [row for row in projection.get("inverse_ledger", {}).get("rows") or [] if row.get("effect_id") in effect_ids]
    if len(rows) != len(effects):
        raise ScheduleFailure("active inverse-batch setup did not commit the expected inverse rows", expected=len(effects), observed=len(rows))
    return _inverse_identities_by_seq(projection)


def _transition_episode_unloading(run: ScheduleRun, actor: ActorDriver, fiber_id: str, episode_id: str, label: str) -> StepRecord:
    record = run.run_atomic_call(
        actor,
        label,
        entrypoint_call("w4ep_transition_unloading", p_fiber_id=fiber_id, p_episode_id=episode_id, p_prewrite_delay_ms=0),
    )
    _require_success(run, record, f"transition {episode_id} to Unloading")
    return record


def _project_effect_targets(sampler: WaitEdgeSampler, target_keys: Sequence[str]) -> dict[str, Any]:
    keys = sorted(set(target_keys))
    if not keys:
        return {"status": "observed", "rows": [], "row_count": 0, "digest": projection_digest([])}
    where = "target_key IN (" + ",".join(sql_literal(key) for key in keys) + ")"
    return sampler.projection("w4spike.effect_target", where_sql=where, order_sql="target_key")


def _project_scope(sampler: WaitEdgeSampler, fiber_id: str, episode_id: str, target_keys: Sequence[str]) -> dict[str, Any]:
    out = project_episode(sampler, fiber_id, episode_id)
    out["effect_target"] = _project_effect_targets(sampler, target_keys)
    out["inverse_seq"] = sampler.sequence_state()
    return out


def _business_projection(projection: Mapping[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in projection.items() if name != "inverse_seq"}


def _row_key(table: str, row: Mapping[str, Any]) -> dict[str, Any]:
    fields = {
        "episode": ("fiber_id", "episode_id"),
        "inverse_ledger": ("fiber_id", "episode_id", "seq"),
        "effect_journal": ("effect_id", "effect_version"),
        "effect_target": ("target_key",),
        "lifecycle_progress": ("fiber_id", "episode_id", "progress_index"),
        "receipt_journal": ("receipt_id",),
        "acquire_intent": ("execution_id", "attempt"),
        "compensation_intent": ("execution_id", "attempt"),
    }.get(table, ())
    return {name: row.get(name) for name in fields}


def _delta_summary(delta: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for table, item in sorted(delta.items()):
        added = item.get("added") or []
        removed = item.get("removed") or []
        out[table] = {
            "before_count": item.get("before_count"),
            "after_count": item.get("after_count"),
            "added_count": len(added),
            "removed_count": len(removed),
            "added_keys": [_row_key(table, row) for row in added],
            "removed_keys": [_row_key(table, row) for row in removed],
        }
    return out


def _scope_delta_summary(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    return _delta_summary(diff_projections(_business_projection(before), _business_projection(after)))


def _scope_delta_empty(before: Mapping[str, Any], after: Mapping[str, Any]) -> bool:
    delta = diff_projections(_business_projection(before), _business_projection(after))
    return not any((item.get("added") or []) or (item.get("removed") or []) for item in delta.values())


def _scope_facts(scope: Mapping[str, Any]) -> dict[str, Any]:
    episode_rows = scope.get("episode", {}).get("rows") or []
    inverse_rows = sorted(scope.get("inverse_ledger", {}).get("rows") or [], key=lambda row: int(row["seq"]), reverse=True)
    receipts = scope.get("receipt_journal", {}).get("rows") or []
    progress = scope.get("lifecycle_progress", {}).get("rows") or []
    acquire = scope.get("acquire_intent", {}).get("rows") or []
    compensation = scope.get("compensation_intent", {}).get("rows") or []
    targets = scope.get("effect_target", {}).get("rows") or []
    episode = episode_rows[0] if episode_rows else {}
    return {
        "observer": "independent bootstrap observer connection; post-commit READ COMMITTED projection",
        "episode": {
            "lifecycle_state": episode.get("lifecycle_state"),
            "inverse_intake_sealed": episode.get("inverse_intake_sealed"),
            "episode_version": episode.get("episode_version"),
            "outcome_is_null": episode.get("outcome") is None,
        },
        "seq_desc_roster": [
            {
                "position": str(index),
                "seq": row.get("seq"),
                "effect_id": row.get("effect_id"),
                "target_key": row.get("target_key"),
                "status": row.get("status"),
                "input_hash": row.get("input_hash"),
                "descriptor_digest": row.get("descriptor_digest"),
                "consumed_receipt_id": row.get("consumed_receipt_id"),
            }
            for index, row in enumerate(inverse_rows, 1)
        ],
        "effect_targets": [
            {
                "target_key": row.get("target_key"),
                "owner_effect_id": row.get("owner_effect_id"),
                "owner_effect_version": row.get("owner_effect_version"),
                "target_version": row.get("target_version"),
                "observed_domain": row.get("observed_domain"),
                "payload_state": row.get("payload_state"),
            }
            for row in targets
        ],
        "receipts": {"count": len(receipts), "by_kind": sorted({row.get("receipt_kind"): sum(1 for item in receipts if item.get("receipt_kind") == row.get("receipt_kind")) for row in receipts}.items())},
        "progress": {"count": len(progress), "advance_count": sum(1 for row in progress if row.get("result") == "advance"), "no_advance_count": sum(1 for row in progress if row.get("result") == "no-advance")},
        "acquire_intents": [{"execution_id": row.get("execution_id"), "attempt": row.get("attempt"), "settlement_status": row.get("settlement_status")} for row in acquire],
        "compensation_intents": [{"execution_id": row.get("execution_id"), "attempt": row.get("attempt"), "inverse_seq": row.get("inverse_seq"), "compensation_status": row.get("compensation_status")} for row in compensation],
        "projection_digests": projection_digests(_business_projection(scope)),
        "inverse_seq": scope.get("inverse_seq"),
    }


def _seal_payload_facts(payload: Mapping[str, Any] | None) -> dict[str, Any]:
    seal = (payload or {}).get("seal") if isinstance(payload, Mapping) else None
    return normalize_json(seal if isinstance(seal, dict) else {})


def _json_int(value: Any) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _process_intent_call(fiber_id: str, episode_id: str, execution_id: str, *, input_hash: str, fencing_token: int = 1) -> EntrypointInvocation:
    return entrypoint_call(
        "w4ep_process_intent_planned",
        p_execution_id=execution_id,
        p_attempt=1,
        p_fiber_id=fiber_id,
        p_episode_id=episode_id,
        p_idempotency_key=f"idem-{execution_id}",
        p_input_hash=input_hash,
        p_fencing_token=fencing_token,
    )


def _fixture_acquire_call(fiber_id: str, episode_id: str, execution_id: str, status: str) -> EntrypointInvocation:
    return entrypoint_call(
        "w4fx_write_acquire_intent",
        p_execution_id=execution_id,
        p_attempt=1,
        p_fiber_id=fiber_id,
        p_episode_id=episode_id,
        p_idempotency_key=f"idem-{execution_id}",
        p_input_hash=f"sha256:fixture-{execution_id}",
        p_fencing_token=1,
        p_settlement_status=status,
        p_evidence={"fixture": "intent-vs-seal", "status": status},
    )


def _fixture_compensation_call(fiber_id: str, episode_id: str, execution_id: str, identity: Mapping[str, str], status: str) -> EntrypointInvocation:
    return entrypoint_call(
        "w4fx_write_compensation_intent",
        p_execution_id=execution_id,
        p_attempt=1,
        p_fiber_id=fiber_id,
        p_episode_id=episode_id,
        p_inverse_seq=int(identity["seq"]),
        p_idempotency_key=f"idem-{execution_id}",
        p_input_hash=identity["input_hash"],
        p_fencing_token=1,
        p_compensation_status=status,
        p_evidence={"fixture": "intent-vs-seal", "status": status},
    )


def _compensation_intent_call(fiber_id: str, episode_id: str, execution_id: str, identity: Mapping[str, str]) -> EntrypointInvocation:
    return entrypoint_call(
        "w4ep_compensation_intent_planned",
        p_execution_id=execution_id,
        p_attempt=1,
        p_fiber_id=fiber_id,
        p_episode_id=episode_id,
        p_inverse_seq=int(identity["seq"]),
        p_idempotency_key=f"idem-{execution_id}",
        p_input_hash=identity["input_hash"],
        p_fencing_token=1,
        p_descriptor_digest=identity["descriptor_digest"],
    )


def _append_call(fiber_id: str, episode_id: str, effect_id: str, target_key: str, *, delay_ms: int) -> EntrypointInvocation:
    return entrypoint_call(
        "w4ep_invoke_inverse_write",
        p_effects=[effect_payload(fiber_id=fiber_id, episode_id=episode_id, effect_id=effect_id, target_key=target_key)],
        p_prewrite_delay_ms=delay_ms,
    )


def _edge_exact_row(evaluation_window: Mapping[str, Any], analysis: Mapping[str, Any], ctid: str | None) -> bool:
    hits = analysis.get("visible_tuple_lock_samples") or []
    if hits and ctid:
        return all(f"({hit['coordinate'][1]},{hit['coordinate'][2]})" == ctid for hit in hits if hit.get("coordinate"))
    return analysis.get("attribution") in {"visible_tuple_lock", "controlled_single_row_xact_wait"}


def _target_row_evidence(bracket: Mapping[str, Any], target: TargetSpec) -> dict[str, Any]:
    """Compact exact-row identity/coordinate evidence for one bracketed target."""
    row = ((bracket.get("rows") or {}).get(_target_label(target))) or {}
    return {
        "target": target.as_dict(),
        "status": row.get("status"),
        "relation": row.get("relation"),
        "relation_oid": row.get("relation_oid"),
        "ctid": row.get("ctid"),
        "xmin": row.get("xmin"),
        "xmax": row.get("xmax"),
        "key": normalize_json(row.get("key")),
        "row": normalize_json(row.get("row")),
    }


def _lock_rows_for_pid(snapshot: Mapping[str, Any], pid: int) -> list[dict[str, Any]]:
    backend = (snapshot.get("backends") or {}).get(str(pid)) or {}
    locks = backend.get("locks") or {}
    rows = locks.get("rows") or []
    return [row for row in rows if isinstance(row, dict)]


def _backend_root_marker_rows(snapshot: Mapping[str, Any], pid: int) -> list[dict[str, Any]]:
    """Granted backend-scoped root-marker rows visible for one backend."""
    return [
        row
        for row in _lock_rows_for_pid(snapshot, pid)
        if row.get("locktype") == "advisory"
        and str(row.get("classid")) == "1463025665"
        and str(row.get("objid")) == str(pid)
        and str(row.get("objsubid")) == "2"
        and row.get("granted") is True
    ]


def _backend_relation_lock_rows(snapshot: Mapping[str, Any], pid: int, relation_oid: Any, mode: str) -> list[dict[str, Any]]:
    return [
        row
        for row in _lock_rows_for_pid(snapshot, pid)
        if row.get("locktype") == "relation"
        and str(row.get("relation_oid")) == str(relation_oid)
        and row.get("mode") == mode
        and row.get("granted") is True
    ]


def _delta_added_rows(delta: Mapping[str, Any], table: str) -> list[dict[str, Any]]:
    rows = (delta.get(table) or {}).get("added") or []
    return [row for row in rows if isinstance(row, dict)]


def _business_delta(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    return diff_projections(_business_projection(before), _business_projection(after))


# --------------------------------------------------------------------------- 9
def run_append_vs_seal(
    harness: W4ConcurrencyHarness,
    *,
    fiber_id: str,
    episode_id: str,
    release: str,
    prewrite_delay_ms: int | None = None,
) -> dict[str, Any]:
    """Best-available real execution of plan §7.3 ``append-vs-seal``.

    The literal successful-append-holder versus actual-seal-scan overlap remains
    state-machine unreachable and is not fabricated.  The measured runtime chain is
    append holder (Active/unsealed, episode FOR SHARE, prewrite delay) ->
    ``w4ep_transition_unloading`` drain waiter -> committed Active→Unloading
    transition -> real consumption/seal scan.  The reverse direction remains a
    real episode-row race: a seal/consumption holder owns FOR UPDATE while the
    runtime append waits FOR SHARE.
    """
    release = validate_release(release)
    run = ScheduleRun("append-vs-seal", harness)
    delay = harness.timing.holder_prewrite_delay_ms if prewrite_delay_ms is None else int(prewrite_delay_ms)
    race_delay = max(delay, 600)
    try:
        a = harness.make_actor("A-append", role=ROLE_OWNER)
        t = harness.make_actor("T-transition", role=ROLE_OWNER)
        s = harness.make_actor("S-seal", role=ROLE_OWNER)
        p = harness.make_actor("P-fixture", role=ROLE_FIXTURE)
        sampler = run.sampler()
        _setup_fiber(run, a, fiber_id)
        setup_keys = [f"ta-{episode_id}-setup-a", f"ta-{episode_id}-setup-b"]
        setup_identities = _setup_active_inverse_batch(
            run, a, sampler, fiber_id=fiber_id, episode_id=episode_id,
            target_keys=setup_keys, effect_prefix=f"setup-{episode_id}", register_fiber=False,
        )
        append_key = f"ta-{episode_id}-append"
        post_transition_key = f"ta-{episode_id}-posttransition"
        post_key = f"ta-{episode_id}-postseal"
        write_keys = [*setup_keys, append_key, post_transition_key, post_key]

        # --- Real adjudicated causal chain: successful Active append holder
        # (episode FOR SHARE) → w4ep_transition_unloading waiter/drain → seal.
        write_before = _project_scope(sampler, fiber_id, episode_id, write_keys)
        write_episode_target = TargetSpec("episode", fiber_id=fiber_id, episode_id=episode_id, independent_fixture_probe_bound=True)
        write_targets = _window_targets(TargetSpec("authority"), write_episode_target)
        write_bracket_before = sampler.bracket(write_targets)
        run.begin(a, "A-write-begin")
        a_call = _append_call(fiber_id, episode_id, f"append-{episode_id}", append_key, delay_ms=race_delay)
        a.call("A-write-append", a_call)
        append_sleep_barrier = sampler.wait_for_wait_event(
            _pid(a), wait_event_type="Timeout", wait_event="PgSleep", deadline=run.deadline(harness.timing.result_timeout_s)
        )
        if append_sleep_barrier.get("status") != "observed":
            raise InvalidTiming("append holder did not reach the post-admission prewrite sleep barrier")
        run.begin(t, "T-write-begin")
        transition_call = entrypoint_call("w4ep_transition_unloading", p_fiber_id=fiber_id, p_episode_id=episode_id, p_prewrite_delay_ms=0)
        transition_dispatched_ns = run.dispatch_waiter(t, "T-write-transition", transition_call)
        transition_window = sampler.sample_until_edges(
            waiter_pids=[_pid(t)],
            holder_pids=[_pid(a)],
            targets=write_targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers={_pid(t): {_pid(a)}},
            phase_provider=_phase_provider(run),
        )
        # Independent fixture binding on the same exact episode row.  The FOR
        # UPDATE probe queues behind the runtime transition waiter; it is evidence
        # binding only and does not change the holder->transition drain order.
        run.begin(p, "P-write-binding-begin")
        write_fixture_call = probe_lock(row_kind="episode", fiber_id=fiber_id, episode_id=episode_id, lock_mode="update")
        run.dispatch_waiter(p, "P-write-binding", write_fixture_call)
        write_fixture_window = sampler.sample_until_edges(
            waiter_pids=[_pid(p)],
            holder_pids=[_pid(a), _pid(t)],
            targets=write_targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers={_pid(p): {_pid(a), _pid(t)}},
            phase_provider=_phase_provider(run),
        )
        write_during = _project_scope(sampler, fiber_id, episode_id, write_keys)
        write_bracket_during = sampler.bracket(write_targets)
        write_holder_snapshot = sampler.snapshot(pids=[_pid(a)], targets=write_targets)
        write_holder_xid = _backend_xid(write_holder_snapshot, _pid(a))
        append_record, append_json = run.finish(a, "A-write-append")
        if not is_success_outcome(append_record.outcome(), harness.outcomes) or append_record.transaction_status_after != "PQTRANS_INTRANS":
            raise ScheduleFailure("append holder did not succeed inside an open transaction", outcome=append_record.outcome(), sqlstate=append_record.sqlstate())
        append_release_record = run.release(a, "A-write-release", release)
        after_append_release = _project_scope(sampler, fiber_id, episode_id, write_keys)
        transition_record, transition_json = run.finish(t, "T-write-transition")
        _require_outcome(run, transition_record, "lifecycle_control_success", "append drain transition")
        transition_commit_record = run.commit(t, "T-write-transition-commit")
        write_fixture_record, write_fixture_json = run.finish(p, "P-write-binding")
        run.rollback(p, "P-write-binding-rollback")
        after_transition = _project_scope(sampler, fiber_id, episode_id, write_keys)
        transition_analysis = analyze_wait_edges(
            transition_window,
            target=write_episode_target,
            before_coordinates=write_bracket_before,
            after_coordinates=write_bracket_during,
            holder_release_outcome={"release": release, "actor": "A-append"},
            holder_backend_xid=write_holder_xid,
        )
        post_transition_append_record = run.run_atomic_call(
            a,
            "A-posttransition-append",
            _append_call(fiber_id, episode_id, f"posttransition-{episode_id}", post_transition_key, delay_ms=0),
        )
        post_transition_append_json = _require_outcome(run, post_transition_append_record, "POST_SEAL_REJECT", "post-transition append admission probe")
        after_post_transition = _project_scope(sampler, fiber_id, episode_id, write_keys)
        write_head = _inverse_head_identity(after_transition, "append write-order branch")
        consume_record = run.run_atomic_call(
            s,
            "S-write-consume",
            _consume_call(fiber_id, episode_id, write_head, force_local_error=False, prewrite_delay_ms=0, postfailure_delay_ms=0),
        )
        consume_json = _require_outcome(run, consume_record, "CONSUMED", "append write-order seal scan")
        after_consume = _project_scope(sampler, fiber_id, episode_id, write_keys)
        post_append_record = run.run_atomic_call(
            a,
            "A-postseal-append",
            _append_call(fiber_id, episode_id, f"postseal-{episode_id}", post_key, delay_ms=0),
        )
        post_append_json = _require_outcome(run, post_append_record, "POST_SEAL_REJECT", "post-seal append admission probe")
        write_after = _project_scope(sampler, fiber_id, episode_id, write_keys)
        append_effect_id = f"append-{episode_id}"
        transition_roster = after_transition.get("inverse_ledger", {}).get("rows") or []
        committed_append_rows = [row for row in transition_roster if row.get("effect_id") == append_effect_id]
        consume_seq = str((consume_json or {}).get("inverse_seq"))

        # --- Reverse-order real runtime race: valid seal consumption holds episode
        # FOR UPDATE through its post-lock prewrite sleep; append waits FOR SHARE.
        reverse_episode = f"{episode_id}-reverse"
        reverse_setup_keys = [f"ta-{reverse_episode}-setup-a", f"ta-{reverse_episode}-setup-b"]
        reverse_identities = _setup_active_inverse_batch(
            run, a, sampler, fiber_id=fiber_id, episode_id=reverse_episode,
            target_keys=reverse_setup_keys, effect_prefix=f"setup-{reverse_episode}", register_fiber=False,
        )
        _transition_episode_unloading(run, s, fiber_id, reverse_episode, "S-reverse-setup-transition")
        reverse_key = f"ta-{reverse_episode}-append"
        reverse_keys = [*reverse_setup_keys, reverse_key]
        reverse_before = _project_scope(sampler, fiber_id, reverse_episode, reverse_keys)
        reverse_head = _inverse_head_identity(reverse_before, "reverse append/seal race")
        reverse_episode_target = TargetSpec("episode", fiber_id=fiber_id, episode_id=reverse_episode, independent_fixture_probe_bound=True)
        reverse_targets = _window_targets(TargetSpec("authority"), reverse_episode_target)
        reverse_bracket_before = sampler.bracket(reverse_targets)
        run.begin(s, "S-reverse-begin")
        reverse_consume_call = _consume_call(
            fiber_id, reverse_episode, reverse_head,
            force_local_error=False, prewrite_delay_ms=race_delay, postfailure_delay_ms=0,
        )
        s.call("S-reverse-consume", reverse_consume_call)
        sleep_barrier = sampler.wait_for_wait_event(
            _pid(s), wait_event_type="Timeout", wait_event="PgSleep", deadline=run.deadline(harness.timing.result_timeout_s)
        )
        if sleep_barrier.get("status") != "observed":
            raise InvalidTiming("reverse seal holder did not reach the post-lock prewrite sleep barrier")
        run.begin(a, "A-reverse-begin")
        reverse_append_call = _append_call(fiber_id, reverse_episode, f"append-{reverse_episode}", reverse_key, delay_ms=0)
        run.dispatch_waiter(a, "A-reverse-append", reverse_append_call)
        reverse_window = sampler.sample_until_edges(
            waiter_pids=[_pid(a)],
            holder_pids=[_pid(s)],
            targets=reverse_targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers={_pid(a): {_pid(s)}},
            phase_provider=_phase_provider(run),
        )
        # Independent fixture binding: while the same seal holder still owns the
        # episode FOR UPDATE, a fixture-only probe requests FOR SHARE on the exact
        # episode row.  It is compatible with the already-waiting append's future
        # share lock, so it cannot change the runtime waiter's release order.
        run.begin(p, "P-reverse-binding-begin")
        reverse_fixture_call = probe_lock(row_kind="episode", fiber_id=fiber_id, episode_id=reverse_episode, lock_mode="share")
        run.dispatch_waiter(p, "P-reverse-binding", reverse_fixture_call)
        reverse_fixture_window = sampler.sample_until_edges(
            waiter_pids=[_pid(p)],
            holder_pids=[_pid(s), _pid(a)],
            targets=reverse_targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers={_pid(p): {_pid(s), _pid(a)}},
            phase_provider=_phase_provider(run),
        )
        if not reverse_fixture_window.get("all_required_edges_seen"):
            raise InvalidTiming("independent fixture episode-row binding probe did not form a holder edge")
        reverse_during = _project_scope(sampler, fiber_id, reverse_episode, reverse_keys)
        reverse_bracket_during = sampler.bracket(reverse_targets)
        reverse_consume_record, reverse_consume_json = run.finish(s, "S-reverse-consume")
        reverse_snapshot = sampler.snapshot(pids=[_pid(s)], targets=reverse_targets)
        reverse_holder_xid = _backend_xid(reverse_snapshot, _pid(s))
        reverse_seal_release = run.release(s, "S-reverse-release", release)
        reverse_fixture_record, reverse_fixture_json = run.finish(p, "P-reverse-binding")
        run.rollback(p, "P-reverse-binding-rollback")
        reverse_append_record, reverse_append_json = run.finish(a, "A-reverse-append")
        run.commit(a, "A-reverse-commit")
        reverse_after = _project_scope(sampler, fiber_id, reverse_episode, reverse_keys)
        reverse_analysis = analyze_wait_edges(
            reverse_window,
            target=reverse_episode_target,
            before_coordinates=reverse_bracket_before,
            after_coordinates=reverse_bracket_during,
            holder_release_outcome={"release": release, "actor": "S-seal"},
            holder_backend_xid=reverse_holder_xid,
        )
        reverse_ctid = ((reverse_bracket_during.get("rows") or {}).get(_target_label(reverse_episode_target)) or {}).get("ctid")

        write_delta = _scope_delta_summary(write_before, after_append_release)
        consume_delta = _scope_delta_summary(after_transition, after_consume)
        post_transition_append_delta = _scope_delta_summary(after_transition, after_post_transition)
        post_append_delta = _scope_delta_summary(after_consume, write_after)
        reverse_release_delta = _scope_delta_summary(reverse_during, reverse_after)
        evaluation = {
            "sql_semantic_blockers": [],
            "sql_semantic_context": [SQL_ADMISSION_STATE_BLOCKER],
            "literal_overlap_evidence_complete": False,
            "write_order_branch": {
                "ordering_model": "runtime Active/unsealed append holder (episode FOR SHARE, prewrite delay) -> separate w4ep_transition_unloading drain waiter -> committed Active-to-Unloading transition -> seal scan; no direct holder/seal overlap is fabricated",
                "evidence_origin": "runtime",
                "holder_started_active_unsealed": ((_scope_facts(write_before).get("episode") or {}).get("lifecycle_state") == "Active" and (_scope_facts(write_before).get("episode") or {}).get("inverse_intake_sealed") is False),
                "prewrite_delay_ms": race_delay,
                "append_outcome": append_record.outcome(),
                "append_release": release,
                "append_release_causality": {
                    "release_finished_monotonic_ns": append_release_record.finished_monotonic_ns,
                    "consume_call_submitted_monotonic_ns": consume_record.submitted_monotonic_ns,
                    "append_release_before_consume_scan": bool(append_release_record.finished_monotonic_ns and consume_record.submitted_monotonic_ns and append_release_record.finished_monotonic_ns < consume_record.submitted_monotonic_ns),
                },
                "drain_chain": {
                    "chain": "successful_append_holder -> w4ep_transition_unloading drain -> seal scan",
                    "sleep_barrier": append_sleep_barrier,
                    "transition_dispatched_monotonic_ns": transition_dispatched_ns,
                    "transition_outcome": transition_record.outcome(),
                    "wait_edge": _evaluation_flags(transition_window, transition_analysis),
                    "edge_on_exact_episode_row": _edge_exact_row(transition_window, transition_analysis, ((write_bracket_during.get("rows") or {}).get(_target_label(write_episode_target)) or {}).get("ctid")),
                    "release_causality": _causality((transition_window.get("first_edge") or {}).get(str(_pid(t)), {}).get("monotonic_ns"), append_release_record.submitted_monotonic_ns, append_release_record.finished_monotonic_ns or 0, transition_record.finished_monotonic_ns),
                    "no_committed_delta_while_waiting": projection_digests(_business_projection(write_before)) == projection_digests(_business_projection(write_during)),
                    "edge_gone_after_release": _edge_gone(sampler, _pid(t)),
                    "transition_finished_before_seal_scan": bool(transition_record.finished_monotonic_ns and consume_record.submitted_monotonic_ns and transition_record.finished_monotonic_ns < consume_record.submitted_monotonic_ns),
                    "transition_committed_before_seal_scan": bool(transition_commit_record.finished_monotonic_ns and consume_record.submitted_monotonic_ns and transition_commit_record.finished_monotonic_ns < consume_record.submitted_monotonic_ns),
                    "exact_episode_rows": {"before": _target_row_evidence(write_bracket_before, write_episode_target), "during_wait": _target_row_evidence(write_bracket_during, write_episode_target)},
                    "independent_fixture_binding": {
                        "probe_outcome": write_fixture_record.outcome(),
                        "probe_lock_acquired": write_fixture_record.outcome() == "fixture_probe_lock_acquired",
                        "probe_ctid": (((write_fixture_json or {}).get("diagnostic") or {}).get("ctid")),
                        "probe_edge_observed": bool(write_fixture_window.get("all_required_edges_seen")),
                        "probe_lock_mode": "update",
                        "probe_row_kind": "episode",
                    },
                },
                "commit_roster_contains_new_inverse": (release != "commit") or bool(committed_append_rows),
                "rollback_roster_excludes_new_inverse": (release != "rollback") or not committed_append_rows,
                "consume_outcome": consume_record.outcome(),
                "consume_selected_seq": consume_seq,
                "commit_selected_new_inverse": (release != "commit") or (bool(committed_append_rows) and consume_seq == str(committed_append_rows[0].get("seq"))),
                "rollback_selected_baseline_inverse": (release != "rollback") or consume_seq in {row["seq"] for row in setup_identities},
                "seal_facts": _seal_payload_facts(consume_json),
                "posttransition_append_outcome": post_transition_append_record.outcome(),
                "posttransition_append_zero_delta": not any(item["added_count"] or item["removed_count"] for item in post_transition_append_delta.values()),
                "postseal_append_outcome": post_append_record.outcome(),
                "postseal_append_zero_delta": not any(item["added_count"] or item["removed_count"] for item in post_append_delta.values()),
            },
            "reverse_order_real_edge": {
                "sleep_barrier": sleep_barrier,
                "seal_holder_outcome": reverse_consume_record.outcome(),
                "append_waiter_outcome": reverse_append_record.outcome(),
                "seal_release": release,
                "wait_edge": _evaluation_flags(reverse_window, reverse_analysis),
                "independent_fixture_binding": {
                    "probe_outcome": reverse_fixture_record.outcome(),
                    "probe_lock_acquired": reverse_fixture_record.outcome() == "fixture_probe_lock_acquired",
                    "probe_ctid": (((reverse_fixture_json or {}).get("diagnostic") or {}).get("ctid")),
                    "probe_edge_observed": bool(reverse_fixture_window.get("all_required_edges_seen")),
                    "probe_lock_mode": "share",
                    "probe_row_kind": "episode",
                },
                "edge_on_exact_episode_row": _edge_exact_row(reverse_window, reverse_analysis, reverse_ctid),
                "release_causality": _causality((reverse_window.get("first_edge") or {}).get(str(_pid(a)), {}).get("monotonic_ns"), reverse_seal_release.submitted_monotonic_ns, reverse_seal_release.finished_monotonic_ns or 0, reverse_append_record.finished_monotonic_ns),
                "edge_gone_after_release": _edge_gone(sampler, _pid(a)),
                "no_committed_delta_while_waiting": projection_digests(_business_projection(reverse_before)) == projection_digests(_business_projection(reverse_during)),
                "post_release_append_rejected": reverse_append_record.outcome() == "POST_SEAL_REJECT",
                "post_release_locked_lifecycle_state": (((reverse_append_json or {}).get("diagnostic") or {}).get("lifecycle_state")),
                "post_release_locked_inverse_intake_sealed": (((reverse_append_json or {}).get("diagnostic") or {}).get("inverse_intake_sealed")),
                "commit_seal_facts_persisted": (release != "commit") or bool(((_scope_facts(reverse_after).get("episode") or {}).get("inverse_intake_sealed"))),
                "rollback_seal_facts_absent": (release != "rollback") or not bool(((_scope_facts(reverse_after).get("episode") or {}).get("inverse_intake_sealed"))),
            },
        }
        return run.envelope(
            {
                "attempt_kind": "valid",
                "release": release,
                "fiber_id": fiber_id,
                "episode_id": episode_id,
                "setup_inverse_identities": setup_identities,
                "write_order": {
                    "append": _waiter_summary(append_record, append_json),
                    "transition": _waiter_summary(transition_record, transition_json, _binding_for(transition_window, _pid(t), transition_record.sql)),
                    "consume": _waiter_summary(consume_record, consume_json),
                    "posttransition_append": _waiter_summary(post_transition_append_record, post_transition_append_json),
                    "postseal_append": _waiter_summary(post_append_record, post_append_json),
                    "independent_fixture_probe": {
                        "summary": _waiter_summary(write_fixture_record, write_fixture_json),
                        "window": {key: value for key, value in write_fixture_window.items() if key != "samples"},
                        "pg_locks_samples": write_fixture_window.get("samples", []),
                    },
                    "projections": {"before": write_before, "during_transition_wait": write_during, "after_append_release": after_append_release, "after_transition": after_transition, "after_posttransition_probe": after_post_transition, "after_consume": after_consume, "after_postseal_probe": write_after},
                    "transition_wait_edges": transition_analysis,
                    "transition_window": {key: value for key, value in transition_window.items() if key != "samples"},
                    "transition_pg_locks_samples": transition_window.get("samples", []),
                    "transition_brackets": {"before": write_bracket_before, "during_wait": write_bracket_during},
                    "committed_deltas": {"append_release_vs_before": write_delta, "posttransition_probe_vs_after_transition": post_transition_append_delta, "consume_vs_after_transition": consume_delta, "postseal_probe_vs_after_consume": post_append_delta},
                },
                "reverse_order_probe": {
                    "seal_holder": _waiter_summary(reverse_consume_record, reverse_consume_json, _binding_for(reverse_window, _pid(s), reverse_consume_record.sql)),
                    "append_waiter": _waiter_summary(reverse_append_record, reverse_append_json, _binding_for(reverse_window, _pid(a), reverse_append_record.sql)),
                    "inverse_identities": reverse_identities,
                    "wait_edges": reverse_analysis,
                    "independent_fixture_probe": {
                        "summary": _waiter_summary(reverse_fixture_record, reverse_fixture_json),
                        "window": {key: value for key, value in reverse_fixture_window.items() if key != "samples"},
                        "pg_locks_samples": reverse_fixture_window.get("samples", []),
                    },
                    "window": {key: value for key, value in reverse_window.items() if key != "samples"},
                    "pg_locks_samples": reverse_window.get("samples", []),
                    "brackets": {"before": reverse_bracket_before, "during_wait": reverse_bracket_during},
                    "projections": {"before": reverse_before, "during_wait": reverse_during, "after": reverse_after},
                    "committed_deltas": {"release_vs_during": reverse_release_delta, "before_vs_after": _scope_delta_summary(reverse_before, reverse_after)},
                },
                "post_commit_observer": {
                    "write_order_episode": _scope_facts(write_after),
                    "reverse_episode": _scope_facts(reverse_after),
                },
                "write_set_facts": {
                    "append_release_delta": write_delta,
                    "seal_consume_delta": consume_delta,
                    "posttransition_append_delta": post_transition_append_delta,
                    "postseal_append_delta": post_append_delta,
                    "reverse_release_delta": reverse_release_delta,
                },
                "evaluation": evaluation,
                "failure": None,
                "missing": None,
            }
        )
    except InvalidTiming as exc:
        return run.envelope({"attempt_kind": "invalid_timing", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "invalid_timing", "reason": str(exc)}, "evaluation": None, "missing": None})
    except (ScheduleFailure, HarnessTimeout, HarnessError) as exc:
        return run.envelope({"attempt_kind": "valid", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "deterministic" if isinstance(exc, ScheduleFailure) else "infrastructure", "reason": str(exc), "details": getattr(exc, "details", {})}, "evaluation": None, "missing": None})
    except Exception as exc:  # noqa: BLE001
        return run.envelope({"attempt_kind": "infrastructure_error", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "infrastructure", "reason": f"{type(exc).__name__}: {exc}"}, "evaluation": None, "missing": None})


# --------------------------------------------------------------------------- 10
def run_intent_vs_seal(
    harness: W4ConcurrencyHarness,
    *,
    fiber_id: str,
    episode_id: str,
    release: str,
    intent_statuses: Sequence[str] = ACTIVE_INTENT_STATUSES,
    terminal_statuses: Sequence[str] = TERMINAL_INTENT_STATUSES,
    prewrite_delay_ms: int | None = None,
) -> dict[str, Any]:
    """Best-available real execution of plan §7.3 ``intent-vs-seal``.

    The runtime PLANNED branch proves the adjudicated causal chain: acquisition
    holder (Active/unsealed, episode FOR SHARE held open) -> transition drain ->
    committed Unloading -> seal scan.  Claimed/dispatched/unknown scan states are
    explicitly labelled ``fixture_injected`` because the SQL surface has no runtime
    transition writer.  The reverse-order runtime race remains seal FOR UPDATE
    versus acquisition FOR SHARE.
    """
    release = validate_release(release)
    statuses = tuple(intent_statuses)
    terminal = tuple(terminal_statuses)
    unknown = sorted(set(statuses) - set(ACTIVE_INTENT_STATUSES))
    unknown_terminal = sorted(set(terminal) - set(TERMINAL_INTENT_STATUSES))
    if unknown or unknown_terminal:
        raise ValueError(
            f"unsupported intent statuses active={unknown} terminal={unknown_terminal}; "
            f"expected subsets of {ACTIVE_INTENT_STATUSES} and {TERMINAL_INTENT_STATUSES}"
        )
    run = ScheduleRun("intent-vs-seal", harness)
    delay = harness.timing.holder_prewrite_delay_ms if prewrite_delay_ms is None else int(prewrite_delay_ms)
    race_delay = max(delay, 600)
    try:
        i = harness.make_actor("I-intent", role=ROLE_OWNER)
        s = harness.make_actor("S-seal", role=ROLE_OWNER)
        f = harness.make_actor("F-fixture", role=ROLE_FIXTURE)
        sampler = run.sampler()
        _setup_fiber(run, i, fiber_id)

        # Real adjudicated causal chain: successful PLANNED acquisition holder
        # (episode FOR SHARE) → w4ep_transition_unloading drain → seal scan.
        planned_keys = [f"ta-{episode_id}-planned-a", f"ta-{episode_id}-planned-b"]
        planned_identities = _setup_active_inverse_batch(
            run, i, sampler, fiber_id=fiber_id, episode_id=episode_id,
            target_keys=planned_keys, effect_prefix=f"setup-{episode_id}", register_fiber=False,
        )
        planned_before = _project_scope(sampler, fiber_id, episode_id, planned_keys)
        planned_episode_target = TargetSpec("episode", fiber_id=fiber_id, episode_id=episode_id, independent_fixture_probe_bound=True)
        planned_targets = _window_targets(TargetSpec("authority"), planned_episode_target)
        planned_bracket_before = sampler.bracket(planned_targets)
        planned_execution = f"exec-{episode_id}-race"
        run.begin(i, "I-planned-begin")
        planned_record = run.run_call(i, "I-planned-intent", _process_intent_call(fiber_id, episode_id, planned_execution, input_hash=f"sha256:{planned_execution}"))
        planned_json = _require_outcome(run, planned_record, "acquisition_planned_success", "runtime PLANNED acquisition intent")
        if planned_record.transaction_status_after != "PQTRANS_INTRANS":
            raise ScheduleFailure("runtime PLANNED acquisition intent did not remain in an open harness transaction", transaction_status=planned_record.transaction_status_after)
        # The frozen ProcessIntentPlanned signature has no prewrite-delay argument.
        # Keep the already-acquired episode SHARE lock continuously held in the
        # same open transaction through an explicit harness-controlled hold-open
        # sleep; this is recorded separately from entrypoint-internal prewrite
        # delay rather than being mislabelled as SQL prewrite evidence.
        hold_open_sql = f"SELECT pg_sleep({race_delay / 1000.0})"
        i.execute("I-planned-hold-open", hold_open_sql, kind="hold_open_delay")
        i.wait_dispatched("I-planned-hold-open", timeout_seconds=harness.timing.dispatched_timeout_s)
        planned_sleep_barrier = sampler.wait_for_wait_event(
            _pid(i), wait_event_type="Timeout", wait_event="PgSleep", deadline=run.deadline(harness.timing.result_timeout_s)
        )
        if planned_sleep_barrier.get("status") != "observed":
            raise InvalidTiming("PLANNED intent holder did not reach the open-transaction hold sleep barrier")
        run.begin(s, "S-planned-begin")
        planned_transition_call = entrypoint_call("w4ep_transition_unloading", p_fiber_id=fiber_id, p_episode_id=episode_id, p_prewrite_delay_ms=0)
        planned_transition_dispatched_ns = run.dispatch_waiter(s, "S-planned-transition", planned_transition_call)
        planned_transition_window = sampler.sample_until_edges(
            waiter_pids=[_pid(s)],
            holder_pids=[_pid(i)],
            targets=planned_targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers={_pid(s): {_pid(i)}},
            phase_provider=_phase_provider(run),
        )
        # Independent fixture FOR UPDATE binding on the same exact episode row.
        run.begin(f, "F-planned-binding-begin")
        planned_fixture_call = probe_lock(row_kind="episode", fiber_id=fiber_id, episode_id=episode_id, lock_mode="update")
        run.dispatch_waiter(f, "F-planned-binding", planned_fixture_call)
        planned_fixture_window = sampler.sample_until_edges(
            waiter_pids=[_pid(f)],
            holder_pids=[_pid(i), _pid(s)],
            targets=planned_targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers={_pid(f): {_pid(i), _pid(s)}},
            phase_provider=_phase_provider(run),
        )
        planned_during = _project_scope(sampler, fiber_id, episode_id, planned_keys)
        planned_bracket_during = sampler.bracket(planned_targets)
        planned_holder_snapshot = sampler.snapshot(pids=[_pid(i)], targets=planned_targets)
        planned_holder_xid = _backend_xid(planned_holder_snapshot, _pid(i))
        planned_hold_record, _planned_hold_json = run.finish(i, "I-planned-hold-open")
        planned_release = run.release(i, "I-planned-release", release)
        after_intent_release = _project_scope(sampler, fiber_id, episode_id, planned_keys)
        planned_transition_record, planned_transition_json = run.finish(s, "S-planned-transition")
        _require_outcome(run, planned_transition_record, "lifecycle_control_success", "planned-intent drain transition")
        planned_transition_commit_record = run.commit(s, "S-planned-transition-commit")
        planned_fixture_record, planned_fixture_json = run.finish(f, "F-planned-binding")
        run.rollback(f, "F-planned-binding-rollback")
        after_planned_transition = _project_scope(sampler, fiber_id, episode_id, planned_keys)
        planned_transition_analysis = analyze_wait_edges(
            planned_transition_window,
            target=planned_episode_target,
            before_coordinates=planned_bracket_before,
            after_coordinates=planned_bracket_during,
            holder_release_outcome={"release": release, "actor": "I-intent"},
            holder_backend_xid=planned_holder_xid,
        )
        post_transition_execution = f"exec-{episode_id}-posttransition"
        post_transition_acquire_record = run.run_atomic_call(
            i,
            "I-posttransition-acquire",
            _process_intent_call(fiber_id, episode_id, post_transition_execution, input_hash=f"sha256:{post_transition_execution}"),
        )
        post_transition_acquire_json = _require_outcome(run, post_transition_acquire_record, "POST_SEAL_REJECT", "post-transition acquisition admission probe")
        after_post_transition = _project_scope(sampler, fiber_id, episode_id, planned_keys)
        planned_head = _inverse_head_identity(after_planned_transition, "planned intent/seal branch")
        planned_consume_record = run.run_atomic_call(
            s,
            "S-planned-consume",
            _consume_call(fiber_id, episode_id, planned_head, force_local_error=False, prewrite_delay_ms=0, postfailure_delay_ms=0),
        )
        planned_consume_json = planned_consume_record.returned_json() or {}
        planned_after = _project_scope(sampler, fiber_id, episode_id, planned_keys)
        planned_seal = _seal_payload_facts(planned_consume_json)
        if release == "commit":
            _require_outcome(run, planned_consume_record, "DEFER_UNTIL_SEALED", "committed PLANNED intent seal scan")
        else:
            _require_outcome(run, planned_consume_record, "CONSUMED", "rolled-back PLANNED intent seal scan")
        post_scan_execution = f"exec-{episode_id}-postscan"
        post_scan_acquire_record = run.run_atomic_call(
            i,
            "I-postscan-acquire",
            _process_intent_call(fiber_id, episode_id, post_scan_execution, input_hash=f"sha256:{post_scan_execution}"),
        )
        post_scan_acquire_json = _require_outcome(run, post_scan_acquire_record, "POST_SEAL_REJECT", "post-scan acquisition admission probe")
        after_post_scan = _project_scope(sampler, fiber_id, episode_id, planned_keys)

        # Reverse-order real runtime race: seal/consumption holds episode FOR UPDATE
        # in its legal post-lock sleep, while a new acquisition intent waits FOR SHARE.
        reverse_episode = f"{episode_id}-reverse"
        reverse_setup_keys = [f"ta-{reverse_episode}-setup-a", f"ta-{reverse_episode}-setup-b"]
        reverse_identities = _setup_active_inverse_batch(
            run, i, sampler, fiber_id=fiber_id, episode_id=reverse_episode,
            target_keys=reverse_setup_keys, effect_prefix=f"setup-{reverse_episode}", register_fiber=False,
        )
        _transition_episode_unloading(run, s, fiber_id, reverse_episode, "S-reverse-setup-transition")
        reverse_before = _project_scope(sampler, fiber_id, reverse_episode, reverse_setup_keys)
        reverse_head = _inverse_head_identity(reverse_before, "reverse intent/seal race")
        reverse_episode_target = TargetSpec("episode", fiber_id=fiber_id, episode_id=reverse_episode, independent_fixture_probe_bound=True)
        reverse_targets = _window_targets(TargetSpec("authority"), reverse_episode_target)
        reverse_bracket_before = sampler.bracket(reverse_targets)
        run.begin(s, "S-reverse-begin")
        reverse_consume_call = _consume_call(
            fiber_id, reverse_episode, reverse_head,
            force_local_error=False, prewrite_delay_ms=race_delay, postfailure_delay_ms=0,
        )
        s.call("S-reverse-consume", reverse_consume_call)
        sleep_barrier = sampler.wait_for_wait_event(
            _pid(s), wait_event_type="Timeout", wait_event="PgSleep", deadline=run.deadline(harness.timing.result_timeout_s)
        )
        if sleep_barrier.get("status") != "observed":
            raise InvalidTiming("reverse seal holder did not reach the post-lock prewrite sleep barrier")
        reverse_execution = f"exec-{reverse_episode}"
        run.begin(i, "I-reverse-begin")
        reverse_intent_call = _process_intent_call(fiber_id, reverse_episode, reverse_execution, input_hash=f"sha256:{reverse_execution}")
        run.dispatch_waiter(i, "I-reverse-intent", reverse_intent_call)
        reverse_window = sampler.sample_until_edges(
            waiter_pids=[_pid(i)],
            holder_pids=[_pid(s)],
            targets=reverse_targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers={_pid(i): {_pid(s)}},
            phase_provider=_phase_provider(run),
        )
        # Independent fixture binding on the exact episode row while the same
        # seal holder still owns FOR UPDATE.  A fixture FOR SHARE probe is
        # compatible with the runtime acquisition waiter's future share lock.
        run.begin(f, "F-reverse-binding-begin")
        reverse_fixture_call = probe_lock(row_kind="episode", fiber_id=fiber_id, episode_id=reverse_episode, lock_mode="share")
        run.dispatch_waiter(f, "F-reverse-binding", reverse_fixture_call)
        reverse_fixture_window = sampler.sample_until_edges(
            waiter_pids=[_pid(f)],
            holder_pids=[_pid(s), _pid(i)],
            targets=reverse_targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
            accepted_blockers={_pid(f): {_pid(s), _pid(i)}},
            phase_provider=_phase_provider(run),
        )
        if not reverse_fixture_window.get("all_required_edges_seen"):
            raise InvalidTiming("independent fixture episode-row binding probe did not form a holder edge")
        reverse_during = _project_scope(sampler, fiber_id, reverse_episode, reverse_setup_keys)
        reverse_bracket_during = sampler.bracket(reverse_targets)
        reverse_consume_record, reverse_consume_json = run.finish(s, "S-reverse-consume")
        reverse_snapshot = sampler.snapshot(pids=[_pid(s)], targets=reverse_targets)
        reverse_holder_xid = _backend_xid(reverse_snapshot, _pid(s))
        reverse_seal_release = run.release(s, "S-reverse-release", release)
        reverse_fixture_record, reverse_fixture_json = run.finish(f, "F-reverse-binding")
        run.rollback(f, "F-reverse-binding-rollback")
        reverse_intent_record, reverse_intent_json = run.finish(i, "I-reverse-intent")
        run.commit(i, "I-reverse-commit")
        reverse_after = _project_scope(sampler, fiber_id, reverse_episode, reverse_setup_keys)
        reverse_analysis = analyze_wait_edges(
            reverse_window,
            target=reverse_episode_target,
            before_coordinates=reverse_bracket_before,
            after_coordinates=reverse_bracket_during,
            holder_release_outcome={"release": release, "actor": "S-seal"},
            holder_backend_xid=reverse_holder_xid,
        )
        reverse_ctid = ((reverse_bracket_during.get("rows") or {}).get(_target_label(reverse_episode_target)) or {}).get("ctid")

        # Authorized fixture scan matrix for all active statuses.  These fixture
        # writes are labelled setup facts; they are not runtime partial writes.
        scan_results: dict[str, Any] = {}
        for status in statuses:
            scan_episode = f"{episode_id}-scan-{status}"
            scan_key = f"ta-{scan_episode}-setup"
            _setup_active_inverse_batch(
                run, i, sampler, fiber_id=fiber_id, episode_id=scan_episode,
                target_keys=[scan_key], effect_prefix=f"setup-{scan_episode}", register_fiber=False,
            )
            _transition_episode_unloading(run, s, fiber_id, scan_episode, f"S-scan-transition-{status}")
            scan_before = _project_scope(sampler, fiber_id, scan_episode, [scan_key])
            scan_head = _inverse_head_identity(scan_before, f"scan {status}")
            execution = f"exec-{scan_episode}"
            fixture_record = run.run_atomic_call(f, f"F-scan-fixture-{status}", _fixture_acquire_call(fiber_id, scan_episode, execution, status))
            fixture_json = _require_outcome(run, fixture_record, "fixture_control_success", f"fixture {status} acquisition intent")
            comp_execution = f"exec-{scan_episode}-comp-terminal"
            comp_fixture_record = run.run_atomic_call(
                f,
                f"F-scan-comp-fixture-{status}",
                _fixture_compensation_call(fiber_id, scan_episode, comp_execution, scan_head, "settled"),
            )
            comp_fixture_json = _require_outcome(run, comp_fixture_record, "fixture_control_success", f"fixture terminal compensation scan-control {status}")
            scan_after_fixture = _project_scope(sampler, fiber_id, scan_episode, [scan_key])
            scan_consume_record = run.run_atomic_call(
                s,
                f"S-scan-consume-{status}",
                _consume_call(fiber_id, scan_episode, scan_head, force_local_error=False, prewrite_delay_ms=0, postfailure_delay_ms=0),
            )
            scan_consume_json = _require_outcome(run, scan_consume_record, "DEFER_UNTIL_SEALED", f"{status} acquisition intent seal scan")
            scan_after = _project_scope(sampler, fiber_id, scan_episode, [scan_key])
            seal = _seal_payload_facts(scan_consume_json)
            scan_results[status] = {
                "episode_id": scan_episode,
                "execution_id": execution,
                "fixture_outcome": fixture_record.outcome(),
                "evidence_origin": "fixture_injected",
                "fixture_injected": True,
                "runtime_lifecycle_missing_id": "W4-MISS-08" if status in {"claimed", "dispatched", "unknown"} else None,
                "terminal_compensation_fixture_outcome": comp_fixture_record.outcome(),
                "terminal_compensation_execution_id": comp_execution,
                "consume_outcome": scan_consume_record.outcome(),
                "seal_facts": seal,
                "scan_counts_complete": seal.get("scan_performed") is True and seal.get("scan_short_circuited") is False and _json_int(seal.get("acquire_scan_count")) == 1 and _json_int(seal.get("compensation_scan_count")) == 1,
                "active_status_blocked": seal.get("defer") is True and _json_int(seal.get("active_acquire_count")) == 1 and f"{execution}:1" in (seal.get("blocking_acquire_ids") or []),
                "defer_exact": seal.get("defer") is True and _json_int(seal.get("active_acquire_count")) == 1 and f"{execution}:1" in (seal.get("blocking_acquire_ids") or []),
                "episode_remains_unsealed": not bool((scan_after.get("episode", {}).get("rows") or [{}])[0].get("inverse_intake_sealed")),
                "defer_write_set": _scope_delta_summary(scan_after_fixture, scan_after),
                "fixture_setup_delta": _scope_delta_summary(scan_before, scan_after_fixture),
                "post_commit_observer": _scope_facts(scan_after),
                "fixture_returned_json": normalize_json(fixture_json),
                "terminal_compensation_fixture_returned_json": normalize_json(comp_fixture_json),
            }

        # Terminal fixture states are negative controls required by §8.2: they
        # are scanned and counted but must not block sealing or consumption.
        terminal_results: dict[str, Any] = {}
        for status in terminal:
            terminal_episode = f"{episode_id}-terminal-{status}"
            terminal_key = f"ta-{terminal_episode}-setup"
            _setup_active_inverse_batch(
                run, i, sampler, fiber_id=fiber_id, episode_id=terminal_episode,
                target_keys=[terminal_key], effect_prefix=f"setup-{terminal_episode}", register_fiber=False,
            )
            _transition_episode_unloading(run, s, fiber_id, terminal_episode, f"S-terminal-transition-{status}")
            terminal_before = _project_scope(sampler, fiber_id, terminal_episode, [terminal_key])
            execution = f"exec-{terminal_episode}"
            fixture_record = run.run_atomic_call(f, f"F-terminal-fixture-{status}", _fixture_acquire_call(fiber_id, terminal_episode, execution, status))
            fixture_json = _require_outcome(run, fixture_record, "fixture_control_success", f"fixture terminal {status} acquisition intent")
            terminal_after_fixture = _project_scope(sampler, fiber_id, terminal_episode, [terminal_key])
            terminal_head = _inverse_head_identity(terminal_after_fixture, f"terminal scan {status}")
            terminal_consume_record = run.run_atomic_call(
                s,
                f"S-terminal-consume-{status}",
                _consume_call(fiber_id, terminal_episode, terminal_head, force_local_error=False, prewrite_delay_ms=0, postfailure_delay_ms=0),
            )
            terminal_consume_json = _require_outcome(run, terminal_consume_record, "CONSUMED", f"terminal {status} acquisition intent seal scan")
            terminal_after = _project_scope(sampler, fiber_id, terminal_episode, [terminal_key])
            seal = _seal_payload_facts(terminal_consume_json)
            terminal_results[status] = {
                "episode_id": terminal_episode,
                "execution_id": execution,
                "fixture_outcome": fixture_record.outcome(),
                "evidence_origin": "fixture_injected",
                "fixture_injected": True,
                "consume_outcome": terminal_consume_record.outcome(),
                "seal_facts": seal,
                "scan_counts_complete": seal.get("scan_performed") is True and seal.get("scan_short_circuited") is False and _json_int(seal.get("acquire_scan_count")) == 1 and _json_int(seal.get("compensation_scan_count")) == 0,
                "terminal_status_not_blocking": seal.get("defer") is False and _json_int(seal.get("active_acquire_count")) == 0 and not (seal.get("blocking_acquire_ids") or []),
                "episode_sealed": bool((terminal_after.get("episode", {}).get("rows") or [{}])[0].get("inverse_intake_sealed")),
                "consume_write_set": _scope_delta_summary(terminal_after_fixture, terminal_after),
                "fixture_setup_delta": _scope_delta_summary(terminal_before, terminal_after_fixture),
                "post_commit_observer": _scope_facts(terminal_after),
                "fixture_returned_json": normalize_json(fixture_json),
            }

        # Independent seal-first/post-seal admission episode: first consumption seals
        # with no active intents; then acquisition/ordinary admission rejects, while
        # compensation PLANNED for a pending inverse remains legal.
        post_episode = f"{episode_id}-postseal"
        post_keys = [f"ta-{post_episode}-setup-a", f"ta-{post_episode}-setup-b"]
        _setup_active_inverse_batch(
            run, i, sampler, fiber_id=fiber_id, episode_id=post_episode,
            target_keys=post_keys, effect_prefix=f"setup-{post_episode}", register_fiber=False,
        )
        _transition_episode_unloading(run, s, fiber_id, post_episode, "S-postseal-transition")
        post_before = _project_scope(sampler, fiber_id, post_episode, post_keys)
        post_identities = _inverse_identities_by_seq(post_before)
        if len(post_identities) < 2:
            raise ScheduleFailure("post-seal admission setup requires two inverse rows")
        post_head = post_identities[-1]
        post_pending = post_identities[0]
        post_consume_record = run.run_atomic_call(
            s,
            "S-postseal-consume",
            _consume_call(fiber_id, post_episode, post_head, force_local_error=False, prewrite_delay_ms=0, postfailure_delay_ms=0),
        )
        post_consume_json = _require_outcome(run, post_consume_record, "CONSUMED", "seal-first setup consumption")
        post_sealed = _project_scope(sampler, fiber_id, post_episode, post_keys)
        post_execution = f"exec-{post_episode}-late"
        post_acquire_record = run.run_atomic_call(
            i,
            "I-postseal-acquire",
            _process_intent_call(fiber_id, post_episode, post_execution, input_hash=f"sha256:{post_execution}"),
        )
        post_acquire_json = _require_outcome(run, post_acquire_record, "POST_SEAL_REJECT", "post-seal acquisition admission")
        after_post_acquire = _project_scope(sampler, fiber_id, post_episode, post_keys)
        comp_execution = f"exec-{post_episode}-comp"
        comp_record = run.run_atomic_call(i, "I-postseal-compensation", _compensation_intent_call(fiber_id, post_episode, comp_execution, post_pending))
        comp_json = _require_outcome(run, comp_record, "compensation_planned_success", "post-seal compensation PLANNED")
        post_after = _project_scope(sampler, fiber_id, post_episode, post_keys)
        post_acquire_delta = _scope_delta_summary(post_sealed, after_post_acquire)
        comp_delta = _scope_delta_summary(after_post_acquire, post_after)

        planned_scan_full_delta = _business_delta(after_planned_transition, planned_after)
        planned_scan_delta = _scope_delta_summary(after_planned_transition, planned_after)
        post_transition_acquire_delta = _scope_delta_summary(after_planned_transition, after_post_transition)
        post_scan_acquire_delta = _scope_delta_summary(planned_after, after_post_scan)
        defer_receipt_rows = _delta_added_rows(planned_scan_full_delta, "receipt_journal")
        defer_progress_rows = _delta_added_rows(planned_scan_full_delta, "lifecycle_progress")
        evaluation = {
            "sql_semantic_blockers": [],
            "sql_semantic_context": [SQL_ADMISSION_STATE_BLOCKER, SQL_INTENT_STATUS_BLOCKER],
            "literal_overlap_evidence_complete": False,
            "runtime_planned_release_order": {
                "ordering_model": "runtime Active/unsealed PLANNED holder (episode FOR SHARE held in an open transaction) -> separate w4ep_transition_unloading drain waiter -> committed Active-to-Unloading transition -> seal scan; no direct holder/seal overlap is fabricated",
                "evidence_origin": "runtime",
                "holder_started_active_unsealed": ((_scope_facts(planned_before).get("episode") or {}).get("lifecycle_state") == "Active" and (_scope_facts(planned_before).get("episode") or {}).get("inverse_intake_sealed") is False),
                "prewrite_delay_ms": 0,
                "hold_open_delay_ms": race_delay,
                "hold_open_delay_point": "post-entrypoint open-transaction hold; frozen w4ep_process_intent_planned has no prewrite-delay argument",
                "hold_open_step": _waiter_summary(planned_hold_record, None),
                "sleep_barrier": planned_sleep_barrier,
                "intent_outcome": planned_record.outcome(),
                "intent_release": release,
                "release_before_scan": bool(planned_release.finished_monotonic_ns and planned_consume_record.submitted_monotonic_ns and planned_release.finished_monotonic_ns < planned_consume_record.submitted_monotonic_ns),
                "drain_chain": {
                    "chain": "successful_planned_intent_holder -> w4ep_transition_unloading drain -> seal scan",
                    "transition_dispatched_monotonic_ns": planned_transition_dispatched_ns,
                    "transition_outcome": planned_transition_record.outcome(),
                    "wait_edge": _evaluation_flags(planned_transition_window, planned_transition_analysis),
                    "edge_on_exact_episode_row": _edge_exact_row(planned_transition_window, planned_transition_analysis, ((planned_bracket_during.get("rows") or {}).get(_target_label(planned_episode_target)) or {}).get("ctid")),
                    "release_causality": _causality((planned_transition_window.get("first_edge") or {}).get(str(_pid(s)), {}).get("monotonic_ns"), planned_release.submitted_monotonic_ns, planned_release.finished_monotonic_ns or 0, planned_transition_record.finished_monotonic_ns),
                    "no_committed_delta_while_waiting": projection_digests(_business_projection(planned_before)) == projection_digests(_business_projection(planned_during)),
                    "edge_gone_after_release": _edge_gone(sampler, _pid(s)),
                    "transition_finished_before_seal_scan": bool(planned_transition_record.finished_monotonic_ns and planned_consume_record.submitted_monotonic_ns and planned_transition_record.finished_monotonic_ns < planned_consume_record.submitted_monotonic_ns),
                    "transition_committed_before_seal_scan": bool(planned_transition_commit_record.finished_monotonic_ns and planned_consume_record.submitted_monotonic_ns and planned_transition_commit_record.finished_monotonic_ns < planned_consume_record.submitted_monotonic_ns),
                    "exact_episode_rows": {"before": _target_row_evidence(planned_bracket_before, planned_episode_target), "during_wait": _target_row_evidence(planned_bracket_during, planned_episode_target)},
                    "independent_fixture_binding": {
                        "probe_outcome": planned_fixture_record.outcome(),
                        "probe_lock_acquired": planned_fixture_record.outcome() == "fixture_probe_lock_acquired",
                        "probe_ctid": (((planned_fixture_json or {}).get("diagnostic") or {}).get("ctid")),
                        "probe_edge_observed": bool(planned_fixture_window.get("all_required_edges_seen")),
                        "probe_lock_mode": "update",
                        "probe_row_kind": "episode",
                    },
                },
                "consume_outcome": planned_consume_record.outcome(),
                "commit_runtime_planned_visible_after_transition": (release != "commit") or any(row.get("execution_id") == planned_execution and row.get("settlement_status") == "planned" for row in after_planned_transition.get("acquire_intent", {}).get("rows") or []),
                "rollback_runtime_planned_invisible_after_transition": (release != "rollback") or not any(row.get("execution_id") == planned_execution for row in after_planned_transition.get("acquire_intent", {}).get("rows") or []),
                "commit_defer_exact": (release != "commit") or (planned_consume_record.outcome() == "DEFER_UNTIL_SEALED" and planned_seal.get("defer") is True and _json_int(planned_seal.get("active_acquire_count")) == 1),
                "commit_defer_receipt_no_advance_exact": (release != "commit") or (len(defer_receipt_rows) == 1 and len(defer_progress_rows) == 1 and defer_progress_rows[0].get("result") == "no-advance" and not _delta_added_rows(planned_scan_full_delta, "inverse_ledger")),
                "rollback_not_blocked": (release != "rollback") or (planned_consume_record.outcome() == "CONSUMED" and planned_seal.get("sealed_in_this_tx") is True),
                "rollback_selected_baseline_inverse": (release != "rollback") or str((planned_consume_json or {}).get("inverse_seq")) in {row["seq"] for row in planned_identities},
                "posttransition_acquisition_outcome": post_transition_acquire_record.outcome(),
                "posttransition_acquisition_zero_delta": not any(item["added_count"] or item["removed_count"] for item in post_transition_acquire_delta.values()),
                "postscan_acquisition_outcome": post_scan_acquire_record.outcome(),
                "postscan_acquisition_zero_delta": not any(item["added_count"] or item["removed_count"] for item in post_scan_acquire_delta.values()),
                "seal_facts": planned_seal,
                "scan_counts_complete": planned_seal.get("scan_performed") is True and planned_seal.get("scan_short_circuited") is False,
            },
            "reverse_order_real_edge": {
                "sleep_barrier": sleep_barrier,
                "seal_holder_outcome": reverse_consume_record.outcome(),
                "intent_waiter_outcome": reverse_intent_record.outcome(),
                "seal_release": release,
                "wait_edge": _evaluation_flags(reverse_window, reverse_analysis),
                "independent_fixture_binding": {
                    "probe_outcome": reverse_fixture_record.outcome(),
                    "probe_lock_acquired": reverse_fixture_record.outcome() == "fixture_probe_lock_acquired",
                    "probe_ctid": (((reverse_fixture_json or {}).get("diagnostic") or {}).get("ctid")),
                    "probe_edge_observed": bool(reverse_fixture_window.get("all_required_edges_seen")),
                    "probe_lock_mode": "share",
                    "probe_row_kind": "episode",
                },
                "edge_on_exact_episode_row": _edge_exact_row(reverse_window, reverse_analysis, reverse_ctid),
                "release_causality": _causality((reverse_window.get("first_edge") or {}).get(str(_pid(i)), {}).get("monotonic_ns"), reverse_seal_release.submitted_monotonic_ns, reverse_seal_release.finished_monotonic_ns or 0, reverse_intent_record.finished_monotonic_ns),
                "edge_gone_after_release": _edge_gone(sampler, _pid(i)),
                "no_committed_delta_while_waiting": projection_digests(_business_projection(reverse_before)) == projection_digests(_business_projection(reverse_during)),
                "post_release_acquisition_rejected": reverse_intent_record.outcome() == "POST_SEAL_REJECT",
                "post_release_locked_lifecycle_state": (((reverse_intent_json or {}).get("diagnostic") or {}).get("lifecycle_state")),
                "post_release_locked_inverse_intake_sealed": (((reverse_intent_json or {}).get("diagnostic") or {}).get("inverse_intake_sealed")),
                "commit_seal_facts_persisted": (release != "commit") or bool(((_scope_facts(reverse_after).get("episode") or {}).get("inverse_intake_sealed"))),
                "rollback_seal_facts_absent": (release != "rollback") or not bool(((_scope_facts(reverse_after).get("episode") or {}).get("inverse_intake_sealed"))),
            },
            "active_status_scan_matrix": {
                status: {
                    "defer_exact": item["consume_outcome"] == "DEFER_UNTIL_SEALED" and item["active_status_blocked"],
                    "scan_counts_complete": item["scan_counts_complete"],
                    "episode_remains_unsealed": item["episode_remains_unsealed"],
                    "evidence_origin": item["evidence_origin"],
                    "fixture_injected": item["fixture_injected"],
                }
                for status, item in scan_results.items()
            },
            "terminal_status_scan_matrix": {
                status: {
                    "consume_exact": item["consume_outcome"] == "CONSUMED",
                    "scan_counts_complete": item["scan_counts_complete"],
                    "terminal_status_not_blocking": item["terminal_status_not_blocking"],
                    "episode_sealed": item["episode_sealed"],
                }
                for status, item in terminal_results.items()
            },
            "seal_first_admission": {
                "consume_outcome": post_consume_record.outcome(),
                "postseal_acquisition_outcome": post_acquire_record.outcome(),
                "postseal_acquisition_zero_delta": not any(item["added_count"] or item["removed_count"] for item in post_acquire_delta.values()),
                "postseal_compensation_outcome": comp_record.outcome(),
                "postseal_compensation_planned_row_present": any(row.get("execution_id") == comp_execution and row.get("compensation_status") == "planned" for row in post_after.get("compensation_intent", {}).get("rows") or []),
                "postseal_compensation_write_shape": {
                    "compensation_intent_added": comp_delta.get("compensation_intent", {}).get("added_count") == 1,
                    "no_inverse_delta": comp_delta.get("inverse_ledger", {}).get("added_count") == 0 and comp_delta.get("inverse_ledger", {}).get("removed_count") == 0,
                    "no_receipt_or_progress": comp_delta.get("receipt_journal", {}).get("added_count") == 0 and comp_delta.get("lifecycle_progress", {}).get("added_count") == 0,
                },
                "seal_facts": _seal_payload_facts(comp_json),
            },
        }
        return run.envelope(
            {
                "attempt_kind": "valid",
                "release": release,
                "fiber_id": fiber_id,
                "episode_id": episode_id,
                "intent_statuses": list(statuses),
                "terminal_statuses": list(terminal),
                "runtime_planned_branch": {
                    "evidence_origin": "runtime",
                    "intent": _waiter_summary(planned_record, planned_json),
                    "hold_open_delay": _waiter_summary(planned_hold_record, None),
                    "transition": _waiter_summary(planned_transition_record, planned_transition_json, _binding_for(planned_transition_window, _pid(s), planned_transition_record.sql)),
                    "consume": _waiter_summary(planned_consume_record, planned_consume_json),
                    "posttransition_acquisition": _waiter_summary(post_transition_acquire_record, post_transition_acquire_json),
                    "postscan_acquisition": _waiter_summary(post_scan_acquire_record, post_scan_acquire_json),
                    "independent_fixture_probe": {
                        "summary": _waiter_summary(planned_fixture_record, planned_fixture_json),
                        "window": {key: value for key, value in planned_fixture_window.items() if key != "samples"},
                        "pg_locks_samples": planned_fixture_window.get("samples", []),
                    },
                    "inverse_identities": planned_identities,
                    "projections": {"before": planned_before, "during_transition_wait": planned_during, "after_intent_release": after_intent_release, "after_transition": after_planned_transition, "after_posttransition_probe": after_post_transition, "after_consume": planned_after, "after_postscan_probe": after_post_scan},
                    "transition_wait_edges": planned_transition_analysis,
                    "transition_window": {key: value for key, value in planned_transition_window.items() if key != "samples"},
                    "transition_pg_locks_samples": planned_transition_window.get("samples", []),
                    "transition_brackets": {"before": planned_bracket_before, "during_wait": planned_bracket_during},
                    "committed_deltas": {"intent_release_vs_before": _scope_delta_summary(planned_before, after_intent_release), "transition_vs_release": _scope_delta_summary(after_intent_release, after_planned_transition), "posttransition_probe_vs_transition": post_transition_acquire_delta, "consume_vs_transition": planned_scan_delta, "postscan_probe_vs_consume": post_scan_acquire_delta},
                },
                "reverse_order_probe": {
                    "seal_holder": _waiter_summary(reverse_consume_record, reverse_consume_json, _binding_for(reverse_window, _pid(s), reverse_consume_record.sql)),
                    "intent_waiter": _waiter_summary(reverse_intent_record, reverse_intent_json, _binding_for(reverse_window, _pid(i), reverse_intent_record.sql)),
                    "inverse_identities": reverse_identities,
                    "wait_edges": reverse_analysis,
                    "independent_fixture_probe": {
                        "summary": _waiter_summary(reverse_fixture_record, reverse_fixture_json),
                        "window": {key: value for key, value in reverse_fixture_window.items() if key != "samples"},
                        "pg_locks_samples": reverse_fixture_window.get("samples", []),
                    },
                    "window": {key: value for key, value in reverse_window.items() if key != "samples"},
                    "pg_locks_samples": reverse_window.get("samples", []),
                    "brackets": {"before": reverse_bracket_before, "during_wait": reverse_bracket_during},
                    "projections": {"before": reverse_before, "during_wait": reverse_during, "after": reverse_after},
                    "committed_deltas": {"release_vs_during": _scope_delta_summary(reverse_during, reverse_after), "before_vs_after": _scope_delta_summary(reverse_before, reverse_after)},
                },
                "scan_matrix": scan_results,
                "terminal_scan_matrix": terminal_results,
                "seal_first_postseal_episode": {
                    "episode_id": post_episode,
                    "consume": _waiter_summary(post_consume_record, post_consume_json),
                    "postseal_acquisition": _waiter_summary(post_acquire_record, post_acquire_json),
                    "postseal_compensation": _waiter_summary(comp_record, comp_json),
                    "projections": {"before": post_before, "after_seal": post_sealed, "after_acquisition_reject": after_post_acquire, "after_compensation": post_after},
                    "committed_deltas": {"postseal_acquisition": post_acquire_delta, "postseal_compensation": comp_delta},
                    "post_commit_observer": _scope_facts(post_after),
                },
                "post_commit_observer": {
                    "runtime_planned_episode": _scope_facts(planned_after),
                    "reverse_episode": _scope_facts(reverse_after),
                    "scan_matrix": {status: item["post_commit_observer"] for status, item in scan_results.items()},
                    "terminal_scan_matrix": {status: item["post_commit_observer"] for status, item in terminal_results.items()},
                    "seal_first_episode": _scope_facts(post_after),
                },
                "write_set_facts": {
                    "runtime_planned_release_delta": _scope_delta_summary(planned_before, after_intent_release),
                    "runtime_planned_scan_delta": planned_scan_delta,
                    "posttransition_acquisition_delta": post_transition_acquire_delta,
                    "postscan_acquisition_delta": post_scan_acquire_delta,
                    "reverse_release_delta": _scope_delta_summary(reverse_during, reverse_after),
                    "postseal_acquisition_delta": post_acquire_delta,
                    "postseal_compensation_delta": comp_delta,
                },
                "evaluation": evaluation,
                "failure": None,
                "missing": None,
            }
        )
    except InvalidTiming as exc:
        return run.envelope({"attempt_kind": "invalid_timing", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "invalid_timing", "reason": str(exc)}, "evaluation": None, "missing": None})
    except (ScheduleFailure, HarnessTimeout, HarnessError) as exc:
        return run.envelope({"attempt_kind": "valid", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "deterministic" if isinstance(exc, ScheduleFailure) else "infrastructure", "reason": str(exc), "details": getattr(exc, "details", {})}, "evaluation": None, "missing": None})
    except Exception as exc:  # noqa: BLE001
        return run.envelope({"attempt_kind": "infrastructure_error", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "infrastructure", "reason": f"{type(exc).__name__}: {exc}"}, "evaluation": None, "missing": None})



# ---------------------------------------------------------------------------
def run_valid_concurrent_roots(
    harness: W4ConcurrencyHarness,
    *,
    fiber_id: str,
    episode_id: str,
    release: str,
    prewrite_delay_ms: int | None = None,
) -> dict[str, Any]:
    """Concurrent legal InvokeRoot + ProcessIntentPlanned roots on one episode.

    The two roots run on different backends.  Append enters first and reaches its
    frozen post-lock prewrite sleep; the acquisition root then enters the same
    Active/unsealed episode.  Episode FOR SHARE locks are compatible and the
    backend-scoped advisory markers differ by ``pg_backend_pid()``, so neither
    root may be rejected as ``INVALID_ROOT``.  Both roots are then released with
    the schedule's COMMIT or ROLLBACK mode and the committed business delta is
    compared independently.
    """
    release = validate_release(release)
    run = ScheduleRun("valid-concurrent-roots", harness)
    delay = harness.timing.holder_prewrite_delay_ms if prewrite_delay_ms is None else int(prewrite_delay_ms)
    race_delay = max(delay, 600)
    try:
        a = harness.make_actor("A-append", role=ROLE_OWNER)
        i = harness.make_actor("I-intent", role=ROLE_OWNER)
        sampler = run.sampler()
        _setup_episode(run, a, fiber_id, episode_id)
        target_key = f"ta-valid-root-{episode_id}"
        effect_id = f"valid-append-{episode_id}"
        execution_id = f"exec-valid-root-{episode_id}"
        target_keys = [target_key]
        episode_target = TargetSpec("episode", fiber_id=fiber_id, episode_id=episode_id)
        targets = _window_targets(episode_target)
        before = _project_scope(sampler, fiber_id, episode_id, target_keys)
        bracket_before = sampler.bracket(targets)
        exact_before = _target_row_evidence(bracket_before, episode_target)

        append_call = _append_call(fiber_id, episode_id, effect_id, target_key, delay_ms=race_delay)
        intent_call = _process_intent_call(fiber_id, episode_id, execution_id, input_hash=f"sha256:{execution_id}")
        run.begin(a, "A-append-begin")
        a.call("A-append-root", append_call)
        append_sleep_barrier = sampler.wait_for_wait_event(
            _pid(a), wait_event_type="Timeout", wait_event="PgSleep", deadline=run.deadline(harness.timing.result_timeout_s)
        )
        if append_sleep_barrier.get("status") != "observed":
            raise InvalidTiming("append root did not reach its post-lock prewrite sleep barrier")
        run.begin(i, "I-intent-begin")
        i.call("I-intent-root", intent_call)
        intent_record, intent_json = run.finish(i, "I-intent-root")
        intent_payload = _require_outcome(run, intent_record, "acquisition_planned_success", "concurrent acquisition root")
        append_record, append_json = run.finish(a, "A-append-root")
        append_payload = _require_outcome(run, append_record, "forward_success", "concurrent append root")
        if append_record.transaction_status_after != "PQTRANS_INTRANS" or intent_record.transaction_status_after != "PQTRANS_INTRANS":
            raise ScheduleFailure(
                "valid concurrent roots did not both remain open after successful entrypoint return",
                append_status=append_record.transaction_status_after,
                intent_status=intent_record.transaction_status_after,
            )

        coexist_snapshot = sampler.snapshot(pids=[_pid(a), _pid(i)], targets=targets)
        bracket_coexist = sampler.bracket(targets)
        exact_coexist = _target_row_evidence(bracket_coexist, episode_target)
        relation_oid = exact_coexist.get("relation_oid")
        append_marker_rows = _backend_root_marker_rows(coexist_snapshot, _pid(a))
        intent_marker_rows = _backend_root_marker_rows(coexist_snapshot, _pid(i))
        append_share_rows = _backend_relation_lock_rows(coexist_snapshot, _pid(a), relation_oid, "RowShareLock")
        intent_share_rows = _backend_relation_lock_rows(coexist_snapshot, _pid(i), relation_oid, "RowShareLock")
        exact_ctids_match = bool(exact_before.get("ctid")) and exact_before.get("ctid") == exact_coexist.get("ctid")

        append_release = run.release(a, "A-append-release", release)
        intent_release = run.release(i, "I-intent-release", release)
        after = _project_scope(sampler, fiber_id, episode_id, target_keys)
        bracket_after = sampler.bracket(targets)
        exact_after = _target_row_evidence(bracket_after, episode_target)

        full_delta = _business_delta(before, after)
        delta_summary = _scope_delta_summary(before, after)
        inverse_rows = [row for row in after.get("inverse_ledger", {}).get("rows") or [] if row.get("effect_id") == effect_id]
        effect_rows = [row for row in after.get("effect_journal", {}).get("rows") or [] if row.get("effect_id") == effect_id]
        target_rows = [row for row in after.get("effect_target", {}).get("rows") or [] if row.get("target_key") == target_key and row.get("owner_effect_id") == effect_id]
        acquire_rows = [row for row in after.get("acquire_intent", {}).get("rows") or [] if row.get("execution_id") == execution_id and str(row.get("attempt")) == "1"]

        def added_count(table: str) -> int:
            return len((full_delta.get(table) or {}).get("added") or [])

        def removed_count(table: str) -> int:
            return len((full_delta.get(table) or {}).get("removed") or [])

        tables = sorted(set(full_delta))
        no_removals = all(removed_count(table) == 0 for table in tables)
        commit_business_exact = bool(
            len(inverse_rows) == 1
            and len(effect_rows) == 1
            and len(target_rows) == 1
            and len(acquire_rows) == 1
            and acquire_rows[0].get("settlement_status") == "planned"
            and added_count("effect_journal") == 1
            and added_count("inverse_ledger") == 1
            and added_count("effect_target") == 1
            and added_count("receipt_journal") == 1
            and added_count("acquire_intent") == 1
            and added_count("compensation_intent") == 0
            and added_count("lifecycle_progress") == 0
            and added_count("episode") == 0
            and no_removals
        )
        rollback_business_exact = _scope_delta_empty(before, after) and not inverse_rows and not effect_rows and not target_rows and not acquire_rows
        business_exact = commit_business_exact if release == "commit" else rollback_business_exact
        releases_exact = bool(
            (append_release.result or {}).get("result_ok")
            and (intent_release.result or {}).get("result_ok")
            and append_release.transaction_status_after == "PQTRANS_IDLE"
            and intent_release.transaction_status_after == "PQTRANS_IDLE"
        )
        invalid_root_outcomes = [outcome for outcome in (append_record.outcome(), intent_record.outcome()) if outcome == "INVALID_ROOT"]
        neither_invalid = not invalid_root_outcomes
        root_execution_overlap = bool(
            append_record.dispatched_monotonic_ns
            and intent_record.dispatched_monotonic_ns
            and append_record.finished_monotonic_ns
            and intent_record.finished_monotonic_ns
            and max(append_record.dispatched_monotonic_ns, intent_record.dispatched_monotonic_ns) < min(append_record.finished_monotonic_ns, intent_record.finished_monotonic_ns)
        )
        coexisted = bool(
            _pid(a) != _pid(i)
            and append_record.transaction_status_after == "PQTRANS_INTRANS"
            and intent_record.transaction_status_after == "PQTRANS_INTRANS"
            and append_marker_rows
            and intent_marker_rows
            and append_share_rows
            and intent_share_rows
            and exact_ctids_match
        )
        evaluation = {
            "valid_concurrent_roots": {
                "neither_invalid_root": neither_invalid,
                "concurrent_roots_coexisted": coexisted,
                "business_write_results_exact": business_exact,
                "release_results_exact": releases_exact,
            },
            "valid_concurrent_roots_rejected": invalid_root_outcomes,
            "append_outcome": append_record.outcome(),
            "intent_outcome": intent_record.outcome(),
            "release": release,
            "sleep_barrier": append_sleep_barrier,
            "root_execution_overlap": root_execution_overlap,
            "coexistence": {
                "distinct_backends": _pid(a) != _pid(i),
                "append_backend_pid": _pid(a),
                "intent_backend_pid": _pid(i),
                "append_marker_rows": append_marker_rows,
                "intent_marker_rows": intent_marker_rows,
                "append_episode_rowshare_relation_locks": append_share_rows,
                "intent_episode_rowshare_relation_locks": intent_share_rows,
                "exact_episode_ctids_match": exact_ctids_match,
                "both_open_in_transaction_after_return": append_record.transaction_status_after == "PQTRANS_INTRANS" and intent_record.transaction_status_after == "PQTRANS_INTRANS",
            },
            "business_writes": {
                "commit_exact": commit_business_exact,
                "rollback_exact": rollback_business_exact,
                "inverse_row_count_for_append_effect": len(inverse_rows),
                "effect_journal_row_count_for_append_effect": len(effect_rows),
                "owned_target_row_count": len(target_rows),
                "planned_acquire_row_count": len(acquire_rows),
                "delta_summary": delta_summary,
            },
        }
        return run.envelope(
            {
                "attempt_kind": "valid",
                "release": release,
                "fiber_id": fiber_id,
                "episode_id": episode_id,
                "append_root": _waiter_summary(append_record, append_payload),
                "intent_root": _waiter_summary(intent_record, intent_payload),
                "release_records": {
                    "append": {"result_ok": bool((append_release.result or {}).get("result_ok")), "transaction_status_after": append_release.transaction_status_after, "finished_monotonic_ns": append_release.finished_monotonic_ns},
                    "intent": {"result_ok": bool((intent_release.result or {}).get("result_ok")), "transaction_status_after": intent_release.transaction_status_after, "finished_monotonic_ns": intent_release.finished_monotonic_ns},
                },
                "overlap_snapshot": coexist_snapshot,
                "exact_episode_rows": {"before": exact_before, "coexist": exact_coexist, "after_release": exact_after},
                "brackets": {"before": bracket_before, "coexist": bracket_coexist, "after_release": bracket_after},
                "projections": {"before": before, "after_release": after},
                "committed_deltas": {"before_vs_after_release": full_delta},
                "post_commit_observer": _scope_facts(after),
                "write_set_facts": {"combined_release_delta": delta_summary, "sequence_state_after": after.get("inverse_seq")},
                "evaluation": evaluation,
                "failure": None,
                "missing": None,
            }
        )
    except InvalidTiming as exc:
        return run.envelope({"attempt_kind": "invalid_timing", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "invalid_timing", "reason": str(exc)}, "evaluation": None, "missing": None})
    except (ScheduleFailure, HarnessTimeout, HarnessError) as exc:
        return run.envelope({"attempt_kind": "valid", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "deterministic" if isinstance(exc, ScheduleFailure) else "infrastructure", "reason": str(exc), "details": getattr(exc, "details", {})}, "evaluation": None, "missing": None})
    except Exception as exc:  # noqa: BLE001
        return run.envelope({"attempt_kind": "infrastructure_error", "release": release, "fiber_id": fiber_id, "episode_id": episode_id, "failure": {"kind": "infrastructure", "reason": f"{type(exc).__name__}: {exc}"}, "evaluation": None, "missing": None})



# ---------------------------------------------------------------------------
# Registry entry points
# ---------------------------------------------------------------------------

_RUNNERS: dict[str, Callable[..., dict[str, Any]]] = {
    "authority-reread": run_authority_reread,
    "invalid-root": run_invalid_root,
    "unloading-transition-matrix": run_unloading_transition_matrix,
    "inverse-consumers": run_inverse_consumers,
    "inverse-error-lock-retention": run_inverse_error_lock_retention,
    "consumer-episode-share": run_consumer_episode_share,
    "canonical-key-order": run_canonical_key_order,
    "lower-tier-lock-probes": run_lower_tier_lock_probes,
    "append-vs-seal": run_append_vs_seal,
    "intent-vs-seal": run_intent_vs_seal,
    "valid-concurrent-roots": run_valid_concurrent_roots,
}


def run_schedule(name: str, harness: W4ConcurrencyHarness | None = None, **kwargs: Any) -> dict[str, Any]:
    """Dispatch one schedule iteration.  Unimplemented schedules return an
    honest structured ``missing`` document without touching the database."""
    spec = SCHEDULES.get(name)
    if spec is None:
        raise ValueError(f"unknown schedule {name!r}; known: {sorted(SCHEDULES)}")
    if spec.status != "implemented":
        return {
            "schema_version": SCHEDULE_RESULT_SCHEMA_VERSION,
            "api_version": API_VERSION,
            "authorization_boundary": AUTHORIZATION_BOUNDARY,
            "schedule": name,
            "case_id": spec.case_id,
            "attempt_kind": "valid",
            "status": "missing",
            "evaluation": None,
            "failure": None,
            "missing": structured_missing(spec.missing_reason or f"schedule {name} is {spec.status}", plan_ref=spec.plan_ref),
        }
    if harness is None:
        raise ValueError(f"schedule {name} requires a W4ConcurrencyHarness")
    release = kwargs.get("release")
    if release is not None and release not in spec.releases:
        raise ValueError(f"schedule {name} does not support release {release!r}; supported: {spec.releases}")
    result = _RUNNERS[name](harness, **kwargs)
    result.setdefault("status", "observed" if result.get("failure") is None else "failed")
    return result


def run_series(
    name: str,
    *,
    libpq: Any,
    endpoint: HarnessEndpoint,
    release: str | None = None,
    valid_iterations: int | None = None,
    max_invalid_timing: int = 5,
    start_iteration: int = 0,
    case_id: str | None = None,
    harness_kwargs: Mapping[str, Any] | None = None,
    prepare: Callable[[W4ConcurrencyHarness, int], None] | None = None,
    **schedule_kwargs: Any,
) -> dict[str, Any]:
    """Run ``valid_iterations`` valid iterations of a schedule (plan §7.3: at
    least N=10 unless stated, at most 5 ``invalid_timing`` per schedule, and no
    retry of deterministic failures).  Each iteration uses a fresh harness and
    closes every connection before the next one."""
    spec = SCHEDULES[name]
    chosen_release = release if release is not None else spec.releases[0]
    if chosen_release not in spec.releases:
        raise ValueError(f"schedule {name} does not support release {chosen_release!r}; supported: {spec.releases}")
    target_count = valid_iterations if valid_iterations is not None else spec.default_valid_iterations
    valid: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    stopped_on: dict[str, Any] | None = None
    iteration = start_iteration
    while len(valid) < target_count and len(invalid) < max_invalid_timing and stopped_on is None:
        harness = W4ConcurrencyHarness(
            libpq,
            endpoint,
            case_id=case_id or spec.case_id,
            iteration=iteration,
            schedule=name,
            **dict(harness_kwargs or {}),
        )
        if prepare is not None:
            prepare(harness, iteration)
        per_iteration_kwargs = dict(schedule_kwargs)
        per_iteration_kwargs.setdefault("fiber_id", f"f-{name}-i{iteration}")
        if name in {"consumer-episode-share", "canonical-key-order", "inverse-consumers", "inverse-error-lock-retention", "append-vs-seal", "intent-vs-seal", "valid-concurrent-roots"}:
            per_iteration_kwargs.setdefault("episode_id", f"e-{name}-i{iteration}")
        result = run_schedule(name, harness, release=chosen_release, **per_iteration_kwargs)
        kind = result.get("attempt_kind")
        failure = result.get("failure") or {}
        if kind == "valid" and failure:
            errors.append(result)
            stopped_on = {"iteration": iteration, "kind": failure.get("kind"), "reason": failure.get("reason"), "retry": "none (deterministic failures are not retried)"}
        elif kind == "valid":
            valid.append(result)
        elif kind == "invalid_timing":
            invalid.append(result)
        else:
            errors.append(result)
            stopped_on = {"iteration": iteration, "kind": kind, "reason": (failure or {}).get("reason"), "retry": "none"}
        iteration += 1
    return {
        "schema_version": SERIES_SCHEMA_VERSION,
        "api_version": API_VERSION,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "schedule": name,
        "release": chosen_release,
        "case_id": case_id or spec.case_id,
        "complete": len(valid) >= target_count,
        "valid_count": len(valid),
        "invalid_timing_count": len(invalid),
        "infrastructure_error_count": len(errors),
        "stopped_on": stopped_on,
        "results": valid,
        "invalid_timing_results": invalid,
        "infrastructure_errors": errors,
    }


# ---------------------------------------------------------------------------
# Machine-readable API description / generic machinery self-check
# ---------------------------------------------------------------------------


def api_description() -> dict[str, Any]:
    return {
        "api_version": API_VERSION,
        "schema_versions": {"observation": CONCURRENCY_SCHEMA_VERSION, "schedule_result": SCHEDULE_RESULT_SCHEMA_VERSION},
        "entrypoint_args": ENTRYPOINT_ARGS,
        "schedules": {name: {**spec.__dict__, "releases": list(spec.releases), "lock_tiers": list(spec.lock_tiers)} for name, spec in SCHEDULES.items()},
        "runners": sorted(_RUNNERS),
        "attribution_values": ["visible_tuple_lock", "controlled_single_row_xact_wait", "missing"],
        "attempt_kinds": sorted(ATTEMPT_KINDS) + ["infrastructure_error"],
        "outcome_policy": {"success": sorted(SUCCESS_OUTCOMES), "invalid_root": sorted(INVALID_ROOT_OUTCOMES), "zero_delta": sorted(ZERO_DELTA_OUTCOMES)},
        "root_marker_lock_call": ROOT_MARKER_LOCK_CALL,
        "required_lock_tiers": [{"entrypoint": e, "lock_tier": t} for e, t in MANIFEST_LOCK_TIERS],
    }


def self_check(*, libpq: Any, socket_dir: Path, port: int, dbname: str = "postgres") -> dict[str, Any]:
    """Generic machinery check on a harness-private unlogged table (no W4
    names): holder ``FOR UPDATE`` in an open transaction, waiter dispatched,
    edge sampled, waiter tuple coordinates compared with the row's ``ctid``,
    causal COMMIT and ROLLBACK releases.  Validates the sampler assumptions
    (``pg_locks.page/tuple`` == ``ctid`` parts, granted tuple lock + ungranted
    transactionid wait, ``pg_blocking_pids`` edge) on this server."""
    endpoint = HarnessEndpoint(socket_dir=socket_dir, port=port, dbname=dbname)
    report: dict[str, Any] = {"api_version": API_VERSION, "relation": "w4_laneb_selfcheck.t", "releases": {}}
    for release in ("commit", "rollback"):
        harness = W4ConcurrencyHarness(libpq, endpoint, case_id="W4-SELFCHECK", iteration=0, schedule="selfcheck")
        checks: dict[str, Any] = {}
        try:
            bootstrap = harness.bootstrap_observer()
            bootstrap.execute("CREATE SCHEMA IF NOT EXISTS w4_laneb_selfcheck")
            bootstrap.execute("CREATE UNLOGGED TABLE IF NOT EXISTS w4_laneb_selfcheck.t (id int PRIMARY KEY, v text NOT NULL)")
            bootstrap.execute("TRUNCATE w4_laneb_selfcheck.t")
            bootstrap.execute("INSERT INTO w4_laneb_selfcheck.t VALUES (1, 'before')")
            a = harness.make_actor("A", role=harness.observer_user)
            b = harness.make_actor("B", role=harness.observer_user)
            sampler = WaitEdgeSampler(bootstrap)
            run = ScheduleRun("self-check", harness)
            run.begin(a, "A-begin")
            lock_sql = "SELECT v FROM w4_laneb_selfcheck.t WHERE id = 1 FOR UPDATE"
            run.run_step(a, "A-lock", lock_sql)
            ctid = bootstrap.scalar("SELECT ctid::text FROM w4_laneb_selfcheck.t WHERE id = 1")
            run.begin(b, "B-begin")
            run.dispatch_waiter(b, "B-lock", lock_sql)
            window = sampler.sample_until_edges(
                waiter_pids=[_pid(b)],
                holder_pids=[_pid(a)],
                deadline=run.deadline(harness.timing.edge_timeout_s),
                accepted_blockers={_pid(b): {_pid(a)}},
            )
            edge_sample = next((s for s in window["samples"] if s["edges"][str(_pid(b))]["holder_edge_observed"]), None)
            backend = (edge_sample or {}).get("waiters", {}).get(str(_pid(b)), {})
            locks = (backend.get("locks") or {}).get("rows") or []
            tuple_rows = [row for row in locks if row.get("locktype") == "tuple"]
            xact_rows = [row for row in locks if row.get("locktype") == "transactionid" and row.get("granted") is False]
            activity = (backend.get("activity") or {}).get("row") or {}
            coords = [f"({row.get('page')},{row.get('tuple')})" for row in tuple_rows]
            checks.update(
                {
                    "edge_observed": bool(edge_sample),
                    "blocking_pids": backend.get("blocking_pids"),
                    "wait_event_type": activity.get("wait_event_type"),
                    "wait_event": activity.get("wait_event"),
                    "tuple_lock_rows": tuple_rows,
                    "tuple_coordinates_match_ctid": bool(coords) and all(coord == ctid for coord in coords),
                    "row_ctid": ctid,
                    "ungranted_transactionid_wait": bool(xact_rows),
                    "query_binding": WaitEdgeSampler.bind_query(backend, lock_sql),
                    "during_value": bootstrap.scalar("SELECT v FROM w4_laneb_selfcheck.t WHERE id = 1"),
                    "sample_count": window.get("sample_count"),
                }
            )
            a_release = run.release(a, "A-release", release)
            b_record, _ = run.finish(b, "B-lock")
            if release == "commit":
                run.run_step(b, "B-update", "UPDATE w4_laneb_selfcheck.t SET v = 'after' WHERE id = 1")
            run.release(b, "B-end", "commit" if release == "commit" else "rollback")
            checks["after_value"] = bootstrap.scalar("SELECT v FROM w4_laneb_selfcheck.t WHERE id = 1")
            checks["edge_gone_after_release"] = _edge_gone(sampler, _pid(b))
            checks["causality"] = _causality((window.get("first_edge") or {}).get(str(_pid(b)), {}).get("monotonic_ns"), a_release.submitted_monotonic_ns, a_release.finished_monotonic_ns or 0, b_record.finished_monotonic_ns)
            checks["ok"] = bool(
                checks["edge_observed"]
                and checks["tuple_coordinates_match_ctid"]
                and checks["ungranted_transactionid_wait"]
                and checks["during_value"] == "before"
                and checks["after_value"] == ("after" if release == "commit" else "before")
                and checks["edge_gone_after_release"]["edge_gone"]
                and checks["causality"]["waiter_finished_after_release_submitted"]
            )
        except Exception as exc:  # noqa: BLE001 - self-check reports instead of raising
            checks["ok"] = False
            checks["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            checks["close"] = harness.close()
        report["releases"][release] = checks
    report["ok"] = all(item.get("ok") for item in report["releases"].values())
    return report


def _main(argv: Sequence[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="v26.w4.harness.concurrency", description="W4 Lane B concurrency driver")
    parser.add_argument("--api", action="store_true", help="print the machine-readable API description")
    parser.add_argument("--self-check", action="store_true", help="run the generic machinery check against a scratch cluster")
    parser.add_argument("--libpq", type=Path, help="copied libpq path (self-check)")
    parser.add_argument("--socket-dir", type=Path, help="scratch cluster socket dir (self-check)")
    parser.add_argument("--port", type=int, help="scratch cluster port (self-check)")
    parser.add_argument("--dbname", default="postgres")
    args = parser.parse_args(argv)
    if args.api:
        print(json.dumps(api_description(), indent=2, sort_keys=True))
        return 0
    if args.self_check:
        if not (args.libpq and args.socket_dir and args.port):
            parser.error("--self-check requires --libpq, --socket-dir and --port")
        from .pq_ctypes import CopiedLibpq

        report = self_check(libpq=CopiedLibpq(args.libpq), socket_dir=args.socket_dir, port=args.port, dbname=args.dbname)
        print(json.dumps(report, indent=2, sort_keys=True, default=str))
        return 0 if all(item.get("ok") for item in report["releases"].values()) else 1
    parser.print_help()
    return 2


if __name__ == "__main__":  # pragma: no cover - CLI entry
    raise SystemExit(_main())
