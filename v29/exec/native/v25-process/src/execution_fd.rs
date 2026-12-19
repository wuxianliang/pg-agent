//! Private verified-bytes execution file support.

use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
use std::os::unix::io::{AsRawFd, RawFd};
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

static NEXT_PRIVATE_DIR: AtomicU64 = AtomicU64::new(0);

pub(crate) struct PrivateExecutionFile {
    directory: PathBuf,
    file_path: PathBuf,
    file: Option<File>,
    fd: RawFd,
    fd_path: String,
}

impl PrivateExecutionFile {
    pub(crate) fn create(bytes: &[u8]) -> io::Result<Self> {
        for _ in 0..32 {
            let directory = unique_private_directory();
            match create_private_directory(&directory) {
                Ok(()) => {
                    if let Err(err) =
                        fs::set_permissions(&directory, fs::Permissions::from_mode(0o700))
                    {
                        let _ = fs::remove_dir_all(&directory);
                        return Err(err);
                    }
                    let file_path = directory.join("verified-artifact");
                    return match Self::create_in(directory.clone(), file_path, bytes) {
                        Ok(file) => Ok(file),
                        Err(err) => {
                            let _ = fs::remove_dir_all(&directory);
                            Err(err)
                        }
                    };
                }
                Err(err) if err.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(err) => return Err(err),
            }
        }
        Err(io::Error::new(
            io::ErrorKind::AlreadyExists,
            "cannot allocate unique private execution directory",
        ))
    }

    fn create_in(directory: PathBuf, file_path: PathBuf, bytes: &[u8]) -> io::Result<Self> {
        let mut file = OpenOptions::new()
            .read(true)
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&file_path)?;
        fs::set_permissions(&file_path, fs::Permissions::from_mode(0o600))?;
        file.write_all(bytes)?;
        file.flush()?;
        let fd = file.as_raw_fd();
        let flags = unsafe { libc::fcntl(fd, libc::F_GETFD) };
        if flags < 0 {
            return Err(io::Error::last_os_error());
        }
        if unsafe { libc::fcntl(fd, libc::F_SETFD, flags | libc::FD_CLOEXEC) } < 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(Self {
            fd_path: format!("/dev/fd/{fd}"),
            directory,
            file_path,
            file: Some(file),
            fd,
        })
    }

    pub(crate) fn fd(&self) -> RawFd {
        self.fd
    }

    pub(crate) fn fd_path(&self) -> &str {
        &self.fd_path
    }

    pub(crate) fn rewind(&self) -> io::Result<()> {
        if unsafe { libc::lseek(self.fd, 0, libc::SEEK_SET) } < 0 {
            Err(io::Error::last_os_error())
        } else {
            Ok(())
        }
    }

    pub(crate) fn clear_cloexec_for_spawn(&self) -> io::Result<CloexecGuard> {
        CloexecGuard::clear(self.fd)
    }
}

impl Drop for PrivateExecutionFile {
    fn drop(&mut self) {
        if let Some(file) = self.file.take() {
            drop(file);
        }
        let _ = fs::remove_file(&self.file_path);
        let _ = fs::remove_dir(&self.directory);
    }
}

fn create_private_directory(path: &std::path::Path) -> io::Result<()> {
    let path = std::ffi::CString::new(path.as_os_str().as_bytes()).map_err(|_| {
        io::Error::new(
            io::ErrorKind::InvalidInput,
            "private execution directory contains NUL",
        )
    })?;
    if unsafe { libc::mkdir(path.as_ptr(), 0o700) } == 0 {
        Ok(())
    } else {
        Err(io::Error::last_os_error())
    }
}

fn unique_private_directory() -> PathBuf {
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    std::env::temp_dir().join(format!(
        "v25-process-exec-{}-{nanos}-{}",
        std::process::id(),
        NEXT_PRIVATE_DIR.fetch_add(1, Ordering::Relaxed)
    ))
}

pub(crate) struct CloexecGuard {
    fd: RawFd,
    original_flags: libc::c_int,
}

impl CloexecGuard {
    fn clear(fd: RawFd) -> io::Result<Self> {
        let original_flags = unsafe { libc::fcntl(fd, libc::F_GETFD) };
        if original_flags < 0 {
            return Err(io::Error::last_os_error());
        }
        if original_flags & libc::FD_CLOEXEC != 0
            && unsafe { libc::fcntl(fd, libc::F_SETFD, original_flags & !libc::FD_CLOEXEC) } < 0
        {
            return Err(io::Error::last_os_error());
        }
        Ok(Self { fd, original_flags })
    }
}

impl Drop for CloexecGuard {
    fn drop(&mut self) {
        let _ = unsafe { libc::fcntl(self.fd, libc::F_SETFD, self.original_flags) };
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mode(path: &std::path::Path) -> u32 {
        fs::metadata(path).expect("metadata").permissions().mode() & 0o777
    }

    #[test]
    fn private_execution_file_has_private_permissions_rewind_and_drop_lifecycle() {
        let bytes = b"print('verified')\n";
        let execution = PrivateExecutionFile::create(bytes).expect("create execution file");
        assert!(execution.file_path.exists());
        assert!(execution.directory.exists());
        assert_eq!(mode(&execution.file_path), 0o600);
        assert_eq!(mode(&execution.directory), 0o700);
        assert_eq!(fs::read(&execution.file_path).expect("read bytes"), bytes);
        let flags = unsafe { libc::fcntl(execution.fd(), libc::F_GETFD) };
        assert!(flags >= 0);
        assert_ne!(flags & libc::FD_CLOEXEC, 0);
        assert_eq!(
            unsafe { libc::lseek(execution.fd(), 0, libc::SEEK_CUR) },
            bytes.len() as libc::off_t
        );
        execution.rewind().expect("rewind");
        assert_eq!(unsafe { libc::lseek(execution.fd(), 0, libc::SEEK_CUR) }, 0);
        assert_eq!(execution.fd_path(), format!("/dev/fd/{}", execution.fd()));

        let file_path = execution.file_path.clone();
        let directory = execution.directory.clone();
        drop(execution);
        assert!(!file_path.exists());
        assert!(!directory.exists());
    }

    #[test]
    fn cloexec_guard_clears_only_for_scope_and_restores() {
        let execution = PrivateExecutionFile::create(b"x").expect("create execution file");
        let initial = unsafe { libc::fcntl(execution.fd(), libc::F_GETFD) };
        assert!(initial >= 0);
        assert_ne!(initial & libc::FD_CLOEXEC, 0);
        {
            let _guard = execution.clear_cloexec_for_spawn().expect("clear cloexec");
            let cleared = unsafe { libc::fcntl(execution.fd(), libc::F_GETFD) };
            assert!(cleared >= 0);
            assert_eq!(cleared & libc::FD_CLOEXEC, 0);
        }
        let restored = unsafe { libc::fcntl(execution.fd(), libc::F_GETFD) };
        assert_eq!(restored, initial);
    }
}
