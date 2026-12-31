// Implemented catalog identity for repoprompt-tool-framed-json@1.
//
// implemented_catalog_digest pins exactly what this artifact implements:
// protocol id, catalog version, and one canonical descriptor per tool
// (slot, side-effect class, closed argument schema, closed result fields).
// source_catalog_digest / effective_catalog_digest are V29-side concepts and
// are deliberately absent here.

import Darwin

func framingDocument() -> JSONValue {
    jsonObject([
        ("error_frame_request_id", jsonString("null_when_unparseable")),
        ("header_bytes", jsonInt(4)),
        ("length_encoding", jsonString("big_endian_uint32")),
        ("payload_encoding", jsonString("utf8_canonical_json")),
        ("stdout", jsonString("frames_only")),
    ])
}

func limitsDocument() -> JSONValue {
    jsonObject([
        ("max_content_bytes", jsonInt(MAX_CONTENT_BYTES)),
        ("max_file_bytes", jsonInt(MAX_FILE_BYTES)),
        ("max_request_bytes", jsonInt(MAX_REQUEST_BYTES)),
        ("max_response_bytes", jsonInt(MAX_RESPONSE_BYTES)),
        ("max_symbols", jsonInt(MAX_SYMBOLS)),
        ("max_wall_ms", jsonInt(MAX_WALL_MS)),
    ])
}

let READ_FILE_RESULT_FIELDS: [String] = [
    "bytes_returned", "content", "file_sha256", "limit", "line_truncated",
    "next_offset", "offset", "path", "returned_lines", "total_lines", "truncated",
]

let CODE_STRUCTURE_RESULT_FIELDS: [String] = [
    "comment_lines", "comments", "counts", "file_sha256", "language", "line_count",
    "path", "scan", "symbol_count", "symbols", "truncated",
]

private func readFileDescriptor() -> JSONValue {
    jsonObject([
        ("arguments", jsonObject([
            ("additional_properties", jsonBool(false)),
            ("optional", jsonObject([
                ("limit", jsonObject([("maximum", jsonInt(2_000)), ("minimum", jsonInt(1)), ("type", jsonString("integer"))])),
                ("offset", jsonObject([("minimum", jsonInt(1)), ("type", jsonString("integer"))])),
            ])),
            ("required", jsonArray([jsonString("path")])),
            ("type", jsonString("object")),
        ])),
        ("name", jsonString("read_file")),
        ("result", jsonObject([
            ("additional_properties", jsonBool(false)),
            ("fields", jsonArray(READ_FILE_RESULT_FIELDS.map(jsonString))),
            ("type", jsonString("object")),
        ])),
        ("side_effect", jsonString("none")),
        ("slot", jsonString("slot:tools:repo_read_file")),
    ])
}

private func codeStructureDescriptor() -> JSONValue {
    jsonObject([
        ("arguments", jsonObject([
            ("additional_properties", jsonBool(false)),
            ("optional", jsonObject([])),
            ("required", jsonArray([jsonString("path")])),
            ("type", jsonString("object")),
        ])),
        ("name", jsonString("get_code_structure")),
        ("result", jsonObject([
            ("additional_properties", jsonBool(false)),
            ("fields", jsonArray(CODE_STRUCTURE_RESULT_FIELDS.map(jsonString))),
            ("type", jsonString("object")),
        ])),
        ("side_effect", jsonString("none")),
        ("slot", jsonString("slot:tools:repo_get_code_structure")),
    ])
}

func toolDescriptors() -> [JSONValue] {
    [readFileDescriptor(), codeStructureDescriptor()]
}

func toolNames() -> [String] {
    ["get_code_structure", "read_file"]
}

func catalogDocument() -> JSONValue {
    jsonObject([
        ("catalog_version", jsonString("1")),
        ("protocol", jsonString(PROTOCOL_ID)),
        ("tools", jsonArray(toolDescriptors())),
    ])
}

func implementedCatalogDigest() -> String {
    digestString(canonicalJSON(catalogDocument()))
}

func protocolDocument() -> JSONValue {
    jsonObject([
        ("error_codes", jsonArray(PROTOCOL_ERROR_CODES.sorted().map(jsonString))),
        ("framing", framingDocument()),
        ("id", jsonString(PROTOCOL_ID)),
        ("limits", limitsDocument()),
        ("version", jsonInt(PROTOCOL_VERSION)),
    ])
}

func protocolDigest() -> String {
    digestString(canonicalJSON(protocolDocument()))
}

func toolEntryValues() -> [JSONValue] {
    toolDescriptors().map { descriptor in
        let name = descriptor.field("name")?.stringValue ?? ""
        return jsonObject([
            ("descriptor", descriptor),
            ("name", jsonString(name)),
            ("schema_digest", jsonString(digestString(canonicalJSON(descriptor)))),
        ])
    }
}

func artifactPlatform() -> String {
    #if arch(arm64)
    return "macos-arm64"
    #elseif arch(x86_64)
    return "macos-x86_64"
    #else
    return "unknown"
    #endif
}
