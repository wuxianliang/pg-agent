"""Declarative Cordis migration registrations for V29 G1.

This module intentionally performs no I/O and imports no database driver.  The
sole migration orchestrator interprets these immutable declarations in a later
slice.
"""

from typing import NamedTuple


class MigrationStep(NamedTuple):
    """Immutable declaration of one executable migration step."""

    version: int
    step_name: str
    schema_filename: str
    domain: str
    depends_on: tuple[int, ...]


MIGRATION_STEPS: tuple[MigrationStep, ...] = (
    MigrationStep(
        version=1,
        step_name="0001_cordis_base",
        schema_filename="schema_v1.sql",
        domain="cordis",
        depends_on=(),
    ),
    MigrationStep(
        version=2,
        step_name="0002_cordis_lifecycle",
        schema_filename="schema_v1.sql",
        domain="cordis",
        depends_on=(1,),
    ),
    # G2 registers the spare version 7 on top of the 1..5 prefix.  Version 6
    # stays reserved for wasm and is deliberately not a dependency edge.
    MigrationStep(
        version=7,
        step_name="0007_cordis_kernel",
        schema_filename="schema_v2.sql",
        domain="cordis",
        depends_on=(1, 2, 3, 4, 5),
    ),
    # GC-08: additive settlement projection.  Version 12 depends on the frozen
    # Cordis kernel (7) and the V25 exec ledger foundation (8), but never edits
    # either frozen artifact.  The wasm hole at version 6 remains untouched.
    MigrationStep(
        version=12,
        step_name="0012_cordis_settlement_projection_v2",
        schema_filename="schema_v3_projection.sql",
        domain="cordis",
        depends_on=(7, 8),
    ),
    # G8-S WP1: additive durable run stream schema contract.  Version 17 depends
    # on the frozen Cordis kernel (7), the G4 runtime run/session authority (9),
    # and the G4R readiness/debt serialization step (13).  It does not depend on
    # migration 18, and it does not edit any frozen SQL artifact.
    MigrationStep(
        version=17,
        step_name="0017_cordis_durable_run_streams",
        schema_filename="schema_v3_streams.sql",
        domain="cordis",
        depends_on=(7, 9, 13),
    ),
    # G5H H1-01: additive Harness event business schema.  Version 18 depends on
    # the frozen Cordis kernel (7), V25 settlement projection (12), G4R
    # readiness/debt (13), G5 association reads (16), and the G8-S stream
    # contract (17).  It does not implement the narrow append writer.
    MigrationStep(
        version=18,
        step_name="0018_cordis_harness_attempts",
        schema_filename="schema_v4_harness.sql",
        domain="cordis",
        depends_on=(7, 12, 13, 16, 17),
    ),
    # G5H H3-01: additive episode snapshot storage and revision CAS/read entry.
    # Version 19 depends on the frozen Cordis kernel (7), G4R readiness/debt
    # serialization (13), and the Harness event business schema (18).  It never
    # edits any earlier migration, including 17 and 18.
    MigrationStep(
        version=19,
        step_name="0019_cordis_episode_snapshots",
        schema_filename="schema_v5_episode.sql",
        domain="cordis",
        depends_on=(7, 13, 18),
    ),
    # G5H R2 full PASS: additive durable last claim owner for exact replay.
    MigrationStep(
        version=24,
        step_name="0024_cordis_effect_last_claim_owner",
        schema_filename="schema_v10_claim_owner.sql",
        domain="cordis",
        depends_on=(7,),
    ),
    # G8-S S1/S2: additive model-text append entrypoint.  Version 29 depends on
    # the G8-S stream contract (17) and the G5H stream initialization/identity
    # prereqs (22), which in turn close over the frozen Cordis kernel (7) and the
    # G4 run authority (9).  It edits no earlier step byte, adds no second event
    # authority and adds no second global allocator.
    MigrationStep(
        version=29,
        step_name="0029_cordis_model_text",
        schema_filename="schema_v11_model_text.sql",
        domain="cordis",
        depends_on=(7, 9, 17, 22),
    ),
    # G8-S S5: additive terminal seal wiring.  Version 30 depends on the frozen
    # Cordis kernel (7), the G4 run authority (9), the G8-S stream contract (17)
    # and the G5H stream initialization prerequisite (22).  It adds one trigger
    # and one trigger function, edits no earlier step byte, takes no new grant
    # and creates no table.
    MigrationStep(
        version=30,
        step_name="0030_cordis_terminal_seal",
        schema_filename="schema_v12_terminal_seal.sql",
        domain="cordis",
        depends_on=(7, 9, 17, 22),
    ),
    # G10 N1: additive Cordis install/pin/RuntimeBinding surface for the
    # host-owned native_service artifact lane.  Version 31 depends on the frozen
    # Cordis kernel (7) and the GC-08 settlement projection (12).  It adds six
    # tables, one settlement guard trigger, a strict-superset artifact-kind CHECK
    # and a set of narrow SECURITY DEFINER entries; it never edits a frozen step.
    MigrationStep(
        version=31,
        step_name="0031_cordis_native_service_v1",
        schema_filename="schema_native_service_v1.sql",
        domain="cordis",
        depends_on=(7, 12),
    ),
    # G8-S S4-full: additive lossy wake hint.  Version 32 depends on the frozen
    # stream contract (17), the G4 run authority (9) and the G4R readiness step
    # (13).  It attaches one AFTER INSERT trigger on run_stream_entries and adds
    # no table, authority, grant or lock.
    MigrationStep(
        version=32,
        step_name="0032_cordis_stream_wake",
        schema_filename="schema_v13_stream_wake.sql",
        domain="cordis",
        depends_on=(7, 9, 13, 17),
    ),
    # G8-S S6 final-only: additive R1 replacement descriptor.  Version 33
    # depends on the frozen stream contract (17), the model-text writer (29) and
    # the terminal seal (30).  It adds one table, one trigger function and one
    # trigger; it stores no second text, entry, producer seq or global seq.
    MigrationStep(
        version=33,
        step_name="0033_cordis_model_text_final",
        schema_filename="schema_v14_model_text_final.sql",
        domain="cordis",
        depends_on=(7, 9, 13, 17, 29, 30),
    ),
    # G5H R2 (owner choice A): additive install artifact binding.  Version 23
    # depends on the runtime prerequisites (22) and never edits an earlier file.
    MigrationStep(
        version=23,
        step_name="0023_cordis_install_artifact_binding",
        schema_filename="schema_v9_install_artifact.sql",
        domain="cordis",
        depends_on=(7, 13, 19, 22),
    ),
    # G5H R2: additive runtime prerequisites (stream initialization and the
    # trusted S1 artifact identity reader).  Version 22 depends on the kernel
    # (7), readiness (13), association reads (16), episode snapshots (19) and
    # durable event bindings (21); it never edits an earlier migration.
    MigrationStep(
        version=22,
        step_name="0022_cordis_runtime_prerequisites",
        schema_filename="schema_v8_r2.sql",
        domain="cordis",
        depends_on=(7, 13, 16, 19, 21),
    ),
    # G5H WP2a: additive durable Harness event binding.  Version 21 depends on
    # the frozen kernel (7), G4R readiness (13), Harness events (18) and the
    # cleanup debt step (20).  It adds one table and two narrow functions and
    # never edits an earlier migration.
    MigrationStep(
        version=21,
        step_name="0021_cordis_harness_event_bindings",
        schema_filename="schema_v7_binding.sql",
        domain="cordis",
        depends_on=(7, 13, 18),
    ),
    # G5H H4-00: additive narrow cleanup debt writer.  Version 20 depends on the
    # frozen Cordis kernel (7), G4R readiness/debt serialization (13), and the
    # Harness episode snapshot step (19).  It creates no table, trigger, index
    # or schema change and never edits any earlier migration.
    MigrationStep(
        version=20,
        step_name="0020_cordis_cleanup_debt",
        schema_filename="schema_v6_debt.sql",
        domain="cordis",
        depends_on=(7, 13, 19),
    ),
)

__all__ = ["MIGRATION_STEPS", "MigrationStep"]
