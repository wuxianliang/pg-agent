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
    dispatch_service: object | None = None
    export_service: object | None = None

    def with_eligibility_attestation(self, attestation: EligibilityAttestation):
        self.executor.eligibility_attestation = attestation
        return self

    def close(self) -> None:
        if self.dispatch_service is not None:
            self.dispatch_service.close()


def compose_production(connection_factory: Callable[[], object], principal_registry,
                       *, expected_major: int,
                       login_allowlist: dict[str, tuple[str, ...]],
                       service_login: str, repository_factory=Repository,
                       session_api=None,
                       eligibility_attestation: EligibilityAttestation | None = None,
                       endpoint_configs=None, principal_map=None, runtime_owner_registry=None,
                       owner_stop_attestation=None, export_targets=None,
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
    dispatch_service = None
    export_service = None
    if session_api is not None:
        if endpoint_configs is None:
            raise ValueError("session_api requires trusted endpoint_configs")
        from v28.adapters.v27 import V27Adapter
        adapter = V27Adapter(session_api, endpoint_configs, principal_map or {},
                             runtime_owner_registry, owner_stop_attestation)
    executor = CommandExecutor(connection_factory, principal_registry,
                               repository_factory=repository_factory,
                               before_commit=before_commit,
                               after_commit=after_commit)
    if session_api is not None:
        from v28.control.dispatch import DispatchService
        dispatch_service = DispatchService(executor, principal_registry, adapter,
                                           connection_factory, repository_factory)
    if eligibility_attestation is not None:
        executor.eligibility_attestation = eligibility_attestation
    if export_targets is not None:
        from v28.control.export_service import EosExportService
        from v28.control.exporting import EosExporter
        export_service = EosExportService(executor, EosExporter(export_targets),
                                          connection_factory, repository_factory)
    return ProductionComposition(executor, repository_factory, principal_registry,
                                 session_api, dispatch_service, export_service)
