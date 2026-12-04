import Foundation

func stderrWrite(_ text: String) {
    FileHandle.standardError.write(Data(text.utf8))
}

func readInput(_ path: String) throws -> [UInt8] {
    let data = try Data(contentsOf: URL(fileURLWithPath: path))
    return Array(data)
}

func writeOutput(_ path: String, _ bytes: [UInt8]) throws {
    try Data(bytes).write(to: URL(fileURLWithPath: path))
}

func parseSchema(_ text: String) -> SchemaMode? {
    if text == "format" { return .format }
    if text == "envelope" { return .envelope }
    return nil
}

func runMain() -> Int32 {
    let args = CommandLine.arguments
    guard args.count == 6 else {
        stderrWrite("usage: \(args[0]) <encode|decode> <cbor|json> <format|envelope> <input> <output>\n")
        return 1
    }
    guard args[2] == "cbor" || args[2] == "json" else {
        stderrWrite("usage: codec must be cbor or json\n")
        return 1
    }
    guard let schema = parseSchema(args[3]) else {
        stderrWrite("usage: schema must be format or envelope\n")
        return 1
    }

    do {
        let input = try readInput(args[4])
        let output: [UInt8]
        if args[1] == "encode" {
            output = try encodeValue(codec: args[2], schema: schema, modelBytes: input)
        } else if args[1] == "decode" {
            output = try decodeValue(codec: args[2], schema: schema, wire: input)
        } else {
            stderrWrite("usage: operation must be encode or decode\n")
            return 1
        }
        try writeOutput(args[5], output)
        return 0
    } catch let reject as Reject {
        stderrWrite("REJECT \(reject.message)\n")
        return 2
    } catch {
        stderrWrite("IO \(error)\n")
        return 1
    }
}

exit(runMain())
