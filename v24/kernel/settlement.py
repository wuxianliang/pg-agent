"""Closed completion-settlement sub-contract for the M1 kernel driver.

The ledger compares the original same-process dispatch identity, the current
worker fence, and the exact outcome fingerprint before any journal write.  It
is not a receipt authority: SQL ``v24.advance`` remains the only settlement
authority, while this class prevents stale or contradictory in-process
completions from reaching that authority.
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from typing import Any, Literal

from v24.host.db import HostContractError


@dataclass(frozen=True, slots=True)
class OriginalIdentity:
    scope_id: str
    effect_id: str
    run_id: str | None
    task_id: str
    driver_epoch: str
    kind: str
    digest: str
    claim: dict[str, Any]


@dataclass(frozen=True, slots=True)
class SettlementEntry:
    identity_arguments: tuple
    consumed: bool
    outcome_arguments: tuple | None
    outcome_digest: str | None


@dataclass(frozen=True, slots=True)
class CompletionAdmission:
    action: Literal["finish", "replay", "stale"]
    identity: OriginalIdentity
    outcome_digest: str


def original_identity(scope_id, token) -> OriginalIdentity:
    return OriginalIdentity(
        scope_id=str(scope_id), effect_id=str(token.effect_id),
        run_id=None if token.run_id is None else str(token.run_id),
        task_id=str(token.task_id), driver_epoch=str(token.driver_epoch),
        kind=str(token.kind), digest=str(token.digest),
        claim=copy.deepcopy(token.token),
    )


def identity_arguments(scope_id, token) -> tuple:
    # Keep the exact M0 comparison shape.  Owner-only context/adapter objects
    # are deliberately excluded; finish always uses the original PreparedRound.
    return copy.deepcopy((str(scope_id), token.scope_id, token.effect_id,
                          token.run_id, token.driver_epoch, token.kind,
                          token.digest, token.token))


def outcome_arguments(outcome) -> tuple:
    error = outcome.error
    return (outcome.disposition, copy.deepcopy(outcome.value), outcome.wall_ms,
            None if error is None else (type(error), repr(error.args)))


def outcome_digest(outcome) -> str:
    def default(value):
        if isinstance(value, type):
            return value.__qualname__
        return repr(value)
    raw = json.dumps(outcome_arguments(outcome), sort_keys=True,
                     separators=(",", ":"), default=default).encode()
    return hashlib.sha256(raw).hexdigest()


class SettlementLedger:
    """Same-process task ledger; replay is exact identity plus exact digest."""

    def __init__(self):
        self._entries: dict[str, SettlementEntry] = {}

    def register(self, scope_id, token) -> None:
        task_id = str(token.task_id)
        if task_id in self._entries:
            raise HostContractError("duplicate_dispatch_task")
        self._entries[task_id] = SettlementEntry(
            identity_arguments(scope_id, token), False, None, None)

    def admit(self, scope_id, token, outcome, *, current, worker_epoch) -> CompletionAdmission:
        identity = original_identity(scope_id, token)
        arguments = identity_arguments(scope_id, token)
        outcome_args = outcome_arguments(outcome)
        digest = outcome_digest(outcome)
        task_id = str(token.task_id)
        prior = self._entries.get(task_id)
        if prior is not None:
            if arguments != prior.identity_arguments or (
                    prior.consumed and outcome_args != prior.outcome_arguments):
                raise HostContractError("contradictory_completion")
            if prior.consumed:
                return CompletionAdmission("replay", identity, digest)

        if (current is None or token.task_id != current.task_id
                or token.driver_epoch != current.driver_epoch
                or token.driver_epoch != worker_epoch):
            self._entries[task_id] = SettlementEntry(arguments, True, outcome_args, digest)
            return CompletionAdmission("stale", identity, digest)

        if arguments != identity_arguments(current.scope_id, current):
            raise HostContractError("contradictory_completion")

        # Consume before finish, including a fatal finish/crash hook.  Recovery
        # owns the durable journal from that point; callbacks never retry finish.
        self._entries[task_id] = SettlementEntry(arguments, True, outcome_args, digest)
        return CompletionAdmission("finish", identity, digest)
