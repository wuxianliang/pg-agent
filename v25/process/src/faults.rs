//! Closed E2 fault declaration and ordered actual-consumption tracking.
//!
//! The controller is deliberately synchronous and independent from the owner
//! crate. Declarations are validated before a scenario runs. A declaration is
//! consumed only after the conformance harness observes the exact effect or
//! refusal predicate it caused; consumption is in declaration order and exactly
//! once per declared object. Runtime injection, validator scenario coverage,
//! and supplemental scenario coverage are distinct machine-readable kinds.
//! Supplemental evidence never substitutes for required coverage.

use std::collections::BTreeSet;

use v25_core::strict_json::{JsonObject, JsonValue};

/// Required runtime injection points, ordered by their relative order in the
/// original plan §5.5 point list after retiring the nonexistent argv/env build
/// stages and splitting pre-spawn validator boundaries out of runtime coverage.
pub const REQUIRED_RUNTIME_INJECTION_POINTS: &[&str] = &[
    "artifact.verify",
    "runtime.verify",
    "spawn.before",
    "spawn.exec_error_pipe",
    "stdin.write",
    "stdout.read",
    "stderr.read",
    "deadline.wait",
    "child.exit",
    "child.reap",
    "process_group.kill",
    "cleanup.verify",
    "response.decode",
    "response.classify",
];

/// Required input-driven validator scenario points in their fixed report order.
pub const REQUIRED_VALIDATOR_SCENARIO_POINTS: &[&str] = &[
    "descriptor.load",
    "descriptor.validate",
    "artifact.resolve",
    "frame.encode",
    "descriptor.binding",
];

/// Closed point set accepted in migrated declarations. This order preserves the
/// original stage ordering where possible and places descriptor.binding at the
/// boundary formerly occupied by the retired argv/env build aliases.
pub const CLOSED_E2_FAULT_POINTS: &[&str] = &[
    "descriptor.load",
    "descriptor.validate",
    "artifact.resolve",
    "artifact.verify",
    "runtime.verify",
    "frame.encode",
    "descriptor.binding",
    "spawn.before",
    "spawn.exec_error_pipe",
    "stdin.write",
    "stdout.read",
    "stderr.read",
    "deadline.wait",
    "child.exit",
    "child.reap",
    "process_group.kill",
    "cleanup.verify",
    "response.decode",
    "response.classify",
];

/// Transitional compatibility alias for the pre-W3 conformance binary. New
/// code must use CLOSED_E2_FAULT_POINTS and the explicit runtime/validator
/// required arrays instead of treating every accepted point as an injection.
pub const CLOSED_E2_INJECTION_POINTS: &[&str] = CLOSED_E2_FAULT_POINTS;

/// Transitional compatibility alias for the pre-W3 conformance binary. New
/// report construction must use REQUIRED_RUNTIME_INJECTION_POINTS and
/// REQUIRED_VALIDATOR_SCENARIO_POINTS separately.
pub const REQUIRED_E2_INJECTION_POINTS: &[&str] = REQUIRED_RUNTIME_INJECTION_POINTS;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RetiredStageReplacement {
    pub action: &'static str,
    pub replacement_at: &'static str,
    pub replacement_action: &'static str,
    pub boundary: &'static str,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RetiredStageAlias {
    pub stage: &'static str,
    pub reason: &'static str,
    pub replacements: &'static [RetiredStageReplacement],
}

const ARGV_BUILD_REPLACEMENTS: &[RetiredStageReplacement] = &[
    RetiredStageReplacement {
        action: "tamper_argv",
        replacement_at: "descriptor.binding",
        replacement_action: "tamper_argv",
        boundary: "ArtifactRef/descriptor binding validation",
    },
    RetiredStageReplacement {
        action: "return_invalid",
        replacement_at: "descriptor.validate",
        replacement_action: "return_invalid",
        boundary: "descriptor object/schema/semantic validation",
    },
];

const ENV_BUILD_REPLACEMENTS: &[RetiredStageReplacement] = &[
    RetiredStageReplacement {
        action: "tamper_env",
        replacement_at: "descriptor.binding",
        replacement_action: "tamper_env",
        boundary: "ArtifactRef/descriptor binding validation",
    },
    RetiredStageReplacement {
        action: "leak_forbidden_env",
        replacement_at: "descriptor.validate",
        replacement_action: "leak_forbidden_env",
        boundary: "descriptor object/schema/semantic validation",
    },
];

/// Stage names retired because they never existed as executor runtime stages.
pub const RETIRED_E2_STAGE_ALIASES: &[RetiredStageAlias] = &[
    RetiredStageAlias {
        stage: "argv.build",
        reason: "argv construction is not a distinct executor runtime stage",
        replacements: ARGV_BUILD_REPLACEMENTS,
    },
    RetiredStageAlias {
        stage: "env.build",
        reason: "env construction is not a distinct executor runtime stage",
        replacements: ENV_BUILD_REPLACEMENTS,
    },
];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ForbiddenLegacyPair {
    pub at: &'static str,
    pub action: &'static str,
    pub replacement_at: &'static str,
    pub replacement_action: &'static str,
    pub reason: &'static str,
}

/// Legacy pairs whose stage/action combination encodes a false semantic even
/// though each member may otherwise belong to a closed set.
pub const FORBIDDEN_LEGACY_PAIRS: &[ForbiddenLegacyPair] = &[
    ForbiddenLegacyPair {
        at: "spawn.before",
        action: "tamper_cwd",
        replacement_at: "descriptor.binding",
        replacement_action: "tamper_cwd",
        reason: "cwd tampering is refused by ArtifactRef/descriptor binding validation before spawn",
    },
    ForbiddenLegacyPair {
        at: "frame.encode",
        action: "exceed_stdout",
        replacement_at: "frame.encode",
        replacement_action: "exceed_request",
        reason: "the frame encode boundary enforces the request cap; stdout cap evidence belongs to stdout.read/exceed_stdout",
    },
];

pub const CLOSED_E2_FAULT_ACTIONS: &[&str] = &[
    "fail_before",
    "return_invalid",
    "corrupt_bytes",
    "truncate",
    "duplicate_frame",
    "omit_lf",
    "invalid_utf8",
    "duplicate_key",
    "float_number",
    "unsafe_integer",
    "negative_zero",
    "exceed_depth",
    "exceed_object_keys",
    "exceed_total_keys",
    "exceed_stdout",
    "exceed_request",
    "exceed_stderr",
    "replace_artifact_after_verify",
    "replace_runtime_after_verify",
    "tamper_argv",
    "tamper_env",
    "tamper_cwd",
    "leak_forbidden_env",
    "pass_extra_fd",
    "exit_code",
    "exit_signal",
    "timeout",
    "hold_pipe_open",
    "spawn_not_started",
    "cleanup_fail",
    "survive_process_group",
];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FaultPointClass {
    Runtime,
    Validator,
}

impl FaultPointClass {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Runtime => "runtime",
            Self::Validator => "validator",
        }
    }
}

pub fn fault_point_class(at: &str) -> Option<FaultPointClass> {
    if REQUIRED_RUNTIME_INJECTION_POINTS.contains(&at) {
        Some(FaultPointClass::Runtime)
    } else if REQUIRED_VALIDATOR_SCENARIO_POINTS.contains(&at) {
        Some(FaultPointClass::Validator)
    } else {
        None
    }
}

fn retired_alias_error(at: &str, action: &str) -> Option<String> {
    let alias = RETIRED_E2_STAGE_ALIASES
        .iter()
        .find(|alias| alias.stage == at)?;
    if let Some(replacement) = alias
        .replacements
        .iter()
        .find(|replacement| replacement.action == action)
    {
        return Some(format!(
            "retired stage alias {at} is not accepted; use {}/{} at {} ({})",
            replacement.replacement_at,
            replacement.replacement_action,
            replacement.boundary,
            alias.reason
        ));
    }
    let replacements = alias
        .replacements
        .iter()
        .map(|replacement| {
            format!(
                "{} -> {}/{} at {}",
                replacement.action,
                replacement.replacement_at,
                replacement.replacement_action,
                replacement.boundary
            )
        })
        .collect::<Vec<_>>()
        .join("; ");
    Some(format!(
        "retired stage alias {at} is not accepted; replacement boundaries: {replacements} ({})",
        alias.reason
    ))
}

fn forbidden_legacy_pair_error(at: &str, action: &str) -> Option<String> {
    let pair = FORBIDDEN_LEGACY_PAIRS
        .iter()
        .find(|pair| pair.at == at && pair.action == action)?;
    Some(format!(
        "forbidden legacy pair {at}/{action}; use {}/{}: {}",
        pair.replacement_at, pair.replacement_action, pair.reason
    ))
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FaultSpec {
    pub at: String,
    pub action: String,
    pub args: JsonObject,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ConsumptionKind {
    RuntimeInjection,
    ValidatorScenario,
    SupplementalScenario,
}

impl ConsumptionKind {
    /// Transitional compatibility spelling for the pre-W3 conformance binary.
    #[allow(non_upper_case_globals)]
    pub const Injection: Self = Self::RuntimeInjection;

    /// Transitional compatibility spelling for the pre-W3 conformance binary.
    /// It intentionally has no fixed legacy semantic; use the canonical kind
    /// required by the point class in new code.
    #[allow(non_upper_case_globals)]
    pub const ScenarioCoverage: Self = Self::ValidatorScenario;

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::RuntimeInjection => "runtime_injection",
            Self::ValidatorScenario => "validator_scenario",
            Self::SupplementalScenario => "supplemental_scenario",
        }
    }

    /// Supplemental evidence is useful corpus evidence but is never
    /// required-quality coverage. Runtime/validator kinds are required-quality
    /// only because the controller enforces their matching point class.
    pub const fn is_required_quality(self) -> bool {
        match self {
            Self::RuntimeInjection | Self::ValidatorScenario => true,
            Self::SupplementalScenario => false,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FaultConsumption {
    pub sequence: u64,
    pub at: String,
    pub action: String,
    pub kind: ConsumptionKind,
}

#[derive(Clone, Debug)]
pub struct FaultController {
    specs: Vec<FaultSpec>,
    next: usize,
    consumptions: Vec<FaultConsumption>,
    error: Option<String>,
}

impl FaultController {
    pub fn new(faults: &[JsonValue]) -> Result<Self, String> {
        let mut specs = Vec::new();
        let mut seen_pairs = BTreeSet::new();
        for (index, fault) in faults.iter().enumerate() {
            let JsonValue::Object(object) = fault else {
                return Err(format!("fault[{index}] is not an object"));
            };
            if object.len() != 3
                || !object.contains_key("at")
                || !object.contains_key("action")
                || !object.contains_key("args")
            {
                return Err(format!("fault[{index}] key closure is invalid"));
            }
            let at = match object.get("at") {
                Some(JsonValue::String(value)) => value.clone(),
                _ => return Err(format!("fault[{index}].at is not a string")),
            };
            let action = match object.get("action") {
                Some(JsonValue::String(value)) => value.clone(),
                _ => return Err(format!("fault[{index}].action is not a string")),
            };
            let args = match object.get("args") {
                Some(JsonValue::Object(value)) => value.clone(),
                _ => return Err(format!("fault[{index}].args is not an object")),
            };
            if let Some(error) = retired_alias_error(&at, &action) {
                return Err(error);
            }
            if fault_point_class(&at).is_none() || !CLOSED_E2_FAULT_POINTS.contains(&at.as_str()) {
                return Err(format!("unknown fault point {at}"));
            }
            if !CLOSED_E2_FAULT_ACTIONS.contains(&action.as_str()) {
                return Err(format!("unknown fault action {action}"));
            }
            if let Some(error) = forbidden_legacy_pair_error(&at, &action) {
                return Err(error);
            }
            if !seen_pairs.insert((at.clone(), action.clone())) {
                return Err(format!("repeated exact fault declaration {at}/{action}"));
            }
            specs.push(FaultSpec { at, action, args });
        }
        Ok(Self {
            specs,
            next: 0,
            consumptions: Vec::new(),
            error: None,
        })
    }

    pub fn next_spec(&self) -> Option<&FaultSpec> {
        self.specs.get(self.next)
    }

    pub fn consume_runtime_injection(&mut self, at: &str, action: &str) -> Result<(), String> {
        self.consume(at, action, ConsumptionKind::RuntimeInjection)
    }

    pub fn consume_validator_scenario(&mut self, at: &str, action: &str) -> Result<(), String> {
        self.consume(at, action, ConsumptionKind::ValidatorScenario)
    }

    pub fn consume_supplemental_scenario(&mut self, at: &str, action: &str) -> Result<(), String> {
        self.consume(at, action, ConsumptionKind::SupplementalScenario)
    }

    /// Transitional pre-W3 wrapper. It maps the legacy injection spelling to
    /// canonical runtime injection and therefore fails closed on validator
    /// points instead of preserving the old false runtime-injection semantics.
    pub fn consume_injection(&mut self, at: &str, action: &str) {
        let _ = self.consume_runtime_injection(at, action);
    }

    /// Transitional pre-W3 wrapper. Legacy scenario coverage did not encode a
    /// class, so dispatch conservatively by point class: validator points are
    /// validator scenarios and runtime points are supplemental scenarios.
    pub fn consume_scenario_coverage(&mut self, at: &str, action: &str) {
        let result = match fault_point_class(at) {
            Some(FaultPointClass::Validator) => self.consume_validator_scenario(at, action),
            Some(FaultPointClass::Runtime) | None => self.consume_supplemental_scenario(at, action),
        };
        let _ = result;
    }

    fn validate_consumption_kind(
        at: &str,
        action: &str,
        kind: ConsumptionKind,
    ) -> Result<(), String> {
        if let Some(error) = retired_alias_error(at, action) {
            return Err(error);
        }
        if let Some(error) = forbidden_legacy_pair_error(at, action) {
            return Err(error);
        }
        if !CLOSED_E2_FAULT_ACTIONS.contains(&action) {
            return Err(format!("unknown fault action {action}"));
        }
        let Some(class) = fault_point_class(at) else {
            return Err(format!("unknown fault point {at}"));
        };
        let expected = match kind {
            ConsumptionKind::RuntimeInjection => FaultPointClass::Runtime,
            ConsumptionKind::ValidatorScenario => FaultPointClass::Validator,
            ConsumptionKind::SupplementalScenario => FaultPointClass::Runtime,
        };
        if class != expected {
            return Err(format!(
                "kind/class mismatch: {} cannot consume {} point {at}",
                kind.as_str(),
                class.as_str()
            ));
        }
        Ok(())
    }

    fn fail(&mut self, error: String) -> Result<(), String> {
        self.error = Some(error.clone());
        Err(error)
    }

    fn consume(&mut self, at: &str, action: &str, kind: ConsumptionKind) -> Result<(), String> {
        if let Some(error) = &self.error {
            return Err(error.clone());
        }
        if let Err(error) = Self::validate_consumption_kind(at, action, kind) {
            return self.fail(error);
        }
        let Some(expected) = self.specs.get(self.next) else {
            return self.fail(format!(
                "unexpected consumed fault {at}/{action}: no declaration remains"
            ));
        };
        if expected.at != at {
            return self.fail(format!(
                "wrong-order fault consumption: got {at}, expected {}",
                expected.at
            ));
        }
        if expected.action != action {
            return self.fail(format!(
                "fault action mismatch at {at}: got {action}, expected {}",
                expected.action
            ));
        }
        self.next += 1;
        let sequence = self.consumptions.len() as u64 + 1;
        self.consumptions.push(FaultConsumption {
            sequence,
            at: at.to_owned(),
            action: action.to_owned(),
            kind,
        });
        Ok(())
    }

    pub fn verify_complete(&self) -> Result<(), String> {
        if let Some(error) = &self.error {
            return Err(error.clone());
        }
        if self.next != self.specs.len() {
            let remaining = self.specs[self.next..]
                .iter()
                .map(|spec| format!("{}/{}", spec.at, spec.action))
                .collect::<Vec<_>>()
                .join(",");
            return Err(format!("unconsumed required faults: {remaining}"));
        }
        Ok(())
    }

    pub fn consumptions(&self) -> &[FaultConsumption] {
        &self.consumptions
    }

    pub fn declared_len(&self) -> usize {
        self.specs.len()
    }
}

fn bounded_evidence(recorder_kind: &str, evidence: impl Into<String>) -> Result<String, String> {
    let evidence = evidence.into();
    if evidence.is_empty() || evidence.len() > 160 || evidence.chars().any(char::is_control) {
        return Err(format!(
            "{recorder_kind} evidence must be bounded printable text"
        ));
    }
    Ok(evidence)
}

fn validate_recorder_point_action(
    recorder_kind: &str,
    at: &str,
    action: &str,
    expected_class: FaultPointClass,
) -> Result<(), String> {
    if let Some(error) = retired_alias_error(at, action) {
        return Err(error);
    }
    if let Some(error) = forbidden_legacy_pair_error(at, action) {
        return Err(error);
    }
    if !CLOSED_E2_FAULT_ACTIONS.contains(&action) {
        return Err(format!("unknown {recorder_kind} action {action}"));
    }
    let Some(class) = fault_point_class(at) else {
        return Err(format!("unknown {recorder_kind} point {at}"));
    };
    if class != expected_class {
        return Err(format!(
            "{recorder_kind} cannot record {} point {at}",
            class.as_str()
        ));
    }
    Ok(())
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ValidatorScenarioEvidence {
    pub at: String,
    pub action: String,
    pub evidence: String,
}

#[derive(Clone, Debug, Default)]
pub struct ValidatorScenarioEvidenceRecorder {
    entries: Vec<ValidatorScenarioEvidence>,
}

impl ValidatorScenarioEvidenceRecorder {
    pub fn observe(
        &mut self,
        at: &str,
        action: &str,
        evidence: impl Into<String>,
    ) -> Result<(), String> {
        validate_recorder_point_action(
            "validator scenario evidence",
            at,
            action,
            FaultPointClass::Validator,
        )?;
        let evidence = bounded_evidence("validator scenario", evidence)?;
        let entry = ValidatorScenarioEvidence {
            at: at.to_owned(),
            action: action.to_owned(),
            evidence,
        };
        if !self.entries.contains(&entry) {
            self.entries.push(entry);
        }
        Ok(())
    }

    pub fn entries(&self) -> &[ValidatorScenarioEvidence] {
        &self.entries
    }
}

/// Transitional compatibility aliases for the pre-W3 conformance binary.
pub type ScenarioCoverage = ValidatorScenarioEvidence;
pub type ScenarioCoverageRecorder = ValidatorScenarioEvidenceRecorder;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SupplementalScenarioEvidence {
    pub at: String,
    pub action: String,
    pub evidence: String,
    pub consumes_declaration: bool,
}

#[derive(Clone, Debug, Default)]
pub struct SupplementalScenarioEvidenceRecorder {
    entries: Vec<SupplementalScenarioEvidence>,
}

impl SupplementalScenarioEvidenceRecorder {
    pub fn observe(
        &mut self,
        at: &str,
        action: &str,
        evidence: impl Into<String>,
        consumes_declaration: bool,
    ) -> Result<(), String> {
        validate_recorder_point_action(
            "supplemental scenario evidence",
            at,
            action,
            FaultPointClass::Runtime,
        )?;
        let evidence = bounded_evidence("supplemental scenario", evidence)?;
        let entry = SupplementalScenarioEvidence {
            at: at.to_owned(),
            action: action.to_owned(),
            evidence,
            consumes_declaration,
        };
        if !self.entries.contains(&entry) {
            self.entries.push(entry);
        }
        Ok(())
    }

    pub fn observe_consuming(
        &mut self,
        at: &str,
        action: &str,
        evidence: impl Into<String>,
    ) -> Result<(), String> {
        self.observe(at, action, evidence, true)
    }

    pub fn observe_additional(
        &mut self,
        at: &str,
        action: &str,
        evidence: impl Into<String>,
    ) -> Result<(), String> {
        self.observe(at, action, evidence, false)
    }

    pub fn entries(&self) -> &[SupplementalScenarioEvidence] {
        &self.entries
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fault(at: &str, action: &str) -> JsonValue {
        JsonValue::Object(JsonObject::from([
            ("action".to_owned(), JsonValue::String(action.to_owned())),
            ("args".to_owned(), JsonValue::Object(JsonObject::new())),
            ("at".to_owned(), JsonValue::String(at.to_owned())),
        ]))
    }

    #[test]
    fn closed_metadata_matches_runtime_validator_split() {
        assert_eq!(REQUIRED_RUNTIME_INJECTION_POINTS.len(), 14);
        assert_eq!(REQUIRED_VALIDATOR_SCENARIO_POINTS.len(), 5);
        assert_eq!(CLOSED_E2_FAULT_POINTS.len(), 19);
        assert_eq!(CLOSED_E2_FAULT_ACTIONS.len(), 31);
        assert!(CLOSED_E2_FAULT_ACTIONS.contains(&"exceed_request"));
        assert!(CLOSED_E2_FAULT_ACTIONS.contains(&"exceed_stdout"));
        assert!(!CLOSED_E2_FAULT_POINTS.contains(&"argv.build"));
        assert!(!CLOSED_E2_FAULT_POINTS.contains(&"env.build"));
        assert_eq!(
            fault_point_class("descriptor.binding"),
            Some(FaultPointClass::Validator)
        );
        assert_eq!(
            fault_point_class("stdout.read"),
            Some(FaultPointClass::Runtime)
        );
        assert_eq!(RETIRED_E2_STAGE_ALIASES.len(), 2);
        assert_eq!(FORBIDDEN_LEGACY_PAIRS.len(), 2);
    }

    #[test]
    fn retired_aliases_are_rejected_with_replacement_boundaries() {
        let err = FaultController::new(&[fault("argv.build", "tamper_argv")]).unwrap_err();
        assert!(err.contains("retired stage alias argv.build"));
        assert!(err.contains("descriptor.binding/tamper_argv"));
        let err = FaultController::new(&[fault("env.build", "leak_forbidden_env")]).unwrap_err();
        assert!(err.contains("retired stage alias env.build"));
        assert!(err.contains("descriptor.validate/leak_forbidden_env"));
    }

    #[test]
    fn forbidden_legacy_pairs_are_rejected() {
        let err = FaultController::new(&[fault("spawn.before", "tamper_cwd")]).unwrap_err();
        assert!(err.contains("forbidden legacy pair spawn.before/tamper_cwd"));
        assert!(err.contains("descriptor.binding/tamper_cwd"));
        let err = FaultController::new(&[fault("frame.encode", "exceed_stdout")]).unwrap_err();
        assert!(err.contains("forbidden legacy pair frame.encode/exceed_stdout"));
        assert!(err.contains("frame.encode/exceed_request"));
    }

    #[test]
    fn validation_rejects_bad_shape_unknowns_and_duplicate_exact_pairs() {
        assert!(FaultController::new(&[JsonValue::Null]).is_err());
        assert!(FaultController::new(&[fault("unknown.point", "timeout")]).is_err());
        assert!(FaultController::new(&[fault("deadline.wait", "unknown_action")]).is_err());
        let err = FaultController::new(&[
            fault("deadline.wait", "timeout"),
            fault("deadline.wait", "timeout"),
        ])
        .unwrap_err();
        assert!(err.contains("repeated exact fault declaration"));
        let wrong_keys = JsonObject::from([
            ("action".to_owned(), JsonValue::String("timeout".to_owned())),
            ("args".to_owned(), JsonValue::Object(JsonObject::new())),
            (
                "at".to_owned(),
                JsonValue::String("deadline.wait".to_owned()),
            ),
            ("extra".to_owned(), JsonValue::Null),
        ]);
        assert!(FaultController::new(&[JsonValue::Object(wrong_keys)]).is_err());
    }

    #[test]
    fn same_point_distinct_actions_consume_in_declaration_order() {
        let mut controller = FaultController::new(&[
            fault("descriptor.binding", "tamper_argv"),
            fault("descriptor.binding", "tamper_env"),
            fault("descriptor.binding", "tamper_cwd"),
        ])
        .expect("valid");
        assert_eq!(controller.declared_len(), 3);
        controller
            .consume_validator_scenario("descriptor.binding", "tamper_argv")
            .expect("first consumption");
        controller
            .consume_validator_scenario("descriptor.binding", "tamper_env")
            .expect("second consumption");
        controller
            .consume_validator_scenario("descriptor.binding", "tamper_cwd")
            .expect("third consumption");
        controller.verify_complete().expect("complete");
        assert_eq!(
            controller
                .consumptions()
                .iter()
                .map(|entry| (entry.sequence, entry.action.as_str(), entry.kind))
                .collect::<Vec<_>>(),
            vec![
                (1, "tamper_argv", ConsumptionKind::ValidatorScenario),
                (2, "tamper_env", ConsumptionKind::ValidatorScenario),
                (3, "tamper_cwd", ConsumptionKind::ValidatorScenario),
            ]
        );
    }

    #[test]
    fn kind_class_mismatches_fail_closed() {
        let mut validator =
            FaultController::new(&[fault("descriptor.validate", "return_invalid")]).expect("valid");
        let err = validator
            .consume_runtime_injection("descriptor.validate", "return_invalid")
            .unwrap_err();
        assert!(err.contains("kind/class mismatch"));
        assert!(validator.verify_complete().is_err());
        assert!(
            validator
                .consume_validator_scenario("descriptor.validate", "return_invalid")
                .is_err(),
            "controller error state must be sticky"
        );

        let mut runtime =
            FaultController::new(&[fault("deadline.wait", "timeout")]).expect("valid");
        let err = runtime
            .consume_validator_scenario("deadline.wait", "timeout")
            .unwrap_err();
        assert!(err.contains("kind/class mismatch"));
        assert!(runtime.verify_complete().is_err());
    }

    #[test]
    fn supplemental_is_runtime_only_and_not_required_quality() {
        assert!(ConsumptionKind::RuntimeInjection.is_required_quality());
        assert!(ConsumptionKind::ValidatorScenario.is_required_quality());
        assert!(!ConsumptionKind::SupplementalScenario.is_required_quality());

        let mut controller =
            FaultController::new(&[fault("stdout.read", "exceed_stdout")]).expect("valid");
        controller
            .consume_supplemental_scenario("stdout.read", "exceed_stdout")
            .expect("supplemental consumption");
        controller.verify_complete().expect("declaration consumed");
        assert_eq!(
            controller.consumptions()[0].kind,
            ConsumptionKind::SupplementalScenario
        );

        let mut validator =
            FaultController::new(&[fault("frame.encode", "exceed_request")]).expect("valid");
        assert!(
            validator
                .consume_supplemental_scenario("frame.encode", "exceed_request")
                .is_err()
        );
    }

    #[test]
    fn runtime_injection_consumption_is_ordered_one_shot() {
        let mut controller = FaultController::new(&[
            fault("deadline.wait", "timeout"),
            fault("response.classify", "timeout"),
        ])
        .expect("valid");
        assert!(
            controller
                .consume_runtime_injection("response.classify", "timeout")
                .is_err()
        );
        assert!(controller.verify_complete().is_err());
        assert!(controller.consumptions().is_empty());

        let mut controller = FaultController::new(&[
            fault("deadline.wait", "timeout"),
            fault("response.classify", "timeout"),
        ])
        .expect("valid");
        controller
            .consume_runtime_injection("deadline.wait", "timeout")
            .expect("first");
        controller
            .consume_runtime_injection("response.classify", "timeout")
            .expect("second");
        controller.verify_complete().expect("complete");
        assert_eq!(controller.consumptions().len(), 2);
        assert!(
            controller
                .consume_runtime_injection("deadline.wait", "timeout")
                .is_err()
        );
        assert!(controller.verify_complete().is_err());
    }

    #[test]
    fn action_mismatch_unexpected_and_unconsumed_fail() {
        let mut mismatch =
            FaultController::new(&[fault("deadline.wait", "timeout")]).expect("valid");
        assert!(
            mismatch
                .consume_runtime_injection("deadline.wait", "fail_before")
                .is_err()
        );
        assert!(mismatch.verify_complete().is_err());
        let mut unexpected = FaultController::new(&[]).expect("valid empty");
        assert!(
            unexpected
                .consume_runtime_injection("deadline.wait", "timeout")
                .is_err()
        );
        let unconsumed = FaultController::new(&[fault("deadline.wait", "timeout")]).expect("valid");
        assert!(unconsumed.verify_complete().is_err());
    }

    #[test]
    fn validator_evidence_recorder_is_bounded_and_validator_only() {
        let mut recorder = ValidatorScenarioEvidenceRecorder::default();
        recorder
            .observe(
                "descriptor.binding",
                "tamper_cwd",
                "binding mismatch refusal observed",
            )
            .expect("valid validator evidence");
        recorder
            .observe(
                "descriptor.binding",
                "tamper_cwd",
                "binding mismatch refusal observed",
            )
            .expect("duplicate exact evidence is idempotent");
        assert_eq!(recorder.entries().len(), 1);
        assert!(
            recorder
                .observe("stdout.read", "exceed_stdout", "runtime point")
                .is_err()
        );
        assert!(
            recorder
                .observe("argv.build", "tamper_argv", "retired")
                .is_err()
        );
        assert!(
            recorder
                .observe("frame.encode", "exceed_stdout", "forbidden")
                .is_err()
        );
        assert!(
            recorder
                .observe("descriptor.binding", "tamper_cwd", "")
                .is_err()
        );
        assert!(
            recorder
                .observe("descriptor.binding", "tamper_cwd", "line\nbreak")
                .is_err()
        );
        assert!(
            recorder
                .observe("descriptor.binding", "tamper_cwd", "x".repeat(161))
                .is_err()
        );
    }

    #[test]
    fn supplemental_evidence_recorder_distinguishes_declaration_consumption() {
        let mut recorder = SupplementalScenarioEvidenceRecorder::default();
        recorder
            .observe_consuming("stdout.read", "exceed_stdout", "fixture over-cap negative")
            .expect("consuming evidence");
        recorder
            .observe_additional(
                "stdout.read",
                "exceed_stdout",
                "additional stderr suite evidence",
            )
            .expect("additional evidence");
        assert_eq!(recorder.entries().len(), 2);
        assert!(recorder.entries()[0].consumes_declaration);
        assert!(!recorder.entries()[1].consumes_declaration);
        assert!(
            recorder
                .observe_consuming("descriptor.validate", "return_invalid", "validator point")
                .is_err()
        );
        assert!(
            recorder
                .observe_additional("spawn.before", "tamper_cwd", "forbidden pair")
                .is_err()
        );
        assert!(
            recorder
                .observe_additional("stdout.read", "missing", "unknown action")
                .is_err()
        );
        assert!(
            recorder
                .observe_additional("stdout.read", "exceed_stdout", "bad\nevidence")
                .is_err()
        );
    }
}
