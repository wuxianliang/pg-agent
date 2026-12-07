use crate::model::{LimiterDenialObservation, LimiterObservation};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use wasmtime::{ResourceLimiter, StoreLimits, StoreLimitsBuilder, Trap};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum LimiterResource {
    GuestMemoryLimit,
    TableLimit,
}

impl LimiterResource {
    pub fn as_str(self) -> &'static str {
        match self {
            LimiterResource::GuestMemoryLimit => "guest_memory_limit",
            LimiterResource::TableLimit => "table_limit",
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct FaultInjection {
    pub admission_clock_unix_us: Option<i64>,
    pub preflight_duration_micros: Option<u64>,
    pub instantiation_duration_micros: Option<u64>,
    pub limiter_denial_resource: Option<LimiterResource>,
    pub store_create_failure: Option<String>,
    pub set_fuel_failure: Option<String>,
    pub instantiation_failure: Option<String>,
    pub bind_failure: Option<String>,
    pub post_call_fuel_accounting_failure: Option<String>,
    pub post_call_response_serialization_failure: Option<String>,
    pub runtime_initialization_failure: Option<String>,
}

impl FaultInjection {
    pub fn is_empty(&self) -> bool {
        self.admission_clock_unix_us.is_none()
            && self.preflight_duration_micros.is_none()
            && self.instantiation_duration_micros.is_none()
            && self.limiter_denial_resource.is_none()
            && self.store_create_failure.is_none()
            && self.set_fuel_failure.is_none()
            && self.instantiation_failure.is_none()
            && self.bind_failure.is_none()
            && self.post_call_fuel_accounting_failure.is_none()
            && self.post_call_response_serialization_failure.is_none()
            && self.runtime_initialization_failure.is_none()
    }
}

#[derive(Clone, Debug)]
pub struct LimiterDenial {
    pub resource: LimiterResource,
    pub current: usize,
    pub desired: usize,
    pub maximum: Option<usize>,
    pub injected: bool,
}

pub struct AdapterStoreState {
    limits: StoreLimits,
    memory_limit_bytes: usize,
    table_limit_elements: usize,
    injected_denial_resource: Option<LimiterResource>,
    memory_growing_calls: u64,
    memory_denials: u64,
    table_growing_calls: u64,
    table_denials: u64,
    first_denial: Option<LimiterDenial>,
}

impl AdapterStoreState {
    pub fn new(
        memory_limit_bytes: usize,
        table_limit_elements: usize,
        injected_denial_resource: Option<LimiterResource>,
    ) -> Self {
        AdapterStoreState {
            limits: StoreLimitsBuilder::new()
                .memory_size(memory_limit_bytes)
                .table_elements(table_limit_elements)
                .build(),
            memory_limit_bytes,
            table_limit_elements,
            injected_denial_resource,
            memory_growing_calls: 0,
            memory_denials: 0,
            table_growing_calls: 0,
            table_denials: 0,
            first_denial: None,
        }
    }

    pub fn first_denial(&self) -> Option<&LimiterDenial> {
        self.first_denial.as_ref()
    }

    pub fn limiter_observation(&self, stage: Option<&str>) -> LimiterObservation {
        let mut observation = LimiterObservation::new(
            self.memory_limit_bytes as u64,
            self.table_limit_elements as u64,
        );
        observation.memory_growing_calls = self.memory_growing_calls;
        observation.memory_denials = self.memory_denials;
        observation.table_growing_calls = self.table_growing_calls;
        observation.table_denials = self.table_denials;
        if let (Some(stage), Some(denial)) = (stage, self.first_denial()) {
            observation.denial = Some(LimiterDenialObservation {
                resource: denial.resource.as_str().to_string(),
                stage: stage.to_string(),
                current: denial.current as u64,
                desired: denial.desired as u64,
                maximum: denial.maximum.map(|value| value as u64),
                injected: denial.injected,
            });
        }
        observation
    }

    fn record_denial(
        &mut self,
        resource: LimiterResource,
        current: usize,
        desired: usize,
        maximum: Option<usize>,
        injected: bool,
    ) {
        match resource {
            LimiterResource::GuestMemoryLimit => self.memory_denials += 1,
            LimiterResource::TableLimit => self.table_denials += 1,
        }
        if self.first_denial.is_none() {
            self.first_denial = Some(LimiterDenial {
                resource,
                current,
                desired,
                maximum,
                injected,
            });
        }
    }
}

impl ResourceLimiter for AdapterStoreState {
    fn memory_growing(
        &mut self,
        current: usize,
        desired: usize,
        maximum: Option<usize>,
    ) -> wasmtime::Result<bool> {
        self.memory_growing_calls += 1;
        let injected = self.injected_denial_resource == Some(LimiterResource::GuestMemoryLimit);
        let inner = ResourceLimiter::memory_growing(&mut self.limits, current, desired, maximum);
        let denied = injected || !matches!(inner, Ok(true));
        if denied {
            self.record_denial(
                LimiterResource::GuestMemoryLimit,
                current,
                desired,
                maximum,
                injected,
            );
        }
        if injected {
            Err(wasmtime::format_err!(
                "harness-only injected guest_memory_limit denial"
            ))
        } else {
            inner
        }
    }

    fn memory_grow_failed(&mut self, error: wasmtime::Error) -> wasmtime::Result<()> {
        ResourceLimiter::memory_grow_failed(&mut self.limits, error)
    }

    fn table_growing(
        &mut self,
        current: usize,
        desired: usize,
        maximum: Option<usize>,
    ) -> wasmtime::Result<bool> {
        self.table_growing_calls += 1;
        let injected = self.injected_denial_resource == Some(LimiterResource::TableLimit);
        let inner = ResourceLimiter::table_growing(&mut self.limits, current, desired, maximum);
        let denied = injected || !matches!(inner, Ok(true));
        if denied {
            self.record_denial(
                LimiterResource::TableLimit,
                current,
                desired,
                maximum,
                injected,
            );
        }
        if injected {
            Err(wasmtime::format_err!(
                "harness-only injected table_limit denial"
            ))
        } else {
            inner
        }
    }

    fn table_grow_failed(&mut self, error: wasmtime::Error) -> wasmtime::Result<()> {
        ResourceLimiter::table_grow_failed(&mut self.limits, error)
    }

    fn instances(&self) -> usize {
        ResourceLimiter::instances(&self.limits)
    }

    fn tables(&self) -> usize {
        ResourceLimiter::tables(&self.limits)
    }

    fn memories(&self) -> usize {
        ResourceLimiter::memories(&self.limits)
    }
}

pub fn unix_time_micros_now() -> Result<i64, String> {
    let now = SystemTime::now();
    match now.duration_since(UNIX_EPOCH) {
        Ok(duration) => {
            let micros = duration
                .as_secs()
                .checked_mul(1_000_000)
                .and_then(|seconds| seconds.checked_add(duration.subsec_micros() as u64))
                .ok_or_else(|| "system clock unix microseconds overflowed u64".to_string())?;
            i64::try_from(micros)
                .map_err(|_| "system clock unix microseconds do not fit i64".to_string())
        }
        Err(error) => {
            let duration = error.duration();
            let micros = duration
                .as_secs()
                .checked_mul(1_000_000)
                .and_then(|seconds| seconds.checked_add(duration.subsec_micros() as u64))
                .ok_or_else(|| "pre-epoch system clock microseconds overflowed u64".to_string())?;
            let micros = i64::try_from(micros)
                .map_err(|_| "pre-epoch system clock microseconds do not fit i64".to_string())?;
            micros
                .checked_neg()
                .ok_or_else(|| "pre-epoch system clock negation overflowed i64".to_string())
        }
    }
}

pub fn admission_clock(faults: &FaultInjection) -> Result<i64, String> {
    if let Some(value) = faults.admission_clock_unix_us {
        Ok(value)
    } else {
        unix_time_micros_now()
    }
}

pub fn elapsed_micros(started: Instant) -> u64 {
    let micros = started.elapsed().as_micros();
    u64::try_from(micros).unwrap_or(u64::MAX)
}

pub fn duration_plus_injection(actual: Duration, injected: Option<u64>) -> u64 {
    if let Some(injected) = injected {
        injected
    } else {
        u64::try_from(actual.as_micros()).unwrap_or(u64::MAX)
    }
}

pub fn trap_variant(error: &wasmtime::Error) -> Option<String> {
    error.downcast_ref::<Trap>().map(|trap| {
        match trap {
            Trap::UnreachableCodeReached => "unreachable",
            Trap::OutOfFuel => "out_of_fuel",
            Trap::StackOverflow => "stack_overflow",
            Trap::MemoryOutOfBounds => "memory_out_of_bounds",
            other => return format!("{other:?}").to_ascii_lowercase(),
        }
        .to_string()
    })
}

pub fn is_out_of_fuel(error: &wasmtime::Error) -> bool {
    matches!(error.downcast_ref::<Trap>(), Some(Trap::OutOfFuel))
}
