#!/usr/bin/env python3
"""V29 G5-S0 gate: wasm admission version 14 and the g5 registry profile.

Version 13 stays the G4R runtime successor. Version 6 stays the deferred hole.
The unknown-version probe is 15.
"""
from __future__ import annotations

import contextlib
import io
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
    for profile, versions in migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS.items():
        check(6 not in versions, f"profile {profile} leaves version 6 unregistered")

    expected = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14)
    check(migrations.G5_REQUIRED_VERSIONS == expected, "g5 required versions are G4R plus 14")
    check(migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS["g5"] == expected, "g5 required profile exact")
    check(migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"] == frozenset(expected), "g5 allowed profile exact")
    check(migrations.G4R_REQUIRED_VERSIONS == expected[:-1], "g4r required versions stay through 13")
    check(14 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g4r"], "g4r does not allow version 14")
    check(14 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g1"], "g1 does not allow version 14")
    check(13 not in migrations.G1_REQUIRED_VERSIONS, "g1 required versions do not include 13")

    g1 = migrations._load_step_registry(profile="g1")
    check(tuple(sorted(g1.steps)) == (1, 2, 3, 4, 5), "g1 profile is still exactly 1..5")
    check(14 not in g1.steps and 13 not in g1.steps, "g1 profile loads neither 13 nor 14")
    check(not g1.wasm_registrar_present, "g1 profile reports no wasm registrar")

    g4r = migrations._load_step_registry(profile="g4r")
    check(tuple(sorted(g4r.steps)) == migrations.G4R_REQUIRED_VERSIONS, "g4r profile chain is unchanged")
    check(14 not in g4r.steps, "g4r profile does not load version 14")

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
        check(g5.declarations[14].domain == "wasm", "loaded version 14 stays in the wasm domain")
        check(g5.steps[14].name == "0014_wasm_admission", "loaded version 14 step name")
        check(g5.declarations[14].depends_on == (1, 7), "loaded version 14 depends_on")
        check(
            migrations._sha256_text(g5.steps[14].buffer) == migrations._load_g5_guarded_manifest()["step_sha256"],
            "loaded version 14 bytes match the guarded manifest digest",
        )
    with contextlib.redirect_stderr(io.StringIO()) as stderr_buffer:
        usage_code = migrations.main(["accept", "--profile", "g4r"])
    check(usage_code == 2 and "usage:" in stderr_buffer.getvalue(), "g4r remains outside the accept profiles")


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


def main() -> int:
    check_catalog_and_profiles()
    check_wasm_scanner_and_manifest()
    print(f"[passed] v29 g5 registry; cases={CASES}; stage=S0")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5 registry; error={exc}", file=sys.stderr)
        raise
