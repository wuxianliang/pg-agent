// Minimal SHA-256 (FIPS 180-4). No external dependencies, no dynamic loading.
// Used for: artifact self-digest, per-tool descriptor digests, catalog digests,
// protocol digest and content digests. The Python harness re-computes every one
// of them with hashlib and compares.

import Darwin

private let sha256K: [UInt32] = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]

private func rotateRight(_ value: UInt32, _ count: UInt32) -> UInt32 {
    (value >> count) | (value << (32 - count))
}

struct Sha256 {
    private var state: [UInt32] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    ]
    private var pending: [UInt8] = []
    private var totalBytes: UInt64 = 0
    private var finished = false

    mutating func update(_ bytes: [UInt8]) {
        totalBytes = totalBytes &+ UInt64(bytes.count)
        pending.append(contentsOf: bytes)
        var offset = 0
        while pending.count - offset >= 64 {
            compress(pending, start: offset)
            offset += 64
        }
        if offset > 0 {
            pending.removeFirst(offset)
        }
    }

    mutating func finalize() -> [UInt8] {
        if finished { return digestBytes() }
        finished = true
        let bitLength = totalBytes &* 8
        pending.append(0x80)
        while pending.count % 64 != 56 {
            pending.append(0x00)
        }
        for shift in stride(from: 56, through: 0, by: -8) {
            pending.append(UInt8((bitLength >> UInt64(shift)) & 0xFF))
        }
        var offset = 0
        while offset < pending.count {
            compress(pending, start: offset)
            offset += 64
        }
        pending.removeAll()
        return digestBytes()
    }

    private func digestBytes() -> [UInt8] {
        var out: [UInt8] = []
        out.reserveCapacity(32)
        for word in state {
            out.append(UInt8((word >> 24) & 0xFF))
            out.append(UInt8((word >> 16) & 0xFF))
            out.append(UInt8((word >> 8) & 0xFF))
            out.append(UInt8(word & 0xFF))
        }
        return out
    }

    private mutating func compress(_ bytes: [UInt8], start: Int) {
        var words = [UInt32](repeating: 0, count: 64)
        for index in 0..<16 {
            let base = start + index * 4
            words[index] =
                (UInt32(bytes[base]) << 24)
                | (UInt32(bytes[base + 1]) << 16)
                | (UInt32(bytes[base + 2]) << 8)
                | UInt32(bytes[base + 3])
        }
        for index in 16..<64 {
            let s0 = rotateRight(words[index - 15], 7) ^ rotateRight(words[index - 15], 18) ^ (words[index - 15] >> 3)
            let s1 = rotateRight(words[index - 2], 17) ^ rotateRight(words[index - 2], 19) ^ (words[index - 2] >> 10)
            words[index] = words[index - 16] &+ s0 &+ words[index - 7] &+ s1
        }
        var a = state[0]
        var b = state[1]
        var c = state[2]
        var d = state[3]
        var e = state[4]
        var f = state[5]
        var g = state[6]
        var h = state[7]
        for index in 0..<64 {
            let s1 = rotateRight(e, 6) ^ rotateRight(e, 11) ^ rotateRight(e, 25)
            let choice = (e & f) ^ (~e & g)
            let temp1 = h &+ s1 &+ choice &+ sha256K[index] &+ words[index]
            let s0 = rotateRight(a, 2) ^ rotateRight(a, 13) ^ rotateRight(a, 22)
            let majority = (a & b) ^ (a & c) ^ (b & c)
            let temp2 = s0 &+ majority
            h = g
            g = f
            f = e
            e = d &+ temp1
            d = c
            c = b
            b = a
            a = temp1 &+ temp2
        }
        state[0] = state[0] &+ a
        state[1] = state[1] &+ b
        state[2] = state[2] &+ c
        state[3] = state[3] &+ d
        state[4] = state[4] &+ e
        state[5] = state[5] &+ f
        state[6] = state[6] &+ g
        state[7] = state[7] &+ h
    }
}

func sha256Bytes(_ bytes: [UInt8]) -> [UInt8] {
    var hasher = Sha256()
    hasher.update(bytes)
    return hasher.finalize()
}

func sha256Hex(_ bytes: [UInt8]) -> String {
    let digest = sha256Bytes(bytes)
    let digits: [UInt8] = Array("0123456789abcdef".utf8)
    var out: [UInt8] = []
    out.reserveCapacity(64)
    for byte in digest {
        out.append(digits[Int(byte >> 4)])
        out.append(digits[Int(byte & 0x0F)])
    }
    return String(decoding: out, as: UTF8.self)
}

func sha256Hex(_ text: String) -> String {
    sha256Hex(Array(text.utf8))
}

func digestString(_ bytes: [UInt8]) -> String {
    "sha256:" + sha256Hex(bytes)
}
