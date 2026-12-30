//! Wire order is lexicographic in declaration order, never in opaque handle order.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub(crate) struct EntryKey<'a> {
    pub kind: u8,
    pub registration_id: &'a str,
    pub registration_version: i64,
    pub op: &'a str,
}

// The catalog admits only the latest version per ID and has a unique (ID,
// version) key. Exercise the unreachable ties on the actual production key.
#[cfg(test)]
mod tests {
    use super::EntryKey;

    const FIRST: EntryKey<'static> = EntryKey {
        kind: 1,
        registration_id: "a",
        registration_version: 2,
        op: "z",
    };

    #[test]
    fn registration_id_precedes_version_and_op() {
        assert!(
            FIRST
                < EntryKey {
                    registration_id: "b",
                    registration_version: 1,
                    op: "a",
                    ..FIRST
                }
        );
    }

    #[test]
    fn numeric_version_precedes_op() {
        assert!(
            FIRST
                < EntryKey {
                    registration_version: 10,
                    op: "a",
                    ..FIRST
                }
        );
    }

    #[test]
    fn op_breaks_equal_id_and_version() {
        assert!(EntryKey { op: "a", ..FIRST } < FIRST);
    }
}
