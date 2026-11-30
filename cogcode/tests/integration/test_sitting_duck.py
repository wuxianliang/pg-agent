"""P0-02: real Sitting Duck probe, schema freeze, parse and sandbox gates.

Run with::

    uv run python tests/integration/test_sitting_duck.py

The first adapter INSTALLs ``sitting_duck`` from the DuckDB community
repository (network) into a dedicated temp extension directory; later adapters
reuse that directory and only LOAD.  Set ``COGCODE_SD_EXTENSION_DIR`` to reuse
an already-populated cache for an offline run.

DuckDB 2.0.1 sandbox probe (recorded, not assumed): a cold
``LOAD '<absolute extension path>'`` is refused while
``allow_unsigned_extensions=false`` (direct path loads bypass the repository
signature metadata), and *any* LOAD is refused once
``enable_external_access=false``.  The sandbox case therefore asserts both
refusals and then verifies the supported secure sequence: signed
``LOAD sitting_duck`` by name, ``enable_external_access=false``, the absolute
path LOAD (accepted once loaded), parsing, and an external-file read refusal.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import duckdb  # noqa: E402

from cogcode.analysis.model import FileStatus, RawNode  # noqa: E402
from cogcode.analysis.sitting_duck import (  # noqa: E402
    DUCKDB_VERSION,
    SITTING_DUCK_VERSION,
    SittingDuckAdapter,
)
from cogcode.domain.errors import CogcodeError, ErrorCode  # noqa: E402
from tests.support.check import (  # noqa: E402
    CheckFailure,
    case,
    check,
    equal,
    main,
    raises,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
GOLDEN_PATH = REPO_ROOT / "tests" / "golden" / "sitting_duck_schema.json"

RUN_ID = "0a1b2c3d-4e5f-4a6b-8c9d-0e1f2a3b4c5d"

RAW_ARTIFACT_COLUMNS = [
    "analysis_run_id", "path", "blob_sha256", "node_id", "parent_id", "type",
    "semantic_type", "name", "qualified_name", "scope", "start_line",
    "end_line", "start_column", "end_column", "start_byte", "end_byte",
    "depth", "sibling_index",
]

SAMPLE_SOURCE = (
    "class Widget:\n"
    "    def size(self) -> int:\n"
    "        return 1\n"
    "\n"
    "def helper(value, flag=True):\n"
    "    return value\n"
)
SAMPLE_SHA = hashlib.sha256(SAMPLE_SOURCE.encode("utf-8")).hexdigest()

_ENV_EXT_DIR = os.environ.get("COGCODE_SD_EXTENSION_DIR")
if _ENV_EXT_DIR:
    EXTENSION_DIR = Path(_ENV_EXT_DIR).expanduser()
    _OWNS_EXTENSION_DIR = False
else:
    EXTENSION_DIR = Path(tempfile.mkdtemp(prefix="cogcode-sd-ext-"))
    _OWNS_EXTENSION_DIR = True

_ADAPTER: SittingDuckAdapter | None = None


def adapter() -> SittingDuckAdapter:
    """The shared adapter; its first ``open`` performs the real INSTALL."""
    global _ADAPTER
    if _ADAPTER is None:
        _ADAPTER = SittingDuckAdapter(extension_directory=EXTENSION_DIR)
        _ADAPTER.open()
    return _ADAPTER


def sha(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def quote_sql(value: str) -> str:
    return value.replace("'", "''")


# ---------------------------------------------------------------------------
# Cases
# ---------------------------------------------------------------------------


def test_extension_versions() -> None:
    adapter_under_test = adapter()
    con = adapter_under_test.open()

    equal(duckdb.__version__, DUCKDB_VERSION)
    equal(DUCKDB_VERSION, "2.0.1")
    equal(adapter_under_test.extension_version, SITTING_DUCK_VERSION)
    equal(SITTING_DUCK_VERSION, "v1.19.0")

    install_path = adapter_under_test.extension_install_path
    check(install_path is not None, "extension install path was not recorded")
    extension_file = Path(install_path)
    check(extension_file.is_absolute(), "extension path must be absolute")
    check(extension_file.is_file(), "extension file must exist")
    check(extension_file.name.endswith(".duckdb_extension"),
          "extension path must point at a .duckdb_extension")
    check(extension_file.resolve().is_relative_to(EXTENSION_DIR.resolve()),
          "extension must come from the dedicated extension directory")

    # Parsing is locked down; no file/network access on this connection.
    external_access = con.execute(
        "SELECT current_setting('enable_external_access')"
    ).fetchone()[0]
    equal(external_access, False)

    print(f"[probe] duckdb={duckdb.__version__} "
          f"sitting_duck={adapter_under_test.extension_version}")
    print(f"[probe] extension_path={extension_file}")


def test_parse_sample() -> None:
    adapter_under_test = adapter()
    nodes = adapter_under_test.parse_source(
        SAMPLE_SOURCE,
        path="pkg/mod.py",
        blob_sha256=SAMPLE_SHA,
        analysis_run_id=RUN_ID,
    )

    check(len(nodes) > 0, "sample source produced no raw nodes")
    node_types = {node.type for node in nodes}
    for expected in ("module", "class_definition", "function_definition"):
        check(expected in node_types, f"missing node type {expected}")
    equal(adapter_under_test.last_diagnostics, ())

    for node in nodes:
        equal(node.path, "pkg/mod.py")
        equal(node.blob_sha256, SAMPLE_SHA)
        equal(node.analysis_run_id, RUN_ID)
        check(node.node_id != "", "node_id must not be empty")
        # parse_ast_list_table has no column fields; do not invent them.
        equal(node.start_column, None)
        equal(node.end_column, None)

    # Node ids are run-local but deterministic for the same literal source.
    second = adapter_under_test.parse_source(
        SAMPLE_SOURCE,
        path="pkg/mod.py",
        blob_sha256=SAMPLE_SHA,
        analysis_run_id=RUN_ID,
    )
    equal([node.node_id for node in second], [node.node_id for node in nodes])
    equal([node.type for node in second], [node.type for node in nodes])
    equal(
        [(node.parent_id, node.depth, node.sibling_index) for node in second],
        [(node.parent_id, node.depth, node.sibling_index) for node in nodes],
    )

    # Byte evidence is derived from UTF-8 line starts (half-open range).
    class_node = next(node for node in nodes if node.type == "class_definition")
    equal(class_node.name, "Widget")
    equal(class_node.qualified_name, "Widget")
    method_node = next(
        node for node in nodes
        if node.type == "function_definition" and node.name == "size"
    )
    equal(method_node.qualified_name, "Widget.size")
    check(class_node.start_byte is not None, "class node has no start byte")
    check(class_node.end_byte is not None, "class node has no end byte")
    assert class_node.start_byte is not None and class_node.end_byte is not None
    snippet = SAMPLE_SOURCE.encode("utf-8")[
        class_node.start_byte:class_node.end_byte
    ].decode("utf-8")
    equal(snippet, "class Widget:\n    def size(self) -> int:\n        return 1")

    # Non-ASCII source: byte offsets must be UTF-8 offsets, not code points.
    utf8_source = 'x = "é"  # café\n'
    utf8_nodes = adapter_under_test.parse_source(
        utf8_source,
        path="pkg/utf8.py",
        blob_sha256=sha(utf8_source),
        analysis_run_id=RUN_ID,
    )
    module = next(node for node in utf8_nodes if node.type == "module")
    assert module.start_byte is not None and module.end_byte is not None
    equal(
        utf8_source.encode("utf-8")[module.start_byte:module.end_byte].decode("utf-8"),
        'x = "é"  # café',
    )


def test_schema_golden() -> None:
    golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    adapter_under_test = adapter()
    con = adapter_under_test.open()

    cursor = con.execute(
        "SELECT * FROM parse_ast_list_table(?, 'python') LIMIT 0",
        [SAMPLE_SOURCE],
    )
    live_columns = [item[0] for item in cursor.description]
    expected_columns = golden["columns"]
    if live_columns != expected_columns:
        missing = [name for name in expected_columns if name not in live_columns]
        added = [name for name in live_columns if name not in expected_columns]
        raise CheckFailure(
            "parse_ast_list_table columns changed (missing="
            f"{missing}, added={added}, live={live_columns}). Review the diff "
            "and update tests/golden/sitting_duck_schema.json deliberately; "
            "do not auto-bless the new schema."
        )

    equal(golden["schema_version"], 1)
    equal(golden["function"], "parse_ast_list_table")
    equal(golden["language"], "python")
    equal(golden["duckdb_version"], duckdb.__version__)
    equal(golden["extension_version"], adapter_under_test.extension_version)

    for required in ("node_id", "type", "start_line", "end_line", "parent_id",
                     "depth", "sibling_index", "scope", "semantic_type"):
        check(required in live_columns, f"missing required column {required}")
    # P0-02 limitation: the table function has no byte/column position fields.
    for absent in ("start_byte", "end_byte", "start_column", "end_column"):
        check(absent not in live_columns,
              f"{absent} unexpectedly present; review the golden and adapter")

    nodes = adapter_under_test.parse_source(
        SAMPLE_SOURCE,
        path="pkg/mod.py",
        blob_sha256=SAMPLE_SHA,
        analysis_run_id=RUN_ID,
    )
    live_types = sorted({node.type for node in nodes})
    if live_types != golden["sample_node_types"]:
        raise CheckFailure(
            "sample node types changed (live="
            f"{live_types}, golden={golden['sample_node_types']}). Review the "
            "grammar/schema diff and update tests/golden/"
            "sitting_duck_schema.json deliberately; do not auto-bless."
        )

    print(f"[probe] columns={live_columns}")
    print(f"[probe] sample_node_types={live_types}")


def test_file_statuses() -> None:
    adapter_under_test = adapter()

    bad_source = "x = (1 + )\n"
    blank_source = "   \n\t\n"
    empty_source = ""
    comment_only = "# module docstring-less comment\n"

    run = adapter_under_test.parse_many(
        [
            ("pkg/bad.py", sha(bad_source), bad_source),
            ("pkg/blank.py", sha(blank_source), blank_source),
            ("pkg/empty.py", sha(empty_source), empty_source),
            ("pkg/comment.py", sha(comment_only), comment_only),
        ],
        RUN_ID,
    )
    files = {item.path: item for item in run.files}
    equal(len(run.files), 4)
    equal(run.raw_nodes, sum(item.raw_nodes for item in run.files))

    bad = files["pkg/bad.py"]
    equal(bad.status, FileStatus.SYNTAX_ERROR)
    check(bad.raw_nodes > 0, "syntax error should retain the partial tree")
    check(any(item.get("code") == "syntax_error" for item in bad.diagnostics))
    check(bad_source not in json.dumps(bad.diagnostics, ensure_ascii=False),
          "diagnostics must not contain source text")

    # Direct classification is tree-based too, including ERROR ancestors.
    bad_nodes = adapter_under_test.parse_source(
        bad_source,
        path="pkg/bad.py",
        blob_sha256=sha(bad_source),
        analysis_run_id=RUN_ID,
    )
    equal(adapter_under_test.classify(bad_source, bad_nodes),
          FileStatus.SYNTAX_ERROR)
    error_parent = RawNode(
        analysis_run_id=RUN_ID,
        path="pkg/synthetic.py",
        blob_sha256="a" * 64,
        node_id="1",
        parent_id=None,
        type="ERROR",
    )
    error_child = RawNode(
        analysis_run_id=RUN_ID,
        path="pkg/synthetic.py",
        blob_sha256="a" * 64,
        node_id="2",
        parent_id="1",
        type="identifier",
    )
    equal(
        adapter_under_test.classify("x = 1\n", (error_parent, error_child)),
        FileStatus.SYNTAX_ERROR,
    )

    for path in ("pkg/blank.py", "pkg/empty.py"):
        equal(files[path].status, FileStatus.EMPTY)
        equal(files[path].nodes, ())
        equal(files[path].diagnostics, ())

    # No definitions is not an error; a comment-only module is PARSED.
    equal(files["pkg/comment.py"].status, FileStatus.PARSED)
    equal(files["pkg/comment.py"].nodes[0].type, "module")


def test_max_source_bytes() -> None:
    adapter()  # install/load once in the shared extension directory
    limit = 16
    small = SittingDuckAdapter(
        extension_directory=EXTENSION_DIR,
        allow_install=False,
        max_source_bytes=limit,
    )
    try:
        source = "def f():\n    return 1\n"
        check(len(source.encode("utf-8")) > limit)

        run = small.parse_many(
            [("pkg/big.py", sha(source), source)], RUN_ID
        )
        file = run.files[0]
        equal(file.status, FileStatus.TOO_LARGE)
        equal(file.nodes, ())  # no raw nodes: the source was not parsed
        equal(len(file.diagnostics), 1)
        diagnostic = file.diagnostics[0]
        equal(diagnostic["reason"], "source_too_large")
        equal(diagnostic["max_source_bytes"], limit)
        equal(diagnostic["source_bytes"], len(source.encode("utf-8")))

        error = raises(
            CogcodeError,
            lambda: small.parse_source(
                source,
                path="pkg/big.py",
                blob_sha256=sha(source),
                analysis_run_id=RUN_ID,
            ),
        )
        equal(error.code, ErrorCode.INVALID_REQUEST)
        equal(error.details.get("reason"), "too_large")
    finally:
        small.close()


def test_raw_artifact() -> None:
    adapter_under_test = adapter()
    nodes = adapter_under_test.parse_source(
        SAMPLE_SOURCE,
        path="pkg/mod.py",
        blob_sha256=SAMPLE_SHA,
        analysis_run_id=RUN_ID,
    )

    first = adapter_under_test.write_raw_artifact(nodes)
    second = adapter_under_test.write_raw_artifact(nodes)
    equal(first, second)
    equal(first["workspace_path"], "raw_ast_nodes")
    equal(first["rows"], len(nodes))
    check(len(first["sha256"]) == 64, "table hash must be sha256 hex")

    # While the adapter is open, workspace_path is a live table on the
    # analysis connection with the blueprint columns and row identity.
    con = adapter_under_test.open()
    table_columns = [
        item[0] for item in
        con.execute("SELECT * FROM raw_ast_nodes LIMIT 0").description
    ]
    equal(table_columns, RAW_ARTIFACT_COLUMNS)
    equal(
        con.execute("SELECT count(*) FROM raw_ast_nodes").fetchone()[0],
        len(nodes),
    )
    equal(
        con.execute(
            "SELECT count(*) FROM raw_ast_nodes "
            "WHERE analysis_run_id = ? AND path = ? AND blob_sha256 = ?",
            [RUN_ID, "pkg/mod.py", SAMPLE_SHA],
        ).fetchone()[0],
        len(nodes),
    )

    # Canonical row order must not depend on the caller's iterable order.
    reversed_artifact = adapter_under_test.write_raw_artifact(
        tuple(reversed(nodes))
    )
    equal(reversed_artifact["sha256"], first["sha256"])
    equal(reversed_artifact["rows"], first["rows"])

    # A closed adapter can still hash the same rows on a fresh in-memory
    # connection; artifact construction never requires the grammar extension.
    closed_adapter = SittingDuckAdapter(
        extension_directory=EXTENSION_DIR,
        allow_install=False,
    )
    try:
        fresh = closed_adapter.write_raw_artifact(nodes)
        equal(fresh["sha256"], first["sha256"])
        equal(fresh["rows"], first["rows"])
        check(not closed_adapter.is_open)
    finally:
        closed_adapter.close()

    out_dir = Path(tempfile.mkdtemp(prefix="cogcode-sd-parquet-"))
    try:
        parquet_path = out_dir / "raw_ast_nodes.parquet"
        exported = adapter_under_test.copy_to_parquet(nodes, parquet_path)
        check(parquet_path.is_file(), "Parquet export did not create a file")
        equal(exported["workspace_path"], "raw_ast_nodes")
        equal(exported["rows"], len(nodes))
        equal(
            exported["sha256"],
            hashlib.sha256(parquet_path.read_bytes()).hexdigest(),
        )
        # Both hashes are exposed; the table hash is the bundle hash.
        equal(exported["table_sha256"], first["sha256"])
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def test_sandbox() -> None:
    adapter_under_test = adapter()
    con = adapter_under_test.open()
    external_access = con.execute(
        "SELECT current_setting('enable_external_access')"
    ).fetchone()[0]
    equal(external_access, False)

    # Literal-source parsing still works after lockdown.
    parsed = con.execute(
        "SELECT count(*) FROM parse_ast_list_table(?, 'python')", ["x = 1\n"]
    ).fetchone()[0]
    check(parsed > 0, "sandboxed literal-source parse returned no rows")

    secret_dir = Path(tempfile.mkdtemp(prefix="cogcode-sd-secret-"))
    secret = secret_dir / "secret.txt"
    secret.write_text("must not be readable by the parser\n", encoding="utf-8")
    try:
        refused = raises(
            Exception,
            lambda: con.execute(
                f"SELECT * FROM read_text('{quote_sql(str(secret))}')"
            ).fetchall(),
        )
        message = str(refused).lower()
        check("disabled" in message or "permission" in message,
              "external file read was not refused by the sandbox")
    finally:
        shutil.rmtree(secret_dir, ignore_errors=True)

    install_path = adapter_under_test.extension_install_path
    check(install_path is not None)
    assert install_path is not None
    load_sql = f"LOAD '{quote_sql(install_path)}'"

    # Recorded DuckDB 2.0.1 probes.  A cold LOAD of the *absolute extension
    # path* is refused while allow_unsigned_extensions=false (a direct path
    # load bypasses the repository signature metadata), and any LOAD is
    # refused once enable_external_access=false.  This is why the adapter
    # installs/loads by name first and then locks down.
    cold = duckdb.connect(
        ":memory:",
        config={
            "extension_directory": str(EXTENSION_DIR),
            "allow_unsigned_extensions": False,
        },
    )
    try:
        cold_error = raises(duckdb.Error, lambda: cold.execute(load_sql))
        cold_message = str(cold_error).lower()
        check("signature" in cold_message or "unsigned" in cold_message,
              "absolute-path LOAD was not refused by the signature check")
    finally:
        cold.close()

    locked = duckdb.connect(
        ":memory:",
        config={
            "extension_directory": str(EXTENSION_DIR),
            "allow_unsigned_extensions": False,
        },
    )
    try:
        locked.execute("SET enable_external_access=false")
        locked_error = raises(duckdb.Error, lambda: locked.execute("LOAD sitting_duck"))
        check("disabled" in str(locked_error).lower(),
              "DuckDB did not refuse a LOAD under external-access lockdown")
    finally:
        locked.close()

    # Supported new-connection sandbox: signed LOAD by name from the dedicated
    # extension directory, then disable external access.  The absolute path
    # LOAD is accepted only because the extension is already loaded; parsing
    # works afterwards and external IO stays refused.
    sandbox = duckdb.connect(
        ":memory:",
        config={
            "extension_directory": str(EXTENSION_DIR),
            "allow_unsigned_extensions": False,
        },
    )
    secret_dir = Path(tempfile.mkdtemp(prefix="cogcode-sd-secret-"))
    secret = secret_dir / "secret.txt"
    secret.write_text("must not be readable by the parser\n", encoding="utf-8")
    try:
        sandbox.execute("LOAD sitting_duck")
        sandbox.execute("SET enable_external_access=false")
        sandbox.execute(load_sql)
        before = sandbox.execute(
            "SELECT count(*) FROM parse_ast_list_table(?, 'python')", ["x = 1\n"]
        ).fetchone()[0]
        check(before > 0, "sandboxed parse failed after signed LOAD")
        after = sandbox.execute(
            "SELECT count(*) FROM parse_ast_list_table(?, 'python')", ["x = 2\n"]
        ).fetchone()[0]
        check(after > 0, "sandboxed parse failed after absolute-path LOAD")
        refused = raises(
            Exception,
            lambda: sandbox.execute(
                f"SELECT * FROM read_text('{quote_sql(str(secret))}')"
            ).fetchall(),
        )
        check("disabled" in str(refused).lower() or "permission" in str(refused).lower(),
              "external file read was not refused by the new sandbox")
    finally:
        sandbox.close()
        shutil.rmtree(secret_dir, ignore_errors=True)


def test_parse_many_isolates_file_errors() -> None:
    adapter()  # ensure the shared extension directory is installed

    class FlakyAdapter(SittingDuckAdapter):
        def _fetch(self, sql, params):  # type: ignore[override]
            if "BOOM" in params[0]:
                raise RuntimeError("simulated analyzer failure: " + params[0])
            return super()._fetch(sql, params)

    flaky = FlakyAdapter(
        extension_directory=EXTENSION_DIR,
        allow_install=False,
    )
    boom_source = "BOOM = 1\n"
    ok_source = "value = 2\n"
    try:
        run = flaky.parse_many(
            [
                ("pkg/boom.py", sha(boom_source), boom_source),
                ("pkg/ok.py", sha(ok_source), ok_source),
            ],
            RUN_ID,
        )
    finally:
        flaky.close()

    files = {item.path: item for item in run.files}
    boom = files["pkg/boom.py"]
    equal(boom.status, FileStatus.ANALYZER_ERROR)
    equal(boom.nodes, ())
    equal(len(boom.diagnostics), 1)
    diagnostic = boom.diagnostics[0]
    equal(diagnostic["code"], "analyzer_error")
    check(diagnostic["reason"] in {"parse_failed", "sitting_duck_error"})
    check("BOOM" not in json.dumps(diagnostic, ensure_ascii=False),
          "analyzer diagnostic leaked the source")
    check(len(diagnostic.get("message", "")) <= 240,
          "analyzer diagnostic is not bounded")

    # The next file is still parsed on the same connection.
    equal(files["pkg/ok.py"].status, FileStatus.PARSED)
    check(files["pkg/ok.py"].raw_nodes > 0)


def test_context_manager() -> None:
    adapter()  # ensure the shared extension directory is installed
    with SittingDuckAdapter(
        extension_directory=EXTENSION_DIR,
        allow_install=False,
    ) as scoped:
        check(scoped.is_open)
        equal(scoped.extension_version, SITTING_DUCK_VERSION)
        check(len(scoped.parse_source(
            SAMPLE_SOURCE,
            path="pkg/mod.py",
            blob_sha256=SAMPLE_SHA,
            analysis_run_id=RUN_ID,
        )) > 0)
    check(not scoped.is_open)


def test_version_mismatch_simulation() -> None:
    adapter_under_test = adapter()

    # extension_path is accepted only for the installed, signed extension:
    # DuckDB's named LOAD is used after verifying the recorded path.
    install_path = adapter_under_test.extension_install_path
    check(install_path is not None)
    assert install_path is not None
    reopened = SittingDuckAdapter(
        extension_directory=EXTENSION_DIR,
        extension_path=install_path,
    )
    try:
        reopened.open()
        equal(reopened.extension_version, SITTING_DUCK_VERSION)
        assert reopened.extension_install_path is not None
        check(
            Path(reopened.extension_install_path).resolve()
            == Path(install_path).resolve(),
            "extension_path did not resolve to the loaded extension",
        )
        check(len(reopened.parse_source(
            SAMPLE_SOURCE,
            path="pkg/mod.py",
            blob_sha256=SAMPLE_SHA,
            analysis_run_id=RUN_ID,
        )) > 0)
    finally:
        reopened.close()

    # A different, arbitrary path is not silently loaded: DuckDB would need
    # allow_unsigned_extensions for a direct path load, so the adapter refuses
    # it instead of weakening the signature policy.
    fake_dir = Path(tempfile.mkdtemp(prefix="cogcode-sd-fake-"))
    fake_extension = fake_dir / "sitting_duck.duckdb_extension"
    fake_extension.write_bytes(b"not a real duckdb extension\n")
    try:
        rejected = raises(
            CogcodeError,
            lambda: SittingDuckAdapter(
                extension_directory=EXTENSION_DIR,
                extension_path=str(fake_extension),
            ).open(),
        )
        equal(rejected.code, ErrorCode.SANDBOX_FAILURE)
        equal(rejected.details.get("reason"), "extension_path_not_signed")
        check(str(fake_extension) not in str(rejected))
    finally:
        shutil.rmtree(fake_dir, ignore_errors=True)

    bogus = str(
        Path(tempfile.gettempdir())
        / "cogcode-definitely-missing-sitting_duck.duckdb_extension"
    )
    check(not Path(bogus).exists(), "bogus extension path unexpectedly exists")

    error = raises(
        CogcodeError,
        lambda: SittingDuckAdapter(
            extension_directory=EXTENSION_DIR,
            extension_path=bogus,
        ).open(),
    )
    equal(error.code, ErrorCode.SANDBOX_FAILURE)
    equal(error.disposition, "environment")
    check(bogus not in str(error),
          "SANDBOX_FAILURE must not print the extension path")
    check(
        error.details.get("reason") in {"extension_not_found",
                                        "extension_load_failed"},
        f"unexpected SANDBOX_FAILURE reason: {error.details!r}",
    )

    # Simulate a live extension whose version is not the pinned one: the
    # version gate must also produce SANDBOX_FAILURE, not a crash.
    from unittest.mock import patch

    with patch("cogcode.analysis.sitting_duck.SITTING_DUCK_VERSION",
               "v0.0.0-probe"):
        mismatch = raises(
            CogcodeError,
            lambda: SittingDuckAdapter(
                extension_directory=EXTENSION_DIR,
                allow_install=False,
            ).open(),
        )
    equal(mismatch.code, ErrorCode.SANDBOX_FAILURE)
    equal(mismatch.details.get("reason"), "extension_version_mismatch")
    equal(mismatch.details.get("expected"), "v0.0.0-probe")
    equal(mismatch.details.get("actual"), SITTING_DUCK_VERSION)
    check(install_path not in str(mismatch))

    # The failed open must not crash/poison the working adapter.
    nodes = adapter_under_test.parse_source(
        SAMPLE_SOURCE,
        path="pkg/mod.py",
        blob_sha256=SAMPLE_SHA,
        analysis_run_id=RUN_ID,
    )
    check(len(nodes) > 0)


def main_entry() -> None:
    try:
        case("extension_versions", test_extension_versions)
        case("parse_sample", test_parse_sample)
        case("schema_golden", test_schema_golden)
        case("file_statuses", test_file_statuses)
        case("max_source_bytes", test_max_source_bytes)
        case("raw_artifact", test_raw_artifact)
        case("sandbox", test_sandbox)
        case("parse_many_isolates_file_errors",
             test_parse_many_isolates_file_errors)
        case("context_manager", test_context_manager)
        case("version_mismatch_simulation", test_version_mismatch_simulation)
    finally:
        if _ADAPTER is not None:
            _ADAPTER.close()
        if _OWNS_EXTENSION_DIR:
            shutil.rmtree(EXTENSION_DIR, ignore_errors=True)
    main("P0-02 sitting_duck")


if __name__ == "__main__":
    main_entry()
