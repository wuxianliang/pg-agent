"""Pure V29 G2 cross-coverage manifest, derivation, and document validation.

This module intentionally performs no file, database, network, environment, or
subprocess I/O at import time or in its validator/derivation functions.  The
live runner adapter in M1.3 is responsible for collecting every fact passed to
these pure functions.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import selectors
import signal
import stat
import subprocess
import time
import uuid as uuid_module
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Mapping, Sequence

from v29.contracts.envelope import SAFE_INTEGER_MAX, SAFE_INTEGER_MIN, canonical_json_bytes, validate_json_value
from v29.g2_evidence import (
    COVERAGE_VERDICTS_G2,
    G2_COMMAND,
    G2_REQUIRED_ARTIFACT_PATHS,
    G2EvidenceError,
    MATRIX_RESULTS_G2,
    MatrixRowSetG2,
    domain_digest_g2,
    domain_digest_value_g2,
    green_gate_results_g2,
    derive_matrix_results_g2,
    matrix_row_set_digest_g2,
    parse_matrix_rows_g2,
    scan_forbidden_content_g2,
)

SCHEMA_ID_SCOPE_V1 = "v29-g2-core-scope-v1"
SCHEMA_ID_CROSS_COVERAGE_V1 = "v29-g2-cross-coverage-v1"
SCOPE_DOMAIN_V1 = b"v29-g2-core-scope-v1"
CROSS_COVERAGE_DOMAIN_V1 = b"v29-g2-cross-coverage-v1"
CROSS_TERMINAL_DOMAIN_V1 = b"v29-g2-cross-terminal-v1"

# Reviewed M1.1 scope-manifest identity.  The manifest is trusted only when its
# complete canonical content matches this pinned digest; re-sealing a mutation is
# therefore not enough to alter the evidence contract.
EXPECTED_SCOPE_MANIFEST_DIGEST = "8825e38235c00e9cc8e9917b53bdee51921c5bb4f62072d643f11bc0cb7b1802"
EXPECTED_BINDING_SET_DIGEST = "54e503f9c4c9aa906308f7d661b9f0c792c165c8a0d9966ee2d7ff6cf764a8ab"

BASE_GATE_COUNT = 8
BASE_CASE_COUNT = 2585
BASE_COVERAGE_VERDICT = "incomplete"
MATRIX_PATH_G2 = "docs/reviews/v29-g2-conformance-matrix.md"
EXPECTED_MATRIX_DIGEST = "d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487"
NON_CLAIM_ROW_IDS = frozenset(f"G2-NC-{index:02d}" for index in range(1, 8))
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
HEAD_RE = re.compile(r"^[0-9a-f]{40}$")
UUID_LOWER_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
RFC3339_Z_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
OWNER_LABEL_RE = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
SOURCE_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./-]*\.(?:md|py|sql|json)#L[0-9]+(?:-L?[0-9]+)?$")

SCOPE_KEYS = frozenset({"schema_id", "v", "matrix_row_set_digest", "rows"})
SCOPE_ROW_KEYS = frozenset({
    "row_id", "scope", "owner", "requirement", "claims", "evidence_bindings", "remaining_conditions", "source_ref",
})
CLAIM_KEYS = frozenset({"claim_id", "criterion"})
BINDING_KEYS = frozenset({"claim_id", "gate", "mode", "lane"})
CONDITION_KEYS = frozenset({"condition_id", "claim_id", "criterion"})

DOCUMENT_KEYS = frozenset({
    "schema_id", "v", "run_id", "started_at", "finished_at", "source", "scope_manifest_digest",
    "matrix_row_set_digest", "base", "supplemental_gates", "rows", "base_summary", "assessed_summary",
    "core_verdict", "integrated_verdict", "document_digest",
})
SOURCE_KEYS = frozenset({
    "head", "head_tree_digest", "tracked_source_digest", "binding_set_digest", "candidate_source_digest",
})
BASE_KEYS = frozenset({"run_id", "receipt_digest", "coverage_digest", "gate_count", "case_count", "coverage_verdict"})
SUPPLEMENTAL_KEYS = frozenset({"gate", "mode", "profile", "cases", "exit_code", "terminal_digest", "source_binding"})
SOURCE_BINDING_KEYS = frozenset({"entry_path", "entry_sha256", "binding_set_digest"})
DERIVED_ROW_KEYS = frozenset({
    "row_id", "scope", "owner", "requirement", "base_result", "assessed_result", "evidence_refs",
    "unmet_claim_ids", "remaining_condition_ids",
})
EVIDENCE_REF_KEYS = frozenset({"claim_id", "gate", "lane", "witness_digest"})
SUMMARY_KEYS = frozenset({"pass", "partial", "not_run", "not_applicable"})

SCOPE_VALUES = frozenset({"core", "integration", "non_claim"})
REQUIREMENT_VALUES = frozenset({"required", "re_owned", "deferred", "non_claim"})
MODE_VALUES = frozenset({"base", "live"})
BASE_GATE_NAMES = frozenset({
    "base.kernel", "base.install", "base.pin", "base.inverse", "base.events", "base.debt", "base.concurrency", "base.operator",
})
SUPPLEMENTAL_GATE_NAMES = frozenset({"role_audit", "slots", "terminal_barrier"})
GATE_VALUES = frozenset({"base_pair"}) | BASE_GATE_NAMES | SUPPLEMENTAL_GATE_NAMES

CONTROLLED_OWNER_LABELS = frozenset({
    "g2_admission",
    "g2_cordis",
    "g2_cordis_command",
    "g2_cordis_events",
    "g2_cordis_inverse",
    "g2_cordis_lifecycle_driver",
    "g2_cordis_pin",
    "g2_debt_producer",
    "g2_evidence",
    "g2_external_inverse_interface",
    "g2_foundation",
    "g2_local_debt_producer_consumer",
    "g2_migration",
    "g2_migration_evidence",
    "g2_ports",
    "g2_write_boundary",
    "g3_debt_producer",
    "g3_external_inverse_interface",
    "g4_debt_producer",
    "g4_integration",
    "g4_session_authority",
    "g4_terminal_barrier",
    "g4_terminal_steer",
    "g8_delivery_authority",
    "g8_integration",
})

# Fixed v1 lane vocabulary.  These labels are implementation-owned evidence
# coordinates, not free text supplied by a runner or candidate document.
BASE_PAIR_LANES = frozenset({
    "base_pair.live_function_acl_inventory",
    "base_pair.cleanup_proof",
    "base_pair.matrix_derived_coverage",
    "base_pair.receipt_coverage_backlink",
})
GATE_IDENTITY_LANE = "gate_identity"
FIXED_LANES_BY_GATE = {
    "base_pair": BASE_PAIR_LANES | {GATE_IDENTITY_LANE},
    "base.install": frozenset({
        "b4_install.root_commit",
        "b4_install.identical_replay",
        "b4_install.changed_payload_conflict",
        GATE_IDENTITY_LANE,
    }),
    "base.kernel": frozenset({
        "b5_kernel.bounded_root_surface",
        "b5_kernel.k2_dispose_blocked_inverse_zero_write",
        GATE_IDENTITY_LANE,
    }),
    "base.pin": frozenset({
        "b5_pin.freeze_withdraw_teardown",
        "b5_pin.five_forgery_axes_zero_write",
        GATE_IDENTITY_LANE,
    }),
    "base.inverse": frozenset({
        "b5_inverse.compensation_teardown_order",
        "b5_inverse.strict_seq_desc",
        "b5_inverse.strict_32_plus_1",
        "b5_inverse.exact_once_replay",
        "b5_inverse.pin_child_barrier",
        GATE_IDENTITY_LANE,
    }),
    "base.events": frozenset({
        "b5_events.e01_emit",
        "b5_events.e02_e04_parallel",
        "b5_events.e05_serial",
        "b5_events.e06_bail",
        "b5_events.e07_waterfall",
        "b5_events.e08_sequential_unknown",
        "b5_events.e09_snapshot_order",
        "b5_events.e10_snapshot_isolation",
        "b5_events.e11_replay",
        "b5_events.e12_terminal_variants",
        "b5_events.e13_budget_zero_write",
        "b5_events.e14_projection_ordering",
        GATE_IDENTITY_LANE,
    }),
    "base.debt": frozenset({
        "b5_debt.d01_dispatch_unknown_projection",
        "b5_debt.d02_run_start_model_unknown",
        "b5_debt.d02_execution_unknown_projection",
        "b5_debt.d03_inverse_unknown_projection",
        "b5_debt.dispose_blocked_unknown",
        "b5_debt.d06_operator_resolution",
        GATE_IDENTITY_LANE,
    }),
    "base.concurrency": frozenset({
        "b5_concurrency.c01_c03_loser_zero_write",
        "b5_concurrency.c04_c06_allocator_commit_order",
        GATE_IDENTITY_LANE,
    }),
    "base.operator": frozenset({GATE_IDENTITY_LANE}),
    "role_audit": frozenset({
        "role_audit.effective_role_matrix",
        "role_audit.direct_write_negative",
        "role_audit.loader_insert_revoked",
        "role_audit.guard_trigger_inventory",
        "role_audit.advance_entrypoint_boundary",
    }),
    "slots": frozenset({
        "slot_003b", "slot_005", "slot_006", "slot_008", "slot_009", "slot_009b", "slot_011b", "slot_012b",
    }),
    "terminal_barrier": frozenset({
        "terminal_barrier.six_stage_ready_witness",
        "terminal_barrier.replay_no_second_write",
        "terminal_barrier.debt_blocking_resolution",
        "terminal_barrier.no_event_dispatch_children",
        "terminal_barrier.pre_ready_steer_zero_write",
        "terminal_barrier.single_successor_generation",
        "terminal_barrier.exact_replay_successor",
    }),
}

ALLOWED_GATES_BY_ROW = {
    "G2-COMMAND-API": frozenset({"base.install", "base.kernel", "slots"}),
    "G2-PIN-COEFFECT": frozenset({"base.pin", "slots"}),
    "G2-INVERSE-TEARDOWN": frozenset({"base.inverse"}),
    "G2-EVENT-MODES": frozenset({"base.events", "terminal_barrier"}),
    "G2-LIFECYCLE-DEBT": frozenset({"base.kernel", "base.debt", "slots", "terminal_barrier"}),
    "G2-SCANNER-DRIVER": frozenset(),
    "G2-CONCURRENCY-BYPASS": frozenset({"base.concurrency", "role_audit"}),
    "G2-RECEIPT-COVERAGE": frozenset({"base_pair"}) | BASE_GATE_NAMES,
    "G2-PORT-PROTOCOLS": frozenset(),
    "G2-PARK-SUCCESSOR-READY": frozenset({"terminal_barrier"}),
    "G2-PARK-SUCCESSOR-CREATION": frozenset({"terminal_barrier"}),
    "G2-PARK-DELIVERY-COMPLETION": frozenset(),
    "G2-PARK-DEBT-MATRIX": frozenset(),
    "G2-PARK-EXTERNAL-INVERSE": frozenset(),
    "G2-PARK-FRESH-INSTALL": frozenset(),
}


@dataclass(frozen=True)
class SupplementalGateSpec:
    gate: str
    mode: str
    profile: str
    cases: int
    terminal_line: str
    entry_path: str


SUPPLEMENTAL_GATE_SPECS = (
    SupplementalGateSpec(
        "role_audit", "live", "g2", 4565,
        "[passed] v29 g2 d-g2-16 authorization audit; cases=4565; parks=0 deviations=1",
        "v29/tests/test_cordis_role_audit.py",
    ),
    SupplementalGateSpec(
        "slots", "live", "g3", 277,
        "[passed] v29 g3s slots live; cases=277; vectors_pass=0",
        "v29/tests/test_cordis_slots.py",
    ),
    SupplementalGateSpec(
        "terminal_barrier", "live", "g4", 43,
        "[passed] v29 g4 terminal barrier; cases=43; live=true",
        "v29/tests/test_terminal_barrier.py",
    ),
)
SUPPLEMENTAL_SPEC_BY_GATE = {spec.gate: spec for spec in SUPPLEMENTAL_GATE_SPECS}
SUPPLEMENTAL_GATE_ORDER = tuple(spec.gate for spec in SUPPLEMENTAL_GATE_SPECS)


class G2CrossCoverageError(G2EvidenceError):
    """Base class for cross-coverage contract failures."""


class G2CrossStructureError(G2CrossCoverageError):
    """Malformed JSON, schema, typing, enum, digest, or cross-reference structure."""


class G2CrossDerivationError(G2CrossCoverageError):
    """Trusted inputs cannot produce a valid cross-coverage document."""


@dataclass(frozen=True)
class SupplementalTerminalObservation:
    gate: str
    mode: str
    profile: str
    cases: int
    exit_code: int
    terminal_line: str

    @property
    def terminal_digest(self) -> str:
        return cross_terminal_digest(self.gate, self.mode, self.profile, self.terminal_line)


@dataclass(frozen=True)
class SupplementalGateFact:
    gate: str
    mode: str
    profile: str
    cases: int
    exit_code: int
    terminal_line: str
    entry_path: str
    entry_sha256: str
    binding_set_digest: str

    @property
    def terminal_digest(self) -> str:
        return cross_terminal_digest(self.gate, self.mode, self.profile, self.terminal_line)

    def document_entry(self) -> dict[str, Any]:
        return {
            "gate": self.gate,
            "mode": self.mode,
            "profile": self.profile,
            "cases": self.cases,
            "exit_code": self.exit_code,
            "terminal_digest": self.terminal_digest,
            "source_binding": {
                "entry_path": self.entry_path,
                "entry_sha256": self.entry_sha256,
                "binding_set_digest": self.binding_set_digest,
            },
        }


@dataclass(frozen=True)
class SourceFacts:
    head: str
    head_tree_digest: str
    tracked_source_digest: str
    binding_set_digest: str
    candidate_source_digest: str

    def document_entry(self) -> dict[str, Any]:
        return {
            "head": self.head,
            "head_tree_digest": self.head_tree_digest,
            "tracked_source_digest": self.tracked_source_digest,
            "binding_set_digest": self.binding_set_digest,
            "candidate_source_digest": self.candidate_source_digest,
        }


@dataclass(frozen=True)
class BaseObservation:
    run_id: str
    receipt_digest: str
    coverage_digest: str
    gate_count: int
    case_count: int
    coverage_verdict: str
    row_results: Mapping[str, str]
    gate_set_digest: str

    def document_entry(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "receipt_digest": self.receipt_digest,
            "coverage_digest": self.coverage_digest,
            "gate_count": self.gate_count,
            "case_count": self.case_count,
            "coverage_verdict": self.coverage_verdict,
        }


@dataclass(frozen=True)
class TrustedCrossCoverageInput:
    matrix_rows: MatrixRowSetG2
    scope_manifest: Mapping[str, Any]
    run_id: str
    started_at: str
    finished_at: str
    source: SourceFacts
    base: BaseObservation
    supplemental_gates: Sequence[SupplementalGateFact]


def _fail(message: str) -> None:
    raise G2CrossStructureError(message)


def _require_mapping(value: Any, label: str) -> Mapping[str, Any]:
    if type(value) is not dict:
        _fail(label + " is not an object")
    return value


def _require_exact_keys(value: Any, keys: frozenset[str], label: str) -> None:
    _require_mapping(value, label)
    missing = sorted(keys - set(value))
    extra = sorted(set(value) - keys)
    if missing:
        _fail(label + " missing keys: " + ", ".join(missing))
    if extra:
        _fail(label + " unknown keys: " + ", ".join(extra))


def _require_str(value: Any, label: str, *, nonempty: bool = True) -> None:
    if type(value) is not str or (nonempty and not value.strip()):
        _fail(label + " is not a non-empty string")


def _require_int(value: Any, label: str) -> None:
    if type(value) is not int:
        _fail(label + " is not int")


def _require_bool_int_free_int(value: Any, label: str) -> None:
    # JSON bool is a distinct Python type, so exact type checking rejects bools
    # masquerading as integers.
    _require_int(value, label)


def _require_sha256(value: Any, label: str) -> None:
    if type(value) is not str or SHA256_RE.fullmatch(value) is None:
        _fail(label + " is not lowercase sha256 hex")


def _require_uuid(value: Any, label: str) -> None:
    if type(value) is not str or UUID_LOWER_RE.fullmatch(value) is None:
        _fail(label + " is not a lowercase canonical UUID")


def _require_utc_time(value: Any, label: str) -> None:
    if type(value) is not str or RFC3339_Z_RE.fullmatch(value) is None:
        _fail(label + " is not fixed UTC RFC3339 seconds format")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise G2CrossStructureError(label + " is not a valid UTC timestamp") from exc


def _time_value(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _object_from_pairs(pairs: list[tuple[str, Any]], label: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise G2CrossStructureError(label + " contains a duplicate JSON object key")
        result[key] = value
    return result


def _parse_int(value: str) -> int:
    digits = value[1:] if value.startswith("-") else value
    if len(digits) > len(str(SAFE_INTEGER_MAX)):
        raise G2CrossStructureError("strict JSON integer is outside the safe integer range")
    parsed = int(value)
    if not SAFE_INTEGER_MIN <= parsed <= SAFE_INTEGER_MAX:
        raise G2CrossStructureError("strict JSON integer is outside the safe integer range")
    return parsed


def _reject_float(_value: str) -> None:
    raise G2CrossStructureError("strict JSON float or exponent number rejected")


def _reject_constant(_value: str) -> None:
    raise G2CrossStructureError("strict JSON non-JSON constant rejected")


def parse_strict_json_bytes(data: bytes | bytearray, label: str) -> Any:
    """Parse repository evidence JSON strictly without requiring canonical whitespace.

    Duplicate object keys, non-standard numbers, unsafe integers, invalid UTF-8,
    and non-JSON constants are rejected.  Unlike wire envelopes, stored evidence
    files may use ordinary whitespace; canonicalization is applied for digests.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise G2CrossStructureError(label + " strict JSON input must be bytes")
    try:
        text = bytes(data).decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise G2CrossStructureError(label + " is not valid UTF-8") from exc
    try:
        value = json.loads(
            text,
            object_pairs_hook=lambda pairs: _object_from_pairs(pairs, label),
            parse_int=_parse_int,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
        )
    except G2CrossStructureError:
        raise
    except (ValueError, RecursionError) as exc:
        raise G2CrossStructureError(label + " is invalid JSON") from exc
    try:
        validate_json_value(value)
    except Exception as exc:
        raise G2CrossStructureError(label + " is not valid canonical JSON data") from exc
    return value


def scope_manifest_digest(manifest: Mapping[str, Any]) -> str:
    return domain_digest_value_g2(SCOPE_DOMAIN_V1, manifest)


def cross_coverage_document_digest(document: Mapping[str, Any]) -> str:
    return domain_digest_g2(CROSS_COVERAGE_DOMAIN_V1, document, "document_digest")


def cross_terminal_digest(gate: str, mode: str, profile: str, line: str) -> str:
    for value, label in ((gate, "terminal gate"), (mode, "terminal mode"), (profile, "terminal profile"), (line, "terminal line")):
        _require_str(value, label)
    if "\n" in line or "\r" in line:
        _fail("terminal line must not contain a newline")
    return domain_digest_value_g2(CROSS_TERMINAL_DOMAIN_V1, {
        "gate": gate,
        "mode": mode,
        "profile": profile,
        "line": line,
    })


def _validate_source_ref(value: Any, label: str) -> None:
    _require_str(value, label)
    if SOURCE_REF_RE.fullmatch(value) is None:
        _fail(label + " is not a repository-relative path plus line locator")
    path = value.split("#", 1)[0]
    if any(part in {"", ".", ".."} for part in path.split("/")):
        _fail(label + " escapes the repository")


def validate_scope_manifest(
    manifest: Any,
    matrix_rows: MatrixRowSetG2,
    *,
    expected_scope_manifest_digest: str = EXPECTED_SCOPE_MANIFEST_DIGEST,
) -> None:
    """Validate the complete M1.1 scope manifest against the canonical matrix.

    The shape is validated before the pinned content digest.  Consequently an
    attacker cannot use a schema-valid but materially different manifest merely
    by recomputing its outer digest.
    """
    if type(matrix_rows) is not MatrixRowSetG2:
        _fail("canonical matrix rows must be a MatrixRowSetG2")
    _require_exact_keys(manifest, SCOPE_KEYS, "G2 scope manifest")
    if manifest["schema_id"] != SCHEMA_ID_SCOPE_V1:
        _fail("G2 scope manifest schema_id mismatch")
    if type(manifest["v"]) is not int or manifest["v"] != 1:
        _fail("G2 scope manifest v is not integer 1")
    _require_sha256(manifest["matrix_row_set_digest"], "G2 scope manifest matrix_row_set_digest")
    matrix_digest = matrix_row_set_digest_g2(matrix_rows.rows)
    if manifest["matrix_row_set_digest"] != matrix_digest or matrix_digest != EXPECTED_MATRIX_DIGEST:
        _fail("G2 scope manifest matrix row-set digest mismatch")

    rows = manifest["rows"]
    if type(rows) is not list:
        _fail("G2 scope manifest rows is not an array")
    canonical_ids = [row.row_id for row in matrix_rows.rows]
    if len(rows) != len(canonical_ids):
        _fail("G2 scope manifest row count differs from canonical matrix")
    if [row.get("row_id") if type(row) is dict else None for row in rows] != canonical_ids:
        _fail("G2 scope manifest row order differs from canonical matrix")

    all_claim_ids: list[str] = []
    all_condition_ids: list[str] = []
    all_binding_tuples: list[tuple[str, str, str, str]] = []
    for position, (row, matrix_row) in enumerate(zip(rows, matrix_rows.rows)):
        label = f"G2 scope row {matrix_row.row_id}"
        _require_exact_keys(row, SCOPE_ROW_KEYS, label)
        if row["row_id"] != matrix_row.row_id:
            _fail(label + " row_id mismatch")
        _require_str(row["scope"], label + " scope")
        _require_str(row["requirement"], label + " requirement")
        if row["scope"] not in SCOPE_VALUES:
            _fail(label + " scope is outside the closed set")
        if row["requirement"] not in REQUIREMENT_VALUES:
            _fail(label + " requirement is outside the closed set")
        scope_requirement = (row["scope"], row["requirement"])
        if scope_requirement not in {
            ("core", "required"), ("integration", "re_owned"), ("integration", "deferred"), ("non_claim", "non_claim"),
        }:
            _fail(label + " has an invalid scope/requirement combination")
        if row["scope"] == "non_claim" and row["row_id"] not in NON_CLAIM_ROW_IDS:
            _fail(label + " is not one of the original seven non-claim rows")
        if row["row_id"] in NON_CLAIM_ROW_IDS and row["scope"] != "non_claim":
            _fail(label + " original non-claim row changed scope")

        owner = row["owner"]
        if type(owner) is not list or not owner:
            _fail(label + " owner is not a non-empty array")
        for owner_index, item in enumerate(owner):
            _require_str(item, f"{label} owner[{owner_index}]")
            if OWNER_LABEL_RE.fullmatch(item) is None or item not in CONTROLLED_OWNER_LABELS:
                _fail(f"{label} owner[{owner_index}] is not a controlled owner label")

        if len(owner) != len(set(owner)):
            _fail(label + " owner labels are not unique")

        source_ref = row["source_ref"]
        if type(source_ref) is not list or not source_ref:
            _fail(label + " source_ref is not a non-empty array")
        for source_index, item in enumerate(source_ref):
            _validate_source_ref(item, f"{label} source_ref[{source_index}]")
        if len(source_ref) != len(set(source_ref)):
            _fail(label + " source_ref entries are not unique")
        if not any(item.startswith(MATRIX_PATH_G2 + "#L") for item in source_ref):
            _fail(label + " source_ref does not cite the canonical matrix row")

        claims = row["claims"]
        bindings = row["evidence_bindings"]
        residuals = row["remaining_conditions"]
        if type(claims) is not list or not claims:
            _fail(label + " claims is not a non-empty array")
        if type(bindings) is not list or type(residuals) is not list:
            _fail(label + " evidence bindings/residuals are not arrays")

        claim_ids: list[str] = []
        for claim_index, claim in enumerate(claims):
            claim_label = f"{label} claims[{claim_index}]"
            _require_exact_keys(claim, CLAIM_KEYS, claim_label)
            _require_str(claim["claim_id"], claim_label + " claim_id")
            _require_str(claim["criterion"], claim_label + " criterion")
            if len(claim["criterion"]) < 20:
                _fail(claim_label + " criterion is empty or too vague")
            claim_ids.append(claim["claim_id"])
        if len(claim_ids) != len(set(claim_ids)):
            _fail(label + " duplicate claim_id")
        claim_id_set = set(claim_ids)

        row_binding_tuples: set[tuple[str, str, str, str]] = set()
        for binding_index, binding in enumerate(bindings):
            binding_label = f"{label} evidence_bindings[{binding_index}]"
            _require_exact_keys(binding, BINDING_KEYS, binding_label)
            _require_str(binding["claim_id"], binding_label + " claim_id")
            if binding["claim_id"] not in claim_id_set:
                _fail(binding_label + " references a claim absent from the same row")
            _require_str(binding["gate"], binding_label + " gate")
            _require_str(binding["mode"], binding_label + " mode")
            _require_str(binding["lane"], binding_label + " lane")
            if binding["gate"] not in GATE_VALUES:
                _fail(binding_label + " gate is outside the closed set")
            if binding["mode"] not in MODE_VALUES:
                _fail(binding_label + " mode is outside the closed set")
            expected_mode = "base" if binding["gate"].startswith("base") else "live"
            if binding["mode"] != expected_mode:
                _fail(binding_label + " mode does not match its gate family")
            if binding["gate"] not in ALLOWED_GATES_BY_ROW.get(row["row_id"], frozenset()):
                _fail(binding_label + " gate is not authorized for this row")
            if binding["lane"] not in FIXED_LANES_BY_GATE[binding["gate"]]:
                _fail(binding_label + " lane is outside the fixed implementation allowlist")
            relation = (binding["claim_id"], binding["gate"], binding["mode"], binding["lane"])
            if relation in row_binding_tuples:
                _fail(binding_label + " duplicates a binding relation")
            row_binding_tuples.add(relation)
            all_binding_tuples.append(relation)

        for condition_index, condition in enumerate(residuals):
            condition_label = f"{label} remaining_conditions[{condition_index}]"
            _require_exact_keys(condition, CONDITION_KEYS, condition_label)
            _require_str(condition["condition_id"], condition_label + " condition_id")
            _require_str(condition["claim_id"], condition_label + " claim_id")
            if condition["claim_id"] not in claim_id_set:
                _fail(condition_label + " references a claim absent from the same row")
            _require_str(condition["criterion"], condition_label + " criterion")
            if len(condition["criterion"]) < 20:
                _fail(condition_label + " criterion is empty or too vague")
            all_condition_ids.append(condition["condition_id"])

        if row["scope"] == "non_claim":
            if len(claims) != 1 or bindings or residuals:
                _fail(label + " non-claim rows must have one explanatory claim and no bindings/residuals")
        elif not bindings and not residuals:
            _fail(label + " executable row without evidence must retain concrete residuals")

        all_claim_ids.extend(claim_ids)

    if len(all_claim_ids) != len(set(all_claim_ids)):
        _fail("G2 scope manifest contains a duplicate global claim_id")
    if len(all_condition_ids) != len(set(all_condition_ids)):
        _fail("G2 scope manifest contains a duplicate global condition_id")
    if len(all_binding_tuples) != len(set(all_binding_tuples)):
        _fail("G2 scope manifest contains a duplicate global binding relation")

    _require_sha256(expected_scope_manifest_digest, "expected scope manifest digest")
    actual_scope_digest = scope_manifest_digest(manifest)
    if actual_scope_digest != expected_scope_manifest_digest:
        _fail("G2 scope manifest content digest differs from the reviewed pinned digest")


def parse_scope_manifest_bytes(
    data: bytes | bytearray,
    matrix_rows: MatrixRowSetG2,
    *,
    expected_scope_manifest_digest: str = EXPECTED_SCOPE_MANIFEST_DIGEST,
) -> Mapping[str, Any]:
    manifest = parse_strict_json_bytes(data, "G2 scope manifest")
    validate_scope_manifest(manifest, matrix_rows, expected_scope_manifest_digest=expected_scope_manifest_digest)
    return manifest


def classify_supplemental_gate_output(gate: str, exit_code: int, output: str) -> SupplementalTerminalObservation:
    """Classify one captured supplemental-gate output without retaining raw output.

    The classifier accepts exactly the frozen final non-empty success line for the
    selected gate.  Any failure/not_run terminal, repeated or conflicting success
    terminal, trailing output, wrong count/name/live marker, or nonzero exit is a
    contract failure.
    """
    if type(gate) is not str or gate not in SUPPLEMENTAL_SPEC_BY_GATE:
        raise G2CrossStructureError("unknown supplemental gate")
    spec = SUPPLEMENTAL_SPEC_BY_GATE[gate]
    if type(exit_code) is not int:
        raise G2CrossStructureError("supplemental gate exit_code is not int")
    if type(output) is not str:
        raise G2CrossStructureError("supplemental gate output is not text")
    if any(0xD800 <= ord(char) <= 0xDFFF for char in output):
        raise G2CrossStructureError("supplemental gate output contains a lone surrogate")

    passed: list[str] = []
    failed: list[str] = []
    not_run: list[str] = []
    lines = output.split("\n")
    for line in lines:
        # Terminal contracts are whole-line LF-separated matches.  Leading/trailing
        # spaces and carriage returns are not ignored; the ordinary trailing LF is
        # represented only by the final empty item after split().
        if line.lstrip().startswith("[passed]"):
            passed.append(line)
        elif line.lstrip().startswith("[failed]"):
            failed.append(line)
        elif line.lstrip().startswith("[not_run]"):
            not_run.append(line)
    if failed:
        raise G2CrossStructureError("supplemental gate output contains a failed terminal")
    if not_run:
        raise G2CrossStructureError("supplemental gate output contains a not_run terminal")
    if len(passed) != 1:
        raise G2CrossStructureError("supplemental gate output does not contain exactly one passed terminal")
    final_nonempty = next((line for line in reversed(lines) if line.strip()), "")
    if final_nonempty != passed[0]:
        raise G2CrossStructureError("supplemental gate passed terminal is not the final non-empty line")
    if passed[0] != spec.terminal_line:
        raise G2CrossStructureError("supplemental gate passed terminal does not match the frozen success line")
    if exit_code != 0:
        raise G2CrossStructureError("supplemental gate passed terminal with nonzero exit")
    return SupplementalTerminalObservation(
        gate=spec.gate,
        mode=spec.mode,
        profile=spec.profile,
        cases=spec.cases,
        exit_code=exit_code,
        terminal_line=passed[0],
    )


def summarize_results(results: Sequence[str]) -> dict[str, int]:
    summary = {"pass": 0, "partial": 0, "not_run": 0, "not_applicable": 0}
    for result in results:
        if type(result) is not str or result not in MATRIX_RESULTS_G2:
            raise G2CrossDerivationError("row result is outside the closed matrix-result set")
        summary[result] += 1
    return summary


def completion_verdict(results: Sequence[str]) -> str:
    """Closed completion verdict: any non-pass executable row makes it incomplete."""
    for result in results:
        if type(result) is not str or result not in MATRIX_RESULTS_G2:
            raise G2CrossDerivationError("verdict input row result is outside the closed set")
        if result != "pass":
            return "incomplete"
    return "complete"


def _validate_source_facts(source: Any) -> None:
    if type(source) is not SourceFacts:
        raise G2CrossStructureError("trusted source facts have the wrong data type")
    if type(source.head) is not str or HEAD_RE.fullmatch(source.head) is None:
        raise G2CrossStructureError("trusted source head is not lowercase 40-hex git HEAD")
    for label, value in (
        ("head_tree_digest", source.head_tree_digest),
        ("tracked_source_digest", source.tracked_source_digest),
        ("binding_set_digest", source.binding_set_digest),
        ("candidate_source_digest", source.candidate_source_digest),
    ):
        _require_sha256(value, "trusted source " + label)
    if source.binding_set_digest != EXPECTED_BINDING_SET_DIGEST:
        raise G2CrossStructureError("trusted source binding set differs from the reviewed pinned digest")


def _validate_base_observation(base: Any, matrix_rows: MatrixRowSetG2) -> None:
    if type(base) is not BaseObservation:
        raise G2CrossStructureError("trusted base observation has the wrong data type")
    _require_uuid(base.run_id, "trusted base run_id")
    _require_sha256(base.receipt_digest, "trusted base receipt_digest")
    _require_sha256(base.coverage_digest, "trusted base coverage_digest")
    _require_sha256(base.gate_set_digest, "trusted base gate_set_digest")
    _require_bool_int_free_int(base.gate_count, "trusted base gate_count")
    _require_bool_int_free_int(base.case_count, "trusted base case_count")
    if base.gate_count != BASE_GATE_COUNT:
        raise G2CrossStructureError("trusted base gate_count is not the frozen eight-gate count")
    if base.case_count != BASE_CASE_COUNT:
        raise G2CrossStructureError("trusted base case_count is not the frozen 2585-case count")
    if type(base.coverage_verdict) is not str or base.coverage_verdict not in COVERAGE_VERDICTS_G2:
        raise G2CrossStructureError("trusted base coverage_verdict is outside the closed set")
    if base.coverage_verdict != BASE_COVERAGE_VERDICT:
        raise G2CrossStructureError("trusted base coverage_verdict is not the expected incomplete verdict")
    if type(base.row_results) is not dict:
        raise G2CrossStructureError("trusted base row_results is not an object")
    canonical_ids = [row.row_id for row in matrix_rows.rows]
    if list(base.row_results) != canonical_ids:
        raise G2CrossStructureError("trusted base row_results do not match canonical row order")
    for row_id, result in base.row_results.items():
        if type(result) is not str or result not in MATRIX_RESULTS_G2:
            raise G2CrossStructureError("trusted base row_results contains an invalid result for " + row_id)
    expected_results = derive_matrix_results_g2(matrix_rows, green_gate_results_g2(), receipt_ready=True)
    if tuple(base.row_results[row_id] for row_id in canonical_ids) != expected_results:
        raise G2CrossStructureError("trusted base row_results do not derive from the validated green base coverage")


def _validate_supplemental_fact(fact: Any, expected_spec: SupplementalGateSpec) -> None:
    if type(fact) is not SupplementalGateFact:
        raise G2CrossStructureError("trusted supplemental gate fact has the wrong data type")
    if fact.gate != expected_spec.gate:
        raise G2CrossStructureError("trusted supplemental gate order mismatch")
    if fact.mode != expected_spec.mode or fact.profile != expected_spec.profile:
        raise G2CrossStructureError("trusted supplemental gate mode/profile mismatch")
    _require_bool_int_free_int(fact.cases, "trusted supplemental gate cases")
    _require_bool_int_free_int(fact.exit_code, "trusted supplemental gate exit_code")
    if fact.cases != expected_spec.cases or fact.exit_code != 0:
        raise G2CrossStructureError("trusted supplemental gate cases/exit_code mismatch")
    if fact.terminal_line != expected_spec.terminal_line:
        raise G2CrossStructureError("trusted supplemental gate terminal line mismatch")
    if fact.entry_path != expected_spec.entry_path:
        raise G2CrossStructureError("trusted supplemental gate entry path mismatch")
    _require_sha256(fact.entry_sha256, "trusted supplemental gate entry_sha256")
    _require_sha256(fact.binding_set_digest, "trusted supplemental gate binding_set_digest")


def validate_trusted_input(trusted: Any) -> None:
    if type(trusted) is not TrustedCrossCoverageInput:
        raise G2CrossStructureError("trusted cross-coverage input has the wrong data type")
    if type(trusted.matrix_rows) is not MatrixRowSetG2:
        raise G2CrossStructureError("trusted matrix rows have the wrong data type")
    validate_scope_manifest(trusted.scope_manifest, trusted.matrix_rows)
    _require_uuid(trusted.run_id, "cross-coverage run_id")
    _require_utc_time(trusted.started_at, "cross-coverage started_at")
    _require_utc_time(trusted.finished_at, "cross-coverage finished_at")
    if _time_value(trusted.started_at) > _time_value(trusted.finished_at):
        raise G2CrossStructureError("cross-coverage started_at is after finished_at")
    _validate_source_facts(trusted.source)
    _validate_base_observation(trusted.base, trusted.matrix_rows)
    if type(trusted.supplemental_gates) not in {tuple, list}:
        raise G2CrossStructureError("trusted supplemental gates are not a sequence")
    if len(trusted.supplemental_gates) != len(SUPPLEMENTAL_GATE_SPECS):
        raise G2CrossStructureError("trusted supplemental gates do not contain exactly A/S/T")
    for fact, spec in zip(trusted.supplemental_gates, SUPPLEMENTAL_GATE_SPECS):
        _validate_supplemental_fact(fact, spec)
    binding_digests = {fact.binding_set_digest for fact in trusted.supplemental_gates}
    if binding_digests != {trusted.source.binding_set_digest}:
        raise G2CrossStructureError("supplemental source-binding digest does not match trusted source binding set")


def _binding_map_by_claim(row: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for binding in row["evidence_bindings"]:
        grouped.setdefault(binding["claim_id"], []).append(binding)
    return grouped


def derive_cross_coverage_rows(trusted: TrustedCrossCoverageInput) -> list[dict[str, Any]]:
    """Derive row results and references solely from trusted inputs.

    A missing witness for any manifest binding is a whole-run failure.  It is not
    degraded into a document with fewer evidence references.
    """
    validate_trusted_input(trusted)
    witness_by_gate = {"base_pair": trusted.base.receipt_digest}
    for gate in BASE_GATE_NAMES:
        witness_by_gate[gate] = trusted.base.gate_set_digest
    for fact in trusted.supplemental_gates:
        witness_by_gate[fact.gate] = fact.terminal_digest

    derived_rows: list[dict[str, Any]] = []
    for scope_row in trusted.scope_manifest["rows"]:
        row_id = scope_row["row_id"]
        base_result = trusted.base.row_results[row_id]
        bindings_by_claim = _binding_map_by_claim(scope_row)
        evidence_refs: list[dict[str, Any]] = []
        unmet_claim_ids: list[str] = []
        satisfied_claim_ids: list[str] = []

        for claim in scope_row["claims"]:
            claim_id = claim["claim_id"]
            bindings = bindings_by_claim.get(claim_id, [])
            if not bindings:
                if scope_row["scope"] != "non_claim":
                    unmet_claim_ids.append(claim_id)
                continue
            missing = [binding for binding in bindings if binding["gate"] not in witness_by_gate]
            if missing:
                lanes = ", ".join(binding["lane"] for binding in missing)
                raise G2CrossDerivationError(f"missing trusted witness for binding(s) on {row_id}/{claim_id}: {lanes}")
            satisfied_claim_ids.append(claim_id)
            for binding in bindings:
                evidence_refs.append({
                    "claim_id": claim_id,
                    "gate": binding["gate"],
                    "lane": binding["lane"],
                    "witness_digest": witness_by_gate[binding["gate"]],
                })

        remaining_condition_ids = [condition["condition_id"] for condition in scope_row["remaining_conditions"]]
        if scope_row["scope"] == "non_claim":
            assessed_result = "not_applicable"
            evidence_refs = []
            unmet_claim_ids = []
        else:
            all_claims_satisfied = not unmet_claim_ids
            has_support = bool(satisfied_claim_ids) or base_result in {"pass", "partial"}
            if base_result == "pass":
                if not satisfied_claim_ids or not all_claims_satisfied or remaining_condition_ids:
                    raise G2CrossDerivationError("scoped base pass lacks complete binding: " + row_id)
                assessed_result = "pass"
            elif has_support:
                assessed_result = "partial"
            else:
                assessed_result = "not_run"

        derived_rows.append({
            "row_id": row_id,
            "scope": scope_row["scope"],
            "owner": list(scope_row["owner"]),
            "requirement": scope_row["requirement"],
            "base_result": base_result,
            "assessed_result": assessed_result,
            "evidence_refs": evidence_refs,
            "unmet_claim_ids": unmet_claim_ids,
            "remaining_condition_ids": remaining_condition_ids,
        })
    return derived_rows


def derive_cross_coverage_document(trusted: TrustedCrossCoverageInput) -> dict[str, Any]:
    validate_trusted_input(trusted)
    rows = derive_cross_coverage_rows(trusted)
    base_summary = summarize_results([row["base_result"] for row in rows])
    assessed_summary = summarize_results([row["assessed_result"] for row in rows])
    core_results = [row["assessed_result"] for row in rows if row["scope"] == "core" and row["requirement"] == "required"]
    integrated_results = [
        row["assessed_result"]
        for row in rows
        if row["scope"] in {"core", "integration"} and row["requirement"] in {"required", "re_owned", "deferred"}
    ]
    document = {
        "schema_id": SCHEMA_ID_CROSS_COVERAGE_V1,
        "v": 1,
        "run_id": trusted.run_id,
        "started_at": trusted.started_at,
        "finished_at": trusted.finished_at,
        "source": trusted.source.document_entry(),
        "scope_manifest_digest": scope_manifest_digest(trusted.scope_manifest),
        "matrix_row_set_digest": matrix_row_set_digest_g2(trusted.matrix_rows.rows),
        "base": trusted.base.document_entry(),
        "supplemental_gates": [fact.document_entry() for fact in trusted.supplemental_gates],
        "rows": rows,
        "base_summary": base_summary,
        "assessed_summary": assessed_summary,
        "core_verdict": completion_verdict(core_results),
        "integrated_verdict": completion_verdict(integrated_results),
        "document_digest": "0" * 64,
    }
    document["document_digest"] = cross_coverage_document_digest(document)
    return document


def _validate_document_shape(document: Any, matrix_rows: MatrixRowSetG2, scope_manifest: Mapping[str, Any]) -> None:
    _require_exact_keys(document, DOCUMENT_KEYS, "G2 cross-coverage document")
    scan_forbidden_content_g2(document, "G2 cross-coverage document")
    if document["schema_id"] != SCHEMA_ID_CROSS_COVERAGE_V1:
        _fail("G2 cross-coverage schema_id mismatch")
    if type(document["v"]) is not int or document["v"] != 1:
        _fail("G2 cross-coverage v is not integer 1")
    _require_uuid(document["run_id"], "G2 cross-coverage run_id")
    _require_utc_time(document["started_at"], "G2 cross-coverage started_at")
    _require_utc_time(document["finished_at"], "G2 cross-coverage finished_at")
    if _time_value(document["started_at"]) > _time_value(document["finished_at"]):
        _fail("G2 cross-coverage started_at is after finished_at")

    _require_exact_keys(document["source"], SOURCE_KEYS, "G2 cross-coverage source")
    source = document["source"]
    if type(source["head"]) is not str or HEAD_RE.fullmatch(source["head"]) is None:
        _fail("G2 cross-coverage source head is not lowercase 40 hex")
    for key in ("head_tree_digest", "tracked_source_digest", "binding_set_digest", "candidate_source_digest"):
        _require_sha256(source[key], "G2 cross-coverage source " + key)

    _require_sha256(document["scope_manifest_digest"], "G2 cross-coverage scope_manifest_digest")
    _require_sha256(document["matrix_row_set_digest"], "G2 cross-coverage matrix_row_set_digest")
    if document["matrix_row_set_digest"] != matrix_row_set_digest_g2(matrix_rows.rows):
        _fail("G2 cross-coverage matrix row-set digest mismatch")
    if document["scope_manifest_digest"] != scope_manifest_digest(scope_manifest):
        _fail("G2 cross-coverage scope manifest digest mismatch")

    _require_exact_keys(document["base"], BASE_KEYS, "G2 cross-coverage base")
    base = document["base"]
    _require_uuid(base["run_id"], "G2 cross-coverage base run_id")
    _require_sha256(base["receipt_digest"], "G2 cross-coverage base receipt_digest")
    _require_sha256(base["coverage_digest"], "G2 cross-coverage base coverage_digest")
    _require_bool_int_free_int(base["gate_count"], "G2 cross-coverage base gate_count")
    _require_bool_int_free_int(base["case_count"], "G2 cross-coverage base case_count")
    if type(base["coverage_verdict"]) is not str or base["coverage_verdict"] not in COVERAGE_VERDICTS_G2:
        _fail("G2 cross-coverage base coverage_verdict is outside the closed set")
    if base["gate_count"] != BASE_GATE_COUNT or base["case_count"] != BASE_CASE_COUNT or base["coverage_verdict"] != BASE_COVERAGE_VERDICT:
        _fail("G2 cross-coverage base facts are not the fixed successful v1 base observation")

    supplemental = document["supplemental_gates"]
    if type(supplemental) is not list or len(supplemental) != len(SUPPLEMENTAL_GATE_SPECS):
        _fail("G2 cross-coverage supplemental_gates must contain exactly A/S/T")
    for index, (entry, spec) in enumerate(zip(supplemental, SUPPLEMENTAL_GATE_SPECS)):
        label = f"G2 cross-coverage supplemental_gates[{index}]"
        _require_exact_keys(entry, SUPPLEMENTAL_KEYS, label)
        for key in ("gate", "mode", "profile"):
            _require_str(entry[key], label + " " + key)
        if entry["gate"] != spec.gate or entry["mode"] != spec.mode or entry["profile"] != spec.profile:
            _fail(label + " gate/mode/profile is not the fixed A/S/T value")
        _require_bool_int_free_int(entry["cases"], label + " cases")
        _require_bool_int_free_int(entry["exit_code"], label + " exit_code")
        if entry["cases"] != spec.cases or entry["exit_code"] != 0:
            _fail(label + " cases/exit_code is not the fixed successful supplemental fact")
        _require_sha256(entry["terminal_digest"], label + " terminal_digest")
        _require_exact_keys(entry["source_binding"], SOURCE_BINDING_KEYS, label + " source_binding")
        binding = entry["source_binding"]
        _require_str(binding["entry_path"], label + " source_binding entry_path")
        if binding["entry_path"] != spec.entry_path:
            _fail(label + " source_binding entry_path mismatch")
        _require_sha256(binding["entry_sha256"], label + " source_binding entry_sha256")
        _require_sha256(binding["binding_set_digest"], label + " source_binding binding_set_digest")
        if binding["binding_set_digest"] != source["binding_set_digest"]:
            _fail(label + " source_binding binding_set_digest differs from document source binding set")

    rows = document["rows"]
    if type(rows) is not list or len(rows) != len(matrix_rows.rows):
        _fail("G2 cross-coverage rows do not match the canonical matrix row count")
    manifest_rows = {row["row_id"]: row for row in scope_manifest["rows"]}
    for index, (row, matrix_row) in enumerate(zip(rows, matrix_rows.rows)):
        label = f"G2 cross-coverage rows[{index}]"
        _require_exact_keys(row, DERIVED_ROW_KEYS, label)
        if row["row_id"] != matrix_row.row_id:
            _fail(label + " row order differs from canonical matrix")
        manifest_row = manifest_rows[row["row_id"]]
        _require_str(row["scope"], label + " scope")
        _require_str(row["requirement"], label + " requirement")
        if row["scope"] not in SCOPE_VALUES or row["requirement"] not in REQUIREMENT_VALUES:
            _fail(label + " scope/requirement is outside the closed set")
        if type(row["owner"]) is not list or not row["owner"] or any(type(item) is not str or not item for item in row["owner"]):
            _fail(label + " owner is not a non-empty string array")
        if row["scope"] != manifest_row["scope"] or row["requirement"] != manifest_row["requirement"] or row["owner"] != manifest_row["owner"]:
            _fail(label + " scope/owner/requirement differs from the scope manifest")
        for key in ("base_result", "assessed_result"):
            _require_str(row[key], label + " " + key)
            if row[key] not in MATRIX_RESULTS_G2:
                _fail(label + " " + key + " is outside the closed result set")
        if type(row["evidence_refs"]) is not list or type(row["unmet_claim_ids"]) is not list or type(row["remaining_condition_ids"]) is not list:
            _fail(label + " evidence_refs/unmet/remaining fields are not arrays")

        claim_ids = {claim["claim_id"] for claim in manifest_row["claims"]}
        condition_ids = {condition["condition_id"] for condition in manifest_row["remaining_conditions"]}
        binding_relations = {
            (binding["claim_id"], binding["gate"], binding["lane"])
            for binding in manifest_row["evidence_bindings"]
        }
        seen_refs: set[tuple[str, str, str]] = set()
        for ref_index, ref in enumerate(row["evidence_refs"]):
            ref_label = f"{label} evidence_refs[{ref_index}]"
            _require_exact_keys(ref, EVIDENCE_REF_KEYS, ref_label)
            for key in ("claim_id", "gate", "lane"):
                _require_str(ref[key], ref_label + " " + key)
            relation = (ref["claim_id"], ref["gate"], ref["lane"])
            if ref["claim_id"] not in claim_ids or relation not in binding_relations:
                _fail(ref_label + " does not match a same-row manifest binding")
            if relation in seen_refs:
                _fail(ref_label + " duplicates an evidence reference")
            seen_refs.add(relation)
            _require_sha256(ref["witness_digest"], ref_label + " witness_digest")
        for id_index, claim_id in enumerate(row["unmet_claim_ids"]):
            if type(claim_id) is not str or claim_id not in claim_ids:
                _fail(f"{label} unmet_claim_ids[{id_index}] is not a same-row claim")
        for id_index, condition_id in enumerate(row["remaining_condition_ids"]):
            if type(condition_id) is not str or condition_id not in condition_ids:
                _fail(f"{label} remaining_condition_ids[{id_index}] is not a same-row residual")
        if len(row["unmet_claim_ids"]) != len(set(row["unmet_claim_ids"])):
            _fail(label + " duplicate unmet claim id")
        if len(row["remaining_condition_ids"]) != len(set(row["remaining_condition_ids"])):
            _fail(label + " duplicate remaining condition id")
        if row["scope"] == "non_claim" and (row["evidence_refs"] or row["unmet_claim_ids"] or row["remaining_condition_ids"]):
            _fail(label + " non-claim row carries executable credit or residuals")

    for summary_key in ("base_summary", "assessed_summary"):
        summary = document[summary_key]
        _require_exact_keys(summary, SUMMARY_KEYS, "G2 cross-coverage " + summary_key)
        total = 0
        for key in ("pass", "partial", "not_run", "not_applicable"):
            _require_bool_int_free_int(summary[key], "G2 cross-coverage " + summary_key + " " + key)
            if summary[key] < 0:
                _fail("G2 cross-coverage summary count is negative")
            total += summary[key]
        if total != len(matrix_rows.rows):
            _fail("G2 cross-coverage summary total differs from canonical row count")
    for key in ("core_verdict", "integrated_verdict"):
        _require_str(document[key], "G2 cross-coverage " + key)
        if document[key] not in COVERAGE_VERDICTS_G2:
            _fail("G2 cross-coverage " + key + " is outside the closed set")
    _require_sha256(document["document_digest"], "G2 cross-coverage document_digest")
    if document["document_digest"] != cross_coverage_document_digest(document):
        _fail("G2 cross-coverage document digest does not recompute under the cross-coverage domain")


def _first_difference(expected: Any, actual: Any, path: str = "$") -> str | None:
    if type(expected) is not type(actual):
        return path
    if isinstance(expected, Mapping):
        if set(expected) != set(actual):
            return path
        for key in expected:
            difference = _first_difference(expected[key], actual[key], path + "." + key)
            if difference is not None:
                return difference
        return None
    if type(expected) is list:
        if len(expected) != len(actual):
            return path
        for index, (left, right) in enumerate(zip(expected, actual)):
            difference = _first_difference(left, right, f"{path}[{index}]")
            if difference is not None:
                return difference
        return None
    if expected != actual:
        return path
    return None


def validate_cross_coverage_document(document: Any, trusted: TrustedCrossCoverageInput) -> None:
    """Validate a candidate document by complete derivation and comparison."""
    validate_trusted_input(trusted)
    _validate_document_shape(document, trusted.matrix_rows, trusted.scope_manifest)
    expected = derive_cross_coverage_document(trusted)
    difference = _first_difference(expected, document)
    if difference is not None:
        raise G2CrossStructureError("G2 cross-coverage candidate differs from trusted derivation at " + difference)


def validate_cross_coverage_document_bytes(data: bytes | bytearray, trusted: TrustedCrossCoverageInput) -> Mapping[str, Any]:
    document = parse_strict_json_bytes(data, "G2 cross-coverage document")
    validate_cross_coverage_document(document, trusted)
    return document



# ---------------------------------------------------------------------------
# M1.3 live adapter primitives.  None of these run at module import time.

MAX_CAPTURE_BYTES = 8 * 1024 * 1024
BASE_TIMEOUT_SECONDS = 9000
SUPPLEMENTAL_TIMEOUT_SECONDS = 900
LOCAL_PREFLIGHT_TIMEOUT_SECONDS = 60
TOTAL_WALL_BUDGET_SECONDS = 12000
RECEIPT_DIR_RELATIVE = "v29/.scratch/receipts"
CROSS_STORAGE_RELATIVE = "v29/.scratch/g2-cross-coverage"
PYTHON_INTERNAL = ".venv/bin/python"
BASE_ACCEPT_ARGV = (PYTHON_INTERNAL, "-m", "v29.migrations", "accept", "--profile", "g2")

SOURCE_BINDING_DOMAIN_V1 = b"v29-g2-cross-source-binding-v1"
HEAD_TREE_DOMAIN_V1 = b"v29-g2-cross-head-tree-v1"
TRACKED_SOURCE_DOMAIN_V1 = b"v29-g2-cross-tracked-source-v1"
CANDIDATE_SOURCE_DOMAIN_V1 = b"v29-g2-cross-candidate-source-v1"

CANDIDATE_SOURCE_PATHS = (
    "docs/reviews/v29-g2-core-scope-v1.json",
    "v29/g2_cross_coverage.py",
    "v29/tests/test_g2_cross_coverage.py",
)
# Reviewed against the tracked source at 19eec4c (not the tree presented at run time).
# The migration's named artifacts cover the port generator and its legacy SQL;
# prefixes also cover registry/projection/native/runtime code and freeze inputs.
# The matrix is admitted semantically via EXPECTED_MATRIX_DIGEST, not by prose bytes.
SOURCE_EXACT_DEPENDENCIES = frozenset(G2_REQUIRED_ARTIFACT_PATHS) | {
    "pyproject.toml",
    "uv.lock",
    "tools/compose_schema_v2.py",
    "v29/__init__.py",
    "v29/cli.py",
    "v29/migrations.py",
    "v29/g2_evidence.py",
    "v29/correction_g1_default_acl.py",
    "v29/g1_vector_runner.py",
    "v29/environment_policy.py",
    "docs/reviews/v29-g0-reference-freeze.md",
    "docs/reviews/v29-g1-conformance.md",
    "v29/tests/cordis_b5_fixture.py",
    "v29/tests/test_agent_loop.py",
    "v29/tests/test_contracts.py",
    "v29/tests/test_forward_correction.py",
    "v29/tests/test_g1_vector_runner.py",
    "v29/tests/test_seam.py",
    "v29/tests/test_cordis_install.py",
    "v29/tests/test_cordis_b5_kernel.py",
    "v29/tests/test_cordis_pin.py",
    "v29/tests/test_cordis_inverse.py",
    "v29/tests/test_cordis_events.py",
    "v29/tests/test_cordis_debt.py",
    "v29/tests/test_cordis_concurrency.py",
    "v29/tests/test_cordis_operator.py",
    "v29/tests/test_cordis_role_audit.py",
    "v29/tests/test_cordis_slots.py",
    "v29/tests/test_terminal_barrier.py",
}
SOURCE_DEPENDENCY_PREFIXES = (
    "v29/",
    "tools/",
    "docs/designs/v29-g0/",
    "v24/cordis/sql/",
)
SOURCE_SUFFIXES = frozenset({".py", ".sql", ".json", ".toml", ".lock", ".rs"})
IMPORT_SUFFIXES = frozenset({".py", ".pyc", ".so", ".dylib", ".pth", ".pyd", ".zip"})
PROJECT_CONFIG_NAMES = frozenset({"uv.toml", ".python-version", ".python-versions", "pyvenv.cfg"})
# Known Cargo outputs from the protective regression, not Python import or
# registry inputs of the four cross-coverage commands. Exclude only from the
# ignored inventory; a tracked file there still changes the binding set.
IGNORED_CARGO_TARGETS = (
    "v29/exec/native/target",
    "v29/exec/native/v25-core/target",
    "v29/exec/native/v25-owner/target",
    "v29/exec/native/v25-process/target",
)

# Each accepted terminal is emitted after the pinned script's unconditional lanes:
# role audit main -> check_live / check_loader_insert_revoked / check_trigger_inventory
# (including explicit grants, role-login negative DML, and exact trigger inventory).
# Slots _run_live -> _live_slot_{003b,005,006,008,009,009b,011b,012b}:
# pin metadata comparisons, withdrawal, active contributions, named tools pins,
# replacement/P6, both seq sides, scope errors and owned advance, respectively.
# Barrier _live / its steer and debt lanes: stages, replay and event-child counts;
# generation and successor identity; fixture debt consumption, not production.
# Registry: role audit g2, slots g3, barrier test_agent_loop._open_world g4.


class G2CrossRunError(G2CrossCoverageError):
    """Public-stage/reason run failure; details are never process output."""

    def __init__(self, stage: str, reason: str, detail: str | None = None):
        self.stage = stage
        self.reason = reason
        self.detail = detail or ""
        super().__init__(stage + "/" + reason + ((": " + self.detail) if self.detail else ""))


STAGE_VALUES = frozenset({
    "preflight", "source", "environment", "storage_prepare", "base", "role_audit", "slots",
    "terminal_barrier", "stability", "derive", "storage_publish", "storage_verify",
})
REASON_VALUES = frozenset({
    "spawn_failure", "timeout", "interrupted", "output_limit", "output_decode", "output_contract",
    "postgresql_unavailable", "source_missing", "source_extra", "source_mismatch", "source_drift",
    "source_shadow", "symlink_denied", "path_type", "permission", "not_ignored", "duplicate_run_id",
    "base_output", "base_missing", "base_preexisting", "base_time_window", "base_pair", "base_mutated",
    "validator", "write_failed", "readback_mismatch", "publish_exists", "io_error", "process_cleanup", "rollback_failed",
})


def run_failure(stage: str, reason: str, detail: str | None = None) -> G2CrossRunError:
    if stage not in STAGE_VALUES or reason not in REASON_VALUES:
        raise ValueError("unknown public stage/reason")
    return G2CrossRunError(stage, reason, detail)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _domain_bytes_digest(domain: bytes, data: bytes) -> str:
    return hashlib.sha256(domain + b"\x00" + data).hexdigest()


def _frame_bytes(data: bytes) -> bytes:
    return len(data).to_bytes(8, "big") + data


def inventory_digest_bytes(records: Sequence[Mapping[str, Any]], domain: bytes) -> str:
    """Length-framed digest over canonical path/mode/type/size/content records."""
    material = bytearray()
    for record in sorted(records, key=lambda item: item["path"]):
        path = record["path"]
        if type(path) is not str or path.startswith("/") or "\\" in path:
            raise G2CrossStructureError("source inventory path is not canonical repository-relative")
        parts = PurePosixPath(path).parts
        if not parts or "/".join(parts) != path or ".." in parts:
            raise G2CrossStructureError("source inventory path is not normalized")
        for key in ("path", "type", "mode", "sha256"):
            value = record[key]
            if type(value) is not str:
                raise G2CrossStructureError("source inventory field is not text")
            if key == "sha256" and SHA256_RE.fullmatch(value) is None:
                raise G2CrossStructureError("source inventory content digest is invalid")
            material += _frame_bytes(key.encode("ascii"))
            material += _frame_bytes(value.encode("utf-8"))
        if type(record["size"]) is not int or record["size"] < 0:
            raise G2CrossStructureError("source inventory size is invalid")
        material += _frame_bytes(b"size")
        material += _frame_bytes(str(record["size"]).encode("ascii"))
    return _domain_bytes_digest(domain, bytes(material))


def select_source_dependency_paths(tracked_paths: Sequence[str]) -> tuple[str, ...]:
    """Reproducible dependency selector.

    Rules: include fixed exact roots plus tracked files under contracts/cordis/
    runtime/exec with source-bearing suffixes; exclude the three M1 candidate
    files (digested separately) and generated caches/scratch.  Any tracked file
    newly appearing under an included prefix is automatically part of the set,
    so silent dependency growth is detected rather than ignored.
    """
    paths = sorted(set(tracked_paths))
    selected: list[str] = []
    missing_exact: list[str] = []
    tracked_set = set(paths)
    for path in SOURCE_EXACT_DEPENDENCIES:
        if path in tracked_set:
            selected.append(path)
        else:
            missing_exact.append(path)
    if missing_exact:
        raise run_failure("source", "source_missing", ",".join(sorted(missing_exact)))
    for path in paths:
        if path in CANDIDATE_SOURCE_PATHS or path in selected:
            continue
        if path == MATRIX_PATH_G2:
            continue
        item = PurePosixPath(path)
        if any(path.startswith(prefix) for prefix in SOURCE_DEPENDENCY_PREFIXES) and item.suffix in SOURCE_SUFFIXES:
            selected.append(path)
        elif len(item.parts) == 1 and (item.suffix in IMPORT_SUFFIXES or item.name in PROJECT_CONFIG_NAMES):
            selected.append(path)
    return tuple(sorted(set(selected)))


def detect_import_shadow_paths(tracked_paths: Sequence[str], untracked_paths: Sequence[str]) -> tuple[str, ...]:
    """Detect untracked files that can shadow fixed-command imports or config.

    The three M1 candidate files are explicitly allowed to be untracked before
    the milestone commit.  Only real conflicts with tracked dependencies or the
    interpreter are rejected: same path, a colliding Python module name in an
    import-sensitive tree, a package __init__ inside a tracked directory, a
    root-level import/config file, non-cache bytecode, or executable extension
    loaders that precede .py files.  Unrelated untracked tests, validation
    packages/data and ordinary __pycache__ caches do not shadow imports.
    """
    tracked = set(tracked_paths)
    tracked_dirs = {PurePosixPath(path).parent for path in tracked}
    tracked_module_stems = {
        PurePosixPath(path).stem
        for path in tracked
        if path.endswith(".py") and PurePosixPath(path).name != "__init__.py"
    }
    binary_suffixes = IMPORT_SUFFIXES - {".py", ".pyc"}
    shadows = []
    for path in sorted(set(untracked_paths)):
        if path in CANDIDATE_SOURCE_PATHS or path.startswith("v29/.scratch/") or path.endswith("/"):
            continue
        item = PurePosixPath(path)
        # Ordinary __pycache__/*.pyc files are produced by the local interpreter
        # itself and cannot shadow an existing .py source in Python's import order.
        if "__pycache__" in item.parts and item.suffix == ".pyc":
            continue
        is_root = len(item.parts) == 1
        in_source_tree = path.startswith(SOURCE_DEPENDENCY_PREFIXES)
        if (
            path in tracked
            or (is_root and (item.suffix in IMPORT_SUFFIXES or item.name in PROJECT_CONFIG_NAMES))
            or (item.name in {"__init__.py", "__init__.pyc"} and (is_root or item.parent in tracked_dirs))
            or (in_source_tree and item.suffix == ".pyc")
            or ((is_root or in_source_tree) and item.suffix in binary_suffixes)
            or (
                in_source_tree
                and item.suffix == ".py"
                and (item.stem in tracked_module_stems or item.stem in sys.stdlib_module_names)
            )
        ):
            shadows.append(path)
    return tuple(shadows)


def head_tree_digest_from_raw(raw_ls_tree: bytes) -> str:
    return _domain_bytes_digest(HEAD_TREE_DOMAIN_V1, raw_ls_tree)


def _read_source_record(root: Path, relative: str, *, executable_input: bool) -> dict[str, Any]:
    if any(part in {"", ".", ".."} for part in relative.split("/")):
        raise run_failure("source", "path_type", relative)
    path = root / relative
    dir_fd = open_directory_nofollow(path.parent, stage="source")
    try:
        info = os.stat(path.name, dir_fd=dir_fd, follow_symlinks=False)
        if stat.S_ISLNK(info.st_mode):
            if executable_input:
                raise run_failure("source", "symlink_denied", relative)
            data = os.fsencode(os.readlink(path.name, dir_fd=dir_fd))
            kind, size, digest = "symlink", len(data), _sha256_bytes(data)
        elif stat.S_ISREG(info.st_mode):
            fd = _open_checked_regular(dir_fd, path.name, info, "source")
            with os.fdopen(fd, "rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                after = os.fstat(stream.fileno())
                if _file_signature(info) != _file_signature(after):
                    raise run_failure("source", "source_drift", relative)
            kind, size = "file", info.st_size
        else:
            raise run_failure("source", "path_type", relative)
        return {"path": relative, "type": kind, "mode": oct(stat.S_IMODE(info.st_mode)), "size": size, "sha256": digest}
    except FileNotFoundError as exc:
        raise run_failure("source", "source_missing", relative) from exc
    finally:
        os.close(dir_fd)


def tracked_source_digest_from_records(records: Sequence[Mapping[str, Any]]) -> str:
    return inventory_digest_bytes(records, TRACKED_SOURCE_DOMAIN_V1)


def binding_set_digest_from_records(records: Sequence[Mapping[str, Any]]) -> str:
    return inventory_digest_bytes(records, SOURCE_BINDING_DOMAIN_V1)


def candidate_source_digest_from_records(records: Sequence[Mapping[str, Any]]) -> str:
    return inventory_digest_bytes(records, CANDIDATE_SOURCE_DOMAIN_V1)


@dataclass(frozen=True)
class LocalCommandResult:
    argv: tuple[str, ...]
    exit_code: int
    output: bytes
    timed_out: bool = False
    output_limited: bool = False


def run_bounded_process(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    timeout_seconds: float,
    output_limit: int = MAX_CAPTURE_BYTES,
) -> LocalCommandResult:
    """Run one fixed-argv child with no shell, DEVNULL stdin, process-group cleanup,
    merged bounded output, and explicit timeout handling.
    """
    if type(argv) not in {tuple, list} or not argv or any(type(item) is not str or not item for item in argv):
        raise run_failure("preflight", "spawn_failure", "invalid argv")
    try:
        process = subprocess.Popen(
            list(argv), cwd=str(cwd), env=dict(env), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True, shell=False,
        )
    except OSError as exc:
        raise run_failure("preflight", "spawn_failure") from exc
    assert process.stdout is not None
    deadline = time.monotonic() + timeout_seconds
    output = bytearray()
    try:
        with selectors.DefaultSelector() as selector:
            fd = process.stdout.fileno()
            os.set_blocking(fd, False)
            selector.register(fd, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(argv, timeout_seconds)
                if not selector.select(remaining):
                    continue
                try:
                    chunk = os.read(fd, min(65536, output_limit + 1 - len(output)))
                except BlockingIOError:
                    continue
                if not chunk:
                    break
                output.extend(chunk)
                if len(output) > output_limit:
                    return LocalCommandResult(tuple(argv), -1, b"", output_limited=True)
        exit_code = process.wait(timeout=max(0, deadline - time.monotonic()))
        try:
            os.killpg(process.pid, 0)
        except ProcessLookupError:
            return LocalCommandResult(tuple(argv), exit_code, bytes(output))
        raise run_failure("preflight", "process_cleanup", "child process group remained after exit")
    except subprocess.TimeoutExpired:
        return LocalCommandResult(tuple(argv), -1, b"", timed_out=True)
    finally:
        try:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise run_failure("preflight", "process_cleanup") from exc
        finally:
            process.stdout.close()


def decode_captured_output(result: LocalCommandResult, stage: str) -> str:
    if result.timed_out:
        raise run_failure(stage, "timeout")
    if result.output_limited:
        raise run_failure(stage, "output_limit")
    try:
        return result.output.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise run_failure(stage, "output_decode") from exc



@dataclass(frozen=True)
class SourceSnapshot:
    head: str
    head_tree_digest: str
    tracked_source_digest: str
    binding_set_digest: str
    candidate_source_digest: str
    dependency_records: tuple[dict[str, Any], ...]
    tracked_paths: tuple[str, ...]
    untracked_shadows: tuple[str, ...]

    def facts(self) -> SourceFacts:
        return SourceFacts(
            self.head,
            self.head_tree_digest,
            self.tracked_source_digest,
            self.binding_set_digest,
            self.candidate_source_digest,
        )


def _nul_paths(raw: bytes) -> tuple[str, ...]:
    if not raw:
        return ()
    if not raw.endswith(b"\x00"):
        raise run_failure("source", "output_contract", "unterminated NUL path list")
    try:
        return tuple(item.decode("utf-8", errors="strict") for item in raw[:-1].split(b"\x00") if item)
    except UnicodeDecodeError as exc:
        raise run_failure("source", "output_decode") from exc


def _run_git_preflight(command_runner: Callable[[Sequence[str], int], LocalCommandResult], argv: Sequence[str]) -> LocalCommandResult:
    result = command_runner(argv, LOCAL_PREFLIGHT_TIMEOUT_SECONDS)
    if result.timed_out:
        raise run_failure("source", "timeout")
    if result.output_limited:
        raise run_failure("source", "output_limit")
    if result.exit_code != 0:
        raise run_failure("source", "output_contract", "git preflight failed")
    return result


def collect_source_snapshot(
    root: Path,
    command_runner: Callable[[Sequence[str], int], LocalCommandResult],
) -> SourceSnapshot:
    """Collect HEAD/tree/tracked/binding/candidate source facts.

    `command_runner` is injectable in tests.  The real runner uses the same
    bounded no-shell subprocess primitive and a scrubbed environment.
    """
    head_result = _run_git_preflight(command_runner, ("git", "rev-parse", "HEAD"))
    try:
        head = head_result.output.decode("ascii").strip()
    except UnicodeDecodeError as exc:
        raise run_failure("source", "output_decode") from exc
    if HEAD_RE.fullmatch(head) is None:
        raise run_failure("source", "output_contract", "bad HEAD")
    tree_raw = _run_git_preflight(command_runner, ("git", "ls-tree", "-r", "-t", "-z", "HEAD")).output
    tracked_raw = _run_git_preflight(command_runner, ("git", "ls-files", "-z")).output
    untracked_raw = _run_git_preflight(command_runner, ("git", "ls-files", "--others", "--exclude-standard", "-z")).output
    tracked_paths = _nul_paths(tracked_raw)
    ignored_raw = _run_git_preflight(command_runner, (
        "git", "ls-files", "--others", "--ignored", "--exclude-standard", "-z", "--", ".",
        ":(exclude)v29/.scratch", ":(exclude).venv",
        *(":(exclude)" + target for target in IGNORED_CARGO_TARGETS),
    )).output
    untracked_paths = _nul_paths(untracked_raw) + _nul_paths(ignored_raw)
    if len(set(tracked_paths)) != len(tracked_paths):
        raise run_failure("source", "source_mismatch", "duplicate index paths")
    shadows = detect_import_shadow_paths(tracked_paths, untracked_paths)
    if shadows:
        raise run_failure("source", "source_shadow", ",".join(shadows))
    dependency_paths = select_source_dependency_paths(tracked_paths)
    execution_paths = set(dependency_paths) | set(CANDIDATE_SOURCE_PATHS) | {MATRIX_PATH_G2}
    tracked_records = {
        path: _read_source_record(root, path, executable_input=path in execution_paths)
        for path in tracked_paths
    }
    dependency_records = tuple(tracked_records[path] for path in dependency_paths)
    candidate_records = [
        tracked_records[path] if path in tracked_records else _read_source_record(root, path, executable_input=True)
        for path in CANDIDATE_SOURCE_PATHS
    ]
    binding_digest = binding_set_digest_from_records(dependency_records)
    if binding_digest != EXPECTED_BINDING_SET_DIGEST:
        raise run_failure("source", "source_mismatch", "binding set digest")
    return SourceSnapshot(
        head=head,
        head_tree_digest=head_tree_digest_from_raw(tree_raw),
        tracked_source_digest=tracked_source_digest_from_records(tuple(tracked_records.values())),
        binding_set_digest=binding_digest,
        candidate_source_digest=candidate_source_digest_from_records(candidate_records),
        dependency_records=dependency_records,
        tracked_paths=tracked_paths,
        untracked_shadows=shadows,
    )


def assert_source_snapshot_stable(before: SourceSnapshot, after: SourceSnapshot) -> None:
    fields = ("head", "head_tree_digest", "tracked_source_digest", "binding_set_digest", "candidate_source_digest")
    changed = [field for field in fields if getattr(before, field) != getattr(after, field)]
    if changed or before.dependency_records != after.dependency_records or before.tracked_paths != after.tracked_paths:
        raise run_failure("stability", "source_drift", ",".join(changed))


BASE_ACCEPT_RE = re.compile(
    r"^g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass started=(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)$"
)
BASE_EVIDENCE_RE = re.compile(
    r"^g2_evidence=pass run_id=([0-9a-f-]{36}) gates=8 cases=2585 receipt_digest=([0-9a-f]{64}) "
    r"coverage_digest=([0-9a-f]{64}) matrix_row_set_digest=([0-9a-f]{64})$"
)


@dataclass(frozen=True)
class BaseOutputObservation:
    started_at: str
    run_id: str
    receipt_digest: str
    coverage_digest: str
    matrix_row_set_digest: str


def parse_base_accept_output(output: str) -> BaseOutputObservation:
    if any(0xD800 <= ord(char) <= 0xDFFF for char in output):
        raise run_failure("base", "output_decode")
    lines = output.split("\n")
    if any(line.lstrip().startswith(("[failed]", "[not_run]")) or "static_preflight=fail" in line for line in lines):
        raise run_failure("base", "base_output")
    accepts = [line for line in lines if line.lstrip().startswith("g2_accept=")]
    evidences = [line for line in lines if line.lstrip().startswith("g2_evidence=")]
    if len(accepts) != 1 or len(evidences) != 1:
        raise run_failure("base", "base_output", "duplicate or missing state lines")
    nonempty = [line for line in lines if line.strip()]
    if len(nonempty) < 2 or nonempty[-2:] != [accepts[0], evidences[0]]:
        raise run_failure("base", "base_output", "state lines are not the final ordered pair")
    accept_match = BASE_ACCEPT_RE.fullmatch(accepts[0])
    evidence_match = BASE_EVIDENCE_RE.fullmatch(evidences[0])
    if accept_match is None or evidence_match is None:
        raise run_failure("base", "base_output", "state line contract mismatch")
    if UUID_LOWER_RE.fullmatch(evidence_match.group(1)) is None:
        raise run_failure("base", "base_output", "bad base UUID")
    return BaseOutputObservation(
        accept_match.group(1), evidence_match.group(1), evidence_match.group(2), evidence_match.group(3), evidence_match.group(4),
    )


def snapshot_receipt_names(dir_fd: int) -> frozenset[str]:
    # All names count, even dangling links and non-regular entries.
    return frozenset(os.listdir(dir_fd))


def base_pair_names(run_id: str) -> tuple[str, str]:
    if UUID_LOWER_RE.fullmatch(run_id) is None:
        raise run_failure("base", "base_output", "bad UUID")
    return run_id + "-receipt.json", run_id + "-coverage.json"


def _utc_datetime(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class ValidatedBasePair:
    observation: BaseOutputObservation
    receipt_bytes: bytes
    coverage_bytes: bytes
    receipt: Mapping[str, Any]
    coverage: Mapping[str, Any]
    row_results: dict[str, str]

    def base_observation(self) -> BaseObservation:
        return BaseObservation(
            run_id=self.observation.run_id,
            receipt_digest=self.observation.receipt_digest,
            coverage_digest=self.observation.coverage_digest,
            gate_count=len(self.receipt["gates"]),
            case_count=sum(gate["case_count"] for gate in self.receipt["gates"]),
            coverage_verdict=self.coverage["verdict"],
            row_results=dict(self.row_results),
            gate_set_digest=self.receipt["gate_set_digest"],
        )


def validate_base_pair_documents(
    *,
    observation: BaseOutputObservation,
    receipt_bytes: bytes,
    coverage_bytes: bytes,
    receipt: Mapping[str, Any],
    coverage: Mapping[str, Any],
    matrix_rows: MatrixRowSetG2,
    invocation_started_at: str,
    invocation_finished_at: str,
    validate_pair: Callable[[Mapping[str, Any], Mapping[str, Any]], None],
) -> ValidatedBasePair:
    """Validate same-run freshness and delegate full artifact semantics.

    The default real validator is receipt/coverage/pair validation against a
    context whose live inventory rows come from this very accept observation.
    Tests inject a deterministic validator.
    """
    if receipt.get("run_id") != observation.run_id or coverage.get("run_id") != observation.run_id:
        raise run_failure("base", "base_pair", "run_id mismatch")
    if receipt.get("receipt_digest") != observation.receipt_digest:
        raise run_failure("base", "base_pair", "receipt terminal digest mismatch")
    if coverage.get("coverage_digest") != observation.coverage_digest:
        raise run_failure("base", "base_pair", "coverage terminal digest mismatch")
    if coverage.get("receipt_digest") != receipt.get("receipt_digest"):
        raise run_failure("base", "base_pair", "coverage back-link mismatch")
    if not observation.matrix_row_set_digest == coverage.get("matrix_row_set_digest") == matrix_rows.digest:
        raise run_failure("base", "base_pair", "coverage matrix mismatch")
    for key in ("started_at", "finished_at", "command"):
        if receipt.get(key) != coverage.get(key):
            raise run_failure("base", "base_pair", key + " mismatch")
    if receipt.get("command") != list(G2_COMMAND):
        raise run_failure("base", "base_pair", "unexpected command")
    started = receipt.get("started_at")
    finished = receipt.get("finished_at")
    if type(started) is not str or type(finished) is not str or RFC3339_Z_RE.fullmatch(started) is None or RFC3339_Z_RE.fullmatch(finished) is None:
        raise run_failure("base", "base_time_window")
    try:
        in_window = _utc_datetime(invocation_started_at) <= _utc_datetime(started) <= _utc_datetime(finished) <= _utc_datetime(invocation_finished_at)
    except ValueError as exc:
        raise run_failure("base", "base_time_window") from exc
    if not in_window:
        raise run_failure("base", "base_time_window")
    if started != observation.started_at:
        raise run_failure("base", "base_time_window", "accept/receipt start mismatch")
    rows = coverage.get("rows")
    if type(rows) is not list or len(rows) != len(matrix_rows.rows):
        raise run_failure("base", "base_pair", "coverage rows missing")
    row_results: dict[str, str] = {}
    for matrix_row, coverage_row in zip(matrix_rows.rows, rows):
        if type(coverage_row) is not dict or coverage_row.get("row_id") != matrix_row.row_id or coverage_row.get("result") not in MATRIX_RESULTS_G2:
            raise run_failure("base", "base_pair", "coverage row mismatch")
        row_results[matrix_row.row_id] = coverage_row["result"]
    expected_results = derive_matrix_results_g2(matrix_rows, green_gate_results_g2(), receipt_ready=True)
    if tuple(row_results[row.row_id] for row in matrix_rows.rows) != expected_results:
        raise run_failure("base", "base_pair", "coverage rows do not derive from green base gates")
    try:
        validate_pair(receipt, coverage)
    except G2EvidenceError as exc:
        raise run_failure("base", "base_pair", "pair validator") from exc
    return ValidatedBasePair(observation, receipt_bytes, coverage_bytes, receipt, coverage, row_results)


def read_fresh_base_pair(
    receipt_dir: Path,
    pre_spawn_names: frozenset[str],
    observation: BaseOutputObservation,
) -> tuple[bytes, bytes]:
    receipt_name, coverage_name = base_pair_names(observation.run_id)
    if receipt_name in pre_spawn_names or coverage_name in pre_spawn_names:
        raise run_failure("base", "base_preexisting")
    dir_fd = open_private_cross_directory(receipt_dir, stage="base")
    try:
        return (_read_private_named(dir_fd, receipt_name, "base"), _read_private_named(dir_fd, coverage_name, "base"))
    except FileNotFoundError as exc:
        raise run_failure("base", "base_missing") from exc
    finally:
        os.close(dir_fd)


def validate_base_pair_bytes(
    receipt_bytes: bytes,
    coverage_bytes: bytes,
    observation: BaseOutputObservation,
    matrix_rows: MatrixRowSetG2,
    invocation_started_at: str,
    invocation_finished_at: str,
    validate_pair: Callable[[Mapping[str, Any], Mapping[str, Any]], None],
) -> ValidatedBasePair:
    try:
        receipt = parse_strict_json_bytes(receipt_bytes, "G2 receipt bytes")
        coverage = parse_strict_json_bytes(coverage_bytes, "G2 coverage bytes")
    except G2EvidenceError as exc:
        raise run_failure("base", "base_pair", "strict JSON") from exc
    if type(receipt) is not dict or type(coverage) is not dict:
        raise run_failure("base", "base_pair", "not objects")
    if canonical_json_bytes(receipt) != receipt_bytes or canonical_json_bytes(coverage) != coverage_bytes:
        raise run_failure("base", "base_pair", "noncanonical JSON")
    return validate_base_pair_documents(
        observation=observation,
        receipt_bytes=receipt_bytes,
        coverage_bytes=coverage_bytes,
        receipt=receipt,
        coverage=coverage,
        matrix_rows=matrix_rows,
        invocation_started_at=invocation_started_at,
        invocation_finished_at=invocation_finished_at,
        validate_pair=validate_pair,
    )



DIR_OPEN_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
FILE_NOFOLLOW_FLAGS = getattr(os, "O_NOFOLLOW", 0)


def _inode_signature(info: os.stat_result) -> tuple[int, int]:
    return (info.st_dev, info.st_ino)


def _file_signature(info: os.stat_result) -> tuple[int, ...]:
    return (*_inode_signature(info), info.st_mode, info.st_uid, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _open_checked_regular(dir_fd: int, name: str, info: os.stat_result, stage: str) -> int:
    if not stat.S_ISREG(info.st_mode):
        raise run_failure(stage, "path_type")
    fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | FILE_NOFOLLOW_FLAGS, dir_fd=dir_fd)
    try:
        if _file_signature(info) != _file_signature(os.fstat(fd)):
            raise run_failure(stage, "readback_mismatch")
        return fd
    except BaseException:
        os.close(fd)
        raise


def _read_private_named(dir_fd: int, name: str, stage: str) -> bytes:
    info = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode):
        raise run_failure(stage, "path_type")
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
        raise run_failure(stage, "permission")
    if info.st_size > MAX_CAPTURE_BYTES:
        raise run_failure(stage, "output_limit")
    fd = _open_checked_regular(dir_fd, name, info, stage)
    try:
        data = _read_fd_bytes(fd, info.st_size)
        if len(data) != info.st_size or _file_signature(info) != _file_signature(os.fstat(fd)):
            raise run_failure(stage, "readback_mismatch")
        return data
    finally:
        os.close(fd)


def open_directory_nofollow(path: Path, *, stage: str = "storage_prepare") -> int:
    """Open an absolute directory path component-by-component without symlink following."""
    absolute = Path(os.path.abspath(os.fspath(path)))
    fd = os.open(os.sep, DIR_OPEN_FLAGS)
    try:
        for part in absolute.parts[1:]:
            info = os.stat(part, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                raise run_failure(stage, "path_type", part)
            child = os.open(part, DIR_OPEN_FLAGS, dir_fd=fd)
            if _inode_signature(info) != _inode_signature(os.fstat(child)):
                os.close(child)
                raise run_failure(stage, "io_error", "directory inode changed")
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def open_private_cross_directory(path: Path, *, create: bool = False, stage: str = "storage_prepare") -> int:
    """Open the final evidence directory, optionally creating only that final component."""
    absolute = Path(os.path.abspath(os.fspath(path)))
    parent_fd = open_directory_nofollow(absolute.parent, stage=stage)
    try:
        name = absolute.name
        try:
            info = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            if not create:
                raise run_failure(stage, "source_missing", "evidence directory")
            try:
                os.mkdir(name, mode=0o700, dir_fd=parent_fd)
            except FileExistsError:
                pass
            info = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise run_failure(stage, "path_type", "evidence directory")
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise run_failure(stage, "permission", "evidence directory")
        child = os.open(name, DIR_OPEN_FLAGS, dir_fd=parent_fd)
        if _inode_signature(info) != _inode_signature(os.fstat(child)):
            os.close(child)
            raise run_failure(stage, "io_error", "directory inode changed")
        return child
    finally:
        os.close(parent_fd)


def cross_document_name(run_id: str) -> str:
    _require_uuid(run_id, "cross-coverage storage run_id")
    return run_id + "-cross-coverage.json"


def _write_all(fd: int, payload: bytes) -> None:
    offset = 0
    while offset < len(payload):
        written = os.write(fd, payload[offset:])
        if written <= 0:
            raise run_failure("storage_publish", "write_failed", "short write")
        offset += written


def _read_fd_bytes(fd: int, expected_size: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = os.read(fd, min(65536, expected_size + 1 - total))
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
        if total > expected_size:
            raise run_failure("storage_verify", "readback_mismatch", "file grew")
    return b"".join(chunks)


def write_cross_document_private(
    directory: Path,
    run_id: str,
    payload: bytes,
    validate_bytes: Callable[[bytes], None],
    *,
    create_directory: bool = True,
) -> dict[str, Any]:
    """Write, verify, and hard-link-publish one no-clobber private evidence file.

    Only the staging/final names created by this invocation may be unlinked on
    failure.  Existing final files are never removed or replaced.
    """
    if type(payload) is not bytes or not payload:
        raise run_failure("storage_publish", "write_failed", "empty payload")
    final_name = cross_document_name(run_id)
    dir_fd = open_private_cross_directory(directory, create=create_directory)
    staging_name = final_name + ".staging"
    staging_created = False
    final_created = False
    staging_fd = -1
    staging_stat: os.stat_result | None = None
    try:
        try:
            os.stat(final_name, dir_fd=dir_fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise run_failure("storage_publish", "duplicate_run_id")
        try:
            staging_fd = os.open(
                staging_name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | FILE_NOFOLLOW_FLAGS,
                0o600,
                dir_fd=dir_fd,
            )
            staging_created = True
        except FileExistsError as exc:
            raise run_failure("storage_publish", "publish_exists", "staging") from exc
        except OSError as exc:
            raise run_failure("storage_publish", "write_failed") from exc
        staging_stat = os.fstat(staging_fd)
        if not stat.S_ISREG(staging_stat.st_mode) or stat.S_IMODE(staging_stat.st_mode) != 0o600 or staging_stat.st_uid != os.getuid():
            raise run_failure("storage_publish", "permission", "staging file")
        _write_all(staging_fd, payload)
        os.fsync(staging_fd)

        def reread(name: str) -> tuple[bytes, os.stat_result]:
            info = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
            if _inode_signature(info) != _inode_signature(staging_stat):
                raise run_failure("storage_verify", "readback_mismatch", "file identity")
            data = _read_private_named(dir_fd, name, "storage_verify")
            if data != payload or _file_signature(info) != _file_signature(os.stat(name, dir_fd=dir_fd, follow_symlinks=False)):
                raise run_failure("storage_verify", "readback_mismatch", "file bytes or identity")
            return data, info

        validate_bytes(reread(staging_name)[0])
        assert_named_inode(dir_fd, staging_name, staging_stat)
        try:
            os.link(staging_name, final_name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd, follow_symlinks=False)
            final_created = True
        except FileExistsError as exc:
            raise run_failure("storage_publish", "publish_exists") from exc
        except OSError as exc:
            raise run_failure("storage_publish", "io_error") from exc
        assert_named_inode(dir_fd, staging_name, staging_stat)
        os.unlink(staging_name, dir_fd=dir_fd)
        staging_created = False
        final_bytes, final_info = reread(final_name)
        validate_bytes(final_bytes)
        if _file_signature(final_info) != _file_signature(os.stat(final_name, dir_fd=dir_fd, follow_symlinks=False)):
            raise run_failure("storage_verify", "readback_mismatch", "final file changed during validation")
        os.fsync(dir_fd)
        return {
            "name": final_name,
            "size": len(payload),
            "sha256": _sha256_bytes(payload),
            "inode": final_info.st_ino,
            "device": final_info.st_dev,
            "mode": stat.S_IMODE(final_info.st_mode),
        }
    except BaseException as exc:
        failed = False
        for created, name in ((final_created, final_name), (staging_created, staging_name)):
            if created:
                try:
                    assert_named_inode(dir_fd, name, staging_stat)
                    os.unlink(name, dir_fd=dir_fd)
                except FileNotFoundError:
                    pass
                except (OSError, G2CrossRunError):
                    failed = True
        if final_created or staging_created:
            try:
                os.fsync(dir_fd)
            except OSError:
                failed = True
        if failed:
            raise run_failure("storage_publish", "rollback_failed") from exc
        if isinstance(exc, OSError):
            raise run_failure("storage_publish", "io_error") from exc
        raise
    finally:
        if staging_fd >= 0:
            os.close(staging_fd)
        os.close(dir_fd)


def assert_named_inode(dir_fd: int, name: str, expected: os.stat_result | None) -> None:
    current = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    if expected is None or _inode_signature(current) != _inode_signature(expected):
        raise run_failure("storage_verify", "readback_mismatch", "unowned name")


def fixed_supplemental_argv(spec: SupplementalGateSpec) -> tuple[str, ...]:
    argv = [PYTHON_INTERNAL, spec.entry_path]
    if spec.gate in {"slots", "terminal_barrier"}:
        argv.append("--live")
    return tuple(argv)


@dataclass(frozen=True)
class CrossRunnerHooks:
    command_runner: Callable[[Sequence[str], float], LocalCommandResult]
    source_snapshotter: Callable[[], SourceSnapshot]
    pair_validator: Callable[[Mapping[str, Any], Mapping[str, Any]], None]
    storage_writer: Callable[[Path, str, bytes, Callable[[bytes], None]], Mapping[str, Any]] = write_cross_document_private
    storage_ignore_checker: Callable[[], bool] = lambda: False
    uuid_factory: Callable[[], str] = lambda: str(uuid_module.uuid4())
    clock: Callable[[], str] = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    monotonic: Callable[[], float] = time.monotonic


def _check_wall_budget(started_monotonic: float, monotonic: Callable[[], float], stage: str) -> None:
    if monotonic() - started_monotonic > TOTAL_WALL_BUDGET_SECONDS:
        raise run_failure(stage, "timeout", "total wall budget")


def _entry_sha256(snapshot: SourceSnapshot, entry_path: str) -> str:
    for record in snapshot.dependency_records:
        if record["path"] == entry_path:
            return record["sha256"]
    raise run_failure("source", "source_missing", entry_path)


def _postgresql_unavailable(stage: str, code: int, output: str) -> bool:
    if code != 2:
        return False
    lines = [line for line in output.split("\n") if line.strip()]
    if not lines:
        return False
    if stage == "base":
        statuses = [line for line in lines if line.lstrip().startswith(("g2_accept=", "g2_evidence="))]
        return statuses == [lines[-1]] and lines[-1] == "g2_accept=not_run reason=relocatable PostgreSQL 18 install is absent"
    terminals = [line for line in lines if line.lstrip().startswith(("[passed]", "[failed]", "[not_run]"))]
    return stage == "slots" and terminals == [lines[-1]] and re.fullmatch(
        r"\[not_run\] v29 g3s slots live; reason=postgresql_unavailable; cases=[0-9]+; vectors_pass=0", lines[-1]
    ) is not None


def _private_directory_identity(path: Path, *, create: bool = False) -> tuple[int, int]:
    fd = open_private_cross_directory(path, create=create)
    try:
        return _inode_signature(os.fstat(fd))
    finally:
        os.close(fd)


def execute_cross_coverage(
    *,
    matrix_rows: MatrixRowSetG2,
    scope_manifest: Mapping[str, Any],
    hooks: CrossRunnerHooks,
    storage_directory: Path,
    receipt_directory: Path,
    wall_started: float | None = None,
) -> tuple[str, dict[str, Any]]:
    """Execute the fixed serial cross-coverage workflow through injectable I/O hooks."""
    if wall_started is None:
        wall_started = hooks.monotonic()
    started_at = hooks.clock()
    initial_source = hooks.source_snapshotter()
    if initial_source.untracked_shadows:
        raise run_failure("source", "source_shadow")
    if not hooks.storage_ignore_checker():
        raise run_failure("storage_prepare", "not_ignored")
    run_id = hooks.uuid_factory()
    _require_uuid(run_id, "generated cross-coverage run_id")
    validate_scope_manifest(scope_manifest, matrix_rows)
    _validate_source_facts(initial_source.facts())
    for spec in SUPPLEMENTAL_GATE_SPECS:
        _require_sha256(_entry_sha256(initial_source, spec.entry_path), "source entry sha256")
    storage_identity = _private_directory_identity(storage_directory, create=True)
    store_fd = open_private_cross_directory(storage_directory)
    try:
        names = os.listdir(store_fd)
        final_name = cross_document_name(run_id)
        if final_name in names or final_name + ".staging" in names:
            raise run_failure("storage_prepare", "duplicate_run_id")
    finally:
        os.close(store_fd)
    base_fd = open_private_cross_directory(receipt_directory, create=True, stage="base")
    try:
        base_identity = _inode_signature(os.fstat(base_fd))
        pre_spawn_names = snapshot_receipt_names(base_fd)
    finally:
        os.close(base_fd)

    def run_gate(stage: str, argv: tuple[str, ...], limit: int) -> LocalCommandResult:
        _check_wall_budget(wall_started, hooks.monotonic, stage)
        remaining = TOTAL_WALL_BUDGET_SECONDS - (hooks.monotonic() - wall_started)
        try:
            result = hooks.command_runner(argv, min(limit, remaining))
        except G2CrossRunError as exc:
            raise run_failure(stage, exc.reason) from exc
        except KeyboardInterrupt as exc:
            raise run_failure(stage, "interrupted") from exc
        if result.argv != argv or type(result.exit_code) is not int:
            raise run_failure(stage, "output_contract", "unexpected child identity")
        return result

    invocation_started_at = hooks.clock()
    base_result = run_gate("base", BASE_ACCEPT_ARGV, BASE_TIMEOUT_SECONDS)
    base_output = decode_captured_output(base_result, "base")
    if base_result.exit_code != 0:
        if _postgresql_unavailable("base", base_result.exit_code, base_output):
            raise run_failure("base", "postgresql_unavailable")
        raise run_failure("base", "base_output", "nonzero base exit")
    base_observation = parse_base_accept_output(base_output)
    base_finished_at = hooks.clock()
    _check_wall_budget(wall_started, hooks.monotonic, "base")
    assert_source_snapshot_stable(initial_source, hooks.source_snapshotter())

    def read_base() -> tuple[bytes, bytes]:
        if _private_directory_identity(receipt_directory) != base_identity:
            raise run_failure("base", "base_mutated", "receipt directory changed")
        return read_fresh_base_pair(receipt_directory, pre_spawn_names, base_observation)

    receipt_bytes, coverage_bytes = read_base()
    receipt_hash_before = (_sha256_bytes(receipt_bytes), _sha256_bytes(coverage_bytes))
    pair = validate_base_pair_bytes(
        receipt_bytes,
        coverage_bytes,
        base_observation,
        matrix_rows,
        invocation_started_at,
        base_finished_at,
        hooks.pair_validator,
    )
    _check_wall_budget(wall_started, hooks.monotonic, "base")

    supplemental_facts: list[SupplementalGateFact] = []
    for spec in SUPPLEMENTAL_GATE_SPECS:
        result = run_gate(spec.gate, fixed_supplemental_argv(spec), SUPPLEMENTAL_TIMEOUT_SECONDS)
        output = decode_captured_output(result, spec.gate)
        if _postgresql_unavailable(spec.gate, result.exit_code, output):
            raise run_failure(spec.gate, "postgresql_unavailable")
        try:
            observed = classify_supplemental_gate_output(spec.gate, result.exit_code, output)
        except G2EvidenceError as exc:
            raise run_failure(spec.gate, "output_contract") from exc
        current_source = hooks.source_snapshotter()
        assert_source_snapshot_stable(initial_source, current_source)
        supplemental_facts.append(SupplementalGateFact(
            gate=spec.gate,
            mode=observed.mode,
            profile=observed.profile,
            cases=observed.cases,
            exit_code=observed.exit_code,
            terminal_line=observed.terminal_line,
            entry_path=spec.entry_path,
            entry_sha256=_entry_sha256(current_source, spec.entry_path),
            binding_set_digest=current_source.binding_set_digest,
        ))
        _check_wall_budget(wall_started, hooks.monotonic, spec.gate)

    def verify_base_unchanged() -> None:
        if tuple(map(_sha256_bytes, read_base())) != receipt_hash_before:
            raise run_failure("base", "base_mutated")

    verify_base_unchanged()
    final_source = hooks.source_snapshotter()
    assert_source_snapshot_stable(initial_source, final_source)
    finished_at = hooks.clock()
    trusted = TrustedCrossCoverageInput(
        matrix_rows=matrix_rows,
        scope_manifest=scope_manifest,
        run_id=run_id,
        started_at=started_at,
        finished_at=finished_at,
        source=final_source.facts(),
        base=pair.base_observation(),
        supplemental_gates=tuple(supplemental_facts),
    )
    try:
        document = derive_cross_coverage_document(trusted)
    except G2EvidenceError as exc:
        raise run_failure("derive", "validator") from exc
    payload = canonical_json_bytes(document)

    def validate_stored(data: bytes) -> None:
        try:
            validate_cross_coverage_document_bytes(data, trusted)
        except G2EvidenceError as exc:
            raise run_failure("storage_verify", "validator") from exc
        # Keep all final checks within the writer's rollback boundary.
        assert_source_snapshot_stable(initial_source, hooks.source_snapshotter())
        verify_base_unchanged()
        if _private_directory_identity(storage_directory) != storage_identity:
            raise run_failure("storage_verify", "readback_mismatch", "output directory changed")
        _check_wall_budget(wall_started, hooks.monotonic, "storage_verify")

    hooks.storage_writer(storage_directory, run_id, payload, validate_stored)
    success_line = format_cross_success_line(document)
    return success_line, document


def format_cross_success_line(document: Mapping[str, Any]) -> str:
    def partition(summary: Mapping[str, Any]) -> str:
        return "{pass}/{partial}/{not_run}/{not_applicable}".format(**summary)
    return (
        "g2_cross_coverage=pass run_id={run_id} base={base} assessed={assessed} "
        "core_verdict={core} integrated_verdict={integrated} scope_digest={scope} "
        "matrix_digest={matrix} document_digest={digest}"
    ).format(
        run_id=document["run_id"],
        base=partition(document["base_summary"]),
        assessed=partition(document["assessed_summary"]),
        core=document["core_verdict"],
        integrated=document["integrated_verdict"],
        scope=document["scope_manifest_digest"],
        matrix=document["matrix_row_set_digest"],
        digest=document["document_digest"],
    )



def load_real_static_context() -> Any:
    """Load independent static G2 facts without invoking the composer subprocess.

    The one live accept remains the only observer of function/ACL inventory.  This
    helper only re-reads the registry, guarded manifest and required artifacts
    from source; it does not run a composer or a second database probe.
    """
    import v29.g2_evidence as evidence
    import v29.migrations as migrations

    registry = migrations._load_step_registry(profile="g2")
    manifest = migrations._load_g2_guarded_ddl_manifest()
    migrations._validate_g2_guarded_step(registry.steps[7])
    matrix_row_set = evidence.parse_matrix_rows_g2((migrations.ROOT / evidence.MATRIX_PATH_G2).read_text(encoding="utf-8"))
    artifact_digests = migrations._g2_artifact_digests(evidence)
    generation = {
        "command": evidence.G2_GENERATION_COMMAND,
        "result": "pass",
        "schema_v2_sha256": artifact_digests["v29/cordis/schema_v2.sql"],
        "manifest_sha256": artifact_digests["v29/cordis/guarded_ddl_manifest.json"],
        "step_sha256": manifest["step_sha256"],
        "function_count": manifest.get("function_count"),
        "declared_function_count": len(manifest["functions"]),
        "stub_replacements": list(manifest.get("stub_replacements") or []),
    }
    if generation["function_count"] != evidence.G2_COMPOSED_FUNCTION_COUNT:
        raise run_failure("source", "source_mismatch", "composed function count")
    if generation["declared_function_count"] != evidence.G2_DECLARED_FUNCTION_COUNT:
        raise run_failure("source", "source_mismatch", "declared function count")
    if generation["stub_replacements"] != evidence.G2_STUB_REPLACEMENTS:
        raise run_failure("source", "source_mismatch", "stub replacement inventory")
    if generation["step_sha256"] != registry.steps[7].digest:
        raise run_failure("source", "source_mismatch", "guarded step digest")
    return migrations.G2StaticEvidenceContext(
        registry,
        manifest,
        matrix_row_set,
        migrations._g2_migration_steps(registry),
        generation,
        artifact_digests,
    )


def make_real_pair_validator(static_context: Any) -> Callable[[Mapping[str, Any], Mapping[str, Any]], None]:
    """Build the same-run pair validator without performing a second live inventory.

    Function/ACL inventory rows are read only from the validated in-memory pair
    produced by the one accept invocation.  Static migration/generation/artifact
    and matrix facts come from independent source-derived context.
    """
    import v29.g2_evidence as evidence

    full_generation_keys = frozenset(evidence.GENERATION_KEYS)
    digest_keys = tuple(sorted(evidence.EXPECTED_GENERATION_KEYS))
    try:
        source_generation = dict(static_context.generation)
    except Exception as exc:
        raise run_failure("source", "source_mismatch", "generation context") from exc
    if set(source_generation) != full_generation_keys:
        raise run_failure("source", "source_mismatch", "generation keys")

    # g2_evidence.EXPECTED_GENERATION_KEYS is the closed 3-digest projection of
    # the 8-key receipt generation.  Pass that projection into expected context
    # so validate_expected_context_g2 stays exact-key compatible, and bind the
    # full 8-key static generation identity explicitly below.
    generation_expected = {key: source_generation[key] for key in digest_keys}

    def validate_pair(receipt: Mapping[str, Any], coverage: Mapping[str, Any]) -> None:
        try:
            receipt_generation = receipt["generation"]
            if not isinstance(receipt_generation, Mapping) or set(receipt_generation) != full_generation_keys:
                raise run_failure("base", "base_pair", "receipt generation keys")
            if dict(receipt_generation) != source_generation:
                raise run_failure("base", "base_pair", "receipt generation mismatch")
            function_inventory = receipt["function_inventory"]
            acl_inventory = receipt["acl_inventory"]
            function_rows = function_inventory["rows"]
            acl_rows = acl_inventory["rows"]
            expected_context = evidence.build_expected_context_g2(
                migration_steps=static_context.migration_steps,
                generation=generation_expected,
                function_rows=function_rows,
                function_live_count=len(function_rows),
                acl_rows=acl_rows,
                artifact_digests=static_context.artifact_digests,
                matrix_row_set=static_context.matrix_row_set,
            )
            evidence.validate_receipt_coverage_consistency_g2(receipt, coverage, expected_context)
        except G2EvidenceError:
            raise
        except Exception as exc:
            raise run_failure("base", "base_pair", "real context construction") from exc

    return validate_pair


def public_failure_line(stage: str, reason: str, *, not_run: bool = False) -> str:
    state = "not_run" if not_run else "fail"
    return f"g2_cross_coverage={state} stage={stage} reason={reason}"


def main() -> int:
    """Run the fixed live cross-coverage workflow.

    No external evidence path, profile, gate list, or history run-id option is
    accepted.  This function is the only real-I/O entry point; module import is
    side-effect free.
    """
    wall_started = time.monotonic()
    root = Path(__file__).resolve().parents[1]
    try:
        if len(sys.argv) != 1:
            raise run_failure("preflight", "output_contract", "no arguments accepted")
        from v29.environment_policy import child_environment

        env, _proof = child_environment()

        if not os.path.samefile(sys.prefix, root / ".venv") or not os.access(root / PYTHON_INTERNAL, os.X_OK):
            raise run_failure("preflight", "source_mismatch", "local interpreter")

        def command_runner(argv: Sequence[str], timeout: float) -> LocalCommandResult:
            remaining = TOTAL_WALL_BUDGET_SECONDS - (time.monotonic() - wall_started)
            if remaining <= 0:
                raise run_failure("preflight", "timeout")
            return run_bounded_process(argv, cwd=root, env=env, timeout_seconds=min(timeout, remaining))

        def source_snapshotter() -> SourceSnapshot:
            deadline = time.monotonic() + LOCAL_PREFLIGHT_TIMEOUT_SECONDS

            def git_runner(argv: Sequence[str], timeout: int) -> LocalCommandResult:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise run_failure("source", "timeout")
                return command_runner(argv, min(timeout, remaining))

            source = collect_source_snapshot(root, git_runner)
            if time.monotonic() > deadline:
                raise run_failure("source", "timeout")
            return source

        def storage_ignore_checker() -> bool:
            result = command_runner(("git", "check-ignore", "-q", CROSS_STORAGE_RELATIVE), LOCAL_PREFLIGHT_TIMEOUT_SECONDS)
            return result.exit_code == 0

        admitted_source = source_snapshotter()
        # The unchanged, nested `uv run --frozen` calls require an already synced
        # local environment. This check is offline and cannot install or download.
        env_check = command_runner(("uv", "sync", "--check", "--frozen", "--offline", "--no-python-downloads"), LOCAL_PREFLIGHT_TIMEOUT_SECONDS)
        decode_captured_output(env_check, "environment")
        if env_check.exit_code != 0:
            raise run_failure("environment", "source_mismatch", "environment is not prepared")
        matrix_text = (root / MATRIX_PATH_G2).read_text(encoding="utf-8")
        matrix_rows = parse_matrix_rows_g2(matrix_text)
        scope_manifest = parse_scope_manifest_bytes((root / "docs/reviews/v29-g2-core-scope-v1.json").read_bytes(), matrix_rows)
        static_context = load_real_static_context()
        if not storage_ignore_checker():
            raise run_failure("storage_prepare", "not_ignored")
        _private_directory_identity((root / CROSS_STORAGE_RELATIVE).parent, create=True)

        def checked_snapshotter() -> SourceSnapshot:
            snapshot = source_snapshotter()
            assert_source_snapshot_stable(admitted_source, snapshot)
            return snapshot

        hooks = CrossRunnerHooks(
            command_runner=command_runner,
            source_snapshotter=checked_snapshotter,
            pair_validator=make_real_pair_validator(static_context),
            storage_ignore_checker=storage_ignore_checker,
        )
        line, _document = execute_cross_coverage(
            matrix_rows=matrix_rows,
            scope_manifest=scope_manifest,
            hooks=hooks,
            storage_directory=root / CROSS_STORAGE_RELATIVE,
            receipt_directory=root / RECEIPT_DIR_RELATIVE,
            wall_started=wall_started,
        )
        print(line)
        return 0
    except KeyboardInterrupt:
        print(public_failure_line("preflight", "interrupted"))
        return 130
    except G2CrossRunError as exc:
        not_run = exc.reason == "postgresql_unavailable"
        print(public_failure_line(exc.stage, exc.reason, not_run=not_run))
        return 2 if not_run else 130 if exc.reason == "interrupted" else 1
    except G2EvidenceError:
        print(public_failure_line("derive", "validator"))
        return 1
    except Exception:
        print(public_failure_line("preflight", "io_error"))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
