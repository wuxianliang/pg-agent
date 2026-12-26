"""V29 G5H H2a-03: Harness composition adapter.

This module closes ``D-G5H-16`` without modifying ``worker.py``,
``gateway.py``, ``cordis_sql_driver.py``, SQL, or migrations:

* :class:`HarnessDispatchAdapter` turns a driver ``DriverStep`` plus an
  explicitly supplied claim-row snapshot into the ``GatewayDispatch`` shape
  required by :class:`v29.runtime.harness_gateway.HarnessGateway`.  It never
  reads the database and never fabricates missing claim fields: the caller
  must pass the authoritative token and claim-row snapshot.
* :class:`HarnessAttemptRecorder` maps a ``harness_gateway`` attempt record to
  canonical ``v29_cordis.harness_event_append(bytea)`` request bytes.  It is a
  pure mapping/validation layer; it does not connect to PostgreSQL and does
  not append events itself.

The adapter is deliberately duck-typed over ``DriverStep`` (the attributes
``effect_id``, ``token``, ``kind``, ``input``, and ``context``) so this module
does not import the worker.  It reuses only the existing gateway dispatch type,
the Harness protocol validators/digests, and the repository canonical-JSON
encoder.

Wiring without changing ``worker.py``: wrap a ``DriverPort`` so its ``step()``
returns a ``DriverStep`` whose ``input``/``context`` are replaced by the
adapted dispatch fields; ``RuntimeWorker`` then builds its ``GatewayDispatch``
exactly as before.  When the adapted context carries ``run_id``, the worker's
``drive(run_id)`` must equal that claim-row ``run_id``.

No listener, process, streaming, transaction composition, or second authority
is implemented here.  Missing required fields raise
:class:`HarnessCompositionError` with a stable ``reason`` and never produce a
half-built dispatch or request.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping, Protocol

from v29.contracts.envelope import canonical_json_bytes
from v29.runtime import harness_protocol as hp
from v29.runtime.gateway import GatewayDispatch

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DISPATCH_OP = "dispatch"
EVENT_APPEND_OPERATION = "append"

PREPARED_EVENT = "harness.prepared"
DISPATCHED_EVENT = "harness.dispatched"
SETTLED_EVENT = "harness.settled"
UNKNOWN_EVENT = "harness.unknown"

SUPPORTED_EVENT_KINDS = frozenset({
    PREPARED_EVENT,
    DISPATCHED_EVENT,
    SETTLED_EVENT,
    UNKNOWN_EVENT,
})
TERMINAL_EVENT_KINDS = frozenset({SETTLED_EVENT, UNKNOWN_EVENT})
EVENT_RANK = {
    PREPARED_EVENT: 0,
    DISPATCHED_EVENT: 1,
    SETTLED_EVENT: 2,
    UNKNOWN_EVENT: 2,
}

EXECUTION_LANES = frozenset({"g5", "v25"})
SETTLEMENT_OUTCOMES = frozenset({"succeeded", "failed", "not_sent", "cancelled"})
DEBT_KINDS = frozenset({"execution", "dispatch", "inverse", "cleanup", "settlement"})

# Closed reason-code set accepted by v29_cordis.event_payload_valid for
# harness.settled/harness.unknown (the protocol error codes plus the six
# Harness recovery reasons added by migration 18).
EVENT_REASON_CODES = frozenset(hp.ALL_ERROR_CODES) | frozenset({
    "prepared_interrupted",
    "dispatch_interrupted",
    "receipt_unavailable",
    "settlement_interrupted",
    "late_evidence",
    "restore_ambiguous",
})

MAX_EVENT_PAYLOAD_BYTES = 65_536

# Context keys owned by the authoritative claim/token mapping.  The adapter
# replaces these with validated values and drops any pre-existing value the
# authoritative token/claim row did not supply, so untrusted context never
# wins over the authoritative mapping.
MANAGED_CONTEXT_FIELDS = (
    "attempt",
    "fence",
    "owner",
    "effect_id",
    "episode_id",
    "fiber_id",
    "binding_digest",
    "episode_epoch",
    "run_id",
    "generation",
    "harness_attempt_id",
)

# ---------------------------------------------------------------------------
# Stable error reasons
# ---------------------------------------------------------------------------

INVALID_STEP = "invalid_step"
MISSING_TOKEN_FIELD = "missing_token_field"
INVALID_TOKEN_FIELD = "invalid_token_field"
MISSING_CLAIM_FIELD = "missing_claim_field"
INVALID_CLAIM_FIELD = "invalid_claim_field"
RUN_GENERATION_PAIR = "run_generation_pair"
INVALID_CONTEXT = "invalid_context"
MISSING_INPUT_FIELD = "missing_input_field"
INVALID_INPUT_FIELD = "invalid_input_field"
INVALID_ENCODER = "invalid_encoder"
INPUT_ENCODER_FAILED = "input_encoder_failed"
INVALID_ENCODER_OUTPUT = "invalid_encoder_output"
INPUT_TOO_LARGE = "input_too_large"
INVALID_RUN_ID = "invalid_run_id"
RUN_ID_MISMATCH = "run_id_mismatch"
MISSING_PREPARED_FIELD = "missing_prepared_field"
INVALID_PREPARED_FIELD = "invalid_prepared_field"
MISSING_RECORD_FIELD = "missing_record_field"
INVALID_RECORD_FIELD = "invalid_record_field"
RECORD_CONFLICT = "record_conflict"
UNSUPPORTED_PROFILE = "unsupported_profile"
UNSUPPORTED_REQUEST_KIND = "unsupported_request_kind"
UNSUPPORTED_EVENT_KIND = "unsupported_event_kind"
MISSING_PAYLOAD_FIELD = "missing_payload_field"
INVALID_PAYLOAD_FIELD = "invalid_payload_field"
PAYLOAD_TOO_LARGE = "payload_too_large"
INVALID_EVENT_ORDER = "invalid_event_order"


class HarnessCompositionError(ValueError):
    """Typed composition failure with a stable machine-readable reason."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        message = reason if not detail else f"{reason}: {detail}"
        super().__init__(message)


class DriverStepLike(Protocol):
    """Structural view of the worker ``DriverStep`` (no import)."""

    effect_id: str
    token: Mapping[str, Any]
    kind: str
    input: Mapping[str, Any]
    context: Mapping[str, Any]


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _as_bytes(value: Any) -> bytes | None:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    return None


def canonical_json_input_encoder(
    key: str,
    args: Mapping[str, Any],
    descriptor: Mapping[str, Any],
) -> bytes:
    """Default encoder: canonical JSON bytes of the business ``args`` mapping.

    ``key`` and ``descriptor`` are accepted so callers can inject a richer
    encoder without changing the adapter contract.  The default encoding is
    deterministic and never includes credentials or unverified claim data.
    """

    del key, descriptor
    return canonical_json_bytes(args)


# ---------------------------------------------------------------------------
# Dispatch adapter
# ---------------------------------------------------------------------------


class HarnessDispatchAdapter:
    """Adapt ``DriverStep`` + authoritative claim snapshot to a dispatch.

    The caller reads the claim row from the authority and passes it explicitly;
    the adapter never queries a database.  Required claim-row fields are
    ``episode_id``, ``fiber_id``, and ``binding_digest``.  Optional fields are
    ``episode_epoch`` and the ``run_id``/``generation`` pair.
    """

    def __init__(
        self,
        input_encoder: Callable[[str, Mapping[str, Any], Mapping[str, Any]], Any] | None = None,
    ) -> None:
        if input_encoder is None:
            input_encoder = canonical_json_input_encoder
        if not callable(input_encoder):
            raise HarnessCompositionError(INVALID_ENCODER, "input_encoder must be callable")
        self.input_encoder = input_encoder

    # -- validation -------------------------------------------------------

    @staticmethod
    def _step_attributes(step: Any) -> tuple[str, Any, str, Any, Any]:
        try:
            effect_id = step.effect_id
            token = step.token
            kind = step.kind
            step_input = step.input
            step_context = step.context
        except AttributeError as exc:
            raise HarnessCompositionError(
                INVALID_STEP,
                "step must expose effect_id/token/kind/input/context",
            ) from exc
        try:
            hp.validate_uuid_text(effect_id, label="effect_id", nonzero=True)
        except hp.HarnessProtocolError as exc:
            raise HarnessCompositionError(INVALID_STEP, f"effect_id: {exc}") from exc
        if type(kind) is not str or not kind:
            raise HarnessCompositionError(INVALID_STEP, "kind must be a non-empty string")
        return effect_id, token, kind, step_input, step_context

    @staticmethod
    def _token_fields(token: Any) -> dict[str, Any]:
        if token is None:
            raise HarnessCompositionError(MISSING_TOKEN_FIELD, "token")
        if not isinstance(token, Mapping):
            raise HarnessCompositionError(INVALID_TOKEN_FIELD, "token must be a mapping")
        fields: dict[str, Any] = {}
        for field in ("attempt", "fence", "owner"):
            if field not in token or token[field] is None:
                raise HarnessCompositionError(MISSING_TOKEN_FIELD, field)
            fields[field] = token[field]
        attempt = fields["attempt"]
        if type(attempt) is not int or not 1 <= attempt <= hp.UINT53_MAX:
            raise HarnessCompositionError(
                INVALID_TOKEN_FIELD, "attempt must be a positive Uint53",
            )
        fence = fields["fence"]
        if type(fence) is not int or not 0 <= fence <= hp.UINT53_MAX:
            raise HarnessCompositionError(
                INVALID_TOKEN_FIELD, "fence must be a nonnegative Uint53",
            )
        if fence > attempt:
            raise HarnessCompositionError(
                INVALID_TOKEN_FIELD, "fence must not exceed attempt",
            )
        owner = fields["owner"]
        if type(owner) is not str or not 1 <= len(owner) <= 63:
            raise HarnessCompositionError(
                INVALID_TOKEN_FIELD, "owner must be a 1..63 character string",
            )
        return fields

    @staticmethod
    def _claim_fields(claim: Any) -> dict[str, Any]:
        if claim is None:
            raise HarnessCompositionError(MISSING_CLAIM_FIELD, "episode_id")
        if not isinstance(claim, Mapping):
            raise HarnessCompositionError(
                INVALID_CLAIM_FIELD, "claim must be a mapping",
            )
        fields: dict[str, Any] = {}
        for field in ("episode_id", "fiber_id", "binding_digest"):
            value = claim.get(field)
            if value is None:
                raise HarnessCompositionError(MISSING_CLAIM_FIELD, field)
            fields[field] = value
        try:
            hp.validate_uuid_text(fields["episode_id"], label="episode_id")
            hp.validate_uuid_text(fields["fiber_id"], label="fiber_id")
            hp.validate_digest_hex(fields["binding_digest"], label="binding_digest")
        except hp.HarnessProtocolError as exc:
            raise HarnessCompositionError(INVALID_CLAIM_FIELD, str(exc)) from exc

        episode_epoch = claim.get("episode_epoch")
        if episode_epoch is not None:
            if type(episode_epoch) is not int or not 1 <= episode_epoch <= hp.UINT53_MAX:
                raise HarnessCompositionError(
                    INVALID_CLAIM_FIELD, "episode_epoch must be a positive Uint53",
                )
            fields["episode_epoch"] = episode_epoch

        run_id = claim.get("run_id")
        generation = claim.get("generation")
        if (run_id is None) != (generation is None):
            raise HarnessCompositionError(
                RUN_GENERATION_PAIR, "run_id and generation must be supplied together",
            )
        if run_id is not None:
            try:
                hp.validate_uuid_text(run_id, label="run_id")
                hp.validate_uint53(generation, label="generation")
            except hp.HarnessProtocolError as exc:
                raise HarnessCompositionError(INVALID_CLAIM_FIELD, str(exc)) from exc
            fields["run_id"] = run_id
            fields["generation"] = generation

        harness_attempt_id = claim.get("harness_attempt_id")
        if harness_attempt_id is not None:
            try:
                hp.validate_uuid_text(harness_attempt_id, label="harness_attempt_id")
            except hp.HarnessProtocolError as exc:
                raise HarnessCompositionError(INVALID_CLAIM_FIELD, str(exc)) from exc
            fields["harness_attempt_id"] = harness_attempt_id
        return fields

    @staticmethod
    def _build_context(
        step_context: Any,
        token_fields: Mapping[str, Any],
        claim_fields: Mapping[str, Any],
        effect_id: str,
    ) -> dict[str, Any]:
        if step_context is None:
            step_context = {}
        if not isinstance(step_context, Mapping):
            raise HarnessCompositionError(INVALID_CONTEXT, "step.context must be a mapping")
        authoritative = dict(token_fields)
        authoritative["effect_id"] = effect_id
        authoritative.update(claim_fields)
        context = dict(step_context)
        for key in MANAGED_CONTEXT_FIELDS:
            if key not in authoritative:
                context.pop(key, None)
        context.update(authoritative)
        return context

    def _adapt_input(self, step_input: Any) -> dict[str, Any]:
        if step_input is None:
            raise HarnessCompositionError(INVALID_INPUT_FIELD, "step.input must be a mapping")
        if not isinstance(step_input, Mapping):
            raise HarnessCompositionError(INVALID_INPUT_FIELD, "step.input must be a mapping")
        if "key" not in step_input or step_input.get("key") is None:
            raise HarnessCompositionError(MISSING_INPUT_FIELD, "key")
        key = step_input["key"]
        try:
            hp.validate_key_text(key)
        except hp.HarnessProtocolError as exc:
            raise HarnessCompositionError(INVALID_INPUT_FIELD, f"key: {exc}") from exc
        if "args" not in step_input or step_input.get("args") is None:
            raise HarnessCompositionError(MISSING_INPUT_FIELD, "args")
        args = step_input["args"]
        if not isinstance(args, Mapping):
            raise HarnessCompositionError(INVALID_INPUT_FIELD, "args must be a mapping")
        args_copy = dict(args)
        descriptor = dict(step_input)
        try:
            raw = self.input_encoder(key, args_copy, descriptor)
        except HarnessCompositionError:
            raise
        except Exception as exc:  # noqa: BLE001 - encoder failures are composition errors
            raise HarnessCompositionError(
                INPUT_ENCODER_FAILED, f"{type(exc).__name__}: {exc}",
            ) from exc
        data = _as_bytes(raw)
        if data is None:
            raise HarnessCompositionError(
                INVALID_ENCODER_OUTPUT,
                f"input_encoder returned {type(raw).__name__}, expected bytes",
            )
        if len(data) > hp.MAX_INPUT_BYTES:
            raise HarnessCompositionError(
                INPUT_TOO_LARGE, f"input bytes exceed {hp.MAX_INPUT_BYTES}",
            )
        return {"key": key, "op": DISPATCH_OP, "input": data, "args": args_copy}

    @staticmethod
    def _resolve_run_id(claim_fields: Mapping[str, Any], run_id: Any) -> str:
        claim_run = claim_fields.get("run_id")
        if run_id is not None:
            if type(run_id) is not str or not run_id:
                raise HarnessCompositionError(
                    INVALID_RUN_ID, "run_id must be a non-empty string",
                )
            if claim_run is not None and run_id != claim_run:
                raise HarnessCompositionError(
                    RUN_ID_MISMATCH, "run_id does not match the claim row",
                )
            return run_id
        if claim_run is not None:
            return claim_run
        return ""

    # -- public API -------------------------------------------------------

    def adapt(
        self,
        step: DriverStepLike,
        claim: Mapping[str, Any] | None = None,
        *,
        run_id: str | None = None,
    ) -> GatewayDispatch:
        """Build a fully validated ``GatewayDispatch`` or raise.

        The original ``DriverStep.context`` is preserved except that the
        adapter-owned claim fields are replaced by the validated token/claim
        values; pre-existing managed fields not supplied by the authoritative
        token/claim row are dropped.
        ``dispatch.run_id`` comes from the claim row when present, otherwise
        from the explicit ``run_id`` argument, otherwise the empty string.
        """

        effect_id, token, kind, step_input, step_context = self._step_attributes(step)
        token_fields = self._token_fields(token)
        claim_fields = self._claim_fields(claim)
        context = self._build_context(step_context, token_fields, claim_fields, effect_id)
        adapted_input = self._adapt_input(step_input)
        dispatch_run_id = self._resolve_run_id(claim_fields, run_id)
        return GatewayDispatch(
            effect_id=effect_id,
            run_id=dispatch_run_id,
            kind=kind,
            input=adapted_input,
            context=context,
        )

    __call__ = adapt
    to_dispatch = adapt


# ---------------------------------------------------------------------------
# Attempt event recorder
# ---------------------------------------------------------------------------


def _validate_digest(value: Any, reason: str, label: str) -> str:
    try:
        return hp.validate_digest_hex(value, label=label)
    except hp.HarnessProtocolError as exc:
        raise HarnessCompositionError(reason, str(exc)) from exc


def _validate_uuid(value: Any, reason: str, label: str, *, nonzero: bool = False) -> str:
    try:
        return hp.validate_uuid_text(value, label=label, nonzero=nonzero)
    except hp.HarnessProtocolError as exc:
        raise HarnessCompositionError(reason, str(exc)) from exc


def _validate_uint(value: Any, reason: str, label: str, minimum: int = 0) -> int:
    if type(value) is not int or not minimum <= value <= hp.UINT53_MAX:
        raise HarnessCompositionError(
            reason, f"{label} must be an integer within {minimum}..{hp.UINT53_MAX}",
        )
    return value


class HarnessAttemptRecorder:
    """Map gateway attempt records to ``harness_event_append`` request bytes.

    The recorder holds the ``prepared``-stage fields supplied by the caller
    (``contract_digest``, ``descriptor_digest``, ``budget_digest``,
    ``state_revision`` and optional snapshot/supersession fields).  When called
    with a ``harness_gateway`` attempt record it produces canonical request
    bytes in ``prepared -> dispatched -> settled/unknown`` order.

    It performs validation and mapping only.  It has no database dependency,
    never allocates a debt id, and never invents a missing field.
    """

    def __init__(
        self,
        *,
        contract_digest: str | None = None,
        descriptor_digest: str | None = None,
        budget_digest: str | None = None,
        state_revision: int | None = None,
        state_digest: str | None = None,
        supersedes_attempt_id: str | None = None,
        profile: str | None = None,
        logical_artifact_id: str | None = None,
        build_id: str | None = None,
        abi_version: str | None = None,
        pin_id: str | None = None,
        execution_lane: str | None = None,
        boundary_digest: str | None = None,
        debt_id: str | None = None,
        debt_kind: str | None = None,
        evidence_digest: str | None = None,
        receipt_digest: str | None = None,
        state_revision_after: int | None = None,
        state_digest_after: str | None = None,
        include_prepared: bool = True,
        start_entity_seq: int | None = None,
    ) -> None:
        prepared: dict[str, Any] = {}
        for name, value in (
            ("contract_digest", contract_digest),
            ("descriptor_digest", descriptor_digest),
            ("budget_digest", budget_digest),
        ):
            if value is None:
                raise HarnessCompositionError(MISSING_PREPARED_FIELD, name)
            prepared[name] = _validate_digest(value, INVALID_PREPARED_FIELD, name)
        if state_revision is None:
            raise HarnessCompositionError(MISSING_PREPARED_FIELD, "state_revision")
        prepared["state_revision"] = _validate_uint(
            state_revision, INVALID_PREPARED_FIELD, "state_revision",
        )
        if state_digest is not None:
            prepared["state_digest"] = _validate_digest(
                state_digest, INVALID_PREPARED_FIELD, "state_digest",
            )
        if supersedes_attempt_id is not None:
            prepared["supersedes_attempt_id"] = _validate_uuid(
                supersedes_attempt_id, INVALID_PREPARED_FIELD, "supersedes_attempt_id",
            )
        self._prepared = prepared

        defaults: dict[str, Any] = {}
        if profile is not None:
            if profile == "s3_process":
                raise HarnessCompositionError(
                    UNSUPPORTED_PROFILE, "s3_process is not admitted in H2a",
                )
            if profile != "s1_wasm":
                raise HarnessCompositionError(
                    INVALID_PREPARED_FIELD, "profile must be s1_wasm",
                )
            defaults["profile"] = profile
        if logical_artifact_id is not None:
            defaults["logical_artifact_id"] = _validate_uuid(
                logical_artifact_id, INVALID_PREPARED_FIELD, "logical_artifact_id",
            )
        if build_id is not None:
            defaults["build_id"] = _validate_uuid(
                build_id, INVALID_PREPARED_FIELD, "build_id",
            )
        if abi_version is not None:
            if abi_version != hp.S1_ABI_VERSION:
                raise HarnessCompositionError(
                    INVALID_PREPARED_FIELD, "abi_version must be the S1 ABI",
                )
            defaults["abi_version"] = abi_version
        if pin_id is not None:
            defaults["pin_id"] = _validate_uuid(
                pin_id, INVALID_PREPARED_FIELD, "pin_id",
            )
        if execution_lane is not None:
            if execution_lane not in EXECUTION_LANES:
                raise HarnessCompositionError(
                    INVALID_PREPARED_FIELD, "execution_lane must be g5 or v25",
                )
            defaults["execution_lane"] = execution_lane
        if boundary_digest is not None:
            defaults["boundary_digest"] = _validate_digest(
                boundary_digest, INVALID_PREPARED_FIELD, "boundary_digest",
            )
        if debt_id is not None:
            defaults["debt_id"] = _validate_uuid(
                debt_id, INVALID_PREPARED_FIELD, "debt_id",
            )
        if debt_kind is not None:
            if debt_kind not in DEBT_KINDS:
                raise HarnessCompositionError(
                    INVALID_PREPARED_FIELD, "debt_kind is not a closed debt kind",
                )
            defaults["debt_kind"] = debt_kind
        if evidence_digest is not None:
            defaults["evidence_digest"] = _validate_digest(
                evidence_digest, INVALID_PREPARED_FIELD, "evidence_digest",
            )
        if receipt_digest is not None:
            defaults["receipt_digest"] = _validate_digest(
                receipt_digest, INVALID_PREPARED_FIELD, "receipt_digest",
            )
        if (state_revision_after is None) != (state_digest_after is None):
            raise HarnessCompositionError(
                INVALID_PREPARED_FIELD,
                "state_revision_after and state_digest_after must be supplied together",
            )
        if state_revision_after is not None:
            defaults["state_revision_after"] = _validate_uint(
                state_revision_after, INVALID_PREPARED_FIELD, "state_revision_after",
            )
            defaults["state_digest_after"] = _validate_digest(
                state_digest_after, INVALID_PREPARED_FIELD, "state_digest_after",
            )
        self._defaults = defaults

        if type(include_prepared) is not bool:
            raise HarnessCompositionError(
                INVALID_PREPARED_FIELD, "include_prepared must be a boolean",
            )
        self.include_prepared = include_prepared
        if start_entity_seq is not None:
            start_entity_seq = _validate_uint(
                start_entity_seq, INVALID_PREPARED_FIELD, "start_entity_seq",
            )
        self.start_entity_seq = start_entity_seq

    # -- field resolution -------------------------------------------------

    def _resolve_optional(self, record: Mapping[str, Any], name: str) -> Any:
        record_value = record.get(name)
        default = self._defaults.get(name)
        if record_value is not None and default is not None and record_value != default:
            raise HarnessCompositionError(
                RECORD_CONFLICT, f"{name} disagrees with the recorder configuration",
            )
        return record_value if record_value is not None else default

    def _resolve_required(self, record: Mapping[str, Any], name: str) -> Any:
        value = self._resolve_optional(record, name)
        if value is None:
            raise HarnessCompositionError(MISSING_RECORD_FIELD, name)
        return value

    def _resolve_prepared_optional(self, record: Mapping[str, Any], name: str) -> Any:
        record_value = record.get(name)
        prepared_value = self._prepared.get(name)
        if (record_value is not None and prepared_value is not None
                and record_value != prepared_value):
            raise HarnessCompositionError(
                RECORD_CONFLICT, f"{name} disagrees with the recorder configuration",
            )
        return record_value if record_value is not None else prepared_value

    @staticmethod
    def _record_field(record: Mapping[str, Any], name: str) -> Any:
        if name not in record or record[name] is None:
            raise HarnessCompositionError(MISSING_RECORD_FIELD, name)
        return record[name]

    def _record_uuid(
        self,
        record: Mapping[str, Any],
        name: str,
        *,
        nonzero: bool = False,
    ) -> str:
        value = self._record_field(record, name)
        return _validate_uuid(value, INVALID_RECORD_FIELD, name, nonzero=nonzero)

    def _record_digest(self, record: Mapping[str, Any], name: str) -> str:
        value = self._record_field(record, name)
        return _validate_digest(value, INVALID_RECORD_FIELD, name)

    def _record_uint(
        self,
        record: Mapping[str, Any],
        name: str,
        *,
        minimum: int = 0,
    ) -> int:
        value = self._record_field(record, name)
        return _validate_uint(value, INVALID_RECORD_FIELD, name, minimum)

    def _reason_code(self, value: Any, label: str) -> str:
        if type(value) is not str or value not in EVENT_REASON_CODES:
            raise HarnessCompositionError(
                INVALID_PAYLOAD_FIELD, f"{label} is not in the closed reason-code set",
            )
        return value

    # -- payload builders -------------------------------------------------

    def _common_payload(self, record: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(record, Mapping):
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD, "record must be a mapping",
            )
        request_kind = self._record_field(record, "request_kind")
        if request_kind != "dispatch":
            raise HarnessCompositionError(
                UNSUPPORTED_REQUEST_KIND, str(request_kind),
            )
        payload: dict[str, Any] = {
            "v": 1,
            "harness_attempt_id": self._record_uuid(record, "harness_attempt_id"),
            "effect_id": self._record_uuid(record, "effect_id", nonzero=True),
            "request_kind": request_kind,
            "fiber_id": self._record_uuid(record, "fiber_id"),
            "episode_id": self._record_uuid(record, "episode_id"),
            "episode_epoch": self._record_uint(record, "episode_epoch", minimum=1),
            "attempt": self._record_uint(record, "attempt", minimum=1),
            "fence": self._record_uint(record, "fence", minimum=0),
            "binding_digest": self._record_digest(record, "binding_digest"),
            "request_digest": self._record_digest(record, "request_digest"),
            "input_digest": self._record_digest(record, "input_digest"),
        }
        if payload["fence"] > payload["attempt"]:
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD, "fence must not exceed attempt",
            )
        if (record.get("external_execution_id") is not None
                or record.get("external_obligation_id") is not None):
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD,
                "external execution fields are forbidden for the s1_wasm profile",
            )
        run_id = record.get("run_id")
        driving_generation = record.get("driving_generation")
        if driving_generation is None and record.get("generation") is not None:
            driving_generation = record.get("generation")
        if (run_id is None) != (driving_generation is None):
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD,
                "run_id and driving_generation must appear together",
            )
        if run_id is not None:
            payload["run_id"] = _validate_uuid(
                run_id, INVALID_RECORD_FIELD, "run_id",
            )
            payload["driving_generation"] = _validate_uint(
                driving_generation, INVALID_RECORD_FIELD, "driving_generation",
            )
        payload["build_id"] = _validate_uuid(
            self._resolve_required(record, "build_id"),
            INVALID_RECORD_FIELD,
            "build_id",
        )
        pin_id = self._resolve_optional(record, "pin_id")
        if pin_id is not None:
            payload["pin_id"] = _validate_uuid(
                pin_id, INVALID_RECORD_FIELD, "pin_id",
            )
        return payload

    def _prepared_payload(self, record: Mapping[str, Any]) -> dict[str, Any]:
        payload = self._common_payload(record)
        profile = self._resolve_required(record, "profile")
        if profile == "s3_process":
            raise HarnessCompositionError(
                UNSUPPORTED_PROFILE, "s3_process is not admitted in H2a",
            )
        if profile != "s1_wasm":
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD, "profile must be s1_wasm",
            )
        logical_artifact_id = _validate_uuid(
            self._resolve_required(record, "logical_artifact_id"),
            INVALID_RECORD_FIELD,
            "logical_artifact_id",
        )
        abi_version = self._resolve_required(record, "abi_version")
        if abi_version != hp.S1_ABI_VERSION:
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD, "abi_version must be the S1 ABI",
            )
        payload.update({
            "profile": profile,
            "logical_artifact_id": logical_artifact_id,
            "abi_version": abi_version,
            "contract_digest": self._prepared["contract_digest"],
            "descriptor_digest": self._prepared["descriptor_digest"],
            "budget_digest": self._prepared["budget_digest"],
            "state_revision": self._prepared["state_revision"],
        })
        state_digest = self._resolve_prepared_optional(record, "state_digest")
        if state_digest is not None:
            payload["state_digest"] = _validate_digest(
                state_digest, INVALID_RECORD_FIELD, "state_digest",
            )
        supersedes = self._resolve_prepared_optional(record, "supersedes_attempt_id")
        if supersedes is not None:
            payload["supersedes_attempt_id"] = _validate_uuid(
                supersedes, INVALID_RECORD_FIELD, "supersedes_attempt_id",
            )
        return payload

    def _dispatched_payload(self, record: Mapping[str, Any]) -> dict[str, Any]:
        payload = self._common_payload(record)
        execution_lane = self._resolve_required(record, "execution_lane")
        if execution_lane not in EXECUTION_LANES:
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD, "execution_lane must be g5 or v25",
            )
        payload["execution_lane"] = execution_lane
        boundary_digest = self._resolve_optional(record, "boundary_digest")
        if boundary_digest is not None:
            if execution_lane != "v25":
                raise HarnessCompositionError(
                    INVALID_PAYLOAD_FIELD,
                    "boundary_digest is only allowed for the v25 execution lane",
                )
            payload["boundary_digest"] = _validate_digest(
                boundary_digest, INVALID_RECORD_FIELD, "boundary_digest",
            )
        return payload

    def _settled_payload(self, record: Mapping[str, Any]) -> dict[str, Any]:
        payload = self._common_payload(record)
        outcome = self._record_field(record, "outcome")
        if outcome not in SETTLEMENT_OUTCOMES:
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD, "outcome is not a closed settlement outcome",
            )
        audit_only = record.get("audit_only")
        if audit_only is None:
            raise HarnessCompositionError(MISSING_RECORD_FIELD, "audit_only")
        if type(audit_only) is not bool:
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD, "audit_only must be a boolean",
            )
        payload["outcome"] = outcome
        payload["audit_only"] = audit_only
        output_digest = record.get("output_digest")
        reason_code = record.get("reason_code")
        if outcome == "succeeded":
            if output_digest is None:
                raise HarnessCompositionError(MISSING_RECORD_FIELD, "output_digest")
            payload["output_digest"] = _validate_digest(
                output_digest, INVALID_RECORD_FIELD, "output_digest",
            )
            if reason_code is not None:
                payload["reason_code"] = self._reason_code(reason_code, "reason_code")
        else:
            if output_digest is not None:
                raise HarnessCompositionError(
                    INVALID_PAYLOAD_FIELD,
                    "output_digest is forbidden for a non-succeeded outcome",
                )
            if reason_code is None:
                raise HarnessCompositionError(MISSING_RECORD_FIELD, "reason_code")
            payload["reason_code"] = self._reason_code(reason_code, "reason_code")
        step_execution_id = record.get("step_execution_id")
        if step_execution_id is not None:
            payload["step_execution_id"] = _validate_uuid(
                step_execution_id, INVALID_RECORD_FIELD, "step_execution_id",
            )
        response_digest = record.get("response_digest")
        if response_digest is not None:
            payload["response_digest"] = _validate_digest(
                response_digest, INVALID_RECORD_FIELD, "response_digest",
            )
        receipt_digest = self._resolve_optional(record, "receipt_digest")
        if receipt_digest is not None:
            payload["receipt_digest"] = _validate_digest(
                receipt_digest, INVALID_RECORD_FIELD, "receipt_digest",
            )
        state_revision_after = self._resolve_optional(record, "state_revision_after")
        state_digest_after = self._resolve_optional(record, "state_digest_after")
        if (state_revision_after is None) != (state_digest_after is None):
            raise HarnessCompositionError(
                INVALID_PAYLOAD_FIELD,
                "state_revision_after and state_digest_after must appear together",
            )
        if state_revision_after is not None:
            if outcome != "succeeded" or audit_only is not False:
                raise HarnessCompositionError(
                    INVALID_PAYLOAD_FIELD,
                    "state writeback is only allowed for succeeded non-audit settlement",
                )
            payload["state_revision_after"] = _validate_uint(
                state_revision_after, INVALID_RECORD_FIELD, "state_revision_after",
            )
            payload["state_digest_after"] = _validate_digest(
                state_digest_after, INVALID_RECORD_FIELD, "state_digest_after",
            )
        return payload

    def _unknown_payload(self, record: Mapping[str, Any]) -> dict[str, Any]:
        payload = self._common_payload(record)
        reason_code = record.get("reason_code")
        if reason_code is None:
            raise HarnessCompositionError(MISSING_RECORD_FIELD, "reason_code")
        payload["reason_code"] = self._reason_code(reason_code, "reason_code")
        payload["debt_id"] = _validate_uuid(
            self._resolve_required(record, "debt_id"),
            INVALID_RECORD_FIELD,
            "debt_id",
        )
        debt_kind = self._resolve_required(record, "debt_kind")
        if debt_kind not in DEBT_KINDS:
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD, "debt_kind is not a closed debt kind",
            )
        payload["debt_kind"] = debt_kind
        step_execution_id = record.get("step_execution_id")
        if step_execution_id is not None:
            payload["step_execution_id"] = _validate_uuid(
                step_execution_id, INVALID_RECORD_FIELD, "step_execution_id",
            )
        evidence_digest = self._resolve_optional(record, "evidence_digest")
        if evidence_digest is not None:
            payload["evidence_digest"] = _validate_digest(
                evidence_digest, INVALID_RECORD_FIELD, "evidence_digest",
            )
        return payload

    def payload_for(self, event_kind: str, record: Mapping[str, Any]) -> dict[str, Any]:
        """Build and validate the event payload for one event kind."""

        if event_kind == PREPARED_EVENT:
            return self._prepared_payload(record)
        if event_kind == DISPATCHED_EVENT:
            return self._dispatched_payload(record)
        if event_kind == SETTLED_EVENT:
            return self._settled_payload(record)
        if event_kind == UNKNOWN_EVENT:
            return self._unknown_payload(record)
        raise HarnessCompositionError(UNSUPPORTED_EVENT_KIND, str(event_kind))

    # -- ordering and request encoding -----------------------------------

    def _ordered_event_kinds(
        self,
        record: Mapping[str, Any],
        include_prepared: bool,
    ) -> tuple[str, ...]:
        if not isinstance(record, Mapping):
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD, "record must be a mapping",
            )
        raw = record.get("event_kinds")
        if raw is None:
            raise HarnessCompositionError(MISSING_RECORD_FIELD, "event_kinds")
        if not isinstance(raw, (tuple, list)):
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD, "event_kinds must be a tuple or list",
            )
        kinds = list(raw)
        if not kinds:
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD, "event_kinds must not be empty",
            )
        for kind in kinds:
            if type(kind) is not str or kind not in SUPPORTED_EVENT_KINDS:
                raise HarnessCompositionError(UNSUPPORTED_EVENT_KIND, str(kind))
        if len(set(kinds)) != len(kinds):
            raise HarnessCompositionError(
                INVALID_EVENT_ORDER, "event_kinds contains a duplicate kind",
            )
        ranks = [EVENT_RANK[kind] for kind in kinds]
        if ranks != sorted(ranks):
            raise HarnessCompositionError(
                INVALID_EVENT_ORDER,
                "event_kinds must follow prepared -> dispatched -> settled/unknown",
            )
        if sum(1 for kind in kinds if kind in TERMINAL_EVENT_KINDS) > 1:
            raise HarnessCompositionError(
                INVALID_EVENT_ORDER, "at most one terminal event kind is allowed",
            )
        if include_prepared and PREPARED_EVENT not in kinds:
            kinds = [PREPARED_EVENT] + kinds
        return tuple(kinds)

    def events(
        self,
        record: Mapping[str, Any],
        *,
        include_prepared: bool | None = None,
        start_entity_seq: int | None = None,
    ) -> tuple[tuple[str, int, dict[str, Any]], ...]:
        """Return ``(event_kind, expected_entity_seq, payload)`` triples."""

        if include_prepared is None:
            include_prepared = self.include_prepared
        if type(include_prepared) is not bool:
            raise HarnessCompositionError(
                INVALID_PREPARED_FIELD, "include_prepared must be a boolean",
            )
        kinds = self._ordered_event_kinds(record, include_prepared)
        start = start_entity_seq if start_entity_seq is not None else self.start_entity_seq
        if start is None:
            start = 0 if kinds[0] == PREPARED_EVENT else 1
        start = _validate_uint(start, INVALID_RECORD_FIELD, "start_entity_seq")
        result: list[tuple[str, int, dict[str, Any]]] = []
        for offset, kind in enumerate(kinds):
            expected = start + offset
            if expected > hp.UINT53_MAX:
                raise HarnessCompositionError(
                    INVALID_RECORD_FIELD, "expected_entity_seq exceeds Uint53",
                )
            result.append((kind, expected, self.payload_for(kind, record)))
        return tuple(result)

    @staticmethod
    def _encode_request(
        event_kind: str,
        expected_entity_seq: int,
        payload: Mapping[str, Any],
    ) -> bytes:
        try:
            payload_bytes = canonical_json_bytes(payload)
        except Exception as exc:  # noqa: BLE001 - mapping must stay canonical
            raise HarnessCompositionError(
                INVALID_PAYLOAD_FIELD, f"payload is not canonical JSON: {exc}",
            ) from exc
        if len(payload_bytes) > MAX_EVENT_PAYLOAD_BYTES:
            raise HarnessCompositionError(
                PAYLOAD_TOO_LARGE,
                f"event payload exceeds {MAX_EVENT_PAYLOAD_BYTES} bytes",
            )
        request = {
            "v": 1,
            "operation": EVENT_APPEND_OPERATION,
            "effect_id": payload["effect_id"],
            "harness_attempt_id": payload["harness_attempt_id"],
            "expected_entity_seq": expected_entity_seq,
            "event_kind": event_kind,
            "payload": dict(payload),
            "binding_digest": payload["binding_digest"],
        }
        try:
            return canonical_json_bytes(request)
        except Exception as exc:  # noqa: BLE001 - mapping must stay canonical
            raise HarnessCompositionError(
                INVALID_RECORD_FIELD, f"request is not canonical JSON: {exc}",
            ) from exc

    def request_for_event(
        self,
        event_kind: str,
        record: Mapping[str, Any],
        *,
        expected_entity_seq: int,
    ) -> bytes:
        """Encode one event kind at an explicit expected entity sequence."""

        expected = _validate_uint(
            expected_entity_seq, INVALID_RECORD_FIELD, "expected_entity_seq",
        )
        payload = self.payload_for(event_kind, record)
        return self._encode_request(event_kind, expected, payload)

    def prepared_request(
        self,
        record: Mapping[str, Any],
        *,
        expected_entity_seq: int = 0,
    ) -> bytes:
        """Encode the ``harness.prepared`` request for an attempt record."""

        return self.request_for_event(
            PREPARED_EVENT, record, expected_entity_seq=expected_entity_seq,
        )

    def requests(
        self,
        record: Mapping[str, Any],
        *,
        include_prepared: bool | None = None,
        start_entity_seq: int | None = None,
    ) -> tuple[bytes, ...]:
        """Return canonical append request bytes in event order."""

        return tuple(
            self._encode_request(kind, expected, payload)
            for kind, expected, payload in self.events(
                record,
                include_prepared=include_prepared,
                start_entity_seq=start_entity_seq,
            )
        )

    def __call__(self, record: Mapping[str, Any]) -> tuple[bytes, ...]:
        return self.requests(record)

    record = requests


__all__ = [
    "DISPATCH_OP",
    "EVENT_APPEND_OPERATION",
    "PREPARED_EVENT",
    "DISPATCHED_EVENT",
    "SETTLED_EVENT",
    "UNKNOWN_EVENT",
    "SUPPORTED_EVENT_KINDS",
    "TERMINAL_EVENT_KINDS",
    "EXECUTION_LANES",
    "SETTLEMENT_OUTCOMES",
    "DEBT_KINDS",
    "EVENT_REASON_CODES",
    "MAX_EVENT_PAYLOAD_BYTES",
    "MANAGED_CONTEXT_FIELDS",
    "INVALID_STEP",
    "MISSING_TOKEN_FIELD",
    "INVALID_TOKEN_FIELD",
    "MISSING_CLAIM_FIELD",
    "INVALID_CLAIM_FIELD",
    "RUN_GENERATION_PAIR",
    "INVALID_CONTEXT",
    "MISSING_INPUT_FIELD",
    "INVALID_INPUT_FIELD",
    "INVALID_ENCODER",
    "INPUT_ENCODER_FAILED",
    "INVALID_ENCODER_OUTPUT",
    "INPUT_TOO_LARGE",
    "INVALID_RUN_ID",
    "RUN_ID_MISMATCH",
    "MISSING_PREPARED_FIELD",
    "INVALID_PREPARED_FIELD",
    "MISSING_RECORD_FIELD",
    "INVALID_RECORD_FIELD",
    "RECORD_CONFLICT",
    "UNSUPPORTED_PROFILE",
    "UNSUPPORTED_REQUEST_KIND",
    "UNSUPPORTED_EVENT_KIND",
    "MISSING_PAYLOAD_FIELD",
    "INVALID_PAYLOAD_FIELD",
    "PAYLOAD_TOO_LARGE",
    "INVALID_EVENT_ORDER",
    "HarnessCompositionError",
    "DriverStepLike",
    "canonical_json_input_encoder",
    "HarnessDispatchAdapter",
    "HarnessAttemptRecorder",
]
