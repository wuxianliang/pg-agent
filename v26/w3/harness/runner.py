"""Valid-iteration runner framework for future W3 execution adapters.

WI1 intentionally does not include a fault-execution adapter.  Later Lane-C work
can plug an adapter into `IterationRunner` without changing the evidence schema,
cell vocabulary, invalid-timing cap, or per-construct accounting rules.
"""
from __future__ import annotations

from typing import Any, Protocol

from .evidence import EvidenceWriter
from .matrix import CaseSpec, is_valid_iteration


class AdapterUnavailable(RuntimeError):
    pass


class ExecutionAdapter(Protocol):
    """Protocol later Lane-C execution code must implement.

    The adapter returns a complete `w3-evidence-v1` iteration object.  It must
    not write files itself; `IterationRunner` writes evidence through the
    transaction-guarded `EvidenceWriter` exactly once per recorded attempt.
    """

    def execute_iteration(
        self,
        *,
        case: CaseSpec,
        construct: str | None,
        iteration: int,
        attempt_index: int,
    ) -> dict[str, Any]:
        ...


class UnavailableExecutionAdapter:
    def __init__(self, reason: str) -> None:
        self.reason = reason

    def execute_iteration(
        self,
        *,
        case: CaseSpec,
        construct: str | None,
        iteration: int,
        attempt_index: int,
    ) -> dict[str, Any]:
        raise AdapterUnavailable(self.reason)


class IterationRunner:
    def __init__(self, writer: EvidenceWriter) -> None:
        self.writer = writer

    @staticmethod
    def _iteration_label(construct: str | None, attempt_index: int) -> str:
        prefix = "case" if construct is None else construct.replace("_", "-")
        return f"{prefix}-{attempt_index:06d}"

    def run_case(self, spec: CaseSpec, adapter: ExecutionAdapter) -> list[dict[str, Any]]:
        """Run one case according to the W3 valid/invalid accounting rules.

        Deterministic misses are not retried.  `invalid_timing` attempts are
        retried only up to the case cap.  The runner preserves every recorded
        attempt under a unique filename and never rewrites an earlier attempt.
        """
        documents: list[dict[str, Any]] = []

        # Overlap construction is bounded by recorded attempts rather than a
        # required valid count.  Adapters mark non-overlapping timing outcomes
        # as invalid_timing; sufficient-overlap semantics are compared by cells.
        if spec.required_valid_iterations == 0 and spec.max_recorded_attempts is not None:
            for attempt_index in range(1, spec.max_recorded_attempts + 1):
                document = adapter.execute_iteration(case=spec, construct=None, iteration=attempt_index - 1, attempt_index=attempt_index)
                self.writer.write_iteration(spec.case_id, self._iteration_label(None, attempt_index), document)
                documents.append(document)
                if is_valid_iteration(document, spec):
                    break
            return documents

        for construct in spec.constructs or (None,):
            valid_count = 0
            invalid_timing_count = 0
            attempt_index = 0
            while valid_count < spec.required_valid_iterations:
                attempt_index += 1
                document = adapter.execute_iteration(
                    case=spec,
                    construct=construct,
                    iteration=valid_count,
                    attempt_index=attempt_index,
                )
                label = self._iteration_label(construct, attempt_index)
                self.writer.write_iteration(spec.case_id, label, document)
                documents.append(document)
                if is_valid_iteration(document, spec):
                    valid_count += 1
                    continue
                if document.get("attempt_kind") == "invalid_timing":
                    invalid_timing_count += 1
                    if invalid_timing_count > spec.max_invalid_timing_attempts:
                        # Summary accounting will report insufficient valid
                        # iterations.  The raw invalid attempts remain on disk.
                        break
                    continue
                # Deterministic faults and semantic failures are not noise;
                # retrying them would obscure the first failure evidence.
                break
        return documents
