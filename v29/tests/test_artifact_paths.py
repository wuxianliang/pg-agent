#!/usr/bin/env python3
"""Standalone gateless V29 artifact/evidence path checks; no database, provider, pytest, or network I/O."""
from __future__ import annotations

import ast
import hashlib
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.cordis.ports import (  # noqa: E402
    ArtifactPathError,
    ArtifactPathErrorKind,
    load_checked_artifact_bytes,
)

CASES = 0
ARTIFACT_REL = "artifacts/step.sql"
EVIDENCE_REL = "evidence/evidence.jsonl"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def expect_path_error(kind: ArtifactPathErrorKind, fn, label: str) -> ArtifactPathError:
    try:
        fn()
    except ArtifactPathError as exc:
        check(exc.kind is kind, label + " error kind exact")
        return exc
    except Exception as exc:
        raise AssertionError(label + " unexpected exception type: " + type(exc).__name__) from exc
    raise AssertionError(label + " expected ArtifactPathError")


@contextmanager
def disposable_root(label: str):
    with tempfile.TemporaryDirectory(prefix="v29-artifact-path-test-") as temporary:
        temporary_root = Path(temporary).resolve()
        check(not temporary_root.is_relative_to(ROOT), label + " disposable directory outside repository")
        root = temporary_root / label
        root.mkdir()
        yield root


def write_fixture_file(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def check_positive_buffered_bytes(relative_path: str, label: str) -> None:
    payload = ("payload for " + label).encode("utf-8") + b"\nselect 1;\n"
    replacement = b"replacement bytes that must not affect the checked buffer\n"
    with disposable_root("positive-" + label) as root:
        target = root / relative_path
        write_fixture_file(target, payload)
        loaded = load_checked_artifact_bytes(root, relative_path)
        expected_digest = hashlib.sha256(payload).hexdigest()
        check(loaded.relative_path == relative_path, label + " relative path echoed exactly")
        check(loaded.data == payload, label + " loaded bytes exact")
        check(loaded.sha256 == expected_digest, label + " digest over checked bytes")
        check(loaded.size == len(payload), label + " size exact")

        consumed: list[bytes] = []

        def consume_buffer(data: bytes) -> str:
            consumed.append(data)
            return hashlib.sha256(data).hexdigest()

        check(consume_buffer(loaded.data) == expected_digest, label + " consumer uses checked buffer bytes")
        check(consumed[0] is loaded.data, label + " consumer receives the same immutable buffer object")

        replacement_path = root / "replacement-after-load"
        replacement_path.write_bytes(replacement)
        os.replace(replacement_path, target)
        check(target.read_bytes() == replacement, label + " path really replaced after load")
        check(consumed[0] == payload, label + " consumed bytes remain original after path replacement")
        check(hashlib.sha256(consumed[0]).hexdigest() == expected_digest, label + " consumed bytes remain digest-identical")


def check_final_symlink_refused(relative_path: str, label: str) -> None:
    with disposable_root("final-symlink-" + label) as root:
        source = root / ("actual-" + label)
        source.write_bytes(b"symlink target bytes\n")
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(source)
        expect_path_error(
            ArtifactPathErrorKind.SYMLINK_REFUSED,
            lambda: load_checked_artifact_bytes(root, relative_path),
            label + " final path symlink refusal",
        )


def check_parent_symlink_refused(relative_path: str, parent_name: str, label: str) -> None:
    with disposable_root("parent-symlink-" + label) as root:
        real_parent = root / ("real-" + parent_name)
        real_parent.mkdir()
        (real_parent / Path(relative_path).name).write_bytes(b"symlinked parent bytes\n")
        (root / parent_name).symlink_to(real_parent, target_is_directory=True)
        expect_path_error(
            ArtifactPathErrorKind.SYMLINK_REFUSED,
            lambda: load_checked_artifact_bytes(root, relative_path),
            label + " parent directory symlink refusal",
        )


def check_root_symlink_refused() -> None:
    with disposable_root("root-symlink-real") as root:
        write_fixture_file(root / ARTIFACT_REL, b"artifact bytes\n")
        link = root.parent / "root-symlink-link"
        link.symlink_to(root, target_is_directory=True)
        expect_path_error(
            ArtifactPathErrorKind.SYMLINK_REFUSED,
            lambda: load_checked_artifact_bytes(link, ARTIFACT_REL),
            "artifact root symlink refusal",
        )


def check_root_escape_refused() -> None:
    with disposable_root("escape") as root:
        escape_target = (root / "outside.sql").resolve()
        for label, bad_path in (
            ("parent traversal", "../outside.sql"),
            ("nested parent traversal", "nested/../../outside.sql"),
            ("absolute path", str(escape_target)),
        ):
            expect_path_error(
                ArtifactPathErrorKind.ROOT_ESCAPE,
                lambda bad_path=bad_path: load_checked_artifact_bytes(root, bad_path),
                label + " root escape refusal",
            )


def check_runtime_file_replacement_refused(relative_path: str, label: str) -> None:
    original = b"original checked bytes\n"
    replacement = b"replacement bytes injected during read\n"
    with disposable_root("file-replacement-" + label) as root:
        target = root / relative_path
        write_fixture_file(target, original)
        replacement_path = root / ("replacement-" + label)
        replacement_path.write_bytes(replacement)
        calls: list[str] = []

        def replace_during_read() -> None:
            os.replace(replacement_path, target)
            calls.append("replaced")

        expect_path_error(
            ArtifactPathErrorKind.RUNTIME_REPLACEMENT,
            lambda: load_checked_artifact_bytes(root, relative_path, before_final_check=replace_during_read),
            label + " runtime file replacement refusal",
        )
        check(calls == ["replaced"], label + " real filesystem replacement interleaved")
        check(target.read_bytes() == replacement, label + " replacement actually landed")


def check_runtime_in_place_mutation_refused() -> None:
    with disposable_root("in-place-mutation") as root:
        target = root / ARTIFACT_REL
        write_fixture_file(target, b"original artifact bytes\n")

        def mutate_during_read() -> None:
            with open(target, "ab") as handle:
                handle.write(b"mutation")

        expect_path_error(
            ArtifactPathErrorKind.RUNTIME_REPLACEMENT,
            lambda: load_checked_artifact_bytes(root, ARTIFACT_REL, before_final_check=mutate_during_read),
            "runtime in-place mutation refusal",
        )


def check_runtime_parent_replacement_refused() -> None:
    with disposable_root("parent-replacement") as root:
        artifact_dir = root / "artifacts"
        target = artifact_dir / "step.sql"
        write_fixture_file(target, b"original artifact bytes\n")
        hidden_dir = root / "hidden-artifacts"
        hidden_dir.mkdir()
        (hidden_dir / "step.sql").write_bytes(b"replacement artifact bytes\n")
        retired_dir = root / "retired-artifacts"

        def replace_parent_during_read() -> None:
            os.rename(artifact_dir, retired_dir)
            os.rename(hidden_dir, artifact_dir)

        expect_path_error(
            ArtifactPathErrorKind.RUNTIME_REPLACEMENT,
            lambda: load_checked_artifact_bytes(root, ARTIFACT_REL, before_final_check=replace_parent_during_read),
            "runtime parent replacement refusal",
        )


def check_non_regular_and_invalid_paths_refused() -> None:
    with disposable_root("invalid-paths") as root:
        (root / "artifacts").mkdir()
        expect_path_error(
            ArtifactPathErrorKind.NOT_REGULAR_FILE,
            lambda: load_checked_artifact_bytes(root, "artifacts"),
            "directory final path refusal",
        )
        for label, bad_path in (
            ("empty path", ""),
            ("dot component", "artifacts/./step.sql"),
            ("empty component", "artifacts//step.sql"),
        ):
            expect_path_error(
                ArtifactPathErrorKind.INVALID_PATH,
                lambda bad_path=bad_path: load_checked_artifact_bytes(root, bad_path),
                label + " refusal",
            )


def check_static_imports() -> None:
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
    check_positive_buffered_bytes(ARTIFACT_REL, "artifact")
    check_positive_buffered_bytes(EVIDENCE_REL, "evidence")
    check_final_symlink_refused(ARTIFACT_REL, "artifact")
    check_final_symlink_refused(EVIDENCE_REL, "evidence")
    check_parent_symlink_refused(ARTIFACT_REL, "artifacts", "artifact")
    check_parent_symlink_refused(EVIDENCE_REL, "evidence", "evidence")
    check_root_symlink_refused()
    check_root_escape_refused()
    check_runtime_file_replacement_refused(ARTIFACT_REL, "artifact")
    check_runtime_file_replacement_refused(EVIDENCE_REL, "evidence")
    check_runtime_in_place_mutation_refused()
    check_runtime_parent_replacement_refused()
    check_non_regular_and_invalid_paths_refused()
    check_static_imports()


def main() -> int:
    run_checks()
    print(f"[passed] v29 artifact path checks; cases={CASES}; gateless=true; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
