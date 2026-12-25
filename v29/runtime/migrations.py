"""Declarative runtime migration registration for V29 G4.

This module intentionally performs no I/O and imports no database driver.  The
sole migration orchestrator interprets these immutable declarations.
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
    # G4 Agent Run builds on the embedded v29_obs projection (5), the Cordis
    # kernel (7), and the V25 execution backend (8).  Version 6 remains the
    # reserved wasm hole and is not a dependency.
    MigrationStep(
        version=9,
        step_name="0009_runtime_agent_run",
        schema_filename="schema_v1.sql",
        domain="runtime",
        depends_on=(5, 7, 8),
    ),
    # G4R serializes successor readiness with all seven debt kinds and adds the
    # narrow operator execution-dispute authority.  The full G4V2 product chain
    # is an explicit prerequisite; version 6 remains a reserved deferred hole.
    MigrationStep(
        version=13,
        step_name="0013_runtime_successor_ready",
        schema_filename="schema_v2_ready.sql",
        domain="runtime",
        depends_on=(9, 11, 12),
    ),
)

__all__ = ["MIGRATION_STEPS", "MigrationStep"]
