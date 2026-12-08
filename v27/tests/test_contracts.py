"""Standalone N0 contract gate for V27 session control.

This gate uses only in-memory fakes.  It opens no database connection and no
network socket; both are actively tripwired while the contract checks run.
"""
from __future__ import annotations

import contextlib
import copy
import dataclasses
import inspect
import json
import operator
import re
import socket
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v27.adapters.contracts import (  # noqa: E402
    BindingSnapshot,
    Event,
    FakeSessionCommandPort,
    FakeSessionQueryPort,
    QueryResult,
    public_contract_surface,
)
from v27.session.api import (  # noqa: E402
    CursorEvidence,
    advance_cursor,
    canonical_request_bytes,
    canonical_request_digest,
    construct_cursor,
    envelope_for_cursor_evaluation,
    evaluate_cursor,
    timeout_envelope,
)
from v27.session.input_router import (  # noqa: E402
    ROUTER_OUTPUTS,
    RouterPolicy,
    RouterRequest,
    route_input,
)
from v27.session.models import (  # noqa: E402
    DELIVERY_STATES,
    DISPOSITIONS,
    ERROR_CODES,
    WAKE_REASONS,
    CancelRequest,
    Cursor,
    Error,
    FrozenMap,
    PollRequest,
    RespondRequest,
    StartRequest,
    SteerRequest,
    WaitRequest,
    Wake,
    canonical_digest,
    canonical_json_bytes,
    derive_session_id,
    thaw_json,
)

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


@contextlib.contextmanager
def network_tripwire():
    original_socket = socket.socket
    original_create_connection = socket.create_connection
    original_urlopen = urllib.request.urlopen

    def blocked(*args, **kwargs):
        raise RuntimeError("network access blocked by N0 tripwire")

    socket.socket = blocked  # type: ignore[assignment]
    socket.create_connection = blocked  # type: ignore[assignment]
    urllib.request.urlopen = blocked  # type: ignore[assignment]
    try:
        yield
    finally:
        socket.socket = original_socket  # type: ignore[assignment]
        socket.create_connection = original_create_connection  # type: ignore[assignment]
        urllib.request.urlopen = original_urlopen  # type: ignore[assignment]


class NoDatabaseImports:
    forbidden = {"psycopg", "psycopg2", "pgembed", "duckdb"}

    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".", 1)[0] in self.forbidden:
            raise RuntimeError(f"database import blocked by N0 tripwire: {fullname}")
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
    return json.loads((HERE / "vectors" / "api_cursor_golden.json").read_text(encoding="utf-8"))


def make_start(vector):
    row = vector["start_request"]
    return StartRequest(
        principal=row["principal"],
        client_session_key=row["client_session_key"],
        input=row["input"],
        budget=row["budget"],
        request_key=row["request_key"],
        endpoint=row["endpoint"],
        catalog=row["catalog"],
    )


def run_contract_checks() -> None:
    vector = load_vectors()
    check(vector["format"] == "v27-session-control-n0-vectors-1", "vector format")

    # Closed sets are frozen and exactly match the public golden inventory.
    closed = vector["closed_sets"]
    for name, actual in (
        ("dispositions", DISPOSITIONS),
        ("delivery_states", DELIVERY_STATES),
        ("wake_reasons", WAKE_REASONS),
    ):
        check(isinstance(actual, frozenset), f"{name} is frozenset")
        check(sorted(actual) == closed[name], f"{name} exact closed set")
        check(copy.deepcopy(actual) == actual, f"{name} deepcopy stable")
        check(raises(AttributeError, lambda actual=actual: actual.add("extra")), f"{name} cannot mutate")
    check(sorted(ROUTER_OUTPUTS) == closed["router_outputs"], "router output exact closed set")
    check(sorted(ERROR_CODES) == closed["error_codes"], "error code exact closed set")

    # Canonical JSON bytes/digests, including exact Unicode without normalization.
    for case in vector["canonical_cases"]:
        check(
            canonical_json_bytes(case["value"]).decode("utf-8") == case["canonical_text"],
            case["id"] + " canonical text",
        )
        check(canonical_digest(case["value"]) == case["sha256"], case["id"] + " digest")
    decomposed = "e\u0301"
    precomposed = "é"
    check(decomposed != precomposed, "unicode fixture distinct")
    check(
        canonical_json_bytes({decomposed: 1}) != canonical_json_bytes({precomposed: 1}),
        "canonicalization does not normalize Unicode",
    )

    for case in vector["session_id_cases"]:
        check(derive_session_id(case["client_session_key"]) == case["session_id"], case["id"])
    check(
        derive_session_id(decomposed) != derive_session_id(precomposed),
        "session id does not normalize Unicode",
    )

    start = make_start(vector)
    opaque_principal_start = dataclasses.replace(start, principal="verified-opaque-principal")
    check(opaque_principal_start.principal == "verified-opaque-principal", "principal is opaque verified context")
    check(
        derive_session_id(opaque_principal_start.client_session_key) == derive_session_id(start.client_session_key),
        "session id independent of principal representation",
    )
    row = vector["start_request"]
    check(
        canonical_request_bytes(start).decode("utf-8") == row["canonical_payload_text"],
        "start canonical payload text",
    )
    check(canonical_request_digest(start) == row["canonical_payload_sha256"], "start canonical payload digest")
    changed_key = dataclasses.replace(start, request_key="rk-start-other")
    check(
        canonical_request_digest(changed_key) == row["canonical_payload_sha256"],
        "request key is lookup key not payload",
    )

    # Six verb value types are frozen; nested JSON is deeply immutable.
    base_cursor = Cursor.from_mapping(vector["cursor_base"]["cursor"])
    requests = [
        start,
        PollRequest(session_id=start_session_id(start), cursor=base_cursor),
        WaitRequest(session_id=start_session_id(start), cursor=base_cursor, timeout_ms=5),
        CancelRequest(
            session_id=start_session_id(start),
            expected_run_id="00000000-0000-0000-0000-000000000101",
            expected_generation=1,
            request_key="rk-cancel",
        ),
        SteerRequest(
            session_id=start_session_id(start),
            instruction="focus",
            expected_run_id="00000000-0000-0000-0000-000000000101",
            expected_generation=1,
            successor_input={"message": "seed"},
            successor_budget={"steps": 1},
            request_key="rk-steer",
        ),
        RespondRequest(
            session_id=start_session_id(start),
            interaction_id="ix-1",
            response={"answer": "yes"},
            expected_run_id="00000000-0000-0000-0000-000000000101",
            expected_generation=1,
            request_key="rk-respond",
        ),
    ]
    check(len(requests) == 6, "six verb request values")
    for request in requests:
        params = type(request).__dataclass_params__
        first_field = type(request).__dataclass_fields__[next(iter(type(request).__dataclass_fields__))]
        check(params.frozen is True, f"{type(request).__name__} frozen dataclass")
        check(
            raises(dataclasses.FrozenInstanceError, lambda request=request, first_field=first_field: setattr(request, first_field.name, getattr(request, first_field.name))),
            f"{type(request).__name__} field assignment frozen",
        )
    check(isinstance(start.input, FrozenMap), "start input FrozenMap")
    check(isinstance(start.input["files"], tuple), "nested array frozen to tuple")
    check(raises(TypeError, lambda: operator.setitem(start.input, "x", 1)), "FrozenMap item assignment rejected")
    cloned = copy.deepcopy(start)
    check(cloned == start, "deepcopy equality")
    mutable_view = thaw_json(cloned.input)
    mutable_view["message"] = "mutated"
    mutable_view["files"].append("evil.py")
    check(canonical_request_digest(start) == row["canonical_payload_sha256"], "deepcopy/thaw mutation isolated")

    # Fake command port demonstrates receipt shapes without becoming authority.
    fake_commands = FakeSessionCommandPort()
    payload = canonical_request_bytes(start)
    first = fake_commands.session_start(start, payload)
    second = fake_commands.session_start(start, payload)
    replay_case = vector["request_key_cases"][0]
    check(first.disposition == replay_case["first_disposition"], "first start committed")
    check(second.disposition == replay_case["second_disposition"], "same key/payload replay")
    check(second.response.disposition == replay_case["second_envelope_disposition"], "replay envelope disposition")
    check(second.payload_digest == first.payload_digest, "exact replay digest stable")

    changed_payload_start = dataclasses.replace(start, budget={"steps": 4, "tokens": 200})
    conflict = fake_commands.session_start(changed_payload_start, canonical_request_bytes(changed_payload_start))
    conflict_case = vector["request_key_cases"][1]
    check(conflict.disposition == conflict_case["disposition"], "same key different payload conflict")
    check(conflict.response.error is not None, "conflict has error")
    check(conflict.response.error.code == conflict_case["error_code"], "request_conflict code")
    check(conflict.response.error.retryable is conflict_case["retryable"], "request_conflict retryable")

    new_key_same_client = dataclasses.replace(start, request_key="rk-start-2")
    exists = fake_commands.session_start(new_key_same_client, canonical_request_bytes(new_key_same_client))
    exists_case = vector["request_key_cases"][2]
    check(exists.disposition == exists_case["disposition"], "existing client session conflict")
    check(exists.response.error is not None and exists.response.error.code == exists_case["error_code"], "session_exists code")
    check(exists.response.error.retryable is exists_case["retryable"], "session_exists retryable")

    # Fake query port is in-memory and the public port surface carries no DB objects.
    session_id = derive_session_id(start.client_session_key)
    run_id = "00000000-0000-0000-0000-000000000101"
    binding = BindingSnapshot(start.principal, session_id, run_id, 1)
    projection = QueryResult(
        run_id=run_id,
        registration_generation=7,
        epoch_no=3,
        revision=11,
        snapshot={"state": "active", "revision": 11},
        events=(Event(6, "test", {"digest": "abc"}),),
    )
    fake_queries = FakeSessionQueryPort({(start.principal, session_id): binding}, {run_id: projection})
    check(fake_queries.resolve_session(start.principal, session_id) == binding, "fake query resolve")
    check(fake_queries.poll(run_id).snapshot["state"] == "active", "fake query poll")
    check(fake_queries.wait_check(run_id, 7, 3, 0).events[0].seq == 6, "fake query wait_check")

    forbidden_surface_names = {"connection", "cursor", "sql", "statement", "transaction"}
    surface = public_contract_surface()
    owners = (FakeSessionCommandPort, FakeSessionQueryPort)
    for method_name in surface:
        owner = next((cls for cls in owners if hasattr(cls, method_name)), None)
        check(owner is not None, f"surface method owner {method_name}")
        signature = inspect.signature(getattr(owner, method_name))
        parameter_names = set(signature.parameters)
        check(not (parameter_names & forbidden_surface_names), f"{method_name} no DB parameter leakage")
    for instance in (fake_commands, fake_queries):
        check(not (set(vars(instance)) & forbidden_surface_names), "fake instance no DB attribute leakage")

    # Pure InputRouter vectors.
    for case in vector["input_router_cases"]:
        request = RouterRequest(**case["request"])
        policy = RouterPolicy(**case["policy"])
        decision = route_input(case["snapshot"], request, policy)
        expected = case["expected"]
        check(decision.output == expected["output"], case["id"] + " output")
        check(decision.reason == expected["reason"], case["id"] + " reason")
        if expected["canonical_request"] is None:
            check(decision.canonical_request is None, case["id"] + " no canonical request")
        else:
            check(
                thaw_json(decision.canonical_request) == expected["canonical_request"],
                case["id"] + " canonical request",
            )
        check(decision.request_key == case["request"]["request_key"], case["id"] + " key preserved")

    # Cursor validation and golden evaluation vectors.
    valid_cursor_mapping = vector["cursor_base"]["cursor"]
    check(Cursor.from_mapping(valid_cursor_mapping).to_mapping() == valid_cursor_mapping, "cursor round trip")
    bad_missing = dict(valid_cursor_mapping)
    del bad_missing["epoch_no"]
    check(raises(ValueError, lambda: Cursor.from_mapping(bad_missing)), "cursor missing key rejected")
    bad_extra = dict(valid_cursor_mapping, extra=True)
    check(raises(ValueError, lambda: Cursor.from_mapping(bad_extra)), "cursor extra key rejected")
    bad_version = dict(valid_cursor_mapping, v=2)
    check(raises(ValueError, lambda: Cursor.from_mapping(bad_version)), "cursor bad version rejected")
    bad_negative = dict(valid_cursor_mapping, after_event_seq=-1)
    check(raises(ValueError, lambda: Cursor.from_mapping(bad_negative)), "cursor negative seq rejected")
    bad_run = dict(valid_cursor_mapping, run_id="not-a-uuid")
    check(raises(ValueError, lambda: Cursor.from_mapping(bad_run)), "cursor bad run id rejected")

    base_evidence_data = vector["cursor_base"]["evidence"]
    base_cursor_data = vector["cursor_base"]["cursor"]
    incarnation = vector["cursor_base"]["incarnation_id"]
    for case in vector["cursor_cases"]:
        evidence_data = copy.deepcopy(base_evidence_data)
        evidence_data.update(case.get("evidence_patch", {}))
        evidence = CursorEvidence(**evidence_data)
        if "cursor" in case and case["cursor"] is None:
            presented = None
        else:
            cursor_data = copy.deepcopy(base_cursor_data)
            cursor_data.update(case.get("cursor_patch", {}))
            presented = Cursor.from_mapping(cursor_data)
        evaluation = evaluate_cursor(evidence, presented, incarnation_id=incarnation)
        envelope = envelope_for_cursor_evaluation(evidence, evaluation)
        expected = case["expected"]
        check(evaluation.evaluation == expected["evaluation"], case["id"] + " evaluation")
        check(evaluation.error_code == expected["error_code"], case["id"] + " error code")
        check(evaluation.cursor.after_event_seq == expected["after_event_seq"], case["id"] + " after seq")
        check(evaluation.cursor.after_revision == expected["after_revision"], case["id"] + " after revision")
        check(envelope.ok is expected["envelope_ok"], case["id"] + " envelope ok")
        check(envelope.disposition == expected["envelope_disposition"], case["id"] + " envelope disposition")
        if expected["retryable"] is None:
            check(envelope.error is None, case["id"] + " no error")
        else:
            check(envelope.error is not None and envelope.error.retryable is expected["retryable"], case["id"] + " retryable")
        if "window_start" in expected:
            check(evaluation.window_start == expected["window_start"], case["id"] + " window start")

    evidence = CursorEvidence(**copy.deepcopy(base_evidence_data))
    unchanged = advance_cursor(evidence, 5, (), incarnation_id=incarnation)
    check(unchanged.after_event_seq == 5, "notification/no events does not advance cursor")
    advanced = advance_cursor(evidence, 5, (6, 7), incarnation_id=incarnation)
    check(advanced.after_event_seq == 7 and advanced.after_revision == 11, "authoritative events advance cursor")
    check(
        raises(ValueError, lambda: advance_cursor(evidence, 5, tuple(range(6, 72)), incarnation_id=incarnation)),
        "event window cap enforced",
    )
    check(
        raises(ValueError, lambda: advance_cursor(evidence, 5, (5,), incarnation_id=incarnation)),
        "non-suffix event rejected",
    )

    timeout_cursor = construct_cursor(evidence, 5, incarnation)
    timeout = timeout_envelope(evidence, timeout_cursor)
    timeout_expected = vector["timeout_case"]["expected"]
    check(timeout.ok is timeout_expected["ok"], "timeout ok")
    check(timeout.disposition == timeout_expected["disposition"], "timeout committed")
    check(timeout.wake is not None and timeout.wake.to_mapping() == timeout_expected["wake"], "timeout wake none")
    check(timeout.cursor is not None and timeout.cursor.after_event_seq == timeout_expected["after_event_seq"], "timeout cursor seq")
    check(timeout.cursor is not None and timeout.cursor.after_revision == timeout_expected["after_revision"], "timeout cursor revision")

    # Security/log leakage: error envelopes are only stable code + retryable.
    security = vector["security"]
    error_mapping = Error("unknown", True).to_mapping()
    check(sorted(error_mapping) == security["error_keys"], "error exact keys")
    check([field.name for field in dataclasses.fields(Error)] == security["error_keys"], "Error dataclass exact fields")
    encoded_error = json.dumps(error_mapping, sort_keys=True, separators=(",", ":"))
    for forbidden in security["forbidden_error_fields"]:
        check(f'"{forbidden}"' not in encoded_error, f"error leaks no {forbidden}")
    check(raises(ValueError, lambda: Error("not_a_code", True)), "error code closed")
    check(raises(ValueError, lambda: Error("unknown", 1)), "error retryable bool")
    check(raises(ValueError, lambda: Wake(False, "terminal")), "wake readiness terminal mismatch")
    check(raises(ValueError, lambda: Wake(True, "none")), "wake readiness none mismatch")

    production_files = [
        ROOT / "v27" / "__init__.py",
        ROOT / "v27" / "session" / "__init__.py",
        ROOT / "v27" / "session" / "models.py",
        ROOT / "v27" / "session" / "api.py",
        ROOT / "v27" / "session" / "input_router.py",
        ROOT / "v27" / "adapters" / "__init__.py",
        ROOT / "v27" / "adapters" / "contracts.py",
    ]
    forbidden_imports = re.compile(r"(?m)^\s*(?:from|import)\s+(?:psycopg|psycopg2|pgembed|duckdb|socket|urllib|requests|pytest)\b")
    forbidden_db_surface = re.compile(r"\bHostDB\b|\.execute\s*\(|\bconnect\s*\(|\b(?:SELECT|INSERT|UPDATE|DELETE)\s+", re.IGNORECASE)
    forbidden_logging = re.compile(r"(?m)^\s*(?:import\s+logging|from\s+logging|print\s*\()")
    forbidden_sleep = re.compile(r"\btime\.sleep\s*\(")
    forbidden_secret_terms = re.compile(r"DEEPSEEK_API_KEY|OPENAI_API_KEY|Authorization|postgresql://|postgres://", re.IGNORECASE)
    for path in production_files:
        text = path.read_text(encoding="utf-8")
        check(forbidden_imports.search(text) is None, path.name + " no DB/network/pytest import")
        check(forbidden_db_surface.search(text) is None, path.name + " no raw SQL/DB surface")
        check(forbidden_logging.search(text) is None, path.name + " no logging/print")
        check(forbidden_sleep.search(text) is None, path.name + " no time.sleep")
        check(forbidden_secret_terms.search(text) is None, path.name + " no secret/DSN literals")


def start_session_id(request: StartRequest) -> str:
    return derive_session_id(request.client_session_key)


def main() -> int:
    with database_import_tripwire() as guard:
        for module_name in sorted(guard.forbidden):
            check(module_name not in sys.modules, module_name + " not pre-imported")
            check(raises(RuntimeError, lambda module_name=module_name: __import__(module_name)), module_name + " import tripwire")
        with network_tripwire():
            check(raises(RuntimeError, lambda: socket.socket()), "socket constructor tripwire")
            check(raises(RuntimeError, lambda: socket.create_connection(("127.0.0.1", 1), timeout=0)), "socket connect tripwire")
            check(raises(RuntimeError, lambda: urllib.request.urlopen("http://127.0.0.1/", timeout=0)), "urllib tripwire")
            run_contract_checks()
    print(f"[passed] v27 N0 session control contracts; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
