"""Read-only Lane A fault-catalog discovery and digest validation for W3.

WI1 does not execute Lane A artifacts and does not run Lane A generators.  When
`fault-catalog.json` is present, Lane C independently validates its machine
schema marker, artifact digest formula, required entry metadata, file sizes, and
SHA-256 byte bindings.  Validation is evidence input only; it is not a pass for
any execution cell.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any

from .evidence import AUTHORIZATION_BOUNDARY, sha256_file
from .matrix import ABI_VERSION

CATALOG_FILENAMES = ("fault-catalog.json", "fault_catalog.json", "catalog.json")
EXPECTED_CATALOG_SCHEMA = "w3-fault-catalog-v1"
EXPECTED_EXPORT_SHAPE = "step: func(input: list<u8>) -> list<u8>"
MAX_CANDIDATES = 32

REQUIRED_ARTIFACT_FIELDS = (
    "abi_version",
    "artifact_digest",
    "build_commands",
    "bytes",
    "component_sha256",
    "export_shape",
    "exports",
    "imports",
    "path",
    "source_digests",
    "spike_only",
    "tool_versions",
)


@dataclass(frozen=True)
class CatalogDiscovery:
    status: str
    injectors_dir: str
    path: str | None
    sha256: str | None
    candidates: list[str]
    schema_marker: str | None
    entry_count: int | None
    artifact_validations: dict[str, Any]
    error: str | None
    missing_reason: str | None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _discovery(
    *,
    status: str,
    injectors_dir: Path,
    path: Path | None,
    candidates: list[Path],
    schema_marker: str | None = None,
    entry_count: int | None = None,
    artifact_validations: dict[str, Any] | None = None,
    error: str | None = None,
    missing_reason: str | None = None,
) -> CatalogDiscovery:
    return CatalogDiscovery(
        status=status,
        injectors_dir=str(injectors_dir),
        path=str(path) if path is not None else None,
        sha256=sha256_file(path) if path is not None and path.is_file() else None,
        candidates=[str(candidate) for candidate in candidates],
        schema_marker=schema_marker,
        entry_count=entry_count,
        artifact_validations=artifact_validations or {},
        error=error,
        missing_reason=missing_reason,
    )


def _resolve_catalog_path(repo_root: Path, value: object) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        path = repo_root / path
    try:
        resolved = path.resolve()
        resolved.relative_to(repo_root.resolve())
    except (OSError, ValueError):
        return None
    return resolved


def validate_catalog_document(raw: Any, *, repo_root: Path) -> tuple[list[str], dict[str, Any], int | None, str | None]:
    """Return (problems, artifact_validations, entry_count, schema_marker)."""
    problems: list[str] = []
    validations: dict[str, Any] = {}
    if not isinstance(raw, dict):
        return ["catalog JSON is not an object"], validations, None, None

    schema_marker_raw = raw.get("schema_version", raw.get("schema"))
    schema_marker = str(schema_marker_raw) if schema_marker_raw is not None else None
    if schema_marker != EXPECTED_CATALOG_SCHEMA:
        problems.append(f"schema_version is {schema_marker!r}, expected {EXPECTED_CATALOG_SCHEMA!r}")
    if raw.get("abi_version") != ABI_VERSION:
        problems.append(f"catalog abi_version is {raw.get('abi_version')!r}, expected {ABI_VERSION!r}")
    if raw.get("authorization_boundary") != AUTHORIZATION_BOUNDARY:
        problems.append("catalog authorization_boundary is not spike_only_not_production")
    formula = raw.get("artifact_digest_formula")
    if not isinstance(formula, dict) or formula.get("algorithm") != "sha256" or formula.get("artifact_digest_equals_component_sha256") is not True:
        problems.append("artifact_digest_formula does not bind artifact_digest to sha256(component bytes)")
    if raw.get("export_shape") != EXPECTED_EXPORT_SHAPE:
        problems.append("catalog export_shape does not match the frozen step(list<u8>)->list<u8> surface")

    artifacts = raw.get("artifacts")
    if not isinstance(artifacts, dict) or not artifacts:
        problems.append("catalog artifacts is absent, empty, or not an object")
        return problems, validations, None, schema_marker

    for artifact_name in sorted(artifacts):
        row = artifacts[artifact_name]
        row_problems: list[str] = []
        facts: dict[str, Any] = {"path": None, "file_present": False, "digest_match": False, "bytes_match": False}
        if not isinstance(row, dict):
            row_problems.append("artifact row is not an object")
            validations[artifact_name] = {"valid": False, "problems": row_problems, **facts}
            continue
        missing_fields = [field for field in REQUIRED_ARTIFACT_FIELDS if field not in row]
        if missing_fields:
            row_problems.append("missing required field(s): " + ", ".join(missing_fields))
        if row.get("abi_version") != ABI_VERSION:
            row_problems.append("artifact abi_version mismatch")
        if row.get("spike_only") is not True:
            row_problems.append("artifact spike_only is not true")
        if row.get("export_shape") != EXPECTED_EXPORT_SHAPE:
            row_problems.append("artifact export_shape mismatch")
        artifact_digest = row.get("artifact_digest")
        component_sha256 = row.get("component_sha256")
        if not isinstance(artifact_digest, str) or len(artifact_digest) != 64:
            row_problems.append("artifact_digest is not a 64-hex digest string")
        if not isinstance(component_sha256, str) or len(component_sha256) != 64:
            row_problems.append("component_sha256 is not a 64-hex digest string")
        if artifact_digest != component_sha256:
            row_problems.append("artifact_digest != component_sha256 despite frozen sha256 formula")

        path = _resolve_catalog_path(repo_root, row.get("path"))
        facts["path"] = str(path) if path is not None else row.get("path")
        if path is None:
            row_problems.append("artifact path is missing, absolute outside the repo, or otherwise unsafe")
        elif not path.is_file():
            row_problems.append("artifact component file is absent")
        else:
            facts["file_present"] = True
            actual_digest = sha256_file(path)
            actual_bytes = path.stat().st_size
            facts["actual_sha256"] = actual_digest
            facts["actual_bytes"] = actual_bytes
            facts["digest_match"] = actual_digest == artifact_digest == component_sha256
            facts["bytes_match"] = actual_bytes == row.get("bytes")
            if not facts["digest_match"]:
                row_problems.append("component file sha256 does not match artifact/component digest")
            if not facts["bytes_match"]:
                row_problems.append("component file byte length does not match catalog bytes")
        validations[artifact_name] = {"valid": not row_problems, "problems": row_problems, **facts}
        problems.extend(f"artifact {artifact_name}: {problem}" for problem in row_problems)
    return problems, validations, len(artifacts), schema_marker


def discover_fault_catalog(w3_dir: Path) -> CatalogDiscovery:
    repo_root = w3_dir.parents[1]
    injectors_dir = w3_dir / "injectors"
    if not injectors_dir.is_dir():
        return _discovery(
            status="missing",
            injectors_dir=injectors_dir,
            path=None,
            candidates=[],
            missing_reason="Lane A injectors directory is absent",
        )

    direct = [injectors_dir / name for name in CATALOG_FILENAMES if (injectors_dir / name).is_file()]
    try:
        recursive = sorted(path for path in injectors_dir.rglob("*.json") if path.is_file())[:MAX_CANDIDATES]
    except OSError as exc:
        return _discovery(
            status="unreadable",
            injectors_dir=injectors_dir,
            path=None,
            candidates=[],
            error=f"cannot list Lane A JSON candidates: {type(exc).__name__}: {exc}",
            missing_reason="Lane A catalog candidates are unreadable",
        )

    candidates = direct or [path for path in recursive if path.name in CATALOG_FILENAMES]
    if not candidates:
        return _discovery(
            status="missing",
            injectors_dir=injectors_dir,
            path=None,
            candidates=recursive,
            missing_reason="no fault-catalog.json/fault_catalog.json/catalog.json candidate found under Lane A injectors",
        )
    if len(candidates) > 1:
        return _discovery(
            status="ambiguous",
            injectors_dir=injectors_dir,
            path=None,
            candidates=candidates,
            error="multiple catalog candidates found",
            missing_reason="Lane A catalog path is ambiguous",
        )

    path = candidates[0]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return _discovery(
            status="unreadable",
            injectors_dir=injectors_dir,
            path=path,
            candidates=[path],
            error=f"catalog JSON is unreadable: {type(exc).__name__}: {exc}",
            missing_reason="Lane A catalog JSON is unreadable",
        )

    problems, validations, entry_count, schema_marker = validate_catalog_document(raw, repo_root=repo_root)
    if problems:
        return _discovery(
            status="invalid",
            injectors_dir=injectors_dir,
            path=path,
            candidates=[path],
            schema_marker=schema_marker,
            entry_count=entry_count,
            artifact_validations=validations,
            error="; ".join(problems[:12]),
            missing_reason="Lane A catalog validation failed: " + "; ".join(problems[:4]),
        )
    return _discovery(
        status="available",
        injectors_dir=injectors_dir,
        path=path,
        candidates=[path],
        schema_marker=schema_marker,
        entry_count=entry_count,
        artifact_validations=validations,
    )
