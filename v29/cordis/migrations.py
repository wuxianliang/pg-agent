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
)

__all__ = ["MIGRATION_STEPS", "MigrationStep"]
