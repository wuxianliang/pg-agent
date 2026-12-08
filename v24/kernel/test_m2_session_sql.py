#!/usr/bin/env python3
"""M2 session SQL authority gate: schema, replay matrix, successor, recovery cursor."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import psycopg2
from psycopg2.extras import Json, register_uuid

register_uuid()

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))
from v24.s1.setup_db import server_helper_scope, setup_db

BUDGET = {"steps": 2, "tokens": 100, "tool_calls": 1, "wall_ms": 1000}
TERMINAL = ("completed", "failed", "cancelled", "blocked_unknown")

def check(value, detail=""):
    if not value: raise AssertionError(detail or "check failed")

def one(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params); return cur.fetchone()[0]

def rows(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params); return cur.fetchall()

def commit(*conns):
    for conn in conns: conn.commit()

def principal(conn):
    return one(conn, "SELECT v24.principal_id(session_user)")

def scope(conn, key):
    value = one(conn, "SELECT v24.scope_control('create_root',NULL,'{}',NULL,%s)", (key,))
    check(value.get("disposition") == "committed", value)
    return value["emitted"][0]

def start_session(conn, scope_id, sid, key):
    return one(conn, "SELECT v24.session_start(%s,%s,%s,NULL,%s,%s,%s)",
               (principal(conn), sid, scope_id, Json({}), Json(BUDGET), key))

def count(owner, table):
    value = one(owner, f"SELECT count(*) FROM v24.{table}")
    owner.rollback(); return value

def catalog_shape(owner):
    cols = rows(owner, """SELECT table_name,column_name FROM information_schema.columns
        WHERE table_schema='v24' AND table_name IN ('session_bindings','session_commands')
        ORDER BY table_name,ordinal_position""")
    expected = [
      ("session_bindings","principal_id"),("session_bindings","session_id"),
      ("session_bindings","current_run_id"),("session_bindings","binding_generation"),
      ("session_bindings","last_command_id"),("session_bindings","import_provenance"),
      ("session_bindings","created_at"),("session_bindings","updated_at"),
      ("session_commands","principal_id"),("session_commands","request_key"),
      ("session_commands","session_id"),("session_commands","op"),
      ("session_commands","canonical_bytes"),("session_commands","request_digest"),
      ("session_commands","inner_request_key"),("session_commands","response"),
      ("session_commands","created_at")]
    check(list(cols) == [(a,b) for a,b in expected], cols)
    pk = rows(owner, """SELECT conrelid::regclass::text,conname,pg_get_constraintdef(oid)
        FROM pg_constraint WHERE conname IN ('pk_session_bindings','pk_session_commands','f_session_bindings_last_command') ORDER BY 1,2""")
    text = "\n".join(row[2] for row in pk)
    check("PRIMARY KEY (principal_id, session_id)" in text, pk)
    check("PRIMARY KEY (principal_id, request_key)" in text, pk)
    check("DEFERRABLE INITIALLY DEFERRED" in text and "REFERENCES v24.effects(effect_id)" in text, pk)
    triggers = rows(owner, """SELECT tgrelid::regclass::text,tgname FROM pg_trigger
        WHERE tgname IN ('t_session_commands_no_mut','t_session_bindings_guard') AND NOT tgisinternal ORDER BY 2""")
    check(triggers == [("v24.session_bindings","t_session_bindings_guard"),("v24.session_commands","t_session_commands_no_mut")], triggers)
    indexes = {r[0].split(".")[-1] for r in rows(owner, """SELECT indexrelid::regclass::text FROM pg_index
        WHERE indrelid IN ('v24.session_bindings'::regclass,'v24.session_commands'::regclass)""")}
    check({"pk_session_bindings","pk_session_commands","i_session_bindings_run","i_session_commands_session"} <= indexes, indexes)
    owner.rollback()
    print("[passed] catalog_shape")

def replay_matrix(db, admin, owner):
    scope_id = scope(admin, "m2-sql-root")
    sid, other_sid = uuid4(), uuid4()
    first = start_session(admin, scope_id, sid, "start-key")
    check(first["disposition"] == "committed", first)
    run = first["emitted"][0]
    commit(admin)
    before = {name: count(owner, name) for name in ("runs","effects","requests","session_bindings","session_commands")}
    replay = start_session(admin, scope_id, sid, "start-key")
    check(replay == first, "same outer key/payload did not exact-replay")
    conflict = start_session(admin, scope_id, sid, "start-key") if False else one(
        admin, "SELECT v24.session_start(%s,%s,%s,NULL,%s,%s,%s)",
        (principal(admin), other_sid, scope_id, Json({"changed": True}), Json(BUDGET), "start-key"))
    check(conflict["error"]["code"] == "request_conflict", conflict)
    existing = one(admin, "SELECT v24.session_start(%s,%s,%s,NULL,%s,%s,%s)",
                   (principal(admin), sid, scope_id, Json({"again": True}), Json(BUDGET), "start-existing"))
    check(existing["error"]["code"] == "request_conflict", existing)
    commit(admin)
    after = {name: count(owner, name) for name in before}
    check(after == before, (before, after))

    # Crash before commit rolls back inner and outer state atomically.
    crash_key = "crash-before-commit"
    crashed = start_session(admin, scope_id, other_sid, crash_key)
    check(crashed["disposition"] == "committed", crashed)
    admin.rollback()
    check(count(owner, "session_commands") == after["session_commands"], "rollback left outer receipt")
    retried = start_session(admin, scope_id, other_sid, crash_key)
    check(retried["disposition"] == "committed" and retried["emitted"][0] != crashed["emitted"][0], retried)
    commit(admin)

    # Active-path stale generation is an inner durable failure, hence an outer receipt.
    stale = one(admin, "SELECT v24.session_cancel(%s,%s,%s,%s,%s)",
                (principal(admin), sid, run, 0, "cancel-stale"))
    check(stale["error"]["code"] == "stale_generation", stale)
    commit(admin)
    outer = one(owner, "SELECT jsonb_build_array(response,inner_request_key) FROM v24.session_commands WHERE request_key='cancel-stale'")
    owner.rollback()
    check(outer[0] == stale and str(outer[1]).startswith("v24sess:"), outer)
    effects_before = count(owner, "effects")
    stale_replay = one(admin, "SELECT v24.session_cancel(%s,%s,%s,%s,%s)",
                       (principal(admin), sid, run, 0, "cancel-stale"))
    check(stale_replay == stale, "durable failure did not exact-replay")
    stale_conflict = one(admin, "SELECT v24.session_cancel(%s,%s,%s,%s,%s)",
                         (principal(admin), sid, run, 1, "cancel-stale"))
    check(stale_conflict["error"]["code"] == "request_conflict", stale_conflict)
    commit(admin)
    check(count(owner, "effects") == effects_before, "replay/conflict created effects")

    # Cancel success is durable but does not advance binding generation.
    resolved_before = one(admin, "SELECT v24.resolve_session(%s,%s)", (principal(admin), sid))
    cancel = one(admin, "SELECT v24.session_cancel(%s,%s,%s,%s,%s)",
                 (principal(admin), sid, run, 1, "cancel-success"))
    check(cancel["disposition"] == "committed", cancel)
    resolved_after = one(admin, "SELECT v24.resolve_session(%s,%s)", (principal(admin), sid))
    check(resolved_after["session"]["binding_generation"] == resolved_before["session"]["binding_generation"], resolved_after)
    check(resolved_after["run"]["status"] == "cancelled", resolved_after)
    commit(admin)
    effect_count = count(owner, "effects")
    cancel_replay = one(admin, "SELECT v24.session_cancel(%s,%s,%s,%s,%s)",
                        (principal(admin), sid, run, 1, "cancel-success"))
    check(cancel_replay == cancel, "cancel success did not exact-replay")
    cancel_conflict = one(admin, "SELECT v24.session_cancel(%s,%s,%s,%s,%s)",
                          (principal(admin), sid, run, 0, "cancel-success"))
    check(cancel_conflict["error"]["code"] == "request_conflict", cancel_conflict)
    commit(admin)
    check(count(owner, "effects") == effect_count, "cancel replay/conflict created effects")

    # Terminal-path stable generation rejection gets an outer receipt but no effect.
    effect_count = count(owner, "effects")
    rejection = one(admin, "SELECT v24.session_steer(%s,%s,'next',%s,%s,%s,%s,%s)",
                    (principal(admin), sid, Json({"prompt": "next"}), Json(BUDGET), run, 1, "terminal-stale"))
    check(rejection["error"]["code"] == "stale_generation", rejection)
    commit(admin)
    check(count(owner, "effects") == effect_count, "terminal rejection wrote effect")
    rejection_replay = one(admin, "SELECT v24.session_steer(%s,%s,'next',%s,%s,%s,%s,%s)",
                           (principal(admin), sid, Json({"prompt": "next"}), Json(BUDGET), run, 1, "terminal-stale"))
    check(rejection_replay == rejection, "terminal rejection replay drifted")
    admin.rollback()

    # Terminal-path run-incarnation rejection is also a stable outer receipt.
    effect_count = count(owner, "effects")
    wrong_run = uuid4()
    incarnation = one(admin, "SELECT v24.session_steer(%s,%s,'next',%s,%s,%s,%s,%s)",
                      (principal(admin), sid, Json({"prompt": "next"}), Json(BUDGET), wrong_run, 1, "terminal-incarnation"))
    check(incarnation["error"]["code"] == "stale_generation", incarnation)
    check(incarnation["error"]["detail"].get("reason") == "run_incarnation", incarnation)
    commit(admin)
    check(count(owner, "effects") == effect_count, "terminal incarnation rejection wrote effect")
    stored_rejection = one(owner, "SELECT response FROM v24.session_commands WHERE request_key='terminal-incarnation'")
    owner.rollback()
    check(stored_rejection == incarnation, (stored_rejection, incarnation))
    incarnation_replay = one(admin, "SELECT v24.session_steer(%s,%s,'next',%s,%s,%s,%s,%s)",
                             (principal(admin), sid, Json({"prompt": "next"}), Json(BUDGET), wrong_run, 1, "terminal-incarnation"))
    check(incarnation_replay == incarnation, "terminal incarnation replay drifted")
    admin.rollback()

    # Correct terminal fence creates exactly one successor and switches binding.
    generation = resolved_after["run"]["driving_generation"]
    successor = one(admin, "SELECT v24.session_steer(%s,%s,'next',%s,%s,%s,%s,%s)",
                    (principal(admin), sid, Json({"prompt": "next"}), Json(BUDGET), run, generation, "terminal-success"))
    check(successor["disposition"] == "committed", successor)
    succ = successor["emitted"][0]
    check(succ != run, successor)
    resolved = one(admin, "SELECT v24.resolve_session(%s,%s)", (principal(admin), sid))
    session = resolved["session"]
    check(session["current_run_id"] == succ and session["binding_generation"] == 2, session)
    commit(admin)
    effect_row = one(owner, "SELECT effect_id FROM v24.effects WHERE effect_id=%s", (session["last_command_id"],))
    owner.rollback()
    check(str(effect_row) == session["last_command_id"], (effect_row, session))
    commit(admin)
    replayed = one(admin, "SELECT v24.session_steer(%s,%s,'next',%s,%s,%s,%s,%s)",
                   (principal(admin), sid, Json({"prompt": "next"}), Json(BUDGET), run, generation, "terminal-success"))
    check(replayed == successor, "terminal successor replay was not branch-stable")
    admin.rollback()
    print("[passed] replay_matrix")

def active_success_matrix(admin, owner, scope_id):
    pa = principal(admin)

    # Active steer success is durable, exact-replays, and does not mutate binding.
    steer_sid = uuid4()
    started = start_session(admin, scope_id, steer_sid, "active-steer-start")
    check(started["disposition"] == "committed", started)
    active_run = started["emitted"][0]
    commit(admin)
    generation = one(admin, "SELECT v24.resolve_session(%s,%s)", (pa, steer_sid))["run"]["driving_generation"]
    steering = one(admin, "SELECT v24.session_steer(%s,%s,'active instruction',%s,%s,%s,%s,%s)",
                   (pa, steer_sid, Json({}), Json(BUDGET), active_run, generation, "active-steer"))
    check(steering["disposition"] == "committed", steering)
    commit(admin)
    session_after = one(admin, "SELECT v24.resolve_session(%s,%s)", (pa, steer_sid))["session"]
    check(session_after["current_run_id"] == active_run and session_after["binding_generation"] == 1, session_after)
    effect_count = count(owner, "effects")
    steering_replay = one(admin, "SELECT v24.session_steer(%s,%s,'active instruction',%s,%s,%s,%s,%s)",
                          (pa, steer_sid, Json({}), Json(BUDGET), active_run, generation, "active-steer"))
    check(steering_replay == steering, "active steer success did not exact-replay")
    steering_conflict = one(admin, "SELECT v24.session_steer(%s,%s,'changed instruction',%s,%s,%s,%s,%s)",
                            (pa, steer_sid, Json({}), Json(BUDGET), active_run, generation, "active-steer"))
    check(steering_conflict["error"]["code"] == "request_conflict", steering_conflict)
    commit(admin)
    check(count(owner, "effects") == effect_count, "active steer replay/conflict created effects")

    # Respond success is durable, exact-replays, and does not mutate binding.
    respond_sid = uuid4()
    started = start_session(admin, scope_id, respond_sid, "active-respond-start")
    check(started["disposition"] == "committed", started)
    respond_run = started["emitted"][0]
    commit(admin)
    respond_generation = one(admin, "SELECT v24.resolve_session(%s,%s)", (pa, respond_sid))["run"]["driving_generation"]
    origin_model = one(owner, "SELECT effect_id FROM v24.effects WHERE run_id=%s AND kind='model_call' ORDER BY created_at LIMIT 1", (respond_run,))
    interaction = {"interaction_id": str(origin_model), "origin_effect_id": str(origin_model),
                   "generation": respond_generation}
    with owner.cursor() as cur:
        cur.execute("UPDATE v24.effects SET status='succeeded',outcome='{}',settled_at=now() WHERE effect_id=%s", (origin_model,))
        check(cur.rowcount == 1, "respond fixture did not settle origin model")
        cur.execute("UPDATE v24.runs SET status='waiting',interaction=%s WHERE run_id=%s", (Json(interaction), respond_run))
        check(cur.rowcount == 1, "respond fixture did not make run waiting")
    owner.commit()
    response = one(admin, "SELECT v24.session_respond(%s,%s,%s,%s,%s,%s,%s)",
                   (pa, respond_sid, origin_model, Json({"answer": "yes"}), respond_run, respond_generation, "active-respond"))
    check(response["disposition"] == "committed", response)
    commit(admin)
    session_after = one(admin, "SELECT v24.resolve_session(%s,%s)", (pa, respond_sid))["session"]
    check(session_after["current_run_id"] == respond_run and session_after["binding_generation"] == 1, session_after)
    run_after = one(admin, "SELECT v24.resolve_session(%s,%s)", (pa, respond_sid))["run"]
    check(run_after["interaction"] is None and run_after["driving_generation"] == respond_generation + 1, run_after)
    effect_count = count(owner, "effects")
    response_replay = one(admin, "SELECT v24.session_respond(%s,%s,%s,%s,%s,%s,%s)",
                          (pa, respond_sid, origin_model, Json({"answer": "yes"}), respond_run, respond_generation, "active-respond"))
    check(response_replay == response, "respond success did not exact-replay")
    response_conflict = one(admin, "SELECT v24.session_respond(%s,%s,%s,%s,%s,%s,%s)",
                            (pa, respond_sid, origin_model, Json({"answer": "no"}), respond_run, respond_generation, "active-respond"))
    check(response_conflict["error"]["code"] == "request_conflict", response_conflict)
    commit(admin)
    check(count(owner, "effects") == effect_count, "respond replay/conflict created effects")
    print("[passed] active_success_matrix")

def precheck_not_fossilized(admin, owner, scope_id):
    # Ordinary validation failure is not an outer receipt: the same key may be
    # reused after the caller fixes the payload.
    sid = uuid4(); key = "start-precheck"
    invalid = one(admin, "SELECT v24.session_start(%s,%s,%s,NULL,%s,%s,%s)",
                  (principal(admin), sid, scope_id, Json(["bad"]), Json(BUDGET), key))
    check(invalid["error"]["code"] == "invalid_args", invalid)
    valid = one(admin, "SELECT v24.session_start(%s,%s,%s,NULL,%s,%s,%s)",
                (principal(admin), sid, scope_id, Json({}), Json(BUDGET), key))
    check(valid["disposition"] == "committed", valid)
    commit(admin)
    receipt_count = one(owner, "SELECT count(*) FROM v24.session_commands WHERE request_key=%s", (key,))
    owner.rollback()
    check(receipt_count == 1, receipt_count)
    print("[passed] precheck_not_fossilized")

def trigger_guards(db, owner):
    probe = uuid4()
    with owner.cursor() as cur:
        cur.execute("SAVEPOINT m2_trigger")
        try:
            cur.execute("UPDATE v24.session_commands SET response='{}'")
        except psycopg2.Error as exc:
            check(exc.pgcode == "23514" and exc.diag.constraint_name == "c_session_commands_append_only", exc)
            cur.execute("ROLLBACK TO SAVEPOINT m2_trigger")
        else: raise AssertionError("session_commands UPDATE accepted")
        for statement in ("DELETE FROM v24.session_commands", "TRUNCATE v24.session_commands"):
            cur.execute("SAVEPOINT m2_trigger")
            try: cur.execute(statement)
            except psycopg2.Error as exc:
                check(exc.pgcode in ("23514","0A000") or exc.diag.constraint_name == "c_session_commands_append_only", exc)
                cur.execute("ROLLBACK TO SAVEPOINT m2_trigger")
            else: raise AssertionError(statement + " accepted")
        cur.execute("SAVEPOINT m2_trigger")
        try:
            cur.execute("UPDATE v24.session_bindings SET session_id=%s", (probe,))
        except psycopg2.Error as exc:
            check(exc.pgcode == "23514" and exc.diag.constraint_name == "c_session_bindings_identity_immutable", exc)
            cur.execute("ROLLBACK TO SAVEPOINT m2_trigger")
        else: raise AssertionError("session binding identity UPDATE accepted")
    owner.rollback()
    print("[passed] trigger_guards")

def recovery_cursor(db, admin, owner):
    scope_id = uuid4(); creator = uuid4(); adm_principal = principal(admin)
    past = datetime.now(timezone.utc) - timedelta(seconds=30)
    ids = sorted(uuid4() for _ in range(18))
    with owner.cursor() as cur:
        cur.execute("INSERT INTO v24.effects(effect_id,requester_id,kind,status,request,request_digest,replay_policy) VALUES (%s,%s,'host_prepare','ready','{}','\\x00','no_replay')", (creator, adm_principal))
        cur.execute("INSERT INTO v24.scopes(scope_id,root_id,route_path,owner_principal,created_by_effect) VALUES (%s,%s,%s,%s,%s)", (scope_id, scope_id, [scope_id], adm_principal, creator))
        for i, eid in enumerate(ids):
            cur.execute("""INSERT INTO v24.effects(effect_id,requester_id,scope_id,kind,status,request,request_digest,replay_policy,
                attempt_no,fence,claim_owner,lease_until,created_at) VALUES
                (%s,%s,%s,'host_prepare','claimed','{}','\\x00','replay_safe',1,1,'m2',%s,%s)""",
                (eid, adm_principal, scope_id, past, datetime(2026,1,1,tzinfo=timezone.utc)))
        manual = uuid4()
        cur.execute("""INSERT INTO v24.effects(effect_id,requester_id,scope_id,kind,status,request,request_digest,replay_policy,
            attempt_no,fence,claim_owner,lease_until,created_at) VALUES
            (%s,%s,%s,'host_prepare','claimed','{}','\\x00','manual',1,1,'m2',%s,%s)""",
            (manual, adm_principal, scope_id, past, datetime(2026,1,1,tzinfo=timezone.utc)))
    owner.commit()
    old_rows = rows(admin, "SELECT * FROM v24.recoverable_effects(%s,%s)", (scope_id, 2))
    check(len(old_rows) == 2 and len(old_rows[0]) == 7, old_rows)
    page1 = rows(admin, "SELECT * FROM v24.recoverable_effects(%s,%s,%s,%s)", (scope_id, None, None, 2))
    check(len(page1) == 2 and all(len(row) == 11 for row in page1), page1)
    check(all(row[8] for row in page1), page1)
    cursor_at, cursor_id = page1[-1][9], page1[-1][10]
    page2 = rows(admin, "SELECT * FROM v24.recoverable_effects(%s,%s,%s,%s)", (scope_id, cursor_at, cursor_id, 2))
    page3 = rows(admin, "SELECT * FROM v24.recoverable_effects(%s,%s,%s,%s)", (scope_id, page2[-1][9], page2[-1][10], 16))
    got = [row[0] for row in page1 + page2 + page3]
    check(got == ids, (got, ids))
    check(len(set(got)) == 18, got)
    check(not page3 or not page3[-1][8], (page1, page2, page3))
    capped = rows(admin, "SELECT * FROM v24.recoverable_effects(%s,%s,%s,%s)", (scope_id, None, None, 99))
    check(len(capped) == 16 and all(row[8] for row in capped), capped)
    empty = rows(admin, "SELECT * FROM v24.recoverable_effects(%s,%s,%s,%s)", (uuid4(), None, None, 16))
    check(empty == [], empty)
    commit(admin)
    recovered = one(admin, "SELECT v24.command_recover(%s,%s,%s)", (scope_id, "m2-recover", 16))
    check(recovered.get("disposition") == "committed", recovered)
    commit(admin)
    statuses = rows(owner, "SELECT status,count(*) FROM v24.effects WHERE scope_id=%s AND kind='host_prepare' GROUP BY status ORDER BY status", (scope_id,))
    owner.rollback()
    check(("unknown", 16) in statuses and ("claimed", 3) in statuses and not any(row[0] == "ready" for row in statuses), statuses)
    second = one(admin, "SELECT v24.command_recover(%s,%s,%s)", (scope_id, "m2-recover-2", 16))
    check(second.get("disposition") == "committed" and len(second["recovery"]["applied"]) == 2, second)
    commit(admin)
    final_statuses = rows(owner, "SELECT status,count(*) FROM v24.effects WHERE scope_id=%s AND kind='host_prepare' GROUP BY status ORDER BY status", (scope_id,))
    check(("unknown", 18) in final_statuses and ("claimed", 1) in final_statuses, final_statuses)
    owner.rollback()
    manual_row = one(owner, "SELECT status FROM v24.effects WHERE effect_id=%s", (manual,))
    owner.rollback()
    check(manual_row == "claimed", manual_row)
    print("[passed] recovery_cursor")

def main():
    with server_helper_scope(), setup_db() as db:
        admin, owner = db.connect("admin"), db.connect()
        catalog_shape(owner)
        replay_matrix(db, admin, owner)
        active_scope = scope(admin, "m2-active-root")
        active_success_matrix(admin, owner, active_scope)
        precheck_not_fossilized(admin, owner, active_scope)
        trigger_guards(db, owner)
        recovery_cursor(db, admin, owner)
        admin.close(); owner.close()
    print("[passed] v24 kernel M2 session SQL")

if __name__ == "__main__": main()
