// repoprompt-tool-host: a minimal, host-owned, read-only stdio tool host.
//
// Usage: repoprompt-tool-host --root <absolute-directory>
//
// No PATH lookup, no shell, no child processes, no sockets, no environment
// reads, no writes: the only descriptors this process opens are the fixture
// root (O_RDONLY|O_DIRECTORY) and files below it (O_RDONLY|O_NOFOLLOW), plus
// stdin/stdout/stderr.
//
// Exit codes:
//   0  clean EOF on stdin
//   10 framing is unrecoverable (empty, oversized or truncated frame)
//   11 usage/root/self-identity failure
//   12 internal invariant failure
//   13 handshake `require` digest mismatch (pinned identity rejected)

import Darwin

let EXIT_CLEAN: Int32 = 0
let EXIT_FRAMING: Int32 = 10
let EXIT_USAGE: Int32 = 11
let EXIT_INTERNAL: Int32 = 12
let EXIT_HANDSHAKE_PIN: Int32 = 13

struct HostState {
    var handshaked = false
    var calls = 0
}

struct ArgumentFailure: Error {
    let code: String
    let detail: JSONValue?
}

func isValidIdentity(_ text: String) -> Bool {
    if text.isEmpty || text.utf8.count > 128 { return false }
    for scalar in text.unicodeScalars {
        let value = scalar.value
        let allowed = (value >= 0x61 && value <= 0x7A)
            || (value >= 0x41 && value <= 0x5A)
            || (value >= 0x30 && value <= 0x39)
            || value == 0x2E || value == 0x5F || value == 0x3A || value == 0x2F || value == 0x2D
        if !allowed { return false }
    }
    return true
}

/// Only lowercase protocol tokens are echoed back into error details, so an
/// attacker-controlled string can never reach the wire via a diagnostic.
func safeToken(_ text: String) -> String? {
    if text.isEmpty || text.utf8.count > 32 { return nil }
    for scalar in text.unicodeScalars {
        let value = scalar.value
        let allowed = (value >= 0x61 && value <= 0x7A) || value == 0x5F
        if !allowed { return nil }
    }
    return text
}

func isValidDigest(_ text: String) -> Bool {
    if !text.hasPrefix("sha256:") { return false }
    let hex = text.dropFirst("sha256:".count)
    if hex.utf8.count != 64 { return false }
    for scalar in hex.unicodeScalars {
        let value = scalar.value
        let allowed = (value >= 0x30 && value <= 0x39) || (value >= 0x61 && value <= 0x66)
        if !allowed { return false }
    }
    return true
}

func firstExtraKey(_ value: JSONValue, allowed: Set<String>) -> String? {
    guard case let .object(pairs) = value else { return nil }
    for pair in pairs where !allowed.contains(pair.key) {
        return pair.key
    }
    return nil
}

func emit(_ envelope: JSONValue, requestId: String?, callId: String?, started: Double) {
    switch writeFrame(envelope) {
    case .written:
        return
    case .tooLarge:
        _ = writeFrame(
            oversizeEnvelope(
                requestId: requestId,
                callId: callId,
                wallMs: elapsedMilliseconds(since: started)
            )
        )
    case .failed:
        exit(EXIT_CLEAN)
    }
}

func emitError(
    requestId: String?,
    callId: String?,
    tool: String?,
    code: String,
    detail: JSONValue?,
    started: Double
) {
    logCode(code)
    var pairs: [(String, JSONValue)] = [("code", jsonString(code))]
    if let detail { pairs.append(("detail", detail)) }
    let envelope = jsonObject([
        ("call_id", callId.map { jsonString($0) } ?? .null),
        ("error", jsonObject(pairs)),
        ("kind", jsonString("response")),
        ("protocol", jsonString(PROTOCOL_ID)),
        ("request_id", requestId.map { jsonString($0) } ?? .null),
        ("status", jsonString("error")),
        ("tool", tool.map { jsonString($0) } ?? .null),
        ("usage", jsonObject([("calls", jsonInt(1)), ("wall_ms", jsonInt(elapsedMilliseconds(since: started)))])),
        ("v", jsonInt(PROTOCOL_VERSION)),
    ])
    emit(envelope, requestId: requestId, callId: callId, started: started)
}

func handshakeEnvelope(requestId: String, artifactDigest: String, artifactSize: Int, started: Double) -> JSONValue {
    jsonObject([
        ("artifact", jsonObject([
            ("artifact_digest", jsonString(artifactDigest)),
            ("name", jsonString(HOST_ARTIFACT_NAME)),
            ("platform", jsonString(artifactPlatform())),
            ("size_bytes", jsonInt(artifactSize)),
        ])),
        ("error_codes", jsonArray(PROTOCOL_ERROR_CODES.sorted().map(jsonString))),
        ("framing", framingDocument()),
        ("implemented_catalog_digest", jsonString(implementedCatalogDigest())),
        ("kind", jsonString("handshake")),
        ("limits", limitsDocument()),
        ("protocol", jsonString(PROTOCOL_ID)),
        ("protocol_digest", jsonString(protocolDigest())),
        ("request_id", jsonString(requestId)),
        ("status", jsonString("ok")),
        ("tools", jsonArray(toolEntryValues())),
        ("usage", jsonObject([("calls", jsonInt(0)), ("wall_ms", jsonInt(elapsedMilliseconds(since: started)))])),
        ("v", jsonInt(PROTOCOL_VERSION)),
    ])
}

func validateReadFileArguments(_ arguments: JSONValue) throws -> (path: String, offset: Int, limit: Int) {
    if let extra = firstExtraKey(arguments, allowed: ["path", "offset", "limit"]) {
        throw ArgumentFailure(code: "unexpected_field", detail: safeToken(extra).map { jsonObject([("field", jsonString($0))]) })
    }
    guard let path = arguments.field("path")?.stringValue else {
        throw ArgumentFailure(code: "invalid_arguments", detail: jsonObject([("field", jsonString("path"))]))
    }
    if path.isEmpty || path.utf8.count > 4_096 {
        throw ArgumentFailure(code: "invalid_arguments", detail: jsonObject([("field", jsonString("path"))]))
    }
    var offset = 1
    if let value = arguments.field("offset") {
        guard let number = value.intValue, number >= 1, number <= 1_000_000 else {
            throw ArgumentFailure(code: "invalid_arguments", detail: jsonObject([("field", jsonString("offset"))]))
        }
        offset = Int(number)
    }
    var limit = 200
    if let value = arguments.field("limit") {
        guard let number = value.intValue, number >= 1, number <= 2_000 else {
            throw ArgumentFailure(code: "invalid_arguments", detail: jsonObject([("field", jsonString("limit"))]))
        }
        limit = Int(number)
    }
    return (path, offset, limit)
}

func validateCodeStructureArguments(_ arguments: JSONValue) throws -> String {
    if let extra = firstExtraKey(arguments, allowed: ["path"]) {
        throw ArgumentFailure(code: "unexpected_field", detail: safeToken(extra).map { jsonObject([("field", jsonString($0))]) })
    }
    guard let path = arguments.field("path")?.stringValue else {
        throw ArgumentFailure(code: "invalid_arguments", detail: jsonObject([("field", jsonString("path"))]))
    }
    if path.isEmpty || path.utf8.count > 4_096 {
        throw ArgumentFailure(code: "invalid_arguments", detail: jsonObject([("field", jsonString("path"))]))
    }
    return path
}

func handleHandshake(
    _ value: JSONValue,
    requestId: String,
    artifactDigest: String,
    artifactSize: Int,
    state: inout HostState,
    started: Double
) -> Int32? {
    if let extra = firstExtraKey(value, allowed: ["protocol", "kind", "request_id", "require"]) {
        emitError(
            requestId: requestId, callId: nil, tool: nil, code: "unexpected_field",
            detail: safeToken(extra).map { jsonObject([("field", jsonString($0))]) }, started: started
        )
        return nil
    }
    if state.handshaked {
        emitError(requestId: requestId, callId: nil, tool: nil, code: "handshake_already_done", detail: nil, started: started)
        return nil
    }
    if let requirement = value.field("require") {
        guard case let .object(pairs) = requirement else {
            emitError(requestId: requestId, callId: nil, tool: nil, code: "invalid_request", detail: nil, started: started)
            return nil
        }
        for pair in pairs {
            guard let expected = pair.value.stringValue, isValidDigest(expected) else {
                emitError(requestId: requestId, callId: nil, tool: nil, code: "invalid_request", detail: nil, started: started)
                return nil
            }
            let actual: String
            let mismatchCode: String
            switch pair.key {
            case "artifact_digest":
                actual = artifactDigest
                mismatchCode = "artifact_digest_mismatch"
            case "implemented_catalog_digest":
                actual = implementedCatalogDigest()
                mismatchCode = "catalog_digest_mismatch"
            case "protocol_digest":
                actual = protocolDigest()
                mismatchCode = "protocol_digest_mismatch"
            default:
                emitError(
                    requestId: requestId, callId: nil, tool: nil, code: "unexpected_field",
                    detail: safeToken(pair.key).map { jsonObject([("field", jsonString($0))]) }, started: started
                )
                return nil
            }
            if expected != actual {
                emitError(requestId: requestId, callId: nil, tool: nil, code: mismatchCode, detail: nil, started: started)
                return EXIT_HANDSHAKE_PIN
            }
        }
    }
    state.handshaked = true
    emit(
        handshakeEnvelope(
            requestId: requestId,
            artifactDigest: artifactDigest,
            artifactSize: artifactSize,
            started: started
        ),
        requestId: requestId,
        callId: nil,
        started: started
    )
    return nil
}

func handleRequest(
    _ value: JSONValue,
    requestId: String,
    gate: RootGate,
    state: inout HostState,
    started: Double
) -> Int32? {
    if let extra = firstExtraKey(value, allowed: ["protocol", "kind", "request_id", "call_id", "tool", "arguments"]) {
        emitError(
            requestId: requestId, callId: nil, tool: nil, code: "unexpected_field",
            detail: safeToken(extra).map { jsonObject([("field", jsonString($0))]) }, started: started
        )
        return nil
    }
    guard let callId = value.field("call_id")?.stringValue, isValidIdentity(callId) else {
        emitError(requestId: requestId, callId: nil, tool: nil, code: "invalid_identity", detail: nil, started: started)
        return nil
    }
    guard state.handshaked else {
        emitError(requestId: requestId, callId: callId, tool: nil, code: "handshake_required", detail: nil, started: started)
        return nil
    }
    guard let tool = value.field("tool")?.stringValue else {
        emitError(requestId: requestId, callId: callId, tool: nil, code: "invalid_request", detail: nil, started: started)
        return nil
    }
    guard toolNames().contains(tool) else {
        emitError(
            requestId: requestId, callId: callId, tool: nil, code: "unknown_tool",
            detail: safeToken(tool).map { jsonObject([("tool", jsonString($0))]) }, started: started
        )
        return nil
    }
    guard let arguments = value.field("arguments"), case .object = arguments else {
        emitError(requestId: requestId, callId: callId, tool: tool, code: "invalid_arguments", detail: nil, started: started)
        return nil
    }

    state.calls += 1
    do {
        let result: JSONValue
        switch tool {
        case "read_file":
            let validated = try validateReadFileArguments(arguments)
            result = try readFileResult(gate: gate, path: validated.path, offset: validated.offset, limit: validated.limit)
        default:
            let path = try validateCodeStructureArguments(arguments)
            result = try codeStructureResult(gate: gate, path: path)
        }
        emit(
            okEnvelope(
                requestId: requestId,
                callId: callId,
                tool: tool,
                result: result,
                wallMs: elapsedMilliseconds(since: started)
            ),
            requestId: requestId,
            callId: callId,
            started: started
        )
        return nil
    } catch let failure as ArgumentFailure {
        emitError(requestId: requestId, callId: callId, tool: tool, code: failure.code, detail: failure.detail, started: started)
        return nil
    } catch let failure as ToolFailure {
        emitError(requestId: requestId, callId: callId, tool: tool, code: failure.code, detail: nil, started: started)
        return nil
    } catch let failure as PathFailure {
        emitError(requestId: requestId, callId: callId, tool: tool, code: errorCode(for: failure), detail: nil, started: started)
        return nil
    } catch {
        emitError(requestId: requestId, callId: callId, tool: tool, code: "internal_error", detail: nil, started: started)
        return nil
    }
}

func handleFrame(_ payload: [UInt8], gate: RootGate, artifactDigest: String, artifactSize: Int, state: inout HostState) -> Int32? {
    let started = monotonicMilliseconds()
    guard String(validating: payload, as: UTF8.self) != nil else {
        emitError(requestId: nil, callId: nil, tool: nil, code: "invalid_utf8", detail: nil, started: started)
        return nil
    }

    var parser = JSONParser(payload)
    let value: JSONValue
    do {
        value = try parser.parseDocument()
    } catch let error as JSONError {
        let code: String
        switch error {
        case .duplicateKey: code = "duplicate_key"
        case .numberNotInteger: code = "number_not_integer"
        case .invalidUTF8: code = "invalid_utf8"
        case .depthExceeded: code = "invalid_json"
        case .syntax: code = "invalid_json"
        }
        emitError(requestId: nil, callId: nil, tool: nil, code: code, detail: nil, started: started)
        return nil
    } catch {
        emitError(requestId: nil, callId: nil, tool: nil, code: "internal_error", detail: nil, started: started)
        return nil
    }

    guard canonicalJSON(value) == payload else {
        emitError(requestId: nil, callId: nil, tool: nil, code: "non_canonical_json", detail: nil, started: started)
        return nil
    }

    guard case .object = value else {
        emitError(requestId: nil, callId: nil, tool: nil, code: "invalid_request", detail: nil, started: started)
        return nil
    }
    guard let protocolValue = value.field("protocol")?.stringValue else {
        emitError(requestId: nil, callId: nil, tool: nil, code: "invalid_request", detail: nil, started: started)
        return nil
    }
    guard protocolValue == PROTOCOL_ID else {
        emitError(
            requestId: nil, callId: nil, tool: nil, code: "protocol_mismatch",
            detail: safeToken(protocolValue).map { jsonObject([("protocol", jsonString($0))]) }, started: started
        )
        return nil
    }
    guard let kind = value.field("kind")?.stringValue else {
        emitError(requestId: nil, callId: nil, tool: nil, code: "invalid_request", detail: nil, started: started)
        return nil
    }
    guard let requestId = value.field("request_id")?.stringValue, isValidIdentity(requestId) else {
        emitError(requestId: nil, callId: nil, tool: nil, code: "invalid_identity", detail: nil, started: started)
        return nil
    }

    switch kind {
    case "handshake":
        return handleHandshake(
            value,
            requestId: requestId,
            artifactDigest: artifactDigest,
            artifactSize: artifactSize,
            state: &state,
            started: started
        )
    case "request":
        return handleRequest(value, requestId: requestId, gate: gate, state: &state, started: started)
    default:
        emitError(
            requestId: requestId, callId: nil, tool: nil, code: "unexpected_kind",
            detail: safeToken(kind).map { jsonObject([("kind", jsonString($0))]) }, started: started
        )
        return nil
    }
}

// MARK: - process entry

signal(SIGPIPE, SIG_IGN)

var rootRaw: String?
var argumentIndex = 1
let commandLine = CommandLine.arguments
while argumentIndex < commandLine.count {
    let argument = commandLine[argumentIndex]
    if argument == "--root" {
        guard argumentIndex + 1 < commandLine.count else {
            logCode("invalid_arguments")
            exit(EXIT_USAGE)
        }
        rootRaw = commandLine[argumentIndex + 1]
        argumentIndex += 2
        continue
    }
    logCode("invalid_arguments")
    exit(EXIT_USAGE)
}

guard let rootRaw else {
    logCode("invalid_arguments")
    exit(EXIT_USAGE)
}

let gate: RootGate
switch makeRootGate(raw: rootRaw) {
case let .success(opened):
    gate = opened
case let .failure(failure):
    logCode(failure.code)
    exit(EXIT_USAGE)
}

guard let selfPath = commandLine.first,
      let artifactDigest = sha256HexOfFile(atPath: selfPath),
      let artifactSize = fileSizeBytes(atPath: selfPath) else {
    logCode("root_unavailable")
    exit(EXIT_USAGE)
}

var state = HostState()

while true {
    switch readExact(4) {
    case .eof:
        exit(EXIT_CLEAN)
    case .short:
        emitError(requestId: nil, callId: nil, tool: nil, code: "short_frame", detail: nil, started: monotonicMilliseconds())
        exit(EXIT_FRAMING)
    case let .ok(header):
        let length = (UInt32(header[0]) << 24)
            | (UInt32(header[1]) << 16)
            | (UInt32(header[2]) << 8)
            | UInt32(header[3])
        if length == 0 {
            emitError(requestId: nil, callId: nil, tool: nil, code: "empty_frame", detail: nil, started: monotonicMilliseconds())
            exit(EXIT_FRAMING)
        }
        // Length is checked before any payload allocation happens.
        if Int(length) > MAX_REQUEST_BYTES {
            emitError(requestId: nil, callId: nil, tool: nil, code: "frame_too_large", detail: nil, started: monotonicMilliseconds())
            exit(EXIT_FRAMING)
        }
        switch readExact(Int(length)) {
        case .eof, .short:
            emitError(requestId: nil, callId: nil, tool: nil, code: "short_frame", detail: nil, started: monotonicMilliseconds())
            exit(EXIT_FRAMING)
        case let .ok(payload):
            if let exitCode = handleFrame(
                payload,
                gate: gate,
                artifactDigest: artifactDigest,
                artifactSize: artifactSize,
                state: &state
            ) {
                exit(exitCode)
            }
        }
    }
}
