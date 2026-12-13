"""Same-process V27 runtime worker and public session-control composition."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, replace
from typing import Any, Mapping

from v27.adapters.v24_commands import ScopeResolutionError, V24SessionCommandAdapter
from v27.adapters.v24_driver import DriverCapabilityUnavailable, V24DriverPortAdapter
from v27.adapters.v24_queries import NotFoundOrDenied, QueryRead, RegistrationStale, V24SessionQueryAdapter
from v27.providers.base import DispatchAdmission, ExecutionResult, ProviderOwner
from v27.providers.gateway import (
    CloseReceipt,
    ProviderContractRejection,
    ProviderGatewayAdmission,
    normalize_close_receipt,
    normalize_provider_gateway,
    public_error_for_internal,
)
from v27.runtime.attempt import AttemptLifecycleTracker
from v27.runtime.delivery import DeliveryCoordinator
from v27.runtime.incarnation import IncarnationRegistration, SessionIncarnationIndex, StaleIncarnation
from v27.runtime.liveness import LivenessMonitor
from v27.runtime.provider_context import GatewayContextFactory, validate_catalog_secret_denylist
from v27.runtime.recovery import RecoveryEvidenceError, RecoverySanitizer, validate_recovery_admission
from v27.runtime.start_stop_fence import StartStopFenceCoordinator, StaleFence
from v27.runtime.terminal_barrier import TerminalCommitBarrier, TerminalBarrierResult
from v27.session.api import CursorEvidence, advance_cursor
from v27.session.models import (
    CONTRACT_VERSION,
    CancelRequest,
    Cursor,
    Error,
    PollRequest,
    RespondRequest,
    ResponseEnvelope,
    StartRequest,
    SteerRequest,
    WaitRequest,
    Wake,
    canonical_digest,
    derive_session_id,
    thaw_json,
)

TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled", "blocked_unknown"})


def send_exception_result(exc: Exception, identity=None) -> ExecutionResult:
    """Convert a send-path exception into conservative uncertainty without details."""
    return ExecutionResult(
        "send_uncertain",
        value={"error_type": type(exc).__name__},
        digest=None if identity is None else canonical_digest(identity.to_mapping()),
        cleanup="unknown",
        residual_debt={"reason": "send_uncertain"},
    )


@dataclass(frozen=True)
class ReadWindow:
    snapshot: Mapping[str, Any]
    cursor: Cursor
    events: tuple
    wake: Wake | None = None




@dataclass(frozen=True)
class PreparedGatewayDispatch:
    """Owner-thread prepared handoff; only ``owner/captured`` crosses to IO."""

    binding: object
    scope_id: str
    step: object
    captured: object
    identity: object
    fence: object
    owner: ProviderOwner
    tracker: AttemptLifecycleTracker
    generation: int


class RuntimeWorker:
    """Transient coordinator around V24 DriverPort and an injected gateway."""

    def __init__(self, driver: V24DriverPortAdapter, gateway, *,
                 incarnations: SessionIncarnationIndex | None = None,
                 delivery: DeliveryCoordinator | None = None,
                 max_steps: int = 16, reconcile_limit: int = 8,
                 backoff_ms=lambda attempt: min(100 * (2 ** attempt), 5000),
                 sleep_ms=lambda ms: None,
                 liveness_clock=None, event_publisher=None, recovery_sanitizer=None,
                 runtime_profile="production", contract_profile="provider_contract_v1",
                 budget_policy=None, context_factory=None, legacy_profile=None,
                 hard_budget_enforcement=False):
        if context_factory is None:
            context_factory = GatewayContextFactory(
                runtime_profile=runtime_profile,
                contract_profile=contract_profile,
                budget_policy=budget_policy,
            )
        if not isinstance(context_factory, GatewayContextFactory):
            raise ProviderContractRejection("contract_missing")
        normalized = normalize_provider_gateway(
            gateway,
            context_factory.runtime_profile,
            legacy_profile=legacy_profile,
            hard_budget_enforcement=hard_budget_enforcement,
        )
        self.driver = driver
        self.gateway = normalized.gateway
        self.provider_contract = normalized.contract
        self.normalized_gateway = normalized
        self.context_factory = context_factory
        self.incarnations = incarnations or SessionIncarnationIndex()
        self.delivery = delivery or DeliveryCoordinator()
        self.fences = StartStopFenceCoordinator(self.incarnations.incarnation_id)
        self.barrier = TerminalCommitBarrier()
        self.max_steps = max_steps
        self.reconcile_limit = reconcile_limit
        self.backoff_ms = backoff_ms
        self.sleep_ms = sleep_ms
        self._trackers: dict[tuple[str, str, int], AttemptLifecycleTracker] = {}
        self._owners: dict[str, ProviderOwner] = {}
        self._close_receipts: dict[str, CloseReceipt] = {}
        self._reconcile_debt: dict[str, dict[str, Any]] = {}
        self._config_debt: dict[tuple[str, str, int], str] = {}
        self._notifications: list = []
        self._last_step = None
        self.publisher = None
        self.event_publisher = event_publisher
        self.recovery = recovery_sanitizer or RecoverySanitizer()
        self._liveness_clock = liveness_clock
        self._liveness_lock = threading.Lock()
        self._liveness: dict[tuple[str, str, int], LivenessMonitor] = {}
        self._owner_thread_id = None

    def attach(self, binding, endpoint: str = "core") -> IncarnationRegistration:
        return self.incarnations.register(
            endpoint, str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation),
        )

    def validate(self, registration: IncarnationRegistration) -> bool:
        return self.incarnations.validate(registration)

    def _claim_owner_thread(self) -> int:
        ident = threading.get_ident()
        if self._owner_thread_id is None:
            self._owner_thread_id = ident
        elif self._owner_thread_id != ident:
            raise ProviderContractRejection("owner_state_invalid", "runtime_thread_mismatch")
        return ident

    def _require_owner_thread(self) -> int:
        ident = threading.get_ident()
        if self._owner_thread_id is None or self._owner_thread_id != ident:
            raise ProviderContractRejection("owner_state_invalid", "runtime_thread_mismatch")
        return ident

    @staticmethod
    def _binding_key(binding) -> tuple[str, str, int]:
        return (str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation))

    @staticmethod
    def _owner_key(binding) -> str:
        return f"{binding.session_id}:{binding.current_run_id}:{binding.binding_generation}"

    @staticmethod
    def _owner_close_key(owner_key: str) -> str:
        return "owner-close:" + str(owner_key)

    def _tracker(self, binding) -> AttemptLifecycleTracker:
        return self._trackers.setdefault(self._binding_key(binding), AttemptLifecycleTracker())

    def _liveness_key(self, binding) -> tuple[str, str, int]:
        return (str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation))

    def _liveness_monitor(self, binding) -> LivenessMonitor:
        key = self._liveness_key(binding)
        with self._liveness_lock:
            monitor = self._liveness.get(key)
            if monitor is None:
                monitor = LivenessMonitor(clock_ms=self._liveness_clock)
                self._liveness[key] = monitor
            return monitor

    def _liveness_progress(self, binding, evidence) -> None:
        self._liveness_monitor(binding).emit_progress(evidence)

    def record_heartbeat(self, binding):
        return self._liveness_monitor(binding).emit_heartbeat()

    def liveness_snapshot(self, binding, *, now_ms=None):
        return self._liveness_monitor(binding).snapshot(now_ms=now_ms)

    def _validate_admission(self, catalog: Mapping[str, Any], admission, *, expected_principal: str | None = None) -> str:
        if not isinstance(admission, DispatchAdmission):
            raise ProviderContractRejection("contract_missing")
        if expected_principal is not None and admission.principal_ref != expected_principal:
            raise ProviderContractRejection("incarnation_mismatch")
        if (
            admission.runtime_profile != self.context_factory.runtime_profile
            or admission.contract_profile != self.context_factory.contract_profile
        ):
            raise ProviderContractRejection("contract_missing")
        try:
            catalog_digest = canonical_digest(catalog)
        except (TypeError, ValueError) as exc:
            raise ProviderContractRejection("contract_missing") from exc
        validate_catalog_secret_denylist(catalog)
        if catalog_digest != admission.catalog_digest:
            raise ProviderContractRejection("incarnation_mismatch")
        if admission.budget_view is None:
            if admission.budget_enforcement != "none" or admission.budget_source != "composition_none":
                raise ProviderContractRejection("budget_invalid")
        elif admission.budget_enforcement != "advisory":
            raise ProviderContractRejection("budget_invalid")
        return catalog_digest

    def validate_owner_open(self, owner: ProviderOwner) -> bool:
        if not isinstance(owner, ProviderOwner) or owner.owner_key in self._close_receipts or owner.owner_key not in self._owners:
            raise ProviderContractRejection("owner_state_invalid")
        return True

    def _owner(self, binding, fence, catalog, *, registration, admission, context) -> ProviderOwner:
        owner_key = self._owner_key(binding)
        expected = {
            "contract_digest": self.provider_contract.digest,
            "catalog_digest": admission.catalog_digest,
            "incarnation_id": registration.incarnation_id,
            "fence_digest": context.fence_digest,
        }
        if owner_key in self._close_receipts:
            raise ProviderContractRejection("owner_state_invalid")
        owner = self._owners.get(owner_key)
        if owner is not None:
            if owner.owner_key != owner_key or owner.contract_digest != expected["contract_digest"]:
                raise ProviderContractRejection("owner_state_invalid")
            if (
                owner.catalog_digest != expected["catalog_digest"]
                or owner.incarnation_id != expected["incarnation_id"]
                or owner.fence_digest != expected["fence_digest"]
            ):
                raise ProviderContractRejection("incarnation_mismatch")
            ProviderGatewayAdmission.validate_owner_start(
                owner, self.provider_contract, catalog_digest=admission.catalog_digest,
            )
            return owner

        started = self.gateway.start(owner_key, fence.to_mapping(), catalog)
        if not isinstance(started, ProviderOwner) or started.owner_key != owner_key:
            raise ProviderContractRejection("owner_state_invalid")
        updates = {}
        for field, expected_value in expected.items():
            current = getattr(started, field)
            if current is None:
                updates[field] = expected_value
            elif current != expected_value:
                code = "owner_state_invalid" if field == "contract_digest" else "incarnation_mismatch"
                raise ProviderContractRejection(code)
        if updates:
            started = replace(started, **updates)
        ProviderGatewayAdmission.validate_owner_start(
            started, self.provider_contract, catalog_digest=admission.catalog_digest,
        )
        self._owners[started.owner_key] = started
        return started

    def _owner_debt(self, owner_key: str, *, reason: str, cleanup_state: str,
                    residual_debt=None) -> None:
        key = self._owner_close_key(owner_key)
        entry = self._reconcile_debt.setdefault(key, {"queries": 0})
        if entry.get("reason") and entry["reason"] != reason:
            history = entry.setdefault("failure_history", [])
            snapshot = {
                "reason": entry["reason"],
                "cleanup_state": entry.get("cleanup_state"),
                "residual_debt": entry.get("residual_debt"),
            }
            if snapshot not in history:
                history.append(snapshot)
        entry.update({
            "owner_key": str(owner_key),
            "reason": str(reason),
            "cleanup_state": str(cleanup_state),
            "retain_debt": True,
        })
        if residual_debt:
            entry["residual_debt"] = dict(residual_debt)

    def _cleanup_owner(self, owner: ProviderOwner) -> tuple[str, dict[str, Any]]:
        try:
            receipt = self.gateway.cleanup(owner)
            state = getattr(receipt, "state", "unknown")
            if state not in {"complete", "pending", "unknown"}:
                state = "unknown"
            residual = getattr(receipt, "residual_debt", None)
            residual = dict(residual) if isinstance(residual, Mapping) else {}
        except Exception as exc:
            state = "unknown"
            residual = {"reason": "cleanup_exception", "error_type": type(exc).__name__}
        if state != "complete":
            self._owner_debt(
                owner.owner_key, reason="cleanup_incomplete", cleanup_state=state,
                residual_debt=residual,
            )
        return state, residual

    def _close_owner(self, owner: ProviderOwner, cleanup_state: str,
                     cleanup_residual=None) -> CloseReceipt:
        self._require_owner_thread()
        cached = self._close_receipts.get(owner.owner_key)
        if cached is not None:
            return cached
        try:
            raw = self.gateway.close(owner)
            receipt = normalize_close_receipt(
                raw, cleanup_state=cleanup_state, residual_debt=cleanup_residual,
            )
        except Exception as exc:
            residual = {"reason": "close_exception", "error_type": type(exc).__name__}
            if cleanup_residual:
                residual["cleanup_residual"] = dict(cleanup_residual)
            receipt = CloseReceipt("close_failed", cleanup_state, residual)
        self._close_receipts[owner.owner_key] = receipt
        if receipt.state == "close_failed":
            self._owner_debt(
                owner.owner_key, reason="close_failed", cleanup_state=receipt.cleanup_state,
                residual_debt=receipt.residual_debt,
            )
        return receipt

    def _debt_matches_owner(self, key: str, entry, *, owner_key: str, scope_ids: set[str],
                            attempt_ids: set[str], run_id: str) -> bool:
        if key == self._owner_close_key(owner_key) or key in scope_ids or key in attempt_ids:
            return True
        identity = entry.get("identity") if isinstance(entry, Mapping) else None
        if not isinstance(identity, Mapping):
            return False
        return (
            str(identity.get("run_id")) == run_id
            or str(identity.get("scope_id")) in scope_ids
            or str(identity.get("attempt_id")) in attempt_ids
        )

    def _binding_lifecycle_ids(self, key, tracker) -> tuple[set[str], set[str]]:
        scope_ids: set[str] = set()
        attempt_ids: set[str] = set()
        if tracker is not None:
            identity = tracker.snapshot().identity
            if identity is not None:
                scope_ids.add(str(identity.scope_id))
                attempt_ids.add(str(identity.attempt_id))
        return scope_ids, attempt_ids

    def _evict_owner_lifecycle(self, owner_key: str, key, tracker) -> None:
        scope_ids, attempt_ids = self._binding_lifecycle_ids(key, tracker)
        run_id = str(key[1])
        self._owners.pop(owner_key, None)
        self._trackers.pop(key, None)
        self._config_debt.pop(key, None)
        close_key = self._owner_close_key(owner_key)
        for debt_key, entry in list(self._reconcile_debt.items()):
            resolved = (
                entry.get("reason") == "reconciled"
                and not entry.get("blocked")
                and not entry.get("retain_debt")
            )
            if resolved and (self._debt_matches_owner(
                debt_key, entry, owner_key=owner_key, scope_ids=scope_ids,
                attempt_ids=attempt_ids, run_id=run_id,
            ) or debt_key == close_key):
                self._reconcile_debt.pop(debt_key, None)

    def _teardown_owner(self, owner: ProviderOwner, key, *, force_cleanup_unknown=False) -> str:
        self._require_owner_thread()
        tracker = self._trackers.get(key)
        cached = self._close_receipts.get(owner.owner_key)
        if cached is None:
            cleanup_state, cleanup_residual = self._cleanup_owner(owner)
            if force_cleanup_unknown:
                cleanup_state = "unknown"
                cleanup_residual = dict(cleanup_residual)
                cleanup_residual.setdefault("reason", "shutdown_inflight")
                self._owner_debt(
                    owner.owner_key, reason="cleanup_incomplete", cleanup_state=cleanup_state,
                    residual_debt=cleanup_residual,
                )
            close_receipt = self._close_owner(owner, cleanup_state, cleanup_residual)
        else:
            close_receipt = cached
        if close_receipt.state == "closed" and close_receipt.cleanup_state == "complete":
            self._evict_owner_lifecycle(owner.owner_key, key, tracker)
            return "complete"
        if close_receipt.state == "close_failed":
            return "close_failed"
        return close_receipt.cleanup_state

    def _owner_key_parts(self, owner: ProviderOwner) -> tuple[str, str, int] | None:
        fence = owner.fence if isinstance(owner.fence, Mapping) else {}
        try:
            return (
                str(fence["session_id"]), str(fence["run_id"]), int(fence["binding_generation"]),
            )
        except (KeyError, TypeError, ValueError):
            return None

    def _unresolved_binding_debt(self, binding, owner_key: str, tracker) -> bool:
        key = self._binding_key(binding)
        scope_id = str((binding.run or {})["scope_id"])
        scope_ids, attempt_ids = self._binding_lifecycle_ids(key, tracker)
        scope_ids.add(scope_id)
        run_id = str(binding.current_run_id)
        for debt_key, entry in self._reconcile_debt.items():
            if not self._debt_matches_owner(
                debt_key, entry, owner_key=owner_key, scope_ids=scope_ids,
                attempt_ids=attempt_ids, run_id=run_id,
            ):
                continue
            if entry.get("reason") != "reconciled" or entry.get("blocked") or entry.get("retain_debt"):
                return True
        return False

    def _settle_rejected_claim(self, scope_id: str, step, identity, tracker, *, captured: bool) -> None:
        """Close a post-claim pre-send rejection with explicit negative evidence."""
        result = ExecutionResult(
            "known_not_sent",
            value={"reason": "contract_validation"},
            digest=canonical_digest(identity.to_mapping()),
            cleanup="complete",
        )
        try:
            outcome = self.driver.outcome_from_execution(result)
            self.driver.complete(scope_id, step.token, outcome)
        except Exception as exc:
            self._reconcile_debt[identity.attempt_id] = {
                "identity": identity.to_mapping(),
                "reason": "claim_settle_pending",
                "queries": 0,
                "retain_debt": True,
                "error_type": type(exc).__name__,
            }
        if captured:
            try:
                tracker.mark_stale()
            except RuntimeError:
                pass

    @staticmethod
    def _validate_prepopulated_context(existing, expected) -> None:
        if existing.identity != expected.identity:
            raise ProviderContractRejection("context_identity_mismatch")
        if (
            existing.incarnation_id != expected.incarnation_id
            or existing.registration_seq != expected.registration_seq
            or existing.binding_generation != expected.binding_generation
        ):
            raise ProviderContractRejection("incarnation_mismatch")
        if existing.attempt_sequence != expected.attempt_sequence:
            raise ProviderContractRejection("attempt_mismatch")
        if existing != expected:
            raise ProviderContractRejection("context_identity_mismatch")

    def _notify(self) -> None:
        for callback in list(self._notifications):
            callback()

    def add_notification_listener(self, callback) -> None:
        self._notifications.append(callback)

    def prepare_dispatch(self, binding, registration: IncarnationRegistration,
                         catalog: Mapping[str, Any] | None, *,
                         admission: DispatchAdmission | None = None,
                         expected_principal: str | None = None) -> PreparedGatewayDispatch | None:
        """Prepare at most one captured dispatch on the owner thread.

        The returned object separates DB/journal ownership from external IO:
        callers may execute ``gateway.send(owner, captured)`` on an IO worker,
        but must call ``finish_dispatch`` on the original owner thread.
        """
        self._claim_owner_thread()
        self.validate(registration)
        key = (str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation))
        if catalog is None:
            self._config_debt[key] = "config_unknown"
            self._last_step = None
            return None
        self._validate_admission(catalog, admission, expected_principal=expected_principal)
        self._config_debt.pop(key, None)
        scope_id = str((binding.run or {})["scope_id"])
        tracker = self._trackers.get(key)
        if tracker is not None and tracker.active:
            raise ProviderContractRejection("attempt_mismatch")
        step = self.driver.step(scope_id)
        debt_view = self.recovery.assess_step(step)
        if debt_view.state == "unknown":
            entry = self._reconcile_debt.setdefault(str(scope_id), {"reason": "debt_unknown", "queries": 0})
            entry.update({
                "debt_state": "unknown",
                "pending_work": debt_view.pending_work,
                "recovery_has_more": debt_view.recovery_has_more,
                "retain_debt": True,
            })
        if step.dispatch is None:
            self._last_step = step
            return None
        captured = self.driver.captured_dispatch(step)
        identity = captured.identity
        if tracker is None:
            tracker = self._tracker(binding)
        generation = int((binding.run or {}).get("driving_generation") or identity.run_id and 1)
        fence = self.fences.capture(
            str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation),
            generation, identity.driver_epoch,
        )
        snapshot = None
        try:
            snapshot = tracker.capture(identity)
            self._liveness_progress(binding, {"stage": "prepared", "attempt_id": identity.attempt_id})
            fence_view = dict(fence.to_mapping())
            fence_view.pop("local_fence_seq", None)
            fence_view.pop("expected_generation", None)
            context = self.context_factory.create_context(
                admission=admission,
                binding=binding,
                registration=registration,
                identity=identity,
                attempt_sequence=snapshot.sequence,
                fence=fence_view,
            )
            if captured.context is not None:
                self._validate_prepopulated_context(captured.context, context)
            captured = replace(captured, context=context)
            owner = self._owner(
                binding, fence, catalog,
                registration=registration, admission=admission, context=context,
            )
            ProviderGatewayAdmission.validate_send(owner, captured, self.provider_contract)
        except Exception:
            self._settle_rejected_claim(
                scope_id, step, identity, tracker, captured=snapshot is not None,
            )
            raise
        tracker.mark_dispatching()
        self._liveness_progress(binding, {"stage": "dispatching", "attempt_id": identity.attempt_id})
        self.delivery.captured(str(binding.session_id), str(binding.current_run_id))
        self.fences.validate(
            fence, session_id=str(binding.session_id), run_id=str(binding.current_run_id),
            binding_generation=int(binding.binding_generation), expected_generation=generation,
        )
        self._last_step = step
        return PreparedGatewayDispatch(
            binding, scope_id, step, captured, identity, fence, owner, tracker, generation,
        )

    def record_shutdown_debt(self, owner_key: str, *, reason: str, error_type: str) -> None:
        self._claim_owner_thread()
        self._owner_debt(
            owner_key, reason=reason, cleanup_state="unknown",
            residual_debt={"error_type": error_type},
        )

    @staticmethod
    def result_from_send_exception(identity, exc: Exception) -> ExecutionResult:
        return send_exception_result(exc, identity)

    def finish_dispatch(self, prepared: PreparedGatewayDispatch, result) -> None:
        """Settle one prepared dispatch on the owner thread after gateway IO."""
        self._require_owner_thread()
        self.validate_owner_open(prepared.owner)
        binding = prepared.binding
        fence = prepared.fence
        tracker = prepared.tracker
        identity = prepared.identity
        tracker.mark_execution(result.disposition)
        self._liveness_progress(binding, {"stage": result.disposition, "attempt_id": identity.attempt_id})
        if result.disposition == "send_uncertain" or result.cleanup != "complete":
            self.delivery.uncertain(str(binding.session_id), str(binding.current_run_id))
        outcome = self.driver.outcome_from_execution(result)
        self.fences.validate(
            fence, session_id=str(binding.session_id), run_id=str(binding.current_run_id),
            binding_generation=int(binding.binding_generation), expected_generation=prepared.generation,
        )
        try:
            self.driver.complete(prepared.scope_id, prepared.step.token, outcome)
        except Exception:
            tracker.mark_settle_pending()
            self._liveness_progress(binding, {"stage": "settle_pending", "attempt_id": identity.attempt_id})
            self._reconcile_debt[identity.attempt_id] = {
                "identity": identity.to_mapping(), "reason": "settle_pending", "queries": 0,
            }
            raise
        tracker.mark_settled()
        self._liveness_progress(binding, {"stage": "settled", "attempt_id": identity.attempt_id})
        self._notify()
        if result.disposition == "send_uncertain":
            self._reconcile_uncertain(
                prepared.owner, identity, result,
                context=getattr(prepared.captured, "context", None),
            )
        if result.cleanup != "complete":
            try:
                tracker.mark_debt()
            except RuntimeError:
                pass

    def pump(self, binding, registration: IncarnationRegistration, catalog: Mapping[str, Any] | None, *,
             admission: DispatchAdmission | None = None, expected_principal: str | None = None) -> int:
        self._claim_owner_thread()
        completed = 0
        for _ in range(self.max_steps):
            prepared = self.prepare_dispatch(
                binding, registration, catalog, admission=admission, expected_principal=expected_principal,
            )
            if prepared is None:
                if not getattr(self._last_step, "progress", False):
                    break
                continue
            try:
                self.validate_owner_open(prepared.owner)
                result = self.gateway.send(prepared.owner, prepared.captured)
            except Exception as exc:
                result = send_exception_result(exc, prepared.identity)
            self.finish_dispatch(prepared, result)
            completed += 1
        return completed

    def _reconcile_uncertain(self, owner: ProviderOwner, identity, result, *, context=None) -> None:
        debt = self._reconcile_debt.setdefault(identity.attempt_id, {
            "identity": identity.to_mapping(), "reason": "send_uncertain", "queries": 0,
            "blocked": False,
        })
        for attempt in range(self.reconcile_limit):
            status = self.gateway.status(owner, identity, context=context)
            debt["queries"] = int(debt.get("queries", 0)) + 1
            if status in {"found", "known_not_sent"}:
                try:
                    self.driver.reconcile_original(identity, result)
                except (DriverCapabilityUnavailable, AttributeError):
                    debt["blocked"] = True
                    debt["reason"] = "reconcile_original_unavailable"
                    self._mark_blocked(identity)
                    return
                debt["reason"] = "reconciled"
                debt["blocked"] = False
                return
            self.sleep_ms(self.backoff_ms(attempt))
        debt["blocked"] = True
        debt["reason"] = "status_still_unknown"
        self._mark_blocked(identity)

    def _mark_blocked(self, identity) -> None:
        for tracker in self._trackers.values():
            snapshot = tracker.snapshot()
            if snapshot.identity == identity:
                try:
                    if tracker.snapshot().stage != "debt":
                        tracker.mark_debt()
                    tracker.mark_blocked_unknown()
                except RuntimeError:
                    pass

    def stop(self, binding) -> None:
        self.fences.stop(str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation))

    def successor(self, old_binding) -> None:
        self.fences.successor(
            str(old_binding.session_id), str(old_binding.current_run_id), int(old_binding.binding_generation),
        )

    def reconcile_debt(self) -> dict[str, dict[str, Any]]:
        return {key: dict(value) for key, value in self._reconcile_debt.items()}

    def config_debt(self) -> dict[tuple[str, str, int], str]:
        return dict(self._config_debt)

    def run_terminal_barrier(self, binding, recheck) -> TerminalBarrierResult:
        scope_id = str((binding.run or {})["scope_id"])
        key = self._binding_key(binding)
        owner_key = self._owner_key(binding)
        tracker = self._trackers.get(key)
        owner = self._owners.get(owner_key)

        def drain_check():
            active = bool(tracker is not None and tracker.active)
            maintenance = self.driver.step(scope_id, allow_dispatch=False)
            residual = {}
            debt_view = self.recovery.assess_step(maintenance)
            if debt_view.state == "unknown":
                residual["debt"] = "unknown"
            elif debt_view.state == "debt":
                residual["debt"] = "present"
            if self._unresolved_binding_debt(binding, owner_key, tracker):
                residual["local_debt"] = "present"
            return (not active and not residual, residual)

        def teardown():
            if owner is None:
                self._evict_owner_lifecycle(owner_key, key, tracker)
                return "complete"
            return self._teardown_owner(owner, key)

        # The barrier itself is N1-scoped; the publisher hook is injected by
        # composition and retried with the identical staged delta.
        self.barrier.publisher = self.event_publisher if self.event_publisher is not None else self.publisher
        return self.barrier.run(
            session_id=str(binding.session_id), run_id=str(binding.current_run_id),
            binding_generation=int(binding.binding_generation),
            drain_check=drain_check, recheck=recheck, teardown=teardown,
        )

    def close(self):
        """Bounded owner shutdown: one snapshot, no IO wait, no retry loop."""
        self._claim_owner_thread()
        owners = tuple(self._owners.values())
        inflight = 0
        malformed = 0
        for owner in owners:
            key = self._owner_key_parts(owner)
            if key is None:
                malformed += 1
                self._owner_debt(
                    owner.owner_key, reason="owner_state_invalid", cleanup_state="unknown",
                    residual_debt={"reason": "owner_fence_invalid"},
                )
                continue
            tracker = self._trackers.get(key)
            active = bool(tracker is not None and tracker.active)
            inflight += int(active)
            self._teardown_owner(owner, key, force_cleanup_unknown=active)
        self.driver.close()
        return {
            "owners": len(owners),
            "inflight": inflight,
            "malformed": malformed,
            "remaining_owners": len(self._owners),
        }


class SessionControlAPI:
    """N1 same-process six-verb facade consuming only V24 typed-port adapters."""

    def __init__(self, commands: V24SessionCommandAdapter, queries: V24SessionQueryAdapter,
                 worker: RuntimeWorker, *, endpoint: str = "core"):
        self.commands = commands
        self.queries = queries
        self.worker = worker
        self.endpoint = endpoint
        self._catalogs: dict[str, Mapping[str, Any]] = {}
        self._condition = threading.Condition()
        self._waiter_tokens: set[tuple[str, str, str]] = set()
        self.worker.add_notification_listener(self._notify_waiters)

    def _notify_waiters(self) -> None:
        with self._condition:
            self._condition.notify_all()

    @staticmethod
    def _error(disposition: str, code: str, retryable: bool, session_id: str,
               run_id: str | None = None, binding_generation: int | None = None,
               snapshot=None, cursor=None, delivery=None) -> ResponseEnvelope:
        return ResponseEnvelope(
            v=CONTRACT_VERSION, ok=False, disposition=disposition,
            session_id=session_id, run_id=run_id, binding_generation=binding_generation,
            snapshot=snapshot, cursor=cursor, delivery=delivery, error=Error(code, retryable),
        )

    @staticmethod
    def _public_snapshot(binding, projection: Mapping[str, Any]) -> dict[str, Any]:
        snapshot = dict(projection)
        status = str(snapshot.get("status"))
        if status == "running":
            state = "active"
        elif status == "waiting":
            state = "waiting"
        elif status == "blocked_unknown":
            state = "blocked_unknown"
        elif status in TERMINAL_STATUSES:
            state = "terminal"
        else:
            state = status
        snapshot["state"] = state
        snapshot["session_id"] = str(binding.session_id)
        snapshot["binding_generation"] = int(binding.binding_generation)
        interaction = snapshot.get("interaction")
        if isinstance(interaction, Mapping):
            snapshot["waiting_interaction"] = dict(interaction)
        return snapshot

    def _resolve(self, principal: str, session_id: str):
        return self.queries.resolve_session(principal, session_id)

    def _admission(self, principal: str, binding, catalog):
        if catalog is None:
            return None
        return self.worker.context_factory.create_admission(
            principal_ref=principal,
            binding=binding,
            catalog=catalog,
        )

    def _provider_rejection_error(self, exc: ProviderContractRejection, session_id: str) -> ResponseEnvelope:
        code = public_error_for_internal(exc.code)
        if code == "stale_generation":
            return self._error("stale", code, True, session_id)
        if code in {"invalid_args", "not_found_or_denied"}:
            return self._error("invalid", code, False, session_id)
        if code == "config_unknown":
            return self._error("invalid", code, True, session_id)
        return self._error("unknown", code, True, session_id)

    def _read_window(self, binding, after_event_seq: int) -> ReadWindow:
        run_id = str(binding.current_run_id)
        first = self.queries.poll(run_id, 0)  # events deliberately discarded
        registration = first.registration_generation
        epoch = first.epoch_no
        last_error = None
        read = None
        for _ in range(2):
            try:
                read = self.queries.wait_check(run_id, registration, epoch, after_event_seq)
                break
            except RegistrationStale as exc:
                last_error = exc
                refreshed = self.queries.poll(run_id, 0)
                registration = refreshed.registration_generation
                epoch = refreshed.epoch_no
        if read is None:
            raise last_error or RegistrationStale()
        snapshot = self._public_snapshot(binding, read.snapshot)
        seqs = tuple(event.seq for event in read.events)
        evidence = CursorEvidence(
            session_id=str(binding.session_id), run_id=run_id,
            binding_generation=int(binding.binding_generation),
            registration_generation=read.registration_generation,
            epoch_no=read.epoch_no, revision=read.revision, snapshot=snapshot,
        )
        cursor = advance_cursor(
            evidence, after_event_seq, seqs,
            incarnation_id=self.worker.incarnations.incarnation_id,
        )
        wake = None
        if read.wake is not None:
            wake = Wake(bool(read.wake["ready"]), str(read.wake["reason"]))
        return ReadWindow(snapshot, cursor, tuple(read.events), wake)

    def _read_envelope(self, binding, window: ReadWindow, *, wake: Wake | None = None) -> ResponseEnvelope:
        return ResponseEnvelope(
            v=CONTRACT_VERSION, ok=True, disposition="committed",
            session_id=str(binding.session_id), run_id=str(binding.current_run_id),
            binding_generation=int(binding.binding_generation), snapshot=window.snapshot,
            cursor=window.cursor, wake=wake if wake is not None else window.wake,
        )

    def _stale_read(self, binding, window: ReadWindow, code: str) -> ResponseEnvelope:
        return self._error(
            "stale", code, code in {"redirected", "cursor_stale"}, str(binding.session_id),
            str(binding.current_run_id), int(binding.binding_generation),
            snapshot=window.snapshot, cursor=window.cursor,
        )

    def _not_found(self, session_id: str) -> ResponseEnvelope:
        return self._error("invalid", "not_found_or_denied", False, session_id)

    def _receipt_error(self, receipt, session_id: str) -> ResponseEnvelope:
        response = receipt.response if isinstance(receipt.response, Mapping) else {}
        error = response.get("error") if isinstance(response.get("error"), Mapping) else {}
        code = str(error.get("code") or "unknown")
        detail = error.get("detail") if isinstance(error.get("detail"), Mapping) else {}
        if receipt.disposition == "conflict":
            code = "session_exists" if detail.get("reason") == "session_binding_exists" else "request_conflict"
            return self._error("conflict", code, False, session_id)
        if receipt.disposition == "stale":
            if code not in {"stale_generation", "already_terminal", "interaction_mismatch", "interaction_pending", "blocked_unknown"}:
                code = "stale_generation"
            return self._error("stale", code, True, session_id)
        if receipt.disposition == "invalid":
            return self._error("invalid", "invalid_args", False, session_id)
        if code not in {
            "invalid_args", "request_conflict", "session_exists", "not_found_or_denied",
            "stale_generation", "already_terminal", "interaction_pending", "interaction_mismatch",
            "blocked_unknown", "session_busy", "setup_incomplete", "successor_template_required",
            "redirected", "cursor_stale", "cursor_expired", "registration_stale", "config_unknown",
            "provider_unavailable", "teardown_uncertain", "unknown",
        }:
            code = "unknown"
        return self._error("unknown", code, True, session_id)

    def _maintenance(self, principal: str, binding, catalog, prior_binding=None, *, cancel: bool = False):
        if prior_binding is not None and (
            str(prior_binding.current_run_id) != str(binding.current_run_id)
            or int(prior_binding.binding_generation) != int(binding.binding_generation)
        ):
            self.worker.successor(prior_binding)
        if cancel:
            self.worker.stop(binding)
        registration = self.worker.attach(binding, self.endpoint)
        admission = self._admission(principal, binding, catalog)
        self.worker.pump(binding, registration, catalog, admission=admission, expected_principal=principal)
        current = self._resolve(principal, str(binding.session_id)) or binding
        status = str((current.run or {}).get("status"))
        if status in TERMINAL_STATUSES:
            expected = (str(current.session_id), str(current.current_run_id), int(current.binding_generation), status)

            def recheck():
                again = self._resolve(principal, str(current.session_id))
                return again is not None and (
                    str(again.session_id), str(again.current_run_id), int(again.binding_generation),
                    str((again.run or {}).get("status")),
                ) == expected

            self.worker.run_terminal_barrier(current, recheck)
        return current

    def _finish_write(self, principal: str, session_id: str, receipt, *,
                      catalog=None, prior_binding=None, cancel: bool = False) -> ResponseEnvelope:
        if receipt.disposition not in {"committed", "replay"}:
            return self._receipt_error(receipt, session_id)
        binding = self._resolve(principal, session_id)
        if binding is None:
            return self._error("unknown", "unknown", True, session_id)

        def fingerprint(item):
            if item is None:
                return None
            run = item.run or {}
            return (
                str(item.current_run_id), int(item.binding_generation),
                str(run.get("status")), int(run.get("driving_generation") or 0),
                int(run.get("revision") or item.revision or 0),
            )

        # V24 exact-replays return the original committed response byte-for-byte.
        # A committed mutation cannot be a no-op, so compare authoritative
        # binding/run evidence before any V27 maintenance.  An unchanged
        # fingerprint after a committed response is therefore replay evidence,
        # not a second idempotency authority.
        disposition = receipt.disposition
        if disposition == "committed" and fingerprint(prior_binding) == fingerprint(binding):
            disposition = "replay"
        self.worker.delivery.command_committed(session_id, str(binding.current_run_id))
        try:
            current = self._maintenance(principal, binding, catalog, prior_binding, cancel=cancel)
        except ProviderContractRejection as exc:
            return self._provider_rejection_error(exc, session_id)
        window = self._read_window(current, 0)
        delivery = self.worker.delivery.current(session_id, str(current.current_run_id)).state
        return ResponseEnvelope(
            v=CONTRACT_VERSION, ok=True, disposition=disposition,
            session_id=session_id, run_id=str(current.current_run_id),
            binding_generation=int(current.binding_generation), snapshot=window.snapshot,
            cursor=window.cursor, delivery=delivery,
        )

    def start(self, request: StartRequest) -> ResponseEnvelope:
        session_id = derive_session_id(request.client_session_key)
        prior = self._resolve(request.principal, session_id)
        try:
            receipt = self.commands.session_start(request)
        except ScopeResolutionError as exc:
            return self._error("invalid", exc.code, True, session_id)
        except (ValueError, TypeError):
            return self._error("invalid", "invalid_args", False, session_id)
        if receipt.disposition in {"committed", "replay"}:
            self._catalogs[session_id] = thaw_json(request.catalog or {})
        return self._finish_write(
            request.principal, session_id, receipt,
            catalog=self._catalogs.get(session_id), prior_binding=prior,
        )

    def cancel(self, principal: str, request: CancelRequest) -> ResponseEnvelope:
        prior = self._resolve(principal, request.session_id)
        try:
            receipt = self.commands.session_cancel(request, principal)
        except (ValueError, TypeError):
            return self._error("invalid", "invalid_args", False, request.session_id)
        return self._finish_write(
            principal, request.session_id, receipt,
            catalog=self._catalogs.get(request.session_id), prior_binding=prior, cancel=True,
        )

    def steer(self, principal: str, request: SteerRequest) -> ResponseEnvelope:
        prior = self._resolve(principal, request.session_id)
        if prior is not None and str(prior.current_run_id) == request.expected_run_id:
            status = str((prior.run or {}).get("status"))
            if status in TERMINAL_STATUSES:
                expected = (str(prior.session_id), str(prior.current_run_id), int(prior.binding_generation), status)

                def recheck():
                    again = self._resolve(principal, request.session_id)
                    return again is not None and (
                        str(again.session_id), str(again.current_run_id), int(again.binding_generation),
                        str((again.run or {}).get("status")),
                    ) == expected

                barrier = self.worker.run_terminal_barrier(prior, recheck)
                if not barrier.successor_allowed:
                    return self._error(
                        "unknown", "teardown_uncertain", True, request.session_id,
                        request.expected_run_id, int(prior.binding_generation),
                    )
        try:
            receipt = self.commands.session_steer(request, principal)
        except (ValueError, TypeError):
            return self._error("invalid", "invalid_args", False, request.session_id)
        return self._finish_write(
            principal, request.session_id, receipt,
            catalog=self._catalogs.get(request.session_id), prior_binding=prior,
        )

    def respond(self, principal: str, request: RespondRequest) -> ResponseEnvelope:
        prior = self._resolve(principal, request.session_id)
        try:
            receipt = self.commands.session_respond(request, principal)
        except (ValueError, TypeError):
            return self._error("invalid", "invalid_args", False, request.session_id)
        return self._finish_write(
            principal, request.session_id, receipt,
            catalog=self._catalogs.get(request.session_id), prior_binding=prior,
        )

    def _cursor_read(self, principal: str, session_id: str, cursor: Cursor | None):
        binding = self._resolve(principal, session_id)
        if binding is None:
            return None, self._not_found(session_id)
        if cursor is not None and (
            cursor.session_id != session_id
            or cursor.run_id != str(binding.current_run_id)
            or cursor.binding_generation != int(binding.binding_generation)
        ):
            window = self._read_window(binding, 0)
            return (binding, window), self._stale_read(binding, window, "redirected")
        if cursor is not None and cursor.incarnation_id != self.worker.incarnations.incarnation_id:
            window = self._read_window(binding, 0)
            return (binding, window), self._stale_read(binding, window, "cursor_stale")
        after = 0 if cursor is None else cursor.after_event_seq
        try:
            window = self._read_window(binding, after)
        except RegistrationStale:
            window = self._read_window(binding, 0)
            return (binding, window), self._stale_read(binding, window, "cursor_stale")
        if cursor is not None and (
            cursor.registration_generation != window.cursor.registration_generation
            or cursor.epoch_no != window.cursor.epoch_no
        ):
            reset = self._read_window(binding, 0)
            return (binding, reset), self._stale_read(binding, reset, "cursor_stale")
        again = self._resolve(principal, session_id)
        if again is None:
            return None, self._not_found(session_id)
        if str(again.current_run_id) != str(binding.current_run_id) or int(again.binding_generation) != int(binding.binding_generation):
            redirected = self._read_window(again, 0)
            return (again, redirected), self._stale_read(again, redirected, "redirected")
        return (binding, window), None

    def poll(self, principal: str, request: PollRequest) -> ResponseEnvelope:
        try:
            outcome, error = self._cursor_read(principal, request.session_id, request.cursor)
        except (NotFoundOrDenied, RegistrationStale, KeyError, ValueError):
            return self._not_found(request.session_id)
        if error is not None:
            return error
        binding, window = outcome
        return self._read_envelope(binding, window)

    def wait(self, principal: str, request: WaitRequest) -> ResponseEnvelope:
        outcome, error = self._cursor_read(principal, request.session_id, request.cursor)
        if error is not None:
            return error
        binding, window = outcome
        if window.wake is not None and window.wake.ready:
            return self._read_envelope(binding, window)
        token = (request.session_id, str(binding.current_run_id), self.worker.incarnations.incarnation_id)
        with self._condition:
            self._waiter_tokens.add(token)
            try:
                # Close the check/subscribe race with a second authoritative check.
                outcome, error = self._cursor_read(principal, request.session_id, request.cursor)
                if error is not None:
                    return error
                binding, window = outcome
                if window.wake is not None and window.wake.ready:
                    return self._read_envelope(binding, window)
                if request.timeout_ms:
                    self._condition.wait(timeout=min(request.timeout_ms / 1000.0, 5.0))
                outcome, error = self._cursor_read(principal, request.session_id, request.cursor)
                if error is not None:
                    return error
                binding, window = outcome
                if window.wake is not None and window.wake.ready:
                    return self._read_envelope(binding, window)
                timeout_window = ReadWindow(window.snapshot, window.cursor, window.events, Wake(False, "none"))
                return self._read_envelope(binding, timeout_window, wake=Wake(False, "none"))
            finally:
                self._waiter_tokens.discard(token)

    def recover_session(self, principal: str, session_id: str, *, catalog=None, drive: bool = False,
                        previous_admission: DispatchAdmission | None = None):
        """Lazy composition-root reattach; never scans sessions or fabricates active work."""
        binding = self._resolve(principal, session_id)
        if binding is None:
            return None
        plan = self.worker.driver.recover({"scope_id": str((binding.run or {})["scope_id"])})
        registration = self.worker.attach(binding, self.endpoint)
        effective_catalog = catalog if catalog is not None else self._catalogs.get(session_id)
        admission = self._admission(principal, binding, effective_catalog)
        if admission is not None:
            try:
                validate_recovery_admission(admission, previous_admission=previous_admission)
            except RecoveryEvidenceError as exc:
                raise ProviderContractRejection("budget_invalid") from exc
        sent_before = getattr(self.worker.gateway, "send_count", 0)
        if drive:
            self.worker.pump(binding, registration, effective_catalog, admission=admission, expected_principal=principal)
        return {
            "binding": binding,
            "recovery": plan,
            "recovery_sanitized": self.worker.recovery.sanitize_plan(plan).to_mapping(),
            "send_before": sent_before,
            "send_after": getattr(self.worker.gateway, "send_count", 0),
            "registration": registration,
        }

    def waiter_tokens(self):
        return set(self._waiter_tokens)


__all__ = [
    "ReadWindow",
    "RuntimeWorker",
    "SessionControlAPI",
    "TERMINAL_STATUSES",
    "send_exception_result",
]
