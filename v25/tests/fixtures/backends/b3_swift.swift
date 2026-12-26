import Foundation
import Darwin

let args = CommandLine.arguments
if args.count > 2 && args[1] == "--guard-probe" {
    if args[2] == "inet" {
        let descriptor = socket(AF_INET, SOCK_STREAM, 0)
        var address = sockaddr_in()
        address.sin_family = sa_family_t(AF_INET)
        address.sin_port = in_port_t(UInt16(args[3])!.bigEndian)
        address.sin_addr = in_addr(s_addr: inet_addr("127.0.0.1"))
        let result = withUnsafePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                connect(descriptor, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        if result == 0 { exit(9) }
        print("inet_denied")
    } else {
        let descriptor = socket(AF_UNIX, SOCK_STREAM, 0)
        var address = sockaddr_un()
        address.sun_family = sa_family_t(AF_UNIX)
        let path = args[3].utf8CString
        withUnsafeMutablePointer(to: &address.sun_path) {
            $0.withMemoryRebound(to: CChar.self, capacity: path.count) {
                for (index, byte) in path.enumerated() { $0[index] = byte }
            }
        }
        let result = withUnsafePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                connect(descriptor, $0, socklen_t(MemoryLayout<sockaddr_un>.size))
            }
        }
        if result != 0 { exit(9) }
        "ping".withCString { _ = send(descriptor, $0, 4, 0) }
        var buffer = [CChar](repeating: 0, count: 5)
        _ = recv(descriptor, &buffer, 4, 0)
        if String(cString: buffer) != "ping" { exit(9) }
        print("unix_allowed")
    }
    exit(0)
}

func witnessMeta() -> [String: Any] {
    let argv = CommandLine.arguments
    return [
        "argc": argv.count,
        "argv": argv,
        "argv0": argv.first ?? "",
        "pid": ProcessInfo.processInfo.processIdentifier,
        "witness_hold_ms": 1800,
    ]
}

let request = try JSONSerialization.jsonObject(with: FileHandle.standardInput.readDataToEndOfFile()) as! [String: Any]
let operation = request["operation"] as! String
let result: [String: Any]
switch operation {
case "prepare": result = ["prepared": true]
case "invoke": result = ["value": ["text": "invoke:fixture", "truncated": false, "spill_path": ""], "meta": witnessMeta()]
case "release": result = ["released": true]
case "inspect": result = ["observed": "known"]
default: exit(2)
}
let data = try JSONSerialization.data(withJSONObject: ["ok": true, "result": result, "v": 2], options: [.sortedKeys])
FileHandle.standardOutput.write(data + Data("\n".utf8))
if operation == "invoke" {
    Thread.sleep(forTimeInterval: 1.8)
}
