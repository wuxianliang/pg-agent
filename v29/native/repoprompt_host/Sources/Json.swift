// Canonical JSON for repoprompt-tool-framed-json@1.
//
// Two independent properties are implemented here:
//
//  1. A strict RFC 8259 parser that rejects duplicate object keys, non-integer
//     numbers, lone surrogates and raw control characters inside strings.
//  2. A canonical encoder whose output is byte-identical to
//     `json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))`
//     for the value subset {object, array, string, integer, bool, null}.
//
// The wire rule is: a frame is canonical iff re-encoding the parsed value
// reproduces the received payload bytes exactly. That single comparison rejects
// insignificant whitespace, unsorted keys, non-minimal escapes and trailing
// bytes, and it is what the Python test harness performs on every response.

import Darwin

enum JSONError: Error {
    case invalidUTF8
    case syntax
    case duplicateKey
    case numberNotInteger
    case depthExceeded
}

indirect enum JSONValue {
    case object([(key: String, value: JSONValue)])
    case array([JSONValue])
    case string(String)
    case int(Int64)
    case bool(Bool)
    case null

    var typeName: String {
        switch self {
        case .object: return "object"
        case .array: return "array"
        case .string: return "string"
        case .int: return "integer"
        case .bool: return "boolean"
        case .null: return "null"
        }
    }

    func field(_ name: String) -> JSONValue? {
        guard case let .object(pairs) = self else { return nil }
        for pair in pairs where pair.key == name { return pair.value }
        return nil
    }

    var stringValue: String? {
        if case let .string(s) = self { return s }
        return nil
    }

    var intValue: Int64? {
        if case let .int(n) = self { return n }
        return nil
    }

    var boolValue: Bool? {
        if case let .bool(b) = self { return b }
        return nil
    }

    var arrayValue: [JSONValue]? {
        if case let .array(items) = self { return items }
        return nil
    }
}

struct JSONParser {
    private let bytes: [UInt8]
    private var index: Int = 0
    private static let maxDepth = 32

    init(_ bytes: [UInt8]) {
        self.bytes = bytes
    }

    mutating func parseDocument() throws -> JSONValue {
        skipWhitespace()
        let value = try parseValue(depth: 0)
        skipWhitespace()
        guard index == bytes.count else { throw JSONError.syntax }
        return value
    }

    private mutating func skipWhitespace() {
        while index < bytes.count {
            let b = bytes[index]
            if b == 0x20 || b == 0x09 || b == 0x0A || b == 0x0D {
                index += 1
            } else {
                return
            }
        }
    }

    private mutating func parseValue(depth: Int) throws -> JSONValue {
        guard depth <= JSONParser.maxDepth else { throw JSONError.depthExceeded }
        guard index < bytes.count else { throw JSONError.syntax }
        switch bytes[index] {
        case 0x7B: return try parseObject(depth: depth)
        case 0x5B: return try parseArray(depth: depth)
        case 0x22:
            let s = try parseString()
            return .string(s)
        case 0x74:
            try expectLiteral("true")
            return .bool(true)
        case 0x66:
            try expectLiteral("false")
            return .bool(false)
        case 0x6E:
            try expectLiteral("null")
            return .null
        case 0x2D, 0x30...0x39: return try parseNumber()
        default: throw JSONError.syntax
        }
    }

    private mutating func parseObject(depth: Int) throws -> JSONValue {
        index += 1  // '{'
        var pairs: [(key: String, value: JSONValue)] = []
        var seen = Set<String>()
        skipWhitespace()
        if index < bytes.count && bytes[index] == 0x7D {
            index += 1
            return .object(pairs)
        }
        while true {
            skipWhitespace()
            guard index < bytes.count, bytes[index] == 0x22 else { throw JSONError.syntax }
            let key = try parseString()
            guard !seen.contains(key) else { throw JSONError.duplicateKey }
            seen.insert(key)
            skipWhitespace()
            guard index < bytes.count, bytes[index] == 0x3A else { throw JSONError.syntax }
            index += 1
            skipWhitespace()
            let value = try parseValue(depth: depth + 1)
            pairs.append((key: key, value: value))
            skipWhitespace()
            guard index < bytes.count else { throw JSONError.syntax }
            if bytes[index] == 0x2C {
                index += 1
                continue
            }
            if bytes[index] == 0x7D {
                index += 1
                return .object(pairs)
            }
            throw JSONError.syntax
        }
    }

    private mutating func parseArray(depth: Int) throws -> JSONValue {
        index += 1  // '['
        var items: [JSONValue] = []
        skipWhitespace()
        if index < bytes.count && bytes[index] == 0x5D {
            index += 1
            return .array(items)
        }
        while true {
            skipWhitespace()
            items.append(try parseValue(depth: depth + 1))
            skipWhitespace()
            guard index < bytes.count else { throw JSONError.syntax }
            if bytes[index] == 0x2C {
                index += 1
                continue
            }
            if bytes[index] == 0x5D {
                index += 1
                return .array(items)
            }
            throw JSONError.syntax
        }
    }

    private mutating func parseString() throws -> String {
        index += 1  // opening quote
        var out: [UInt8] = []
        while true {
            guard index < bytes.count else { throw JSONError.syntax }
            let b = bytes[index]
            if b == 0x22 {
                index += 1
                break
            }
            if b < 0x20 { throw JSONError.syntax }
            if b != 0x5C {
                out.append(b)
                index += 1
                continue
            }
            index += 1
            guard index < bytes.count else { throw JSONError.syntax }
            let escape = bytes[index]
            index += 1
            switch escape {
            case 0x22: out.append(0x22)
            case 0x5C: out.append(0x5C)
            case 0x2F: out.append(0x2F)
            case 0x62: out.append(0x08)
            case 0x66: out.append(0x0C)
            case 0x6E: out.append(0x0A)
            case 0x72: out.append(0x0D)
            case 0x74: out.append(0x09)
            case 0x75:
                let high = try parseHex4()
                var scalarValue = UInt32(high)
                if high >= 0xD800 && high <= 0xDBFF {
                    guard index + 1 < bytes.count, bytes[index] == 0x5C, bytes[index + 1] == 0x75 else {
                        throw JSONError.syntax
                    }
                    index += 2
                    let low = try parseHex4()
                    guard low >= 0xDC00 && low <= 0xDFFF else { throw JSONError.syntax }
                    scalarValue = 0x10000 + ((UInt32(high) - 0xD800) << 10) + (UInt32(low) - 0xDC00)
                } else if high >= 0xDC00 && high <= 0xDFFF {
                    throw JSONError.syntax
                }
                guard let scalar = Unicode.Scalar(scalarValue) else { throw JSONError.syntax }
                out.append(contentsOf: Array(String(Character(scalar)).utf8))
            default:
                throw JSONError.syntax
            }
        }
        guard let text = String(validating: out, as: UTF8.self) else { throw JSONError.invalidUTF8 }
        return text
    }

    private mutating func parseHex4() throws -> UInt16 {
        guard index + 4 <= bytes.count else { throw JSONError.syntax }
        var value: UInt16 = 0
        for _ in 0..<4 {
            let b = bytes[index]
            index += 1
            let nibble: UInt16
            switch b {
            case 0x30...0x39: nibble = UInt16(b - 0x30)
            case 0x61...0x66: nibble = UInt16(b - 0x61) + 10
            case 0x41...0x46: nibble = UInt16(b - 0x41) + 10
            default: throw JSONError.syntax
            }
            value = (value << 4) | nibble
        }
        return value
    }

    private mutating func parseNumber() throws -> JSONValue {
        let start = index
        if index < bytes.count && bytes[index] == 0x2D {
            index += 1
        }
        guard index < bytes.count else { throw JSONError.syntax }
        if bytes[index] == 0x30 {
            index += 1
        } else if bytes[index] >= 0x31 && bytes[index] <= 0x39 {
            index += 1
            while index < bytes.count && bytes[index] >= 0x30 && bytes[index] <= 0x39 {
                index += 1
            }
        } else {
            throw JSONError.syntax
        }
        if index < bytes.count {
            let next = bytes[index]
            if next == 0x2E || next == 0x65 || next == 0x45 {
                throw JSONError.numberNotInteger
            }
        }
        guard let literal = String(validating: Array(bytes[start..<index]), as: UTF8.self) else {
            throw JSONError.syntax
        }
        guard let value = Int64(literal) else { throw JSONError.syntax }
        return .int(value)
    }

    private mutating func expectLiteral(_ literal: String) throws {
        let expected = Array(literal.utf8)
        guard index + expected.count <= bytes.count else { throw JSONError.syntax }
        for (offset, byte) in expected.enumerated() where bytes[index + offset] != byte {
            throw JSONError.syntax
        }
        index += expected.count
    }
}

func utf8Less(_ lhs: String, _ rhs: String) -> Bool {
    let left = Array(lhs.utf8)
    let right = Array(rhs.utf8)
    var i = 0
    while i < left.count && i < right.count {
        if left[i] != right[i] { return left[i] < right[i] }
        i += 1
    }
    return left.count < right.count
}

func canonicalJSON(_ value: JSONValue) -> [UInt8] {
    var out: [UInt8] = []
    out.reserveCapacity(256)
    appendCanonical(value, into: &out)
    return out
}

private func appendCanonical(_ value: JSONValue, into out: inout [UInt8]) {
    switch value {
    case let .object(pairs):
        out.append(0x7B)
        let sorted = pairs.sorted { utf8Less($0.key, $1.key) }
        for (offset, pair) in sorted.enumerated() {
            if offset > 0 { out.append(0x2C) }
            appendCanonicalString(pair.key, into: &out)
            out.append(0x3A)
            appendCanonical(pair.value, into: &out)
        }
        out.append(0x7D)
    case let .array(items):
        out.append(0x5B)
        for (offset, item) in items.enumerated() {
            if offset > 0 { out.append(0x2C) }
            appendCanonical(item, into: &out)
        }
        out.append(0x5D)
    case let .string(text):
        appendCanonicalString(text, into: &out)
    case let .int(number):
        out.append(contentsOf: Array(String(number).utf8))
    case let .bool(flag):
        out.append(contentsOf: Array((flag ? "true" : "false").utf8))
    case .null:
        out.append(contentsOf: Array("null".utf8))
    }
}

private let hexDigits: [UInt8] = Array("0123456789abcdef".utf8)

private func appendCanonicalString(_ text: String, into out: inout [UInt8]) {
    out.append(0x22)
    for byte in text.utf8 {
        switch byte {
        case 0x22:
            out.append(0x5C)
            out.append(0x22)
        case 0x5C:
            out.append(0x5C)
            out.append(0x5C)
        case 0x08:
            out.append(0x5C)
            out.append(0x62)
        case 0x09:
            out.append(0x5C)
            out.append(0x74)
        case 0x0A:
            out.append(0x5C)
            out.append(0x6E)
        case 0x0C:
            out.append(0x5C)
            out.append(0x66)
        case 0x0D:
            out.append(0x5C)
            out.append(0x72)
        case 0x00...0x1F:
            out.append(0x5C)
            out.append(0x75)
            out.append(0x30)
            out.append(0x30)
            out.append(hexDigits[Int(byte >> 4)])
            out.append(hexDigits[Int(byte & 0x0F)])
        default:
            // Note: this loop walks UTF-8 bytes, so multi-byte scalars pass through
            // untouched, matching Python's ensure_ascii=False output.
            out.append(byte)
        }
    }
    out.append(0x22)
}

func jsonString(_ text: String) -> JSONValue { .string(text) }
func jsonInt(_ number: Int) -> JSONValue { .int(Int64(number)) }
func jsonInt(_ number: Int64) -> JSONValue { .int(number) }
func jsonBool(_ flag: Bool) -> JSONValue { .bool(flag) }
func jsonObject(_ pairs: [(String, JSONValue)]) -> JSONValue { .object(pairs) }
func jsonArray(_ items: [JSONValue]) -> JSONValue { .array(items) }
