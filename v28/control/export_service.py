"""Public export wrapper: PostgreSQL authorization first, file IO after commit."""
from __future__ import annotations

from v28.control.internal import m3_internal_handler
from v28.control.ownership import DomainViolation
from v28.control.commands import ExecutionResult, WireEnvelope


class EosExportService:
    def __init__(self, executor, publisher, connection_factory, repository_factory):
        self.executor = executor
        self.publisher = publisher
        self.connection_factory = connection_factory
        self.repository_factory = repository_factory
        executor.export_publisher = publisher
        if executor.internal_authority is None:
            executor.internal_authority = self
        self.internal_capability = executor.internal_authority
        old_handler = executor.internal_handler
        def handler(verb, request, repository, invocation=None):
            if verb == "export_eos_result":
                return m3_internal_handler(executor, verb, request, repository, invocation)
            if old_handler is not None:
                return old_handler(verb, request, repository, invocation)
            return m3_internal_handler(executor, verb, request, repository, invocation)
        executor.internal_handler = handler

    def execute(self, verb, value, context):
        result = self.executor.execute(verb, value, context)
        if verb != "export_eos" or not result.envelope.ok:
            return result
        payload = dict(result.envelope.result)
        connection = self.connection_factory()
        try:
            repository = self.repository_factory(connection)
            with repository.transaction():
                receipt = repository.export_receipt(payload["export_id"])
            if receipt is None:
                raise DomainViolation("evidence_stale", "stale", True)
            projection = receipt["projection"]
            try:
                self.publisher.publish(
                    export_id=payload["export_id"], epic_id=payload["epic_id"],
                    epic_revision=payload["epic_revision"], export_revision=payload["export_revision"],
                    event_watermark=payload["event_watermark"], content_hash=payload["content_hash"],
                    target_repo=value["target_repo"], target_worktree=value["target_worktree"],
                    epic_row=projection)
            except DomainViolation as exc:
                if result.envelope.disposition == "replay" and exc.code == "stale_revision":
                    return result
                return ExecutionResult(WireEnvelope(1, verb, value.get("request_key"), False,
                    exc.disposition, None, {"code": exc.code, "retryable": exc.retryable}), False)
        finally:
            connection.close()
        internal = self.executor.execute_internal("export_eos_result", {
            "request_key": value["request_key"] + ":result",
            "export_id": payload["export_id"], "epic_id": payload["epic_id"],
            "target_repo": value["target_repo"], "target_worktree": value["target_worktree"],
            "content_hash": payload["content_hash"],
        }, self.internal_capability)
        if not internal.envelope.ok:
            return internal
        return result
