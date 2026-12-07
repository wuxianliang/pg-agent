pub mod adapter;
pub mod budget;
pub mod harness;
pub mod model;

pub use adapter::{
    execute_raw_request, execute_validated_document, repo_root_from_manifest, runtime_evidence,
    ExecutionControls, FixtureRegistry, RegistryDocument, RegistryEntry, RegistryMutation,
    RegistryMutationKind, RegistryOverride,
};
pub use harness::{
    execute_batch, execute_batch_with_runtime, load_harness_config, parse_harness_config_bytes,
    BatchCaseResponse, BatchResponse, BatchRuntimeEvidence, HarnessCase, HarnessConfig,
    HarnessError,
};
pub use model::{
    parse_json_duplicate_rejecting, parse_json_object_duplicate_rejecting, validate_request_object,
    ExecuteStepResponse, JsonDocumentFailure, RequestValidation, ValidRequest,
};
