// Z2 M1 codec core. This file intentionally uses only the Swift standard library.
// Do not import Foundation here; host file I/O is isolated in main.swift.

let maxCodecDepth = 32
let safeIntegerMax: Int64 = 9_007_199_254_740_991
let safeIntegerMin: Int64 = -safeIntegerMax

struct Reject: Error, CustomStringConvertible {
    let message: String
    var description: String { message }
}

enum SchemaMode {
    case format
    case envelope
}

struct ObjectPair {
    var key: [UInt8]
    var value: Value
}

indirect enum Value {
    case null
    case bool(Bool)
    case uint(UInt64)
    case int(Int64) // invariant: negative only; non-negative integers use uint
    case text([UInt8])
    case bytes([UInt8])
    case array([Value])
    case object([ObjectPair])
}

func asciiBytes(_ text: String) -> [UInt8] {
    Array(text.utf8)
}

let keyGeneration = asciiBytes("generation")
let keyOutcome = asciiBytes("outcome")
let keyResult = asciiBytes("result")
let keyStepIndex = asciiBytes("step_index")
let keyInputRef = asciiBytes("input_ref")
let keyContentHash = asciiBytes("content_hash")
let keyManifestDigest = asciiBytes("manifest_digest")
let keyKind = asciiBytes("kind")

// ---------- strict UTF-8 / Unicode scalar helpers ----------

func decodeUtf8Scalars(_ bytes: [UInt8]) -> [UInt32]? {
    var scalars: [UInt32] = []
    var index = 0

    func continuation(_ at: Int) -> UInt8? {
        guard at < bytes.count else { return nil }
        let byte = bytes[at]
        guard (byte & 0xc0) == 0x80 else { return nil }
        return byte
    }

    while index < bytes.count {
        let b0 = bytes[index]
        if b0 < 0x80 {
            scalars.append(UInt32(b0))
            index += 1
        } else if b0 >= 0xc2 && b0 <= 0xdf {
            guard index + 1 < bytes.count, let c1 = continuation(index + 1) else { return nil }
            let scalar = (UInt32(b0 & 0x1f) << 6) | UInt32(c1 & 0x3f)
            scalars.append(scalar)
            index += 2
        } else if b0 >= 0xe0 && b0 <= 0xef {
            guard index + 2 < bytes.count,
                  let c1 = continuation(index + 1),
                  let c2 = continuation(index + 2) else { return nil }
            if b0 == 0xe0 && c1 < 0xa0 { return nil } // overlong
            if b0 == 0xed && c1 > 0x9f { return nil } // surrogate
            let scalar = (UInt32(b0 & 0x0f) << 12) | (UInt32(c1 & 0x3f) << 6) | UInt32(c2 & 0x3f)
            scalars.append(scalar)
            index += 3
        } else if b0 >= 0xf0 && b0 <= 0xf4 {
            guard index + 3 < bytes.count,
                  let c1 = continuation(index + 1),
                  let c2 = continuation(index + 2),
                  let c3 = continuation(index + 3) else { return nil }
            if b0 == 0xf0 && c1 < 0x90 { return nil } // overlong
            if b0 == 0xf4 && c1 > 0x8f { return nil } // > U+10FFFF
            let scalar = (UInt32(b0 & 0x07) << 18) | (UInt32(c1 & 0x3f) << 12) | (UInt32(c2 & 0x3f) << 6) | UInt32(c3 & 0x3f)
            if scalar > 0x10ffff { return nil }
            scalars.append(scalar)
            index += 4
        } else {
            return nil
        }
    }
    return scalars
}

func isValidUtf8ScalarSequence(_ bytes: [UInt8]) -> Bool {
    decodeUtf8Scalars(bytes) != nil
}

func validateUtf8(_ bytes: [UInt8], _ what: String) throws {
    if !isValidUtf8ScalarSequence(bytes) {
        throw Reject(message: "invalid-utf8: \(what)")
    }
}

func appendUtf8Scalar(_ scalar: UInt32, to out: inout [UInt8]) throws {
    if scalar <= 0x7f {
        out.append(UInt8(scalar))
    } else if scalar <= 0x7ff {
        out.append(UInt8(0xc0 | (scalar >> 6)))
        out.append(UInt8(0x80 | (scalar & 0x3f)))
    } else if scalar <= 0xffff {
        if scalar >= 0xd800 && scalar <= 0xdfff { throw Reject(message: "unicode-surrogate") }
        out.append(UInt8(0xe0 | (scalar >> 12)))
        out.append(UInt8(0x80 | ((scalar >> 6) & 0x3f)))
        out.append(UInt8(0x80 | (scalar & 0x3f)))
    } else if scalar <= 0x10ffff {
        out.append(UInt8(0xf0 | (scalar >> 18)))
        out.append(UInt8(0x80 | ((scalar >> 12) & 0x3f)))
        out.append(UInt8(0x80 | ((scalar >> 6) & 0x3f)))
        out.append(UInt8(0x80 | (scalar & 0x3f)))
    } else {
        throw Reject(message: "unicode-scalar-out-of-range")
    }
}

func utf16Units(_ key: [UInt8]) throws -> [UInt16] {
    guard let scalars = decodeUtf8Scalars(key) else {
        throw Reject(message: "invalid-utf8: JSON object key")
    }
    var out: [UInt16] = []
    for scalar in scalars {
        if scalar < 0x10000 {
            out.append(UInt16(scalar))
        } else {
            let adjusted = scalar - 0x10000
            out.append(UInt16(0xd800 + (adjusted >> 10)))
            out.append(UInt16(0xdc00 + (adjusted & 0x3ff)))
        }
    }
    return out
}

func compareBytes(_ a: [UInt8], _ b: [UInt8]) -> Int {
    let count = min(a.count, b.count)
    for index in 0..<count {
        if a[index] < b[index] { return -1 }
        if a[index] > b[index] { return 1 }
    }
    if a.count < b.count { return -1 }
    if a.count > b.count { return 1 }
    return 0
}

func compareUInt16s(_ a: [UInt16], _ b: [UInt16]) -> Int {
    let count = min(a.count, b.count)
    for index in 0..<count {
        if a[index] < b[index] { return -1 }
        if a[index] > b[index] { return 1 }
    }
    if a.count < b.count { return -1 }
    if a.count > b.count { return 1 }
    return 0
}

// ---------- harness-internal Z2M1 typed model ----------

struct ByteCursor {
    let data: [UInt8]
    var pos: Int = 0

    var remaining: Int { data.count - pos }

    mutating func readExact(_ len: Int) throws -> [UInt8] {
        guard len >= 0 && remaining >= len else { throw Reject(message: "truncated") }
        let start = pos
        pos += len
        return Array(data[start..<pos])
    }

    mutating func readU8() throws -> UInt8 {
        try readExact(1)[0]
    }

    mutating func readU32BE() throws -> UInt32 {
        let bytes = try readExact(4)
        return (UInt32(bytes[0]) << 24) | (UInt32(bytes[1]) << 16) | (UInt32(bytes[2]) << 8) | UInt32(bytes[3])
    }

    mutating func readU64BE() throws -> UInt64 {
        let bytes = try readExact(8)
        var value: UInt64 = 0
        for byte in bytes {
            value = (value << 8) | UInt64(byte)
        }
        return value
    }
}

func appendU32BE(_ out: inout [UInt8], _ n: Int) throws {
    guard n >= 0 && n <= Int(UInt32.max) else { throw Reject(message: "model-too-large") }
    let value = UInt32(n)
    out.append(UInt8((value >> 24) & 0xff))
    out.append(UInt8((value >> 16) & 0xff))
    out.append(UInt8((value >> 8) & 0xff))
    out.append(UInt8(value & 0xff))
}

func appendU64BE(_ out: inout [UInt8], _ value: UInt64) {
    for shift in stride(from: 56, through: 0, by: -8) {
        out.append(UInt8((value >> UInt64(shift)) & 0xff))
    }
}

func writeModelValue(_ value: Value, to out: inout [UInt8]) throws {
    switch value {
    case .null:
        out.append(0x00)
    case .bool(false):
        out.append(0x01)
    case .bool(true):
        out.append(0x02)
    case .uint(let n):
        out.append(0x03)
        appendU64BE(&out, n)
    case .int(let n):
        if n >= 0 { throw Reject(message: "model-int-tag-nonnegative") }
        out.append(0x04)
        appendU64BE(&out, UInt64(bitPattern: n))
    case .text(let bytes):
        try validateUtf8(bytes, "model text")
        out.append(0x05)
        try appendU32BE(&out, bytes.count)
        out.append(contentsOf: bytes)
    case .bytes(let bytes):
        out.append(0x06)
        try appendU32BE(&out, bytes.count)
        out.append(contentsOf: bytes)
    case .array(let items):
        out.append(0x07)
        try appendU32BE(&out, items.count)
        for item in items {
            try writeModelValue(item, to: &out)
        }
    case .object(let pairs):
        out.append(0x08)
        try appendU32BE(&out, pairs.count)
        for pair in pairs {
            try validateUtf8(pair.key, "model object key")
            try appendU32BE(&out, pair.key.count)
            out.append(contentsOf: pair.key)
            try writeModelValue(pair.value, to: &out)
        }
    }
}

func writeModel(_ value: Value) throws -> [UInt8] {
    var out = asciiBytes("Z2M1")
    try writeModelValue(value, to: &out)
    return out
}

func parseModelValue(_ cursor: inout ByteCursor, depth: Int) throws -> Value {
    if depth > 128 { throw Reject(message: "model-depth-cap") }
    let tag = try cursor.readU8()
    switch tag {
    case 0x00:
        return .null
    case 0x01:
        return .bool(false)
    case 0x02:
        return .bool(true)
    case 0x03:
        return .uint(try cursor.readU64BE())
    case 0x04:
        let raw = try cursor.readU64BE()
        let n = Int64(bitPattern: raw)
        if n >= 0 { throw Reject(message: "model-int-tag-nonnegative") }
        return .int(n)
    case 0x05:
        let len = Int(try cursor.readU32BE())
        let bytes = try cursor.readExact(len)
        try validateUtf8(bytes, "model text")
        return .text(bytes)
    case 0x06:
        let len = Int(try cursor.readU32BE())
        return .bytes(try cursor.readExact(len))
    case 0x07:
        let count = Int(try cursor.readU32BE())
        if count > cursor.remaining { throw Reject(message: "truncated: model array count exceeds minimum remaining bytes") }
        var items: [Value] = []
        items.reserveCapacity(min(count, 1024))
        for _ in 0..<count {
            items.append(try parseModelValue(&cursor, depth: depth + 1))
        }
        return .array(items)
    case 0x08:
        let count = Int(try cursor.readU32BE())
        if count > cursor.remaining / 2 { throw Reject(message: "truncated: model object count exceeds minimum remaining bytes") }
        var pairs: [ObjectPair] = []
        pairs.reserveCapacity(min(count, 1024))
        for _ in 0..<count {
            let len = Int(try cursor.readU32BE())
            let key = try cursor.readExact(len)
            try validateUtf8(key, "model object key")
            let item = try parseModelValue(&cursor, depth: depth + 1)
            pairs.append(ObjectPair(key: key, value: item))
        }
        return .object(pairs)
    default:
        throw Reject(message: "unknown-model-tag")
    }
}

func parseModel(_ data: [UInt8]) throws -> Value {
    guard data.count >= 4, Array(data[0..<4]) == asciiBytes("Z2M1") else {
        throw Reject(message: "model-magic-mismatch")
    }
    var cursor = ByteCursor(data: Array(data[4..<data.count]))
    let value = try parseModelValue(&cursor, depth: 1)
    if cursor.remaining != 0 { throw Reject(message: "model-trailing-bytes") }
    return value
}

// ---------- shared validation/projection helpers ----------

func objectGet(_ pairs: [ObjectPair], _ key: [UInt8]) -> Value? {
    for pair in pairs where pair.key == key {
        return pair.value
    }
    return nil
}

func hasDuplicateKeys(_ pairs: [ObjectPair]) -> Bool {
    for index in pairs.indices {
        for prior in 0..<index {
            if pairs[prior].key == pairs[index].key { return true }
        }
    }
    return false
}

func isLowerHex64(_ bytes: [UInt8]) -> Bool {
    guard bytes.count == 64 else { return false }
    for byte in bytes {
        let digit = (byte >= 48 && byte <= 57) || (byte >= 97 && byte <= 102)
        if !digit { return false }
    }
    return true
}

func requireEnvelopeRootShape(_ root: [ObjectPair]) throws {
    if hasDuplicateKeys(root) { throw Reject(message: "duplicate-key: envelope root") }
    let required: [[UInt8]] = [keyStepIndex, keyInputRef, keyGeneration, keyContentHash, keyManifestDigest, keyOutcome]
    for pair in root {
        if !required.contains(pair.key) {
            throw Reject(message: "schema: unknown root field")
        }
    }
    for key in required where objectGet(root, key) == nil {
        throw Reject(message: "schema: missing required field")
    }
    if root.count != required.count {
        throw Reject(message: "schema: envelope root field cardinality")
    }
}

func validateEnvelope(_ value: Value) throws {
    guard case .object(let root) = value else {
        throw Reject(message: "schema: envelope root must be object")
    }
    try requireEnvelopeRootShape(root)

    guard case .uint(let step) = objectGet(root, keyStepIndex) else {
        throw Reject(message: "schema: step_index must be uint32")
    }
    if step > UInt64(UInt32.max) { throw Reject(message: "schema: step_index must be uint32") }

    guard case .object(let inputRef) = objectGet(root, keyInputRef) else {
        throw Reject(message: "schema: input_ref must be object")
    }
    if hasDuplicateKeys(inputRef) { throw Reject(message: "duplicate-key: input_ref") }
    guard case .text(let kind) = objectGet(inputRef, keyKind),
          kind == asciiBytes("feed") || kind == asciiBytes("pg_reified") || kind == asciiBytes("cad_generation") else {
        throw Reject(message: "schema: input_ref.kind must be feed/pg_reified/cad_generation")
    }

    switch objectGet(root, keyGeneration) {
    case .null?, .uint?:
        break
    default:
        throw Reject(message: "schema: generation must be uint64 or null")
    }

    guard case .text(let contentHash) = objectGet(root, keyContentHash), isLowerHex64(contentHash) else {
        throw Reject(message: "schema: content_hash must be lowercase sha256 hex text/64")
    }

    switch objectGet(root, keyManifestDigest) {
    case .null?:
        break
    case .text(let digest)? where isLowerHex64(digest):
        break
    default:
        throw Reject(message: "schema: manifest_digest must be lowercase sha256 hex text/64 or null")
    }

    guard case .object(let outcome) = objectGet(root, keyOutcome) else {
        throw Reject(message: "schema: outcome must be object")
    }
    if hasDuplicateKeys(outcome) { throw Reject(message: "duplicate-key: outcome") }
    if outcome.count != 1 { throw Reject(message: "schema: outcome must have exactly one variant") }
    let variant = outcome[0].key
    if variant != keyResult && variant != asciiBytes("next") && variant != asciiBytes("done") {
        throw Reject(message: "schema: unknown outcome variant")
    }
    if variant == keyResult {
        guard case .bytes = outcome[0].value else {
            throw Reject(message: "schema: fixture outcome.result must be bytes")
        }
    }
}

func encodeBase64Url(_ data: [UInt8]) -> [UInt8] {
    let alphabet = asciiBytes("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    var out: [UInt8] = []
    var index = 0
    while index + 3 <= data.count {
        let n = (UInt32(data[index]) << 16) | (UInt32(data[index + 1]) << 8) | UInt32(data[index + 2])
        out.append(alphabet[Int((n >> 18) & 63)])
        out.append(alphabet[Int((n >> 12) & 63)])
        out.append(alphabet[Int((n >> 6) & 63)])
        out.append(alphabet[Int(n & 63)])
        index += 3
    }
    let remaining = data.count - index
    if remaining == 1 {
        let n = UInt32(data[index]) << 16
        out.append(alphabet[Int((n >> 18) & 63)])
        out.append(alphabet[Int((n >> 12) & 63)])
    } else if remaining == 2 {
        let n = (UInt32(data[index]) << 16) | (UInt32(data[index + 1]) << 8)
        out.append(alphabet[Int((n >> 18) & 63)])
        out.append(alphabet[Int((n >> 12) & 63)])
        out.append(alphabet[Int((n >> 6) & 63)])
    }
    return out
}

func base64UrlValue(_ byte: UInt8) -> UInt32? {
    if byte >= 65 && byte <= 90 { return UInt32(byte - 65) }
    if byte >= 97 && byte <= 122 { return UInt32(byte - 97 + 26) }
    if byte >= 48 && byte <= 57 { return UInt32(byte - 48 + 52) }
    if byte == 45 { return 62 }
    if byte == 95 { return 63 }
    return nil
}

func decodeBase64Url(_ text: [UInt8]) throws -> [UInt8] {
    if text.count % 4 == 1 { throw Reject(message: "base64url-length-mod4-one") }
    var out: [UInt8] = []
    var acc: UInt32 = 0
    var bits: UInt32 = 0
    for byte in text {
        guard let value = base64UrlValue(byte) else {
            throw Reject(message: "base64url-invalid-character-or-padding")
        }
        acc = (acc << 6) | value
        bits += 6
        if bits >= 8 {
            bits -= 8
            out.append(UInt8((acc >> bits) & 0xff))
            if bits == 0 {
                acc = 0
            } else {
                acc &= (UInt32(1) << bits) - 1
            }
        }
    }
    if bits > 0 && acc != 0 { throw Reject(message: "base64url-nonzero-tail-bits") }
    return out
}

func parseDecimalU64(_ text: [UInt8]) throws -> UInt64 {
    if text.isEmpty { throw Reject(message: "uint64-projection-not-ascii-decimal") }
    if text.count > 1 && text[0] == 48 { throw Reject(message: "uint64-projection-leading-zero") }
    var value: UInt64 = 0
    for byte in text {
        guard byte >= 48 && byte <= 57 else { throw Reject(message: "uint64-projection-not-ascii-decimal") }
        let digit = UInt64(byte - 48)
        let (times, overflow1) = value.multipliedReportingOverflow(by: 10)
        if overflow1 { throw Reject(message: "uint64-projection-overflow") }
        let (sum, overflow2) = times.addingReportingOverflow(digit)
        if overflow2 { throw Reject(message: "uint64-projection-overflow") }
        value = sum
    }
    return value
}

// ---------- CBOR ----------

func cborHead(_ major: UInt8, _ n: UInt64, into out: inout [UInt8]) {
    let base = major << 5
    if n < 24 {
        out.append(base | UInt8(n))
    } else if n <= 0xff {
        out.append(base | 24)
        out.append(UInt8(n))
    } else if n <= 0xffff {
        out.append(base | 25)
        out.append(UInt8((n >> 8) & 0xff))
        out.append(UInt8(n & 0xff))
    } else if n <= 0xffff_ffff {
        out.append(base | 26)
        for shift in stride(from: 24, through: 0, by: -8) {
            out.append(UInt8((n >> UInt64(shift)) & 0xff))
        }
    } else {
        out.append(base | 27)
        for shift in stride(from: 56, through: 0, by: -8) {
            out.append(UInt8((n >> UInt64(shift)) & 0xff))
        }
    }
}

func cborEncodeTextKey(_ key: [UInt8]) -> [UInt8] {
    var out: [UInt8] = []
    cborHead(3, UInt64(key.count), into: &out)
    out.append(contentsOf: key)
    return out
}

func encodeCborValue(_ value: Value, into out: inout [UInt8], depth: Int) throws {
    switch value {
    case .null:
        out.append(0xf6)
    case .bool(false):
        out.append(0xf4)
    case .bool(true):
        out.append(0xf5)
    case .uint(let n):
        cborHead(0, n, into: &out)
    case .int(let n):
        if n >= 0 {
            cborHead(0, UInt64(n), into: &out)
        } else {
            if n < safeIntegerMin { throw Reject(message: "integer-range: negative integer outside exact ordinary domain") }
            cborHead(1, UInt64(-1 - n), into: &out)
        }
    case .text(let bytes):
        try validateUtf8(bytes, "CBOR text")
        cborHead(3, UInt64(bytes.count), into: &out)
        out.append(contentsOf: bytes)
    case .bytes(let bytes):
        cborHead(2, UInt64(bytes.count), into: &out)
        out.append(contentsOf: bytes)
    case .array(let items):
        if depth > maxCodecDepth { throw Reject(message: "depth-cap") }
        cborHead(4, UInt64(items.count), into: &out)
        for item in items {
            try encodeCborValue(item, into: &out, depth: depth + 1)
        }
    case .object(let pairs):
        if depth > maxCodecDepth { throw Reject(message: "depth-cap") }
        if hasDuplicateKeys(pairs) { throw Reject(message: "duplicate-key") }
        for pair in pairs {
            try validateUtf8(pair.key, "CBOR object key")
        }
        let sorted = pairs.sorted { compareBytes(cborEncodeTextKey($0.key), cborEncodeTextKey($1.key)) < 0 }
        cborHead(5, UInt64(sorted.count), into: &out)
        for pair in sorted {
            out.append(contentsOf: cborEncodeTextKey(pair.key))
            try encodeCborValue(pair.value, into: &out, depth: depth + 1)
        }
    }
}

func encodeCbor(_ value: Value) throws -> [UInt8] {
    var out: [UInt8] = []
    try encodeCborValue(value, into: &out, depth: 1)
    return out
}

func cborReadLength(_ cursor: inout ByteCursor, additional: UInt8) throws -> UInt64 {
    switch additional {
    case 0...23:
        return UInt64(additional)
    case 24:
        let n = UInt64(try cursor.readU8())
        if n < 24 { throw Reject(message: "non-shortest-width") }
        return n
    case 25:
        let bytes = try cursor.readExact(2)
        let n = (UInt64(bytes[0]) << 8) | UInt64(bytes[1])
        if n <= 0xff { throw Reject(message: "non-shortest-width") }
        return n
    case 26:
        let bytes = try cursor.readExact(4)
        var n: UInt64 = 0
        for byte in bytes { n = (n << 8) | UInt64(byte) }
        if n <= 0xffff { throw Reject(message: "non-shortest-width") }
        return n
    case 27:
        let n = try cursor.readU64BE()
        if n <= 0xffff_ffff { throw Reject(message: "non-shortest-width") }
        return n
    case 31:
        throw Reject(message: "indefinite-length-forbidden")
    default:
        throw Reject(message: "reserved-additional-information")
    }
}

func decodeCborText(_ cursor: inout ByteCursor, additional: UInt8) throws -> [UInt8] {
    let len = try cborReadLength(&cursor, additional: additional)
    if len > UInt64(cursor.remaining) { throw Reject(message: "truncated") }
    let bytes = try cursor.readExact(Int(len))
    try validateUtf8(bytes, "CBOR text")
    return bytes
}

func decodeCborValue(_ cursor: inout ByteCursor, depth: Int) throws -> Value {
    let initial = try cursor.readU8()
    let major = initial >> 5
    let additional = initial & 0x1f
    switch major {
    case 0:
        return .uint(try cborReadLength(&cursor, additional: additional))
    case 1:
        let n = try cborReadLength(&cursor, additional: additional)
        if n >= UInt64(safeIntegerMax) {
            throw Reject(message: "integer-range: negative integer outside exact ordinary domain")
        }
        return .int(-1 - Int64(n))
    case 2:
        let len = try cborReadLength(&cursor, additional: additional)
        if len > UInt64(cursor.remaining) { throw Reject(message: "truncated") }
        return .bytes(try cursor.readExact(Int(len)))
    case 3:
        return .text(try decodeCborText(&cursor, additional: additional))
    case 4:
        if depth > maxCodecDepth { throw Reject(message: "depth-cap") }
        let count = try cborReadLength(&cursor, additional: additional)
        if count > UInt64(cursor.remaining) { throw Reject(message: "truncated: array count exceeds minimum remaining bytes") }
        var items: [Value] = []
        var index: UInt64 = 0
        while index < count {
            items.append(try decodeCborValue(&cursor, depth: depth + 1))
            index += 1
        }
        return .array(items)
    case 5:
        if depth > maxCodecDepth { throw Reject(message: "depth-cap") }
        let count = try cborReadLength(&cursor, additional: additional)
        if count > UInt64(cursor.remaining) / 2 { throw Reject(message: "truncated: map count exceeds minimum remaining bytes") }
        var pairs: [ObjectPair] = []
        var index: UInt64 = 0
        while index < count {
            let keyInitial = try cursor.readU8()
            if keyInitial >> 5 != 3 { throw Reject(message: "non-text-map-key") }
            let key = try decodeCborText(&cursor, additional: keyInitial & 0x1f)
            if pairs.contains(where: { $0.key == key }) { throw Reject(message: "duplicate-key") }
            let item = try decodeCborValue(&cursor, depth: depth + 1)
            pairs.append(ObjectPair(key: key, value: item))
            index += 1
        }
        return .object(pairs)
    case 6:
        throw Reject(message: "tag-forbidden")
    case 7:
        switch initial {
        case 0xf4:
            return .bool(false)
        case 0xf5:
            return .bool(true)
        case 0xf6:
            return .null
        case 0xf7:
            throw Reject(message: "undefined-forbidden")
        case 0xf8...0xfb:
            throw Reject(message: "float-or-simple-forbidden")
        default:
            throw Reject(message: "simple-value-forbidden")
        }
    default:
        throw Reject(message: "cbor-major-type")
    }
}

func decodeCbor(_ data: [UInt8]) throws -> Value {
    var cursor = ByteCursor(data: data)
    let value = try decodeCborValue(&cursor, depth: 1)
    if cursor.remaining != 0 { throw Reject(message: "trailing-bytes") }
    let canonical = try encodeCbor(value)
    if canonical != data { throw Reject(message: "noncanonical-cbor-bytes") }
    return value
}

// ---------- canonical JSON ----------

func encodeJsonStringBytes(_ bytes: [UInt8], into out: inout [UInt8]) throws {
    try validateUtf8(bytes, "JSON text")
    out.append(34) // "
    let hex = asciiBytes("0123456789abcdef")
    for byte in bytes {
        switch byte {
        case 34:
            out.append(contentsOf: asciiBytes("\\\""))
        case 92:
            out.append(contentsOf: asciiBytes("\\\\"))
        case 0x08:
            out.append(contentsOf: asciiBytes("\\b"))
        case 0x09:
            out.append(contentsOf: asciiBytes("\\t"))
        case 0x0a:
            out.append(contentsOf: asciiBytes("\\n"))
        case 0x0c:
            out.append(contentsOf: asciiBytes("\\f"))
        case 0x0d:
            out.append(contentsOf: asciiBytes("\\r"))
        case 0x00...0x1f:
            out.append(contentsOf: asciiBytes("\\u00"))
            out.append(hex[Int(byte >> 4)])
            out.append(hex[Int(byte & 0x0f)])
        default:
            out.append(byte)
        }
    }
    out.append(34)
}

func pathMatches(_ path: [[UInt8]], _ expected: [[UInt8]]) -> Bool {
    path == expected
}

func encodeJsonValue(_ value: Value, schema: SchemaMode, path: inout [[UInt8]], into out: inout [UInt8], depth: Int) throws {
    switch value {
    case .null:
        out.append(contentsOf: asciiBytes("null"))
    case .bool(false):
        out.append(contentsOf: asciiBytes("false"))
    case .bool(true):
        out.append(contentsOf: asciiBytes("true"))
    case .uint(let n):
        if schema == .envelope && pathMatches(path, [keyGeneration]) {
            try encodeJsonStringBytes(asciiBytes(String(n)), into: &out)
        } else {
            if n > UInt64(safeIntegerMax) { throw Reject(message: "unprojected-uint64") }
            out.append(contentsOf: asciiBytes(String(n)))
        }
    case .int(let n):
        if n < safeIntegerMin || n > safeIntegerMax { throw Reject(message: "integer-range") }
        out.append(contentsOf: asciiBytes(String(n)))
    case .text(let bytes):
        try encodeJsonStringBytes(bytes, into: &out)
    case .bytes(let bytes):
        if schema == .envelope && pathMatches(path, [keyOutcome, keyResult]) {
            try encodeJsonStringBytes(encodeBase64Url(bytes), into: &out)
        } else {
            throw Reject(message: "unprojected-bytes")
        }
    case .array(let items):
        if depth > maxCodecDepth { throw Reject(message: "depth-cap") }
        out.append(91) // [
        for (index, item) in items.enumerated() {
            if index != 0 { out.append(44) }
            try encodeJsonValue(item, schema: schema, path: &path, into: &out, depth: depth + 1)
        }
        out.append(93) // ]
    case .object(let pairs):
        if depth > maxCodecDepth { throw Reject(message: "depth-cap") }
        if hasDuplicateKeys(pairs) { throw Reject(message: "duplicate-key") }
        var decorated: [(units: [UInt16], pair: ObjectPair)] = []
        for pair in pairs {
            decorated.append((units: try utf16Units(pair.key), pair: pair))
        }
        decorated.sort { compareUInt16s($0.units, $1.units) < 0 }
        out.append(123) // {
        var first = true
        for entry in decorated {
            if !first { out.append(44) }
            first = false
            try encodeJsonStringBytes(entry.pair.key, into: &out)
            out.append(58) // :
            path.append(entry.pair.key)
            do {
                try encodeJsonValue(entry.pair.value, schema: schema, path: &path, into: &out, depth: depth + 1)
                path.removeLast()
            } catch {
                path.removeLast()
                throw error
            }
        }
        out.append(125) // }
    }
}

func encodeJson(_ value: Value, schema: SchemaMode) throws -> [UInt8] {
    var out: [UInt8] = []
    var path: [[UInt8]] = []
    try encodeJsonValue(value, schema: schema, path: &path, into: &out, depth: 1)
    return out
}

struct JsonParser {
    let data: [UInt8]
    var pos: Int = 0

    func peek() -> UInt8? {
        pos < data.count ? data[pos] : nil
    }

    mutating func consume() throws -> UInt8 {
        guard let byte = peek() else { throw Reject(message: "truncated-json") }
        pos += 1
        return byte
    }

    mutating func expect(_ byte: UInt8) throws {
        if try consume() != byte { throw Reject(message: "json-syntax") }
    }

    mutating func skipWs() {
        while let byte = peek(), byte == 32 || byte == 9 || byte == 10 || byte == 13 {
            pos += 1
        }
    }

    mutating func parseHex4() throws -> UInt32 {
        var value: UInt32 = 0
        for _ in 0..<4 {
            let byte = try consume()
            let digit: UInt32
            if byte >= 48 && byte <= 57 {
                digit = UInt32(byte - 48)
            } else if byte >= 97 && byte <= 102 {
                digit = UInt32(byte - 97 + 10)
            } else if byte >= 65 && byte <= 70 {
                digit = UInt32(byte - 65 + 10)
            } else {
                throw Reject(message: "json-invalid-unicode-escape")
            }
            value = (value << 4) | digit
        }
        return value
    }

    mutating func parseString() throws -> [UInt8] {
        try expect(34)
        var out: [UInt8] = []
        while true {
            let byte = try consume()
            switch byte {
            case 34:
                return out
            case 92:
                let escape = try consume()
                switch escape {
                case 34:
                    out.append(34)
                case 92:
                    out.append(92)
                case 47:
                    out.append(47)
                case 98:
                    out.append(0x08)
                case 102:
                    out.append(0x0c)
                case 110:
                    out.append(0x0a)
                case 114:
                    out.append(0x0d)
                case 116:
                    out.append(0x09)
                case 117:
                    let first = try parseHex4()
                    let scalar: UInt32
                    if first >= 0xd800 && first <= 0xdbff {
                        guard peek() == 92 else { throw Reject(message: "json-lone-surrogate") }
                        pos += 1
                        guard peek() == 117 else { throw Reject(message: "json-lone-surrogate") }
                        pos += 1
                        let second = try parseHex4()
                        guard second >= 0xdc00 && second <= 0xdfff else { throw Reject(message: "json-lone-surrogate") }
                        scalar = 0x10000 + (((first - 0xd800) << 10) | (second - 0xdc00))
                    } else if first >= 0xdc00 && first <= 0xdfff {
                        throw Reject(message: "json-lone-surrogate")
                    } else {
                        scalar = first
                    }
                    try appendUtf8Scalar(scalar, to: &out)
                default:
                    throw Reject(message: "json-invalid-escape")
                }
            case 0x00...0x1f:
                throw Reject(message: "json-unescaped-control")
            default:
                out.append(byte)
            }
        }
    }

    mutating func parseLiteral(_ literal: [UInt8], _ value: Value) throws -> Value {
        guard pos + literal.count <= data.count else { throw Reject(message: "json-literal") }
        if Array(data[pos..<(pos + literal.count)]) != literal { throw Reject(message: "json-literal") }
        pos += literal.count
        return value
    }

    mutating func parseNumber() throws -> Value {
        var negative = false
        if peek() == 45 {
            negative = true
            pos += 1
        }
        guard let first = peek(), first >= 48 && first <= 57 else { throw Reject(message: "json-number") }
        var digits = 0
        var magnitude: UInt64 = 0
        if first == 48 {
            pos += 1
            digits = 1
            if let next = peek(), next >= 48 && next <= 57 {
                throw Reject(message: "json-leading-zero")
            }
        } else {
            while let byte = peek(), byte >= 48 && byte <= 57 {
                digits += 1
                if magnitude > UInt64(safeIntegerMax) {
                    throw Reject(message: "integer-range")
                }
                magnitude = magnitude * 10 + UInt64(byte - 48)
                pos += 1
            }
        }
        if digits == 0 { throw Reject(message: "json-number") }
        if let byte = peek(), byte == 46 || byte == 101 || byte == 69 {
            throw Reject(message: "float-forbidden")
        }
        if negative && magnitude == 0 { throw Reject(message: "negative-zero-forbidden") }
        if magnitude > UInt64(safeIntegerMax) { throw Reject(message: "integer-range") }
        if negative {
            return .int(-Int64(magnitude))
        }
        return .uint(magnitude)
    }

    mutating func parseArray(depth: Int) throws -> Value {
        if depth > maxCodecDepth { throw Reject(message: "depth-cap") }
        try expect(91)
        var items: [Value] = []
        skipWs()
        if peek() == 93 {
            pos += 1
            return .array(items)
        }
        while true {
            skipWs()
            items.append(try parseValue(depth: depth + 1))
            skipWs()
            let delimiter = try consume()
            if delimiter == 44 { continue }
            if delimiter == 93 { return .array(items) }
            throw Reject(message: "json-array-syntax")
        }
    }

    mutating func parseObject(depth: Int) throws -> Value {
        if depth > maxCodecDepth { throw Reject(message: "depth-cap") }
        try expect(123)
        var pairs: [ObjectPair] = []
        skipWs()
        if peek() == 125 {
            pos += 1
            return .object(pairs)
        }
        while true {
            skipWs()
            if peek() != 34 { throw Reject(message: "json-object-key-not-string") }
            let key = try parseString()
            try validateUtf8(key, "JSON object key")
            if pairs.contains(where: { $0.key == key }) { throw Reject(message: "duplicate-key") }
            skipWs()
            try expect(58)
            skipWs()
            let item = try parseValue(depth: depth + 1)
            pairs.append(ObjectPair(key: key, value: item))
            skipWs()
            let delimiter = try consume()
            if delimiter == 44 { continue }
            if delimiter == 125 { return .object(pairs) }
            throw Reject(message: "json-object-syntax")
        }
    }

    mutating func parseValue(depth: Int) throws -> Value {
        skipWs()
        guard let byte = peek() else { throw Reject(message: "json-value") }
        switch byte {
        case 123:
            return try parseObject(depth: depth)
        case 91:
            return try parseArray(depth: depth)
        case 34:
            return .text(try parseString())
        case 116:
            return try parseLiteral(asciiBytes("true"), .bool(true))
        case 102:
            return try parseLiteral(asciiBytes("false"), .bool(false))
        case 110:
            return try parseLiteral(asciiBytes("null"), .null)
        case 45, 48...57:
            return try parseNumber()
        default:
            throw Reject(message: "json-value")
        }
    }
}

func projectJsonEnvelope(_ value: inout Value) throws {
    guard case .object(var root) = value else {
        throw Reject(message: "schema: envelope root must be object")
    }
    if let generationIndex = root.firstIndex(where: { $0.key == keyGeneration }) {
        switch root[generationIndex].value {
        case .null:
            root[generationIndex].value = .null
        case .text(let text):
            root[generationIndex].value = .uint(try parseDecimalU64(text))
        default:
            throw Reject(message: "schema-projection: generation must be decimal string or null")
        }
    }
    if let outcomeIndex = root.firstIndex(where: { $0.key == keyOutcome }) {
        if case .object(var outcome) = root[outcomeIndex].value {
            if let resultIndex = outcome.firstIndex(where: { $0.key == keyResult }) {
                switch outcome[resultIndex].value {
                case .text(let text):
                    outcome[resultIndex].value = .bytes(try decodeBase64Url(text))
                default:
                    throw Reject(message: "schema-projection: outcome.result must be base64url string")
                }
            }
            root[outcomeIndex].value = .object(outcome)
        }
    }
    value = .object(root)
}

func decodeJson(_ data: [UInt8], schema: SchemaMode) throws -> Value {
    if data.count >= 3 && data[0] == 0xef && data[1] == 0xbb && data[2] == 0xbf {
        throw Reject(message: "utf8-bom")
    }
    try validateUtf8(data, "JSON input")
    var parser = JsonParser(data: data)
    var value = try parser.parseValue(depth: 1)
    parser.skipWs()
    if parser.pos != data.count { throw Reject(message: "trailing-content") }
    let canonical = try encodeJson(value, schema: .format)
    if canonical != data { throw Reject(message: "noncanonical-json-bytes") }
    if schema == .envelope {
        try projectJsonEnvelope(&value)
    }
    return value
}

// ---------- operation dispatch ----------

func encodeValue(codec: String, schema: SchemaMode, modelBytes: [UInt8]) throws -> [UInt8] {
    let value = try parseModel(modelBytes)
    if schema == .envelope {
        try validateEnvelope(value)
    }
    if codec == "cbor" {
        return try encodeCbor(value)
    }
    if codec == "json" {
        return try encodeJson(value, schema: schema)
    }
    throw Reject(message: "usage: codec must be cbor or json")
}

func decodeValue(codec: String, schema: SchemaMode, wire: [UInt8]) throws -> [UInt8] {
    let value: Value
    if codec == "cbor" {
        value = try decodeCbor(wire)
    } else if codec == "json" {
        value = try decodeJson(wire, schema: schema)
    } else {
        throw Reject(message: "usage: codec must be cbor or json")
    }
    if schema == .envelope {
        try validateEnvelope(value)
    }
    return try writeModel(value)
}
