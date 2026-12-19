"""V29 G2 B5.3 kernel gate: proves the composed cordis kernel baseline.

Covers the plan's kernel smoke surface: static inventory/ACL audits, root
install and activation, owned install with child contribution digests,
provider/consumer pin creation, empty-episode teardown, one normal inverse,
one in_db event dispatch, and the login/authorization boundary.  It does not
claim run, external or unsupported service capabilities.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cordis_b5_fixture as fx  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def canonical_bytes(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


ROOT = Path(__file__).resolve().parents[2]


def _step_interior() -> str:
    text = (ROOT / "v29/cordis/schema_v2.sql").read_text()
    begin = "-- v29-migration-step: 0007_cordis_kernel\n"
    end = "-- v29-migration-step-end: 0007_cordis_kernel\n"
    check(text.count(begin) == 1 and text.count(end) == 1, "step markers unique")
    return text.split(begin, 1)[1].split(end, 1)[0]


def _static_audits() -> None:
    interior = _step_interior()
    manifest = json.loads((ROOT / "v29/cordis/guarded_ddl_manifest.json").read_text())
    stubs = list(manifest.get("stub_replacements") or [])
    expected_units = 174 + len(stubs)
    names = re.findall(r"CREATE (?:OR REPLACE )?FUNCTION v29_cordis\.(\w+)\(", interior)
    check(len(names) == expected_units, f"inventory count {len(names)}")
    check(len(set(names)) == expected_units, "inventory names distinct")
    owners = re.findall(r"ALTER FUNCTION v29_cordis\.\w+\([^\n]*\) OWNER TO v29_cordis_executor;", interior)
    revokes = re.findall(r"REVOKE ALL ON FUNCTION v29_cordis\.\w+\([^\n]*\) FROM PUBLIC;", interior)
    check(len(owners) == expected_units, f"owner lines {len(owners)}")
    check(len(revokes) == expected_units, f"revoke lines {len(revokes)}")
    check(interior.count("search_path=pg_catalog,v29_cordis,pg_temp") == 174, "step-7 search path uniform")
    definers = re.findall(r"CREATE (?:OR REPLACE )?FUNCTION v29_cordis\.(\w+)\([^\n]*\n(?:[^\n]*\n){0,3}?LANGUAGE \w+ SECURITY DEFINER", interior)
    check(sorted(set(definers)) == ["advance", "debt_resolve"],
          f"SECURITY DEFINER entrypoints are exactly advance and the frozen operator surface: {sorted(set(definers))}")
    check(re.search(r"CREATE FUNCTION v29_cordis\.advance\([^\n]*\nLANGUAGE plpgsql SECURITY DEFINER", interior) is not None,
          "advance remains a SECURITY DEFINER")
    grants = re.findall(r"GRANT EXECUTE ON FUNCTION v29_cordis\.advance\(uuid,bytea\) TO (\w+);", interior)
    check(sorted(grants) == ["v29_loader_admin", "v29_runtime"], f"advance grants {sorted(grants)}")
    operator_grants = re.findall(
        r"GRANT EXECUTE ON FUNCTION v29_cordis\.debt_resolve\(bytea\) TO (\w+);", interior)
    check(operator_grants == ["v29_operator"], f"debt_resolve grant {operator_grants}")
    other_grants = re.findall(
        r"GRANT [^\n]+ ON (?!FUNCTION v29_cordis\.advance)(?!FUNCTION v29_cordis\.debt_resolve)[^\n]+;",
        interior)
    check(not other_grants, "no other grants")
    check(manifest["function_count"] == 174 + len(manifest.get("stub_replacements") or []),
          "manifest function count")
    check(len({f["name"] for f in manifest["functions"]}) == 174, "manifest names distinct")


def _one(query_conn, sql, params=()):
    rows = fx._read_dicts(query_conn, sql, params)
    return rows[0] if rows else None


def _json_text(value) -> str:
    return canonical_bytes(value).decode("utf-8")


def _mutate_bootstrap(conn, statements) -> None:
    """Simulate an out-of-band tamper.

    The immutability guards are attached to the v29 relations, so a tamper fixture
    has to switch trigger firing off for the session; otherwise the guard refuses
    the write and the fixture would be testing the guard instead of the reader.
    """
    conn.rollback()
    try:
        with conn.cursor() as cur:
            # session_replication_role needs the superuser session user, so drop any
            # inherited role first and restore it afterwards.
            cur.execute("RESET ROLE")
            cur.execute("SET session_replication_role = replica")
            cur.execute("SET ROLE v29_cordis_executor")
            for sql, params in statements:
                cur.execute(sql, params)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("RESET ROLE")
            cur.execute("SET session_replication_role = DEFAULT")


def _insert_contribution(conn, *, fiber_id, episode_id, seq, key) -> str:
    descriptor = {"kind": "fixture-service"}
    inverse = {"op": "unknown"}
    contribution_id = str(uuid.uuid4())
    statements = [(
        "INSERT INTO v29_cordis.contributions (contribution_id,fiber_id,episode_id,seq,kind,realm,key,"
        " descriptor,descriptor_digest,inverse,inverse_digest,contract_version,contract_digest)"
        " VALUES (%s::uuid,%s::uuid,%s::uuid,%s,'service','kernel',%s,%s::jsonb,%s,%s::jsonb,%s,'kernel_v1',%s)",
        (contribution_id, str(fiber_id), str(episode_id), seq, key,
         _json_text(descriptor), sha256_hex(canonical_bytes(descriptor)),
         _json_text(inverse), sha256_hex(canonical_bytes(inverse)), "b" * 64),
    )]
    _mutate_bootstrap(conn, statements)
    return contribution_id


def _drive_to_kind(conn, obs, fiber_id, expected_kind, label):
    first = fx.reconcile(conn, fiber_id, "on", 0, label=f"{label} on")
    parent = first
    for _ in range(96):
        row = fx._continuation_row(obs, parent.effect_id, 0)
        check(row is not None, f"{label} continuation exists")
        if row["kind"] == expected_kind:
            return row
        check(row["kind"] == "command_reconcile", f"{label} reconcile continuation kind")
        continuation = fx.advance_child(parent, conn, obs)
        parent = fx.apply_child(conn, continuation, label=f"{label} continuation")
    raise AssertionError(f"{label} did not reach {expected_kind}")


def _drive_consumer_to_pin(conn, obs, fiber_id, key, label):
    first = fx.reconcile(conn, fiber_id, "on", 0, label=f"{label} on")
    parent = first
    for _ in range(96):
        row = fx._continuation_row(obs, parent.effect_id, 0)
        check(row is not None, f"{label} continuation exists")
        check(row["kind"] == "command_reconcile", f"{label} continuation kind")
        continuation = fx.advance_child(parent, conn, obs)
        parent = fx.apply_child(conn, continuation, label=f"{label} continuation")
        check(parent.response.get("disposition") == "committed" and parent.response.get("error") is None,
              f"{label} continuation committed")
        pin = _one(obs, "SELECT * FROM v29_cordis.pins WHERE consumer_fiber_id=%s::uuid AND key=%s",
                   (fiber_id, key))
        if pin is not None:
            check(fx._continuation_row(obs, parent.effect_id, 0) is not None,
                  f"{label} pin continuation still open")
            return parent, pin
    raise AssertionError(f"{label} did not create pin")


def _drive_reconcile_chain(conn, obs, first, label):
    parent = first
    for _ in range(96):
        row = fx._continuation_row(obs, parent.effect_id, 0)
        if row is None:
            return parent
        check(row["kind"] == "command_reconcile", f"{label} continuation kind")
        continuation = fx.advance_child(parent, conn, obs)
        parent = fx.apply_child(conn, continuation, label=f"{label} continuation")
        check(parent.response.get("disposition") == "committed" and parent.response.get("error") is None,
              f"{label} continuation committed")
    raise AssertionError(f"{label} did not finish")


def _live() -> None:
    with fx.scratch_chain("kernel") as chain:
        conn = chain.login_connection
        obs = chain.bootstrap

        # -- authorization boundary on real logins --------------------------
        row = _one(obs, "SELECT v29_cordis.role_allowed(%s::name,'command','command_install','admit_and_apply') AS cmd,"
                        " v29_cordis.role_allowed(%s::name,'claim','listener_call','claim') AS claim", (chain.login, chain.login))
        check(row["cmd"] is True, "loader login may admit commands")
        check(row["claim"] is False, "loader login may not settle")
        runtime_handle = fx.open_login(chain.cluster, "v29_runtime")
        try:
            rrow = _one(obs, "SELECT v29_cordis.role_allowed(%s::name,'success','listener_call','success') AS svc,"
                             " v29_cordis.role_allowed(%s::name,'command','command_install','admit_and_apply') AS cmd",
                        (runtime_handle.login, runtime_handle.login))
            check(rrow["svc"] is True, "runtime login may settle listener_call")
            # The ported v24 policy lets any single-member family login admit commands;
            # settlement classes are the restricted surface.
            check(rrow["cmd"] is True, "runtime family login admits commands per ported policy")
            orow = _one(obs, "SELECT v29_cordis.role_allowed(%s::name,'unknown','host_io','unknown') AS settle",
                        (chain.login,))
            check(orow["settle"] is False, "loader login may not settle host_io")
        finally:
            runtime_handle.connection.close()

        # -- root install -> activation --------------------------------------
        install = fx.install_root(conn, commit=True, label="kernel root")
        fiber = _one(obs, "SELECT fiber_id, scope_id FROM v29_cordis.fibers")
        activation = fx.activate(conn, obs, fiber["fiber_id"], label="kernel activation")
        owner = activation.owner
        ep = _one(obs, "SELECT state, epoch FROM v29_cordis.episodes WHERE episode_id=%s::uuid", (owner.episode_id,))
        check(ep["state"] == "active", "root episode active")

        # -- owned install -> child contribution digests ----------------------
        fx.install_owned(conn, obs, owner, label="kernel owned")
        child = _one(obs, "SELECT * FROM v29_cordis.contributions WHERE kind='child'")
        check(child is not None and child["state"] == "active", "child contribution active")
        check(child["descriptor_digest"] == sha256_hex(canonical_bytes(child["descriptor"])), "descriptor digest recomputed")
        check(child["inverse_digest"] == sha256_hex(canonical_bytes(child["inverse"])), "inverse digest recomputed")
        contract_input = json.dumps(child["contract_version"], ensure_ascii=False).encode("utf-8")
        check(child["contract_digest"] == sha256_hex(contract_input), "contract digest is json string value sha256")

        # -- provider activation + consumer pin --------------------------------
        fx.install_owned(conn, obs, owner, provides=["svc.alpha"], label="kernel provider install")
        provider_child = _one(obs, "SELECT (descriptor->>'child_fiber_id') AS fid FROM v29_cordis.contributions"
                                   " WHERE kind='child' AND descriptor ? 'child_fiber_id'"
                                   " ORDER BY seq DESC")
        # every child install creates one child contribution; find the provider fiber by its install
        prov_fiber = _one(obs, "SELECT f.fiber_id FROM v29_cordis.fibers f JOIN v29_cordis.installs i"
                               " ON i.install_id=f.install_id WHERE i.owner_fiber_id=%s::uuid"
                               " AND (i.manifest->'provides')::text LIKE %s ORDER BY f.control_seq DESC LIMIT 1",
                          (owner.fiber_id, "%svc.alpha%"))
        check(prov_fiber is not None, "provider fiber exists")
        prov_activation = fx.activate(conn, obs, prov_fiber["fiber_id"], label="kernel provider activation")
        svc = _one(obs, "SELECT * FROM v29_cordis.contributions WHERE kind='service' AND key='svc.alpha'")
        check(svc is not None and svc["state"] == "active", "provider service live")

        fx.install_owned(conn, obs, owner, requires=["svc.alpha"], label="kernel consumer install")
        cons_fiber = _one(obs, "SELECT f.fiber_id FROM v29_cordis.fibers f JOIN v29_cordis.installs i"
                               " ON i.install_id=f.install_id WHERE i.owner_fiber_id=%s::uuid"
                               " AND (i.manifest->'requires')::text LIKE %s ORDER BY f.control_seq DESC LIMIT 1",
                          (owner.fiber_id, "%svc.alpha%"))
        check(cons_fiber is not None, "consumer fiber exists")
        cons_activation = fx.activate(conn, obs, cons_fiber["fiber_id"], label="kernel consumer activation")
        pin = _one(obs, "SELECT * FROM v29_cordis.pins WHERE consumer_fiber_id=%s::uuid AND key='svc.alpha'",
                   (cons_fiber["fiber_id"],))
        check(pin is not None, "consumer pin exists")
        check(pin["provider_fiber_id"] == svc["fiber_id"] and pin["provider_episode_id"] == svc["episode_id"],
              "pin provider identity frozen")
        check(str(pin["contribution_id"]) == str(svc["contribution_id"]), "pin contribution")
        check(pin["contract_digest"] == svc["contract_digest"], "pin contract digest copied")
        check(pin["frozen_descriptor"] == svc["descriptor"], "pin frozen descriptor copied")
        epoch_row = _one(obs, "SELECT epoch FROM v29_cordis.episodes WHERE episode_id=%s::uuid", (svc["episode_id"],))
        check(pin["provider_epoch"] == epoch_row["epoch"], "pin provider epoch")

        # -- in_db event dispatch ----------------------------------------------
        listener = {
            "listener_id": "kernel.emit", "event": "fiber.activated", "mode": "parallel",
            "priority": 0, "filter": None, "sync_reads": False, "contract_version": "in_db_v1",
            "exec": {"type": "in_db", "op": "const", "value": {"echo": 1}},
        }
        fx.install_owned(conn, obs, owner, listeners=[listener], label="kernel listener install")
        lis_fiber = _one(obs, "SELECT f.fiber_id FROM v29_cordis.fibers f JOIN v29_cordis.installs i"
                              " ON i.install_id=f.install_id WHERE i.owner_fiber_id=%s::uuid"
                              " AND i.manifest ? 'listeners' ORDER BY f.control_seq DESC LIMIT 1",
                         (owner.fiber_id,))
        # The fiber.activated fan-out is emitted as a dispatch-kind continuation, which
        # the frozen fixture does not drive (host settlement is B5.4-E territory).  Drive
        # the reconcile chain and stop at the dispatch continuation; in_db listeners have
        # already settled synchronously inside the activation delta.
        control = None
        first = fx.reconcile(conn, lis_fiber["fiber_id"], "on", 0, label="kernel listener on")
        parent = first
        for _ in range(96):
            row = fx._continuation_row(obs, parent.effect_id, 0)
            if row is None:
                break
            if row["kind"] != "command_reconcile":
                check(row["kind"] == "dispatch", "listener activation emits dispatch continuation")
                break
            continuation = fx.advance_child(parent, conn, obs)
            parent = fx.apply_child(conn, continuation, label="kernel listener continuation")
        lis_ep = _one(obs, "SELECT state FROM v29_cordis.episodes WHERE fiber_id=%s::uuid"
                           " ORDER BY epoch DESC LIMIT 1", (lis_fiber["fiber_id"],))
        check(lis_ep["state"] == "active", "listener episode active")
        dispatch = _one(obs, "SELECT status, outcome FROM v29_cordis.effects WHERE kind='dispatch'"
                             " ORDER BY created_at DESC LIMIT 1")
        check(dispatch is not None and dispatch["status"] == "succeeded", "dispatch settled")
        result = dispatch["outcome"]["body"]["result"]
        check(result.get("classification") == "complete", f"dispatch classification {result.get('classification')!r}")
        check(result.get("joined") == 1, "dispatch joined one terminal in_db child")
        child_call = _one(obs, "SELECT status FROM v29_cordis.effects WHERE kind='listener_call'"
                               " ORDER BY created_at DESC LIMIT 1")
        check(child_call is not None and child_call["status"] == "succeeded", "in_db listener child succeeded")

        # -- host listener settlement reaches the listener terminal path ---------
        host_listener = {
            "listener_id": "kernel.host", "event": "fiber.activated", "mode": "parallel",
            "priority": 0, "filter": None, "sync_reads": False, "contract_version": "host_v1",
            "exec": {"type": "host", "capability": "listener_call"},
        }
        fx.install_owned(conn, obs, owner, listeners=[host_listener], label="kernel host listener install")
        host_fiber = _one(obs, "SELECT f.fiber_id FROM v29_cordis.fibers f JOIN v29_cordis.installs i"
                               " ON i.install_id=f.install_id WHERE i.owner_fiber_id=%s::uuid"
                               " AND (i.manifest->'listeners')::text LIKE %s ORDER BY f.control_seq DESC LIMIT 1",
                          (owner.fiber_id, "%kernel.host%"))
        check(host_fiber is not None, "host listener fiber exists")
        host_dispatch_row = _drive_to_kind(conn, obs, host_fiber["fiber_id"], "dispatch", "kernel host activation")
        host_child = _one(obs, "SELECT effect_id,status FROM v29_cordis.effects"
                               " WHERE parent_effect_id=%s::uuid AND kind='listener_call'"
                               " AND input->>'listener_id'='kernel.host'",
                          (host_dispatch_row["effect_id"],))
        check(host_child is not None and host_child["status"] == "ready", "host listener child ready")
        runtime_handle = fx.open_login(chain.cluster, "v29_runtime")
        runtime_conn = runtime_handle.connection
        try:
            _, claim_response, _ = fx.advance(runtime_conn, host_child["effect_id"], fx.claim(1000),
                                              label="kernel host listener claim")
            check(claim_response.get("disposition") == "claimed" and claim_response.get("error") is None,
                  f"host listener claim response {claim_response!r}")
            success_envelope = fx.success(
                {"kind": "listener_call", "result": {"value": {"host_echo": 1}}},
                claim_response["claim"],
            )
            _, success_response, _ = fx.advance(runtime_conn, host_child["effect_id"], success_envelope,
                                                label="kernel host listener success")
            check(success_response.get("disposition") == "committed" and success_response.get("error") is None,
                  f"host listener success response {success_response!r}")
        finally:
            runtime_conn.close()
        terminal_child = _one(obs, "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                              (host_child["effect_id"],))
        terminal_dispatch = _one(obs, "SELECT status,outcome FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                                 (host_dispatch_row["effect_id"],))
        check(terminal_child["status"] == "succeeded", "host listener child terminal")
        check(terminal_dispatch is not None and terminal_dispatch["status"] == "succeeded",
              "host dispatch terminal after listener settlement")
        host_result = terminal_dispatch["outcome"]["body"]["result"]
        check(host_result.get("classification") == "complete", "host dispatch classification complete")
        print("[evidence] K-1 settlement_terminal listener_call=succeeded dispatch=succeeded classification=complete")

        # -- empty episode teardown to closed -----------------------------------
        empty_fiber = cons_fiber["fiber_id"]
        control = fx.enter_closing(conn, obs, empty_fiber, label="kernel empty closing")
        fx.drain(conn, obs, empty_fiber, control, label="kernel empty drain")
        closed = _one(obs, "SELECT e.state, e.closed_at, e.outcome FROM v29_cordis.episodes e"
                           " JOIN v29_cordis.fibers f ON f.current_episode_id IS NULL OR true"
                           " WHERE e.fiber_id=%s::uuid ORDER BY e.epoch DESC LIMIT 1", (empty_fiber,))
        check(closed["state"] == "closed" and closed["closed_at"] is not None, "empty episode closed")
        check(closed["outcome"] == "ok", "retire outcome projected to ok")
        fiber_row = _one(obs, "SELECT current_episode_id FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (empty_fiber,))
        check(fiber_row["current_episode_id"] is None, "fiber current episode cleared")

        # -- one normal inverse ---------------------------------------------------
        control = fx.enter_closing(conn, obs, prov_fiber["fiber_id"], label="kernel provider closing")
        fx.drain(conn, obs, prov_fiber["fiber_id"], control, label="kernel provider drain")
        released = _one(obs, "SELECT state, withdrawn_at, released_at FROM v29_cordis.contributions"
                             " WHERE contribution_id=%s::uuid", (svc["contribution_id"],))
        check(released["state"] == "released", "inverse released the service contribution")
        check(released["withdrawn_at"] is not None and released["released_at"] is not None
              and released["released_at"] >= released["withdrawn_at"], "inverse timestamp ordering")
        prov_ep = _one(obs, "SELECT state FROM v29_cordis.episodes WHERE fiber_id=%s::uuid"
                            " ORDER BY epoch DESC LIMIT 1", (prov_fiber["fiber_id"],))
        check(prov_ep["state"] == "closed", "provider episode closed after inverse")

        # -- K-3: pin forgery is rejected zero-write; legitimate recovery succeeds
        fx.install_owned(conn, obs, owner, provides=["svc.recover"], label="kernel recovery provider install")
        rec_prov = _one(obs, "SELECT f.fiber_id FROM v29_cordis.fibers f JOIN v29_cordis.installs i"
                             " ON i.install_id=f.install_id WHERE i.owner_fiber_id=%s::uuid"
                             " AND (i.manifest->'provides')::text LIKE %s ORDER BY f.control_seq DESC LIMIT 1",
                        (owner.fiber_id, "%svc.recover%"))
        check(rec_prov is not None, "recovery provider fiber exists")
        _drive_to_kind(conn, obs, rec_prov["fiber_id"], "dispatch", "kernel recovery provider activation")
        rec_svc = _one(obs, "SELECT * FROM v29_cordis.contributions WHERE kind='service' AND key='svc.recover'")
        check(rec_svc is not None and rec_svc["state"] == "active", "recovery service live")
        fx.install_owned(conn, obs, owner, requires=["svc.recover"], label="kernel recovery consumer install")
        rec_cons = _one(obs, "SELECT f.fiber_id FROM v29_cordis.fibers f JOIN v29_cordis.installs i"
                             " ON i.install_id=f.install_id WHERE i.owner_fiber_id=%s::uuid"
                             " AND (i.manifest->'requires')::text LIKE %s ORDER BY f.control_seq DESC LIMIT 1",
                        (owner.fiber_id, "%svc.recover%"))
        check(rec_cons is not None, "recovery consumer fiber exists")
        rec_parent, rec_pin = _drive_consumer_to_pin(conn, obs, rec_cons["fiber_id"], "svc.recover",
                                                       "kernel recovery consumer activation")
        check(rec_pin["released_at"] is None, "recovery pin active")

        def recovery_ensure(label):
            continuation = fx.advance_child(rec_parent, conn, obs)
            return fx.apply_child(conn, continuation, label=label)

        _mutate_bootstrap(obs, [(
            "UPDATE v29_cordis.episodes SET epoch=epoch+100 WHERE episode_id=%s::uuid",
            (str(rec_svc["episode_id"]),),
        )])
        epoch_reject = fx.assert_zero_write(obs, lambda: recovery_ensure("kernel K-3 epoch tamper"),
                                            label="kernel K-3 epoch tamper zero-write")
        check(epoch_reject.response.get("error") is not None, "epoch tamper rejected")
        check(epoch_reject.response["error"]["code"] == "receipt_conflict",
              f"epoch tamper response {epoch_reject.response!r}")
        check(epoch_reject.response["error"]["detail"]["reason"] == "pin_drift", "epoch tamper reason pin_drift")
        _mutate_bootstrap(obs, [(
            "UPDATE v29_cordis.episodes SET epoch=epoch-100 WHERE episode_id=%s::uuid",
            (str(rec_svc["episode_id"]),),
        )])

        _mutate_bootstrap(obs, [(
            "UPDATE v29_cordis.contributions SET descriptor=descriptor||'{\"tampered\":true}'::jsonb"
            " WHERE contribution_id=%s::uuid",
            (str(rec_svc["contribution_id"]),),
        )])
        descriptor_reject = fx.assert_zero_write(obs, lambda: recovery_ensure("kernel K-3 descriptor tamper"),
                                                 label="kernel K-3 descriptor tamper zero-write")
        check(descriptor_reject.response.get("error") is not None, "descriptor tamper rejected")
        check(descriptor_reject.response["error"]["code"] == "receipt_conflict",
              f"descriptor tamper code {descriptor_reject.response['error']['code']!r}")
        check(descriptor_reject.response["error"]["detail"]["reason"] == "pin_drift",
              "descriptor tamper reason pin_drift")
        _mutate_bootstrap(obs, [(
            "UPDATE v29_cordis.contributions SET descriptor=descriptor-'tampered'"
            " WHERE contribution_id=%s::uuid",
            (str(rec_svc["contribution_id"]),),
        )])
        print("[evidence] K-3 tamper_rejected axis=provider_epoch,frozen_descriptor code=receipt_conflict reason=pin_drift zero_write=true")

        _mutate_bootstrap(obs, [(
            "UPDATE v29_cordis.contributions SET state='withdrawn',withdrawn_at=now() WHERE contribution_id=%s::uuid",
            (str(rec_svc["contribution_id"]),),
        )])
        recovery_first = recovery_ensure("kernel K-3 legitimate recovery ensure")
        check(recovery_first.response.get("disposition") == "committed" and recovery_first.response.get("error") is None,
              f"legitimate recovery accepted {recovery_first.response!r}")
        _drive_reconcile_chain(conn, obs, recovery_first, "kernel K-3 legitimate recovery")
        rec_closed = _one(obs, "SELECT state,closed_at,outcome FROM v29_cordis.episodes"
                               " WHERE fiber_id=%s::uuid ORDER BY epoch DESC LIMIT 1",
                          (rec_cons["fiber_id"],))
        check(rec_closed["state"] in ("closing", "closed") and rec_closed["outcome"] == "divert",
              f"legitimate recovery committed divert {rec_closed!r}")
        print("[evidence] K-3 legitimate_recovery consistent_pin=true provider_withdrawn=true recovery_committed=true outcome=divert")

        # -- unresolved unknown inverse blocks a repeated dispose ----------------
        fx.install_owned(conn, obs, owner, provides=["svc.inverse"], label="kernel inverse install")
        inv_fiber = _one(obs, "SELECT f.fiber_id FROM v29_cordis.fibers f JOIN v29_cordis.installs i"
                              " ON i.install_id=f.install_id WHERE i.owner_fiber_id=%s::uuid"
                              " AND (i.manifest->'provides')::text LIKE %s ORDER BY f.control_seq DESC LIMIT 1",
                         (owner.fiber_id, "%svc.inverse%"))
        check(inv_fiber is not None, "inverse fixture fiber exists")
        _drive_to_kind(conn, obs, inv_fiber["fiber_id"], "dispatch", "kernel inverse activation")
        inv_episode = _one(obs, "SELECT episode_id FROM v29_cordis.episodes WHERE fiber_id=%s::uuid"
                                " AND state='active' ORDER BY epoch DESC LIMIT 1", (inv_fiber["fiber_id"],))
        check(inv_episode is not None, "inverse fixture episode active")
        _insert_contribution(obs, fiber_id=inv_fiber["fiber_id"], episode_id=inv_episode["episode_id"],
                             seq=20, key="svc.inverse.unknown")
        install_row = _one(obs, "SELECT i.install_id,i.state FROM v29_cordis.installs i"
                                " JOIN v29_cordis.fibers f ON f.install_id=i.install_id"
                                " WHERE f.fiber_id=%s::uuid", (inv_fiber["fiber_id"],))
        check(install_row["state"] == "installed", "inverse install initially installed")
        first_dispose = fx.dispose(conn, install_row["install_id"], request_key=f"kernel/dispose/inverse/{uuid.uuid4().hex}",
                          label="kernel inverse first dispose")
        check(first_dispose.response.get("disposition") == "committed" and first_dispose.response.get("error") is None,
              "first inverse dispose accepted")
        counts_before = _one(obs, "SELECT (SELECT count(*) FROM v29_cordis.effects) AS effects,"
                                  "(SELECT count(*) FROM v29_cordis.events) AS events,"
                                  "(SELECT count(*) FROM v29_cordis.installs) AS installs")
        second_dispose = fx.dispose(conn, install_row["install_id"], request_key=f"kernel/dispose/inverse/{uuid.uuid4().hex}",
                           label="kernel inverse repeat dispose")
        check(second_dispose.response.get("error") is not None, "repeat inverse dispose rejected")
        check(second_dispose.response["error"]["code"] == "blocked_unknown",
              f"repeat inverse dispose code {second_dispose.response['error']['code']!r}")
        check(second_dispose.response["error"]["detail"]["reason"] == "inverse",
              "repeat inverse dispose reason inverse")
        counts_after = _one(obs, "SELECT (SELECT count(*) FROM v29_cordis.effects) AS effects,"
                                 "(SELECT count(*) FROM v29_cordis.events) AS events,"
                                 "(SELECT count(*) FROM v29_cordis.installs) AS installs")
        check(counts_after == counts_before, "repeat inverse dispose is zero-write")
        print("[evidence] K-2 dispose_blocked unresolved_inverse=blocked_unknown reason=inverse zero_write=true")


def main() -> int:
    global CASES
    CASES = 0
    try:
        _static_audits()
        import v29.migrations as migrations  # noqa: F401
        try:
            _live()
        except migrations.PostgreSQLUnavailable:
            print("[not_run] v29 g2 b5 kernel; reason=postgresql_unavailable; vectors_pass=0")
            return 2
    except (AssertionError, ValueError, TypeError, KeyError) as exc:
        import traceback; traceback.print_exc()
        print(f"[failed] v29 g2 b5 kernel cases={CASES}; error={exc}")
        return 1
    print(f"[passed] v29 g2 b5 kernel; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
