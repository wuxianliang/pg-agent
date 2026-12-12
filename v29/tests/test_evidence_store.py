#!/usr/bin/env python3
"""Standalone V29 G1S-02 EvidenceStore port checks; no database, provider, pytest, or network I/O."""
from __future__ import annotations

import ast
import hashlib
import os
import stat
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import fields, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.cordis.ports import (  # noqa: E402
    EVIDENCE_FILE_NAME,
    EvidenceError,
    EvidenceRecord,
    EvidenceStoreError,
    LocalEvidenceStore,
)

CASES = 0


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def expect_evidence_error(kind: EvidenceError, fn, label: str) -> EvidenceStoreError:
    try:
        fn()
    except EvidenceStoreError as exc:
        check(exc.kind is kind, label + " error kind exact")
        return exc
    except Exception as exc:
        raise AssertionError(label + " unexpected exception type: " + type(exc).__name__) from exc
    raise AssertionError(label + " expected EvidenceStoreError")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sample_record(suffix: str = "alpha") -> EvidenceRecord:
    return EvidenceRecord(
        execution_id="exec-" + suffix,
        attempt=1,
        idempotency_key="idem-" + suffix,
        original_fence="fence-original-" + suffix,
        current_fence="fence-current-" + suffix,
        ticket_digest=sha256_text("ticket-" + suffix),
        boundary_id="boundary-" + suffix,
        observation="responded_ok",
        response_digest=sha256_text("response-" + suffix),
        wire_sha256=sha256_text("wire-" + suffix),
        monotonic_ms=10,
        ledger_time_lower_bound_ms=9,
        ledger_time_upper_bound_ms=11,
        exit_code=0,
        signal=None,
        timed_out=False,
        stderr_truncated=False,
        cleanup_status="clean",
        manual_debt=False,
        residual_debt=None,
        artifact_digest=sha256_text("artifact-" + suffix),
        runtime_digest=sha256_text("runtime-" + suffix),
    )


@contextmanager
def disposable_evidence_directory(label: str):
    with tempfile.TemporaryDirectory(prefix="v29-evidence-store-test-") as temporary:
        temporary_root = Path(temporary).resolve()
        check(not temporary_root.is_relative_to(ROOT), label + " disposable directory outside repository")
        yield temporary_root / label


def write_all_to_fd(descriptor: int, data: bytes) -> None:
    written = 0
    while written < len(data):
        count = os.write(descriptor, data[written:])
        if count == 0:
            raise OSError("test write made no progress")
        written += count
    os.fsync(descriptor)


def replace_file_bytes(path: Path, data: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_TRUNC)
    try:
        write_all_to_fd(descriptor, data)
    finally:
        os.close(descriptor)


def check_positive_roundtrip_and_receipts() -> None:
    with disposable_evidence_directory("positive") as directory:
        store = LocalEvidenceStore.create(directory)
        first = sample_record("alpha")
        second = sample_record("beta")
        first_receipt = store.append(first)
        second_receipt = store.append(second)
        first_line = first.canonical_bytes() + b"\n"
        second_line = second.canonical_bytes() + b"\n"

        check(first_receipt.offset == 0, "first receipt offset zero")
        check(first_receipt.len == len(first_line), "first receipt length includes terminal LF")
        check(first_receipt.sha256 == hashlib.sha256(first_line).hexdigest(), "first receipt digest over canonical line including LF")
        check(second_receipt.offset == len(first_line), "second receipt offset exact")
        check(second_receipt.len == len(second_line), "second receipt length exact")
        check(second_receipt.sha256 == hashlib.sha256(second_line).hexdigest(), "second receipt digest exact")
        check(store.path().read_bytes() == first_line + second_line, "JSONL bytes exact canonical append order")
        check([path.name for path in store.directory().iterdir()] == [EVIDENCE_FILE_NAME], "evidence store persists no digest sidecar")
        check(store.read_all() == [first, second], "read_all roundtrip exact")
        store.verify_integrity()
        store.verify_integrity([first_receipt.sha256, second_receipt.sha256])

        reopened = LocalEvidenceStore.open_existing(directory)
        check(reopened.read_all() == [first, second], "open_existing read_all roundtrip exact")
        reopened.verify_integrity([first_receipt.sha256, second_receipt.sha256])


def check_append_rejects_malformed_input_without_write() -> None:
    with disposable_evidence_directory("bad-input") as directory:
        store = LocalEvidenceStore.create(directory)
        malformed = replace(sample_record("bad-input"), attempt=True)
        expect_evidence_error(
            EvidenceError.MALFORMED_RECORD,
            lambda: store.append(malformed),
            "malformed append input",
        )
        check(os.stat(store.path()).st_size == 0, "malformed append input writes zero bytes")


def check_exact_modes() -> None:
    with disposable_evidence_directory("modes") as directory:
        store = LocalEvidenceStore.create(directory)
        directory_mode = stat.S_IMODE(os.stat(store.directory()).st_mode)
        file_mode = stat.S_IMODE(os.stat(store.path()).st_mode)
        check(directory_mode == 0o700, "evidence parent directory exact mode 0700")
        check(file_mode == 0o600, "evidence file exact mode 0600")


def check_o_excl_conflict() -> None:
    with disposable_evidence_directory("exclusive") as directory:
        LocalEvidenceStore.create(directory)
        expect_evidence_error(
            EvidenceError.CREATE_FAILED,
            lambda: LocalEvidenceStore.create(directory),
            "initial O_EXCL create conflict",
        )


def check_append_only_truncation_detection() -> None:
    with disposable_evidence_directory("append-only") as directory:
        store = LocalEvidenceStore.create(directory)
        record = sample_record("truncate")
        store.append(record)
        store.append(record)
        original_size = os.stat(store.path()).st_size
        os.truncate(store.path(), original_size // 2)
        expect_evidence_error(EvidenceError.APPEND_ONLY_VIOLATION, store.verify_integrity, "truncated append-only verify")
        expect_evidence_error(EvidenceError.APPEND_ONLY_VIOLATION, store.read_all, "truncated append-only read")
        expect_evidence_error(
            EvidenceError.APPEND_ONLY_VIOLATION,
            lambda: store.append(record),
            "truncated append-only subsequent append refused",
        )

    with disposable_evidence_directory("append-only-reopen") as directory:
        store = LocalEvidenceStore.create(directory)
        record = sample_record("reopen-truncate")
        store.append(record)
        store.append(record)
        reopened = LocalEvidenceStore.open_existing(directory)
        original_size = os.stat(store.path()).st_size
        os.truncate(store.path(), original_size // 2)
        expect_evidence_error(
            EvidenceError.APPEND_ONLY_VIOLATION,
            reopened.verify_integrity,
            "reopened truncated append-only verify",
        )


def check_partial_append_detection() -> None:
    with disposable_evidence_directory("partial") as directory:
        store = LocalEvidenceStore.create(directory)
        record = sample_record("partial")
        line = record.canonical_bytes() + b"\n"
        partial = line[: max(1, len(line) // 2)]
        descriptor = os.open(store.path(), os.O_WRONLY | os.O_APPEND)
        try:
            write_all_to_fd(descriptor, partial)
        finally:
            os.close(descriptor)
        expect_evidence_error(EvidenceError.PARTIAL_APPEND, store.verify_integrity, "partial append verify")
        expect_evidence_error(EvidenceError.PARTIAL_APPEND, store.read_all, "partial append read")
        expect_evidence_error(EvidenceError.PARTIAL_APPEND, lambda: store.append(record), "partial append subsequent append refused")


def check_unreadable_jsonl_detection() -> None:
    with disposable_evidence_directory("unreadable") as directory:
        store = LocalEvidenceStore.create(directory)
        record = sample_record("unreadable")
        store.append(record)
        os.chmod(store.path(), 0)
        expect_evidence_error(EvidenceError.READ_FAILED, store.verify_integrity, "unreadable JSONL verify")
        expect_evidence_error(EvidenceError.READ_FAILED, store.read_all, "unreadable JSONL read")
        expect_evidence_error(EvidenceError.READ_FAILED, lambda: store.append(record), "unreadable JSONL append refused")


def check_malformed_and_noncanonical_records() -> None:
    with disposable_evidence_directory("extra-key") as directory:
        store = LocalEvidenceStore.create(directory)
        record = sample_record("extra")
        mutated = record.canonical_value()
        mutated["unexpected"] = None
        replace_file_bytes(store.path(), canonical_json_bytes(mutated) + b"\n")
        expect_evidence_error(EvidenceError.MALFORMED_RECORD, store.verify_integrity, "extra record key verify")
        expect_evidence_error(EvidenceError.MALFORMED_RECORD, store.read_all, "extra record key read")

    with disposable_evidence_directory("noncanonical") as directory:
        store = LocalEvidenceStore.create(directory)
        record = sample_record("noncanonical")
        canonical_line = record.canonical_bytes()
        noncanonical = canonical_line.replace(b'"attempt":1', b'"attempt": 1', 1) + b"\n"
        check(noncanonical != canonical_line + b"\n", "noncanonical fixture bytes differ")
        replace_file_bytes(store.path(), noncanonical)
        expect_evidence_error(EvidenceError.MALFORMED_RECORD, store.verify_integrity, "noncanonical record verify")
        expect_evidence_error(EvidenceError.MALFORMED_RECORD, store.read_all, "noncanonical record read")

    with disposable_evidence_directory("wrong-schema") as directory:
        store = LocalEvidenceStore.create(directory)
        record = sample_record("schema")
        mutated = record.canonical_value()
        mutated["schema_version"] = "v25-evidence-record-v1"
        replace_file_bytes(store.path(), canonical_json_bytes(mutated) + b"\n")
        expect_evidence_error(EvidenceError.MALFORMED_RECORD, store.verify_integrity, "wrong schema version verify")


def check_digest_mismatch_detection() -> None:
    with disposable_evidence_directory("digest-mismatch") as directory:
        store = LocalEvidenceStore.create(directory)
        record = sample_record("alpha")
        receipt = store.append(record)
        original = store.path().read_bytes()
        mutated = original.replace(b'"execution_id":"exec-alpha"', b'"execution_id":"exec-bravo"', 1)
        check(mutated != original, "digest fixture changes one valid record byte")
        check(len(mutated) == len(original), "digest fixture preserves length to isolate digest validation")
        replace_file_bytes(store.path(), mutated)

        store.verify_integrity()
        expect_evidence_error(
            EvidenceError.DIGEST_MISMATCH,
            lambda: store.verify_integrity([receipt.sha256]),
            "caller-supplied line digest mismatch",
        )
        expect_evidence_error(
            EvidenceError.DIGEST_MISMATCH,
            lambda: store.verify_integrity([]),
            "caller-supplied digest count mismatch",
        )


def check_permission_drift_detection() -> None:
    with disposable_evidence_directory("permission-drift") as directory:
        store = LocalEvidenceStore.create(directory)
        os.chmod(store.path(), 0o640)
        expect_evidence_error(EvidenceError.PERMISSION_FAILURE, store.verify_integrity, "file permission drift verify")
        os.chmod(store.path(), 0o600)
        store.verify_integrity()
        os.chmod(store.directory(), 0o755)
        expect_evidence_error(EvidenceError.PERMISSION_FAILURE, store.verify_integrity, "directory permission drift verify")
        os.chmod(store.directory(), 0o700)
        store.verify_integrity()


def check_closed_record_shape_and_static_imports() -> None:
    expected_fields = {
        "execution_id",
        "attempt",
        "idempotency_key",
        "original_fence",
        "current_fence",
        "ticket_digest",
        "boundary_id",
        "observation",
        "response_digest",
        "wire_sha256",
        "monotonic_ms",
        "ledger_time_lower_bound_ms",
        "ledger_time_upper_bound_ms",
        "exit_code",
        "signal",
        "timed_out",
        "stderr_truncated",
        "cleanup_status",
        "manual_debt",
        "residual_debt",
        "artifact_digest",
        "runtime_digest",
    }
    actual_fields = {field.name for field in fields(EvidenceRecord)}
    check(actual_fields == expected_fields, "EvidenceRecord inherited metadata/digests-only field set exact")
    forbidden_fragments = ("secret", "prompt", "provider", "authorization", "credential", "token", "content")
    check(
        not any(fragment in name for name in actual_fields for fragment in forbidden_fragments),
        "EvidenceRecord exposes no secret/prompt/provider-content API fields",
    )

    forbidden_imports = {
        "psycopg",
        "psycopg2",
        "pgembed",
        "duckdb",
        "sqlite3",
        "socket",
        "urllib",
        "requests",
        "httpx",
        "aiohttp",
        "subprocess",
        "openai",
        "anthropic",
        "litellm",
    }
    tree = ast.parse((ROOT / "v29/cordis/ports.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    check(not (imported & forbidden_imports), "v29/cordis/ports.py no database/network/process/provider imports")


def run_checks() -> None:
    check_positive_roundtrip_and_receipts()
    check_append_rejects_malformed_input_without_write()
    check_exact_modes()
    check_o_excl_conflict()
    check_append_only_truncation_detection()
    check_partial_append_detection()
    check_unreadable_jsonl_detection()
    check_malformed_and_noncanonical_records()
    check_digest_mismatch_detection()
    check_permission_drift_detection()
    check_closed_record_shape_and_static_imports()


def main() -> int:
    run_checks()
    print(f"[passed] v29 evidence store checks; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
