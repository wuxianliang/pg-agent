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
    domain: str
    depends_on: tuple[int, ...]


MIGRATION_STEPS: tuple[MigrationStep, ...] = (
    MigrationStep(
        version=3,
        step_name="0003_exec_base",
        schema_filename="schema_v1.sql",
        domain="exec",
        depends_on=(2,),
    ),
    MigrationStep(
        version=4,
        step_name="0004_exec_runtime",
        schema_filename="schema_v1.sql",
        domain="exec",
        depends_on=(3,),
    ),
    MigrationStep(
        version=8,
        step_name="0008_exec_obligations",
        schema_filename="schema_v2.sql",
        domain="exec",
        depends_on=(7,),
    ),
    MigrationStep(
        version=10,
        step_name="0010_exec_obligation_contract_v2",
        schema_filename="schema_v3.sql",
        domain="exec",
        depends_on=(8,),
    ),
    MigrationStep(
        version=11,
        step_name="0011_exec_new_attempt_policy",
        schema_filename="schema_v3_retry.sql",
        domain="exec",
        depends_on=(10,),
    ),
)

__all__ = ["MIGRATION_STEPS", "MigrationStep"]
