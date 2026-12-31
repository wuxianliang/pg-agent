"""Bind a claimed Cordis model effect to the B3-M model-action owner seam.

B3-M (V29 pre-G7 "Model Action Profile", G8 plan §D.6) adds a trusted, synchronous,
parent-process Python model callback inside the existing native owner custody:

    owner.execute_model(*, record, auth, evidence_dir, obligation_envelope,
                        model_request, callback) -> (code, report)

The seam is still owned by another worker, so this module talks to it through a
duck-typed protocol and imports none of its symbols.  The wire it must produce is
nevertheless frozen and public:

* ``record``/``auth``/``obligation_envelope`` have an exact shape; the payload is
  closed to the nine obligation keys, so no model metadata may be added to it.
  ``record.input_bytes_sha256`` equals the committed Cordis effect ``input_digest``
  (that is what the settlement projection compares), and the canonical digest of
  the effect input is self-checked before any byte is sent.
* the callback receives the exact ``model_request`` bytes plus the action deadline
  and must return one canonical ``v29-model-action-response/v1`` document whose
  ``body`` is ``{"kind": "model_call", "result"|"error": {...}}`` for a definite
  outcome (or ``null`` for ``known_not_sent``/``send_uncertain``).  Any exception it
  raises becomes ``send_uncertain`` inside the owner, so nothing but a returned
  document can ever claim a definite outcome.
* the record's ``action_deadline_ms`` must be strictly smaller than the owner
  incarnation's ``max_action_deadline_ms`` (equality is refused as expired); the
  difference is the owner's cleanup margin.  The A4 smoke uses 50_000 within a
  60_000 incarnation maximum.
* the V25 owner identity (``owner_id``/``owner_fence``, from
  ``v29_exec.owner_incarnations``) is deliberately separate from the Cordis claim
  token: the claim token proves which worker holds the effect, while the owner
  identity is what the ledger authorizes and settles under.
* a composition may inject a ``preflight`` callable that the callback runs after
  the owner's claim/boundary and immediately before the request; a refusal becomes
  a ``known_not_sent`` document (provably zero-send) instead of an exception.
* request and response bytes use the SQL/Rust canonical domain
  (``v29.contracts.sql_canonical``); the contracts-envelope encoder is a different
  domain for control-bearing text and must not be used on this wire.
* the callback rebuilds the request from the claimed effect and refuses drift, so a
  request the owner hands back can only be the one this module composed.

This module never calls ``driver.settle``, never writes authority, never holds a
key and never chooses an endpoint.  A missing fact is mapped to the conservative
``send_uncertain``/``known_not_sent`` outcome instead of a fabricated success.
"""
from __future__ import annotations

import copy
import hashlib
import os
import stat
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol

from v29.contracts import sql_canonical
from v29.exec.native import make_auth, make_obligation_create_envelope, make_record
from v29.exec.seam import V25_OUTCOME_MAPPING
from v29.runtime.deepseek_adapter import (
    MAX_OUTPUT_TOKENS,
    PROVIDER_MODEL,
    RequestShapeError,
    build_request,
    stream_complete,
)
from v29.runtime.gateway import (
    ExecutionResult,
    GatewayDispatch,
    ProviderCapabilities,
    ProviderOwner,
)

MODEL_EFFECT_KIND = "model_call"
MODEL_ACTION_RESPONSE_SCHEMA = "v29-model-action-response/v1"
MODEL_ACTION_RESPONSE_MAX_BYTES = 64 * 1024
MODEL_REQUEST_MAX_BYTES = 64 * 1024
#: A4 smoke budget.  The owner incarnation must commit a *larger*
#: ``max_action_deadline_ms`` (60_000) or the claim is refused as expired; the
#: difference is the cleanup margin.
DEFAULT_ACTION_DEADLINE_MS = 50_000
MAX_ACTION_DEADLINE_MS = 60_000
FALLBACK_FAILURE_CODE = "provider_unavailable"
REQUIRED_ENVELOPE_PAYLOAD_KEYS = frozenset({
    "obligation_id", "external_execution_id", "origin_execution_id", "effect_id",
    "run_id", "episode_id", "fiber_id", "compensation_policy_id", "compensation_parameters",
})


class ModelOwnerError(RuntimeError):
    """Composition error that must stop before any provider byte is sent."""


class EffectBindingError(ModelOwnerError):
    """The claimed effect cannot be bound to a sendable owner identity."""


class ModelActionProtocolError(ModelOwnerError):
    """The owner handed back a request that is not the frozen request bytes."""


@dataclass(frozen=True)
class ModelEffectBinding:
    """Read-only committed facts for one claimed model effect."""

    effect_id: str
    run_id: str
    episode_id: str
    fiber_id: str
    input_digest: str
    attempt: int
    fence: int
    claim_owner: str
    status: str

    @property
    def token(self) -> dict[str, Any]:
        return {"attempt": self.attempt, "fence": self.fence, "owner": self.claim_owner}


class EffectStep(Protocol):
    """The ``DriverStep`` surface this module needs (worker stays the owner of it)."""

    effect_id: str
    token: Mapping[str, Any]
    kind: str
    input: Mapping[str, Any]
    context: Mapping[str, Any]


class EffectBindingReader(Protocol):
    def read(self, step: EffectStep) -> ModelEffectBinding: ...


class CordisEffectBindingReader:
    """Read the claimed effect row on the read-only observer connection.

    No transaction is left open, no sequence is allocated and no authority table
    is written: the reader only proves identity before a send.
    """

    def __init__(self, driver: Any) -> None:
        self.driver = driver

    def _fetch(self, effect_id: str) -> tuple[Any, ...] | None:
        with self.driver.observer.cursor() as cursor:
            cursor.execute(
                "SELECT run_id::text, episode_id::text, fiber_id::text, kind, status, "
                "       input_digest, attempt, fence, claim_owner, input "
                "FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                (effect_id,),
            )
            row = cursor.fetchone()
        try:
            self.driver.observer.rollback()
        except Exception:  # noqa: BLE001 - a failed rollback must not fabricate a fact
            pass
        return row

    def read(self, step: EffectStep) -> ModelEffectBinding:
        if getattr(step, "kind", None) != MODEL_EFFECT_KIND:
            raise EffectBindingError("not_a_model_effect")
        effect_id = getattr(step, "effect_id", None)
        if not isinstance(effect_id, str) or not effect_id:
            raise EffectBindingError("effect_id_absent")
        effect_input = getattr(step, "input", None)
        if not isinstance(effect_input, Mapping):
            raise EffectBindingError("effect_input_absent")
        row = self._fetch(effect_id)
        if row is None:
            raise EffectBindingError("effect_absent")
        (run_id, episode_id, fiber_id, kind, status, input_digest,
         attempt, fence, claim_owner, stored_input) = row
        binding = ModelEffectBinding(
            effect_id=effect_id, run_id=str(run_id), episode_id=str(episode_id),
            fiber_id=str(fiber_id), input_digest=str(input_digest),
            attempt=int(attempt), fence=int(fence),
            claim_owner=str(claim_owner) if claim_owner is not None else "",
            status=str(status),
        )
        if kind != MODEL_EFFECT_KIND:
            raise EffectBindingError("effect_kind")
        if isinstance(stored_input, Mapping) and dict(stored_input) != dict(effect_input):
            raise EffectBindingError("effect_input_drift")
        if binding.input_digest != sql_canonical.digest(dict(effect_input)):
            # The digest the projection will compare against must be the one this
            # request was built from, so a mismatch stops before the send.
            raise EffectBindingError("input_digest_mismatch")
        if binding.status != "claimed":
            raise EffectBindingError("effect_not_claimed")
        if binding.attempt < 1:
            raise EffectBindingError("attempt_invalid")
        token = getattr(step, "token", None)
        if not isinstance(token, Mapping):
            raise EffectBindingError("claim_token_absent")
        if token.get("attempt") != binding.attempt or token.get("fence") != binding.fence:
            raise EffectBindingError("claim_token_drift")
        if token.get("owner") != binding.claim_owner:
            raise EffectBindingError("claim_owner_drift")
        return binding


@dataclass(frozen=True)
class ModelActionOutcome:
    """Redacted outcome of one callback attempt (never carries prompt/content).

    ``response_digest`` is the sha256 of the canonical semantic model *body* (the
    preimage the owner uses), not of the enclosing response document; ``byte_length``
    is the document length handed to the owner.
    """

    disposition: str
    sent: bool
    cleanup: str
    wall_ms: int
    byte_length: int
    response_digest: str | None
    reason: str | None = None
    value: Mapping[str, Any] | None = None
    error: Mapping[str, Any] | None = None


class ModelActionCallback:
    """The B3-M in-custody model callback.

    The native owner invokes it as ``callback(model_request_bytes, remaining_ms)``
    after claim/boundary/revalidate/IDLE and hands the returned bytes to the frozen
    ``v29-model-action-response/v1`` parser.  Consequently this callable **returns**
    one canonical response document for every provider outcome (ok, typed error,
    uncertain, known-not-sent) and raises only for a protocol drift it must never
    paper over.  Any exception the owner sees becomes ``send_uncertain`` there, so an
    exception can never be read as a success or a definite not-sent.
    """

    def __init__(self, *, dispatch: EffectStep, tools_enabled: bool, transport: Any,
                 on_content: Callable[[int, str], None] | None = None,
                 expected_request: bytes | None = None,
                 preflight: Callable[[], None] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._dispatch = dispatch
        self._tools_enabled = bool(tools_enabled)
        self._transport = transport
        self._on_content = on_content
        self._expected_request = bytes(expected_request) if expected_request is not None else None
        self._preflight = preflight
        self._clock = clock
        self._last: ModelActionOutcome | None = None
        self.callback_count = 0

    @property
    def last_outcome(self) -> ModelActionOutcome | None:
        return self._last

    def __call__(self, request: bytes, remaining_ms: int) -> bytes:
        self.callback_count += 1
        if type(remaining_ms) is not int or remaining_ms <= 0:
            return self._emit("known_not_sent", reason="deadline_before_send")
        built = build_request(self._dispatch, tools_enabled=self._tools_enabled)
        if self._expected_request is not None and built != self._expected_request:
            raise ModelActionProtocolError("frozen_request_drift")
        if not isinstance(request, (bytes, bytearray)) or bytes(request) != built:
            raise ModelActionProtocolError("owner_request_drift")
        if self._preflight is not None:
            # Runs after the owner's claim/boundary and immediately before the
            # request: a refusal here provably sent nothing, so it is a document,
            # not an exception (an exception would become ``send_uncertain``).
            try:
                self._preflight()
            except Exception as exc:  # noqa: BLE001 - zero-send refusal stays definite
                reason = getattr(exc, "reason", None)
                reason = reason if isinstance(reason, str) and reason else type(exc).__name__
                return self._emit("known_not_sent", reason="preflight_" + reason[:96])
        budget_ms = min(int(remaining_ms), MAX_ACTION_DEADLINE_MS)
        deadline = self._clock() + (budget_ms / 1000.0)
        result = stream_complete(
            self._transport, built, deadline_monotonic=deadline,
            on_content=self._on_content if self._on_content is not None else _no_content,
        )
        return self._emit_from_result(result)

    def _emit_from_result(self, result: ExecutionResult) -> bytes:
        disposition = result.disposition
        reason = None
        if isinstance(result.residual_debt, Mapping) and isinstance(result.residual_debt.get("reason"), str):
            reason = str(result.residual_debt["reason"])[:128]
        if disposition == "responded_ok":
            value = result.value if isinstance(result.value, Mapping) else None
            if value is None:
                raise ModelActionProtocolError("success_without_value")
            body = {"kind": MODEL_EFFECT_KIND, "result": dict(value)}
            return self._emit("responded_ok", body=body, wall_ms=_wall_ms(result))
        if disposition == "responded_error":
            # The Cordis model failure receipt accepts exactly ``code`` plus an
            # optional object ``detail``; anything else (a ``message`` in
            # particular) is rejected by ``model_receipt_valid``.
            error = result.error if isinstance(result.error, Mapping) else None
            code = error.get("code") if isinstance(error, Mapping) else None
            if not isinstance(code, str) or not code:
                code = FALLBACK_FAILURE_CODE
            body_error: dict[str, Any] = {"code": code}
            detail = error.get("detail") if isinstance(error, Mapping) else None
            if isinstance(detail, Mapping):
                body_error["detail"] = dict(detail)
            body = {"kind": MODEL_EFFECT_KIND, "error": body_error}
            return self._emit("responded_error", body=body, wall_ms=_wall_ms(result))
        if disposition == "known_not_sent":
            return self._emit("known_not_sent", reason=reason, wall_ms=_wall_ms(result))
        return self._emit("send_uncertain", reason=reason or "provider_uncertain",
                          wall_ms=_wall_ms(result))

    def _emit(self, status: str, *, body: Mapping[str, Any] | None = None,
              reason: str | None = None, wall_ms: int = 0) -> bytes:
        residual_debt = {"reason": reason} if status == "send_uncertain" and reason else None
        document = sql_canonical.encode({
            "schema": MODEL_ACTION_RESPONSE_SCHEMA,
            "v": 1,
            "status": status,
            "body": dict(body) if body is not None else None,
            "error": None,
            "wire_sha256": None,
            "residual_debt": residual_debt,
        })
        validate_model_action_response_bytes(document)
        semantic = sql_canonical.encode(dict(body)) if body is not None else None
        value = None
        error = None
        if status == "responded_ok":
            value = dict(body["result"]) if body is not None else None
        elif status == "responded_error":
            error = dict(body["error"]) if body is not None else None
        self._last = ModelActionOutcome(
            disposition=status,
            sent=status != "known_not_sent",
            cleanup="unknown" if status == "send_uncertain" else "complete",
            wall_ms=wall_ms,
            byte_length=len(document),
            response_digest=hashlib.sha256(semantic).hexdigest() if semantic is not None else None,
            reason=reason,
            value=value,
            error=error,
        )
        return document


def _wall_ms(result: ExecutionResult) -> int:
    return int(result.wall_ms) if type(result.wall_ms) is int and result.wall_ms >= 0 else 0


def _no_content(_index: int, _text: str) -> None:
    return None


RESPONSE_KEYS = frozenset({"schema", "v", "status", "body", "error", "wire_sha256", "residual_debt"})
RESPONSE_STATUSES = frozenset(V25_OUTCOME_MAPPING)
MODEL_RESULT_KEYS = frozenset({"text", "tool_calls", "interaction", "final", "usage"})
MODEL_ERROR_KEYS = frozenset({"code", "detail"})


def strict_wire_loads(raw: bytes) -> Any:
    """Decode SQL/Rust canonical bytes only (no duplicates, no floats, no NaN)."""
    try:
        return sql_canonical.decode(raw)
    except sql_canonical.SqlCanonicalError as exc:
        raise ValueError(str(exc)) from None


def validate_model_action_response_bytes(payload: bytes) -> dict[str, Any]:
    """Mirror of the frozen B3-M response validator.

    The callback validates its own document before returning it: an invalid document
    would be turned into ``send_uncertain`` by the owner, which is a silent downgrade
    of a typed result.  Keeping the same closed rules here makes that impossible.
    """
    if not isinstance(payload, (bytes, bytearray, memoryview)):
        raise ValueError("model_response_shape")
    raw = bytes(payload)
    if not raw or len(raw) > MODEL_ACTION_RESPONSE_MAX_BYTES:
        raise ValueError("model_response_size")
    value = strict_wire_loads(raw)
    if not isinstance(value, dict) or set(value) != RESPONSE_KEYS:
        raise ValueError("model_response_shape")
    if sql_canonical.encode(value) != raw:
        raise ValueError("model_response_not_canonical")
    if value["schema"] != MODEL_ACTION_RESPONSE_SCHEMA:
        raise ValueError("model_response_schema")
    if type(value["v"]) is not int or value["v"] != 1:
        raise ValueError("model_response_version")
    status = value["status"]
    if status not in RESPONSE_STATUSES:
        raise ValueError("model_response_status")
    if value["wire_sha256"] is not None:
        digest = value["wire_sha256"]
        if not isinstance(digest, str) or len(digest) != 64 \
                or any(char not in "0123456789abcdef" for char in digest):
            raise ValueError("model_response_wire_digest")
    if value["residual_debt"] is not None and not isinstance(value["residual_debt"], dict):
        raise ValueError("model_response_residual_debt")
    body = value["body"]
    error = value["error"]
    if status in ("responded_ok", "responded_error"):
        expected = "result" if status == "responded_ok" else "error"
        if error is not None or not isinstance(body, dict) or set(body) != {"kind", expected} \
                or body["kind"] != MODEL_EFFECT_KIND or not isinstance(body[expected], dict):
            raise ValueError("model_response_body")
        if status == "responded_ok":
            # The Cordis model success receipt is closed to this exact key set.
            if set(body["result"]) != MODEL_RESULT_KEYS:
                raise ValueError("model_response_result_shape")
        else:
            # ``model_receipt_valid`` accepts only ``code`` and an optional object
            # ``detail``; a ``message`` field would fail the projection.
            failure = body["error"]
            if set(failure) - MODEL_ERROR_KEYS or not isinstance(failure.get("code"), str) \
                    or not failure["code"]:
                raise ValueError("model_response_error_shape")
            if "detail" in failure and not isinstance(failure["detail"], dict):
                raise ValueError("model_response_error_detail")
    else:
        if body is not None:
            raise ValueError("model_response_body")
        if error is not None and not isinstance(error, dict):
            raise ValueError("model_response_body")
    return value


@dataclass(frozen=True)
class ModelOwnerReport:
    """Normalized reading of the B3-M ``(code, report)`` pair.

    ``settled`` is positive evidence of a durable outcome: a zero code plus an
    explicit settled stage/flag plus a durable flag that is not ``False``.

    ``not_sent`` is the frozen zero-send refusal: after a visible boundary a
    known-not-sent proof cannot be represented by the ledger transition, so the
    owner reports ``code=1``, ``stage="model_action"``, ``action_attempted=false``
    and ``outcome="known_not_sent"`` *without* settling.  That is a definite
    not-sent result, not an unknown one.
    """

    settled: bool
    not_sent: bool
    outcome: str | None
    reason: str | None
    replayed: bool
    action_attempted: bool | None


SETTLED_STAGES = frozenset({"settled"})


def normalize_report(code: Any, report: Any) -> ModelOwnerReport:
    if type(code) is not int:
        return ModelOwnerReport(False, False, None, "owner_code_type", False, None)
    body = report if isinstance(report, Mapping) else {}
    stage = body.get("stage")
    settled_flag = body.get("settled")
    settled = code == 0 and (stage in SETTLED_STAGES or settled_flag is True)
    if body.get("durable") is False:
        settled = False
    outcome = body.get("outcome")
    if not isinstance(outcome, str) or outcome not in V25_OUTCOME_MAPPING:
        outcome = None
    reason = body.get("reason")
    reason = reason[:128] if isinstance(reason, str) else None
    attempted = body.get("action_attempted")
    attempted = attempted if isinstance(attempted, bool) else None
    not_sent = (
        code == 1 and stage == "model_action" and attempted is False
        and (outcome == "known_not_sent" or reason == "known_not_sent")
    )
    return ModelOwnerReport(
        settled=settled, not_sent=not_sent, outcome=outcome, reason=reason,
        replayed=body.get("replayed") is True, action_attempted=attempted,
    )


class ModelEffectExecutor:
    """Execute one claimed ``model_call`` through the B3-M owner seam.

    Construction validates the composition surface.  ``owner_max_action_deadline_ms``
    must be the value the caller actually committed in ``owner_incarnations`` for this
    run; the action deadline must stay strictly below it.
    """

    def __init__(self, *, transport: Any, owner: Any, binding_reader: EffectBindingReader,
                 evidence_dir: str, policy_id: str, owner_id: str, owner_fence: str,
                 tools_enabled: bool = False,
                 on_content: Callable[[int, str], None] | None = None,
                 preflight: Callable[[], None] | None = None,
                 action_deadline_ms: int = DEFAULT_ACTION_DEADLINE_MS,
                 owner_max_action_deadline_ms: int = MAX_ACTION_DEADLINE_MS,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if not isinstance(policy_id, str) or not policy_id:
            raise ValueError("policy_id")
        # The V25 owner identity is the incarnation committed in
        # ``v29_exec.owner_incarnations``; it is deliberately distinct from the
        # Cordis claim token, which only proves which worker holds the effect.
        if not isinstance(owner_id, str) or not owner_id:
            raise ValueError("owner_id")
        if not isinstance(owner_fence, str) or not owner_fence:
            raise ValueError("owner_fence")
        if type(owner_max_action_deadline_ms) is not int \
                or not 0 < owner_max_action_deadline_ms <= 10 * MAX_ACTION_DEADLINE_MS:
            raise ValueError("owner_max_action_deadline_ms")
        # The owner refuses an action whose deadline equals the incarnation maximum
        # (authorization_expired); the gap is the cleanup margin the owner requires.
        if type(action_deadline_ms) is not int \
                or not 0 < action_deadline_ms < owner_max_action_deadline_ms:
            raise ValueError("action_deadline_ms")
        if type(tools_enabled) is not bool:
            raise ValueError("tools_enabled")
        self.transport = transport
        self.owner = owner
        self.binding_reader = binding_reader
        self.evidence_dir = evidence_dir
        self.policy_id = policy_id
        self.owner_id = owner_id
        self.owner_fence = owner_fence
        self.tools_enabled = tools_enabled
        self.on_content = on_content
        self.preflight = preflight
        self.action_deadline_ms = action_deadline_ms
        self.owner_max_action_deadline_ms = owner_max_action_deadline_ms
        self._clock = clock
        # Redacted observability for the controlled smoke (never prompt content).
        self.last_outcome: ModelActionOutcome | None = None
        self.last_refusal: str | None = None

    # -- identity ---------------------------------------------------------

    @staticmethod
    def execution_identity(effect_id: str, attempt: int) -> str:
        return f"g8a-model-{effect_id}-{int(attempt)}"

    @staticmethod
    def execution_id(binding: ModelEffectBinding) -> str:
        return ModelEffectExecutor.execution_identity(binding.effect_id, binding.attempt)

    @staticmethod
    def idempotency_key(binding: ModelEffectBinding) -> str:
        return f"cordis/model-action/v1/{binding.effect_id}/{binding.attempt}"

    def build_identity(self, binding: ModelEffectBinding,
                       request: bytes) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        """Build the frozen owner identity triple and self-check the binding.

        B3-M parses an exact ``record`` shape and an exact nine-key obligation
        payload, so this method refuses to hand it anything else: a wrong shape
        would surface as an owner refusal *after* the claim, not before the send.
        """
        raw = self.validate_model_request(request)
        execution_id = self.execution_id(binding)
        template = make_record(execution_id, binding.attempt, self.idempotency_key(binding),
                               self.owner_id, self.owner_fence)
        record = copy.deepcopy(template)
        record["input_bytes_sha256"] = binding.input_digest
        record["deadline"] = {"action_deadline_ms": self.action_deadline_ms}
        auth = make_auth(self.owner_id, self.owner_fence)
        envelope = make_obligation_create_envelope(
            execution_id, self.policy_id, request_key=self.idempotency_key(binding))
        payload = envelope["payload"]
        payload.update({
            "effect_id": binding.effect_id,
            "run_id": binding.run_id,
            "episode_id": binding.episode_id,
            "fiber_id": binding.fiber_id,
        })
        if set(record) != set(template) or set(record["artifact_ref"]) != set(template["artifact_ref"]):
            raise EffectBindingError("record_shape")
        if set(record["deadline"]) != {"action_deadline_ms"}:
            raise EffectBindingError("record_deadline_shape")
        if set(payload) != REQUIRED_ENVELOPE_PAYLOAD_KEYS:
            # The owner's create payload is closed; no model metadata may be added.
            raise EffectBindingError("envelope_payload_shape")
        if record["input_bytes_sha256"] != binding.input_digest:
            raise EffectBindingError("record_input_digest")
        if record["attempt"] != binding.attempt or record["original_fence"] != self.owner_fence:
            raise EffectBindingError("record_owner_binding")
        if record["original_owner"] != self.owner_id:
            raise EffectBindingError("record_owner_binding")
        if payload["external_execution_id"] != execution_id:
            raise EffectBindingError("envelope_identity")
        if payload["effect_id"] != binding.effect_id or payload["run_id"] != binding.run_id:
            raise EffectBindingError("envelope_binding")
        return record, auth, envelope

    def self_check_binding(self, step: EffectStep, binding: ModelEffectBinding) -> None:
        """Re-prove the binding here, independently of the reader implementation.

        The digest equality is the one the settlement projection will compare, so it
        must hold before the send even if a caller injects a different reader.
        """
        if getattr(step, "kind", None) != MODEL_EFFECT_KIND:
            raise EffectBindingError("binding_kind")
        effect_input = getattr(step, "input", None)
        if not isinstance(effect_input, Mapping):
            raise EffectBindingError("binding_input_absent")
        if sql_canonical.digest(dict(effect_input)) != binding.input_digest:
            raise EffectBindingError("binding_input_digest")
        if binding.effect_id != getattr(step, "effect_id", None):
            raise EffectBindingError("binding_effect_id")
        token = getattr(step, "token", None)
        if not isinstance(token, Mapping):
            raise EffectBindingError("binding_token_absent")
        if token.get("attempt") != binding.attempt or token.get("fence") != binding.fence:
            raise EffectBindingError("binding_token_drift")
        if token.get("owner") != binding.claim_owner:
            raise EffectBindingError("binding_owner_drift")
        if binding.status != "claimed":
            raise EffectBindingError("binding_not_claimed")

    def validate_model_request(self, request: bytes) -> bytes:
        """Locally mirror the B3-M request gate so a bad request never leaves.

        The owner re-checks the same closed properties; doing it here keeps a
        malformed request a provable zero-send instead of a post-claim refusal.
        """
        if not isinstance(request, (bytes, bytearray, memoryview)):
            raise EffectBindingError("model_request_not_bytes")
        raw = bytes(request)
        if not raw or len(raw) > MODEL_REQUEST_MAX_BYTES:
            raise EffectBindingError("model_request_size")
        try:
            value = strict_wire_loads(raw)
        except Exception:
            raise EffectBindingError("model_request_json") from None
        if not isinstance(value, dict) or sql_canonical.encode(value) != raw:
            raise EffectBindingError("model_request_not_canonical")
        thinking = value.get("thinking")
        options = value.get("stream_options")
        messages = value.get("messages")
        if value.get("model") != PROVIDER_MODEL or value.get("stream") is not True:
            raise EffectBindingError("model_request_fields")
        if value.get("max_tokens") != MAX_OUTPUT_TOKENS:
            raise EffectBindingError("model_request_budget")
        if not isinstance(thinking, Mapping) or dict(thinking) != {"type": "disabled"}:
            raise EffectBindingError("model_request_thinking")
        if not isinstance(options, Mapping) or dict(options) != {"include_usage": True}:
            raise EffectBindingError("model_request_stream_options")
        if not isinstance(messages, list) or not messages:
            raise EffectBindingError("model_request_messages")
        return raw

    # -- execution --------------------------------------------------------

    def _validate_evidence_dir(self) -> None:
        path = self.evidence_dir
        if not isinstance(path, str) or not path:
            raise EffectBindingError("evidence_dir_absent")
        info = os.stat(path)
        if not stat.S_ISDIR(info.st_mode):
            raise EffectBindingError("evidence_dir_not_directory")
        if info.st_mode & 0o077:
            raise EffectBindingError("evidence_dir_permissions")

    def execute(self, step: EffectStep) -> ExecutionResult:
        if getattr(step, "kind", None) != MODEL_EFFECT_KIND:
            raise ValueError("only model_call effects may use the V25 model lane")
        started = self._clock()
        self.last_outcome = None
        self.last_refusal = None
        try:
            binding = self.binding_reader.read(step)
            self.self_check_binding(step, binding)
            self._validate_evidence_dir()
            request = build_request(step, tools_enabled=self.tools_enabled)
            record, auth, envelope = self.build_identity(binding, request)
        except (ModelOwnerError, RequestShapeError, OSError) as exc:
            # Nothing was sent and nothing may be settled: ``known_not_sent`` is
            # the only honest result, and the lane will stop on projection.
            self.last_refusal = str(exc.args[0]) if exc.args else type(exc).__name__
            return self._known_not_sent(started)
        callback = ModelActionCallback(
            dispatch=step, tools_enabled=self.tools_enabled, transport=self.transport,
            on_content=self.on_content, expected_request=request,
            preflight=self.preflight, clock=self._clock,
        )
        try:
            code, report = self.owner.execute_model(
                record=record, auth=auth, evidence_dir=self.evidence_dir,
                obligation_envelope=envelope, model_request=request, callback=callback,
            )
        except Exception as exc:  # noqa: BLE001 - an escaped owner failure is unknown
            return self._uncertain(started, "owner_exception:" + type(exc).__name__)
        self.last_outcome = callback.last_outcome
        return self._map_report(code, report, callback, started)

    def _map_report(self, code: Any, report: Any, callback: ModelActionCallback,
                    started: float) -> ExecutionResult:
        normalized = normalize_report(code, report)
        last = callback.last_outcome
        if normalized.not_sent:
            if last is None or last.disposition != "known_not_sent":
                return self._uncertain(started, "owner_not_sent_without_callback_proof")
            return ExecutionResult("known_not_sent", value=None, error=None,
                                   cleanup="complete",
                                   wall_ms=max(0, int((self._clock() - started) * 1000)),
                                   settlement="withheld")
        if not normalized.settled:
            return self._uncertain(started, normalized.reason or "owner_not_settled")
        if last is None:
            # A settled success without a callback would be a fabricated action.
            return self._uncertain(started, "owner_settled_without_callback")
        if normalized.outcome is None or normalized.outcome != last.disposition:
            return self._uncertain(started, "owner_callback_outcome_mismatch")
        if normalized.action_attempted is False and last.disposition != "known_not_sent":
            return self._uncertain(started, "owner_reports_no_action")
        wall_ms = max(0, int((self._clock() - started) * 1000))
        if last.disposition == "responded_ok":
            if not isinstance(last.value, Mapping):
                return self._uncertain(started, "owner_success_without_value")
            return ExecutionResult("responded_ok", value=dict(last.value), cleanup="complete",
                                   wall_ms=wall_ms, settlement="withheld",
                                   replayed=normalized.replayed)
        if last.disposition == "responded_error":
            error = last.error if isinstance(last.error, Mapping) else None
            if error is None or not isinstance(error.get("code"), str):
                error = {"code": FALLBACK_FAILURE_CODE}
            return ExecutionResult("responded_error", value=None, error=dict(error),
                                   cleanup="complete", wall_ms=wall_ms,
                                   settlement="withheld", replayed=normalized.replayed)
        if last.disposition == "known_not_sent":
            return ExecutionResult("known_not_sent", value=None, error=None,
                                   cleanup="complete", wall_ms=wall_ms,
                                   settlement="withheld", replayed=normalized.replayed)
        return self._uncertain(started, last.reason or "owner_unknown")

    def _known_not_sent(self, started: float) -> ExecutionResult:
        wall_ms = max(0, int((self._clock() - started) * 1000))
        return ExecutionResult("known_not_sent", value=None, error=None, cleanup="complete",
                               wall_ms=wall_ms, settlement="withheld")

    def _uncertain(self, started: float, reason: str) -> ExecutionResult:
        wall_ms = max(0, int((self._clock() - started) * 1000))
        return ExecutionResult("send_uncertain", cleanup="unknown",
                               residual_debt={"reason": reason[:128]},
                               wall_ms=wall_ms, settlement="withheld")


@dataclass
class ModelOwnerGateway:
    """``ProviderGateway``-shaped adapter so the worker needs no model special case.

    Only ``start``/``send``/``close`` carry meaning for the model lane; every other
    lifecycle method answers conservatively instead of inventing evidence.
    """

    executor: ModelEffectExecutor
    started: list[ProviderOwner] = field(default_factory=list)
    send_count: int = 0

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(model=True)

    def start(self, owner_key: str, fence: Mapping[str, Any],
              catalog: Mapping[str, Any]) -> ProviderOwner:
        owner = ProviderOwner(owner_key, dict(fence), dict(catalog))
        self.started.append(owner)
        return owner

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch) -> ExecutionResult:
        self.send_count += 1
        context = dispatch.context if isinstance(dispatch.context, Mapping) else {}
        token = {name: context.get(name) for name in ("attempt", "fence", "owner")}
        if type(token["attempt"]) is not int or token["attempt"] < 1:
            raise ValueError("claim token attempt")
        if type(token["fence"]) is not int or token["fence"] < 0:
            raise ValueError("claim token fence")
        if not isinstance(token["owner"], str) or not token["owner"]:
            raise ValueError("claim token owner")
        step = _GatewayStep(
            effect_id=dispatch.effect_id, token=dict(token), kind=dispatch.kind,
            input=dict(dispatch.input) if isinstance(dispatch.input, Mapping) else {},
            context=dict(context),
        )
        return self.executor.execute(step)

    def interrupt(self, owner: ProviderOwner, request_key: str) -> Mapping[str, Any]:
        return {"accepted": False, "reason": "model_lane_has_no_interrupt"}

    def cleanup(self, owner: ProviderOwner) -> Mapping[str, Any]:
        return {"state": "complete", "residual_debt": None}

    def subscribe(self, owner: ProviderOwner) -> tuple[Any, ...]:
        return ()

    def status(self, owner: ProviderOwner, dispatch_identity: str) -> str:
        return "unknown"

    def reconcile(self, owner: ProviderOwner, dispatch_identity: str,
                  late_evidence: Mapping[str, Any]) -> ExecutionResult:
        return ExecutionResult("send_uncertain", cleanup="unknown",
                               residual_debt={"reason": "model_lane_no_reconcile"},
                               settlement="withheld")

    def close(self, owner: ProviderOwner) -> None:
        return None


@dataclass(frozen=True)
class _GatewayStep:
    effect_id: str
    token: Mapping[str, Any]
    kind: str
    input: Mapping[str, Any]
    context: Mapping[str, Any] = field(default_factory=dict)


__all__ = [
    "MODEL_EFFECT_KIND", "MODEL_ACTION_RESPONSE_SCHEMA", "MODEL_ACTION_RESPONSE_MAX_BYTES",
    "MODEL_REQUEST_MAX_BYTES", "DEFAULT_ACTION_DEADLINE_MS",
    "ModelOwnerError", "EffectBindingError", "ModelActionProtocolError",
    "ModelEffectBinding", "EffectStep", "EffectBindingReader", "CordisEffectBindingReader",
    "ModelActionOutcome", "ModelActionCallback", "ModelOwnerReport",
    "normalize_report", "ModelEffectExecutor", "ModelOwnerGateway",
    "validate_model_action_response_bytes", "strict_wire_loads",
]
