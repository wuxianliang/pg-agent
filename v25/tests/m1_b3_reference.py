"""Independent Python reference implementation for the B3 M1 attestation and
approval-snapshot formats.  It has no network, database, jsonschema-package,
or private-draft dependency.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import stat
from typing import Any

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
PLAIN_RENDERER = {
    "digest": "30ff1803fc2a2ec0f375da475a08f23c99e83e0ddf8c32502c26bc82a026a011",
    "id": "v24.text.plain",
    "version": 1,
}
OUTPUT_SCHEMA = {
    "additionalProperties": False,
    "properties": {
        "text": {"type": "string"},
        "truncated": {"type": "boolean"},
        "spill_path": {"type": "string"},
    },
    "required": ["text", "truncated", "spill_path"],
    "type": "object",
}
LIMITATIONS = [
    "artifact_digest_does_not_cover_system_runtime",
    "trusted_build_contract_not_sandbox",
    "xattr_and_security_flags_out_of_scope",
]
LANGUAGES = ("python", "javascript", "typescript", "go", "rust", "swift")
SCRIPT_LANGUAGES = {"python", "javascript", "typescript"}
EXECUTABLE_LANGUAGES = {"go", "rust", "swift"}


class AttestationRejection(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def canonical_text(value: Any) -> str:
    return canonical_bytes(value).decode("utf-8")


def declaration(language: str, mode: str, runtime_digest: str) -> dict[str, Any]:
    return {
        "adapter": "v25.line-json",
        "artifact_mode": mode,
        "bundle_policy": "single-file-v1",
        "language": language,
        "protocol": "v24.line-json.v2",
        "runtime_digest": runtime_digest,
        "version": 1,
    }


def declaration_digest(language: str, mode: str, runtime_digest: str) -> str:
    return sha256(canonical_bytes(declaration(language, mode, runtime_digest)))



def legacy_pg_bytes(value: Any) -> bytes:
    """Frozen legacy helper bytes: PG key order and spaced separators."""
    if value is None:
        return b"null"
    if value is True:
        return b"true"
    if value is False:
        return b"false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=True).encode("ascii")
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value).encode("ascii")
    if isinstance(value, list):
        return b"[" + b", ".join(legacy_pg_bytes(item) for item in value) + b"]"
    if isinstance(value, dict):
        keys = sorted(value, key=lambda key: (len(str(key).encode("utf-8")), str(key).encode("utf-8")))
        parts = []
        for key in keys:
            encoded_key = json.dumps(str(key), ensure_ascii=True).encode("ascii")
            parts.append(encoded_key + b": " + legacy_pg_bytes(value[key]))
        return b"{" + b", ".join(parts) + b"}"
    raise TypeError(f"unsupported legacy PG value: {type(value)!r}")

def b3_descriptor(key: str = "b3.lifecycle") -> dict[str, Any]:
    return {
        "v": 2,
        "tool": {
            "key": key,
            "description": "B3 six-language lifecycle fixture; invokes no external resource.",
            "parameters": {"additionalProperties": False, "properties": {}, "type": "object"},
            "output_schema": OUTPUT_SCHEMA,
            "render": dict(PLAIN_RENDERER),
            "limits": {
                "timeout_ms": 5000,
                "max_args_bytes": 1024,
                "max_value_bytes": 4096,
                "max_content_bytes": 4096,
                "max_meta_bytes": 4096,
            },
            "concurrency": "exclusive",
            "replay_class": "idempotent",
            "annotations": {
                "read_only": False,
                "destructive": False,
                "idempotent": True,
                "open_world": False,
            },
        },
    }


def file_identity(path: pathlib.Path) -> dict[str, Any]:
    resolved = path.resolve()
    st = resolved.stat()
    return {
        "requested": str(path),
        "resolved": str(resolved),
        "device": st.st_dev,
        "inode": st.st_ino,
        "mode": stat.S_IMODE(st.st_mode),
        "size": st.st_size,
        "sha256": sha256(resolved.read_bytes()),
    }


def runtime_identity(path: pathlib.Path, version_output: str) -> dict[str, Any]:
    row = file_identity(path)
    row["version_output"] = version_output
    return row


def hashed_resource(path: pathlib.Path, role: str) -> dict[str, Any]:
    raw = path.read_bytes()
    return {"path": str(path), "size": len(raw), "sha256": sha256(raw), "role": role}


def _type_matches(kind: str, value: Any) -> bool:
    return {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
        "null": value is None,
    }[kind]


def _resolve(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    ref = schema.get("$ref")
    if not ref:
        return schema
    if not ref.startswith("#/"):
        raise AttestationRejection("attestation_schema")
    target: Any = root
    for part in ref[2:].split("/"):
        if not isinstance(target, dict) or part not in target:
            raise AttestationRejection("attestation_schema")
        target = target[part]
    return target


def validate_json_schema(schema: dict[str, Any], value: Any, root: dict[str, Any] | None = None) -> None:
    """Validate the deliberately small JSON-schema subset used by the M1 schema."""
    if root is None:
        root = schema
    schema = _resolve(schema, root)
    if "const" in schema and value != schema["const"]:
        raise AttestationRejection("attestation_schema")
    if "enum" in schema and value not in schema["enum"]:
        raise AttestationRejection("attestation_schema")
    if "oneOf" in schema:
        count = 0
        for choice in schema["oneOf"]:
            try:
                validate_json_schema(choice, value, root)
            except AttestationRejection:
                pass
            else:
                count += 1
        if count != 1:
            raise AttestationRejection("attestation_schema")
    kind = schema.get("type")
    if isinstance(kind, str) and not _type_matches(kind, value):
        raise AttestationRejection("attestation_schema")
    if isinstance(kind, list) and not any(_type_matches(one, value) for one in kind):
        raise AttestationRejection("attestation_schema")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            raise AttestationRejection("attestation_schema")
        if schema.get("pattern") == "^[0-9a-f]{64}$" and not SHA256_RE.fullmatch(value):
            raise AttestationRejection("attestation_schema")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < schema.get("minimum", float("-inf")):
            raise AttestationRejection("attestation_schema")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", len(value)):
            raise AttestationRejection("attestation_schema")
        if "items" in schema:
            for item in value:
                validate_json_schema(schema["items"], item, root)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                raise AttestationRejection("attestation_schema")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False and any(key not in properties for key in value):
            raise AttestationRejection("attestation_schema")
        for key, child_schema in properties.items():
            if key in value:
                validate_json_schema(child_schema, value[key], root)


def _validate_semantics(value: dict[str, Any]) -> list[str]:
    if set(value["limitations"]) != set(LIMITATIONS):
        raise AttestationRejection("attestation_limitations")
    rows = value["languages"]
    actual = {row["language"] for row in rows}
    if len(rows) != 6 or actual != set(LANGUAGES):
        raise AttestationRejection("attestation_six_unique_languages")
    launcher = value["launcher"]
    out = []
    for row in rows:
        language = row["language"]
        expected_mode = "script" if language in SCRIPT_LANGUAGES else "executable"
        if row["mode"] != expected_mode:
            raise AttestationRejection("attestation_language_mode")
        expected_type_check = "not_performed" if language == "typescript" else "not_applicable"
        if row["type_check"] != expected_type_check:
            raise AttestationRejection("attestation_ts_typecheck")
        if row["no_runtime_build"] is not True:
            raise AttestationRejection("attestation_runtime_build")
        if row["network_guard"]["build_guarded"] is not True or row["network_guard"]["invoke_guarded"] is not True:
            raise AttestationRejection("attestation_network_guard")
        runtime = row["runtime"]
        artifact = row["artifact"]
        if row["argv"] != [runtime["resolved"], artifact["resolved"]] or not row["argv"][0].startswith("/") or not row["argv"][1].startswith("/"):
            raise AttestationRejection("attestation_argv_binding")
        isolated = row["isolated_directory"]
        if row["cwd"] != isolated["path"] or isolated["mode"] != 0o700:
            raise AttestationRejection("attestation_isolation")
        artifact_path = pathlib.PurePath(artifact["resolved"])
        if str(artifact_path.parent) != isolated["path"] or isolated["exact_entry_names"] != [artifact_path.name]:
            raise AttestationRejection("attestation_artifact_location")
        if not runtime["mode"] & 0o100:
            raise AttestationRejection("attestation_runtime_not_executable")
        if row["mode"] == "executable":
            if not artifact["mode"] & 0o100:
                raise AttestationRejection("attestation_artifact_not_executable")
            if runtime["resolved"] != launcher["resolved"] or runtime["sha256"] != launcher["sha256"]:
                raise AttestationRejection("attestation_launcher_binding")
        elif runtime["resolved"] == launcher["resolved"]:
            raise AttestationRejection("attestation_script_not_native")
        dependencies = row["dependencies"]
        if dependencies["external_dependencies"]:
            raise AttestationRejection("attestation_external_dependency")
        for dep in dependencies["dynamic_libraries"]:
            if not dep["allowed_prefix"] or not (dep["resolved"].startswith("/usr/lib/") or dep["resolved"].startswith("/System/Library/")):
                raise AttestationRejection("attestation_undeclared_dynamic_library")
        out.append(language)
    return out


def validate_attestation(schema_bytes: bytes, attestation_bytes: bytes) -> dict[str, Any]:
    if b"planned_M1" in schema_bytes or b"planned_M1" in attestation_bytes:
        raise AttestationRejection("attestation_planned_m1")
    try:
        schema = json.loads(schema_bytes)
        value = json.loads(attestation_bytes)
    except Exception as exc:
        raise AttestationRejection("attestation_schema") from exc
    validate_json_schema(schema, value)
    schema_sha = sha256(schema_bytes)
    if value["schema_sha256"] != schema_sha:
        raise AttestationRejection("attestation_schema_binding")
    languages = _validate_semantics(value)
    return {
        "attestation_sha256": sha256(attestation_bytes),
        "schema_sha256": schema_sha,
        "registry_revision": value["registry_revision"],
        "approved_snapshot_sha256": value["approved_snapshot_sha256"],
        "launcher_sha256": value["launcher"]["sha256"],
        "languages": languages,
    }


def verify_registry_binding(validated: dict[str, Any], registry_revision: str, approved_snapshot_sha256: str, launcher_sha256: str) -> None:
    if (
        validated["registry_revision"] != registry_revision
        or validated["approved_snapshot_sha256"] != approved_snapshot_sha256
        or validated["launcher_sha256"] != launcher_sha256
    ):
        raise AttestationRejection("attestation_registry_binding")


def make_plugin_snapshot(entries_input: list[dict[str, Any]], revision: str) -> tuple[dict[str, Any], bytes, str]:
    entries = []
    for row in entries_input:
        language = row["language"]
        mode = "script" if language in SCRIPT_LANGUAGES else "executable"
        runtime_digest = row["runtime"]["sha256"]
        artifact_digest = row["artifact"]["sha256"]
        adapter_digest = declaration_digest(language, mode, runtime_digest)
        descriptor = b3_descriptor(row.get("tool_key", "b3.lifecycle"))
        descriptor_raw = canonical_bytes(descriptor)
        output_raw = canonical_bytes(OUTPUT_SCHEMA)
        entry = {
            "adapter_digest": adapter_digest,
            "adapter_id": f"b3-{language}",
            "argv": row["argv"],
            "artifact_digest": artifact_digest,
            "cwd": row["cwd"],
            "entry_kind": "ApprovedPlugin",
            "environment_allowlist": row.get("environment_allowlist", []),
            "identity": f"b3.{language}",
            "language": language,
            "manifest_digest": row["recipe"]["sha256"],
            "protocol": 2,
            "stderr_limit": 16384,
            "stdout_limit": 65536,
            "timeout_cap_ms": 5000,
            "timeout_ms": 5000,
            "tools": [
                {
                    "descriptor_digest": sha256(legacy_pg_bytes(descriptor)),
                    "descriptor_hex": descriptor_raw.hex(),
                    "key": row.get("tool_key", "b3.lifecycle"),
                    "output_schema_hex": output_raw.hex(),
                    "render": dict(PLAIN_RENDERER),
                    "timeout_ms": 5000,
                }
            ],
            "version": "1",
            "workspace_root": row["cwd"],
        }
        execution = {"declaration": declaration(language, mode, runtime_digest), "runtime_digest": runtime_digest}
        entries.append({"entry": entry, "execution": execution})
    snapshot = {"entries": entries, "revision": revision, "v": 1}
    raw = canonical_bytes(snapshot)
    digest = sha256(raw)
    return snapshot, raw, digest


def make_bootstrap_approval_source(snapshot: dict[str, Any], digest: str, revision: str) -> dict[str, Any]:
    return {
        "cases": [
            {
                "constructor_status": "accepted",
                "digest": digest,
                "id": "B3-SIX-LANGUAGE-SNAPSHOT",
                "snapshot": snapshot,
                "source_capture_id": "source-b3-six-language-fixture",
                # The frozen bootstrap admission format names this stage after
                # the original constructor family; the embedded entry kinds are
                # validated independently by registry.rs.
                "stage": "ApprovedAdapter",
            }
        ],
        "format": "v25-m1-p0-approved-snapshot-sources",
        "milestone_acceptance": False,
        "scope": "b3_six_language_fixture_generation",
        "v": 1,
    }
