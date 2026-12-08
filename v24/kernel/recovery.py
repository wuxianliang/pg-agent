"""Recovery port over the existing bounded M1 SQL surface.

M1 intentionally preserves ``recoverable_effects(scope, limit)``.  Keyset
cursor pagination is M2 additive schema work; a full bounded page therefore
reports ``has_more=None`` rather than falsely certifying exhaustion.
"""
from __future__ import annotations

import copy

from v24.host.db import HostContractError, is_error

from .commands import receipt_for
from .contracts import RecoveryEffectPage, ScopeId


class HostRecoveryAdapter:
    def __init__(self, db):
        self._db = db

    @staticmethod
    def _limit(value):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("recovery limit must be an integer")
        return max(0, min(16, value))

    def recoverable_effects(self, scope_id, limit=16) -> RecoveryEffectPage:
        bounded = self._limit(limit)
        rows = self._db.recoverable_effects(scope_id, bounded)
        if not isinstance(rows, list):
            raise HostContractError("recoverable_effects did not return rows")
        effects = tuple(copy.deepcopy(row) for row in rows)
        return RecoveryEffectPage(ScopeId(str(scope_id)), effects, bounded,
                                  None if bounded and len(effects) == bounded else False)

    def recover(self, scope_id, budget=None, fence=None, request_key=None, candidates=None):
        if fence is not None or candidates not in (None, ()):
            raise HostContractError("M1 recovery does not accept fence/candidate replay")
        if not isinstance(request_key, str) or not 1 <= len(request_key) <= 512:
            raise ValueError("request_key must be 1..512 characters")
        limit = 16 if budget is None else self._limit(budget)
        response = self._db.recover(scope_id, request_key, limit)
        receipt = receipt_for(request_key, response)
        if is_error(response) and receipt.disposition == "unknown":
            # Unknown is explicit in the receipt; it is never converted into a
            # successful or empty recovery result.
            return receipt
        return receipt
