"""Standalone V27 N5 provider contract frozen-type gate.

This gate uses only in-memory value fixtures.  It opens no database connection
and no network socket; both are actively tripwired while the checks run.
"""
from __future__ import annotations

import contextlib
import copy
import dataclasses
import hashlib
import json
import pickle
import socket
import sys
import urllib.request
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v27.providers.gateway import (  # noqa: E402
    INTERNAL_PROVIDER_REJECTION_CODES,
    INTERNAL_TO_PUBLIC_ERROR,
    RUNTIME_PROFILES,
    CloseReceipt,
    LegacyProviderProfile,
    ProviderContractRejection,
    ProviderGatewayAdmission,
    negotiate_provider_contract,
    normalize_close_receipt,
    normalize_provider_gateway,
    public_error_for_internal,
)
from v27.providers.base import (  # noqa: E402
    ADMISSION_BUDGET_ENFORCEMENT_MODES,
    BUDGET_ENFORCEMENT_MODES,
    CAPABILITY_KINDS,
    PROVIDER_HANDLE_AUDIENCE_SCHEMA_VERSION,
    PROVIDER_LIFECYCLE_STEPS,
    SECRET_POLICIES,
    CapabilityHandle,
    DispatchAdmission,
    DispatchIdentity,
    GatewayContext,
    GatewayDispatch,
    ProviderBudget,
    ProviderCapabilities,
    ProviderContract,
    ProviderOwner,
    SecretHandle,
    expected_capability_audience_digest,
    expected_secret_audience_digest,
    issue_capability_handle,
    issue_secret_handle,
    validate_dispatch_context,
    validate_handle_binding,
)
from v27.runtime.incarnation import IncarnationRegistration  # noqa: E402
from v27.runtime.provider_context import (  # noqa: E402
    DIRECT_SECRET_CATALOG_KEYS,
    GatewayContextFactory,
    empty_provider_budget_view,
)
from v27.session.models import CONTRACT_VERSION, ERROR_CODES, canonical_json_bytes  # noqa: E402

CASES = 0


def check(condition: bool, message: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(message)


def raises(exc_type: type[BaseException], fn) -> bool:
    try:
        fn()
    except exc_type:
        return True
    except Exception:
        return False
    return False


def raises_value(fn, text: str) -> bool:
    try:
        fn()
    except ValueError as exc:
        return text in str(exc)
    except Exception:
        return False
    return False



def rejection_code(fn) -> str:
    try:
        fn()
    except ProviderContractRejection as exc:
        return exc.code
    return "no_rejection"


def unchecked_contract(contract, **overrides):
    """Return a ProviderContract-shaped object without rerunning value invariants.

    This is negative-fixture construction only: it lets negotiation validate the
    fail-closed version/schema matrix that the frozen constructor normally
    rejects even earlier.
    """
    raw = object.__new__(ProviderContract)
    for field in dataclasses.fields(ProviderContract):
        object.__setattr__(raw, field.name, overrides.get(field.name, getattr(contract, field.name)))
    return raw


def validate_pc_matrix_shape(matrix):
    check(matrix["schema_version"] == "v27-pc-negative-matrix/v1", "pc matrix schema")
    entries = matrix["entries"]
    expected_ids = tuple(f"PC-N{index:02d}" for index in range(1, 43))
    check(tuple(entries) == expected_ids, "pc matrix must contain PC-N01..N42 exactly once")
    gate_names = set(matrix["gate_names"])
    check(gate_names == {"provider_contracts", "advanced_contracts", "vertical_slice", "runtime_recovery"},
          "pc matrix gate closed set")
    for pc_id, row in entries.items():
        check(row["gates"] and set(row["gates"]) <= gate_names, pc_id + " has no executable gate")
        for field in ("negative", "expected", "positive_evidence"):
            check(isinstance(row[field], str) and row[field] and "not_run" not in row[field].lower(),
                  pc_id + " has unexplained evidence text")


@contextlib.contextmanager
def network_tripwire():
    original_socket = socket.socket
    original_create_connection = socket.create_connection
    original_urlopen = urllib.request.urlopen

    def blocked(*args, **kwargs):
        raise RuntimeError("network access blocked by provider contract tripwire")

    socket.socket = blocked  # type: ignore[assignment]
    socket.create_connection = blocked  # type: ignore[assignment]
    urllib.request.urlopen = blocked  # type: ignore[assignment]
    try:
        yield
    finally:
        socket.socket = original_socket
        socket.create_connection = original_create_connection
        urllib.request.urlopen = original_urlopen


class NoDatabaseImports:
    forbidden = {"psycopg", "psycopg2", "pgembed", "duckdb"}

    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".", 1)[0] in self.forbidden:
            raise RuntimeError(f"database import blocked by provider contract tripwire: {fullname}")
        return None


@contextlib.contextmanager
def database_import_tripwire():
    guard = NoDatabaseImports()
    sys.meta_path.insert(0, guard)
    try:
        yield guard
    finally:
        sys.meta_path.remove(guard)


def load_vectors():
    return json.loads((HERE / "vectors" / "provider_contract_golden.json").read_text(encoding="utf-8"))


def make_capabilities(row):
    return ProviderCapabilities(**row)


def make_contract(row):
    payload = dict(row)
    payload.pop("digest")
    payload["capabilities"] = make_capabilities(payload["capabilities"])
    payload["lifecycle"] = tuple(payload["lifecycle"])
    return ProviderContract(**payload)


def make_budget(row):
    payload = dict(row)
    payload.pop("digest", None)
    return ProviderBudget(**payload)


def make_identity(row):
    return DispatchIdentity(**row)


def make_capability_handle(row):
    return issue_capability_handle(**row)


def make_secret_handle(row):
    return issue_secret_handle(**row)


def reissue_capability_handle(handle, **overrides):
    row = dataclasses.asdict(handle)
    row.update(overrides)
    return issue_capability_handle(**row)


def reissue_secret_handle(handle, **overrides):
    row = dataclasses.asdict(handle)
    row.update(overrides)
    return issue_secret_handle(**row)


def make_context(vectors):
    row = dict(vectors["context"])
    row.pop("digest")
    row.pop("same_process_only")
    row.pop("serializable")
    row["identity"] = make_identity(row["identity"])
    row["budget"] = make_budget(row["budget"])
    row["capabilities"] = tuple(
        issue_capability_handle(
            handle_id=handle_id,
            kind=vectors["handles"]["capability"]["kind"],
            principal_ref=row["principal_ref"],
            session_id=row["session_id"],
            run_id=row["run_id"],
            binding_generation=row["binding_generation"],
            effect_id=row["identity"].effect_id,
            attempt_id=row["identity"].attempt_id,
            incarnation_id=row["incarnation_id"],
            audience_digest=vectors["handles"]["capability"]["audience_digest"],
            expires_at_ms=vectors["handles"]["capability"]["expires_at_ms"],
            budget_digest=row["budget_digest"],
        )
        for handle_id in row["capabilities"]
    )
    row["secrets"] = tuple(
        issue_secret_handle(
            handle_id=handle_id,
            secret_ref_digest=vectors["handles"]["secret"]["secret_ref_digest"],
            audience_digest=vectors["handles"]["secret"]["audience_digest"],
            principal_ref=row["principal_ref"],
            session_id=row["session_id"],
            run_id=row["run_id"],
            binding_generation=row["binding_generation"],
            effect_id=row["identity"].effect_id,
            attempt_id=row["identity"].attempt_id,
            incarnation_id=row["incarnation_id"],
            expires_at_ms=vectors["handles"]["secret"]["expires_at_ms"],
        )
        for handle_id in row["secrets"]
    )
    return GatewayContext(**row)


def make_admission(vectors):
    row = dict(vectors["admission"])
    row.pop("digest")
    row["budget_view"] = make_budget(row["budget_view"])
    return DispatchAdmission(**row)


def mapping_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key).lower()
            yield from mapping_keys(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from mapping_keys(item)


def run_checks() -> None:
    vectors = load_vectors()
    check(vectors["schema_version"] == "v27-provider-contract-n5-golden-v1", "provider contract vector format")
    validate_pc_matrix_shape(vectors["pc_negative_matrix"])

    api_sha = hashlib.sha256((HERE / "vectors" / "api_cursor_golden.json").read_bytes()).hexdigest()
    check(api_sha == vectors["public_api_freeze"]["api_cursor_golden_sha256"], "public api cursor golden sha unchanged")
    check(CONTRACT_VERSION == vectors["public_api_freeze"]["contract_version"] == 1, "public contract version unchanged")

    closed = vectors["closed_sets"]
    check(sorted(CAPABILITY_KINDS) == closed["capability_kinds"], "capability kind closed set")
    check(sorted(PROVIDER_LIFECYCLE_STEPS) == closed["provider_lifecycle_steps"], "provider lifecycle closed set")
    check(sorted(SECRET_POLICIES) == closed["secret_policies"], "secret policy closed set")
    check(sorted(BUDGET_ENFORCEMENT_MODES) == closed["budget_enforcement_modes"], "budget enforcement closed set")
    check(sorted(ADMISSION_BUDGET_ENFORCEMENT_MODES) == closed["admission_budget_enforcement_modes"], "admission budget enforcement closed set")
    check(ADMISSION_BUDGET_ENFORCEMENT_MODES == frozenset({"advisory", "none"}), "N5 admission budget enforcement advisory only")

    contract = make_contract(vectors["contract"])
    budget = make_budget(vectors["budget"])
    identity = make_identity(vectors["identity"])
    capability = make_capability_handle(vectors["handles"]["capability"])
    secret = make_secret_handle(vectors["handles"]["secret"])
    context = make_context(vectors)
    admission = make_admission(vectors)

    check(contract.to_mapping() == {key: value for key, value in vectors["contract"].items() if key != "digest"}, "contract mapping exact")
    check(contract.digest == vectors["contract"]["digest"], "contract digest exact")
    check(budget.to_mapping() == {key: value for key, value in vectors["budget"].items() if key != "digest"}, "budget mapping exact")
    check(budget.digest == vectors["budget"]["digest"], "budget digest exact")
    check(identity.to_mapping() == vectors["identity"], "identity mapping exact")
    check(context.to_mapping() == {key: value for key, value in vectors["context"].items() if key != "digest"}, "context mapping exact")
    check(context.digest == vectors["context"]["digest"], "context digest exact")
    check(admission.to_mapping() == {key: value for key, value in vectors["admission"].items() if key != "digest"}, "admission mapping exact")
    check(admission.digest == vectors["admission"]["digest"], "admission digest exact")
    canonical_json_bytes(context.to_mapping())
    canonical_json_bytes(admission.to_mapping())

    capability_audience = expected_capability_audience_digest(contract.digest, "model")
    secret_audience = expected_secret_audience_digest(contract.digest)
    audience_rows = vectors["handle_audience"]
    check(audience_rows["schema_version"] == PROVIDER_HANDLE_AUDIENCE_SCHEMA_VERSION, "handle audience schema mismatch")
    check(capability_audience == audience_rows["capability"]["digest"] == vectors["handles"]["capability"]["audience_digest"], "capability audience digest not bound to contract/kind")
    check(secret_audience == audience_rows["secret"]["digest"] == vectors["handles"]["secret"]["audience_digest"], "secret audience digest not bound to contract")
    check({key: value for key, value in audience_rows["capability"].items() if key != "digest"} == {
        "schema_version": PROVIDER_HANDLE_AUDIENCE_SCHEMA_VERSION,
        "handle_class": "capability",
        "contract_digest": contract.digest,
        "kind": "model",
    }, "capability audience preimage mismatch")
    check({key: value for key, value in audience_rows["secret"].items() if key != "digest"} == {
        "schema_version": PROVIDER_HANDLE_AUDIENCE_SCHEMA_VERSION,
        "handle_class": "secret",
        "contract_digest": contract.digest,
    }, "secret audience preimage mismatch")
    check(sorted(DIRECT_SECRET_CATALOG_KEYS) == vectors["catalog_direct_secret_denylist"], "catalog direct-secret denylist mismatch")

    check(raises(dataclasses.FrozenInstanceError, lambda: setattr(contract, "contract_version", 2)), "contract frozen")
    check(raises(dataclasses.FrozenInstanceError, lambda: setattr(budget, "wall_ms", 1)), "budget frozen")
    check(raises(dataclasses.FrozenInstanceError, lambda: setattr(context, "attempt_sequence", 1)), "context frozen")
    check(raises(dataclasses.FrozenInstanceError, lambda: setattr(capability, "kind", "tool")), "capability handle frozen")
    check(copy.copy(context) is context and copy.deepcopy(context) is context, "immutable context copies remain the same authority object")
    check(copy.copy(capability) is capability and copy.deepcopy(capability) is capability, "immutable capability copies remain the same authority object")
    check(copy.copy(secret) is secret and copy.deepcopy(secret) is secret, "immutable secret handle copies remain the same authority object")

    check(raises_value(lambda: ProviderCapabilities(model=1), "capability model"), "capability bool type confusion rejected")
    check(raises_value(lambda: dataclasses.replace(contract, contract_version=True), "version"), "contract bool version rejected")
    for bad in (0, 2, -1, "1", None):
        check(raises_value(lambda bad=bad: dataclasses.replace(contract, contract_version=bad), "version"), f"contract version {bad!r} rejected")
    check(raises_value(lambda: dataclasses.replace(contract, schema_version="other"), "schema"), "contract schema mismatch rejected")
    check(raises_value(lambda: dataclasses.replace(contract, context_schema="other"), "context schema"), "context schema mismatch rejected")
    check(raises_value(lambda: dataclasses.replace(contract, budget_schema="other"), "budget schema"), "budget schema mismatch rejected")
    check(raises_value(lambda: dataclasses.replace(contract, lifecycle=("start", "send", "warp")), "lifecycle"), "unknown lifecycle rejected")
    check(raises_value(lambda: dataclasses.replace(contract, lifecycle=("start", "start")), "lifecycle"), "duplicate lifecycle rejected")
    check(raises_value(lambda: dataclasses.replace(contract, lifecycle="send"), "lifecycle"), "string lifecycle type confusion rejected")
    check(raises_value(lambda: dataclasses.replace(contract, conformance_only=True), "conformance"), "contract conformance mismatch rejected")
    check(raises_value(lambda: dataclasses.replace(contract, capabilities=dataclasses.replace(contract.capabilities, status=False)), "lifecycle consistency"), "capability/lifecycle mismatch rejected")

    class ContractOnlyLifecycleGateway:
        def __init__(self, contract_value):
            self._contract = contract_value
            self.start_count = 0
            self.send_count = 0

        def contract(self):
            return self._contract

        def start(self, *args, **kwargs):
            self.start_count += 1
            raise AssertionError("negative negotiation reached start")

        def send(self, *args, **kwargs):
            self.send_count += 1
            raise AssertionError("negative negotiation reached send")

    def check_negotiation_rejection(contract_value, expected, label, *, profile="production"):
        gateway = ContractOnlyLifecycleGateway(contract_value)
        check(rejection_code(lambda: normalize_provider_gateway(gateway, profile)) == expected,
              label + " negotiation rejection code mismatch")
        check((gateway.start_count, gateway.send_count) == (0, 0), label + " reached owner start/send")

    for bad in (0, 2, -1, "1", None):
        check_negotiation_rejection(
            unchecked_contract(contract, contract_version=bad),
            "contract_version_incompatible", f"PC-N02 version {bad!r}",
        )
    check_negotiation_rejection(
        unchecked_contract(contract, context_schema="other"),
        "context_schema_incompatible", "PC-N03 context schema",
    )
    check_negotiation_rejection(
        unchecked_contract(contract, budget_schema="other"),
        "budget_schema_incompatible", "PC-N03 budget schema",
    )
    inconsistent = unchecked_contract(
        contract, capabilities=dataclasses.replace(contract.capabilities, status=False),
    )
    check_negotiation_rejection(inconsistent, "lifecycle_inconsistent", "PC-N04 capability lifecycle bit")
    unknown_step = unchecked_contract(contract, lifecycle=("start", "send", "warp"))
    check_negotiation_rejection(unknown_step, "lifecycle_inconsistent", "PC-N04 unknown lifecycle step")
    check(raises_value(lambda: dataclasses.replace(contract, secret_policy="brokered"), "secret policy"), "unknown secret policy rejected")
    check(raises_value(lambda: dataclasses.replace(contract, budget_enforcement="sometimes"), "budget enforcement"), "unknown budget enforcement rejected")

    for field_name in ("wall_ms", "token_budget", "input_bytes", "output_bytes"):
        for bad in (True, 1.5, "1", 0, -1):
            check(raises_value(lambda field_name=field_name, bad=bad: dataclasses.replace(budget, **{field_name: bad}), field_name), f"budget {field_name} type/value {bad!r} rejected")
    for bad in (True, -1, 1.5, "1"):
        check(raises_value(lambda bad=bad: dataclasses.replace(budget, status_query_budget=bad), "status_query_budget"), "status query budget type confusion rejected")
        check(raises_value(lambda bad=bad: dataclasses.replace(budget, cleanup_ms=bad), "cleanup_ms"), "cleanup budget type confusion rejected")
    for bad in (0, 2, True, "1"):
        check(raises_value(lambda bad=bad: dataclasses.replace(budget, max_inflight=bad), "max_inflight"), "max_inflight must remain exactly one")
    for bad in (-1, 1, True, "0"):
        check(raises_value(lambda bad=bad: dataclasses.replace(budget, side_effect_retries=bad), "side_effect_retries"), "side effect retries must remain zero")
    changed_budget = dataclasses.replace(budget, wall_ms=budget.wall_ms + 1)
    check(changed_budget.digest != budget.digest, "budget digest changes with budget value")

    forbidden_context_keys = {
        "payload", "input", "messages", "tool_result", "provider_response",
        "authorization", "api_key", "dsn", "private_key", "secret_material",
        "password", "bearer_token",
    }
    context_keys = set(mapping_keys(context.to_mapping()))
    check(not (forbidden_context_keys & context_keys), "context mapping exposes no payload or direct secret surface")
    check(context.same_process_only is True, "context same-process marker")
    check(context.serializable is False, "context non-serializable marker")
    check(capability.same_process_only is True and capability.serializable is False, "capability handle authority markers")
    check(secret.same_process_only is True and secret.serializable is False, "secret handle authority markers")
    check(raises(TypeError, lambda: pickle.dumps(context)), "context pickle reconstruction blocked")
    check(raises(TypeError, lambda: pickle.dumps(capability)), "capability pickle reconstruction blocked")
    check(raises(TypeError, lambda: pickle.dumps(secret)), "secret handle pickle reconstruction blocked")
    for forbidden in vectors["authority_surface"]["forbidden_handle_methods"]:
        check(not hasattr(capability, forbidden), f"capability handle has no {forbidden} surface")
        check(not hasattr(secret, forbidden), f"secret handle has no {forbidden} surface")

    dispatch = GatewayDispatch(identity, lambda: "fixture", context)
    check(validate_dispatch_context(dispatch) is True, "matching dispatch context validates")
    legacy_dispatch = GatewayDispatch(identity, lambda: "fixture")
    check(legacy_dispatch.context is None, "legacy positional dispatch remains contextless")
    check(raises_value(lambda: validate_dispatch_context(legacy_dispatch), "context_missing"), "missing v1 context rejected")
    mismatched_identity = dataclasses.replace(identity, attempt_id="attempt-other")
    mismatched_dispatch = GatewayDispatch(mismatched_identity, lambda: "fixture", context)
    check(raises_value(lambda: validate_dispatch_context(mismatched_dispatch), "context_identity_mismatch"), "context identity mismatch rejected")
    check(raises_value(lambda: GatewayDispatch(identity, lambda: None, object()), "dispatch context"), "wrong dispatch context type rejected")
    for bad_field, bad_value in (
        ("fence_digest", "0" * 63),
        ("catalog_digest", "A" * 64),
        ("budget_digest", "not-a-digest"),
        ("binding_generation", 0),
        ("registration_seq", True),
        ("attempt_sequence", 0),
    ):
        check(raises_value(lambda bad_field=bad_field, bad_value=bad_value: dataclasses.replace(context, **{bad_field: bad_value}), bad_field), f"context {bad_field} validation")

    capability_binding = {"now_ms": 9999, "expected_audience_digest": capability_audience}
    secret_binding = {"now_ms": 9999, "expected_audience_digest": secret_audience}
    check(validate_handle_binding(capability, context, **capability_binding) is True, "capability exact binding validates")
    check(validate_handle_binding(secret, context, **secret_binding) is True, "secret handle exact binding validates")
    check(raises_value(lambda: validate_handle_binding(capability, context, now_ms=9999), "capability_handle_invalid"), "capability without explicit expected audience rejected")
    check(raises_value(lambda: validate_handle_binding(capability, context, expected_audience_digest=capability_audience), "capability_handle_invalid"), "expiry-bearing capability without admission time rejected")
    check(raises_value(lambda: validate_handle_binding(capability, context, now_ms=10000, expected_audience_digest=capability_audience), "capability_handle_invalid"), "expired capability rejected")
    check(raises_value(lambda: validate_handle_binding(secret, context, now_ms=10000, expected_audience_digest=secret_audience), "secret_handle_invalid"), "expired secret handle rejected")

    wrong_audience = reissue_capability_handle(capability, audience_digest="0" * 64)
    check(raises_value(lambda: validate_handle_binding(wrong_audience, context, **capability_binding), "capability_handle_invalid"), "wrong-audience capability rejected")
    for field_name, bad_value in (
        ("principal_ref", "principal-other"),
        ("run_id", "run-other"),
        ("effect_id", "effect-other"),
        ("attempt_id", "attempt-other"),
        ("incarnation_id", "incarnation-other"),
    ):
        wrong_handle = reissue_capability_handle(capability, **{field_name: bad_value})
        check(raises_value(lambda wrong_handle=wrong_handle: validate_handle_binding(wrong_handle, context, **capability_binding), "capability_handle_invalid"), f"wrong-{field_name} capability rejected")
    wrong_incarnation = reissue_secret_handle(secret, incarnation_id="incarnation-other")
    check(raises_value(lambda: validate_handle_binding(wrong_incarnation, context, **secret_binding), "secret_handle_invalid"), "wrong-incarnation secret rejected")
    wrong_secret_audience = reissue_secret_handle(secret, audience_digest="0" * 64)
    check(raises_value(lambda: validate_handle_binding(wrong_secret_audience, context, **secret_binding), "secret_handle_invalid"), "wrong-audience secret rejected")
    wrong_budget = reissue_capability_handle(capability, budget_digest="0" * 64)
    check(raises_value(lambda: validate_handle_binding(wrong_budget, context, **capability_binding), "capability_handle_invalid"), "wrong-budget capability rejected")
    check(raises_value(lambda: validate_handle_binding(object(), context, **capability_binding), "capability_handle_invalid"), "wrong handle type rejected")
    check(raises_value(lambda: dataclasses.replace(capability, kind="http"), "capability kind"), "unknown capability kind rejected")
    check(raises_value(lambda: dataclasses.replace(capability, handle_id="0" * 63), "handle_id"), "capability handle digest shape rejected")
    check(raises_value(lambda: dataclasses.replace(secret, secret_ref_digest="x" * 64), "secret_ref_digest"), "secret reference digest shape rejected")

    reconstructed_capability = CapabilityHandle(**json.loads(json.dumps(dataclasses.asdict(capability))))
    reconstructed_secret = SecretHandle(**json.loads(json.dumps(dataclasses.asdict(secret))))
    check(reconstructed_capability == capability and reconstructed_secret == secret, "serialized fixture copies did not preserve handle fields")
    check(raises_value(lambda: validate_handle_binding(reconstructed_capability, context, **capability_binding), "handle_not_recoverable"), "serialized capability reconstruction recovered authority")
    check(raises_value(lambda: validate_handle_binding(reconstructed_secret, context, **secret_binding), "handle_not_recoverable"), "serialized secret reconstruction recovered authority")
    check(raises_value(lambda: dataclasses.replace(context, capabilities=(capability, capability)), "capability_handle_invalid"), "duplicate capability handle accepted in context")
    check(raises_value(lambda: dataclasses.replace(context, secrets=(secret, secret)), "secret_handle_invalid"), "duplicate secret handle accepted in context")

    check(admission.budget_enforcement == "advisory", "admission fixture advisory")
    check(raises_value(lambda: dataclasses.replace(admission, budget_enforcement="hard"), "admission budget enforcement"), "hard admission budget enforcement rejected in N5")
    check(raises_value(lambda: dataclasses.replace(admission, runtime_profile=""), "runtime_profile"), "missing runtime_profile rejected")
    check(raises_value(lambda: dataclasses.replace(admission, principal_ref=""), "principal_ref"), "missing principal rejected")
    check(raises_value(lambda: dataclasses.replace(admission, catalog_digest="0" * 63), "catalog_digest"), "malformed admission catalog digest rejected")
    none_admission = dataclasses.replace(admission, budget_view=None, budget_enforcement="none", budget_source="composition_none")
    check(none_admission.budget_view is None and none_admission.budget_enforcement == "none", "advisory budget absence represented without minting unlimited authority")

    legacy_owner = ProviderOwner("owner-legacy", {"generation": 1}, {"model": "fixture"})
    check(legacy_owner.contract_digest is None and legacy_owner.catalog_digest is None, "legacy owner additive metadata defaults")
    owner = ProviderOwner(
        "owner-v1",
        {"generation": 1},
        {"model": "fixture"},
        contract_digest=contract.digest,
        catalog_digest=vectors["digests"]["catalog"],
        incarnation_id=context.incarnation_id,
        fence_digest=vectors["digests"]["fence"],
    )
    check(owner.contract_digest == contract.digest and owner.fence_digest == vectors["digests"]["fence"], "owner digest metadata retained")
    check(raises_value(lambda: ProviderOwner("owner-bad", {}, {}, contract_digest="bad"), "contract_digest"), "owner malformed contract digest rejected")

    gateway_row = vectors["provider_gateway_admission"]
    check(sorted(RUNTIME_PROFILES) == gateway_row["runtime_profiles"], "runtime profile closed set mismatch")
    check(sorted(INTERNAL_PROVIDER_REJECTION_CODES) == gateway_row["internal_rejection_codes"], "internal rejection closed set mismatch")
    check(dict(sorted(INTERNAL_TO_PUBLIC_ERROR.items())) == gateway_row["internal_to_public_error"], "internal/public error mapping mismatch")
    for internal, public in INTERNAL_TO_PUBLIC_ERROR.items():
        check(public in ERROR_CODES, f"mapped public code missing for {internal}")
        check(public_error_for_internal(internal) == public, f"public mapping mismatch for {internal}")
    check("permission_denied" not in ERROR_CODES, "public error closed set gained forbidden permission code")
    check(raises(ValueError, lambda: public_error_for_internal("not-a-code")), "unknown internal rejection mapping accepted")

    outcomes = gateway_row["negotiation_outcomes"]
    check(negotiate_provider_contract("production", contract) is contract, "plain production contract rejected")
    check(rejection_code(lambda: negotiate_provider_contract("", contract)) == outcomes["missing_runtime_profile"], "missing runtime_profile not rejected")
    check(rejection_code(lambda: negotiate_provider_contract("production", None)) == outcomes["missing_contract"], "missing provider contract not rejected")
    conformance_capabilities = dataclasses.replace(contract.capabilities, conformance_only=True)
    conformance_contract = dataclasses.replace(contract, capabilities=conformance_capabilities, conformance_only=True)
    check(rejection_code(lambda: negotiate_provider_contract("production", conformance_contract)) == outcomes["production_conformance_only"], "production conformance-only contract accepted")
    check(negotiate_provider_contract("conformance", conformance_contract) is conformance_contract, "explicit conformance profile rejected")
    hard_contract = dataclasses.replace(contract, budget_enforcement="hard")
    check(rejection_code(lambda: negotiate_provider_contract("production", hard_contract)) == outcomes["production_hard_budget"], "unproven hard budget enforcement accepted")
    check(rejection_code(lambda: negotiate_provider_contract("production", contract, hard_budget_enforcement=True)) == outcomes["production_hard_budget"], "hard_budget_enforcement flag was decorative instead of fail-closed")

    class ContractOnlyGateway:
        def contract(self):
            return contract

    contract_only = ContractOnlyGateway()
    normalized_v1 = normalize_provider_gateway(contract_only, "production")
    check(normalized_v1.gateway is contract_only, "v1 normalization replaced rather than validated the gateway object")
    check(rejection_code(lambda: normalize_provider_gateway(contract_only, "production", hard_budget_enforcement=True)) == outcomes["production_hard_budget"], "normalization accepted unimplemented hard budget enforcement")
    handles_contract = dataclasses.replace(contract, secret_policy="handles_required")
    check(rejection_code(lambda: negotiate_provider_contract("production", handles_contract)) == outcomes["production_handles_required"], "production secret-handle requirement accepted without broker")

    class LegacyOnlyGateway:
        def __init__(self):
            self.send_calls = 0

        def capabilities(self):
            return ProviderCapabilities(model=True)

        def start(self, owner_key, fence, catalog):
            return ProviderOwner(owner_key, fence, catalog)

        def send(self, owner, dispatch):
            self.send_calls += 1
            return dispatch.operation()

    class CountingDriver:
        def __init__(self):
            self.step_calls = 0

        def step(self):
            self.step_calls += 1

    legacy_profile = LegacyProviderProfile(
        lifecycle=("start", "send", "close"),
        secret_policy="legacy_external",
        budget_enforcement="none",
        runtime_profile="compatibility",
        conformance_only=False,
    )
    legacy_driver = CountingDriver()
    rejected_legacy = LegacyOnlyGateway()
    check(rejection_code(lambda: normalize_provider_gateway(rejected_legacy, "production")) == outcomes["production_legacy_shim"], "unversioned production gateway accepted without explicit profile")
    check(legacy_driver.step_calls == 0 and rejected_legacy.send_calls == 0, "driver step or send reached after legacy negotiation failure")
    rejected_shim = LegacyOnlyGateway()
    check(rejection_code(lambda: normalize_provider_gateway(rejected_shim, "production", legacy_profile=legacy_profile)) == outcomes["production_legacy_shim"], "legacy shim silently enabled in production")
    check(legacy_driver.step_calls == 0 and rejected_shim.send_calls == 0, "driver step or send reached after legacy shim rejection")

    class UnknownCapabilityGateway(LegacyOnlyGateway):
        def capabilities(self):
            return object()

    unknown_capability = UnknownCapabilityGateway()
    check(rejection_code(lambda: normalize_provider_gateway(
        unknown_capability, "compatibility", legacy_profile=legacy_profile,
    )) == "capability_unknown", "PC-N05 unknown capability surface accepted")
    check(unknown_capability.send_calls == 0, "PC-N05 unknown capability reached send")
    normalized = normalize_provider_gateway(LegacyOnlyGateway(), "compatibility", legacy_profile=legacy_profile)
    check(normalized.legacy_shim is True and normalized.contract.secret_policy == "legacy_external", "explicit legacy compatibility profile rejected")
    alternate_profile = dataclasses.replace(legacy_profile, secret_policy="none_required")
    alternate = normalize_provider_gateway(LegacyOnlyGateway(), "compatibility", legacy_profile=alternate_profile)
    check(alternate.contract.digest != normalized.contract.digest, "legacy shim inferred security fields from boolean capabilities")
    legacy_gateway = normalized.gateway
    owner_legacy = legacy_gateway.start("owner-legacy-shim", {}, {})
    legacy_gateway.send(owner_legacy, GatewayDispatch(identity, lambda: "legacy-ok"))
    check(legacy_gateway._gateway.send_calls == 1, "legacy shim did not delegate contextless compatibility send")
    check(rejection_code(lambda: legacy_gateway.send(owner_legacy, GatewayDispatch(identity, lambda: None, context))) == "context_schema_incompatible", "legacy shim accepted v1 context")

    from v27.providers.v24_model import V24ModelGateway

    v24_model_gateway = V24ModelGateway()
    v24_model_contract = v24_model_gateway.contract()
    check(v24_model_contract.secret_policy == "legacy_external", "V24 model gateway no longer truthfully marks residual external key ownership")
    check(v24_model_contract.budget_enforcement == "none", "V24 model gateway overclaimed provider budget enforcement")
    check(v24_model_contract.conformance_only is False, "V24 model gateway mismarked as conformance-only")
    for forbidden in vectors["authority_surface"]["forbidden_handle_methods"]:
        check(not hasattr(v24_model_gateway, forbidden), f"V24 model gateway exposes legacy secret {forbidden} surface")

    check(rejection_code(lambda: GatewayContextFactory(runtime_profile="", contract_profile="provider_contract_v1")) == "contract_missing", "missing factory runtime_profile accepted")
    policy_factory = GatewayContextFactory(
        runtime_profile="production",
        contract_profile="provider_contract_v1",
        budget_policy=lambda principal, binding, catalog: budget,
        clock_ms=lambda: 9999,
    )
    binding = SimpleNamespace(session_id=context.session_id, current_run_id=context.run_id, binding_generation=1)
    catalog = {"model": "fixture", "temperature": 0}
    made_admission = policy_factory.create_admission(principal_ref=context.principal_ref, binding=binding, catalog=catalog)
    check(made_admission.catalog_digest == admission.catalog_digest, "admission catalog digest mismatch")
    check(made_admission.budget_view == budget and made_admission.budget_enforcement == "advisory", "advisory budget view not preserved")
    check(rejection_code(lambda: policy_factory.create_admission(principal_ref="", binding=binding, catalog=catalog)) == "contract_missing", "missing admission principal accepted")
    malformed_factory = GatewayContextFactory(
        runtime_profile="production", contract_profile="provider_contract_v1", budget_policy=lambda principal, binding, catalog: {"bad": True},
    )
    check(rejection_code(lambda: malformed_factory.create_admission(principal_ref=context.principal_ref, binding=binding, catalog=catalog)) == "budget_invalid", "malformed advisory budget accepted")
    none_factory = GatewayContextFactory(runtime_profile="production", contract_profile="provider_contract_v1")
    none_admission = none_factory.create_admission(principal_ref=context.principal_ref, binding=binding, catalog=catalog)
    check(none_admission.budget_view is None and none_admission.budget_enforcement == "none", "missing advisory budget became a hard/admission gate")
    empty_budget = empty_provider_budget_view()
    check(empty_budget.to_mapping() == {key: value for key, value in gateway_row["empty_budget"].items() if key != "digest"}, "empty budget view shape mismatch")
    check(empty_budget.digest == gateway_row["empty_budget"]["digest"], "empty budget view digest mismatch")

    catalog_policy_calls = []

    def counting_catalog_policy(principal, binding_value, catalog_value):
        catalog_policy_calls.append((principal, catalog_value))
        return budget

    catalog_factory = GatewayContextFactory(
        runtime_profile="production",
        contract_profile="provider_contract_v1",
        budget_policy=counting_catalog_policy,
        clock_ms=lambda: 9999,
    )

    class CountingCatalogGateway:
        def __init__(self):
            self.start_count = 0
            self.send_count = 0

        def start(self, owner_key, fence, catalog_value, *, context=None):
            self.start_count += 1
            return ProviderOwner(owner_key, fence, catalog_value)

        def send(self, owner, dispatch, *, context=None):
            self.send_count += 1
            return None

    counting_catalog_gateway = CountingCatalogGateway()

    def catalog_start_send(catalog_value):
        catalog_admission = catalog_factory.create_admission(
            principal_ref=context.principal_ref, binding=binding, catalog=catalog_value,
        )
        started = counting_catalog_gateway.start("owner-catalog-fixture", {}, catalog_value)
        counting_catalog_gateway.send(started, GatewayDispatch(identity, lambda: None, context), context=context)
        return catalog_admission

    catalog_start_send(catalog)
    check(counting_catalog_gateway.start_count == 1 and counting_catalog_gateway.send_count == 1, "valid catalog fixture did not reach controlled start/send")
    check(len(catalog_policy_calls) == 1, "valid catalog did not evaluate the advisory budget policy exactly once")
    catalog_counts = (counting_catalog_gateway.start_count, counting_catalog_gateway.send_count, len(catalog_policy_calls))
    direct_secret_catalogs = (
        ("api_key", {"api_key": "redacted"}),
        ("authorization", {"provider": {"Authorization": "redacted"}}),
        ("password", {"tools": [{"password": "redacted"}]}),
        ("secret", {"nested": {"secret": "redacted"}}),
        ("private_key", {"chain": [{"private_key": "redacted"}]}),
        ("dsn", {"connection": {"dsn": "redacted"}}),
        ("bearer_token", {"auth": {"bearer_token": "redacted"}}),
        ("camel_api_key", {"provider": {"apiKey": "redacted"}}),
    )
    for label, bad_catalog in direct_secret_catalogs:
        check(rejection_code(lambda bad_catalog=bad_catalog: catalog_start_send(bad_catalog)) == "catalog_secret_direct", f"catalog direct-secret key {label} accepted")
        check((counting_catalog_gateway.start_count, counting_catalog_gateway.send_count, len(catalog_policy_calls)) == catalog_counts, f"catalog direct-secret key {label} reached policy/start/send")

    registration = IncarnationRegistration(
        context.incarnation_id, "core", context.session_id, context.run_id, context.binding_generation, context.registration_seq,
    )
    made_context = policy_factory.create_context(
        admission=made_admission,
        binding=binding,
        registration=registration,
        identity=identity,
        attempt_sequence=context.attempt_sequence,
        fence={"fence": "fixture", "generation": 1},
        capabilities=context.capabilities,
        secrets=context.secrets,
        expected_contract_digest=contract.digest,
    )
    check(made_context.to_mapping() == context.to_mapping(), "context factory golden mapping mismatch")
    check(made_context.digest == context.digest, "context factory golden digest mismatch")

    def factory_context_with(**overrides):
        kwargs = dict(
            admission=made_admission,
            binding=binding,
            registration=registration,
            identity=identity,
            attempt_sequence=context.attempt_sequence,
            fence={"fence": "fixture", "generation": 1},
            capabilities=context.capabilities,
            secrets=context.secrets,
            expected_contract_digest=contract.digest,
        )
        kwargs.update(overrides)
        return policy_factory.create_context(**kwargs)

    expired_capability = reissue_capability_handle(capability, expires_at_ms=9999)
    clockless_policy_factory = GatewayContextFactory(
        runtime_profile="production",
        contract_profile="provider_contract_v1",
        budget_policy=lambda principal, binding, catalog: budget,
    )
    check(rejection_code(lambda: clockless_policy_factory.create_context(
        admission=made_admission,
        binding=binding,
        registration=registration,
        identity=identity,
        attempt_sequence=context.attempt_sequence,
        fence={"fence": "fixture", "generation": 1},
        capabilities=context.capabilities,
        secrets=context.secrets,
        expected_contract_digest=contract.digest,
    )) == "capability_handle_invalid", "factory validated handles without an explicitly injected clock")
    check(rejection_code(lambda: factory_context_with(expected_contract_digest=None)) == "contract_missing", "factory accepted handles without an explicit contract audience")
    check(rejection_code(lambda: factory_context_with(expected_contract_digest="0" * 64)) == "capability_handle_invalid", "factory accepted handles for the wrong contract audience")
    check(rejection_code(lambda: factory_context_with(capabilities=(expired_capability,), secrets=())) == "capability_handle_invalid", "factory accepted an expired capability handle")
    check(rejection_code(lambda: factory_context_with(capabilities=(reconstructed_capability,), secrets=())) == "handle_not_recoverable", "factory rehydrated a serialized capability handle")
    check(rejection_code(lambda: factory_context_with(capabilities=(capability, capability), secrets=())) == "capability_handle_invalid", "factory accepted duplicate capability handles")
    none_context = none_factory.create_context(
        admission=none_admission, binding=binding, registration=registration,
        identity=identity, attempt_sequence=1, fence={"fence": "fixture", "generation": 1},
    )
    check(none_context.budget == empty_budget and none_context.budget_digest == empty_budget.digest, "none budget view not explicit")
    stale_registration = dataclasses.replace(registration, run_id="run-other")
    check(rejection_code(lambda: policy_factory.create_context(
        admission=made_admission, binding=binding, registration=stale_registration,
        identity=identity, attempt_sequence=1, fence={"fence": "fixture", "generation": 1},
    )) == "incarnation_mismatch", "stale registration accepted by context factory")
    wrong_identity = dataclasses.replace(identity, run_id="run-other")
    check(rejection_code(lambda: policy_factory.create_context(
        admission=made_admission, binding=binding, registration=registration,
        identity=wrong_identity, attempt_sequence=1, fence={"fence": "fixture", "generation": 1},
    )) == "context_identity_mismatch", "wrong run identity accepted by context factory")
    check(rejection_code(lambda: policy_factory.create_context(
        admission=made_admission, binding=binding, registration=registration,
        identity=identity, attempt_sequence=0, fence={"fence": "fixture", "generation": 1},
    )) == "attempt_mismatch", "invalid attempt sequence accepted by context factory")

    owner_contract = ProviderOwner(
        "owner-admission",
        {"fence": "fixture", "generation": 1},
        catalog,
        contract_digest=contract.digest,
        catalog_digest=made_admission.catalog_digest,
        incarnation_id=context.incarnation_id,
        fence_digest=made_context.fence_digest,
    )
    check(ProviderGatewayAdmission.validate_owner_start(owner_contract, contract, catalog_digest=made_admission.catalog_digest) is True, "valid owner start admission rejected")
    check(ProviderGatewayAdmission.validate_send(owner_contract, GatewayDispatch(identity, lambda: None, made_context), contract, now_ms=9999) is True, "valid send admission rejected")
    operation_calls = []

    def counted_operation():
        operation_calls.append("called")

    check(rejection_code(lambda: ProviderGatewayAdmission.validate_send(
        owner_contract, GatewayDispatch(identity, counted_operation), contract, now_ms=9999,
    )) == "context_missing", "PC-N08 send without context accepted")
    check(not operation_calls, "PC-N08 missing context reached provider operation")
    identity_bad_values = (
        ("attempt_id", "attempt-other"), ("effect_id", "effect-other"), ("run_id", "run-other"),
        ("scope_id", "scope-other"), ("task_id", "task-other"), ("kind", "tool"),
        ("driver_epoch", "epoch-other"), ("canonical_payload_digest", "1" * 64),
    )
    for field_name, bad_value in identity_bad_values:
        wrong_identity = dataclasses.replace(identity, **{field_name: bad_value})
        before_calls = len(operation_calls)
        check(rejection_code(lambda wrong_identity=wrong_identity: ProviderGatewayAdmission.validate_send(
            owner_contract, GatewayDispatch(wrong_identity, counted_operation, made_context), contract, now_ms=9999,
        )) == "context_identity_mismatch", f"PC-N09 {field_name} mismatch accepted")
        check(len(operation_calls) == before_calls, f"PC-N09 {field_name} mismatch reached operation")
    wrong_budget_context = dataclasses.replace(made_context, budget_digest="0" * 64)
    check(rejection_code(lambda: ProviderGatewayAdmission.validate_send(owner_contract, GatewayDispatch(identity, lambda: None, wrong_budget_context), contract)) == "budget_invalid", "budget digest mismatch accepted")
    stale_owner = dataclasses.replace(owner_contract, catalog_digest="0" * 64)
    check(rejection_code(lambda: ProviderGatewayAdmission.validate_send(stale_owner, GatewayDispatch(identity, lambda: None, made_context), contract)) == "incarnation_mismatch", "stale owner catalog digest accepted")
    for field_name in ("incarnation_id", "fence_digest"):
        bad_owner = dataclasses.replace(
            owner_contract,
            **{field_name: "stale-incarnation" if field_name == "incarnation_id" else "1" * 64},
        )
        check(rejection_code(lambda bad_owner=bad_owner: ProviderGatewayAdmission.validate_send(
            bad_owner, GatewayDispatch(identity, lambda: None, made_context), contract,
        )) == "incarnation_mismatch", f"PC-N10 stale owner {field_name} accepted")

    class AdmissionCountingGateway:
        def __init__(self):
            self.send_count = 0

        def send(self, owner, dispatch, *, context=None):
            self.send_count += 1
            return dispatch.operation()

    admission_counting_gateway = AdmissionCountingGateway()

    def context_with_handles(capabilities=(), secrets=()):
        return dataclasses.replace(made_context, capabilities=tuple(capabilities), secrets=tuple(secrets))

    def validate_then_send(context_value, *, now_ms=9999):
        dispatch = GatewayDispatch(identity, lambda: None, context_value)
        ProviderGatewayAdmission.validate_send(owner_contract, dispatch, contract, now_ms=now_ms)
        return admission_counting_gateway.send(owner_contract, dispatch, context=context_value)

    def check_zero_send(label, context_value, expected, *, now_ms=9999):
        before = admission_counting_gateway.send_count
        check(rejection_code(lambda: validate_then_send(context_value, now_ms=now_ms)) == expected, label + " accepted by admission")
        check(admission_counting_gateway.send_count == before, label + " reached gateway send")

    before_valid_send = admission_counting_gateway.send_count
    validate_then_send(made_context)
    check(admission_counting_gateway.send_count == before_valid_send + 1, "valid handle admission did not reach controlled send")
    check_zero_send("expiry-bearing handles without admission time", made_context, "capability_handle_invalid", now_ms=None)
    check_zero_send("expired handle", made_context, "capability_handle_invalid", now_ms=10000)

    wrong_binding_handles = (
        ("wrong audience", wrong_audience),
        ("wrong principal", reissue_capability_handle(capability, principal_ref="principal-other")),
        ("wrong run", reissue_capability_handle(capability, run_id="run-other")),
        ("wrong effect", reissue_capability_handle(capability, effect_id="effect-other")),
        ("wrong attempt", reissue_capability_handle(capability, attempt_id="attempt-other")),
        ("wrong incarnation", reissue_capability_handle(capability, incarnation_id="incarnation-other")),
    )
    for label, handle in wrong_binding_handles:
        check_zero_send(label, context_with_handles((handle,), ()), "capability_handle_invalid")

    widening_tool = reissue_capability_handle(
        capability,
        handle_id="b" * 64,
        kind="tool",
        audience_digest=expected_capability_audience_digest(contract.digest, "tool"),
    )
    check_zero_send("widening tool capability", context_with_handles((widening_tool,), ()), "capability_handle_invalid")
    check_zero_send("wrong secret audience", context_with_handles((), (wrong_secret_audience,)), "secret_handle_invalid")
    check_zero_send("wrong secret incarnation", context_with_handles((), (wrong_incarnation,)), "secret_handle_invalid")
    check_zero_send("serialized capability reconstruction", context_with_handles((reconstructed_capability,), ()), "handle_not_recoverable")
    check_zero_send("serialized secret reconstruction", context_with_handles((), (reconstructed_secret,)), "handle_not_recoverable")

    before_missing_contract = admission_counting_gateway.send_count
    check(rejection_code(lambda: ProviderGatewayAdmission.validate_send(
        owner_contract, GatewayDispatch(identity, lambda: None, made_context), None, now_ms=9999,
    )) == "contract_missing", "handles admitted without negotiated contract audience")
    check(admission_counting_gateway.send_count == before_missing_contract, "missing contract audience reached gateway send")

    close_receipt = CloseReceipt("closed", "complete")
    check(close_receipt.state == "closed" and CloseReceipt("close_failed", "unknown").state == "close_failed", "close receipt closed states wrong")
    check(raises(ValueError, lambda: CloseReceipt("closing")), "invalid close receipt state accepted")
    normalized_close = normalize_close_receipt(None, cleanup_state="unknown", residual_debt={"cleanup": "debt"})
    check(normalized_close.state == "closed" and normalized_close.cleanup_state == "unknown", "legacy none close did not normalize as closed without clearing cleanup")
    check(dict(normalized_close.residual_debt) == {"cleanup": "debt"}, "close normalization dropped cleanup debt")
    explicit_close = CloseReceipt("close_failed", "complete", {"close": "failed"})
    merged_close = normalize_close_receipt(
        explicit_close, cleanup_state="pending", residual_debt={"cleanup": "debt"},
    )
    check(merged_close.state == "close_failed" and merged_close.cleanup_state == "pending", "close failure state or cleanup state was overwritten")
    check(dict(merged_close.residual_debt) == {"cleanup": "debt", "close": "failed"}, "close failure did not retain both local debts")
    check(rejection_code(lambda: normalize_close_receipt("closed", cleanup_state="complete")) == "owner_state_invalid", "string close result accepted")

    source = (ROOT / "v27" / "providers" / "base.py").read_text(encoding="utf-8")
    init_source = (ROOT / "v27" / "providers" / "__init__.py").read_text(encoding="utf-8")
    gateway_source = (ROOT / "v27" / "providers" / "gateway.py").read_text(encoding="utf-8")
    context_source = (ROOT / "v27" / "runtime" / "provider_context.py").read_text(encoding="utf-8")
    worker_source = (ROOT / "v27" / "runtime" / "worker.py").read_text(encoding="utf-8")
    ui_source = (ROOT / "v27" / "ui_adapter.py").read_text(encoding="utf-8")
    check("admission: DispatchAdmission | None" in worker_source, "worker prepare/pump do not require explicit admission parameters")
    check("ProviderGatewayAdmission.validate_send" in worker_source, "worker does not perform owner-thread send admission")
    check("tracker.capture(identity)" in worker_source and "attempt_sequence=snapshot.sequence" in worker_source,
          "worker does not bind context to tracker capture sequence")
    check("self._require_owner_thread()" in worker_source and "runtime_thread_mismatch" in worker_source,
          "worker finish lacks owner-thread enforcement")
    check("self.gateway = normalized.gateway" in worker_source, "worker does not expose the normalized gateway")
    check("self.gateway = gateway\n        self.worker = RuntimeWorker(self.driver_port, gateway" in ui_source,
          "UI no longer constructs its worker from the same v1-normalized gateway object")
    check("self._executor.submit(self.gateway.send" in ui_source,
          "UI async IO does not use the same normalized gateway object held by its worker")
    check("self._owners[started.owner_key] = started" in worker_source,
          "worker owners are not indexed by owner_key")
    check(
        "ProviderContractRejection(\"owner_state_invalid\", \"runtime_thread_mismatch\")" in worker_source,
        "thread mismatch bypasses the closed internal/public error mapping",
    )
    combined = source + "\n" + init_source + "\n" + gateway_source + "\n" + context_source
    for forbidden in ("import socket", "import urllib", "import requests", "psycopg", "duckdb"):
        check(forbidden not in combined, f"provider base static boundary {forbidden}")
    check("def reveal" not in combined and "def token" not in combined and "def value" not in combined, "no secret reveal surface in provider base")

    forbidden_surface_keys = {
        "prompt", "content", "reasoning", "reasoning_content", "authorization", "api_key",
        "apikey", "dsn", "private_key", "bearer_token", "password", "secret_material",
    }

    def normalized_key(key):
        return "".join(char for char in str(key).lower() if char.isalnum() or char == "_")

    def surface_keys(value):
        if isinstance(value, dict):
            for key, item in value.items():
                yield normalized_key(key)
                yield from surface_keys(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                yield from surface_keys(item)

    public_surfaces = {
        "contract": contract.to_mapping(),
        "budget": budget.to_mapping(),
        "identity": identity.to_mapping(),
        "context": context.to_mapping(),
        "admission": admission.to_mapping(),
        "capability_handle": vectors["handles"]["capability"],
        "secret_handle": vectors["handles"]["secret"],
        "empty_budget": vectors["provider_gateway_admission"]["empty_budget"],
    }
    for label, surface in public_surfaces.items():
        keys = {key.replace("_", "") for key in surface_keys(surface)}
        forbidden_normalized = {key.replace("_", "") for key in forbidden_surface_keys}
        check(not (keys & forbidden_normalized), f"PC-N29 {label} exposes payload/secret-shaped key")

    production_files = sorted(
        path for path in (ROOT / "v27").rglob("*.py") if "tests" not in path.parts
    )
    required_static = {
        (ROOT / "v27" / "providers" / "gateway.py").resolve(),
        (ROOT / "v27" / "runtime" / "provider_context.py").resolve(),
    }
    check(required_static <= {path.resolve() for path in production_files},
          "static scan missing gateway/provider_context新增源码")
    forbidden_import = re_compile = __import__("re").compile(
        r"(?m)^\s*(?:import|from)\s+(socket|urllib|requests|psycopg|psycopg2|pgembed|duckdb)\b"
    )
    forbidden_surface = __import__("re").compile(
        r"\b(?:SELECT|INSERT|UPDATE|DELETE)\s+|\.execute\s*\(|time\.sleep\s*\(|\bprint\s*\(|logging\.",
        __import__("re").IGNORECASE,
    )
    forbidden_secret = __import__("re").compile(
        r"DEEPSEEK_API_KEY|OPENAI_API_KEY|postgresql://|postgres://|"
        r"Authorization\s*[:=]\s*\S+|Bearer\s+[A-Za-z0-9._~+/-]{8,}",
        __import__("re").IGNORECASE,
    )
    for path in production_files:
        text = path.read_text(encoding="utf-8")
        check(forbidden_import.search(text) is None, f"{path} imports network/DB")
        check(forbidden_surface.search(text) is None, f"{path} has SQL/execute/sleep/print/logging surface")
        check(forbidden_secret.search(text) is None, f"{path} has secret/authorization/DSN literal")
    check(not any(path.name == "gateway.py" and "socket" in path.read_text(encoding="utf-8") for path in production_files),
          "provider gateway gained socket surface")
    worker_text = (ROOT / "v27" / "runtime" / "worker.py").read_text(encoding="utf-8")
    ui_text = (ROOT / "v27" / "ui_adapter.py").read_text(encoding="utf-8")
    check("gateway.interrupt" not in worker_text + ui_text and "gateway.subscribe" not in worker_text + ui_text,
          "PC-N40 N5 composition gained unwired interrupt/subscribe callback path")


def main() -> None:
    with network_tripwire(), database_import_tripwire():
        run_checks()
    print(f"[passed] v27 N5 provider contract frozen types; cases={CASES}")


if __name__ == "__main__":
    main()
