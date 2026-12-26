//! Minimal Unix exec launcher.  It intentionally has no registry, JSON,
//! shell, PATH-search, or pump dependency: pump owns approval and preflight.

#[cfg(unix)]
fn main() {
    use std::ffi::CString;
    use std::os::unix::ffi::OsStrExt;
    use std::path::Path;
    use std::process::exit;

    unsafe extern "C" {
        fn execv(path: *const std::ffi::c_char, argv: *const *const std::ffi::c_char) -> i32;
    }

    let args: Vec<_> = std::env::args_os().collect();
    if args.len() != 2 || !Path::new(&args[1]).is_absolute() || args[1].as_bytes().contains(&0) {
        eprintln!("launcher_argv_invalid");
        exit(2);
    }
    let artifact = &args[1];
    let artifact_c = match CString::new(artifact.as_bytes()) {
        Ok(value) => value,
        Err(_) => exit(2),
    };
    let argv = [artifact_c.as_ptr(), std::ptr::null()];
    unsafe {
        execv(artifact_c.as_ptr(), argv.as_ptr());
    }
    eprintln!("launcher_exec_failed");
    exit(126);
}

#[cfg(not(unix))]
fn main() {
    eprintln!("launcher_platform_unsupported");
    std::process::exit(2);
}
