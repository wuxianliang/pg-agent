"""Production DB-API driver for the V29 Cordis settlement writers.

The driver is deliberately small: every mutation is a call to the versioned
SECURITY DEFINER writer surface.  It contains no table INSERT/UPDATE/DELETE and
imports no database driver; callers inject an already-authenticated DB-API
connection.  Read-only observation queries are projections over Cordis state.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json
from v29.runtime.worker import DriverStep, RunObservation


def _bytes(value: Any) -> bytes:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytes):
        return value
    return bytes(value)


class CordisSqlDriver:
    """DriverPort implementation whose writes are only advance/advance_v2 calls."""

    def __init__(self, connection: Any, observer: Any | None = None, *, lease_ms: int = 5000,
                 claim_owner: str = "cordis-sql-driver") -> None:
        if type(lease_ms) is not int or lease_ms < 1:
            raise ValueError("lease_ms")
        if not isinstance(claim_owner, str) or not 1 <= len(claim_owner) <= 63:
            raise ValueError("claim_owner")
        self.connection = connection
        self.observer = observer if observer is not None else connection
        self.lease_ms = lease_ms
        self.claim_owner = claim_owner

    def _finish_read(self) -> None:
        try:
            self.observer.rollback()
        except Exception:
            pass

    def _call_bytes(self, function: str, effect_id: str, envelope: Mapping[str, Any], *, commit: bool = True) -> tuple[bytes, dict[str, Any], bytes]:
        if function not in {"advance", "advance_v2"}:
            raise ValueError("unsupported writer")
        request = canonical_json_bytes(dict(envelope))
        with self.connection.cursor() as cursor:
            cursor.execute(
                f"SELECT v29_cordis.{function}(%s::uuid, %s::bytea)",
                (str(effect_id), request),
            )
            row = cursor.fetchone()
        if row is None:
            raise RuntimeError(f"{function} returned no row")
        raw = _bytes(row[0])
        response = parse_canonical_json(raw)
        if raw != canonical_json_bytes(response):
            raise RuntimeError(f"{function} returned non-canonical bytes")
        if commit:
            self.connection.commit()
        return raw, response, request

    def advance(self, effect_id: str, envelope: Mapping[str, Any], *, commit: bool = True) -> tuple[bytes, dict[str, Any], bytes]:
        """Call the frozen v1 writer exactly as-is."""
        return self._call_bytes("advance", effect_id, envelope, commit=commit)

    def advance_v2(self, effect_id: str, envelope: Mapping[str, Any], *, commit: bool = True) -> tuple[bytes, dict[str, Any], bytes]:
        """Call the additive versioned writer; v=1 delegates to frozen advance."""
        return self._call_bytes("advance_v2", effect_id, envelope, commit=commit)

    def session_refresh_run(self, run_id: str) -> Mapping[str, Any]:
        return self.refresh(run_id)

    def observe(self, run_id: str) -> RunObservation:
        with self.observer.cursor() as cursor:
            cursor.execute(
                "SELECT status, cancel_intent, "
                "       (SELECT count(*) FROM v29_cordis.effects e "
                "         WHERE e.run_id=r.run_id AND e.kind<>'barrier' "
                "          AND e.status IN ('ready','claimed')) AS active, "
                "       interaction "
                "FROM v29_cordis.runs r WHERE r.run_id=%s::uuid",
                (str(run_id),),
            )
            row = cursor.fetchone()
        self._finish_read()
        if row is None:
            return RunObservation(str(run_id), "missing", True, False)
        status = str(row[0])
        active = int(row[2] or 0)
        interaction = row[3] if isinstance(row[3], Mapping) else {}
        return RunObservation(
            run_id=str(run_id), status=status,
            terminal=status in {"terminal_success", "terminal_failure", "terminal_cancelled", "terminal_blocked"},
            blocked_unknown=status == "blocked_unknown",
            cancel_requested=bool(row[1]), active_effects=active,
            waiting_interaction_id=(interaction or {}).get("interaction_id"),
        )

    def _context(self, run_id: str, current_effect: str) -> dict[str, Any]:
        with self.observer.cursor() as cursor:
            cursor.execute("SELECT input, pending_steer FROM v29_cordis.runs WHERE run_id=%s::uuid", (str(run_id),))
            run_row = cursor.fetchone()
            cursor.execute(
                "SELECT effect_id::text, kind, status, input, outcome "
                "FROM v29_cordis.effects WHERE run_id=%s::uuid AND effect_id<>%s::uuid "
                "AND kind IN ('model_call','tool_call') ORDER BY created_at, effect_id",
                (str(run_id), str(current_effect)),
            )
            history = [
                {"effect_id": r[0], "kind": r[1], "status": r[2], "input": r[3], "outcome": r[4]}
                for r in cursor.fetchall()
            ]
        self._finish_read()
        return {
            "run_input": run_row[0] if run_row else {},
            "pending_steer": run_row[1] if run_row else None,
            "history": history,
        }

    def step(self, run_id: str, *, allow_dispatch: bool = True) -> DriverStep | None:
        if not allow_dispatch:
            return None
        with self.observer.cursor() as cursor:
            cursor.execute(
                "SELECT effect_id::text, kind, input FROM v29_cordis.effects "
                "WHERE run_id=%s::uuid AND kind IN ('model_call','tool_call') "
                "AND status='ready' ORDER BY created_at, effect_id LIMIT 1",
                (str(run_id),),
            )
            row = cursor.fetchone()
        self._finish_read()
        if row is None:
            # Crash/recovery path: a claimed effect with an already committed
            # V25 settle receipt is eligible only for projection, never for a
            # second external dispatch.  The exact claim token is authoritative
            # Cordis state (attempt/fence/owner), so it can be re-read rather
            # than reconstructed from anything external.
            with self.observer.cursor() as cursor:
                cursor.execute(
                    "SELECT eff.effect_id::text, eff.kind, eff.input, eff.attempt, eff.fence, eff.claim_owner "
                    "FROM v29_cordis.effects eff "
                    "JOIN v29_exec.external_obligations ob ON ob.effect_id=eff.effect_id "
                    "JOIN v29_exec.settle_receipts sr ON sr.execution_id=ob.external_execution_id "
                    "WHERE eff.run_id=%s::uuid AND eff.kind IN ('model_call','tool_call') "
                    "AND eff.status='claimed' ORDER BY eff.created_at, eff.effect_id LIMIT 1",
                    (str(run_id),),
                )
                recovery = cursor.fetchone()
            self._finish_read()
            if recovery is None:
                return None
            effect_id, kind, effect_input = str(recovery[0]), str(recovery[1]), recovery[2]
            token = {"attempt": int(recovery[3]), "fence": int(recovery[4]), "owner": str(recovery[5])}
            context = self._context(run_id, effect_id)
            context["projection_recovery_only"] = True
            return DriverStep(effect_id=effect_id, token=token, kind=kind,
                              input=effect_input if isinstance(effect_input, Mapping) else {},
                              context=context)
        effect_id, kind, effect_input = str(row[0]), str(row[1]), row[2]
        envelope = {
            "v": 1, "class": "claim", "claim": None,
            "body": {"lease_ms": self.lease_ms},
        }
        _raw, response, _request = self.advance_v2(effect_id, envelope)
        if not isinstance(response.get("claim"), Mapping):
            raise RuntimeError(f"claim did not return a token: {response}")
        return DriverStep(
            effect_id=effect_id, token=dict(response["claim"]), kind=kind,
            input=effect_input if isinstance(effect_input, Mapping) else {},
            context=self._context(run_id, effect_id),
        )

    def settle(self, run_id: str, effect_id: str, token: Mapping[str, Any],
               outcome: Mapping[str, Any]) -> Mapping[str, Any]:
        if outcome.get("claim") != token:
            raise RuntimeError("settlement token drift")
        version = outcome.get("v")
        if version == 2:
            _raw, response, _request = self.advance_v2(effect_id, outcome)
        elif version == 1:
            _raw, response, _request = self.advance(effect_id, outcome)
        else:
            raise RuntimeError("settlement envelope version is unsupported")
        if response.get("disposition") not in {"committed", "replay"}:
            raise RuntimeError(f"settlement did not commit: {response}")
        return response

    def refresh(self, run_id: str) -> Mapping[str, Any]:
        with self.connection.cursor() as cursor:
            cursor.execute("SELECT v29_cordis.session_refresh_run(%s::uuid)", (str(run_id),))
            value = cursor.fetchone()[0]
        self.connection.commit()
        return value if isinstance(value, Mapping) else {}


__all__ = ["CordisSqlDriver"]
