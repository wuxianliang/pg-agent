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
# Filled by the v3 scope bytes themselves; see docs/reviews/v29-g2-core-scope-v3.json.
EXPECTED_SCOPE_V3_DIGEST = "2eb68dea53440ca3ef8402c911dd0f6c9083d88011d4f2850ea4af39258d62e4"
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
    tracked_entry: bool = True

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

# The M9 successor revision reuses this module.  Its two gates are version
# explicit: they exist only in the successor scope/plan, never in the frozen v2
# gate order, so a v2 result can still not claim R or C evidence.
M8R_GATE = "g2_successor_ready"
M8C_GATE = "g2_m8c_successor_creation"
TYPED_LANE_GATES = frozenset({"g2_driver_core_v2", "g2_upgrade_switch", "g2_lifecycle_recovery",
                              "g2_core_matrices", M8R_GATE, M8C_GATE})


@dataclass(frozen=True)
class RunPlan:
    """Everything that differs between the frozen v2 run and the M9 revision."""

    label: str
    scope_schema_id: str
    document_schema_id: str
    version: int
    scope_path: str
    scope_domain: bytes
    document_domain: bytes
    expected_scope_digest: str
    expected_source_bindings_digest: str
    gate_specs: tuple[GateSpec, ...]
    allowed_gates_by_row: Mapping[str, frozenset[str]]
    spec_by_gate: Mapping[str, GateSpec]
    fixed_lanes: Mapping[str, tuple[str, ...]]
    storage_relative: str
    result_suffix: str
    expected_drift: frozenset[str] | None
    expected_candidate_source_digest: str | None
    expected_assessed_summary: Mapping[str, int] | None
    candidate_paths: tuple[str, ...]
    candidate_digest_paths: tuple[str, ...]
    terminal_prefix: str

    @property
    def gate_order(self) -> tuple[str, ...]:
        return tuple(s.gate for s in self.gate_specs)


V2_PLAN = RunPlan(
    label="v2", scope_schema_id=SCHEMA_ID_SCOPE_V2, document_schema_id=SCHEMA_ID_CROSS_COVERAGE_V2,
    version=2, scope_path=SCOPE_PATH, scope_domain=SCOPE_DOMAIN_V2, document_domain=CROSS_DOMAIN_V2,
    expected_scope_digest=EXPECTED_SCOPE_DIGEST, expected_source_bindings_digest=EXPECTED_SOURCE_BINDINGS_DIGEST,
    gate_specs=GATE_SPECS, allowed_gates_by_row=ALLOWED_GATES_BY_ROW, spec_by_gate=SPEC_BY_GATE,
    fixed_lanes=FIXED_LANES, storage_relative=CROSS_STORAGE_RELATIVE, result_suffix="-cross-coverage-v2.json",
    expected_drift=None, expected_candidate_source_digest=None, expected_assessed_summary=None,
    candidate_paths=CANDIDATE_SOURCE_PATHS, candidate_digest_paths=(SCOPE_PATH,),
    terminal_prefix="g2_cross_coverage_v2",
)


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


def scope_digest(scope: Mapping[str, Any], domain: bytes = SCOPE_DOMAIN_V2) -> str:
    return v1.domain_digest_value_g2(domain, scope)


def document_digest(document: Mapping[str, Any], domain: bytes = CROSS_DOMAIN_V2) -> str:
    return v1.domain_digest_g2(domain, document, "document_digest")


def terminal_digest(gate: str, mode: str, profile: str, line: str) -> str:
    return v1.domain_digest_value_g2(TERMINAL_DOMAIN_V2, {"gate": gate, "mode": mode, "profile": profile, "line": line})


def lanes_digest(lanes: Sequence[str]) -> str:
    for lane in lanes:
        _str(lane, "lane")
        if "\n" in lane or "\r" in lane:
            _fail("lane contains newline")
    return v1.domain_digest_value_g2(b"v29-g2-cross-lanes-v2", list(lanes))


def validate_scope(scope: Any, matrix: MatrixRowSetG2, plan: RunPlan = V2_PLAN) -> None:
    _exact(scope, SCOPE_KEYS, "scope v2")
    if scope["schema_id"] != plan.scope_schema_id or type(scope["v"]) is not int or scope["v"] != plan.version:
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
            if binding["claim_id"] not in claim_ids or binding["gate"] not in plan.allowed_gates_by_row.get(row["row_id"], frozenset()):
                _fail("cross-row or unauthorized binding")
            expected_mode = "base" if binding["gate"].startswith("base") else plan.spec_by_gate[binding["gate"]].mode
            if binding["mode"] != expected_mode:
                _fail("binding mode mismatch")
            _str(binding["lane"], "binding lane")
            if plan.fixed_lanes.get(binding["gate"]) and binding["lane"] not in plan.fixed_lanes[binding["gate"]]:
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
    actual = scope_digest(scope, plan.scope_domain)
    if actual != plan.expected_scope_digest:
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
    if spec.gate in TYPED_LANE_GATES:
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
    plan: RunPlan = V2_PLAN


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
    plan = trusted.plan
    if type(plan) is not RunPlan:
        _fail("trusted plan type")
    validate_scope(trusted.scope, trusted.matrix, plan)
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
    drift = trusted.source["working_tree_drift"]
    if type(drift) is not list:
        _fail("working tree drift must be an array")
    if plan.expected_drift is None:
        if drift:
            _fail("working tracked source drift")
    elif tuple(drift) != tuple(sorted(plan.expected_drift)):
        _fail("working tracked source drift differs from the bound candidate")
    if plan.expected_candidate_source_digest is not None and trusted.source["candidate_source_digest"] != plan.expected_candidate_source_digest:
        _fail("candidate source digest differs from the bound candidate")
    _validate_base(trusted.base, trusted.matrix)
    if type(trusted.gates) not in {tuple, list} or [g.gate for g in trusted.gates] != list(plan.gate_order):
        _fail("gate order/count mismatch")
    for fact in trusted.gates:
        spec = plan.spec_by_gate[fact.gate]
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
            if bindings and all(binding["gate"].startswith("base")
                                or (binding["gate"] in gate_by_name and binding["lane"] in gate_by_name[binding["gate"]].lanes)
                                for binding in bindings):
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
    plan = trusted.plan
    core = [r for r in rows if r["scope"] == "core" and r["requirement"] == "required"]
    integrated = [r for r in rows if r["scope"] in {"core", "integration"}]
    doc = {"schema_id": plan.document_schema_id, "v": plan.version, "run_id": trusted.run_id,
           "started_at": trusted.started_at, "finished_at": trusted.finished_at, "source": dict(trusted.source),
           "scope_manifest_digest": scope_digest(trusted.scope, plan.scope_domain),
           "source_bindings_digest": plan.expected_source_bindings_digest, "matrix_row_set_digest": EXPECTED_MATRIX_DIGEST,
           "base": trusted.base.entry(), "gates": [g.entry() for g in trusted.gates], "rows": rows,
           "base_summary": _summary(rows, "base_result"), "assessed_summary": _summary(rows, "assessed_result"),
           "core_verdict": _verdict(core), "integrated_verdict": _verdict(integrated), "document_digest": "0" * 64}
    if plan.expected_assessed_summary is not None:
        if doc["assessed_summary"] != dict(plan.expected_assessed_summary):
            _fail("assessed partition differs from the bound plan: "
                  + "/".join(str(doc["assessed_summary"][k]) for k in ("pass", "partial", "not_run", "not_applicable")))
        if doc["core_verdict"] != "closed" or doc["integrated_verdict"] != "incomplete":
            _fail("verdicts differ from the bound plan")
    doc["document_digest"] = document_digest(doc, plan.document_domain)
    return doc


def validate_document(document: Any, trusted: TrustedInput) -> None:
    if type(document) is not dict or document.get("schema_id") != trusted.plan.document_schema_id:
        _fail("document schema id is not the plan's result schema")
    expected = derive_document(trusted)
    scan_forbidden_content_g2(document, "cross coverage v2")
    difference = v1._first_difference(expected, document)
    if difference is not None:
        _fail("candidate differs from independent derivation at " + difference)


def validate_document_bytes(data: bytes, trusted: TrustedInput) -> Mapping[str, Any]:
    document = v1.parse_strict_json_bytes(data, "cross coverage v2")
    validate_document(document, trusted)
    return document


def _partition(summary: Mapping[str, int]) -> str:
    return "/".join(str(summary[key]) for key in ("pass", "partial", "not_run", "not_applicable"))


def format_success(document: Mapping[str, Any], plan: RunPlan = V2_PLAN) -> str:
    partition = lambda key: _partition(document[key])  # noqa: E731 - key selects the summary block
    base = partition("base_summary")
    return (f"{plan.terminal_prefix}=pass run_id={document['run_id']} base={base} assessed={partition('assessed_summary')} "
            f"core_verdict={document['core_verdict']} integrated_verdict={document['integrated_verdict']} document_digest={document['document_digest']}")


def public_failure(stage: str, reason: str, *, not_run: bool = False, plan: RunPlan = V2_PLAN) -> str:
    return f"{plan.terminal_prefix}={'not_run' if not_run else 'fail'} stage={stage} reason={reason}"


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
        if path in CANDIDATE_SOURCE_PATHS or path in SUCCESSOR_CANDIDATE_SOURCE_PATHS:
            continue
        if path in {MATRIX_PATH, SOURCE_BINDINGS_PATH, M8_PATH, SUCCESSOR_SCOPE_PATH, SUCCESSOR_BINDING_PATH}:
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


def _write_private(directory: Path, run_id: str, payload: bytes, validate: Callable[[bytes], None],
                   suffix: str = "-cross-coverage-v2.json") -> None:
    final_name = run_id + suffix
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
            hooks: Mapping[str, Callable[..., Any]], plan: RunPlan = V2_PLAN) -> tuple[str, dict[str, Any]]:
    binding = source_bindings
    wall_start = time.monotonic()
    started = hooks["clock"]()
    run_id = hooks["uuid"]()
    v1._require_uuid(run_id, "generated run_id")
    initial = hooks["snapshot"]()
    if plan.expected_drift is None:
        if initial.working_tree_drift:
            raise _failure("source", "source_drift")
    elif tuple(initial.working_tree_drift) != tuple(sorted(plan.expected_drift)):
        raise _failure("source", "source_drift")
    if not hooks["ignored"]():
        raise _failure("storage_prepare", "not_ignored")
    storage = root / plan.storage_relative
    storage_fd = v1.open_private_cross_directory(storage, create=True)
    try:
        if run_id + plan.result_suffix in os.listdir(storage_fd):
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

    def run(argv: tuple[str, ...], stage: str, limit: int) -> tuple[str, int]:
        """Return the captured output *and* the process exit code it came with."""
        remaining = TOTAL_WALL_BUDGET_SECONDS - (time.monotonic() - wall_start)
        if remaining <= 0:
            raise _failure(stage, "timeout")
        result = hooks["run"](argv, min(limit, remaining))
        if result.argv != argv or type(result.exit_code) is not int:
            raise _failure(stage, "output_contract")
        output = v1.decode_captured_output(result, stage)
        capture(stage, output)
        return output, result.exit_code

    base_started = hooks["clock"]()
    base_output, base_exit = run(BASE_ACCEPT_ARGV, "base", BASE_TIMEOUT_SECONDS)
    if base_exit != 0:
        raise _failure("base", "output_contract")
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

    for spec in plan.gate_specs:
        output, exit_code = run(fixed_argv(spec), spec.gate,
                                NEW_LIVE_TIMEOUT_SECONDS if spec.gate.startswith("g2_") or spec.gate in {M8R_GATE, M8C_GATE} else SUPPLEMENTAL_TIMEOUT_SECONDS)
        current = hooks["snapshot"]()
        assert_stable(initial, current)
        assert_candidate_records(root, plan, binding, hooks["run"])
        lanes = expected_lanes_for_gate(scope, spec.gate)
        try:
            cases, terminal = classify_gate_output(spec, exit_code, output, lanes)
        except v1.G2EvidenceError as exc:
            raise _failure(spec.gate, "output_contract") from exc
        if spec.gate == "g2_core_matrices" and len(lanes) != 3729:
            raise _failure(spec.gate, "output_contract")
        if spec.gate == "g2_lifecycle_recovery" and len(lanes) != 47:
            raise _failure(spec.gate, "output_contract")
        if spec.gate == M8R_GATE and len(lanes) != 32:
            raise _failure(spec.gate, "output_contract")
        if spec.gate == M8C_GATE:
            if len(lanes) != 7:
                raise _failure(spec.gate, "output_contract")
            try:
                assert_m8c_evidence(output)
            except v1.G2EvidenceError as exc:
                raise _failure(spec.gate, "output_contract") from exc
        gates.append(GateFact(spec.gate, spec.mode, spec.profile, cases, exit_code, terminal, lanes, spec.entry_path,
                              _entry_sha(current, spec.entry_path) if spec.tracked_entry
                              else v1._read_source_record(root, spec.entry_path, executable_input=True)["sha256"],
                              current.binding_set_digest))
        verify_base()
    finished = hooks["clock"]()
    facts = initial.facts()
    if tuple(plan.candidate_paths) != tuple(CANDIDATE_SOURCE_PATHS):
        records = _candidate_records(root, plan.candidate_paths)
        facts["candidate_source_digest"] = v1.candidate_source_digest_from_records(
            tuple(record for record in records if record["path"] in set(plan.candidate_digest_paths)))
    trusted = TrustedInput(matrix, scope, run_id, started, finished, facts, base, tuple(gates), plan)
    document = derive_document(trusted)
    payload = canonical_json_bytes(document)

    binding_digest = None
    if tuple(plan.candidate_paths) == tuple(SUCCESSOR_CANDIDATE_SOURCE_PATHS):
        binding_digest = hashlib.sha256((root / PUBLISHED_BINDING_PATH).read_bytes()).hexdigest()

    def verify_binding_file() -> None:
        """The published binding must not move while the run is deriving from it."""
        if binding_digest is None:
            return
        current = (root / PUBLISHED_BINDING_PATH).read_bytes()
        if hashlib.sha256(current).hexdigest() != binding_digest:
            raise _failure("stability", "source_drift")
        observed = v1.parse_strict_json_bytes(current, "source binding v3")
        for key in ("predecessors", "comparison", "mode_audit", "dependencies",
                    "candidate_self_records", "manifest_digest", "scope_manifest_digest"):
            if observed[key] != binding[key]:
                raise _failure("stability", "source_drift")

    def validate_stored(data: bytes) -> None:
        validate_document_bytes(data, trusted)
        assert_stable(initial, hooks["snapshot"]())
        assert_candidate_records(root, plan, binding, hooks["run"])
        verify_binding_file()
        verify_base()

    _write_private(storage, run_id, payload, validate_stored, plan.result_suffix)
    return format_success(document, plan), document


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


# ---------------------------------------------------------------------------
# Successor source binding (M9 revision)
#
# The v2 pins above deliberately stay frozen: they bind the reviewed b9d0156
# candidate, and on any other tree ``load_pinned_inputs``/``main`` must keep
# refusing rather than silently re-pinning.  The functions below re-enumerate
# the *same* selector over an arbitrary candidate tree and publish a
# version-explicit successor binding, so a new candidate is bound by
# enumeration instead of by editing the v2 constants.
# ---------------------------------------------------------------------------

SUCCESSOR_BINDING_SCHEMA_ID = "v29-g2-source-bindings-v3"
SUCCESSOR_BINDING_VERSION = 3
SUCCESSOR_CONTRACT_PATH = "docs/designs/v29-g2-successor-ready-v1.md"
MODE_BASIS_FILESYSTEM = "filesystem-stat"
BINDING_RECORD_KEYS = frozenset({"path", "type", "mode", "size", "sha256"})
SUCCESSOR_CANDIDATE_KEYS = frozenset({
    "kind", "base_commit", "head", "head_tree_digest", "diff_sha256", "diff_argv",
    "worktree_drift_paths", "dependency_drift_paths", "untracked_relevant_paths",
    "untracked_artifact_records", "mode_basis",
})
UNTRACKED_RECORD_KEYS = frozenset({"path", "type", "size", "sha256"})
SUCCESSOR_KEYS = frozenset({
    "schema_id", "v", "contract", "candidate", "selector", "scope_manifest_digest", "binding_set_digest",
    "candidate_source_digest", "dependencies", "candidate_self_records", "mode_audit",
    "predecessors", "comparison", "manifest_digest",
})
MODE_AUDIT_KEYS = frozenset({"mode_basis", "agree_count", "differ_count", "differing_paths", "note"})
MODE_DIFF_KEYS = frozenset({"path", "observed_mode", "git_tree_mode"})
COMPARISON_KEYS = frozenset({
    "versus_c00581a3", "versus_b9d0156", "selector_added_paths", "selector_removed_paths",
})
COMPARISON_ENTRY_KEYS = frozenset({
    "reference", "reference_dependency_count", "shared_count", "content_changed_paths",
    "mode_only_paths", "added_paths", "removed_paths",
})
GIT_TREE_MODE_TO_OCT = {"100644": "0o644", "100755": "0o755", "120000": "0o777", "160000": "0o160000"}
MODE_NOTE = (
    "observed_mode is the filesystem mode the live runner hashes; git only tracks the "
    "100644/100755 distinction, so a checkout whose umask or post-write chmod differs from "
    "the evidence tree changes binding_set_digest for identical content. differ_count is the "
    "number of records whose observed mode disagrees with the git tree mode."
)


def _git_capture(runner: Callable[[Sequence[str], int], Any], argv: Sequence[str], stage: str = "source") -> bytes:
    result = runner(tuple(argv), LOCAL_PREFLIGHT_TIMEOUT_SECONDS)
    v1.decode_captured_output(result, stage)
    if result.exit_code != 0:
        raise _failure(stage, "output_contract")
    return result.output


def git_tree_modes(runner: Callable[[Sequence[str], int], Any]) -> dict[str, str]:
    """Map repository path to the mode implied by the HEAD git tree."""
    raw = _git_capture(runner, ("git", "ls-tree", "-r", "-t", "-z", "HEAD"))
    modes: dict[str, str] = {}
    for entry in raw.split(b"\0"):
        if not entry:
            continue
        meta, path_raw = entry.split(b"\t", 1)
        mode = meta.decode("ascii").split()[0]
        modes[path_raw.decode("utf-8")] = GIT_TREE_MODE_TO_OCT.get(mode, "0o" + mode[-4:])
    return modes


def _candidate_records(root: Path, paths: Sequence[str] | None = None) -> tuple[dict[str, Any], ...]:
    """Read the candidate self records (mode normalised to the octal form)."""
    if paths is None:
        paths = CANDIDATE_SOURCE_PATHS
    records: list[dict[str, Any]] = []
    for path in paths:
        record = dict(v1._read_source_record(root, path, executable_input=True))
        if record["type"] == "file":
            record["mode"] = oct(int(record["mode"], 8))
        records.append(record)
    return tuple(records)


def enumerate_binding_records(root: Path, tracked: Sequence[str], candidate_paths: Sequence[str] | None = None) \
        -> tuple[tuple[dict[str, Any], ...], tuple[dict[str, Any], ...]]:
    """Re-enumerate the v2 selector and the candidate self records on this tree."""
    if candidate_paths is None:
        candidate_paths = CANDIDATE_SOURCE_PATHS
    dependencies = select_dependencies(tracked)
    records = tuple(v1._read_source_record(root, path, executable_input=True) for path in dependencies)
    self_records: list[dict[str, Any]] = []
    for path in candidate_paths:
        record = dict(v1._read_source_record(root, path, executable_input=True))
        if record["type"] == "file":
            record["mode"] = oct(int(record["mode"], 8))
        self_records.append(record)
    return records, tuple(self_records)


def _record_map(records: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {record["path"]: record for record in records}


def compare_record_sets(candidate: Sequence[Mapping[str, Any]], reference: Sequence[Mapping[str, Any]],
                        label: str) -> dict[str, Any]:
    """Per-path comparison of two record sets: content, mode-only, added, removed."""
    have, want = _record_map(candidate), _record_map(reference)
    shared = sorted(set(have) & set(want))
    content = [p for p in shared if (have[p]["sha256"], have[p]["size"], have[p]["type"]) != (want[p]["sha256"], want[p]["size"], want[p]["type"])]
    mode_only = [p for p in shared if p not in set(content) and have[p]["mode"] != want[p]["mode"]]
    return {
        "reference": label,
        "reference_dependency_count": len(want),
        "shared_count": len(shared),
        "content_changed_paths": content,
        "mode_only_paths": mode_only,
        "added_paths": sorted(set(have) - set(want)),
        "removed_paths": sorted(set(want) - set(have)),
    }


def build_mode_audit(records: Sequence[Mapping[str, Any]], git_modes: Mapping[str, str]) -> dict[str, Any]:
    differing = [
        {"path": record["path"], "observed_mode": record["mode"], "git_tree_mode": git_modes.get(record["path"], "absent")}
        for record in records
        if record["mode"] != git_modes.get(record["path"])
    ]
    return {
        "mode_basis": MODE_BASIS_FILESYSTEM,
        "agree_count": len(records) - len(differing),
        "differ_count": len(differing),
        "differing_paths": differing,
        "note": MODE_NOTE,
    }


def build_successor_binding(*, candidate: Mapping[str, Any], dependencies: Sequence[Mapping[str, Any]],
                            candidate_self_records: Sequence[Mapping[str, Any]], git_modes: Mapping[str, str],
                            reference_c00581a3: Sequence[Mapping[str, Any]],
                            reference_b9d0156: Sequence[Mapping[str, Any]],
                            candidate_paths: Sequence[str] = CANDIDATE_SOURCE_PATHS,
                            candidate_digest_paths: Sequence[str] = (SCOPE_PATH,)) -> dict[str, Any]:
    binding_set = v1.binding_set_digest_from_records(dependencies)
    candidate_source = v1.candidate_source_digest_from_records(
        tuple(r for r in candidate_self_records if r["path"] in set(candidate_digest_paths)))
    document = {
        "schema_id": SUCCESSOR_BINDING_SCHEMA_ID,
        "v": SUCCESSOR_BINDING_VERSION,
        "contract": SUCCESSOR_CONTRACT_PATH,
        "candidate": dict(candidate),
        "selector": {
            "exact": sorted(SOURCE_EXACT),
            "prefixes": list(SOURCE_PREFIXES),
            "suffixes": sorted(SOURCE_SUFFIXES),
            "excluded": sorted({MATRIX_PATH, SOURCE_BINDINGS_PATH, M8_PATH} | set(candidate_paths)),
            "untracked_prefixes": list(CANDIDATE_UNTRACKED_PREFIXES) + list(CANDIDATE_UNTRACKED_REVIEW_PREFIXES),
        },
        "scope_manifest_digest": scope_manifest_digest_for(_scope_schema_for(candidate_paths)),
        "binding_set_digest": binding_set,
        "candidate_source_digest": candidate_source,
        "dependencies": list(dependencies),
        "candidate_self_records": list(candidate_self_records),
        "mode_audit": build_mode_audit(dependencies, git_modes),
        "predecessors": {
            "c00581a3": {
                "commit": "c00581a3ac85077cd737e399dda4d7d023f59dfe",
                "dependency_count": len(reference_c00581a3),
                "binding_set_digest": v1.binding_set_digest_from_records(reference_c00581a3),
                "manifest_source": "reconstructed by selector over git objects (git tree modes)",
            },
            "b9d0156": {
                "commit": "b9d0156114f148bd38ab8068eebf2674315f18dc",
                "dependency_count": len(reference_b9d0156),
                "binding_set_digest": v1.binding_set_digest_from_records(reference_b9d0156),
                "manifest_source": "committed docs/reviews/v29-g2-source-bindings-v2.json records (evidence-tree filesystem modes)",
            },
        },
        "comparison": {
            "versus_c00581a3": compare_record_sets(dependencies, reference_c00581a3, "c00581a3"),
            "versus_b9d0156": compare_record_sets(dependencies, reference_b9d0156, "b9d0156"),
            "selector_added_paths": sorted(set(_record_map(dependencies)) - set(_record_map(reference_b9d0156))),
            "selector_removed_paths": sorted(set(_record_map(reference_b9d0156)) - set(_record_map(dependencies))),
        },
    }
    document["manifest_digest"] = v1.domain_digest_value_g2(
        SOURCE_BINDING_DOMAIN, {k: v for k, v in document.items() if k not in {"manifest_digest", "candidate_self_records"}})
    return document


def validate_successor_binding(document: Any) -> None:
    _exact(document, SUCCESSOR_KEYS, "successor binding")
    if document["schema_id"] != SUCCESSOR_BINDING_SCHEMA_ID or document["v"] != SUCCESSOR_BINDING_VERSION:
        _fail("successor binding schema/version mismatch")
    _str(document["contract"], "successor contract")
    _exact(document["candidate"], SUCCESSOR_CANDIDATE_KEYS, "successor candidate")
    for key in SUCCESSOR_CANDIDATE_KEYS - {"worktree_drift_paths", "dependency_drift_paths",
                                           "untracked_relevant_paths", "untracked_artifact_records"}:
        _str(document["candidate"][key], "candidate " + key)
    if document["candidate"]["mode_basis"] != MODE_BASIS_FILESYSTEM:
        _fail("candidate mode basis mismatch")
    _sha(document["candidate"]["diff_sha256"], "candidate diff digest")
    if v1.HEAD_RE.fullmatch(document["candidate"]["head"]) is None:
        _fail("candidate head is not a commit id")
    if not set(document["candidate"]["dependency_drift_paths"]) <= set(document["candidate"]["worktree_drift_paths"]):
        _fail("dependency drift must be a subset of the recorded worktree drift")
    records = document["candidate"]["untracked_artifact_records"]
    if type(records) is not list:
        _fail("untracked artifact records must be an array")
    for record in records:
        _exact(record, UNTRACKED_RECORD_KEYS, "untracked artifact record")
        _str(record["path"], "untracked artifact path")
        if record["type"] not in {"file", "symlink"}:
            _fail("untracked artifact type outside closed set")
        _int(record["size"], "untracked artifact size")
        _sha(record["sha256"], "untracked artifact digest")
    if sorted(r["path"] for r in records) != sorted(document["candidate"]["untracked_relevant_paths"]):
        _fail("untracked artifact records must cover the untracked path list")
    for key in ("worktree_drift_paths", "dependency_drift_paths", "untracked_relevant_paths"):
        if type(document["candidate"][key]) is not list:
            _fail("candidate path list must be an array")
        for path in document["candidate"][key]:
            _str(path, "candidate path")
    selector = document["selector"]
    if type(selector) is not dict or set(selector) != {"exact", "prefixes", "suffixes", "excluded",
                                                       "untracked_prefixes"}:
        _fail("selector echo has missing or unknown keys")
    if sorted(selector["exact"]) != sorted(SOURCE_EXACT) or list(selector["prefixes"]) != list(SOURCE_PREFIXES):
        _fail("selector echo differs from the implementation")
    if sorted(selector["suffixes"]) != sorted(SOURCE_SUFFIXES):
        _fail("selector suffix echo differs from the implementation")
    if sorted(selector["untracked_prefixes"]) != sorted(
            list(CANDIDATE_UNTRACKED_PREFIXES) + list(CANDIDATE_UNTRACKED_REVIEW_PREFIXES)):
        _fail("selector untracked scope echo differs from the implementation")
    dependencies = document["dependencies"]
    if type(dependencies) is not list or not dependencies:
        _fail("successor dependencies must be a non-empty array")
    paths = []
    for record in dependencies:
        _exact(record, BINDING_RECORD_KEYS, "dependency record")
        if record["type"] not in {"file", "symlink"}:
            _fail("dependency record type outside closed set")
        _str(record["mode"], "dependency mode")
        _int(record["size"], "dependency size")
        if record["size"] < 0:
            _fail("dependency size is negative")
        _sha(record["sha256"], "dependency digest")
        paths.append(record["path"])
    if paths != sorted(paths) or len(set(paths)) != len(paths):
        _fail("dependency records must be unique and path-sorted")
    expected_paths = select_dependencies(paths)
    if list(expected_paths) != paths:
        _fail("dependency set differs from a fresh selector pass")
    if document["binding_set_digest"] != v1.binding_set_digest_from_records(dependencies):
        _fail("binding set digest does not cover the enumerated dependencies")
    candidate_paths, candidate_digest_paths = candidate_layout(document["schema_id"])
    scope_spec = _scope_schema_for(candidate_paths)
    if document["scope_manifest_digest"] != scope_manifest_digest_for(scope_spec):
        _fail("binding scope manifest digest does not match the bound scope file")
    if document["scope_manifest_digest"] != scope_spec[3]:
        _fail("binding scope manifest digest differs from the pinned scope")
    self_records = document["candidate_self_records"]
    if type(self_records) is not list or [r.get("path") if type(r) is dict else None for r in self_records] != list(candidate_paths):
        _fail("candidate self records must enumerate the candidate paths in order")
    for record in self_records:
        _exact(record, BINDING_RECORD_KEYS, "candidate self record")
        _sha(record["sha256"], "candidate self digest")
    if document["candidate_source_digest"] != v1.candidate_source_digest_from_records(
            tuple(r for r in self_records if r["path"] in set(candidate_digest_paths))):
        _fail("candidate source digest does not cover the self records")
    _exact(document["mode_audit"], MODE_AUDIT_KEYS, "mode audit")
    audit = document["mode_audit"]
    if audit["mode_basis"] != MODE_BASIS_FILESYSTEM or type(audit["differing_paths"]) is not list:
        _fail("mode audit basis/shape mismatch")
    _int(audit["agree_count"], "mode audit agree count")
    _int(audit["differ_count"], "mode audit differ count")
    if audit["agree_count"] < 0 or audit["differ_count"] < 0:
        _fail("mode audit counts are negative")
    if audit["agree_count"] + audit["differ_count"] != len(dependencies):
        _fail("mode audit counts do not cover the dependency set")
    if audit["differ_count"] != len(audit["differing_paths"]):
        _fail("mode audit differ count disagrees with its path list")
    for item in audit["differing_paths"]:
        _exact(item, MODE_DIFF_KEYS, "mode audit entry")
        for key in MODE_DIFF_KEYS:
            _str(item[key], "mode audit " + key)
    _str(audit["note"], "mode audit note")
    predecessors = document["predecessors"]
    if type(predecessors) is not dict or set(predecessors) != {"c00581a3", "b9d0156"}:
        _fail("predecessors must name exactly the two reference manifests")
    comparison = document["comparison"]
    _exact(comparison, COMPARISON_KEYS, "comparison")
    for key in ("versus_c00581a3", "versus_b9d0156"):
        entry = comparison[key]
        _exact(entry, COMPARISON_ENTRY_KEYS, "comparison " + key)
        _str(entry["reference"], "comparison reference")
        _str(entry["reference"], "comparison reference")
        for count_key in ("reference_dependency_count", "shared_count"):
            _int(entry[count_key], "comparison " + count_key)
        for list_key in ("content_changed_paths", "mode_only_paths", "added_paths", "removed_paths"):
            if type(entry[list_key]) is not list:
                _fail("comparison " + list_key + " must be an array")
    digest = v1.domain_digest_value_g2(
        SOURCE_BINDING_DOMAIN, {k: v for k, v in document.items() if k not in {"manifest_digest", "candidate_self_records"}})
    if document["manifest_digest"] != digest:
        _fail("successor manifest digest does not cover the document")


C00581A3_COMMIT = "c00581a3ac85077cd737e399dda4d7d023f59dfe"
B9D0156_COMMIT = "b9d0156114f148bd38ab8068eebf2674315f18dc"
M9_BASE_COMMIT = "5fd13885defa162725f06c2e1886dae2591e70c9"


def enumerate_git_revision_records(runner: Callable[[Sequence[str], int], Any], rev: str) -> tuple[dict[str, Any], ...]:
    """Enumerate the v2 selector over a committed tree using git objects only."""
    raw = _git_capture(runner, ("git", "ls-tree", "-r", "-z", rev))
    tree: dict[str, str] = {}
    for entry in raw.split(b"\0"):
        if not entry:
            continue
        meta, path_raw = entry.split(b"\t", 1)
        tree[path_raw.decode("utf-8")] = meta.decode("ascii").split()[0]
    selected = select_dependencies(tuple(sorted(path for path, mode in tree.items() if mode != "160000")))
    records = []
    for path in selected:
        blob = _git_capture(runner, ("git", "cat-file", "blob", rev + ":" + path))
        records.append({
            "path": path,
            "type": "file",
            "mode": GIT_TREE_MODE_TO_OCT.get(tree[path], "0o644"),
            "size": len(blob),
            "sha256": hashlib.sha256(blob).hexdigest(),
        })
    return tuple(records)


def read_committed_binding_records(root: Path) -> tuple[dict[str, Any], ...]:
    committed = v1.parse_strict_json_bytes((root / SOURCE_BINDINGS_PATH).read_bytes(), "source bindings v2")
    if type(committed) is not dict or type(committed.get("dependencies")) is not list:
        _fail("committed source binding has no dependency inventory")
    return tuple(sorted((dict(record) for record in committed["dependencies"]), key=lambda record: record["path"]))


# Only G2 candidate paths belong in the untracked inventory.  A worktree also
# carries unrelated in-flight work (other milestones, spikes, notes); binding it
# would make this candidate depend on files it never reads.
CANDIDATE_UNTRACKED_PREFIXES = ("v29/tests/",)
CANDIDATE_UNTRACKED_REVIEW_PREFIXES = ("docs/reviews/v29-g2-", "docs/reviews/v29-a1-", "docs/reviews/v29-a2-")


def is_g2_binding_artifact(path: str) -> bool:
    return path.startswith(("docs/reviews/v29-g2-source-bindings-v2", "docs/reviews/v29-g2-source-bindings-v3"))


def candidate_worktree_drift_paths(paths: Sequence[str]) -> list[str]:
    """Binding artifacts may migrate into the index without changing the candidate drift set."""
    return sorted(path for path in paths if not is_g2_binding_artifact(path))


def is_candidate_untracked(path: str) -> bool:
    """True only for G2 source artifacts, never binding/evidence byproducts."""
    if path.rsplit("/", 1)[-1] == ".DS_Store":
        return False
    if is_g2_binding_artifact(path):
        return False
    return path.startswith(CANDIDATE_UNTRACKED_PREFIXES) or path.startswith(CANDIDATE_UNTRACKED_REVIEW_PREFIXES)


def candidate_untracked_paths(runner: Callable[[Sequence[str], int], Any]) -> list[str]:
    """Untracked candidate paths: G2-scoped, minus artifacts that cannot bind themselves."""
    paths = _git_paths(_git_capture(runner, ("git", "ls-files", "--others", "--exclude-standard", "-z")))
    selected = sorted(path for path in paths
                      if path not in CANDIDATE_ARTIFACT_EXCLUSIONS and is_candidate_untracked(path))
    missing = sorted(CANDIDATE_REQUIRED_UNTRACKED - set(selected))
    if missing:
        raise _failure("source", "source_missing")
    return selected


def untracked_artifact_record(root: Path, relative: str) -> dict[str, Any]:
    """Read one untracked artifact's type, size and digest (never a symlink target)."""
    record = v1._read_source_record(root, relative, executable_input=True)
    return {"path": relative, "type": record["type"], "size": record["size"], "sha256": record["sha256"]}


def candidate_untracked_records(root: Path, runner: Callable[[Sequence[str], int], Any]) -> list[dict[str, Any]]:
    """Untracked candidate artifacts with content identity, not just paths."""
    return sorted((untracked_artifact_record(root, path) for path in candidate_untracked_paths(runner)),
                  key=lambda record: record["path"])


def assert_candidate_records(root: Path, plan: "RunPlan", binding: Mapping[str, Any],
                             run: Callable[..., Any]) -> None:
    """Re-read every candidate self record and untracked artifact and compare bytes.

    Called before the run, after every gate, and again before publishing, so a
    change to any candidate input between enumeration and publication fails the
    run instead of being silently bound.
    """
    if tuple(plan.candidate_paths) != tuple(SUCCESSOR_CANDIDATE_SOURCE_PATHS):
        return
    records = _candidate_records(root, plan.candidate_paths)
    if [dict(record) for record in records] != [dict(record) for record in binding["candidate_self_records"]]:
        raise _failure("source", "source_drift")
    digest = v1.candidate_source_digest_from_records(
        tuple(record for record in records if record["path"] in set(plan.candidate_digest_paths)))
    if digest != binding["candidate_source_digest"]:
        raise _failure("source", "source_drift")
    current = candidate_untracked_records(root, run)
    if [dict(record) for record in current] != [dict(record) for record in binding["candidate"]["untracked_artifact_records"]]:
        raise _failure("source", "source_drift")


def enumerate_candidate_binding(root: Path, runner: Callable[[Sequence[str], int], Any], *,
                                base_commit: str = M9_BASE_COMMIT,
                                candidate_paths: Sequence[str] | None = None) -> dict[str, Any]:
    """Re-enumerate the selector over the current candidate tree and build its binding."""
    if candidate_paths is None:
        candidate_paths = SUCCESSOR_CANDIDATE_SOURCE_PATHS
    head = _git_capture(runner, ("git", "rev-parse", "HEAD")).decode("ascii").strip()
    tree_raw = _git_capture(runner, ("git", "ls-tree", "-r", "-t", "-z", "HEAD"))
    tracked = _git_paths(_git_capture(runner, ("git", "ls-files", "-z")))
    drift = candidate_worktree_drift_paths(
        _git_paths(_git_capture(runner, ("git", "diff", "--name-only", "-z", "HEAD", "--", "."))))
    untracked = candidate_untracked_paths(runner)
    diff_bytes = _git_capture(runner, ("git", "diff", "--", "."))
    untracked_records = [untracked_artifact_record(root, path) for path in untracked]
    dependencies, self_records = enumerate_binding_records(root, tracked, candidate_paths)
    dependency_paths = {record["path"] for record in dependencies}
    dependency_drift = [path for path in drift if path in dependency_paths]
    return build_successor_binding(
        candidate={
            "kind": "working_tree",
            "base_commit": base_commit,
            "head": head,
            "head_tree_digest": v1.head_tree_digest_from_raw(tree_raw),
            "diff_sha256": hashlib.sha256(diff_bytes).hexdigest(),
            "diff_argv": "git diff",
            "worktree_drift_paths": drift,
            "dependency_drift_paths": dependency_drift,
            "untracked_relevant_paths": untracked,
            "untracked_artifact_records": sorted(untracked_records, key=lambda record: record["path"]),
            "mode_basis": MODE_BASIS_FILESYSTEM,
        },
        dependencies=dependencies,
        candidate_self_records=self_records,
        git_modes=git_tree_modes(runner),
        reference_c00581a3=enumerate_git_revision_records(runner, C00581A3_COMMIT),
        reference_b9d0156=read_committed_binding_records(root),
        candidate_paths=candidate_paths, candidate_digest_paths=candidate_paths,
    )


def refresh_successor_binding(document: Mapping[str, Any], dependencies: Sequence[Mapping[str, Any]],
                              self_records: Sequence[Mapping[str, Any]],
                              git_modes: Mapping[str, str],
                              reference_c00581a3: Sequence[Mapping[str, Any]],
                              reference_b9d0156: Sequence[Mapping[str, Any]]) -> tuple[dict[str, Any], list[str]]:
    """Rebuild the binding from freshly read records and report every path that moved.

    The predecessor manifests are inputs, not decoration: passing them keeps
    ``predecessors`` and ``comparison`` identical, so an unchanged tree yields an
    identical ``manifest_digest`` and any real change is attributable.
    """
    candidate_paths, candidate_digest_paths = candidate_layout(document["schema_id"])
    recorded, observed = _record_map(document["dependencies"]), _record_map(dependencies)
    drift = set(recorded) ^ set(observed)
    drift |= {path for path in set(recorded) & set(observed)
              if (recorded[path]["sha256"], recorded[path]["size"], recorded[path]["type"], recorded[path]["mode"])
              != (observed[path]["sha256"], observed[path]["size"], observed[path]["type"], observed[path]["mode"])}
    for recorded_self, observed_self in zip(document["candidate_self_records"], self_records):
        if (recorded_self["path"], recorded_self["sha256"], recorded_self["size"]) != (
                observed_self["path"], observed_self["sha256"], observed_self["size"]):
            drift.add(observed_self["path"])
    if len(document["candidate_self_records"]) != len(self_records):
        drift.add("candidate_self_records")
    rebuilt = build_successor_binding(
        candidate=document["candidate"], dependencies=dependencies, candidate_self_records=self_records,
        git_modes=git_modes, reference_c00581a3=reference_c00581a3,
        reference_b9d0156=reference_b9d0156,
        candidate_paths=candidate_paths, candidate_digest_paths=candidate_digest_paths)
    return rebuilt, sorted(drift)


def write_successor_binding(path: Path, document: Mapping[str, Any]) -> None:
    """Publish a successor binding once, atomically, and never clobber.

    Same discipline as the private result: write a staging file with O_EXCL,
    fsync it, read it back, then link it into place and fsync the directory.  A
    crash can therefore never leave a truncated file that a later run would
    mistake for a published binding.
    """
    payload = canonical_json_bytes(document)
    target = Path(os.path.abspath(os.fspath(path)))
    directory_fd = v1.open_directory_nofollow(target.parent, stage="storage_publish")
    staging = target.name + ".staging"
    created: list[str] = []
    fd = -1
    identity: os.stat_result | None = None
    try:
        try:
            os.stat(target.name, dir_fd=directory_fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise _failure("storage_publish", "already_exists")
        fd = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL | v1.FILE_NOFOLLOW_FLAGS, 0o600,
                     dir_fd=directory_fd)
        created.append(staging)
        identity = os.fstat(fd)
        if not stat.S_ISREG(identity.st_mode) or stat.S_IMODE(identity.st_mode) != 0o600:
            raise _failure("storage_publish", "permission")
        v1._write_all(fd, payload)
        os.fsync(fd)
        if v1._read_private_named(directory_fd, staging, "storage_verify") != payload:
            raise _failure("storage_verify", "readback_mismatch")
        os.link(staging, target.name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd, follow_symlinks=False)
        created.append(target.name)
        os.unlink(staging, dir_fd=directory_fd)
        created.remove(staging)
        if v1._read_private_named(directory_fd, target.name, "storage_verify") != payload:
            raise _failure("storage_verify", "readback_mismatch")
        os.fsync(directory_fd)
    except BaseException as exc:
        for name in reversed(created):
            try:
                if identity is not None:
                    v1.assert_named_inode(directory_fd, name, identity)
                os.unlink(name, dir_fd=directory_fd)
            except (OSError, v1.G2CrossRunError):
                raise _failure("storage_publish", "rollback_failed") from exc
        if isinstance(exc, OSError):
            raise _failure("storage_publish", "io_error") from exc
        raise
    finally:
        if fd >= 0:
            os.close(fd)
        os.close(directory_fd)


M8R_LANE_IDS = tuple(
    f"ready.{kind}.{state}"
    for kind in ("delivery", "dispatch", "inverse", "compensation", "execution", "cleanup", "settlement")
    for state in ("open", "reconciling", "resolved", "accepted_unknown")
) + (
    "debt_barrier.insert_before_barrier",
    "debt_barrier.barrier_before_insert",
    "debt_barrier.resolve_before_barrier",
    "debt_barrier.barrier_before_resolve",
)
M8C_LANE_IDS = (
    "dual_steer.same_key_same_bytes",
    "dual_steer.same_key_different_bytes",
    "dual_steer.different_keys",
    "steer_order.steer_before_barrier",
    "steer_order.barrier_before_steer",
    "steer_order.steer_before_resolve",
    "steer_order.resolve_before_steer",
)
M8C_ENTRY_PATH = "v29/tests/a2_m8c_successor_matrix.py"
M8C_TERMINAL = "[passed] g2-m8c-successor-creation; live=yes; lanes=7; cleanup=pass"
M8C_STATIC_TERMINAL = "[passed] g2-m8c-successor-creation; live=no; lanes=0; cleanup=not_applicable"
M8C_PROFILE = "g4r"
M8C_APPLIED = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13)
M8C_CHECKS = 868
M8C_STATIC_CASES = 56
M8C_ATOMICITY_SUBTEST = 97
M8C_CLUSTER_LABEL = "a2-m8c-fresh"
M8C_SCRIPT_SHA256 = "1d4db9db4801bc2d169c85d04b7b0bd5386c2849f98ed386d7b7be7a38f40baf"
# The live terminal is not enough: the gate must publish the totals that the
# seven lanes were actually checked by, exactly once and in this order.
M8C_EVIDENCE_LINE = ("[evidence] total checks=868 static_cases=56 lanes=7"
                     " clusters_created=1 clusters_destroyed=1 cleanup=pass")
# Statements the pinned script bytes must contain for the declaration to hold:
# the fresh g4r chain, the single a2-m8c-fresh cluster and the 1,2,3,4,5,7..13 chain.
M8C_SCRIPT_ASSERTIONS = (
    'CLUSTER_LABEL = "a2-m8c-fresh"',
    'migrations._load_step_registry(profile="g4r")',
    'migrations.G4R_REQUIRED_VERSIONS',
    '"g4r_fresh_applied"',
)
M8C_SOURCE_NOTE = (
    "declared by the A2 delivery docs/reviews/v29-a2-g2-m8c-successor-matrix-delivery-2026-12-28.md "
    "section 8 and merged byte-identically into this candidate by the coordinator's A2->A1 single-writer "
    "step; the script is present in the working tree but still untracked, so it is bound as an untracked "
    "candidate artifact and becomes a tracked selector dependency only at commit"
)


def assert_m8c_static_terminal(output: str) -> None:
    """The static mode must publish exactly its declared terminal and no lane."""
    lines = [line for line in output.split("\n") if line.strip()]
    if not lines or lines[-1] != M8C_STATIC_TERMINAL:
        _fail("M8-C static terminal mismatch")
    if any(line.startswith("[lane] ") for line in lines):
        _fail("M8-C static mode published live lane evidence")


def assert_m8c_production_chain() -> None:
    """Verify the M8-C profile chain and cluster label from production sources.

    Read from ``v29.migrations`` and the pinned script text rather than from the
    declaration constants, so this cannot agree with itself by construction.
    """
    from v29 import migrations as live_migrations

    registry = live_migrations._load_step_registry(profile=M8C_PROFILE)
    if tuple(sorted(registry.steps)) != M8C_APPLIED:
        _fail("M8-C profile chain does not match the declared applied set")
    if tuple(sorted(live_migrations._application_order(registry))) != M8C_APPLIED:
        _fail("M8-C profile application order does not match the declared applied set")
    if tuple(sorted(live_migrations.G4R_REQUIRED_VERSIONS)) != M8C_APPLIED:
        _fail("M8-C g4r required versions do not match the declared applied set")
    if M8C_PROFILE != "g4r":
        _fail("M8-C profile id drifted")


def assert_m8c_script_identity(raw: bytes) -> None:
    """Cross-check the cluster label and gate label against the script text."""
    text = raw.decode("utf-8")
    if f'CLUSTER_LABEL = "{M8C_CLUSTER_LABEL}"' not in text:
        _fail("M8-C cluster label is not the declared one")
    if f'GATE_LABEL = "{M8C_GATE_LABEL}"' not in text:
        _fail("M8-C gate label is not the declared one")
    if f"live_check(tuple(applied) == migrations.G4R_REQUIRED_VERSIONS" not in text:
        _fail("M8-C script no longer asserts its fresh g4r chain")


def assert_m8c_evidence(output: str) -> None:
    """Require the M8-C totals line, its lane evidence and its cleanup proof."""
    if output.count(M8C_EVIDENCE_LINE) != 1:
        _fail("M8-C gate did not publish its single totals evidence line")
    if M8C_EVIDENCE_LINE not in output.split("\n"):
        _fail("M8-C evidence line is not a whole line")
    position = output.split("\n").index(M8C_EVIDENCE_LINE)
    lanes_after = [line for line in output.split("\n")[position + 1:] if line.startswith("[lane] ")]
    if lanes_after:
        _fail("M8-C lane evidence must precede its totals line")


def assert_m8c_script_bytes(raw: bytes) -> None:
    """The declaration is only meaningful for the exact script that was reviewed."""
    if hashlib.sha256(raw).hexdigest() != M8C_SCRIPT_SHA256:
        _fail("M8-C script digest differs from the declared bytes")
    text = raw.decode("utf-8")
    for statement in M8C_SCRIPT_ASSERTIONS:
        if statement not in text:
            _fail("M8-C script lost a declared assertion: " + statement)
    assert_m8c_script_identity(raw)


def validate_lane_partition(m8r_lanes: Sequence[str], m8c_lanes: Sequence[str]) -> None:
    """Reject a lane inventory that mixes, duplicates or re-partitions R and C.

    The 39 historical cells split 32 (M8-R, g4r readiness/competition) + 7
    (M8-C, successor creation).  A gate may report a subset of its own half and
    nothing else; borrowing C lanes into R evidence (or the reverse) is the
    failure this guard exists for.
    """
    r, c = tuple(m8r_lanes), tuple(m8c_lanes)
    if r != M8R_LANE_IDS:
        _fail("M8-R lane inventory differs from the fixed 32-cell order")
    if c != M8C_LANE_IDS:
        _fail("M8-C lane inventory differs from the fixed 7-cell order")
    if len(set(r)) != len(r) or len(set(c)) != len(c):
        _fail("lane inventory contains duplicates")
    overlap = set(r) & set(c)
    if overlap:
        _fail("M8-R and M8-C lane ids overlap: " + ",".join(sorted(overlap)))
    if len(r) + len(c) != 39:
        _fail("R plus C must cover the historical 39 cells")
    if len([x for x in c if x.startswith("dual_steer.")]) != 3 or len([x for x in c if x.startswith("steer_order.")]) != 4:
        _fail("M8-C must keep its 3+4 split")
    if any(x.startswith(("ready.", "debt_barrier.")) for x in c):
        _fail("M8-C lane outside its namespace")
    if any(x.startswith(("dual_steer.", "steer_order.")) for x in r):
        _fail("M8-R lane outside its namespace")


def validate_m8c_declaration(declared: Mapping[str, Any]) -> None:
    """Validate the declared (not locally reproduced) M8-C binding metadata."""
    required = {"entry_path", "argv", "terminal", "static_terminal", "profile", "applied",
                "checks", "static_cases", "atomicity_subtest", "cluster_label", "script_sha256", "lanes"}
    if set(declared) != required:
        _fail("M8-C declaration has missing or unknown keys")
    if declared["entry_path"] != M8C_ENTRY_PATH or declared["terminal"] != M8C_TERMINAL:
        _fail("M8-C declaration entry/terminal mismatch")
    if declared["static_terminal"] != M8C_STATIC_TERMINAL:
        _fail("M8-C declaration static terminal mismatch")
    if declared["profile"] != M8C_PROFILE or tuple(declared["applied"]) != M8C_APPLIED:
        _fail("M8-C declaration profile/chain mismatch")
    if declared["checks"] != M8C_CHECKS or declared["static_cases"] != M8C_STATIC_CASES:
        _fail("M8-C declaration count mismatch")
    if declared["atomicity_subtest"] != M8C_ATOMICITY_SUBTEST:
        _fail("M8-C declaration atomicity subtest count mismatch")
    if declared["cluster_label"] != M8C_CLUSTER_LABEL or declared["script_sha256"] != M8C_SCRIPT_SHA256:
        _fail("M8-C declaration cluster/script identity mismatch")
    if declared["argv"] != PYTHON_INTERNAL + " " + M8C_ENTRY_PATH + " --live":
        _fail("M8-C declaration argv is not the fixed live invocation")
    validate_lane_partition(M8R_LANE_IDS, tuple(declared["lanes"]))


# ---------------------------------------------------------------------------
# M9 successor revision: scope v3, the two successor gates, and the 22-row run
#
# The frozen v2 constants above keep binding the reviewed b9d0156 candidate.
# This revision adds a second, version-explicit scope that binds the two
# successor parks to their own gates, and a runner that consumes the same eight
# base gates plus the supplemental set plus M8-R (32 typed lanes) and M8-C
# (7 typed lanes).  Nothing here rewrites a v2 pin, result, or matrix.
# ---------------------------------------------------------------------------

SCOPE_V1_PATH = "docs/reviews/v29-g2-core-scope-v1.json"
SCHEMA_ID_SCOPE_V3 = "v29-g2-core-scope-v3"
SCHEMA_ID_CROSS_COVERAGE_V3 = "v29-g2-cross-coverage-v3"
SCOPE_DOMAIN_V3 = b"v29-g2-core-scope-v3"
CROSS_DOMAIN_V3 = b"v29-g2-cross-coverage-v3"
SUCCESSOR_SCOPE_VERSION = 3
SUCCESSOR_SCOPE_PATH = "docs/reviews/v29-g2-core-scope-v3.json"
SUCCESSOR_BINDING_PATH = "docs/reviews/v29-g2-source-bindings-v3-final-r16.json"
# Superseded predecessor of the line above; kept as history and never rewritten:
SUPERSEDED_SUCCESSOR_BINDING_PATH = "docs/reviews/v29-g2-source-bindings-v3.json"
A1_DELIVERY_RECORD_PATH = "docs/reviews/v29-a1-g2-m9-successor-binding-delivery-2026-12-28.md"
G2_CLOSURE_RESULT_PATH = "docs/reviews/v29-g2-closure-result-v3-2026-12-29.md"
CARGO_ENV_PACKAGING_PATH = ".cargo/config.toml"
# Bindings, self-record paths, post-run public records and cargo packaging never
# belong in the untracked candidate inventory. Self-records are pinned separately
# and may migrate between tracked and untracked at commit. Other G2-scoped
# untracked source artifacts are still recorded with type, size and digest.

def successor_binding_exclusions(binding_path: str) -> frozenset[str]:
    """Paths that can never appear in the candidate's own untracked inventory.

    Kept as a function of the published binding path so re-pointing
    ``SUCCESSOR_BINDING_PATH`` at a new revision cannot forget the exclusion and
    trip a spurious source_drift.
    """
    return frozenset({SOURCE_BINDINGS_PATH, binding_path, A1_DELIVERY_RECORD_PATH,
                      G2_CLOSURE_RESULT_PATH, CARGO_ENV_PACKAGING_PATH,
                      SCOPE_PATH, SUCCESSOR_SCOPE_PATH, "v29/g2_cross_coverage_v2.py",
                      "v29/tests/test_g2_successor_binding.py"})


# Frozen at import: the exclusion set is built from the published path once, so a
# later re-pointing (tests, dev loops) cannot desynchronise the two.
PUBLISHED_BINDING_PATH = SUCCESSOR_BINDING_PATH
CANDIDATE_ARTIFACT_EXCLUSIONS = successor_binding_exclusions(PUBLISHED_BINDING_PATH)
# No path is required to remain untracked: scope v3 and the successor tests
# migrate into the tracked set at commit, and are independently required by
# SUCCESSOR_CANDIDATE_SOURCE_PATHS. Requiring them to stay untracked would make
# every committed candidate fail with source_missing.
CANDIDATE_REQUIRED_UNTRACKED = frozenset()
SUCCESSOR_STORAGE_RELATIVE = "v29/.scratch/g2-cross-coverage-v3"
SUCCESSOR_RESULT_SUFFIX = "-cross-coverage-v3.json"
SUCCESSOR_R_ONLY_RESULT_SUFFIX = "-cross-coverage-v3-r-only.json"
SUCCESSOR_CANDIDATE_SOURCE_PATHS = (
    SCOPE_PATH, SUCCESSOR_SCOPE_PATH, "v29/g2_cross_coverage_v2.py", "v29/tests/test_g2_successor_binding.py",
)
M8R_ENTRY_PATH = "v29/tests/test_g2_successor_ready.py"
M8R_TERMINAL = "[passed] g2-successor-ready; live=yes; lanes=32; cleanup=pass"
M8R_STATIC_TERMINAL = "[passed] g2-successor-ready; live=no; lanes=0; cleanup=not_applicable"
M8R_PROFILE = "g4r"
M8R_LANE_COUNT = 32
M8R_ENTRY_SHA256 = "9c08960d8fa3bc12ce421e4e207f6635794894d8ad537697ae449ffec53badb0"
M8C_LANE_COUNT = 7
M8C_GATE_LABEL = "g2-m8c-successor-creation"
# M8-R and M8-C terminals publish typed lane denominators, not case counts; the
# runner therefore records the lane denominator as the gate case count and keeps
# the check totals (M8C_CHECKS / M8C_STATIC_CASES) in the declaration below.
M8R_SPEC = GateSpec(M8R_GATE, "live", M8R_PROFILE, M8R_ENTRY_PATH, M8R_TERMINAL, M8R_LANE_COUNT)
M8C_SPEC = GateSpec(M8C_GATE, "live", M8C_PROFILE, M8C_ENTRY_PATH, M8C_TERMINAL, M8C_LANE_COUNT, tracked_entry=False)
SUCCESSOR_GATE_SPECS = GATE_SPECS + (M8R_SPEC, M8C_SPEC)
SUCCESSOR_R_ONLY_GATE_SPECS = GATE_SPECS + (M8R_SPEC,)
SUCCESSOR_SPEC_BY_GATE = {spec.gate: spec for spec in SUCCESSOR_GATE_SPECS}
SUCCESSOR_FIXED_LANES = {**FIXED_LANES, M8R_GATE: M8R_LANE_IDS, M8C_GATE: M8C_LANE_IDS}
SUCCESSOR_ALLOWED_GATES_BY_ROW = {
    **ALLOWED_GATES_BY_ROW,
    "G2-PARK-SUCCESSOR-READY": ALLOWED_GATES_BY_ROW["G2-PARK-SUCCESSOR-READY"] | {M8R_GATE},
    "G2-PARK-SUCCESSOR-CREATION": ALLOWED_GATES_BY_ROW["G2-PARK-SUCCESSOR-CREATION"] | {M8C_GATE},
}
SUCCESSOR_BINDING_RESULT_RC = {"pass": 11, "partial": 0, "not_run": 4, "not_applicable": 7}
SUCCESSOR_BINDING_RESULT_R_ONLY = {"pass": 10, "partial": 1, "not_run": 4, "not_applicable": 7}


def _scope_schema_for(candidate_paths: Sequence[str]) -> tuple[str, bytes, str, str]:
    """(schema id, digest domain, scope path, expected digest) for a candidate layout."""
    if tuple(candidate_paths) == tuple(SUCCESSOR_CANDIDATE_SOURCE_PATHS):
        return SCHEMA_ID_SCOPE_V3, SCOPE_DOMAIN_V3, SUCCESSOR_SCOPE_PATH, EXPECTED_SCOPE_V3_DIGEST
    return SCHEMA_ID_SCOPE_V2, SCOPE_DOMAIN_V2, SCOPE_PATH, EXPECTED_SCOPE_DIGEST


def scope_manifest_digest_for(scope_spec: tuple[str, bytes, str, str]) -> str:
    """Recompute the bound scope manifest digest from the file the layout names."""
    schema_id, domain, path, expected = scope_spec
    document = v1.parse_strict_json_bytes(Path(path).read_bytes(), "bound scope manifest")
    if document.get("schema_id") != schema_id:
        _fail("bound scope manifest schema mismatch")
    digest = scope_digest(document, domain)
    if digest != expected:
        _fail("bound scope manifest digest mismatch")
    return digest


def candidate_layout(schema_id: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Candidate self-record paths and the subset the candidate digest covers."""
    if schema_id == SUCCESSOR_BINDING_SCHEMA_ID:
        return SUCCESSOR_CANDIDATE_SOURCE_PATHS, SUCCESSOR_CANDIDATE_SOURCE_PATHS
    if schema_id == SCHEMA_ID_SOURCE_BINDINGS_V2:
        return CANDIDATE_SOURCE_PATHS, (SCOPE_PATH,)
    _fail("successor binding schema outside the known revisions")


def successor_scope_plan() -> RunPlan:
    """Plan used to validate the v3 scope alone (no candidate-specific facts)."""
    return RunPlan(
        label="v3", scope_schema_id=SCHEMA_ID_SCOPE_V3, document_schema_id=SCHEMA_ID_CROSS_COVERAGE_V3,
        version=SUCCESSOR_SCOPE_VERSION, scope_path=SUCCESSOR_SCOPE_PATH,
        scope_domain=SCOPE_DOMAIN_V3, document_domain=CROSS_DOMAIN_V3,
        expected_scope_digest=EXPECTED_SCOPE_V3_DIGEST, expected_source_bindings_digest="0" * 64,
        gate_specs=SUCCESSOR_GATE_SPECS, allowed_gates_by_row=SUCCESSOR_ALLOWED_GATES_BY_ROW,
        spec_by_gate=SUCCESSOR_SPEC_BY_GATE, fixed_lanes=SUCCESSOR_FIXED_LANES,
        storage_relative=SUCCESSOR_STORAGE_RELATIVE, result_suffix=SUCCESSOR_RESULT_SUFFIX,
        expected_drift=None, expected_candidate_source_digest=None, expected_assessed_summary=None,
        candidate_paths=SUCCESSOR_CANDIDATE_SOURCE_PATHS, candidate_digest_paths=SUCCESSOR_CANDIDATE_SOURCE_PATHS,
        terminal_prefix="g2_cross_coverage_v3",
    )


def successor_run_plan(binding: Mapping[str, Any], *, r_only: bool) -> RunPlan:
    """Plan that binds one concrete v3 candidate and one R (+C) gate set."""
    validate_successor_binding(binding)
    if binding["schema_id"] != SUCCESSOR_BINDING_SCHEMA_ID or binding["v"] != SUCCESSOR_BINDING_VERSION:
        _fail("successor run plan needs a v3 source binding")
    if tuple(binding["candidate_self_records"][i]["path"] for i in range(len(SUCCESSOR_CANDIDATE_SOURCE_PATHS))) \
            != SUCCESSOR_CANDIDATE_SOURCE_PATHS:
        _fail("successor run plan needs the v3 candidate layout")
    return RunPlan(
        label="v3", scope_schema_id=SCHEMA_ID_SCOPE_V3, document_schema_id=SCHEMA_ID_CROSS_COVERAGE_V3,
        version=SUCCESSOR_SCOPE_VERSION, scope_path=SUCCESSOR_SCOPE_PATH,
        scope_domain=SCOPE_DOMAIN_V3, document_domain=CROSS_DOMAIN_V3,
        expected_scope_digest=EXPECTED_SCOPE_V3_DIGEST, expected_source_bindings_digest=binding["manifest_digest"],
        gate_specs=SUCCESSOR_R_ONLY_GATE_SPECS if r_only else SUCCESSOR_GATE_SPECS,
        allowed_gates_by_row=SUCCESSOR_ALLOWED_GATES_BY_ROW, spec_by_gate=SUCCESSOR_SPEC_BY_GATE,
        fixed_lanes=SUCCESSOR_FIXED_LANES, storage_relative=SUCCESSOR_STORAGE_RELATIVE,
        result_suffix=SUCCESSOR_R_ONLY_RESULT_SUFFIX if r_only else SUCCESSOR_RESULT_SUFFIX,
        expected_drift=frozenset(binding["candidate"]["dependency_drift_paths"]),
        expected_candidate_source_digest=binding["candidate_source_digest"],
        expected_assessed_summary=SUCCESSOR_BINDING_RESULT_R_ONLY if r_only else SUCCESSOR_BINDING_RESULT_RC,
        candidate_paths=SUCCESSOR_CANDIDATE_SOURCE_PATHS, candidate_digest_paths=SUCCESSOR_CANDIDATE_SOURCE_PATHS,
        terminal_prefix="g2_cross_coverage_v3_r_only" if r_only else "g2_cross_coverage_v3",
    )


SUCCESSOR_BINDING_OUTPUT_PREFIX = "docs/reviews/"


def _binding_failure(stage: str, reason: str) -> str:
    return f"g2_successor_binding=fail stage={stage} reason={reason}"


def _binding_summary(document: Mapping[str, Any]) -> str:
    candidate = document["candidate"]
    return ("deps=" + str(len(document["dependencies"]))
            + " binding_set_digest=" + document["binding_set_digest"]
            + " candidate_source_digest=" + document["candidate_source_digest"]
            + " manifest_digest=" + document["manifest_digest"]
            + " head=" + candidate["head"]
            + " diff_sha256=" + candidate["diff_sha256"]
            + " drift=" + str(len(candidate["worktree_drift_paths"]))
            + " untracked=" + str(len(candidate["untracked_relevant_paths"]))
            + " mode_differ=" + str(document["mode_audit"]["differ_count"]))


def build_successor_binding_document(root: Path, run: Callable[..., Any]) -> dict[str, Any]:
    """Enumerate this tree, build the v3 binding, and re-derive it before use."""
    document = enumerate_candidate_binding(root, run)
    validate_successor_binding(document)
    tracked = _git_paths(_git_capture(run, ("git", "ls-files", "-z")))
    dependencies, self_records = enumerate_binding_records(root, tracked, SUCCESSOR_CANDIDATE_SOURCE_PATHS)
    if [dict(r) for r in dependencies] != [dict(r) for r in document["dependencies"]]:
        raise _failure("stability", "source_drift")
    if list(self_records) != list(document["candidate_self_records"]):
        raise _failure("stability", "source_drift")
    rebuilt, drift = refresh_successor_binding(
        document, dependencies, self_records, git_tree_modes(run),
        enumerate_git_revision_records(run, C00581A3_COMMIT), read_committed_binding_records(root))
    if drift:
        raise _failure("stability", "source_drift")
    if rebuilt["manifest_digest"] != document["manifest_digest"]:
        raise _failure("stability", "source_drift")
    return document


def emit_successor_binding_cli(root: Path, rest: Sequence[str]) -> int:
    """CLI: build the v3 binding; publish it exactly once unless --preview is given."""
    preview = "--preview" in rest
    rest = tuple(item for item in rest if item != "--preview")
    if rest and (len(rest) != 1 or not rest[0].startswith(SUCCESSOR_BINDING_OUTPUT_PREFIX)
                 or rest[0].endswith("/") or ".." in rest[0].split("/")):
        print(_binding_failure("preflight", "output_contract"))
        return 1
    if not preview and len(rest) != 1:
        print(_binding_failure("preflight", "output_contract"))
        return 1
    target = root / rest[0] if rest else None
    try:
        from v29.environment_policy import child_environment
        env, _ = child_environment()

        def run(argv: Sequence[str], timeout: float) -> Any:
            return v1.run_bounded_process(argv, cwd=root, env=env, timeout_seconds=timeout)

        if target is not None and (target.exists() or target.is_symlink()):
            raise _failure("storage_prepare", "already_exists")
        document = build_successor_binding_document(root, run)
        if preview:
            print("g2_successor_binding=preview path=" + (rest[0] if rest else "-") + " " + _binding_summary(document))
            return 0
        assert target is not None
        write_successor_binding(target, document)
        print("g2_successor_binding=pass path=" + rest[0] + " " + _binding_summary(document))
        return 0
    except v1.G2CrossRunError as exc:
        print(_binding_failure(exc.stage, exc.reason))
        return 1
    except v1.G2CrossStructureError:
        print(_binding_failure("structure", "schema"))
        return 1
    except v1.G2EvidenceError:
        print(_binding_failure("derive", "validator"))
        return 1


def load_successor_inputs(root: Path, run: Callable[..., Any]) -> tuple[MatrixRowSetG2, Mapping[str, Any], Mapping[str, Any]]:
    """Load and validate the v3 matrix/scope/binding triple (no database access)."""
    matrix = parse_matrix_rows_g2((root / MATRIX_PATH).read_text(encoding="utf-8"))
    if matrix.digest != EXPECTED_MATRIX_DIGEST:
        raise _failure("source", "source_mismatch")
    scope = v1.parse_strict_json_bytes((root / SUCCESSOR_SCOPE_PATH).read_bytes(), "scope v3")
    validate_scope(scope, matrix, successor_scope_plan())
    binding = v1.parse_strict_json_bytes((root / SUCCESSOR_BINDING_PATH).read_bytes(), "source binding v3")
    validate_successor_binding(binding)
    return matrix, scope, binding


def assert_successor_candidate(root: Path, run: Callable[..., Any], scope: Mapping[str, Any],
                               binding: Mapping[str, Any]) -> None:
    """Refuse to run when the published binding no longer describes this tree."""
    head = _git_capture(run, ("git", "rev-parse", "HEAD")).decode("ascii").strip()
    if head != binding["candidate"]["head"]:
        raise _failure("source", "source_drift")
    tracked = _git_paths(_git_capture(run, ("git", "ls-files", "-z")))
    dependencies, self_records = enumerate_binding_records(root, tracked, SUCCESSOR_CANDIDATE_SOURCE_PATHS)
    if [dict(r) for r in dependencies] != [dict(r) for r in binding["dependencies"]]:
        raise _failure("source", "source_drift")
    if list(self_records) != list(binding["candidate_self_records"]):
        raise _failure("source", "source_drift")
    if v1.binding_set_digest_from_records(dependencies) != binding["binding_set_digest"]:
        raise _failure("source", "source_drift")
    drift = candidate_worktree_drift_paths(
        _git_paths(_git_capture(run, ("git", "diff", "--name-only", "-z", "HEAD", "--", "."))))
    if drift != list(binding["candidate"]["worktree_drift_paths"]):
        raise _failure("source", "source_drift")
    dependency_paths = {record["path"] for record in dependencies}
    if [path for path in drift if path in dependency_paths] != list(binding["candidate"]["dependency_drift_paths"]):
        raise _failure("source", "source_drift")
    if candidate_untracked_paths(run) != list(binding["candidate"]["untracked_relevant_paths"]):
        raise _failure("source", "source_drift")
    if [dict(record) for record in candidate_untracked_records(root, run)] != \
            [dict(record) for record in binding["candidate"]["untracked_artifact_records"]]:
        raise _failure("source", "source_drift")
    entry = _record_map(dependencies).get(M8R_ENTRY_PATH)
    if entry is None or entry["sha256"] != M8R_ENTRY_SHA256:
        raise _failure("source", "source_drift")
    assert_m8c_script_bytes((root / M8C_ENTRY_PATH).read_bytes())
    assert_m8c_production_chain()
    static_result = run((PYTHON_INTERNAL, M8C_ENTRY_PATH), LOCAL_PREFLIGHT_TIMEOUT_SECONDS * 4)
    v1.decode_captured_output(static_result, "source")
    if static_result.exit_code != 0:
        raise _failure("source", "output_contract")
    try:
        assert_m8c_static_terminal(v1.decode_captured_output(static_result, "source"))
    except v1.G2EvidenceError as exc:
        raise _failure("source", "output_contract") from exc
    v1_scope = v1.parse_strict_json_bytes((root / SCOPE_V1_PATH).read_bytes(), "scope v1")
    if v1.domain_digest_value_g2(v1.SCOPE_DOMAIN_V1, v1_scope) != scope["v1_scope_digest"]:
        raise _failure("source", "source_mismatch")
    if expected_lanes_for_gate(scope, M8R_GATE) != tuple(sorted(M8R_LANE_IDS)):
        raise _failure("source", "output_contract")
    if expected_lanes_for_gate(scope, M8C_GATE) != tuple(sorted(M8C_LANE_IDS)):
        raise _failure("source", "output_contract")
    validate_lane_partition(M8R_LANE_IDS, M8C_LANE_IDS)


def run_successor_cli(root: Path, *, r_only: bool) -> int:
    """CLI: run the M9 revision and derive the 22 rows from R (+C) evidence."""
    prefix = "g2_cross_coverage_v3_r_only" if r_only else "g2_cross_coverage_v3"
    try:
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

        matrix, scope, binding = load_successor_inputs(root, run)
        plan = successor_run_plan(binding, r_only=r_only)
        assert_successor_candidate(root, run, scope, binding)

        def snapshot() -> SourceSnapshot:
            return collect_source(root, run)

        static = v1.load_real_static_context()
        hooks = {"clock": lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                 "uuid": lambda: str(uuid_module.uuid4()), "snapshot": snapshot, "run": run,
                 "pair_validator": v1.make_real_pair_validator(static),
                 "ignored": lambda: run(("git", "check-ignore", "-q", plan.storage_relative), LOCAL_PREFLIGHT_TIMEOUT_SECONDS).exit_code == 0}
        line, _ = execute(root, matrix, scope, binding, hooks, plan)
        print(line)
        return 0
    except KeyboardInterrupt:
        print(f"{prefix}=fail stage=preflight reason=interrupted")
        return 130
    except v1.G2CrossRunError as exc:
        print(f"{prefix}={'not_run' if exc.reason == 'postgresql_unavailable' else 'fail'} stage={exc.stage} reason={exc.reason}")
        return 2 if exc.reason == "postgresql_unavailable" else 130 if exc.reason == "interrupted" else 1
    except v1.G2CrossStructureError:
        print(f"{prefix}=fail stage=structure reason=schema")
        return 1
    except v1.G2EvidenceError:
        print(f"{prefix}=fail stage=derive reason=evidence")
        return 1
    except Exception:
        print(f"{prefix}=fail stage=derive reason=validator")
        return 1


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    if sys.argv[1:2] == ["--emit-successor-binding"]:
        return emit_successor_binding_cli(root, sys.argv[2:])
    if sys.argv[1:2] == ["--successor"]:
        rest = sys.argv[2:]
        if rest not in ([], ["--r-only"]):
            print("g2_cross_coverage_v3=fail stage=preflight reason=output_contract")
            return 1
        return run_successor_cli(root, r_only=rest == ["--r-only"])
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
