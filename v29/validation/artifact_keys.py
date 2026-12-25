"""Offline recomputation helpers for foundation-v2 non-file artifact keys.

These helpers perform local byte parsing and SHA-256 recomputation only.  They
never treat an artifact key containing ``#`` as an ordinary filesystem path.
"""
from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

SECTION10_KEY = "docs/reviews/v29-g1-conformance.md#section10-schema-text"
EMBEDDED_STEP5_KEY = "v29/migrations.py#0005_runtime_projection"
SCOPE_MATRIX_KEY = "docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md#canonical-section"
STEP5_NAME = "0005_runtime_projection"

_SECTION10_BEGIN_RE = re.compile(
    rb"<!-- BEGIN AUTHORITATIVE SECTION 10 SCHEMA TEXT exact-bytes sha256=([0-9a-f]{64}) -->"
)
_SECTION10_END = b"<!-- END AUTHORITATIVE SECTION 10 SCHEMA TEXT -->"
_SCOPE_DIGEST_RE = re.compile(rb"^scope_matrix_canonical_sha256: `([0-9a-f]{64})`\s*$", re.MULTILINE)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class ArtifactKeyFailure:
    case: str
    message: str
    code: str = "digest_mismatch"


@dataclass(frozen=True)
class EmbeddedStepAssessment:
    ok: bool
    digest: str | None
    file_digest: str | None
    registry_digest: str | None
    expected_digest: str | None
    failures: tuple[ArtifactKeyFailure, ...]


@dataclass(frozen=True)
class DelimitedSectionAssessment:
    ok: bool
    digest: str | None
    file_digest: str | None
    marker_digest: str | None
    failures: tuple[ArtifactKeyFailure, ...]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def safe_repo_file(root: Path, relative_path: str) -> tuple[Path | None, ArtifactKeyFailure | None]:
    if not relative_path or relative_path.startswith("/") or "\x00" in relative_path:
        return None, ArtifactKeyFailure("unsafe_path", "artifact path is empty, absolute, or NUL-containing", "non_file_key_read_as_file")
    parts = Path(relative_path).parts
    if any(part in {"", ".", ".."} for part in parts):
        return None, ArtifactKeyFailure("unsafe_path", "artifact path contains an empty, current, or parent component", "non_file_key_read_as_file")
    root_real = root.resolve()
    candidate = root_real.joinpath(*parts)
    current = root_real
    for part in parts:
        current = current / part
        if current.is_symlink():
            return None, ArtifactKeyFailure("symlink_path", "artifact path contains a symlink component", "non_file_key_read_as_file")
    try:
        real = candidate.resolve(strict=True)
        real.relative_to(root_real)
    except (FileNotFoundError, RuntimeError, ValueError):
        return None, ArtifactKeyFailure("missing_file", "artifact file is missing or escapes the repository", "missing_digest_reference")
    if not real.is_file():
        return None, ArtifactKeyFailure("not_regular_file", "artifact path is not a regular file", "missing_digest_reference")
    return real, None


def read_repo_bytes(root: Path, relative_path: str) -> tuple[bytes | None, ArtifactKeyFailure | None]:
    path, failure = safe_repo_file(root, relative_path)
    if failure is not None:
        return None, failure
    try:
        return path.read_bytes(), None
    except OSError:
        return None, ArtifactKeyFailure("unreadable_file", "artifact file is unreadable", "missing_digest_reference")


def split_non_file_key(artifact_key: str) -> tuple[str, str] | None:
    if artifact_key.count("#") != 1:
        return None
    path, fragment = artifact_key.split("#", 1)
    if not path or not fragment:
        return None
    return path, fragment


def non_file_key_read_as_file(key_type: str, artifact_key: str, path: object) -> bool:
    if key_type not in {"embedded_step", "delimited_section", "logical_document", "git_object"}:
        return False
    return type(path) is str and (path == artifact_key or "#" in path)


def extract_embedded_step_bytes(source_text: str, step_name: str = STEP5_NAME) -> tuple[bytes | None, tuple[ArtifactKeyFailure, ...]]:
    sections: dict[str, str] = {}
    current: str | None = None
    buffer: list[str] = []
    failures: list[ArtifactKeyFailure] = []
    begin_prefix = "-- v29-migration-step: "
    end_prefix = "-- v29-migration-step-end: "
    for line in source_text.splitlines(keepends=True):
        if line.startswith(begin_prefix):
            if current is not None:
                failures.append(ArtifactKeyFailure("nested_step_marker", "nested embedded-step marker"))
            current = line.split(":", 1)[1].strip()
            if not current or current in sections:
                failures.append(ArtifactKeyFailure("duplicate_step_marker", "duplicate or empty embedded-step marker", "missing_digest_reference"))
            buffer = []
            continue
        if line.startswith(end_prefix):
            end_name = line.split(":", 1)[1].strip()
            if current is None or end_name != current:
                failures.append(ArtifactKeyFailure("mismatched_step_marker", "mismatched embedded-step end marker", "missing_digest_reference"))
                current = None
                buffer = []
                continue
            interior = "".join(buffer)
            if not interior.endswith("\n") or interior.endswith("\n\n"):
                failures.append(ArtifactKeyFailure("bad_step_trailing_newline", "embedded step lacks exactly one trailing newline"))
            if "BEGIN;" in interior or "COMMIT;" in interior:
                failures.append(ArtifactKeyFailure("step_owns_transaction", "embedded step owns BEGIN/COMMIT"))
            sections[current] = interior
            current = None
            buffer = []
            continue
        if current is not None:
            buffer.append(line)
    if current is not None:
        failures.append(ArtifactKeyFailure("unterminated_step_marker", "unterminated embedded-step marker", "missing_digest_reference"))
    if len(sections) != 1 or step_name not in sections:
        failures.append(ArtifactKeyFailure("registry_step_missing", "embedded step key is missing or ambiguous", "missing_digest_reference"))
        return None, tuple(failures)
    if failures:
        return None, tuple(failures)
    return sections[step_name].encode("utf-8"), ()


def extract_python_string_assignment(source_text: str, variable_name: str) -> tuple[str | None, ArtifactKeyFailure | None]:
    try:
        tree = ast.parse(source_text, filename="v29/migrations.py")
    except SyntaxError:
        return None, ArtifactKeyFailure("source_not_python", "migration source cannot be parsed as Python", "missing_digest_reference")
    matches: list[str] = []
    for node in tree.body:
        value = None
        target_hit = False
        if isinstance(node, ast.Assign):
            target_hit = any(isinstance(target, ast.Name) and target.id == variable_name for target in node.targets)
            value = node.value
        elif isinstance(node, ast.AnnAssign):
            target_hit = isinstance(node.target, ast.Name) and node.target.id == variable_name
            value = node.value
        if target_hit and isinstance(value, ast.Constant) and type(value.value) is str:
            matches.append(value.value)
    if len(matches) != 1:
        return None, ArtifactKeyFailure("step_constant_missing", "embedded step constant is missing or ambiguous", "missing_digest_reference")
    return matches[0], None


def assess_embedded_step(
    source_bytes: bytes,
    *,
    expected_pin: str | None,
    registry_present: bool,
    registry_digest: str | None,
    registry_buffer: bytes | None,
    supplied_artifact_digest: str | None = None,
) -> EmbeddedStepAssessment:
    failures: list[ArtifactKeyFailure] = []
    file_digest = sha256_bytes(source_bytes)
    try:
        source_text = source_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return EmbeddedStepAssessment(False, None, file_digest, registry_digest, expected_pin, (ArtifactKeyFailure("source_not_utf8", "migration source is not UTF-8"),))
    step_source, constant_failure = extract_python_string_assignment(source_text, "STEP5_SQL")
    if constant_failure is not None:
        failures.append(constant_failure)
        step_bytes = None
    else:
        step_bytes, extraction_failures = extract_embedded_step_bytes(step_source or "")
        failures.extend(extraction_failures)
    digest = sha256_bytes(step_bytes) if step_bytes is not None else None
    if expected_pin is None or _SHA256_RE.fullmatch(expected_pin) is None:
        failures.append(ArtifactKeyFailure("signed_pin_missing_or_malformed", "signed G1 executable pin is missing or malformed", "missing_digest_reference"))
    elif digest is not None and digest != expected_pin:
        failures.append(ArtifactKeyFailure("digest_mismatch", "embedded step digest differs from the signed G1 executable pin"))
    if not registry_present or registry_digest is None:
        failures.append(ArtifactKeyFailure("registry_step_missing", "registry step is missing", "missing_digest_reference"))
    elif _SHA256_RE.fullmatch(registry_digest) is None:
        failures.append(ArtifactKeyFailure("registry_step_replaced", "registry step digest is malformed"))
    elif digest is not None and registry_digest != digest:
        failures.append(ArtifactKeyFailure("registry_step_replaced", "registry step digest differs from independently extracted embedded bytes"))
    if registry_buffer is not None and step_bytes is not None and registry_buffer != step_bytes:
        failures.append(ArtifactKeyFailure("registry_step_replaced", "registry step bytes differ from independently extracted embedded bytes"))
    if supplied_artifact_digest is not None:
        if _SHA256_RE.fullmatch(supplied_artifact_digest) is None:
            failures.append(ArtifactKeyFailure("malformed_digest", "supplied embedded-step artifact digest is uppercase, non-hex, or otherwise malformed"))
        elif digest is not None and supplied_artifact_digest != digest:
            case = "ordinary_file_sha256_substituted" if supplied_artifact_digest == file_digest else "digest_mismatch"
            message = "ordinary whole-file sha256 substituted for embedded-step digest" if case == "ordinary_file_sha256_substituted" else "supplied embedded-step artifact digest mismatch"
            failures.append(ArtifactKeyFailure(case, message))
    return EmbeddedStepAssessment(not failures, digest, file_digest, registry_digest, expected_pin, tuple(failures))


def assess_embedded_step_key(root: Path, supplied_artifact_digest: str | None = None) -> EmbeddedStepAssessment:
    source_bytes, failure = read_repo_bytes(root, "v29/migrations.py")
    if failure is not None:
        return EmbeddedStepAssessment(False, None, None, None, None, (failure,))
    try:
        from v29 import migrations

        requested_source = (root.resolve() / "v29/migrations.py").resolve()
        imported_source = Path(migrations.__file__).resolve()
        if imported_source != requested_source:
            return EmbeddedStepAssessment(
                False,
                None,
                sha256_bytes(source_bytes),
                None,
                None,
                (ArtifactKeyFailure("registry_root_mismatch", "imported migration registry is not bound to the requested root", "unrecomputable_input"),),
            )
        registry = migrations._load_step_registry(profile="g1")
        registry_step = registry.steps.get(5)
        expected_pin = migrations.G1_EXECUTABLE_SHA256_BY_VERSION.get(5)
        registry_present = registry_step is not None
        registry_digest = registry_step.digest if registry_step is not None else None
        registry_buffer = registry_step.buffer.encode("utf-8") if registry_step is not None else None
    except Exception:
        expected_pin = None
        registry_present = False
        registry_digest = None
        registry_buffer = None
    return assess_embedded_step(
        source_bytes,
        expected_pin=expected_pin,
        registry_present=registry_present,
        registry_digest=registry_digest,
        registry_buffer=registry_buffer,
        supplied_artifact_digest=supplied_artifact_digest,
    )


def extract_section10_schema_text_with_marker(data: bytes) -> tuple[bytes | None, str | None, str | None, tuple[ArtifactKeyFailure, ...]]:
    lines = data.splitlines(keepends=True)
    begin_matches: list[tuple[int, bytes]] = []
    end_indexes: list[int] = []
    for index, line in enumerate(lines):
        marker_line = line.rstrip(b"\r\n")
        begin_match = _SECTION10_BEGIN_RE.fullmatch(marker_line)
        if begin_match is not None:
            begin_matches.append((index, begin_match.group(1)))
        if marker_line == _SECTION10_END:
            end_indexes.append(index)
    if not begin_matches:
        return None, None, None, (ArtifactKeyFailure("begin_marker_missing", "section10 begin marker is missing", "missing_digest_reference"),)
    if not end_indexes:
        return None, None, None, (ArtifactKeyFailure("end_marker_missing", "section10 end marker is missing", "missing_digest_reference"),)
    if len(begin_matches) != 1 or len(end_indexes) != 1:
        return None, None, None, (ArtifactKeyFailure("duplicate_markers", "section10 markers are ambiguous or duplicated", "missing_digest_reference"),)
    begin_index, marker_digest_bytes = begin_matches[0]
    end_index = end_indexes[0]
    if end_index <= begin_index:
        return None, None, None, (ArtifactKeyFailure("end_marker_precedes_begin", "section10 end marker precedes begin marker", "missing_digest_reference"),)
    body = b"".join(lines[begin_index + 1:end_index])
    if not body.strip():
        return None, None, None, (ArtifactKeyFailure("empty_body", "section10 body is empty", "missing_digest_reference"),)
    digest = sha256_bytes(body)
    marker_digest = marker_digest_bytes.decode("ascii")
    failures: list[ArtifactKeyFailure] = []
    if digest != marker_digest:
        failures.append(ArtifactKeyFailure("marker_digest_mismatch", "section10 body digest differs from BEGIN marker digest"))
    return body, digest, marker_digest, tuple(failures)


def extract_scope_matrix_canonical_section(data: bytes) -> tuple[bytes | None, str | None, str | None, tuple[ArtifactKeyFailure, ...]]:
    lines = data.splitlines(keepends=True)
    begin_indexes = [index for index, line in enumerate(lines) if line == b"```markdown\n"]
    end_indexes = [index for index, line in enumerate(lines) if line == b"```\n"]
    if not begin_indexes:
        return None, None, None, (ArtifactKeyFailure("begin_marker_missing", "scope-matrix markdown fence is missing", "missing_digest_reference"),)
    if not end_indexes:
        return None, None, None, (ArtifactKeyFailure("end_marker_missing", "scope-matrix closing fence is missing", "missing_digest_reference"),)
    if len(begin_indexes) != 1 or len(end_indexes) != 1:
        return None, None, None, (ArtifactKeyFailure("duplicate_markers", "scope-matrix fences are ambiguous or duplicated", "missing_digest_reference"),)
    begin_index = begin_indexes[0]
    end_index = end_indexes[0]
    if end_index <= begin_index:
        return None, None, None, (ArtifactKeyFailure("end_marker_precedes_begin", "scope-matrix closing fence precedes opening fence", "missing_digest_reference"),)
    body = b"".join(lines[begin_index + 1:end_index])
    if not body.strip():
        return None, None, None, (ArtifactKeyFailure("empty_body", "scope-matrix canonical section is empty", "missing_digest_reference"),)
    digest = sha256_bytes(body)
    marker_match = _SCOPE_DIGEST_RE.search(data)
    marker_digest = marker_match.group(1).decode("ascii") if marker_match else None
    failures: list[ArtifactKeyFailure] = []
    if marker_digest is None:
        failures.append(ArtifactKeyFailure("marker_digest_missing", "scope-matrix declared canonical digest is missing", "missing_digest_reference"))
    elif digest != marker_digest:
        failures.append(ArtifactKeyFailure("marker_digest_mismatch", "scope-matrix canonical section digest differs from declared digest"))
    return body, digest, marker_digest, tuple(failures)


def assess_delimited_section_bytes(
    artifact_key: str,
    data: bytes,
    supplied_artifact_digest: str | None = None,
) -> DelimitedSectionAssessment:
    file_digest = sha256_bytes(data)
    if artifact_key == SECTION10_KEY:
        _body, digest, marker_digest, failures = extract_section10_schema_text_with_marker(data)
    elif artifact_key == SCOPE_MATRIX_KEY:
        _body, digest, marker_digest, failures = extract_scope_matrix_canonical_section(data)
    else:
        return DelimitedSectionAssessment(False, None, file_digest, None, (ArtifactKeyFailure("unrecognized_delimited_key", "no local recomputation rule for delimited-section key", "unrecomputable_input"),))
    failure_list = list(failures)
    if supplied_artifact_digest is not None and digest is not None:
        if _SHA256_RE.fullmatch(supplied_artifact_digest) is None:
            failure_list.append(ArtifactKeyFailure("malformed_digest", "supplied delimited-section artifact digest is uppercase, non-hex, or otherwise malformed"))
        elif supplied_artifact_digest != digest:
            case = "whole_file_digest_substituted" if supplied_artifact_digest == file_digest else "digest_mismatch"
            message = "whole-file digest substituted for delimited-section digest" if case == "whole_file_digest_substituted" else "supplied delimited-section artifact digest mismatch"
            failure_list.append(ArtifactKeyFailure(case, message))
    return DelimitedSectionAssessment(not failure_list, digest, file_digest, marker_digest, tuple(failure_list))


def assess_delimited_section_key(root: Path, artifact_key: str, relative_path: str, supplied_artifact_digest: str | None = None) -> DelimitedSectionAssessment:
    if non_file_key_read_as_file("delimited_section", artifact_key, relative_path):
        return DelimitedSectionAssessment(False, None, None, None, (ArtifactKeyFailure("key_read_as_file", "non-file artifact key was supplied as an ordinary file path", "non_file_key_read_as_file"),))
    data, failure = read_repo_bytes(root, relative_path)
    if failure is not None:
        return DelimitedSectionAssessment(False, None, None, None, (failure,))
    return assess_delimited_section_bytes(artifact_key, data, supplied_artifact_digest)
