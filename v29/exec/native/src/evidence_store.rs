//! Append-only local evidence with a durability barrier.
//!
//! Evidence is written locally and fsynced **before** any ledger write refers to it,
//! so a crash can only lose evidence that was never claimed, never the reverse. The
//! store never rewrites an existing entry: a duplicate reference is refused.

use std::collections::BTreeSet;
use std::fs::{File, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};

#[derive(Debug)]
pub enum StoreError {
    Duplicate,
    Io(String),
}

/// One append-only evidence file.
pub struct EvidenceStore {
    directory: PathBuf,
    written: BTreeSet<String>,
}

impl EvidenceStore {
    pub fn open(directory: impl AsRef<Path>) -> Result<EvidenceStore, StoreError> {
        let directory = directory.as_ref().to_path_buf();
        std::fs::create_dir_all(&directory).map_err(|error| StoreError::Io(error.to_string()))?;
        Ok(EvidenceStore { directory, written: BTreeSet::new() })
    }

    /// Append one evidence reference and its payload, then fsync the file.
    ///
    /// Returns the byte length written. A reference already present is a duplicate
    /// error rather than a silent overwrite.
    pub fn append(&mut self, reference: &str, payload: &[u8]) -> Result<usize, StoreError> {
        if self.written.contains(reference) {
            return Err(StoreError::Duplicate);
        }
        let path = self.directory.join(sanitize(reference));
        let mut file: File = OpenOptions::new()
            .create_new(true)
            .append(true)
            .open(&path)
            .map_err(|error| StoreError::Io(error.to_string()))?;
        file.write_all(payload).map_err(|error| StoreError::Io(error.to_string()))?;
        // The barrier is the point: the bytes must be durable before anything refers
        // to them.
        file.sync_all().map_err(|error| StoreError::Io(error.to_string()))?;
        self.written.insert(reference.to_string());
        Ok(payload.len())
    }

    pub fn contains(&self, reference: &str) -> bool {
        self.written.contains(reference)
    }

    pub fn directory(&self) -> &Path {
        &self.directory
    }
}

fn sanitize(reference: &str) -> String {
    reference
        .chars()
        .map(|character| match character {
            'a'..='z' | 'A'..='Z' | '0'..='9' | '-' | '_' | '.' => character,
            _ => '_',
        })
        .collect()
}
