"""Sole V29 G1 migration orchestrator and no-connect static preflight.

`python -m v29.migrations accept` is the only public apply entry.  Importing this
module performs no database, subprocess, or scratch-cluster work.
"""
from __future__ import annotations

import hashlib
import importlib
import os
import re
import shutil
import socket
import json
import stat
import subprocess
import sys
import uuid
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, NamedTuple

import psycopg2

from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json
from v29.environment_policy import child_environment


class DefaultAclRevoke(NamedTuple):
    role: str
    schema: str | None
    object_type: str

    @property
    def scope(self) -> str:
        return "global" if self.schema is None else "schema"


class DefaultAclProbeBinding(NamedTuple):
    role: str
    schema: str
    provenance: str


class DefaultAclGlobalConfigurationCheck(NamedTuple):
    role: str
    object_type: str
    expected_defaclnamespace: int
    expected_defaclobjtype: str


class DefaultAclCreationProbe(NamedTuple):
    role: str
    object_type: str
    declaration_schema: str | None
    probe_schema: str
    probe_schema_source: str
    probe_schema_provenance: str | None


class DefaultAclValidationPlan(NamedTuple):
    global_configuration_checks: tuple[DefaultAclGlobalConfigurationCheck, ...]
    creation_probes: tuple[DefaultAclCreationProbe, ...]


class G1AclLineageRow(NamedTuple):
    version: int
    name: str
    digest: str


class GuardedFunctionDDLResult(NamedTuple):
    admitted: bool
    executed: bool
    owner_role: str
    schema: str
    function_name: str
    evidence_correlation_id: str | None


class MigrationCatalogEntry(NamedTuple):
    version: int
    step_name: str
    domain: str
    artifact_kind: str
    schema_filenames: tuple[str, ...]
    depends_on: tuple[int, ...]
    sparse: bool
    deferred: bool
    g1_required: bool


class RegistrarBinding(NamedTuple):
    module_name: str
    domain: str
    required: bool
    mode: str


class RegisteredMigration(NamedTuple):
    version: int
    step_name: str
    schema_filename: str | None
    domain: str
    depends_on: tuple[int, ...]
    registrar: str


class VersionedStubPolicy(NamedTuple):
    policy_id: str
    versions: tuple[int, ...]
    function_bindings: tuple[tuple[int, tuple[str, ...]], ...]
    dollar_quote_tag: str
    exception_prefix: str
    error_code: str
    internal_helpers: frozenset[str]


PACKAGE_ROOT = Path(__file__).resolve().parent
ROOT = PACKAGE_ROOT.parent
REFERENCE_SQL_DIR = Path("docs/designs/v29-g0/sql")
FREEZE_INDEX_PATH = Path("docs/reviews/v29-g0-reference-freeze.md")
VALIDATOR_PATH = Path("docs/designs/v29-g0/validate_g0_artifacts.py")
VALIDATION_SUMMARY_PATH = Path("docs/designs/v29-g0/validation-summary.json")
G1_CONFORMANCE_PATH = Path("docs/reviews/v29-g1-conformance.md")
SECTION10_SCHEMA_ARTIFACT_KEY = "docs/reviews/v29-g1-conformance.md#section10-schema-text"
SECTION10_BEGIN_LINE_RE = re.compile(
    rb"<!-- BEGIN AUTHORITATIVE SECTION 10 SCHEMA TEXT exact-bytes sha256=([0-9a-f]{64}) -->"
)
SECTION10_END_LINE = b"<!-- END AUTHORITATIVE SECTION 10 SCHEMA TEXT -->"

FREEZE_INDEX_SHA256 = "94711e900dd40f1854ccff42a5fad1fba5930140b22c6a7075cb4baf8b07fc07"
VALIDATOR_SHA256 = "6d86548f73543c3d60c6c7eb4f1b425a6d0d18bb370ba462401366aa3eeb952e"
VALIDATION_SUMMARY_SHA256 = "72f2dad39857f33655b3fbd3bb3d23a274caead4fef989cff469ae07d2856e93"

ADVISORY_LOCK_KEY = 829051001
PGINSTALL_SOURCE = Path("/Users/wxl/Projects/pgembed/src/pgembed/pginstall")
G2_GUARDED_DDL_MANIFEST_PATH = PACKAGE_ROOT / "cordis" / "guarded_ddl_manifest.json"
G4_GUARDED_DDL_MANIFEST_PATH = PACKAGE_ROOT / "runtime" / "guarded_ddl_manifest.json"
G4V2_GUARDED_PROJECTION_MANIFEST_PATH = PACKAGE_ROOT / "cordis" / "guarded_projection_manifest.json"
G4R_GUARDED_READY_MANIFEST_PATH = PACKAGE_ROOT / "runtime" / "guarded_ready_manifest.json"
G4R_GUARDED_STEP_SHA256 = "0e967bf28170900d699f3af3c6c08a452964fd54ad60ae906f3f9e720812e3e7"
G5_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "ddl_manifest.json"
G8S_STREAM_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "cordis" / "stream_ddl_manifest.json"
G5H_HARNESS_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "cordis" / "harness_ddl_manifest.json"
G5H_EPISODE_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "cordis" / "episode_ddl_manifest.json"
G5H_CLEANUP_DEBT_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "cordis" / "debt_ddl_manifest.json"
SCRATCH_ROOT = PACKAGE_ROOT / ".scratch"
# PostgreSQL refuses a Unix socket path longer than 103 bytes.  A checkout under a
# RepoPrompt worktree easily exceeds that, so sockets live in a short, per-run
# directory outside the checkout while the data directory and the relocatable
# install stay under SCRATCH_ROOT.
SCRATCH_SOCKET_CANDIDATES = (Path("/tmp"), Path("/var/tmp"))
SCRATCH_SOCKET_PREFIX = "v29s-"
SCRATCH_NAME_HEX_LENGTH = 16
BOOTSTRAP_USER = "v29_bootstrap"
DATABASE_NAME_PREFIX = "v29_g1_"

REFERENCE_STEP_FILES = {
    1: "0001_cordis_base.sql",
    2: "0002_cordis_lifecycle.sql",
    3: "0003_exec_base.sql",
    4: "0004_exec_runtime.sql",
    5: "0005_runtime_projection.sql",
    6: "0006_wasm.sql",
}
SECURITY_DEFINER_FILE = "security_definer_api.sql"

MIGRATION_CATALOG_ENTRIES = (
    MigrationCatalogEntry(1, "0001_cordis_base", "cordis", "registrar_file", ("schema_v1.sql",), (), False, False, True),
    MigrationCatalogEntry(2, "0002_cordis_lifecycle", "cordis", "registrar_file", ("schema_v1.sql",), (1,), False, False, True),
    MigrationCatalogEntry(3, "0003_exec_base", "exec", "registrar_file", ("schema_v1.sql",), (2,), False, False, True),
    MigrationCatalogEntry(4, "0004_exec_runtime", "exec", "registrar_file", ("schema_v1.sql",), (3,), False, False, True),
    MigrationCatalogEntry(5, "0005_runtime_projection", "runtime", "embedded", ("schema_v1.sql",), (4,), False, False, True),
    MigrationCatalogEntry(6, "0006_wasm", "wasm", "registrar_file", ("sql/schema.sql",), (5,), True, True, False),
    MigrationCatalogEntry(7, "0007_cordis_kernel", "cordis", "registrar_file", ("schema_v2.sql",), (1, 2, 3, 4, 5), True, False, False),
    MigrationCatalogEntry(8, "0008_exec_obligations", "exec", "registrar_file", ("schema_v2.sql",), (7,), True, False, False),
    MigrationCatalogEntry(9, "0009_runtime_agent_run", "runtime", "registrar_file", ("schema_v1.sql",), (5, 7, 8), True, False, False),
    MigrationCatalogEntry(10, "0010_exec_obligation_contract_v2", "exec", "registrar_file", ("schema_v3.sql",), (8,), True, False, False),
    MigrationCatalogEntry(11, "0011_exec_new_attempt_policy", "exec", "registrar_file", ("schema_v3_retry.sql",), (10,), True, False, False),
    MigrationCatalogEntry(12, "0012_cordis_settlement_projection_v2", "cordis", "registrar_file", ("schema_v3_projection.sql",), (7, 8), True, False, False),
    MigrationCatalogEntry(13, "0013_runtime_successor_ready", "runtime", "registrar_file", ("schema_v2_ready.sql",), (9, 11, 12), True, False, False),
    # Version 14 is wasm admission. 13 was already taken by the G4R runtime successor.
    MigrationCatalogEntry(14, "0014_wasm_admission", "wasm", "registrar_file", ("sql/schema.sql",), (1, 7), True, False, False),
    MigrationCatalogEntry(15, "0015_wasm_executor", "wasm", "registrar_file", ("sql/schema_v2_executor.sql",), (14,), True, False, False),
    MigrationCatalogEntry(16, "0016_g5_g3_g4_association_reads", "wasm", "registrar_file", ("sql/schema_v3_association_reads.sql",), (15,), True, False, False),
    # G8-S WP1 durable run streams.  Version 17 depends on the Cordis kernel (7),
    # the G4 runtime authority (9), and the G4R readiness/debt step (13); it is
    # independent of the future migration 18.
    MigrationCatalogEntry(17, "0017_cordis_durable_run_streams", "cordis", "registrar_file", ("schema_v3_streams.sql",), (7, 9, 13), True, False, False),
    # G5H H1-01 Harness event business schema.  Version 18 depends on the frozen
    # Cordis kernel (7), the V25 settlement projection (12), the G4R readiness/debt
    # step (13), the G5 association reads (16), and the G8-S stream contract (17).
    MigrationCatalogEntry(18, "0018_cordis_harness_attempts", "cordis", "registrar_file", ("schema_v4_harness.sql",), (7, 12, 13, 16, 17), True, False, False),
    # G5H H3-01 episode snapshot storage + revision CAS + read path.  Version 19
    # depends on the Cordis kernel (7), G4R readiness/debt (13), and the Harness
    # event business schema (18); it edits no earlier step, including 17 and 18.
    MigrationCatalogEntry(19, "0019_cordis_episode_snapshots", "cordis", "registrar_file", ("schema_v5_episode.sql",), (7, 13, 18), True, False, False),
    # G5H H4-00 narrow cleanup debt writer.  Version 20 depends on the Cordis
    # kernel (7), G4R readiness/debt serialization (13), and episode snapshots
    # (19).  It adds no table, trigger, index or schema change.
    MigrationCatalogEntry(20, "0020_cordis_cleanup_debt", "cordis", "registrar_file", ("schema_v6_debt.sql",), (7, 13, 19), True, False, False),
    # G5H WP2a durable Harness event bindings.  Version 21 depends on the Cordis
    # kernel (7), G4R readiness/debt (13), Harness events (18) and cleanup debt
    # (20).  It adds one table and two narrow functions.
    MigrationCatalogEntry(21, "0021_cordis_harness_event_bindings", "cordis", "registrar_file", ("schema_v7_binding.sql",), (7, 13, 18), True, False, False),
    # G5H R2 runtime prerequisites: stream initialization and trusted S1
    # artifact identity reader.  Version 22 depends on kernel (7), readiness
    # (13), association reads (16), episode snapshots (19) and bindings (21).
    MigrationCatalogEntry(22, "0022_cordis_runtime_prerequisites", "cordis", "registrar_file", ("schema_v8_r2.sql",), (7, 13, 16, 19, 21), True, False, False),
    # G5H R2 install artifact binding (owner choice A).
    MigrationCatalogEntry(23, "0023_cordis_install_artifact_binding", "cordis", "registrar_file", ("schema_v9_install_artifact.sql",), (7, 13, 19, 22), True, False, False),
    # G5H R2 full PASS: additive durable last claim owner for exact replay.
    MigrationCatalogEntry(24, "0024_cordis_effect_last_claim_owner", "cordis", "registrar_file", ("schema_v10_claim_owner.sql",), (7,), True, False, False),
    # parser-v2: additive successor of the G5 wasm admission chain. It replaces
    # the four admission functions that hardcode the 0.263 parser coordinate and
    # widens the table CHECK constraints so legacy rows stay valid. It edits no
    # step 14/15/16 byte and owns no table.
    MigrationCatalogEntry(25, "0025_wasm_parser_v2", "wasm", "registrar_file", ("sql/schema_v4_parser.sql",), (14,), True, False, False),
    # G7-1 synchronous host import: additive, default-closed host admission
    # catalog.  Version 26 depends on the complete G5 executor chain (15), the
    # R2 prerequisites (22, 23), the claim-owner successor (24) and parser-v2
    # (25).  It edits no earlier step byte, installs no native symbol, inserts
    # no enable policy row, and changes no core `execute_step` path.
    MigrationCatalogEntry(26, "0026_wasm_host_import", "wasm", "registrar_file", ("sql/schema_v5_host_import.sql",), (15, 22, 23, 24, 25), True, False, False),
    # G7-2 host admission/approval successor. It adds only the exact host
    # profile/contract pair and leaves the accepted step 14/25/26 bytes unchanged.
    MigrationCatalogEntry(27, "0027_wasm_host_admission", "wasm", "registrar_file", ("sql/schema_v6_host_admission.sql",), (26,), True, False, False),
    # G7-3 additive execution identity successor. Step 27 stays immutable;
    # existing databases receive the controlled reader only through step 28.
    MigrationCatalogEntry(28, "0028_wasm_host_identity", "wasm", "registrar_file", ("sql/schema_v7_host_identity.sql",), (27,), True, False, False),
    # G8-S S1/S2 additive model-text append entrypoint.  Version 29 depends on
    # the frozen Cordis kernel (7), the G4 run authority (9), the G8-S stream
    # contract (17) and the G5H stream initialization/identity prerequisites
    # (22).  It edits no earlier step byte, adds no second event authority, adds
    # no second global allocator and grants no direct table DML.
    MigrationCatalogEntry(29, "0029_cordis_model_text", "cordis", "registrar_file", ("schema_v11_model_text.sql",), (7, 9, 17, 22), True, False, False),
    # G8-S S5 additive terminal seal wiring.  Version 30 depends on the frozen
    # Cordis kernel (7), the G4 run authority (9), the G8-S stream contract (17)
    # and the G5H stream initialization prerequisite (22).  It adds one trigger
    # plus one SECURITY DEFINER trigger function, edits no earlier step byte,
    # creates no table and adds no grant.
    MigrationCatalogEntry(30, "0030_cordis_terminal_seal", "cordis", "registrar_file", ("schema_v12_terminal_seal.sql",), (7, 9, 17, 22), True, False, False),
    # G10 N1 additive native_service install/pin/RuntimeBinding surface.  Version
    # 31 depends on the frozen Cordis kernel (7) and the GC-08 settlement
    # projection (12).  It adds six tables, one settlement guard trigger, a
    # strict-superset artifact-kind CHECK and narrow SECURITY DEFINER entries; it
    # edits no frozen step and grants no direct table DML.
    MigrationCatalogEntry(31, "0031_cordis_native_service_v1", "cordis", "registrar_file", ("schema_native_service_v1.sql",), (7, 12), True, False, False),
    # G8-S S4-full additive lossy wake hint.  Version 32 attaches one AFTER
    # INSERT trigger on run_stream_entries; it adds no table, no business grant,
    # no advisory lock and no second authority.
    MigrationCatalogEntry(32, "0032_cordis_stream_wake", "cordis", "registrar_file", ("schema_v13_stream_wake.sql",), (7, 9, 13, 17), True, False, False),
    # G8-S S6 final-only additive R1 replacement descriptor.  Version 33 adds
    # one SELECT-only table, one trigger function and one trigger; it stores no
    # second text, entry, producer seq or global seq.
    MigrationCatalogEntry(33, "0033_cordis_model_text_final", "cordis", "registrar_file", ("schema_v14_model_text_final.sql",), (7, 9, 13, 17, 29, 30), True, False, False),
    # G9-1 async admission-only successor.  Version 34 depends explicitly on the
    # G7 host identity step (28) and adds one default-closed admission surface:
    # the exact async profile/contract pair, independent policy/approval/
    # attestation bindings and closed admission guards.  It installs no executor,
    # no native symbol and no extension member, inserts no policy or approval
    # row, and leaves steps 14/25/26/27/28 and the old core/host entries intact.
    MigrationCatalogEntry(34, "0034_wasm_async_admission", "wasm", "registrar_file", ("sql/schema_v8_async.sql",), (28,), True, False, False),
    # G9-2 async execution gate. Depends on the admission successor (34) and
    # installs one SQL gate; the separate async library member arrives through
    # the explicit 1.2.0 extension upgrade, never through this SQL file.
    MigrationCatalogEntry(35, "0035_wasm_async_executor", "wasm", "registrar_file", ("sql/schema_v9_async_executor.sql",), (34,), True, False, False),
    # G9-2 additive profile-v2 child successor. Step 35 stays byte-identical;
    # step 36 depends on it and adds only child pin/edge catalog and entry.
    MigrationCatalogEntry(36, "0036_wasm_async_child", "wasm", "registrar_file", ("sql/schema_v10_async_child.sql",), (35,), True, False, False),
)
MIGRATION_CATALOG = {entry.version: entry for entry in MIGRATION_CATALOG_ENTRIES}
G1_REQUIRED_VERSIONS = tuple(entry.version for entry in MIGRATION_CATALOG_ENTRIES if entry.g1_required)
# Sparse reserved-hole policy: version 6 stays reserved for wasm and is never a
# prerequisite of a later gate.  G2 registers version 7 on top of the 1..5 prefix
# with an explicit dependency edge, so the registry is a set plus explicit
# dependencies rather than a contiguous sequence.
G2_REQUIRED_VERSIONS = tuple(sorted(set(G1_REQUIRED_VERSIONS) | {7}))
# G3 layers the real obligation service on top of the G2 kernel.  It is a separate
# profile so the frozen G2 acceptance keeps its exact version set.
G3_REQUIRED_VERSIONS = tuple(sorted(set(G2_REQUIRED_VERSIONS) | {8}))
# G4 layers the Agent Run runtime on the G3 chain.  Version 9 depends explicitly
# on the runtime projection (5), the Cordis kernel (7), and the V25 backend (8).
G4_REQUIRED_VERSIONS = tuple(sorted(set(G3_REQUIRED_VERSIONS) | {9}))
# G3V2 layers the additive contract-v2 obligation successor on the legacy G3
# chain.  The legacy g3 and g4 profiles keep their exact frozen version sets.
G3V2_REQUIRED_VERSIONS = tuple(sorted(set(G3_REQUIRED_VERSIONS) | {10, 11}))
# G4V2 is the GC-08 production chain: the complete legacy G4 chain plus the
# additive V25 contract successors and the Cordis settlement projection.  It is
# a distinct profile so G2/G3/G4 legacy acceptance keeps its exact frozen sets.
G4V2_REQUIRED_VERSIONS = tuple(sorted(set(G4_REQUIRED_VERSIONS) | {10, 11, 12}))
# G4R adds successor-readiness/debt serialization to the complete G4V2 product
# chain.  It is a registry profile only, not an accept profile or base gate.
G4R_REQUIRED_VERSIONS = tuple(sorted(set(G4V2_REQUIRED_VERSIONS) | {13}))
# Admission stays the G4R chain plus wasm admission version 14. The executor
# profile adds version 15 on top of that baseline. g1..g4r keep their sets.
G5_ADMISSION_REQUIRED_VERSIONS = tuple(sorted(set(G4R_REQUIRED_VERSIONS) | {14}))
G5_EXECUTOR_REQUIRED_VERSIONS = tuple(sorted(set(G5_ADMISSION_REQUIRED_VERSIONS) | {15}))
# parser-v2 (25) is the additive successor of the G5 admission surface: it moves
# the resolver/admission generation from 0.263 to 0.264 and must be part of every
# G5-derived profile so no gate keeps running the old parser generation.
G5_REQUIRED_VERSIONS = tuple(sorted(set(G5_EXECUTOR_REQUIRED_VERSIONS) | {16, 25}))
# G8-S adds the additive durable run stream contract on top of the complete G5
# chain.  Legacy profiles (g1..g5) keep their exact version sets.
G8S_REQUIRED_VERSIONS = tuple(sorted(set(G5_REQUIRED_VERSIONS) | {17}))
# G5H adds the Harness event business schema (18), the episode snapshot
# storage/CAS step (19), and the narrow cleanup debt writer (20) on top of the
# complete G8-S chain.  Legacy profiles (g1..g5) and g8s keep their exact sets.
G5H_REQUIRED_VERSIONS = tuple(sorted(set(G8S_REQUIRED_VERSIONS) | {18, 19, 20, 21, 22, 23, 24}))
# G7 adds the additive synchronous host import catalog (26) on top of the
# complete G5H chain.  Versions 1..25 and the permanent version-6 hole are
# unchanged; g1..g5h keep their exact historical sets.
G7_REQUIRED_VERSIONS = tuple(sorted(set(G5H_REQUIRED_VERSIONS) | {26, 27, 28}))
# G8-S S1/S2 (next) adds the additive model-text append entrypoint (29), the
# S5 terminal seal wiring (30), the S4-full wake hint (32) and the S6 final-only
# replacement fact (33) on top of the complete G5H chain, which already owns 17
# and 22.  It is a distinct registry/accept profile: g8s, g5h, g7 and every
# legacy profile keep their exact version sets and never gain 29, 30, 32 or 33.
G8S_NEXT_REQUIRED_VERSIONS = tuple(sorted(set(G5H_REQUIRED_VERSIONS) | {29, 30, 32, 33}))
# G8-LOCAL-AGENT is the A3 joint profile: the complete g8s-next chain plus the
# G10 N1 native_service step (31).  It deliberately excludes the G7 host-import
# successors 26/27/28: the native lane is not the wasm host-import lane.
G8_LOCAL_AGENT_REQUIRED_VERSIONS = tuple(sorted(set(G8S_NEXT_REQUIRED_VERSIONS) | {31}))
# G9-1 admission-only chain: the complete G7 host-import/identity chain plus the
# additive async admission step 34.  It deliberately excludes the later G8-S
# steps 29/30/31/32/33: the async admission wave installs no executor and shares
# no later successor.  required == allowed so a g9 registry can never pick up an
# unplanned step.
G9_REQUIRED_VERSIONS = tuple(sorted(set(G7_REQUIRED_VERSIONS) | {34, 35, 36}))
G2_RESERVED_HOLE_VERSIONS = frozenset({6})
REGISTRY_PROFILE_REQUIRED_VERSIONS = {
    "g1": G1_REQUIRED_VERSIONS,
    "g2": G2_REQUIRED_VERSIONS,
    "g3": G3_REQUIRED_VERSIONS,
    "g4": G4_REQUIRED_VERSIONS,
    "g3v2": G3V2_REQUIRED_VERSIONS,
    "g4v2": G4V2_REQUIRED_VERSIONS,
    "g4r": G4R_REQUIRED_VERSIONS,
    "g5": G5_REQUIRED_VERSIONS,
    "g8s": G8S_REQUIRED_VERSIONS,
    "g5h": G5H_REQUIRED_VERSIONS,
    "g7": G7_REQUIRED_VERSIONS,
    "g8s-next": G8S_NEXT_REQUIRED_VERSIONS,
    "g8-local-agent": G8_LOCAL_AGENT_REQUIRED_VERSIONS,
    "g9": G9_REQUIRED_VERSIONS,
}
REGISTRY_PROFILE_ALLOWED_VERSIONS = {
    "g1": frozenset(G1_REQUIRED_VERSIONS),
    "g2": frozenset(G2_REQUIRED_VERSIONS),
    "g3": frozenset(G3_REQUIRED_VERSIONS),
    "g4": frozenset(G4_REQUIRED_VERSIONS),
    "g3v2": frozenset(G3V2_REQUIRED_VERSIONS),
    "g4v2": frozenset(G4V2_REQUIRED_VERSIONS),
    "g4r": frozenset(G4R_REQUIRED_VERSIONS),
    "g5": frozenset(G5_REQUIRED_VERSIONS),
    "g8s": frozenset(G8S_REQUIRED_VERSIONS),
    "g5h": frozenset(G5H_REQUIRED_VERSIONS),
    "g7": frozenset(G7_REQUIRED_VERSIONS),
    "g8s-next": frozenset(G8S_NEXT_REQUIRED_VERSIONS),
    "g8-local-agent": frozenset(G8_LOCAL_AGENT_REQUIRED_VERSIONS),
    "g9": frozenset(G9_REQUIRED_VERSIONS),
}
STEP_NAMES = {entry.version: entry.step_name for entry in MIGRATION_CATALOG_ENTRIES}
REGISTRAR_BINDINGS = (
    RegistrarBinding("v29.cordis.migrations", "cordis", True, "merge"),
    RegistrarBinding("v29.exec.migrations", "exec", True, "merge"),
    RegistrarBinding("v29.runtime.migrations", "runtime", False, "merge"),
    RegistrarBinding("v29.wasm.pgagent_wasm.migrations", "wasm", False, "merge"),
)

G1_ACL_LEGACY_TUPLE = (
    G1AclLineageRow(1, "0001_cordis_base", "84d601035d6e233b166f1d93ad7d63761c7c8f6216c6783566c7a5c524f915eb"),
    G1AclLineageRow(2, "0002_cordis_lifecycle", "5f1e76d709e7339b9c932233a97844e817b296e727667b4609c7a132f3a34d6c"),
    G1AclLineageRow(3, "0003_exec_base", "c90bf1eae7c3a0d7f4e791308092074e8fc9408d79c620c244b10de19084b192"),
    G1AclLineageRow(4, "0004_exec_runtime", "05af5806334857197225d25da41abf75dbff3828c07fb66805bb9255f1f517e6"),
    G1AclLineageRow(5, "0005_runtime_projection", "ba80604cb2e230384b97c2ca999b925b0e3b005595ad3da7cb93068ea1c244e9"),
)
G1_EXECUTABLE_SHA256_BY_VERSION = {
    1: "a4e89db0f7cc682a72753dae29c0b8755fe1346725aa744be00dba59d156d42f",
    2: "5f1e76d709e7339b9c932233a97844e817b296e727667b4609c7a132f3a34d6c",
    3: "044f9a6b5f363c6db978a7e3e095339f75ddbb6fed46380a1a4fea8bc6dbe550",
    4: "05af5806334857197225d25da41abf75dbff3828c07fb66805bb9255f1f517e6",
    5: "b66f29b80fe7c7615abcc518c9efc1dedcc5e324a135322fd5430cd9711e1440",
}
G1_ACL_CURRENT_TUPLE = tuple(
    G1AclLineageRow(version, STEP_NAMES[version], G1_EXECUTABLE_SHA256_BY_VERSION[version])
    for version in G1_REQUIRED_VERSIONS
)
G1_ACL_LINEAGE_V1 = {
    "legacy": G1_ACL_LEGACY_TUPLE,
    "current": G1_ACL_CURRENT_TUPLE,
}

CORRECTION_ID_G1_DEFAULT_ACL = "G1-DEFAULT-ACL-001-FORWARD-v1"
CORRECTION_RECORD_SCHEMA_ID = "v29-g1-default-acl-correction-v1"
CORRECTION_RECORD_DOMAIN = b"v29.g1.default-acl-correction.v1"
CORRECTION_EVIDENCE_OUTCOMES = frozenset({"applied", "verified_already_correct"})
CORRECTION_OUTCOMES = frozenset({
    "applied",
    "verified_already_correct",
    "refused",
    "failed_rolled_back",
    "outcome_unknown",
    "correction_committed_evidence_incomplete",
})

FUNCTION_STEP_BINDINGS = {
    1: (
        "v29_cordis.approval_issue",
        "v29_cordis.approval_get",
        "v29_cordis.approval_revoke",
    ),
    2: (
        "v29_cordis.session_start",
        "v29_cordis.session_steer",
        "v29_cordis.session_respond",
        "v29_cordis.session_poll",
        "v29_cordis.session_wait",
        "v29_cordis.session_cancel",
        "v29_cordis.run_reconcile",
        "v29_cordis.run_compensate",
        "v29_cordis.run_cancel",
        "v29_cordis.barrier_resolve",
        "v29_cordis.request_resolve",
        "v29_cordis.debt_resolve",
        "v29_cordis.allocate_event_global_seq",
    ),
    3: (
        "v29_exec.obligation_create",
        "v29_exec.obligation_mark_boundary_committed",
        "v29_exec.obligation_mark_executing",
        "v29_exec.obligation_mark_evidence_ready",
        "v29_exec.obligation_mark_settled",
        "v29_exec.obligation_mark_visibility_unknown",
        "v29_exec.obligation_mark_unknown",
        "v29_exec.obligation_start_compensation",
        "v29_exec.obligation_mark_compensated",
        "v29_exec.obligation_mark_compensation_failed",
        "v29_exec.obligation_mark_compensation_not_sent",
        "v29_exec.obligation_mark_not_sent",
        "v29_exec.obligation_resolve",
        "v29_exec.obligation_classify_visibility",
        "v29_exec.obligation_reconcile_orphan",
        "v29_exec.obligation_get",
        "v29_exec.operator_obligation_reconcile",
    ),
    4: (
        "v29_exec.restore_epoch_record_check",
    ),
}
INTERNAL_HELPERS = frozenset({
    "v29_cordis.allocate_event_global_seq",
    "v29_exec.restore_epoch_record_check",
})
ALL_FUNCTION_NAMES = tuple(name for names in FUNCTION_STEP_BINDINGS.values() for name in names)
G1_FAIL_CLOSED_STUB_POLICY = VersionedStubPolicy(
    policy_id="g1_fail_closed_stub_v1",
    versions=(1, 2, 3, 4),
    function_bindings=tuple((version, FUNCTION_STEP_BINDINGS[version]) for version in (1, 2, 3, 4)),
    dollar_quote_tag="$v29_g1$",
    exception_prefix="v29.g1.not_implemented",
    error_code="P0001",
    internal_helpers=INTERNAL_HELPERS,
)

DEFAULT_ACL_PROBE_BINDINGS = (
    DefaultAclProbeBinding(
        "v29_cordis_executor",
        "v29_cordis",
        "docs/designs/v29-g0/sql/0001_cordis_base.sql: CREATE SCHEMA v29_cordis AUTHORIZATION v29_cordis_executor",
    ),
    DefaultAclProbeBinding(
        "v29_migration_admin",
        "v29_migrations",
        "docs/designs/v29-g0/sql/0001_cordis_base.sql: CREATE SCHEMA v29_migrations AUTHORIZATION v29_migration_admin",
    ),
    DefaultAclProbeBinding(
        "v29_exec_owner",
        "v29_exec",
        "docs/designs/v29-g0/sql/0003_exec_base.sql: CREATE SCHEMA v29_exec AUTHORIZATION v29_exec_owner",
    ),
    DefaultAclProbeBinding(
        "v29_runtime",
        "v29_obs",
        "docs/designs/v29-g0/sql/0005_runtime_projection.sql: CREATE SCHEMA v29_obs AUTHORIZATION v29_runtime",
    ),
)

STEP5_SQL = """-- v29-migration-step: 0005_runtime_projection
CREATE SCHEMA v29_obs AUTHORIZATION v29_runtime;

REVOKE ALL ON SCHEMA v29_obs FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA v29_obs TO v29_migration_admin;
GRANT USAGE ON SCHEMA v29_obs TO v29_readonly;

CREATE TABLE v29_obs.event_projection (
  global_seq bigint NOT NULL,
  event_id uuid NOT NULL,
  entity_type text NOT NULL,
  entity_id uuid NOT NULL,
  entity_seq bigint NOT NULL,
  event_kind text NOT NULL,
  payload jsonb NOT NULL,
  payload_digest text NOT NULL,
  projected_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT event_projection_pkey PRIMARY KEY (global_seq),
  CONSTRAINT event_projection_event_unique UNIQUE (event_id),
  CONSTRAINT event_projection_entity_order_unique UNIQUE (entity_type, entity_id, entity_seq),
  CONSTRAINT event_projection_global_seq_positive CHECK (global_seq >= 1),
  CONSTRAINT event_projection_entity_seq_positive CHECK (entity_seq >= 1),
  CONSTRAINT event_projection_payload_object CHECK (jsonb_typeof(payload) = 'object'),
  CONSTRAINT event_projection_payload_digest_sha256_hex CHECK (payload_digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE v29_obs.event_projection OWNER TO v29_runtime;
COMMENT ON TABLE v29_obs.event_projection IS 'Rebuildable projection of v29_cordis.events for reads. It is never the event-sequence or cursor authority and cannot decide command legality.';
CREATE INDEX event_projection_entity_idx ON v29_obs.event_projection (entity_type, entity_id, entity_seq);

CREATE TABLE v29_obs.run_projection (
  run_id uuid NOT NULL,
  session_id uuid,
  binding_generation bigint,
  registration_generation bigint NOT NULL,
  epoch_no bigint NOT NULL,
  revision bigint NOT NULL,
  status text NOT NULL,
  waiting_interaction_id uuid,
  snapshot_digest text NOT NULL,
  projection_digest text NOT NULL,
  projected_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT run_projection_pkey PRIMARY KEY (run_id),
  CONSTRAINT run_projection_binding_generation_positive CHECK (binding_generation IS NULL OR binding_generation >= 1),
  CONSTRAINT run_projection_registration_generation_positive CHECK (registration_generation >= 1),
  CONSTRAINT run_projection_epoch_positive CHECK (epoch_no >= 1),
  CONSTRAINT run_projection_revision_positive CHECK (revision >= 1),
  CONSTRAINT run_projection_status_closed CHECK (status IN ('running', 'waiting_interaction', 'awaiting_reconciliation', 'blocked_unknown', 'compensating', 'terminal_success', 'terminal_failure', 'terminal_cancelled', 'terminal_blocked')),
  CONSTRAINT run_projection_snapshot_digest_sha256_hex CHECK (snapshot_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT run_projection_digest_sha256_hex CHECK (projection_digest ~ '^[0-9a-f]{64}$')
);

ALTER TABLE v29_obs.run_projection OWNER TO v29_runtime;
COMMENT ON TABLE v29_obs.run_projection IS 'Rebuildable runtime projection for poll/wait snapshots. Session identity and binding generation are copies for read shape only; v29_cordis.session_bindings remains the sole binding authority.';
CREATE INDEX run_projection_session_idx ON v29_obs.run_projection (session_id, binding_generation);
CREATE INDEX run_projection_status_idx ON v29_obs.run_projection (status);

CREATE TABLE v29_obs.outbox_messages (
  outbox_id uuid NOT NULL,
  source_global_seq bigint NOT NULL,
  topic text NOT NULL,
  payload jsonb NOT NULL,
  payload_digest text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz,
  publish_attempts integer NOT NULL DEFAULT 0,
  CONSTRAINT outbox_messages_pkey PRIMARY KEY (outbox_id),
  CONSTRAINT outbox_messages_source_unique UNIQUE (source_global_seq, topic),
  CONSTRAINT outbox_messages_source_positive CHECK (source_global_seq >= 1),
  CONSTRAINT outbox_messages_topic_nonempty CHECK (topic ~ '[^[:space:]]'),
  CONSTRAINT outbox_messages_payload_object CHECK (jsonb_typeof(payload) = 'object'),
  CONSTRAINT outbox_messages_payload_digest_sha256_hex CHECK (payload_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT outbox_messages_publish_attempts_nonnegative CHECK (publish_attempts >= 0)
);

ALTER TABLE v29_obs.outbox_messages OWNER TO v29_runtime;
COMMENT ON TABLE v29_obs.outbox_messages IS 'Rebuildable runtime outbox. Publication state is operational, not authoritative event evidence; loss can be rebuilt from v29_cordis.events.';
CREATE INDEX outbox_messages_unpublished_idx ON v29_obs.outbox_messages (created_at) WHERE published_at IS NULL;

CREATE TABLE v29_obs.projection_checkpoints (
  projection_name text NOT NULL,
  source_global_seq bigint NOT NULL DEFAULT 0,
  schema_version text NOT NULL,
  status text NOT NULL,
  rebuild_started_at timestamptz,
  rebuilt_at timestamptz,
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT projection_checkpoints_pkey PRIMARY KEY (projection_name),
  CONSTRAINT projection_checkpoints_name_nonempty CHECK (projection_name ~ '[^[:space:]]'),
  CONSTRAINT projection_checkpoints_source_nonnegative CHECK (source_global_seq >= 0),
  CONSTRAINT projection_checkpoints_schema_nonempty CHECK (schema_version ~ '[^[:space:]]'),
  CONSTRAINT projection_checkpoints_status_closed CHECK (status IN ('rebuilding', 'current', 'stale', 'failed')),
  CONSTRAINT projection_checkpoints_rebuilt_shape CHECK ((status = 'current') = (rebuilt_at IS NOT NULL))
);

ALTER TABLE v29_obs.projection_checkpoints OWNER TO v29_runtime;
COMMENT ON TABLE v29_obs.projection_checkpoints IS 'Rebuild progress checkpoints for disposable projections. Checkpoints do not extend cursor validity and never override authoritative event high-water marks.';

GRANT SELECT ON ALL TABLES IN SCHEMA v29_obs TO v29_readonly;

ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs
  REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime
  REVOKE ALL ON FUNCTIONS FROM PUBLIC;
-- v29-migration-step-end: 0005_runtime_projection
"""


class StaticCheckFailure(AssertionError):
    """A no-connect static preflight failure."""


class MigrationConfigurationError(RuntimeError):
    """The orchestrator registry or executable migration bytes are invalid."""


class PostgreSQLUnavailable(RuntimeError):
    """The private PostgreSQL 18 scratch toolchain is unavailable or wrong."""


class MigrationApplyError(RuntimeError):
    """A fail-closed migration apply error that must not be retried."""

    def __init__(self, reason: str, detail: str):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


class G5ExecutorPackagingError(RuntimeError):
    """The private G5 executor package cannot be built, staged, or verified."""


@dataclass(frozen=True)
class ExecutableStep:
    version: int
    name: str
    buffer: str
    digest: str
    source: str


@dataclass(frozen=True)
class StepRegistry:
    steps: Mapping[int, ExecutableStep]
    runtime_registrar_present: bool
    wasm_registrar_present: bool
    declarations: Mapping[int, RegisteredMigration] = field(default_factory=dict)
    profile: str = "current"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode("utf-8"))


def _authoritative_section10_schema_text_digest() -> str:
    path = ROOT / G1_CONFORMANCE_PATH
    if path.is_symlink() or not path.is_file():
        raise MigrationConfigurationError("authoritative section 10 schema text file missing or symlinked")
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise MigrationConfigurationError("authoritative section 10 schema text file unreadable") from exc

    lines = data.splitlines(keepends=True)
    begin_matches: list[tuple[int, bytes]] = []
    end_indexes: list[int] = []
    for index, line in enumerate(lines):
        marker_line = line.rstrip(b"\r\n")
        begin_match = SECTION10_BEGIN_LINE_RE.fullmatch(marker_line)
        if begin_match is not None:
            begin_matches.append((index, begin_match.group(1)))
        if marker_line == SECTION10_END_LINE:
            end_indexes.append(index)

    if len(begin_matches) != 1 or len(end_indexes) != 1:
        raise MigrationConfigurationError("authoritative section 10 schema text markers are missing or ambiguous")
    begin_index, expected_digest = begin_matches[0]
    end_index = end_indexes[0]
    if end_index <= begin_index:
        raise MigrationConfigurationError("authoritative section 10 schema text end marker precedes begin marker")

    schema_text = b"".join(lines[begin_index + 1:end_index])
    if not schema_text.strip():
        raise MigrationConfigurationError("authoritative section 10 schema text is empty")
    actual_digest = _sha256_bytes(schema_text)
    if actual_digest != expected_digest.decode("ascii"):
        raise MigrationConfigurationError("authoritative section 10 schema text digest marker mismatch")
    return actual_digest


def _static_check(value: bool, detail: str) -> None:
    if not value:
        raise StaticCheckFailure(detail)


def _has_symlink_component(path: Path) -> bool:
    absolute = Path(os.path.abspath(path))
    try:
        relative = absolute.relative_to(ROOT)
    except ValueError:
        return True
    current = ROOT
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _has_symlink_component_within(path: Path, root: Path) -> bool:
    absolute = Path(os.path.abspath(path))
    root_absolute = Path(os.path.abspath(root))
    try:
        relative = absolute.relative_to(root_absolute)
    except ValueError:
        return True
    current = root_absolute
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _read_package_file(path: Path, required_parent: Path) -> str:
    required_real = required_parent.resolve(strict=True)
    try:
        real = path.resolve(strict=True)
    except (FileNotFoundError, RuntimeError) as exc:
        raise MigrationConfigurationError(f"missing executable SQL path {path}") from exc
    if path.is_symlink() or _has_symlink_component_within(path, required_real):
        raise MigrationConfigurationError(f"symlink executable SQL path refused {path}")
    try:
        real.relative_to(required_real)
    except ValueError as exc:
        raise MigrationConfigurationError(f"executable SQL path escapes package root {path}") from exc
    if not real.is_file():
        raise MigrationConfigurationError(f"executable SQL path is not a regular file {path}")
    return real.read_text(encoding="utf-8")


def _extract_delimited_sections(text: str, source: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current: str | None = None
    buffer: list[str] = []
    for line in text.splitlines(keepends=True):
        if line.startswith("-- v29-migration-step: "):
            if current is not None:
                raise MigrationConfigurationError(f"nested migration delimiter in {source}")
            current = line.split(":", 1)[1].strip()
            if not current or current in sections:
                raise MigrationConfigurationError(f"duplicate or empty migration delimiter in {source}")
            buffer = []
            continue
        if line.startswith("-- v29-migration-step-end: "):
            end_name = line.split(":", 1)[1].strip()
            if current is None or end_name != current:
                raise MigrationConfigurationError(f"mismatched migration end delimiter in {source}")
            interior = "".join(buffer)
            if not interior.endswith("\n") or interior.endswith("\n\n"):
                raise MigrationConfigurationError(f"step {current} in {source} lacks exactly one trailing newline")
            if "BEGIN;" in interior or "COMMIT;" in interior:
                raise MigrationConfigurationError(f"step {current} in {source} owns BEGIN/COMMIT")
            sections[current] = interior
            current = None
            buffer = []
            continue
        if current is not None:
            buffer.append(line)
    if current is not None:
        raise MigrationConfigurationError(f"unterminated migration delimiter in {source}")
    return sections


def _module_not_found_is_absent(exc: ModuleNotFoundError, module_name: str) -> bool:
    missing = exc.name or ""
    return missing == module_name or module_name.startswith(missing + ".")


def _optional_import(module_name: str):
    try:
        return importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if _module_not_found_is_absent(exc, module_name):
            return None
        raise MigrationConfigurationError(f"optional registrar {module_name} has a missing dependency {exc.name}") from exc
    except ImportError as exc:
        raise MigrationConfigurationError(f"optional registrar {module_name} import failed closed") from exc


def _declared_steps(module: Any) -> tuple[Any, ...]:
    module_name = getattr(module, "__name__", "<unnamed>")
    steps = getattr(module, "MIGRATION_STEPS", None)
    if steps is None:
        raise MigrationConfigurationError(f"registrar {module_name} has no MIGRATION_STEPS")
    if isinstance(steps, (str, bytes)):
        raise MigrationConfigurationError(f"registrar {module_name} MIGRATION_STEPS is not a declaration sequence")
    try:
        return tuple(steps)
    except TypeError as exc:
        raise MigrationConfigurationError(f"registrar {module_name} MIGRATION_STEPS is not iterable") from exc


def _validate_schema_filename_syntax(schema_filename: str, label: str) -> None:
    if type(schema_filename) is not str or not schema_filename:
        raise MigrationConfigurationError(f"{label} schema filename is empty or not text")
    if schema_filename.startswith(("/", "\\")) or "\\" in schema_filename:
        raise MigrationConfigurationError(f"{label} schema filename is not a relative package path")
    parts = schema_filename.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise MigrationConfigurationError(f"{label} schema filename escapes or normalizes its package path")


def _validate_migration_catalog() -> None:
    versions: set[int] = set()
    for entry in MIGRATION_CATALOG_ENTRIES:
        if type(entry.version) is not int or entry.version < 1:
            raise MigrationConfigurationError("migration catalog contains a malformed version")
        if entry.version in versions:
            raise MigrationConfigurationError(f"migration catalog contains duplicate version {entry.version}")
        versions.add(entry.version)
        if type(entry.step_name) is not str or not entry.step_name:
            raise MigrationConfigurationError(f"migration catalog version {entry.version} has no step name")
        if type(entry.domain) is not str or not entry.domain:
            raise MigrationConfigurationError(f"migration catalog version {entry.version} has no domain")
        if entry.artifact_kind not in {"registrar_file", "embedded"}:
            raise MigrationConfigurationError(f"migration catalog version {entry.version} has unknown artifact kind")
        if entry.artifact_kind == "registrar_file" and not entry.schema_filenames:
            raise MigrationConfigurationError(f"migration catalog version {entry.version} has no schema filename policy")
        if len(set(entry.schema_filenames)) != len(entry.schema_filenames):
            raise MigrationConfigurationError(f"migration catalog version {entry.version} repeats a schema filename")
        for schema_filename in entry.schema_filenames:
            _validate_schema_filename_syntax(schema_filename, f"migration catalog version {entry.version}")
        if type(entry.depends_on) is not tuple or any(type(version) is not int for version in entry.depends_on):
            raise MigrationConfigurationError(f"migration catalog version {entry.version} has malformed depends_on")
        if len(set(entry.depends_on)) != len(entry.depends_on) or entry.version in entry.depends_on:
            raise MigrationConfigurationError(f"migration catalog version {entry.version} has duplicate or self dependency")
    for entry in MIGRATION_CATALOG_ENTRIES:
        missing = [version for version in entry.depends_on if version not in versions]
        if missing:
            raise MigrationConfigurationError(f"migration catalog version {entry.version} depends on unknown versions {missing}")

    committed: set[int] = set()
    pending = set(versions)
    while pending:
        ready = sorted(
            version
            for version in pending
            if all(dependency in committed for dependency in MIGRATION_CATALOG[version].depends_on)
        )
        if not ready:
            raise MigrationConfigurationError("migration catalog dependency graph has a cycle")
        committed.add(ready[0])
        pending.remove(ready[0])


def _normalize_migration_declaration(raw: Any, module_name: str, binding: RegistrarBinding) -> RegisteredMigration:
    missing_fields = tuple(
        field
        for field in ("version", "step_name", "schema_filename", "domain", "depends_on")
        if not hasattr(raw, field)
    )
    if missing_fields:
        raise MigrationConfigurationError(f"registrar {module_name} declaration misses fields {list(missing_fields)}")
    version = raw.version
    step_name = raw.step_name
    schema_filename = raw.schema_filename
    domain = raw.domain
    depends_on = raw.depends_on
    if type(version) is not int or version < 1:
        raise MigrationConfigurationError(f"registrar {module_name} declaration has malformed version")
    if type(step_name) is not str or not step_name:
        raise MigrationConfigurationError(f"registrar {module_name} declaration has malformed step name")
    if type(domain) is not str or not domain:
        raise MigrationConfigurationError(f"registrar {module_name} declaration has malformed domain")
    if type(depends_on) is not tuple or any(type(dependency) is not int for dependency in depends_on):
        raise MigrationConfigurationError(f"registrar {module_name} declaration has malformed depends_on")
    if len(set(depends_on)) != len(depends_on) or version in depends_on:
        raise MigrationConfigurationError(f"registrar {module_name} declaration has duplicate or self dependency")
    _validate_schema_filename_syntax(schema_filename, f"registrar {module_name} version {version}")

    entry = MIGRATION_CATALOG.get(version)
    if entry is None:
        raise MigrationConfigurationError(f"registrar {module_name} uses unknown version {version}")
    if step_name != entry.step_name:
        raise MigrationConfigurationError(f"registrar {module_name} step name mismatch for version {version}")
    if domain != entry.domain or domain != binding.domain:
        raise MigrationConfigurationError(f"registrar {module_name} domain mismatch for version {version}")
    if depends_on != entry.depends_on:
        raise MigrationConfigurationError(f"registrar {module_name} dependency declaration mismatch for version {version}")
    if schema_filename not in entry.schema_filenames:
        raise MigrationConfigurationError(f"registrar {module_name} uses unknown schema file {schema_filename} for version {version}")
    if entry.artifact_kind == "embedded" and binding.mode != "embedded_mirror":
        raise MigrationConfigurationError(f"registrar {module_name} cannot supply embedded version {version}")
    if entry.artifact_kind == "registrar_file" and binding.mode == "embedded_mirror":
        raise MigrationConfigurationError(f"registrar {module_name} mirror cannot supply file-backed version {version}")
    return RegisteredMigration(version, step_name, schema_filename, domain, depends_on, module_name)


def _step_source(schema_path: Path, step_name: str) -> str:
    try:
        file_part = str(schema_path.relative_to(ROOT))
    except ValueError:
        file_part = str(schema_path)
    return f"{file_part}#{step_name}"


def _load_registrar_module_steps(
    module: Any,
    binding: RegistrarBinding,
    allowed_versions: frozenset[int] | None = None,
) -> tuple[dict[int, ExecutableStep], dict[int, RegisteredMigration]]:
    module_name = getattr(module, "__name__", None)
    if module_name != binding.module_name:
        raise MigrationConfigurationError(f"registrar module name mismatch for {binding.module_name}")
    declared = _declared_steps(module)
    if not declared:
        raise MigrationConfigurationError(f"registrar {module_name} declares no migration steps")
    module_file = getattr(module, "__file__", None)
    if module_file is None:
        raise MigrationConfigurationError(f"registrar {module_name} has no file")
    module_dir = Path(module_file).resolve().parent
    steps: dict[int, ExecutableStep] = {}
    declarations: dict[int, RegisteredMigration] = {}
    for raw_declaration in declared:
        version = getattr(raw_declaration, "version", None)
        if type(version) is not int:
            raise MigrationConfigurationError(f"registrar {module_name} declares a non-integer migration version")
        if version not in MIGRATION_CATALOG:
            raise MigrationConfigurationError(f"registrar {module_name} declares unknown version {version}")
        declaration = _normalize_migration_declaration(raw_declaration, module_name, binding)
        if allowed_versions is not None and version not in allowed_versions:
            continue
        if declaration.version in steps:
            raise MigrationConfigurationError(f"registrar {module_name} repeats migration version {declaration.version}")
        schema_path = module_dir / declaration.schema_filename
        text = _read_package_file(schema_path, module_dir)
        if declaration.version == 35:
            start_marker = f"-- v29-migration-step: {declaration.step_name}"
            if start_marker not in text:
                raise MigrationConfigurationError(f"registrar {module_name} schema lacks {declaration.step_name}")
            if "-- v29-migration-step-end:" not in text:
                steps[declaration.version] = ExecutableStep(
                    version=declaration.version,
                    name=declaration.step_name,
                    buffer=text,
                    digest=_sha256_text(text),
                    source=_step_source(schema_path, declaration.step_name),
                )
                declarations[declaration.version] = declaration
                continue
        sections = _extract_delimited_sections(text, str(schema_path))
        if declaration.step_name not in sections:
            raise MigrationConfigurationError(f"registrar {module_name} schema lacks {declaration.step_name}")
        buffer = sections[declaration.step_name]
        steps[declaration.version] = ExecutableStep(
            version=declaration.version,
            name=declaration.step_name,
            buffer=buffer,
            digest=_sha256_text(buffer),
            source=_step_source(schema_path, declaration.step_name),
        )
        declarations[declaration.version] = declaration
    return steps, declarations


def _check_profile_registration(profile: str, steps: Mapping[int, Any]) -> None:
    """Enforce per-profile registration facts that a sparse registry admits.

    The G2 profile must carry the version-7 cordis kernel registrar and must not
    fill the version-6 reserved hole.  Keeping this as a separate function makes
    the sparse-policy negative cases directly testable without manufacturing a
    scratch database or a full fake registrar tree.
    """
    if profile == "g2":
        present_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in steps)
        if present_holes:
            raise MigrationConfigurationError(f"reserved-hole versions must not be registered {present_holes}")
        if 7 not in steps:
            raise MigrationConfigurationError("G2 profile requires the version 7 cordis kernel registrar")
        return
    if profile == "g4":
        present_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in steps)
        if present_holes:
            raise MigrationConfigurationError(f"reserved-hole versions must not be registered {present_holes}")
        if 9 not in steps:
            raise MigrationConfigurationError("G4 profile requires the version 9 runtime registrar")
        if 7 not in steps or 8 not in steps:
            raise MigrationConfigurationError("G4 profile requires the version 7 kernel and version 8 backend")
        return
    if profile == "g3v2":
        present_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in steps)
        if present_holes:
            raise MigrationConfigurationError(f"reserved-hole versions must not be registered {present_holes}")
        if 7 not in steps or 8 not in steps or 10 not in steps or 11 not in steps:
            raise MigrationConfigurationError("G3V2 profile requires versions 7, 8, 10 and 11")
        return
    if profile == "g4v2":
        present_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in steps)
        if present_holes:
            raise MigrationConfigurationError(f"reserved-hole versions must not be registered {present_holes}")
        required = {7, 8, 9, 10, 11, 12}
        missing = sorted(required - set(steps))
        if missing:
            raise MigrationConfigurationError(f"G4V2 profile requires versions {sorted(required)}; missing {missing}")
        return
    if profile == "g4r":
        present_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in steps)
        if present_holes:
            raise MigrationConfigurationError(f"reserved-hole versions must not be registered {present_holes}")
        required = {7, 8, 9, 10, 11, 12, 13}
        missing = sorted(required - set(steps))
        if missing:
            raise MigrationConfigurationError(f"G4R profile requires versions {sorted(required)}; missing {missing}")
        return
    if profile == "g5":
        present_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in steps)
        if present_holes:
            raise MigrationConfigurationError(f"reserved-hole versions must not be registered {present_holes}")
        required = {7, 8, 9, 10, 11, 12, 13, 14, 15}
        missing = sorted(required - set(steps))
        if missing:
            raise MigrationConfigurationError(f"G5 profile requires versions {sorted(required)}; missing {missing}")
        return
    if profile == "g8s":
        present_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in steps)
        if present_holes:
            raise MigrationConfigurationError(f"reserved-hole versions must not be registered {present_holes}")
        required = {7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17}
        missing = sorted(required - set(steps))
        if missing:
            raise MigrationConfigurationError(f"G8S profile requires versions {sorted(required)}; missing {missing}")
        return
    if profile == "g5h":
        present_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in steps)
        if present_holes:
            raise MigrationConfigurationError(f"reserved-hole versions must not be registered {present_holes}")
        required = {7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20}
        missing = sorted(required - set(steps))
        if missing:
            raise MigrationConfigurationError(f"G5H profile requires versions {sorted(required)}; missing {missing}")
        return
    if profile == "g7":
        present_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in steps)
        if present_holes:
            raise MigrationConfigurationError(f"reserved-hole versions must not be registered {present_holes}")
        required = {7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27}
        missing = sorted(required - set(steps))
        if missing:
            raise MigrationConfigurationError(f"G7 profile requires versions {sorted(required)}; missing {missing}")
        return
    if profile == "g8s-next":
        present_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in steps)
        if present_holes:
            raise MigrationConfigurationError(f"reserved-hole versions must not be registered {present_holes}")
        required = {
            7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 29, 30,
        }
        missing = sorted(required - set(steps))
        if missing:
            raise MigrationConfigurationError(f"G8S-NEXT profile requires versions {sorted(required)}; missing {missing}")
        return
    if profile == "g8-local-agent":
        present_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in steps)
        if present_holes:
            raise MigrationConfigurationError(f"reserved-hole versions must not be registered {present_holes}")
        required = {
            7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 29, 30, 31,
        }
        missing = sorted(required - set(steps))
        if missing:
            raise MigrationConfigurationError(f"G8-LOCAL-AGENT profile requires versions {sorted(required)}; missing {missing}")
        return
    if profile == "g9":
        present_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in steps)
        if present_holes:
            raise MigrationConfigurationError(f"reserved-hole versions must not be registered {present_holes}")
        missing = sorted(set(G7_REQUIRED_VERSIONS) - set(steps))
        if missing:
            raise MigrationConfigurationError(f"G9 profile requires the G7 chain; missing {missing}")
        if 34 not in steps or 35 not in steps or 36 not in steps:
            raise MigrationConfigurationError("G9 profile requires the async admission (34), executor (35) and child (36) steps")
        if set(steps) - set(G9_REQUIRED_VERSIONS):
            raise MigrationConfigurationError("G9 profile registers a version outside its exact required set")
        return


def _load_step_registry(
    registrar_modules: Mapping[str, Any] | None = None,
    profile: str = "current",
) -> StepRegistry:
    if profile not in {"current", "g1", "g2", "g3", "g3v2", "g4", "g4v2", "g4r", "g5", "g8s", "g5h", "g7", "g8s-next", "g8-local-agent", "g9"}:
        raise MigrationConfigurationError("unknown migration registry profile")
    _validate_migration_catalog()
    allowed_versions = REGISTRY_PROFILE_ALLOWED_VERSIONS.get(profile)
    required_versions = REGISTRY_PROFILE_REQUIRED_VERSIONS.get(profile, G1_REQUIRED_VERSIONS)
    if registrar_modules is not None:
        unknown_modules = sorted(set(registrar_modules) - {binding.module_name for binding in REGISTRAR_BINDINGS})
        if unknown_modules:
            raise MigrationConfigurationError(f"unknown registrar modules injected {unknown_modules}")

    sections = _extract_delimited_sections(STEP5_SQL, "v29/migrations.py")
    step5_entry = MIGRATION_CATALOG[5]
    step5_buffer = sections.get(step5_entry.step_name)
    if step5_buffer is None or len(sections) != 1:
        raise MigrationConfigurationError("embedded step-5 constant is missing or ambiguous")
    step5 = ExecutableStep(
        version=5,
        name=step5_entry.step_name,
        buffer=step5_buffer,
        digest=_sha256_text(step5_buffer),
        source="v29/migrations.py#0005_runtime_projection",
    )
    steps: dict[int, ExecutableStep] = {5: step5}
    declarations: dict[int, RegisteredMigration] = {
        5: RegisteredMigration(5, step5_entry.step_name, None, step5_entry.domain, step5_entry.depends_on, "embedded:v29.migrations")
    }
    runtime_present = False
    wasm_present = False

    for binding in REGISTRAR_BINDINGS:
        if registrar_modules is not None:
            module = registrar_modules.get(binding.module_name)
        elif binding.required:
            try:
                module = importlib.import_module(binding.module_name)
            except (ImportError, AttributeError) as exc:
                raise MigrationConfigurationError("domain migration registrar import or declaration failed") from exc
        else:
            module = _optional_import(binding.module_name)
        if module is None:
            if binding.required:
                raise MigrationConfigurationError(f"required registrar {binding.module_name} is missing")
            continue

        module_steps, module_declarations = _load_registrar_module_steps(module, binding, allowed_versions)
        if not module_steps:
            continue
        if binding.mode == "embedded_mirror":
            runtime_present = True
            # The embedded G1 step-5 pin is always owned by this module.  A
            # runtime registrar may optionally mirror it, but its later-gate
            # declarations (G4 version 9) are ordinary registrar steps.
            mirror = module_steps.get(5)
            if mirror is not None:
                if mirror.buffer != step5.buffer or mirror.digest != step5.digest:
                    raise MigrationConfigurationError("runtime registrar step-5 bytes differ from embedded pin")
                module_steps = {version: step for version, step in module_steps.items() if version != 5}
                module_declarations = {
                    version: declaration for version, declaration in module_declarations.items()
                    if version != 5
                }
            if not module_steps:
                continue

        for version, step in module_steps.items():
            if version in steps:
                raise MigrationConfigurationError(f"duplicate migration version {version} across registrars")
            steps[version] = step
            declarations[version] = module_declarations[version]
        if binding.domain == "runtime":
            runtime_present = True
        if binding.domain == "wasm":
            wasm_present = True

    missing_required = [version for version in required_versions if version not in steps]
    if missing_required:
        raise MigrationConfigurationError(f"missing declarations for required migration versions {missing_required}")
    _check_profile_registration(profile, steps)
    steps = dict(sorted(steps.items()))
    declarations = dict(sorted(declarations.items()))
    if set(declarations) != set(steps):
        raise MigrationConfigurationError("registered migration declarations do not match executable steps")
    for version, declaration in declarations.items():
        missing_dependencies = [dependency for dependency in declaration.depends_on if dependency not in steps]
        if missing_dependencies:
            raise MigrationConfigurationError(
                f"registered migration version {version} depends on missing versions {missing_dependencies}"
            )
    for version in G1_REQUIRED_VERSIONS:
        if steps[version].digest != G1_EXECUTABLE_SHA256_BY_VERSION[version]:
            raise MigrationConfigurationError(f"registered migration version {version} digest differs from the signed G1 baseline")

    return StepRegistry(
        steps=steps,
        runtime_registrar_present=runtime_present,
        wasm_registrar_present=wasm_present,
        declarations=declarations,
        profile=profile,
    )


def _g1_registry_view(registry: StepRegistry) -> StepRegistry:
    missing = [version for version in G1_REQUIRED_VERSIONS if version not in registry.steps]
    if missing:
        raise MigrationConfigurationError(f"frozen G1 registry profile is missing versions {missing}")
    steps = {version: registry.steps[version] for version in G1_REQUIRED_VERSIONS}
    declarations = {version: registry.declarations[version] for version in G1_REQUIRED_VERSIONS if version in registry.declarations}
    return StepRegistry(
        steps=steps,
        runtime_registrar_present=registry.runtime_registrar_present,
        wasm_registrar_present=False,
        declarations=declarations,
    )


def _strip_sql_comments(sql: str) -> str:
    out: list[str] = []
    i = 0
    state = "code"
    dollar = ""
    while i < len(sql):
        char = sql[i]
        if state == "code":
            if char == "'":
                state = "single"
                out.append(char)
                i += 1
            elif char == '"':
                state = "double"
                out.append(char)
                i += 1
            elif char == "-" and i + 1 < len(sql) and sql[i + 1] == "-":
                while i < len(sql) and sql[i] != "\n":
                    i += 1
                if i < len(sql):
                    out.append("\n")
                    i += 1
            elif char == "/" and i + 1 < len(sql) and sql[i + 1] == "*":
                i += 2
                while i + 1 < len(sql) and not (sql[i] == "*" and sql[i + 1] == "/"):
                    out.append("\n" if sql[i] == "\n" else " ")
                    i += 1
                i += 2
            elif char == "$":
                match = re.match(r"\$[A-Za-z_][A-Za-z_0-9]*\$|\$\$", sql[i:])
                if match:
                    dollar = match.group(0)
                    state = "dollar"
                    out.append(dollar)
                    i += len(dollar)
                else:
                    out.append(char)
                    i += 1
            else:
                out.append(char)
                i += 1
        elif state == "single":
            out.append(char)
            if char == "'":
                if i + 1 < len(sql) and sql[i + 1] == "'":
                    out.append("'")
                    i += 2
                else:
                    state = "code"
                    i += 1
            else:
                i += 1
        elif state == "double":
            out.append(char)
            if char == '"':
                if i + 1 < len(sql) and sql[i + 1] == '"':
                    out.append('"')
                    i += 2
                else:
                    state = "code"
                    i += 1
            else:
                i += 1
        else:
            if sql.startswith(dollar, i):
                out.append(dollar)
                i += len(dollar)
                state = "code"
            else:
                out.append(char)
                i += 1
    return "".join(out)


def _split_sql_statements(sql: str) -> list[str]:
    stripped = _strip_sql_comments(sql)
    result: list[str] = []
    buffer: list[str] = []
    i = 0
    state = "code"
    dollar = ""
    while i < len(stripped):
        char = stripped[i]
        if state == "code":
            if char == "'":
                state = "single"
                buffer.append(char)
                i += 1
            elif char == '"':
                state = "double"
                buffer.append(char)
                i += 1
            elif char == "$":
                match = re.match(r"\$[A-Za-z_][A-Za-z_0-9]*\$|\$\$", stripped[i:])
                if match:
                    dollar = match.group(0)
                    state = "dollar"
                    buffer.append(dollar)
                    i += len(dollar)
                else:
                    buffer.append(char)
                    i += 1
            elif char == ";":
                statement = "".join(buffer).strip()
                if statement:
                    result.append(statement)
                buffer = []
                i += 1
            else:
                buffer.append(char)
                i += 1
        elif state == "single":
            buffer.append(char)
            if char == "'":
                if i + 1 < len(stripped) and stripped[i + 1] == "'":
                    buffer.append("'")
                    i += 2
                else:
                    state = "code"
                    i += 1
            else:
                i += 1
        elif state == "double":
            buffer.append(char)
            if char == '"':
                if i + 1 < len(stripped) and stripped[i + 1] == '"':
                    buffer.append('"')
                    i += 2
                else:
                    state = "code"
                    i += 1
            else:
                i += 1
        else:
            if stripped.startswith(dollar, i):
                buffer.append(dollar)
                i += len(dollar)
                state = "code"
            else:
                buffer.append(char)
                i += 1
    statement = "".join(buffer).strip()
    if statement:
        result.append(statement)
    return result


def _normalize_sql(sql: str) -> str:
    out: list[str] = []
    i = 0
    state = "code"
    dollar = ""
    pending_space = False
    while i < len(sql):
        char = sql[i]
        if state == "code":
            if char.isspace():
                pending_space = True
                i += 1
                continue
            if pending_space and out:
                out.append(" ")
            pending_space = False
            if char == "'":
                state = "single"
                out.append(char)
                i += 1
            elif char == '"':
                state = "double"
                out.append(char)
                i += 1
            elif char == "$":
                match = re.match(r"\$[A-Za-z_][A-Za-z_0-9]*\$|\$\$", sql[i:])
                if match:
                    dollar = match.group(0)
                    state = "dollar"
                    out.append(dollar)
                    i += len(dollar)
                else:
                    out.append(char)
                    i += 1
            else:
                out.append(char)
                i += 1
        elif state == "single":
            out.append(char)
            if char == "'":
                if i + 1 < len(sql) and sql[i + 1] == "'":
                    out.append("'")
                    i += 2
                else:
                    state = "code"
                    i += 1
            else:
                i += 1
        elif state == "double":
            out.append(char)
            if char == '"':
                if i + 1 < len(sql) and sql[i + 1] == '"':
                    out.append('"')
                    i += 2
                else:
                    state = "code"
                    i += 1
            else:
                i += 1
        else:
            if sql.startswith(dollar, i):
                out.append(dollar)
                i += len(dollar)
                state = "code"
            else:
                out.append(char)
                i += 1
    return "".join(out).strip()


def _anonymous_function_surface(statement: str) -> str:
    match = re.search(r"(?is)\bAS\s+(\$[A-Za-z_][A-Za-z_0-9]*\$|\$\$)", statement)
    if not match:
        return _normalize_sql(statement)
    tag = match.group(1)
    end = statement.find(tag, match.end(1))
    if end < 0:
        return _normalize_sql(statement)
    return _normalize_sql(statement[:match.start(1)] + "<BODY>" + statement[end + len(tag):])


def _inventory_kind_value(statement: str) -> tuple[str | None, str]:
    normalized = _normalize_sql(statement)
    upper = normalized.upper()
    if upper.startswith("CREATE FUNCTION "):
        return "function", _anonymous_function_surface(statement)
    if upper.startswith("CREATE SCHEMA "):
        return "schema", normalized
    if upper.startswith("CREATE ROLE "):
        return "role", normalized
    if upper.startswith("CREATE TABLE "):
        return "table", normalized
    if upper.startswith("CREATE INDEX ") or upper.startswith("CREATE UNIQUE INDEX "):
        return "index", normalized
    if upper.startswith("INSERT INTO "):
        return "insert", normalized
    if " OWNER TO " in upper:
        return "owner", normalized
    if upper.startswith("GRANT "):
        return "grant", normalized
    if upper.startswith("REVOKE "):
        return "revoke", normalized
    if upper.startswith("ALTER DEFAULT PRIVILEGES "):
        if re.search(r"\bGRANT\b", upper):
            return "grant", normalized
        if re.search(r"\bREVOKE\b", upper):
            return "revoke", normalized
    return None, normalized


def _inventory_statements(statements: Iterable[str]) -> Counter:
    inventory: Counter = Counter()
    for statement in statements:
        kind, value = _inventory_kind_value(statement)
        if kind is not None:
            inventory[(kind, value)] += 1
        for match in re.finditer(r"(?i)\bCONSTRAINT\s+([A-Za-z_][A-Za-z_0-9]*)\b", statement):
            inventory[("constraint", match.group(1))] += 1
    return inventory


def _inventory_sql(sql: str) -> Counter:
    return _inventory_statements(_split_sql_statements(sql))


def _reference_inner_sql(version: int) -> str:
    path = ROOT / REFERENCE_SQL_DIR / REFERENCE_STEP_FILES[version]
    text = path.read_text(encoding="utf-8")
    begin = text.index("BEGIN;") + len("BEGIN;")
    commit = text.index("COMMIT;", begin)
    inner = text[begin:commit]
    return inner.strip("\n") + "\n"


def _reference_function_statements() -> list[str]:
    path = ROOT / REFERENCE_SQL_DIR / SECURITY_DEFINER_FILE
    return _split_sql_statements(path.read_text(encoding="utf-8"))


def _function_name(statement: str) -> str:
    match = re.search(r"(?is)^\s*CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+([^\s(]+)\s*\(", statement)
    if match is None:
        raise StaticCheckFailure("CREATE FUNCTION statement lacks a parseable name")
    return match.group(1)


def _reference_function_inventories() -> dict[str, Counter]:
    inventories: dict[str, Counter] = {}
    current: str | None = None
    for statement in _reference_function_statements():
        normalized = _normalize_sql(statement)
        if normalized.upper().startswith("CREATE FUNCTION "):
            current = _function_name(statement)
            inventories[current] = Counter()
        if current is None:
            continue
        kind, value = _inventory_kind_value(statement)
        if kind is not None:
            inventories[current][(kind, value)] += 1
    return inventories


def _parse_freeze_index_digests() -> dict[str, str]:
    text = (ROOT / FREEZE_INDEX_PATH).read_text(encoding="utf-8")
    rows = re.findall(r"^\|\s*`([^`]+)`\s*\|\s*`([0-9a-f]{64})`\s*\|", text, re.MULTILINE)
    return dict(rows)


def _run_freeze_validation(stats: dict[str, int]) -> None:
    result = subprocess.run(
        ["python3", str(ROOT / VALIDATOR_PATH)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    _static_check(result.returncode == 0, "validate_g0_artifacts.py exit nonzero")
    _static_check("overall_status=pass" in result.stdout, "validate_g0_artifacts.py did not report overall_status=pass")
    _static_check("--write-summary" not in sys.argv, "validation summary rewrite is prohibited")
    stats["validator_runs"] = 1

    digest_rows = _parse_freeze_index_digests()
    _static_check(len(digest_rows) == 42, "freeze index digest inventory is not exactly 42 artifacts")
    for relative, expected in sorted(digest_rows.items()):
        path = ROOT / relative
        _static_check(path.is_file(), f"freeze artifact missing {relative}")
        _static_check(not path.is_symlink(), f"freeze artifact is a symlink {relative}")
        actual = _sha256_bytes(path.read_bytes())
        _static_check(actual == expected, f"freeze artifact digest mismatch {relative}")
    stats["freeze_artifacts"] = len(digest_rows)

    companions = {
        FREEZE_INDEX_PATH: FREEZE_INDEX_SHA256,
        VALIDATOR_PATH: VALIDATOR_SHA256,
        VALIDATION_SUMMARY_PATH: VALIDATION_SUMMARY_SHA256,
    }
    for relative, expected in companions.items():
        actual = _sha256_bytes((ROOT / relative).read_bytes())
        _static_check(actual == expected, f"companion digest mismatch {relative}")
    stats["companion_digests"] = len(companions)


def _check_reference_shape(stats: dict[str, int]) -> dict[str, Counter]:
    paths = [ROOT / REFERENCE_SQL_DIR / REFERENCE_STEP_FILES[version] for version in range(1, 7)]
    _static_check(all(path.is_file() and not path.is_symlink() for path in paths), "reference SQL files missing or symlinked")
    for version, path in zip(range(1, 7), paths):
        text = path.read_text(encoding="utf-8")
        _static_check(text.count("BEGIN;") == 1, f"reference {path.name} does not have exactly one BEGIN")
        _static_check(text.count("COMMIT;") == 1, f"reference {path.name} does not have exactly one COMMIT")
        _static_check(not re.search(r"(?i)CREATE\s+FUNCTION", text), f"reference {path.name} contains CREATE FUNCTION")
        _static_check(not re.search(r"(?i)CREATE\s+OR\s+REPLACE", text), f"reference {path.name} contains CREATE OR REPLACE")
    stats["reference_migration_files"] = 6

    security_text = (ROOT / REFERENCE_SQL_DIR / SECURITY_DEFINER_FILE).read_text(encoding="utf-8")
    statements = _split_sql_statements(security_text)
    functions = [statement for statement in statements if _normalize_sql(statement).upper().startswith("CREATE FUNCTION ")]
    names = [_function_name(statement) for statement in functions]
    _static_check(len(functions) == 34, "reference does not contain exactly 34 CREATE FUNCTION blocks")
    _static_check(tuple(sorted(names)) == tuple(sorted(ALL_FUNCTION_NAMES)), "reference function names do not match the G1 binding set")
    helpers = sorted(set(names) & INTERNAL_HELPERS)
    public = sorted(set(names) - INTERNAL_HELPERS)
    _static_check(helpers == sorted(INTERNAL_HELPERS), "reference internal helper set mismatch")
    _static_check(len(public) == 32 and len(helpers) == 2, "reference public/helper function count mismatch")

    grants_by_function: dict[str, int] = {name: 0 for name in names}
    current: str | None = None
    search_paths: dict[str, str] = {}
    for statement in statements:
        normalized = _normalize_sql(statement)
        upper = normalized.upper()
        if upper.startswith("CREATE FUNCTION "):
            current = _function_name(statement)
            surface = _anonymous_function_surface(statement)
            required = "(request_canonical bytea) RETURNS bytea LANGUAGE plpgsql SECURITY DEFINER SET search_path ="
            _static_check(required in surface, f"reference function {current} does not preserve bytea/SECURITY DEFINER surface")
            search = re.search(r"(?i)SET\s+search_path\s*=\s*(.*?)\s*AS\s+<BODY>", surface)
            _static_check(search is not None, f"reference function {current} lacks fixed search_path")
            search_value = search.group(1).strip()
            _static_check(bool(search_value), f"reference function {current} has empty search_path")
            _static_check(not re.search(r"\bpublic\b", search_value, re.IGNORECASE), f"reference function {current} search_path contains public")
            search_paths[current] = search_value
        elif current is not None and upper.startswith("GRANT EXECUTE ON FUNCTION "):
            match = re.match(r"(?i)GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+([^\s(]+)\(bytea\)", normalized)
            if match and match.group(1) in grants_by_function:
                grants_by_function[match.group(1)] += 1
    for name in names:
        if name in INTERNAL_HELPERS:
            _static_check(grants_by_function[name] == 0, f"internal helper {name} has GRANT EXECUTE")
        else:
            _static_check(grants_by_function[name] > 0, f"public entrypoint {name} has zero GRANT EXECUTE")
    stats["reference_functions"] = len(functions)
    stats["reference_public_functions"] = len(public)
    stats["reference_helper_functions"] = len(helpers)
    stats["reference_search_paths"] = len(search_paths)
    return _reference_function_inventories()


def _counter_difference_summary(expected: Counter, actual: Counter) -> str:
    missing = expected - actual
    extra = actual - expected
    pieces: list[str] = []
    if missing:
        pieces.append("missing=" + repr(list(missing.items())[:2]))
    if extra:
        pieces.append("extra=" + repr(list(extra.items())[:2]))
    return "; ".join(pieces)


def _inventory_statistics(inventory: Counter) -> dict[str, int]:
    result: dict[str, int] = {}
    for (kind, _value), count in inventory.items():
        result[kind] = result.get(kind, 0) + count
    return result


def _check_executable_equivalence(registry: StepRegistry, reference_functions: dict[str, Counter], stats: dict[str, int]) -> None:
    total_entries = 0
    object_totals: dict[str, int] = {}
    step_stats: list[str] = []
    for version in range(1, 6):
        expected = _inventory_sql(_reference_inner_sql(version))
        if version in FUNCTION_STEP_BINDINGS:
            for function_name in FUNCTION_STEP_BINDINGS[version]:
                expected.update(reference_functions[function_name])
        actual = _inventory_sql(registry.steps[version].buffer)
        _static_check(
            actual == expected,
            f"executable equivalence failed for {STEP_NAMES[version]}: {_counter_difference_summary(expected, actual)}",
        )
        entries = sum(actual.values())
        total_entries += entries
        step_objects = _inventory_statistics(actual)
        for kind, count in step_objects.items():
            object_totals[kind] = object_totals.get(kind, 0) + count
        step_stats.append(f"{version}:{entries}")
    stats["equivalence_steps"] = 5
    stats["equivalence_entries"] = total_entries
    for kind in sorted(object_totals):
        stats[f"equivalence_{kind}"] = object_totals[kind]
    stats["equivalence_step_entries"] = step_stats  # type: ignore[assignment]


def _function_body(statement: str) -> tuple[str, str]:
    match = re.search(r"(?is)\bAS\s+(\$[A-Za-z_][A-Za-z_0-9]*\$)", statement)
    if match is None:
        raise StaticCheckFailure("function lacks a dollar-quoted body")
    tag = match.group(1)
    end = statement.find(tag, match.end(1))
    if end < 0:
        raise StaticCheckFailure("function dollar-quoted body is unterminated")
    return tag, statement[match.end(1):end]


def _check_stub_shape(
    registry: StepRegistry,
    stats: dict[str, int],
    policy: VersionedStubPolicy = G1_FAIL_CLOSED_STUB_POLICY,
) -> None:
    bindings = dict(policy.function_bindings)
    _static_check(tuple(sorted(bindings)) == policy.versions, f"stub policy {policy.policy_id} binding versions mismatch")
    policy_names = tuple(name for names in bindings.values() for name in names)
    expected_count = len(policy_names)
    _static_check(len(set(policy_names)) == expected_count, f"stub policy {policy.policy_id} repeats a function")
    seen: dict[str, int] = {}
    grant_counts: dict[str, int] = {name: 0 for name in policy_names}
    for version in policy.versions:
        bound_names = bindings[version]
        statements = _split_sql_statements(registry.steps[version].buffer)
        functions = [statement for statement in statements if _normalize_sql(statement).upper().startswith("CREATE FUNCTION ")]
        names = [_function_name(statement) for statement in functions]
        _static_check(tuple(sorted(names)) == tuple(sorted(bound_names)), f"step {version} function binding mismatch")
        for statement in functions:
            name = _function_name(statement)
            seen[name] = version
            _static_check("$v29_ref$" not in statement, f"executable function {name} retains reference dollar quote")
            _static_check("v29 G0 contract reference only" not in statement, f"executable function {name} retains reference sentinel")
            tag, body = _function_body(statement)
            _static_check(tag == policy.dollar_quote_tag, f"executable function {name} uses wrong dollar quote tag")
            expected_body = (
                "\nBEGIN\n"
                f"  RAISE EXCEPTION '{policy.exception_prefix}: %', '{name}'\n"
                f"    USING ERRCODE = '{policy.error_code}';\n"
                "END;\n"
            )
            _static_check(body == expected_body, f"executable function {name} body is not the exact G1 fail-closed stub")
        for statement in statements:
            normalized = _normalize_sql(statement)
            if normalized.upper().startswith("GRANT EXECUTE ON FUNCTION "):
                match = re.match(r"(?i)GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+([^\s(]+)\(bytea\)", normalized)
                if match and match.group(1) in grant_counts:
                    grant_counts[match.group(1)] += 1
    _static_check(len(seen) == expected_count, f"executable SQL does not contain exactly {expected_count} unique function stubs")
    for name in policy_names:
        if name in policy.internal_helpers:
            _static_check(grant_counts[name] == 0, f"internal helper {name} executable SQL has GRANT EXECUTE")
        else:
            _static_check(grant_counts[name] > 0, f"public entrypoint {name} executable SQL has zero GRANT EXECUTE")
    stats["stub_functions"] = len(seen)
    stats["stub_dollar_quote_policy"] = len(seen)


def _check_step5_catalog_and_step6_absence(registry: StepRegistry, stats: dict[str, int]) -> None:
    step5 = registry.steps[5]
    statements = _split_sql_statements(step5.buffer)
    tables: set[str] = set()
    for statement in statements:
        normalized = _normalize_sql(statement)
        upper = normalized.upper()
        if upper.startswith("CREATE TABLE "):
            match = re.match(r"(?i)CREATE\s+TABLE\s+(v29_obs\.[^\s(]+)", normalized)
            if match:
                tables.add(match.group(1))
        _static_check(not upper.startswith("CREATE FUNCTION "), "step 5 creates a function")
    _static_check(
        tables == {
            "v29_obs.event_projection",
            "v29_obs.run_projection",
            "v29_obs.outbox_messages",
            "v29_obs.projection_checkpoints",
        },
        "step 5 v29_obs relation set is not exactly the four reference tables",
    )
    for statement in statements:
        normalized = _normalize_sql(statement)
        _static_check(
            not re.search(r"(?i)\bCREATE\s+TABLE\s+v29_obs\.(session_bindings|requests)\b", normalized),
            "step 5 creates authoritative session tables in v29_obs",
        )
        if normalized.upper().startswith("GRANT "):
            _static_check(
                not re.search(
                    r"(?i)\b(INSERT|UPDATE|DELETE|TRUNCATE)\b.*\bON\s+v29_cordis\.(session_bindings|requests)\b",
                    normalized,
                ),
                "step 5 grants v29_runtime write on Cordis session authority tables",
            )
    stats["step5_v29_obs_tables"] = len(tables)

    _static_check(6 not in registry.steps or registry.wasm_registrar_present, "step 6 executable buffer exists without wasm registrar")
    if not registry.wasm_registrar_present:
        _static_check(6 not in registry.steps, "G1 registry contains step 6 while wasm registrar is absent")
    executable_text = "\n".join(step.buffer for step in registry.steps.values() if step.version <= 5)
    _static_check(not re.search(r"(?i)CREATE\s+SCHEMA\s+pgagent_wasm\b", executable_text), "G1 executable SQL creates pgagent_wasm")
    # Later profiles may keep a v29/wasm tree on disk. The frozen G1 profile view
    # still contains exactly 1..5 and must not load the runtime successor or the
    # wasm admission step. The old directory-absence predicate is retired.
    _static_check(tuple(sorted(registry.steps)) == tuple(G1_REQUIRED_VERSIONS), "G1 profile registry is not exactly versions 1..5")
    _static_check(9 not in registry.steps, "version 9 must not be in the G1 profile registry")
    _static_check(13 not in registry.steps, "version 13 must not be in the G1 profile registry")
    _static_check(14 not in registry.steps, "version 14 must not be in the G1 profile registry")
    _static_check(15 not in registry.steps, "version 15 must not be in the G1 profile registry")
    stats["step6_executable_buffers"] = 0 if not registry.wasm_registrar_present else 1


def _check_forbidden_shapes(registry: StepRegistry, stats: dict[str, int]) -> None:
    for version in range(1, 6):
        step = registry.steps[version]
        raw = step.buffer
        sql = _strip_sql_comments(raw)
        upper = sql.upper()
        _static_check("docs/designs/v29-g0/sql" not in raw, f"step {version} execute buffer references reference SQL path")
        _static_check(not re.search(r"(?im)(?:^|\s)psql\s+-f\s+", sql), f"step {version} invokes psql -f")
        _static_check(not re.search(r"(?im)^\s*\\i\s+", sql), f"step {version} invokes psql include")
        _static_check("v29 G0 contract reference only" not in sql, f"step {version} retains reference sentinel")
        _static_check("$v29_ref$" not in sql, f"step {version} retains reference dollar quote")
        _static_check(not re.search(r"(?i)CREATE\s+OR\s+REPLACE", sql), f"step {version} contains CREATE OR REPLACE")
        _static_check(not re.search(r"(?i)CREATE\s+SCHEMA\s+v29_session\b", sql), f"step {version} creates v29_session")
        _static_check(not re.search(r"(?i)CREATE\s+SCHEMA\s+pgagent_wasm\b", sql), f"step {version} creates pgagent_wasm")
        _static_check(not re.search(r"(?im)^\s*CREATE\s+(?:TABLE|TYPE|FUNCTION)\s+[^\s;]*fakeledger", sql), f"step {version} creates FakeLedger")
        _static_check(not re.search(r"(?im)^\s*CREATE\s+(?:TABLE|TYPE|FUNCTION)\s+[^\s;]*permit", sql), f"step {version} creates permit object")
        _static_check(not re.search(r"(?i)INSERT\s+INTO\s+v29_migrations\.schema_migrations\b", sql), f"step {version} inserts its own migration marker")
        _static_check(not re.search(r"\b[0-9a-f]{64}\b", raw), f"step {version} hard-codes a SHA-256 digest")
        statements = _split_sql_statements(raw)
        for statement in statements:
            normalized_statement = _normalize_sql(statement)
            if normalized_statement.upper().startswith("CREATE TABLE V29_EXEC."):
                _static_check(
                    not re.search(r"(?i)REFERENCES\s+v29_cordis\.(effects|runs|episodes|fibers)\b", statement),
                    f"step {version} has v29_exec foreign key to Cordis lifecycle table",
                )
            first = normalized_statement.split(None, 1)[0].upper() if normalized_statement else ""
            _static_check(first not in {"BEGIN", "COMMIT", "START", "END"}, f"step {version} contains transaction control")
        if version == 5:
            _static_check(not re.search(r"(?i)CREATE\s+TABLE\s+v29_obs\.(session_bindings|requests)\b", sql), "step 5 creates forbidden authoritative session table")
    stats["forbidden_shape_steps"] = 5


def _check_path_and_buffer_discipline(registry: StepRegistry, stats: dict[str, int]) -> None:
    for version in range(1, 5):
        step = registry.steps[version]
        file_part = step.source.split("#", 1)[0]
        path = ROOT / file_part
        parent = (PACKAGE_ROOT / ("cordis" if version <= 2 else "exec")).resolve()
        _static_check(path.is_file(), f"step {version} executable source missing")
        _static_check(not path.is_symlink() and not _has_symlink_component(path), f"step {version} executable source symlink refused")
        try:
            path.resolve(strict=True).relative_to(parent)
        except ValueError:
            raise StaticCheckFailure(f"step {version} executable source escapes its package directory")
        _static_check(step.digest == _sha256_text(step.buffer), f"step {version} digest does not cover the exact execute buffer")
    step5 = registry.steps[5]
    _static_check(step5.source == "v29/migrations.py#0005_runtime_projection", "step 5 source is not the embedded migrations.py constant")
    _static_check(step5.digest == _sha256_text(step5.buffer), "step 5 digest does not cover the exact execute buffer")
    stats["path_hygiene_steps"] = 5
    stats["digest_preimage_steps"] = 5


def _scan_secret_shapes(text: str, label: str) -> None:
    lowered = text.lower()
    forbidden_patterns = (
        r"postgresql://",
        r"postgres://",
        r"\bpassword\s*=",
        r"\bhostaddr\s*=",
        r"\bservice\s*=",
        r"\bhost\s*=",
        r"authorization\s*:",
        r"authorization\s+bearer\s+",
        r"\bbearer\s+[a-z0-9._\-]+",
        r"\bapi[_-]?key\s*=",
        r"\bsk-[a-z0-9]",
        r"\bdsn\b",
    )
    for pattern in forbidden_patterns:
        _static_check(re.search(pattern, lowered) is None, f"secret scan failed for {label}: {pattern}")


def _check_secret_scan_and_single_loader(registry: StepRegistry, stats: dict[str, int]) -> None:
    for version in range(1, 6):
        _scan_secret_shapes(_strip_sql_comments(registry.steps[version].buffer), f"step {version} executable SQL")
    python_hits = sorted(
        str(path.relative_to(ROOT))
        for path in PACKAGE_ROOT.rglob("*.py")
        if re.search(r"^\s*(import|from)\s+psycopg2\b", path.read_text(encoding="utf-8"), re.MULTILINE)
    )
    # The crash-recovery child is a test-only subprocess that must open its own
    # driver connection; the production loader remains v29/migrations.py.
    allowed_loaders = ["v29/migrations.py", "v29/tests/_crash_child.py"]
    _static_check(python_hits == allowed_loaders, f"single psycopg2 loader violation: {python_hits}")
    stats["secret_scan_documents"] = 5
    stats["single_loader_hits"] = len(python_hits)


def _check_static() -> None:
    """Run the complete no-connect §8.1 preflight and print deterministic statistics."""
    stats: dict[str, Any] = {}
    _run_freeze_validation(stats)
    try:
        _authoritative_section10_schema_text_digest()
    except MigrationConfigurationError as exc:
        raise StaticCheckFailure(str(exc)) from exc
    reference_functions = _check_reference_shape(stats)
    try:
        # The §8.1 static preflight is the frozen G1 profile view.  Loading it
        # explicitly keeps every G1 invariant byte-identical even when the live
        # tree also registers later-gate versions (for example G2 version 7).
        registry = _load_step_registry(profile="g1")
        _validate_g1_acl_lineage_constants(registry)
    except MigrationConfigurationError as exc:
        raise StaticCheckFailure(str(exc)) from exc
    _static_check(not registry.runtime_registrar_present, "runtime registrar must be absent in the G1 tree")
    _static_check(not registry.wasm_registrar_present, "wasm registrar must be absent in the G1 tree")
    _check_executable_equivalence(registry, reference_functions, stats)
    executable_inventory = _expected_live_inventory(registry)
    default_acl_entries = executable_inventory["default_acl_revokes"]
    stats["default_acl_schema_table_revokes"] = sum(1 for row in default_acl_entries if row.schema is not None and row.object_type == "table")
    stats["default_acl_global_function_revokes"] = sum(1 for row in default_acl_entries if row.schema is None and row.object_type == "function")
    _check_stub_shape(registry, stats)
    _check_step5_catalog_and_step6_absence(registry, stats)
    _check_forbidden_shapes(registry, stats)
    _check_path_and_buffer_discipline(registry, stats)
    _check_secret_scan_and_single_loader(registry, stats)

    step_entries = ",".join(stats["equivalence_step_entries"])
    print("static_preflight=pass")
    print(
        "freeze=pass artifacts={artifacts} companions={companions} validator_runs={validator_runs}".format(
            artifacts=stats["freeze_artifacts"],
            companions=stats["companion_digests"],
            validator_runs=stats["validator_runs"],
        )
    )
    print(
        "reference_shape=pass files={files} functions={functions} public={public} helpers={helpers} search_paths={search}".format(
            files=stats["reference_migration_files"],
            functions=stats["reference_functions"],
            public=stats["reference_public_functions"],
            helpers=stats["reference_helper_functions"],
            search=stats["reference_search_paths"],
        )
    )
    print(
        "executable_equivalence=pass steps={steps} entries={entries} by_step={by_step} schemas={schemas} roles={roles} tables={tables} indexes={indexes} constraints={constraints} inserts={inserts} owners={owners} grants={grants} revokes={revokes} functions={functions}".format(
            steps=stats["equivalence_steps"],
            entries=stats["equivalence_entries"],
            by_step=step_entries,
            schemas=stats.get("equivalence_schema", 0),
            roles=stats.get("equivalence_role", 0),
            tables=stats.get("equivalence_table", 0),
            indexes=stats.get("equivalence_index", 0),
            constraints=stats.get("equivalence_constraint", 0),
            inserts=stats.get("equivalence_insert", 0),
            owners=stats.get("equivalence_owner", 0),
            grants=stats.get("equivalence_grant", 0),
            revokes=stats.get("equivalence_revoke", 0),
            functions=stats.get("equivalence_function", 0),
        )
    )
    print(
        "policy=pass stubs={stubs} dollar_quotes={quotes} step5_tables={step5_tables} step6_buffers={step6_buffers} forbidden_steps={forbidden}".format(
            stubs=stats["stub_functions"],
            quotes=stats["stub_dollar_quote_policy"],
            step5_tables=stats["step5_v29_obs_tables"],
            step6_buffers=stats["step6_executable_buffers"],
            forbidden=stats["forbidden_shape_steps"],
        )
    )
    print(
        "hygiene=pass path_steps={paths} digest_steps={digests} secret_documents={secrets} single_loader_hits={loader} vectors_pass=0".format(
            paths=stats["path_hygiene_steps"],
            digests=stats["digest_preimage_steps"],
            secrets=stats["secret_scan_documents"],
            loader=stats["single_loader_hits"],
        )
    )


def _declared_stub_names() -> frozenset[str]:
    """Qualified names of the declared G1 stub replacements across the later gates."""
    names: set[str] = set()
    try:
        manifest = _load_g2_guarded_ddl_manifest()
    except MigrationConfigurationError:
        manifest = None
    if manifest is not None:
        names |= {"v29_cordis." + str(name) for name in (manifest.get("stub_replacements") or [])}
    exec_manifest_path = PACKAGE_ROOT / "exec/guarded_exec_manifest.json"
    if exec_manifest_path.is_file():
        exec_manifest = json.loads(exec_manifest_path.read_text())
        names |= {str(name) for name in (exec_manifest.get("replaces_all") or [])}
    try:
        runtime_manifest = _load_g4_guarded_ddl_manifest()
    except MigrationConfigurationError:
        runtime_manifest = None
    if runtime_manifest is not None:
        names |= {"v29_cordis." + str(name) for name in (runtime_manifest.get("stub_replacements") or [])}
    return frozenset(names)


def _g4r_excluded_object_functions(version: int) -> frozenset[str]:
    """Replaced functions already owned by step 9 that step 13 must not probe."""
    if version == 13:
        return G4R_REPLACEMENT_FUNCTIONS
    return frozenset()


def _harness_excluded_object_functions(version: int) -> frozenset[str]:
    """Replaced validator already owned by step 7 that step 18 must not probe."""
    if version == 18:
        return G5H_HARNESS_REPLACEMENT_FUNCTIONS
    return frozenset()


PARSER_V2_REPLACEMENT_FUNCTIONS = frozenset({
    "pgagent_wasm.artifact_admit",
    "pgagent_wasm.artifact_admission_rules",
    "pgagent_wasm.expected_contract_register",
    "pgagent_wasm.record_rejection",
})


def _parser_v2_excluded_object_functions(version: int) -> frozenset[str]:
    """Replaced admission functions already owned by step 14 that step 25 must not probe.

    Step 25 is a pure successor: it re-creates four functions that step 14 owns
    and re-declares five table CHECK constraints. None of those is a new object,
    so the "objects present without a marker" probe must not treat step 25 as
    already applied.
    """
    if version == PARSER_V2_GUARDED_STEP_VERSION:
        return PARSER_V2_REPLACEMENT_FUNCTIONS
    return frozenset()


HOST_ADMISSION_REPLACEMENT_FUNCTIONS = frozenset({
    "pgagent_wasm.classify_declaration",
    "pgagent_wasm.record_rejection",
    "pgagent_wasm.artifact_admit",
    "pgagent_wasm.admission_binding",
})


def _host_admission_excluded_object_functions(version: int) -> frozenset[str]:
    """Step 27 replaces existing step 14/25 functions; only host helpers are new."""
    if version == 27:
        return HOST_ADMISSION_REPLACEMENT_FUNCTIONS
    return frozenset()


ASYNC_ADMISSION_REPLACEMENT_FUNCTIONS = frozenset({
    "pgagent_wasm.classify_declaration",
    "pgagent_wasm.record_rejection",
    "pgagent_wasm.artifact_admit",
    "pgagent_wasm.admission_binding",
    "v29_cordis.wasm_artifact_approve",
    "v29_cordis.wasm_artifact_approval_require",
    "v29_cordis.wasm_artifact_approve_for_execution",
    "v29_cordis.wasm_execution_share_lock",
    "v29_cordis.wasm_artifact_approval_supersede",
})


def _async_admission_excluded_object_functions(version: int) -> frozenset[str]:
    """Step 34 replaces existing step 14/15 functions; only async helpers are new."""
    if version == 34:
        return ASYNC_ADMISSION_REPLACEMENT_FUNCTIONS
    return frozenset()


def _object_names(step: ExecutableStep, exclude_functions: frozenset[str] = frozenset()) -> dict[str, tuple[str, ...]]:
    schemas: list[str] = []
    roles: list[str] = []
    tables: list[str] = []
    functions: list[str] = []
    for statement in _split_sql_statements(step.buffer):
        normalized = _normalize_sql(statement)
        upper = normalized.upper()
        if upper.startswith("CREATE SCHEMA "):
            match = re.match(r"(?i)CREATE\s+SCHEMA\s+([^\s;]+)", normalized)
            if match:
                schemas.append(match.group(1))
        elif upper.startswith("CREATE ROLE "):
            match = re.match(r"(?i)CREATE\s+ROLE\s+([^\s;]+)", normalized)
            if match:
                roles.append(match.group(1))
        elif upper.startswith("CREATE TABLE "):
            match = re.match(r"(?i)CREATE\s+TABLE\s+([^\s(]+)", normalized)
            if match:
                tables.append(match.group(1))
        elif upper.startswith(("CREATE FUNCTION ", "CREATE OR REPLACE FUNCTION ")):
            name = _function_name(statement)
            # A declared G1 stub replacement is not a new object of this version:
            # it already exists from the baseline step, so it must not participate
            # in the "objects present without a marker" probe.
            if name not in exclude_functions:
                functions.append(name)
    return {
        "schemas": tuple(sorted(set(schemas))),
        "roles": tuple(sorted(set(roles))),
        "tables": tuple(sorted(set(tables))),
        "functions": tuple(sorted(set(functions))),
    }


def _schema_migrations_exists(cursor) -> bool:
    cursor.execute("SELECT to_regclass(%s)", ("v29_migrations.schema_migrations",))
    return cursor.fetchone()[0] is not None


def _ledger_rows(cursor) -> list[tuple[int, str, str]]:
    if not _schema_migrations_exists(cursor):
        return []
    cursor.execute("SELECT version, name, digest FROM v29_migrations.schema_migrations ORDER BY version")
    return [(int(version), str(name), str(digest)) for version, name, digest in cursor.fetchall()]


def _normalize_g1_marker_tuple(rows: Iterable[object]) -> tuple[G1AclLineageRow, ...] | None:
    normalized: list[G1AclLineageRow] = []
    try:
        for value in rows:
            if isinstance(value, G1AclLineageRow):
                version, name, digest = value.version, value.name, value.digest
            elif isinstance(value, (tuple, list)) and len(value) == 3:
                version, name, digest = value
            else:
                return None
            if type(version) is not int or type(name) is not str or type(digest) is not str:
                return None
            if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
                return None
            normalized.append(G1AclLineageRow(version, name, digest))
    except TypeError:
        return None
    return tuple(sorted(normalized, key=lambda row: row.version))


def _canonical_marker_rows(rows: Iterable[object]) -> list[dict[str, Any]]:
    normalized = _normalize_g1_marker_tuple(rows)
    if normalized is None:
        raise MigrationConfigurationError("marker tuple is malformed")
    return [
        {"version": row.version, "name": row.name, "digest": row.digest}
        for row in normalized
    ]


def _g1_marker_tuple_digest(rows: Iterable[object]) -> str:
    return hashlib.sha256(canonical_json_bytes({"marker_tuple": _canonical_marker_rows(rows)})).hexdigest()


def _classify_g1_acl_lineage(rows: Iterable[object]) -> str:
    normalized = _normalize_g1_marker_tuple(rows)
    if normalized is None:
        return "unknown"
    if normalized == G1_ACL_CURRENT_TUPLE:
        return "current"
    if normalized == G1_ACL_LEGACY_TUPLE:
        return "legacy"
    if len(normalized) != 5 or tuple(row.version for row in normalized) != (1, 2, 3, 4, 5):
        return "unknown"
    if tuple(row.name for row in normalized) != tuple(row.name for row in G1_ACL_CURRENT_TUPLE):
        return "unknown"
    saw_current = False
    saw_legacy = False
    for row, current, legacy in zip(normalized, G1_ACL_CURRENT_TUPLE, G1_ACL_LEGACY_TUPLE):
        if row.digest == current.digest:
            saw_current = True
        elif row.digest == legacy.digest:
            saw_legacy = True
        else:
            return "unknown"
    return "mixed" if saw_current and saw_legacy else "unknown"


def _validate_g1_acl_lineage_constants(registry: StepRegistry) -> None:
    actual = tuple(
        G1AclLineageRow(version, registry.steps[version].name, registry.steps[version].digest)
        for version in G1_REQUIRED_VERSIONS
    )
    if actual != G1_ACL_CURRENT_TUPLE:
        raise MigrationConfigurationError("hard-coded current G1 ACL lineage tuple does not match executable step digests")
    if G1_ACL_LINEAGE_V1.get("current") != G1_ACL_CURRENT_TUPLE or G1_ACL_LINEAGE_V1.get("legacy") != G1_ACL_LEGACY_TUPLE:
        raise MigrationConfigurationError("G1 ACL lineage mapping does not contain exactly the ordered current and legacy tuples")


def _target_pseudonym(cursor) -> str:
    cursor.execute("SELECT current_database()")
    database_name = str(cursor.fetchone()[0])
    return hashlib.sha256(b"v29.g1.target-pseudonym.v1\x00" + database_name.encode("utf-8")).hexdigest()


_FUNCTION_NAME_PRESENT_SQL = (
    "SELECT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
    "WHERE n.nspname = split_part(%s, '.', 1) AND p.proname = split_part(%s, '.', 2))"
)


def _function_present(cursor, function: str, *, loose_signature: bool) -> bool:
    cursor.execute("SELECT to_regprocedure(%s)", (function + "(bytea)",))
    if cursor.fetchone()[0] is not None:
        return True
    if not loose_signature:
        return False
    cursor.execute(_FUNCTION_NAME_PRESENT_SQL, (function, function))
    return bool(cursor.fetchone()[0])


def _objects_present(cursor, objects: Mapping[str, tuple[str, ...]], *, loose_function_signature: bool = False) -> bool:
    for schema in objects["schemas"]:
        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = %s)", (schema,))
        if cursor.fetchone()[0]:
            return True
    for role in objects["roles"]:
        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s)", (role,))
        if cursor.fetchone()[0]:
            return True
    for table in objects["tables"]:
        cursor.execute("SELECT to_regclass(%s)", (table,))
        if cursor.fetchone()[0] is not None:
            return True
    for function in objects["functions"]:
        if _function_present(cursor, function, loose_signature=loose_function_signature):
            return True
    return False


def _required_objects_missing(
    cursor,
    objects: Mapping[str, tuple[str, ...]],
    *,
    loose_function_signature: bool = False,
) -> list[str]:
    missing: list[str] = []
    for schema in objects["schemas"]:
        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = %s)", (schema,))
        if not cursor.fetchone()[0]:
            missing.append("schema:" + schema)
    for role in objects["roles"]:
        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s)", (role,))
        if not cursor.fetchone()[0]:
            missing.append("role:" + role)
    for table in objects["tables"]:
        cursor.execute("SELECT to_regclass(%s)", (table,))
        if cursor.fetchone()[0] is None:
            missing.append("table:" + table)
    for function in objects["functions"]:
        if not _function_present(cursor, function, loose_signature=loose_function_signature):
            missing.append("function:" + function)
    return missing


def _registered_dependency_map(registry: StepRegistry) -> dict[int, tuple[int, ...]]:
    dependencies: dict[int, tuple[int, ...]] = {}
    for version in registry.steps:
        entry = MIGRATION_CATALOG.get(version)
        if entry is None:
            raise MigrationApplyError("unknown_higher_version", f"registry contains unknown version {version}")
        declaration = registry.declarations.get(version)
        depends_on = entry.depends_on if declaration is None else declaration.depends_on
        if depends_on != entry.depends_on:
            raise MigrationApplyError("invalid_registry", f"registry dependency declaration mismatch for version {version}")
        dependencies[version] = depends_on
    return dependencies


def _application_order(registry: StepRegistry, committed: Iterable[int] = (), *, include_deferred: bool = False) -> tuple[int, ...]:
    dependencies = _registered_dependency_map(registry)
    available = set(committed)
    pending = set(registry.steps) - available
    if not include_deferred:
        pending = {version for version in pending if not MIGRATION_CATALOG[version].deferred}
    order: list[int] = []
    while pending:
        ready = sorted(
            version
            for version in pending
            if all(dependency in available for dependency in dependencies[version])
        )
        if not ready:
            blocked = {
                version: [dependency for dependency in dependencies[version] if dependency not in available]
                for version in sorted(pending)
            }
            raise MigrationApplyError("missing_dependency", f"registered migration dependencies are not satisfied: {blocked}")
        version = ready[0]
        order.append(version)
        available.add(version)
        pending.remove(version)
    return tuple(order)


def _validate_ledger(cursor, registry: StepRegistry) -> list[tuple[int, str, str]]:
    rows = _ledger_rows(cursor)
    if _classify_g1_acl_lineage(rows) == "legacy":
        raise MigrationApplyError("legacy_lineage", "complete legacy G1 ACL lineage requires forward correction and is never current")
    row_versions = [row[0] for row in rows]
    for version, _name, _digest in rows:
        entry = MIGRATION_CATALOG.get(version)
        if entry is None:
            raise MigrationApplyError("unknown_higher_version", f"ledger contains version {version}")
        if version not in registry.steps:
            if entry.deferred:
                raise MigrationApplyError("deferred_unregistered", f"ledger contains deferred version {version} without its registrar")
            raise MigrationApplyError("missing_registrar", f"ledger contains version {version} without its registrar")
        step = registry.steps[version]
        row = next(row for row in rows if row[0] == version)
        if row[1] != step.name or row[2] != step.digest:
            raise MigrationApplyError("digest_mismatch", f"ledger row {version} does not match executable step digest")
    if len(row_versions) != len(set(row_versions)):
        raise MigrationApplyError("partial_marker", "ledger contains duplicate versions")
    prefix_versions = sorted(version for version in row_versions if version in G1_REQUIRED_VERSIONS)
    if prefix_versions != list(range(1, len(prefix_versions) + 1)):
        raise MigrationApplyError("partial_marker", f"ledger versions {prefix_versions} are not a prefix of 1..5")
    if 6 in row_versions and prefix_versions != list(G1_REQUIRED_VERSIONS):
        raise MigrationApplyError("partial_marker", "version 6 is marked before the 1..5 prefix")

    marked = set(row_versions)
    for version in sorted(marked):
        entry = MIGRATION_CATALOG[version]
        missing_dependencies = [dependency for dependency in entry.depends_on if dependency not in marked]
        if missing_dependencies:
            raise MigrationApplyError(
                "missing_dependency",
                f"ledger version {version} misses dependency markers {missing_dependencies}",
            )
    for version in sorted(marked):
        if version in registry.steps:
            missing = _required_objects_missing(
                cursor,
                _object_names(
                    registry.steps[version],
                    _declared_stub_names()
                    | _g4r_excluded_object_functions(version)
                    | _harness_excluded_object_functions(version)
                    | _parser_v2_excluded_object_functions(version)
                    | _host_admission_excluded_object_functions(version)
                    | _async_admission_excluded_object_functions(version),
                ),
                loose_function_signature=version > 5,
            )
            if missing:
                raise MigrationApplyError("object_missing", f"marked version {version} lacks required objects {missing[:3]}")
            if version == 13:
                _validate_g4r_marked_catalog(cursor, registry.steps[version])
            if version == 18:
                _validate_harness_marked_catalog(cursor, registry.steps[version])
            if version == 19:
                _validate_episode_marked_catalog(cursor, registry.steps[version])
            if version == 20:
                _validate_cleanup_debt_marked_catalog(cursor, registry.steps[version])
            if version == 30:
                _validate_terminal_seal_marked_catalog(cursor, registry.steps[version])
            if version == 31:
                _validate_native_service_marked_catalog(cursor, registry.steps[version])
            if version == 34:
                _validate_async_marked_catalog(cursor, registry.steps[version])
            if version == 35:
                _validate_async_executor_marked_catalog(cursor, registry.steps[version])
            if version == 36:
                _validate_async_child_marked_catalog(cursor, registry.steps[version])
    for version in sorted(registry.steps):
        if version not in marked:
            if _objects_present(
                cursor,
                _object_names(
                    registry.steps[version],
                    _declared_stub_names()
                    | _g4r_excluded_object_functions(version)
                    | _harness_excluded_object_functions(version)
                    | _parser_v2_excluded_object_functions(version)
                    | _host_admission_excluded_object_functions(version)
                    | _async_admission_excluded_object_functions(version),
                ),
                loose_function_signature=version > 5,
            ):
                raise MigrationApplyError("object_without_marker", f"objects for unmarked version {version} are already present")
    return rows


def _validate_cross_schema_dependency(cursor, version: int) -> None:
    if version >= 3:
        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'v29_cordis')")
        if not cursor.fetchone()[0]:
            raise MigrationApplyError("missing_dependency", f"step {version} requires schema v29_cordis")
    if version == 5:
        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'v29_runtime')")
        if not cursor.fetchone()[0]:
            raise MigrationApplyError("missing_dependency", "step 5 requires role v29_runtime")
    if version in (14, 15):
        for role_name in ("v29_wasm_extension_owner", "v29_wasm_executor", "v29_cordis_executor"):
            cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s)", (role_name,))
            if not cursor.fetchone()[0]:
                raise MigrationApplyError("missing_dependency", f"step {version} requires role {role_name}")
    if version == 17:
        for role_name in ("v29_cordis_executor", "v29_runtime", "v29_readonly"):
            cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s)", (role_name,))
            if not cursor.fetchone()[0]:
                raise MigrationApplyError("missing_dependency", f"step {version} requires role {role_name}")
    if version == 18:
        for role_name in ("v29_cordis_executor", "v29_runtime", "v29_readonly"):
            cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s)", (role_name,))
            if not cursor.fetchone()[0]:
                raise MigrationApplyError("missing_dependency", f"step {version} requires role {role_name}")
    if version == 19:
        for role_name in ("v29_cordis_executor", "v29_runtime", "v29_readonly"):
            cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s)", (role_name,))
            if not cursor.fetchone()[0]:
                raise MigrationApplyError("missing_dependency", f"step {version} requires role {role_name}")
        cursor.execute("SELECT to_regclass('v29_cordis.episodes')")
        if cursor.fetchone()[0] is None:
            raise MigrationApplyError("missing_dependency", "step 19 requires the v29_cordis.episodes table")
    if version == 26:
        for role_name in ("v29_wasm_extension_owner", "v29_wasm_executor", "v29_loader_admin", "v29_readonly"):
            cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s)", (role_name,))
            if not cursor.fetchone()[0]:
                raise MigrationApplyError("missing_dependency", f"step {version} requires role {role_name}")
        cursor.execute("SELECT to_regprocedure('pgagent_wasm.execute_step(bytea)')")
        if cursor.fetchone()[0] is None:
            raise MigrationApplyError("missing_dependency", "step 26 requires the core execute_step entry")
    if version == 20:
        for role_name in ("v29_cordis_executor", "v29_runtime", "v29_readonly"):
            cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s)", (role_name,))
            if not cursor.fetchone()[0]:
                raise MigrationApplyError("missing_dependency", f"step 20 requires role {role_name}")
        for table in ("v29_cordis.episodes", "v29_cordis.contributions", "v29_cordis.effects",
                      "v29_cordis.runs", "v29_cordis.debts"):
            cursor.execute("SELECT to_regclass(%s)", (table,))
            if cursor.fetchone()[0] is None:
                raise MigrationApplyError("missing_dependency", f"step 20 requires the {table} table")


def _validate_ledger_readonly(connection, registry: StepRegistry) -> list[tuple[int, str, str]]:
    try:
        with connection.cursor() as cursor:
            return _validate_ledger(cursor, registry)
    finally:
        connection.rollback()


_POST_G1_NONFUNCTION_STATEMENT_PREFIXES = (
    "ALTER DEFAULT PRIVILEGES ",
    "ALTER SEQUENCE ",
    "ALTER TABLE ",
    "COMMENT ON ",
    "CREATE INDEX ",
    "CREATE ROLE ",
    "CREATE SCHEMA ",
    "CREATE SEQUENCE ",
    "CREATE TABLE ",
    "CREATE TYPE ",
    "CREATE UNIQUE INDEX ",
    "DELETE ",
    "GRANT ",
    "INSERT ",
    "REVOKE ",
    "UPDATE ",
)


def _post_g1_payload_requires_guard(sql: str) -> bool:
    statements = [statement for statement in _split_sql_statements(sql) if _normalize_sql(statement)]
    if not statements:
        return True
    for statement in statements:
        normalized = _normalize_sql(statement)
        upper = normalized.upper()
        if re.match(r"^CREATE\s+(?:OR\s+REPLACE\s+)?(?:FUNCTION|PROCEDURE)\s+", upper):
            return True
        if upper.startswith(("DO ", "CALL ", "EXECUTE ", "CREATE OR REPLACE ")):
            return True
        if re.match(r"^CREATE\s+(?:(?:TEMP|TEMPORARY|UNLOGGED)\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[^\s(]+\s+AS\b", upper):
            return True
        if not any(upper.startswith(prefix) for prefix in _POST_G1_NONFUNCTION_STATEMENT_PREFIXES):
            return True
    return False


def _apply_one_step(
    connection,
    registry: StepRegistry,
    step: ExecutableStep,
    before_marker_insert: Callable[[Any, ExecutableStep], None] | None = None,
) -> bool:
    applied = False
    with connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", (ADVISORY_LOCK_KEY,))
            cursor.execute("SET LOCAL lock_timeout = '5s'")
            cursor.execute("SET LOCAL statement_timeout = '60s'")
            rows = _validate_ledger(cursor, registry)
            committed = {row[0] for row in rows}
            if step.version not in committed:
                _validate_cross_schema_dependency(cursor, step.version)
                if step.version == 13:
                    # Step 13 is guarded unconditionally: even a variant with every
                    # function removed must not fall into the non-function exemption.
                    _validate_g4r_guarded_step(step)
                elif step.version == 14:
                    # Step 14 is guarded unconditionally. The wasm scanner, not the
                    # v29_-only scanner, is what makes an empty observed set fail
                    # when pgagent_wasm functions are present.
                    _validate_g5_guarded_step(step)
                elif step.version == 15:
                    # Step 15 is guarded on its own manifest. Do not send CREATE
                    # EXTENSION through the G2 function guard.
                    _validate_g5_executor_step(step)
                elif step.version == 17:
                    # Step 17 is guarded unconditionally. Even a variant with every
                    # function removed must not fall into the non-function exemption.
                    _validate_stream_guarded_step(step)
                elif step.version == 18:
                    # Step 18 is guarded unconditionally. Even a variant with every
                    # function removed must not fall into the non-function exemption.
                    _validate_harness_guarded_step(step)
                elif step.version == 19:
                    # Step 19 is guarded unconditionally. Even a variant with every
                    # function or table statement removed must not fall into the
                    # non-function exemption.
                    _validate_episode_guarded_step(step)
                elif step.version == 20:
                    # Step 20 is guarded unconditionally. Even a variant with the
                    # function statement removed must not fall into the
                    # non-function exemption.
                    _validate_cleanup_debt_guarded_step(step)
                elif step.version == 21:
                    # Step 21 is guarded unconditionally. It owns the only durable
                    # Harness event binding table and its two narrow functions.
                    _validate_binding_guarded_step(step)
                elif step.version == 22:
                    # Step 22 owns the two additive runtime prerequisite functions.
                    _validate_r2_guarded_step(step)
                elif step.version == 23:
                    # Step 23 owns the additive install artifact binding.
                    _validate_install_binding_guarded_step(step)
                elif step.version == 24:
                    # Step 24 owns the additive last-claim-owner column/trigger.
                    _validate_claim_owner_guarded_step(step)
                elif step.version == 25:
                    # Step 25 is the parser-v2 successor of the G5 chain. It is
                    # guarded unconditionally against its own manifest and it
                    # re-verifies that the step 14/15/16 frozen surface is
                    # byte-identical before it runs.
                    _validate_parser_v2_guarded_step(step)
                elif step.version == 26:
                    # Step 26 is the additive, default-closed G7 host import
                    # catalog. It is guarded unconditionally against its own
                    # manifest, which re-verifies every predecessor byte.
                    _validate_host_import_guarded_step(step)
                elif step.version == 27:
                    # Step 27 is the additive host admission/approval successor.
                    _validate_host_admission_guarded_step(step)
                elif step.version == 28:
                    # Step 28 is the additive execution identity successor.
                    _validate_host_identity_guarded_step(step)
                elif step.version == 29:
                    # Step 29 owns the additive model-text append entrypoint. It
                    # is guarded unconditionally against the fixed byte pin so a
                    # functionless or widened variant can never be admitted.
                    _validate_model_text_guarded_step(step)
                elif step.version == 30:
                    # Step 30 owns the single terminal-seal trigger. It is
                    # guarded unconditionally against the fixed byte pin so a
                    # triggerless variant, a second trigger, an added grant or a
                    # reverse-order advisory lock can never be admitted.
                    _validate_terminal_seal_guarded_step(step)
                elif step.version == 31:
                    # Step 31 owns the G10 native_service lane. It is guarded
                    # unconditionally against the fixed byte pin: exactly six
                    # tables, twenty-one functions, one effects settlement guard
                    # trigger, the strict-superset install CHECK and the frozen
                    # controlled-role grant matrix.
                    _validate_native_service_guarded_step(step)
                elif step.version == 32:
                    # Step 32 owns the additive lossy stream wake hint. It is
                    # guarded unconditionally against the fixed byte pin: one
                    # fail-open trigger function, one AFTER INSERT trigger on
                    # run_stream_entries, no lock, no table write, no grant.
                    _validate_stream_wake_guarded_step(step)
                elif step.version == 33:
                    # Step 33 owns the additive final-only R1 replacement fact.
                    # It is guarded unconditionally against the fixed byte pin:
                    # one SELECT-only table, one same-transaction trigger and no
                    # second text/entry/sequence.
                    _validate_model_text_final_guarded_step(step)
                elif step.version == 34:
                    # Step 34 is the G9-1 async admission-only successor. It is
                    # guarded against its own byte pin and never rewrites the old
                    # approval/execution functions.
                    _validate_async_admission_guarded_step(step)
                elif step.version == 35:
                    # Step 35 is the G9-2 async execution gate. It is guarded
                    # against its own file pin and may only install the single
                    # execute_async_step SQL entry.
                    _validate_async_executor_guarded_step(step)
                elif step.version == 36:
                    # Step 36 is the additive profile-v2 child successor; its
                    # tables, pins and entry are pinned by its own manifest.
                    _validate_async_child_guarded_step(step)
                elif step.version > 5 and _post_g1_payload_requires_guard(step.buffer):
                    if step.version in {8, 10, 11}:
                        _validate_g3_guarded_step(step)
                    elif step.version == 9:
                        _validate_g4_guarded_step(step)
                    elif step.version == 12:
                        _validate_g4v2_guarded_step(step)
                    else:
                        _validate_g2_guarded_step(step)
                if step.version == 13:
                    _validate_g4r_step9_predecessor(cursor, step)
                if step.version == 18:
                    _validate_harness_predecessor(cursor, step)
                if step.version == 34:
                    # g9-only provisioning: verify step 28, the installed
                    # extension version and the staged 1.0.0->1.1.0 scripts,
                    # upgrade once in this same transaction, then run the
                    # admission-only SQL. The SQL itself never alters the
                    # extension. A marked step 34 never re-enters this path.
                    _provision_async_extension(cursor, registry)
                if step.version == 35:
                    # G9-2 provisioning: require committed 28/34, verify the
                    # 1.2.0 scripts and library staging, then upgrade the
                    # extension to 1.2.0 in this same transaction.
                    _provision_async_executor(cursor, registry)
                if step.version == 36:
                    _provision_async_child(cursor, registry)
                cursor.execute(step.buffer)
                if step.version == 34:
                    _validate_async_marked_catalog(cursor, step)
                if step.version == 35:
                    _validate_async_executor_marked_catalog(cursor, step)
                if step.version == 36:
                    _validate_async_child_marked_catalog(cursor, step)
                if step.version == 13:
                    _validate_g4r_marked_catalog(cursor, step)
                if step.version == 18:
                    _validate_harness_marked_catalog(cursor, step)
                if step.version == 19:
                    _validate_episode_marked_catalog(cursor, step)
                if step.version == 20:
                    _validate_cleanup_debt_marked_catalog(cursor, step)
                if step.version == 25:
                    _validate_parser_v2_marked_catalog(cursor, step)
                if step.version == 26:
                    _validate_host_import_marked_catalog(cursor, step)
                if step.version == 30:
                    _validate_terminal_seal_marked_catalog(cursor, step)
                if step.version == 31:
                    _validate_native_service_marked_catalog(cursor, step)
                if step.version == 32:
                    _validate_stream_wake_marked_catalog(cursor, step)
                if step.version == 33:
                    _validate_model_text_final_marked_catalog(cursor, step)
                if before_marker_insert is not None:
                    before_marker_insert(cursor, step)
                cursor.execute(
                    "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (%s, %s, %s)",
                    (step.version, step.name, step.digest),
                )
                applied = True
    if not applied:
        return False
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT digest FROM v29_migrations.schema_migrations WHERE version = %s", (step.version,))
            row = cursor.fetchone()
    finally:
        connection.rollback()
    if row is None or row[0] != step.digest:
        raise MigrationApplyError("digest_mismatch", f"post-commit ledger digest mismatch for version {step.version}")
    return True


def _apply_registered_steps(
    connection,
    registry: StepRegistry,
    *,
    requested_version: int | None = None,
    before_marker_insert: Callable[[Any, ExecutableStep], None] | None = None,
) -> list[int]:
    applied: list[int] = []
    if set(registry.steps) & {34, 35, 36} and registry.profile != "g9":
        raise MigrationApplyError(
            "profile_required",
            "step 34 is g9-only and cannot be applied or marked by the current profile",
        )
    rows = _validate_ledger_readonly(connection, registry)
    committed = {row[0] for row in rows}
    if requested_version is not None:
        entry = MIGRATION_CATALOG.get(requested_version)
        if entry is None:
            raise MigrationApplyError("unknown_higher_version", f"requested version {requested_version}")
        if requested_version in committed:
            return []
        if requested_version not in registry.steps:
            if entry.deferred:
                raise MigrationApplyError("deferred_unregistered", f"version {requested_version} requested without its registrar")
            raise MigrationApplyError("missing_registrar", f"version {requested_version} requested without its registrar")
        planned = _application_order(registry, committed, include_deferred=entry.deferred)
        if not planned or planned[0] != requested_version:
            expected_next = planned[0] if planned else "none"
            raise MigrationApplyError(
                "partial_marker",
                f"requested version {requested_version} is not the next dependency-ready version {expected_next}",
            )
        step = registry.steps[requested_version]
        if _apply_one_step(connection, registry, step, before_marker_insert):
            applied.append(requested_version)
        return applied

    for version in _application_order(registry, committed):
        step = registry.steps[version]
        if _apply_one_step(connection, registry, step, before_marker_insert):
            applied.append(version)
    return applied


def _scrubbed_environment() -> dict[str, str]:
    env, _proof = child_environment(os.environ)
    return env


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tree_file_statistics(root: Path) -> tuple[int, int]:
    count = 0
    total = 0
    for base, _dirs, files in os.walk(root):
        for name in files:
            path = Path(base) / name
            if path.is_file() and not path.is_symlink():
                count += 1
                total += path.stat().st_size
    return count, total


def _verify_copied_postgresql_toolchain(source: Path, copied: Path) -> dict[str, Any]:
    required = ("initdb", "postgres", "pg_ctl", "createdb")
    binary_digests: dict[str, str] = {}
    for name in required:
        source_bin = source / "bin" / name
        copied_bin = copied / "bin" / name
        if not source_bin.is_file() or not copied_bin.is_file() or not os.access(copied_bin, os.X_OK):
            raise PostgreSQLUnavailable("copied PostgreSQL toolchain is incomplete")
        source_digest = _sha256_file(source_bin)
        copied_digest = _sha256_file(copied_bin)
        if source_digest != copied_digest:
            raise PostgreSQLUnavailable("copied PostgreSQL binary digest mismatch")
        binary_digests[name] = copied_digest
    for relative in ("lib/postgresql", "share/postgresql"):
        if not (copied / relative).is_dir():
            raise PostgreSQLUnavailable("copied PostgreSQL runtime linkage directory is incomplete")
    source_count, source_bytes = _tree_file_statistics(source)
    copied_count, copied_bytes = _tree_file_statistics(copied)
    if (source_count, source_bytes) != (copied_count, copied_bytes):
        raise PostgreSQLUnavailable("copied PostgreSQL tree file statistics differ from digest-bound source")
    version_probe = _run_copied_binary([str(copied / "bin" / "postgres"), "--version"], timeout=15)
    if "18" not in version_probe.stdout:
        raise PostgreSQLUnavailable("copied PostgreSQL runtime version probe did not report major version 18")
    return {
        "installation_mode": "copied_tree_verified",
        "binary_digests": binary_digests,
        "tree_file_count": copied_count,
        "tree_regular_file_bytes": copied_bytes,
        "copy_identity_state": "binary_digests_and_tree_statistics_match_source",
        "runtime_linkage_state": "version_probe_passed",
    }


def _run_copied_binary(command: list[str], *, timeout: int = 60) -> subprocess.CompletedProcess:
    result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=timeout, env=_scrubbed_environment())
    if result.returncode != 0:
        raise PostgreSQLUnavailable(f"copied PostgreSQL binary failed: {Path(command[0]).name} exit {result.returncode}")
    return result


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _scratch_socket_root() -> Path:
    for candidate in SCRATCH_SOCKET_CANDIDATES:
        try:
            if candidate.is_dir() and len(str(candidate)) <= 20:
                probe = candidate / (SCRATCH_SOCKET_PREFIX + "probe")
                probe.mkdir(mode=0o700)
                probe.rmdir()
                return candidate
        except OSError:
            continue
    raise PostgreSQLUnavailable("no short-path directory is available for the scratch socket")


def _scratch_socket_dir(run_id: str, label: str) -> Path:
    """Return a short, unique socket directory for one scratch cluster."""
    return _scratch_socket_root() / (SCRATCH_SOCKET_PREFIX + _scratch_root_name(run_id, label)[:12])


def _scratch_root_name(run_id: str, label: str) -> str:
    key = json.dumps([run_id, label], ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(key).hexdigest()[:SCRATCH_NAME_HEX_LENGTH]


@dataclass
class ScratchCluster:
    root: Path
    data_dir: Path
    socket_dir: Path
    install_dir: Path
    port: int
    database: str
    cleanup_proof: dict[str, Any] = field(default_factory=lambda: {
        "pg_ctl_returncode": None,
        "postmaster_pid_absent": False,
        "root_removed": False,
        "socket_removed": False,
        "destroyed": False,
    })
    toolchain_proof: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._closed = False
        self._destroyed = False
        self.g9_cluster_name: str | None = None

    @classmethod
    def create(cls, run_id: str, label: str = "main", *, g9_qualification: bool = False) -> "ScratchCluster":
        source = PGINSTALL_SOURCE
        required = ("initdb", "postgres", "pg_ctl", "createdb")
        if not source.is_dir() or any(not (source / "bin" / name).is_file() for name in required):
            raise PostgreSQLUnavailable("relocatable PostgreSQL 18 install is absent")
        g9_cluster_name = "g9q_" + uuid.uuid4().hex if g9_qualification else None
        root = SCRATCH_ROOT / "pg" / _scratch_root_name(run_id, label)
        if root.exists():
            raise PostgreSQLUnavailable(f"scratch path already exists for {run_id}-{label}")
        root.mkdir(mode=0o700, parents=True, exist_ok=False)
        install_dir = root / "pginstall"
        data_dir = root / "data"
        socket_dir = _scratch_socket_dir(run_id, label)
        if socket_dir.exists():
            raise PostgreSQLUnavailable(f"scratch socket path already exists for {run_id}-{label}")
        try:
            for directory in (SCRATCH_ROOT, SCRATCH_ROOT / "pg", root):
                if directory.exists():
                    os.chmod(directory, 0o700)
            shutil.copytree(source, install_dir, symlinks=True)
            toolchain_proof = _verify_copied_postgresql_toolchain(source, install_dir)
            socket_dir.mkdir(mode=0o700)
            os.chmod(socket_dir, 0o700)
            binaries = {name: install_dir / "bin" / name for name in required}
            _run_copied_binary([
                str(binaries["initdb"]),
                "-D",
                str(data_dir),
                "-U",
                BOOTSTRAP_USER,
                "--auth-local=trust",
                "--auth-host=reject",
                "--no-instructions",
            ])
            port = _free_port()
            if port == 5432:
                port = _free_port()
            log_file = root / "postgres.log"
            log_file.touch(mode=0o600, exist_ok=False)
            os.chmod(log_file, 0o600)
            _run_copied_binary([
                str(binaries["pg_ctl"]),
                "-D",
                str(data_dir),
                "-l",
                str(log_file),
                "-o",
                f"-k {socket_dir} -c listen_addresses='' -p {port}"
                + (f" -c cluster_name={g9_cluster_name}" if g9_cluster_name else ""),
                "-w",
                "start",
            ], timeout=90)
            database = DATABASE_NAME_PREFIX + uuid.uuid4().hex[:16]
            _run_copied_binary([
                str(binaries["createdb"]),
                "-h",
                str(socket_dir),
                "-p",
                str(port),
                "-U",
                BOOTSTRAP_USER,
                database,
            ])
            cluster = cls(root=root, data_dir=data_dir, socket_dir=socket_dir, install_dir=install_dir, port=port, database=database, toolchain_proof=toolchain_proof)
            cluster.g9_cluster_name = g9_cluster_name
            return cluster
        except BaseException as original:
            cleanup_error: BaseException | None = None
            try:
                pg_ctl = install_dir / "bin" / "pg_ctl"
                if pg_ctl.is_file() and data_dir.exists():
                    stopped = subprocess.run(
                        [str(pg_ctl), "-D", str(data_dir), "-m", "immediate", "-w", "stop"],
                        check=False,
                        capture_output=True,
                        text=True,
                        timeout=30,
                        env=_scrubbed_environment(),
                    )
                    if stopped.returncode != 0:
                        raise PostgreSQLUnavailable(f"scratch creation cleanup pg_ctl exit {stopped.returncode}")
                    if (data_dir / "postmaster.pid").exists():
                        raise PostgreSQLUnavailable("scratch creation cleanup left postmaster.pid")
                shutil.rmtree(root)
                if root.exists():
                    raise PostgreSQLUnavailable("scratch creation cleanup left scratch root")
            except BaseException as exc:
                cleanup_error = exc
            if cleanup_error is not None:
                raise PostgreSQLUnavailable("scratch creation cleanup failed") from cleanup_error
            raise original

    def connect(self, login: str | None = None):
        """Open a scratch connection, optionally as a specific login principal.

        The single psycopg2 loader lives here, so gate tests that need to act as a
        non-bootstrap login must ask the cluster for the connection instead of
        importing psycopg2 themselves.
        """
        host = str(self.socket_dir)
        if not host.startswith("/") or "," in host:
            raise PostgreSQLUnavailable("scratch connection host is not a single unix socket directory")
        try:
            resolved = self.socket_dir.resolve(strict=True)
        except OSError as exc:
            raise PostgreSQLUnavailable("scratch socket directory is absent") from exc
        if not resolved.name.startswith(SCRATCH_SOCKET_PREFIX):
            raise PostgreSQLUnavailable("scratch socket directory has an unexpected name")
        if len(str(resolved)) > 96:
            raise PostgreSQLUnavailable("scratch socket directory is too long for PostgreSQL")
        user = BOOTSTRAP_USER if login is None else login
        if type(user) is not str or not user or not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", user):
            raise PostgreSQLUnavailable("scratch connection login is malformed")
        return psycopg2.connect(
            dbname=self.database,
            user=user,
            host=host,
            port=self.port,
            connect_timeout=5,
        )

    def close(self) -> None:
        if self._closed:
            if (self.data_dir / "postmaster.pid").exists():
                raise PostgreSQLUnavailable("postmaster.pid exists after scratch close")
            return
        pg_ctl = self.install_dir / "bin" / "pg_ctl"
        if not pg_ctl.is_file():
            raise PostgreSQLUnavailable("scratch pg_ctl is missing during close")
        if not self.data_dir.exists():
            raise PostgreSQLUnavailable("scratch data directory is missing during close")
        stopped = subprocess.run(
            [str(pg_ctl), "-D", str(self.data_dir), "-m", "immediate", "-w", "stop"],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
            env=_scrubbed_environment(),
        )
        self.cleanup_proof["pg_ctl_returncode"] = int(stopped.returncode)
        if stopped.returncode != 0:
            raise PostgreSQLUnavailable(f"scratch pg_ctl stop exit {stopped.returncode}")
        pid_exists = (self.data_dir / "postmaster.pid").exists()
        self.cleanup_proof["postmaster_pid_absent"] = not pid_exists
        if pid_exists:
            raise PostgreSQLUnavailable("postmaster.pid remains after pg_ctl stop")
        self._closed = True

    def destroy(self) -> bool:
        if self._destroyed:
            return bool(self.cleanup_proof["destroyed"])
        self.close()
        shutil.rmtree(self.root)
        shutil.rmtree(self.socket_dir, ignore_errors=True)
        root_removed = not self.root.exists()
        socket_removed = not self.socket_dir.exists()
        self.cleanup_proof["root_removed"] = root_removed
        self.cleanup_proof["socket_removed"] = socket_removed
        if not root_removed:
            raise PostgreSQLUnavailable("scratch root remains after cleanup")
        if not socket_removed:
            raise PostgreSQLUnavailable("scratch socket directory remains after cleanup")
        self._destroyed = True
        self.cleanup_proof["destroyed"] = True
        return True

    def __enter__(self) -> "ScratchCluster":
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        self.destroy()


def _cleanup_proof_ok(proof: Mapping[str, Any]) -> bool:
    return (
        proof.get("pg_ctl_returncode") == 0
        and proof.get("postmaster_pid_absent") is True
        and proof.get("root_removed") is True
        and proof.get("socket_removed") is True
        and proof.get("destroyed") is True
    )


def _check_server_version(connection) -> tuple[str, int]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT version()")
        version = str(cursor.fetchone()[0])
        cursor.execute("SHOW server_version_num")
        version_num = int(cursor.fetchone()[0])
    if version_num != 180004:
        raise PostgreSQLUnavailable(f"PostgreSQL server_version_num is not exactly 180004: {version_num}")
    return version, version_num


def _inventory_fail(detail: str) -> None:
    raise MigrationConfigurationError("live inventory derivation failed: " + detail)


def _default_acl_probe_binding_map() -> dict[str, DefaultAclProbeBinding]:
    bindings: dict[str, DefaultAclProbeBinding] = {}
    schemas: set[str] = set()
    for binding in DEFAULT_ACL_PROBE_BINDINGS:
        if binding.role in bindings or binding.schema in schemas:
            _inventory_fail("duplicate default ACL probe binding")
        if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", binding.role) is None:
            _inventory_fail("default ACL probe binding role is not a strict identifier")
        if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", binding.schema) is None:
            _inventory_fail("default ACL probe binding schema is not a strict identifier")
        if not binding.provenance.startswith("docs/designs/v29-g0/sql/"):
            _inventory_fail("default ACL probe binding provenance is outside frozen reference SQL")
        bindings[binding.role] = binding
        schemas.add(binding.schema)
    if len(bindings) != 4:
        _inventory_fail("default ACL probe bindings are not exactly four role/schema pairs")
    return bindings


def _parse_default_acl_revoke(statement: str) -> DefaultAclRevoke:
    normalized = _normalize_sql(statement)
    schema_table_match = re.match(
        r"(?i)ALTER\s+DEFAULT\s+PRIVILEGES\s+FOR\s+ROLE\s+([A-Za-z_][A-Za-z_0-9]*)\s+IN\s+SCHEMA\s+([A-Za-z_][A-Za-z_0-9]*)\s+REVOKE\s+ALL\s+ON\s+TABLES\s+FROM\s+PUBLIC$",
        normalized,
    )
    if schema_table_match is not None:
        return DefaultAclRevoke(schema_table_match.group(1), schema_table_match.group(2), "table")
    global_function_match = re.match(
        r"(?i)ALTER\s+DEFAULT\s+PRIVILEGES\s+FOR\s+ROLE\s+([A-Za-z_][A-Za-z_0-9]*)\s+REVOKE\s+ALL\s+ON\s+FUNCTIONS\s+FROM\s+PUBLIC$",
        normalized,
    )
    if global_function_match is not None:
        return DefaultAclRevoke(global_function_match.group(1), None, "function")
    _inventory_fail("unsupported ALTER DEFAULT PRIVILEGES shape")
    raise AssertionError("unreachable")


def _default_acl_sort_key(entry: DefaultAclRevoke) -> tuple[str, str, str]:
    return entry.role, entry.schema or "", entry.object_type


def _expected_default_acl_inventory(function_scope: str) -> frozenset[DefaultAclRevoke]:
    if function_scope not in {"schema", "global"}:
        _inventory_fail("default ACL inventory generation outside schema/global")
    entries: set[DefaultAclRevoke] = set()
    for binding in _default_acl_probe_binding_map().values():
        entries.add(DefaultAclRevoke(binding.role, binding.schema, "table"))
        function_schema = binding.schema if function_scope == "schema" else None
        entries.add(DefaultAclRevoke(binding.role, function_schema, "function"))
    return frozenset(entries)


def _coerce_default_acl_revoke(value: object) -> DefaultAclRevoke:
    if isinstance(value, DefaultAclRevoke):
        entry = value
    elif isinstance(value, (tuple, list)) and len(value) == 3:
        role, schema, object_type = value
        entry = DefaultAclRevoke(role, schema, object_type)
    else:
        raise MigrationConfigurationError("live inventory derivation failed: malformed default ACL inventory record")
    if type(entry.role) is not str or re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", entry.role) is None:
        _inventory_fail("default ACL inventory role is not a strict identifier")
    if entry.schema is not None and (type(entry.schema) is not str or re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", entry.schema) is None):
        _inventory_fail("default ACL inventory schema scope is neither a strict identifier nor global")
    if type(entry.object_type) is not str or entry.object_type not in {"table", "function"}:
        _inventory_fail("default ACL inventory object type outside table/function")
    return entry


def _validated_default_acl_inventory(entries: Iterable[object]) -> frozenset[DefaultAclRevoke]:
    rows: list[DefaultAclRevoke] = []
    for value in entries:
        row = _coerce_default_acl_revoke(value)
        if row in rows:
            _inventory_fail("duplicate default ACL declaration")
        rows.append(row)
    bindings = _default_acl_probe_binding_map()
    for row in rows:
        binding = bindings.get(row.role)
        if binding is None:
            _inventory_fail(f"default ACL declaration role {row.role} is not a contracted probe role")
        if row.schema is None:
            if row.object_type != "function":
                _inventory_fail("global default ACL declaration object type is not function")
        elif row.schema != binding.schema:
            _inventory_fail(f"default ACL declaration scope {row.schema} does not match the contracted probe schema for {row.role}")
    actual = frozenset(rows)
    current = _expected_default_acl_inventory("global")
    if actual != current:
        _inventory_fail("default ACL inventory is not the complete current global-function set")
    return actual


def _split_top_level_commas(text: str) -> list[str]:
    result: list[str] = []
    buffer: list[str] = []
    depth = 0
    i = 0
    state = "code"
    dollar = ""
    while i < len(text):
        char = text[i]
        if state == "code":
            if char == "'":
                state = "single"
                buffer.append(char)
                i += 1
            elif char == '"':
                state = "double"
                buffer.append(char)
                i += 1
            elif char == "$":
                match = re.match(r"\$[A-Za-z_][A-Za-z_0-9]*\$|\$\$", text[i:])
                if match:
                    dollar = match.group(0)
                    state = "dollar"
                    buffer.append(dollar)
                    i += len(dollar)
                else:
                    buffer.append(char)
                    i += 1
            elif char == "(":
                depth += 1
                buffer.append(char)
                i += 1
            elif char == ")":
                depth -= 1
                buffer.append(char)
                i += 1
            elif char == "," and depth == 0:
                item = "".join(buffer).strip()
                if item:
                    result.append(item)
                buffer = []
                i += 1
            else:
                buffer.append(char)
                i += 1
        elif state == "single":
            buffer.append(char)
            if char == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    buffer.append("'")
                    i += 2
                else:
                    state = "code"
                    i += 1
            else:
                i += 1
        elif state == "double":
            buffer.append(char)
            if char == '"':
                if i + 1 < len(text) and text[i + 1] == '"':
                    buffer.append('"')
                    i += 2
                else:
                    state = "code"
                    i += 1
            else:
                i += 1
        else:
            if text.startswith(dollar, i):
                buffer.append(dollar)
                i += len(dollar)
                state = "code"
            else:
                buffer.append(char)
                i += 1
    item = "".join(buffer).strip()
    if item:
        result.append(item)
    return result


def _find_matching_paren(text: str, start: int) -> int:
    depth = 0
    i = start
    state = "code"
    dollar = ""
    while i < len(text):
        char = text[i]
        if state == "code":
            if char == "'":
                state = "single"
            elif char == '"':
                state = "double"
            elif char == "$":
                match = re.match(r"\$[A-Za-z_][A-Za-z_0-9]*\$|\$\$", text[i:])
                if match:
                    dollar = match.group(0)
                    state = "dollar"
                    i += len(dollar) - 1
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    return i
        elif state == "single":
            if char == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 1
                else:
                    state = "code"
        elif state == "double":
            if char == '"':
                if i + 1 < len(text) and text[i + 1] == '"':
                    i += 1
                else:
                    state = "code"
        elif text.startswith(dollar, i):
            i += len(dollar) - 1
            state = "code"
        i += 1
    _inventory_fail("unbalanced parentheses in SQL inventory")
    return -1


def _parenthesized_content(text: str, start: int) -> str:
    end = _find_matching_paren(text, start)
    return text[start + 1:end]


def _parse_identifier_list(text: str, detail: str) -> tuple[str, ...]:
    names = tuple(item.strip() for item in _split_top_level_commas(text))
    if not names or any(re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name) is None for name in names):
        _inventory_fail("unsupported identifier list in " + detail)
    return names


def _parse_named_constraint(item: str, table: str) -> tuple[tuple[str, str], dict[str, Any]]:
    normalized = _normalize_sql(item)
    match = re.match(r"(?is)CONSTRAINT\s+([A-Za-z_][A-Za-z_0-9]*)\s+(.*)$", normalized)
    if match is None:
        _inventory_fail(f"unparseable constraint row on {table}")
    name, rest = match.group(1), match.group(2).strip()
    key = (table, name)
    primary = re.match(r"(?is)PRIMARY\s+KEY\s*\((.*)\)$", rest)
    if primary is not None:
        return key, {
            "type": "p",
            "columns": _parse_identifier_list(primary.group(1), key[1]),
            "item_sql": normalized,
        }
    unique = re.match(r"(?is)UNIQUE\s*\((.*)\)$", rest)
    if unique is not None:
        return key, {
            "type": "u",
            "columns": _parse_identifier_list(unique.group(1), key[1]),
            "item_sql": normalized,
        }
    if rest.upper().startswith("CHECK"):
        return key, {"type": "c", "item_sql": normalized, "check_sql": rest}
    foreign = re.match(
        r"(?is)FOREIGN\s+KEY\s*\((.*?)\)\s+REFERENCES\s+([^\s(]+)\s*\((.*?)\)"
        r"(?:\s+ON\s+UPDATE\s+(RESTRICT|CASCADE|SET\s+NULL|SET\s+DEFAULT|NO\s+ACTION))?"
        r"(?:\s+ON\s+DELETE\s+(RESTRICT|CASCADE|SET\s+NULL|SET\s+DEFAULT|NO\s+ACTION))?$",
        rest,
    )
    if foreign is not None:
        return key, {
            "type": "f",
            "columns": _parse_identifier_list(foreign.group(1), key[1]),
            "ref_table": foreign.group(2),
            "ref_columns": _parse_identifier_list(foreign.group(3), key[1]),
            "update_action": " ".join((foreign.group(4) or "NO ACTION").upper().split()),
            "delete_action": " ".join((foreign.group(5) or "NO ACTION").upper().split()),
            "item_sql": normalized,
        }
    _inventory_fail(f"unsupported constraint kind on {table}.{name}")
    raise AssertionError("unreachable")


def _parse_create_table_inventory(statement: str) -> tuple[str, dict[str, Any], dict[tuple[str, str], dict[str, Any]]]:
    normalized = _normalize_sql(statement)
    match = re.match(r"(?is)CREATE\s+TABLE\s+([^\s(]+)\s*\(", normalized)
    if match is None:
        _inventory_fail("unparseable CREATE TABLE")
    table = match.group(1)
    open_index = normalized.find("(", match.start())
    body = _parenthesized_content(normalized, open_index)
    columns: list[dict[str, Any]] = []
    constraints: dict[tuple[str, str], dict[str, Any]] = {}
    for item in _split_top_level_commas(body):
        normalized_item = _normalize_sql(item)
        if normalized_item.upper().startswith("CONSTRAINT "):
            key, constraint = _parse_named_constraint(normalized_item, table)
            if key in constraints:
                _inventory_fail(f"duplicate constraint {key[1]} on {table}")
            constraints[key] = constraint
            continue
        column_match = re.match(
            r"(?is)^([A-Za-z_][A-Za-z_0-9]*)\s+([A-Za-z_][A-Za-z_0-9.]*)(?:\s+(.*))?$",
            normalized_item,
        )
        if column_match is None:
            _inventory_fail(f"unsupported column definition on {table}")
        column_name, column_type, attributes = column_match.group(1), column_match.group(2), column_match.group(3) or ""
        columns.append({
            "name": column_name,
            "type": column_type,
            "not_null": re.search(r"(?i)\bNOT\s+NULL\b", attributes) is not None,
            "definition_sql": normalized_item,
        })
    if not columns:
        _inventory_fail(f"{table} has no parsed columns")
    return table, {"owner": None, "columns": columns}, constraints


def _parse_function_inventory(statement: str) -> tuple[str, dict[str, Any]]:
    name = _function_name(statement)
    surface = _anonymous_function_surface(statement)
    search = re.search(r"(?i)SET\s+search_path\s*=\s*(.*?)\s*AS\s+<BODY>", surface)
    if search is None or not search.group(1).strip():
        _inventory_fail(f"function {name} lacks a fixed search_path")
    search_path = " ".join(search.group(1).split())
    return name, {"owner": None, "search_path": search_path}


def _parse_index_inventory(statement: str) -> tuple[tuple[str, str], dict[str, Any]]:
    normalized = _normalize_sql(statement)
    match = re.match(r"(?is)CREATE\s+(UNIQUE\s+)?INDEX\s+([A-Za-z_][A-Za-z_0-9]*)\s+ON\s+([^\s(]+)\s*\(", normalized)
    if match is None:
        _inventory_fail("unparseable CREATE INDEX")
    unique = bool(match.group(1))
    index_name = match.group(2)
    table = match.group(3)
    open_index = normalized.find("(", match.end() - 1)
    entries_sql = _parenthesized_content(normalized, open_index)
    close_index = _find_matching_paren(normalized, open_index)
    rest = normalized[close_index + 1:].strip()
    predicate = None
    if rest:
        if not rest.upper().startswith("WHERE "):
            _inventory_fail(f"unsupported CREATE INDEX suffix on {index_name}")
        predicate = rest[6:].strip()
    entries = tuple(item.strip() for item in _split_top_level_commas(entries_sql))
    if not entries:
        _inventory_fail(f"index {index_name} has no key entries")
    key_shape: list[str | None] = []
    for entry in entries:
        if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", entry):
            key_shape.append(entry)
        elif re.search(r"(?i)\b(ASC|DESC|NULLS|COLLATE)\b", entry):
            _inventory_fail(f"unsupported index key ordering or collation on {index_name}")
        else:
            key_shape.append(None)
    schema = table.split(".", 1)[0]
    return (schema, index_name), {
        "table": table,
        "unique": unique,
        "entries_sql": entries_sql,
        "entries": entries,
        "key_shape": tuple(key_shape),
        "predicate": predicate,
    }


def _expected_live_inventory(
    registry: StepRegistry,
    versions: Iterable[int] = G1_REQUIRED_VERSIONS,
) -> dict[str, Any]:
    inventory: dict[str, Any] = {
        "schemas": {},
        "roles": set(),
        "tables": {},
        "functions": {},
        "constraints": {},
        "indexes": {},
        "grants": set(),
        "role_grants": set(),
        "object_revokes": set(),
    }
    default_acl_revokes: list[DefaultAclRevoke] = []
    tables_seen: dict[str, None] = {}
    for version in versions:
        for statement in _split_sql_statements(registry.steps[version].buffer):
            normalized = _normalize_sql(statement)
            upper = normalized.upper()
            if upper.startswith("CREATE ROLE "):
                match = re.match(r"(?i)CREATE\s+ROLE\s+([A-Za-z_][A-Za-z_0-9]*)\s+NOLOGIN$", normalized)
                if match is None:
                    _inventory_fail("unsupported CREATE ROLE shape")
                inventory["roles"].add(match.group(1))
            elif upper.startswith("CREATE SCHEMA "):
                match = re.match(r"(?i)CREATE\s+SCHEMA\s+([A-Za-z_][A-Za-z_0-9]*)\s+AUTHORIZATION\s+([A-Za-z_][A-Za-z_0-9]*)$", normalized)
                if match is None:
                    _inventory_fail("unsupported CREATE SCHEMA shape")
                inventory["schemas"][match.group(1)] = match.group(2)
            elif upper.startswith("CREATE TABLE "):
                table, table_info, constraints = _parse_create_table_inventory(statement)
                if table in inventory["tables"]:
                    _inventory_fail(f"duplicate table {table}")
                inventory["tables"][table] = table_info
                inventory["constraints"].update(constraints)
                tables_seen[table] = None
            elif upper.startswith("ALTER TABLE "):
                match = re.match(r"(?i)ALTER\s+TABLE\s+([^\s]+)\s+OWNER\s+TO\s+([A-Za-z_][A-Za-z_0-9]*)$", normalized)
                if match is None or match.group(1) not in inventory["tables"]:
                    _inventory_fail("unsupported ALTER TABLE OWNER shape")
                inventory["tables"][match.group(1)]["owner"] = match.group(2)
            elif upper.startswith("CREATE FUNCTION "):
                name, function_info = _parse_function_inventory(statement)
                if name in inventory["functions"]:
                    _inventory_fail(f"duplicate function {name}")
                inventory["functions"][name] = function_info
            elif upper.startswith("ALTER FUNCTION "):
                match = re.match(r"(?i)ALTER\s+FUNCTION\s+([^\s(]+)\(bytea\)\s+OWNER\s+TO\s+([A-Za-z_][A-Za-z_0-9]*)$", normalized)
                if match is None or match.group(1) not in inventory["functions"]:
                    _inventory_fail("unsupported ALTER FUNCTION OWNER shape")
                inventory["functions"][match.group(1)]["owner"] = match.group(2)
            elif upper.startswith("CREATE INDEX ") or upper.startswith("CREATE UNIQUE INDEX "):
                key, index = _parse_index_inventory(statement)
                if key in inventory["indexes"]:
                    _inventory_fail(f"duplicate index {key[1]}")
                if index["table"] not in tables_seen:
                    _inventory_fail(f"index {key[1]} is created before its table")
                inventory["indexes"][key] = index
            elif upper.startswith("GRANT "):
                if " ON " not in upper:
                    match = re.match(r"(?i)GRANT\s+([A-Za-z_][A-Za-z_0-9]*)\s+TO\s+(.+)$", normalized)
                    if match is None:
                        _inventory_fail("unsupported role GRANT shape")
                    for grantee in _parse_identifier_list(match.group(2), "role grant"):
                        inventory["role_grants"].add((match.group(1), grantee))
                    continue
                match = re.match(r"(?is)GRANT\s+(.+?)\s+ON\s+(.+?)\s+TO\s+(.+)$", normalized)
                if match is None:
                    _inventory_fail("unsupported object GRANT shape")
                privileges = tuple(item.strip().upper() for item in _split_top_level_commas(match.group(1)))
                object_spec = match.group(2).strip()
                grantees = _parse_identifier_list(match.group(3), "object grant")
                if not privileges or any(re.fullmatch(r"[A-Z]+", privilege) is None for privilege in privileges):
                    _inventory_fail("unsupported privilege list")
                objects: list[tuple[str, str]] = []
                all_tables = re.match(r"(?i)ALL\s+TABLES\s+IN\s+SCHEMA\s+([A-Za-z_][A-Za-z_0-9]*)$", object_spec)
                schema_match = re.match(r"(?i)SCHEMA\s+([A-Za-z_][A-Za-z_0-9]*)$", object_spec)
                function_match = re.match(r"(?i)FUNCTION\s+([^\s(]+)\(bytea\)$", object_spec)
                if all_tables is not None:
                    schema = all_tables.group(1)
                    objects = [("table", table) for table in tables_seen if table.split(".", 1)[0] == schema]
                    if not objects:
                        _inventory_fail(f"ALL TABLES grant in {schema} has no prior tables")
                elif schema_match is not None:
                    objects = [("schema", schema_match.group(1))]
                elif function_match is not None:
                    objects = [("function", function_match.group(1))]
                else:
                    objects = [("table", table.strip()) for table in _split_top_level_commas(object_spec)]
                for object_type, object_name in objects:
                    if object_type == "table" and object_name not in tables_seen:
                        _inventory_fail(f"grant references unknown table {object_name}")
                    if object_type == "function" and object_name not in inventory["functions"]:
                        _inventory_fail(f"grant references unknown function {object_name}")
                    if object_type == "schema" and object_name not in inventory["schemas"]:
                        _inventory_fail(f"grant references unknown schema {object_name}")
                    for privilege in privileges:
                        for grantee in grantees:
                            inventory["grants"].add((object_type, object_name, privilege, grantee))
            elif upper.startswith("REVOKE "):
                schema_revoke = re.match(r"(?i)REVOKE\s+ALL\s+ON\s+SCHEMA\s+([A-Za-z_][A-Za-z_0-9]*)\s+FROM\s+PUBLIC$", normalized)
                function_revoke = re.match(r"(?i)REVOKE\s+ALL\s+ON\s+FUNCTION\s+([^\s(]+)\(bytea\)\s+FROM\s+PUBLIC$", normalized)
                if schema_revoke is not None:
                    inventory["object_revokes"].add(("schema", schema_revoke.group(1), "PUBLIC"))
                elif function_revoke is not None:
                    inventory["object_revokes"].add(("function", function_revoke.group(1), "PUBLIC"))
                else:
                    _inventory_fail("unsupported object REVOKE shape")
            elif upper.startswith("ALTER DEFAULT PRIVILEGES "):
                default_acl_revokes.append(_parse_default_acl_revoke(normalized))
    if tuple(sorted(inventory["functions"])) != tuple(sorted(ALL_FUNCTION_NAMES)):
        _inventory_fail("function inventory does not equal the static binding set")
    for schema, owner in inventory["schemas"].items():
        if not owner:
            _inventory_fail(f"schema {schema} lacks owner")
    for table, info in inventory["tables"].items():
        if not info["owner"]:
            _inventory_fail(f"table {table} lacks owner")
    for function, info in inventory["functions"].items():
        if not info["owner"]:
            _inventory_fail(f"function {function} lacks owner")
    inventory["default_acl_revokes"] = _validated_default_acl_inventory(default_acl_revokes)
    return inventory


def _probe_relation_name(kind: str, key: str) -> str:
    return "v29_probe_" + kind + "_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _create_catalog_probes(connection, inventory: Mapping[str, Any]) -> dict[str, Any]:
    probes: dict[str, Any] = {"tables": {}, "indexes": {}}
    try:
        with connection.cursor() as cursor:
            for table in sorted(inventory["tables"]):
                probe_table = _probe_relation_name("table", table)
                column_definitions = [column["definition_sql"] for column in inventory["tables"][table]["columns"]]
                check_definitions = [
                    constraint["item_sql"]
                    for (constraint_table, _name), constraint in sorted(inventory["constraints"].items())
                    if constraint_table == table and constraint["type"] == "c"
                ]
                definitions = column_definitions + check_definitions
                cursor.execute('CREATE TEMP TABLE "' + probe_table + '" (' + ", ".join(definitions) + ")")
                probes["tables"][table] = probe_table
                for index_key, index in sorted(inventory["indexes"].items()):
                    if index["table"] != table:
                        continue
                    index_name = index_key[1]
                    probe_index = _probe_relation_name("index", table + "." + index_name)
                    unique = "UNIQUE " if index["unique"] else ""
                    ddl = 'CREATE ' + unique + 'INDEX "' + probe_index + '" ON "' + probe_table + '" (' + index["entries_sql"] + ")"
                    if index["predicate"]:
                        ddl += " WHERE " + index["predicate"]
                    cursor.execute(ddl)
                    probes["indexes"][index_key] = (probe_table, probe_index)
    except psycopg2.Error as exc:
        raise MigrationApplyError("catalog_validation_unsupported", "temporary inventory probe creation failed") from exc
    return probes


def _read_table_columns(cursor, relation_name: str) -> list[tuple[Any, ...]]:
    cursor.execute("SELECT to_regclass(%s)::oid", (relation_name,))
    row = cursor.fetchone()
    if row is None or row[0] is None:
        return []
    relation_oid = int(row[0])
    cursor.execute(
        """
        SELECT a.attnum, a.attname, t.typname, a.attnotnull, pg_get_expr(d.adbin, d.adrelid)
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_type t ON t.oid = a.atttypid
        LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        WHERE a.attrelid = %s AND a.attnum > 0 AND NOT a.attisdropped
        ORDER BY a.attnum
        """,
        (relation_oid,),
    )
    return [(int(attnum), str(name), str(type_name), bool(not_null), default) for attnum, name, type_name, not_null, default in cursor.fetchall()]


def _parse_attnum_vector(value: Any) -> tuple[int, ...]:
    if value is None:
        return ()
    if isinstance(value, (list, tuple)):
        return tuple(int(item) for item in value)
    text = str(value).strip().strip("{}")
    if not text:
        return ()
    return tuple(int(item) for item in text.split())


def _index_key_shape(index_key: Any, attnum_names: Mapping[int, str]) -> tuple[str | None, ...]:
    shape: list[str | None] = []
    for attnum in _parse_attnum_vector(index_key):
        shape.append(None if attnum == 0 else attnum_names.get(attnum, "<missing>"))
    return tuple(shape)


def _read_probe_checks(cursor, probe_table: str) -> dict[str, str]:
    cursor.execute("SELECT to_regclass(%s)::oid", (probe_table,))
    row = cursor.fetchone()
    if row is None or row[0] is None:
        return {}
    cursor.execute(
        "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = %s AND contype = 'c' ORDER BY conname",
        (int(row[0]),),
    )
    return {str(name): str(definition) for name, definition in cursor.fetchall()}


def _read_indexes_for_relation(cursor, relation_name: str) -> dict[str, dict[str, Any]]:
    cursor.execute("SELECT to_regclass(%s)::oid", (relation_name,))
    row = cursor.fetchone()
    if row is None or row[0] is None:
        return {}
    cursor.execute(
        """
        SELECT idx.relname, idxns.nspname, tabns.nspname, tab.relname, i.indisunique, i.indisprimary,
               am.amname, i.indkey, pg_get_expr(i.indexprs, i.indrelid), pg_get_expr(i.indpred, i.indrelid),
               idx.oid, pg_get_userbyid(idx.relowner)
        FROM pg_index i
        JOIN pg_class idx ON idx.oid = i.indexrelid
        JOIN pg_namespace idxns ON idxns.oid = idx.relnamespace
        JOIN pg_class tab ON tab.oid = i.indrelid
        JOIN pg_namespace tabns ON tabns.oid = tab.relnamespace
        JOIN pg_am am ON am.oid = idx.relam
        WHERE i.indrelid = %s
        ORDER BY idx.relname
        """,
        (int(row[0]),),
    )
    result: dict[str, dict[str, Any]] = {}
    for name, schema, table_schema, table, unique, primary, method, key, expression, predicate, oid, owner in cursor.fetchall():
        result[str(name)] = {
            "schema": str(schema),
            "table_schema": str(table_schema),
            "table": str(table),
            "unique": bool(unique),
            "primary": bool(primary),
            "method": str(method),
            "key": key,
            "expression": expression,
            "predicate": predicate,
            "oid": int(oid),
            "owner": str(owner),
        }
    return result


def _object_owner(inventory: Mapping[str, Any], object_type: str, object_name: str) -> str | None:
    if object_type == "schema":
        value = inventory["schemas"].get(object_name)
    elif object_type == "table":
        value = inventory["tables"].get(object_name, {}).get("owner")
    elif object_type == "function":
        value = inventory["functions"].get(object_name, {}).get("owner")
    else:
        value = None
    return str(value) if value else None


def _record_live_failure(result: Any, detail: str) -> None:
    if len(result.failures) < 12:
        result.failures.append(detail)


@dataclass
class LiveValidationResult:
    parse_apply_ok: bool = False
    catalog_ok: bool = False
    search_path_ok: bool = False
    stub_call_ok: bool = False
    failures: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def all_ok(self) -> bool:
        return self.parse_apply_ok and self.catalog_ok and self.search_path_ok and self.stub_call_ok


def _read_function_surface(cursor, schema_names: list[str]) -> dict[str, dict[str, Any]]:
    cursor.execute(
        """
        SELECT n.nspname || '.' || p.proname, pg_get_userbyid(p.proowner), p.prosecdef,
               pg_get_function_identity_arguments(p.oid), pg_get_function_result(p.oid),
               p.proconfig, pg_get_functiondef(p.oid)
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = ANY(%s)
        ORDER BY 1
        """,
        (schema_names,),
    )
    rows: dict[str, dict[str, Any]] = {}
    for name, owner, security_definer, arguments, result_type, proconfig, definition in cursor.fetchall():
        rows[str(name)] = {
            "owner": str(owner),
            "security_definer": bool(security_definer),
            "arguments": str(arguments),
            "result": str(result_type),
            "proconfig": list(proconfig or []),
            "definition": str(definition),
        }
    return rows


def _validate_function_surface(
    connection,
    inventory: Mapping[str, Any],
    result: LiveValidationResult,
    ignore_functions: frozenset[str] = frozenset(),
    replaced_stubs: frozenset[str] = frozenset(),
) -> tuple[bool, bool, dict[str, dict[str, Any]]]:
    failures: list[str] = []
    definition_failures: list[str] = []
    with connection.cursor() as cursor:
        rows = _read_function_surface(cursor, sorted(inventory["schemas"]))
    expected_names = set(inventory["functions"])
    actual_names = set(rows) - set(ignore_functions)
    if actual_names != expected_names:
        failures.append("live function set mismatch")
    for name in sorted(expected_names & actual_names):
        row = rows[name]
        expected = inventory["functions"][name]
        if name in replaced_stubs:
            # A declared G1 stub replacement keeps name/signature/owner and gets a
            # real body; `_validate_g2_additions` asserts that body.
            continue
        if row["owner"] != expected["owner"] or not row["security_definer"] or row["arguments"] != "request_canonical bytea" or row["result"] != "bytea":
            failures.append(f"function surface mismatch {name}")
        expected_raise = f"RAISE EXCEPTION 'v29.g1.not_implemented: %', '{name}'"
        if expected_raise not in row["definition"] or "v29 G0 contract reference only" in row["definition"] or "$v29_ref$" in row["definition"]:
            definition_failures.append(f"function stub mismatch {name}")
    result.stats["functions_exact"] = len(expected_names & actual_names)
    result.stats["function_stub_definitions"] = len(expected_names) - len(definition_failures) if len(definition_failures) <= len(expected_names) else 0
    for detail in failures[:3] + definition_failures[:3]:
        _record_live_failure(result, detail)
    return not failures, not definition_failures, rows


def _validate_exact_inventory(
    connection,
    inventory: Mapping[str, Any],
    result: LiveValidationResult,
    ignore_functions: frozenset[str] = frozenset(),
    ddl_delta: Mapping[str, Any] | None = None,
) -> bool:
    delta_columns = {
        (str(entry.get("table", "")).split(".")[-1], entry.get("column"))
        for entry in ((ddl_delta or {}).get("columns") or [])
        if isinstance(entry, dict)
    }
    delta_constraints = set((ddl_delta or {}).get("constraints") or [])
    failures: list[str] = []
    stats: dict[str, Any] = {}
    probes = _create_catalog_probes(connection, inventory)
    schema_names = sorted(inventory["schemas"])
    with connection.cursor() as cursor:
        cursor.execute("SELECT oid, rolname, rolcanlogin FROM pg_roles WHERE rolname LIKE 'v29_%%'")
        role_rows = cursor.fetchall()
        role_oid_names = {int(oid): str(name) for oid, name, _can_login in role_rows}
        actual_roles = {str(name) for _oid, name, _can_login in role_rows if str(name) != BOOTSTRAP_USER}
        if actual_roles != set(inventory["roles"]):
            failures.append("v29 role set mismatch")
        if any(bool(can_login) for _oid, _name, can_login in role_rows if str(_name) != BOOTSTRAP_USER):
            failures.append("a v29 role is LOGIN")
        cursor.execute(
            "SELECT rolname, rolpassword IS NOT NULL, rolcanlogin FROM pg_authid WHERE rolname LIKE 'v29_%%' AND rolname <> %s",
            (BOOTSTRAP_USER,),
        )
        for role, has_password, can_login in cursor.fetchall():
            if has_password or can_login:
                failures.append(f"role {role} is LOGIN or stores a password")
        cursor.execute(
            """
            SELECT granted.rolname, member.rolname
            FROM pg_auth_members am
            JOIN pg_roles granted ON granted.oid = am.roleid
            JOIN pg_roles member ON member.oid = am.member
            WHERE granted.rolname LIKE 'v29_%%' OR member.rolname LIKE 'v29_%%'
            """
        )
        actual_role_grants = {(str(granted), str(member)) for granted, member in cursor.fetchall()}
        if actual_role_grants != set(inventory["role_grants"]):
            failures.append("role membership grant set mismatch")
        stats["roles_exact"] = len(actual_roles & set(inventory["roles"]))
        stats["role_grants_exact"] = len(actual_role_grants & set(inventory["role_grants"]))

        cursor.execute(
            "SELECT nspname, pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname LIKE 'v29_%%' OR nspname IN ('v29_session', 'pgagent_wasm') ORDER BY nspname"
        )
        actual_schemas = {str(name): str(owner) for name, owner in cursor.fetchall()}
        if set(actual_schemas) != set(inventory["schemas"]):
            failures.append("v29 schema set mismatch")
        if "v29_session" in actual_schemas or "pgagent_wasm" in actual_schemas:
            failures.append("forbidden second-authority or wasm schema exists")
        for schema, owner in inventory["schemas"].items():
            if actual_schemas.get(schema) != owner:
                failures.append(f"schema owner mismatch {schema}")
        stats["schemas_exact"] = len(set(actual_schemas) & set(inventory["schemas"]))

        cursor.execute(
            """
            SELECT n.nspname, c.relname, pg_get_userbyid(c.relowner), c.oid
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relkind = 'r' AND n.nspname = ANY(%s)
            ORDER BY 1, 2
            """,
            (schema_names,),
        )
        live_tables: dict[str, dict[str, Any]] = {}
        for schema, table, owner, oid in cursor.fetchall():
            live_tables[str(schema) + "." + str(table)] = {"owner": str(owner), "oid": int(oid)}
        if set(live_tables) != set(inventory["tables"]):
            failures.append("live table set mismatch")
        for table, info in inventory["tables"].items():
            if live_tables.get(table, {}).get("owner") != info["owner"]:
                failures.append(f"table owner mismatch {table}")
        stats["tables_exact"] = len(set(live_tables) & set(inventory["tables"]))

        live_columns: dict[str, list[tuple[Any, ...]]] = {}
        live_attnum_names: dict[str, dict[int, str]] = {}
        column_compare_count = 0
        for table in sorted(inventory["tables"]):
            probe_columns = _read_table_columns(cursor, probes["tables"][table])
            live_column_rows = _read_table_columns(cursor, table)
            live_columns[table] = live_column_rows
            live_attnum_names[table] = {int(attnum): str(name) for attnum, name, _type, _not_null, _default in live_column_rows}
            column_compare_count += len(probe_columns)
            # Later-gate additive columns are validated by the G2 additions check,
            # so the G1 baseline compares only the columns it declares.
            expected_column_names = {row[1] for row in probe_columns}
            comparable = [row for row in live_column_rows if row[1] in expected_column_names]
            if comparable != probe_columns:
                failures.append(f"column/type/default/nullability mismatch {table}")
        stats["columns_compared"] = column_compare_count

        cursor.execute(
            """
            SELECT ns.nspname, rel.relname, c.conname, c.contype, c.conkey, c.confkey,
                   confns.nspname, confrel.relname, c.confupdtype, c.confdeltype,
                   pg_get_constraintdef(c.oid), c.conindid
            FROM pg_constraint c
            JOIN pg_class rel ON rel.oid = c.conrelid
            JOIN pg_namespace ns ON ns.oid = rel.relnamespace
            LEFT JOIN pg_class confrel ON confrel.oid = c.confrelid
            LEFT JOIN pg_namespace confns ON confns.oid = confrel.relnamespace
            WHERE ns.nspname = ANY(%s) AND c.contype IN ('p', 'u', 'f', 'c')
            ORDER BY 1, 2, 3
            """,
            (schema_names,),
        )
        live_constraints: dict[tuple[str, str], dict[str, Any]] = {}
        for schema, table, name, contype, conkey, confkey, confschema, conftable, update_action, delete_action, definition, index_oid in cursor.fetchall():
            table_fq = str(schema) + "." + str(table)
            ref_table = (str(confschema) + "." + str(conftable)) if confschema and conftable else None
            live_constraints[(table_fq, str(name))] = {
                "type": str(contype),
                "conkey": conkey,
                "confkey": confkey,
                "ref_table": ref_table,
                "update_action": str(update_action),
                "delete_action": str(delete_action),
                "definition": str(definition),
                "index_oid": int(index_oid),
            }
        declared_constraints = {key for key in live_constraints if key[1] in delta_constraints}
        live_constraints = {k: v for k, v in live_constraints.items() if k not in declared_constraints}
        if set(live_constraints) != set(inventory["constraints"]):
            failures.append("named constraint set mismatch")
        action_names = {"a": "NO ACTION", "r": "RESTRICT", "c": "CASCADE", "n": "SET NULL", "d": "SET DEFAULT"}
        probe_checks = {table: _read_probe_checks(cursor, probes["tables"][table]) for table in sorted(inventory["tables"])}
        checks_compared = 0
        for key, expected in sorted(inventory["constraints"].items()):
            live = live_constraints.get(key)
            if live is None:
                continue
            table, constraint_name = key
            if live["type"] != expected["type"]:
                failures.append(f"constraint type mismatch {table}.{constraint_name}")
                continue
            attnum_names = live_attnum_names.get(table, {})
            if expected["type"] in {"p", "u", "f"}:
                actual_columns = tuple(attnum_names.get(attnum, "<missing>") for attnum in _parse_attnum_vector(live["conkey"]))
                if actual_columns != tuple(expected["columns"]):
                    failures.append(f"constraint column mismatch {table}.{constraint_name}")
            if expected["type"] == "f":
                actual_ref_columns = tuple(attnum_names.get(attnum, "<missing>") for attnum in ())
                ref_table_info = inventory["tables"].get(expected["ref_table"], {})
                del ref_table_info
                ref_live_table = live["ref_table"]
                if ref_live_table != expected["ref_table"]:
                    failures.append(f"foreign key reference mismatch {table}.{constraint_name}")
                if live["ref_table"] in live_attnum_names:
                    ref_attnum_names = live_attnum_names[live["ref_table"]]
                    actual_ref_columns = tuple(ref_attnum_names.get(attnum, "<missing>") for attnum in _parse_attnum_vector(live["confkey"]))
                if actual_ref_columns != tuple(expected["ref_columns"]):
                    failures.append(f"foreign key referenced columns mismatch {table}.{constraint_name}")
                if action_names.get(live["update_action"], live["update_action"]) != expected["update_action"]:
                    failures.append(f"foreign key update action mismatch {table}.{constraint_name}")
                if action_names.get(live["delete_action"], live["delete_action"]) != expected["delete_action"]:
                    failures.append(f"foreign key delete action mismatch {table}.{constraint_name}")
            if expected["type"] == "c":
                probe_definition = probe_checks.get(table, {}).get(constraint_name)
                if probe_definition is None or live["definition"] != probe_definition:
                    failures.append(f"check constraint canonical mismatch {table}.{constraint_name}")
                else:
                    checks_compared += 1
        stats["named_constraints_exact"] = len(set(live_constraints) & set(inventory["constraints"]))
        stats["check_constraints_canonical"] = checks_compared

        expected_notnull = {
            (table, column["name"])
            for table, info in inventory["tables"].items()
            for column in info["columns"]
            if column["not_null"]
        }
        actual_notnull = {
            (table, str(name))
            for table, columns in live_columns.items()
            for _attnum, name, _type, not_null, _default in columns
            if not_null
        }
        actual_notnull = {
            row for row in actual_notnull if (row[0].split(".")[-1], row[1]) not in delta_columns
        }
        if actual_notnull != expected_notnull:
            failures.append("NOT NULL column constraint set mismatch")
        cursor.execute(
            """
            SELECT ns.nspname, rel.relname, c.conname, c.conkey
            FROM pg_constraint c
            JOIN pg_class rel ON rel.oid = c.conrelid
            JOIN pg_namespace ns ON ns.oid = rel.relnamespace
            WHERE ns.nspname = ANY(%s) AND c.contype = 'n'
            """,
            (schema_names,),
        )
        catalog_notnull: set[tuple[str, str]] = set()
        for schema, table, _name, conkey in cursor.fetchall():
            table_fq = str(schema) + "." + str(table)
            key = _parse_attnum_vector(conkey)
            if len(key) == 1:
                column = live_attnum_names.get(table_fq, {}).get(key[0])
                if column:
                    catalog_notnull.add((table_fq, column))
        catalog_notnull = {
            row for row in catalog_notnull if (row[0].split(".")[-1], row[1]) not in delta_columns
        }
        if catalog_notnull != expected_notnull:
            failures.append("pg_constraint NOT NULL inventory mismatch")
        stats["notnull_constraints_exact"] = len(catalog_notnull & expected_notnull)

        cursor.execute(
            """
            SELECT idxns.nspname, idx.relname, tabns.nspname, tab.relname, i.indisunique, i.indisprimary,
                   am.amname, i.indkey, pg_get_expr(i.indexprs, i.indrelid), pg_get_expr(i.indpred, i.indrelid),
                   idx.oid, pg_get_userbyid(idx.relowner)
            FROM pg_index i
            JOIN pg_class idx ON idx.oid = i.indexrelid
            JOIN pg_namespace idxns ON idxns.oid = idx.relnamespace
            JOIN pg_class tab ON tab.oid = i.indrelid
            JOIN pg_namespace tabns ON tabns.oid = tab.relnamespace
            JOIN pg_am am ON am.oid = idx.relam
            WHERE tabns.nspname = ANY(%s)
            ORDER BY 1, 2
            """,
            (schema_names,),
        )
        live_indexes: dict[tuple[str, str], dict[str, Any]] = {}
        for schema, name, table_schema, table, unique, primary, method, key, expression, predicate, oid, owner in cursor.fetchall():
            live_indexes[(str(schema), str(name))] = {
                "table_schema": str(table_schema),
                "table": str(table),
                "unique": bool(unique),
                "primary": bool(primary),
                "method": str(method),
                "key": key,
                "expression": expression,
                "predicate": predicate,
                "oid": int(oid),
                "owner": str(owner),
            }
        implicit_index_keys = {
            (table.split(".", 1)[0], constraint_name)
            for (table, constraint_name), constraint in inventory["constraints"].items()
            if constraint["type"] in {"p", "u"}
        }
        expected_index_keys = set(inventory["indexes"]) | implicit_index_keys
        if set(live_indexes) != expected_index_keys:
            failures.append("live index set mismatch")
        index_by_oid = {row["oid"]: (key, row) for key, row in live_indexes.items()}
        for (table, constraint_name), constraint in sorted(inventory["constraints"].items()):
            if constraint["type"] not in {"p", "u"}:
                continue
            live_constraint = live_constraints.get((table, constraint_name))
            if live_constraint is None:
                continue
            linked = index_by_oid.get(live_constraint["index_oid"])
            if linked is None:
                failures.append(f"constraint backing index missing {table}.{constraint_name}")
                continue
            _index_key, index = linked
            table_owner = inventory["tables"][table]["owner"]
            if index["table_schema"] + "." + index["table"] != table or not index["unique"] or index["primary"] != (constraint["type"] == "p") or index["owner"] != table_owner:
                failures.append(f"constraint backing index mismatch {table}.{constraint_name}")
        probe_index_rows: dict[tuple[str, str], dict[str, Any]] = {}
        for index_key, (probe_table, probe_index) in sorted(probes["indexes"].items()):
            probe_index_rows[index_key] = _read_indexes_for_relation(cursor, probe_table).get(probe_index, {})
        explicit_indexes_compared = 0
        for index_key, expected in sorted(inventory["indexes"].items()):
            live = live_indexes.get(index_key)
            probe = probe_index_rows.get(index_key)
            if live is None or not probe:
                continue
            table = expected["table"]
            live_shape = _index_key_shape(live["key"], live_attnum_names.get(table, {}))
            if live["table_schema"] + "." + live["table"] != table:
                failures.append(f"explicit index table mismatch {index_key[1]}")
            if live["unique"] != expected["unique"] or live["primary"] or live["method"] != "btree":
                failures.append(f"explicit index properties mismatch {index_key[1]}")
            if live_shape != tuple(expected["key_shape"]):
                failures.append(f"explicit index key shape mismatch {index_key[1]}")
            if live["expression"] != probe.get("expression") or live["predicate"] != probe.get("predicate"):
                failures.append(f"explicit index expression or predicate mismatch {index_key[1]}")
            if live["owner"] != inventory["tables"][table]["owner"]:
                failures.append(f"explicit index owner mismatch {index_key[1]}")
            explicit_indexes_compared += 1
        stats["explicit_indexes_compared"] = explicit_indexes_compared
        stats["indexes_exact"] = len(set(live_indexes) & expected_index_keys)

        acl_rows: list[tuple[str, str, str, int, str, bool]] = []
        acl_queries = [
            (
                "schema",
                """
                SELECT n.nspname, pg_get_userbyid(n.nspowner), acl.grantee, acl.privilege_type, acl.is_grantable
                FROM pg_namespace n
                CROSS JOIN LATERAL aclexplode(COALESCE(n.nspacl, acldefault('n', n.nspowner))) AS acl
                WHERE n.nspname = ANY(%s)
                """,
            ),
            (
                "table",
                """
                SELECT n.nspname || '.' || c.relname, pg_get_userbyid(c.relowner), acl.grantee, acl.privilege_type, acl.is_grantable
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) AS acl
                WHERE c.relkind = 'r' AND n.nspname = ANY(%s)
                """,
            ),
            (
                "function",
                """
                SELECT n.nspname || '.' || p.proname, pg_get_userbyid(p.proowner), acl.grantee, acl.privilege_type, acl.is_grantable
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                CROSS JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) AS acl
                WHERE n.nspname = ANY(%s)
                """,
            ),
            (
                "column",
                """
                SELECT n.nspname || '.' || c.relname || '.' || a.attname, pg_get_userbyid(c.relowner), acl.grantee, acl.privilege_type, acl.is_grantable
                FROM pg_attribute a
                JOIN pg_class c ON c.oid = a.attrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                CROSS JOIN LATERAL aclexplode(a.attacl) AS acl
                WHERE c.relkind = 'r' AND n.nspname = ANY(%s)
                  AND a.attnum > 0 AND NOT a.attisdropped AND a.attacl IS NOT NULL
                """,
            ),
        ]
        for object_type, query in acl_queries:
            cursor.execute(query, (schema_names,))
            for object_name, owner, grantee_oid, privilege, grantable in cursor.fetchall():
                acl_rows.append((object_type, str(object_name), str(owner), int(grantee_oid), str(privilege), bool(grantable)))
        if any(row[0] == "column" for row in acl_rows):
            failures.append("explicit column-level ACL entries are outside the contracted object ACL inventory")
        actual_grants: set[tuple[str, str, str, str]] = set()
        grant_options: list[tuple[str, str, str, str]] = []
        for object_type, object_name, owner, grantee_oid, privilege, grantable in acl_rows:
            if object_type == "function" and object_name in ignore_functions:
                # Later-gate functions carry their own authorization surface and
                # are validated by the G2 additions check, not by the G1 baseline.
                continue
            grantee = "PUBLIC" if grantee_oid == 0 else role_oid_names.get(grantee_oid, "<oid:" + str(grantee_oid) + ">")
            if grantee == owner:
                continue
            actual_grants.add((object_type, object_name, privilege, grantee))
            if grantable:
                grant_options.append((object_type, object_name, privilege, grantee))
        expected_grants: set[tuple[str, str, str, str]] = set()
        for object_type, object_name, privilege, grantee in inventory["grants"]:
            if grantee != _object_owner(inventory, object_type, object_name):
                expected_grants.add((object_type, object_name, privilege, grantee))
        if actual_grants != expected_grants:
            missing = len(expected_grants - actual_grants)
            extra = len(actual_grants - expected_grants)
            failures.append(f"object grant/revoke effective ACL mismatch missing={missing} extra={extra}")
        if grant_options:
            failures.append("a live grant carries GRANT OPTION")
        for object_type, object_name, grantee in inventory["object_revokes"]:
            if any(row[0] == object_type and row[1] == object_name and row[3] == grantee for row in actual_grants):
                failures.append(f"revoked PUBLIC privilege remains on {object_name}")
        runtime_writes = {
            (object_type, object_name, privilege)
            for object_type, object_name, privilege, grantee in actual_grants
            if object_type == "table"
            and object_name in {"v29_cordis.session_bindings", "v29_cordis.requests"}
            and grantee == "v29_runtime"
            and privilege in {"INSERT", "UPDATE", "DELETE", "TRUNCATE"}
        }
        if runtime_writes:
            failures.append("v29_runtime has write privilege on Cordis session authority tables")
        stats["object_grants_exact"] = len(actual_grants & expected_grants)
        stats["object_grants_expected"] = len(expected_grants)

    stats["inventory_failures"] = len(failures)
    result.stats.update(stats)
    for detail in failures[:8]:
        _record_live_failure(result, detail)
    return not failures

def _read_object_acl_observation(cursor, inventory: Mapping[str, Any]) -> dict[str, Any]:
    schema_names = sorted(inventory["schemas"])
    cursor.execute("SELECT oid, rolname FROM pg_roles WHERE rolname LIKE 'v29_%%'")
    role_names = {int(oid): str(name) for oid, name in cursor.fetchall()}

    def principal_name(oid: int) -> str:
        if oid == 0:
            return "PUBLIC"
        return role_names.get(int(oid), "<oid:" + str(int(oid)) + ">")

    rows: list[dict[str, Any]] = []
    queries = [
        (
            "schema",
            """
            SELECT n.nspname, pg_get_userbyid(n.nspowner), acl.grantee, acl.privilege_type, acl.is_grantable, acl.grantor
            FROM pg_namespace n
            CROSS JOIN LATERAL aclexplode(COALESCE(n.nspacl, acldefault('n', n.nspowner))) AS acl
            WHERE n.nspname = ANY(%s)
            """,
        ),
        (
            "table",
            """
            SELECT n.nspname || '.' || c.relname, pg_get_userbyid(c.relowner), acl.grantee, acl.privilege_type, acl.is_grantable, acl.grantor
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) AS acl
            WHERE c.relkind = 'r' AND n.nspname = ANY(%s)
            """,
        ),
        (
            "function",
            """
            SELECT n.nspname || '.' || p.proname, pg_get_userbyid(p.proowner), acl.grantee, acl.privilege_type, acl.is_grantable, acl.grantor
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            CROSS JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) AS acl
            WHERE n.nspname = ANY(%s)
            """,
        ),
        (
            "column",
            """
            SELECT n.nspname || '.' || c.relname || '.' || a.attname, pg_get_userbyid(c.relowner), acl.grantee, acl.privilege_type, acl.is_grantable, acl.grantor
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            CROSS JOIN LATERAL aclexplode(a.attacl) AS acl
            WHERE c.relkind = 'r' AND n.nspname = ANY(%s)
              AND a.attnum > 0 AND NOT a.attisdropped AND a.attacl IS NOT NULL
            """,
        ),
    ]
    for object_type, query in queries:
        cursor.execute(query, (schema_names,))
        for object_name, owner, grantee_oid, privilege, grantable, grantor_oid in cursor.fetchall():
            rows.append({
                "object_type": object_type,
                "object_name": str(object_name),
                "owner": str(owner),
                "grantee": principal_name(int(grantee_oid)),
                "privilege_type": str(privilege),
                "is_grantable": bool(grantable),
                "grantor": principal_name(int(grantor_oid)),
            })
    rows.sort(key=lambda row: (
        row["object_type"], row["object_name"], row["owner"], row["grantee"], row["privilege_type"], row["is_grantable"], row["grantor"]
    ))
    return {"rows": rows, "row_count": len(rows), "digest": hashlib.sha256(canonical_json_bytes(rows)).hexdigest()}


def _validate_exact_inventory_transaction(
    connection,
    inventory: Mapping[str, Any],
    result: LiveValidationResult,
    *,
    probe_token: str,
) -> bool:
    savepoint = _acl_savepoint_name("exact", probe_token, 0)
    ok = False
    validation_error: str | None = None
    cleanup_error: str | None = None
    survivors = -1
    with connection.cursor() as cursor:
        try:
            cursor.execute("SAVEPOINT " + savepoint)
            try:
                ok = bool(_validate_exact_inventory(connection, inventory, result))
            except (MigrationApplyError, psycopg2.Error) as exc:
                validation_error = type(exc).__name__ + ":" + str(getattr(exc, "pgcode", None) or getattr(exc, "reason", "error"))
            try:
                cursor.execute("ROLLBACK TO SAVEPOINT " + savepoint)
                cursor.execute("RELEASE SAVEPOINT " + savepoint)
            except psycopg2.Error as exc:
                cleanup_error = type(exc).__name__ + ":" + str(getattr(exc, "pgcode", None) or "error")
            if cleanup_error is None:
                cursor.execute(
                    """
                    SELECT count(*)
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.oid = pg_my_temp_schema() AND c.relname LIKE 'v29_probe_%%'
                    """
                )
                survivors = int(cursor.fetchone()[0])
        except psycopg2.Error as exc:
            cleanup_error = cleanup_error or type(exc).__name__ + ":" + str(getattr(exc, "pgcode", None) or "error")
    result.stats["exact_inventory_temp_probe_survivors"] = survivors
    result.stats["exact_inventory_transaction_cleanup_error"] = cleanup_error
    if validation_error is not None:
        result.stats["exact_inventory_transaction_error"] = validation_error
        _record_live_failure(result, "exact inventory transaction validation unavailable " + validation_error)
    if cleanup_error is not None:
        _record_live_failure(result, "exact inventory temporary probe cleanup failed " + cleanup_error)
    if survivors != 0:
        _record_live_failure(result, "exact inventory temporary probe survivors remain")
    return ok and validation_error is None and cleanup_error is None and survivors == 0



def _proof_identifier(value: str, label: str) -> str:
    if re.fullmatch(r"[a-z_][a-z0-9_]*", value) is None or len(value) > 63:
        raise MigrationApplyError("catalog_validation_unsupported", f"unsupported {label} identifier in default ACL proof")
    return '"' + value + '"'


def _default_acl_validation_plan(inventory: Mapping[str, Any]) -> DefaultAclValidationPlan:
    entries = _validated_default_acl_inventory(inventory["default_acl_revokes"])
    bindings = _default_acl_probe_binding_map()
    object_type_codes = {"table": "r", "function": "f"}
    configuration_checks: list[DefaultAclGlobalConfigurationCheck] = []
    creation_probes: list[DefaultAclCreationProbe] = []
    for entry in sorted(entries, key=_default_acl_sort_key):
        if entry.schema is None:
            binding = bindings.get(entry.role)
            if binding is None:
                _inventory_fail(f"default ACL global declaration role {entry.role} lacks a probe binding")
            probe_schema = binding.schema
            probe_schema_source = "default_acl_probe_binding"
            probe_schema_provenance = binding.provenance
            configuration_checks.append(DefaultAclGlobalConfigurationCheck(
                entry.role,
                entry.object_type,
                0,
                object_type_codes[entry.object_type],
            ))
        else:
            probe_schema = entry.schema
            probe_schema_source = "declaration_scope"
            probe_schema_provenance = None
        creation_probes.append(DefaultAclCreationProbe(
            entry.role,
            entry.object_type,
            entry.schema,
            probe_schema,
            probe_schema_source,
            probe_schema_provenance,
        ))
    return DefaultAclValidationPlan(tuple(configuration_checks), tuple(creation_probes))


def _default_acl_live_probe_plan(inventory: Mapping[str, Any]) -> DefaultAclValidationPlan:
    return _default_acl_validation_plan(inventory)


def _default_acl_probe_sql(schema: str, object_type: str, probe_name: str | None = None) -> tuple[str, str, str, str]:
    schema_sql = _proof_identifier(schema, "schema")
    if probe_name is not None:
        _proof_identifier(probe_name, "probe object")
    if object_type == "table":
        probe_name = probe_name or "v29_g1_acl_probe_table"
        create_sql = f"CREATE TABLE {schema_sql}.\"{probe_name}\" (probe_id integer)"
        exists_query = """
            SELECT EXISTS (
                SELECT 1
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = %s AND c.relname = %s
            )
        """
        acl_query = """
            SELECT pg_get_userbyid(c.relowner), acl.grantee, acl.privilege_type, acl.is_grantable, acl.grantor
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            LEFT JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) AS acl ON TRUE
            WHERE n.nspname = %s AND c.relname = %s AND c.relkind = 'r'
        """
        return probe_name, create_sql, exists_query, acl_query
    if object_type == "function":
        probe_name = probe_name or "v29_g1_acl_probe_function"
        create_sql = (
            f"CREATE FUNCTION {schema_sql}.\"{probe_name}\"() RETURNS integer LANGUAGE sql "
            "AS $v29_acl_probe$ SELECT 1; $v29_acl_probe$"
        )
        exists_query = """
            SELECT EXISTS (
                SELECT 1
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = %s AND p.proname = %s
            )
        """
        acl_query = """
            SELECT pg_get_userbyid(p.proowner), acl.grantee, acl.privilege_type, acl.is_grantable, acl.grantor
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            LEFT JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) AS acl ON TRUE
            WHERE n.nspname = %s AND p.proname = %s
        """
        return probe_name, create_sql, exists_query, acl_query
    raise MigrationApplyError("catalog_validation_unsupported", "default ACL proof object type outside table/function inventory")


def _default_acl_acl_problem_tokens(acl_entries: Iterable[tuple[int, str, bool, int]], owner_oid: int) -> list[str]:
    entries = list(acl_entries)
    problems: list[str] = []
    if any(grantee_oid == 0 for grantee_oid, _privilege, _grantable, _grantor_oid in entries):
        problems.append("public_grantee")
    if any(grantee_oid not in (0, owner_oid) for grantee_oid, _privilege, _grantable, _grantor_oid in entries):
        problems.append("unexpected_grantee")
    if any(grantable for _grantee_oid, _privilege, grantable, _grantor_oid in entries):
        problems.append("grant_option")
    if any(grantor_oid != owner_oid for _grantee_oid, _privilege, _grantable, grantor_oid in entries):
        problems.append("wrong_grantor")
    return problems


def _group_default_acl_rows(rows: Iterable[tuple[Any, ...]]) -> dict[tuple[str, int, str], dict[str, Any]]:
    catalog_entries: dict[tuple[str, int, str], dict[str, Any]] = {}
    for role_name, row_role_oid, default_oid, namespace, schema_name, object_type, grantee_oid, privilege, grantable, grantor_oid in rows:
        role = str(role_name)
        if not role.startswith("v29_"):
            continue
        key = (role, int(namespace), str(object_type))
        entry = catalog_entries.setdefault(key, {"row_oids": set(), "role_oid": int(row_role_oid), "schema": None, "acl": []})
        entry["row_oids"].add(int(default_oid))
        if schema_name is not None:
            entry["schema"] = str(schema_name)
        if grantee_oid is not None:
            entry["acl"].append((int(grantee_oid), str(privilege), bool(grantable), int(grantor_oid)))
    return catalog_entries


def _query_default_acl_catalog(connection, bindings: Mapping[str, DefaultAclProbeBinding]) -> tuple[dict[str, int], dict[tuple[str, int, str], dict[str, Any]]]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT rolname, oid FROM pg_roles WHERE rolname = ANY(%s)", (sorted(bindings),))
        role_oids = {str(role): int(oid) for role, oid in cursor.fetchall()}
        cursor.execute(
            """
            SELECT r.rolname, r.oid, d.oid, d.defaclnamespace, n.nspname, d.defaclobjtype,
                   acl.grantee, acl.privilege_type, acl.is_grantable, acl.grantor
            FROM pg_default_acl d
            JOIN pg_roles r ON r.oid = d.defaclrole
            LEFT JOIN pg_namespace n ON n.oid = d.defaclnamespace
            LEFT JOIN LATERAL aclexplode(d.defaclacl) AS acl ON TRUE
            ORDER BY r.rolname, d.defaclnamespace, d.defaclobjtype, acl.grantee, acl.privilege_type
            """
        )
        catalog_entries = _group_default_acl_rows(cursor.fetchall())
    return role_oids, catalog_entries


def _read_default_acl_catalog_entries(cursor) -> dict[tuple[str, int, str], dict[str, Any]]:
    cursor.execute(
        """
        SELECT r.rolname, r.oid, d.oid, d.defaclnamespace, n.nspname, d.defaclobjtype,
               acl.grantee, acl.privilege_type, acl.is_grantable, acl.grantor
        FROM pg_default_acl d
        JOIN pg_roles r ON r.oid = d.defaclrole
        LEFT JOIN pg_namespace n ON n.oid = d.defaclnamespace
        LEFT JOIN LATERAL aclexplode(d.defaclacl) AS acl ON TRUE
        ORDER BY r.rolname, d.defaclnamespace, d.defaclobjtype, acl.grantee, acl.privilege_type
        """
    )
    return _group_default_acl_rows(cursor.fetchall())


def _canonical_default_acl_observation(catalog_entries: Mapping[tuple[str, int, str], Mapping[str, Any]]) -> dict[str, Any]:
    role_names_by_oid: dict[int, str] = {}
    for (role, _namespace, _object_type), entry in catalog_entries.items():
        role_names_by_oid[int(entry["role_oid"])] = str(role)

    def principal_name(oid: int) -> str:
        if oid == 0:
            return "PUBLIC"
        return role_names_by_oid.get(int(oid), "<oid:" + str(int(oid)) + ">")

    rows: list[dict[str, Any]] = []
    for (role, namespace, object_type), entry in sorted(catalog_entries.items()):
        acl_rows = []
        for grantee_oid, privilege, grantable, grantor_oid in sorted(set(entry["acl"])):
            acl_rows.append({
                "grantee": principal_name(grantee_oid),
                "privilege_type": str(privilege),
                "is_grantable": bool(grantable),
                "grantor": principal_name(grantor_oid),
            })
        acl_rows.sort(key=lambda row: (row["grantee"], row["privilege_type"], row["is_grantable"], row["grantor"]))
        rows.append({
            "role": str(role),
            "namespace": int(namespace),
            "schema": entry["schema"],
            "object_type": str(object_type),
            "row_count": len(entry["row_oids"]),
            "acl": acl_rows,
        })
    return {
        "rows": rows,
        "row_count": len(rows),
        "digest": hashlib.sha256(canonical_json_bytes(rows)).hexdigest(),
    }


def _read_default_acl_observation(cursor) -> dict[str, Any]:
    return _canonical_default_acl_observation(_read_default_acl_catalog_entries(cursor))


def _owner_only_default_acl(row: Mapping[str, Any], expected_privileges: frozenset[str]) -> bool:
    role = row.get("role")
    acl = row.get("acl")
    if type(role) is not str or type(acl) is not list or not acl:
        return False
    privileges: set[str] = set()
    for entry in acl:
        if type(entry) is not dict:
            return False
        if entry.get("grantee") != role or entry.get("grantor") != role:
            return False
        if entry.get("is_grantable") is not False:
            return False
        privilege = entry.get("privilege_type")
        if type(privilege) is not str:
            return False
        privileges.add(privilege)
    return privileges == set(expected_privileges)


def _owner_only_function_acl(row: Mapping[str, Any]) -> bool:
    return _owner_only_default_acl(row, frozenset({"EXECUTE"}))


def _owner_only_table_acl(row: Mapping[str, Any]) -> bool:
    return _owner_only_default_acl(
        row,
        frozenset({"SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER", "MAINTAIN"}),
    )


def _default_acl_shape_info(observation: Mapping[str, Any]) -> dict[str, Any]:
    bindings = _default_acl_probe_binding_map()
    rows = observation.get("rows", [])
    global_function_roles: set[str] = set()
    schema_function_roles: set[str] = set()
    unexpected: list[str] = []
    for row in rows if type(rows) is list else []:
        role = row.get("role")
        schema = row.get("schema")
        namespace = row.get("namespace")
        object_type = row.get("object_type")
        label = f"{role}:{schema if schema is not None else '<global>'}:{object_type}"
        binding = bindings.get(role) if type(role) is str else None
        if binding is None or row.get("row_count") != 1:
            unexpected.append(label + ":row_shape")
            continue
        if namespace == 0:
            if object_type == "f" and schema is None and _owner_only_function_acl(row):
                global_function_roles.add(str(role))
            else:
                unexpected.append(label + ":unexpected_global")
            continue
        if schema != binding.schema:
            unexpected.append(label + ":wrong_schema")
            continue
        if object_type == "f":
            if _owner_only_function_acl(row):
                schema_function_roles.add(str(role))
            else:
                unexpected.append(label + ":defeating_schema_function_row")
        elif object_type == "r":
            if not _owner_only_table_acl(row):
                unexpected.append(label + ":defeating_schema_table_row")
        else:
            unexpected.append(label + ":unsupported_schema_row")
    if unexpected:
        shape = "unexpected"
    elif len(global_function_roles) == 0 and len(schema_function_roles) in {0, 4}:
        shape = "legacy_uncorrected"
    elif len(global_function_roles) == 4 and len(schema_function_roles) in {0, 4}:
        shape = "corrected"
    else:
        shape = "unexpected"
    return {
        "shape": shape,
        "global_function_roles": len(global_function_roles),
        "schema_local_function_roles": len(schema_function_roles),
        "unexpected": unexpected,
    }


def _classify_g1_default_acl_shape(observation: Mapping[str, Any]) -> str:
    return str(_default_acl_shape_info(observation)["shape"])


def _g1_acl_probe_token(correlation_id: object) -> str:
    text = str(correlation_id).lower()
    compact = text.replace("-", "")
    if re.fullmatch(r"[0-9a-f]{32}", compact) is not None and len(text) in {32, 36}:
        return compact
    return hashlib.sha256(("v29-acl-probe:" + text).encode("utf-8")).hexdigest()[:32]


def _g1_acl_probe_name(correlation_id: object, object_type: str) -> str:
    suffix = {"table": "t", "function": "f"}.get(object_type)
    if suffix is None:
        raise MigrationApplyError("catalog_validation_unsupported", "probe name object type outside table/function")
    name = "v29aclp_" + _g1_acl_probe_token(correlation_id) + "_" + suffix
    if len(name) > 63:
        raise MigrationApplyError("catalog_validation_unsupported", "probe name exceeds PostgreSQL identifier length")
    return name


def _acl_savepoint_name(kind: str, token: str, index: int) -> str:
    if re.fullmatch(r"[a-z0-9_]+", kind) is None or re.fullmatch(r"[0-9a-f]{32}", token) is None:
        raise MigrationApplyError("catalog_validation_unsupported", "savepoint kind or token is not identifier safe")
    name = f"v29sp_{kind}_{token}_{index}"
    if len(name) > 63:
        raise MigrationApplyError("catalog_validation_unsupported", "savepoint name exceeds PostgreSQL identifier length")
    return name


@dataclass
class _DefaultAclProbeExecution:
    rows: list[tuple[Any, ...]] = field(default_factory=list)
    probe_error: str | None = None
    created: bool = False
    owner_oid: int | None = None


def _execute_default_acl_probe_compat(
    connection,
    *,
    role: str,
    schema: str,
    object_type: str,
    create_sql: str,
    exists_query: str,
    acl_query: str,
    probe_name: str,
    failures: list[str],
) -> _DefaultAclProbeExecution:
    execution = _DefaultAclProbeExecution()
    reset_needed = False
    try:
        with connection.cursor() as cursor:
            cursor.execute(exists_query, (schema, probe_name))
            existence_row = cursor.fetchone()
            preexisting = bool(existence_row[0]) if existence_row is not None else True
            if preexisting:
                execution.probe_error = "preexisting_probe_object"
            else:
                cursor.execute("SELECT oid FROM pg_roles WHERE rolname = %s", (role,))
                owner_row = cursor.fetchone()
                if owner_row is None:
                    execution.probe_error = "role_missing"
                else:
                    execution.owner_oid = int(owner_row[0])
                    cursor.execute("SET ROLE " + _proof_identifier(role, "role"))
                    reset_needed = True
                    cursor.execute(create_sql)
                    execution.created = True
                    cursor.execute(acl_query, (schema, probe_name))
                    execution.rows = list(cursor.fetchall())
                    cursor.execute("RESET ROLE")
                    reset_needed = False
    except psycopg2.Error as exc:
        sqlstate = getattr(exc, "pgcode", None) or "error"
        execution.probe_error = f"{type(exc).__name__}:{sqlstate}"
    finally:
        connection.rollback()
        if reset_needed:
            try:
                with connection.cursor() as cursor:
                    cursor.execute("RESET ROLE")
            except psycopg2.Error:
                failures.append(f"default ACL probe role reset failed {role} {schema} {object_type}")
            connection.rollback()
    return execution


def _execute_default_acl_probe_savepoint(
    connection,
    *,
    role: str,
    schema: str,
    object_type: str,
    create_sql: str,
    exists_query: str,
    acl_query: str,
    probe_name: str,
    savepoint: str,
) -> _DefaultAclProbeExecution:
    execution = _DefaultAclProbeExecution()
    savepoint_open = False
    cleanup_error: str | None = None
    try:
        with connection.cursor() as cursor:
            try:
                cursor.execute("SAVEPOINT " + savepoint)
                savepoint_open = True
                cursor.execute(exists_query, (schema, probe_name))
                existence_row = cursor.fetchone()
                preexisting = bool(existence_row[0]) if existence_row is not None else True
                if preexisting:
                    execution.probe_error = "preexisting_probe_object"
                else:
                    cursor.execute("SELECT oid FROM pg_roles WHERE rolname = %s", (role,))
                    owner_row = cursor.fetchone()
                    if owner_row is None:
                        execution.probe_error = "role_missing"
                    else:
                        execution.owner_oid = int(owner_row[0])
                        cursor.execute("SELECT current_user, session_user")
                        baseline_row = cursor.fetchone()
                        baseline_current = str(baseline_row[0]) if baseline_row is not None else ""
                        baseline_session = str(baseline_row[1]) if baseline_row is not None else ""
                        if not baseline_current or baseline_current != baseline_session:
                            execution.probe_error = "role_baseline_invalid"
                        else:
                            cursor.execute("SET LOCAL ROLE " + _proof_identifier(role, "role"))
                            cursor.execute(create_sql)
                            execution.created = True
                            cursor.execute(acl_query, (schema, probe_name))
                            execution.rows = list(cursor.fetchall())
                            cursor.execute("RESET ROLE")
            except psycopg2.Error as exc:
                sqlstate = getattr(exc, "pgcode", None) or "error"
                execution.probe_error = f"{type(exc).__name__}:{sqlstate}"
            if savepoint_open:
                try:
                    cursor.execute("ROLLBACK TO SAVEPOINT " + savepoint)
                    cursor.execute("SELECT current_user, session_user")
                    current_user_row = cursor.fetchone()
                    if (
                        current_user_row is None
                        or str(current_user_row[0]) != str(current_user_row[1])
                    ):
                        execution.probe_error = execution.probe_error or "role_reset_failed"
                    cursor.execute("RELEASE SAVEPOINT " + savepoint)
                except psycopg2.Error as exc:
                    sqlstate = getattr(exc, "pgcode", None) or "error"
                    cleanup_error = f"{type(exc).__name__}:{sqlstate}"
    except psycopg2.Error as exc:
        sqlstate = getattr(exc, "pgcode", None) or "error"
        execution.probe_error = execution.probe_error or f"{type(exc).__name__}:{sqlstate}"
    if cleanup_error is not None:
        execution.probe_error = execution.probe_error or "probe_cleanup_" + cleanup_error
    return execution


def _validate_default_acl_revokes_impl(
    connection,
    inventory: Mapping[str, Any],
    result: LiveValidationResult,
    *,
    allow_historical_schema_local_rows: bool,
    transaction_bound: bool,
    probe_token: str | None,
    required_shape: str | None,
) -> bool:
    failures: list[str] = []
    passed = 0
    table_passed = 0
    function_passed = 0
    details: list[str] = []
    catalog_details: list[str] = []
    probe_identities: list[dict[str, str]] = []
    probe_cleanup_expected = 0
    probe_cleanup_absent = 0
    probe_plan = _default_acl_live_probe_plan(inventory)
    expected = probe_plan.creation_probes
    bindings = _default_acl_probe_binding_map()
    stats: dict[str, Any] = {
        "default_acl_global_rows_expected": len(probe_plan.global_configuration_checks),
        "default_acl_global_rows_exact": 0,
        "default_acl_catalog_rows_seen": 0,
        "default_acl_schema_local_rows_seen": 0,
        "default_acl_schema_local_rows_with_defeating_grants": 0,
        "default_acl_catalog_details": [],
        "default_acl_probes_expected": len(expected),
        "default_acl_table_probes_expected": sum(1 for probe in expected if probe.object_type == "table"),
        "default_acl_function_probes_expected": sum(1 for probe in expected if probe.object_type == "function"),
        "default_acl_probes_without_public": 0,
        "default_acl_table_probes_without_public": 0,
        "default_acl_function_probes_without_public": 0,
        "default_acl_probe_failures": 0,
        "default_acl_probe_details": [],
        "default_acl_probe_identities": [],
        "default_acl_probe_cleanup_expected": 0,
        "default_acl_probe_cleanup_absent": 0,
    }

    if not transaction_bound:
        connection.rollback()
    role_oids: dict[str, int] = {}
    catalog_entries: dict[tuple[str, int, str], dict[str, Any]] = {}
    initial_catalog_digest: str | None = None
    try:
        role_oids, catalog_entries = _query_default_acl_catalog(connection, bindings)
        initial_catalog_digest = _canonical_default_acl_observation(catalog_entries)["digest"]
    except psycopg2.Error as exc:
        sqlstate = getattr(exc, "pgcode", None) or "error"
        failures.append(f"default ACL catalog query unavailable {type(exc).__name__}:{sqlstate}")
        catalog_details.append("catalog=query_error")
    finally:
        if not transaction_bound:
            connection.rollback()

    for role in sorted(set(bindings) - set(role_oids)):
        failures.append(f"default ACL probe role missing {role}")
        catalog_details.append(f"{role}=role_missing")

    catalog_observation = _canonical_default_acl_observation(catalog_entries)
    stats["default_acl_catalog_rows_seen"] = len(catalog_entries)
    stats["default_acl_observation_digest"] = catalog_observation["digest"]
    if transaction_bound and required_shape is not None:
        shape_info = _default_acl_shape_info(catalog_observation)
        stats["default_acl_shape"] = shape_info["shape"]
        stats["default_acl_shape_global_function_roles"] = shape_info["global_function_roles"]
        stats["default_acl_shape_schema_local_function_roles"] = shape_info["schema_local_function_roles"]
        shape_ok = shape_info["shape"] == "corrected"
        if required_shape == "current":
            shape_ok = shape_ok and shape_info["schema_local_function_roles"] == 0
        elif required_shape == "legacy_corrected":
            shape_ok = shape_ok and shape_info["schema_local_function_roles"] in {0, 4}
        else:
            shape_ok = False
        if not shape_ok:
            failures.append(f"default ACL live shape is not {required_shape}")
            catalog_details.append("shape=" + str(shape_info["shape"]))

    expected_global_keys = {
        (check.role, check.expected_defaclnamespace, check.expected_defaclobjtype)
        for check in probe_plan.global_configuration_checks
    }
    global_rows_exact = 0
    for check in probe_plan.global_configuration_checks:
        key = (check.role, check.expected_defaclnamespace, check.expected_defaclobjtype)
        label = f"{check.role}:defaclnamespace={check.expected_defaclnamespace}:defaclobjtype={check.expected_defaclobjtype}"
        entry = catalog_entries.get(key)
        if entry is None:
            failures.append(f"global function default ACL row missing {check.role}")
            catalog_details.append(label + "=missing")
            continue
        owner_oid = role_oids.get(check.role)
        if owner_oid is None:
            catalog_details.append(label + "=role_missing")
            continue
        acl_entries = list(entry["acl"])
        problems = _default_acl_acl_problem_tokens(acl_entries, owner_oid)
        if len(entry["row_oids"]) != 1:
            problems.append("catalog_row_not_unique")
        if not acl_entries:
            problems.append("acl_empty")
        owner_privileges = sorted({privilege for grantee_oid, privilege, _grantable, _grantor_oid in acl_entries if grantee_oid == owner_oid})
        if owner_privileges != ["EXECUTE"]:
            problems.append("owner_privileges")
        if problems:
            failures.append(f"global function default ACL row invalid {check.role} problems={','.join(problems)}")
            catalog_details.append(label + "=invalid:" + ",".join(problems))
            continue
        global_rows_exact += 1
        catalog_details.append(label + "=exact")

    schema_local_rows_seen = 0
    schema_local_rows_with_defeating_grants = 0
    for key in sorted(catalog_entries):
        if key in expected_global_keys:
            continue
        role, namespace, object_type = key
        entry = catalog_entries[key]
        owner_oid = role_oids.get(role, int(entry["role_oid"]))
        acl_entries = list(entry["acl"])
        problems = _default_acl_acl_problem_tokens(acl_entries, owner_oid)
        schema = entry["schema"]
        schema_label = schema if schema is not None else "<missing-schema>"
        label = f"{role}:{schema_label}:{object_type}"
        if namespace == 0:
            failures.append(f"unexpected global default ACL row {label}")
            if problems:
                failures.append(f"unexpected global default ACL row has defeating grants {label} problems={','.join(problems)}")
            catalog_details.append(label + "=unexpected_global")
            continue

        schema_local_rows_seen += 1
        if problems:
            schema_local_rows_with_defeating_grants += 1
            failures.append(f"schema-local default ACL row grants defeat revocation {label} problems={','.join(problems)}")
        binding = bindings.get(role)
        if binding is None:
            failures.append(f"default ACL row role outside contracted probe bindings {label}")
        elif schema != binding.schema:
            failures.append(f"default ACL row schema mismatch {label}")
        elif object_type == "f" and not allow_historical_schema_local_rows:
            failures.append(f"schema-local function default ACL row remains in current generation {label}")
        elif object_type not in {"r", "f"}:
            failures.append(f"default ACL row object type outside table/function {label}")
        catalog_details.append(label + "=schema_local_inspected")

    for probe_index, probe in enumerate(expected):
        role = probe.role
        schema = probe.probe_schema
        object_type = probe.object_type
        if transaction_bound:
            if probe_token is None:
                raise MigrationApplyError("catalog_validation_unsupported", "transaction-bound default ACL validation lacks a probe token")
            probe_name = _g1_acl_probe_name(probe_token, object_type)
        else:
            probe_name = None
        probe_name, create_sql, exists_query, acl_query = _default_acl_probe_sql(schema, object_type, probe_name)
        if transaction_bound:
            execution = _execute_default_acl_probe_savepoint(
                connection,
                role=role,
                schema=schema,
                object_type=object_type,
                create_sql=create_sql,
                exists_query=exists_query,
                acl_query=acl_query,
                probe_name=probe_name,
                savepoint=_acl_savepoint_name("acl", probe_token or "", probe_index),
            )
        else:
            execution = _execute_default_acl_probe_compat(
                connection,
                role=role,
                schema=schema,
                object_type=object_type,
                create_sql=create_sql,
                exists_query=exists_query,
                acl_query=acl_query,
                probe_name=probe_name,
                failures=failures,
            )
        rows = execution.rows
        probe_error = execution.probe_error
        owner_oid = execution.owner_oid
        created = execution.created
        probe_identities.append({
            "role": role,
            "schema": schema,
            "object_type": object_type,
            "object_name": probe_name,
        })

        label = f"{role}:{schema}:{object_type}"
        if created:
            probe_cleanup_expected += 1
            try:
                with connection.cursor() as cursor:
                    cursor.execute(exists_query, (schema, probe_name))
                    absence_row = cursor.fetchone()
                    cleanup_absent = bool(absence_row is not None and not bool(absence_row[0]))
            except psycopg2.Error as exc:
                sqlstate = getattr(exc, "pgcode", None) or "error"
                cleanup_absent = False
                failures.append(f"default ACL probe rollback cleanup query failed {label} {sqlstate}")
            finally:
                if not transaction_bound:
                    connection.rollback()
            if cleanup_absent:
                probe_cleanup_absent += 1
            else:
                failures.append(f"default ACL probe rollback cleanup proof missing {label}")
                details.append(label + "=cleanup_uncertain")
                continue

        if probe_error is not None:
            failures.append(f"default ACL probe unavailable {label} {probe_error}")
            details.append(label + "=error")
            continue
        if not rows:
            failures.append(f"default ACL probe object missing {label}")
            details.append(label + "=missing")
            continue
        owner = str(rows[0][0])
        acl_entries: list[tuple[int, str, bool, int]] = []
        malformed_acl_rows = 0
        for _owner, grantee_oid, privilege, grantable, grantor_oid in rows:
            if grantee_oid is None or privilege is None or grantable is None or grantor_oid is None:
                malformed_acl_rows += 1
            else:
                acl_entries.append((int(grantee_oid), str(privilege), bool(grantable), int(grantor_oid)))
        public_privileges = sorted({privilege for grantee_oid, privilege, _grantable, _grantor_oid in acl_entries if grantee_oid == 0})
        owner_privileges = sorted({
            privilege
            for grantee_oid, privilege, _grantable, _grantor_oid in acl_entries
            if owner_oid is not None and grantee_oid == owner_oid
        })
        unexpected_non_owner = sorted({
            privilege
            for grantee_oid, privilege, _grantable, _grantor_oid in acl_entries
            if owner_oid is not None and grantee_oid not in (0, owner_oid)
        })
        grant_options = sorted({privilege for _grantee_oid, privilege, grantable, _grantor_oid in acl_entries if grantable})
        wrong_grantors = sorted({
            privilege
            for _grantee_oid, privilege, _grantable, grantor_oid in acl_entries
            if owner_oid is not None and grantor_oid != owner_oid
        })
        expected_owner_privileges = sorted(
            {"EXECUTE"} if object_type == "function" else {"SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER", "MAINTAIN"}
        )
        if owner != role:
            failures.append(f"default ACL probe owner mismatch {label}")
            details.append(label + "=owner_mismatch")
            continue
        if malformed_acl_rows or not acl_entries:
            failures.append(f"default ACL probe ACL rows malformed {label}")
            details.append(label + "=acl_rows_malformed")
            continue
        if unexpected_non_owner:
            failures.append(f"default ACL probe unexpected non-owner grantee {label} privileges={','.join(unexpected_non_owner)}")
            details.append(label + "=unexpected_grantee")
            continue
        if grant_options:
            failures.append(f"default ACL probe grant option present {label} privileges={','.join(grant_options)}")
            details.append(label + "=grant_option")
            continue
        if wrong_grantors:
            failures.append(f"default ACL probe grantor mismatch {label} privileges={','.join(wrong_grantors)}")
            details.append(label + "=wrong_grantor")
            continue
        if owner_privileges != expected_owner_privileges:
            failures.append(f"default ACL probe owner privilege anomaly {label} privileges={','.join(owner_privileges)}")
            details.append(label + "=owner_privilege_anomaly")
            continue
        if public_privileges:
            failures.append(f"default ACL probe PUBLIC privilege remains {label} privileges={','.join(public_privileges)}")
            details.append(label + "=public_present")
            continue
        passed += 1
        if object_type == "table":
            table_passed += 1
        elif object_type == "function":
            function_passed += 1
        details.append(label + "=no_public")

    if transaction_bound:
        try:
            _post_role_oids, post_catalog_entries = _query_default_acl_catalog(connection, bindings)
            post_digest = _canonical_default_acl_observation(post_catalog_entries)["digest"]
            stats["default_acl_post_probe_observation_digest"] = post_digest
            if initial_catalog_digest is not None and post_digest != initial_catalog_digest:
                failures.append("persistent default ACL state changed during probe cleanup")
                catalog_details.append("post_probe_catalog=changed")
        except psycopg2.Error as exc:
            sqlstate = getattr(exc, "pgcode", None) or "error"
            failures.append(f"post-probe default ACL catalog proof unavailable {type(exc).__name__}:{sqlstate}")
            catalog_details.append("post_probe_catalog=query_error")

    stats["default_acl_global_rows_exact"] = global_rows_exact
    stats["default_acl_schema_local_rows_seen"] = schema_local_rows_seen
    stats["default_acl_schema_local_rows_with_defeating_grants"] = schema_local_rows_with_defeating_grants
    stats["default_acl_catalog_details"] = catalog_details
    stats["default_acl_probes_without_public"] = passed
    stats["default_acl_table_probes_without_public"] = table_passed
    stats["default_acl_function_probes_without_public"] = function_passed
    stats["default_acl_probe_failures"] = len(expected) - passed
    stats["default_acl_probe_details"] = details
    stats["default_acl_probe_identities"] = probe_identities
    stats["default_acl_probe_cleanup_expected"] = probe_cleanup_expected
    stats["default_acl_probe_cleanup_absent"] = probe_cleanup_absent
    result.stats.update(stats)
    for detail in failures[:8]:
        _record_live_failure(result, detail)
    return (
        not failures
        and passed == len(expected)
        and table_passed == 4
        and function_passed == 4
        and global_rows_exact == len(probe_plan.global_configuration_checks)
        and probe_cleanup_absent == probe_cleanup_expected
    )


def _validate_default_acl_revokes(
    connection,
    inventory: Mapping[str, Any],
    result: LiveValidationResult,
    *,
    allow_historical_schema_local_rows: bool = False,
) -> bool:
    return _validate_default_acl_revokes_impl(
        connection,
        inventory,
        result,
        allow_historical_schema_local_rows=allow_historical_schema_local_rows,
        transaction_bound=False,
        probe_token=None,
        required_shape=None,
    )


def _validate_default_acl_revokes_transaction(
    connection,
    inventory: Mapping[str, Any],
    result: LiveValidationResult,
    *,
    allow_historical_schema_local_rows: bool,
    probe_token: str,
    required_shape: str,
) -> bool:
    return _validate_default_acl_revokes_impl(
        connection,
        inventory,
        result,
        allow_historical_schema_local_rows=allow_historical_schema_local_rows,
        transaction_bound=True,
        probe_token=probe_token,
        required_shape=required_shape,
    )


def _confirm_default_acl_probe_absence(connection, result: LiveValidationResult) -> bool:
    failures: list[str] = []
    details: list[str] = []
    absent = 0
    targets: list[tuple[str, str, str, str, str]] = []
    for binding in DEFAULT_ACL_PROBE_BINDINGS:
        for object_type in ("table", "function"):
            probe_name, _create_sql, exists_query, _acl_query = _default_acl_probe_sql(binding.schema, object_type)
            targets.append((binding.role, binding.schema, object_type, probe_name, exists_query))
    with connection.cursor() as cursor:
        for role, schema, object_type, probe_name, exists_query in targets:
            cursor.execute(exists_query, (schema, probe_name))
            row = cursor.fetchone()
            present = bool(row[0]) if row is not None else True
            label = f"{role}:{schema}:{object_type}:{probe_name}"
            if present:
                failures.append(f"default ACL probe object present in fresh session {label}")
                details.append(label + "=present")
            else:
                absent += 1
                details.append(label + "=absent")
    result.stats["default_acl_probe_fresh_session_expected"] = len(targets)
    result.stats["default_acl_probe_fresh_session_absent"] = absent
    result.stats["default_acl_probe_fresh_session_details"] = details
    for detail in failures[:8]:
        _record_live_failure(result, detail)
    return not failures and absent == len(targets)




def _normalized_proconfig_entries(config: Iterable[str]) -> list[str]:
    return sorted(" ".join(str(item).split()) for item in config)


def _exact_proconfig_map(rows: Mapping[str, Mapping[str, Any]], inventory: Mapping[str, Any]) -> bool:
    for name, expected in inventory["functions"].items():
        row = rows.get(name)
        if row is None:
            return False
        expected_entry = "search_path=" + " ".join(expected["search_path"].split())
        if _normalized_proconfig_entries(row["proconfig"]) != [expected_entry]:
            return False
    return True


def _invoke_stub_function(cursor, function_name: str) -> tuple[bool, str, str]:
    if re.fullmatch(r"v29_(?:cordis|exec)\.[A-Za-z_][A-Za-z_0-9]*", function_name) is None:
        raise MigrationApplyError("catalog_validation_unsupported", "stub call function name outside the frozen v29 surface")
    try:
        cursor.execute("SELECT " + function_name + "(%s)", (b"\x00",))
    except psycopg2.Error as exc:
        sqlstate = getattr(exc, "pgcode", None) or getattr(getattr(exc, "diag", None), "sqlstate", None) or "none"
        message = getattr(getattr(exc, "diag", None), "message_primary", None) or str(exc).splitlines()[0]
        return sqlstate == "P0001" and str(message).startswith("v29.g1.not_implemented:"), str(sqlstate), str(message).splitlines()[0]
    return False, "success", "call_returned_successfully"


def _validate_search_path_and_stub_calls(connection, inventory: Mapping[str, Any], result: LiveValidationResult) -> tuple[bool, bool]:
    search_failures: list[str] = []
    stub_failures: list[str] = []
    stats: dict[str, Any] = {
        "proconfig_functions_exact": 0,
        "roles_with_execute_grants": 0,
        "roles_called": 0,
        "stub_calls_total": 0,
        "stub_calls_p0001": 0,
        "fixed_search_path_runtime_call": False,
        "called_functions": [],
    }
    with connection.cursor() as cursor:
        before_rows = _read_function_surface(cursor, sorted(inventory["schemas"]))
    exact_before = _exact_proconfig_map(before_rows, inventory)
    if exact_before:
        stats["proconfig_functions_exact"] = len(inventory["functions"])
    else:
        search_failures.append("one or more functions do not have the exact executable search_path proconfig")

    role_functions: dict[str, set[str]] = {}
    for object_type, object_name, privilege, grantee in inventory["grants"]:
        if object_type == "function" and privilege == "EXECUTE":
            role_functions.setdefault(grantee, set()).add(object_name)
    stats["roles_with_execute_grants"] = len(role_functions)
    if not role_functions or "v29_runtime" not in role_functions:
        stub_failures.append("no executable deriveable granted-role stub call surface")

    connection.rollback()
    old_autocommit = connection.autocommit
    connection.autocommit = True
    call_results: dict[str, tuple[str, bool, str, str]] = {}
    try:
        with connection.cursor() as cursor:
            if "v29_runtime" in role_functions:
                runtime_function = sorted(role_functions["v29_runtime"])[0]
                cursor.execute("SET ROLE v29_runtime")
                try:
                    cursor.execute("SET search_path = public")
                    cursor.execute("SHOW search_path")
                    session_search_path = str(cursor.fetchone()[0])
                    if session_search_path != "public":
                        search_failures.append("session SET search_path=public did not take effect")
                    after_rows = _read_function_surface(cursor, sorted(inventory["schemas"]))
                    if not _exact_proconfig_map(after_rows, inventory):
                        search_failures.append("proconfig changed or is inexact after v29_runtime SET search_path=public")
                    elif before_rows != after_rows:
                        search_failures.append("function catalog rows changed after v29_runtime SET search_path=public")
                    ok, sqlstate, message = _invoke_stub_function(cursor, runtime_function)
                    call_results["v29_runtime"] = (runtime_function, ok, sqlstate, message)
                    stats["fixed_search_path_runtime_call"] = ok and session_search_path == "public"
                finally:
                    cursor.execute("RESET search_path")
                    cursor.execute("RESET ROLE")
            for role in sorted(role_functions):
                if role in call_results:
                    continue
                function_name = sorted(role_functions[role])[0]
                cursor.execute("SET ROLE " + role)
                try:
                    ok, sqlstate, message = _invoke_stub_function(cursor, function_name)
                    call_results[role] = (function_name, ok, sqlstate, message)
                finally:
                    cursor.execute("RESET ROLE")
    finally:
        try:
            with connection.cursor() as cursor:
                cursor.execute("RESET ROLE")
                cursor.execute("RESET search_path")
        finally:
            connection.autocommit = old_autocommit

    stats["roles_called"] = len(call_results)
    stats["stub_calls_total"] = len(call_results)
    stats["stub_calls_p0001"] = sum(1 for _function, ok, _sqlstate, _message in call_results.values() if ok)
    stats["called_functions"] = sorted(role + ":" + value[0] for role, value in call_results.items())
    for role, (function_name, ok, sqlstate, message) in sorted(call_results.items()):
        if not ok:
            stub_failures.append(f"stub call mismatch {role} {function_name} sqlstate={sqlstate}")
    if stats["stub_calls_total"] != len(role_functions) or stats["stub_calls_p0001"] != len(role_functions):
        stub_failures.append("not every granted role produced exactly the expected P0001 stub failure")
    if not stats["fixed_search_path_runtime_call"]:
        search_failures.append("v29_runtime fixed-search_path stub invocation did not produce the expected fail-closed call")
    stats["fixed_search_path_behavioral_proof"] = not search_failures
    result.stats.update(stats)
    for detail in search_failures[:4]:
        _record_live_failure(result, detail)
    for detail in stub_failures[:4]:
        _record_live_failure(result, detail)
    return not search_failures, not stub_failures


_CORRECTION_EVIDENCE_REQUIRED_KEYS = frozenset({
    "schema_id", "v", "correction_id", "attempt_id", "correlation_id", "recorded_at",
    "target_pseudonym", "lineage_classification", "managed_roles", "marker_tuple", "pre_default_acl",
    "post_default_acl", "object_acl_inventory", "probe_outcomes", "cleanup_proof",
    "outcome", "operator_identity", "verifier_identity", "record_digest",
})
_CORRECTION_EVIDENCE_OPTIONAL_KEYS = frozenset({"failure"})
_CORRECTION_FORBIDDEN_TOKENS = (
    "postgresql://", "postgres://", "host=", "hostaddr", "service=", "dbname=", "user=",
    "password", "passfile", "authorization", "bearer ", "api_key", "api-key", "sk-",
    "provider", "prompt", "reasoning", ".s.pgsql", "v29/.scratch",
    "/users/", "/private/tmp/", "/var/folders/", "/tmp/", '"port":', '"dsn":', "dsn=", "socket", "data_path",
)
_UUID_TEXT_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_SHA256_TEXT_RE = re.compile(r"^[0-9a-f]{64}$")


def _correction_managed_roles() -> list[dict[str, str]]:
    return [{"role": binding.role, "schema": binding.schema} for binding in DEFAULT_ACL_PROBE_BINDINGS]


def _scan_correction_evidence_document(document: Mapping[str, Any]) -> None:
    text = canonical_json_bytes(document).decode("utf-8").lower()
    for token in _CORRECTION_FORBIDDEN_TOKENS:
        if token in text:
            raise MigrationConfigurationError("correction evidence contains forbidden connection, secret, or path material")


def _require_evidence_sha256(value: Any, label: str) -> None:
    if type(value) is not str or _SHA256_TEXT_RE.fullmatch(value) is None:
        raise MigrationConfigurationError(label + " is not lowercase sha256 hex")


def _canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _validate_correction_marker_rows(rows: Any) -> None:
    if type(rows) is not list:
        raise MigrationConfigurationError("correction evidence marker rows malformed")
    versions: set[int] = set()
    names: set[str] = set()
    previous_version = 0
    for row in rows:
        if type(row) is not dict or set(row) != {"version", "name", "digest"}:
            raise MigrationConfigurationError("correction evidence marker row shape mismatch")
        version = row["version"]
        name = row["name"]
        if type(version) is not int or version < 1 or version <= previous_version or version in versions:
            raise MigrationConfigurationError("correction evidence marker row versions are not strictly ordered unique integers")
        if type(name) is not str or not name or len(name) > 128 or name in names:
            raise MigrationConfigurationError("correction evidence marker row names are malformed or duplicated")
        _require_evidence_sha256(row["digest"], "marker row digest")
        versions.add(version)
        names.add(name)
        previous_version = version


def _validate_correction_default_acl_rows(rows: Any) -> None:
    if type(rows) is not list:
        raise MigrationConfigurationError("correction evidence default ACL rows malformed")
    for row in rows:
        if type(row) is not dict or set(row) != {"role", "namespace", "schema", "object_type", "row_count", "acl"}:
            raise MigrationConfigurationError("correction evidence default ACL row shape mismatch")
        if type(row["role"]) is not str or not row["role"] or len(row["role"]) > 63:
            raise MigrationConfigurationError("correction evidence default ACL role malformed")
        if type(row["namespace"]) is not int or row["namespace"] < 0:
            raise MigrationConfigurationError("correction evidence default ACL namespace malformed")
        if row["schema"] is not None and (type(row["schema"]) is not str or not row["schema"] or len(row["schema"]) > 63):
            raise MigrationConfigurationError("correction evidence default ACL schema malformed")
        if type(row["object_type"]) is not str or row["object_type"] not in {"r", "f"}:
            raise MigrationConfigurationError("correction evidence default ACL object type outside table/function")
        if type(row["row_count"]) is not int or row["row_count"] < 1:
            raise MigrationConfigurationError("correction evidence default ACL catalog row count malformed")
        acl = row["acl"]
        if type(acl) is not list:
            raise MigrationConfigurationError("correction evidence default ACL acl rows malformed")
        for entry in acl:
            if type(entry) is not dict or set(entry) != {"grantee", "privilege_type", "is_grantable", "grantor"}:
                raise MigrationConfigurationError("correction evidence default ACL acl entry shape mismatch")
            for key in ("grantee", "privilege_type", "grantor"):
                if type(entry[key]) is not str or not entry[key] or len(entry[key]) > 96:
                    raise MigrationConfigurationError("correction evidence default ACL acl entry text malformed")
            if type(entry["is_grantable"]) is not bool:
                raise MigrationConfigurationError("correction evidence default ACL grant-option flag malformed")


def _validate_correction_probe_outcomes(rows: Any) -> None:
    if type(rows) is not list:
        raise MigrationConfigurationError("correction evidence probe outcomes malformed")
    for row in rows:
        if type(row) is not dict or set(row) != {"role", "schema", "object_type", "object_name", "result"}:
            raise MigrationConfigurationError("correction evidence probe outcome row shape mismatch")
        if type(row["role"]) is not str or not row["role"] or len(row["role"]) > 63:
            raise MigrationConfigurationError("correction evidence probe role malformed")
        if type(row["schema"]) is not str or not row["schema"] or len(row["schema"]) > 63:
            raise MigrationConfigurationError("correction evidence probe schema malformed")
        if type(row["object_type"]) is not str or row["object_type"] not in {"table", "function"}:
            raise MigrationConfigurationError("correction evidence probe object type outside table/function")
        if type(row["object_name"]) is not str or re.fullmatch(r"v29aclp_[0-9a-f]{32}_[tf]", row["object_name"]) is None:
            raise MigrationConfigurationError("correction evidence probe object name is not a collision-resistant probe identifier")
        if type(row["result"]) is not str or row["result"] not in {"pass", "fail"}:
            raise MigrationConfigurationError("correction evidence probe result outside pass/fail")


def _validate_correction_cleanup_proof(value: Any) -> None:
    if type(value) is not dict or set(value) != {
        "probe_cleanup_expected", "probe_cleanup_absent", "exact_inventory_temp_probe_survivors", "zero_survivors"
    }:
        raise MigrationConfigurationError("correction evidence cleanup proof shape mismatch")
    for key in ("probe_cleanup_expected", "probe_cleanup_absent"):
        if type(value[key]) is not int or value[key] < 0:
            raise MigrationConfigurationError("correction evidence cleanup count malformed")
    if type(value["exact_inventory_temp_probe_survivors"]) is not int or value["exact_inventory_temp_probe_survivors"] < -1:
        raise MigrationConfigurationError("correction evidence exact-inventory survivor count malformed")
    if type(value["zero_survivors"]) is not bool:
        raise MigrationConfigurationError("correction evidence zero-survivor flag malformed")
    expected_zero = (
        value["probe_cleanup_expected"] == value["probe_cleanup_absent"]
        and value["exact_inventory_temp_probe_survivors"] == 0
    )
    if value["zero_survivors"] != expected_zero:
        raise MigrationConfigurationError("correction evidence cleanup proof is internally inconsistent")


def _validate_correction_evidence_document(document: Any) -> None:
    if type(document) is not dict:
        raise MigrationConfigurationError("correction evidence is not an object")
    actual = set(document)
    required = set(_CORRECTION_EVIDENCE_REQUIRED_KEYS)
    if actual - (required | set(_CORRECTION_EVIDENCE_OPTIONAL_KEYS)) or required - actual:
        raise MigrationConfigurationError("correction evidence key shape mismatch")
    if document["schema_id"] != CORRECTION_RECORD_SCHEMA_ID or document["v"] != 1:
        raise MigrationConfigurationError("correction evidence schema/version mismatch")
    if document["correction_id"] != CORRECTION_ID_G1_DEFAULT_ACL:
        raise MigrationConfigurationError("correction evidence correction id mismatch")
    for key in ("attempt_id", "correlation_id"):
        if type(document[key]) is not str or _UUID_TEXT_RE.fullmatch(document[key]) is None:
            raise MigrationConfigurationError("correction evidence UUID shape mismatch")
    if type(document["recorded_at"]) is not str or not document["recorded_at"].endswith("Z"):
        raise MigrationConfigurationError("correction evidence timestamp shape mismatch")
    _require_evidence_sha256(document["target_pseudonym"], "target pseudonym")
    if type(document["lineage_classification"]) is not str or document["lineage_classification"] not in {"current", "legacy_uncorrected", "legacy_corrected", "unknown", "mixed"}:
        raise MigrationConfigurationError("correction evidence lineage outside closed set")
    if document["managed_roles"] != _correction_managed_roles():
        raise MigrationConfigurationError("correction evidence managed role/schema bindings mismatch")
    if type(document["outcome"]) is not str or document["outcome"] not in CORRECTION_OUTCOMES:
        raise MigrationConfigurationError("correction evidence outcome outside closed set")
    marker_tuple = document["marker_tuple"]
    if type(marker_tuple) is not dict or set(marker_tuple) != {"rows", "digest"}:
        raise MigrationConfigurationError("correction evidence marker tuple shape mismatch")
    _require_evidence_sha256(marker_tuple["digest"], "marker tuple digest")
    _validate_correction_marker_rows(marker_tuple["rows"])
    if marker_tuple["digest"] != _canonical_sha256({"marker_tuple": marker_tuple["rows"]}):
        raise MigrationConfigurationError("correction evidence marker tuple digest does not match its rows")
    for key in ("pre_default_acl", "post_default_acl"):
        value = document[key]
        if type(value) is not dict or set(value) != {"rows", "row_count", "digest"}:
            raise MigrationConfigurationError("correction evidence default ACL observation shape mismatch")
        _require_evidence_sha256(value["digest"], key + " digest")
        _validate_correction_default_acl_rows(value["rows"])
        if value["row_count"] != len(value["rows"]):
            raise MigrationConfigurationError("correction evidence default ACL row_count mismatch")
        if value["digest"] != _canonical_sha256(value["rows"]):
            raise MigrationConfigurationError("correction evidence default ACL digest does not match its rows")
    objects = document["object_acl_inventory"]
    if type(objects) is not dict or set(objects) != {"pre_digest", "post_digest", "unchanged"}:
        raise MigrationConfigurationError("correction evidence object ACL inventory shape mismatch")
    _require_evidence_sha256(objects["pre_digest"], "object ACL pre digest")
    _require_evidence_sha256(objects["post_digest"], "object ACL post digest")
    if type(objects["unchanged"]) is not bool:
        raise MigrationConfigurationError("object ACL unchanged flag malformed")
    if objects["unchanged"] != (objects["pre_digest"] == objects["post_digest"]):
        raise MigrationConfigurationError("object ACL unchanged flag is internally inconsistent")
    _validate_correction_probe_outcomes(document["probe_outcomes"])
    for probe in document["probe_outcomes"]:
        if probe["object_name"] != _g1_acl_probe_name(document["correlation_id"], probe["object_type"]):
            raise MigrationConfigurationError("correction evidence probe object name is not bound to the correction correlation id")
    _validate_correction_cleanup_proof(document["cleanup_proof"])
    if "failure" in document and (type(document["failure"]) is not str or len(document["failure"]) > 500):
        raise MigrationConfigurationError("correction evidence failure text malformed")
    for key in ("operator_identity", "verifier_identity"):
        if type(document[key]) is not str or not document[key] or len(document[key]) > 160:
            raise MigrationConfigurationError("correction evidence identity malformed")
    expected_digest = hashlib.sha256(
        CORRECTION_RECORD_DOMAIN + b"\x00" + canonical_json_bytes({k: v for k, v in document.items() if k != "record_digest"})
    ).hexdigest()
    if document["record_digest"] != expected_digest:
        raise MigrationConfigurationError("correction evidence record digest mismatch")
    _scan_correction_evidence_document(document)


def _read_correction_evidence_payloads(evidence_dir: object) -> list[tuple[str, bytes]]:
    path = Path(evidence_dir) if not isinstance(evidence_dir, Path) else evidence_dir
    if not path.is_dir() or path.is_symlink():
        return []
    try:
        if (path.stat().st_mode & 0o777) != 0o700:
            return []
    except OSError:
        return []
    payloads: list[tuple[str, bytes]] = []
    try:
        for child in sorted(path.iterdir(), key=lambda item: item.name):
            if not child.is_file() or child.is_symlink() or child.suffix != ".json":
                continue
            mode = child.stat().st_mode & 0o777
            if mode != 0o600:
                continue
            payloads.append((child.name, child.read_bytes()))
    except OSError:
        return []
    return payloads


def _select_valid_correction_evidence(
    payloads: Iterable[tuple[str, bytes]],
    *,
    target_pseudonym: str,
    marker_tuple_digest: str,
    default_acl_digest: str,
    object_acl_digest: str,
) -> Mapping[str, Any] | None:
    for _name, payload in payloads:
        try:
            document = json.loads(payload.decode("utf-8"))
            _validate_correction_evidence_document(document)
        except (ValueError, TypeError, UnicodeDecodeError, MigrationConfigurationError):
            continue
        if document["outcome"] not in CORRECTION_EVIDENCE_OUTCOMES:
            continue
        if document["outcome"] == "applied" and document["lineage_classification"] != "legacy_uncorrected":
            continue
        if document["outcome"] == "verified_already_correct" and document["lineage_classification"] != "legacy_corrected":
            continue
        pre_shape = _default_acl_shape_info(document["pre_default_acl"])["shape"]
        post_shape = _default_acl_shape_info(document["post_default_acl"])["shape"]
        if document["outcome"] == "applied":
            if pre_shape != "legacy_uncorrected" or post_shape != "corrected":
                continue
        elif (
            pre_shape != "corrected"
            or post_shape != "corrected"
            or document["pre_default_acl"]["digest"] != document["post_default_acl"]["digest"]
        ):
            continue
        cleanup = document["cleanup_proof"]
        if (
            cleanup["probe_cleanup_expected"] != 8
            or cleanup["probe_cleanup_absent"] != 8
            or cleanup["exact_inventory_temp_probe_survivors"] != 0
            or cleanup["zero_survivors"] is not True
        ):
            continue
        expected_probe_identities = {
            (binding.role, binding.schema, object_type)
            for binding in DEFAULT_ACL_PROBE_BINDINGS
            for object_type in ("table", "function")
        }
        actual_probe_identities = {
            (row["role"], row["schema"], row["object_type"])
            for row in document["probe_outcomes"]
        }
        if (
            len(document["probe_outcomes"]) != 8
            or actual_probe_identities != expected_probe_identities
            or any(row["result"] != "pass" for row in document["probe_outcomes"])
        ):
            continue
        if document["object_acl_inventory"]["unchanged"] is not True:
            continue
        if document["target_pseudonym"] != target_pseudonym:
            continue
        if document["marker_tuple"]["digest"] != marker_tuple_digest:
            continue
        if document["post_default_acl"]["digest"] != default_acl_digest:
            continue
        if document["object_acl_inventory"]["post_digest"] != object_acl_digest:
            continue
        return document
    return None


def _require_idle_transaction_connection(connection, label: str) -> None:
    if getattr(connection, "autocommit", False):
        raise MigrationApplyError("transaction_boundary_invalid", label + " requires a non-autocommit connection")
    status = getattr(connection, "get_transaction_status", None)
    if callable(status) and int(status()) != 0:
        raise MigrationApplyError("transaction_boundary_invalid", label + " requires an idle connection transaction boundary")


def _begin_acl_guarded_transaction(cursor) -> None:
    cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
    cursor.execute("SET LOCAL lock_timeout = '5s'")
    cursor.execute("SET LOCAL statement_timeout = '60s'")
    cursor.execute("SELECT pg_advisory_xact_lock(%s)", (ADVISORY_LOCK_KEY,))
    cursor.execute("SELECT current_user, session_user")
    row = cursor.fetchone()
    if row is None or str(row[0]) != str(row[1]):
        raise MigrationApplyError("role_baseline_invalid", "guarded ACL transaction requires current_user equal to session_user before SET ROLE probes")


def _verified_strict_acl_state_transaction(
    connection,
    inventory: Mapping[str, Any],
    *,
    lineage_shape: str,
    probe_token: str,
) -> tuple[bool, LiveValidationResult]:
    result = LiveValidationResult()
    exact_ok = _validate_exact_inventory_transaction(connection, inventory, result, probe_token=probe_token)
    acl_ok = _validate_default_acl_revokes_transaction(
        connection,
        inventory,
        result,
        allow_historical_schema_local_rows=lineage_shape == "legacy_corrected",
        probe_token=probe_token,
        required_shape=lineage_shape,
    )
    return exact_ok and acl_ok, result


def _guarded_function_acl_ok(cursor, schema: str, function_name: str, owner_role: str) -> bool:
    cursor.execute(
        """
        SELECT p.proowner, pg_get_userbyid(p.proowner), acl.grantee, acl.privilege_type, acl.is_grantable, acl.grantor
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        LEFT JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) AS acl ON TRUE
        WHERE n.nspname = %s AND p.proname = %s
        """,
        (schema, function_name),
    )
    rows = list(cursor.fetchall())
    if not rows or str(rows[0][1]) != owner_role:
        return False
    owner_oid = int(rows[0][0])
    owner_entries = 0
    for row_owner_oid, _owner, grantee_oid, privilege, grantable, grantor_oid in rows:
        if int(row_owner_oid) != owner_oid or grantee_oid is None or grantor_oid is None:
            return False
        if int(grantee_oid) == 0 or bool(grantable):
            return False
        if str(privilege) != "EXECUTE":
            return False
        if int(grantee_oid) != owner_oid or int(grantor_oid) != owner_oid:
            return False
        owner_entries += 1
    return owner_entries == 1


def _STATIC_SQL(template: str) -> Any:
    """Identifier-safe SQL composition for gate tests without importing psycopg2."""
    from psycopg2 import sql

    return sql.SQL(template)


def _STATIC_IDENT(name: str) -> Any:
    from psycopg2 import sql

    return sql.Identifier(name)


def _load_g2_guarded_ddl_manifest() -> dict[str, Any]:
    """Load the reviewed inventory that admits post-G1 function DDL for step 7.

    The manifest is the only thing that lets version 7 create or replace
    functions.  It binds the exact step bytes plus the name/signature set, so a
    function that is not listed -- or any byte of the payload -- fails closed.
    """
    try:
        raw = G2_GUARDED_DDL_MANIFEST_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        raise MigrationConfigurationError("G2 guarded DDL manifest is absent") from exc
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MigrationConfigurationError("G2 guarded DDL manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != "v29-g2-guarded-ddl-manifest-v1":
        raise MigrationConfigurationError("G2 guarded DDL manifest schema is unsupported")
    if type(manifest.get("version")) is not int or manifest["version"] <= 5:
        raise MigrationConfigurationError("G2 guarded DDL manifest version is not post-G1")
    if not isinstance(manifest.get("step_sha256"), str) or len(manifest["step_sha256"]) != 64:
        raise MigrationConfigurationError("G2 guarded DDL manifest step digest is malformed")
    functions = manifest.get("functions")
    if not isinstance(functions, list) or not functions:
        raise MigrationConfigurationError("G2 guarded DDL manifest declares no functions")
    names = []
    for entry in functions:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not isinstance(entry.get("signature"), str):
            raise MigrationConfigurationError("G2 guarded DDL manifest function entry is malformed")
        names.append(entry["name"])
    if len(set(names)) != len(names):
        raise MigrationConfigurationError("G2 guarded DDL manifest repeats a function")
    _stub_replacement_contracts(manifest)
    return manifest


def _load_g4_guarded_ddl_manifest() -> dict[str, Any]:
    """Load the reviewed inventory that admits post-G1 G4 runtime DDL.

    Step 9 adds only V24-compatible additive `runs` columns, G4 session/barrier
    functions, and a terminal-result guard.  The manifest binds the exact step
    bytes and the complete function inventory; an undeclared function or a stub
    replacement not listed here fails closed.
    """
    try:
        raw = G4_GUARDED_DDL_MANIFEST_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        raise MigrationConfigurationError("G4 guarded runtime manifest is absent") from exc
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MigrationConfigurationError("G4 guarded runtime manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != "v29-g4-guarded-runtime-manifest-v1":
        raise MigrationConfigurationError("G4 guarded runtime manifest schema is unsupported")
    if type(manifest.get("version")) is not int or manifest["version"] != 9:
        raise MigrationConfigurationError("G4 guarded runtime manifest version is not 9")
    if manifest.get("step_name") != "0009_runtime_agent_run":
        raise MigrationConfigurationError("G4 guarded runtime manifest step name is unsupported")
    if not isinstance(manifest.get("step_sha256"), str) or len(manifest["step_sha256"]) != 64:
        raise MigrationConfigurationError("G4 guarded runtime manifest step digest is malformed")
    functions = manifest.get("functions")
    if not isinstance(functions, list) or not functions:
        raise MigrationConfigurationError("G4 guarded runtime manifest declares no functions")
    names = []
    for entry in functions:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not isinstance(entry.get("signature"), str):
            raise MigrationConfigurationError("G4 guarded runtime manifest function entry is malformed")
        names.append(entry["name"])
    if len(set(names)) != len(names):
        raise MigrationConfigurationError("G4 guarded runtime manifest repeats a function")
    replacements = manifest.get("stub_replacements") or []
    if not isinstance(replacements, list) or any(not isinstance(name, str) for name in replacements):
        raise MigrationConfigurationError("G4 guarded runtime manifest stub replacements are malformed")
    if len(set(replacements)) != len(replacements):
        raise MigrationConfigurationError("G4 guarded runtime manifest repeats a stub replacement")
    return manifest


def _validate_g4_guarded_step(step: ExecutableStep) -> None:
    """Admit the G4 step only when it matches the guarded runtime manifest."""
    manifest = _load_g4_guarded_ddl_manifest()
    if step.version != manifest["version"]:
        raise MigrationApplyError("guard_artifact_invalid",
                                  f"guarded step version {step.version} has no matching G4 manifest")
    if step.name != manifest.get("step_name"):
        raise MigrationApplyError("guard_artifact_invalid", "guarded step name does not match the G4 manifest")
    actual = _sha256_text(step.buffer)
    if actual != manifest["step_sha256"]:
        raise MigrationApplyError("guard_artifact_invalid",
                                  "guarded G4 step bytes differ from the manifest digest")
    expected = sorted((entry["name"].lower(), entry["signature"].lower()) for entry in manifest["functions"])
    observed = sorted(_scan_guarded_step_functions(step.buffer))
    if set(observed) != set(expected) or len(observed) != len(expected):
        raise MigrationApplyError(
            "guard_artifact_invalid",
            f"guarded G4 function set differs from the manifest: {len(observed)} observed vs {len(expected)} declared",
        )
    observed_names = {name.rsplit(".", 1)[-1] for name, _signature in observed}
    missing_replacements = sorted(set(manifest.get("stub_replacements") or []) - observed_names)
    if missing_replacements:
        raise MigrationApplyError(
            "guard_artifact_invalid",
            f"declared G4 stub replacements are absent: {missing_replacements}",
        )


def _stub_replacement_contracts(manifest: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Return validated per-stub callable contracts recorded by the composer."""
    raw_names = manifest.get("stub_replacements") or []
    if not isinstance(raw_names, list) or any(not isinstance(name, str) for name in raw_names):
        raise MigrationConfigurationError("G2 guarded DDL manifest stub replacement names are malformed")
    if len(set(raw_names)) != len(raw_names):
        raise MigrationConfigurationError("G2 guarded DDL manifest repeats a stub replacement")
    for name in raw_names:
        if re.fullmatch(r"[a-z_][a-z0-9_]*", name) is None:
            raise MigrationConfigurationError("G2 guarded DDL manifest stub replacement name is malformed")
    raw_contracts = manifest.get("stub_replacement_contracts")
    if not raw_names:
        if raw_contracts not in (None, {}):
            raise MigrationConfigurationError("G2 guarded DDL manifest has contracts without stub replacements")
        return {}
    if not isinstance(raw_contracts, dict) or set(raw_contracts) != set(raw_names):
        raise MigrationConfigurationError("G2 guarded DDL manifest stub contracts do not match the replacement set")
    required_keys = {"arguments", "argument_types", "return_type", "security_definer", "search_path"}
    contracts: dict[str, dict[str, Any]] = {}
    for name in sorted(raw_names):
        entry = raw_contracts[name]
        if not isinstance(entry, dict) or set(entry) != required_keys:
            raise MigrationConfigurationError("G2 guarded DDL manifest stub contract keys are malformed")
        arguments = entry["arguments"]
        argument_types = entry["argument_types"]
        return_type = entry["return_type"]
        security_definer = entry["security_definer"]
        search_path = entry["search_path"]
        if not isinstance(arguments, str) or not arguments.strip():
            raise MigrationConfigurationError("G2 guarded DDL manifest stub contract arguments are malformed")
        normalized_arguments = " ".join(arguments.split())
        derived_types: list[str] = []
        for part in normalized_arguments.split(","):
            pieces = part.strip().split()
            if len(pieces) < 2:
                raise MigrationConfigurationError("G2 guarded DDL manifest stub contract argument is malformed")
            derived_types.append(pieces[-1].lower())
        if (
            not isinstance(argument_types, list)
            or not argument_types
            or any(not isinstance(item, str) or not item for item in argument_types)
            or [item.lower() for item in argument_types] != derived_types
        ):
            raise MigrationConfigurationError("G2 guarded DDL manifest stub contract argument types are malformed")
        if not isinstance(return_type, str) or not return_type.strip():
            raise MigrationConfigurationError("G2 guarded DDL manifest stub contract return type is malformed")
        if type(security_definer) is not bool:
            raise MigrationConfigurationError("G2 guarded DDL manifest stub contract security_definer is malformed")
        if not isinstance(search_path, str) or not search_path.strip():
            raise MigrationConfigurationError("G2 guarded DDL manifest stub contract search_path is malformed")
        contracts[name] = {
            "arguments": normalized_arguments,
            "argument_types": [item.lower() for item in argument_types],
            "return_type": " ".join(return_type.split()).lower(),
            "security_definer": security_definer,
            "search_path": " ".join(search_path.split()),
        }
    return contracts


_GUARDED_FUNCTION_RE = re.compile(r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(v29_\w+\.\w+)\s*\(([^)]*)\)", re.IGNORECASE)


def _scan_guarded_step_functions(buffer: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for match in _GUARDED_FUNCTION_RE.finditer(buffer):
        name = match.group(1).lower()
        args = match.group(2)
        types = []
        for part in args.split(","):
            part = part.strip()
            if not part:
                continue
            pieces = part.split()
            if len(pieces) < 2:
                raise MigrationConfigurationError("guarded step function argument is malformed")
            types.append(pieces[1].lower())
        found.append((name, f"{name.split('.')[1]}({', '.join(types)})"))
    return found


def _declared_stub_signature(name: str, contract: Mapping[str, Any] | None = None) -> str:
    """Signature used for a declared G1 stub replacement in the guarded inventory."""
    if contract is None:
        return f"{name}(bytea)"
    return f"{name}({', '.join(contract['argument_types'])})"


def _validate_g3_guarded_step(step: ExecutableStep) -> None:
    """Exec function-bearing steps must be byte-identical to composed artifacts."""
    manifest_path = PACKAGE_ROOT / "exec/guarded_exec_manifest.json"
    if not manifest_path.is_file():
        raise MigrationConfigurationError("the guarded exec manifest is missing")
    persisted_manifest = json.loads(manifest_path.read_text())
    if persisted_manifest.get("schema") != "v29-g3-guarded-exec-manifest-v1":
        raise MigrationApplyError("guard_artifact_invalid", "exec manifest schema id is not v1")
    import importlib.util

    composer_path = PACKAGE_ROOT.parent / "tools/compose_exec_schema.py"
    if not composer_path.is_file():
        raise MigrationConfigurationError("tools/compose_exec_schema.py is missing")
    specification = importlib.util.spec_from_file_location("_v29_compose_exec_schema", composer_path)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)  # type: ignore[union-attr]
    output_path, composed, recomposed_manifest = module.compose_step(step.version)
    on_disk = output_path.read_bytes()
    if on_disk != composed:
        raise MigrationApplyError("guard_artifact_invalid",
                                  f"{output_path.name} is not what compose_exec_schema produces")

    # The persisted manifest is owned by the additive contract-v2 step and carries
    # the retry successor as a nested additive step entry.  Version 8 remains bound
    # just as strongly to a fresh in-memory composition of its own source pair.
    if step.version == 8:
        manifest = recomposed_manifest
    elif step.version == 11:
        manifest = persisted_manifest.get("retry_step") or {}
    else:
        manifest = persisted_manifest
    if manifest.get("step") != step.name:
        raise MigrationApplyError("guard_artifact_invalid",
                                  f"guarded step {step.name} has no matching manifest step {manifest.get('step')}")
    if manifest.get("step_sha256") != recomposed_manifest["step_sha256"]:
        raise MigrationApplyError("guard_artifact_invalid",
                                  "the guarded exec manifest digest does not match a fresh composition")
    observed = sorted(name for name, _signature in _scan_guarded_step_functions(step.buffer))
    # The sixteen service entrypoints are built by a DO block, so they cannot appear
    # in a static scan; they are covered by the inventory assertion at apply time.
    replaced = {str(name) for name in (manifest.get("replaces") or [])}
    declared = sorted(str(name) for name in (manifest.get("functions") or []) if str(name) not in replaced)
    if observed != declared:
        raise MigrationApplyError(
            "guard_artifact_invalid",
            f"guarded exec function set differs from the manifest: {len(observed)} observed vs {len(declared)} declared",
        )


def _load_g4v2_guarded_projection_manifest() -> dict[str, Any]:
    """Load the exact reviewed inventory that admits GC-08 projection DDL."""
    try:
        raw = G4V2_GUARDED_PROJECTION_MANIFEST_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        raise MigrationConfigurationError("G4V2 guarded projection manifest is absent") from exc
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MigrationConfigurationError("G4V2 guarded projection manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != "v29-g4v2-guarded-projection-manifest-v1":
        raise MigrationConfigurationError("G4V2 guarded projection manifest schema is unsupported")
    if manifest.get("version") != 12 or manifest.get("step_name") != "0012_cordis_settlement_projection_v2":
        raise MigrationConfigurationError("G4V2 guarded projection manifest version or step is unsupported")
    if not isinstance(manifest.get("step_sha256"), str) or re.fullmatch(r"[0-9a-f]{64}", manifest["step_sha256"]) is None:
        raise MigrationConfigurationError("G4V2 guarded projection manifest digest is malformed")
    functions = manifest.get("functions")
    if not isinstance(functions, list) or len(functions) != 1:
        raise MigrationConfigurationError("G4V2 guarded projection manifest must declare exactly one function")
    entry = functions[0]
    if not isinstance(entry, dict) or entry.get("name") != "v29_cordis.advance_v2" or not isinstance(entry.get("signature"), str):
        raise MigrationConfigurationError("G4V2 guarded projection manifest function entry is malformed")
    if manifest.get("owner") != "v29_cordis_executor":
        raise MigrationConfigurationError("G4V2 guarded projection owner is not the cordis executor")
    if manifest.get("stub_replacements") not in (None, []):
        raise MigrationConfigurationError("G4V2 projection must not replace any frozen stub or writer")
    return manifest


def _validate_g4v2_guarded_step(step: ExecutableStep) -> None:
    """Admit step 12 only as the byte-exact composed additive projection."""
    manifest = _load_g4v2_guarded_projection_manifest()
    if step.version != manifest["version"] or step.name != manifest["step_name"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded projection step identity does not match the manifest")
    if _sha256_text(step.buffer) != manifest["step_sha256"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded projection step bytes differ from the manifest digest")
    expected = sorted((entry["name"].lower(), entry["signature"].lower()) for entry in manifest["functions"])
    observed = sorted(_scan_guarded_step_functions(step.buffer))
    if observed != expected:
        raise MigrationApplyError(
            "guard_artifact_invalid",
            f"guarded projection function set differs from the manifest: {len(observed)} observed vs {len(expected)} declared",
        )
    normalized = _normalize_sql(step.buffer)
    forbidden = (
        r"\bINSERT\s+INTO\s+v29_cordis\.(effects|runs)\b",
        r"\bUPDATE\s+v29_cordis\.runs\b",
        r"\bDELETE\s+FROM\s+v29_cordis\.(effects|runs)\b",
        r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+v29_cordis\.advance\s*\(",
    )
    if any(re.search(pattern, normalized, re.IGNORECASE) for pattern in forbidden):
        raise MigrationApplyError("guard_artifact_invalid", "projection DDL contains a forbidden direct terminal-write or frozen-writer replacement")


G5_GUARDED_SCHEMA_ID = "v29-g5-guarded-admission-manifest-v1"
G5_GUARDED_STEP_VERSION = 14
G5_GUARDED_STEP_NAME = "0014_wasm_admission"
G5_GUARDED_OWNER = "v29_wasm_extension_owner"
G5_GUARDED_DEPENDS_ON = (1, 7)
_G5_FUNCTION_RE = re.compile(
    r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+((?:pgagent_wasm|v29_\w+)\.\w+)\s*\(([^)]*)\)",
    re.IGNORECASE,
)


def _scan_g5_guarded_step_functions(buffer: str) -> list[tuple[str, str]]:
    """Inventory step-14 functions in both pgagent_wasm and v29_* namespaces.

    The legacy guarded scanner only matches ``v29_<schema>.<fn>``. A step that
    also creates ``pgagent_wasm`` functions would otherwise look empty and could
    pass a manifest comparison that never saw those functions.
    """
    found: list[tuple[str, str]] = []
    for match in _G5_FUNCTION_RE.finditer(buffer):
        name = match.group(1).lower()
        types: list[str] = []
        for part in match.group(2).split(","):
            part = part.strip()
            if not part:
                continue
            pieces = part.split()
            if not pieces:
                raise MigrationConfigurationError("guarded wasm step function argument is malformed")
            types.append(pieces[-1].lower())
        found.append((name, f"{name.split('.', 1)[1]}({', '.join(types)})"))
    return found


def _load_g5_guarded_manifest() -> dict[str, Any]:
    """Load the reviewed function inventory for the wasm admission step."""
    try:
        raw = G5_GUARDED_MANIFEST_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        raise MigrationConfigurationError("G5 guarded admission manifest is absent") from exc
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MigrationConfigurationError("G5 guarded admission manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != G5_GUARDED_SCHEMA_ID:
        raise MigrationConfigurationError("G5 guarded admission manifest schema is unsupported")
    if manifest.get("version") != G5_GUARDED_STEP_VERSION or manifest.get("step_name") != G5_GUARDED_STEP_NAME:
        raise MigrationConfigurationError("G5 guarded admission manifest version or step is unsupported")
    if tuple(manifest.get("depends_on") or ()) != G5_GUARDED_DEPENDS_ON:
        raise MigrationConfigurationError("G5 guarded admission manifest depends_on is unsupported")
    digest = manifest.get("step_sha256")
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise MigrationConfigurationError("G5 guarded admission manifest digest is malformed")
    if manifest.get("owner") != G5_GUARDED_OWNER:
        raise MigrationConfigurationError("G5 guarded admission manifest owner is not the wasm extension owner")
    functions = manifest.get("functions")
    if not isinstance(functions, list):
        raise MigrationConfigurationError("G5 guarded admission manifest functions inventory is malformed")
    for entry in functions:
        if not isinstance(entry, dict):
            raise MigrationConfigurationError("G5 guarded admission manifest function entry is malformed")
        name = entry.get("name")
        signature = entry.get("signature")
        if not isinstance(name, str) or not isinstance(signature, str) or not signature.strip():
            raise MigrationConfigurationError("G5 guarded admission manifest function entry is malformed")
        lowered = name.lower()
        if not (lowered.startswith("pgagent_wasm.") or lowered.startswith("v29_cordis.")):
            raise MigrationConfigurationError("G5 guarded admission manifest function is outside the wasm step namespaces")
    return manifest


def _validate_g5_guarded_step(step: ExecutableStep) -> None:
    """Admit step 14 only when its bytes and function inventory match the manifest."""
    manifest = _load_g5_guarded_manifest()
    if step.version != manifest["version"] or step.name != manifest["step_name"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded wasm step identity does not match the manifest")
    if _sha256_text(step.buffer) != manifest["step_sha256"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded wasm step bytes differ from the manifest digest")
    expected = sorted(
        (str(entry["name"]).lower(), str(entry["signature"]).lower())
        for entry in manifest["functions"]
    )
    observed = sorted(_scan_g5_guarded_step_functions(step.buffer))
    if observed != expected:
        raise MigrationApplyError(
            "guard_artifact_invalid",
            f"guarded wasm function set differs from the manifest: {len(observed)} observed vs {len(expected)} declared",
        )


G5_EXECUTOR_STEP_VERSION = 15
G5_EXECUTOR_STEP_NAME = "0015_wasm_executor"
G5_EXECUTOR_INSTALL_SQL_PATH = PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "sql" / "pgagent_wasm--1.0.0.sql"
G5_EXECUTOR_PACKAGE_DIR = SCRATCH_ROOT / "g7-2" / "package"
# Pinned to the committed `cargo pgrx schema` output. WP1 rejects drift here
# instead of recording the digest in the step 14 ddl manifest.
G5_EXECUTOR_INSTALL_SQL_SHA256 = "9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b"
G5_EXECUTOR_MANIFEST_PATH = PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "executor_ddl_manifest.json"
G5_EXECUTOR_CONTROL_PATH = PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "pgagent_wasm.control"
G5_EXECUTOR_CONTROL_SHA256 = "c54dd46414f43c40d24650aa80eb522ae4fb29967e16f9dc7128abd723dc35eb"
G5_EXECUTOR_MANIFEST_SCHEMA = "v29-g5-executor-ddl-manifest-v1"
# The canonical 1.0.0 package is the pinned SQL/control plus a library built from
# the current source tree. `cargo pgrx package`-generated SQL is not canonical:
# it differs from the pin by source line comments and the `payload`/`_payload`
# argument name. The staging helpers below therefore never require generated SQL
# to equal the pinned script.
G5_EXECUTOR_CRATE_DIR = PACKAGE_ROOT / "wasm" / "pgagent_wasm"
G5_EXECUTOR_LIBRARY_NAMES = frozenset({"pgagent_wasm.dylib", "pgagent_wasm.so"})
G5_EXECUTOR_PACKAGE_SCRIPT_NAME = "pgagent_wasm--1.0.0.sql"
G5_EXECUTOR_PACKAGE_CONTROL_NAME = "pgagent_wasm.control"
G5_EXECUTOR_PACKAGE_MARKER_NAME = "pgagent_wasm.package.json"
G5_EXECUTOR_PACKAGE_MARKER_SCHEMA = "v29-g5-executor-package-v1"
G5_EXECUTOR_SOURCE_DIGEST_ALGORITHM = (
    "v29-g5-executor-source-tree-v1: SHA-256 over sorted build inputs; "
    "for each input: UTF-8 path || 0x00 || raw file bytes || 0x00"
)
G5_EXECUTOR_CARGO_TARGET_DIR = SCRATCH_ROOT / "g5-executor-package" / "cargo-target"
G5_EXECUTOR_CARGO_TARGET_ENV = "V29_G5_EXECUTOR_CARGO_TARGET_DIR"
G5_EXECUTOR_RUST_TOOLCHAIN = "1.99.1"
G5_EXECUTOR_RUSTFLAGS = "-Clink-arg=-Wl,-undefined,dynamic_lookup"
G5_EXECUTOR_BUILD_TIMEOUT_SECONDS = 3600


class G5ExecutorPackageFiles(NamedTuple):
    """Verified private package layout: one library, control, script, and marker."""

    root: Path
    library: Path
    control: Path
    script: Path
    marker: Path


_G5_EXECUTOR_EXTENSION_SQL = re.compile(
    r"CREATE\s+EXTENSION\s+pgagent_wasm\s+WITH\s+SCHEMA\s+pgagent_wasm\s+VERSION\s+'1\.0\.0'\s*;",
    re.IGNORECASE,
)
_G5_EXECUTOR_FUNCTION_RE = re.compile(
    r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+((?:pgagent_wasm|v29_cordis)\.\w+)\s*\(([^)]*)\)\s*"
    r"RETURNS\s+(\w+)\s*(.*?)\s+AS\s+\$",
    re.IGNORECASE | re.DOTALL,
)
_G5_EXECUTOR_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+((?:pgagent_wasm|v29_cordis)\.[a-z_][a-z0-9_]*)",
    re.IGNORECASE,
)
_G5_EXECUTOR_MEMBER_RE = re.compile(
    r'CREATE\s+FUNCTION\s+"([^"]+)"\s*\((.*?)\)\s*RETURNS\s+(\w+)\b.*?AS\s+\'MODULE_PATHNAME\'\s*,\s+\'([^\']+)\'',
    re.IGNORECASE | re.DOTALL,
)
_G5_EXECUTOR_GRANT_RE = re.compile(
    r"GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+(\S+)\s+TO\s+([a-z0-9_]+)\s*;",
    re.IGNORECASE,
)
_G5_EXECUTOR_OWNER_RE = re.compile(
    r"ALTER\s+(?:FUNCTION|TABLE)\s+(\S+)\s+OWNER\s+TO\s+([a-z0-9_]+)\s*;",
    re.IGNORECASE,
)
_G5_EXECUTOR_FORBIDDEN = (
    (r"\bquery_registrations\b", "step 15 names query_registrations"),
    (r"\bstep_query_logs\b", "step 15 names step_query_logs"),
    (r"\bartifact_approval\b", "step 15 names a second approval table"),
    (r"\bINSERT\s+INTO\s+v29_cordis\.requests\b", "step 15 writes v29_cordis.requests"),
    (r"\bINSERT\s+INTO\s+v29_cordis\.effects\b", "step 15 writes v29_cordis.effects"),
    (r"\bUPDATE\s+v29_cordis\.runs\b", "step 15 updates v29_cordis.runs"),
    (r"\bartifact_build_attestation_exact_approval_fk\b", "step 15 revives a 0006 approval foreign key"),
    (r"\bstep_receipts_exact_approval_fk\b", "step 15 revives a 0006 approval foreign key"),
    (r"\bLANGUAGE\s+c\b", "step 15 declares an unregistered native SQL function"),
    (r"\bGRANT\s+(?:INSERT|UPDATE|DELETE|TRUNCATE|ALL)\b", "step 15 grants table DML"),
)


def _g5_executor_arg_types(arguments: str) -> list[str]:
    cleaned = re.sub(r"/\*.*?\*/", " ", arguments, flags=re.DOTALL)
    types: list[str] = []
    for part in cleaned.split(","):
        part = part.strip()
        if not part:
            continue
        pieces = part.split()
        if not pieces:
            raise MigrationConfigurationError("executor manifest function argument is malformed")
        types.append(pieces[-1].lower())
    return types


def _load_g5_executor_manifest() -> dict[str, Any]:
    """Load the step-15 catalog manifest. This is not the frozen step-14 manifest."""
    if not G5_EXECUTOR_MANIFEST_PATH.is_file() or G5_EXECUTOR_MANIFEST_PATH.is_symlink():
        raise MigrationConfigurationError("G5 executor DDL manifest is absent")
    try:
        manifest = json.loads(G5_EXECUTOR_MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MigrationConfigurationError("G5 executor DDL manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != G5_EXECUTOR_MANIFEST_SCHEMA:
        raise MigrationConfigurationError("G5 executor DDL manifest schema is unsupported")
    if manifest.get("version") != G5_EXECUTOR_STEP_VERSION or manifest.get("step_name") != G5_EXECUTOR_STEP_NAME:
        raise MigrationConfigurationError("G5 executor DDL manifest version or step is unsupported")
    if tuple(manifest.get("depends_on") or ()) != (14,):
        raise MigrationConfigurationError("G5 executor DDL manifest depends_on is unsupported")
    for key in ("step_sha256", "control_sha256", "install_sql_sha256"):
        value = manifest.get(key)
        if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
            raise MigrationConfigurationError(f"G5 executor DDL manifest {key} is malformed")
    extension = manifest.get("extension")
    if not isinstance(extension, dict) or extension.get("name") != "pgagent_wasm" or extension.get("version") != "1.0.0" or extension.get("schema") != "pgagent_wasm":
        raise MigrationConfigurationError("G5 executor DDL manifest extension identity is unsupported")
    for key in ("members", "functions", "tables", "owners", "execute_grants"):
        if not isinstance(manifest.get(key), list) or not manifest[key]:
            raise MigrationConfigurationError(f"G5 executor DDL manifest {key} inventory is malformed")
    return manifest


def _validate_g5_executor_step(step: ExecutableStep) -> None:
    """Admit step 15 only when its catalog, binding, and ACL match the executor manifest.

    The extension install stays pgagent_wasm 1.0.0. Tables are the four catalog
    relations plus the same-schema build binding. New SQL functions must match
    the manifest argument and return types. Extension members stay the two
    pgrx functions declared by the pinned install script.
    """
    manifest = _load_g5_executor_manifest()
    if step.version != G5_EXECUTOR_STEP_VERSION or step.name != G5_EXECUTOR_STEP_NAME:
        raise MigrationApplyError("guard_artifact_invalid", "guarded executor step identity does not match version 15")
    if "BEGIN;" in step.buffer or "COMMIT;" in step.buffer:
        raise MigrationApplyError("guard_artifact_invalid", "step 15 owns BEGIN/COMMIT")
    normalized = _normalize_sql(step.buffer)
    if re.search(r"(?i)\bINSERT\s+INTO\s+v29_migrations\.schema_migrations\b", normalized):
        raise MigrationApplyError("guard_artifact_invalid", "step 15 writes its own version marker")
    if re.search(r"(?i)\bCREATE\s+SCHEMA\b", normalized):
        raise MigrationApplyError("guard_artifact_invalid", "step 15 creates a schema")
    if re.search(r"(?i)\bIF\s+NOT\s+EXISTS\b", normalized):
        raise MigrationApplyError("guard_artifact_invalid", "step 15 uses IF NOT EXISTS")
    if len(_G5_EXECUTOR_EXTENSION_SQL.findall(normalized)) != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 15 extension install is not pgagent_wasm 1.0.0")
    if "pgagent_wasm." not in step.buffer or "v29_cordis." not in step.buffer:
        raise MigrationApplyError("guard_artifact_invalid", "step 15 leaves a required namespace unused")
    for pattern, detail in _G5_EXECUTOR_FORBIDDEN:
        if re.search(pattern, normalized, re.IGNORECASE):
            raise MigrationApplyError("guard_artifact_invalid", detail)
    table_count = len(re.findall(r"(?i)\bCREATE\s+TABLE\b", normalized))
    observed_tables = [match.group(1).lower() for match in _G5_EXECUTOR_TABLE_RE.finditer(step.buffer)]
    expected_tables = [str(name).lower() for name in manifest["tables"]]
    if table_count != len(expected_tables) or sorted(observed_tables) != sorted(expected_tables) or len(observed_tables) != len(set(observed_tables)):
        raise MigrationApplyError("guard_artifact_invalid", f"step 15 tables were {observed_tables}")
    function_count = len(re.findall(r"(?i)\bCREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\b", normalized))
    observed_functions: list[tuple[str, tuple[str, ...], str, str]] = []
    for match in _G5_EXECUTOR_FUNCTION_RE.finditer(step.buffer):
        name = match.group(1).lower()
        header = match.group(4)
        path_match = re.search(r"(?i)SET\s+search_path\s*=\s*([^;\n]+)", header)
        search_path = re.sub(r"\s+", " ", path_match.group(1)).strip() if path_match else ""
        observed_functions.append((name, tuple(_g5_executor_arg_types(match.group(2))), match.group(3).lower(), search_path))
    expected_functions = []
    for entry in manifest["functions"]:
        if not isinstance(entry, dict):
            raise MigrationConfigurationError("G5 executor DDL manifest function entry is malformed")
        name = str(entry.get("name", "")).lower()
        arguments = entry.get("arguments")
        returns = str(entry.get("returns", "")).lower()
        search_path = str(entry.get("search_path", ""))
        if not name or not isinstance(arguments, list) or not returns or not search_path:
            raise MigrationConfigurationError("G5 executor DDL manifest function entry is malformed")
        expected_functions.append((name, tuple(str(item).lower() for item in arguments), returns, search_path))
    if function_count != len(expected_functions) or sorted(observed_functions) != sorted(expected_functions):
        raise MigrationApplyError(
            "guard_artifact_invalid",
            f"step 15 functions were {observed_functions}",
        )
    observed_owners = sorted(
        (match.group(1).lower(), match.group(2).lower())
        for match in _G5_EXECUTOR_OWNER_RE.finditer(normalized)
    )
    expected_owners = []
    for entry in manifest["owners"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("object"), str) or not isinstance(entry.get("owner"), str):
            raise MigrationConfigurationError("G5 executor DDL manifest owner entry is malformed")
        expected_owners.append((entry["object"].lower(), entry["owner"].lower()))
    if observed_owners != sorted(expected_owners):
        raise MigrationApplyError("guard_artifact_invalid", f"step 15 owners were {observed_owners}")
    observed_grants = sorted(
        (match.group(1).lower(), match.group(2).lower())
        for match in _G5_EXECUTOR_GRANT_RE.finditer(normalized)
    )
    expected_grants = []
    for entry in manifest["execute_grants"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("function"), str) or not isinstance(entry.get("grantee"), str):
            raise MigrationConfigurationError("G5 executor DDL manifest grant entry is malformed")
        expected_grants.append((entry["function"].lower(), entry["grantee"].lower()))
    if observed_grants != sorted(expected_grants):
        raise MigrationApplyError("guard_artifact_invalid", f"step 15 execute grants were {observed_grants}")
    if len(re.findall(r"(?i)\bREVOKE\s+ALL\s+ON\s+FUNCTION\b", normalized)) != len(manifest["functions"]) + len(manifest["members"]):
        raise MigrationApplyError("guard_artifact_invalid", "step 15 function revoke set drifted")
    if len(re.findall(r"(?i)\bREVOKE\s+ALL\s+ON\s+TABLE\b", normalized)) != len(manifest["tables"]):
        raise MigrationApplyError("guard_artifact_invalid", "step 15 table revoke set drifted")
    if _sha256_text(step.buffer) != manifest["step_sha256"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded executor step bytes differ from the manifest digest")
    if not G5_EXECUTOR_INSTALL_SQL_PATH.is_file() or G5_EXECUTOR_INSTALL_SQL_PATH.is_symlink():
        raise MigrationApplyError("guard_artifact_invalid", "extension install script is absent")
    if _sha256_file(G5_EXECUTOR_INSTALL_SQL_PATH) != G5_EXECUTOR_INSTALL_SQL_SHA256 or manifest["install_sql_sha256"] != G5_EXECUTOR_INSTALL_SQL_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "extension install script digest drifted")
    if not G5_EXECUTOR_CONTROL_PATH.is_file() or G5_EXECUTOR_CONTROL_PATH.is_symlink():
        raise MigrationApplyError("guard_artifact_invalid", "extension control file is absent")
    if _sha256_file(G5_EXECUTOR_CONTROL_PATH) != manifest["control_sha256"]:
        raise MigrationApplyError("guard_artifact_invalid", "extension control digest drifted")
    install_text = G5_EXECUTOR_INSTALL_SQL_PATH.read_text(encoding="utf-8")
    install_normalized = _normalize_sql(install_text)
    if re.search(r"(?i)\bCREATE\s+SCHEMA\b", install_normalized) or re.search(r"(?i)\bCREATE\s+TABLE\b", install_normalized):
        raise MigrationApplyError("guard_artifact_invalid", "extension install script creates a schema or table")
    observed_members = []
    for match in _G5_EXECUTOR_MEMBER_RE.finditer(install_text):
        observed_members.append((
            match.group(1).lower(),
            tuple(_g5_executor_arg_types(match.group(2))),
            match.group(3).lower(),
            match.group(4),
        ))
    expected_members = []
    for entry in manifest["members"]:
        if not isinstance(entry, dict):
            raise MigrationConfigurationError("G5 executor DDL manifest member entry is malformed")
        arguments = entry.get("arguments")
        if not isinstance(entry.get("name"), str) or not isinstance(arguments, list) or not isinstance(entry.get("returns"), str) or not isinstance(entry.get("prosrc"), str):
            raise MigrationConfigurationError("G5 executor DDL manifest member entry is malformed")
        expected_members.append((
            entry["name"].lower(),
            tuple(str(item).lower() for item in arguments),
            entry["returns"].lower(),
            entry["prosrc"],
        ))
    if sorted(observed_members) != sorted(expected_members) or len(observed_members) != len(expected_members):
        raise MigrationApplyError("guard_artifact_invalid", f"extension members were {observed_members}")
    if not G5_EXECUTOR_PACKAGE_DIR.is_dir():
        raise MigrationApplyError("extension_package_absent", f"package directory is absent: {G5_EXECUTOR_PACKAGE_DIR}")
    libraries = [path for path in G5_EXECUTOR_PACKAGE_DIR.rglob("*") if path.name in {"pgagent_wasm.dylib", "pgagent_wasm.so"} and path.is_file()]
    controls = [path for path in G5_EXECUTOR_PACKAGE_DIR.rglob("pgagent_wasm.control") if path.is_file()]
    scripts = [path for path in G5_EXECUTOR_PACKAGE_DIR.rglob("pgagent_wasm--1.0.0.sql") if path.is_file()]
    if len(libraries) != 1 or len(controls) != 1 or len(scripts) != 1:
        raise MigrationApplyError("extension_package_absent", "package layout is incomplete")
    if _sha256_file(controls[0]) != manifest["control_sha256"] or _sha256_file(scripts[0]) != G5_EXECUTOR_INSTALL_SQL_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "packaged extension control or SQL digest drifted")


def _stage_g5_executor_extension(install_dir: Path, package_dir: Path | None = None) -> None:
    """Copy the private pgrx package into one disposable PostgreSQL prefix."""
    package = G5_EXECUTOR_PACKAGE_DIR if package_dir is None else Path(package_dir)
    if not package.is_dir():
        raise MigrationApplyError("extension_package_absent", f"package directory is absent: {package}")
    lib_dir = install_dir / "lib" / "postgresql"
    ext_dir = install_dir / "share" / "postgresql" / "extension"
    if not lib_dir.is_dir() or not ext_dir.is_dir():
        raise MigrationApplyError("extension_package_absent", "scratch PostgreSQL layout is missing lib or extension directory")
    install_root = install_dir.resolve()
    shared_root = PGINSTALL_SOURCE.resolve()
    for directory in (lib_dir, ext_dir):
        resolved = directory.resolve()
        if resolved != install_root and install_root not in resolved.parents:
            raise MigrationApplyError("extension_package_absent", "scratch extension path escapes the disposable prefix")
        if resolved == shared_root or shared_root in resolved.parents:
            raise MigrationApplyError("extension_package_absent", "refusing to write the shared PostgreSQL prefix")
    libraries = sorted(path for path in package.rglob("*") if path.name in {"pgagent_wasm.dylib", "pgagent_wasm.so"} and path.is_file())
    controls = sorted(path for path in package.rglob("pgagent_wasm.control") if path.is_file())
    scripts = sorted(path for path in package.rglob("pgagent_wasm--1.0.0.sql") if path.is_file())
    if len(libraries) != 1 or len(controls) != 1 or len(scripts) != 1:
        raise MigrationApplyError(
            "extension_package_absent",
            f"package layout is incomplete libraries={len(libraries)} controls={len(controls)} scripts={len(scripts)}",
        )
    if _sha256_file(scripts[0]) != G5_EXECUTOR_INSTALL_SQL_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "packaged extension SQL digest does not match the pinned install script")
    if _sha256_file(controls[0]) != G5_EXECUTOR_CONTROL_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "packaged extension control digest does not match the pinned control file")
    destinations = (
        (libraries[0], lib_dir / libraries[0].name),
        (controls[0], ext_dir / "pgagent_wasm.control"),
        (scripts[0], ext_dir / "pgagent_wasm--1.0.0.sql"),
    )
    for _source, destination in destinations:
        if destination.resolve().is_relative_to(shared_root):
            raise MigrationApplyError("extension_package_absent", "refusing to write the shared PostgreSQL prefix")
        if not destination.resolve().is_relative_to(install_root):
            raise MigrationApplyError("extension_package_absent", "scratch extension path escapes the disposable prefix")
    for source, destination in destinations:
        shutil.copy2(source, destination)
        os.chmod(destination, 0o600)
    # G7-2: when a package includes the additive 1.1.0 scripts, stage them too.
    # Older G5 packages have no such files, so their layout and behavior are unchanged.
    for relative in HOST_IMPORT_SUCCESSOR_SCRIPTS:
        source = package / Path(relative).name
        if not source.is_file():
            continue
        destination = ext_dir / source.name
        if destination.resolve().is_relative_to(shared_root) or not destination.resolve().is_relative_to(install_root):
            raise MigrationApplyError("extension_package_absent", "scratch extension path escapes the disposable prefix")
        shutil.copy2(source, destination)
        os.chmod(destination, 0o600)


def _g5_executor_resolve_package_dir(package_dir: Path | None) -> Path:
    return G5_EXECUTOR_PACKAGE_DIR if package_dir is None else Path(package_dir)


def _g5_executor_assert_private_path(path: Path, label: str) -> Path:
    """Reject shared-prefix and tracked-checkout staging paths (fail closed)."""
    if path.is_symlink():
        raise G5ExecutorPackagingError(f"{label} must not be a symlink")
    try:
        resolved = path.resolve()
        shared_root = PGINSTALL_SOURCE.resolve()
        repo_root = ROOT.resolve()
        scratch_root = SCRATCH_ROOT.resolve()
    except OSError as exc:
        raise G5ExecutorPackagingError(f"{label} cannot be resolved") from exc
    if resolved == shared_root or shared_root in resolved.parents:
        raise G5ExecutorPackagingError(f"{label} is inside the shared pgembed prefix")
    if resolved == repo_root or repo_root in resolved.parents:
        if resolved != scratch_root and scratch_root not in resolved.parents:
            raise G5ExecutorPackagingError(f"{label} is inside the repository but outside v29/.scratch")
    return resolved


def _g5_executor_crate_dir(crate_dir: Path | None = None) -> Path:
    crate = G5_EXECUTOR_CRATE_DIR if crate_dir is None else Path(crate_dir)
    try:
        resolved = crate.resolve()
        expected = G5_EXECUTOR_CRATE_DIR.resolve()
    except OSError as exc:
        raise G5ExecutorPackagingError("pgagent_wasm crate directory cannot be resolved") from exc
    if resolved != expected:
        raise G5ExecutorPackagingError("pgagent_wasm crate directory is not the supported source tree")
    if not (resolved / "Cargo.toml").is_file() or not (resolved / "src" / "lib.rs").is_file():
        raise G5ExecutorPackagingError("pgagent_wasm crate directory is incomplete")
    return resolved


def g5_executor_source_inputs(crate_dir: Path | None = None) -> tuple[Path, ...]:
    """Return the ordered build inputs whose bytes define the fresh library.

    The digest covers Cargo.toml/Cargo.lock/rust-toolchain.toml, build.rs when
    present, every Rust source file under src/, and every embedded manifest or
    contract input referenced by `include_str!`/`include_bytes!`.
    """
    crate = _g5_executor_crate_dir(crate_dir)
    inputs: list[Path] = []

    def add(path: Path, *, required: bool) -> None:
        relative = path.relative_to(crate).as_posix()
        if path.is_symlink():
            raise G5ExecutorPackagingError(f"build input is a symlink: {relative}")
        if path.is_file():
            inputs.append(path)
        elif required:
            raise G5ExecutorPackagingError(f"build input is absent: {relative}")

    for name in ("Cargo.toml", "Cargo.lock"):
        add(crate / name, required=True)
    add(crate / "rust-toolchain.toml", required=False)
    add(crate / "build.rs", required=False)
    source_dir = crate / "src"
    if not source_dir.is_dir():
        raise G5ExecutorPackagingError("pgagent_wasm src directory is absent")
    rust_sources = sorted(source_dir.rglob("*.rs"))
    if not rust_sources:
        raise G5ExecutorPackagingError("pgagent_wasm src directory has no Rust sources")
    for path in rust_sources:
        add(path, required=True)
    for name in ("expected_contract_manifest.json", "runtime_manifest.json"):
        add(crate / name, required=True)
    contracts_dir = crate / "contracts"
    if not contracts_dir.is_dir():
        raise G5ExecutorPackagingError("pgagent_wasm contracts directory is absent")
    for path in sorted(contracts_dir.rglob("*")):
        if path.is_dir() and not path.is_symlink():
            continue
        add(path, required=True)
    unique = {path.relative_to(crate).as_posix(): path for path in inputs}
    return tuple(unique[name] for name in sorted(unique))


def _g5_executor_digest_inputs(crate: Path, inputs: tuple[Path, ...]) -> str:
    digest = hashlib.sha256()
    for path in inputs:
        relative = path.relative_to(crate).as_posix()
        try:
            payload = path.read_bytes()
        except OSError as exc:
            raise G5ExecutorPackagingError(f"build input cannot be read: {relative}") from exc
        digest.update(relative.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(payload)
        digest.update(b"\x00")
    return digest.hexdigest()


def g5_executor_source_digest(crate_dir: Path | None = None) -> str:
    """Return the current source-tree digest used for package freshness."""
    crate = _g5_executor_crate_dir(crate_dir)
    return _g5_executor_digest_inputs(crate, g5_executor_source_inputs(crate))


def g5_shared_prefix_extensions(prefix: Path | None = None) -> tuple[Path, ...]:
    """Return any `pgagent_wasm*` path under the shared pgembed prefix."""
    root = PGINSTALL_SOURCE if prefix is None else Path(prefix)
    if not root.is_dir():
        return ()
    try:
        return tuple(sorted(root.rglob("pgagent_wasm*")))
    except OSError as exc:
        raise G5ExecutorPackagingError("shared pgembed prefix scan failed") from exc


def assert_g5_shared_prefix_clean(prefix: Path | None = None) -> None:
    leaked = g5_shared_prefix_extensions(prefix)
    if leaked:
        raise G5ExecutorPackagingError(f"shared pgembed prefix contains {len(leaked)} pgagent_wasm paths")


def _g5_executor_package_marker(marker_path: Path) -> dict[str, Any]:
    if not marker_path.is_file() or marker_path.is_symlink():
        raise G5ExecutorPackagingError("package source-digest marker is absent")
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise G5ExecutorPackagingError("package source-digest marker is not valid JSON") from exc
    if not isinstance(marker, dict) or marker.get("schema") != G5_EXECUTOR_PACKAGE_MARKER_SCHEMA:
        raise G5ExecutorPackagingError("package source-digest marker schema is unsupported")
    if marker.get("extension") != "pgagent_wasm" or marker.get("version") != "1.0.0":
        raise G5ExecutorPackagingError("package source-digest marker extension identity is unsupported")
    if marker.get("crate") != "v29/wasm/pgagent_wasm":
        raise G5ExecutorPackagingError("package source-digest marker names an unsupported crate")
    if marker.get("source_digest_algorithm") != G5_EXECUTOR_SOURCE_DIGEST_ALGORITHM:
        raise G5ExecutorPackagingError("package source-digest algorithm is unsupported")
    for key in ("source_digest", "library_sha256", "install_sql_sha256", "control_sha256"):
        value = marker.get(key)
        if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
            raise G5ExecutorPackagingError(f"package source-digest marker {key} is malformed")
    if not isinstance(marker.get("library"), str) or marker["library"] not in G5_EXECUTOR_LIBRARY_NAMES:
        raise G5ExecutorPackagingError("package source-digest marker library name is unsupported")
    if not isinstance(marker.get("library_size"), int) or marker["library_size"] <= 0:
        raise G5ExecutorPackagingError("package source-digest marker library size is malformed")
    if not isinstance(marker.get("source_file_count"), int) or marker["source_file_count"] <= 0:
        raise G5ExecutorPackagingError("package source-digest marker source file count is malformed")
    return marker


def g5_executor_package_files(package_dir: Path | None = None) -> G5ExecutorPackageFiles:
    """Verify exactly one library, pinned SQL/control, and a fresh-source marker."""
    package = _g5_executor_assert_private_path(_g5_executor_resolve_package_dir(package_dir), "package directory")
    if not package.is_dir():
        raise G5ExecutorPackagingError("package directory is absent")
    libraries = sorted(
        path for path in package.rglob("*")
        if path.is_file() and not path.is_symlink() and path.name in G5_EXECUTOR_LIBRARY_NAMES
    )
    controls = sorted(
        path for path in package.rglob(G5_EXECUTOR_PACKAGE_CONTROL_NAME)
        if path.is_file() and not path.is_symlink()
    )
    scripts = sorted(
        path for path in package.rglob(G5_EXECUTOR_PACKAGE_SCRIPT_NAME)
        if path.is_file() and not path.is_symlink()
    )
    markers = sorted(
        path for path in package.rglob(G5_EXECUTOR_PACKAGE_MARKER_NAME)
        if path.is_file() and not path.is_symlink()
    )
    if len(libraries) != 1 or len(controls) != 1 or len(scripts) != 1 or len(markers) != 1:
        raise G5ExecutorPackagingError(
            "package layout is incomplete "
            f"libraries={len(libraries)} controls={len(controls)} scripts={len(scripts)} markers={len(markers)}"
        )
    if markers[0].parent != package:
        raise G5ExecutorPackagingError("package source-digest marker is not at the package root")
    if _sha256_file(scripts[0]) != G5_EXECUTOR_INSTALL_SQL_SHA256:
        raise G5ExecutorPackagingError("packaged install SQL digest does not match the pinned script")
    if _sha256_file(controls[0]) != G5_EXECUTOR_CONTROL_SHA256:
        raise G5ExecutorPackagingError("packaged control digest does not match the pinned control file")
    try:
        manifest = _load_g5_executor_manifest()
    except MigrationConfigurationError as exc:
        raise G5ExecutorPackagingError("G5 executor manifest is unavailable") from exc
    if manifest["install_sql_sha256"] != G5_EXECUTOR_INSTALL_SQL_SHA256 or manifest["control_sha256"] != G5_EXECUTOR_CONTROL_SHA256:
        raise G5ExecutorPackagingError("pinned package digests disagree with the executor manifest")
    marker = _g5_executor_package_marker(markers[0])
    inputs = g5_executor_source_inputs()
    source_digest = _g5_executor_digest_inputs(_g5_executor_crate_dir(), inputs)
    if marker["source_digest"] != source_digest:
        raise G5ExecutorPackagingError("package library is stale for the current source digest")
    if marker["source_file_count"] != len(inputs):
        raise G5ExecutorPackagingError("package source file count drifted")
    if marker["library"] != libraries[0].name:
        raise G5ExecutorPackagingError("package source-digest marker names a different library")
    if marker["library_sha256"] != _sha256_file(libraries[0]):
        raise G5ExecutorPackagingError("package library digest does not match its marker")
    if marker["library_size"] != libraries[0].stat().st_size:
        raise G5ExecutorPackagingError("package library size does not match its marker")
    if marker["install_sql_sha256"] != G5_EXECUTOR_INSTALL_SQL_SHA256 or marker["control_sha256"] != G5_EXECUTOR_CONTROL_SHA256:
        raise G5ExecutorPackagingError("package source-digest marker pins different SQL/control digests")
    return G5ExecutorPackageFiles(
        root=package,
        library=libraries[0],
        control=controls[0],
        script=scripts[0],
        marker=markers[0],
    )


def g5_executor_package_ready(package_dir: Path | None = None) -> bool:
    """Return whether the private package is complete, pinned, and source-fresh."""
    try:
        g5_executor_package_files(package_dir)
    except (G5ExecutorPackagingError, OSError):
        return False
    return True


def _g5_executor_default_target_dir() -> Path:
    override = os.environ.get(G5_EXECUTOR_CARGO_TARGET_ENV)
    if not override:
        return G5_EXECUTOR_CARGO_TARGET_DIR
    candidate = Path(override).expanduser()
    return candidate if candidate.is_absolute() else (ROOT / candidate)


def _g5_executor_build_environment(target_dir: Path) -> dict[str, str]:
    pg_config = PGINSTALL_SOURCE / "bin" / "pg_config"
    if not pg_config.is_file():
        raise G5ExecutorPackagingError("shared PostgreSQL pg_config is absent")
    environment = os.environ.copy()
    for key in (
        "CARGO_TARGET_DIR",
        "CARGO_BUILD_TARGET",
        "CARGO_ENCODED_RUSTFLAGS",
        "RUSTFLAGS",
        "RUSTUP_TOOLCHAIN",
        "PGRX_PG_CONFIG_PATH",
        "CARGO_NET_OFFLINE",
        "CARGO_INCREMENTAL",
        "CLANG_NO_DEFAULT_CONFIG",
    ):
        environment.pop(key, None)
    environment.update({
        "CARGO_TARGET_DIR": str(target_dir),
        "CARGO_NET_OFFLINE": "true",
        "CARGO_INCREMENTAL": "0",
        "CLANG_NO_DEFAULT_CONFIG": "1",
        "RUSTFLAGS": G5_EXECUTOR_RUSTFLAGS,
        "PGRX_PG_CONFIG_PATH": str(pg_config),
        "CARGO_TERM_COLOR": "never",
        "LC_ALL": "C",
        "LANG": "C",
        "PYTHONDONTWRITEBYTECODE": "1",
    })
    return environment


def _g5_executor_build_library(crate: Path, target_dir: Path, log_path: Path) -> Path:
    """Build a fresh release cdylib offline with the pinned Rust toolchain."""
    target_dir = _g5_executor_assert_private_path(target_dir, "cargo target directory")
    cargo = shutil.which("cargo")
    if cargo is None:
        raise G5ExecutorPackagingError("cargo is not available on PATH")
    target_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(target_dir, 0o700)
    log_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    command = [
        cargo,
        f"+{G5_EXECUTOR_RUST_TOOLCHAIN}",
        "build",
        "--release",
        "--locked",
        "--offline",
        "--no-default-features",
        "--features",
        "pg18",
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=crate,
            env=_g5_executor_build_environment(target_dir),
            check=False,
            capture_output=True,
            text=True,
            timeout=G5_EXECUTOR_BUILD_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        detail = f"cargo build timed out after {G5_EXECUTOR_BUILD_TIMEOUT_SECONDS}s"
        try:
            log_path.write_text(str(exc.stdout or "") + "\n" + str(exc.stderr or ""), encoding="utf-8")
            os.chmod(log_path, 0o600)
        except OSError:
            pass
        raise G5ExecutorPackagingError(detail) from exc
    log_text = (completed.stdout or "") + "\n" + (completed.stderr or "")
    try:
        log_path.write_text(log_text, encoding="utf-8")
        os.chmod(log_path, 0o600)
    except OSError as exc:
        raise G5ExecutorPackagingError("cargo build log cannot be written") from exc
    if completed.returncode != 0:
        tail = re.sub(r"\s+", " ", log_text[-1200:]).strip()
        raise G5ExecutorPackagingError(f"cargo build exit {completed.returncode}; log={log_path.name}; tail={tail}")
    candidates = [
        target_dir / "release" / f"libpgagent_wasm{suffix}"
        for suffix in (".dylib", ".so")
        if (target_dir / "release" / f"libpgagent_wasm{suffix}").is_file()
        and not (target_dir / "release" / f"libpgagent_wasm{suffix}").is_symlink()
    ]
    if not candidates:
        candidates = sorted(
            path for path in target_dir.glob("*/release/libpgagent_wasm.*")
            if path.is_file() and not path.is_symlink()
        )
    if len(candidates) != 1:
        raise G5ExecutorPackagingError(f"cargo build produced {len(candidates)} candidate libraries")
    library = candidates[0]
    if library.stat().st_size <= 0:
        raise G5ExecutorPackagingError("cargo build produced an empty library")
    return library


def _g5_executor_write_package(package: Path, library: Path, marker: dict[str, Any], staged_library_name: str) -> None:
    """Write pinned SQL/control plus the fresh library and marker as one package."""
    package = _g5_executor_assert_private_path(package, "package directory")
    if not G5_EXECUTOR_INSTALL_SQL_PATH.is_file() or G5_EXECUTOR_INSTALL_SQL_PATH.is_symlink():
        raise G5ExecutorPackagingError("pinned install SQL is absent")
    if _sha256_file(G5_EXECUTOR_INSTALL_SQL_PATH) != G5_EXECUTOR_INSTALL_SQL_SHA256:
        raise G5ExecutorPackagingError("pinned install SQL digest drifted")
    if not G5_EXECUTOR_CONTROL_PATH.is_file() or G5_EXECUTOR_CONTROL_PATH.is_symlink():
        raise G5ExecutorPackagingError("pinned control file is absent")
    if _sha256_file(G5_EXECUTOR_CONTROL_PATH) != G5_EXECUTOR_CONTROL_SHA256:
        raise G5ExecutorPackagingError("pinned control digest drifted")
    package.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(package.parent, 0o700)
    if package.exists():
        if package.is_symlink() or not package.is_dir():
            raise G5ExecutorPackagingError("package path exists but is not a directory")
        shutil.rmtree(package)
    package.mkdir(mode=0o700)
    os.chmod(package, 0o700)
    for source, name in (
        (G5_EXECUTOR_INSTALL_SQL_PATH, G5_EXECUTOR_PACKAGE_SCRIPT_NAME),
        (G5_EXECUTOR_CONTROL_PATH, G5_EXECUTOR_PACKAGE_CONTROL_NAME),
        (library, staged_library_name),
    ):
        if not source.is_file() or source.is_symlink():
            raise G5ExecutorPackagingError(f"package source is not a regular file: {source.name}")
        shutil.copyfile(source, package / name)
        os.chmod(package / name, 0o600)
    marker_path = package / G5_EXECUTOR_PACKAGE_MARKER_NAME
    marker_path.write_text(json.dumps(marker, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(marker_path, 0o600)


def prepare_g5_executor_package(
    package_dir: Path | None = None,
    *,
    target_dir: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Build and stage the supported canonical G5 executor package.

    A ready package (one library, pinned SQL/control, fresh source marker) is
    reused. Otherwise a fresh release library is built offline from the current
    crate source and staged with the pinned SQL/control. Generated pgrx SQL is
    never compared with the pinned script.
    """
    package = _g5_executor_assert_private_path(_g5_executor_resolve_package_dir(package_dir), "package directory")
    if package == SCRATCH_ROOT.resolve():
        raise G5ExecutorPackagingError("package directory must be a child of the scratch root")
    if not force:
        try:
            files = g5_executor_package_files(package)
        except G5ExecutorPackagingError:
            files = None
        if files is not None:
            assert_g5_shared_prefix_clean()
            return _g5_executor_package_evidence(files, reused=True, built=False)
    crate = _g5_executor_crate_dir()
    target = _g5_executor_assert_private_path(
        _g5_executor_default_target_dir() if target_dir is None else Path(target_dir),
        "cargo target directory",
    )
    before = g5_shared_prefix_extensions()
    if before:
        raise G5ExecutorPackagingError(f"shared pgembed prefix already contains {len(before)} pgagent_wasm paths")
    source_inputs = g5_executor_source_inputs(crate)
    source_digest = _g5_executor_digest_inputs(crate, source_inputs)
    log_path = target.parent / "g5-executor-build.log"
    library = _g5_executor_build_library(crate, target, log_path)
    rebuilt_inputs = g5_executor_source_inputs(crate)
    rebuilt_digest = _g5_executor_digest_inputs(crate, rebuilt_inputs)
    if rebuilt_digest != source_digest or len(rebuilt_inputs) != len(source_inputs):
        raise G5ExecutorPackagingError("pgagent_wasm source tree changed during the build")
    library_digest = _sha256_file(library)
    staged_library_name = "pgagent_wasm.dylib" if library.suffix == ".dylib" else "pgagent_wasm.so"
    marker = {
        "schema": G5_EXECUTOR_PACKAGE_MARKER_SCHEMA,
        "extension": "pgagent_wasm",
        "version": "1.0.0",
        "crate": "v29/wasm/pgagent_wasm",
        "source_digest": source_digest,
        "source_digest_algorithm": G5_EXECUTOR_SOURCE_DIGEST_ALGORITHM,
        "source_file_count": len(source_inputs),
        "library": staged_library_name,
        "library_sha256": library_digest,
        "library_size": library.stat().st_size,
        "install_sql_sha256": G5_EXECUTOR_INSTALL_SQL_SHA256,
        "control_sha256": G5_EXECUTOR_CONTROL_SHA256,
        "toolchain": G5_EXECUTOR_RUST_TOOLCHAIN,
        "build": {
            "command": "cargo +1.99.1 build --release --locked --offline --no-default-features --features pg18",
            "profile": "release",
            "locked": True,
            "offline": True,
            "features": ["pg18"],
        },
    }
    _g5_executor_write_package(package, library, marker, staged_library_name)
    files = g5_executor_package_files(package)
    assert_g5_shared_prefix_clean()
    return _g5_executor_package_evidence(files, reused=False, built=True)


def _g5_executor_package_evidence(
    files: G5ExecutorPackageFiles,
    *,
    reused: bool,
    built: bool,
) -> dict[str, Any]:
    marker = _g5_executor_package_marker(files.marker)
    return {
        "schema": "v29-g5-executor-package-staging-v1",
        "reused": reused,
        "built": built,
        "library": files.library.name,
        "library_sha256": marker["library_sha256"],
        "library_size": marker["library_size"],
        "source_digest": marker["source_digest"],
        "source_file_count": marker["source_file_count"],
        "install_sql_sha256": marker["install_sql_sha256"],
        "control_sha256": marker["control_sha256"],
    }


def _assert_g5_executor_extension_loaded(connection) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT extversion FROM pg_extension WHERE extname = 'pgagent_wasm' ORDER BY extversion")
        rows = cursor.fetchall()
        if rows != [("1.0.0",)]:
            raise MigrationApplyError("extension_invalid", f"pg_extension rows were {rows}")
        cursor.execute("SELECT pgagent_wasm.pgagent_wasm_smoke()")
        smoke = cursor.fetchone()
        if smoke != ("pgagent_wasm 1.0.0",):
            raise MigrationApplyError("extension_invalid", f"smoke returned {smoke}")
        cursor.execute(
            """
            SELECT p.proname
            FROM pg_depend AS dependency
            JOIN pg_extension AS extension ON extension.oid = dependency.refobjid
            JOIN pg_proc AS p ON p.oid = dependency.objid
            WHERE dependency.refclassid = 'pg_extension'::regclass
              AND dependency.classid = 'pg_proc'::regclass
              AND dependency.deptype = 'e'
              AND extension.extname = 'pgagent_wasm'
            ORDER BY p.proname
            """
        )
        names = [row[0] for row in cursor.fetchall()]
        if names != ["_execute_step_native", "pgagent_wasm_smoke"]:
            raise MigrationApplyError("extension_invalid", f"extension members were {names}")
    connection.rollback()


G8S_STREAM_GUARDED_SCHEMA_ID = "v29-g8s-stream-ddl-manifest-v1"
G8S_STREAM_GUARDED_STEP_VERSION = 17
G8S_STREAM_GUARDED_STEP_NAME = "0017_cordis_durable_run_streams"
G8S_STREAM_GUARDED_OWNER = "v29_cordis_executor"
G8S_STREAM_GUARDED_DEPENDS_ON = (7, 9, 13)
G8S_STREAM_GUARDED_SEARCH_PATH = "pg_catalog,v29_cordis,pg_temp"
G8S_STREAM_GUARDED_STEP_SHA256 = "e33d4136e46f8ab5ac6e6d80113a6a022aa0eb9e15ee2e08256d714c81705bdc"
_G8S_STREAM_MANIFEST_KEYS = frozenset({
    "schema", "version", "step_name", "depends_on", "step_sha256", "step_bytes",
    "owner", "search_path", "functions", "tables", "acl", "table_grants",
    "stream_event_kinds", "marker",
})
_G8S_STREAM_FUNCTION_KEYS = frozenset({
    "name", "signature", "create", "returns", "language", "volatility",
    "security_definer", "search_path",
})
_G8S_STREAM_ACL_KEYS = frozenset({"name", "signature", "revoke_public", "execute_grantees"})
_G8S_STREAM_TABLE_GRANT_KEYS = frozenset({"table", "select_grantees"})
_G8S_STREAM_KIND_KEYS = frozenset({"kind", "schema_id", "validator_version", "enabled"})
_G8S_STREAM_MARKER_KEYS = frozenset({"event_kind", "validator"})
_G8S_STREAM_EXPECTED_FUNCTIONS = (
    {
        "name": "v29_cordis.run_stream_closed_payload_valid",
        "signature": "run_stream_closed_payload_valid(jsonb)",
        "create": "create",
        "returns": "boolean",
        "language": "sql",
        "volatility": "immutable",
        "security_definer": False,
        "search_path": G8S_STREAM_GUARDED_SEARCH_PATH,
    },
    {
        "name": "v29_cordis.run_stream_is_sealed",
        "signature": "run_stream_is_sealed(uuid)",
        "create": "create",
        "returns": "boolean",
        "language": "sql",
        "volatility": "stable",
        "security_definer": False,
        "search_path": G8S_STREAM_GUARDED_SEARCH_PATH,
    },
    {
        "name": "v29_cordis.seal_run_stream",
        "signature": "seal_run_stream(uuid)",
        "create": "create",
        "returns": "bigint",
        "language": "plpgsql",
        "volatility": "volatile",
        "security_definer": True,
        "search_path": G8S_STREAM_GUARDED_SEARCH_PATH,
    },
    {
        "name": "v29_cordis.run_stream_append",
        "signature": "run_stream_append(bytea)",
        "create": "create",
        "returns": "bytea",
        "language": "plpgsql",
        "volatility": "volatile",
        "security_definer": True,
        "search_path": G8S_STREAM_GUARDED_SEARCH_PATH,
    },
    {
        "name": "v29_cordis.run_stream_project_entry",
        "signature": "run_stream_project_entry(bytea)",
        "create": "create",
        "returns": "bytea",
        "language": "plpgsql",
        "volatility": "volatile",
        "security_definer": True,
        "search_path": G8S_STREAM_GUARDED_SEARCH_PATH,
    },
)
_G8S_STREAM_EXPECTED_TABLES = (
    "v29_cordis.run_stream_event_kinds",
    "v29_cordis.run_stream_entries",
    "v29_cordis.run_stream_producers",
    "v29_cordis.run_stream_state",
    "v29_cordis.run_stream_payloads",
    "v29_cordis.run_stream_retention",
)
_G8S_STREAM_EXPECTED_ACL = (
    {
        "name": "v29_cordis.run_stream_closed_payload_valid",
        "signature": "run_stream_closed_payload_valid(jsonb)",
        "revoke_public": True,
        "execute_grantees": [],
    },
    {
        "name": "v29_cordis.run_stream_is_sealed",
        "signature": "run_stream_is_sealed(uuid)",
        "revoke_public": True,
        "execute_grantees": [],
    },
    {
        "name": "v29_cordis.seal_run_stream",
        "signature": "seal_run_stream(uuid)",
        "revoke_public": True,
        "execute_grantees": [],
    },
    {
        "name": "v29_cordis.run_stream_append",
        "signature": "run_stream_append(bytea)",
        "revoke_public": True,
        "execute_grantees": [],
    },
    {
        "name": "v29_cordis.run_stream_project_entry",
        "signature": "run_stream_project_entry(bytea)",
        "revoke_public": True,
        "execute_grantees": ["v29_runtime"],
    },
)
_G8S_STREAM_EXPECTED_TABLE_GRANTS = tuple(
    {"table": table, "select_grantees": ["v29_runtime", "v29_readonly"]}
    for table in _G8S_STREAM_EXPECTED_TABLES
)
_G8S_STREAM_EXPECTED_KINDS = (
    {"kind": "harness.prepared", "schema_id": "v29-harness-prepared-v1", "validator_version": 1, "enabled": True},
    {"kind": "harness.dispatched", "schema_id": "v29-harness-dispatched-v1", "validator_version": 1, "enabled": True},
    {"kind": "harness.settled", "schema_id": "v29-harness-settled-v1", "validator_version": 1, "enabled": True},
    {"kind": "harness.unknown", "schema_id": "v29-harness-unknown-v1", "validator_version": 1, "enabled": True},
    {"kind": "harness.inverse", "schema_id": "v29-harness-inverse-v1", "validator_version": 1, "enabled": True},
    {"kind": "harness.teardown", "schema_id": "v29-harness-teardown-v1", "validator_version": 1, "enabled": True},
)
_G8S_STREAM_EXPECTED_MARKER = {
    "event_kind": "run_stream_closed",
    "validator": "v29_cordis.run_stream_closed_payload_valid",
}
_G8S_STREAM_FUNCTION_HEADER_RE = re.compile(
    r"^CREATE\s+(OR\s+REPLACE\s+)?FUNCTION\s+(v29_cordis\.\w+)\s*\(([^)]*)\)\s*"
    r"RETURNS\s+(\w+)\s+LANGUAGE\s+(\w+)\s+(VOLATILE|STABLE|IMMUTABLE)(\s+SECURITY\s+DEFINER)?\s+"
    r"SET\s+search_path\s*=\s*(.*?)\s+AS\s+(\$[A-Za-z_0-9]*\$)",
    re.IGNORECASE,
)
_G8S_STREAM_VOLATILITY_MAP = {
    "volatile": "volatile",
    "stable": "stable",
    "immutable": "immutable",
}


def _g8s_stream_strict_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in result:
            raise MigrationConfigurationError("G8-S stream manifest repeats a JSON key")
        result[key] = value
    return result


def _g8s_stream_reject_json_constant(token: str) -> Any:
    raise MigrationConfigurationError("G8-S stream manifest contains a non-JSON constant")


def _g8s_stream_signature_types(signature: str) -> tuple[str, ...]:
    if not isinstance(signature, str) or "(" not in signature or not signature.endswith(")"):
        raise MigrationConfigurationError("G8-S stream manifest function signature is malformed")
    args = signature[signature.find("(") + 1:-1]
    return tuple(part.strip().lower() for part in args.split(",") if part.strip())


def _g8s_stream_function_key(name: str, argument_types: tuple[str, ...]) -> tuple[str, tuple[str, ...]]:
    return (name.lower(), tuple(item.lower() for item in argument_types))


def _g8s_stream_expected_function_map() -> dict[tuple[str, tuple[str, ...]], dict[str, Any]]:
    return {
        _g8s_stream_function_key(entry["name"], _g8s_stream_signature_types(entry["signature"])): dict(entry)
        for entry in _G8S_STREAM_EXPECTED_FUNCTIONS
    }


def _g8s_stream_expected_acl_map() -> dict[tuple[str, tuple[str, ...]], dict[str, Any]]:
    return {
        _g8s_stream_function_key(entry["name"], _g8s_stream_signature_types(entry["signature"])): dict(entry)
        for entry in _G8S_STREAM_EXPECTED_ACL
    }


def _load_stream_guarded_manifest() -> dict[str, Any]:
    """Load the closed G8-S WP1 stream DDL manifest."""
    path = G8S_STREAM_GUARDED_MANIFEST_PATH
    if not path.is_file() or path.is_symlink():
        raise MigrationConfigurationError("G8-S stream DDL manifest is absent")
    try:
        manifest = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_g8s_stream_strict_json_object,
            parse_constant=_g8s_stream_reject_json_constant,
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise MigrationConfigurationError("G8-S stream DDL manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or set(manifest) != _G8S_STREAM_MANIFEST_KEYS:
        raise MigrationConfigurationError("G8-S stream DDL manifest field set is unsupported")
    if manifest["schema"] != G8S_STREAM_GUARDED_SCHEMA_ID:
        raise MigrationConfigurationError("G8-S stream DDL manifest schema is unsupported")
    if type(manifest["version"]) is not int or manifest["version"] != G8S_STREAM_GUARDED_STEP_VERSION:
        raise MigrationConfigurationError("G8-S stream DDL manifest version is not 17")
    if manifest["step_name"] != G8S_STREAM_GUARDED_STEP_NAME:
        raise MigrationConfigurationError("G8-S stream DDL manifest step name is unsupported")
    depends_on = manifest["depends_on"]
    if (
        not isinstance(depends_on, list)
        or any(type(item) is not int for item in depends_on)
        or tuple(depends_on) != G8S_STREAM_GUARDED_DEPENDS_ON
    ):
        raise MigrationConfigurationError("G8-S stream DDL manifest depends_on is unsupported")
    if type(manifest["step_sha256"]) is not str or re.fullmatch(r"[0-9a-f]{64}", manifest["step_sha256"]) is None:
        raise MigrationConfigurationError("G8-S stream DDL manifest step digest is malformed")
    if manifest["step_sha256"] != G8S_STREAM_GUARDED_STEP_SHA256:
        raise MigrationConfigurationError("G8-S stream DDL manifest step digest differs from the fixed pin")
    if type(manifest["step_bytes"]) is not int or manifest["step_bytes"] <= 0:
        raise MigrationConfigurationError("G8-S stream DDL manifest byte count is malformed")
    if manifest["owner"] != G8S_STREAM_GUARDED_OWNER:
        raise MigrationConfigurationError("G8-S stream DDL manifest owner is not the cordis executor")
    if manifest["search_path"] != G8S_STREAM_GUARDED_SEARCH_PATH:
        raise MigrationConfigurationError("G8-S stream DDL manifest search_path is unsupported")

    functions = manifest["functions"]
    if not isinstance(functions, list) or len(functions) != len(_G8S_STREAM_EXPECTED_FUNCTIONS):
        raise MigrationConfigurationError("G8-S stream DDL manifest function count is unsupported")
    function_map: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    for entry in functions:
        if not isinstance(entry, dict) or set(entry) != _G8S_STREAM_FUNCTION_KEYS:
            raise MigrationConfigurationError("G8-S stream DDL manifest function entry shape is unsupported")
        for key in ("name", "signature", "create", "returns", "language", "volatility", "search_path"):
            if type(entry[key]) is not str or not entry[key]:
                raise MigrationConfigurationError("G8-S stream DDL manifest function attribute is malformed")
        if type(entry["security_definer"]) is not bool:
            raise MigrationConfigurationError("G8-S stream DDL manifest function security flag is malformed")
        function_key = _g8s_stream_function_key(entry["name"], _g8s_stream_signature_types(entry["signature"]))
        if function_key in function_map:
            raise MigrationConfigurationError("G8-S stream DDL manifest repeats a function")
        function_map[function_key] = dict(entry)
    if function_map != _g8s_stream_expected_function_map():
        raise MigrationConfigurationError("G8-S stream DDL manifest functions differ from the pinned contract")

    tables = manifest["tables"]
    if not isinstance(tables, list) or any(type(table) is not str for table in tables):
        raise MigrationConfigurationError("G8-S stream DDL manifest table inventory is malformed")
    if tuple(tables) != _G8S_STREAM_EXPECTED_TABLES:
        raise MigrationConfigurationError("G8-S stream DDL manifest tables differ from the pinned contract")

    acl = manifest["acl"]
    if not isinstance(acl, list) or len(acl) != len(_G8S_STREAM_EXPECTED_ACL):
        raise MigrationConfigurationError("G8-S stream DDL manifest acl count is unsupported")
    acl_map: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    for entry in acl:
        if not isinstance(entry, dict) or set(entry) != _G8S_STREAM_ACL_KEYS:
            raise MigrationConfigurationError("G8-S stream DDL manifest acl entry shape is unsupported")
        if type(entry["name"]) is not str or type(entry["signature"]) is not str:
            raise MigrationConfigurationError("G8-S stream DDL manifest acl entry is malformed")
        if type(entry["revoke_public"]) is not bool:
            raise MigrationConfigurationError("G8-S stream DDL manifest acl revoke flag is malformed")
        grantees = entry["execute_grantees"]
        if (
            not isinstance(grantees, list)
            or any(type(grantee) is not str or re.fullmatch(r"v29_[a-z_][a-z0-9_]*", grantee) is None for grantee in grantees)
            or len(set(grantees)) != len(grantees)
        ):
            raise MigrationConfigurationError("G8-S stream DDL manifest acl grantees are malformed")
        acl_key = _g8s_stream_function_key(entry["name"], _g8s_stream_signature_types(entry["signature"]))
        if acl_key in acl_map:
            raise MigrationConfigurationError("G8-S stream DDL manifest repeats an acl entry")
        acl_map[acl_key] = dict(entry)
    if acl_map != _g8s_stream_expected_acl_map():
        raise MigrationConfigurationError("G8-S stream DDL manifest acl differs from the pinned contract")

    table_grants = manifest["table_grants"]
    if not isinstance(table_grants, list) or len(table_grants) != len(_G8S_STREAM_EXPECTED_TABLE_GRANTS):
        raise MigrationConfigurationError("G8-S stream DDL manifest table grant count is unsupported")
    table_grant_map: dict[str, dict[str, Any]] = {}
    for entry in table_grants:
        if not isinstance(entry, dict) or set(entry) != _G8S_STREAM_TABLE_GRANT_KEYS:
            raise MigrationConfigurationError("G8-S stream DDL manifest table grant shape is unsupported")
        if type(entry["table"]) is not str:
            raise MigrationConfigurationError("G8-S stream DDL manifest table grant target is malformed")
        grantees = entry["select_grantees"]
        if (
            not isinstance(grantees, list)
            or any(type(grantee) is not str or re.fullmatch(r"v29_[a-z_][a-z0-9_]*", grantee) is None for grantee in grantees)
            or len(set(grantees)) != len(grantees)
        ):
            raise MigrationConfigurationError("G8-S stream DDL manifest table grant grantees are malformed")
        if entry["table"] in table_grant_map:
            raise MigrationConfigurationError("G8-S stream DDL manifest repeats a table grant")
        table_grant_map[entry["table"]] = dict(entry)
    expected_table_grants = {entry["table"]: dict(entry) for entry in _G8S_STREAM_EXPECTED_TABLE_GRANTS}
    if table_grant_map != expected_table_grants:
        raise MigrationConfigurationError("G8-S stream DDL manifest table grants differ from the pinned contract")

    kinds = manifest["stream_event_kinds"]
    if not isinstance(kinds, list) or len(kinds) != len(_G8S_STREAM_EXPECTED_KINDS):
        raise MigrationConfigurationError("G8-S stream DDL manifest stream kind count is unsupported")
    for entry in kinds:
        if not isinstance(entry, dict) or set(entry) != _G8S_STREAM_KIND_KEYS:
            raise MigrationConfigurationError("G8-S stream DDL manifest stream kind entry shape is unsupported")
        if (
            type(entry["kind"]) is not str
            or type(entry["schema_id"]) is not str
            or type(entry["validator_version"]) is not int
            or type(entry["enabled"]) is not bool
        ):
            raise MigrationConfigurationError("G8-S stream DDL manifest stream kind entry is malformed")
    if tuple(kinds) != tuple(_G8S_STREAM_EXPECTED_KINDS):
        raise MigrationConfigurationError("G8-S stream DDL manifest stream kinds differ from the pinned contract")

    marker = manifest["marker"]
    if not isinstance(marker, dict) or set(marker) != _G8S_STREAM_MARKER_KEYS:
        raise MigrationConfigurationError("G8-S stream DDL manifest marker shape is unsupported")
    if marker != _G8S_STREAM_EXPECTED_MARKER:
        raise MigrationConfigurationError("G8-S stream DDL manifest marker differs from the pinned contract")
    return manifest


def _g8s_stream_parse_function_statement(normalized: str) -> dict[str, Any]:
    match = _G8S_STREAM_FUNCTION_HEADER_RE.match(normalized)
    if match is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream function header is unsupported")
    or_replace, name, raw_args, returns, language, volatility, security, search_path, tag = match.groups()
    body = normalized[match.end():]
    if not body.endswith(tag):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream function body terminator is malformed")
    body = body[:-len(tag)]
    names: list[str] = []
    types: list[str] = []
    for part in raw_args.split(","):
        piece = part.strip()
        if not piece:
            continue
        tokens = piece.split()
        if len(tokens) < 2:
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream function argument is malformed")
        names.append(tokens[0])
        types.append(" ".join(tokens[1:]).lower())
    short = name.rsplit(".", 1)[-1].lower()
    return {
        "qualified_name": name.lower(),
        "short_name": short,
        "create": "create_or_replace" if or_replace else "create",
        "argument_types": types,
        "signature": f"{short}({', '.join(types)})",
        "returns": returns.lower(),
        "language": language.lower(),
        "volatility": _G8S_STREAM_VOLATILITY_MAP[volatility.lower()],
        "security_definer": bool(security),
        "search_path": ",".join(part.strip() for part in search_path.split(",")),
        "prosrc": body,
        "normalized": normalized,
    }


def _validate_stream_guarded_step(step: ExecutableStep) -> None:
    """Admit step 17 only through the closed G8-S WP1 stream manifest."""
    manifest = _load_stream_guarded_manifest()
    if step.version != manifest["version"] or step.name != manifest["step_name"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream step identity does not match the manifest")
    if type(step.buffer) is not str or type(step.digest) is not str:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream step buffer or digest is malformed")
    actual = _sha256_text(step.buffer)
    if step.digest != actual:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream step digest does not cover its exact buffer")
    if actual != manifest["step_sha256"] or actual != G8S_STREAM_GUARDED_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream step bytes differ from the fixed pin")
    if len(step.buffer.encode("utf-8")) != manifest["step_bytes"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream step byte count differs from the manifest")
    normalized_buffer = _normalize_sql(step.buffer)
    if re.search(r"\bCREATE\s+(?:OR\s+REPLACE\s+)?TRIGGER\b", normalized_buffer, re.IGNORECASE):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream step must not attach a terminal trigger")
    if re.search(r"\bINSERT\s+INTO\s+v29_migrations\.schema_migrations\b", normalized_buffer, re.IGNORECASE):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream step writes its own version marker")
    for pattern in (
        r"\bUPDATE\s+v29_cordis\.events\b",
        r"\bDELETE\s+FROM\s+v29_cordis\.events\b",
        r"\bALTER\s+TABLE\s+v29_cordis\.events\b",
    ):
        if re.search(pattern, normalized_buffer, re.IGNORECASE):
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream step mutates the frozen events authority")

    expected_functions = _g8s_stream_expected_function_map()
    expected_acl = _g8s_stream_expected_acl_map()
    expected_table_grants = {entry["table"]: entry for entry in _G8S_STREAM_EXPECTED_TABLE_GRANTS}
    observed_functions: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    observed_tables: list[str] = []
    function_owners: dict[tuple[str, tuple[str, ...]], str] = {}
    table_owners: dict[str, str] = {}
    function_revokes: set[tuple[str, tuple[str, ...]]] = set()
    function_grants: dict[tuple[str, tuple[str, ...]], set[str]] = {}
    table_grants: dict[str, set[str]] = {}
    stream_kind_inserts: list[str] = []

    for statement in _split_sql_statements(step.buffer):
        normalized = _normalize_sql(statement)
        if not normalized:
            continue
        upper = normalized.upper()
        if upper.startswith(("CREATE FUNCTION ", "CREATE OR REPLACE FUNCTION ")):
            parsed = _g8s_stream_parse_function_statement(normalized)
            function_key = _g8s_stream_function_key(parsed["qualified_name"], tuple(parsed["argument_types"]))
            if function_key in observed_functions:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step repeats a function")
            observed_functions[function_key] = parsed
        elif upper.startswith("CREATE TABLE "):
            match = re.match(r"(?i)CREATE\s+TABLE\s+([^\s(]+)", normalized)
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step has a malformed CREATE TABLE")
            table = match.group(1).lower()
            if table in observed_tables:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step repeats a table")
            observed_tables.append(table)
        elif upper.startswith("ALTER FUNCTION "):
            match = re.match(
                r"(?i)ALTER\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+OWNER\s+TO\s+([A-Za-z_][A-Za-z_0-9]*)$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step has an unsupported ALTER FUNCTION")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            function_key = _g8s_stream_function_key(match.group(1), types)
            if function_key in function_owners:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step repeats a function owner")
            function_owners[function_key] = match.group(3)
        elif upper.startswith("ALTER TABLE "):
            match = re.match(r"(?i)ALTER\s+TABLE\s+([^\s]+)\s+OWNER\s+TO\s+([A-Za-z_][A-Za-z_0-9]*)$", normalized)
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step has an unsupported ALTER TABLE")
            table = match.group(1).lower()
            if table in table_owners:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step repeats a table owner")
            table_owners[table] = match.group(2)
        elif upper.startswith("REVOKE ALL ON FUNCTION "):
            match = re.match(
                r"(?i)REVOKE\s+ALL\s+ON\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+FROM\s+PUBLIC$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step has an unsupported function revoke")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            function_key = _g8s_stream_function_key(match.group(1), types)
            if function_key in function_revokes:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step repeats a function revoke")
            function_revokes.add(function_key)
        elif upper.startswith("GRANT EXECUTE ON FUNCTION "):
            match = re.match(
                r"(?i)GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+TO\s+([A-Za-z_][A-Za-z_0-9]*)$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step has an unsupported function grant")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            function_key = _g8s_stream_function_key(match.group(1), types)
            function_grants.setdefault(function_key, set()).add(match.group(3))
        elif upper.startswith("GRANT SELECT ON "):
            match = re.match(r"(?i)GRANT\s+SELECT\s+ON\s+([^\s]+)\s+TO\s+(.+)$", normalized)
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step has an unsupported table grant")
            table = match.group(1).lower()
            grantees = {part.strip() for part in match.group(2).split(",") if part.strip()}
            if not grantees:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step has an empty table grant")
            table_grants.setdefault(table, set()).update(grantees)
        elif upper.startswith(("GRANT ", "REVOKE ")):
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream step has an unexpected grant or revoke")
        elif upper.startswith("ALTER DEFAULT PRIVILEGES "):
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream step changes default privileges")
        elif upper.startswith((
            "CREATE TRIGGER ", "CREATE OR REPLACE TRIGGER ", "DROP ", "TRUNCATE ",
            "CREATE SCHEMA ", "CREATE ROLE ", "ALTER ROLE ",
        )):
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream step contains a forbidden object statement")
        elif upper.startswith(("CREATE INDEX ", "CREATE UNIQUE INDEX ")):
            match = re.match(r"(?i)CREATE\s+(?:UNIQUE\s+)?INDEX\s+([^\s]+)\s+ON\s+([^\s(]+)", normalized)
            if match is None or match.group(2).lower() not in _G8S_STREAM_EXPECTED_TABLES:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream index targets an undeclared table")
        elif upper.startswith("INSERT INTO "):
            if re.match(r"(?i)INSERT\s+INTO\s+v29_cordis\.run_stream_event_kinds\b", normalized) is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded stream step inserts outside the stream kind registry")
            stream_kind_inserts.append(normalized)
        elif upper.startswith("COMMENT ON "):
            continue
        else:
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream step contains an unexpected statement")

    append_key = _g8s_stream_function_key("v29_cordis.run_stream_append", ("bytea",))
    append_function = observed_functions.get(append_key)
    if append_function is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream step is missing the run_stream_append seam")
    advisory_tokens = re.findall(r"\bpg_advisory\w*", _strip_sql_comments(normalized_buffer), re.IGNORECASE)
    append_body = _strip_sql_comments(append_function["prosrc"])
    append_advisories = re.findall(r"\bpg_advisory\w*", append_body, re.IGNORECASE)
    if len(advisory_tokens) != 1 or len(append_advisories) != 1:
        raise MigrationApplyError(
            "guard_artifact_invalid",
            "guarded stream step may take exactly one advisory lock and only inside run_stream_append",
        )
    if append_advisories[0].lower() != "pg_advisory_xact_lock":
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream step advisory lock kind is unsupported")
    advisory_match = re.search(
        r"\bpg_advisory_xact_lock\s*\(\s*24\s*,\s*1\s*\)", append_body, re.IGNORECASE
    )
    if advisory_match is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream step advisory lock key is unsupported")
    first_lock_position: int | None = None
    for lock_pattern in (
        r"\bFOR\s+NO\s+KEY\s+UPDATE\b",
        r"\bFOR\s+UPDATE\b",
        r"\bFOR\s+KEY\s+SHARE\b",
        r"\bFOR\s+SHARE\b",
        r"\bUPDATE\s+v29_cordis\.",
    ):
        lock_match = re.search(lock_pattern, append_body, re.IGNORECASE)
        if lock_match is not None and (first_lock_position is None or lock_match.start() < first_lock_position):
            first_lock_position = lock_match.start()
    if first_lock_position is not None and advisory_match.start() > first_lock_position:
        raise MigrationApplyError(
            "guard_artifact_invalid",
            "guarded stream step takes its advisory lock after a row lock",
        )

    if set(observed_functions) != set(expected_functions):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream function set differs from the manifest")
    for function_key, parsed in observed_functions.items():
        expected = expected_functions[function_key]
        if parsed["create"] != expected["create"]:
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream function create form differs from the manifest")
        if parsed["returns"] != expected["returns"].lower():
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream function return type differs from the manifest")
        if parsed["language"] != expected["language"].lower():
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream function language differs from the manifest")
        if parsed["volatility"] != expected["volatility"].lower():
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream function volatility differs from the manifest")
        if parsed["security_definer"] != expected["security_definer"]:
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream function security mode differs from the manifest")
        if parsed["search_path"] != expected["search_path"]:
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream function search_path differs from the manifest")
        if parsed["signature"] != expected["signature"].lower():
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream function signature differs from the manifest")
    if tuple(observed_tables) != _G8S_STREAM_EXPECTED_TABLES:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream table set differs from the manifest")
    if set(function_owners) != set(expected_functions):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream function owner set differs from the manifest")
    if any(owner != manifest["owner"] for owner in function_owners.values()):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream function owner differs from the manifest")
    if set(table_owners) != set(_G8S_STREAM_EXPECTED_TABLES):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream table owner set differs from the manifest")
    if any(owner != manifest["owner"] for owner in table_owners.values()):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream table owner differs from the manifest")
    if function_revokes != set(expected_acl):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream function PUBLIC revoke set differs from the manifest")
    if set(function_grants) - set(expected_acl):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream step grants an undeclared function")
    for function_key, entry in expected_acl.items():
        if not entry["revoke_public"]:
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream manifest does not revoke PUBLIC")
        if function_grants.get(function_key, set()) != set(entry["execute_grantees"]):
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream function execute grants differ from the manifest")
    if set(table_grants) != set(expected_table_grants):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream table grant set differs from the manifest")
    for table, entry in expected_table_grants.items():
        if table_grants.get(table, set()) != set(entry["select_grantees"]):
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream table grants differ from the manifest")

    if len(stream_kind_inserts) != 1:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream step must seed the kind registry exactly once")
    insert_sql = stream_kind_inserts[0]
    expected_kinds = [entry["kind"] for entry in _G8S_STREAM_EXPECTED_KINDS]
    expected_schemas = [entry["schema_id"] for entry in _G8S_STREAM_EXPECTED_KINDS]
    for entry in _G8S_STREAM_EXPECTED_KINDS:
        pattern = re.compile(
            r"'" + re.escape(entry["kind"]) + r"'\s*,\s*'" + re.escape(entry["schema_id"])
            + r"'\s*,\s*1\s*,\s*true",
            re.IGNORECASE,
        )
        if pattern.search(insert_sql) is None:
            raise MigrationApplyError("guard_artifact_invalid", "guarded stream kind seed row differs from the manifest")
    if sorted(re.findall(r"'(harness\.[a-z_]+)'", insert_sql)) != sorted(expected_kinds):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream kind registry contains unexpected kinds")
    if sorted(re.findall(r"'(v29-harness-[a-z]+-v1)'", insert_sql)) != sorted(expected_schemas):
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream kind registry contains unexpected schema ids")

    marker = manifest["marker"]
    if marker["event_kind"] in expected_kinds:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream marker must not be a stream entry kind")
    if marker["validator"] not in {entry["name"] for entry in _G8S_STREAM_EXPECTED_FUNCTIONS}:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream marker validator is not declared")


G5H_HARNESS_GUARDED_SCHEMA_ID = "v29-g5h-harness-ddl-manifest-v1"
G5H_HARNESS_GUARDED_STEP_VERSION = 18
G5H_HARNESS_GUARDED_STEP_NAME = "0018_cordis_harness_attempts"
G5H_HARNESS_GUARDED_OWNER = "v29_cordis_executor"
G5H_HARNESS_GUARDED_DEPENDS_ON = (7, 12, 13, 16, 17)
G5H_HARNESS_GUARDED_SEARCH_PATH = "pg_catalog,v29_cordis,pg_temp"
G5H_HARNESS_GUARDED_STEP_SHA256 = "0b9ae9f92e4ee0dbbacb6a4ad623e230f8083632195affbe1cf54e0349fa5621"
G5H_HARNESS_PREDECESSOR_DEFINITION_SHA256 = "54aec5aa874e3642ef76a18e3fa2e9026d9864eb592ee2c4e757aaec330b7f43"
G5H_HARNESS_REPLACEMENT_FUNCTIONS = frozenset({"v29_cordis.event_payload_valid"})
_G5H_HARNESS_MANIFEST_KEYS = frozenset({
    "schema", "version", "step_name", "depends_on", "step_sha256", "step_bytes",
    "owner", "search_path", "predecessor", "functions", "replacements", "acl",
    "preserved_event_kinds", "added_event_kinds", "direct_table_writes_forbidden",
    "forbidden_objects",
})
_G5H_HARNESS_PREDECESSOR_KEYS = frozenset({
    "name", "signature", "owner", "language", "volatility", "security_definer",
    "search_path", "definition_sha256",
})
_G5H_HARNESS_FUNCTION_KEYS = frozenset({
    "name", "signature", "create", "returns", "language", "volatility",
    "security_definer", "search_path",
})
_G5H_HARNESS_REPLACEMENT_KEYS = frozenset({"name", "signature"})
_G5H_HARNESS_ACL_KEYS = frozenset({"name", "signature", "revoke_public", "execute_grantees"})
_G5H_HARNESS_PRESERVED_EVENT_KINDS = (
    "install_created", "install_reused", "fiber_target_requested", "episode_begun",
    "contributions_appended", "episode_activated", "episode_closing",
    "contributions_released", "pins_released", "episode_closed",
    "install_dispose_progress", "run_progress", "run_refused", "dispatch_progress",
    "receipt",
)
_G5H_HARNESS_ADDED_EVENT_KINDS = (
    "harness.prepared", "harness.dispatched", "harness.settled", "harness.unknown",
    "harness.inverse_started", "harness.inverse_done", "harness.torn_down",
)
_G5H_HARNESS_DIRECT_TABLE_WRITES_FORBIDDEN = (
    "v29_cordis.compensation_policies", "v29_cordis.contributions",
    "v29_cordis.debt_resolutions", "v29_cordis.debts", "v29_cordis.effects",
    "v29_cordis.episodes", "v29_cordis.event_allocator", "v29_cordis.events",
    "v29_cordis.fibers", "v29_cordis.installs", "v29_cordis.operator_approvals",
    "v29_cordis.operator_reconcile_windows", "v29_cordis.pins",
    "v29_cordis.requests", "v29_cordis.runs", "v29_cordis.scopes",
    "v29_cordis.session_bindings", "v29_cordis.successor_readiness",
    "v29_cordis.run_stream_event_kinds", "v29_cordis.run_stream_entries",
    "v29_cordis.run_stream_producers", "v29_cordis.run_stream_state",
    "v29_cordis.run_stream_payloads", "v29_cordis.run_stream_retention",
)
_G5H_HARNESS_FORBIDDEN_OBJECTS = (
    "table", "trigger", "index", "schema", "role", "sequence", "attempt_table",
    "allocator", "stream_writer", "debt_writer", "effect_writer", "pin_writer",
    "readiness_writer", "inverse_descriptor", "episode_snapshot",
)
_G5H_HARNESS_EXPECTED_PREDECESSOR = {
    "name": "v29_cordis.event_payload_valid",
    "signature": "event_payload_valid(text, jsonb)",
    "owner": G5H_HARNESS_GUARDED_OWNER,
    "language": "sql",
    "volatility": "immutable",
    "security_definer": False,
    "search_path": G5H_HARNESS_GUARDED_SEARCH_PATH,
    "definition_sha256": G5H_HARNESS_PREDECESSOR_DEFINITION_SHA256,
}
_G5H_HARNESS_EXPECTED_FUNCTIONS = (
    {
        "name": "v29_cordis.event_payload_valid",
        "signature": "event_payload_valid(text, jsonb)",
        "create": "create_or_replace",
        "returns": "boolean",
        "language": "sql",
        "volatility": "immutable",
        "security_definer": False,
        "search_path": G5H_HARNESS_GUARDED_SEARCH_PATH,
    },
    {
        "name": "v29_cordis.harness_event_append",
        "signature": "harness_event_append(bytea)",
        "create": "create",
        "returns": "bytea",
        "language": "plpgsql",
        "volatility": "volatile",
        "security_definer": True,
        "search_path": G5H_HARNESS_GUARDED_SEARCH_PATH,
    },
    {
        "name": "v29_cordis.harness_attempt_fold",
        "signature": "harness_attempt_fold(uuid)",
        "create": "create",
        "returns": "jsonb",
        "language": "plpgsql",
        "volatility": "stable",
        "security_definer": True,
        "search_path": G5H_HARNESS_GUARDED_SEARCH_PATH,
    },
)
_G5H_HARNESS_EXPECTED_REPLACEMENTS = (
    {"name": "v29_cordis.event_payload_valid", "signature": "event_payload_valid(text, jsonb)"},
)
_G5H_HARNESS_EXPECTED_ACL = (
    {
        "name": "v29_cordis.event_payload_valid",
        "signature": "event_payload_valid(text, jsonb)",
        "revoke_public": True,
        "execute_grantees": [],
    },
    {
        "name": "v29_cordis.harness_event_append",
        "signature": "harness_event_append(bytea)",
        "revoke_public": True,
        "execute_grantees": ["v29_runtime"],
    },
    {
        "name": "v29_cordis.harness_attempt_fold",
        "signature": "harness_attempt_fold(uuid)",
        "revoke_public": True,
        "execute_grantees": ["v29_runtime"],
    },
)
_G5H_HARNESS_FUNCTION_HEADER_RE = re.compile(
    r"^CREATE\s+(OR\s+REPLACE\s+)?FUNCTION\s+(v29_cordis\.\w+)\s*\(([^)]*)\)\s*"
    r"RETURNS\s+(\w+)\s+LANGUAGE\s+(\w+)\s+(VOLATILE|STABLE|IMMUTABLE)(\s+SECURITY\s+DEFINER)?\s+"
    r"SET\s+search_path\s*=\s*(.*?)\s+AS\s+(\$[A-Za-z_0-9]*\$)",
    re.IGNORECASE,
)
_G5H_HARNESS_VOLATILITY_MAP = {
    "volatile": "volatile",
    "stable": "stable",
    "immutable": "immutable",
}
_G5H_HARNESS_PROVOLATILE_MAP = {
    "volatile": "v",
    "stable": "s",
    "immutable": "i",
}
_G5H_HARNESS_FUNCTION_CATALOG_SQL = (
    "SELECT pg_get_userbyid(p.proowner), p.prosecdef, p.provolatile, p.proconfig, "
    "p.prosrc, pg_get_function_identity_arguments(p.oid), pg_get_function_result(p.oid), "
    "l.lanname, "
    "CASE WHEN acl.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(acl.grantee) END, "
    "acl.privilege_type, acl.is_grantable, "
    "CASE WHEN acl.grantor IS NULL THEN NULL ELSE pg_get_userbyid(acl.grantor) END "
    "FROM pg_proc p JOIN pg_language l ON l.oid = p.prolang "
    "LEFT JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) AS acl ON TRUE "
    "WHERE p.oid = to_regprocedure(%s)"
)


def _g5h_harness_strict_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in result:
            raise MigrationConfigurationError("G5H harness manifest repeats a JSON key")
        result[key] = value
    return result


def _g5h_harness_reject_json_constant(token: str) -> Any:
    raise MigrationConfigurationError("G5H harness manifest contains a non-JSON constant")


def _g5h_harness_signature_types(signature: str) -> tuple[str, ...]:
    if not isinstance(signature, str) or "(" not in signature or not signature.endswith(")"):
        raise MigrationConfigurationError("G5H harness manifest function signature is malformed")
    args = signature[signature.find("(") + 1:-1]
    return tuple(part.strip().lower() for part in args.split(",") if part.strip())


def _g5h_harness_function_key(name: str, argument_types: tuple[str, ...]) -> tuple[str, tuple[str, ...]]:
    return (name.lower(), tuple(item.lower() for item in argument_types))


def _g5h_harness_expected_function_map() -> dict[tuple[str, tuple[str, ...]], dict[str, Any]]:
    return {
        _g5h_harness_function_key(entry["name"], _g5h_harness_signature_types(entry["signature"])): dict(entry)
        for entry in _G5H_HARNESS_EXPECTED_FUNCTIONS
    }


def _g5h_harness_expected_acl_map() -> dict[tuple[str, tuple[str, ...]], dict[str, Any]]:
    return {
        _g5h_harness_function_key(entry["name"], _g5h_harness_signature_types(entry["signature"])): dict(entry)
        for entry in _G5H_HARNESS_EXPECTED_ACL
    }


def _load_harness_guarded_manifest() -> dict[str, Any]:
    """Load the closed G5H H1 harness DDL manifest."""
    path = G5H_HARNESS_GUARDED_MANIFEST_PATH
    if not path.is_file() or path.is_symlink():
        raise MigrationConfigurationError("G5H harness DDL manifest is absent")
    try:
        manifest = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_g5h_harness_strict_json_object,
            parse_constant=_g5h_harness_reject_json_constant,
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise MigrationConfigurationError("G5H harness DDL manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or set(manifest) != _G5H_HARNESS_MANIFEST_KEYS:
        raise MigrationConfigurationError("G5H harness DDL manifest field set is unsupported")
    if manifest["schema"] != G5H_HARNESS_GUARDED_SCHEMA_ID:
        raise MigrationConfigurationError("G5H harness DDL manifest schema is unsupported")
    if type(manifest["version"]) is not int or manifest["version"] != G5H_HARNESS_GUARDED_STEP_VERSION:
        raise MigrationConfigurationError("G5H harness DDL manifest version is not 18")
    if manifest["step_name"] != G5H_HARNESS_GUARDED_STEP_NAME:
        raise MigrationConfigurationError("G5H harness DDL manifest step name is unsupported")
    depends_on = manifest["depends_on"]
    if (
        not isinstance(depends_on, list)
        or any(type(item) is not int for item in depends_on)
        or tuple(depends_on) != G5H_HARNESS_GUARDED_DEPENDS_ON
    ):
        raise MigrationConfigurationError("G5H harness DDL manifest depends_on is unsupported")
    if type(manifest["step_sha256"]) is not str or re.fullmatch(r"[0-9a-f]{64}", manifest["step_sha256"]) is None:
        raise MigrationConfigurationError("G5H harness DDL manifest step digest is malformed")
    if manifest["step_sha256"] != G5H_HARNESS_GUARDED_STEP_SHA256:
        raise MigrationConfigurationError("G5H harness DDL manifest step digest differs from the fixed pin")
    if type(manifest["step_bytes"]) is not int or manifest["step_bytes"] <= 0:
        raise MigrationConfigurationError("G5H harness DDL manifest byte count is malformed")
    if manifest["owner"] != G5H_HARNESS_GUARDED_OWNER:
        raise MigrationConfigurationError("G5H harness DDL manifest owner is not the cordis executor")
    if manifest["search_path"] != G5H_HARNESS_GUARDED_SEARCH_PATH:
        raise MigrationConfigurationError("G5H harness DDL manifest search_path is unsupported")

    predecessor = manifest["predecessor"]
    if not isinstance(predecessor, dict) or set(predecessor) != _G5H_HARNESS_PREDECESSOR_KEYS:
        raise MigrationConfigurationError("G5H harness DDL manifest predecessor shape is unsupported")
    for key in ("name", "signature", "owner", "language", "volatility", "search_path", "definition_sha256"):
        if type(predecessor[key]) is not str or not predecessor[key]:
            raise MigrationConfigurationError("G5H harness DDL manifest predecessor attribute is malformed")
    if type(predecessor["security_definer"]) is not bool:
        raise MigrationConfigurationError("G5H harness DDL manifest predecessor security flag is malformed")
    if re.fullmatch(r"[0-9a-f]{64}", predecessor["definition_sha256"]) is None:
        raise MigrationConfigurationError("G5H harness DDL manifest predecessor digest is malformed")
    if predecessor != _G5H_HARNESS_EXPECTED_PREDECESSOR:
        raise MigrationConfigurationError("G5H harness DDL manifest predecessor differs from the pinned contract")

    functions = manifest["functions"]
    if not isinstance(functions, list) or len(functions) != len(_G5H_HARNESS_EXPECTED_FUNCTIONS):
        raise MigrationConfigurationError("G5H harness DDL manifest function count is unsupported")
    function_map: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    for entry in functions:
        if not isinstance(entry, dict) or set(entry) != _G5H_HARNESS_FUNCTION_KEYS:
            raise MigrationConfigurationError("G5H harness DDL manifest function entry shape is unsupported")
        for key in ("name", "signature", "create", "returns", "language", "volatility", "search_path"):
            if type(entry[key]) is not str or not entry[key]:
                raise MigrationConfigurationError("G5H harness DDL manifest function attribute is malformed")
        if type(entry["security_definer"]) is not bool:
            raise MigrationConfigurationError("G5H harness DDL manifest function security flag is malformed")
        function_key = _g5h_harness_function_key(entry["name"], _g5h_harness_signature_types(entry["signature"]))
        if function_key in function_map:
            raise MigrationConfigurationError("G5H harness DDL manifest repeats a function")
        function_map[function_key] = dict(entry)
    if function_map != _g5h_harness_expected_function_map():
        raise MigrationConfigurationError("G5H harness DDL manifest functions differ from the pinned contract")

    replacements = manifest["replacements"]
    if not isinstance(replacements, list) or len(replacements) != len(_G5H_HARNESS_EXPECTED_REPLACEMENTS):
        raise MigrationConfigurationError("G5H harness DDL manifest replacement count is unsupported")
    replacement_map: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    for entry in replacements:
        if not isinstance(entry, dict) or set(entry) != _G5H_HARNESS_REPLACEMENT_KEYS:
            raise MigrationConfigurationError("G5H harness DDL manifest replacement shape is unsupported")
        if type(entry["name"]) is not str or type(entry["signature"]) is not str:
            raise MigrationConfigurationError("G5H harness DDL manifest replacement is malformed")
        replacement_key = _g5h_harness_function_key(
            entry["name"], _g5h_harness_signature_types(entry["signature"])
        )
        if replacement_key in replacement_map:
            raise MigrationConfigurationError("G5H harness DDL manifest repeats a replacement")
        replacement_map[replacement_key] = dict(entry)
    expected_replacements = {
        _g5h_harness_function_key(entry["name"], _g5h_harness_signature_types(entry["signature"])): dict(entry)
        for entry in _G5H_HARNESS_EXPECTED_REPLACEMENTS
    }
    if replacement_map != expected_replacements:
        raise MigrationConfigurationError("G5H harness DDL manifest replacements differ from the pinned contract")

    acl = manifest["acl"]
    if not isinstance(acl, list) or len(acl) != len(_G5H_HARNESS_EXPECTED_ACL):
        raise MigrationConfigurationError("G5H harness DDL manifest acl count is unsupported")
    acl_map: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    for entry in acl:
        if not isinstance(entry, dict) or set(entry) != _G5H_HARNESS_ACL_KEYS:
            raise MigrationConfigurationError("G5H harness DDL manifest acl entry shape is unsupported")
        if type(entry["name"]) is not str or type(entry["signature"]) is not str:
            raise MigrationConfigurationError("G5H harness DDL manifest acl entry is malformed")
        if type(entry["revoke_public"]) is not bool:
            raise MigrationConfigurationError("G5H harness DDL manifest acl revoke flag is malformed")
        grantees = entry["execute_grantees"]
        if (
            not isinstance(grantees, list)
            or any(type(grantee) is not str or re.fullmatch(r"v29_[a-z_][a-z0-9_]*", grantee) is None for grantee in grantees)
            or len(set(grantees)) != len(grantees)
        ):
            raise MigrationConfigurationError("G5H harness DDL manifest acl grantees are malformed")
        acl_key = _g5h_harness_function_key(entry["name"], _g5h_harness_signature_types(entry["signature"]))
        if acl_key in acl_map:
            raise MigrationConfigurationError("G5H harness DDL manifest repeats an acl entry")
        acl_map[acl_key] = dict(entry)
    if acl_map != _g5h_harness_expected_acl_map():
        raise MigrationConfigurationError("G5H harness DDL manifest acl differs from the pinned contract")

    for key, expected in (
        ("preserved_event_kinds", _G5H_HARNESS_PRESERVED_EVENT_KINDS),
        ("added_event_kinds", _G5H_HARNESS_ADDED_EVENT_KINDS),
        ("direct_table_writes_forbidden", _G5H_HARNESS_DIRECT_TABLE_WRITES_FORBIDDEN),
        ("forbidden_objects", _G5H_HARNESS_FORBIDDEN_OBJECTS),
    ):
        value = manifest[key]
        if not isinstance(value, list) or any(type(item) is not str for item in value):
            raise MigrationConfigurationError(f"G5H harness DDL manifest {key} is malformed")
        if tuple(value) != expected:
            raise MigrationConfigurationError(f"G5H harness DDL manifest {key} differs from the pinned contract")
    return manifest


def _g5h_harness_parse_function_statement(normalized: str) -> dict[str, Any]:
    match = _G5H_HARNESS_FUNCTION_HEADER_RE.match(normalized)
    if match is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function header is unsupported")
    or_replace, name, raw_args, returns, language, volatility, security, search_path, tag = match.groups()
    body = normalized[match.end():]
    if not body.endswith(tag):
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function body terminator is malformed")
    body = body[:-len(tag)]
    names: list[str] = []
    types: list[str] = []
    for part in raw_args.split(","):
        piece = part.strip()
        if not piece:
            continue
        tokens = piece.split()
        if len(tokens) < 2:
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness function argument is malformed")
        names.append(tokens[0])
        types.append(" ".join(tokens[1:]).lower())
    short = name.rsplit(".", 1)[-1].lower()
    return {
        "qualified_name": name.lower(),
        "short_name": short,
        "create": "create_or_replace" if or_replace else "create",
        "argument_names": names,
        "argument_types": types,
        "identity_arguments": ", ".join(f"{arg} {type_}" for arg, type_ in zip(names, types)),
        "signature": f"{short}({', '.join(types)})",
        "returns": returns.lower(),
        "language": language.lower(),
        "volatility": _G5H_HARNESS_VOLATILITY_MAP[volatility.lower()],
        "security_definer": bool(security),
        "search_path": ",".join(part.strip() for part in search_path.split(",")),
        "prosrc": body,
        "normalized": normalized,
    }


def _g5h_harness_validate_function_attributes(parsed: Mapping[str, Any], expected: Mapping[str, Any]) -> None:
    if parsed["create"] != expected["create"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function create form differs from the manifest")
    if parsed["returns"] != expected["returns"].lower():
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function return type differs from the manifest")
    if parsed["language"] != expected["language"].lower():
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function language differs from the manifest")
    if parsed["volatility"] != expected["volatility"].lower():
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function volatility differs from the manifest")
    if parsed["security_definer"] != expected["security_definer"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function security mode differs from the manifest")
    if parsed["search_path"] != expected["search_path"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function search_path differs from the manifest")
    if parsed["signature"] != expected["signature"].lower():
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function signature differs from the manifest")


def _g5h_harness_validate_event_kind_inventory(body: str, manifest: Mapping[str, Any]) -> None:
    preserved = tuple(manifest["preserved_event_kinds"])
    added = tuple(manifest["added_event_kinds"])
    legacy = re.findall(r"WHEN\s+p_kind='([^']+)'", body, re.IGNORECASE)
    if len(legacy) != len(preserved) or sorted(legacy) != sorted(preserved):
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step legacy event-kind branches differ from the manifest")
    added_lists = re.findall(r"WHEN\s+p_kind\s+IN\s*\(([^)]*)\)", body, re.IGNORECASE)
    if len(added_lists) != 1:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step must add exactly one closed Harness event-kind branch")
    observed_added = re.findall(r"'([^']+)'", added_lists[0])
    if len(observed_added) != len(added) or sorted(observed_added) != sorted(added):
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step added event kinds differ from the manifest")
    if len(re.findall(r"WHEN\s+p_kind\b", body, re.IGNORECASE)) != len(preserved) + 1:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step has an unexpected event-kind branch")
    if re.search(
        r"WHEN\s+p_kind='receipt'\s+THEN\s+jsonb_typeof\(p_payload\)='object'",
        body,
        re.IGNORECASE,
    ) is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step does not preserve the receipt branch")
    if re.search(r"ELSE\s+false\s+END,false\)", body, re.IGNORECASE) is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step does not preserve ELSE false")
    branch_start = body.find("WHEN p_kind IN")
    branch_end = body.find("ELSE false END", branch_start)
    if branch_start < 0 or branch_end < 0:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step Harness branch is missing")
    if "v29_cordis.exact_keys(p_payload," not in body[branch_start:branch_end]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step does not use exact_keys for Harness payloads")


def _g5h_harness_validate_function_body(
    function_key: tuple[str, tuple[str, ...]],
    body: str,
    manifest: Mapping[str, Any],
) -> None:
    stripped = _strip_sql_comments(body)
    if re.search(r"\b(?:DELETE|TRUNCATE|CREATE|ALTER|DROP|GRANT|REVOKE|EXECUTE|COPY)\b", stripped, re.IGNORECASE):
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function body contains forbidden DDL or DML")
    validator_key = _g5h_harness_function_key("v29_cordis.event_payload_valid", ("text", "jsonb"))
    append_key = _g5h_harness_function_key("v29_cordis.harness_event_append", ("bytea",))
    fold_key = _g5h_harness_function_key("v29_cordis.harness_attempt_fold", ("uuid",))
    if function_key == validator_key:
        if re.search(r"\b(?:INSERT|UPDATE)\b", stripped, re.IGNORECASE):
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness validator body contains DML")
        allowed_tables = frozenset()
    elif function_key == fold_key:
        if re.search(r"\b(?:INSERT|UPDATE)\b", stripped, re.IGNORECASE):
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness fold body contains DML")
        allowed_tables = frozenset({"v29_cordis.events"})
    elif function_key == append_key:
        insert_targets = re.findall(r"\bINSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_.]*)", stripped, re.IGNORECASE)
        update_targets = re.findall(r"\bUPDATE\s+([A-Za-z_][A-Za-z0-9_.]*)", stripped, re.IGNORECASE)
        if any(target.lower() != "v29_cordis.events" for target in insert_targets):
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness append writes an undeclared table")
        if any(target.lower() != "v29_cordis.event_allocator" for target in update_targets):
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness append updates an undeclared table")
        if len(re.findall(r"\bINSERT\b", stripped, re.IGNORECASE)) != len(insert_targets):
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness append has an unsupported INSERT form")
        update_tokens = re.findall(r"\bUPDATE\b", stripped, re.IGNORECASE)
        row_lock_updates = re.findall(r"\bFOR\s+(?:NO\s+KEY\s+)?UPDATE\b", stripped, re.IGNORECASE)
        if len(update_tokens) - len(row_lock_updates) != len(update_targets):
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness append has an unsupported UPDATE form")
        allowed_tables = frozenset({
            "v29_cordis.events",
            "v29_cordis.event_allocator",
            "v29_cordis.effects",
            "v29_cordis.runs",
        })
    else:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function is not on the allowlist")
    for table in manifest["direct_table_writes_forbidden"]:
        if table.lower() in stripped.lower() and table.lower() not in allowed_tables:
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness function references a forbidden table")


def _validate_harness_guarded_step(step: ExecutableStep) -> None:
    """Admit step 18 only through the closed G5H H1 harness manifest."""
    manifest = _load_harness_guarded_manifest()
    if step.version != manifest["version"] or step.name != manifest["step_name"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step identity does not match the manifest")
    if type(step.buffer) is not str or type(step.digest) is not str:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step buffer or digest is malformed")
    actual = _sha256_text(step.buffer)
    if step.digest != actual:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step digest does not cover its exact buffer")
    if actual != manifest["step_sha256"] or actual != G5H_HARNESS_GUARDED_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step bytes differ from the fixed pin")
    if len(step.buffer.encode("utf-8")) != manifest["step_bytes"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step byte count differs from the manifest")
    normalized_buffer = _normalize_sql(step.buffer)
    if re.search(r"\bINSERT\s+INTO\s+v29_migrations\.schema_migrations\b", normalized_buffer, re.IGNORECASE):
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step writes its own version marker")
    expected_functions = _g5h_harness_expected_function_map()
    expected_acl = _g5h_harness_expected_acl_map()
    expected_replacements = {
        _g5h_harness_function_key(entry["name"], _g5h_harness_signature_types(entry["signature"])): entry
        for entry in _G5H_HARNESS_EXPECTED_REPLACEMENTS
    }
    observed_functions: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    function_owners: dict[tuple[str, tuple[str, ...]], str] = {}
    function_revokes: set[tuple[str, tuple[str, ...]]] = set()
    function_grants: dict[tuple[str, tuple[str, ...]], set[str]] = {}
    comments: set[tuple[str, tuple[str, ...]]] = set()

    for statement in _split_sql_statements(step.buffer):
        normalized = _normalize_sql(statement)
        if not normalized:
            continue
        upper = normalized.upper()
        if upper.startswith(("CREATE FUNCTION ", "CREATE OR REPLACE FUNCTION ")):
            parsed = _g5h_harness_parse_function_statement(normalized)
            function_key = _g5h_harness_function_key(parsed["qualified_name"], tuple(parsed["argument_types"]))
            if function_key in observed_functions:
                raise MigrationApplyError("guard_artifact_invalid", "guarded harness step repeats a function")
            observed_functions[function_key] = parsed
        elif upper.startswith("ALTER FUNCTION "):
            match = re.match(
                r"(?i)ALTER\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+OWNER\s+TO\s+([A-Za-z_][A-Za-z_0-9]*)$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded harness step has an unsupported ALTER FUNCTION")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            function_key = _g5h_harness_function_key(match.group(1), types)
            if function_key in function_owners:
                raise MigrationApplyError("guard_artifact_invalid", "guarded harness step repeats a function owner")
            function_owners[function_key] = match.group(3)
        elif upper.startswith("REVOKE ALL ON FUNCTION "):
            match = re.match(
                r"(?i)REVOKE\s+ALL\s+ON\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+FROM\s+PUBLIC$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded harness step has an unsupported function revoke")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            function_key = _g5h_harness_function_key(match.group(1), types)
            if function_key in function_revokes:
                raise MigrationApplyError("guard_artifact_invalid", "guarded harness step repeats a function revoke")
            function_revokes.add(function_key)
        elif upper.startswith("GRANT EXECUTE ON FUNCTION "):
            match = re.match(
                r"(?i)GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+TO\s+([A-Za-z_][A-Za-z_0-9]*)$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded harness step has an unsupported function grant")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            function_key = _g5h_harness_function_key(match.group(1), types)
            function_grants.setdefault(function_key, set()).add(match.group(3))
        elif upper.startswith("COMMENT ON FUNCTION "):
            match = re.match(
                r"(?i)COMMENT\s+ON\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+IS\s+'[^']*'$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded harness step has an unsupported function comment")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            comments.add(_g5h_harness_function_key(match.group(1), types))
        elif upper.startswith(("GRANT ", "REVOKE ")):
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness step has an unexpected grant or revoke")
        elif upper.startswith((
            "CREATE TABLE ", "CREATE TRIGGER ", "CREATE OR REPLACE TRIGGER ",
            "CREATE INDEX ", "CREATE UNIQUE INDEX ", "CREATE SCHEMA ", "CREATE ROLE ",
            "CREATE SEQUENCE ", "CREATE TYPE ", "ALTER TABLE ", "ALTER DEFAULT PRIVILEGES ",
            "DROP ", "TRUNCATE ", "INSERT ", "UPDATE ", "DELETE ",
        )):
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness step contains a forbidden or undeclared object statement")
        else:
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness step contains an unexpected statement")

    if set(observed_functions) != set(expected_functions):
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function set differs from the manifest")
    if not set(expected_replacements).issubset(set(observed_functions)):
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step is missing its replacement function")
    validator_key = _g5h_harness_function_key("v29_cordis.event_payload_valid", ("text", "jsonb"))
    append_key = _g5h_harness_function_key("v29_cordis.harness_event_append", ("bytea",))
    fold_key = _g5h_harness_function_key("v29_cordis.harness_attempt_fold", ("uuid",))
    for function_key, parsed in observed_functions.items():
        _g5h_harness_validate_function_attributes(parsed, expected_functions[function_key])
        if function_key == validator_key:
            _g5h_harness_validate_event_kind_inventory(parsed["prosrc"], manifest)
        _g5h_harness_validate_function_body(function_key, parsed["prosrc"], manifest)

    validator_body = _strip_sql_comments(observed_functions[validator_key]["prosrc"])
    append_body = _strip_sql_comments(observed_functions[append_key]["prosrc"])
    fold_body = _strip_sql_comments(observed_functions[fold_key]["prosrc"])
    advisory_tokens = re.findall(r"\bpg_advisory\w*", _strip_sql_comments(normalized_buffer), re.IGNORECASE)
    validator_advisories = re.findall(r"\bpg_advisory\w*", validator_body, re.IGNORECASE)
    append_advisories = re.findall(r"\bpg_advisory\w*", append_body, re.IGNORECASE)
    fold_advisories = re.findall(r"\bpg_advisory\w*", fold_body, re.IGNORECASE)
    if len(advisory_tokens) != 1 or len(append_advisories) != 1 or validator_advisories or fold_advisories:
        raise MigrationApplyError(
            "guard_artifact_invalid",
            "guarded harness step may take exactly one advisory lock and only inside harness_event_append",
        )
    if append_advisories[0].lower() != "pg_advisory_xact_lock":
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step advisory lock kind is unsupported")
    advisory_match = re.search(
        r"\bpg_advisory_xact_lock\s*\(\s*24\s*,\s*1\s*\)", append_body, re.IGNORECASE
    )
    if advisory_match is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step advisory lock key is unsupported")
    first_lock_position: int | None = None
    for lock_pattern in (
        r"\bFOR\s+NO\s+KEY\s+UPDATE\b",
        r"\bFOR\s+UPDATE\b",
        r"\bFOR\s+KEY\s+SHARE\b",
        r"\bFOR\s+SHARE\b",
        r"\bUPDATE\s+v29_cordis\.",
    ):
        lock_match = re.search(lock_pattern, append_body, re.IGNORECASE)
        if lock_match is not None and (first_lock_position is None or lock_match.start() < first_lock_position):
            first_lock_position = lock_match.start()
    if first_lock_position is not None and advisory_match.start() > first_lock_position:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step takes its advisory lock after a row lock")
    if set(function_owners) != set(expected_functions):
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function owner set differs from the manifest")
    if any(owner != manifest["owner"] for owner in function_owners.values()):
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function owner differs from the manifest")
    if function_revokes != set(expected_acl):
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function PUBLIC revoke set differs from the manifest")
    if set(function_grants) - set(expected_acl):
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step grants an undeclared function")
    for function_key, entry in expected_acl.items():
        if not entry["revoke_public"]:
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness manifest does not revoke PUBLIC")
        if function_grants.get(function_key, set()) != set(entry["execute_grantees"]):
            raise MigrationApplyError("guard_artifact_invalid", "guarded harness function execute grants differ from the manifest")
    if comments - set(expected_functions):
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step comments on an undeclared function")
    objects = _object_names(step)
    if objects["schemas"] or objects["roles"] or objects["tables"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step declares an undeclared schema, role or table")
    observed_inventory = sorted(_scan_guarded_step_functions(step.buffer))
    declared_inventory = sorted(
        (entry["name"].lower(), entry["signature"].lower()) for entry in manifest["functions"]
    )
    if observed_inventory != declared_inventory:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function inventory differs from the manifest")


def _g5h_harness_catalog_row(cursor) -> dict[str, Any] | None:
    cursor.execute(_G5H_HARNESS_FUNCTION_CATALOG_SQL, ("v29_cordis.event_payload_valid(text,jsonb)",))
    rows = cursor.fetchall()
    if not rows:
        return None
    header = rows[0]
    acl_entries: list[tuple[str, str, bool, str | None]] = []
    for row in rows:
        if row[8] is None:
            continue
        acl_entries.append((
            str(row[8]),
            str(row[9]),
            bool(row[10]),
            None if row[11] is None else str(row[11]),
        ))
    return {
        "owner": str(header[0]),
        "security_definer": bool(header[1]),
        "provolatile": str(header[2]),
        "proconfig": [str(item) for item in (header[3] or [])],
        "prosrc": str(header[4] or ""),
        "identity_arguments": str(header[5]),
        "returns": str(header[6]).lower(),
        "language": str(header[7]),
        "acl": acl_entries,
    }


def _g5h_harness_normalize_search_path(value: str) -> str:
    return ",".join(part.strip() for part in str(value).split(","))


def _g5h_harness_function_matches_catalog(catalog: Mapping[str, Any], spec: Mapping[str, Any]) -> bool:
    if catalog["owner"] != spec["owner"]:
        return False
    if catalog["security_definer"] is not bool(spec["security_definer"]):
        return False
    if catalog["provolatile"] != _G5H_HARNESS_PROVOLATILE_MAP[spec["volatility"]]:
        return False
    if catalog["language"] != spec["language"]:
        return False
    expected_config = "search_path=" + _g5h_harness_normalize_search_path(spec["search_path"])
    observed_config = [_g5h_harness_normalize_search_path(item) for item in catalog["proconfig"]]
    if observed_config != [expected_config]:
        return False
    if catalog["identity_arguments"] != spec["identity_arguments"]:
        return False
    if catalog["returns"] != spec["returns"].lower():
        return False
    if _sha256_text(catalog["prosrc"]) != spec["definition_sha256"]:
        return False
    for grantee, privilege, grantable, grantor in catalog["acl"]:
        if privilege != "EXECUTE" or grantable:
            return False
        if grantee == "PUBLIC":
            return False
        if grantor is not None and grantor != spec["owner"]:
            return False
        if grantee != spec["owner"]:
            return False
    return True


def _g5h_harness_predecessor_spec(manifest: Mapping[str, Any]) -> dict[str, Any]:
    predecessor = manifest["predecessor"]
    return {
        "name": predecessor["name"],
        "signature": predecessor["signature"],
        "identity_arguments": "p_kind text, p_payload jsonb",
        "owner": predecessor["owner"],
        "language": predecessor["language"],
        "volatility": predecessor["volatility"],
        "security_definer": predecessor["security_definer"],
        "search_path": predecessor["search_path"],
        "returns": "boolean",
        "definition_sha256": predecessor["definition_sha256"],
    }


def _g5h_harness_replacement_spec(step: ExecutableStep) -> dict[str, Any]:
    manifest = _load_harness_guarded_manifest()
    expected_replacements = {
        _g5h_harness_function_key(entry["name"], _g5h_harness_signature_types(entry["signature"])): entry
        for entry in _G5H_HARNESS_EXPECTED_REPLACEMENTS
    }
    parsed_replacements: list[tuple[tuple[str, tuple[str, ...]], dict[str, Any]]] = []
    for statement in _split_sql_statements(step.buffer):
        normalized = _normalize_sql(statement)
        if not normalized:
            continue
        if normalized.upper().startswith(("CREATE FUNCTION ", "CREATE OR REPLACE FUNCTION ")):
            parsed = _g5h_harness_parse_function_statement(normalized)
            function_key = _g5h_harness_function_key(parsed["qualified_name"], tuple(parsed["argument_types"]))
            if function_key in expected_replacements:
                parsed_replacements.append((function_key, parsed))
    if len(parsed_replacements) != 1:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness step must declare exactly one replacement function")
    function_key, parsed = parsed_replacements[0]
    expected = _g5h_harness_expected_function_map().get(function_key)
    if expected is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded harness function is not on the replacement allowlist")
    _g5h_harness_validate_function_attributes(parsed, expected)
    return {
        "name": parsed["qualified_name"],
        "signature": parsed["signature"],
        "identity_arguments": parsed["identity_arguments"],
        "owner": manifest["owner"],
        "language": parsed["language"],
        "volatility": parsed["volatility"],
        "security_definer": parsed["security_definer"],
        "search_path": parsed["search_path"],
        "returns": parsed["returns"],
        "definition_sha256": _sha256_text(parsed["prosrc"]),
    }


def _validate_harness_predecessor(cursor, step: ExecutableStep) -> None:
    """Before applying step 18, the replaced validator must still be the frozen step-7 definition."""
    manifest = _load_harness_guarded_manifest()
    predecessor = _g5h_harness_predecessor_spec(manifest)
    replacement = _g5h_harness_replacement_spec(step)
    catalog = _g5h_harness_catalog_row(cursor)
    if catalog is None:
        raise MigrationApplyError(
            "missing_dependency",
            "step 18 requires the step-7 event_payload_valid predecessor function",
        )
    if _g5h_harness_function_matches_catalog(catalog, predecessor):
        return
    if _g5h_harness_function_matches_catalog(catalog, replacement):
        raise MigrationApplyError(
            "object_without_marker",
            "step 18 replacement function is already present without its ledger marker",
        )
    raise MigrationApplyError(
        "guard_artifact_invalid",
        "step 18 predecessor event_payload_valid differs from the frozen definition or ACL",
    )


def _validate_harness_marked_catalog(cursor, step: ExecutableStep) -> None:
    """Re-verify the replaced validator from the live catalog when 18 is marked."""
    replacement = _g5h_harness_replacement_spec(step)
    catalog = _g5h_harness_catalog_row(cursor)
    if catalog is None:
        raise MigrationApplyError("object_missing", "marked step 18 event_payload_valid is absent")
    if not _g5h_harness_function_matches_catalog(catalog, replacement):
        raise MigrationApplyError(
            "guard_artifact_invalid",
            "marked step 18 event_payload_valid differs from the guarded step",
        )


G5H_EPISODE_GUARDED_SCHEMA_ID = "v29-g5h-episode-ddl-manifest-v1"
G5H_EPISODE_GUARDED_STEP_VERSION = 19
G5H_EPISODE_GUARDED_STEP_NAME = "0019_cordis_episode_snapshots"
G5H_EPISODE_GUARDED_OWNER = "v29_cordis_executor"
G5H_EPISODE_GUARDED_DEPENDS_ON = (7, 13, 18)
G5H_EPISODE_GUARDED_SEARCH_PATH = "pg_catalog,v29_cordis,pg_temp"
G5H_EPISODE_GUARDED_STEP_SHA256 = "7e62d003883d8e48193d7e3102fc9181b8273f44ffbd895b2e7041e32df6ef7b"
_G5H_EPISODE_MANIFEST_KEYS = frozenset({
    "schema", "version", "step_name", "depends_on", "step_sha256", "step_bytes",
    "owner", "search_path", "tables", "functions", "acl", "request", "response",
    "forbidden_objects",
})
_G5H_EPISODE_TABLE_KEYS = frozenset({"name", "columns", "constraints"})
_G5H_EPISODE_FUNCTION_KEYS = frozenset({
    "name", "signature", "create", "returns", "language", "volatility",
    "security_definer", "search_path",
})
_G5H_EPISODE_ACL_KEYS = frozenset({"name", "signature", "revoke_public", "execute_grantees"})
_G5H_EPISODE_TABLE_NAME = "v29_cordis.episode_snapshots"
_G5H_EPISODE_EXPECTED_TABLE = {
    "name": _G5H_EPISODE_TABLE_NAME,
    "columns": (
        "episode_id", "fiber_id", "episode_epoch", "snapshot_binding_digest",
        "revision", "state_bytes", "state_digest", "updated_at",
    ),
    "constraints": (
        "episode_snapshots_pkey",
        "episode_snapshots_episode_fk",
        "episode_snapshots_episode_fiber_fk",
        "episode_snapshots_episode_epoch_fk",
        "episode_snapshots_episode_epoch_nonnegative",
        "episode_snapshots_binding_digest_sha256_hex",
        "episode_snapshots_revision_nonnegative",
        "episode_snapshots_state_bytes_limit",
        "episode_snapshots_state_digest_sha256_hex",
        "episode_snapshots_state_digest_matches_bytes",
    ),
}
_G5H_EPISODE_EXPECTED_FUNCTIONS = (
    {
        "name": "v29_cordis.harness_episode_snapshot_cas",
        "signature": "harness_episode_snapshot_cas(bytea)",
        "create": "create",
        "returns": "bytea",
        "language": "plpgsql",
        "volatility": "volatile",
        "security_definer": True,
        "search_path": G5H_EPISODE_GUARDED_SEARCH_PATH,
    },
)
_G5H_EPISODE_EXPECTED_ACL = (
    {
        "name": "v29_cordis.harness_episode_snapshot_cas",
        "signature": "harness_episode_snapshot_cas(bytea)",
        "revoke_public": True,
        "execute_grantees": ["v29_runtime"],
    },
)
_G5H_EPISODE_EXPECTED_REQUEST = {
    "operations": ("compare_and_set", "read"),
    "compare_and_set_keys": (
        "v", "operation", "episode_id", "fiber_id", "episode_epoch",
        "snapshot_binding_digest", "expected_revision", "state_bytes", "state_digest",
    ),
    "read_keys": ("v", "operation", "episode_id"),
}
_G5H_EPISODE_EXPECTED_RESPONSE = {
    "dispositions": ("ok", "conflict", "refused", "not_found"),
    "keys": ("v", "disposition", "revision", "state_digest", "reason"),
}
_G5H_EPISODE_EXPECTED_FORBIDDEN = (
    "trigger", "index", "schema", "role", "sequence", "type", "drop", "truncate",
)
_G5H_EPISODE_FUNCTION_CATALOG_SQL = (
    "SELECT pg_get_userbyid(p.proowner), p.prosecdef, p.provolatile, p.proconfig, "
    "pg_get_function_identity_arguments(p.oid), pg_get_function_result(p.oid), l.lanname, "
    "CASE WHEN acl.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(acl.grantee) END, "
    "acl.privilege_type, acl.is_grantable, "
    "CASE WHEN acl.grantor IS NULL THEN NULL ELSE pg_get_userbyid(acl.grantor) END "
    "FROM pg_proc p JOIN pg_language l ON l.oid = p.prolang "
    "LEFT JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) AS acl ON TRUE "
    "WHERE p.oid = to_regprocedure(%s)"
)


def _g5h_episode_strict_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in result:
            raise MigrationConfigurationError("G5H episode manifest repeats a JSON key")
        result[key] = value
    return result


def _g5h_episode_reject_json_constant(token: str) -> Any:
    raise MigrationConfigurationError("G5H episode manifest contains a non-JSON constant")


def _g5h_episode_signature_types(signature: str) -> tuple[str, ...]:
    if not isinstance(signature, str) or "(" not in signature or not signature.endswith(")"):
        raise MigrationConfigurationError("G5H episode manifest function signature is malformed")
    args = signature[signature.find("(") + 1:-1]
    return tuple(part.strip().lower() for part in args.split(",") if part.strip())


def _g5h_episode_function_key(name: str, argument_types: tuple[str, ...]) -> tuple[str, tuple[str, ...]]:
    return (name.lower(), tuple(item.lower() for item in argument_types))


def _g5h_episode_expected_function_map() -> dict[tuple[str, tuple[str, ...]], dict[str, Any]]:
    return {
        _g5h_episode_function_key(entry["name"], _g5h_episode_signature_types(entry["signature"])): dict(entry)
        for entry in _G5H_EPISODE_EXPECTED_FUNCTIONS
    }


def _g5h_episode_expected_acl_map() -> dict[tuple[str, tuple[str, ...]], dict[str, Any]]:
    return {
        _g5h_episode_function_key(entry["name"], _g5h_episode_signature_types(entry["signature"])): dict(entry)
        for entry in _G5H_EPISODE_EXPECTED_ACL
    }


def _load_episode_guarded_manifest() -> dict[str, Any]:
    """Load the closed G5H H3-01 episode DDL manifest."""
    path = G5H_EPISODE_GUARDED_MANIFEST_PATH
    if not path.is_file() or path.is_symlink():
        raise MigrationConfigurationError("G5H episode DDL manifest is absent")
    try:
        manifest = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_g5h_episode_strict_json_object,
            parse_constant=_g5h_episode_reject_json_constant,
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise MigrationConfigurationError("G5H episode DDL manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or set(manifest) != _G5H_EPISODE_MANIFEST_KEYS:
        raise MigrationConfigurationError("G5H episode DDL manifest field set is unsupported")
    if manifest["schema"] != G5H_EPISODE_GUARDED_SCHEMA_ID:
        raise MigrationConfigurationError("G5H episode DDL manifest schema is unsupported")
    if type(manifest["version"]) is not int or manifest["version"] != G5H_EPISODE_GUARDED_STEP_VERSION:
        raise MigrationConfigurationError("G5H episode DDL manifest version is not 19")
    if manifest["step_name"] != G5H_EPISODE_GUARDED_STEP_NAME:
        raise MigrationConfigurationError("G5H episode DDL manifest step name is unsupported")
    depends_on = manifest["depends_on"]
    if (
        not isinstance(depends_on, list)
        or any(type(item) is not int for item in depends_on)
        or tuple(depends_on) != G5H_EPISODE_GUARDED_DEPENDS_ON
    ):
        raise MigrationConfigurationError("G5H episode DDL manifest depends_on is unsupported")
    if type(manifest["step_sha256"]) is not str or re.fullmatch(r"[0-9a-f]{64}", manifest["step_sha256"]) is None:
        raise MigrationConfigurationError("G5H episode DDL manifest step digest is malformed")
    if manifest["step_sha256"] != G5H_EPISODE_GUARDED_STEP_SHA256:
        raise MigrationConfigurationError("G5H episode DDL manifest step digest differs from the fixed pin")
    if type(manifest["step_bytes"]) is not int or manifest["step_bytes"] <= 0:
        raise MigrationConfigurationError("G5H episode DDL manifest byte count is malformed")
    if manifest["owner"] != G5H_EPISODE_GUARDED_OWNER:
        raise MigrationConfigurationError("G5H episode DDL manifest owner is not the cordis executor")
    if manifest["search_path"] != G5H_EPISODE_GUARDED_SEARCH_PATH:
        raise MigrationConfigurationError("G5H episode DDL manifest search_path is unsupported")

    tables = manifest["tables"]
    if not isinstance(tables, list) or len(tables) != 1:
        raise MigrationConfigurationError("G5H episode DDL manifest table count is unsupported")
    table = tables[0]
    if not isinstance(table, dict) or set(table) != _G5H_EPISODE_TABLE_KEYS:
        raise MigrationConfigurationError("G5H episode DDL manifest table entry shape is unsupported")
    if table["name"] != _G5H_EPISODE_EXPECTED_TABLE["name"]:
        raise MigrationConfigurationError("G5H episode DDL manifest table name is unsupported")
    if not isinstance(table["columns"], list) or any(type(item) is not str for item in table["columns"]):
        raise MigrationConfigurationError("G5H episode DDL manifest table columns are malformed")
    if tuple(table["columns"]) != _G5H_EPISODE_EXPECTED_TABLE["columns"]:
        raise MigrationConfigurationError("G5H episode DDL manifest table columns differ from the pinned contract")
    if not isinstance(table["constraints"], list) or any(type(item) is not str for item in table["constraints"]):
        raise MigrationConfigurationError("G5H episode DDL manifest table constraints are malformed")
    if tuple(table["constraints"]) != _G5H_EPISODE_EXPECTED_TABLE["constraints"]:
        raise MigrationConfigurationError("G5H episode DDL manifest table constraints differ from the pinned contract")

    functions = manifest["functions"]
    if not isinstance(functions, list) or len(functions) != len(_G5H_EPISODE_EXPECTED_FUNCTIONS):
        raise MigrationConfigurationError("G5H episode DDL manifest function count is unsupported")
    function_map: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    for entry in functions:
        if not isinstance(entry, dict) or set(entry) != _G5H_EPISODE_FUNCTION_KEYS:
            raise MigrationConfigurationError("G5H episode DDL manifest function entry shape is unsupported")
        for key in ("name", "signature", "create", "returns", "language", "volatility", "search_path"):
            if type(entry[key]) is not str or not entry[key]:
                raise MigrationConfigurationError("G5H episode DDL manifest function attribute is malformed")
        if type(entry["security_definer"]) is not bool:
            raise MigrationConfigurationError("G5H episode DDL manifest function security flag is malformed")
        function_key = _g5h_episode_function_key(entry["name"], _g5h_episode_signature_types(entry["signature"]))
        if function_key in function_map:
            raise MigrationConfigurationError("G5H episode DDL manifest repeats a function")
        function_map[function_key] = dict(entry)
    if function_map != _g5h_episode_expected_function_map():
        raise MigrationConfigurationError("G5H episode DDL manifest functions differ from the pinned contract")

    acl = manifest["acl"]
    if not isinstance(acl, list) or len(acl) != len(_G5H_EPISODE_EXPECTED_ACL):
        raise MigrationConfigurationError("G5H episode DDL manifest acl count is unsupported")
    acl_map: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    for entry in acl:
        if not isinstance(entry, dict) or set(entry) != _G5H_EPISODE_ACL_KEYS:
            raise MigrationConfigurationError("G5H episode DDL manifest acl entry shape is unsupported")
        if type(entry["name"]) is not str or type(entry["signature"]) is not str:
            raise MigrationConfigurationError("G5H episode DDL manifest acl entry is malformed")
        if type(entry["revoke_public"]) is not bool:
            raise MigrationConfigurationError("G5H episode DDL manifest acl revoke flag is malformed")
        grantees = entry["execute_grantees"]
        if (
            not isinstance(grantees, list)
            or any(type(grantee) is not str or re.fullmatch(r"v29_[a-z_][a-z0-9_]*", grantee) is None for grantee in grantees)
            or len(set(grantees)) != len(grantees)
        ):
            raise MigrationConfigurationError("G5H episode DDL manifest acl grantees are malformed")
        acl_key = _g5h_episode_function_key(entry["name"], _g5h_episode_signature_types(entry["signature"]))
        if acl_key in acl_map:
            raise MigrationConfigurationError("G5H episode DDL manifest repeats an acl entry")
        acl_map[acl_key] = dict(entry)
    if acl_map != _g5h_episode_expected_acl_map():
        raise MigrationConfigurationError("G5H episode DDL manifest acl differs from the pinned contract")

    for key, expected in (("request", _G5H_EPISODE_EXPECTED_REQUEST), ("response", _G5H_EPISODE_EXPECTED_RESPONSE)):
        value = manifest[key]
        if not isinstance(value, dict) or set(value) != set(expected):
            raise MigrationConfigurationError(f"G5H episode DDL manifest {key} shape is unsupported")
        for field, expected_value in expected.items():
            observed = value[field]
            if not isinstance(observed, list) or any(type(item) is not str for item in observed):
                raise MigrationConfigurationError(f"G5H episode DDL manifest {key}.{field} is malformed")
            if tuple(observed) != expected_value:
                raise MigrationConfigurationError(f"G5H episode DDL manifest {key}.{field} differs from the pinned contract")

    forbidden = manifest["forbidden_objects"]
    if not isinstance(forbidden, list) or any(type(item) is not str for item in forbidden):
        raise MigrationConfigurationError("G5H episode DDL manifest forbidden_objects is malformed")
    if tuple(forbidden) != _G5H_EPISODE_EXPECTED_FORBIDDEN:
        raise MigrationConfigurationError("G5H episode DDL manifest forbidden_objects differs from the pinned contract")
    return manifest


def _g5h_episode_validate_function_attributes(parsed: Mapping[str, Any], expected: Mapping[str, Any]) -> None:
    if parsed["create"] != expected["create"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function create form differs from the manifest")
    if parsed["returns"] != expected["returns"].lower():
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function return type differs from the manifest")
    if parsed["language"] != expected["language"].lower():
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function language differs from the manifest")
    if parsed["volatility"] != expected["volatility"].lower():
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function volatility differs from the manifest")
    if parsed["security_definer"] != expected["security_definer"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function security mode differs from the manifest")
    if parsed["search_path"] != expected["search_path"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function search_path differs from the manifest")
    if parsed["signature"] != expected["signature"].lower():
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function signature differs from the manifest")


def _g5h_episode_validate_function_body(function_key: tuple[str, tuple[str, ...]], body: str) -> None:
    stripped = _strip_sql_comments(body)
    if re.search(r"\b(?:DELETE|TRUNCATE|CREATE|ALTER|DROP|GRANT|REVOKE|EXECUTE|COPY|MERGE)\b", stripped, re.IGNORECASE):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function body contains forbidden DDL or DML")
    insert_targets = re.findall(r"\bINSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_.]*)", stripped, re.IGNORECASE)
    update_targets = re.findall(r"\bUPDATE\s+([A-Za-z_][A-Za-z0-9_.]*)", stripped, re.IGNORECASE)
    if any(target.lower() != _G5H_EPISODE_TABLE_NAME for target in insert_targets):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function writes an undeclared table")
    if any(target.lower() != _G5H_EPISODE_TABLE_NAME for target in update_targets):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function updates an undeclared table")
    if len(re.findall(r"\bINSERT\b", stripped, re.IGNORECASE)) != len(insert_targets):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function has an unsupported INSERT form")
    update_tokens = re.findall(r"\bUPDATE\b", stripped, re.IGNORECASE)
    row_lock_updates = re.findall(r"\bFOR\s+(?:NO\s+KEY\s+)?UPDATE\b", stripped, re.IGNORECASE)
    if len(update_tokens) - len(row_lock_updates) != len(update_targets):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function has an unsupported UPDATE form")
    if not re.search(r"\bFOR\s+UPDATE\b", stripped, re.IGNORECASE):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function lacks its row lock")
    if re.search(r"\bpg_advisory\w*", stripped, re.IGNORECASE):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function takes an advisory lock")
    allowed_relations = frozenset({
        "v29_cordis.episodes",
        _G5H_EPISODE_TABLE_NAME,
    })
    for relation in re.findall(r"\bv29_cordis\.([A-Za-z_][A-Za-z0-9_]*)", stripped):
        name = "v29_cordis." + relation.lower()
        if name in allowed_relations:
            continue
        if name in {
            "v29_cordis.respond", "v29_cordis.canonical_json", "v29_cordis.exact_keys",
            "v29_cordis.json_text", "v29_cordis.json_uuid", "v29_cordis.json_int",
            "v29_cordis.json_hex64",
        }:
            continue
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function references an undeclared object")
    if "v29.harness.state.v1" not in stripped:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function does not bind the state digest domain")
    if "revision" not in stripped or "state_bytes" not in stripped or "state_digest" not in stripped:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function does not bind revision/digest/bytes")


def _validate_episode_guarded_step(step: ExecutableStep) -> None:
    """Admit step 19 only through the closed G5H H3-01 episode manifest."""
    manifest = _load_episode_guarded_manifest()
    if step.version != manifest["version"] or step.name != manifest["step_name"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode step identity does not match the manifest")
    if type(step.buffer) is not str or type(step.digest) is not str:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode step buffer or digest is malformed")
    actual = _sha256_text(step.buffer)
    if step.digest != actual:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode step digest does not cover its exact buffer")
    if actual != manifest["step_sha256"] or actual != G5H_EPISODE_GUARDED_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode step bytes differ from the fixed pin")
    if len(step.buffer.encode("utf-8")) != manifest["step_bytes"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode step byte count differs from the manifest")
    normalized_buffer = _normalize_sql(step.buffer)
    if re.search(r"\bINSERT\s+INTO\s+v29_migrations\.schema_migrations\b", normalized_buffer, re.IGNORECASE):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode step writes its own version marker")
    if re.search(r"(?i)\bCREATE\s+TRIGGER\b", normalized_buffer):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode step creates a trigger")
    expected_functions = _g5h_episode_expected_function_map()
    expected_acl = _g5h_episode_expected_acl_map()
    observed_functions: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    function_owners: dict[tuple[str, tuple[str, ...]], str] = {}
    function_revokes: set[tuple[str, tuple[str, ...]]] = set()
    function_grants: dict[tuple[str, tuple[str, ...]], set[str]] = {}
    table_owner_set = False
    comments: set[tuple[str, tuple[str, ...]]] = set()
    table_statements: list[str] = []

    for statement in _split_sql_statements(step.buffer):
        normalized = _normalize_sql(statement)
        if not normalized:
            continue
        upper = normalized.upper()
        if upper.startswith("CREATE TABLE "):
            match = re.match(r"(?i)CREATE\s+TABLE\s+([^\s(]+)\s*\(", normalized)
            if match is None or match.group(1).lower() != _G5H_EPISODE_TABLE_NAME:
                raise MigrationApplyError("guard_artifact_invalid", "guarded episode step declares an undeclared table")
            if table_statements:
                raise MigrationApplyError("guard_artifact_invalid", "guarded episode step repeats its table")
            table_statements.append(normalized)
        elif upper.startswith("ALTER TABLE "):
            match = re.match(
                r"(?i)ALTER\s+TABLE\s+([^\s]+)\s+OWNER\s+TO\s+([A-Za-z_][A-Za-z_0-9]*)$",
                normalized,
            )
            if match is None or match.group(1).lower() != _G5H_EPISODE_TABLE_NAME:
                raise MigrationApplyError("guard_artifact_invalid", "guarded episode step has an unsupported ALTER TABLE")
            if match.group(2) != manifest["owner"] or table_owner_set:
                raise MigrationApplyError("guard_artifact_invalid", "guarded episode table owner differs from the manifest")
            table_owner_set = True
        elif upper.startswith(("CREATE FUNCTION ", "CREATE OR REPLACE FUNCTION ")):
            parsed = _g5h_harness_parse_function_statement(normalized)
            function_key = _g5h_episode_function_key(parsed["qualified_name"], tuple(parsed["argument_types"]))
            if function_key in observed_functions:
                raise MigrationApplyError("guard_artifact_invalid", "guarded episode step repeats a function")
            observed_functions[function_key] = parsed
        elif upper.startswith("ALTER FUNCTION "):
            match = re.match(
                r"(?i)ALTER\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+OWNER\s+TO\s+([A-Za-z_][A-Za-z_0-9]*)$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded episode step has an unsupported ALTER FUNCTION")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            function_key = _g5h_episode_function_key(match.group(1), types)
            if function_key in function_owners:
                raise MigrationApplyError("guard_artifact_invalid", "guarded episode step repeats a function owner")
            function_owners[function_key] = match.group(3)
        elif upper.startswith("REVOKE ALL ON FUNCTION "):
            match = re.match(
                r"(?i)REVOKE\s+ALL\s+ON\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+FROM\s+PUBLIC$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded episode step has an unsupported function revoke")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            function_key = _g5h_episode_function_key(match.group(1), types)
            if function_key in function_revokes:
                raise MigrationApplyError("guard_artifact_invalid", "guarded episode step repeats a function revoke")
            function_revokes.add(function_key)
        elif upper.startswith("GRANT EXECUTE ON FUNCTION "):
            match = re.match(
                r"(?i)GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+TO\s+([A-Za-z_][A-Za-z_0-9]*)$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded episode step has an unsupported function grant")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            function_key = _g5h_episode_function_key(match.group(1), types)
            function_grants.setdefault(function_key, set()).add(match.group(3))
        elif upper.startswith("COMMENT ON FUNCTION "):
            match = re.match(
                r"(?i)COMMENT\s+ON\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+IS\s+'[^']*'$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded episode step has an unsupported function comment")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            comments.add(_g5h_episode_function_key(match.group(1), types))
        elif upper.startswith(("COMMENT ON TABLE ", "COMMENT ON COLUMN ")):
            if "v29_cordis.episode_snapshots" not in normalized:
                raise MigrationApplyError("guard_artifact_invalid", "guarded episode step comments on an undeclared table")
        elif upper.startswith(("GRANT ", "REVOKE ")):
            raise MigrationApplyError("guard_artifact_invalid", "guarded episode step has an unexpected grant or revoke")
        elif upper.startswith((
            "CREATE TRIGGER ", "CREATE OR REPLACE TRIGGER ", "CREATE INDEX ",
            "CREATE UNIQUE INDEX ", "CREATE SCHEMA ", "CREATE ROLE ", "CREATE SEQUENCE ",
            "CREATE TYPE ", "ALTER DEFAULT PRIVILEGES ", "DROP ", "TRUNCATE ",
            "INSERT ", "UPDATE ", "DELETE ", "CREATE OR REPLACE VIEW ", "CREATE VIEW ",
        )):
            raise MigrationApplyError("guard_artifact_invalid", "guarded episode step contains a forbidden or undeclared object statement")
        else:
            raise MigrationApplyError("guard_artifact_invalid", "guarded episode step contains an unexpected statement")

    if len(table_statements) != 1:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode step must declare exactly one table")
    table_sql = table_statements[0]
    for column in manifest["tables"][0]["columns"]:
        if not re.search(r"(?i)\b" + re.escape(column) + r"\b", table_sql):
            raise MigrationApplyError("guard_artifact_invalid", f"guarded episode table lacks column {column}")
    for constraint in manifest["tables"][0]["constraints"]:
        if not re.search(r"(?i)\bCONSTRAINT\s+" + re.escape(constraint) + r"\b", table_sql):
            raise MigrationApplyError("guard_artifact_invalid", f"guarded episode table lacks constraint {constraint}")
    if len(re.findall(r"(?i)\bREFERENCES\s+v29_cordis\.episodes\b", table_sql)) < 3:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode table lacks the episode/fiber/epoch foreign keys")
    if not re.search(r"(?i)octet_length\(state_bytes\)\s*<=\s*65536", table_sql):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode table lacks the 65,536-byte limit")
    if "v29.harness.state.v1" not in table_sql:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode table does not bind the state digest domain")
    if not table_owner_set:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode table has no owner declaration")

    if set(observed_functions) != set(expected_functions):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function set differs from the manifest")
    for function_key, parsed in observed_functions.items():
        _g5h_episode_validate_function_attributes(parsed, expected_functions[function_key])
        _g5h_episode_validate_function_body(function_key, parsed["prosrc"])
    if set(function_owners) != set(expected_functions):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function owner set differs from the manifest")
    if any(owner != manifest["owner"] for owner in function_owners.values()):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function owner differs from the manifest")
    if function_revokes != set(expected_acl):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function PUBLIC revoke set differs from the manifest")
    if set(function_grants) - set(expected_acl):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode step grants an undeclared function")
    for function_key, entry in expected_acl.items():
        if not entry["revoke_public"]:
            raise MigrationApplyError("guard_artifact_invalid", "guarded episode manifest does not revoke PUBLIC")
        if function_grants.get(function_key, set()) != set(entry["execute_grantees"]):
            raise MigrationApplyError("guard_artifact_invalid", "guarded episode function execute grants differ from the manifest")
    if comments - set(expected_functions):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode step comments on an undeclared function")
    objects = _object_names(step)
    if objects["schemas"] or objects["roles"] or objects["tables"] != (_G5H_EPISODE_TABLE_NAME,):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode step declares an undeclared schema, role or table")
    if objects["functions"] != ("v29_cordis.harness_episode_snapshot_cas",):
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode step function inventory differs from the manifest")
    observed_inventory = sorted(_scan_guarded_step_functions(step.buffer))
    declared_inventory = sorted(
        (entry["name"].lower(), entry["signature"].lower()) for entry in manifest["functions"]
    )
    if observed_inventory != declared_inventory:
        raise MigrationApplyError("guard_artifact_invalid", "guarded episode function inventory differs from the manifest")


def _g5h_episode_function_catalog_row(cursor, signature: str) -> dict[str, Any] | None:
    cursor.execute(_G5H_EPISODE_FUNCTION_CATALOG_SQL, (signature,))
    rows = cursor.fetchall()
    if not rows:
        return None
    header = rows[0]
    acl_entries: list[tuple[str, str, bool, str | None]] = []
    for row in rows:
        if row[7] is None:
            continue
        acl_entries.append((
            str(row[7]),
            str(row[8]),
            bool(row[9]),
            None if row[10] is None else str(row[10]),
        ))
    return {
        "owner": str(header[0]),
        "security_definer": bool(header[1]),
        "provolatile": str(header[2]),
        "proconfig": [str(item) for item in (header[3] or [])],
        "identity_arguments": str(header[4]),
        "returns": str(header[5]).lower(),
        "language": str(header[6]),
        "acl": acl_entries,
    }


def _g5h_episode_function_matches_catalog(catalog: Mapping[str, Any], spec: Mapping[str, Any]) -> bool:
    if catalog["owner"] != spec["owner"]:
        return False
    if catalog["security_definer"] is not bool(spec["security_definer"]):
        return False
    if catalog["provolatile"] != _G5H_HARNESS_PROVOLATILE_MAP[spec["volatility"]]:
        return False
    if catalog["language"] != spec["language"]:
        return False
    expected_config = "search_path=" + ",".join(part.strip() for part in spec["search_path"].split(","))
    observed_config: list[str] = []
    for item in catalog["proconfig"]:
        if item.startswith("search_path="):
            value = item[len("search_path="):]
            observed_config.append("search_path=" + ",".join(part.strip() for part in value.split(",")))
        else:
            observed_config.append(item)
    if observed_config != [expected_config]:
        return False
    if catalog["identity_arguments"] != spec["identity_arguments"]:
        return False
    if catalog["returns"] != spec["returns"].lower():
        return False
    grantees: set[str] = set()
    for grantee, privilege, grantable, grantor in catalog["acl"]:
        if privilege != "EXECUTE" or grantable:
            return False
        if grantee == "PUBLIC":
            return False
        if grantor is not None and grantor != spec["owner"]:
            return False
        grantees.add(grantee)
    if spec["execute_grantees"] is not None:
        if grantees != {spec["owner"], *spec["execute_grantees"]}:
            return False
    elif grantees != {spec["owner"]}:
        return False
    return True


def _g5h_episode_expected_function_spec() -> dict[str, Any]:
    entry = _G5H_EPISODE_EXPECTED_FUNCTIONS[0]
    acl = _G5H_EPISODE_EXPECTED_ACL[0]
    return {
        "name": entry["name"],
        "signature": entry["signature"],
        "identity_arguments": "request bytea",
        "owner": G5H_EPISODE_GUARDED_OWNER,
        "language": entry["language"],
        "volatility": entry["volatility"],
        "security_definer": entry["security_definer"],
        "search_path": entry["search_path"],
        "returns": entry["returns"],
        "execute_grantees": tuple(acl["execute_grantees"]),
    }


def _validate_episode_marked_catalog(cursor, step: ExecutableStep) -> None:
    """Re-verify the episode snapshot table, constraints and function from the live catalog."""
    manifest = _load_episode_guarded_manifest()
    table_name = manifest["tables"][0]["name"]
    cursor.execute("SELECT to_regclass(%s)", (table_name,))
    if cursor.fetchone()[0] is None:
        raise MigrationApplyError("object_missing", "marked step 19 episode_snapshots table is absent")
    cursor.execute(
        "SELECT a.attname FROM pg_attribute a WHERE a.attrelid = to_regclass(%s) AND a.attnum > 0 AND NOT a.attisdropped",
        (table_name,),
    )
    observed_columns = {str(row[0]) for row in cursor.fetchall()}
    expected_columns = set(manifest["tables"][0]["columns"])
    if not expected_columns.issubset(observed_columns):
        raise MigrationApplyError("guard_artifact_invalid", "marked step 19 episode_snapshots columns differ from the manifest")
    cursor.execute(
        "SELECT c.conname, c.contype FROM pg_constraint c WHERE c.conrelid = to_regclass(%s)",
        (table_name,),
    )
    constraints = {str(row[0]): str(row[1]) for row in cursor.fetchall()}
    expected_constraints = set(manifest["tables"][0]["constraints"])
    if not expected_constraints.issubset(set(constraints)):
        raise MigrationApplyError("guard_artifact_invalid", "marked step 19 episode_snapshots constraints differ from the manifest")
    if constraints.get("episode_snapshots_pkey") != "p":
        raise MigrationApplyError("guard_artifact_invalid", "marked step 19 episode_snapshots primary key is absent")
    for name in ("episode_snapshots_episode_fk", "episode_snapshots_episode_fiber_fk", "episode_snapshots_episode_epoch_fk"):
        if constraints.get(name) != "f":
            raise MigrationApplyError("guard_artifact_invalid", "marked step 19 episode_snapshots foreign key is absent")
    cursor.execute("SELECT count(*) FROM pg_trigger WHERE tgrelid = to_regclass(%s) AND NOT tgisinternal", (table_name,))
    if int(cursor.fetchone()[0]) != 0:
        raise MigrationApplyError("guard_artifact_invalid", "marked step 19 episode_snapshots has an unexpected trigger")
    cursor.execute(
        """
        SELECT has_table_privilege('v29_runtime', %s, 'SELECT'),
               has_table_privilege('v29_runtime', %s, 'INSERT'),
               has_table_privilege('v29_runtime', %s, 'UPDATE'),
               has_table_privilege('v29_runtime', %s, 'DELETE'),
               has_table_privilege('v29_readonly', %s, 'SELECT')
        """,
        (table_name,) * 5,
    )
    privileges = cursor.fetchone()
    if any(bool(value) for value in privileges):
        raise MigrationApplyError("guard_artifact_invalid", "marked step 19 episode_snapshots exposes direct table access")

    spec = _g5h_episode_expected_function_spec()
    catalog = _g5h_episode_function_catalog_row(cursor, "v29_cordis.harness_episode_snapshot_cas(bytea)")
    if catalog is None:
        raise MigrationApplyError("object_missing", "marked step 19 harness_episode_snapshot_cas is absent")
    if not _g5h_episode_function_matches_catalog(catalog, spec):
        raise MigrationApplyError("guard_artifact_invalid", "marked step 19 harness_episode_snapshot_cas differs from the guarded step")
    cursor.execute(
        """
        SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
               has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
               has_function_privilege('v29_readonly', p.oid, 'EXECUTE'),
               (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                 WHERE acl.grantee = 0)
        FROM pg_proc AS p WHERE p.oid = to_regprocedure('v29_cordis.harness_episode_snapshot_cas(bytea)')
        """
    )
    runtime_execute, loader_execute, readonly_execute, public_rows = cursor.fetchone()
    if runtime_execute is not True or loader_execute is not False or readonly_execute is not False or int(public_rows) != 0:
        raise MigrationApplyError("guard_artifact_invalid", "marked step 19 episode CAS ACL differs from the manifest")


G5H_BINDING_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "cordis" / "binding_ddl_manifest.json"
G5H_BINDING_GUARDED_SCHEMA_ID = "v29-g5h-event-binding-ddl-manifest-v1"
G5H_BINDING_GUARDED_STEP_VERSION = 21
G5H_BINDING_GUARDED_STEP_NAME = "0021_cordis_harness_event_bindings"
G5H_BINDING_GUARDED_DEPENDS_ON = (7, 13, 18)
G5H_BINDING_GUARDED_STEP_SHA256 = "01db89aa11d6714bdc876d7229aee65add62772fa5cb5a26f21cb603432dae9c"
G5H_BINDING_GUARDED_STEP_BYTES = 6155


def _validate_binding_guarded_step(step: Any) -> None:
    """Closed guard for migration 21 (durable Harness event bindings)."""
    path = G5H_BINDING_GUARDED_MANIFEST_PATH
    if not path.is_file() or path.is_symlink():
        raise MigrationConfigurationError("G5H binding DDL manifest is absent")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MigrationConfigurationError("G5H binding DDL manifest is not valid JSON") from exc
    if not isinstance(manifest, dict):
        raise MigrationConfigurationError("G5H binding DDL manifest is not an object")
    if manifest.get("schema") != G5H_BINDING_GUARDED_SCHEMA_ID:
        raise MigrationConfigurationError("G5H binding DDL manifest schema is unsupported")
    if manifest.get("version") != G5H_BINDING_GUARDED_STEP_VERSION:
        raise MigrationConfigurationError("G5H binding DDL manifest version is not 21")
    if manifest.get("step_name") != G5H_BINDING_GUARDED_STEP_NAME:
        raise MigrationConfigurationError("G5H binding DDL manifest step name is unsupported")
    if tuple(manifest.get("depends_on") or ()) != G5H_BINDING_GUARDED_DEPENDS_ON:
        raise MigrationConfigurationError("G5H binding DDL manifest depends_on is unsupported")
    if manifest.get("step_sha256") != G5H_BINDING_GUARDED_STEP_SHA256:
        raise MigrationConfigurationError("G5H binding DDL manifest digest is unsupported")
    if manifest.get("step_bytes") != G5H_BINDING_GUARDED_STEP_BYTES:
        raise MigrationConfigurationError("G5H binding DDL manifest bytes are unsupported")

    raw = step.buffer.encode("utf-8") if isinstance(step.buffer, str) else step.buffer
    if len(raw) != G5H_BINDING_GUARDED_STEP_BYTES:
        raise MigrationApplyError("guard_artifact_invalid", "step 21 byte count differs from the manifest")
    if hashlib.sha256(raw).hexdigest() != G5H_BINDING_GUARDED_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "step 21 digest differs from the manifest")
    sql = raw.decode("utf-8")
    required = (
        "CREATE TABLE v29_cordis.harness_event_bindings",
        "CREATE FUNCTION v29_cordis.harness_bind_event(request bytea)",
        "CREATE FUNCTION v29_cordis.harness_read_binding(global_seq bigint)",
        "REVOKE ALL ON FUNCTION v29_cordis.harness_bind_event(bytea) FROM PUBLIC",
        "GRANT EXECUTE ON FUNCTION v29_cordis.harness_bind_event(bytea) TO v29_runtime",
        "REVOKE ALL ON TABLE v29_cordis.harness_event_bindings FROM PUBLIC",
    )
    for token in required:
        if token not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 21 lacks {token}")
    for forbidden in ("DROP TABLE", "DROP FUNCTION", "TRUNCATE", "CREATE TRIGGER"):
        if forbidden in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 21 contains forbidden {forbidden}")


G5H_INSTALL_BINDING_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "cordis" / "install_artifact_ddl_manifest.json"
G5H_INSTALL_BINDING_STEP_NAME = "0023_cordis_install_artifact_binding"
G5H_INSTALL_BINDING_STEP_SHA256 = "0f8fdd9dd9865626f4c2011caa32472bf87872d336c326aecf7a728db69241d7"
G5H_INSTALL_BINDING_STEP_BYTES = 8151


def _validate_claim_owner_guarded_step(step: Any) -> None:
    raw = step.buffer.encode("utf-8") if isinstance(step.buffer, str) else step.buffer
    sql = raw.decode("utf-8")
    for token in ("ALTER TABLE v29_cordis.effects",
                  "ADD COLUMN last_claim_owner text",
                  "CREATE TRIGGER effects_capture_last_claim_owner",
                  "BEFORE UPDATE OF status ON v29_cordis.effects"):
        if token not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 24 lacks {token}")
    for forbidden in ("DROP TABLE", "DROP FUNCTION", "TRUNCATE", "GRANT "):
        if forbidden in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 24 contains forbidden {forbidden}")


G8S_MODEL_TEXT_STEP_VERSION = 29
G8S_MODEL_TEXT_STEP_NAME = "0029_cordis_model_text"
G8S_MODEL_TEXT_STEP_SHA256 = "4df7fa8ac355cbbc8674a06d0f71821eb1ba2fe3187b2f602f36400c5b62c7b5"
G8S_MODEL_TEXT_STEP_BYTES = 17742
G8S_MODEL_TEXT_WRITER = "v29_cordis.append_model_text(bytea)"
G8S_MODEL_TEXT_VALIDATOR = "v29_cordis.model_text_chunk_payload_valid(jsonb)"
G8S_MODEL_TEXT_KIND = "model_text_chunk/v1"
G8S_MODEL_TEXT_SCHEMA_ID = "v29-model-text-chunk-v1"
_G8S_MODEL_TEXT_REQUIRED_TOKENS = (
    "INSERT INTO v29_cordis.run_stream_event_kinds (kind, schema_id, validator_version, enabled)",
    "VALUES ('model_text_chunk/v1', 'v29-model-text-chunk-v1', 1, true)",
    "ALTER TABLE v29_cordis.run_stream_producers",
    "ADD COLUMN claim_attempt bigint",
    "ADD COLUMN claim_fence bigint",
    "CREATE FUNCTION v29_cordis.model_text_chunk_payload_valid(p_payload jsonb) RETURNS boolean",
    "CREATE FUNCTION v29_cordis.append_model_text(request bytea) RETURNS bytea",
    "PERFORM pg_advisory_xact_lock(24,1)",
    "REVOKE ALL ON FUNCTION v29_cordis.model_text_chunk_payload_valid(jsonb) FROM PUBLIC",
    "REVOKE ALL ON FUNCTION v29_cordis.append_model_text(bytea) FROM PUBLIC",
    "GRANT EXECUTE ON FUNCTION v29_cordis.append_model_text(bytea) TO v29_runtime",
    "'model:' || v_effect_id::text",
    "UPDATE v29_cordis.event_allocator SET next_global_seq=next_global_seq+1",
)
_G8S_MODEL_TEXT_FORBIDDEN_TOKENS = (
    "CREATE TRIGGER",
    "DROP TABLE",
    "DROP FUNCTION",
    "DROP COLUMN",
    "TRUNCATE",
    "INSERT INTO v29_migrations.schema_migrations",
    "INSERT INTO v29_cordis.run_stream_state",
    "UPDATE v29_cordis.events",
    "DELETE FROM v29_cordis.events",
    "ALTER TABLE v29_cordis.events",
    "CREATE TABLE",
    "GRANT INSERT ON",
    "GRANT UPDATE ON",
    "GRANT DELETE ON",
    "GRANT EXECUTE ON FUNCTION v29_cordis.run_stream_append(bytea)",
)
_G8S_MODEL_TEXT_ALLOWED_WRITER_GRANTEES = ("v29_runtime",)


def _validate_model_text_guarded_step(step: Any) -> None:
    """Closed guard for migration 29 (additive model-text append entrypoint).

    The step owns exactly one registry kind, one payload validator and one
    SECURITY DEFINER writer.  It may add the two producer claim columns and the
    producer claim index, but it may not create a table, attach a trigger, write
    the stream state, touch the events authority or widen any table grant.
    """
    if step.version != G8S_MODEL_TEXT_STEP_VERSION or step.name != G8S_MODEL_TEXT_STEP_NAME:
        raise MigrationApplyError("guard_artifact_invalid", "guarded model-text step identity is unsupported")
    if type(step.buffer) is not str or type(step.digest) is not str:
        raise MigrationApplyError("guard_artifact_invalid", "guarded model-text step buffer or digest is malformed")
    raw = step.buffer.encode("utf-8")
    actual = _sha256_text(step.buffer)
    if step.digest != actual:
        raise MigrationApplyError("guard_artifact_invalid", "guarded model-text step digest does not cover its exact buffer")
    if len(raw) != G8S_MODEL_TEXT_STEP_BYTES or actual != G8S_MODEL_TEXT_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "guarded model-text step bytes differ from the fixed pin")
    sql = step.buffer
    for token in _G8S_MODEL_TEXT_REQUIRED_TOKENS:
        if token not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 29 lacks {token}")
    for token in _G8S_MODEL_TEXT_FORBIDDEN_TOKENS:
        if token in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 29 contains forbidden {token}")
    if sql.count("LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 29 must declare exactly one security-definer writer")
    if sql.count("GRANT EXECUTE ON FUNCTION v29_cordis.append_model_text(bytea) TO ") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 29 must grant the writer exactly once")
    if sql.count("pg_advisory_xact_lock") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 29 must take exactly one fixed advisory lock")
    advisory_position = sql.index("pg_advisory_xact_lock(24,1)")
    lock_positions = [
        position
        for position in (
            sql.find("FOR UPDATE"),
            sql.find("FOR NO KEY UPDATE"),
            sql.find("FOR SHARE"),
            sql.find("FOR KEY SHARE"),
            sql.find("UPDATE v29_cordis."),
        )
        if position != -1
    ]
    if not lock_positions or advisory_position > min(lock_positions):
        raise MigrationApplyError("guard_artifact_invalid", "step 29 advisory lock does not precede every row lock")
    writer_grantees = re.findall(
        r"GRANT EXECUTE ON FUNCTION v29_cordis\.append_model_text\(bytea\) TO ([A-Za-z_][A-Za-z_0-9]*);",
        sql,
    )
    if tuple(writer_grantees) != _G8S_MODEL_TEXT_ALLOWED_WRITER_GRANTEES:
        raise MigrationApplyError("guard_artifact_invalid", f"step 29 writer grantees are {writer_grantees}")


G8S_TERMINAL_SEAL_STEP_VERSION = 30
G8S_TERMINAL_SEAL_STEP_NAME = "0030_cordis_terminal_seal"
G8S_TERMINAL_SEAL_STEP_SHA256 = "53f7adc00ed49b58267cff183c566c4182cd609229ff2ac0209af9ec2a5c7408"
G8S_TERMINAL_SEAL_STEP_BYTES = 5308
G8S_TERMINAL_SEAL_FUNCTION = "v29_cordis.run_stream_terminal_seal()"
G8S_TERMINAL_SEAL_TRIGGER = "runs_terminal_stream_seal"
G8S_TERMINAL_SEAL_TERMINAL_STATUSES = (
    "terminal_success",
    "terminal_failure",
    "terminal_cancelled",
    "terminal_blocked",
)
_G8S_TERMINAL_SEAL_REQUIRED_TOKENS = (
    "CREATE FUNCTION v29_cordis.run_stream_terminal_seal() RETURNS trigger",
    "LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$",
    "IF NEW.status NOT IN ('terminal_success','terminal_failure',",
    "'terminal_cancelled','terminal_blocked') THEN",
    "IF OLD.status IN ('terminal_success','terminal_failure',",
    "PERFORM v29_cordis.seal_run_stream(NEW.run_id)",
    "CREATE TRIGGER runs_terminal_stream_seal",
    "AFTER UPDATE OF status ON v29_cordis.runs",
    "FOR EACH ROW",
    "WHEN (NEW.status IN ('terminal_success','terminal_failure',",
    "AND OLD.status IS DISTINCT FROM NEW.status)",
    "EXECUTE FUNCTION v29_cordis.run_stream_terminal_seal()",
    "ALTER FUNCTION v29_cordis.run_stream_terminal_seal() OWNER TO v29_cordis_executor",
    "REVOKE ALL ON FUNCTION v29_cordis.run_stream_terminal_seal() FROM PUBLIC",
)
_G8S_TERMINAL_SEAL_FORBIDDEN_TOKENS = (
    "pg_advisory_xact_lock(24,1);",
    "PERFORM pg_advisory_xact_lock",
    "GRANT ",
    "CREATE TABLE",
    "DROP TABLE",
    "DROP FUNCTION",
    "DROP TRIGGER",
    "TRUNCATE",
    "INSERT INTO",
    "UPDATE v29_cordis.",
    "DELETE FROM",
    "ALTER TABLE",
    "CREATE INDEX",
    "CREATE OR REPLACE FUNCTION",
    "INSERT INTO v29_migrations.schema_migrations",
)


def _validate_terminal_seal_guarded_step(step: Any) -> None:
    """Closed guard for migration 30 (additive terminal seal wiring).

    The step owns exactly one SECURITY DEFINER trigger function and exactly one
    ``AFTER UPDATE OF status`` row trigger on ``v29_cordis.runs``.  It may not
    take the advisory lock (the run row lock is already held when the trigger
    fires), may not create or alter a table, may not write rows itself, may not
    grant anything, and may not call anything except the frozen step-17
    ``seal_run_stream`` helper.
    """

    if step.version != G8S_TERMINAL_SEAL_STEP_VERSION or step.name != G8S_TERMINAL_SEAL_STEP_NAME:
        raise MigrationApplyError("guard_artifact_invalid", "guarded terminal-seal step identity is unsupported")
    if type(step.buffer) is not str or type(step.digest) is not str:
        raise MigrationApplyError("guard_artifact_invalid", "guarded terminal-seal step buffer or digest is malformed")
    raw = step.buffer.encode("utf-8")
    actual = _sha256_text(step.buffer)
    if step.digest != actual:
        raise MigrationApplyError(
            "guard_artifact_invalid", "guarded terminal-seal step digest does not cover its exact buffer"
        )
    if len(raw) != G8S_TERMINAL_SEAL_STEP_BYTES or actual != G8S_TERMINAL_SEAL_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "guarded terminal-seal step bytes differ from the fixed pin")
    sql = step.buffer
    for token in _G8S_TERMINAL_SEAL_REQUIRED_TOKENS:
        if token not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 30 lacks {token}")
    for token in _G8S_TERMINAL_SEAL_FORBIDDEN_TOKENS:
        if token in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 30 contains forbidden {token}")
    if sql.count("CREATE TRIGGER ") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 30 must create exactly one trigger")
    if sql.count("CREATE FUNCTION ") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 30 must create exactly one function")
    if sql.count("LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 30 must declare exactly one security-definer function")
    if sql.count("PERFORM v29_cordis.seal_run_stream(") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 30 must call seal_run_stream exactly once")
    if "v29_cordis.seal_run_stream(NEW.run_id)" not in sql:
        raise MigrationApplyError("guard_artifact_invalid", "step 30 may only seal the updated run")
    for status in G8S_TERMINAL_SEAL_TERMINAL_STATUSES:
        if status not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 30 does not name {status}")
    if "blocked_unknown" not in sql:
        raise MigrationApplyError("guard_artifact_invalid", "step 30 does not document blocked_unknown")


def _validate_terminal_seal_marked_catalog(cursor: Any, step: Any) -> None:
    """Prove a marked step 30 really attached its trigger to the run table."""

    if step.version != G8S_TERMINAL_SEAL_STEP_VERSION:
        raise MigrationApplyError("terminal_seal_contract_invalid", "marked terminal-seal version is unsupported")
    cursor.execute(
        """
        SELECT t.tgname, t.tgenabled, pg_get_triggerdef(t.oid),
               p.prosecdef, pg_get_userbyid(p.proowner), p.proconfig
          FROM pg_trigger AS t
          JOIN pg_class AS c ON c.oid = t.tgrelid
          JOIN pg_namespace AS n ON n.oid = c.relnamespace
          JOIN pg_proc AS p ON p.oid = t.tgfoid
         WHERE n.nspname = 'v29_cordis' AND c.relname = 'runs' AND t.tgname = %s
        """,
        (G8S_TERMINAL_SEAL_TRIGGER,),
    )
    row = cursor.fetchone()
    if row is None:
        raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal trigger is absent")
    trigger_name, enabled, definition, security_definer, owner, config = row
    lowered = str(definition).lower()
    if trigger_name != G8S_TERMINAL_SEAL_TRIGGER or enabled not in ("O", "A"):
        raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal trigger is not enabled")
    if "after update of status on v29_cordis.runs" not in lowered:
        raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal trigger is not a status update trigger")
    if "when" not in lowered or "old.status is distinct from new.status" not in lowered:
        raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal trigger lacks its first-transition WHEN clause")
    if security_definer is not True or owner != "v29_cordis_executor":
        raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal function is not executor-owned definer")
    if list(config or ()) != ["search_path=pg_catalog, v29_cordis, pg_temp"]:
        raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal function search_path is not fixed")
    cursor.execute(
        "SELECT has_function_privilege('v29_runtime', 'v29_cordis.seal_run_stream(uuid)', 'EXECUTE'),"
        "       has_function_privilege('v29_runtime', %s, 'EXECUTE'),"
        "       has_function_privilege('v29_readonly', %s, 'EXECUTE')",
        (G8S_TERMINAL_SEAL_FUNCTION, G8S_TERMINAL_SEAL_FUNCTION),
    )
    runtime_seal, runtime_trigger, readonly_trigger = cursor.fetchone()
    if runtime_seal or runtime_trigger or readonly_trigger:
        raise MigrationApplyError(
            "terminal_seal_contract_invalid", "terminal-seal surface is executable outside the trigger path"
        )


G8S_STREAM_WAKE_STEP_VERSION = 32
G8S_STREAM_WAKE_STEP_NAME = "0032_cordis_stream_wake"
G8S_STREAM_WAKE_STEP_SHA256 = "e3fff76e7575688b223e2f9e23372a0dc2ae01ca0173766ccc28ca2ecdb78a35"
G8S_STREAM_WAKE_STEP_BYTES = 3360
G8S_STREAM_WAKE_FUNCTION = "v29_cordis.run_stream_entry_wake()"
G8S_STREAM_WAKE_TRIGGER = "run_stream_entries_wake"
G8S_STREAM_WAKE_CHANNEL = "v29_stream_entry"
_G8S_STREAM_WAKE_REQUIRED_TOKENS = (
    "CREATE FUNCTION v29_cordis.run_stream_entry_wake() RETURNS trigger",
    "LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,v29_cordis,pg_temp AS $$",
    "PERFORM pg_notify('v29_stream_entry',",
    "NEW.run_id::text || ':' || NEW.global_seq::text",
    "EXCEPTION WHEN others THEN",
    "RETURN NULL",
    "ALTER FUNCTION v29_cordis.run_stream_entry_wake() OWNER TO v29_cordis_executor",
    "REVOKE ALL ON FUNCTION v29_cordis.run_stream_entry_wake() FROM PUBLIC",
    "CREATE TRIGGER run_stream_entries_wake",
    "AFTER INSERT ON v29_cordis.run_stream_entries",
    "FOR EACH ROW",
    "EXECUTE FUNCTION v29_cordis.run_stream_entry_wake()",
)
_G8S_STREAM_WAKE_FORBIDDEN_TOKENS = (
    "pg_advisory",
    "FOR UPDATE",
    "FOR NO KEY UPDATE",
    "FOR SHARE",
    "FOR KEY SHARE",
    "INSERT INTO",
    "UPDATE v29_cordis.",
    "DELETE FROM",
    "CREATE TABLE",
    "ALTER TABLE",
    "DROP ",
    "GRANT ",
    "CREATE OR REPLACE FUNCTION",
    "RETURN NEW",
    "SECURITY INVOKER",
)


def _validate_stream_wake_guarded_step(step: Any) -> None:
    """Closed guard for migration 32 (additive lossy stream wake hint).

    The step owns exactly one trigger function and one AFTER INSERT row trigger
    on ``run_stream_entries``.  The function must publish one ``pg_notify`` hint,
    swallow notification failures (fail-open), take no lock, read or write no
    table, and grant nothing.  Any wider shape is refused before the step runs.
    """

    if step.version != G8S_STREAM_WAKE_STEP_VERSION or step.name != G8S_STREAM_WAKE_STEP_NAME:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream-wake step identity is unsupported")
    if type(step.buffer) is not str or type(step.digest) is not str:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream-wake buffer or digest is malformed")
    raw = step.buffer.encode("utf-8")
    actual = _sha256_text(step.buffer)
    if step.digest != actual:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream-wake digest does not cover its exact buffer")
    if len(raw) != G8S_STREAM_WAKE_STEP_BYTES or actual != G8S_STREAM_WAKE_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "guarded stream-wake bytes differ from the fixed pin")
    sql = step.buffer
    for token in _G8S_STREAM_WAKE_REQUIRED_TOKENS:
        if token not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 32 lacks {token}")
    for token in _G8S_STREAM_WAKE_FORBIDDEN_TOKENS:
        if token in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 32 contains forbidden {token}")
    if sql.count("CREATE FUNCTION ") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 32 must create exactly one function")
    if sql.count("CREATE TRIGGER ") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 32 must create exactly one trigger")
    if sql.count("PERFORM pg_notify(") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 32 must publish exactly one wake hint")
    if sql.count("EXCEPTION WHEN others THEN") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 32 must make the wake hint fail-open")
    if sql.count("RETURN NULL") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 32 trigger function must return NULL")
    if sql.count("AFTER INSERT ON v29_cordis.run_stream_entries") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 32 must attach one AFTER INSERT trigger")
    if sql.count("EXECUTE FUNCTION v29_cordis.run_stream_entry_wake()") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 32 must execute the wake function exactly once")


def _validate_stream_wake_marked_catalog(cursor: Any, step: Any) -> None:
    """Prove a marked step 32 attached its wake trigger and kept it non-callable."""

    if step.version != G8S_STREAM_WAKE_STEP_VERSION:
        raise MigrationApplyError("stream_wake_contract_invalid", "marked stream-wake version is unsupported")
    cursor.execute(
        """
        SELECT t.tgname, t.tgenabled, pg_get_triggerdef(t.oid),
               p.prosecdef, pg_get_userbyid(p.proowner), p.proconfig,
               p.prorettype = 'trigger'::regtype
          FROM pg_trigger AS t
          JOIN pg_class AS c ON c.oid = t.tgrelid
          JOIN pg_namespace AS n ON n.oid = c.relnamespace
          JOIN pg_proc AS p ON p.oid = t.tgfoid
         WHERE n.nspname = 'v29_cordis' AND c.relname = 'run_stream_entries' AND t.tgname = %s
        """,
        (G8S_STREAM_WAKE_TRIGGER,),
    )
    row = cursor.fetchone()
    if row is None:
        raise MigrationApplyError("stream_wake_contract_invalid", "stream-wake trigger is absent")
    trigger_name, enabled, definition, security_definer, owner, config, returns_trigger = row
    lowered = str(definition).lower()
    if trigger_name != G8S_STREAM_WAKE_TRIGGER or enabled not in ("O", "A"):
        raise MigrationApplyError("stream_wake_contract_invalid", "stream-wake trigger is not enabled")
    if "after insert on v29_cordis.run_stream_entries" not in lowered:
        raise MigrationApplyError("stream_wake_contract_invalid", "stream-wake trigger is not an AFTER INSERT entry trigger")
    if "for each row" not in lowered:
        raise MigrationApplyError("stream_wake_contract_invalid", "stream-wake trigger is not row-scoped")
    if security_definer is not True or owner != "v29_cordis_executor" or returns_trigger is not True:
        raise MigrationApplyError("stream_wake_contract_invalid", "stream-wake function is not an executor-owned definer")
    if list(config or ()) != ["search_path=pg_catalog, v29_cordis, pg_temp"]:
        raise MigrationApplyError("stream_wake_contract_invalid", "stream-wake function search_path is not fixed")
    cursor.execute(
        """
        SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
               has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
               has_function_privilege('v29_operator', p.oid, 'EXECUTE'),
               has_function_privilege('v29_readonly', p.oid, 'EXECUTE'),
               (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                 WHERE acl.grantee = 0)
          FROM pg_proc AS p
         WHERE p.oid = to_regprocedure(%s)
        """,
        (G8S_STREAM_WAKE_FUNCTION,),
    )
    runtime_execute, loader_execute, operator_execute, readonly_execute, public_grants = cursor.fetchone()
    if any(bool(value) for value in (runtime_execute, loader_execute, operator_execute, readonly_execute)):
        raise MigrationApplyError("stream_wake_contract_invalid", "stream-wake function is directly executable")
    if int(public_grants) != 0:
        raise MigrationApplyError("stream_wake_contract_invalid", "stream-wake function grants PUBLIC")
    cursor.execute("SELECT pg_get_functiondef(p.oid) FROM pg_proc AS p WHERE p.oid = to_regprocedure(%s)", (G8S_STREAM_WAKE_FUNCTION,))
    function_row = cursor.fetchone()
    if function_row is None:
        raise MigrationApplyError("stream_wake_contract_invalid", "stream-wake function is absent")
    body = str(function_row[0]).lower()
    if "pg_notify" not in body or "exception when others" not in body:
        raise MigrationApplyError("stream_wake_contract_invalid", "stream-wake function is not a fail-open hint")
    if "pg_advisory" in body or "for update" in body or "insert into" in body or "update v29_cordis." in body:
        raise MigrationApplyError("stream_wake_contract_invalid", "stream-wake function takes a lock or writes a table")


G8S_MODEL_TEXT_FINAL_STEP_VERSION = 33
G8S_MODEL_TEXT_FINAL_STEP_NAME = "0033_cordis_model_text_final"
G8S_MODEL_TEXT_FINAL_STEP_SHA256 = "4f078e4b29d641ae8e5bcf87200b31132a991e79b372302fa1ea6b21a213cf1a"
G8S_MODEL_TEXT_FINAL_STEP_BYTES = 6857
G8S_MODEL_TEXT_FINAL_TABLE = "v29_cordis.run_stream_model_final"
G8S_MODEL_TEXT_FINAL_FUNCTION = "v29_cordis.run_stream_terminal_final()"
G8S_MODEL_TEXT_FINAL_TRIGGER = "runs_terminal_stream_final"
_G8S_MODEL_TEXT_FINAL_REQUIRED_TOKENS = (
    "CREATE TABLE v29_cordis.run_stream_model_final",
    "PRIMARY KEY (run_id, message_id, terminal_global_seq)",
    "message_id = settled_model_effect",
    "replaces_through_seq bigint NOT NULL",
    "outcome_digest text NOT NULL",
    "terminal_global_seq bigint NOT NULL",
    "GRANT SELECT ON v29_cordis.run_stream_model_final TO v29_runtime, v29_readonly",
    "CREATE FUNCTION v29_cordis.run_stream_terminal_final() RETURNS trigger",
    "IF NEW.status <> 'terminal_success' THEN",
    "NEW.result->>'reason' IS DISTINCT FROM 'final'",
    "v_marker := v29_cordis.seal_run_stream(NEW.run_id)",
    "e.outcome->'body'->'result'->>'text' = v_text",
    "v_bytes >= octet_length(v_text)",
    "INSERT INTO v29_cordis.run_stream_model_final",
    "ON CONFLICT (run_id, message_id, terminal_global_seq) DO NOTHING",
    "CREATE CONSTRAINT TRIGGER runs_terminal_stream_final",
    "AFTER UPDATE ON v29_cordis.runs",
    "DEFERRABLE INITIALLY DEFERRED",
    "WHEN (NEW.status = 'terminal_success'",
    "EXECUTE FUNCTION v29_cordis.run_stream_terminal_final()",
)
_G8S_MODEL_TEXT_FINAL_FORBIDDEN_TOKENS = (
    "pg_advisory",
    "FOR UPDATE",
    "FOR NO KEY UPDATE",
    "FOR SHARE",
    "FOR KEY SHARE",
    "DROP ",
    "GRANT INSERT",
    "GRANT UPDATE",
    "GRANT DELETE",
    "GRANT TRUNCATE",
    "GRANT ALL",
    "TO PUBLIC",
    "GRANT EXECUTE",
    "CREATE OR REPLACE FUNCTION",
)


def _validate_model_text_final_guarded_step(step: Any) -> None:
    """Closed guard for migration 33 (additive final-only replacement fact)."""

    if step.version != G8S_MODEL_TEXT_FINAL_STEP_VERSION or step.name != G8S_MODEL_TEXT_FINAL_STEP_NAME:
        raise MigrationApplyError("guard_artifact_invalid", "guarded final-only step identity is unsupported")
    if type(step.buffer) is not str or type(step.digest) is not str:
        raise MigrationApplyError("guard_artifact_invalid", "guarded final-only buffer or digest is malformed")
    raw = step.buffer.encode("utf-8")
    actual = _sha256_text(step.buffer)
    if step.digest != actual:
        raise MigrationApplyError("guard_artifact_invalid", "guarded final-only digest does not cover its exact buffer")
    if len(raw) != G8S_MODEL_TEXT_FINAL_STEP_BYTES or actual != G8S_MODEL_TEXT_FINAL_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "guarded final-only bytes differ from the fixed pin")
    sql = step.buffer
    for token in _G8S_MODEL_TEXT_FINAL_REQUIRED_TOKENS:
        if token not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 33 lacks {token}")
    for token in _G8S_MODEL_TEXT_FINAL_FORBIDDEN_TOKENS:
        if token in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 33 contains forbidden {token}")
    if sql.count("CREATE TABLE ") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 33 must create exactly one table")
    if sql.count("CREATE FUNCTION ") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 33 must create exactly one function")
    if sql.count("CREATE CONSTRAINT TRIGGER ") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 33 must create exactly one constraint trigger")
    if "DEFERRABLE INITIALLY DEFERRED" not in sql:
        raise MigrationApplyError("guard_artifact_invalid", "step 33 constraint trigger must be deferred")
    if sql.count("INSERT INTO v29_cordis.run_stream_model_final") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 33 must insert one replacement row")
    if sql.count("seal_run_stream(NEW.run_id)") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 33 must seal exactly once")
    if sql.count("GRANT SELECT ON v29_cordis.run_stream_model_final") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 33 must grant exactly one SELECT surface")
    if "TO v29_runtime, v29_readonly" not in sql:
        raise MigrationApplyError("guard_artifact_invalid", "step 33 SELECT grantees differ")


def _validate_model_text_final_marked_catalog(cursor: Any, step: Any) -> None:
    """Prove a marked step 33 created its table/trigger and kept text out."""

    if step.version != G8S_MODEL_TEXT_FINAL_STEP_VERSION:
        raise MigrationApplyError("model_text_final_contract_invalid", "marked final-only version is unsupported")
    cursor.execute(
        """
        SELECT c.relowner::regrole::text, c.relacl,
               has_table_privilege('v29_runtime', c.oid, 'SELECT'),
               has_table_privilege('v29_runtime', c.oid, 'INSERT'),
               has_table_privilege('v29_runtime', c.oid, 'UPDATE'),
               has_table_privilege('v29_runtime', c.oid, 'DELETE'),
               has_table_privilege('v29_readonly', c.oid, 'SELECT')
          FROM pg_class AS c
          JOIN pg_namespace AS n ON n.oid = c.relnamespace
         WHERE n.nspname = 'v29_cordis' AND c.relname = 'run_stream_model_final'
        """,
    )
    table_row = cursor.fetchone()
    if table_row is None:
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only table is absent")
    owner, _acl, runtime_select, runtime_insert, runtime_update, runtime_delete, readonly_select = table_row
    if str(owner) != "v29_cordis_executor":
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only table owner differs")
    if not runtime_select or not readonly_select:
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only table is not readable")
    if runtime_insert or runtime_update or runtime_delete:
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only table has direct DML")
    cursor.execute(
        """
        SELECT column_name FROM information_schema.columns
         WHERE table_schema = 'v29_cordis' AND table_name = 'run_stream_model_final'
        """
    )
    columns = {str(row[0]) for row in cursor.fetchall()}
    if columns != {
        "run_id", "message_id", "settled_model_effect", "replaces_through_seq",
        "outcome_digest", "terminal_global_seq", "created_at",
    }:
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only table columns differ")
    cursor.execute(
        """
        SELECT t.tgname, t.tgenabled, pg_get_triggerdef(t.oid),
               p.prosecdef, pg_get_userbyid(p.proowner), p.proconfig
          FROM pg_trigger AS t
          JOIN pg_class AS c ON c.oid = t.tgrelid
          JOIN pg_namespace AS n ON n.oid = c.relnamespace
          JOIN pg_proc AS p ON p.oid = t.tgfoid
         WHERE n.nspname = 'v29_cordis' AND c.relname = 'runs' AND t.tgname = %s
        """,
        (G8S_MODEL_TEXT_FINAL_TRIGGER,),
    )
    trigger_row = cursor.fetchone()
    if trigger_row is None:
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only trigger is absent")
    trigger_name, enabled, definition, security_definer, function_owner, config = trigger_row
    lowered = str(definition).lower()
    if trigger_name != G8S_MODEL_TEXT_FINAL_TRIGGER or enabled not in ("O", "A"):
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only trigger is not enabled")
    if "constraint trigger" not in lowered or "after update on v29_cordis.runs" not in lowered:
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only trigger is not a deferred run trigger")
    if "deferrable initially deferred" not in lowered:
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only trigger is not deferred")
    if "new.status = 'terminal_success'" not in lowered:
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only trigger does not target success")
    if "old.status is distinct from new.status" not in lowered:
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only trigger lacks first-transition guard")
    if security_definer is not True or str(function_owner) != "v29_cordis_executor":
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only function is not executor-owned definer")
    if list(config or ()) != ["search_path=pg_catalog, v29_cordis, pg_temp"]:
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only function search_path is not fixed")
    cursor.execute(
        """
        SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
               has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
               has_function_privilege('v29_operator', p.oid, 'EXECUTE'),
               has_function_privilege('v29_readonly', p.oid, 'EXECUTE'),
               (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                 WHERE acl.grantee = 0)
          FROM pg_proc AS p WHERE p.oid = to_regprocedure(%s)
        """,
        (G8S_MODEL_TEXT_FINAL_FUNCTION,),
    )
    runtime_execute, loader_execute, operator_execute, readonly_execute, public_grants = cursor.fetchone()
    if any(bool(value) for value in (runtime_execute, loader_execute, operator_execute, readonly_execute)):
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only function is directly executable")
    if int(public_grants) != 0:
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only function grants PUBLIC")
    cursor.execute("SELECT pg_get_functiondef(p.oid) FROM pg_proc AS p WHERE p.oid = to_regprocedure(%s)", (G8S_MODEL_TEXT_FINAL_FUNCTION,))
    function_row = cursor.fetchone()
    if function_row is None:
        raise MigrationApplyError("model_text_final_contract_invalid", "final-only function is absent")
    body = str(function_row[0]).lower()
    for token in ("seal_run_stream", "octet_length", "run_stream_model_final", "on conflict"):
        if token not in body:
            raise MigrationApplyError("model_text_final_contract_invalid", f"final-only function lacks {token}")
    for token in ("pg_advisory", "for update", "insert into v29_cordis.events"):
        if token in body:
            raise MigrationApplyError("model_text_final_contract_invalid", f"final-only function contains {token}")


G8S_NATIVE_SERVICE_STEP_VERSION = 31
G8S_NATIVE_SERVICE_STEP_NAME = "0031_cordis_native_service_v1"
G8S_NATIVE_SERVICE_STEP_SHA256 = "505ec736b804b39bc70f31e0899bfecee12c04ea1e5afe025fd336fb177bd842"
G8S_NATIVE_SERVICE_STEP_BYTES = 79536
G8S_NATIVE_SERVICE_TRIGGER = "native_guard_effect_settle"
G8S_NATIVE_SERVICE_TABLES = (
    "v29_cordis.native_service_approvals",
    "v29_cordis.native_service_qualification",
    "v29_cordis.native_service_descriptors",
    "v29_cordis.native_runtime_bindings",
    "v29_cordis.native_effect_bindings",
    "v29_cordis.native_settle_permits",
)
G8S_NATIVE_SERVICE_FUNCTIONS = (
    "v29_cordis.native_digest",
    "v29_cordis.native_effective_catalog",
    "v29_cordis.native_effective_catalog_digest",
    "v29_cordis.native_descriptor_valid",
    "v29_cordis.native_descriptor_manifest",
    "v29_cordis.native_descriptor_contracts",
    "v29_cordis.native_qualification_enabled",
    "v29_cordis.native_require_group",
    "v29_cordis.native_contribution_digest",
    "v29_cordis.native_service_approve_v1",
    "v29_cordis.native_service_qualification_v1",
    "v29_cordis.install_native_v1",
    "v29_cordis.native_binding_begin",
    "v29_cordis.native_binding_publish_ready",
    "v29_cordis.native_binding_revoke",
    "v29_cordis.native_binding_confirm_release",
    "v29_cordis.native_effect_bind",
    "v29_cordis.native_effect_settle",
    "v29_cordis.native_guard_effect_settle",
    "v29_cordis.native_binding_get_v1",
    "v29_cordis.native_effective_catalog_v1",
)
#: Frozen EXECUTE matrix of the narrow entries: role -> function signatures.
G8S_NATIVE_SERVICE_ENTRY_GRANTS = {
    "v29_cordis.native_service_approve_v1(bytea)": ("v29_loader_admin",),
    "v29_cordis.native_service_qualification_v1(bytea)": ("v29_loader_admin",),
    "v29_cordis.install_native_v1(bytea)": ("v29_loader_admin",),
    "v29_cordis.native_binding_begin(bytea)": ("v29_runtime",),
    "v29_cordis.native_binding_publish_ready(bytea)": ("v29_runtime",),
    "v29_cordis.native_binding_revoke(bytea)": ("v29_runtime",),
    "v29_cordis.native_binding_confirm_release(bytea)": ("v29_runtime",),
    "v29_cordis.native_effect_bind(bytea)": ("v29_runtime",),
    "v29_cordis.native_effect_settle(bytea)": ("v29_runtime",),
    "v29_cordis.native_binding_get_v1(bytea)": ("v29_runtime", "v29_readonly"),
    "v29_cordis.native_effective_catalog_v1(bytea)": ("v29_runtime", "v29_readonly"),
}
_G8S_NATIVE_SERVICE_ARTIFACT_KINDS = ("wasm_component", "process_invoke", "native_service")
_G8S_NATIVE_SERVICE_ALLOWED_INSERT_TARGETS = frozenset(
    {"v29_cordis.installs", "v29_cordis.fibers"} | set(G8S_NATIVE_SERVICE_TABLES)
)
_G8S_NATIVE_SERVICE_REQUIRED_TOKENS = (
    "ALTER TABLE v29_cordis.installs DROP CONSTRAINT installs_artifact_kind_closed;",
    "ALTER TABLE v29_cordis.installs ADD CONSTRAINT installs_artifact_kind_closed",
    "CHECK (artifact_kind IN ('wasm_component', 'process_invoke', 'native_service'));",
    "CREATE FUNCTION v29_cordis.native_effect_settle(request bytea) RETURNS bytea",
    "v_response:=v29_cordis.advance(v_effect,convert_to(v29_cordis.canonical_json(v_envelope),'UTF8'));",
    "CREATE FUNCTION v29_cordis.native_guard_effect_settle() RETURNS trigger",
    "CREATE TRIGGER native_guard_effect_settle",
    "BEFORE UPDATE ON v29_cordis.effects",
    "FOR EACH ROW EXECUTE FUNCTION v29_cordis.native_guard_effect_settle();",
    "PERFORM pg_advisory_xact_lock(24,1);",
)
_G8S_NATIVE_SERVICE_FORBIDDEN_TOKENS = (
    "DROP TABLE",
    "DROP FUNCTION",
    "DROP TRIGGER",
    "TRUNCATE",
    "CREATE OR REPLACE FUNCTION",
    "CREATE INDEX",
    "CREATE UNIQUE INDEX",
    "GRANT INSERT",
    "GRANT UPDATE",
    "GRANT DELETE",
    "GRANT TRUNCATE",
    "GRANT ALL",
    "TO PUBLIC",
    "UPDATE v29_cordis.effects",
    "UPDATE v29_cordis.installs",
    "UPDATE v29_cordis.fibers",
    "UPDATE v29_cordis.pins",
    "UPDATE v29_cordis.runs",
    "DELETE FROM v29_cordis.effects",
    "DELETE FROM v29_cordis.installs",
    "DELETE FROM v29_cordis.fibers",
    "DELETE FROM v29_cordis.pins",
    "DELETE FROM v29_cordis.runs",
    "INSERT INTO v29_cordis.effects",
    "INSERT INTO v29_cordis.pins",
    "INSERT INTO v29_cordis.runs",
    "INSERT INTO v29_migrations.schema_migrations",
)


def _function_span(sql: str, header: str) -> tuple[int, int]:
    start = sql.index(header)
    following = [position for position in (sql.find("\nCREATE FUNCTION ", start + 1),
                                          sql.find("\nALTER FUNCTION ", start + 1)) if position != -1]
    end = min(following) if following else len(sql)
    return start, end


def _validate_native_service_guarded_step(step: Any) -> None:
    """Closed guard for migration 31 (G10 N1 native_service lane).

    The step may add six tables, twenty-one functions, one settlement guard
    trigger on ``v29_cordis.effects`` and exactly one strict-superset CHECK
    replacement on ``v29_cordis.installs``.  It may insert its own install and
    install-fiber projection rows inside ``install_native_v1`` only; every other
    write to a frozen table, every grant to an unlisted role or to PUBLIC, every
    table/index DDL outside the declared six tables, and every bypass of the
    ``advance`` settlement delegation is refused.
    """

    if step.version != G8S_NATIVE_SERVICE_STEP_VERSION or step.name != G8S_NATIVE_SERVICE_STEP_NAME:
        raise MigrationApplyError("guard_artifact_invalid", "guarded native-service step identity is unsupported")
    if type(step.buffer) is not str or type(step.digest) is not str:
        raise MigrationApplyError("guard_artifact_invalid", "guarded native-service step buffer or digest is malformed")
    raw = step.buffer.encode("utf-8")
    actual = _sha256_text(step.buffer)
    if step.digest != actual:
        raise MigrationApplyError(
            "guard_artifact_invalid", "guarded native-service step digest does not cover its exact buffer"
        )
    if len(raw) != G8S_NATIVE_SERVICE_STEP_BYTES or actual != G8S_NATIVE_SERVICE_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "guarded native-service step bytes differ from the fixed pin")
    sql = step.buffer
    for token in _G8S_NATIVE_SERVICE_REQUIRED_TOKENS:
        if token not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 31 lacks {token}")
    for token in _G8S_NATIVE_SERVICE_FORBIDDEN_TOKENS:
        if token in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 31 contains forbidden {token}")
    check_functions = re.findall(r"^CREATE FUNCTION (v29_cordis\.[a-z_0-9]+)\(", sql, re.MULTILINE)
    if tuple(check_functions) != G8S_NATIVE_SERVICE_FUNCTIONS:
        raise MigrationApplyError("guard_artifact_invalid", f"step 31 function set differs: {check_functions}")
    check_tables = re.findall(r"^CREATE TABLE (v29_cordis\.[a-z_0-9]+) \(", sql, re.MULTILINE)
    if tuple(check_tables) != G8S_NATIVE_SERVICE_TABLES:
        raise MigrationApplyError("guard_artifact_invalid", f"step 31 table set differs: {check_tables}")
    if sql.count("CREATE TRIGGER ") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 31 must create exactly one trigger")
    if sql.count("CREATE TRIGGER " + G8S_NATIVE_SERVICE_TRIGGER) != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 31 trigger identity differs")
    for status_index, statement in enumerate(re.findall(r"^ALTER TABLE .*?;", sql, re.MULTILINE | re.DOTALL)):
        del status_index
        if statement.startswith("ALTER TABLE v29_cordis.installs DROP CONSTRAINT installs_artifact_kind_closed;"):
            continue
        if statement.startswith("ALTER TABLE v29_cordis.installs ADD CONSTRAINT installs_artifact_kind_closed"):
            continue
        match = re.fullmatch(r"ALTER TABLE (v29_cordis\.[a-z_0-9]+) OWNER TO v29_cordis_executor;", statement.strip(), re.DOTALL)
        if match is None or match.group(1) not in G8S_NATIVE_SERVICE_TABLES:
            raise MigrationApplyError(
                "guard_artifact_invalid", f"step 31 has an undeclared ALTER TABLE: {statement[:80]}"
            )
    if sql.count("ALTER TABLE v29_cordis.installs ") != 2:
        raise MigrationApplyError("guard_artifact_invalid", "step 31 may only replace the install artifact CHECK")
    insert_targets = re.findall(r"INSERT INTO\s+(v29_cordis\.[a-z_0-9]+)", sql)
    if any(target not in _G8S_NATIVE_SERVICE_ALLOWED_INSERT_TARGETS for target in insert_targets):
        raise MigrationApplyError("guard_artifact_invalid", f"step 31 inserts into a frozen table: {insert_targets}")
    update_targets = re.findall(r"UPDATE\s+(v29_cordis\.[a-z_0-9]+)", sql)
    if any(target not in G8S_NATIVE_SERVICE_TABLES for target in update_targets):
        raise MigrationApplyError("guard_artifact_invalid", f"step 31 updates a frozen table: {update_targets}")
    delete_targets = re.findall(r"DELETE FROM\s+(v29_cordis\.[a-z_0-9]+)", sql)
    if any(target not in G8S_NATIVE_SERVICE_TABLES for target in delete_targets):
        raise MigrationApplyError("guard_artifact_invalid", f"step 31 deletes from a frozen table: {delete_targets}")
    install_start, install_end = _function_span(sql, "CREATE FUNCTION v29_cordis.install_native_v1(")
    install_span = sql[install_start:install_end]
    for projection in ("INSERT INTO v29_cordis.installs(", "INSERT INTO v29_cordis.fibers("):
        if sql.count(projection) != 1 or projection not in install_span:
            raise MigrationApplyError(
                "guard_artifact_invalid", f"step 31 projection {projection} is not unique to install_native_v1"
            )
    settle_start, settle_end = _function_span(sql, "CREATE FUNCTION v29_cordis.native_effect_settle(")
    settle_span = sql[settle_start:settle_end]
    if settle_span.count("v29_cordis.advance(") != 1:
        raise MigrationApplyError("guard_artifact_invalid", "step 31 settle must delegate to advance exactly once")
    advisory = settle_span.index("pg_advisory_xact_lock(24,1)")
    row_locks = [position for position in (settle_span.find("FOR UPDATE"), settle_span.find("UPDATE v29_cordis.")) if position != -1]
    if not row_locks or advisory > min(row_locks):
        raise MigrationApplyError("guard_artifact_invalid", "step 31 settle advisory lock does not precede every row lock")
    grantees: dict[str, tuple[str, ...]] = {}
    for function, roles in re.findall(r"GRANT EXECUTE ON FUNCTION ([a-z_0-9.]+\(bytea\)) TO ([a-z_0-9, ]+);", sql):
        parsed = tuple(role.strip() for role in roles.split(","))
        if function in grantees:
            raise MigrationApplyError("guard_artifact_invalid", f"step 31 grants {function} more than once")
        grantees[function] = parsed
    if grantees != G8S_NATIVE_SERVICE_ENTRY_GRANTS:
        raise MigrationApplyError("guard_artifact_invalid", f"step 31 grant matrix differs: {grantees}")
    allowed_roles = {"v29_loader_admin", "v29_runtime", "v29_readonly"}
    if any(role not in allowed_roles for roles in grantees.values() for role in roles):
        raise MigrationApplyError("guard_artifact_invalid", "step 31 grants a role outside the controlled set")
    if sql.count("ALTER FUNCTION ") != len(G8S_NATIVE_SERVICE_FUNCTIONS):
        raise MigrationApplyError("guard_artifact_invalid", "step 31 does not pin every function owner")
    for kind in _G8S_NATIVE_SERVICE_ARTIFACT_KINDS:
        if "'" + kind + "'" not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 31 CHECK lacks artifact kind {kind}")


def _validate_native_service_marked_catalog(cursor: Any, step: Any) -> None:
    """Prove a marked step 31 really installed its tables, trigger, CHECK and ACL."""

    if step.version != G8S_NATIVE_SERVICE_STEP_VERSION:
        raise MigrationApplyError("native_service_contract_invalid", "marked native-service version is unsupported")
    for table in G8S_NATIVE_SERVICE_TABLES:
        cursor.execute("SELECT to_regclass(%s)", (table,))
        if cursor.fetchone()[0] is None:
            raise MigrationApplyError("native_service_contract_invalid", f"native-service table {table} is absent")
    for function in G8S_NATIVE_SERVICE_FUNCTIONS:
        cursor.execute(
            "SELECT count(*) FROM pg_proc p WHERE p.pronamespace='v29_cordis'::regnamespace AND p.proname=%s",
            (function.split(".")[1],),
        )
        if int(cursor.fetchone()[0]) == 0:
            raise MigrationApplyError("native_service_contract_invalid", f"native-service function {function} is absent")
    cursor.execute(
        """
        SELECT t.tgname, pg_get_triggerdef(t.oid), p.prosecdef, pg_get_userbyid(p.proowner), p.proconfig
          FROM pg_trigger AS t
          JOIN pg_class AS c ON c.oid = t.tgrelid
          JOIN pg_namespace AS n ON n.oid = c.relnamespace
          JOIN pg_proc AS p ON p.oid = t.tgfoid
         WHERE n.nspname='v29_cordis' AND c.relname='effects' AND t.tgname=%s AND NOT t.tgisinternal
        """,
        (G8S_NATIVE_SERVICE_TRIGGER,),
    )
    row = cursor.fetchone()
    if row is None:
        raise MigrationApplyError("native_service_contract_invalid", "native settlement guard trigger is absent")
    _name, definition, security_definer, owner, config = row
    if "BEFORE UPDATE ON v29_cordis.effects" not in str(definition):
        raise MigrationApplyError("native_service_contract_invalid", "native settlement guard is not an effects trigger")
    if security_definer is not True or owner != "v29_cordis_executor":
        raise MigrationApplyError("native_service_contract_invalid", "native settlement guard is not executor-owned definer")
    if tuple(config or ()) != ("search_path=pg_catalog, v29_cordis, pg_temp",):
        raise MigrationApplyError("native_service_contract_invalid", "native settlement guard search_path differs")
    cursor.execute(
        "SELECT pg_get_constraintdef(c.oid) FROM pg_constraint c "
        "WHERE c.conrelid='v29_cordis.installs'::regclass AND c.conname='installs_artifact_kind_closed'"
    )
    constraint = cursor.fetchone()
    if constraint is None:
        raise MigrationApplyError("native_service_contract_invalid", "install artifact-kind CHECK is absent")
    definition = str(constraint[0])
    for kind in _G8S_NATIVE_SERVICE_ARTIFACT_KINDS:
        if kind not in definition:
            raise MigrationApplyError("native_service_contract_invalid", f"artifact-kind CHECK lacks {kind}")
    for role, functions in (
        ("v29_loader_admin", [name for name, roles in G8S_NATIVE_SERVICE_ENTRY_GRANTS.items() if "v29_loader_admin" in roles]),
        ("v29_runtime", [name for name, roles in G8S_NATIVE_SERVICE_ENTRY_GRANTS.items() if "v29_runtime" in roles]),
        ("v29_readonly", [name for name, roles in G8S_NATIVE_SERVICE_ENTRY_GRANTS.items() if "v29_readonly" in roles]),
        ("v29_operator", []),
    ):
        for function in G8S_NATIVE_SERVICE_ENTRY_GRANTS:
            cursor.execute("SELECT has_function_privilege(%s, %s, 'EXECUTE')", (role, function))
            expected = function in functions
            if cursor.fetchone()[0] is not expected:
                raise MigrationApplyError(
                    "native_service_contract_invalid", f"native entry {function} ACL differs for {role}"
                )
    cursor.execute(
        """
        SELECT count(*) FROM pg_proc p
        CROSS JOIN aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
        WHERE p.pronamespace='v29_cordis'::regnamespace AND p.proname LIKE 'native%'
          AND acl.grantee=0
        """
    )
    if int(cursor.fetchone()[0]) != 0:
        raise MigrationApplyError("native_service_contract_invalid", "a native function grants PUBLIC")
    for role in ("v29_runtime", "v29_loader_admin", "v29_operator", "v29_readonly"):
        for table in G8S_NATIVE_SERVICE_TABLES:
            for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                cursor.execute("SELECT has_table_privilege(%s, %s, %s)", (role, table, privilege))
                if cursor.fetchone()[0] is not False:
                    raise MigrationApplyError(
                        "native_service_contract_invalid", f"{role} holds {privilege} on {table}"
                    )


def _validate_install_binding_guarded_step(step: Any) -> None:
    path = G5H_INSTALL_BINDING_GUARDED_MANIFEST_PATH
    if not path.is_file() or path.is_symlink():
        raise MigrationConfigurationError("G5H install binding manifest is absent")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("schema") != "v29-g5h-r2-install-artifact-ddl-manifest-v1":
        raise MigrationConfigurationError("G5H install binding manifest schema is unsupported")
    if manifest.get("version") != 23 or manifest.get("step_name") != G5H_INSTALL_BINDING_STEP_NAME:
        raise MigrationConfigurationError("G5H install binding manifest identity is unsupported")
    if manifest.get("step_sha256") != G5H_INSTALL_BINDING_STEP_SHA256 or manifest.get("step_bytes") != G5H_INSTALL_BINDING_STEP_BYTES:
        raise MigrationConfigurationError("G5H install binding manifest digest is unsupported")
    raw = step.buffer.encode("utf-8") if isinstance(step.buffer, str) else step.buffer
    if len(raw) != G5H_INSTALL_BINDING_STEP_BYTES or hashlib.sha256(raw).hexdigest() != G5H_INSTALL_BINDING_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "step 23 differs from the manifest")
    sql = raw.decode("utf-8")
    for token in ("CREATE TABLE v29_cordis.install_artifact_bindings",
                  "CREATE FUNCTION v29_cordis.harness_bind_install_artifact(request bytea)",
                  "CREATE FUNCTION v29_cordis.harness_identity_get_v2(request bytea)"):
        if token not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 23 lacks {token}")
    for forbidden in ("DROP TABLE", "DROP FUNCTION", "TRUNCATE", "CREATE TRIGGER"):
        if forbidden in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 23 contains forbidden {forbidden}")


G5H_R2_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "cordis" / "r2_prereq_ddl_manifest.json"
G5H_R2_GUARDED_STEP_VERSION = 22
G5H_R2_GUARDED_STEP_NAME = "0022_cordis_runtime_prerequisites"
G5H_R2_GUARDED_DEPENDS_ON = (7, 13, 16, 19, 21)
G5H_R2_GUARDED_STEP_SHA256 = "ce171a6799bf7c6a056444eede5f569371862eb3c8ec50273ef0875dbc2fa333"
G5H_R2_GUARDED_STEP_BYTES = 6150


def _validate_r2_guarded_step(step: Any) -> None:
    """Closed guard for migration 22 (runtime prerequisites)."""
    path = G5H_R2_GUARDED_MANIFEST_PATH
    if not path.is_file() or path.is_symlink():
        raise MigrationConfigurationError("G5H R2 manifest is absent")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MigrationConfigurationError("G5H R2 manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != "v29-g5h-r2-prereq-ddl-manifest-v1":
        raise MigrationConfigurationError("G5H R2 manifest schema is unsupported")
    if manifest.get("version") != G5H_R2_GUARDED_STEP_VERSION or manifest.get("step_name") != G5H_R2_GUARDED_STEP_NAME:
        raise MigrationConfigurationError("G5H R2 manifest identity is unsupported")
    if tuple(manifest.get("depends_on") or ()) != G5H_R2_GUARDED_DEPENDS_ON:
        raise MigrationConfigurationError("G5H R2 manifest depends_on is unsupported")
    if manifest.get("step_sha256") != G5H_R2_GUARDED_STEP_SHA256 or manifest.get("step_bytes") != G5H_R2_GUARDED_STEP_BYTES:
        raise MigrationConfigurationError("G5H R2 manifest digest is unsupported")
    raw = step.buffer.encode("utf-8") if isinstance(step.buffer, str) else step.buffer
    if len(raw) != G5H_R2_GUARDED_STEP_BYTES or hashlib.sha256(raw).hexdigest() != G5H_R2_GUARDED_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "step 22 differs from the manifest")
    sql = raw.decode("utf-8")
    for token in (
        "CREATE FUNCTION v29_cordis.run_stream_ensure(request bytea)",
        "CREATE FUNCTION v29_cordis.harness_identity_get(request bytea)",
        "GRANT EXECUTE ON FUNCTION v29_cordis.run_stream_ensure(bytea) TO v29_runtime",
        "GRANT EXECUTE ON FUNCTION v29_cordis.harness_identity_get(bytea) TO v29_runtime",
    ):
        if token not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 22 lacks {token}")
    for forbidden in ("DROP TABLE", "DROP FUNCTION", "TRUNCATE", "CREATE TRIGGER"):
        if forbidden in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 22 contains forbidden {forbidden}")


PARSER_V2_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "parser_ddl_manifest.json"
PARSER_V2_GUARDED_SCHEMA_ID = "v29-parser-v2-guarded-ddl-manifest-v1"
PARSER_V2_GUARDED_STEP_VERSION = 25
PARSER_V2_GUARDED_STEP_NAME = "0025_wasm_parser_v2"
PARSER_V2_GUARDED_DEPENDS_ON = (14,)
PARSER_V2_GUARDED_STEP_SHA256 = "f00865090d5024295f91c8e55282a1c983be00b88751f0495efc2446cffba04e"
PARSER_V2_GUARDED_STEP_BYTES = 26134
PARSER_V2_CURRENT_COORDINATE = "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0"
PARSER_V2_LEGACY_COORDINATE = "wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0"
PARSER_V2_CURRENT_CONTEXT_DIGEST = "cf9cdfa0535c9dff5d8f4a0af2b3a13320930c12fb48bd43b86a524e3942959b"
PARSER_V2_LEGACY_CONTEXT_DIGEST = "3fdd25bf1a224773603176c93c6ed80693a3fe5a6b6bcc6150a8ff08988b0700"
PARSER_V2_REPLACED_FUNCTIONS = (
    ("pgagent_wasm.record_rejection(text, text, text)", "CREATE OR REPLACE FUNCTION pgagent_wasm.record_rejection(artifact text, contract_id text, reason text)"),
    ("pgagent_wasm.artifact_admit(bytea)", "CREATE OR REPLACE FUNCTION pgagent_wasm.artifact_admit(envelope bytea)"),
    ("pgagent_wasm.expected_contract_register(bytea)", "CREATE OR REPLACE FUNCTION pgagent_wasm.expected_contract_register(envelope bytea)"),
    ("pgagent_wasm.artifact_admission_rules()", "CREATE OR REPLACE FUNCTION pgagent_wasm.artifact_admission_rules()"),
)
PARSER_V2_FROZEN_SURFACE = (
    ("v29/wasm/pgagent_wasm/sql/schema.sql", "c0dc9bf8e696b52dda8413eee704b554cb56a9163b522c5447fc4e50e99bada6", 91671),
    ("v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql", "d7598320ff5c7b1a5cca16bb34b63999a814a16e4a3150ead60dd946b2ed5574", 27291),
    ("v29/wasm/pgagent_wasm/sql/schema_v3_association_reads.sql", "be8d50589955f569814c75e2a54f84c6ed9cabdb8d5bd6102e223096078e1bcb", 807),
    ("v29/wasm/pgagent_wasm/ddl_manifest.json", "b55e079e17e1a0ea7c9efef594c16c329ec630373f8ef9558dcd78acbdce9c50", 3687),
    ("v29/wasm/pgagent_wasm/executor_ddl_manifest.json", "d0ba724905159f796d9053d408df9f1229c6029b8a9160dde4434fe81c6e0732", 4265),
)
PARSER_V2_CONSTRAINTS = (
    ("pgagent_wasm.expected_wit_contracts", "expected_wit_contracts_parser"),
    ("pgagent_wasm.artifact_admissions", "artifact_admissions_profile"),
    ("pgagent_wasm.artifact_admission_rejections", "artifact_admission_rejections_profile"),
    ("v29_cordis.wasm_artifact_approvals", "wasm_artifact_approvals_profile"),
    ("v29_cordis.wasm_artifact_approvals", "wasm_artifact_approvals_context"),
)


def _parser_v2_frozen_surface_ok() -> None:
    """Re-verify that no step 14/15/16 byte or guard manifest moved."""
    for relative, expected_digest, expected_bytes in PARSER_V2_FROZEN_SURFACE:
        path = PACKAGE_ROOT.parent / relative
        if not path.is_file() or path.is_symlink():
            raise MigrationConfigurationError(f"parser-v2 frozen surface is absent: {relative}")
        raw = path.read_bytes()
        if len(raw) != expected_bytes or hashlib.sha256(raw).hexdigest() != expected_digest:
            raise MigrationApplyError("guard_artifact_invalid", f"parser-v2 frozen surface changed: {relative}")


def _validate_parser_v2_guarded_step(step: Any) -> None:
    """Closed guard for migration 25 (wasm parser-v2 successor of the G5 chain)."""
    path = PARSER_V2_GUARDED_MANIFEST_PATH
    if not path.is_file() or path.is_symlink():
        raise MigrationConfigurationError("parser-v2 DDL manifest is absent")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MigrationConfigurationError("parser-v2 DDL manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != PARSER_V2_GUARDED_SCHEMA_ID:
        raise MigrationConfigurationError("parser-v2 DDL manifest schema is unsupported")
    if manifest.get("version") != PARSER_V2_GUARDED_STEP_VERSION or manifest.get("step_name") != PARSER_V2_GUARDED_STEP_NAME:
        raise MigrationConfigurationError("parser-v2 DDL manifest identity is unsupported")
    if tuple(manifest.get("depends_on") or ()) != PARSER_V2_GUARDED_DEPENDS_ON:
        raise MigrationConfigurationError("parser-v2 DDL manifest depends_on is unsupported")
    if manifest.get("step_sha256") != PARSER_V2_GUARDED_STEP_SHA256 or manifest.get("step_bytes") != PARSER_V2_GUARDED_STEP_BYTES:
        raise MigrationConfigurationError("parser-v2 DDL manifest digest is unsupported")
    parser = manifest.get("parser") or {}
    if not isinstance(parser, dict):
        raise MigrationConfigurationError("parser-v2 DDL manifest parser block is unsupported")
    if parser.get("current_coordinate") != PARSER_V2_CURRENT_COORDINATE:
        raise MigrationConfigurationError("parser-v2 DDL manifest current coordinate is unsupported")
    if parser.get("legacy_coordinate") != PARSER_V2_LEGACY_COORDINATE:
        raise MigrationConfigurationError("parser-v2 DDL manifest legacy coordinate is unsupported")
    if parser.get("current_admission_context_digest") != PARSER_V2_CURRENT_CONTEXT_DIGEST:
        raise MigrationConfigurationError("parser-v2 DDL manifest current admission context is unsupported")
    if parser.get("legacy_admission_context_digest") != PARSER_V2_LEGACY_CONTEXT_DIGEST:
        raise MigrationConfigurationError("parser-v2 DDL manifest legacy admission context is unsupported")
    frozen = manifest.get("frozen_surface")
    if not isinstance(frozen, list):
        raise MigrationConfigurationError("parser-v2 DDL manifest frozen surface is absent")
    recorded = tuple((entry.get("path"), entry.get("sha256"), entry.get("bytes")) for entry in frozen if isinstance(entry, dict))
    if recorded != PARSER_V2_FROZEN_SURFACE:
        raise MigrationConfigurationError("parser-v2 DDL manifest frozen surface is unsupported")
    constraints = manifest.get("constraints")
    if not isinstance(constraints, list):
        raise MigrationConfigurationError("parser-v2 DDL manifest constraints are absent")
    recorded_constraints = tuple((entry.get("table"), entry.get("name")) for entry in constraints if isinstance(entry, dict))
    if recorded_constraints != PARSER_V2_CONSTRAINTS:
        raise MigrationConfigurationError("parser-v2 DDL manifest constraints are unsupported")
    for entry in constraints:
        accepts = entry.get("accepts")
        if not isinstance(accepts, list) or len(accepts) != 2:
            raise MigrationConfigurationError("parser-v2 DDL manifest constraint acceptance is unsupported")
        for key in accepts:
            if key not in {"legacy_coordinate", "current_coordinate",
                           "legacy_admission_context_digest", "current_admission_context_digest"}:
                raise MigrationConfigurationError("parser-v2 DDL manifest constraint acceptance key is unsupported")
    required_tokens = manifest.get("required_sql_tokens")
    forbidden_tokens = manifest.get("forbidden_sql_tokens")
    if not isinstance(required_tokens, list) or not required_tokens or not isinstance(forbidden_tokens, list) or not forbidden_tokens:
        raise MigrationConfigurationError("parser-v2 DDL manifest token policy is absent")

    raw = step.buffer.encode("utf-8") if isinstance(step.buffer, str) else step.buffer
    if len(raw) != PARSER_V2_GUARDED_STEP_BYTES:
        raise MigrationApplyError("guard_artifact_invalid", "step 25 byte count differs from the manifest")
    if hashlib.sha256(raw).hexdigest() != PARSER_V2_GUARDED_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "step 25 digest differs from the manifest")
    sql = raw.decode("utf-8")
    if sql.count(PARSER_V2_CURRENT_COORDINATE) != parser.get("current_coordinate_occurrences"):
        raise MigrationApplyError("guard_artifact_invalid", "step 25 current parser coordinate occurrences differ from the manifest")
    if sql.count(PARSER_V2_LEGACY_COORDINATE) != parser.get("legacy_coordinate_occurrences"):
        raise MigrationApplyError("guard_artifact_invalid", "step 25 legacy parser coordinate occurrences differ from the manifest")
    for token in required_tokens:
        if token not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 25 lacks {token}")
    for token in forbidden_tokens:
        if token in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 25 contains forbidden {token}")
    for _signature, header in PARSER_V2_REPLACED_FUNCTIONS:
        if header not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 25 lacks {header}")
    _parser_v2_frozen_surface_ok()


def _validate_parser_v2_marked_catalog(cursor: Any, step: Any) -> None:
    """Assert the applied step 25 catalog state, not just its bytes."""
    del step
    for table, name in PARSER_V2_CONSTRAINTS:
        cursor.execute(
            "SELECT pg_get_constraintdef(c.oid) FROM pg_constraint AS c "
            "WHERE c.conrelid = to_regclass(%s) AND c.conname = %s",
            (table, name),
        )
        row = cursor.fetchone()
        if row is None:
            raise MigrationApplyError("guard_artifact_invalid", f"marked step 25 constraint {name} is absent")
        definition = str(row[0])
        if name == "wasm_artifact_approvals_context":
            wanted = (PARSER_V2_LEGACY_CONTEXT_DIGEST, PARSER_V2_CURRENT_CONTEXT_DIGEST)
        else:
            wanted = (PARSER_V2_LEGACY_COORDINATE, PARSER_V2_CURRENT_COORDINATE)
        for value in wanted:
            if value not in definition:
                raise MigrationApplyError("guard_artifact_invalid", f"marked step 25 constraint {name} lost {value}")
    cursor.execute("SELECT pg_get_functiondef(p.oid) FROM pg_proc AS p WHERE p.oid = to_regprocedure(%s)",
                   ("pgagent_wasm.artifact_admit(bytea)",))
    row = cursor.fetchone()
    if row is None:
        raise MigrationApplyError("object_missing", "marked step 25 artifact_admit is absent")
    definition = str(row[0])
    if PARSER_V2_CURRENT_COORDINATE not in definition or PARSER_V2_LEGACY_COORDINATE in definition:
        raise MigrationApplyError("guard_artifact_invalid", "marked step 25 artifact_admit does not enforce the current parser only")
    cursor.execute("SELECT pg_get_functiondef(p.oid) FROM pg_proc AS p WHERE p.oid = to_regprocedure(%s)",
                   ("pgagent_wasm.expected_contract_register(bytea)",))
    row = cursor.fetchone()
    if row is None:
        raise MigrationApplyError("object_missing", "marked step 25 expected_contract_register is absent")
    definition = str(row[0])
    if PARSER_V2_CURRENT_COORDINATE not in definition or PARSER_V2_LEGACY_COORDINATE in definition:
        raise MigrationApplyError("guard_artifact_invalid", "marked step 25 expected_contract_register does not enforce the current parser only")
    cursor.execute("SELECT convert_from(pgagent_wasm.artifact_admission_rules(), 'UTF8')")
    row = cursor.fetchone()
    if row is None:
        raise MigrationApplyError("object_missing", "marked step 25 artifact_admission_rules is absent")
    rules = str(row[0])
    if PARSER_V2_CURRENT_COORDINATE not in rules or PARSER_V2_LEGACY_COORDINATE in rules:
        raise MigrationApplyError("guard_artifact_invalid", "marked step 25 artifact_admission_rules reports a non-current parser")


HOST_IMPORT_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "host_import_ddl_manifest.json"
HOST_IMPORT_GUARDED_SCHEMA_ID = "v29-g7-host-import-ddl-manifest-v1"
HOST_IMPORT_GUARDED_STEP_VERSION = 26
HOST_IMPORT_GUARDED_STEP_NAME = "0026_wasm_host_import"
HOST_IMPORT_GUARDED_DEPENDS_ON = (15, 22, 23, 24, 25)
HOST_IMPORT_GUARDED_STEP_SHA256 = "d36ce7363bde09f31f3cf419bea23276ced5c38b06cdd365d6e88d4582dade2e"
HOST_IMPORT_GUARDED_STEP_BYTES = 47960
HOST_IMPORT_GUARDED_OWNER = "v29_wasm_extension_owner"
HOST_IMPORT_GUARDED_SEARCH_PATH = "pgagent_wasm, pg_catalog"
HOST_IMPORT_TABLES = (
    "pgagent_wasm.host_callback_registrations",
    "pgagent_wasm.host_import_policy",
    "pgagent_wasm.query_registrations",
    "pgagent_wasm.step_execution_links",
    "pgagent_wasm.step_query_logs",
)
HOST_IMPORT_FUNCTIONS = (
    ("pgagent_wasm.execute_host_step", "bytea", "bytea", "plpgsql", "v", True, "pgagent_wasm, pg_catalog", ("v29_wasm_executor",)),
    ("pgagent_wasm.host_callback_binding_digest", "(uuid,integer,text,text,text,text,text,timestamp with time zone)", "text", "sql", "i", True, "pgagent_wasm, pg_catalog", ()),
    ("pgagent_wasm.host_callback_register", "bytea", "bytea", "plpgsql", "v", True, "pgagent_wasm, pg_catalog", ("v29_loader_admin",)),
    ("pgagent_wasm.host_callback_revoke", "bytea", "bytea", "plpgsql", "v", True, "pgagent_wasm, pg_catalog", ("v29_loader_admin",)),
    ("pgagent_wasm.host_digest_text", "text", "text", "sql", "i", True, "pgagent_wasm, pg_catalog", ()),
    ("pgagent_wasm.host_envelope_document", "(bytea,text[])", "jsonb", "plpgsql", "i", True, "pgagent_wasm, pg_catalog", ()),
    ("pgagent_wasm.host_import_decision", "uuid", "bytea", "plpgsql", "s", True, "pgagent_wasm, pg_catalog", ()),
    ("pgagent_wasm.host_import_policy_publish", "bytea", "bytea", "plpgsql", "v", True, "pgagent_wasm, pg_catalog", ("v29_loader_admin",)),
    ("pgagent_wasm.host_import_policy_revoke", "bytea", "bytea", "plpgsql", "v", True, "pgagent_wasm, pg_catalog", ("v29_loader_admin",)),
    ("pgagent_wasm.host_query_register", "bytea", "bytea", "plpgsql", "v", True, "pgagent_wasm, pg_catalog", ("v29_loader_admin",)),
    ("pgagent_wasm.host_query_revoke", "bytea", "bytea", "plpgsql", "v", True, "pgagent_wasm, pg_catalog", ("v29_loader_admin",)),
)
HOST_IMPORT_FROZEN_SURFACE = (
    ("v29/wasm/pgagent_wasm/sql/schema.sql", "c0dc9bf8e696b52dda8413eee704b554cb56a9163b522c5447fc4e50e99bada6", 91671),
    ("v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql", "d7598320ff5c7b1a5cca16bb34b63999a814a16e4a3150ead60dd946b2ed5574", 27291),
    ("v29/wasm/pgagent_wasm/sql/schema_v3_association_reads.sql", "be8d50589955f569814c75e2a54f84c6ed9cabdb8d5bd6102e223096078e1bcb", 807),
    ("v29/wasm/pgagent_wasm/sql/schema_v4_parser.sql", "8250b23ee089de58aec1e03f50ee3a1c060ae7301bb5a256feb08219cee047e1", 26224),
    ("v29/wasm/pgagent_wasm/ddl_manifest.json", "b55e079e17e1a0ea7c9efef594c16c329ec630373f8ef9558dcd78acbdce9c50", 3687),
    ("v29/wasm/pgagent_wasm/executor_ddl_manifest.json", "d0ba724905159f796d9053d408df9f1229c6029b8a9160dde4434fe81c6e0732", 4265),
    ("v29/wasm/pgagent_wasm/parser_ddl_manifest.json", "0f4a3a67f2b0b88373fa47a6acbdcfe3084acb07ef16bc496338d8c41f08274c", 7171),
    ("v29/wasm/pgagent_wasm/pgagent_wasm.control", "c54dd46414f43c40d24650aa80eb522ae4fb29967e16f9dc7128abd723dc35eb", 241),
    ("v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.0.0.sql", "9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b", 758),
    ("v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.1.0.sql", "7d96934e5587f3d1d1b27a3af63ada7a89bbfdb370bd67136f26e865795fca96", 1908),
    ("v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.0.0--1.1.0.sql", "d92ee0013f61c90b4d6299bc33ee1fd43b981f92a396ce0bdaf9e8b8c449ec4e", 1061),
)
HOST_IMPORT_REQUIRED_TOKENS = (
    "CREATE TABLE pgagent_wasm.host_import_policy",
    "CREATE TABLE pgagent_wasm.host_callback_registrations",
    "CREATE TABLE pgagent_wasm.query_registrations",
    "CREATE TABLE pgagent_wasm.step_execution_links",
    "CREATE TABLE pgagent_wasm.step_query_logs",
    "CREATE FUNCTION pgagent_wasm.execute_host_step(payload bytea)",
    "GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_host_step(bytea) TO v29_wasm_executor",
    "GRANT EXECUTE ON FUNCTION pgagent_wasm.host_import_policy_publish(bytea) TO v29_loader_admin",
    "GRANT EXECUTE ON FUNCTION pgagent_wasm.host_import_policy_revoke(bytea) TO v29_loader_admin",
    "GRANT EXECUTE ON FUNCTION pgagent_wasm.host_callback_register(bytea) TO v29_loader_admin",
    "GRANT EXECUTE ON FUNCTION pgagent_wasm.host_callback_revoke(bytea) TO v29_loader_admin",
    "GRANT EXECUTE ON FUNCTION pgagent_wasm.host_query_register(bytea) TO v29_loader_admin",
    "GRANT EXECUTE ON FUNCTION pgagent_wasm.host_query_revoke(bytea) TO v29_loader_admin",
    "GRANT SELECT ON TABLE pgagent_wasm.host_import_policy TO v29_readonly",
    "GRANT SELECT ON TABLE pgagent_wasm.host_callback_registrations TO v29_readonly",
    "GRANT SELECT ON TABLE pgagent_wasm.query_registrations TO v29_readonly",
    "GRANT SELECT ON TABLE pgagent_wasm.step_execution_links TO v29_readonly",
    "GRANT SELECT ON TABLE pgagent_wasm.step_query_logs TO v29_readonly",
    "CREATE FUNCTION pgagent_wasm.host_import_decision(policy_id uuid)",
    "pg_advisory_xact_lock(829051026, hashtext('host_import_policy'))",
    "WHERE p.policy_id = host_import_decision.policy_id",
    "WHERE p.policy_id = wanted_policy",
    "reason_code', 'host_import_disabled'",
    "reason_code', 'production_activation_unavailable'",
    "reason_code', 'qualification_binding_incomplete'",
    "reason_code', 'host_native_unwired'",
    "to_regprocedure('pgagent_wasm._execute_host_step_native(bytea)')",
    "reason_code', 'query_caps_out_of_range'",
    "reason_code', 'invalid_host_contract'",
    "WHEN check_violation THEN",
)
HOST_IMPORT_FORBIDDEN_TOKENS = (
    "CREATE SCHEMA",
    "CREATE ROLE",
    "DROP TABLE",
    "DROP FUNCTION",
    "DROP SCHEMA",
    "DROP ROLE",
    "TRUNCATE TABLE",
    "TRUNCATE pgagent_wasm",
    "BEGIN;",
    "COMMIT;",
    "CREATE EXTENSION",
    "ALTER EXTENSION",
    "SET ROLE",
    "LANGUAGE c",
    "CREATE FUNCTION pgagent_wasm._execute_host_step_native",
    "INSERT INTO pgagent_wasm.host_import_policy SELECT",
    "GRANT INSERT",
    "GRANT UPDATE",
    "GRANT DELETE",
    "GRANT ALL",
    "GRANT v29_",
    "ALTER DEFAULT PRIVILEGES",
    "TO PUBLIC",
    "hashtext('host_import_policy:'",
)


HOST_IMPORT_NATIVE_MEMBER = '_execute_host_step_native'
# A syntactically valid root envelope that names a policy id no row can match:
# the entry must refuse with `host_import_disabled` before touching native.
HOST_IMPORT_ABSENT_POLICY_ID = "00000000-0000-0000-0000-000000000000"
HOST_IMPORT_CLOSED_PROBE = (
    b'{"policy_id":"' + HOST_IMPORT_ABSENT_POLICY_ID.encode("ascii") + b'"}'
)
HOST_IMPORT_SUCCESSOR_SCRIPTS = (
    "v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.1.0.sql",
    "v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.0.0--1.1.0.sql",
)


def _host_import_successor_script_acl_ok(text: str, relative: str) -> None:
    """The declared 1.1.0 native member must be owner-owned and PUBLIC-revoked."""
    declarations = text.count(f'CREATE  FUNCTION pgagent_wasm."{HOST_IMPORT_NATIVE_MEMBER}"')
    if declarations != 1:
        raise MigrationApplyError(
            "guard_artifact_invalid",
            f"{relative} declares the host native member {declarations} times",
        )
    owner = f"ALTER FUNCTION pgagent_wasm.{HOST_IMPORT_NATIVE_MEMBER}(bytea) OWNER TO {HOST_IMPORT_GUARDED_OWNER};"
    revoke = f"REVOKE ALL ON FUNCTION pgagent_wasm.{HOST_IMPORT_NATIVE_MEMBER}(bytea) FROM PUBLIC;"
    if owner not in text:
        raise MigrationApplyError("guard_artifact_invalid", f"{relative} does not pin the host member owner")
    if revoke not in text:
        raise MigrationApplyError("guard_artifact_invalid", f"{relative} does not revoke PUBLIC on the host member")
    if re.search(r"(?i)\bGRANT\b", text):
        raise MigrationApplyError("guard_artifact_invalid", f"{relative} grants a privilege")
    # `ALTER ... OWNER TO <role>` is ownership, not a grant; anything else that
    # names a grantee is a privilege widening and is rejected.
    grantees = [
        match.group(1)
        for match in re.finditer(r"(?im)^\s*(?:GRANT[^;]*?)\bTO\s+([a-z0-9_]+)", text)
    ]
    if grantees:
        raise MigrationApplyError("guard_artifact_invalid", f"{relative} names a grantee {grantees}")
    for forbidden in ("CREATE SCHEMA", "CREATE TABLE", "CREATE ROLE", "ALTER DEFAULT PRIVILEGES"):
        if forbidden in text:
            raise MigrationApplyError("guard_artifact_invalid", f"{relative} contains forbidden {forbidden}")


def _host_import_frozen_surface_ok() -> None:
    """Re-verify that no predecessor step byte, guard manifest or control moved."""
    for relative, expected_digest, expected_bytes in HOST_IMPORT_FROZEN_SURFACE:
        path = PACKAGE_ROOT.parent / relative
        if not path.is_file() or path.is_symlink():
            raise MigrationConfigurationError(f"host import frozen surface is absent: {relative}")
        raw = path.read_bytes()
        if len(raw) != expected_bytes or hashlib.sha256(raw).hexdigest() != expected_digest:
            raise MigrationApplyError("guard_artifact_invalid", f"host import frozen surface changed: {relative}")
    for relative in HOST_IMPORT_SUCCESSOR_SCRIPTS:
        path = PACKAGE_ROOT.parent / relative
        if not path.is_file() or path.is_symlink():
            raise MigrationConfigurationError(f"host import successor script is absent: {relative}")
        _host_import_successor_script_acl_ok(path.read_text(encoding="utf-8"), relative)


def _host_import_manifest_witness() -> dict[str, Any]:
    path = HOST_IMPORT_GUARDED_MANIFEST_PATH
    if not path.is_file() or path.is_symlink():
        raise MigrationConfigurationError("host import DDL manifest is absent")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MigrationConfigurationError("host import DDL manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != HOST_IMPORT_GUARDED_SCHEMA_ID:
        raise MigrationConfigurationError("host import DDL manifest schema is unsupported")
    if manifest.get("version") != HOST_IMPORT_GUARDED_STEP_VERSION or manifest.get("step_name") != HOST_IMPORT_GUARDED_STEP_NAME:
        raise MigrationConfigurationError("host import DDL manifest identity is unsupported")
    if tuple(manifest.get("depends_on") or ()) != HOST_IMPORT_GUARDED_DEPENDS_ON:
        raise MigrationConfigurationError("host import DDL manifest depends_on is unsupported")
    if manifest.get("step_sha256") != HOST_IMPORT_GUARDED_STEP_SHA256 or manifest.get("step_bytes") != HOST_IMPORT_GUARDED_STEP_BYTES:
        raise MigrationConfigurationError("host import DDL manifest digest is unsupported")
    if manifest.get("owner") != HOST_IMPORT_GUARDED_OWNER or manifest.get("search_path") != HOST_IMPORT_GUARDED_SEARCH_PATH:
        raise MigrationConfigurationError("host import DDL manifest owner or search_path is unsupported")
    tables = manifest.get("tables")
    if not isinstance(tables, list) or tuple(tables) != HOST_IMPORT_TABLES:
        raise MigrationConfigurationError("host import DDL manifest table inventory is unsupported")
    functions = manifest.get("functions")
    if not isinstance(functions, list):
        raise MigrationConfigurationError("host import DDL manifest function inventory is absent")
    recorded = []
    for entry in functions:
        if not isinstance(entry, dict):
            raise MigrationConfigurationError("host import DDL manifest function entry is malformed")
        recorded.append((
            entry.get("name"),
            entry.get("arguments"),
            entry.get("returns"),
            entry.get("language"),
            entry.get("volatility"),
            entry.get("security_definer"),
            entry.get("search_path"),
            tuple(entry.get("execute_grantees") or ()),
        ))
    if tuple(recorded) != HOST_IMPORT_FUNCTIONS:
        raise MigrationConfigurationError("host import DDL manifest function inventory is unsupported")
    frozen = manifest.get("frozen_surface")
    if not isinstance(frozen, list):
        raise MigrationConfigurationError("host import DDL manifest frozen surface is absent")
    recorded_frozen = tuple(
        (entry.get("path"), entry.get("sha256"), entry.get("bytes")) for entry in frozen if isinstance(entry, dict)
    )
    if recorded_frozen != HOST_IMPORT_FROZEN_SURFACE:
        raise MigrationConfigurationError("host import DDL manifest frozen surface is unsupported")
    for key in ("required_sql_tokens", "forbidden_sql_tokens"):
        value = manifest.get(key)
        if not isinstance(value, list) or not value:
            raise MigrationConfigurationError(f"host import DDL manifest {key} policy is absent")
    if tuple(manifest["required_sql_tokens"]) != HOST_IMPORT_REQUIRED_TOKENS:
        raise MigrationConfigurationError("host import DDL manifest required token policy is unsupported")
    if tuple(manifest["forbidden_sql_tokens"]) != HOST_IMPORT_FORBIDDEN_TOKENS:
        raise MigrationConfigurationError("host import DDL manifest forbidden token policy is unsupported")
    return manifest


def _validate_host_admission_guarded_step(step: Any) -> None:
    """Guard the additive step-27 host admission/approval successor."""
    if step.version != 27 or step.name != "0027_wasm_host_admission":
        raise MigrationApplyError("guard_artifact_invalid", "unexpected host admission guarded step identity")
    text = step.buffer
    required = (
        "v29-wasm-host-admission-profile-v1",
        "pgagent:fiber-host@1.1.0#fiber",
        "host_admission_context_digest",
        "host_section_digest",
        "CREATE OR REPLACE FUNCTION pgagent_wasm.artifact_admit",
        "CREATE OR REPLACE FUNCTION pgagent_wasm.admission_binding",
        "wasm_artifact_approvals_context",
        "REVOKE ALL ON FUNCTION pgagent_wasm.host_admission_context_digest",
        "REVOKE ALL ON FUNCTION pgagent_wasm.host_section_digest",
    )
    for token in required:
        if token not in text:
            raise MigrationApplyError("guard_artifact_invalid", f"host admission token missing: {token}")
    for token in ("CREATE EXTENSION", "ALTER EXTENSION", "DROP TABLE", "GRANT ALL", "TO PUBLIC"):
        if token in text:
            raise MigrationApplyError("guard_artifact_invalid", f"host admission forbidden token: {token}")
    _host_import_frozen_surface_ok()


def _validate_host_identity_guarded_step(step: Any) -> None:
    """Guard the additive step-28 execution identity successor."""
    if step.version != 28 or step.name != "0028_wasm_host_identity":
        raise MigrationApplyError("guard_artifact_invalid", "unexpected host identity guarded step identity")
    text = step.buffer
    required = (
        "CREATE FUNCTION pgagent_wasm.host_execution_identity_get(request bytea)",
        "GRANT EXECUTE ON FUNCTION pgagent_wasm.host_execution_identity_get(bytea) TO v29_wasm_extension_owner",
        "pins.consumer_run_id",
        "episodes.epoch",
        "pg_backend_pid()",
        "v29_cordis.harness_identity_get",
        "attempt_mismatch",
        "pin_identity_mismatch",
    )
    for token in required:
        if token not in text:
            raise MigrationApplyError("guard_artifact_invalid", f"host identity token missing: {token}")
    for token in ("CREATE EXTENSION", "ALTER EXTENSION", "DROP TABLE", "GRANT ALL", "TO PUBLIC"):
        if token in text:
            raise MigrationApplyError("guard_artifact_invalid", f"host identity forbidden token: {token}")
    _host_import_frozen_surface_ok()


def _validate_host_import_guarded_step(step: Any) -> None:
    """Closed guard for migration 26 (additive, default-closed host import catalog)."""
    manifest = _host_import_manifest_witness()
    raw = step.buffer.encode("utf-8") if isinstance(step.buffer, str) else step.buffer
    if len(raw) != HOST_IMPORT_GUARDED_STEP_BYTES:
        raise MigrationApplyError("guard_artifact_invalid", "step 26 byte count differs from the manifest")
    if hashlib.sha256(raw).hexdigest() != HOST_IMPORT_GUARDED_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "step 26 digest differs from the manifest")
    sql = raw.decode("utf-8")
    normalized = _normalize_sql(sql)
    if len(re.findall(r"(?i)\bCREATE\s+TABLE\b", normalized)) != len(HOST_IMPORT_TABLES):
        raise MigrationApplyError("guard_artifact_invalid", "step 26 table count differs from the manifest")
    observed_tables = tuple(sorted(
        match.group(1).lower() for match in re.finditer(r"(?i)\bCREATE\s+TABLE\s+((?:pgagent_wasm|v29_cordis)\.[a-z_][a-z0-9_]*)", sql)
    ))
    if observed_tables != HOST_IMPORT_TABLES:
        raise MigrationApplyError("guard_artifact_invalid", f"step 26 tables were {observed_tables}")
    if len(re.findall(r"(?i)\bCREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\b", normalized)) != len(HOST_IMPORT_FUNCTIONS):
        raise MigrationApplyError("guard_artifact_invalid", "step 26 function count differs from the manifest")
    for name, _arguments, _returns, _language, _volatility, _secdef, _path, _grantees in HOST_IMPORT_FUNCTIONS:
        header = f"CREATE FUNCTION {name}("
        if header not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 26 lacks {header}")
        if f"ALTER FUNCTION {name}(" not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 26 does not restate owner for {name}")
        if f"REVOKE ALL ON FUNCTION {name}(" not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 26 does not revoke PUBLIC on {name}")
    for token in HOST_IMPORT_REQUIRED_TOKENS:
        if token not in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 26 lacks {token}")
    for token in HOST_IMPORT_FORBIDDEN_TOKENS:
        if token in sql:
            raise MigrationApplyError("guard_artifact_invalid", f"step 26 contains forbidden {token}")
    if "public.digest(" not in sql:
        raise MigrationApplyError("guard_artifact_invalid", "step 26 does not use the pinned digest helper")
    if "ALTER DEFAULT PRIVILEGES" in sql:
        raise MigrationApplyError("guard_artifact_invalid", "step 26 repeats a global default-privilege edit")
    shared_lock = "pg_advisory_xact_lock(829051026, hashtext('host_import_policy'))"
    lock_sites = sql.count(shared_lock)
    if lock_sites != 3:
        raise MigrationApplyError(
            "guard_artifact_invalid",
            f"step 26 must serialize entry, publish and revoke on one shared advisory key, saw {lock_sites}",
        )
    if "hashtext('host_import_policy:'" in sql:
        raise MigrationApplyError(
            "guard_artifact_invalid",
            "step 26 uses a policy-scoped advisory key that does not serialize against publish/revoke",
        )
    if sql.count("WHEN check_violation THEN") != len(HOST_IMPORT_FUNCTIONS) - 5:
        raise MigrationApplyError("guard_artifact_invalid", "step 26 does not close every registrar CHECK violation")
    _host_import_frozen_surface_ok()
    return manifest


def _validate_host_import_marked_catalog(cursor: Any, step: Any) -> None:
    """Assert the applied step 26 catalog state: objects, ACL, owner, and default closure."""
    del step
    for table in HOST_IMPORT_TABLES:
        cursor.execute("SELECT to_regclass(%s)", (table,))
        if cursor.fetchone()[0] is None:
            raise MigrationApplyError("object_missing", f"marked step 26 table {table} is absent")
    cursor.execute(
        "SELECT count(*) FROM pgagent_wasm.host_import_policy"
    )
    if cursor.fetchone()[0] != 0:
        raise MigrationApplyError("guard_artifact_invalid", "marked step 26 inserted a host import policy row")
    for name, arguments, returns, language, volatility, secdef, search_path, grantees in HOST_IMPORT_FUNCTIONS:
        if isinstance(arguments, str) and arguments.startswith("("):
            identity = f"{name}{arguments}"
        elif arguments:
            identity = f"{name}({arguments})"
        else:
            identity = f"{name}()"
        cursor.execute(
            """
            SELECT pg_get_userbyid(p.proowner), p.prosecdef, p.provolatile, l.lanname,
                   pg_get_function_result(p.oid), array_to_string(p.proconfig, ',')
            FROM pg_proc AS p JOIN pg_language AS l ON l.oid = p.prolang
            WHERE p.oid = to_regprocedure(%s)
            """,
            (identity,),
        )
        row = cursor.fetchone()
        if row is None:
            raise MigrationApplyError("object_missing", f"marked step 26 function {identity} is absent")
        owner, observed_secdef, observed_volatility, observed_language, observed_returns, config = row
        if owner != HOST_IMPORT_GUARDED_OWNER:
            raise MigrationApplyError("guard_artifact_invalid", f"marked step 26 function {identity} owner is {owner}")
        if bool(observed_secdef) is not secdef:
            raise MigrationApplyError("guard_artifact_invalid", f"marked step 26 function {identity} security definer drifted")
        if observed_volatility != volatility or observed_language != language:
            raise MigrationApplyError("guard_artifact_invalid", f"marked step 26 function {identity} language or volatility drifted")
        if observed_returns != returns:
            raise MigrationApplyError("guard_artifact_invalid", f"marked step 26 function {identity} return type drifted")
        if search_path not in str(config):
            raise MigrationApplyError("guard_artifact_invalid", f"marked step 26 function {identity} search_path drifted")
        cursor.execute(
            """
            SELECT count(*) FROM pg_proc AS p
            CROSS JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) AS acl
            WHERE p.oid = to_regprocedure(%s) AND acl.grantee = 0
            """,
            (identity,),
        )
        if cursor.fetchone()[0] != 0:
            raise MigrationApplyError("guard_artifact_invalid", f"marked step 26 function {identity} grants PUBLIC")
        for grantee in grantees:
            cursor.execute(
                "SELECT has_function_privilege(%s, p.oid, 'EXECUTE') FROM pg_proc AS p WHERE p.oid = to_regprocedure(%s)",
                (grantee, identity),
            )
            if cursor.fetchone()[0] is not True:
                raise MigrationApplyError("guard_artifact_invalid", f"marked step 26 function {identity} lacks {grantee} EXECUTE")
        for role in ("v29_runtime", "v29_readonly", "v29_cordis_executor"):
            if role in grantees:
                continue
            cursor.execute(
                "SELECT has_function_privilege(%s, p.oid, 'EXECUTE') FROM pg_proc AS p WHERE p.oid = to_regprocedure(%s)",
                (role, identity),
            )
            if cursor.fetchone()[0] is not False:
                raise MigrationApplyError("guard_artifact_invalid", f"marked step 26 function {identity} grants {role}")
    for table in HOST_IMPORT_TABLES:
        cursor.execute(
            """
            SELECT has_table_privilege('v29_readonly', %s, 'SELECT'),
                   has_table_privilege('v29_wasm_executor', %s, 'INSERT'),
                   has_table_privilege('v29_wasm_executor', %s, 'UPDATE'),
                   has_table_privilege('v29_wasm_executor', %s, 'DELETE'),
                   has_table_privilege('v29_wasm_executor', %s, 'TRUNCATE'),
                   has_table_privilege('v29_loader_admin', %s, 'INSERT'),
                   has_table_privilege('v29_loader_admin', %s, 'UPDATE'),
                   has_table_privilege('v29_loader_admin', %s, 'TRUNCATE'),
                   has_table_privilege('v29_runtime', %s, 'INSERT'),
                   has_table_privilege('v29_runtime', %s, 'UPDATE'),
                   has_table_privilege('v29_runtime', %s, 'DELETE'),
                   has_table_privilege('v29_runtime', %s, 'TRUNCATE'),
                   has_table_privilege('v29_cordis_executor', %s, 'INSERT'),
                   has_table_privilege('v29_cordis_executor', %s, 'UPDATE'),
                   has_table_privilege('v29_cordis_executor', %s, 'DELETE'),
                   has_table_privilege('v29_cordis_executor', %s, 'TRUNCATE')
            """,
            (table,) * 16,
        )
        row = cursor.fetchone()
        if row[0] is not True:
            raise MigrationApplyError("guard_artifact_invalid", f"marked step 26 table {table} lacks readonly SELECT")
        if any(row[1:]):
            granted = [name for name, value in zip(
                ("executor INSERT", "executor UPDATE", "executor DELETE", "executor TRUNCATE",
                 "loader INSERT", "loader UPDATE", "loader TRUNCATE",
                 "runtime INSERT", "runtime UPDATE", "runtime DELETE", "runtime TRUNCATE",
                 "cordis INSERT", "cordis UPDATE", "cordis DELETE", "cordis TRUNCATE"),
                row[1:],
            ) if value]
            raise MigrationApplyError(
                "guard_artifact_invalid",
                f"marked step 26 table {table} grants table DML: {granted}",
            )
    cursor.execute("SELECT to_regprocedure('pgagent_wasm._execute_host_step_native(bytea)')")
    if cursor.fetchone()[0] is not None:
        raise MigrationApplyError("guard_artifact_invalid", "step 26 installed a host native symbol")
    cursor.execute("SELECT convert_from(pgagent_wasm.execute_host_step(%s::bytea), 'UTF8')", (HOST_IMPORT_CLOSED_PROBE,))
    response = json.loads(cursor.fetchone()[0])
    if response.get("disposition") != "refused" or response.get("reason_code") != "host_import_disabled":
        raise MigrationApplyError("guard_artifact_invalid", f"marked step 26 host entry is not default closed: {response}")
    cursor.execute("SELECT convert_from(pgagent_wasm.execute_host_step('\\x7b7d'::bytea), 'UTF8')")
    malformed = json.loads(cursor.fetchone()[0])
    if malformed.get("reason_code") != "malformed_envelope":
        raise MigrationApplyError("guard_artifact_invalid", f"marked step 26 accepts a payload without policy_id: {malformed}")


G5H_CLEANUP_DEBT_GUARDED_SCHEMA_ID = "v29-g5h-cleanup-debt-ddl-manifest-v1"
G5H_CLEANUP_DEBT_GUARDED_STEP_VERSION = 20
G5H_CLEANUP_DEBT_GUARDED_STEP_NAME = "0020_cordis_cleanup_debt"
G5H_CLEANUP_DEBT_GUARDED_OWNER = "v29_cordis_executor"
G5H_CLEANUP_DEBT_GUARDED_DEPENDS_ON = (7, 13, 19)
G5H_CLEANUP_DEBT_GUARDED_SEARCH_PATH = "pg_catalog,v29_cordis,pg_temp"
G5H_CLEANUP_DEBT_GUARDED_STEP_SHA256 = "ac291b90913a7572d3a352f121a9e015dcfcf8e309a76d132075071ef3e66949"
_G5H_CLEANUP_DEBT_MANIFEST_KEYS = frozenset({
    "schema", "version", "step_name", "depends_on", "step_sha256", "step_bytes",
    "owner", "search_path", "functions", "acl", "request", "response",
    "forbidden_objects",
})
_G5H_CLEANUP_DEBT_FUNCTION_KEYS = frozenset({
    "name", "signature", "create", "returns", "language", "volatility",
    "security_definer", "search_path",
})
_G5H_CLEANUP_DEBT_ACL_KEYS = frozenset({"name", "signature", "revoke_public", "execute_grantees"})
_G5H_CLEANUP_DEBT_FUNCTION_NAME = "v29_cordis.harness_record_cleanup_debt"
_G5H_CLEANUP_DEBT_SIGNATURE = "harness_record_cleanup_debt(bytea)"
_G5H_CLEANUP_DEBT_EXPECTED_FUNCTIONS = (
    {
        "name": _G5H_CLEANUP_DEBT_FUNCTION_NAME,
        "signature": _G5H_CLEANUP_DEBT_SIGNATURE,
        "create": "create",
        "returns": "bytea",
        "language": "plpgsql",
        "volatility": "volatile",
        "security_definer": True,
        "search_path": G5H_CLEANUP_DEBT_GUARDED_SEARCH_PATH,
    },
)
_G5H_CLEANUP_DEBT_EXPECTED_ACL = (
    {
        "name": _G5H_CLEANUP_DEBT_FUNCTION_NAME,
        "signature": _G5H_CLEANUP_DEBT_SIGNATURE,
        "revoke_public": True,
        "execute_grantees": ["v29_runtime"],
    },
)
_G5H_CLEANUP_DEBT_EXPECTED_REQUEST = {
    "keys": (
        "v", "episode_id", "fiber_id", "effect_id", "contribution_id",
        "contribution_seq", "reason_code", "evidence_digest",
    ),
    "reason_codes": ("teardown_failed", "cleanup_unknown"),
}
_G5H_CLEANUP_DEBT_EXPECTED_RESPONSE = {
    "dispositions": ("created", "existing", "refused"),
    "keys": ("v", "disposition", "debt_id", "reason"),
}
_G5H_CLEANUP_DEBT_EXPECTED_FORBIDDEN = (
    "table", "trigger", "index", "schema", "role", "sequence", "type", "drop", "truncate",
)


def _g5h_cleanup_debt_expected_function_map() -> dict[tuple[str, tuple[str, ...]], dict[str, Any]]:
    return {
        _g5h_episode_function_key(entry["name"], _g5h_episode_signature_types(entry["signature"])): dict(entry)
        for entry in _G5H_CLEANUP_DEBT_EXPECTED_FUNCTIONS
    }


def _g5h_cleanup_debt_expected_acl_map() -> dict[tuple[str, tuple[str, ...]], dict[str, Any]]:
    return {
        _g5h_episode_function_key(entry["name"], _g5h_episode_signature_types(entry["signature"])): dict(entry)
        for entry in _G5H_CLEANUP_DEBT_EXPECTED_ACL
    }


def _load_cleanup_debt_guarded_manifest() -> dict[str, Any]:
    """Load the closed G5H H4-00 cleanup debt DDL manifest."""
    path = G5H_CLEANUP_DEBT_GUARDED_MANIFEST_PATH
    if not path.is_file() or path.is_symlink():
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest is absent")
    try:
        manifest = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_g5h_episode_strict_json_object,
            parse_constant=_g5h_episode_reject_json_constant,
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or set(manifest) != _G5H_CLEANUP_DEBT_MANIFEST_KEYS:
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest field set is unsupported")
    if manifest["schema"] != G5H_CLEANUP_DEBT_GUARDED_SCHEMA_ID:
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest schema is unsupported")
    if type(manifest["version"]) is not int or manifest["version"] != G5H_CLEANUP_DEBT_GUARDED_STEP_VERSION:
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest version is not 20")
    if manifest["step_name"] != G5H_CLEANUP_DEBT_GUARDED_STEP_NAME:
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest step name is unsupported")
    depends_on = manifest["depends_on"]
    if (
        not isinstance(depends_on, list)
        or any(type(item) is not int for item in depends_on)
        or tuple(depends_on) != G5H_CLEANUP_DEBT_GUARDED_DEPENDS_ON
    ):
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest depends_on is unsupported")
    if type(manifest["step_sha256"]) is not str or re.fullmatch(r"[0-9a-f]{64}", manifest["step_sha256"]) is None:
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest step digest is malformed")
    if manifest["step_sha256"] != G5H_CLEANUP_DEBT_GUARDED_STEP_SHA256:
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest step digest differs from the fixed pin")
    if type(manifest["step_bytes"]) is not int or manifest["step_bytes"] <= 0:
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest byte count is malformed")
    if manifest["owner"] != G5H_CLEANUP_DEBT_GUARDED_OWNER:
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest owner is not the cordis executor")
    if manifest["search_path"] != G5H_CLEANUP_DEBT_GUARDED_SEARCH_PATH:
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest search_path is unsupported")

    functions = manifest["functions"]
    if not isinstance(functions, list) or len(functions) != len(_G5H_CLEANUP_DEBT_EXPECTED_FUNCTIONS):
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest function count is unsupported")
    function_map: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    for entry in functions:
        if not isinstance(entry, dict) or set(entry) != _G5H_CLEANUP_DEBT_FUNCTION_KEYS:
            raise MigrationConfigurationError("G5H cleanup debt DDL manifest function entry shape is unsupported")
        for key in ("name", "signature", "create", "returns", "language", "volatility", "search_path"):
            if type(entry[key]) is not str or not entry[key]:
                raise MigrationConfigurationError("G5H cleanup debt DDL manifest function attribute is malformed")
        if type(entry["security_definer"]) is not bool:
            raise MigrationConfigurationError("G5H cleanup debt DDL manifest function security flag is malformed")
        function_key = _g5h_episode_function_key(entry["name"], _g5h_episode_signature_types(entry["signature"]))
        if function_key in function_map:
            raise MigrationConfigurationError("G5H cleanup debt DDL manifest repeats a function")
        function_map[function_key] = dict(entry)
    if function_map != _g5h_cleanup_debt_expected_function_map():
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest functions differ from the pinned contract")

    acl = manifest["acl"]
    if not isinstance(acl, list) or len(acl) != len(_G5H_CLEANUP_DEBT_EXPECTED_ACL):
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest acl count is unsupported")
    acl_map: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    for entry in acl:
        if not isinstance(entry, dict) or set(entry) != _G5H_CLEANUP_DEBT_ACL_KEYS:
            raise MigrationConfigurationError("G5H cleanup debt DDL manifest acl entry shape is unsupported")
        if type(entry["name"]) is not str or type(entry["signature"]) is not str:
            raise MigrationConfigurationError("G5H cleanup debt DDL manifest acl entry is malformed")
        if type(entry["revoke_public"]) is not bool:
            raise MigrationConfigurationError("G5H cleanup debt DDL manifest acl revoke flag is malformed")
        grantees = entry["execute_grantees"]
        if (
            not isinstance(grantees, list)
            or any(type(grantee) is not str or re.fullmatch(r"v29_[a-z_][a-z0-9_]*", grantee) is None for grantee in grantees)
            or len(set(grantees)) != len(grantees)
        ):
            raise MigrationConfigurationError("G5H cleanup debt DDL manifest acl grantees are malformed")
        acl_key = _g5h_episode_function_key(entry["name"], _g5h_episode_signature_types(entry["signature"]))
        if acl_key in acl_map:
            raise MigrationConfigurationError("G5H cleanup debt DDL manifest repeats an acl entry")
        acl_map[acl_key] = dict(entry)
    if acl_map != _g5h_cleanup_debt_expected_acl_map():
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest acl differs from the pinned contract")

    for key, expected in (
        ("request", _G5H_CLEANUP_DEBT_EXPECTED_REQUEST),
        ("response", _G5H_CLEANUP_DEBT_EXPECTED_RESPONSE),
    ):
        value = manifest[key]
        if not isinstance(value, dict) or set(value) != set(expected):
            raise MigrationConfigurationError(f"G5H cleanup debt DDL manifest {key} shape is unsupported")
        for field, expected_value in expected.items():
            observed = value[field]
            if not isinstance(observed, list) or any(type(item) is not str for item in observed):
                raise MigrationConfigurationError(f"G5H cleanup debt DDL manifest {key}.{field} is malformed")
            if tuple(observed) != expected_value:
                raise MigrationConfigurationError(f"G5H cleanup debt DDL manifest {key}.{field} differs from the pinned contract")

    forbidden = manifest["forbidden_objects"]
    if not isinstance(forbidden, list) or any(type(item) is not str for item in forbidden):
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest forbidden_objects is malformed")
    if tuple(forbidden) != _G5H_CLEANUP_DEBT_EXPECTED_FORBIDDEN:
        raise MigrationConfigurationError("G5H cleanup debt DDL manifest forbidden_objects differs from the pinned contract")
    return manifest


def _g5h_cleanup_debt_validate_function_body(body: str) -> None:
    stripped = _strip_sql_comments(body)
    if re.search(r"\b(?:DELETE|TRUNCATE|CREATE|ALTER|DROP|GRANT|REVOKE|EXECUTE|COPY|MERGE)\b", stripped, re.IGNORECASE):
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function body contains forbidden DDL or DML")
    insert_targets = re.findall(r"\bINSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_.]*)", stripped, re.IGNORECASE)
    update_targets = re.findall(r"\bUPDATE\s+([A-Za-z_][A-Za-z0-9_.]*)", stripped, re.IGNORECASE)
    if any(target.lower() != "v29_cordis.debts" for target in insert_targets):
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function writes an undeclared table")
    if update_targets:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function updates an undeclared table")
    if len(re.findall(r"\bINSERT\b", stripped, re.IGNORECASE)) != len(insert_targets):
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function has an unsupported INSERT form")
    if not insert_targets:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function lacks its debt insert")
    if re.search(r"\bpg_advisory\w*", stripped, re.IGNORECASE):
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function takes an advisory lock")
    allowed_relations = frozenset({
        "v29_cordis.episodes", "v29_cordis.contributions", "v29_cordis.effects",
        "v29_cordis.runs", "v29_cordis.debts",
    })
    allowed_helpers = frozenset({
        "v29_cordis.respond", "v29_cordis.canonical_json", "v29_cordis.exact_keys",
        "v29_cordis.json_text", "v29_cordis.json_uuid", "v29_cordis.json_int",
        "v29_cordis.json_hex64", "v29_cordis.principal_id",
    })
    for relation in re.findall(r"\bv29_cordis\.([A-Za-z_][A-Za-z0-9_]*)", stripped):
        name = "v29_cordis." + relation.lower()
        if name in allowed_relations or name in allowed_helpers:
            continue
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function references an undeclared object")
    if "'cleanup'" not in stripped or "'open'" not in stripped:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function does not bind kind and state")
    for reason_code in _G5H_CLEANUP_DEBT_EXPECTED_REQUEST["reason_codes"]:
        if reason_code not in stripped:
            raise MigrationApplyError("guard_artifact_invalid", f"guarded cleanup debt function lacks reason code {reason_code}")
    if re.search(r"ON\s+CONFLICT\s*\(\s*debt_id\s*\)\s+DO\s+NOTHING", stripped, re.IGNORECASE) is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function lacks deterministic conflict handling")
    if re.search(r"\bmd5\s*\(", stripped, re.IGNORECASE) is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function lacks deterministic debt id generation")
    if "principal_id" not in stripped:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function lacks principal binding")
    if "closing" not in stripped or "closed" not in stripped:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function lacks episode state validation")


def _validate_cleanup_debt_guarded_step(step: ExecutableStep) -> None:
    """Admit step 20 only through the closed G5H H4-00 cleanup debt manifest."""
    manifest = _load_cleanup_debt_guarded_manifest()
    if step.version != manifest["version"] or step.name != manifest["step_name"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step identity does not match the manifest")
    if type(step.buffer) is not str or type(step.digest) is not str:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step buffer or digest is malformed")
    actual = _sha256_text(step.buffer)
    if step.digest != actual:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step digest does not cover its exact buffer")
    if actual != manifest["step_sha256"] or actual != G5H_CLEANUP_DEBT_GUARDED_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step bytes differ from the fixed pin")
    if len(step.buffer.encode("utf-8")) != manifest["step_bytes"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step byte count differs from the manifest")
    normalized_buffer = _normalize_sql(step.buffer)
    if re.search(r"\bINSERT\s+INTO\s+v29_migrations\.schema_migrations\b", normalized_buffer, re.IGNORECASE):
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step writes its own version marker")
    expected_functions = _g5h_cleanup_debt_expected_function_map()
    expected_acl = _g5h_cleanup_debt_expected_acl_map()
    observed_functions: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    function_owners: dict[tuple[str, tuple[str, ...]], str] = {}
    function_revokes: set[tuple[str, tuple[str, ...]]] = set()
    function_grants: dict[tuple[str, tuple[str, ...]], set[str]] = {}
    comments: set[tuple[str, tuple[str, ...]]] = set()

    for statement in _split_sql_statements(step.buffer):
        normalized = _normalize_sql(statement)
        if not normalized:
            continue
        upper = normalized.upper()
        if upper.startswith(("CREATE FUNCTION ", "CREATE OR REPLACE FUNCTION ")):
            parsed = _g5h_harness_parse_function_statement(normalized)
            function_key = _g5h_episode_function_key(parsed["qualified_name"], tuple(parsed["argument_types"]))
            if function_key in observed_functions:
                raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step repeats a function")
            observed_functions[function_key] = parsed
        elif upper.startswith("ALTER FUNCTION "):
            match = re.match(
                r"(?i)ALTER\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+OWNER\s+TO\s+([A-Za-z_][A-Za-z_0-9]*)$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step has an unsupported ALTER FUNCTION")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            function_key = _g5h_episode_function_key(match.group(1), types)
            if function_key in function_owners:
                raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step repeats a function owner")
            function_owners[function_key] = match.group(3)
        elif upper.startswith("REVOKE ALL ON FUNCTION "):
            match = re.match(
                r"(?i)REVOKE\s+ALL\s+ON\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+FROM\s+PUBLIC$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step has an unsupported function revoke")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            function_key = _g5h_episode_function_key(match.group(1), types)
            if function_key in function_revokes:
                raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step repeats a function revoke")
            function_revokes.add(function_key)
        elif upper.startswith("GRANT EXECUTE ON FUNCTION "):
            match = re.match(
                r"(?i)GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+TO\s+([A-Za-z_][A-Za-z_0-9]*)$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step has an unsupported function grant")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            function_key = _g5h_episode_function_key(match.group(1), types)
            function_grants.setdefault(function_key, set()).add(match.group(3))
        elif upper.startswith("COMMENT ON FUNCTION "):
            match = re.match(
                r"(?i)COMMENT\s+ON\s+FUNCTION\s+([^\s(]+)\s*\(([^)]*)\)\s+IS\s+'[^']*'$",
                normalized,
            )
            if match is None:
                raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step has an unsupported function comment")
            types = tuple(part.strip().lower() for part in match.group(2).split(",") if part.strip())
            comments.add(_g5h_episode_function_key(match.group(1), types))
        elif upper.startswith((
            "CREATE TABLE ", "CREATE TRIGGER ", "CREATE OR REPLACE TRIGGER ", "CREATE INDEX ",
            "CREATE UNIQUE INDEX ", "CREATE SCHEMA ", "CREATE ROLE ", "CREATE SEQUENCE ",
            "CREATE TYPE ", "ALTER TABLE ", "ALTER DEFAULT PRIVILEGES ", "DROP ", "TRUNCATE ",
            "INSERT ", "UPDATE ", "DELETE ", "CREATE VIEW ", "CREATE OR REPLACE VIEW ",
        )):
            raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step contains a forbidden or undeclared object statement")
        else:
            raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step contains an unexpected statement")

    if set(observed_functions) != set(expected_functions):
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function set differs from the manifest")
    for function_key, parsed in observed_functions.items():
        _g5h_harness_validate_function_attributes(parsed, expected_functions[function_key])
        _g5h_cleanup_debt_validate_function_body(parsed["prosrc"])
    if set(function_owners) != set(expected_functions):
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function owner set differs from the manifest")
    if any(owner != manifest["owner"] for owner in function_owners.values()):
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function owner differs from the manifest")
    if function_revokes != set(expected_acl):
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function PUBLIC revoke set differs from the manifest")
    if set(function_grants) - set(expected_acl):
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step grants an undeclared function")
    for function_key, entry in expected_acl.items():
        if not entry["revoke_public"]:
            raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt manifest does not revoke PUBLIC")
        if function_grants.get(function_key, set()) != set(entry["execute_grantees"]):
            raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function execute grants differ from the manifest")
    if comments - set(expected_functions):
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step comments on an undeclared function")
    objects = _object_names(step)
    if objects["schemas"] or objects["roles"] or objects["tables"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step declares an undeclared schema, role or table")
    if objects["functions"] != (_G5H_CLEANUP_DEBT_FUNCTION_NAME,):
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt step function inventory differs from the manifest")
    observed_inventory = sorted(_scan_guarded_step_functions(step.buffer))
    declared_inventory = sorted(
        (entry["name"].lower(), entry["signature"].lower()) for entry in manifest["functions"]
    )
    if observed_inventory != declared_inventory:
        raise MigrationApplyError("guard_artifact_invalid", "guarded cleanup debt function inventory differs from the manifest")


def _g5h_cleanup_debt_expected_function_spec() -> dict[str, Any]:
    entry = _G5H_CLEANUP_DEBT_EXPECTED_FUNCTIONS[0]
    acl = _G5H_CLEANUP_DEBT_EXPECTED_ACL[0]
    return {
        "name": entry["name"],
        "signature": entry["signature"],
        "identity_arguments": "request bytea",
        "owner": G5H_CLEANUP_DEBT_GUARDED_OWNER,
        "language": entry["language"],
        "volatility": entry["volatility"],
        "security_definer": entry["security_definer"],
        "search_path": entry["search_path"],
        "returns": entry["returns"],
        "execute_grantees": tuple(acl["execute_grantees"]),
    }


def _validate_cleanup_debt_marked_catalog(cursor, step: ExecutableStep) -> None:
    """Re-verify the cleanup debt function, ACL and unchanged debts shape from the live catalog."""
    manifest = _load_cleanup_debt_guarded_manifest()
    if step.version != manifest["version"] or step.name != manifest["step_name"]:
        raise MigrationApplyError("guard_artifact_invalid", "marked step 20 identity differs from the manifest")
    cursor.execute("SELECT to_regclass('v29_cordis.debts')")
    if cursor.fetchone()[0] is None:
        raise MigrationApplyError("object_missing", "marked step 20 debts table is absent")
    cursor.execute(
        """
        SELECT count(*) FROM pg_attribute
        WHERE attrelid = 'v29_cordis.debts'::regclass AND attnum > 0 AND NOT attisdropped
        """
    )
    if int(cursor.fetchone()[0]) != 15:
        raise MigrationApplyError("guard_artifact_invalid", "marked step 20 changed the frozen debts column set")
    cursor.execute(
        "SELECT count(*) FROM pg_constraint WHERE conrelid = 'v29_cordis.debts'::regclass AND conname = 'debts_kind_closed'"
    )
    if int(cursor.fetchone()[0]) != 1:
        raise MigrationApplyError("guard_artifact_invalid", "marked step 20 removed the frozen debts kind constraint")
    cursor.execute(
        "SELECT count(*) FROM pg_trigger WHERE tgrelid = 'v29_cordis.debts'::regclass AND NOT tgisinternal"
    )
    if int(cursor.fetchone()[0]) != 0:
        raise MigrationApplyError("guard_artifact_invalid", "marked step 20 added an unexpected debts trigger")
    spec = _g5h_cleanup_debt_expected_function_spec()
    catalog = _g5h_episode_function_catalog_row(cursor, "v29_cordis.harness_record_cleanup_debt(bytea)")
    if catalog is None:
        raise MigrationApplyError("object_missing", "marked step 20 harness_record_cleanup_debt is absent")
    if not _g5h_episode_function_matches_catalog(catalog, spec):
        raise MigrationApplyError("guard_artifact_invalid", "marked step 20 harness_record_cleanup_debt differs from the guarded step")
    cursor.execute(
        """
        SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
               has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
               has_function_privilege('v29_readonly', p.oid, 'EXECUTE'),
               (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                 WHERE acl.grantee = 0)
        FROM pg_proc AS p WHERE p.oid = to_regprocedure('v29_cordis.harness_record_cleanup_debt(bytea)')
        """
    )
    runtime_execute, loader_execute, readonly_execute, public_rows = cursor.fetchone()
    if runtime_execute is not True or loader_execute is not False or readonly_execute is not False or int(public_rows) != 0:
        raise MigrationApplyError("guard_artifact_invalid", "marked step 20 cleanup debt ACL differs from the manifest")


G4R_GUARDED_READY_SCHEMA_ID = "v29-g4r-guarded-ready-manifest-v1"
G4R_GUARDED_READY_STEP_VERSION = 13
G4R_GUARDED_READY_STEP_NAME = "0013_runtime_successor_ready"
G4R_GUARDED_READY_OWNER = "v29_cordis_executor"
G4R_GUARDED_READY_DEPENDS_ON = (9, 11, 12)
G4R_REPLACEMENT_FUNCTIONS = frozenset({
    "v29_cordis.g4_barrier_blocking_debts",
    "v29_cordis.barrier_stage",
})
_G4R_MANIFEST_KEYS = frozenset({
    "schema", "version", "step_name", "depends_on", "step_sha256", "owner",
    "functions", "replacements", "acl", "object_delta",
})
_G4R_FUNCTION_KEYS = frozenset({
    "name", "signature", "create", "returns", "language", "volatility",
    "security_definer", "search_path",
})
_G4R_REPLACEMENT_KEYS = frozenset({"name", "signature"})
_G4R_ACL_KEYS = frozenset({"name", "signature", "revoke_public", "execute_grantees"})
_G4R_OBJECT_DELTA_KEYS = frozenset({"tables", "columns", "triggers", "stub_replacements"})
_G4R_EXPECTED_FUNCTIONS = (
    {
        "name": "v29_cordis.barrier_stage",
        "signature": "barrier_stage(uuid, text)",
        "create": "create_or_replace",
        "returns": "bytea",
        "language": "plpgsql",
        "volatility": "volatile",
        "security_definer": True,
        "search_path": "v29_cordis,pg_catalog",
    },
    {
        "name": "v29_cordis.g4_barrier_blocking_debts",
        "signature": "g4_barrier_blocking_debts(uuid)",
        "create": "create_or_replace",
        "returns": "jsonb",
        "language": "sql",
        "volatility": "stable",
        "security_definer": False,
        "search_path": "pg_catalog,v29_cordis,pg_temp",
    },
    {
        "name": "v29_cordis.g4_report_execution_debt",
        "signature": "g4_report_execution_debt(uuid, uuid, text, text)",
        "create": "create",
        "returns": "bytea",
        "language": "plpgsql",
        "volatility": "volatile",
        "security_definer": True,
        "search_path": "pg_catalog,v29_cordis,pg_temp",
    },
)
_G4R_EXPECTED_REPLACEMENTS = (
    {"name": "v29_cordis.barrier_stage", "signature": "barrier_stage(uuid, text)"},
    {"name": "v29_cordis.g4_barrier_blocking_debts", "signature": "g4_barrier_blocking_debts(uuid)"},
)
_G4R_EXPECTED_ACL = (
    {
        "name": "v29_cordis.barrier_stage",
        "signature": "barrier_stage(uuid, text)",
        "revoke_public": True,
        "execute_grantees": ["v29_runtime"],
    },
    {
        "name": "v29_cordis.g4_barrier_blocking_debts",
        "signature": "g4_barrier_blocking_debts(uuid)",
        "revoke_public": True,
        "execute_grantees": [],
    },
    {
        "name": "v29_cordis.g4_report_execution_debt",
        "signature": "g4_report_execution_debt(uuid, uuid, text, text)",
        "revoke_public": True,
        "execute_grantees": ["v29_operator"],
    },
)


def _g4r_strict_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in result:
            raise MigrationConfigurationError("G4R guarded ready manifest repeats a JSON key")
        result[key] = value
    return result


def _g4r_reject_json_constant(token: str) -> Any:
    raise MigrationConfigurationError("G4R guarded ready manifest contains a non-JSON constant")


def _g4r_expected_by_name(entries: tuple[dict[str, Any], ...]) -> dict[str, dict[str, Any]]:
    return {entry["name"]: dict(entry) for entry in entries}


def _load_g4r_guarded_ready_manifest() -> dict[str, Any]:
    """Load the closed successor-ready manifest that admits step 13 DDL.

    The manifest binds the exact step bytes, the three guarded functions, the
    two step-9 replacements, the fixed owner/ACL surface, and an empty object
    delta.  Unknown or duplicate keys fail closed.
    """
    try:
        raw = G4R_GUARDED_READY_MANIFEST_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        raise MigrationConfigurationError("G4R guarded ready manifest is absent") from exc
    try:
        manifest = json.loads(
            raw,
            object_pairs_hook=_g4r_strict_json_object,
            parse_constant=_g4r_reject_json_constant,
        )
    except json.JSONDecodeError as exc:
        raise MigrationConfigurationError("G4R guarded ready manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or set(manifest) != _G4R_MANIFEST_KEYS:
        raise MigrationConfigurationError("G4R guarded ready manifest field set is unsupported")
    if manifest["schema"] != G4R_GUARDED_READY_SCHEMA_ID:
        raise MigrationConfigurationError("G4R guarded ready manifest schema is unsupported")
    if type(manifest["version"]) is not int or manifest["version"] != G4R_GUARDED_READY_STEP_VERSION:
        raise MigrationConfigurationError("G4R guarded ready manifest version is not 13")
    if manifest["step_name"] != G4R_GUARDED_READY_STEP_NAME:
        raise MigrationConfigurationError("G4R guarded ready manifest step name is unsupported")
    depends_on = manifest["depends_on"]
    if (
        not isinstance(depends_on, list)
        or any(type(item) is not int for item in depends_on)
        or tuple(depends_on) != G4R_GUARDED_READY_DEPENDS_ON
    ):
        raise MigrationConfigurationError("G4R guarded ready manifest depends_on is unsupported")
    if type(manifest["step_sha256"]) is not str or _SHA256_TEXT_RE.fullmatch(manifest["step_sha256"]) is None:
        raise MigrationConfigurationError("G4R guarded ready manifest step digest is malformed")
    if manifest["step_sha256"] != G4R_GUARDED_STEP_SHA256:
        raise MigrationConfigurationError("G4R guarded ready manifest step digest differs from the fixed pin")
    if manifest["owner"] != G4R_GUARDED_READY_OWNER:
        raise MigrationConfigurationError("G4R guarded ready manifest owner is not the cordis executor")
    functions = manifest["functions"]
    if not isinstance(functions, list) or len(functions) != len(_G4R_EXPECTED_FUNCTIONS):
        raise MigrationConfigurationError("G4R guarded ready manifest must declare exactly three functions")
    seen_names: set[str] = set()
    seen_signatures: set[str] = set()
    for entry in functions:
        if not isinstance(entry, dict) or set(entry) != _G4R_FUNCTION_KEYS:
            raise MigrationConfigurationError("G4R guarded ready manifest function entry shape is unsupported")
        if type(entry["name"]) is not str or type(entry["signature"]) is not str:
            raise MigrationConfigurationError("G4R guarded ready manifest function entry is malformed")
        if type(entry["security_definer"]) is not bool:
            raise MigrationConfigurationError("G4R guarded ready manifest function security flag is malformed")
        for key in ("create", "returns", "language", "volatility", "search_path"):
            if type(entry[key]) is not str or not entry[key]:
                raise MigrationConfigurationError("G4R guarded ready manifest function attribute is malformed")
        if entry["name"] in seen_names or entry["signature"] in seen_signatures:
            raise MigrationConfigurationError("G4R guarded ready manifest repeats a function")
        seen_names.add(entry["name"])
        seen_signatures.add(entry["signature"])
    if {entry["name"]: entry for entry in functions} != _g4r_expected_by_name(_G4R_EXPECTED_FUNCTIONS):
        raise MigrationConfigurationError("G4R guarded ready manifest functions differ from the pinned contract")
    replacements = manifest["replacements"]
    if not isinstance(replacements, list) or len(replacements) != len(_G4R_EXPECTED_REPLACEMENTS):
        raise MigrationConfigurationError("G4R guarded ready manifest replacement count is unsupported")
    replacement_map: dict[str, dict[str, Any]] = {}
    for entry in replacements:
        if not isinstance(entry, dict) or set(entry) != _G4R_REPLACEMENT_KEYS:
            raise MigrationConfigurationError("G4R guarded ready manifest replacement entry shape is unsupported")
        if type(entry["name"]) is not str or type(entry["signature"]) is not str:
            raise MigrationConfigurationError("G4R guarded ready manifest replacement entry is malformed")
        if entry["name"] in replacement_map:
            raise MigrationConfigurationError("G4R guarded ready manifest repeats a replacement")
        replacement_map[entry["name"]] = dict(entry)
    if replacement_map != _g4r_expected_by_name(_G4R_EXPECTED_REPLACEMENTS):
        raise MigrationConfigurationError("G4R guarded ready manifest replacements differ from the pinned contract")
    acl_entries = manifest["acl"]
    if not isinstance(acl_entries, list) or len(acl_entries) != len(_G4R_EXPECTED_ACL):
        raise MigrationConfigurationError("G4R guarded ready manifest acl count is unsupported")
    acl_map: dict[str, dict[str, Any]] = {}
    for entry in acl_entries:
        if not isinstance(entry, dict) or set(entry) != _G4R_ACL_KEYS:
            raise MigrationConfigurationError("G4R guarded ready manifest acl entry shape is unsupported")
        if type(entry["name"]) is not str or type(entry["signature"]) is not str:
            raise MigrationConfigurationError("G4R guarded ready manifest acl entry is malformed")
        if type(entry["revoke_public"]) is not bool:
            raise MigrationConfigurationError("G4R guarded ready manifest acl revoke flag is malformed")
        grantees = entry["execute_grantees"]
        if (
            not isinstance(grantees, list)
            or any(type(grantee) is not str or re.fullmatch(r"v29_[a-z_][a-z0-9_]*", grantee) is None for grantee in grantees)
            or len(set(grantees)) != len(grantees)
        ):
            raise MigrationConfigurationError("G4R guarded ready manifest acl grantees are malformed")
        if entry["name"] in acl_map:
            raise MigrationConfigurationError("G4R guarded ready manifest repeats an acl entry")
        acl_map[entry["name"]] = dict(entry)
    if acl_map != _g4r_expected_by_name(_G4R_EXPECTED_ACL):
        raise MigrationConfigurationError("G4R guarded ready manifest acl differs from the pinned contract")
    delta = manifest["object_delta"]
    if not isinstance(delta, dict) or set(delta) != _G4R_OBJECT_DELTA_KEYS:
        raise MigrationConfigurationError("G4R guarded ready manifest object delta shape is unsupported")
    if any(delta[key] != [] for key in _G4R_OBJECT_DELTA_KEYS):
        raise MigrationConfigurationError("G4R guarded ready manifest must declare a zero object delta")
    return manifest


_G4R_FUNCTION_HEADER_RE = re.compile(
    r"^CREATE\s+(OR\s+REPLACE\s+)?FUNCTION\s+(v29_cordis\.\w+)\s*\(([^)]*)\)\s*"
    r"RETURNS\s+(\w+)\s+LANGUAGE\s+(\w+)\s+(VOLATILE|STABLE|IMMUTABLE)(\s+SECURITY\s+DEFINER)?\s+"
    r"SET\s+search_path\s*=\s*(.*?)\s+AS\s+(\$[A-Za-z_0-9]*\$)",
    re.IGNORECASE,
)
_G4R_VOLATILITY_MAP = {"volatile": "v", "stable": "s", "immutable": "i"}
_G4R_LOCK_STATEMENT = (
    "LOCK TABLE v29_cordis.runs, v29_cordis.debts, v29_cordis.successor_readiness IN EXCLUSIVE MODE"
)
_G4R_BARRIER_BLOCK_ANCHOR = "blocking := v29_cordis.g4_barrier_blocking_debts(p_run);"
_G4R_BARRIER_ALLOWED_DIFF = (
    "IF current_setting('transaction_isolation') <> 'read committed' THEN "
    "RAISE EXCEPTION 'g4r ready publication requires read committed' USING ERRCODE = '25000'; "
    "END IF; "
    "PERFORM d.debt_id FROM v29_cordis.debts d "
    "WHERE d.run_id = p_run ORDER BY d.debt_id::text FOR UPDATE; "
)
_G4R_BLOCKING_KINDS_STEP9 = "('dispatch','inverse','compensation','execution','settlement','cleanup')"
_G4R_BLOCKING_KINDS_STEP13 = "('delivery','dispatch','inverse','compensation','execution','settlement','cleanup')"
_G4R_STEP9_NAME = "0009_runtime_agent_run"
_G4R_FUNCTION_CATALOG_SQL = (
    "SELECT p.oid::text, pg_get_userbyid(p.proowner), p.prosecdef, p.provolatile, "
    "p.proconfig, p.prosrc, pg_get_function_identity_arguments(p.oid), "
    "pg_get_function_result(p.oid), "
    "CASE WHEN acl.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(acl.grantee) END, "
    "acl.privilege_type, acl.is_grantable, "
    "CASE WHEN acl.grantor IS NULL THEN NULL ELSE pg_get_userbyid(acl.grantor) END "
    "FROM pg_proc p "
    "LEFT JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) AS acl ON TRUE "
    "WHERE p.oid = to_regprocedure(%s)"
)


def _g4r_normalize_search_path(value: str) -> str:
    return ",".join(part.strip() for part in str(value).split(","))


def _g4r_parse_function_statement(normalized: str) -> dict[str, Any]:
    """Parse one normalized CREATE FUNCTION statement into its guarded spec."""
    match = _G4R_FUNCTION_HEADER_RE.match(normalized)
    if match is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R function header is unsupported")
    or_replace, name, raw_args, returns, language, volatility, security, search_path, tag = match.groups()
    body = normalized[match.end():]
    if not body.endswith(tag):
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R function body terminator is malformed")
    body = body[:-len(tag)]
    names: list[str] = []
    types: list[str] = []
    for part in raw_args.split(","):
        piece = part.strip()
        if not piece:
            continue
        tokens = piece.split()
        if len(tokens) < 2:
            raise MigrationApplyError("guard_artifact_invalid", "guarded G4R function argument is malformed")
        names.append(tokens[0])
        types.append(" ".join(tokens[1:]).lower())
    return {
        "qualified_name": name.lower(),
        "functionshort": name.rsplit(".", 1)[-1].lower(),
        "create": "create_or_replace" if or_replace else "create",
        "argument_types": types,
        "identity_arguments": ", ".join(f"{arg} {type_}" for arg, type_ in zip(names, types)),
        "returns": returns.lower(),
        "language": language.lower(),
        "volatility": _G4R_VOLATILITY_MAP[volatility.lower()],
        "security_definer": bool(security),
        "search_path": _g4r_normalize_search_path(search_path),
        "prosrc": body,
        "normalized": normalized,
    }


def _g4r_manifest_function_specs(manifest: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}
    acl_by_name = {entry["name"]: entry for entry in manifest["acl"]}
    for entry in manifest["functions"]:
        acl = acl_by_name.get(entry["name"])
        if acl is None or acl["signature"] != entry["signature"]:
            raise MigrationConfigurationError("G4R guarded ready manifest acl does not cover every function")
        args = entry["signature"][entry["signature"].find("(") + 1:-1]
        argument_types = [item.strip().lower() for item in args.split(",") if item.strip()]
        specs[entry["name"]] = {
            "qualified_name": entry["name"].lower(),
            "argument_types": argument_types,
            "create": entry["create"],
            "returns": entry["returns"].lower(),
            "language": entry["language"].lower(),
            "volatility": _G4R_VOLATILITY_MAP[entry["volatility"].lower()],
            "security_definer": bool(entry["security_definer"]),
            "search_path": _g4r_normalize_search_path(entry["search_path"]),
            "owner": manifest["owner"],
            "revoke_public": bool(acl["revoke_public"]),
            "execute_grantees": tuple(acl["execute_grantees"]),
        }
    return specs


def _g4r_function_signature_text(spec: Mapping[str, Any]) -> str:
    return f"{spec['qualified_name']}({', '.join(spec['argument_types'])})"


def _g4r_function_call_text(spec: Mapping[str, Any]) -> str:
    return f"{spec['qualified_name']}({', '.join(spec['argument_types'])})"


def _g4r_validate_statement_sequence(manifest: Mapping[str, Any], statements: list[str]) -> None:
    """Enforce the closed step-13 statement set derived from the manifest."""
    specs = _g4r_manifest_function_specs(manifest)
    function_entries = manifest["functions"]
    count = len(function_entries)
    if len(statements) < 2 + 2 * count + 1:
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R step is missing required statements")
    if statements[0] != _G4R_LOCK_STATEMENT:
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R step must begin with the fixed three-table EXCLUSIVE lock")
    do_statement = statements[1]
    if not (do_statement.startswith("DO $$") and do_statement.endswith("$$")):
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R step must contain exactly one static DO validation block")
    do_body = do_statement[len("DO $$"):-2]
    if re.search(r"\bEXECUTE\b", do_body, re.IGNORECASE):
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R DO block must not use dynamic SQL")
    order: list[str] = []
    cursor = 2
    for _index in range(count):
        if cursor >= len(statements):
            raise MigrationApplyError("guard_artifact_invalid", "guarded G4R step is missing a function statement")
        parsed = _g4r_parse_function_statement(statements[cursor])
        name = parsed["qualified_name"]
        if name in order or name not in specs:
            raise MigrationApplyError("guard_artifact_invalid", "guarded G4R step declares an unexpected or repeated function")
        spec = specs[name]
        if parsed["create"] != spec["create"]:
            raise MigrationApplyError("guard_artifact_invalid", f"guarded G4R function {name} uses the wrong create form")
        if parsed["argument_types"] != spec["argument_types"]:
            raise MigrationApplyError("guard_artifact_invalid", f"guarded G4R function {name} signature differs from the manifest")
        if parsed["returns"] != spec["returns"]:
            raise MigrationApplyError("guard_artifact_invalid", f"guarded G4R function {name} return type differs from the manifest")
        if parsed["language"] != spec["language"]:
            raise MigrationApplyError("guard_artifact_invalid", f"guarded G4R function {name} language differs from the manifest")
        if parsed["volatility"] != spec["volatility"]:
            raise MigrationApplyError("guard_artifact_invalid", f"guarded G4R function {name} volatility differs from the manifest")
        if parsed["security_definer"] != spec["security_definer"]:
            raise MigrationApplyError("guard_artifact_invalid", f"guarded G4R function {name} security mode differs from the manifest")
        if parsed["search_path"] != spec["search_path"]:
            raise MigrationApplyError("guard_artifact_invalid", f"guarded G4R function {name} search_path differs from the manifest")
        if re.search(r"\bEXECUTE\b", parsed["prosrc"], re.IGNORECASE):
            raise MigrationApplyError("guard_artifact_invalid", f"guarded G4R function {name} must not use dynamic SQL")
        order.append(name)
        cursor += 1
    if set(order) != set(specs):
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R function set differs from the manifest")
    for name in order:
        spec = specs[name]
        expected = f"ALTER FUNCTION {_g4r_function_call_text(spec)} OWNER TO {spec['owner']}"
        if cursor >= len(statements) or statements[cursor] != expected:
            raise MigrationApplyError("guard_artifact_invalid", "guarded G4R owner statement differs from the manifest")
        cursor += 1
    for name in order:
        spec = specs[name]
        if not spec["revoke_public"]:
            raise MigrationApplyError("guard_artifact_invalid", "guarded G4R manifest must revoke PUBLIC on every function")
        expected = f"REVOKE ALL ON FUNCTION {_g4r_function_call_text(spec)} FROM PUBLIC"
        if cursor >= len(statements) or statements[cursor] != expected:
            raise MigrationApplyError("guard_artifact_invalid", "guarded G4R revoke statement differs from the manifest")
        cursor += 1
    expected_grants: list[str] = []
    for name in order:
        spec = specs[name]
        for grantee in spec["execute_grantees"]:
            expected_grants.append(f"GRANT EXECUTE ON FUNCTION {_g4r_function_call_text(spec)} TO {grantee}")
    if statements[cursor:] != expected_grants:
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R step declares unexpected or missing grants")


def _g4r_step9_buffer() -> str:
    """Return the frozen step-9 buffer bound by the G4 guarded runtime manifest."""
    try:
        manifest = json.loads(G4_GUARDED_DDL_MANIFEST_PATH.read_text(encoding="utf-8"))
        digest = manifest["step_sha256"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise MigrationApplyError("guard_artifact_invalid", "G4 guarded runtime manifest is unavailable") from exc
    schema_path = G4_GUARDED_DDL_MANIFEST_PATH.parent / "schema_v1.sql"
    text = _read_package_file(schema_path, G4_GUARDED_DDL_MANIFEST_PATH.parent)
    sections = _extract_delimited_sections(text, str(schema_path))
    buffer = sections.get(_G4R_STEP9_NAME)
    if buffer is None or _sha256_text(buffer) != digest:
        raise MigrationApplyError("guard_artifact_invalid", "frozen step 9 bytes differ from the G4 manifest pin")
    return buffer


def _g4r_step9_functions() -> dict[str, str]:
    """Return the normalized frozen step-9 definitions of the two replaced functions."""
    found: dict[str, str] = {}
    name_re = re.compile(r"(?i)^CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(v29_cordis\.\w+)\s*\(")
    for statement in _split_sql_statements(_g4r_step9_buffer()):
        normalized = _normalize_sql(statement)
        name_match = name_re.match(normalized)
        if name_match is None:
            continue
        qualified = name_match.group(1).lower()
        if qualified not in G4R_REPLACEMENT_FUNCTIONS:
            continue
        parsed = _g4r_parse_function_statement(normalized)
        if parsed["qualified_name"] in found:
            raise MigrationApplyError("guard_artifact_invalid", "frozen step 9 repeats a replaced function")
        found[parsed["qualified_name"]] = normalized
    if set(found) != set(G4R_REPLACEMENT_FUNCTIONS):
        raise MigrationApplyError("guard_artifact_invalid", "frozen step 9 is missing a replaced function")
    return found


def _g4r_validate_step9_delta(function_specs: Mapping[str, Mapping[str, Any]]) -> None:
    """Allow only the contracted differences between frozen step 9 and step 13."""
    reference = _g4r_step9_functions()
    helper_name = "v29_cordis.g4_barrier_blocking_debts"
    barrier_name = "v29_cordis.barrier_stage"
    helper_9 = reference[helper_name]
    if not helper_9.startswith("CREATE FUNCTION "):
        raise MigrationApplyError("guard_artifact_invalid", "frozen step 9 helper is not a CREATE FUNCTION")
    helper_expected = "CREATE OR REPLACE FUNCTION " + helper_9[len("CREATE FUNCTION "):]
    if helper_expected.count(_G4R_BLOCKING_KINDS_STEP9) != 1:
        raise MigrationApplyError("guard_artifact_invalid", "frozen step 9 helper blocking kind list is not unique")
    helper_expected = helper_expected.replace(_G4R_BLOCKING_KINDS_STEP9, _G4R_BLOCKING_KINDS_STEP13, 1)
    if function_specs[helper_name]["normalized"] != helper_expected:
        raise MigrationApplyError("guard_artifact_invalid", "step 13 helper differs from step 9 beyond the delivery kind addition")
    barrier_9 = reference[barrier_name]
    if not barrier_9.startswith("CREATE FUNCTION "):
        raise MigrationApplyError("guard_artifact_invalid", "frozen step 9 barrier is not a CREATE FUNCTION")
    barrier_base = "CREATE OR REPLACE FUNCTION " + barrier_9[len("CREATE FUNCTION "):]
    barrier_13 = function_specs[barrier_name]["normalized"]
    if barrier_base.count(_G4R_BARRIER_BLOCK_ANCHOR) != 1 or barrier_13.count(_G4R_BARRIER_BLOCK_ANCHOR) != 1:
        raise MigrationApplyError("guard_artifact_invalid", "barrier blocking call anchor is not unique")
    prefix_9, suffix_9 = barrier_base.split(_G4R_BARRIER_BLOCK_ANCHOR, 1)
    prefix_13, suffix_13 = barrier_13.split(_G4R_BARRIER_BLOCK_ANCHOR, 1)
    if suffix_13 != suffix_9:
        raise MigrationApplyError("guard_artifact_invalid", "step 13 barrier changed bytes beyond the allowed ready block")
    if not prefix_13.startswith(prefix_9):
        raise MigrationApplyError("guard_artifact_invalid", "step 13 barrier changed bytes beyond the allowed ready block")
    inserted = prefix_13[len(prefix_9):]
    if _normalize_sql(inserted) != _normalize_sql(_G4R_BARRIER_ALLOWED_DIFF):
        raise MigrationApplyError("guard_artifact_invalid", "step 13 barrier ready block differs from the contracted isolation and debt-lock checks")


_G4R_RAW_BODY_RE = re.compile(r"(?is)\bAS\s+(\$[A-Za-z_][A-Za-z_0-9]*\$|\$\$)")


def _g4r_raw_function_body(statement: str) -> str:
    """Return the exact stored prosrc text of one CREATE FUNCTION statement."""
    match = _G4R_RAW_BODY_RE.search(statement)
    if match is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R function body tag is absent")
    tag = match.group(1)
    start = match.end()
    end = statement.rfind(tag)
    if end < start:
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R function body terminator is malformed")
    return statement[start:end]


def _g4r_step_function_specs(buffer: str, manifest: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Merge manifest contracts with the parsed definitions of one guarded buffer."""
    specs = _g4r_manifest_function_specs(manifest)
    parsed: dict[str, dict[str, Any]] = {}
    for statement in _split_sql_statements(buffer):
        normalized = _normalize_sql(statement)
        if not re.match(r"(?i)^CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+", normalized):
            continue
        item = _g4r_parse_function_statement(normalized)
        item["prosrc"] = _g4r_raw_function_body(statement)
        if item["qualified_name"] in parsed:
            raise MigrationApplyError("guard_artifact_invalid", "guarded G4R buffer repeats a function definition")
        parsed[item["qualified_name"]] = item
    if set(parsed) != set(specs):
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R buffer function set differs from the manifest")
    merged: dict[str, dict[str, Any]] = {}
    for name, item in parsed.items():
        contract = dict(specs[name])
        contract["prosrc"] = item["prosrc"]
        contract["normalized"] = item["normalized"]
        contract["identity_arguments"] = item["identity_arguments"]
        contract["argument_types"] = item["argument_types"]
        merged[name] = contract
    return merged


def _validate_g4r_guarded_step(step: ExecutableStep) -> None:
    """Admit step 13 only through the closed successor-ready manifest."""
    manifest = _load_g4r_guarded_ready_manifest()
    if step.version != manifest["version"] or step.name != manifest["step_name"]:
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R step identity does not match the manifest")
    if type(step.buffer) is not str or type(step.digest) is not str:
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R step buffer or digest is malformed")
    actual = _sha256_text(step.buffer)
    if step.digest != actual:
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R step digest does not cover its exact buffer")
    if actual != G4R_GUARDED_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "guarded G4R step bytes differ from the fixed pin")
    expected = sorted((entry["name"].lower(), entry["signature"].lower()) for entry in manifest["functions"])
    observed = sorted(_scan_guarded_step_functions(step.buffer))
    if set(observed) != set(expected) or len(observed) != len(expected):
        raise MigrationApplyError(
            "guard_artifact_invalid",
            f"guarded G4R function set differs from the manifest: {len(observed)} observed vs {len(expected)} declared",
        )
    statements = [statement for statement in (_normalize_sql(item) for item in _split_sql_statements(step.buffer)) if statement]
    _g4r_validate_statement_sequence(manifest, statements)
    function_specs = _g4r_step_function_specs(step.buffer, manifest)
    _g4r_validate_step9_delta(function_specs)


def _g4r_function_catalog_row(cursor, spec: Mapping[str, Any]):
    cursor.execute(_G4R_FUNCTION_CATALOG_SQL, (_g4r_function_signature_text(spec),))
    rows = cursor.fetchall()
    if not rows:
        return None
    header = rows[0]
    acl_entries: list[tuple[str, str, bool, str | None]] = []
    for row in rows:
        if row[8] is None:
            continue
        acl_entries.append((
            str(row[8]),
            str(row[9]),
            bool(row[10]),
            None if row[11] is None else str(row[11]),
        ))
    return {
        "oid": str(header[0]),
        "owner": str(header[1]),
        "security_definer": bool(header[2]),
        "provolatile": str(header[3]),
        "proconfig": [str(item) for item in (header[4] or [])],
        "prosrc": str(header[5] or ""),
        "identity_arguments": str(header[6]),
        "returns": str(header[7]).lower(),
        "acl": acl_entries,
    }


def _g4r_function_matches_catalog(catalog: Mapping[str, Any], spec: Mapping[str, Any]) -> bool:
    if catalog["owner"] != spec["owner"]:
        return False
    if catalog["security_definer"] is not bool(spec["security_definer"]):
        return False
    if catalog["provolatile"] != spec["volatility"]:
        return False
    expected_config = "search_path=" + _g4r_normalize_search_path(spec["search_path"])
    observed_config = [_g4r_normalize_search_path(item) for item in catalog["proconfig"]]
    if observed_config != [expected_config]:
        return False
    if catalog["identity_arguments"] != spec["identity_arguments"]:
        return False
    if catalog["returns"] != spec["returns"]:
        return False
    if catalog["prosrc"] != spec["prosrc"]:
        return False
    expected_grantees = set(spec["execute_grantees"])
    observed_grantees: set[str] = set()
    for grantee_name, privilege, grantable, grantor in catalog["acl"]:
        if privilege != "EXECUTE" or grantable:
            return False
        if grantee_name == "PUBLIC":
            return False
        if grantor is not None and grantor != spec["owner"]:
            return False
        if grantee_name == spec["owner"]:
            continue
        observed_grantees.add(grantee_name)
    return observed_grantees == expected_grantees


def _validate_g4r_catalog_functions(cursor, step_buffer: str, manifest: Mapping[str, Any], *, missing_reason: str) -> None:
    specs = _g4r_step_function_specs(step_buffer, manifest)
    for name, spec in sorted(specs.items()):
        catalog = _g4r_function_catalog_row(cursor, spec)
        if catalog is None:
            raise MigrationApplyError(missing_reason, f"guarded G4R function {name} is absent")
        if not _g4r_function_matches_catalog(catalog, spec):
            raise MigrationApplyError(
                "guard_artifact_invalid",
                f"guarded G4R function {name} definition, owner or effective ACL differs from the guarded step",
            )


def _validate_g4r_step9_predecessor(cursor, step: ExecutableStep) -> None:
    """Before applying step 13, the two replaced functions must still be the frozen step-9 definitions."""
    manifest = _load_g4r_guarded_ready_manifest()
    step13_specs = _g4r_step_function_specs(step.buffer, manifest)
    step9_specs: dict[str, dict[str, Any]] = {}
    name_re = re.compile(r"(?i)^CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(v29_cordis\.\w+)\s*\(")
    for statement in _split_sql_statements(_g4r_step9_buffer()):
        normalized = _normalize_sql(statement)
        name_match = name_re.match(normalized)
        if name_match is None or name_match.group(1).lower() not in G4R_REPLACEMENT_FUNCTIONS:
            continue
        parsed = _g4r_parse_function_statement(normalized)
        step9_specs[parsed["qualified_name"]] = {
            "qualified_name": parsed["qualified_name"],
            "argument_types": parsed["argument_types"],
            "returns": parsed["returns"],
            "language": parsed["language"],
            "volatility": parsed["volatility"],
            "security_definer": parsed["security_definer"],
            "search_path": parsed["search_path"],
            "owner": G4R_GUARDED_READY_OWNER,
            "execute_grantees": ("v29_runtime",) if parsed["qualified_name"] == "v29_cordis.barrier_stage" else (),
            "prosrc": parsed["prosrc"],
            "identity_arguments": parsed["identity_arguments"],
        }
    if set(step9_specs) != set(G4R_REPLACEMENT_FUNCTIONS):
        raise MigrationApplyError("guard_artifact_invalid", "frozen step 9 is missing a replaced function")
    for name in sorted(G4R_REPLACEMENT_FUNCTIONS):
        catalog = _g4r_function_catalog_row(cursor, step9_specs[name])
        if catalog is None:
            raise MigrationApplyError("missing_dependency", f"step 13 requires the step-9 predecessor function {name}")
        if _g4r_function_matches_catalog(catalog, step9_specs[name]):
            continue
        if _g4r_function_matches_catalog(catalog, step13_specs[name]):
            raise MigrationApplyError(
                "object_without_marker",
                f"step 13 replacement function {name} is already present without its ledger marker",
            )
        raise MigrationApplyError(
            "guard_artifact_invalid",
            f"step 9 predecessor function {name} differs from the frozen definition or ACL",
        )


def _validate_g4r_marked_catalog(cursor, step: ExecutableStep) -> None:
    """Re-verify the three step-13 functions from the live catalog when 13 is marked."""
    manifest = _load_g4r_guarded_ready_manifest()
    _validate_g4r_catalog_functions(cursor, step.buffer, manifest, missing_reason="object_missing")


def _validate_g2_guarded_step(step: ExecutableStep) -> None:
    """Admit a post-G1 function-bearing step only when it matches the manifest exactly."""
    manifest = _load_g2_guarded_ddl_manifest()
    if step.version != manifest["version"]:
        raise MigrationApplyError(
            "guard_artifact_invalid",
            f"guarded step version {step.version} has no matching manifest version {manifest['version']}",
        )
    if step.name != manifest.get("step_name"):
        raise MigrationApplyError("guard_artifact_invalid", "guarded step name does not match the manifest")
    actual = _sha256_text(step.buffer)
    if actual != manifest["step_sha256"]:
        raise MigrationApplyError(
            "guard_artifact_invalid",
            "guarded step bytes differ from the manifest digest",
        )
    expected = sorted((entry["name"].lower(), entry["signature"].lower()) for entry in manifest["functions"])
    stub_contracts = _stub_replacement_contracts(manifest)
    expected += sorted(
        (f"v29_cordis.{name}".lower(), _declared_stub_signature(name, contract).lower())
        for name, contract in sorted(stub_contracts.items())
    )
    observed = sorted(_scan_guarded_step_functions(step.buffer))
    if set(observed) != set(expected) or len(observed) != len(expected):
        raise MigrationApplyError(
            "guard_artifact_invalid",
            f"guarded step function set differs from the manifest: {len(observed)} observed vs {len(expected)} declared",
        )


def _validate_guarded_function_artifact(artifact: object, expected_ddl: str) -> ExecutableStep:
    if not isinstance(artifact, ExecutableStep):
        raise MigrationApplyError("guard_artifact_invalid", "guarded function DDL requires an executable-step artifact")
    if type(artifact.version) is not int or artifact.version <= 5 or artifact.version > 9999:
        raise MigrationApplyError("guard_artifact_invalid", "guarded function artifact version is outside the post-G1 range")
    if type(artifact.name) is not str or re.fullmatch(r"[0-9a-z][0-9a-z_]{0,119}", artifact.name) is None:
        raise MigrationApplyError("guard_artifact_invalid", "guarded function artifact name is malformed")
    if type(artifact.source) is not str or not artifact.source or len(artifact.source) > 240 or "\x00" in artifact.source or "\n" in artifact.source or "\r" in artifact.source:
        raise MigrationApplyError("guard_artifact_invalid", "guarded function artifact source identity is malformed")
    if type(artifact.buffer) is not str or type(artifact.digest) is not str:
        raise MigrationApplyError("guard_artifact_invalid", "guarded function artifact buffer or digest is malformed")
    if artifact.digest != _sha256_text(artifact.buffer):
        raise MigrationApplyError("guard_artifact_invalid", "guarded function artifact digest does not cover its exact buffer")
    statements = [statement for statement in _split_sql_statements(artifact.buffer) if _normalize_sql(statement)]
    if len(statements) != 1 or _normalize_sql(statements[0]) != _normalize_sql(expected_ddl):
        raise MigrationApplyError("guard_artifact_invalid", "guarded function artifact is not the exact supported narrow owner-role function DDL")
    return artifact


def _execute_guarded_owner_function_ddl(
    connection,
    *,
    owner_role: object,
    function_name: object,
    evidence_dir: object,
    artifact: object,
) -> GuardedFunctionDDLResult:
    bindings = _default_acl_probe_binding_map()
    if type(owner_role) is not str or owner_role not in bindings:
        raise MigrationApplyError("owner_identity_invalid", "guarded function DDL requires one contracted owner role")
    if type(function_name) is not str or re.fullmatch(r"v29_[a-z0-9_]+", function_name) is None or len(function_name) > 48:
        raise MigrationApplyError("owner_identity_invalid", "guarded function name is not a narrow identifier-safe v29 object")
    schema = bindings[owner_role].schema
    schema_sql = _proof_identifier(schema, "schema")
    function_sql = _proof_identifier(function_name, "function")
    ddl = (
        f"CREATE FUNCTION {schema_sql}.{function_sql}() RETURNS integer LANGUAGE sql "
        "AS $v29_guarded_ddl$ SELECT 1; $v29_guarded_ddl$"
    )
    validated_artifact = _validate_guarded_function_artifact(artifact, ddl)
    evidence_payloads = _read_correction_evidence_payloads(evidence_dir)
    registry = _load_step_registry()
    _validate_g1_acl_lineage_constants(registry)
    inventory = _expected_live_inventory(registry)
    _require_idle_transaction_connection(connection, "guarded owner-role function DDL")
    evidence_document: Mapping[str, Any] | None = None
    try:
        with connection.cursor() as cursor:
            _begin_acl_guarded_transaction(cursor)
            target = _target_pseudonym(cursor)
            marker_rows = _ledger_rows(cursor)
            lineage = _classify_g1_acl_lineage(marker_rows)
            marker_digest = _g1_marker_tuple_digest(marker_rows)
            default_observation = _read_default_acl_observation(cursor)
            object_observation = _read_object_acl_observation(cursor, inventory)
            if lineage == "current":
                required_shape = "current"
            elif lineage == "legacy":
                shape = _default_acl_shape_info(default_observation)
                if shape["shape"] != "corrected":
                    raise MigrationApplyError("lineage_not_corrected", "legacy lineage lacks live corrected ACL state")
                required_shape = "legacy_corrected"
                evidence_document = _select_valid_correction_evidence(
                    evidence_payloads,
                    target_pseudonym=target,
                    marker_tuple_digest=marker_digest,
                    default_acl_digest=default_observation["digest"],
                    object_acl_digest=object_observation["digest"],
                )
                if evidence_document is None:
                    raise MigrationApplyError("correction_evidence_missing", "no valid correction evidence matches the live legacy corrected state")
            else:
                raise MigrationApplyError("unknown_or_mixed_lineage", "guarded function DDL requires exact current or legacy lineage")
            strict_ok, strict_result = _verified_strict_acl_state_transaction(
                connection,
                inventory,
                lineage_shape=required_shape,
                probe_token=uuid.uuid4().hex,
            )
            if not strict_ok:
                detail = strict_result.failures[0] if strict_result.failures else "strict ACL preflight failed"
                raise MigrationApplyError("guard_preflight_failed", detail)
            role_sql = _proof_identifier(owner_role, "role")
            cursor.execute("SET LOCAL ROLE " + role_sql)
            cursor.execute("SELECT current_user")
            effective = str(cursor.fetchone()[0])
            if effective != owner_role:
                raise MigrationApplyError("owner_identity_invalid", "effective current_user is not the intended owner role")
            cursor.execute(validated_artifact.buffer)
            cursor.execute("RESET ROLE")
            if not _guarded_function_acl_ok(cursor, schema, function_name, owner_role):
                raise MigrationApplyError("guard_postcreate_acl_invalid", "created function owner or effective ACL does not match the guarded contract")
    except MigrationApplyError:
        connection.rollback()
        raise
    except (psycopg2.Error, MigrationConfigurationError) as exc:
        connection.rollback()
        raise MigrationApplyError("guarded_function_ddl_failed", type(exc).__name__) from exc
    try:
        connection.commit()
    except Exception as exc:
        try:
            connection.rollback()
        except Exception:
            pass
        raise MigrationApplyError("guarded_function_ddl_commit_unknown", "commit acknowledgement was uncertain; do not retry blindly") from exc
    return GuardedFunctionDDLResult(
        admitted=True,
        executed=True,
        owner_role=owner_role,
        schema=schema,
        function_name=function_name,
        evidence_correlation_id=None if evidence_document is None else str(evidence_document["correlation_id"]),
    )



def _validate_live_catalog(
    connection,
    registry: StepRegistry,
    fresh_connection_factory: Callable[[], Any],
    *,
    inventory_versions: Iterable[int] = G1_REQUIRED_VERSIONS,
    ledger_versions: Iterable[int] | None = None,
    ignore_functions: frozenset[str] = frozenset(),
    ddl_delta: Mapping[str, Any] | None = None,
) -> LiveValidationResult:
    result = LiveValidationResult()
    try:
        inventory = _expected_live_inventory(registry, inventory_versions)
    except MigrationConfigurationError as exc:
        _record_live_failure(result, str(exc))
        return result

    ledger_ok = True
    forbidden_schema_ok = True
    with connection.cursor() as cursor:
        rows = _ledger_rows(cursor)
        expected_versions = tuple(ledger_versions) if ledger_versions is not None else tuple(inventory_versions)
        expected_rows = [(version, STEP_NAMES[version], registry.steps[version].digest) for version in expected_versions]
        if rows != expected_rows:
            ledger_ok = False
            _record_live_failure(result, "ledger rows do not equal the five executable versions, names, and digests")
        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname IN ('pgagent_wasm', 'v29_session'))")
        if cursor.fetchone()[0]:
            forbidden_schema_ok = False
            _record_live_failure(result, "forbidden pgagent_wasm or v29_session schema exists")

    surface_ok, stub_definitions_ok, _function_rows = _validate_function_surface(
        connection,
        inventory,
        result,
        ignore_functions,
        frozenset(
            "v29_cordis." + name
            for name in ((ddl_delta or {}).get("stub_replacements") or [])
        ),
    )
    result.parse_apply_ok = ledger_ok and forbidden_schema_ok and stub_definitions_ok
    try:
        exact_inventory_ok = _validate_exact_inventory(
            connection, inventory, result, ignore_functions, ddl_delta
        )
    except MigrationApplyError as exc:
        _record_live_failure(result, exc.reason)
        exact_inventory_ok = False
    try:
        default_acl_ok = _validate_default_acl_revokes(connection, inventory, result)
    except MigrationApplyError as exc:
        _record_live_failure(result, exc.reason)
        default_acl_ok = False
    try:
        fresh_connection = fresh_connection_factory()
        try:
            probe_absence_ok = _confirm_default_acl_probe_absence(fresh_connection, result)
        finally:
            fresh_connection.close()
    except (PostgreSQLUnavailable, psycopg2.Error, OSError):
        _record_live_failure(result, "default ACL probe fresh-session cleanup proof unavailable")
        probe_absence_ok = False
    result.catalog_ok = exact_inventory_ok and surface_ok and default_acl_ok and probe_absence_ok
    try:
        result.search_path_ok, stub_calls_ok = _validate_search_path_and_stub_calls(connection, inventory, result)
    finally:
        connection.rollback()
    result.stub_call_ok = stub_calls_ok and stub_definitions_ok
    return result


def _validate_g2_ledger_and_additions(connection, registry: StepRegistry) -> None:
    """Post-step-7 assertions: ledger shape, inventory, delta, guards and ACL delta."""
    _validate_g2_additions(connection, registry)
    manifest = _load_g2_guarded_ddl_manifest()
    revocations = [entry for entry in (manifest.get("acl_revocations") or []) if isinstance(entry, dict)]
    if not revocations:
        return
    try:
        with connection.cursor() as cursor:
            for entry in revocations:
                table = entry.get("table")
                privilege = entry.get("privilege")
                grantee = entry.get("grantee")
                if not (table and privilege and grantee):
                    raise MigrationApplyError("g2_acl_delta", "declared revocation is malformed")
                cursor.execute(
                    "SELECT has_table_privilege(%s, %s, %s)",
                    (grantee, "v29_cordis." + str(table), str(privilege)),
                )
                if cursor.fetchone()[0] is not False:
                    raise MigrationApplyError(
                        "g2_acl_delta",
                        f"{grantee} still holds {privilege} on v29_cordis.{table} after the G2 revocation",
                    )
    finally:
        connection.rollback()


def _validate_g2_additions(connection, registry: StepRegistry) -> None:
    """Validate the sparse-registry facts that only exist for the G2 profile.

    Versions 1..5 keep every G1 exact-inventory, surface, ACL and search_path
    invariant through `_validate_live_catalog`.  This function adds only what the
    sparse policy introduces: the version-7 marker, the unmarked reserved hole at
    version 6 and the explicit dependency edge from 7 to the 1..5 prefix.
    """
    try:
        with connection.cursor() as cursor:
            rows = _ledger_rows(cursor)
    finally:
        connection.rollback()
    versions = [row[0] for row in rows]
    expected = list(G2_REQUIRED_VERSIONS)
    if versions != expected:
        raise MigrationApplyError("g2_ledger_shape", f"G2 ledger versions {versions} are not {expected}")
    marked_holes = sorted(version for version in G2_RESERVED_HOLE_VERSIONS if version in versions)
    if marked_holes:
        raise MigrationApplyError("reserved_hole_marked", f"reserved-hole versions were marked {marked_holes}")
    entry = MIGRATION_CATALOG[7]
    if entry.deferred:
        raise MigrationApplyError("g2_deferred", "version 7 is marked deferred but G2 requires it executable")
    step = registry.steps[7]
    row = next(row for row in rows if row[0] == 7)
    if row[1] != step.name or row[2] != step.digest:
        raise MigrationApplyError("digest_mismatch", "G2 version 7 ledger row does not match the executable step")
    missing_dependencies = [dependency for dependency in entry.depends_on if dependency not in versions]
    if missing_dependencies:
        raise MigrationApplyError("missing_dependency", f"G2 version 7 misses dependency markers {missing_dependencies}")
    _validate_g2_function_inventory(connection)


def _validate_g2_function_inventory(connection) -> None:
    """Fail closed on any function the manifest does not declare.

    The live ``v29_cordis``/``v29_exec`` function set must be exactly the frozen
    G1 baseline plus the manifest-declared G2 functions, each owned by the
    executor role with the documented ``search_path``.  This is what makes the
    manifest an inventory rather than a digest formality.
    """
    manifest = _load_g2_guarded_ddl_manifest()
    declared = {entry["name"].lower() for entry in manifest["functions"]}
    baseline = set(ALL_FUNCTION_NAMES)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT n.nspname || '.' || p.proname, r.rolname, p.proconfig "
                "FROM pg_proc p "
                "JOIN pg_namespace n ON n.oid = p.pronamespace "
                "JOIN pg_roles r ON r.oid = p.proowner "
                "WHERE n.nspname IN ('v29_cordis', 'v29_exec')"
            )
            rows = cursor.fetchall()
    finally:
        connection.rollback()
    actual = {str(row[0]).lower(): (str(row[1]), row[2]) for row in rows}
    expected = {name.lower() for name in baseline} | declared
    undeclared = sorted(set(actual) - expected)
    if undeclared:
        raise MigrationApplyError(
            "undeclared_g2_function",
            f"live function set has {len(undeclared)} undeclared entries, first {undeclared[:3]}",
        )
    missing = sorted(expected - set(actual))
    if missing:
        raise MigrationApplyError(
            "missing_g2_function",
            f"live function set is missing {len(missing)} expected entries, first {missing[:3]}",
        )
    for name, contract in sorted(_stub_replacement_contracts(manifest).items()):
        qualified = "v29_cordis." + name
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT r.rolname, p.proconfig, p.prosrc, p.prosecdef, "
                    "pg_get_function_identity_arguments(p.oid), pg_get_function_result(p.oid) "
                    "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "JOIN pg_roles r ON r.oid = p.proowner "
                    "WHERE n.nspname = 'v29_cordis' AND p.proname = %s AND p.pronargs = %s",
                    (name, len(contract["argument_types"])),
                )
                row = cursor.fetchone()
        finally:
            connection.rollback()
        if row is None:
            raise MigrationApplyError("g2_stub_replacement", f"declared stub replacement {qualified} is absent")
        owner, config, prosrc, security_definer, arguments, result_type = row
        if owner != "v29_cordis_executor":
            raise MigrationApplyError("g2_stub_replacement", f"{qualified} is owned by {owner}")
        if str(arguments) != contract["arguments"]:
            raise MigrationApplyError("g2_stub_replacement", f"{qualified} has arguments {arguments}")
        if str(result_type).lower() != contract["return_type"]:
            raise MigrationApplyError("g2_stub_replacement", f"{qualified} returns {result_type}")
        if bool(security_definer) is not contract["security_definer"]:
            raise MigrationApplyError("g2_stub_replacement", f"{qualified} has the wrong security mode")
        expected_proconfig = ["search_path=" + " ".join(contract["search_path"].split())]
        if _normalized_proconfig_entries(config or ()) != expected_proconfig:
            raise MigrationApplyError("g2_stub_replacement", f"{qualified} has an unexpected search_path")
        if "v29.g1.not_implemented" in (prosrc or ""):
            raise MigrationApplyError("g2_stub_replacement", f"{qualified} is still the G1 fail-closed stub")
    declared_triggers = {
        (str(entry.get("name")), str(entry.get("table")))
        for entry in (manifest.get("trigger_attachments") or [])
        if isinstance(entry, dict)
    }
    if declared_triggers:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT t.tgname, c.relname FROM pg_trigger t "
                    "JOIN pg_class c ON c.oid = t.tgrelid "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'v29_cordis' AND NOT t.tgisinternal"
                )
                live_triggers = {(str(name), str(table)) for name, table in cursor.fetchall()}
        finally:
            connection.rollback()
        missing = sorted(declared_triggers - live_triggers)
        undeclared = sorted(live_triggers - declared_triggers)
        if missing:
            raise MigrationApplyError(
                "g2_trigger_missing",
                f"{len(missing)} declared trigger attachments are absent, first {missing[:3]}",
            )
        if undeclared:
            raise MigrationApplyError(
                "g2_trigger_undeclared",
                f"{len(undeclared)} unexpected trigger attachments exist, first {undeclared[:3]}",
            )
    delta_columns = manifest.get("ddl_delta_columns") or []
    if not isinstance(delta_columns, list):
        raise MigrationApplyError("g2_ddl_delta", "manifest ddl_delta_columns is malformed")
    if delta_columns:
        try:
            with connection.cursor() as cursor:
                for entry in delta_columns:
                    if not isinstance(entry, dict) or not entry.get("table") or not entry.get("column"):
                        raise MigrationApplyError("g2_ddl_delta", "manifest ddl_delta_columns entry is malformed")
                    cursor.execute(
                        "SELECT 1 FROM information_schema.columns "
                        "WHERE table_schema = 'v29_cordis' AND table_name = %s AND column_name = %s",
                        (entry["table"], entry["column"]),
                    )
                    if cursor.fetchone() is None:
                        raise MigrationApplyError(
                            "g2_ddl_delta",
                            f"declared delta column {entry['table']}.{entry['column']} is absent",
                        )
        finally:
            connection.rollback()
    for name in sorted(declared):
        owner, config = actual[name]
        if owner != "v29_cordis_executor":
            raise MigrationApplyError("g2_function_owner", f"declared function {name} is owned by {owner}")
        joined = ",".join(config or ())
        if "search_path=pg_catalog, v29_cordis, pg_temp" not in joined:
            raise MigrationApplyError("g2_function_search_path", f"declared function {name} has an unexpected search_path")


def _expect_apply_failure(connection, registry: StepRegistry, reason: str, **kwargs) -> bool:
    with connection.cursor() as cursor:
        before_rows = len(_ledger_rows(cursor)) if _schema_migrations_exists(cursor) else 0
    try:
        _apply_registered_steps(connection, registry, **kwargs)
    except MigrationApplyError as exc:
        if exc.reason != reason:
            return False
        with connection.cursor() as cursor:
            after_rows = len(_ledger_rows(cursor)) if _schema_migrations_exists(cursor) else 0
        return after_rows == before_rows
    return False


def _run_single_negative(run_id: str, label: str, registry: StepRegistry, operation: Callable[[Any, StepRegistry], bool], proof_entries: list[dict[str, Any]] | None = None) -> tuple[bool, bool]:
    operation_ok = False
    cleanup_ok = False
    cluster = None
    try:
        with ScratchCluster.create(run_id, label) as cluster:
            connection = cluster.connect()
            try:
                operation_ok = bool(operation(connection, registry))
            finally:
                connection.close()
        cleanup_ok = _cleanup_proof_ok(cluster.cleanup_proof)
    except (PostgreSQLUnavailable, MigrationApplyError, psycopg2.Error, OSError):
        return False, cleanup_ok
    finally:
        if proof_entries is not None and cluster is not None:
            proof_entries.append({"case": label, "proof": dict(cluster.cleanup_proof)})
    return operation_ok, cleanup_ok


def _run_ledger_negative_matrix(run_id: str, registry: StepRegistry, proof_entries: list[dict[str, Any]] | None = None) -> tuple[dict[str, bool], bool]:
    def happy_then(connection, registry, mutate, reason):
        _apply_registered_steps(connection, registry)
        with connection.cursor() as cursor:
            mutate(cursor)
        connection.commit()
        return _expect_apply_failure(connection, registry, reason)

    def digest_mismatch(connection, registry):
        replacement = _sha256_text("negative digest mismatch")
        return happy_then(
            connection,
            registry,
            lambda cursor: cursor.execute("UPDATE v29_migrations.schema_migrations SET digest = %s WHERE version = 1", (replacement,)),
            "digest_mismatch",
        )

    def unknown_higher(connection, registry):
        return happy_then(
            connection,
            registry,
            lambda cursor: cursor.execute(
                # Versions 10-34 are real steps; the probe uses a version no catalog names.
                "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (37, '0037_unknown', %s)",
                ("0" * 64,),
            ),
            "unknown_higher_version",
        )

    def deferred_marker(connection, registry):
        return happy_then(
            connection,
            registry,
            lambda cursor: cursor.execute(
                "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (6, '0006_wasm', %s)",
                ("0" * 64,),
            ),
            "deferred_unregistered",
        )

    def gap(connection, registry):
        return happy_then(
            connection,
            registry,
            lambda cursor: cursor.execute("DELETE FROM v29_migrations.schema_migrations WHERE version = 2"),
            "partial_marker",
        )

    def marker_without_objects(connection, registry):
        return happy_then(
            connection,
            registry,
            lambda cursor: cursor.execute("DROP TABLE v29_cordis.scopes CASCADE"),
            "object_missing",
        )

    def objects_without_marker(connection, registry):
        calls = {"count": 0}

        def abort_before_insert(_cursor, step):
            if step.version == 1 and calls["count"] == 0:
                calls["count"] += 1
                raise MigrationApplyError("injected_abort", "abort before marker insert")

        try:
            _apply_registered_steps(connection, registry, before_marker_insert=abort_before_insert)
        except MigrationApplyError as exc:
            if exc.reason != "injected_abort":
                return False
        else:
            return False
        try:
            return _apply_registered_steps(connection, registry) == [1, 2, 3, 4, 5]
        except MigrationApplyError:
            return False

    def skip_to_step3(connection, registry):
        return _expect_apply_failure(connection, registry, "partial_marker", requested_version=3)

    def apply_step6(connection, registry):
        return _expect_apply_failure(connection, registry, "deferred_unregistered", requested_version=6)

    cases = {
        "digest_mismatch": digest_mismatch,
        "unknown_higher_version": unknown_higher,
        "deferred_marker": deferred_marker,
        "gap": gap,
        "marker_without_objects": marker_without_objects,
        "objects_without_marker": objects_without_marker,
        "skip_to_step3": skip_to_step3,
        "apply_step6": apply_step6,
    }
    results: dict[str, bool] = {}
    cleanup_all = True
    for label, operation in cases.items():
        operation_ok, cleanup_ok = _run_single_negative(run_id, label, registry, operation, proof_entries)
        results[label] = operation_ok
        cleanup_all = cleanup_all and cleanup_ok
    return results, cleanup_all


def _domain_digest(domain: bytes, document: Mapping[str, Any], excluded_key: str) -> str:
    without_digest = {key: value for key, value in document.items() if key != excluded_key}
    return hashlib.sha256(domain + b"\x00" + canonical_json_bytes(without_digest)).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _artifact_digests(registry: StepRegistry) -> dict[str, str]:
    paths = [
        Path("v29/migrations.py"),
        Path("v29/correction_g1_default_acl.py"),
        Path("v29/cordis/schema_v1.sql"),
        Path("v29/exec/schema_v1.sql"),
        Path("v29/g1_vector_runner.py"),
        Path("v29/contracts/envelope.py"),
        Path("v29/contracts/errors.py"),
        Path("v29/contracts/identity.py"),
        Path("v29/exec/seam.py"),
        Path("v29/tests/test_contracts.py"),
        Path("v29/tests/test_forward_correction.py"),
        Path("v29/tests/test_g1_vector_runner.py"),
        Path("v29/tests/test_seam.py"),
    ]
    result = {str(path): _sha256_bytes((ROOT / path).read_bytes()) for path in paths}
    result["v29/migrations.py#0005_runtime_projection"] = registry.steps[5].digest
    result[SECTION10_SCHEMA_ARTIFACT_KEY] = _authoritative_section10_schema_text_digest()
    return result


def _manifest_future_gates() -> dict[str, list[str]]:
    path = ROOT / "docs/designs/v29-g0/vectors/manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if _sha256_bytes(path.read_bytes()) != "667bf1781a00a9f93565e41228cc091c0ff1eb87f8d2ceca82d9ff0e0fdfc080":
        raise MigrationConfigurationError("vector manifest digest drift while building coverage")
    return {str(row["vector_id"]): list(row.get("future_gates", [])) for row in manifest.get("vectors", [])}


def _cleanup_entry_ok(entry: Mapping[str, Any]) -> bool:
    proof = entry.get("proof", {})
    return (
        proof.get("pg_ctl_returncode") == 0
        and proof.get("postmaster_pid_absent") is True
        and proof.get("root_removed") is True
        and proof.get("socket_removed") is True
        and proof.get("destroyed") is True
    )


def _receipt_cleanup_entry(entry: Mapping[str, Any]) -> dict[str, Any]:
    """Strip v29-only proof keys so the frozen G1 receipt shape stays byte-compatible.

    `socket_removed` is checked by `_cleanup_entry_ok` before the receipt is built;
    it is not part of the signed G1 cleanup-proof schema.
    """
    proof = dict(entry.get("proof", {}))
    proof.pop("socket_removed", None)
    return {**entry, "proof": proof}


def _receipt_cleanup_entry_ok(entry: Mapping[str, Any]) -> bool:
    proof = entry.get("proof", {})
    return (
        proof.get("pg_ctl_returncode") == 0
        and proof.get("postmaster_pid_absent") is True
        and proof.get("root_removed") is True
        and proof.get("destroyed") is True
    )


def _cleanup_proof_document(accept_entries: list[dict[str, Any]], vector_entries: list[dict[str, Any]]) -> dict[str, Any]:
    accept_entries = [_receipt_cleanup_entry(entry) for entry in accept_entries]
    vector_entries = [_receipt_cleanup_entry(entry) for entry in vector_entries]
    entries = accept_entries + vector_entries
    document = {
        "accept_entries": accept_entries,
        "vector_entries": vector_entries,
        # Computed from the frozen key set so the G1 receipt validator can
        # recompute it; the stricter socket check gates the verdict separately.
        "scratch_destroyed": bool(entries) and all(_receipt_cleanup_entry_ok(entry) for entry in entries),
    }
    document["proof_digest"] = _domain_digest(b"v29.g1.cleanup-proof.v2", document, "proof_digest")
    return document


def _strict_acl_evidence(stats: Mapping[str, Any] | None, strict_ok: bool) -> dict[str, Any]:
    values = dict(stats or {})
    def integer(name: str) -> int:
        value = values.get(name, 0)
        return value if type(value) is int else 0
    digest = values.get("default_acl_observation_digest")
    return {
        "strict_ok": bool(strict_ok),
        "default_acl_observation_sha256": digest if type(digest) is str else None,
        "global_function_rows_exact": integer("default_acl_global_rows_exact"),
        "table_probes_without_public": integer("default_acl_table_probes_without_public"),
        "function_probes_without_public": integer("default_acl_function_probes_without_public"),
        "probe_cleanup_expected": integer("default_acl_probe_cleanup_expected"),
        "probe_cleanup_absent": integer("default_acl_probe_cleanup_absent"),
        "fresh_session_probe_absent": integer("default_acl_probe_fresh_session_absent"),
        "object_grants_exact": integer("object_grants_exact"),
        "object_grants_expected": integer("object_grants_expected"),
    }


def _vector_counts(vector_execution: Mapping[str, Any]) -> tuple[int, int, int]:
    results = vector_execution.get("results", [])
    passed = sum(1 for row in results if row.get("result") == "pass")
    failed = sum(1 for row in results if row.get("result") == "fail")
    live = len(vector_execution.get("executed_vector_ids", []))
    return passed, failed, live


def _coverage_verdict(check_result: str, vector_execution: Mapping[str, Any]) -> str:
    if check_result == "fail":
        return "fail"
    if check_result != "pass" or vector_execution.get("execution_status") == "not_run":
        return "incomplete"
    results = vector_execution.get("results", [])
    if any(row.get("result") == "fail" for row in results) or vector_execution.get("execution_status") == "failed":
        return "fail"
    if not results or any(row.get("result") != "pass" for row in results):
        return "incomplete"
    return "closed_vectors_pass"


def _coverage_document(
    run_id: str,
    check_result: str,
    vector_execution: Mapping[str, Any],
    artifact_digests: Mapping[str, str],
    freeze_baseline: Mapping[str, Any],
    cleanup_proof: Mapping[str, Any],
    strict_acl_evidence: Mapping[str, Any],
    profile: str = "g1",
) -> dict[str, Any]:
    if profile not in {"g1", "g1-r"}:
        raise MigrationConfigurationError("unknown acceptance profile")
    if check_result not in {"pass", "fail", "not_run"}:
        raise MigrationConfigurationError("coverage check result outside the §10 closed set")
    in_scope = ["AM-MIG-001", "AM-MIG-002", "AM-SEARCHPATH-001", "ES-CANON-001", "ES-VERSION-001"]
    partial = [
        "AM-CROSSLAYER-001", "AM-ROLE-001", "AM-WRITER-001", "ES-CONFLICT-001",
        "ES-REPLAY-001", "ES-STALE-001", "RR-003", "TM-GATE-001",
    ]
    later = [
        "ES-BOUNDARY-001", "ES-CLAIM-CAS-001", "ES-OUTCOME-001", "ES-RETRY-001", "ES-RETRY-002",
        "ES-RETRY-003", "ES-UNKNOWN-001", "OA-ADMIT-001", "OA-ADMIT-REPLAY-001", "OA-APPROVAL-001",
        "OA-CANCEL-001", "OA-CLAIM-CAS-001", "OA-CLAIMED-NO-BOUNDARY-001", "OA-COMP-NOTSENT-001",
        "OA-EXPIRY-001", "OA-EXPIRY-002", "OA-RESTORE-001", "OA-VISIBILITY-001", "RR-001", "RR-002",
        "RR-004", "RR-005", "RR-006", "RR-007", "TM-CURSOR-001", "TM-GATE-002", "TM-HOST-001",
        "TM-HOST-002", "TM-PROC-001", "TM-PROC-002", "TM-PROC-003", "TM-RESTORE-001", "TM-UID-001",
        "TM-WASM-001", "TM-WASM-002",
    ]
    future_gates = _manifest_future_gates()
    evidence = {
        "AM-MIG-001": "live_negative_scratch",
        "AM-MIG-002": "live_step5_catalog",
        "AM-SEARCHPATH-001": "live_proconfig",
        "ES-CANON-001": "contract_rule_checks",
        "ES-VERSION-001": "parser_closed_surface",
        "AM-CROSSLAYER-001": "static_matrix",
        "AM-ROLE-001": "static_grant",
        "AM-WRITER-001": "static_grant",
        "ES-CONFLICT-001": "fixture_port",
        "ES-REPLAY-001": "fixture_port",
        "ES-STALE-001": "fixture_port",
        "RR-003": "port_fail_closed",
        "TM-GATE-001": "static_source",
    }
    results = {row.get("vector_id"): row for row in vector_execution.get("results", [])}
    rows = []
    for vector_id in in_scope + partial:
        result = results.get(vector_id, {})
        closed = vector_id in in_scope
        rows.append({
            "vector_id": vector_id,
            "class": "g1_in_scope" if closed else "g1_partial",
            "manifest_future_gates": future_gates.get(vector_id, []),
            "evidence": evidence[vector_id],
            "check_result": check_result,
            "vector_result": result.get("result", "not_run") if closed else "not_run",
            "blocking_for_g1_check": True,
            "vector_digest": result.get("vector_digest") if closed else None,
            "runner_identity": vector_execution.get("runner_identity") if closed else None,
            "vector_result_digest": result.get("result_digest") if closed and result.get("result") in {"pass", "fail"} else None,
        })
    for vector_id in later:
        rows.append({
            "vector_id": vector_id,
            "class": "later_gate",
            "manifest_future_gates": future_gates.get(vector_id, []),
            "evidence": "none",
            "check_result": "not_run",
            "vector_result": "not_run",
            "blocking_for_g1_check": False,
            "vector_digest": None,
            "runner_identity": None,
            "vector_result_digest": None,
        })
    verdict = _coverage_verdict(check_result, vector_execution)
    document = {
        "schema_id": "v29-g1-coverage-v3" if profile == "g1-r" else "v29-g1-coverage-v2",
        "v": 3 if profile == "g1-r" else 2,
        "gate": "G1",
        "run_id": run_id,
        "verdict": verdict,
        "vector_execution": "closed_set_executed" if vector_execution.get("execution_status") == "executed" else "not_run",
        "runner_execution": dict(vector_execution),
        "artifact_digests": dict(artifact_digests),
        "freeze_baseline": dict(freeze_baseline),
        "cleanup_proof": dict(cleanup_proof),
        "strict_acl_evidence": dict(strict_acl_evidence),
        "source_manifest_sha256": "667bf1781a00a9f93565e41228cc091c0ff1eb87f8d2ceca82d9ff0e0fdfc080",
        "mapping_draft_sha256": "2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f",
        "rows": rows,
        "g1_in_scope": in_scope,
        "g1_partial": partial,
        "later_gate": later,
        "covered": [],
        "missing": [],
        "not_applicable": [],
        "static_only": [],
        "pending_mapping": [],
    }
    if profile == "g1-r":
        document["profile"] = "g1-r"
    document["coverage_digest"] = _domain_digest(
        b"v29.g1.coverage.v3" if profile == "g1-r" else b"v29.g1.coverage.v2",
        document,
        "coverage_digest",
    )
    return document

def _validate_actual_artifact_documents(receipt: Mapping[str, Any], coverage: Mapping[str, Any]) -> None:
    from v29.tests.test_contracts import (
        validate_coverage_v2,
        validate_coverage_v3,
        validate_receipt_v2,
        validate_receipt_v3,
        validate_receipt_coverage_consistency_v2,
        validate_receipt_coverage_consistency_v3,
    )

    canonical_receipt = parse_canonical_json(canonical_json_bytes(receipt))
    canonical_coverage = parse_canonical_json(canonical_json_bytes(coverage))
    if canonical_receipt.get("schema_id") == "v29-g1-receipt-v3":
        validate_receipt_v3(canonical_receipt)
        validate_coverage_v3(canonical_coverage)
        validate_receipt_coverage_consistency_v3(canonical_receipt, canonical_coverage)
        return
    validate_receipt_v2(canonical_receipt)
    validate_coverage_v2(canonical_coverage)
    validate_receipt_coverage_consistency_v2(canonical_receipt, canonical_coverage)


def _scan_private_document_payload(payload: bytes, label: str) -> None:
    text = payload.decode("utf-8").lower()
    forbidden = (
        "postgresql://",
        "postgres://",
        "host=",
        "hostaddr",
        "service=",
        '"password"',
        "authorization",
        "bearer ",
        "api_key",
        "api-key",
        "sk-",
        "prompt",
        "reasoning",
        ".s.pgsql",
        "v29/.scratch",
        "/private/tmp/",
        "/var/folders/",
        '"port":',
    )
    for token in forbidden:
        if token in text:
            raise MigrationConfigurationError(f"{label} contains forbidden secret or connection material token")


def _write_private_json(path: Path, document: Mapping[str, Any]) -> None:
    if path.is_symlink() or _has_symlink_component(path):
        raise MigrationConfigurationError(f"private JSON output path symlink refused {path}")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    payload = canonical_json_bytes(document)
    _scan_private_document_payload(payload, str(path.name))
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        written = 0
        while written < len(payload):
            count = os.write(descriptor, payload[written:])
            if count == 0:
                raise OSError("private JSON write made no progress")
            written += count
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    os.chmod(path, 0o600)



@dataclass(frozen=True)
class G2StaticEvidenceContext:
    registry: StepRegistry
    manifest: Mapping[str, Any]
    matrix_row_set: Any
    migration_steps: tuple[dict[str, Any], ...]
    generation: dict[str, Any]
    artifact_digests: dict[str, str]


class G2GateNotRunError(RuntimeError):
    def __init__(self, gate: str):
        self.gate = gate
        super().__init__("G2 gate reported not_run")


class G2GateExecutionError(RuntimeError):
    def __init__(self, gate: str, reason: str, exit_code: int | None):
        self.gate = gate
        self.reason = reason
        self.exit_code = exit_code
        super().__init__("G2 gate execution failed")


G2_GATE_TIMEOUT_SECONDS = 900


def _g2_evidence_module() -> Any:
    return importlib.import_module("v29.g2_evidence")


def _run_g2_composer_check() -> None:
    command = ["uv", "run", "--frozen", "python", "tools/compose_schema_v2.py", "--check"]
    try:
        completed = subprocess.run(command, cwd=ROOT, env=_scrubbed_environment(), stdin=subprocess.DEVNULL,
                                   capture_output=True, text=True, timeout=180, check=False)
    except subprocess.TimeoutExpired as exc:
        raise MigrationConfigurationError("G2 composer check timed out") from exc
    except OSError as exc:
        raise MigrationConfigurationError("G2 composer check could not start") from exc
    if completed.returncode != 0:
        raise MigrationConfigurationError("G2 composer check failed")


def _read_g2_matrix_row_set(evidence: Any) -> Any:
    try:
        matrix_text = (ROOT / evidence.MATRIX_PATH_G2).read_text(encoding="utf-8")
    except OSError as exc:
        raise MigrationConfigurationError("G2 conformance matrix is unreadable") from exc
    try:
        return evidence.parse_matrix_rows_g2(matrix_text)
    except evidence.MatrixParseError as exc:
        raise MigrationConfigurationError("G2 conformance matrix row set is invalid") from exc


def _g2_artifact_digests(evidence: Any) -> dict[str, str]:
    digests: dict[str, str] = {}
    for relative in evidence.G2_REQUIRED_ARTIFACT_PATHS:
        try:
            digests[relative] = _sha256_file(ROOT / relative)
        except OSError as exc:
            raise MigrationConfigurationError("G2 required artifact is unreadable") from exc
    return digests


def _g2_migration_steps(registry: StepRegistry) -> tuple[dict[str, Any], ...]:
    return tuple({
        "version": version,
        "name": registry.steps[version].name,
        "step_sha256": registry.steps[version].digest,
        "depends_on": list(MIGRATION_CATALOG[version].depends_on),
    } for version in G2_REQUIRED_VERSIONS)


def _prepare_g2_static_context() -> G2StaticEvidenceContext:
    evidence = _g2_evidence_module()
    _check_static()
    registry = _load_step_registry(profile="g2")
    _run_g2_composer_check()
    manifest = _load_g2_guarded_ddl_manifest()
    _validate_g2_guarded_step(registry.steps[7])
    matrix_row_set = _read_g2_matrix_row_set(evidence)
    artifact_digests = _g2_artifact_digests(evidence)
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
        raise MigrationConfigurationError("G2 composed function count mismatch")
    if generation["declared_function_count"] != evidence.G2_DECLARED_FUNCTION_COUNT:
        raise MigrationConfigurationError("G2 declared function count mismatch")
    if generation["stub_replacements"] != evidence.G2_STUB_REPLACEMENTS:
        raise MigrationConfigurationError("G2 stub replacement inventory mismatch")
    if generation["step_sha256"] != registry.steps[7].digest:
        raise MigrationConfigurationError("G2 guarded step digest mismatch")
    return G2StaticEvidenceContext(registry, manifest, matrix_row_set, _g2_migration_steps(registry), generation, artifact_digests)


def _g2_step_identity_arguments(arguments: str) -> str:
    parts: list[str] = []
    for part in _split_top_level_commas(arguments):
        normalized = " ".join(part.split())
        default_match = re.search(r"\s+DEFAULT\s+", normalized, flags=re.IGNORECASE)
        if default_match:
            normalized = normalized[:default_match.start()]
        pieces = normalized.split()
        if len(pieces) >= 2 and pieces[-1].lower() in {"int", "int[]"}:
            pieces[-1] = "integer[]" if pieces[-1].lower() == "int[]" else "integer"
            normalized = " ".join(pieces)
        parts.append(normalized)
    return ", ".join(parts)


def _expected_g2_function_identities(manifest: Mapping[str, Any], step: ExecutableStep) -> dict[str, str]:
    expected = {name.lower(): "request_canonical bytea" for name in ALL_FUNCTION_NAMES}
    step_identities: dict[str, str] = {}
    for match in _GUARDED_FUNCTION_RE.finditer(step.buffer):
        name = match.group(1).lower()
        if name in step_identities:
            raise MigrationConfigurationError("G2 guarded step repeats a function identity")
        step_identities[name] = _g2_step_identity_arguments(match.group(2))
    declared_names = {str(entry["name"]).lower() for entry in manifest["functions"]}
    stub_names = {"v29_cordis." + name for name in _stub_replacement_contracts(manifest)}
    if set(step_identities) != declared_names | stub_names:
        raise MigrationConfigurationError("G2 guarded step identity scan differs from the guarded manifest")
    for entry in manifest["functions"]:
        name = str(entry["name"]).lower()
        if name in expected:
            raise MigrationConfigurationError("G2 manifest duplicates a frozen baseline function")
        expected[name] = step_identities[name]
    for name, contract in sorted(_stub_replacement_contracts(manifest).items()):
        qualified = "v29_cordis." + name
        contracted = " ".join(str(contract["arguments"]).split()).lower()
        if expected.get(qualified) != contracted or step_identities[qualified] != contracted:
            raise MigrationConfigurationError("G2 stub replacement does not preserve the frozen baseline identity")
    return expected


def _read_g2_function_inventory(connection, manifest: Mapping[str, Any], step: ExecutableStep) -> tuple[dict[str, Any], ...]:
    _require_idle_transaction_connection(connection, "G2 function inventory evidence")
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT n.nspname || '.' || p.proname,
                       pg_get_function_identity_arguments(p.oid),
                       pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig, p.prosrc
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname IN ('v29_cordis', 'v29_exec')
                """
            )
            observed = cursor.fetchall()
    finally:
        connection.rollback()
    rows: list[dict[str, Any]] = []
    for qualified_name, identity_arguments, owner, security_definer, proconfig, prosrc in observed:
        rows.append({
            "qualified_name": str(qualified_name),
            "identity_arguments": str(identity_arguments),
            "owner": str(owner),
            "security_mode": "definer" if bool(security_definer) else "invoker",
            "proconfig": sorted(set(_normalized_proconfig_entries(proconfig or ()))),
            "prosrc_sha256": _sha256_text(str(prosrc or "")),
        })
    rows.sort(key=lambda row: (row["qualified_name"], row["identity_arguments"]))
    expected = _expected_g2_function_identities(manifest, step)
    actual_pairs = {(row["qualified_name"], row["identity_arguments"]) for row in rows}
    if actual_pairs != set(expected.items()) or len(rows) != len(expected):
        raise MigrationApplyError("g2_function_identity", "live function identity set differs from the frozen baseline plus guarded manifest")
    _require_idle_transaction_connection(connection, "G2 function inventory evidence")
    return tuple(rows)


def _read_g2_acl_inventory(connection, function_rows: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
    _require_idle_transaction_connection(connection, "G2 ACL inventory evidence")
    grantee_name = "CASE WHEN acl.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(acl.grantee) END"
    grantor_name = "CASE WHEN acl.grantor = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(acl.grantor) END"
    queries = (
        ("schema", f"""
            SELECT n.nspname, NULL, pg_get_userbyid(n.nspowner), {grantor_name}, {grantee_name}, acl.privilege_type, acl.is_grantable
            FROM pg_namespace n
            CROSS JOIN LATERAL aclexplode(COALESCE(n.nspacl, acldefault('n', n.nspowner))) AS acl
            WHERE n.nspname IN ('v29_cordis', 'v29_exec')
        """),
        ("table", f"""
            SELECT n.nspname || '.' || c.relname, NULL, pg_get_userbyid(c.relowner), {grantor_name}, {grantee_name}, acl.privilege_type, acl.is_grantable
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) AS acl
            WHERE c.relkind = 'r' AND n.nspname IN ('v29_cordis', 'v29_exec')
        """),
        ("function", f"""
            SELECT n.nspname || '.' || p.proname, pg_get_function_identity_arguments(p.oid), pg_get_userbyid(p.proowner),
                   {grantor_name}, {grantee_name}, acl.privilege_type, acl.is_grantable
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            CROSS JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) AS acl
            WHERE n.nspname IN ('v29_cordis', 'v29_exec')
        """),
    )
    rows: list[dict[str, Any]] = []
    try:
        with connection.cursor() as cursor:
            for object_type, query in queries:
                cursor.execute(query)
                for qualified_name, identity_arguments, owner, grantor, grantee, privilege, grantable in cursor.fetchall():
                    if object_type == "function" and identity_arguments is None:
                        raise MigrationApplyError("g2_acl_identity", "function ACL row lacks identity arguments")
                    rows.append({
                        "object_type": object_type,
                        "qualified_name": str(qualified_name),
                        "identity_arguments": None if object_type != "function" else str(identity_arguments),
                        "owner": str(owner), "grantor": str(grantor), "grantee": str(grantee),
                        "privilege": str(privilege), "grantable": bool(grantable),
                    })
    finally:
        connection.rollback()
    rows.sort(key=lambda row: (row["object_type"], row["qualified_name"], row["identity_arguments"] or "", row["grantor"], row["grantee"], row["privilege"]))
    expected = {(row["qualified_name"], row["identity_arguments"]) for row in function_rows}
    actual = {(row["qualified_name"], row["identity_arguments"]) for row in rows if row["object_type"] == "function"}
    if actual != expected:
        raise MigrationApplyError("g2_acl_identity", "effective function ACL rows do not cover exactly the live function identities")
    _require_idle_transaction_connection(connection, "G2 ACL inventory evidence")
    return tuple(rows)


def _execute_g2_gates(artifact_digests: Mapping[str, str]) -> tuple[dict[str, Any], ...]:
    evidence = _g2_evidence_module()
    entries: list[dict[str, Any]] = []
    for spec in evidence.G2_GATE_SPECS:
        command = ["uv", "run", "--frozen", "python", spec.source_path]
        if " ".join(command) != spec.command:
            raise MigrationConfigurationError("G2 gate argv construction differs from the literal command")
        try:
            completed = subprocess.run(command, cwd=ROOT, env=_scrubbed_environment(), stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                       timeout=G2_GATE_TIMEOUT_SECONDS, check=False)
        except subprocess.TimeoutExpired as exc:
            raise G2GateExecutionError(spec.name, "timeout", None) from exc
        except OSError as exc:
            raise G2GateExecutionError(spec.name, "spawn_failed", None) from exc
        output = completed.stdout or ""
        try:
            classification = evidence.classify_gate_output_g2(spec, completed.returncode, output)
        except evidence.G2EvidenceError as exc:
            raise G2GateExecutionError(spec.name, "classifier_input_invalid", completed.returncode) from exc
        if classification.result == "not_run":
            raise G2GateNotRunError(spec.name)
        if classification.result != "pass":
            raise G2GateExecutionError(spec.name, classification.reason, completed.returncode)
        entries.append({
            "name": spec.name,
            "command": spec.command,
            "result": "pass",
            "exit_code": completed.returncode,
            "case_count": classification.case_count,
            "source_sha256": artifact_digests[spec.source_path],
        })
    return tuple(entries)


def _build_and_validate_g2_documents(static_context: G2StaticEvidenceContext, *, run_id: str, started_at: str, finished_at: str,
    server_version_num: int, applied: list[int], replay_idempotent: bool, function_rows: tuple[dict[str, Any], ...],
    acl_rows: tuple[dict[str, Any], ...], cleanup_proof: Mapping[str, Any], gate_entries: tuple[dict[str, Any], ...],
) -> tuple[dict[str, Any], dict[str, Any], Mapping[str, Any]]:
    evidence = _g2_evidence_module()
    migrations_document = {
        "applied_versions": list(applied),
        "reserved_hole_versions": list(evidence.G2_RESERVED_HOLE_VERSIONS),
        "reserved_hole_unmarked": True,
        "topological_order": list(_application_order(static_context.registry)),
        "ledger_rows": len(applied),
        "replay_idempotent": replay_idempotent,
        "steps": [dict(step) for step in static_context.migration_steps],
    }
    generation_expected = {key: static_context.generation[key] for key in ("schema_v2_sha256", "manifest_sha256", "step_sha256")}
    expected_context = evidence.build_expected_context_g2(
        migration_steps=static_context.migration_steps,
        generation=generation_expected,
        function_rows=function_rows,
        function_live_count=len(function_rows),
        acl_rows=acl_rows,
        artifact_digests=static_context.artifact_digests,
        matrix_row_set=static_context.matrix_row_set,
    )
    cleanup_input = {key: cleanup_proof.get(key) for key in ("pg_ctl_returncode", "postmaster_pid_absent", "root_removed", "socket_removed", "destroyed")}
    receipt = evidence.build_receipt_g2(
        run_id=run_id, started_at=started_at, finished_at=finished_at,
        postgres={"server_version_num": server_version_num, "major_ok": 180000 <= server_version_num <= 189999,
                  "connection": "unix_socket_scratch", "dsn_recorded": False},
        migrations=migrations_document,
        generation=dict(static_context.generation),
        function_inventory={"rows": list(function_rows), "declared_count": len(static_context.manifest["functions"]),
                            "stub_replacement_count": len(static_context.manifest.get("stub_replacements") or []), "live_count": len(function_rows)},
        acl_inventory={"rows": list(acl_rows)},
        cleanup_proof=cleanup_input,
        gates=list(gate_entries),
        artifact_digests=static_context.artifact_digests,
        verdict="pass_green", external_io_count=0, retry_count=0,
    )
    coverage = evidence.build_coverage_g2(receipt=receipt, matrix_row_set=static_context.matrix_row_set,
        gate_results={entry["name"]: entry["result"] for entry in gate_entries}, receipt_ready=True)
    evidence.validate_receipt_g2(receipt, expected_context)
    evidence.validate_coverage_g2(coverage, expected_context)
    evidence.validate_receipt_coverage_consistency_g2(receipt, coverage, expected_context)
    return receipt, coverage, expected_context


def _read_validated_g2_private_json(path: Path) -> dict[str, Any]:
    if path.is_symlink() or _has_symlink_component(path):
        raise MigrationConfigurationError("persisted G2 evidence path symlink refused")
    try:
        payload = path.read_bytes()
    except OSError as exc:
        raise MigrationConfigurationError("persisted G2 evidence is unreadable") from exc
    document = parse_canonical_json(payload)
    if type(document) is not dict:
        raise MigrationConfigurationError("persisted G2 evidence is not a JSON object")
    if stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise MigrationConfigurationError("persisted G2 evidence file mode is not 0600")
    return document


def _validate_persisted_g2_pair(coverage_path: Path, receipt_path: Path, coverage: Mapping[str, Any], receipt: Mapping[str, Any], expected_context: Mapping[str, Any]) -> None:
    evidence = _g2_evidence_module()
    persisted_coverage = _read_validated_g2_private_json(coverage_path)
    persisted_receipt = _read_validated_g2_private_json(receipt_path)
    if stat.S_IMODE(coverage_path.parent.stat().st_mode) != 0o700:
        raise MigrationConfigurationError("persisted G2 evidence directory mode is not 0700")
    if persisted_coverage != coverage or persisted_receipt != receipt:
        raise MigrationConfigurationError("persisted G2 evidence differs from the validated in-memory pair")
    evidence.validate_receipt_g2(persisted_receipt, expected_context)
    evidence.validate_coverage_g2(persisted_coverage, expected_context)
    evidence.validate_receipt_coverage_consistency_g2(persisted_receipt, persisted_coverage, expected_context)
    if persisted_coverage["receipt_digest"] != persisted_receipt["receipt_digest"]:
        raise MigrationConfigurationError("persisted G2 coverage receipt back-link mismatch")

_SAFE_FAILURE_TYPE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SAFE_FAILURE_REASON_RE = re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)*$")
_SAFE_FAILURE_DETAIL_RE = re.compile(r"^[A-Za-z0-9 _.,:;()\[\]{}'+\-]+$")
_SAFE_SQLSTATE_RE = re.compile(r"^[0-9A-Z]{5}$")
_UNSAFE_FAILURE_DETAIL_TOKENS = (
    "postgresql://",
    "postgres://",
    "host=",
    "hostaddr",
    "port",
    "socket",
    "service=",
    "dbname=",
    "user=",
    "password=",
    "passfile",
    "dsn",
    "authorization",
    "bearer ",
    "api_key",
    "api-key",
    "sk-",
    "provider",
    ".s.pgsql",
    "v29/.scratch",
    "/users/",
    "/private/tmp/",
    "/var/folders/",
    "/tmp/",
)


def _safe_failure_type(exc: BaseException) -> str:
    name = type(exc).__name__
    if _SAFE_FAILURE_TYPE_RE.fullmatch(name):
        return name
    return "unknown"


def _safe_migration_failure_detail(detail: str) -> str:
    text = " ".join(str(detail).split())
    if not text or len(text) > 240 or _SAFE_FAILURE_DETAIL_RE.fullmatch(text) is None:
        return "detail_redacted"
    lowered = text.lower()
    if any(token in lowered for token in _UNSAFE_FAILURE_DETAIL_TOKENS):
        return "detail_redacted"
    return text


def _failure_evidence(exc: BaseException) -> str:
    error_type = _safe_failure_type(exc)
    if isinstance(exc, MigrationApplyError):
        reason = str(exc.reason)
        if _SAFE_FAILURE_REASON_RE.fullmatch(reason) is None:
            reason = "redacted"
        detail = _safe_migration_failure_detail(exc.detail)
        return f"error_type={error_type} reason={reason} detail={detail}"
    if isinstance(exc, psycopg2.Error):
        code = getattr(exc, "pgcode", None) or getattr(getattr(exc, "diag", None), "sqlstate", None)
        if not isinstance(code, str) or _SAFE_SQLSTATE_RE.fullmatch(code) is None:
            code = "none"
        return f"error_type={error_type} pgcode={code}"
    if isinstance(exc, OSError):
        code = str(exc.errno) if isinstance(exc.errno, int) else "none"
        return f"error_type={error_type} errno={code}"
    return f"error_type={error_type}"


def _receipt_document(
    *,
    run_id: str,
    started_at: str,
    finished_at: str,
    verdict: str,
    registry: StepRegistry,
    server_version: str,
    server_version_num: int,
    negative_results: Mapping[str, bool],
    replay_ok: bool,
    parse_apply_ok: bool,
    catalog_ok: bool,
    search_path_ok: bool,
    stub_call_ok: bool,
    scratch_destroyed: bool,
    vector_execution: Mapping[str, Any],
    cleanup_proof: Mapping[str, Any],
    strict_acl_evidence: Mapping[str, Any],
    failure_evidence: str | None = None,
    profile: str = "g1",
) -> dict[str, Any]:
    if profile not in {"g1", "g1-r"}:
        raise MigrationConfigurationError("unknown acceptance profile")
    checks_pass = verdict == "pass_green"
    vectors_pass, vectors_fail, vectors_live = _vector_counts(vector_execution)
    notes = "Closed-vector evidence only. vectors.pass counts only the five authorized closed IDs and never credits partial or later-gate rows. pass_green is not final G1 gate approval or owner signoff."
    if failure_evidence:
        notes += " failure_evidence: " + failure_evidence
    steps = []
    for version in range(1, 6):
        step = registry.steps[version]
        steps.append({
            "version": version,
            "name": step.name,
            "reference_path": str(REFERENCE_SQL_DIR / REFERENCE_STEP_FILES[version]),
            "reference_sha256": _sha256_bytes((ROOT / REFERENCE_SQL_DIR / REFERENCE_STEP_FILES[version]).read_bytes()),
            "executable_path": step.source,
            "executable_sha256": step.digest,
            "marker_digest": step.digest,
            "marker_matches_executable": True,
            "function_body_policy": "g1_fail_closed_stub" if version <= 4 else "none",
            "applied": "applied" if checks_pass else "failed",
            "catalog_check": "pass" if catalog_ok else "fail",
        })
    artifact_digests = _artifact_digests(registry)
    freeze_baseline = {
        "freeze_index_path": str(FREEZE_INDEX_PATH),
        "freeze_index_sha256": FREEZE_INDEX_SHA256,
        "validator_sha256": VALIDATOR_SHA256,
        "validation_summary_sha256": VALIDATION_SUMMARY_SHA256,
        "inventory_match": True,
        "accepted_open_deviations": ["D2", "D4", "D5", "D6", "D7", "D8", "D9", "D10"],
    }
    document = {
        "schema_id": "v29-g1-receipt-v3" if profile == "g1-r" else "v29-g1-receipt-v2",
        "v": 3 if profile == "g1-r" else 2,
        "gate": "G1",
        "run_id": run_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "command": (
            ["uv", "run", "--frozen", "python", "-m", "v29.migrations", "accept", "--profile", "g1-r"]
            if profile == "g1-r"
            else ["uv", "run", "--frozen", "python", "-m", "v29.migrations", "accept"]
        ),
        "verdict": verdict,
        "vectors": {
            "total": 48,
            "pass": vectors_pass,
            "fail": vectors_fail,
            "missing": 0,
            "not_applicable": 0,
            "g1_in_scope": 5,
            "g1_partial": 8,
            "later_gate": 35,
            "static_only": 0,
            "live": vectors_live,
            "pending_mapping": 0,
        },
        "vector_execution": dict(vector_execution),
        "cleanup_proof": dict(cleanup_proof),
        "strict_acl_evidence": dict(strict_acl_evidence),
        "external_io_count": 0,
        "retry_count": 0,
        "artifact_digests": artifact_digests,
        "freeze_baseline": freeze_baseline,
        "postgres": {
            "server_version": server_version,
            "server_version_num": server_version_num,
            "major_ok": 180000 <= server_version_num <= 189999,
            "connection": "unix_socket_scratch",
            "database_name_prefix": DATABASE_NAME_PREFIX,
            "apply_principal": "scratch_superuser",
            "dsn_recorded": False,
            "scratch_destroyed": scratch_destroyed,
        },
        "migrations": {
            "order": [STEP_NAMES[version] for version in range(1, 7)],
            "applied_versions": [1, 2, 3, 4, 5],
            "deferred_steps": ["0006_wasm"],
            "six_step_chain_complete": False,
            "loaded_reference_as_is": False,
            "begin_commit_owned_by_runner": True,
            "ledger_rows": 5,
            "unknown_higher_version": False,
            "partial_marker": False,
            "digest_mismatch": False,
            "steps": steps,
        },
        "static_checks": {
            "g0_validate_g0_artifacts": "pass",
            "executable_derivation": "pass",
            "forbidden_shapes": "pass",
            "symlink_escape": "pass",
        },
        "live_checks": {
            "parse_and_apply": "pass" if parse_apply_ok else "fail",
            "replay_idempotent": "pass" if replay_ok else "fail",
            "am_mig_001": "pass" if negative_results and all(negative_results.values()) else "fail",
            "am_mig_002": "pass" if catalog_ok else "fail",
            "search_path_proconfig": "pass" if search_path_ok else "fail",
            "stub_not_reference_sentinel": "pass" if stub_call_ok else "fail",
        },
        "deviations": ["D2", "D4", "D5", "D6", "D7", "D8", "D9", "D10"],
        "deviation_effects": [
            {"id": "D2", "g1_effect": "not_blocking_closed_vector_execution", "blocks_vector_pass": True},
            {"id": "D10", "g1_effect": "blocking_for_live_half", "blocks_vector_pass": False},
        ],
        "notes": notes,
    }
    if profile == "g1-r":
        document["profile"] = "g1-r"
    document["receipt_digest"] = _domain_digest(
        b"v29.g1.receipt.v3" if profile == "g1-r" else b"v29.g1.receipt.v2",
        document,
        "receipt_digest",
    )
    return document


def _accept_g2_registry() -> int:
    """Live acceptance for the G2 sparse-registry profile and B7 evidence pair."""
    started_at = _utc_now()
    run_id = str(uuid.uuid4())
    try:
        static_context = _prepare_g2_static_context()
    except Exception as exc:
        print(f"static_preflight=fail reason={type(exc).__name__}")
        return 1

    registry = static_context.registry
    expected = list(G2_REQUIRED_VERSIONS)
    cleanup_ok = False
    applied: list[int] = []
    replay_ok = False
    server_version_num = 0
    function_rows: tuple[dict[str, Any], ...] = ()
    acl_rows: tuple[dict[str, Any], ...] = ()
    try:
        with ScratchCluster.create(run_id, "g2-registry") as cluster:
            connection = cluster.connect()
            try:
                _version_text, server_version_num = _check_server_version(connection)
                # Baseline first: apply only the frozen 1..5 prefix and validate it
                # with the unexempted G1 catalogue.  Step 7 then runs on top, and the
                # G2-specific assertions below own the later-gate surface.
                baseline = _g1_registry_view(registry)
                baseline_applied = _apply_registered_steps(connection, baseline)
                if baseline_applied != list(G1_REQUIRED_VERSIONS):
                    raise MigrationApplyError(
                        "apply_incomplete", f"baseline applied versions were {baseline_applied}"
                    )
                baseline_live = _validate_live_catalog(
                    connection, baseline, cluster.connect,
                    inventory_versions=G1_REQUIRED_VERSIONS,
                )
                if not baseline_live.all_ok:
                    raise MigrationApplyError(
                        "live_catalog", "frozen G1 baseline validation failed before step 7"
                    )
                applied = _apply_registered_steps(connection, registry)
                # The 1..5 prefix is already committed by the baseline phase, so the
                # full-registry pass must apply exactly the later-gate versions.
                later_expected = [version for version in expected if version not in G1_REQUIRED_VERSIONS]
                if applied != later_expected:
                    raise MigrationApplyError("apply_incomplete", f"applied versions were {applied}")
                replay_ok = _apply_registered_steps(connection, registry) == []
                if not replay_ok:
                    raise MigrationApplyError("replay_not_idempotent", "replay applied versions beyond the first pass")
                _validate_g2_ledger_and_additions(connection, registry)
                function_rows = _read_g2_function_inventory(connection, static_context.manifest, registry.steps[7])
                acl_rows = _read_g2_acl_inventory(connection, function_rows)
            finally:
                connection.close()
        cleanup_ok = _cleanup_proof_ok(cluster.cleanup_proof)
        if not cleanup_ok:
            raise MigrationApplyError("cleanup_incomplete", "scratch cluster cleanup proof is incomplete")
    except PostgreSQLUnavailable as exc:
        print(f"g2_accept=not_run reason={exc}")
        return 2
    except (MigrationApplyError, MigrationConfigurationError, psycopg2.Error, OSError) as exc:
        print(f"g2_accept=fail {_failure_evidence(exc)}")
        return 1

    try:
        gate_entries = _execute_g2_gates(static_context.artifact_digests)
    except G2GateNotRunError as exc:
        print(f"g2_accept=not_run reason=gate_not_run gate={exc.gate}")
        return 2
    except G2GateExecutionError as exc:
        print(f"g2_accept=fail error_type=G2GateExecutionError gate={exc.gate} reason={exc.reason}")
        return 1
    except Exception as exc:
        print(f"g2_accept=fail {_failure_evidence(exc)}")
        return 1

    finished_at = _utc_now()
    try:
        receipt, coverage, expected_context = _build_and_validate_g2_documents(
            static_context,
            run_id=run_id, started_at=started_at, finished_at=finished_at,
            # The receipt records the full applied chain (1..5 + 7), not just the
            # versions the second pass happened to apply.
            server_version_num=server_version_num, applied=expected, replay_idempotent=replay_ok,
            function_rows=function_rows, acl_rows=acl_rows, cleanup_proof=cluster.cleanup_proof,
            gate_entries=gate_entries,
        )
    except Exception as exc:
        print(f"g2_accept=fail {_failure_evidence(exc)}")
        return 1

    receipt_dir = SCRATCH_ROOT / "receipts"
    coverage_path = receipt_dir / f"{run_id}-coverage.json"
    receipt_path = receipt_dir / f"{run_id}-receipt.json"
    try:
        _write_private_json(coverage_path, coverage)
        _write_private_json(receipt_path, receipt)
        _validate_persisted_g2_pair(coverage_path, receipt_path, coverage, receipt, expected_context)
    except Exception as exc:
        print(f"g2_accept=fail {_failure_evidence(exc)}")
        return 1

    print(
        "g2_accept=pass applied={applied} reserved_hole={hole} cleanup={cleanup} started={started}".format(
            applied=",".join(str(version) for version in expected),
            hole=",".join(str(version) for version in sorted(G2_RESERVED_HOLE_VERSIONS)),
            cleanup="pass" if cleanup_ok else "fail",
            started=started_at,
        )
    )
    print(
        "g2_evidence=pass run_id={run_id} gates={gate_count} cases={cases} receipt_digest={receipt_digest} coverage_digest={coverage_digest} matrix_row_set_digest={matrix_digest}".format(
            run_id=run_id,
            gate_count=len(gate_entries),
            cases=sum(int(entry["case_count"]) for entry in gate_entries),
            receipt_digest=receipt["receipt_digest"],
            coverage_digest=coverage["coverage_digest"],
            matrix_digest=static_context.matrix_row_set.digest,
        )
    )
    return 0


def _accept_g5_registry() -> int:
    """Apply the g5 chain on a scratch cluster and prove cleanup.

    This path does not run G1/G2 vectors and does not claim guest execution.
    """
    started_at = _utc_now()
    run_id = str(uuid.uuid4())
    try:
        registry = _load_step_registry(profile="g5")
    except MigrationConfigurationError as exc:
        print(f"g5_accept=fail reason=registry:{exc}")
        return 1
    expected = list(G5_REQUIRED_VERSIONS)
    try:
        with ScratchCluster.create(run_id, "g5-registry") as cluster:
            _stage_g5_executor_extension(cluster.install_dir)
            connection = cluster.connect()
            try:
                _check_server_version(connection)
                applied = _apply_registered_steps(connection, registry)
                if applied != expected:
                    raise MigrationApplyError("apply_incomplete", f"applied versions were {applied}")
                if _apply_registered_steps(connection, registry) != []:
                    raise MigrationApplyError("replay_not_idempotent", "g5 replay applied versions")
                _assert_g5_executor_extension_loaded(connection)
            finally:
                connection.close()
        if not _cleanup_proof_ok(cluster.cleanup_proof):
            raise MigrationApplyError("cleanup_failed", "g5 scratch cluster cleanup proof failed")
    except PostgreSQLUnavailable as exc:
        print(f"g5_accept=not_run reason={exc}")
        return 2
    except (MigrationApplyError, psycopg2.Error, OSError) as exc:
        print(f"g5_accept=fail {_failure_evidence(exc)}")
        return 1
    print(
        "g5_accept=pass applied={applied} cleanup=pass started={started}".format(
            applied=",".join(str(version) for version in expected),
            started=started_at,
        )
    )
    return 0


def _assert_stream_contract_loaded(connection) -> None:
    expected_kinds = tuple(
        sorted(
            (
                (entry["kind"], entry["schema_id"], entry["validator_version"], entry["enabled"])
                for entry in _G8S_STREAM_EXPECTED_KINDS
            ),
            key=lambda row: row[0],
        )
    )
    with connection.cursor() as cursor:
        for table in _G8S_STREAM_EXPECTED_TABLES:
            cursor.execute("SELECT to_regclass(%s)", (table,))
            if cursor.fetchone()[0] is None:
                raise MigrationApplyError("stream_contract_invalid", f"stream table {table} is absent")
        cursor.execute(
            "SELECT kind, schema_id, validator_version, enabled FROM v29_cordis.run_stream_event_kinds ORDER BY kind"
        )
        rows = tuple(cursor.fetchall())
        if rows != expected_kinds:
            raise MigrationApplyError("stream_contract_invalid", f"stream kind registry rows were {rows}")
        for function in (
            "v29_cordis.run_stream_closed_payload_valid(jsonb)",
            "v29_cordis.run_stream_is_sealed(uuid)",
            "v29_cordis.seal_run_stream(uuid)",
            "v29_cordis.run_stream_append(bytea)",
        ):
            cursor.execute("SELECT to_regprocedure(%s)", (function,))
            if cursor.fetchone()[0] is None:
                raise MigrationApplyError("stream_contract_invalid", f"stream function {function} is absent")
    connection.rollback()


def _assert_model_text_contract_loaded(connection) -> None:
    """Assert the applied G8S-NEXT model-text contract, not just its bytes.

    It mirrors ``_assert_stream_contract_loaded`` for the seven-kind registry
    (six Harness kinds plus the additive model-text kind) and then proves the
    narrow ACL: only v29_runtime may execute the writer, nobody may execute the
    internal step-17 append seam through it, and no role gains direct DML on the
    stream authority tables.
    """
    expected_kinds = tuple(
        sorted(
            [
                (entry["kind"], entry["schema_id"], entry["validator_version"], entry["enabled"])
                for entry in _G8S_STREAM_EXPECTED_KINDS
            ]
            + [(G8S_MODEL_TEXT_KIND, G8S_MODEL_TEXT_SCHEMA_ID, 1, True)],
            key=lambda row: row[0],
        )
    )
    with connection.cursor() as cursor:
        for table in _G8S_STREAM_EXPECTED_TABLES:
            cursor.execute("SELECT to_regclass(%s)", (table,))
            if cursor.fetchone()[0] is None:
                raise MigrationApplyError("stream_contract_invalid", f"stream table {table} is absent")
        cursor.execute(
            "SELECT kind, schema_id, validator_version, enabled FROM v29_cordis.run_stream_event_kinds ORDER BY kind"
        )
        rows = tuple(cursor.fetchall())
        if rows != expected_kinds:
            raise MigrationApplyError("stream_contract_invalid", f"model-text kind registry rows were {rows}")
        for function in (
            "v29_cordis.run_stream_closed_payload_valid(jsonb)",
            "v29_cordis.run_stream_is_sealed(uuid)",
            "v29_cordis.seal_run_stream(uuid)",
            "v29_cordis.run_stream_append(bytea)",
            G8S_MODEL_TEXT_VALIDATOR,
            G8S_MODEL_TEXT_WRITER,
        ):
            cursor.execute("SELECT to_regprocedure(%s)", (function,))
            if cursor.fetchone()[0] is None:
                raise MigrationApplyError("stream_contract_invalid", f"stream function {function} is absent")
        cursor.execute(
            """
            SELECT p.prosecdef, p.provolatile, pg_get_userbyid(p.proowner),
                   p.proconfig, p.prorettype = 'bytea'::regtype
            FROM pg_proc AS p
            WHERE p.oid = to_regprocedure(%s)
            """,
            (G8S_MODEL_TEXT_WRITER,),
        )
        writer = cursor.fetchone()
        if writer is None:
            raise MigrationApplyError("stream_contract_invalid", "model-text writer catalog row is absent")
        security_definer, volatility, owner, config, returns_bytea = writer
        if not security_definer or volatility != "v" or not returns_bytea:
            raise MigrationApplyError("stream_contract_invalid", "model-text writer attributes differ")
        if owner != "v29_cordis_executor":
            raise MigrationApplyError("stream_contract_invalid", "model-text writer owner differs")
        if tuple(config or ()) != ("search_path=pg_catalog, v29_cordis, pg_temp",):
            raise MigrationApplyError("stream_contract_invalid", f"model-text writer search_path differs: {config}")
        cursor.execute(
            """
            SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_operator', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_readonly', p.oid, 'EXECUTE'),
                   (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                     WHERE acl.grantee = 0)
            FROM pg_proc AS p WHERE p.oid = to_regprocedure(%s)
            """,
            (G8S_MODEL_TEXT_WRITER,),
        )
        runtime_execute, loader_execute, operator_execute, readonly_execute, public_rows = cursor.fetchone()
        if runtime_execute is not True:
            raise MigrationApplyError("stream_contract_invalid", "model-text writer is not executable by v29_runtime")
        for granted in (loader_execute, operator_execute, readonly_execute):
            if granted is not False:
                raise MigrationApplyError("stream_contract_invalid", "model-text writer ACL is wider than v29_runtime")
        if int(public_rows) != 0:
            raise MigrationApplyError("stream_contract_invalid", "model-text writer still grants PUBLIC")
        cursor.execute(
            """
            SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_readonly', p.oid, 'EXECUTE')
            FROM pg_proc AS p WHERE p.oid = to_regprocedure('v29_cordis.run_stream_append(bytea)')
            """
        )
        append_acl = cursor.fetchone()
        if append_acl is not None and any(bool(value) for value in append_acl):
            raise MigrationApplyError(
                "stream_contract_invalid", "the internal step-17 append seam became publicly executable"
            )
        for role in ("v29_runtime", "v29_loader_admin", "v29_operator", "v29_readonly"):
            for table in (
                "v29_cordis.events",
                "v29_cordis.run_stream_entries",
                "v29_cordis.run_stream_producers",
                "v29_cordis.event_allocator",
            ):
                for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                    cursor.execute("SELECT has_table_privilege(%s, %s, %s)", (role, table, privilege))
                    if cursor.fetchone()[0] is not False:
                        raise MigrationApplyError(
                            "stream_contract_invalid", f"{role} holds {privilege} on {table}"
                        )
        cursor.execute(
            """
            SELECT count(*)
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            CROSS JOIN aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) acl
            WHERE n.nspname = 'v29_cordis'
              AND c.relname IN ('events', 'run_stream_entries', 'run_stream_producers', 'event_allocator')
              AND acl.grantee = 0
              AND acl.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE')
            """
        )
        if int(cursor.fetchone()[0]) != 0:
            raise MigrationApplyError("stream_contract_invalid", "PUBLIC holds write privilege on stream authority")
        cursor.execute(
            """
            SELECT column_name FROM information_schema.columns
             WHERE table_schema = 'v29_cordis' AND table_name = 'run_stream_producers'
               AND column_name IN ('claim_attempt', 'claim_fence')
            """
        )
        columns = {str(row[0]) for row in cursor.fetchall()}
        if columns != {"claim_attempt", "claim_fence"}:
            raise MigrationApplyError("stream_contract_invalid", "model-text producer claim columns are absent")
    connection.rollback()


def _assert_terminal_seal_contract_loaded(connection) -> None:
    """Assert the applied G8S-NEXT S5 terminal-seal contract.

    Proves three things at the catalog level, not just from the step bytes:

    * the single ``runs_terminal_stream_seal`` trigger is attached to
      ``v29_cordis.runs`` as an ``AFTER UPDATE OF status`` row trigger whose
      ``WHEN`` clause names exactly the four frozen terminal statuses and
      requires a status change;
    * its function is a fixed-``search_path`` SECURITY DEFINER function owned by
      the Cordis executor and executable by nobody through a direct EXECUTE
      grant, so the only path to a seal is the trigger;
    * migration 17's ``seal_run_stream`` grant was not widened and no role or
      PUBLIC gained direct DML on the stream authority tables.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT pg_get_triggerdef(t.oid), t.tgenabled, p.prosecdef,
                   pg_get_userbyid(p.proowner), p.proconfig,
                   pg_get_function_identity_arguments(p.oid)
              FROM pg_trigger AS t
              JOIN pg_class AS c ON c.oid = t.tgrelid
              JOIN pg_namespace AS n ON n.oid = c.relnamespace
              JOIN pg_proc AS p ON p.oid = t.tgfoid
             WHERE n.nspname = 'v29_cordis' AND c.relname = 'runs' AND NOT t.tgisinternal
               AND t.tgname = %s
            """,
            (G8S_TERMINAL_SEAL_TRIGGER,),
        )
        row = cursor.fetchone()
        if row is None:
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal trigger is absent")
        definition, enabled, security_definer, owner, config, arguments = row
        lowered = str(definition).lower()
        if enabled not in ("O", "A"):
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal trigger is disabled")
        if "after update of status on v29_cordis.runs" not in lowered:
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal trigger is not a status trigger")
        for status in G8S_TERMINAL_SEAL_TERMINAL_STATUSES:
            if "'" + status + "'" not in lowered:
                raise MigrationApplyError(
                    "terminal_seal_contract_invalid", f"terminal-seal trigger does not name {status}"
                )
        if "'blocked_unknown'" in lowered:
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal trigger seals blocked_unknown")
        if "when" not in lowered or "old.status is distinct from new.status" not in lowered:
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal trigger fires on repeated writes")
        if security_definer is not True or owner != "v29_cordis_executor":
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal function is not a definer")
        if tuple(config or ()) != ("search_path=pg_catalog, v29_cordis, pg_temp",):
            raise MigrationApplyError(
                "terminal_seal_contract_invalid", f"terminal-seal search_path differs: {config}"
            )
        if arguments != "":
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal function takes arguments")
        cursor.execute(
            """
            SELECT p.oid::regprocedure::text, p.prorettype = 'trigger'::regtype,
                   (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                     WHERE acl.grantee = 0)
              FROM pg_proc AS p WHERE p.oid = to_regprocedure(%s)
            """,
            (G8S_TERMINAL_SEAL_FUNCTION,),
        )
        function_row = cursor.fetchone()
        if function_row is None:
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal function is absent")
        signature, returns_trigger, public_grants = function_row
        if signature != G8S_TERMINAL_SEAL_FUNCTION or not returns_trigger:
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal function signature differs")
        if int(public_grants) != 0:
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal function grants PUBLIC")
        cursor.execute(
            """
            SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_operator', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_readonly', p.oid, 'EXECUTE')
              FROM pg_proc AS p WHERE p.oid = to_regprocedure(%s)
            """,
            (G8S_TERMINAL_SEAL_FUNCTION,),
        )
        if any(bool(value) for value in cursor.fetchone()):
            raise MigrationApplyError(
                "terminal_seal_contract_invalid", "terminal-seal function is directly executable by a role"
            )
        cursor.execute(
            """
            SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_operator', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_readonly', p.oid, 'EXECUTE'),
                   (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                     WHERE acl.grantee = 0)
              FROM pg_proc AS p WHERE p.oid = to_regprocedure('v29_cordis.seal_run_stream(uuid)')
            """
        )
        seal_acl = cursor.fetchone()
        if seal_acl is None:
            raise MigrationApplyError("terminal_seal_contract_invalid", "seal_run_stream is absent")
        if any(bool(value) for value in seal_acl[:4]) or int(seal_acl[4]) != 0:
            raise MigrationApplyError(
                "terminal_seal_contract_invalid", "step 30 widened the step-17 seal_run_stream grant"
            )
        cursor.execute(
            "SELECT pg_get_functiondef(p.oid) FROM pg_proc AS p "
            "WHERE p.oid = to_regprocedure(%s)",
            (G8S_TERMINAL_SEAL_FUNCTION,),
        )
        body_row = cursor.fetchone()
        if body_row is None:
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal function body is absent")
        body = str(body_row[0])
        if "pg_advisory_xact_lock" in body:
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal takes the advisory lock")
        if body.count("seal_run_stream(") != 1 or "seal_run_stream(NEW.run_id)" not in body:
            raise MigrationApplyError("terminal_seal_contract_invalid", "terminal-seal body is not the single seal call")
        for role in ("v29_runtime", "v29_loader_admin", "v29_operator", "v29_readonly"):
            for table in (
                "v29_cordis.events",
                "v29_cordis.run_stream_entries",
                "v29_cordis.run_stream_producers",
                "v29_cordis.run_stream_state",
                "v29_cordis.event_allocator",
            ):
                for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                    cursor.execute("SELECT has_table_privilege(%s, %s, %s)", (role, table, privilege))
                    if cursor.fetchone()[0] is not False:
                        raise MigrationApplyError(
                            "terminal_seal_contract_invalid", f"{role} holds {privilege} on {table}"
                        )
    connection.rollback()


def _assert_native_service_contract_loaded(connection) -> None:
    """Assert the applied G10 N1 native_service contract on the live catalog."""

    with connection.cursor() as cursor:
        _validate_native_service_marked_catalog(cursor, MIGRATION_CATALOG[G8S_NATIVE_SERVICE_STEP_VERSION])
    connection.rollback()


def _assert_harness_contract_loaded(connection, registry: StepRegistry) -> None:
    step = registry.steps.get(18)
    if step is None:
        raise MigrationApplyError("harness_contract_invalid", "harness registry lacks step 18")
    replacement = _g5h_harness_replacement_spec(step)
    with connection.cursor() as cursor:
        catalog = _g5h_harness_catalog_row(cursor)
        if catalog is None:
            raise MigrationApplyError("harness_contract_invalid", "event_payload_valid is absent")
        if not _g5h_harness_function_matches_catalog(catalog, replacement):
            raise MigrationApplyError("harness_contract_invalid", "event_payload_valid differs from the guarded step")
        cursor.execute("SELECT v29_cordis.event_payload_valid('receipt', '{}'::jsonb)")
        if cursor.fetchone()[0] is not True:
            raise MigrationApplyError("harness_contract_invalid", "receipt validator behavior changed")
        cursor.execute("SELECT v29_cordis.event_payload_valid('harness.prepared', '{}'::jsonb)")
        if cursor.fetchone()[0] is not False:
            raise MigrationApplyError("harness_contract_invalid", "empty harness payload was accepted")
        cursor.execute("SELECT v29_cordis.event_payload_valid('harness.unknown_kind', '{}'::jsonb)")
        if cursor.fetchone()[0] is not False:
            raise MigrationApplyError("harness_contract_invalid", "unknown harness kind was accepted")
    connection.rollback()


def _assert_episode_contract_loaded(connection, registry: StepRegistry) -> None:
    step = registry.steps.get(19)
    if step is None:
        raise MigrationApplyError("episode_contract_invalid", "episode registry lacks step 19")
    manifest = _load_episode_guarded_manifest()
    if step.version != manifest["version"] or step.name != manifest["step_name"]:
        raise MigrationApplyError("episode_contract_invalid", "episode step identity differs from the manifest")
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)", (manifest["tables"][0]["name"],))
        if cursor.fetchone()[0] is None:
            raise MigrationApplyError("episode_contract_invalid", "episode_snapshots table is absent")
        cursor.execute(
            "SELECT to_regprocedure('v29_cordis.harness_episode_snapshot_cas(bytea)')"
        )
        if cursor.fetchone()[0] is None:
            raise MigrationApplyError("episode_contract_invalid", "harness_episode_snapshot_cas is absent")
        cursor.execute(
            "SELECT v29_cordis.harness_episode_snapshot_cas(%s::bytea)",
            (_episode_contract_probe_request(),),
        )
        raw = cursor.fetchone()[0]
        if isinstance(raw, memoryview):
            raw = raw.tobytes()
        if not isinstance(raw, bytes):
            raise MigrationApplyError("episode_contract_invalid", "episode CAS response is not bytes")
        response = json.loads(raw.decode("utf-8"))
        if response.get("disposition") != "not_found" or response.get("reason") != "episode_not_found":
            raise MigrationApplyError("episode_contract_invalid", f"episode read probe returned {response}")
    connection.rollback()


def _episode_contract_probe_request() -> bytes:
    payload = {"v": 1, "operation": "read", "episode_id": str(uuid.uuid4())}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _assert_cleanup_debt_contract_loaded(connection, registry: StepRegistry) -> None:
    step = registry.steps.get(20)
    if step is None:
        raise MigrationApplyError("cleanup_debt_contract_invalid", "cleanup debt registry lacks step 20")
    manifest = _load_cleanup_debt_guarded_manifest()
    if step.version != manifest["version"] or step.name != manifest["step_name"]:
        raise MigrationApplyError("cleanup_debt_contract_invalid", "cleanup debt step identity differs from the manifest")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT to_regprocedure('v29_cordis.harness_record_cleanup_debt(bytea)')"
        )
        if cursor.fetchone()[0] is None:
            raise MigrationApplyError("cleanup_debt_contract_invalid", "harness_record_cleanup_debt is absent")
        cursor.execute(
            "SELECT v29_cordis.harness_record_cleanup_debt(%s::bytea)",
            (_cleanup_debt_contract_probe_request(),),
        )
        raw = cursor.fetchone()[0]
        if isinstance(raw, memoryview):
            raw = raw.tobytes()
        if not isinstance(raw, bytes):
            raise MigrationApplyError("cleanup_debt_contract_invalid", "cleanup debt response is not bytes")
        response = json.loads(raw.decode("utf-8"))
        if response.get("disposition") != "refused" or response.get("reason") != "episode_not_found":
            raise MigrationApplyError("cleanup_debt_contract_invalid", f"cleanup debt probe returned {response}")
    connection.rollback()


def _cleanup_debt_contract_probe_request() -> bytes:
    payload = {
        "v": 1,
        "episode_id": str(uuid.uuid4()),
        "fiber_id": str(uuid.uuid4()),
        "effect_id": None,
        "contribution_id": None,
        "contribution_seq": None,
        "reason_code": "teardown_failed",
        "evidence_digest": "0" * 64,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _accept_g7_registry() -> int:
    """Apply the g7 chain on a scratch cluster, check probe 37, and prove cleanup.

    This path installs the default-closed host import catalog only.  It does not
    install a host native symbol, does not publish an enable policy, and claims
    no guest execution.
    """
    started_at = _utc_now()
    run_id = str(uuid.uuid4())
    try:
        registry = _load_step_registry(profile="g7")
    except MigrationConfigurationError as exc:
        print(f"g7_accept=fail reason=registry:{exc}")
        return 1
    expected = list(G7_REQUIRED_VERSIONS)
    try:
        with ScratchCluster.create(run_id, "g7-registry") as cluster:
            _stage_g5_executor_extension(cluster.install_dir)
            connection = cluster.connect()
            try:
                _check_server_version(connection)
                applied = _apply_registered_steps(connection, registry)
                if applied != expected:
                    raise MigrationApplyError("apply_incomplete", f"g7 applied versions were {applied}")
                if _apply_registered_steps(connection, registry) != []:
                    raise MigrationApplyError("replay_not_idempotent", "g7 replay applied versions")
                _assert_g5_executor_extension_loaded(connection)
                _assert_host_import_contract_loaded(connection, registry)
                with connection.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (37, '0037_unknown', %s)",
                        ("0" * 64,),
                    )
                connection.commit()
                try:
                    _apply_registered_steps(connection, registry)
                except MigrationApplyError as exc:
                    if exc.reason != "unknown_higher_version":
                        raise
                else:
                    raise MigrationApplyError("probe_not_rejected", "g7 unknown probe 37 was accepted")
                connection.rollback()
            finally:
                connection.close()
        if not _cleanup_proof_ok(cluster.cleanup_proof):
            raise MigrationApplyError("cleanup_failed", "g7 scratch cluster cleanup proof failed")

        # A real old-G7-2 ledger must acquire the new reader only through 28.
        registry27 = replace(
            registry,
            steps={version: step for version, step in registry.steps.items() if version <= 27},
            declarations={version: declaration for version, declaration in registry.declarations.items() if version <= 27},
        )
        with ScratchCluster.create(run_id + "-upgrade", "g7-upgrade") as upgrade_cluster:
            _stage_g5_executor_extension(upgrade_cluster.install_dir)
            connection = upgrade_cluster.connect()
            try:
                _check_server_version(connection)
                if _apply_registered_steps(connection, registry27) != expected[:-1]:
                    raise MigrationApplyError("apply_incomplete", "g7 upgrade did not first apply through 27")
                if _apply_registered_steps(connection, registry) != [28]:
                    raise MigrationApplyError("apply_incomplete", "g7 upgrade did not apply exactly step 28")
                if _apply_registered_steps(connection, registry) != []:
                    raise MigrationApplyError("replay_not_idempotent", "g7 upgrade replay applied versions")
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_get_userbyid(p.proowner), "
                        "has_function_privilege('v29_wasm_extension_owner', 'pgagent_wasm.host_execution_identity_get(bytea)', 'EXECUTE'), "
                        "has_function_privilege('public', 'pgagent_wasm.host_execution_identity_get(bytea)', 'EXECUTE') "
                        "FROM pg_proc p WHERE p.oid = to_regprocedure('pgagent_wasm.host_execution_identity_get(bytea)')"
                    )
                    row = cursor.fetchone()
                if row != ("v29_cordis_executor", True, False):
                    raise MigrationApplyError("object_missing", f"g7 upgrade reader owner/ACL is {row}")
            finally:
                connection.close()
        if not _cleanup_proof_ok(upgrade_cluster.cleanup_proof):
            raise MigrationApplyError("cleanup_failed", "g7 upgrade scratch cluster cleanup proof failed")
    except PostgreSQLUnavailable as exc:
        print(f"g7_accept=not_run reason={exc}")
        return 2
    except (MigrationApplyError, psycopg2.Error, OSError) as exc:
        print(f"g7_accept=fail {_failure_evidence(exc)}")
        return 1
    print(
        "g7_accept=pass applied={applied} probe=37 cleanup=pass started={started}".format(
            applied=",".join(str(version) for version in expected),
            started=started_at,
        )
    )
    return 0


def _assert_host_import_contract_loaded(connection, registry: StepRegistry) -> None:
    """Assert the installed step 26 catalog is present, closed, and DML-free."""
    step = registry.steps.get(26)
    if step is None:
        raise MigrationApplyError("host_import_contract_invalid", "g7 registry lacks step 26")
    manifest = _host_import_manifest_witness()
    if step.version != manifest["version"] or step.name != manifest["step_name"]:
        raise MigrationApplyError("host_import_contract_invalid", "host import step identity differs from the manifest")
    with connection.cursor() as cursor:
        for table in manifest["tables"]:
            cursor.execute("SELECT to_regclass(%s)", (table,))
            if cursor.fetchone()[0] is None:
                raise MigrationApplyError("host_import_contract_invalid", f"host import table {table} is absent")
        cursor.execute("SELECT count(*) FROM pgagent_wasm.host_import_policy")
        if cursor.fetchone()[0] != 0:
            raise MigrationApplyError("host_import_contract_invalid", "migration 26 published a host import policy")
        for table in manifest["tables"]:
            cursor.execute(
                """
                SELECT has_table_privilege('v29_readonly', %s, 'SELECT'),
                       has_table_privilege('v29_wasm_executor', %s, 'INSERT'),
                       has_table_privilege('v29_loader_admin', %s, 'INSERT')
                """,
                (table, table, table),
            )
            readonly_select, executor_insert, loader_insert = cursor.fetchone()
            if readonly_select is not True:
                raise MigrationApplyError("host_import_contract_invalid", f"{table} lacks readonly SELECT")
            if executor_insert or loader_insert:
                raise MigrationApplyError("host_import_contract_invalid", f"{table} grants direct DML")
        for role in ("v29_loader_admin", "v29_wasm_executor", "v29_readonly"):
            cursor.execute(
                "SELECT has_function_privilege(%s, 'pgagent_wasm.host_import_policy_publish(bytea)', 'EXECUTE')",
                (role,),
            )
            publish_execute = cursor.fetchone()[0]
            if publish_execute is not (role == "v29_loader_admin"):
                raise MigrationApplyError(
                    "host_import_contract_invalid",
                    f"host_import_policy_publish EXECUTE for {role} was {publish_execute}",
                )
        for role in ("v29_readonly", "v29_loader_admin", "v29_wasm_executor"):
            cursor.execute(
                "SELECT has_function_privilege(%s, 'pgagent_wasm.execute_host_step(bytea)', 'EXECUTE')",
                (role,),
            )
            entry_execute = cursor.fetchone()[0]
            if entry_execute is not (role == "v29_wasm_executor"):
                raise MigrationApplyError(
                    "host_import_contract_invalid",
                    f"execute_host_step EXECUTE for {role} was {entry_execute}",
                )
        cursor.execute("SELECT to_regprocedure('pgagent_wasm._execute_host_step_native(bytea)')")
        if cursor.fetchone()[0] is not None:
            raise MigrationApplyError("host_import_contract_invalid", "step 26 installed a host native symbol")
        # Default-closed proof: a well-formed root envelope naming a policy id
        # with no row refuses with `host_import_disabled` before the native
        # symbol is even resolved, and no host row, frame or receipt is written.
        # A `{}` payload is NOT accepted as evidence here: it is refused earlier
        # as `malformed_envelope`, which proves shape validation, not closure.
        cursor.execute("SELECT convert_from(pgagent_wasm.execute_host_step(%s::bytea), 'UTF8')", (HOST_IMPORT_CLOSED_PROBE,))
        response = json.loads(cursor.fetchone()[0])
        if response.get("disposition") != "refused" or response.get("reason_code") != "host_import_disabled":
            raise MigrationApplyError("host_import_contract_invalid", f"host entry is not default closed: {response}")
        if response.get("policy_present") != "false":
            raise MigrationApplyError("host_import_contract_invalid", f"host entry reports a policy for an absent id: {response}")
        cursor.execute("SELECT convert_from(pgagent_wasm.execute_host_step('\x7b7d'::bytea), 'UTF8')")
        shape_only = json.loads(cursor.fetchone()[0])
        if shape_only.get("reason_code") != "malformed_envelope":
            raise MigrationApplyError(
                "host_import_contract_invalid",
                f"a payload without policy_id must be malformed, saw {shape_only}",
            )
        for table in ("pgagent_wasm.step_execution_links", "pgagent_wasm.step_query_logs",
                      "pgagent_wasm.host_callback_registrations", "pgagent_wasm.query_registrations",
                      "pgagent_wasm.host_import_policy"):
            cursor.execute(f"SELECT count(*) FROM {table}")
            if cursor.fetchone()[0] != 0:
                raise MigrationApplyError("host_import_contract_invalid", f"{table} is not empty after migration 26")
    connection.rollback()


def _accept_g8s_registry() -> int:
    """Apply the g8s chain on a scratch cluster, check probe 37, and prove cleanup."""
    started_at = _utc_now()
    run_id = str(uuid.uuid4())
    try:
        registry = _load_step_registry(profile="g8s")
    except MigrationConfigurationError as exc:
        print(f"g8s_accept=fail reason=registry:{exc}")
        return 1
    expected = list(G8S_REQUIRED_VERSIONS)
    try:
        with ScratchCluster.create(run_id, "g8s-registry") as cluster:
            _stage_g5_executor_extension(cluster.install_dir)
            connection = cluster.connect()
            try:
                _check_server_version(connection)
                applied = _apply_registered_steps(connection, registry)
                if applied != expected:
                    raise MigrationApplyError("apply_incomplete", f"g8s applied versions were {applied}")
                if _apply_registered_steps(connection, registry) != []:
                    raise MigrationApplyError("replay_not_idempotent", "g8s replay applied versions")
                _assert_g5_executor_extension_loaded(connection)
                _assert_stream_contract_loaded(connection)
                with connection.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (37, '0037_unknown', %s)",
                        ("0" * 64,),
                    )
                connection.commit()
                try:
                    _apply_registered_steps(connection, registry)
                except MigrationApplyError as exc:
                    if exc.reason != "unknown_higher_version":
                        raise
                else:
                    raise MigrationApplyError("probe_not_rejected", "g8s unknown probe 37 was accepted")
            finally:
                connection.close()
        if not _cleanup_proof_ok(cluster.cleanup_proof):
            raise MigrationApplyError("cleanup_failed", "g8s scratch cluster cleanup proof failed")
    except PostgreSQLUnavailable as exc:
        print(f"g8s_accept=not_run reason={exc}")
        return 2
    except (MigrationApplyError, psycopg2.Error, OSError) as exc:
        print(f"g8s_accept=fail {_failure_evidence(exc)}")
        return 1
    print(
        "g8s_accept=pass applied={applied} probe=37 cleanup=pass started={started}".format(
            applied=",".join(str(version) for version in expected),
            started=started_at,
        )
    )
    return 0


def _accept_g8_local_agent_registry() -> int:
    """Apply the g8-local-agent chain on a scratch cluster, check probe 37, and prove cleanup."""
    started_at = _utc_now()
    run_id = str(uuid.uuid4())
    try:
        registry = _load_step_registry(profile="g8-local-agent")
    except MigrationConfigurationError as exc:
        print(f"g8_local_agent_accept=fail reason=registry:{exc}")
        return 1
    expected = list(G8_LOCAL_AGENT_REQUIRED_VERSIONS)
    try:
        with ScratchCluster.create(run_id, "g8-local-agent-registry") as cluster:
            _stage_g5_executor_extension(cluster.install_dir)
            connection = cluster.connect()
            try:
                _check_server_version(connection)
                applied = _apply_registered_steps(connection, registry)
                if applied != expected:
                    raise MigrationApplyError("apply_incomplete", f"g8-local-agent applied versions were {applied}")
                if _apply_registered_steps(connection, registry) != []:
                    raise MigrationApplyError("replay_not_idempotent", "g8-local-agent replay applied versions")
                _assert_g5_executor_extension_loaded(connection)
                _assert_model_text_contract_loaded(connection)
                _assert_terminal_seal_contract_loaded(connection)
                _assert_native_service_contract_loaded(connection)
                with connection.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (37, '0037_unknown', %s)",
                        ("0" * 64,),
                    )
                connection.commit()
                try:
                    _apply_registered_steps(connection, registry)
                except MigrationApplyError as exc:
                    if exc.reason != "unknown_higher_version":
                        raise
                else:
                    raise MigrationApplyError("probe_not_rejected", "g8-local-agent unknown probe 37 was accepted")
            finally:
                connection.close()
        if not _cleanup_proof_ok(cluster.cleanup_proof):
            raise MigrationApplyError("cleanup_failed", "g8-local-agent scratch cluster cleanup proof failed")
    except PostgreSQLUnavailable as exc:
        print(f"g8_local_agent_accept=not_run reason={exc}")
        return 2
    except (MigrationApplyError, psycopg2.Error, OSError) as exc:
        print(f"g8_local_agent_accept=fail {_failure_evidence(exc)}")
        return 1
    print(
        "g8_local_agent_accept=pass applied={applied} probe=37 cleanup=pass started={started}".format(
            applied=",".join(str(version) for version in expected),
            started=started_at,
        )
    )
    return 0


def _accept_g8s_next_registry() -> int:
    """Apply the g8s-next chain on a scratch cluster, check probe 37, and prove cleanup."""
    started_at = _utc_now()
    run_id = str(uuid.uuid4())
    try:
        registry = _load_step_registry(profile="g8s-next")
    except MigrationConfigurationError as exc:
        print(f"g8s_next_accept=fail reason=registry:{exc}")
        return 1
    expected = list(G8S_NEXT_REQUIRED_VERSIONS)
    try:
        with ScratchCluster.create(run_id, "g8s-next-registry") as cluster:
            _stage_g5_executor_extension(cluster.install_dir)
            connection = cluster.connect()
            try:
                _check_server_version(connection)
                applied = _apply_registered_steps(connection, registry)
                if applied != expected:
                    raise MigrationApplyError("apply_incomplete", f"g8s-next applied versions were {applied}")
                if _apply_registered_steps(connection, registry) != []:
                    raise MigrationApplyError("replay_not_idempotent", "g8s-next replay applied versions")
                _assert_g5_executor_extension_loaded(connection)
                _assert_model_text_contract_loaded(connection)
                _assert_terminal_seal_contract_loaded(connection)
                with connection.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (37, '0037_unknown', %s)",
                        ("0" * 64,),
                    )
                connection.commit()
                try:
                    _apply_registered_steps(connection, registry)
                except MigrationApplyError as exc:
                    if exc.reason != "unknown_higher_version":
                        raise
                else:
                    raise MigrationApplyError("probe_not_rejected", "g8s-next unknown probe 37 was accepted")
            finally:
                connection.close()
        if not _cleanup_proof_ok(cluster.cleanup_proof):
            raise MigrationApplyError("cleanup_failed", "g8s-next scratch cluster cleanup proof failed")
    except PostgreSQLUnavailable as exc:
        print(f"g8s_next_accept=not_run reason={exc}")
        return 2
    except (MigrationApplyError, psycopg2.Error, OSError) as exc:
        print(f"g8s_next_accept=fail {_failure_evidence(exc)}")
        return 1
    print(
        "g8s_next_accept=pass applied={applied} probe=37 cleanup=pass started={started}".format(
            applied=",".join(str(version) for version in expected),
            started=started_at,
        )
    )
    return 0


ASYNC_ADMISSION_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "async_ddl_manifest.json"
ASYNC_ADMISSION_GUARDED_SCHEMA_ID = "v29-g9-async-admission-ddl-manifest-v1"
ASYNC_ADMISSION_GUARDED_STEP_VERSION = 34
ASYNC_ADMISSION_GUARDED_STEP_NAME = "0034_wasm_async_admission"
ASYNC_ADMISSION_GUARDED_DEPENDS_ON = (28,)
ASYNC_ADMISSION_GUARDED_STEP_SHA256 = "0722878eb7add958bb4c9fe15558d97a278924602030ce9a6305e3b3289134f5"
ASYNC_ADMISSION_GUARDED_STEP_BYTES = 144183
ASYNC_ADMISSION_GUARDED_MANIFEST_SHA256 = "1eb59a07d60c596503b687eaff67cd3dc35013e1d33984911c2a484e015bd614"
ASYNC_ADMISSION_GUARDED_OWNER = "v29_wasm_extension_owner"
ASYNC_ADMISSION_PROFILE_ID = "v29-wasm-async-admission-profile-v1"
ASYNC_ADMISSION_CONTRACT_ID = "pgagent:fiber-async@1.0.0#fiber"
ASYNC_ADMISSION_REGISTRATION_SCHEMA_ID = "v29-wasm-async-expected-contract-v1"
ASYNC_ADMISSION_PARSER = "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0"
ASYNC_ADMISSION_APPROVAL_TARGET = "pg18-aarch64-apple-darwin"
ASYNC_ADMISSION_CREATED_TABLES = (
    "pgagent_wasm.async_admission_policy",
    "pgagent_wasm.async_provisioning_identity",
    "pgagent_wasm.async_admission_attestations",
)
ASYNC_ADMISSION_WIDENED_TABLES = (
    "pgagent_wasm.expected_wit_contracts",
    "v29_cordis.wasm_artifact_approvals",
    "pgagent_wasm.artifact_admissions",
    "pgagent_wasm.artifact_admission_rejections",
)
ASYNC_EXTENSION_MEMBERS = ("_execute_host_step_native", "_execute_step_native", "pgagent_wasm_smoke")
ASYNC_EXTENSION_LEGACY_MEMBERS = ("_execute_step_native", "pgagent_wasm_smoke")
def _stable_json_sha(payload) -> str:
    import json as _json
    return hashlib.sha256(_json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


ASYNC_ADMISSION_FORBIDDEN_TOKENS = (
    "ALTER EXTENSION",
    "ALTER DEFAULT PRIVILEGES",
    "LANGUAGE c",
    "execute_async_step",
    "_execute_async_step_native",
    "CREATE FUNCTION pgagent_wasm.execute_step",
    "CREATE FUNCTION v29_cordis.wasm_artifact_approve",
    "TO PUBLIC",
)


def _load_async_admission_guarded_manifest() -> dict[str, Any]:
    path = ASYNC_ADMISSION_GUARDED_MANIFEST_PATH
    if not path.is_file() or path.is_symlink():
        raise MigrationConfigurationError("async admission DDL manifest is absent")
    if hashlib.sha256(path.read_bytes()).hexdigest() != ASYNC_ADMISSION_GUARDED_MANIFEST_SHA256:
        raise MigrationConfigurationError("async admission DDL manifest file digest drifted")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MigrationConfigurationError("async admission DDL manifest is not valid JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != ASYNC_ADMISSION_GUARDED_SCHEMA_ID:
        raise MigrationConfigurationError("async admission DDL manifest schema is unsupported")
    if manifest.get("version") != ASYNC_ADMISSION_GUARDED_STEP_VERSION:
        raise MigrationConfigurationError("async admission DDL manifest version is unsupported")
    if manifest.get("step_name") != ASYNC_ADMISSION_GUARDED_STEP_NAME:
        raise MigrationConfigurationError("async admission DDL manifest step is unsupported")
    if tuple(manifest.get("depends_on") or ()) != ASYNC_ADMISSION_GUARDED_DEPENDS_ON:
        raise MigrationConfigurationError("async admission DDL manifest depends_on is unsupported")
    if manifest.get("step_sha256") != ASYNC_ADMISSION_GUARDED_STEP_SHA256:
        raise MigrationConfigurationError("async admission DDL manifest digest is unsupported")
    if manifest.get("step_bytes") != ASYNC_ADMISSION_GUARDED_STEP_BYTES:
        raise MigrationConfigurationError("async admission DDL manifest byte count is unsupported")
    if manifest.get("owner") != ASYNC_ADMISSION_GUARDED_OWNER:
        raise MigrationConfigurationError("async admission DDL manifest owner is unsupported")
    if tuple(manifest.get("created_tables") or ()) != ASYNC_ADMISSION_CREATED_TABLES:
        raise MigrationConfigurationError("async admission DDL manifest table inventory is unsupported")
    if tuple(manifest.get("widened_tables") or ()) != ASYNC_ADMISSION_WIDENED_TABLES:
        raise MigrationConfigurationError("async admission DDL manifest widened table inventory is unsupported")
    functions = manifest.get("functions")
    if not isinstance(functions, list) or not functions:
        raise MigrationConfigurationError("async admission DDL manifest function inventory is absent")
    for entry in functions:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            raise MigrationConfigurationError("async admission DDL manifest function entry is malformed")
        if entry.get("owner") not in {ASYNC_ADMISSION_GUARDED_OWNER, "v29_cordis_executor"}:
            raise MigrationConfigurationError("async admission DDL manifest function owner is unsupported")
    activation = manifest.get("activation")
    if not isinstance(activation, dict):
        raise MigrationConfigurationError("async admission DDL manifest activation is absent")
    for key in (
        "migration_inserts_policy_row",
        "migration_inserts_approval_row",
        "migration_inserts_attestation_row",
        "migration_inserts_admission_row",
        "inserts_expected_contract_row",
        "installs_native_symbol",
        "creates_execution_entry",
    ):
        if activation.get(key) is not False:
            raise MigrationConfigurationError(f"async admission DDL manifest activation.{key} is not false")
    for key in (
        "changes_old_approval_or_execution_functions",
        "policy_requires_registered_expected_contract",
        "policy_production_enable_refused",
    ):
        if activation.get(key) is not True:
            raise MigrationConfigurationError(f"async admission DDL manifest activation.{key} is not true")
    if activation.get("default_state") != "closed":
        raise MigrationConfigurationError("async admission DDL manifest default state is not closed")
    if activation.get("step_requires_installed_version") != "1.1.0":
        raise MigrationConfigurationError("async admission DDL manifest installed version pin is unsupported")
    return manifest


def _validate_async_admission_guarded_step(step: ExecutableStep) -> None:
    manifest = _load_async_admission_guarded_manifest()
    if step.version != manifest["version"] or step.name != manifest["step_name"]:
        raise MigrationApplyError("guard_artifact_invalid", "async admission step identity does not match the manifest")
    if _sha256_text(step.buffer) != manifest["step_sha256"]:
        raise MigrationApplyError("guard_artifact_invalid", "async admission step bytes differ from the manifest digest")
    if len(step.buffer.encode("utf-8")) != manifest["step_bytes"]:
        raise MigrationApplyError("guard_artifact_invalid", "async admission step byte count differs from the manifest")
    for line in step.buffer.splitlines():
        if line.startswith(("ALTER FUNCTION ", "REVOKE ALL ON FUNCTION ", "GRANT EXECUTE ON FUNCTION ")):
            parts = line.split()
            target = parts[2] if line.startswith("ALTER FUNCTION ") else parts[4]
            if not target.startswith("pgagent_wasm.async_"):
                raise MigrationApplyError("guard_artifact_invalid", f"step 34 rewrites an old function ACL: {target}")
    declared_functions = re.findall(r"(?m)^CREATE (?:OR REPLACE )?FUNCTION\s+([^\s(]+)", step.buffer)
    manifest_names = sorted(entry["name"] for entry in manifest["functions"])
    if sorted(declared_functions) != manifest_names or len(set(declared_functions)) != len(declared_functions):
        raise MigrationApplyError("guard_artifact_invalid", "step 34 function inventory differs from the manifest")
    declared_tables = sorted(re.findall(r"(?m)^CREATE TABLE\s+(\S+)", step.buffer))
    if declared_tables != sorted(ASYNC_ADMISSION_CREATED_TABLES):
        raise MigrationApplyError("guard_artifact_invalid", "step 34 created table inventory differs from the manifest")
    declared_widened = sorted(set(re.findall(r"(?m)^ALTER TABLE\s+(\S+)", step.buffer)) - set(declared_tables))
    if declared_widened != sorted(ASYNC_ADMISSION_WIDENED_TABLES):
        raise MigrationApplyError("guard_artifact_invalid", "step 34 widened table inventory differs from the manifest")
    declared_triggers = sorted(re.findall(r"(?m)^CREATE TRIGGER\s+(\S+)", step.buffer))
    manifest_triggers = sorted(entry["name"] for entry in manifest.get("triggers", []))
    if declared_triggers != manifest_triggers:
        raise MigrationApplyError("guard_artifact_invalid", "step 34 trigger inventory differs from the manifest")
    for table in ASYNC_ADMISSION_CREATED_TABLES:
        if f"CREATE TABLE {table}" not in step.buffer:
            raise MigrationApplyError("guard_artifact_invalid", f"async admission step lacks {table}")
    for name in sorted(ASYNC_ADMISSION_REPLACEMENT_FUNCTIONS):
        if f"CREATE OR REPLACE FUNCTION {name}" not in step.buffer:
            raise MigrationApplyError("guard_artifact_invalid", f"async admission step lacks the successor {name}")
    if "DO $async_admission_version$" not in step.buffer:
        raise MigrationApplyError("guard_artifact_invalid", "async admission step lacks the installed-version guard")
    for token in ASYNC_ADMISSION_FORBIDDEN_TOKENS:
        if token in step.buffer:
            raise MigrationApplyError("guard_artifact_invalid", f"async admission step carries forbidden token {token!r}")
    for entry in manifest["functions"]:
        signature = f"{entry['name']}({entry.get('arguments', '')})"
        if entry["name"] in step.buffer or entry["name"].split(".")[-1] in step.buffer:
            continue
        raise MigrationApplyError("guard_artifact_invalid", f"async admission step lacks declared function {signature}")


def _extension_version(cursor) -> str | None:
    cursor.execute("SELECT extversion FROM pg_extension WHERE extname = 'pgagent_wasm'")
    row = cursor.fetchone()
    return None if row is None else str(row[0])


def _extension_member_names(cursor) -> list[str]:
    cursor.execute(
        """
        SELECT p.proname
        FROM pg_depend AS dependency
        JOIN pg_extension AS extension ON extension.oid = dependency.refobjid
        JOIN pg_proc AS p ON p.oid = dependency.objid
        JOIN pg_namespace AS n ON n.oid = p.pronamespace
        WHERE dependency.deptype = 'e'
          AND dependency.classid = 'pg_proc'::regclass
          AND extension.extname = 'pgagent_wasm'
          AND n.nspname = 'pgagent_wasm'
        ORDER BY p.proname
        """
    )
    return [str(row[0]) for row in cursor.fetchall()]


def _verify_async_extension_members(cursor, allowed_versions=("1.1.0",)) -> None:
    if _extension_version(cursor) not in allowed_versions:
        raise MigrationApplyError("extension_version_unsupported", "async admission requires pgagent_wasm 1.1.0")
    version = _extension_version(cursor)
    if version == "1.2.0":
        expected_members = set(ASYNC_EXTENSION_MEMBERS) | {"_execute_async_step_native", "_read_async_exec_diag", "_execute_async_child_step_native", "_execute_async_vector_probe_native"}
    else:
        expected_members = set(ASYNC_EXTENSION_MEMBERS)
    if sorted(_extension_member_names(cursor)) != sorted(expected_members):
        raise MigrationApplyError("extension_invalid", f"pgagent_wasm {version} member inventory drifted")
    cursor.execute(
        "SELECT count(*) FROM pg_catalog.pg_depend AS d JOIN pg_catalog.pg_extension AS e ON e.oid = d.refobjid "
        "WHERE e.extname = 'pgagent_wasm' AND d.deptype = 'e' AND d.classid = 'pg_proc'::regclass"
    )
    if cursor.fetchone()[0] != len(expected_members):
        raise MigrationApplyError("extension_invalid", "pgagent_wasm pg_proc member count drifted (overload or extra signature)")
    cursor.execute(
        """
        SELECT p.proname, p.oid::regprocedure::text, pg_get_userbyid(p.proowner), p.prosecdef, p.probin, p.prosrc
        FROM pg_depend AS dependency
        JOIN pg_extension AS extension ON extension.oid = dependency.refobjid
        JOIN pg_proc AS p ON p.oid = dependency.objid
        WHERE dependency.deptype = 'e'
          AND dependency.classid = 'pg_proc'::regclass
          AND dependency.refclassid = 'pg_extension'::regclass
          AND extension.extname = 'pgagent_wasm'
        ORDER BY p.proname
        """
    )
    for name, signature, owner, secdef, probin, prosrc in cursor.fetchall():
        if owner != ASYNC_ADMISSION_GUARDED_OWNER:
            raise MigrationApplyError("extension_invalid", f"member {name} owner is {owner}")
        if secdef:
            raise MigrationApplyError("extension_invalid", f"member {name} is security definer")
        if name in {"_execute_async_step_native", "_read_async_exec_diag", "_execute_async_child_step_native", "_execute_async_vector_probe_native"}:
            symbol = {"_execute_async_step_native": ASYNC_EXECUTOR_WRAPPER, "_read_async_exec_diag": ASYNC_EXECUTOR_DIAG_WRAPPER,
                      "_execute_async_child_step_native": ASYNC_CHILD_WRAPPER, "_execute_async_vector_probe_native": ASYNC_VECTOR_WRAPPER}[name]
            if probin != ASYNC_EXECUTOR_PROBIN or prosrc != symbol:
                raise MigrationApplyError("extension_invalid", "async executor member binding drifted")
        else:
            if probin != "$libdir/pgagent_wasm":
                raise MigrationApplyError("extension_invalid", f"member {name} library path is {probin}")
            expected_wrapper = {
                "_execute_host_step_native": "_execute_host_step_native_wrapper",
                "_execute_step_native": "_execute_step_native_wrapper",
                "pgagent_wasm_smoke": "pgagent_wasm_smoke_wrapper",
            }.get(name)
            if expected_wrapper is None or prosrc != expected_wrapper:
                raise MigrationApplyError("extension_invalid", f"member {name} wrapper symbol drifted")
        cursor.execute("SELECT has_function_privilege('public', %s, 'EXECUTE')", (signature,))
        if cursor.fetchone()[0] is not False:
            raise MigrationApplyError("extension_invalid", f"member {name} grants PUBLIC EXECUTE")


def _provision_async_extension(cursor, registry: StepRegistry) -> None:
    """G9-only provisioning: verify step 28/version/staging, upgrade once, verify."""
    if registry.profile != "g9":
        raise MigrationApplyError("profile_required", "async provisioning is g9-only")
    if 28 not in registry.steps:
        raise MigrationApplyError("missing_dependency", "g9 provisioning requires step 28 in the registry")
    cursor.execute("SELECT digest FROM v29_migrations.schema_migrations WHERE version = 28")
    row = cursor.fetchone()
    if row is None or str(row[0]) != registry.steps[28].digest:
        raise MigrationApplyError("missing_dependency", "g9 provisioning requires the committed step-28 marker")
    installed = _extension_version(cursor)
    if installed is None:
        raise MigrationApplyError("extension_package_absent", "pgagent_wasm extension is absent")
    if installed not in {"1.0.0", "1.1.0"}:
        raise MigrationApplyError("extension_version_unsupported", f"installed pgagent_wasm version is {installed}")
    if installed == "1.0.0":
        cursor.execute(
            "SELECT 1 FROM pg_available_extension_versions WHERE name = 'pgagent_wasm' AND version = '1.1.0'"
        )
        if cursor.fetchone() is None:
            raise MigrationApplyError("extension_package_absent", "staged pgagent_wasm 1.1.0 install script is absent")
        cursor.execute(
            "SELECT 1 FROM pg_extension_update_paths('pgagent_wasm') "
            "WHERE source = '1.0.0' AND target = '1.1.0' AND path IS NOT NULL"
        )
        if cursor.fetchone() is None:
            raise MigrationApplyError("extension_package_absent", "staged pgagent_wasm 1.0.0->1.1.0 upgrade script is absent")
        cursor.execute("ALTER EXTENSION pgagent_wasm UPDATE TO '1.1.0'")
    _verify_async_extension_members(cursor)


def _verify_async_catalog(cursor) -> None:
    """Strict catalog/ACL/trigger inventory shared by apply and replay."""
    manifest = _load_async_admission_guarded_manifest()
    for table in ASYNC_ADMISSION_CREATED_TABLES + ASYNC_ADMISSION_WIDENED_TABLES:
        cursor.execute("SELECT to_regclass(%s)", (table,))
        if cursor.fetchone()[0] is None:
            raise MigrationApplyError("object_missing", f"async admission table {table} is absent")
    for table_entry in manifest.get("tables", []):
        table = table_entry["name"]
        cursor.execute("SELECT c.oid, pg_get_userbyid(c.relowner) FROM pg_class AS c WHERE c.oid = to_regclass(%s)", (table,))
        oid, owner = cursor.fetchone()
        cursor.execute(
            "SELECT a.attnum, a.attname, pg_catalog.format_type(a.atttypid, a.atttypmod), a.attnotnull, "
            "pg_get_expr(d.adbin, d.adrelid), coalesce(a.attacl::text, '') "
            "FROM pg_attribute AS a LEFT JOIN pg_attrdef AS d ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
            "WHERE a.attrelid = %s AND a.attnum > 0 AND NOT a.attisdropped ORDER BY a.attnum", (oid,))
        columns = [list(r) for r in cursor.fetchall()]
        cursor.execute("SELECT conname, contype, condeferrable, convalidated, pg_get_constraintdef(c.oid) "
                       "FROM pg_constraint AS c WHERE c.conrelid = %s ORDER BY conname", (oid,))
        constraints = [list(r) for r in cursor.fetchall()]
        cursor.execute("SELECT t.tgname, pg_get_triggerdef(t.oid), t.tgenabled, p.proname "
                       "FROM pg_trigger AS t JOIN pg_proc AS p ON p.oid = t.tgfoid "
                       "WHERE t.tgrelid = %s AND NOT t.tgisinternal ORDER BY t.tgname", (oid,))
        triggers = [list(r) for r in cursor.fetchall()]
        cursor.execute(
            "SELECT coalesce(pg_get_userbyid(a.grantee), 'PUBLIC'), a.privilege_type, a.is_grantable, "
            "pg_get_userbyid(a.grantor) FROM pg_class AS c, "
            "aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) AS a WHERE c.oid = %s", (oid,))
        acl = sorted([list(r) for r in cursor.fetchall()])
        body = {"name": table, "owner": owner, "columns": columns, "constraints": constraints,
                "triggers": triggers, "acl": acl}
        if owner != table_entry["owner"] or acl != table_entry["acl"]:
            raise MigrationApplyError("object_missing", f"table {table} owner/ACL drifted")
        if _stable_json_sha(body) != table_entry["schema_sha256"]:
            raise MigrationApplyError("object_missing", f"table {table} schema fingerprint drifted")
        counts = {"columns": len(columns), "constraints": len(constraints), "triggers": len(triggers)}
        if counts != table_entry["counts"]:
            raise MigrationApplyError("object_missing", f"table {table} counts {counts}")
    for entry in manifest["functions"]:
        signature = f"{entry['name']}({entry.get('arguments', '')})"
        cursor.execute(
            "SELECT p.prosrc, pg_get_function_result(p.oid), l.lanname, p.provolatile, p.prosecdef, "
            "coalesce(p.proconfig, ARRAY[]::text[]), pg_get_userbyid(p.proowner) "
            "FROM pg_proc AS p JOIN pg_language AS l ON l.oid = p.prolang "
            "WHERE p.oid = to_regprocedure(%s)", (signature,))
        row = cursor.fetchone()
        if row is None:
            raise MigrationApplyError("object_missing", f"function {signature} is absent")
        prosrc, returns, language, volatility, secdef, config, owner = row
        if owner != entry["owner"] or language != entry["language"] or volatility != entry["volatility"]:
            raise MigrationApplyError("object_missing", f"{signature} owner/language/volatility drifted")
        if bool(secdef) is not bool(entry["security_definer"]) or returns != entry["returns"]:
            raise MigrationApplyError("object_missing", f"{signature} security/returns drifted")
        if list(config) != list(entry["proconfig"]):
            raise MigrationApplyError("object_missing", f"{signature} proconfig drifted")
        if hashlib.sha256(prosrc.encode()).hexdigest() != entry["prosrc_sha256"]:
            raise MigrationApplyError("object_missing", f"{signature} prosrc drifted")
        cursor.execute(
            "SELECT coalesce(pg_get_userbyid(a.grantee), 'PUBLIC'), a.privilege_type, a.is_grantable, "
            "pg_get_userbyid(a.grantor) FROM pg_proc AS p, "
            "aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) AS a WHERE p.oid = to_regprocedure(%s)",
            (signature,))
        acl = sorted([list(r) for r in cursor.fetchall()])
        if acl != entry["acl"]:
            raise MigrationApplyError("object_missing", f"{signature} ACL drifted")
    cursor.execute(
        "SELECT count(*) FROM pg_trigger WHERE tgname = 'async_approval_binding_guard' AND NOT tgisinternal"
    )
    if cursor.fetchone()[0] != 1:
        raise MigrationApplyError("object_missing", "async approval binding trigger is absent")
    cursor.execute(
        "SELECT tgenabled FROM pg_trigger WHERE tgname = 'async_approval_binding_guard' AND NOT tgisinternal"
    )
    if cursor.fetchone()[0] != "O":
        raise MigrationApplyError("object_missing", "async approval binding trigger is disabled")
    cursor.execute(
        "SELECT pg_get_constraintdef(c.oid) FROM pg_constraint AS c "
        "WHERE c.conname IN ('wasm_artifact_approvals_profile','wasm_artifact_approvals_context',"
        "'wasm_artifact_approvals_async_binding','wasm_artifact_approvals_id')"
    )
    definitions = {row[0] for row in cursor.fetchall()}
    joined = "\n".join(definitions)
    if "v29-wasm-async-admission-profile-v1" not in joined or "pg18-aarch64-apple-darwin" not in joined:
        raise MigrationApplyError("object_missing", "approvals async constraint definitions drifted")
    if "v29-wasm-async-approval:" in joined:
        raise MigrationApplyError("object_missing", "approval id CHECK was widened to a second authority")
    cursor.execute(
        "SELECT p.proname, p.prosrc FROM pg_proc AS p JOIN pg_namespace AS n ON n.oid = p.pronamespace "
        "WHERE (n.nspname = 'v29_cordis' AND p.proname IN "
        "('wasm_artifact_approve','wasm_artifact_approval_require','wasm_artifact_approve_for_execution',"
        "'wasm_execution_share_lock','wasm_artifact_approval_supersede'))"
    )
    for name, source in cursor.fetchall():
        if "async_execution_not_installed" not in (source or ""):
            raise MigrationApplyError("object_missing", f"old entry {name} lacks the async isolation branch")
    cursor.execute("SELECT p.prosrc FROM pg_proc AS p WHERE p.oid = to_regprocedure('pgagent_wasm.admission_binding(uuid,bytea)')")
    if "async_execution_not_installed" not in (cursor.fetchone()[0] or ""):
        raise MigrationApplyError("object_missing", "admission_binding lacks the async isolation branch")
    cursor.execute("SELECT p.prosrc FROM pg_proc AS p WHERE p.oid = to_regprocedure('pgagent_wasm.artifact_admit(bytea)')")
    source = cursor.fetchone()[0] or ""
    if "artifact_source_untrusted" not in source or "3ebdad50680c9c6fe84777a347f72af7e649e84c88bde5576097385dd9ff2973" not in source:
        raise MigrationApplyError("object_missing", "artifact_admit lost the trusted-artifact pin")
    manifest = _load_async_admission_guarded_manifest()
    for entry in manifest["functions"]:
        signature = f"{entry['name']}({entry.get('arguments', '')})"
        cursor.execute(
            "SELECT pg_get_userbyid(p.proowner), p.prosecdef, p.provolatile, l.lanname, "
            "coalesce(p.proconfig, ARRAY[]::text[]) FROM pg_proc AS p "
            "JOIN pg_language AS l ON l.oid = p.prolang WHERE p.oid = to_regprocedure(%s)",
            (signature,),
        )
        row = cursor.fetchone()
        if row is None:
            raise MigrationApplyError("object_missing", f"async admission function {signature} is absent")
        owner, secdef, volatility, language, config = row
        if owner != entry["owner"] or bool(secdef) is not bool(entry["security_definer"]):
            raise MigrationApplyError("object_missing", f"{signature} owner/security drifted")
        if volatility != entry["volatility"] or language != entry["language"]:
            raise MigrationApplyError("object_missing", f"{signature} language/volatility drifted")
        if f"search_path={entry['search_path']}" not in list(config):
            raise MigrationApplyError("object_missing", f"{signature} search_path drifted")
        cursor.execute(
            "SELECT DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END "
            "FROM pg_proc AS p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) AS a "
            "WHERE p.oid = to_regprocedure(%s) AND a.privilege_type = 'EXECUTE' AND a.grantee <> p.proowner",
            (signature,),
        )
        grantees = sorted(str(row[0]) for row in cursor.fetchall())
        if grantees != sorted(entry.get("execute_grantees") or []):
            raise MigrationApplyError("object_missing", f"{signature} execute grantees {grantees}")
    extension_version = _extension_version(cursor)
    for signature in (ASYNC_EXECUTOR_ENTRY, ASYNC_EXECUTOR_MEMBER, ASYNC_EXECUTOR_DIAG_MEMBER, ASYNC_EXECUTOR_DIAG_ENTRY):
        cursor.execute("SELECT to_regprocedure(%s)", (signature,))
        present = cursor.fetchone()[0] is not None
        if present and extension_version != ASYNC_EXECUTOR_EXTENSION_VERSION:
            raise MigrationApplyError("object_missing", f"async admission installed an execution entry {signature}")


def _validate_async_marked_catalog(cursor, step: ExecutableStep) -> None:
    manifest = _load_async_admission_guarded_manifest()
    if _sha256_text(step.buffer) != manifest["step_sha256"]:
        raise MigrationApplyError("guard_artifact_invalid", "marked step 34 bytes drifted")
    _verify_async_extension_members(cursor, ("1.1.0", "1.2.0"))
    _verify_async_catalog(cursor)


def _assert_async_staging_bytes(package_dir: Path | None = None) -> None:
    """Verify the fixed private package carries the frozen 1.0.0/1.1.0 bytes."""
    package = G5_EXECUTOR_PACKAGE_DIR if package_dir is None else Path(package_dir)
    wanted = {
        Path(relative).name: (digest, size)
        for relative, digest, size in HOST_IMPORT_FROZEN_SURFACE
        if Path(relative).name in {
            "pgagent_wasm.control",
            "pgagent_wasm--1.0.0.sql",
            "pgagent_wasm--1.1.0.sql",
            "pgagent_wasm--1.0.0--1.1.0.sql",
        }
    }
    if len(wanted) != 4:
        raise MigrationConfigurationError("frozen async staging inventory is incomplete")
    for name, (digest, size) in sorted(wanted.items()):
        path = package / name
        if not path.is_file() or path.is_symlink():
            raise MigrationApplyError("extension_package_absent", f"staged extension file {name} is absent")
        if path.stat().st_size != size or _sha256_file(path) != digest:
            raise MigrationApplyError("guard_artifact_invalid", f"staged extension file {name} drifted")
    libraries = [p for p in package.rglob("*") if p.name in {"pgagent_wasm.dylib", "pgagent_wasm.so"} and p.is_file()]
    if len(libraries) != 1:
        raise MigrationApplyError("extension_package_absent", "staged extension library is absent or ambiguous")
    library = libraries[0]
    if library.is_symlink() or library.stat().st_size <= 0:
        raise MigrationApplyError("guard_artifact_invalid", "staged extension library is empty or a symlink")
    symbols = _native_export_symbols(library)
    for name in ("_execute_step_native_wrapper", "_execute_host_step_native_wrapper"):
        if not ({name, "_" + name, "__" + name} & symbols):
            raise MigrationApplyError("guard_artifact_invalid", f"staged extension library lacks exact export {name}")


def _native_export_symbols(path: Path) -> set[str]:
    """Read exact exported native symbols from the fixed private package (no network)."""
    nm = "/usr/bin/nm" if Path("/usr/bin/nm").is_file() else shutil.which("nm")
    if not nm:
        raise MigrationApplyError("extension_package_absent", "nm is unavailable for staging verification")
    for flags in (["-gU"], ["-D", "--defined-only"], ["-g"]):
        result = subprocess.run(
            [nm, *flags, str(path)], capture_output=True, text=True, timeout=60,
            env=_scrubbed_environment(),
        )
        if result.returncode != 0 or not result.stdout.strip():
            continue
        symbols: set[str] = set()
        for line in result.stdout.splitlines():
            parts = line.split()
            if not parts:
                continue
            symbol = parts[-1]
            if symbol:
                symbols.add(symbol)
        if symbols:
            return symbols
    raise MigrationApplyError("guard_artifact_invalid", "staged extension symbol table is unreadable")


def _assert_async_staged_target(install_dir: Path, package_dir: Path | None = None) -> None:
    """Post-copy digest check: staged target bytes must equal the fixed source package."""
    package = G5_EXECUTOR_PACKAGE_DIR if package_dir is None else Path(package_dir)
    ext_dir = install_dir / "share" / "postgresql" / "extension"
    lib_dir = install_dir / "lib" / "postgresql"
    pairs = (
        (package / "pgagent_wasm.control", ext_dir / "pgagent_wasm.control"),
        (package / "pgagent_wasm--1.0.0.sql", ext_dir / "pgagent_wasm--1.0.0.sql"),
        (package / "pgagent_wasm--1.1.0.sql", ext_dir / "pgagent_wasm--1.1.0.sql"),
        (package / "pgagent_wasm--1.0.0--1.1.0.sql", ext_dir / "pgagent_wasm--1.0.0--1.1.0.sql"),
    )
    libraries = [p for p in package.rglob("*") if p.name in {"pgagent_wasm.dylib", "pgagent_wasm.so"} and p.is_file()]
    if len(libraries) != 1:
        raise MigrationApplyError("extension_package_absent", "source extension library is absent or ambiguous")
    pairs = pairs + ((libraries[0], lib_dir / libraries[0].name),)
    for source, staged in pairs:
        if not staged.is_file() or staged.is_symlink():
            raise MigrationApplyError("extension_package_absent", f"staged target {staged.name} is absent")
        if _sha256_file(source) != _sha256_file(staged):
            raise MigrationApplyError("guard_artifact_invalid", f"staged target {staged.name} differs from its source")


def _assert_async_admission_contract_loaded(connection, registry: StepRegistry) -> None:
    step = registry.steps.get(34)
    if step is None:
        raise MigrationApplyError("object_missing", "g9 registry lacks step 34")
    _validate_async_admission_guarded_step(step)
    manifest = _load_async_admission_guarded_manifest()
    with connection.cursor() as cursor:
        _verify_async_extension_members(cursor, ("1.1.0", "1.2.0"))
        _verify_async_catalog(cursor)
        for table in ASYNC_ADMISSION_CREATED_TABLES:
            cursor.execute(f"SELECT count(*) FROM {table}")
            seeded = cursor.fetchone()[0]
            valid = seeded in (0, 1) if table.endswith("provisioning_identity") else seeded == 0
            if not valid:
                raise MigrationApplyError("object_without_marker", f"migration 34 seed count {table}={seeded}")
        cursor.execute(
            "SELECT count(*) FROM pgagent_wasm.artifact_admissions WHERE profile_id = %s",
            (ASYNC_ADMISSION_PROFILE_ID,),
        )
        if cursor.fetchone()[0] != 0:
            raise MigrationApplyError("object_without_marker", "migration 34 seeded an async admission")
        probes = (
            ("SELECT convert_from(pgagent_wasm.async_admission_policy_publish('{}'::bytea), 'UTF8')", "malformed_envelope"),
            ("SELECT convert_from(pgagent_wasm.async_expected_contract_register('{}'::bytea), 'UTF8')", "malformed_envelope"),
            ("SELECT convert_from(pgagent_wasm.artifact_admit('{}'::bytea), 'UTF8')", "malformed_envelope"),
        )
        for statement, reason in probes:
            cursor.execute(statement)
            response = json.loads(cursor.fetchone()[0])
            if response.get("disposition") != "refused" or response.get("reason_code") != reason:
                raise MigrationApplyError("async_contract_invalid", f"probe {statement} returned {response}")
    connection.rollback()


def _stage_async_executor_from_env(install_dir: Path) -> None:
    raw = os.environ.get(ASYNC_EXECUTOR_LIBRARY_ENV)
    if not raw:
        raise MigrationApplyError("async_executor_library_absent", f"{ASYNC_EXECUTOR_LIBRARY_ENV} is not set")
    library = Path(raw)
    scripts_dir = PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "sql"
    _stage_async_executor(install_dir, library, scripts_dir)


def _accept_g9_registry() -> int:
    """Apply the g9 admission-only chain, prove upgrade/rollback/cleanup."""
    started_at = _utc_now()
    run_id = str(uuid.uuid4())
    _assert_async_staging_bytes()
    try:
        registry = _load_step_registry(profile="g9")
    except MigrationConfigurationError as exc:
        print(f"g9_accept=fail reason=registry:{exc}")
        return 1
    expected = list(G9_REQUIRED_VERSIONS)
    prefix = [version for version in expected if version not in {34, 35, 36}]
    try:
        with ScratchCluster.create(run_id, "g9-registry") as cluster:
            _stage_g5_executor_extension(cluster.install_dir)
            _assert_async_staged_target(cluster.install_dir)
            _stage_async_executor_from_env(cluster.install_dir)
            connection = cluster.connect()
            try:
                _check_server_version(connection)
                applied = _apply_registered_steps(connection, registry)
                if applied != expected:
                    raise MigrationApplyError("apply_incomplete", f"g9 applied versions were {applied}")
                if _apply_registered_steps(connection, registry) != []:
                    raise MigrationApplyError("replay_not_idempotent", "g9 replay applied versions")
                _assert_async_admission_contract_loaded(connection, registry)
                with connection.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (37, '0037_unknown', %s)",
                        ("0" * 64,),
                    )
                connection.commit()
                try:
                    _apply_registered_steps(connection, registry)
                except MigrationApplyError as exc:
                    if exc.reason != "unknown_higher_version":
                        raise
                else:
                    raise MigrationApplyError("probe_not_rejected", "g9 unknown probe 37 was accepted")
                connection.rollback()
            finally:
                connection.close()
        if not _cleanup_proof_ok(cluster.cleanup_proof):
            raise MigrationApplyError("cleanup_failed", "g9 scratch cluster cleanup proof failed")

        # A legacy 1.0.0 database must upgrade once through the g9-only path.
        registry_prefix = replace(
            registry,
            steps={version: step for version, step in registry.steps.items() if version not in {34, 35, 36}},
            declarations={version: declaration for version, declaration in registry.declarations.items() if version not in {34, 35, 36}},
        )
        with ScratchCluster.create(run_id + "-upgrade", "g9-upgrade") as upgrade_cluster:
            _stage_g5_executor_extension(upgrade_cluster.install_dir)
            _assert_async_staged_target(upgrade_cluster.install_dir)
            _stage_async_executor_from_env(upgrade_cluster.install_dir)
            connection = upgrade_cluster.connect()
            try:
                _check_server_version(connection)
                if _apply_registered_steps(connection, registry_prefix) != prefix:
                    raise MigrationApplyError("apply_incomplete", "g9 upgrade did not first apply the g7 chain")
                with connection.cursor() as cursor:
                    if _extension_version(cursor) != "1.0.0":
                        raise MigrationApplyError("extension_invalid", "pre-upgrade extension is not 1.0.0")
                    if _extension_member_names(cursor) != list(ASYNC_EXTENSION_LEGACY_MEMBERS):
                        raise MigrationApplyError("extension_invalid", "pre-upgrade member inventory drifted")
                if _apply_registered_steps(connection, registry) != [34, 35, 36]:
                    raise MigrationApplyError("apply_incomplete", "g9 upgrade did not apply exactly steps 34, 35 and 36")
                with connection.cursor() as cursor:
                    _verify_async_extension_members(cursor, ("1.1.0", "1.2.0"))
                if _apply_registered_steps(connection, registry) != []:
                    raise MigrationApplyError("replay_not_idempotent", "g9 upgrade replay applied versions")
            finally:
                connection.close()
        if not _cleanup_proof_ok(upgrade_cluster.cleanup_proof):
            raise MigrationApplyError("cleanup_failed", "g9 upgrade scratch cluster cleanup proof failed")
    except PostgreSQLUnavailable as exc:
        print(f"g9_accept=not_run reason={exc}")
        return 2
    except (MigrationApplyError, psycopg2.Error, OSError) as exc:
        print(f"g9_accept=fail {_failure_evidence(exc)}")
        return 1
    print(
        "g9_accept=pass applied={applied} probe=37 cleanup=pass started={started}".format(
            applied=",".join(str(version) for version in expected),
            started=started_at,
        )
    )
    return 0



ASYNC_EXECUTOR_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "async_executor_ddl_manifest.json"
ASYNC_EXECUTOR_GUARDED_SCHEMA_ID = "v29-g9-async-executor-ddl-manifest-v1"
ASYNC_EXECUTOR_GUARDED_STEP_VERSION = 35
ASYNC_EXECUTOR_GUARDED_STEP_NAME = "0035_wasm_async_executor"
ASYNC_EXECUTOR_GUARDED_DEPENDS_ON = (34,)
ASYNC_EXECUTOR_GUARDED_STEP_SHA256 = "75b2e4651dc8b24bf039aa2a398f0c5b46de9d1aed02e14c394a955c0ab80b27"
ASYNC_EXECUTOR_GUARDED_STEP_BYTES = 13788
ASYNC_EXECUTOR_GUARDED_MANIFEST_SHA256 = "53c8383a4400664c12f66858e31f89892014c3e36c8364a94e8c55fe63896b5d"
ASYNC_EXECUTOR_EXTENSION_VERSION = "1.2.0"
ASYNC_EXECUTOR_LIBRARY_ENV = "G9_ASYNC_EXECUTOR_LIBRARY"
ASYNC_EXECUTOR_LIBRARY_NAME = "pgagent_async"
ASYNC_EXECUTOR_PROBIN = "$libdir/pgagent_async"
ASYNC_EXECUTOR_MEMBER = "pgagent_wasm._execute_async_step_native(bytea)"
ASYNC_EXECUTOR_WRAPPER = "_execute_async_step_native_wrapper"
ASYNC_EXECUTOR_ENTRY_PROSRC_SHA256 = "6cb3fc77169d7afa272b866f9f594d900864894f197f5a6af8c7d8e5138ff2d9"
ASYNC_EXECUTOR_ENTRY = "pgagent_wasm.execute_async_step(uuid, bytea)"
ASYNC_EXECUTOR_QUERY_QUALIFICATION = "pgagent_wasm._async_query_qualification()"
ASYNC_EXECUTOR_QUERY_QUALIFICATION_PROSRC_SHA256 = "896f8688c376e053f8a79463cc1527b17b65a1b716bb3a5310936cbef376a983"
ASYNC_EXECUTOR_QUERY_AUDIT = "pgagent_wasm._async_record_query(bytea, text, bytea, bytea, integer)"
ASYNC_EXECUTOR_QUERY_AUDIT_PROSRC_SHA256 = "7160dea36222e2c958858176386e549560bce2011c22af7b9c473de95aac4e61"
ASYNC_EXECUTOR_DIAG_MEMBER = "pgagent_wasm._read_async_exec_diag(integer)"
ASYNC_EXECUTOR_DIAG_WRAPPER = "_read_async_exec_diag_wrapper"
ASYNC_EXECUTOR_DIAG_ENTRY = "pgagent_wasm.read_async_exec_diag(integer)"
ASYNC_EXECUTOR_DIAG_ENTRY_PROSRC_SHA256 = "5c8d36de8c234650d661d5c9aa21b5779eb15c311d48a9747ba7c5dbffb8799f"
ASYNC_EXECUTOR_OLD_MEMBERS = ("_execute_step_native", "_execute_host_step_native", "pgagent_wasm_smoke")
ASYNC_EXECUTOR_SCRIPTS = {
    "pgagent_wasm--1.2.0.sql": "756d47fb7e6374be8d612c612874529ecdfc29e6faba378e3a52a8fae9977669",
    "pgagent_wasm--1.1.0--1.2.0.sql": "b794217f0a813f0c055416d6ad372d79878e670a06149d536b6962916eb5a0a0",
}
ASYNC_EXECUTOR_STAGING_SUBDIR = "async-executor-staging"


def _load_async_executor_guarded_manifest() -> dict[str, Any]:
    path = ASYNC_EXECUTOR_GUARDED_MANIFEST_PATH
    if not path.is_file() or path.is_symlink():
        raise MigrationConfigurationError("async executor DDL manifest is absent")
    if hashlib.sha256(path.read_bytes()).hexdigest() != ASYNC_EXECUTOR_GUARDED_MANIFEST_SHA256:
        raise MigrationConfigurationError("async executor DDL manifest digest drifted")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("schema") != ASYNC_EXECUTOR_GUARDED_SCHEMA_ID:
        raise MigrationConfigurationError("async executor manifest schema is unsupported")
    if manifest.get("version") != 35 or manifest.get("step_name") != ASYNC_EXECUTOR_GUARDED_STEP_NAME:
        raise MigrationConfigurationError("async executor manifest identity is unsupported")
    if tuple(manifest.get("depends_on") or ()) != ASYNC_EXECUTOR_GUARDED_DEPENDS_ON:
        raise MigrationConfigurationError("async executor manifest depends_on is unsupported")
    if manifest.get("step_sha256") != ASYNC_EXECUTOR_GUARDED_STEP_SHA256 or manifest.get("step_bytes") != ASYNC_EXECUTOR_GUARDED_STEP_BYTES:
        raise MigrationConfigurationError("async executor manifest step pin is unsupported")
    if manifest.get("extension_version_required") != ASYNC_EXECUTOR_EXTENSION_VERSION:
        raise MigrationConfigurationError("async executor manifest extension version is unsupported")
    names = [entry.get("name") for entry in manifest.get("functions", []) if isinstance(entry, dict)]
    if sorted(names) != sorted(["pgagent_wasm.execute_async_step", "pgagent_wasm._execute_async_step_native", "pgagent_wasm._async_query_qualification", "pgagent_wasm._async_record_query", "pgagent_wasm._read_async_exec_diag", "pgagent_wasm.read_async_exec_diag"]):
        raise MigrationConfigurationError("async executor manifest function inventory is unsupported")
    if manifest.get("install_scripts") != ASYNC_EXECUTOR_SCRIPTS:
        raise MigrationConfigurationError("async executor manifest install script pins are unsupported")
    library = manifest.get("library") or {}
    if library.get("probin") != ASYNC_EXECUTOR_PROBIN or library.get("probin_symbol") != ASYNC_EXECUTOR_WRAPPER:
        raise MigrationConfigurationError("async executor manifest library binding is unsupported")
    if manifest.get("internal_frame") != "uuid-send16 + gate-jsonb-text-utf8-sha256-32 + original-step-frame":
        raise MigrationConfigurationError("async executor private frame drifted")
    activation = manifest.get("activation") or {}
    for key in ("changes_old_members", "grants_execute_to_public", "default_state"):
        if activation.get(key) != (False if key != "default_state" else "closed"):
            raise MigrationConfigurationError(f"async executor manifest activation.{key} is unsupported")
    for key in ("creates_execution_entry", "installs_native_symbol", "requires_admission_gate", "requires_approval_and_attestation"):
        if activation.get(key) is not True:
            raise MigrationConfigurationError(f"async executor manifest activation.{key} is unsupported")
    return manifest


def _validate_async_executor_guarded_step(step: ExecutableStep) -> None:
    manifest = _load_async_executor_guarded_manifest()
    if step.version != 35 or step.name != ASYNC_EXECUTOR_GUARDED_STEP_NAME:
        raise MigrationApplyError("guard_artifact_invalid", "async executor step identity drifted")
    raw = step.buffer.encode("utf-8")
    if len(raw) != ASYNC_EXECUTOR_GUARDED_STEP_BYTES or _sha256_text(step.buffer) != ASYNC_EXECUTOR_GUARDED_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "async executor step bytes drifted")
    creates = re.findall(r"(?m)^CREATE (?:OR REPLACE )?FUNCTION\s+([^\s(]+)", step.buffer)
    if creates != ["pgagent_wasm._async_query_qualification", "pgagent_wasm._async_record_query", "pgagent_wasm.execute_async_step", "pgagent_wasm.read_async_exec_diag"]:
        raise MigrationApplyError("guard_artifact_invalid", "async executor SQL creates an unexpected object")
    if re.search(r"(?m)^CREATE\s+(?:TABLE|TRIGGER|INDEX)\b", step.buffer):
        raise MigrationApplyError("guard_artifact_invalid", "async executor SQL creates a table/trigger/index")
    for line in step.buffer.splitlines():
        match = re.match(r"^(?:ALTER FUNCTION|REVOKE ALL ON FUNCTION|GRANT EXECUTE ON FUNCTION)\s+(.+?)\s+(?:OWNER TO|FROM PUBLIC|TO )", line)
        if match:
            target = match.group(1).split("(")[0]
            if target not in {f.split("(")[0] for f in (ASYNC_EXECUTOR_ENTRY, ASYNC_EXECUTOR_MEMBER, ASYNC_EXECUTOR_QUERY_QUALIFICATION, ASYNC_EXECUTOR_QUERY_AUDIT, ASYNC_EXECUTOR_DIAG_MEMBER, ASYNC_EXECUTOR_DIAG_ENTRY)}:
                raise MigrationApplyError("guard_artifact_invalid", f"async executor touches unexpected ACL {target}")


def _async_executor_member_names(cursor) -> list[str]:
    cursor.execute(
        """
        SELECT p.proname FROM pg_depend AS dependency
        JOIN pg_extension AS extension ON extension.oid = dependency.refobjid
        JOIN pg_proc AS p ON p.oid = dependency.objid
        JOIN pg_namespace AS n ON n.oid = p.pronamespace
        WHERE dependency.deptype = 'e' AND dependency.classid = 'pg_proc'::regclass
          AND dependency.refclassid = 'pg_extension'::regclass
          AND extension.extname = 'pgagent_wasm' AND n.nspname = 'pgagent_wasm'
        ORDER BY p.proname
        """
    )
    return [str(row[0]) for row in cursor.fetchall()]


def _verify_async_native_member_exact(cursor, signature: str, expected_prosrc: str, expected_returns: str, expected_grantees: tuple) -> None:
    cursor.execute(
        "SELECT p.probin, p.prosrc, pg_get_userbyid(p.proowner), p.prosecdef, p.proisstrict, p.provolatile, "
        "p.proconfig, pg_get_function_result(p.oid), l.lanname "
        "FROM pg_catalog.pg_proc AS p JOIN pg_catalog.pg_language AS l ON l.oid = p.prolang "
        "WHERE p.oid = to_regprocedure(%s)", (signature,),
    )
    row = cursor.fetchone()
    if row != (ASYNC_EXECUTOR_PROBIN, expected_prosrc, ASYNC_ADMISSION_GUARDED_OWNER, False, True, "v", None, expected_returns, "c"):
        raise MigrationApplyError("object_missing", f"async native member definition drifted: {signature}")
    cursor.execute(
        "SELECT count(*) FROM pg_catalog.pg_depend AS d "
        "WHERE d.objid = to_regprocedure(%s) AND d.classid = 'pg_proc'::regclass "
        "AND d.refclassid = 'pg_extension'::regclass AND d.deptype = 'e' "
        "AND d.refobjid = (SELECT oid FROM pg_catalog.pg_extension WHERE extname = 'pgagent_wasm')",
        (signature,),
    )
    if cursor.fetchone()[0] != 1:
        raise MigrationApplyError("object_missing", f"async native member not bound to pgagent_wasm extension: {signature}")
    cursor.execute(
        "SELECT coalesce(pg_get_userbyid(a.grantee), 'PUBLIC'), a.privilege_type, a.is_grantable "
        "FROM pg_catalog.pg_proc AS p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) AS a "
        "WHERE p.oid = to_regprocedure(%s)", (signature,),
    )
    acl = set(cursor.fetchall())
    expected_acl = {(ASYNC_ADMISSION_GUARDED_OWNER, "EXECUTE", False)} | {(g, "EXECUTE", False) for g in expected_grantees}
    if acl != expected_acl or any(r[0] == "PUBLIC" for r in acl):
        raise MigrationApplyError("object_missing", f"async native member ACL drifted: {signature}")


def _verify_async_executor_members(cursor, *, pre_body: bool = False) -> None:
    if _extension_version(cursor) != ASYNC_EXECUTOR_EXTENSION_VERSION:
        raise MigrationApplyError("extension_version_unsupported", "async executor requires extension 1.2.0")
    step35_grants = () if pre_body else ("v29_cordis_executor",)
    _verify_async_native_member_exact(cursor, ASYNC_EXECUTOR_MEMBER, ASYNC_EXECUTOR_WRAPPER, "bytea", step35_grants)
    _verify_async_native_member_exact(cursor, ASYNC_CHILD_MEMBER, ASYNC_CHILD_WRAPPER, "bytea", ("v29_cordis_executor",))
    _verify_async_native_member_exact(cursor, ASYNC_VECTOR_NATIVE_MEMBER, ASYNC_VECTOR_WRAPPER, "bytea", ("v29_cordis_executor",))


def _verify_async_query_helper_catalog(cursor, signature: str, returns: str, prosrc_sha256: str, grantee="v29_cordis_executor") -> None:
    cursor.execute(
        "SELECT p.prosrc, p.provolatile, p.prosecdef, p.proconfig, pg_get_userbyid(p.proowner), "
        "pg_get_function_result(p.oid), l.lanname "
        "FROM pg_catalog.pg_proc AS p JOIN pg_catalog.pg_language AS l ON l.oid = p.prolang "
        "WHERE p.oid = to_regprocedure(%s)", (signature,)
    )
    row = cursor.fetchone()
    if row is None or row[1:] != (
        "v", True, ["search_path=pg_catalog, pg_temp"], "v29_wasm_extension_owner", returns, "plpgsql"
    ) or _sha256_text(row[0]) != prosrc_sha256:
        raise MigrationApplyError("object_missing", "async query helper definition drifted")
    cursor.execute(
        "SELECT a.grantee::regrole::text, a.privilege_type, a.is_grantable "
        "FROM pg_catalog.pg_proc AS p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) AS a "
        "WHERE p.oid = to_regprocedure(%s)", (signature,)
    )
    if set(cursor.fetchall()) != {
        ("v29_wasm_extension_owner", "EXECUTE", False), (grantee, "EXECUTE", False),
    }:
        raise MigrationApplyError("object_missing", "async query helper ACL drifted")


def _verify_async_executor_catalog(cursor) -> None:
    _verify_async_executor_members(cursor)
    _verify_async_query_helper_catalog(cursor, ASYNC_EXECUTOR_QUERY_QUALIFICATION, "jsonb",
                                       ASYNC_EXECUTOR_QUERY_QUALIFICATION_PROSRC_SHA256)
    _verify_async_query_helper_catalog(cursor, ASYNC_EXECUTOR_QUERY_AUDIT, "uuid",
                                       ASYNC_EXECUTOR_QUERY_AUDIT_PROSRC_SHA256)
    _verify_async_query_helper_catalog(cursor, ASYNC_EXECUTOR_DIAG_ENTRY, "jsonb",
                                       ASYNC_EXECUTOR_DIAG_ENTRY_PROSRC_SHA256,
                                       grantee="v29_wasm_executor")
    cursor.execute(
        "SELECT p.probin,p.prosrc,p.prosecdef,p.proisstrict,p.provolatile,l.lanname, "
        "pg_get_function_result(p.oid),pg_get_userbyid(p.proowner),p.proconfig "
        "FROM pg_catalog.pg_proc p JOIN pg_catalog.pg_language l ON l.oid=p.prolang "
        "WHERE p.oid=to_regprocedure(%s)", (ASYNC_EXECUTOR_DIAG_MEMBER,)
    )
    if cursor.fetchone() != (ASYNC_EXECUTOR_PROBIN, ASYNC_EXECUTOR_DIAG_WRAPPER, False, True,
                             "v", "c", "jsonb", "v29_wasm_extension_owner", None):
        raise MigrationApplyError("object_missing", "async diagnostic native member drifted")
    cursor.execute(
        "SELECT a.grantee::regrole::text,a.privilege_type,a.is_grantable "
        "FROM pg_catalog.pg_proc p,aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a "
        "WHERE p.oid=to_regprocedure(%s)", (ASYNC_EXECUTOR_DIAG_MEMBER,)
    )
    if set(cursor.fetchall()) != {("v29_wasm_extension_owner", "EXECUTE", False)}:
        raise MigrationApplyError("object_missing", "async diagnostic native ACL drifted")
    cursor.execute(
        "SELECT pg_get_userbyid(p.proowner), p.prosecdef, coalesce(p.proconfig, ARRAY[]::text[]), "
        "pg_get_function_result(p.oid), l.lanname, p.provolatile, p.prosrc "
        "FROM pg_proc AS p JOIN pg_language AS l ON l.oid = p.prolang WHERE p.oid = to_regprocedure(%s)", (ASYNC_EXECUTOR_ENTRY,)
    )
    entry = cursor.fetchone()
    if entry is None:
        raise MigrationApplyError("object_missing", "execute_async_step is absent")
    entry_owner, entry_secdef, entry_config, entry_returns, entry_lang, entry_vol, entry_prosrc = entry
    if entry_owner != "v29_cordis_executor" or not entry_secdef:
        raise MigrationApplyError("object_missing", "execute_async_step owner/security drifted")
    if entry_returns != "bytea" or entry_lang != "plpgsql" or entry_vol != "v":
        raise MigrationApplyError("object_missing", "execute_async_step return/language/volatility drifted")
    if hashlib.sha256(entry_prosrc.encode()).hexdigest() != ASYNC_EXECUTOR_ENTRY_PROSRC_SHA256:
        raise MigrationApplyError("object_missing", "execute_async_step prosrc drifted")
    if list(entry_config) != ["search_path=pg_catalog, pg_temp", "row_security=on"]:
        raise MigrationApplyError("object_missing", "execute_async_step search_path drifted")
    cursor.execute(
        "SELECT coalesce(pg_get_userbyid(a.grantee), 'PUBLIC'), a.privilege_type, a.is_grantable "
        "FROM pg_proc AS p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) AS a "
        "WHERE p.oid = to_regprocedure(%s)", (ASYNC_EXECUTOR_ENTRY,)
    )
    grants = set(cursor.fetchall())
    if grants != {("v29_cordis_executor", "EXECUTE", False), ("v29_wasm_executor", "EXECUTE", False)}:
        raise MigrationApplyError("object_missing", f"execute_async_step ACL drifted {sorted(grants)}")
    members = sorted(_async_executor_member_names(cursor))
    expected = sorted(set(ASYNC_EXECUTOR_OLD_MEMBERS) | {"_execute_async_step_native", "_read_async_exec_diag", "_execute_async_child_step_native", "_execute_async_vector_probe_native"})
    if members != expected:
        raise MigrationApplyError("object_missing", f"extension member inventory {sorted(members)}")
    cursor.execute(
        "SELECT count(*) FROM pg_catalog.pg_depend AS d JOIN pg_catalog.pg_extension AS e ON e.oid = d.refobjid "
        "WHERE e.extname = 'pgagent_wasm' AND d.deptype = 'e' AND d.classid = 'pg_proc'::regclass"
    )
    if cursor.fetchone()[0] != len(expected):
        raise MigrationApplyError("object_missing", "extension pg_proc dependency count differs from exact member set")
    for name in ASYNC_EXECUTOR_OLD_MEMBERS:
        cursor.execute("SELECT pg_get_userbyid(p.proowner) FROM pg_proc AS p WHERE p.oid = to_regprocedure(%s)", (f"pgagent_wasm.{name}" + ("()" if name == "pgagent_wasm_smoke" else "(bytea)"),))
        if cursor.fetchone()[0] != ASYNC_ADMISSION_GUARDED_OWNER:
            raise MigrationApplyError("object_missing", f"old member {name} owner drifted")
    cursor.execute(
        "SELECT count(*) FROM pg_proc AS p JOIN pg_namespace AS n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'pgagent_wasm' AND p.proname LIKE 'execute\\_async\\_%' AND p.proname NOT IN ('execute_async_step', 'execute_async_child_step')"
    )
    if cursor.fetchone()[0] != 0:
        raise MigrationApplyError("object_missing", "an extra async execution entry exists")


def _validate_async_executor_marked_catalog(cursor, step: ExecutableStep) -> None:
    _validate_async_executor_guarded_step(step)
    _verify_async_executor_catalog(cursor)


ASYNC_CHILD_GUARDED_MANIFEST_PATH = PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "async_child_ddl_manifest.json"
ASYNC_CHILD_GUARDED_SCHEMA_ID = "v29-g9-async-child-ddl-manifest-v1"
ASYNC_CHILD_GUARDED_STEP_VERSION = 36
ASYNC_CHILD_GUARDED_STEP_NAME = "0036_wasm_async_child"
ASYNC_CHILD_GUARDED_DEPENDS_ON = (35,)
ASYNC_CHILD_GUARDED_STEP_SHA256 = "d0277074825da1d2af64397ab913a508f50f13b0d377129185493cc9a6591bff"
ASYNC_CHILD_GUARDED_STEP_BYTES = 44135
ASYNC_CHILD_GUARDED_MANIFEST_SHA256 = "767dd10135999e1e781f4f0b461d3886df894468db9faf314f14174208fe7253"
ASYNC_CHILD_PROFILE_ID = "v29-wasm-async-admission-profile-v2"
ASYNC_CHILD_PROFILE_SHA256 = "9086a3da9024c8b1a4739c447204555763ba2d4871578b8bc4fd326b4938a1e9"
ASYNC_CHILD_OP_REGISTRY_SHA256 = "7d18042664abc074742b59125723ac0b3f143aca092199ac688b6d9e12679d18"
ASYNC_CHILD_PROFILE_FILE_SHA256 = "c44dbf698833e8d5cc7b2cc0946dd60078a3f883700fb56e22613b64911ddf9d"
ASYNC_CHILD_WRAPPER = "_execute_async_child_step_native_wrapper"
ASYNC_CHILD_MEMBER = "pgagent_wasm._execute_async_child_step_native(bytea)"
ASYNC_CHILD_MEMBER_PROSRC = ASYNC_CHILD_WRAPPER
ASYNC_VECTOR_WRAPPER = "_execute_async_vector_probe_wrapper"
ASYNC_VECTOR_NATIVE_MEMBER = "pgagent_wasm._execute_async_vector_probe_native(bytea)"
ASYNC_CHILD_ENTRY = "pgagent_wasm.execute_async_child_step(uuid, bytea)"
ASYNC_CHILD_CREATED_TABLES = ('pgagent_wasm.async_child_profile_pins', 'pgagent_wasm.async_child_pin_events', 'pgagent_wasm.async_child_edges', 'pgagent_wasm.async_child_edge_events')


def _load_async_child_guarded_manifest() -> dict[str, Any]:
    path = ASYNC_CHILD_GUARDED_MANIFEST_PATH
    if not path.is_file() or path.is_symlink():
        raise MigrationConfigurationError("async child DDL manifest is absent")
    if hashlib.sha256(path.read_bytes()).hexdigest() != ASYNC_CHILD_GUARDED_MANIFEST_SHA256:
        raise MigrationConfigurationError("async child DDL manifest digest drifted")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("schema") != ASYNC_CHILD_GUARDED_SCHEMA_ID:
        raise MigrationConfigurationError("async child DDL manifest schema is unsupported")
    if manifest.get("version") != 36 or manifest.get("step_name") != ASYNC_CHILD_GUARDED_STEP_NAME:
        raise MigrationConfigurationError("async child DDL manifest identity is unsupported")
    if tuple(manifest.get("depends_on") or ()) != ASYNC_CHILD_GUARDED_DEPENDS_ON:
        raise MigrationConfigurationError("async child DDL manifest depends_on is unsupported")
    if manifest.get("step_sha256") != ASYNC_CHILD_GUARDED_STEP_SHA256 or manifest.get("step_bytes") != ASYNC_CHILD_GUARDED_STEP_BYTES:
        raise MigrationConfigurationError("async child DDL manifest step pin is unsupported")
    if manifest.get("install_scripts") != ASYNC_EXECUTOR_SCRIPTS:
        raise MigrationConfigurationError("async child install script pin drifted")
    profile = manifest.get("profile") or {}
    if profile.get("profile_id") != ASYNC_CHILD_PROFILE_ID or profile.get("profile_digest") != ASYNC_CHILD_PROFILE_SHA256:
        raise MigrationConfigurationError("async child profile digest pin drifted")
    if profile.get("op_registry_digest") != ASYNC_CHILD_OP_REGISTRY_SHA256:
        raise MigrationConfigurationError("async child op registry digest pin drifted")
    if manifest.get("activation", {}).get("default_state") != "closed":
        raise MigrationConfigurationError("async child default state must be closed")
    profile_path = ASYNC_CHILD_GUARDED_MANIFEST_PATH.parent / "async_child_profile.json"
    if not profile_path.is_file() or profile_path.is_symlink():
        raise MigrationConfigurationError("async child profile JSON is absent")
    raw_profile = profile_path.read_bytes()
    if hashlib.sha256(raw_profile).hexdigest() != ASYNC_CHILD_PROFILE_FILE_SHA256:
        raise MigrationConfigurationError("async child profile file digest drifted")
    profile_doc = json.loads(raw_profile.decode("utf-8"))
    canon = lambda obj: json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    op_digest = hashlib.sha256(b"v29-g9-child-op-registry-v1\x00" + canon(profile_doc.get("op_registry"))).hexdigest()
    core = {k: v for k, v in profile_doc.items() if k not in ("profile_digest", "op_registry")}
    prof_digest = hashlib.sha256(b"v29-g9-async-child-profile-v2\x00" + canon(core)).hexdigest()
    if (op_digest != ASYNC_CHILD_OP_REGISTRY_SHA256 or prof_digest != ASYNC_CHILD_PROFILE_SHA256
            or profile_doc.get("profile_digest") != prof_digest or profile_doc.get("op_registry_digest") != op_digest):
        raise MigrationConfigurationError("async child profile domain-separated digest mismatch")
    if profile != profile_doc or manifest.get("profile_file_sha256") != ASYNC_CHILD_PROFILE_FILE_SHA256:
        raise MigrationConfigurationError("async child manifest profile block differs from profile file")
    limits = profile_doc.get("limits") or {}
    if (limits.get("max_child_depth") != 2 or limits.get("max_child_calls") != 4
            or limits.get("handle_max") != 4294967295 or limits.get("payload_bytes") != 65536
            or profile_doc.get("capabilities") != ["invoke.child"]
            or set((profile_doc.get("op_registry") or {}).keys()) != {"1", "4"}):
        raise MigrationConfigurationError("async child profile limits or registry drifted")
    if manifest.get("raw_sql_sha256") != _sha256_file(PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "sql" / "schema_v10_async_child.sql"):
        raise MigrationConfigurationError("async child raw SQL file sha drifted")
    return manifest


def _validate_async_child_guarded_step(step: ExecutableStep) -> None:
    manifest = _load_async_child_guarded_manifest()
    if step.version != 36 or step.name != ASYNC_CHILD_GUARDED_STEP_NAME:
        raise MigrationApplyError("guard_artifact_invalid", "async child step identity drifted")
    raw = step.buffer.encode("utf-8")
    if len(raw) != ASYNC_CHILD_GUARDED_STEP_BYTES or _sha256_text(step.buffer) != ASYNC_CHILD_GUARDED_STEP_SHA256:
        raise MigrationApplyError("guard_artifact_invalid", "async child step bytes drifted")
    creates = sorted(set(re.findall(r"(?m)^CREATE FUNCTION\s+([^\s(]+)", step.buffer)))
    expected_names = sorted(entry["name"] for entry in manifest["functions"])
    if creates != expected_names:
        raise MigrationApplyError("guard_artifact_invalid", "async child SQL function inventory differs from manifest")
    if any(not n.startswith("pgagent_wasm.") for n in creates):
        raise MigrationApplyError("guard_artifact_invalid", "async child SQL must schema-qualify every function in pgagent_wasm")
    tables = sorted(re.findall(r"(?m)^CREATE TABLE\s+(\S+)", step.buffer))
    if tables != sorted(ASYNC_CHILD_CREATED_TABLES):
        raise MigrationApplyError("guard_artifact_invalid", "async child SQL table inventory differs from manifest")
    triggers = sorted(re.findall(r"(?m)^CREATE TRIGGER\s+(\S+)", step.buffer))
    if triggers != sorted(manifest["triggers"]):
        raise MigrationApplyError("guard_artifact_invalid", "async child SQL trigger inventory differs from manifest")
    if "CREATE OR REPLACE FUNCTION" in step.buffer or "LANGUAGE c" in step.buffer or "GRANT ALL" in step.buffer:
        raise MigrationApplyError("guard_artifact_invalid", "async child SQL carries forbidden replacement or native definition")
    own_functions = {entry["name"] for entry in manifest["functions"]} | {"pgagent_wasm._execute_async_child_step_native"}
    for line in step.buffer.splitlines():
        match = re.match(r"^(?:ALTER FUNCTION|REVOKE ALL ON FUNCTION|GRANT EXECUTE ON FUNCTION)\s+(.+?)\s+(?:OWNER TO|FROM PUBLIC|TO )", line)
        if match and match.group(1).split("(")[0] not in own_functions:
            raise MigrationApplyError("guard_artifact_invalid", f"async child touches unexpected function ACL {match.group(1)}")
        if line.startswith("ALTER TABLE ") and match is None:
            target = line.split()[2]
            if target not in ASYNC_CHILD_CREATED_TABLES:
                raise MigrationApplyError("guard_artifact_invalid", f"async child touches unexpected table ACL {target}")
        if "TO PUBLIC" in line and "REVOKE ALL" not in line:
            raise MigrationApplyError("guard_artifact_invalid", "async child grants privilege to PUBLIC")


def _verify_async_child_function(cursor, name: str, args: str, returns: str, owner: str, prosrc_sha: str, grantees: list, rls: bool) -> None:
    arg_types = [part.strip().split(' ', 1)[-1] for part in args.split(',') if part.strip()]
    if any(t not in ('uuid', 'bigint', 'text', 'integer', 'bytea') for t in arg_types):
        raise MigrationConfigurationError("async child manifest argument type is unsupported")
    signature = f"{name}({', '.join(arg_types)})"
    cursor.execute(
        "SELECT p.prosrc, p.prosecdef, p.provolatile, p.proconfig, pg_get_userbyid(p.proowner), "
        "pg_get_function_result(p.oid), l.lanname FROM pg_catalog.pg_proc AS p "
        "JOIN pg_catalog.pg_language AS l ON l.oid = p.prolang WHERE p.oid = to_regprocedure(%s)",
        (signature,),
    )
    row = cursor.fetchone()
    expected_config = ["search_path=pg_catalog, pg_temp"] + (["row_security=on"] if rls else [])
    expected_returns = returns
    if row is None or row[1:] != (True, "v", expected_config, owner, expected_returns, "plpgsql") or _sha256_text(row[0]) != prosrc_sha:
        raise MigrationApplyError("object_missing", f"async child function definition drifted: {name}")
    cursor.execute(
        "SELECT coalesce(pg_get_userbyid(a.grantee), 'PUBLIC'), a.privilege_type, a.is_grantable "
        "FROM pg_catalog.pg_proc AS p, aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) AS a "
        "WHERE p.oid = to_regprocedure(%s)", (signature,),
    )
    acl = set(cursor.fetchall())
    expected_acl = {(owner, "EXECUTE", False)} | {(g, "EXECUTE", False) for g in grantees}
    if acl != expected_acl or any(r[0] == "PUBLIC" for r in acl):
        raise MigrationApplyError("object_missing", f"async child function ACL drifted: {name}")


def _provision_async_child(cursor, registry: StepRegistry) -> None:
    if registry.profile != "g9":
        raise MigrationApplyError("profile_required", "async child provisioning is g9-only")
    for version in (28, 34, 35):
        if version not in registry.steps:
            raise MigrationApplyError("missing_dependency", f"async child requires step {version}")
        cursor.execute("SELECT digest FROM v29_migrations.schema_migrations WHERE version = %s", (version,))
        row = cursor.fetchone()
        if row is None or str(row[0]) != registry.steps[version].digest:
            raise MigrationApplyError("missing_dependency", f"async child requires committed step {version}")
    if _extension_version(cursor) != ASYNC_EXECUTOR_EXTENSION_VERSION:
        raise MigrationApplyError("extension_version_unsupported", "async child requires extension 1.2.0")
    _verify_async_native_member_exact(cursor, ASYNC_CHILD_MEMBER, ASYNC_CHILD_WRAPPER, "bytea", ("v29_cordis_executor",))


def _validate_async_child_marked_catalog(cursor, step: ExecutableStep) -> None:
    _validate_async_child_guarded_step(step)
    owner_default_privs = ("DELETE", "INSERT", "MAINTAIN", "REFERENCES", "SELECT", "TRIGGER", "TRUNCATE", "UPDATE")
    expected_table_acl = {(ASYNC_ADMISSION_GUARDED_OWNER, p, False) for p in owner_default_privs} | {
        ("v29_readonly", "SELECT", False), ("v29_cordis_executor", "SELECT", False),
    }
    for table in ASYNC_CHILD_CREATED_TABLES:
        cursor.execute(
            "SELECT pg_get_userbyid(c.relowner), c.relrowsecurity, c.relforcerowsecurity FROM pg_catalog.pg_class AS c "
            "JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace "
            "WHERE n.nspname || '.' || c.relname = %s AND c.relkind = 'r'", (table,),
        )
        row = cursor.fetchone()
        if row != (ASYNC_ADMISSION_GUARDED_OWNER, False, False):
            raise MigrationApplyError("object_missing", f"async child table owner/security drifted: {table}")
        cursor.execute(
            "SELECT coalesce(pg_get_userbyid(a.grantee), 'PUBLIC'), a.privilege_type, a.is_grantable "
            "FROM pg_catalog.pg_class AS c JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace "
            "CROSS JOIN aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) AS a "
            "WHERE n.nspname || '.' || c.relname = %s", (table,),
        )
        if set(cursor.fetchall()) != expected_table_acl:
            raise MigrationApplyError("object_missing", f"async child table ACL drifted (exact set mismatch): {table}")
        for role_name in ('v29_loader_admin', 'v29_wasm_executor', 'v29_migration_admin', 'v29_cordis_executor', 'public'):
            for priv_name in ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE'):
                cursor.execute("SELECT has_table_privilege(%s, %s, %s)", (role_name, table, priv_name))
                if cursor.fetchone()[0] is not False:
                    raise MigrationApplyError("object_missing", f"async child table write grant leaked: {table} {role_name} {priv_name}")
        for role_name in ('v29_readonly', 'v29_cordis_executor'):
            cursor.execute("SELECT has_table_privilege(%s, %s, 'SELECT')", (role_name, table))
            if cursor.fetchone()[0] is not True:
                raise MigrationApplyError("object_missing", f"async child required SELECT grant missing: {table} {role_name}")
        short = table.split('.')[1]
        expected_triggers = []
        for suffix, event in (('no_update', 'UPDATE'), ('no_delete', 'DELETE'), ('no_truncate', 'TRUNCATE')):
            trg = f'{short}_{suffix}'
            expected_triggers.append((
                trg, 'O', False,
                f'CREATE TRIGGER {trg} BEFORE {event} ON {table} FOR EACH STATEMENT EXECUTE FUNCTION pgagent_wasm.reject_append_only_change()',
            ))
        cursor.execute(
            "SELECT t.tgname, t.tgenabled, t.tgisinternal, pg_get_triggerdef(t.oid, true) "
            "FROM pg_catalog.pg_trigger AS t WHERE t.tgrelid = to_regclass(%s) AND t.tgisinternal = false "
            "ORDER BY t.tgname", (table,),
        )
        actual_triggers = sorted(cursor.fetchall())
        if actual_triggers != sorted(expected_triggers):
            raise MigrationApplyError("object_missing", f"async child trigger definition or enable mode drifted: {table}")
    child_names = [e['name'].split('.', 1)[1] for e in _load_async_child_guarded_manifest()['functions']]
    child_names += ['_execute_async_step_native', '_read_async_exec_diag', '_execute_async_child_step_native', '_execute_async_vector_probe_native']
    cursor.execute(
        "SELECT count(*) FROM pg_catalog.pg_proc AS p JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'pgagent_wasm' AND p.proname = ANY(%s::text[])", (child_names,),
    )
    if cursor.fetchone()[0] != len(child_names):
        raise MigrationApplyError("object_missing", "async child or native function overload count drifted")
    child_names = [e['name'].split('.', 1)[1] for e in _load_async_child_guarded_manifest()['functions']]
    child_names += ['_execute_async_step_native', '_read_async_exec_diag', '_execute_async_child_step_native', '_execute_async_vector_probe_native']
    cursor.execute(
        "SELECT count(*) FROM pg_catalog.pg_proc AS p JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'pgagent_wasm' AND p.proname = ANY(%s::text[])", (child_names,),
    )
    if cursor.fetchone()[0] != len(child_names):
        raise MigrationApplyError("object_missing", "async child or native function overload count drifted")
    child_names = [e['name'].split('.', 1)[1] for e in _load_async_child_guarded_manifest()['functions']]
    child_names += ['_execute_async_step_native', '_read_async_exec_diag', '_execute_async_child_step_native', '_execute_async_vector_probe_native']
    cursor.execute(
        "SELECT count(*) FROM pg_catalog.pg_proc AS p JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'pgagent_wasm' AND p.proname = ANY(%s::text[])", (child_names,),
    )
    if cursor.fetchone()[0] != len(child_names):
        raise MigrationApplyError("object_missing", "async child or native function overload count drifted")
    _verify_async_child_function(cursor, 'pgagent_wasm.async_child_profile_pin_bind', 'p_admission_id uuid, p_approval_id uuid, p_binding_generation bigint', 'uuid',
                              'v29_wasm_extension_owner', '4176f553f9d2e33131138f72b7af6843895bb72aef1a1cb28e9ffe411c415ac9', ['v29_loader_admin'], False)
    _verify_async_child_function(cursor, 'pgagent_wasm.async_child_profile_pin_open', 'p_pin_id uuid', 'jsonb',
                              'v29_wasm_extension_owner', 'a95847c9727b7f46b917a7bd0a4c8d38e7746dc5ea170939f29de906f28f3ac8', ['v29_loader_admin'], False)
    _verify_async_child_function(cursor, 'pgagent_wasm.async_child_profile_pin_close', 'p_pin_id uuid, p_event_kind text', 'jsonb',
                              'v29_wasm_extension_owner', '5d5fcb621abe5055b7a1e5790fba8fe0ee9c37fff028ae3f089e433e70b349a7', ['v29_loader_admin'], False)
    _verify_async_child_function(cursor, 'pgagent_wasm.async_child_edge_bind', 'p_parent_pin_id uuid, p_child_pin_id uuid, p_handle_id bigint, p_edge_generation bigint', 'uuid',
                              'v29_wasm_extension_owner', 'b6c7f7668f78880779a9e318afc63cad9c5bde96ffef6a5ecc4a12e8c31be7de', ['v29_loader_admin'], False)
    _verify_async_child_function(cursor, 'pgagent_wasm.async_child_edge_open', 'p_edge_id uuid', 'jsonb',
                              'v29_wasm_extension_owner', 'ff277fe3d6ead0e8fc09143a5e107be8cc014e7dfd2620ee0983b030c1f9c7ff', ['v29_loader_admin'], False)
    _verify_async_child_function(cursor, 'pgagent_wasm.async_child_edge_close', 'p_edge_id uuid', 'jsonb',
                              'v29_wasm_extension_owner', '71b29700aef74cf00e2bad83cf96df7ac9bf3f76b50dfd14e2215177be68ab48', ['v29_loader_admin'], False)
    _verify_async_child_function(cursor, 'pgagent_wasm._async_child_edge_check', 'p_parent_pin_id uuid, p_handle_id bigint, p_op_code integer', 'TABLE(child_artifact_digest text, edge_id uuid, child_pin_id uuid, edge_generation bigint)',
                              'v29_cordis_executor', '53a04302ca54d72144ab6a7127b001cf9d42f26b32a00ef71f3d088d802a3d55', ['v29_cordis_executor'], False)
    _verify_async_child_function(cursor, 'pgagent_wasm._async_child_parent_pin_check', 'p_admission_id uuid, p_pin_id uuid', 'boolean',
                              'v29_cordis_executor', '6938157dee22dffabccd5e9b3cab1cf0d59b2dc875963fca839c8d4672f4e354', ['v29_cordis_executor'], False)
    _verify_async_child_function(cursor, 'pgagent_wasm._async_child_revalidate', 'p_child_pin_id uuid, p_edge_id uuid', 'boolean',
                              'v29_cordis_executor', '209d66c2aedd34afe529a99c7c1a0c628bd792bd6aa7f2be0f5d2b47180e4bf9', ['v29_cordis_executor'], False)
    _verify_async_child_function(cursor, 'pgagent_wasm.execute_async_child_step', 'parent_admission uuid, request bytea', 'bytea',
                              'v29_cordis_executor', 'd5cb2f89008ee7f25517a87cbd1024d2facf068e17e24deb0ec738ddf3b4b029', ['v29_wasm_executor'], True)
    _verify_async_child_function(cursor, 'pgagent_wasm.run_async_vector_probe', 'admission_id uuid, probe_kind integer, grain integer, request bytea', 'bytea',
                              'v29_cordis_executor', 'e7c9ad021b024065a316edc56fe729c2523f546f2c7261b695760881e7623c89', ['v29_wasm_executor'], True)
    _verify_async_executor_members(cursor)


def _assert_async_executor_staging(library: Path, scripts_dir: Path) -> None:
    if not library.is_absolute() or library.is_symlink() or not library.is_file():
        raise MigrationApplyError("async_executor_library_absent", "G9_ASYNC_EXECUTOR_LIBRARY is not an absolute regular file")
    if library.stat().st_mode & 0o002:
        raise MigrationApplyError("async_executor_library_invalid", "async executor library is world-writable")
    symbols = _native_export_symbols(library)
    for name in (ASYNC_EXECUTOR_WRAPPER, ASYNC_EXECUTOR_DIAG_WRAPPER, ASYNC_CHILD_WRAPPER, ASYNC_VECTOR_WRAPPER, "_Pg_magic_func"):
        if not ({name, "_" + name, "__" + name} & symbols):
            raise MigrationApplyError("async_executor_library_invalid", f"async executor library lacks {name}")
    for name, digest in ASYNC_EXECUTOR_SCRIPTS.items():
        path = scripts_dir / name
        if not path.is_file() or path.is_symlink() or _sha256_file(path) != digest:
            raise MigrationApplyError("async_executor_script_invalid", f"async executor script {name} drifted")


def _stage_async_executor(install_dir: Path, library: Path, scripts_dir: Path) -> None:
    _assert_async_executor_staging(library, scripts_dir)
    lib_dir = install_dir / "lib" / "postgresql"
    ext_dir = install_dir / "share" / "postgresql" / "extension"
    install_root = install_dir.resolve()
    if not lib_dir.is_dir() or not ext_dir.is_dir():
        raise MigrationApplyError("async_executor_library_absent", "scratch PostgreSQL layout is incomplete")
    target = lib_dir / f"{ASYNC_EXECUTOR_LIBRARY_NAME}.dylib"
    if target.resolve().parent != lib_dir.resolve() or not target.resolve().parent.is_relative_to(install_root):
        raise MigrationApplyError("async_executor_library_invalid", "async executor target escapes the scratch prefix")
    shutil.copy2(library, target)
    os.chmod(target, 0o600)
    if _sha256_file(target) != _sha256_file(library):
        raise MigrationApplyError("async_executor_library_invalid", "staged async library hash drifted")
    for name, digest in ASYNC_EXECUTOR_SCRIPTS.items():
        destination = ext_dir / name
        if not destination.resolve().is_relative_to(install_root):
            raise MigrationApplyError("async_executor_script_invalid", "async executor script escapes the scratch prefix")
        shutil.copy2(scripts_dir / name, destination)
        os.chmod(destination, 0o600)
        if _sha256_file(destination) != digest:
            raise MigrationApplyError("async_executor_script_invalid", f"staged {name} hash drifted")


def _provision_async_executor(cursor, registry: StepRegistry) -> None:
    if registry.profile != "g9":
        raise MigrationApplyError("profile_required", "async executor provisioning is g9-only")
    for version in (28, 34):
        if version not in registry.steps:
            raise MigrationApplyError("missing_dependency", f"async executor requires step {version}")
        cursor.execute("SELECT digest FROM v29_migrations.schema_migrations WHERE version = %s", (version,))
        row = cursor.fetchone()
        if row is None or str(row[0]) != registry.steps[version].digest:
            raise MigrationApplyError("missing_dependency", f"async executor requires committed step {version}")
    installed = _extension_version(cursor)
    if installed not in {"1.0.0", "1.1.0", "1.2.0"}:
        raise MigrationApplyError("extension_version_unsupported", f"installed extension is {installed}")
    if installed == "1.0.0":
        cursor.execute("SELECT 1 FROM pg_available_extension_versions WHERE name = 'pgagent_wasm' AND version = '1.1.0'")
        if cursor.fetchone() is None:
            raise MigrationApplyError("extension_package_absent", "staged 1.1.0 install script is absent")
        cursor.execute("ALTER EXTENSION pgagent_wasm UPDATE TO '1.1.0'")
        installed = "1.1.0"
    if installed == "1.1.0":
        cursor.execute("SELECT 1 FROM pg_available_extension_versions WHERE name = 'pgagent_wasm' AND version = '1.2.0'")
        if cursor.fetchone() is None:
            raise MigrationApplyError("async_executor_script_invalid", "staged 1.2.0 install script is absent")
        cursor.execute("SELECT 1 FROM pg_extension_update_paths('pgagent_wasm') WHERE source = '1.1.0' AND target = '1.2.0' AND path IS NOT NULL")
        if cursor.fetchone() is None:
            raise MigrationApplyError("async_executor_script_invalid", "staged 1.1.0->1.2.0 upgrade path is absent")
        cursor.execute("ALTER EXTENSION pgagent_wasm UPDATE TO '1.2.0'")
    _verify_async_executor_members(cursor, pre_body=True)


def _accept_g5h_registry() -> int:
    """Apply the g5h chain on a scratch cluster, check probe 37, and prove cleanup."""
    started_at = _utc_now()
    run_id = str(uuid.uuid4())
    try:
        registry = _load_step_registry(profile="g5h")
    except MigrationConfigurationError as exc:
        print(f"g5h_accept=fail reason=registry:{exc}")
        return 1
    expected = list(G5H_REQUIRED_VERSIONS)
    try:
        with ScratchCluster.create(run_id, "g5h-registry") as cluster:
            _stage_g5_executor_extension(cluster.install_dir)
            connection = cluster.connect()
            try:
                _check_server_version(connection)
                applied = _apply_registered_steps(connection, registry)
                if applied != expected:
                    raise MigrationApplyError("apply_incomplete", f"g5h applied versions were {applied}")
                if _apply_registered_steps(connection, registry) != []:
                    raise MigrationApplyError("replay_not_idempotent", "g5h replay applied versions")
                _assert_g5_executor_extension_loaded(connection)
                _assert_stream_contract_loaded(connection)
                _assert_harness_contract_loaded(connection, registry)
                _assert_episode_contract_loaded(connection, registry)
                _assert_cleanup_debt_contract_loaded(connection, registry)
                with connection.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (37, '0037_unknown', %s)",
                        ("0" * 64,),
                    )
                connection.commit()
                try:
                    _apply_registered_steps(connection, registry)
                except MigrationApplyError as exc:
                    if exc.reason != "unknown_higher_version":
                        raise
                else:
                    raise MigrationApplyError("probe_not_rejected", "g5h unknown probe 37 was accepted")
            finally:
                connection.close()
        if not _cleanup_proof_ok(cluster.cleanup_proof):
            raise MigrationApplyError("cleanup_failed", "g5h scratch cluster cleanup proof failed")
    except PostgreSQLUnavailable as exc:
        print(f"g5h_accept=not_run reason={exc}")
        return 2
    except (MigrationApplyError, psycopg2.Error, OSError) as exc:
        print(f"g5h_accept=fail {_failure_evidence(exc)}")
        return 1
    print(
        "g5h_accept=pass applied={applied} probe=37 cleanup=pass started={started}".format(
            applied=",".join(str(version) for version in expected),
            started=started_at,
        )
    )
    return 0


def accept(profile: str = "g1") -> int:
    """Run the migration conformance acceptance path.  This is never invoked on import."""
    if profile == "g9":
        return _accept_g9_registry()
    if profile == "g8-local-agent":
        return _accept_g8_local_agent_registry()
    if profile == "g8s-next":
        return _accept_g8s_next_registry()
    if profile == "g7":
        return _accept_g7_registry()
    if profile == "g5h":
        return _accept_g5h_registry()
    if profile == "g8s":
        return _accept_g8s_registry()
    if profile == "g5":
        return _accept_g5_registry()
    if profile == "g2":
        return _accept_g2_registry()
    if profile not in {"g1", "g1-r"}:
        print("usage: python -m v29.migrations accept [--profile g1-r|g2|g5|g8s|g5h|g7|g8s-next|g8-local-agent|g9]", file=sys.stderr)
        return 2
    started_at = _utc_now()
    try:
        _check_static()
    except Exception as exc:
        print(f"static_preflight=fail reason={type(exc).__name__}")
        return 1
    try:
        registry = _load_step_registry(profile="g1")
    except MigrationConfigurationError as exc:
        print(f"static_preflight=fail reason=registry:{exc}")
        return 1

    run_id = str(uuid.uuid4())
    server_version = "unknown"
    server_version_num = 0
    negative_results: dict[str, bool] = {}
    replay_ok = False
    parse_apply_ok = False
    catalog_ok = False
    search_path_ok = False
    stub_call_ok = False
    scratch_destroyed = False
    main_cleanup_ok = False
    negative_cleanup_ok = False
    accept_cleanup_entries: list[dict[str, Any]] = []
    vector_cleanup_entries: list[dict[str, Any]] = []
    vector_execution: dict[str, Any] | None = None
    live_stats: dict[str, Any] = {}
    failure_evidence: str | None = None
    verdict = "fail_red"
    exit_code = 1
    try:
        with ScratchCluster.create(run_id, "main") as cluster:
            connection = cluster.connect()
            try:
                server_version, server_version_num = _check_server_version(connection)
                applied = _apply_registered_steps(connection, registry)
                if applied != [1, 2, 3, 4, 5]:
                    raise MigrationApplyError("apply_incomplete", f"applied versions were {applied}")
                replay_ok = _apply_registered_steps(connection, registry) == []
                live_result = _validate_live_catalog(connection, registry, cluster.connect)
                parse_apply_ok = live_result.parse_apply_ok
                catalog_ok = live_result.catalog_ok
                search_path_ok = live_result.search_path_ok
                stub_call_ok = live_result.stub_call_ok
                live_stats = dict(live_result.stats)
                if not live_result.all_ok:
                    failure_evidence = "error_type=LiveValidationFailure reason=catalog_mismatch detail=live validation failed"
            finally:
                connection.close()
        main_cleanup_ok = _cleanup_proof_ok(cluster.cleanup_proof)
        accept_cleanup_entries.append({"case": "accept-main", "proof": dict(cluster.cleanup_proof)})
        negative_results, negative_cleanup_ok = _run_ledger_negative_matrix(run_id, registry, accept_cleanup_entries)
        base_green = replay_ok and live_result.all_ok and all(negative_results.values()) and main_cleanup_ok and negative_cleanup_ok
        from v29.g1_vector_runner import empty_vector_execution, load_vector_contract, run_closed_vectors
        vector_contract = load_vector_contract()
        vector_execution = empty_vector_execution(vector_contract, "not_run")
        vector_green = False
        vector_cleanup_ok = True
        if base_green:
            try:
                vector_outcome = run_closed_vectors(run_id, registry)
                vector_execution = vector_outcome["vector_execution"]
                vector_cleanup_entries = list(vector_outcome["cleanup_entries"])
                vector_cleanup_ok = bool(vector_outcome["cleanup_ok"])
                vector_green = all(row.get("result") == "pass" for row in vector_execution.get("results", []))
            except Exception as exc:
                vector_execution = empty_vector_execution(vector_contract, "failed")
                vector_cleanup_ok = False
                vector_evidence = _failure_evidence(exc)
                failure_evidence = vector_evidence if failure_evidence is None else failure_evidence + " " + vector_evidence
        scratch_destroyed = main_cleanup_ok and negative_cleanup_ok and vector_cleanup_ok
        if base_green and vector_green and scratch_destroyed:
            verdict = "pass_green"
            exit_code = 0
    except PostgreSQLUnavailable as exc:
        print(f"migration_accept=not_run reason={exc}")
        verdict = "not_run"
        exit_code = 2
    except (MigrationApplyError, psycopg2.Error, OSError) as exc:
        failure_evidence = _failure_evidence(exc)
        print(f"migration_accept=fail {failure_evidence}")
        verdict = "fail_red"
        exit_code = 1
    finally:
        finished_at = _utc_now()
        if server_version_num:
            def build_receipt(
                artifact_verdict: str,
                evidence: str | None,
                active_vector_execution: Mapping[str, Any],
                active_cleanup_proof: Mapping[str, Any],
                active_strict_acl: Mapping[str, Any],
            ) -> dict[str, Any]:
                return _receipt_document(
                    run_id=run_id,
                    started_at=started_at,
                    finished_at=finished_at,
                    verdict=artifact_verdict,
                    registry=registry,
                    server_version=server_version,
                    server_version_num=server_version_num,
                    negative_results=negative_results,
                    replay_ok=replay_ok,
                    parse_apply_ok=parse_apply_ok,
                    catalog_ok=catalog_ok,
                    search_path_ok=search_path_ok,
                    stub_call_ok=stub_call_ok,
                    scratch_destroyed=scratch_destroyed,
                    vector_execution=active_vector_execution,
                    cleanup_proof=active_cleanup_proof,
                    strict_acl_evidence=active_strict_acl,
                    failure_evidence=evidence,
                    profile=profile,
                )

            artifact_pair: tuple[dict[str, Any], dict[str, Any]] | None = None
            if vector_execution is None:
                from v29.g1_vector_runner import empty_vector_execution
                vector_execution = empty_vector_execution(status="failed")
            artifact_digests = _artifact_digests(registry)
            freeze_baseline = {
                "freeze_index_path": str(FREEZE_INDEX_PATH),
                "freeze_index_sha256": FREEZE_INDEX_SHA256,
                "validator_sha256": VALIDATOR_SHA256,
                "validation_summary_sha256": VALIDATION_SUMMARY_SHA256,
                "inventory_match": True,
                "accepted_open_deviations": ["D2", "D4", "D5", "D6", "D7", "D8", "D9", "D10"],
            }
            cleanup_proof = _cleanup_proof_document(accept_cleanup_entries, vector_cleanup_entries)
            strict_acl = _strict_acl_evidence(live_stats, catalog_ok)
            def build_pair(
                artifact_verdict: str,
                evidence: str | None,
                active_vector_execution: Mapping[str, Any],
                active_check_result: str,
            ) -> tuple[dict[str, Any], dict[str, Any]]:
                receipt_doc = build_receipt(artifact_verdict, evidence, active_vector_execution, cleanup_proof, strict_acl)
                coverage_doc = _coverage_document(
                    run_id,
                    active_check_result,
                    active_vector_execution,
                    artifact_digests,
                    freeze_baseline,
                    cleanup_proof,
                    strict_acl,
                    profile=profile,
                )
                return receipt_doc, coverage_doc
            try:
                receipt, coverage = build_pair(verdict, failure_evidence, vector_execution, "pass" if verdict == "pass_green" else "fail")
                _validate_actual_artifact_documents(receipt, coverage)
                artifact_pair = (receipt, coverage)
            except Exception as exc:
                print(f"artifact_validation=fail error_type={_safe_failure_type(exc)}")
                verdict = "fail_red"
                exit_code = 1
                validation_evidence = "error_type=ArtifactValidationFailure reason=actual_artifact_invalid detail=actual artifact schema validation failed"
                combined_evidence = validation_evidence if failure_evidence is None else failure_evidence + " " + validation_evidence
                try:
                    from v29.g1_vector_runner import empty_vector_execution
                    no_credit_execution = empty_vector_execution(status="failed")
                    receipt, coverage = build_pair("fail_red", combined_evidence, no_credit_execution, "fail")
                    _validate_actual_artifact_documents(receipt, coverage)
                    artifact_pair = (receipt, coverage)
                except Exception as fail_exc:
                    print(f"artifact_validation=fail_red_unconstructed error_type={_safe_failure_type(fail_exc)}")
            if artifact_pair is not None:
                receipt, coverage = artifact_pair
                try:
                    _write_private_json(SCRATCH_ROOT / "receipts" / f"{run_id}-coverage.json", coverage)
                    _write_private_json(SCRATCH_ROOT / "receipts" / f"{run_id}-receipt.json", receipt)
                except Exception as exc:
                    print(f"artifact_write=fail error_type={_safe_failure_type(exc)}")
                    if verdict == "pass_green":
                        verdict = "fail_red"
                    if exit_code == 0:
                        exit_code = 1
    print(f"migration_accept={verdict} exit_code={exit_code} vectors_pass={_vector_counts(vector_execution)[0] if vector_execution is not None else 0}")
    return exit_code


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["accept"]:
        return accept()
    if args == ["accept", "--profile", "g1-r"] or args == ["accept", "--profile=g1-r"]:
        return accept("g1-r")
    if args == ["accept", "--profile", "g2"] or args == ["accept", "--profile=g2"]:
        return accept("g2")
    if args == ["accept", "--profile", "g5"] or args == ["accept", "--profile=g5"]:
        return accept("g5")
    if args == ["accept", "--profile", "g8s"] or args == ["accept", "--profile=g8s"]:
        return accept("g8s")
    if args == ["accept", "--profile", "g5h"] or args == ["accept", "--profile=g5h"]:
        return accept("g5h")
    if args == ["accept", "--profile", "g7"] or args == ["accept", "--profile=g7"]:
        return accept("g7")
    if args == ["accept", "--profile", "g8s-next"] or args == ["accept", "--profile=g8s-next"]:
        return accept("g8s-next")
    if args == ["accept", "--profile", "g8-local-agent"] or args == ["accept", "--profile=g8-local-agent"]:
        return accept("g8-local-agent")
    if args == ["accept", "--profile", "g9"] or args == ["accept", "--profile=g9"]:
        return accept("g9")
    print("usage: python -m v29.migrations accept [--profile g1-r|g2|g5|g8s|g5h|g7|g8s-next|g8-local-agent|g9]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
