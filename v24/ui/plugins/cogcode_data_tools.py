#!/usr/bin/env python3
"""v24 ABI v2 data-analysis family, peer to ``cogcode_tools``.

Ported from the session's ``workbench_plugin`` ``duck_data`` handler:

* ``cogcode_data_register`` loads one run-scoped DuckDB table from a narrow
  source grammar (``range(...)`` or a workspace CSV/Parquet/JSON file).
* ``cogcode_data_query`` runs exactly one read-only SELECT; it can persist the
  result as a ``wb`` view so later tool calls can chain.
* ``cogcode_data_list`` lists the run's tables and views.

The workspace is read-only. The run database lives under ``V24_SPILL_ROOT``
(or a private temp directory fallback), never in the workspace. Queries are
opened with ``enable_external_access=false``; file ingress is path-guarded.
The plugin is a single file for artifact-digest purposes.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import signal
import stat
import sys
import tempfile
from pathlib import Path

FAMILY_IDENTITY = "v24.ui.cogcode_data_tools"
FAMILY_VERSION = "1"

_PARAMS_REGISTER = {
    "type": "object",
    "additionalProperties": False,
    "required": ["source", "view"],
    "properties": {
        "run_id": {"type": "string", "maxLength": 64},
        "source": {"type": "string", "maxLength": 4096},
        "view": {"type": "string", "maxLength": 64},
        "max_rows": {"type": "integer", "minimum": 1, "maximum": 100000},
    },
}
_PARAMS_QUERY = {
    "type": "object",
    "additionalProperties": False,
    "required": ["sql"],
    "properties": {
        "run_id": {"type": "string", "maxLength": 64},
        "sql": {"type": "string", "maxLength": 8192},
        "view": {"type": "string", "maxLength": 64},
        "max_rows": {"type": "integer", "minimum": 1, "maximum": 2000},
    },
}
_PARAMS_LIST = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"run_id": {"type": "string", "maxLength": 64}},
}
_OUTPUT = {
    "type": "object",
    "additionalProperties": False,
    "required": ["text", "truncated", "spill_path"],
    "properties": {
        "text": {"type": "string"},
        "truncated": {"type": "boolean"},
        "spill_path": {"type": "string", "maxLength": 128},
    },
}
_LIMITS = {
    "timeout_ms": 20000,
    "max_args_bytes": 65536,
    "max_value_bytes": 40960,
    "max_content_bytes": 41984,
    "max_meta_bytes": 4096,
}
_ANNOTATIONS = {"read_only": True, "destructive": False,
                "idempotent": True, "open_world": False}

TOOL_SPECS = ({'key': 'cogcode_data_register',
  'description': 'Load a run-scoped DuckDB table from range() or a workspace CSV/Parquet/JSON '
                 'file. Workspace read-only.',
  'parameters': {'type': 'object',
                 'additionalProperties': False,
                 'required': ['source', 'view'],
                 'properties': {'run_id': {'type': 'string', 'maxLength': 64},
                                'source': {'type': 'string', 'maxLength': 4096},
                                'view': {'type': 'string', 'maxLength': 64},
                                'max_rows': {'type': 'integer', 'minimum': 1, 'maximum': 100000}}},
  'output_schema': {'type': 'object',
                    'additionalProperties': False,
                    'required': ['text', 'truncated', 'spill_path'],
                    'properties': {'text': {'type': 'string'},
                                   'truncated': {'type': 'boolean'},
                                   'spill_path': {'type': 'string', 'maxLength': 128}}},
  'timeout_ms': 20000,
  'limits': {'timeout_ms': 20000,
             'max_args_bytes': 65536,
             'max_value_bytes': 40960,
             'max_content_bytes': 41984,
             'max_meta_bytes': 4096},
  'concurrency': 'parallel',
  'replay_class': 'read_only',
  'annotations': {'read_only': True,
                  'destructive': False,
                  'idempotent': True,
                  'open_world': False}},
 {'key': 'cogcode_data_query',
  'description': "Run one read-only SELECT over the run's DuckDB data; optionally persist the "
                 'result as wb.<view>.',
  'parameters': {'type': 'object',
                 'additionalProperties': False,
                 'required': ['sql'],
                 'properties': {'run_id': {'type': 'string', 'maxLength': 64},
                                'sql': {'type': 'string', 'maxLength': 8192},
                                'view': {'type': 'string', 'maxLength': 64},
                                'max_rows': {'type': 'integer', 'minimum': 1, 'maximum': 2000}}},
  'output_schema': {'type': 'object',
                    'additionalProperties': False,
                    'required': ['text', 'truncated', 'spill_path'],
                    'properties': {'text': {'type': 'string'},
                                   'truncated': {'type': 'boolean'},
                                   'spill_path': {'type': 'string', 'maxLength': 128}}},
  'timeout_ms': 20000,
  'limits': {'timeout_ms': 20000,
             'max_args_bytes': 65536,
             'max_value_bytes': 40960,
             'max_content_bytes': 41984,
             'max_meta_bytes': 4096},
  'concurrency': 'parallel',
  'replay_class': 'read_only',
  'annotations': {'read_only': True,
                  'destructive': False,
                  'idempotent': True,
                  'open_world': False}},
 {'key': 'cogcode_data_list',
  'description': "List tables and views in the run's DuckDB database.",
  'parameters': {'type': 'object',
                 'additionalProperties': False,
                 'properties': {'run_id': {'type': 'string', 'maxLength': 64}}},
  'output_schema': {'type': 'object',
                    'additionalProperties': False,
                    'required': ['text', 'truncated', 'spill_path'],
                    'properties': {'text': {'type': 'string'},
                                   'truncated': {'type': 'boolean'},
                                   'spill_path': {'type': 'string', 'maxLength': 128}}},
  'timeout_ms': 10000,
  'limits': {'timeout_ms': 10000,
             'max_args_bytes': 65536,
             'max_value_bytes': 40960,
             'max_content_bytes': 41984,
             'max_meta_bytes': 4096},
  'concurrency': 'parallel',
  'replay_class': 'read_only',
  'annotations': {'read_only': True,
                  'destructive': False,
                  'idempotent': True,
                  'open_world': False}})
_MAX_TEXT_BYTES = 40000
_MAX_SOURCE_BYTES = 8 * 1024 * 1024
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
_RANGE = re.compile(r"^range\(\s*(-?\d+)\s*(?:,\s*(-?\d+)\s*)?\)$")
_FILE_SOURCE = re.compile(
    r"^(read_csv_auto|read_parquet|read_json_auto)\(\s*'([^']+)'\s*\)$")
_FILE_SUFFIXES = {
    "read_csv_auto": (".csv", ".tsv", ".txt"),
    "read_parquet": (".parquet",),
    "read_json_auto": (".json", ".jsonl", ".ndjson"),
}


class ToolError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(code)


def _workspace() -> Path:
    root = os.environ.get("V24_WORKSPACE_ROOT")
    if not isinstance(root, str) or not root:
        raise ToolError("workspace_unavailable", "workspace root is unavailable")
    path = Path(root)
    if not path.is_absolute() or not path.is_dir() or path.is_symlink():
        raise ToolError("workspace_unavailable", "workspace root is unavailable")
    return path


def _spill_root() -> Path:
    configured = os.environ.get("V24_SPILL_ROOT")
    if isinstance(configured, str) and configured:
        root = Path(configured)
        if not root.is_absolute() or not root.is_dir() or root.is_symlink():
            raise ToolError("workspace_unavailable", "spill root is unavailable")
    else:
        root = Path(tempfile.gettempdir()) / "cogcode-data"
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    data = root / "cogcode-data"
    try:
        data.mkdir(mode=0o700, exist_ok=True)
    except OSError as exc:
        raise ToolError("io_error", "data root could not be created") from exc
    if data.is_symlink() or not data.is_dir():
        raise ToolError("io_error", "data root is not a directory")
    return data


def _safe_source_file(relative: object, function: str) -> Path:
    if not isinstance(relative, str) or not relative or "\x00" in relative:
        raise ToolError("invalid_arguments", "source path is invalid")
    if relative.startswith("/") or "\\" in relative:
        raise ToolError("invalid_arguments", "source path must be relative POSIX")
    parts = relative.split("/")
    if any(part in ("", ".", "..") or ".git" in part for part in parts):
        raise ToolError("invalid_arguments", "source path is not canonical")
    root = _workspace()
    current = root
    for part in parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            raise ToolError("not_found", "source file does not exist") from None
        except OSError:
            raise ToolError("io_error", "source file could not be inspected") from None
        if stat.S_ISLNK(info.st_mode):
            raise ToolError("invalid_arguments", "symlink source is refused")
    if not stat.S_ISREG(current.lstat().st_mode):
        raise ToolError("invalid_arguments", "source is not a regular file")
    if current.suffix.lower() not in _FILE_SUFFIXES[function]:
        raise ToolError("invalid_arguments", "source file suffix does not match function")
    if current.stat().st_size > _MAX_SOURCE_BYTES:
        raise ToolError("invalid_arguments", "source file exceeds 8 MiB")
    return current


def _quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _quote_ident(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _ident(value: object, label: str) -> str:
    if not isinstance(value, str) or not _IDENT.fullmatch(value):
        raise ToolError("invalid_arguments", f"{label} must be a simple identifier")
    return value


def _run_id(args) -> str:
    value = args.get("run_id", "default")
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ToolError("invalid_arguments", "run_id must be 1..64 safe characters")
    return value


def _context_root() -> Path | None:
    value = os.environ.get("V24_CONTEXT_ROOT")
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if not path.is_absolute() or path.is_symlink():
        return None
    try:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        return None
    if not path.is_dir() or path.lstat().st_mode & 0o077:
        return None
    return path


def _jsonable_value(value):
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    if isinstance(value, dict):
        return {str(key): _jsonable_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable_value(item) for item in value]
    return str(value)


def _write_dataset_card(run_id: str, view: str, source: str, con, row_count: int,
                        truncated: bool) -> None:
    root = _context_root()
    if root is None:
        return
    path = root / "datasets.json"
    current = []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("datasets"), list):
            current = raw["datasets"]
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        current = []
    try:
        described = con.execute(
            f'DESCRIBE SELECT * FROM main."{view}"').fetchall()
        columns = [{"name": row[0], "type": row[1]} for row in described]
        sample = con.execute(
            f'SELECT * FROM main."{view}" LIMIT 5').fetchall()
        sample = [[_jsonable_value(cell) for cell in row] for row in sample]
    except Exception:
        columns, sample = [], []
    dataset_id = hashlib.sha256(
        f"{run_id}\x00{view}\x00{source}".encode()).hexdigest()
    card = {
        "dataset_id": dataset_id,
        "run_id": run_id,
        "view": view,
        "source": source,
        "columns": columns,
        "row_count": int(row_count),
        "truncated": bool(truncated),
        "sample": sample,
        "digest": hashlib.sha256(json.dumps(
            {"columns": columns, "row_count": row_count, "sample": sample},
            sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
    }
    current = [item for item in current
               if isinstance(item, dict) and item.get("dataset_id") != dataset_id]
    current.append(card)
    payload = {"datasets": current[-16:]}
    fd, temporary = tempfile.mkstemp(prefix=".datasets-", dir=str(root))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))
            stream.write("\n")
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def _db_path(run_id: str) -> Path:
    import hashlib
    import json as _json
    root = _spill_root()
    workspace = str(_workspace().resolve())
    digest = hashlib.sha256(workspace.encode() + b"\x00" + run_id.encode()).hexdigest()[:16]
    return root / f"{run_id}-{digest}.duckdb"


def _connect(path: Path, *, external: bool):
    try:
        import duckdb
    except ImportError:
        raise ToolError("duckdb_absent", "duckdb is not installed") from None
    try:
        con = duckdb.connect(
            str(path), config={"enable_external_access": external})
        con.execute("CREATE SCHEMA IF NOT EXISTS wb")
        con.execute("SET search_path='wb,main'")
        return con
    except ToolError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ToolError("duckdb_error", str(exc)[:500]) from None


def _source_sql(source: object):
    if not isinstance(source, str) or not source.strip():
        raise ToolError("invalid_arguments", "source is required")
    match = _RANGE.fullmatch(source.strip())
    if match:
        start = int(match.group(1))
        stop = int(match.group(2)) if match.group(2) is not None else start
        if match.group(2) is None:
            start, stop = 0, stop
        if abs(stop - start) > 1_000_000:
            raise ToolError("invalid_arguments", "range is larger than 1,000,000 rows")
        return f"range({start}, {stop})", False
    match = _FILE_SOURCE.fullmatch(source.strip())
    if match:
        function, relative = match.group(1), match.group(2)
        path = _safe_source_file(relative, function)
        return f"{function}({_quote_literal(str(path))})", True
    raise ToolError(
        "unsupported_source",
        "source must be range(...) or read_csv_auto/read_parquet/read_json_auto('relative/path')",
    )


def _jsonable(value):
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return str(value)


def _value(payload: dict) -> dict:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), default=str)
    truncated = bool(payload.get("truncated"))
    if len(text.encode("utf-8")) > _MAX_TEXT_BYTES:
        rows = list(payload.get("rows") or [])
        while rows and len(text.encode("utf-8")) > _MAX_TEXT_BYTES:
            rows = rows[:max(0, len(rows) // 2)]
            payload = dict(payload, rows=rows, truncated=True)
            text = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":"), default=str)
        truncated = True
    if len(text.encode("utf-8")) > _MAX_TEXT_BYTES:
        raise ToolError("output_too_large", "data result exceeds the output budget")
    return {"value": {"text": text, "truncated": truncated, "spill_path": ""}}


def _args(args, allowed, required):
    if type(args) is not dict:
        raise ToolError("invalid_arguments", "arguments must be an object")
    unknown = set(args) - set(allowed)
    if unknown:
        raise ToolError("invalid_arguments", "unknown arguments")
    missing = [key for key in required if key not in args]
    if missing:
        raise ToolError("invalid_arguments", "missing required arguments")


def register_tool(args) -> dict:
    _args(args, ("run_id", "source", "view", "max_rows"), ("source", "view"))
    run_id = _run_id(args)
    view = _ident(args["view"], "view")
    max_rows = args.get("max_rows", 100000)
    if type(max_rows) is not int or not 1 <= max_rows <= 100000:
        raise ToolError("invalid_arguments", "max_rows must be 1..100000")
    source, external = _source_sql(args["source"])
    con = _connect(_db_path(run_id), external=external)
    try:
        con.execute(f'DROP TABLE IF EXISTS main.{_quote_ident(view)}')
        con.execute(
            f'CREATE TABLE main.{_quote_ident(view)} AS '
            f'SELECT * FROM {source} LIMIT {max_rows + 1}')
        row_count = con.execute(
            f'SELECT count(*) FROM main.{_quote_ident(view)}').fetchone()[0]
        truncated = row_count > max_rows
        _write_dataset_card(run_id, view, args["source"], con, int(row_count),
                            truncated)
        return _value({"view": view, "source": args["source"],
                       "row_count": int(row_count), "truncated": truncated})
    except ToolError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ToolError("duckdb_error", str(exc)[:500]) from None
    finally:
        con.close()


def _rows(cursor, max_rows: int):
    columns = [item[0] for item in (cursor.description or [])]
    rows = cursor.fetchmany(max_rows + 1)
    truncated = len(rows) > max_rows
    return columns, [[_jsonable(cell) for cell in row]
                     for row in rows[:max_rows]], truncated


def query_tool(args) -> dict:
    _args(args, ("run_id", "sql", "view", "max_rows"), ("sql",))
    run_id = _run_id(args)
    sql = args["sql"]
    if not isinstance(sql, str) or not sql.strip():
        raise ToolError("invalid_arguments", "sql is required")
    if len(sql.encode("utf-8")) > 8192:
        raise ToolError("invalid_arguments", "sql exceeds 8192 bytes")
    max_rows = args.get("max_rows", 200)
    if type(max_rows) is not int or not 1 <= max_rows <= 2000:
        raise ToolError("invalid_arguments", "max_rows must be 1..2000")
    view = _ident(args["view"], "view") if "view" in args else None
    con = _connect(_db_path(run_id), external=False)
    try:
        import duckdb
        statements = con.extract_statements(sql)
        if len(statements) != 1:
            raise ToolError("read_only_violation", "exactly one SELECT is required")
        if statements[0].type != duckdb.StatementType.SELECT:
            raise ToolError("read_only_violation", "only SELECT is allowed")
        if view:
            con.execute(
                f'CREATE OR REPLACE VIEW wb.{_quote_ident(view)} AS '
                f'{sql.rstrip().rstrip(";")}')
            cursor = con.execute(
                f'SELECT * FROM wb.{_quote_ident(view)} LIMIT {max_rows + 1}')
            columns, rows, truncated = _rows(cursor, max_rows)
            materialized = f"wb.{view}"
        else:
            cursor = con.execute(sql)
            columns, rows, truncated = _rows(cursor, max_rows)
            materialized = None
        return _value({"columns": columns, "rows": rows,
                       "row_count": len(rows), "truncated": truncated,
                       "view": materialized})
    except ToolError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ToolError("duckdb_error", str(exc)[:500]) from None
    finally:
        con.close()


def list_tool(args) -> dict:
    _args(args, ("run_id",), ())
    run_id = _run_id(args)
    con = _connect(_db_path(run_id), external=False)
    try:
        cursor = con.execute(
            "SELECT table_schema, table_name, table_type "
            "FROM information_schema.tables "
            "WHERE table_schema IN ('main', 'wb') "
            "ORDER BY table_schema, table_name")
        columns, rows, truncated = _rows(cursor, 1000)
        return _value({"columns": columns, "rows": rows,
                       "row_count": len(rows), "truncated": truncated})
    except ToolError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ToolError("duckdb_error", str(exc)[:500]) from None
    finally:
        con.close()


_HANDLERS = {"cogcode_data_register": register_tool,
             "cogcode_data_query": query_tool,
             "cogcode_data_list": list_tool}


def _canonical_args(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _emit(payload, code=0):
    sys.stdout.buffer.write(
        json.dumps(payload, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()
    return code


def _ok(result):
    return _emit({"ok": True, "v": 2, "result": result})


def _error(code, message):
    return _emit({"ok": False, "v": 2, "error": {"code": code,
                                                 "message": message}}, 3)


def _alarm(signum, frame):
    raise ToolError("timeout", "tool execution timed out")


def _spawn_log(path, operation):
    if path is None:
        return
    if not os.path.isabs(path) or "\x00" in path:
        raise ToolError("invalid_arguments", "spawn log path is invalid")
    with open(path, "a", encoding="utf-8") as stream:
        stream.write(f"{os.getpid()} {operation}\n")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    spawn_log = None
    if argv == ["serve"]:
        pass
    elif len(argv) == 3 and argv[:2] == ["serve", "--spawn-log"]:
        spawn_log = argv[2]
    else:
        return 2
    line = sys.stdin.buffer.readline(131073)
    try:
        if len(line) > 131072 or not line.endswith(b"\n"):
            raise ToolError("invalid_arguments", "request frame is too large")
        try:
            frame = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ToolError("invalid_arguments", "request is not JSON") from None
        if (type(frame) is not dict or frame.get("v") != 2
                or frame.get("operation") not in
                ("prepare", "invoke", "release", "inspect")
                or not isinstance(frame.get("reservation"), str)
                or not frame["reservation"]
                or type(frame.get("args")) is not dict):
            raise ToolError("invalid_arguments", "request frame is invalid")
        operation = frame["operation"]
        _spawn_log(spawn_log, operation)
        reservation = frame["reservation"]
        if operation == "prepare":
            if not reservation.startswith("v24:host_prepare:"):
                raise ToolError("invalid_arguments", "prepare reservation invalid")
            return _ok({"prepared": True})
        if operation == "release":
            if not reservation.startswith("v24:host_release:"):
                raise ToolError("invalid_arguments", "release reservation invalid")
            return _ok({"released": True})
        if operation == "inspect":
            target = frame["args"].get("target")
            if target not in ("host_prepare", "host_release"):
                raise ToolError("invalid_arguments", "inspect target invalid")
            observed = "known" if reservation.startswith(
                "v24:" + target + ":") else "absent"
            return _ok({"observed": observed})
        key = frame.get("tool")
        handler = _HANDLERS.get(key)
        if handler is None:
            raise ToolError("invalid_arguments", "tool is not approved")
        spec = next(item for item in TOOL_SPECS if item["key"] == key)
        if len(_canonical_args(frame["args"])) > spec["limits"]["max_args_bytes"]:
            raise ToolError("invalid_arguments", "arguments exceed the budget")
        signal.signal(signal.SIGALRM, _alarm)
        signal.setitimer(signal.ITIMER_REAL,
                         max(0.1, spec["timeout_ms"] / 1000 - 0.5))
        try:
            result = handler(frame["args"])
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        return _ok(result)
    except ToolError as exc:
        return _error(exc.code, exc.message)
    except Exception:
        return _error("io_error", "tool execution failed")


if __name__ == "__main__":
    raise SystemExit(main())
