#!/usr/bin/env python3
"""V29 G5H-R1-01 unit gate: attempt admission mapping and classification.

Covers the pure parts of :mod:`v29.runtime.harness_attempts`:

* the closed :class:`AttemptDecision` set and the disposition -> decision map;
* the four fold states plus the integrity-error branch;
* the frozen identity/record builders (including the Host-derived attempt id);
* prepared-request/record agreement (a mismatch would break ``fresh``
  uniqueness, so it is refused before any SQL);
* ``read_committed_outcome`` canonical and non-canonical binding branches;
* the fail-closed transaction paths (rollback, commit-unknown, discard, no
  retry) against a scripted DB-API connection.

No PostgreSQL, no G5, no network.  Exit code 0 = PASS.
"""
from __future__ import annotations

import hashlib
import json
import sys
import traceback
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.runtime import harness_attempts as ha  # noqa: E402
from v29.runtime import harness_protocol as hp  # noqa: E402
from v29.runtime.harness_composition import HarnessAttemptRecorder  # noqa: E402

CASES = 0
FAILS = 0

D1 = "a" * 64
D2 = "b" * 64
D3 = "c" * 64
D4 = "d" * 64
D5 = "e" * 64


def check(value: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not value:
        FAILS += 1
        print(f"FAIL {name}")


def check_equal(actual, expected, name: str) -> None:
    check(actual == expected, f"{name}: {actual!r} != {expected!r}")


def check_raises(fn, expected_reason: str, name: str) -> None:
    global CASES
    try:
        fn()
    except ha.AttemptIdentityError as exc:
        CASES += 1
        if exc.reason != expected_reason:
            FAILS += 1
            print(f"FAIL {name}: reason {exc.reason!r} != {expected_reason!r}")
        return
    CASES += 1
    FAILS += 1
    print(f"FAIL {name}: no AttemptIdentityError")


# ---------------------------------------------------------------------------
# fake DB-API connection
# ---------------------------------------------------------------------------

_INF = object()


class _FakeCursor:
    def __init__(self, connection: "_FakeConnection") -> None:
        self._connection = connection

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def execute(self, sql: str, params: object = ()) -> None:
        connection = self._connection
        connection.executed.append((sql, params))
        if connection.closed:
            raise RuntimeError("connection is closed")
        step = connection.script.pop(0) if connection.script else _INF
        if isinstance(step, BaseException):
            raise step
        connection.pending = step
        connection.status = 2  # INTRANS

    def fetchone(self):
        connection = self._connection
        value = connection.pending
        connection.pending = _INF
        return value


class _FakeConnection:
    def __init__(self, script: list[object], *, fail_commit: bool = False) -> None:
        self.script = list(script)
        self.fail_commit = fail_commit
        self.executed: list[tuple[str, object]] = []
        self.commits = 0
        self.rollbacks = 0
        self.closed = False
        self.status = 0  # IDLE
        self.pending: object = _INF
        self.info = self

    def get_transaction_status(self) -> int:
        return self.status

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self)

    def commit(self) -> None:
        if self.fail_commit:
            self.fail_commit = False
            raise RuntimeError("commit failed")
        self.commits += 1
        self.status = 0

    def rollback(self) -> None:
        self.rollbacks += 1
        self.status = 0

    def close(self) -> None:
        self.closed = True
        self.status = 0


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------


def _uuid() -> str:
    return str(uuid.uuid4())


def _append_response(
    disposition: str,
    *,
    reason: str | None = None,
    entity_seq: int | None = None,
    global_seq: int | None = None,
    event_id: str | None = None,
) -> bytes:
    response = {
        "v": 1,
        "disposition": disposition,
        "entity_seq": entity_seq,
        "global_seq": global_seq,
        "event_id": event_id,
        "reason": reason,
    }
    return canonical_json_bytes(response)


def _committed(seq: int = 1) -> bytes:
    return _append_response(
        "committed", entity_seq=seq, global_seq=21, event_id=_uuid(),
    )


class World:
    def __init__(self) -> None:
        self.effect_id = _uuid()
        self.fiber_id = _uuid()
        self.episode_id = _uuid()
        self.run_id = _uuid()
        self.build_id = _uuid()
        self.logical_artifact_id = _uuid()
        self.attempt = 1
        self.fence = 1
        self.attempt_id = ha.derive_attempt_id(
            self.effect_id, self.attempt, self.fence,
        )
        self.target = ha.FrozenTarget(
            profile="s1_wasm",
            build_id=self.build_id,
            logical_artifact_id=self.logical_artifact_id,
            abi_version=hp.S1_ABI_VERSION,
            contract_digest=D1,
            descriptor_digest=D2,
            budget_digest=D3,
        )
        self.identity = ha.AttemptIdentity(
            harness_attempt_id=self.attempt_id,
            effect_id=self.effect_id,
            attempt=self.attempt,
            fence=self.fence,
            request_kind="dispatch",
            request_digest=D4,
            input_digest=D5,
            binding_digest=D3,
            fiber_id=self.fiber_id,
            episode_id=self.episode_id,
            episode_epoch=1,
            run_id=self.run_id,
            generation=1,
            target=self.target,
        )
        self.record = ha.build_attempt_record(self.identity)
        self.recorder = HarnessAttemptRecorder(
            contract_digest=D1,
            descriptor_digest=D2,
            budget_digest=D3,
            state_revision=0,
            profile="s1_wasm",
            logical_artifact_id=self.logical_artifact_id,
            build_id=self.build_id,
            abi_version=hp.S1_ABI_VERSION,
            execution_lane="g5",
        )
        self.prepared = self.recorder.prepared_request(self.record)

    def effect_row(
        self,
        *,
        status: str = "claimed",
        attempt: int | None = None,
        fence: int | None = None,
        claim_owner: str | None = None,
        session_user: str = "v29c_test_runtime",
    ) -> tuple:
        owner = "v29c_test_runtime" if claim_owner is None else claim_owner
        return (
            status,
            self.attempt if attempt is None else attempt,
            self.fence if fence is None else fence,
            owner if status == "claimed" else None,
            session_user,
        )


def _admit_fresh(
    world: World,
    *,
    row: tuple | None = None,
    claim_owner: str | None = None,
) -> tuple[ha.AdmissionResult, _FakeConnection]:
    connection = _FakeConnection([(_committed(),), row or world.effect_row()])
    result = ha.SqlAttemptAdmission(connection).admit(
        world.record, world.prepared, claim_owner=claim_owner,
    )
    return result, connection


# ---------------------------------------------------------------------------
# closed set / pure mapping
# ---------------------------------------------------------------------------


def check_closed_set() -> None:
    names = [decision.value for decision in ha.AttemptDecision]
    check_equal(
        names,
        ["fresh", "replay", "pending", "unknown", "conflict", "stale",
         "refused", "integrity_error"],
        "decision closed set",
    )
    check_equal(str(ha.AttemptDecision.fresh), "fresh", "decision is a str enum")


def check_disposition_map() -> None:
    check_equal(
        ha.map_disposition("committed"),
        (ha.AttemptDecision.fresh, None),
        "committed -> fresh",
    )
    check_equal(
        ha.map_disposition("replay", None, fold={"execution_state": "prepared"}),
        (ha.AttemptDecision.pending, ha.REASON_ATTEMPT_PENDING),
        "replay/prepared -> pending",
    )
    check_equal(
        ha.map_disposition("replay", None, fold={"execution_state": "dispatched"}),
        (ha.AttemptDecision.unknown, ha.REASON_ATTEMPT_UNKNOWN),
        "replay/dispatched -> unknown",
    )
    check_equal(
        ha.map_disposition(
            "replay", None,
            fold={"execution_state": "completed", "outcome": "succeeded"},
        ),
        (ha.AttemptDecision.replay, ha.REASON_SETTLED),
        "replay/completed -> replay",
    )
    check_equal(
        ha.map_disposition(
            "replay", None,
            fold={"execution_state": "completed", "outcome": "cancelled"},
        ),
        (ha.AttemptDecision.replay, ha.REASON_SETTLED),
        "replay/completed cancelled -> replay",
    )
    check_equal(
        ha.map_disposition("replay", None, fold={"execution_state": "unknown"}),
        (ha.AttemptDecision.unknown, ha.REASON_ATTEMPT_UNKNOWN),
        "replay/terminal unknown -> unknown",
    )
    check_equal(
        ha.map_disposition(
            "replay", None, fold={"integrity_error": True, "reason": "sequence_gap"},
        ),
        (ha.AttemptDecision.integrity_error, ha.REASON_INTEGRITY_ERROR),
        "replay/integrity -> integrity_error",
    )
    check_equal(
        ha.map_disposition("replay", None, fold=None),
        (ha.AttemptDecision.integrity_error, ha.REASON_INTEGRITY_ERROR),
        "replay/no fold -> integrity_error",
    )
    check_equal(
        ha.map_disposition("conflict", "event_conflict"),
        (ha.AttemptDecision.conflict, ha.REASON_EVENT_CONFLICT),
        "conflict -> conflict",
    )
    check_equal(
        ha.map_disposition("stale", "stale_claim"),
        (ha.AttemptDecision.stale, ha.REASON_STALE_CLAIM),
        "stale -> stale",
    )
    check_equal(
        ha.map_disposition("refused", "invalid_transition"),
        (ha.AttemptDecision.refused, "invalid_transition"),
        "refused invalid_transition",
    )
    check_equal(
        ha.map_disposition("refused", "effect_terminal"),
        (ha.AttemptDecision.refused, ha.REASON_EFFECT_TERMINAL),
        "refused effect_terminal",
    )
    check_equal(
        ha.map_disposition("refused", "integrity_error"),
        (ha.AttemptDecision.integrity_error, ha.REASON_INTEGRITY_ERROR),
        "refused integrity_error",
    )
    check_equal(
        ha.map_disposition("refused", None),
        (ha.AttemptDecision.refused, ha.REASON_INVALID_REQUEST),
        "refused without reason",
    )
    check_equal(
        ha.map_disposition("bogus", None),
        (ha.AttemptDecision.integrity_error, ha.REASON_INTEGRITY_ERROR),
        "unknown disposition -> integrity_error",
    )


def check_classify_fold() -> None:
    cases = [
        ({"execution_state": "prepared"}, ha.AttemptDecision.pending),
        ({"execution_state": "dispatched"}, ha.AttemptDecision.unknown),
        ({"execution_state": "inverse_started"}, ha.AttemptDecision.unknown),
        ({"execution_state": "unknown", "outcome": "unknown"}, ha.AttemptDecision.unknown),
        (
            {"execution_state": "completed", "outcome": "succeeded"},
            ha.AttemptDecision.replay,
        ),
        (
            {"execution_state": "completed", "outcome": "failed"},
            ha.AttemptDecision.replay,
        ),
        (
            {"execution_state": "completed", "outcome": "not_sent"},
            ha.AttemptDecision.replay,
        ),
        (
            {"execution_state": "completed", "outcome": "applied"},
            ha.AttemptDecision.integrity_error,
        ),
        ({"execution_state": "initial"}, ha.AttemptDecision.integrity_error),
        ({"execution_state": "completed"}, ha.AttemptDecision.integrity_error),
        ({"integrity_error": True, "reason": "cross_identity"}, ha.AttemptDecision.integrity_error),
        (None, ha.AttemptDecision.integrity_error),
        ("not-a-fold", ha.AttemptDecision.integrity_error),
    ]
    for fold, expected in cases:
        check_equal(
            ha.classify_fold(fold), expected,
            f"classify_fold {fold!r}",
        )


# ---------------------------------------------------------------------------
# identity / record / prepared agreement
# ---------------------------------------------------------------------------


def check_identity(world: World) -> None:
    check_equal(
        ha.AttemptIdentity.from_record(world.record), world.identity,
        "record round trip",
    )
    check_equal(
        world.identity.derived_attempt_id, world.attempt_id,
        "identity derived id",
    )
    import v29.runtime.harness_gateway as gateway  # noqa: PLC0415 - parity pin

    check_equal(
        ha.derive_attempt_id(world.effect_id, 2, 2),
        gateway._derive_attempt_id(world.effect_id, 2, 2),
        "derivation parity with HarnessGateway",
    )
    check_equal(
        world.record["event_kinds"], ("harness.prepared",),
        "record default event kinds",
    )
    check(
        world.record["harness_attempt_id"] == world.attempt_id,
        "record carries the derived attempt id",
    )

    base = dict(world.record)
    for name in ("harness_attempt_id", "effect_id", "attempt", "fence",
                 "request_kind", "request_digest", "input_digest",
                 "binding_digest", "fiber_id", "episode_id", "episode_epoch",
                 "run_id", "generation", "profile", "build_id",
                 "logical_artifact_id", "abi_version", "contract_digest",
                 "descriptor_digest", "budget_digest", "execution_lane"):
        check(name in base, f"record field {name}")

    missing_epoch = {key: value for key, value in base.items() if key != "episode_epoch"}
    check_raises(
        lambda: ha.AttemptIdentity.from_record(missing_epoch),
        ha.REASON_MISSING_EPISODE_EPOCH,
        "missing episode_epoch",
    )
    check_raises(
        lambda: ha.AttemptIdentity.from_record(dict(base, episode_epoch=0)),
        ha.REASON_INVALID_EPISODE_EPOCH,
        "zero episode_epoch",
    )
    check_raises(
        lambda: ha.AttemptIdentity.from_record(dict(base, fence=2)),
        ha.REASON_INVALID_RECORD_FIELD,
        "fence greater than attempt",
    )
    check_raises(
        lambda: ha.AttemptIdentity.from_record(dict(base, attempt=0)),
        ha.REASON_INVALID_RECORD_FIELD,
        "zero attempt",
    )
    check_raises(
        lambda: ha.AttemptIdentity.from_record(
            {key: value for key, value in base.items() if key != "profile"},
        ),
        ha.REASON_MISSING_TARGET_FIELD,
        "missing profile",
    )
    check_raises(
        lambda: ha.FrozenTarget(
            profile="s3_process",
            build_id=world.build_id,
            logical_artifact_id=world.logical_artifact_id,
            abi_version=hp.S1_ABI_VERSION,
            contract_digest=D1,
            descriptor_digest=D2,
            budget_digest=D3,
        ),
        ha.REASON_PROFILE_NOT_ADMITTED,
        "s3 profile not admitted",
    )
    check_raises(
        lambda: ha.FrozenTarget(
            profile="s1_wasm",
            build_id=world.build_id,
            logical_artifact_id=world.logical_artifact_id,
            abi_version="pgagent:fiber-core@2.0.0#fiber",
            contract_digest=D1,
            descriptor_digest=D2,
            budget_digest=D3,
        ),
        ha.REASON_INVALID_TARGET_FIELD,
        "bad abi version",
    )
    check_raises(
        lambda: ha.FrozenTarget(
            profile="s1_wasm",
            build_id=world.build_id,
            logical_artifact_id=world.logical_artifact_id,
            abi_version=hp.S1_ABI_VERSION,
            contract_digest=D1,
            descriptor_digest=D2,
            budget_digest=D3,
            boundary_digest=D4,
        ),
        ha.REASON_INVALID_TARGET_FIELD,
        "boundary digest on g5 lane",
    )
    check_raises(
        lambda: ha.build_attempt_record({"not": "an identity"}),
        ha.REASON_INVALID_RECORD_FIELD,
        "builder rejects non-identity",
    )
    check_raises(
        lambda: ha.build_attempt_record(
            world.identity, event_kinds=("harness.prepared", "harness.prepared"),
        ),
        ha.REASON_INVALID_RECORD_FIELD,
        "builder rejects duplicate event kinds",
    )


def check_prepared_agreement(world: World) -> None:
    check_equal(
        ha.verify_prepared_request(world.identity, world.prepared), None,
        "prepared bytes agree with the record",
    )
    document = json.loads(world.prepared)
    spaced = json.dumps(document, separators=(", ", ": ")).encode("utf-8")
    check_equal(
        ha.verify_prepared_request(world.identity, spaced),
        ha.REASON_INVALID_REQUEST,
        "non-canonical prepared bytes",
    )
    wrong_attempt = json.loads(world.prepared)
    wrong_attempt["payload"]["attempt"] = 2
    wrong_attempt["payload"]["fence"] = 2
    check_equal(
        ha.verify_prepared_request(
            world.identity, canonical_json_bytes(wrong_attempt),
        ),
        ha.REASON_INVALID_REQUEST,
        "prepared bytes for another attempt",
    )
    wrong_seq = json.loads(world.prepared)
    wrong_seq["expected_entity_seq"] = 1
    check_equal(
        ha.verify_prepared_request(world.identity, canonical_json_bytes(wrong_seq)),
        ha.REASON_INVALID_REQUEST,
        "prepared bytes for another sequence",
    )
    wrong_kind = json.loads(world.prepared)
    wrong_kind["event_kind"] = "harness.dispatched"
    check_equal(
        ha.verify_prepared_request(world.identity, canonical_json_bytes(wrong_kind)),
        ha.REASON_INVALID_REQUEST,
        "prepared bytes for another event kind",
    )
    check_equal(
        ha.verify_prepared_request(world.identity, b"not json"),
        ha.REASON_INVALID_REQUEST,
        "prepared bytes are not JSON",
    )
    check_equal(
        ha.verify_prepared_request(world.identity, b""),
        ha.REASON_INVALID_REQUEST,
        "empty prepared bytes",
    )
    check_equal(
        ha.verify_prepared_request(world.identity, None),
        ha.REASON_INVALID_REQUEST,
        "missing prepared bytes",
    )
    terminal_record = ha.build_attempt_record(
        world.identity,
        event_kinds=("harness.settled",),
        outcome="succeeded",
        audit_only=False,
        output_digest=D1,
        step_execution_id=_uuid(),
    )
    payload = world.recorder.payload_for("harness.settled", terminal_record)
    check_equal(payload["outcome"], "succeeded", "terminal record reuse outcome")
    check_equal(payload["output_digest"], D1, "terminal record reuse output digest")
    check(
        payload["harness_attempt_id"] == world.attempt_id,
        "terminal record reuses the frozen identity",
    )


# ---------------------------------------------------------------------------
# admit: transaction and decision paths
# ---------------------------------------------------------------------------


def check_admit_fresh(world: World) -> None:
    result, connection = _admit_fresh(world)
    check_equal(result.decision, ha.AttemptDecision.fresh, "fresh decision")
    check_equal(result.disposition, "committed", "fresh disposition")
    check_equal(result.entity_seq, 1, "fresh entity seq 1")
    check(result.may_execute, "fresh may execute")
    check_equal(connection.commits, 1, "fresh one commit")
    check_equal(connection.rollbacks, 0, "fresh zero rollbacks")
    check_equal(len(connection.executed), 2, "fresh append + effect recheck")
    check(
        connection.executed[0][0] == ha.APPEND_SQL,
        "fresh first statement is harness_event_append",
    )
    check(
        connection.executed[1][0] == ha.EFFECT_CLAIM_SQL,
        "fresh recheck is a same-transaction effect read",
    )
    check(not connection.closed, "fresh keeps the connection")

    explicit, explicit_connection = _admit_fresh(
        world,
        row=world.effect_row(claim_owner="claim-owner-token"),
        claim_owner="claim-owner-token",
    )
    check_equal(explicit.decision, ha.AttemptDecision.fresh, "fresh with token owner")
    check_equal(explicit_connection.commits, 1, "fresh token owner commit")
    check_equal(
        explicit.effect_state["claim_owner"], "claim-owner-token",
        "fresh effect state owner",
    )


def check_admit_committed_rejects(world: World) -> None:
    terminal, connection = _admit_fresh(
        world, row=world.effect_row(status="succeeded"),
    )
    check_equal(terminal.decision, ha.AttemptDecision.refused, "terminal effect refused")
    check_equal(terminal.reason, ha.REASON_EFFECT_TERMINAL, "terminal effect reason")
    check_equal(connection.commits, 0, "terminal effect zero commits")
    check_equal(connection.rollbacks, 1, "terminal effect rolls prepared back")
    check(not terminal.may_execute, "terminal effect cannot execute")

    ready, ready_connection = _admit_fresh(world, row=world.effect_row(status="ready"))
    check_equal(ready.decision, ha.AttemptDecision.refused, "ready effect refused")
    check_equal(ready.reason, ha.REASON_STATE_CONFLICT, "ready effect reason")
    check_equal(ready_connection.rollbacks, 1, "ready effect rollback")

    stale, stale_connection = _admit_fresh(
        world, row=world.effect_row(attempt=2, fence=2),
    )
    check_equal(stale.decision, ha.AttemptDecision.stale, "effect token mismatch stale")
    check_equal(stale.reason, ha.REASON_STALE_CLAIM, "stale reason")
    check_equal(stale_connection.rollbacks, 1, "stale rollback")

    owner, owner_connection = _admit_fresh(
        world,
        row=world.effect_row(
            claim_owner="someone-else", session_user="v29c_test_runtime",
        ),
    )
    check_equal(owner.decision, ha.AttemptDecision.stale, "owner mismatch stale")
    check_equal(owner.reason, ha.REASON_STALE_CLAIM, "owner mismatch reason")
    check_equal(owner_connection.rollbacks, 1, "owner mismatch rollback")

    bad_seq_connection = _FakeConnection(
        [(_committed(seq=2),), world.effect_row()],
    )
    bad_seq = ha.SqlAttemptAdmission(bad_seq_connection).admit(
        world.record, world.prepared,
    )
    check_equal(bad_seq.decision, ha.AttemptDecision.integrity_error, "seq 2 integrity")
    check_equal(bad_seq.reason, ha.REASON_INTEGRITY_ERROR, "seq 2 reason")
    check_equal(bad_seq_connection.rollbacks, 1, "seq 2 rollback")

    missing_connection = _FakeConnection([(_committed(),), None])
    missing = ha.SqlAttemptAdmission(missing_connection).admit(
        world.record, world.prepared,
    )
    check_equal(missing.decision, ha.AttemptDecision.refused, "missing effect refused")
    check_equal(missing.reason, ha.REASON_STATE_CONFLICT, "missing effect reason")


def check_admit_replay(world: World) -> None:
    folds = [
        ({"execution_state": "prepared", "last_entity_seq": 1},
         ha.AttemptDecision.pending, ha.REASON_ATTEMPT_PENDING),
        ({"execution_state": "dispatched", "last_entity_seq": 2},
         ha.AttemptDecision.unknown, ha.REASON_ATTEMPT_UNKNOWN),
        ({"execution_state": "completed", "outcome": "succeeded",
          "last_entity_seq": 3},
         ha.AttemptDecision.replay, ha.REASON_SETTLED),
        ({"execution_state": "unknown", "outcome": "unknown",
          "last_entity_seq": 3},
         ha.AttemptDecision.unknown, ha.REASON_ATTEMPT_UNKNOWN),
        ({"integrity_error": True, "reason": "cross_identity"},
         ha.AttemptDecision.integrity_error, ha.REASON_INTEGRITY_ERROR),
    ]
    for fold, decision, reason in folds:
        connection = _FakeConnection([
            (_append_response("replay", entity_seq=1, global_seq=21, event_id=_uuid()),),
            (canonical_json_bytes(fold),),
        ])
        result = ha.SqlAttemptAdmission(connection).admit(
            world.record, world.prepared,
        )
        check_equal(result.decision, decision, f"replay fold {fold!r} decision")
        check_equal(result.reason, reason, f"replay fold {fold!r} reason")
        check_equal(result.disposition, "replay", f"replay fold {fold!r} disposition")
        check_equal(result.fold, fold, f"replay fold {fold!r} payload")
        check_equal(connection.commits, 1, f"replay fold {fold!r} commit")
        check_equal(connection.rollbacks, 0, f"replay fold {fold!r} rollback")
        check_equal(len(connection.executed), 2, f"replay fold {fold!r} statements")
        check(not result.may_execute, f"replay fold {fold!r} cannot execute")


def check_admit_non_committed(world: World) -> None:
    paths = [
        ("conflict", "event_conflict", ha.AttemptDecision.conflict,
         ha.REASON_EVENT_CONFLICT),
        ("stale", "stale_claim", ha.AttemptDecision.stale, ha.REASON_STALE_CLAIM),
        ("refused", "terminal_immutable", ha.AttemptDecision.refused,
         "terminal_immutable"),
        ("refused", "invalid_transition", ha.AttemptDecision.refused,
         "invalid_transition"),
        ("refused", "state_conflict", ha.AttemptDecision.refused, "state_conflict"),
        ("refused", "integrity_error", ha.AttemptDecision.integrity_error,
         ha.REASON_INTEGRITY_ERROR),
    ]
    for disposition, sql_reason, decision, reason in paths:
        connection = _FakeConnection([
            (_append_response(disposition, reason=sql_reason),),
        ])
        result = ha.SqlAttemptAdmission(connection).admit(
            world.record, world.prepared,
        )
        check_equal(result.decision, decision, f"{disposition}/{sql_reason} decision")
        check_equal(result.reason, reason, f"{disposition}/{sql_reason} reason")
        check_equal(connection.commits, 0, f"{disposition}/{sql_reason} zero commits")
        check_equal(connection.rollbacks, 1, f"{disposition}/{sql_reason} rollback")
        check_equal(len(connection.executed), 1, f"{disposition}/{sql_reason} statements")
        check(not result.may_execute, f"{disposition}/{sql_reason} cannot execute")


def check_admit_refusals_without_sql(world: World) -> None:
    def zero_sql(name: str, result: ha.AdmissionResult, connection: _FakeConnection) -> None:
        check_equal(len(connection.executed), 0, f"{name} zero SQL")
        check_equal(connection.commits, 0, f"{name} zero commits")
        check_equal(connection.rollbacks, 0, f"{name} zero rollbacks")

    connection = _FakeConnection([])
    pre = ha.SqlAttemptAdmission(connection).admit(
        world.record, world.prepared, pre_boundary_not_sent=True,
    )
    check_equal(pre.decision, ha.AttemptDecision.refused, "pre-boundary decision")
    check_equal(pre.reason, ha.REASON_PRE_BOUNDARY_NOT_SENT, "pre-boundary reason")
    check(pre.pre_boundary_not_sent, "pre-boundary flag")
    check(not pre.may_execute, "pre-boundary cannot execute")
    zero_sql("pre-boundary", pre, connection)
    check(not connection.closed, "pre-boundary keeps the connection")

    flagged = dict(world.record, pre_boundary_not_sent=True)
    connection = _FakeConnection([])
    pre = ha.SqlAttemptAdmission(connection).admit(flagged, world.prepared)
    check_equal(pre.reason, ha.REASON_PRE_BOUNDARY_NOT_SENT, "record pre-boundary")
    zero_sql("record pre-boundary", pre, connection)

    override = dict(world.record, harness_attempt_id=_uuid())
    connection = _FakeConnection([])
    conflict = ha.SqlAttemptAdmission(connection).admit(override, world.prepared)
    check_equal(conflict.decision, ha.AttemptDecision.refused,
                "caller override decision")
    check_equal(conflict.reason, ha.REASON_ATTEMPT_CONFLICT, "caller override reason")
    zero_sql("caller override", conflict, connection)

    connection = _FakeConnection([])
    missing_epoch = ha.SqlAttemptAdmission(connection).admit(
        {key: value for key, value in world.record.items() if key != "episode_epoch"},
        world.prepared,
    )
    check_equal(missing_epoch.reason, ha.REASON_MISSING_EPISODE_EPOCH,
                "missing epoch reason")
    zero_sql("missing epoch", missing_epoch, connection)

    connection = _FakeConnection([])
    observe = ha.SqlAttemptAdmission(connection).admit(
        dict(world.record, request_kind="observe"), world.prepared,
    )
    check_equal(observe.reason, ha.REASON_OPERATION_NOT_ALLOWED,
                "non-dispatch reason")
    zero_sql("non-dispatch", observe, connection)

    connection = _FakeConnection([])
    mismatch = ha.SqlAttemptAdmission(connection).admit(
        world.record, b"not the prepared request",
    )
    check_equal(mismatch.reason, ha.REASON_INVALID_REQUEST, "prepared mismatch reason")
    zero_sql("prepared mismatch", mismatch, connection)

    connection = _FakeConnection([])
    connection.status = 2  # INTRANS
    not_idle = ha.SqlAttemptAdmission(connection).admit(
        world.record, world.prepared,
    )
    check_equal(not_idle.reason, ha.REASON_ADMISSION_NOT_IDLE, "not idle reason")
    zero_sql("not idle", not_idle, connection)
    check(not connection.closed, "not idle keeps the connection")


def check_fail_closed(world: World) -> None:
    failing = _FakeConnection([RuntimeError("boom")])
    admission = ha.SqlAttemptAdmission(failing)
    result = admission.admit(world.record, world.prepared)
    check_equal(result.decision, ha.AttemptDecision.refused, "exception decision")
    check_equal(result.reason, ha.REASON_ADMISSION_ERROR, "exception reason")
    check_equal(len(failing.executed), 1, "exception one statement")
    check_equal(failing.commits, 0, "exception zero commits")
    check(failing.closed, "exception closes the connection")
    check(admission.discarded, "exception marks the admission discarded")
    again = admission.admit(world.record, world.prepared)
    check_equal(again.reason, ha.REASON_ADMISSION_ERROR, "discarded refuses")
    check_equal(len(failing.executed), 1, "discarded does not retry")

    failing_commit = _FakeConnection(
        [(_committed(),), world.effect_row()], fail_commit=True,
    )
    admission = ha.SqlAttemptAdmission(failing_commit)
    unknown = admission.admit(world.record, world.prepared)
    check_equal(unknown.decision, ha.AttemptDecision.refused, "commit unknown decision")
    check_equal(unknown.reason, ha.REASON_COMMIT_UNKNOWN, "commit unknown reason")
    check(failing_commit.closed, "commit unknown closes the connection")
    check_equal(len(failing_commit.executed), 2, "commit unknown no retry")

    malformed = _FakeConnection([(b'{"v":1}',)])
    result = ha.SqlAttemptAdmission(malformed).admit(world.record, world.prepared)
    check_equal(result.reason, ha.REASON_ADMISSION_ERROR, "malformed response refused")
    check(malformed.closed, "malformed response closes the connection")

    replay_with_bad_fold = _FakeConnection([
        (_append_response("replay", entity_seq=1),),
        (b"not json",),
    ])
    result = ha.SqlAttemptAdmission(replay_with_bad_fold).admit(
        world.record, world.prepared,
    )
    check_equal(result.reason, ha.REASON_ADMISSION_ERROR, "bad fold refused")
    check(replay_with_bad_fold.closed, "bad fold closes the connection")


def check_refold(world: World) -> None:
    fold = {"execution_state": "prepared", "last_entity_seq": 1}
    connection = _FakeConnection([(canonical_json_bytes(fold),)])
    admission = ha.SqlAttemptAdmission(connection)
    check_equal(admission.refold(world.attempt_id), fold, "refold payload")
    check_equal(connection.commits, 1, "refold commit")
    check_equal(len(connection.executed), 1, "refold one statement")

    failing = _FakeConnection([RuntimeError("fold failed")])
    admission = ha.SqlAttemptAdmission(failing)
    try:
        admission.refold(world.attempt_id)
    except ha.HarnessAttemptError as exc:
        check_equal(exc.reason, ha.REASON_ADMISSION_ERROR, "refold failure reason")
    else:
        check(False, "refold failure raises")
    check(failing.closed, "refold failure closes the connection")
    try:
        admission.refold(world.attempt_id)
    except ha.HarnessAttemptError as exc:
        check_equal(exc.reason, ha.REASON_ADMISSION_ERROR, "discarded refold reason")
    else:
        check(False, "discarded refold raises")


# ---------------------------------------------------------------------------
# committed outcome (D5)
# ---------------------------------------------------------------------------


def _outcome(*, status: str = "ok", value: dict | None = None) -> dict:
    result: dict = {"status": status, "output": {"value": value or {"n": 1}},
                    "usage": None}
    return {
        "v": 1,
        "class": "success",
        "claim": {"attempt": 1, "fence": 1, "owner": "v29c_test_runtime"},
        "body": {"kind": "tool_call", "result": result},
    }


def _failed_outcome(code: str = "invalid_response") -> dict:
    result = {"status": "error", "output": {"error": {"code": code}}, "usage": None}
    return {
        "v": 1,
        "class": "failure",
        "claim": {"attempt": 1, "fence": 1, "owner": "v29c_test_runtime"},
        "body": {"kind": "tool_call", "result": result},
    }


def _outcome_digest(outcome: dict) -> str:
    return hashlib.sha256(canonical_json_bytes(outcome)).hexdigest()


def _effect_outcome_row(
    world: World,
    outcome: dict | None,
    *,
    status: str = "succeeded",
    attempt: int | None = None,
    fence: int | None = None,
    outcome_digest: str | None = None,
) -> tuple:
    digest = outcome_digest
    if digest is None and outcome is not None:
        digest = _outcome_digest(outcome)
    return (
        status,
        world.attempt if attempt is None else attempt,
        world.fence if fence is None else fence,
        outcome,
        digest,
    )


def _terminal_payload(
    outcome: dict,
    *,
    terminal_outcome: str = "succeeded",
    output_digest: str | None = None,
    receipt_digest: str | None = None,
    reason_code: str | None = None,
    step_execution_id: str | None = None,
) -> dict:
    payload: dict = {"outcome": terminal_outcome, "audit_only": False}
    if terminal_outcome == "succeeded":
        payload["output_digest"] = (
            hp.output_digest(canonical_json_bytes(dict(outcome["body"]["result"])))
            if output_digest is None else output_digest
        )
    else:
        payload["reason_code"] = reason_code or "invalid_response"
    if receipt_digest is not None:
        payload["receipt_digest"] = receipt_digest
    if step_execution_id is not None:
        payload["step_execution_id"] = step_execution_id
    return payload


def _read_outcome(world: World, row, payload) -> tuple[ha.CommittedOutcome | None, _FakeConnection, ha.SqlAttemptAdmission]:
    connection = _FakeConnection([row])
    admission = ha.SqlAttemptAdmission(connection)
    value = admission.read_committed_outcome(
        world.effect_id, world.attempt, world.fence, payload,
    )
    return value, connection, admission


def check_committed_outcome(world: World) -> None:
    outcome = _outcome(value={"n": 7})
    digest = _outcome_digest(outcome)
    step = _uuid()
    payload = _terminal_payload(
        outcome, receipt_digest=digest, step_execution_id=step,
    )
    value, connection, admission = _read_outcome(
        world, _effect_outcome_row(world, outcome), payload,
    )
    check(value is not None, "canonical outcome available")
    if value is not None:
        check_equal(value.value, {"status": "ok", "output": {"value": {"n": 7}},
                                  "usage": None}, "canonical outcome value")
        check_equal(value.output_digest, payload["output_digest"],
                    "canonical output digest binding")
        check_equal(value.receipt_digest, digest, "canonical receipt digest")
        check_equal(value.outcome_digest, digest, "canonical outcome digest")
        check_equal(value.step_execution_id, step, "canonical step execution id")
        check_equal(value.effect_status, "succeeded", "canonical effect status")
    check_equal(admission.rejection_reason, None, "canonical no rejection")
    check_equal(connection.commits, 1, "canonical read commit")

    # Output digest mismatch: the guest output was not this canonical JSON.
    bad_output = _terminal_payload(outcome, output_digest=D5)
    value, _connection, admission = _read_outcome(
        world, _effect_outcome_row(world, outcome), bad_output,
    )
    check(value is None, "non-canonical output unavailable")
    check_equal(admission.rejection_reason, ha.REASON_REPLAY_UNAVAILABLE,
                "non-canonical rejection reason")
    check_equal(admission.rejection_detail, "output_digest_mismatch",
                "non-canonical rejection detail")

    missing_output = dict(payload)
    missing_output.pop("output_digest")
    value, _connection, admission = _read_outcome(
        world, _effect_outcome_row(world, outcome), missing_output,
    )
    check(value is None, "missing output digest unavailable")
    check_equal(admission.rejection_detail, "output_digest_missing",
                "missing output digest detail")

    bad_receipt = dict(payload, receipt_digest=D5)
    value, _connection, admission = _read_outcome(
        world, _effect_outcome_row(world, outcome), bad_receipt,
    )
    check(value is None, "receipt digest mismatch unavailable")
    check_equal(admission.rejection_detail, "receipt_digest_mismatch",
                "receipt digest mismatch detail")

    value, _connection, admission = _read_outcome(
        world,
        _effect_outcome_row(world, outcome, status="failed"),
        payload,
    )
    check(value is None, "status mismatch unavailable")
    check_equal(admission.rejection_detail, "effect_status_mismatch",
                "status mismatch detail")

    value, _connection, admission = _read_outcome(
        world,
        _effect_outcome_row(world, outcome, attempt=2, fence=2),
        payload,
    )
    check(value is None, "authorization mismatch unavailable")
    check_equal(admission.rejection_detail, "authorization_mismatch",
                "authorization mismatch detail")

    value, _connection, admission = _read_outcome(
        world,
        _effect_outcome_row(world, outcome, outcome_digest=D5),
        payload,
    )
    check(value is None, "outcome digest mismatch unavailable")
    check_equal(admission.rejection_detail, "outcome_digest_mismatch",
                "outcome digest mismatch detail")

    value, _connection, admission = _read_outcome(
        world, _effect_outcome_row(world, None, outcome_digest=None), payload,
    )
    check(value is None, "missing outcome unavailable")
    check_equal(admission.rejection_detail, "outcome_missing",
                "missing outcome detail")

    no_result = {"v": 1, "class": "success", "claim": {},
                 "body": {"kind": "tool_call"}}
    value, _connection, admission = _read_outcome(
        world,
        _effect_outcome_row(world, no_result),
        _terminal_payload(outcome),
    )
    check(value is None, "missing result unavailable")
    check_equal(admission.rejection_detail, "result_unavailable",
                "missing result detail")

    failed = _failed_outcome("invalid_response")
    failed_payload = _terminal_payload(
        failed, terminal_outcome="failed", reason_code="invalid_response",
        receipt_digest=_outcome_digest(failed),
    )
    value, _connection, admission = _read_outcome(
        world,
        _effect_outcome_row(world, failed, status="failed"),
        failed_payload,
    )
    check(value is not None, "failed outcome available")
    if value is not None:
        check_equal(value.error_code, "invalid_response", "failed error code")
        check_equal(value.value, None, "failed value is not synthesized")
        check_equal(value.effect_status, "failed", "failed status")
    check_equal(admission.rejection_detail, None, "failed no rejection")

    mismatch_payload = _terminal_payload(
        failed, terminal_outcome="failed", reason_code="guest_trap",
    )
    value, _connection, admission = _read_outcome(
        world,
        _effect_outcome_row(world, failed, status="failed"),
        mismatch_payload,
    )
    check(value is None, "failed reason mismatch unavailable")
    check_equal(admission.rejection_detail, "reason_code_mismatch",
                "failed reason mismatch detail")

    not_sent_payload = _terminal_payload(
        outcome, terminal_outcome="not_sent", reason_code="execution_interrupted",
    )
    value, _connection, admission = _read_outcome(
        world, _effect_outcome_row(world, None, status="not_sent",
                                   outcome_digest=None),
        not_sent_payload,
    )
    check(value is not None, "not_sent outcome available")
    if value is not None:
        check_equal(value.value, None, "not_sent value is not synthesized")
        check_equal(value.effect_status, "not_sent", "not_sent status")

    value, _connection, admission = _read_outcome(
        world, _effect_outcome_row(world, outcome, status="not_sent"),
        not_sent_payload,
    )
    check(value is None, "not_sent with outcome unavailable")
    check_equal(admission.rejection_detail, "unexpected_outcome",
                "not_sent with outcome detail")

    value, _connection, admission = _read_outcome(world, None, payload)
    check(value is None, "missing effect unavailable")
    check_equal(admission.rejection_detail, "effect_missing",
                "missing effect detail")

    connection = _FakeConnection([])
    admission = ha.SqlAttemptAdmission(connection)
    value = admission.read_committed_outcome(
        world.effect_id, world.attempt, world.fence, None,
    )
    check(value is None, "missing terminal payload unavailable")
    check_equal(admission.rejection_detail, "terminal_payload_invalid",
                "missing terminal payload detail")
    check_equal(len(connection.executed), 0, "missing terminal payload zero SQL")

    bad_terminal = dict(payload, outcome="unknown")
    value, _connection, admission = _read_outcome(
        world, _effect_outcome_row(world, outcome), bad_terminal,
    )
    check(value is None, "invalid terminal outcome unavailable")
    check_equal(admission.rejection_detail, "terminal_outcome_invalid",
                "invalid terminal outcome detail")


# ---------------------------------------------------------------------------
# static non-execution evidence
# ---------------------------------------------------------------------------


def check_no_execution(world: World) -> None:
    import ast  # noqa: PLC0415 - static evidence helper

    module = ast.parse(Path(ha.__file__).read_text(encoding="utf-8"))
    imported: set[str] = set()
    attributes: set[str] = set()
    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
        elif isinstance(node, ast.Attribute):
            attributes.add(node.attr)
    for forbidden in ("v29.runtime.harness_gateway", "v29.runtime.gateway",
                      "v29.runtime.worker", "v29.wasm", "v29.exec"):
        check(
            all(forbidden not in name for name in imported),
            f"runtime module does not import {forbidden}",
        )
    for forbidden in ("execute_step", "invoke", "G5Invoker"):
        check(forbidden not in attributes, f"runtime module never calls {forbidden}")
    admission = ha.SqlAttemptAdmission(_FakeConnection([]))
    for forbidden in ("invoke", "execute", "invoker"):
        check(
            not hasattr(admission, forbidden),
            f"admission has no {forbidden} capability",
        )
    result, connection = _admit_fresh(world)
    check(result.may_execute, "fresh is the only executable decision")
    for decision in ha.AttemptDecision:
        if decision is ha.AttemptDecision.fresh:
            continue
        check(
            not ha.AdmissionResult(decision=decision, reason=None).may_execute,
            f"{decision.value} cannot execute",
        )
    check_equal(len(connection.executed), 2, "fresh admission touches two statements")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main() -> int:
    world = World()
    check_closed_set()
    check_disposition_map()
    check_classify_fold()
    check_identity(world)
    check_prepared_agreement(world)
    check_admit_fresh(world)
    check_admit_committed_rejects(world)
    check_admit_replay(world)
    check_admit_non_committed(world)
    check_admit_refusals_without_sql(world)
    check_fail_closed(world)
    check_refold(world)
    check_committed_outcome(world)
    check_no_execution(world)
    if FAILS:
        print(f"[failed] v29 g5h r1-01 attempt admission unit; cases={CASES}; fails={FAILS}")
        return 1
    print(f"[passed] v29 g5h r1-01 attempt admission unit; cases={CASES}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException:
        traceback.print_exc()
        print(f"[failed] v29 g5h r1-01 attempt admission unit; cases={CASES}")
        raise SystemExit(1)
