"""Wasm admission migration registrations.

This module performs no I/O and imports no database driver. The migration
orchestrator owns execution.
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
        version=14,
        step_name="0014_wasm_admission",
        schema_filename="sql/schema.sql",
        domain="wasm",
        depends_on=(1, 7),
    ),
    MigrationStep(
        version=15,
        step_name="0015_wasm_executor",
        schema_filename="sql/schema_v2_executor.sql",
        domain="wasm",
        depends_on=(14,),
    ),
    MigrationStep(
        version=16,
        step_name="0016_g5_g3_g4_association_reads",
        schema_filename="sql/schema_v3_association_reads.sql",
        domain="wasm",
        depends_on=(15,),
    ),
    # parser-v2: additive successor of the G5 admission chain. It replaces the
    # four functions that hardcode the 0.263 parser coordinate and widens the
    # table CHECK constraints to accept legacy rows; it edits no step 14/15/16
    # byte and adds no table.
    MigrationStep(
        version=25,
        step_name="0025_wasm_parser_v2",
        schema_filename="sql/schema_v4_parser.sql",
        domain="wasm",
        depends_on=(14,),
    ),
    # G7-1 synchronous host import: additive, default-closed catalog. It depends
    # on the complete G5 executor chain (15), the R2 prerequisites (22, 23), the
    # claim-owner successor (24) and parser-v2 (25). It declares no native
    # symbol and enables nothing.
    MigrationStep(
        version=26,
        step_name="0026_wasm_host_import",
        schema_filename="sql/schema_v5_host_import.sql",
        domain="wasm",
        depends_on=(15, 22, 23, 24, 25),
    ),
    MigrationStep(
        version=27,
        step_name="0027_wasm_host_admission",
        schema_filename="sql/schema_v6_host_admission.sql",
        domain="wasm",
        depends_on=(26,),
    ),
    MigrationStep(
        version=28,
        step_name="0028_wasm_host_identity",
        schema_filename="sql/schema_v7_host_identity.sql",
        domain="wasm",
        depends_on=(27,),
    ),
    # G9-1 async admission-only successor. It depends explicitly on the G7 host
    # identity step (28), admits the exact async profile/contract pair and adds
    # only default-closed policy/approval/attestation guards. It installs no
    # executor, no native symbol and no extension member.
    MigrationStep(
        version=34,
        step_name="0034_wasm_async_admission",
        schema_filename="sql/schema_v8_async.sql",
        domain="wasm",
        depends_on=(28,),
    ),
    # G9-2 async executor gate. Depends explicitly on the admission successor
    # (34); the extension is upgraded to 1.2.0 by the g9-only provisioning path
    # before this step body runs.
    MigrationStep(
        version=35,
        step_name="0035_wasm_async_executor",
        schema_filename="sql/schema_v9_async_executor.sql",
        domain="wasm",
        depends_on=(34,),
    ),

    # G9-2 additive profile-v2 child execution successor. Depends explicitly on
    # step 35; adds only append-only default-closed child pins/edges and its own
    # entry, reusing the separate 1.2.0 library without touching v1 gate bytes.
    MigrationStep(
        version=36,
        step_name="0036_wasm_async_child",
        schema_filename="sql/schema_v10_async_child.sql",
        domain="wasm",
        depends_on=(35,),
    ),
)

__all__ = ["MIGRATION_STEPS", "MigrationStep"]
