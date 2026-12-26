"""V29 G2 cross-coverage v2: pinned scope derivation and one-shot live runner.

Pure functions perform no I/O.  The CLI accepts no arguments, runs the fixed
serial plan order, consumes only its own new base pair, and publishes private
no-clobber evidence.  Public output contains only closed stages and digests.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
import time
import uuid as uuid_module
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from v29.contracts.envelope import canonical_json_bytes
from v29 import g2_cross_coverage as v1
from v29.g2_evidence import MatrixRowSetG2, matrix_row_set_digest_g2, parse_matrix_rows_g2, scan_forbidden_content_g2

SCHEMA_ID_SCOPE_V2 = "v29-g2-core-scope-v2"
SCHEMA_ID_CROSS_COVERAGE_V2 = "v29-g2-cross-coverage-v2"
SCHEMA_ID_SOURCE_BINDINGS_V2 = "v29-g2-source-bindings-v2"
SCOPE_DOMAIN_V2 = b"v29-g2-core-scope-v2"
CROSS_DOMAIN_V2 = b"v29-g2-cross-coverage-v2"
TERMINAL_DOMAIN_V2 = b"v29-g2-cross-terminal-v2"
EXPECTED_MATRIX_DIGEST = "d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487"
EXPECTED_SCOPE_DIGEST = "b360070a05ffe93a3e736ac6eace6f5a4d6f60f876f9ac2f1685e6676a0e0e4b"
EXPECTED_SOURCE_BINDINGS_DIGEST = "93de3e301ef06dde585ee5a933b4f7a5d8c0fb718881909cc0e98d4abf5f922d"
BASE_CASE_COUNT = 2585
CROSS_STORAGE_RELATIVE = "v29/.scratch/g2-cross-coverage-v2"
PYTHON_INTERNAL = ".venv/bin/python"
BASE_ACCEPT_ARGV = (PYTHON_INTERNAL, "-m", "v29.migrations", "accept", "--profile", "g2")
MAX_CAPTURE_BYTES = 8 * 1024 * 1024
BASE_TIMEOUT_SECONDS = 9000
SUPPLEMENTAL_TIMEOUT_SECONDS = 900
NEW_LIVE_TIMEOUT_SECONDS = 1800
LOCAL_PREFLIGHT_TIMEOUT_SECONDS = 60
TOTAL_WALL_BUDGET_SECONDS = 33000
SOURCE_BINDING_DOMAIN = b"v29-g2-cross-source-binding-v2"
CANDIDATE_DOMAIN = b"v29-g2-cross-candidate-source-v2"
SCOPE_PATH = "docs/reviews/v29-g2-core-scope-v2.json"
SOURCE_BINDINGS_PATH = "docs/reviews/v29-g2-source-bindings-v2.json"
CANDIDATE_SOURCE_PATHS = (SCOPE_PATH, "v29/g2_cross_coverage_v2.py", "v29/tests/test_g2_cross_coverage_v2.py")
M8_PATH = "v29/tests/test_g2_integrated_successor.py"
MATRIX_PATH = "docs/reviews/v29-g2-conformance-matrix.md"
SOURCE_SUFFIXES = frozenset({".py", ".sql", ".json", ".toml", ".lock", ".rs"})
SOURCE_PREFIXES = ("v29/", "tools/", "v24/cordis/sql/", "docs/designs/v29-g0/", "docs/designs/v29-g2-", "docs/plans/v29-g2-", "docs/plans/v29-m2-", "docs/plans/v29-m3-")
SOURCE_EXACT = frozenset({
    "pyproject.toml", "uv.lock", "docs/reviews/v29-g2-core-scope-v1.json",
    "docs/reviews/v29-g2-coverage-reaudit-2026-12-22.md", "v29/README.md",
})
IMPORT_SUFFIXES = frozenset({".py", ".pyc", ".so", ".dylib", ".pth", ".pyd", ".zip"})
CONFIG_NAMES = frozenset({"uv.toml", ".python-version", ".python-versions", "pyvenv.cfg"})
IGNORED_CARGO_TARGETS = ("v29/exec/native/target", "v29/exec/native/v25-core/target", "v29/exec/native/v25-owner/target", "v29/exec/native/v25-process/target")
NON_CLAIM_IDS = frozenset(f"G2-NC-{i:02d}" for i in range(1, 8))
SCOPE_KEYS = frozenset({"schema_id", "v", "matrix_row_set_digest", "v1_scope_digest", "m8_disposition", "claim_mappings", "rows"})
ROW_KEYS = frozenset({"row_id", "scope", "owner", "requirement", "claims", "evidence_bindings", "remaining_conditions", "source_ref"})
CLAIM_KEYS = frozenset({"claim_id", "criterion"})
BINDING_KEYS = frozenset({"claim_id", "gate", "mode", "lane"})
CONDITION_KEYS = frozenset({"condition_id", "claim_id", "criterion"})
MAPPING_KEYS = frozenset({"v1_claim_id", "v2_claim_id", "action", "basis"})
DOCUMENT_KEYS = frozenset({"schema_id", "v", "run_id", "started_at", "finished_at", "source", "scope_manifest_digest", "source_bindings_digest", "matrix_row_set_digest", "base", "gates", "rows", "base_summary", "assessed_summary", "core_verdict", "integrated_verdict", "document_digest"})
SOURCE_KEYS = frozenset({"head", "head_tree_digest", "tracked_source_digest", "working_tree_drift", "binding_set_digest", "candidate_source_digest", "implementation_sha256"})
BASE_KEYS = frozenset({"run_id", "receipt_digest", "coverage_digest", "gate_count", "case_count", "coverage_verdict"})
GATE_KEYS = frozenset({"gate", "mode", "profile", "cases", "exit_code", "terminal_digest", "lane_digest", "lanes", "source_binding"})
SOURCE_BINDING_KEYS = frozenset({"entry_path", "entry_sha256", "binding_set_digest"})
DERIVED_ROW_KEYS = frozenset({"row_id", "scope", "owner", "requirement", "base_result", "assessed_result", "evidence_refs", "unmet_claim_ids", "remaining_condition_ids"})
REF_KEYS = frozenset({"claim_id", "gate", "lane", "witness_digest"})
SUMMARY_KEYS = frozenset({"pass", "partial", "not_run", "not_applicable"})
RESULT_VALUES = frozenset({"pass", "partial", "not_run", "not_applicable"})
VERDICT_VALUES = frozenset({"closed", "incomplete"})
MODE_VALUES = frozenset({"base", "live", "static", "local"})
OWNER_VALUES = frozenset(v1.CONTROLLED_OWNER_LABELS)

EVENT_LANES = tuple(f"EV-{mode.upper()}-{vector}" for mode in ("emit", "parallel", "serial", "bail", "waterfall") for vector in ("CRASH-UNKNOWN", "BUSY-FOREIGN-STALE", "SETTLE-RACE", "REPLAY-RESTART"))
DEBT_LANES = tuple(f"DB-{kind.upper()}-STATE-{state.upper()}" for kind in ("dispatch", "execution", "inverse") for state in ("open", "reconciling", "resolved", "accepted_unknown")) + tuple(f"DB-{kind.upper()}-{aspect}" for kind in ("dispatch", "execution", "inverse") for aspect in ("PRODUCTION", "REPLAY", "ROLLBACK", "RESTART", "CONCURRENT-RESOLUTION"))
UPGRADE_LANES = tuple(f"U{i:02d}" for i in range(1, 19))
DRIVER_LANES = ("driver_v2.prepare_claim", "driver_v2.prepare_recovery", "driver_v2.finish_legacy", "driver_v2.boundary")
FIXED_LANES = {
    **v1.FIXED_LANES_BY_GATE,
    "m2_boundary": ("m2.boundary.rollback_commit_unknown",),
    "m2_command": ("m2.command.scoped_claims",),
    "m2_query": ("m2.query.scoped_claims",),
    "m2_session": ("m2.session.scoped_claims",),
    "m2_driver": ("m2.driver.scoped_claims",),
    "m3_scanner": ("scanner_driver.keyset_scan", "scanner_driver.deferred_zero_write"),
    "m3_driver": ("scanner_driver.dispose_recovery",),
    "m3_recovery": ("scanner_driver.dispose_recovery",),
    "settlement_projection": ("gc08.projection_authority",),
    "g2_driver_core_v2": DRIVER_LANES,
    "g2_upgrade_switch": UPGRADE_LANES,
    "g2_lifecycle_recovery": EVENT_LANES + DEBT_LANES,
    "g2_core_matrices": (),  # exact 87/12/3630 cell IDs come from the pinned vector manifest
}
ALLOWED_GATES_BY_ROW = {
    "G2-COMMAND-API": frozenset({"base.install", "base.kernel", "slots", "g2_core_matrices"}),
    "G2-PIN-COEFFECT": frozenset({"base.pin", "slots", "g2_core_matrices"}),
    "G2-INVERSE-TEARDOWN": frozenset({"base.inverse"}),
    "G2-EVENT-MODES": frozenset({"base.events", "terminal_barrier", "g2_lifecycle_recovery"}),
    "G2-LIFECYCLE-DEBT": frozenset({"base.kernel", "base.debt", "slots", "terminal_barrier", "g2_lifecycle_recovery"}),
    "G2-SCANNER-DRIVER": frozenset({"m3_scanner", "m3_driver", "m3_recovery", "g2_upgrade_switch"}),
    "G2-CONCURRENCY-BYPASS": frozenset({"base.concurrency", "role_audit", "g2_core_matrices"}),
    "G2-RECEIPT-COVERAGE": frozenset(v1.GATE_VALUES),
    "G2-PORT-PROTOCOLS": frozenset({"m2_boundary", "m2_command", "m2_query", "m2_driver", "m2_session", "settlement_projection", "g2_driver_core_v2"}),
    "G2-PARK-SUCCESSOR-READY": frozenset({"terminal_barrier"}),
    "G2-PARK-SUCCESSOR-CREATION": frozenset({"terminal_barrier"}),
}

@dataclass(frozen=True)
class GateSpec:
    gate: str
    mode: str
    profile: str
    entry_path: str
    terminal: str
    cases: int
    live: bool = True

GATE_SPECS = (
    GateSpec("role_audit", "live", "g2", "v29/tests/test_cordis_role_audit.py", "[passed] v29 g2 d-g2-16 authorization audit; cases=4565; parks=0 deviations=1", 4565, False),
    GateSpec("slots", "live", "g3", "v29/tests/test_cordis_slots.py", "[passed] v29 g3s slots live; cases=277; vectors_pass=0", 277),
    GateSpec("terminal_barrier", "live", "g4", "v29/tests/test_terminal_barrier.py", "[passed] v29 g4 terminal barrier; cases=43; live=true", 43),
    GateSpec("m2_boundary", "static", "g2", "v29/tests/test_m2_port_boundary.py", "[passed] v29 m2 port boundary checks; cases=445; live_cases=0; live=no", 445, False),
    GateSpec("m2_command", "live", "g2", "v29/tests/test_m2_command_port.py", "[passed] v29 m2 command port checks; cases=610; live_cases=266; live=yes", 610),
    GateSpec("m2_query", "live", "g2/g4", "v29/tests/test_m2_query_port.py", "[passed] v29 m2 query port checks; static_cases=603; live_cases=61; live=yes; cleanup_proof=true,true; exit_code=0", 61),
    GateSpec("m2_session", "live", "g4", "v29/tests/test_m2_session_port.py", "[passed] v29 m2 session port; mode=static+live; static_cases=357; live_cases=87", 444),
    GateSpec("m2_driver", "live", "g4v2/g4", "v29/tests/test_m2_driver_port.py", "PASS static_cases=258 live_cases=187 mode=live", 187),
    GateSpec("m3_scanner", "live", "g2", "v29/tests/test_m3_dispose_scanner.py", "[passed] v29 m3 dispose scanner checks; static_cases=224; live_cases=97; live=yes; cleanup_proof=true,true; exit_code=0", 97),
    GateSpec("m3_driver", "live", "g2", "v29/tests/test_m3_dispose_driver.py", "[passed] v29 m3 dispose driver checks; static_cases=187; live_cases=77; live=yes; cleanup_proof=true,true,true; exit_code=0", 77),
    GateSpec("m3_recovery", "live", "g2", "v29/tests/test_m3_dispose_recovery.py", "[passed] v29 m3 dispose recovery checks; static_cases=37; live_cases=296; live=yes; cleanup_proof=true,true,true,true; exit_code=0", 296),
    GateSpec("settlement_projection", "local", "gc08", "v29/tests/test_settlement_projection.py", "[passed] v29 settlement projection; cases=130", 130, False),
    GateSpec("g2_driver_core_v2", "live", "g4v2", "v29/tests/test_g2_driver_core_v2.py", "[passed] g2-driver-core-v2; live=yes; lanes=4; cleanup=pass", 45),
    GateSpec("g2_upgrade_switch", "live", "g2", "v29/tests/test_g2_upgrade_switch.py", "[passed] v29-g2-upgrade-switch; live=yes; lanes=18; cleanup=pass", 145),
    GateSpec("g2_lifecycle_recovery", "live", "g2", "v29/tests/test_g2_lifecycle_recovery.py", "[passed] g2-lifecycle-recovery; static_cases=50; live_cases=43785; live=yes; lanes=47; cleanup=pass", 43785),
    GateSpec("g2_core_matrices", "live", "g2", "v29/tests/test_g2_core_matrices.py", "[passed] g2-core-matrices; live=yes; lanes=3729; cleanup=pass", 4976),
)
SPEC_BY_GATE = {s.gate: s for s in GATE_SPECS}
GATE_ORDER = tuple(s.gate for s in GATE_SPECS)


def fixed_argv(spec: GateSpec) -> tuple[str, ...]:
    return (PYTHON_INTERNAL, spec.entry_path) + (("--live",) if spec.live else ())


def _fail(message: str) -> None:
    raise v1.G2CrossStructureError(message)


def _exact(value: Any, keys: frozenset[str], label: str) -> None:
    if type(value) is not dict:
        _fail(label + " must be an object")
    if set(value) != keys:
        _fail(label + " has missing or unknown keys")


def _str(value: Any, label: str) -> None:
    if type(value) is not str or not value:
        _fail(label + " must be a non-empty string")


def _int(value: Any, label: str) -> None:
    if type(value) is not int:
        _fail(label + " must be an integer")


def _sha(value: Any, label: str) -> None:
    if type(value) is not str or v1.SHA256_RE.fullmatch(value) is None:
        _fail(label + " must be lowercase sha256")


def scope_digest(scope: Mapping[str, Any]) -> str:
    return v1.domain_digest_value_g2(SCOPE_DOMAIN_V2, scope)


def document_digest(document: Mapping[str, Any]) -> str:
    return v1.domain_digest_g2(CROSS_DOMAIN_V2, document, "document_digest")


def terminal_digest(gate: str, mode: str, profile: str, line: str) -> str:
    return v1.domain_digest_value_g2(TERMINAL_DOMAIN_V2, {"gate": gate, "mode": mode, "profile": profile, "line": line})


def lanes_digest(lanes: Sequence[str]) -> str:
    for lane in lanes:
        _str(lane, "lane")
        if "\n" in lane or "\r" in lane:
            _fail("lane contains newline")
    return v1.domain_digest_value_g2(b"v29-g2-cross-lanes-v2", list(lanes))


def validate_scope(scope: Any, matrix: MatrixRowSetG2) -> None:
    _exact(scope, SCOPE_KEYS, "scope v2")
    if scope["schema_id"] != SCHEMA_ID_SCOPE_V2 or type(scope["v"]) is not int or scope["v"] != 2:
        _fail("scope schema/version mismatch")
    if scope["matrix_row_set_digest"] != EXPECTED_MATRIX_DIGEST or matrix.digest != EXPECTED_MATRIX_DIGEST:
        _fail("matrix row digest mismatch")
    _sha(scope["v1_scope_digest"], "v1 scope digest")
    if scope["m8_disposition"] != "deferred_uncommitted_red_files_excluded":
        _fail("M8 disposition must explicitly exclude uncommitted red files")
    mappings = scope["claim_mappings"]
    if type(mappings) is not list or not mappings:
        _fail("claim_mappings must be non-empty")
    for item in mappings:
        _exact(item, MAPPING_KEYS, "claim mapping")
        for key in MAPPING_KEYS:
            _str(item[key], "mapping " + key)
        if item["action"] not in {"retained", "refined", "explicitly_replaced"}:
            _fail("mapping action outside closed set")
        if item["action"] == "explicitly_replaced" and item["v1_claim_id"] != "port_protocols.driver_port":
            _fail("only Driver v1 claim may be explicitly replaced")
    rows = scope["rows"]
    if type(rows) is not list or [r.get("row_id") if type(r) is dict else None for r in rows] != [r.row_id for r in matrix.rows]:
        _fail("scope row order/count differs from normative matrix")
    claims_seen: set[str] = set()
    conditions_seen: set[str] = set()
    binding_seen: set[tuple[str, str, str]] = set()
    for row, matrix_row in zip(rows, matrix.rows):
        _exact(row, ROW_KEYS, row["row_id"])
        if row["row_id"] != matrix_row.row_id:
            _fail("row identity mismatch")
        if row["scope"] not in {"core", "integration", "non_claim"} or row["requirement"] not in {"required", "re_owned", "deferred", "non_claim"}:
            _fail("scope/requirement outside closed set")
        if (row["row_id"] in NON_CLAIM_IDS) != (row["scope"] == "non_claim"):
            _fail("non-claim membership changed")
        if type(row["owner"]) is not list or not row["owner"] or len(set(row["owner"])) != len(row["owner"]):
            _fail("owner must be a unique non-empty array")
        for owner in row["owner"]:
            if type(owner) is not str or owner not in OWNER_VALUES:
                _fail("uncontrolled owner")
        if type(row["source_ref"]) is not list or not row["source_ref"]:
            _fail("source_ref must be non-empty")
        for ref in row["source_ref"]:
            _str(ref, "source_ref")
            if v1.SOURCE_REF_RE.fullmatch(ref) is None or any(p in {"", ".", ".."} for p in ref.split("#", 1)[0].split("/")):
                _fail("invalid repository-relative source_ref")
        if type(row["claims"]) is not list or not row["claims"]:
            _fail("claims must be non-empty")
        claim_ids: set[str] = set()
        for claim in row["claims"]:
            _exact(claim, CLAIM_KEYS, "claim")
            _str(claim["claim_id"], "claim_id")
            _str(claim["criterion"], "criterion")
            if len(claim["criterion"]) < 20 or claim["claim_id"] in claims_seen:
                _fail("vague or duplicate claim")
            claim_ids.add(claim["claim_id"])
            claims_seen.add(claim["claim_id"])
        if type(row["evidence_bindings"]) is not list or type(row["remaining_conditions"]) is not list:
            _fail("bindings/conditions must be arrays")
        for binding in row["evidence_bindings"]:
            _exact(binding, BINDING_KEYS, "binding")
            if binding["claim_id"] not in claim_ids or binding["gate"] not in ALLOWED_GATES_BY_ROW.get(row["row_id"], frozenset()):
                _fail("cross-row or unauthorized binding")
            expected_mode = "base" if binding["gate"].startswith("base") else SPEC_BY_GATE[binding["gate"]].mode
            if binding["mode"] != expected_mode:
                _fail("binding mode mismatch")
            _str(binding["lane"], "binding lane")
            if FIXED_LANES.get(binding["gate"]) and binding["lane"] not in FIXED_LANES[binding["gate"]]:
                _fail("lane outside fixed implementation vocabulary")
            relation = (binding["claim_id"], binding["gate"], binding["lane"])
            if relation in binding_seen:
                _fail("duplicate binding relation")
            binding_seen.add(relation)
        for condition in row["remaining_conditions"]:
            _exact(condition, CONDITION_KEYS, "condition")
            if condition["claim_id"] not in claim_ids:
                _fail("condition references foreign claim")
            for key in ("condition_id", "criterion"):
                _str(condition[key], key)
            if condition["condition_id"] in conditions_seen:
                _fail("duplicate condition id")
            conditions_seen.add(condition["condition_id"])
        if row["scope"] == "non_claim" and (len(row["claims"]) != 1 or row["evidence_bindings"] or row["remaining_conditions"]):
            _fail("non-claim carries executable credit")
    mapped_v1 = {m["v1_claim_id"] for m in mappings}
    if not {c for r in rows for c in [x["claim_id"] for x in r["claims"]]} <= mapped_v1 | {m["v2_claim_id"] for m in mappings}:
        _fail("unmapped v2 claim")
    actual = scope_digest(scope)
    if actual != EXPECTED_SCOPE_DIGEST:
        _fail("scope content differs from reviewed pinned digest")


def expected_lanes_for_gate(scope: Mapping[str, Any], gate: str) -> tuple[str, ...]:
    return tuple(sorted({b["lane"] for row in scope["rows"] for b in row["evidence_bindings"] if b["gate"] == gate}))


def classify_gate_output(spec: GateSpec, exit_code: int, output: str, lanes: Sequence[str]) -> tuple[int, str]:
    if type(exit_code) is not int or type(output) is not str or any(0xD800 <= ord(c) <= 0xDFFF for c in output):
        _fail("invalid gate output types")
    if any("\r" in line for line in output.split("\n")):
        _fail("carriage return in terminal output")
    lines = output.split("\n")
    passed = [line for line in lines if line.lstrip().startswith(("[passed]", "PASS "))]
    if any(line.lstrip().startswith(("[failed]", "[not_run]")) for line in lines) or len(passed) != 1:
        _fail("gate must contain exactly one passed terminal and no failure terminal")
    if passed[0] != spec.terminal or [x for x in lines if x.strip()][-1] != spec.terminal or exit_code != 0:
        _fail("gate terminal/count/exit mismatch")
    lane_lines = [line for line in lines if line.startswith("[lane] ")]
    if any(" INCOMPLETE" in line for line in lane_lines):
        _fail("incomplete lane")
    if spec.gate in {"g2_driver_core_v2", "g2_upgrade_switch", "g2_lifecycle_recovery", "g2_core_matrices"}:
        def parse_lanes(candidate_lines: list[str]) -> list[str]:
            observed: list[str] = []
            for line in candidate_lines:
                match = re.fullmatch(r"\[lane\] (\S+) pass(?: .*)?", line)
                if match is None:
                    _fail("malformed typed lane marker")
                observed.append(match.group(1))
            if len(observed) != len(set(observed)) or set(observed) != set(lanes) or len(observed) != len(lanes):
                _fail("typed lane set differs from pinned bindings")
            return observed
        if spec.gate == "g2_upgrade_switch":
            static_evidence = [i for i, line in enumerate(lines) if line.startswith("[evidence] m5-upgrade-static ")]
            live_evidence = [i for i, line in enumerate(lines) if line.startswith("[evidence] m5-upgrade-live ")]
            if len(static_evidence) != 1 or len(live_evidence) != 1 or static_evidence[0] >= live_evidence[0]:
                _fail("upgrade gate lacks its ordered static/live evidence boundaries")
            boundary = static_evidence[0]
            parse_lanes([line for line in lines[:boundary] if line.startswith("[lane] ")])
            parse_lanes([line for line in lines[boundary + 1:live_evidence[0]] if line.startswith("[lane] ")])
        else:
            parse_lanes(lane_lines)
    return spec.cases, spec.terminal


@dataclass(frozen=True)
class GateFact:
    gate: str
    mode: str
    profile: str
    cases: int
    exit_code: int
    terminal_line: str
    lanes: tuple[str, ...]
    entry_path: str
    entry_sha256: str
    binding_set_digest: str

    @property
    def terminal_digest(self) -> str:
        return terminal_digest(self.gate, self.mode, self.profile, self.terminal_line)

    @property
    def lane_digest(self) -> str:
        return lanes_digest(self.lanes)

    def entry(self) -> dict[str, Any]:
        return {"gate": self.gate, "mode": self.mode, "profile": self.profile, "cases": self.cases, "exit_code": self.exit_code,
                "terminal_digest": self.terminal_digest, "lane_digest": self.lane_digest, "lanes": list(self.lanes),
                "source_binding": {"entry_path": self.entry_path, "entry_sha256": self.entry_sha256, "binding_set_digest": self.binding_set_digest}}


@dataclass(frozen=True)
class BaseFact:
    run_id: str
    receipt_digest: str
    coverage_digest: str
    gate_count: int
    case_count: int
    coverage_verdict: str
    row_results: Mapping[str, str]
    gate_set_digest: str

    def entry(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in ("run_id", "receipt_digest", "coverage_digest", "gate_count", "case_count", "coverage_verdict")}


@dataclass(frozen=True)
class TrustedInput:
    matrix: MatrixRowSetG2
    scope: Mapping[str, Any]
    run_id: str
    started_at: str
    finished_at: str
    source: Mapping[str, Any]
    base: BaseFact
    gates: Sequence[GateFact]


def _validate_base(base: BaseFact, matrix: MatrixRowSetG2) -> None:
    if type(base) is not BaseFact:
        _fail("base fact type")
    v1._require_uuid(base.run_id, "base run_id")
    for value, label in ((base.receipt_digest, "receipt"), (base.coverage_digest, "coverage"), (base.gate_set_digest, "gate set")):
        _sha(value, label)
    if base.gate_count != 8 or base.case_count != BASE_CASE_COUNT or base.coverage_verdict != "incomplete":
        _fail("base facts are not the frozen 8/2585/incomplete observation")
    expected = v1.derive_matrix_results_g2(matrix, v1.green_gate_results_g2(), receipt_ready=True)
    if type(base.row_results) is not dict or list(base.row_results) != [r.row_id for r in matrix.rows] or tuple(base.row_results.values()) != expected:
        _fail("base row results do not independently derive")


def validate_trusted(trusted: TrustedInput) -> None:
    if type(trusted) is not TrustedInput or type(trusted.matrix) is not MatrixRowSetG2:
        _fail("trusted input type")
    validate_scope(trusted.scope, trusted.matrix)
    v1._require_uuid(trusted.run_id, "run_id")
    v1._require_utc_time(trusted.started_at, "started_at")
    v1._require_utc_time(trusted.finished_at, "finished_at")
    if trusted.started_at > trusted.finished_at:
        _fail("time order")
    _exact(trusted.source, SOURCE_KEYS, "source facts")
    if type(trusted.source["head"]) is not str or v1.HEAD_RE.fullmatch(trusted.source["head"]) is None:
        _fail("source HEAD")
    for key in ("head_tree_digest", "tracked_source_digest", "binding_set_digest", "candidate_source_digest", "implementation_sha256"):
        _sha(trusted.source[key], key)
    if trusted.source["working_tree_drift"] != []:
        _fail("working tracked source drift")
    _validate_base(trusted.base, trusted.matrix)
    if type(trusted.gates) not in {tuple, list} or [g.gate for g in trusted.gates] != list(GATE_ORDER):
        _fail("gate order/count mismatch")
    for fact in trusted.gates:
        spec = SPEC_BY_GATE[fact.gate]
        if type(fact) is not GateFact or fact.mode != spec.mode or fact.profile != spec.profile or fact.cases != spec.cases or fact.exit_code != 0 or fact.terminal_line != spec.terminal or fact.entry_path != spec.entry_path:
            _fail("gate identity/count/terminal mismatch: " + fact.gate)
        _sha(fact.entry_sha256, "entry sha")
        _sha(fact.binding_set_digest, "gate binding digest")
        if fact.binding_set_digest != trusted.source["binding_set_digest"]:
            _fail("gate source binding differs")
        if type(fact.lanes) is not tuple or len(fact.lanes) != len(set(fact.lanes)) or fact.lanes != expected_lanes_for_gate(trusted.scope, fact.gate):
            _fail("gate lanes differ from pinned scope: " + fact.gate)


def derive_rows(trusted: TrustedInput) -> list[dict[str, Any]]:
    validate_trusted(trusted)
    gate_by_name = {g.gate: g for g in trusted.gates}
    result: list[dict[str, Any]] = []
    for row in trusted.scope["rows"]:
        satisfied: set[str] = set()
        refs: list[dict[str, Any]] = []
        unmet: list[str] = []
        for claim in row["claims"]:
            bindings = [b for b in row["evidence_bindings"] if b["claim_id"] == claim["claim_id"]]
            if bindings and all(binding["gate"].startswith("base") or binding["lane"] in gate_by_name[binding["gate"]].lanes for binding in bindings):
                satisfied.add(claim["claim_id"])
                for binding in bindings:
                    witness = trusted.base.receipt_digest if binding["gate"].startswith("base") else gate_by_name[binding["gate"]].terminal_digest
                    refs.append({"claim_id": claim["claim_id"], "gate": binding["gate"], "lane": binding["lane"], "witness_digest": witness})
            else:
                unmet.append(claim["claim_id"])
        remaining = [c["condition_id"] for c in row["remaining_conditions"] if c["claim_id"] not in satisfied]
        base_result = trusted.base.row_results[row["row_id"]]
        if row["scope"] == "non_claim":
            assessed = "not_applicable"
            refs, unmet, remaining = [], [], []
        elif not unmet and not remaining:
            assessed = "pass"
        elif satisfied:
            assessed = "partial"
        else:
            assessed = "not_run"
        result.append({"row_id": row["row_id"], "scope": row["scope"], "owner": list(row["owner"]), "requirement": row["requirement"],
                       "base_result": base_result, "assessed_result": assessed, "evidence_refs": refs,
                       "unmet_claim_ids": unmet, "remaining_condition_ids": remaining})
    return result


def _summary(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, int]:
    out = {k: 0 for k in SUMMARY_KEYS}
    for row in rows:
        out[row[key]] += 1
    return out


def _verdict(rows: Sequence[Mapping[str, Any]]) -> str:
    return "closed" if all(r["assessed_result"] == "pass" for r in rows) else "incomplete"


def derive_document(trusted: TrustedInput) -> dict[str, Any]:
    rows = derive_rows(trusted)
    core = [r for r in rows if r["scope"] == "core" and r["requirement"] == "required"]
    integrated = [r for r in rows if r["scope"] in {"core", "integration"}]
    doc = {"schema_id": SCHEMA_ID_CROSS_COVERAGE_V2, "v": 2, "run_id": trusted.run_id, "started_at": trusted.started_at,
           "finished_at": trusted.finished_at, "source": dict(trusted.source), "scope_manifest_digest": scope_digest(trusted.scope),
           "source_bindings_digest": EXPECTED_SOURCE_BINDINGS_DIGEST, "matrix_row_set_digest": EXPECTED_MATRIX_DIGEST,
           "base": trusted.base.entry(), "gates": [g.entry() for g in trusted.gates], "rows": rows,
           "base_summary": _summary(rows, "base_result"), "assessed_summary": _summary(rows, "assessed_result"),
           "core_verdict": _verdict(core), "integrated_verdict": _verdict(integrated), "document_digest": "0" * 64}
    doc["document_digest"] = document_digest(doc)
    return doc


def validate_document(document: Any, trusted: TrustedInput) -> None:
    expected = derive_document(trusted)
    scan_forbidden_content_g2(document, "cross coverage v2")
    difference = v1._first_difference(expected, document)
    if difference is not None:
        _fail("candidate differs from independent derivation at " + difference)


def validate_document_bytes(data: bytes, trusted: TrustedInput) -> Mapping[str, Any]:
    document = v1.parse_strict_json_bytes(data, "cross coverage v2")
    validate_document(document, trusted)
    return document


def format_success(document: Mapping[str, Any]) -> str:
    partition = lambda key: "/".join(str(document["assessed_summary"][x]) for x in ("pass", "partial", "not_run", "not_applicable"))
    base = "/".join(str(document["base_summary"][x]) for x in ("pass", "partial", "not_run", "not_applicable"))
    return (f"g2_cross_coverage_v2=pass run_id={document['run_id']} base={base} assessed={partition('x')} "
            f"core_verdict={document['core_verdict']} integrated_verdict={document['integrated_verdict']} document_digest={document['document_digest']}")


def public_failure(stage: str, reason: str, *, not_run: bool = False) -> str:
    return f"g2_cross_coverage_v2={'not_run' if not_run else 'fail'} stage={stage} reason={reason}"


def _failure(stage: str, reason: str) -> v1.G2CrossRunError:
    return v1.G2CrossRunError(stage, reason)


def _git_paths(raw: bytes) -> tuple[str, ...]:
    if raw and not raw.endswith(b"\0"):
        raise _failure("source", "output_contract")
    try:
        return tuple(x.decode("utf-8") for x in raw[:-1].split(b"\0") if x)
    except UnicodeDecodeError as exc:
        raise _failure("source", "output_decode") from exc


def select_dependencies(tracked: Sequence[str]) -> tuple[str, ...]:
    selected = {p for p in tracked if p in SOURCE_EXACT or p == "docs/reviews/v29-g2-core-scope-v1.json"}
    for path in tracked:
        item = Path(path)
        if path in CANDIDATE_SOURCE_PATHS or path in {MATRIX_PATH, SOURCE_BINDINGS_PATH, M8_PATH}:
            continue
        if path.startswith(SOURCE_PREFIXES) and item.suffix in SOURCE_SUFFIXES:
            selected.add(path)
        elif len(item.parts) == 1 and (item.suffix in IMPORT_SUFFIXES or item.name in CONFIG_NAMES):
            selected.add(path)
    missing = sorted(p for p in SOURCE_EXACT if p not in set(tracked))
    if missing:
        raise _failure("source", "source_missing")
    return tuple(sorted(selected))


@dataclass(frozen=True)
class SourceSnapshot:
    head: str
    head_tree_digest: str
    tracked_source_digest: str
    binding_set_digest: str
    candidate_source_digest: str
    records: tuple[dict[str, Any], ...]
    candidate_records: tuple[dict[str, Any], ...]
    tracked_paths: tuple[str, ...]
    working_tree_drift: tuple[str, ...]

    def facts(self) -> dict[str, Any]:
        return {"head": self.head, "head_tree_digest": self.head_tree_digest, "tracked_source_digest": self.tracked_source_digest,
                "working_tree_drift": list(self.working_tree_drift), "binding_set_digest": self.binding_set_digest,
                "candidate_source_digest": self.candidate_source_digest, "implementation_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


def collect_source(root: Path, runner: Callable[[Sequence[str], int], v1.LocalCommandResult]) -> SourceSnapshot:
    def git(argv: Sequence[str]) -> bytes:
        result = runner(tuple(argv), LOCAL_PREFLIGHT_TIMEOUT_SECONDS)
        v1.decode_captured_output(result, "source")
        if result.exit_code != 0:
            raise _failure("source", "output_contract")
        return result.output
    head = git(("git", "rev-parse", "HEAD")).decode("ascii").strip()
    if v1.HEAD_RE.fullmatch(head) is None:
        raise _failure("source", "output_contract")
    tree = git(("git", "ls-tree", "-r", "-t", "-z", "HEAD"))
    head_records: dict[str, dict[str, str]] = {}
    for entry in tree.split(b"\0"):
        if not entry:
            continue
        meta, path_raw = entry.split(b"\t", 1)
        mode, kind, blob = meta.decode("ascii").split()
        head_records[path_raw.decode("utf-8")] = {"mode": mode, "type": kind, "blob": blob}
    tracked = _git_paths(git(("git", "ls-files", "-z")))
    changed = set(_git_paths(git(("git", "diff", "--name-only", "-z", "HEAD", "--", "."))))
    untracked = _git_paths(git(("git", "ls-files", "--others", "--exclude-standard", "-z")))
    ignored = _git_paths(git(("git", "ls-files", "--others", "--ignored", "--exclude-standard", "-z", "--", ".", ":(exclude)v29/.scratch", ":(exclude).venv", *(":(exclude)" + p for p in IGNORED_CARGO_TARGETS))))
    if v1.detect_import_shadow_paths(tracked, untracked + ignored):
        raise _failure("source", "source_shadow")
    dependencies = select_dependencies(tracked)
    records: list[dict[str, Any]] = []
    drift: list[str] = []
    for path in tracked:
        current = v1._read_source_record(root, path, executable_input=path in set(dependencies) | set(CANDIDATE_SOURCE_PATHS))
        records.append(current)
        if path in set(dependencies) and path in changed:
            drift.append(path)
    dependency_records = tuple(r for r in records if r["path"] in set(dependencies))
    candidate_records = []
    for path in CANDIDATE_SOURCE_PATHS:
        record = next((r for r in records if r["path"] == path), None) or v1._read_source_record(root, path, executable_input=True)
        record = dict(record)
        if record["type"] == "file":
            record["mode"] = oct(int(record["mode"], 8))
        candidate_records.append(record)
    return SourceSnapshot(head, v1.head_tree_digest_from_raw(tree), v1.tracked_source_digest_from_records(records),
                          v1.binding_set_digest_from_records(dependency_records), v1.candidate_source_digest_from_records(tuple(r for r in candidate_records if r["path"] == SCOPE_PATH)),
                          dependency_records, tuple(candidate_records), tracked, tuple(sorted(drift)))


def assert_stable(before: SourceSnapshot, after: SourceSnapshot) -> None:
    if before != after:
        raise _failure("stability", "source_drift")


def _entry_sha(snapshot: SourceSnapshot, path: str) -> str:
    for record in snapshot.records:
        if record["path"] == path:
            return record["sha256"]
    raise _failure("source", "source_missing")


def _write_private(directory: Path, run_id: str, payload: bytes, validate: Callable[[bytes], None]) -> None:
    final_name = run_id + "-cross-coverage-v2.json"
    dir_fd = v1.open_private_cross_directory(directory, create=True)
    staging = final_name + ".staging"
    created: list[str] = []
    fd = -1
    identity: os.stat_result | None = None
    try:
        try:
            os.stat(final_name, dir_fd=dir_fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise _failure("storage_publish", "duplicate_run_id")
        fd = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL | v1.FILE_NOFOLLOW_FLAGS, 0o600, dir_fd=dir_fd)
        created.append(staging)
        identity = os.fstat(fd)
        if not stat.S_ISREG(identity.st_mode) or stat.S_IMODE(identity.st_mode) != 0o600 or identity.st_uid != os.getuid():
            raise _failure("storage_publish", "permission")
        v1._write_all(fd, payload)
        os.fsync(fd)
        if v1._read_private_named(dir_fd, staging, "storage_verify") != payload:
            raise _failure("storage_verify", "readback_mismatch")
        validate(payload)
        os.link(staging, final_name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd, follow_symlinks=False)
        created.append(final_name)
        os.unlink(staging, dir_fd=dir_fd)
        created.remove(staging)
        if v1._read_private_named(dir_fd, final_name, "storage_verify") != payload:
            raise _failure("storage_verify", "readback_mismatch")
        validate(payload)
        os.fsync(dir_fd)
    except BaseException as exc:
        for name in reversed(created):
            try:
                if identity is not None:
                    v1.assert_named_inode(dir_fd, name, identity)
                os.unlink(name, dir_fd=dir_fd)
            except (OSError, v1.G2CrossRunError):
                raise _failure("storage_publish", "rollback_failed") from exc
        if isinstance(exc, OSError):
            raise _failure("storage_publish", "io_error") from exc
        raise
    finally:
        if fd >= 0:
            os.close(fd)
        os.close(dir_fd)


def execute(root: Path, matrix: MatrixRowSetG2, scope: Mapping[str, Any], source_bindings: Mapping[str, Any],
            hooks: Mapping[str, Callable[..., Any]]) -> tuple[str, dict[str, Any]]:
    wall_start = time.monotonic()
    started = hooks["clock"]()
    run_id = hooks["uuid"]()
    v1._require_uuid(run_id, "generated run_id")
    initial = hooks["snapshot"]()
    if initial.working_tree_drift:
        raise _failure("source", "source_drift")
    if not hooks["ignored"]():
        raise _failure("storage_prepare", "not_ignored")
    storage = root / CROSS_STORAGE_RELATIVE
    storage_fd = v1.open_private_cross_directory(storage, create=True)
    try:
        if run_id + "-cross-coverage-v2.json" in os.listdir(storage_fd):
            raise _failure("storage_prepare", "duplicate_run_id")
    finally:
        os.close(storage_fd)
    receipt_dir = root / v1.RECEIPT_DIR_RELATIVE
    receipt_fd = v1.open_private_cross_directory(receipt_dir, create=True, stage="base")
    try:
        pre_names = v1.snapshot_receipt_names(receipt_fd)
    finally:
        os.close(receipt_fd)
    gates: list[GateFact] = []

    def capture(stage: str, output: str) -> None:
        directory_fd = v1.open_private_cross_directory(storage)
        try:
            fd = os.open(run_id + "-" + stage + ".log", os.O_WRONLY | os.O_CREAT | os.O_EXCL | v1.FILE_NOFOLLOW_FLAGS, 0o600, dir_fd=directory_fd)
            try:
                v1._write_all(fd, output.encode("utf-8"))
                os.fsync(fd)
            finally:
                os.close(fd)
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)

    def run(argv: tuple[str, ...], stage: str, limit: int) -> str:
        remaining = TOTAL_WALL_BUDGET_SECONDS - (time.monotonic() - wall_start)
        if remaining <= 0:
            raise _failure(stage, "timeout")
        result = hooks["run"](argv, min(limit, remaining))
        if result.argv != argv or type(result.exit_code) is not int:
            raise _failure(stage, "output_contract")
        output = v1.decode_captured_output(result, stage)
        capture(stage, output)
        return output

    base_started = hooks["clock"]()
    base_output = run(BASE_ACCEPT_ARGV, "base", BASE_TIMEOUT_SECONDS)
    if "relocatable PostgreSQL 18 install is absent" in base_output:
        raise _failure("base", "postgresql_unavailable")
    observation = v1.parse_base_accept_output(base_output)
    base_finished = hooks["clock"]()
    receipt_name, coverage_name = v1.base_pair_names(observation.run_id)
    if receipt_name in pre_names or coverage_name in pre_names:
        raise _failure("base", "base_preexisting")
    receipt_bytes, coverage_bytes = v1.read_fresh_base_pair(receipt_dir, pre_names, observation)
    hashes = (hashlib.sha256(receipt_bytes).hexdigest(), hashlib.sha256(coverage_bytes).hexdigest())
    pair = v1.validate_base_pair_bytes(receipt_bytes, coverage_bytes, observation, matrix, base_started, base_finished, hooks["pair_validator"])
    base_observation = pair.base_observation()
    base = BaseFact(
        run_id=base_observation.run_id, receipt_digest=base_observation.receipt_digest,
        coverage_digest=base_observation.coverage_digest, gate_count=base_observation.gate_count,
        case_count=base_observation.case_count, coverage_verdict=base_observation.coverage_verdict,
        row_results=base_observation.row_results, gate_set_digest=base_observation.gate_set_digest,
    )

    def verify_base() -> None:
        current = v1.read_fresh_base_pair(receipt_dir, pre_names, observation)
        if tuple(hashlib.sha256(x).hexdigest() for x in current) != hashes:
            raise _failure("base", "base_mutated")

    for spec in GATE_SPECS:
        output = run(fixed_argv(spec), spec.gate, NEW_LIVE_TIMEOUT_SECONDS if spec.gate.startswith("g2_") else SUPPLEMENTAL_TIMEOUT_SECONDS)
        current = hooks["snapshot"]()
        assert_stable(initial, current)
        lanes = expected_lanes_for_gate(scope, spec.gate)
        try:
            cases, terminal = classify_gate_output(spec, 0, output, lanes)
        except v1.G2EvidenceError as exc:
            raise _failure(spec.gate, "output_contract") from exc
        if spec.gate == "g2_core_matrices" and len(lanes) != 3729:
            raise _failure(spec.gate, "output_contract")
        if spec.gate == "g2_lifecycle_recovery" and len(lanes) != 47:
            raise _failure(spec.gate, "output_contract")
        gates.append(GateFact(spec.gate, spec.mode, spec.profile, cases, 0, terminal, lanes, spec.entry_path,
                              _entry_sha(current, spec.entry_path), current.binding_set_digest))
        verify_base()
    finished = hooks["clock"]()
    trusted = TrustedInput(matrix, scope, run_id, started, finished, initial.facts(), base, tuple(gates))
    document = derive_document(trusted)
    payload = canonical_json_bytes(document)

    def validate_stored(data: bytes) -> None:
        validate_document_bytes(data, trusted)
        assert_stable(initial, hooks["snapshot"]())
        verify_base()

    _write_private(storage, run_id, payload, validate_stored)
    return format_success(document), document


def load_pinned_inputs(root: Path) -> tuple[MatrixRowSetG2, Mapping[str, Any], Mapping[str, Any]]:
    matrix = parse_matrix_rows_g2((root / MATRIX_PATH).read_text(encoding="utf-8"))
    scope = v1.parse_strict_json_bytes((root / SCOPE_PATH).read_bytes(), "scope v2")
    bindings = v1.parse_strict_json_bytes((root / SOURCE_BINDINGS_PATH).read_bytes(), "source bindings v2")
    if type(bindings) is not dict or bindings.get("schema_id") != SCHEMA_ID_SOURCE_BINDINGS_V2 or bindings.get("v") != 2:
        _fail("source binding schema")
    digest = v1.domain_digest_value_g2(SOURCE_BINDING_DOMAIN, {k: v for k, v in bindings.items() if k not in {"manifest_digest", "candidate_self_records"}})
    if bindings.get("manifest_digest") != digest or digest != EXPECTED_SOURCE_BINDINGS_DIGEST:
        _fail("source binding content pin mismatch")
    validate_scope(scope, matrix)
    return matrix, scope, bindings


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    try:
        if len(sys.argv) != 1:
            raise _failure("preflight", "output_contract")
        from v29.environment_policy import child_environment
        env, _ = child_environment()
        if not os.path.samefile(sys.prefix, root / ".venv"):
            raise _failure("preflight", "source_mismatch")
        wall = time.monotonic()

        def run(argv: Sequence[str], timeout: float) -> v1.LocalCommandResult:
            remaining = TOTAL_WALL_BUDGET_SECONDS - (time.monotonic() - wall)
            if remaining <= 0:
                raise _failure("preflight", "timeout")
            return v1.run_bounded_process(argv, cwd=root, env=env, timeout_seconds=min(timeout, remaining))

        def snapshot() -> SourceSnapshot:
            return collect_source(root, run)

        matrix, scope, bindings = load_pinned_inputs(root)
        initial = snapshot()
        if initial.working_tree_drift:
            raise _failure("source", "source_drift")
        if initial.binding_set_digest != bindings["binding_set_digest"] or initial.candidate_source_digest != bindings["candidate_source_digest"]:
            raise _failure("source", "source_mismatch")
        actual_self = {r["path"]: r["sha256"] for r in initial.candidate_records}
        expected_self = {r["path"]: r["sha256"] for r in bindings["candidate_self_records"]}
        if actual_self != expected_self:
            raise _failure("source", "source_mismatch")
        static = v1.load_real_static_context()
        hooks = {"clock": lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                 "uuid": lambda: str(uuid_module.uuid4()), "snapshot": snapshot, "run": run,
                 "pair_validator": v1.make_real_pair_validator(static),
                 "ignored": lambda: run(("git", "check-ignore", "-q", CROSS_STORAGE_RELATIVE), LOCAL_PREFLIGHT_TIMEOUT_SECONDS).exit_code == 0}
        line, _ = execute(root, matrix, scope, bindings, hooks)
        print(line)
        return 0
    except KeyboardInterrupt:
        print(public_failure("preflight", "interrupted"))
        return 130
    except v1.G2CrossRunError as exc:
        print(public_failure(exc.stage, exc.reason, not_run=exc.reason == "postgresql_unavailable"))
        return 2 if exc.reason == "postgresql_unavailable" else 130 if exc.reason == "interrupted" else 1
    except Exception:
        print(public_failure("derive", "validator"))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
