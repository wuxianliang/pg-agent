#!/usr/bin/env python3
"""V29 G5 WP5 firewall gate.

Traps become outcome=trap receipts. Cancel, rollback, and FATAL leave no ok
receipt. The harness lives here. The fault sections live in test_wasm_executor.py.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import traceback
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v29.migrations as migrations  # noqa: E402
import test_g5_executor_budget as budget  # noqa: E402
from v29.wasm.pgagent_wasm.admission import (  # noqa: E402
    CONTRACT_ID,
    admission_context_digest,
    admission_id,
    build_envelope,
    inspect,
)

FROZEN = (
    "v29/wasm/pgagent_wasm/sql/schema.sql",
    "v29/wasm/pgagent_wasm/ddl_manifest.json",
    "v29/wasm/pgagent_wasm/expected_contract_manifest.json",
    "v29/wasm/pgagent_wasm/contracts",
    "v29/wasm/pgagent_wasm/resolver",
    "v29/wasm/pgagent_wasm/src/resolver.rs",
    "docs/designs/v29-g0/sql/0006_wasm.sql",
)
FAKE_RESOLVER = "11" * 32


class Gate:
    def __init__(self) -> None:
        self.cases = 0
        self.cluster: migrations.ScratchCluster
        self.bootstrap = None
        self.loader = None
        self.executor = None
        self.loader_login = ""
        self.executor_login = ""
        self.cas: Path
        self.admission = ""
        self.logical = ""
        self.echo_build = ""
        self.fuel_build = ""
        self.approval = ""
        self.abi = ""
        self.engine = ""
        self.compiler = ""
        self.race_admission = ""
        self.race_component = b""
        self.race_artifact_digest = ""
        self.race_cwasm_digest = ""
        self.pin_logical = ""
        self.pin_build = ""
        self.pin_admission = ""
        self.handles: list = []
        self.package_before = b""
        self.requests_before = 0

    def check(self, condition: bool, label: str) -> None:
        self.cases += 1
        if not condition:
            raise AssertionError(label)

    def close_handles(self) -> None:
        for handle in self.handles:
            try:
                handle.close()
            except Exception:
                pass
        self.handles.clear()

    def destroy(self) -> None:
        self.close_handles()
        if getattr(self, "cluster", None) is not None:
            self.cluster.destroy()

    def receipt_count(self) -> int:
        with self.bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts")
            count = int(cursor.fetchone()[0])
        self.bootstrap.commit()
        return count

    def receipt(self, step_id: str) -> dict:
        with self.bootstrap.cursor() as cursor:
            cursor.execute(
                """
                SELECT outcome, approval_id::text, fuel_limit, fuel_consumed,
                       input_commitment, output_commitment, abi_coordinate, step_execution_id::text
                  FROM pgagent_wasm.step_receipts
                 WHERE step_execution_id = %s::uuid
                """,
                (step_id,),
            )
            row = cursor.fetchone()
        self.bootstrap.commit()
        self.check(row is not None, f"receipt missing {step_id}")
        return {
            "outcome": row[0],
            "approval_id": row[1],
            "fuel_limit": int(row[2]),
            "fuel_consumed": int(row[3]),
            "input_commitment": row[4],
            "output_commitment": row[5],
            "abi_coordinate": row[6],
            "step_execution_id": row[7],
        }

    def envelope(self, logical: str, build: str, payload: bytes, budget_bytes: bytes | None = None, admission: str | None = None) -> bytes:
        return budget.envelope(admission or self.admission, logical, build, payload, budget_bytes)

    def native(self, logical: str, build: str, payload: bytes, budget_bytes: bytes | None = None, admission: str | None = None) -> dict:
        return budget.call_function(
            self.bootstrap,
            "SELECT pgagent_wasm._execute_step_native(%s)",
            self.envelope(logical, build, payload, budget_bytes, admission),
        )

    def reconnect(self) -> None:
        self.close_handles()
        self.bootstrap = self.cluster.connect()
        self.loader = self.cluster.connect(login=self.loader_login)
        self.executor = self.cluster.connect(login=self.executor_login)
        self.handles.extend((self.bootstrap, self.loader, self.executor))
        with self.bootstrap.cursor() as cursor:
            cursor.execute("LOAD 'pgagent_wasm'")
            cursor.execute("SELECT current_setting('pgagent_wasm.cas_root', true)")
            current = cursor.fetchone()[0]
        self.bootstrap.commit()
        self.check(current == str(self.cas), f"cas root after reconnect {current!r}")

    def provision_race(self, name: str) -> tuple[str, str, str]:
        logical = budget.logical_id(name)
        with self.bootstrap.cursor() as cursor:
            budget.insert_artifact(
                cursor,
                logical,
                self.race_admission,
                self.race_artifact_digest,
                self.race_artifact_digest,
            )
            self.bootstrap.commit()
        approved = budget.call_function(
            self.loader,
            "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)",
            budget.execution_envelope(self.race_admission, self.race_component, logical, budget.BUILDER),
        )
        self.check(approved.get("disposition") == "committed", f"race approve {name} {approved}")
        approval = approved["approval_id"]
        with self.bootstrap.cursor() as cursor:
            build = budget.insert_build(
                cursor,
                name,
                logical,
                self.engine,
                self.compiler,
                self.race_cwasm_digest,
            )
            budget.insert_attestation(
                cursor,
                name,
                build,
                logical,
                self.race_cwasm_digest,
                approval,
                budget.BUILDER,
            )
        self.bootstrap.commit()
        return logical, build, approval


def use_wp5_scratch() -> None:
    scratch = os.environ.get("G5_WP5_SCRATCH")
    if not scratch:
        os.environ["G5_WP5_SCRATCH"] = str(ROOT / "v29/.scratch/g5-executor-wp5/manual")
        os.environ.setdefault("G5_WP5_TARGET", str(ROOT / "v29/.scratch/g5-executor-wp5/target"))
    budget.apply_wp5_scratch()
    migrations.SCRATCH_ROOT = budget.SCRATCH
    budget.SCRATCH.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(budget.SCRATCH, 0o700)
    if budget.TARGET:
        budget.TARGET.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(budget.TARGET, 0o700)


def static_checks(gate: Gate) -> None:
    # parser-v2 re-pins the admission surface; budget.FROZEN_REPIN_SHA256 is the
    # single reviewed table of re-pinned bytes, so this gate still fails closed on
    # any change outside that exact set (and on the frozen step 14/15 bytes).
    changed: set[str] = set()
    for command in (
        ["git", "diff", "--name-only", budget.G6_BASELINE_COMMIT, "HEAD", "--", *FROZEN],
        ["git", "diff", "--name-only", "HEAD", "--", *FROZEN],
    ):
        diff = subprocess.run(
            command,
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        gate.check(diff.returncode == 0, "the frozen-path diff could not be read")
        changed.update(line.strip() for line in diff.stdout.splitlines() if line.strip())
    gate.check(changed == set(budget.FROZEN_REPIN_SHA256), f"frozen path change set drifted: {sorted(changed)}")
    for relative, digest in budget.FROZEN_REPIN_SHA256.items():
        gate.check(hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == digest,
                   f"re-pinned frozen bytes drifted: {relative}")
    for relative, digest in budget.FROZEN_UNCHANGED_SHA256.items():
        gate.check(hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == digest,
                   f"frozen bytes drifted: {relative}")
    for path in (budget.CRATE / "src").glob("*.rs"):
        gate.check("catch_unwind" not in path.read_text(encoding="utf-8"), f"catch_unwind in {path.name}")
    executor = (budget.CRATE / "src" / "executor.rs").read_text(encoding="utf-8")
    receipt = (budget.CRATE / "src" / "receipt.rs").read_text(encoding="utf-8")
    firewall = (budget.CRATE / "src" / "firewall.rs").read_text(encoding="utf-8")
    step_sql = (budget.CRATE / "sql" / "schema_v2_executor.sql").read_text(encoding="utf-8")
    gate.check("step_receipt_append" not in executor, "executor inserts a receipt itself")
    gate.check("Store and Instance are dropped before any receipt." in executor, "receipt is written while the store is live")
    gate.check("step_receipt_append" in receipt and "INSERT INTO" not in receipt, "receipt helper does not use the SQL function")
    gate.check("outcome=trap" in firewall or '"trap"' in firewall, "firewall has no trap outcome")
    execute = step_sql.split("CREATE FUNCTION pgagent_wasm.execute_step", 1)[1].split("ALTER FUNCTION pgagent_wasm.execute_step", 1)[0]
    gate.check("INSERT" not in execute and "step_receipts" not in execute, "execute_step writes a receipt")
    gate.check("executor_unwired" in execute, "execute_step dropped the unwired denial")
    gate.check('"outcome":"trap"' in execute and '"outcome":"denied"' in execute, "typed denials do not pass through")
    gate.check('{"backend_pid":' not in execute, "backend_pid prefix filter is still in execute_step")
    gate.check(admission_context_digest() == budget.CONTEXT, "admission context pin")


def admit_component(gate: Gate, component: bytes, resolver_digest: str) -> tuple[str, dict]:
    info = inspect(component)
    surface = budget.surface_digest(component)
    gate.check(surface == budget.SURFACE, f"surface drifted {surface}")
    admitted = budget.call_function(
        gate.loader,
        "SELECT pgagent_wasm.artifact_admit(%s)",
        build_envelope(component, surface_digest=budget.SURFACE, resolver_digest=resolver_digest),
    )
    expected = str(admission_id(budget.CONTEXT, info["artifact_digest"], CONTRACT_ID))
    gate.check(admitted.get("disposition") == "committed" and admitted.get("admission_id") == expected, f"admit {admitted}")
    budget.cas_put(gate.cas, info["artifact_digest"], component)
    return expected, info


def build_gate() -> Gate:
    gate = Gate()
    try:
        return _build_gate(gate)
    except Exception:
        gate.destroy()
        raise


def _build_gate(gate: Gate) -> Gate:
    static_checks(gate)
    if not budget.toolchain_ready():
        raise AssertionError("toolchain_incomplete")
    package_libs = [
        path
        for path in budget.PACKAGE.rglob("*")
        if path.name in {"pgagent_wasm.dylib", "pgagent_wasm.so"} and path.is_file()
    ]
    gate.check(len(package_libs) == 1, f"package libraries {len(package_libs)}")
    gate.package_before = package_libs[0].read_bytes()
    library = budget.ensure_library()
    helper = budget.ensure_helper()
    guest_dir = budget.SCRATCH / "guests"
    budget.ensure_private(guest_dir)
    echo = budget.compile_core(guest_dir, "wp5-echo", budget.ECHO_WAT, True)
    fuel = budget.compile_core(guest_dir, "wp5-fuel", budget.FUEL_WAT, False)
    race = budget.compile_core(guest_dir, "wp5-race", budget.ECHO_WAT.replace("(i32.const 8192)", "(i32.const 8224)", 1), True)
    pin = budget.compile_core(guest_dir, "wp5-pin", budget.ECHO_WAT.replace("(i32.const 8192)", "(i32.const 8208)", 1), True)
    gate.check(race != echo and pin != echo and pin != race, "mutated guests matched the original bytes")
    cwasm = {
        "echo": budget.precompile(helper, echo, "wp5-echo"),
        "fuel": budget.precompile(helper, fuel, "wp5-fuel"),
        "race": budget.precompile(helper, race, "wp5-race"),
        "pin": budget.precompile(helper, pin, "wp5-pin"),
    }
    manifest = __import__("json").loads(budget.RUNTIME_MANIFEST.read_text(encoding="utf-8"))
    gate.engine = manifest["engine_fingerprint"]
    gate.compiler = manifest["compiler_options_digest"]
    gate.cas = budget.SCRATCH / "cas"
    budget.ensure_private(gate.cas)
    for name, payload in cwasm.items():
        budget.cas_put(gate.cas, budget.sha256(payload), payload)
    gate.cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g5-executor-firewall")
    gate.check((gate.cluster.root.stat().st_mode & 0o777) == 0o700, "scratch cluster root mode")
    budget.stage_library(gate.cluster, library)
    registry = migrations._load_step_registry(profile="g5")
    gate.bootstrap = gate.cluster.connect()
    gate.handles.append(gate.bootstrap)
    _version, version_num = migrations._check_server_version(gate.bootstrap)
    gate.check(version_num == 180004, f"server version {version_num}")
    applied = migrations._apply_registered_steps(gate.bootstrap, registry)
    gate.check(applied == list(migrations.G5_REQUIRED_VERSIONS), f"applied chain {applied}")
    with gate.bootstrap.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.requests")
        gate.requests_before = int(cursor.fetchone()[0])
        cursor.execute(
            "ALTER DATABASE " + gate.cluster.database + " SET pgagent_wasm.cas_root = %s",
            (str(gate.cas),),
        )
    gate.bootstrap.commit()
    gate.bootstrap.close()
    gate.handles.remove(gate.bootstrap)
    gate.bootstrap = gate.cluster.connect()
    gate.handles.append(gate.bootstrap)
    with gate.bootstrap.cursor() as cursor:
        cursor.execute("LOAD 'pgagent_wasm'")
        cursor.execute("SELECT current_setting('pgagent_wasm.cas_root', true)")
        current = cursor.fetchone()[0]
    gate.bootstrap.commit()
    gate.check(current == str(gate.cas), f"cas root GUC is {current!r}")
    gate.loader_login = "v29t_" + uuid.uuid4().hex[:12]
    gate.executor_login = "v29t_" + uuid.uuid4().hex[:12]
    with gate.bootstrap.cursor() as cursor:
        for login, group in (
            (gate.loader_login, "v29_loader_admin"),
            (gate.executor_login, "v29_wasm_executor"),
        ):
            cursor.execute(
                "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            )
            cursor.execute("GRANT " + group + " TO " + login)
    gate.bootstrap.commit()
    migration_login = "v29t_" + uuid.uuid4().hex[:12]
    with gate.bootstrap.cursor() as cursor:
        cursor.execute(
            "CREATE ROLE " + migration_login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
        )
        cursor.execute("GRANT v29_migration_admin TO " + migration_login)
    gate.bootstrap.commit()
    migration = gate.cluster.connect(login=migration_login)
    gate.handles.append(migration)
    contract = __import__("json").loads(budget.CONTRACT_PATH.read_text(encoding="utf-8"))
    registered = budget.call_function(
        migration,
        "SELECT pgagent_wasm.expected_contract_register(%s)",
        budget.dumps(
            {
                "contract_document_digest": budget.sha256(budget.CONTRACT_PATH.read_bytes()),
                "contract_id": CONTRACT_ID,
                "expected_surface_digest": contract["expected_surface_digest"],
                "expected_wit_source_digest": contract["expected_wit_source_digest"],
                "package": "pgagent:fiber-core",
                "parser_coordinate": budget.PARSER,
                "surface_model_version": 1,
                "v": 1,
                "version": "1.0.0",
                "world": "fiber",
            }
        ),
    )
    gate.check(registered.get("disposition") == "committed", f"contract register {registered}")
    gate.loader = gate.cluster.connect(login=gate.loader_login)
    gate.handles.append(gate.loader)
    gate.admission, info = admit_component(gate, echo, budget.RESOLVER_DIGEST)
    gate.abi = info["abi_coordinate"]
    gate.check(gate.abi == budget.ABI, f"abi {gate.abi}")
    gate.logical = budget.logical_id("wp5-main")
    approved = budget.call_function(
        gate.loader,
        "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)",
        budget.execution_envelope(gate.admission, echo, gate.logical, budget.BUILDER),
    )
    gate.check(approved.get("disposition") == "committed", f"approve {approved}")
    gate.approval = approved["approval_id"]
    digests = {name: budget.sha256(payload) for name, payload in cwasm.items()}
    with gate.bootstrap.cursor() as cursor:
        budget.insert_artifact(cursor, gate.logical, gate.admission, info["artifact_digest"], info["artifact_digest"])
        gate.echo_build = budget.insert_build(cursor, "wp5-main-echo", gate.logical, gate.engine, gate.compiler, digests["echo"])
        budget.insert_attestation(cursor, "wp5-main-echo", gate.echo_build, gate.logical, digests["echo"], gate.approval, budget.BUILDER)
        gate.fuel_build = budget.insert_build(cursor, "wp5-main-fuel", gate.logical, gate.engine, gate.compiler, digests["fuel"])
        budget.insert_attestation(cursor, "wp5-main-fuel", gate.fuel_build, gate.logical, digests["fuel"], gate.approval, budget.BUILDER)
    gate.bootstrap.commit()
    gate.race_component = race
    gate.race_admission, race_info = admit_component(gate, race, budget.RESOLVER_DIGEST)
    gate.race_artifact_digest = race_info["artifact_digest"]
    gate.race_cwasm_digest = digests["race"]
    gate.pin_logical = budget.logical_id("wp5-pin")
    pin_admission, pin_info = admit_component(gate, pin, FAKE_RESOLVER)
    gate.pin_admission = pin_admission
    with gate.bootstrap.cursor() as cursor:
        budget.insert_artifact(cursor, gate.pin_logical, pin_admission, pin_info["artifact_digest"], pin_info["artifact_digest"])
        gate.pin_build = budget.insert_build(cursor, "wp5-pin", gate.pin_logical, gate.engine, gate.compiler, digests["pin"])
    gate.bootstrap.commit()
    gate.executor = gate.cluster.connect(login=gate.executor_login)
    gate.handles.append(gate.executor)
    return gate


def finish(gate: Gate) -> None:
    with gate.bootstrap.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.requests")
        requests_after = int(cursor.fetchone()[0])
    gate.bootstrap.commit()
    gate.check(requests_after == gate.requests_before, "executor wrote v29_cordis.requests")
    package_libs = [
        path
        for path in budget.PACKAGE.rglob("*")
        if path.name in {"pgagent_wasm.dylib", "pgagent_wasm.so"} and path.is_file()
    ]
    gate.check(package_libs[0].read_bytes() == gate.package_before, "wp1 package library was overwritten")
    gate.check((gate.cluster.root.stat().st_mode & 0o777) == 0o700, "scratch mode drifted")


def main() -> int:
    use_wp5_scratch()
    gate: Gate | None = None
    try:
        gate = build_gate()
        from test_wasm_executor import (
            section_cancel,
            section_concurrency,
            section_fatal,
            section_fault,
            section_fuel,
            section_ok,
            section_pin,
            section_restart,
            section_rollback,
        )

        section_ok(gate)
        section_fuel(gate)
        section_rollback(gate)
        section_fault(gate)
        section_pin(gate)
        section_cancel(gate)
        section_fatal(gate)
        section_concurrency(gate)
        section_restart(gate)
        finish(gate)
        proof = gate.cluster
        cases = gate.cases
        gate.destroy()
        gate = None
        if not migrations._cleanup_proof_ok(proof.cleanup_proof):
            raise AssertionError(f"cleanup {proof.cleanup_proof}")
        print(f"[passed] v29 g5 executor firewall; cases={cases}")
        return 0
    except Exception as exc:
        traceback.print_exc()
        cases = 0 if gate is None else gate.cases
        print(f"[failed] v29 g5 executor firewall; cases={cases}; {exc}", file=sys.stderr)
        return 1
    finally:
        if gate is not None:
            try:
                gate.destroy()
            except Exception:
                traceback.print_exc()


if __name__ == "__main__":
    sys.exit(main())
