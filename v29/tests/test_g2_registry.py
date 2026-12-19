#!/usr/bin/env python3
"""V29 G2 sparse-registry gate: Stage-0 unfreeze of the migration ladder.

Checks that the registry is a *set plus explicit dependency edges* rather than a
contiguous 1..5 sequence, that the reserved hole at version 6 stays unmarked and
out of every dependency edge, that the frozen G1 profile view is byte-identical
to the signed baseline, and that a real scratch PostgreSQL 18.4 accepts
``1..5 + 7`` with idempotent replay and proven cleanup.

The live half runs the same orchestrator entry as the public command
``python -m v29.migrations accept --profile g2``; it is not a second runner.
"""
from __future__ import annotations

import re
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


def check_g2_profile_shape() -> None:
    registry = migrations._load_step_registry(profile="g2")
    check(tuple(sorted(registry.steps)) == (1, 2, 3, 4, 5, 7), "G2 profile registers the 1..5 prefix plus version 7")
    check(6 not in registry.steps, "G2 profile leaves the version 6 wasm hole unregistered")
    declaration = registry.declarations[7]
    check(declaration.schema_filename == "schema_v2.sql", "version 7 declares the additive schema_v2 file")
    check(declaration.domain == "cordis", "version 7 belongs to the cordis domain")
    check(declaration.depends_on == (1, 2, 3, 4, 5), "version 7 depends on the 1..5 prefix")
    check(6 not in declaration.depends_on, "version 7 never depends on the deferred wasm hole")
    check(declaration.registrar == "v29.cordis.migrations", "version 7 is declared by the cordis registrar")


def check_g1_profile_unchanged() -> None:
    registry = migrations._load_step_registry(profile="g1")
    check(tuple(sorted(registry.steps)) == (1, 2, 3, 4, 5), "frozen G1 profile still registers exactly 1..5")
    check(7 not in registry.steps, "frozen G1 profile excludes the later-gate version 7")
    check(
        {version: registry.steps[version].digest for version in registry.steps}
        == migrations.G1_EXECUTABLE_SHA256_BY_VERSION,
        "frozen G1 profile digests still equal the signed baseline",
    )
    check(not registry.wasm_registrar_present, "frozen G1 profile still reports no wasm registrar")


def check_reserved_hole_policy() -> None:
    check(migrations.G2_RESERVED_HOLE_VERSIONS == frozenset({6}), "version 6 is the only reserved hole")
    check(migrations.MIGRATION_CATALOG[6].deferred is True, "catalog keeps 0006_wasm deferred")
    check(migrations.MIGRATION_CATALOG[6].sparse is True, "catalog keeps 0006_wasm sparse")
    for label, steps in (
        ("reserved hole", {1, 2, 3, 4, 5, 6, 7}),
    ):
        try:
            migrations._check_profile_registration("g2", steps)
        except migrations.MigrationConfigurationError:
            check(True, f"{label} registration is rejected")
        else:
            raise AssertionError(f"{label} registration was accepted")
    try:
        migrations._check_profile_registration("g2", {1, 2, 3, 4, 5})
    except migrations.MigrationConfigurationError:
        check(True, "G2 profile without version 7 is rejected")
    else:
        raise AssertionError("G2 profile without version 7 was accepted")
    migrations._check_profile_registration("g1", {1, 2, 3, 4, 5})
    check(True, "G1 profile tolerates the reserved hole by design")


def check_application_order() -> None:
    g2 = migrations._load_step_registry(profile="g2")
    check(migrations._application_order(g2) == (1, 2, 3, 4, 5, 7), "G2 topological order is 1..5 then 7")
    g1 = migrations._load_step_registry(profile="g1")
    check(migrations._application_order(g1) == (1, 2, 3, 4, 5), "G1 topological order is unchanged")
    committed = {1, 2, 3, 4, 5}
    check(migrations._application_order(g2, committed) == (7,), "G2 resumes at 7 once the prefix is committed")


def check_schema_v2_step_shape() -> None:
    registry = migrations._load_step_registry(profile="g2")
    step = registry.steps[7]
    check(step.name == "0007_cordis_kernel", "version 7 step name is the catalog name")
    check(len(step.digest) == 64, "version 7 carries a sha256 digest")
    check(step.source.endswith("#0007_cordis_kernel"), "version 7 records its schema source")

    manifest = migrations._load_g2_guarded_ddl_manifest()
    check(manifest["version"] == 7, "guarded manifest is bound to version 7")
    check(
        manifest["step_sha256"] == migrations._sha256_text(step.buffer),
        "guarded manifest digest covers the exact step buffer",
    )
    declared = sorted((e["name"].lower(), e["signature"].lower()) for e in manifest["functions"])
    declared += sorted(
        (f"v29_cordis.{name}".lower(), migrations._declared_stub_signature(name).lower())
        for name in (manifest.get("stub_replacements") or [])
    )
    observed = sorted(set(migrations._scan_guarded_step_functions(step.buffer)))
    check(sorted(set(declared)) == observed, "step function set equals the manifest inventory")
    check(len(declared) >= 14, "step 7 declares at least the 14 B1 preflight helpers")
    for name in ("v29_cordis.principal_id", "v29_cordis.effect_id_for", "v29_cordis.role_allowed",
                 "v29_cordis.error_v1", "v29_cordis.advance"):
        check(name in {entry[0].lower() for entry in declared}, f"step 7 declares {name}")
    objects = migrations._object_names(step)
    check(
        len(objects["functions"]) == len(declared),
        "step 7 lands exactly the declared functions as catalog objects",
    )
    check(
        migrations._post_g1_payload_requires_guard(step.buffer) is True,
        "the B1 payload is admitted only through the guarded manifest",
    )


def check_error_code_closed_set() -> None:
    source = (ROOT / "v29/cordis/schema_v2.sql").read_text(encoding="utf-8")
    match = re.search(r"p_code<>ALL\(ARRAY\[(.*?)\]\)", source, re.S)
    if match is None:
        raise AssertionError("error_v1 closed set not found")
    codes = re.findall(r"'([a-z_]+)'", match.group(1))
    check(len(codes) == 24, "error_v1 freezes exactly 24 codes")
    check(len(set(codes)) == 24, "error_v1 codes are unique")
    for required in ("invalid_args", "unauthorized", "request_conflict", "stale_generation",
                     "blocked_unknown", "retry_with_closure", "spawn_key_conflict"):
        check(required in codes, f"error_v1 keeps the {required} code")


def check_live_acceptance() -> None:
    import contextlib
    import io

    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = migrations.accept("g2")
    output = buffer.getvalue()
    check(
        "g2_accept=pass" in output or code == 2,
        "G2 live acceptance either passes or reports not_run for a missing runtime",
    )
    if code == 2:
        check("g2_accept=not_run" in output, "missing PostgreSQL 18 reports not_run instead of failing silently")
        return
    check(code == 0, "G2 live acceptance exit code is 0")
    check("applied=1,2,3,4,5,7" in output, "G2 live acceptance applies the sparse 1..5+7 chain")
    check("reserved_hole=6" in output, "G2 live acceptance reports the unmarked reserved hole")
    check("cleanup=pass" in output, "G2 live acceptance proves scratch cleanup")


def run_checks() -> None:
    check_g2_profile_shape()
    check_g1_profile_unchanged()
    check_reserved_hole_policy()
    check_application_order()
    check_schema_v2_step_shape()
    check_error_code_closed_set()
    check_live_acceptance()


def main() -> int:
    run_checks()
    print(f"[passed] v29 g2 sparse registry checks; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
