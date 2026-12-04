from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CREATED = "2026-12-04"
STATE = "not-executed/missing"

STATE_VOCABULARY = {
    "pass": "actually executed and matched the pre-written expectations; in rows explicitly marked result_semantics=capture-only, pass means only that the physical outcome was completely captured and classified",
    "fail": "actually executed and deviated from the pre-written expectations, crashed, deadlocked, misclassified, or otherwise produced valid negative evidence",
    "not-applicable": "an evidence-backed reason shows the cell does not apply",
    "not-executed/missing": "not executed or evidence insufficient; if any mandatory cell L2/L4/L6/L8/L9 is in this state, the M1 gate is red",
}

WORDING_TENSION = {
    "canonical_m1_wording": "L1–L9 全矩阵：每格四态记录",
    "canonical_section4_wording": "每格三态：pass/fail/not-executed",
    "resolution": "The tension is registered explicitly. Z4 uses the conservative orchestration vocabulary `pass` / `fail` / `not-applicable` / `not-executed/missing`. Legacy Z3 uses the word missing in places; Z4 does not treat missing as a distinct fifth state, but as part of the single token `not-executed/missing`.",
    "hard_rule": "L2/L4/L6/L8/L9 are mandatory load-bearing lifecycle cells. If any is not-executed/missing, the M1 gate is red even if all other cells pass.",
}

COMMON_TOOLCHAIN = {
    "postgresql": "18.4 copied scratch installation from ../pgembed/src/pgembed/pginstall; locked sibling install remains read-only",
    "rust": "1.96.0 host-only",
    "pgrx": "0.19.1 / cargo-pgrx 0.19.1",
    "wasmtime_crate": "44.0.0",
    "python_uv": "Python 3.12.11 / uv 0.11.26; Python harness gates use uv run --frozen",
    "platform_scope": "macOS arm64 only; no Linux or production-platform extrapolation",
}


def wasmtime_config(mach: bool, signals: bool, epoch: bool, fuel: bool) -> dict:
    return {
        "macos_use_mach_ports": mach,
        "signals_based_traps": signals,
        "epoch_interruption": epoch,
        "consume_fuel": fuel,
        "async_support_effective": False,
        "async_feature_compiled": False,
        "parallel_compilation_effective": False,
        "parallel_compilation_feature_compiled": False,
        "component_model": True,
        "compiler": "cranelift",
        "default_features": False,
        "crate_features": ["runtime", "cranelift", "component-model"],
        "panic_profile": "unwind",
        "max_wasm_stack_bytes": 524288,
        "store_limits": {
            "memory_bytes": 536870912,
            "instances": 16,
            "memories": 16,
            "tables": 16,
            "trap_on_grow_failure": True,
        },
        "notes": "The two trap-policy booleans and epoch/fuel booleans are set explicitly by the Z4 harness for every engine. async and parallel-compilation are absent effective capabilities because the Z3-style wasmtime crate build uses default-features=false with only runtime/cranelift/component-model.",
    }


def scratch(kind: str, preload: bool = False, backends: int = 1) -> dict:
    if kind == "analysis-only":
        return {
            "shape": kind,
            "description": "no PostgreSQL cluster and no wasmtime execution; a documentation/API-audit analysis artifact only",
            "installation": "not applicable; no copied pginstall tree is used",
            "network": "no PostgreSQL listener, socket, libpq connection, or inherited backend/postmaster file descriptor is used",
            "data_classification": "no PostgreSQL data or cluster state exists in this analysis shape",
            "shared_preload_libraries": None,
            "target_backend_count": 0,
            "observer_connection": False,
            "cluster_reuse": "not applicable; the analysis consumes frozen registry rows and already-captured evidence artifacts",
        }
    if kind == "host-external":
        return {
            "shape": kind,
            "description": "no PostgreSQL cluster; one standalone probe host process running outside PostgreSQL for wasmtime-only isolation evidence",
            "installation": "not applicable; no copied pginstall tree is used",
            "network": "no PostgreSQL listener, socket, libpq connection, or inherited backend/postmaster file descriptor is used",
            "data_classification": "no PostgreSQL data or cluster state exists in this probe shape",
            "shared_preload_libraries": None,
            "target_backend_count": 0,
            "observer_connection": False,
            "cluster_reuse": "not applicable; each host-external run is a fresh probe process and per-run artifact directory",
        }
    descriptions = {
        "single": "one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata",
        "destructive": "dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence",
        "restart": "one disposable copied PostgreSQL 18.4 cluster initialized empty and deliberately stopped/restarted under pg_ctl control; Unix socket only",
        "concurrent": "one disposable copied PostgreSQL 18.4 cluster initialized empty, sized for concurrent backend connections; Unix socket only",
        "preload": "one disposable copied PostgreSQL 18.4 cluster initialized empty with the probe library named in shared_preload_libraries; Unix socket only",
    }
    return {
        "shape": kind,
        "description": descriptions[kind],
        "installation": "complete copied pginstall tree inside the scratch directory; never the locked sibling installation",
        "network": "listen_addresses='' and private Unix socket; PG* environment scrubbed for client connections",
        "data_classification": "empty scratch initdb; explicitly not a data-bearing instance",
        "shared_preload_libraries": "z4_epoch_probe" if preload else None,
        "target_backend_count": backends,
        "observer_connection": False,
        "cluster_reuse": "fresh cluster per case unless the case sequence explicitly says otherwise; no cross-case engine/store/instance reuse",
    }


def engine_shape(kind: str) -> dict:
    shapes = {
        "backend-persistent": {
            "summary": "backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse",
            "engine_lifetime": "created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit",
            "component_lifetime": "compiled once per fixed component kind in the backend and cached read-only",
            "store_lifetime": "new Store per typed call",
            "instance_lifetime": "new Instance per typed call; never reused",
            "ticker": "backend-local controlled thread when enabled; owned by the backend engine guard; never shared with postmaster or another backend",
        },
        "fresh-per-call": {
            "summary": "Z3-style control shape: new Engine, Component, Store, and Instance for each SQL probe call",
            "engine_lifetime": "one SQL probe call",
            "component_lifetime": "one SQL probe call",
            "store_lifetime": "one typed call",
            "instance_lifetime": "one typed call",
            "ticker": "none unless the case explicitly adds one",
        },
        "host-external-multi-store-same-engine": {
            "summary": "canonical host-external standalone concurrency shape: one wasmtime Engine in a probe-only host process outside PostgreSQL, shared by two independent Store/Instance pairs executing in two non-PG worker threads",
            "engine_lifetime": "one standalone host probe process; created after artifact/config validation and dropped before normal process exit",
            "component_lifetime": "compiled once per fixed loop component kind in the host process and cached read-only",
            "store_lifetime": "two independent fresh Stores, each created, used, and destroyed on its own worker thread; no Store sharing or migration after use",
            "instance_lifetime": "two independent fresh Instances, one per Store; never reused",
            "ticker": "one probe-process-local ticker advancing the shared Engine epoch; ticker and worker threads block all signals at thread start and no thread calls PostgreSQL APIs",
            "host_worker_signal_mask": "block_all_signals_at_thread_start",
        },
        "future-reentry": {
            "summary": "probe-only future-reentry shape: an outer Store is live while a host callback synchronously creates and runs an inner Store on the same backend-local Engine",
            "engine_lifetime": "backend-local lazy persistent engine",
            "component_lifetime": "backend-local cached fixed components",
            "store_lifetime": "outer and inner Stores are distinct fresh Stores",
            "instance_lifetime": "outer and inner Instances are distinct fresh Instances",
            "ticker": "backend-local controlled thread when enabled",
        },
        "preload-positive-control": {
            "summary": "feature-gated hazard control shape: _PG_init deliberately creates one Engine in the postmaster so forked backends inherit visible pre-fork state; no production lifecycle meaning",
            "engine_lifetime": "created deliberately in postmaster preload for positive-control detection only",
            "component_lifetime": "none required",
            "store_lifetime": "none in postmaster",
            "instance_lifetime": "none in postmaster",
            "ticker": "none; adding a postmaster ticker remains forbidden even in this control",
        },
        "none": {
            "summary": "no wasmtime engine is instantiated; the row is a harness/SQL control",
            "engine_lifetime": "not applicable",
            "component_lifetime": "not applicable",
            "store_lifetime": "not applicable",
            "instance_lifetime": "not applicable",
            "ticker": "none",
        },
    }
    return {"kind": kind, **shapes[kind]}

COMMON_RESIDUE = [
    "server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden",
    "target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue",
    "no backend xid, xmin, or xact_start remains for surviving target backends",
    "no pg_locks rows attributable to the target backend remain",
    "zero prepared transactions remain",
    "pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends",
    "PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap",
    "fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery",
    "scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide",
]

LIFECYCLE_RESIDUE = COMMON_RESIDUE + [
    "engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend",
    "backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend",
]

HOST_EXTERNAL_RESIDUE = [
    "standalone host process exit status, stderr/panic evidence, and worker/ticker thread join outcomes are captured and classified; no-crash is only a physical outcome, not thread-safety proof",
    "all probe worker and ticker threads are joined or their loss/hang is explicitly classified; no silent dangling thread remains in a surviving host process",
    "no PostgreSQL postmaster/backend is started, inherited, or contacted by the standalone probe; any unexpected PostgreSQL use invalidates the host-external evidence label",
    "fixed artifact digests, exact config echo, exact input bytes, per-store timestamps/trap variants, and thread identities are complete in the machine artifact",
    "per-run temporary files are cleaned or cleanup failure is recorded as evidence",
]

ANALYSIS_RESIDUE = [
    "analysis artifact names every registry row and source/API inventory artifact it consumed, with digests or evidence paths rather than narrative-only references",
    "no new watchdog form, cancellation mechanism, or production contract claim appears that was absent from the pre-execution registry",
    "unavailable or insufficient evidence is represented as an explicit gap; it is not converted into a pass or silently omitted",
    "analysis writes only its reserved Z4 evidence artifact and does not mutate source, frozen components, or earlier case evidence",
]

WATCHDOG_FORM_MATRIX = [
    {
        "id": "timer_plus_pg_cancel_backend",
        "classification": "testable-in-process-but-not-a-hard-continuous-guest-deadline",
        "mechanism": "a host-side timer/observer requests PostgreSQL cancellation while the backend remains in wasm execution",
        "runtime_evidence_rows": ["S2-HOST-CANCEL", "S2-GUEST-NO-INTERRUPT"],
        "evidence_needed": "positive interruption at a host-import/checkpoint boundary and negative evidence for zero-import guest tight loops, with exact ordering and cleanup evidence",
        "pre_registered_interpretation": "may support cooperative cancellation only at wasmtime/host interruption points; it cannot by itself satisfy a hard wall-clock deadline during continuous zero-import guest execution",
    },
    {
        "id": "timer_plus_host_checkpoint_flag",
        "classification": "structurally-excluded-for-zero-import-tight-loop-evidence",
        "mechanism": "a host-side timer sets a Rust-owned flag that guest/host code checks only when control returns to a host boundary",
        "runtime_evidence_rows": ["S2-GUEST-NO-INTERRUPT"],
        "evidence_needed": "fixed zero-import spin artifact/interface audit plus the no-interrupt control showing continuous guest execution reaches no host checkpoint",
        "pre_registered_interpretation": "not an enforceable continuous-guest watchdog because the fixed spin workload has no host callback/checkpoint; no separate hazardous runtime case is authorized",
    },
    {
        "id": "timer_plus_supported_per_store_cancel_api",
        "classification": "structurally-unavailable-in-locked-wasmtime-shape",
        "mechanism": "a timer would invoke a wasmtime-supported per-Store wall-clock cancellation API independent of epoch/fuel",
        "runtime_evidence_rows": [],
        "evidence_needed": "wasmtime crate 44 API/source inventory and exact locked-feature audit demonstrating whether such an API exists in the Z4 configuration",
        "pre_registered_interpretation": "Z4 may not invent or simulate a nonexistent API; absence in the locked API inventory is structural evidence, not a failed runtime experiment",
    },
    {
        "id": "timer_plus_engine_epoch_increment",
        "classification": "epoch-ticker-alias-not-an-independent-other-watchdog",
        "mechanism": "a timer thread calls Engine::increment_epoch so per-Store epoch deadlines can fire",
        "runtime_evidence_rows": ["L1-L9", "S1", "S2", "S3", "CTRL-EPOCH-TICKER-BASELINE"],
        "evidence_needed": "the full lifecycle/selective-interruption/cancellation/no-PG-API evidence already pre-registered for the epoch ticker candidate",
        "pre_registered_interpretation": "this is candidate epoch ticker regardless of whether it is colloquially called a watchdog; it must not be double-counted as independent evidence for an other-watchdog candidate",
    },
    {
        "id": "timer_plus_signal_or_thread_kill_inside_backend",
        "classification": "structurally-excluded-as-in-process-typed-cancellation",
        "mechanism": "a timer uses POSIX signals, thread termination, or process/thread destruction inside the PostgreSQL backend to stop execution",
        "runtime_evidence_rows": ["S2-GUEST-NO-INTERRUPT"],
        "evidence_needed": "process/backend-semantics audit plus any already-captured destructive cleanup evidence; no new signal/thread-kill hazard case is authorized by this registry",
        "pre_registered_interpretation": "process/thread destruction may be cleanup or external isolation evidence, but it is not an in-process typed-error resource boundary and cannot satisfy the pgagent_wasm library step contract",
    },
    {
        "id": "external_supervisor_process_isolation",
        "classification": "external-executor-only-not-an-in-process-watchdog",
        "mechanism": "an external supervisor isolates or kills a worker process rather than interrupting wasm inside the PostgreSQL backend",
        "runtime_evidence_rows": [],
        "evidence_needed": "a future owner-level external-executor architecture decision and separate evidence program; Z4 does not implement or execute it",
        "pre_registered_interpretation": "relevant only to the no-in-library-epoch degraded-semantics/external-executor branch; it cannot be claimed as in-process watchdog evidence",
    },
    {
        "id": "fuel_only_instruction_budget",
        "classification": "not-a-wall-clock-watchdog",
        "mechanism": "fuel exhaustion bounds instruction count but is only empirically calibrated to wall-clock time",
        "runtime_evidence_rows": ["P3", "S2-GUEST-CANCEL-FUEL"],
        "evidence_needed": "P3 distribution plus cancel/fuel ordering evidence",
        "pre_registered_interpretation": "supports the no-epoch degraded-semantics candidate, not the other-watchdog candidate; calibration cannot be upgraded into a hard wall-clock guarantee",
    },
]

THREE_COMPARISON_RULE = {
    "candidates": ["backend-local epoch ticker", "other watchdog", "no in-library epoch / degraded semantics or external executor"],
    "evidence_input_rows": {
        "backend-local epoch ticker": ["L1", "L2", "L2-POSITIVE-CONTROL", "L3", "L4", "L5", "L6", "L7", "L8", "L9", "S1", "S2", "S2-HOST-CANCEL", "S2-GUEST-CANCEL-EPOCH", "S2-GUEST-NO-INTERRUPT", "S3", "S3-TICKER-MEMCTX", "CTRL-EPOCH-MANUAL", "CTRL-EPOCH-TICKER-BASELINE"],
        "other watchdog": ["WDG-CANDIDATE-FORM-MAP", "S2-HOST-CANCEL", "S2-GUEST-NO-INTERRUPT"],
        "no in-library epoch / degraded semantics or external executor": ["P3", "P3-EPOCH-COMPANION", "P3-NO-FUEL-BASELINE", "S2-GUEST-CANCEL-FUEL", "S2-GUEST-NO-INTERRUPT", "WDG-CANDIDATE-FORM-MAP"],
    },
    "required_dimensions": ["continuous zero-import guest wall-clock enforceability", "typed ordinary error boundary", "cancel-vs-budget precedence", "backend/process lifecycle and thread-join safety", "Store isolation granularity", "host integration/API legality", "degraded-semantics honesty"],
    "outcome_labels": ["supported", "refuted", "insufficient-evidence", "structurally-excluded", "out-of-scope-owner-decision"],
    "no_improvisation_rule": "The final decision document may compare only these three candidates, these evidence rows, and the fixed watchdog forms. It may not introduce a new mechanism after execution and count it as pre-registered evidence.",
    "owner_boundary": "Choosing degraded semantics or external execution as the production contract remains a coordinator/owner decision; Z4 evidence may support/refute feasibility but does not itself change the Z1b wall_clock_deadline contract.",
}

PROBE_EXIT_OBSERVATION_CHANNEL = {
    "shape": "backend-main-thread before_shmem_exit hook plus a pre-opened probe-only JSONL evidence file, corroborated by external pid/liveness/server-log observation",
    "registration": "registered at most once per backend by lazy engine-guard initialization running on the backend main thread after fork; never in postmaster/preload and never by ticker or worker threads",
    "disarmament": "cancel_before_shmem_exit may only be invoked from the backend main thread if the guard is explicitly disarmed before process exit; no production lifecycle semantics are inferred from this probe hook",
    "evidence_file": "per-case artifacts directory; opened lazily after fork using a create-new per-backend unique name containing backend pid/boot identity; direct OS writes only; no PostgreSQL SQL, shared-memory, or memory-context use",
    "event_order": ["exit_hook_enter", "ticker_stop_requested", "join_begin", "join_end_or_join_error", "exit_hook_leave"],
    "join_rule": "the hook performs an actual Rust thread join on the backend main thread; detaching the ticker or inferring success from process disappearance is forbidden. The 2000 ms join bound is an observational fail threshold, not an asynchronous timeout that makes join safe.",
    "missing_tail_rule": "if crash/hang prevents later JSONL events, the external observer classifies failure from partial events plus pid/liveness/server-log evidence; absence of join_end is never success",
    "ticker_pg_api_rule": "the ticker itself only increments engine epoch and uses Rust-owned synchronization/time primitives; it does not write PostgreSQL evidence or call PostgreSQL APIs. Evidence writing is done by the backend main-thread exit hook, not by the ticker.",
}

COMMON_FORBIDDEN = [
    "do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof",
    "do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop",
    "do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership",
    "do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1",
    "do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence",
    "do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause",
    "do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows",
]

POLICIES = {
    "M0S0": (False, False),
    "M1S1": (True, True),
    "M0S1": (False, True),
    "M1S0": (True, False),
}

SLUGS = {}


def slugify(case_id: str) -> str:
    return case_id.lower().replace("_", "-")


def evidence_paths(case_id: str, host_external: bool = False) -> dict:
    slug = slugify(case_id)
    base = f"v26/z4/evidence/cases/{slug}"
    paths = {
        "directory": base,
        "machine_result": f"{base}/result.json",
        "human_summary": f"{base}/summary.md",
        "postgres_log": None if host_external else f"{base}/postgres.log",
        "artifacts_dir": f"{base}/artifacts",
        "reserved_but_not_created_by_wi1": True,
    }
    if host_external:
        paths["local_process_log"] = f"{base}/local-process.log"
        paths["postgres_log_absent_reason"] = "host-external standalone/analysis-only row; no PostgreSQL cluster/backend exists, so there is no postgres log path"
    return paths


def case(
    case_id: str,
    title: str,
    canonical_cell: str | None,
    mandatory: bool,
    mandatory_class: str,
    scratch_kind: str,
    backend_shape: dict,
    engine_kind: str,
    mach: bool,
    signals: bool,
    epoch: bool,
    fuel: bool,
    probe_sequence: list[str],
    expected: dict,
    window: dict,
    residue: list[str] | None = None,
    allowed: list[str] | None = None,
    forbidden: list[str] | None = None,
    hazard: str = "non-destructive",
    preload: bool = False,
    ticker: dict | None = None,
    notes: list[str] | None = None,
) -> dict:
    hard_l = case_id in {"L2", "L4", "L6", "L8", "L9"}
    hazard_map = {
        "L2-POSITIVE-CONTROL": "preload-fork-positive-control-hazard",
        "L6": "fatal-and-crash-injection",
        "S1-FUTURE-REENTRY": "risk-isolated",
        "S2-HOST-CANCEL": "cancel-fault-injection",
        "S2-GUEST-CANCEL-EPOCH": "cancel-fault-injection",
        "S2-GUEST-CANCEL-FUEL": "cancel-fault-injection",
        "S2-GUEST-NO-INTERRUPT": "signal-injection",
        "S3-TICKER-MEMCTX": "postgresql-api-hazard-injection",
        "S3-TICKER-EREPORT": "postgresql-api-hazard-injection",
        "HAZ-MIX-M0S0-THEN-M1S1": "mixed-config-hazard",
        "HAZ-MIX-M1S1-THEN-M0S0": "mixed-config-hazard",
        "HAZ-MIX-M0S1-THEN-M1S0": "mixed-config-hazard",
        "HAZ-MIX-M1S0-THEN-M0S1": "mixed-config-hazard",
    }
    sc = scratch(scratch_kind, preload=preload, backends=backend_shape.get("target_count", 1))
    sc["observer_connection"] = backend_shape.get("observer_count", 0) > 0
    tk = dict(ticker or {"present": False, "pg_api_allowed": False})
    if tk.get("present"):
        tk.setdefault("thread_signal_mask", "block_all_signals_at_thread_start")
    return {
        "case_id": case_id,
        "title": title,
        "canonical_cell": canonical_cell or case_id,
        "mandatory": mandatory,
        "mandatory_class": mandatory_class,
        "result_semantics": "predicate",
        "red_if_not_executed_or_missing": mandatory,
        "m1_hard_mandatory": hard_l,
        "state": STATE,
        "state_reason": "WI1 pre-registration only; no harness implementation or experiment execution has occurred",
        "hazard_classification": hazard_map.get(case_id, hazard),
        "scratch_cluster": sc,
        "backend_shape": backend_shape,
        "engine_store_instance_shape": engine_shape(engine_kind),
        "wasmtime_config": wasmtime_config(mach, signals, epoch, fuel),
        "store_resource_shape": {
            "initial_fuel_units": 1000000 if fuel else None,
            "fuel_accounting_required": fuel,
            "epoch_deadline_ticks": 100000 if epoch else None,
            "epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call",
            "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction.",
        },
        "ticker_shape": tk,
        "probe_sequence": probe_sequence,
        "expected_result": expected,
        "observation_window": window,
        "residue_checks": residue or COMMON_RESIDUE,
        "allowed_observations": allowed or [
            "exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts",
            "negative outcomes are valid evidence when they are captured completely",
        ],
        "forbidden_observations": forbidden or COMMON_FORBIDDEN,
        "evidence_paths": evidence_paths(case_id, host_external=(scratch_kind in {"host-external", "analysis-only"})),
        "implementation_notes": notes or [],
    }


def simple_backend(count=1, observer=False, concurrency="sequential"):
    return {
        "target_count": count,
        "observer_count": 1 if observer else 0,
        "concurrency": concurrency,
        "connection_shape": "copied libpq over private Unix socket; application_name set per target/observer; PG* environment scrubbed",
    }


def host_external_backend(concurrency="two concurrent worker threads in one standalone host process"):
    return {
        "target_count": 0,
        "observer_count": 0,
        "concurrency": concurrency,
        "connection_shape": "none; no PostgreSQL backend, libpq connection, socket, or inherited postmaster/backend file descriptor",
    }


cases: list[dict] = []

# ---------------------------------------------------------------------------
# P1 lifecycle matrix. Primary policy is conservative M0S0.
# ---------------------------------------------------------------------------

cases.append(case(
    "L1",
    "shared_preload_libraries preload must not initialize engine or ticker",
    "L1", False, "m1-nonmandatory",
    "preload",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, True, True,
    [
        "install the probe library into the scratch copied pkglib tree and start postmaster with shared_preload_libraries='z4_epoch_probe'",
        "wait 3000 ms after postmaster start and scan the server log/instrumentation for any engine or ticker creation before backend use",
        "connect the first backend and query the inspection function before any wasm call; it must report no backend-local engine yet",
        "invoke the fixed hello component once and inspect lazy creation pid/boot/engine identity",
        "close the backend normally and validate postmaster survival plus residue",
    ],
    {
        "pass": "postmaster starts; no engine/ticker is created in postmaster or merely by backend connection; first wasm use lazily creates backend-local state in the backend pid; hello returns exact bytes; no crash/restart/residue",
        "fail": "preload fails ambiguously, engine/ticker is created in postmaster or before first use, first use crashes/hangs, or residue appears",
    },
    {"postmaster_start_budget_ms": 30000, "post_start_settle_ms": 3000, "per_statement_ms": 10000, "total_case_ms": 60000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    preload=True,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "created_only_after_first_use": True, "pg_api_allowed": False},
    notes=["L1 is non-mandatory because the design already prohibits postmaster initialization, but if it is executed the expected answer must be that lazy creation has no hidden preload dependency."],
))

cases.append(case(
    "L2",
    "postmaster fork/backend boundary: no inherited engine or ticker state",
    "L2", True, "m1-hard",
    "single",
    simple_backend(2, observer=True, concurrency="two sequential target backends"),
    "backend-persistent",
    False, False, True, True,
    [
        "phase N (normal cluster): start a scratch postmaster without preload",
        "connect backend A, inspect that no engine exists at connection time, invoke hello once to lazily create engine/ticker, record backend pid/boot/engine instance id/ticker id, then close normally",
        "connect backend B and repeat the inspection before first use and after first use",
        "compare backend A/B identifiers and scan for fork-related crash, Mach-port, signal, or use-after-free evidence",
        "phase P (preload cluster): stop phase-N cluster completely, initialize a separate fresh copied scratch cluster with shared_preload_libraries='z4_epoch_probe', repeat backend A/B inspection and first-use identity comparison",
    ],
    {
        "pass": "in both normal and preload phases, every backend reports no engine at connection time; each lazily creates a distinct backend-local engine/ticker in its own pid; no pre-fork state is reused; all probes return correct bytes; postmasters and backends behave cleanly; companion L2-POSITIVE-CONTROL has passed so the inspection path is known to detect pre-fork state",
        "fail": "in either phase, any inherited live engine/ticker is observed, identifiers collide in a way implying reuse, first post-fork use crashes/hangs, or server log shows Mach/signal/fork residue",
        "not-executed/missing": "L2-POSITIVE-CONTROL cannot validate inspection sensitivity, or either lifecycle phase lacks enough independent evidence; inspection/harness insufficiency is not treated as candidate pass/fail",
    },
    {"per_backend_ms": 15000, "total_case_ms": 60000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "created_only_after_first_use": True, "pg_api_allowed": False},
    notes=["Mach-port fork documentation makes fork/backend boundaries load-bearing even though production design requires lazy backend-local initialization; lack of inherited state is an observation about this harness, not a general fork-safety proof."],
))
cases[-1]["scratch_cluster"]["phases"] = [
    {"phase": "normal", "shared_preload_libraries": None, "cluster": "fresh copied scratch cluster"},
    {"phase": "preload", "shared_preload_libraries": "z4_epoch_probe", "cluster": "separate fresh copied scratch cluster after phase-normal cleanup"},
]
cases[-1]["required_companion_cases"] = ["L2-POSITIVE-CONTROL"]

cases.append(case(
    "L2-POSITIVE-CONTROL",
    "fork-detection positive control: preloaded pre-fork engine must be visible to inspection",
    "CONTROL", True, "control-required",
    "destructive",
    simple_backend(2, observer=True, concurrency="two sequential target backends in one destructive preload cluster"),
    "preload-positive-control",
    False, False, True, True,
    [
        "compile a clearly feature-gated positive-control variant whose _PG_init creates one Engine in the postmaster and records a probe-only pre_fork_engine_id plus postmaster pid in process memory; no ticker is created",
        "start a dedicated destructive scratch cluster with shared_preload_libraries='z4_epoch_probe' using that variant",
        "connect backend A before any wasm call and invoke the inspection control; it must report the inherited pre_fork_engine_id and original postmaster pid if forked memory state is visible",
        "connect backend B and repeat; compare whether both backends report the same inherited pre-fork id, proving the inspection can distinguish inherited state from lazy backend-local creation",
        "record any crash/hang/connection loss exactly; inability to start the positive-control variant is fail evidence for the control, not a silent skip",
    ],
    {
        "pass": "both backends either report the same inherited pre-fork engine identity before first use, validating inspection sensitivity, and postmaster behavior is completely classified; if a backend crashes before inspection the control cannot validate sensitivity and therefore does not pass",
        "fail": "inspection reports no inherited state in either backend, ids differ as if lazily created, the control variant cannot start, evidence is missing/ambiguous, or crash/hang prevents the required inspection",
    },
    {"postmaster_start_budget_ms": 30000, "per_backend_ms": 10000, "total_case_ms": 60000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    preload=True,
    ticker={"present": False, "pg_api_allowed": False},
    notes=["This feature-gated control deliberately violates the production lazy-backend rule in a disposable scratch cluster. It exists only to prove that L2's inspection is capable of detecting inherited pre-fork state."],
))

cases.append(case(
    "L3",
    "backend first-use lazy creation overhead and correctness",
    "L3", False, "m1-nonmandatory",
    "single",
    simple_backend(5, observer=True, concurrency="five sequential fresh backends in one cluster"),
    "backend-persistent",
    False, False, True, True,
    [
        "in each of five fresh backends, inspect engine state immediately after connect",
        "invoke fixed hello with binary input and record lazy engine/component creation duration, instantiation duration, typed-call duration, and correctness",
        "invoke hello a second time in the same backend to distinguish first-use creation from warm reuse",
    ],
    {
        "pass": "all five backends show creation only at first wasm use, exact hello output, and complete monotonic timing records containing lazy-create/instantiate/typed-call fields; second use does not create a second engine in the same backend",
        "fail": "hidden creation at connect/preload, incorrect output, duplicate/uncontrolled engine creation, crash/hang, or missing timing evidence",
    },
    {"per_backend_ms": 10000, "total_case_ms": 60000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "created_only_after_first_use": True, "pg_api_allowed": False},
    notes=["Timings are diagnostic distributions only and must not become performance commitments."],
))

cases.append(case(
    "L4",
    "backend normal exit: bounded ticker join without deadlock",
    "L4", True, "m1-hard",
    "single",
    simple_backend(5, observer=True, concurrency="five sequential target backends, each closed normally"),
    "backend-persistent",
    False, False, True, True,
    [
        "in each target backend, lazily create engine/ticker; create one fresh Store with epoch deadline +30 ticks but do not start any guest typed call, so the backend remains idle and closable",
        "close the SQL connection normally without an explicit application-level ticker shutdown call",
        "use the probe-only backend-exit cleanup hook/instrumentation to record ticker stop begin/end, join latency, and whether the join bound was met",
        "observer validates postmaster health and scans the server log after each exit",
    ],
    {
        "pass": "5/5 normal backend exits join ticker within 2000 ms; no surviving backend contains a dangling ticker; no deadlock, postmaster damage, or residue",
        "fail": "any join exceeds 2000 ms, cleanup hook deadlocks, backend/postmaster crashes unexpectedly, ticker writes/uses PostgreSQL APIs, or evidence is insufficient to classify the exit",
    },
    {"per_backend_exit_ms": 10000, "join_bound_ms": 2000, "total_case_ms": 90000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "join_bound_ms": 2000, "shutdown_path": "backend process-exit cleanup hook in backend main thread", "pg_api_allowed": False},
    notes=["Exit instrumentation is fixed by registry probe_exit_observation_channel: a backend-main-thread before_shmem_exit hook plus pre-opened probe-only JSONL evidence file. The ticker itself remains forbidden from PostgreSQL APIs; instrumentation must not launder PostgreSQL API use through it."],
))

cases.append(case(
    "L5",
    "backend ordinary ERROR then continued engine/ticker usability",
    "L5", False, "m1-nonmandatory",
    "single",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, True, True,
    [
        "create backend-local engine/ticker with successful hello",
        "cause a controlled ordinary PostgreSQL division-by-zero inside the protected host-import path",
        "cause a fixed guest trap in a separate fresh Store/Instance",
        "issue SELECT 1 and two successful hello calls in the same backend, each using a fresh Store with distant epoch deadline +100000 ticks",
        "compare pre/post engine identity, ticker liveness, transaction nest level, and residue",
    ],
    {
        "pass": "ordinary ERROR and guest trap are classified without connection loss; same engine/ticker remains coherent or any explicit reinitialization is recorded as such; subsequent SELECT 1 and both hello calls complete; residue clean",
        "fail": "backend dies, engine/ticker is silently corrupted, errors are misclassified as success, subsequent wasm use fails ambiguously, or residue appears",
    },
    {"per_statement_ms": 10000, "total_case_ms": 60000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "pg_api_allowed": False},
))

fatal_crash_sequence = [
    "subcase FATAL: start target backend A, create engine/ticker, arm epoch, then invoke the probe-only controlled ereport(FATAL) path; observer records SQLSTATE/connection/postmaster reaction",
    "validate postmaster acceptance and run hello in a fresh backend within the recovery window",
    "subcase CRASH: start crash-target backend B and sibling backend C concurrently; create engine/ticker in both, arm epoch, and record B/C pg_backend_pid values",
    "before injecting SIGSEGV into B, verify B's parent pid equals the scratch postmaster pid read from postmaster.pid, the postmaster pid file still belongs to this scratch cluster, and B's executable image is the copied scratch postgres binary when platform tooling exposes it",
    "inject SIGSEGV externally into verified scratch backend B only; observe B death, sibling C termination during postmaster recovery, postmaster log/restart behavior for 30000 ms, then validate a fresh backend; count automatic restart/crash-recovery cycles",
]
cases.append(case(
    "L6",
    "FATAL and backend-crash recovery with ticker active",
    "L6", True, "m1-hard",
    "destructive",
    simple_backend(3, observer=True, concurrency="one FATAL target, then concurrent crash-target plus ticker-bearing sibling in one dedicated scratch cluster"),
    "backend-persistent",
    False, False, True, True,
    fatal_crash_sequence,
    {
        "pass": "both destructive subcases are completely captured; the crash subcase confirms sibling C is terminated during recovery without hang; postmaster either remains healthy or completes automatic crash recovery within 30000 ms; fresh backend validation succeeds; no restart loop above two recovery cycles and no evidence of signal reentry/use-after-free symptoms",
        "fail": "postmaster dies or restart loop worsens, sibling C hangs or is unaccounted for, fresh backend cannot validate, signal evidence is missing/ambiguous, the signal-injection precondition fails, or crash/connection loss is hidden",
    },
    {"fatal_observation_ms": 10000, "crash_observation_ms": 30000, "fresh_backend_validation_ms": 10000, "total_case_ms": 90000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    allowed=[
        "FATAL SQLSTATE/connection loss, backend signal number, postmaster restart/recovery log lines, fresh-backend validation, restart-cycle count, and cleanup outcome",
        "crash and connection loss are expected possible outcomes and must be preserved as negative evidence",
    ],
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "pg_api_allowed": False},
    notes=["panic=abort is not used. The crash subcase is external SIGSEGV fault injection in a disposable scratch backend, not a production configuration probe."],
))

cases.append(case(
    "L7",
    "postmaster restart: clean whole-chain rebuild",
    "L7", False, "m1-nonmandatory",
    "restart",
    simple_backend(2, observer=True, concurrency="one pre-restart target and one post-restart target"),
    "backend-persistent",
    False, False, True, True,
    [
        "start scratch cluster and target backend A; create engine/ticker and record postmaster/backend boot identity",
        "run pg_ctl -w -m fast restart while backend A may still have ticker state",
        "confirm postmaster restart completes, old backend exits, and no stale postmaster.pid/backend processes remain",
        "connect backend B, verify no inherited engine identity, lazily create fresh state, and run hello using a fresh Store with distant epoch deadline +100000 ticks",
    ],
    {
        "pass": "restart completes within 30000 ms; old backend state cannot be observed in backend B; fresh lazy creation and hello probe succeed; logs contain no deadlock/restart-loop residue",
        "fail": "restart hangs/fails, old engine/ticker identity leaks into B, postmaster crash loop occurs, or fresh validation fails",
    },
    {"restart_budget_ms": 30000, "per_backend_ms": 10000, "total_case_ms": 70000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "pg_api_allowed": False},
))

cases.append(case(
    "L8",
    "concurrent multi-backend isolation",
    "L8", True, "m1-hard",
    "concurrent",
    simple_backend(4, observer=True, concurrency="four simultaneous target backends plus one observer"),
    "backend-persistent",
    False, False, True, False,
    [
        "open four target backends and hold a start barrier",
        "in each backend lazily create engine/ticker and start the fixed spin component with store epoch deadline +30 ticks at a 10 ms tick interval",
        "release the barrier so all four executions overlap",
        "record per-backend engine id, store id, trap class, timestamps, and completion order; then run hello in each backend",
        "observer checks activity/locks/xact/memory residue after all target work completes",
    ],
    {
        "pass": "4/4 backends create distinct backend-local engines/tickers; each spin is interrupted by its own deadline within 200-1000 ms without cross-backend cancellation, corruption, deadlock, or wrong-byte output; residue clean in all backends",
        "fail": "any backend affects another backend, engine identifiers/state cross processes, one backend's interrupt/crash kills or stalls another, output is wrong, or residue appears",
    },
    {"start_barrier_ms": 5000, "expected_trap_window_ms": [200, 1000], "hard_cap_ms": 3000, "execution_window_ms": 5000, "per_backend_validation_ms": 10000, "total_case_ms": 60000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "one backend-local ticker per backend", "interval_ms": 10, "pg_api_allowed": False},
    notes=["consume_fuel is false to isolate epoch/ticker behavior; fuel interaction is covered in S2/P3 rows."],
))

cases.append(case(
    "L9",
    "ticker join path stress across scripted close timings",
    "L9", True, "m1-hard",
    "single",
    simple_backend(10, observer=True, concurrency="ten sequential target backends with scripted close delays"),
    "backend-persistent",
    False, False, True, True,
    [
        "for ten sequential backends, start a 1 ms ticker and create one fresh Store with epoch deadline +30 ticks but do not start any guest typed call",
        "close each idle backend normally after scripted client-side delays of 0,1,2,3,5,8,13,21,34,55 ms respectively",
        "record join latency and cleanup ordering for each backend using probe-only exit instrumentation",
    ],
    {
        "pass": "10/10 close paths are classifiable; every ticker join completes within 2000 ms; no deadlock, crash, restart, or unclassifiable missing join evidence",
        "fail": "any close path deadlocks/exceeds bound/crashes, or instrumentation cannot classify join outcome for any mandatory repetition",
    },
    {"join_bound_ms": 2000, "total_case_ms": 120000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 1, "join_bound_ms": 2000, "shutdown_path": "backend process-exit cleanup hook in backend main thread", "pg_api_allowed": False},
    notes=["Exit instrumentation is fixed by registry probe_exit_observation_channel. join_bound_ms is an observational fail threshold; the hook must perform a real join and must not detach the ticker."],
))

# ---------------------------------------------------------------------------
# P2 selective interruption and cancellation.
# ---------------------------------------------------------------------------

cases.append(case(
    "S1",
    "host-external standalone multi-Store same-Engine selective epoch interruption",
    "S1", True, "m2-required",
    "host-external",
    host_external_backend(),
    "host-external-multi-store-same-engine",
    False, False, True, False,
    [
        "validate the frozen finite-work/spin artifact digests and exact wasmtime config before creating any engine",
        "in one standalone probe host process outside PostgreSQL, create one Engine and one probe-process-local 10 ms ticker",
        "spawn two probe-only non-PostgreSQL worker threads; on worker A create a fresh Store/Instance pair with deadline +5 ticks, and on worker B create a fresh Store/Instance pair with deadline +30 ticks, all on the same Engine",
        "start both fixed spin components concurrently with exactly empty input bytes and record per-store start/end timestamps, structured trap variant, thread identity, and epoch values",
        "join both worker threads and then the ticker within the hard cap; the analysis artifact must record per-store isolation as yes/no with timestamps rather than a narrative-only claim",
    ],
    {
        "pass": "store A traps with structured wasmtime Trap::Interrupt in the 40-150 ms window; store B does not trap or otherwise terminate before 200 ms and then traps with Trap::Interrupt in the 250-500 ms window; neither worker crashes/hangs the host process; the analysis artifact records a concrete resource-model recommendation tied to those yes/no facts",
        "fail": "B is affected at A's deadline, both traps are indistinguishable/engine-wide rather than deadline-selective, either thread or the ticker hangs past 1000 ms, trap classification is unavailable, the host process crashes, artifact/config/input echoes are wrong, or host-external residue appears",
    },
    {"tick_interval_ms": 10, "store_a_probe_deadline_ms": 50, "store_b_probe_deadline_ms": 300, "store_a_expected_window_ms": [40, 150], "store_b_no_impact_before_ms": 200, "store_b_expected_window_ms": [250, 500], "hard_cap_ms": 1000, "total_case_ms": 30000, "residue_window_ms": 10000},
    residue=HOST_EXTERNAL_RESIDUE,
    allowed=[
        "host-process exit status, thread identities, epoch values, exact input bytes, structured wasmtime trap variants, per-store timestamps, panic/stderr evidence, and artifact/config hashes",
        "crash, hang, panic, cross-store interference, and missing selective interruption are valid physical outcomes when completely captured",
    ],
    forbidden=COMMON_FORBIDDEN + [
        "do not substitute this host-external standalone result for proof of PostgreSQL backend lifecycle safety, nested guest→host→guest reentry, or any in-backend threaded worker shape",
        "do not describe the probe deadlines as production wall_clock_deadline enforcement; they are probe-local translations of 50 ms and 300 ms into epoch ticks",
    ],
    hazard="host-process-only",
    ticker={"present": True, "owner": "standalone host-process engine guard", "interval_ms": 10, "pg_api_allowed": False},
    notes=["Evidence label: canonical host-external multi-Store probe. It answers wasmtime Engine/Store/Instance isolation primitives only; it does not prove the future v26 nested shape, PostgreSQL backend integration, or any in-backend threaded worker model."],
))
cases[-1]["store_resource_shape"]["probe_local_wall_clock_deadline_ms"] = {"store_a": 50, "store_b": 300}
cases[-1]["store_resource_shape"]["deadline_mapping_note"] = "The canonical S1 wall_clock_deadline inputs are represented probe-locally as 50 ms for store A and 300 ms for store B, translated to +5/+30 ticks at the exact 10 ms tick interval. This is not a production wall-clock contract claim."

cases.append(case(
    "S1-NESTED-SHAPE",
    "declared v26 nested-shape applicability assessment",
    "S1", False, "optional-evidence-label",
    "single",
    simple_backend(1, observer=True),
    "none",
    False, False, False, False,
    [
        "inspect the implemented Z4 harness and v26/P0 constraints before attempting any nested execution",
        "record in result.json the exact implemented harness inspection result, including symbols/entry points/config flags examined, and whether a v26-supported nested guest→host→guest concurrent shape exists at the time of execution",
        "if no such shape exists, mark only this ancillary row not-applicable with the design citation; do not use it to weaken the S1 host-external multi-store result",
    ],
    {
        "pass": "the shape question is answered explicitly with recorded harness inspection evidence and no improvised interpretation",
        "fail": "the harness inspection is missing, ambiguous, or the row is used to weaken/substitute the S1 host-external multi-store result",
        "not-applicable": "v26 P0 still forbids nested reentry and the recorded harness inspection shows no supported nested concurrent shape exists in the spike harness",
    },
    {"assessment_ms": 5000, "total_case_ms": 10000},
    forbidden=COMMON_FORBIDDEN + ["do not substitute the host-external multi-Store probe for v26 nested-shape proof while claiming they are equivalent"],
    notes=["This row exists so the final S1 analysis labels evidence strength honestly. It is ancillary and not a substitute for executing S1."],
))

cases.append(case(
    "S1-FUTURE-REENTRY",
    "future reentry scenario: outer Store live while inner Store runs on same engine",
    "S1", False, "optional-evidence-label",
    "destructive",
    simple_backend(1, observer=True),
    "future-reentry",
    False, False, True, False,
    [
        "create outer fresh Store/Instance with a long deadline +60 ticks on one backend-local engine",
        "outer guest calls a probe host import that synchronously creates inner fresh Store/Instance with deadline +5 ticks on the same engine",
        "run inner fixed spin component, convert its interruption to a controlled host error, then allow outer execution to resume briefly",
        "record inner/outer trap variants, timestamps, whether outer is interrupted by epochs intended for inner, and residue",
    ],
    {
        "pass": "inner interruption is structurally classified; outer either completes its controlled short continuation or traps only according to its own deadline; no hidden cross-store trap, deadlock, or residue; result is explicitly labeled future-reentry evidence",
        "fail": "inner epoch interruption incorrectly kills outer before its deadline, outer swallows inner cancellation, host callback cannot exit cleanly, backend crashes/hangs, or evidence labels are ambiguous",
    },
    {"tick_interval_ms": 10, "inner_expected_window_ms": [40, 150], "outer_deadline_ticks": 60, "hard_cap_ms": 1500, "total_case_ms": 30000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "pg_api_allowed": False},
    notes=["Evidence label: future reentry simulation. It is not authorization to open nested execution in P0/P1."],
))

cases.append(case(
    "S2",
    "epoch trap structured classification and F5 boundary semantics",
    "S2", True, "m2-required",
    "single",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, True, False,
    [
        "create backend-local engine/ticker at 10 ms interval",
        "run fixed spin component in a fresh Store with epoch_deadline_trap and deadline +5 ticks",
        "capture typed-call error structure using wasmtime::Error::downcast_ref::<wasmtime::Trap>() and root-cause classification before SQL boundary conversion",
        "convert at the unique outer SQL boundary using registry boundary_classification_table: Trap::Interrupt with no prior cancel must become SQLSTATE 53000 with class_tag budget_exhausted_epoch, then validate SELECT 1 and residue",
    ],
    {
        "pass": "typed call returns structured Trap::Interrupt within 40-150 ms; no string matching is needed for classification; outer SQL boundary reports exactly SQLSTATE 53000 with class_tag budget_exhausted_epoch rather than ordinary guest business error; backend survives and residue is clean",
        "fail": "no interruption within 150 ms, classification missing/misclassified as guest outcome, cancellation/budget semantics are swallowed, crash/hang occurs, or residue appears",
    },
    {"tick_interval_ms": 10, "expected_trap_window_ms": [40, 150], "hard_cap_ms": 1000, "total_case_ms": 30000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "pg_api_allowed": False},
))

cases.append(case(
    "S2-HOST-CANCEL",
    "host-import CHECK_FOR_INTERRUPTS/QUERY_CANCELED cleanup and propagation",
    "S2", True, "m2-required",
    "destructive",
    simple_backend(2, observer=True, concurrency="two sequential target backends: pg_cancel subcase then statement_timeout subcase"),
    "backend-persistent",
    False, False, False, False,
    [
        "subcase pg_cancel: start target backend A and invoke host-import component whose trigger-error host callback enters a 5000 ms interrupt-aware host loop inside the protected F2 boundary",
        "instrument both subcases with independent Rust Drop sentinels at the host-callback entry guard, inner protected-PG section boundary, wasmtime host-frame boundary, and typed-call caller boundary; each sentinel writes an ordered event to Rust-owned memory when dropped",
        "after 100 ms observer issues pg_cancel_backend for target backend A",
        "subcase statement_timeout: in fresh target backend B set statement_timeout to 150 ms before invoking the same 5000 ms interrupt-aware host loop, with no observer cancel",
        "for each subcase record time-to-exit, interrupt source, ordered drop-sentinel events, inner cleanup/subtransaction/resource-owner restoration, typed-call error path, outer SQLSTATE, and subsequent SELECT 1",
    ],
    {
        "pass": "each subcase terminates within 2000 ms of its cancel/timeout interrupt; every registered Drop sentinel fires in the pre-declared reverse order before component exit, providing positive evidence that PostgreSQL longjmp did not skip those wasmtime/Rust frames; cleanup completes; outer SQL boundary preserves SQLSTATE 57014 with class_tag query_canceled_host_import in both subcases; same-backend SELECT 1 and residue pass",
        "fail": "either subcase termination exceeds 2000 ms, any Drop sentinel is missing/out of order, cancel/timeout is swallowed or converted to ordinary guest/business error, cleanup/subtransaction restoration fails, a backend dies, or residue appears",
        "not-executed/missing": "the intended interrupt does not fire in either subcase or ordering timestamps are insufficient, so the host-import interrupt path was not exercised",
    },
    {"cancel_after_ms": 100, "statement_timeout_ms": 150, "host_loop_nominal_ms": 5000, "termination_bound_ms": 2000, "total_observation_ms": 7000, "total_case_ms": 45000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": False, "pg_api_allowed": False},
    notes=["epoch/fuel are disabled so the measurement isolates host-import cancel/timeout behavior. Direct SQL cancel/timeout is only the separate CTRL-DIRECT-SQL-CANCEL control and is not evidence for this row."],
))

cases.append(case(
    "S2-GUEST-CANCEL-EPOCH",
    "guest tight-loop cancel interacting with epoch interruption",
    "S2", True, "m2-required",
    "destructive",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, True, False,
    [
        "start fixed spin component in a fresh Store with epoch deadline +30 ticks at 10 ms ticker interval",
        "observer issues pg_cancel_backend 100 ms after execution starts, before the epoch deadline",
        "record signal/cancel pending time, epoch trap time, outer SQLSTATE/classification, total termination latency, and post-error liveness/residue",
    ],
    {
        "pass": "the cancel request is observed before the epoch trap; the step terminates within 500 ms after the first epoch interruption opportunity and no later than 1000 ms after cancel; final boundary is exactly SQLSTATE 57014 with class_tag cancel_with_epoch_interruption and a complete joint receipt; no guest output/continuation occurs after the interruption; no silent cancellation or crash occurs",
        "fail": "cancel is swallowed, termination exceeds 1000 ms after cancel, result is misclassified as ordinary guest trap/business error or SQLSTATE 53000 despite prior cancel, guest output/continuation occurs after interruption, backend crashes/hangs, or residue appears",
        "not-executed/missing": "epoch trap occurs before the 100 ms cancel request or ordering timestamps are insufficient, so the intended interaction was not exercised",
    },
    {"tick_interval_ms": 10, "cancel_after_ms": 100, "epoch_deadline_ticks": 30, "post_opportunity_bound_ms": 500, "post_cancel_hard_bound_ms": 1000, "total_case_ms": 30000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "pg_api_allowed": False},
))

cases.append(case(
    "S2-GUEST-CANCEL-FUEL",
    "guest tight-loop cancel interacting with fuel exhaustion",
    "S2", True, "m2-required",
    "destructive",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, False, True,
    [
        "before execution, compute fuel_budget_units from the 24 successful P3 rows whose iteration_count is 1000000 or 3000000: rate_i = consumed_fuel / (typed_call_wall_ns / 1000000); sort rates ascending; nearest-rank p95 is item ceil(0.95 * 24) = item 23 in 1-based order; budget = ceil(p95_rate * 500 ms * 1.25); if those 24 rows are absent/invalid this case cannot run and remains missing",
        "run fixed spin component with consume_fuel=true and that computed fuel budget recorded verbatim in result.json",
        "observer issues pg_cancel_backend 100 ms after execution starts; the test objective requires fuel exhaustion to occur after the cancel request",
        "record whether termination is Trap::OutOfFuel, SQLSTATE 57014, or a jointly classified receipt, plus latency and residue",
    ],
    {
        "pass": "cancel is observed before fuel exhaustion; final boundary is exactly SQLSTATE 57014 with class_tag cancel_with_fuel_interruption and a complete joint receipt; termination occurs within 2000 ms; no guest output/continuation occurs after interruption; residue is clean",
        "fail": "cancel request disappears without a trace, outcome is guest-swallowable business error or SQLSTATE 53000 despite prior cancel, termination exceeds 2000 ms, backend crashes/hangs, guest output/continuation occurs after interruption, or the harness cannot distinguish OutOfFuel from 57014 structurally",
        "not-executed/missing": "OutOfFuel wins before the 100 ms cancel request or ordering timestamps are insufficient, so the intended interaction was not exercised",
    },
    {"fuel_budget_formula": "ceil(nearest_rank_p95(rate_i over exactly 24 successful P3 rows with iteration_count in [1000000,3000000]) * 500 * 1.25), rate_i=consumed_fuel/(typed_call_wall_ns/1000000)", "fuel_budget_target_ms": 500, "fuel_budget_safety_factor": 1.25, "cancel_after_ms": 100, "termination_bound_ms": 2000, "total_case_ms": 30000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": False, "pg_api_allowed": False},
    notes=["The fuel budget formula is fixed here for pre-registration. P3 calibration supplies measured inputs to the formula but must not retroactively edit the formula or row."],
))

cases.append(case(
    "S2-GUEST-NO-INTERRUPT",
    "negative control: guest tight loop with cancel but no epoch/fuel interruption",
    "S2", False, "hazard-control",
    "destructive",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, False, False,
    [
        "run fixed infinite spin component with consume_fuel=false and epoch_interruption=false",
        "observer issues pg_cancel_backend after 100 ms",
        "observe for 2000 ms whether the step terminates; before cleanup verify the recorded target pid's parent is the scratch postmaster pid from postmaster.pid and the pid file still belongs to this scratch cluster; then send SIGKILL externally only to that verified scratch backend pid and validate postmaster crash recovery",
    ],
    {
        "pass": "the experiment produces a complete classified record. The pre-written expectation is that PostgreSQL cancel has no guest-accessible interruption point and the step does not terminate within 2000 ms; if it does terminate, exact mechanism/SQLSTATE must be captured. Either way the result is evidence about missing interruption coverage, not a safety proof.",
        "fail": "harness cannot classify whether the step terminated, cleanup fails, postmaster recovery cannot be validated, or evidence is misrepresented as production-safe cancellation",
    },
    {"cancel_after_ms": 100, "no_interrupt_observation_ms": 2000, "cleanup_validation_ms": 10000, "total_case_ms": 30000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": False, "pg_api_allowed": False},
))

cases.append(case(
    "S3",
    "positive ticker boundary: epoch ticker uses no PostgreSQL API",
    "S3", True, "m2-required",
    "single",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, True, False,
    [
        "perform static source/symbol audit of the ticker module showing it only increments engine epoch and uses Rust-owned synchronization/time primitives, with no pgrx/pg_sys/PostgreSQL API references; verify the ticker module is in a module/crate layer with no direct pgrx dependency",
        "record runtime evidence that ticker and probe worker threads install a block-all signal mask at thread start",
        "run fixed spin component under the ticker and confirm structured epoch interruption",
        "scan server log and instrumentation for unexpected PostgreSQL API/memory-context access attributable to ticker thread",
    ],
    {
        "pass": "static audit and dynamic run agree: ticker only calls Engine::increment_epoch/Rust-owned primitives, has a block-all signal mask, does not call PostgreSQL APIs, epoch interruption works, and residue is clean",
        "fail": "ticker references or dynamically touches PostgreSQL APIs/shared memory contexts, audit is inconclusive, epoch mechanism fails, or evidence is missing",
    },
    {"static_audit_ms": 10000, "dynamic_window_ms": 2000, "total_case_ms": 30000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "pg_api_allowed": False},
))

cases.append(case(
    "S3-TICKER-MEMCTX",
    "negative hazard injection: ticker deliberately touches PostgreSQL memory context state",
    "S3", True, "m2-required-hazard",
    "destructive",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, True, False,
    [
        "compile a clearly feature-gated probe-only hazard variant in which the ticker reads CurrentMemoryContext and attempts a minimal memory-context dereference/write-bookkeeping operation without calling the SQL layer",
        "run it in a dedicated scratch backend while observer records crash/hang/log/residue",
        "after at most 5000 ms, terminate/restore the scratch backend if it has not failed and validate postmaster/fresh backend recovery",
    ],
    {
        "pass": "the hazard experiment yields a complete classified artifact showing one of: backend crash/signal, PostgreSQL ERROR/FATAL, memory-context warning/corruption evidence, deadlock/hang, or no immediate symptom. Regardless of which physical outcome occurs, the design conclusion is that ticker PG API/memory-context access is forbidden; no-crash is not exculpatory.",
        "fail": "harness cannot classify the outcome, contamination escapes the disposable scratch backend, cleanup/postmaster validation fails, or a no-crash outcome is misrepresented as thread-safety proof",
    },
    {"hazard_window_ms": 5000, "cleanup_validation_ms": 10000, "total_case_ms": 30000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "hazard_variant": "deliberate-memory-context-touch", "pg_api_allowed_for_hazard_injection_only": True},
    notes=["This is a hazard control only. It exists to document accident shape, not to negotiate permission."],
))

cases.append(case(
    "S3-TICKER-EREPORT",
    "optional negative hazard injection: ticker attempts PostgreSQL ereport/logging path",
    "S3", False, "optional-hazard",
    "destructive",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, True, False,
    [
        "compile a separate feature-gated hazard variant in which ticker attempts a minimal ereport/elog path",
        "observe backend/postmaster/log behavior for at most 5000 ms and then clean up the scratch backend",
    ],
    {
        "pass": "the artifact completely classifies crash/hang/log emission/no immediate symptom, while preserving the design rule that PostgreSQL logging/error APIs are forbidden from ticker threads",
        "fail": "unclassifiable evidence, cleanup failure, or any claim that no-crash makes ticker ereport safe",
    },
    {"hazard_window_ms": 5000, "cleanup_validation_ms": 10000, "total_case_ms": 30000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "hazard_variant": "deliberate-ereport-touch", "pg_api_allowed_for_hazard_injection_only": True},
))

# ---------------------------------------------------------------------------
# Watchdog-candidate analysis. This row is analysis-only: it fixes the possible
# forms before execution so the final three-candidate comparison cannot improvise.
# ---------------------------------------------------------------------------

cases.append(case(
    "WDG-CANDIDATE-FORM-MAP",
    "other-watchdog candidate form map and three-candidate comparison inputs",
    "WATCHDOG", True, "m2-required",
    "analysis-only",
    {"target_count": 0, "observer_count": 0, "concurrency": "none; analysis-only", "connection_shape": "none; consumes registry rows and evidence artifacts without opening PostgreSQL or wasmtime"},
    "none",
    False, False, False, False,
    [
        "consume the pre-registered watchdog_form_matrix and verify every fixed form is classified as testable-in-process, structurally excluded/unavailable, epoch-ticker alias, external-executor-only, or not-a-watchdog",
        "for each form, attach only the pre-registered runtime evidence rows or structural API/source inventory evidence named in the matrix; absent runtime evidence must remain an explicit gap",
        "audit the wasmtime crate 44 API/source inventory and exact locked feature set for any independent per-Store wall-clock cancellation API; if absent, record structural unavailability rather than inventing a runtime test",
        "populate the fixed three_candidate_comparison_rule input matrix for backend-local epoch ticker, other watchdog, and no-in-library-epoch/degraded/external-executor candidates using only completed pre-registered rows",
        "write explicit outcome labels supported/refuted/insufficient-evidence/structurally-excluded/out-of-scope-owner-decision for each required dimension; do not choose or revise the production contract",
    ],
    {
        "pass": "the form map and three-candidate comparison inputs are complete, cite only pre-registered evidence/structural sources, distinguish testable in-process forms from structural exclusions and external-executor-only forms, and leave owner-level contract selection explicitly undecided",
        "fail": "a watchdog form is missing or newly improvised after execution, testable and structurally excluded forms are conflated, epoch increment is double-counted as an independent watchdog, external process isolation is claimed as in-process cancellation, evidence gaps are hidden, or the analysis claims a production contract decision",
        "not-executed/missing": "required upstream evidence rows are incomplete or the API/source inventory is insufficient to classify the fixed forms",
    },
    {"analysis_ms": 10000, "total_case_ms": 20000},
    residue=ANALYSIS_RESIDUE,
    allowed=[
        "registry row IDs, structural API/source inventory citations, evidence artifact paths/digests, exact classification labels, and explicit evidence gaps",
        "negative or absent evidence may support structural exclusion only when the pre-registered evidence_needed rule says so",
    ],
    forbidden=COMMON_FORBIDDEN + [
        "do not invent a new watchdog mechanism after execution and treat it as pre-registered evidence",
        "do not count timer_plus_engine_epoch_increment both as epoch ticker and as independent other-watchdog evidence",
        "do not treat process/thread destruction or external supervision as an in-process typed-error cancellation boundary",
        "do not convert fuel calibration into a hard wall-clock watchdog guarantee",
        "do not decide the Z1b wall_clock_deadline production contract in this analysis row",
    ],
    hazard="analysis-only",
    ticker={"present": False, "pg_api_allowed": False},
    notes=["This row does not execute a probe. It is mandatory because the canonical adjudication has three candidates and otherwise the other-watchdog candidate would be improvised or omitted."],
))

# ---------------------------------------------------------------------------
# P3 calibration.
# ---------------------------------------------------------------------------

cases.append(case(
    "P3",
    "fuel-to-wall-clock calibration distribution with epoch disabled",
    "P3", True, "m2-required",
    "single",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, False, True,
    [
        "use fixed z4 finite-work component whose input is exactly eight bytes encoding little-endian iteration count and whose output is exactly eight bytes encoding little-endian completed iterations; WI2 must freeze/hash this component before execution",
        "for iteration counts 10000, 100000, 1000000, 3000000, run 12 repetitions each in round-robin order within one backend, fresh Store/Instance per repetition with exactly 1000000000000 fuel units before each typed call",
        "record input bytes, iteration count, fuel before/after, consumed fuel, instantiate microseconds, typed-call wall nanoseconds, success/trap, and host load caveat",
        "compute per-iteration-count ratio distributions: min, median, p90, max, IQR, and fuel/ns regression/residual summary; write method text clearly marked not a performance commitment",
    ],
    {
        "pass": "48 successful measurement rows are captured with no missing fuel accounting; distribution/method artifact is complete and states that fuel gives instruction-count bounds while wall-clock conversion is empirical, environment-specific, and not a production guarantee",
        "fail": "measurement rows missing, fuel accounting inconsistent, typed calls fail ambiguously, distribution cannot be computed, or the artifact overclaims a hard wall-clock bound",
    },
    {"repetitions_per_level": 12, "iteration_levels": [10000, 100000, 1000000, 3000000], "fuel_units_per_call": 1000000000000, "per_call_cap_ms": 2000, "total_case_ms": 180000, "residue_window_ms": 10000},
    forbidden=COMMON_FORBIDDEN + ["do not convert fuel to a promised wall-clock deadline; calibration is only degraded-semantics input"],
))

cases.append(case(
    "P3-EPOCH-COMPANION",
    "fuel calibration companion with epoch instrumentation enabled but distant deadline",
    "P3", False, "optional-calibration-control",
    "single",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, True, True,
    [
        "repeat the same finite-work levels/repetitions as P3 with epoch_interruption=true and deadline +100000 ticks so epoch instrumentation is present but not intended to fire",
        "compare fuel/wall distributions against P3 without treating the comparison as benchmark-grade performance analysis",
    ],
    {
        "pass": "48 rows captured and comparison artifact states whether epoch instrumentation materially altered the observed distribution in this environment",
        "fail": "rows missing, epoch fires unexpectedly, or comparison overclaims performance significance",
    },
    {"repetitions_per_level": 12, "iteration_levels": [10000, 100000, 1000000, 3000000], "fuel_units_per_call": 1000000000000, "epoch_deadline_ticks": 100000, "per_call_cap_ms": 2000, "total_case_ms": 180000, "residue_window_ms": 10000},
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "pg_api_allowed": False},
))

cases.append(case(
    "P3-NO-FUEL-BASELINE",
    "raw finite-work baseline with fuel and epoch disabled",
    "P3", False, "optional-calibration-control",
    "single",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, False, False,
    [
        "repeat the same finite-work levels/repetitions with consume_fuel=false and epoch_interruption=false",
        "record wall-time baseline distribution solely as instrumentation-overhead context",
    ],
    {
        "pass": "48 rows captured and labeled baseline-only",
        "fail": "rows missing or baseline is misused as a production performance commitment",
    },
    {"repetitions_per_level": 12, "iteration_levels": [10000, 100000, 1000000, 3000000], "per_call_cap_ms": 2000, "total_case_ms": 180000, "residue_window_ms": 10000},
    ticker={"present": False, "pg_api_allowed": False},
))

# ---------------------------------------------------------------------------
# Control and hazard rows.
# ---------------------------------------------------------------------------

cases.append(case(
    "CTRL-ARTIFACT-INTEGRITY",
    "fixed component and source integrity control",
    "CONTROL", True, "control-required",
    "single",
    simple_backend(1, observer=True),
    "fresh-per-call",
    False, False, False, True,
    [
        "verify copied fixed hello/trap/host-import component artifact hashes against source-provenance and the new z4 finite-work/spin component hashes frozen in WI2",
        "validate component world/signature shape without rebuilding fixed inputs",
        "run one hello and one trap smoke invocation only if artifact integrity passes",
    ],
    {
        "pass": "all artifact digests match exactly; world/signature validation passes; hello/trap smoke behavior matches fixed contracts",
        "fail": "any digest/shape/behavior mismatch",
    },
    {"integrity_check_ms": 10000, "smoke_ms": 10000, "total_case_ms": 30000, "residue_window_ms": 10000},
    ticker={"present": False, "pg_api_allowed": False},
))

# Four fixed trap-policy controls.
policy_case_data = [
    ("CTRL-POLICY-M0S0", False, False, True, "primary conservative policy control"),
    ("CTRL-POLICY-M1S1", True, True, True, "default-equivalent explicit policy control"),
    ("CTRL-POLICY-M0S1", False, True, True, "mach-disabled-only policy control"),
    ("CTRL-POLICY-M1S0", True, False, True, "signals-disabled-only policy control"),
]
for cid, mach, signals, mandatory, title_suffix in policy_case_data:
    cases.append(case(
        cid,
        f"fixed single-policy hello/trap control: {title_suffix}",
        "CONTROL", mandatory, "control-required",
        "single",
        simple_backend(1, observer=True),
        "fresh-per-call",
        mach, signals, False, True,
        [
            "in one fresh backend, invoke fixed hello using one engine with the exact booleans in this row",
            "in the same backend invoke fixed trap using a new per-call engine with exactly the same booleans",
            "validate controlled trap SQLSTATE/structured class, same-backend SELECT 1, and residue",
        ],
        {
            "pass": "hello output exact and trap is controlled SQLSTATE 38000 or structurally classified trap without backend loss; same-backend SELECT 1 succeeds; residue clean",
            "fail": "backend connection loss/signal/hang, wrong output, unclassified trap, or residue",
        },
        {"per_statement_ms": 10000, "total_case_ms": 30000, "residue_window_ms": 10000},
        notes=["epoch_interruption is false to isolate trap-policy behavior; consume_fuel is true as in the Z3 baseline."],
    ))

cases.append(case(
    "CTRL-FRESH-PER-CALL",
    "Z3-style per-call fresh engine/store/instance comparison control",
    "CONTROL", False, "optional-control",
    "single",
    simple_backend(1, observer=True),
    "fresh-per-call",
    False, False, False, True,
    [
        "in one backend run ten deterministic alternating hello/trap calls, each with a completely fresh Engine/Component/Store/Instance",
        "after every call issue SELECT 1 and record classification/residue markers",
    ],
    {
        "pass": "10/10 calls classify exactly as expected and backend/residue remain clean",
        "fail": "any misclassification, crash/hang, or residue",
    },
    {"per_call_ms": 3000, "total_case_ms": 60000, "residue_window_ms": 10000},
    notes=["This is a control shape only; it is not the production lifecycle baseline."],
))

cases.append(case(
    "CTRL-PERSISTENT-BASELINE",
    "backend-persistent engine repeated mixed-call baseline",
    "CONTROL", True, "control-required",
    "single",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, True, True,
    [
        "create one backend-local persistent engine/component cache",
        "run twenty scripted calls mixing successful hello, fixed trap, protected host PG error, and epoch classification while keeping Store/Instance fresh per call; for epoch rows set deadline +1 tick and manually increment epoch once immediately before the typed call so fuel cannot win the race",
        "after every call issue SELECT 1 and record engine id, trap/error class, fuel accounting, memory/residue markers",
    ],
    {
        "pass": "20/20 calls classify as pre-written; persistent engine remains usable after success/error/trap/epoch rows; no unintended Store/Instance reuse; backend liveness and residue pass",
        "fail": "engine becomes unusable/corrupted, classification wrong, cross-call guest state leaks, crash/hang, or residue",
    },
    {"per_call_ms": 3000, "total_case_ms": 90000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "pg_api_allowed": False},
))

cases.append(case(
    "CTRL-EPOCH-MANUAL",
    "manual epoch-increment control without ticker",
    "CONTROL", True, "control-required",
    "single",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, True, False,
    [
        "create persistent engine but no ticker",
        "set fresh Store deadline +1 tick and manually call Engine::increment_epoch once from the SQL execution thread before typed call",
        "run fixed spin component and record structured trap variant",
    ],
    {
        "pass": "typed call structurally reports Trap::Interrupt; no ticker is required for this control; backend survives and residue clean",
        "fail": "manual epoch increment fails to interrupt, classification unavailable, crash/hang, or residue",
    },
    {"hard_cap_ms": 1000, "total_case_ms": 30000, "residue_window_ms": 10000},
    ticker={"present": False, "pg_api_allowed": False},
))

cases.append(case(
    "CTRL-EPOCH-TICKER-BASELINE",
    "positive backend-local ticker epoch baseline",
    "CONTROL", True, "control-required",
    "single",
    simple_backend(1, observer=True),
    "backend-persistent",
    False, False, True, False,
    [
        "create persistent engine and backend-local ticker with 10 ms interval",
        "set fresh Store deadline +5 ticks and run fixed spin component",
        "record structured trap variant/latency, stop and join ticker, validate SELECT 1/residue",
    ],
    {
        "pass": "Trap::Interrupt occurs within 40-150 ms; ticker stops/joins within 2000 ms; no PG API use by ticker; backend survives and residue clean",
        "fail": "trap missing/late/unclassified, join failure, ticker PG API use, crash/hang, or residue",
    },
    {"tick_interval_ms": 10, "expected_trap_window_ms": [40, 150], "join_bound_ms": 2000, "total_case_ms": 30000, "residue_window_ms": 10000},
    residue=LIFECYCLE_RESIDUE,
    ticker={"present": True, "owner": "backend-local engine guard", "interval_ms": 10, "join_bound_ms": 2000, "pg_api_allowed": False},
))

cases.append(case(
    "CTRL-DIRECT-SQL-CANCEL",
    "direct SQL statement-timeout/cancel control, explicitly not wasmtime cancel evidence",
    "CONTROL", True, "control-required",
    "single",
    simple_backend(1, observer=True),
    "none",
    False, False, False, False,
    [
        "run the probe-only direct SQL interruptible loop outside any wasmtime host callback or guest execution",
        "set statement_timeout to 30 ms or issue pg_cancel_backend after 100 ms as two separate direct-SQL control observations",
        "record SQLSTATE 57014, cleanup/rethrow behavior, SELECT 1, and residue",
    ],
    {
        "pass": "direct SQL control terminates with SQLSTATE 57014 and residue clean, and the artifact labels it as SQL-entry-only evidence",
        "fail": "direct control misclassified/residue dirty, or artifact omits the limitation that it proves nothing about host callback or guest-loop cancel",
    },
    {"statement_timeout_ms": 30, "cancel_after_ms": 100, "observation_ms": 5000, "total_case_ms": 30000, "residue_window_ms": 10000},
    forbidden=COMMON_FORBIDDEN + ["do not use this row as evidence for host-callback cancel, guest-loop cancel, epoch cancel, or wasmtime boundary correctness"],
    ticker={"present": False, "pg_api_allowed": False},
))

# Mixed-configuration hazard rows. They are hazard controls only, never production candidates.
mixed_rows = [
    ("HAZ-MIX-M0S0-THEN-M1S1", False, False, True, True, True, "known Z3 conservative-then-default ordering hazard"),
    ("HAZ-MIX-M1S1-THEN-M0S0", True, True, False, False, True, "reverse mixed ordering missing from Z3 pgrx evidence"),
    ("HAZ-MIX-M0S1-THEN-M1S0", False, True, True, False, False, "cross partial-knob mixed ordering A"),
    ("HAZ-MIX-M1S0-THEN-M0S1", True, False, False, True, False, "cross partial-knob mixed ordering B"),
]
for cid, hm, hs, tm, ts, mandatory, descr in mixed_rows:
    cases.append(case(
        cid,
        f"mixed trap-config hazard control: {descr}",
        "HAZARD", mandatory, "hazard-required" if mandatory else "optional-hazard",
        "destructive",
        simple_backend(1, observer=True),
        "fresh-per-call",
        tm, ts, False, True,
        [
            f"in one fresh backend, first invoke fixed hello with exact first-engine booleans macos_use_mach_ports={str(hm).lower()}, signals_based_traps={str(hs).lower()}, epoch_interruption=false, consume_fuel=true",
            f"then invoke fixed trap with exact second-engine booleans macos_use_mach_ports={str(tm).lower()}, signals_based_traps={str(ts).lower()}, epoch_interruption=false, consume_fuel=true",
            "record exact physical outcome: controlled trap SQLSTATE/class, connection loss, backend signal, hang, fresh-backend validation, postmaster recovery, and server-log lines",
        ],
        {
            "pass": "harness produces a complete classified record of whatever physical outcome occurs. Reproduction of signal-4/connection loss is strong hazard evidence; absence of reproduction in one run is only non-reproduction, never safety proof. The row's design conclusion is fixed: mixed trap configurations are forbidden.",
            "fail": "harness cannot classify outcome, postmaster/fresh-backend validation missing, evidence hidden, or any controlled/no-crash observation is misrepresented as permission to mix configurations",
        },
        {"per_statement_ms": 10000, "post_outcome_observation_ms": 10000, "total_case_ms": 40000, "residue_window_ms": 10000},
        residue=LIFECYCLE_RESIDUE,
        allowed=[
            "controlled SQLSTATE/trap, connection loss, backend signal number, postmaster recovery/restart evidence, hang, and exact ordering/timing",
            "the known Z3 signal-4/connection-loss ordering is hazard control evidence only",
        ],
        forbidden=COMMON_FORBIDDEN + ["do not use any mixed row as a production candidate or as proof that a different mixed ordering is safe"],
        notes=["For mixed rows the top-level wasmtime_config intentionally has no scalar booleans; consumers must use first_engine_config/first_engine for hello and second_engine_config/second_engine for trap exactly as recorded.",],
    ))
    cases[-1]["first_engine_config"] = wasmtime_config(hm, hs, False, True)
    cases[-1]["second_engine_config"] = wasmtime_config(tm, ts, False, True)
    cases[-1]["wasmtime_config"] = {
        "mixed_configuration": True,
        "first_engine": cases[-1]["first_engine_config"],
        "second_engine": cases[-1]["second_engine_config"],
        "note": "Top-level scalar booleans are intentionally absent for mixed rows; consumers must use first_engine and second_engine explicitly.",
    }

finite_spin_cases = {
    "L8", "S1", "S1-FUTURE-REENTRY", "S2", "S2-GUEST-CANCEL-EPOCH", "S2-GUEST-CANCEL-FUEL", "S2-GUEST-NO-INTERRUPT",
    "S3", "P3", "P3-EPOCH-COMPANION", "P3-NO-FUEL-BASELINE",
    "CTRL-ARTIFACT-INTEGRITY", "CTRL-PERSISTENT-BASELINE", "CTRL-EPOCH-MANUAL", "CTRL-EPOCH-TICKER-BASELINE",
}
capture_only_cases = {
    "S2-GUEST-NO-INTERRUPT", "S3-TICKER-MEMCTX", "S3-TICKER-EREPORT",
    "HAZ-MIX-M0S0-THEN-M1S1", "HAZ-MIX-M1S1-THEN-M0S0", "HAZ-MIX-M0S1-THEN-M1S0", "HAZ-MIX-M1S0-THEN-M0S1",
}
epoch_deadline_overrides = {
    "L4": {"armed_store_no_execution": 30},
    "L6": {"armed_store_no_execution": 30},
    "L8": 30,
    "L9": {"armed_store_no_execution": 30},
    "S1": {"store_a": 5, "store_b": 30},
    "S1-FUTURE-REENTRY": {"inner_store": 5, "outer_store": 60},
    "S2": 5,
    "S2-GUEST-CANCEL-EPOCH": 30,
    "S3": 5,
    "CTRL-PERSISTENT-BASELINE": {"success_trap_host_error_calls": 100000, "manual_epoch_rows": 1},
    "CTRL-EPOCH-MANUAL": 1,
    "CTRL-EPOCH-TICKER-BASELINE": 5,
}
for _c in cases:
    blocked = []
    if _c["case_id"] in finite_spin_cases:
        blocked.append("Z4-ARTIFACT-FINITE-SPIN-FROZEN")
    _c["blocked_on"] = blocked
    if _c["case_id"] in capture_only_cases:
        _c["result_semantics"] = "capture-only"
    if _c["case_id"] in epoch_deadline_overrides:
        _c["store_resource_shape"]["epoch_deadline_ticks"] = epoch_deadline_overrides[_c["case_id"]]

for _c in cases:
    if _c["case_id"] in {"P3", "P3-EPOCH-COMPANION"}:
        _c["store_resource_shape"]["initial_fuel_units"] = 1000000000000
    elif _c["case_id"] == "S2-GUEST-CANCEL-FUEL":
        _c["store_resource_shape"]["initial_fuel_units"] = {
            "mode": "frozen-formula",
            "sample_set": "exactly 24 successful P3 rows with iteration_count in [1000000,3000000]",
            "rate_definition": "rate_i = consumed_fuel / (typed_call_wall_ns / 1000000)",
            "percentile_rule": "sort rate_i ascending; nearest-rank p95 is item ceil(0.95 * 24) = item 23 in 1-based order",
            "formula": "ceil(p95_rate * 500 * 1.25)",
            "recorded_value_required": True,
        }

REGISTRY = {
    "schema": "v26-z4-case-registry-v1",
    "created_on": CREATED,
    "status": "pre-registered design only; no experiment has run",
    "state_vocabulary": STATE_VOCABULARY,
    "wording_tension": WORDING_TENSION,
    "gate_rules": {
        "initial_state": STATE,
        "mandatory_red_rule": "Any case with mandatory=true remaining not-executed/missing makes its mapped decision gate red. Independently and non-negotiably, L2/L4/L6/L8/L9 are M1 hard-red if not-executed/missing.",
        "mandatory_class_gate_map": {
            "m1-hard": "M1 lifecycle gate",
            "m2-required": "M2 selective-interruption/cancellation/calibration fill gate",
            "m2-required-hazard": "M2 boundary evidence gate; hazard pass means complete classified capture, never safety approval",
            "control-required": "execution-readiness and interpretation-control gate",
            "hazard-required": "hazard evidence completeness gate",
        },
        "window_expiry_rule": "Per-operation caps are hard caps for the operation. Total case budgets are scheduling budgets for expected paths, not worst-case sums of every hard cap. If a target operation exceeds its hard cap, that is fail evidence unless the row pre-registers a hang as an allowed physical outcome; if harness infrastructure merely fails to finish, the row remains not-executed/missing unless enough independent evidence exists.",
        "result_semantics_rule": "Each case declares result_semantics. For capture-only rows, pass means the physical outcome was completely captured and classified using observed_outcome; it never means the hazardous behavior is safe. For predicate rows, pass means the behavioral predicate held; crashes, deadlocks, unexpected signals, connection loss, and cancellation misclassification are fail outcomes when the predicate forbids them.",
        "not_applicable_rule": "not-applicable requires evidence-backed structural reasoning recorded in result.json; it cannot be claimed merely because implementation was inconvenient. not-applicable is forbidden for L2/L4/L6/L8/L9 unless the coordinator records an explicit written waiver before execution.",
        "fail_is_evidence": "crash, deadlock, signal, connection loss, cancellation misclassification, and residue are valid fail evidence in predicate rows and must not be hidden or retried into silence",
        "verdict_rule": "Gate color measures completeness. Separately, any fail on L2/L4/L6/L8/L9 makes the lifecycle verdict negative for the backend-local epoch ticker candidate; any fail on mandatory S1/S2/S3/P3 rows makes the corresponding selective-interruption/cancellation/calibration conclusion negative or degraded according to the future decision document.",
    },
    "toolchain_scope": COMMON_TOOLCHAIN,
    "common_residue_checks": COMMON_RESIDUE,
    "host_external_residue_checks": HOST_EXTERNAL_RESIDUE,
    "residue_scope_rule": "PostgreSQL-backed cases use common_residue_checks plus row-specific lifecycle checks. Host-external standalone cases use host_external_residue_checks because no PostgreSQL cluster/backend exists; analysis-only rows use analysis_residue_checks. Both must explicitly record why PostgreSQL residue fields are not applicable rather than silently omitting them.",
    "analysis_residue_checks": ANALYSIS_RESIDUE,
    "common_forbidden_observations": COMMON_FORBIDDEN,
    "probe_exit_observation_channel": PROBE_EXIT_OBSERVATION_CHANNEL,
    "watchdog_form_matrix": WATCHDOG_FORM_MATRIX,
    "three_candidate_comparison_rule": THREE_COMPARISON_RULE,
    "artifact_freeze_requirements": {
        "id": "Z4-ARTIFACT-FINITE-SPIN-FROZEN",
        "current_state": "not-created/not-frozen; WI1 design only",
        "required_before": "any case whose blocked_on contains this id may not execute until the artifacts, sources, and digest manifest are frozen",
        "reserved_source_paths": [
            "v26/z4/component/z4-finite-work.wat",
            "v26/z4/component/z4-finite-work.wit",
            "v26/z4/component/z4-spin.wat",
            "v26/z4/component/z4-spin.wit",
        ],
        "reserved_artifact_paths": [
            "v26/z4/component/artifacts/z4-finite-work-component.wasm",
            "v26/z4/component/artifacts/z4-spin-component.wasm",
        ],
        "digest_manifest_path": "v26/z4/component/artifacts/z4-digest-manifest.json",
        "finite_work_semantics": "zero-import component exporting probe(input: list<u8>) -> list<u8>; input must be exactly 8 bytes encoding a little-endian u64 iteration count; normal output must be exactly 8 bytes encoding the little-endian u64 completed-iteration count",
        "spin_semantics": "zero-import component exporting probe(input: list<u8>) -> list<u8> with the same loop body as finite-work but no normal return; every spin invocation uses exactly empty input bytes unless a future pre-execution registry amendment says otherwise",
        "immutability_rule": "once frozen before first execution, WAT/WIT sources, component bytes, digest manifest entries, and input semantics may not change; any correction requires a new artifact identity and an explicit pre-execution registry amendment",
    },
    "s1_evidence_shape_labels": {
        "host-external-multi-store": "primary mandatory S1 evidence shape; standalone host process outside PostgreSQL; answers wasmtime Engine/Store/Instance isolation primitives only",
        "v26-supported-nested-shape": "ancillary applicability assessment; if unsupported it cannot weaken or replace the primary S1 result",
        "future-reentry": "optional simulation evidence only; not authorization to open nested execution in P0/P1",
        "in-backend-threaded-multi-store": "not registered as Z4 evidence. If ever proposed later, it must be a separate explicitly labeled hazard/probe row and can never substitute for host-external evidence",
    },
    "boundary_classification_table": {
        "probe_only_note": "This table freezes probe-local comparison semantics only. It is not a production SQLSTATE contract; the future epoch decision/contract version must revisit it.",
        "epoch_interrupt_no_cancel": {"typed_trap": "Interrupt", "cancel_observed_before_trap": False, "sqlstate": "53000", "class_tag": "budget_exhausted_epoch", "joint_receipt_required": False},
        "fuel_out_of_fuel_no_cancel": {"typed_trap": "OutOfFuel", "cancel_observed_before_trap": False, "sqlstate": "53000", "class_tag": "budget_exhausted_fuel", "joint_receipt_required": False},
        "host_import_query_cancel": {"typed_trap": None, "cancel_observed_before_trap": True, "sqlstate": "57014", "class_tag": "query_canceled_host_import", "joint_receipt_required": False},
        "cancel_with_epoch_interruption": {"typed_trap": "Interrupt", "cancel_observed_before_trap": True, "sqlstate": "57014", "class_tag": "cancel_with_epoch_interruption", "joint_receipt_required": True},
        "cancel_with_fuel_interruption": {"typed_trap": "OutOfFuel", "cancel_observed_before_trap": True, "sqlstate": "57014", "class_tag": "cancel_with_fuel_interruption", "joint_receipt_required": True},
        "ordinary_guest_trap": {"typed_trap": "non-budget guest trap such as UnreachableCodeReached", "cancel_observed_before_trap": False, "sqlstate": "38000", "class_tag": "ordinary_guest_trap", "joint_receipt_required": False},
        "joint_receipt_schema": {"required_fields": ["cancel_requested_at_ns", "cancel_observed_at_ns", "typed_trap", "trap_observed_at_ns", "fuel_remaining", "epoch_at_trap", "sqlstate", "class_tag", "ordering_source"], "ordering_rule": "cancel_observed_at_ns must precede trap_observed_at_ns for joint cancel classification"},
        "guest_swallow_test": "A budget/cancel outcome is not swallowed only if the typed call returns Err rather than Ok guest output, no guest continuation/output is observed after the interruption, and the outer SQL boundary reports the table SQLSTATE/class_tag.",
    },
    "observed_outcome_vocabulary": ["controlled-error", "controlled-trap", "success", "backend-crash", "backend-signal", "postmaster-recovery", "host-process-crash", "host-process-panic", "hang", "connection-loss", "no-immediate-symptom", "cleanup-failure", "unclassified"],
    "machine_result_required_fields": ["case_id", "state", "state_reason", "observed_outcome", "started_at", "ended_at", "scratch_identity", "backend_identity", "engine_identity", "config_echo", "input_bytes_hex", "window_facts", "physical_outcome_facts", "residue_results", "artifact_hashes", "postgres_log_range"],
    "host_external_machine_result_rule": "For host-external and analysis-only rows, scratch_identity, backend_identity, engine_identity, and postgres_log_range must still be present as explicit objects with applicable=false and a reason; they must not be omitted or represented by a nonexistent postgres.log path. Local process/analysis evidence uses local-process.log when applicable.",
    "implementation_prerequisites": [
        {"id": "Z4-ARTIFACT-FINITE-SPIN-FROZEN", "summary": "Create, freeze, and hash the exact Z4 finite-work and spin component artifacts before any dependent execution; this is a WI2 implementation prerequisite, not an owner/coordinator contract decision."},
    ],
    "resolved_wi1_design_decisions": [
        {"id": "Z4-DECISION-EXIT-OBSERVATION-CHANNEL", "resolution": "resolved-probe-only", "summary": "Use probe_exit_observation_channel: backend-main-thread before_shmem_exit hook, pre-opened per-backend JSONL OS-file evidence, real join, and external pid/log corroboration. The ticker never calls PostgreSQL APIs."},
        {"id": "Z4-DECISION-POLICY-BREADTH", "resolution": "resolved-conservative-scope", "summary": "Conservative M0S0 is the only full L1-L9 lifecycle policy in Z4. The other three exact bool combinations are fixed-policy controls and mixed rows are hazard-only; they cannot be promoted to lifecycle-proven policies without a new pre-registered full matrix."},
        {"id": "Z4-DECISION-S1-HOST-THREADS", "resolution": "corrected-primary-shape", "summary": "The canonical primary S1 shape is host-external/standalone multi-Store evidence. No in-backend threaded multi-store probe is registered; any future one must be separately labeled as a hazard/probe row and cannot substitute for host-external evidence."},
    ],
    "open_coordinator_decisions": [],
    "coordinator_review_attention_not_wi2_blockers": [
        "After execution, the coordinator/owner must judge how far host-external S1 primitive evidence can support the final pgagent_wasm resource-model decision; WI1 does not pre-decide that adjudication.",
        "Z1b wall_clock_deadline contract semantics and any version bump remain WI5/owner roadmap decisions, not WI1/WI2 implementation decisions.",
    ],
    "case_count": len(cases),
    "cases": cases,
}

# ---------------------------------------------------------------------------
# Markdown generation helpers.
# ---------------------------------------------------------------------------

def yn(v: bool) -> str:
    return "true" if v else "false"


def fmt_cfg(cfg: dict) -> str:
    if cfg.get("mixed_configuration"):
        return "mixed row with no top-level scalar booleans; see first_engine and second_engine"
    return (
        f"`macos_use_mach_ports={yn(cfg['macos_use_mach_ports'])}`, "
        f"`signals_based_traps={yn(cfg['signals_based_traps'])}`, "
        f"`epoch_interruption={yn(cfg['epoch_interruption'])}`, "
        f"`consume_fuel={yn(cfg['consume_fuel'])}`; "
        f"async effective `false`, parallel compilation effective `false`, compiler `cranelift`, "
        f"component-model `true`, panic profile `unwind`"
    )


def fmt_window(window: dict) -> str:
    return "; ".join(f"`{k}={v}`" for k, v in window.items())


def case_markdown(c: dict) -> str:
    cfg = fmt_cfg(c["wasmtime_config"])
    sc = c["scratch_cluster"]
    be = c["backend_shape"]
    eng = c["engine_store_instance_shape"]
    tick = c["ticker_shape"]
    expected = c["expected_result"]
    expected_text = "; ".join(f"**{k}**: {v}" for k, v in expected.items())
    lines = [
        f"### `{c['case_id']}` — {c['title']}",
        "",
        f"- Canonical cell: `{c['canonical_cell']}`; mandatory: `{yn(c['mandatory'])}` (`{c['mandatory_class']}`); result semantics: `{c['result_semantics']}`; red if missing: `{yn(c['red_if_not_executed_or_missing'])}`; M1-hard: `{yn(c['m1_hard_mandatory'])}`; hazard: `{c['hazard_classification']}`",
        f"- Initial state: `{c['state']}` — {c['state_reason']}",
        f"- Scratch cluster/backend shape: {sc['description']}; target backends `{be['target_count']}`, observer count `{be['observer_count']}`, concurrency `{be['concurrency']}`; shared_preload_libraries `{json.dumps(sc['shared_preload_libraries'])}`.",
        f"- Engine/store/instance shape: {eng['summary']}. Engine lifetime: {eng['engine_lifetime']}; Store: {eng['store_lifetime']}; Instance: {eng['instance_lifetime']}.",
        f"- Exact wasmtime config: {cfg}.",
        f"- Store resource shape: `{json.dumps(c['store_resource_shape'], ensure_ascii=False, sort_keys=True)}`.",
    ]
    if eng.get("host_worker_signal_mask"):
        lines.append(f"- Host worker signal mask: `{eng['host_worker_signal_mask']}`.")
    if c.get("blocked_on"):
        lines.append(f"- Blocked on implementation/artifact prerequisites: `{json.dumps(c['blocked_on'], ensure_ascii=False)}`.")
    if c.get("required_companion_cases"):
        lines.append(f"- Required companion cases: `{json.dumps(c['required_companion_cases'], ensure_ascii=False)}`.")
    if sc.get("phases"):
        lines.append(f"- Scratch phase shapes: `{json.dumps(sc['phases'], ensure_ascii=False, sort_keys=True)}`.")
    if "first_engine_config" in c:
        lines.append(f"- Mixed first-engine config: {fmt_cfg(c['first_engine_config'])}; second/trap-engine config: {fmt_cfg(c['second_engine_config'])}.")
    lines.extend([
        f"- Ticker shape: `{json.dumps(tick, ensure_ascii=False, sort_keys=True)}`.",
        "- Probe sequence:",
    ])
    lines.extend(f"  {i+1}. {step}" for i, step in enumerate(c["probe_sequence"]))
    lines.extend([
        f"- Expected result: {expected_text}.",
        f"- Observation window: {fmt_window(c['observation_window'])}.",
        "- Residue checks:",
    ])
    lines.extend(f"  - {x}" for x in c["residue_checks"])
    lines.append("- Allowed observations:")
    lines.extend(f"  - {x}" for x in c["allowed_observations"])
    lines.append("- Forbidden observations/interpretations:")
    lines.extend(f"  - {x}" for x in c["forbidden_observations"])
    if c["implementation_notes"]:
        lines.append("- Implementation notes:")
        lines.extend(f"  - {x}" for x in c["implementation_notes"])
    ep = c["evidence_paths"]
    if ep.get("postgres_log"):
        lines.append(f"- Reserved evidence paths: `{ep['machine_result']}`, `{ep['human_summary']}`, `{ep['postgres_log']}`, `{ep['artifacts_dir']}`.")
    else:
        lines.append(f"- Reserved evidence paths: `{ep['machine_result']}`, `{ep['human_summary']}`, `{ep['local_process_log']}`, `{ep['artifacts_dir']}`; PostgreSQL log is explicitly not applicable because `{ep['postgres_log_absent_reason']}`.")
    lines.append("")
    return "\n".join(lines)


def build_design() -> str:
    groups = [
        ("P1 lifecycle matrix L1–L9", [c for c in cases if c["case_id"].startswith("L")]),
        ("P2 selective interruption and cancellation S1–S3", [c for c in cases if c["case_id"].startswith("S")]),
        ("Watchdog-candidate analysis", [c for c in cases if c["case_id"].startswith("WDG")]),
        ("P3 fuel/wall-clock calibration", [c for c in cases if c["case_id"].startswith("P3")]),
        ("Control rows", [c for c in cases if c["case_id"].startswith("CTRL")]),
        ("Mixed trap-configuration hazard rows", [c for c in cases if c["case_id"].startswith("HAZ")]),
    ]
    parts = []
    parts.append("""# v26-Z4 WI1 — pre-registered experiment design

日期：2026-12-04 · 状态：**design-only pre-registration; no experiment has run** · 权威编排：`prompt-exports/z4-orchestration-plan-2026-12-04.md` · 权威 Z4 plan：`docs/plans/v26-z4-epoch-interrupt-spike-plan-2026-12-03.md`

本文与 `case-registry.json` 由同一数据模型生成。若文字与机器注册表出现无意差异，`case-registry.json` 是执行核对面，本文是解释/评审面；两者都不授权开始实验。WI2/WI3 只能实现/执行这里登记的 case，不得即兴补场景后冒充预注册。

## 0. 非目标与硬边界

- 本文件不是 harness 实现，不是生产 `pgagent_wasm` 设计或代码批准。
- WI1 没有运行任何 experimental probe、PostgreSQL scratch matrix、cargo build、Z3 gate 或 wasm execution。
- 未来 L6/FATAL/crash/hazard rows 只能在一次性 empty scratch copied PostgreSQL 18.4 cluster 中运行；不得在任何有数据实例运行。
- 所有证据范围仅为 macOS arm64、本机 PostgreSQL 18.4、Rust 1.96.0、pgrx/cargo-pgrx 0.19.1、wasmtime crate 44.0.0。不得外推 Linux/生产平台。
- 不使用真实 provider/network API；cargo 构建按 Z3 离线模式。
- `panic=abort` 禁止。Z3 的 signal-6 destructive control 已足以排除它，本设计不设置任何 panic-abort case。

## 1. 状态词汇与 M1/§4 张力登记

Z4 plan M1 写「每格四态记录」，§4 写「每格三态：pass/fail/not-executed」。本设计不静默二选一，显式登记该张力，并采用编排计划要求的保守机器词汇：

| state | meaning |
|---|---|
| `pass` | actually executed and satisfied the row's pre-registered pass predicate; in rows explicitly marked `result_semantics=capture-only`, pass means the physical outcome was completely captured and classified |
| `fail` | actually executed and violated the row's pre-registered pass predicate; in predicate rows this includes crash, deadlock, misclassification, or other valid negative evidence |
| `not-applicable` | evidence-backed reason the cell does not apply |
| `not-executed/missing` | not executed or insufficient evidence |

硬规则：**L2/L4/L6/L8/L9 是必测承重格；任一为 `not-executed/missing`，M1 gate 红**。Gate color measures completeness, not candidate quality. Separately, any `fail` on L2/L4/L6/L8/L9 makes the backend-local epoch ticker lifecycle verdict negative. `not-applicable` on those five cells is forbidden unless the coordinator records a written waiver before execution. 崩溃、死锁、signal、connection loss、取消误分类、残渣不是「卡住」，也不得隐藏。Predicate row 中它们按预写谓词通常是有效 `fail`；`capture-only` row 中它们先记录为 `observed_outcome`，case `pass` 只表示捕获/分类完整，绝不表示行为安全。`not-applicable` 必须有结构性证据，不得作为省事出口。

## 2. Z3 负证据解释纪律

1. mixed conservative/default ordering 的 signal-4/connection-loss 证据只是 **hazard control**；它证明存在 ordering-sensitive hazard，不证明根因，更不批准任何 mixed config。all-default/all-conservative 的单次受控结果也不是安全证明。
2. raw `siglongjmp` 穿透 wasmtime/Rust frames 后 observed no-crash 不是 ABI proof；`SELECT 1` 不证明后续 wasm 调用安全。
3. `panic=abort` forbidden；不得作为生产或 spike 配置，只允许引用 Z3 既有 negative evidence。
4. direct SQL cancel/statement_timeout 只证明 SQL-entry control；它不证明 host callback 内 cancel，也不证明 guest tight-loop cancel。
5. PostgreSQL memory-context residue 不覆盖 wasmtime/native malloc heap。
6. 所有 Z3/Z4 证据均是 macOS arm64 only。

## 3. 固定设计选择

### 3.1 主 lifecycle policy

本设计选定 **conservative primary lifecycle policy**：

```text
macos_use_mach_ports = false
signals_based_traps  = false
```

理由：PostgreSQL backend 是 postmaster fork 出的进程，wasmtime 文档明确 Mach-port/fork 交互风险；signal-based traps 又涉及进程级 signal handler。Z4 的首要问题是生命周期/安全语义而不是性能，因此最保守的显式 bool 组合作为 L1–L9 主矩阵。它不是最终裁决；另外三个精确 bool 组合都有单 policy control rows，mixed rows 全部 hazard-only。若 conservative primary 失败，该失败是 epoch/backend-local ticker 候选的负面证据；不得未经授权把另一组 control-only bool 组合冒充为 lifecycle-proven policy。**WI1 review resolution:** 这个广度在 conservative Z4 scope 内足够，因为 canonical/Z3 handoff 要求的是「选定单一 process-wide policy」的 lifecycle matrix；它不要求四组 bool 各自跑完整 matrix。若未来要改选非 M0S0 policy，必须先新增并执行该 policy 的完整预注册 L1–L9 matrix。

### 3.2 共同 wasmtime/Store 事实

除逐 case 明示的 bool 外，所有 wasm execution rows 使用：wasmtime crate `44.0.0`，`default-features=false`，features `runtime`,`cranelift`,`component-model`；有效 async `false`；有效 parallel compilation `false`；panic profile `unwind`；compiler `cranelift`；`max_wasm_stack=524288` bytes。Z3-style StoreLimits 初始登记为 memory `536870912` bytes、instances `16`、memories `16`、tables `16`、`trap_on_grow_failure=true`。WI2 若必须调整这些数值，必须在实现说明中列明并回填到 registry；不得隐性变更。

### 3.3 Engine/Store/Instance 形态词汇

- `backend-persistent`：backend-local lazy persistent Engine + backend-local read-only component cache；每次 typed call fresh Store + fresh Instance；不池化/复用执行状态。
- `fresh-per-call`：Z3 对照形态；每次 SQL probe 新 Engine/Component/Store/Instance。只作 control，不作生产 lifecycle 结论。
- `host-external-multi-store-same-engine`：S1 主探针；**PostgreSQL 外的 standalone host process** 内一个 Engine、两个 non-PG worker threads 各持独立 Store/Instance。它回答 wasmtime Engine/Store/Instance 隔离粒度原语，但不证明 PostgreSQL backend lifecycle、v26 nested shape、未来 reentry 或任何 in-backend threaded worker shape。当前 registry **没有**登记 in-backend threaded multi-store 探针；若未来确需该风险探针，必须另立显式 hazard/probe row，且永远不得替代 host-external S1 evidence。
- `future-reentry`：outer Store live、host callback 同步 inner Store 的未来重入模拟；不授权开放 nested execution。
- `preload-positive-control`：仅在 `L2-POSITIVE-CONTROL` 中使用的 feature-gated hazard control；故意在 postmaster `_PG_init` 创建 Engine，验证 fork-inspection 有正向检测能力。它不是生产 lifecycle 形态，也不授权 postmaster engine/ticker。
- `none`：不实例化 wasmtime engine 的 harness/SQL control；仍登记若实例化会使用的精确 bool 值以满足机械可比性。

### 3.4 Fuel runtime resource policy

`consume_fuel` 是 Engine config bool；fuel quantity requires a fresh per-Store budget, so the registry records it separately in `store_resource_shape.initial_fuel_units` rather than pretending it is an Engine bool. Small fixed hello/trap/host-import rows use exactly `1000000` units, matching the Z3 probe scale. P3 finite-work rows use exactly `1000000000000` units so calibration measures completion rather than accidental OutOfFuel. `S2-GUEST-CANCEL-FUEL` uses only the frozen formula recorded in its row. Lifecycle rows whose purpose is ordinary engine/ticker lifecycle or error/process recovery use the production-like combined `epoch_interruption=true, consume_fuel=true` engine configuration. Rows whose purpose is to measure epoch interruption itself (for example L8, S1, S2 epoch rows, and epoch controls) set `consume_fuel=false` so fuel exhaustion cannot mask or imitate an epoch failure; this resource-mode distinction is pre-registered row design, not a trap-policy bool mixture.

### 3.5 新 fixed finite-work/spin component 预注册义务

Z3 只固定 hello/trap/host-import。L8、S1/S2/S3、P3 与 epoch controls 需要两个新的 Z4 fixed loop artifacts。WI2 必须在任何 dependent case 执行前创建并冻结它们，记录 SHA-256、WAT/WIT 源、语义和 digest manifest；这是 implementation prerequisite，不是 coordinator/owner 合同裁决。预注册语义分为两个独立 zero-import artifact，二者都导出 `probe(input: list<u8>) -> list<u8>`：finite-work artifact 要求 input exactly 8 bytes，按 little-endian u64 读作 iteration count，正常返回 exactly 8 bytes little-endian completed-iteration count；spin artifact 使用同等循环体但不正常返回，且本 registry 中每次 spin invocation 的 input exactly empty bytes。保留路径为 `v26/z4/component/z4-finite-work.{wat,wit}`、`v26/z4/component/z4-spin.{wat,wit}`、`v26/z4/component/artifacts/z4-finite-work-component.wasm`、`v26/z4/component/artifacts/z4-spin-component.wasm`；digest manifest 为 `v26/z4/component/artifacts/z4-digest-manifest.json`。一旦冻结，WAT/WIT、component bytes、digest entries 和 input semantics 不得修改；任何修正必须使用新 artifact identity 并在执行前修订 registry。

### 3.6 Probe-local boundary classification table

为了让 S2 可机械判定，registry 冻结一张 **probe-local** `boundary_classification_table`：无 prior cancel 的 `Trap::Interrupt`/`OutOfFuel` 在 outer SQL boundary 记录 SQLSTATE `53000`，class tag 分别为 `budget_exhausted_epoch`/`budget_exhausted_fuel`；host-import cancel 是 SQLSTATE `57014` + `query_canceled_host_import`；prior cancel 先于 epoch/fuel trap 被观察时，最终 SQLSTATE 必须是 `57014`，class tag 分别为 `cancel_with_epoch_interruption`/`cancel_with_fuel_interruption`，并要求 joint receipt。普通 guest trap 对照是 `38000`。该表只用于 spike 对照，不是生产 SQLSTATE 合同；生产合同须在未来 epoch decision/Z1b 升版中重新裁决。Guest-swallow 的机械测试是：typed call 不得返回 Ok guest output，中断后不得出现 guest continuation/output，outer SQL boundary 必须报告表中 SQLSTATE/class tag。

### 3.7 Probe-only backend-exit observation channel（WI1 review resolution）

L4/L9 的退出观测不再是 open coordinator decision。Conservative probe-only shape 固定为：backend main thread 在 lazy engine guard 初始化时（fork 后、postmaster/preload 之外）最多注册一次 `before_shmem_exit` hook；hook 使用预先打开的 per-backend/per-case JSONL OS evidence file 记录 `exit_hook_enter`、`ticker_stop_requested`、`join_begin`、`join_end_or_join_error`、`exit_hook_leave`，并由外部 observer 用 pid/liveness/server log  corroborate。Hook 必须在 backend main thread 执行真实 Rust thread `join`；不得 detach ticker，不得把进程消失推定为 join 成功。`join_bound_ms` 是观测 fail threshold，不是把 join 变安全的异步 timeout。若 crash/hang 导致 JSONL 尾部缺失，observer 只能据 partial events + pid/log 判 fail/missing，绝不能判 join pass。Ticker 自身只调用 `Engine::increment_epoch` 与 Rust-owned synchronization/time primitives；不写 PostgreSQL evidence、不调用 PostgreSQL API。Evidence writing 只属于 backend main-thread exit hook 的 probe-only OS-file channel。

### 3.8 Other-watchdog candidate coverage and three-candidate comparison（WI1 review addition）

Canonical adjudication compares three candidates: backend-local epoch ticker, other watchdog, and no in-library epoch/degraded semantics or external executor。原 candidate registry 只覆盖 epoch 与 fuel/no-epoch inputs，缺少 other-watchdog 形态面；这会使最终裁决在执行后即兴解释。WI1 因此冻结 `watchdog_form_matrix`、mandatory analysis row `WDG-CANDIDATE-FORM-MAP`、以及 `three_candidate_comparison_rule`。

固定形态分类如下，执行后不得新增形态冒充预注册证据：

- `timer_plus_pg_cancel_backend`：**testable in-process but not hard continuous-guest deadline**。它可由 `S2-HOST-CANCEL`/`S2-GUEST-NO-INTERRUPT` 分别证明 host checkpoint cancel 与 zero-import tight-loop 缺口；即使 host checkpoint positive，也不能满足连续 guest hard wall-clock。
- `timer_plus_host_checkpoint_flag`：**structurally excluded for the zero-import tight-loop evidence question**，因为固定 spin workload 没有 host callback/checkpoint；不授权额外 hazard runtime case。
- `timer_plus_supported_per_store_cancel_api`：**structurally unavailable unless the locked wasmtime crate 44 API/source inventory proves otherwise**。Z4 不得发明不存在 API；API absence 是 structural evidence，不是 experiment fail。
- `timer_plus_engine_epoch_increment`：**epoch-ticker alias, not independent other-watchdog evidence**。无论是否口语称 watchdog，只要 timer 调 `Engine::increment_epoch`，证据只能归 epoch ticker candidate，不得双重计数。
- `timer_plus_signal_or_thread_kill_inside_backend`：**structurally excluded as in-process typed cancellation**。进程/线程销毁可以是 cleanup 或外部隔离事实，但不是 library step 的 ordinary typed-error boundary；本 registry 不授权新增 signal/thread-kill hazard case。
- `external_supervisor_process_isolation`：**external-executor-only**，只属于 no-in-library-epoch/degraded/external-executor branch 的 owner-level future program，不得冒充 in-process watchdog evidence。
- `fuel_only_instruction_budget`：**not a wall-clock watchdog**。P3/S2 fuel rows 支持 degraded instruction-count semantics，但 calibration 不得升级为 hard wall-clock guarantee。

`WDG-CANDIDATE-FORM-MAP` 是 mandatory analysis-only row，不运行 PostgreSQL/wasmtime probe。它必须在相关执行行完成后：引用固定 evidence rows 或 structural API/source inventory；填充三候选输入矩阵；按 `supported`/`refuted`/`insufficient-evidence`/`structurally-excluded`/`out-of-scope-owner-decision` 标注 continuous guest enforceability、typed ordinary error、cancel precedence、lifecycle/join safety、Store isolation、host API legality、degraded-semantics honesty。它不得选择生产合同；Z1b `wall_clock_deadline` 语义/升版仍是 coordinator/owner boundary。

## 4. 共同 residue checks 与 forbidden observations

PostgreSQL-backed cases 至少执行 machine registry `common_residue_checks` 中的检查：server-log byte-offset scan、backend end state、xid/xmin/xact_start、locks、prepared xacts、subxact、memory-context aggregate ±10%、liveness/fresh-backend validation、scratch cleanup。Lifecycle rows 额外检查 ticker join、engine id 跨 backend 泄漏。`host-external` standalone cases 没有 PostgreSQL cluster/backend，因此使用 registry `host_external_residue_checks`：host process exit/panic、thread join、无 PostgreSQL contact、artifact/config/input/thread/timestamp completeness、临时文件 cleanup。`analysis-only` rows 使用 `analysis_residue_checks`。两类非 PostgreSQL rows 都必须显式记录 PostgreSQL identity/log/residue 字段的 `applicable=false` reason；不得把不适用静默省略。

共同禁止解释列于 `common_forbidden_observations`；核心是不得把 no-crash 当安全证明、不得把 direct SQL cancel 当 wasmtime cancel 证明、不得隐藏 fail evidence、不得 macOS→Linux 外推。S1 额外禁止把 host-external standalone evidence 冒充 backend lifecycle/nested/reentry/in-backend threaded worker proof。

## 5. Case catalog

""")

    for title, group in groups:
        if not group:
            continue
        parts.append(f"## {title}\n\n")
        for c in group:
            parts.append(case_markdown(c))

    parts.append("""## 6. Execution-order constraints for later work items

WI2/WI3 不得按方便程度重排成「先跑容易格」。最低顺序约束：

1. `CTRL-ARTIFACT-INTEGRITY` → 四个 `CTRL-POLICY-*` → `CTRL-FRESH-PER-CALL`/`CTRL-PERSISTENT-BASELINE`；
2. `CTRL-EPOCH-MANUAL` → `CTRL-EPOCH-TICKER-BASELINE`；
3. `L2-POSITIVE-CONTROL` 必须先于 `L2` 完成并验证 inspection sensitivity；若 control 不能证明检测能力，`L2` 不得按 pass/fail 粉饰，只能按预写规则保持 `not-executed/missing`；
4. mandatory L2/L4/L6/L8/L9 不得跳过；失败如实记录；
5. `CTRL-DIRECT-SQL-CANCEL` 只能作对照，随后必须跑 `S2-HOST-CANCEL` 与 guest-loop rows 才能回答 S2；`P3` 必须在 `S2-GUEST-CANCEL-FUEL` 前完成，因为该 row 的 fuel budget 使用本文冻结公式从 P3 分布计算；
6. `S1` host-external standalone probe 只依赖 frozen artifacts 与 artifact/config validation；它不得被要求先证明任何 in-backend threaded worker shape，因为该 shape 不在 registry 中；
7. `WDG-CANDIDATE-FORM-MAP` 只能在 `S2-HOST-CANCEL`、`S2-GUEST-NO-INTERRUPT`、`S2-GUEST-CANCEL-FUEL`、`P3` 以及所需 structural API/source inventory 可用后完成；缺少上游证据时保持 `not-executed/missing`，不得用执行后即兴机制补齐；
8. destructive/hazard rows 使用 dedicated scratch cluster，且不得复用数据或 locked sibling install；
9. 任何 infrastructure error 不把 case 自动变 `not-applicable`；缺证据就是 `not-executed/missing`，除非有独立结构性证据。

## 7. WI1 review resolutions and remaining escalation boundary

原先的四个分叉点已在 conservative Z4 scope 内收敛，均不再阻塞 WI2 implementation：

1. **L4/L9 process-exit observation channel**：按 §3.7 固定为 backend-main-thread `before_shmem_exit` hook + pre-opened per-backend JSONL OS evidence file + external pid/log corroboration。ticker 不得调用 PG API，且 hook 必须真实 join，不得 detach。
2. **finite-work/spin component exact WAT/WIT**：这是 WI2 implementation prerequisite，不是 coordinator/owner 合同裁决。执行前必须按 §3.5 冻结 artifact/source/digest/input semantics；未冻结时 dependent cases 只能保持 `not-executed/missing`。
3. **policy breadth**：conservative `M0S0` 是唯一 full lifecycle policy；另外三组 bool 是 fixed-policy controls，mixed rows 是 hazard-only。不得把 control-only bool 组合冒充 lifecycle-proven policy；若未来要改选，必须先预注册并执行该组合的完整 L1–L9。
4. **S1 shape**：primary mandatory `S1` 已纠正为 canonical host-external/standalone multi-Store probe。当前 registry 不登记 in-backend threaded multi-store probe；若未来确需，必须另立显式 hazard/probe row，且永远不得替代 host-external evidence。
5. **other watchdog coverage**：`watchdog_form_matrix`、mandatory analysis-only `WDG-CANDIDATE-FORM-MAP`、and `three_candidate_comparison_rule` are now pre-registered so the final three-candidate adjudication cannot improvise a watchdog interpretation after execution.

Remaining escalation boundary: **none of the above remains an open WI2-blocking coordinator decision**. 执行后，host-external S1 primitive evidence 对最终 pgagent_wasm resource-model 裁决能支持到什么程度，仍须在 WI5 由 coordinator/owner 根据实跑证据评审；Z1b `wall_clock_deadline` 合同语义/升版以及是否选择 degraded semantics/external executor 也仍是 WI5/owner roadmap 决策。WI1 不预作这些 owner-level contract decisions。
""")
    return "".join(parts)


def build_readme() -> str:
    return f"""# v26-Z4 — epoch interrupt spike (WI1 pre-registration)

日期：2026-12-04 · 状态：**WI1 design artifacts only — no experiment has run**

本目录是 Z4 epoch/生命周期 spike 的预注册入口。当前只包含实验设计、机器 case registry、Z3 source provenance。**这里没有生产 `pgagent_wasm` 代码，也没有 harness 实现；WI1 没有运行任何 experimental probe、PostgreSQL scratch matrix、cargo build、Z3 gate 或 wasm execution。**

## Index

| file | role |
|---|---|
| `experiment-design.md` | human review/implementation authority for every pre-registered case |
| `case-registry.json` | machine-readable case registry; all states initialized to `not-executed/missing` |
| `source-provenance.json` | exact live SHA-256 digests of Z3 source/config/component/shared-harness inputs intended for later copy/adaptation |
| `wi1-review.md` | WI1 review findings, corrections, validation results, and implementation-readiness assessment |

Reserved future evidence root: `v26/z4/evidence/` — paths are reserved in `case-registry.json` but **no evidence file or directory content exists yet**.

## State vocabulary and registered wording tension

Canonical Z4 M1 says「四态」while §4 says「三态 pass/fail/not-executed」。This tension is intentionally registered rather than silently resolved. Z4 uses the conservative machine vocabulary mandated by the orchestration plan:

- `pass` — actually executed and satisfied the row's pre-registered pass predicate; in rows explicitly marked `result_semantics=capture-only`, pass means the physical outcome was completely captured and classified;
- `fail` — actually executed and violated the row's pre-registered pass predicate; in predicate rows this includes crash, deadlock, misclassification, or other valid negative evidence;
- `not-applicable` — evidence-backed reason the cell does not apply;
- `not-executed/missing` — not executed or insufficient evidence.

Gate-red rule: **L2/L4/L6/L8/L9 are mandatory load-bearing cells. If any is `not-executed/missing`, M1 is red.** Gate color measures completeness, not candidate quality. Separately, any `fail` on those five cells makes the backend-local epoch ticker lifecycle verdict negative. `not-applicable` on those cells is forbidden absent an explicit pre-execution coordinator waiver. `fail` is valid evidence and is preferable to a missing cell; crashes/deadlocks/signals/connection loss must not be hidden. In `capture-only` rows they are classified physical outcomes, while in predicate rows they are fail outcomes when the predicate forbids them.

## WI1 review shape resolutions

- Primary mandatory `S1` is a **host-external standalone multi-Store probe**: one wasmtime Engine in a probe-only host process outside PostgreSQL, with two independent Store/Instance pairs on two non-PG worker threads. It answers wasmtime isolation primitives only; it is not PostgreSQL backend lifecycle, nested-shape, future-reentry, or in-backend-threaded-worker proof.
- No in-backend threaded multi-store probe is registered. If one is ever proposed, it must be added as a separate explicitly labeled hazard/probe row before execution and can never substitute for host-external evidence.
- L4/L9 exit observation uses the registry `probe_exit_observation_channel`: backend-main-thread `before_shmem_exit` hook, pre-opened per-backend JSONL OS-file events, real ticker join, and external pid/log corroboration. The ticker never calls PostgreSQL APIs.
- Conservative `M0S0` is the only full lifecycle policy. Other exact bool combinations are controls; mixed rows are hazard-only.
- finite-work/spin artifacts are a WI2 implementation prerequisite and must be frozen before dependent execution; they are not an owner-level contract decision.
- The three-candidate adjudication now has explicit other-watchdog coverage: `watchdog_form_matrix` freezes testable in-process forms, structural exclusions, epoch aliases, and external-executor-only forms; mandatory analysis-only `WDG-CANDIDATE-FORM-MAP` fills the fixed comparison inputs after the underlying evidence rows complete, without improvising new mechanisms or deciding the production contract.

## Negative-evidence boundaries inherited from Z3

- Mixed conservative/default ordering signal-4/connection-loss evidence is a hazard control only. It is not root-cause proof and never authorizes mixed trap configurations.
- Raw `siglongjmp` observed no-crash is not ABI proof; `SELECT 1` liveness is not proof that later wasm calls are safe.
- `panic=abort` is forbidden.
- Direct SQL cancel does not prove host-callback cancel or guest tight-loop cancel.
- PostgreSQL memory-context residue checks do not cover wasmtime/native malloc heap.
- All evidence is macOS arm64 only.

Read-only Z3 evidence references for those boundaries (cited for orientation only; intentionally **not** copied or hashed in `source-provenance.json` because they are generated evidence/logs):

- `v26/z3/pgrx/README.md` — narrative boundary summary for mixed ordering, panic-abort, direct-SQL cancel, ResourceLimiter, and platform scope.
- `v26/z3/pgrx/evidence/repeat-diagnosis.json` and `repeat-diagnosis-postgres.log` — isolated mixed-ordering signal-4 evidence.
- `v26/z3/pgrx/evidence/z3-pgrx-evidence.json` — machine evidence containing mixed-ordering and panic-abort labels.
- `v26/z3/pgrx/evidence/logs/abort-postgres.log` — panic-abort signal-6 server-log evidence.

## Current content boundary

- No production code.
- No harness implementation yet.
- No experiment has run yet.
- No file outside `v26/z4/` was modified for WI1.
- Nothing is staged, committed, or pushed.

Later WI2 implementation must copy/adapt only after reading `source-provenance.json`, then implement the pre-registered cases in `case-registry.json` rather than improvising new ones during execution.
"""


def build_provenance() -> dict:
    return {
        "schema": "v26-z4-source-provenance-v1",
        "created_on": CREATED,
        "status": "digest inventory only; no source copying/adaptation has occurred in WI1",
        "scope_note": "Only source/config/component/shared-harness inputs are recorded in copy_or_adaptation_candidates. v26/z3/pgrx/target/, cargo build output, generated evidence, PostgreSQL logs, and other regenerated artifacts are intentionally excluded from that inventory.",
        "git_context": {
            "repository_head_at_capture": "ae99991a7ca07119a981d28cd87df8e5313de7d8",
            "z3_worktree_state_at_capture": "git status --short -- v26/z3 was empty when these digests were captured; v26/z4 files are new uncommitted WI1 artifacts",
        },
        "environment_identity_not_copy_candidates": {
            "postgresql_install_source_root": "/Users/wxl/Projects/pgembed/src/pgembed/pginstall",
            "postgresql_expected_version": "PostgreSQL 18.4",
            "postgresql_digest_policy": "not tree-hashed here because the installation is an external read-only environment input rather than a Z3 source/config/component/shared-harness copy candidate; scratch harness must validate pg_config/PQlibVersion/PQserverVersion at execution time",
            "rust_host_only": "1.96.0",
            "python_uv": "Python 3.12.11 / uv 0.11.26",
        },
        "environment_config_inputs": [
            {"path": "pyproject.toml", "kind": "file", "sha256": "096b0ed50aab6b506a3035dee89c035d2e49b206c71a835c37489fbc36ea3e03", "bytes": 387, "intended_use": "environment-input", "adaptation_reason": "Root Python project metadata used by uv-run harness commands; recorded for environment reproducibility, not copied as Z3 probe source."},
            {"path": "uv.lock", "kind": "file", "sha256": "464e9d4d4f997c323bc275c435110beaea422b083c6d2acceb62bcb9f45c2610", "bytes": 556709, "intended_use": "environment-input", "adaptation_reason": "Frozen Python dependency resolution used by uv run --frozen harness commands; recorded for environment reproducibility, not copied as Z3 probe source."},
        ],
        "tree_digest_algorithm": {
            "name": "v26-z4-tree-sha256-v1",
            "definition": "For each regular file under the directory, sorted by UTF-8 POSIX relative path, feed path bytes, NUL, decimal byte size, NUL, lowercase file SHA-256, LF into one SHA-256 after the literal header 'v26-z4-tree-sha256-v1\\n'. Symlinks are rejected; none were present in the recorded trees.",
        },
        "copy_or_adaptation_candidates": [
            {"path": "v26/z3/pgrx/src/lib.rs", "kind": "file", "sha256": "2ce50a1a6f5cc0e1e817d5766241dc1eff7d5ec38baf7cb09ad608e09662da39", "bytes": 23279, "intended_use": "adapt", "adaptation_reason": "Base pgrx/wasmtime probe source for component invocation, fuel/epoch APIs, ResourceLimiter, protected host-error construction, and classification probes; Z4 must replace per-call-fresh lifecycle assumptions with backend-local persistent engine/ticker probes and fixed process-wide trap booleans."},
            {"path": "v26/z3/pgrx/Cargo.toml", "kind": "file", "sha256": "dbd9ccf40744229967d6b2b117b68b96a9bdcef4defa58945b2d0cb3dbbc50a3", "bytes": 1440, "intended_use": "adapt", "adaptation_reason": "Exact offline pgrx 0.19.1/wasmtime 44.0.0 dependency, feature, and panic=unwind profile starting point; Z4 must rename package/extension, preserve unwind, and document any deviation."},
            {"path": "v26/z3/pgrx/Cargo.lock", "kind": "file", "sha256": "fc2b94ea96025cc3a295e43e071eca5fe9feec0c5d0404c5e3f280d01c703028", "bytes": 52106, "intended_use": "copy-then-review", "adaptation_reason": "Offline dependency resolution fingerprint; implementation may copy as a starting point but must not treat offline vendor patching as production supply-chain design."},
            {"path": "v26/z3/pgrx/.cargo/config.toml", "kind": "file", "sha256": "454898fbc774b64f3f971831cf3531889a42c5907d900470db2a695e4e94e997", "bytes": 93, "intended_use": "copy", "adaptation_reason": "macOS dynamic-lookup link flag needed for PostgreSQL extension build in this spike environment."},
            {"path": "v26/z3/pgrx/z3_pgrx.control", "kind": "file", "sha256": "f9826774db15cfa8c823cb466e62eb8e574a943cd597eb381b6bb16a7249c729", "bytes": 172, "intended_use": "adapt", "adaptation_reason": "Extension control-file shape; Z4 must rename the probe extension and keep it scratch-only."},
            {"path": "v26/z3/pgrx/run_checks.py", "kind": "file", "sha256": "00b46092fa3dd5951b7597184e648a0169137e0e7b014b747ce45083bca6e01c", "bytes": 60210, "intended_use": "adapt", "adaptation_reason": "Candidate gate structure, scratch install/build sequence, residue queries, log capture, libpq observation, and machine evidence shape; Z4 must replace Z3 case logic with this pre-registered lifecycle/epoch matrix."},
            {"path": "v26/z3/shared/__init__.py", "kind": "file", "sha256": "c535efbd102ae8e81be9948803f21224a3ee9385f6d1b57c0443fa8f5daac9d5", "bytes": 341, "intended_use": "copy/adapt", "adaptation_reason": "Shared harness package marker needed if copying the shared Python harness."},
            {"path": "v26/z3/shared/evidence.py", "kind": "file", "sha256": "ef6758b2c2b755d76c7d4d855c2c4bd4699b1bdc6bc2b07a0d200a52d5f823c7", "bytes": 6674, "intended_use": "copy/adapt", "adaptation_reason": "Structured command/event/sql/artifact evidence writer with hashes and bounded previews; adapt schema/name to Z4 without losing raw-evidence preservation."},
            {"path": "v26/z3/shared/pg_scratch.py", "kind": "file", "sha256": "97e60afad981ba73a610916e19d29977572d0606da64b04cd60c62218bb55a21", "bytes": 16921, "intended_use": "copy/adapt", "adaptation_reason": "Disposable copied PostgreSQL 18.4 cluster harness with private Unix socket, copied pg_config validation, extension installation, fast/immediate cleanup; central to safe destructive scratch probes."},
            {"path": "v26/z3/shared/pq_ctypes.py", "kind": "file", "sha256": "d84bcfb9867cdaeda342ed084c180c14f96f9ba4e81a6a9cbcc2b0ea6c6a1a91", "bytes": 9091, "intended_use": "copy/adapt", "adaptation_reason": "Exact copied-libpq synchronous observation binding and SQLSTATE extraction shape; adapt only with explicit attention to its current lack of asynchronous cancel API."},
            {"path": "v26/z3/shared/toolchain.py", "kind": "file", "sha256": "ae3d6a3b1332310af8f71d40e8763261d176e9ad80be5612503b52c20849ff55", "bytes": 4636, "intended_use": "copy/adapt", "adaptation_reason": "Lockfile reader, exact PostgreSQL bin_dir enforcement, PG environment scrubbing, and offline cargo environment."},
            {"path": "v26/z3/build_component.py", "kind": "file", "sha256": "b8d06450c4aa49e33f1784043f7d9f0211d23556eb3aee1b2969fdc1bce22211", "bytes": 17350, "intended_use": "adapt", "adaptation_reason": "Component artifact construction/digest-manifest method reference for freezing the new Z4 finite-work/spin components; fixed Z3 artifacts themselves must be copied byte-for-byte rather than rebuilt."},
            {"path": "v26/z3/verify_scaffold.py", "kind": "file", "sha256": "7debaaea601b5fec115908b5dbf4975800b9260e4527d4ad40d2aea85ad90024", "bytes": 4015, "intended_use": "adapt", "adaptation_reason": "Lightweight scaffold/inventory verification pattern that can be adapted to validate Z4 pre-execution harness completeness without running experiments."},
            {"path": "v26/z3/smoke_install_layout.py", "kind": "file", "sha256": "09949228e183f21b159d2457e3cbb0e3b08e84de67718c10ce8cbea9bb024f4e", "bytes": 6368, "intended_use": "adapt", "adaptation_reason": "Scratch install-layout smoke method reference for validating copied PostgreSQL/extension placement before any probe execution."},
            {"path": "v26/z3/e4_observe.py", "kind": "file", "sha256": "378d918662a919d33e75f4f56e30da9194b72269aca06e86ad257a46eec7481c", "bytes": 20118, "intended_use": "adapt", "adaptation_reason": "Executable residue/liveness observer pattern using copied libpq and PostgreSQL memory/xact/lock/subxact surfaces; adapt for lifecycle and cancellation windows."},
            {"path": "v26/z3/sql/probe_cases.sql", "kind": "file", "sha256": "dbe74a994fcdae9fc6a81d2a135ff6306fbfcbc8ca07c952b4dadf3909eea73a", "bytes": 757, "intended_use": "adapt", "adaptation_reason": "Fixed byte-exact hello contract smoke shape; useful as an integrity control, not as lifecycle evidence."},
            {"path": "v26/z3/sql/check_z3_probe_contract.sql", "kind": "file", "sha256": "db43f5b7422d9cf35c12985c0f5eb7086f8ce4573418d8229774adbe3a78ff92", "bytes": 511, "intended_use": "adapt", "adaptation_reason": "SQL function shape-check pattern for bytea-in/bytea-out probe surface."},
            {"path": "v26/z3/sql/e4_selftest_round.sql", "kind": "file", "sha256": "61c96853169657fd7543153c8cb633dfa3fb00993c27f9941c789e6794e5ebd6", "bytes": 239, "intended_use": "adapt", "adaptation_reason": "No-op observer self-test input shape for validating harness mechanics independent of candidate behavior."},
            {"path": "v26/z3/sql/e4_error_round_example.sql", "kind": "file", "sha256": "0620d37858bf12bab65b0ca27d3ea1c39a530880d7ac11953f953f97449d7d58", "bytes": 185, "intended_use": "adapt", "adaptation_reason": "Generic SQL-error observer self-test input shape; validates error-round classification without claiming wasm evidence."},
            {"path": "v26/z3/component/probe-cases.json", "kind": "file", "sha256": "33b583938b517fd08819a4ab16e0642c77a667a1589128aff3b5d2497fdb4eb5", "bytes": 1706, "intended_use": "copy/adapt", "adaptation_reason": "Machine-readable fixed component contract/index shape for hello/trap/host-import cases."},
            {"path": "v26/z3/component/z3-hello.wat", "kind": "file", "sha256": "fb2b9f71ccccb66c00eb069a9c060565624b17d7b38783bc1bba2f2d0d0a2731", "bytes": 3744, "intended_use": "reference/adapt", "adaptation_reason": "Canonical fixed hello WAT source shape; useful when constructing the separate Z4 finite-work/spin component, which must be frozen and hashed before execution."},
            {"path": "v26/z3/component/z3-hello.wit", "kind": "file", "sha256": "1e58fe737f8f0caecea76decd5b97c6e6aefbba569f09cd8f97616226aaec4d1", "bytes": 294, "intended_use": "reference/adapt", "adaptation_reason": "Canonical bytes-in/bytes-out WIT shape reused conceptually for Z4 probe components."},
            {"path": "v26/z3/component/z3-trap.wat", "kind": "file", "sha256": "9b9832a3e0139ee728a89ab87a4b72c76606d9343ad88fa3a12908b64de44e58", "bytes": 2889, "intended_use": "reference/copy", "adaptation_reason": "Fixed unconditional-trap component source/provenance for trap controls."},
            {"path": "v26/z3/component/z3-trap.wit", "kind": "file", "sha256": "c9282450f2f75a415382d8420c97960c0eae5a4aaf78a8e574b415a37acd6d5a", "bytes": 98, "intended_use": "reference/copy", "adaptation_reason": "Trap component world shape."},
            {"path": "v26/z3/component/z3-host-import.wat", "kind": "file", "sha256": "0fbb17dd85447e51a58360938deb15896f744c99de79497d75728358931b8841", "bytes": 4141, "intended_use": "reference/adapt", "adaptation_reason": "Host-import component source shape for F2/cancel probes; Z4 will need modified host behavior but must freeze artifacts before execution."},
            {"path": "v26/z3/component/z3-host-import.wit", "kind": "file", "sha256": "0d86c06965ec75de29df8f00868cfe31db4b37022a2d7e0a2c4e5e203799013b", "bytes": 134, "intended_use": "reference/adapt", "adaptation_reason": "Host-import world shape declaring trigger-error import."},
            {"path": "v26/z3/component/artifacts/digest-manifest.json", "kind": "file", "sha256": "a7fbb4c18c9c4efad90a7641d9c98b8279f8c9f824b95c6a885622ce31b0c760", "bytes": 6008, "intended_use": "copy/adapt", "adaptation_reason": "Authoritative Z3 artifact digest manifest; copied as provenance baseline, then extended—not edited—if Z4 adds finite-work/spin artifacts."},
            {"path": "v26/z3/component/artifacts/z3-hello-component.wasm", "kind": "file", "sha256": "657ebf771f20f8f5d20c1fd40c671e6eed2e0fa80af7325881efed2f919c1a87", "bytes": 1215, "intended_use": "copy-byte-for-byte", "adaptation_reason": "Fixed success-path component input; must not be rebuilt or semantically altered for Z4 controls."},
            {"path": "v26/z3/component/artifacts/z3-trap-component.wasm", "kind": "file", "sha256": "3bb4ddfe2f4224f1242cbe5625203a78bdebd167dbd7c0dab1d4596b7cb987ea", "bytes": 1115, "intended_use": "copy-byte-for-byte", "adaptation_reason": "Fixed trap component input for controlled trap/trap-policy rows."},
            {"path": "v26/z3/component/artifacts/z3-host-import-component.wasm", "kind": "file", "sha256": "cafd708281620d016d669ac88617c3982c7e30f29bc3a8438bf922bef233e5a5", "bytes": 1339, "intended_use": "copy-byte-for-byte", "adaptation_reason": "Fixed host-import component input for host boundary/cancel probes."},
            {"path": "v26/z3/pgrx/components", "kind": "directory", "tree_sha256": "fe1796487e7ea990df9859700a945c76865fd4f72dc207b4a244d1c3fb54223a", "file_count": 3, "bytes": 3669, "intended_use": "copy-byte-for-byte-or-replace-with-shared-artifact-copies", "adaptation_reason": "Candidate-local copies of the three fixed component wasm files used by include_bytes; exact member hashes are the same as the shared artifacts."},
            {"path": "v26/z3/component/artifacts", "kind": "directory", "tree_sha256": "e90e970bd22afb3e162f2770599bb6f965ac266c3100473475491f9204dcdd7f", "file_count": 16, "bytes": 30601, "intended_use": "copy-byte-for-byte", "adaptation_reason": "Complete fixed component artifact tree including digest manifest/core/embedded/print/wit metadata so artifact validation remains self-contained."},
            {"path": "v26/z3/pgrx/vendor", "kind": "directory", "tree_sha256": "2c45a4094bb744ad65e711d5dbb331375dd34371edaed62e4bc1d01bf2ab97ca", "file_count": 433, "bytes": 17455043, "intended_use": "copy-byte-for-byte-initially", "adaptation_reason": "Offline cargo vendor tree required by the Z3 Cargo.toml patches because exact .crate archives are absent locally; copy only as a spike reproducibility deviation and document that it is not a production supply-chain design. Excludes target/ and all generated evidence by scope."},
            {"path": "v26/z3/c/p3_config_ordering.py", "kind": "file", "sha256": "e82766e3ce9244be54530764b9fa5644ae66ad3ecc6dde3c1e5321f1569e4087", "bytes": 16794, "intended_use": "adapt-method-not-candidate-code", "adaptation_reason": "Method reference for per-ordering fresh-scratch trap-config hazard matrix and server-log classification; Z4 remains on the pgrx probe vehicle and must not treat pure-C behavior as the same version/root cause."},
        ],
        "explicitly_excluded": [
            {"path": "v26/z3/pgrx/target", "reason": "cargo build output; not a source input and intentionally not hashed"},
            {"path": "v26/z3/pgrx/evidence", "reason": "generated evidence/logs; useful for reading but not copy/adaptation source inventory"},
            {"path": "v26/z3/c/evidence", "reason": "generated evidence/logs; not copy/adaptation source inventory"},
            {"path": "v26/z3/evidence", "reason": "generated scaffold evidence; not copy/adaptation source inventory"},
        ],
    }


def main() -> None:
    registry_text = json.dumps(REGISTRY, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    (ROOT / "case-registry.json").write_text(registry_text, encoding="utf-8")
    (ROOT / "experiment-design.md").write_text(build_design(), encoding="utf-8")
    (ROOT / "README.md").write_text(build_readme(), encoding="utf-8")
    provenance_text = json.dumps(build_provenance(), ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    (ROOT / "source-provenance.json").write_text(provenance_text, encoding="utf-8")


if __name__ == "__main__":
    main()
