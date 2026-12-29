"""Layer-B helpers for wasm admission. No database import.

The SQL writer is the authority. These functions recompute the same digests
and rejection class so a gate can compare them without opening PostgreSQL.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import uuid
from typing import Any

PROFILE_ID = "v29-wasm-admission-profile-v1"
SCHEMA_ID = "v29-wasm-admission-declaration-v1"
PARSER = "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0"
CONTRACT_ID = "pgagent:fiber-core@1.0.0#fiber"
SECTION_DOMAIN = b"v29-wasm-admission-profile-v1/section"
CONTEXT_DOMAIN = b"v29-wasm-admission-profile-v1/admission-context"
WIT_DOMAIN = b"v29-wasm-admission-profile-v1/expected-wit"

# --- G7 host world (sync Host Import admission) -----------------------------
# A host artifact is a separate world with its own profile, digest domain and
# declaration shape. It is never admitted as a relaxed core artifact: core
# approvals, digests and contexts do not transfer.
HOST_PROFILE_ID = "v29-wasm-host-admission-profile-v1"
HOST_CONTRACT_ID = "pgagent:fiber-host@1.1.0#fiber"
HOST_SECTION_DOMAIN = b"v29-wasm-host-admission-profile-v1/section"
HOST_CONTEXT_DOMAIN = b"v29-wasm-host-admission-profile-v1/admission-context"
HOST_WIT_DOMAIN = b"v29-wasm-host-admission-profile-v1/expected-wit"
HOST_PACKAGE = "pgagent:fiber-host"
HOST_VERSION = "1.1.0"
HOST_WORLD = "fiber"
HOST_IMPORTS = ("invoke", "query")
HOST_EXPORTS = ("step",)
HOST_CAPABILITIES = ("invoke", "query")
BINARY_LIMIT = 65536
DECLARATION_LIMIT = 4096
COUNT_LIMIT = 64
STRING_LIMIT = 256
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
IDENT = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
VERSION = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


class AdmissionReject(Exception):
    def __init__(self, reason: str) -> None:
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


def admission_context_digest(
    profile_id: str = PROFILE_ID,
    schema_id: str = SCHEMA_ID,
    schema_version: int = 1,
    parser_coordinate: str = PARSER,
    surface_model_version: int = 1,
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


def expected_wit_source_digest(raw: bytes) -> str:
    return framed(WIT_DOMAIN, raw)


def host_expected_wit_source_digest(raw: bytes) -> str:
    return framed(HOST_WIT_DOMAIN, raw)


def host_admission_context_digest(
    profile_id: str = HOST_PROFILE_ID,
    schema_id: str = SCHEMA_ID,
    schema_version: int = 1,
    parser_coordinate: str = PARSER,
    surface_model_version: int = 1,
) -> str:
    parts = [HOST_CONTEXT_DOMAIN, b"\x00"]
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


def host_section_digest(key: str, records: list[bytes]) -> str:
    key_raw = key.encode()
    payload = [_u64(len(key_raw)), key_raw, _u32(len(records))]
    for record in records:
        payload.append(_u64(len(record)))
        payload.append(record)
    return framed(HOST_SECTION_DOMAIN, b"".join(payload))


def host_admission_id(context: str, artifact: str, contract_id: str = HOST_CONTRACT_ID) -> uuid.UUID:
    return uuid5_url(f"v29-wasm-admission:{context}:{artifact}:{contract_id}")


def host_rejection_id(
    context: str, artifact: str, reason: str, contract_id: str = HOST_CONTRACT_ID
) -> uuid.UUID:
    return uuid5_url(f"v29-wasm-rejection:{context}:{artifact}:{contract_id}:{reason}")


def section_digest(key: str, records: list[bytes]) -> str:
    key_raw = key.encode()
    payload = [_u64(len(key_raw)), key_raw, _u32(len(records))]
    for record in records:
        payload.append(_u64(len(record)))
        payload.append(record)
    return framed(SECTION_DOMAIN, b"".join(payload))


def uuid5_url(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, name)


def admission_id(context: str, artifact: str, contract_id: str) -> uuid.UUID:
    return uuid5_url(f"v29-wasm-admission:{context}:{artifact}:{contract_id}")


def rejection_id(context: str, artifact: str, contract_id: str, reason: str) -> uuid.UUID:
    return uuid5_url(f"v29-wasm-rejection:{context}:{artifact}:{contract_id}:{reason}")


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
    """Return (section id, original size leb, payload) for the outer component."""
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
    sections = top_level_sections(component)
    declarations: list[bytes] = []
    declaration_json: list[bytes] = []
    imports: list[bytes] = []
    exports: list[bytes] = []
    for section_id, size_leb, payload in sections:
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
        return "{" + ",".join(json.dumps(key) + ":" + _canonical_text(item) for key, item in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ",".join(_canonical_text(item) for item in value) + "]"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    raise AdmissionReject("noncanonical_encoding")


def _raw_span(text: str, key: str) -> bytes:
    token = json.dumps(key) + ":"
    start = text.find(token)
    if start < 0:
        raise AdmissionReject("missing_field")
    return text[start + len(token) :].encode()


def _array_span(text: str, key: str) -> bytes:
    rest = _raw_span(text, key).decode()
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


def parse_declaration(payload: bytes) -> tuple[dict[str, Any], str]:
    """Core declaration: profile `v29-wasm-admission-profile-v1`."""
    return parse_declaration_for(payload, PROFILE_ID, "core")


def parse_host_declaration(payload: bytes) -> tuple[dict[str, Any], str]:
    """Host declaration: profile `v29-wasm-host-admission-profile-v1`."""
    return parse_declaration_for(payload, HOST_PROFILE_ID, "host")


def parse_declaration_for(
    payload: bytes, profile_id: str, contract: str
) -> tuple[dict[str, Any], str]:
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
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AdmissionReject("noncanonical_encoding") from exc
    if not isinstance(document, dict):
        raise AdmissionReject("invalid_type")
    if _duplicate_key(text):
        raise AdmissionReject("duplicate_key")
    canonical = _canonical_text(document)
    if canonical.encode() != payload:
        raise AdmissionReject("noncanonical_encoding")
    if tuple(document) != ROOT_KEYS:
        unknown = [key for key in document if key not in ROOT_KEYS]
        if unknown:
            raise AdmissionReject("unknown_field")
        raise AdmissionReject("missing_field")
    if document["schema"] != SCHEMA_ID:
        raise AdmissionReject("schema_mismatch")
    if document["schema_version"] != 1:
        raise AdmissionReject("schema_version_unsupported")
    if document["profile"] != profile_id:
        raise AdmissionReject("unsupported_profile")
    component = document["component"]
    if not isinstance(component, dict) or tuple(component) != COMPONENT_KEYS:
        raise AdmissionReject("invalid_component_identity")
    package = component["package"]
    version = component["version"]
    world = component["world"]
    if not isinstance(package, str) or not isinstance(version, str) or not isinstance(world, str):
        raise AdmissionReject("invalid_component_identity")
    if ":" not in package:
        raise AdmissionReject("invalid_component_identity")
    namespace, name = package.split(":", 1)
    if IDENT.fullmatch(namespace) is None or IDENT.fullmatch(name) is None or VERSION.fullmatch(version) is None or IDENT.fullmatch(world) is None:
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
            if not isinstance(item, str) or item == "" or any(ord(char) < 32 for char in item):
                raise AdmissionReject("invalid_string")
            if len(item.encode()) > STRING_LIMIT:
                raise AdmissionReject("string_size_limit")
            seen.append(item)
        if seen != sorted(seen):
            raise AdmissionReject("noncanonical_array_order")
        if len(seen) != len(set(seen)):
            raise AdmissionReject("duplicate_entry")
    if contract == "host":
        if package != HOST_PACKAGE or version != HOST_VERSION or world != HOST_WORLD:
            raise AdmissionReject("invalid_component_identity")
        if document["imports"] != list(HOST_IMPORTS):
            raise AdmissionReject("imports_mismatch")
        if document["exports"] != list(HOST_EXPORTS):
            raise AdmissionReject("exports_mismatch")
        if document["capabilities"] != list(HOST_CAPABILITIES):
            raise AdmissionReject("capabilities_mismatch")
        return document, text
    if document["capabilities"]:
        raise AdmissionReject("capabilities_not_empty")
    if package != "pgagent:fiber-core" or version != "1.0.0" or world != "fiber":
        raise AdmissionReject("invalid_component_identity")
    if document["imports"]:
        raise AdmissionReject("imports_mismatch")
    if document["exports"] != ["step"]:
        raise AdmissionReject("exports_mismatch")
    return document, text


def _duplicate_key(text: str) -> bool:
    """Reject a repeated key in one object. The schema has no nested ambiguity."""
    scanner = re.compile(r'"((?:\\.|[^"\\])*)"\s*:')
    for match in re.finditer(r"\{[^{}]*\}", text):
        keys = scanner.findall(match.group(0))
        if len(keys) != len(set(keys)):
            return True
    return False


def section_digests(component: bytes, declaration_text: str) -> dict[str, str]:
    _json, declarations, imports, exports = component_facts(component)
    return {
        "capabilities": section_digest("capabilities", [_array_span(declaration_text, "capabilities")]),
        "exports": section_digest("exports", exports),
        "imports": section_digest("imports", imports),
        "pgagent_component": section_digest("pgagent_component", declarations),
    }


def host_section_digests(component: bytes, declaration_text: str) -> dict[str, str]:
    _json, declarations, imports, exports = component_facts(component)
    return {
        "capabilities": host_section_digest(
            "capabilities", [_array_span(declaration_text, "capabilities")]
        ),
        "exports": host_section_digest("exports", exports),
        "imports": host_section_digest("imports", imports),
        "pgagent_component": host_section_digest("pgagent_component", declarations),
    }


def inspect_host(component: bytes) -> dict[str, Any]:
    """Host artifact facts. Rejects core declarations and core shapes."""
    if len(component) > BINARY_LIMIT:
        raise AdmissionReject("binary_size_limit")
    declaration_json, _records, _imports, _exports = component_facts(component)
    document, text = parse_host_declaration(declaration_json)
    return {
        "declaration": document,
        "text": text,
        "section_digests": host_section_digests(component, text),
        "artifact_digest": sha256(component),
        "abi_coordinate": (
            document["component"]["package"]
            + "@"
            + document["component"]["version"]
            + "#"
            + document["component"]["world"]
        ),
        "imports": list(HOST_IMPORTS),
        "exports": list(HOST_EXPORTS),
        "capabilities": list(HOST_CAPABILITIES),
    }


def build_host_envelope(
    component: bytes,
    *,
    artifact_digest: str | None = None,
    surface_digest: str,
    resolver_digest: str,
    parser_coordinate: str = PARSER,
    resolver_coordinate: str = PARSER,
    expected_contract_id: str = HOST_CONTRACT_ID,
) -> bytes:
    """Canonical admission envelope for a host artifact.

    The envelope key set is identical to the core envelope; only the profile
    and the expected contract identity differ. A host artifact can therefore
    never be submitted through the core expectation, and vice versa.
    """
    document = {
        "artifact_b64": base64.b64encode(component).decode("ascii"),
        "artifact_digest": artifact_digest if artifact_digest is not None else sha256(component),
        "expected_contract_id": expected_contract_id,
        "parser_coordinate": parser_coordinate,
        "profile_id": HOST_PROFILE_ID,
        "resolver_coordinate": resolver_coordinate,
        "resolver_digest": resolver_digest,
        "schema_id": SCHEMA_ID,
        "schema_version": 1,
        "surface_digest": surface_digest,
        "surface_model_version": 1,
        "v": 1,
    }
    return canonical_envelope(document)


def inspect(component: bytes) -> dict[str, Any]:
    if len(component) > BINARY_LIMIT:
        raise AdmissionReject("binary_size_limit")
    declaration_json, _records, _imports, _exports = component_facts(component)
    document, text = parse_declaration(declaration_json)
    return {
        "declaration": document,
        "text": text,
        "section_digests": section_digests(component, text),
        "artifact_digest": sha256(component),
        "abi_coordinate": (
            document["component"]["package"]
            + "@"
            + document["component"]["version"]
            + "#"
            + document["component"]["world"]
        ),
    }


def canonical_envelope(document: dict[str, Any]) -> bytes:
    if tuple(document) != ENVELOPE_KEYS:
        raise AdmissionReject("malformed_envelope")
    return _canonical_text(document).encode()


def build_envelope(
    component: bytes,
    *,
    artifact_digest: str | None = None,
    surface_digest: str,
    resolver_digest: str,
    parser_coordinate: str = PARSER,
    resolver_coordinate: str = PARSER,
    expected_contract_id: str = CONTRACT_ID,
) -> bytes:
    document = {
        "artifact_b64": base64.b64encode(component).decode("ascii"),
        "artifact_digest": artifact_digest if artifact_digest is not None else sha256(component),
        "expected_contract_id": expected_contract_id,
        "parser_coordinate": parser_coordinate,
        "profile_id": PROFILE_ID,
        "resolver_coordinate": resolver_coordinate,
        "resolver_digest": resolver_digest,
        "schema_id": SCHEMA_ID,
        "schema_version": 1,
        "surface_digest": surface_digest,
        "surface_model_version": 1,
        "v": 1,
    }
    return canonical_envelope(document)


def append_custom_section(component: bytes, name: str, data: bytes) -> bytes:
    name_raw = name.encode()
    payload = _leb_encode(len(name_raw)) + name_raw + data
    return component + bytes([0]) + _leb_encode(len(payload)) + payload


def _leb_encode(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)
