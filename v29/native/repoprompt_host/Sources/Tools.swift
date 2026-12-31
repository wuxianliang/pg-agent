// The two implemented read-only tools.
//
// read_file          -> exact byte slice for a 1-based line page, explicit
//                       `truncated` / `line_truncated` / `next_offset`, never
//                       splits a UTF-8 scalar.
// get_code_structure -> types, members, functions and comment lines with
//                       bounded signatures, never the file body.
//
// Both return a `file_sha256` of the whole file so a caller can bind a receipt
// to exact content without trusting the child's prose.

import Darwin

struct ToolFailure: Error {
    let code: String
}

private func utf8BoundaryCut(_ bytes: [UInt8], _ limit: Int) -> Int {
    var cut = min(limit, bytes.count)
    while cut > 0 && cut < bytes.count {
        if (bytes[cut] & 0xC0) != 0x80 { break }
        cut -= 1
    }
    return max(cut, 0)
}

private struct LineIndex {
    let starts: [Int]
    let ends: [Int]
    let totalLines: Int
}

private func buildLineIndex(_ bytes: [UInt8]) -> LineIndex {
    var starts: [Int] = [0]
    var ends: [Int] = []
    for (offset, byte) in bytes.enumerated() where byte == 0x0A {
        ends.append(offset)
        starts.append(offset + 1)
    }
    if starts.count > ends.count {
        if let last = starts.last, last >= bytes.count {
            // The file ends with a newline: there is no phantom final line.
            starts.removeLast()
        } else {
            ends.append(bytes.count)
        }
    }
    return LineIndex(starts: starts, ends: ends, totalLines: ends.count)
}

func readFileResult(gate: RootGate, path: String, offset: Int, limit: Int) throws -> JSONValue {
    let bytes: [UInt8]
    do {
        bytes = try readFileBytes(relative: path, gate: gate)
    } catch let failure as PathFailure {
        throw ToolFailure(code: errorCode(for: failure))
    }
    guard String(validating: bytes, as: UTF8.self) != nil else {
        throw ToolFailure(code: "not_utf8_text")
    }
    let index = buildLineIndex(bytes)
    let totalLines = index.totalLines
    let fileDigest = digestString(bytes)

    if totalLines == 0 {
        if offset > 1 { throw ToolFailure(code: "offset_out_of_range") }
        return jsonObject([
            ("bytes_returned", jsonInt(0)),
            ("content", jsonString("")),
            ("file_sha256", jsonString(fileDigest)),
            ("limit", jsonInt(limit)),
            ("line_truncated", jsonBool(false)),
            ("next_offset", .null),
            ("offset", jsonInt(offset)),
            ("path", jsonString(path)),
            ("returned_lines", jsonInt(0)),
            ("total_lines", jsonInt(0)),
            ("truncated", jsonBool(false)),
        ])
    }
    guard offset <= totalLines else { throw ToolFailure(code: "offset_out_of_range") }

    let start = offset - 1
    var end = min(start + limit, totalLines)
    func endExclusive(_ lineEnd: Int) -> Int {
        if lineEnd >= totalLines { return bytes.count }
        return index.starts[lineEnd]
    }

    var sliceEnd = endExclusive(end)
    while end > start + 1 && sliceEnd - index.starts[start] > MAX_CONTENT_BYTES {
        end -= 1
        sliceEnd = endExclusive(end)
    }

    var returnedLines = end - start
    var lineTruncated = false
    var nextOffset: Int?
    var contentBytes: [UInt8]

    if sliceEnd - index.starts[start] > MAX_CONTENT_BYTES {
        // A single line is over budget: cut inside it on a UTF-8 boundary and
        // skip the remainder so the next page never re-reads the same line.
        let lineStart = index.starts[start]
        let lineEnd = index.ends[start]
        let cut = utf8BoundaryCut(bytes, lineStart + MAX_CONTENT_BYTES)
        let bounded = max(cut, lineStart)
        contentBytes = Array(bytes[lineStart..<min(bounded, lineEnd)])
        returnedLines = 1
        lineTruncated = true
        nextOffset = start + 2 <= totalLines ? start + 2 : nil
    } else {
        contentBytes = Array(bytes[index.starts[start]..<sliceEnd])
        nextOffset = end < totalLines ? end + 1 : nil
    }

    let truncated = lineTruncated || nextOffset != nil
    let content = String(decoding: contentBytes, as: UTF8.self)
    return jsonObject([
        ("bytes_returned", jsonInt(contentBytes.count)),
        ("content", jsonString(content)),
        ("file_sha256", jsonString(fileDigest)),
        ("limit", jsonInt(limit)),
        ("line_truncated", jsonBool(lineTruncated)),
        ("next_offset", nextOffset.map { jsonInt($0) } ?? .null),
        ("offset", jsonInt(offset)),
        ("path", jsonString(path)),
        ("returned_lines", jsonInt(returnedLines)),
        ("total_lines", jsonInt(totalLines)),
        ("truncated", jsonBool(truncated)),
    ])
}

func codeStructureResult(gate: RootGate, path: String) throws -> JSONValue {
    let bytes: [UInt8]
    do {
        bytes = try readFileBytes(relative: path, gate: gate)
    } catch let failure as PathFailure {
        throw ToolFailure(code: errorCode(for: failure))
    }
    guard let text = String(validating: bytes, as: UTF8.self) else {
        throw ToolFailure(code: "not_utf8_text")
    }
    let scan = scanSource(text)

    var typeCount = 0
    var functionCount = 0
    var initializerCount = 0
    var propertyCount = 0
    var symbolValues: [JSONValue] = []
    for symbol in scan.symbols {
        switch symbol.kind {
        case "function": functionCount += 1
        case "initializer": initializerCount += 1
        case "property": propertyCount += 1
        default: typeCount += 1
        }
        symbolValues.append(jsonObject([
            ("container", symbol.container.map { jsonString($0) } ?? .null),
            ("doc", symbol.doc.map { jsonString($0) } ?? .null),
            ("kind", jsonString(symbol.kind)),
            ("line", jsonInt(symbol.line)),
            ("name", jsonString(symbol.name)),
            ("signature", jsonString(symbol.signature)),
        ]))
    }
    let commentValues = scan.comments.map { comment in
        jsonObject([("line", jsonInt(comment.line)), ("text", jsonString(comment.text))])
    }
    let language = path.hasSuffix(".swift") ? "swift" : "text"
    return jsonObject([
        ("comment_lines", jsonInt(scan.commentLineCount)),
        ("comments", jsonArray(commentValues)),
        ("counts", jsonObject([
            ("functions", jsonInt(functionCount)),
            ("initializers", jsonInt(initializerCount)),
            ("properties", jsonInt(propertyCount)),
            ("types", jsonInt(typeCount)),
        ])),
        ("file_sha256", jsonString(digestString(bytes))),
        ("language", jsonString(language)),
        ("line_count", jsonInt(scan.lineCount)),
        ("path", jsonString(path)),
        ("scan", jsonObject([
            ("kind", jsonString("line_oriented_heuristic_v1")),
            ("max_comments", jsonInt(MAX_COMMENTS)),
            ("max_symbols", jsonInt(MAX_SYMBOLS)),
        ])),
        ("symbol_count", jsonInt(scan.symbols.count)),
        ("symbols", jsonArray(symbolValues)),
        ("truncated", jsonBool(scan.truncated)),
    ])
}
