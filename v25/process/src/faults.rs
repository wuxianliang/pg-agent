//! Closed E2 fault declaration and ordered actual-consumption tracking.
//!
//! The controller is deliberately synchronous and independent from the owner
//! crate. Declarations are validated before a scenario runs. A declaration is
//! consumed only after the conformance harness observes the runtime effect it
//! caused; consumption is in declaration order and exactly once per declared
//! object. Semantic or validation-only coverage is recorded separately as
//! scenario coverage and never substitutes for required injection coverage.

use v25_core::strict_json::{JsonObject, JsonValue};

/// Closed plan §5.5 point set accepted in declarations. Every point in this
/// set is required to have at least one observed injection-quality consumption
/// for report completeness; validation-only evidence may additionally be
/// recorded as scenario coverage but never substitutes for injection coverage.
pub const CLOSED_E2_INJECTION_POINTS: &[&str] = &[
    "descriptor.load",
    "descriptor.validate",
    "artifact.resolve",
    "artifact.verify",
    "runtime.verify",
    "argv.build",
    "env.build",
    "frame.encode",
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

pub const REQUIRED_E2_INJECTION_POINTS: &[&str] = CLOSED_E2_INJECTION_POINTS;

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

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FaultSpec {
    pub at: String,
    pub action: String,
    pub args: JsonObject,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ConsumptionKind {
    Injection,
    ScenarioCoverage,
}

impl ConsumptionKind {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Injection => "injection",
            Self::ScenarioCoverage => "scenario_coverage",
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
        let mut seen_points = std::collections::BTreeSet::new();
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
            if !CLOSED_E2_INJECTION_POINTS.contains(&at.as_str()) {
                return Err(format!("unknown injection point {at}"));
            }
            if !CLOSED_E2_FAULT_ACTIONS.contains(&action.as_str()) {
                return Err(format!("unknown fault action {action}"));
            }
            if !seen_points.insert(at.clone()) {
                return Err(format!(
                    "repeated fault declaration for injection point {at}"
                ));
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

    pub fn consume_injection(&mut self, at: &str, action: &str) {
        self.consume(at, action, ConsumptionKind::Injection);
    }

    pub fn consume_scenario_coverage(&mut self, at: &str, action: &str) {
        self.consume(at, action, ConsumptionKind::ScenarioCoverage);
    }

    fn consume(&mut self, at: &str, action: &str, kind: ConsumptionKind) {
        if self.error.is_some() {
            return;
        }
        let Some(expected) = self.specs.get(self.next) else {
            self.error = Some(format!(
                "unexpected consumed fault {at}/{action}: no declaration remains"
            ));
            return;
        };
        if expected.at != at {
            self.error = Some(format!(
                "wrong-order fault consumption: got {at}, expected {}",
                expected.at
            ));
            return;
        }
        if expected.action != action {
            self.error = Some(format!(
                "fault action mismatch at {at}: got {action}, expected {}",
                expected.action
            ));
            return;
        }
        self.next += 1;
        let sequence = self.consumptions.len() as u64 + 1;
        self.consumptions.push(FaultConsumption {
            sequence,
            at: at.to_owned(),
            action: action.to_owned(),
            kind,
        });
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

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ScenarioCoverage {
    pub at: String,
    pub action: String,
    pub evidence: String,
}

#[derive(Clone, Debug, Default)]
pub struct ScenarioCoverageRecorder {
    entries: Vec<ScenarioCoverage>,
}

impl ScenarioCoverageRecorder {
    pub fn observe(
        &mut self,
        at: &str,
        action: &str,
        evidence: impl Into<String>,
    ) -> Result<(), String> {
        if !CLOSED_E2_INJECTION_POINTS.contains(&at) {
            return Err(format!("unknown scenario coverage injection point {at}"));
        }
        if !CLOSED_E2_FAULT_ACTIONS.contains(&action) {
            return Err(format!("unknown scenario coverage action {action}"));
        }
        let evidence = evidence.into();
        if evidence.is_empty() || evidence.len() > 160 || evidence.chars().any(char::is_control) {
            return Err("scenario coverage evidence must be bounded printable text".to_owned());
        }
        let entry = ScenarioCoverage {
            at: at.to_owned(),
            action: action.to_owned(),
            evidence,
        };
        if !self.entries.contains(&entry) {
            self.entries.push(entry);
        }
        Ok(())
    }

    pub fn entries(&self) -> &[ScenarioCoverage] {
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
    fn validation_rejects_same_point_even_with_distinct_actions() {
        assert!(
            FaultController::new(&[
                fault("child.exit", "exit_signal"),
                fault("child.exit", "exit_code"),
            ])
            .is_err()
        );
    }

    #[test]
    fn validation_rejects_bad_shape_unknowns_and_duplicate_points() {
        assert!(FaultController::new(&[JsonValue::Null]).is_err());
        assert!(FaultController::new(&[fault("unknown.point", "timeout")]).is_err());
        assert!(FaultController::new(&[fault("deadline.wait", "unknown_action")]).is_err());
        assert!(
            FaultController::new(&[
                fault("deadline.wait", "timeout"),
                fault("deadline.wait", "timeout"),
            ])
            .is_err()
        );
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
    fn injection_consumption_is_ordered_one_shot() {
        let mut controller = FaultController::new(&[
            fault("deadline.wait", "timeout"),
            fault("response.classify", "timeout"),
        ])
        .expect("valid");
        controller.consume_injection("response.classify", "timeout");
        assert!(controller.verify_complete().is_err());
        assert!(controller.consumptions().is_empty());

        let mut controller = FaultController::new(&[
            fault("deadline.wait", "timeout"),
            fault("response.classify", "timeout"),
        ])
        .expect("valid");
        controller.consume_injection("deadline.wait", "timeout");
        controller.consume_injection("response.classify", "timeout");
        controller.verify_complete().expect("complete");
        assert_eq!(controller.consumptions().len(), 2);
        controller.consume_injection("deadline.wait", "timeout");
        assert!(controller.verify_complete().is_err());
    }

    #[test]
    fn scenario_coverage_recorder_is_closed_and_separate() {
        let mut recorder = ScenarioCoverageRecorder::default();
        recorder
            .observe(
                "response.decode",
                "return_invalid",
                "fixture malformed frame",
            )
            .expect("valid scenario coverage");
        assert!(recorder.observe("missing", "return_invalid", "x").is_err());
        assert!(recorder.observe("response.decode", "missing", "x").is_err());
        assert_eq!(recorder.entries().len(), 1);
    }

    #[test]
    fn action_mismatch_and_unconsumed_fail() {
        let mut mismatch =
            FaultController::new(&[fault("deadline.wait", "timeout")]).expect("valid");
        mismatch.consume_injection("deadline.wait", "fail_before");
        assert!(mismatch.verify_complete().is_err());
        let unconsumed = FaultController::new(&[fault("deadline.wait", "timeout")]).expect("valid");
        assert!(unconsumed.verify_complete().is_err());
    }
}
