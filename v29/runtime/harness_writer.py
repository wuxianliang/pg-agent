"""Connection wrapper that owns the discard state for a Harness writer."""
from __future__ import annotations

from typing import Any


class HarnessWriter:
    def __init__(self, connection: Any) -> None:
        self._connection = connection
        self.discarded = False
        self.autocommit = getattr(connection, "autocommit", False)

    @property
    def connection(self) -> Any:
        return self._connection

    @property
    def closed(self) -> int:
        return int(getattr(self._connection, "closed", 0))

    def cursor(self) -> Any:
        return self._connection.cursor()

    def commit(self) -> None:
        try:
            self._connection.commit()
        except Exception:
            self.discarded = True
            raise

    def rollback(self) -> None:
        try:
            self._connection.rollback()
        except Exception:
            self.discarded = True
            raise

    def get_transaction_status(self) -> int:
        return int(self._connection.get_transaction_status())

    def mark_discarded(self) -> None:
        self.discarded = True

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connection, name)


__all__ = ["HarnessWriter"]
