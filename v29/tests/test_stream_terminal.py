#!/usr/bin/env python3
"""V29 G8-S S5 gate: terminal seal wired into real terminal transitions.

This gate covers only the S5 slice: migration step 30
(``runs_terminal_stream_seal`` + the frozen step-17 ``seal_run_stream`` helper)
on top of the real ``g8s-next`` chain.  It does not claim the R2 byte store or
the sink (S6); the exact chunk bytes in this file are held by the test and only
their ``payload_ref`` ever reaches the database.

What is proven
--------------

* the ``g8s-next`` chain (``g5h`` + step 29 + step 30) applies and replays, and
  the live catalog holds exactly one status-only seal trigger plus one
  executor-owned SECURITY DEFINER trigger function whose only executable path is
  the trigger;
* every declared terminal write path is enumerated statically and proven to
  contain no legitimate chunk write after the status update: the frozen kernel's
  ``run_seal`` delta (step 7) and the runtime ``session_refresh_run`` (step 9)
  are the only two terminal status writers in the profile, and neither names the
  step-17/29 append seams;
* all four frozen terminal statuses are reached through their managed paths --
  ``terminal_success`` and ``terminal_failure`` through a real model settlement
  in ``advance``, ``terminal_cancelled`` through a real cancel intent followed
  by ``session_refresh_run``, and ``terminal_blocked`` through an unknown model
  effect plus a real operator debt resolution -- and each terminal commit also
  closes the stream, writes exactly one ``run_stream_closed`` marker and freezes
  the terminal high watermark in the same transaction;
* a cancel intent does not seal early, ``blocked_unknown`` never seals, a
  repeated terminal write adds no second marker, an old run without a stream
  incarnation stays sealed-free and valid, appends after the seal are refused
  without advancing the producer or adding an entry (terminal-first), an append
  before the terminal keeps its sequence below the marker (append-first), a late
  audit-only event row changes no stream fact, and the seal becomes visible in
  the same commit as the terminal status (two-connection proof);
* loader/operator/readonly/PUBLIC cannot execute the seal helper or the trigger
  function, cannot call a trigger function directly, and cannot write the stream
  authority tables.

Exit 0 on success.  Run as ``uv run --frozen python v29/tests/test_stream_terminal.py``.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import re
import sys
import uuid
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import cordis_b5_fixture as fx  # noqa: E402
import v29.migrations as migrations  # noqa: E402
import test_stream_model_append as mt  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.cordis.stream_writer import ModelTextWriter  # noqa: E402
from v29.runtime.session import SessionAPI  # noqa: E402
from v29.streams import contracts as wire  # noqa: E402
from v29.streams import producer as producer_mod  # noqa: E402

CASES = 0
PROFILE = "g8s-next"
EXPECTED_PROFILE = tuple(sorted(set(migrations.G5H_REQUIRED_VERSIONS) | {29, 30, 32, 33}))
TERMINAL = frozenset(
    {"terminal_success", "terminal_failure", "terminal_cancelled", "terminal_blocked"}
)
MARKER_KIND = "run_stream_closed"
EVENT_KIND = "model_text_chunk/v1"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _expect_config_error(label: str, token: str, fn) -> None:
    try:
        fn()
    except migrations.MigrationConfigurationError as exc:
        check(token in str(exc), f"{label}: expected token {token!r}, got {exc}")
    else:
        raise AssertionError(label + " was not rejected")


def _expect_guard_error(label: str, fn) -> None:
    try:
        fn()
    except migrations.MigrationApplyError as exc:
        check(exc.reason == "guard_artifact_invalid", f"{label}: guard reason {exc.reason}")
    else:
        raise AssertionError(label + " was not rejected")


# ---------------------------------------------------------------------------
# Static contract: registration, profile, guard pin
# ---------------------------------------------------------------------------


def check_static() -> None:
    entry = migrations.MIGRATION_CATALOG[30]
    check(entry.step_name == "0030_cordis_terminal_seal", "version 30 step name")
    check(entry.domain == "cordis", "version 30 domain is cordis")
    check(entry.depends_on == (7, 9, 17, 22), "version 30 depends on 7, 9, 17 and 22")
    check(entry.schema_filenames == ("schema_v12_terminal_seal.sql",), "version 30 schema filename")
    check(entry.sparse is True, "version 30 is sparse")
    check(entry.deferred is False, "version 30 is executable")
    check(entry.g1_required is False, "version 30 is not a G1 requirement")
    check(max(migrations.MIGRATION_CATALOG) == 34, "catalog max is 34")
    check(max(migrations.MIGRATION_CATALOG) + 1 not in migrations.MIGRATION_CATALOG, "probe 35 is not registered")
    check(max(migrations.MIGRATION_CATALOG) + 1 == 35, "unknown probe is max(catalog)+1 == 35")
    check(migrations.MIGRATION_CATALOG[6].deferred is True, "version 6 stays deferred")

    check(migrations.G8S_NEXT_REQUIRED_VERSIONS == EXPECTED_PROFILE, "g8s-next is g5h plus 29, 30, 32 and 33")
    check(
        migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS[PROFILE] == EXPECTED_PROFILE,
        "g8s-next required profile exact",
    )
    check(
        migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS[PROFILE] == frozenset(EXPECTED_PROFILE),
        "g8s-next allowed profile exact",
    )
    check(
        set(migrations.G8S_NEXT_REQUIRED_VERSIONS) - set(migrations.G5H_REQUIRED_VERSIONS) == {29, 30, 32, 33},
        "g8s-next differs from g5h by exactly versions 29, 30, 32 and 33",
    )
    # Historical profiles keep their exact sets and never gain 29 or 30.
    for name in ("g8s", "g5h", "g7", "g5", "g4r"):
        versions = migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS[name]
        check(29 not in versions and 30 not in versions, f"{name} does not gain version 29 or 30")
    check(
        migrations.G8S_REQUIRED_VERSIONS == tuple(sorted(set(migrations.G5_REQUIRED_VERSIONS) | {17})),
        "g8s set unchanged",
    )
    check(
        migrations.G5H_REQUIRED_VERSIONS
        == tuple(sorted(set(migrations.G8S_REQUIRED_VERSIONS) | {18, 19, 20, 21, 22, 23, 24})),
        "g5h set unchanged",
    )
    check(migrations.G7_REQUIRED_VERSIONS == tuple(sorted(set(migrations.G5H_REQUIRED_VERSIONS) | {26, 27, 28})), "g7 set unchanged")

    from v29.cordis.migrations import MIGRATION_STEPS  # noqa: E402

    cordis = {step.version: step for step in MIGRATION_STEPS}
    check(30 in cordis, "cordis registrar declares version 30")
    check(cordis[30].step_name == "0030_cordis_terminal_seal", "cordis registrar step name")
    check(cordis[30].schema_filename == "schema_v12_terminal_seal.sql", "cordis registrar schema file")
    check(cordis[30].domain == "cordis", "cordis registrar domain")
    check(cordis[30].depends_on == (7, 9, 17, 22), "cordis registrar dependencies")

    registry = migrations._load_step_registry(profile=PROFILE)
    check(tuple(sorted(registry.steps)) == EXPECTED_PROFILE, "g8s-next loads exactly the g5h chain plus 29, 30, 32 and 33")
    check(registry.steps[30].name == "0030_cordis_terminal_seal", "g8s-next loads step 30")
    check(registry.steps[30].digest == migrations.G8S_TERMINAL_SEAL_STEP_SHA256, "step 30 digest pin")
    check(len(registry.steps[30].buffer) == migrations.G8S_TERMINAL_SEAL_STEP_BYTES, "step 30 byte pin")
    migrations._validate_terminal_seal_guarded_step(registry.steps[30])
    check(True, "real step 30 passes the terminal-seal guard")
    migrations._check_profile_registration(PROFILE, set(EXPECTED_PROFILE))
    check(True, "g8s-next profile registration accepts the complete chain")
    for missing in (7, 9, 17, 22, 29, 30):
        _expect_config_error(
            f"g8s-next rejects a chain missing {missing}",
            str(missing),
            lambda missing=missing: migrations._check_profile_registration(
                PROFILE, set(EXPECTED_PROFILE) - {missing}
            ),
        )
    _expect_config_error(
        "g8s-next rejects the reserved-hole version 6",
        "reserved-hole",
        lambda: migrations._check_profile_registration(PROFILE, set(EXPECTED_PROFILE) | {6}),
    )

    # The guard is a fixed byte pin: a tampered step can never be admitted, and
    # the required-token list is what makes a "triggerless" variant impossible.
    real = registry.steps[30]
    for label, mutated in (
        ("dropped trigger", real.buffer.replace("CREATE TRIGGER runs_terminal_stream_seal", "CREATE TRIGGER dropped")),
        ("added advisory", real.buffer.replace("  PERFORM v29_cordis.seal_run_stream(NEW.run_id);",
                                               "  PERFORM pg_advisory_xact_lock(24,1);\n  PERFORM v29_cordis.seal_run_stream(NEW.run_id);")),
        ("added grant", real.buffer.replace("REVOKE ALL ON FUNCTION v29_cordis.run_stream_terminal_seal() FROM PUBLIC;",
                                            "REVOKE ALL ON FUNCTION v29_cordis.run_stream_terminal_seal() FROM PUBLIC;\nGRANT EXECUTE ON FUNCTION v29_cordis.run_stream_terminal_seal() TO v29_runtime;")),
        ("added table", real.buffer + "\nCREATE TABLE v29_cordis.terminal_seal_should_not_exist (id integer);\n"),
    ):
        tampered = dataclasses.replace(real, buffer=mutated, digest=migrations._sha256_text(mutated))
        _expect_guard_error(f"guard rejects {label}", lambda tampered=tampered: migrations._validate_terminal_seal_guarded_step(tampered))
    _expect_guard_error(
        "guard rejects a wrong version",
        lambda: migrations._validate_terminal_seal_guarded_step(dataclasses.replace(real, version=32)),
    )

    sql = real.buffer
    check(sql.count("CREATE TRIGGER ") == 1, "step 30 creates exactly one trigger")
    check(sql.count("CREATE FUNCTION ") == 1, "step 30 creates exactly one function")
    check("AFTER UPDATE OF status ON v29_cordis.runs" in sql, "step 30 is a status-only AFTER trigger")
    check("FOR EACH ROW" in sql, "step 30 is a row trigger")
    check("WHEN (NEW.status IN ('terminal_success','terminal_failure'," in sql, "step 30 WHEN names the terminal statuses")
    check("AND OLD.status IS DISTINCT FROM NEW.status)" in sql, "step 30 fires only on a status change")
    check("'blocked_unknown'" not in sql, "step 30 never seals blocked_unknown")
    for status in TERMINAL:
        check("'" + status + "'" in sql, f"step 30 names {status}")
    check("SECURITY DEFINER" in sql, "step 30 trigger function is SECURITY DEFINER")
    check("SET search_path=pg_catalog,v29_cordis,pg_temp" in sql, "step 30 search_path is fixed")
    check("ALTER FUNCTION v29_cordis.run_stream_terminal_seal() OWNER TO v29_cordis_executor" in sql, "step 30 is executor-owned")
    check("REVOKE ALL ON FUNCTION v29_cordis.run_stream_terminal_seal() FROM PUBLIC" in sql, "step 30 revokes PUBLIC")
    check("GRANT " not in sql, "step 30 adds no grant")
    check("pg_advisory_xact_lock(24,1);" not in sql, "step 30 never takes the advisory lock")
    check(sql.count("PERFORM v29_cordis.seal_run_stream(NEW.run_id)") == 1, "step 30 seals exactly the updated run")
    check("INSERT INTO" not in sql and "UPDATE v29_cordis." not in sql, "step 30 writes no row itself")
    check("CREATE TABLE" not in sql and "ALTER TABLE" not in sql, "step 30 changes no table")
    check(
        migrations.G8S_TERMINAL_SEAL_FUNCTION == "v29_cordis.run_stream_terminal_seal()"
        and migrations.G8S_TERMINAL_SEAL_TRIGGER == "runs_terminal_stream_seal",
        "seal catalog identities are the frozen ones",
    )
    check(
        tuple(migrations.G8S_TERMINAL_SEAL_TERMINAL_STATUSES) == (
            "terminal_success",
            "terminal_failure",
            "terminal_cancelled",
            "terminal_blocked",
        ),
        "seal status set is exactly the four frozen statuses",
    )


# ---------------------------------------------------------------------------
# Static enumeration of every terminal status write path in the profile
# ---------------------------------------------------------------------------


def check_terminal_write_paths() -> None:
    """Prove the complete terminal-write inventory and its chunk-free shape.

    The profile's own SQL buffers are scanned, so a future step that adds another
    terminal status writer (or makes one write a stream entry) fails this gate
    instead of silently escaping the seal.
    """

    registry = migrations._load_step_registry(profile=PROFILE)
    run_update_versions: dict[int, list[str]] = {}
    for version, step in registry.steps.items():
        for match in re.finditer(r"UPDATE\s+v29_cordis\.runs\b", step.buffer, re.IGNORECASE):
            stop = step.buffer.find(";", match.start())
            snippet = step.buffer[match.start(): stop if stop != -1 else len(step.buffer)]
            run_update_versions.setdefault(version, []).append(snippet)
    check(
        sorted(run_update_versions) == [7, 9, 13],
        f"run updates come only from the kernel, runtime and successor step, saw {sorted(run_update_versions)}",
    )
    check(len(run_update_versions[7]) == 3, "kernel advance has exactly three run updates")
    check(len(run_update_versions[9]) == 6, "runtime has exactly six run updates")
    check(len(run_update_versions[13]) == 1, "successor readiness has exactly one run update")
    check(all("status" not in snippet for snippet in run_update_versions[13]),
          "successor readiness writes terminal_digest, never status")
    check("terminal_digest" in run_update_versions[13][0], "successor readiness writes only terminal_digest")

    kernel_terminal = [
        snippet for snippet in run_update_versions[7] if "v_terminal_status" in snippet
    ]
    check(len(kernel_terminal) == 1, "exactly one kernel run update is terminal")
    check("'terminal_success'" in registry.steps[7].buffer and "'terminal_failure'" in registry.steps[7].buffer,
          "kernel run_seal maps final/model_failed to terminal statuses")
    check("v_op='run_seal'" in registry.steps[7].buffer, "kernel terminal write is the run_seal delta operation")

    runtime_terminal = [
        snippet for snippet in run_update_versions[9] if re.search(r"SET\s+status\s*=\s*target\b", snippet)
    ]
    check(len(runtime_terminal) == 1, "exactly one runtime run update is terminal")
    runtime_sql = registry.steps[9].buffer
    check("target := 'terminal_cancelled';" in runtime_sql, "runtime publishes terminal_cancelled")
    check("target := 'terminal_blocked';" in runtime_sql, "runtime publishes terminal_blocked")
    blocked = [snippet for snippet in run_update_versions[9] if "'blocked_unknown'" in snippet]
    check(len(blocked) == 1, "blocked_unknown is written by its own non-terminal update")
    check("ended_at" not in blocked[0], "blocked_unknown keeps the run resumable (no end tombstone)")

    # Neither terminal writer names a chunk append seam, and neither ever writes
    # the stream entry/state authority: the seal is the step-30 trigger's job.
    for version in (7, 9, 13):
        buffer = registry.steps[version].buffer
        for forbidden in ("append_model_text", "run_stream_append", "run_stream_entries",
                          "run_stream_producers", "run_stream_state"):
            check(forbidden not in buffer, f"terminal profile step {version} references {forbidden}")
    check("run_stream_closed" not in registry.steps[7].buffer, "kernel does not mint the marker itself")
    check("run_stream_closed" not in registry.steps[9].buffer, "runtime does not mint the marker itself")

    # The two append seams refuse a sealed stream before advancing the producer
    # or allocating a global sequence, so a marker never admits a later chunk.
    append_sql = registry.steps[29].buffer
    closed_at = append_sql.index("IF v_state.closed THEN")
    check(closed_at < append_sql.index("UPDATE v29_cordis.run_stream_producers"),
          "step 29 checks sealed before advancing the producer")
    check(closed_at < append_sql.index("UPDATE v29_cordis.event_allocator"),
          "step 29 checks sealed before allocating a global sequence")
    bare_append_sql = registry.steps[17].buffer
    bare_closed = bare_append_sql.index("IF v_state.closed THEN")
    check(bare_closed < bare_append_sql.index("UPDATE v29_cordis.run_stream_producers"),
          "step 17 checks sealed before advancing the producer")
    check(bare_closed < bare_append_sql.index("UPDATE v29_cordis.event_allocator"),
          "step 17 checks sealed before allocating a global sequence")

    # Exactly one terminal status trigger exists on runs; the other run triggers
    # are the frozen immutability/graph/runtime ones owned by earlier steps.
    run_triggers: list[tuple[int, str]] = []
    status_triggers: list[tuple[int, str]] = []
    for version, step in registry.steps.items():
        for match in re.finditer(
            r"CREATE\s+(?:CONSTRAINT\s+)?TRIGGER\s+([A-Za-z_][A-Za-z_0-9]*)", step.buffer, re.IGNORECASE
        ):
            name = match.group(1)
            stop = step.buffer.find(";", match.start())
            body = step.buffer[match.start(): stop if stop != -1 else len(step.buffer)]
            if "ON v29_cordis.runs" in body:
                run_triggers.append((version, name))
                if "AFTER UPDATE OF status" in body:
                    status_triggers.append((version, name))
    check(
        sorted(run_triggers) == [(7, "runs_graph"), (7, "runs_immutable"), (9, "runs_g4_runtime"), (30, migrations.G8S_TERMINAL_SEAL_TRIGGER), (33, migrations.G8S_MODEL_TEXT_FINAL_TRIGGER)],
        f"run trigger inventory is the frozen set plus the seal/final triggers, saw {sorted(run_triggers)}",
    )
    check(
        status_triggers == [(30, migrations.G8S_TERMINAL_SEAL_TRIGGER)],
        f"the only status trigger on runs is the seal trigger, saw {status_triggers}",
    )


# ---------------------------------------------------------------------------
# World
# ---------------------------------------------------------------------------


class World:
    def __init__(self, base: Any, operator: Any) -> None:
        self.base = base
        self.cluster = base.cluster
        self.bootstrap = base.bootstrap
        self.loader = base.loader
        self.runtime = base.runtime
        self.operator = operator
        self.runner_fiber = base.runner_fiber
        self.runtime_login = base.runtime_login

    def close(self) -> None:
        if self.operator is not None:
            self.operator.close()
        self.base.close()


def _open_world(cluster: Any) -> World:
    base = mt._open_world(cluster)
    operator_handle = fx.open_login(cluster, "v29_operator")
    return World(base, operator_handle.connection)


# ---------------------------------------------------------------------------
# Read helpers (observer/bootstrap only; they never disturb a writer)
# ---------------------------------------------------------------------------


def _run_row(observer: Any, run_id: str) -> dict[str, Any]:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT status, ended_at, result, cancel_intent FROM v29_cordis.runs WHERE run_id=%s::uuid",
            (run_id,),
        )
        row = cursor.fetchone()
    observer.rollback()
    check(row is not None, "run row exists")
    return {"status": str(row[0]), "ended_at": row[1], "result": row[2], "cancel_intent": row[3]}


def _state(observer: Any, run_id: str) -> dict[str, Any] | None:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT closed, terminal_global_seq, closed_at, principal_id, session_id, binding_generation"
            "  FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid",
            (run_id,),
        )
        row = cursor.fetchone()
    observer.rollback()
    if row is None:
        return None
    return {
        "closed": bool(row[0]),
        "terminal_global_seq": int(row[1]) if row[1] is not None else None,
        "closed_at": row[2],
        "principal_id": row[3],
        "session_id": str(row[4]),
        "binding_generation": int(row[5]),
    }


def _markers(observer: Any, run_id: str) -> tuple[dict[str, Any], ...]:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT global_seq, payload, payload_digest FROM v29_cordis.events"
            " WHERE entity_type='run' AND entity_id=%s::uuid AND event_kind=%s"
            " ORDER BY global_seq",
            (run_id, MARKER_KIND),
        )
        rows = cursor.fetchall()
    observer.rollback()
    return tuple({"global_seq": int(row[0]), "payload": row[1], "digest": row[2]} for row in rows)


def _entry_seqs(observer: Any, run_id: str) -> tuple[int, ...]:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT global_seq FROM v29_cordis.run_stream_entries WHERE run_id=%s::uuid ORDER BY global_seq",
            (run_id,),
        )
        rows = cursor.fetchall()
    observer.rollback()
    return tuple(int(row[0]) for row in rows)


def _producer(observer: Any, run_id: str, producer_id: str) -> dict[str, Any] | None:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT next_seq, last_payload_digest, claim_attempt, claim_fence"
            "  FROM v29_cordis.run_stream_producers WHERE run_id=%s::uuid AND producer_id=%s",
            (run_id, producer_id),
        )
        row = cursor.fetchone()
    observer.rollback()
    if row is None:
        return None
    return {"next_seq": int(row[0]), "digest": row[1], "attempt": row[2], "fence": row[3]}


def _snapshot(observer: Any, run_id: str) -> dict[str, Any]:
    """One same-snapshot view of run status, seal state, marker and entries."""

    with observer.cursor() as cursor:
        cursor.execute(
            """
            SELECT r.status, r.ended_at IS NOT NULL,
                   s.closed, s.terminal_global_seq, s.closed_at,
                   (SELECT count(*) FROM v29_cordis.events e
                     WHERE e.entity_type='run' AND e.entity_id=r.run_id
                       AND e.event_kind=%s),
                   (SELECT count(*) FROM v29_cordis.run_stream_entries x WHERE x.run_id=r.run_id)
              FROM v29_cordis.runs r
              LEFT JOIN v29_cordis.run_stream_state s ON s.run_id=r.run_id
             WHERE r.run_id=%s::uuid
            """,
            (MARKER_KIND, run_id),
        )
        row = cursor.fetchone()
    observer.rollback()
    check(row is not None, "run exists for snapshot")
    return {
        "status": str(row[0]),
        "ended": bool(row[1]),
        "closed": bool(row[2]) if row[2] is not None else False,
        "terminal_global_seq": int(row[3]) if row[3] is not None else None,
        "closed_at": row[4],
        "marker_count": int(row[5]),
        "entry_count": int(row[6]),
    }


def _assert_sealed(snapshot: Mapping[str, Any], state: Mapping[str, Any] | None, markers: tuple[dict[str, Any], ...], label: str) -> None:
    check(snapshot["status"] in TERMINAL, f"{label}: run is terminal")
    check(snapshot["ended"] is True, f"{label}: terminal run carries ended_at")
    check(state is not None, f"{label}: stream state exists")
    check(state["closed"] is True, f"{label}: stream is closed")
    check(state["closed_at"] is not None, f"{label}: closed_at is frozen")
    check(len(markers) == 1, f"{label}: exactly one marker")
    marker = markers[0]
    check(snapshot["marker_count"] == 1, f"{label}: snapshot sees the single marker")
    check(state["terminal_global_seq"] == marker["global_seq"], f"{label}: watermark is the marker")
    check(snapshot["terminal_global_seq"] == marker["global_seq"], f"{label}: snapshot watermark is the marker")
    payload = marker["payload"]
    check(isinstance(payload, Mapping) and sorted(payload) == ["run_id", "terminal_global_seq", "v"], f"{label}: marker payload keys")
    check(payload["v"] == 1 and payload["terminal_global_seq"] == marker["global_seq"], f"{label}: marker payload values")
    check("audit_only" not in payload, f"{label}: marker is not an audit row")
    check(marker["digest"] == hashlib.sha256(_canonical(dict(payload))).hexdigest(), f"{label}: marker digest matches")


# ---------------------------------------------------------------------------
# Writer helpers
# ---------------------------------------------------------------------------


def _settle(world: World, effect_id: str, outcome: Mapping[str, Any], label: str) -> Mapping[str, Any]:
    _raw, response, _request = fx.advance(world.runtime, effect_id, dict(outcome), label=label)
    check(response.get("disposition") in {"committed", "replay"}, f"{label}: advance committed ({response})")
    return response


def _settle_success(world: World, effect_id: str, claim: Mapping[str, Any], text: str = "final answer") -> Mapping[str, Any]:
    outcome = {
        "v": 1,
        "class": "success",
        "claim": dict(claim),
        "body": {
            "kind": "model_call",
            "result": {"text": text, "tool_calls": [], "interaction": None, "final": True, "usage": None},
        },
    }
    return _settle(world, effect_id, outcome, "terminal success settlement")


def _settle_failure(world: World, effect_id: str, claim: Mapping[str, Any]) -> Mapping[str, Any]:
    outcome = {
        "v": 1,
        "class": "failure",
        "claim": dict(claim),
        "body": {"kind": "model_call", "error": {"code": "provider_error"}},
    }
    return _settle(world, effect_id, outcome, "terminal failure settlement")


def _settle_unknown(world: World, effect_id: str, claim: Mapping[str, Any]) -> Mapping[str, Any]:
    outcome = {"v": 1, "class": "unknown", "claim": dict(claim), "body": {"kind": "model_call"}}
    return _settle(world, effect_id, outcome, "unknown settlement")


def _refresh(world: World, run_id: str) -> Mapping[str, Any]:
    with world.runtime.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.session_refresh_run(%s::uuid)", (run_id,))
        response = cursor.fetchone()[0]
    world.runtime.commit()
    check(isinstance(response, Mapping), "refresh returns a mapping")
    return response


def _append(world: World, producer: producer_mod.ModelTextProducer, index: int, data: bytes) -> wire.AppendModelTextResult:
    ref = wire.payload_ref_for_bytes(data)
    return mt._append(world.runtime, producer.request(delta_index=index, payload_ref=ref))


def _cancel(world: World, started: Mapping[str, Any], run_id: str) -> Mapping[str, Any]:
    api = SessionAPI(mt.SqlSessionPort(world.runtime), incarnation_id="g8s-terminal-cancel")
    response = api.cancel(
        session_id=started["session_id"],
        expected_run_id=run_id,
        expected_generation=1,
        request_key=f"g8s-cancel-{uuid.uuid4().hex}",
    )
    check(response.get("ok") is True, f"cancel accepted: {response}")
    check(response.get("disposition") == "committed", "cancel committed")
    return response


def _resolve_debt(world: World, debt_id: str, kind: str, ref: str) -> Mapping[str, Any]:
    request = canonical_json_bytes({
        "schema": "v29-cordis-command-request/v1", "v": 1,
        "principal": "operator", "request_key": "g8s-terminal-" + ref,
        "method": "debt_resolve",
        "payload": {"debt_id": debt_id, "resolution_kind": kind,
                    "resolution_ref": ref, "evidence_ref": "g8s-terminal-evidence"},
    })
    with world.operator.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (request,))
        response = json.loads(bytes(cursor.fetchone()[0]).decode("utf-8"))
    world.operator.commit()
    check(response.get("disposition") in {"committed", "replay"}, f"debt resolution {kind} committed: {response}")
    return response


def _open_debt(observer: Any, run_id: str) -> str:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT debt_id::text FROM v29_cordis.debts WHERE run_id=%s::uuid AND state='open'"
            " ORDER BY created_at LIMIT 1",
            (run_id,),
        )
        row = cursor.fetchone()
    observer.rollback()
    check(row is not None, "unknown model effect created one durable debt")
    return str(row[0])


def _prepared_run(
    world: World, *, ensure_stream: bool = True, claim: bool = True
) -> tuple[dict[str, Any], str, str, dict[str, Any] | None, producer_mod.ModelTextProducer | None]:
    started = mt._start_run(world.base)
    run_id = started["run_id"]
    if ensure_stream:
        mt._ensure_stream(world.runtime, run_id)
    effect_id = mt._ready_model_effect(world.bootstrap, run_id)
    if not claim:
        return started, run_id, effect_id, None, None
    token = mt._claim_effect(world.runtime, effect_id)
    check(token["attempt"] == 1 and token["fence"] == 1, "fresh claim is attempt 1 fence 1")
    producer = producer_mod.ModelTextProducer(
        run_id=run_id,
        effect_id=effect_id,
        claim=wire.ClaimToken.from_mapping(token),
    )
    return started, run_id, effect_id, token, producer


# ---------------------------------------------------------------------------
# Live matrix
# ---------------------------------------------------------------------------


def case_success_append_first(world: World) -> None:
    """Append-first: chunks commit, then the terminal commit seals above them."""

    _started, run_id, effect_id, claim, producer = _prepared_run(world)
    before = _state(world.bootstrap, run_id)
    check(before is not None and before["closed"] is False, "new stream state is open")
    check(_run_row(world.bootstrap, run_id)["status"] == "running", "run starts running")

    first_text = "chunk-one "
    second_text = "第二块 ✓"
    first = _append(world, producer, 1, first_text.encode("utf-8"))
    second = _append(world, producer, 2, second_text.encode("utf-8"))
    check(first.committed and second.committed, "two chunks commit before the terminal")
    check(second.global_seq > first.global_seq, "chunk global_seq increases")
    entries_before = _entry_seqs(world.bootstrap, run_id)
    check(entries_before == (first.global_seq, second.global_seq), "two committed entries before terminal")
    check(_state(world.bootstrap, run_id)["closed"] is False, "append does not seal")

    _settle_success(world, effect_id, claim)
    snapshot = _snapshot(world.bootstrap, run_id)
    state = _state(world.bootstrap, run_id)
    markers = _markers(world.bootstrap, run_id)
    _assert_sealed(snapshot, state, markers, "terminal_success")
    check(snapshot["status"] == "terminal_success", "success terminal status")
    check(markers[0]["global_seq"] > second.global_seq, "marker is allocated above the last chunk")
    check(_entry_seqs(world.bootstrap, run_id) == entries_before, "terminal adds no stream entry")
    check(_producer(world.bootstrap, run_id, producer.producer_id)["next_seq"] == 3, "producer watermark stays at 3")
    check(_run_row(world.bootstrap, run_id)["result"]["reason"] == "final", "success result reason is final")

    # Repeated terminal work is a no-op: no second marker, same watermark.
    _refresh(world, run_id)
    after_repeat = _snapshot(world.bootstrap, run_id)
    check(after_repeat["marker_count"] == 1, "repeat terminal adds no second marker")
    check(_state(world.bootstrap, run_id)["terminal_global_seq"] == markers[0]["global_seq"], "repeat terminal keeps the watermark")

    # A late audit-only event row is allowed in events but changes no stream fact.
    with world.bootstrap.cursor() as cursor:
        cursor.execute("SET ROLE v29_cordis_executor")
        cursor.execute(
            """
            WITH g AS (
              UPDATE v29_cordis.event_allocator SET next_global_seq=next_global_seq+1
               WHERE singleton RETURNING next_global_seq-1 AS global_seq)
            INSERT INTO v29_cordis.events
              (event_id, global_seq, effect_id, entity_type, entity_id, entity_seq,
               event_kind, payload, payload_digest)
            SELECT gen_random_uuid(), g.global_seq, NULL, 'run', %s::uuid,
                   (SELECT coalesce(max(entity_seq),0)+1 FROM v29_cordis.events
                     WHERE entity_type='run' AND entity_id=%s::uuid),
                   'g8s.late_audit',
                   jsonb_build_object('v',1,'audit_only','true'),
                   encode(sha256(convert_to('{"audit_only":"true","v":1}','UTF8')),'hex')
              FROM g
            """,
            (run_id, run_id),
        )
        cursor.execute("RESET ROLE")
    world.bootstrap.commit()
    late = _snapshot(world.bootstrap, run_id)
    check(late["marker_count"] == 1 and late["entry_count"] == 2, "late audit event adds no stream fact")
    check(_state(world.bootstrap, run_id)["terminal_global_seq"] == markers[0]["global_seq"],
          "late audit event keeps the terminal watermark")
    check(_run_row(world.bootstrap, run_id)["status"] == "terminal_success", "late audit event keeps the terminal status")
    rejected = _append(world, producer, 3, b"after-seal")
    check(rejected.sealed, "append after the seal is refused as sealed")
    check(_entry_seqs(world.bootstrap, run_id) == entries_before, "sealed append adds no entry")
    check(_producer(world.bootstrap, run_id, producer.producer_id)["next_seq"] == 3, "sealed append does not advance the producer")


def case_failure(world: World) -> None:
    """terminal_failure seals in the settlement transaction as well."""

    _started, run_id, effect_id, claim, producer = _prepared_run(world)
    chunk = _append(world, producer, 1, b"partial answer")
    check(chunk.committed, "failure run can keep a committed prefix")
    _settle_failure(world, effect_id, claim)
    snapshot = _snapshot(world.bootstrap, run_id)
    markers = _markers(world.bootstrap, run_id)
    _assert_sealed(snapshot, _state(world.bootstrap, run_id), markers, "terminal_failure")
    check(snapshot["status"] == "terminal_failure", "failure terminal status")
    check(_run_row(world.bootstrap, run_id)["result"]["reason"] == "model_failed", "failure reason is model_failed")
    check(markers[0]["global_seq"] > chunk.global_seq, "failure marker sits above the committed prefix")


def case_cancelled(world: World) -> None:
    """Cancel intent does not seal early; the cancel terminal seals."""

    started, run_id, _effect_id, _claim, _producer = _prepared_run(world, claim=False)
    _cancel(world, started, run_id)
    intent_row = _run_row(world.bootstrap, run_id)
    check(intent_row["status"] == "running", "cancel intent keeps the run non-terminal")
    check(intent_row["cancel_intent"] is not None, "cancel intent is recorded")
    open_state = _state(world.bootstrap, run_id)
    check(open_state is not None and open_state["closed"] is False, "cancel intent does not seal")
    check(_markers(world.bootstrap, run_id) == (), "cancel intent mints no marker")

    _refresh(world, run_id)
    snapshot = _snapshot(world.bootstrap, run_id)
    markers = _markers(world.bootstrap, run_id)
    _assert_sealed(snapshot, _state(world.bootstrap, run_id), markers, "terminal_cancelled")
    check(snapshot["status"] == "terminal_cancelled", "cancel terminal status")
    check(_run_row(world.bootstrap, run_id)["result"]["reason"] == "cancelled", "cancel result reason")


def case_blocked_unknown(world: World) -> None:
    """blocked_unknown pauses without a seal; the resolved debt seals blocked."""

    _started, run_id, effect_id, claim, _producer = _prepared_run(world)
    _settle_unknown(world, effect_id, claim)
    _refresh(world, run_id)
    paused = _run_row(world.bootstrap, run_id)
    check(paused["status"] == "blocked_unknown", "unknown effect pauses the run")
    check(paused["ended_at"] is None, "blocked_unknown keeps the run resumable")
    paused_state = _state(world.bootstrap, run_id)
    check(paused_state is not None and paused_state["closed"] is False, "blocked_unknown does not seal")
    check(_markers(world.bootstrap, run_id) == (), "blocked_unknown mints no marker")

    debt_id = _open_debt(world.bootstrap, run_id)
    _resolve_debt(world, debt_id, "accepted_unknown", "accept-" + uuid.uuid4().hex[:8])
    _resolve_debt(world, debt_id, "resolved", "resolve-" + uuid.uuid4().hex[:8])
    refreshed = _refresh(world, run_id)
    check(refreshed.get("status") == "terminal_blocked", f"resolved unknown reaches terminal_blocked: {refreshed}")
    snapshot = _snapshot(world.bootstrap, run_id)
    markers = _markers(world.bootstrap, run_id)
    _assert_sealed(snapshot, _state(world.bootstrap, run_id), markers, "terminal_blocked")
    check(snapshot["status"] == "terminal_blocked", "blocked terminal status")


def case_terminal_first(world: World) -> None:
    """Terminal-first: the seal refuses a later chunk and freezes the watermark."""

    _started, run_id, effect_id, claim, producer = _prepared_run(world)
    first = _append(world, producer, 1, b"first")
    check(first.committed, "seed chunk commits")
    watermark = _producer(world.bootstrap, run_id, producer.producer_id)
    check(watermark["next_seq"] == 2, "seed watermark is 2")
    _settle_success(world, effect_id, claim)
    markers = _markers(world.bootstrap, run_id)
    check(len(markers) == 1, "terminal commit seals first")
    refused = _append(world, producer, 2, b"second")
    check(refused.sealed, "terminal-first append is refused as sealed")
    check(_entry_seqs(world.bootstrap, run_id) == (first.global_seq,), "terminal-first append adds no entry")
    check(_producer(world.bootstrap, run_id, producer.producer_id)["next_seq"] == 2, "terminal-first append keeps the watermark")
    check(_state(world.bootstrap, run_id)["terminal_global_seq"] == markers[0]["global_seq"], "terminal watermark is frozen")


def case_old_run(world: World) -> None:
    """A run without a stream incarnation still terminates and never seals."""

    _started, run_id, effect_id, claim, _producer = _prepared_run(world, ensure_stream=False)
    check(_state(world.bootstrap, run_id) is None, "old run has no stream incarnation")
    _settle_success(world, effect_id, claim)
    row = _run_row(world.bootstrap, run_id)
    check(row["status"] == "terminal_success", "old run still terminates")
    check(_markers(world.bootstrap, run_id) == (), "old run mints no marker")
    check(_state(world.bootstrap, run_id) is None, "old run gains no stream state")


def case_same_transaction_visibility(world: World) -> None:
    """A terminal status and its seal become visible in one commit."""

    started = mt._start_run(world.base)
    run_id = started["run_id"]
    mt._ensure_stream(world.runtime, run_id)
    writer = world.cluster.connect()
    observer = world.cluster.connect()
    try:
        with writer.cursor() as cursor:
            cursor.execute(
                "UPDATE v29_cordis.runs SET status='terminal_success', ended_at=clock_timestamp(),"
                " result='{\"v\":1,\"reason\":\"final\",\"output\":{},\"dropped_tool_calls\":0}'::jsonb"
                " WHERE run_id=%s::uuid",
                (run_id,),
            )
        # Uncommitted: the observer must see neither the status nor the seal.
        pending = _snapshot(observer, run_id)
        check(pending["status"] == "running", "uncommitted terminal status is invisible")
        check(pending["closed"] is False and pending["marker_count"] == 0, "uncommitted seal is invisible")
        writer.commit()
        committed = _snapshot(observer, run_id)
        check(committed["status"] == "terminal_success", "committed terminal status is visible")
        check(committed["closed"] is True and committed["marker_count"] == 1, "committed seal is visible in the same read")
        check(committed["terminal_global_seq"] == _markers(observer, run_id)[0]["global_seq"],
              "committed watermark is the marker")
    finally:
        writer.close()
        observer.close()


def case_unmanaged_and_acl(world: World) -> None:
    """No unmanaged path can publish text or take the seal away from the trigger."""

    started, run_id, effect_id, claim, producer = _prepared_run(world)
    chunk = _append(world, producer, 1, b"managed chunk")
    check(chunk.committed, "managed chunk commits")
    _settle_success(world, effect_id, claim)
    snapshot = _snapshot(world.bootstrap, run_id)
    check(snapshot["closed"] is True, "managed run is sealed")

    # Direct DML on the stream authority is unavailable to every business role.
    for role, connection in (("runtime", world.runtime), ("loader", world.loader), ("operator", world.operator)):
        for statement, params in (
            ("UPDATE v29_cordis.runs SET status='terminal_success' WHERE run_id=%s::uuid", (run_id,)),
            ("INSERT INTO v29_cordis.run_stream_entries (global_seq, run_id, stream_id, producer_id,"
             " producer_seq, kind, payload_ref, payload_digest, byte_length, retention_class)"
             " VALUES (1, %s::uuid, 's', 'p', 1, %s, 'sha256:' || repeat('a',64), repeat('a',64), 1, 'R1 authority')",
             (run_id, EVENT_KIND)),
            ("SELECT v29_cordis.seal_run_stream(%s::uuid)", (run_id,)),
        ):
            try:
                with connection.cursor() as cursor:
                    cursor.execute(statement, params)
            except Exception as exc:  # noqa: BLE001 - the point is the refusal
                connection.rollback()
                check("permission denied" in str(exc).lower() or "42501" in str(exc),
                      f"{role} direct stream write refused with insufficient privilege ({exc})")
            else:
                connection.rollback()
                raise AssertionError(f"{role} could execute an unmanaged stream write")

    # Even the executor cannot directly call the trigger function, and PUBLIC
    # holds no EXECUTE grant on it.
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_proc p CROSS JOIN aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl"
            " WHERE p.oid=to_regprocedure(%s) AND acl.grantee=0",
            (migrations.G8S_TERMINAL_SEAL_FUNCTION,),
        )
        check(int(cursor.fetchone()[0]) == 0, "PUBLIC cannot execute the trigger function")
        cursor.execute(
            "SELECT has_function_privilege('v29_runtime', 'v29_cordis.seal_run_stream(uuid)', 'EXECUTE')"
        )
        check(cursor.fetchone()[0] is False, "runtime cannot call the step-17 seal helper directly")
    world.bootstrap.rollback()
    try:
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SET ROLE v29_cordis_executor")
            cursor.execute("SELECT v29_cordis.run_stream_terminal_seal()")
    except Exception as exc:  # noqa: BLE001 - trigger functions cannot be called directly
        world.bootstrap.rollback()
        message = str(exc).lower()
        check("trigger" in message or "0a000" in message, f"trigger function refuses a direct call ({exc})")
    else:
        world.bootstrap.rollback()
        raise AssertionError("a trigger function was callable outside its trigger")

    # The sealed stream refuses a new chunk and writes no fact.
    refused = _append(world, producer, 2, b"unmanaged attempt")
    check(refused.sealed, "sealed run refuses the unmanaged append")
    check(_entry_seqs(world.bootstrap, run_id) == (chunk.global_seq,), "unmanaged append wrote no entry")
    check(_markers(world.bootstrap, run_id)[0]["global_seq"] == _state(world.bootstrap, run_id)["terminal_global_seq"],
          "unmanaged append did not move the marker")

    # A non-terminal status change never seals a fresh run.
    _started, other_run, _effect, _claim, _producer = _prepared_run(world)
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "UPDATE v29_cordis.runs SET status='waiting_interaction', interaction='{\"interaction_id\":\""
            + str(uuid.uuid4()) + "\",\"kind\":\"question\",\"request\":{}}'::jsonb WHERE run_id=%s::uuid",
            (other_run,),
        )
    world.bootstrap.commit()
    check(_state(world.bootstrap, other_run)["closed"] is False, "a non-terminal status change does not seal")
    check(_markers(world.bootstrap, other_run) == (), "a non-terminal status change mints no marker")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def check_live() -> None:
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile=PROFILE)
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g8s-terminal-seal") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        bootstrap = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(bootstrap)
            check(version_num == 180004, f"server version {version_num}")
            applied = migrations._apply_registered_steps(bootstrap, registry)
            check(applied == list(EXPECTED_PROFILE), f"g8s-next applied {applied}")
            check(applied[-1] == 33 and applied.count(30) == 1 and applied.count(32) == 1 and applied.count(33) == 1, "step 33 is the last applied step")
            check(migrations._apply_registered_steps(bootstrap, registry) == [], "replay applied nothing")
            migrations._assert_g5_executor_extension_loaded(bootstrap)
            migrations._assert_model_text_contract_loaded(bootstrap)
            migrations._assert_terminal_seal_contract_loaded(bootstrap)
            check(True, "applied terminal-seal contract assertion passes")
        finally:
            bootstrap.close()

        world = _open_world(cluster)
        try:
            case_success_append_first(world)
            case_failure(world)
            case_cancelled(world)
            case_blocked_unknown(world)
            case_terminal_first(world)
            case_old_run(world)
            case_same_transaction_visibility(world)
            case_unmanaged_and_acl(world)
        finally:
            world.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "terminal-seal scratch cleanup proof")


def main() -> int:
    check_static()
    check_terminal_write_paths()
    check_live()
    print(f"[passed] v29 g8s terminal seal; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print(f"[failed] v29 g8s terminal seal; cases={CASES}", file=sys.stderr)
        raise
