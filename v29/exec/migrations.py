"""Declarative exec migration registrations for V29 G1.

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


MIGRATION_STEPS: tuple[MigrationStep, ...] = (
    MigrationStep(
        version=3,
        step_name="0003_exec_base",
        schema_filename="schema_v1.sql",
    ),
    MigrationStep(
        version=4,
        step_name="0004_exec_runtime",
        schema_filename="schema_v1.sql",
    ),
)

__all__ = ["MIGRATION_STEPS", "MigrationStep"]
