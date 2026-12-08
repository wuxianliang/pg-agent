"""Read-only W8 re-export of the W5 copied-libpq ctypes binding.

Lane C/D modules import libpq primitives from this module so W8 has one
explicit dependency seam.  The implementation remains owned by
``v26.w5.lane_a.pq_ctypes``; nothing is copied or modified here.
"""
from __future__ import annotations

from v26.w5.lane_a import pq_ctypes as w5_pq_ctypes

API_VERSION = w5_pq_ctypes.API_VERSION
PUBLIC_API = w5_pq_ctypes.PUBLIC_API
W8_PQ_REEXPORT_VERSION = "w8-pq-reexport-v1"

CONNECTION_OK = w5_pq_ctypes.CONNECTION_OK
CONNECTION_BAD = w5_pq_ctypes.CONNECTION_BAD
CONNECTION_STATUS_NAMES = w5_pq_ctypes.CONNECTION_STATUS_NAMES

PGRES_EMPTY_QUERY = w5_pq_ctypes.PGRES_EMPTY_QUERY
PGRES_COMMAND_OK = w5_pq_ctypes.PGRES_COMMAND_OK
PGRES_TUPLES_OK = w5_pq_ctypes.PGRES_TUPLES_OK
SUCCESS_STATUSES = w5_pq_ctypes.SUCCESS_STATUSES
STATUS_NAMES = w5_pq_ctypes.STATUS_NAMES

PQTRANS_IDLE = w5_pq_ctypes.PQTRANS_IDLE
PQTRANS_ACTIVE = w5_pq_ctypes.PQTRANS_ACTIVE
PQTRANS_INTRANS = w5_pq_ctypes.PQTRANS_INTRANS
PQTRANS_INERROR = w5_pq_ctypes.PQTRANS_INERROR
PQTRANS_UNKNOWN = w5_pq_ctypes.PQTRANS_UNKNOWN
TRANSACTION_STATUS_NAMES = w5_pq_ctypes.TRANSACTION_STATUS_NAMES

PG_DIAG_SEVERITY = w5_pq_ctypes.PG_DIAG_SEVERITY
PG_DIAG_SQLSTATE = w5_pq_ctypes.PG_DIAG_SQLSTATE
PG_DIAG_MESSAGE_PRIMARY = w5_pq_ctypes.PG_DIAG_MESSAGE_PRIMARY
PG_DIAG_MESSAGE_DETAIL = w5_pq_ctypes.PG_DIAG_MESSAGE_DETAIL
PG_DIAG_MESSAGE_HINT = w5_pq_ctypes.PG_DIAG_MESSAGE_HINT
PG_DIAG_CONTEXT = w5_pq_ctypes.PG_DIAG_CONTEXT

STATEMENT_TEXT_LIMIT = w5_pq_ctypes.STATEMENT_TEXT_LIMIT

LibpqError = w5_pq_ctypes.LibpqError
QueryTimeout = w5_pq_ctypes.QueryTimeout
QueryResult = w5_pq_ctypes.QueryResult
CopiedLibpq = w5_pq_ctypes.CopiedLibpq
LibpqConnection = w5_pq_ctypes.LibpqConnection

conninfo_quote = w5_pq_ctypes.conninfo_quote
sql_literal = w5_pq_ctypes.sql_literal
quote_ident = w5_pq_ctypes.quote_ident
sql_jsonb = w5_pq_ctypes.sql_jsonb
parse_json_text = w5_pq_ctypes.parse_json_text
classify_statement = w5_pq_ctypes.classify_statement
statement_fingerprint = w5_pq_ctypes.statement_fingerprint
scrubbed_pg_env = w5_pq_ctypes.scrubbed_pg_env
query_result_fields = w5_pq_ctypes.query_result_fields
query_result_fields_with_rows = w5_pq_ctypes.query_result_fields_with_rows

__all__ = [
    "API_VERSION",
    "PUBLIC_API",
    "W8_PQ_REEXPORT_VERSION",
    "CONNECTION_OK",
    "CONNECTION_BAD",
    "CONNECTION_STATUS_NAMES",
    "PGRES_EMPTY_QUERY",
    "PGRES_COMMAND_OK",
    "PGRES_TUPLES_OK",
    "SUCCESS_STATUSES",
    "STATUS_NAMES",
    "PQTRANS_IDLE",
    "PQTRANS_ACTIVE",
    "PQTRANS_INTRANS",
    "PQTRANS_INERROR",
    "PQTRANS_UNKNOWN",
    "TRANSACTION_STATUS_NAMES",
    "PG_DIAG_SEVERITY",
    "PG_DIAG_SQLSTATE",
    "PG_DIAG_MESSAGE_PRIMARY",
    "PG_DIAG_MESSAGE_DETAIL",
    "PG_DIAG_MESSAGE_HINT",
    "PG_DIAG_CONTEXT",
    "STATEMENT_TEXT_LIMIT",
    "LibpqError",
    "QueryTimeout",
    "QueryResult",
    "CopiedLibpq",
    "LibpqConnection",
    "conninfo_quote",
    "sql_literal",
    "quote_ident",
    "sql_jsonb",
    "parse_json_text",
    "classify_statement",
    "statement_fingerprint",
    "scrubbed_pg_env",
    "query_result_fields",
    "query_result_fields_with_rows",
    "w5_pq_ctypes",
]
