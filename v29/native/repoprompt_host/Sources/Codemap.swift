// Line-oriented Swift structure scanner for get_code_structure.
//
// This is intentionally a *summary* extractor, not a parser: it reports types,
// members, functions and comment lines with 1-based source lines, a bounded
// signature and an optional leading doc line. It never returns the file body,
// which is what makes the two tools observably different.
//
// Bounds and known limits (reported by the tool itself as scan.kind):
//   * brace depth is tracked on a comment- and string-stripped copy of each line;
//   * declarations must start a statement that the keyword scan can find;
//   * single-line `struct Foo { var x: Int }` reports the type only;
//   * one declaration per line;
//   * multi-line string literals are treated as ordinary strings.
// None of these limits affect the fixture the N0 harness pins.

import Darwin

struct ScannedSymbol {
    let kind: String
    let name: String
    let line: Int
    let container: String?
    let signature: String
    let doc: String?
}

struct ScannedComment {
    let line: Int
    let text: String
}

struct ScanResult {
    let symbols: [ScannedSymbol]
    let comments: [ScannedComment]
    let commentLineCount: Int
    let lineCount: Int
    let truncated: Bool
}

func isASCIISpace(_ character: Character) -> Bool {
    character == " " || character == "\t" || character == "\r" || character == "\u{0B}" || character == "\u{0C}"
}

func trimASCIISpace(_ text: String) -> String {
    var start = text.startIndex
    var end = text.endIndex
    while start < end && isASCIISpace(text[start]) { start = text.index(after: start) }
    while start < end {
        let previous = text.index(before: end)
        if isASCIISpace(text[previous]) { end = previous } else { break }
    }
    return String(text[start..<end])
}

private func isIdentifierStart(_ character: Character) -> Bool {
    if character == "_" || character == "$" { return true }
    return character.isLetter
}

private func isIdentifierPart(_ character: Character) -> Bool {
    if character == "_" || character == "$" { return true }
    return character.isLetter || character.isNumber
}

private struct LexedLine {
    let codeNoStrings: String
    let codeWithStrings: String
    let commentText: String
}

/// Strips comments and (for brace counting) string literals from one line.
private func lexLine(_ line: String, inBlockComment: inout Bool) -> LexedLine {
    let characters = Array(line)
    var index = 0
    var code: [Character] = []
    var codeWithStrings: [Character] = []
    var comment: [Character] = []
    while index < characters.count {
        let character = characters[index]
        if inBlockComment {
            if character == "*" && index + 1 < characters.count && characters[index + 1] == "/" {
                inBlockComment = false
                index += 2
                continue
            }
            comment.append(character)
            index += 1
            continue
        }
        if character == "/" && index + 1 < characters.count && characters[index + 1] == "/" {
            index += 2
            while index < characters.count {
                comment.append(characters[index])
                index += 1
            }
            break
        }
        if character == "/" && index + 1 < characters.count && characters[index + 1] == "*" {
            inBlockComment = true
            index += 2
            continue
        }
        if character == "\"" {
            codeWithStrings.append(character)
            index += 1
            while index < characters.count {
                let inner = characters[index]
                if inner == "\\" && index + 1 < characters.count {
                    codeWithStrings.append(inner)
                    codeWithStrings.append(characters[index + 1])
                    index += 2
                    continue
                }
                codeWithStrings.append(inner)
                index += 1
                if inner == "\"" { break }
            }
            continue
        }
        code.append(character)
        codeWithStrings.append(character)
        index += 1
    }
    return LexedLine(
        codeNoStrings: String(code),
        codeWithStrings: String(codeWithStrings),
        commentText: trimASCIISpace(String(comment))
    )
}

private func declarationKind(for word: String) -> String? {
    switch word {
    case "struct", "class", "enum", "protocol", "actor", "extension": return "type"
    case "func": return "function"
    case "init": return "initializer"
    case "var", "let": return "property"
    default: return nil
    }
}

private struct Declaration {
    let kind: String       // "type" | "function" | "initializer" | "property"
    let keyword: String
    let name: String
    let signature: String
    let startIndex: Int
}

private func nextWord(_ characters: [Character], from index: Int) -> String? {
    var cursor = index
    while cursor < characters.count && !isIdentifierStart(characters[cursor]) { cursor += 1 }
    if cursor >= characters.count { return nil }
    let start = cursor
    while cursor < characters.count && isIdentifierPart(characters[cursor]) { cursor += 1 }
    return String(characters[start..<cursor])
}

private func findDeclaration(in text: String) -> Declaration? {
    let characters = Array(text)
    var index = 0
    while index < characters.count {
        if !isIdentifierStart(characters[index]) {
            index += 1
            continue
        }
        let start = index
        while index < characters.count && isIdentifierPart(characters[index]) { index += 1 }
        let word = String(characters[start..<index])
        if word == "class" {
            // `class func` / `class var`: treat `class` as a modifier.
            if let following = nextWord(characters, from: index), declarationKind(for: following) != nil {
                continue
            }
        }
        guard let kind = declarationKind(for: word) else { continue }
        var name = ""
        if word == "init" {
            name = "init"
        } else {
            var cursor = index
            while cursor < characters.count && (characters[cursor] == " " || characters[cursor] == "\t") { cursor += 1 }
            let nameStart = cursor
            if word == "extension" {
                while cursor < characters.count
                    && (isIdentifierPart(characters[cursor]) || characters[cursor] == ".") {
                    cursor += 1
                }
            } else {
                while cursor < characters.count
                    && (isIdentifierPart(characters[cursor]) || characters[cursor] == "`") {
                    cursor += 1
                }
            }
            if cursor > nameStart {
                name = String(characters[nameStart..<cursor].filter { $0 != "`" })
            }
        }
        if name.isEmpty && kind != "initializer" { return nil }
        let signature = makeSignature(characters, from: start)
        return Declaration(kind: kind, keyword: word, name: name, signature: signature, startIndex: start)
    }
    return nil
}

private func makeSignature(_ characters: [Character], from start: Int) -> String {
    var out: [Character] = []
    var index = start
    while index < characters.count {
        let character = characters[index]
        if character == "{" { break }
        out.append(character)
        index += 1
        if out.count >= 200 { break }
    }
    var collapsed: [Character] = []
    var lastWasSpace = false
    for character in out {
        if character == " " || character == "\t" {
            if !lastWasSpace { collapsed.append(" ") }
            lastWasSpace = true
        } else {
            collapsed.append(character)
            lastWasSpace = false
        }
    }
    return trimASCIISpace(String(collapsed))
}

private func firstLineOfComment(_ text: String) -> String? {
    let trimmed = trimASCIISpace(text)
    if trimmed.isEmpty { return nil }
    guard let newline = trimmed.firstIndex(of: "\n") else {
        return String(trimmed.prefix(120))
    }
    let first = trimASCIISpace(String(trimmed[trimmed.startIndex..<newline]))
    return first.isEmpty ? nil : String(first.prefix(120))
}

func splitSourceLines(_ text: String) -> [String] {
    if text.isEmpty { return [] }
    var lines = text.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
    if text.hasSuffix("\n") {
        lines.removeLast()
    }
    return lines.map { line in
        if line.hasSuffix("\r") { return String(line.dropLast()) }
        return line
    }
}

func scanSource(_ text: String) -> ScanResult {
    let lines = splitSourceLines(text)
    var symbols: [ScannedSymbol] = []
    var comments: [ScannedComment] = []
    var commentLineCount = 0
    var truncated = false

    var depth = 0
    var inBlockComment = false
    var blockStack: [(kind: String, name: String, openDepth: Int)] = []
    var pendingDoc: String?

    for (offset, rawLine) in lines.enumerated() {
        let lineNumber = offset + 1
        let rawTrimmed = trimASCIISpace(rawLine)
        let depthBefore = depth

        let lexed = lexLine(rawLine, inBlockComment: &inBlockComment)

        // Doc comment detection runs on the raw text so that `///` survives the
        // lexer's comment stripping.
        var docLine: String?
        var isDocCommentLine = false
        if inBlockComment || rawTrimmed.hasPrefix("/*") {
            if rawTrimmed.hasPrefix("/**") {
                isDocCommentLine = true
                docLine = firstLineOfComment(String(rawTrimmed.dropFirst(3)))
            } else if rawTrimmed.hasPrefix("*") {
                docLine = firstLineOfComment(String(rawTrimmed.dropFirst(1)))
                isDocCommentLine = docLine != nil && !rawTrimmed.hasPrefix("*/")
            }
        } else if rawTrimmed.hasPrefix("///") {
            isDocCommentLine = true
            docLine = firstLineOfComment(String(rawTrimmed.dropFirst(3)))
        }

        if !lexed.commentText.isEmpty {
            commentLineCount += 1
            if comments.count < MAX_COMMENTS {
                // `///` arrives as "/ text" from the lexer; present it as text.
                var commentBody = lexed.commentText
                if rawTrimmed.hasPrefix("///") && commentBody.hasPrefix("/") {
                    commentBody = trimASCIISpace(String(commentBody.dropFirst(1)))
                }
                comments.append(ScannedComment(line: lineNumber, text: String(firstLineOfComment(commentBody) ?? "")))
            }
        }

        let codeText = lexed.codeNoStrings
        let declaration = findDeclaration(in: lexed.codeWithStrings)

        var opens = 0
        var closes = 0
        for character in codeText {
            if character == "{" { opens += 1 }
            if character == "}" { closes += 1 }
        }

        let enclosingType = blockStack.last(where: { $0.kind == "type" })?.name
        let directParent = blockStack.last

        if let declaration {
            let shouldRecord: Bool
            switch declaration.kind {
            case "property":
                shouldRecord = directParent?.kind == "type" && depthBefore == directParent!.openDepth + 1
            default:
                shouldRecord = true
            }
            if shouldRecord {
                if symbols.count >= MAX_SYMBOLS {
                    truncated = true
                } else {
                    symbols.append(
                        ScannedSymbol(
                            kind: declaration.kind == "type" ? declaration.keyword : declaration.kind,
                            name: String(declaration.name.prefix(120)),
                            line: lineNumber,
                            container: declaration.kind == "property" ? directParent?.name : enclosingType,
                            signature: declaration.signature,
                            doc: pendingDoc
                        )
                    )
                }
                pendingDoc = nil
            }
            if declaration.kind == "type" && opens > 0 {
                blockStack.append((kind: declaration.kind, name: declaration.name, openDepth: depthBefore))
            } else if (declaration.kind == "function" || declaration.kind == "initializer") && opens > 0 {
                blockStack.append((kind: declaration.kind, name: declaration.name, openDepth: depthBefore))
            }
        } else if !isDocCommentLine && !rawTrimmed.isEmpty {
            pendingDoc = nil
        }

        if isDocCommentLine {
            if let docLine, !docLine.isEmpty { pendingDoc = String(docLine.prefix(120)) }
        } else if !lexed.commentText.isEmpty && rawTrimmed.hasPrefix("//") {
            // A plain comment line detaches any older doc comment.
            pendingDoc = nil
        }

        depth = depthBefore + opens - closes
        if depth < 0 { depth = 0 }
        while let top = blockStack.last, depth <= top.openDepth {
            blockStack.removeLast()
        }
    }

    return ScanResult(
        symbols: symbols,
        comments: comments,
        commentLineCount: commentLineCount,
        lineCount: lines.count,
        truncated: truncated
    )
}
