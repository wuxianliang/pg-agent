"""I-WORK / I-GATEWAY: DuckDB workspace, trace views, SQL guard, limits."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.domain.errors import CogcodeError, ErrorCode  # noqa: E402
from cogcode.gateway.session import WorkspaceGateway  # noqa: E402
from cogcode.gateway.sqlguard import QueryLimits, validate_read_only  # noqa: E402
from cogcode.workspace.builder import (  # noqa: E402
    build_workspace, open_read_only, verify_workspace,
)
from tests.support.check import (  # noqa: E402
    case, check, equal, main, raises,
)

REV = "11111111-1111-4111-8111-111111111111"
SNAP = "22222222-2222-4222-8222-222222222222"
ANALYSIS = "33333333-3333-4333-8333-333333333333"
VER = "44444444-4444-4444-8444-444444444444"
DESIGN = "55555555-5555-4555-8555-555555555555"
SKEL = "66666666-6666-4666-8666-666666666666"
PROJECT = "77777777-7777-4777-8777-777777777777"
HASH = "a" * 64


def rows() -> dict:
    return {
        "snapshot_meta": [{
            "snapshot_id": SNAP, "snapshot_hash": HASH, "project_id": PROJECT,
            "cognition_revision_id": REV,
            "analysis_run_ids": [ANALYSIS],
            "verification_run_ids": [VER], "workspace_key": "wk",
        }],
        "source_files": [{
            "snapshot_id": SNAP, "path": "p.py", "blob_sha256": HASH,
            "content": "def f() -> int:\n    return 1\n",
        }],
        "cognition_nodes": [{
            "revision_id": REV, "concept_key": "task.priority",
            "kind": "domain_rule", "title": "Priority",
            "responsibility": "rank tasks", "public_contract_json": {"output": "int"},
            "constraints_json": [], "provenance": "model_inferred",
            "node_hash": HASH,
        }],
        "cognition_edges": [{
            "revision_id": REV, "from_key": "task.priority",
            "to_key": "task.priority", "kind": "read_with",
            "strength": "weak", "evidence_json": [],
        }],
        "snapshot_designs": [{"snapshot_id": SNAP, "design_revision_id": DESIGN}],
        "design_sections": [{
            "design_revision_id": DESIGN, "section_key": "priority.rules",
            "module": "p", "content_json": {},
        }],
        "snapshot_skeletons": [{"snapshot_id": SNAP, "skeleton_revision_id": SKEL}],
        "skeleton_symbols": [{
            "skeleton_revision_id": SKEL, "symbol_key": "p:f:function",
            "semantic_key": "p:f:function", "module": "p", "path": "p.py",
            "kind": "function", "signature_json": {}, "allowed_calls_json": [],
            "write_scope_json": ["p.py"],
        }],
        "skeleton_trace": [{
            "skeleton_revision_id": SKEL, "design_revision_id": DESIGN,
            "concept_key": "task.priority", "design_section_key": "priority.rules",
            "symbol_key": "p:f:function",
        }],
        "contract_bindings": [{
            "skeleton_revision_id": SKEL, "contract_key": "priority.deterministic",
            "symbol_key": "p:f:function", "check_mode": "test",
            "required_evidence_json": [],
        }],
        "code_entities": [{
            "analysis_run_id": ANALYSIS, "snapshot_id": SNAP, "path": "p.py",
            "blob_sha256": HASH, "semantic_key": "p:f:function",
            "occurrence_index": 0, "match_ambiguous": False, "kind": "function",
            "signature_hash": "b" * 64, "body_hash": "c" * 64,
            "extractor_status": "agreed", "start_byte": 0, "end_byte": 10,
        }],
        "code_edges": [],
        "evidence_nodes": [{
            "analysis_run_id": ANALYSIS, "snapshot_id": SNAP, "path": "p.py",
            "semantic_key": "p:f:function", "node_key": "d" * 64,
            "raw_type": "function_definition", "start_byte": 0, "end_byte": 10,
            "evidence_json": {},
        }],
        "analysis_runs": [{
            "analysis_run_id": ANALYSIS, "snapshot_id": SNAP,
            "snapshot_hash": HASH, "run_key": "e" * 64, "config_hash": "f" * 64,
            "status": "succeeded", "bundle_sha256": "0" * 64,
        }],
        "verification_runs": [{
            "verification_run_id": VER, "snapshot_id": SNAP,
            "snapshot_hash": HASH, "run_key": "1" * 64, "config_hash": "2" * 64,
            "test_manifest_sha256": "3" * 64, "status": "passed",
            "exit_code": 0, "bundle_sha256": "4" * 64,
        }],
        "verification_case_contracts": [{
            "verification_run_id": VER, "testcase_id": "tests/test_p.py::test_f",
            "contract_key": "priority.deterministic", "status": "passed",
            "duration_ms": 1.0, "evidence_json": {},
        }],
        "contract_results": [],
        "raw_ast_nodes": [],
    }


def make_workspace(temp: str) -> tuple[Path, str, str]:
    path = Path(temp) / "workspace.duckdb"
    build = build_workspace(path, workspace_key="wk",
                            snapshot_meta=rows()["snapshot_meta"][0],
                            rows={key: value for key, value in rows().items()
                                  if key != "snapshot_meta"})
    return path, build.workspace_key, build.artifact_sha256


def test_build_and_trace() -> None:
    with tempfile.TemporaryDirectory() as temp:
        path, key, sha = make_workspace(temp)
        equal(verify_workspace(path, sha), sha)
        connection = open_read_only(path)
        try:
            equal(connection.execute(
                "select count(*) from v_whole_index").fetchone()[0], 1)
            row = connection.execute(
                "select trace_status, testcase_id from v_traceability").fetchone()
            equal(row[0], "trace_present")
            equal(row[1], "tests/test_p.py::test_f")
            equal(connection.execute(
                "select count(*) from cognition_overview(?)", [REV]).fetchone()[0], 1)
        finally:
            connection.close()
        raises(CogcodeError, lambda: verify_workspace(path, "9" * 64),
               "checksum")


def test_gateway_allowed_and_rejected() -> None:
    with tempfile.TemporaryDirectory() as temp:
        path, key, sha = make_workspace(temp)
        gateway = WorkspaceGateway()
        with gateway.open(path, workspace_key=key,
                          expected_artifact_sha256=sha) as session:
            result = session.query("select concept_key from v_whole_index")
            equal(result.rows[0][0], "task.priority")
            equal(result.receipt["workspace_key"], "wk")
            equal(result.receipt["snapshot_hash"], HASH)
            # The gateway does not accept parameters; macros take literals.
            trace = session.query(
                "select testcase_id from trace_concept('" + REV + "', "
                "'task.priority')")
            equal(trace.rows[0][0], "tests/test_p.py::test_f")
            equal(len(session.audit), 2)
        for sql in (
            "create table t(x int)",
            "insert into source_files values ('a','b','c','d')",
            "attach 'x.duckdb' as x",
            "pragma database_list",
            "copy (select 1) to 'x.csv'",
            "select * from read_csv('/etc/passwd')",
            "select * from pg_catalog.pg_class",
            "select * from information_schema.tables",
            "select * from unknown_table",
            "select 1; select 2",
            "call pragma_database_size()",
            "set threads = 4",
        ):
            raises(CogcodeError, lambda sql=sql: validate_read_only(
                sql, {"v_whole_index"}, QueryLimits()), sql)


def test_gateway_limits() -> None:
    with tempfile.TemporaryDirectory() as temp:
        path, key, sha = make_workspace(temp)
        gateway = WorkspaceGateway()
        with gateway.open(path, workspace_key=key,
                          expected_artifact_sha256=sha,
                          limits=QueryLimits(max_rows=5)) as session:
            result = session.query("select * from range(1, 100)")
            equal(len(result.rows), 5)
            equal(result.truncated, True)
            equal(result.receipt["truncated"], True)
        with gateway.open(path, workspace_key=key,
                          expected_artifact_sha256=sha,
                          limits=QueryLimits(max_result_bytes=64)) as session:
            result = session.query("select * from range(1, 100)")
            equal(result.truncated, True)
            check(len(result.rows) < 100)
        # An oversized SQL is rejected before execution.
        raises(CogcodeError, lambda: validate_read_only(
            "select 1" + " " * 20000, {"v_whole_index"},
            QueryLimits(max_sql_bytes=100)), "sql bytes")


def main_entry() -> None:
    case("build_trace", test_build_and_trace)
    case("gateway_allowed_rejected", test_gateway_allowed_and_rejected)
    case("gateway_limits", test_gateway_limits)
    main("I-GATEWAY DuckDB workspace/query")


if __name__ == "__main__":
    main_entry()
