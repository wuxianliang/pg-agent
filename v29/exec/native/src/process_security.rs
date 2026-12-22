//! Trusted-root admission for the native process executor.
//!
//! V25 proves that the bytes it executes are the bytes it verified. V29 adds an
//! admin-owned *root*: a script is admissible only when its real path lives under a
//! root that root owns and that no unprivileged user can write. Both halves matter —
//! verified bytes in a world-writable directory are still attacker-chosen bytes.
//!
//! The checks are ordered so a race has to defeat four of them, not one:
//!
//! 1. the path is absolute and lexically clean;
//! 2. `canonicalize` resolves every symlink and the result stays under the root;
//! 3. the resolved path's owner and mode are acceptable for that root;
//! 4. after opening, `fstat` agrees with the earlier `stat` on device and inode, so a
//!    replacement between the check and the open is detected.
//!
//! Failure is always closed: `script` mode refuses, and nothing falls back to a less
//! strict mode.

use std::fs::{self, File};
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};

/// Why a script was refused.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Refusal {
    NotAbsolute,
    UncleanPath,
    Escape,
    Missing,
    WrongOwner,
    WritableByGroupOrWorld,
    NotRegularFile,
    Replaced,
    Symlink,
    NonCanonical,
}

impl Refusal {
    pub fn code(self) -> &'static str {
        match self {
            Refusal::NotAbsolute => "not_absolute",
            Refusal::UncleanPath => "unclean_path",
            Refusal::Escape => "escape",
            Refusal::Missing => "missing",
            Refusal::WrongOwner => "wrong_owner",
            Refusal::WritableByGroupOrWorld => "writable_by_group_or_world",
            Refusal::NotRegularFile => "not_regular_file",
            Refusal::Replaced => "replaced",
            Refusal::Symlink => "symlink_component",
            Refusal::NonCanonical => "noncanonical_path",
        }
    }
}

/// An admin-owned directory a script may be executed from.
#[derive(Debug, Clone)]
pub struct TrustedRoot {
    path: PathBuf,
    /// The uid that must own both the root and the script.
    pub owner_uid: u32,
}

impl TrustedRoot {
    /// Register a root. The path is canonicalized once, and a root that cannot be
    /// canonicalized is refused rather than skipped.
    pub fn new(path: impl AsRef<Path>, owner_uid: u32) -> Result<TrustedRoot, Refusal> {
        let raw = path.as_ref();
        if !raw.is_absolute() {
            return Err(Refusal::NotAbsolute);
        }
        let canonical = fs::canonicalize(raw).map_err(|_| Refusal::Missing)?;
        let metadata = fs::metadata(&canonical).map_err(|_| Refusal::Missing)?;
        if !metadata.is_dir() {
            return Err(Refusal::NotRegularFile);
        }
        if metadata.uid() != owner_uid {
            return Err(Refusal::WrongOwner);
        }
        // A writable-by-others root makes every check below meaningless.
        if metadata.mode() & 0o022 != 0 {
            return Err(Refusal::WritableByGroupOrWorld);
        }
        Ok(TrustedRoot { path: canonical, owner_uid })
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    fn contains(&self, candidate: &Path) -> bool {
        candidate.starts_with(&self.path)
    }
}

/// The admission decision for one script.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Admission {
    Admitted { root: PathBuf, resolved: PathBuf, device: u64, inode: u64 },
    Refused { code: &'static str },
}

impl Admission {
    pub fn admitted(&self) -> bool {
        matches!(self, Admission::Admitted { .. })
    }

    pub fn code(&self) -> &'static str {
        match self {
            Admission::Admitted { .. } => "admitted",
            Admission::Refused { code } => code,
        }
    }
}

fn lexical_clean(path: &Path) -> bool {
    for component in path.components() {
        let text = component.as_os_str();
        if text == ".." || text == "." {
            return false;
        }
    }
    true
}

/// Decide whether `script` may be executed from one of `roots`.
pub fn admit(script: impl AsRef<Path>, roots: &[TrustedRoot]) -> Admission {
    let script = script.as_ref();
    let refuse = |code: &'static str| Admission::Refused { code };
    if !script.is_absolute() {
        return refuse(Refusal::NotAbsolute.code());
    }
    if !lexical_clean(script) {
        return refuse(Refusal::UncleanPath.code());
    }
    let resolved = match fs::canonicalize(script) {
        Ok(path) => path,
        Err(_) => return refuse(Refusal::Missing.code()),
    };
    let root = match roots.iter().find(|candidate| candidate.contains(&resolved)) {
        Some(root) => root,
        None => return refuse(Refusal::Escape.code()),
    };
    let metadata = match fs::metadata(&resolved) {
        Ok(metadata) => metadata,
        Err(_) => return refuse(Refusal::Missing.code()),
    };
    if !metadata.is_file() {
        return refuse(Refusal::NotRegularFile.code());
    }
    if metadata.uid() != root.owner_uid {
        return refuse(Refusal::WrongOwner.code());
    }
    if metadata.mode() & 0o022 != 0 {
        return refuse(Refusal::WritableByGroupOrWorld.code());
    }
    Admission::Admitted {
        root: root.path().to_path_buf(),
        resolved,
        device: metadata.dev(),
        inode: metadata.ino(),
    }
}

/// Open an admitted script and confirm it is still the file that was admitted.
///
/// This is the check that closes the replace-after-verify window: a second process
/// that swaps the file between `admit` and here changes the inode, and the mismatch
/// is a refusal rather than a silently different program.
pub fn open_admitted(script: impl AsRef<Path>, roots: &[TrustedRoot]) -> Result<(File, Admission), Refusal> {
    let admission = admit(script, roots);
    let (root, resolved, device, inode) = match admission {
        Admission::Admitted { root, resolved, device, inode } => (root, resolved, device, inode),
        Admission::Refused { code } => {
            return Err(match code {
                "not_absolute" => Refusal::NotAbsolute,
                "unclean_path" => Refusal::UncleanPath,
                "escape" => Refusal::Escape,
                "wrong_owner" => Refusal::WrongOwner,
                "writable_by_group_or_world" => Refusal::WritableByGroupOrWorld,
                "not_regular_file" => Refusal::NotRegularFile,
                _ => Refusal::Missing,
            })
        }
    };
    let handle = File::open(&resolved).map_err(|_| Refusal::Missing)?;
    let metadata = handle.metadata().map_err(|_| Refusal::Missing)?;
    if metadata.dev() != device || metadata.ino() != inode {
        return Err(Refusal::Replaced);
    }
    Ok((handle, Admission::Admitted { root, resolved, device, inode }))
}


/// The object kind expected at a real launch path.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LaunchPathKind {
    RegularFile,
    Directory,
}

/// A strictly admitted launch path. Unlike the legacy admission probe above,
/// this admission requires the descriptor-supplied path itself to be canonical:
/// every component must resolve without a symlink, and the canonicalized bytes
/// must be identical to the approved bytes.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LaunchAdmission {
    pub root: PathBuf,
    pub resolved: PathBuf,
    pub device: u64,
    pub inode: u64,
}

fn has_symlink_component(path: &Path) -> bool {
    let mut current = PathBuf::new();
    for component in path.components() {
        current.push(component.as_os_str());
        if let Ok(metadata) = fs::symlink_metadata(&current) {
            if metadata.file_type().is_symlink() {
                return true;
            }
        }
    }
    false
}

impl TrustedRoot {
    /// Register a root for real process launch. The configured root bytes must
    /// already be canonical and must not traverse a symlink; a symlinked root is
    /// fail-closed rather than silently rewritten to another approved location.
    pub fn new_strict(path: impl AsRef<Path>, owner_uid: u32) -> Result<TrustedRoot, Refusal> {
        let raw = path.as_ref();
        if !raw.is_absolute() {
            return Err(Refusal::NotAbsolute);
        }
        if !lexical_clean(raw) {
            return Err(Refusal::UncleanPath);
        }
        if has_symlink_component(raw) {
            return Err(Refusal::Symlink);
        }
        let canonical = fs::canonicalize(raw).map_err(|_| Refusal::Missing)?;
        if canonical != raw {
            return Err(Refusal::NonCanonical);
        }
        TrustedRoot::new(raw, owner_uid)
    }
}

/// Admit one interpreter, artifact, or working-directory path for a real launch.
///
/// The trusted root comparison is containment after strict canonical equality;
/// ownership and non-writability are checked on the final object, and opening the
/// object must yield the same device/inode admitted by the earlier stat. Legacy
/// `admit` remains a probe API; this stricter API is the only one used by the
/// production process executor.
pub fn admit_launch_path(
    path: impl AsRef<Path>,
    kind: LaunchPathKind,
    roots: &[TrustedRoot],
) -> Result<LaunchAdmission, Refusal> {
    let candidate = path.as_ref();
    if !candidate.is_absolute() {
        return Err(Refusal::NotAbsolute);
    }
    if !lexical_clean(candidate) {
        return Err(Refusal::UncleanPath);
    }
    if has_symlink_component(candidate) {
        return Err(Refusal::Symlink);
    }
    let resolved = fs::canonicalize(candidate).map_err(|_| Refusal::Missing)?;
    if resolved != candidate {
        return Err(Refusal::NonCanonical);
    }
    let root = roots
        .iter()
        .find(|candidate_root| candidate_root.contains(&resolved))
        .ok_or(Refusal::Escape)?;
    let metadata = fs::metadata(&resolved).map_err(|_| Refusal::Missing)?;
    let kind_matches = match kind {
        LaunchPathKind::RegularFile => metadata.is_file(),
        LaunchPathKind::Directory => metadata.is_dir(),
    };
    if !kind_matches {
        return Err(Refusal::NotRegularFile);
    }
    if metadata.uid() != root.owner_uid {
        return Err(Refusal::WrongOwner);
    }
    if metadata.mode() & 0o022 != 0 {
        return Err(Refusal::WritableByGroupOrWorld);
    }
    let handle = File::open(&resolved).map_err(|_| Refusal::Missing)?;
    let opened = handle.metadata().map_err(|_| Refusal::Missing)?;
    if opened.dev() != metadata.dev() || opened.ino() != metadata.ino() {
        return Err(Refusal::Replaced);
    }
    Ok(LaunchAdmission {
        root: root.path().to_path_buf(),
        resolved,
        device: metadata.dev(),
        inode: metadata.ino(),
    })
}
