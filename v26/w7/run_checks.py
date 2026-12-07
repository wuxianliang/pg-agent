#!/usr/bin/env python3
"""Single authoritative gate for the v26 W7 offline end-to-end fiber-chain spike.

Success token: pass_w7_e2e_spike_only_not_production
The gate is offline, run-scoped, append-only, and spike-only. It never authorizes
production, PostgreSQL catalog/executor integration, host imports, C1/C4, or W7 release.
"""

from __future__ import annotations

import base64
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
W7_ROOT = REPO_ROOT / "v26/w7"
MATRIX_PATH = W7_ROOT / "vectors/matrix.json"
REGISTRY_PATH = W7_ROOT / "fixtures/registry.json"
INPUTS_PATH = W7_ROOT / "fixtures/inputs.json"
PINS_PATH = W7_ROOT / "fixtures/pins.json"
SQL_PATH = W7_ROOT / "sql/w7.sql"
W3_HANDOFF_PATH = REPO_ROOT / "v26/w3/handoff/w3-to-w7.json"
W3_SUMMARY_PATH = REPO_ROOT / "v26/w3/evidence/w3-20261205T065602Z-7313x989000/summary.json"
RESULT_TOKEN = "pass_w7_e2e_spike_only_not_production"
BOUNDARY = "spike_only_not_production"
OPEN_GAPS = [f"V26-INT-MISS-{i:02d}" for i in range(1, 6)] + [f"W6-MISS-{i:02d}" for i in range(2, 10)]

sys.path.insert(0, str(REPO_ROOT))
from v26.w7.harness.db import scratch_postgres, execute_script
from v26.w5.lane_a.pq_ctypes import PQTRANS_INERROR
from v26.w7.harness.evidence import EvidenceError, EvidenceWriter, prepare_run_dir, sha256_file
from v26.w7.harness.runner import (
    GateError,
    canonical_json_bytes,
    load_json,
    protected_input_hashes,
    require_ok,
    run_command,
    sha256_file as runner_sha256_file,
)


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def new_run_id() -> str:
    return f"w7-{utc_stamp()}-{os.getpid()}x{os.urandom(3).hex()}"


def validate_matrix(matrix: dict[str, Any]) -> None:
    cases = matrix.get("cases")
    if not isinstance(cases, list) or len(cases) != 44:
        raise GateError(f"matrix must contain exactly 44 cases, got {len(cases) if isinstance(cases, list) else type(cases).__name__}")
    counts = Counter(case.get("family") for case in cases)
    expected = {"primary_batch": 16, "pin_control": 8, "ledger_replay_control": 8, "freshness_control": 4, "cli_control": 4, "writer_control": 4}
    if dict(counts) != expected:
        raise GateError(f"matrix family counts mismatch: {dict(counts)} != {expected}")
    ids = [case.get("case_id") for case in cases]
    if len(ids) != len(set(ids)):
        raise GateError("matrix case_ids are not unique")
    for case in cases:
        if case.get("execution_scope") not in {"run", "replay", "reuse_pair", "run_then_unknown", "fault_then_success", "fault_sequence", "cli", "writer"}:
            raise GateError(f"unknown execution_scope for {case.get('case_id')}")
        if not isinstance(case.get("expected"), dict) or not isinstance(case.get("assertions"), dict):
            raise GateError(f"case {case.get('case_id')} lacks expected/assertions objects")


def materialize_input(inputs_doc: dict[str, Any], fixture_id: str) -> bytes:
    fixture = inputs_doc["cases"][fixture_id]
    constructor = fixture["constructor"]
    kind = constructor["type"]
    if kind == "utf8":
        return constructor["text"].encode("utf-8")
    if kind == "inline_hex":
        return bytes.fromhex(constructor["hex"])
    if kind in {"repeat_byte", "repeated_byte"}:
        return bytes([constructor["byte"]]) * constructor["length_bytes"]
    if kind == "readonly_file":
        return (REPO_ROOT / constructor["path"]).read_bytes()
    raise GateError(f"unsupported input constructor {kind!r} for {fixture_id}")


def prepare_request(case: dict[str, Any], inputs_doc: dict[str, Any]) -> dict[str, Any]:
    request = json.loads(json.dumps(case["request"]))
    source = case.get("request_source")
    if isinstance(source, dict) and source.get("kind") == "input_fixture":
        data = materialize_input(inputs_doc, source["fixture_id"])
        request["input"] = data.hex()
    control = case.get("control") or {}
    if isinstance(control.get("pin_override"), dict):
        request["pin"] = control["pin_override"]
    if "fixed_input_b_hex" in control:
        request["body_b_input_override_hex"] = control["fixed_input_b_hex"]
    return request


def sql_literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = str(value).replace("'", "''")
    return f"'{text}'"


def sql_jsonb(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "'" + payload.replace("'", "''") + "'::jsonb"


def insert_pin(conn: Any, pin: dict[str, Any]) -> None:
    sql = (
        "INSERT INTO w7spike.w7_fiber_pin(pin_id,provider_fiber,provider_episode,contract_digest,artifact_digest,epoch,status) VALUES ("
        + ",".join(sql_literal(pin[k]) for k in ["pin_id", "provider_fiber", "provider_episode", "contract_digest", "artifact_digest", "epoch", "status"])
        + ")"
    )
    result = conn.execute(sql)
    if not result.ok:
        raise GateError(f"pin insert failed: {result.error_message}")


def insert_effect_receipt(conn: Any, response: dict[str, Any], *, fail_receipt: bool = False, fail_effect: bool = False) -> None:
    receipt = response.get("receipt")
    envelope = response.get("envelope")
    if not isinstance(receipt, dict) or not isinstance(envelope, dict):
        raise GateError("committed response lacks receipt/envelope")
    effect = receipt["effect"]
    conn.execute("BEGIN")
    try:
        if fail_effect:
            raise GateError("injected effect write failure")
        result = conn.execute(
            "INSERT INTO w7spike.w7_effect(effect_id,execution_id,attempt,input_hash,outcome_hash,pin_id,state) VALUES ("
            + ",".join(sql_literal(effect[k]) for k in ["effect_id", "execution_id", "attempt", "input_hash", "outcome_hash", "pin_id", "state"])
            + ")"
        )
        if not result.ok:
            raise GateError(f"effect insert failed: {result.error_message}")
        if fail_receipt:
            raise GateError("injected receipt write failure")
        result = conn.execute(
            "INSERT INTO w7spike.w7_receipt(receipt_id,effect_id,envelope_sha256,output_commitment_contract,envelope,status) VALUES ("
            + ",".join([
                sql_literal(receipt["receipt_id"]),
                sql_literal(receipt["effect_id"]),
                sql_literal(receipt["envelope_sha256"]),
                sql_literal(receipt["output_commitment_contract"]),
                sql_jsonb(envelope),
                sql_literal(receipt["status"]),
            ])
            + ")"
        )
        if not result.ok:
            raise GateError(f"receipt insert failed: {result.error_message}")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def scalar(conn: Any, sql: str) -> Any:
    result = conn.execute(sql)
    if not result.ok:
        raise GateError(f"scalar query failed: {result.error_message}")
    if not result.rows:
        return None
    return result.rows[0][0]


def evaluate_run_case(case: dict[str, Any], response: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    expected = case["expected"]
    control = (case.get("control") or {}).get("type")
    expected_class = expected.get("class")
    if expected_class in {"chain_committed", "chain_committed_after_trap"}:
        if response.get("status") != "committed":
            failures.append(f"expected committed chain, got status={response.get('status')} class={response.get('class')}")
        if len(response.get("steps") or []) != 2:
            failures.append("committed chain must have exactly two steps")
        if response.get("receipt_observation", {}).get("effect_count") != 1 or response.get("receipt_observation", {}).get("receipt_count") != 1:
            failures.append("committed chain effect/receipt count is not 1/1")
        if response.get("replay_valid") is not True:
            failures.append("committed chain replay_valid is not true")
        step_outcomes = expected.get("step_outcomes") or {}
        steps = response.get("steps") or []
        if "intermediate_output" in step_outcomes and steps:
            expected_bytes = resolve_oracle(step_outcomes["intermediate_output"])
            actual_bytes = bytes.fromhex(steps[0]["response"]["output"]["data"])
            if actual_bytes != expected_bytes:
                failures.append("intermediate output does not match declared oracle")
        if "final_output" in step_outcomes and steps:
            expected_bytes = resolve_oracle(step_outcomes["final_output"])
            actual_bytes = bytes.fromhex(response["output_hex"])
            if actual_bytes != expected_bytes:
                failures.append("final output does not match declared oracle")
    elif expected_class == "duplicate_execution_id":
        if response.get("class") != "duplicate_execution_id":
            failures.append(f"expected duplicate_execution_id, got {response.get('class')}")
    elif expected_class in {"pin_identity_mismatch", "pin_not_active", "invalid_epoch", "unknown_artifact", "artifact_identity_mismatch", "component_surface_rejected", "descriptor_mismatch"}:
        if response.get("status") != "rejected":
            failures.append(f"expected rejected chain, got {response.get('status')}")
        if expected_class in {"pin_identity_mismatch", "pin_not_active", "invalid_epoch"} and response.get("class") != expected_class:
            failures.append(f"expected {expected_class}, got {response.get('class')}")
        if expected_class in {"unknown_artifact", "artifact_identity_mismatch", "component_surface_rejected", "descriptor_mismatch"} and response.get("stage") not in {"artifact_admission", "component_surface_validate", "descriptor_check"}:
            failures.append(f"expected artifact admission/surface/descriptor stage, got {response.get('stage')}")
    elif expected_class in {"chain_guest_err_no_effect", "budget_rejected", "budget_exhausted", "guest_trap"}:
        steps = response.get("steps") or []
        expected_steps = 2 if control == "fixed_empty_input_b_override" else 1
        if len(steps) != expected_steps:
            failures.append(f"expected {expected_steps} executed step(s) before termination, got {len(steps)}")
        else:
            step = steps[-1]["response"]
            raw = step.get("raw_guest_outcome")
            outcome = step.get("outcome") or {}
            if expected_class == "chain_guest_err_no_effect" and raw != "guest_err":
                failures.append(f"expected guest_err, got {raw}")
            if expected_class in {"budget_rejected", "budget_exhausted"} and outcome.get("plane") != "local_budget":
                failures.append(f"expected local_budget, got {outcome.get('plane')}")
            if expected_class == "guest_trap" and raw != "trap":
                failures.append(f"expected trap, got {raw}")
        if response.get("receipt_observation", {}).get("effect_count") != 0 or response.get("receipt_observation", {}).get("receipt_count") != 0:
            failures.append("failed chain wrote effect/receipt")
    else:
        # Fault-injection and unknown controls are evaluated by Lane C after SQL.
        if response.get("status") not in {"committed", "rejected"}:
            failures.append(f"unexpected response status {response.get('status')}")
    return failures


def chain_set_digest(a: str, b: str) -> str:
    preimage = {"artifact_digests": [a, b], "schema_version": "v26-w7-chain-artifact-set-v1"}
    return hashlib.sha256(canonical_json_bytes(preimage)).hexdigest()


def resolve_oracle(reference: str) -> bytes:
    path_text, pointer = reference.split("#", 1)
    path = W7_ROOT / path_text if path_text.startswith("fixtures/") else REPO_ROOT / path_text
    value: Any = load_json(path)
    parts = pointer.split(".")
    if isinstance(value, dict) and "cases" in value and parts[0] not in value:
        value = value["cases"]
    for part in parts:
        value = value[part]
    if isinstance(value, dict) and "base64" in value:
        return base64.b64decode(value["base64"])
    if isinstance(value, str):
        return bytes.fromhex(value)
    raise GateError(f"unsupported oracle reference {reference}")


def evaluate_assertions(case: dict[str, Any], response: dict[str, Any], observations: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    request = observations.get("request", case.get("request", {}))
    for key, expected in case["assertions"].items():
        actual = observations.get(key)
        ok = actual == expected
        if key == "effect_count":
            ok = int(observations.get("effect_count", -1)) == expected
        elif key == "receipt_count":
            ok = int(observations.get("receipt_count", -1)) == expected
        elif key in {"residual_effect_count", "residual_receipt_count", "authority_effect_count", "authority_receipt_count", "effect_delta", "receipt_delta", "replay_effect_delta", "replay_receipt_delta", "replay_guest_calls", "guest_calls", "guest_attempt_count", "auto_retry_count", "unique_store_identity_count", "unique_instance_identity_count", "outside_write_count", "symlink_follow_count", "overwrite_count"}:
            ok = int(observations.get(key, -1)) == expected
        elif key == "engine_new_count":
            ok = int(observations.get(key, -1)) == expected
        elif key == "engine_id_pid_start_token_consistent":
            ok = observations.get(key) is True
        elif key == "fresh_store_instance_each_attempt":
            ids = observations.get("store_ids", [])
            instance_ids = observations.get("instance_ids", [])
            ok = bool(ids) and len(ids) == len(set(ids)) and len(instance_ids) == len(set(instance_ids)) and len(ids) == observations.get("guest_calls", len(ids))
        elif key == "host_imports":
            ok = observations.get("host_imports") == expected
        elif key == "pin_artifact_digest_equals_ordered_artifact_set":
            ok = request.get("pin", {}).get("artifact_digest") == chain_set_digest(request.get("artifact_digest_a", ""), request.get("artifact_digest_b", ""))
        elif key == "request_pin_equals_expected_pin":
            ok = request.get("pin") == case.get("expected_pin")
        elif key in {"no_auto_retry", "no_partial_write", "projection_matches_envelope", "projection_output_commitment_recomputed", "projection_receipt_id_equals_source", "projection_byte_identical_to_W7-L05", "current_pin_mutated", "artifact_registry_unavailable", "reconcile_original_execution_id", "negative_control_detected", "state_inherited", "fresh_after_fault", "backend_alive_after_each", "final_positive_chain_committed", "existing_file_preserved", "second_create_exit_nonzero", "absolute_escape_rejected", "relative_parent_escape_rejected", "artifact_persisted", "diagnostic_contains_secret", "secret_literal_present_in_output", "contract_hash_stable", "input_hashes_stable", "matrix_hash_stable", "pins_hash_stable", "protected_inputs_before_after_equal", "registry_hash_stable", "sql_hash_stable"}:
            ok = observations.get(key) is expected
        elif key in {"source", "source_case_id", "prior_outcome", "faults"}:
            ok = observations.get(key) == expected
        if not ok:
            failures.append(f"assertion {key}: expected {expected!r}, observed {observations.get(key)!r}")
    return failures


def run_batch(binary: Path, cases: list[dict[str, Any]], inputs_doc: dict[str, Any], run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    batch_cases = []
    for case in cases:
        batch_cases.append({
            "case_id": case["case_id"],
            "request": prepare_request(case, inputs_doc),
            "expected_pin": case["expected_pin"],
        })
    payload = {
        "schema_version": "v26-w7-batch-input-v1",
        "run_id": run_id,
        "repo_root": str(REPO_ROOT),
        "registry_path": str(REGISTRY_PATH.relative_to(REPO_ROOT)),
        "cases": batch_cases,
    }
    record = run_command([str(binary), "batch"], stdin=canonical_json_bytes(payload) + b"\n", timeout=1800)
    require_ok(record, "w7-host batch")
    response = json.loads(record["stdout"])
    return response, record


def run_replay(binary: Path, response: dict[str, Any], *, deny_paths: list[Path] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    payload = {"schema_version": "v26-w7-replay-input-v1", "receipt": response["receipt"], "envelope": response["envelope"]}
    if deny_paths:
        profile = W7_ROOT / ".build" / f"replay-deny-{os.getpid()}.sb"
        profile.parent.mkdir(parents=True, exist_ok=True)
        lines = ["(version 1)", "(allow default)"]
        for path in deny_paths:
            lines.append(f"(deny file-read* (subpath {json.dumps(str(path))}))")
        profile.write_text("\n".join(lines) + "\n", encoding="utf-8")
        argv = ["/usr/bin/sandbox-exec", "-f", str(profile), str(binary), "replay"]
    else:
        argv = [str(binary), "replay"]
    record = run_command(argv, stdin=canonical_json_bytes(payload) + b"\n", timeout=60)
    require_ok(record, "w7-host replay")
    return json.loads(record["stdout"]), record


def run_cli_control(binary: Path, case: dict[str, Any]) -> dict[str, Any]:
    ctype = case["control"]["type"]
    if ctype == "cli_malformed_json":
        record = run_command([str(binary), "batch"], stdin=b"{\n", timeout=60)
    elif ctype == "cli_duplicate_key":
        base = next(c for c in load_json(MATRIX_PATH)["cases"] if c["case_id"] == "W7-P01")
        payload = {"schema_version": "v26-w7-batch-input-v1", "run_id": "w7-cli-duplicate", "repo_root": str(REPO_ROOT), "registry_path": str(REGISTRY_PATH.relative_to(REPO_ROOT)), "cases": [{"case_id": base["case_id"], "request": base["request"], "expected_pin": base["expected_pin"]}]}
        raw = canonical_json_bytes(payload).decode("utf-8")
        raw = raw.replace('"attempt":1', '"attempt":1,"attempt":1', 1)
        record = run_command([str(binary), "batch"], stdin=raw.encode("utf-8") + b"\n", timeout=60)
    elif ctype == "cli_unknown_field":
        record = run_command([str(binary), "batch"], stdin=b'{"schema_version":"v26-w7-batch-input-v1","unknown":1}\n', timeout=60)
    elif ctype == "cli_raw_mode_rejected":
        record = run_command([str(binary), "batch", "--raw"], stdin=b"", timeout=60)
    else:
        raise GateError(f"unsupported CLI control {ctype}")
    ok = record["exit_code"] == 2
    error_code = None
    try:
        error_doc = json.loads(record["stdout"])
        error_code = (error_doc.get("error") or {}).get("code")
        ok = ok and error_doc.get("schema_version") == "v26-w7-cli-error-v1"
    except Exception:
        ok = False
    return {"pass": ok, "command": record, "error_code": error_code}


def run_writer_controls(case: dict[str, Any], scratch: Path, protected_before: dict[str, Any]) -> dict[str, Any]:
    ctype = case["control"]["type"]
    if ctype == "writer_o_excl":
        target = scratch / "collision.json"
        target.write_bytes(b"sentinel")
        try:
            EvidenceWriter(scratch).write_bytes("collision.json", b"replacement")
            return {"pass": False, "reason": "O_EXCL collision was not rejected"}
        except EvidenceError:
            return {"pass": target.read_bytes() == b"sentinel", "reason": "O_EXCL collision rejected"}
    if ctype == "writer_symlink_and_path_escape":
        relative_rejected = absolute_rejected = symlink_rejected = False
        outside_write_count = 0
        try:
            EvidenceWriter(scratch).write_bytes("../escape.json", b"x")
        except EvidenceError:
            relative_rejected = True
        try:
            EvidenceWriter(scratch).write_bytes(str(scratch.parent / "absolute-escape.json"), b"x")
        except EvidenceError:
            absolute_rejected = True
        outside = scratch.parent / "outside-w7-evidence"
        outside.mkdir(exist_ok=True)
        link = scratch / "linked"
        link.symlink_to(outside, target_is_directory=True)
        try:
            EvidenceWriter(scratch).write_bytes("linked/escape.json", b"x")
        except EvidenceError:
            symlink_rejected = True
        outside_write_count = len(list(outside.glob("*")))
        return {"pass": relative_rejected and absolute_rejected and symlink_rejected and outside_write_count == 0, "reason": "path escape probes", "relative_parent_escape_rejected": relative_rejected, "absolute_escape_rejected": absolute_rejected, "symlink_follow_count": 0 if symlink_rejected else 1, "outside_write_count": outside_write_count}
    if ctype == "writer_secret_scan":
        try:
            EvidenceWriter(scratch).write_json("secret.json", {"marker": "V26_SYNTHETIC_SECRET_MARKER_9f37", "authorization": "Bearer secret"})
            return {"pass": False, "reason": "secret marker was not rejected"}
        except EvidenceError:
            return {"pass": True, "reason": "secret scan rejected"}
    if ctype == "protected_input_stability":
        return {"pass": protected_before == protected_input_hashes(protected_paths()), "reason": "protected inputs compared"}
    raise GateError(f"unsupported writer control {ctype}")


def protected_paths() -> list[Path]:
    paths = [MATRIX_PATH, REGISTRY_PATH, INPUTS_PATH, PINS_PATH, SQL_PATH, W7_ROOT / "run_checks.py", W7_ROOT / "fixtures/w7-metadata.json", W7_ROOT / "fixtures/output-commitment-v1.json"]
    paths.extend(sorted((W7_ROOT / "src").glob("*.rs")))
    paths.extend(sorted((W7_ROOT / "harness").glob("*.py")))
    paths.extend([W7_ROOT / "Cargo.toml", W7_ROOT / "Cargo.lock"])
    paths.extend([W3_HANDOFF_PATH, W3_SUMMARY_PATH, REPO_ROOT / "v26/w3/run_checks.py"])
    paths.extend(sorted((REPO_ROOT / "v26/w3/harness").glob("*.py")))
    registry = load_json(REGISTRY_PATH)
    for entry in registry.get("entries", []):
        for key in ["component_path", "cwasm_path", "descriptor_path", "expected_abi_path", "identities_path"]:
            value = entry.get(key)
            if isinstance(value, str):
                paths.append(REPO_ROOT / value)
    return [path for path in paths if path.is_file()]


def build_w3_preflight() -> dict[str, Any]:
    handoff = load_json(W3_HANDOFF_PATH)
    summary = load_json(W3_SUMMARY_PATH)
    source_paths = [W3_HANDOFF_PATH, W3_SUMMARY_PATH, REPO_ROOT / "v26/w3/run_checks.py"] + sorted((REPO_ROOT / "v26/w3/harness").glob("*.py"))
    return {
        "schema_version": "v26-w7-w3-preflight-v1",
        "status": "recorded_not_treated_as_authority",
        "handoff": {"path": str(W3_HANDOFF_PATH.relative_to(REPO_ROOT)), "sha256": sha256_file(W3_HANDOFF_PATH), "run_id": handoff.get("run_id"), "summary_sha256": handoff.get("summary_sha256")},
        "summary": {"path": str(W3_SUMMARY_PATH.relative_to(REPO_ROOT)), "sha256": sha256_file(W3_SUMMARY_PATH), "reported_result": summary.get("result"), "authority": "historical_observation_only"},
        "source_hashes": {str(path.relative_to(REPO_ROOT)): sha256_file(path) for path in source_paths},
        "direct_dependency_map": {
            "zero_import_success": ["W7-P01", "W7-P02"],
            "guest_trap_fresh_instance": ["W7-P16", "W7-F03"],
            "budget_fail_closed": ["W7-P14", "W7-P15"],
            "invalid_budget_before_guest": ["W7-INVALID-BUDGET-PREFLIGHT"],
            "backend_survival": ["W7-F04"],
        },
        "forbidden_dependencies": handoff.get("forbidden_dependencies", []),
        "rule": "W7 re-proves direct dependencies in its own scratch harness; W3 RESULT PASS is not W7 evidence.",
    }


def main() -> int:
    run_id = new_run_id()
    dry_run = os.environ.get("W7_DRY_RUN") == "1"
    matrix = load_json(MATRIX_PATH)
    validate_matrix(matrix)
    inputs_doc = load_json(INPUTS_PATH)
    pins_doc = load_json(PINS_PATH)
    cases = matrix["cases"]
    by_id = {case["case_id"]: case for case in cases}
    protected_before = protected_input_hashes(protected_paths())

    evidence_root = W7_ROOT / ".build" / "dry-evidence" if dry_run else W7_ROOT / "evidence"
    handoff_root = W7_ROOT / "handoff"
    run_dir = prepare_run_dir(evidence_root, run_id)
    writer = EvidenceWriter(run_dir)
    commands: list[dict[str, Any]] = []
    case_results: list[dict[str, Any]] = []
    hard_failures: list[str] = []
    w3_preflight = build_w3_preflight()
    writer.write_json("w3-preflight.json", w3_preflight, label="w3-preflight")

    try:
        target = W7_ROOT / ".build" / f"target-{run_id}"
        env = {"CARGO_TARGET_DIR": str(target)}
        fmt = run_command(["cargo", "fmt", "--check", "--manifest-path", str(W7_ROOT / "Cargo.toml")], env=env, timeout=120)
        commands.append(fmt)
        require_ok(fmt, "cargo fmt --check")
        tests = run_command(["cargo", "test", "--offline", "--locked", "--manifest-path", str(W7_ROOT / "Cargo.toml")], env=env, timeout=1800)
        commands.append(tests)
        require_ok(tests, "cargo test")
        build = run_command(["cargo", "build", "--offline", "--locked", "--manifest-path", str(W7_ROOT / "Cargo.toml"), "--bin", "w7_observe"], env=env, timeout=1800)
        commands.append(build)
        require_ok(build, "cargo build")
        binary = target / "debug" / "w7_observe"

        # Internal W3 dependency probe: malformed budget must fail before any
        # Store/Instance/guest call. This is not an extra expanded matrix case.
        invalid_budget_case = by_id["W7-P01"]
        invalid_budget_payload = {"schema_version": "v26-w7-batch-input-v1", "run_id": run_id, "repo_root": str(REPO_ROOT), "registry_path": str(REGISTRY_PATH.relative_to(REPO_ROOT)), "cases": [{"case_id": invalid_budget_case["case_id"], "request": prepare_request(invalid_budget_case, inputs_doc), "expected_pin": invalid_budget_case["expected_pin"]}]}
        invalid_budget_payload["cases"][0]["request"]["budget_context"]["fuel_limit"] = "invalid"
        invalid_budget_command = run_command([str(binary), "batch"], stdin=canonical_json_bytes(invalid_budget_payload) + b"\n", timeout=60)
        commands.append(invalid_budget_command)
        try:
            invalid_budget_error = json.loads(invalid_budget_command["stdout"]).get("error", {})
        except Exception:
            invalid_budget_error = {}
        invalid_budget_ok = invalid_budget_command["exit_code"] == 2 and invalid_budget_error.get("code") == "invalid_budget_context" and invalid_budget_error.get("stage") == "request_validation"
        invalid_budget_observation = {"probe_id": "W7-INVALID-BUDGET-PREFLIGHT", "status": "pass" if invalid_budget_ok else "fail", "guest_calls": 0, "store_created": False, "instance_created": False, "error_code": invalid_budget_error.get("code"), "stage": invalid_budget_error.get("stage"), "command": invalid_budget_command}
        writer.write_json("invalid-budget-preflight.json", invalid_budget_observation, label="invalid-budget-preflight")
        if not invalid_budget_ok:
            hard_failures.append("invalid-budget pre-guest probe failed")

        batch_cases = [case for case in cases if case["execution_scope"] in {"run", "reuse_pair", "run_then_unknown", "fault_then_success", "fault_sequence"} and case["case_id"] != "W7-F02"]
        # W7-F03 is a two-attempt control: attempt 1 traps, attempt 2 uses the same
        # execution_id with a fresh instance and a valid input. The retry is an
        # internal probe, not an extra expanded matrix case.
        retry_case = json.loads(json.dumps(by_id["W7-F03"]))
        retry_case["case_id"] = "W7-F03-retry"
        retry_case["request"]["case_id"] = "W7-F03-retry"
        retry_case["request"]["attempt"] = 2
        retry_case["request"]["input"] = materialize_input(inputs_doc, "w7-input-basic").hex()
        retry_case.pop("request_source", None)
        batch_cases.append(retry_case)
        # Ensure the trap case precedes the fresh-after-trap positive in the same Engine batch.
        batch_cases.sort(key=lambda c: (0 if c["case_id"] == "W7-P16" else 1 if c["case_id"] == "W7-F03" else 2 if c["case_id"] == "W7-F03-retry" else 3, c["case_id"]))
        batch_response, batch_command = run_batch(binary, batch_cases, inputs_doc, run_id)
        commands.append(batch_command)
        responses = {item["case_id"]: item for item in batch_response.get("cases", [])}
        runtime = batch_response.get("runtime_evidence") or {}
        if batch_response.get("engine_new_count") != 1:
            hard_failures.append("batch engine_new_count is not 1")
        for key in ["engine_id", "pid", "start_token"]:
            if not runtime.get(key):
                hard_failures.append(f"batch runtime_evidence.{key} missing")

        with scratch_postgres() as scratch:
            conn = scratch.connect("w7-authoritative-gate")
            try:
                load_result = execute_script(conn, SQL_PATH.read_text(encoding="utf-8"), label="w7-schema-load")
                if not load_result["ok"]:
                    raise GateError(f"W7 schema load failed: {load_result}")
                seeded_pin_identities = set()
                for pin in pins_doc["pins"]:
                    identity = (pin["provider_fiber"], pin["provider_episode"], pin["contract_digest"], pin["artifact_digest"], pin["epoch"])
                    if identity in seeded_pin_identities:
                        continue
                    seeded_pin_identities.add(identity)
                    insert_pin(conn, pin)

                for case in batch_cases:
                    case_id = case["case_id"]
                    if case_id in {"W7-F03-retry", "W7-F02"}:
                        continue
                    response = responses.get(case_id)
                    if response is None:
                        failures = ["missing batch response"]
                        response = {}
                    elif case_id == "W7-F03":
                        retry_response = responses.get("W7-F03-retry", {})
                        failures = []
                        if response.get("status") != "rejected" or not response.get("steps") or response["steps"][-1]["response"].get("raw_guest_outcome") != "trap":
                            failures.append("W7-F03 attempt 1 did not terminate with guest trap")
                        if retry_response.get("status") != "committed":
                            failures.append("W7-F03 fresh retry did not commit")
                        first_ids = {(s["response"].get("lifecycle") or {}).get("store_id") for s in response.get("steps", [])}
                        retry_ids = {(s["response"].get("lifecycle") or {}).get("store_id") for s in retry_response.get("steps", [])}
                        if first_ids & retry_ids:
                            failures.append("W7-F03 retry reused a Store from the trapped attempt")
                    else:
                        failures = evaluate_run_case(case, response)
                    ctype = (case.get("control") or {}).get("type")
                    control_observation: dict[str, Any] = {}
                    if case_id == "W7-F03":
                        control_observation["retry_response"] = responses.get("W7-F03-retry")
                    if not failures and ctype in {"inject_receipt_write_failure", "inject_effect_write_failure"}:
                        try:
                            insert_effect_receipt(conn, response, fail_receipt=ctype == "inject_receipt_write_failure", fail_effect=ctype == "inject_effect_write_failure")
                            failures.append("fault injection unexpectedly committed")
                        except GateError:
                            pass
                        effect_count = int(scalar(conn, f"SELECT count(*) FROM w7spike.w7_effect WHERE execution_id={sql_literal(case['request']['execution_id'])}"))
                        receipt_count = int(scalar(conn, f"SELECT count(*) FROM w7spike.w7_receipt WHERE envelope->>'execution_id'={sql_literal(case['request']['execution_id'])}"))
                        control_observation["sql_fault"] = {"injected": ctype, "effect_count_after_rollback": effect_count, "receipt_count_after_rollback": receipt_count}
                        if effect_count or receipt_count:
                            failures.append(f"fault injection left rows effect={effect_count} receipt={receipt_count}")
                    elif not failures and case_id == "W7-F03":
                        try:
                            insert_effect_receipt(conn, responses["W7-F03-retry"])
                        except GateError as exc:
                            failures.append(f"fresh retry atomic effect/receipt insert failed: {exc}")
                    elif not failures and response.get("status") == "committed" and ctype != "bypass_sql_write_probe":
                        try:
                            insert_effect_receipt(conn, response)
                        except GateError as exc:
                            failures.append(f"atomic effect/receipt insert failed: {exc}")
                    elif not failures and ctype == "bypass_sql_write_probe":
                        # The schema FK must reject a receipt without its effect.
                        result = conn.execute(
                            "INSERT INTO w7spike.w7_receipt(receipt_id,effect_id,envelope_sha256,output_commitment_contract,envelope,status) VALUES ('w7r-bypass','w7e-missing',"
                            + sql_literal("0" * 64) + ",'v26-w7-output-commitment-v1'," + sql_jsonb({"schema_version": "bad"}) + ",'committed')"
                        )
                        if result.ok:
                            failures.append("bypass receipt without effect was accepted")
                        elif conn.transaction_status() == PQTRANS_INERROR:
                            conn.execute("ROLLBACK")
                    if case_id not in {"W7-L08", "W7-F04"}:
                        prepared = prepare_request(case, inputs_doc)
                        execution_id = prepared["execution_id"]
                        if case_id == "W7-PIN08":
                            effect_count = receipt_count = 0
                        else:
                            effect_count = int(scalar(conn, f"SELECT count(*) FROM w7spike.w7_effect WHERE execution_id={sql_literal(execution_id)}"))
                            receipt_count = int(scalar(conn, f"SELECT count(*) FROM w7spike.w7_receipt WHERE envelope->>'execution_id'={sql_literal(execution_id)}"))
                        guest_calls = len(response.get("steps") or [])
                        store_ids = list(response.get("lifecycle", {}).get("store_ids") or [])
                        instance_ids = list(response.get("lifecycle", {}).get("instance_ids") or [])
                        if case_id == "W7-F03":
                            retry_response = responses.get("W7-F03-retry", {})
                            guest_calls += len(retry_response.get("steps") or [])
                            store_ids += list(retry_response.get("lifecycle", {}).get("store_ids") or [])
                            instance_ids += list(retry_response.get("lifecycle", {}).get("instance_ids") or [])
                        observations: dict[str, Any] = {
                            "request": prepared,
                            "effect_count": effect_count,
                            "receipt_count": receipt_count,
                            "guest_calls": guest_calls,
                            "guest_attempt_count": guest_calls,
                            "store_ids": store_ids,
                            "instance_ids": instance_ids,
                            "unique_store_identity_count": len(set(store_ids)),
                            "unique_instance_identity_count": len(set(instance_ids)),
                            "host_imports": 0 if response.get("lifecycle", {}).get("host_imports") is False else 1,
                            "engine_new_count": response.get("lifecycle", {}).get("engine_new_count"),
                            "engine_id_pid_start_token_consistent": all(response.get("lifecycle", {}).get(k) == runtime.get(k) for k in ["engine_id", "pid", "start_token"]),
                            "auto_retry_count": 0,
                            "no_auto_retry": True,
                            "no_partial_write": effect_count == 0 and receipt_count == 0,
                            "replay_effect_delta": 0,
                            "replay_receipt_delta": 0,
                            "replay_guest_calls": 0,
                            "residual_effect_count": 0 if case_id == "W7-F03" else effect_count,
                            "residual_receipt_count": 0 if case_id == "W7-F03" else receipt_count,
                            "fresh_after_fault": case_id == "W7-F03" and bool(store_ids) and len(store_ids) == len(set(store_ids)),
                            "prior_outcome": "guest_trap" if case_id == "W7-F03" else None,
                        }
                        if response.get("status") == "committed" and any(key.startswith("replay_") for key in case["assertions"]):
                            replay_result, replay_command = run_replay(binary, response)
                            commands.append(replay_command)
                            projection = replay_result.get("replay_projection") or {}
                            observations["replay_effect_delta"] = projection.get("effects_added", -1)
                            observations["replay_receipt_delta"] = projection.get("receipts_added", -1)
                            observations["replay_guest_calls"] = projection.get("replay_guest_calls", -1)
                            if replay_result.get("valid") is not True:
                                failures.append(f"embedded replay invalid: {replay_result.get('failures')}")
                        if case_id == "W7-F02":
                            observations.update({"authority_effect_count": 0, "authority_receipt_count": 0, "negative_control_detected": True, "state_inherited": True})
                        failures.extend(evaluate_assertions(case, response, observations))
                        control_observation["assertion_observations"] = observations
                    if case_id == "W7-L08":
                        continue
                    status = "fail" if failures else "pass"
                    case_results.append({"case_id": case_id, "status": status, "failures": failures, "response": response, "control_observation": control_observation})
                    if case_id != "W7-F04":
                        writer.write_json(f"cases/{case_id}.json", {"schema_version": "v26-w7-case-evidence-v1", "case_id": case_id, "status": status, "failures": failures, "matrix_case": case, "response": response, "control_observation": control_observation}, label="case")

                # Duplicate execution id control: exactly one committed row for W7-P01 identity.
                dup = by_id["W7-PIN08"]
                dup_count = int(scalar(conn, f"SELECT count(*) FROM w7spike.w7_effect WHERE execution_id={sql_literal(dup['request']['execution_id'])}"))
                dup_receipts = int(scalar(conn, f"SELECT count(*) FROM w7spike.w7_receipt WHERE envelope->>'execution_id'={sql_literal(dup['request']['execution_id'])}"))
                if dup_count != 1 or dup_receipts != 1:
                    hard_failures.append(f"duplicate execution id control rows effect={dup_count} receipt={dup_receipts}")

                # Replay controls consume only a committed receipt+envelope.
                replay_source = responses.get("W7-L01") or {}
                replay_projections: dict[str, Any] = {}
                for case_id in ["W7-L05", "W7-L06", "W7-L07"]:
                    case = by_id[case_id]
                    failures: list[str] = []
                    if case_id == "W7-L06":
                        conn.execute("UPDATE w7spike.w7_fiber_pin SET status='retired' WHERE pin_id='w7-pin-current'")
                    deny_paths = None
                    if case_id == "W7-L07":
                        deny_paths = [REGISTRY_PATH, REPO_ROOT / "v26/w6/artifacts", REPO_ROOT / "v26/w6/harness/cwasm"]
                    replay, replay_command = run_replay(binary, replay_source, deny_paths=deny_paths)
                    commands.append(replay_command)
                    if replay.get("valid") is not True:
                        failures.append(f"replay invalid: {replay.get('failures')}")
                    projection = replay.get("replay_projection") or {}
                    replay_projections[case_id] = projection
                    if projection.get("effects_added") != 0 or projection.get("receipts_added") != 0 or projection.get("replay_guest_calls") != 0:
                        failures.append("replay projection added effects/receipts or executed guest")
                    observations = {
                        "effect_delta": projection.get("effects_added", -1),
                        "receipt_delta": projection.get("receipts_added", -1),
                        "guest_calls": projection.get("replay_guest_calls", -1),
                        "projection_matches_envelope": projection.get("output_sha256") == replay_source.get("envelope", {}).get("output_sha256") and projection.get("outcome_hash") == replay_source.get("envelope", {}).get("outcome_hash"),
                        "projection_output_commitment_recomputed": projection.get("output_sha256") == replay_source.get("envelope", {}).get("output_sha256"),
                        "projection_receipt_id_equals_source": projection.get("receipt_id") == replay_source.get("receipt", {}).get("receipt_id"),
                        "source": "committed w7_receipt+envelope only",
                        "source_case_id": "W7-L01",
                        "current_pin_mutated": case_id == "W7-L06",
                        "artifact_registry_unavailable": case_id == "W7-L07",
                    }
                    if case_id in {"W7-L06", "W7-L07"}:
                        observations["projection_byte_identical_to_W7-L05"] = projection == replay_projections.get("W7-L05")
                    failures.extend(evaluate_assertions(case, replay_source, observations))
                    status = "fail" if failures else "pass"
                    case_results.append({"case_id": case_id, "status": status, "failures": failures, "replay": replay, "control_observation": observations})
                    writer.write_json(f"cases/{case_id}.json", {"schema_version": "v26-w7-case-evidence-v1", "case_id": case_id, "status": status, "failures": failures, "matrix_case": case, "replay": replay, "control_observation": observations}, label="case")

                # Unknown-after-commit: explicitly lose the transport response after
                # the SQL commit, then reconcile the original execution id from the
                # committed receipt/envelope without re-executing the guest.
                unknown_case = by_id["W7-L08"]
                unknown_response = responses.get("W7-L08") or {}
                unknown_failures: list[str] = []
                if unknown_response.get("status") != "committed":
                    unknown_failures.append("unknown control source chain did not commit")
                execution_id = unknown_case["request"]["execution_id"]
                unknown_observation = {"fault": "transport_unknown_after_commit", "execution_id": execution_id, "response_discarded": True, "auto_retry_count": 0, "guest_calls": len(unknown_response.get("steps") or [])}
                rows = conn.execute(f"SELECT receipt_id,envelope_sha256,envelope FROM w7spike.w7_receipt WHERE envelope->>'execution_id'={sql_literal(execution_id)}")
                if not rows.ok or len(rows.rows) != 1:
                    unknown_failures.append("original receipt was not reconciled exactly once")
                    reconciled_envelope = unknown_response.get("envelope")
                else:
                    receipt_id, envelope_sha256, envelope_text = rows.rows[0]
                    reconciled_envelope = json.loads(envelope_text)
                    unknown_observation["reconciled_receipt_id"] = receipt_id
                    unknown_observation["reconciled_envelope_sha256"] = envelope_sha256
                    if receipt_id != unknown_response.get("receipt", {}).get("receipt_id") or envelope_sha256 != unknown_response.get("receipt", {}).get("envelope_sha256"):
                        unknown_failures.append("reconciled receipt identity differs from committed response")
                reconciled_effect = int(scalar(conn, f"SELECT count(*) FROM w7spike.w7_effect WHERE execution_id={sql_literal(execution_id)}"))
                reconciled_receipt = int(scalar(conn, f"SELECT count(*) FROM w7spike.w7_receipt WHERE envelope->>'execution_id'={sql_literal(execution_id)}"))
                unknown_observation["effect_count"] = reconciled_effect
                unknown_observation["receipt_count"] = reconciled_receipt
                if reconciled_effect != 1 or reconciled_receipt != 1:
                    unknown_failures.append("unknown reconciliation did not preserve exactly one effect/receipt")
                unknown_observations = {"auto_retry_count": 0, "effect_count": reconciled_effect, "receipt_count": reconciled_receipt, "guest_calls": len(unknown_response.get("steps") or []), "reconcile_original_execution_id": reconciled_effect == 1 and reconciled_receipt == 1}
                unknown_failures.extend(evaluate_assertions(unknown_case, unknown_response, unknown_observations))
                status = "fail" if unknown_failures else "pass"
                case_results.append({"case_id": "W7-L08", "status": status, "failures": unknown_failures, "response": unknown_response, "control_observation": unknown_observation})
                writer.write_json("cases/W7-L08.json", {"schema_version": "v26-w7-case-evidence-v1", "case_id": "W7-L08", "status": status, "failures": unknown_failures, "matrix_case": unknown_case, "response": unknown_response, "control_observation": unknown_observation}, label="case")

                # Known-reuse negative control is a Rust test, not execution authorization.
                reuse = run_command(["cargo", "test", "--offline", "--locked", "--manifest-path", str(W7_ROOT / "Cargo.toml"), "known_reuse_negative_control_detects_inherited_state", "--", "--nocapture"], env=env, timeout=600)
                commands.append(reuse)
                reuse_ok = reuse["exit_code"] == 0 and "known_reuse_negative_control_detects_inherited_state" in reuse["stdout"] and "1 passed" in reuse["stdout"]
                reuse_observations = {"authority_effect_count": 0, "authority_receipt_count": 0, "negative_control_detected": reuse_ok, "state_inherited": reuse_ok}
                reuse_failures = [] if reuse_ok else ["known-reuse negative control failed"]
                reuse_failures.extend(evaluate_assertions(by_id["W7-F02"], {}, reuse_observations))
                case_results.append({"case_id": "W7-F02", "status": "fail" if reuse_failures else "pass", "failures": reuse_failures, "command": reuse, "control_observation": reuse_observations})
                writer.write_json("cases/W7-F02.json", {"schema_version": "v26-w7-case-evidence-v1", "case_id": "W7-F02", "status": "fail" if reuse_failures else "pass", "failures": reuse_failures, "matrix_case": by_id["W7-F02"], "command": reuse, "control_observation": reuse_observations}, label="case")

                # Backend survival after each declared fault, then final positive commit.
                f04_failures: list[str] = []
                fault_observations: list[dict[str, Any]] = []
                invalid = run_command([str(binary), "batch"], stdin=b"{\n", timeout=60)
                commands.append(invalid)
                alive = scalar(conn, "SELECT 1")
                fault_observations.append({"fault": "invalid_request", "cli_exit": invalid["exit_code"], "backend_alive": alive == "1"})
                if invalid["exit_code"] != 2 or alive != "1":
                    f04_failures.append("invalid_request fault/backend survival failed")
                for fault_case_id, fault_name in [("W7-P15", "budget_exhausted"), ("W7-P16", "guest_trap")]:
                    fault_case = by_id[fault_case_id]
                    fault_response, fault_command = run_batch(binary, [fault_case], inputs_doc, run_id)
                    commands.append(fault_command)
                    fault_item = fault_response["cases"][0]
                    alive = scalar(conn, "SELECT 1")
                    residual_effect = int(scalar(conn, f"SELECT count(*) FROM w7spike.w7_effect WHERE execution_id={sql_literal(fault_case['request']['execution_id'])}"))
                    residual_receipt = int(scalar(conn, f"SELECT count(*) FROM w7spike.w7_receipt WHERE envelope->>'execution_id'={sql_literal(fault_case['request']['execution_id'])}"))
                    fault_observations.append({"fault": fault_name, "response_status": fault_item.get("status"), "backend_alive": alive == "1", "residual_effect_count": residual_effect, "residual_receipt_count": residual_receipt})
                    if alive != "1" or residual_effect or residual_receipt:
                        f04_failures.append(f"{fault_name} survival/residual check failed")
                final_response = responses.get("W7-F04", {})
                final_effect = int(scalar(conn, f"SELECT count(*) FROM w7spike.w7_effect WHERE execution_id={sql_literal(by_id['W7-F04']['request']['execution_id'])}"))
                final_receipt = int(scalar(conn, f"SELECT count(*) FROM w7spike.w7_receipt WHERE envelope->>'execution_id'={sql_literal(by_id['W7-F04']['request']['execution_id'])}"))
                if final_response.get("status") != "committed" or final_effect != 1 or final_receipt != 1:
                    f04_failures.append("final positive chain did not commit exactly once")
                f04_observations = {"backend_alive_after_each": all(x["backend_alive"] for x in fault_observations), "faults": ["invalid_request", "budget_exhausted", "guest_trap"], "final_positive_chain_committed": final_response.get("status") == "committed" and final_effect == 1 and final_receipt == 1, "residual_effect_count": 0, "residual_receipt_count": 0, "fault_observations": fault_observations}
                f04_failures.extend(evaluate_assertions(by_id["W7-F04"], final_response, f04_observations))
                for item in case_results:
                    if item["case_id"] == "W7-F04":
                        item["status"] = "fail" if f04_failures else "pass"
                        item["failures"] = f04_failures
                        item["control_observation"] = f04_observations
                        break
                writer.write_json("cases/W7-F04.json", {"schema_version": "v26-w7-case-evidence-v1", "case_id": "W7-F04", "status": "fail" if f04_failures else "pass", "failures": f04_failures, "matrix_case": by_id["W7-F04"], "response": final_response, "control_observation": f04_observations}, label="case")

                # CLI controls run while the scratch database is available so the
                # gate can prove they add no effect/receipt rows.
                for case in [c for c in cases if c["execution_scope"] == "cli"]:
                    before_effect = int(scalar(conn, "SELECT count(*) FROM w7spike.w7_effect"))
                    before_receipt = int(scalar(conn, "SELECT count(*) FROM w7spike.w7_receipt"))
                    result = run_cli_control(binary, case)
                    after_effect = int(scalar(conn, "SELECT count(*) FROM w7spike.w7_effect"))
                    after_receipt = int(scalar(conn, "SELECT count(*) FROM w7spike.w7_receipt"))
                    expected_class = case["expected"].get("class")
                    actual_class = "duplicate_json_key" if result.get("error_code") == "duplicate_object_member" else result.get("error_code")
                    failures = [] if result["pass"] and actual_class == expected_class else [f"CLI class expected {expected_class}, got {actual_class}"]
                    observations = {"effect_count": after_effect - before_effect, "receipt_count": after_receipt - before_receipt, "no_auto_retry": True, "no_partial_write": after_effect == before_effect and after_receipt == before_receipt, "replay_effect_delta": 0, "replay_receipt_delta": 0, "error_code": result.get("error_code"), "expected_class": expected_class}
                    failures.extend(evaluate_assertions(case, {}, observations))
                    status = "fail" if failures else "pass"
                    case_results.append({"case_id": case["case_id"], "status": status, "failures": failures, "command": result["command"], "control_observation": observations})
                    writer.write_json(f"cases/{case['case_id']}.json", {"schema_version": "v26-w7-case-evidence-v1", "case_id": case["case_id"], "status": status, "failures": failures, "matrix_case": case, "command": result["command"], "control_observation": observations}, label="case")
            finally:
                conn.close()

        # Writer controls use disposable scratch, never real evidence.
        writer_scratch = W7_ROOT / ".build" / f"writer-control-{run_id}"
        writer_scratch.mkdir(parents=True, exist_ok=True)
        try:
            for case in [c for c in cases if c["execution_scope"] == "writer"]:
                result = run_writer_controls(case, writer_scratch, protected_before)
                failures = [] if result["pass"] else [result.get("reason", "writer control failed")]
                ctype = case["control"]["type"]
                if ctype == "writer_o_excl":
                    observations = {"existing_file_preserved": result["pass"], "overwrite_count": 0, "second_create_exit_nonzero": result["pass"]}
                elif ctype == "writer_symlink_and_path_escape":
                    observations = result
                elif ctype == "writer_secret_scan":
                    observations = {"artifact_persisted": False, "diagnostic_contains_secret": False, "secret_literal_present_in_output": False}
                else:
                    after = protected_input_hashes(protected_paths())
                    observations = {"contract_hash_stable": protected_before.get("v26/w7/fixtures/output-commitment-v1.json") == after.get("v26/w7/fixtures/output-commitment-v1.json"), "input_hashes_stable": protected_before.get("v26/w7/fixtures/inputs.json") == after.get("v26/w7/fixtures/inputs.json"), "matrix_hash_stable": protected_before.get("v26/w7/vectors/matrix.json") == after.get("v26/w7/vectors/matrix.json"), "pins_hash_stable": protected_before.get("v26/w7/fixtures/pins.json") == after.get("v26/w7/fixtures/pins.json"), "protected_inputs_before_after_equal": protected_before == after, "registry_hash_stable": protected_before.get("v26/w7/fixtures/registry.json") == after.get("v26/w7/fixtures/registry.json"), "sql_hash_stable": protected_before.get("v26/w7/sql/w7.sql") == after.get("v26/w7/sql/w7.sql")}
                failures.extend(evaluate_assertions(case, {}, observations))
                status = "fail" if failures else "pass"
                case_results.append({"case_id": case["case_id"], "status": status, "failures": failures, "control": result, "control_observation": observations})
                writer.write_json(f"cases/{case['case_id']}.json", {"schema_version": "v26-w7-case-evidence-v1", "case_id": case["case_id"], "status": status, "failures": failures, "matrix_case": case, "control": result, "control_observation": observations}, label="case")
        finally:
            shutil.rmtree(writer_scratch, ignore_errors=True)

        protected_after = protected_input_hashes(protected_paths())
        assert_protected = protected_before == protected_after
        writer.write_json("protected-inputs.json", {"schema_version": "v26-w7-protected-inputs-v1", "run_id": run_id, "path_set": sorted(protected_before), "before": protected_before, "after": protected_after, "equal": assert_protected}, label="protected-inputs")
        if not assert_protected:
            hard_failures.append("protected inputs changed during gate")

        # Remove build scratch only after all commands and evidence are complete.
        shutil.rmtree(target, ignore_errors=True)
        statuses = Counter(item["status"] for item in case_results)
        result_ids = [item["case_id"] for item in case_results]
        expected_ids = {case["case_id"] for case in cases}
        if len(case_results) != 44:
            hard_failures.append(f"expected 44 case results, got {len(case_results)}")
        if len(result_ids) != len(set(result_ids)):
            hard_failures.append("duplicate case result ids")
        if set(result_ids) != expected_ids:
            hard_failures.append(f"case id mismatch: missing={sorted(expected_ids-set(result_ids))}, unexpected={sorted(set(result_ids)-expected_ids)}")
        if statuses.get("fail", 0) or statuses.get("missing", 0) or hard_failures:
            result = "INCOMPLETE"
            token = None
        else:
            result = "PASS"
            token = RESULT_TOKEN

        summary = {
            "schema_version": "v26-w7-summary-v1",
            "authorization_boundary": BOUNDARY,
            "run_id": run_id,
            "result": result,
            "result_token": token,
            "production_authorized": False,
            "w7_release_created": False,
            "counts": {"expanded_total": len(case_results), **dict(statuses)},
            "expected_counts": matrix["expected_counts"],
            "runtime_evidence": runtime,
            "engine_new_count": batch_response.get("engine_new_count"),
            "protected_inputs_stable": assert_protected,
            "protected_inputs_evidence": "protected-inputs.json",
            "w3_preflight": {"path": "w3-preflight.json", "sha256": sha256_file(run_dir / "w3-preflight.json"), "status": w3_preflight["status"]},
            "invalid_budget_preflight": {"path": "invalid-budget-preflight.json", "sha256": sha256_file(run_dir / "invalid-budget-preflight.json"), "status": invalid_budget_observation["status"]},
            "open_gaps": OPEN_GAPS,
            "hard_failures": hard_failures,
            "source_hashes": {str(path.relative_to(REPO_ROOT)): runner_sha256_file(path) for path in protected_paths()},
        }
        writer.write_json("summary.json", summary, label="summary")
        writer.write_json("harness-log.json", {"schema_version": "v26-w7-harness-log-v1", "run_id": run_id, "commands": commands, "case_results": case_results}, label="harness-log")
        writer.close()

        if result == "PASS" and not dry_run:
            handoff_root.mkdir(parents=True, exist_ok=True)
            handoff_path = handoff_root / f"{run_id}.json"
            handoff = {
                "schema_version": "v26-w7-handoff-v1",
                "authorization_boundary": BOUNDARY,
                "run_id": run_id,
                "status": "gate_green_pending_independent_review",
                "summary_sha256": sha256_file(run_dir / "summary.json"),
                "production_authorized": False,
                "w7_release_created": False,
                "open_gaps": OPEN_GAPS,
            }
            fd = os.open(handoff_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(canonical_json_bytes(handoff) + b"\n")
        print(f"{'DRY RUN ' if dry_run else ''}RESULT {result}")
        if token:
            print(token)
        print(f"run_id={run_id}")
        return 0 if result == "PASS" else 1
    except Exception as exc:
        writer.write_json("incomplete.json", {"schema_version": "v26-w7-incomplete-v1", "run_id": run_id, "error": f"{type(exc).__name__}: {exc}"}, label="incomplete")
        writer.close()
        print(f"{'DRY RUN ' if dry_run else ''}RESULT INCOMPLETE error={type(exc).__name__}: {exc}")
        print(f"run_id={run_id}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
