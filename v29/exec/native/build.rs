// No code generation: the crate is a plain cdylib.  The build script exists so the
// toolchain identity is exercised on every build and can be asserted by the gate.
fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed=src/lib.rs");
    println!("cargo:rerun-if-changed=src/ffi.rs");
}
