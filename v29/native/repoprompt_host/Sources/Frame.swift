// Framing, limits and the single stdout write path for
// repoprompt-tool-framed-json@1.
//
// Wire format: 4-byte big-endian unsigned length prefix, then exactly that many
// bytes of UTF-8 canonical JSON. stdout carries frames only; stderr carries
// bounded, redacted diagnostic codes only.

import Darwin

let PROTOCOL_ID = "repoprompt-tool-framed-json@1"
let PROTOCOL_VERSION: Int64 = 1
let HOST_ARTIFACT_NAME = "repoprompt-tool-host"

/// Requests are rejected from the length prefix alone, before any allocation.
let MAX_REQUEST_BYTES = 65_536
/// Hard ceiling for an outgoing frame; enforced at the single write point.
let MAX_RESPONSE_BYTES = 262_144
/// Declared wall-time ceiling per call. N0 does not preempt; N2 owns deadlines.
let MAX_WALL_MS = 30_000
/// read_file content budget (leaves headroom for the JSON envelope).
let MAX_CONTENT_BYTES = 196_608
/// Largest file the host will read for either tool.
let MAX_FILE_BYTES = 4_194_304
let MAX_SYMBOLS = 200
let MAX_COMMENTS = 100
let MAX_STDERR_BYTES = 4_096

/// Complete, sorted set of error codes this host can emit. It is part of the
/// protocol digest, so adding a code changes the digest and must update
/// manifest.json.
let PROTOCOL_ERROR_CODES: [String] = [
    "artifact_digest_mismatch",
    "catalog_digest_mismatch",
    "duplicate_key",
    "empty_frame",
    "file_too_large",
    "frame_too_large",
    "handshake_already_done",
    "handshake_required",
    "internal_error",
    "invalid_arguments",
    "invalid_identity",
    "invalid_json",
    "invalid_request",
    "invalid_utf8",
    "non_canonical_json",
    "not_utf8_text",
    "number_not_integer",
    "offset_out_of_range",
    "path_absolute",
    "path_invalid",
    "path_not_found",
    "path_not_regular",
    "path_symlink",
    "path_traversal",
    "path_unreadable",
    "protocol_digest_mismatch",
    "protocol_mismatch",
    "response_too_large",
    "root_not_absolute",
    "root_not_directory",
    "root_symlink",
    "root_unavailable",
    "short_frame",
    "unexpected_field",
    "unexpected_kind",
    "unknown_tool",
    "unsupported_protocol_version",
]

enum ReadOutcome {
    case ok([UInt8])
    case eof
    case short
}

private var stderrBytesWritten = 0

/// Redacted, bounded diagnostics: a fixed prefix plus one protocol code.
/// Never contains paths, arguments, file content or serialized JSON.
func logCode(_ code: String) {
    guard stderrBytesWritten < MAX_STDERR_BYTES else { return }
    let line = Array("host: \(code)\n".utf8)
    guard stderrBytesWritten + line.count <= MAX_STDERR_BYTES else { return }
    stderrBytesWritten += line.count
    var written = 0
    while written < line.count {
        let result = line.withUnsafeBytes { buffer -> Int in
            guard let base = buffer.baseAddress else { return -1 }
            return Darwin.write(2, base.advanced(by: written), line.count - written)
        }
        if result <= 0 {
            if result < 0 && errno == EINTR { continue }
            return
        }
        written += result
    }
}

func writeAll(_ bytes: [UInt8]) -> Bool {
    var written = 0
    while written < bytes.count {
        let result = bytes.withUnsafeBytes { buffer -> Int in
            guard let base = buffer.baseAddress else { return -1 }
            return Darwin.write(1, base.advanced(by: written), bytes.count - written)
        }
        if result <= 0 {
            if result < 0 && errno == EINTR { continue }
            return false
        }
        written += result
    }
    return true
}

func readExact(_ count: Int) -> ReadOutcome {
    if count == 0 { return .ok([]) }
    var buffer = [UInt8](repeating: 0, count: count)
    var obtained = 0
    while obtained < count {
        let result = buffer.withUnsafeMutableBytes { raw -> Int in
            guard let base = raw.baseAddress else { return -1 }
            return Darwin.read(0, base.advanced(by: obtained), count - obtained)
        }
        if result == 0 { return obtained == 0 ? .eof : .short }
        if result < 0 {
            if errno == EINTR { continue }
            return obtained == 0 ? .eof : .short
        }
        obtained += result
    }
    return .ok(buffer)
}

func encodeFrame(_ payload: [UInt8]) -> [UInt8] {
    let length = UInt32(payload.count)
    var out: [UInt8] = [
        UInt8((length >> 24) & 0xFF),
        UInt8((length >> 16) & 0xFF),
        UInt8((length >> 8) & 0xFF),
        UInt8(length & 0xFF),
    ]
    out.append(contentsOf: payload)
    return out
}

enum FrameWriteResult {
    case written
    case tooLarge
    case failed
}

/// The only place a frame leaves the process. Enforces MAX_RESPONSE_BYTES.
func writeFrame(_ value: JSONValue) -> FrameWriteResult {
    let payload = canonicalJSON(value)
    if payload.count > MAX_RESPONSE_BYTES { return .tooLarge }
    return writeAll(encodeFrame(payload)) ? .written : .failed
}

/// A fallback envelope that is guaranteed to fit: used when the real response
/// would exceed MAX_RESPONSE_BYTES.
func oversizeEnvelope(requestId: String?, callId: String?, wallMs: Int) -> JSONValue {
    jsonObject([
        ("call_id", callId.map { jsonString($0) } ?? .null),
        ("error", jsonObject([("code", jsonString("response_too_large"))])),
        ("kind", jsonString("response")),
        ("protocol", jsonString(PROTOCOL_ID)),
        ("request_id", requestId.map { jsonString($0) } ?? .null),
        ("status", jsonString("error")),
        ("tool", .null),
        ("usage", jsonObject([("calls", jsonInt(1)), ("wall_ms", jsonInt(wallMs))])),
        ("v", jsonInt(PROTOCOL_VERSION)),
    ])
}

func errorEnvelope(
    requestId: String?,
    callId: String?,
    tool: String?,
    code: String,
    wallMs: Int
) -> JSONValue {
    jsonObject([
        ("call_id", callId.map { jsonString($0) } ?? .null),
        ("error", jsonObject([("code", jsonString(code))])),
        ("kind", jsonString("response")),
        ("protocol", jsonString(PROTOCOL_ID)),
        ("request_id", requestId.map { jsonString($0) } ?? .null),
        ("status", jsonString("error")),
        ("tool", tool.map { jsonString($0) } ?? .null),
        ("usage", jsonObject([("calls", jsonInt(1)), ("wall_ms", jsonInt(wallMs))])),
        ("v", jsonInt(PROTOCOL_VERSION)),
    ])
}

func okEnvelope(
    requestId: String,
    callId: String,
    tool: String,
    result: JSONValue,
    wallMs: Int
) -> JSONValue {
    jsonObject([
        ("call_id", jsonString(callId)),
        ("kind", jsonString("response")),
        ("protocol", jsonString(PROTOCOL_ID)),
        ("request_id", jsonString(requestId)),
        ("result", result),
        ("status", jsonString("ok")),
        ("tool", jsonString(tool)),
        ("usage", jsonObject([("calls", jsonInt(1)), ("wall_ms", jsonInt(wallMs))])),
        ("v", jsonInt(PROTOCOL_VERSION)),
    ])
}

func monotonicMilliseconds() -> Double {
    var spec = timespec()
    clock_gettime(CLOCK_MONOTONIC, &spec)
    return Double(spec.tv_sec) * 1000.0 + Double(spec.tv_nsec) / 1_000_000.0
}

func elapsedMilliseconds(since start: Double) -> Int {
    let delta = monotonicMilliseconds() - start
    if delta <= 0 { return 0 }
    return Int(delta.rounded(.down))
}
