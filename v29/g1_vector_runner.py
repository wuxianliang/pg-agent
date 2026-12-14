"""G1 closed-vector runner v1.

Thin adapter over production migration, catalog, canonical-JSON, and seam-envelope
behavior. It reads the owner-amended vector artifacts as authority and never writes them.
"""
from __future__ import annotations

import copy
import hashlib
import json
import uuid
from pathlib import Path
from typing import Any, Callable, Mapping

from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json
from v29.contracts.errors import ContractError
from v29.exec import seam

ROOT = Path(__file__).resolve().parents[1]
VECTOR_DIR = ROOT / "docs/designs/v29-g0/vectors"
RUNNER_IDENTITY = "v29-g1-vector-runner-v1"
CLOSED_VECTOR_IDS = (
    "AM-MIG-001",
    "AM-MIG-002",
    "AM-SEARCHPATH-001",
    "ES-CANON-001",
    "ES-VERSION-001",
)
CLOSED_VECTOR_ID_SET = frozenset(CLOSED_VECTOR_IDS)
FAMILY_FILES = ("am.json", "es.json", "oa.json", "rr.json", "tm.json")
EXPECTED_OPERATION = {
    "AM-MIG-001": "migration_ledger_negative_matrix",
    "AM-MIG-002": "inspect_step5_runtime_projection_catalog",
    "AM-SEARCHPATH-001": "compare_frozen_proconfig_then_caller_injection_probe",
    "ES-CANON-001": "canonicalize_request_response_twice_and_compare_golden",
    "ES-VERSION-001": "feed_production_envelope_parser_closed_matrix",
}
VECTOR_CASES = {
    "AM-MIG-001": (
        "digest_mismatch", "partial_or_non_prefix_marker", "unknown_higher_version",
        "ddl_and_marker_atomicity", "no_retry", "no_continuation", "idempotent_replay",
    ),
    "AM-MIG-002": (
        "v29_obs_projection_outbox_only", "no_authoritative_session_binding_or_request_in_v29_obs",
        "authority_tables_remain_in_v29_cordis", "v29_runtime_has_no_write_privilege_on_authority_tables",
        "v29_obs_is_not_authoritative_event_source",
    ),
    "AM-SEARCHPATH-001": (
        "frozen_proconfig_exact_match", "caller_supplied_search_path_not_accepted", "only_approved_methods_exposed",
    ),
    "ES-CANON-001": (
        "byte_stability", "digest_stability_and_sensitivity", "utf8_key_order",
        "single_string_escape_form", "negative_literal_matrix", "safe_integer_only", "exact_golden_bytes",
    ),
    "ES-VERSION-001": (
        "unknown_field", "missing_method", "unknown_method", "v_other_than_1",
        "unknown_higher_version", "seam_core_digest_or_schema_mismatch", "compatibility_version_bump",
    ),
}
NEGATIVE_CASE_LABELS = (
    "digest_mismatch", "unknown_higher_version", "deferred_marker", "gap",
    "marker_without_objects", "objects_without_marker", "skip_to_step3", "apply_step6",
)
ES_CANON_NEGATIVE_INPUT_NAMES = frozenset({
    "duplicate_keys", "float", "exponent", "lone_surrogate",
    "unsafe_integer", "key_order", "escaping", "terminal_lf_appended",
})


class VectorContractError(ValueError):
    pass


def runner_sha256() -> str:
    return hashlib.sha256((ROOT / "v29/g1_vector_runner.py").read_bytes()).hexdigest()


def _artifact_canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def vector_artifact_digest(vector: Mapping[str, Any]) -> str:
    material = dict(vector)
    material.pop("vector_digest", None)
    return hashlib.sha256(b"v29.g0.vector.v1\0" + _artifact_canonical_bytes(material)).hexdigest()


def vector_result_digest(result: Mapping[str, Any]) -> str:
    material = dict(result)
    material.pop("result_digest", None)
    return hashlib.sha256(b"v29.g1.vector-result.v2\0" + canonical_json_bytes(material)).hexdigest()


def vector_execution_digest(document: Mapping[str, Any]) -> str:
    material = dict(document)
    material.pop("execution_digest", None)
    return hashlib.sha256(b"v29.g1.vector-execution.v2\0" + canonical_json_bytes(material)).hexdigest()


def compute_es_canon_golden_binding(golden: Mapping[str, Any]) -> dict[str, str]:
    request = bytes.fromhex(str(golden["request_hex"]))
    response = bytes.fromhex(str(golden["response_hex"]))
    return {
        "request_sha256": hashlib.sha256(request).hexdigest(),
        "response_sha256": hashlib.sha256(response).hexdigest(),
        "golden_sha256": hashlib.sha256(b"v29.g1.es-canon-golden.v2\0" + request + b"\0" + response).hexdigest(),
    }


def _load_json_documents() -> dict[str, Any]:
    return {name: json.loads((VECTOR_DIR / name).read_text(encoding="utf-8")) for name in ("manifest.json",) + FAMILY_FILES}


def _search_pin_map(pin: Mapping[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    for group in pin.get("literals", []):
        literal = group.get("literal")
        proconfig = group.get("proconfig")
        if type(literal) is not str or proconfig != "search_path=" + literal:
            raise VectorContractError("search_path pin literal/proconfig mismatch")
        for item in group.get("functions", []):
            name = item.get("name") if type(item) is dict else None
            if type(name) is not str or name in result:
                raise VectorContractError("search_path pin function missing or duplicate")
            result[name] = literal
    if len(result) != 34:
        raise VectorContractError("search_path pin does not cover exactly 34 functions")
    provenance = pin.get("provenance", {})
    if provenance.get("authority") != "frozen_sql_static_extraction":
        raise VectorContractError("search_path provenance authority mismatch")
    if not {"installed_database", "runner_output", "test_output"}.issubset(set(provenance.get("not_derived_from", []))):
        raise VectorContractError("search_path provenance exclusion mismatch")
    return result


def _validate_golden(harness: Mapping[str, Any]) -> dict[str, Any]:
    if harness.get("bytes_pinned") is not True:
        raise VectorContractError("ES-CANON-001 bytes_pinned is not true")
    golden = harness.get("golden")
    if type(golden) is not dict:
        raise VectorContractError("ES-CANON-001 golden missing")
    provenance = golden.get("provenance", {})
    if provenance.get("authority") != "frozen_contract_independent_derivation":
        raise VectorContractError("golden provenance authority mismatch")
    excluded = set(provenance.get("not_derived_from", []))
    if not {"runner_output", "test_output", "production_encoder_output"}.issubset(excluded):
        raise VectorContractError("golden provenance does not exclude runner/test/production output")
    if golden.get("terminal_lf") is not False:
        raise VectorContractError("golden terminal_lf is not false")
    negative_inputs = golden.get("negative_inputs")
    if type(negative_inputs) is not list:
        raise VectorContractError("golden negative input matrix missing")
    negative_names: list[str] = []
    for entry in negative_inputs:
        if type(entry) is not dict or type(entry.get("name")) is not str or type(entry.get("input_hex")) is not str or type(entry.get("required_result")) is not str:
            raise VectorContractError("golden negative input shape invalid")
        try:
            raw_negative = bytes.fromhex(entry["input_hex"])
        except ValueError as exc:
            raise VectorContractError("golden negative input hex invalid") from exc
        if not raw_negative:
            raise VectorContractError("golden negative input bytes empty")
        negative_names.append(entry["name"])
    if len(negative_names) != len(set(negative_names)) or set(negative_names) != set(ES_CANON_NEGATIVE_INPUT_NAMES):
        raise VectorContractError("golden negative input matrix is not the exact required closed set")
    binding = compute_es_canon_golden_binding(golden)
    for label in ("request", "response"):
        raw = bytes.fromhex(str(golden[label + "_hex"]))
        if raw.endswith(b"\x0a") or binding[label + "_sha256"] != golden.get(label + "_sha256"):
            raise VectorContractError("golden byte or digest shape mismatch")
        if canonical_json_bytes(golden["fixture_" + label]) != raw:
            raise VectorContractError("golden bytes do not match embedded structured fixture")
    return {"golden": golden, "golden_binding": binding}


def load_vector_contract(documents: Mapping[str, Any] | None = None) -> dict[str, Any]:
    docs = copy.deepcopy(dict(documents)) if documents is not None else _load_json_documents()
    rows: dict[str, dict[str, Any]] = {}
    executable: set[str] = set()
    for name in FAMILY_FILES:
        family = docs.get(name)
        if type(family) is not dict:
            raise VectorContractError(name + " missing")
        for row in family.get("vectors", []):
            vector_id = row.get("vector_id")
            if type(vector_id) is not str or vector_id in rows:
                raise VectorContractError("duplicate or malformed vector id")
            if row.get("vector_digest") != vector_artifact_digest(row):
                raise VectorContractError("vector digest mismatch " + vector_id)
            rows[vector_id] = row
            if row.get("executable") is True:
                executable.add(vector_id)
    if len(rows) != 48 or executable != CLOSED_VECTOR_ID_SET:
        raise VectorContractError("executable vector set is not exactly the five closed IDs")
    manifest = docs.get("manifest.json", {})
    consumption = manifest.get("consumption", {})
    if consumption.get("g1_closed_executable_ids") != list(CLOSED_VECTOR_IDS):
        raise VectorContractError("manifest closed executable ID list mismatch")
    mirror = {row.get("vector_id"): row.get("vector_digest") for row in manifest.get("vectors", []) if type(row) is dict}
    if mirror != {vector_id: rows[vector_id]["vector_digest"] for vector_id in rows}:
        raise VectorContractError("manifest mirror vector digest mismatch")

    selected: dict[str, dict[str, Any]] = {}
    for vector_id in CLOSED_VECTOR_IDS:
        row = rows[vector_id]
        harness = row.get("harness_input", {})
        binding = harness.get("operation_binding", {})
        if row.get("runner") != RUNNER_IDENTITY or harness.get("runner") != RUNNER_IDENTITY or binding.get("runner_identity") != RUNNER_IDENTITY:
            raise VectorContractError("closed vector runner identity mismatch " + vector_id)
        if harness.get("status") != "executable" or binding.get("operation") != EXPECTED_OPERATION[vector_id]:
            raise VectorContractError("closed vector operation binding mismatch " + vector_id)
        selected[vector_id] = row
    for vector_id, row in rows.items():
        if vector_id not in CLOSED_VECTOR_ID_SET:
            harness = row.get("harness_input", {})
            if row.get("executable") is not False or row.get("runner") is not None or harness.get("status") != "not_executable":
                raise VectorContractError("non-closed vector has executable shape " + vector_id)

    es = load_vector_contract_es = selected["ES-CANON-001"]["harness_input"]
    golden_part = _validate_golden(es)
    pin = selected["AM-SEARCHPATH-001"]["harness_input"].get("search_path_pin", {})
    return {
        "rows": selected,
        "vector_digests": {vector_id: selected[vector_id]["vector_digest"] for vector_id in CLOSED_VECTOR_IDS},
        "golden": golden_part["golden"],
        "golden_binding": golden_part["golden_binding"],
        "search_path_literals": _search_pin_map(pin),
    }


def _result(vector_id: str, vector_digest_value: str, cases: Mapping[str, bool], evidence: Mapping[str, Any]) -> dict[str, Any]:
    if set(cases) != set(VECTOR_CASES[vector_id]):
        raise VectorContractError("internal case key mismatch " + vector_id)
    case_text = {key: "pass" if value else "fail" for key, value in cases.items()}
    document = {
        "vector_id": vector_id,
        "vector_digest": vector_digest_value,
        "result": "pass" if all(cases.values()) else "fail",
        "cases": case_text,
        "evidence": dict(evidence),
    }
    document["result_digest"] = vector_result_digest(document)
    return document


def _execution_document(contract: Mapping[str, Any], status: str, results: list[dict[str, Any]], executed_ids: list[str]) -> dict[str, Any]:
    document = {
        "runner_identity": RUNNER_IDENTITY,
        "runner_sha256": runner_sha256(),
        "execution_status": status,
        "executed_vector_ids": list(executed_ids),
        "results": results,
        "vector_digests": dict(contract["vector_digests"]),
        "es_canon_golden": dict(contract["golden_binding"]),
    }
    document["execution_digest"] = vector_execution_digest(document)
    return document


def empty_vector_execution(contract: Mapping[str, Any] | None = None, status: str = "not_run") -> dict[str, Any]:
    contract = contract or load_vector_contract()
    results = []
    for vector_id in CLOSED_VECTOR_IDS:
        cases = {case: False for case in VECTOR_CASES[vector_id]}
        item = _result(vector_id, contract["vector_digests"][vector_id], cases, {})
        item["result"] = "not_run"
        item["cases"] = {case: "not_run" for case in VECTOR_CASES[vector_id]}
        item["result_digest"] = vector_result_digest(item)
        results.append(item)
    return _execution_document(contract, status, results, [])


def refresh_vector_execution(document: dict[str, Any]) -> dict[str, Any]:
    for result in document.get("results", []):
        result["result_digest"] = vector_result_digest(result)
    document["execution_digest"] = vector_execution_digest(document)
    return document


def _rejects_invalid_args(fn: Callable[[], Any]) -> bool:
    try:
        fn()
    except ContractError as exc:
        return exc.error_object().get("code") == "invalid_args"
    return False


def _execute_es_canon(contract: Mapping[str, Any]) -> dict[str, Any]:
    golden = contract["golden"]
    cases = {case: False for case in VECTOR_CASES["ES-CANON-001"]}
    evidence: dict[str, Any] = {"golden_sha256": contract["golden_binding"]["golden_sha256"]}
    try:
        request_value = copy.deepcopy(golden["fixture_request"])
        response_value = copy.deepcopy(golden["fixture_response"])
        request = bytes.fromhex(golden["request_hex"])
        response = bytes.fromhex(golden["response_hex"])
        req1 = seam.encode_request(request_value)
        req2 = seam.encode_request(copy.deepcopy(golden["fixture_request"]))
        res1 = seam.encode_response(response_value)
        res2 = seam.encode_response(copy.deepcopy(golden["fixture_response"]))
        negative_rejections: dict[str, bool] = {}
        for entry in golden["negative_inputs"]:
            rejected = False
            try:
                parse_canonical_json(bytes.fromhex(entry["input_hex"]))
            except ContractError:
                rejected = True
            negative_rejections[entry["name"]] = rejected
        negative_ok = set(negative_rejections) == set(ES_CANON_NEGATIVE_INPUT_NAMES) and all(negative_rejections.values())
        cases["byte_stability"] = req1 == req2 and res1 == res2
        cases["digest_stability_and_sensitivity"] = (
            hashlib.sha256(req1).hexdigest() == golden["request_sha256"]
            and hashlib.sha256(res1).hexdigest() == golden["response_sha256"]
            and hashlib.sha256(req1 + b"\x0a").hexdigest() != golden["request_sha256"]
        )
        cases["utf8_key_order"] = req1 == request and res1 == response and "é".encode("utf-8") in req1
        cases["single_string_escape_form"] = negative_rejections.get("escaping") is True and b"\\/" not in req1 + res1
        cases["negative_literal_matrix"] = negative_ok
        cases["safe_integer_only"] = negative_rejections.get("unsafe_integer") is True and golden["fixture_request"]["payload"]["safe_integer"] == 9007199254740991
        cases["exact_golden_bytes"] = req1 == request and res1 == response and not (request + response).endswith(b"\x0a")
        evidence["negative_count"] = len(golden["negative_inputs"])
        evidence["negative_rejections"] = negative_rejections
        evidence["owner_review_status"] = golden.get("provenance", {}).get("owner_review_status")
    except Exception as exc:
        evidence["error_type"] = type(exc).__name__
    return _result("ES-CANON-001", contract["vector_digests"]["ES-CANON-001"], cases, evidence)


def _execute_es_version(contract: Mapping[str, Any]) -> dict[str, Any]:
    cases = {case: False for case in VECTOR_CASES["ES-VERSION-001"]}
    evidence: dict[str, Any] = {}
    try:
        base = {"v": 1, "request_key": "es-version-0001", "method": "get", "payload": {}}
        def mutated(edit: Callable[[dict[str, Any]], None]) -> bytes:
            value = copy.deepcopy(base)
            edit(value)
            return canonical_json_bytes(value)
        cases["unknown_field"] = _rejects_invalid_args(lambda: seam.parse_request(mutated(lambda value: value.__setitem__("extra", 1))))
        cases["missing_method"] = _rejects_invalid_args(lambda: seam.parse_request(mutated(lambda value: value.pop("method"))))
        cases["unknown_method"] = _rejects_invalid_args(lambda: seam.parse_request(mutated(lambda value: value.__setitem__("method", "acquire"))))
        cases["v_other_than_1"] = _rejects_invalid_args(lambda: seam.parse_request(mutated(lambda value: value.__setitem__("v", 0))))
        cases["unknown_higher_version"] = _rejects_invalid_args(lambda: seam.parse_request(mutated(lambda value: value.__setitem__("v", 2))))

        expected = {"seam_version": 1, "v25_core_digest": "1" * 64, "cordis_schema_versions": [1, 2, 3, 4, 5, 6]}
        positive = copy.deepcopy(expected)
        mismatch_ok = seam.validate_version_compatibility(positive, expected) is positive
        mismatch_rejections = 0
        for edit in (
            lambda value: value.__setitem__("seam_version", 2),
            lambda value: value.__setitem__("v25_core_digest", "2" * 64),
            lambda value: value.__setitem__("cordis_schema_versions", [1, 2, 3, 4, 5]),
        ):
            actual = copy.deepcopy(expected)
            edit(actual)
            rejected = False
            try:
                seam.validate_version_compatibility(actual, expected)
            except ContractError:
                rejected = True
            mismatch_rejections += int(rejected)
            mismatch_ok = mismatch_ok and rejected
        cases["seam_core_digest_or_schema_mismatch"] = mismatch_ok

        bump_ok = seam.validate_envelope_version_bump(1, 1, "none") is True
        missing_bump_rejections = 0
        for change in ("additive_optional_field", "closed_surface"):
            rejected = False
            try:
                seam.validate_envelope_version_bump(1, 1, change)
            except ContractError:
                rejected = True
            missing_bump_rejections += int(rejected)
            bump_ok = bump_ok and rejected and seam.validate_envelope_version_bump(1, 2, change) is True
        bumped = copy.deepcopy(base)
        bumped["v"] = 2
        v2_parser_rejected = _rejects_invalid_args(lambda: seam.parse_request(canonical_json_bytes(bumped)))
        bump_ok = bump_ok and v2_parser_rejected
        cases["compatibility_version_bump"] = bump_ok
        evidence["invalid_args_rejection_count"] = sum(1 for case in ("unknown_field", "missing_method", "unknown_method", "v_other_than_1", "unknown_higher_version") if cases[case])
        evidence["compatibility_mismatch_rejections"] = mismatch_rejections
        evidence["missing_version_bump_rejections"] = missing_bump_rejections
        evidence["v2_parser_rejected"] = v2_parser_rejected
    except Exception as exc:
        evidence["error_type"] = type(exc).__name__
    return _result("ES-VERSION-001", contract["vector_digests"]["ES-VERSION-001"], cases, evidence)


def _observe_step5_catalog(connection) -> dict[str, Any]:
    expected_tables = {"event_projection", "run_projection", "outbox_messages", "projection_checkpoints"}
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT c.relname, COALESCE(obj_description(c.oid, 'pg_class'), '')
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='v29_obs' AND c.relkind='r' ORDER BY c.relname
        """)
        rows = {str(name): str(comment) for name, comment in cursor.fetchall()}
        cursor.execute("SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='v29_obs'")
        obs_functions = int(cursor.fetchone()[0])
        cursor.execute("""
            SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='v29_cordis' AND c.relkind='r' AND c.relname IN ('session_bindings','requests')
        """)
        authority_tables = {str(row[0]) for row in cursor.fetchall()}
        writes = 0
        for table in ("session_bindings", "requests"):
            for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                cursor.execute("SELECT has_table_privilege('v29_runtime', %s, %s)", ("v29_cordis." + table, privilege))
                writes += 1 if bool(cursor.fetchone()[0]) else 0
    comments_ok = (
        "never the event-sequence or cursor authority" in rows.get("event_projection", "")
        and "sole binding authority" in rows.get("run_projection", "")
        and "not authoritative event evidence" in rows.get("outbox_messages", "")
        and "never override authoritative" in rows.get("projection_checkpoints", "")
    )
    return {
        "obs_tables_exact": set(rows) == expected_tables,
        "obs_function_count": obs_functions,
        "authority_tables_exact": authority_tables == {"session_bindings", "requests"},
        "runtime_authority_write_privileges": writes,
        "comments_nonauthoritative": comments_ok,
        "obs_session_request_objects": int("session_bindings" in rows) + int("requests" in rows),
        "obs_events_object": int("events" in rows),
    }


def _observe_search_path_pin(connection, expected: Mapping[str, str], migrations) -> dict[str, Any]:
    with connection.cursor() as cursor:
        rows = migrations._read_function_surface(cursor, ["v29_cordis", "v29_exec"])
    mismatches = []
    for name, literal in sorted(expected.items()):
        row = rows.get(name)
        entry = "search_path=" + literal
        if row is None or migrations._normalized_proconfig_entries(row["proconfig"]) != [entry]:
            mismatches.append(name)
    return {
        "pin_functions": len(expected),
        "pin_mismatches": len(mismatches),
        "surface_functions": len(rows),
        "surface_matches_pin": set(rows) == set(expected),
    }


def _execute_am(run_id: str, registry, contract: Mapping[str, Any], cleanup_entries: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    from v29 import migrations

    negative_results: dict[str, bool] = {}
    negative_cleanup_ok = False
    replay_ok = parse_ok = catalog_ok = search_ok = stub_ok = False
    obs = {"obs_tables_exact": False, "obs_function_count": -1, "authority_tables_exact": False, "runtime_authority_write_privileges": -1, "comments_nonauthoritative": False, "obs_session_request_objects": -1, "obs_events_object": -1}
    pin = {"pin_functions": 34, "pin_mismatches": 34, "surface_functions": 0, "surface_matches_pin": False}
    stats: dict[str, Any] = {}
    error_type = None
    cluster = None
    try:
        try:
            with migrations.ScratchCluster.create(run_id, "vector-main") as created:
                cluster = created
                connection = created.connect()
                try:
                    migrations._check_server_version(connection)
                    if migrations._apply_registered_steps(connection, registry) == [1, 2, 3, 4, 5]:
                        parse_ok = True
                    replay_ok = migrations._apply_registered_steps(connection, registry) == []
                    live = migrations._validate_live_catalog(connection, registry, created.connect)
                    catalog_ok = live.catalog_ok
                    search_ok = live.search_path_ok
                    stub_ok = live.stub_call_ok
                    stats = dict(live.stats)
                    obs = _observe_step5_catalog(connection)
                    pin = _observe_search_path_pin(connection, contract["search_path_literals"], migrations)
                finally:
                    connection.close()
        finally:
            if cluster is not None:
                cleanup_entries.append({"case": "vector-main", "proof": dict(cluster.cleanup_proof)})
    except Exception as exc:
        error_type = type(exc).__name__
    try:
        negative_results, negative_cleanup_ok = migrations._run_ledger_negative_matrix(run_id, registry, cleanup_entries)
    except Exception as exc:
        error_type = error_type or type(exc).__name__
        negative_results = {}

    negative_matrix_complete = set(negative_results) == set(NEGATIVE_CASE_LABELS)
    all_negative = negative_matrix_complete and all(negative_results.values()) and negative_cleanup_ok
    exact_fail_closed = all_negative and all(
        bool(negative_results.get(label))
        for label in ("digest_mismatch", "unknown_higher_version", "deferred_marker", "gap", "skip_to_step3", "apply_step6")
    )
    ddl_marker_atomic = bool(negative_results.get("marker_without_objects")) and bool(negative_results.get("objects_without_marker"))
    mig1_cases = {
        "digest_mismatch": bool(negative_results.get("digest_mismatch")),
        "partial_or_non_prefix_marker": bool(negative_results.get("gap")) and bool(negative_results.get("skip_to_step3")),
        "unknown_higher_version": bool(negative_results.get("unknown_higher_version")),
        "ddl_and_marker_atomicity": ddl_marker_atomic,
        "no_retry": exact_fail_closed,
        "no_continuation": exact_fail_closed and ddl_marker_atomic,
        "idempotent_replay": replay_ok,
    }
    mig2_cases = {
        "v29_obs_projection_outbox_only": catalog_ok and obs["obs_tables_exact"] and obs["obs_function_count"] == 0,
        "no_authoritative_session_binding_or_request_in_v29_obs": catalog_ok and obs["obs_session_request_objects"] == 0,
        "authority_tables_remain_in_v29_cordis": catalog_ok and obs["authority_tables_exact"],
        "v29_runtime_has_no_write_privilege_on_authority_tables": catalog_ok and obs["runtime_authority_write_privileges"] == 0,
        "v29_obs_is_not_authoritative_event_source": catalog_ok and obs["obs_events_object"] == 0 and obs["comments_nonauthoritative"],
    }
    search_cases = {
        "frozen_proconfig_exact_match": pin["pin_mismatches"] == 0 and pin["pin_functions"] == 34 and pin["surface_matches_pin"],
        "caller_supplied_search_path_not_accepted": search_ok and stats.get("fixed_search_path_runtime_call") is True,
        "only_approved_methods_exposed": catalog_ok and stub_ok and stats.get("stub_calls_total") == stats.get("roles_with_execute_grants"),
    }
    production = {
        "negative_results": negative_results,
        "negative_matrix_complete": negative_matrix_complete,
        "negative_cleanup_ok": negative_cleanup_ok,
        "replay_ok": replay_ok,
        "parse_apply_ok": parse_ok,
        "catalog_ok": catalog_ok,
        "search_path_ok": search_ok,
        "stub_call_ok": stub_ok,
        "live_stats": stats,
        "error_type": error_type,
    }
    return [
        _result("AM-MIG-001", contract["vector_digests"]["AM-MIG-001"], mig1_cases, {"negative_cases": len(negative_results), "negative_matrix_complete": negative_matrix_complete, "cleanup_ok": negative_cleanup_ok}),
        _result("AM-MIG-002", contract["vector_digests"]["AM-MIG-002"], mig2_cases, dict(obs)),
        _result("AM-SEARCHPATH-001", contract["vector_digests"]["AM-SEARCHPATH-001"], search_cases, dict(pin)),
    ], production


def run_closed_vectors(run_id: str | None = None, registry: Any | None = None) -> dict[str, Any]:
    """Execute exactly the five owner-authorized closed vectors and return canonicalizable evidence."""
    contract = load_vector_contract()
    if run_id is None:
        run_id = str(uuid.uuid4())
    if registry is None:
        from v29 import migrations
        registry = migrations._load_step_registry(profile="g1")
    else:
        from v29 import migrations
        registry = migrations._g1_registry_view(registry)
    cleanup_entries: list[dict[str, Any]] = []
    am_results, production = _execute_am(run_id, registry, contract, cleanup_entries)
    es_results = [_execute_es_canon(contract), _execute_es_version(contract)]
    results = {item["vector_id"]: item for item in am_results + es_results}
    ordered = [results[vector_id] for vector_id in CLOSED_VECTOR_IDS]
    execution = _execution_document(contract, "executed", ordered, list(CLOSED_VECTOR_IDS))
    cleanup_ok = bool(cleanup_entries) and all(
        entry["proof"].get("pg_ctl_returncode") == 0
        and entry["proof"].get("postmaster_pid_absent") is True
        and entry["proof"].get("root_removed") is True
        and entry["proof"].get("destroyed") is True
        for entry in cleanup_entries
    )
    return {
        "vector_execution": execution,
        "cleanup_entries": cleanup_entries,
        "cleanup_ok": cleanup_ok,
        "production": production,
    }


__all__ = [
    "RUNNER_IDENTITY", "CLOSED_VECTOR_IDS", "VECTOR_CASES", "NEGATIVE_CASE_LABELS", "ES_CANON_NEGATIVE_INPUT_NAMES", "VectorContractError",
    "runner_sha256", "vector_artifact_digest", "vector_result_digest", "vector_execution_digest",
    "compute_es_canon_golden_binding", "load_vector_contract", "empty_vector_execution", "refresh_vector_execution",
    "run_closed_vectors",
]
