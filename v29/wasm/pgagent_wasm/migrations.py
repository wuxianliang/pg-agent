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
)

__all__ = ["MIGRATION_STEPS", "MigrationStep"]
