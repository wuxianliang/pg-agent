#!/usr/bin/env python3
"""V29 G5 registry closeout: versions 14 and 15, the g5 profile, and two clean accepts.

Version 13 stays the G4R runtime successor. Version 6 stays the deferred hole.
The current unknown-version probe is 28 after host import registers version 26.
Historical admission closeout evidence stopped at version 14 and is left in
place. These accepts land under the executor scratch.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


class _RoleCursor:
    def __init__(self, roles: set[str], schema_present: bool = True) -> None:
        self.roles = roles
        self.schema_present = schema_present
        self.query = ""
        self.params: tuple = ()

    def execute(self, sql: str, params=None) -> None:
        self.query = sql
        self.params = tuple(params or ())

    def fetchone(self):
        if "pg_namespace" in self.query:
            return (self.schema_present,)
        if "pg_roles" in self.query:
            return (self.params[0] in self.roles,)
        return (False,)


def check_catalog_and_profiles() -> None:
    entry = migrations.MIGRATION_CATALOG[14]
    check(entry.step_name == "0014_wasm_admission", "version 14 step name")
    check(entry.domain == "wasm", "version 14 domain is wasm")
    check(entry.depends_on == (1, 7), "version 14 depends only on steps 1 and 7")
    check(entry.schema_filenames == ("sql/schema.sql",), "version 14 schema filename")
    check(entry.deferred is False, "version 14 is not deferred")
    check(entry.g1_required is False, "version 14 is not a G1 requirement")
    check(entry.sparse is True, "version 14 is a sparse later-gate step")

    runtime = migrations.MIGRATION_CATALOG[13]
    check(runtime.step_name == "0013_runtime_successor_ready", "version 13 remains the runtime successor")
    check(runtime.domain == "runtime", "version 13 remains in the runtime domain")
    check(runtime.depends_on == (9, 11, 12), "version 13 dependencies are unchanged")

    hole = migrations.MIGRATION_CATALOG[6]
    check(hole.deferred is True, "version 6 stays deferred")
    check(hole.step_name == "0006_wasm", "version 6 step name is unchanged")
    check(15 in migrations.MIGRATION_CATALOG, "version 15 is registered")
    check(migrations.MIGRATION_CATALOG[15].step_name == "0015_wasm_executor", "version 15 step name")
    check(migrations.MIGRATION_CATALOG[15].depends_on == (14,), "version 15 depends on 14")
    check(16 in migrations.MIGRATION_CATALOG, "version 16 is registered")
    check(migrations.MIGRATION_CATALOG[16].step_name == "0016_g5_g3_g4_association_reads", "version 16 step name")
    check(migrations.MIGRATION_CATALOG[16].depends_on == (15,), "version 16 depends on 15")
    check(17 in migrations.MIGRATION_CATALOG, "version 17 is registered")
    check(migrations.MIGRATION_CATALOG[17].step_name == "0017_cordis_durable_run_streams", "version 17 step name")
    check(migrations.MIGRATION_CATALOG[17].depends_on == (7, 9, 13), "version 17 depends on 7, 9 and 13")
    check(18 in migrations.MIGRATION_CATALOG, "version 18 is registered")
    check(migrations.MIGRATION_CATALOG[18].step_name == "0018_cordis_harness_attempts", "version 18 step name")
    check(migrations.MIGRATION_CATALOG[18].depends_on == (7, 12, 13, 16, 17), "version 18 depends on 7, 12, 13, 16 and 17")
    check(19 in migrations.MIGRATION_CATALOG, "version 19 is registered")
    check(migrations.MIGRATION_CATALOG[19].step_name == "0019_cordis_episode_snapshots", "version 19 step name")
    check(migrations.MIGRATION_CATALOG[19].depends_on == (7, 13, 18), "version 19 depends on 7, 13 and 18")
    check(20 in migrations.MIGRATION_CATALOG, "version 20 is registered")
    check(migrations.MIGRATION_CATALOG[20].step_name == "0020_cordis_cleanup_debt", "version 20 step name")
    check(migrations.MIGRATION_CATALOG[20].depends_on == (7, 13, 19), "version 20 depends on 7, 13 and 19")
    check(25 in migrations.MIGRATION_CATALOG, "version 25 is registered")
    parser_step = migrations.MIGRATION_CATALOG[25]
    check(parser_step.step_name == "0025_wasm_parser_v2", "version 25 step name")
    check(parser_step.domain == "wasm", "version 25 domain is wasm")
    check(parser_step.depends_on == (14,), "version 25 depends on the wasm admission step 14")
    check(parser_step.schema_filenames == ("sql/schema_v4_parser.sql",), "version 25 schema filename")
    check(parser_step.deferred is False, "version 25 is executable")
    check(parser_step.g1_required is False, "version 25 is not a G1 requirement")
    check(parser_step.sparse is True, "version 25 is a sparse later-gate step")
    check(26 in migrations.MIGRATION_CATALOG, "version 26 is registered by the G7 host import line")
    host_step = migrations.MIGRATION_CATALOG[26]
    check(host_step.step_name == "0026_wasm_host_import", "version 26 step name")
    check(host_step.domain == "wasm", "version 26 domain is wasm")
    check(host_step.depends_on == (15, 22, 23, 24, 25), "version 26 depends on 15, 22, 23, 24 and 25")
    check(host_step.schema_filenames == ("sql/schema_v5_host_import.sql",), "version 26 schema filename")
    check(host_step.deferred is False, "version 26 is executable")
    check(host_step.g1_required is False, "version 26 is not a G1 requirement")
    check(host_step.sparse is True, "version 26 is a sparse later-gate step")
    check(max(migrations.MIGRATION_CATALOG) + 1 not in migrations.MIGRATION_CATALOG, "probe 35 is not a registered version")
    check(max(migrations.MIGRATION_CATALOG) + 1 == 35, "unknown probe is max(catalog)+1 == 35")
    for profile, versions in migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS.items():
        check(6 not in versions, f"profile {profile} leaves version 6 unregistered")

    expected = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 25)
    expected_admission = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14)
    check(migrations.G5_ADMISSION_REQUIRED_VERSIONS == expected_admission, "admission required versions stay through 14")
    check(migrations.G5_REQUIRED_VERSIONS == expected, "g5 required versions are admission plus 15, 16 and parser-v2 25")
    check(migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS["g5"] == expected, "g5 required profile exact")
    check(migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"] == frozenset(expected), "g5 allowed profile exact")
    expected_g8s = tuple(sorted(expected + (17,)))
    check(migrations.G8S_REQUIRED_VERSIONS == expected_g8s, "g8s required versions are g5 plus 17")
    check(migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS["g8s"] == expected_g8s, "g8s required profile exact")
    check(migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"] == frozenset(expected_g8s), "g8s allowed profile exact")
    check(17 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"], "g5 does not allow version 17")
    expected_g5h = tuple(sorted(expected_g8s + (18, 19, 20, 21, 22, 23, 24)))
    check(migrations.G5H_REQUIRED_VERSIONS == expected_g5h, "g5h required versions are g8s plus 18-24")
    check(migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS["g5h"] == expected_g5h, "g5h required profile exact")
    check(migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5h"] == frozenset(expected_g5h), "g5h allowed profile exact")
    check(26 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"], "g5 does not allow version 26")
    check(26 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"], "g8s does not allow version 26")
    check(26 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5h"], "g5h does not allow version 26")
    expected_g7 = tuple(sorted(expected_g5h + (26, 27, 28)))
    check(migrations.G7_REQUIRED_VERSIONS == expected_g7, "g7 required versions are g5h plus 26, 27 and 28")
    check(migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS["g7"] == expected_g7, "g7 required profile exact")
    check(migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g7"] == frozenset(expected_g7), "g7 allowed profile exact")
    check(
        set(migrations.G5H_REQUIRED_VERSIONS).issubset(migrations.G7_REQUIRED_VERSIONS),
        "g7 keeps the complete g5h chain",
    )
    check(6 not in migrations.G7_REQUIRED_VERSIONS, "g7 leaves version 6 unregistered")
    check(
        set(migrations.G7_REQUIRED_VERSIONS) - set(migrations.G5H_REQUIRED_VERSIONS) == {26, 27, 28},
        "g7 adds exactly versions 26, 27 and 28 to the g5h set",
    )
    check(18 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"], "g5 does not allow version 18")
    check(18 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"], "g8s does not allow version 18")
    check(19 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"], "g5 does not allow version 19")
    check(19 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"], "g8s does not allow version 19")
    check(20 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"], "g5 does not allow version 20")
    check(20 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"], "g8s does not allow version 20")
    check(migrations.G4R_REQUIRED_VERSIONS == (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13), "g4r required versions stay through 13")
    check(14 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g4r"], "g4r does not allow version 14")
    check(15 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g4r"], "g4r does not allow version 15")
    check(16 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g4r"], "g4r does not allow version 16")
    check(15 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g1"], "g1 does not allow version 15")
    check(16 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g1"], "g1 does not allow version 16")
    check(14 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g1"], "g1 does not allow version 14")
    check(13 not in migrations.G1_REQUIRED_VERSIONS, "g1 required versions do not include 13")

    g1 = migrations._load_step_registry(profile="g1")
    check(tuple(sorted(g1.steps)) == (1, 2, 3, 4, 5), "g1 profile is still exactly 1..5")
    check(14 not in g1.steps and 15 not in g1.steps and 16 not in g1.steps and 13 not in g1.steps, "g1 profile loads neither 13, 14, 15, nor 16")
    check(not g1.wasm_registrar_present, "g1 profile reports no wasm registrar")

    g4r = migrations._load_step_registry(profile="g4r")
    check(tuple(sorted(g4r.steps)) == migrations.G4R_REQUIRED_VERSIONS, "g4r profile chain is unchanged")
    check(14 not in g4r.steps and 15 not in g4r.steps, "g4r profile does not load versions 14 or 15")

    g5h = migrations._load_step_registry(profile="g5h")
    check(tuple(sorted(g5h.steps)) == expected_g5h, "g5h profile loads exactly 1-5, 7-24 and parser-v2 25")
    check(18 in g5h.steps, "g5h profile loads harness version 18")
    check(g5h.declarations[18].domain == "cordis", "loaded version 18 stays in the cordis domain")
    check(g5h.declarations[18].depends_on == (7, 12, 13, 16, 17), "loaded version 18 depends_on")
    check(19 in g5h.steps, "g5h profile loads episode snapshot version 19")
    check(g5h.declarations[19].domain == "cordis", "loaded version 19 stays in the cordis domain")
    check(g5h.declarations[19].depends_on == (7, 13, 18), "loaded version 19 depends_on")
    check(20 in g5h.steps, "g5h profile loads cleanup debt version 20")
    check(g5h.declarations[20].domain == "cordis", "loaded version 20 stays in the cordis domain")
    check(g5h.declarations[20].depends_on == (7, 13, 19), "loaded version 20 depends_on")

    migrations._check_profile_registration("g7", set(expected_g7))
    check(True, "g7 registration accepts the complete chain")
    for missing_version in (26, 25, 15):
        try:
            migrations._check_profile_registration("g7", set(expected_g7) - {missing_version})
        except migrations.MigrationConfigurationError as exc:
            check(str(missing_version) in str(exc), f"g7 registration rejects a chain missing version {missing_version}")
        else:
            raise AssertionError(f"g7 registration accepted a chain missing version {missing_version}")
    try:
        migrations._check_profile_registration("g7", set(expected_g7) | {6})
    except migrations.MigrationConfigurationError as exc:
        check("reserved-hole" in str(exc), "g7 registration rejects version 6")
    else:
        raise AssertionError("g7 registration accepted version 6")
    migrations._check_profile_registration("g5", set(expected))
    check(True, "g5 registration accepts the complete chain")
    try:
        migrations._check_profile_registration("g5", set(expected) - {14})
    except migrations.MigrationConfigurationError as exc:
        check("14" in str(exc), "g5 registration rejects a chain missing version 14")
    else:
        raise AssertionError("g5 registration accepted a chain missing version 14")
    try:
        migrations._check_profile_registration("g5", set(expected) | {6})
    except migrations.MigrationConfigurationError as exc:
        check("reserved-hole" in str(exc), "g5 registration rejects version 6")
    else:
        raise AssertionError("g5 registration accepted version 6")

    # S0 has no registrar, so g5 fails closed. S1 adds the registrar without
    # editing this S0 file, so a successful load must be version 14 itself.
    try:
        g5 = migrations._load_step_registry(profile="g5")
    except migrations.MigrationConfigurationError as exc:
        check("14" in str(exc), "g5 profile fails closed until the wasm registrar exists")
        with contextlib.redirect_stdout(io.StringIO()):
            accept_code = migrations.accept("g5")
        check(accept_code == 1, "accept --profile g5 fails closed before the registrar exists")
    else:
        check(14 in g5.steps, "g5 profile loads wasm admission version 14")
        check(15 in g5.steps, "g5 profile loads executor version 15")
        check(16 in g5.steps, "g5 profile loads association-reads version 16")
        check(g5.declarations[14].domain == "wasm", "loaded version 14 stays in the wasm domain")
        check(g5.steps[14].name == "0014_wasm_admission", "loaded version 14 step name")
        check(g5.declarations[14].depends_on == (1, 7), "loaded version 14 depends_on")
        check(g5.steps[15].name == "0015_wasm_executor", "loaded version 15 step name")
        check(g5.declarations[15].depends_on == (14,), "loaded version 15 depends_on")
        check(g5.steps[16].name == "0016_g5_g3_g4_association_reads", "loaded version 16 step name")
        check(g5.declarations[16].depends_on == (15,), "loaded version 16 depends_on")
        check(
            migrations._sha256_text(g5.steps[14].buffer) == migrations._load_g5_guarded_manifest()["step_sha256"],
            "loaded version 14 bytes match the guarded manifest digest",
        )
    with contextlib.redirect_stderr(io.StringIO()) as stderr_buffer:
        usage_code = migrations.main(["accept", "--profile", "g4r"])
    check(usage_code == 2 and "usage:" in stderr_buffer.getvalue(), "g4r remains outside the accept profiles")


def check_parser_v2_guard() -> None:
    """The parser-v2 guard must accept its own step and reject any byte drift."""
    g5h = migrations._load_step_registry(profile="g5h")
    step = g5h.steps[25]
    migrations._validate_parser_v2_guarded_step(step)
    check(True, "parser-v2 guarded step matches its manifest")
    check(
        migrations._sha256_text(step.buffer) == migrations.PARSER_V2_GUARDED_STEP_SHA256,
        "parser-v2 guarded digest is pinned",
    )
    check(
        migrations.PARSER_V2_CURRENT_COORDINATE in step.buffer
        and migrations.PARSER_V2_LEGACY_COORDINATE in step.buffer,
        "parser-v2 step carries both generations in its CHECK constraints",
    )
    check(
        migrations.PARSER_V2_CURRENT_CONTEXT_DIGEST in step.buffer
        and migrations.PARSER_V2_LEGACY_CONTEXT_DIGEST in step.buffer,
        "parser-v2 step carries both admission context digests",
    )
    tampered_buffer = step.buffer.replace(
        "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0",
        "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-9.9.9",
        1,
    )
    check(tampered_buffer != step.buffer, "parser-v2 tamper probe changed the step")
    tampered = migrations.ExecutableStep(
        version=25,
        name="0025_wasm_parser_v2",
        buffer=tampered_buffer,
        digest=migrations._sha256_text(tampered_buffer),
        source="test#0025_wasm_parser_v2",
    )
    try:
        migrations._validate_parser_v2_guarded_step(tampered)
    except migrations.MigrationApplyError as exc:
        check(exc.reason == "guard_artifact_invalid", f"parser-v2 tamper reason {exc.reason}")
    else:
        raise AssertionError("a tampered parser-v2 step passed the guard")


def check_wasm_scanner_and_manifest() -> None:
    manifest = migrations._load_g5_guarded_manifest()
    check(manifest["schema"] == migrations.G5_GUARDED_SCHEMA_ID, "g5 manifest schema id")
    check(manifest["version"] == 14, "g5 manifest version")
    check(manifest["step_name"] == "0014_wasm_admission", "g5 manifest step name")
    check(tuple(manifest["depends_on"]) == (1, 7), "g5 manifest depends_on")
    check(manifest["owner"] == "v29_wasm_extension_owner", "g5 manifest owner")
    try:
        loaded = migrations._load_step_registry(profile="g5")
    except migrations.MigrationConfigurationError:
        loaded = None
    if loaded is None or 14 not in loaded.steps:
        check(manifest["functions"] == [], "manifest inventories no functions before the wasm step exists")
    else:
        observed = sorted(migrations._scan_g5_guarded_step_functions(loaded.steps[14].buffer))
        declared = sorted(
            (str(entry["name"]).lower(), str(entry["signature"]).lower())
            for entry in manifest["functions"]
        )
        check(observed == declared, "manifest function inventory matches the wasm step")

    buffer = (
        "CREATE FUNCTION pgagent_wasm.artifact_admit(payload bytea)\n"
        "RETURNS bytea LANGUAGE sql AS $$ SELECT payload $$;\n"
        "CREATE FUNCTION v29_cordis.wasm_artifact_approve(payload bytea)\n"
        "RETURNS bytea LANGUAGE sql AS $$ SELECT payload $$;\n"
    )
    legacy = migrations._scan_guarded_step_functions(buffer)
    wasm = migrations._scan_g5_guarded_step_functions(buffer)
    check(legacy == [("v29_cordis.wasm_artifact_approve", "wasm_artifact_approve(bytea)")], "legacy scanner misses pgagent_wasm")
    check(
        sorted(wasm) == [
            ("pgagent_wasm.artifact_admit", "artifact_admit(bytea)"),
            ("v29_cordis.wasm_artifact_approve", "wasm_artifact_approve(bytea)"),
        ],
        "g5 scanner sees both namespaces",
    )
    check(not any(name.startswith("pgagent_wasm.") for name, _signature in legacy), "legacy observed set hides pgagent_wasm")

    step = migrations.ExecutableStep(
        version=14,
        name="0014_wasm_admission",
        buffer=buffer,
        digest=migrations._sha256_text(buffer),
        source="test#0014_wasm_admission",
    )
    try:
        migrations._validate_g5_guarded_step(step)
    except migrations.MigrationApplyError as exc:
        check(exc.reason == "guard_artifact_invalid", "a step whose bytes differ from the manifest is rejected")
    else:
        raise AssertionError("synthetic function-bearing step 14 passed the reviewed manifest")

    roles = {"v29_wasm_extension_owner", "v29_wasm_executor", "v29_cordis_executor"}
    migrations._validate_cross_schema_dependency(_RoleCursor(roles), 14)
    check(True, "step 14 accepts the three predecessor roles")
    try:
        migrations._validate_cross_schema_dependency(_RoleCursor(roles - {"v29_wasm_executor"}), 14)
    except migrations.MigrationApplyError as exc:
        check(exc.reason == "missing_dependency", "step 14 fails closed when a predecessor role is absent")
        check("v29_wasm_executor" in exc.detail, "missing role is named")
    else:
        raise AssertionError("step 14 accepted a cluster missing v29_wasm_executor")


def check_two_clean_accepts() -> None:
    tests = Path(__file__).resolve().parent
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))
    from test_g5_executor_registry import ensure_g5_executor_package

    ensure_g5_executor_package()
    evidence = ROOT / "v29/.scratch/g5-executor-wp1/registry-accept"
    evidence.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(evidence, 0o700)
    reproduced: list[str] = []
    digest = migrations._load_g5_guarded_manifest()["step_sha256"]
    for index in (1, 2):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = migrations.accept("g5")
        text = buffer.getvalue().strip()
        path = evidence / f"accept-run-{index}.txt"
        path.write_text(text + "\n", encoding="utf-8")
        os.chmod(path, 0o600)
        check(code == 0, f"accept g5 run {index} exited {code}: {text}")
        prefix, _started = text.split(" started=", 1)
        check(
            prefix == "g5_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,25 cleanup=pass",
            f"accept g5 run {index} line {text}",
        )
        reproduced.append(prefix)
    check(reproduced[0] == reproduced[1], "the two accept runs disagree on the applied chain")
    digest_path = evidence / "guarded-step-sha256.txt"
    digest_path.write_text(digest + "\n", encoding="utf-8")
    os.chmod(digest_path, 0o600)
    check(len(digest) == 64, "guarded step digest was not recorded")


def main() -> int:
    check_catalog_and_profiles()
    check_parser_v2_guard()
    check_wasm_scanner_and_manifest()
    check_two_clean_accepts()
    print(f"[passed] v29 g5 admission trust chain; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5 admission trust chain; cases={CASES}; error={exc}", file=sys.stderr)
        raise
