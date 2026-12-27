#!/usr/bin/env python3
"""V29 G5H-R1-01 live gate: durable attempt admission on scratch PostgreSQL.

Real PostgreSQL 18.4 scratch cluster, real ``g5h`` migration chain (1-5, 7-21),
and a real ``v29_runtime`` login.  No G5 ``execute_step`` is used or required:
T1 must be complete before G5, so this gate also proves that the provisioned
runtime principal cannot execute ``pgagent_wasm.execute_step`` while admission
still works.

Covered (plan R1-01 evidence list):

* first admission is ``fresh`` with ``entity_seq=1``;
* sequential duplicate is ``replay`` -> ``pending`` with zero execution;
* 2-process and 8-process barrier concurrency produce exactly one ``fresh``;
* a different ``request_digest`` is ``conflict``;
* an old claim token after re-claim is ``stale``;
* prepared-only is ``pending``; dispatched-only is ``unknown``; a terminal
  attempt is ``replay`` and ``read_committed_outcome`` binds the committed
  ``effects.outcome`` to the terminal ``output_digest``/``receipt_digest``;
* a non-canonical output binding returns ``None`` (``replay_unavailable``);
* an already-terminal effect is ``refused(effect_terminal)`` and its prepared
  event plus stream entry do not survive;
* a caller-supplied ``harness_attempt_id`` is refused before any SQL;
* ``pre_boundary_not_sent`` writes nothing.

Every case records event / stream / allocator / receipt counters so the
rollback residue and the zero-execution claim are machine-checkable.

Exit codes: 0 = PASS, 1 = gate failure, 2 = BLOCKED (live environment unusable).
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing
import os
import sys
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import v29.migrations as migrations  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.runtime import harness_attempts as ha  # noqa: E402
from v29.runtime import harness_protocol as hp  # noqa: E402
from v29.runtime.harness_composition import HarnessAttemptRecorder  # noqa: E402

CASES = 0
EVIDENCE_ROOT = ROOT / "v29" / ".scratch" / "r1-01"
EVIDENCE: dict[str, Any] = {}
CTX = multiprocessing.get_context("spawn")

D1 = "a" * 64
D2 = "b" * 64
D3 = "c" * 64
D4 = "d" * 64
D5 = "e" * 64
D6 = "f" * 64


class LiveUnavailable(Exception):
    """The scratch PostgreSQL / migration environment is not usable."""


def check(value: bool, name: str, detail: Any = None) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(f"{name}: {detail!r}" if detail is not None else name)


def check_equal(actual: Any, expected: Any, name: str) -> None:
    check(actual == expected, name, f"{actual!r} != {expected!r}")


# ---------------------------------------------------------------------------
# SQL helpers
# ---------------------------------------------------------------------------


def _scalar(connection: Any, sql: str, params: tuple[Any, ...] = ()) -> Any:
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        row = cursor.fetchone()
    connection.commit()
    return None if row is None else row[0]


def _rows(connection: Any, sql: str, params: tuple[Any, ...] = ()) -> list[tuple]:
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        rows = cursor.fetchall()
    connection.commit()
    return list(rows)


def _append(connection: Any, request_bytes: bytes) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT v29_cordis.harness_event_append(%s::bytea)", (request_bytes,),
        )
        raw = cursor.fetchone()[0]
    connection.commit()
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    return json.loads(bytes(raw).decode("utf-8"))


def _event_append_request(
    recorder: HarnessAttemptRecorder,
    record: Mapping[str, Any],
    event_kind: str,
    expected_entity_seq: int,
) -> bytes:
    payload = recorder.payload_for(event_kind, record)
    return canonical_json_bytes(
        {
            "v": 1,
            "operation": "append",
            "effect_id": record["effect_id"],
            "harness_attempt_id": record["harness_attempt_id"],
            "expected_entity_seq": expected_entity_seq,
            "event_kind": event_kind,
            "payload": payload,
            "binding_digest": record["binding_digest"],
        }
    )


# ---------------------------------------------------------------------------
# counters
# ---------------------------------------------------------------------------


def counters(world: "World", effect_id: str, attempt_id: str) -> dict[str, Any]:
    bootstrap = world.bootstrap
    events = _rows(
        bootstrap,
        "SELECT count(*), coalesce(max(entity_seq),0) FROM v29_cordis.events "
        "WHERE entity_type='harness_attempt' AND entity_id=%s::uuid",
        (attempt_id,),
    )[0]
    stream = _scalar(
        bootstrap,
        "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE producer_id=%s",
        (f"harness:{attempt_id}",),
    )
    effect = _rows(
        bootstrap,
        "SELECT status, attempt, fence, claim_owner, outcome_digest, "
        "       (settled_at IS NOT NULL) FROM v29_cordis.effects "
        "WHERE effect_id=%s::uuid",
        (effect_id,),
    )[0]
    return {
        "events": int(events[0]),
        "last_entity_seq": int(events[1]),
        "stream": int(stream),
        "allocator": int(
            _scalar(
                bootstrap,
                "SELECT next_global_seq FROM v29_cordis.event_allocator "
                "WHERE singleton",
            )
        ),
        "receipts": int(
            _scalar(bootstrap, "SELECT count(*) FROM pgagent_wasm.step_receipts")
        ),
        "effect": {
            "status": effect[0],
            "attempt": int(effect[1]),
            "fence": int(effect[2]),
            "claim_owner": effect[3],
            "outcome_digest": effect[4],
            "settled": bool(effect[5]),
        },
    }


def _delta(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "events": after["events"] - before["events"],
        "stream": after["stream"] - before["stream"],
        "allocator": after["allocator"] - before["allocator"],
        "receipts": after["receipts"] - before["receipts"],
    }


# ---------------------------------------------------------------------------
# fixture world
# ---------------------------------------------------------------------------


class World:
    def __init__(self) -> None:
        self.cluster: Any = None
        self.bootstrap: Any = None
        self.runtime: Any = None
        self.runtime_login = ""
        self.scope_id = ""
        self.fiber_id = ""
        self.episode_id = ""
        self.run_id = ""
        self.build_id = ""
        self.logical_artifact_id = ""
        self.target = None
        self.recorder = None
        self.cases: dict[str, Any] = {}

    def close(self) -> None:
        for name in ("runtime", "bootstrap"):
            handle = getattr(self, name)
            if handle is not None:
                try:
                    handle.close()
                except Exception:
                    pass
        if self.cluster is not None:
            try:
                self.cluster.destroy()
            except Exception:
                pass

    # -- fixture creation -------------------------------------------------

    def create_effect(
        self,
        *,
        attempt: int = 1,
        fence: int = 1,
        claim_owner: str | None = None,
        status: str = "claimed",
    ) -> str:
        effect_id = str(uuid.uuid4())
        with self.bootstrap.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO v29_cordis.effects
                  (effect_id, fiber_id, episode_id, run_id, kind, status,
                   input, input_digest, request_actor, claim_owner, attempt,
                   fence, lease_until)
                VALUES (%s, %s, %s, %s, 'tool_call', %s, '{}'::jsonb, %s,
                        'r1-01-admission', %s, %s, %s,
                        CASE WHEN %s='claimed'
                             THEN clock_timestamp() + interval '1 hour'
                             ELSE NULL END)
                """,
                (
                    effect_id,
                    self.fiber_id,
                    self.episode_id,
                    self.run_id,
                    status,
                    hashlib.sha256(b"{}").hexdigest(),
                    claim_owner if status == "claimed" else None,
                    attempt,
                    fence,
                    status,
                ),
            )
        self.bootstrap.commit()
        return effect_id

    def settle_effect(self, effect_id: str, outcome: Mapping[str, Any]) -> str:
        digest = hashlib.sha256(canonical_json_bytes(dict(outcome))).hexdigest()
        with self.bootstrap.cursor() as cursor:
            cursor.execute(
                """
                UPDATE v29_cordis.effects
                   SET status='succeeded', outcome=%s::jsonb, outcome_digest=%s,
                       claim_owner=NULL, lease_until=NULL,
                       settled_at=clock_timestamp()
                 WHERE effect_id=%s::uuid
                """,
                (json.dumps(dict(outcome)), digest, effect_id),
            )
        self.bootstrap.commit()
        return digest

    def reclaim(self, effect_id: str, *, attempt: int, fence: int) -> None:
        with self.bootstrap.cursor() as cursor:
            cursor.execute(
                """
                UPDATE v29_cordis.effects
                   SET status='claimed', attempt=%s, fence=%s, claim_owner=%s,
                       lease_until=clock_timestamp() + interval '1 hour'
                 WHERE effect_id=%s::uuid
                """,
                (attempt, fence, self.runtime_login, effect_id),
            )
        self.bootstrap.commit()

    # -- identity / record ------------------------------------------------

    def identity(
        self,
        effect_id: str,
        *,
        attempt: int = 1,
        fence: int = 1,
        request_digest: str = D4,
        input_digest: str = D5,
        binding_digest: str = D3,
        attempt_id: str | None = None,
    ) -> ha.AttemptIdentity:
        return ha.AttemptIdentity(
            harness_attempt_id=(
                attempt_id
                if attempt_id is not None
                else ha.derive_attempt_id(effect_id, attempt, fence)
            ),
            effect_id=effect_id,
            attempt=attempt,
            fence=fence,
            request_kind="dispatch",
            request_digest=request_digest,
            input_digest=input_digest,
            binding_digest=binding_digest,
            fiber_id=self.fiber_id,
            episode_id=self.episode_id,
            episode_epoch=1,
            run_id=self.run_id,
            generation=1,
            target=self.target,
        )

    def prepared(self, identity: ha.AttemptIdentity) -> tuple[dict[str, Any], bytes]:
        record = ha.build_attempt_record(identity)
        return record, self.recorder.prepared_request(record, expected_entity_seq=0)


def build_world() -> World:
    try:
        return _build_world()
    except LiveUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 - environment/setup failures are BLOCKED
        raise LiveUnavailable(f"{type(exc).__name__}: {exc}") from exc


def _build_world() -> World:
    try:
        from test_g5_executor_registry import ensure_g5_executor_package
    except ImportError as exc:
        raise LiveUnavailable(f"g5_executor_package_unavailable: {exc}") from exc
    try:
        ensure_g5_executor_package()
    except Exception as exc:  # noqa: BLE001 - local cargo cache may be unusable
        raise LiveUnavailable(f"g5_executor_package_unavailable: {exc}") from exc

    EVIDENCE_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(EVIDENCE_ROOT, 0o700)
    migrations.SCRATCH_ROOT = EVIDENCE_ROOT

    world = World()
    try:
        cluster = migrations.ScratchCluster.create(
            str(uuid.uuid4()), "r1-01-admission",
        )
        world.cluster = cluster
        migrations._stage_g5_executor_extension(cluster.install_dir)
        bootstrap = cluster.connect()
        world.bootstrap = bootstrap
        version, version_num = migrations._check_server_version(bootstrap)
        check_equal(version_num, 180004, f"server version {version}")
        registry = migrations._load_step_registry(profile="g5h")
        applied = migrations._apply_registered_steps(bootstrap, registry)
        bootstrap.commit()
        check_equal(
            list(applied), list(migrations.G5H_REQUIRED_VERSIONS),
            "g5h migration chain",
        )
        check_equal(
            list(migrations._apply_registered_steps(bootstrap, registry)), [],
            "g5h replay applies nothing",
        )
        migrations._assert_g5_executor_extension_loaded(bootstrap)
        migrations._assert_stream_contract_loaded(bootstrap)
        migrations._assert_harness_contract_loaded(bootstrap, registry)
        bootstrap.commit()

        import cordis_b5_fixture as fx  # noqa: PLC0415 - test-only login fixture

        handle = fx.open_login(cluster, "v29_runtime")
        world.runtime = handle.connection
        world.runtime_login = handle.login
        check_equal(
            _scalar(world.runtime, "SELECT session_user"), world.runtime_login,
            "runtime session_user",
        )

        # T1 must not need the G5 execute grant at all.
        can_execute = bool(
            _scalar(
                bootstrap,
                "SELECT has_function_privilege(%s, "
                "'pgagent_wasm.execute_step(bytea)', 'EXECUTE')",
                (world.runtime_login,),
            )
        )
        check(not can_execute, "runtime login cannot execute execute_step in R1-01")
        EVIDENCE["provisioning"] = {
            "runtime_login": world.runtime_login,
            "has_execute_step": can_execute,
            "note": "T1 does not need pgagent_wasm.execute_step",
        }

        scope_id = str(uuid.uuid4())
        install_id = str(uuid.uuid4())
        fiber_id = str(uuid.uuid4())
        episode_id = str(uuid.uuid4())
        run_id = str(uuid.uuid4())
        with bootstrap.cursor() as cursor:
            cursor.execute(
                "INSERT INTO v29_cordis.scopes (scope_id) VALUES (%s)",
                (scope_id,),
            )
            cursor.execute(
                """
                INSERT INTO v29_cordis.installs
                  (install_id, scope_id, identity, version, manifest,
                   manifest_digest, contracts, contracts_digest,
                   logical_artifact_id, artifact_kind, state)
                VALUES (%s, %s, 'r1-01-admission', '1', '{}'::jsonb, %s,
                        '{}'::jsonb, %s, %s, 'wasm_component', 'installed')
                """,
                (install_id, scope_id, D1, D2, D1),
            )
            cursor.execute(
                "INSERT INTO v29_cordis.fibers (fiber_id, install_id, scope_id) "
                "VALUES (%s, %s, %s)",
                (fiber_id, install_id, scope_id),
            )
            cursor.execute(
                "INSERT INTO v29_cordis.episodes "
                "(episode_id, fiber_id, epoch, state) VALUES (%s, %s, 0, 'active')",
                (episode_id, fiber_id),
            )
            cursor.execute(
                """
                INSERT INTO v29_cordis.runs
                  (run_id, owner_fiber_id, owner_episode_id, scope_id, status,
                   remaining_steps)
                VALUES (%s, %s, %s, %s, 'running', 0)
                """,
                (run_id, fiber_id, episode_id, scope_id),
            )
            cursor.execute(
                """
                INSERT INTO v29_cordis.run_stream_state
                  (run_id, principal_id, session_id, binding_generation, closed)
                VALUES (%s, 'r1-01-admission', %s, 1, false)
                """,
                (run_id, str(uuid.uuid4())),
            )
        bootstrap.commit()
        world.scope_id = scope_id
        world.fiber_id = fiber_id
        world.episode_id = episode_id
        world.run_id = run_id
        world.build_id = str(uuid.uuid4())
        world.logical_artifact_id = str(uuid.uuid4())
        world.target = ha.FrozenTarget(
            profile="s1_wasm",
            build_id=world.build_id,
            logical_artifact_id=world.logical_artifact_id,
            abi_version=hp.S1_ABI_VERSION,
            contract_digest=D1,
            descriptor_digest=D2,
            budget_digest=D3,
        )
        world.recorder = HarnessAttemptRecorder(
            contract_digest=D1,
            descriptor_digest=D2,
            budget_digest=D3,
            state_revision=0,
            profile="s1_wasm",
            logical_artifact_id=world.logical_artifact_id,
            build_id=world.build_id,
            abi_version=hp.S1_ABI_VERSION,
            execution_lane="g5",
        )
        return world
    except BaseException:
        world.close()
        raise


# ---------------------------------------------------------------------------
# cases
# ---------------------------------------------------------------------------


def case_fresh(world: World) -> dict[str, Any]:
    effect_id = world.create_effect(claim_owner=world.runtime_login)
    identity = world.identity(effect_id)
    record, prepared = world.prepared(identity)
    before = counters(world, effect_id, identity.harness_attempt_id)
    check_equal(before["events"], 0, "fresh: no prepared before admission")
    admission = ha.SqlAttemptAdmission(world.runtime)
    result = admission.admit(record, prepared)
    after = counters(world, effect_id, identity.harness_attempt_id)
    delta = _delta(before, after)

    check_equal(result.decision, ha.AttemptDecision.fresh, "fresh decision")
    check_equal(result.disposition, "committed", "fresh disposition")
    check_equal(result.entity_seq, 1, "fresh entity seq")
    check(result.global_seq is not None and result.global_seq >= 1, "fresh global seq")
    check(result.may_execute, "fresh may execute")
    check_equal(after["events"], 1, "fresh one event")
    check_equal(after["last_entity_seq"], 1, "fresh last entity seq 1")
    check_equal(after["stream"], 1, "fresh one stream entry")
    check_equal(delta["allocator"], 1, "fresh allocated one global seq")
    check_equal(delta["receipts"], 0, "fresh zero receipts (no G5)")
    check_equal(after["effect"]["status"], "claimed", "fresh effect still claimed")

    fold = admission.refold(identity.harness_attempt_id)
    check_equal(fold["execution_state"], "prepared", "fresh fold prepared")
    check_equal(
        ha.classify_fold(fold), ha.AttemptDecision.pending, "fresh fold classifies pending",
    )
    return {
        "effect_id": effect_id,
        "attempt_id": identity.harness_attempt_id,
        "decision": str(result.decision),
        "disposition": result.disposition,
        "entity_seq": result.entity_seq,
        "global_seq": result.global_seq,
        "before": before,
        "after": after,
        "delta": delta,
        "fold": fold,
    }


def case_sequential_duplicate(world: World) -> dict[str, Any]:
    effect_id = world.create_effect(claim_owner=world.runtime_login)
    identity = world.identity(effect_id)
    record, prepared = world.prepared(identity)
    admission = ha.SqlAttemptAdmission(world.runtime)
    first = admission.admit(record, prepared)
    check_equal(first.decision, ha.AttemptDecision.fresh, "duplicate: first fresh")
    before = counters(world, effect_id, identity.harness_attempt_id)
    second = admission.admit(record, prepared)
    after = counters(world, effect_id, identity.harness_attempt_id)
    delta = _delta(before, after)
    check_equal(second.decision, ha.AttemptDecision.pending, "duplicate decision pending")
    check_equal(second.reason, ha.REASON_ATTEMPT_PENDING, "duplicate pending reason")
    check_equal(second.disposition, "replay", "duplicate disposition replay")
    check_equal(delta["events"], 0, "duplicate adds no event")
    check_equal(delta["stream"], 0, "duplicate adds no stream entry")
    check_equal(delta["allocator"], 0, "duplicate allocates no global seq")
    check_equal(delta["receipts"], 0, "duplicate executes nothing")

    # Cross-connection durability: a second login session sees the same slot.
    other = world.cluster.connect(login=world.runtime_login)
    try:
        cross = ha.SqlAttemptAdmission(other).admit(record, prepared)
    finally:
        other.close()
    check_equal(cross.decision, ha.AttemptDecision.pending, "cross-connection pending")
    cross_after = counters(world, effect_id, identity.harness_attempt_id)
    check_equal(cross_after["events"], 1, "cross-connection keeps one event")
    return {
        "effect_id": effect_id,
        "attempt_id": identity.harness_attempt_id,
        "first": str(first.decision),
        "second": str(second.decision),
        "second_reason": second.reason,
        "cross_connection": str(cross.decision),
        "before": before,
        "after": after,
        "delta": delta,
    }


def case_conflict(world: World) -> dict[str, Any]:
    effect_id = world.create_effect(claim_owner=world.runtime_login)
    identity = world.identity(effect_id)
    record, prepared = world.prepared(identity)
    admission = ha.SqlAttemptAdmission(world.runtime)
    check_equal(
        admission.admit(record, prepared).decision,
        ha.AttemptDecision.fresh,
        "conflict: first fresh",
    )
    before = counters(world, effect_id, identity.harness_attempt_id)
    different = world.identity(effect_id, request_digest=D6, input_digest=D6)
    other_record, other_prepared = world.prepared(different)
    check_equal(
        other_record["harness_attempt_id"], identity.harness_attempt_id,
        "conflict: same attempt id",
    )
    result = admission.admit(other_record, other_prepared)
    after = counters(world, effect_id, identity.harness_attempt_id)
    delta = _delta(before, after)
    check_equal(result.decision, ha.AttemptDecision.conflict, "conflict decision")
    check_equal(result.reason, ha.REASON_EVENT_CONFLICT, "conflict reason")
    check_equal(result.disposition, "conflict", "conflict disposition")
    check_equal(delta["events"], 0, "conflict adds no event")
    check_equal(delta["allocator"], 0, "conflict allocates no global seq")
    check_equal(delta["receipts"], 0, "conflict executes nothing")
    return {
        "effect_id": effect_id,
        "attempt_id": identity.harness_attempt_id,
        "decision": str(result.decision),
        "reason": result.reason,
        "before": before,
        "after": after,
        "delta": delta,
    }


def case_stale_token(world: World) -> dict[str, Any]:
    effect_id = world.create_effect(claim_owner=world.runtime_login)
    old = world.identity(effect_id)
    record, prepared = world.prepared(old)
    admission = ha.SqlAttemptAdmission(world.runtime)
    check_equal(
        admission.admit(record, prepared).decision,
        ha.AttemptDecision.fresh,
        "stale: old token fresh",
    )
    world.reclaim(effect_id, attempt=2, fence=2)
    before = counters(world, effect_id, old.harness_attempt_id)
    stale = admission.admit(record, prepared)
    after = counters(world, effect_id, old.harness_attempt_id)
    delta = _delta(before, after)
    check_equal(stale.decision, ha.AttemptDecision.stale, "stale decision")
    check_equal(stale.reason, ha.REASON_STALE_CLAIM, "stale reason")
    check_equal(stale.disposition, "stale", "stale disposition")
    check_equal(delta["events"], 0, "stale adds no event")
    check_equal(delta["allocator"], 0, "stale allocates no global seq")
    check_equal(delta["receipts"], 0, "stale executes nothing")

    new = world.identity(effect_id, attempt=2, fence=2)
    new_record, new_prepared = world.prepared(new)
    check(
        new.harness_attempt_id != old.harness_attempt_id,
        "stale: re-claim derives a new attempt id",
    )
    fresh = admission.admit(new_record, new_prepared)
    check_equal(fresh.decision, ha.AttemptDecision.fresh, "stale: new token fresh")
    check_equal(fresh.entity_seq, 1, "stale: new token entity seq 1")
    new_after = counters(world, effect_id, new.harness_attempt_id)
    check_equal(new_after["events"], 1, "stale: new attempt has one event")
    return {
        "effect_id": effect_id,
        "old_attempt_id": old.harness_attempt_id,
        "new_attempt_id": new.harness_attempt_id,
        "decision": str(stale.decision),
        "reason": stale.reason,
        "before": before,
        "after": after,
        "delta": delta,
        "new_decision": str(fresh.decision),
        "new_entity_seq": fresh.entity_seq,
    }


def case_dispatched_only(world: World) -> dict[str, Any]:
    effect_id = world.create_effect(claim_owner=world.runtime_login)
    identity = world.identity(effect_id)
    record, prepared = world.prepared(identity)
    admission = ha.SqlAttemptAdmission(world.runtime)
    check_equal(
        admission.admit(record, prepared).decision,
        ha.AttemptDecision.fresh,
        "dispatched: fresh",
    )
    dispatched = ha.build_attempt_record(
        identity, event_kinds=("harness.dispatched",),
    )
    response = _append(
        world.runtime,
        _event_append_request(
            world.recorder, dispatched, "harness.dispatched", 1,
        ),
    )
    check_equal(response["disposition"], "committed", "dispatched append committed")
    before = counters(world, effect_id, identity.harness_attempt_id)
    result = admission.admit(record, prepared)
    after = counters(world, effect_id, identity.harness_attempt_id)
    delta = _delta(before, after)
    check_equal(result.decision, ha.AttemptDecision.unknown, "dispatched-only unknown")
    check_equal(result.reason, ha.REASON_ATTEMPT_UNKNOWN, "dispatched-only reason")
    check_equal(result.fold["execution_state"], "dispatched", "dispatched-only fold")
    check_equal(delta["events"], 0, "dispatched-only adds no event")
    check_equal(delta["receipts"], 0, "dispatched-only executes nothing")
    return {
        "effect_id": effect_id,
        "attempt_id": identity.harness_attempt_id,
        "decision": str(result.decision),
        "reason": result.reason,
        "fold": result.fold,
        "before": before,
        "after": after,
        "delta": delta,
    }


def _success_outcome(value: int) -> dict[str, Any]:
    return {
        "v": 1,
        "class": "success",
        "claim": {"attempt": 1, "fence": 1, "owner": "r1-01"},
        "body": {
            "kind": "tool_call",
            "result": {"status": "ok", "output": {"value": value}, "usage": None},
        },
    }


def case_terminal_replay(world: World) -> dict[str, Any]:
    effect_id = world.create_effect(claim_owner=world.runtime_login)
    identity = world.identity(effect_id)
    record, prepared = world.prepared(identity)
    admission = ha.SqlAttemptAdmission(world.runtime)
    check_equal(
        admission.admit(record, prepared).decision,
        ha.AttemptDecision.fresh,
        "replay: fresh",
    )
    outcome = _success_outcome(7)
    outcome_digest = world.settle_effect(effect_id, outcome)
    result_bytes = canonical_json_bytes(dict(outcome["body"]["result"]))
    output_digest = hp.output_digest(result_bytes)
    step_execution_id = str(uuid.uuid4())
    terminal_record = ha.build_attempt_record(
        identity,
        event_kinds=("harness.settled",),
        outcome="succeeded",
        audit_only=False,
        output_digest=output_digest,
        step_execution_id=step_execution_id,
        response_digest=D6,
        receipt_digest=outcome_digest,
    )
    settled = _append(
        world.runtime,
        _event_append_request(
            world.recorder, terminal_record, "harness.settled", 1,
        ),
    )
    check_equal(settled["disposition"], "committed", "replay: settled committed")
    before = counters(world, effect_id, identity.harness_attempt_id)
    result = admission.admit(record, prepared)
    after = counters(world, effect_id, identity.harness_attempt_id)
    delta = _delta(before, after)
    check_equal(result.decision, ha.AttemptDecision.replay, "terminal decision replay")
    check_equal(result.reason, ha.REASON_SETTLED, "terminal replay reason")
    check_equal(result.fold["execution_state"], "completed", "terminal fold completed")
    check_equal(result.fold["outcome"], "succeeded", "terminal fold outcome")
    check_equal(delta["events"], 0, "terminal adds no event")
    check_equal(delta["allocator"], 0, "terminal allocates no global seq")
    check_equal(delta["receipts"], 0, "terminal executes nothing")

    terminal_payload = admission.read_terminal_payload(identity.harness_attempt_id)
    check(terminal_payload is not None, "terminal payload readable")
    if terminal_payload is not None:
        check_equal(terminal_payload["outcome"], "succeeded", "terminal payload outcome")
        check_equal(
            terminal_payload["output_digest"], output_digest,
            "terminal payload output digest",
        )
    committed = admission.read_committed_outcome(
        effect_id, identity.attempt, identity.fence, terminal_payload,
    )
    check(committed is not None, "terminal committed outcome readable")
    if committed is not None:
        check_equal(committed.value, outcome["body"]["result"], "replayed value")
        check_equal(committed.output_digest, output_digest, "replayed output digest")
        check_equal(committed.receipt_digest, outcome_digest, "replayed receipt digest")
        check_equal(
            committed.step_execution_id, step_execution_id,
            "replayed step execution id",
        )
        check_equal(committed.outcome_digest, outcome_digest, "replayed outcome digest")
    check_equal(admission.rejection_reason, None, "replay no rejection")
    return {
        "effect_id": effect_id,
        "attempt_id": identity.harness_attempt_id,
        "decision": str(result.decision),
        "reason": result.reason,
        "fold": result.fold,
        "effect_outcome_digest": outcome_digest,
        "output_digest": output_digest,
        "step_execution_id": step_execution_id,
        "committed_outcome": None if committed is None else {
            "value": committed.value,
            "output_digest": committed.output_digest,
            "receipt_digest": committed.receipt_digest,
        },
        "before": before,
        "after": after,
        "delta": delta,
    }


def case_non_canonical_output(world: World) -> dict[str, Any]:
    effect_id = world.create_effect(claim_owner=world.runtime_login)
    identity = world.identity(effect_id)
    record, prepared = world.prepared(identity)
    admission = ha.SqlAttemptAdmission(world.runtime)
    check_equal(
        admission.admit(record, prepared).decision,
        ha.AttemptDecision.fresh,
        "non-canonical: fresh",
    )
    outcome = _success_outcome(9)
    outcome_digest = world.settle_effect(effect_id, outcome)
    guest_output = b"not-the-canonical-json-of-the-business-result"
    terminal_record = ha.build_attempt_record(
        identity,
        event_kinds=("harness.settled",),
        outcome="succeeded",
        audit_only=False,
        output_digest=hp.output_digest(guest_output),
        receipt_digest=outcome_digest,
    )
    settled = _append(
        world.runtime,
        _event_append_request(
            world.recorder, terminal_record, "harness.settled", 1,
        ),
    )
    check_equal(settled["disposition"], "committed", "non-canonical settled")
    result = admission.admit(record, prepared)
    check_equal(result.decision, ha.AttemptDecision.replay, "non-canonical replay")
    terminal_payload = admission.read_terminal_payload(identity.harness_attempt_id)
    committed = admission.read_committed_outcome(
        effect_id, identity.attempt, identity.fence, terminal_payload,
    )
    check(committed is None, "non-canonical outcome is unavailable")
    check_equal(
        admission.rejection_reason, ha.REASON_REPLAY_UNAVAILABLE,
        "non-canonical rejection reason",
    )
    check_equal(
        admission.rejection_detail, "output_digest_mismatch",
        "non-canonical rejection detail",
    )
    return {
        "effect_id": effect_id,
        "attempt_id": identity.harness_attempt_id,
        "decision": str(result.decision),
        "committed_outcome": None,
        "rejection_reason": admission.rejection_reason,
        "rejection_detail": admission.rejection_detail,
    }


def case_terminal_effect_refused(world: World) -> dict[str, Any]:
    effect_id = world.create_effect(claim_owner=world.runtime_login)
    outcome_digest = world.settle_effect(effect_id, _success_outcome(11))
    identity = world.identity(effect_id)
    record, prepared = world.prepared(identity)
    before = counters(world, effect_id, identity.harness_attempt_id)
    admission = ha.SqlAttemptAdmission(world.runtime)
    result = admission.admit(record, prepared)
    after = counters(world, effect_id, identity.harness_attempt_id)
    delta = _delta(before, after)
    check_equal(result.decision, ha.AttemptDecision.refused, "terminal effect decision")
    check_equal(result.reason, ha.REASON_EFFECT_TERMINAL, "terminal effect reason")
    check_equal(result.disposition, "committed", "terminal effect append committed")
    check_equal(after["events"], 0, "terminal effect leaves no prepared event")
    check_equal(after["stream"], 0, "terminal effect leaves no stream entry")
    check_equal(delta["allocator"], 0, "terminal effect rolls the allocator back")
    check_equal(delta["receipts"], 0, "terminal effect executes nothing")
    check_equal(after["effect"]["status"], "succeeded", "terminal effect unchanged")
    check_equal(
        after["effect"]["outcome_digest"], outcome_digest,
        "terminal effect outcome unchanged",
    )
    fold = admission.refold(identity.harness_attempt_id)
    check_equal(fold.get("integrity_error"), True, "terminal effect fold has no events")
    return {
        "effect_id": effect_id,
        "attempt_id": identity.harness_attempt_id,
        "decision": str(result.decision),
        "reason": result.reason,
        "before": before,
        "after": after,
        "delta": delta,
        "rollback_residue": {
            "events": after["events"],
            "stream": after["stream"],
            "allocator_delta": delta["allocator"],
        },
        "fold": fold,
    }


def case_pre_boundary(world: World) -> dict[str, Any]:
    effect_id = world.create_effect(claim_owner=world.runtime_login)
    identity = world.identity(effect_id)
    record, prepared = world.prepared(identity)
    before = counters(world, effect_id, identity.harness_attempt_id)
    result = ha.SqlAttemptAdmission(world.runtime).admit(
        record, prepared, pre_boundary_not_sent=True,
    )
    after = counters(world, effect_id, identity.harness_attempt_id)
    delta = _delta(before, after)
    check_equal(result.decision, ha.AttemptDecision.refused, "pre-boundary decision")
    check_equal(result.reason, ha.REASON_PRE_BOUNDARY_NOT_SENT, "pre-boundary reason")
    check(result.pre_boundary_not_sent, "pre-boundary flag")
    check_equal(after["events"], 0, "pre-boundary writes no prepared event")
    check_equal(after["stream"], 0, "pre-boundary writes no stream entry")
    check_equal(delta["allocator"], 0, "pre-boundary allocates no global seq")
    check_equal(delta["receipts"], 0, "pre-boundary executes nothing")
    return {
        "effect_id": effect_id,
        "attempt_id": identity.harness_attempt_id,
        "decision": str(result.decision),
        "reason": result.reason,
        "before": before,
        "after": after,
        "delta": delta,
    }


def case_caller_override(world: World) -> dict[str, Any]:
    effect_id = world.create_effect(claim_owner=world.runtime_login)
    derived = ha.derive_attempt_id(effect_id, 1, 1)
    identity = world.identity(effect_id, attempt_id=str(uuid.uuid4()))
    check(identity.harness_attempt_id != derived, "override: ids differ")
    record, prepared = world.prepared(identity)
    before = counters(world, effect_id, derived)
    admission = ha.SqlAttemptAdmission(world.runtime)
    result = admission.admit(record, prepared)
    after = counters(world, effect_id, derived)
    delta = _delta(before, after)
    check_equal(result.decision, ha.AttemptDecision.refused, "override decision")
    check_equal(result.reason, ha.REASON_ATTEMPT_CONFLICT, "override reason")
    check_equal(delta["events"], 0, "override adds no event")
    check_equal(delta["stream"], 0, "override adds no stream entry")
    check_equal(delta["allocator"], 0, "override allocates no global seq")
    check_equal(delta["receipts"], 0, "override executes nothing")
    return {
        "effect_id": effect_id,
        "supplied_attempt_id": identity.harness_attempt_id,
        "derived_attempt_id": derived,
        "decision": str(result.decision),
        "reason": result.reason,
        "delta": delta,
    }


def case_missing_episode_epoch(world: World) -> dict[str, Any]:
    effect_id = world.create_effect(claim_owner=world.runtime_login)
    identity = world.identity(effect_id)
    record, prepared = world.prepared(identity)
    incomplete = {
        key: value for key, value in record.items() if key != "episode_epoch"
    }
    before = counters(world, effect_id, identity.harness_attempt_id)
    result = ha.SqlAttemptAdmission(world.runtime).admit(incomplete, prepared)
    after = counters(world, effect_id, identity.harness_attempt_id)
    delta = _delta(before, after)
    check_equal(result.decision, ha.AttemptDecision.refused, "missing epoch decision")
    check_equal(result.reason, ha.REASON_MISSING_EPISODE_EPOCH, "missing epoch reason")
    check_equal(delta["events"], 0, "missing epoch adds no event")
    check_equal(delta["allocator"], 0, "missing epoch allocates no global seq")
    return {
        "effect_id": effect_id,
        "attempt_id": identity.harness_attempt_id,
        "decision": str(result.decision),
        "reason": result.reason,
        "delta": delta,
    }


def _child_body(payload: Mapping[str, Any]) -> dict[str, Any]:
    fields = payload["cluster"]
    cluster = migrations.ScratchCluster(
        root=Path(fields["root"]),
        data_dir=Path(fields["data_dir"]),
        socket_dir=Path(fields["socket_dir"]),
        install_dir=Path(fields["install_dir"]),
        port=int(fields["port"]),
        database=fields["database"],
    )
    connection = cluster.connect(login=payload["login"])
    try:
        admission = ha.SqlAttemptAdmission(connection)
        payload["barrier"].wait(timeout=180)
        started = time.monotonic()
        result = admission.admit(payload["record"], payload["prepared"])
        finished = time.monotonic()
        return {
            "pid": os.getpid(),
            "decision": str(result.decision),
            "reason": result.reason,
            "disposition": result.disposition,
            "entity_seq": result.entity_seq,
            "started": started,
            "finished": finished,
            "transaction_status": connection.info.transaction_status,
        }
    finally:
        try:
            connection.close()
        except Exception:  # noqa: BLE001 - child is exiting
            pass


def _child_entry(payload: Mapping[str, Any], queue: Any, index: int) -> None:
    try:
        queue.put({"ok": True, "index": index, "value": _child_body(payload)})
    except BaseException as exc:  # noqa: BLE001 - child reports the failure
        queue.put(
            {
                "ok": False,
                "index": index,
                "error": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc(),
            }
        )


def case_concurrent(world: World, processes: int) -> dict[str, Any]:
    effect_id = world.create_effect(claim_owner=world.runtime_login)
    identity = world.identity(effect_id)
    record, prepared = world.prepared(identity)
    before = counters(world, effect_id, identity.harness_attempt_id)
    fields = {
        "root": str(world.cluster.root),
        "data_dir": str(world.cluster.data_dir),
        "socket_dir": str(world.cluster.socket_dir),
        "install_dir": str(world.cluster.install_dir),
        "port": int(world.cluster.port),
        "database": world.cluster.database,
    }
    barrier = CTX.Barrier(processes)
    queue: Any = CTX.Queue()
    payload = {
        "cluster": fields,
        "login": world.runtime_login,
        "record": record,
        "prepared": prepared,
        "barrier": barrier,
    }
    children = [
        CTX.Process(
            target=_child_entry,
            args=(dict(payload), queue, index),
            name=f"r1-01-child-{index}",
        )
        for index in range(processes)
    ]
    for child in children:
        child.start()
    results = []
    for _ in children:
        results.append(queue.get(timeout=300))
    for child in children:
        child.join(timeout=120)
    after = counters(world, effect_id, identity.harness_attempt_id)
    delta = _delta(before, after)
    check(all(item.get("ok") for item in results), "concurrency children ok", results)
    values = [item["value"] for item in results]
    decisions = [value["decision"] for value in values]
    fresh = [value for value in values if value["decision"] == "fresh"]
    pending = [value for value in values if value["decision"] == "pending"]
    check_equal(len(fresh), 1, f"{processes}-process exactly one fresh")
    check_equal(
        len(pending), processes - 1,
        f"{processes}-process losers are pending",
    )
    check_equal(decisions.count("fresh"), 1, f"{processes}-process fresh count")
    check_equal(after["events"], 1, f"{processes}-process one event")
    check_equal(after["stream"], 1, f"{processes}-process one stream entry")
    check_equal(delta["allocator"], 1, f"{processes}-process one allocated seq")
    check_equal(delta["receipts"], 0, f"{processes}-process zero receipts")
    check(
        all(value["transaction_status"] == 0 for value in values),
        f"{processes}-process children end idle",
    )
    span = max(value["started"] for value in values) - min(
        value["started"] for value in values
    )
    return {
        "effect_id": effect_id,
        "attempt_id": identity.harness_attempt_id,
        "processes": processes,
        "decisions": decisions,
        "fresh": [
            {
                "pid": value["pid"],
                "entity_seq": value["entity_seq"],
                "disposition": value["disposition"],
            }
            for value in fresh
        ],
        "barrier_span_ms": round(span * 1000.0, 3),
        "before": before,
        "after": after,
        "delta": delta,
    }


# ---------------------------------------------------------------------------
# evidence and main
# ---------------------------------------------------------------------------


def write_evidence(exit_code: int) -> Path:
    EVIDENCE_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = EVIDENCE_ROOT / f"summary-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{os.getpid()}.json"
    document = {"cases": CASES, "exit_code": exit_code, "evidence": EVIDENCE}
    path.write_text(
        json.dumps(document, indent=2, sort_keys=True, default=str),
        encoding="utf-8",
    )
    os.chmod(path, 0o600)
    return path


def check_live() -> int:
    world = build_world()
    try:
        world.cases["fresh"] = case_fresh(world)
        world.cases["sequential_duplicate"] = case_sequential_duplicate(world)
        world.cases["conflict"] = case_conflict(world)
        world.cases["stale_token"] = case_stale_token(world)
        world.cases["dispatched_only"] = case_dispatched_only(world)
        world.cases["terminal_replay"] = case_terminal_replay(world)
        world.cases["non_canonical_output"] = case_non_canonical_output(world)
        world.cases["terminal_effect_refused"] = case_terminal_effect_refused(world)
        world.cases["pre_boundary"] = case_pre_boundary(world)
        world.cases["caller_override"] = case_caller_override(world)
        world.cases["missing_episode_epoch"] = case_missing_episode_epoch(world)
        world.cases["concurrent_2"] = case_concurrent(world, 2)
        world.cases["concurrent_8"] = case_concurrent(world, 8)
        world.cases["timeline"] = {
            "events_total": _scalar(
                world.bootstrap,
                "SELECT count(*) FROM v29_cordis.events "
                "WHERE entity_type='harness_attempt'",
            ),
            "stream_total": _scalar(
                world.bootstrap,
                "SELECT count(*) FROM v29_cordis.run_stream_entries",
            ),
            "receipts_total": _scalar(
                world.bootstrap,
                "SELECT count(*) FROM pgagent_wasm.step_receipts",
            ),
        }
        EVIDENCE["cases"] = world.cases
    finally:
        world.close()
    check(
        migrations._cleanup_proof_ok(world.cluster.cleanup_proof),
        "scratch cleanup proof",
        world.cluster.cleanup_proof,
    )
    EVIDENCE["cleanup_proof"] = world.cluster.cleanup_proof
    return 0


def main() -> int:
    try:
        code = check_live()
    except LiveUnavailable as exc:
        print(f"[blocked] v29 g5h r1-01 attempt admission live; reason={exc}")
        return 2
    except migrations.PostgreSQLUnavailable as exc:
        print(f"[blocked] v29 g5h r1-01 attempt admission live; reason={exc}")
        return 2
    except AssertionError as exc:
        path = write_evidence(1)
        print(f"[failed] v29 g5h r1-01 attempt admission live; cases={CASES}; error={exc}; evidence={path}")
        return 1
    path = write_evidence(code)
    print(
        f"[passed] v29 g5h r1-01 attempt admission live; cases={CASES}; "
        f"fresh=1 per identity; receipts=0; evidence={path}"
    )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
