"""V29 G8-S S1/S2: Python caller for the model-text append entrypoint.

This module is the only Python caller of ``v29_cordis.append_model_text(bytea)``
(migration step 29).  It converts a closed request mapping into exact canonical
bytes, invokes the narrow SQL entrypoint on an idle connection, validates the
canonical response, and owns exactly one transaction per append:

* ``committed`` -- one new event, entry and R2 reference were written and the
  call commits before returning;
* ``replay`` -- the exact same immutable descriptor was already committed; the
  call commits (releasing locks) and returns the original ``global_seq`` /
  ``event_id`` without writing anything;
* ``conflict`` / ``gap`` / ``sealed`` / ``refused`` -- no fact was written and
  no allocator sequence was consumed; the call rolls back and returns the typed
  rejection so the caller decides, instead of retrying or fabricating success.

Nothing is retried and no exception is swallowed: a protocol violation, a
database error or an unknown commit result is raised after the connection is
rolled back and discarded.  Exact text bytes never pass through this module:
the caller has already persisted them (R2) and supplies only
``payload_ref {sha256, byte_length}``.
"""
from __future__ import annotations

from typing import Any, Mapping

from v29.cordis.sql_port_boundary import TRANSACTION_STATUS_IDLE, transaction_status
from v29.streams import contracts as wire
from v29.streams.contracts import AppendModelTextResult

APPEND_MODEL_TEXT_SQL = "SELECT v29_cordis.append_model_text(%s::bytea)"

REASON_INVALID_REQUEST = "invalid_request"
REASON_INVALID_RESPONSE = "invalid_response"
REASON_CONNECTION_NOT_IDLE = "connection_not_idle"
REASON_WRITER_DISCARDED = "writer_discarded"
REASON_DB_FAILURE = "db_failure"
REASON_COMMIT_UNKNOWN = "commit_unknown"
REASON_EMPTY_RESPONSE = "empty_response"


class ModelTextWriteError(Exception):
    """A model-text append could not be completed; nothing was retried."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(reason if not detail else f"{reason}: {detail}")


class ModelTextWriteNotIdle(ModelTextWriteError):
    """The writer connection was not idle when the append started."""

    def __init__(self, detail: str = "") -> None:
        super().__init__(REASON_CONNECTION_NOT_IDLE, detail)


class ModelTextWriteProtocolError(ModelTextWriteError):
    """The SQL entrypoint returned something outside the closed contract."""

    def __init__(self, detail: str = "") -> None:
        super().__init__(REASON_INVALID_RESPONSE, detail)


class ModelTextCommitUnknown(ModelTextWriteError):
    """The commit result is unknown; the connection was discarded, never retried."""

    def __init__(self, detail: str = "") -> None:
        super().__init__(REASON_COMMIT_UNKNOWN, detail)


def _as_bytes(value: Any) -> bytes:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytearray):
        return bytes(value)
    if isinstance(value, bytes):
        return value
    raise ModelTextWriteProtocolError(f"response is not bytes: {type(value).__name__}")


class ModelTextWriter:
    """Own one writer connection; every append owns exactly one transaction.

    The caller must hand in an idle connection and must not use it for anything
    else while a writer owns it.  On any error the connection is rolled back and
    discarded and the error is raised -- never retried, never downgraded.
    """

    def __init__(self, connection: Any) -> None:
        self._connection = connection
        self._discarded = False

    @property
    def discarded(self) -> bool:
        return self._discarded

    @property
    def connection(self) -> Any:
        return self._connection

    def close(self) -> None:
        if self._discarded:
            return
        self._discarded = True
        try:
            self._connection.close()
        except Exception:  # noqa: BLE001 - closing must never raise
            pass

    # -- transaction helpers ---------------------------------------------

    def _idle(self) -> bool:
        return transaction_status(self._connection) == TRANSACTION_STATUS_IDLE

    def _discard(self) -> None:
        try:
            self._connection.rollback()
        except Exception:  # noqa: BLE001 - discard instead of retrying
            pass
        if not self._discarded:
            self._discarded = True
            try:
                self._connection.close()
            except Exception:  # noqa: BLE001 - close must never raise
                pass

    def _commit(self) -> None:
        try:
            self._connection.commit()
        except Exception as exc:  # noqa: BLE001 - the commit result is unknown
            self._discard()
            raise ModelTextCommitUnknown(str(exc)) from exc

    def _rollback(self) -> None:
        try:
            self._connection.rollback()
        except Exception as exc:  # noqa: BLE001 - a broken rollback discards the connection
            self._discard()
            raise ModelTextWriteError(REASON_DB_FAILURE, f"rollback failed: {exc}") from exc

    # -- append ----------------------------------------------------------

    def append(self, request: Mapping[str, Any] | bytes | bytearray) -> AppendModelTextResult:
        """Append one model-text chunk and return the closed typed result.

        ``request`` is either the closed request mapping or its exact canonical
        bytes.  Non-canonical or malformed bytes are refused before any SQL is
        sent.
        """

        if self._discarded:
            raise ModelTextWriteError(REASON_WRITER_DISCARDED, "writer connection was discarded")
        try:
            payload = wire.canonical_request_bytes(request)
        except wire.ModelTextContractError as exc:
            raise ModelTextWriteError(REASON_INVALID_REQUEST, str(exc)) from exc
        if not self._idle():
            raise ModelTextWriteNotIdle("connection transaction status is not idle")
        try:
            with self._connection.cursor() as cursor:
                cursor.execute(APPEND_MODEL_TEXT_SQL, (payload,))
                row = cursor.fetchone()
        except Exception as exc:  # noqa: BLE001 - no retry, but keep the reason
            self._discard()
            raise ModelTextWriteError(REASON_DB_FAILURE, f"{type(exc).__name__}: {exc}") from exc
        if row is None:
            self._discard()
            raise ModelTextWriteProtocolError(REASON_EMPTY_RESPONSE)
        try:
            result = wire.parse_response(_as_bytes(row[0]))
        except wire.ModelTextContractError as exc:
            self._discard()
            raise ModelTextWriteProtocolError(str(exc)) from exc
        if result.accepted:
            self._commit()
        else:
            self._rollback()
        return result


def append_model_text(
    connection: Any,
    request: Mapping[str, Any] | bytes | bytearray,
) -> AppendModelTextResult:
    """One-shot append on a caller-owned idle connection.

    The connection stays open on success or on a typed rejection so the caller
    can reuse it; it is closed only when the writer had to discard it.
    """

    return ModelTextWriter(connection).append(request)


__all__ = [
    "APPEND_MODEL_TEXT_SQL",
    "REASON_INVALID_REQUEST",
    "REASON_INVALID_RESPONSE",
    "REASON_CONNECTION_NOT_IDLE",
    "REASON_WRITER_DISCARDED",
    "REASON_DB_FAILURE",
    "REASON_COMMIT_UNKNOWN",
    "REASON_EMPTY_RESPONSE",
    "ModelTextWriteError",
    "ModelTextWriteNotIdle",
    "ModelTextWriteProtocolError",
    "ModelTextCommitUnknown",
    "ModelTextWriter",
    "append_model_text",
]
