"""V28 production composition seam for M1.

Administrators inject a narrow non-autocommit connection factory, expected
PostgreSQL major/login allowlist, and trusted principal registry.  Startup
verifies the exact migration baseline before an executor is exposed.  This
module imports no database driver, HostDB, V24 private state, V27 private runtime,
test harness, network, or provider.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from v28.control.commands import CommandExecutor
from v28.control.eligibility import EligibilityAttestation
from v28.storage import migrations
from v28.storage.repository import Repository


@dataclass(frozen=True, slots=True)
class ProductionComposition:
    executor: CommandExecutor
    repository_factory: Callable
    principal_registry: object
    session_api: object | None = None

    def with_eligibility_attestation(self, attestation: EligibilityAttestation):
        self.executor.eligibility_attestation = attestation
        return self


def compose_production(connection_factory: Callable[[], object], principal_registry,
                       *, expected_major: int,
                       login_allowlist: dict[str, tuple[str, ...]],
                       service_login: str, repository_factory=Repository,
                       session_api=None,
                       eligibility_attestation: EligibilityAttestation | None = None,
                       before_commit: Callable[[], None] | None = None,
                       after_commit: Callable[[], None] | None = None) -> ProductionComposition:
    """Verify storage, then inject persistence/authentication; never build host state."""
    connection = connection_factory()
    try:
        migrations.verify_baseline(
            connection, postgres_major=expected_major,
            allowed_login_memberships=login_allowlist,
            service_login=service_login)
    finally:
        connection.close()
    if session_api is not None:
        # M1 has no dispatch adapter and never invokes a runtime object.
        session_api = None
    executor = CommandExecutor(connection_factory, principal_registry,
                               repository_factory=repository_factory,
                               before_commit=before_commit,
                               after_commit=after_commit)
    if eligibility_attestation is not None:
        executor.eligibility_attestation = eligibility_attestation
    return ProductionComposition(executor, repository_factory, principal_registry, None)
