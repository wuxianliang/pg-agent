"""Same-process M1 DriverPort adapter over the existing HostWorker.

Only the owner thread prepares/finishes.  A dispatch returned by ``step`` is a
same-process capability whose execution touches no DB, journal, registry, or
worker state; completion is accepted only through the settlement ledger fence.
"""
from __future__ import annotations

import copy
from functools import partial

from v24.host.db import HostContractError, HostDBError, is_error
from v24.host.worker import RoundStats, execute_dispatch

from .contracts import Observation, RecoveryPlan, StepResult
from .settlement import SettlementLedger

KERNEL_OFFLOAD = ("model_call",)


class KernelDriverAdapter:
    """Preserve the M0 AgentRuntimeBackend phase/fence/debt semantics."""

    def __init__(self, runtime, *, workspace_root=None, max_pages=1, max_refresh=16,
                 offload_kinds=KERNEL_OFFLOAD):
        self.runtime = runtime
        self.workspace_root = workspace_root
        for cap in (max_pages, max_refresh):
            if type(cap) is not int or cap < 1:
                raise ValueError("invalid_discovery_cap")
        if tuple(offload_kinds) != KERNEL_OFFLOAD:
            raise ValueError("only model_call may be offloaded")
        self.offload_kinds = tuple(offload_kinds)
        self.max_pages = max_pages
        self.max_refresh = max_refresh
        self._prepared = None
        self._settlement = SettlementLedger()
        self._record_offsets = {}
        self._closed = False

    def _step_result(self, scope_id, stats, *, dispatch=None, token=None):
        # RoundStats alone does not certify that recovery indexes are empty.
        if dispatch is not None:
            # No fallible DB bookkeeping after dispatch_started and before
            # handing the task to the driver. The dispatch itself proves debt.
            debt = True
        else:
            try:
                debt = str(scope_id) in self.journal_debt_scopes()
            except Exception as exc:
                if {c.__name__ for c in type(exc).__mro__} & {
                        "HostCrash", "JournalCorrupt", "HostContractError"}:
                    raise
                debt = None  # unknown retains debt; never retry a finished task
        return StepResult(progress=bool(stats.progress), dispatch=dispatch,
                          token=token, idle=stats.idle,
                          pending_work=None if debt is None else bool(stats.pending_work or debt),
                          recovery_has_more=None if debt is None else bool(stats.recovery_has_more))

    def step(self, scope_id, *, allow_dispatch=True):
        worker = self.runtime.worker
        if not allow_dispatch:
            # False means maintenance/recovery only. Never prepare fresh or
            # recovered external I/O here.
            worker.db.assert_all_idle()
            stats = RoundStats(reconciled=worker._reconcile(scope_id))
            live, expired = worker._orphan_state(scope_id)
            if live:
                stats.skipped += 1
                stats.idle = False
            elif expired or worker._expired_claims(scope_id):
                stats.recovered = worker._recover(scope_id)
                stats.settled += stats.recovered
                stats.idle = not bool(stats.recovered)
            worker.db.assert_all_idle()
            return self._step_result(scope_id, stats)
        if self._prepared is not None:
            raise HostContractError("dispatch_in_flight")
        prepared = worker.prepare(scope_id, offload_kinds=self.offload_kinds)
        pending = prepared.dispatch
        if pending is None:
            return self._step_result(scope_id, prepared.stats)
        if pending.kind not in self.offload_kinds:
            raise HostContractError("unexpected_offload_kind")
        self._prepared = prepared
        self._settlement.register(scope_id, pending)
        return self._step_result(scope_id, prepared.stats,
                                 dispatch=partial(execute_dispatch, pending),
                                 token=pending)

    def complete(self, scope_id, token, outcome):
        # Fence before worker.finish (and therefore before ALL journal writes).
        prepared = self._prepared
        current = prepared.dispatch if prepared is not None else None
        admission = self._settlement.admit(
            scope_id, token, outcome, current=current,
            worker_epoch=self.runtime.worker.driver_epoch)
        if admission.action in ("replay", "stale"):
            return StepResult()
        self._prepared = None
        stats = self.runtime.worker.finish(prepared, outcome)
        return self._step_result(scope_id, stats)

    def observe(self, run_id):
        discovery = self.runtime.discovery(run_id)
        self.runtime.advance(discovery, max_pages=self.max_pages,
                             max_refresh=self.max_refresh)
        projection = self.runtime.run_state(run_id)
        if not isinstance(projection.get("run"), dict):
            raise RuntimeError("not_found_or_denied")
        offset = self._record_offsets.get(str(run_id), 0)
        end = min(len(discovery.records), offset + self.max_refresh)
        observation = Observation(copy.deepcopy(projection["run"]),
                                  tuple(copy.deepcopy(discovery.records[offset:end])),
                                  pending=bool(discovery.has_more or discovery.active
                                               or end < len(discovery.records)))
        # Advance only after successful projection/copy: a failed poll must not
        # swallow finalized deltas discovered by advance on this same tick.
        self._record_offsets[str(run_id)] = end
        return observation

    def journal_debt_scopes(self):
        journal = self.runtime.journal
        effect_ids = set(journal.prepared_without_dispatch())
        effect_ids.update(journal.pending_settlements())
        effect_ids.update(journal.unfinished_dispatches())
        scopes = set()
        for effect_id in effect_ids:
            response = self.runtime.db.host_effect(effect_id)
            if is_error(response):
                raise HostDBError(response)
            effect = response.get("effect")
            if not isinstance(effect, dict) or not effect.get("scope_id"):
                raise HostDBError({"error": {"code": "debt_scope_unknown"}})
            scopes.add(str(effect["scope_id"]))
        return scopes

    def rehydrate(self, scope_id, realm, toolset):
        root = self.workspace_root
        if root is None:
            root = str(self.runtime.env.workspace_root)
        self.runtime.rehydrate(scope_id, realm, str(root), toolset)

    def recover(self, binding) -> RecoveryPlan:
        """Read-only M1 recovery plan for a binding-shaped mapping.

        This is the DriverPort recovery surface, not the legacy product-level
        ``SessionBackend.recover(session, binding)`` compatibility method.
        """
        if not isinstance(binding, dict) or not binding.get("scope_id"):
            raise ValueError("binding scope_id required")
        scope = str(binding["scope_id"])
        try:
            rows = self.runtime.db.recoverable_effects(scope, 16)
            candidates = tuple(copy.deepcopy(rows))
            unknown = False
        except Exception:
            candidates = ()
            unknown = True
        return RecoveryPlan(scope_id=scope, candidates=candidates,
                            has_more=None, unknown=unknown)

    def has_history(self, run_id):
        return bool(self.runtime.worker._history(run_id))

    def replay_page(self, run_id, cursor=None):
        # A fresh reader never consumes the driver's finalized-delta offsets.
        from v24.ui.control import Discovery
        discovery, offset = cursor if cursor is not None else (Discovery(run_id=run_id), 0)
        self.runtime.advance(discovery, max_pages=self.max_pages, max_refresh=self.max_refresh)
        end = min(len(discovery.records), offset + self.max_refresh)
        effects = tuple(copy.deepcopy(discovery.records[offset:end]))
        pending = bool(discovery.has_more or discovery.active or end < len(discovery.records))
        return effects, (discovery, end), pending

    def close(self):
        if not self._closed:
            self._closed = True
            self.runtime.close()
