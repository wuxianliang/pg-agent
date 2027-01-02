//! Fixed identity for the G9-2 execution set.
//!
//! Nothing in this module is caller-selectable: the runtime manifest pins the
//! engine fingerprint, the compiled artifact identity and the admission
//! contract. A missing or mismatched entry refuses before any guest runs.

use sha2::{Digest, Sha256};

pub const RUNTIME_MANIFEST_SCHEMA: &str = "v29-g9-async-runtime-v1";
pub const CONTRACT_ID: &str = "pgagent:fiber-async@1.0.0#fiber";
pub const PROFILE_ID: &str = "v29-wasm-async-admission-profile-v1";

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

pub fn sha256(bytes: &[u8]) -> String {
    hex(&Sha256::digest(bytes))
}

/// The compiled engine identity is derived from the fixed configuration, never
/// from environment variables or a caller-supplied path.
pub fn engine_fingerprint(config: &[(String, String)]) -> String {
    let mut canonical = String::from(RUNTIME_MANIFEST_SCHEMA);
    canonical.push('\0');
    canonical.push_str(CONTRACT_ID);
    canonical.push('\0');
    for (key, value) in config {
        canonical.push_str(key);
        canonical.push('=');
        canonical.push_str(value);
        canonical.push('\0');
    }
    sha256(canonical.as_bytes())
}

/// Constructed only from the build-time exact pin table; no guest or SQL
/// payload can construct an image or supply a path to native code.
pub(crate) struct SealedImage {
    raw_sha: &'static str,
    image_sha: &'static str,
    engine: &'static str,
    profile: &'static str,
    bytes: &'static [u8],
}

include!(concat!(env!("OUT_DIR"), "/sealed_images.rs"));

pub(crate) fn sealed_image(raw_sha: &str) -> Result<&'static SealedImage, &'static str> {
    SEALED_IMAGES.iter().find(|image| image.raw_sha == raw_sha).ok_or("aot_missing")
}

impl SealedImage {
    fn validate(&self, current_engine: &str) -> Result<(), &'static str> {
        if self.profile != PROFILE_ID || self.engine != current_engine {
            return Err("aot_coordinate_mismatch");
        }
        if sha256(self.bytes) != self.image_sha {
            return Err("aot_image_mismatch");
        }
        Ok(())
    }

    pub(crate) fn load(
        &self,
        engine: &wasmtime::Engine,
        identity: &crate::async_runtime::EngineIdentity,
    ) -> Result<wasmtime::component::Component, &'static str> {
        self.validate(&identity.fingerprint)?;
        // SAFETY: `self.bytes` comes only from the build's closed table of
        // byte-exact images produced by the trusted offline compiler. The C
        // gate independently authorized the exact caller Wasm before Rust, and
        // its digest selected this image. Recheck the sealed image/coordinate
        // above; Wasmtime also checks the serialized engine compatibility.
        unsafe { wasmtime::component::Component::deserialize(engine, self.bytes) }
            .map_err(|_| "aot_load_failed")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unknown_code_never_selects_an_image() {
        assert!(matches!(sealed_image(&sha256(b"not a pinned component")), Err("aot_missing")));
    }

    #[test]
    fn sealed_metadata_mismatch_precedes_deserialize() {
        let image = SealedImage {
            raw_sha: "unused", image_sha: "invalid", engine: "current", profile: PROFILE_ID, bytes: b"invalid",
        };
        assert_eq!(image.validate("other"), Err("aot_coordinate_mismatch"));
        assert_eq!(image.validate("current"), Err("aot_image_mismatch"));
        assert_eq!(SealedImage { profile: "old", ..image }.validate("current"), Err("aot_coordinate_mismatch"));
    }
}
