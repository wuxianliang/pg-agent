"""V29 G10 N3: the `native_tool` lane provider gateway.

`NativeToolGateway` implements the frozen `ProviderGateway` protocol for the G10
native tool lane.  It is the only object that turns one claimed `tool_call`
effect into a real Swift child call, and it owns no authority of its own:

* **start** resolves the run's frozen pins for the two native tool slots, then
  for each pin: ``native_binding_begin`` (one transaction) -> spawn + handshake
  **outside** any transaction (``NativeServiceExecutor.start`` with the ready CAS
  as its ``publish_ready`` callback) -> ``native_binding_publish_ready``.  A slow
  start that loses the CAS closes its own child and is never re-registered.
* **send** (tool calls only) binds the exact Cordis claim to the binding
  (``native_effect_bind``), writes the framed request outside any transaction,
  then settles through ``native_effect_settle``.  That entry re-verifies the
  binding/attempt/fence/effect, writes a one-transaction permit and delegates the
  single receipt to the frozen ``v29_cordis.advance``.  The worker receives
  ``withheld`` + ``continue`` only when the settle committed; anything else
  (``receipt_conflict``, ``stale_generation``, revoked, late, uncertain) is
  ``withheld`` + ``stop_recovery`` with no resend and no restart.
* **close** refuses new calls first (``begin_dispose``), then revokes the logical
  binding, then drains/closes/kills/reaps, then confirms the release.  Only a
  reaped child is ``confirmed``; otherwise the binding stays ``revoked/unknown``
  and stays visible to the existing debt/reconcile surface.

Non-`tool_call` effects are delegated to an injected fallback gateway (the
offline fake in the A3 qualification composition).  This module never invents a
model result, never writes a `native_*` table directly and never calls
`driver.settle`.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from v29.native import executor as nex
from v29.native import protocol as wire
from v29.native.binding import NativeQualificationPolicyV1, RuntimeBindingV1
from v29.native.contracts import TOOL_NAME_TO_SLOT, NativeServiceDescriptorV1
from v29.runtime.gateway import (
    ExecutionResult,
    GatewayDispatch,
    ProviderCapabilities,
    ProviderOwner,
)

NATIVE_TOOL_LANE = "native_tool"
READ_FILE_SLOT = TOOL_NAME_TO_SLOT["read_file"]
GET_CODE_STRUCTURE_SLOT = TOOL_NAME_TO_SLOT["get_code_structure"]
#: Deterministic start order, so a run always reserves the same two pins first.
NATIVE_SLOTS = (READ_FILE_SLOT, GET_CODE_STRUCTURE_SLOT)
SLOT_TO_TOOL = {slot: name for name, slot in TOOL_NAME_TO_SLOT.items()}

#: SQL refusals that mean "this generation can never produce a result".
FATAL_SETTLE_CODES = frozenset({
    "receipt_conflict",
    "stale_generation",
    "stale_claim",
    "already_terminal",
    "unauthorized",
    "not_found_or_denied",
    "dependency_unresolved",
    "invalid_args",
})


def _receipt_usage(usage: Any) -> dict[str, int] | None:
    """Project host usage onto the frozen `{wall_ms}` receipt shape."""
    if not isinstance(usage, Mapping):
        return None
    wall = usage.get("wall_ms")
    if type(wall) is not int or wall < 0:
        return None
    return {"wall_ms": wall}


class NativeGatewayError(RuntimeError):
    """A pin/binding precondition failed; the worker must stop with zero send."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(code if not detail else f"{code}: {detail}")


# ---------------------------------------------------------------------------
# run plan (trusted composition input)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NativeRunPlan:
    """What the trusted composition knows about one run's native activation."""

    run_id: str
    install_id: str
    activation_id: str
    pins: Mapping[str, str]
    root_binding: str = ""


class SqlRunPlanResolver:
    """Read-only resolver for the frozen pins of one run.

    It needs a connection that may *read* `v29_cordis.pins` / `fibers` /
    `episodes`; the gateway itself never gains table privileges.  The values it
    returns are not trusted for authority: every one of them is re-verified
    inside `native_binding_begin` / `native_effect_bind` in the writing
    transaction.
    """

    def __init__(self, observer: Any) -> None:
        self.observer = observer

    def __call__(self, run_id: str) -> NativeRunPlan:
        with self.observer.cursor() as cursor:
            cursor.execute(
                """
                SELECT p.key, p.pin_id::text, i.install_id::text,
                       f.current_episode_id::text, d.root_binding
                  FROM v29_cordis.pins p
                  JOIN v29_cordis.contributions c ON c.contribution_id = p.contribution_id
                  JOIN v29_cordis.fibers f ON f.fiber_id = c.fiber_id
                  JOIN v29_cordis.installs i ON i.install_id = f.install_id
                  JOIN v29_cordis.native_service_descriptors d ON d.install_id = i.install_id
                 WHERE p.consumer_run_id = %s::uuid AND p.released_at IS NULL
                   AND c.released_at IS NULL
                   AND p.key IN (%s, %s)
                 ORDER BY p.key
                """,
                (run_id, READ_FILE_SLOT, GET_CODE_STRUCTURE_SLOT),
            )
            rows = cursor.fetchall()
        self.observer.rollback()
        if not rows:
            raise NativeGatewayError("no_native_pin", str(run_id))
        installs = {row[2] for row in rows}
        activations = {row[3] for row in rows}
        roots = {row[4] for row in rows}
        if len(installs) != 1 or len(activations) != 1 or len(roots) != 1:
            raise NativeGatewayError("ambiguous_native_activation", str(run_id))
        pins = {row[0]: row[1] for row in rows}
        if set(pins) != set(NATIVE_SLOTS):
            raise NativeGatewayError("missing_native_pin", ",".join(sorted(pins)))
        return NativeRunPlan(run_id=str(run_id), install_id=installs.pop(),
                             activation_id=activations.pop(), pins=pins,
                             root_binding=roots.pop())


@dataclass
class _Generation:
    """One started (or lost) native generation for one run pin."""

    slot: str
    pin_id: str
    binding_id: str
    descriptor_digest: str
    state: str = "starting"
    generation_id: int = 0
    owner_epoch: int = 0
    cleanup_status: str = "none"
    executor: nex.NativeServiceExecutor | None = None
    lost: bool = False
    dispose_reason: str | None = None


@dataclass
class NativeGatewayStats:
    begin_count: int = 0
    ready_count: int = 0
    spawn_count: int = 0
    send_count: int = 0
    host_calls: int = 0
    settle_committed: int = 0
    settle_refused: int = 0
    settle_uncertain: int = 0
    revoke_count: int = 0
    release_confirmed: int = 0
    release_unknown: int = 0
    reconcile_reads: int = 0
    resends: int = 0
    driver_settles: int = 0


@dataclass
class NativeToolGateway:
    """`ProviderGateway` for the `native_tool` lane.

    ``connection`` must be a `v29_runtime` login connection: the only writes this
    object performs are the six narrow N1 entries.  ``plan_resolver`` supplies the
    run's frozen pins (see `SqlRunPlanResolver`).
    """

    descriptor: NativeServiceDescriptorV1
    artifact_path: str
    root_path: str
    connection: Any
    plan_resolver: Callable[[str], NativeRunPlan]
    observer: Any | None = None
    fallback: Any | None = None
    policy: NativeQualificationPolicyV1 = field(
        default_factory=lambda: NativeQualificationPolicyV1(enabled=True, max_generations=1,
                                                            allow_restart=False))
    hooks: nex.ExecutorHooks = field(default_factory=nex.ExecutorHooks)
    stats: NativeGatewayStats = field(default_factory=NativeGatewayStats)
    _owners: dict[str, ProviderOwner] = field(default_factory=dict)
    _plans: dict[str, NativeRunPlan] = field(default_factory=dict)
    _generations: dict[str, dict[str, _Generation]] = field(default_factory=dict)
    _fallback_owners: dict[str, ProviderOwner] = field(default_factory=dict)

    # -- wire --------------------------------------------------------------

    def _call(self, function: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        raw = wire.canonical_bytes(payload)
        with self.connection.cursor() as cursor:
            cursor.execute(f"SELECT v29_cordis.{function}(%s::bytea)", (raw,))
            row = cursor.fetchone()
        self.connection.commit()
        if row is None or row[0] is None:
            raise NativeGatewayError("empty_response", function)
        return wire.parse_canonical_bytes(bytes(row[0]))

    @staticmethod
    def _error_of(response: Mapping[str, Any]) -> tuple[str, str]:
        error = response.get("error")
        if not isinstance(error, Mapping):
            return "", ""
        detail = error.get("detail")
        reason = detail.get("reason") if isinstance(detail, Mapping) else ""
        return str(error.get("code", "")), str(reason or "")

    # -- ProviderGateway ---------------------------------------------------

    def capabilities(self) -> ProviderCapabilities:
        base = self.fallback.capabilities() if self.fallback is not None else ProviderCapabilities()
        return ProviderCapabilities(
            model=base.model, tool=True, process=False, wasm=False,
            interrupt=False, cleanup=True, subscribe=False, status=True, reconcile=True,
        )

    def start(self, owner_key: str, fence: Mapping[str, Any],
              catalog: Mapping[str, Any]) -> ProviderOwner:
        """Reserve both tool bindings and start one child outside any transaction."""
        run_id = str(owner_key)
        plan = self.plan_resolver(run_id)
        if plan.run_id != run_id:
            raise NativeGatewayError("plan_run_mismatch", run_id)
        owner = ProviderOwner(owner_key=run_id, fence=dict(fence), catalog=dict(catalog))
        generations: dict[str, _Generation] = {}
        try:
            for slot in NATIVE_SLOTS:
                pin_id = plan.pins.get(slot)
                if pin_id is None:
                    raise NativeGatewayError("missing_native_pin", slot)
                generations[slot] = self._begin_and_ready(plan, slot, pin_id)
        except Exception:
            for generation in generations.values():
                self._abandon(generation)
            self._owners.pop(run_id, None)
            raise
        self._plans[run_id] = plan
        self._generations[run_id] = generations
        self._owners[run_id] = owner
        return owner

    def _begin_and_ready(self, plan: NativeRunPlan, slot: str, pin_id: str) -> _Generation:
        binding_id = str(uuid.uuid4())
        begin = self._call("native_binding_begin", {
            "v": 1, "binding_id": binding_id, "activation_id": plan.activation_id,
            "run_id": plan.run_id, "pin_id": pin_id, "install_id": plan.install_id,
        })
        code, reason = self._error_of(begin)
        if code:
            raise NativeGatewayError(f"binding_begin_{code}", reason or slot)
        self.stats.begin_count += 1
        generation = _Generation(
            slot=slot, pin_id=pin_id, binding_id=str(begin["binding_id"]),
            descriptor_digest=str(begin["pinned_descriptor_digest"]),
            generation_id=int(begin["generation_id"]),
            owner_epoch=int(begin["owner_epoch"]),
            state="starting",
        )
        # The bound artifact/catalog must be the one this gateway was built for.
        # A composition with a stale or foreign descriptor fails closed here,
        # before any child is spawned; the reservation is revoked by `_abandon`
        # so a refused start never leaves a live binding behind.
        if str(begin["artifact_digest"]) != self.descriptor.artifact.digest:
            self._abandon(generation)
            raise NativeGatewayError("descriptor_artifact_mismatch", slot)
        if str(begin["implemented_catalog_digest"]) != self.descriptor.implemented_catalog_digest:
            self._abandon(generation)
            raise NativeGatewayError("descriptor_catalog_mismatch", slot)
        binding = RuntimeBindingV1(
            binding_id=generation.binding_id,
            activation_id=plan.activation_id,
            run_id=plan.run_id,
            pin_id=pin_id,
            install_id=plan.install_id,
            pinned_descriptor_digest=generation.descriptor_digest,
            artifact_digest=str(begin["artifact_digest"]),
            implemented_catalog_digest=str(begin["implemented_catalog_digest"]),
            effective_catalog_digest=str(begin["effective_catalog_digest"]),
            owner_epoch=generation.owner_epoch,
            generation_id=generation.generation_id,
            state="starting",
            cleanup_status="none",
        )
        binding.validate()
        executor = nex.NativeServiceExecutor(
            binding=binding,
            descriptor=self.descriptor,
            root_path=self.root_path,
            artifact_path=self.artifact_path,
            policy=self.policy,
            hooks=self.hooks,
        )

        def publish_ready(observed: RuntimeBindingV1) -> bool:
            response = self._call("native_binding_publish_ready", {
                "v": 1, "binding_id": observed.binding_id,
                "generation_id": observed.generation_id,
                "owner_epoch": observed.owner_epoch,
            })
            ready_code, _reason = self._error_of(response)
            if ready_code:
                return False
            return response.get("state") == "ready"

        try:
            executor.start(publish_ready=publish_ready)
        except nex.NativeStartLost:
            generation.lost = True
            generation.executor = executor
            generation.state = "lost"
            self.stats.spawn_count += executor.stats.spawn_count
            self._abandon(generation)
            raise NativeGatewayError("start_lost", slot)
        except Exception:
            generation.executor = executor
            self.stats.spawn_count += executor.stats.spawn_count
            self._abandon(generation)
            raise
        # The CAS confirmed `ready`, so the local mirror follows it: `correlation()`
        # only issues a dispatch identity for a binding in the ready state.
        executor.binding = binding.transition("ready")
        generation.executor = executor
        generation.state = "ready"
        self.stats.spawn_count += executor.stats.spawn_count
        self.stats.ready_count += 1
        return generation

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch) -> ExecutionResult:
        if dispatch.kind != "tool_call":
            if self.fallback is None:
                return ExecutionResult("responded_error",
                                       error={"code": "provider_unavailable"},
                                       cleanup="complete")
            owner_fallback = self._fallback_owner(owner)
            return self.fallback.send(owner_fallback, dispatch)
        self.stats.send_count += 1
        run_id = str(dispatch.run_id)
        slot = str(dispatch.input.get("key", ""))
        if slot not in SLOT_TO_TOOL:
            return self._refuse("unknown_tool_slot", {"slot": slot})
        generation = self._generations.get(run_id, {}).get(slot)
        if generation is None or generation.executor is None:
            return self._refuse("binding_missing", {"slot": slot})
        if generation.state != "ready" or generation.lost:
            return self._refuse("binding_not_ready", {"state": generation.state})
        if str(dispatch.input.get("pin_id", "")) != generation.pin_id:
            return self._refuse("pin_mismatch", {"slot": slot})

        token = dispatch.context if isinstance(dispatch.context, Mapping) else {}
        attempt = token.get("attempt")
        fence = token.get("fence")
        claim_owner = token.get("owner")
        if not (type(attempt) is int and type(fence) is int and isinstance(claim_owner, str)):
            return self._refuse("claim_token_missing", {"slot": slot})

        bind = self._call("native_effect_bind", {
            "v": 1, "effect_id": dispatch.effect_id, "binding_id": generation.binding_id,
            "attempt": attempt, "fence": fence, "owner": claim_owner,
        })
        code, reason = self._error_of(bind)
        if code:
            self.stats.settle_refused += 1
            return self._withheld_uncertain("effect_bind_refused",
                                            {"code": code, "reason": reason})

        correlation = generation.executor.binding.correlation(
            effect_id=dispatch.effect_id, attempt=attempt, fence=fence)
        tool = SLOT_TO_TOOL[slot]
        arguments = dispatch.input.get("args")
        if not isinstance(arguments, Mapping):
            return self._withheld_uncertain("bad_arguments", {"slot": slot})
        self.stats.host_calls += 1
        try:
            response = generation.executor.request(tool=tool, arguments=dict(arguments),
                                                   correlation=correlation)
        except Exception as exc:  # noqa: BLE001 - the boundary stays conservative
            return self._settle_uncertain(generation, dispatch, attempt, fence,
                                          claim_owner, type(exc).__name__,
                                          getattr(exc, "code", None))

        if response.get("status") == "ok":
            output = dict(response.get("result") or {})
            # The frozen `tool_receipt_valid` allows exactly `{wall_ms}` in a tool
            # receipt's usage; the host also reports its own `calls` counter, so it
            # is projected here instead of being smuggled into the receipt.
            usage = _receipt_usage(response.get("usage"))
            settlement_class = "success"
            disposition = "responded_ok"
            value: dict[str, Any] = {"status": "ok", "output": output, "usage": usage}
        else:
            host_code = str((response.get("error") or {}).get("code", "host_error"))
            output = {"code": host_code}
            usage = None
            settlement_class = "failure"
            disposition = "responded_error"
            value = {"status": "error", "output": output, "usage": None}
        settled = self._settle(generation, dispatch.effect_id, settlement_class,
                               attempt, fence, claim_owner, output, usage)
        if settled is None:
            self.stats.settle_refused += 1
            return self._withheld_uncertain("settle_refused",
                                            {"code": "settle_not_committed"})
        self.stats.settle_committed += 1
        return ExecutionResult(disposition, value=value, cleanup="complete",
                               settlement="withheld", driver_decision="continue",
                               replayed=settled.get("disposition") == "replay")

    # -- settle helpers ----------------------------------------------------

    def _settle(self, generation: _Generation, effect_id: str, settlement_class: str,
                attempt: int, fence: int, claim_owner: str,
                output: Mapping[str, Any] | None,
                usage: Mapping[str, Any] | None) -> dict[str, Any] | None:
        """One settle attempt. Returns the committed response or ``None``.

        The frozen `tool_receipt_valid` demands `{kind, result{status, output,
        usage}}` for both success and failure, so both classes carry an object
        output; `unknown` carries no outcome at all.  The settle entry recomputes
        the outcome digest, so a divergent request can never write two receipts.
        """
        payload: dict[str, Any] = {
            "v": 1, "effect_id": effect_id, "binding_id": generation.binding_id,
            "class": settlement_class, "attempt": attempt, "fence": fence,
            "owner": claim_owner, "outcome": None,
        }
        if settlement_class in ("success", "failure"):
            payload["outcome"] = {
                "status": "ok" if settlement_class == "success" else "error",
                "output": dict(output or {}),
                "usage": dict(usage) if isinstance(usage, Mapping) else None,
            }
        try:
            response = self._call("native_effect_settle", payload)
        except Exception:  # noqa: BLE001 - a failed settle is never a success
            return None
        code, _reason = self._error_of(response)
        if code:
            # A fatal refusal means this generation can never produce a receipt:
            # poison it so later dispatches are refused before writing a frame.
            if code in FATAL_SETTLE_CODES:
                generation.state = "poisoned"
            return None
        if response.get("disposition") not in ("committed", "replay"):
            return None
        return response

    def _settle_uncertain(self, generation: _Generation, dispatch: GatewayDispatch,
                          attempt: int, fence: int, claim_owner: str,
                          error_type: str, code: str | None) -> ExecutionResult:
        settled = self._settle(generation, dispatch.effect_id, "unknown",
                               attempt, fence, claim_owner, None, None)
        if settled is None:
            self.stats.settle_refused += 1
            return self._withheld_uncertain("send_uncertain_unsettled",
                                            {"error_type": error_type, "code": code})
        self.stats.settle_uncertain += 1
        return ExecutionResult("send_uncertain", cleanup="unknown",
                               residual_debt={"reason": "native_send_uncertain",
                                              "error_type": error_type,
                                              "code": code},
                               settlement="withheld",
                               driver_decision="stop_recovery")

    def _refuse(self, reason: str, detail: Mapping[str, Any]) -> ExecutionResult:
        """A definite, pre-send refusal: zero external call, zero settle."""
        return ExecutionResult("responded_error",
                               error={"code": "provider_unavailable",
                                      "detail": {"reason": reason, **dict(detail)}},
                               cleanup="complete", settlement="withheld",
                               driver_decision="stop_recovery")

    def _withheld_uncertain(self, reason: str,
                            detail: Mapping[str, Any]) -> ExecutionResult:
        return ExecutionResult("send_uncertain", cleanup="unknown",
                               residual_debt={"reason": reason, **dict(detail)},
                               settlement="withheld", driver_decision="stop_recovery")

    # -- remaining lifecycle ----------------------------------------------

    def interrupt(self, owner: ProviderOwner, request_key: str) -> Mapping[str, Any]:
        self.begin_dispose(owner, "interrupt")
        return {"accepted": True}

    def cleanup(self, owner: ProviderOwner) -> Mapping[str, Any]:
        generations = self._generations.get(str(owner.owner_key), {})
        states = {slot: generation.cleanup_status for slot, generation in generations.items()}
        residual = None if all(state in ("none", "confirmed") for state in states.values()) else {
            "reason": "cleanup_incomplete", "states": dict(states)}
        return {"state": "complete" if residual is None else "unknown",
                "residual_debt": residual}

    def subscribe(self, owner: ProviderOwner) -> tuple[Any, ...]:
        return ()

    def status(self, owner: ProviderOwner, dispatch_identity: str) -> str:
        return "unknown"

    def reconcile(self, owner: ProviderOwner, dispatch_identity: str,
                  late_evidence: Mapping[str, Any]) -> ExecutionResult:
        """Re-read the receipt by the original identity. Never resends."""
        self.stats.reconcile_reads += 1
        observed = self.probe(str(dispatch_identity))
        if observed.get("status") == "settled":
            return ExecutionResult("responded_ok", value=observed.get("outcome"),
                                   cleanup="complete", settlement="withheld",
                                   driver_decision="continue", replayed=True)
        return ExecutionResult("send_uncertain", cleanup="unknown",
                               residual_debt={"reason": "native_reconcile_in_doubt",
                                              "observed": observed.get("status")},
                               settlement="withheld", driver_decision="stop_recovery")

    def probe(self, effect_id: str) -> dict[str, Any]:
        """Read-only receipt probe (no settle, no send, no sequence)."""
        if self.observer is None:
            return {"status": "in_doubt", "reason": "probe_unavailable"}
        with self.observer.cursor() as cursor:
            cursor.execute(
                "SELECT status, outcome, outcome_digest FROM v29_cordis.effects"
                " WHERE effect_id=%s::uuid", (effect_id,))
            row = cursor.fetchone()
        self.observer.rollback()
        if row is None:
            return {"status": "absent"}
        if row[0] in ("succeeded", "failed", "unknown"):
            return {"status": "settled", "terminal": row[0],
                    "outcome_digest": row[2], "outcome": row[1]}
        return {"status": "in_doubt", "terminal": None, "state": row[0]}

    def begin_dispose(self, owner: ProviderOwner, reason: str) -> None:
        """Refuse new calls immediately; the child is drained by ``close``."""
        for generation in self._generations.get(str(owner.owner_key), {}).values():
            if generation.executor is not None and generation.dispose_reason is None:
                generation.dispose_reason = reason
                generation.executor.begin_dispose(reason)

    def close(self, owner: ProviderOwner) -> None:
        run_id = str(owner.owner_key)
        generations = self._generations.pop(run_id, {})
        self._owners.pop(run_id, None)
        fallback = self.fallback
        if fallback is not None:
            try:
                fallback.close(self._owner_fallback(owner))
            except Exception:  # noqa: BLE001 - fallback close does not change authority
                pass
        for slot in NATIVE_SLOTS:
            generation = generations.get(slot)
            if generation is None:
                continue
            executor = generation.executor
            if executor is not None:
                executor.begin_dispose("close")
            if generation.state in ("starting", "ready") and generation.generation_id:
                revoke = self._call("native_binding_revoke", {
                    "v": 1, "binding_id": generation.binding_id,
                    "generation_id": generation.generation_id,
                    "reason": f"close:{slot}",
                })
                code, _reason = self._error_of(revoke)
                if code:
                    generation.state = "revoke_refused"
                else:
                    generation.state = "revoked"
                    generation.cleanup_status = str(revoke.get("cleanup_status", "pending"))
                    self.stats.revoke_count += 1
            cleanup = None
            if executor is not None:
                result = executor.dispose()
                cleanup = result.status
                generation.cleanup_status = result.status
            if generation.state != "revoked" or not generation.generation_id:
                continue
            confirm = self._call("native_binding_confirm_release", {
                "v": 1, "binding_id": generation.binding_id,
                "generation_id": generation.generation_id,
                "cleanup": "confirmed" if cleanup == "confirmed" else "unknown",
            })
            code, _reason = self._error_of(confirm)
            if code:
                generation.state = "release_refused"
                continue
            generation.state = str(confirm.get("state", "revoked"))
            generation.cleanup_status = str(confirm.get("cleanup_status", "unknown"))
            if confirm.get("disposition") == "deferred" or generation.state == "revoked":
                self.stats.release_unknown += 1
            else:
                self.stats.release_confirmed += 1

    def _abandon(self, generation: _Generation) -> None:
        """Close a child whose generation lost and revoke its reservation.

        The generation is never re-registered: the binding moves to
        revoked/released (or revoked/unknown when the child was not reaped) and
        the loss stays visible instead of leaving a `starting` row behind.
        """
        executor = generation.executor
        cleanup = "unknown"
        if executor is not None:
            executor.begin_dispose("abandoned")
            cleanup = executor.dispose().status
            generation.cleanup_status = cleanup
        generation.state = "lost" if generation.lost else "failed"
        if not generation.generation_id:
            return
        revoke = self._call("native_binding_revoke", {
            "v": 1, "binding_id": generation.binding_id,
            "generation_id": generation.generation_id, "reason": "start_abandoned",
        })
        code, _reason = self._error_of(revoke)
        if code:
            generation.state = "revoke_refused"
            return
        generation.state = "revoked"
        self.stats.revoke_count += 1
        confirm = self._call("native_binding_confirm_release", {
            "v": 1, "binding_id": generation.binding_id,
            "generation_id": generation.generation_id,
            "cleanup": "confirmed" if cleanup == "confirmed" else "unknown",
        })
        code, _reason = self._error_of(confirm)
        if code:
            generation.state = "release_refused"
            return
        generation.state = str(confirm.get("state", "revoked"))
        generation.cleanup_status = str(confirm.get("cleanup_status", "unknown"))

    # -- fallback delegation ----------------------------------------------

    def _fallback_owner(self, owner: ProviderOwner) -> ProviderOwner:
        cached = self._fallback_owners
        existing = cached.get(owner.owner_key)
        if existing is not None:
            return existing
        created = self.fallback.start(owner.owner_key, owner.fence, owner.catalog)
        cached[owner.owner_key] = created
        return created

    # -- observations ------------------------------------------------------

    def summary(self) -> dict[str, Any]:
        return {
            "begin": self.stats.begin_count,
            "ready": self.stats.ready_count,
            "spawn": self.stats.spawn_count,
            "send": self.stats.send_count,
            "host_calls": self.stats.host_calls,
            "settle_committed": self.stats.settle_committed,
            "settle_refused": self.stats.settle_refused,
            "settle_uncertain": self.stats.settle_uncertain,
            "revoke": self.stats.revoke_count,
            "release_confirmed": self.stats.release_confirmed,
            "release_unknown": self.stats.release_unknown,
            "reconcile_reads": self.stats.reconcile_reads,
            "resends": self.stats.resends,
            "driver_settles": self.stats.driver_settles,
        }


__all__ = [
    "FATAL_SETTLE_CODES",
    "GET_CODE_STRUCTURE_SLOT",
    "NATIVE_SLOTS",
    "NATIVE_TOOL_LANE",
    "NativeGatewayError",
    "NativeGatewayStats",
    "NativeRunPlan",
    "NativeToolGateway",
    "READ_FILE_SLOT",
    "SLOT_TO_TOOL",
    "SqlRunPlanResolver",
]
