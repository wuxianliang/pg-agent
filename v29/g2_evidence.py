"""Pure V29 G2 migration receipt and coverage evidence primitives.

This module deliberately has no database, subprocess, environment, or file I/O.
Callers supply every observed value explicitly; validators compare a document
against an expected-evidence context rather than trusting self-declared content.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping, Sequence

from v29.contracts.envelope import canonical_json_bytes

SCHEMA_ID_RECEIPT_G2 = "v29-g2-receipt-v1"
SCHEMA_ID_COVERAGE_G2 = "v29-g2-coverage-v1"

RECEIPT_DOMAIN_G2 = b"v29.g2.receipt.v1"
COVERAGE_DOMAIN_G2 = b"v29.g2.coverage.v1"
CLEANUP_PROOF_DOMAIN_G2 = b"v29.g2.cleanup-proof.v1"
FUNCTION_INVENTORY_DOMAIN_G2 = b"v29.g2.function-inventory.v1"
ACL_INVENTORY_DOMAIN_G2 = b"v29.g2.acl-inventory.v1"
MATRIX_ROW_SET_DOMAIN_G2 = b"v29.g2.matrix-rows.v1"
GATE_SET_DOMAIN_G2 = b"v29.g2.gate-set.v1"

MATRIX_PATH_G2 = "docs/reviews/v29-g2-conformance-matrix.md"
MATRIX_PARSER_VERSION_G2 = "v29-g2-matrix-rows-v1"
G2_COMMAND = ["uv", "run", "--frozen", "python", "-m", "v29.migrations", "accept", "--profile", "g2"]
G2_GENERATION_COMMAND = "uv run --frozen python tools/compose_schema_v2.py --check"
G2_PROFILE = "g2"
G2_GATE = "G2"
G2_NOTES = "This is migration/B7 evidence, not complete G2 closure and not vector credit."

G2_APPLIED_VERSIONS = [1, 2, 3, 4, 5, 7]
G2_RESERVED_HOLE_VERSIONS = [6]
G2_LEDGER_ROWS = 6
G2_SERVER_VERSION_NUM = 180004
G2_COMPOSED_FUNCTION_COUNT = 175
G2_DECLARED_FUNCTION_COUNT = 174
G2_STUB_REPLACEMENTS = ["debt_resolve"]
G2_TOTAL_GATE_CASES = 2585

RECEIPT_VERDICTS_G2 = frozenset({"pass_green", "fail_red", "not_run"})
GATE_RESULTS_G2 = frozenset({"pass", "fail", "not_run"})
MATRIX_RESULTS_G2 = frozenset({"pass", "partial", "not_run", "not_applicable"})
MATRIX_RULES_G2 = frozenset({"not_applicable", "none", "all", "partial", "receipt"})
COVERAGE_VERDICTS_G2 = frozenset({"complete", "incomplete"})

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
UUID_LOWER_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)
RFC3339_Z_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
ROW_ID_RE = re.compile(r"^[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?$")
QUALIFIED_FUNCTION_RE = re.compile(r"^v29_(?:cordis|exec)\.[a-z_][a-z0-9_]*$")
SCHEMA_NAME_RE = re.compile(r"^v29_(?:cordis|exec)$")
ACL_OBJECT_TYPES_G2 = frozenset({"schema", "table", "function"})
REPOSITORY_PATH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./#-]*$")


class G2EvidenceError(ValueError):
    """Base class for G2 evidence contract failures."""


class G2StructureError(G2EvidenceError):
    """A document or expected context has malformed structure or typing."""


class MatrixParseError(G2EvidenceError):
    """The marked conformance matrix row set is malformed or incomplete."""


@dataclass(frozen=True)
class GateSpecG2:
    name: str
    command: str
    accepted_cases: int
    source_path: str

    @property
    def command_argv(self) -> tuple[str, ...]:
        return tuple(self.command.split(" "))


G2_GATE_SPECS: tuple[GateSpecG2, ...] = (
    GateSpecG2("kernel", "uv run --frozen python v29/tests/test_cordis_b5_kernel.py", 96, "v29/tests/test_cordis_b5_kernel.py"),
    GateSpecG2("install", "uv run --frozen python v29/tests/test_cordis_install.py", 188, "v29/tests/test_cordis_install.py"),
    GateSpecG2("pin", "uv run --frozen python v29/tests/test_cordis_pin.py", 82, "v29/tests/test_cordis_pin.py"),
    GateSpecG2("inverse", "uv run --frozen python v29/tests/test_cordis_inverse.py", 405, "v29/tests/test_cordis_inverse.py"),
    GateSpecG2("events", "uv run --frozen python v29/tests/test_cordis_events.py", 1162, "v29/tests/test_cordis_events.py"),
    GateSpecG2("debt", "uv run --frozen python v29/tests/test_cordis_debt.py", 136, "v29/tests/test_cordis_debt.py"),
    GateSpecG2("concurrency", "uv run --frozen python v29/tests/test_cordis_concurrency.py", 493, "v29/tests/test_cordis_concurrency.py"),
    GateSpecG2("operator", "uv run --frozen python v29/tests/test_cordis_operator.py", 23, "v29/tests/test_cordis_operator.py"),
)
G2_GATE_NAMES = tuple(spec.name for spec in G2_GATE_SPECS)
G2_GATE_SPEC_BY_NAME = {spec.name: spec for spec in G2_GATE_SPECS}

G2_V24_GENERATION_SQL_INPUTS = tuple(
    f"v24/cordis/sql/{name}"
    for name in (
        "00_schema.sql",
        "10_installs.sql",
        "11_scopes.sql",
        "12_fibers.sql",
        "13_episodes.sql",
        "14_contributions.sql",
        "15_pins.sql",
        "16_runs.sql",
        "17_effects.sql",
        "18_events.sql",
        "19_requests.sql",
        "20_relations.sql",
        "30_triggers.sql",
        "40_advance.sql",
        "41_lifecycle.sql",
        "42_teardown.sql",
        "43_loop.sql",
        "44_events.sql",
        "50_permissions.sql",
    )
)

G2_REQUIRED_ARTIFACT_PATHS = tuple(
    dict.fromkeys(
        (
            "v29/migrations.py",
            "v29/g2_evidence.py",
            "v29/cordis/schema_v2.sql",
            "v29/cordis/guarded_ddl_manifest.json",
            "v29/cordis/schema_v2_base.sql",
            "v29/cordis/schema_v2_adaptations.sql",
            "tools/compose_schema_v2.py",
            "tools/port_v24_cordis.py",
            "tools/cordis_v2_ports.txt",
            *G2_V24_GENERATION_SQL_INPUTS,
            *(spec.source_path for spec in G2_GATE_SPECS),
            "v29/tests/cordis_b5_fixture.py",
        )
    )
)

RECEIPT_KEYS = frozenset({
    "schema_id", "v", "gate", "profile", "run_id", "started_at", "finished_at", "command",
    "verdict", "postgres", "migrations", "generation", "function_inventory", "acl_inventory",
    "cleanup_proof", "gates", "gate_set_digest", "artifact_digests", "external_io_count",
    "retry_count", "notes", "receipt_digest",
})
POSTGRES_KEYS = frozenset({"server_version_num", "major_ok", "connection", "dsn_recorded"})
MIGRATIONS_KEYS = frozenset({
    "applied_versions", "reserved_hole_versions", "reserved_hole_unmarked", "topological_order",
    "ledger_rows", "replay_idempotent", "steps",
})
MIGRATION_STEP_KEYS = frozenset({"version", "name", "step_sha256", "depends_on"})
GENERATION_KEYS = frozenset({
    "command", "result", "schema_v2_sha256", "manifest_sha256", "step_sha256",
    "function_count", "declared_function_count", "stub_replacements",
})
FUNCTION_INVENTORY_KEYS = frozenset({
    "rows", "row_count", "declared_count", "stub_replacement_count", "live_count", "inventory_digest",
})
FUNCTION_ROW_KEYS = frozenset({
    "qualified_name", "identity_arguments", "owner", "security_mode", "proconfig", "prosrc_sha256",
})
ACL_INVENTORY_KEYS = frozenset({"rows", "row_count", "inventory_digest"})
ACL_ROW_KEYS = frozenset({
    "object_type", "qualified_name", "identity_arguments", "owner", "grantor", "grantee",
    "privilege", "grantable",
})
CLEANUP_PROOF_KEYS = frozenset({
    "pg_ctl_returncode", "postmaster_pid_absent", "root_removed", "socket_removed", "destroyed", "proof_digest",
})
GATE_ENTRY_KEYS = frozenset({"name", "command", "result", "exit_code", "case_count", "source_sha256"})

COVERAGE_KEYS = frozenset({
    "schema_id", "v", "gate", "profile", "run_id", "started_at", "finished_at", "command",
    "matrix_path", "parser_version", "matrix_row_set_digest", "rows", "summary", "missing",
    "incomplete", "verdict", "gate_set_digest", "guarded_step_digest", "function_inventory_digest",
    "acl_inventory_digest", "cleanup_proof_digest", "receipt_digest", "coverage_digest",
})
COVERAGE_ROW_KEYS = frozenset({
    "row_id", "section", "criterion", "source", "coverage_rule", "evidence_gates", "result",
})
COVERAGE_SUMMARY_KEYS = frozenset({"total", "pass", "partial", "not_run", "not_applicable"})

EXPECTED_CONTEXT_KEYS = frozenset({
    "migration_steps", "generation", "function_rows", "function_live_count", "acl_rows",
    "artifact_digests", "matrix_rows", "matrix_row_set_digest",
})
EXPECTED_GENERATION_KEYS = frozenset({"schema_v2_sha256", "manifest_sha256", "step_sha256"})

MATRIX_HEADER = ["row_id", "section", "criterion", "source", "coverage_rule", "evidence_gates", "declared_result"]
MATRIX_SECTIONS = frozenset({"3", "4", "4e.1"})
HEADING_RE = re.compile(r"^#{2,6}\s+([0-9]+[a-z]?(?:\.[0-9]+)?)(?:\.|\s|$)")


@dataclass(frozen=True)
class MatrixRowG2:
    row_id: str
    section: str
    criterion: str
    source: str
    coverage_rule: str
    evidence_gates: tuple[str, ...]
    declared_result: str

    def canonical(self) -> dict[str, Any]:
        return {
            "row_id": self.row_id,
            "section": self.section,
            "criterion": self.criterion,
            "source": self.source,
            "coverage_rule": self.coverage_rule,
            "evidence_gates": list(self.evidence_gates),
            "declared_result": self.declared_result,
        }


@dataclass(frozen=True)
class MatrixRowSetG2:
    rows: tuple[MatrixRowG2, ...]

    def canonical_rows(self) -> list[dict[str, Any]]:
        return [row.canonical() for row in self.rows]

    @property
    def digest(self) -> str:
        return matrix_row_set_digest_g2(self.rows)


@dataclass(frozen=True)
class GateOutputClassificationG2:
    result: str
    case_count: int | None
    vectors_pass: int | None
    passed_lines: int
    reason: str


def _fail(label: str) -> None:
    raise G2StructureError(label)


def require_exact_keys(
    value: Any,
    required: frozenset[str],
    label: str,
    optional: frozenset[str] = frozenset(),
) -> None:
    if type(value) is not dict:
        raise G2StructureError(f"{label} is not an object")
    actual = set(value)
    missing = sorted(set(required) - actual)
    extra = sorted(actual - set(required) - set(optional))
    if missing:
        raise G2StructureError(f"{label} missing keys: {', '.join(missing)}")
    if extra:
        raise G2StructureError(f"{label} unknown keys: {', '.join(extra)}")


def require_type(value: Any, expected_type: type, label: str) -> None:
    if type(value) is not expected_type:
        raise G2StructureError(f"{label} is not {expected_type.__name__}")


def require_bool(value: Any, label: str) -> None:
    if type(value) is not bool:
        raise G2StructureError(f"{label} is not bool")


def require_int(value: Any, label: str) -> None:
    if type(value) is not int:
        raise G2StructureError(f"{label} is not int")


def require_str(value: Any, label: str, *, nonempty: bool = True) -> None:
    if type(value) is not str or (nonempty and not value):
        raise G2StructureError(f"{label} is not a non-empty string")


def require_sha256(value: Any, label: str) -> None:
    if type(value) is not str or SHA256_RE.fullmatch(value) is None:
        raise G2StructureError(f"{label} is not lowercase sha256 hex")


def require_string_list(value: Any, label: str, *, allow_empty: bool = True) -> None:
    if type(value) is not list or any(type(item) is not str for item in value):
        raise G2StructureError(f"{label} is not a string array")
    if not allow_empty and not value:
        raise G2StructureError(f"{label} must not be empty")


def domain_digest_value_g2(domain: bytes, value: Any) -> str:
    return hashlib.sha256(domain + b"\x00" + canonical_json_bytes(value)).hexdigest()


def domain_digest_g2(domain: bytes, document: Mapping[str, Any], excluded_key: str) -> str:
    without_digest = {key: value for key, value in document.items() if key != excluded_key}
    return domain_digest_value_g2(domain, without_digest)


def matrix_row_set_digest_g2(rows: Sequence[MatrixRowG2]) -> str:
    return domain_digest_value_g2(MATRIX_ROW_SET_DOMAIN_G2, [row.canonical() for row in rows])


def function_inventory_digest_g2(rows: Sequence[Mapping[str, Any]]) -> str:
    return domain_digest_value_g2(FUNCTION_INVENTORY_DOMAIN_G2, list(rows))


def acl_inventory_digest_g2(rows: Sequence[Mapping[str, Any]]) -> str:
    return domain_digest_value_g2(ACL_INVENTORY_DOMAIN_G2, list(rows))


def gate_set_digest_g2(gates: Sequence[Mapping[str, Any]]) -> str:
    return domain_digest_value_g2(GATE_SET_DOMAIN_G2, list(gates))


def cleanup_proof_digest_g2(cleanup_proof: Mapping[str, Any]) -> str:
    return domain_digest_g2(CLEANUP_PROOF_DOMAIN_G2, cleanup_proof, "proof_digest")


def _jsonish(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _jsonish(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonish(item) for item in value]
    return copy.deepcopy(value)


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        raise MatrixParseError("matrix table row does not use explicit leading and trailing pipes")
    return [cell.strip() for cell in stripped[1:-1].split("|")]


def _is_table_separator(cells: Sequence[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) is not None for cell in cells)


def _parse_gate_binding_cell(value: str, row_id: str) -> tuple[str, ...]:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise MatrixParseError(f"matrix row {row_id} has malformed evidence_gates JSON") from exc
    if type(parsed) is not list or any(type(item) is not str or not item for item in parsed):
        raise MatrixParseError(f"matrix row {row_id} evidence_gates is not a string array")
    if len(set(parsed)) != len(parsed):
        raise MatrixParseError(f"matrix row {row_id} repeats an evidence gate")
    unknown = sorted(set(parsed) - set(G2_GATE_NAMES))
    if unknown:
        raise MatrixParseError(f"matrix row {row_id} references unknown gates: {', '.join(unknown)}")
    return tuple(parsed)


def _validate_matrix_row(row: MatrixRowG2) -> None:
    if ROW_ID_RE.fullmatch(row.row_id) is None:
        raise MatrixParseError(f"matrix row id {row.row_id!r} is malformed")
    if row.section not in MATRIX_SECTIONS:
        raise MatrixParseError(f"matrix row {row.row_id} has unsupported section {row.section!r}")
    if not row.criterion:
        raise MatrixParseError(f"matrix row {row.row_id} has an empty criterion")
    if not row.source:
        raise MatrixParseError(f"matrix row {row.row_id} has an empty source")
    if row.coverage_rule not in MATRIX_RULES_G2:
        raise MatrixParseError(f"matrix row {row.row_id} has unknown coverage rule {row.coverage_rule!r}")
    if row.declared_result not in MATRIX_RESULTS_G2:
        raise MatrixParseError(f"matrix row {row.row_id} has unknown declared result {row.declared_result!r}")
    if len(set(row.evidence_gates)) != len(row.evidence_gates):
        raise MatrixParseError(f"matrix row {row.row_id} repeats an evidence gate")
    unknown = sorted(set(row.evidence_gates) - set(G2_GATE_NAMES))
    if unknown:
        raise MatrixParseError(f"matrix row {row.row_id} references unknown gates: {', '.join(unknown)}")

    if row.section == "3":
        if row.coverage_rule != "not_applicable" or row.declared_result != "not_applicable":
            raise MatrixParseError(f"matrix row {row.row_id} is a §3 non-claim but is not marked not_applicable")
        if row.evidence_gates:
            raise MatrixParseError(f"matrix row {row.row_id} is not_applicable but carries gate evidence")
        return

    if row.coverage_rule == "not_applicable" or row.declared_result == "not_applicable":
        raise MatrixParseError(f"matrix row {row.row_id} misuses not_applicable outside §3")
    if row.coverage_rule == "none" and row.evidence_gates:
        raise MatrixParseError(f"matrix row {row.row_id} uses rule none with gate evidence")
    if row.coverage_rule in {"all", "partial"} and not row.evidence_gates:
        raise MatrixParseError(f"matrix row {row.row_id} uses rule {row.coverage_rule} without gates")
    if row.coverage_rule == "receipt":
        if row.section != "4":
            raise MatrixParseError(f"matrix row {row.row_id} misuses the receipt rule outside direct §4")
        if row.evidence_gates != G2_GATE_NAMES:
            raise MatrixParseError(f"matrix row {row.row_id} receipt rule must bind all eight gates in order")


def parse_matrix_rows_g2(matrix_text: str) -> MatrixRowSetG2:
    """Parse the explicit machine-readable §3/§4/§4e.1 marked row tables.

    Unmarked criterion tables and absent marked sections fail closed. Evidence
    appendices and prose outside those marked rows are deliberately outside the
    row-set digest, avoiding the coverage/matrix digest cycle.
    """
    if type(matrix_text) is not str or not matrix_text:
        raise MatrixParseError("matrix input is not non-empty text")
    lines = matrix_text.splitlines()
    rows: list[MatrixRowG2] = []
    sections_seen: set[str] = set()
    current_section: str | None = None
    unmarked_section3_bullets = False
    unmarked_criterion_table = False
    index = 0
    in_fence = False
    while index < len(lines):
        line = lines[index]
        if line.strip().startswith("```"):
            in_fence = not in_fence
            index += 1
            continue
        if in_fence:
            index += 1
            continue
        heading = HEADING_RE.match(line)
        if heading is not None:
            current_section = heading.group(1)
            index += 1
            continue
        if current_section == "3" and line.startswith("- "):
            unmarked_section3_bullets = True
        if not line.lstrip().startswith("|"):
            index += 1
            continue

        header = _split_table_row(line)
        if header != MATRIX_HEADER:
            if (
                current_section is not None
                and current_section.startswith("4")
                and any("criterion" in cell.lower() for cell in header)
            ):
                unmarked_criterion_table = True
            index += 1
            continue
        if current_section not in MATRIX_SECTIONS:
            raise MatrixParseError(f"marked matrix row table appears in unsupported section {current_section!r}")
        if index + 1 >= len(lines) or not lines[index + 1].lstrip().startswith("|"):
            raise MatrixParseError(f"marked matrix row table in section {current_section} lacks a separator")
        separator = _split_table_row(lines[index + 1])
        if len(separator) != len(MATRIX_HEADER) or not _is_table_separator(separator):
            raise MatrixParseError(f"marked matrix row table in section {current_section} has a malformed separator")
        index += 2
        table_rows = 0
        while index < len(lines) and lines[index].lstrip().startswith("|"):
            cells = _split_table_row(lines[index])
            if len(cells) != len(MATRIX_HEADER):
                raise MatrixParseError(f"matrix row in section {current_section} has the wrong cell count")
            row_id, section, criterion, source, coverage_rule, gates_text, declared_result = cells
            gates = _parse_gate_binding_cell(gates_text, row_id or "<missing-id>")
            row = MatrixRowG2(
                row_id=row_id,
                section=section,
                criterion=criterion,
                source=source,
                coverage_rule=coverage_rule,
                evidence_gates=gates,
                declared_result=declared_result,
            )
            if section != current_section:
                raise MatrixParseError(f"matrix row {row_id or '<missing-id>'} section cell does not match its Markdown section")
            _validate_matrix_row(row)
            rows.append(row)
            table_rows += 1
            index += 1
        if table_rows == 0:
            raise MatrixParseError(f"marked matrix row table in section {current_section} has no rows")
        sections_seen.add(current_section)

    if unmarked_section3_bullets:
        raise MatrixParseError("§3 contains unmarked non-claim bullet rows")
    if unmarked_criterion_table:
        raise MatrixParseError("§4 contains an unmarked criterion table")
    missing_sections = sorted(MATRIX_SECTIONS - sections_seen)
    if missing_sections:
        raise MatrixParseError("marked matrix rows missing for sections: " + ", ".join(missing_sections))
    ids = [row.row_id for row in rows]
    duplicates = sorted({row_id for row_id in ids if ids.count(row_id) > 1})
    if duplicates:
        raise MatrixParseError("duplicate matrix row ids: " + ", ".join(duplicates))
    receipt_rows = [row.row_id for row in rows if row.coverage_rule == "receipt"]
    if len(receipt_rows) != 1:
        raise MatrixParseError("marked matrix rows must contain exactly one reserved receipt-rule row")
    return MatrixRowSetG2(tuple(rows))


def _matrix_row_from_mapping(value: Mapping[str, Any]) -> MatrixRowG2:
    require_exact_keys(
        dict(value),
        frozenset({"row_id", "section", "criterion", "source", "coverage_rule", "evidence_gates", "declared_result"}),
        "expected matrix row",
    )
    for key in ("row_id", "section", "criterion", "source", "coverage_rule", "declared_result"):
        require_str(value[key], "expected matrix row " + key)
    require_string_list(value["evidence_gates"], "expected matrix row evidence_gates")
    row = MatrixRowG2(
        row_id=value["row_id"],
        section=value["section"],
        criterion=value["criterion"],
        source=value["source"],
        coverage_rule=value["coverage_rule"],
        evidence_gates=tuple(value["evidence_gates"]),
        declared_result=value["declared_result"],
    )
    _validate_matrix_row(row)
    return row


def green_gate_results_g2() -> dict[str, str]:
    return {spec.name: "pass" for spec in G2_GATE_SPECS}


def derive_matrix_results_g2(
    row_set: MatrixRowSetG2,
    gate_results: Mapping[str, str],
    *,
    receipt_ready: bool,
) -> tuple[str, ...]:
    """Derive row results from bindings and compare them to declared results."""
    if type(receipt_ready) is not bool:
        raise MatrixParseError("receipt_ready is not bool")
    if type(gate_results) is not dict:
        raise MatrixParseError("gate_results is not an object")
    if any(type(name) is not str for name in gate_results):
        raise MatrixParseError("gate results contain a non-string gate name")
    unknown = sorted(set(gate_results) - set(G2_GATE_NAMES))
    missing = sorted(set(G2_GATE_NAMES) - set(gate_results))
    if unknown:
        raise MatrixParseError("gate results contain unknown gates: " + ", ".join(unknown))
    if missing:
        raise MatrixParseError("gate results are missing gates: " + ", ".join(missing))
    bad = sorted(name for name, result in gate_results.items() if type(result) is not str or result not in GATE_RESULTS_G2)
    if bad:
        raise MatrixParseError("gate results have malformed results for: " + ", ".join(bad))
    failed = sorted(name for name, result in gate_results.items() if result == "fail")
    if failed:
        raise MatrixParseError("failed gates abort green evidence derivation: " + ", ".join(failed))

    derived: list[str] = []
    for row in row_set.rows:
        if row.coverage_rule == "not_applicable":
            result = "not_applicable"
        elif row.coverage_rule == "none":
            result = "not_run"
        elif row.coverage_rule == "all":
            result = "not_run" if any(gate_results[gate] == "not_run" for gate in row.evidence_gates) else "pass"
        elif row.coverage_rule == "partial":
            result = "not_run" if any(gate_results[gate] == "not_run" for gate in row.evidence_gates) else "partial"
        elif row.coverage_rule == "receipt":
            all_green = all(gate_results[gate] == "pass" for gate in G2_GATE_NAMES)
            result = "pass" if receipt_ready and all_green else "not_run"
        else:
            raise MatrixParseError(f"matrix row {row.row_id} has unknown coverage rule")
        if result != row.declared_result:
            raise MatrixParseError(
                f"matrix row {row.row_id} declares {row.declared_result} but derives {result}"
            )
        derived.append(result)
    return tuple(derived)


def build_coverage_rows_g2(
    row_set: MatrixRowSetG2,
    gate_results: Mapping[str, str],
    *,
    receipt_ready: bool,
) -> list[dict[str, Any]]:
    results = derive_matrix_results_g2(row_set, gate_results, receipt_ready=receipt_ready)
    return [
        {
            "row_id": row.row_id,
            "section": row.section,
            "criterion": row.criterion,
            "source": row.source,
            "coverage_rule": row.coverage_rule,
            "evidence_gates": list(row.evidence_gates),
            "result": result,
        }
        for row, result in zip(row_set.rows, results)
    ]


def _function_sort_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return (str(row.get("qualified_name", "")), str(row.get("identity_arguments", "")))


def _acl_sort_key(row: Mapping[str, Any]) -> tuple[str, str, str, str, str, str]:
    identity_arguments = row.get("identity_arguments")
    return (
        str(row.get("object_type", "")),
        str(row.get("qualified_name", "")),
        "" if identity_arguments is None else str(identity_arguments),
        str(row.get("grantor", "")),
        str(row.get("grantee", "")),
        str(row.get("privilege", "")),
    )


def _validate_function_row(row: Any, label: str) -> None:
    require_exact_keys(row, FUNCTION_ROW_KEYS, label)
    require_str(row["qualified_name"], label + " qualified_name")
    if QUALIFIED_FUNCTION_RE.fullmatch(row["qualified_name"]) is None:
        raise G2StructureError(label + " qualified_name is outside v29_cordis/v29_exec")
    require_type(row["identity_arguments"], str, label + " identity_arguments")
    require_str(row["owner"], label + " owner")
    require_str(row["security_mode"], label + " security_mode")
    if row["security_mode"] not in {"invoker", "definer"}:
        raise G2StructureError(label + " security_mode is outside the closed set")
    require_string_list(row["proconfig"], label + " proconfig")
    if row["proconfig"] != sorted(row["proconfig"]) or len(set(row["proconfig"])) != len(row["proconfig"]):
        raise G2StructureError(label + " proconfig is not normalized sorted unique text")
    require_sha256(row["prosrc_sha256"], label + " prosrc_sha256")


def _validate_acl_row(row: Any, label: str) -> None:
    require_exact_keys(row, ACL_ROW_KEYS, label)
    require_str(row["object_type"], label + " object_type")
    if row["object_type"] not in ACL_OBJECT_TYPES_G2:
        raise G2StructureError(label + " object_type is outside the effective ACL inventory")
    require_str(row["qualified_name"], label + " qualified_name")
    if row["object_type"] == "schema":
        if SCHEMA_NAME_RE.fullmatch(row["qualified_name"]) is None:
            raise G2StructureError(label + " schema name is outside v29_cordis/v29_exec")
        if row["identity_arguments"] is not None:
            raise G2StructureError(label + " schema row carries function identity arguments")
    elif row["object_type"] == "table":
        if QUALIFIED_FUNCTION_RE.fullmatch(row["qualified_name"]) is None:
            raise G2StructureError(label + " table name is outside v29_cordis/v29_exec")
        if row["identity_arguments"] is not None:
            raise G2StructureError(label + " table row carries function identity arguments")
    else:
        if QUALIFIED_FUNCTION_RE.fullmatch(row["qualified_name"]) is None:
            raise G2StructureError(label + " function name is outside v29_cordis/v29_exec")
        require_type(row["identity_arguments"], str, label + " identity_arguments")
    for key in ("owner", "grantor", "grantee", "privilege"):
        require_str(row[key], label + " " + key)
    require_bool(row["grantable"], label + " grantable")
    if row["grantable"] is True and row["grantee"] != row["owner"]:
        raise G2StructureError(label + " non-owner grant carries GRANT OPTION")


def _validate_repository_relative_path(value: Any, label: str) -> None:
    require_str(value, label)
    if (
        value.startswith("/")
        or "\\" in value
        or ".." in value.split("/")
        or REPOSITORY_PATH_RE.fullmatch(value) is None
    ):
        raise G2StructureError(label + " is not a safe repository-relative path")


def _validate_artifact_digests(value: Any, label: str) -> None:
    require_type(value, dict, label)
    for path, digest in value.items():
        _validate_repository_relative_path(path, label + " key")
        require_sha256(digest, label + " value")
    missing = sorted(set(G2_REQUIRED_ARTIFACT_PATHS) - set(value))
    extra = sorted(set(value) - set(G2_REQUIRED_ARTIFACT_PATHS))
    if missing:
        raise G2StructureError(label + " missing required artifact paths: " + ", ".join(missing))
    if extra:
        raise G2StructureError(label + " has unknown artifact paths: " + ", ".join(extra))


def validate_expected_context_g2(context: Any) -> None:
    require_exact_keys(context, EXPECTED_CONTEXT_KEYS, "G2 expected context")

    steps = context["migration_steps"]
    if type(steps) is not list or len(steps) != len(G2_APPLIED_VERSIONS):
        raise G2StructureError("expected migration_steps does not have exactly six entries")
    if [step.get("version") if type(step) is dict else None for step in steps] != G2_APPLIED_VERSIONS:
        raise G2StructureError("expected migration_steps are not in topological version order 1,2,3,4,5,7")
    prior: set[int] = set()
    for index, step in enumerate(steps):
        require_exact_keys(step, MIGRATION_STEP_KEYS, "expected migration step")
        require_int(step["version"], "expected migration step version")
        require_str(step["name"], "expected migration step name")
        require_sha256(step["step_sha256"], "expected migration step digest")
        if type(step["depends_on"]) is not list or any(type(item) is not int for item in step["depends_on"]):
            raise G2StructureError("expected migration step depends_on is not an integer array")
        if any(dependency not in prior for dependency in step["depends_on"]):
            raise G2StructureError("expected migration step dependencies are not topological")
        if step["version"] == 7 and step["depends_on"] != [1, 2, 3, 4, 5]:
            raise G2StructureError("expected version 7 dependencies are not exactly 1,2,3,4,5")
        prior.add(step["version"])

    generation = context["generation"]
    require_exact_keys(generation, EXPECTED_GENERATION_KEYS, "expected generation")
    for key in sorted(EXPECTED_GENERATION_KEYS):
        require_sha256(generation[key], "expected generation " + key)

    function_rows = context["function_rows"]
    if type(function_rows) is not list or not function_rows:
        raise G2StructureError("expected function_rows is empty or not an array")
    for index, row in enumerate(function_rows):
        _validate_function_row(row, f"expected function row {index}")
    if function_rows != sorted(function_rows, key=_function_sort_key):
        raise G2StructureError("expected function_rows are not in canonical order")
    function_keys = [(row["qualified_name"], row["identity_arguments"]) for row in function_rows]
    if len(set(function_keys)) != len(function_keys):
        raise G2StructureError("expected function_rows contain a duplicate function identity")
    require_int(context["function_live_count"], "expected function_live_count")
    if context["function_live_count"] != len(function_rows):
        raise G2StructureError("expected function_live_count does not equal the live row count")

    acl_rows = context["acl_rows"]
    if type(acl_rows) is not list:
        raise G2StructureError("expected acl_rows is not an array")
    for index, row in enumerate(acl_rows):
        _validate_acl_row(row, f"expected ACL row {index}")
    if acl_rows != sorted(acl_rows, key=_acl_sort_key):
        raise G2StructureError("expected acl_rows are not in canonical order")
    acl_keys = [
        (
            row["object_type"], row["qualified_name"], row["identity_arguments"],
            row["grantor"], row["grantee"], row["privilege"],
        )
        for row in acl_rows
    ]
    if len(set(acl_keys)) != len(acl_keys):
        raise G2StructureError("expected acl_rows contain a duplicate effective grant")
    function_identities = {(row["qualified_name"], row["identity_arguments"]) for row in function_rows}
    acl_function_identities = {
        (row["qualified_name"], row["identity_arguments"])
        for row in acl_rows
        if row["object_type"] == "function"
    }
    if acl_function_identities != function_identities:
        raise G2StructureError("expected effective ACL rows do not cover exactly the live function identities")

    _validate_artifact_digests(context["artifact_digests"], "expected artifact_digests")
    artifact_digests = context["artifact_digests"]
    if generation["schema_v2_sha256"] != artifact_digests["v29/cordis/schema_v2.sql"]:
        raise G2StructureError("expected generation schema digest is not the generated SQL artifact digest")
    if generation["manifest_sha256"] != artifact_digests["v29/cordis/guarded_ddl_manifest.json"]:
        raise G2StructureError("expected generation manifest digest is not the manifest artifact digest")
    if generation["step_sha256"] != steps[-1]["step_sha256"]:
        raise G2StructureError("expected generation step digest is not the registry version-7 step digest")

    matrix_rows = context["matrix_rows"]
    if type(matrix_rows) is not list or not matrix_rows:
        raise G2StructureError("expected matrix_rows is empty or not an array")
    parsed_rows = [_matrix_row_from_mapping(row) for row in matrix_rows]
    ids = [row.row_id for row in parsed_rows]
    if len(set(ids)) != len(ids):
        raise G2StructureError("expected matrix_rows contain a duplicate row_id")
    sections = {row.section for row in parsed_rows}
    if sections != MATRIX_SECTIONS:
        raise G2StructureError("expected matrix_rows do not cover exactly sections 3, 4, and 4e.1")
    require_sha256(context["matrix_row_set_digest"], "expected matrix_row_set_digest")
    if context["matrix_row_set_digest"] != matrix_row_set_digest_g2(parsed_rows):
        raise G2StructureError("expected matrix_row_set_digest does not recompute")


def build_expected_context_g2(
    *,
    migration_steps: Sequence[Mapping[str, Any]],
    generation: Mapping[str, Any],
    function_rows: Sequence[Mapping[str, Any]],
    function_live_count: int,
    acl_rows: Sequence[Mapping[str, Any]],
    artifact_digests: Mapping[str, str],
    matrix_row_set: MatrixRowSetG2,
) -> dict[str, Any]:
    if type(matrix_row_set) is not MatrixRowSetG2:
        raise G2StructureError("matrix_row_set is not a MatrixRowSetG2")
    canonical_functions = sorted((_jsonish(row) for row in function_rows), key=_function_sort_key)
    canonical_acls = sorted((_jsonish(row) for row in acl_rows), key=_acl_sort_key)
    context = {
        "migration_steps": _jsonish(list(migration_steps)),
        "generation": _jsonish(generation),
        "function_rows": canonical_functions,
        "function_live_count": function_live_count,
        "acl_rows": canonical_acls,
        "artifact_digests": _jsonish(dict(artifact_digests)),
        "matrix_rows": matrix_row_set.canonical_rows(),
        "matrix_row_set_digest": matrix_row_set.digest,
    }
    validate_expected_context_g2(context)
    return context


def build_receipt_g2(
    *,
    run_id: str,
    started_at: str,
    finished_at: str,
    postgres: Mapping[str, Any],
    migrations: Mapping[str, Any],
    generation: Mapping[str, Any],
    function_inventory: Mapping[str, Any],
    acl_inventory: Mapping[str, Any],
    cleanup_proof: Mapping[str, Any],
    gates: Sequence[Mapping[str, Any]],
    artifact_digests: Mapping[str, str],
    verdict: str = "pass_green",
    external_io_count: int = 0,
    retry_count: int = 0,
) -> dict[str, Any]:
    """Build a canonical in-memory receipt from caller-supplied observations.

    `function_inventory`/`acl_inventory` inputs omit derived row counts and
    digests; `cleanup_proof` omits `proof_digest`.
    """
    require_exact_keys(
        dict(function_inventory),
        frozenset({"rows", "declared_count", "stub_replacement_count", "live_count"}),
        "builder function_inventory",
    )
    require_exact_keys(dict(acl_inventory), frozenset({"rows"}), "builder acl_inventory")
    require_exact_keys(
        dict(cleanup_proof),
        frozenset({"pg_ctl_returncode", "postmaster_pid_absent", "root_removed", "socket_removed", "destroyed"}),
        "builder cleanup_proof",
    )

    function_rows = sorted((_jsonish(row) for row in function_inventory["rows"]), key=_function_sort_key)
    acl_rows = sorted((_jsonish(row) for row in acl_inventory["rows"]), key=_acl_sort_key)
    function_document = {
        "rows": function_rows,
        "row_count": len(function_rows),
        "declared_count": function_inventory["declared_count"],
        "stub_replacement_count": function_inventory["stub_replacement_count"],
        "live_count": function_inventory["live_count"],
    }
    function_document["inventory_digest"] = function_inventory_digest_g2(function_rows)
    acl_document = {"rows": acl_rows, "row_count": len(acl_rows)}
    acl_document["inventory_digest"] = acl_inventory_digest_g2(acl_rows)
    cleanup_document = _jsonish(dict(cleanup_proof))
    cleanup_document["proof_digest"] = cleanup_proof_digest_g2(cleanup_document)
    gate_documents = _jsonish(list(gates))

    document = {
        "schema_id": SCHEMA_ID_RECEIPT_G2,
        "v": 1,
        "gate": G2_GATE,
        "profile": G2_PROFILE,
        "run_id": run_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "command": list(G2_COMMAND),
        "verdict": verdict,
        "postgres": _jsonish(dict(postgres)),
        "migrations": _jsonish(dict(migrations)),
        "generation": _jsonish(dict(generation)),
        "function_inventory": function_document,
        "acl_inventory": acl_document,
        "cleanup_proof": cleanup_document,
        "gates": gate_documents,
        "gate_set_digest": gate_set_digest_g2(gate_documents),
        "artifact_digests": _jsonish(dict(artifact_digests)),
        "external_io_count": external_io_count,
        "retry_count": retry_count,
        "notes": G2_NOTES,
    }
    document["receipt_digest"] = domain_digest_g2(RECEIPT_DOMAIN_G2, document, "receipt_digest")
    return document


def _coverage_summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    return {
        "total": len(rows),
        "pass": sum(1 for row in rows if row["result"] == "pass"),
        "partial": sum(1 for row in rows if row["result"] == "partial"),
        "not_run": sum(1 for row in rows if row["result"] == "not_run"),
        "not_applicable": sum(1 for row in rows if row["result"] == "not_applicable"),
    }


def _criterion_rows(rows: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [row for row in rows if row["section"] != "3"]


def build_coverage_g2(
    *,
    receipt: Mapping[str, Any],
    matrix_row_set: MatrixRowSetG2,
    gate_results: Mapping[str, str],
    receipt_ready: bool,
) -> dict[str, Any]:
    rows = build_coverage_rows_g2(matrix_row_set, gate_results, receipt_ready=receipt_ready)
    criterion_rows = _criterion_rows(rows)
    document = {
        "schema_id": SCHEMA_ID_COVERAGE_G2,
        "v": 1,
        "gate": G2_GATE,
        "profile": G2_PROFILE,
        "run_id": receipt["run_id"],
        "started_at": receipt["started_at"],
        "finished_at": receipt["finished_at"],
        "command": list(G2_COMMAND),
        "matrix_path": MATRIX_PATH_G2,
        "parser_version": MATRIX_PARSER_VERSION_G2,
        "matrix_row_set_digest": matrix_row_set.digest,
        "rows": rows,
        "summary": _coverage_summary(rows),
        "missing": sorted(row["row_id"] for row in criterion_rows if row["result"] == "not_run"),
        "incomplete": sorted(row["row_id"] for row in criterion_rows if row["result"] in {"partial", "not_run"}),
        "verdict": "complete" if all(row["result"] == "pass" for row in criterion_rows) else "incomplete",
        "gate_set_digest": receipt["gate_set_digest"],
        "guarded_step_digest": receipt["generation"]["step_sha256"],
        "function_inventory_digest": receipt["function_inventory"]["inventory_digest"],
        "acl_inventory_digest": receipt["acl_inventory"]["inventory_digest"],
        "cleanup_proof_digest": receipt["cleanup_proof"]["proof_digest"],
        "receipt_digest": receipt["receipt_digest"],
    }
    document["coverage_digest"] = domain_digest_g2(COVERAGE_DOMAIN_G2, document, "coverage_digest")
    return document


def _validate_uuid_and_times(document: Mapping[str, Any], label: str) -> None:
    if type(document["run_id"]) is not str or UUID_LOWER_RE.fullmatch(document["run_id"]) is None:
        raise G2StructureError(label + " run_id is not lowercase UUID text")
    times: list[datetime] = []
    for key in ("started_at", "finished_at"):
        value = document[key]
        if type(value) is not str or RFC3339_Z_RE.fullmatch(value) is None:
            raise G2StructureError(label + " " + key + " is not RFC3339 UTC Z seconds text")
        try:
            times.append(datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ"))
        except ValueError as exc:
            raise G2StructureError(label + " " + key + " is not a valid UTC timestamp") from exc
    if times[1] < times[0]:
        raise G2StructureError(label + " finished_at precedes started_at")


def _validate_identity_fields(document: Mapping[str, Any], *, schema_id: str, label: str) -> None:
    if document["schema_id"] != schema_id:
        raise G2StructureError(label + " schema_id mismatch")
    require_int(document["v"], label + " v")
    if document["v"] != 1:
        raise G2StructureError(label + " v mismatch")
    if document["gate"] != G2_GATE:
        raise G2StructureError(label + " gate mismatch")
    if document["profile"] != G2_PROFILE:
        raise G2StructureError(label + " profile mismatch")
    _validate_uuid_and_times(document, label)
    if document["command"] != G2_COMMAND:
        raise G2StructureError(label + " command mismatch")


def _validate_migration_document(value: Any, expected_steps: list[dict[str, Any]]) -> None:
    require_exact_keys(value, MIGRATIONS_KEYS, "receipt migrations")
    for key in ("applied_versions", "reserved_hole_versions", "topological_order"):
        if type(value[key]) is not list or any(type(item) is not int for item in value[key]):
            raise G2StructureError("receipt migrations " + key + " is not an integer array")
    if value["applied_versions"] != G2_APPLIED_VERSIONS:
        raise G2StructureError("receipt migrations applied_versions mismatch")
    if value["reserved_hole_versions"] != G2_RESERVED_HOLE_VERSIONS:
        raise G2StructureError("receipt migrations reserved_hole_versions mismatch")
    if value["reserved_hole_unmarked"] is not True:
        raise G2StructureError("receipt reserved hole is not unmarked")
    if value["topological_order"] != G2_APPLIED_VERSIONS:
        raise G2StructureError("receipt migrations topological_order mismatch")
    require_int(value["ledger_rows"], "receipt migrations ledger_rows")
    if value["ledger_rows"] != G2_LEDGER_ROWS:
        raise G2StructureError("receipt migrations ledger_rows mismatch")
    if value["replay_idempotent"] is not True:
        raise G2StructureError("receipt migrations replay is not idempotent")
    if type(value["steps"]) is not list:
        raise G2StructureError("receipt migration steps are not an array")
    for index, step in enumerate(value["steps"]):
        require_exact_keys(step, MIGRATION_STEP_KEYS, f"receipt migration step {index}")
        require_int(step["version"], f"receipt migration step {index} version")
        require_str(step["name"], f"receipt migration step {index} name")
        require_sha256(step["step_sha256"], f"receipt migration step {index} step_sha256")
        if type(step["depends_on"]) is not list or any(type(item) is not int for item in step["depends_on"]):
            raise G2StructureError(f"receipt migration step {index} depends_on is not an integer array")
    if value["steps"] != expected_steps:
        raise G2StructureError("receipt migration steps differ from the registry-derived expectation")


def _validate_generation_document(value: Any, expected_generation: Mapping[str, Any]) -> None:
    require_exact_keys(value, GENERATION_KEYS, "receipt generation")
    if value["command"] != G2_GENERATION_COMMAND:
        raise G2StructureError("receipt generation command mismatch")
    if value["result"] != "pass":
        raise G2StructureError("receipt generation result is not pass")
    for key in sorted(EXPECTED_GENERATION_KEYS):
        require_sha256(value[key], "receipt generation " + key)
        if value[key] != expected_generation[key]:
            raise G2StructureError("receipt generation " + key + " differs from expected context")
    require_int(value["function_count"], "receipt generation function_count")
    if value["function_count"] != G2_COMPOSED_FUNCTION_COUNT:
        raise G2StructureError("receipt generation function_count is not 175")
    require_int(value["declared_function_count"], "receipt generation declared_function_count")
    if value["declared_function_count"] != G2_DECLARED_FUNCTION_COUNT:
        raise G2StructureError("receipt generation declared_function_count is not 174")
    require_string_list(value["stub_replacements"], "receipt generation stub_replacements")
    if value["stub_replacements"] != G2_STUB_REPLACEMENTS:
        raise G2StructureError("receipt generation stub_replacements mismatch")


def _validate_function_inventory_document(value: Any, expected_rows: list[dict[str, Any]], expected_live_count: int) -> None:
    require_exact_keys(value, FUNCTION_INVENTORY_KEYS, "receipt function_inventory")
    if type(value["rows"]) is not list:
        raise G2StructureError("receipt function inventory rows are not an array")
    for index, row in enumerate(value["rows"]):
        _validate_function_row(row, f"receipt function row {index}")
    if value["rows"] != expected_rows:
        raise G2StructureError("receipt function rows differ from expected live inventory")
    for key in ("row_count", "declared_count", "stub_replacement_count", "live_count"):
        require_int(value[key], "receipt function inventory " + key)
    if value["row_count"] != len(value["rows"]):
        raise G2StructureError("receipt function row_count mismatch")
    if value["declared_count"] != G2_DECLARED_FUNCTION_COUNT:
        raise G2StructureError("receipt function declared_count is not 174")
    if value["stub_replacement_count"] != len(G2_STUB_REPLACEMENTS):
        raise G2StructureError("receipt function stub_replacement_count mismatch")
    if value["live_count"] != expected_live_count or value["live_count"] != len(value["rows"]):
        raise G2StructureError("receipt function live_count mismatch")
    require_sha256(value["inventory_digest"], "receipt function inventory_digest")
    if value["inventory_digest"] != function_inventory_digest_g2(value["rows"]):
        raise G2StructureError("receipt function inventory digest does not recompute")


def _validate_acl_inventory_document(value: Any, expected_rows: list[dict[str, Any]]) -> None:
    require_exact_keys(value, ACL_INVENTORY_KEYS, "receipt acl_inventory")
    if type(value["rows"]) is not list:
        raise G2StructureError("receipt ACL rows are not an array")
    for index, row in enumerate(value["rows"]):
        _validate_acl_row(row, f"receipt ACL row {index}")
    if value["rows"] != expected_rows:
        raise G2StructureError("receipt ACL rows differ from expected effective inventory")
    if any(row["grantee"] == "PUBLIC" for row in value["rows"]):
        raise G2StructureError("receipt ACL inventory contains a PUBLIC grant")
    require_int(value["row_count"], "receipt ACL row_count")
    if value["row_count"] != len(value["rows"]):
        raise G2StructureError("receipt ACL row_count mismatch")
    require_sha256(value["inventory_digest"], "receipt ACL inventory_digest")
    if value["inventory_digest"] != acl_inventory_digest_g2(value["rows"]):
        raise G2StructureError("receipt ACL inventory digest does not recompute")


def expected_cleanup_proof_g2() -> dict[str, Any]:
    proof = {
        "pg_ctl_returncode": 0,
        "postmaster_pid_absent": True,
        "root_removed": True,
        "socket_removed": True,
        "destroyed": True,
    }
    proof["proof_digest"] = cleanup_proof_digest_g2(proof)
    return proof


def expected_green_gate_entries_g2(artifact_digests: Mapping[str, str]) -> list[dict[str, Any]]:
    return [
        {
            "name": spec.name,
            "command": spec.command,
            "result": "pass",
            "exit_code": 0,
            "case_count": spec.accepted_cases,
            "source_sha256": artifact_digests[spec.source_path],
        }
        for spec in G2_GATE_SPECS
    ]


def _validate_cleanup_proof_document(value: Any) -> None:
    require_exact_keys(value, CLEANUP_PROOF_KEYS, "receipt cleanup_proof")
    expected = expected_cleanup_proof_g2()
    require_int(value["pg_ctl_returncode"], "receipt cleanup proof pg_ctl_returncode")
    for key in ("postmaster_pid_absent", "root_removed", "socket_removed", "destroyed"):
        require_bool(value[key], "receipt cleanup proof " + key)
    for key in ("pg_ctl_returncode", "postmaster_pid_absent", "root_removed", "socket_removed", "destroyed"):
        if value[key] != expected[key]:
            raise G2StructureError("receipt cleanup proof is not fully green")
    require_sha256(value["proof_digest"], "receipt cleanup proof_digest")
    if value["proof_digest"] != cleanup_proof_digest_g2(value):
        raise G2StructureError("receipt cleanup proof digest does not recompute")


def _validate_gate_entries(value: Any, artifact_digests: Mapping[str, str]) -> None:
    if type(value) is not list or len(value) != len(G2_GATE_SPECS):
        raise G2StructureError("receipt gates are not exactly the eight ordered entries")
    total = 0
    for index, (entry, spec) in enumerate(zip(value, G2_GATE_SPECS)):
        require_exact_keys(entry, GATE_ENTRY_KEYS, f"receipt gate {index}")
        if entry["name"] != spec.name:
            raise G2StructureError(f"receipt gate {index} name/order mismatch")
        if entry["command"] != spec.command:
            raise G2StructureError(f"receipt gate {spec.name} literal command mismatch")
        require_str(entry["result"], f"receipt gate {spec.name} result")
        if entry["result"] not in GATE_RESULTS_G2:
            raise G2StructureError(f"receipt gate {spec.name} result is outside the closed set")
        if entry["result"] != "pass":
            raise G2StructureError(f"receipt gate {spec.name} is not pass under pass_green")
        require_int(entry["exit_code"], f"receipt gate {spec.name} exit_code")
        if entry["exit_code"] != 0:
            raise G2StructureError(f"receipt gate {spec.name} exit code is nonzero")
        require_int(entry["case_count"], f"receipt gate {spec.name} case_count")
        if entry["case_count"] != spec.accepted_cases:
            raise G2StructureError(f"receipt gate {spec.name} accepted case count mismatch")
        require_sha256(entry["source_sha256"], f"receipt gate {spec.name} source digest")
        if entry["source_sha256"] != artifact_digests[spec.source_path]:
            raise G2StructureError(f"receipt gate {spec.name} source digest is stale")
        total += entry["case_count"]
    if total != G2_TOTAL_GATE_CASES:
        raise G2StructureError("receipt aggregate gate case total is not 2585")


def scan_forbidden_content_g2(document: Any, label: str = "document") -> None:
    """Reject connection strings, private paths, secrets, and model payloads recursively."""
    try:
        canonical_text = canonical_json_bytes(document).decode("utf-8").lower()
    except Exception as exc:
        raise G2StructureError(label + " is not canonical JSON-compatible content") from exc
    forbidden_substrings = (
        "postgresql://",
        "postgres://",
        "host=",
        "hostaddr",
        "port=",
        "service=",
        "/tmp/v29s-",
        ".s.pgsql",
        "/private/tmp/",
        "/var/folders/",
        "v29/.scratch",
        "bearer ",
        "authorization:",
        "api_key",
        "api-key",
        "apikey",
        "sk-",
    )
    for token in forbidden_substrings:
        if token in canonical_text:
            raise G2StructureError(label + " contains forbidden connection, secret, or private-path material")

    sensitive_key_fragments = (
        "password",
        "passwd",
        "authorization",
        "api_key",
        "api-key",
        "apikey",
        "prompt",
        "content",
        "reasoning",
    )
    sensitive_value_words = re.compile(r"\b(?:password|passwd|prompt|content|reasoning)\b")

    def walk(value: Any, path: str) -> None:
        if isinstance(value, Mapping):
            for key, item in value.items():
                lowered_key = str(key).lower()
                if any(fragment in lowered_key for fragment in sensitive_key_fragments):
                    raise G2StructureError(label + " contains a forbidden nested key")
                allowed_contract_key = (
                    (lowered_key == "dsn_recorded" and item is False)
                    or (lowered_key == "socket_removed" and type(item) is bool)
                )
                connection_detail_key = (
                    lowered_key in {"host", "port", "socket", "data_directory", "dsn"}
                    or lowered_key.startswith(("host_", "port_", "socket_", "dsn_"))
                    or lowered_key.endswith(("_host", "_port", "_socket", "_dsn"))
                )
                if connection_detail_key and not allowed_contract_key:
                    raise G2StructureError(label + " contains a forbidden connection-detail key")
                walk(item, path + "." + lowered_key)
        elif isinstance(value, list):
            for item in value:
                walk(item, path + "[]")
        elif type(value) is str:
            lowered = value.lower()
            if sensitive_value_words.search(lowered) is not None:
                raise G2StructureError(label + " contains forbidden prompt/content/reasoning or credential text")

    walk(document, label)


def validate_receipt_g2(document: Any, expected_context: Mapping[str, Any]) -> None:
    validate_expected_context_g2(expected_context)
    require_exact_keys(document, RECEIPT_KEYS, "G2 receipt")
    scan_forbidden_content_g2(document, "G2 receipt")
    _validate_identity_fields(document, schema_id=SCHEMA_ID_RECEIPT_G2, label="G2 receipt")
    require_str(document["verdict"], "G2 receipt verdict")
    if document["verdict"] not in RECEIPT_VERDICTS_G2:
        raise G2StructureError("G2 receipt verdict is outside the closed set")
    if document["verdict"] != "pass_green":
        raise G2StructureError("G2 persisted receipt evidence is not pass_green")

    postgres = document["postgres"]
    require_exact_keys(postgres, POSTGRES_KEYS, "G2 receipt postgres")
    if postgres["server_version_num"] != G2_SERVER_VERSION_NUM:
        raise G2StructureError("G2 receipt server_version_num mismatch")
    if postgres["major_ok"] is not True:
        raise G2StructureError("G2 receipt postgres major_ok is not true")
    if postgres["connection"] != "unix_socket_scratch":
        raise G2StructureError("G2 receipt postgres connection mismatch")
    if postgres["dsn_recorded"] is not False:
        raise G2StructureError("G2 receipt records a DSN")

    _validate_migration_document(document["migrations"], expected_context["migration_steps"])
    _validate_generation_document(document["generation"], expected_context["generation"])
    _validate_function_inventory_document(
        document["function_inventory"],
        expected_context["function_rows"],
        expected_context["function_live_count"],
    )
    _validate_acl_inventory_document(document["acl_inventory"], expected_context["acl_rows"])
    _validate_cleanup_proof_document(document["cleanup_proof"])
    _validate_artifact_digests(document["artifact_digests"], "G2 receipt artifact_digests")
    if document["artifact_digests"] != expected_context["artifact_digests"]:
        raise G2StructureError("G2 receipt artifact digests differ from expected context")
    _validate_gate_entries(document["gates"], document["artifact_digests"])
    require_sha256(document["gate_set_digest"], "G2 receipt gate_set_digest")
    if document["gate_set_digest"] != gate_set_digest_g2(document["gates"]):
        raise G2StructureError("G2 receipt gate_set_digest does not recompute")
    require_int(document["external_io_count"], "G2 receipt external_io_count")
    if document["external_io_count"] != 0:
        raise G2StructureError("G2 receipt external_io_count is not zero")
    require_int(document["retry_count"], "G2 receipt retry_count")
    if document["retry_count"] != 0:
        raise G2StructureError("G2 receipt retry_count is not zero")
    if document["notes"] != G2_NOTES:
        raise G2StructureError("G2 receipt notes mismatch")
    require_sha256(document["receipt_digest"], "G2 receipt receipt_digest")
    if document["receipt_digest"] != domain_digest_g2(RECEIPT_DOMAIN_G2, document, "receipt_digest"):
        raise G2StructureError("G2 receipt digest does not recompute under the G2 receipt domain")


def _validate_coverage_row_shape(row: Any, index: int) -> None:
    require_exact_keys(row, COVERAGE_ROW_KEYS, f"G2 coverage row {index}")
    require_str(row["row_id"], f"G2 coverage row {index} row_id")
    require_str(row["section"], f"G2 coverage row {index} section")
    require_str(row["criterion"], f"G2 coverage row {index} criterion")
    require_str(row["source"], f"G2 coverage row {index} source")
    require_str(row["coverage_rule"], f"G2 coverage row {index} coverage_rule")
    if row["coverage_rule"] not in MATRIX_RULES_G2:
        raise G2StructureError(f"G2 coverage row {index} coverage_rule is outside the closed set")
    require_string_list(row["evidence_gates"], f"G2 coverage row {index} evidence_gates")
    require_str(row["result"], f"G2 coverage row {index} result")
    if row["result"] not in MATRIX_RESULTS_G2:
        raise G2StructureError(f"G2 coverage row {index} result is outside the closed set")


def validate_coverage_g2(document: Any, expected_context: Mapping[str, Any]) -> None:
    validate_expected_context_g2(expected_context)
    require_exact_keys(document, COVERAGE_KEYS, "G2 coverage")
    scan_forbidden_content_g2(document, "G2 coverage")
    _validate_identity_fields(document, schema_id=SCHEMA_ID_COVERAGE_G2, label="G2 coverage")
    if document["matrix_path"] != MATRIX_PATH_G2:
        raise G2StructureError("G2 coverage matrix_path mismatch")
    if document["parser_version"] != MATRIX_PARSER_VERSION_G2:
        raise G2StructureError("G2 coverage parser_version mismatch")
    require_sha256(document["matrix_row_set_digest"], "G2 coverage matrix_row_set_digest")
    if document["matrix_row_set_digest"] != expected_context["matrix_row_set_digest"]:
        raise G2StructureError("G2 coverage matrix row-set digest differs from expected context")

    rows = document["rows"]
    if type(rows) is not list:
        raise G2StructureError("G2 coverage rows is not an array")
    for index, row in enumerate(rows):
        _validate_coverage_row_shape(row, index)
    if len(rows) != len(expected_context["matrix_rows"]):
        raise G2StructureError("G2 coverage row count differs from the parsed matrix")

    matrix_rows = [_matrix_row_from_mapping(row) for row in expected_context["matrix_rows"]]
    derived = derive_matrix_results_g2(
        MatrixRowSetG2(tuple(matrix_rows)),
        green_gate_results_g2(),
        receipt_ready=True,
    )
    for index, (row, matrix_row, expected_result) in enumerate(zip(rows, matrix_rows, derived)):
        expected_identity = {
            "row_id": matrix_row.row_id,
            "section": matrix_row.section,
            "criterion": matrix_row.criterion,
            "source": matrix_row.source,
            "coverage_rule": matrix_row.coverage_rule,
            "evidence_gates": list(matrix_row.evidence_gates),
        }
        actual_identity = {key: row[key] for key in expected_identity}
        if actual_identity != expected_identity:
            raise G2StructureError(f"G2 coverage row {index} differs from the parsed matrix row")
        if row["result"] != expected_result:
            raise G2StructureError(f"G2 coverage row {index} result does not derive from its binding")
        if row["result"] == "not_applicable" and row["evidence_gates"]:
            raise G2StructureError(f"G2 coverage row {index} not_applicable row carries gate evidence")

    summary = document["summary"]
    require_exact_keys(summary, COVERAGE_SUMMARY_KEYS, "G2 coverage summary")
    expected_summary = _coverage_summary(rows)
    for key, expected_value in expected_summary.items():
        require_int(summary[key], "G2 coverage summary " + key)
        if summary[key] != expected_value:
            raise G2StructureError("G2 coverage summary count mismatch")
    criterion_rows = _criterion_rows(rows)
    expected_missing = sorted(row["row_id"] for row in criterion_rows if row["result"] == "not_run")
    expected_incomplete = sorted(row["row_id"] for row in criterion_rows if row["result"] in {"partial", "not_run"})
    if document["missing"] != expected_missing:
        raise G2StructureError("G2 coverage missing row IDs mismatch")
    if document["incomplete"] != expected_incomplete:
        raise G2StructureError("G2 coverage incomplete row IDs mismatch")
    expected_verdict = "complete" if all(row["result"] == "pass" for row in criterion_rows) else "incomplete"
    require_str(document["verdict"], "G2 coverage verdict")
    if document["verdict"] not in COVERAGE_VERDICTS_G2:
        raise G2StructureError("G2 coverage verdict is outside the closed set")
    if document["verdict"] != expected_verdict:
        raise G2StructureError("G2 coverage verdict does not match row completion")

    expected_gates = expected_green_gate_entries_g2(expected_context["artifact_digests"])
    if document["gate_set_digest"] != gate_set_digest_g2(expected_gates):
        raise G2StructureError("G2 coverage gate-set identity mismatch")
    if document["guarded_step_digest"] != expected_context["generation"]["step_sha256"]:
        raise G2StructureError("G2 coverage guarded-step identity mismatch")
    if document["function_inventory_digest"] != function_inventory_digest_g2(expected_context["function_rows"]):
        raise G2StructureError("G2 coverage function-inventory identity mismatch")
    if document["acl_inventory_digest"] != acl_inventory_digest_g2(expected_context["acl_rows"]):
        raise G2StructureError("G2 coverage ACL-inventory identity mismatch")
    if document["cleanup_proof_digest"] != expected_cleanup_proof_g2()["proof_digest"]:
        raise G2StructureError("G2 coverage cleanup-proof identity mismatch")
    require_sha256(document["receipt_digest"], "G2 coverage receipt_digest")
    require_sha256(document["coverage_digest"], "G2 coverage coverage_digest")
    if document["coverage_digest"] != domain_digest_g2(COVERAGE_DOMAIN_G2, document, "coverage_digest"):
        raise G2StructureError("G2 coverage digest does not recompute under the G2 coverage domain")


def validate_receipt_coverage_consistency_g2(
    receipt: Mapping[str, Any],
    coverage: Mapping[str, Any],
    expected_context: Mapping[str, Any],
) -> None:
    validate_receipt_g2(receipt, expected_context)
    validate_coverage_g2(coverage, expected_context)
    for key in ("run_id", "started_at", "finished_at", "command"):
        if coverage[key] != receipt[key]:
            raise G2StructureError("G2 receipt/coverage run identity mismatch: " + key)
    if coverage["gate_set_digest"] != receipt["gate_set_digest"]:
        raise G2StructureError("G2 receipt/coverage gate-set identity mismatch")
    if coverage["guarded_step_digest"] != receipt["generation"]["step_sha256"]:
        raise G2StructureError("G2 receipt/coverage guarded-step identity mismatch")
    if coverage["function_inventory_digest"] != receipt["function_inventory"]["inventory_digest"]:
        raise G2StructureError("G2 receipt/coverage function-inventory identity mismatch")
    if coverage["acl_inventory_digest"] != receipt["acl_inventory"]["inventory_digest"]:
        raise G2StructureError("G2 receipt/coverage ACL-inventory identity mismatch")
    if coverage["cleanup_proof_digest"] != receipt["cleanup_proof"]["proof_digest"]:
        raise G2StructureError("G2 receipt/coverage cleanup-proof identity mismatch")
    if coverage["receipt_digest"] != receipt["receipt_digest"]:
        raise G2StructureError("G2 coverage receipt_digest back-link mismatch")

    receipt_gate_names = [entry["name"] for entry in receipt["gates"]]
    missing_references = sorted({
        gate
        for row in coverage["rows"]
        for gate in row["evidence_gates"]
        if gate not in receipt_gate_names
    })
    if missing_references:
        raise G2StructureError("G2 coverage references gates absent from receipt: " + ", ".join(missing_references))

    matrix_rows = [_matrix_row_from_mapping(row) for row in expected_context["matrix_rows"]]
    gate_results = {entry["name"]: entry["result"] for entry in receipt["gates"]}
    derived = derive_matrix_results_g2(
        MatrixRowSetG2(tuple(matrix_rows)),
        gate_results,
        receipt_ready=True,
    )
    actual_results = tuple(row["result"] for row in coverage["rows"])
    if actual_results != derived:
        raise G2StructureError("G2 coverage row results do not derive from receipt gate evidence")


def classify_gate_output_g2(spec: GateSpecG2, exit_code: int, output: str) -> GateOutputClassificationG2:
    """Classify captured gate output without retaining raw stdout/stderr."""
    if type(spec) is not GateSpecG2:
        raise G2StructureError("gate output classification requires a GateSpecG2")
    if type(exit_code) is not int:
        raise G2StructureError("gate output classification exit_code is not int")
    if type(output) is not str:
        raise G2StructureError("gate output classification output is not text")
    terminal = []
    for line in output.splitlines():
        stripped = line.strip()
        if stripped.startswith(("[passed]", "[failed]", "[not_run]")):
            terminal.append(stripped)
    passed = [line for line in terminal if line.startswith("[passed]")]
    failed = [line for line in terminal if line.startswith("[failed]")]
    not_run = [line for line in terminal if line.startswith("[not_run]")]

    case_count: int | None = None
    vectors_pass: int | None = None
    if passed:
        fields = dict(re.findall(r"(?:^|\s)(cases|vectors_pass)=([0-9]+)", passed[-1]))
        case_count = int(fields["cases"]) if "cases" in fields else None
        vectors_pass = int(fields["vectors_pass"]) if "vectors_pass" in fields else None

    if failed:
        return GateOutputClassificationG2("fail", case_count, vectors_pass, len(passed), "failed_terminal_line")
    if passed and not_run:
        return GateOutputClassificationG2("fail", case_count, vectors_pass, len(passed), "conflicting_terminal_lines")
    if not_run:
        return GateOutputClassificationG2("not_run", case_count, vectors_pass, len(passed), "not_run_terminal_line")
    if len(passed) != 1:
        return GateOutputClassificationG2("fail", case_count, vectors_pass, len(passed), "passed_line_count_mismatch")
    final_nonempty = next((line.strip() for line in reversed(output.splitlines()) if line.strip()), "")
    if final_nonempty != passed[0]:
        return GateOutputClassificationG2("fail", case_count, vectors_pass, len(passed), "passed_line_not_terminal")
    if exit_code != 0:
        return GateOutputClassificationG2("fail", case_count, vectors_pass, len(passed), "nonzero_exit")
    if case_count != spec.accepted_cases:
        return GateOutputClassificationG2("fail", case_count, vectors_pass, len(passed), "case_count_mismatch")
    if vectors_pass != 0:
        return GateOutputClassificationG2("fail", case_count, vectors_pass, len(passed), "vectors_pass_mismatch")
    return GateOutputClassificationG2("pass", case_count, vectors_pass, len(passed), "pass")
