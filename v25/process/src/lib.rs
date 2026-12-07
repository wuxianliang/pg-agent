#[cfg(not(unix))]
compile_error!("v25-process supports only POSIX macOS and Linux");

pub mod artifact;
pub mod classify;
pub mod descriptor;
mod execution_fd;
pub mod faults;
pub mod fixture;
pub mod frame;
pub mod profile;
pub mod spawn_unix;
