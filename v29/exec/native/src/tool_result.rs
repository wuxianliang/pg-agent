//! Guard-local durable tool-result buffering.
//!
//! A process response is written exactly once to a private `O_EXCL` file beneath the
//! owner-supplied evidence directory before any outcome or settlement callback.  The
//! file bytes are the exact response-frame bytes; the deterministic filename binds the
//! execution/attempt key without putting untrusted execution text in a path.  The
//! writer flushes and fsyncs both the file and its containing directory before the
//! path/digest may cross into the ledger handoff.  Restart recovery reads this durable
//! copy instead of re-running the tool.

use std::fs::{File, OpenOptions};
use std::io::{self, Write};
use std::path::{Path, PathBuf};

use v25_core::digest::sha256_hex;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BufferedToolResult {
    pub path: PathBuf,
    pub digest: String,
    pub len: usize,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum BufferError {
    AlreadyExists { existing: BufferedToolResult },
    Corrupt { path: PathBuf },
    Io,
}

impl BufferError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::AlreadyExists { .. } => "tool_result_already_exists",
            Self::Corrupt { .. } => "tool_result_corrupt",
            Self::Io => "tool_result_io_failed",
        }
    }
}

fn sync_directory(path: &Path) -> io::Result<()> {
    File::open(path)?.sync_all()
}

fn read_verified(path: &Path, expected_digest: &str) -> Result<BufferedToolResult, BufferError> {
    let bytes = std::fs::read(path).map_err(|_| BufferError::Io)?;
    let digest = sha256_hex(&bytes);
    if digest != expected_digest {
        return Err(BufferError::Corrupt { path: path.to_path_buf() });
    }
    Ok(BufferedToolResult { path: path.to_path_buf(), digest, len: bytes.len() })
}

/// Guard-local append-only buffer slot for exactly one execution attempt.
///
/// The digest is carried in the filename so the crash-recovery reader has a durable,
/// independent digest even when the owner crashes before PostgreSQL promotion.  There
/// is no update or truncate operation.
#[derive(Debug, Clone)]
pub struct ToolResultBuffer {
    root: PathBuf,
    execution_id: String,
    attempt: u32,
}

impl ToolResultBuffer {
    pub fn new(root: impl AsRef<Path>, execution_id: &str, attempt: u32) -> Self {
        Self {
            root: root.as_ref().to_path_buf(),
            execution_id: execution_id.to_owned(),
            attempt,
        }
    }

    pub fn key_digest(execution_id: &str, attempt: u32) -> String {
        let key = format!("v29-tool-result-path\0{execution_id}\0{attempt}");
        sha256_hex(key.as_bytes())
    }

    pub fn file_name(execution_id: &str, attempt: u32, payload_digest: &str) -> String {
        format!(
            "tool-result-{}-{}.bin",
            Self::key_digest(execution_id, attempt),
            payload_digest
        )
    }

    pub fn path_for(
        root: impl AsRef<Path>,
        execution_id: &str,
        attempt: u32,
        payload_digest: &str,
    ) -> PathBuf {
        root.as_ref().join(Self::file_name(execution_id, attempt, payload_digest))
    }

    fn prefix(&self) -> String {
        format!("tool-result-{}-", Self::key_digest(&self.execution_id, self.attempt))
    }

    fn find_path(&self) -> Result<Option<PathBuf>, BufferError> {
        let prefix = self.prefix();
        let entries = std::fs::read_dir(&self.root).map_err(|_| BufferError::Io)?;
        let mut found = Vec::new();
        for entry in entries {
            let entry = entry.map_err(|_| BufferError::Io)?;
            let name = entry.file_name();
            let Some(name) = name.to_str() else { continue };
            if name.starts_with(&prefix) && name.ends_with(".bin") {
                found.push(entry.path());
            }
        }
        match found.len() {
            0 => Ok(None),
            1 => Ok(Some(found.remove(0))),
            _ => Err(BufferError::Corrupt { path: self.root.clone() }),
        }
    }

    /// Return the verified existing slot, or `None` when no response has been made
    /// durable for this exact execution/attempt.
    pub fn inspect(&self) -> Result<Option<BufferedToolResult>, BufferError> {
        let Some(path) = self.find_path()? else { return Ok(None) };
        let metadata = std::fs::symlink_metadata(&path).map_err(|_| BufferError::Io)?;
        if !metadata.file_type().is_file() || metadata.file_type().is_symlink() {
            return Err(BufferError::Corrupt { path });
        }
        let Some(name) = path.file_name().and_then(|value| value.to_str()) else {
            return Err(BufferError::Corrupt { path });
        };
        let Some(digest) = name
            .strip_prefix(&self.prefix())
            .and_then(|value| value.strip_suffix(".bin"))
        else {
            return Err(BufferError::Corrupt { path });
        };
        if digest.len() != 64 || !digest.bytes().all(|byte| byte.is_ascii_hexdigit()) {
            return Err(BufferError::Corrupt { path });
        }
        read_verified(&path, digest).map(Some)
    }

    /// Write exact response bytes exactly once, then fsync file and directory in that
    /// order.  A pre-existing slot is never overwritten, even if bytes are identical.
    pub fn write_exact_once(&self, bytes: &[u8]) -> Result<BufferedToolResult, BufferError> {
        if let Some(existing) = self.inspect()? {
            return Err(BufferError::AlreadyExists { existing });
        }
        let digest = sha256_hex(bytes);
        let path = Self::path_for(&self.root, &self.execution_id, self.attempt, &digest);
        let mut options = OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        let mut file = options.open(&path).map_err(|error| {
            if error.kind() == io::ErrorKind::AlreadyExists {
                match self.inspect() {
                    Ok(Some(existing)) => BufferError::AlreadyExists { existing },
                    _ => BufferError::Io,
                }
            } else {
                BufferError::Io
            }
        })?;
        file.write_all(bytes).map_err(|_| BufferError::Io)?;
        file.flush().map_err(|_| BufferError::Io)?;
        file.sync_all().map_err(|_| BufferError::Io)?;
        drop(file);
        sync_directory(&self.root).map_err(|_| BufferError::Io)?;
        read_verified(&path, &digest)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp_root() -> PathBuf {
        let root = std::env::temp_dir().join(format!(
            "v29-tool-result-test-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .expect("time")
                .as_nanos()
        ));
        std::fs::create_dir(&root).expect("root");
        root
    }

    #[test]
    fn exact_bytes_are_durable_and_duplicate_write_never_overwrites() {
        let root = temp_root();
        let buffer = ToolResultBuffer::new(&root, "exec-a", 1);
        let first = buffer.write_exact_once(b"{\"ok\":true}\n").expect("write");
        assert_eq!(first.digest, sha256_hex(b"{\"ok\":true}\n"));
        assert!(first.path.file_name().expect("name").to_string_lossy().contains(&first.digest));
        assert_eq!(std::fs::read(&first.path).expect("read"), b"{\"ok\":true}\n");
        let duplicate = buffer.write_exact_once(b"attacker").expect_err("duplicate");
        match duplicate {
            BufferError::AlreadyExists { existing } => assert_eq!(existing, first),
            other => panic!("wrong duplicate result: {other:?}"),
        }
        assert_eq!(std::fs::read(&first.path).expect("read"), b"{\"ok\":true}\n");
        assert_eq!(buffer.inspect().expect("inspect"), Some(first));
        std::fs::remove_dir_all(&root).expect("cleanup");
    }

    #[test]
    fn corrupted_bytes_are_never_a_valid_recovery_result() {
        let root = temp_root();
        let buffer = ToolResultBuffer::new(&root, "exec-a", 1);
        let first = buffer.write_exact_once(b"exact\n").expect("write");
        std::fs::write(&first.path, b"corrupt\n").expect("corrupt");
        assert!(matches!(buffer.inspect(), Err(BufferError::Corrupt { .. })));
        std::fs::remove_dir_all(&root).expect("cleanup");
    }

    #[test]
    fn key_changes_the_deterministic_path() {
        let root = temp_root();
        let digest = "a".repeat(64);
        let one = ToolResultBuffer::path_for(&root, "exec-a", 1, &digest);
        let two = ToolResultBuffer::path_for(&root, "exec-a", 2, &digest);
        let other = ToolResultBuffer::path_for(&root, "exec-b", 1, &digest);
        assert_ne!(one, two);
        assert_ne!(one, other);
        assert!(one.starts_with(&root));
        std::fs::remove_dir_all(&root).expect("cleanup");
    }
}
