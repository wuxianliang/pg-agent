"""Verified backend SIGKILL and crash-recovery primitive for the W8 spike.

This module implements the plan §3.4 mechanism only.  It deliberately does
not implement executor, retirement, observer/export, reconciliation, evidence
writer, or matrix logic.  The caller owns transaction construction and must
have already dispatched the window query with ``LibpqConnection.send_query``.

A terminal call consumes the victim and observer connection objects: after a
kill attempt they are never reused and are explicitly closed.  Reconciliation
must use the fresh recovery connection returned in ``BackendKillResult`` (or
open another fresh connection).  All connections are used only from the
caller's thread; this module does not share a ``PGconn`` across threads.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import math
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import time
from typing import Any

from v26.w8.harness.db import W8Scratch
from v26.w8.harness.pq import CONNECTION_BAD, CONNECTION_STATUS_NAMES, LibpqConnection, LibpqError, QueryResult

KILL_EVIDENCE_SCHEMA_VERSION = "w8-backend-kill-v1"
OUTCOME_KILL_VERIFIED = "kill_verified"
OUTCOME_WINDOW_MISS = "window_miss"
OUTCOME_KILL_UNVERIFIED = "kill_unverified"

_SIGNAL9_RE_TEMPLATE = r"client backend \(PID\s+{pid}\) was terminated by signal 9(?:: Killed: 9)?"
_REINITIALIZING_RE = re.compile(r"all server processes terminated; reinitializing")
_AUTOMATIC_RECOVERY_RE = re.compile(r"database system was not properly shut down; automatic recovery in progress")

_CONNECTION_BREAK_TEXT_MARKERS = (
    "server closed the connection",
    "connection lost",
    "terminating connection because of crash",
    "no connection to the server",
    "connection not open",
    "connection reset",
    "broken pipe",
    "socket is not connected",
)
_CONNECTION_SQLSTATES = {"57P01", "57P02", "57P03"}


class KillHarnessError(RuntimeError):
    """Caller/input contract violation or missing scratch-lifecycle precondition."""


@dataclass(frozen=True, slots=True)
class BackendKillResult:
    """Typed result of one backend-kill attempt.

    ``evidence`` is intentionally JSON-shaped (strings, numbers, booleans,
    nulls, lists, and dictionaries) so Lane D can write it without coupling to
    ctypes objects.  ``recovery_connection`` is the only live object and is
    always newly created after crash recovery; it is never an old victim or
    observer object.
    """

    outcome: str
    evidence: dict[str, Any]
    recovery_connection: LibpqConnection | None

    @property
    def ok(self) -> bool:
        return self.outcome == OUTCOME_KILL_VERIFIED


@dataclass(frozen=True, slots=True)
class PsIdentity:
    pid: int
    ppid: int
    lstart: str
    command: str
    raw_output: str
    lstart_epoch: float | None

    def evidence(self) -> dict[str, Any]:
        return {
            "pid": self.pid,
            "ppid": self.ppid,
            "lstart": self.lstart,
            "lstart_epoch": self.lstart_epoch,
            "command": self.command,
            "raw_output": self.raw_output,
        }


def _monotonic_ns() -> int:
    return time.monotonic_ns()


def _pause_until_interval(interval_s: float) -> None:
    """Bounded wait inside a monotonic polling loop.

    This is not a recovery-specific fixed sleep: every caller recomputes the
    interval from a monotonic deadline on each iteration.  ``select`` avoids
    depending on SIGALRM or thread mutation of the process clock.
    """
    if interval_s > 0:
        select.select([], [], [], min(interval_s, 0.1))


def _compact_text(text: object, limit: int = 500) -> str:
    compacted = " ".join(str(text or "").split())
    return compacted[:limit]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_lstart(lstart: str) -> float | None:
    try:
        return datetime.strptime(lstart, "%a %b %d %H:%M:%S %Y").timestamp()
    except (ValueError, OverflowError):
        return None


def _read_ps_identity(pid: int) -> tuple[PsIdentity | None, dict[str, Any]]:
    """Read ``ps -o pid,ppid,lstart,command`` for one pid without a shell."""
    argv = ["ps", "-o", "pid=,ppid=,lstart=,command=", "-p", str(int(pid))]
    started = time.monotonic()
    try:
        completed = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=4, check=False)
    except Exception as exc:  # noqa: BLE001 - local ps failure is kill evidence, not a process fact
        return None, {
            "argv": argv,
            "infrastructure_error": f"{type(exc).__name__}: {_compact_text(exc)}",
            "duration_ms": round((time.monotonic() - started) * 1000, 3),
        }

    stdout = completed.stdout.decode("utf-8", errors="replace")
    stderr = completed.stderr.decode("utf-8", errors="replace")
    evidence: dict[str, Any] = {
        "argv": argv,
        "exit_code": completed.returncode,
        "stdout": stdout.strip(),
        "stderr": _compact_text(stderr, 300),
        "duration_ms": round((time.monotonic() - started) * 1000, 3),
    }
    if completed.returncode != 0 or not stdout.strip():
        evidence["parse_error"] = "process absent or ps returned no row"
        return None, evidence

    line = next((item.strip() for item in stdout.splitlines() if item.strip()), "")
    parts = line.split()
    # lstart is ctime-shaped and therefore five whitespace-separated fields:
    # weekday, month, day, HH:MM:SS, year.  The command is the remainder.
    if len(parts) < 8:
        evidence["parse_error"] = "expected pid/ppid plus five lstart fields and a command"
        return None, evidence
    try:
        parsed_pid = int(parts[0])
        parsed_ppid = int(parts[1])
    except ValueError:
        evidence["parse_error"] = "pid/ppid fields are not integers"
        return None, evidence

    lstart = " ".join(parts[2:7])
    command = " ".join(parts[7:])
    identity = PsIdentity(
        pid=parsed_pid,
        ppid=parsed_ppid,
        lstart=lstart,
        command=command,
        raw_output=line,
        lstart_epoch=_parse_lstart(lstart),
    )
    evidence["identity"] = identity.evidence()
    return identity, evidence


def _first_command_token(command: str) -> str:
    return command.split(None, 1)[0] if command.split() else ""


def _same_filesystem_path(actual_text: str, expected: Path) -> bool:
    if not actual_text:
        return False
    try:
        return Path(actual_text).resolve() == expected.resolve()
    except OSError:
        return False


def _read_lsof_txt_paths(pid: int) -> dict[str, Any]:
    """Read the process's open text images with system ``lsof`` (no shell).

    PostgreSQL rewrites backend argv on macOS, so ``ps command`` cannot always
    prove the executable path.  The kernel-visible text-image list can.  This
    corroborates, rather than replaces, the required ps/ppid/lstart identity.
    """
    argv = ["lsof", "-a", "-p", str(int(pid)), "-d", "txt", "-Fn"]
    started = time.monotonic()
    try:
        completed = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=4, check=False)
    except Exception as exc:  # noqa: BLE001 - local inspection failure is evidence
        return {
            "argv": argv,
            "infrastructure_error": f"{type(exc).__name__}: {_compact_text(exc)}",
            "duration_ms": round((time.monotonic() - started) * 1000, 3),
            "txt_paths": [],
        }
    stdout = completed.stdout.decode("utf-8", errors="replace")
    stderr = completed.stderr.decode("utf-8", errors="replace")
    paths = [line[1:] for line in stdout.splitlines() if line.startswith("n")]
    return {
        "argv": argv,
        "exit_code": completed.returncode,
        "stderr": _compact_text(stderr, 300),
        "duration_ms": round((time.monotonic() - started) * 1000, 3),
        "txt_paths": paths,
        "first_txt_path": paths[0] if paths else None,
    }


def _verify_process_target(scratch: W8Scratch, target_pid: int) -> dict[str, Any]:
    """Verify backend ancestry, process identity, lstart, and copied-tree provenance.

    ``ps`` supplies the required pid/ppid/lstart/command identity.  PostgreSQL
    backends on macOS rewrite their process title to ``postgres: …``, so the
    backend command often cannot literally contain the copied executable path.
    Therefore this verifier accepts a direct ps command path when present but
    otherwise requires the kernel-visible first text image reported by ``lsof``
    to resolve to the copied scratch ``bin/postgres``.  It also requires the
    target ppid to equal the scratch postmaster pid and that postmaster's own
    ps command to resolve to the same copied executable.  No basename-only or
    postmaster-only substitute is accepted.
    """
    postmaster_pid = scratch.postmaster_pid()
    install_bin_dir = scratch.pg.install_bin_dir
    expected_postgres = (install_bin_dir / "postgres").resolve() if install_bin_dir is not None else None

    evidence: dict[str, Any] = {
        "target_pid": target_pid,
        "postmaster_pid": postmaster_pid,
        "expected_copied_postgres": str(expected_postgres) if expected_postgres is not None else None,
        "checks": {},
    }
    if not isinstance(target_pid, int) or target_pid <= 1:
        evidence["checks"]["target_pid_plausible"] = False
        evidence["valid"] = False
        evidence["reason"] = "target pid is missing or implausible"
        return evidence
    evidence["checks"]["target_pid_plausible"] = True

    if not isinstance(postmaster_pid, int) or postmaster_pid <= 1:
        evidence["checks"]["postmaster_pid_plausible"] = False
        evidence["valid"] = False
        evidence["reason"] = "scratch postmaster pid is missing or implausible"
        return evidence
    evidence["checks"]["postmaster_pid_plausible"] = True
    evidence["checks"]["target_is_not_postmaster"] = target_pid != postmaster_pid

    target, target_ps_evidence = _read_ps_identity(target_pid)
    postmaster, postmaster_ps_evidence = _read_ps_identity(postmaster_pid)
    evidence["target_ps"] = target_ps_evidence
    evidence["postmaster_ps"] = postmaster_ps_evidence

    target_ok = target is not None and target.pid == target_pid
    postmaster_ok = postmaster is not None and postmaster.pid == postmaster_pid
    evidence["checks"]["target_ps_row_present"] = target_ok
    evidence["checks"]["postmaster_ps_row_present"] = postmaster_ok

    ppid_matches = bool(target_ok and target is not None and target.ppid == postmaster_pid)
    evidence["checks"]["ppid_matches_scratch_postmaster"] = ppid_matches

    target_lstart_usable = False
    target_lstart_age_s: float | None = None
    if target is not None and target.lstart_epoch is not None:
        target_lstart_age_s = time.time() - target.lstart_epoch
        # Future timestamps indicate a parse/comparison error.  There is no
        # upper age bound because a matrix connection may legitimately be old.
        target_lstart_usable = target_lstart_age_s >= -2.0
    postmaster_lstart_usable = postmaster is not None and postmaster.lstart_epoch is not None
    evidence["target_lstart_age_s"] = target_lstart_age_s
    evidence["checks"]["target_lstart_parseable_and_not_future"] = target_lstart_usable
    evidence["checks"]["postmaster_lstart_parseable"] = bool(postmaster_lstart_usable)

    target_token = _first_command_token(target.command) if target is not None else ""
    postmaster_token = _first_command_token(postmaster.command) if postmaster is not None else ""
    target_direct = bool(expected_postgres is not None and _same_filesystem_path(target_token, expected_postgres))
    postmaster_direct = bool(expected_postgres is not None and _same_filesystem_path(postmaster_token, expected_postgres))
    target_lsof = _read_lsof_txt_paths(target_pid)
    target_lsof_first = str(target_lsof.get("first_txt_path") or "")
    target_txt_direct = bool(expected_postgres is not None and _same_filesystem_path(target_lsof_first, expected_postgres))
    target_backend_title = bool(
        target is not None
        and (target.command.startswith("postgres:") or target_token == "postgres" or target_token.endswith("/postgres"))
    )
    evidence.update(
        target_command_token=target_token,
        postmaster_command_token=postmaster_token,
        target_command_directly_names_copied_postgres=target_direct,
        target_lsof_txt=target_lsof,
        target_first_txt_image_directly_names_copied_postgres=target_txt_direct,
        postmaster_command_directly_names_copied_postgres=postmaster_direct,
        target_command_is_postgres_backend_title=target_backend_title,
    )
    evidence["checks"]["postmaster_command_belongs_to_copied_tree"] = postmaster_direct
    evidence["checks"]["target_command_is_postgres"] = target_direct or target_backend_title
    evidence["checks"]["target_executable_belongs_to_copied_tree"] = target_direct or target_txt_direct

    target_copied_executable = target_direct or target_txt_direct
    copied_tree_valid = ppid_matches and target_copied_executable
    evidence["copied_tree_verification_mode"] = (
        "target_command_direct" if target_direct else "target_txt_image_direct" if target_txt_direct else "unverified"
    )
    evidence["postmaster_ancestry_corroborated"] = ppid_matches and postmaster_direct
    evidence["checks"]["command_belongs_to_copied_scratch_tree"] = copied_tree_valid

    valid = all(bool(value) for value in evidence["checks"].values())
    evidence["valid"] = valid
    if not valid:
        failed = sorted(key for key, value in evidence["checks"].items() if not value)
        evidence["failed_checks"] = failed
        evidence["reason"] = "process identity/precedence verification failed"
    return evidence


def _same_process_instance(identity: PsIdentity, current: PsIdentity | None) -> bool:
    """Compare the immutable parts of the pre-kill process identity.

    PostgreSQL mutates backend command titles as state changes, so command text
    is deliberately not part of the equality test.  PID+PPID+lstart is the
    pid-reuse reduction required by the plan; lstart has one-second granularity
    on this platform and is evidence, not a cryptographic identity.
    """
    return current is not None and current.pid == identity.pid and current.ppid == identity.ppid and current.lstart == identity.lstart


def _pg_stat_activity_row(observer: LibpqConnection, pid: int) -> tuple[QueryResult | None, dict[str, str | None] | None, str | None]:
    query = (
        "SELECT pid::text, datname, usename, application_name, state, query, "
        "backend_start::text, xact_start::text, query_start::text, backend_type "
        f"FROM pg_stat_activity WHERE pid = {int(pid)}"
    )
    try:
        result = observer.execute(query)
    except Exception as exc:  # noqa: BLE001 - observer failure is typed window evidence
        return None, None, f"pg_stat_activity query raised: {type(exc).__name__}: {_compact_text(exc, 240)!r}"
    if not result.ok:
        return result, None, f"pg_stat_activity query failed: status={result.status_name} sqlstate={result.sqlstate!r} error={_compact_text(result.error_message, 240)!r}"
    rows = result.row_dicts()
    if len(rows) != 1:
        return result, None, f"pg_stat_activity row count for pid is {len(rows)}, expected exactly 1"
    return result, rows[0], None


def _validate_window_row(
    row: dict[str, str | None],
    *,
    victim: LibpqConnection,
    target_pid: int,
    expected_query_prefix: str,
    require_transaction: bool,
) -> list[str]:
    failures: list[str] = []
    if row.get("pid") != str(target_pid):
        failures.append("pid mismatch")
    if row.get("application_name") != victim.application_name:
        failures.append("application_name mismatch")
    if victim.user is not None and row.get("usename") != victim.user:
        failures.append("usename mismatch")
    if row.get("state") != "active":
        failures.append("state is not active")
    query = row.get("query") or ""
    if not query.startswith(expected_query_prefix):
        failures.append("query prefix mismatch")
    if row.get("backend_type") != "client backend":
        failures.append("backend_type is not client backend")
    if row.get("query_start") is None:
        failures.append("query_start is null")
    if require_transaction and row.get("xact_start") is None:
        failures.append("xact_start is null; not inside a transaction window")
    return failures


def _statement_surface_summary(entry: dict[str, Any]) -> dict[str, Any]:
    classification = entry.get("classification") or {}
    return {
        "sequence": entry.get("sequence"),
        "api": entry.get("api"),
        "completion_state": entry.get("completion_state"),
        "result_ok": entry.get("result_ok"),
        "first_keyword": classification.get("first_keyword"),
        "statement_class": classification.get("statement_class"),
        "transaction_control": classification.get("transaction_control"),
        "statement_sha256": entry.get("statement_sha256"),
        "start_monotonic_ns": entry.get("start_monotonic_ns"),
        "dispatch_monotonic_ns": entry.get("dispatch_monotonic_ns"),
        "completion_monotonic_ns": entry.get("completion_monotonic_ns"),
    }


def _explicit_transaction_evidence(victim: LibpqConnection) -> dict[str, Any]:
    """Prove an explicit transaction boundary from this connection's statement surface.

    PostgreSQL sets ``xact_start`` for an autocommit statement too, so the
    server-side timestamp alone cannot distinguish the required controlled
    mid-transaction window.  W8 drivers use this harness connection surface as
    the caller-side transaction-boundary evidence: an open successful
    BEGIN/START before the pending window statement with no intervening
    COMMIT/ROLLBACK.  A current batch beginning with BEGIN is deliberately not
    accepted because plan §3.3 requires statement-by-statement dispatch and
    forbids multi-statement window batches.  Statement text itself is not copied
    into this evidence, only classifications and hashes.
    """
    entries = victim.statement_surface()
    current = entries[-1] if entries else None
    current_is_pending_window = bool(
        current is not None and current.get("api") == "send_query" and current.get("completion_state") == "pending"
    )
    prior = entries[:-1] if current_is_pending_window else entries

    open_begin: dict[str, Any] | None = None
    boundary: dict[str, Any] | None = None
    for entry in reversed(prior):
        classification = entry.get("classification") or {}
        control = classification.get("transaction_control")
        if control in {"commit", "rollback"} and entry.get("result_ok") is True:
            boundary = entry
            break
        if control == "begin" and entry.get("result_ok") is True:
            open_begin = entry
            break

    current_classification = (current or {}).get("classification") or {}
    current_batch_begins_transaction = bool(
        current_is_pending_window and current_classification.get("transaction_control") == "begin"
    )
    explicit_open = open_begin is not None
    return {
        "explicit_open_transaction": explicit_open,
        "proof_mode": "prior_begin_without_commit" if open_begin is not None else "none",
        "batch_begin_rejected_by_plan": current_batch_begins_transaction,
        "open_begin": _statement_surface_summary(open_begin) if open_begin is not None else None,
        "commit_or_rollback_boundary": _statement_surface_summary(boundary) if boundary is not None else None,
        "current_pending_window": _statement_surface_summary(current) if current is not None and current_is_pending_window else None,
        "recent_statement_surface": [_statement_surface_summary(entry) for entry in entries[-12:]],
    }


def _wait_for_window(
    observer: LibpqConnection,
    victim: LibpqConnection,
    *,
    target_pid: int,
    expected_query_prefix: str,
    require_transaction: bool,
    timeout_s: float,
) -> tuple[bool, dict[str, Any]]:
    started = time.monotonic()
    started_ns = _monotonic_ns()
    deadline = started + timeout_s
    attempts = 0
    last_row: dict[str, str | None] | None = None
    last_failures: list[str] = []
    last_query_error: str | None = None
    ready_ns: int | None = None

    while True:
        attempts += 1
        _result, row, query_error = _pg_stat_activity_row(observer, target_pid)
        last_row = row
        last_query_error = query_error
        if query_error is None and row is not None:
            last_failures = _validate_window_row(
                row,
                victim=victim,
                target_pid=target_pid,
                expected_query_prefix=expected_query_prefix,
                require_transaction=require_transaction,
            )
        elif query_error is not None:
            last_failures = [query_error]
        else:
            last_failures = ["pg_stat_activity row unavailable"]

        if not last_failures:
            ready_ns = _monotonic_ns()
            break
        if time.monotonic() >= deadline:
            break
        _pause_until_interval(min(0.05, deadline - time.monotonic()))

    hit = not last_failures and last_row is not None
    evidence = {
        "hit": hit,
        "started_monotonic_ns": started_ns,
        "ready_monotonic_ns": ready_ns,
        "deadline_monotonic_s": deadline,
        "attempts": attempts,
        "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
        "last_failures": last_failures,
        "last_query_error": last_query_error,
        "window_hit_pg_stat_activity": dict(last_row or {}),
    }
    return hit, evidence


def _connection_state(conn: LibpqConnection) -> dict[str, Any]:
    state: dict[str, Any] = {
        "application_name": conn.application_name,
        "closed": conn.closed,
        "broken_flag": conn.broken,
        "pending": conn.pending,
    }
    if conn.closed:
        return state
    try:
        status = conn.connection_status()
        state["pqstatus"] = status
        state["connection_status"] = CONNECTION_STATUS_NAMES.get(status, f"CONNECTION_{status}")
        state["pqstatus_bad"] = status == CONNECTION_BAD
    except Exception as exc:  # noqa: BLE001 - evidence only
        state["pqstatus_error"] = f"{type(exc).__name__}: {_compact_text(exc)}"
    try:
        state["transaction_status"] = conn.transaction_status_name()
    except Exception as exc:  # noqa: BLE001 - evidence only
        state["transaction_status_error"] = f"{type(exc).__name__}: {_compact_text(exc)}"
    try:
        state["connection_error_message"] = _compact_text(conn.error_message(), 500)
    except Exception as exc:  # noqa: BLE001 - evidence only
        state["connection_error_read_error"] = f"{type(exc).__name__}: {_compact_text(exc)}"
    return state


def _result_evidence(result: QueryResult | None) -> dict[str, Any] | None:
    if result is None:
        return None
    return {
        "status": result.status,
        "status_name": result.status_name,
        "ok": result.ok,
        "sqlstate": result.sqlstate,
        "error_message": _compact_text(result.error_message, 500),
        "connection_error_message": _compact_text(result.connection_error_message, 500),
        "command_status": result.command_status,
        "error_fields": {key: _compact_text(value, 500) for key, value in result.error_fields.items()},
        "monotonic_ns": result.monotonic_ns,
    }


def _classify_connection_break(
    conn: LibpqConnection,
    *,
    result: QueryResult | None = None,
    exception: BaseException | None = None,
) -> tuple[bool, dict[str, Any]]:
    state = _connection_state(conn)
    result_info = _result_evidence(result)
    texts: list[str] = []
    if result is not None:
        texts.extend([result.error_message, result.connection_error_message])
        sqlstate = result.sqlstate or ""
    else:
        sqlstate = ""
    if exception is not None:
        texts.append(str(exception))
    texts.append(str(state.get("connection_error_message") or ""))
    lowered = "\n".join(texts).lower()

    text_match = any(marker in lowered for marker in _CONNECTION_BREAK_TEXT_MARKERS)
    sqlstate_break = sqlstate in _CONNECTION_SQLSTATES or sqlstate.startswith("08")
    fatal_result = result is not None and (result.status == -1 or result.status_name == "PGRES_FATAL_ERROR")
    exception_break = isinstance(exception, LibpqError)
    pqstatus_bad = bool(state.get("pqstatus_bad"))
    broken_flag = bool(conn.broken)

    indicators = {
        "pqstatus_connection_bad": pqstatus_bad,
        "libpq_broken_flag": broken_flag,
        "result_error_indicates_connection_break": text_match or sqlstate_break,
        "fatal_or_null_result": fatal_result,
        "libpq_exception": exception_break,
    }
    # A connection-class SQLSTATE/result error is protocol-level evidence even
    # when pq_ctypes' passive broken flag has not yet been set.  CONNECTION_BAD
    # is sufficient by itself.  A fresh libpq send/poll exception is also direct
    # protocol-IO failure evidence in this context.  The custom broken flag is
    # supporting evidence only: by itself it is not a fresh protocol-level observation.
    broken = pqstatus_bad or text_match or sqlstate_break or exception_break
    evidence = {
        "broken": broken,
        "indicators": indicators,
        "connection_state": state,
        "result": result_info,
        "exception": None
        if exception is None
        else {"type": type(exception).__name__, "message": _compact_text(exception, 500)},
    }
    return broken, evidence


def _observe_victim_break(victim: LibpqConnection, *, timeout_s: float) -> dict[str, Any]:
    started = time.monotonic()
    deadline = started + timeout_s
    polls = 0
    last: dict[str, Any] = {"broken": False}
    while True:
        polls += 1
        try:
            result = victim.poll_result()
            broken, detail = _classify_connection_break(victim, result=result)
        except Exception as exc:  # noqa: BLE001 - classify exact local libpq failure as evidence
            broken, detail = _classify_connection_break(victim, exception=exc)
        detail["polls"] = polls
        detail["elapsed_ms"] = round((time.monotonic() - started) * 1000, 3)
        detail["deadline_monotonic_s"] = deadline
        last = detail
        if broken:
            last["termination"] = "connection_break_observed"
            return last
        if time.monotonic() >= deadline:
            last["termination"] = "timeout"
            return last
        _pause_until_interval(min(0.025, deadline - time.monotonic()))


def _observe_observer_break(observer: LibpqConnection, *, timeout_s: float) -> dict[str, Any]:
    """Actively probe an idle observer until its protocol connection breaks.

    An idle passive connection cannot notice backend death without socket IO.
    Therefore this function issues tiny fresh nonblocking ``SELECT 1`` probes on
    that same pre-crash observer until libpq reports connection loss.  These
    probes are crash detection only; after this terminal sequence the observer
    object is closed and never reused.
    """
    started = time.monotonic()
    deadline = started + timeout_s
    probes = 0
    polls = 0
    last_result: QueryResult | None = None
    last: dict[str, Any] = {"broken": False}

    while True:
        try:
            state = _connection_state(observer)
            if state.get("pqstatus_bad") or observer.broken:
                broken, detail = _classify_connection_break(observer, result=last_result)
            elif not observer.pending:
                probes += 1
                observer.send_query("SELECT 1")
                broken, detail = _classify_connection_break(observer)
            else:
                polls += 1
                result = observer.poll_result()
                if result is not None:
                    last_result = result
                broken, detail = _classify_connection_break(observer, result=result)
        except Exception as exc:  # noqa: BLE001 - classify exact local libpq failure as evidence
            broken, detail = _classify_connection_break(observer, result=last_result, exception=exc)

        detail["select1_probes_sent"] = probes
        detail["result_polls"] = polls
        detail["elapsed_ms"] = round((time.monotonic() - started) * 1000, 3)
        detail["deadline_monotonic_s"] = deadline
        last = detail
        if broken:
            last["termination"] = "connection_break_observed"
            return last
        if time.monotonic() >= deadline:
            last["termination"] = "timeout"
            return last
        _pause_until_interval(min(0.05, deadline - time.monotonic()))


def _wait_for_pid_disappearance(target: PsIdentity, *, timeout_s: float) -> dict[str, Any]:
    """Wait until the original killed process disappears, using kill(0)+ps/lstart."""
    started = time.monotonic()
    deadline = started + timeout_s
    checks = 0
    last: dict[str, Any] = {}
    pid_reuse_observed = False

    while True:
        checks += 1
        kill0_error: str | None = None
        kill0_exists = False
        try:
            os.kill(target.pid, 0)
            kill0_exists = True
        except ProcessLookupError:
            kill0_exists = False
            kill0_error = "ESRCH"
        except PermissionError:
            kill0_exists = True
            kill0_error = "EPERM"
        except OSError as exc:
            kill0_exists = True
            kill0_error = f"{type(exc).__name__}: {_compact_text(exc)}"

        if kill0_exists:
            current, ps_evidence = _read_ps_identity(target.pid)
        else:
            current, ps_evidence = None, {"skipped": "pid number already reached ESRCH"}
        same_instance = _same_process_instance(target, current)
        if kill0_exists and current is not None and not same_instance:
            pid_reuse_observed = True

        original_absent = not kill0_exists or (current is not None and not same_instance)
        last = {
            "kill0_exists": kill0_exists,
            "kill0_error": kill0_error,
            "pid_number_esrch": not kill0_exists,
            "current_ps": ps_evidence,
            "same_pid_ppid_lstart_instance": same_instance,
            "pid_reuse_observed": pid_reuse_observed,
            "original_process_absent": original_absent,
            "checks": checks,
            "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
        }
        if original_absent:
            last["termination"] = "original_process_absent"
            return last
        if time.monotonic() >= deadline:
            last["termination"] = "timeout"
            return last
        _pause_until_interval(min(0.025, deadline - time.monotonic()))


def _postmaster_log_offset(path: Path) -> tuple[int | None, dict[str, Any]]:
    """Return the current end offset used to scope one kill attempt's log chain."""
    try:
        offset = path.stat().st_size
        return offset, {"path": str(path), "offset": offset, "monotonic_ns": _monotonic_ns()}
    except Exception as exc:  # noqa: BLE001 - inability to scope evidence is kill_unverified
        return None, {
            "path": str(path),
            "infrastructure_error": f"{type(exc).__name__}: {_compact_text(exc)}",
            "monotonic_ns": _monotonic_ns(),
        }


def _analyze_postmaster_log(data: bytes, *, pid: int, path: Path) -> dict[str, Any]:
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    patterns = {
        "signal9_termination": re.compile(_SIGNAL9_RE_TEMPLATE.format(pid=re.escape(str(pid)))),
        "reinitializing": _REINITIALIZING_RE,
        "automatic_recovery": _AUTOMATIC_RECOVERY_RE,
    }
    matches: dict[str, list[dict[str, Any]]] = {}
    first_index: dict[str, int] = {}
    for label, pattern in patterns.items():
        rows = [
            {"line_number": index + 1, "text": line}
            for index, line in enumerate(lines)
            if pattern.search(line)
        ]
        matches[label] = rows
        if rows:
            first_index[label] = rows[0]["line_number"] - 1

    all_present = all(bool(matches[label]) for label in patterns)
    ordered = False
    if all_present:
        ordered = first_index["signal9_termination"] < first_index["reinitializing"] < first_index["automatic_recovery"]

    if all_present:
        start = first_index["signal9_termination"]
        # Include a few lines after automatic recovery so redo evidence, when
        # present, remains in the immutable excerpt without copying the whole log.
        end = min(len(lines), first_index["automatic_recovery"] + 6)
        excerpt_lines = lines[start:end]
    else:
        excerpt_lines = [row["text"] for rows in matches.values() for row in rows]
    excerpt_text = "\n".join(excerpt_lines) + ("\n" if excerpt_lines else "")

    return {
        "path": str(path),
        "attempt_read_bytes": len(data),
        "attempt_log_sha256_at_read": _sha256_bytes(data),
        "excerpt": excerpt_lines,
        "excerpt_sha256": hashlib.sha256(excerpt_text.encode("utf-8")).hexdigest(),
        "matches": matches,
        "all_required_patterns_present": all_present,
        "required_order_observed": ordered,
        "verified": all_present and ordered,
    }


def _wait_for_postmaster_log_chain(path: Path, *, pid: int, timeout_s: float, start_offset: int) -> dict[str, Any]:
    started = time.monotonic()
    deadline = started + timeout_s
    reads = 0
    last: dict[str, Any] = {"verified": False, "path": str(path), "start_offset": start_offset}
    while True:
        reads += 1
        try:
            complete_log = path.read_bytes()
            if len(complete_log) < start_offset:
                last = {
                    "path": str(path),
                    "verified": False,
                    "start_offset": start_offset,
                    "total_log_bytes_at_read": len(complete_log),
                    "infrastructure_error": "postmaster log shrank below the pre-kill attempt offset",
                }
            else:
                data = complete_log[start_offset:]
                last = _analyze_postmaster_log(data, pid=pid, path=path)
                last["start_offset"] = start_offset
                last["total_log_bytes_at_read"] = len(complete_log)
                last["total_log_sha256_at_read"] = _sha256_bytes(complete_log)
        except Exception as exc:  # noqa: BLE001 - unreadable log is kill_unverified evidence
            last = {
                "path": str(path),
                "verified": False,
                "start_offset": start_offset,
                "infrastructure_error": f"{type(exc).__name__}: {_compact_text(exc)}",
            }
        last["reads"] = reads
        last["elapsed_ms"] = round((time.monotonic() - started) * 1000, 3)
        if last.get("verified"):
            last["termination"] = "required_chain_observed"
            return last
        if time.monotonic() >= deadline:
            last["termination"] = "timeout"
            return last
        _pause_until_interval(min(0.05, deadline - time.monotonic()))


def _close_terminal_connections(victim: LibpqConnection, observer: LibpqConnection) -> dict[str, Any]:
    evidence: dict[str, Any] = {}
    for label, conn in (("victim", victim), ("observer", observer)):
        try:
            evidence[label] = conn.safe_close()
            evidence[label]["close_exception"] = None
        except Exception as exc:  # noqa: BLE001 - close failure must be evidence, not hidden
            evidence[label] = {"closed": conn.closed, "close_exception": f"{type(exc).__name__}: {_compact_text(exc)}"}
    evidence["old_connections_never_reused"] = True
    return evidence


def _reconnect_fresh(
    scratch: W8Scratch,
    *,
    application_name: str,
    timeout_s: float,
    connect_timeout_s: int = 1,
) -> tuple[LibpqConnection | None, dict[str, Any]]:
    """Reconnect with fresh connections only under a monotonic deadline."""
    started = time.monotonic()
    started_ns = _monotonic_ns()
    deadline = started + timeout_s
    attempts: list[dict[str, Any]] = []

    while True:
        attempt_number = len(attempts) + 1
        attempt_started_ns = _monotonic_ns()
        conn: LibpqConnection | None = None
        try:
            conn = scratch.connect(application_name, connect_timeout_s=connect_timeout_s)
            result = conn.execute("SELECT 1")
            if result.ok and result.rows == [["1"]]:
                connected_ns = _monotonic_ns()
                attempts.append(
                    {
                        "attempt": attempt_number,
                        "started_monotonic_ns": attempt_started_ns,
                        "connected_monotonic_ns": connected_ns,
                        "ok": True,
                        "backend_pid": conn.backend_pid(),
                    }
                )
                evidence = {
                    "connected": True,
                    "application_name": application_name,
                    "started_monotonic_ns": started_ns,
                    "connected_monotonic_ns": connected_ns,
                    "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
                    "attempt_count": len(attempts),
                    "attempts": attempts[-20:],
                    "fresh_connection_only": True,
                    "select1_ok": True,
                    "backend_pid": conn.backend_pid(),
                }
                return conn, evidence
            failure = {
                "attempt": attempt_number,
                "started_monotonic_ns": attempt_started_ns,
                "ok": False,
                "error": f"SELECT 1 failed: status={result.status_name} sqlstate={result.sqlstate!r} error={_compact_text(result.error_message, 240)!r}",
            }
            attempts.append(failure)
            try:
                conn.close()
            except Exception:
                pass
        except Exception as exc:  # noqa: BLE001 - connection-refused/recovery-in-progress is expected during polling
            attempts.append(
                {
                    "attempt": attempt_number,
                    "started_monotonic_ns": attempt_started_ns,
                    "ok": False,
                    "error": f"{type(exc).__name__}: {_compact_text(exc, 300)}",
                }
            )

        if time.monotonic() >= deadline:
            return None, {
                "connected": False,
                "application_name": application_name,
                "started_monotonic_ns": started_ns,
                "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
                "attempt_count": len(attempts),
                "attempts": attempts[-20:],
                "fresh_connection_only": True,
                "termination": "timeout",
            }
        _pause_until_interval(min(0.075, deadline - time.monotonic()))


def _finish(
    outcome: str,
    evidence: dict[str, Any],
    *,
    recovery_connection: LibpqConnection | None,
) -> BackendKillResult:
    evidence["schema_version"] = KILL_EVIDENCE_SCHEMA_VERSION
    evidence["outcome"] = outcome
    evidence["finished_monotonic_ns"] = _monotonic_ns()
    return BackendKillResult(outcome=outcome, evidence=evidence, recovery_connection=recovery_connection)


def kill_mid_transaction_backend(
    scratch: W8Scratch,
    victim: LibpqConnection,
    observer: LibpqConnection,
    *,
    expected_query_prefix: str,
    require_transaction: bool = True,
    window_timeout_s: float = 3.0,
    pid_disappearance_timeout_s: float = 5.0,
    connection_break_timeout_s: float = 4.0,
    postmaster_log_timeout_s: float = 6.0,
    reconnect_timeout_s: float = 8.0,
    recovery_application_name: str = "w8_kill_recovery",
) -> BackendKillResult:
    """SIGKILL a victim backend inside an active transaction window.

    Expected caller state:

    * ``victim`` is an open connection with exactly one nonblocking statement
      pending (normally ``SELECT pg_sleep(...)``) inside an explicit transaction
      whose prior BEGIN/START is visible in this connection's statement surface;
    * ``observer`` is a separate open idle connection;
    * neither object is shared with another thread.

    Returns typed ``kill_verified``/``window_miss``/``kill_unverified`` outcomes.
    Expected runtime verification failures are represented in the result rather
    than exceptions.  Input-contract violations raise ``KillHarnessError``
    because they are harness bugs, not crash-window outcomes.
    """
    started_ns = _monotonic_ns()
    if victim is observer:
        raise KillHarnessError("victim and observer must be distinct connection objects")
    if victim.closed or observer.closed:
        raise KillHarnessError("victim and observer must both be open")
    if not victim.pending:
        raise KillHarnessError("victim must have a pending nonblocking statement before kill window verification")
    if observer.pending:
        raise KillHarnessError("observer must be idle before kill window verification")
    if not expected_query_prefix:
        raise ValueError("expected_query_prefix must not be empty")
    for name, value in (
        ("window_timeout_s", window_timeout_s),
        ("pid_disappearance_timeout_s", pid_disappearance_timeout_s),
        ("connection_break_timeout_s", connection_break_timeout_s),
        ("postmaster_log_timeout_s", postmaster_log_timeout_s),
        ("reconnect_timeout_s", reconnect_timeout_s),
    ):
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"{name} must be positive and finite")

    target_pid = victim.backend_pid()
    postmaster_pid = scratch.postmaster_pid()
    evidence: dict[str, Any] = {
        "schema_version": KILL_EVIDENCE_SCHEMA_VERSION,
        "started_monotonic_ns": started_ns,
        "mechanism": "postgresql_backend_sigkill_mid_transaction",
        "target": {
            "pqbackendpid": target_pid,
            "postmaster_pid": postmaster_pid,
            "victim_application_name": victim.application_name,
            "observer_application_name": observer.application_name,
            "expected_query_prefix": expected_query_prefix,
            "require_transaction": require_transaction,
            "victim_connection_state_at_entry": _connection_state(victim),
            "observer_connection_state_at_entry": _connection_state(observer),
        },
        "signal": {"number": int(signal.SIGKILL), "name": "SIGKILL", "sent": False},
        "verification_failures": [],
    }
    if target_pid <= 1:
        raise KillHarnessError(f"victim PQbackendPID is implausible: {target_pid}")
    if postmaster_pid is None or postmaster_pid <= 1:
        raise KillHarnessError(f"scratch postmaster pid is missing or implausible: {postmaster_pid}")

    transaction_surface = _explicit_transaction_evidence(victim)
    evidence["target"]["explicit_transaction_surface"] = transaction_surface
    if require_transaction and not transaction_surface.get("explicit_open_transaction"):
        evidence["failure_stage"] = "explicit_transaction_verification"
        evidence["failure_reason"] = "no open explicit BEGIN/START transaction boundary is visible on the victim connection; no signal sent"
        evidence["old_connections"] = _close_terminal_connections(victim, observer)
        return _finish(OUTCOME_WINDOW_MISS, evidence, recovery_connection=None)

    window_hit, window_evidence = _wait_for_window(
        observer,
        victim,
        target_pid=target_pid,
        expected_query_prefix=expected_query_prefix,
        require_transaction=require_transaction,
        timeout_s=window_timeout_s,
    )
    evidence["window"] = window_evidence
    if not window_hit:
        evidence["failure_stage"] = "window_verification"
        evidence["failure_reason"] = "active mid-transaction target window was not observed before the monotonic deadline"
        evidence["old_connections"] = _close_terminal_connections(victim, observer)
        return _finish(OUTCOME_WINDOW_MISS, evidence, recovery_connection=None)

    process_validation = _verify_process_target(scratch, target_pid)
    evidence["target"]["process_validation"] = process_validation
    if not process_validation.get("valid"):
        evidence["failure_stage"] = "process_identity_verification"
        evidence["failure_reason"] = "target process identity, ppid, lstart, or copied-tree provenance could not be verified; no signal sent"
        evidence["old_connections"] = _close_terminal_connections(victim, observer)
        return _finish(OUTCOME_WINDOW_MISS, evidence, recovery_connection=None)

    target_identity_info = process_validation.get("target_ps", {}).get("identity")
    if not isinstance(target_identity_info, dict):
        evidence["failure_stage"] = "process_identity_verification"
        evidence["failure_reason"] = "validated target ps identity is absent from evidence; no signal sent"
        evidence["old_connections"] = _close_terminal_connections(victim, observer)
        return _finish(OUTCOME_WINDOW_MISS, evidence, recovery_connection=None)
    target_identity = PsIdentity(
        pid=int(target_identity_info["pid"]),
        ppid=int(target_identity_info["ppid"]),
        lstart=str(target_identity_info["lstart"]),
        command=str(target_identity_info["command"]),
        raw_output=str(target_identity_info["raw_output"]),
        lstart_epoch=target_identity_info.get("lstart_epoch"),
    )

    log_offset, log_offset_evidence = _postmaster_log_offset(scratch.postmaster_log_path)
    evidence["postmaster_log_attempt_offset"] = log_offset_evidence
    if log_offset is None:
        evidence["failure_stage"] = "pre_signal_log_offset"
        evidence["failure_reason"] = "postmaster log end offset could not be captured before signaling; no signal sent"
        evidence["old_connections"] = _close_terminal_connections(victim, observer)
        return _finish(OUTCOME_KILL_UNVERIFIED, evidence, recovery_connection=None)

    # Process inspection (ps/lsof) can be slow relative to a narrow query window.
    # Revalidate both the server-visible active-transaction row and the immutable
    # pid/ppid/lstart process instance immediately before opening the signal race.
    pre_signal_result, pre_signal_row, pre_signal_query_error = _pg_stat_activity_row(observer, target_pid)
    if pre_signal_query_error is None and pre_signal_row is not None:
        pre_signal_failures = _validate_window_row(
            pre_signal_row,
            victim=victim,
            target_pid=target_pid,
            expected_query_prefix=expected_query_prefix,
            require_transaction=require_transaction,
        )
    elif pre_signal_query_error is not None:
        pre_signal_failures = [pre_signal_query_error]
    else:
        pre_signal_failures = ["pg_stat_activity row unavailable during pre-signal revalidation"]
    pre_signal_window_evidence = {
        "checked_monotonic_ns": _monotonic_ns(),
        "result_status": pre_signal_result.status_name if pre_signal_result is not None else None,
        "query_error": pre_signal_query_error,
        "failures": pre_signal_failures,
        "prekill_pg_stat_activity": dict(pre_signal_row or {}),
    }
    evidence["pre_signal_window_revalidation"] = pre_signal_window_evidence
    if pre_signal_failures:
        evidence["failure_stage"] = "pre_signal_window_revalidation"
        evidence["failure_reason"] = "target no longer occupied the verified active mid-transaction window immediately before SIGKILL; no signal sent"
        evidence["old_connections"] = _close_terminal_connections(victim, observer)
        return _finish(OUTCOME_WINDOW_MISS, evidence, recovery_connection=None)

    current_identity, current_ps_evidence = _read_ps_identity(target_pid)
    same_process_instance = _same_process_instance(target_identity, current_identity)
    evidence["pre_signal_process_revalidation"] = {
        "checked_monotonic_ns": _monotonic_ns(),
        "same_pid_ppid_lstart_instance": same_process_instance,
        "current_ps": current_ps_evidence,
    }
    if not same_process_instance:
        evidence["failure_stage"] = "pre_signal_process_revalidation"
        evidence["failure_reason"] = "target pid/ppid/lstart changed or disappeared before SIGKILL; no signal sent"
        evidence["old_connections"] = _close_terminal_connections(victim, observer)
        return _finish(OUTCOME_WINDOW_MISS, evidence, recovery_connection=None)

    try:
        os.kill(target_pid, signal.SIGKILL)
        sent_ns = _monotonic_ns()
    except ProcessLookupError as exc:
        evidence["signal"]["send_exception"] = {"type": type(exc).__name__, "message": _compact_text(exc)}
        evidence["failure_stage"] = "sigkill_send"
        evidence["failure_reason"] = "target process disappeared before SIGKILL; the controlled window was missed"
        evidence["old_connections"] = _close_terminal_connections(victim, observer)
        return _finish(OUTCOME_WINDOW_MISS, evidence, recovery_connection=None)
    except OSError as exc:
        evidence["signal"]["send_exception"] = {"type": type(exc).__name__, "message": _compact_text(exc)}
        evidence["failure_stage"] = "sigkill_send"
        evidence["failure_reason"] = "SIGKILL could not be sent or could not be verified as sent"
        evidence["old_connections"] = _close_terminal_connections(victim, observer)
        return _finish(OUTCOME_KILL_UNVERIFIED, evidence, recovery_connection=None)

    evidence["signal"].update({"sent": True, "monotonic_ns": sent_ns, "target_pid": target_pid})

    pid_evidence = _wait_for_pid_disappearance(target_identity, timeout_s=pid_disappearance_timeout_s)
    victim_break = _observe_victim_break(victim, timeout_s=connection_break_timeout_s)
    observer_break = _observe_observer_break(observer, timeout_s=connection_break_timeout_s)
    close_evidence = _close_terminal_connections(victim, observer)
    log_evidence = _wait_for_postmaster_log_chain(
        scratch.postmaster_log_path,
        pid=target_pid,
        timeout_s=postmaster_log_timeout_s,
        start_offset=log_offset,
    )
    recovery_connection, recovery_evidence = _reconnect_fresh(
        scratch,
        application_name=recovery_application_name,
        timeout_s=reconnect_timeout_s,
    )

    evidence["pid_disappearance"] = pid_evidence
    evidence["victim_break"] = victim_break
    evidence["observer_break"] = observer_break
    evidence["old_connections"] = close_evidence
    evidence["postmaster_log"] = log_evidence
    evidence["recovery"] = recovery_evidence

    failures: list[str] = []
    if not pid_evidence.get("original_process_absent"):
        failures.append("killed backend process did not disappear")
    if not pid_evidence.get("pid_number_esrch"):
        failures.append("killed backend pid did not reach ESRCH")
    if not victim_break.get("broken"):
        failures.append("victim protocol-level connection breakage was not observed")
    if not observer_break.get("broken"):
        failures.append("observer protocol-level connection breakage was not observed")
    if not log_evidence.get("verified"):
        failures.append("postmaster log crash-recovery chain was not verified")
    if recovery_connection is None:
        failures.append("fresh post-recovery connection could not be established")
    evidence["verification_failures"] = failures

    if failures:
        evidence["failure_stage"] = "post_sigkill_verification"
        evidence["failure_reason"] = "; ".join(failures)
        return _finish(OUTCOME_KILL_UNVERIFIED, evidence, recovery_connection=recovery_connection)

    evidence["verified_monotonic_ns"] = _monotonic_ns()
    return _finish(OUTCOME_KILL_VERIFIED, evidence, recovery_connection=recovery_connection)


__all__ = [
    "BackendKillResult",
    "KILL_EVIDENCE_SCHEMA_VERSION",
    "KillHarnessError",
    "OUTCOME_KILL_UNVERIFIED",
    "OUTCOME_KILL_VERIFIED",
    "OUTCOME_WINDOW_MISS",
    "kill_mid_transaction_backend",
]
