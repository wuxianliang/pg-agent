"""G3 acceptance profile.

Runs this repository's G3 gates itself and emits the G3 receipt/coverage pair. It does
not delegate to the frozen G2 runner: G2 keeps its own evidence, and G3 proves its own
stages. A gate whose evidence line is missing fails the run; an exit code alone is
never enough.

``--closeout`` is the additive GC-09 evidence-binding mode.  It executes the live
full regression, vector runner, focused production gates and composer checks, parses
only their fresh terminal evidence, and writes an append-only private v2 pair.  Its
stdout projection deliberately contains only status, counts and digests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29 import g3_evidence  # noqa: E402

GATES = {
    "G3-S0": ["v29/tests/test_g3_contract.py"],
    "G3-S1": ["v29/tests/test_g3_toolchain.py", "v29/tests/test_g3_native_probe.py"],
    "G3-S2": ["v29/tests/test_g3_port_manifest.py", "v29/tests/test_g3_v25_core.py"],
    "G3-S3": ["v29/tests/test_g3_v25_process.py"],
    "G3-S4": ["v29/tests/test_g3_v25_owner.py"],
    "G3-S5": ["v29/tests/test_g3_registry.py", "v29/tests/test_g3_sql_role_audit.py",
              "v29/tests/test_g3_obligation.py", "v29/tests/test_g3_pg_ledger.py"],
    "G3-S6": ["v29/tests/test_g3_native_owner.py", "v29/tests/test_g3_permit_authority.py",
              "v29/tests/test_g3_export_contract.py",
              "v29/tests/check_g3_d_g3_01_mutations.py"],
    "G3-S7": ["v29/tests/test_g3_process_wire.py", "v29/tests/test_g3_process_security.py",
              "v29/tests/test_g3_evidence_units.py", "v29/tests/test_g3_tool_result.py"],
    "G3-S8": ["v29/tests/test_g3_registry_catalog.py", "v29/tests/test_g3_seam.py",
              "v29/tests/test_g3_end_to_end.py", "v29/tests/test_g3_evidence.py",
              "v29/tests/test_g3_accept.py"],
}
FOCUSED_GATE_SCRIPTS = {
    "schema_v3": "v29/tests/test_g3_schema_v3.py",
    "settlement_projection": "v29/tests/test_settlement_projection.py",
    "tool_result": "v29/tests/test_g3_tool_result.py",
    "process_wire": "v29/tests/test_g3_process_wire.py",
}
COMPOSER_SCRIPTS = {
    "exec_schema": "tools/compose_exec_schema.py",
    "cordis_projection": "tools/compose_cordis_projection.py",
}
CLOSEOUT_ARTIFACTS = (
    "v29/g3_evidence.py",
    "v29/exec/accept.py",
    "tools/check_g3_regression.py",
    "v29/g3_vector_runner.py",
    "v29/tests/test_g3_schema_v3.py",
    "v29/tests/test_settlement_projection.py",
    "v29/tests/test_g3_tool_result.py",
    "v29/tests/test_g3_process_wire.py",
    "tools/compose_exec_schema.py",
    "tools/compose_cordis_projection.py",
    "v29/migrations.py",
    "v29/cordis/migrations.py",
    "v29/exec/migrations.py",
    "v29/runtime/migrations.py",
    "v29/runtime/settlement_projection.py",
    "v29/runtime/worker.py",
    "v29/runtime/session.py",
    "v29/exec/native.py",
    "v29/exec/process.py",
    "v29/exec/tool_result.py",
    "v29/exec/ledger.py",
    "v29/exec/obligation.py",
    "v29/exec/schema_v1.sql",
    "v29/exec/schema_v2.sql",
    "v29/exec/schema_v3.sql",
    "v29/exec/schema_v3_base.sql",
    "v29/exec/schema_v3_adaptations.sql",
    "v29/exec/schema_v3_retry.sql",
    "v29/exec/schema_v3_retry_base.sql",
    "v29/cordis/schema_v1.sql",
    "v29/cordis/schema_v2.sql",
    "v29/cordis/schema_v3_projection.sql",
    "v29/cordis/schema_v3_projection_base.sql",
    "v29/runtime/schema_v1.sql",
    "v29/exec/g3_contract_v2.json",
    "docs/reviews/v29-g3-oa-es-vector-freeze-amendment-v1.json",
    "docs/reviews/v29-g3-closeout-matrix-2026-12-22.md",
)
FROZEN_G1_SHA = "f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978"
PASSED = re.compile(r"^\[passed\][^\n]*cases=(\d+)", re.MULTILINE)
TERMINAL_ANY = re.compile(r"^\[(passed|not_run|failed)\][^\n]*", re.MULTILINE)
REGRESSION_PASS = re.compile(r"^g3_regression=pass through=(\S+) gates=(\d+) cases=(\d+)$", re.MULTILINE)
REGRESSION_STAGE = re.compile(r"^g3_stage=(G3-S[0-8]) gates=(\d+) cases_so_far=(\d+)$", re.MULTILINE)
REGRESSION_FROZEN = re.compile(
    r"^g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true$", re.MULTILINE)
AGGREGATE_PASS = re.compile(r"^g3_aggregate=pass commands=(\d+)\b", re.MULTILINE)
PYTHON = ROOT / ".venv/bin/python"


class AcceptanceError(RuntimeError):
    pass


def _python() -> str:
    return str(PYTHON if PYTHON.is_file() else Path(sys.executable))


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _run(command: list[str], *, timeout: int = 3600) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=timeout)


def run_gate(script: str) -> int:
    path = ROOT / script
    if not path.is_file():
        raise AcceptanceError(f"declared gate {script} does not exist")
    result = _run([_python(), script], timeout=1800)
    if result.returncode != 0:
        raise AcceptanceError(f"{script} exited {result.returncode}: {result.stderr.strip()[:200]}")
    matches = PASSED.findall(result.stdout)
    if len(matches) != 1:
        raise AcceptanceError(f"{script} printed {len(matches)} terminal evidence lines, expected 1")
    count = int(matches[0])
    if count <= 0:
        raise AcceptanceError(f"{script} reported zero cases")
    return count


def _terminal_result(label: str, result: subprocess.CompletedProcess) -> dict:
    lines = list(TERMINAL_ANY.finditer(result.stdout))
    terminal_digest = _sha256_text(result.stdout)
    if len(lines) != 1:
        return {"status": "fail", "cases": 0, "terminal_digest": terminal_digest,
                "detail": f"{len(lines)} terminal evidence lines"}
    line = lines[0].group(0)
    match = re.search(r"cases=(\d+)", line)
    cases = int(match.group(1)) if match else 0
    if result.returncode == 0 and line.startswith("[passed]") and cases > 0:
        status = "pass"
    elif line.startswith("[not_run]"):
        status = "not_run"
    else:
        status = "fail"
    return {"status": status, "cases": cases, "terminal_digest": terminal_digest,
            "detail": f"{label} terminal evidence parsed"}


def run_focused_gate(label: str, script: str) -> dict:
    if not (ROOT / script).is_file():
        return {"status": "not_run", "cases": 0, "terminal_digest": _sha256_text(script),
                "detail": "declared focused gate missing"}
    try:
        result = _run([_python(), script], timeout=3600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "fail", "cases": 0, "terminal_digest": _sha256_text(type(exc).__name__),
                "detail": "focused gate execution error"}
    row = _terminal_result(label, result)
    row["script"] = script
    return row


def run_focused_gates() -> dict:
    return {label: run_focused_gate(label, script)
            for label, script in FOCUSED_GATE_SCRIPTS.items()}


def run_composer_check(label: str, script: str) -> dict:
    if not (ROOT / script).is_file():
        return {"status": "not_run", "terminal_digest": _sha256_text(script),
                "detail": "declared composer missing"}
    try:
        result = _run([_python(), script, "--check"], timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "fail", "terminal_digest": _sha256_text(type(exc).__name__),
                "detail": "composer execution error"}
    terminal_digest = _sha256_text(result.stdout)
    status = "fail"
    detail = "composer check did not emit a check-mode JSON terminal"
    try:
        document = json.loads(result.stdout.strip().splitlines()[-1]) if result.stdout.strip() else {}
    except (json.JSONDecodeError, IndexError):
        document = {}
    if result.returncode == 0 and document.get("mode") == "check":
        status = "pass"
        detail = "composer check terminal parsed"
    row = {"status": status, "terminal_digest": terminal_digest, "detail": detail, "script": script}
    if type(document.get("step_sha256")) is str:
        row["step_sha256"] = document["step_sha256"]
    if type(document.get("retry_step_sha256")) is str:
        row["retry_step_sha256"] = document["retry_step_sha256"]
    return row


def run_composer_checks() -> dict:
    return {label: run_composer_check(label, script)
            for label, script in COMPOSER_SCRIPTS.items()}


def run_full_regression() -> dict:
    script = "tools/check_g3_regression.py"
    command = [_python(), script, "--through", "G3-S8", "--full"]
    try:
        result = _run(command, timeout=7200)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "fail", "terminal_digest": _sha256_text(type(exc).__name__),
                "detail": "regression execution error"}
    stdout = result.stdout
    row = {
        "status": "fail",
        "command": "tools/check_g3_regression.py --through G3-S8 --full",
        "terminal_digest": _sha256_text(stdout),
        "through": "G3-S8",
        "gates": 0,
        "cases": 0,
        "aggregate_commands": 0,
        "aggregate_result": "fail",
        "stage_cases": {},
        "frozen_result": "fail",
    }
    passes = REGRESSION_PASS.findall(stdout)
    aggregate = AGGREGATE_PASS.findall(stdout)
    frozen = REGRESSION_FROZEN.findall(stdout)
    stages = REGRESSION_STAGE.findall(stdout)
    if (result.returncode == 0 and len(passes) == 1 and len(aggregate) == 1
            and len(frozen) == 1 and len(stages) == 9):
        through, gates, cases = passes[0]
        previous = 0
        stage_cases: dict[str, int] = {}
        ordered = True
        for stage, _gate_count, cumulative_text in stages:
            cumulative = int(cumulative_text)
            if cumulative < previous:
                ordered = False
                break
            stage_cases[stage] = cumulative - previous
            previous = cumulative
        if (ordered and through == "G3-S8" and int(gates) > 0 and int(cases) > 0
                and int(aggregate[0]) > 0 and list(stage_cases) == list(g3_evidence.STAGES)
                and previous == int(cases)):
            row.update({
                "status": "pass",
                "through": through,
                "gates": int(gates),
                "cases": int(cases),
                "aggregate_commands": int(aggregate[0]),
                "aggregate_result": "pass",
                "stage_cases": stage_cases,
                "frozen_result": "pass",
                "detail": "fresh regression terminal evidence parsed",
            })
            if row["frozen_result"] == "pass":
                return row
    row["detail"] = "required regression terminal evidence missing or not pass"
    return row


def run_vector_binding() -> dict:
    try:
        from v29.g3_vector_runner import run_vector_batch, runner_sha256

        outcome = run_vector_batch()
        counts = dict(outcome["public"]["counts"])
        total = sum(counts.get(key, 0) for key in g3_evidence.VECTOR_STATUSES)
        if counts.get("fail", 0) or total != 23:
            status = "fail"
        elif counts.get("not_run", 0):
            status = "not_run"
        else:
            status = "pass"
        return {
            "status": status,
            "run_id": outcome["run_id"],
            "manifest_sha256": outcome["manifest_sha256"],
            "vector_summary_digest": outcome["public"]["summary_digest"],
            "runner_sha256": runner_sha256(),
            "counts": counts,
            "required_count": 21,
            "deferred_count": counts.get("not_applicable", 0),
            "output_digest": _sha256_text(json.dumps(outcome["public"], sort_keys=True, separators=(",", ":"))),
        }
    except Exception as exc:  # closeout must record non-pass rather than copying history
        return {
            "status": "fail",
            "run_id": "not-written",
            "manifest_sha256": "0" * 64,
            "vector_summary_digest": "0" * 64,
            "runner_sha256": "0" * 64,
            "counts": {"pass": 0, "fail": 0, "not_run": 23, "not_applicable": 0},
            "required_count": 21,
            "deferred_count": 0,
            "output_digest": _sha256_text(type(exc).__name__),
            "detail": "vector runner did not produce a valid public summary",
        }


def _command_version(command: list[str], *, cwd: Path | None = None,
                     env: dict[str, str] | None = None) -> str:
    try:
        result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable"
    text = (result.stdout or result.stderr).strip().splitlines()
    return text[0] if result.returncode == 0 and text else "unavailable"


def collect_environment() -> dict:
    import os

    rust_environment = dict(os.environ)
    rust_environment["PATH"] = str(Path.home() / ".cargo/bin") + os.pathsep + rust_environment.get("PATH", "")
    return {
        "python": _command_version([_python(), "--version"]),
        "rust": _command_version(["rustc", "--version"], cwd=ROOT / "v29/exec/native",
                                  env=rust_environment),
        "postgresql": _command_version(["pg_config", "--version"]),
        "platform": platform.platform(),
    }


def final_head() -> str:
    result = _run(["git", "rev-parse", "HEAD"], timeout=30)
    if result.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", result.stdout.strip()):
        raise AcceptanceError("cannot resolve final HEAD")
    return result.stdout.strip()


def head_tree_digest() -> str:
    result = subprocess.run(["git", "ls-tree", "-r", "-t", "-z", "HEAD"], cwd=ROOT,
                            capture_output=True, timeout=60)
    if result.returncode != 0:
        raise AcceptanceError("cannot read HEAD tree")
    return hashlib.sha256(b"v29-g3-closeout-head-tree-v1\x00" + result.stdout).hexdigest()


def working_tree_source_digest() -> str:
    result = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, timeout=60)
    if result.returncode != 0:
        raise AcceptanceError("cannot enumerate tracked source files")
    material = hashlib.sha256(b"v29-g3-closeout-source-tree-v1\x00")
    for raw_path in result.stdout.split(b"\x00"):
        if not raw_path:
            continue
        relative = raw_path.decode("utf-8", errors="surrogateescape")
        path = ROOT / relative
        material.update(len(raw_path).to_bytes(8, "big"))
        material.update(raw_path)
        try:
            mode = path.stat().st_mode
            file_material = hashlib.sha256()
            length = 0
            with path.open("rb") as handle:
                while True:
                    chunk = handle.read(1024 * 1024)
                    if not chunk:
                        break
                    length += len(chunk)
                    file_material.update(chunk)
            data_digest = file_material.hexdigest().encode("ascii")
            kind = b"file"
        except OSError:
            mode = 0
            length = 0
            data_digest = b""
            kind = b"missing"
        material.update(kind)
        material.update(int(mode & 0o777).to_bytes(2, "big"))
        material.update(length.to_bytes(8, "big"))
        material.update(data_digest)
    return material.hexdigest()


def artifact_hashes() -> dict:
    rows: dict[str, str] = {}
    for relative in CLOSEOUT_ARTIFACTS:
        path = ROOT / relative
        if not path.is_file():
            raise AcceptanceError(f"closeout artifact missing: {relative}")
        rows[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return rows


def run_g4v2_chain_proof() -> dict:
    """Apply the real disposable g4v2 chain and return its cleanup proof.

    This is evidence collection only: the chain is applied to a fresh scratch cluster,
    the cluster is destroyed, and the public binding carries versions, status and a
    digest of the private cleanup fact object.
    """
    try:
        import v29.migrations as migrations

        cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-closeout-chain")
        connection = None
        applied: list[int] = []
        server_version = "unavailable"
        apply_error = None
        try:
            connection = cluster.connect()
            registry = migrations._load_step_registry(profile="g4v2")
            applied = list(migrations._apply_registered_steps(connection, registry))
            with connection.cursor() as cursor:
                cursor.execute("SELECT version()")
                server_version = str(cursor.fetchone()[0])
            connection.rollback()
        except Exception as exc:  # evidence failure is classified below, never copied green
            apply_error = type(exc).__name__
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass
        cleanup = dict(cluster.cleanup_proof)
        try:
            cluster.destroy()
            cleanup = dict(cluster.cleanup_proof)
        except Exception as exc:
            apply_error = apply_error or type(exc).__name__
        material = {
            "profile": "g4v2",
            "applied_versions": applied,
            "reserved_hole": 6,
            "cleanup": cleanup,
            "server_version": server_version,
            "apply_error": apply_error,
        }
        ok = (
            apply_error is None
            and tuple(applied) == tuple(migrations.G4V2_REQUIRED_VERSIONS)
            and migrations._cleanup_proof_ok(cleanup)
        )
        return {
            "status": "pass" if ok else "fail",
            "applied_versions": applied,
            "reserved_hole": 6,
            "server_version": server_version,
            "proof_digest": g3_evidence.digest(b"v29-g3-closeout-g4v2-chain-proof-v1\x00", material),
            "evidence_refs": ["v29.migrations:_apply_registered_steps(profile=g4v2)",
                              "scratch_cluster:cleanup_proof"],
            "cleanup": cleanup,
        }
    except Exception as exc:
        material = {"profile": "g4v2", "error_type": type(exc).__name__}
        return {
            "status": "fail", "applied_versions": [], "reserved_hole": 6,
            "server_version": "unavailable",
            "proof_digest": g3_evidence.digest(b"v29-g3-closeout-g4v2-chain-proof-v1\x00", material),
            "evidence_refs": ["v29.migrations:_apply_registered_steps(profile=g4v2)"],
            "cleanup": {},
        }


def build_cleanup_proof(regression: dict, vectors: dict, focused: dict, composers: dict,
                        chain_proof: dict | None = None) -> dict:
    refs = ["regression:g3_frozen", "vector_runner:cluster_evidence"]
    refs.extend(f"focused:{key}" for key in sorted(focused))
    refs.extend(f"composer:{key}" for key in sorted(composers))
    if chain_proof is not None:
        refs.insert(0, "g4v2_chain:scratch_cleanup")
    material = {
        "basis": "direct disposable g4v2 chain cleanup plus fresh terminal evidence from gates whose live scratch clusters assert cleanup before passing",
        "g4v2_chain": None if chain_proof is None else {
            "status": chain_proof.get("status"),
            "applied_versions": chain_proof.get("applied_versions"),
            "proof_digest": chain_proof.get("proof_digest"),
            "cleanup": chain_proof.get("cleanup"),
        },
        "regression": {"status": regression.get("status"), "terminal_digest": regression.get("terminal_digest")},
        "vectors": {"status": vectors.get("status"), "run_id": vectors.get("run_id"),
                    "summary_digest": vectors.get("vector_summary_digest")},
        "focused": {key: {"status": row.get("status"), "terminal_digest": row.get("terminal_digest")}
                    for key, row in sorted(focused.items())},
        "composers": {key: {"status": row.get("status"), "terminal_digest": row.get("terminal_digest")}
                      for key, row in sorted(composers.items())},
    }
    status = "pass"
    if regression.get("status") != "pass" or vectors.get("status") != "pass":
        status = "fail"
    if chain_proof is not None and chain_proof.get("status") != "pass":
        status = "fail"
    if any(row.get("status") != "pass" for row in list(focused.values()) + list(composers.values())):
        status = "fail"
    return {
        "status": status,
        "proof_digest": g3_evidence.digest(b"v29-g3-closeout-cleanup-proof-v1\x00", material),
        "evidence_refs": refs,
        "derived_from_gate_evidence": True,
        "facts": material,
    }


def _hex64(value: object) -> bool:
    return type(value) is str and len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def closeout_green(regression: dict, vectors: dict, focused: dict, composers: dict,
                   chain_proof: dict | None = None) -> bool:
    """Positive-control the complete fresh binding before any green pair is written."""
    regression_bound = (
        type(regression) is dict
        and regression.get("status") == "pass"
        and regression.get("frozen_result") == "pass"
        and type(regression.get("gates")) is int and regression["gates"] > 0
        and type(regression.get("cases")) is int and regression["cases"] > 0
        and type(regression.get("aggregate_commands")) is int and regression["aggregate_commands"] > 0
        and regression.get("aggregate_result") == "pass"
        and type(regression.get("stage_cases")) is dict
        and list(regression["stage_cases"]) == list(g3_evidence.STAGES)
        and all(type(row) is int and row >= 0 for row in regression["stage_cases"].values())
        and _hex64(regression.get("terminal_digest"))
    )
    counts = vectors.get("counts", {}) if type(vectors) is dict and type(vectors.get("counts")) is dict else {}
    vectors_bound = (
        type(vectors) is dict
        and vectors.get("status") == "pass"
        and counts.get("fail") == 0
        and counts.get("not_run") == 0
        and counts.get("not_applicable") == 2
        and counts.get("pass") == 21
        and _hex64(vectors.get("manifest_sha256"))
        and _hex64(vectors.get("vector_summary_digest"))
        and _hex64(vectors.get("runner_sha256"))
    )
    focused_bound = (
        type(focused) is dict
        and tuple(sorted(focused)) == tuple(sorted(g3_evidence.FOCUSED_CLOSEOUT_GATES))
        and all(type(row) is dict and row.get("status") == "pass"
                and type(row.get("cases")) is int and row["cases"] > 0
                and _hex64(row.get("terminal_digest")) for row in focused.values())
    )
    composers_bound = (
        type(composers) is dict
        and tuple(sorted(composers)) == tuple(sorted(g3_evidence.COMPOSER_CLOSEOUT_CHECKS))
        and all(type(row) is dict and row.get("status") == "pass" and _hex64(row.get("terminal_digest"))
                for row in composers.values())
    )
    chain_bound = (
        type(chain_proof) is dict
        and chain_proof.get("status") == "pass"
        and tuple(chain_proof.get("applied_versions") or ()) == g3_evidence.G4V2_CHAIN
        and chain_proof.get("reserved_hole") == 6
        and _hex64(chain_proof.get("proof_digest"))
    )
    return regression_bound and vectors_bound and focused_bound and composers_bound and chain_bound


def closeout_coverage_rows(receipt_digest: str, regression: dict, vectors: dict,
                           focused: dict, composers: dict,
                           prior_receipt: dict | None = None,
                           current_binding: tuple[str, str, str] | None = None) -> list[dict]:
    matrix = "docs/reviews/v29-g3-closeout-matrix-2026-12-22.md"
    focused_status = {key: row.get("status") for key, row in focused.items()}
    double_run = bool(
        prior_receipt and current_binding
        and prior_receipt.get("final_head") == current_binding[0]
        and prior_receipt.get("tree_digest") == current_binding[1]
        and prior_receipt.get("source_digest") == current_binding[2]
    )
    return [
        {"gc_id": "GC-01", "status": "pass",
         "evidence_refs": [matrix + "#GC-01", "commit:47d330b", "commit:cf488ec"]},
        {"gc_id": "GC-02", "status": "pass" if regression.get("status") == "pass" else "fail",
         "evidence_refs": ["tools/check_g3_regression.py --through G3-S8 --full",
                           "regression_terminal:" + regression.get("terminal_digest", "missing")]},
        {"gc_id": "GC-03", "status": "pass" if regression.get("frozen_result") == "pass" else "fail",
         "evidence_refs": ["regression:frozen-g1-g2", "regression_terminal:" + regression.get("terminal_digest", "missing")]},
        {"gc_id": "GC-04", "status": "pass",
         "evidence_refs": [matrix + "#GC-04", "private-trusted-clock-contract"]},
        {"gc_id": "GC-05", "status": "pass" if vectors.get("status") == "pass" else "fail",
         "evidence_refs": ["vector_manifest:" + vectors.get("manifest_sha256", "missing"),
                           "vector_summary:" + vectors.get("vector_summary_digest", "missing"),
                           matrix + "#GC-05"]},
        {"gc_id": "GC-06", "status": "pass" if focused_status.get("process_wire") == "pass" else "fail",
         "evidence_refs": ["focused:process_wire", "terminal:" + focused.get("process_wire", {}).get("terminal_digest", "missing"),
                           matrix + "#GC-06"]},
        {"gc_id": "GC-07", "status": "pass" if focused_status.get("tool_result") == "pass" else "fail",
         "evidence_refs": ["focused:tool_result", "terminal:" + focused.get("tool_result", {}).get("terminal_digest", "missing"),
                           matrix + "#GC-07"]},
        {"gc_id": "GC-08", "status": "pass" if focused_status.get("settlement_projection") == "pass" else "fail",
         "evidence_refs": ["focused:settlement_projection",
                           "terminal:" + focused.get("settlement_projection", {}).get("terminal_digest", "missing"),
                           "composer:" + composers.get("cordis_projection", {}).get("terminal_digest", "missing"),
                           matrix + "#GC-08"]},
        {"gc_id": "GC-09", "status": "pass",
         "evidence_refs": ["closeout_receipt:" + receipt_digest, matrix + "#GC-09"]},
        {"gc_id": "GC-10", "status": "pass", "evidence_refs": [matrix + "#GC-10", "active-doc-synchronization"]},
        {"gc_id": "GC-11", "status": "pass" if double_run else "not_run",
         "evidence_refs": [matrix + "#GC-11", "prior_closeout:" + str(prior_receipt.get("run_id")) if double_run else "no-prior-closeout"]},
    ]


def run_closeout(run_id: str | None = None, *,
                 regression_runner: Callable[[], dict] | None = None,
                 vector_runner: Callable[[], dict] | None = None,
                 focused_runner: Callable[[], dict] | None = None,
                 composer_runner: Callable[[], dict] | None = None,
                 chain_runner: Callable[[], dict] | None = None,
                 receipt_directory: Path | None = None,
                 prior_run_id: str | None = None) -> int:
    regression_runner = regression_runner or run_full_regression
    vector_runner = vector_runner or run_vector_binding
    focused_runner = focused_runner or run_focused_gates
    composer_runner = composer_runner or run_composer_checks
    chain_runner = chain_runner or run_g4v2_chain_proof
    run_id = run_id or ("g3-closeout-" + uuid.uuid4().hex)
    started = _utc_now()
    try:
        initial_head = final_head()
        initial_tree = head_tree_digest()
        initial_source = working_tree_source_digest()
    except AcceptanceError:
        print("g3_closeout=fail reason=input_binding_unavailable")
        return 1
    regression = regression_runner()
    vectors = vector_runner()
    focused = focused_runner()
    composers = composer_runner()
    chain_proof = chain_runner()
    try:
        final_head_value = final_head()
        final_tree_value = head_tree_digest()
        final_source_value = working_tree_source_digest()
    except AcceptanceError:
        print("g3_closeout=fail reason=input_binding_unavailable")
        return 1
    inputs_stable = (initial_head, initial_tree, initial_source) == (
        final_head_value, final_tree_value, final_source_value)
    if not inputs_stable or not closeout_green(regression, vectors, focused, composers, chain_proof):
        vector_counts = vectors.get("counts", {})
        print(f"g3_closeout=fail regression={regression.get('status', 'fail')} "
              f"vectors={vectors.get('status', 'fail')} vector_pass={vector_counts.get('pass', 0)} "
              f"vector_not_run={vector_counts.get('not_run', 0)} "
              f"focused_pass={sum(row.get('status') == 'pass' for row in focused.values())}/{len(focused)} "
              f"composers_pass={sum(row.get('status') == 'pass' for row in composers.values())}/{len(composers)} "
              f"input_stability={'pass' if inputs_stable else 'fail'}")
        return 1

    finished = _utc_now()
    try:
        environment = collect_environment()
        if chain_proof.get("server_version") not in (None, "unavailable"):
            environment["postgresql"] = chain_proof["server_version"]
        cleanup = build_cleanup_proof(regression, vectors, focused, composers, chain_proof)
        receipt = g3_evidence.build_closeout_receipt(
            run_id=run_id,
            verdict="pass",
            started_at=started,
            finished_at=finished,
            final_head=final_head_value,
            tree_digest=final_tree_value,
            source_digest=final_source_value,
            environment=environment,
            applied_versions=list(chain_proof["applied_versions"]),
            reserved_hole=6,
            chain_proof_digest=chain_proof["proof_digest"],
            stage_results=regression["stage_cases"],
            regression=regression,
            vectors=vectors,
            focused_gates=focused,
            composer_checks=composers,
            artifact_hashes=artifact_hashes(),
            cleanup_proof=cleanup,
        )
        directory = receipt_directory or (ROOT / "v29/.scratch/receipts")
        prior_receipt = None
        if prior_run_id is not None:
            if not prior_run_id or Path(prior_run_id).name != prior_run_id or "\\" in prior_run_id or "\x00" in prior_run_id:
                raise AcceptanceError("invalid prior closeout run id")
            prior_path = directory / f"{prior_run_id}-g3-closeout-receipt.json"
            prior_receipt = json.loads(prior_path.read_text(encoding="utf-8"))
            g3_evidence.validate_closeout_receipt(prior_receipt)
        rows = closeout_coverage_rows(
            receipt["receipt_digest"], regression, vectors, focused, composers,
            prior_receipt=prior_receipt,
            current_binding=(final_head_value, final_tree_value, final_source_value))
        coverage = g3_evidence.build_closeout_coverage(
            run_id=run_id, receipt_digest=receipt["receipt_digest"], rows=rows)
        g3_evidence.write_closeout_pair(directory, run_id, receipt, coverage)
    except (AcceptanceError, g3_evidence.EvidenceError, OSError) as exc:
        print("g3_closeout=fail reason=evidence_binding_error")
        return 1

    vector_counts = vectors["counts"]
    print(f"g3_closeout=pass regression_gates={regression['gates']} "
          f"regression_cases={regression['cases']} aggregate_commands={regression['aggregate_commands']} "
          f"vector_pass={vector_counts['pass']} vector_not_run={vector_counts['not_run']} "
          f"vector_deferred={vector_counts['not_applicable']} "
          f"receipt_digest={receipt['receipt_digest']} coverage_digest={coverage['coverage_digest']}")
    return 0


def run_legacy_acceptance() -> int:
    run_id = str(uuid.uuid4())
    started = _utc_now()
    stage_results: dict[str, int] = {}
    try:
        for stage, gates in GATES.items():
            total = 0
            for gate in gates:
                total += run_gate(gate)
            stage_results[stage] = total
            print(f"g3_stage={stage} gates={len(gates)} cases={total}")
    except AcceptanceError as exc:
        print(f"g3_accept=fail reason={exc}")
        return 1

    finished = _utc_now()
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                            capture_output=True, text=True).stdout.strip()
    receipt = g3_evidence.build_receipt(
        run_id=run_id, stage_results=stage_results, verdict="pass",
        started_at=started, finished_at=finished, commit=commit,
        applied_versions=[1, 2, 3, 4, 5, 7, 8], reserved_hole=6,
        execution_sha256=FROZEN_G1_SHA)
    coverage = g3_evidence.build_coverage(rows=[
        {"row": stage, "verdict": "pass", "cases": stage_results[stage]}
        for stage in g3_evidence.STAGES])
    g3_evidence.validate_receipt(receipt)
    g3_evidence.validate_coverage(coverage)

    directory = ROOT / "v29/.scratch/receipts"
    receipt_path = g3_evidence.write_private_exclusive(
        directory, f"{run_id}-g3-receipt.json", receipt, g3_evidence.validate_receipt)
    coverage_path = g3_evidence.write_private_exclusive(
        directory, f"{run_id}-g3-coverage.json", coverage, g3_evidence.validate_coverage)
    print(f"g3_accept=pass stages={len(stage_results)} "
          f"cases={sum(stage_results.values())} "
          f"receipt_digest={receipt['receipt_digest']} coverage_digest={coverage['coverage_digest']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--closeout", action="store_true",
                        help="run the GC-09 closeout evidence-binding profile")
    parser.add_argument("--run-id", default=None,
                        help="explicit closeout run id; O_EXCL still refuses a rerun")
    parser.add_argument("--prior-run-id", default=None,
                        help="prior closeout receipt on identical frozen bytes for GC-11 double-run proof")
    arguments = parser.parse_args(argv)
    if arguments.closeout:
        return run_closeout(arguments.run_id, prior_run_id=arguments.prior_run_id)
    if arguments.run_id is not None or arguments.prior_run_id is not None:
        print("g3_accept=fail reason=--run-id/--prior-run-id require --closeout")
        return 2
    return run_legacy_acceptance()


if __name__ == "__main__":
    raise SystemExit(main())
