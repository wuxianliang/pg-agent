"""Layer-B helpers for the V29 G9-1 async admission profile. No database import.

The frozen SQL writer is the authority; this module is the independent Python
oracle plus the trusted resolver entry.  It never accepts a caller-supplied
resolver path, surface digest or resolver digest:

* the expected contract and the resolver identity come from
  `async_expected_contract_manifest.json` next to this file;
* the resolver binary is located at a fixed private build cache, its SHA-256 is
  compared with the manifest before execution, and `version` is checked for the
  profile/parser coordinates;
* `resolve_async(component)` runs the pinned resolver in `admit-async` mode with
  the frozen expected WIT and returns the derived facts;
* `build_async_envelope(component)` derives the surface digest and the resolver
  digest from that entry, so a caller cannot self-report either value.

Everything here is pure offline Python plus the pinned resolver process; it is
safe to call before opening a database transaction.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

PROFILE_ID = "v29-wasm-async-admission-profile-v1"
SCHEMA_ID = "v29-wasm-admission-declaration-v1"
REGISTRATION_SCHEMA_ID = "v29-wasm-async-expected-contract-v1"
PARSER = "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0"
CONTRACT_ID = "pgagent:fiber-async@1.0.0#fiber"
PACKAGE = "pgagent:fiber-async"
VERSION = "1.0.0"
WORLD = "fiber"
IMPORTS = ("invoke", "query")
EXPORTS = ("bounce", "consume-future", "consume-stream", "relay", "step")
CAPABILITIES = ("invoke", "query")

SURFACE_DOMAIN = b"v29-wasm-async-admission-profile-v1/surface"
SECTION_DOMAIN = b"v29-wasm-async-admission-profile-v1/section"
CONTEXT_DOMAIN = b"v29-wasm-async-admission-profile-v1/admission-context"
WIT_DOMAIN = b"v29-wasm-async-admission-profile-v1/expected-wit"

BINARY_LIMIT = 65536
DECLARATION_LIMIT = 4096
COUNT_LIMIT = 64
STRING_LIMIT = 256
SURFACE_MODEL_VERSION = 1

ROOT_KEYS = (
    "capabilities",
    "component",
    "exports",
    "imports",
    "profile",
    "schema",
    "schema_version",
)
COMPONENT_KEYS = ("package", "version", "world")
ENVELOPE_KEYS = (
    "artifact_b64",
    "artifact_digest",
    "expected_contract_id",
    "parser_coordinate",
    "profile_id",
    "resolver_coordinate",
    "resolver_digest",
    "schema_id",
    "schema_version",
    "surface_digest",
    "surface_model_version",
    "v",
)
REGISTRATION_KEYS = (
    "contract_document_digest",
    "contract_id",
    "expected_surface_digest",
    "expected_wit_source_digest",
    "package",
    "parser_coordinate",
    "profile_id",
    "resolver_coordinate",
    "resolver_digest",
    "schema_id",
    "surface_model_version",
    "v",
    "version",
    "world",
)

IDENT = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
VERSION_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")

PACKAGE_DIR = Path(__file__).resolve().parent
ROOT = PACKAGE_DIR.parents[2]
MANIFEST_PATH = PACKAGE_DIR / "async_expected_contract_manifest.json"
CONTRACT_DIR = PACKAGE_DIR / "async_native/contracts/pgagent-fiber-async-1.0.0-fiber"
BUILD_CACHE = ROOT / "v29/.scratch/g9-1/async-resolver"
RESOLVER_BINARY_NAME = "v29-async-dig-surface-resolver"
# The verified read-only E3 vendor bundle. It is a fixed module constant, not a
# caller input; build.py re-checks the inventory and refuses a writable vendor.
E3_MANIFEST_SHA256 = "5190d5616b69814582d0fba50ffef3397ac1e1ef81ec513fe748aaf95a24d47f"

REJECTION_REASONS = frozenset(
    {
        # declaration / component carrier
        "declaration_size_limit",
        "bom_not_allowed",
        "invalid_utf8",
        "leading_whitespace",
        "noncanonical_encoding",
        "duplicate_key",
        "unknown_field",
        "missing_field",
        "invalid_type",
        "schema_mismatch",
        "schema_version_unsupported",
        "unsupported_profile",
        "invalid_component_identity",
        "import_count_limit",
        "export_count_limit",
        "capability_count_limit",
        "invalid_string",
        "string_size_limit",
        "noncanonical_array_order",
        "duplicate_entry",
        "imports_mismatch",
        "exports_mismatch",
        "capabilities_mismatch",
        "binary_size_limit",
        "not_a_component",
        "malformed_component",
        "missing_component_declaration",
        "duplicate_component_declaration",
        # async surface semantics (resolver reason codes)
        "wasi_import_forbidden",
        "import_not_allowed",
        "export_not_allowed",
        "external_kind_not_allowed",
        "qualified_external_name_forbidden",
        "async_required",
        "function_kind_not_allowed",
        "string_forbidden",
        "resource_forbidden",
        "error_context_forbidden",
        "component_validation_failed",
        "stackful_abi_forbidden",
        "stack_switching_forbidden",
        "async_builtin_not_qualified",
        "component_identity_mismatch",
        "package_version_missing",
        "expected_contract_required",
        "expected_contract_mismatch",
        "binding_conflict",
        "binding_unresolved",
        "component_decode_error",
        "unsupported_parser_coordinate",
        "unsupported_surface_model_version",
        "input_too_large",
        "input_unreadable",
        "output_write_failed",
        # envelope
        "malformed_envelope",
        "envelope_profile_mismatch",
        "envelope_contract_mismatch",
        "envelope_artifact_digest_mismatch",
        "envelope_surface_digest_mismatch",
        "envelope_resolver_coordinate_mismatch",
        "envelope_resolver_digest_mismatch",
        "envelope_schema_mismatch",
        "envelope_version_unsupported",
        # trusted pin / resolver entry
        "resolver_manifest_missing",
        "resolver_manifest_invalid",
        "resolver_pin_mismatch",
        "expected_contract_pin_mismatch",
        "expected_wit_missing",
        "contract_document_missing",
        "resolver_cache_missing",
        "resolver_vendor_missing",
        "resolver_build_failed",
        "resolver_binary_missing",
        "resolver_binary_digest_mismatch",
        "resolver_permission_invalid",
        "resolver_cleanup_failed",
        "resolver_version_mismatch",
        "resolver_execution_failed",
        "resolver_result_invalid",
        "resolver_surface_mismatch",
        "resolver_output_unexpected",
        "unexpected_end",
        # 0E/0P target configuration and ABI binding
        "g9_0_pin_mismatch",
        "g9_0_config_mismatch",
        "g9_0_abi_mismatch",
        # first trusted build: exactly four declared qualification artifacts
        "artifact_not_qualified",
        "nested_async_type_forbidden",
        "expected_contract_too_large",
        "expected_contract_invalid",
        "world_ambiguous",
        "world_binding_failed",
        "unsupported_external_kind",
        "component_decode_error",
        "recursive_alias_cycle",
        "recursive_anonymous_type",
        "unresolved_named_type",
        "unresolved_type_reference",
        "invalid_resource_handle_target",
        "invalid_resource_method_target",
        "unsupported_interface_clone",
        "interface_identity_conflict",
        "duplicate_resource_method",
        "duplicate_interface_item",
        "duplicate_external_name",
        "external_surface_mismatch",
        "count_overflow",
        "string_cap_exceeded",
        "output_cap_exceeded",
        "node_cap_exceeded",
        "depth_cap_exceeded",
        "field_cap_exceeded",
        "param_cap_exceeded",
        "interface_cap_exceeded",
        "surface_item_cap_exceeded",
        "type_cap_exceeded",
        "json_depth_limit",
        "trailing_data",
        "input_cap_exceeds_contract",
        "internal_error",
        "usage",
        "resolver_timeout",
        "abi_not_admitted",
        "help",
        "raw_digest_mismatch",
        "declaration_tail_mismatch",
    }
)


class AdmissionReject(Exception):
    def __init__(self, reason: str) -> None:
        if reason not in REJECTION_REASONS:
            raise ValueError(f"unknown async admission reason: {reason}")
        super().__init__(reason)
        self.reason = reason


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _u32(value: int) -> bytes:
    return value.to_bytes(4, "big")


def _u64(value: int) -> bytes:
    return value.to_bytes(8, "big")


def framed(domain: bytes, payload: bytes) -> str:
    return sha256(domain + b"\x00" + payload)


def expected_wit_source_digest(raw: bytes) -> str:
    return framed(WIT_DOMAIN, raw)


def admission_context_digest(
    profile_id: str = PROFILE_ID,
    schema_id: str = SCHEMA_ID,
    schema_version: int = 1,
    parser_coordinate: str = PARSER,
    surface_model_version: int = SURFACE_MODEL_VERSION,
) -> str:
    parts = [CONTEXT_DOMAIN, b"\x00"]
    for text in (profile_id, schema_id):
        raw = text.encode()
        parts.append(_u64(len(raw)))
        parts.append(raw)
    parts.append(_u32(schema_version))
    parser = parser_coordinate.encode()
    parts.append(_u64(len(parser)))
    parts.append(parser)
    parts.append(_u32(surface_model_version))
    return sha256(b"".join(parts))


def section_digest(key: str, records: list[bytes]) -> str:
    key_raw = key.encode()
    payload = [_u64(len(key_raw)), key_raw, _u32(len(records))]
    for record in records:
        payload.append(_u64(len(record)))
        payload.append(record)
    return framed(SECTION_DOMAIN, b"".join(payload))


def uuid5_url(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, name)


def admission_id(context: str, artifact: str, contract_id: str = CONTRACT_ID) -> uuid.UUID:
    return uuid5_url(f"v29-wasm-admission:{context}:{artifact}:{contract_id}")


def rejection_id(
    context: str, artifact: str, reason: str, contract_id: str = CONTRACT_ID
) -> uuid.UUID:
    if reason not in REJECTION_REASONS:
        raise AdmissionReject("malformed_envelope")
    return uuid5_url(f"v29-wasm-rejection:{context}:{artifact}:{contract_id}:{reason}")


# ---------------------------------------------------------------------------
# Component carrier
# ---------------------------------------------------------------------------

def _leb(buf: bytes, index: int) -> tuple[int, int, bytes]:
    value = 0
    shift = 0
    start = index
    while True:
        if index >= len(buf) or shift > 28:
            raise AdmissionReject("malformed_component")
        byte = buf[index]
        index += 1
        value |= (byte & 0x7F) << shift
        if byte < 128:
            return value, index, buf[start:index]
        shift += 7


def top_level_sections(component: bytes) -> list[tuple[int, bytes, bytes]]:
    """Return (section id, original size LEB, payload) for the outer component."""
    if len(component) < 8 or component[:4] != b"\x00asm" or component[4:8] != b"\x0d\x00\x01\x00":
        raise AdmissionReject("not_a_component")
    found: list[tuple[int, bytes, bytes]] = []
    index = 8
    while index < len(component):
        section_id, index, _id_leb = _leb(component, index)
        size, index, size_leb = _leb(component, index)
        if index + size > len(component):
            raise AdmissionReject("malformed_component")
        payload = component[index : index + size]
        index += size
        found.append((section_id, size_leb, payload))
    return found


def _custom_name_and_data(payload: bytes) -> tuple[bytes, bytes]:
    name_len, cursor, _name_leb = _leb(payload, 0)
    if cursor + name_len > len(payload):
        raise AdmissionReject("malformed_component")
    return payload[cursor : cursor + name_len], payload[cursor + name_len :]


def component_facts(component: bytes) -> tuple[bytes, list[bytes], list[bytes], list[bytes]]:
    """Return declaration JSON, declaration records, import records, export records."""
    if len(component) > BINARY_LIMIT:
        raise AdmissionReject("binary_size_limit")
    declarations: list[bytes] = []
    declaration_json: list[bytes] = []
    imports: list[bytes] = []
    exports: list[bytes] = []
    for section_id, size_leb, payload in top_level_sections(component):
        record = bytes([section_id]) + size_leb + payload
        if section_id == 10:
            imports.append(record)
        elif section_id == 11:
            exports.append(record)
        elif section_id == 0:
            name, data = _custom_name_and_data(payload)
            if name == b"pgagent:component":
                declarations.append(record)
                declaration_json.append(data)
    if len(declarations) > 1:
        raise AdmissionReject("duplicate_component_declaration")
    if not declarations:
        raise AdmissionReject("missing_component_declaration")
    return declaration_json[0], declarations, imports, exports


def _canonical_text(value: Any) -> str:
    if isinstance(value, dict):
        keys = list(value)
        if keys != sorted(keys):
            raise AdmissionReject("noncanonical_encoding")
        return "{" + ",".join(
            json.dumps(key) + ":" + _canonical_text(item) for key, item in value.items()
        ) + "}"
    if isinstance(value, list):
        return "[" + ",".join(_canonical_text(item) for item in value) + "]"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    raise AdmissionReject("noncanonical_encoding")


def _array_span(text: str, key: str) -> bytes:
    token = json.dumps(key) + ":"
    start = text.find(token)
    if start < 0:
        raise AdmissionReject("missing_field")
    rest = text[start + len(token) :]
    if not rest.startswith("["):
        raise AdmissionReject("invalid_type")
    depth = 0
    for index, char in enumerate(rest):
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return rest[: index + 1].encode()
    raise AdmissionReject("unexpected_end")


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: set[str] = set()
    for key, _value in pairs:
        if key in seen:
            raise AdmissionReject("duplicate_key")
        seen.add(key)
    return dict(pairs)




def parse_declaration(payload: bytes) -> tuple[dict[str, Any], str]:
    """Parse the async declaration; every field is a closed set."""
    if len(payload) > DECLARATION_LIMIT:
        raise AdmissionReject("declaration_size_limit")
    if payload.startswith(b"\xef\xbb\xbf"):
        raise AdmissionReject("bom_not_allowed")
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AdmissionReject("invalid_utf8") from exc
    if text[:1].isspace():
        raise AdmissionReject("leading_whitespace")
    try:
        document = json.loads(text, object_pairs_hook=_reject_duplicate_pairs)
    except AdmissionReject:
        raise
    except json.JSONDecodeError as exc:
        raise AdmissionReject("noncanonical_encoding") from exc
    if not isinstance(document, dict):
        raise AdmissionReject("invalid_type")
    if _canonical_text(document).encode() != payload:
        raise AdmissionReject("noncanonical_encoding")
    if tuple(document) != ROOT_KEYS:
        if [key for key in document if key not in ROOT_KEYS]:
            raise AdmissionReject("unknown_field")
        raise AdmissionReject("missing_field")
    if document["schema"] != SCHEMA_ID:
        raise AdmissionReject("schema_mismatch")
    if document["schema_version"] != 1:
        raise AdmissionReject("schema_version_unsupported")
    if document["profile"] != PROFILE_ID:
        raise AdmissionReject("unsupported_profile")
    component = document["component"]
    if not isinstance(component, dict) or tuple(component) != COMPONENT_KEYS:
        raise AdmissionReject("invalid_component_identity")
    package = component["package"]
    version = component["version"]
    world = component["world"]
    if not all(isinstance(value, str) for value in (package, version, world)):
        raise AdmissionReject("invalid_component_identity")
    namespace, sep, name = package.partition(":")
    if (
        not sep
        or IDENT.fullmatch(namespace) is None
        or IDENT.fullmatch(name) is None
        or VERSION_RE.fullmatch(version) is None
        or IDENT.fullmatch(world) is None
    ):
        raise AdmissionReject("invalid_component_identity")
    for key, limit_reason in (
        ("imports", "import_count_limit"),
        ("exports", "export_count_limit"),
        ("capabilities", "capability_count_limit"),
    ):
        values = document[key]
        if not isinstance(values, list):
            raise AdmissionReject("invalid_type")
        if len(values) > COUNT_LIMIT:
            raise AdmissionReject(limit_reason)
        seen: list[str] = []
        for item in values:
            if not isinstance(item, str) or item == "" or any(
                ord(char) < 32 or ord(char) == 127 or 0x80 <= ord(char) <= 0x9F
                for char in item
            ):
                raise AdmissionReject("invalid_string")
            if len(item.encode()) > STRING_LIMIT:
                raise AdmissionReject("string_size_limit")
            seen.append(item)
        if seen != sorted(seen):
            raise AdmissionReject("noncanonical_array_order")
        if len(seen) != len(set(seen)):
            raise AdmissionReject("duplicate_entry")
    if package != PACKAGE or version != VERSION or world != WORLD:
        raise AdmissionReject("invalid_component_identity")
    if document["imports"] != list(IMPORTS):
        raise AdmissionReject("imports_mismatch")
    if document["exports"] != list(EXPORTS):
        raise AdmissionReject("exports_mismatch")
    if document["capabilities"] != list(CAPABILITIES):
        raise AdmissionReject("capabilities_mismatch")
    return document, text


def section_digests(component: bytes, declaration_text: str) -> dict[str, str]:
    _json, declarations, imports, exports = component_facts(component)
    return {
        "capabilities": section_digest("capabilities", [_array_span(declaration_text, "capabilities")]),
        "exports": section_digest("exports", exports),
        "imports": section_digest("imports", imports),
        "pgagent_component": section_digest("pgagent_component", declarations),
    }


def inspect(component: bytes) -> dict[str, Any]:
    """Static declaration/section facts. Never claims a surface digest."""
    if len(component) > BINARY_LIMIT:
        raise AdmissionReject("binary_size_limit")
    declaration_json, _records, _imports, _exports = component_facts(component)
    document, text = parse_declaration(declaration_json)
    payload_bytes, record_bytes = section_sizes(component)
    return {
        "declaration": document,
        "text": text,
        "declaration_sha256": sha256(declaration_json),
        "section_digests": section_digests(component, text),
        "artifact_digest": sha256(component),
        "abi_coordinate": CONTRACT_ID,
        "imports": list(IMPORTS),
        "exports": list(EXPORTS),
        "capabilities": list(CAPABILITIES),
        "component_bytes": len(component),
        "section_payload_bytes": payload_bytes,
        "section_record_bytes": record_bytes,
        "component_size_limit_bytes": BINARY_LIMIT,
    }


def section_sizes(component: bytes) -> tuple[int, int]:
    """Return (sum of section payload bytes, sum of section record bytes)."""
    payload = 0
    record = 0
    for _section_id, size_leb, body in top_level_sections(component):
        payload += len(body)
        record += 1 + len(size_leb) + len(body)
    return payload, record


# ---------------------------------------------------------------------------
# Canonical admission envelope
# ---------------------------------------------------------------------------

def canonical_envelope(document: dict[str, Any]) -> bytes:
    if tuple(document) != ENVELOPE_KEYS:
        raise AdmissionReject("malformed_envelope")
    return _canonical_text(document).encode()


def parse_envelope(
    raw: bytes,
    *,
    parser_coordinate: str | None = None,
    resolver_digest: str | None = None,
    surface_digest: str | None = None,
    artifact: bytes | None = None,
) -> dict[str, Any]:
    """Validate a canonical envelope; optional expectations are exact matches."""
    try:
        text = raw.decode("utf-8")
        document = json.loads(text, object_pairs_hook=_reject_duplicate_pairs)
    except AdmissionReject as exc:
        raise AdmissionReject("malformed_envelope") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AdmissionReject("malformed_envelope") from exc
    if not isinstance(document, dict) or tuple(document) != ENVELOPE_KEYS:
        raise AdmissionReject("malformed_envelope")
    if _canonical_text(document).encode() != raw:
        raise AdmissionReject("malformed_envelope")
    if document["profile_id"] != PROFILE_ID:
        raise AdmissionReject("envelope_profile_mismatch")
    if document["expected_contract_id"] != CONTRACT_ID:
        raise AdmissionReject("envelope_contract_mismatch")
    if document["schema_id"] != SCHEMA_ID:
        raise AdmissionReject("envelope_schema_mismatch")
    if document["schema_version"] != 1 or document["v"] != 1:
        raise AdmissionReject("envelope_version_unsupported")
    if document["surface_model_version"] != SURFACE_MODEL_VERSION:
        raise AdmissionReject("envelope_version_unsupported")
    expected_parser = PARSER if parser_coordinate is None else parser_coordinate
    if document["parser_coordinate"] != expected_parser:
        raise AdmissionReject("envelope_resolver_coordinate_mismatch")
    if document["resolver_coordinate"] != expected_parser:
        raise AdmissionReject("envelope_resolver_coordinate_mismatch")
    for field in ("artifact_digest", "surface_digest", "resolver_digest"):
        if not isinstance(document[field], str) or HEX64.fullmatch(document[field]) is None:
            raise AdmissionReject("malformed_envelope")
    try:
        payload = base64.b64decode(document["artifact_b64"], validate=True)
    except (ValueError, TypeError) as exc:
        raise AdmissionReject("malformed_envelope") from exc
    if sha256(payload) != document["artifact_digest"]:
        raise AdmissionReject("envelope_artifact_digest_mismatch")
    if artifact is not None and payload != artifact:
        raise AdmissionReject("envelope_artifact_digest_mismatch")
    if resolver_digest is not None and document["resolver_digest"] != resolver_digest:
        raise AdmissionReject("envelope_resolver_digest_mismatch")
    if surface_digest is not None and document["surface_digest"] != surface_digest:
        raise AdmissionReject("envelope_surface_digest_mismatch")
    return document


def _envelope_from_facts(component: bytes, facts: dict[str, Any]) -> bytes:
    document = {
        "artifact_b64": base64.b64encode(component).decode("ascii"),
        "artifact_digest": facts["artifact_digest"],
        "expected_contract_id": CONTRACT_ID,
        "parser_coordinate": PARSER,
        "profile_id": PROFILE_ID,
        "resolver_coordinate": facts["resolver_coordinate"],
        "resolver_digest": facts["resolver_digest"],
        "schema_id": SCHEMA_ID,
        "schema_version": 1,
        "surface_digest": facts["surface_digest"],
        "surface_model_version": SURFACE_MODEL_VERSION,
        "v": 1,
    }
    return canonical_envelope(document)


# ---------------------------------------------------------------------------
# Trusted pins: manifest, expected contract and resolver identity
# ---------------------------------------------------------------------------

def _assert_trusted_path(path: Path, *, directory: bool = False) -> os.stat_result:
    """Reject symlinks, foreign owners and group/world-writable pin paths."""
    try:
        info = os.lstat(path)
    except OSError as exc:
        raise AdmissionReject("resolver_pin_mismatch") from exc
    if stat.S_ISLNK(info.st_mode):
        raise AdmissionReject("resolver_pin_mismatch")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise AdmissionReject("resolver_pin_mismatch")
    elif not stat.S_ISREG(info.st_mode):
        raise AdmissionReject("resolver_pin_mismatch")
    if info.st_mode & 0o022:
        raise AdmissionReject("resolver_permission_invalid")
    if info.st_uid not in (os.getuid(), 0):
        raise AdmissionReject("resolver_permission_invalid")
    return info


def _pin_snapshot(identity: dict[str, Any]) -> dict[str, Any]:
    """Capture the repository pin files and resolver identity for re-checking."""
    return {
        "manifest": sha256(MANIFEST_PATH.read_bytes()),
        "expected_wit": sha256(identity["wit_path"].read_bytes()),
        "contract": sha256(identity["contract_path"].read_bytes()),
        "directory": os.lstat(identity["directory"]).st_ino,
        "resolver_digest": identity["resolver_digest"],
        "resolver_size": identity["resolver_size"],
    }


def _assert_private_dir(path: Path) -> None:
    _assert_trusted_path(path, directory=True)
    if path.stat().st_mode & 0o077:
        raise AdmissionReject("resolver_permission_invalid")


def _assert_read_only_binary(path: Path) -> None:
    _assert_trusted_path(path)
    if path.stat().st_mode & 0o222:
        raise AdmissionReject("resolver_permission_invalid")


def _verify_pin_snapshot(identity: dict[str, Any], snapshot: dict[str, Any]) -> None:
    """Re-check the repository pin files and selected resolver after execution."""
    if sha256(MANIFEST_PATH.read_bytes()) != snapshot["manifest"]:
        raise AdmissionReject("resolver_pin_mismatch")
    if sha256(identity["wit_path"].read_bytes()) != snapshot["expected_wit"]:
        raise AdmissionReject("expected_contract_pin_mismatch")
    if sha256(identity["contract_path"].read_bytes()) != snapshot["contract"]:
        raise AdmissionReject("expected_contract_pin_mismatch")
    if os.lstat(identity["directory"]).st_ino != snapshot["directory"]:
        raise AdmissionReject("resolver_pin_mismatch")


_PRIVATE_PATH_TOKENS = ("prompt-exports", "/.scratch/", "\\")


def _assert_no_private_paths(value: Any) -> None:
    """The public manifest must be self-contained: no private evidence paths."""
    if isinstance(value, str):
        if any(token in value for token in _PRIVATE_PATH_TOKENS):
            raise AdmissionReject("resolver_manifest_invalid")
    elif isinstance(value, dict):
        for key, item in value.items():
            _assert_no_private_paths(key)
            _assert_no_private_paths(item)
    elif isinstance(value, list):
        for item in value:
            _assert_no_private_paths(item)


def load_manifest() -> dict[str, Any]:
    if MANIFEST_PATH.is_symlink() or not MANIFEST_PATH.is_file():
        raise AdmissionReject("resolver_manifest_missing")
    _assert_trusted_path(MANIFEST_PATH)
    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise AdmissionReject("resolver_manifest_invalid") from exc
    _assert_no_private_paths(manifest)
    contract = manifest.get("contracts", [{}])[0]
    resolver = manifest.get("resolver", {})
    if (
        manifest.get("schema") != "v29-g9-async-expected-contract-manifest-v1"
        or manifest.get("profile_id") != PROFILE_ID
        or manifest.get("contract_id") != CONTRACT_ID
        or contract.get("contract_id") != CONTRACT_ID
        or contract.get("profile_id") != PROFILE_ID
        or contract.get("package") != PACKAGE
        or contract.get("version") != VERSION
        or contract.get("world") != WORLD
        or tuple(contract.get("imports", [])) != IMPORTS
        or tuple(contract.get("exports", [])) != EXPORTS
        or tuple(contract.get("capabilities", [])) != CAPABILITIES
        or contract.get("parser_coordinate") != PARSER
        or contract.get("surface_model_version") != SURFACE_MODEL_VERSION
        or resolver.get("parser_coordinate") != PARSER
    ):
        raise AdmissionReject("resolver_manifest_invalid")
    return manifest


def contract_directory(manifest: dict[str, Any]) -> Path:
    contract = manifest["contracts"][0]
    relative = contract.get("directory")
    if not isinstance(relative, str):
        raise AdmissionReject("resolver_manifest_invalid")
    parts = Path(relative).parts
    if not parts or ".." in parts or Path(relative).is_absolute():
        raise AdmissionReject("resolver_manifest_invalid")
    current = PACKAGE_DIR.resolve()
    for part in parts:
        current = current / part
        try:
            info = os.lstat(current)
        except OSError as exc:
            raise AdmissionReject("expected_wit_missing") from exc
        if stat.S_ISLNK(info.st_mode):
            raise AdmissionReject("resolver_pin_mismatch")
    return current


def verify_pins() -> dict[str, Any]:
    """Verify the frozen expected WIT, contract document and resolver pins."""
    manifest = load_manifest()
    contract = manifest["contracts"][0]
    resolver = manifest["resolver"]
    directory = contract_directory(manifest)
    _assert_trusted_path(directory, directory=True)
    wit = directory / "expected.wit"
    contract_document = directory / "contract.json"
    provenance = directory / "provenance.md"
    for path in (wit, contract_document, provenance):
        if path.is_symlink() or not path.is_file():
            raise AdmissionReject(
                "expected_wit_missing" if path is wit else "contract_document_missing"
            )
        _assert_trusted_path(path)
    files = contract.get("files", {})
    for name, path in (
        ("expected.wit", wit),
        ("contract.json", contract_document),
        ("provenance.md", provenance),
    ):
        if files.get(name) != sha256(path.read_bytes()):
            raise AdmissionReject("expected_contract_pin_mismatch")
    wit_raw = wit.read_bytes()
    if contract.get("expected_wit_source_digest") != expected_wit_source_digest(wit_raw):
        raise AdmissionReject("expected_contract_pin_mismatch")
    try:
        document = json.loads(contract_document.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise AdmissionReject("expected_contract_pin_mismatch") from exc
    if (
        document.get("contract_id") != CONTRACT_ID
        or document.get("profile_id") != PROFILE_ID
        or document.get("package") != PACKAGE
        or document.get("version") != VERSION
        or document.get("world") != WORLD
        or document.get("expected_wit_source_digest")
        != contract.get("expected_wit_source_digest")
        or document.get("expected_surface_digest") != contract.get("expected_surface_digest")
        or document.get("parser_coordinate") != PARSER
        or document.get("surface_model_version") != SURFACE_MODEL_VERSION
        or tuple(document.get("imports", [])) != IMPORTS
        or tuple(document.get("exports", [])) != EXPORTS
        or tuple(document.get("capabilities", [])) != CAPABILITIES
    ):
        raise AdmissionReject("expected_contract_pin_mismatch")
    binary = resolver.get("binary", {})
    if HEX64.fullmatch(str(binary.get("sha256", ""))) is None:
        raise AdmissionReject("resolver_manifest_invalid")
    if resolver.get("admission_envelope", {}).get("required_resolver_digest") != binary.get("sha256"):
        raise AdmissionReject("resolver_manifest_invalid")
    target = _verify_target_configuration(manifest, contract, resolver)
    qualified = _verify_qualified_artifacts(manifest, contract, resolver)
    identity = {
        "target_configuration": target,
        "qualified_artifacts": qualified,
        "qualified_artifact_digests": [
            entry["declared_sha256"] for entry in qualified["artifacts"]
        ],
        "e3_manifest_sha256": target["provenance"]["e3_manifest_sha256"],
        "manifest": manifest,
        "contract": contract,
        "resolver": resolver,
        "directory": directory,
        "wit_path": wit,
        "contract_path": contract_document,
        "expected_wit_source_digest": contract["expected_wit_source_digest"],
        "expected_surface_digest": contract["expected_surface_digest"],
        "contract_document_digest": sha256(contract_document.read_bytes()),
        "resolver_digest": binary["sha256"],
        "resolver_size": binary.get("size_bytes"),
        "resolver_coordinate": PARSER,
    }
    identity["snapshot"] = _pin_snapshot(identity)
    return identity


def _hex64(value: Any) -> bool:
    return isinstance(value, str) and HEX64.fullmatch(value) is not None


def _verify_target_configuration(
    manifest: dict[str, Any],
    contract: dict[str, Any],
    resolver: dict[str, Any],
) -> dict[str, Any]:
    """Validate the self-contained 0E/0P target configuration and ABI.

    Everything is a declared value committed in the manifest: no private
    evidence is read, no engine is executed and no G9-2 library is prefilled.
    """
    target = manifest.get("target_configuration")
    if not isinstance(target, dict):
        raise AdmissionReject("resolver_manifest_invalid")
    provenance = target.get("provenance")
    if not isinstance(provenance, dict):
        raise AdmissionReject("resolver_manifest_invalid")
    if (
        provenance.get("e3_manifest_sha256") != E3_MANIFEST_SHA256
        or provenance.get("e3_manifest_schema") != "g9-0e-lock-v3"
        or not isinstance(provenance.get("review"), str)
        or not provenance["review"].startswith("docs/reviews/")
        or provenance.get("review_status") != "independently-reviewed-qualification"
    ):
        raise AdmissionReject("g9_0_pin_mismatch")
    if target.get("wasi") != "async-only":
        raise AdmissionReject("g9_0_config_mismatch")
    if (
        target.get("prefilled_future_library") is not None
        or target.get("executor_library_sha256") is not None
    ):
        raise AdmissionReject("g9_0_config_mismatch")
    for forbidden in ("executor", "library_sha256", "native_library", "install_script"):
        if forbidden in manifest:
            raise AdmissionReject("g9_0_config_mismatch")
    engine = target.get("engine")
    if not isinstance(engine, dict):
        raise AdmissionReject("resolver_manifest_invalid")
    features = engine.get("features")
    if (
        engine.get("wasmtime") != "52.0.1"
        or not _hex64(engine.get("engine_fingerprint"))
        or engine.get("compiler") != "cranelift"
        or engine.get("profile") != "g9-0e-async-only"
        or not isinstance(features, list)
        or not features
        or any(not isinstance(item, str) for item in features)
        or not _hex64(engine.get("config_source"))
        or not _hex64(engine.get("measured_source"))
        or not _hex64(engine.get("host_lock"))
        or not isinstance(engine.get("guard"), str)
        or not engine.get("guard")
        or not isinstance(engine.get("wasm_stack_bytes"), int)
        or not isinstance(engine.get("async_stack_bytes"), int)
        or engine["wasm_stack_bytes"] <= 0
        or engine["async_stack_bytes"] <= 0
    ):
        raise AdmissionReject("g9_0_config_mismatch")
    for key, expected in (
        ("concurrency", True),
        ("epoch", True),
        ("fuel", True),
        ("pooling", False),
        ("wasmtime_fiber", True),
        ("guest_stackful", False),
        ("guest_stack_switching", False),
        ("guest_threads", False),
        ("signal_traps", False),
        ("mach_ports", False),
        ("stack_zeroing", True),
    ):
        if engine.get(key) is not expected:
            raise AdmissionReject("g9_0_config_mismatch")
    locks = target.get("locks")
    if not isinstance(locks, dict):
        raise AdmissionReject("resolver_manifest_invalid")
    for key in (
        "e3_lock_digest",
        "e3_vendor_inventory_digest",
        "e3_source_tree_digest",
        "resolver_cargo_lock_sha256",
        "resolver_source_tree_sha256",
    ):
        if not _hex64(locks.get(key)):
            raise AdmissionReject("g9_0_pin_mismatch")
    if (
        locks["e3_lock_digest"] != engine["host_lock"]
        or locks["resolver_cargo_lock_sha256"] != resolver.get("cargo_lock_sha256")
        or locks["resolver_source_tree_sha256"] != resolver.get("source_tree_sha256")
    ):
        raise AdmissionReject("g9_0_pin_mismatch")
    caps = target.get("caps")
    limits = manifest.get("limits", {})
    if not isinstance(caps, dict):
        raise AdmissionReject("resolver_manifest_invalid")
    if (
        caps.get("component_bytes") != limits.get("component_size_limit_bytes")
        or caps.get("declaration_bytes") != limits.get("declaration_size_limit_bytes")
        or caps.get("wasm_stack_bytes") != engine["wasm_stack_bytes"]
        or caps.get("async_stack_bytes") != engine["async_stack_bytes"]
        or caps.get("fuel") is not True
        or caps.get("epoch") is not True
        or caps.get("concurrency") is not True
        or caps.get("guest_stackful") is not False
        or caps.get("guest_stack_switching") is not False
        or caps.get("guest_threads") is not False
        or caps.get("shared_memory") is not False
        or caps.get("wasi_io") is not False
        or caps.get("pooling") is not False
    ):
        raise AdmissionReject("g9_0_config_mismatch")
    targets = target.get("compile_targets")
    if not isinstance(targets, dict):
        raise AdmissionReject("resolver_manifest_invalid")
    if (
        targets.get("guest") != "wasm32-unknown-unknown"
        or targets.get("host") != resolver.get("binary", {}).get("target")
    ):
        raise AdmissionReject("g9_0_config_mismatch")
    abi = target.get("abi")
    if not isinstance(abi, dict):
        raise AdmissionReject("resolver_manifest_invalid")
    if (
        abi.get("contract_id") != CONTRACT_ID
        or tuple(abi.get("imports", [])) != IMPORTS
        or tuple(abi.get("exports", [])) != EXPORTS
        or abi.get("future") != "future<u32>"
        or abi.get("stream") != "stream<u8>"
        or abi.get("string") is not False
        or abi.get("resource") is not False
        or abi.get("error_context") is not False
        or abi.get("wasi_imports") is not False
        or abi.get("function_kind") != "async-freestanding"
        or abi.get("expected_wit_sha256") != contract.get("files", {}).get("expected.wit")
        or abi.get("surface_digest") != contract.get("expected_surface_digest")
    ):
        raise AdmissionReject("g9_0_abi_mismatch")
    toolchain = target.get("toolchain")
    if not isinstance(toolchain, dict):
        raise AdmissionReject("resolver_manifest_invalid")
    expected_toolchain = {
        "host_rust": "1.99.1 (58cf8f9c3 2026-10-13)",
        "host_cargo": "1.99.1 (5f94df478 2026-08-27)",
        "guest_rust": "1.102.0-nightly (c82ce1563 2026-11-27)",
        "guest_cargo": "1.102.0-nightly (ae8f06eb4 2026-11-21)",
        "wit_bindgen": "0.64.1",
        "wasm_tools": "1.264.0",
        "wasmparser": "0.264.0",
        "wit_parser": "0.264.0",
    }
    for key, expected in expected_toolchain.items():
        if toolchain.get(key) != expected:
            raise AdmissionReject("g9_0_config_mismatch")
    return target


def _verify_qualified_artifacts(
    manifest: dict[str, Any],
    contract: dict[str, Any],
    resolver: dict[str, Any],
) -> dict[str, Any]:
    """Validate the self-contained first-trusted-build artifact pin.

    The pin is a declaration source, not an approval: it fixes exactly four
    declared qualification artifacts and their provenance values. No private
    evidence is read at admission time.
    """
    block = manifest.get("qualified_artifacts")
    if not isinstance(block, dict) or block.get("schema") != "v29-g9-1-qualified-artifacts-v1":
        raise AdmissionReject("resolver_manifest_invalid")
    if block.get("status") != "first-trusted-build-qualified" or block.get("approval") is not False:
        raise AdmissionReject("resolver_manifest_invalid")
    if block.get("prefilled_future_library") is not None:
        raise AdmissionReject("resolver_manifest_invalid")
    for forbidden in ("executor", "library_sha256", "native_library", "install_script",
                      "executor_library_sha256"):
        if forbidden in block:
            raise AdmissionReject("resolver_manifest_invalid")
    target = manifest.get("target_configuration", {})
    trusted = block.get("trusted_source")
    if not isinstance(trusted, dict):
        raise AdmissionReject("resolver_manifest_invalid")
    if (
        trusted.get("e3_manifest_sha256") != E3_MANIFEST_SHA256
        or trusted.get("e3_manifest_sha256") != target.get("provenance", {}).get("e3_manifest_sha256")
        or trusted.get("e3_manifest_schema") != "g9-0e-lock-v3"
        or trusted.get("engine_fingerprint") != target.get("engine", {}).get("engine_fingerprint")
        or trusted.get("expected_wit_sha256") != contract.get("files", {}).get("expected.wit")
        or not _hex64(trusted.get("e3_lock_digest"))
        or not _hex64(trusted.get("e3_vendor_inventory_digest"))
        or not _hex64(trusted.get("e3_source_tree_digest"))
        or not _hex64(trusted.get("engine_fingerprint"))
        or not _hex64(trusted.get("crosscheck_surface"))
        or not isinstance(trusted.get("review"), str)
        or not trusted["review"].startswith("docs/reviews/")
        or trusted.get("review_status") != "independently-reviewed-qualification"
    ):
        raise AdmissionReject("g9_0_pin_mismatch")
    round_labels = {
        "engine-r1", "engine-r2", "pg-r1", "pg-r2",
        "c17-r1", "c17-r2", "moonbit-r1", "moonbit-r2",
    }
    round_index = trusted.get("round_index")
    if (
        not isinstance(round_index, dict)
        or set(round_index) != round_labels
        or any(not _hex64(value) for value in round_index.values())
        or len(set(round_index.values())) != len(round_labels)
    ):
        raise AdmissionReject("g9_0_pin_mismatch")
    declaration = block.get("declaration")
    if not isinstance(declaration, dict):
        raise AdmissionReject("resolver_manifest_invalid")
    declaration_size = declaration.get("size_bytes")
    if (
        declaration.get("schema_id") != SCHEMA_ID
        or declaration.get("profile_id") != PROFILE_ID
        or declaration.get("component_id") != CONTRACT_ID
        or declaration.get("canonical") is not True
        or not isinstance(declaration_size, int)
        or not 0 < declaration_size <= DECLARATION_LIMIT
        or not _hex64(declaration.get("bytes_sha256"))
    ):
        raise AdmissionReject("g9_0_abi_mismatch")
    binding = block.get("resolver_binding")
    if not isinstance(binding, dict):
        raise AdmissionReject("resolver_manifest_invalid")
    if (
        binding.get("name") != RESOLVER_BINARY_NAME
        or binding.get("binary_sha256") != resolver.get("binary", {}).get("sha256")
        or binding.get("resolver_coordinate") != PARSER
        or binding.get("mode") != "admit-async"
        or binding.get("source_tree_sha256") != resolver.get("source_tree_sha256")
        or binding.get("surface_model_version") != SURFACE_MODEL_VERSION
    ):
        raise AdmissionReject("g9_0_pin_mismatch")
    artifacts = block.get("artifacts")
    if not isinstance(artifacts, list) or len(artifacts) != 4:
        raise AdmissionReject("resolver_manifest_invalid")
    roles = {entry.get("role") for entry in artifacts if isinstance(entry, dict)}
    if roles != {"a", "b", "c17", "moonbit"}:
        raise AdmissionReject("g9_0_abi_mismatch")
    canonical_sha: str | None = None
    canonical_len: int | None = None
    raw_seen: set[str] = set()
    declared_seen: set[str] = set()
    for entry in artifacts:
        role = entry.get("role")
        if (
            not isinstance(entry.get("language"), str)
            or not isinstance(entry.get("source"), str)
            or not entry["source"]
            or "/" in entry["source"]
            or "\\" in entry["source"]
            or not _hex64(entry.get("raw_sha256"))
            or not _hex64(entry.get("declared_sha256"))
            or not _hex64(entry.get("declaration_sha256"))
            or entry.get("declaration_sha256") != declaration["bytes_sha256"]
            or entry.get("surface_digest") != contract.get("expected_surface_digest")
            or not isinstance(entry.get("raw_size_bytes"), int)
            or not isinstance(entry.get("declared_size_bytes"), int)
            or entry["raw_size_bytes"] <= 0
            or entry["declared_size_bytes"] != entry["raw_size_bytes"] + declaration_size
            or entry["declared_size_bytes"] > manifest.get("limits", {}).get("component_size_limit_bytes", 0)
            or not _hex64(entry.get("canonical_payload_sha256"))
            or not isinstance(entry.get("canonical_payload_len"), int)
            or entry["canonical_payload_len"] <= 0
            or entry.get("async_function_count") != 7
            or entry.get("future_type_count") != 3
            or entry.get("stream_type_count") != 3
            or entry["raw_sha256"] in raw_seen
            or entry["declared_sha256"] in declared_seen
        ):
            raise AdmissionReject("g9_0_abi_mismatch")
        raw_seen.add(entry["raw_sha256"])
        declared_seen.add(entry["declared_sha256"])
        if canonical_sha is None:
            canonical_sha = entry["canonical_payload_sha256"]
            canonical_len = entry["canonical_payload_len"]
        elif (
            entry["canonical_payload_sha256"] != canonical_sha
            or entry["canonical_payload_len"] != canonical_len
        ):
            raise AdmissionReject("g9_0_abi_mismatch")
    bound = {
        "artifacts": block["artifacts"],
        "declaration": block["declaration"],
        "resolver_binding": block["resolver_binding"],
        "trusted_source": block["trusted_source"],
    }
    expected_set = sha256(
        json.dumps(bound, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    )
    if block.get("set_sha256") != expected_set:
        raise AdmissionReject("g9_0_pin_mismatch")
    return block


def qualified_artifact_record(
    artifact_digest: str, manifest: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Select the unique qualified record by full artifact SHA."""
    manifest = manifest or load_manifest()
    records = manifest.get("qualified_artifacts", {}).get("artifacts", [])
    matches = [entry for entry in records if entry.get("declared_sha256") == artifact_digest]
    if len(matches) != 1:
        raise AdmissionReject("artifact_not_qualified")
    return matches[0]


def _check_declaration_tail(
    record: dict[str, Any], component: bytes, declaration: dict[str, Any]
) -> None:
    """The four pinned artifacts are exactly raw bytes plus one appended section."""
    raw_size = record.get("raw_size_bytes")
    declared_size = record.get("declared_size_bytes")
    if (
        not isinstance(raw_size, int)
        or not isinstance(declared_size, int)
        or raw_size <= 0
        or declared_size <= raw_size
        or declared_size != len(component)
        or declared_size != raw_size + declaration.get("size_bytes", 0)
    ):
        raise AdmissionReject("declaration_tail_mismatch")
    raw = component[:raw_size]
    if sha256(raw) != record.get("raw_sha256"):
        raise AdmissionReject("raw_digest_mismatch")
    tail = component[raw_size:]
    section_id, cursor, _id_leb = _leb(tail, 0)
    size, cursor, _size_leb = _leb(tail, cursor)
    if section_id != 0 or cursor + size != len(tail):
        raise AdmissionReject("declaration_tail_mismatch")
    payload = tail[cursor : cursor + size]
    name_len, name_cursor, _name_leb = _leb(payload, 0)
    if name_cursor + name_len > len(payload):
        raise AdmissionReject("declaration_tail_mismatch")
    name = payload[name_cursor : name_cursor + name_len]
    data = payload[name_cursor + name_len :]
    if name != b"pgagent:component":
        raise AdmissionReject("declaration_tail_mismatch")
    if sha256(data) != record.get("declaration_sha256"):
        raise AdmissionReject("declaration_tail_mismatch")
    if sha256(data) != declaration.get("bytes_sha256"):
        raise AdmissionReject("declaration_tail_mismatch")
    if len(tail) != declaration.get("size_bytes"):
        raise AdmissionReject("declaration_tail_mismatch")


def check_qualified_facts(
    record: dict[str, Any],
    facts: dict[str, Any],
    component: bytes,
    identity: dict[str, Any],
    resolver_report: dict[str, Any],
) -> None:
    """Cross-check parsed facts, the resolver response and the appended tail."""
    declaration = identity["manifest"]["qualified_artifacts"].get("declaration", {})
    wit_raw = identity["wit_path"].read_bytes()
    expected_digest = resolver_report.get("expected_wit_source_digest")
    expected_sha = resolver_report.get("expected_wit_source_sha256")
    expected_size = resolver_report.get("expected_wit_size")
    if (
        not _hex64_string(expected_digest)
        or not _hex64_string(expected_sha)
        or not isinstance(expected_size, int)
        or expected_size != len(wit_raw)
        or expected_sha != sha256(wit_raw)
        or expected_digest != expected_wit_source_digest(wit_raw)
        or expected_digest != identity["expected_wit_source_digest"]
        or resolver_report.get("expected_surface_digest") != facts.get("surface_digest")
    ):
        raise AdmissionReject("resolver_output_unexpected")
    if (
        record.get("declared_sha256") != facts.get("artifact_digest")
        or record.get("surface_digest") != facts.get("surface_digest")
        or record.get("surface_digest") != identity["expected_surface_digest"]
        or record.get("canonical_payload_sha256") != facts.get("canonical_payload_sha256")
        or record.get("canonical_payload_len") != facts.get("canonical_payload_len")
        or record.get("declaration_sha256") != facts.get("declaration_sha256")
        or record.get("declaration_sha256") != declaration.get("bytes_sha256")
        or facts.get("expected_wit_source_digest") != expected_digest
        or facts.get("expected_contract_surface_digest") != identity["expected_surface_digest"]
        or facts.get("async_function_count") != record.get("async_function_count")
        or facts.get("future_type_count") != record.get("future_type_count")
        or facts.get("stream_type_count") != record.get("stream_type_count")
        or (facts.get("async_function_count"), facts.get("future_type_count"),
            facts.get("stream_type_count")) != (7, 3, 3)
    ):
        raise AdmissionReject("resolver_output_unexpected")
    _check_declaration_tail(record, component, declaration)


def _hex64_string(value: Any) -> bool:
    return isinstance(value, str) and HEX64.fullmatch(value) is not None


def qualified_artifact_digests(manifest: dict[str, Any] | None = None) -> tuple[str, ...]:
    manifest = manifest or load_manifest()
    block = manifest.get("qualified_artifacts", {})
    return tuple(entry["declared_sha256"] for entry in block.get("artifacts", []))


def assert_qualified_artifact(artifact_digest: str) -> None:
    if artifact_digest not in qualified_artifact_digests():
        raise AdmissionReject("artifact_not_qualified")


def _resolver_candidates() -> list[Path]:
    if not BUILD_CACHE.is_dir():
        return []
    found = sorted(BUILD_CACHE.glob(f"build-*/{RESOLVER_BINARY_NAME}"))
    return [path for path in found if path.is_file()]


def _resolver_binary(identity: dict[str, Any]) -> Path:
    """Internal loader; the caller must already hold a verified pin snapshot."""
    digest = identity["resolver_digest"]
    size = identity["resolver_size"]
    for candidate in _resolver_candidates():
        try:
            _assert_private_dir(candidate.parent)
            _assert_read_only_binary(candidate)
        except AdmissionReject:
            continue
        if sha256(candidate.read_bytes()) != digest:
            continue
        if size is not None and candidate.stat().st_size != size:
            continue
        return candidate
    raise AdmissionReject("resolver_binary_missing")


def resolver_binary() -> Path:
    """Trusted public entry: verify pins, then load the pinned binary only."""
    return _resolver_binary(verify_pins())


def _resolver_version(binary: Path, identity: dict[str, Any]) -> dict[str, Any]:
    _assert_trusted_path(binary)
    try:
        completed = subprocess.run(
            [str(binary), "version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
            env=_resolver_env(),
            cwd=str(PACKAGE_DIR),
        )
    except subprocess.TimeoutExpired as exc:
        raise AdmissionReject("resolver_timeout") from exc
    except UnicodeDecodeError as exc:
        raise AdmissionReject("resolver_result_invalid") from exc
    if completed.returncode != 0:
        raise AdmissionReject("resolver_execution_failed")
    try:
        version = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise AdmissionReject("resolver_result_invalid") from exc
    if not isinstance(version, dict):
        raise AdmissionReject("resolver_result_invalid")
    resolver = identity["resolver"]
    if (
        version.get("resolver") != RESOLVER_BINARY_NAME
        or version.get("profile_version") != PROFILE_ID
        or version.get("parser_coordinate") != PARSER
        or version.get("contract_id") != CONTRACT_ID
        or version.get("package") != PACKAGE
        or version.get("version") != VERSION
        or version.get("world") != WORLD
        or tuple(version.get("imports", [])) != IMPORTS
        or tuple(version.get("exports", [])) != EXPORTS
        or tuple(version.get("capabilities", [])) != CAPABILITIES
        or version.get("canonical_magic") != "V29ASYN"
        or version.get("surface_model_version") != SURFACE_MODEL_VERSION
        or version.get("cargo_lock_sha256") != resolver.get("cargo_lock_sha256")
        or version.get("wasmparser") != "0.264.0"
        or version.get("wit_parser") != "0.264.0"
    ):
        raise AdmissionReject("resolver_version_mismatch")
    domains = version.get("digest_domains", {})
    if (
        domains.get("surface") != "v29-wasm-async-admission-profile-v1/surface"
        or domains.get("expected_wit") != "v29-wasm-async-admission-profile-v1/expected-wit"
        or domains.get("section") != "v29-wasm-async-admission-profile-v1/section"
        or domains.get("admission_context") != "v29-wasm-async-admission-profile-v1/admission-context"
    ):
        raise AdmissionReject("resolver_version_mismatch")
    return version


def _resolver_env(build: bool = False) -> dict[str, str]:
    """Minimal child environment; no provider keys, PG* or credentials."""
    env = {
        "PATH": os.environ.get("PATH", ""),
        "LC_ALL": "C",
        "LANG": "C",
    }
    if build:
        env["HOME"] = os.environ.get("HOME", "")
        env["TMPDIR"] = os.environ.get("TMPDIR", tempfile.gettempdir())
        env["PYTHONDONTWRITEBYTECODE"] = "1"
    return {key: value for key, value in env.items() if value}


def _resolve_with_identity(component: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    if not isinstance(component, (bytes, bytearray)):
        raise AdmissionReject("resolver_result_invalid")
    component = bytes(component)
    if len(component) > BINARY_LIMIT:
        raise AdmissionReject("binary_size_limit")
    identity = verify_pins()
    binary = _resolver_binary(identity)
    _resolver_version(binary, identity)
    work = Path(tempfile.mkdtemp(prefix="v29-g9-async-admit-")).resolve()
    primary: BaseException | None = None
    try:
        if os.stat(work).st_mode & 0o077:
            raise AdmissionReject("resolver_permission_invalid")
        source = work / "component.wasm"
        descriptor = os.open(source, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(descriptor, component)
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        out_json = work / "resolve.json"
        try:
            completed = subprocess.run(
                [
                    str(binary),
                    "resolve",
                    "--mode",
                    "admit-async",
                    "--input",
                    str(source),
                    "--expected-wit",
                    str(identity["wit_path"]),
                    "--world",
                    WORLD,
                    "--profile",
                    PROFILE_ID,
                    "--out-json",
                    str(out_json),
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=120,
                env=_resolver_env(),
                cwd=str(work),
            )
        except subprocess.TimeoutExpired as exc:
            raise AdmissionReject("resolver_timeout") from exc
        except UnicodeDecodeError as exc:
            raise AdmissionReject("resolver_result_invalid") from exc
        try:
            document = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise AdmissionReject("resolver_result_invalid") from exc
        if not isinstance(document, dict):
            raise AdmissionReject("resolver_result_invalid")
        if completed.returncode != 0 or document.get("status") != "ok":
            reason = document.get("reason_code")
            if isinstance(reason, str) and reason in REJECTION_REASONS:
                raise AdmissionReject(reason)
            raise AdmissionReject("resolver_execution_failed")
        if (
            document.get("surface_digest") != identity["expected_surface_digest"]
            or document.get("expected_contract", {}).get("surface_match") is not True
            or document.get("binding_sufficient_for_admission") is not True
            or document.get("input_sha256") != sha256(component)
            or document.get("profile_version") != PROFILE_ID
            or document.get("binding", {}).get("package") != PACKAGE
            or document.get("binding", {}).get("package_version") != VERSION
            or document.get("binding", {}).get("world") != WORLD
        ):
            raise AdmissionReject("resolver_surface_mismatch")
        declaration = document.get("embedded_declaration", {})
        if not isinstance(declaration, dict) or declaration.get("surface_match") is not True:
            raise AdmissionReject("resolver_output_unexpected")
        declaration_sha = declaration.get("declaration_sha256")
        if not isinstance(declaration_sha, str) or HEX64.fullmatch(declaration_sha) is None:
            raise AdmissionReject("resolver_output_unexpected")
        surface = document.get("surface", {})
        if not isinstance(surface, dict):
            raise AdmissionReject("resolver_output_unexpected")
        expected = document.get("expected_contract")
        if not isinstance(expected, dict):
            raise AdmissionReject("resolver_output_unexpected")
        resolver_report = {
            "expected_wit_source_sha256": expected.get("expected_wit_source_sha256"),
            "expected_wit_source_digest": expected.get("expected_wit_source_digest"),
            "expected_wit_size": expected.get("expected_wit_size"),
            "expected_surface_digest": expected.get("surface_digest"),
        }
        facts = {
            "profile_id": PROFILE_ID,
            "contract_id": CONTRACT_ID,
            "surface_model_version": SURFACE_MODEL_VERSION,
            "surface_digest": document["surface_digest"],
            "expected_contract_surface_digest": identity["expected_surface_digest"],
            "expected_wit_source_digest": identity["expected_wit_source_digest"],
            "resolver_coordinate": PARSER,
            "resolver_digest": identity["resolver_digest"],
            "artifact_digest": sha256(component),
            "declaration_sha256": declaration_sha,
            "canonical_payload_sha256": document.get("canonical_payload_sha256"),
            "canonical_payload_len": document.get("canonical_payload_len"),
            "node_count": document.get("node_count"),
            "async_function_count": surface.get("async_function_count"),
            "future_type_count": surface.get("type_expression_counts", {}).get("future", 0),
            "stream_type_count": surface.get("type_expression_counts", {}).get("stream", 0),
            "binding": document.get("binding"),
        }
        _verify_pin_snapshot(identity, identity["snapshot"])
        _assert_read_only_binary(binary)
        _assert_private_dir(binary.parent)
        if sha256(binary.read_bytes()) != identity["resolver_digest"]:
            raise AdmissionReject("resolver_binary_digest_mismatch")
        return facts, identity, resolver_report
    except BaseException as exc:
        primary = exc
        raise
    finally:
        try:
            _cleanup_work(work)
        except AdmissionReject as cleanup_error:
            if primary is not None:
                primary.add_note(f"cleanup failed: {cleanup_error.reason}")
            else:
                raise


def _cleanup_work(work: Path) -> None:
    try:
        shutil.rmtree(work)
    except OSError as exc:
        raise AdmissionReject("resolver_cleanup_failed") from exc


def resolve_async(component: bytes) -> dict[str, Any]:
    """Trusted entry: pinned resolver -> derived async admission facts.

    The component bytes are the only caller input. The resolver path, expected
    WIT, profile and digests are fixed module constants / manifest values, and
    everything runs outside any database transaction. The returned mapping is a
    bounded facts view (not the resolver's full document).
    """
    facts, _identity, _report = _resolve_with_identity(component)
    return facts


def build_async_envelope(component: bytes) -> bytes:
    """Canonical 12-key admission envelope derived from pinned facts only.

    The component is always really parsed first (no whitelist shortcut); the
    same verified manifest snapshot then fixes the four-artifact allowlist.
    """
    facts, identity, resolver_report = _resolve_with_identity(component)
    record = qualified_artifact_record(facts["artifact_digest"], identity["manifest"])
    check_qualified_facts(record, facts, component, identity, resolver_report)
    return _envelope_from_facts(component, facts)


def registration_document(manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    """The 14-key canonical document for the SQL expected-contract register."""
    manifest = manifest or load_manifest()
    identity = verify_pins()
    document = {
        "contract_document_digest": identity["contract_document_digest"],
        "contract_id": CONTRACT_ID,
        "expected_surface_digest": identity["expected_surface_digest"],
        "expected_wit_source_digest": identity["expected_wit_source_digest"],
        "package": PACKAGE,
        "parser_coordinate": PARSER,
        "profile_id": PROFILE_ID,
        "resolver_coordinate": PARSER,
        "resolver_digest": identity["resolver_digest"],
        "schema_id": REGISTRATION_SCHEMA_ID,
        "surface_model_version": SURFACE_MODEL_VERSION,
        "v": 1,
        "version": VERSION,
        "world": WORLD,
    }
    if tuple(document) != REGISTRATION_KEYS:
        raise AdmissionReject("resolver_manifest_invalid")
    return document


def registration_bytes(manifest: dict[str, Any] | None = None) -> bytes:
    """Canonical registration bytes (sorted keys, no whitespace)."""
    return canonical_registration(registration_document(manifest))


def canonical_registration(document: dict[str, Any]) -> bytes:
    if tuple(document) != REGISTRATION_KEYS:
        raise AdmissionReject("resolver_manifest_invalid")
    return _canonical_text(document).encode()
