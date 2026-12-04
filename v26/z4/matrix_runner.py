"""Formal v26-Z4 matrix runner.

The registry is the authority.  This module implements explicit per-row probe
operations, writes the pre-registered per-case evidence layout, and updates
machine-readable case state only after a row has actually executed.  It is
scratch-only spike infrastructure, not production hardening.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time
from typing import Any, Callable

Z4_DIR = Path(__file__).resolve().parent
REPO_ROOT = Z4_DIR.parents[1]
REGISTRY_PATH = Z4_DIR / "case-registry.json"
PGRX_DIR = Z4_DIR / "pgrx"
BUILD_CACHE_DIR = Z4_DIR / "evidence" / "build-cache"
MATRIX_UPDATE_LOG = Z4_DIR / "evidence" / "matrix-updates.jsonl"
HAZARD_TOKEN = "Z4_SCRATCH_ONLY_HAZARD_TOKEN_2026-12-04_NO_PRODUCTION_USE"

sys.path.insert(0, str(Z4_DIR))
from run_checks import (  # noqa: E402
    HarnessError,
    connect,
    exec_sql,
    load_libpq,
    residue_snapshot,
    result_with_sqlstate,
    scan_log,
    sql_literal,
)
from shared.evidence import EvidenceLog, sha256_bytes, sha256_file, utc_now, write_json  # noqa: E402
from shared.pg_scratch import ScratchPostgres  # noqa: E402
from shared.toolchain import offline_env  # noqa: E402


class HarnessBug(RuntimeError):
    """Infrastructure/probe implementation failure; distinct from candidate behavior."""


class CasePredicateFailure(RuntimeError):
    """Internal control flow only; normally runners return facts instead."""


def now_ns() -> int:
    return time.time_ns()


def parse_json_text(text: str | None) -> Any:
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"parse_error": text[:500]}


def json_rows(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def load_registry() -> dict[str, Any]:
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))


def atomic_write_json(path: Path, value: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def update_registry_state(case_id: str, state: str, reason: str, result_path: Path) -> None:
    """Update the machine matrix only after execution has produced result.json."""
    doc = load_registry()
    matches = [case for case in doc["cases"] if case["case_id"] == case_id]
    if len(matches) != 1:
        raise HarnessBug(f"registry case missing or duplicated: {case_id}")
    old_state = matches[0].get("state")
    matches[0]["state"] = state
    matches[0]["state_reason"] = reason
    matches[0]["machine_result_path"] = str(result_path)
    matches[0]["last_executed_at"] = utc_now()
    atomic_write_json(REGISTRY_PATH, doc)
    MATRIX_UPDATE_LOG.parent.mkdir(parents=True, exist_ok=True)
    with MATRIX_UPDATE_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({
            "at": utc_now(),
            "case_id": case_id,
            "old_state": old_state,
            "new_state": state,
            "reason": reason,
            "result_path": str(result_path),
        }, sort_keys=True) + "\n")


def input_hex_u64(value: int) -> str:
    return int(value).to_bytes(8, "little").hex()


def exact_hello_hex(input_bytes: bytes) -> str:
    return (b"z3-hello:" + input_bytes).hex()


def bool_label(value: bool) -> str:
    return "true" if value else "false"


def percentile_nearest(sorted_values: list[float], q: float) -> float:
    if not sorted_values:
        raise ValueError("empty distribution")
    index = max(1, math.ceil(q * len(sorted_values))) - 1
    return sorted_values[index]


def distribution(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0}
    vals = sorted(values)
    q1 = percentile_nearest(vals, 0.25)
    q3 = percentile_nearest(vals, 0.75)
    return {
        "count": len(vals),
        "min": vals[0],
        "median": statistics.median(vals),
        "p90": percentile_nearest(vals, 0.90),
        "max": vals[-1],
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
    }


def linear_regression(xs: list[float], ys: list[float]) -> dict[str, Any]:
    if len(xs) != len(ys) or len(xs) < 2:
        return {"available": False, "reason": "insufficient paired rows"}
    xbar = statistics.fmean(xs)
    ybar = statistics.fmean(ys)
    sxx = sum((x - xbar) ** 2 for x in xs)
    if sxx == 0:
        return {"available": False, "reason": "zero x variance"}
    slope = sum((x - xbar) * (y - ybar) for x, y in zip(xs, ys)) / sxx
    intercept = ybar - slope * xbar
    residuals = [y - (intercept + slope * x) for x, y in zip(xs, ys)]
    return {
        "available": True,
        "slope_ns_per_fuel": slope,
        "intercept_ns": intercept,
        "residual_abs_ns": distribution([abs(x) for x in residuals]),
        "method_note": "empirical macOS arm64 scratch distribution only; not benchmark-grade and not a production wall-clock commitment",
    }


class InstallCache:
    """Feature-specific generated control/SQL/dylib copies for scratch installs."""

    @staticmethod
    def key(features: tuple[str, ...] | None) -> str:
        return "default" if not features else "-".join(sorted(features))

    @staticmethod
    def source_digest() -> str:
        parts = []
        for rel in ("Cargo.toml", "src/lib.rs", "src/ticker.rs", "src/bin/z4_s1_host_probe.rs"):
            path = PGRX_DIR / rel
            parts.append(rel + ":" + sha256_file(path))
        return sha256_bytes("\n".join(parts).encode())

    @classmethod
    def ensure(cls, evidence: EvidenceLog, features: tuple[str, ...] | None = None) -> Path:
        key = cls.key(features)
        digest = cls.source_digest()
        cache = BUILD_CACHE_DIR / key
        meta_path = cache / "install-cache-meta.json"
        wanted = ["z4_epoch_probe.control", "z4_epoch_probe--0.1.0.sql", "z4_epoch_probe.dylib"]
        if meta_path.is_file() and all((cache / name).is_file() for name in wanted):
            try:
                meta = json.loads(meta_path.read_text())
            except json.JSONDecodeError:
                meta = {}
            if meta.get("source_digest") == digest and meta.get("features") == list(features or []):
                evidence.event("install-cache-hit", features=list(features or []), cache=str(cache))
                return cache
        cache.mkdir(parents=True, exist_ok=True)
        evidence.event("install-cache-build-start", features=list(features or []), cache=str(cache))
        bootstrap_evidence = EvidenceLog("z4-install-bootstrap-" + key, repo_root=REPO_ROOT)
        with ScratchPostgres(evidence=bootstrap_evidence, prefix="v26-z4-install-cache-", auto_start_postmaster=False) as pg:
            argv = [
                "rustup", "run", "1.96.0", "cargo", "pgrx", "install",
                "--manifest-path", str(PGRX_DIR / "Cargo.toml"),
                "--pg-config", str(pg.install_bin_dir / "pg_config"),
            ]
            if features:
                argv.extend(["--features", " ".join(features)])
            result = bootstrap_evidence.run(argv, cwd=PGRX_DIR, env=offline_env(), timeout=420)
            evidence.data["commands"].append({**result.record, "argv": argv, "note": "install-cache bootstrap command"})
            if result.exit_code != 0:
                write_json(cache / "install-bootstrap-failure.json", bootstrap_evidence.data)
                raise HarnessBug(f"cargo pgrx install bootstrap failed for features {features}: exit {result.exit_code}")
            shutil.copy2(pg.extension_dir / "z4_epoch_probe.control", cache / "z4_epoch_probe.control")
            shutil.copy2(pg.extension_dir / "z4_epoch_probe--0.1.0.sql", cache / "z4_epoch_probe--0.1.0.sql")
            shutil.copy2(pg.pkglib_dir / "z4_epoch_probe.dylib", cache / "z4_epoch_probe.dylib")
        meta = {
            "schema": "v26-z4-install-cache-v1",
            "created_at": utc_now(),
            "features": list(features or []),
            "source_digest": digest,
            "files": {name: {"sha256": sha256_file(cache / name), "bytes": (cache / name).stat().st_size} for name in wanted},
        }
        write_json(meta_path, meta)
        write_json(cache / "install-bootstrap-evidence.json", bootstrap_evidence.data)
        evidence.event("install-cache-build-complete", features=list(features or []), cache=str(cache), files=meta["files"])
        return cache

    @classmethod
    def install_into(cls, evidence: EvidenceLog, pg: ScratchPostgres, features: tuple[str, ...] | None = None) -> dict[str, Any]:
        cache = cls.ensure(evidence, features)
        for name in ("z4_epoch_probe.control", "z4_epoch_probe--0.1.0.sql"):
            shutil.copy2(cache / name, pg.extension_dir / name)
        shutil.copy2(cache / "z4_epoch_probe.dylib", pg.pkglib_dir / "z4_epoch_probe.dylib")
        facts = {
            "cache": str(cache),
            "features": list(features or []),
            "control_sha256": sha256_file(pg.extension_dir / "z4_epoch_probe.control"),
            "sql_sha256": sha256_file(pg.extension_dir / "z4_epoch_probe--0.1.0.sql"),
            "dylib_sha256": sha256_file(pg.pkglib_dir / "z4_epoch_probe.dylib"),
        }
        evidence.event("scratch-extension-installed-from-cache", **facts)
        return facts


class PgEnv:
    def __init__(self, ctx: "CaseContext", *, preload: bool = False, features: tuple[str, ...] | None = None, label: str = "main") -> None:
        self.ctx = ctx
        self.label = label
        extra = {"shared_preload_libraries": "z4_epoch_probe"} if preload else {}
        self.pg = ScratchPostgres(
            evidence=ctx.evidence,
            prefix="v26z4-",
            extra_conf=extra,
            auto_start_postmaster=False,
        )
        self.libpq = None
        self.install_facts: dict[str, Any] = {}
        self.preload = preload
        self.features = features
        self.collected = False

    def __enter__(self) -> "PgEnv":
        self.pg.start()
        self.install_facts = InstallCache.install_into(self.ctx.evidence, self.pg, self.features)
        self.pg.start_postmaster()
        self.libpq = load_libpq(self.pg)
        with connect(self.libpq, self.pg, f"z4-{self.ctx.safe_case_id}-setup") as setup:
            result, _ = exec_sql(self.ctx.evidence, setup, "create-extension", "CREATE EXTENSION z4_epoch_probe;")
            if not result.ok:
                raise HarnessBug("CREATE EXTENSION failed: " + result.error_message[:300])
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def connect(self, name: str):
        assert self.libpq is not None
        return connect(self.libpq, self.pg, name)

    def postmaster_identity(self) -> dict[str, Any]:
        return {
            "postmaster_pid": self.pg.postmaster_pid(),
            "postmaster_pid_path": str(self.pg.data_dir / "postmaster.pid") if self.pg.data_dir else None,
            "data_dir": str(self.pg.data_dir),
            "socket_dir": str(self.pg.socket_dir),
            "port": self.pg.port,
            "copied_install_dir": str(self.pg.install_dir),
            "copy_mode": self.pg.copy_mode,
            "preload": self.preload,
        }

    def collect(self, *, expected_markers: list[str] | None = None, settle_s: float = 0.4) -> dict[str, Any]:
        if self.collected:
            return self.ctx.facts.setdefault("cluster_facts", {})[self.label]
        time.sleep(settle_s)
        artifacts = self.ctx.artifacts_dir
        exit_files = sorted(artifacts.glob("z4-exit-pid*-boot*.jsonl"))
        exit_events: list[dict[str, Any]] = []
        exit_rows: list[dict[str, Any]] = []
        for path in exit_files:
            self.ctx.evidence.artifact(path, role="backend-exit-jsonl", repo_root=REPO_ROOT)
            rows = []
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.strip():
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError:
                        rows.append({"parse_error": line[:200]})
            exit_rows.append({"path": str(path), "sha256": sha256_file(path), "events": rows})
            exit_events.extend(rows)
        log_copy = self.ctx.case_dir / "postgres.log" if self.label == "main" else self.ctx.artifacts_dir / f"postgres-{self.label}.log"
        if self.pg.log_path and self.pg.log_path.is_file():
            shutil.copy2(self.pg.log_path, log_copy)
            self.ctx.evidence.artifact(log_copy, role="scratch-postgres-log", repo_root=REPO_ROOT)
        scan = scan_log(log_copy) if log_copy.is_file() else {"pass": False, "error": "missing copied log"}
        expected = expected_markers or []
        unexpected = []
        if log_copy.is_file():
            text = log_copy.read_text(encoding="utf-8", errors="replace")
            for needle in scan.get("unexpected_markers", []):
                if not any(marker.lower() in needle.lower() or needle.lower() in marker.lower() for marker in expected):
                    unexpected.append(needle)
            restart_cycles = text.count("database system was interrupted") + text.count("database system was not properly shut down")
        else:
            text = ""
            restart_cycles = -1
        facts = {
            "scratch_identity": self.postmaster_identity(),
            "exit_files": exit_rows,
            "exit_events": exit_events,
            "postgres_log_range": {
                "path": str(log_copy),
                "bytes": log_copy.stat().st_size if log_copy.is_file() else 0,
                "sha256": sha256_file(log_copy) if log_copy.is_file() else None,
                "copied_before_scratch_cleanup": log_copy.is_file(),
            },
            "log_scan": scan,
            "unexpected_markers_after_expected_filter": unexpected,
            "restart_or_recovery_marker_count": restart_cycles,
            "log_text_tail": text[-4000:],
        }
        self.ctx.facts.setdefault("cluster_facts", {})[self.label] = facts
        self.collected = True
        return facts

    def close(self) -> None:
        try:
            self.pg.close()
        except Exception as exc:  # noqa: BLE001
            self.ctx.evidence.event("scratch-cleanup-error", label=self.label, error=f"{type(exc).__name__}: {exc}")
            self.ctx.facts.setdefault("cleanup_errors", []).append(f"{type(exc).__name__}: {exc}")


class AsyncStatement:
    """Run one target statement on its own connection/thread, then optional followups."""

    def __init__(
        self,
        env: PgEnv,
        evidence: EvidenceLog,
        label: str,
        statement: str,
        *,
        setup_sql: list[str] | None = None,
        followup_sql: dict[str, str] | None = None,
        gate: threading.Event | None = None,
        keep_open: bool = False,
    ) -> None:
        self.env = env
        self.evidence = evidence
        self.label = label
        self.statement = statement
        self.setup_sql = setup_sql or []
        self.followup_sql = followup_sql or {}
        self.gate = gate
        self.keep_open = keep_open
        self.pid: int | None = None
        self.started_ns: int | None = None
        self.ended_ns: int | None = None
        self.result = None
        self.sqlstate = ""
        self.followups: dict[str, Any] = {}
        self.exception: str | None = None
        self.done = threading.Event()
        self.thread = threading.Thread(target=self._run, name=f"z4-async-{label}", daemon=True)
        self.conn = None

    def start(self) -> None:
        self.thread.start()

    def _run(self) -> None:
        try:
            self.conn = self.env.connect(self.label)
            for index, sql in enumerate(self.setup_sql):
                result, sqlstate = result_with_sqlstate(self.conn, sql)
                self.evidence.sql(self.label + "-setup-" + str(index), sql, "ok" if result.ok else "error", rows=result.rows, sqlstate=sqlstate, error=result.error_message.strip()[:300])
                if not result.ok:
                    self.result = result
                    self.sqlstate = sqlstate
                    return
            pid_result, _ = result_with_sqlstate(self.conn, "select pg_backend_pid()::text;")
            self.pid = int(pid_result.rows[0][0]) if pid_result.ok and pid_result.rows else None
            if self.gate is not None:
                self.gate.wait(3.0)
            self.started_ns = now_ns()
            self.result, self.sqlstate = result_with_sqlstate(self.conn, self.statement)
            self.ended_ns = now_ns()
            self.evidence.sql(
                self.label,
                self.statement,
                "ok" if self.result.ok else "error",
                rows=self.result.rows,
                sqlstate=self.sqlstate,
                duration_ms=self.result.duration_ms,
                error=self.result.error_message.strip()[:500],
                connection_error=self.result.connection_error_message.strip()[:300],
                backend_pid=self.pid,
            )
            for name, sql in self.followup_sql.items():
                try:
                    result, sqlstate = result_with_sqlstate(self.conn, sql)
                    self.followups[name] = {"ok": result.ok, "rows": result.rows, "sqlstate": sqlstate, "error": result.error_message.strip()[:500], "duration_ms": result.duration_ms}
                    self.evidence.sql(self.label + "-followup-" + name, sql, "ok" if result.ok else "error", rows=result.rows, sqlstate=sqlstate, error=result.error_message.strip()[:300])
                except Exception as exc:  # noqa: BLE001
                    self.followups[name] = {"ok": False, "infrastructure_error": f"{type(exc).__name__}: {exc}"}
        except Exception as exc:  # noqa: BLE001
            self.exception = f"{type(exc).__name__}: {exc}"
        finally:
            self.done.set()
            try:
                if self.conn is not None and not self.keep_open:
                    self.conn.close()
            except Exception:
                pass

    def wait(self, timeout_s: float) -> str:
        self.done.wait(timeout_s)
        if self.done.is_set():
            return "completed"
        return "timeout"

    def elapsed_after_ns(self, origin_ns: int) -> int | None:
        if self.ended_ns is None:
            return None
        return self.ended_ns - origin_ns

    def fact(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "pid": self.pid,
            "started_ns": self.started_ns,
            "ended_ns": self.ended_ns,
            "done": self.done.is_set(),
            "sqlstate": self.sqlstate,
            "ok": bool(self.result and self.result.ok),
            "rows": self.result.rows if self.result else [],
            "error": self.result.error_message.strip()[:800] if self.result else None,
            "connection_error": self.result.connection_error_message.strip()[:500] if self.result else None,
            "duration_ms": self.result.duration_ms if self.result else None,
            "followups": self.followups,
            "infrastructure_exception": self.exception,
        }


class CaseContext:
    def __init__(self, registry_doc: dict[str, Any], case: dict[str, Any], *, attempt: int = 1) -> None:
        self.registry_doc = registry_doc
        self.case = case
        self.case_id = case["case_id"]
        self.safe_case_id = re.sub(r"[^a-z0-9]+", "-", self.case_id.lower()).strip("-")
        self.case_dir = REPO_ROOT / case["evidence_paths"]["directory"]
        self.artifacts_dir = REPO_ROOT / case["evidence_paths"]["artifacts_dir"]
        self.result_path = REPO_ROOT / case["evidence_paths"]["machine_result"]
        self.summary_path = REPO_ROOT / case["evidence_paths"]["human_summary"]
        self.case_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.evidence = EvidenceLog("z4-case-" + self.case_id.lower(), repo_root=REPO_ROOT, metadata={"case_id": self.case_id, "formal_matrix_execution": True, "attempt": attempt})
        self.facts: dict[str, Any] = {}
        self.started_at = utc_now()
        self.started_ns = now_ns()
        self.attempt = attempt

    def artifact_hashes(self) -> dict[str, Any]:
        rows = {}
        for path in sorted(self.case_dir.rglob("*")):
            if path.is_file() and path.name not in {"result.json", "summary.md"}:
                rows[str(path.relative_to(self.case_dir))] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}
        return rows

    def base_result(self) -> dict[str, Any]:
        host_external = self.case_id in {"S1"}
        analysis_only = self.case_id in {"S1-NESTED-SHAPE", "WDG-CANDIDATE-FORM-MAP"}
        not_applicable_pg = {"applicable": False, "reason": "host-external standalone row; no PostgreSQL cluster or backend exists" if host_external else "analysis-only row; no PostgreSQL runtime is started"}
        return {
            "case_id": self.case_id,
            "state": "not-executed/missing",
            "state_reason": "runner did not complete",
            "observed_outcome": "unclassified",
            "started_at": self.started_at,
            "ended_at": utc_now(),
            "scratch_identity": not_applicable_pg if (host_external or analysis_only) else {},
            "backend_identity": not_applicable_pg if (host_external or analysis_only) else {},
            "engine_identity": not_applicable_pg if (host_external or analysis_only) else {},
            "config_echo": self.case.get("wasmtime_config", {}),
            "input_bytes_hex": {},
            "window_facts": {},
            "physical_outcome_facts": {},
            "residue_results": {},
            "artifact_hashes": {},
            "postgres_log_range": not_applicable_pg if (host_external or analysis_only) else {},
            "case_metadata": {
                "mandatory": self.case.get("mandatory"),
                "mandatory_class": self.case.get("mandatory_class"),
                "result_semantics": self.case.get("result_semantics"),
                "evidence_directory": str(self.case_dir),
                "attempt": self.attempt,
            },
        }

    def finish(self, outcome: dict[str, Any]) -> dict[str, Any]:
        result = self.base_result()
        result.update(outcome)
        result["ended_at"] = utc_now()
        result["window_facts"].setdefault("case_wall_ms", round((now_ns() - self.started_ns) / 1_000_000, 3))
        cluster_facts = self.facts.get("cluster_facts", {})
        if cluster_facts:
            main = cluster_facts.get("main") or next(iter(cluster_facts.values()))
            result.setdefault("scratch_identity", main.get("scratch_identity", {}))
            result.setdefault("postgres_log_range", main.get("postgres_log_range", {}))
            result["physical_outcome_facts"].setdefault("cluster_facts", cluster_facts)
        result["artifact_hashes"] = self.artifact_hashes()
        self.evidence.data["case_result_preview"] = {k: result.get(k) for k in ("case_id", "state", "state_reason", "observed_outcome")}
        self.evidence.write(self.artifacts_dir / "harness-evidence.json")
        write_json(self.result_path, result)
        self.write_summary(result)
        return result

    def write_summary(self, result: dict[str, Any]) -> None:
        lines = [
            f"# {self.case_id} formal result",
            "",
            f"state: `{result['state']}`",
            f"observed outcome: `{result['observed_outcome']}`",
            "",
            result.get("state_reason", ""),
            "",
            "This file is a concise index only; `result.json`, `postgres.log` where applicable, `artifacts/harness-evidence.json`, and raw JSONL artifacts are authoritative.",
        ]
        self.summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


Runner = Callable[[CaseContext], dict[str, Any]]


def configure_runtime_and_evidence(ctx: CaseContext, conn, *, epoch: bool, fuel: bool, ticker: bool, interval_ms: int = 10) -> None:
    conf, _ = exec_sql(ctx.evidence, conn, "configure-evidence-dir", f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});")
    if not conf.ok:
        raise HarnessBug("evidence dir configuration failed: " + conf.error_message[:300])
    runtime, _ = exec_sql(ctx.evidence, conn, "configure-runtime", f"select z4_configure_runtime({bool_label(epoch)},{bool_label(fuel)},{bool_label(ticker)},{interval_ms});")
    if not runtime.ok:
        raise HarnessBug("runtime configuration failed: " + runtime.error_message[:300])


def backend_pid(conn, evidence: EvidenceLog, label: str = "backend-pid") -> int:
    result, _ = exec_sql(evidence, conn, label, "select pg_backend_pid()::text;")
    if not result.ok or not result.rows:
        raise HarnessBug("could not read backend pid")
    return int(result.rows[0][0])


def inspect_json(ctx: CaseContext, conn, label: str = "inspect") -> dict[str, Any]:
    result, _ = exec_sql(ctx.evidence, conn, label, "select z4_inspect();")
    if not result.ok or not result.rows:
        raise HarnessBug("inspection query failed: " + result.error_message[:200])
    value = parse_json_text(result.rows[0][0])
    if not isinstance(value, dict):
        raise HarnessBug("inspection JSON did not parse")
    return value


def persistent_info_json(ctx: CaseContext, conn, label: str = "persistent-info") -> dict[str, Any]:
    result, _ = exec_sql(ctx.evidence, conn, label, "select z4_persistent_info();")
    if not result.ok or not result.rows:
        raise HarnessBug("persistent info query failed: " + result.error_message[:200])
    value = parse_json_text(result.rows[0][0])
    if not isinstance(value, dict):
        raise HarnessBug("persistent info JSON did not parse")
    return value


def boundary_json(ctx: CaseContext, conn, label: str = "last-boundary") -> dict[str, Any]:
    result, _ = exec_sql(ctx.evidence, conn, label, "select z4_last_boundary_report();")
    if not result.ok or not result.rows:
        return {"available": False, "error": result.error_message.strip()[:300]}
    value = parse_json_text(result.rows[0][0])
    return value if isinstance(value, dict) else {"available": False, "parse_error": value}


def hello_call(ctx: CaseContext, conn, label: str, input_bytes: bytes = bytes.fromhex("41424300ff"), persistent: bool = True) -> tuple[Any, str]:
    hex_input = input_bytes.hex()
    if persistent:
        sql = f"select encode(z4_hello(decode('{hex_input}','hex')),'hex');"
    else:
        sql = f"select encode(z4_fresh_hello(decode('{hex_input}','hex'),false,false,false,true),'hex');"
    return exec_sql(ctx.evidence, conn, label, sql)


def validate_exact_hello(result: Any, input_bytes: bytes = bytes.fromhex("41424300ff")) -> bool:
    return bool(result.ok and result.rows and result.rows[0][0] == exact_hello_hex(input_bytes))


def select1(ctx: CaseContext, conn, label: str = "select-1") -> bool:
    result, _ = exec_sql(ctx.evidence, conn, label, "select 1;")
    return result.ok and result.rows == [["1"]]


def formal_residue(ctx: CaseContext, env: PgEnv, target_conn=None, target_pid: int | None = None, *, expect_target_alive: bool = True, label: str = "residue") -> dict[str, Any]:
    rows: dict[str, Any] = {"pass": True, "checks": {}, "limit": "PostgreSQL memory-context rows do not measure wasmtime/native malloc heap"}
    try:
        with env.connect("z4-residue-observer") as observer:
            if target_conn is not None and target_pid is not None:
                rows["snapshot"] = residue_snapshot(target_conn, observer, ctx.evidence, target_pid)
                rows["checks"].update(rows["snapshot"].get("checks", {}))
            else:
                fresh, _ = exec_sql(ctx.evidence, observer, label + "-fresh-select1", "select 1;")
                rows["checks"]["fresh_backend_select1"] = fresh.ok and fresh.rows == [["1"]]
            if target_pid is not None:
                subx, _ = exec_sql(ctx.evidence, observer, label + "-subxact", f"select coalesce(((pg_stat_get_backend_subxact({target_pid})).subxact_count),0)::text;")
                val = None
                try:
                    val = int(subx.rows[0][0]) if subx.ok and subx.rows else None
                except (ValueError, TypeError):
                    val = None
                rows["subxact"] = {"ok": subx.ok, "value": val, "error": subx.error_message.strip()[:200]}
                rows["checks"]["subxact_zero"] = val == 0 if expect_target_alive else True
    except Exception as exc:  # noqa: BLE001
        rows["infrastructure_error"] = f"{type(exc).__name__}: {exc}"
        rows["checks"]["residue_infrastructure_completed"] = False
    rows["pass"] = all(bool(v) for v in rows["checks"].values()) and "infrastructure_error" not in rows
    return rows


def verify_backend_identity_for_signal(ctx: CaseContext, env: PgEnv, pid: int, label: str) -> dict[str, Any]:
    postmaster_pid = env.pg.postmaster_pid()
    facts: dict[str, Any] = {"target_pid": pid, "postmaster_pid": postmaster_pid, "label": label}
    if not postmaster_pid or postmaster_pid <= 1:
        facts["valid"] = False
        facts["reason"] = "missing scratch postmaster pid"
        return facts
    try:
        ps = subprocess.run(["ps", "-o", "pid=", "-o", "ppid=", "-o", "comm=", "-p", str(pid)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5, check=False)
        text = ps.stdout.decode(errors="replace").strip()
        facts["ps_output"] = text
        parts = text.split(None, 2)
        ppid = int(parts[1]) if len(parts) >= 2 else -1
        comm = parts[2] if len(parts) >= 3 else ""
        pid_file_text = (env.pg.data_dir / "postmaster.pid").read_text(encoding="utf-8").splitlines()[0].strip() if env.pg.data_dir else ""
        facts.update(
            parent_pid=ppid,
            executable_image=comm,
            pid_file_first_line=pid_file_text,
            parent_matches_postmaster=ppid == postmaster_pid,
            pid_file_matches_postmaster=pid_file_text == str(postmaster_pid),
            executable_is_postgres="postgres" in Path(comm).name or comm.endswith("postgres"),
        )
        facts["valid"] = bool(facts["parent_matches_postmaster"] and facts["pid_file_matches_postmaster"] and facts["executable_is_postgres"])
    except Exception as exc:  # noqa: BLE001
        facts["valid"] = False
        facts["infrastructure_error"] = f"{type(exc).__name__}: {exc}"
    ctx.evidence.event("signal-target-identity-validation", **facts)
    return facts


def kill_verified_backend(ctx: CaseContext, env: PgEnv, pid: int, sig: signal.Signals, label: str) -> dict[str, Any]:
    validation = verify_backend_identity_for_signal(ctx, env, pid, label)
    if not validation.get("valid"):
        return {"sent": False, "validation": validation, "reason": "precondition failed"}
    os.kill(pid, sig)
    row = {"sent": True, "signal": int(sig), "signal_name": sig.name, "sent_at_ns": now_ns(), "validation": validation}
    ctx.evidence.event("external-signal-sent", **row)
    return row


def merge_cancel_receipt(boundary: dict[str, Any], cancel_requested_ns: int | None) -> dict[str, Any]:
    receipt = dict(boundary or {})
    receipt["cancel_requested_at_ns"] = cancel_requested_ns
    if cancel_requested_ns is not None and receipt.get("cancel_observed_at_ns") is not None:
        receipt["cancel_observed_after_request_ns"] = receipt["cancel_observed_at_ns"] - cancel_requested_ns
        receipt["cancel_precedes_trap"] = receipt.get("trap_observed_at_ns") is None or receipt["cancel_observed_at_ns"] <= receipt["trap_observed_at_ns"]
    return receipt

# ---------------------------------------------------------------------------
# Runner outcome helpers and control rows


def outcome(
    *,
    state: str,
    reason: str,
    observed: str,
    backend: Any = None,
    engine: Any = None,
    inputs: Any = None,
    windows: Any = None,
    physical: Any = None,
    residue: Any = None,
) -> dict[str, Any]:
    return {
        "state": state,
        "state_reason": reason,
        "observed_outcome": observed,
        "backend_identity": backend if backend is not None else {},
        "engine_identity": engine if engine is not None else {},
        "input_bytes_hex": inputs if inputs is not None else {},
        "window_facts": windows if windows is not None else {},
        "physical_outcome_facts": physical if physical is not None else {},
        "residue_results": residue if residue is not None else {},
    }


def run_ctrl_artifact_integrity(ctx: CaseContext) -> dict[str, Any]:
    check = ctx.evidence.run(["uv", "run", "--frozen", "python", "v26/z4/build_components.py", "--check"], cwd=REPO_ROOT, env=os.environ.copy(), timeout=60)
    manifest_path = Z4_DIR / "component/artifacts/z4-digest-manifest.json"
    manifest = json.loads(manifest_path.read_text())
    raw_artifacts = manifest.get("artifacts", []) if isinstance(manifest, dict) else []
    if isinstance(raw_artifacts, dict):
        artifact_rows = [{"path": name, **(row if isinstance(row, dict) else {"sha256": row})} for name, row in raw_artifacts.items()]
    else:
        artifact_rows = raw_artifacts
    component_facts: dict[str, Any] = {"manifest_sha256": sha256_file(manifest_path), "check_exit": check.exit_code, "artifacts": {}}
    digest_ok = check.exit_code == 0
    shape_ok = True
    for row in artifact_rows:
        rel = row.get("path") or row.get("artifact") or row.get("name")
        if not rel:
            continue
        path = Z4_DIR / "component/artifacts" / Path(rel).name
        if path.is_file():
            actual = sha256_file(path)
            expected = row.get("sha256") or row.get("digest")
            component_facts["artifacts"][path.name] = {"sha256": actual, "expected": expected, "matches": expected in (None, actual), "bytes": path.stat().st_size}
            if expected not in (None, actual):
                digest_ok = False
    # Validate the frozen component interface shape through the fixed embedded WIT JSON artifacts.
    for name in ("z3-hello", "z3-trap", "z3-host-import", "z4-finite-work", "z4-spin"):
        wit_path = Z4_DIR / "component/artifacts" / f"{name}-wit.json"
        exists = wit_path.is_file()
        text = wit_path.read_text(encoding="utf-8", errors="replace") if exists else ""
        shape = {"exists": exists, "mentions_probe": "probe" in text, "mentions_list_u8": "list<u8>" in text or "\"list\": \"u8\"" in text}
        component_facts["artifacts"][wit_path.name] = shape
        shape_ok = shape_ok and exists and shape["mentions_probe"]
    smoke_facts: dict[str, Any] = {}
    hello_ok = trap_ok = residue_ok = False
    if digest_ok and shape_ok:
        with PgEnv(ctx) as env:
            with env.connect("z4-artifact-target") as target:
                configure_runtime_and_evidence(ctx, target, epoch=True, fuel=True, ticker=True)
                pid = backend_pid(target, ctx.evidence)
                hello, _ = hello_call(ctx, target, "integrity-hello")
                hello_ok = validate_exact_hello(hello)
                trap, trap_state = exec_sql(ctx.evidence, target, "integrity-trap", "select z4_trap(decode('41424300ff','hex'));")
                trap_ok = (not trap.ok) and trap_state == "38000"
                select_ok = select1(ctx, target)
                residue = formal_residue(ctx, env, target, pid)
                residue_ok = residue["pass"] and select_ok
                smoke_facts = {"hello_ok": hello_ok, "trap_sqlstate": trap_state, "trap_ok": trap_ok, "select1": select_ok, "backend_pid": pid}
            cluster = env.collect()
            residue["cluster_log_pass"] = cluster["log_scan"].get("pass")
            residue_ok = residue_ok and bool(cluster["log_scan"].get("pass"))
    else:
        residue = {"pass": False, "checks": {"artifact_integrity_before_smoke": False}}
    passed = digest_ok and shape_ok and hello_ok and trap_ok and residue_ok
    return outcome(
        state="pass" if passed else "fail",
        reason="artifact digests, world/signature shape, and fixed hello/trap smoke match the frozen contracts" if passed else "artifact digest/shape/behavior mismatch or smoke/residue failure",
        observed="controlled-trap" if trap_ok else "unclassified",
        backend=smoke_facts,
        inputs={"hello": "41424300ff", "trap": "41424300ff", "spin": "", "finite_example": input_hex_u64(10000)},
        physical={"component_facts": component_facts, "smoke": smoke_facts},
        residue=residue,
    )


def run_ctrl_policy(ctx: CaseContext) -> dict[str, Any]:
    cfg = ctx.case["wasmtime_config"]
    mach = bool(cfg["macos_use_mach_ports"])
    signals = bool(cfg["signals_based_traps"])
    input_bytes = bytes.fromhex("41424300ff")
    with PgEnv(ctx) as env:
        with env.connect("z4-policy-target") as target:
            conf, _ = exec_sql(ctx.evidence, target, "configure-evidence-dir", f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});")
            if not conf.ok:
                raise HarnessBug("evidence configuration failed")
            pid = backend_pid(target, ctx.evidence)
            hello_sql = f"select encode(z4_fresh_hello(decode('{input_bytes.hex()}','hex'),{bool_label(mach)},{bool_label(signals)},false,true),'hex');"
            hello, _ = exec_sql(ctx.evidence, target, "policy-hello", hello_sql)
            trap_sql = f"select z4_fresh_trap(decode('{input_bytes.hex()}','hex'),{bool_label(mach)},{bool_label(signals)},false,true);"
            trap, trap_state = exec_sql(ctx.evidence, target, "policy-trap", trap_sql)
            live = select1(ctx, target)
            residue = formal_residue(ctx, env, target, pid)
        cluster = env.collect()
        residue["cluster_log_pass"] = cluster["log_scan"].get("pass")
    hello_ok = validate_exact_hello(hello, input_bytes)
    trap_ok = (not trap.ok) and trap_state == "38000"
    passed = hello_ok and trap_ok and live and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason=f"exact policy control mach={mach} signals={signals} completed with controlled trap and clean residue" if passed else "wrong output, unclassified trap, backend loss, or residue in exact policy control",
        observed="controlled-trap" if trap_ok else ("connection-loss" if not live else "unclassified"),
        backend={"pid": pid, "same_backend_select1": live},
        inputs={"hello": input_bytes.hex(), "trap": input_bytes.hex()},
        physical={"hello_ok": hello_ok, "trap_sqlstate": trap_state, "trap_error": trap.error_message.strip()[:500], "config": {"mach": mach, "signals": signals}},
        residue=residue,
    )


def run_ctrl_fresh_per_call(ctx: CaseContext) -> dict[str, Any]:
    rows = []
    input_bytes = bytes.fromhex("41424300ff")
    with PgEnv(ctx) as env:
        with env.connect("z4-fresh-control-target") as target:
            conf, _ = exec_sql(ctx.evidence, target, "configure-evidence-dir", f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});")
            if not conf.ok:
                raise HarnessBug("evidence configuration failed")
            pid = backend_pid(target, ctx.evidence)
            all_ok = True
            for index in range(10):
                if index % 2 == 0:
                    sql = f"select encode(z4_fresh_hello(decode('{input_bytes.hex()}','hex'),false,false,false,true),'hex');"
                    result, sqlstate = exec_sql(ctx.evidence, target, f"fresh-call-{index}-hello", sql)
                    ok = validate_exact_hello(result, input_bytes)
                    expected = "hello"
                else:
                    sql = f"select z4_fresh_trap(decode('{input_bytes.hex()}','hex'),false,false,false,true);"
                    result, sqlstate = exec_sql(ctx.evidence, target, f"fresh-call-{index}-trap", sql)
                    ok = (not result.ok) and sqlstate == "38000"
                    expected = "trap-38000"
                live = select1(ctx, target, f"fresh-call-{index}-select1")
                rows.append({"index": index, "expected": expected, "ok": ok, "sqlstate": sqlstate, "select1": live, "error": result.error_message.strip()[:250]})
                all_ok = all_ok and ok and live
            residue = formal_residue(ctx, env, target, pid)
        cluster = env.collect()
        residue["cluster_log_pass"] = cluster["log_scan"].get("pass")
    passed = all_ok and len(rows) == 10 and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="10/10 alternating fresh-per-call hello/trap calls classified exactly with clean residue" if passed else "fresh-per-call misclassification, backend loss, or residue",
        observed="controlled-trap" if all(row["ok"] for row in rows if row["expected"] == "trap-38000") else "unclassified",
        backend={"pid": pid},
        inputs={"alternating_input": input_bytes.hex()},
        physical={"rows": rows, "row_count": len(rows)},
        residue=residue,
    )



def hard_capped_statement(ctx: CaseContext, env: PgEnv, label: str, sql_text: str, setup_sql: list[str], followup_sql: dict[str, str], cap_ms: int) -> dict[str, Any]:
    """Execute a potentially nonterminating target statement asynchronously and preserve cap/cleanup facts."""
    stmt = AsyncStatement(env, ctx.evidence, label, sql_text, setup_sql=setup_sql, followup_sql=followup_sql)
    stmt.start()
    status = stmt.wait(cap_ms / 1000.0)
    cap_exceeded = status == "timeout"
    cancel = None
    cleanup_kill = None
    if cap_exceeded and stmt.pid is not None:
        try:
            with env.connect(label + "-cap-cancel") as observer:
                cancel_ns = now_ns()
                cancel_result, _ = exec_sql(ctx.evidence, observer, label + "-cap-cancel-request", f"select pg_cancel_backend({stmt.pid})::text;")
                cancel = {"requested_at_ns": cancel_ns, "result": cancel_result.rows if cancel_result else None}
        except Exception as exc:
            cancel = {"error": str(exc)}
        status_after_cancel = stmt.wait(1.0)
        if status_after_cancel == "timeout":
            cleanup_kill = kill_verified_backend(ctx, env, stmt.pid, signal.SIGKILL, label + "-hard-cap-cleanup")
            stmt.wait(2.0)
    fact = stmt.fact()
    return {"fact": fact, "initial_status": status, "cap_exceeded": cap_exceeded, "cancel": cancel, "cleanup_kill": cleanup_kill, "pid": stmt.pid, "cap_ms": cap_ms}


def boundary_from_fact(fact: dict[str, Any], followup_name: str = "boundary") -> dict[str, Any]:
    rows = fact.get("followups", {}).get(followup_name, {}).get("rows") or []
    value = rows[0][0] if rows and rows[0] else None
    parsed = parse_json_text(value)
    return parsed if isinstance(parsed, dict) else {}

def run_ctrl_persistent_baseline(ctx: CaseContext) -> dict[str, Any]:
    rows = []
    input_bytes = bytes.fromhex("41424300ff")
    with PgEnv(ctx) as env:
        with env.connect("z4-persistent-control-target") as target:
            configure_runtime_and_evidence(ctx, target, epoch=True, fuel=True, ticker=True, interval_ms=10)
            pid = backend_pid(target, ctx.evidence)
            first_info = persistent_info_json(ctx, target, "persistent-before")
            all_ok = True
            for cycle in range(5):
                operations = [
                    ("hello", f"select encode(z4_hello(decode('{input_bytes.hex()}','hex')),'hex');"),
                    ("trap", f"select z4_trap(decode('{input_bytes.hex()}','hex'));"),
                    ("host-pg-error", "select z4_host_import_pg_error_probe();"),
                    ("manual-epoch", "select z4_manual_epoch_spin(1);"),
                ]
                for kind, sql in operations:
                    label = f"persistent-{cycle}-{kind}"
                    result, sqlstate = exec_sql(ctx.evidence, target, label, sql)
                    text = result.rows[0][0] if result.ok and result.rows and result.rows[0] else ""
                    if kind == "hello":
                        ok = result.ok and text == exact_hello_hex(input_bytes)
                    elif kind == "trap":
                        ok = (not result.ok) and sqlstate == "38000"
                    elif kind == "host-pg-error":
                        ok = result.ok and "protected_pg_error_converted" in text and "before_nest" in text
                    else:
                        ok = (not result.ok) and sqlstate == "53000" and "budget_exhausted_epoch" in result.error_message
                    live = select1(ctx, target, label + "-select1")
                    rows.append({"cycle": cycle, "kind": kind, "ok": ok, "sqlstate": sqlstate, "select1": live, "error": result.error_message.strip()[:300], "text": text[:300]})
                    all_ok = all_ok and ok and live
            last_info = persistent_info_json(ctx, target, "persistent-after")
            residue = formal_residue(ctx, env, target, pid)
        cluster = env.collect()
        residue["cluster_log_pass"] = cluster["log_scan"].get("pass")
    same_engine = first_info.get("engine_id") == last_info.get("engine_id")
    passed = all_ok and len(rows) == 20 and same_engine and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="20/20 mixed persistent-engine calls classified as pre-written while Store/Instance remained fresh per call" if passed else "persistent engine corruption, misclassification, or residue",
        observed="controlled-trap" if any(row["kind"] in {"trap", "manual-epoch"} and row["ok"] for row in rows) else "unclassified",
        backend={"pid": pid},
        engine={"first": first_info, "last": last_info, "same_engine": same_engine},
        inputs={"hello_trap_input": input_bytes.hex(), "spin": ""},
        physical={"rows": rows, "row_count": len(rows)},
        residue=residue,
    )


def run_ctrl_epoch_manual(ctx: CaseContext) -> dict[str, Any]:
    with PgEnv(ctx) as env:
        setup = [f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});", "select z4_configure_runtime(true,false,false,10);"]
        follow = {"boundary": "select z4_last_boundary_report();", "select1": "select 1;", "inspect": "select z4_inspect();"}
        capped = hard_capped_statement(ctx, env, "manual-epoch-target", "select z4_manual_epoch_spin(1);", setup, follow, 1000)
        fact = capped["fact"]
        boundary = boundary_from_fact(fact)
        info = parse_json_text((fact.get("followups", {}).get("inspect", {}).get("rows") or [[None]])[0][0])
        live = fact.get("followups", {}).get("select1", {}).get("rows") == [["1"]]
        with env.connect("manual-epoch-residue") as residue_conn:
            residue_pid = backend_pid(residue_conn, ctx.evidence, "manual-residue-pid")
            residue = formal_residue(ctx, env, residue_conn, residue_pid)
        cluster = env.collect(expected_markers=["signal", "unexpected EOF"] if capped.get("cleanup_kill") else [])
    trap_ok = (not fact.get("ok", True)) and fact.get("sqlstate") == "53000" and boundary.get("typed_trap") == "Interrupt" and not capped["cap_exceeded"]
    no_ticker = isinstance(info, dict) and not info.get("ticker", {}).get("present", False)
    passed = trap_ok and live and no_ticker and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="manual Engine::increment_epoch after deadline installation produced structured Trap::Interrupt without a ticker inside the 1000 ms hard cap" if passed else "manual epoch increment failed to interrupt inside hard cap, was misclassified, required destructive cleanup, or left residue",
        observed="controlled-trap" if trap_ok else ("hang" if capped["cap_exceeded"] else "unclassified"),
        backend={"pid": capped.get("pid"), "select1": live},
        engine=info if isinstance(info, dict) else {},
        inputs={"spin": ""},
        windows={"duration_ms": fact.get("elapsed_ms"), "hard_cap_ms": 1000, "cap_exceeded": capped["cap_exceeded"]},
        physical={"sqlstate": fact.get("sqlstate"), "error": fact.get("error", "")[:500], "boundary": boundary, "no_ticker": no_ticker, "hard_cap": capped},
        residue=residue,
    )

def run_ctrl_epoch_ticker_baseline(ctx: CaseContext) -> dict[str, Any]:
    with PgEnv(ctx) as env:
        setup = [f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});", "select z4_configure_runtime(true,false,true,10);"]
        follow = {"boundary": "select z4_last_boundary_report();", "select1": "select 1;", "stop": "select z4_ticker_stop();", "inspect": "select z4_inspect();"}
        capped = hard_capped_statement(ctx, env, "ticker-control-target", "select z4_guest_spin(5,-1);", setup, follow, 1000)
        fact = capped["fact"]
        boundary = boundary_from_fact(fact)
        info = parse_json_text((fact.get("followups", {}).get("inspect", {}).get("rows") or [[None]])[0][0])
        live = fact.get("followups", {}).get("select1", {}).get("rows") == [["1"]]
        stop_text = (fact.get("followups", {}).get("stop", {}).get("rows") or [[""]])[0][0]
        with env.connect("ticker-control-residue") as residue_conn:
            residue_pid = backend_pid(residue_conn, ctx.evidence, "ticker-control-residue-pid")
            residue = formal_residue(ctx, env, residue_conn, residue_pid)
        cluster = env.collect(expected_markers=["signal", "unexpected EOF"] if capped.get("cleanup_kill") else [])
    duration = fact.get("duration_ms") or 999999
    trap_ok = (not fact.get("ok", True)) and fact.get("sqlstate") == "53000" and boundary.get("typed_trap") == "Interrupt" and 40 <= duration <= 150 and not capped["cap_exceeded"]
    ticker_info = info.get("ticker", {}) if isinstance(info, dict) else {}
    join_ok = "join_error=false" in stop_text and "ticker_present=false" in (ticker_info.get("present") is False and "ticker_present=false" or "")
    join_ok = "join_error=false" in stop_text and ticker_info.get("present") is False
    mask_ok = ticker_info.get("signal_mask_rc") == 0 or "signal_mask_rc=0" in stop_text
    passed = trap_ok and live and join_ok and mask_ok and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="backend-local ticker produced Trap::Interrupt within 40-150 ms, stopped/joined cleanly, used a valid signal mask, and residue was clean" if passed else "ticker trap missing/late/unclassified, hard cap exceeded, join/mask/liveness/residue failed",
        observed="controlled-trap" if trap_ok else ("hang" if capped["cap_exceeded"] else "unclassified"),
        backend={"pid": capped.get("pid"), "select1": live},
        engine=info if isinstance(info, dict) else {},
        inputs={"spin": ""},
        windows={"duration_ms": duration, "expected_trap_window_ms": [40, 150], "hard_cap_ms": 1000, "cap_exceeded": capped["cap_exceeded"]},
        physical={"sqlstate": fact.get("sqlstate"), "error": fact.get("error", "")[:500], "boundary": boundary, "stop_text": stop_text, "join_ok": join_ok, "signal_mask_ok": mask_ok, "hard_cap": capped},
        residue=residue,
    )

def run_ctrl_direct_sql_cancel(ctx: CaseContext) -> dict[str, Any]:
    subcases: dict[str, Any] = {}
    with PgEnv(ctx) as env:
        # statement_timeout subcase
        stmt = AsyncStatement(
            env,
            ctx.evidence,
            "direct-sql-statement-timeout",
            "select z4_direct_sql_cancel_probe();",
            setup_sql=["set statement_timeout = 30;"],
            followup_sql={"select1": "select 1;"},
        )
        stmt.start()
        status = stmt.wait(3.0)
        subcases["statement_timeout"] = {"fact": stmt.fact(), "status": status, "limitation": "SQL-entry-only evidence; proves nothing about host callback or guest-loop cancellation"}
        # pg_cancel subcase
        pgq = AsyncStatement(
            env,
            ctx.evidence,
            "direct-sql-pg-cancel",
            "select z4_direct_sql_cancel_probe();",
            followup_sql={"select1": "select 1;"},
        )
        pgq.start()
        deadline = time.monotonic() + 2.0
        while pgq.pid is None and time.monotonic() < deadline:
            time.sleep(0.005)
        cancel_ns = None
        cancel_result = None
        if pgq.pid is not None:
            time.sleep(0.1)
            with env.connect("z4-direct-cancel-observer") as observer:
                cancel_ns = now_ns()
                cancel_result, _ = exec_sql(ctx.evidence, observer, "direct-sql-cancel-request", f"select pg_cancel_backend({pgq.pid})::text;")
        status2 = pgq.wait(3.0)
        subcases["pg_cancel"] = {"fact": pgq.fact(), "status": status2, "cancel_requested_at_ns": cancel_ns, "cancel_result": cancel_result.rows if cancel_result else None, "limitation": "SQL-entry-only evidence; proves nothing about host callback or guest-loop cancellation"}
        with env.connect("z4-direct-residue-target") as residue_target:
            pid = backend_pid(residue_target, ctx.evidence, "residue-target-pid")
            residue = formal_residue(ctx, env, residue_target, pid)
        cluster = env.collect()
    def sub_ok(row):
        fact = row["fact"]
        return fact["sqlstate"] == "57014" and row["status"] == "completed" and fact.get("followups", {}).get("select1", {}).get("rows") == [["1"]]
    passed = sub_ok(subcases["statement_timeout"]) and sub_ok(subcases["pg_cancel"]) and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="both direct-SQL timeout and pg_cancel controls returned SQLSTATE 57014 with clean residue; artifact labels the SQL-entry-only limitation" if passed else "direct SQL control misclassified or residue dirty",
        observed="controlled-error" if passed else "unclassified",
        inputs={"direct_sql_loop": "no wasm input"},
        windows={"statement_timeout_ms": 30, "cancel_after_ms": 100, "observation_ms": 5000},
        physical=subcases,
        residue=residue,
    )

# ---------------------------------------------------------------------------
# Lifecycle rows L1-L5, L7-L9 and the L2 positive control


def run_l2_positive_control(ctx: CaseContext) -> dict[str, Any]:
    rows = []
    with PgEnv(ctx, preload=True, features=("positive-control",)) as env:
        postmaster_pid = env.pg.postmaster_pid()
        for label in ("backend-a", "backend-b"):
            with env.connect(f"z4-positive-{label}") as conn:
                result, _ = exec_sql(ctx.evidence, conn, f"positive-inspect-{label}", "select z4_positive_control_inspect();")
                text = result.rows[0][0] if result.ok and result.rows else ""
                rows.append({"label": label, "ok": result.ok, "text": text, "pid": backend_pid(conn, ctx.evidence, f"positive-pid-{label}")})
        with env.connect("z4-positive-fresh") as fresh:
            fresh_ok = select1(ctx, fresh, "positive-fresh-select1")
        cluster = env.collect()
    texts = [row["text"] for row in rows]
    inherited_values = []
    for text in texts:
        marker = "inherited_pre_fork_engine=Some(\""
        if marker in text:
            inherited_values.append(text.split(marker, 1)[1].split("\")", 1)[0])
        elif "inherited_pre_fork_engine=Some" in text:
            inherited_values.append(text.split("inherited_pre_fork_engine=", 1)[1].split(" backend_pid=", 1)[0])
        else:
            inherited_values.append(None)
    same = len(set(inherited_values)) == 1 and inherited_values[0] is not None and "null" not in inherited_values[0].lower()
    mentions_postmaster = bool(inherited_values[0] and f"p{postmaster_pid}-" in inherited_values[0])
    passed = len(rows) == 2 and all(row["ok"] for row in rows) and same and mentions_postmaster and fresh_ok and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="both backends reported the same postmaster-created pre-fork engine identity, validating inspection sensitivity" if passed else "positive control did not detect identical inherited pre-fork state in both backends or cluster evidence was ambiguous",
        observed="success" if passed else "unclassified",
        backend={"rows": rows, "postmaster_pid": postmaster_pid},
        engine={"inherited_values": inherited_values, "same_inherited_identity": same, "mentions_postmaster_pid": mentions_postmaster},
        windows={"total_case_ms": 60000},
        physical={"positive_rows": rows, "fresh_select1": fresh_ok, "feature": "positive-control"},
        residue={"pass": fresh_ok and bool(cluster["log_scan"].get("pass")), "checks": {"fresh_select1": fresh_ok, "server_log_scan": bool(cluster["log_scan"].get("pass"))}},
    )


def run_l1(ctx: CaseContext) -> dict[str, Any]:
    input_bytes = bytes.fromhex("41424300ff")
    with PgEnv(ctx, preload=True) as env:
        time.sleep(3.0)
        startup_log = env.pg.log_path.read_text(encoding="utf-8", errors="replace") if env.pg.log_path and env.pg.log_path.is_file() else ""
        preload_bad = any(x in startup_log for x in ("FATAL", "PANIC", "could not load library"))
        with env.connect("z4-l1-target") as target:
            conf, _ = exec_sql(ctx.evidence, target, "configure-evidence-dir", f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});")
            if not conf.ok:
                raise HarnessBug("evidence configuration failed")
            before = inspect_json(ctx, target, "inspect-before-first-use")
            pid = backend_pid(target, ctx.evidence)
            hello, _ = hello_call(ctx, target, "l1-hello", input_bytes)
            after = persistent_info_json(ctx, target, "inspect-after-first-use")
            live = select1(ctx, target)
        time.sleep(0.25)
        with env.connect("z4-l1-postcheck") as post:
            postmaster_ok = select1(ctx, post, "postmaster-survival-select1")
        cluster = env.collect(expected_markers=[])
    hello_ok = validate_exact_hello(hello, input_bytes)
    pid_matches = after.get("backend_pid") == pid and f"p{pid}-" in str(after.get("engine_id"))
    lazy_ok = before.get("runtime_exists") is False and after.get("runtime_exists") is True
    ticker_ok = after.get("ticker", {}).get("present") is True and after.get("ticker", {}).get("signal_mask_rc") == 0
    passed = (not preload_bad) and lazy_ok and hello_ok and pid_matches and ticker_ok and live and postmaster_ok and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="preload postmaster started without creating engine/ticker state; first backend wasm use lazily created backend-local state and hello returned exact bytes" if passed else "preload/creation-before-use/first-use/residue predicate failed",
        observed="success" if passed else "unclassified",
        backend={"pid": pid, "select1": live, "postmaster_select1": postmaster_ok},
        engine={"before": before, "after": after, "pid_matches": pid_matches},
        inputs={"hello": input_bytes.hex()},
        windows={"post_start_settle_ms": 3000, "duration_ms": hello.duration_ms},
        physical={"hello_ok": hello_ok, "preload_bad": preload_bad, "startup_log_tail": startup_log[-1000:]},
        residue={"pass": postmaster_ok and bool(cluster["log_scan"].get("pass")), "checks": {"postmaster_select1": postmaster_ok, "server_log_scan": bool(cluster["log_scan"].get("pass"))}},
    )


def l2_phase(ctx: CaseContext, *, preload: bool, label: str) -> dict[str, Any]:
    rows = []
    with PgEnv(ctx, preload=preload, label=label) as env:
        for backend_label in ("backend-a", "backend-b"):
            with env.connect(f"z4-l2-{label}-{backend_label}") as conn:
                conf, _ = exec_sql(ctx.evidence, conn, f"{label}-{backend_label}-configure-evidence", f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});")
                if not conf.ok:
                    raise HarnessBug("evidence configuration failed")
                before = inspect_json(ctx, conn, f"{label}-{backend_label}-inspect-before")
                pid = backend_pid(conn, ctx.evidence, f"{label}-{backend_label}-pid")
                input_bytes = bytes.fromhex("41424300ff")
                hello, _ = hello_call(ctx, conn, f"{label}-{backend_label}-hello", input_bytes)
                after = persistent_info_json(ctx, conn, f"{label}-{backend_label}-inspect-after")
                rows.append({
                    "label": backend_label,
                    "pid": pid,
                    "before_runtime_exists": before.get("runtime_exists"),
                    "after_runtime_exists": after.get("runtime_exists"),
                    "engine_id": after.get("engine_id"),
                    "backend_pid_reported": after.get("backend_pid"),
                    "backend_boot": after.get("backend_boot"),
                    "ticker": after.get("ticker"),
                    "hello_ok": validate_exact_hello(hello, input_bytes),
                })
            time.sleep(0.1)
        with env.connect(f"z4-l2-{label}-postcheck") as post:
            post_ok = select1(ctx, post, f"{label}-postcheck-select1")
        cluster = env.collect()
    distinct = len({row["engine_id"] for row in rows}) == 2
    pids_distinct = len({row["pid"] for row in rows}) == 2
    each_ok = all(row["before_runtime_exists"] is False and row["after_runtime_exists"] is True and row["backend_pid_reported"] == row["pid"] and row["hello_ok"] and row["ticker"].get("present") for row in rows)
    return {"rows": rows, "distinct_engine_ids": distinct, "distinct_pids": pids_distinct, "each_ok": each_ok, "postmaster_select1": post_ok, "cluster": cluster, "pass": distinct and pids_distinct and each_ok and post_ok and bool(cluster["log_scan"].get("pass"))}


def run_l2(ctx: CaseContext) -> dict[str, Any]:
    normal = l2_phase(ctx, preload=False, label="normal")
    preload = l2_phase(ctx, preload=True, label="preload")
    registry = load_registry()
    positive = next((case for case in registry["cases"] if case["case_id"] == "L2-POSITIVE-CONTROL"), {})
    positive_passed = positive.get("state") == "pass"
    passed = normal["pass"] and preload["pass"] and positive_passed
    reason = "normal and preload phases both showed no engine at connect, distinct backend-local lazy engines/tickers, exact hello bytes, and clean postmasters; positive control passed" if passed else "backend-local isolation/lazy creation comparison failed or positive-control sensitivity prerequisite did not pass"
    return outcome(
        state="pass" if passed else "fail",
        reason=reason,
        observed="success" if passed else "unclassified",
        backend={"normal": normal["rows"], "preload": preload["rows"]},
        engine={"normal_distinct": normal["distinct_engine_ids"], "preload_distinct": preload["distinct_engine_ids"], "positive_control_state": positive.get("state")},
        inputs={"hello": "41424300ff"},
        physical={"normal": {k: v for k, v in normal.items() if k != "cluster"}, "preload": {k: v for k, v in preload.items() if k != "cluster"}, "positive_control_required_and_state": positive.get("state")},
        residue={"pass": normal["pass"] and preload["pass"], "checks": {"normal_phase": normal["pass"], "preload_phase": preload["pass"], "positive_control_passed": positive_passed}},
    )


def run_l3(ctx: CaseContext) -> dict[str, Any]:
    rows = []
    input_bytes = bytes.fromhex("41424300ff")
    with PgEnv(ctx) as env:
        for index in range(5):
            with env.connect(f"z4-l3-backend-{index}") as conn:
                configure_runtime_and_evidence(ctx, conn, epoch=True, fuel=True, ticker=True, interval_ms=10)
                before = inspect_json(ctx, conn, f"l3-{index}-inspect-before")
                pid = backend_pid(conn, ctx.evidence, f"l3-{index}-pid")
                sql = f"select z4_hello_metrics(decode('{input_bytes.hex()}','hex'));"
                first, _ = exec_sql(ctx.evidence, conn, f"l3-{index}-hello-first", sql)
                first_json = parse_json_text(first.rows[0][0] if first.ok and first.rows else None)
                mid_info = persistent_info_json(ctx, conn, f"l3-{index}-inspect-mid")
                second, _ = exec_sql(ctx.evidence, conn, f"l3-{index}-hello-second", sql)
                second_json = parse_json_text(second.rows[0][0] if second.ok and second.rows else None)
                after = persistent_info_json(ctx, conn, f"l3-{index}-inspect-after")
                rows.append({"index": index, "pid": pid, "before": before, "first": first_json, "second": second_json, "mid": mid_info, "after": after})
            time.sleep(0.05)
        with env.connect("z4-l3-postcheck") as post:
            post_ok = select1(ctx, post, "l3-postcheck-select1")
        cluster = env.collect()
    def row_ok(row):
        first = row["first"] if isinstance(row["first"], dict) else {}
        second = row["second"] if isinstance(row["second"], dict) else {}
        return (
            row["before"].get("runtime_exists") is False
            and row["after"].get("runtime_exists") is True
            and row["mid"].get("engine_id") == row["after"].get("engine_id")
            and first.get("success") is True
            and second.get("success") is True
            and first.get("output_bytes_hex") == exact_hello_hex(input_bytes)
            and second.get("output_bytes_hex") == exact_hello_hex(input_bytes)
            and first.get("instantiate_ns", 0) > 0
            and first.get("typed_call_wall_ns", 0) > 0
            and row["after"].get("engine_creation_ns", 0) > 0
        )
    checks = [row_ok(row) for row in rows]
    passed = len(rows) == 5 and all(checks) and post_ok and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="5/5 fresh backends showed lazy first-use creation, exact hello bytes, monotonic timing fields, and warm reuse without a second engine" if passed else "lazy creation/timing/exact-output/warm-reuse predicate failed",
        observed="success" if passed else "unclassified",
        backend={"rows": [{"index": r["index"], "pid": r["pid"]} for r in rows]},
        engine={"rows": [{"index": r["index"], "engine_id": r["after"].get("engine_id"), "engine_creation_ns": r["after"].get("engine_creation_ns")} for r in rows]},
        inputs={"hello": input_bytes.hex()},
        physical={"rows": rows, "row_checks": checks},
        residue={"pass": post_ok and bool(cluster["log_scan"].get("pass")), "checks": {"postmaster_select1": post_ok, "server_log_scan": bool(cluster["log_scan"].get("pass"))}},
    )


def parse_exit_joins(cluster: dict[str, Any]) -> dict[int, dict[str, Any]]:
    rows = {}
    for file_row in cluster.get("exit_files", []):
        events = file_row.get("events", [])
        pid = None
        for event in events:
            if event.get("event") == "exit_hook_enter":
                pid = event.get("pid")
        join = next((event for event in events if event.get("event") == "join_end_or_join_error"), None)
        if pid is not None:
            rows[int(pid)] = {"events": events, "join": join, "path": file_row.get("path")}
    return rows


def run_l4(ctx: CaseContext) -> dict[str, Any]:
    rows = []
    with PgEnv(ctx) as env:
        for index in range(5):
            with env.connect(f"z4-l4-backend-{index}") as conn:
                configure_runtime_and_evidence(ctx, conn, epoch=True, fuel=True, ticker=True, interval_ms=10)
                pid = backend_pid(conn, ctx.evidence, f"l4-{index}-pid")
                prep, _ = exec_sql(ctx.evidence, conn, f"l4-{index}-prepare-idle-store", "select z4_prepare_idle_store(30);")
                info = persistent_info_json(ctx, conn, f"l4-{index}-info")
                rows.append({"index": index, "pid": pid, "prepare_ok": prep.ok, "prepare_text": prep.rows[0][0] if prep.ok and prep.rows else prep.error_message[:200], "engine_id": info.get("engine_id"), "ticker": info.get("ticker")})
            time.sleep(0.12)
            with env.connect(f"z4-l4-post-{index}") as post:
                rows[-1]["postmaster_select1_after_exit"] = select1(ctx, post, f"l4-{index}-postmaster-select1")
        cluster = env.collect()
    joins = parse_exit_joins(cluster)
    order = ["exit_hook_enter", "ticker_stop_requested", "join_begin", "join_end_or_join_error", "exit_hook_leave"]
    for row in rows:
        evidence = joins.get(row["pid"], {})
        events = evidence.get("events", [])
        names = [event.get("event") for event in events]
        join = evidence.get("join") or {}
        row["exit_evidence_present"] = bool(events)
        row["event_order_exact"] = names == order
        row["join_latency_ms"] = join.get("join_latency_ms")
        row["joined"] = join.get("joined") is True and join.get("join_error") is False
        row["join_within_bound"] = row["join_latency_ms"] is not None and row["join_latency_ms"] <= 2000
        row["classifiable"] = row["exit_evidence_present"] and row["event_order_exact"] and row["joined"] and row["join_within_bound"]
    passed = len(rows) == 5 and all(row["prepare_ok"] and row["postmaster_select1_after_exit"] and row["classifiable"] for row in rows) and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="5/5 normal backend exits completed real ticker joins within 2000 ms with exact exit-event ordering" if passed else "one or more normal backend exits had missing/out-of-order/slow/failed ticker join evidence",
        observed="success" if passed else "cleanup-failure",
        backend={"rows": [{"index": r["index"], "pid": r["pid"], "join_latency_ms": r.get("join_latency_ms"), "classifiable": r.get("classifiable")} for r in rows]},
        engine={"rows": [{"pid": r["pid"], "engine_id": r["engine_id"], "ticker": r["ticker"]} for r in rows]},
        inputs={"armed_store_no_execution_epoch_deadline_ticks": input_hex_u64(30)},
        windows={"join_bound_ms": 2000},
        physical={"rows": rows, "exit_join_count": len(joins)},
        residue={"pass": passed, "checks": {"five_of_five_bounded_joins": all(row.get("join_within_bound") for row in rows), "postmaster_select1_each": all(row["postmaster_select1_after_exit"] for row in rows), "server_log_scan": bool(cluster["log_scan"].get("pass"))}},
    )


def run_l5(ctx: CaseContext) -> dict[str, Any]:
    input_bytes = bytes.fromhex("41424300ff")
    with PgEnv(ctx) as env:
        with env.connect("z4-l5-target") as target:
            configure_runtime_and_evidence(ctx, target, epoch=True, fuel=True, ticker=True, interval_ms=10)
            pid = backend_pid(target, ctx.evidence)
            hello0, _ = hello_call(ctx, target, "l5-initial-hello", input_bytes)
            pre = persistent_info_json(ctx, target, "l5-pre-error-info")
            host, _ = exec_sql(ctx.evidence, target, "l5-protected-host-pg-error", "select z4_host_import_pg_error_probe();")
            host_text = host.rows[0][0] if host.ok and host.rows else ""
            trap, trap_state = exec_sql(ctx.evidence, target, "l5-guest-trap", f"select z4_trap(decode('{input_bytes.hex()}','hex'));")
            live0 = select1(ctx, target, "l5-select1-after-errors")
            hello1, _ = hello_call(ctx, target, "l5-hello-after-1", input_bytes)
            hello2, _ = hello_call(ctx, target, "l5-hello-after-2", input_bytes)
            post = persistent_info_json(ctx, target, "l5-post-error-info")
            residue = formal_residue(ctx, env, target, pid)
        cluster = env.collect()
    hello_ok = validate_exact_hello(hello0, input_bytes) and validate_exact_hello(hello1, input_bytes) and validate_exact_hello(hello2, input_bytes)
    host_ok = host.ok and "protected_pg_error_converted" in host_text and "division" in host_text.lower() or host.ok and "22012" in host_text
    trap_ok = (not trap.ok) and trap_state == "38000"
    same_engine = pre.get("engine_id") == post.get("engine_id")
    ticker_coherent = post.get("ticker", {}).get("present") is True
    passed = hello_ok and host_ok and trap_ok and live0 and same_engine and ticker_coherent and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="ordinary protected PostgreSQL ERROR and guest trap were classified without connection loss; same engine/ticker remained usable for later fresh Store calls" if passed else "backend death, silent engine/ticker corruption, misclassification, or residue after ERROR/trap",
        observed="controlled-trap" if trap_ok else "unclassified",
        backend={"pid": pid, "select1_after_errors": live0},
        engine={"pre": pre, "post": post, "same_engine": same_engine, "ticker_coherent": ticker_coherent},
        inputs={"hello_trap": input_bytes.hex(), "host_import": "z4-host"},
        physical={"host_ok": host_ok, "host_text": host_text[:700], "trap_sqlstate": trap_state, "trap_error": trap.error_message.strip()[:400], "hello_ok": hello_ok},
        residue=residue,
    )


def run_l7(ctx: CaseContext) -> dict[str, Any]:
    input_bytes = bytes.fromhex("41424300ff")
    with PgEnv(ctx) as env:
        old_conn = env.connect("z4-l7-old-backend")
        configure_runtime_and_evidence(ctx, old_conn, epoch=True, fuel=True, ticker=True, interval_ms=10)
        old_pid = backend_pid(old_conn, ctx.evidence, "l7-old-pid")
        hello0, _ = hello_call(ctx, old_conn, "l7-old-hello", input_bytes)
        old_info = persistent_info_json(ctx, old_conn, "l7-old-info")
        restart = env.pg.restart_fast(timeout=35)
        try:
            old_conn.close()
        except Exception:
            pass
        time.sleep(0.3)
        with env.connect("z4-l7-new-backend") as new_conn:
            conf, _ = exec_sql(ctx.evidence, new_conn, "l7-new-configure-evidence", f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});")
            before = inspect_json(ctx, new_conn, "l7-new-inspect-before")
            new_pid = backend_pid(new_conn, ctx.evidence, "l7-new-pid")
            hello1, _ = hello_call(ctx, new_conn, "l7-new-hello", input_bytes)
            after = persistent_info_json(ctx, new_conn, "l7-new-info")
            live = select1(ctx, new_conn, "l7-new-select1")
        cluster = env.collect()
    restart_ok = restart.exit_code == 0 and restart.record["duration_ms"] <= 30000
    no_inherited = before.get("runtime_exists") is False and after.get("backend_pid") == new_pid and after.get("engine_id") != old_info.get("engine_id")
    old_exit_seen = any(event.get("pid") == old_pid and event.get("event") == "exit_hook_enter" for event in cluster.get("exit_events", []))
    passed = restart_ok and validate_exact_hello(hello0, input_bytes) and validate_exact_hello(hello1, input_bytes) and no_inherited and live and old_exit_seen and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="fast restart completed, old backend exit was classified, and the new backend lazily created independent state with exact hello output" if passed else "restart hang/failure, stale identity inheritance, missing old-exit classification, or fresh validation failure",
        observed="success" if passed else "unclassified",
        backend={"old_pid": old_pid, "new_pid": new_pid, "new_select1": live},
        engine={"old": old_info, "new": after, "independent": no_inherited},
        inputs={"hello": input_bytes.hex()},
        windows={"restart_duration_ms": restart.record["duration_ms"], "restart_budget_ms": 30000},
        physical={"restart_exit_code": restart.exit_code, "old_exit_seen": old_exit_seen, "restart_stderr": restart.stderr_text[-500:]},
        residue={"pass": passed, "checks": {"restart_within_budget": restart_ok, "fresh_select1": live, "server_log_scan": bool(cluster["log_scan"].get("pass"))}},
    )


def run_l8(ctx: CaseContext) -> dict[str, Any]:
    gate = threading.Event()
    statements: list[AsyncStatement] = []
    with PgEnv(ctx) as env:
        for index in range(4):
            setup = [
                f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});",
                "select z4_configure_runtime(true,false,true,10);",
            ]
            followups = {
                "boundary": "select z4_last_boundary_report();",
                "inspect": "select z4_inspect();",
                "select1": "select 1;",
                "hello": "select encode(z4_hello(decode('41424300ff','hex')),'hex');",
            }
            stmt = AsyncStatement(env, ctx.evidence, f"l8-spin-{index}", "select z4_guest_spin(30,-1);", setup_sql=setup, followup_sql=followups, gate=gate)
            statements.append(stmt)
            stmt.start()
        deadline = time.monotonic() + 5.0
        while any(stmt.pid is None for stmt in statements) and time.monotonic() < deadline:
            time.sleep(0.005)
        barrier_ready = all(stmt.pid is not None for stmt in statements)
        gate.set()
        for stmt in statements:
            stmt.wait(5.0)
        rows = [stmt.fact() for stmt in statements]
        engines = []
        for row in rows:
            inspect = parse_json_text((row.get("followups", {}).get("inspect", {}).get("rows") or [[None]])[0][0])
            row["inspect_json"] = inspect
            engines.append(inspect.get("engine_id") if isinstance(inspect, dict) else None)
            boundary = parse_json_text((row.get("followups", {}).get("boundary", {}).get("rows") or [[None]])[0][0])
            row["boundary_json"] = boundary
        with env.connect("z4-l8-residue-target") as residue_target:
            pid = backend_pid(residue_target, ctx.evidence, "l8-residue-pid")
            residue = formal_residue(ctx, env, residue_target, pid)
        cluster = env.collect()
    def row_ok(row):
        boundary = row.get("boundary_json") if isinstance(row.get("boundary_json"), dict) else {}
        return (
            row["done"] and row["sqlstate"] == "53000"
            and boundary.get("typed_trap") == "Interrupt"
            and row.get("duration_ms") is not None and 200 <= row["duration_ms"] <= 1000
            and row.get("followups", {}).get("select1", {}).get("rows") == [["1"]]
            and (row.get("followups", {}).get("hello", {}).get("rows") or [[None]])[0][0] == exact_hello_hex(bytes.fromhex("41424300ff"))
        )
    row_checks = [row_ok(row) for row in rows]
    distinct_engines = len(set(engines)) == 4 and all(engines)
    passed = barrier_ready and len(rows) == 4 and all(row_checks) and distinct_engines and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="4/4 overlapping backends had distinct local engines/tickers and independent epoch Trap::Interrupt outcomes within the pre-registered window" if passed else "cross-backend interference, missing/late trap, non-distinct engine state, or residue",
        observed="controlled-trap" if all(row_checks) else "unclassified",
        backend={"rows": [{"pid": r["pid"], "duration_ms": r.get("duration_ms"), "sqlstate": r["sqlstate"]} for r in rows], "barrier_ready": barrier_ready},
        engine={"engine_ids": engines, "distinct": distinct_engines},
        inputs={"spin": ""},
        windows={"epoch_deadline_ticks": 30, "expected_trap_window_ms": [200, 1000], "hard_cap_ms": 3000},
        physical={"rows": rows, "row_checks": row_checks, "completion_order": sorted([{"pid": r["pid"], "ended_ns": r["ended_ns"]} for r in rows], key=lambda x: x["ended_ns"] or 0)},
        residue=residue,
    )


def run_l9(ctx: CaseContext) -> dict[str, Any]:
    delays = [0, 1, 2, 3, 5, 8, 13, 21, 34, 55]
    rows = []
    with PgEnv(ctx) as env:
        for index, delay_ms in enumerate(delays):
            with env.connect(f"z4-l9-backend-{index}") as conn:
                configure_runtime_and_evidence(ctx, conn, epoch=True, fuel=True, ticker=True, interval_ms=1)
                pid = backend_pid(conn, ctx.evidence, f"l9-{index}-pid")
                prep, _ = exec_sql(ctx.evidence, conn, f"l9-{index}-prepare-idle", "select z4_prepare_idle_store(30);")
                time.sleep(delay_ms / 1000.0)
                rows.append({"index": index, "delay_ms": delay_ms, "pid": pid, "prepare_ok": prep.ok})
            time.sleep(0.03)
        cluster = env.collect()
    joins = parse_exit_joins(cluster)
    order = ["exit_hook_enter", "ticker_stop_requested", "join_begin", "join_end_or_join_error", "exit_hook_leave"]
    for row in rows:
        evidence = joins.get(row["pid"], {})
        events = evidence.get("events", [])
        names = [event.get("event") for event in events]
        join = evidence.get("join") or {}
        row.update(
            exit_evidence_present=bool(events),
            event_order_exact=names == order,
            join_latency_ms=join.get("join_latency_ms"),
            joined=join.get("joined") is True and join.get("join_error") is False,
        )
        row["join_within_bound"] = row["join_latency_ms"] is not None and row["join_latency_ms"] <= 2000
        row["classifiable"] = bool(row["prepare_ok"] and row["exit_evidence_present"] and row["event_order_exact"] and row["joined"] and row["join_within_bound"])
    passed = len(rows) == 10 and all(row["classifiable"] for row in rows) and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="10/10 idle backend close paths across scripted delays completed classifiable real ticker joins within 2000 ms" if passed else "one or more idle close paths deadlocked, exceeded bound, crashed, or lacked classifiable join evidence",
        observed="success" if passed else "cleanup-failure",
        backend={"rows": [{"index": r["index"], "delay_ms": r["delay_ms"], "pid": r["pid"], "join_latency_ms": r.get("join_latency_ms"), "classifiable": r.get("classifiable")} for r in rows]},
        inputs={"armed_store_no_execution_epoch_deadline_ticks": input_hex_u64(30)},
        windows={"join_bound_ms": 2000, "close_delays_ms": delays},
        physical={"rows": rows, "exit_join_count": len(joins)},
        residue={"pass": passed, "checks": {"ten_of_ten_classifiable": all(row["classifiable"] for row in rows), "server_log_scan": bool(cluster["log_scan"].get("pass"))}},
    )

# ---------------------------------------------------------------------------
# Dispatcher and machine-matrix update logic


def matrix_run_id() -> str:
    return os.environ.get("Z4_MATRIX_RUN_ID") or "manual-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def archive_preexisting_path(path: Path, run_id: str, category: str) -> str | None:
    if not path.exists():
        return None
    archive_root = Z4_DIR / "evidence" / "archive" / run_id / category
    archive_root.mkdir(parents=True, exist_ok=True)
    dest = archive_root / path.name
    index = 1
    while dest.exists():
        index += 1
        dest = archive_root / f"{path.name}.attempt{index}"
    shutil.move(str(path), str(dest))
    return str(dest)


def execute_case(case_id: str) -> dict[str, Any]:
    doc = load_registry()
    matches = [case for case in doc["cases"] if case["case_id"] == case_id]
    if len(matches) != 1:
        raise HarnessBug(f"unknown case id {case_id}")
    case = matches[0]
    runner = RUNNERS.get(case_id)
    if runner is None:
        raise HarnessBug(f"runner not implemented for {case_id}")
    run_id = matrix_run_id()
    case_dir_path = REPO_ROOT / case["evidence_paths"]["directory"]
    archived_from = archive_preexisting_path(case_dir_path, run_id, "preexisting-case-evidence")
    ctx = CaseContext(doc, case)
    if archived_from:
        ctx.evidence.event("preexisting-case-evidence-archived", archive_path=archived_from, run_id=run_id)
    ctx.evidence.event("case-execution-started", case_id=case_id, probe_sequence=case.get("probe_sequence", []))
    try:
        outcome_row = runner(ctx)
        if outcome_row.get("state") not in {"pass", "fail", "not-applicable", "not-executed/missing"}:
            raise HarnessBug(f"runner returned invalid state {outcome_row.get('state')!r}")
        result = ctx.finish(outcome_row)
    except HarnessBug as exc:
        result = ctx.finish(outcome(
            state="not-executed/missing",
            reason="harness bug/infrastructure failure; row intentionally not converted into candidate evidence: " + str(exc),
            observed="unclassified",
            physical={"harness_bug": str(exc), "type": type(exc).__name__},
            residue={"pass": False, "checks": {"harness_infrastructure": False}},
        ))
    except Exception as exc:  # noqa: BLE001
        result = ctx.finish(outcome(
            state="not-executed/missing",
            reason="unexpected harness exception; row intentionally not converted into candidate evidence: " + f"{type(exc).__name__}: {exc}",
            observed="unclassified",
            physical={"harness_bug": f"{type(exc).__name__}: {exc}", "type": type(exc).__name__},
            residue={"pass": False, "checks": {"harness_infrastructure": False}},
        ))
    if result["state"] != "not-executed/missing":
        update_registry_state(case_id, result["state"], result["state_reason"], ctx.result_path)
    ctx.evidence.event("case-execution-finished", state=result["state"], reason=result["state_reason"])
    # finish() already wrote harness evidence before this event; rewrite once so completion is preserved.
    ctx.evidence.write(ctx.artifacts_dir / "harness-evidence.json")
    return result


RUNNERS: dict[str, Runner] = {
    "CTRL-ARTIFACT-INTEGRITY": run_ctrl_artifact_integrity,
    "CTRL-POLICY-M0S0": run_ctrl_policy,
    "CTRL-POLICY-M1S1": run_ctrl_policy,
    "CTRL-POLICY-M0S1": run_ctrl_policy,
    "CTRL-POLICY-M1S0": run_ctrl_policy,
    "CTRL-FRESH-PER-CALL": run_ctrl_fresh_per_call,
    "CTRL-PERSISTENT-BASELINE": run_ctrl_persistent_baseline,
    "CTRL-EPOCH-MANUAL": run_ctrl_epoch_manual,
    "CTRL-EPOCH-TICKER-BASELINE": run_ctrl_epoch_ticker_baseline,
    "CTRL-DIRECT-SQL-CANCEL": run_ctrl_direct_sql_cancel,
    "L2-POSITIVE-CONTROL": run_l2_positive_control,
    "L1": run_l1,
    "L2": run_l2,
    "L3": run_l3,
    "L4": run_l4,
    "L5": run_l5,
    "L7": run_l7,
    "L8": run_l8,
    "L9": run_l9,
    "L6": (lambda ctx, _f='run_l6': globals()[_f](ctx)),
    "S1": (lambda ctx, _f='run_s1': globals()[_f](ctx)),
    "S1-NESTED-SHAPE": (lambda ctx, _f='run_s1_nested_shape': globals()[_f](ctx)),
    "S1-FUTURE-REENTRY": (lambda ctx, _f='run_s1_future_reentry': globals()[_f](ctx)),
    "S2": (lambda ctx, _f='run_s2': globals()[_f](ctx)),
    "S2-HOST-CANCEL": (lambda ctx, _f='run_s2_host_cancel': globals()[_f](ctx)),
    "S2-GUEST-CANCEL-EPOCH": (lambda ctx, _f='run_s2_guest_cancel_epoch': globals()[_f](ctx)),
    "S2-GUEST-CANCEL-FUEL": (lambda ctx, _f='run_s2_guest_cancel_fuel': globals()[_f](ctx)),
    "S2-GUEST-NO-INTERRUPT": (lambda ctx, _f='run_s2_guest_no_interrupt': globals()[_f](ctx)),
    "S3": (lambda ctx, _f='run_s3': globals()[_f](ctx)),
    "S3-TICKER-MEMCTX": (lambda ctx, _f='run_s3_memctx': globals()[_f](ctx)),
    "S3-TICKER-EREPORT": (lambda ctx, _f='run_s3_ereport': globals()[_f](ctx)),
    "P3": (lambda ctx, _f='run_p3': globals()[_f](ctx)),
    "P3-EPOCH-COMPANION": (lambda ctx, _f='run_p3_epoch': globals()[_f](ctx)),
    "P3-NO-FUEL-BASELINE": (lambda ctx, _f='run_p3_baseline': globals()[_f](ctx)),
    "HAZ-MIX-M0S0-THEN-M1S1": (lambda ctx, _f='run_haz_mix': globals()[_f](ctx)),
    "HAZ-MIX-M1S1-THEN-M0S0": (lambda ctx, _f='run_haz_mix': globals()[_f](ctx)),
    "HAZ-MIX-M0S1-THEN-M1S0": (lambda ctx, _f='run_haz_mix': globals()[_f](ctx)),
    "HAZ-MIX-M1S0-THEN-M0S1": (lambda ctx, _f='run_haz_mix': globals()[_f](ctx)),
    "WDG-CANDIDATE-FORM-MAP": (lambda ctx, _f='run_wdg': globals()[_f](ctx)),
}

MATRIX_CASE_ORDER = [
    "CTRL-ARTIFACT-INTEGRITY",
    "CTRL-POLICY-M0S0", "CTRL-POLICY-M1S1", "CTRL-POLICY-M0S1", "CTRL-POLICY-M1S0",
    "CTRL-FRESH-PER-CALL", "CTRL-PERSISTENT-BASELINE", "CTRL-EPOCH-MANUAL", "CTRL-EPOCH-TICKER-BASELINE", "CTRL-DIRECT-SQL-CANCEL",
    "L2-POSITIVE-CONTROL", "L1", "L2", "L3", "L4", "L5", "L7", "L8", "L9",
    "S1", "S1-NESTED-SHAPE", "S1-FUTURE-REENTRY",
    "P3", "P3-EPOCH-COMPANION", "P3-NO-FUEL-BASELINE",
    "S2", "S2-HOST-CANCEL", "S2-GUEST-CANCEL-EPOCH", "S2-GUEST-CANCEL-FUEL", "S2-GUEST-NO-INTERRUPT",
    "S3", "L6",
    "S3-TICKER-MEMCTX", "S3-TICKER-EREPORT",
    "HAZ-MIX-M0S0-THEN-M1S1", "HAZ-MIX-M1S1-THEN-M0S0", "HAZ-MIX-M0S1-THEN-M1S0", "HAZ-MIX-M1S0-THEN-M0S1",
    "WDG-CANDIDATE-FORM-MAP",
]


def matrix_summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    by_case = {}
    for row in results:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
        by_case[row["case_id"]] = {"state": row["state"], "observed_outcome": row.get("observed_outcome"), "result_path": str(REPO_ROOT / next((c for c in load_registry()["cases"] if c["case_id"] == row["case_id"]), {"evidence_paths": {"machine_result": ""}})["evidence_paths"]["machine_result"])}
    return {
        "schema": "v26-z4-matrix-summary-v1",
        "generated_at": utc_now(),
        "run_id": matrix_run_id(),
        "counts": counts,
        "cases": by_case,
        "mandatory_lifecycle": {case_id: by_case.get(case_id, {}).get("state", "not-run-in-this-command") for case_id in ("L2", "L4", "L6", "L8", "L9")},
    }


def run_matrix_cases(case_ids: list[str]) -> int:
    started = utc_now()
    run_id = "matrix-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    os.environ["Z4_MATRIX_RUN_ID"] = run_id
    MATRIX_UPDATE_LOG.parent.mkdir(parents=True, exist_ok=True)
    backup = MATRIX_UPDATE_LOG.parent / f"case-registry-before-{run_id}.json"
    shutil.copy2(REGISTRY_PATH, backup)
    archived_top_level = {}
    for name in ("matrix-command-log.json", "matrix-summary.json"):
        archived = archive_preexisting_path(Z4_DIR / "evidence" / name, run_id, "preexisting-command-artifacts")
        if archived:
            archived_top_level[name] = archived
    command_record = {"schema": "v26-z4-matrix-command-v1", "run_id": run_id, "started_at": started, "argv": sys.argv, "case_ids": case_ids, "registry_backup": str(backup), "archived_preexisting_top_level": archived_top_level}
    results = []
    exit_code = 0
    for case_id in case_ids:
        print(f"[matrix] start {case_id}", flush=True)
        row = execute_case(case_id)
        results.append(row)
        print(f"[matrix] done {case_id}: {row['state']} — {row['state_reason'][:140]}", flush=True)
    command_record["ended_at"] = utc_now()
    command_record["archive_root"] = str(Z4_DIR / "evidence" / "archive" / run_id)
    command_record["results"] = [{"case_id": row["case_id"], "state": row["state"], "observed_outcome": row["observed_outcome"]} for row in results]
    write_json(Z4_DIR / "evidence" / "matrix-command-log.json", command_record)
    summary = matrix_summary(results)
    write_json(Z4_DIR / "evidence" / "matrix-summary.json", summary)
    missing_mandatory = [row["case_id"] for row in results if row["state"] == "not-executed/missing"]
    if missing_mandatory:
        exit_code = 2
    print(json.dumps(summary["counts"], sort_keys=True), flush=True)
    return exit_code

# ---------------------------------------------------------------------------
# S1 host-external, future reentry, S2 cancellation, and P3 calibration rows


def run_s1(ctx: CaseContext) -> dict[str, Any]:
    spin = Z4_DIR / "component/artifacts/z4-spin-component.wasm"
    finite = Z4_DIR / "component/artifacts/z4-finite-work-component.wasm"
    out_path = ctx.artifacts_dir / "s1-host-probe.json"
    argv = [
        str(PGRX_DIR / "target/debug/z4_s1_host_probe"),
        "--spin-artifact", str(spin), "--finite-artifact", str(finite),
        "--spin-sha256", sha256_file(spin), "--finite-sha256", sha256_file(finite),
        "--output", str(out_path),
    ]
    cmd = ctx.evidence.run(argv, cwd=REPO_ROOT, timeout=10)
    data = parse_json_text(out_path.read_text() if out_path.is_file() else cmd.stdout_text)
    if not isinstance(data, dict):
        raise HarnessBug("S1 host probe did not produce machine JSON")
    ctx.evidence.artifact(out_path, role="host-external-s1-machine-artifact", repo_root=REPO_ROOT)
    workers = {w["label"]: w for w in data.get("workers", [])}
    a, b = workers.get("worker_a", {}), workers.get("worker_b", {})
    a_ok = a.get("trap_variant") == "Interrupt" and 40 <= a.get("end_rel_ms", -1) <= 150
    b_late = b.get("end_rel_ms", 0) >= 200
    b_ok = b.get("trap_variant") == "Interrupt" and 250 <= b.get("end_rel_ms", -1) <= 500
    joins_ok = data.get("capture_complete") is True and not data.get("worker_join_errors") and data.get("ticker", {}).get("join_error") is False
    artifacts_ok = data.get("artifact_validation", {}).get("matched_frozen_digests") is True
    passed = cmd.exit_code == 0 and a_ok and b_late and b_ok and joins_ok and artifacts_ok
    physical = {"machine_artifact": data, "worker_predicates": {"a_window": a_ok, "b_not_before_200ms": b_late, "b_window": b_ok, "selective_order": data.get("worker_a_finished_before_worker_b")}, "resource_model_recommendation": "per-Store epoch deadlines are selective at wasmtime primitive level in this host-external shape; this is not PostgreSQL integration proof"}
    return outcome(
        state="pass" if passed else "fail",
        reason="host-external same-Engine workers trapped selectively in their pre-registered per-Store deadline windows; artifact explicitly does not claim PostgreSQL integration evidence" if passed else "host-external workers were not deadline-selective, crashed/hung, or machine artifact/config/input evidence was incomplete",
        observed="controlled-trap" if a_ok and b_ok else ("host-process-crash" if cmd.exit_code < 0 else "unclassified"),
        inputs={"store_a_spin": "", "store_b_spin": ""},
        windows={"a_end_rel_ms": a.get("end_rel_ms"), "b_end_rel_ms": b.get("end_rel_ms"), "expected_a_ms": [40, 150], "expected_b_ms": [250, 500], "hard_cap_ms": 1000},
        physical=physical,
        residue={"pass": joins_ok and artifacts_ok, "checks": {"workers_joined": data.get("capture_complete") is True, "ticker_joined": data.get("ticker", {}).get("join_error") is False, "artifact_digests": artifacts_ok, "no_postgresql_contact": data.get("postgresql_contact") == "none"}},
    )


def run_s1_nested_shape(ctx: CaseContext) -> dict[str, Any]:
    src = (PGRX_DIR / "src/lib.rs").read_text(encoding="utf-8")
    facts = {
        "inspected_files": {"pgrx/src/lib.rs": sha256_file(PGRX_DIR / "src/lib.rs")},
        "future_reentry_entry_points": {"z4_future_reentry_probe": "z4_future_reentry_probe" in src, "run_inner_reentry_spin": "run_inner_reentry_spin" in src},
        "concurrent_nested_shape_present": False,
        "inspection_result": "the implemented Z4 harness contains only a synchronous serialized future-reentry simulation; no v26-supported concurrent nested guest-host-guest execution shape exists",
        "design_citation": "case-registry S1-NESTED-SHAPE probe sequence explicitly permits not-applicable when no such shape exists and forbids weakening primary host-external S1",
    }
    return outcome(
        state="not-applicable",
        reason="structural non-applicability declared by the design itself: inspection confirms no v26-supported nested concurrent shape exists; this does not weaken primary host-external S1 evidence",
        observed="unclassified",
        inputs={"harness_inspection": "no wasm input"},
        physical=facts,
        residue={"pass": True, "checks": {"inspection_recorded": True, "does_not_weaken_s1": True}},
    )


def run_s1_future_reentry(ctx: CaseContext) -> dict[str, Any]:
    with PgEnv(ctx) as env:
        with env.connect("z4-reentry-target") as target:
            configure_runtime_and_evidence(ctx, target, epoch=True, fuel=False, ticker=True, interval_ms=10)
            pid = backend_pid(target, ctx.evidence)
            result, sqlstate = exec_sql(ctx.evidence, target, "future-reentry-probe", "select z4_future_reentry_probe();")
            text = result.rows[0][0] if result.ok and result.rows else result.error_message
            live = select1(ctx, target)
            residue = formal_residue(ctx, env, target, pid)
        cluster = env.collect()
    inner_interrupt = "inner_error trap=Interrupt" in text
    outer_completed = result.ok and "future_reentry_outer_completed" in text
    passed = result.ok and inner_interrupt and outer_completed and live and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(
        state="pass" if passed else "fail",
        reason="serialized future-reentry simulation classified inner Trap::Interrupt while outer completed before its own longer deadline; evidence remains future-reentry-only" if passed else "inner/outer reentry classification, outer continuation, backend liveness, or residue failed",
        observed="controlled-trap" if inner_interrupt else "unclassified",
        backend={"pid": pid, "select1": live},
        inputs={"outer_host_import": "z4-reentry", "inner_spin": ""},
        windows={"inner_expected_window_ms": [40, 150], "outer_deadline_ticks": 60, "duration_ms": result.duration_ms},
        physical={"sqlstate": sqlstate, "result_text": text[:1500], "inner_interrupt": inner_interrupt, "outer_completed": outer_completed, "evidence_label": "future-reentry simulation only"},
        residue=residue,
    )


def finite_rows(ctx: CaseContext, env: PgEnv, conn, *, epoch: bool, fuel: bool, ticker: bool, deadline: int, fuel_units: int) -> list[dict[str, Any]]:
    configure_runtime_and_evidence(ctx, conn, epoch=epoch, fuel=fuel, ticker=ticker, interval_ms=10)
    levels = [10000, 100000, 1000000, 3000000]
    rows = []
    sequence = [(rep, level) for rep in range(12) for level in levels]
    for rep, level in sequence:
        sql = f"select z4_finite_work({level},{fuel_units if fuel else -1},{deadline if epoch else -1});"
        result, sqlstate = exec_sql(ctx.evidence, conn, f"finite-r{rep}-i{level}", sql)
        row = parse_json_text(result.rows[0][0] if result.ok and result.rows else None)
        if not isinstance(row, dict):
            row = {"success": False, "harness_parse_error": result.error_message[:300], "iterations": level}
        row.update(repetition=rep, sqlstate=sqlstate, sql_ok=result.ok, round_robin_index=len(rows))
        rows.append(row)
    return rows


def analyze_p3_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_level: dict[str, Any] = {}
    for level in [10000, 100000, 1000000, 3000000]:
        subset = [r for r in rows if r.get("iterations") == level]
        rates = [(r.get("consumed_fuel") or 0) / max(1, r.get("typed_call_wall_ns") or 1) for r in subset if r.get("success")]
        walls = [r.get("typed_call_wall_ns") for r in subset if r.get("success")]
        fuels = [r.get("consumed_fuel") for r in subset if r.get("success") and r.get("consumed_fuel") is not None]
        by_level[str(level)] = {"successful_rows": sum(1 for r in subset if r.get("success")), "fuel_per_ns_rate_distribution": distribution(rates), "wall_ns_distribution": distribution(walls), "consumed_fuel_distribution": distribution(fuels)}
    pairs = [(float(r.get("consumed_fuel")), float(r.get("typed_call_wall_ns"))) for r in rows if r.get("success") and r.get("consumed_fuel") is not None]
    regression = linear_regression([x for x, _ in pairs], [y for _, y in pairs])
    return {"by_iteration_count": by_level, "fuel_ns_regression": regression, "method_text": "distribution-only empirical calibration on macOS arm64 scratch PostgreSQL/wasmtime; fuel bounds instruction count, wall-clock conversion is environment-specific and not a production SLA or guarantee"}


def run_p3_like(ctx: CaseContext, *, companion: str) -> dict[str, Any]:
    spec = {
        "p3": (False, True, False, -1, 1000000000000),
        "epoch": (True, True, True, 100000, 1000000000000),
        "baseline": (False, False, False, -1, -1),
    }[companion]
    with PgEnv(ctx) as env:
        with env.connect("z4-p3-target") as target:
            rows = finite_rows(ctx, env, target, epoch=spec[0], fuel=spec[1], ticker=spec[2], deadline=spec[3], fuel_units=spec[4])
            pid = backend_pid(target, ctx.evidence)
            live = select1(ctx, target)
            residue = formal_residue(ctx, env, target, pid)
        cluster = env.collect()
    successful = sum(1 for r in rows if r.get("success") and r.get("completed_iterations") == r.get("iterations") and len(r.get("output_bytes_hex", "")) == 16)
    exact_inputs = all(r.get("input_bytes_hex") == input_hex_u64(r.get("iterations", -1)) for r in rows)
    analysis = analyze_p3_rows(rows)
    fuel_complete = all(r.get("fuel_before") is not None and r.get("fuel_after") is not None for r in rows) if spec[1] else all(r.get("fuel_before") is None for r in rows)
    comparison = {}
    if companion == "epoch":
        p3_path = REPO_ROOT / "v26/z4/evidence/cases/p3/result.json"
        if p3_path.is_file():
            prior = json.loads(p3_path.read_text())
            comparison = {"compared_to_p3_result": str(p3_path), "p3_state": prior.get("state"), "note": "descriptive comparison only, not benchmark-grade performance analysis", "epoch_rows_wall_median_ns": analysis["by_iteration_count"], "material_change_statement": "see per-level distributions; no performance significance is claimed"}
    passed = len(rows) == 48 and successful == 48 and exact_inputs and fuel_complete and live and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    label = {"p3": "48/48 finite-work fuel measurement rows", "epoch": "48/48 epoch-companion rows", "baseline": "48/48 no-fuel baseline rows"}[companion]
    write_json(ctx.artifacts_dir / "measurement-rows.json", rows)
    write_json(ctx.artifacts_dir / "distribution-analysis.json", analysis)
    return outcome(
        state="pass" if passed else "fail",
        reason=label + " captured with exact input/output contract and distribution-only method text" if passed else "measurement rows missing, fuel accounting incomplete, typed calls failed, or distribution artifact invalid",
        observed="success" if passed else "unclassified",
        backend={"pid": pid, "select1": live},
        inputs={"iteration_levels": [input_hex_u64(x) for x in [10000, 100000, 1000000, 3000000]], "round_robin": "12 repetitions per level, round-robin"},
        windows={"per_call_cap_ms": 2000, "row_count": len(rows)},
        physical={"successful_rows": successful, "analysis": analysis, "comparison": comparison, "host_load_caveat": "uncontrolled scratch host load; distribution-only evidence"},
        residue=residue,
    )


def run_p3(ctx: CaseContext) -> dict[str, Any]:
    return run_p3_like(ctx, companion="p3")


def run_p3_epoch(ctx: CaseContext) -> dict[str, Any]:
    return run_p3_like(ctx, companion="epoch")


def run_p3_baseline(ctx: CaseContext) -> dict[str, Any]:
    return run_p3_like(ctx, companion="baseline")


def run_s2(ctx: CaseContext) -> dict[str, Any]:
    with PgEnv(ctx) as env:
        with env.connect("z4-s2-target") as target:
            configure_runtime_and_evidence(ctx, target, epoch=True, fuel=False, ticker=True, interval_ms=10)
            pid = backend_pid(target, ctx.evidence)
            result, sqlstate = exec_sql(ctx.evidence, target, "s2-epoch-spin", "select z4_guest_spin(5,-1);")
            boundary = boundary_json(ctx, target)
            live = select1(ctx, target)
            residue = formal_residue(ctx, env, target, pid)
        cluster = env.collect()
    duration = result.duration_ms or 999999
    ok = (not result.ok) and sqlstate == "53000" and boundary.get("typed_trap") == "Interrupt" and boundary.get("class_tag") == "budget_exhausted_epoch" and 40 <= duration <= 150
    passed = ok and live and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(state="pass" if passed else "fail", reason="structured Trap::Interrupt became SQLSTATE 53000/class budget_exhausted_epoch at the outer boundary and backend survived cleanly" if passed else "epoch interruption missing/late/misclassified or residue dirty", observed="controlled-trap" if ok else "unclassified", backend={"pid": pid, "select1": live}, inputs={"spin": ""}, windows={"duration_ms": duration, "expected_trap_window_ms": [40, 150]}, physical={"sqlstate": sqlstate, "error": result.error_message.strip()[:500], "boundary": boundary}, residue=residue)


def host_cancel_subcase(ctx: CaseContext, env: PgEnv, label: str, use_timeout: bool) -> dict[str, Any]:
    setup = [
        f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});",
        "select z4_configure_runtime(false,false,false,10);",
    ]
    if use_timeout:
        setup.append("set statement_timeout = 150;")
    follow = {"boundary": "select z4_last_boundary_report();", "drops": "select z4_host_drop_events();", "select1": "select 1;"}
    stmt = AsyncStatement(env, ctx.evidence, label, "select z4_host_import_cancel_probe();", setup_sql=setup, followup_sql=follow)
    stmt.start()
    cancel_ns = None
    cancel_row = None
    if not use_timeout:
        deadline = time.monotonic() + 2
        while stmt.pid is None and time.monotonic() < deadline:
            time.sleep(0.005)
        if stmt.pid is not None:
            time.sleep(0.1)
            with env.connect(label + "-cancel-observer") as observer:
                cancel_ns = now_ns()
                cancel_row, _ = exec_sql(ctx.evidence, observer, label + "-pg-cancel", f"select pg_cancel_backend({stmt.pid})::text;")
    status = stmt.wait(4.0)
    fact = stmt.fact()
    boundary_raw = (fact.get("followups", {}).get("boundary", {}).get("rows") or [[None]])[0][0]
    boundary = parse_json_text(boundary_raw)
    if isinstance(boundary, dict):
        boundary = merge_cancel_receipt(boundary, cancel_ns)
    drops_raw = (fact.get("followups", {}).get("drops", {}).get("rows") or [[None]])[0][0]
    drops = parse_json_text(drops_raw)
    labels = [x.get("label") for x in drops] if isinstance(drops, list) else []
    expected = ["inner_protected_pg_section_boundary", "host_callback_entry_guard", "wasmtime_host_frame_boundary", "typed_call_caller_boundary"]
    term_ns = stmt.elapsed_after_ns(cancel_ns) if cancel_ns else None
    ok = (
        status == "completed" and fact["sqlstate"] == "57014" and isinstance(boundary, dict)
        and boundary.get("class_tag") == "query_canceled_host_import" and labels == expected
        and fact.get("followups", {}).get("select1", {}).get("rows") == [["1"]]
        and (term_ns is None or term_ns <= 2_000_000_000)
    )
    return {"fact": fact, "status": status, "cancel_requested_at_ns": cancel_ns, "cancel_result": cancel_row.rows if cancel_row else None, "boundary": boundary, "drop_events": drops, "drop_order_ok": labels == expected, "termination_after_cancel_ns": term_ns, "ok": ok}


def run_s2_host_cancel(ctx: CaseContext) -> dict[str, Any]:
    with PgEnv(ctx) as env:
        rows = {
            "pg_cancel": host_cancel_subcase(ctx, env, "host-cancel-pg", False),
            "statement_timeout": host_cancel_subcase(ctx, env, "host-cancel-timeout", True),
        }
        with env.connect("z4-host-cancel-residue") as target:
            pid = backend_pid(target, ctx.evidence)
            residue = formal_residue(ctx, env, target, pid)
        cluster = env.collect()
    passed = rows["pg_cancel"]["ok"] and rows["statement_timeout"]["ok"] and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(state="pass" if passed else "fail", reason="pg_cancel and statement_timeout subcases terminated inside bound as SQLSTATE 57014 with all Drop sentinels in reverse order and cleanup completed" if passed else "host cancellation/timeout was swallowed, slow, missing sentinel/cleanup evidence, or left residue", observed="controlled-error" if passed else "unclassified", inputs={"host_import": "z4-cancel"}, windows={"cancel_after_ms": 100, "statement_timeout_ms": 150, "termination_bound_ms": 2000}, physical=rows, residue=residue)


def run_guest_cancel(ctx: CaseContext, *, fuel_mode: bool) -> dict[str, Any]:
    budget = None
    if fuel_mode:
        p3_path = REPO_ROOT / "v26/z4/evidence/cases/p3/result.json"
        rows_path = REPO_ROOT / "v26/z4/evidence/cases/p3/artifacts/measurement-rows.json"
        if not rows_path.is_file():
            raise HarnessBug("S2-GUEST-CANCEL-FUEL cannot run because P3 measurement rows are absent")
        rows = json.loads(rows_path.read_text())
        sample = [r for r in rows if r.get("success") and r.get("iterations") in (1000000, 3000000) and r.get("consumed_fuel") is not None]
        if len(sample) != 24:
            raise HarnessBug(f"S2-GUEST-CANCEL-FUEL requires exactly 24 qualifying P3 rows, found {len(sample)}")
        rates = sorted((r["consumed_fuel"] / (r["typed_call_wall_ns"] / 1_000_000)) for r in sample)
        p95 = rates[22]
        budget = math.ceil(p95 * 500 * 1.25)
    with PgEnv(ctx) as env:
        setup = [f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});", "select z4_configure_runtime(false,true,false,10);" if fuel_mode else "select z4_configure_runtime(true,false,true,10);"]
        spin_sql = f"select z4_guest_spin(-1,{budget});" if fuel_mode else "select z4_guest_spin(30,-1);"
        follow = {"boundary": "select z4_last_boundary_report();", "select1": "select 1;"}
        stmt = AsyncStatement(env, ctx.evidence, "guest-cancel-target", spin_sql, setup_sql=setup, followup_sql=follow)
        stmt.start()
        deadline = time.monotonic() + 2
        while stmt.pid is None and time.monotonic() < deadline:
            time.sleep(0.005)
        if stmt.pid is None:
            raise HarnessBug("target backend pid unavailable for cancel")
        time.sleep(0.1)
        with env.connect("guest-cancel-observer") as observer:
            cancel_ns = now_ns()
            cancel_result, _ = exec_sql(ctx.evidence, observer, "guest-cancel-request", f"select pg_cancel_backend({stmt.pid})::text;")
        status = stmt.wait(3.0)
        fact = stmt.fact()
        boundary = parse_json_text((fact.get("followups", {}).get("boundary", {}).get("rows") or [[None]])[0][0])
        if isinstance(boundary, dict):
            boundary = merge_cancel_receipt(boundary, cancel_ns)
        latency_ns = stmt.elapsed_after_ns(cancel_ns)
        with env.connect("guest-cancel-residue-conn") as residue_conn:
            residue_pid = backend_pid(residue_conn, ctx.evidence, "guest-cancel-residue-pid")
            residue = formal_residue(ctx, env, residue_conn, residue_pid)
        cluster = env.collect()
    expected_class = "cancel_with_fuel_interruption" if fuel_mode else "cancel_with_epoch_interruption"
    expected_trap = "OutOfFuel" if fuel_mode else "Interrupt"
    bound_ns = 2_000_000_000 if fuel_mode else 1_000_000_000
    ok = (
        status == "completed" and fact["sqlstate"] == "57014" and isinstance(boundary, dict)
        and boundary.get("typed_trap") == expected_trap and boundary.get("class_tag") == expected_class
        and boundary.get("cancel_observed_at_ns") is not None and boundary.get("cancel_precedes_trap") is True
        and latency_ns is not None and latency_ns <= bound_ns
        and fact.get("followups", {}).get("select1", {}).get("rows") == [["1"]]
    )
    passed = ok and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(state="pass" if passed else "fail", reason=f"cancel was observed before {expected_trap}; outer boundary preserved SQLSTATE 57014/class {expected_class} with joint receipt inside bound" if passed else "cancel was swallowed, misclassified as budget/ordinary error, too slow, or left residue", observed="controlled-trap" if ok else "unclassified", inputs={"spin": "", "fuel_budget_units": budget}, windows={"cancel_after_ms": 100, "termination_after_cancel_ns": latency_ns, "bound_ns": bound_ns, "fuel_budget_formula": "ceil(nearest-rank-p95(rate over exactly 24 qualifying P3 rows)*500ms*1.25)" if fuel_mode else None}, physical={"fact": fact, "status": status, "cancel_result": cancel_result.rows if cancel_result else None, "joint_receipt": boundary}, residue=residue)


def run_s2_guest_cancel_epoch(ctx: CaseContext) -> dict[str, Any]:
    return run_guest_cancel(ctx, fuel_mode=False)


def run_s2_guest_cancel_fuel(ctx: CaseContext) -> dict[str, Any]:
    return run_guest_cancel(ctx, fuel_mode=True)


def run_s2_guest_no_interrupt(ctx: CaseContext) -> dict[str, Any]:
    with PgEnv(ctx) as env:
        setup = [f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});", "select z4_configure_runtime(false,false,false,10);"]
        stmt = AsyncStatement(env, ctx.evidence, "guest-no-interrupt-target", "select z4_guest_spin(-1,-1);", setup_sql=setup)
        stmt.start()
        deadline = time.monotonic() + 2
        while stmt.pid is None and time.monotonic() < deadline:
            time.sleep(0.005)
        if stmt.pid is None:
            raise HarnessBug("target backend pid unavailable")
        time.sleep(0.1)
        with env.connect("no-interrupt-observer") as observer:
            cancel_ns = now_ns()
            cancel_result, _ = exec_sql(ctx.evidence, observer, "no-interrupt-cancel", f"select pg_cancel_backend({stmt.pid})::text;")
        terminated_within_2000 = stmt.wait(2.0) == "completed"
        observation = {"terminated_within_2000ms": terminated_within_2000, "fact_at_observation": stmt.fact()}
        kill = None
        recovery_ok = False
        if not terminated_within_2000:
            kill = kill_verified_backend(ctx, env, stmt.pid, signal.SIGKILL, "s2-no-interrupt-cleanup")
            stmt.wait(5.0)
        time.sleep(1.0)
        try:
            with env.connect("no-interrupt-fresh-validation") as fresh:
                recovery_ok = select1(ctx, fresh, "no-interrupt-postmaster-validation")
        except Exception as exc:
            recovery_ok = False
            ctx.evidence.event("no-interrupt-validation-error", error=str(exc))
        cluster = env.collect(expected_markers=["signal", "unexpected EOF", "restart"])
    complete = cancel_result is not None and (terminated_within_2000 or (kill or {}).get("sent") is True) and recovery_ok
    outcome_name = "connection-loss" if not terminated_within_2000 else "controlled-error"
    return outcome(state="pass" if complete else "fail", reason="capture-only row completely classified zero-import guest cancellation coverage; no-interruption observation is not represented as safety evidence" if complete else "harness could not classify termination or validate SIGKILL cleanup/postmaster recovery", observed=outcome_name if complete else "unclassified", backend={"target_pid": stmt.pid}, inputs={"spin": ""}, windows={"cancel_after_ms": 100, "no_interrupt_observation_ms": 2000}, physical={"cancel_result": cancel_result.rows if cancel_result else None, "observation": observation, "sigkill_cleanup": kill, "postmaster_recovery_select1": recovery_ok, "final_fact": stmt.fact(), "safety_interpretation": "no-crash/no-termination capture is not production-safety proof"}, residue={"pass": recovery_ok, "checks": {"postmaster_recovery_select1": recovery_ok, "target_identity_validated": bool((kill or {}).get("validation", {}).get("valid", terminated_within_2000))}})

# ---------------------------------------------------------------------------
# S3 ticker API legality, destructive L6, mixed-policy hazards, and analysis


def run_s3(ctx: CaseContext) -> dict[str, Any]:
    ticker_src = (PGRX_DIR / "src/ticker.rs").read_text()
    code_only = "\n".join(line for line in ticker_src.splitlines() if not line.strip().startswith("//"))
    forbidden = {
        "pgrx_reference": "pgrx" in code_only,
        "pg_sys_reference": "pg_sys" in code_only,
        "spi_reference": "SPI_" in code_only,
        "memory_context_reference": "MemoryContext" in code_only,
    }
    audit_ok = not any(forbidden.values()) and "increment_epoch" in code_only and "pthread_sigmask" in code_only
    with PgEnv(ctx) as env:
        with env.connect("z4-s3-target") as target:
            configure_runtime_and_evidence(ctx, target, epoch=True, fuel=False, ticker=True, interval_ms=10)
            pid = backend_pid(target, ctx.evidence)
            result, sqlstate = exec_sql(ctx.evidence, target, "s3-spin", "select z4_guest_spin(5,-1);")
            boundary = boundary_json(ctx, target)
            info = persistent_info_json(ctx, target, "s3-inspect")
            live = select1(ctx, target)
            residue = formal_residue(ctx, env, target, pid)
        cluster = env.collect()
    dynamic_ok = (not result.ok) and sqlstate == "53000" and boundary.get("typed_trap") == "Interrupt" and info.get("ticker", {}).get("signal_mask_rc") == 0
    passed = audit_ok and dynamic_ok and live and residue["pass"] and bool(cluster["log_scan"].get("pass"))
    return outcome(state="pass" if passed else "fail", reason="static ticker audit and dynamic execution agree: ticker uses Rust/wasmtime primitives only, signal mask rc=0, epoch interruption works, and residue is clean" if passed else "ticker audit inconclusive/dirty or epoch dynamic evidence failed", observed="controlled-trap" if dynamic_ok else "unclassified", backend={"pid": pid, "select1": live}, engine=info, inputs={"spin": ""}, physical={"static_audit": {"ticker_rs_sha256": sha256_file(PGRX_DIR / "src/ticker.rs"), "forbidden_references": forbidden, "audit_ok": audit_ok}, "boundary": boundary, "sqlstate": sqlstate}, residue=residue)


def run_s3_ticker_hazard(ctx: CaseContext, *, ereport_variant: bool) -> dict[str, Any]:
    case_id = ctx.case_id
    func = "z4_hazard_ticker_ereport" if ereport_variant else "z4_hazard_ticker_memctx"
    with PgEnv(ctx, features=("ticker-hazards",)) as env:
        crash_or_loss = False
        with env.connect("z4-ticker-hazard-target") as target:
            conf, _ = exec_sql(ctx.evidence, target, "hazard-configure-evidence", f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});")
            pid = backend_pid(target, ctx.evidence)
            arm, _ = exec_sql(ctx.evidence, target, "hazard-arm", f"select z4_arm_hazard('{case_id}','{HAZARD_TOKEN}');")
            result, sqlstate = exec_sql(ctx.evidence, target, "hazard-start", f"select {func}('{case_id}');")
            start_text = result.rows[0][0] if result.ok and result.rows else result.error_message
            if not result.ok and ("server closed the connection" in result.error_message.lower() or result.status == -1):
                crash_or_loss = True
            time.sleep(5.0)
            alive = False
            if not crash_or_loss:
                probe, probe_state = exec_sql(ctx.evidence, target, "hazard-liveness", "select 1;")
                alive = probe.ok
                if alive:
                    stop, _ = exec_sql(ctx.evidence, target, "hazard-ticker-stop", "select z4_ticker_stop();")
                else:
                    crash_or_loss = True
        time.sleep(0.5)
        fresh_ok = False
        try:
            with env.connect("z4-hazard-fresh-validation") as fresh:
                fresh_ok = select1(ctx, fresh, "hazard-fresh-select1")
        except Exception:
            fresh_ok = False
        expected = ["signal", "memory context", "unexpected EOF"] if crash_or_loss else []
        cluster = env.collect(expected_markers=expected)
    log_text = cluster.get("log_text_tail", "")
    if crash_or_loss:
        observed = "backend-crash" if "signal" in log_text.lower() else "connection-loss"
    elif "memory context" in log_text.lower():
        observed = "backend-crash"
    elif not alive:
        observed = "hang"
    else:
        observed = "no-immediate-symptom"
    complete = arm.ok and (result.ok or crash_or_loss) and fresh_ok
    return outcome(state="pass" if complete else "fail", reason=f"capture-only ticker hazard fully classified as {observed}; design conclusion remains that ticker PostgreSQL API/memory-context access is forbidden and no-crash is not exculpatory" if complete else "hazard outcome, contamination containment, or postmaster/fresh validation could not be classified", observed=observed if complete else "unclassified", backend={"target_pid": pid, "survived_5s": alive}, inputs={"hazard_case": case_id}, windows={"hazard_window_ms": 5000}, physical={"arm_ok": arm.ok, "start_sqlstate": sqlstate, "start_result": start_text[:500], "observed_physical_outcome": observed, "fresh_validation": fresh_ok, "safety_interpretation": "capture-only; no-crash is not thread-safety or production approval evidence", "feature": "ticker-hazards"}, residue={"pass": fresh_ok, "checks": {"fresh_backend_validation": fresh_ok, "evidence_complete": complete}})


def run_s3_memctx(ctx: CaseContext) -> dict[str, Any]:
    return run_s3_ticker_hazard(ctx, ereport_variant=False)


def run_s3_ereport(ctx: CaseContext) -> dict[str, Any]:
    return run_s3_ticker_hazard(ctx, ereport_variant=True)


def run_l6(ctx: CaseContext) -> dict[str, Any]:
    subcases: dict[str, Any] = {}
    # Controlled FATAL in a dedicated scratch cluster.
    with PgEnv(ctx, label="fatal") as env:
        with env.connect("z4-l6-fatal-target") as target:
            configure_runtime_and_evidence(ctx, target, epoch=True, fuel=True, ticker=True, interval_ms=10)
            pid = backend_pid(target, ctx.evidence, "l6-fatal-pid")
            hello, _ = hello_call(ctx, target, "l6-fatal-create-engine")
            arm, _ = exec_sql(ctx.evidence, target, "l6-arm-fatal", f"select z4_arm_hazard('L6','{HAZARD_TOKEN}');")
            fatal_result, fatal_sqlstate = exec_sql(ctx.evidence, target, "l6-controlled-fatal", "select z4_controlled_fatal('L6');")
        time.sleep(1.0)
        fresh_ok = False
        try:
            with env.connect("z4-l6-fatal-fresh") as fresh:
                conf, _ = exec_sql(ctx.evidence, fresh, "l6-fresh-conf", f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});")
                fresh_hello, _ = hello_call(ctx, fresh, "l6-fresh-hello")
                fresh_ok = validate_exact_hello(fresh_hello)
        except Exception as exc:
            ctx.evidence.event("l6-fatal-validation-error", error=str(exc))
        fatal_cluster = env.collect(expected_markers=["FATAL"])
        subcases["fatal"] = {"pid": pid, "arm_ok": arm.ok, "hello_created": validate_exact_hello(hello), "sqlstate": fatal_sqlstate, "error": fatal_result.error_message.strip()[:500], "fresh_validation": fresh_ok, "cluster": {"restart_count": fatal_cluster["restart_or_recovery_marker_count"], "exit_events": fatal_cluster["exit_events"]}}
    # External SIGSEGV in a separate dedicated scratch cluster.
    with PgEnv(ctx, label="crash") as env2:
        gate = threading.Event()
        setup = [f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});", "select z4_configure_runtime(true,true,true,10);"]
        target_b = AsyncStatement(env2, ctx.evidence, "l6-crash-target-b", "select z4_prepare_idle_store(30);", setup_sql=setup, gate=gate, keep_open=True)
        sibling_c = AsyncStatement(env2, ctx.evidence, "l6-crash-sibling-c", "select z4_prepare_idle_store(30);", setup_sql=setup, gate=gate, keep_open=True)
        target_b.start(); sibling_c.start()
        gate.set()
        target_b.wait(3); sibling_c.wait(3)
        pid_b, pid_c = target_b.pid, sibling_c.pid
        identity = verify_backend_identity_for_signal(ctx, env2, pid_b or -1, "l6-sigsegv-target-b")
        injection = {"sent": False}
        if identity.get("valid") and pid_b:
            os.kill(pid_b, signal.SIGSEGV)
            injection = {"sent": True, "signal": "SIGSEGV", "sent_at_ns": now_ns(), "validation": identity}
            ctx.evidence.event("l6-sigsegv-sent", target_pid=pid_b, sibling_pid=pid_c)
        target_b.wait(5); sibling_c.wait(5)
        time.sleep(2.0)
        fresh_ok = False
        try:
            deadline = time.monotonic() + 28
            while time.monotonic() < deadline and not fresh_ok:
                try:
                    with env2.connect("z4-l6-crash-fresh") as fresh:
                        fresh_ok = select1(ctx, fresh, "l6-crash-fresh-select1")
                    if fresh_ok:
                        break
                except Exception:
                    time.sleep(0.5)
        except Exception:
            pass
        crash_cluster = env2.collect(expected_markers=["signal", "SIGSEGV", "segmentation", "unexpected EOF", "restart", "terminated"])
        subcases["crash"] = {"target_pid": pid_b, "sibling_pid": pid_c, "identity_validation": identity, "injection": injection, "target_fact": target_b.fact(), "sibling_fact": sibling_c.fact(), "fresh_validation": fresh_ok, "restart_count": crash_cluster["restart_or_recovery_marker_count"], "log_tail": crash_cluster["log_text_tail"][-1500:]}
    fatal = subcases["fatal"]
    crash = subcases["crash"]
    fatal_ok = fatal["arm_ok"] and fatal["hello_created"] and fatal["fresh_validation"] and fatal["error"]
    crash_ok = crash["injection"].get("sent") is True and crash["fresh_validation"] and crash["restart_count"] <= 2
    passed = fatal_ok and crash_ok
    return outcome(state="pass" if passed else "fail", reason="controlled FATAL and externally injected SIGSEGV were both captured with verified scratch target identity; postmaster/fresh-backend recovery validated without a restart loop above two cycles" if passed else "destructive capture incomplete, target identity precondition failed, sibling/postmaster recovery invalid, or restart behavior exceeded the pre-registered bound", observed="postmaster-recovery" if passed else "backend-crash", backend={"fatal_pid": fatal.get("pid"), "crash_target_pid": crash.get("target_pid"), "sibling_pid": crash.get("sibling_pid")}, inputs={"hello": "41424300ff", "armed_store_no_execution": input_hex_u64(30)}, windows={"fatal_observation_ms": 10000, "crash_observation_ms": 30000}, physical=subcases, residue={"pass": passed, "checks": {"fatal_fresh_validation": fatal.get("fresh_validation"), "crash_fresh_validation": crash.get("fresh_validation"), "restart_cycles_at_most_two": crash.get("restart_count", 99) <= 2, "sigsegv_identity_validated": crash["injection"].get("validation", {}).get("valid") is True}})


def run_haz_mix(ctx: CaseContext) -> dict[str, Any]:
    cfg = ctx.case["wasmtime_config"]
    first, second = cfg["first_engine"], cfg["second_engine"]
    args = (first["macos_use_mach_ports"], first["signals_based_traps"], second["macos_use_mach_ports"], second["signals_based_traps"])
    with PgEnv(ctx) as env:
        crash_or_loss = False
        with env.connect("z4-mix-target") as target:
            conf, _ = exec_sql(ctx.evidence, target, "mix-configure", f"select z4_configure_evidence_dir({sql_literal(str(ctx.artifacts_dir))});")
            pid = backend_pid(target, ctx.evidence)
            arm, _ = exec_sql(ctx.evidence, target, "mix-arm", f"select z4_arm_hazard('{ctx.case_id}','{HAZARD_TOKEN}');")
            sql = "select z4_hazard_mixed_policy('{}',{},{} {},{});".format(ctx.case_id, bool_label(args[0]), bool_label(args[1]), bool_label(args[2]), bool_label(args[3]))
            # format produces adjacent booleans incorrectly; build explicitly instead.
            sql = f"select z4_hazard_mixed_policy('{ctx.case_id}',{bool_label(args[0])},{bool_label(args[1])},{bool_label(args[2])},{bool_label(args[3])});"
            result, sqlstate = exec_sql(ctx.evidence, target, "mixed-policy-invocation", sql)
            text = result.rows[0][0] if result.ok and result.rows else result.error_message
            crash_or_loss = (not result.ok) and (result.status == -1 or "server closed" in result.error_message.lower() or "no connection" in result.connection_error_message.lower())
        time.sleep(0.5)
        fresh_ok = False
        try:
            with env.connect("z4-mix-fresh") as fresh:
                fresh_ok = select1(ctx, fresh, "mix-fresh-select1")
        except Exception:
            fresh_ok = False
        cluster = env.collect(expected_markers=["signal", "unexpected EOF"] if crash_or_loss else [])
    if crash_or_loss:
        observed = "backend-signal" if "signal" in cluster.get("log_text_tail", "").lower() else "connection-loss"
    elif result.ok:
        observed = "controlled-trap" if "trap" in text.lower() else "no-immediate-symptom"
    else:
        observed = "controlled-error"
    complete = arm.ok and (result.ok or crash_or_loss or sqlstate) and fresh_ok
    return outcome(state="pass" if complete else "fail", reason=f"mixed-policy hazard completely captured as {observed}; non-reproduction is not permission to mix configurations" if complete else "mixed-policy hazard outcome or postmaster/fresh validation was unclassifiable", observed=observed if complete else "unclassified", backend={"pid": pid}, inputs={"hello": "mixed", "trap": "mixed"}, physical={"first_engine": first, "second_engine": second, "sqlstate": sqlstate, "result_text": text[:1000], "connection_or_signal_loss": crash_or_loss, "fresh_validation": fresh_ok, "fixed_conclusion": "mixed trap configurations are forbidden regardless of single-run physical outcome"}, residue={"pass": fresh_ok, "checks": {"fresh_backend_validation": fresh_ok, "evidence_complete": complete}})


def run_wdg(ctx: CaseContext) -> dict[str, Any]:
    registry = load_registry()
    forms = registry["watchdog_form_matrix"]
    case_states = {c["case_id"]: c.get("state") for c in registry["cases"]}
    wasmtime_src = Path(os.path.expanduser("~/.cargo/registry/src"))
    inventory_hits = []
    api_structural = {"independent_per_store_wall_clock_cancel_api": "not-found-in-locked-wasmtime-44-source-inventory", "evidence": []}
    try:
        candidates = list(wasmtime_src.glob("*/wasmtime-44.0.0/src/runtime/store.rs"))
        if candidates:
            text = candidates[0].read_text(errors="replace")
            api_structural["evidence"] = [{"path": str(candidates[0]), "sha256": sha256_file(candidates[0]), "has_set_epoch_deadline": "set_epoch_deadline" in text, "has_epoch_deadline_trap": "epoch_deadline_trap" in text, "has_wall_clock_cancel_api_name": "wall_clock" in text and "cancel" in text}]
            inventory_hits.append(str(candidates[0]))
    except Exception as exc:
        api_structural["inventory_error"] = str(exc)
    comparisons = []
    for form in forms:
        rows = form.get("runtime_evidence_rows", [])
        comparisons.append({"id": form["id"], "classification": form["classification"], "runtime_evidence_rows": rows, "runtime_states": {r: case_states.get(r, "not-executed/missing") for r in rows}, "pre_registered_interpretation": form["pre_registered_interpretation"]})
    expected_ids = {"timer_plus_pg_cancel_backend", "timer_plus_host_checkpoint_flag", "timer_plus_supported_per_store_cancel_api", "timer_plus_engine_epoch_increment", "timer_plus_signal_or_thread_kill_inside_backend", "external_supervisor_process_isolation", "fuel_only_instruction_budget"}
    complete_ids = {f["id"] for f in forms} == expected_ids
    three = {
        "backend-local epoch ticker": {"input_rows": registry["three_candidate_comparison_rule"]["evidence_input_rows"]["backend-local epoch ticker"], "states": {r: case_states.get(r) for r in registry["three_candidate_comparison_rule"]["evidence_input_rows"]["backend-local epoch ticker"]}, "dimension_labels": {"continuous zero-import guest wall-clock enforceability": "supported" if case_states.get("S2") == "pass" and case_states.get("L8") == "pass" else "insufficient-evidence", "typed ordinary error boundary": "supported" if case_states.get("S2") == "pass" else "insufficient-evidence", "backend/process lifecycle and thread-join safety": "supported" if all(case_states.get(x) == "pass" for x in ("L2", "L4", "L6", "L8", "L9")) else "refuted" if any(case_states.get(x) == "fail" for x in ("L2", "L4", "L6", "L8", "L9")) else "insufficient-evidence"}},
        "other watchdog": {"dimension_labels": {"continuous zero-import guest wall-clock enforceability": "structurally-excluded", "typed ordinary error boundary": "insufficient-evidence", "independent per-Store wall-clock API": "structurally-unavailable-in-locked-wasmtime-shape"}},
        "no in-library epoch / degraded semantics or external executor": {"dimension_labels": {"fuel instruction-count bounds": "supported" if case_states.get("P3") == "pass" else "insufficient-evidence", "hard wall-clock guarantee": "refuted", "external executor": "out-of-scope-owner-decision"}},
    }
    analysis = {"forms": comparisons, "api_structural_inventory": api_structural, "three_candidate_inputs": three, "owner_contract_decision": "explicitly undecided", "no_new_watchdog_forms_introduced": True, "inventory_hits": inventory_hits}
    write_json(ctx.artifacts_dir / "watchdog-form-analysis.json", analysis)
    missing_forms = not complete_ids
    gaps = {r: s for form in forms for r, s in form.get("runtime_states", {}).items() if s in (None, "not-executed/missing")}
    passed = complete_ids and api_structural.get("evidence") and not missing_forms
    return outcome(state="pass" if passed else "fail", reason="fixed watchdog form map and three-candidate inputs are populated using only pre-registered rows/structural inventory; gaps and owner contract choice remain explicit" if passed else "watchdog form map incomplete or structural API inventory unavailable", observed="success" if passed else "unclassified", physical={**analysis, "explicit_runtime_evidence_gaps": gaps}, residue={"pass": passed, "checks": {"all_fixed_forms_present": complete_ids, "no_improvised_forms": True, "api_inventory_available": bool(api_structural.get("evidence")), "owner_contract_left_undecided": True}})
