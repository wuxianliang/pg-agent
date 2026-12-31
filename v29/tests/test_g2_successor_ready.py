#!/usr/bin/env python3
"""V29 G2 M8-R successor-ready gate: static contract + disposable live lanes.

Static mode fixes the 32 ordered lanes, outcomes, the M8-C 7 lanes and the four
deferred parks without opening any database.  Live mode uses two disposable
PostgreSQL 18.4 clusters: cluster A for the g4v2->g4r upgrade and guard
negatives, cluster B for fresh g4r, ACL/dispute/debt_resolve contracts, the 28
successor-readiness consumption lanes and the four R29-R32 debt/barrier
two-participant competition lanes with a READ ONLY observer.
"""
from __future__ import annotations

import argparse
import ast
import copy
import dataclasses
import hashlib
from datetime import datetime
import json
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Mapping

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

from v29.contracts.envelope import canonical_digest, canonical_json_bytes, parse_canonical_json
from v29.runtime.barrier import (
    BARRIER_STAGES, STAGE_SEQS, barrier_digest, snapshot_digest,
    stage_input_digest, stage_receipt_digest,
)
from v29.runtime.gateway import FakeProviderGateway
from v29.runtime.session import SessionAPI, derive_session_id, validate_response_envelope
from v29.runtime.worker import DriverStep, RunObservation, RuntimeWorker
import cordis_b5_fixture as fx
import v29.migrations as migrations

# ---------------------------------------------------------------------------
# Static lane contract (fixed literals, independent of any generated source)
# ---------------------------------------------------------------------------

DEBT_KINDS = ("delivery", "dispatch", "inverse", "compensation", "execution", "cleanup", "settlement")
DEBT_STATES = ("open", "reconciling", "resolved", "accepted_unknown")
BLOCKING_STATES = frozenset({"open", "reconciling", "accepted_unknown"})
BLOCKING_KINDS_FOR_READY = frozenset(DEBT_KINDS)

M8_C_LANES = (
    "dual_steer.same_key_same_bytes",
    "dual_steer.same_key_different_bytes",
    "dual_steer.different_keys",
    "steer_order.steer_before_barrier",
    "steer_order.barrier_before_steer",
    "steer_order.steer_before_resolve",
    "steer_order.resolve_before_steer",
)
DEFERRED_PARKS = (
    "G2-PARK-DELIVERY-COMPLETION",
    "G2-PARK-DEBT-MATRIX",
    "G2-PARK-EXTERNAL-INVERSE",
    "G2-PARK-FRESH-INSTALL",
)

# The historical 39-lane split is a literal historical constant: 28 + 4 = 32
# belong to R, 7 belong to M8-C (successor creation).  R never emits C markers.
HISTORICAL_39_LANES = (
    "ready.delivery.open",
    "ready.delivery.reconciling",
    "ready.delivery.resolved",
    "ready.delivery.accepted_unknown",
    "ready.dispatch.open",
    "ready.dispatch.reconciling",
    "ready.dispatch.resolved",
    "ready.dispatch.accepted_unknown",
    "ready.inverse.open",
    "ready.inverse.reconciling",
    "ready.inverse.resolved",
    "ready.inverse.accepted_unknown",
    "ready.compensation.open",
    "ready.compensation.reconciling",
    "ready.compensation.resolved",
    "ready.compensation.accepted_unknown",
    "ready.execution.open",
    "ready.execution.reconciling",
    "ready.execution.resolved",
    "ready.execution.accepted_unknown",
    "ready.cleanup.open",
    "ready.cleanup.reconciling",
    "ready.cleanup.resolved",
    "ready.cleanup.accepted_unknown",
    "ready.settlement.open",
    "ready.settlement.reconciling",
    "ready.settlement.resolved",
    "ready.settlement.accepted_unknown",
    "debt_barrier.insert_before_barrier",
    "debt_barrier.barrier_before_insert",
    "debt_barrier.resolve_before_barrier",
    "debt_barrier.barrier_before_resolve",
    "dual_steer.same_key_same_bytes",
    "dual_steer.same_key_different_bytes",
    "dual_steer.different_keys",
    "steer_order.steer_before_barrier",
    "steer_order.barrier_before_steer",
    "steer_order.steer_before_resolve",
    "steer_order.resolve_before_steer",
)

READINESS_LANE_IDS = tuple(
    f"ready.{kind}.{state}" for kind in DEBT_KINDS for state in DEBT_STATES
)
READINESS_OUTCOMES = {
    f"ready.{kind}.{state}": ("B" if state in BLOCKING_STATES else "P")
    for kind in DEBT_KINDS for state in DEBT_STATES
}
COMPETITION_LANE_IDS = (
    "debt_barrier.insert_before_barrier",
    "debt_barrier.barrier_before_insert",
    "debt_barrier.resolve_before_barrier",
    "debt_barrier.barrier_before_resolve",
)
COMPETITION_ORDERS = {
    "debt_barrier.insert_before_barrier": "writer_before_barrier",
    "debt_barrier.barrier_before_insert": "barrier_before_writer",
    "debt_barrier.resolve_before_barrier": "resolve_before_barrier",
    "debt_barrier.barrier_before_resolve": "barrier_before_resolve",
}
LANE_IDS = READINESS_LANE_IDS + COMPETITION_LANE_IDS
R_INDEX_TO_ID = {f"R{index + 1:02d}": lane for index, lane in enumerate(LANE_IDS)}
ID_TO_R_INDEX = {lane: f"R{index + 1:02d}" for index, lane in enumerate(LANE_IDS)}
EXPECTED_LANE_COUNT = 32
EXPECTED_B_COUNT = 21
EXPECTED_P_COUNT = 7

STATIC_MARKER = "[passed] g2-successor-ready; live=no; lanes=0; cleanup=not_applicable"
FINAL_LIVE_MARKER = "[passed] g2-successor-ready; live=yes; lanes=32; cleanup=pass"

STATIC_CASES = 0
LIVE_CHECKS = 0
CURRENT_LANE: str | None = None
CURRENT_PHASE = "startup"


class GateReject(Exception):
    def __init__(self, code: str, lane: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.lane = lane


def static_check(condition: bool, code: str) -> None:
    global STATIC_CASES
    STATIC_CASES += 1
    if not condition:
        raise GateReject(code)


def live_check(condition: bool, label: str) -> None:
    global LIVE_CHECKS
    LIVE_CHECKS += 1
    if not condition:
        raise AssertionError(label)


def domain_hash(domain: str, value: Any) -> str:
    """Independent H(domain, x) = SHA256(UTF8(domain) || NUL || canonical_json(x))."""
    return hashlib.sha256(domain.encode("utf-8") + b"\x00" + canonical_json_bytes(value)).hexdigest()


SNAPSHOT_DOMAIN = "v29.snapshot.v1"
STAGE_INPUT_DOMAIN_NAME = "v29.barrier-input.v1"
STAGE_RECEIPT_DOMAIN_NAME = "v29.barrier-stage.v1"
BARRIER_DOMAIN_NAME = "v29.barrier.v1"
BARRIER_EFFECT_PREFIX = "v29.barrier.effect.v1/"
EXECUTION_DISPUTE_PREFIX = "v29.debt.execution_dispute.v1/"


# ---------------------------------------------------------------------------
# Static contract validators (also exercised with mutated mock negatives)
# ---------------------------------------------------------------------------

def validate_lane_contract(lane_ids: tuple[str, ...], outcomes: Mapping[str, str]) -> None:
    if len(set(lane_ids)) != len(lane_ids):
        raise GateReject("duplicate_lane")
    expected_set = set(READINESS_LANE_IDS) | set(COMPETITION_LANE_IDS)
    present = set(lane_ids)
    if present - expected_set:
        raise GateReject("extra_lane")
    if expected_set - present:
        raise GateReject("missing_lane")
    if tuple(lane_ids) != LANE_IDS:
        raise GateReject("out_of_order_lane")
    if tuple(sorted(outcomes)) != tuple(sorted(READINESS_LANE_IDS)):
        raise GateReject("wrong_outcome_keys")
    b_count = 0
    p_count = 0
    for lane in READINESS_LANE_IDS:
        outcome = outcomes.get(lane)
        if outcome not in {"B", "P"}:
            raise GateReject("wrong_outcome")
        state = lane.rsplit(".", 1)[1]
        want = "B" if state in BLOCKING_STATES else "P"
        if outcome != want:
            raise GateReject("wrong_outcome")
        b_count += outcome == "B"
        p_count += outcome == "P"
    if b_count != EXPECTED_B_COUNT or p_count != EXPECTED_P_COUNT:
        raise GateReject("wrong_outcome_counts")


def validate_profile_chain(profile: str, chain: tuple[int, ...]) -> None:
    if profile != "g4r":
        raise GateReject("wrong_profile")
    if len(set(chain)) != len(chain):
        raise GateReject("duplicate_chain_version")
    if 6 in chain:
        raise GateReject("reserved_hole_6")
    if 13 not in chain:
        raise GateReject("missing_version_13")
    if tuple(chain) != migrations.G4R_REQUIRED_VERSIONS:
        raise GateReject("wrong_profile_chain")
    if migrations.G4R_REQUIRED_VERSIONS != (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13):
        raise GateReject("wrong_profile_chain")


def validate_cleanup_proof(proof: Mapping[str, Any]) -> None:
    required = ("pg_ctl_returncode", "postmaster_pid_absent", "root_removed",
                "socket_removed", "destroyed")
    if set(proof) != set(required):
        raise GateReject("fake_cleanup")
    if proof["pg_ctl_returncode"] != 0:
        raise GateReject("fake_cleanup")
    for key in required[1:]:
        if proof[key] is not True:
            raise GateReject("fake_cleanup")


def validate_terminal_marker(marker: str, *, live: bool, lanes: int, complete: bool) -> None:
    if live:
        if lanes != EXPECTED_LANE_COUNT or not complete or marker != FINAL_LIVE_MARKER:
            raise GateReject("wrong_terminal")
    else:
        if lanes != 0 or marker != STATIC_MARKER:
            raise GateReject("wrong_terminal")


def validate_no_m8c_markers(markers: tuple[str, ...]) -> None:
    for marker in markers:
        if marker in M8_C_LANES:
            raise GateReject("m8c_marker_leak")
        if marker not in LANE_IDS:
            raise GateReject("unknown_marker")


def validate_g4r_manifest_shape(manifest: Mapping[str, Any], step: Any) -> None:
    keys = {"schema", "version", "step_name", "depends_on", "step_sha256", "owner",
            "functions", "replacements", "acl", "object_delta"}
    if set(manifest) != keys:
        raise GateReject("manifest_shape")
    if manifest["schema"] != "v29-g4r-guarded-ready-manifest-v1":
        raise GateReject("manifest_shape")
    if manifest["version"] != 13 or manifest["step_name"] != "0013_runtime_successor_ready":
        raise GateReject("manifest_shape")
    if tuple(manifest["depends_on"]) != (9, 11, 12):
        raise GateReject("manifest_shape")
    if manifest["owner"] != "v29_cordis_executor":
        raise GateReject("manifest_shape")
    if len(manifest["functions"]) != 3 or len(manifest["replacements"]) != 2:
        raise GateReject("manifest_shape")
    if manifest["object_delta"] != {"tables": [], "columns": [], "triggers": [], "stub_replacements": []}:
        raise GateReject("manifest_shape")
    if len(manifest["acl"]) != 3:
        raise GateReject("manifest_shape")
    actual = migrations._sha256_text(step.buffer)
    if manifest["step_sha256"] != migrations.G4R_GUARDED_STEP_SHA256:
        raise GateReject("tampered_digest")
    if manifest["step_sha256"] != actual or step.digest != actual:
        raise GateReject("tampered_digest")


def _static_contract() -> None:
    global CURRENT_PHASE
    CURRENT_PHASE = "static_contract"

    # fixed 32 ordered IDs, expected outcomes, 21 B + 7 P
    static_check(len(LANE_IDS) == EXPECTED_LANE_COUNT, "lane_count")
    static_check(len(set(LANE_IDS)) == EXPECTED_LANE_COUNT, "duplicate_lane")
    validate_lane_contract(LANE_IDS, READINESS_OUTCOMES)
    static_check(READINESS_OUTCOMES["ready.delivery.open"] == "B", "historical_first_cell")
    static_check(R_INDEX_TO_ID["R01"] == "ready.delivery.open", "historical_first_cell")
    static_check(R_INDEX_TO_ID["R29"] == "debt_barrier.insert_before_barrier", "competition_order")
    static_check(R_INDEX_TO_ID["R32"] == "debt_barrier.barrier_before_resolve", "competition_order")

    # independent Cartesian product 7 kinds x 4 states = 28
    static_check(len(DEBT_KINDS) == 7 and len(DEBT_STATES) == 4, "cartesian_shape")
    product = tuple(f"ready.{kind}.{state}" for kind in DEBT_KINDS for state in DEBT_STATES)
    static_check(len(product) == 28 and len(set(product)) == 28, "cartesian_shape")
    static_check(product == READINESS_LANE_IDS, "cartesian_order")
    static_check(sum(1 for value in READINESS_OUTCOMES.values() if value == "B") == EXPECTED_B_COUNT,
                 "outcome_counts")
    static_check(sum(1 for value in READINESS_OUTCOMES.values() if value == "P") == EXPECTED_P_COUNT,
                 "outcome_counts")

    # four competition orders fixed in order
    static_check(len(COMPETITION_LANE_IDS) == 4 and len(set(COMPETITION_LANE_IDS)) == 4, "competition_count")
    static_check(COMPETITION_LANE_IDS == (
        "debt_barrier.insert_before_barrier",
        "debt_barrier.barrier_before_insert",
        "debt_barrier.resolve_before_barrier",
        "debt_barrier.barrier_before_resolve",
    ), "competition_order")
    static_check(tuple(COMPETITION_ORDERS[lane] for lane in COMPETITION_LANE_IDS) == (
        "writer_before_barrier", "barrier_before_writer",
        "resolve_before_barrier", "barrier_before_resolve",
    ), "competition_order")

    # R/C split: disjoint, union exactly the historical 39, C count 7
    static_check(len(M8_C_LANES) == 7 and len(set(M8_C_LANES)) == 7, "m8c_count")
    static_check(len(HISTORICAL_39_LANES) == 39 and len(set(HISTORICAL_39_LANES)) == 39, "historical_39")
    static_check(set(LANE_IDS).isdisjoint(M8_C_LANES), "rc_overlap")
    static_check(set(LANE_IDS) | set(M8_C_LANES) == set(HISTORICAL_39_LANES), "rc_union")
    static_check(len(LANE_IDS) + len(M8_C_LANES) == 39, "rc_sum")

    # four deferred parks stay visible and deferred
    static_check(DEFERRED_PARKS == (
        "G2-PARK-DELIVERY-COMPLETION", "G2-PARK-DEBT-MATRIX",
        "G2-PARK-EXTERNAL-INVERSE", "G2-PARK-FRESH-INSTALL",
    ), "deferred_parks")
    static_check(len(set(DEFERRED_PARKS)) == 4, "deferred_parks")

    # six barrier stages and domain constants
    static_check(BARRIER_STAGES == ("drain", "recheck", "assemble", "publish",
                                    "teardown", "ready_for_successor"), "barrier_stages")
    static_check(tuple(STAGE_SEQS[stage] for stage in BARRIER_STAGES) == (1, 2, 3, 4, 5, 6), "barrier_stage_seqs")

    # g4r profile and chain
    g4r = migrations._load_step_registry(profile="g4r")
    validate_profile_chain("g4r", tuple(sorted(g4r.steps)))
    static_check(migrations._application_order(g4r) == migrations.G4R_REQUIRED_VERSIONS, "profile_order")
    g4v2 = migrations._load_step_registry(profile="g4v2")
    static_check(13 not in g4v2.steps, "g4v2_has_13")
    static_check(tuple(sorted(g4v2.steps)) == migrations.G4V2_REQUIRED_VERSIONS, "g4v2_chain")
    current = migrations._load_step_registry()
    static_check(13 in current.steps, "current_missing_13")
    # G5 registered 14, 15, 16 and the parser-v2 successor 25; G8-S registered 17;
    # G5H registered 18 through 24 and G7 registered 26. The unknown probe is
    # the next free number, 27.
    static_check(15 in migrations.MIGRATION_CATALOG, "executor_version_15")
    static_check(16 in migrations.MIGRATION_CATALOG, "association_reads_version_16")
    static_check(17 in migrations.MIGRATION_CATALOG, "streams_version_17")
    static_check(18 in migrations.MIGRATION_CATALOG, "harness_version_18")
    static_check(19 in migrations.MIGRATION_CATALOG, "episode_snapshots_version_19")
    static_check(20 in migrations.MIGRATION_CATALOG, "cleanup_debt_version_20")
    static_check(max(migrations.MIGRATION_CATALOG) + 1 not in migrations.MIGRATION_CATALOG, "unknown_probe_34")

    # manifest shape, fixed pin, guarded step validator
    step13 = g4r.steps[13]
    manifest = migrations._load_g4r_guarded_ready_manifest()
    validate_g4r_manifest_shape(manifest, step13)
    migrations._validate_g4r_guarded_step(step13)
    static_check(True, "guarded_step")
    static_check(migrations._declared_stub_names().isdisjoint(
        {"v29_cordis.barrier_stage", "v29_cordis.g4_barrier_blocking_debts"}
    ), "stub_names_leak")
    static_check(migrations._g4r_excluded_object_functions(13) == {
        "v29_cordis.barrier_stage", "v29_cordis.g4_barrier_blocking_debts"
    }, "g4r_excluded_functions")
    static_check(migrations._g4r_excluded_object_functions(9) == frozenset(), "g4r_exclude_leak")

    # independent domain formula cross-check with barrier.py helpers
    sample_run = "00000000-0000-4000-8000-000000000001"
    sample_stage = "drain"
    sample_snapshot = {"status": "terminal_success", "scope_id": sample_run,
                       "driving_generation": 1, "waiting_interaction_id": None}
    sample_input = {"run_id": sample_run, "stage": sample_stage,
                    "terminal_status": "terminal_success",
                    "terminal_result_digest": None,
                    "terminal_digest": domain_hash(SNAPSHOT_DOMAIN, sample_snapshot),
                    "blocking_debt_ids": []}
    input_digest = domain_hash(STAGE_INPUT_DOMAIN_NAME, sample_input)
    effect_id = str(uuid.UUID(hashlib.md5(
        f"{BARRIER_EFFECT_PREFIX}{sample_run}/{sample_stage}/{input_digest}".encode("utf-8")
    ).hexdigest()))
    receipt = domain_hash(STAGE_RECEIPT_DOMAIN_NAME, {
        "run_id": sample_run, "stage": sample_stage,
        "stage_input_digest": input_digest, "effect_id": effect_id,
    })
    final_barrier = domain_hash(BARRIER_DOMAIN_NAME, {
        "run_id": sample_run, "terminal_digest": domain_hash(SNAPSHOT_DOMAIN, sample_snapshot),
        "ordered_stage_receipts": [], "debt_ids": [], "ready": True,
    })
    static_check(snapshot_digest(sample_snapshot) == domain_hash(SNAPSHOT_DOMAIN, sample_snapshot),
                 "snapshot_domain_formula")
    static_check(stage_input_digest(sample_input) == input_digest, "stage_input_domain_formula")
    static_check(stage_receipt_digest(sample_run, sample_stage, input_digest, effect_id) == receipt,
                 "stage_receipt_domain_formula")
    static_check(barrier_digest(sample_run, domain_hash(SNAPSHOT_DOMAIN, sample_snapshot), [], [], True)
                 == final_barrier, "barrier_domain_formula")

    # production guard negative cases (in-memory mutations only)
    digest_bad = dataclasses.replace(step13, digest="0" * 64)
    _expect_guard_reject(digest_bad, "tampered_digest")
    mutated = step13.buffer.replace("'delivery',", "", 1)
    buffer_bad = dataclasses.replace(step13, buffer=mutated,
                                     digest=migrations._sha256_text(mutated))
    _expect_guard_reject(buffer_bad, "tampered_digest")

    # mock negative cases for the static contract validators
    _static_negative_mocks(manifest, step13)

    # no ignored handoff import, no steer branch, no SQL-text counting
    _static_hygiene()


def _expect_guard_reject(step: Any, code: str) -> None:
    try:
        migrations._validate_g4r_guarded_step(step)
    except migrations.MigrationApplyError as exc:
        static_check(exc.reason == "guard_artifact_invalid", code)
        return
    except Exception as exc:  # pragma: no cover - defensive
        raise GateReject(code) from exc
    raise GateReject(code)


def _static_negative_mocks(manifest: Mapping[str, Any], step: Any) -> None:
    # missing lane
    try:
        validate_lane_contract(LANE_IDS[:-1], READINESS_OUTCOMES)
    except GateReject as exc:
        static_check(exc.code == "missing_lane", "mock_missing_lane")
    else:
        raise GateReject("mock_missing_lane_not_rejected")
    # extra lane
    try:
        validate_lane_contract(LANE_IDS + ("ready.delivery.extra",), READINESS_OUTCOMES)
    except GateReject as exc:
        static_check(exc.code == "extra_lane", "mock_extra_lane")
    else:
        raise GateReject("mock_extra_lane_not_rejected")
    # duplicate lane
    try:
        validate_lane_contract(LANE_IDS[:-1] + (LANE_IDS[0],), READINESS_OUTCOMES)
    except GateReject as exc:
        static_check(exc.code in {"duplicate_lane", "missing_lane"}, "mock_duplicate_lane")
    else:
        raise GateReject("mock_duplicate_lane_not_rejected")
    # out-of-order lanes
    swapped = list(LANE_IDS)
    swapped[0], swapped[1] = swapped[1], swapped[0]
    try:
        validate_lane_contract(tuple(swapped), READINESS_OUTCOMES)
    except GateReject as exc:
        static_check(exc.code == "out_of_order_lane", "mock_out_of_order")
    else:
        raise GateReject("mock_out_of_order_not_rejected")
    # wrong outcome
    wrong_outcome = dict(READINESS_OUTCOMES)
    wrong_outcome["ready.delivery.open"] = "P"
    try:
        validate_lane_contract(LANE_IDS, wrong_outcome)
    except GateReject as exc:
        static_check(exc.code == "wrong_outcome", "mock_wrong_outcome")
    else:
        raise GateReject("mock_wrong_outcome_not_rejected")
    # wrong terminal (live/static markers)
    try:
        validate_terminal_marker("[passed] g2-successor-ready; live=yes; lanes=32; cleanup=pass",
                                 live=False, lanes=32, complete=True)
    except GateReject as exc:
        static_check(exc.code == "wrong_terminal", "mock_wrong_terminal")
    else:
        raise GateReject("mock_wrong_terminal_not_rejected")
    try:
        validate_terminal_marker("[passed] g2-successor-ready; live=yes; lanes=28; cleanup=pass",
                                 live=True, lanes=28, complete=False)
    except GateReject as exc:
        static_check(exc.code == "wrong_terminal", "mock_wrong_terminal")
    else:
        raise GateReject("mock_wrong_terminal_not_rejected")
    try:
        validate_terminal_marker(STATIC_MARKER, live=False, lanes=0, complete=True)
        validate_terminal_marker(FINAL_LIVE_MARKER, live=True, lanes=32, complete=True)
    except GateReject as exc:
        raise GateReject("positive_terminal_rejected") from exc
    static_check(True, "positive_terminal")
    # wrong profile
    for candidate_profile, candidate_chain, code in (
        ("g4v2", migrations.G4V2_REQUIRED_VERSIONS, "wrong_profile"),
        ("g4r", migrations.G4R_REQUIRED_VERSIONS[:-1], "missing_version_13"),
        ("g4r", tuple(sorted(migrations.G4R_REQUIRED_VERSIONS + (6,))), "reserved_hole_6"),
        ("g4r", migrations.G4R_REQUIRED_VERSIONS[:-1] + (12,), "duplicate_chain_version"),
    ):
        try:
            validate_profile_chain(candidate_profile, candidate_chain)
        except GateReject as exc:
            static_check(exc.code == code, "mock_wrong_profile")
        else:
            raise GateReject("mock_wrong_profile_not_rejected")
    # fake cleanup proofs
    good_proof = {"pg_ctl_returncode": 0, "postmaster_pid_absent": True,
                  "root_removed": True, "socket_removed": True, "destroyed": True}
    validate_cleanup_proof(good_proof)
    static_check(True, "positive_cleanup")
    for key, value in (("pg_ctl_returncode", 1), ("postmaster_pid_absent", False),
                       ("root_removed", False), ("socket_removed", False), ("destroyed", False)):
        bad_proof = dict(good_proof)
        bad_proof[key] = value
        try:
            validate_cleanup_proof(bad_proof)
        except GateReject as exc:
            static_check(exc.code == "fake_cleanup", "mock_fake_cleanup")
        else:
            raise GateReject("mock_fake_cleanup_not_rejected")
    # tampered manifest digest and manifest shape
    tampered = copy.deepcopy(dict(manifest))
    tampered["step_sha256"] = "0" * 64
    try:
        validate_g4r_manifest_shape(tampered, step)
    except GateReject as exc:
        static_check(exc.code == "tampered_digest", "mock_tampered_digest")
    else:
        raise GateReject("mock_tampered_digest_not_rejected")
    tampered_step = dataclasses.replace(step, digest="0" * 64)
    try:
        validate_g4r_manifest_shape(manifest, tampered_step)
    except GateReject as exc:
        static_check(exc.code == "tampered_digest", "mock_tampered_step_digest")
    else:
        raise GateReject("mock_tampered_step_digest_not_rejected")
    # M8-C marker leak rejection
    try:
        validate_no_m8c_markers(("ready.delivery.open", M8_C_LANES[0]))
    except GateReject as exc:
        static_check(exc.code == "m8c_marker_leak", "mock_m8c_leak")
    else:
        raise GateReject("mock_m8c_leak_not_rejected")


def _static_hygiene() -> None:
    source = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    static_check("rglob" + "(" not in source, "rglob_proof_forbidden")
    word = "ste" + "er"
    static_check(("session_" + word) not in source, "steer_branch_forbidden")
    static_check(("pending_" + word) not in source, "steer_branch_forbidden")
    static_check(("--skip-" + word) not in source, "skip_steer_forbidden")
    static_check(("--skip_" + word) not in source, "skip_steer_forbidden")
    static_check("cursor.execute" not in source or ("def " + word) not in source,
                 "steer_branch_forbidden")
    handoff_dir = "-".join(("g2", "m8", "hand" + "off"))
    static_check(handoff_dir not in source, "handoff_path_literal_forbidden")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                static_check(handoff_dir not in alias.name, "handoff_import_forbidden")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            static_check(handoff_dir not in module, "handoff_import_forbidden")
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == "add_argument":
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        static_check(arg.value in {"--live"}, "cli_option_forbidden")
    # only a single script option: --live
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    static_check(True, "cli_shape")
    # fail-closed static validator is the only accepted marker
    validate_terminal_marker(STATIC_MARKER, live=False, lanes=0, complete=True)
    static_check(True, "static_marker_shape")


# ---------------------------------------------------------------------------
# Live infrastructure: cleanup registry, connection bag, scratch clusters
# ---------------------------------------------------------------------------

class LiveFailure(Exception):
    def __init__(self, code: str, lane: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.lane = lane


class ScratchRegistry:
    """Owns every scratch cluster created by this run from creation onward."""

    def __init__(self) -> None:
        self.created = 0
        self.destroyed = 0
        self.proofs: dict[str, dict[str, Any]] = {}
        self._clusters: list[tuple[str, Any]] = []
        self.cleanup_errors: list[str] = []

    def create(self, label: str) -> Any:
        cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), label)
        self.created += 1
        self._clusters.append((label, cluster))
        return cluster

    def destroy_label(self, label: str) -> None:
        """Destroy one named scratch cluster as soon as its phase finishes."""
        for index, (name, cluster) in enumerate(self._clusters):
            if name != label or label in self.proofs:
                continue
            self._clusters.pop(index)
            try:
                cluster.destroy()
            except BaseException as exc:  # cleanup failure is recorded, never hidden
                proof = dict(cluster.cleanup_proof)
                proof["cleanup_error"] = type(exc).__name__
                self.cleanup_errors.append(label)
                self.proofs[label] = proof
                return
            self.proofs[label] = dict(cluster.cleanup_proof)
            self.destroyed += 1
            return

    def destroy_all(self) -> None:
        for label, _cluster in list(self._clusters):
            self.destroy_label(label)

    def proofs_ok(self) -> bool:
        """Every cluster this run created was destroyed with a complete proof."""
        if self.destroyed != self.created or self.cleanup_errors:
            return False
        if self.created == 0:
            return False
        for proof in self.proofs.values():
            try:
                validate_cleanup_proof(proof)
            except GateReject:
                return False
        return True

    def all_ok(self) -> bool:
        """Complete run proof: exactly cluster A and cluster B, both destroyed."""
        if not self.proofs_ok():
            return False
        return self.created == 2 and set(self.proofs) == {"g4r-upgrade", "g4r-fresh"}


class ConnectionBag:
    def __init__(self) -> None:
        self._connections: list[Any] = []

    def add(self, connection: Any) -> Any:
        self._connections.append(connection)
        return connection

    def close_all(self) -> None:
        for connection in reversed(self._connections):
            try:
                connection.close()
            except BaseException:
                pass


def open_login(cluster: Any, group: str, bag: ConnectionBag) -> Any:
    handle = fx.open_login(cluster, group)
    bag.add(handle.connection)
    return handle


def connect_bootstrap(cluster: Any, bag: ConnectionBag) -> Any:
    return bag.add(cluster.connect())


# ---------------------------------------------------------------------------
# 18-table ordered snapshot oracle
# ---------------------------------------------------------------------------

ORDER_KEYS: dict[str, tuple[str, ...]] = {
    "scopes": ("scope_id",),
    "installs": ("install_id",),
    "fibers": ("fiber_id",),
    "episodes": ("fiber_id", "epoch", "episode_id"),
    "contributions": ("fiber_id", "episode_id", "seq", "contribution_id"),
    "pins": ("pin_id",),
    "runs": ("run_id",),
    "effects": ("effect_id",),
    "events": ("global_seq",),
    "event_allocator": ("singleton",),
    "requests": ("principal", "request_key"),
    "debts": ("debt_id",),
    "debt_resolutions": ("resolution_id",),
    "successor_readiness": ("run_id", "stage_seq", "stage"),
    "session_bindings": ("session_id",),
    "compensation_policies": ("compensation_policy_id",),
    "operator_approvals": ("approval_ref",),
    "operator_reconcile_windows": ("window_id",),
}
IDENTITY_KEYS: dict[str, tuple[str, ...]] = {
    "scopes": ("scope_id",),
    "installs": ("install_id",),
    "fibers": ("fiber_id",),
    "episodes": ("episode_id",),
    "contributions": ("contribution_id",),
    "pins": ("pin_id",),
    "runs": ("run_id",),
    "effects": ("effect_id",),
    "events": ("global_seq",),
    "event_allocator": ("singleton",),
    "requests": ("principal", "request_key"),
    "debts": ("debt_id",),
    "debt_resolutions": ("resolution_id",),
    "successor_readiness": ("run_id", "stage"),
    "session_bindings": ("session_id",),
    "compensation_policies": ("compensation_policy_id",),
    "operator_approvals": ("approval_ref",),
    "operator_reconcile_windows": ("window_id",),
}
UUID_TEXT = lambda value: isinstance(value, str) and len(value) == 36 and str(uuid.UUID(value)) == value


def snapshot_18(observer: Any) -> dict[str, list[dict[str, Any]]]:
    observer.rollback()
    try:
        with observer.cursor() as cursor:
            data = {name: fx._fetch_dicts(cursor, query) for name, query in fx.SNAPSHOT_QUERIES.items()}
    finally:
        observer.rollback()
    return data


def row_key(table: str, row: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(row[field] for field in IDENTITY_KEYS[table])


def row_order(table: str, row: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(row[field] for field in ORDER_KEYS[table])


def snapshot_diff(before: Mapping[str, list[dict[str, Any]]],
                  after: Mapping[str, list[dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    diff: dict[str, dict[str, Any]] = {}
    for table in sorted(set(before) | set(after)):
        old = {row_key(table, row): row for row in before.get(table, [])}
        new = {row_key(table, row): row for row in after.get(table, [])}
        inserted = {key: new[key] for key in new.keys() - old.keys()}
        deleted = {key: old[key] for key in old.keys() - new.keys()}
        updated: dict[Any, dict[str, Any]] = {}
        for key in old.keys() & new.keys():
            if old[key] == new[key]:
                continue
            logical_old = {k: v for k, v in old[key].items() if k != "row_xmin"}
            logical_new = {k: v for k, v in new[key].items() if k != "row_xmin"}
            fields = {k: {"before": logical_old.get(k), "after": logical_new.get(k)}
                      for k in sorted(set(logical_old) | set(logical_new))
                      if logical_old.get(k) != logical_new.get(k)}
            updated[key] = {
                "before": old[key], "after": new[key], "logical_fields": fields,
                "xmin_changed": old[key].get("row_xmin") != new[key].get("row_xmin"),
            }
        if inserted or deleted or updated:
            diff[table] = {"inserted": inserted, "deleted": deleted, "updated": updated}
    return diff


def validate_snapshot(snap: Mapping[str, list[dict[str, Any]]]) -> None:
    live_check(set(snap) == set(fx.SNAPSHOT_TABLES), "snapshot_table_set")
    canonical_json_bytes(snap)
    for table in fx.SNAPSHOT_TABLES:
        rows = snap[table]
        order_keys = [row_order(table, row) for row in rows]
        identities = [row_key(table, row) for row in rows]
        live_check(order_keys == sorted(order_keys), "snapshot_row_order")
        live_check(len(set(identities)) == len(identities), "snapshot_row_identity")
        canonical_json_bytes(rows)
    # successor_readiness unique key must be (run_id, stage) and ordered by seq
    readiness_pairs = [(row["run_id"], row["stage"]) for row in snap["successor_readiness"]]
    live_check(len(set(readiness_pairs)) == len(readiness_pairs), "readiness_unique_key")
    run_seq = [(row["run_id"], row["stage_seq"]) for row in snap["successor_readiness"]]
    live_check(len(set(run_seq)) == len(run_seq), "readiness_unique_seq")
    for row in snap["requests"]:
        raw = bytes.fromhex(row["request_canonical_bytes"])
        live_check(hashlib.sha256(raw).hexdigest() == row["request_digest"], "request_canonical_digest")
        live_check(canonical_json_bytes(parse_canonical_json(raw)) == raw, "request_canonical_bytes")
    runs_by_id = {row["run_id"]: row for row in snap["runs"]}
    for row in snap["effects"]:
        if row["kind"] == "barrier":
            input_value = row["input"]
            live_check(set(input_value) == {"run_id", "stage", "terminal_status",
                                            "terminal_result_digest", "terminal_digest",
                                            "blocking_debt_ids"}, "barrier_input_shape")
            live_check(input_value["stage"] in BARRIER_STAGES, "barrier_input_stage")
            live_check(input_value["run_id"] == row["run_id"], "barrier_input_run")
            digest = domain_hash(STAGE_INPUT_DOMAIN_NAME, input_value)
            live_check(row["input_digest"] == digest, "barrier_input_domain_digest")
            expected_id = str(uuid.UUID(hashlib.md5(
                f"{BARRIER_EFFECT_PREFIX}{row['run_id']}/{input_value['stage']}/{digest}".encode("utf-8")
            ).hexdigest()))
            live_check(row["effect_id"] == expected_id, "barrier_effect_formula_id")
            run = runs_by_id.get(row["run_id"])
            live_check(run is not None, "barrier_effect_run_exists")
            snapshot_without = {
                "status": run["status"], "scope_id": run["scope_id"],
                "driving_generation": int(run["driving_generation"]),
                "waiting_interaction_id": (run["interaction"] or {}).get("interaction_id")
                if run["interaction"] is not None else None,
            }
            live_check(input_value["terminal_status"] == run["status"], "barrier_input_terminal_status")
            live_check(input_value["terminal_digest"] == domain_hash(SNAPSHOT_DOMAIN, snapshot_without),
                       "barrier_input_terminal_digest")
            expected_result = canonical_digest(run["result"]) if run["result"] is not None else None
            live_check(input_value["terminal_result_digest"] == expected_result,
                       "barrier_input_result_digest")
            run_blocking = sorted(
                debt["debt_id"] for debt in snap["debts"]
                if debt["run_id"] == row["run_id"] and debt["kind"] in DEBT_KINDS
                and debt["state"] in BLOCKING_STATES
            )
            if input_value["stage"] == "ready_for_successor":
                live_check(input_value["blocking_debt_ids"] == run_blocking,
                           "barrier_input_blocking_debts")
            else:
                live_check(input_value["blocking_debt_ids"] == [], "barrier_input_prefix_debts")
        else:
            live_check(row["input_digest"] == canonical_digest(row["input"]), "effect_input_digest")
        if row["status"] in {"succeeded", "failed", "unknown"}:
            live_check(row["outcome"] is not None and row["outcome_digest"] == canonical_digest(row["outcome"]),
                       "effect_outcome_digest")
    for row in snap["events"]:
        live_check(row["payload_digest"] == canonical_digest(row["payload"]), "event_payload_digest")
    for row in snap["debt_resolutions"]:
        live_check(row["payload_digest"] == canonical_digest(row["payload"]), "resolution_payload_digest")
    events = snap["events"]
    seqs = [int(row["global_seq"]) for row in events]
    allocator = snap["event_allocator"]
    live_check(len(allocator) == 1 and allocator[0]["singleton"] is True, "allocator_singleton")
    live_check(int(allocator[0]["next_global_seq"]) == (max(seqs) + 1 if seqs else 1),
               "allocator_next_exact")
    live_check(seqs == list(range(1, len(seqs) + 1)), "event_global_seq_contiguous")
    entity_seqs: dict[tuple[str, str], list[int]] = {}
    for row in events:
        entity_seqs.setdefault((row["entity_type"], row["entity_id"]), []).append(int(row["entity_seq"]))
    for values in entity_seqs.values():
        live_check(values == list(range(1, len(values) + 1)), "event_entity_seq_contiguous")


def checked_snapshot(observer: Any) -> dict[str, list[dict[str, Any]]]:
    snap = snapshot_18(observer)
    validate_snapshot(snap)
    return snap


def expect_no_change(before: Mapping[str, Any], after: Mapping[str, Any], code: str) -> None:
    if before != after:
        live_check(False, code)


# ---------------------------------------------------------------------------
# Live session/driver plumbing (independent of the hardcoded g4 _open_world)
# ---------------------------------------------------------------------------

class SqlSessionPort:
    """Canonical session command port over one LOGIN connection."""

    def __init__(self, connection: Any) -> None:
        self.connection = connection

    def send(self, request_canonical: bytes) -> bytes:
        request = parse_canonical_json(request_canonical)
        method = request["method"]
        if method not in {"start", "poll", "wait", "cancel", "respond"}:
            raise GateReject("session_method")
        with self.connection.cursor() as cursor:
            cursor.execute(f"SELECT v29_cordis.session_{method}(%s::bytea)", (request_canonical,))
            raw = bytes(cursor.fetchone()[0])
        self.connection.commit()
        return raw


class SqlDriver:
    """Minimal DriverPort adapter: claims and settles through frozen advance."""

    def __init__(self, connection: Any, observer: Any) -> None:
        self.connection = connection
        self.observer = observer

    def _run_row(self, run_id: str) -> tuple[Any, ...]:
        self.observer.rollback()
        with self.observer.cursor() as cursor:
            cursor.execute(
                "SELECT status, ended_at IS NOT NULL, interaction, cancel_intent, "
                " (SELECT count(*) FROM v29_cordis.effects e WHERE e.run_id=r.run_id "
                "   AND e.kind<>'barrier' AND e.status IN ('ready','claimed')) "
                "FROM v29_cordis.runs r WHERE r.run_id=%s::uuid",
                (run_id,),
            )
            row = cursor.fetchone()
        self.observer.rollback()
        if row is None:
            raise GateReject("run_missing")
        return row

    def observe(self, run_id: str) -> RunObservation:
        row = self._run_row(run_id)
        status = str(row[0])
        interaction = row[2] if isinstance(row[2], Mapping) else None
        return RunObservation(
            run_id=run_id, status=status,
            terminal=status in {"terminal_success", "terminal_failure",
                                "terminal_cancelled", "terminal_blocked"},
            blocked_unknown=status == "blocked_unknown",
            cancel_requested=row[3] is not None,
            active_effects=int(row[4]),
            waiting_interaction_id=(interaction or {}).get("interaction_id"),
        )

    def _context(self, run_id: str, current_effect: str) -> dict[str, Any]:
        self.observer.rollback()
        with self.observer.cursor() as cursor:
            cursor.execute("SELECT input FROM v29_cordis.runs WHERE run_id=%s::uuid", (run_id,))
            row = cursor.fetchone()
            cursor.execute(
                "SELECT effect_id::text, kind, status, input, outcome "
                "FROM v29_cordis.effects WHERE run_id=%s::uuid AND effect_id<>%s::uuid "
                "AND kind IN ('model_call','tool_call') ORDER BY created_at, effect_id",
                (run_id, current_effect),
            )
            history = [
                {"effect_id": r[0], "kind": r[1], "status": r[2], "input": r[3], "outcome": r[4]}
                for r in cursor.fetchall()
            ]
        self.observer.rollback()
        return {"run_input": row[0] if row else {}, "history": history}

    def step(self, run_id: str, *, allow_dispatch: bool = True) -> DriverStep | None:
        if not allow_dispatch:
            return None
        self.observer.rollback()
        with self.observer.cursor() as cursor:
            cursor.execute(
                "SELECT effect_id::text, kind, input FROM v29_cordis.effects "
                "WHERE run_id=%s::uuid AND kind IN ('model_call','tool_call') "
                "AND status='ready' ORDER BY created_at, effect_id LIMIT 1",
                (run_id,),
            )
            row = cursor.fetchone()
        self.observer.rollback()
        if row is None:
            return None
        effect_id, kind, effect_input = row[0], row[1], row[2]
        _raw, response, _request = fx.advance(
            self.connection, effect_id, fx.claim(5000), label="claim",
        )
        if not isinstance(response.get("claim"), Mapping):
            raise GateReject("claim_failed")
        context = self._context(run_id, effect_id)
        return DriverStep(effect_id=effect_id, token=dict(response["claim"]),
                          kind=kind, input=effect_input, context=context)

    def settle(self, run_id: str, effect_id: str, token: Mapping[str, Any],
               outcome: Mapping[str, Any]) -> Mapping[str, Any]:
        if outcome.get("claim") != token:
            raise GateReject("settlement_token_drift")
        _raw, response, _request = fx.advance(
            self.connection, effect_id, dict(outcome), label="settle",
        )
        if response.get("disposition") not in {"committed", "replay"}:
            raise GateReject("settlement_refused")
        return response

    def refresh(self, run_id: str) -> Mapping[str, Any]:
        with self.connection.cursor() as cursor:
            cursor.execute("SELECT v29_cordis.session_refresh_run(%s::uuid)", (run_id,))
            value = cursor.fetchone()[0]
        self.connection.commit()
        return value if isinstance(value, Mapping) else {}


def session_start(world: Any, api: SessionAPI, *, steps: int = 6) -> dict[str, Any]:
    client_key = "g2sr-client-" + uuid.uuid4().hex
    request_key = "g2sr-start-" + uuid.uuid4().hex
    started = api.start(
        principal=world.runtime_login, client_session_key=client_key,
        request_key=request_key, input={"text": "g2 successor readiness"},
        budget={"steps": steps}, catalog={"owner_fiber_id": world.runner_fiber},
    )
    validate_response_envelope(started)
    live_check(started["ok"] is True and started["disposition"] == "committed", "session_start_committed")
    live_check(started["session_id"] == derive_session_id(world.runtime_login, client_key),
               "session_id_deterministic")
    return started


def idle_callback_check(world: Any) -> None:
    """Proves the runtime connection and observer are IDLE before fake IO."""
    live_check(world.runtime.info.transaction_status == 0, "runtime_connection_idle")
    live_check(world.bootstrap.info.transaction_status == 0, "observer_connection_idle")
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT state FROM pg_stat_activity WHERE pid = %s",
            (world.runtime.info.backend_pid,),
        )
        row = cursor.fetchone()
    world.bootstrap.rollback()
    live_check(row is not None and row[0] == "idle", "runtime_backend_idle")


def final_model(dispatch: Any, context: Any) -> dict[str, Any]:
    return {"text": "done", "tool_calls": [], "interaction": None, "final": True, "usage": None}


def drive_run_terminal(world: Any, api: SessionAPI, driver: SqlDriver, *,
                       label: str, steps: int = 3) -> dict[str, Any]:
    started = session_start(world, api, steps=steps)
    run_id = started["run_id"]

    def model(dispatch: Any, context: Any) -> dict[str, Any]:
        idle_callback_check(world)
        return final_model(dispatch, context)

    gateway = FakeProviderGateway(model_handler=model)
    result = RuntimeWorker(driver, gateway, max_steps=3).drive(run_id)
    live_check(result["terminal"] is True and result["status"] == "terminal_success",
               "run_terminal_success")
    live_check(result["steps"] >= 1 and result["steps"] <= 3, "run_steps_bounded")
    live_check(gateway.send_count >= 1, "gateway_called")
    return started


def drive_tool_path(world: Any, api: SessionAPI, driver: SqlDriver) -> dict[str, Any]:
    """The real model -> two tool calls -> model final path from test_agent_loop."""
    started = session_start(world, api, steps=6)
    run_id = started["run_id"]
    seen_contexts: list[Mapping[str, Any]] = []

    def model(dispatch: Any, context: Any) -> dict[str, Any]:
        idle_callback_check(world)
        seen_contexts.append(context)
        if len(seen_contexts) == 1:
            return {
                "text": "use tools",
                "tool_calls": [
                    {"call_id": "call-a", "key": "slot:tools:main", "args": {"n": 1}},
                    {"call_id": "call-b", "key": "slot:tools:second", "args": {"n": 2}},
                ],
                "interaction": None, "final": False, "usage": None,
            }
        return {"text": "finished", "tool_calls": [], "interaction": None,
                "final": True, "usage": None}

    def tool(dispatch: Any, context: Any) -> dict[str, Any]:
        idle_callback_check(world)
        return {"status": "ok", "output": {"value": dispatch.input["args"]["n"]}, "usage": None}

    gateway = FakeProviderGateway(
        model_handler=model,
        tool_handlers={"slot:tools:main": tool, "slot:tools:second": tool},
    )
    result = RuntimeWorker(driver, gateway, max_steps=8).drive(run_id)
    live_check(result["terminal"] is True and result["status"] == "terminal_success",
               "tool_path_terminal_success")
    live_check(result["steps"] == 4, "tool_path_four_steps")
    live_check(len(seen_contexts) == 2, "tool_path_two_model_dispatches")
    history = seen_contexts[1].get("history", [])
    tool_results = [item for item in history if item["kind"] == "tool_call" and item["status"] == "succeeded"]
    live_check(len(tool_results) == 2, "tool_path_two_tool_results")
    live_check(all(item["outcome"]["body"]["kind"] == "tool_call" for item in tool_results),
               "tool_path_pinned_receipts")
    live_check(gateway.send_count == 4, "tool_path_send_count")
    return started


def install_world(cluster: Any, bootstrap: Any, bag: ConnectionBag, prefix: str) -> Any:
    loader = open_login(cluster, "v29_loader_admin", bag)
    runtime = open_login(cluster, "v29_runtime", bag)
    operator = open_login(cluster, "v29_operator", bag)
    readonly = open_login(cluster, "v29_readonly", bag)
    root = fx.install_root(loader.connection, label=f"{prefix} root")
    root_owner = fx.activate(loader.connection, bootstrap, root.payload["fiber_id"],
                             max_steps=64, label=f"{prefix} root activation").owner
    model = fx.install_owned(
        loader.connection, bootstrap, root_owner,
        provides=[{"key": "slot:model:main", "descriptor": {"capability": "model_call"},
                   "contract_version": "g2sr-model-v1"}],
        label=f"{prefix} model provider",
    )
    fx.activate(loader.connection, bootstrap, model.payload["fiber_id"], max_steps=64,
                label=f"{prefix} model activation")
    tools = fx.install_owned(
        loader.connection, bootstrap, root_owner,
        provides=[{"key": "slot:tools:main", "descriptor": {"capability": "tool_call"},
                   "contract_version": "g2sr-tools-v1"}],
        label=f"{prefix} tool provider",
    )
    fx.activate(loader.connection, bootstrap, tools.payload["fiber_id"], max_steps=64,
                label=f"{prefix} tool activation")
    tools2 = fx.install_owned(
        loader.connection, bootstrap, root_owner,
        provides=[{"key": "slot:tools:second", "descriptor": {"capability": "tool_call"},
                   "contract_version": "g2sr-tools-v2"}],
        label=f"{prefix} second tool provider",
    )
    fx.activate(loader.connection, bootstrap, tools2.payload["fiber_id"], max_steps=64,
                label=f"{prefix} second tool activation")
    runner = fx.install_owned(
        loader.connection, bootstrap, root_owner,
        requires=["slot:model:main", "slot:tools:main", "slot:tools:second"],
        label=f"{prefix} runner",
    )
    runner_owner = fx.activate(loader.connection, bootstrap, runner.payload["fiber_id"],
                               max_steps=64, label=f"{prefix} runner activation").owner
    return dataclasses.make_dataclass("LiveWorld", [
        "cluster", "bootstrap", "loader", "runtime", "operator", "readonly",
        "runtime_login", "operator_login", "loader_login", "readonly_login",
        "runner_fiber",
    ])(
        cluster=cluster, bootstrap=bootstrap, loader=loader.connection,
        runtime=runtime.connection, operator=operator.connection,
        readonly=readonly.connection, runtime_login=runtime.login,
        operator_login=operator.login, loader_login=loader.login,
        readonly_login=readonly.login, runner_fiber=runner_owner.fiber_id,
    )


def bootstrap_rows(connection: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            return fx._fetch_dicts(cursor, sql, params)
    finally:
        connection.rollback()


def bootstrap_one(connection: Any, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any]:
    rows = bootstrap_rows(connection, sql, params)
    if len(rows) != 1:
        raise GateReject("singleton_read")
    return rows[0]


def sqlstate(exc: BaseException) -> str | None:
    return getattr(exc, "pgcode", None) or getattr(exc, "sqlstate", None)


def begin_rc(connection: Any) -> None:
    """Start an explicit READ COMMITTED transaction (idle -> in-transaction)."""
    live_check(connection.info.transaction_status == 0, "connection_was_idle")
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
    live_check(connection.info.transaction_status == 2, "explicit_rc_tx_open")


def open_readonly_observer(cluster: Any, bag: ConnectionBag) -> Any:
    """Independent bootstrap connection forced READ ONLY; takes no business locks."""
    observer = bag.add(cluster.connect())
    observer.set_session(readonly=True, isolation_level="READ COMMITTED")
    observer.commit()
    live_check(observer.info.transaction_status == 0, "observer_idle")
    row = bootstrap_one(observer, "SHOW transaction_read_only")
    live_check(row["transaction_read_only"] == "on", "observer_default_read_only")
    return observer


# ---------------------------------------------------------------------------
# Barrier stage authority wrapper + response oracle
# ---------------------------------------------------------------------------

COMMITTED_KEYS = frozenset({
    "v", "ok", "disposition", "run_id", "stage", "stage_seq", "effect_id",
    "stage_input", "stage_input_digest", "stage_receipt_digest", "terminal_digest",
    "barrier_digest", "ordered_stage_receipts", "debt_ids", "ready",
})
BLOCKED_KEYS = frozenset({"v", "ok", "disposition", "stage", "error"})


def call_barrier_stage(connection: Any, run_id: str, stage: str,
                       *, commit: bool = True) -> dict[str, Any]:
    """Execute the real barrier_stage SQL function; fetch, optionally commit."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.barrier_stage(%s::uuid, %s)", (run_id, stage))
        raw = bytes(cursor.fetchone()[0])
    if commit:
        connection.commit()
    response = parse_canonical_json(raw)
    live_check(raw == canonical_json_bytes(response), "barrier_response_canonical")
    return response


def expected_replay(first_response: Mapping[str, Any]) -> dict[str, Any]:
    """Exact-field replay: first committed response minus stage_input, disposition=replay."""
    value = {key: copy.deepcopy(item) for key, item in first_response.items() if key != "stage_input"}
    value["disposition"] = "replay"
    return value


def assert_blocked_response(response: Mapping[str, Any], blocking_ids: list[str]) -> None:
    live_check(set(response) == BLOCKED_KEYS, "blocked_response_keys")
    live_check(response.get("v") == 1 and response.get("ok") is False, "blocked_response_ok")
    live_check(response.get("disposition") == "stale", "blocked_response_disposition")
    live_check(response.get("stage") == "ready_for_successor", "blocked_response_stage")
    error = response.get("error")
    live_check(isinstance(error, Mapping) and set(error) == {"code", "retryable", "detail"},
               "blocked_response_error_shape")
    live_check(error["code"] == "blocked_unknown" and error["retryable"] is True,
               "blocked_response_error_code")
    live_check(error["detail"] == {"debt_ids": sorted(blocking_ids)}, "blocked_response_debt_ids")
    live_check(response == {
        "v": 1, "ok": False, "disposition": "stale", "stage": "ready_for_successor",
        "error": {"code": "blocked_unknown", "retryable": True,
                  "detail": {"debt_ids": sorted(blocking_ids)}},
    }, "blocked_response_exact")


def expected_stage_input(run_row: Mapping[str, Any], stage: str,
                         blocking_ids: list[str]) -> dict[str, Any]:
    snapshot_without = {
        "status": run_row["status"],
        "scope_id": run_row["scope_id"],
        "driving_generation": int(run_row["driving_generation"]),
        "waiting_interaction_id": (run_row["interaction"] or {}).get("interaction_id")
        if run_row["interaction"] is not None else None,
    }
    result_digest = canonical_digest(run_row["result"]) if run_row["result"] is not None else None
    return {
        "run_id": run_row["run_id"],
        "stage": stage,
        "terminal_status": run_row["status"],
        "terminal_result_digest": result_digest,
        "terminal_digest": domain_hash(SNAPSHOT_DOMAIN, snapshot_without),
        "blocking_debt_ids": sorted(blocking_ids) if stage == "ready_for_successor" else [],
    }


def assert_committed_stage(response: Mapping[str, Any], *, run_row: Mapping[str, Any],
                           stage: str, seq: int, blocking_ids: list[str],
                           run_debt_ids: list[str],
                           earlier_receipts: list[dict[str, Any]]) -> dict[str, Any]:
    live_check(set(response) == COMMITTED_KEYS, "committed_response_keys")
    live_check(response["v"] == 1 and response["ok"] is True, "committed_response_ok")
    live_check(response["disposition"] == "committed", "committed_disposition")
    run_id = run_row["run_id"]
    live_check(response["run_id"] == run_id and response["stage"] == stage, "committed_identity")
    live_check(response["stage_seq"] == seq, "committed_stage_seq")
    stage_input = response["stage_input"]
    live_check(stage_input == expected_stage_input(run_row, stage, blocking_ids),
               "committed_stage_input_exact")
    input_digest = domain_hash(STAGE_INPUT_DOMAIN_NAME, stage_input)
    live_check(response["stage_input_digest"] == input_digest, "committed_input_digest")
    effect_id = str(uuid.UUID(hashlib.md5(
        f"{BARRIER_EFFECT_PREFIX}{run_id}/{stage}/{input_digest}".encode("utf-8")
    ).hexdigest()))
    live_check(response["effect_id"] == effect_id, "committed_effect_formula")
    receipt_digest = domain_hash(STAGE_RECEIPT_DOMAIN_NAME, {
        "run_id": run_id, "stage": stage,
        "stage_input_digest": input_digest, "effect_id": effect_id,
    })
    live_check(response["stage_receipt_digest"] == receipt_digest, "committed_receipt_digest")
    live_check(response["terminal_digest"] == stage_input["terminal_digest"], "committed_terminal_digest")
    this_receipt = {"stage": stage, "seq": seq, "effect_id": effect_id, "digest": receipt_digest}
    expected_receipts = list(earlier_receipts) + [this_receipt]
    live_check(response["ordered_stage_receipts"] == expected_receipts, "committed_ordered_receipts")
    if stage == "ready_for_successor":
        if not blocking_ids:
            live_check(response["ready"] is True, "ready_flag")
            live_check(response["debt_ids"] == sorted(run_debt_ids), "ready_debt_snapshot")
            expected_barrier = domain_hash(BARRIER_DOMAIN_NAME, {
                "run_id": run_id,
                "terminal_digest": stage_input["terminal_digest"],
                "ordered_stage_receipts": expected_receipts,
                "debt_ids": sorted(run_debt_ids),
                "ready": True,
            })
            live_check(response["barrier_digest"] == expected_barrier, "ready_barrier_digest")
        else:
            live_check(False, "ready_with_blocking_debts")
    else:
        live_check(response["ready"] is False and response["barrier_digest"] is None,
                   "prefix_not_ready")
        live_check(response["debt_ids"] == [], "prefix_debt_ids_empty")
    return this_receipt


def assert_stage_witness(observer: Any, *, run_id: str, run_row: Mapping[str, Any],
                         published: int, blocking_ids: list[str], run_debt_ids: list[str],
                         first_responses: Mapping[str, Mapping[str, Any]]) -> None:
    readiness = bootstrap_rows(
        observer,
        "SELECT stage, stage_seq, effect_id::text, stage_input_digest, stage_receipt_digest, "
        " ready, barrier_digest, terminal_digest, ordered_stage_receipts, debt_ids "
        "FROM v29_cordis.successor_readiness WHERE run_id=%s::uuid "
        "ORDER BY stage_seq, stage", (run_id,),
    )
    live_check(len(readiness) == published, "witness_row_count")
    live_check([row["stage"] for row in readiness] == list(BARRIER_STAGES[:published]),
               "witness_exact_stage_order")
    live_check(len({row["effect_id"] for row in readiness}) == published, "witness_unique_effect")
    effects = bootstrap_rows(
        observer,
        "SELECT effect_id::text, kind, status, input, input_digest FROM v29_cordis.effects "
        "WHERE run_id=%s::uuid AND kind='barrier' ORDER BY effect_id", (run_id,),
    )
    live_check(len(effects) == published, "barrier_effect_count")
    live_check({row["effect_id"] for row in effects} == {row["effect_id"] for row in readiness},
               "barrier_effects_match_witness")
    receipts_so_far: list[dict[str, Any]] = []
    for index, row in enumerate(readiness):
        stage = BARRIER_STAGES[index]
        seq = index + 1
        first = first_responses[stage]
        live_check(row["stage"] == stage and row["stage_seq"] == seq, "witness_stage_seq")
        live_check(row["effect_id"] == first["effect_id"], "witness_effect_matches_response")
        live_check(row["stage_input_digest"] == first["stage_input_digest"], "witness_input_digest")
        live_check(row["stage_receipt_digest"] == first["stage_receipt_digest"], "witness_receipt_digest")
        live_check(row["ordered_stage_receipts"] == first["ordered_stage_receipts"],
                   "witness_receipts_frozen")
        live_check(row["debt_ids"] == first["debt_ids"], "witness_debt_ids_frozen")
        live_check(row["terminal_digest"] == first["terminal_digest"], "witness_terminal_digest")
        live_check(row["barrier_digest"] == first["barrier_digest"], "witness_barrier_digest")
        live_check(row["ready"] is first["ready"], "witness_ready_flag")
        if seq < 6:
            live_check(row["ready"] is False and row["barrier_digest"] is None
                       and row["debt_ids"] == [], "witness_prefix_shape")
            live_check(row["terminal_digest"] == domain_hash(SNAPSHOT_DOMAIN, {
                "status": run_row["status"], "scope_id": run_row["scope_id"],
                "driving_generation": int(run_row["driving_generation"]),
                "waiting_interaction_id": (run_row["interaction"] or {}).get("interaction_id")
                if run_row["interaction"] is not None else None,
            }), "witness_terminal_digest_formula")
        else:
            live_check(row["ready"] is True, "witness_ready_true")
            live_check(row["debt_ids"] == sorted(run_debt_ids), "witness_full_debt_snapshot")
            live_check(row["barrier_digest"] == domain_hash(BARRIER_DOMAIN_NAME, {
                "run_id": run_id,
                "terminal_digest": row["terminal_digest"],
                "ordered_stage_receipts": row["ordered_stage_receipts"],
                "debt_ids": row["debt_ids"],
                "ready": True,
            }), "witness_barrier_digest_formula")
        receipts_so_far.append({
            "stage": stage, "seq": seq, "effect_id": row["effect_id"],
            "digest": row["stage_receipt_digest"],
        })
        live_check(row["ordered_stage_receipts"] == receipts_so_far, "witness_prefix_receipts")
    live_check(sum(1 for row in readiness if row["ready"]) == (1 if published == 6 and not blocking_ids else 0),
               "witness_unique_ready")
    effect_by_id = {row["effect_id"]: row for row in effects}
    for row in readiness:
        effect = effect_by_id[row["effect_id"]]
        live_check(effect["kind"] == "barrier" and effect["status"] == "succeeded", "witness_effect_shape")
        live_check(effect["input"] == first_responses[row["stage"]]["stage_input"], "witness_effect_input")


def run_prefix_stages(world: Any, run_id: str, *,
                      runtime_connection: Any = None,
                      observer: Any = None) -> dict[str, dict[str, Any]]:
    """Commit drain..teardown (five stages) and return the first responses."""
    connection = runtime_connection if runtime_connection is not None else world.runtime
    reader = observer if observer is not None else world.bootstrap
    first: dict[str, dict[str, Any]] = {}
    receipts: list[dict[str, Any]] = []
    for index, stage in enumerate(BARRIER_STAGES[:5]):
        run_row = bootstrap_one(
            reader,
            "SELECT run_id::text, status, scope_id::text, driving_generation, interaction, result "
            "FROM v29_cordis.runs WHERE run_id=%s::uuid", (run_id,),
        )
        response = call_barrier_stage(connection, run_id, stage)
        receipt = assert_committed_stage(
            response, run_row=run_row, stage=stage, seq=index + 1, blocking_ids=[],
            run_debt_ids=[], earlier_receipts=receipts,
        )
        receipts.append(receipt)
        first[stage] = response
    return first


def assert_exact_replay(connection: Any, run_id: str, stage: str,
                        first_response: Mapping[str, Any]) -> None:
    """Committed stage replay: exact field set, zero writes, exact digest."""
    response = call_barrier_stage(connection, run_id, stage)
    live_check(response == expected_replay(first_response), "replay_exact_fields")
    live_check("stage_input" not in response, "replay_omits_stage_input")
    live_check(response["stage_input_digest"] == first_response["stage_input_digest"],
               "replay_input_digest")
    recomputed = domain_hash(STAGE_INPUT_DOMAIN_NAME, first_response["stage_input"])
    live_check(recomputed == response["stage_input_digest"], "replay_recomputed_digest")


# ---------------------------------------------------------------------------
# Consumption-only debt fixtures and real operator debt_resolve contract
# ---------------------------------------------------------------------------

CONSUMPTION_PRINCIPAL = "g2sr-consumption-fixture"
CONSUMPTION_REASON = "consumption_only_fixture"
CONSUMPTION_EVIDENCE = "debt_fixture=consumption-only"


def seed_consumption_debt(world: Any, run_id: str, kind: str, state: str) -> str:
    """Bootstrap-only fixture for R01-R28 consumption; never producer credit.

    Only `open` is seeded here because `debts_resolution_shape` requires
    resolved_at/resolution_ref for terminal states.  resolved and
    accepted_unknown are reached through the real operator debt_resolve path.
    """
    live_check(state in {"open", "reconciling"}, "seed_state_open_only")
    debt_id = str(uuid.uuid4())
    world.bootstrap.rollback()
    with world.bootstrap.cursor() as cursor:
        cursor.execute("SET LOCAL ROLE v29_cordis_executor")
        cursor.execute(
            "INSERT INTO v29_cordis.debts(debt_id, kind, state, principal, run_id, "
            " evidence_ref, reason_code) VALUES (%s::uuid, %s, %s, %s, %s::uuid, %s, %s)",
            (debt_id, kind, state, CONSUMPTION_PRINCIPAL, run_id, CONSUMPTION_EVIDENCE, CONSUMPTION_REASON),
        )
        cursor.execute("RESET ROLE")
    world.bootstrap.commit()
    rows = bootstrap_rows(
        world.bootstrap,
        "SELECT debt_id::text, kind, state, principal, run_id::text, evidence_ref, reason_code, "
        " resolved_at, resolution_ref, effect_id, fiber_id, episode_id "
        "FROM v29_cordis.debts WHERE debt_id=%s::uuid", (debt_id,),
    )
    live_check(len(rows) == 1, "fixture_debt_committed")
    row = rows[0]
    live_check(row["kind"] == kind and row["state"] == state and row["run_id"] == run_id,
               "fixture_debt_reread")
    live_check(row["resolved_at"] is None and row["resolution_ref"] is None, "fixture_debt_open_shape")
    return debt_id


def debt_resolve_request(*, request_key: str, debt_id: str, resolution_kind: str,
                         resolution_ref: str, evidence_ref: str) -> bytes:
    return canonical_json_bytes({
        "schema": "v29-cordis-command-request/v1",
        "v": 1,
        "principal": "operator",
        "request_key": request_key,
        "method": "debt_resolve",
        "payload": {
            "debt_id": debt_id,
            "resolution_kind": resolution_kind,
            "resolution_ref": resolution_ref,
            "evidence_ref": evidence_ref,
        },
    })


def call_debt_resolve(connection: Any, request: bytes, *, commit: bool = True) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (request,))
        raw = bytes(cursor.fetchone()[0])
    if commit:
        connection.commit()
    response = parse_canonical_json(raw)
    live_check(raw == canonical_json_bytes(response), "resolve_response_canonical")
    return response


def assert_resolve_response(response: Mapping[str, Any], *, debt_id: str,
                             resolution_kind: str) -> str:
    live_check(response.get("schema") == "v29-cordis-response/v1" and response.get("v") == 1,
               "resolve_response_shape")
    live_check(response.get("ok") is True and response.get("disposition") == "committed",
               "resolve_committed")
    result = response.get("result")
    live_check(isinstance(result, Mapping) and set(result) == {"debt_id", "state", "resolution_id"},
               "resolve_result_shape")
    live_check(result["debt_id"] == debt_id and result["state"] == resolution_kind,
               "resolve_result_values")
    resolution_id = result["resolution_id"]
    live_check(UUID_TEXT(resolution_id), "resolve_result_uuid")
    live_check(response.get("error") is None, "resolve_error_null")
    return resolution_id


def assert_resolve_delta(before: Mapping[str, Any], after: Mapping[str, Any], *,
                         debt_id: str, resolution_id: str, resolution_kind: str,
                         resolution_ref: str, evidence_ref: str,
                         operator_login: str) -> None:
    """Exact resolve differential: one resolution + d's resolved-field update."""
    diff = snapshot_diff(before, after)
    live_check(set(diff) == {"debts", "debt_resolutions"}, "resolve_delta_tables")
    live_check(not diff["debt_resolutions"].get("updated")
               and not diff["debt_resolutions"].get("deleted"), "resolve_no_resolution_update")
    inserted = diff["debt_resolutions"]["inserted"]
    live_check(len(inserted) == 1, "resolve_one_resolution")
    resolution = next(iter(inserted.values()))
    live_check(resolution["resolution_id"] == resolution_id, "resolve_id_matches")
    live_check(resolution["debt_id"] == debt_id, "resolve_debt_matches")
    expected_principal = str(fx.principal_id(operator_login))
    live_check(resolution["principal"] == expected_principal, "resolve_principal")
    live_check(resolution["resolution_kind"] == resolution_kind, "resolve_kind_column")
    live_check(resolution["resolution_ref"] == resolution_ref, "resolve_ref_column")
    live_check(resolution["evidence_ref"] == evidence_ref, "resolve_evidence_column")
    expected_payload = {
        "resolution_kind": resolution_kind, "resolution_ref": resolution_ref,
        "evidence_ref": evidence_ref,
    }
    live_check(resolution["payload"] == expected_payload, "resolve_payload_exact")
    live_check(resolution["payload_digest"] == canonical_digest(expected_payload),
               "resolve_payload_digest")
    live_check(isinstance(resolution["created_at"], str) and resolution["created_at"],
               "resolve_created_at")
    live_check(not diff["debts"]["inserted"] and not diff["debts"]["deleted"],
               "resolve_debt_no_insert")
    live_check(set(diff["debts"]["updated"]) == {(debt_id,)}, "resolve_single_debt_update")
    debt_entry = diff["debts"]["updated"][(debt_id,)]
    live_check(set(debt_entry["logical_fields"]) == {"state", "resolution_ref", "resolved_at", "updated_at"},
               "resolve_debt_exact_fields")
    live_check(debt_entry["logical_fields"]["state"]["before"] in {"open", "reconciling", "accepted_unknown"},
               "resolve_previous_state")
    live_check(debt_entry["logical_fields"]["state"]["after"] == resolution_kind, "resolve_state_after")
    live_check(debt_entry["logical_fields"]["resolution_ref"]["after"] == resolution_ref,
               "resolve_debt_ref_after")
    resolved_at = debt_entry["logical_fields"]["resolved_at"]["after"]
    updated_at = debt_entry["logical_fields"]["updated_at"]["after"]
    live_check(isinstance(resolved_at, str) and resolved_at, "resolve_resolved_at")
    live_check(isinstance(updated_at, str) and updated_at, "resolve_updated_at")
    live_check(debt_entry["logical_fields"]["resolved_at"]["before"] is None,
               "resolve_resolved_at_from_null")
    live_check(isinstance(debt_entry["logical_fields"]["updated_at"]["before"], str)
               and debt_entry["logical_fields"]["updated_at"]["before"],
               "resolve_updated_at_was_set")
    # Frozen debt_resolve sets resolved_at and updated_at with two separate
    # clock_timestamp() calls in one UPDATE, so they may differ by microseconds;
    # both must still be valid timestamps from that single statement.
    resolved_dt = datetime.fromisoformat(resolved_at)
    updated_dt = datetime.fromisoformat(updated_at)
    live_check(abs((updated_dt - resolved_dt).total_seconds()) < 1.0,
               "resolve_updated_at_same_statement")
    live_check(debt_entry["xmin_changed"] is True, "resolve_xmin")


def resolve_debt_on(connection: Any, observer: Any, operator_login: str,
                    debt_id: str, resolution_kind: str,
                    label: str) -> tuple[dict[str, Any], str]:
    """Real operator debt_resolve with exact single-resolution proof."""
    live_check(resolution_kind in {"resolved", "accepted_unknown"}, "resolve_kind")
    ref = f"{label}-{uuid.uuid4().hex[:12]}"[:120]
    evidence_ref = "g2sr-evidence-" + uuid.uuid4().hex[:8]
    request = debt_resolve_request(
        request_key=f"g2sr-resolve-{uuid.uuid4().hex}", debt_id=debt_id,
        resolution_kind=resolution_kind, resolution_ref=ref, evidence_ref=evidence_ref,
    )
    before = checked_snapshot(observer)
    begin_rc(connection)
    response = call_debt_resolve(connection, request)
    resolution_id = assert_resolve_response(response, debt_id=debt_id,
                                           resolution_kind=resolution_kind)
    after = checked_snapshot(observer)
    assert_resolve_delta(
        before, after, debt_id=debt_id, resolution_id=resolution_id,
        resolution_kind=resolution_kind, resolution_ref=ref,
        evidence_ref=evidence_ref, operator_login=operator_login,
    )
    # exact replay of the original resolution_ref returns the original resolution_id, zero writes
    replay_before = checked_snapshot(observer)
    replay_request = debt_resolve_request(
        request_key=f"g2sr-resolve-replay-{uuid.uuid4().hex}", debt_id=debt_id,
        resolution_kind=resolution_kind, resolution_ref=ref, evidence_ref=evidence_ref,
    )
    begin_rc(connection)
    replayed = call_debt_resolve(connection, replay_request)
    live_check(replayed.get("ok") is True and replayed.get("disposition") == "replay",
               "resolve_replay_disposition")
    live_check(replayed.get("result", {}).get("resolution_id") == resolution_id,
               "resolve_replay_original_id")
    live_check(replayed.get("result", {}).get("debt_id") == debt_id
               and replayed.get("result", {}).get("state") == resolution_kind,
               "resolve_replay_result")
    replay_after = checked_snapshot(observer)
    expect_no_change(replay_before, replay_after, "resolve_replay_zero_write")
    return response, ref


def resolve_debt_contract(world: Any, debt_id: str, resolution_kind: str,
                          label: str) -> tuple[dict[str, Any], str]:
    return resolve_debt_on(world.operator, world.bootstrap, world.operator_login,
                           debt_id, resolution_kind, label)


# ---------------------------------------------------------------------------
# Cluster B: fresh g4r catalog / ACL / dispute contract checks
# ---------------------------------------------------------------------------

def _catalog_snapshot(connection: Any) -> dict[str, Any]:
    queries = {
        "role_attributes": """
            SELECT rolname, rolcanlogin, rolinherit, rolsuper, rolcreatedb, rolcreaterole,
                   rolreplication, rolbypassrls, rolconnlimit
            FROM pg_roles WHERE rolname = ANY(%s::text[]) OR rolname ~ %s ORDER BY rolname
        """,
        "role_memberships": """
            SELECT member.rolname::text AS member, group_role.rolname::text AS group_role,
                   grantor.rolname::text AS grantor, m.admin_option
            FROM pg_auth_members m
            JOIN pg_roles member ON member.oid = m.member
            JOIN pg_roles group_role ON group_role.oid = m.roleid
            JOIN pg_roles grantor ON grantor.oid = m.grantor
            WHERE member.rolname::text = ANY(%s::text[]) OR member.rolname ~ %s
               OR group_role.rolname::text = ANY(%s::text[])
            ORDER BY member.rolname, group_role.rolname
        """,
        "schema_privileges": """
            WITH important_roles AS (
              SELECT rolname::text AS rolname FROM pg_roles
              WHERE rolname::text = ANY(%s::text[]) OR rolname ~ %s
            ), target AS (
              SELECT n.oid, n.nspname::text AS nspname, owner.rolname::text AS owner_name,
                     n.nspacl::text AS acl
              FROM pg_namespace n JOIN pg_roles owner ON owner.oid = n.nspowner
              WHERE n.nspname = 'v29_cordis'
            ), privileges AS (
              SELECT t.oid, ir.rolname,
                     jsonb_build_object('usage', has_schema_privilege(ir.rolname, t.nspname, 'USAGE'),
                                        'create', has_schema_privilege(ir.rolname, t.nspname, 'CREATE')) AS p
              FROM target t CROSS JOIN important_roles ir
            )
            SELECT t.nspname, t.owner_name, t.acl,
                   jsonb_object_agg(p.rolname, p.p ORDER BY p.rolname) AS effective_privileges
            FROM target t JOIN privileges p ON p.oid = t.oid GROUP BY t.nspname, t.owner_name, t.acl
        """,
        "table_privileges": """
            WITH important_roles AS (
              SELECT rolname::text AS rolname FROM pg_roles
              WHERE rolname::text = ANY(%s::text[]) OR rolname ~ %s
            ), target AS (
              SELECT c.oid, n.nspname::text AS nspname, c.relname::text AS relname,
                     owner.rolname::text AS owner_name, c.relacl::text AS acl
              FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
              JOIN pg_roles owner ON owner.oid = c.relowner
              WHERE n.nspname = 'v29_cordis' AND c.relkind = 'r'
            ), privileges AS (
              SELECT t.oid, ir.rolname,
                     jsonb_build_object('select', has_table_privilege(ir.rolname, t.oid::regclass, 'SELECT'),
                                        'insert', has_table_privilege(ir.rolname, t.oid::regclass, 'INSERT'),
                                        'update', has_table_privilege(ir.rolname, t.oid::regclass, 'UPDATE'),
                                        'delete', has_table_privilege(ir.rolname, t.oid::regclass, 'DELETE')) AS p
              FROM target t CROSS JOIN important_roles ir
            )
            SELECT t.nspname, t.relname, t.owner_name, t.acl,
                   jsonb_object_agg(p.rolname, p.p ORDER BY p.rolname) AS effective_privileges
            FROM target t JOIN privileges p ON p.oid = t.oid
            GROUP BY t.nspname, t.relname, t.owner_name, t.acl
            ORDER BY t.nspname, t.relname
        """,
        "step13_function_execute": """
            WITH important_roles AS (
              SELECT rolname::text AS rolname FROM pg_roles
              WHERE rolname::text = ANY(%s::text[]) OR rolname ~ %s
            ), target AS (
              SELECT p.oid, n.nspname::text AS nspname, p.proname::text AS proname,
                     owner.rolname::text AS owner_name,
                     p.oid::regprocedure::text AS signature,
                     pg_get_function_identity_arguments(p.oid) AS identity_args,
                     p.prosecdef, p.proconfig, p.proacl::text AS acl,
                     EXISTS (SELECT 1 FROM aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
                              WHERE a.grantee = 0) AS public_execute,
                     (SELECT count(*) FROM aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
                       WHERE a.grantee <> p.proowner AND a.grantee <> 0 AND a.privilege_type = 'EXECUTE'
                         AND NOT a.is_grantable) AS non_owner_grants
              FROM pg_proc p
              JOIN pg_namespace n ON n.oid = p.pronamespace
              JOIN pg_roles owner ON owner.oid = p.proowner
              WHERE n.nspname = 'v29_cordis'
                AND p.proname IN ('g4_barrier_blocking_debts','barrier_stage','g4_report_execution_debt')
            ), privileges AS (
              SELECT t.oid, ir.rolname,
                     has_function_privilege(ir.rolname, t.oid::regprocedure, 'EXECUTE') AS execute_allowed
              FROM target t CROSS JOIN important_roles ir
            ), execute_maps AS (
              SELECT oid, jsonb_object_agg(rolname, execute_allowed ORDER BY rolname) AS execute_effective
              FROM privileges GROUP BY oid
            )
            SELECT t.nspname, t.proname, t.signature, t.identity_args, t.owner_name, t.prosecdef,
                   t.proconfig, t.acl, t.public_execute, t.non_owner_grants, em.execute_effective
            FROM target t JOIN execute_maps em ON em.oid = t.oid
            ORDER BY t.nspname, t.proname, t.signature
        """,
    }
    fixed_roles = list(fx.FIXED_ROLES)
    connection.rollback()
    data: dict[str, Any] = {}
    with connection.cursor() as cursor:
        for name, query in queries.items():
            if name == "role_attributes":
                params: tuple[Any, ...] = (fixed_roles, fx.LOGIN_PATTERN)
            elif name in {"schema_privileges", "table_privileges"}:
                params = (fixed_roles, fx.LOGIN_PATTERN)
            elif name == "role_memberships":
                params = (fixed_roles, fx.LOGIN_PATTERN, fixed_roles)
            else:
                params = (fixed_roles, fx.LOGIN_PATTERN)
            data[name] = fx._fetch_dicts(cursor, query, params)
    connection.rollback()
    return data


def _assert_step13_acl(data: Mapping[str, Any]) -> None:
    rows = {row["proname"]: row for row in data["step13_function_execute"]}
    live_check(set(rows) == {"g4_barrier_blocking_debts", "barrier_stage", "g4_report_execution_debt"},
               "step13_catalog_inventory")
    for name, row in rows.items():
        live_check(row["owner_name"] == "v29_cordis_executor", "step13_owner")
        live_check(row["public_execute"] is False, "step13_public_revoked")
        effective = row["execute_effective"]
        live_check(effective.get("v29_migration_admin") is False, "step13_migration_admin_denied")
        live_check(effective.get("v29_exec_owner") is False, "step13_exec_owner_denied")
        live_check(effective.get("v29_obligation_service") is False, "step13_obligation_denied")
        live_check(effective.get("v29_wasm_extension_owner") is False, "step13_wasm_owner_denied")
        live_check(effective.get("v29_wasm_executor") is False, "step13_wasm_executor_denied")
        live_check(effective.get("v29_wasm_receipt_writer") is False, "step13_wasm_receipt_denied")
        live_check(effective.get("v29_cordis_executor") is True, "step13_owner_execute")
    helper = rows["g4_barrier_blocking_debts"]
    live_check(int(helper["non_owner_grants"]) == 0, "helper_no_execute_grantees")
    live_check(helper["execute_effective"].get("v29_runtime") is False, "helper_runtime_denied")
    live_check(helper["execute_effective"].get("v29_operator") is False, "helper_operator_denied")
    live_check(helper["execute_effective"].get("v29_loader_admin") is False, "helper_loader_denied")
    live_check(helper["execute_effective"].get("v29_readonly") is False, "helper_readonly_denied")
    live_check(helper["prosecdef"] is False, "helper_security_invoker")
    live_check(helper["identity_args"] == "p_run uuid", "helper_signature")
    live_check(helper["signature"] == "v29_cordis.g4_barrier_blocking_debts(uuid)", "helper_signature")
    barrier = rows["barrier_stage"]
    live_check(int(barrier["non_owner_grants"]) == 1, "barrier_single_execute_grantee")
    live_check(barrier["execute_effective"].get("v29_runtime") is True, "barrier_runtime_execute")
    live_check(barrier["execute_effective"].get("v29_operator") is False, "barrier_operator_denied")
    live_check(barrier["execute_effective"].get("v29_loader_admin") is False, "barrier_loader_denied")
    live_check(barrier["execute_effective"].get("v29_readonly") is False, "barrier_readonly_denied")
    live_check(barrier["prosecdef"] is True, "barrier_security_definer")
    live_check("search_path=v29_cordis, pg_catalog" in ",".join(barrier["proconfig"] or ()),
               "barrier_search_path")
    writer = rows["g4_report_execution_debt"]
    live_check(int(writer["non_owner_grants"]) == 1, "writer_single_execute_grantee")
    live_check(writer["execute_effective"].get("v29_operator") is True, "writer_operator_execute")
    live_check(writer["execute_effective"].get("v29_runtime") is False, "writer_runtime_denied")
    live_check(writer["execute_effective"].get("v29_loader_admin") is False, "writer_loader_denied")
    live_check(writer["execute_effective"].get("v29_readonly") is False, "writer_readonly_denied")
    live_check(writer["prosecdef"] is True, "writer_security_definer")
    config = ",".join(writer["proconfig"] or ())
    live_check("v29_operator" not in config and "v29_runtime" not in config, "writer_no_role_in_config")
    live_check(writer["identity_args"] == "p_run uuid, p_effect uuid, p_outcome_digest text, p_evidence_ref text",
               "writer_signature")
    live_check(writer["signature"] == "v29_cordis.g4_report_execution_debt(uuid,uuid,text,text)",
               "writer_signature")
    live_check(barrier["identity_args"] == "p_run uuid, p_stage text", "barrier_signature")
    live_check(barrier["signature"] == "v29_cordis.barrier_stage(uuid,text)", "barrier_signature")


def _assert_no_table_dml(data: Mapping[str, Any], role: str) -> None:
    for row in data["table_privileges"]:
        privileges = row["effective_privileges"].get(role, {})
        live_check(privileges.get("insert") is False and privileges.get("update") is False
                   and privileges.get("delete") is False, "table_dml_denied")


# ---------------------------------------------------------------------------
# Cluster A: g4v2 -> g4r upgrade, guard negatives, pre-marker rollback
# ---------------------------------------------------------------------------

def _ledger_rows(bootstrap: Any) -> list[tuple[int, str, str]]:
    rows = bootstrap_rows(
        bootstrap,
        "SELECT version, name, digest FROM v29_migrations.schema_migrations ORDER BY version",
    )
    return [(int(row["version"]), str(row["name"]), str(row["digest"])) for row in rows]


def _expected_ledger(registry: Any, versions: tuple[int, ...]) -> list[tuple[int, str, str]]:
    return [(version, registry.steps[version].name, registry.steps[version].digest)
            for version in versions]


def _g4r_function_catalog(bootstrap: Any) -> dict[str, Any]:
    rows = bootstrap_rows(
        bootstrap,
        "SELECT p.proname, pg_get_function_identity_arguments(p.oid) AS args, p.prosrc, "
        "       p.prosecdef, p.provolatile, p.proconfig, owner.rolname AS owner "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "JOIN pg_roles owner ON owner.oid = p.proowner "
        "WHERE n.nspname='v29_cordis' AND p.proname IN "
        "('g4_barrier_blocking_debts','barrier_stage','g4_report_execution_debt') "
        "ORDER BY p.proname",
    )
    return {row["proname"]: row for row in rows}


def _step9_function_bodies() -> dict[str, str]:
    return migrations._g4r_step9_functions()


def _catalog_sqlstate(bootstrap: Any, sql: str, params: tuple[Any, ...] = ()) -> str | None:
    bootstrap.rollback()
    try:
        with bootstrap.cursor() as cursor:
            cursor.execute(sql, params)
        bootstrap.rollback()
        return None
    except Exception as exc:
        bootstrap.rollback()
        return sqlstate(exc)


def _insert_bad_ready(bootstrap: Any) -> str:
    """Insert one old bad ready witness (ready row + open delivery debt).

    Used only before applying step 13 so the upgrade validation must reject it;
    the caller clears it in a disposable transaction afterwards.
    """
    run_id = str(uuid.uuid4())
    debt_id = str(uuid.uuid4())
    effect_id = str(uuid.uuid4())
    fiber_id = str(uuid.uuid4())
    episode_id = str(uuid.uuid4())
    scope_id = str(uuid.uuid4())
    install_id = str(uuid.uuid4())
    bootstrap.rollback()
    with bootstrap.cursor() as cursor:
        cursor.execute("SET LOCAL ROLE v29_cordis_executor")
        cursor.execute(
            "INSERT INTO v29_cordis.scopes(scope_id, realm_overrides, intercept) "
            "VALUES (%s::uuid, '{}'::jsonb, '{}'::jsonb)", (scope_id,),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.installs(install_id, scope_id, identity, version, manifest, "
            " manifest_digest, contracts, contracts_digest, logical_artifact_id, artifact_kind, "
            " artifact_bytes_digest, state) VALUES (%s::uuid, %s::uuid, %s, '1', '{}'::jsonb, "
            " %s, '{}'::jsonb, %s, %s, 'process_invoke', %s, 'installed')",
            (install_id, scope_id, "bad-ready-" + uuid.uuid4().hex[:8],
             "0" * 64, "0" * 64, "0" * 64, "0" * 64),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.fibers(fiber_id, install_id, scope_id, want_on) "
            "VALUES (%s::uuid, %s::uuid, %s::uuid, true)", (fiber_id, install_id, scope_id),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.episodes(episode_id, fiber_id, epoch, state) "
            "VALUES (%s::uuid, %s::uuid, 1, 'active')", (episode_id, fiber_id),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.runs(run_id, owner_fiber_id, owner_episode_id, scope_id, "
            " status, state, remaining_steps, terminal_digest, result, ended_at) "
            "VALUES (%s::uuid, %s::uuid, %s::uuid, %s::uuid, 'terminal_success', '{}'::jsonb, 1, "
            " %s, 'null'::jsonb, clock_timestamp())",
            (run_id, fiber_id, episode_id, scope_id, "a" * 64),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.effects(effect_id, run_id, fiber_id, episode_id, kind, "
            " status, input, input_digest, request_actor, outcome, outcome_digest, settled_at) "
            "VALUES (%s::uuid, %s::uuid, %s::uuid, %s::uuid, 'barrier', 'succeeded', "
            " '{}'::jsonb, %s, 'bad-ready', '{}'::jsonb, %s, clock_timestamp())",
            (effect_id, run_id, fiber_id, episode_id, "b" * 64, "c" * 64),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.successor_readiness(run_id, stage, stage_seq, "
            " stage_input_digest, effect_id, stage_receipt_digest, ready, barrier_digest, "
            " terminal_digest, ordered_stage_receipts, debt_ids) VALUES (%s::uuid, "
            " 'ready_for_successor', 6, %s, %s::uuid, %s, true, %s, %s, '[]'::jsonb, '[]'::jsonb)",
            (run_id, "d" * 64, effect_id, "e" * 64, "f" * 64, "a" * 64),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.debts(debt_id, kind, state, principal, run_id, reason_code) "
            "VALUES (%s::uuid, 'delivery', 'open', 'bad-ready', %s::uuid, 'bad_ready_fixture')",
            (debt_id, run_id),
        )
        cursor.execute("RESET ROLE")
    bootstrap.commit()
    return run_id


def _clear_bad_ready(bootstrap: Any, run_id: str) -> None:
    """Remove the disposable bad-ready fixture rows (events are append-only)."""
    bootstrap.rollback()
    with bootstrap.cursor() as cursor:
        cursor.execute("SET LOCAL ROLE v29_cordis_executor")
        cursor.execute("DELETE FROM v29_cordis.successor_readiness WHERE run_id=%s::uuid", (run_id,))
        cursor.execute("DELETE FROM v29_cordis.debts WHERE run_id=%s::uuid", (run_id,))
        cursor.execute("DELETE FROM v29_cordis.effects WHERE run_id=%s::uuid", (run_id,))
        cursor.execute("DELETE FROM v29_cordis.pins WHERE consumer_run_id=%s::uuid", (run_id,))
        cursor.execute(
            "SELECT owner_fiber_id::text, scope_id::text FROM v29_cordis.runs "
            "WHERE run_id=%s::uuid", (run_id,),
        )
        row = cursor.fetchone()
        cursor.execute("DELETE FROM v29_cordis.runs WHERE run_id=%s::uuid", (run_id,))
        if row is not None:
            cursor.execute("DELETE FROM v29_cordis.episodes WHERE fiber_id=%s::uuid", (row[0],))
            cursor.execute("DELETE FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (row[0],))
            cursor.execute("DELETE FROM v29_cordis.installs WHERE scope_id=%s::uuid", (row[1],))
            cursor.execute("DELETE FROM v29_cordis.scopes WHERE scope_id=%s::uuid", (row[1],))
        cursor.execute("RESET ROLE")
    bootstrap.commit()


def run_cluster_a(registry: ScratchRegistry) -> dict[str, Any]:
    """Cluster A: g4v2 baseline, g4r upgrade, guard/rollback/bad-witness negatives."""
    global CURRENT_PHASE
    CURRENT_PHASE = "cluster_a"
    cluster = registry.create("g4r-upgrade")
    bag = ConnectionBag()
    try:
        bootstrap = connect_bootstrap(cluster, bag)
        g4v2 = migrations._load_step_registry(profile="g4v2")
        applied = migrations._apply_registered_steps(bootstrap, g4v2)
        live_check(tuple(applied) == migrations.G4V2_REQUIRED_VERSIONS, "a_g4v2_applied")
        live_check(tuple(row[0] for row in _ledger_rows(bootstrap)) == migrations.G4V2_REQUIRED_VERSIONS,
                   "a_g4v2_ledger")
        before_upgrade = _g4r_function_catalog(bootstrap)
        live_check(set(before_upgrade) == {"g4_barrier_blocking_debts", "barrier_stage"},
                   "a_step9_functions_present")
        step9_bodies = {name: row["prosrc"] for name, row in before_upgrade.items()}
        live_check("delivery" not in step9_bodies["g4_barrier_blocking_debts"],
                   "a_step9_helper_lacks_delivery")
        live_check("g4_report_execution_debt" not in before_upgrade, "a_writer_absent_before_13")

        g4r = migrations._load_step_registry(profile="g4r")

        # 1) old bad ready witness: upgrade validation must reject and roll back
        bad_run = _insert_bad_ready(bootstrap)
        rejected = False
        try:
            migrations._apply_registered_steps(bootstrap, g4r)
        except migrations.MigrationApplyError as exc:
            rejected = True
        except Exception as exc:
            state = sqlstate(exc)
            live_check(state == "23514" or "g4r_upgrade_invalid" in str(exc),
                       "a_bad_ready_rejected_by_upgrade_validation")
            rejected = True
        live_check(rejected, "a_bad_ready_not_rejected")
        live_check(_ledger_rows(bootstrap) == _expected_ledger(g4v2, migrations.G4V2_REQUIRED_VERSIONS),
                   "a_bad_ready_ledger_unchanged")
        live_check(_g4r_function_catalog(bootstrap) == before_upgrade,
                   "a_bad_ready_functions_unchanged")
        _clear_bad_ready(bootstrap, bad_run)
        live_check(bootstrap_one(bootstrap,
                                 "SELECT count(*) AS n FROM v29_cordis.runs WHERE run_id=%s::uuid",
                                 (bad_run,))["n"] == 0, "a_bad_ready_cleaned")

        # 2) pre-marker failure rolls back the whole step-13 transaction
        def fail_before_marker(_cursor: Any, _step: Any) -> None:
            raise migrations.MigrationApplyError("injected_failure", "marker-before fault")

        try:
            migrations._apply_registered_steps(bootstrap, g4r, requested_version=13,
                                               before_marker_insert=fail_before_marker)
        except migrations.MigrationApplyError as exc:
            live_check(exc.reason == "injected_failure", "a_pre_marker_reason")
        else:
            raise GateReject("a_pre_marker_not_rejected")
        live_check(_ledger_rows(bootstrap) == _expected_ledger(g4v2, migrations.G4V2_REQUIRED_VERSIONS),
                   "a_pre_marker_ledger_rolled_back")
        live_check(_g4r_function_catalog(bootstrap) == before_upgrade,
                   "a_pre_marker_functions_restored")

        # 3) clean upgrade from g4v2 applies only [13]
        applied_upgrade = migrations._apply_registered_steps(bootstrap, g4r)
        live_check(applied_upgrade == [13], "a_upgrade_only_13")
        live_check(_ledger_rows(bootstrap) == _expected_ledger(g4r, migrations.G4R_REQUIRED_VERSIONS),
                   "a_upgrade_ledger_exact")
        after_upgrade = _g4r_function_catalog(bootstrap)
        live_check(set(after_upgrade) == {"g4_barrier_blocking_debts", "barrier_stage",
                                          "g4_report_execution_debt"}, "a_upgrade_function_set")
        live_check("delivery" in after_upgrade["g4_barrier_blocking_debts"]["prosrc"],
                   "a_upgrade_helper_has_delivery")
        live_check(after_upgrade["barrier_stage"]["prosrc"] != step9_bodies["barrier_stage"],
                   "a_upgrade_barrier_changed")
        live_check(after_upgrade["barrier_stage"]["prosecdef"] is True, "a_upgrade_barrier_definer")
        live_check(after_upgrade["g4_report_execution_debt"]["prosecdef"] is True,
                   "a_upgrade_writer_definer")
        live_check(all(row["owner"] == "v29_cordis_executor" for row in after_upgrade.values()),
                   "a_upgrade_owner")

        # 4) re-apply is a no-op and the marked catalog still validates
        live_check(migrations._apply_registered_steps(bootstrap, g4r) == [], "a_reapply_noop")
        live_check(_ledger_rows(bootstrap) == _expected_ledger(g4r, migrations.G4R_REQUIRED_VERSIONS),
                   "a_reapply_ledger_unchanged")
        live_check(_g4r_function_catalog(bootstrap) == after_upgrade, "a_reapply_catalog_unchanged")
        migrations._validate_ledger_readonly(bootstrap, g4r)
        live_check(True, "a_noop_ledger_valid")
        return {
            "profile": "g4r",
            "upgrade_applied": applied_upgrade,
            "ledger_versions": [row[0] for row in _ledger_rows(bootstrap)],
        }
    finally:
        bag.close_all()
        registry.destroy_label("g4r-upgrade")


def expect_sqlstate(connection: Any, sql: str, params: tuple[Any, ...], state: str,
                    label: str) -> None:
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
    except Exception as exc:
        actual = sqlstate(exc)
        connection.rollback()
        live_check(actual == state, label)
        return
    connection.rollback()
    raise GateReject(label + "_not_raised")


# ---------------------------------------------------------------------------
# Minimal execution-dispute authority contract (operator-only, real SQL)
# ---------------------------------------------------------------------------

def run_row_for(observer: Any, run_id: str) -> dict[str, Any]:
    return bootstrap_one(
        observer,
        "SELECT run_id::text, owner_fiber_id::text, owner_episode_id::text, scope_id::text, "
        "       status, driving_generation, interaction, result, terminal_digest, "
        "       ended_at IS NOT NULL AS ended, revision "
        "FROM v29_cordis.runs WHERE run_id=%s::uuid", (run_id,),
    )


def tool_effects_for(world: Any, run_id: str) -> list[dict[str, Any]]:
    rows = bootstrap_rows(
        world.bootstrap,
        "SELECT effect_id::text, kind, status, outcome, outcome_digest "
        "FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='tool_call' "
        "AND status='succeeded' ORDER BY effect_id", (run_id,),
    )
    out = []
    for row in rows:
        digest = canonical_digest(row["outcome"])
        live_check(digest == row["outcome_digest"], "tool_outcome_digest")
        out.append({"effect_id": row["effect_id"], "outcome": row["outcome"],
                    "outcome_digest": row["outcome_digest"]})
    return out


def model_effects_for(world: Any, run_id: str) -> list[dict[str, Any]]:
    rows = bootstrap_rows(
        world.bootstrap,
        "SELECT effect_id::text, kind, status, outcome, outcome_digest "
        "FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='model_call' "
        "ORDER BY created_at, effect_id", (run_id,),
    )
    out = []
    for row in rows:
        digest = canonical_digest(row["outcome"]) if row["outcome"] is not None else None
        if row["outcome"] is not None:
            live_check(digest == row["outcome_digest"], "model_outcome_digest")
        out.append({"effect_id": row["effect_id"], "status": row["status"],
                    "outcome_digest": digest})
    return out


def call_dispute(connection: Any, run_id: Any, effect_id: Any, digest: Any,
                 evidence_ref: Any, *, commit: bool = True) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT v29_cordis.g4_report_execution_debt(%s::uuid, %s::uuid, %s, %s)",
            (run_id, effect_id, digest, evidence_ref),
        )
        raw = bytes(cursor.fetchone()[0])
    if commit:
        connection.commit()
    response = parse_canonical_json(raw)
    live_check(raw == canonical_json_bytes(response), "dispute_response_canonical")
    return response


def assert_dispute_success(response: Mapping[str, Any], *, disposition: str, run_id: str,
                           effect_id: str, debt_id: str) -> None:
    live_check(set(response) == {"v", "ok", "disposition", "run_id", "effect_id", "debt_id"},
               "dispute_success_keys")
    live_check(response == {
        "v": 1, "ok": True, "disposition": disposition,
        "run_id": run_id, "effect_id": effect_id, "debt_id": debt_id,
    }, "dispute_success_exact")


def assert_dispute_error(response: Mapping[str, Any], *, disposition: str, code: str,
                         retryable: bool, detail: Mapping[str, Any] | None = None) -> None:
    live_check(set(response) == {"v", "ok", "disposition", "error"}, "dispute_error_keys")
    live_check(response["v"] == 1 and response["ok"] is False
               and response["disposition"] == disposition, "dispute_error_header")
    error = response["error"]
    expected_keys = {"code", "retryable"} | ({"detail"} if detail is not None else set())
    live_check(isinstance(error, Mapping) and set(error) == expected_keys, "dispute_error_shape")
    live_check(error["code"] == code and error["retryable"] is retryable, "dispute_error_code")
    if detail is not None:
        live_check(error["detail"] == dict(detail), "dispute_error_detail")


def expected_dispute_debt_id(effect_id: str) -> str:
    return str(uuid.UUID(hashlib.md5(
        f"{EXECUTION_DISPUTE_PREFIX}{effect_id}".encode("utf-8")
    ).hexdigest()))


def assert_dispute_insert_delta(before: Mapping[str, Any], after: Mapping[str, Any], *,
                                world: Any, run_row: Mapping[str, Any], effect_id: str,
                                debt_id: str, evidence_ref: str,
                                operator_login: str | None = None) -> None:
    diff = snapshot_diff(before, after)
    live_check(set(diff) == {"debts"}, "dispute_delta_tables")
    live_check(not diff["debts"]["deleted"] and not diff["debts"]["updated"],
               "dispute_delta_no_update")
    inserted = diff["debts"]["inserted"]
    live_check(len(inserted) == 1, "dispute_one_debt_insert")
    row = next(iter(inserted.values()))
    principal = str(fx.principal_id(operator_login if operator_login is not None
                                    else world.operator_login))
    live_check(row["debt_id"] == debt_id, "dispute_debt_id")
    live_check(row["kind"] == "execution", "dispute_debt_kind")
    live_check(row["state"] == "open", "dispute_debt_state")
    live_check(row["principal"] == principal, "dispute_debt_principal")
    live_check(row["fiber_id"] == run_row["owner_fiber_id"], "dispute_debt_fiber")
    live_check(row["episode_id"] == run_row["owner_episode_id"], "dispute_debt_episode")
    live_check(row["run_id"] == run_row["run_id"], "dispute_debt_run")
    live_check(row["effect_id"] == effect_id, "dispute_debt_effect")
    live_check(row["external_obligation_id"] is None, "dispute_debt_no_obligation")
    live_check(row["evidence_ref"] == evidence_ref, "dispute_debt_evidence")
    live_check(row["reason_code"] == "execution_dispute_v1", "dispute_debt_reason")
    live_check(row["resolved_at"] is None and row["resolution_ref"] is None,
               "dispute_debt_unresolved")
    live_check(isinstance(row["created_at"], str) and row["created_at"],
               "dispute_debt_created_at")
    live_check(row["updated_at"] == row["created_at"], "dispute_debt_updated_at")


def _dispute_contract(world: Any, api: SessionAPI, driver: SqlDriver) -> None:
    """Cluster B: execution-dispute authority contract over a real tool path."""
    tool_started = drive_tool_path(world, api, driver)
    run_id = tool_started["run_id"]
    run_row = run_row_for(world.bootstrap, run_id)
    live_check(run_row["status"] == "terminal_success" and run_row["ended"] is True,
               "dispute_run_terminal")
    live_check(run_row["terminal_digest"] is None, "dispute_run_publishes_later")
    tools = tool_effects_for(world, run_id)
    live_check(len(tools) == 2, "dispute_two_tool_effects")
    effect = tools[0]
    effect_id = effect["effect_id"]
    digest = effect["outcome_digest"]
    debt_id = expected_dispute_debt_id(effect_id)
    evidence_ref = "g2sr-execution-dispute-" + uuid.uuid4().hex[:8]

    # 1) terminal digest missing until the publish stage commits
    before = checked_snapshot(world.bootstrap)
    missing = call_dispute(world.operator, run_id, effect_id, digest, evidence_ref)
    assert_dispute_error(missing, disposition="stale", code="invalid_state", retryable=True,
                         detail={"reason": "terminal_digest_missing"})
    expect_no_change(before, checked_snapshot(world.bootstrap), "dispute_terminal_digest_missing_zero")

    # 2) commit the five prefix stages; publish first-fills run.terminal_digest
    first = run_prefix_stages(world, run_id)
    run_after_prefix = run_row_for(world.bootstrap, run_id)
    live_check(run_after_prefix["terminal_digest"] is not None, "publish_sets_terminal_digest")
    assert_stage_witness(world.bootstrap, run_id=run_id, run_row=run_after_prefix, published=5,
                         blocking_ids=[], run_debt_ids=[], first_responses=first)

    # 3) rollback retry: an uncommitted dispute insert leaves no debt
    before = checked_snapshot(world.bootstrap)
    with world.operator.cursor() as cursor:
        cursor.execute(
            "SELECT v29_cordis.g4_report_execution_debt(%s::uuid, %s::uuid, %s, %s)",
            (run_id, effect_id, digest, evidence_ref),
        )
        raw = bytes(cursor.fetchone()[0])
    live_check(parse_canonical_json(raw)["disposition"] == "committed", "dispute_rollback_setup")
    world.operator.rollback()
    expect_no_change(before, checked_snapshot(world.bootstrap), "dispute_rollback_zero_write")

    # 4) committed insert with the exact expected delta
    before = checked_snapshot(world.bootstrap)
    committed = call_dispute(world.operator, run_id, effect_id, digest, evidence_ref)
    assert_dispute_success(committed, disposition="committed", run_id=run_id,
                           effect_id=effect_id, debt_id=debt_id)
    after = checked_snapshot(world.bootstrap)
    assert_dispute_insert_delta(before, after, world=world, run_row=run_row,
                                effect_id=effect_id, debt_id=debt_id,
                                evidence_ref=evidence_ref)

    # 5) exact replay zero write, even with different request context
    replay_before = checked_snapshot(world.bootstrap)
    replayed = call_dispute(world.operator, run_id, effect_id, digest, evidence_ref)
    assert_dispute_success(replayed, disposition="replay", run_id=run_id,
                           effect_id=effect_id, debt_id=debt_id)
    expect_no_change(replay_before, checked_snapshot(world.bootstrap), "dispute_replay_zero_write")

    # 6) changed evidence_ref conflicts and writes nothing
    conflict_before = checked_snapshot(world.bootstrap)
    changed = call_dispute(world.operator, run_id, effect_id, digest, evidence_ref + "-x")
    assert_dispute_error(changed, disposition="conflict", code="request_conflict", retryable=False)
    expect_no_change(conflict_before, checked_snapshot(world.bootstrap), "dispute_conflict_zero_write")

    # 7) wrong shape / NULL / wrong digest / wrong kind / wrong run
    for label, args in (
        ("null_run", (None, effect_id, digest, evidence_ref)),
        ("null_effect", (run_id, None, digest, evidence_ref)),
        ("null_digest", (run_id, effect_id, None, evidence_ref)),
        ("null_evidence", (run_id, effect_id, digest, None)),
        ("short_digest", (run_id, effect_id, "abc", evidence_ref)),
        ("upper_digest", (run_id, effect_id, digest.upper(), evidence_ref)),
        ("long_evidence", (run_id, effect_id, digest, "x" * 129)),
        ("empty_evidence", (run_id, effect_id, digest, "")),
        ("blank_evidence", (run_id, effect_id, digest, "   ")),
    ):
        bad_before = checked_snapshot(world.bootstrap)
        response = call_dispute(world.operator, *args)
        assert_dispute_error(response, disposition="invalid", code="invalid_args", retryable=False)
        expect_no_change(bad_before, checked_snapshot(world.bootstrap), "dispute_bad_args_" + label)
    wrong_digest_before = checked_snapshot(world.bootstrap)
    response = call_dispute(world.operator, run_id, effect_id, "0" * 64, evidence_ref)
    assert_dispute_error(response, disposition="conflict", code="request_conflict", retryable=False)
    expect_no_change(wrong_digest_before, checked_snapshot(world.bootstrap),
                     "dispute_wrong_digest_zero_write")
    models = model_effects_for(world, run_id)
    live_check(len(models) >= 1 and models[0]["outcome_digest"] is not None, "dispute_model_effect")
    model_before = checked_snapshot(world.bootstrap)
    response = call_dispute(world.operator, run_id, models[0]["effect_id"],
                            models[0]["outcome_digest"], evidence_ref)
    assert_dispute_error(response, disposition="stale", code="invalid_state", retryable=True,
                         detail={"reason": "effect_not_succeeded_tool_call"})
    expect_no_change(model_before, checked_snapshot(world.bootstrap), "dispute_model_effect_zero_write")
    missing_before = checked_snapshot(world.bootstrap)
    response = call_dispute(world.operator, run_id, str(uuid.uuid4()), digest, evidence_ref)
    assert_dispute_error(response, disposition="invalid", code="not_found_or_denied", retryable=False)
    response = call_dispute(world.operator, str(uuid.uuid4()), effect_id, digest, evidence_ref)
    assert_dispute_error(response, disposition="invalid", code="not_found_or_denied", retryable=False)
    expect_no_change(missing_before, checked_snapshot(world.bootstrap), "dispute_missing_zero_write")

    # 8) cross-run effect delegation is refused (other run publishes its digest first)
    other = drive_run_terminal(world, api, driver, label="dispute-other-run")
    other_run_id = other["run_id"]
    run_prefix_stages(world, other_run_id)
    other_run_row = run_row_for(world.bootstrap, other_run_id)
    live_check(other_run_row["terminal_digest"] is not None, "cross_run_other_digest_published")
    other_before = checked_snapshot(world.bootstrap)
    response = call_dispute(world.operator, other_run_id, effect_id, digest, evidence_ref)
    assert_dispute_error(response, disposition="invalid", code="not_found_or_denied", retryable=False)
    expect_no_change(other_before, checked_snapshot(world.bootstrap), "dispute_cross_run_zero_write")

    # 9) non-terminal run is stale
    pending = session_start(world, api, steps=2)
    pending_before = checked_snapshot(world.bootstrap)
    response = call_dispute(world.operator, pending["run_id"], effect_id, digest, evidence_ref)
    assert_dispute_error(response, disposition="stale", code="invalid_state", retryable=True,
                         detail={"reason": "run_not_terminal_success"})
    expect_no_change(pending_before, checked_snapshot(world.bootstrap), "dispute_pending_run_zero")

    # 10) strong isolation is rejected with SQLSTATE 25000 and zero write
    for level in ("REPEATABLE READ", "SERIALIZABLE"):
        world.operator.rollback()
        iso_before = checked_snapshot(world.bootstrap)
        try:
            with world.operator.cursor() as cursor:
                cursor.execute(f"SET TRANSACTION ISOLATION LEVEL {level}")
                cursor.execute(
                    "SELECT v29_cordis.g4_report_execution_debt(%s::uuid, %s::uuid, %s, %s)",
                    (run_id, effect_id, digest, evidence_ref),
                )
        except Exception as exc:
            live_check(sqlstate(exc) == "25000", "dispute_isolation_sqlstate")
        else:
            raise GateReject("dispute_isolation_not_rejected")
        world.operator.rollback()
        expect_no_change(iso_before, checked_snapshot(world.bootstrap), "dispute_isolation_zero_write")

    # 11) ACL: runtime, loader, readonly lack EXECUTE => SQLSTATE 42501
    for connection, label in ((world.runtime, "runtime"), (world.loader, "loader"),
                              (world.readonly, "readonly")):
        acl_before = checked_snapshot(world.bootstrap)
        expect_sqlstate(connection, "SELECT v29_cordis.g4_report_execution_debt(%s::uuid, %s::uuid, %s, %s)",
                        (run_id, effect_id, digest, evidence_ref), "42501",
                        f"dispute_acl_{label}")
        expect_no_change(acl_before, checked_snapshot(world.bootstrap), "dispute_acl_zero_write")

    # 12) resolve, then the same dispute still replays without reopening
    _response, _ref = resolve_debt_contract(world, debt_id, "resolved", "dispute-resolved")
    resolved_before = checked_snapshot(world.bootstrap)
    resolved_replay = call_dispute(world.operator, run_id, effect_id, digest, evidence_ref)
    assert_dispute_success(resolved_replay, disposition="replay", run_id=run_id,
                           effect_id=effect_id, debt_id=debt_id)
    expect_no_change(resolved_before, checked_snapshot(world.bootstrap),
                     "dispute_replay_after_resolve_zero_write")

    # 13) ready publication: the second tool effect late dispute is refused stale
    run_for_ready = run_row_for(world.bootstrap, run_id)
    live_check(run_for_ready["terminal_digest"] is not None, "ready_prefix_published")
    receipts = [dict(item) for item in first["teardown"]["ordered_stage_receipts"]]
    ready_response = call_barrier_stage(world.runtime, run_id, "ready_for_successor")
    ready_receipt = assert_committed_stage(
        ready_response, run_row=run_for_ready, stage="ready_for_successor", seq=6,
        blocking_ids=[], run_debt_ids=[debt_id], earlier_receipts=receipts,
    )
    receipts.append(ready_receipt)
    first["ready_for_successor"] = ready_response
    assert_stage_witness(world.bootstrap, run_id=run_id, run_row=run_for_ready, published=6,
                         blocking_ids=[], run_debt_ids=[debt_id], first_responses=first)

    second_effect = tools[1]
    late_before = checked_snapshot(world.bootstrap)
    late = call_dispute(world.operator, run_id, second_effect["effect_id"],
                        second_effect["outcome_digest"], "late-" + evidence_ref)
    assert_dispute_error(late, disposition="stale", code="invalid_state", retryable=False,
                         detail={"reason": "ready_published"})
    expect_no_change(late_before, checked_snapshot(world.bootstrap), "dispute_late_ready_zero_write")
    # even in strong isolation the writer still fails on isolation before any lock
    world.operator.rollback()
    try:
        with world.operator.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            cursor.execute(
                "SELECT v29_cordis.g4_report_execution_debt(%s::uuid, %s::uuid, %s, %s)",
                (run_id, second_effect["effect_id"], second_effect["outcome_digest"], "late-x"),
            )
    except Exception as exc:
        live_check(sqlstate(exc) == "25000", "dispute_late_isolation_sqlstate")
    else:
        raise GateReject("dispute_late_isolation_not_rejected")
    world.operator.rollback()


# ---------------------------------------------------------------------------
# R01-R28: successor readiness consumption matrix
# ---------------------------------------------------------------------------

PASSED_LANES: list[str] = []


def lane_marker(lane_id: str) -> None:
    live_check(lane_id in LANE_IDS, "lane_marker_known")
    live_check(lane_id not in PASSED_LANES, "lane_marker_duplicate")
    live_check(lane_id == LANE_IDS[len(PASSED_LANES)], "lane_marker_order")
    print(f"[lane] {lane_id} pass", flush=True)
    PASSED_LANES.append(lane_id)


def _assert_replay_pass(world: Any, run_id: str, first: Mapping[str, Mapping[str, Any]],
                        published: int, run_row: Mapping[str, Any],
                        run_debt_ids: list[str], blocking_ids: list[str], label: str) -> None:
    replay_before = checked_snapshot(world.bootstrap)
    for stage in BARRIER_STAGES[:published]:
        assert_exact_replay(world.runtime, run_id, stage, first[stage])
    if published == 5:
        blocked = call_barrier_stage(world.runtime, run_id, "ready_for_successor")
        assert_blocked_response(blocked, blocking_ids)
    expect_no_change(replay_before, checked_snapshot(world.bootstrap), label + "_replay_zero_write")
    assert_stage_witness(world.bootstrap, run_id=run_id, run_row=run_row, published=published,
                         blocking_ids=blocking_ids, run_debt_ids=run_debt_ids,
                         first_responses=first)


def consumption_lane(world: Any, api: SessionAPI, driver: SqlDriver, lane_id: str) -> None:
    """One R01-R28 lane: new session/run, seeded debt, five-prefix + ready verdict."""
    global CURRENT_LANE
    CURRENT_LANE = lane_id
    outcome = READINESS_OUTCOMES[lane_id]
    kind, state = lane_id.split(".")[1], lane_id.split(".")[2]
    live_check(lane_id in READINESS_OUTCOMES, "lane_known")

    started = drive_run_terminal(world, api, driver, label=lane_id)
    run_id = started["run_id"]
    run_row = run_row_for(world.bootstrap, run_id)
    live_check(run_row["status"] == "terminal_success" and run_row["ended"] is True,
               "lane_run_terminal")
    live_check(run_row["terminal_digest"] is None, "lane_no_barrier_yet")
    for table in ("successor_readiness",):
        rows = bootstrap_rows(
            world.bootstrap,
            f"SELECT count(*) AS n FROM v29_cordis.{table} WHERE run_id=%s::uuid", (run_id,),
        )
        live_check(rows[0]["n"] == 0, "lane_no_readiness_yet")
    barrier_before = bootstrap_rows(
        world.bootstrap,
        "SELECT count(*) AS n FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='barrier'",
        (run_id,),
    )
    live_check(barrier_before[0]["n"] == 0, "lane_no_barrier_effect_yet")

    # seed the consumption-only fixture: open/reconciling direct; resolved/accepted
    # reach terminal state only through the real operator debt_resolve path.
    seed_state = "open" if state in {"resolved", "accepted_unknown"} else state
    debt_id = seed_consumption_debt(world, run_id, kind, seed_state)
    if state in {"resolved", "accepted_unknown"}:
        response, _ref = resolve_debt_contract(world, debt_id, state, lane_id)
        live_check(response["result"]["state"] == state, "lane_resolve_state")

    # five committed prefix stages
    first = run_prefix_stages(world, run_id)
    run_after_prefix = run_row_for(world.bootstrap, run_id)
    live_check(run_after_prefix["terminal_digest"] is not None, "lane_publish_digest")
    run_debts = sorted(row["debt_id"] for row in bootstrap_rows(
        world.bootstrap,
        "SELECT debt_id::text FROM v29_cordis.debts WHERE run_id=%s::uuid", (run_id,),
    ))
    live_check(run_debts == [debt_id], "lane_single_run_debt")
    blocking = [debt_id] if state in BLOCKING_STATES else []

    if outcome == "B":
        blocked_before = checked_snapshot(world.bootstrap)
        blocked = call_barrier_stage(world.runtime, run_id, "ready_for_successor")
        assert_blocked_response(blocked, blocking)
        expect_no_change(blocked_before, checked_snapshot(world.bootstrap),
                         "lane_blocked_zero_write")
        # repeat refusal with the unchanged blocking set is identical and zero-write
        repeat_before = checked_snapshot(world.bootstrap)
        repeated = call_barrier_stage(world.runtime, run_id, "ready_for_successor")
        assert_blocked_response(repeated, blocking)
        expect_no_change(repeat_before, checked_snapshot(world.bootstrap),
                         "lane_blocked_repeat_zero_write")
        assert_stage_witness(world.bootstrap, run_id=run_id, run_row=run_after_prefix,
                             published=5, blocking_ids=blocking, run_debt_ids=run_debts,
                             first_responses=first)
        if state == "accepted_unknown":
            fresh_before = checked_snapshot(world.bootstrap)
            third = call_barrier_stage(world.runtime, run_id, "ready_for_successor")
            assert_blocked_response(third, blocking)
            expect_no_change(fresh_before, checked_snapshot(world.bootstrap),
                             "lane_accepted_unknown_still_blocks")
        _assert_replay_pass(world, run_id, first, 5, run_after_prefix, run_debts, blocking,
                            lane_id)
    else:
        live_check(state == "resolved", "lane_p_outcome_state")
        ready_before = checked_snapshot(world.bootstrap)
        ready_response = call_barrier_stage(world.runtime, run_id, "ready_for_successor")
        ready_receipt = assert_committed_stage(
            ready_response, run_row=run_after_prefix, stage="ready_for_successor", seq=6,
            blocking_ids=[], run_debt_ids=run_debts,
            earlier_receipts=[dict(item) for item in first["teardown"]["ordered_stage_receipts"]],
        )
        live_check(ready_response["ready"] is True and ready_response["debt_ids"] == run_debts,
                   "lane_ready_snapshot")
        live_check(ready_response["stage_input"]["blocking_debt_ids"] == [],
                   "lane_ready_no_blocking")
        ready_after = checked_snapshot(world.bootstrap)
        diff = snapshot_diff(ready_before, ready_after)
        live_check(set(diff) == {"successor_readiness", "effects"}, "lane_ready_delta_tables")
        live_check(len(diff["effects"]["inserted"]) == 1, "lane_ready_one_barrier_effect")
        live_check(diff["effects"]["updated"] == {} and diff["effects"]["deleted"] == {},
                   "lane_ready_effect_no_update")
        live_check(len(diff["successor_readiness"]["inserted"]) == 1, "lane_ready_one_witness")
        first["ready_for_successor"] = ready_response
        assert_stage_witness(world.bootstrap, run_id=run_id, run_row=run_row_for(world.bootstrap, run_id),
                             published=6, blocking_ids=[], run_debt_ids=run_debts,
                             first_responses=first)
        live_check(ready_receipt["stage"] == "ready_for_successor", "lane_ready_receipt")
        _assert_replay_pass(world, run_id, first, 6, run_row_for(world.bootstrap, run_id),
                            run_debts, [], lane_id)

    lane_marker(lane_id)


def mixed_debt_subtest(world: Any, api: SessionAPI, driver: SqlDriver) -> None:
    """In-lane mixed debts: two blocking + one resolved on the run, one control run.

    Proves the blocking subset, then the full frozen set after a real resolve.
    Does not change the 28-lane denominator.
    """
    global CURRENT_LANE
    CURRENT_LANE = "mixed_debt_subtest"
    started = drive_run_terminal(world, api, driver, label="mixed-debt")
    run_id = started["run_id"]
    control = drive_run_terminal(world, api, driver, label="mixed-control")
    control_run = control["run_id"]
    control_debt = seed_consumption_debt(world, control_run, "delivery", "open")

    blocking_a = seed_consumption_debt(world, run_id, "delivery", "open")
    blocking_b = seed_consumption_debt(world, run_id, "execution", "reconciling")
    resolved_id = seed_consumption_debt(world, run_id, "settlement", "open")
    resolve_debt_contract(world, resolved_id, "resolved", "mixed-resolved")
    run_debts = sorted([blocking_a, blocking_b, resolved_id])

    first = run_prefix_stages(world, run_id)
    run_after_prefix = run_row_for(world.bootstrap, run_id)
    blocked_before = checked_snapshot(world.bootstrap)
    blocked = call_barrier_stage(world.runtime, run_id, "ready_for_successor")
    assert_blocked_response(blocked, sorted([blocking_a, blocking_b]))
    expect_no_change(blocked_before, checked_snapshot(world.bootstrap), "mixed_blocked_zero_write")
    assert_stage_witness(world.bootstrap, run_id=run_id, run_row=run_after_prefix, published=5,
                         blocking_ids=sorted([blocking_a, blocking_b]), run_debt_ids=run_debts,
                         first_responses=first)
    # control run debt stays untouched by this run's refusal
    other_debt = bootstrap_one(
        world.bootstrap, "SELECT state FROM v29_cordis.debts WHERE debt_id=%s::uuid", (control_debt,),
    )
    live_check(other_debt["state"] == "open", "mixed_control_debt_untouched")

    # resolve the two blocking debts for real, then ready freezes all three IDs
    resolve_debt_contract(world, blocking_a, "resolved", "mixed-resolve-a")
    resolve_debt_contract(world, blocking_b, "resolved", "mixed-resolve-b")
    ready_before = checked_snapshot(world.bootstrap)
    ready_response = call_barrier_stage(world.runtime, run_id, "ready_for_successor")
    assert_committed_stage(
        ready_response, run_row=run_after_prefix, stage="ready_for_successor", seq=6,
        blocking_ids=[], run_debt_ids=run_debts,
        earlier_receipts=[dict(item) for item in first["teardown"]["ordered_stage_receipts"]],
    )
    live_check(ready_response["debt_ids"] == run_debts, "mixed_ready_full_snapshot")
    live_check(control_debt not in ready_response["debt_ids"], "mixed_ready_excludes_other_run")
    live_check(ready_response["stage_input"]["blocking_debt_ids"] == [], "mixed_ready_input_empty")
    live_check(set(snapshot_diff(ready_before, checked_snapshot(world.bootstrap)))
               == {"successor_readiness", "effects"}, "mixed_ready_delta")
    first["ready_for_successor"] = ready_response
    final_run_row = run_row_for(world.bootstrap, run_id)
    assert_stage_witness(world.bootstrap, run_id=run_id, run_row=final_run_row, published=6,
                         blocking_ids=[], run_debt_ids=run_debts, first_responses=first)
    # published boundary is stable replay and still zero-write after further resolutions
    replay_before = checked_snapshot(world.bootstrap)
    for stage in BARRIER_STAGES[:6]:
        assert_exact_replay(world.runtime, run_id, stage, first[stage])
    expect_no_change(replay_before, checked_snapshot(world.bootstrap), "mixed_replay_zero_write")


# ---------------------------------------------------------------------------
# Cluster B: fresh g4r and ACL probes
# ---------------------------------------------------------------------------

def run_cluster_b_catalog(registry: ScratchRegistry, bag: ConnectionBag,
                          bootstrap: Any) -> None:
    g4r = migrations._load_step_registry(profile="g4r")
    applied = migrations._apply_registered_steps(bootstrap, g4r)
    live_check(tuple(applied) == migrations.G4R_REQUIRED_VERSIONS, "b_g4r_fresh_applied")
    live_check(_ledger_rows(bootstrap) == _expected_ledger(g4r, migrations.G4R_REQUIRED_VERSIONS),
               "b_g4r_fresh_ledger_exact")
    live_check(migrations._apply_registered_steps(bootstrap, g4r) == [], "b_g4r_reapply_noop")
    live_check(_ledger_rows(bootstrap) == _expected_ledger(g4r, migrations.G4R_REQUIRED_VERSIONS),
               "b_g4r_reapply_ledger")

    before = checked_snapshot(bootstrap)
    data = _catalog_snapshot(bootstrap)
    _assert_step13_acl(data)
    _assert_no_table_dml(data, "v29_runtime")
    _assert_no_table_dml(data, "v29_operator")
    _assert_no_table_dml(data, "v29_readonly")
    live_check(before == checked_snapshot(bootstrap), "b_catalog_probe_zero_write")

    # 18 business tables, unchanged by step 13
    table_count = bootstrap_one(
        bootstrap,
        "SELECT count(*) AS n FROM pg_tables WHERE schemaname='v29_cordis'",
    )["n"]
    live_check(int(table_count) == 18, "b_table_count_18")

    # runtime can execute barrier_stage but not the dispute writer;
    # operator can execute the dispute writer; nobody else holds writer EXECUTE.
    for role, fn, expected in (
        ("v29_runtime", "v29_cordis.barrier_stage(uuid, text)", True),
        ("v29_runtime", "v29_cordis.g4_barrier_blocking_debts(uuid)", False),
        ("v29_runtime", "v29_cordis.g4_report_execution_debt(uuid, uuid, text, text)", False),
        ("v29_operator", "v29_cordis.g4_report_execution_debt(uuid, uuid, text, text)", True),
        ("v29_operator", "v29_cordis.barrier_stage(uuid, text)", False),
        ("v29_operator", "v29_cordis.g4_barrier_blocking_debts(uuid)", False),
        ("v29_loader_admin", "v29_cordis.g4_report_execution_debt(uuid, uuid, text, text)", False),
        ("v29_readonly", "v29_cordis.g4_report_execution_debt(uuid, uuid, text, text)", False),
    ):
        actual = bootstrap_one(
            bootstrap,
            "SELECT has_function_privilege(%s, %s, 'EXECUTE') AS ok", (role, fn),
        )["ok"]
        live_check(actual is expected, "b_effective_execute_acl")


def run_cluster_b(lane_ids: tuple[str, ...]) -> dict[str, Any]:
    """Cluster B: fresh g4r, ACL/dispute contract and all 32 lanes."""
    global CURRENT_PHASE, CURRENT_LANE
    CURRENT_PHASE = "cluster_b"
    registry = _ACTIVE_REGISTRY
    cluster = registry.create("g4r-fresh")
    bag = ConnectionBag()
    try:
        bootstrap = connect_bootstrap(cluster, bag)
        run_cluster_b_catalog(registry, bag, bootstrap)
        world = install_world(cluster, bootstrap, bag, "g2sr-fresh")
        api = SessionAPI(SqlSessionPort(world.runtime), incarnation_id="g2sr-incarnation")
        driver = SqlDriver(world.runtime, world.bootstrap)

        CURRENT_PHASE = "dispute_contract"
        _dispute_contract(world, api, driver)

        INITIAL_STATE = checked_snapshot(world.bootstrap)
        CURRENT_PHASE = "consumption_lanes"
        for lane_id in lane_ids:
            if lane_id not in READINESS_OUTCOMES:
                continue
            consumption_lane(world, api, driver, lane_id)
        evidence: list[dict[str, Any]] = []
        if set(lane_ids) >= set(READINESS_LANE_IDS):
            CURRENT_PHASE = "mixed_debt_subtest"
            mixed_debt_subtest(world, api, driver)

        # R29-R32 competition lanes, fixed order after R28.  The writer and ready
        # rollback sub-tests run once, immediately before the first formal R29/R30
        # competitions; they add no lanes.
        if set(lane_ids) >= set(COMPETITION_LANE_IDS):
            CURRENT_LANE = "competition_subtest_writer_rollback"
            CURRENT_PHASE = "competition_subtest_writer"
            observer = open_readonly_observer(cluster, bag)
            evidence.append(test_writer_rollback_subtest(world, api, driver, observer))
            CURRENT_PHASE = "competition_lane_r29"
            evidence.append(competition_lane(world, api, driver, cluster, bag,
                                             COMPETITION_LANE_IDS[0]))
            CURRENT_LANE = "competition_diagnose_unknown_path"
            CURRENT_PHASE = "competition_diagnose_unknown_path"
            evidence.append(diagnose_unknown_debt_path(world, api, driver, observer))
            CURRENT_LANE = "competition_subtest_ready_rollback"
            CURRENT_PHASE = "competition_subtest_ready"
            evidence.append(test_ready_rollback_subtest(world, api, driver, observer))
            CURRENT_PHASE = "competition_lane_r30"
            evidence.append(competition_lane(world, api, driver, cluster, bag,
                                             COMPETITION_LANE_IDS[1]))
            CURRENT_PHASE = "competition_lane_r31"
            evidence.append(competition_lane(world, api, driver, cluster, bag,
                                             COMPETITION_LANE_IDS[2]))
            CURRENT_PHASE = "competition_lane_r32"
            evidence.append(competition_lane(world, api, driver, cluster, bag,
                                             COMPETITION_LANE_IDS[3]))
        live_check(checked_snapshot(world.bootstrap) != INITIAL_STATE, "b_writes_occurred")
        return {"lanes_passed": list(PASSED_LANES), "competition_evidence": evidence}
    finally:
        bag.close_all()
        registry.destroy_label("g4r-fresh")


# ---------------------------------------------------------------------------
# R29-R32: real two-participant competition with a READ ONLY observer
# ---------------------------------------------------------------------------

LOCK_TIMEOUT_MS = 20000
STATEMENT_TIMEOUT_MS = 30000
OBSERVE_TIMEOUT_S = 10.0
THREAD_JOIN_S = 15.0
POLL_INTERVAL_S = 0.02


def reconnect(connection: Any) -> None:
    """Return a participant connection to a clean idle state."""
    try:
        connection.rollback()
    except BaseException:
        pass


class ObserverReader:
    """Adapter so helpers expecting a world.bootstrap read via the observer."""

    def __init__(self, observer: Any) -> None:
        self.bootstrap = observer


def stage_connection(connection: Any) -> None:
    """Explicit READ COMMITTED transaction with bounded lock/statement timeouts."""
    begin_rc(connection)
    with connection.cursor() as cursor:
        cursor.execute(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT_MS}ms'")
        cursor.execute(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT_MS}ms'")
        cursor.execute(
            "SELECT current_setting('transaction_isolation') AS iso, "
            "current_setting('lock_timeout') AS lock_timeout, "
            "current_setting('statement_timeout') AS statement_timeout",
        )
        row = cursor.fetchone()
    live_check(row[0] == "read committed", "staged_rc_isolation")
    live_check(row[1] in {f"{LOCK_TIMEOUT_MS}ms", f"{LOCK_TIMEOUT_MS // 1000}s"},
               "staged_lock_timeout")
    live_check(row[2] in {f"{STATEMENT_TIMEOUT_MS}ms", f"{STATEMENT_TIMEOUT_MS // 1000}s"},
               "staged_statement_timeout")
    live_check(connection.info.transaction_status == 2, "staged_rc_tx_open")


def connection_lock_facts(observer: Any, pid: int) -> dict[str, Any]:
    """Read pg_locks / pg_stat_activity facts for one backend from the observer."""
    activity = bootstrap_rows(
        observer,
        "SELECT pid, state, wait_event_type, wait_event, backend_xid::text AS xid, query "
        "FROM pg_stat_activity WHERE pid = %s", (pid,),
    )
    locks = bootstrap_rows(
        observer,
        "SELECT locktype, coalesce(relation::regclass::text, '') AS rel, page, tuple, "
        "coalesce(transactionid::text, '') AS xid, mode, granted "
        "FROM pg_locks WHERE pid = %s", (pid,),
    )
    blockers = bootstrap_rows(observer, "SELECT pg_blocking_pids(%s) AS pids", (pid,))
    return {
        "activity": activity[0] if activity else None,
        "locks": locks,
        "blockers": list(blockers[0]["pids"]) if blockers else [],
    }


def observe_wait_edge(observer: Any, waiter_pid: int, holder_pid: int,
                      *, holder_locktype: str, waiter_row_table: str) -> dict[str, Any]:
    """Wait up to 10 s for the real wait edge waiter -> holder; fail if unseen."""
    deadline = time.monotonic() + OBSERVE_TIMEOUT_S
    seen: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        facts = connection_lock_facts(observer, waiter_pid)
        activity = facts["activity"]
        if (activity is not None and activity["state"] == "active"
                and activity["wait_event_type"] == "Lock"):
            seen = facts
            break
        time.sleep(POLL_INTERVAL_S)
    live_check(seen is not None, "wait_edge_observed")
    assert seen is not None
    activity = seen["activity"]
    live_check(activity["state"] == "active", "wait_edge_waiter_active")
    live_check(activity["wait_event_type"] == "Lock", "wait_edge_wait_event_lock")
    blockers = seen["blockers"]
    live_check(blockers == [holder_pid], "wait_edge_blocking_pids_direct_holder")
    live_check(waiter_pid != holder_pid, "wait_edge_distinct_pids")
    ungranted = [lock for lock in seen["locks"] if lock["granted"] is False]
    live_check(len(ungranted) == 1, "wait_edge_single_ungranted_lock")
    lock = ungranted[0]
    live_check(lock["locktype"] == holder_locktype, "wait_edge_ungranted_lock_kind")
    live_check(lock["mode"] == "ShareLock", "wait_edge_ungranted_lock_mode")
    live_check(lock["xid"] != "", "wait_edge_ungranted_xid_present")
    live_check(all(item["locktype"] != "relation" for item in ungranted),
               "wait_edge_not_table_lock")
    holder = connection_lock_facts(observer, holder_pid)
    holder_activity = holder["activity"]
    live_check(holder_activity is not None and holder_activity["xid"] == lock["xid"],
               "wait_edge_holder_txid_matches")
    live_check(holder_activity["state"] in {"active", "idle in transaction"},
               "wait_edge_holder_in_transaction")
    holder_txid = [item for item in holder["locks"]
                   if item["locktype"] == "transactionid" and item["granted"] is True
                   and item["xid"] == lock["xid"] and item["mode"] == "ExclusiveLock"]
    live_check(len(holder_txid) == 1, "wait_edge_holder_owns_txid")
    waiter_tuple = [item for item in seen["locks"]
                    if item["locktype"] == "tuple" and item["granted"] is True
                    and item["mode"] == "AccessExclusiveLock"]
    live_check(len(waiter_tuple) >= 1, "wait_edge_waiter_row_lock_observed")
    live_check(waiter_tuple[0]["rel"] == waiter_row_table, "wait_edge_waiter_row_lock_table")
    live_check(len(seen["locks"]) >= 1, "wait_edge_locks_present")
    return {
        "waiter_pid": waiter_pid, "holder_pid": holder_pid,
        "waiter_activity": {"state": activity["state"],
                            "wait_event_type": activity["wait_event_type"],
                            "wait_event": activity["wait_event"]},
        "blockers": blockers,
        "ungranted": {"locktype": lock["locktype"], "mode": lock["mode"],
                      "xid": lock["xid"]},
        "holder_xid": holder_activity["xid"],
        "waiter_row_lock_table": waiter_tuple[0]["rel"],
        "query_text": activity["query"],
    }


def assert_observer_no_business_locks(observer: Any) -> None:
    locks = bootstrap_rows(
        observer,
        "SELECT locktype, coalesce(relation::regclass::text, '') AS rel "
        "FROM pg_locks WHERE pid = %s", (observer.get_backend_pid(),),
    )
    for lock in locks:
        if lock["locktype"] == "relation":
            live_check(lock["rel"] == "pg_locks", "observer_only_reads_pg_locks")
        else:
            live_check(lock["locktype"] in {"virtualxid", "transactionid"},
                       "observer_no_business_locks")


def assert_observer_read_only_snapshot_locks(observer: Any) -> None:
    """While reading business tables the observer holds only AccessShareLock."""
    observer.rollback()
    try:
        with observer.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.runs")
            cursor.fetchone()
            cursor.execute("SHOW transaction_read_only")
            read_only = cursor.fetchone()[0]
            cursor.execute(
                "SELECT locktype, coalesce(relation::regclass::text, '') AS rel, "
                "mode, granted FROM pg_locks WHERE pid = %s",
                (observer.get_backend_pid(),),
            )
            locks = [dict(zip(("locktype", "rel", "mode", "granted"), row))
                     for row in cursor.fetchall()]
    finally:
        observer.rollback()
    live_check(read_only == "on", "observer_read_only_setting")
    live_check(any(lock["locktype"] == "relation" and lock["rel"] == "v29_cordis.runs"
                   and lock["mode"] == "AccessShareLock" and lock["granted"] is True
                   for lock in locks), "observer_held_access_share_on_read")
    for lock in locks:
        live_check(lock["granted"] is True, "observer_no_ungranted_lock")
        if lock["locktype"] == "relation":
            live_check(lock["mode"] == "AccessShareLock", "observer_read_only_lock_mode")
            live_check(lock["rel"] == "pg_locks" or lock["rel"].startswith("v29_cordis."),
                       "observer_relation_scope")
        else:
            live_check(lock["locktype"] == "virtualxid", "observer_no_row_or_tx_locks")


def assert_visible(observer: Any, *, table: str, key_column: str, key_value: str,
                   expect_visible: bool) -> None:
    rows = bootstrap_rows(
        observer,
        f"SELECT count(*) AS n FROM v29_cordis.{table} WHERE {key_column} = %s",
        (key_value,),
    )
    live_check((rows[0]["n"] > 0) is expect_visible, "ordering_uncommitted_visibility")


class WaiterThread:
    """B's production call on an independent controlled non-daemon thread."""

    def __init__(self, connection: Any, call: Callable[[], Any]) -> None:
        self.connection = connection
        self.box: dict[str, Any] = {}
        self.thread = threading.Thread(target=self._run, daemon=False, name="g2sr-waiter")
        self._call = call
        self.joined = False

    def _run(self) -> None:
        try:
            self.connection.rollback()
            stage_connection(self.connection)
            self.box["result"] = self._call()
        except BaseException as exc:  # thread exception is always a lane failure
            self.box["error"] = type(exc).__name__
            self.box["sqlstate"] = sqlstate(exc)

    def start(self) -> "WaiterThread":
        self.thread.start()
        return self

    def join(self) -> Any:
        self.thread.join(THREAD_JOIN_S)
        self.joined = True
        live_check(not self.thread.is_alive(), "waiter_settled_within_bound")
        live_check("error" not in self.box, "waiter_no_thread_exception")
        live_check(self.box.get("sqlstate") != "40P01", "waiter_no_deadlock_sqlstate")
        live_check("result" in self.box, "waiter_produced_result")
        live_check(self.connection.info.transaction_status == 2, "waiter_open_tx_after_return")
        return self.box["result"]

    def cleanup(self, *, primary: BaseException | None,
                holder: Any = None) -> None:
        """Bounded cleanup: release holder lock, join/cancel waiter, rollback both."""
        cleanup_errors: list[str] = []
        if holder is not None:
            try:
                holder.rollback()
            except BaseException as exc:
                cleanup_errors.append("holder:" + type(exc).__name__)
        self.thread.join(THREAD_JOIN_S)
        if self.thread.is_alive():
            try:
                self.connection.cancel()
            except BaseException as exc:
                cleanup_errors.append("cancel:" + type(exc).__name__)
            self.thread.join(THREAD_JOIN_S)
        if self.thread.is_alive():
            cleanup_errors.append("waiter_still_running")
        try:
            self.connection.rollback()
        except BaseException as exc:
            cleanup_errors.append("waiter:" + type(exc).__name__)
        if cleanup_errors:
            self.box["cleanup_error"] = ",".join(cleanup_errors)
            if primary is None:
                raise LiveFailure("waiter_cleanup_failed")


def assert_five_stage_precondition(observer: Any, *, run_row: Mapping[str, Any],
                                   tool: Mapping[str, Any],
                                   first: Mapping[str, Any]) -> None:
    """Forward precondition shared by all four competition lanes."""
    run_id = run_row["run_id"]
    live_check(run_row["status"] == "terminal_success" and run_row["ended"] is True,
               "pre_run_terminal_success")
    live_check(run_row["terminal_digest"] is not None, "pre_terminal_digest_published")
    tools = tool_effects_for(ObserverReader(observer), run_id)
    live_check(len(tools) == 1, "pre_single_tool_effect")
    live_check(tools[0]["effect_id"] == tool["effect_id"]
               and tools[0]["outcome_digest"] == tool["outcome_digest"],
               "pre_tool_effect_identity")
    live_check(canonical_digest(tool["outcome"]) == tool["outcome_digest"],
               "pre_tool_outcome_recomputed")
    live_check(tool["outcome"]["body"]["kind"] == "tool_call"
               and tool["outcome"]["body"]["result"]["output"] == {"value": 7},
               "pre_tool_effect_applied")
    active = bootstrap_one(
        observer,
        "SELECT count(*) AS n FROM v29_cordis.effects WHERE run_id=%s::uuid "
        "AND kind<>'barrier' AND status IN ('ready','claimed')", (run_id,),
    )["n"]
    live_check(active == 0, "pre_no_active_non_barrier_effect")
    pins = bootstrap_one(
        observer,
        "SELECT count(*) AS n FROM v29_cordis.pins WHERE consumer_run_id=%s::uuid "
        "AND released_at IS NULL", (run_id,),
    )["n"]
    live_check(pins == 0, "pre_no_live_run_pins")
    debts = bootstrap_one(
        observer,
        "SELECT count(*) AS n FROM v29_cordis.debts WHERE run_id=%s::uuid", (run_id,),
    )["n"]
    live_check(debts == 0, "pre_no_debts")
    readiness = bootstrap_rows(
        observer,
        "SELECT stage, stage_seq, xmin::text AS row_xmin FROM v29_cordis.successor_readiness "
        "WHERE run_id=%s::uuid ORDER BY stage_seq", (run_id,),
    )
    live_check([row["stage"] for row in readiness] == list(BARRIER_STAGES[:5]),
               "pre_five_prefix_stages")
    live_check(len({row["row_xmin"] for row in readiness}) == 5,
               "pre_five_stages_distinct_transactions")
    assert_stage_witness(observer, run_id=run_id, run_row=run_row, published=5,
                         blocking_ids=[], run_debt_ids=[], first_responses=first)


def assert_persisted_readback(observer: Any, *, run_id: str, run_row: Mapping[str, Any],
                              published: int, blocking_ids: list[str],
                              run_debt_ids: list[str],
                              first_responses: Mapping[str, Mapping[str, Any]]) -> None:
    """Third-party persisted readback: stages, ready witness and barrier effects."""
    assert_stage_witness(observer, run_id=run_id, run_row=run_row, published=published,
                         blocking_ids=blocking_ids, run_debt_ids=run_debt_ids,
                         first_responses=first_responses)
    ready_rows = bootstrap_rows(
        observer,
        "SELECT stage, ready, debt_ids FROM v29_cordis.successor_readiness "
        "WHERE run_id=%s::uuid AND stage='ready_for_successor'", (run_id,),
    )
    if published == 6:
        live_check(len(ready_rows) == 1 and ready_rows[0]["ready"] is True,
                   "readback_ready_published")
        live_check(ready_rows[0]["debt_ids"] == sorted(run_debt_ids),
                   "readback_ready_debt_ids")
    else:
        live_check(ready_rows == [], "readback_no_ready_witness")


def assert_replay_from_persisted(world: Any, observer: Any, *, run_id: str,
                                 first_responses: Mapping[str, Mapping[str, Any]]) -> None:
    """Exact replay of every published stage with zero writes."""
    stages = [row["stage"] for row in bootstrap_rows(
        observer,
        "SELECT stage FROM v29_cordis.successor_readiness WHERE run_id=%s::uuid "
        "ORDER BY stage_seq", (run_id,),
    )]
    live_check(stages == list(BARRIER_STAGES[:len(stages)]), "replay_prefix_shape")
    replay_before = checked_snapshot(observer)
    for stage in stages:
        response = call_barrier_stage(world.runtime, run_id, stage)
        live_check(response == expected_replay(first_responses[stage]),
                   "replay_exact_fields")
        live_check("stage_input" not in response, "replay_omits_stage_input")
    expect_no_change(replay_before, checked_snapshot(observer), "replay_zero_write")


def competition_setup(world: Any, api: SessionAPI, driver: SqlDriver,
                      observer: Any) -> dict[str, Any]:
    """Real start -> worker (one tool call) -> final; five prefix stages committed."""
    started = session_start(world, api, steps=6)
    run_id = started["run_id"]
    model_calls = {"n": 0}

    def model(dispatch: Any, context: Any) -> dict[str, Any]:
        idle_callback_check(world)
        model_calls["n"] += 1
        if model_calls["n"] == 1:
            return {
                "text": "single tool", "interaction": None, "final": False, "usage": None,
                "tool_calls": [{"call_id": "comp-call-1", "key": "slot:tools:main",
                                "args": {"n": 7}}],
            }
        return {"text": "done", "tool_calls": [], "interaction": None, "final": True,
                "usage": None}

    def tool(dispatch: Any, context: Any) -> dict[str, Any]:
        idle_callback_check(world)
        return {"status": "ok", "output": {"value": dispatch.input["args"]["n"]},
                "usage": None}

    gateway = FakeProviderGateway(
        model_handler=model, tool_handlers={"slot:tools:main": tool},
    )
    result = RuntimeWorker(driver, gateway, max_steps=5).drive(run_id)
    live_check(result["terminal"] is True and result["status"] == "terminal_success",
               "pre_worker_terminal_success")
    live_check(result["blocked_unknown"] is False, "pre_worker_not_blocked")
    live_check(result["steps"] == 3, "pre_worker_three_steps")
    live_check(model_calls["n"] == 2, "pre_worker_two_model_calls")
    live_check(gateway.send_count == 3, "pre_worker_three_dispatches")
    run_row = run_row_for(observer, run_id)
    tools = tool_effects_for(ObserverReader(observer), run_id)
    live_check(len(tools) == 1, "pre_one_succeeded_tool_effect")
    tool_row = tools[0]
    first = run_prefix_stages(world, run_id, observer=observer)
    run_after = run_row_for(observer, run_id)
    assert_five_stage_precondition(observer, run_row=run_after, tool=tool_row, first=first)
    return {"run_id": run_id, "tool": tool_row, "first": first,
            "run_row_after_prefix": run_after}


def test_writer_rollback_subtest(world: Any, api: SessionAPI, driver: SqlDriver,
                                 observer: Any) -> dict[str, Any]:
    """Pre-R29 sub-test: aborted dispute insert restores S0; same call then succeeds."""
    setup = competition_setup(world, api, driver, observer)
    run_id = setup["run_id"]
    tool = setup["tool"]
    evidence_ref = "g2sr-writer-rollback-" + uuid.uuid4().hex[:8]
    s0 = checked_snapshot(observer)
    operator = world.operator
    operator.rollback()
    stage_connection(operator)
    response = call_dispute(operator, run_id, tool["effect_id"], tool["outcome_digest"],
                            evidence_ref, commit=False)
    assert_dispute_success(response, disposition="committed", run_id=run_id,
                           effect_id=tool["effect_id"],
                           debt_id=expected_dispute_debt_id(tool["effect_id"]))
    operator.rollback()
    expect_no_change(s0, checked_snapshot(observer), "subtest_writer_rollback_zero_write")
    assert_persisted_readback(observer, run_id=run_id,
                              run_row=setup["run_row_after_prefix"], published=5,
                              blocking_ids=[], run_debt_ids=[],
                              first_responses=setup["first"])
    operator.rollback()
    stage_connection(operator)
    committed = call_dispute(operator, run_id, tool["effect_id"], tool["outcome_digest"],
                             evidence_ref)
    assert_dispute_success(committed, disposition="committed", run_id=run_id,
                           effect_id=tool["effect_id"],
                           debt_id=expected_dispute_debt_id(tool["effect_id"]))
    after = checked_snapshot(observer)
    assert_dispute_insert_delta(
        s0, after, world=world, run_row=setup["run_row_after_prefix"],
        effect_id=tool["effect_id"], debt_id=committed["debt_id"],
        evidence_ref=evidence_ref,
    )
    assert_persisted_readback(observer, run_id=run_id,
                              run_row=setup["run_row_after_prefix"], published=5,
                              blocking_ids=[committed["debt_id"]],
                              run_debt_ids=[committed["debt_id"]],
                              first_responses=setup["first"])
    return {"subtest": "writer_rollback", "run_id": run_id, "debt_id": committed["debt_id"]}


def test_ready_rollback_subtest(world: Any, api: SessionAPI, driver: SqlDriver,
                                observer: Any) -> dict[str, Any]:
    """Pre-R30 sub-test: rolled-back ready restores S0; same call then succeeds."""
    setup = competition_setup(world, api, driver, observer)
    run_id = setup["run_id"]
    s0 = checked_snapshot(observer)
    runtime = world.runtime
    run_row = setup["run_row_after_prefix"]
    receipts = [dict(item) for item in setup["first"]["teardown"]["ordered_stage_receipts"]]
    runtime.rollback()
    stage_connection(runtime)
    response = call_barrier_stage(runtime, run_id, "ready_for_successor", commit=False)
    assert_committed_stage(
        response, run_row=run_row, stage="ready_for_successor", seq=6,
        blocking_ids=[], run_debt_ids=[], earlier_receipts=receipts,
    )
    runtime.rollback()
    expect_no_change(s0, checked_snapshot(observer), "subtest_ready_rollback_zero_write")
    assert_persisted_readback(observer, run_id=run_id, run_row=run_row, published=5,
                              blocking_ids=[], run_debt_ids=[],
                              first_responses=setup["first"])
    runtime.rollback()
    stage_connection(runtime)
    committed = call_barrier_stage(runtime, run_id, "ready_for_successor")
    assert_committed_stage(
        committed, run_row=run_row, stage="ready_for_successor", seq=6,
        blocking_ids=[], run_debt_ids=[], earlier_receipts=receipts,
    )
    first = dict(setup["first"])
    first["ready_for_successor"] = committed
    assert_persisted_readback(observer, run_id=run_id, run_row=run_row, published=6,
                              blocking_ids=[], run_debt_ids=[], first_responses=first)
    assert_replay_from_persisted(world, observer, run_id=run_id, first_responses=first)
    return {"subtest": "ready_rollback", "run_id": run_id}


def diagnose_unknown_debt_path(world: Any, api: SessionAPI, driver: SqlDriver,
                               observer: Any) -> dict[str, Any]:
    """Diagnose the preferred R31/R32 precondition path once.

    Real fake tool exception -> advance writes the unique open execution debt;
    session_refresh_run then only publishes terminal_blocked after that run's
    open/reconciling debt is gone.  With an open debt the run stays
    blocked_unknown without ended_at, so the five barrier stages refuse with
    invalid_state.  Record the evidence and never fall back to a fixture.
    """
    started = session_start(world, api, steps=3)
    run_id = started["run_id"]

    def unknown_model(dispatch: Any, context: Any) -> dict[str, Any]:
        idle_callback_check(world)
        return {"text": "unknown", "interaction": None, "final": False, "usage": None,
                "tool_calls": [{"call_id": "diag-unknown", "key": "slot:tools:main",
                                "args": {}}]}

    def unknown_tool(dispatch: Any, context: Any) -> Any:
        idle_callback_check(world)
        raise RuntimeError("scripted uncertainty")

    gateway = FakeProviderGateway(
        model_handler=unknown_model, tool_handlers={"slot:tools:main": unknown_tool},
    )
    result = RuntimeWorker(driver, gateway, max_steps=4).drive(run_id)
    live_check(result["blocked_unknown"] is True, "diag_unknown_blocked")
    driver.refresh(run_id)
    run_row = run_row_for(observer, run_id)
    live_check(run_row["status"] == "blocked_unknown" and run_row["ended"] is False,
               "diag_unknown_not_terminal")
    debts = bootstrap_rows(
        observer,
        "SELECT debt_id::text, kind, state, reason_code FROM v29_cordis.debts "
        "WHERE run_id=%s::uuid", (run_id,),
    )
    live_check(len(debts) == 1 and debts[0]["kind"] == "execution"
               and debts[0]["state"] == "open"
               and debts[0]["reason_code"] == "unknown_effect_debt",
               "diag_unknown_single_open_execution_debt")
    drain = call_barrier_stage(world.runtime, run_id, "drain")
    live_check(drain.get("ok") is False and drain.get("disposition") == "stale"
               and drain.get("stage") == "drain", "diag_unknown_drain_refused")
    return {
        "diagnosis": "unknown_open_debt_blocks_terminal_blocked",
        "run_id": run_id, "debt_id": debts[0]["debt_id"],
        "result": "preferred_path_unreachable",
    }


def _competition_handles(cluster: Any, bag: ConnectionBag) -> dict[str, Any]:
    """Four independent LOGIN participants, one runtime/operator pair per side."""
    return {
        "runtime_a": open_login(cluster, "v29_runtime", bag),
        "runtime_b": open_login(cluster, "v29_runtime", bag),
        "operator_a": open_login(cluster, "v29_operator", bag),
        "operator_b": open_login(cluster, "v29_operator", bag),
    }


def _a_handle_name(order: str) -> str:
    return "operator_a" if order in {"writer_before_barrier", "resolve_before_barrier"} \
        else "runtime_a"


def _b_handle_name(order: str) -> str:
    if order == "barrier_before_writer":
        return "operator_b"
    if order == "barrier_before_resolve":
        return "operator_b"
    return "runtime_b"


def competition_lane(world: Any, api: SessionAPI, driver: SqlDriver,
                     cluster: Any, bag: ConnectionBag, lane_id: str) -> dict[str, Any]:
    """One R29-R32 lane: real two-participant competition + observer oracle."""
    global CURRENT_LANE
    CURRENT_LANE = lane_id
    live_check(lane_id in COMPETITION_ORDERS, "competition_lane_known")
    order = COMPETITION_ORDERS[lane_id]
    observer = open_readonly_observer(cluster, bag)
    handles = _competition_handles(cluster, bag)
    A = handles[_a_handle_name(order)].connection
    B = handles[_b_handle_name(order)].connection
    a_pid, b_pid = A.get_backend_pid(), B.get_backend_pid()
    live_check(len({a_pid, b_pid, observer.get_backend_pid()}) == 3,
               "competition_distinct_pids")
    live_check(A.info.transaction_status == 0 and B.info.transaction_status == 0,
               "participants_idle_before_lane")
    live_check(observer.info.transaction_status == 0, "observer_idle_before_lane")
    assert_observer_no_business_locks(observer)
    assert_observer_read_only_snapshot_locks(observer)
    setup = competition_setup(world, api, driver, observer)
    evidence: dict[str, Any] = {
        "lane": lane_id, "order": order, "run_id": setup["run_id"],
        "a_handle": _a_handle_name(order), "b_handle": _b_handle_name(order),
        "a_pid": a_pid, "b_pid": b_pid, "observer_pid": observer.get_backend_pid(),
        "a_login": handles[_a_handle_name(order)].login,
        "b_login": handles[_b_handle_name(order)].login,
    }
    try:
        if order == "writer_before_barrier":
            evidence.update(_lane_insert_before_barrier(
                world, observer, A, a_pid, B, b_pid, handles, setup))
        elif order == "barrier_before_writer":
            evidence.update(_lane_barrier_before_insert(
                world, observer, A, a_pid, B, b_pid, handles, setup))
        elif order == "resolve_before_barrier":
            evidence.update(_lane_resolve_before_barrier(
                world, observer, A, a_pid, B, b_pid, handles, setup))
        else:
            evidence.update(_lane_barrier_before_resolve(
                world, observer, A, a_pid, B, b_pid, handles, setup))
    finally:
        for connection in (A, B):
            try:
                connection.rollback()
            except BaseException:
                pass
    live_check(observer.info.transaction_status == 0, "observer_idle_after_lane")
    assert_observer_no_business_locks(observer)
    evidence["observer_read_only"] = True
    lane_marker(lane_id)
    return evidence


def _run_waiter_then_observe(observer: Any, waiter: WaiterThread, a: Any, b_pid: int,
                             a_pid: int, *, waiter_row_table: str,
                             query_token: str) -> dict[str, Any]:
    waiter.start()
    try:
        edge = observe_wait_edge(observer, b_pid, a_pid,
                                 holder_locktype="transactionid",
                                 waiter_row_table=waiter_row_table)
        live_check(query_token in edge["query_text"], "wait_edge_query_identity")
        live_check(edge["blockers"] == [a_pid], "wait_edge_direct_blocker")
        return edge
    except BaseException as primary:
        waiter.cleanup(primary=primary, holder=a)
        raise


def _lane_insert_before_barrier(world: Any, observer: Any, A: Any, a_pid: int,
                                B: Any, b_pid: int, handles: Mapping[str, Any],
                                setup: Mapping[str, Any]) -> dict[str, Any]:
    """R29: A=operator dispute inserts d holding run; B=runtime ready waits on run."""
    run_id, tool = setup["run_id"], setup["tool"]
    first = dict(setup["first"])
    run_row = setup["run_row_after_prefix"]
    s0 = checked_snapshot(observer)
    evidence_ref = "g2sr-r29-dispute-" + uuid.uuid4().hex[:8]
    debt_id = expected_dispute_debt_id(tool["effect_id"])
    A.rollback()
    stage_connection(A)
    response = call_dispute(A, run_id, tool["effect_id"], tool["outcome_digest"],
                            evidence_ref, commit=False)
    assert_dispute_success(response, disposition="committed", run_id=run_id,
                           effect_id=tool["effect_id"], debt_id=debt_id)
    live_check(A.info.transaction_status == 2, "r29_a_open_tx")
    live_check(observer.info.transaction_status == 0, "r29_observer_idle")
    # A's uncommitted insert is invisible to the observer before any commit
    assert_visible(observer, table="debts", key_column="debt_id", key_value=debt_id,
                   expect_visible=False)
    assert_persisted_readback(observer, run_id=run_id, run_row=run_row, published=5,
                              blocking_ids=[], run_debt_ids=[], first_responses=first)

    waiter = WaiterThread(B, lambda: call_barrier_stage(
        B, run_id, "ready_for_successor", commit=False))
    edge = _run_waiter_then_observe(observer, waiter, A, b_pid, a_pid,
                                    waiter_row_table="v29_cordis.runs",
                                    query_token="barrier_stage")
    live_check(run_id in edge["query_text"], "r29_wait_same_run_identity")
    live_check(edge["waiter_pid"] == b_pid and edge["holder_pid"] == a_pid,
               "r29_wait_edge_pid_pair")
    try:
        # A commits first; observer then sees d
        A.commit()
        assert_visible(observer, table="debts", key_column="debt_id", key_value=debt_id,
                       expect_visible=True)
        b_response = waiter.join()
        live_check(b_response == {
            "v": 1, "ok": False, "disposition": "stale", "stage": "ready_for_successor",
            "error": {"code": "blocked_unknown", "retryable": True,
                      "detail": {"debt_ids": [debt_id]}},
        }, "r29_b_exact_refusal")
        # S1: B returned but has NOT committed -> only A's exact debt insert shows
        s1 = checked_snapshot(observer)
        diff = snapshot_diff(s0, s1)
        live_check(set(diff) == {"debts"}, "r29_s1_only_debts")
        live_check(not diff["debts"]["deleted"] and not diff["debts"]["updated"],
                   "r29_s1_no_debt_update")
        inserted = diff["debts"]["inserted"]
        live_check(len(inserted) == 1, "r29_s1_one_debt")
        row = next(iter(inserted.values()))
        live_check(row["debt_id"] == debt_id and row["kind"] == "execution"
                   and row["state"] == "open" and row["run_id"] == run_id
                   and row["effect_id"] == tool["effect_id"]
                   and row["reason_code"] == "execution_dispute_v1"
                   and row["evidence_ref"] == evidence_ref
                   and row["principal"] == str(fx.principal_id(handles["operator_a"].login)),
                   "r29_s1_debt_fields")
        live_check("successor_readiness" not in diff and "effects" not in diff,
                   "r29_s1_no_barrier_write")
        assert_persisted_readback(observer, run_id=run_id, run_row=run_row, published=5,
                                  blocking_ids=[debt_id], run_debt_ids=[debt_id],
                                  first_responses=first)
        # B commits: S2 adds nothing (no sixth witness)
        B.commit()
        s2 = checked_snapshot(observer)
        live_check(s2 == s1, "r29_s2_no_extra_write")
        live_check(bootstrap_one(
            observer,
            "SELECT count(*) AS n FROM v29_cordis.successor_readiness "
            "WHERE run_id=%s::uuid", (run_id,),
        )["n"] == 5, "r29_still_five_stages")
    except BaseException as primary:
        waiter.cleanup(primary=primary, holder=A)
        raise
    # replay of the original writer call (same operator principal) writes nothing
    replay_before = checked_snapshot(observer)
    replay_conn = handles["operator_a"].connection
    reconnect(replay_conn)
    stage_connection(replay_conn)
    replayed = call_dispute(replay_conn, run_id, tool["effect_id"],
                            tool["outcome_digest"], evidence_ref)
    assert_dispute_success(replayed, disposition="replay", run_id=run_id,
                           effect_id=tool["effect_id"], debt_id=debt_id)
    expect_no_change(replay_before, checked_snapshot(observer), "r29_replay_zero_write")
    # real resolve, then an explicit retry reaches P and freezes [d]
    resolve_debt_on(handles["operator_b"].connection, observer,
                    handles["operator_b"].login, debt_id, "resolved", "r29-resolve")
    runtime_b = handles["runtime_b"].connection
    runtime_b.rollback()
    stage_connection(runtime_b)
    ready = call_barrier_stage(runtime_b, run_id, "ready_for_successor", commit=False)
    assert_committed_stage(
        ready, run_row=run_row_for(observer, run_id), stage="ready_for_successor", seq=6,
        blocking_ids=[], run_debt_ids=[debt_id],
        earlier_receipts=[dict(item) for item in first["teardown"]["ordered_stage_receipts"]],
    )
    live_check(ready["ready"] is True and ready["debt_ids"] == [debt_id],
               "r29_retry_freezes_debt")
    live_check(ready["stage_input"]["blocking_debt_ids"] == [], "r29_retry_input_empty")
    runtime_b.commit()
    first["ready_for_successor"] = ready
    final_run_row = run_row_for(observer, run_id)
    assert_persisted_readback(observer, run_id=run_id, run_row=final_run_row, published=6,
                              blocking_ids=[], run_debt_ids=[debt_id],
                              first_responses=first)
    assert_replay_from_persisted(world, observer, run_id=run_id, first_responses=first)
    return {"edge": edge, "debt_id": debt_id, "s1_tables": ["debts"],
            "s2_tables": [], "debt_provenance": "r29_dispute_entry"}


def _lane_barrier_before_insert(world: Any, observer: Any, A: Any, a_pid: int,
                                B: Any, b_pid: int, handles: Mapping[str, Any],
                                setup: Mapping[str, Any]) -> dict[str, Any]:
    """R30: A=runtime ready publishes holding run; B=operator dispute waits on run."""
    run_id, tool = setup["run_id"], setup["tool"]
    first = dict(setup["first"])
    run_row = setup["run_row_after_prefix"]
    s0 = checked_snapshot(observer)
    evidence_ref = "g2sr-r30-late-" + uuid.uuid4().hex[:8]
    A.rollback()
    stage_connection(A)
    ready = call_barrier_stage(A, run_id, "ready_for_successor", commit=False)
    assert_committed_stage(
        ready, run_row=run_row, stage="ready_for_successor", seq=6,
        blocking_ids=[], run_debt_ids=[],
        earlier_receipts=[dict(item) for item in first["teardown"]["ordered_stage_receipts"]],
    )
    live_check(ready["ready"] is True and ready["debt_ids"] == [], "r30_a_ready_committed")
    live_check(A.info.transaction_status == 2, "r30_a_open_tx")
    # A's uncommitted ready witness is invisible to the observer before commit
    live_check(bootstrap_one(
        observer,
        "SELECT count(*) AS n FROM v29_cordis.successor_readiness "
        "WHERE run_id=%s::uuid AND stage='ready_for_successor'", (run_id,),
    )["n"] == 0, "r30_a_ready_invisible_before_commit")
    assert_persisted_readback(observer, run_id=run_id, run_row=run_row, published=5,
                              blocking_ids=[], run_debt_ids=[], first_responses=first)

    waiter = WaiterThread(B, lambda: call_dispute(
        B, run_id, tool["effect_id"], tool["outcome_digest"], evidence_ref, commit=False))
    edge = _run_waiter_then_observe(observer, waiter, A, b_pid, a_pid,
                                    waiter_row_table="v29_cordis.runs",
                                    query_token="g4_report_execution_debt")
    live_check(run_id in edge["query_text"] and tool["effect_id"] in edge["query_text"],
               "r30_wait_same_run_effect_identity")
    live_check(edge["waiter_pid"] == b_pid and edge["holder_pid"] == a_pid,
               "r30_wait_edge_pid_pair")
    try:
        A.commit()
        live_check(bootstrap_one(
            observer,
            "SELECT count(*) AS n FROM v29_cordis.successor_readiness "
            "WHERE run_id=%s::uuid AND stage='ready_for_successor'", (run_id,),
        )["n"] == 1, "r30_a_ready_visible_after_commit")
        b_response = waiter.join()
        live_check(b_response == {
            "v": 1, "ok": False, "disposition": "stale",
            "error": {"code": "invalid_state", "retryable": False,
                      "detail": {"reason": "ready_published"}},
        }, "r30_b_exact_late_refusal")
        # S1: only the sixth witness from A (its barrier effect) is visible
        s1 = checked_snapshot(observer)
        diff = snapshot_diff(s0, s1)
        live_check(set(diff) == {"successor_readiness", "effects"}, "r30_s1_ready_tables")
        live_check(len(diff["successor_readiness"]["inserted"]) == 1, "r30_s1_one_witness")
        live_check(not diff["successor_readiness"]["updated"]
                   and not diff["successor_readiness"]["deleted"], "r30_s1_no_witness_update")
        live_check("debts" not in diff, "r30_s1_no_debt")
        live_check(len(diff["effects"]["inserted"]) == 1, "r30_s1_one_barrier_effect")
        B.commit()
        s2 = checked_snapshot(observer)
        live_check(s2 == s1, "r30_s2_no_new_debt")
        ready_row = bootstrap_rows(
            observer,
            "SELECT ready, debt_ids FROM v29_cordis.successor_readiness "
            "WHERE run_id=%s::uuid AND stage='ready_for_successor'", (run_id,),
        )
        live_check(len(ready_row) == 1 and ready_row[0]["ready"] is True
                   and ready_row[0]["debt_ids"] == [], "r30_original_ready_unchanged")
        live_check(bootstrap_one(
            observer,
            "SELECT count(*) AS n FROM v29_cordis.debts WHERE run_id=%s::uuid", (run_id,),
        )["n"] == 0, "r30_no_debt_row")
    except BaseException as primary:
        waiter.cleanup(primary=primary, holder=A)
        raise
    first["ready_for_successor"] = ready
    assert_persisted_readback(observer, run_id=run_id, run_row=run_row, published=6,
                              blocking_ids=[], run_debt_ids=[], first_responses=first)
    # retry with the same dispute parameters still refuses and writes nothing
    retry_before = checked_snapshot(observer)
    retry_conn = handles["operator_b"].connection
    retry_conn.rollback()
    stage_connection(retry_conn)
    retried = call_dispute(retry_conn, run_id, tool["effect_id"], tool["outcome_digest"],
                           evidence_ref)
    live_check(retried == {
        "v": 1, "ok": False, "disposition": "stale",
        "error": {"code": "invalid_state", "retryable": False,
                  "detail": {"reason": "ready_published"}},
    }, "r30_retry_same_refusal")
    expect_no_change(retry_before, checked_snapshot(observer), "r30_retry_zero_write")
    assert_replay_from_persisted(world, observer, run_id=run_id, first_responses=first)
    return {"edge": edge, "s1_tables": ["successor_readiness", "effects"],
            "s2_tables": [], "late_dispute_disposition": "stale/ready_published"}


def _seed_open_debt(world: Any, observer: Any, handles: Mapping[str, Any],
                    setup: Mapping[str, Any], label: str) -> dict[str, Any]:
    """Seed one open execution debt after R29 proved the production dispute entry."""
    run_id, tool = setup["run_id"], setup["tool"]
    connection = handles["operator_a"].connection
    connection.rollback()
    stage_connection(connection)
    response = call_dispute(
        connection, run_id, tool["effect_id"], tool["outcome_digest"],
        f"g2sr-{label}-dispute-" + uuid.uuid4().hex[:8],
    )
    assert_dispute_success(response, disposition="committed", run_id=run_id,
                           effect_id=tool["effect_id"],
                           debt_id=expected_dispute_debt_id(tool["effect_id"]))
    connection.commit()
    return response


def _lane_resolve_before_barrier(world: Any, observer: Any, A: Any, a_pid: int,
                                 B: Any, b_pid: int, handles: Mapping[str, Any],
                                 setup: Mapping[str, Any]) -> dict[str, Any]:
    """R31: A=operator resolve holds debt; B=runtime ready waits on debt."""
    run_id, tool = setup["run_id"], setup["tool"]
    first = dict(setup["first"])
    run_row = setup["run_row_after_prefix"]
    seeded = _seed_open_debt(world, observer, handles, setup, "r31")
    debt_id = seeded["debt_id"]
    live_check(debt_id == expected_dispute_debt_id(tool["effect_id"]), "r31_dispute_debt_id")
    debt_row = bootstrap_one(
        observer,
        "SELECT kind, state, reason_code FROM v29_cordis.debts WHERE debt_id=%s::uuid",
        (debt_id,),
    )
    live_check(debt_row["kind"] == "execution" and debt_row["state"] == "open"
               and debt_row["reason_code"] == "execution_dispute_v1",
               "r31_open_debt_shape")
    s0 = checked_snapshot(observer)
    ref = "g2sr-r31-ref-" + uuid.uuid4().hex[:12]
    evidence_ref = "g2sr-r31-evidence-" + uuid.uuid4().hex[:8]
    request = debt_resolve_request(
        request_key=f"g2sr-r31-resolve-{uuid.uuid4().hex}", debt_id=debt_id,
        resolution_kind="resolved", resolution_ref=ref, evidence_ref=evidence_ref,
    )
    A.rollback()
    stage_connection(A)
    resolved = call_debt_resolve(A, request, commit=False)
    resolution_id = assert_resolve_response(resolved, debt_id=debt_id,
                                            resolution_kind="resolved")
    live_check(A.info.transaction_status == 2, "r31_a_open_tx")
    # A's uncommitted resolution is invisible to the observer before commit
    live_check(bootstrap_one(
        observer,
        "SELECT count(*) AS n FROM v29_cordis.debt_resolutions WHERE debt_id=%s::uuid",
        (debt_id,),
    )["n"] == 0, "r31_resolution_invisible_before_commit")

    waiter = WaiterThread(B, lambda: call_barrier_stage(
        B, run_id, "ready_for_successor", commit=False))
    edge = _run_waiter_then_observe(observer, waiter, A, b_pid, a_pid,
                                    waiter_row_table="v29_cordis.debts",
                                    query_token="barrier_stage")
    live_check(run_id in edge["query_text"], "r31_wait_same_run_identity")
    live_check(edge["waiter_pid"] == b_pid and edge["holder_pid"] == a_pid,
               "r31_wait_edge_pid_pair")
    try:
        A.commit()
        live_check(bootstrap_one(
            observer,
            "SELECT count(*) AS n FROM v29_cordis.debt_resolutions WHERE debt_id=%s::uuid",
            (debt_id,),
        )["n"] == 1, "r31_resolution_visible_after_commit")
        b_response = waiter.join()
        assert_committed_stage(
            b_response, run_row=run_row, stage="ready_for_successor", seq=6,
            blocking_ids=[], run_debt_ids=[debt_id],
            earlier_receipts=[dict(item) for item in first["teardown"]["ordered_stage_receipts"]],
        )
        live_check(b_response["ready"] is True and b_response["debt_ids"] == [debt_id],
                   "r31_ready_freezes_debt")
        live_check(b_response["stage_input"]["blocking_debt_ids"] == [],
                   "r31_ready_sees_resolved")
        # S1: only A's resolution + d's resolved fields (B not committed)
        s1 = checked_snapshot(observer)
        assert_resolve_delta(
            s0, s1, debt_id=debt_id, resolution_id=resolution_id,
            resolution_kind="resolved", resolution_ref=ref, evidence_ref=evidence_ref,
            operator_login=handles["operator_a"].login,
        )
        live_check(bootstrap_one(
            observer,
            "SELECT count(*) AS n FROM v29_cordis.successor_readiness "
            "WHERE run_id=%s::uuid AND stage='ready_for_successor'", (run_id,),
        )["n"] == 0, "r31_s1_no_ready")
        # B commits: S2 adds only the single readiness publication
        B.commit()
        s2 = checked_snapshot(observer)
        diff = snapshot_diff(s1, s2)
        live_check(set(diff) == {"successor_readiness", "effects"}, "r31_s2_ready_tables")
        live_check(len(diff["successor_readiness"]["inserted"]) == 1, "r31_s2_one_witness")
        live_check(not diff["successor_readiness"]["updated"]
                   and not diff["successor_readiness"]["deleted"], "r31_s2_no_update")
        live_check(len(diff["effects"]["inserted"]) == 1, "r31_s2_one_barrier_effect")
        live_check(not diff["effects"]["updated"] and not diff["effects"]["deleted"],
                   "r31_s2_effect_no_update")
        live_check("debts" not in diff, "r31_s2_no_debt_change")
    except BaseException as primary:
        waiter.cleanup(primary=primary, holder=A)
        raise
    first["ready_for_successor"] = b_response
    assert_persisted_readback(observer, run_id=run_id, run_row=run_row, published=6,
                              blocking_ids=[], run_debt_ids=[debt_id],
                              first_responses=first)
    # replay of the original resolution_ref (same operator principal) writes nothing
    replay_before = checked_snapshot(observer)
    replay_conn = handles["operator_a"].connection
    reconnect(replay_conn)
    stage_connection(replay_conn)
    replay_request = debt_resolve_request(
        request_key=f"g2sr-r31-replay-{uuid.uuid4().hex}", debt_id=debt_id,
        resolution_kind="resolved", resolution_ref=ref, evidence_ref=evidence_ref,
    )
    replayed = call_debt_resolve(replay_conn, replay_request)
    live_check(replayed.get("disposition") == "replay"
               and replayed.get("result", {}).get("resolution_id") == resolution_id,
               "r31_replay_original_id")
    expect_no_change(replay_before, checked_snapshot(observer), "r31_replay_zero_write")
    assert_replay_from_persisted(world, observer, run_id=run_id, first_responses=first)
    return {"edge": edge, "debt_id": debt_id, "resolution_id": resolution_id,
            "s1_tables": ["debts", "debt_resolutions"],
            "s2_tables": ["successor_readiness", "effects"],
            "debt_provenance": "production_dispute_after_r29"}


def _lane_barrier_before_resolve(world: Any, observer: Any, A: Any, a_pid: int,
                                 B: Any, b_pid: int, handles: Mapping[str, Any],
                                 setup: Mapping[str, Any]) -> dict[str, Any]:
    """R32: A=runtime ready refuses open debt holding debt; B=operator resolve waits."""
    run_id, tool = setup["run_id"], setup["tool"]
    first = dict(setup["first"])
    run_row = setup["run_row_after_prefix"]
    seeded = _seed_open_debt(world, observer, handles, setup, "r32")
    debt_id = seeded["debt_id"]
    live_check(debt_id == expected_dispute_debt_id(tool["effect_id"]), "r32_dispute_debt_id")
    s0 = checked_snapshot(observer)
    A.rollback()
    stage_connection(A)
    blocked = call_barrier_stage(A, run_id, "ready_for_successor", commit=False)
    assert_blocked_response(blocked, [debt_id])
    live_check(A.info.transaction_status == 2, "r32_a_open_tx")
    # A's refusal itself writes nothing; visible state stays at S0
    live_check(checked_snapshot(observer) == s0, "r32_refusal_zero_write_visible")
    ref = "g2sr-r32-ref-" + uuid.uuid4().hex[:12]
    evidence_ref = "g2sr-r32-evidence-" + uuid.uuid4().hex[:8]
    request = debt_resolve_request(
        request_key=f"g2sr-r32-resolve-{uuid.uuid4().hex}", debt_id=debt_id,
        resolution_kind="resolved", resolution_ref=ref, evidence_ref=evidence_ref,
    )

    waiter = WaiterThread(B, lambda: call_debt_resolve(B, request, commit=False))
    edge = _run_waiter_then_observe(observer, waiter, A, b_pid, a_pid,
                                    waiter_row_table="v29_cordis.debts",
                                    query_token="debt_resolve")
    live_check(debt_id.encode("utf-8").hex() in edge["query_text"].lower(),
               "r32_wait_same_debt_identity")
    live_check(edge["waiter_pid"] == b_pid and edge["holder_pid"] == a_pid,
               "r32_wait_edge_pid_pair")
    try:
        A.commit()
        resolution = waiter.join()
        resolution_id = assert_resolve_response(resolution, debt_id=debt_id,
                                                resolution_kind="resolved")
        # S1: after A commits (refusal only) the visible state is back at S0
        s1 = checked_snapshot(observer)
        live_check(s1 == s0, "r32_s1_restores_s0")
        live_check(bootstrap_one(
            observer,
            "SELECT count(*) AS n FROM v29_cordis.successor_readiness "
            "WHERE run_id=%s::uuid", (run_id,),
        )["n"] == 5, "r32_s1_still_five_stages")
        # B commits: S2 adds only the resolution + d's update
        B.commit()
        s2 = checked_snapshot(observer)
        assert_resolve_delta(
            s0, s2, debt_id=debt_id, resolution_id=resolution_id,
            resolution_kind="resolved", resolution_ref=ref, evidence_ref=evidence_ref,
            operator_login=handles["operator_b"].login,
        )
        live_check(bootstrap_one(
            observer,
            "SELECT count(*) AS n FROM v29_cordis.successor_readiness "
            "WHERE run_id=%s::uuid AND stage='ready_for_successor'", (run_id,),
        )["n"] == 0, "r32_s2_no_automatic_ready")
    except BaseException as primary:
        waiter.cleanup(primary=primary, holder=A)
        raise
    # explicit retry in another transaction reaches 6 and freezes [d]
    runtime_retry = handles["runtime_a"].connection
    runtime_retry.rollback()
    stage_connection(runtime_retry)
    ready = call_barrier_stage(runtime_retry, run_id, "ready_for_successor", commit=False)
    assert_committed_stage(
        ready, run_row=run_row, stage="ready_for_successor", seq=6,
        blocking_ids=[], run_debt_ids=[debt_id],
        earlier_receipts=[dict(item) for item in first["teardown"]["ordered_stage_receipts"]],
    )
    live_check(ready["ready"] is True and ready["debt_ids"] == [debt_id],
               "r32_explicit_retry_freezes_debt")
    live_check(ready["stage_input"]["blocking_debt_ids"] == [], "r32_explicit_retry_input")
    runtime_retry.commit()
    first["ready_for_successor"] = ready
    assert_persisted_readback(observer, run_id=run_id, run_row=run_row, published=6,
                              blocking_ids=[], run_debt_ids=[debt_id],
                              first_responses=first)
    assert_replay_from_persisted(world, observer, run_id=run_id, first_responses=first)
    return {"edge": edge, "debt_id": debt_id, "resolution_id": resolution_id,
            "s1_tables": [], "s2_tables": ["debts", "debt_resolutions"],
            "debt_provenance": "production_dispute_after_r29"}


# ---------------------------------------------------------------------------
# Orchestration, failure output and entry point
# ---------------------------------------------------------------------------

_ACTIVE_REGISTRY: ScratchRegistry | None = None


class IncompleteRun(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _live(lane_ids: tuple[str, ...]) -> int:
    global _ACTIVE_REGISTRY, CURRENT_PHASE, CURRENT_LANE
    registry = ScratchRegistry()
    _ACTIVE_REGISTRY = registry
    exit_code = 0
    failure_code: str | None = None
    failure_lane: str | None = None
    failure_detail: str | None = None
    try:
        try:
            run_cluster_a(registry)
            CURRENT_PHASE = "cluster_b_init"
            run_cluster_b(lane_ids)
        except IncompleteRun as exc:
            failure_code = exc.code
        except GateReject as exc:
            failure_code = exc.code
            failure_lane = exc.lane or CURRENT_LANE
        except migrations.PostgreSQLUnavailable:
            failure_code = "postgresql_unavailable"
            failure_lane = CURRENT_LANE
        except AssertionError as exc:
            failure_code = "live_check_failed"
            failure_lane = CURRENT_LANE
            if isinstance(exc.args[0] if exc.args else None, str) and exc.args:
                failure_detail = exc.args[0]
        except OSError:
            failure_code = "scratch_io_failed"
            failure_lane = CURRENT_LANE
        except Exception as exc:  # closed reason codes only, never raw reprs
            failure_code = "unexpected_" + type(exc).__name__
            failure_lane = CURRENT_LANE
    finally:
        registry.destroy_all()
    cleanup_ok = registry.all_ok()
    cleanup_reported = registry.proofs_ok()
    if not cleanup_ok:
        failure_code = failure_code or "cleanup_incomplete"
        exit_code = 1
    # R2: R29-R32 are owned by R3 and must never be fabricated or skipped silently
    missing = [lane for lane in LANE_IDS if lane not in PASSED_LANES]
    complete = (not missing and failure_code is None and cleanup_ok)
    if failure_code is not None or not complete:
        if failure_code is None and missing:
            failure_code = "lanes_incomplete"
            failure_lane = None
        parts = [
            "[incomplete] g2-successor-ready",
            "live=yes",
            f"passed={len(PASSED_LANES)}/32",
            f"first_failure={failure_code}",
            f"first_failure_lane={failure_lane or 'none'}",
            f"missing={','.join(missing) if missing else 'none'}",
            f"cleanup={'pass' if cleanup_reported else 'fail'}",
            f"clusters_created={registry.created}",
            f"clusters_destroyed={registry.destroyed}",
        ]
        if failure_detail is not None:
            parts.append(f"first_failure_check={failure_detail}")
        print("; ".join(parts), flush=True)
        return 1
    validate_terminal_marker(FINAL_LIVE_MARKER, live=True, lanes=len(PASSED_LANES),
                             complete=True)
    print(FINAL_LIVE_MARKER, flush=True)
    return exit_code


def main(argv: list[str] | None = None) -> int:
    global CURRENT_PHASE
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args(argv)
    CURRENT_PHASE = "static"
    try:
        _static_contract()
    except GateReject as exc:
        print(f"[incomplete] g2-successor-ready; live=no; failure={exc.code}", flush=True)
        return 1
    if args.live:
        return _live(LANE_IDS)
    validate_terminal_marker(STATIC_MARKER, live=False, lanes=0, complete=True)
    print(STATIC_MARKER, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
