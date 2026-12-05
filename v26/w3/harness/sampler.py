"""Lane-C external survival sampler scaffolding for W3.

The sampler observes process, connection, residue, and next-request facts from
outside the candidate executor.  It never treats absence of the Lane-B debug
surface as pass: unavailable observations are explicit structured `missing`
objects.  All probes are read-only SQL or local process inspection.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from typing import Any

from .evidence import utc_now
from .pq_ctypes import LibpqConnection, QueryResult, query_result_fields


def missing_observation(reason: str, **extra: Any) -> dict[str, Any]:
    return {"status": "missing", "reason": reason, **extra}


def _json_or_raw(text: str | None) -> Any:
    if text is None:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"raw_text": text}


def _quote_ident(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


class SurvivalSampler:
    def __init__(self, *, target: LibpqConnection, observer: LibpqConnection) -> None:
        self.target = target
        self.observer = observer

    @staticmethod
    def _execute_facts(conn: LibpqConnection, sql: str) -> dict[str, Any]:
        try:
            result = conn.execute(sql)
            return query_result_fields(result)
        except Exception as exc:  # noqa: BLE001 - sampler records inspection failure instead of crashing the gate
            return {"result_ok": False, "error_preview": f"{type(exc).__name__}: {exc}"}

    @staticmethod
    def _scalar_probe(conn: LibpqConnection, sql: str) -> tuple[str | None, dict[str, Any]]:
        try:
            result = conn.execute(sql)
        except Exception as exc:  # noqa: BLE001
            return None, {"result_ok": False, "error_preview": f"{type(exc).__name__}: {exc}"}
        value: str | None = None
        if result.ok and result.rows and result.rows[0]:
            value = result.rows[0][0]
        return value, query_result_fields(result)

    def target_backend_pid(self) -> tuple[int | None, dict[str, Any]]:
        value, facts = self._scalar_probe(self.target, "SELECT pg_backend_pid()::text")
        try:
            return (int(value) if value is not None else None), facts
        except ValueError:
            facts["parse_error"] = f"pg_backend_pid value was not an integer: {value!r}"
            return None, facts

    @staticmethod
    def process_exists(pid: int | None) -> bool | None:
        if pid is None:
            return None
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return None

    @staticmethod
    def rss_probe(pid: int | None) -> dict[str, Any]:
        if pid is None:
            return missing_observation("backend pid unavailable")
        argv = ["ps", "-o", "rss=", "-p", str(pid)]
        started = time.monotonic()
        try:
            done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=3, check=False)
        except Exception as exc:  # noqa: BLE001
            return missing_observation(f"rss probe failed: {type(exc).__name__}: {exc}")
        text = done.stdout.decode("utf-8", errors="replace").strip()
        probe = {
            "argv": argv,
            "exit_code": done.returncode,
            "duration_ms": round((time.monotonic() - started) * 1000, 3),
            "stderr_preview": done.stderr.decode("utf-8", errors="replace").strip()[:240],
        }
        try:
            return {"status": "observed", "rss_bytes": int(text) * 1024, **probe}
        except ValueError:
            return missing_observation(f"rss probe output was not an integer kilobyte value: {text!r}", **probe)

    def backend_activity(self, pid: int | None) -> dict[str, Any]:
        if pid is None:
            return missing_observation("backend pid unavailable")
        sql = (
            "SELECT row_to_json(a)::text FROM ("
            "SELECT pid, backend_start::text, state, xact_start::text, query_start::text, "
            "backend_xid::text, backend_xmin::text, wait_event_type, wait_event, query "
            f"FROM pg_stat_activity WHERE pid = {int(pid)}"
            ") a"
        )
        value, facts = self._scalar_probe(self.observer, sql)
        if value is None:
            return missing_observation("target backend row absent or unreadable in pg_stat_activity", query=facts)
        return {"status": "observed", "row": _json_or_raw(value), "query": facts}

    def lock_rows(self, pid: int | None) -> dict[str, Any]:
        if pid is None:
            return missing_observation("backend pid unavailable")
        sql = (
            "SELECT coalesce(jsonb_agg(row_to_json(l)::jsonb)::text, '[]') FROM ("
            "SELECT locktype, relation::text, page, tuple, virtualxid, transactionid::text, "
            "mode, granted, fastpath "
            f"FROM pg_locks WHERE pid = {int(pid)} ORDER BY locktype, mode, granted"
            ") l"
        )
        value, facts = self._scalar_probe(self.observer, sql)
        if value is None:
            return missing_observation("pg_locks probe failed", query=facts)
        rows = _json_or_raw(value)
        return {"status": "observed", "rows": rows, "row_count": len(rows) if isinstance(rows, list) else None, "query": facts}

    def function_probe(self, function_name: str) -> dict[str, Any]:
        sql = (
            "SELECT n.nspname, p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
            f"WHERE p.proname = '{function_name}' AND pg_get_function_identity_arguments(p.oid) = '' "
            "ORDER BY n.nspname LIMIT 1"
        )
        try:
            result = self.observer.execute(sql)
        except Exception as exc:  # noqa: BLE001
            return missing_observation(f"function lookup failed: {type(exc).__name__}: {exc}")
        if not result.ok or not result.rows:
            return missing_observation(f"{function_name}() is absent or not uniquely discoverable")
        schema, name = result.rows[0]
        if not schema or not name:
            return missing_observation(f"{function_name}() lookup returned incomplete identity")
        call_sql = f"SELECT {_quote_ident(schema)}.{_quote_ident(name)}()::text"
        value, facts = self._scalar_probe(self.observer, call_sql)
        if value is None:
            return missing_observation(f"{function_name}() call failed", query=facts)
        return {"status": "observed", "schema": schema, "value": _json_or_raw(value), "query": facts}

    def process_sample(self) -> dict[str, Any]:
        pid, pid_facts = self.target_backend_pid()
        return {
            "backend_pid": pid,
            "backend_pid_query": pid_facts,
            "pid_exists": self.process_exists(pid),
            "activity": self.backend_activity(pid),
            "rss": self.rss_probe(pid),
        }

    def connection_sample(self) -> dict[str, Any]:
        target_pid, pid_facts = self.target_backend_pid()
        return {
            "target_application_name": self.target.application_name,
            "observer_application_name": self.observer.application_name,
            "target_backend_pid": target_pid,
            "target_backend_pid_query": pid_facts,
            "target_libpq_backend_pid": None if self.target.closed else self.target.backend_pid(),
            "observer_libpq_backend_pid": None if self.observer.closed else self.observer.backend_pid(),
            "target_connection_status": None if self.target.closed else self.target.connection_status(),
            "observer_connection_status": None if self.observer.closed else self.observer.connection_status(),
            "target_transaction_status": self.target.transaction_status_name(),
            "observer_transaction_status": self.observer.transaction_status_name(),
            "automatic_reconnect_used": False,
        }

    def residue_sample(self) -> dict[str, Any]:
        pid, pid_facts = self.target_backend_pid()
        return {
            "backend_pid": pid,
            "backend_pid_query": pid_facts,
            "pg_stat_activity": self.backend_activity(pid),
            "pg_locks": self.lock_rows(pid),
            "executor_internal_state": self.function_probe("w3_debug_internal_state"),
        }

    def capture(self, sample_point: str) -> dict[str, Any]:
        db_time, db_time_facts = self._scalar_probe(self.observer, "SELECT clock_timestamp()::text")
        return {
            "sample_point": sample_point,
            "captured_at": utc_now(),
            "harness_monotonic_ns": time.monotonic_ns(),
            "db_clock_timestamp": db_time,
            "db_clock_query": db_time_facts,
            "process": self.process_sample(),
            "connection": self.connection_sample(),
            "residue": self.residue_sample(),
        }

    def next_request_probe(self, *, success_control_sql: str | None = None) -> dict[str, Any]:
        select_sql = "SELECT 1"
        try:
            select_result = self.target.execute(select_sql)
        except Exception as exc:  # noqa: BLE001
            return missing_observation(f"SELECT 1 next-request probe could not execute: {type(exc).__name__}: {exc}")
        select_facts = query_result_fields(select_result)
        out: dict[str, Any] = {
            "select_one": {
                **select_facts,
                "returned_one": select_result.ok and select_result.rows == [["1"]],
            }
        }
        if success_control_sql is None:
            out["success_control_execute_step"] = missing_observation(
                "Lane A success-control artifact coordinates or Lane B execute surface are unavailable"
            )
        else:
            try:
                control_result: QueryResult = self.target.execute(success_control_sql)
                out["success_control_execute_step"] = query_result_fields(control_result)
            except Exception as exc:  # noqa: BLE001
                out["success_control_execute_step"] = missing_observation(
                    f"success control execute_step probe failed: {type(exc).__name__}: {exc}"
                )
        return out


def unavailable_sample(sample_point: str, reason: str) -> dict[str, Any]:
    return {
        "sample_point": sample_point,
        "captured_at": utc_now(),
        "harness_monotonic_ns": time.monotonic_ns(),
        "status": "missing",
        "reason": reason,
        "process": missing_observation(reason),
        "connection": missing_observation(reason),
        "residue": missing_observation(reason),
    }
