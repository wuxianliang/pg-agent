#!/usr/bin/env python3
"""Synthetic V29 G2 receipt/coverage validator checks; no database, pytest, or network I/O."""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Callable, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29 import g2_evidence as ev  # noqa: E402

CASES = 0
REAL_MATRIX_EXTRACTION = "not evaluated"
ZERO_SHA256 = "0" * 64
ONE_SHA256 = "1" * 64


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def expect_rejection(label: str, operation: Callable[[], None], match: str | None = None) -> None:
    global CASES
    CASES += 1
    try:
        operation()
    except ev.G2EvidenceError as exc:
        if match is not None and match not in str(exc):
            raise AssertionError(label + f" rejected with unexpected message: {exc}") from exc
        return
    except Exception as exc:
        raise AssertionError(label + f" raised non-contract exception {type(exc).__name__}: {exc}") from exc
    raise AssertionError(label + " was not rejected")


def hx(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def gates_json(names: list[str]) -> str:
    return json.dumps(names)


def make_matrix_text() -> str:
    all_gates = [spec.name for spec in ev.G2_GATE_SPECS]
    nonclaim_rows = [
        ("G2-NC-01", "Stage 0 is not a G2 gate pass, receipt, or vector execution"),
        ("G2-NC-02", "The Stage-0 empty step-7 baseline is historical and not lifecycle proof"),
        ("G2-NC-03", "B4 establishes only the ownerless root install slice and its replay behavior"),
        ("G2-NC-04", "B4 does not establish the unexercised install, lifecycle, pin, inverse, event, concurrency, scanner, protocol, or receipt surface"),
        ("G2-NC-05", "A successful advance write does not inventory away direct table-write bypass risk"),
        ("G2-NC-06", "A domain command receipt is not a migration acceptance receipt"),
        ("G2-NC-07", "Passing Stage-0 or slice rows does not close the open foundation findings"),
    ]
    criterion_rows = [
        (
            "G2-COMMAND-API",
            "install, scope, fiber, episode, and contribution command API on version 7",
            "design §5.1 plus the bounded root-install slice",
            "partial",
            ["kernel", "install"],
            "partial",
        ),
        (
            "G2-PIN-COEFFECT",
            "pin and coeffect edge cases not covered by the accepted pin gate remain unproven",
            "design §5.4 and the B5 pin evidence boundary",
            "none",
            [],
            "not_run",
        ),
        (
            "G2-INVERSE-TEARDOWN",
            "inverse, compensation, and teardown ordering",
            "design §5.5 and the accepted inverse gate",
            "all",
            ["inverse"],
            "pass",
        ),
        (
            "G2-EVENT-MODES",
            "event-mode rows not exercised by the accepted event gate remain unproven",
            "design §5.6 and the B5 event evidence boundary",
            "none",
            [],
            "not_run",
        ),
        (
            "G2-LIFECYCLE-DEBT",
            "run lifecycle, dispose, and debt-ledger behavior beyond the bounded exercised slice",
            "design §5.7 and §5.8",
            "partial",
            ["kernel", "debt"],
            "partial",
        ),
        (
            "G2-SCANNER-DRIVER",
            "keyset scanner and upgrade/dispose switch driver",
            "v24/cordis/dp6/driver.py port target",
            "none",
            [],
            "not_run",
        ),
        (
            "G2-CONCURRENCY-BYPASS",
            "write-path bypass exclusion beyond the exercised single-writer concurrency slice",
            "single-writer concurrency criterion",
            "none",
            [],
            "not_run",
        ),
        (
            "G2-RECEIPT-COVERAGE",
            "G2 migration receipt and matrix-derived coverage conformance for deviation D-G2-02",
            "deviation D-G2-02",
            "receipt",
            all_gates,
            "pass",
        ),
        (
            "G2-PORT-PROTOCOLS",
            "conformance of the four Cordis command, query, driver, and session-command port protocols",
            "Cordis port protocol boundary",
            "none",
            [],
            "not_run",
        ),
    ]
    park_rows = [
        ("G2-PARK-SUCCESSOR-READY", "successor_ready_matrix is parked because G4 authority is absent"),
        ("G2-PARK-SUCCESSOR-CREATION", "successor_creation_matrix is parked because G4 authority is absent"),
        ("G2-PARK-DELIVERY-COMPLETION", "delivery_completion_matrix is parked because delivery declaration authority is absent"),
        ("G2-PARK-DEBT-MATRIX", "cleanup, compensation, settlement, and delivery debt matrices are parked because no producer exists"),
        ("G2-PARK-EXTERNAL-INVERSE", "external_inverse_link is parked because trusted effect-observation binding is absent"),
        ("G2-PARK-FRESH-INSTALL", "execution_fresh_install_admission is parked because chat_tool policy is rejected by preflight"),
    ]

    lines = [
        "# Synthetic G2 conformance matrix fixture",
        "",
        "## 3. Explicit non-claims",
        "",
        "| row_id | section | criterion | source | coverage_rule | evidence_gates | declared_result |",
        "|---|---|---|---|---|---|---|",
    ]
    for row_id, criterion in nonclaim_rows:
        lines.append(
            f"| {row_id} | 3 | {criterion} | authoritative matrix §3 non-claim | not_applicable | [] | not_applicable |"
        )
    lines.extend([
        "",
        "## 4. G2 gate rows still to cover",
        "",
        "| row_id | section | criterion | source | coverage_rule | evidence_gates | declared_result |",
        "|---|---|---|---|---|---|---|",
    ])
    for row_id, criterion, source, rule, gates, result in criterion_rows:
        lines.append(f"| {row_id} | 4 | {criterion} | {source} | {rule} | {gates_json(gates)} | {result} |")
    lines.extend([
        "",
        "## 4e. G2 slice B5 evidence",
        "",
        "| item | value |",
        "|---|---|",
        "| evidence note | original appendix text |",
        "",
        "### 4e.1 Explicit parks inside the debt gate",
        "",
        "| row_id | section | criterion | source | coverage_rule | evidence_gates | declared_result |",
        "|---|---|---|---|---|---|---|",
    ])
    for row_id, criterion in park_rows:
        lines.append(
            f"| {row_id} | 4e.1 | {criterion} | authoritative matrix §4e.1 park | none | [] | not_run |"
        )
    lines.extend([
        "",
        "## 4f. G2 slice B6 evidence",
        "",
        "| item | value |",
        "|---|---|",
        "| evidence note | B6 appendix prose may change without changing the row-set digest |",
        "",
        "## 5. Remaining action",
        "",
        "This prose is evidence metadata and is outside the normative row-set digest.",
        "",
    ])
    return "\n".join(lines)


def function_row(qualified_name: str, identity_arguments: str, security_mode: str = "invoker") -> dict[str, Any]:
    owner = "v29_cordis_executor"
    return {
        "qualified_name": qualified_name,
        "identity_arguments": identity_arguments,
        "owner": owner,
        "security_mode": security_mode,
        "proconfig": ["search_path=pg_catalog, v29_cordis, pg_temp"],
        "prosrc_sha256": hx("prosrc:" + qualified_name + ":" + identity_arguments),
    }


def make_function_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    rows.append(function_row("v29_cordis.debt_resolve", "bytea", "definer"))
    for index in range(1, 16):
        rows.append(function_row(f"v29_cordis.baseline_{index:02d}", ""))
    for index in range(1, 19):
        rows.append(function_row(f"v29_exec.baseline_{index:02d}", ""))

    manifest = json.loads((ROOT / "v29/cordis/guarded_ddl_manifest.json").read_text(encoding="utf-8"))
    check(len(manifest["functions"]) == 174, "synthetic fixture uses the 174-entry guarded manifest")
    for entry in manifest["functions"]:
        signature = entry["signature"]
        start = signature.find("(")
        end = signature.rfind(")")
        identity_arguments = signature[start + 1:end].strip() if start >= 0 and end > start else ""
        security_mode = "definer" if entry["name"] == "v29_cordis.advance" else "invoker"
        rows.append(function_row(entry["name"], identity_arguments, security_mode))
    check(len(rows) == 208, "synthetic live inventory is frozen baseline plus 174 additions")
    check(len({(row["qualified_name"], row["identity_arguments"]) for row in rows}) == len(rows), "synthetic live inventory identities are unique")
    return rows


def make_acl_rows(function_rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    if function_rows is None:
        function_rows = make_function_rows()
    rows: list[dict[str, Any]] = [
        {
            "object_type": "function",
            "qualified_name": function["qualified_name"],
            "identity_arguments": function["identity_arguments"],
            "owner": function["owner"],
            "grantor": function["owner"],
            "grantee": function["owner"],
            "privilege": "EXECUTE",
            "grantable": True,
        }
        for function in function_rows
    ]
    rows.extend([
        {
            "object_type": "schema",
            "qualified_name": "v29_cordis",
            "identity_arguments": None,
            "owner": "v29_cordis_executor",
            "grantor": "v29_cordis_executor",
            "grantee": "v29_cordis_executor",
            "privilege": "USAGE",
            "grantable": True,
        },
        {
            "object_type": "table",
            "qualified_name": "v29_cordis.requests",
            "identity_arguments": None,
            "owner": "v29_cordis_executor",
            "grantor": "v29_cordis_executor",
            "grantee": "v29_cordis_executor",
            "privilege": "SELECT",
            "grantable": True,
        },
        {
            "object_type": "table",
            "qualified_name": "v29_cordis.requests",
            "identity_arguments": None,
            "owner": "v29_cordis_executor",
            "grantor": "v29_cordis_executor",
            "grantee": "v29_loader_admin",
            "privilege": "SELECT",
            "grantable": False,
        },
        {
            "object_type": "function",
            "qualified_name": "v29_cordis.advance",
            "identity_arguments": "uuid, bytea",
            "owner": "v29_cordis_executor",
            "grantor": "v29_cordis_executor",
            "grantee": "v29_loader_admin",
            "privilege": "EXECUTE",
            "grantable": False,
        },
        {
            "object_type": "function",
            "qualified_name": "v29_cordis.debt_resolve",
            "identity_arguments": "bytea",
            "owner": "v29_cordis_executor",
            "grantor": "v29_cordis_executor",
            "grantee": "v29_operator",
            "privilege": "EXECUTE",
            "grantable": False,
        },
    ])
    return rows


def make_migration_steps() -> list[dict[str, Any]]:
    names = {
        1: "0001_cordis_base",
        2: "0002_cordis_lifecycle",
        3: "0003_exec_base",
        4: "0004_exec_runtime",
        5: "0005_runtime_projection",
        7: "0007_cordis_kernel",
    }
    depends = {1: [], 2: [1], 3: [2], 4: [3], 5: [4], 7: [1, 2, 3, 4, 5]}
    return [
        {
            "version": version,
            "name": names[version],
            "step_sha256": hx("migration-step:" + names[version]),
            "depends_on": depends[version],
        }
        for version in ev.G2_APPLIED_VERSIONS
    ]


def build_positive_fixture() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], ev.MatrixRowSetG2]:
    matrix_text = make_matrix_text()
    row_set = ev.parse_matrix_rows_g2(matrix_text)
    artifact_digests = {path: hx("artifact:" + path) for path in ev.G2_REQUIRED_ARTIFACT_PATHS}
    artifact_digests["v29/cordis/schema_v2.sql"] = hx("raw-schema-v2")
    artifact_digests["v29/cordis/guarded_ddl_manifest.json"] = hx("raw-manifest")
    migration_steps = make_migration_steps()
    generation_expected = {
        "schema_v2_sha256": artifact_digests["v29/cordis/schema_v2.sql"],
        "manifest_sha256": artifact_digests["v29/cordis/guarded_ddl_manifest.json"],
        "step_sha256": migration_steps[-1]["step_sha256"],
    }
    function_rows = make_function_rows()
    acl_rows = make_acl_rows(function_rows)
    context = ev.build_expected_context_g2(
        migration_steps=migration_steps,
        generation=generation_expected,
        function_rows=function_rows,
        function_live_count=len(function_rows),
        acl_rows=acl_rows,
        artifact_digests=artifact_digests,
        matrix_row_set=row_set,
    )

    generation = {
        "command": ev.G2_GENERATION_COMMAND,
        "result": "pass",
        **generation_expected,
        "function_count": 175,
        "declared_function_count": 174,
        "stub_replacements": ["debt_resolve"],
    }
    cleanup_input = ev.expected_cleanup_proof_g2()
    cleanup_input.pop("proof_digest")
    receipt = ev.build_receipt_g2(
        run_id="01234567-89ab-cdef-0123-456789abcdef",
        started_at="2026-12-19T00:00:00Z",
        finished_at="2026-12-19T00:01:00Z",
        postgres={
            "server_version_num": 180004,
            "major_ok": True,
            "connection": "unix_socket_scratch",
            "dsn_recorded": False,
        },
        migrations={
            "applied_versions": [1, 2, 3, 4, 5, 7],
            "reserved_hole_versions": [6],
            "reserved_hole_unmarked": True,
            "topological_order": [1, 2, 3, 4, 5, 7],
            "ledger_rows": 6,
            "replay_idempotent": True,
            "steps": migration_steps,
        },
        generation=generation,
        function_inventory={
            "rows": function_rows,
            "declared_count": 174,
            "stub_replacement_count": 1,
            "live_count": len(function_rows),
        },
        acl_inventory={"rows": acl_rows},
        cleanup_proof=cleanup_input,
        gates=ev.expected_green_gate_entries_g2(artifact_digests),
        artifact_digests=artifact_digests,
    )
    coverage = ev.build_coverage_g2(
        receipt=receipt,
        matrix_row_set=row_set,
        gate_results=ev.green_gate_results_g2(),
        receipt_ready=True,
    )
    return context, receipt, coverage, row_set


def refresh_receipt_derived(document: dict[str, Any]) -> None:
    try:
        function_inventory = document.get("function_inventory")
        if type(function_inventory) is dict and type(function_inventory.get("rows")) is list:
            function_inventory["inventory_digest"] = ev.function_inventory_digest_g2(function_inventory["rows"])
        acl_inventory = document.get("acl_inventory")
        if type(acl_inventory) is dict and type(acl_inventory.get("rows")) is list:
            acl_inventory["inventory_digest"] = ev.acl_inventory_digest_g2(acl_inventory["rows"])
        cleanup_proof = document.get("cleanup_proof")
        if type(cleanup_proof) is dict:
            cleanup_proof["proof_digest"] = ev.cleanup_proof_digest_g2(cleanup_proof)
        gates = document.get("gates")
        if type(gates) is list:
            document["gate_set_digest"] = ev.gate_set_digest_g2(gates)
        if "receipt_digest" in document:
            document["receipt_digest"] = ev.domain_digest_g2(ev.RECEIPT_DOMAIN_G2, document, "receipt_digest")
    except Exception:
        pass


def refresh_coverage_derived(document: dict[str, Any]) -> None:
    if "coverage_digest" in document:
        document["coverage_digest"] = ev.domain_digest_g2(ev.COVERAGE_DOMAIN_G2, document, "coverage_digest")


def receipt_mutation_case(label: str, receipt: dict[str, Any], context: Mapping[str, Any], mutator: Callable[[dict[str, Any]], None]) -> None:
    for mode in ("stale-digest", "redigested"):
        changed = copy.deepcopy(receipt)
        mutator(changed)
        if mode == "redigested":
            refresh_receipt_derived(changed)
        expect_rejection(
            f"{label} [{mode}]",
            lambda changed=changed: ev.validate_receipt_g2(changed, context),
        )


def coverage_mutation_case(label: str, coverage: dict[str, Any], context: Mapping[str, Any], mutator: Callable[[dict[str, Any]], None]) -> None:
    for mode in ("stale-digest", "redigested"):
        changed = copy.deepcopy(coverage)
        mutator(changed)
        if mode == "redigested":
            refresh_coverage_derived(changed)
        expect_rejection(
            f"{label} [{mode}]",
            lambda changed=changed: ev.validate_coverage_g2(changed, context),
        )


def check_module_purity_and_constants() -> None:
    source_path = ROOT / "v29/g2_evidence.py"
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    forbidden_modules = {"os", "sys", "subprocess", "pathlib", "psycopg2", "psycopg", "socket"}
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            check(node.module != "v29.tests", "G2 evidence module must not import v29.tests")
            if node.module:
                imported.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in {"open", "input"}:
                check(False, "G2 evidence module uses file or terminal I/O")
            if isinstance(node.func, ast.Attribute) and node.func.attr in {"read_text", "read_bytes", "write_text", "write_bytes"}:
                check(False, "G2 evidence module uses file I/O helpers")
    check(not (imported & forbidden_modules), "G2 evidence module imports an I/O or environment module")

    check(ev.SCHEMA_ID_RECEIPT_G2 == "v29-g2-receipt-v1", "receipt schema id exact")
    check(ev.SCHEMA_ID_COVERAGE_G2 == "v29-g2-coverage-v1", "coverage schema id exact")
    check(ev.RECEIPT_DOMAIN_G2 == b"v29.g2.receipt.v1", "receipt digest domain exact")
    check(ev.COVERAGE_DOMAIN_G2 == b"v29.g2.coverage.v1", "coverage digest domain exact")
    check(ev.CLEANUP_PROOF_DOMAIN_G2 == b"v29.g2.cleanup-proof.v1", "cleanup digest domain exact")
    check(ev.FUNCTION_INVENTORY_DOMAIN_G2 == b"v29.g2.function-inventory.v1", "function inventory digest domain exact")
    check(ev.ACL_INVENTORY_DOMAIN_G2 == b"v29.g2.acl-inventory.v1", "ACL inventory digest domain exact")
    check(ev.MATRIX_ROW_SET_DOMAIN_G2 == b"v29.g2.matrix-rows.v1", "matrix row-set digest domain exact")
    check(ev.GATE_SET_DOMAIN_G2 == b"v29.g2.gate-set.v1", "gate-set digest domain exact")

    expected = [
        ("kernel", "uv run --frozen python v29/tests/test_cordis_b5_kernel.py", 96),
        ("install", "uv run --frozen python v29/tests/test_cordis_install.py", 188),
        ("pin", "uv run --frozen python v29/tests/test_cordis_pin.py", 82),
        ("inverse", "uv run --frozen python v29/tests/test_cordis_inverse.py", 405),
        ("events", "uv run --frozen python v29/tests/test_cordis_events.py", 1162),
        ("debt", "uv run --frozen python v29/tests/test_cordis_debt.py", 136),
        ("concurrency", "uv run --frozen python v29/tests/test_cordis_concurrency.py", 493),
        ("operator", "uv run --frozen python v29/tests/test_cordis_operator.py", 23),
    ]
    check(len(ev.G2_GATE_SPECS) == 8, "exactly eight immutable gate specifications")
    check([spec.name for spec in ev.G2_GATE_SPECS] == [row[0] for row in expected], "gate specification order exact")
    check([spec.command for spec in ev.G2_GATE_SPECS] == [row[1] for row in expected], "gate literal commands exact")
    check([spec.accepted_cases for spec in ev.G2_GATE_SPECS] == [row[2] for row in expected], "gate accepted counts exact")
    check(sum(spec.accepted_cases for spec in ev.G2_GATE_SPECS) == 2585, "accepted gate cases total 2585")
    check(all((ROOT / path).is_file() for path in ev.G2_REQUIRED_ARTIFACT_PATHS), "all required artifact paths exist in the checkout")

    probe = {"x": 1}
    receipt_domain = ev.domain_digest_value_g2(ev.RECEIPT_DOMAIN_G2, probe)
    coverage_domain = ev.domain_digest_value_g2(ev.COVERAGE_DOMAIN_G2, probe)
    g1_domain = ev.domain_digest_value_g2(b"v29.g1.receipt.v2", probe)
    check(len({receipt_domain, coverage_domain, g1_domain}) == 3, "domain separation produces distinct digests")


def check_positive_and_matrix_parser(context: dict[str, Any], receipt: dict[str, Any], coverage: dict[str, Any], row_set: ev.MatrixRowSetG2) -> None:
    global REAL_MATRIX_EXTRACTION
    check(len(row_set.rows) == 22, "synthetic parser fixture extracts 22 rows across §3, §4, and §4e.1")
    check(sum(1 for row in row_set.rows if row.section == "3") == 7, "synthetic fixture has seven §3 non-claims")
    check(sum(1 for row in row_set.rows if row.section == "4") == 9, "synthetic fixture has nine direct §4 rows")
    check(sum(1 for row in row_set.rows if row.section == "4e.1") == 6, "synthetic fixture has six explicit park rows")
    check(row_set.digest == ev.matrix_row_set_digest_g2(row_set.rows), "matrix row-set digest recomputes")

    ev.validate_receipt_g2(receipt, context)
    check(True, "valid positive receipt accepted")
    ev.validate_coverage_g2(coverage, context)
    check(True, "valid positive coverage accepted")
    ev.validate_receipt_coverage_consistency_g2(receipt, coverage, context)
    check(True, "valid positive receipt/coverage pair accepted")
    check(coverage["summary"] == {"total": 22, "pass": 2, "partial": 2, "not_run": 11, "not_applicable": 7}, "positive coverage summary exact")
    check(len(coverage["missing"]) == 11, "positive coverage missing list exact")
    check(len(coverage["incomplete"]) == 13, "positive coverage incomplete list exact")
    check(coverage["verdict"] == "incomplete", "green receipt remains honest incomplete G2 coverage")

    real_matrix = (ROOT / "docs/reviews/v29-g2-conformance-matrix.md").read_text(encoding="utf-8")
    try:
        real_rows = ev.parse_matrix_rows_g2(real_matrix)
    except ev.MatrixParseError as exc:
        # B7-S1 runs before B7-S2 marks the real matrix. This branch is a
        # transitional report only; once the matrix is marked, the success
        # branch below is mandatory and keeps this test green.
        REAL_MATRIX_EXTRACTION = "unmarked: " + str(exc)
        check(
            "unmarked" in str(exc) or "missing" in str(exc),
            "pre-B7-S2 real matrix fails closed only because it is unmarked/incomplete",
        )
    else:
        REAL_MATRIX_EXTRACTION = f"rows={len(real_rows.rows)} digest={real_rows.digest}"
        check(
            {row.section for row in real_rows.rows} == ev.MATRIX_SECTIONS,
            "marked real matrix extracts exactly sections 3, 4, and 4e.1",
        )


def check_matrix_parser_negatives(row_set: ev.MatrixRowSetG2) -> None:
    original = make_matrix_text()
    original_digest = row_set.digest
    changed_appendix = original.replace("B6 appendix prose may change without changing the row-set digest", "changed B6 appendix prose")
    check(ev.parse_matrix_rows_g2(changed_appendix).digest == original_digest, "changing §4f evidence prose leaves matrix row-set digest unchanged")
    changed_metadata = original.replace("original appendix text", "changed appendix item value")
    check(ev.parse_matrix_rows_g2(changed_metadata).digest == original_digest, "item/value evidence metadata is not an independent coverage row")
    changed_remaining_action = original.replace("This prose is evidence metadata and is outside the normative row-set digest.", "Changed remaining-action prose.")
    check(ev.parse_matrix_rows_g2(changed_remaining_action).digest == original_digest, "changing §5 prose leaves matrix row-set digest unchanged")
    fenced_example = original + "\n```text\n| row_id | section | criterion | source | coverage_rule | evidence_gates | declared_result |\n|---|---|---|---|---|---|---|\n| G2-FENCED | 4 | fenced non-row | x | none | [] | not_run |\n```\n"
    check(ev.parse_matrix_rows_g2(fenced_example).digest == original_digest, "fenced examples are not normative matrix rows")

    inverse_line = "| G2-INVERSE-TEARDOWN | 4 | inverse, compensation, and teardown ordering | design §5.5 and the accepted inverse gate | all | [\"inverse\"] | pass |"
    added = original.replace(inverse_line, inverse_line + "\n| G2-ADDED-ROW | 4 | synthetic added criterion | synthetic source | none | [] | not_run |")
    check(ev.parse_matrix_rows_g2(added).digest != original_digest, "adding a marked normative row changes the digest")
    removed = original.replace(inverse_line + "\n", "")
    check(ev.parse_matrix_rows_g2(removed).digest != original_digest, "removing a marked normative row changes the digest")
    altered = original.replace("inverse, compensation, and teardown ordering", "inverse and compensation ordering", 1)
    check(ev.parse_matrix_rows_g2(altered).digest != original_digest, "changing normative criterion text changes the digest")

    duplicate = original.replace("| G2-PIN-COEFFECT |", "| G2-COMMAND-API |", 1)
    expect_rejection("duplicate matrix row id rejected", lambda: ev.parse_matrix_rows_g2(duplicate))
    malformed = original.replace('["inverse"]', "not-json", 1)
    expect_rejection("malformed matrix gate binding rejected", lambda: ev.parse_matrix_rows_g2(malformed))
    unknown = original.replace('["inverse"]', '["unknown_gate"]', 1)
    expect_rejection("unknown matrix gate binding rejected", lambda: ev.parse_matrix_rows_g2(unknown))
    bad_rule = original.replace("| all | [\"inverse\"] | pass |", "| transitive | [\"inverse\"] | pass |", 1)
    expect_rejection("unknown matrix coverage rule rejected", lambda: ev.parse_matrix_rows_g2(bad_rule))
    na_with_gate = original.replace("| not_applicable | [] | not_applicable |", "| not_applicable | [\"kernel\"] | not_applicable |", 1)
    expect_rejection("not_applicable row with gate evidence rejected", lambda: ev.parse_matrix_rows_g2(na_with_gate))
    reid = original.replace("| G2-PIN-COEFFECT |", "| G2-PIN-RENAMED |", 1)
    check(ev.parse_matrix_rows_g2(reid).digest != original_digest, "re-IDing a normative row changes the digest")

    declared_mismatch = original.replace("| all | [\"inverse\"] | pass |", "| all | [\"inverse\"] | not_run |", 1)
    mismatched_rows = ev.parse_matrix_rows_g2(declared_mismatch)
    expect_rejection(
        "declared result disagreeing with green derivation rejected",
        lambda: ev.build_coverage_rows_g2(mismatched_rows, ev.green_gate_results_g2(), receipt_ready=True),
    )
    partial_upgrade = original.replace("| partial | [\"kernel\", \"install\"] | partial |", "| partial | [\"kernel\", \"install\"] | pass |", 1)
    upgraded_rows = ev.parse_matrix_rows_g2(partial_upgrade)
    expect_rejection(
        "partial rule upgraded to pass rejected",
        lambda: ev.build_coverage_rows_g2(upgraded_rows, ev.green_gate_results_g2(), receipt_ready=True),
    )
    missing_gate_results = ev.green_gate_results_g2()
    missing_gate_results.pop("inverse")
    expect_rejection(
        "all rule with a missing bound gate rejected",
        lambda: ev.derive_matrix_results_g2(row_set, missing_gate_results, receipt_ready=True),
    )
    not_run_results = ev.green_gate_results_g2()
    not_run_results["inverse"] = "not_run"
    expect_rejection(
        "all rule pass with a not_run bound gate rejected",
        lambda: ev.derive_matrix_results_g2(row_set, not_run_results, receipt_ready=True),
    )
    failed_results = ev.green_gate_results_g2()
    failed_results["inverse"] = "fail"
    expect_rejection(
        "all rule pass with a failed bound gate rejected",
        lambda: ev.derive_matrix_results_g2(row_set, failed_results, receipt_ready=True),
    )

    receipt_line = next(line for line in original.splitlines() if line.startswith("| G2-RECEIPT-COVERAGE |"))
    no_receipt_row = original.replace(receipt_line + "\n", "")
    expect_rejection("matrix missing reserved receipt row rejected", lambda: ev.parse_matrix_rows_g2(no_receipt_row))
    no_parks = original.split("### 4e.1 Explicit parks inside the debt gate", 1)[0] + "## 5. Remaining action\n"
    expect_rejection("matrix missing marked §4e.1 rows rejected", lambda: ev.parse_matrix_rows_g2(no_parks))
    legacy = "## 3. Explicit non-claims\n\n- unmarked nonclaim\n\n## 4. G2 gate rows still to cover\n\n| criterion (source) | row status |\n|---|---|\n| x | not_run |\n"
    expect_rejection("unmarked §3/§4 matrix rows rejected", lambda: ev.parse_matrix_rows_g2(legacy))
    appendix_criterion = original.replace("| item | value |", "| criterion | value |", 1)
    expect_rejection("unmarked appendix criterion table rejected", lambda: ev.parse_matrix_rows_g2(appendix_criterion))


def check_receipt_rejections(receipt: dict[str, Any], context: dict[str, Any]) -> None:
    simple_mutations: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
        ("wrong receipt schema rejected", lambda doc: doc.__setitem__("schema_id", "v29-g1-receipt-v2")),
        ("wrong receipt version rejected", lambda doc: doc.__setitem__("v", 2)),
        ("wrong receipt gate rejected", lambda doc: doc.__setitem__("gate", "G1")),
        ("wrong receipt profile rejected", lambda doc: doc.__setitem__("profile", "g1")),
        ("wrong receipt command rejected", lambda doc: doc.__setitem__("command", ["python", "-m", "v29.migrations"])),
        ("uppercase run id rejected", lambda doc: doc.__setitem__("run_id", doc["run_id"].upper())),
        ("malformed run id rejected", lambda doc: doc.__setitem__("run_id", "not-a-uuid")),
        ("malformed start timestamp rejected", lambda doc: doc.__setitem__("started_at", "2026-12-19 00:00:00Z")),
        ("non-UTC finish timestamp rejected", lambda doc: doc.__setitem__("finished_at", "2026-12-19T00:01:00+00:00")),
        ("finish before start rejected", lambda doc: (doc.__setitem__("started_at", "2026-12-19T00:02:00Z"), doc.__setitem__("finished_at", "2026-12-19T00:01:00Z"))),
        ("fail_red verdict rejected for persisted green pair", lambda doc: doc.__setitem__("verdict", "fail_red")),
        ("not_run verdict rejected for persisted green pair", lambda doc: doc.__setitem__("verdict", "not_run")),
        ("unknown verdict rejected", lambda doc: doc.__setitem__("verdict", "complete")),
        ("boolean receipt version rejected", lambda doc: doc.__setitem__("v", True)),
    ]
    for label, mutator in simple_mutations:
        receipt_mutation_case(label, receipt, context, mutator)

    migration_mutations = [
        ("applied set including reserved version 6 rejected", lambda doc: doc["migrations"].__setitem__("applied_versions", [1, 2, 3, 4, 5, 6, 7])),
        ("applied set omitting version 7 rejected", lambda doc: doc["migrations"].__setitem__("applied_versions", [1, 2, 3, 4, 5])),
        ("reordered applied versions rejected", lambda doc: doc["migrations"].__setitem__("applied_versions", [1, 2, 3, 4, 7, 5])),
        ("marked reserved hole rejected", lambda doc: doc["migrations"].__setitem__("reserved_hole_unmarked", False)),
        ("wrong topological order rejected", lambda doc: doc["migrations"].__setitem__("topological_order", [1, 2, 3, 4, 7, 5])),
        ("wrong ledger row count rejected", lambda doc: doc["migrations"].__setitem__("ledger_rows", 5)),
        ("incomplete replay rejected", lambda doc: doc["migrations"].__setitem__("replay_idempotent", False)),
        ("wrong migration step digest rejected", lambda doc: doc["migrations"]["steps"][0].__setitem__("step_sha256", ZERO_SHA256)),
        ("wrong migration step name rejected", lambda doc: doc["migrations"]["steps"][0].__setitem__("name", "0001_renamed")),
        ("boolean migration version rejected", lambda doc: doc["migrations"]["steps"][0].__setitem__("version", True)),
    ]
    for label, mutator in migration_mutations:
        receipt_mutation_case(label, receipt, context, mutator)

    postgres_mutations = [
        ("wrong server_version_num rejected", lambda doc: doc["postgres"].__setitem__("server_version_num", 180003)),
        ("postgres major failure rejected", lambda doc: doc["postgres"].__setitem__("major_ok", False)),
        ("recorded DSN rejected", lambda doc: doc["postgres"].__setitem__("dsn_recorded", True)),
        ("non-scratch connection label rejected", lambda doc: doc["postgres"].__setitem__("connection", "tcp")),
    ]
    for label, mutator in postgres_mutations:
        receipt_mutation_case(label, receipt, context, mutator)

    generation_mutations = [
        ("composer check failure rejected", lambda doc: doc["generation"].__setitem__("result", "fail")),
        ("composer command mismatch rejected", lambda doc: doc["generation"].__setitem__("command", "python tools/compose_schema_v2.py --check")),
        ("wrong raw schema digest rejected", lambda doc: doc["generation"].__setitem__("schema_v2_sha256", ZERO_SHA256)),
        ("wrong manifest digest rejected", lambda doc: doc["generation"].__setitem__("manifest_sha256", ZERO_SHA256)),
        ("wrong step digest rejected", lambda doc: doc["generation"].__setitem__("step_sha256", ZERO_SHA256)),
        ("confused composed function count rejected", lambda doc: doc["generation"].__setitem__("function_count", 174)),
        ("confused declared function count rejected", lambda doc: doc["generation"].__setitem__("declared_function_count", 175)),
        ("missing stub replacement rejected", lambda doc: doc["generation"].__setitem__("stub_replacements", [])),
        ("unexpected stub replacement rejected", lambda doc: doc["generation"].__setitem__("stub_replacements", ["other_stub"])),
    ]
    for label, mutator in generation_mutations:
        receipt_mutation_case(label, receipt, context, mutator)

    function_mutations = [
        ("missing function row rejected", lambda doc: doc["function_inventory"]["rows"].pop(0)),
        ("duplicate function row rejected", lambda doc: doc["function_inventory"]["rows"].append(copy.deepcopy(doc["function_inventory"]["rows"][0]))),
        ("renamed function row rejected", lambda doc: doc["function_inventory"]["rows"][0].__setitem__("qualified_name", "v29_cordis.renamed")),
        ("wrongly owned function row rejected", lambda doc: doc["function_inventory"]["rows"][0].__setitem__("owner", "v29_runtime")),
        ("wrongly signed function row rejected", lambda doc: doc["function_inventory"]["rows"][0].__setitem__("security_mode", "definer" if doc["function_inventory"]["rows"][0]["security_mode"] == "invoker" else "invoker")),
        ("wrong search path function row rejected", lambda doc: doc["function_inventory"]["rows"][0].__setitem__("proconfig", ["search_path=pg_catalog"])),
        ("wrong function body digest rejected", lambda doc: doc["function_inventory"]["rows"][0].__setitem__("prosrc_sha256", ZERO_SHA256)),
        ("forged function row count rejected", lambda doc: doc["function_inventory"].__setitem__("row_count", doc["function_inventory"]["row_count"] + 1)),
        ("confused function live count rejected", lambda doc: doc["function_inventory"].__setitem__("live_count", 175)),
        ("confused function declared count rejected", lambda doc: doc["function_inventory"].__setitem__("declared_count", 175)),
    ]
    for label, mutator in function_mutations:
        receipt_mutation_case(label, receipt, context, mutator)

    def add_extra_function(doc: dict[str, Any]) -> None:
        row = copy.deepcopy(doc["function_inventory"]["rows"][0])
        row["qualified_name"] = "v29_cordis.zz_extra"
        doc["function_inventory"]["rows"].append(row)
        doc["function_inventory"]["rows"].sort(key=lambda item: (item["qualified_name"], item["identity_arguments"]))

    receipt_mutation_case("extra function row rejected", receipt, context, add_extra_function)

    acl_mutations = [
        ("missing ACL row rejected", lambda doc: doc["acl_inventory"]["rows"].pop(0)),
        ("duplicated ACL row rejected", lambda doc: doc["acl_inventory"]["rows"].append(copy.deepcopy(doc["acl_inventory"]["rows"][0]))),
        ("ACL identity arguments removed rejected", lambda doc: next(row for row in doc["acl_inventory"]["rows"] if row["object_type"] == "function").__setitem__("identity_arguments", None)),
        ("non-function ACL identity arguments rejected", lambda doc: next(row for row in doc["acl_inventory"]["rows"] if row["object_type"] == "table").__setitem__("identity_arguments", "")),
        ("column ACL row rejected", lambda doc: next(row for row in doc["acl_inventory"]["rows"] if row["object_type"] == "table").__setitem__("object_type", "column")),
        ("non-owner ACL grant option rejected", lambda doc: next(row for row in doc["acl_inventory"]["rows"] if row["object_type"] == "function" and row["grantee"] != row["owner"]).__setitem__("grantable", True)),
        ("unexpected ACL grant rejected", lambda doc: doc["acl_inventory"]["rows"][0].__setitem__("grantee", "v29_runtime")),
        ("PUBLIC ACL grant rejected", lambda doc: doc["acl_inventory"]["rows"][0].__setitem__("grantee", "PUBLIC")),
        ("forged ACL row count rejected", lambda doc: doc["acl_inventory"].__setitem__("row_count", doc["acl_inventory"]["row_count"] + 1)),
    ]
    for label, mutator in acl_mutations:
        receipt_mutation_case(label, receipt, context, mutator)

    cleanup_mutations = [
        ("cleanup socket_removed false rejected", lambda doc: doc["cleanup_proof"].__setitem__("socket_removed", False)),
        ("cleanup pg_ctl nonzero rejected", lambda doc: doc["cleanup_proof"].__setitem__("pg_ctl_returncode", 1)),
        ("cleanup postmaster pid present rejected", lambda doc: doc["cleanup_proof"].__setitem__("postmaster_pid_absent", False)),
        ("cleanup root retained rejected", lambda doc: doc["cleanup_proof"].__setitem__("root_removed", False)),
        ("cleanup not destroyed rejected", lambda doc: doc["cleanup_proof"].__setitem__("destroyed", False)),
        ("boolean cleanup returncode rejected", lambda doc: doc["cleanup_proof"].__setitem__("pg_ctl_returncode", False)),
        ("integer cleanup boolean rejected", lambda doc: doc["cleanup_proof"].__setitem__("postmaster_pid_absent", 1)),
    ]
    for label, mutator in cleanup_mutations:
        receipt_mutation_case(label, receipt, context, mutator)

    artifact_mutations = [
        ("missing runner artifact digest rejected", lambda doc: doc["artifact_digests"].pop("v29/migrations.py")),
        ("stale runner artifact digest rejected", lambda doc: doc["artifact_digests"].__setitem__("v29/migrations.py", ZERO_SHA256)),
        ("extra artifact digest rejected", lambda doc: doc["artifact_digests"].__setitem__("v29/extra.py", ZERO_SHA256)),
        ("uppercase artifact digest rejected", lambda doc: doc["artifact_digests"].__setitem__("v29/migrations.py", "A" * 64)),
    ]
    for label, mutator in artifact_mutations:
        receipt_mutation_case(label, receipt, context, mutator)

    tail_mutations = [
        ("external IO count nonzero rejected", lambda doc: doc.__setitem__("external_io_count", 1)),
        ("retry count nonzero rejected", lambda doc: doc.__setitem__("retry_count", 1)),
        ("boolean external IO count rejected", lambda doc: doc.__setitem__("external_io_count", False)),
        ("boolean retry count rejected", lambda doc: doc.__setitem__("retry_count", False)),
        ("notes sentence mismatch rejected", lambda doc: doc.__setitem__("notes", "complete G2 closure")),
        ("receipt extra key rejected", lambda doc: doc.__setitem__("extra", True)),
    ]
    for label, mutator in tail_mutations:
        receipt_mutation_case(label, receipt, context, mutator)

    missing_generation = copy.deepcopy(receipt)
    missing_generation.pop("generation")
    expect_rejection("composer check evidence missing rejected", lambda: ev.validate_receipt_g2(missing_generation, context))
    missing_generation_result = copy.deepcopy(receipt)
    missing_generation_result["generation"].pop("result")
    expect_rejection("composer check result missing rejected", lambda: ev.validate_receipt_g2(missing_generation_result, context))

    for removed_key in ("gate", "migrations", "gates", "receipt_digest"):
        changed = copy.deepcopy(receipt)
        changed.pop(removed_key)
        expect_rejection(f"receipt missing {removed_key} rejected", lambda changed=changed: ev.validate_receipt_g2(changed, context))

    forged = copy.deepcopy(receipt)
    forged["receipt_digest"] = ZERO_SHA256
    expect_rejection("forged receipt digest rejected", lambda: ev.validate_receipt_g2(forged, context))
    wrong_g2_domain = copy.deepcopy(receipt)
    wrong_g2_domain["receipt_digest"] = ev.domain_digest_g2(ev.COVERAGE_DOMAIN_G2, wrong_g2_domain, "receipt_digest")
    expect_rejection("receipt digest under wrong G2 domain rejected", lambda: ev.validate_receipt_g2(wrong_g2_domain, context))
    wrong_g1_domain = copy.deepcopy(receipt)
    wrong_g1_domain["receipt_digest"] = ev.domain_digest_g2(b"v29.g1.receipt.v2", wrong_g1_domain, "receipt_digest")
    expect_rejection("receipt digest under G1 domain rejected", lambda: ev.validate_receipt_g2(wrong_g1_domain, context))

    forged_inventory_digest = copy.deepcopy(receipt)
    forged_inventory_digest["function_inventory"]["inventory_digest"] = ZERO_SHA256
    refresh_receipt_derived(forged_inventory_digest)
    forged_inventory_digest["function_inventory"]["inventory_digest"] = ZERO_SHA256
    forged_inventory_digest["receipt_digest"] = ev.domain_digest_g2(ev.RECEIPT_DOMAIN_G2, forged_inventory_digest, "receipt_digest")
    expect_rejection("forged function inventory digest rejected", lambda: ev.validate_receipt_g2(forged_inventory_digest, context))

    forged_acl_digest = copy.deepcopy(receipt)
    forged_acl_digest["acl_inventory"]["inventory_digest"] = ZERO_SHA256
    forged_acl_digest["receipt_digest"] = ev.domain_digest_g2(ev.RECEIPT_DOMAIN_G2, forged_acl_digest, "receipt_digest")
    expect_rejection("forged ACL digest rejected", lambda: ev.validate_receipt_g2(forged_acl_digest, context))

    forged_cleanup_digest = copy.deepcopy(receipt)
    forged_cleanup_digest["cleanup_proof"]["proof_digest"] = ZERO_SHA256
    forged_cleanup_digest["receipt_digest"] = ev.domain_digest_g2(ev.RECEIPT_DOMAIN_G2, forged_cleanup_digest, "receipt_digest")
    expect_rejection("forged cleanup digest rejected", lambda: ev.validate_receipt_g2(forged_cleanup_digest, context))


def check_gate_rejections(receipt: dict[str, Any], context: dict[str, Any]) -> None:
    for index, spec in enumerate(ev.G2_GATE_SPECS):
        def remove_gate(doc: dict[str, Any], index=index) -> None:
            doc["gates"].pop(index)
        receipt_mutation_case(f"accepted gate {spec.name} removed rejected", receipt, context, remove_gate)

    gate_mutations = [
        ("duplicate gate rejected", lambda doc: doc["gates"].__setitem__(0, copy.deepcopy(doc["gates"][1]))),
        ("unknown gate rejected", lambda doc: doc["gates"][0].__setitem__("name", "unknown")),
        ("wrong literal gate command rejected", lambda doc: doc["gates"][0].__setitem__("command", "uv run python v29/tests/test_cordis_b5_kernel.py")),
        ("wrong accepted gate case count rejected", lambda doc: doc["gates"][0].__setitem__("case_count", 95)),
        ("zero gate case count rejected", lambda doc: doc["gates"][0].__setitem__("case_count", 0)),
        ("aggregate case total other than 2585 rejected", lambda doc: doc["gates"][0].__setitem__("case_count", 97)),
        ("nonzero gate exit rejected", lambda doc: doc["gates"][0].__setitem__("exit_code", 1)),
        ("failed gate under pass_green rejected", lambda doc: doc["gates"][0].__setitem__("result", "fail")),
        ("not_run gate under pass_green rejected", lambda doc: doc["gates"][0].__setitem__("result", "not_run")),
        ("stale gate source digest rejected", lambda doc: doc["gates"][0].__setitem__("source_sha256", ZERO_SHA256)),
        ("missing gate key rejected", lambda doc: doc["gates"][0].pop("case_count")),
        ("boolean gate exit code rejected", lambda doc: doc["gates"][0].__setitem__("exit_code", False)),
    ]
    for label, mutator in gate_mutations:
        receipt_mutation_case(label, receipt, context, mutator)

    forged_gate_set = copy.deepcopy(receipt)
    forged_gate_set["gate_set_digest"] = ZERO_SHA256
    forged_gate_set["receipt_digest"] = ev.domain_digest_g2(ev.RECEIPT_DOMAIN_G2, forged_gate_set, "receipt_digest")
    expect_rejection("forged gate_set_digest rejected", lambda: ev.validate_receipt_g2(forged_gate_set, context))


def check_gate_output_classifier() -> None:
    spec = ev.G2_GATE_SPECS[0]
    passed_line = "[passed] v29 gate; cases=96; vectors_pass=0\n"
    result = ev.classify_gate_output_g2(spec, 0, passed_line)
    check((result.result, result.case_count, result.vectors_pass, result.reason) == ("pass", 96, 0, "pass"), "valid terminal passed line classified pass")
    result = ev.classify_gate_output_g2(spec, 0, "[not_run] missing PostgreSQL\n")
    check(result.result == "not_run", "exit 0 plus not_run output classified not_run")
    check(ev.classify_gate_output_g2(spec, 0, "").result == "fail", "missing terminal passed line classified fail")
    check(ev.classify_gate_output_g2(spec, 0, passed_line + passed_line).result == "fail", "duplicate passed lines classified fail")
    check(ev.classify_gate_output_g2(spec, 0, passed_line.replace("cases=96", "cases=95")).result == "fail", "wrong output case count classified fail")
    check(ev.classify_gate_output_g2(spec, 0, passed_line.replace("vectors_pass=0", "vectors_pass=1")).result == "fail", "nonzero vector count classified fail")
    check(ev.classify_gate_output_g2(spec, 1, passed_line).result == "fail", "nonzero gate exit classified fail")
    check(ev.classify_gate_output_g2(spec, 0, "[failed] v29 gate; cases=1; vectors_pass=0\n").result == "fail", "failed terminal line classified fail")
    check(ev.classify_gate_output_g2(spec, 0, "[park] axis\n" + passed_line).result == "pass", "park lines do not convert a green terminal line")
    trailing = ev.classify_gate_output_g2(spec, 0, passed_line + "unexpected trailing output\n")
    check(trailing.result == "fail" and trailing.reason == "passed_line_not_terminal", "passed line with trailing output is not terminal")
    conflict = ev.classify_gate_output_g2(spec, 0, passed_line + "[not_run] missing\n")
    check(conflict.result == "fail" and conflict.reason == "conflicting_terminal_lines", "conflicting terminal lines fail closed")


def check_coverage_rejections(coverage: dict[str, Any], context: dict[str, Any]) -> None:
    identity_mutations = [
        ("wrong coverage schema rejected", lambda doc: doc.__setitem__("schema_id", "v29-g1-coverage-v2")),
        ("wrong coverage version rejected", lambda doc: doc.__setitem__("v", 2)),
        ("wrong coverage gate rejected", lambda doc: doc.__setitem__("gate", "G1")),
        ("wrong coverage profile rejected", lambda doc: doc.__setitem__("profile", "g1")),
        ("wrong coverage command rejected", lambda doc: doc.__setitem__("command", [])),
        ("wrong coverage run id rejected", lambda doc: doc.__setitem__("run_id", "AAAAAAAA-AAAA-AAAA-AAAA-AAAAAAAAAAAA")),
        ("wrong coverage timestamps rejected", lambda doc: (doc.__setitem__("started_at", "2026-12-19T00:02:00Z"), doc.__setitem__("finished_at", "2026-12-19T00:01:00Z"))),
        ("wrong matrix path rejected", lambda doc: doc.__setitem__("matrix_path", "docs/reviews/other.md")),
        ("wrong parser version rejected", lambda doc: doc.__setitem__("parser_version", "v0")),
        ("wrong matrix row-set digest rejected", lambda doc: doc.__setitem__("matrix_row_set_digest", ZERO_SHA256)),
    ]
    for label, mutator in identity_mutations:
        coverage_mutation_case(label, coverage, context, mutator)

    row_mutations = [
        ("coverage matrix row dropped rejected", lambda doc: doc["rows"].pop(0)),
        ("coverage matrix row duplicated rejected", lambda doc: doc["rows"].append(copy.deepcopy(doc["rows"][0]))),
        ("coverage matrix row re-IDed rejected", lambda doc: doc["rows"][0].__setitem__("row_id", "G2-RENAMED")),
        ("coverage altered criterion rejected", lambda doc: doc["rows"][0].__setitem__("criterion", "altered criterion")),
        ("coverage altered binding rejected", lambda doc: doc["rows"][2].__setitem__("evidence_gates", ["kernel"])),
        ("coverage row order swap rejected", lambda doc: doc["rows"].__setitem__(0, copy.deepcopy(doc["rows"][1]))),
    ]
    for label, mutator in row_mutations:
        coverage_mutation_case(label, coverage, context, mutator)

    def add_row(doc: dict[str, Any]) -> None:
        row = copy.deepcopy(doc["rows"][-1])
        row["row_id"] = "G2-EXTRA"
        doc["rows"].append(row)
    coverage_mutation_case("coverage matrix row added rejected", coverage, context, add_row)

    first_not_run = next(index for index, row in enumerate(coverage["rows"]) if row["result"] == "not_run")
    first_partial = next(index for index, row in enumerate(coverage["rows"]) if row["result"] == "partial")
    first_na = next(index for index, row in enumerate(coverage["rows"]) if row["result"] == "not_applicable")
    result_mutations = [
        ("not_run row claimed pass rejected", lambda doc: doc["rows"][first_not_run].__setitem__("result", "pass")),
        ("partial row claimed pass rejected", lambda doc: doc["rows"][first_partial].__setitem__("result", "pass")),
        ("not_applicable row supplied gate evidence rejected", lambda doc: doc["rows"][first_na].__setitem__("evidence_gates", ["kernel"])),
    ]
    for label, mutator in result_mutations:
        coverage_mutation_case(label, coverage, context, mutator)

    summary_mutations = [
        ("wrong summary total rejected", lambda doc: doc["summary"].__setitem__("total", 21)),
        ("wrong summary pass count rejected", lambda doc: doc["summary"].__setitem__("pass", 3)),
        ("wrong summary partial count rejected", lambda doc: doc["summary"].__setitem__("partial", 1)),
        ("wrong summary not_run count rejected", lambda doc: doc["summary"].__setitem__("not_run", 10)),
        ("wrong summary not_applicable count rejected", lambda doc: doc["summary"].__setitem__("not_applicable", 6)),
        ("wrong missing list rejected", lambda doc: doc.__setitem__("missing", doc["missing"][1:])),
        ("wrong incomplete list rejected", lambda doc: doc.__setitem__("incomplete", doc["incomplete"][1:])),
        ("wrong coverage verdict rejected", lambda doc: doc.__setitem__("verdict", "complete")),
    ]
    for label, mutator in summary_mutations:
        coverage_mutation_case(label, coverage, context, mutator)

    identity_digest_mutations = [
        ("wrong coverage gate-set identity rejected", lambda doc: doc.__setitem__("gate_set_digest", ZERO_SHA256)),
        ("wrong coverage guarded-step identity rejected", lambda doc: doc.__setitem__("guarded_step_digest", ZERO_SHA256)),
        ("wrong coverage function inventory identity rejected", lambda doc: doc.__setitem__("function_inventory_digest", ZERO_SHA256)),
        ("wrong coverage ACL inventory identity rejected", lambda doc: doc.__setitem__("acl_inventory_digest", ZERO_SHA256)),
        ("wrong coverage cleanup identity rejected", lambda doc: doc.__setitem__("cleanup_proof_digest", ZERO_SHA256)),
    ]
    for label, mutator in identity_digest_mutations:
        coverage_mutation_case(label, coverage, context, mutator)

    for removed_key in ("rows", "summary", "receipt_digest", "coverage_digest"):
        changed = copy.deepcopy(coverage)
        changed.pop(removed_key)
        expect_rejection(f"coverage missing {removed_key} rejected", lambda changed=changed: ev.validate_coverage_g2(changed, context))

    forged = copy.deepcopy(coverage)
    forged["coverage_digest"] = ZERO_SHA256
    expect_rejection("forged coverage digest rejected", lambda: ev.validate_coverage_g2(forged, context))
    wrong_g2_domain = copy.deepcopy(coverage)
    wrong_g2_domain["coverage_digest"] = ev.domain_digest_g2(ev.RECEIPT_DOMAIN_G2, wrong_g2_domain, "coverage_digest")
    expect_rejection("coverage digest under wrong G2 domain rejected", lambda: ev.validate_coverage_g2(wrong_g2_domain, context))
    wrong_g1_domain = copy.deepcopy(coverage)
    wrong_g1_domain["coverage_digest"] = ev.domain_digest_g2(b"v29.g1.coverage.v2", wrong_g1_domain, "coverage_digest")
    expect_rejection("coverage digest under G1 domain rejected", lambda: ev.validate_coverage_g2(wrong_g1_domain, context))


def _refresh_pair(receipt: dict[str, Any], coverage: dict[str, Any]) -> None:
    refresh_receipt_derived(receipt)
    refresh_coverage_derived(coverage)


def consistency_mutation_case(
    label: str,
    receipt: dict[str, Any],
    coverage: dict[str, Any],
    context: Mapping[str, Any],
    mutator: Callable[[dict[str, Any], dict[str, Any]], None],
) -> None:
    for mode in ("stale-digest", "redigested"):
        changed_receipt = copy.deepcopy(receipt)
        changed_coverage = copy.deepcopy(coverage)
        mutator(changed_receipt, changed_coverage)
        if mode == "redigested":
            _refresh_pair(changed_receipt, changed_coverage)
        expect_rejection(
            f"{label} [{mode}]",
            lambda: ev.validate_receipt_coverage_consistency_g2(changed_receipt, changed_coverage, context),
        )


def check_consistency_rejections(receipt: dict[str, Any], coverage: dict[str, Any], context: dict[str, Any]) -> None:
    mutations = [
        ("run ID mismatch rejected", lambda r, c: c.__setitem__("run_id", "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")),
        ("started_at mismatch rejected", lambda r, c: c.__setitem__("started_at", "2026-12-19T00:00:01Z")),
        ("finished_at mismatch rejected", lambda r, c: c.__setitem__("finished_at", "2026-12-19T00:02:00Z")),
        ("command mismatch rejected", lambda r, c: c.__setitem__("command", [])),
        ("gate-set identity mismatch rejected", lambda r, c: c.__setitem__("gate_set_digest", ZERO_SHA256)),
        ("step identity mismatch rejected", lambda r, c: c.__setitem__("guarded_step_digest", ZERO_SHA256)),
        ("function inventory identity mismatch rejected", lambda r, c: c.__setitem__("function_inventory_digest", ZERO_SHA256)),
        ("ACL inventory identity mismatch rejected", lambda r, c: c.__setitem__("acl_inventory_digest", ZERO_SHA256)),
        ("cleanup identity mismatch rejected", lambda r, c: c.__setitem__("cleanup_proof_digest", ZERO_SHA256)),
        ("wrong receipt_digest back-link rejected", lambda r, c: c.__setitem__("receipt_digest", ZERO_SHA256)),
        ("coverage referencing unknown gate rejected", lambda r, c: c["rows"][2].__setitem__("evidence_gates", ["unknown"])),
    ]
    for label, mutator in mutations:
        consistency_mutation_case(label, receipt, coverage, context, mutator)

    missing_backlink = copy.deepcopy(coverage)
    missing_backlink.pop("receipt_digest")
    expect_rejection(
        "missing receipt_digest back-link rejected",
        lambda: ev.validate_receipt_coverage_consistency_g2(receipt, missing_backlink, context),
    )


def check_leakage_negative_matrix(receipt: dict[str, Any], coverage: dict[str, Any], context: dict[str, Any]) -> None:
    values = [
        "postgresql://example.invalid/db",
        "postgres://example.invalid/db",
        "host=example.invalid",
        "port=5432",
        "/tmp/v29s-abcdef123456",
        ".s.pgsql.5432",
        "password=secret",
        "api_key=secret",
        "Authorization: Bearer secret",
        "sk-test-secret",
        "raw prompt text",
        "raw model content",
        "raw reasoning trace",
    ]
    for value in values:
        changed_receipt = copy.deepcopy(receipt)
        changed_receipt["notes"] = value
        refresh_receipt_derived(changed_receipt)
        expect_rejection(
            f"receipt forbidden nested value {value.split('=')[0][:24]} rejected",
            lambda changed=changed_receipt: ev.validate_receipt_g2(changed, context),
            match="forbidden",
        )
        changed_coverage = copy.deepcopy(coverage)
        changed_coverage["rows"][0]["criterion"] = value
        refresh_coverage_derived(changed_coverage)
        expect_rejection(
            f"coverage forbidden nested value {value.split('=')[0][:24]} rejected",
            lambda changed=changed_coverage: ev.validate_coverage_g2(changed, context),
            match="forbidden",
        )

    forbidden_keys = ["password", "authorization", "api_key", "prompt", "content", "reasoning", "host", "port", "dsn", "socket"]
    for key in forbidden_keys:
        expect_rejection(
            f"forbidden nested key {key} rejected",
            lambda key=key: ev.scan_forbidden_content_g2({"outer": {key: "x"}}, "synthetic nested document"),
        )
    nested = {"outer": [{"deeply": {"nested": "postgres://secret"}}]}
    expect_rejection("scanner inspects canonical nested content", lambda: ev.scan_forbidden_content_g2(nested, "synthetic nested document"))


def run_checks() -> None:
    check_module_purity_and_constants()
    context, receipt, coverage, row_set = build_positive_fixture()
    check_positive_and_matrix_parser(context, receipt, coverage, row_set)
    check_matrix_parser_negatives(row_set)
    check_gate_output_classifier()
    check_receipt_rejections(receipt, context)
    check_gate_rejections(receipt, context)
    check_coverage_rejections(coverage, context)
    check_consistency_rejections(receipt, coverage, context)
    check_leakage_negative_matrix(receipt, coverage, context)


def main() -> int:
    run_checks()
    print(f"[passed] v29 g2 evidence contract; cases={CASES} negative_matrix=pass vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
