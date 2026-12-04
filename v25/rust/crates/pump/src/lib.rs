//! M1 contract kernel. The executable runtime remains deliberately incomplete.

pub mod attestation;
pub mod canonical;
pub mod clock;
pub mod db;
pub mod descriptor;
pub mod dispatch;
pub mod journal;
pub mod line_json;
pub mod plugins;
pub mod preflight;
pub mod process_io;
pub mod provider;
pub mod registry;
pub mod renderers;
pub mod schema;
pub mod tool_pages;
pub mod tool_results;
pub mod types;
pub mod worker;

#[cfg(all(feature = "gate-fake", feature = "live-http"))]
compile_error!("a1_transport_features_mutually_exclusive");

#[cfg(not(any(feature = "gate-fake", feature = "live-http")))]
compile_error!("a1_transport_feature_required");

/// A stable refusal for the incomplete executable, not a product status API.
pub const SKELETON_STATUS: &str = "a1_skeleton_incomplete";
