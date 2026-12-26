//! Pure owned values. No database, journal, executor or admission capability.
use std::collections::BTreeSet;
use std::str::FromStr;

use bigdecimal::num_bigint::BigInt;
use serde_json::{Map, Number, Value};

use crate::canonical::{PythonPolicy, PythonValue};

fn python_from_value(value: &Value) -> Result<PythonValue, &'static str> {
    enum Work<'a> {
        Item(&'a Value),
        Bytes(&'static [u8]),
        Key(&'a str),
    }
    let mut stack = vec![Work::Item(value)];
    let mut raw = Vec::new();
    while let Some(work) = stack.pop() {
        match work {
            Work::Bytes(bytes) => raw.extend_from_slice(bytes),
            Work::Key(key) => {
                raw.extend_from_slice(&serde_json::to_vec(key).map_err(|_| "stats_fields")?)
            }
            Work::Item(Value::Array(values)) => {
                stack.push(Work::Bytes(b"]"));
                for (i, value) in values.iter().enumerate().rev() {
                    stack.push(Work::Item(value));
                    if i != 0 {
                        stack.push(Work::Bytes(b","));
                    }
                }
                stack.push(Work::Bytes(b"["));
            }
            Work::Item(Value::Object(values)) => {
                stack.push(Work::Bytes(b"}"));
                for (i, (key, value)) in values.iter().enumerate().rev() {
                    stack.push(Work::Item(value));
                    stack.push(Work::Bytes(b":"));
                    stack.push(Work::Key(key));
                    if i != 0 {
                        stack.push(Work::Bytes(b","));
                    }
                }
                stack.push(Work::Bytes(b"{"));
            }
            Work::Item(value) => raw.extend_from_slice(value.to_string().as_bytes()),
        }
    }
    PythonValue::parse_utf8(
        &raw,
        PythonPolicy::checked(0, None).map_err(|_| "stats_object")?,
    )
    .map_err(|_| "stats_object")
}

/// Decimal arbitrary precision integer. Never routed through a JSON float.
#[derive(Clone, Debug, Default, PartialEq, Eq, PartialOrd, Ord)]
pub struct ExactInteger(BigInt);
impl ExactInteger {
    pub fn parse(raw: &str) -> Result<Self, &'static str> {
        let digits = raw.strip_prefix('-').unwrap_or(raw);
        if digits.is_empty()
            || !digits.bytes().all(|b| b.is_ascii_digit())
            || (digits.len() > 1 && digits.starts_with('0'))
        {
            return Err("expected_integer");
        }
        BigInt::from_str(raw)
            .map(Self)
            .map_err(|_| "expected_integer")
    }
    pub fn decimal(&self) -> String {
        self.0.to_string()
    }
    fn from_value(value: &Value) -> Result<Self, &'static str> {
        match value {
            Value::Number(n) => Self::parse(&n.to_string()),
            _ => Err("expected_integer"),
        }
    }
    fn value(&self) -> Value {
        Value::Number(Number::from_str(&self.decimal()).expect("exact decimal integer"))
    }
}
impl From<i64> for ExactInteger {
    fn from(value: i64) -> Self {
        Self(value.into())
    }
}

/// Original receipt token. Fields are private so existing tokens cannot be
/// partially updated while reconciling against a replacement claim.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ClaimToken {
    attempt: ExactInteger,
    fence: ExactInteger,
    owner: String,
}
impl ClaimToken {
    pub fn new(
        attempt: ExactInteger,
        fence: ExactInteger,
        owner: String,
    ) -> Result<Self, &'static str> {
        if attempt < 1.into() || fence < 1.into() || fence > attempt || owner.is_empty() {
            return Err("invalid_claim_token");
        }
        Ok(Self {
            attempt,
            fence,
            owner,
        })
    }
    pub fn attempt(&self) -> &ExactInteger {
        &self.attempt
    }
    pub fn fence(&self) -> &ExactInteger {
        &self.fence
    }
    pub fn owner(&self) -> &str {
        &self.owner
    }
    pub fn from_python(value: &PythonValue) -> Result<Self, &'static str> {
        let invalid = || "invalid_claim_token";
        if value.object_len() != Some(3) {
            return Err(invalid());
        }
        let integer = |key| {
            let member = value.member(key).ok_or_else(invalid)?;
            ExactInteger::parse(member.number().ok_or_else(invalid)?).map_err(|_| invalid())
        };
        Self::new(
            integer("attempt")?,
            integer("fence")?,
            value
                .member("owner")
                .and_then(|v| v.text())
                .ok_or_else(invalid)?,
        )
    }
    pub fn from_value(value: &Value) -> Result<Self, &'static str> {
        let map = value.as_object().ok_or("invalid_claim_token")?;
        if map.len() != 3 {
            return Err("invalid_claim_token");
        }
        Self::new(
            ExactInteger::from_value(map.get("attempt").ok_or("invalid_claim_token")?)?,
            ExactInteger::from_value(map.get("fence").ok_or("invalid_claim_token")?)?,
            map.get("owner")
                .and_then(Value::as_str)
                .ok_or("invalid_claim_token")?
                .into(),
        )
    }
    pub fn value(&self) -> Value {
        serde_json::json!({"attempt": self.attempt.value(), "fence": self.fence.value(), "owner": self.owner})
    }
}

pub const STATS_FIELDS: [&str; 20] = [
    "rounds",
    "claimed",
    "executed",
    "settled",
    "reconciled",
    "recovered",
    "skipped",
    "idle",
    "last_reply",
    "scope_visits",
    "new_opportunities",
    "claim_conflicts",
    "prepared_attempts",
    "orphan_blocked",
    "recovery_commands",
    "recovery_applied",
    "recovery_has_more",
    "manual_debt_ids",
    "pending_work",
    "stop_reason",
];

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RoundStats {
    pub rounds: ExactInteger,
    pub claimed: ExactInteger,
    pub executed: ExactInteger,
    pub settled: ExactInteger,
    pub reconciled: ExactInteger,
    pub recovered: ExactInteger,
    pub skipped: ExactInteger,
    pub idle: bool,
    pub last_reply: Option<PythonValue>,
    pub scope_visits: ExactInteger,
    pub new_opportunities: ExactInteger,
    pub claim_conflicts: ExactInteger,
    pub prepared_attempts: ExactInteger,
    pub orphan_blocked: ExactInteger,
    pub recovery_commands: ExactInteger,
    pub recovery_applied: ExactInteger,
    pub recovery_has_more: bool,
    pub manual_debt_ids: BTreeSet<String>,
    pub pending_work: bool,
    pub stop_reason: Option<String>,
}
impl Default for RoundStats {
    fn default() -> Self {
        Self {
            rounds: 0.into(),
            claimed: 0.into(),
            executed: 0.into(),
            settled: 0.into(),
            reconciled: 0.into(),
            recovered: 0.into(),
            skipped: 0.into(),
            idle: true,
            last_reply: None,
            scope_visits: 0.into(),
            new_opportunities: 0.into(),
            claim_conflicts: 0.into(),
            prepared_attempts: 0.into(),
            orphan_blocked: 0.into(),
            recovery_commands: 0.into(),
            recovery_applied: 0.into(),
            recovery_has_more: false,
            manual_debt_ids: BTreeSet::new(),
            pending_work: false,
            stop_reason: None,
        }
    }
}
impl RoundStats {
    /// Deliberately narrow, exactly worker.py RoundStats.merge. In particular
    /// rounds, idle, fair counters, debt set and stop_reason remain unchanged.
    pub fn merge(&mut self, other: &Self) {
        self.claimed.0 += &other.claimed.0;
        self.executed.0 += &other.executed.0;
        self.settled.0 += &other.settled.0;
        self.reconciled.0 += &other.reconciled.0;
        self.recovered.0 += &other.recovered.0;
        self.skipped.0 += &other.skipped.0;
        if let Some(reply) = &other.last_reply {
            self.last_reply = Some(reply.clone());
        }
    }
    pub fn progress(&self) -> ExactInteger {
        ExactInteger(
            &self.claimed.0
                + &self.executed.0
                + &self.settled.0
                + &self.reconciled.0
                + &self.recovered.0,
        )
    }
    pub fn from_value(value: &Value) -> Result<Self, &'static str> {
        Self::from_python(&python_from_value(value)?)
    }
    pub fn from_python(value: &PythonValue) -> Result<Self, &'static str> {
        if value.object_len().is_none() {
            return Err("stats_object");
        }
        if value.object_len() != Some(STATS_FIELDS.len())
            || !STATS_FIELDS.iter().all(|key| value.member(key).is_some())
        {
            return Err("stats_fields");
        }
        let get = |key| value.member(key).ok_or("stats_fields");
        let integer = |key| {
            let v = get(key)?;
            ExactInteger::parse(v.number().ok_or("expected_integer")?)
        };
        let boolean = |key| get(key)?.boolean().ok_or("stats_boolean");
        let reply = get("last_reply")?;
        let reply = if reply.category() == "NoneType" {
            None
        } else if reply.object_len().is_some() {
            Some(
                PythonValue::parse_utf8(
                    &reply.canonical_bytes().map_err(|_| "stats_reply")?,
                    PythonPolicy::default(),
                )
                .map_err(|_| "stats_reply")?,
            )
        } else {
            return Err("stats_reply");
        };
        let manual_debt_ids = get("manual_debt_ids")?
            .string_array()
            .ok_or("stats_debt_set")?
            .into_iter()
            .collect();
        let stop = get("stop_reason")?;
        let stop_reason = if stop.category() == "NoneType" {
            None
        } else {
            Some(stop.text().ok_or("stats_stop_reason")?)
        };
        Ok(Self {
            rounds: integer("rounds")?,
            claimed: integer("claimed")?,
            executed: integer("executed")?,
            settled: integer("settled")?,
            reconciled: integer("reconciled")?,
            recovered: integer("recovered")?,
            skipped: integer("skipped")?,
            idle: boolean("idle")?,
            last_reply: reply,
            scope_visits: integer("scope_visits")?,
            new_opportunities: integer("new_opportunities")?,
            claim_conflicts: integer("claim_conflicts")?,
            prepared_attempts: integer("prepared_attempts")?,
            orphan_blocked: integer("orphan_blocked")?,
            recovery_commands: integer("recovery_commands")?,
            recovery_applied: integer("recovery_applied")?,
            recovery_has_more: boolean("recovery_has_more")?,
            manual_debt_ids,
            pending_work: boolean("pending_work")?,
            stop_reason,
        })
    }
    pub fn value(&self) -> Result<PythonValue, &'static str> {
        let mut map = Map::new();
        for (key, value) in [
            ("rounds", &self.rounds),
            ("claimed", &self.claimed),
            ("executed", &self.executed),
            ("settled", &self.settled),
            ("reconciled", &self.reconciled),
            ("recovered", &self.recovered),
            ("skipped", &self.skipped),
            ("scope_visits", &self.scope_visits),
            ("new_opportunities", &self.new_opportunities),
            ("claim_conflicts", &self.claim_conflicts),
            ("prepared_attempts", &self.prepared_attempts),
            ("orphan_blocked", &self.orphan_blocked),
            ("recovery_commands", &self.recovery_commands),
            ("recovery_applied", &self.recovery_applied),
        ] {
            map.insert(key.into(), value.value());
        }
        for (key, value) in [
            ("idle", self.idle),
            ("recovery_has_more", self.recovery_has_more),
            ("pending_work", self.pending_work),
        ] {
            map.insert(key.into(), Value::Bool(value));
        }
        map.insert(
            "manual_debt_ids".into(),
            Value::Array(
                self.manual_debt_ids
                    .iter()
                    .cloned()
                    .map(Value::String)
                    .collect(),
            ),
        );
        map.insert(
            "stop_reason".into(),
            self.stop_reason
                .clone()
                .map(Value::String)
                .unwrap_or(Value::Null),
        );
        // Only the shallow scalar fields pass through serde. The arbitrary
        // reply remains arena-owned across input, merge, encoding and drop.
        let mut raw = serde_json::to_vec(&Value::Object(map)).map_err(|_| "stats_fields")?;
        raw.pop();
        raw.extend_from_slice(b",\"last_reply\":");
        if let Some(reply) = &self.last_reply {
            raw.extend_from_slice(&reply.canonical_bytes().map_err(|_| "stats_reply")?);
        } else {
            raw.extend_from_slice(b"null");
        }
        raw.push(b'}');
        PythonValue::parse_utf8(
            &raw,
            PythonPolicy::checked(0, None).map_err(|_| "stats_reply")?,
        )
        .map_err(|_| "stats_reply")
    }
}

/// Three mutually exclusive transport fact classes. These are values, never
/// execution permits. Creating one cannot authorize a send or settlement.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum DispatchOutcome<F> {
    Responded {
        facts: F,
        wall_ms: ExactInteger,
    },
    KnownNotSent {
        reason: String,
        wall_ms: ExactInteger,
    },
    SendUncertain {
        reason: String,
        available_facts: Option<F>,
        wall_ms: ExactInteger,
    },
}
