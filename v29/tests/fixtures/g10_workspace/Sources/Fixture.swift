// Fixture.swift — synthetic read-only workspace for the V29 G10 N0 harness.
//
// Every identifier in this file is deliberately unrelated to the file name, so
// neither tool's output can be reconstructed from `Sources/Fixture.swift`.

import Foundation

/// A monotonic tally owned by the synthetic fixture.
struct HollowLantern {
    /// Completed ticks; the fixture never decrements this value.
    var ticks: Int
    let label: String
}

/// Combines two offsets without reading or writing global state.
func quenchBaseline(_ lhs: Int, _ rhs: Int) -> Int {
    let folded = lhs + rhs
    return folded * 2
}

final class KestrelWitness {
    /// Rotating tag observed by the fixture reader.
    private(set) var tag: String

    init(tag: String) {
        self.tag = tag
    }

    /// Appends one marker character to the tag.
    func rotate() {
        tag += "!"
    }
}
