"""Scratch PostgreSQL lifecycle, schema-load, and connection helpers for W8.

This module is a thin W8-specific wrapper over the read-only W5 scratch
PostgreSQL machinery.  It is spike-only harness infrastructure: it does not
write run evidence or handoff files and does not implement crash windows,
executor, observer, reconciliation, or matrix logic.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

from v26.w5.lane_a.pg_scratch import EvidenceLog, ScratchPostgres, pg_clean_env
from v26.w8.harness.pq import CopiedLibpq, LibpqConnection, quote_ident, sql_literal

REPO_ROOT = Path(__file__).resolve().parents[3]
W8_ROOT = Path(__file__).resolve().parents[1]
SQL_PATH = W8_ROOT / "sql" / "w8.sql"
FIXTURES_DIR = W8_ROOT / "fixtures"


class W8HarnessError(RuntimeError):
    """Scratch lifecycle, schema-load, or fixture-seed failure."""


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def _resolve_repo_path(path: Path | str) -> Path:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = REPO_ROOT / candidate
    return candidate.resolve()


def _qualified_table_name(table: str) -> str:
    parts = str(table).split(".")
    if len(parts) not in (1, 2) or any(not part for part in parts):
        raise ValueError(f"table must be a table or schema.table identifier: {table!r}")
    return ".".join(quote_ident(part) for part in parts)


def _insert_statement(table: str, row: Mapping[str, Any]) -> str:
    if not isinstance(row, Mapping) or not row:
        raise ValueError("fixture row must be a non-empty mapping")
    columns: list[str] = []
    values: list[str] = []
    for column, value in row.items():
        if not isinstance(column, str) or not column:
            raise ValueError(f"fixture row contains an invalid column name: {column!r}")
        columns.append(quote_ident(column))
        values.append(sql_literal(value))
    return f"INSERT INTO {_qualified_table_name(table)} ({', '.join(columns)}) VALUES ({', '.join(values)})"


def seed_rows(conn: LibpqConnection, rows_by_table: Mapping[str, Iterable[Mapping[str, Any]]]) -> dict[str, Any]:
    """Insert fixture rows atomically in one transaction.

    This is deliberately schema-agnostic: Lane B owns the W8 schema and fixture
    meanings, while this helper only provides quoting and all-or-nothing seed
    mechanics for later lanes.  It raises on the first failed insert or commit;
    callers must treat that seed attempt as incomplete rather than retrying
    silently inside the same transaction.
    """
    if conn.closed:
        raise W8HarnessError("cannot seed fixture rows on a closed connection")
    if conn.pending:
        raise W8HarnessError("cannot seed fixture rows while a nonblocking statement is pending")
    if not rows_by_table:
        raise ValueError("rows_by_table must not be empty")

    prepared: list[tuple[str, list[Mapping[str, Any]]]] = []
    total_rows = 0
    for table, rows in rows_by_table.items():
        row_list = list(rows)
        prepared.append((table, row_list))
        total_rows += len(row_list)
    if total_rows == 0:
        raise ValueError("rows_by_table contains no fixture rows")

    begin = conn.execute("BEGIN")
    if not begin.ok:
        raise W8HarnessError(
            f"fixture seed BEGIN failed: status={begin.status_name} sqlstate={begin.sqlstate!r} "
            f"error={begin.error_message.strip()[:500]!r}"
        )

    inserted: dict[str, int] = {}
    try:
        for table, row_list in prepared:
            count = 0
            for row in row_list:
                result = conn.execute(_insert_statement(table, row))
                if not result.ok or result.command_tuples != "1":
                    raise W8HarnessError(
                        f"fixture insert into {table} failed: status={result.status_name} "
                        f"sqlstate={result.sqlstate!r} tuples={result.command_tuples!r} "
                        f"error={result.error_message.strip()[:500]!r}"
                    )
                count += 1
            inserted[table] = count

        commit = conn.execute("COMMIT")
        if not commit.ok:
            raise W8HarnessError(
                f"fixture seed COMMIT failed: status={commit.status_name} sqlstate={commit.sqlstate!r} "
                f"error={commit.error_message.strip()[:500]!r}"
            )
    except Exception:
        if not conn.closed and conn.transaction_status_name() in {"PQTRANS_INTRANS", "PQTRANS_INERROR"}:
            conn.execute("ROLLBACK")
        raise

    return {
        "row_count": total_rows,
        "tables": inserted,
        "transactional": True,
        "commit_status": commit.status_name,
        "commit_command_status": commit.command_status,
    }


class W8Scratch:
    """One copied PostgreSQL scratch cluster for the W8 spike.

    ``connect()`` returns the W5 ``LibpqConnection`` implementation, whose
    ``send_query()``/``poll_result()``/``wait_result()`` methods are the
    nonblocking dispatch surface later crash-window lanes must use.  Each call
    opens a fresh physical connection; no connection is shared across threads.
    """

    def __init__(
        self,
        *,
        prefix: str = "v26-w8-pg-",
        extra_conf: Mapping[str, str] | None = None,
        auto_load_schema: bool = False,
    ) -> None:
        self.log = EvidenceLog("w8-scratch-postgres", repo_root=REPO_ROOT)
        self.pg = ScratchPostgres(evidence=self.log, prefix=prefix, extra_conf=extra_conf)
        self.libpq: CopiedLibpq | None = None
        self.connections: list[LibpqConnection] = []
        self.auto_load_schema = auto_load_schema
        self.schema_loads: list[dict[str, Any]] = []

    def __enter__(self) -> "W8Scratch":
        try:
            self.start()
            return self
        except Exception:
            self.close()
            raise

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def start(self) -> None:
        self.pg.start()
        self.libpq = CopiedLibpq(self.pg.copied_libpq_path())
        if self.auto_load_schema:
            self.load_schema()

    def close(self) -> None:
        for conn in self.connections:
            try:
                conn.close()
            except Exception:
                pass

        self.pg.stop()
        surviving_pid = self.pg.postmaster_pid()
        if surviving_pid is not None:
            raise W8HarnessError(f"scratch PostgreSQL postmaster survived stop: pid={surviving_pid}")
        self.pg.close()

    @property
    def socket_dir(self) -> Path:
        self._require_started()
        assert self.pg.socket_dir is not None
        return self.pg.socket_dir

    @property
    def port(self) -> int:
        self._require_started()
        assert self.pg.port is not None
        return self.pg.port

    @property
    def postmaster_log_path(self) -> Path:
        self._require_started()
        assert self.pg.log_path is not None
        return self.pg.log_path

    def postmaster_pid(self) -> int | None:
        return self.pg.postmaster_pid()

    def copied_libpq_path(self) -> Path:
        return self.pg.copied_libpq_path()

    def connect(
        self,
        application_name: str,
        *,
        dbname: str = "postgres",
        user: str = "postgres",
        connect_timeout_s: int = 5,
    ) -> LibpqConnection:
        self._require_started()
        if self.libpq is None:
            raise W8HarnessError("scratch copied libpq is not initialized")
        conn = self.libpq.connect(
            socket_dir=self.socket_dir,
            port=self.port,
            dbname=dbname,
            user=user,
            application_name=application_name,
            connect_timeout_s=connect_timeout_s,
        )
        self.connections.append(conn)
        return conn

    def postgres(self, application_name: str = "w8_postgres") -> LibpqConnection:
        return self.connect(application_name, user="postgres")

    def load_schema(self, path: Path | str = SQL_PATH, *, timeout: float = 30) -> dict[str, Any]:
        """Load the W8 SQL file through the scratch cluster's copied ``psql``.

        The default is Lane B's ``v26/w8/sql/w8.sql``.  The file may be absent
        while Lane B is under construction; absence is a fail-closed
        ``W8HarnessError`` rather than a skipped load.
        """
        self._require_started()
        schema_path = _resolve_repo_path(path)
        if not schema_path.is_file():
            raise W8HarnessError(f"missing W8 schema SQL file: {_display_path(schema_path)}")
        if self.pg.install_bin_dir is None:
            raise W8HarnessError("scratch PostgreSQL installation is not copied yet")

        psql = self.pg.install_bin_dir / "psql"
        result = self.pg.evidence.run(
            [
                str(psql),
                "-h",
                str(self.socket_dir),
                "-p",
                str(self.port),
                "-U",
                "postgres",
                "-d",
                "postgres",
                "-XAtq",
                "-v",
                "ON_ERROR_STOP=1",
                "-f",
                str(schema_path),
            ],
            cwd=REPO_ROOT,
            env=pg_clean_env(),
            timeout=timeout,
        )
        facts = {
            "path": _display_path(schema_path),
            "sha256": hashlib.sha256(schema_path.read_bytes()).hexdigest(),
            "exit_code": result.exit_code,
            "stdout_sha256": result.record["stdout_sha256"],
            "stderr_sha256": result.record["stderr_sha256"],
        }
        if result.exit_code != 0:
            raise W8HarnessError(
                "W8 schema load failed: "
                f"exit={result.exit_code} stderr={result.stderr_text.strip()[:1000]!r} path={facts['path']}"
            )
        self.schema_loads.append(facts)
        return facts

    def _require_started(self) -> None:
        if not self.pg.started or self.pg.socket_dir is None or self.pg.port is None:
            raise W8HarnessError("scratch PostgreSQL is not started")


@contextmanager
def scratch_postgres(*, auto_load_schema: bool = False) -> Iterator[W8Scratch]:
    with W8Scratch(auto_load_schema=auto_load_schema) as scratch:
        yield scratch


__all__ = [
    "FIXTURES_DIR",
    "REPO_ROOT",
    "SQL_PATH",
    "W8_ROOT",
    "W8HarnessError",
    "W8Scratch",
    "scratch_postgres",
    "seed_rows",
]
