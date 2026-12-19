#!/usr/bin/env python3
"""V29 G3-S6 gate: the native owner runtime drives the ledger through callbacks.

The dylib links no database driver. Every ledger operation is a callback into Python,
which owns the single permitted connection. This gate proves the ordering and the
failure semantics that make the flow safe:

* create-before-claim — a create always precedes the claim that consumes it;
* permit custody — *structural only*: the transport never names the permit type. A permit
  is an opaque value that *can* cross a Rust crate boundary, so this proves the transport
  does not handle one, not that custody is enforced (see D-G3-01);
* ACK loss — a lost acknowledgement is never treated as success;
* unknown — an unprovable outcome stays unknown rather than becoming a success;
* reconcile — recovery is an authoritative reread;
* idle — external work is admitted only when no transaction is provably open.
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.exec import native  # noqa: E402

CASES = 0
POLICY = "a" * 64


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def main() -> int:
    global CASES
    CASES = 0

    # 1. The permit cannot cross the crate boundary: no callback payload exists for it.
    source = (ROOT / "v29/exec/native/src/pg_ledger.rs").read_text()
    # Comments may explain why the permit is absent; code may not touch it.
    code_lines = [line for line in source.splitlines()
                  if line.strip() and not line.strip().startswith("//")]
    code = "\n".join(code_lines)
    check("DispatchPermit" not in code, "the transport never handles a permit in code")
    check("with_custody" not in code and "core_custody" not in code,
          "the transport does not reach into the custody hook")
    python_source = (ROOT / "v29/exec/native.py").read_text()
    check("DispatchPermit" not in python_source, "the Python side never sees a permit")

    registry = migrations._load_step_registry(profile="g3")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-native-owner") as cluster:
        connection = cluster.connect()
        try:
            migrations._apply_registered_steps(connection, registry)
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO v29_cordis.compensation_policies "
                    "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
                    " unknown_safe, approval_required, created_by) "
                    "VALUES (%s, 'g3', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'seed')",
                    (POLICY,))
            connection.commit()

            transport = native.LedgerTransport(connection)
            runtime = native.OwnerRuntime(transport)

            # 2. A clean dispatch creates before it claims and lands executing.
            external = "ext-" + uuid.uuid4().hex[:10]
            code, body = runtime.dispatch(external, 1)
            check(code == 0, f"a clean dispatch commits, saw {code} {body}")
            check(body == "executing:2", f"the dispatch lands executing at generation 2, saw {body}")
            check(transport.calls[:3] == [native.OP_CREATE, native.OP_CLAIM, native.OP_READ_STATE],
                  f"create precedes claim, then a reread: {transport.calls[:3]}")
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_exec.external_obligations "
                               " WHERE external_execution_id = %s", (external,))
                check(cursor.fetchone()[0] == 1, "exactly one obligation row exists")

            # 3. Create-before-claim is load-bearing: a claim with a stale generation
            #    is a conflict, and the obligation is not advanced.
            stale = "ext-" + uuid.uuid4().hex[:10]
            runtime.dispatch(stale, 1)
            code, body = runtime.dispatch(stale, 1)
            check(code == 2, f"a stale claim conflicts, saw {code} {body}")
            with connection.cursor() as cursor:
                cursor.execute("SELECT generation FROM v29_exec.external_obligations "
                               " WHERE external_execution_id = %s", (stale,))
                check(cursor.fetchone()[0] == 2, "a conflicting claim does not advance the generation")

            # 4. ACK loss: the transport reports unknown once, and the runtime rereads
            #    instead of declaring success.
            lost = "ext-" + uuid.uuid4().hex[:10]
            runtime.dispatch(lost, 1)
            real_invoke = transport._invoke
            seen = {"unknown": False}

            def flaky(op, request, request_len, out, out_cap):
                if op == native.OP_CLAIM and not seen["unknown"]:
                    seen["unknown"] = True
                    transport.calls.append(int(op))
                    return native.UNKNOWN if hasattr(native, "UNKNOWN") else -3
                return real_invoke(op, request, request_len, out, out_cap)

            transport._callback = native.LEDGER_CALL(flaky)
            runtime = native.OwnerRuntime(transport)
            code, body = runtime.dispatch(lost, 1)
            check(seen["unknown"] is True, "the claim acknowledgement was lost")
            check(code == 3, f"a lost acknowledgement stays unknown, saw {code}")
            check(native.OP_RECONCILE_READ in transport.calls,
                  "the runtime reconciled by rereading after the lost acknowledgement")
            transport._callback = native.LEDGER_CALL(real_invoke)

            # 5. Idle guard: external work is admitted only when no transaction is open.
            check(runtime.is_idle() == 0, "the transport reports idle by default")
            transport.set_txn_open(True)
            check(runtime.is_idle() == 1, "an open transaction is reported as not idle")
            transport.set_txn_open(False)
            check(runtime.is_idle() == 0, "closing the transaction restores idle")

            # 6. The clock comes from the transport, not from Rust.
            stamp = runtime.clock_ms()
            check(stamp > 1_600_000_000_000, f"the clock is a real millisecond timestamp, saw {stamp}")

            # 7. No Rust module opened a database connection of its own.
            for name in ("pg_ledger", "idle_guard", "ffi"):
                text = (ROOT / f"v29/exec/native/src/{name}.rs").read_text()
                # Prose may name PostgreSQL; code may not link a client or open a socket.
                code_lines = [line for line in text.splitlines()
                              if line.strip() and not line.strip().startswith("//")]
                code = "\n".join(code_lines).lower()
                for forbidden in ("sqlx", "tokio_postgres", "tcpstream", "std::net"):
                    check(forbidden not in code, f"{name}.rs carries no {forbidden} coupling")
        finally:
            connection.close()

    print(f"[passed] v29 g3 native owner; cases={CASES}; stage=G3-S6")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
