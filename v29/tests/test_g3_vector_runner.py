#!/usr/bin/env python3
"""Executable gate for the G3 OA/ES vector-bound runner first batch."""
from __future__ import annotations

import copy
import json
import shutil
import stat
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29 import g3_evidence  # noqa: E402
from v29.g3_vector_runner import (  # noqa: E402
    IMPLEMENTED_VECTOR_IDS,
    MANIFEST_PATH,
    RUNNER_IDENTITY,
    VectorRunnerError,
    build_vector_documents,
    load_vector_freeze,
    run_vector_batch,
    runner_sha256,
)

CASES = 0
FIRST_BATCH = set(IMPLEMENTED_VECTOR_IDS)
EXPECTED_PASS = FIRST_BATCH


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def write_json(path: Path, document: dict) -> None:
    path.write_text(json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")


def fixture_root() -> tuple[tempfile.TemporaryDirectory, Path]:
    temporary = tempfile.TemporaryDirectory(prefix="v29-g3-vector-freeze-test-")
    root = Path(temporary.name)
    for relative in (MANIFEST_PATH, Path("docs/designs/v29-g0/vectors/es.json"), Path("docs/designs/v29-g0/vectors/oa.json")):
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, destination)
    return temporary, root


def expect_freeze_failure(label: str, mutate, needle: str) -> None:
    temporary, root = fixture_root()
    try:
        manifest_path = root / MANIFEST_PATH
        document = json.loads(manifest_path.read_text(encoding="utf-8"))
        mutate(document, root)
        write_json(manifest_path, document)
        try:
            load_vector_freeze(root)
        except VectorRunnerError as exc:
            check(needle in str(exc), f"{label}: expected {needle!r} in {exc!r}")
        else:
            check(False, label + ": invalid freeze input was accepted")
    finally:
        temporary.cleanup()


def vector_row(document: dict, vector_id: str) -> dict:
    return next(row for row in document["vectors"] if row["vector_id"] == vector_id)


def check_freeze_fail_closed() -> None:
    freeze = load_vector_freeze(ROOT)
    check(len(freeze["rows"]) == 23, "freeze loader binds 23 vectors")
    check(sum(row["g3_requirement"] == "required" for row in freeze["rows"]) == 21,
          "freeze loader binds 21 required vectors")
    check(sum(row["g3_requirement"] == "deferred" for row in freeze["rows"]) == 2,
          "freeze loader binds two deferred vectors")

    def digest_tamper(document: dict, _root: Path) -> None:
        row = vector_row(document, "ES-REPLAY-001")
        row["vector_digest"] = "0" + row["vector_digest"][1:]

    expect_freeze_failure("digest tamper", digest_tamper, "vector digest mismatch")

    def unknown_id(document: dict, _root: Path) -> None:
        vector_row(document, "ES-REPLAY-001")["vector_id"] = "XX-UNKNOWN-001"

    expect_freeze_failure("unknown vector id", unknown_id, "unknown vector id")

    def missing_id(document: dict, _root: Path) -> None:
        document["vectors"] = [row for row in document["vectors"] if row["vector_id"] != "ES-REPLAY-001"]

    expect_freeze_failure("missing vector id", missing_id, "missing vector id")

    def duplicate_id(document: dict, _root: Path) -> None:
        document["vectors"].append(dict(document["vectors"][0]))

    expect_freeze_failure("duplicate vector id", duplicate_id, "duplicate vector id")

    def family_sha_tamper(document: dict, _root: Path) -> None:
        row = vector_row(document, "ES-CONFLICT-001")
        row["family_file_sha256"] = "0" + row["family_file_sha256"][1:]

    expect_freeze_failure("family sha tamper", family_sha_tamper, "family file sha256 mismatch")


def check_positive_batch() -> dict:
    run_id = "test-g3v-" + uuid.uuid4().hex
    outcome = run_vector_batch(run_id)
    documents = outcome["documents"]
    by_id = {document["vector_id"]: document for document in documents}
    counts = outcome["public"]["counts"]
    check(len(documents) == 23, "runner emits one independent result document for each vector")
    check(counts == {"pass": 21, "fail": 0, "not_run": 0, "not_applicable": 2},
          f"settlement-projection-batch status partition mismatch: {counts}")
    check({document["vector_id"] for document in documents if document["status"] == "pass"} == EXPECTED_PASS,
          "exactly twenty-one implemented lanes pass with no required lane left not_run")
    check(sum(1 for document in documents if document["g3_requirement"] == "required" and document["status"] == "not_run") == 0,
          "no required vector remains not_run")
    check({document["vector_id"] for document in documents if document["status"] == "not_applicable"} == {"OA-CANCEL-001", "OA-RESTORE-001"},
          "two deferred vectors remain not_applicable")

    freeze = load_vector_freeze(ROOT)
    for document in documents:
        check(document["manifest_sha256"] == freeze["manifest_sha256"], document["vector_id"] + " manifest sha binding")
        check(document["runner_identity"] == RUNNER_IDENTITY, document["vector_id"] + " runner identity binding")
        check(document["runner_sha256"] == runner_sha256(), document["vector_id"] + " runner sha binding")
        source = freeze["source_vectors"][document["vector_id"]]
        assertion_count = len(source["expected"].get("assertions") or [])
        forbidden_count = len(source["expected"].get("forbidden") or [])
        check([row["index"] for row in document["assertions"]] == list(range(assertion_count)),
              document["vector_id"] + " assertions use exact frozen row indices")
        check([row["index"] for row in document["forbidden_probes"]] == list(range(forbidden_count)),
              document["vector_id"] + " forbidden probes use exact frozen row indices")
        g3_evidence.validate_vector_result(document)
        check("observation_window" in document["write_tally"], document["vector_id"] + " write observation window present")

    for vector_id in ("ES-CANON-001", "ES-VERSION-001"):
        lane = by_id[vector_id]["lane_evidence"]
        check(lane.get("g1_runner_identity") == "v29-g1-vector-runner-v1",
              vector_id + " is bound to the real frozen G1 runner identity")
        check(len(str(lane.get("g1_execution_digest"))) == 64 and len(str(lane.get("g1_result_digest"))) == 64,
              vector_id + " carries real G1 execution/result digests")
        check(lane.get("g1_result") == "pass", vector_id + " does not masquerade a failed G1 result as pass")

    replay = by_id["ES-REPLAY-001"]
    check(replay["lane_evidence"].get("byte_exact_replay") is True, "exact replay responses are byte-exact")
    check(replay["lane_evidence"].get("cross_principal_probe", {}).get("disposition") != "replay",
          "cross-principal probe is not replay")
    check(replay["write_tally"]["total_row_write_delta"] == 0, "exact replay has zero additional writes")
    conflict = by_id["ES-CONFLICT-001"]
    check(conflict["observed_result"]["disposition"] == "conflict", "conflict disposition observed")
    check(conflict["write_tally"]["total_row_write_delta"] == 0, "conflict has zero writes")
    stale = by_id["ES-STALE-001"]
    check(stale["observed_result"]["disposition"] == "stale" and stale["observed_result"]["error_code"] == "stale_generation",
          "stale disposition/error observed")
    check(stale["write_tally"]["total_row_write_delta"] == 0, "stale has zero writes")

    boundary = by_id["ES-BOUNDARY-001"]
    check(boundary["status"] == "pass", "ES boundary lane passes")
    boundary_evidence = boundary["lane_evidence"]
    check(len(boundary_evidence["positive"]["after_second"]["boundaries"]) == 1 and
          boundary_evidence["positive"]["second_code"] == 4 and
          boundary_evidence["positive"]["recovery_request_boundary_write"] is False,
          "ES boundary positive replay is read-only and exactly one boundary is durable")
    check(boundary_evidence["ack_loss"]["lost_code"] == 3 and
          boundary_evidence["ack_loss"]["recovery_code"] == 4 and
          len(boundary_evidence["ack_loss"]["after_recovery"]["boundaries"]) == 1,
          "ES boundary ACK-loss recovery is exact read-only replay without a second boundary")
    check(boundary_evidence["definite_rollback"]["rollback"]["reason"] == "pre_commit_fault" and
          boundary_evidence["definite_rollback"]["retry"]["reason"] == "missing_outstanding_authority" and
          len(boundary_evidence["definite_rollback"]["after_retry"]["boundaries"]) == 0,
          "ES boundary definite rollback leaves the permit recovery-only")
    check(boundary["write_tally"]["delta_counts"]["dispatch_boundaries"] == 1 and
          len(boundary["write_tally"]["sub_windows"]) == 3,
          "ES boundary write tally pins one boundary plus rollback/stale sub-windows")

    outcome_doc = by_id["ES-OUTCOME-001"]
    check(outcome_doc["status"] == "pass", "ES outcome lane passes")
    outcome_doc_evidence = outcome_doc["lane_evidence"]
    check(outcome_doc_evidence["early_settle"]["reason"] == "outcome_receipt_missing" and
          outcome_doc["write_tally"]["sub_windows"][0]["write_detected"] is False,
          "ES outcome settle before a visible receipt is outcome_receipt_missing zero-write")
    check(len(outcome_doc_evidence["after_record"]["outcome_receipts"]) == 1 and
          len(outcome_doc_evidence["after_record"]["settle_receipts"]) == 0 and
          outcome_doc_evidence["after_record"]["record"]["core_state"] == "RECEIPTED",
          "ES outcome record_outcome writes one visible receipt and does not settle")
    check(len(outcome_doc_evidence["after_settle"]["settle_receipts"]) == 1 and
          outcome_doc_evidence["after_settle"]["settle_receipts"][0]["outcome_receipt_id"] ==
          outcome_doc_evidence["after_record"]["outcome_receipts"][0]["outcome_receipt_id"] and
          outcome_doc_evidence["after_settle"]["record"]["core_state"] == "SETTLED",
          "ES outcome settle writes one receipt consuming the same visible outcome receipt")
    check(outcome_doc_evidence["replay"]["status"] == "Replay" and
          outcome_doc["write_tally"]["sub_windows"][3]["write_detected"] is False and
          len(outcome_doc_evidence["after_replay"]["settle_receipts"]) == 1 and
          outcome_doc_evidence["callback_order"] == [20, 21, 23, 31, 23, 23],
          "ES outcome exact replay adds no write and callback order is claim/boundary/settle-refusal/receipt/settle/replay")
    check(outcome_doc["write_tally"]["expectation_met"] is True and
          len(outcome_doc["write_tally"]["sub_windows"]) == 4,
          "ES outcome write tally proves ordered single writers")

    retry = by_id["ES-RETRY-001"]
    check(retry["status"] == "pass", "ES retry-policy lane passes")
    check(retry["missing_assertion_indices"] == [] and retry["missing_forbidden_indices"] == [],
          "ES retry-policy assertion/forbidden frozen indices are fully covered")
    check(all(row["status"] == "pass" for row in retry["assertions"] + retry["forbidden_probes"]),
          "ES retry-policy assertion and forbidden rows all pass")
    retry_evidence = retry["lane_evidence"]
    check(retry_evidence["valid_control"]["reason"] == "stale_owner" and
          retry_evidence["exact_shape_rejection"]["reason"] == "malformed_request" and
          retry_evidence["descriptor_rejection"]["reason"] == "malformed_request",
          "native valid control reaches SQL while both ledger-key-only retry policies are rejected by the closed parser")
    check(retry_evidence["sql_negative"]["rejected_by_retry_policy_check"] is True and
          retry_evidence["sql_negative"]["error"]["pgcode"] == "23514" and
          retry_evidence["sql_negative"]["error"]["constraint_name"] == "execution_records_retry_policy_v1",
          "schema_v3 execution_records retry_policy CHECK independently rejects the adapter-inferred ledger-key-only policy")
    check(retry_evidence["callback_delta_after_valid_control"] == 0 and
          retry_evidence["transaction_delta_after_valid_control"] == 0,
          "forbidden retry-policy parse rejection happens before any new ledger callback or transaction")
    check(all(value == 0 for value in retry_evidence["identity_counts_after"].values()) and
          retry["write_tally"]["write_detected"] is False and
          retry["write_tally"]["total_row_write_delta"] == 0 and
          retry["write_tally"]["expectation_met"] is True,
          "ES retry-policy lane has zero durable writes and opens no attempt")
    frame_probe = retry_evidence["frame_probe"]["parsed"]
    check(frame_probe["operation_acquire"].startswith("rejected:") and
          frame_probe["operation_inspect"].startswith("rejected:") and
          frame_probe["operation_invoke_control"] == "accepted",
          "real v1 process-frame parser rejects acquire/inspect while retaining invoke")
    check(frame_probe["attempt1_reservation_on_attempt2"].startswith("rejected:BoundaryExecutionMismatch") and
          frame_probe["attempt2_reservation"] == "v25:frame-probe-exec:2",
          "real executor boundary rejects reuse of an attempt-1 reservation on attempt 2")
    check(retry["external_io"]["observed_count"] == 0,
          "ES retry-policy observes zero external IO")

    retry_mismatch = by_id["ES-RETRY-002"]
    check(retry_mismatch["status"] == "pass", "ES retry wire-key mismatch lane passes")
    check(retry_mismatch["missing_assertion_indices"] == [] and retry_mismatch["missing_forbidden_indices"] == [],
          "ES retry wire-key assertion/forbidden frozen indices are fully covered")
    check(all(row["status"] == "pass" for row in retry_mismatch["assertions"] + retry_mismatch["forbidden_probes"]),
          "ES retry wire-key assertion and forbidden rows all pass")
    mismatch_evidence = retry_mismatch["lane_evidence"]
    check(mismatch_evidence["response"]["error"]["code"] == "wire_key_bytes_differ" and
          mismatch_evidence["response"]["ok"] is False and
          mismatch_evidence["exact_refusal_replay"]["error"]["code"] == "wire_key_bytes_differ",
          "production new_attempt_policy_apply rejects differing wire-key bytes twice as Invalid wire_key_bytes_differ")
    check(mismatch_evidence["scoped_counts"] == {"execution_records": 1, "attempt2_records": 0,
                                                 "dispatch_boundaries": 0, "new_attempt_authorizations": 0},
          "wire-key refusal writes zero authorization, new execution attempt, or boundary")
    check(mismatch_evidence["binding"]["wire_key_field"] == "reservation" and
          mismatch_evidence["binding"]["peer_promise"] == "same_key_non_repetition" and
          len(mismatch_evidence["descriptor_digest"]) == 64 and
          mismatch_evidence["prior_wire_canonical_sha256"] != mismatch_evidence["next_wire_canonical_sha256"],
          "wire-key mismatch lane binds exact descriptor digest, closed peer promise, and exact distinct wire bytes")
    check(retry_mismatch["write_tally"]["write_detected"] is False and
          retry_mismatch["write_tally"]["total_row_write_delta"] == 0 and
          len(retry_mismatch["write_tally"].get("sub_windows", [])) == 1 and
          retry_mismatch["write_tally"]["sub_windows"][0]["write_detected"] is False and
          retry_mismatch["write_tally"]["expectation_met"] is True,
          "wire-key refusal and exact-refusal replay windows are both zero-write")
    check(retry_mismatch["external_io"]["observed_count"] == 0,
          "ES retry wire-key lane observes zero external IO")

    retry_open = by_id["ES-RETRY-003"]
    check(retry_open["status"] == "pass", "ES trusted-known-not-sent retry lane passes")
    check(retry_open["missing_assertion_indices"] == [] and retry_open["missing_forbidden_indices"] == [],
          "ES trusted-known-not-sent assertion/forbidden frozen indices are fully covered")
    check(all(row["status"] == "pass" for row in retry_open["assertions"] + retry_open["forbidden_probes"]),
          "ES trusted-known-not-sent assertion and forbidden rows all pass")
    open_evidence = retry_open["lane_evidence"]
    check(open_evidence["policy_response"]["disposition"] == "committed" and
          open_evidence["policy_response"]["authorization"]["state"] == "issued",
          "production policy commit issues durable retry authorization")
    check(open_evidence["claim"]["status"] == "Committed" and
          open_evidence["positive_counts"] == {"execution_records": 2, "attempt2_records": 1,
                                               "dispatch_boundaries": 0, "new_attempt_authorizations": 1} and
          open_evidence["authorization_states"] == ["consumed"] and
          open_evidence["trusted_facts_after"]["obligation_before"] == ["planned", 2],
          "explicit attempt>1 claim redeems authorization through obligation CAS into exactly one new execution row")
    check(open_evidence["repeat_claim_after_redemption"]["status"] == "Invalid" and
          open_evidence["positive_counts"]["attempt2_records"] == 1,
          "ACK-loss/repeat evidence does not automatically open another retry")
    check(open_evidence["trusted_facts_before"]["prior_core_state"] == "SETTLED" and
          open_evidence["trusted_facts_before"]["prior_outcome"] == "known_not_sent" and
          open_evidence["trusted_facts_before"]["visible_compatible_known_not_sent_evidence"] == 1 and
          open_evidence["trusted_facts_before"]["unreadable_evidence"] == 0 and
          open_evidence["trusted_facts_before"]["prior_boundary_count"] == 0 and
          open_evidence["trusted_facts_before"]["restore_epoch_count"] == 0 and
          open_evidence["trusted_facts_before"]["owner_generation_gap_free"] is True,
          "positive retry is based on trusted visible compatible negative evidence without restore or owner-generation ambiguity")
    check(open_evidence["send_uncertain_control"]["error"]["code"] == "invalid_state" and
          open_evidence["peer_satisfied_control"]["error"]["code"] == "invalid_state" and
          open_evidence["absent_evidence_control"]["error"]["code"] == "invalid_state",
          "send_uncertain, peer-satisfied, and absent-evidence controls refuse authorization")
    check(open_evidence["missing_authorization_claim"]["status"] == "Invalid" and
          open_evidence["missing_authorization_claim"]["reason"] == "missing_new_attempt_authorization",
          "attempt>1 claim without durable authorization is refused")
    check(open_evidence["missing_cas_control"]["status"] == "Invalid" and
          open_evidence["missing_cas_control"]["reason"] == "retry_obligation_cas_required",
          "attempt>1 redemption cannot bypass explicit obligation CAS inputs")
    check(open_evidence["frame_probe"]["parsed"]["operation_acquire"].startswith("rejected:") and
          open_evidence["frame_probe"]["parsed"]["operation_inspect"].startswith("rejected:") and
          open_evidence["frame_probe"]["parsed"]["operation_invoke_control"] == "accepted",
          "trusted retry lane independently proves acquire/inspect remain outside v1 frames")
    sub_windows = retry_open["write_tally"].get("sub_windows", [])
    check(len(sub_windows) == 7 and
          sub_windows[0]["write_detected"] is True and
          sub_windows[1]["write_detected"] is False and
          sub_windows[2]["write_detected"] is True and
          all(window["write_detected"] is False for window in sub_windows[3:]) and
          retry_open["write_tally"]["expectation_met"] is True,
          "trusted retry write tally separates authorization, replay/CAS-refusal, redemption, and negative-control windows")
    check(retry_open["external_io"]["observed_count"] == 0,
          "ES trusted-known-not-sent lane observes zero external IO")

    unknown = by_id["ES-UNKNOWN-001"]
    check(unknown["status"] == "pass" and unknown["missing_assertion_indices"] == [] and unknown["missing_forbidden_indices"] == [],
          "ES send_uncertain projection lane passes with all frozen indices covered")
    check(all(row["status"] == "pass" for row in unknown["assertions"] + unknown["forbidden_probes"]),
          "ES send_uncertain assertion and forbidden rows all pass")
    unknown_evidence = unknown["lane_evidence"]
    check(unknown_evidence["real_tool_call"] == {"kind": "tool_call", "initial_status": "claimed"} and
          unknown_evidence["effect_status"] == "unknown" and
          unknown_evidence["projection_replay"] == "replay",
          "ES send_uncertain uses a real claimed Cordis tool_call, projects unknown, and repeats as replay")
    check(unknown_evidence["deterministic_debt"]["debt_open"] == 1 and
          unknown_evidence["deterministic_debt"]["execution_debts"] == 1 and
          unknown_evidence["deterministic_debt"]["retry_count"] == 0 and
          unknown_evidence["deterministic_debt"]["new_attempt_authorizations"] == 0,
          "ES send_uncertain creates exactly one deterministic open execution debt and no retry")
    check(unknown["write_tally"]["write_detected"] is False and
          unknown["write_tally"]["total_row_write_delta"] == 0 and
          unknown["write_tally"]["expectation_met"] is True and
          unknown["write_tally"]["sub_windows"][0]["write_detected"] is True,
          "ES send_uncertain write tally separates the first projection transaction from the zero-write repeat window")
    check(unknown["external_io"]["observed_count"] == 0,
          "ES send_uncertain projection observes zero external IO")

    oa_cas = by_id["OA-CLAIM-CAS-001"]
    es_cas = by_id["ES-CLAIM-CAS-001"]
    check(oa_cas["status"] == "pass" and es_cas["status"] == "pass",
          "both OA and ES claim-CAS lanes pass")
    check(oa_cas["missing_assertion_indices"] == [] and es_cas["missing_assertion_indices"] == [] and
          oa_cas["missing_forbidden_indices"] == [] and es_cas["missing_forbidden_indices"] == [],
          "claim-CAS assertion/forbidden frozen indices are fully covered")
    check(all(row["status"] == "pass" for row in oa_cas["assertions"] + oa_cas["forbidden_probes"]) and
          all(row["status"] == "pass" for row in es_cas["assertions"] + es_cas["forbidden_probes"]),
          "claim-CAS assertion and forbidden rows all pass")
    check(oa_cas["lane_evidence"].get("shared_physical_evidence") is True and
          es_cas["lane_evidence"].get("shared_physical_evidence") is True and
          oa_cas["lane_evidence"]["claim_first"] == es_cas["lane_evidence"]["claim_first"] and
          oa_cas["lane_evidence"]["not_sent_first"] == es_cas["lane_evidence"]["not_sent_first"],
          "OA and ES claim-CAS share the same physical race evidence while emitting separate vector mappings")
    for vector_id, cas in (("OA-CLAIM-CAS-001", oa_cas), ("ES-CLAIM-CAS-001", es_cas)):
        claim_first = cas["lane_evidence"]["claim_first"]
        not_sent_first = cas["lane_evidence"]["not_sent_first"]
        check(claim_first["claim"]["status"] == "Committed" and
              claim_first["mark"]["disposition"] == "stale" and
              claim_first["mark"]["error"]["code"] == "stale_generation" and
              claim_first["final_scoped"]["obligation"] == ["planned", 2] and
              claim_first["final_scoped"]["counts"]["execution_records"] == 1 and
              claim_first["final_scoped"]["counts"]["dispatch_boundaries"] == 0,
              vector_id + " claim-first direction has exactly one committed claim winner and a stale zero-write not-sent loser")
        check(not_sent_first["mark"]["disposition"] == "committed" and
              not_sent_first["mark"]["obligation"]["state"] == "resolved_not_sent" and
              not_sent_first["mark"]["obligation"]["generation"] == 2 and
              not_sent_first["claim"]["status"] == "Invalid" and
              not_sent_first["claim"]["reason"] == "stale_obligation_generation" and
              not_sent_first["final_scoped"]["obligation"] == ["resolved_not_sent", 2] and
              not_sent_first["final_scoped"]["counts"]["execution_records"] == 0,
              vector_id + " not-sent-first direction has exactly one negative-fact winner and a stale zero-write claim loser")
        check(claim_first["lock_barrier_ok"] is True and not_sent_first["lock_barrier_ok"] is True and
              claim_first["lock_evidence"]["database_barrier_confirmed"] is True and
              not_sent_first["lock_evidence"]["database_barrier_confirmed"] is True,
              vector_id + " both directions use database-confirmed PostgreSQL row-lock barriers")
        check(len(cas["write_tally"].get("sub_windows", [])) == 4 and
              cas["write_tally"]["sub_windows"][0]["write_detected"] is True and
              cas["write_tally"]["sub_windows"][1]["write_detected"] is False and
              cas["write_tally"]["sub_windows"][2]["write_detected"] is True and
              cas["write_tally"]["sub_windows"][3]["write_detected"] is False and
              cas["write_tally"]["expectation_met"] is True,
              vector_id + " write tally separates winner and loser windows with both loser windows zero")
        check(cas["external_io"]["observed_count"] == 0,
              vector_id + " observes zero external IO")

    admit = by_id["OA-ADMIT-001"]
    check(admit["observed_result"] == {"disposition": "committed", "error_code": "approval_invalid"},
          "OA admission observes committed approval_invalid")
    check(admit["lane_evidence"].get("sub_lane_details") == ["approval_missing", "approval_revoked", "approval_expired"],
          "OA admission covers missing, revoked and expired approval sub-lanes")
    check(len(admit["write_tally"].get("sub_windows", [])) == 3,
          "OA admission write tally carries one atomic observation sub-window per approval-invalid sub-lane")
    admit_replay = by_id["OA-ADMIT-REPLAY-001"]
    check(admit_replay["observed_result"]["disposition"] == "replay", "OA admission exact replay is observed")
    check(admit_replay["write_tally"]["total_row_write_delta"] == 0,
          "OA admission exact replay/conflict window has zero additional writes")
    check(admit_replay["lane_evidence"].get("cross_principal_probe", {}).get("disposition") != "replay",
          "OA admission replay does not cross principals")
    approval = by_id["OA-APPROVAL-001"]
    check(approval["lane_evidence"].get("revoke_first", {}).get("blocked_boundary_detail") == "approval_revoked",
          "revoke-first serialization leaves the later boundary revoked")
    check(approval["lane_evidence"].get("boundary_first", {}).get("blocked_revoke_state") == "already_crossed",
          "boundary-first serialization makes the later revoke already_crossed")
    check(approval["status"] == "pass" and approval["missing_assertion_indices"] == [],
          "OA approval passes with the real caller-side commit-invisible unknown witness")
    check(approval["assertions"][2]["status"] == "pass",
          "OA approval assertion index 2 itself passes")
    commit_evidence = approval["assertions"][2]["evidence"]
    check(commit_evidence.get("fabricated") is False,
          "commit-invisible approval evidence is not fabricated")
    production_invocation = commit_evidence.get("production_invocation", {})
    server_fault = commit_evidence.get("server_side_commit_then_fail", {})
    caller_unknown = commit_evidence.get("caller_invisibility_unknown", {})
    recovery_only = commit_evidence.get("recovery_evidence_only", {})
    check(production_invocation.get("production_entrypoint") == "v29_cordis.approval_revoke(bytea)" and
          production_invocation.get("caller_call_attempts") == 1 and
          len(production_invocation.get("request_sha256", "")) == 64 and
          len(production_invocation.get("payload_sha256", "")) == 64,
          "production invocation is digest-bound and invoked exactly once without storing payload bytes")
    failure = server_fault.get("failure", {})
    check(failure.get("sqlstate") == "08006" and failure.get("operational_error") is True and
          failure.get("post_commit_marker_observed") is True,
          "server-side procedure really raises the unique post-commit SQLSTATE 08006 psycopg2 OperationalError")
    check(server_fault.get("procedure_transaction_order") == ["production approval_revoke invocation", "COMMIT", "RAISE EXCEPTION SQLSTATE 08006"] and
          server_fault.get("post_commit_write_tally", {}).get("write_detected") is True,
          "server-side procedure order is production invocation then COMMIT then failure, with committed writes independently visible")
    edge = caller_unknown.get("edge_response", {})
    check(edge.get("disposition") == "unknown" and edge.get("error", {}).get("code") == "unknown" and
          edge.get("error", {}).get("sqlstate") == "08006" and
          edge.get("receipt") is None and edge.get("obligation") is None and
          edge.get("determinate_revoke_result") is None and edge.get("revoked") is None and
          edge.get("already_crossed") is None and edge.get("automatic_retry") is False and
          caller_unknown.get("automatic_retry_count") == 0,
          "operator edge returns unknown/error.code=unknown, no receipt or determinate revoke result, and does not retry")
    check(caller_unknown.get("unknown_precedes_recovery") is True,
          "operator-edge unknown is ordered before recovery evidence")
    approval_get = recovery_only.get("approval_get", {})
    committed_receipt = recovery_only.get("committed_receipt", {})
    exact_replay = recovery_only.get("exact_same_key_replay", {})
    check(approval_get.get("disposition") == "committed" and approval_get.get("state") == "revoked" and
          approval_get.get("revoked") is True and approval_get.get("receipt") is None and
          len(approval_get.get("response_sha256", "")) == 64,
          "independent approval_get recovery rereads the committed revoked domain state receiptlessly")
    check(committed_receipt.get("present") is True and committed_receipt.get("method") == "approval_revoke" and
          committed_receipt.get("state") == "revoked" and len(committed_receipt.get("payload_digest", "")) == 64 and
          len(committed_receipt.get("stored_replay_response_sha256", "")) == 64,
          "recovery proves the original approval_revoke receipt committed without rewriting the caller result")
    check(exact_replay.get("disposition") == "replay" and exact_replay.get("state") == "revoked" and
          exact_replay.get("matches_stored_replay_response") is True and exact_replay.get("zero_write") is True,
          "exact same-key recovery replay is byte-bound to the stored replay response and zero-write")
    check(recovery_only.get("rewrites_original_invocation_to_committed") is False and
          recovery_only.get("original_edge_result_preserved", {}).get("disposition") == "unknown",
          "recovery evidence does not rewrite the original caller result to committed")
    event_names = [row.get("event") for row in commit_evidence.get("observed_event_order", [])]
    check(event_names.index("operator_edge_returned_unknown_without_retry") < event_names.index("recovery_exact_same_key_replay_observed_zero_write"),
          "observed event order places unknown before exact-key recovery replay")
    expiry = by_id["OA-EXPIRY-001"]
    check(expiry["lane_evidence"].get("expired_checkpoint", {}).get("error_detail") == "approval_expired",
          "expired locked checkpoint refuses boundary consumption")
    check(expiry["lane_evidence"].get("precommit_expiry", {}).get("expiry_evidence", {}).get("database_clock_confirmed") is True,
          "pre-commit expiry is controlled by the database clock")

    expiry_action = by_id["OA-EXPIRY-002"]
    check(expiry_action["status"] == "pass" and expiry_action["missing_assertion_indices"] == [] and
          expiry_action["missing_forbidden_indices"] == [],
          "OA expiry action-checkpoint lane passes with all frozen indices covered")
    check(len(expiry_action["assertions"]) == 5 and len(expiry_action["forbidden_probes"]) == 3,
          "OA expiry action-checkpoint emits exactly five assertion and three forbidden rows")
    check(all(row["status"] == "pass" for row in expiry_action["assertions"] + expiry_action["forbidden_probes"]),
          "OA expiry action-checkpoint assertion and forbidden probes all pass")
    expiry_lane = expiry_action["lane_evidence"]
    expired_case = expiry_lane["expired"]
    valid_case = expiry_lane["valid"]
    revoked_case = expiry_lane["revoked"]
    check(expired_case["report"].get("stage") == "approval_checkpoint" and
          expired_case["report"].get("reason") == "approval_expired" and
          expired_case["report"].get("action_attempted") is False and
          expired_case["evidence_files"] == [],
          "expired approval fails closed at op33 before any external action or evidence file")
    check(expired_case["expiry_evidence"].get("database_clock_confirmed") is True,
          "post-boundary expiry is confirmed against the database clock")
    check(valid_case["report"].get("stage") == "settled" and
          valid_case["report"].get("action_attempted") is True and
          len(valid_case["evidence_files"]) == 1 and
          valid_case["checkpoint"].get("status") == "Valid",
          "valid control reaches the real action and settles through the same checkpoint path")
    check(revoked_case["report"].get("stage") == "approval_checkpoint" and
          revoked_case["report"].get("reason") == "approval_revoked" and
          revoked_case["report"].get("action_attempted") is False and
          revoked_case["evidence_files"] == [],
          "revoked-after-boundary control fails closed at op33 without external action")
    for case in (expired_case, valid_case, revoked_case):
        check(case["create_envelope_carries_approval_ref"] is True and
              case["approval_issue"].get("approval_ref_matches_create_envelope") is True and
              case["boundary_consumption"].get("exact_boundary_consumed") is True and
              len(case["boundary_rows"]) == 1,
              case["label"] + " binds create-envelope approval_ref, production approval_issue and exact consumed boundary")
    check(expired_case["obligation_final"].get("state") == "executing" and
          revoked_case["obligation_final"].get("state") == "executing" and
          valid_case["obligation_final"].get("state") == "settled",
          "negative checkpoint cases preserve the executing obligation while the valid control settles")
    check(all(case["compensation_attempts"] == [] for case in (expired_case, valid_case, revoked_case)) and
          all(case["obligation_final"].get("state") != "resolved_not_sent" for case in (expired_case, valid_case, revoked_case)),
          "OA expiry action-checkpoint performs no untrusted negative compensation or resolved_not_sent settlement")
    check(len(expiry_action["write_tally"].get("sub_windows", [])) == 3,
          "OA expiry action-checkpoint write tally carries the three independent action windows")

    comp = by_id["OA-COMP-NOTSENT-001"]
    check(comp["status"] == "pass" and comp["missing_assertion_indices"] == [] and comp["missing_forbidden_indices"] == [],
          "OA compensation-not-sent lane passes with all frozen indices covered")
    check([row["status"] for row in comp["assertions"]] == ["pass"] * 6,
          "OA compensation-not-sent proves terminal, original-fact, debt and blocked_unknown assertions")
    comp_assert5 = comp["assertions"][5]["evidence"]
    check(comp_assert5.get("run_after_refresh", {}).get("status") == "blocked_unknown" and
          comp_assert5.get("budget_reentry_committed") is True and
          comp_assert5.get("budget_exhaustion_zero_write") is True and
          comp_assert5.get("terminal_attempts_settled_no_open_attempt") is True,
          "OA compensation-not-sent binds production session_refresh blocked_unknown plus reentry/exhaustion evidence")
    check(comp["lane_evidence"].get("projection", {}).get("effect_status") == "unknown" and
          comp["lane_evidence"].get("real_tool_call", {}).get("initial_status") == "claimed",
          "OA compensation-not-sent starts from a real claimed Cordis tool_call projected to unknown")
    check(all(row["status"] == "pass" for row in comp["forbidden_probes"]),
          "OA compensation-not-sent forbidden probes pass")
    visibility = by_id["OA-VISIBILITY-001"]
    check(visibility["status"] == "pass", "OA visibility lane passes")
    check(visibility["lane_evidence"].get("states", {}).get("unreadable") == ("unknown", 3) and
          visibility["lane_evidence"].get("states", {}).get("boundary_control") == ("boundary_committed", 3) and
          visibility["lane_evidence"].get("states", {}).get("no_claim_control") == ("unknown", 3),
          "OA visibility covers unreadable, readable-boundary and no-claim classifications")
    check(visibility["lane_evidence"].get("operator", {}).get("missing_ref", {}).get("detail") == "operator evidence_ref required",
          "OA visibility operator reconcile refuses a missing evidence_ref")
    claimed = by_id["OA-CLAIMED-NO-BOUNDARY-001"]
    check(claimed["status"] == "pass" and claimed["missing_assertion_indices"] == [] and claimed["missing_forbidden_indices"] == [],
          "OA claimed-no-boundary lane passes with all frozen indices covered")
    check([row["status"] for row in claimed["assertions"]] == ["pass"] * 5,
          "OA claimed-no-boundary proves the V25 fence choices and real Cordis effect projection")
    claimed_projection = claimed["assertions"][4]["evidence"]
    check(claimed_projection.get("projection") == "committed" and
          claimed_projection.get("replay") == "replay" and
          claimed_projection.get("effect", {}).get("status") == "not_sent" and
          claimed_projection.get("exactly_one_not_sent_request") is True and
          claimed_projection.get("repeat_zero_write") is True,
          "OA claimed-no-boundary production projection writes exactly one not_sent receipt and repeats zero-write")
    check(claimed["lane_evidence"].get("real_tool_call", {}).get("initial_status") == "claimed",
          "OA claimed-no-boundary starts from a real claimed Cordis tool_call")
    check(claimed["lane_evidence"].get("positive", {}).get("obligation") == ("resolved_not_sent", 3) and
          claimed["lane_evidence"].get("boundary_choice", {}).get("obligation") == ("boundary_committed", 3),
          "OA claimed-no-boundary executes both real known_not_sent and commit_boundary choices")
    check(claimed["lane_evidence"].get("race", {}).get("mark_error", {}).get("code") == "stale_generation",
          "OA claim/mark_not_sent same-generation race loser is stale zero-write")
    check(all(row["status"] == "pass" for row in claimed["forbidden_probes"]),
          "OA claimed-no-boundary forbidden probes pass")
    for vector_id in ("OA-ADMIT-001", "OA-ADMIT-REPLAY-001", "OA-APPROVAL-001", "OA-EXPIRY-001",
                      "OA-EXPIRY-002", "OA-COMP-NOTSENT-001", "OA-VISIBILITY-001", "OA-CLAIMED-NO-BOUNDARY-001"):
        tally = by_id[vector_id]["write_tally"]
        check(tally.get("setup_window", {}).get("accounting") == "excluded_before_baseline" and
              "observation_window" in tally,
              vector_id + " write tally separates setup from the observation window")
        check(by_id[vector_id]["external_io"]["observed_count"] == 0,
              vector_id + " observes zero external IO")

    output_directory = Path(outcome["output_directory"])
    check(stat.S_IMODE(output_directory.stat().st_mode) == 0o700, "run directory is private")
    check(len(outcome["paths"]) == 23, "23 private evidence files written")
    for path_text in outcome["paths"].values():
        path = Path(path_text)
        check(path.is_file(), "private vector evidence file exists")
        check(stat.S_IMODE(path.stat().st_mode) == 0o600, "private vector evidence mode is 0600")
    before = (output_directory / "ES-REPLAY-001.json").read_bytes()
    try:
        run_vector_batch(run_id)
    except FileExistsError:
        check(True, "same run id is refused instead of overwriting evidence")
    else:
        check(False, "same run id overwrote or reused an evidence directory")
    check((output_directory / "ES-REPLAY-001.json").read_bytes() == before,
          "failed duplicate run leaves prior evidence bytes untouched")

    public_text = json.dumps(outcome["public"], sort_keys=True)
    for forbidden_token in ("payload", "receipt_json", "socket", "database", "request_key"):
        check(forbidden_token not in public_text, f"public output leaks {forbidden_token}")
    check(set(outcome["public"]) == {"schema", "counts", "vectors", "summary_digest"},
          "public output has only the compact status/count/digest projection")
    return outcome


def check_negative_lane_evidence(positive_outcome: dict) -> None:
    freeze = load_vector_freeze(ROOT)

    missing_mapping = copy.deepcopy(positive_outcome["lane_outcomes"])
    del missing_mapping["ES-CONFLICT-001"]["assertions"][0]
    documents = build_vector_documents(freeze, missing_mapping)
    conflict = next(row for row in documents if row["vector_id"] == "ES-CONFLICT-001")
    check(conflict["status"] == "not_run", "missing assertion mapping downgrades to not_run")
    check(conflict["missing_assertion_indices"] == [0], "missing assertion frozen index is reported")
    check(conflict["assertions"][0]["status"] == "not_run", "missing assertion row itself is not_run")

    forbidden_triggered = copy.deepcopy(positive_outcome["lane_outcomes"])
    forbidden_triggered["ES-CONFLICT-001"]["forbidden"][0]["passed"] = False
    documents = build_vector_documents(freeze, forbidden_triggered)
    conflict = next(row for row in documents if row["vector_id"] == "ES-CONFLICT-001")
    check(conflict["status"] == "fail", "triggered forbidden probe fails closed")
    check(conflict["forbidden_probes"][0]["status"] == "fail", "triggered forbidden row is fail")

    write_mismatch = copy.deepcopy(positive_outcome["lane_outcomes"])
    write_mismatch["ES-STALE-001"]["write_tally"]["expectation_met"] = False
    write_mismatch["ES-STALE-001"]["write_tally"]["total_row_write_delta"] = 1
    documents = build_vector_documents(freeze, write_mismatch)
    stale = next(row for row in documents if row["vector_id"] == "ES-STALE-001")
    check(stale["status"] == "fail", "write-count mismatch fails closed")

    io_mismatch = copy.deepcopy(positive_outcome["lane_outcomes"])
    io_mismatch["ES-REPLAY-001"]["external_io_count"] = 1
    documents = build_vector_documents(freeze, io_mismatch)
    replay = next(row for row in documents if row["vector_id"] == "ES-REPLAY-001")
    check(replay["status"] == "fail", "external IO count mismatch fails closed")
    check(replay["external_io"]["status"] == "fail", "external IO row records the mismatch")

    tampered = copy.deepcopy(documents[0])
    tampered["status"] = "pass" if tampered["status"] != "pass" else "fail"
    try:
        g3_evidence.validate_vector_result(tampered)
    except g3_evidence.EvidenceError:
        check(True, "tampered vector result digest is rejected")
    else:
        check(False, "tampered vector result digest was accepted")


def main() -> int:
    global CASES
    CASES = 0
    check_freeze_fail_closed()
    positive = check_positive_batch()
    check_negative_lane_evidence(positive)
    counts = positive["public"]["counts"]
    print(
        "[passed] v29 g3 vector runner; "
        f"cases={CASES}; pass={counts['pass']}; not_run={counts['not_run']}; "
        f"not_applicable={counts['not_applicable']}; summary_digest={positive['public']['summary_digest']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
