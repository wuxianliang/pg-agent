#!/usr/bin/env python3
"""V29 G5 wasm executor gate.

WP4 success and budget coverage still run. WP5 adds fault, cancel, rollback,
FATAL, fuel, and both revoke/execute orders. `--live` runs this file against
a disposable PostgreSQL 18.4 cluster.
"""
from __future__ import annotations

import base64
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_g5_executor_budget as budget  # noqa: E402


def _output(document: dict) -> bytes:
    raw = document.get("output_b64")
    if not isinstance(raw, str):
        raise AssertionError(f"output missing {document}")
    return base64.b64decode(raw)


def _pgcode(exc: BaseException) -> str | None:
    code = getattr(exc, "pgcode", None)
    return code if isinstance(code, str) else None


def section_ok(gate) -> None:
    """An ok receipt carries the host id, approval, fuel, and both commitments."""
    first = gate.native(gate.logical, gate.echo_build, b"one")
    gate.check(first.get("disposition") == "ok", f"echo one {first}")
    gate.check(_output(first) == b"one", f"echo bytes {first}")
    gate.check(first.get("entered") == 1, f"echo entered {first}")
    gate.check(len(first.get("step_execution_id", "")) == 36, f"step id {first}")
    row = gate.receipt(first["step_execution_id"])
    gate.check(row["outcome"] == "ok", f"ok outcome {row}")
    gate.check(row["approval_id"] == gate.approval, f"approval {row} != {gate.approval}")
    gate.check(row["step_execution_id"] == first["step_execution_id"], f"step id drifted {row}")
    gate.check(0 < row["fuel_consumed"] <= row["fuel_limit"], f"fuel {row}")
    gate.check(row["input_commitment"] == budget.sha256(b"one"), f"input commitment {row}")
    gate.check(row["output_commitment"] == budget.sha256(b"one"), f"output commitment {row}")
    gate.check(row["abi_coordinate"] == gate.abi, f"abi {row}")
    second = gate.native(gate.logical, gate.echo_build, b"one")
    gate.check(second.get("disposition") == "ok" and _output(second) == b"one", f"replay {second}")
    gate.check(second["step_execution_id"] != first["step_execution_id"], "same input skipped execution")
    replay = gate.receipt(second["step_execution_id"])
    gate.check(replay["outcome"] == "ok" and replay["input_commitment"] == row["input_commitment"], f"replay receipt {replay}")
    stepped = budget.call_function(
        gate.executor,
        "SELECT pgagent_wasm.execute_step(%s)",
        gate.envelope(gate.logical, gate.echo_build, b"step"),
    )
    gate.check(stepped.get("disposition") == "ok" and _output(stepped) == b"step", f"execute_step {stepped}")
    gate.check(gate.receipt(stepped["step_execution_id"])["outcome"] == "ok", "execute_step receipt was not ok")


def section_fuel(gate) -> None:
    """Fuel exhaustion writes trap and does not keep leftover fuel for the next call."""
    limit = 5_000_000
    spent = budget.budget_map(fuel=limit, memory=budget.MEMORY_CEILING)
    rows = []
    for _ in range(2):
        document = gate.native(gate.logical, gate.fuel_build, b"spin", spent)
        gate.check(document.get("disposition") == "refused", f"fuel disposition {document}")
        gate.check(document.get("reason_code") == "fuel_exhausted", f"fuel reason {document}")
        gate.check(document.get("entered") == 1, f"fuel entered {document}")
        gate.check(document.get("outcome") == "trap", f"fuel outcome {document}")
        gate.check("output_b64" not in document, f"fuel returned output {document}")
        row = gate.receipt(document["step_execution_id"])
        gate.check(row["outcome"] == "trap", f"fuel receipt {row}")
        gate.check(row["fuel_limit"] == limit, f"fuel limit {row}")
        gate.check(row["fuel_consumed"] == limit, f"fuel consumed {row}")
        gate.check(row["output_commitment"] == budget.sha256(b""), f"fuel output commitment {row}")
        rows.append(row)
    gate.check(rows[0]["step_execution_id"] != rows[1]["step_execution_id"], "fuel calls shared a step id")


def section_rollback(gate) -> None:
    """Outer ROLLBACK hides the receipt even when the guest returned bytes."""
    before = gate.receipt_count()
    connection = gate.cluster.connect(login=gate.executor_login)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pgagent_wasm.execute_step(%s)",
                (gate.envelope(gate.logical, gate.echo_build, b"rollback-me"),),
            )
            raw = cursor.fetchone()[0]
        document = budget.parse_response(raw)
        gate.check(document.get("disposition") == "ok" and _output(document) == b"rollback-me", f"rollback output {document}")
        gate.check(gate.receipt_count() == before, "uncommitted receipt was visible")
        connection.rollback()
        gate.check(gate.receipt_count() == before, "rolled-back receipt stayed visible")
    finally:
        connection.close()


def section_fault(gate) -> None:
    """A host SPI error before the guest returns SQLSTATE and does not enter Wasmtime."""
    before = gate.receipt_count()
    with gate.bootstrap.cursor() as cursor:
        cursor.execute("SELECT set_config('pgagent_wasm.pre_guest_fault', '22012', false)")
    gate.bootstrap.commit()
    caught: BaseException | None = None
    try:
        with gate.bootstrap.cursor() as cursor:
            cursor.execute(
                "SELECT pgagent_wasm._execute_step_native(%s)",
                (gate.envelope(gate.logical, gate.echo_build, b"fault"),),
            )
            cursor.fetchone()
        gate.bootstrap.commit()
    except Exception as exc:
        caught = exc
        gate.bootstrap.rollback()
    gate.check(caught is not None, "pre-guest division by zero returned a row")
    gate.check(_pgcode(caught) == "22012", f"pre-guest SQLSTATE {_pgcode(caught)} {caught}")
    gate.check(gate.receipt_count() == before, "pre-guest fault wrote a receipt")
    with gate.bootstrap.cursor() as cursor:
        cursor.execute("SELECT set_config('pgagent_wasm.pre_guest_fault', '', false)")
    gate.bootstrap.commit()
    restored = gate.native(gate.logical, gate.echo_build, b"after-fault")
    gate.check(restored.get("disposition") == "ok", f"guest after fault {restored}")


def section_pin(gate) -> None:
    """A pin digest mismatch writes no receipt, even when the guest file is an echo."""
    before = gate.receipt_count()
    denied = gate.native(gate.pin_logical, gate.pin_build, b"echo-pin", admission=gate.pin_admission)
    gate.check(denied.get("reason_code") == "resolver_digest_mismatch", f"pin native {denied}")
    gate.check(denied.get("entered") == 0, f"pin entered {denied}")
    gate.check("outcome" not in denied, f"pin denial looked like a receipt {denied}")
    gate.check(gate.receipt_count() == before, "pin mismatch wrote a receipt")
    masked = budget.call_function(
        gate.executor,
        "SELECT pgagent_wasm.execute_step(%s)",
        gate.envelope(gate.pin_logical, gate.pin_build, b"echo-pin", admission=gate.pin_admission),
    )
    gate.check(masked.get("reason_code") == "executor_unwired", f"pin execute_step {masked}")
    gate.check(gate.receipt_count() == before, "pin execute_step wrote a receipt")


def _spin_budget() -> bytes:
    return budget.budget_map(fuel=1_000_000_000, memory=budget.MEMORY_CEILING)


def section_cancel(gate) -> None:
    """pg_cancel_backend ends the spin as cancel. That transaction has no ok receipt."""
    before = gate.receipt_count()
    connection = gate.cluster.connect(login=gate.executor_login)
    holder: dict = {}
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET statement_timeout = '20s'")
            cursor.execute("SELECT pg_backend_pid()")
            pid = int(cursor.fetchone()[0])
        connection.commit()

        def spin() -> None:
            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT pgagent_wasm.execute_step(%s)",
                        (gate.envelope(gate.logical, gate.fuel_build, b"cancel-me", _spin_budget()),),
                    )
                    holder["raw"] = cursor.fetchone()[0]
                connection.commit()
                holder["committed"] = True
            except Exception as exc:
                holder["error"] = exc

        worker = threading.Thread(target=spin)
        worker.start()
        deadline = time.time() + 10
        active = False
        while time.time() < deadline:
            with gate.bootstrap.cursor() as cursor:
                cursor.execute("SELECT state FROM pg_stat_activity WHERE pid = %s", (pid,))
                row = cursor.fetchone()
            gate.bootstrap.commit()
            if row is not None and row[0] == "active":
                active = True
                break
            time.sleep(0.02)
        gate.check(active, "spin guest did not become active")
        with gate.bootstrap.cursor() as cursor:
            cursor.execute("SELECT pg_cancel_backend(%s)", (pid,))
            cancelled = cursor.fetchone()[0]
        gate.bootstrap.commit()
        gate.check(cancelled is True, "pg_cancel_backend returned false")
        worker.join(timeout=20)
        gate.check(not worker.is_alive(), "cancel did not finish the spin")
        gate.check("committed" not in holder, f"cancel committed a receipt {holder}")
        error = holder.get("error")
        gate.check(error is not None, f"cancel returned a row {holder}")
        message = str(error)
        gate.check(_pgcode(error) == "57014", f"cancel SQLSTATE {_pgcode(error)} {message}")
        gate.check("user request" in message, f"cancel message {message}")
        gate.check("statement timeout" not in message, f"cancel was a statement timeout {message}")
        connection.rollback()
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            gate.check(cursor.fetchone()[0] == 1, "SELECT 1 failed after cancel")
        connection.commit()
        gate.check(gate.receipt_count() == before, "cancel left an ok receipt")
    finally:
        connection.close()


def section_fatal(gate) -> None:
    """Backend FATAL kills the connection. A new connection can query.

    pg_terminate_backend sends SIGTERM to that backend. It does not SIGKILL
    the postmaster. The connection dies. Extension source has no catch_unwind
    that turns the FATAL into an ok bytea. The postmaster stays up.
    """
    before = gate.receipt_count()
    gate.check((gate.cluster.data_dir / "postmaster.pid").is_file(), "postmaster.pid missing before FATAL")
    connection = gate.cluster.connect(login=gate.executor_login)
    holder: dict = {}
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        pid = int(cursor.fetchone()[0])
    connection.commit()

    def spin() -> None:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pgagent_wasm.execute_step(%s)",
                    (gate.envelope(gate.logical, gate.fuel_build, b"fatal-me", _spin_budget()),),
                )
                holder["raw"] = cursor.fetchone()[0]
            connection.commit()
            holder["committed"] = True
        except Exception as exc:
            holder["error"] = exc

    worker = threading.Thread(target=spin)
    worker.start()
    deadline = time.time() + 10
    active = False
    while time.time() < deadline:
        with gate.bootstrap.cursor() as cursor:
            cursor.execute("SELECT state FROM pg_stat_activity WHERE pid = %s", (pid,))
            row = cursor.fetchone()
        gate.bootstrap.commit()
        if row is not None and row[0] == "active":
            active = True
            break
        time.sleep(0.02)
    gate.check(active, "FATAL spin guest did not become active")
    with gate.bootstrap.cursor() as cursor:
        cursor.execute("SELECT pg_terminate_backend(%s)", (pid,))
        terminated = cursor.fetchone()[0]
    gate.bootstrap.commit()
    gate.check(terminated is True, "pg_terminate_backend returned false")
    worker.join(timeout=20)
    gate.check(not worker.is_alive(), "FATAL did not finish the spin")
    gate.check("committed" not in holder, f"FATAL committed a receipt {holder}")
    gate.check(holder.get("error") is not None, f"FATAL returned a row {holder}")
    dead = False
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        connection.commit()
    except Exception:
        dead = True
    connection.close()
    gate.check(dead, "FATAL connection still answered")
    gate.check((gate.cluster.data_dir / "postmaster.pid").is_file(), "FATAL removed postmaster.pid")
    fresh = gate.cluster.connect()
    try:
        with fresh.cursor() as cursor:
            cursor.execute("SELECT 1")
            gate.check(cursor.fetchone()[0] == 1, "new connection failed after FATAL")
        fresh.commit()
    finally:
        fresh.close()
    gate.check(gate.receipt_count() == before, "FATAL left an ok receipt")


def _run_share(gate) -> None:
    results: dict = {}
    errors: list = []

    def worker(name: str, payload: bytes) -> None:
        connection = gate.cluster.connect(login=gate.executor_login)
        try:
            document = budget.call_function(
                connection,
                "SELECT pgagent_wasm.execute_step(%s)",
                gate.envelope(gate.logical, gate.echo_build, payload),
            )
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                pid = int(cursor.fetchone()[0])
            connection.commit()
            results[name] = (document, pid, payload)
        except Exception as exc:
            errors.append(exc)
        finally:
            connection.close()

    threads = [
        threading.Thread(target=worker, args=("alpha", b"alpha")),
        threading.Thread(target=worker, args=("beta", b"beta")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    gate.check(not errors and all(not thread.is_alive() for thread in threads), f"concurrent workers {errors}")
    gate.check(set(results) == {"alpha", "beta"}, f"concurrent results {set(results)}")
    ids = set()
    for name, (document, pid, payload) in results.items():
        gate.check(document.get("disposition") == "ok" and _output(document) == payload, f"concurrent {name} {document}")
        gate.check(document.get("backend_pid") == pid, f"concurrent pid {name}")
        ids.add(document["step_execution_id"])
        gate.check(gate.receipt(document["step_execution_id"])["outcome"] == "ok", f"concurrent receipt {name}")
    gate.check(len(ids) == 2, f"concurrent step ids {ids}")


def _revoke_first(gate, index: int) -> None:
    logical, build, approval = gate.provision_race(f"wp5-rf-{index}")
    before = gate.receipt_count()
    barrier = threading.Barrier(2)
    revoked = threading.Event()
    outcome: dict = {}

    def revoke() -> None:
        barrier.wait(timeout=30)
        outcome["revoke"] = budget.call_function(
            gate.loader,
            "SELECT v29_cordis.wasm_artifact_approval_revoke(%s)",
            budget.revoke_envelope(approval),
        )
        revoked.set()

    def execute() -> None:
        barrier.wait(timeout=30)
        gate.check(revoked.wait(timeout=30), "revoke-first execute ran before revoke")
        outcome["native"] = gate.native(logical, build, b"revoked-first", admission=gate.race_admission)
        connection = gate.cluster.connect(login=gate.executor_login)
        try:
            outcome["step"] = budget.call_function(
                connection,
                "SELECT pgagent_wasm.execute_step(%s)",
                gate.envelope(logical, build, b"revoked-first", admission=gate.race_admission),
            )
        finally:
            connection.close()

    threads = [threading.Thread(target=revoke), threading.Thread(target=execute)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    gate.check(all(not thread.is_alive() for thread in threads), f"revoke-first hung {index}")
    gate.check(outcome.get("revoke", {}).get("disposition") == "committed", f"revoke-first revoke {outcome}")
    native = outcome.get("native", {})
    gate.check(native.get("reason_code") == "approval_absent" and native.get("entered") == 0, f"revoke-first native {native}")
    gate.check(outcome.get("step", {}).get("reason_code") == "executor_unwired", f"revoke-first step {outcome.get('step')}")
    gate.check(gate.receipt_count() == before, f"revoke-first wrote a receipt {index}")


def _execute_first(gate, index: int) -> None:
    logical, build, approval = gate.provision_race(f"wp5-ef-{index}")
    before = gate.receipt_count()
    holding = threading.Event()
    release = threading.Event()
    outcome: dict = {}

    def execute() -> None:
        connection = gate.cluster.connect(login=gate.executor_login)
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pgagent_wasm.execute_step(%s)",
                    (gate.envelope(logical, build, f"held-{index}".encode(), admission=gate.race_admission),),
                )
                outcome["raw"] = cursor.fetchone()[0]
            holding.set()
            gate.check(release.wait(timeout=30), "execute-first was not released")
            connection.commit()
        except Exception as exc:
            outcome["execute_error"] = exc
            holding.set()
        finally:
            connection.close()

    def revoke() -> None:
        gate.check(holding.wait(timeout=30), "revoke started before the share lock was held")
        connection = gate.cluster.connect(login=gate.loader_login)
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                outcome["revoke_pid"] = int(cursor.fetchone()[0])
                outcome["pid_ready"] = True
                cursor.execute(
                    "SELECT v29_cordis.wasm_artifact_approval_revoke(%s)",
                    (budget.revoke_envelope(approval),),
                )
                outcome["revoke_raw"] = cursor.fetchone()[0]
            connection.commit()
        except Exception as exc:
            outcome["revoke_error"] = exc
        finally:
            connection.close()

    executor = threading.Thread(target=execute)
    executor.start()
    gate.check(holding.wait(timeout=30), f"execute-first did not take the share lock {index}")
    gate.check("execute_error" not in outcome, f"execute-first failed {outcome.get('execute_error')}")
    revoker = threading.Thread(target=revoke)
    revoker.start()
    deadline = time.time() + 10
    waited = False
    while time.time() < deadline:
        pid = outcome.get("revoke_pid")
        if pid:
            with gate.bootstrap.cursor() as cursor:
                cursor.execute("SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s", (pid,))
                row = cursor.fetchone()
            gate.bootstrap.commit()
            if row is not None and row[0] == "Lock":
                waited = True
                break
        time.sleep(0.02)
    gate.check(waited, f"revoke did not wait for the execute transaction {index} {outcome}")
    release.set()
    executor.join(timeout=30)
    revoker.join(timeout=30)
    gate.check(not executor.is_alive() and not revoker.is_alive(), f"execute-first hung {index}")
    gate.check("revoke_error" not in outcome, f"execute-first revoke failed {outcome.get('revoke_error')}")
    document = budget.parse_response(outcome["raw"])
    gate.check(document.get("disposition") == "ok" and _output(document) == f"held-{index}".encode(), f"execute-first output {document}")
    gate.check(gate.receipt_count() == before + 1, f"execute-first receipt count {index}")
    row = gate.receipt(document["step_execution_id"])
    gate.check(row["outcome"] == "ok" and row["approval_id"] == approval, f"execute-first receipt {row}")
    revoked = budget.parse_response(outcome["revoke_raw"])
    gate.check(revoked.get("disposition") == "committed", f"execute-first revoke {revoked}")
    denied = gate.native(logical, build, b"after-hold", admission=gate.race_admission)
    gate.check(denied.get("reason_code") == "approval_absent", f"execute-first revoke did not stick {denied}")
    gate.check(gate.receipt_count() == before + 1, "post-revoke execute wrote a receipt")


def section_concurrency(gate) -> None:
    """Two executes can share. Revoke-first and execute-first are both observed."""
    _run_share(gate)
    for index in range(3):
        _revoke_first(gate, index)
        _execute_first(gate, index)


def section_restart(gate) -> None:
    """Restart keeps old receipts. The next execution gets a new id."""
    before = gate.receipt_count()
    known = gate.native(gate.logical, gate.echo_build, b"before-restart")
    gate.check(known.get("disposition") == "ok", f"pre-restart {known}")
    count = gate.receipt_count()
    gate.check(count == before + 1, f"pre-restart count {count} != {before + 1}")
    budget.restart(gate.cluster)
    gate.reconnect()
    gate.check((gate.cluster.data_dir / "postmaster.pid").is_file(), "postmaster.pid missing after restart")
    gate.check(gate.receipt_count() == count, "restart dropped receipts")
    again = gate.native(gate.logical, gate.echo_build, b"after-restart")
    gate.check(again.get("disposition") == "ok" and _output(again) == b"after-restart", f"restart echo {again}")
    gate.check(again["step_execution_id"] != known["step_execution_id"], "restart reused a step id")
    gate.check(gate.receipt_count() == count + 1, "restart echo did not append")


def main() -> int:
    if sys.argv[1:] != ["--live"]:
        print("usage: test_wasm_executor.py --live", file=sys.stderr)
        return 2
    from test_g5_executor_firewall import main as firewall_main

    firewall_rc = firewall_main()
    if firewall_rc != 0:
        return firewall_rc
    return budget.main(embedded=True)


if __name__ == "__main__":
    sys.exit(main())
