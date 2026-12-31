// Path containment for the read-only fixture root.
//
// The gate is deliberately built from openat(2) + O_NOFOLLOW rather than from
// string concatenation plus realpath, so a symlink component can never be
// traversed even if it is swapped in concurrently: every hop is a directory fd
// opened with O_NOFOLLOW|O_DIRECTORY and the final object is opened with
// O_NOFOLLOW and fstat(2)-checked to be a regular file. The bytes that are read
// therefore come from the very inode that was validated.
//
// Residual (documented, not claimed closed by N0): a same-UID writer can still
// replace the *name* between hops; the host then reads a coherent different
// inode with identical containment properties. Cross-UID isolation, sandboxing
// and protected staging are N2 scope.

import Darwin

enum PathFailure: Error {
    case absolute
    case traversal
    case invalid
    case notFound
    case symlink
    case notRegular
    case unreadable
    case tooLarge
}

func errorCode(for failure: PathFailure) -> String {
    switch failure {
    case .absolute: return "path_absolute"
    case .traversal: return "path_traversal"
    case .invalid: return "path_invalid"
    case .notFound: return "path_not_found"
    case .symlink: return "path_symlink"
    case .notRegular: return "path_not_regular"
    case .unreadable: return "path_unreadable"
    case .tooLarge: return "file_too_large"
    }
}

struct RootGate {
    let canonicalPath: String
    let rootFD: Int32
}

private func errnoFailure() -> PathFailure {
    switch errno {
    case ENOENT, ENOTDIR: return .notFound
    case ELOOP: return .symlink
    case EACCES, EPERM: return .unreadable
    default: return .unreadable
    }
}

struct RootFailure: Error {
    let code: String
}

func makeRootGate(raw: String) -> Result<RootGate, RootFailure> {
    if raw.isEmpty { return .failure(RootFailure(code: "root_unavailable")) }
    if !raw.hasPrefix("/") { return .failure(RootFailure(code: "root_not_absolute")) }
    if raw.utf8.count > 4_096 { return .failure(RootFailure(code: "root_unavailable")) }
    var info = stat()
    if lstat(raw, &info) != 0 { return .failure(RootFailure(code: "root_unavailable")) }
    let kind = info.st_mode & S_IFMT
    if kind == S_IFLNK { return .failure(RootFailure(code: "root_symlink")) }
    if kind != S_IFDIR { return .failure(RootFailure(code: "root_not_directory")) }
    guard let resolved = realpath(raw, nil) else { return .failure(RootFailure(code: "root_unavailable")) }
    let canonical = String(cString: resolved)
    free(resolved)
    let fd = open(canonical, O_RDONLY | O_DIRECTORY | O_CLOEXEC)
    if fd < 0 { return .failure(RootFailure(code: "root_unavailable")) }
    return .success(RootGate(canonicalPath: canonical, rootFD: fd))
}

func splitRelativePath(_ raw: String) -> Result<[String], PathFailure> {
    if raw.isEmpty { return .failure(.invalid) }
    if raw.hasPrefix("/") { return .failure(.absolute) }
    if raw.utf8.count > 4_096 { return .failure(.invalid) }
    if raw.contains("\0") { return .failure(.invalid) }
    let parts = raw.split(separator: "/", omittingEmptySubsequences: false).map(String.init)
    if parts.isEmpty || parts.count > 32 { return .failure(.invalid) }
    for part in parts {
        if part.isEmpty { return .failure(.invalid) }
        if part == "." || part == ".." { return .failure(.traversal) }
        if part.utf8.count > 255 { return .failure(.invalid) }
    }
    return .success(parts)
}

/// Returns an fd positioned at byte 0 plus the fstat-reported size.
func openReadOnly(relative raw: String, gate: RootGate) throws -> (fd: Int32, byteCount: Int) {
    let components: [String]
    switch splitRelativePath(raw) {
    case let .success(parts): components = parts
    case let .failure(reason): throw reason
    }

    var openDirectories: [Int32] = []
    var currentFD = gate.rootFD
    defer {
        for fd in openDirectories { close(fd) }
    }

    for (index, component) in components.enumerated() {
        let isLast = index == components.count - 1
        let flags = isLast
            ? (O_RDONLY | O_NOFOLLOW | O_CLOEXEC)
            : (O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        let fd = openat(currentFD, component, flags, 0)
        if fd < 0 {
            // ENOTDIR is also what O_NOFOLLOW|O_DIRECTORY reports for a symlink
            // on macOS, so classify symlink components explicitly.
            var probe = stat()
            if fstatat(currentFD, component, &probe, AT_SYMLINK_NOFOLLOW) == 0,
               (probe.st_mode & S_IFMT) == S_IFLNK {
                throw PathFailure.symlink
            }
            throw errnoFailure()
        }
        if isLast {
            var info = stat()
            if fstat(fd, &info) != 0 {
                close(fd)
                throw PathFailure.unreadable
            }
            guard (info.st_mode & S_IFMT) == S_IFREG else {
                close(fd)
                throw PathFailure.notRegular
            }
            let size = Int(info.st_size)
            if size > MAX_FILE_BYTES {
                close(fd)
                throw PathFailure.tooLarge
            }
            return (fd: fd, byteCount: size)
        }
        openDirectories.append(fd)
        currentFD = fd
    }
    throw PathFailure.invalid
}

/// Reads the whole file behind fd, refusing anything above MAX_FILE_BYTES.
func readAllBytes(fd: Int32, sizeHint: Int) throws -> [UInt8] {
    var out: [UInt8] = []
    out.reserveCapacity(min(max(sizeHint, 0), 65_536))
    let chunkSize = 65_536
    var buffer = [UInt8](repeating: 0, count: chunkSize)
    while true {
        let obtained = buffer.withUnsafeMutableBytes { raw -> Int in
            guard let base = raw.baseAddress else { return -1 }
            return Darwin.read(fd, base, chunkSize)
        }
        if obtained == 0 { break }
        if obtained < 0 {
            if errno == EINTR { continue }
            throw PathFailure.unreadable
        }
        out.append(contentsOf: buffer[0..<obtained])
        if out.count > MAX_FILE_BYTES { throw PathFailure.tooLarge }
    }
    return out
}

func readFileBytes(relative raw: String, gate: RootGate) throws -> [UInt8] {
    let opened = try openReadOnly(relative: raw, gate: gate)
    defer { close(opened.fd) }
    return try readAllBytes(fd: opened.fd, sizeHint: opened.byteCount)
}

func sha256HexOfFile(atPath path: String) -> String? {
    let fd = open(path, O_RDONLY | O_CLOEXEC)
    if fd < 0 { return nil }
    defer { close(fd) }
    guard let bytes = try? readAllBytes(fd: fd, sizeHint: 0) else { return nil }
    return sha256Hex(bytes)
}

func fileSizeBytes(atPath path: String) -> Int? {
    var info = stat()
    if stat(path, &info) != 0 { return nil }
    guard (info.st_mode & S_IFMT) == S_IFREG else { return nil }
    return Int(info.st_size)
}
