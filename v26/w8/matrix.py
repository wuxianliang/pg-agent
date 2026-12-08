"""Fixed case registry and evaluator contracts for the v26 W8 crash-matrix spike.

This module is coordinator-owned metadata only.  It does not seed fixtures,
mutate PostgreSQL state, write evidence, or implement crash machinery.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any, Mapping, Sequence

MATRIX_API_VERSION = "w8-crash-matrix-registry-v1"
GOVERNING_PLAN = "docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md"
GOVERNING_PLAN_SHA256 = "ab5c39dd36f63d565eacd89efed2351aeb25be537645c59bfc440e27891e3246"
AUTHORIZATION_BOUNDARY = "spike_only_not_production"

CASE_CLASS_BACKEND_KILL = "backend_kill"
CASE_CLASS_DETERMINISTIC = "deterministic_no_backend_kill"
CASE_CLASS_SUPPLEMENTARY_HOST = "supplementary_host_kill"
CASE_CLASS_ADVERSARIAL_PROBE = "adversarial_probe"
CASE_CLASS_HARNESS_CONTROL = "harness_control"

P5_INCLUDED = "included"
P5_EXCLUDED = "excluded"
P5_EXCLUDED_POSITIVE_CONTROL = "excluded_positive_control_not_in_p5_matrix"
P5_CONTROL_ONLY = "control_only"

SEVEN_PART_FIELDS = (
    "injection",
    "preconditions",
    "provenance_partition",
    "expected_row_state",
    "recovery",
    "evidence_refs",
    "criteria_verdicts",
)

W1_COMMON_FIELDS = (
    "expected_effect_multiset",
    "observed_effect_multiset",
    "target_delta",
    "missing_inverse_ids",
    "recomputed_consumed_prefix",
    "last_committed_progress",
    "reconcile_decision",
    "post_reconcile_new_effects",
    "attempts_started_after_unknown",
)

MISS_COUNTER_KEYS = ("window_miss", "kill_unverified", "export_incomplete", "field_incomplete")

W1_TARGET_DELTA_SCHEMA = "w8-w1-target-delta-v2"
W1_EFFECT_ENTRY_KEYS = {
    "table", "row_sha256", "effect_id", "execution_id", "attempt", "step_key", "fiber_id", "episode_id", "input_hash", "state",
}
W1_TARGET_ENTRY_KEYS = {
    "target_key", "inverse_id", "effect_id", "execution_id", "attempt", "seq", "status", "consumed_in_tx", "spec_digest", "settlement_sha256",
}
W1_EXACT_ZERO_TARGET_DELTA_CASES = {"W8W-02C", "W8W-09a", "W8W-09b", "W8W-11"}
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha256_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _sorted_entries(entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return sorted((dict(entry) for entry in entries), key=_canonical_json)


def _multiset_subtract(entries: Sequence[Mapping[str, Any]], subtract: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    remaining = _sorted_entries(entries)
    for entry in _sorted_entries(subtract):
        encoded = _canonical_json(entry)
        for index, candidate in enumerate(remaining):
            if _canonical_json(candidate) == encoded:
                remaining.pop(index)
                break
    return remaining


def _effect_comparison(observed_entries: Sequence[Mapping[str, Any]], expected_entries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    observed = _sorted_entries(observed_entries)
    expected = _sorted_entries(expected_entries)
    return {
        "exact_match": _canonical_json(observed) == _canonical_json(expected),
        "observed_count": len(observed),
        "expected_count": len(expected),
        "observed_multiset_sha256": _sha256_json(observed),
        "expected_multiset_sha256": _sha256_json(expected),
        "missing_entries": _multiset_subtract(expected, observed),
        "unexpected_entries": _multiset_subtract(observed, expected),
    }


def _status_counts(entries: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entry in entries:
        status = str(entry.get("status"))
        counts[status] = counts.get(status, 0) + 1
    return dict(sorted(counts.items()))


CARRIED_OPEN_GAPS = (
    {"id": "V26-INT-MISS-01", "status": "carried_open", "w8_disposition": "not_touched_pass_by_citation_forbidden"},
    {"id": "V26-INT-MISS-02", "status": "carried_open", "w8_disposition": "not_touched_pass_by_citation_forbidden"},
    {"id": "V26-INT-MISS-03", "status": "carried_open", "w8_disposition": "not_touched_pass_by_citation_forbidden"},
    {"id": "V26-INT-MISS-04", "status": "partially_advanced_not_closed", "w8_disposition": "per-case crash pods and postmaster excerpts only; no transactional multi-file complete-summary claim"},
    {"id": "V26-INT-MISS-05", "status": "carried_open", "w8_disposition": "not_touched_pass_by_citation_forbidden"},
    {"id": "W6-MISS-02", "status": "carried_open", "w8_disposition": "not_touched"},
    {"id": "W6-MISS-03", "status": "carried_open", "w8_disposition": "not_touched"},
    {"id": "W6-MISS-04", "status": "carried_open", "w8_disposition": "not_touched"},
    {"id": "W6-MISS-05", "status": "carried_open", "w8_disposition": "not_touched"},
    {"id": "W6-MISS-06", "status": "carried_open", "w8_disposition": "not_touched"},
    {"id": "W6-MISS-07", "status": "carried_open", "w8_disposition": "not_touched"},
    {"id": "W6-MISS-08", "status": "carried_open", "w8_disposition": "not_touched"},
    {"id": "W6-MISS-09", "status": "carried_open", "w8_disposition": "not_touched"},
)

W8_NEW_OPEN_GAPS = (
    {"id": "W8-MISS-01", "status": "open", "meaning": "no in-backend wasm executor exists; W8 proves PostgreSQL transaction-boundary crash recovery only"},
    {"id": "W8-MISS-02", "status": "open", "meaning": "COMMIT-in-flight committed versus rolled-back branch is not controllable; both branches need not occur in one run"},
    {"id": "W8-MISS-03", "status": "open", "meaning": "inverse/settlement/intent content and fake executor send semantics are fixture-constructed, not production compensation execution"},
    {"id": "W8-MISS-04", "status": "open", "meaning": "single backend/single postmaster scratch matrix, not a multi-connection concurrent crash matrix"},
)

REGISTRATION_INTERPRETATION = {
    "schema_version": "w8-matrix-coordinator-interpretation-v1",
    "authorization_boundary": AUTHORIZATION_BOUNDARY,
    "governing_plan": GOVERNING_PLAN,
    "governing_plan_sha256": GOVERNING_PLAN_SHA256,
    "control_registration": "Exactly four W8-CLI and four W8-W harness-control cases are coordinator registrations adapted from W7 parity for W8's strict no-CLI-argument contract. They are required for gate health, control-only, and never positive or adversarial P5 evidence.",
    "probe_fixture_id_mapping": {
        "W8W-06-k0-out-of-order": "fixtures/inverses.json#/cases/W8W-06-k0-out-of-order-probe",
        "W8W-06-k1-duplicate": "fixtures/inverses.json#/cases/W8W-06-k1-duplicate-probe",
        "W8W-06-k1-out-of-order": "fixtures/inverses.json#/cases/W8W-06-k1-out-of-order-probe",
        "W8W-06-k2-duplicate": "fixtures/inverses.json#/cases/W8W-06-k2-duplicate-probe",
    },
    "w8w04_positive_control": "W8W-04 is required as a frozen positive-control family count but is absent from plan section 5 P5 rows; it is never used to satisfy minimum P5 evidence.",
    "w8w07_positive": "W8W-07-positive is the positive terminal close control/case required by the W8W-07 evidence text.",
    "w8w11_exclusion": "W8W-11 is supplementary host-process evidence only, not_backend_kill=true, p5_accounting=excluded, and is forbidden in P5 coverage accounting.",
    "schema_deviation_preserved": "Lane B inverse identity uses composite PRIMARY KEY(fiber_id,episode_id,seq) plus inverse_id NOT NULL UNIQUE because the plan text was impossible; the deviation is preserved and not repaired here.",
    "retirement_order": "Sealed consumption order is ORDER BY seq DESC. For n=3, x1=seq3, x2=seq2, x3=seq1. W8W-06 exactly covers k=0,1,2; W8W-07 exactly covers terminal k=3; no x[n+1] consumption case is registered.",
    "empty_value_evaluator_semantics": "A required top-level field that is absent, null, an empty string, or an explicit placeholder is incomplete. Empty lists/dicts and numeric zero are valid when they are the case's honest zero-valued measurements.",
    "w8w09_reconcile_precedence_dependency": "W8W-09 calls reconcile_execution. Per the frozen case contract and coordinator steering, an incomplete supplied observer snapshot with unknown_reason/unknown_debt_rows must dominate even when locked positive rows are present. Lane E does not bypass reconcile_execution or implement a substitute audit write.",
    "commit_in_flight_uncertainty": "W8W-02 uses at most five hit attempts and honestly counts window_miss/kill_unverified; zero hits means missing evidence and a red gate rather than substituted deterministic evidence.",
    "w8w02_bounded_hit_clone_identities": {
        "pattern": "W8W-02-hit<index>",
        "indices": [1, 2, 3, 4, 5],
        "registered_clones": ["W8W-02-hit1", "W8W-02-hit2", "W8W-02-hit3", "W8W-02-hit4", "W8W-02-hit5"],
        "identity_derivation": "Each bounded physical COMMIT-window attempt deep-copies the frozen W8W-02 fixture and replaces the W8W-02 identity substring with the clone id, including fiber/episode/execution/effect/receipt/inverse identities. At most the first verified kill hit is evidence-bearing; earlier bounded failed attempts remain case evidence only.",
        "matrix_cell": "W8W-02 remains the single registered matrix case; hit clones are explicitly registered implementation identities, not additional matrix cases or P5 rows.",
    },
}


@dataclass(frozen=True, slots=True)
class CaseRegistration:
    case_id: str
    family: str
    case_class: str
    p5_accounting: str
    evidence_path: str
    fixture_refs: tuple[str, ...]
    backend_kill: bool = False
    not_backend_kill: bool = False
    control_only: bool = False
    positive_control: bool = False
    adversarial_probe: bool = False
    supplementary: bool = False
    required_for_gate: bool = True
    registration_note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "family": self.family,
            "case_class": self.case_class,
            "p5_accounting": self.p5_accounting,
            "evidence_path": self.evidence_path,
            "fixture_refs": list(self.fixture_refs),
            "backend_kill": self.backend_kill,
            "not_backend_kill": self.not_backend_kill,
            "control_only": self.control_only,
            "positive_control": self.positive_control,
            "adversarial_probe": self.adversarial_probe,
            "supplementary": self.supplementary,
            "required_for_gate": self.required_for_gate,
            "registration_note": self.registration_note,
        }


def _refs(*refs: str) -> tuple[str, ...]:
    return tuple(refs)


def _case(
    case_id: str,
    family: str,
    case_class: str,
    fixture_refs: Sequence[str] = (),
    *,
    p5: str = P5_INCLUDED,
    backend_kill: bool = False,
    control_only: bool = False,
    positive_control: bool = False,
    adversarial_probe: bool = False,
    supplementary: bool = False,
    note: str = "",
) -> CaseRegistration:
    return CaseRegistration(
        case_id=case_id,
        family=family,
        case_class=case_class,
        p5_accounting=p5,
        evidence_path=f"cases/{case_id}.json",
        fixture_refs=tuple(fixture_refs),
        backend_kill=backend_kill,
        not_backend_kill=supplementary,
        control_only=control_only,
        positive_control=positive_control,
        adversarial_probe=adversarial_probe,
        supplementary=supplementary,
        registration_note=note,
    )


def _exec_ref(case_id: str) -> str:
    return f"fixtures/executions.json#/cases/{case_id}"


def _inv_ref(fixture_case_id: str) -> str:
    return f"fixtures/inverses.json#/cases/{fixture_case_id}"


def _intent_ref(case_id: str) -> str:
    return f"fixtures/intents.json#/cases/{case_id}"


def _pin_ref(case_id: str) -> str:
    return f"fixtures/pins.json#/cases/{case_id}"


def _fixture_case(case_id: str, family: str, case_class: str, *, inverse_fixture_id: str | None = None, intents: bool = False, **kwargs: Any) -> CaseRegistration:
    pin_case_id = inverse_fixture_id if inverse_fixture_id is not None and inverse_fixture_id.endswith("-probe") else case_id
    refs = [_pin_ref(pin_case_id)]
    if inverse_fixture_id is not None:
        refs.append(_inv_ref(inverse_fixture_id))
    else:
        refs.append(_exec_ref(case_id))
    if intents:
        refs.append(_intent_ref(case_id if inverse_fixture_id is None else inverse_fixture_id))
    return _case(case_id, family, case_class, refs, **kwargs)


FIXTURE_BACKED_CASES: tuple[CaseRegistration, ...] = (
    _fixture_case("W8W-00", "W8W-00", CASE_CLASS_BACKEND_KILL, intents=True, backend_kill=True, note="pre-dispatch backend kill with same-attempt continuation and exactly-once fake send"),
    _fixture_case("W8W-00B", "W8W-00", CASE_CLASS_BACKEND_KILL, intents=True, backend_kill=True, note="pre-dispatch backend kill with fixture-controlled revalidation invalidation and blocked continuation"),
    _fixture_case("W8W-01", "W8W-01", CASE_CLASS_BACKEND_KILL, backend_kill=True, note="execution pre-commit backend kill"),
    _fixture_case("W8W-02", "W8W-02", CASE_CLASS_BACKEND_KILL, backend_kill=True, note="COMMIT-in-flight backend kill; bounded to five hit attempts"),
    _fixture_case("W8W-05", "W8W-05", CASE_CLASS_BACKEND_KILL, intents=True, backend_kill=True, note="post-commit pre-retire sacrificial backend kill durability vector"),
    _fixture_case("W8W-06-k0", "W8W-06", CASE_CLASS_BACKEND_KILL, inverse_fixture_id="W8W-06-k0", backend_kill=True, note="retirement pre-commit kill at DESC prefix k=0"),
    _fixture_case("W8W-06-k1", "W8W-06", CASE_CLASS_BACKEND_KILL, inverse_fixture_id="W8W-06-k1", backend_kill=True, note="retirement pre-commit kill at DESC prefix k=1"),
    _fixture_case("W8W-06-k2", "W8W-06", CASE_CLASS_BACKEND_KILL, inverse_fixture_id="W8W-06-k2", backend_kill=True, note="retirement pre-commit kill at DESC prefix k=2"),
    _fixture_case("W8W-07-k3", "W8W-07", CASE_CLASS_BACKEND_KILL, inverse_fixture_id="W8W-07-k3", backend_kill=True, note="terminal k=3 close-window backend kill"),
    _fixture_case("W8W-09a", "W8W-09", CASE_CLASS_BACKEND_KILL, backend_kill=True, note="real backend kill during observer export; incomplete retention remains unknown"),
    _fixture_case("W8W-10-m1", "W8W-10", CASE_CLASS_BACKEND_KILL, backend_kill=True, note="midpoint kill after effect before receipt"),
    _fixture_case("W8W-10-m2", "W8W-10", CASE_CLASS_BACKEND_KILL, backend_kill=True, note="midpoint kill after receipt before first inverse"),
    _fixture_case("W8W-10-m3", "W8W-10", CASE_CLASS_BACKEND_KILL, backend_kill=True, note="midpoint kill after first inverse before second inverse"),
    _fixture_case("W8W-02C", "W8W-02", CASE_CLASS_DETERMINISTIC, note="same step key with different immutable input hash; typed idempotency_conflict"),
    _fixture_case("W8W-03", "W8W-03", CASE_CLASS_DETERMINISTIC, note="positive commit-ack received then response-dropped reconciliation"),
    _fixture_case("W8W-04", "W8W-04", CASE_CLASS_DETERMINISTIC, p5=P5_EXCLUDED_POSITIVE_CONTROL, positive_control=True, note="positive explicit SQL rollback control; frozen family count but outside section 5 P5 rows"),
    _fixture_case("W8W-07-positive", "W8W-07", CASE_CLASS_DETERMINISTIC, inverse_fixture_id="W8W-07-positive", positive_control=True, note="positive terminal close control required by W8W-07 evidence text"),
    _fixture_case("W8W-08", "W8W-08", CASE_CLASS_DETERMINISTIC, intents=True, note="settle COMMIT response loss; adopt original retirement identity and reject re-dispatch"),
    _fixture_case("W8W-09b", "W8W-09", CASE_CLASS_DETERMINISTIC, note="fixture-truncated export completeness; incomplete retention remains unknown"),
    _fixture_case("W8W-11", "W8W-11", CASE_CLASS_SUPPLEMENTARY_HOST, p5=P5_EXCLUDED, supplementary=True, note="supplementary host-process SIGKILL only; never backend-kill or P5 evidence"),
    _fixture_case("W8W-06-k0-out-of-order", "W8W-06-probes", CASE_CLASS_ADVERSARIAL_PROBE, inverse_fixture_id="W8W-06-k0-out-of-order-probe", adversarial_probe=True, note="attempt x[k+2] while x[k+1] pending; blocked_out_of_order zero writes"),
    _fixture_case("W8W-06-k1-duplicate", "W8W-06-probes", CASE_CLASS_ADVERSARIAL_PROBE, inverse_fixture_id="W8W-06-k1-duplicate-probe", adversarial_probe=True, note="duplicate consumption of x1; typed rejection zero writes"),
    _fixture_case("W8W-06-k1-out-of-order", "W8W-06-probes", CASE_CLASS_ADVERSARIAL_PROBE, inverse_fixture_id="W8W-06-k1-out-of-order-probe", adversarial_probe=True, note="attempt x[k+2] while x[k+1] pending; blocked_out_of_order zero writes"),
    _fixture_case("W8W-06-k2-duplicate", "W8W-06-probes", CASE_CLASS_ADVERSARIAL_PROBE, inverse_fixture_id="W8W-06-k2-duplicate-probe", adversarial_probe=True, note="duplicate consumption of already consumed prefix inverse; typed rejection zero writes"),
)

CLI_CONTROL_CASES: tuple[CaseRegistration, ...] = tuple(
    _case(
        f"W8-CLI{index:02d}",
        "W8-CLI",
        CASE_CLASS_HARNESS_CONTROL,
        p5=P5_CONTROL_ONLY,
        control_only=True,
        note=note,
    )
    for index, note in enumerate(
        (
            "unexpected positional argument rejected before side effects",
            "unknown option rejected before side effects",
            "--help rejected under strict no-CLI contract before side effects",
            "multiple/combined arguments rejected before side effects",
        ),
        start=1,
    )
)

WRITER_CONTROL_CASES: tuple[CaseRegistration, ...] = tuple(
    _case(
        f"W8-W{index:02d}",
        "W8-W",
        CASE_CLASS_HARNESS_CONTROL,
        p5=P5_CONTROL_ONLY,
        control_only=True,
        note=note,
    )
    for index, note in enumerate(
        (
            "O_EXCL overwrite refusal preserves original bytes",
            "symlink and path-escape writes are rejected before side effects",
            "secret scan rejects secret-like bytes before any file creation",
            "permissions, canonical JSON, protected-input shape, and writer-close stability are verified in disposable scratch",
        ),
        start=1,
    )
)

CASES: tuple[CaseRegistration, ...] = FIXTURE_BACKED_CASES + CLI_CONTROL_CASES + WRITER_CONTROL_CASES
CASE_BY_ID: dict[str, CaseRegistration] = {case.case_id: case for case in CASES}

EXPECTED_CLASS_COUNTS = {
    CASE_CLASS_BACKEND_KILL: 13,
    CASE_CLASS_DETERMINISTIC: 6,
    CASE_CLASS_SUPPLEMENTARY_HOST: 1,
    CASE_CLASS_ADVERSARIAL_PROBE: 4,
    CASE_CLASS_HARNESS_CONTROL: 8,
}

EXPECTED_FAMILY_MEMBERS = {
    "W8W-00": {"W8W-00", "W8W-00B"},
    "W8W-01": {"W8W-01"},
    "W8W-02": {"W8W-02", "W8W-02C"},
    "W8W-03": {"W8W-03"},
    "W8W-04": {"W8W-04"},
    "W8W-05": {"W8W-05"},
    "W8W-06": {"W8W-06-k0", "W8W-06-k1", "W8W-06-k2"},
    "W8W-06-probes": {"W8W-06-k0-out-of-order", "W8W-06-k1-duplicate", "W8W-06-k1-out-of-order", "W8W-06-k2-duplicate"},
    "W8W-07": {"W8W-07-k3", "W8W-07-positive"},
    "W8W-08": {"W8W-08"},
    "W8W-09": {"W8W-09a", "W8W-09b"},
    "W8W-10": {"W8W-10-m1", "W8W-10-m2", "W8W-10-m3"},
    "W8W-11": {"W8W-11"},
    "W8-CLI": {"W8-CLI01", "W8-CLI02", "W8-CLI03", "W8-CLI04"},
    "W8-W": {"W8-W01", "W8-W02", "W8-W03", "W8-W04"},
}

# Positive/adversarial contributors are case-level evidence facets.  A backend
# kill case can contribute both when its positive recovery obligation and its
# adversarial injection obligation pass; harness controls and W8W-11 cannot
# contribute at all.  W8W-04 is deliberately absent everywhere.
P5_COVERAGE_ROWS: dict[str, dict[str, Any]] = {
    "duplicate_effect": {
        "description": "duplicate effect or typed same-key/different-hash conflict",
        "positive": ("W8W-03", "W8W-01", "W8W-02"),
        "adversarial": ("W8W-02C", "W8W-02", "W8W-08", "W8W-09a", "W8W-09b"),
    },
    "duplicate_compensation_double_send_pre_dispatch": {
        "description": "double-send or duplicated pre-dispatch compensation authorization",
        "positive": ("W8W-00",),
        "adversarial": ("W8W-00", "W8W-00B"),
    },
    "lost_receipt_or_inverse": {
        "description": "lost receipt or inverse after execution/retirement recovery",
        "positive": ("W8W-01", "W8W-06-k0", "W8W-06-k1", "W8W-06-k2"),
        "adversarial": ("W8W-10-m1", "W8W-10-m2", "W8W-10-m3", "W8W-06-k0", "W8W-06-k1", "W8W-06-k2"),
    },
    "unknown_automatic_retry": {
        "description": "unknown must not become automatic failure handling or automatic retry",
        "positive": ("W8W-02", "W8W-08", "W8W-09a", "W8W-09b"),
        "adversarial": ("W8W-08", "W8W-09a", "W8W-09b", "W8W-02"),
    },
    "half_written_effect_receipt": {
        "description": "half-written effect/receipt/inverse transaction state",
        "positive": ("W8W-10-m1", "W8W-10-m2", "W8W-10-m3"),
        "adversarial": ("W8W-10-m1", "W8W-10-m2", "W8W-10-m3"),
    },
    "replay_rebuild_divergence": {
        "description": "adoption/replay/DESC-prefix rebuild divergence including idempotency conflict",
        "positive": ("W8W-03", "W8W-05", "W8W-07-positive"),
        "adversarial": ("W8W-02C", "W8W-06-k0-out-of-order", "W8W-06-k1-duplicate", "W8W-06-k1-out-of-order", "W8W-06-k2-duplicate", "W8W-06-k0", "W8W-06-k1", "W8W-06-k2", "W8W-07-k3"),
    },
    "backend_crash_residue": {
        "description": "residue or drift after real PostgreSQL backend SIGKILL/crash recovery",
        "positive": ("W8W-00", "W8W-05", "W8W-06-k0", "W8W-06-k1", "W8W-06-k2", "W8W-07-k3"),
        "adversarial": ("W8W-00", "W8W-00B", "W8W-01", "W8W-02", "W8W-05", "W8W-06-k0", "W8W-06-k1", "W8W-06-k2", "W8W-07-k3", "W8W-09a", "W8W-10-m1", "W8W-10-m2", "W8W-10-m3"),
    },
}

_CASE_ID_RE = re.compile(r"\A(?:W8W-[A-Za-z0-9-]+|W8-CLI[0-9]{2}|W8-W[0-9]{2})\Z")
_PLACEHOLDER_STRINGS = {"placeholder", "todo", "tbd", "fixme", "missing", "unknown-placeholder", "not implemented", "not_implemented"}


def validate_case_registration(cases: Sequence[CaseRegistration] = CASES) -> list[str]:
    """Return all fixed-registry shape/count violations; an empty list is valid."""
    errors: list[str] = []
    ids = [case.case_id for case in cases]
    duplicates = sorted({case_id for case_id in ids if ids.count(case_id) > 1})
    if duplicates:
        errors.append(f"duplicate case registrations: {duplicates}")
    if len(cases) != 32:
        errors.append(f"fixed matrix must contain exactly 32 cases, got {len(cases)}")
    for case in cases:
        if not _CASE_ID_RE.fullmatch(case.case_id):
            errors.append(f"invalid case id shape: {case.case_id!r}")
        if case.evidence_path != f"cases/{case.case_id}.json":
            errors.append(f"{case.case_id}: evidence path misregistered as {case.evidence_path!r}")
        if case.case_id == "W8W-06-k3":
            errors.append("terminal k=3 must not be registered as W8W-06")
        if case.case_id.startswith("W8W-06") and case.case_id.endswith("k3"):
            errors.append("terminal k=3 must not be registered in the W8W-06 family")
        if case.control_only and case.p5_accounting != P5_CONTROL_ONLY:
            errors.append(f"{case.case_id}: control-only case has wrong p5 accounting {case.p5_accounting!r}")
        if case.case_class == CASE_CLASS_HARNESS_CONTROL and case.fixture_refs:
            errors.append(f"{case.case_id}: harness control must not cite case fixtures")
        if case.case_class != CASE_CLASS_HARNESS_CONTROL and not case.fixture_refs:
            errors.append(f"{case.case_id}: fixture-backed case lacks fixture refs")
    class_counts: dict[str, int] = {}
    for case in cases:
        class_counts[case.case_class] = class_counts.get(case.case_class, 0) + 1
    for class_name, expected in EXPECTED_CLASS_COUNTS.items():
        if class_counts.get(class_name, 0) != expected:
            errors.append(f"class {class_name}: expected {expected}, got {class_counts.get(class_name, 0)}")
    extra_classes = sorted(set(class_counts) - set(EXPECTED_CLASS_COUNTS))
    if extra_classes:
        errors.append(f"unregistered case classes present: {extra_classes}")
    family_members: dict[str, set[str]] = {}
    for case in cases:
        family_members.setdefault(case.family, set()).add(case.case_id)
    for family, expected_members in EXPECTED_FAMILY_MEMBERS.items():
        observed = family_members.get(family, set())
        missing = sorted(expected_members - observed)
        extra = sorted(observed - expected_members)
        if missing or extra:
            errors.append(f"family {family}: missing={missing} extra={extra}")
    extra_families = sorted(set(family_members) - set(EXPECTED_FAMILY_MEMBERS))
    if extra_families:
        errors.append(f"unregistered families present: {extra_families}")
    if "W8W-06" in family_members and family_members["W8W-06"] != {"W8W-06-k0", "W8W-06-k1", "W8W-06-k2"}:
        errors.append("W8W-06 prefix family must be exactly k0/k1/k2")
    terminal_w07 = {case.case_id for case in cases if case.family == "W8W-07" and case.case_id.endswith("-k3")}
    if terminal_w07 != {"W8W-07-k3"}:
        errors.append("W8W-07 terminal kill family member must be exactly W8W-07-k3")
    w11 = next((case for case in cases if case.case_id == "W8W-11"), None)
    if w11 is None or not w11.not_backend_kill or w11.p5_accounting != P5_EXCLUDED or not w11.supplementary:
        errors.append("W8W-11 must be registered as supplementary not_backend_kill p5_accounting=excluded")
    for row_name, row in P5_COVERAGE_ROWS.items():
        for polarity in ("positive", "adversarial"):
            for case_id in row[polarity]:
                contributor = next((case for case in cases if case.case_id == case_id), None)
                if contributor is None:
                    errors.append(f"P5 row {row_name}/{polarity}: unregistered contributor {case_id}")
                elif contributor.case_id in {"W8W-04", "W8W-11"} or contributor.control_only or contributor.p5_accounting in {P5_EXCLUDED, P5_CONTROL_ONLY, P5_EXCLUDED_POSITIVE_CONTROL}:
                    errors.append(f"P5 row {row_name}/{polarity}: forbidden contributor {case_id}")
    return errors


def _resolve_pointer(document: Any, pointer: str) -> bool:
    if not pointer.startswith("#/"):
        return False
    value = document
    for raw_part in pointer[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if not isinstance(value, Mapping) or part not in value:
            return False
        value = value[part]
    return True


def validate_fixture_references(fixture_documents: Mapping[str, Mapping[str, Any]], cases: Sequence[CaseRegistration] = CASES) -> list[str]:
    """Validate that every registered fixture reference resolves in Lane B fixture JSON."""
    errors: list[str] = []
    for case in cases:
        for ref in case.fixture_refs:
            if "#" not in ref:
                errors.append(f"{case.case_id}: fixture ref lacks JSON pointer: {ref!r}")
                continue
            filename, pointer = ref.split("#", 1)
            document = fixture_documents.get(filename)
            if document is None:
                errors.append(f"{case.case_id}: fixture document unavailable for {ref!r}")
            elif not _resolve_pointer(document, "#" + pointer):
                errors.append(f"{case.case_id}: fixture ref does not resolve: {ref!r}")
    return errors


def _placeholder(value: Any) -> bool:
    return isinstance(value, str) and value.strip().lower() in _PLACEHOLDER_STRINGS


def _validate_effect_entry(entry: Any, label: str) -> list[str]:
    if not isinstance(entry, Mapping):
        return [f"{label} is not an object"]
    problems: list[str] = []
    keys = set(entry)
    if keys != W1_EFFECT_ENTRY_KEYS:
        problems.append(f"{label} keys differ from exact effect identity projection shape: extra={sorted(keys - W1_EFFECT_ENTRY_KEYS)} missing={sorted(W1_EFFECT_ENTRY_KEYS - keys)}")
    if entry.get("table") != "w8_effect":
        problems.append(f"{label}.table is not w8_effect")
    if not isinstance(entry.get("row_sha256"), str) or not _HEX64.match(str(entry.get("row_sha256"))):
        problems.append(f"{label}.row_sha256 is not a lowercase sha256 hex string")
    if not isinstance(entry.get("attempt"), int) or isinstance(entry.get("attempt"), bool) or int(entry.get("attempt", 0)) < 1:
        problems.append(f"{label}.attempt is not a positive integer")
    for key in ("effect_id", "execution_id", "step_key", "fiber_id", "episode_id", "input_hash", "state"):
        if not isinstance(entry.get(key), str) or not entry.get(key):
            problems.append(f"{label}.{key} is not a non-empty string")
    return problems


def _validate_target_entry(entry: Any, label: str) -> list[str]:
    if not isinstance(entry, Mapping):
        return [f"{label} is not an object"]
    problems: list[str] = []
    keys = set(entry)
    if keys != W1_TARGET_ENTRY_KEYS:
        problems.append(f"{label} keys differ from exact target obligation projection shape: extra={sorted(keys - W1_TARGET_ENTRY_KEYS)} missing={sorted(W1_TARGET_ENTRY_KEYS - keys)}")
    for key in ("attempt", "seq"):
        if not isinstance(entry.get(key), int) or isinstance(entry.get(key), bool) or int(entry.get(key, 0)) < 1:
            problems.append(f"{label}.{key} is not a positive integer")
    for key in ("target_key", "inverse_id", "effect_id", "execution_id", "status", "spec_digest", "settlement_sha256"):
        if not isinstance(entry.get(key), str) or not entry.get(key):
            problems.append(f"{label}.{key} is not a non-empty string")
    if entry.get("consumed_in_tx") is not None and (not isinstance(entry.get("consumed_in_tx"), str) or not entry.get("consumed_in_tx")):
        problems.append(f"{label}.consumed_in_tx is neither null nor a non-empty transaction identity string")
    return problems


def semantic_evidence_problems(case: CaseRegistration | None, evidence: Mapping[str, Any]) -> list[str]:
    """Validate the meaning-bearing shape of the W1 common evidence fields.

    Presence alone is not sufficient: effect multisets must contain exact
    like-for-like w8_effect identity projections, the embedded effect multiset
    comparison must be recomputationally consistent, and target_delta must be a
    baseline/checkpoint-to-final net delta of target obligations with internally
    consistent zero/nonzero accounting.
    """
    problems: list[str] = []
    expected_entries = evidence.get("expected_effect_multiset")
    observed_entries = evidence.get("observed_effect_multiset")
    if not isinstance(expected_entries, list):
        problems.append("expected_effect_multiset is not a list")
        expected_entries = []
    if not isinstance(observed_entries, list):
        problems.append("observed_effect_multiset is not a list")
        observed_entries = []
    for index, entry in enumerate(expected_entries):
        problems.extend(_validate_effect_entry(entry, f"expected_effect_multiset[{index}]"))
    for index, entry in enumerate(observed_entries):
        problems.extend(_validate_effect_entry(entry, f"observed_effect_multiset[{index}]"))

    target_delta = evidence.get("target_delta")
    if not isinstance(target_delta, Mapping):
        return problems + ["target_delta is not an object"]
    if target_delta.get("schema_version") != W1_TARGET_DELTA_SCHEMA:
        problems.append(f"target_delta.schema_version is not {W1_TARGET_DELTA_SCHEMA}")
    semantics = target_delta.get("semantics")
    if not isinstance(semantics, Mapping):
        problems.append("target_delta.semantics is not an object")
    else:
        for key in ("effect_multiset_definition", "target_net_definition", "zero_delta_rule", "target_entry_shape"):
            if not isinstance(semantics.get(key), str) or len(str(semantics.get(key))) < 20:
                problems.append(f"target_delta.semantics.{key} is missing or too short to document the semantics")
    if not isinstance(target_delta.get("applicable"), bool):
        problems.append("target_delta.applicable is not a boolean")
    if target_delta.get("basis") not in {"baseline_to_final", "checkpoint_to_final", "not_applicable"}:
        problems.append("target_delta.basis is not an accepted stage basis")

    comparison = target_delta.get("effect_multiset_comparison")
    recomputed = _effect_comparison(observed_entries, expected_entries)
    if not isinstance(comparison, Mapping):
        problems.append("target_delta.effect_multiset_comparison is not an object")
    else:
        for key, expected_value in recomputed.items():
            if key not in comparison:
                problems.append(f"target_delta.effect_multiset_comparison.{key} is missing")
            elif _canonical_json(comparison.get(key)) != _canonical_json(expected_value):
                problems.append(f"target_delta.effect_multiset_comparison.{key} does not match recomputation from expected/observed effect multisets")

    target_net = target_delta.get("target_net")
    if not isinstance(target_net, Mapping):
        problems.append("target_delta.target_net is not an object")
        target_net = {}
    per_target = target_net.get("per_target")
    if not isinstance(per_target, Mapping):
        problems.append("target_delta.target_net.per_target is not an object")
        per_target = {}
    total_before: list[dict[str, Any]] = []
    total_after: list[dict[str, Any]] = []
    zero_recomputed = True
    for target, item in sorted(per_target.items()):
        label = f"target_delta.target_net.per_target.{target}"
        if not isinstance(item, Mapping):
            problems.append(f"{label} is not an object")
            zero_recomputed = False
            continue
        required = {"before_entries", "after_entries", "before_count", "after_count", "added_entries", "removed_entries", "exact_match", "before_status_counts", "after_status_counts"}
        if set(item) != required:
            problems.append(f"{label} keys differ from exact target-net shape: extra={sorted(set(item) - required)} missing={sorted(required - set(item))}")
        before_entries = item.get("before_entries") if isinstance(item.get("before_entries"), list) else []
        after_entries = item.get("after_entries") if isinstance(item.get("after_entries"), list) else []
        added_entries = item.get("added_entries") if isinstance(item.get("added_entries"), list) else []
        removed_entries = item.get("removed_entries") if isinstance(item.get("removed_entries"), list) else []
        for index, entry in enumerate(before_entries):
            problems.extend(_validate_target_entry(entry, f"{label}.before_entries[{index}]"))
        for index, entry in enumerate(after_entries):
            problems.extend(_validate_target_entry(entry, f"{label}.after_entries[{index}]"))
        for index, entry in enumerate(added_entries):
            problems.extend(_validate_target_entry(entry, f"{label}.added_entries[{index}]"))
        for index, entry in enumerate(removed_entries):
            problems.extend(_validate_target_entry(entry, f"{label}.removed_entries[{index}]"))
        if item.get("before_count") != len(before_entries):
            problems.append(f"{label}.before_count does not equal before_entries length")
        if item.get("after_count") != len(after_entries):
            problems.append(f"{label}.after_count does not equal after_entries length")
        exact = _canonical_json(_sorted_entries(before_entries)) == _canonical_json(_sorted_entries(after_entries))
        if item.get("exact_match") is not exact:
            problems.append(f"{label}.exact_match is inconsistent with before/after entries")
        if _canonical_json(added_entries) != _canonical_json(_multiset_subtract(after_entries, before_entries)):
            problems.append(f"{label}.added_entries is not the exact after-minus-before multiset delta")
        if _canonical_json(removed_entries) != _canonical_json(_multiset_subtract(before_entries, after_entries)):
            problems.append(f"{label}.removed_entries is not the exact before-minus-after multiset delta")
        if item.get("before_status_counts") != _status_counts(before_entries):
            problems.append(f"{label}.before_status_counts is inconsistent")
        if item.get("after_status_counts") != _status_counts(after_entries):
            problems.append(f"{label}.after_status_counts is inconsistent")
        total_before.extend(dict(entry) for entry in before_entries)
        total_after.extend(dict(entry) for entry in after_entries)
        zero_recomputed = zero_recomputed and exact

    if target_net.get("baseline_entry_count") != len(total_before):
        problems.append("target_delta.target_net.baseline_entry_count does not equal summed per-target before entries")
    if target_net.get("final_entry_count") != len(total_after):
        problems.append("target_delta.target_net.final_entry_count does not equal summed per-target after entries")
    if target_net.get("baseline_target_multiset_sha256") != _sha256_json(_sorted_entries(total_before)):
        problems.append("target_delta.target_net.baseline_target_multiset_sha256 does not match recomputation")
    if target_net.get("final_target_multiset_sha256") != _sha256_json(_sorted_entries(total_after)):
        problems.append("target_delta.target_net.final_target_multiset_sha256 does not match recomputation")
    if target_net.get("zero_delta") is not zero_recomputed:
        problems.append("target_delta.target_net.zero_delta is inconsistent with per-target exact-match reconstruction")
    exact_zero_recomputed = bool(recomputed["exact_match"] and zero_recomputed)
    if target_delta.get("exact_zero_delta") is not exact_zero_recomputed:
        problems.append("target_delta.exact_zero_delta is inconsistent with effect multiset and target-net reconstruction")

    if case is not None and case.control_only:
        if expected_entries or observed_entries:
            problems.append("harness-control case unexpectedly declares nonempty PostgreSQL effect multisets")
        if target_delta.get("applicable") is not False:
            problems.append("harness-control target_delta must be explicitly not applicable")
        if target_delta.get("basis") != "not_applicable":
            problems.append("harness-control target_delta basis is not not_applicable")
        if not isinstance(target_delta.get("not_applicable_reason"), str) or not target_delta.get("not_applicable_reason"):
            problems.append("harness-control target_delta lacks a meaningful not_applicable_reason")
    elif case is not None:
        if target_delta.get("applicable") is not True:
            problems.append("fixture-backed target_delta must be applicable to baseline/checkpoint/final PostgreSQL exports")
        if target_delta.get("basis") not in {"baseline_to_final", "checkpoint_to_final"}:
            problems.append("fixture-backed target_delta basis is not a real export-stage comparison")
    if case is not None and case.case_id in W1_EXACT_ZERO_TARGET_DELTA_CASES and target_net.get("zero_delta") is not True:
        problems.append(f"{case.case_id} is contractually an exact-zero target-delta case but target_net.zero_delta is not true")
    return problems


def required_field_problems(evidence: Mapping[str, Any]) -> dict[str, list[str]]:
    """Top-level seven-part/W1 completeness check defined by the frozen evaluator.

    Empty lists/dicts and numeric zero are legitimate measurements; null,
    absence, empty strings, and explicit placeholder strings are not.
    """
    missing: list[str] = []
    null_or_empty: list[str] = []
    placeholder: list[str] = []
    for field in SEVEN_PART_FIELDS + W1_COMMON_FIELDS:
        if field not in evidence:
            missing.append(field)
            continue
        value = evidence[field]
        if value is None or value == "":
            null_or_empty.append(field)
        elif _placeholder(value):
            placeholder.append(field)
    partition = evidence.get("provenance_partition")
    if isinstance(partition, Mapping):
        for key in ("runtime_produced", "fixture_constructed"):
            if key not in partition or partition.get(key) is None:
                missing.append(f"provenance_partition.{key}")
            elif not isinstance(partition.get(key), (list, tuple)):
                placeholder.append(f"provenance_partition.{key}")
    return {"missing": missing, "null_or_empty": null_or_empty, "placeholder": placeholder}


def evidence_case_passed(evidence: Mapping[str, Any]) -> bool:
    verdict = evidence.get("criteria_verdicts")
    if not isinstance(verdict, Mapping):
        return False
    return verdict.get("verdict") == "pass" and bool(verdict.get("case_pass")) is True


def evaluate_case_evidence(case_id: str, evidence: Mapping[str, Any] | None) -> dict[str, Any]:
    case = CASE_BY_ID.get(case_id)
    problems = required_field_problems(evidence or {})
    problems["semantic"] = semantic_evidence_problems(case, evidence or {}) if evidence is not None else ["evidence absent"]
    incomplete = bool(problems["missing"] or problems["null_or_empty"] or problems["placeholder"] or problems["semantic"])
    return {
        "case_id": case_id,
        "registered": case is not None,
        "evidence_present": evidence is not None,
        "field_incomplete": incomplete,
        "field_problems": problems,
        "case_pass": bool(evidence is not None and not incomplete and evidence_case_passed(evidence)),
        "miss_counters": {key: int((evidence or {}).get("miss_counters", {}).get(key, 0) or 0) if isinstance((evidence or {}).get("miss_counters"), Mapping) else 0 for key in MISS_COUNTER_KEYS},
    }


def evaluate_matrix(case_evidence: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Evaluate fixed-family completeness and minimum P5 evidence.

    ``case_evidence`` is keyed by case id.  Extra or missing ids are hard
    failures regardless of individual case verdicts.
    """
    registry_errors = validate_case_registration()
    expected_ids = set(CASE_BY_ID)
    observed_ids = set(case_evidence)
    missing_cases = sorted(expected_ids - observed_ids)
    extra_cases = sorted(observed_ids - expected_ids)
    per_case = {case_id: evaluate_case_evidence(case_id, case_evidence.get(case_id)) for case_id in sorted(expected_ids | observed_ids)}
    miss_counters = {key: sum(per_case[case_id]["miss_counters"][key] for case_id in per_case) for key in MISS_COUNTER_KEYS}
    miss_counters["field_incomplete"] += sum(1 for result in per_case.values() if result["field_incomplete"])

    family_results: dict[str, dict[str, Any]] = {}
    for family, members in EXPECTED_FAMILY_MEMBERS.items():
        family_results[family] = {
            "expected_members": sorted(members),
            "observed_members": sorted(member for member in members if member in case_evidence),
            "missing_members": sorted(member for member in members if member not in case_evidence),
            "all_members_present": all(member in case_evidence for member in members),
            "all_members_pass": all(per_case.get(member, {}).get("case_pass") for member in members),
        }

    p5_rows: dict[str, Any] = {}
    for row_name, row in P5_COVERAGE_ROWS.items():
        positive_passing = [case_id for case_id in row["positive"] if per_case.get(case_id, {}).get("case_pass")]
        adversarial_passing = [case_id for case_id in row["adversarial"] if per_case.get(case_id, {}).get("case_pass")]
        forbidden_used = [case_id for case_id in positive_passing + adversarial_passing if case_id in {"W8W-04", "W8W-11"} or CASE_BY_ID[case_id].control_only]
        p5_rows[row_name] = {
            "positive_passing": positive_passing,
            "adversarial_passing": adversarial_passing,
            "positive_missing": not positive_passing,
            "adversarial_missing": not adversarial_passing,
            "forbidden_contributors_used": sorted(set(forbidden_used)),
            "satisfied": bool(positive_passing and adversarial_passing and not forbidden_used),
        }

    blocking_reasons: list[str] = []
    blocking_reasons.extend(registry_errors)
    if missing_cases:
        blocking_reasons.append(f"missing case evidence ids: {missing_cases}")
    if extra_cases:
        blocking_reasons.append(f"extra unregistered case evidence ids: {extra_cases}")
    for case_id, result in sorted(per_case.items()):
        if case_id in expected_ids and not result["case_pass"]:
            blocking_reasons.append(f"case not passing or incomplete: {case_id}")
    for row_name, row in p5_rows.items():
        if not row["satisfied"]:
            blocking_reasons.append(f"P5 minimum evidence row unsatisfied: {row_name}")
    if miss_counters["window_miss"] or miss_counters["kill_unverified"] or miss_counters["export_incomplete"] or miss_counters["field_incomplete"]:
        blocking_reasons.append("invalid/miss counters are nonzero")

    return {
        "schema_version": "w8-matrix-evaluation-v1",
        "api_version": MATRIX_API_VERSION,
        "case_count_expected": 32,
        "case_count_observed": len(observed_ids),
        "missing_cases": missing_cases,
        "extra_cases": extra_cases,
        "registry_errors": registry_errors,
        "per_case": per_case,
        "family_results": family_results,
        "p5_rows": p5_rows,
        "miss_counters": miss_counters,
        "w8w11_p5_accounting": CASE_BY_ID["W8W-11"].p5_accounting,
        "w8w11_used_for_p5": any("W8W-11" in row["positive_passing"] or "W8W-11" in row["adversarial_passing"] for row in p5_rows.values()),
        "blocking_reasons": blocking_reasons,
        "gate_green": not blocking_reasons,
    }


def registry_summary() -> dict[str, Any]:
    return {
        "schema_version": "w8-matrix-registry-summary-v1",
        "api_version": MATRIX_API_VERSION,
        "governing_plan": GOVERNING_PLAN,
        "governing_plan_sha256": GOVERNING_PLAN_SHA256,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "case_count": len(CASES),
        "case_classes": {name: sum(1 for case in CASES if case.case_class == name) for name in EXPECTED_CLASS_COUNTS},
        "families": {family: sorted(members) for family, members in EXPECTED_FAMILY_MEMBERS.items()},
        "cases": [case.as_dict() for case in CASES],
        "registration_interpretation": REGISTRATION_INTERPRETATION,
        "p5_coverage_rows": P5_COVERAGE_ROWS,
        "carried_open_gaps": list(CARRIED_OPEN_GAPS),
        "w8_new_open_gaps": list(W8_NEW_OPEN_GAPS),
        "validation_errors": validate_case_registration(),
    }


__all__ = [
    "AUTHORIZATION_BOUNDARY",
    "CASES",
    "CASE_BY_ID",
    "CASE_CLASS_ADVERSARIAL_PROBE",
    "CASE_CLASS_BACKEND_KILL",
    "CASE_CLASS_DETERMINISTIC",
    "CASE_CLASS_HARNESS_CONTROL",
    "CASE_CLASS_SUPPLEMENTARY_HOST",
    "CARRIED_OPEN_GAPS",
    "EXPECTED_CLASS_COUNTS",
    "EXPECTED_FAMILY_MEMBERS",
    "GOVERNING_PLAN",
    "GOVERNING_PLAN_SHA256",
    "MATRIX_API_VERSION",
    "MISS_COUNTER_KEYS",
    "P5_COVERAGE_ROWS",
    "P5_CONTROL_ONLY",
    "P5_EXCLUDED",
    "P5_EXCLUDED_POSITIVE_CONTROL",
    "P5_INCLUDED",
    "REGISTRATION_INTERPRETATION",
    "SEVEN_PART_FIELDS",
    "W1_COMMON_FIELDS",
    "W8_NEW_OPEN_GAPS",
    "CaseRegistration",
    "evaluate_case_evidence",
    "evaluate_matrix",
    "evidence_case_passed",
    "registry_summary",
    "required_field_problems",
    "validate_case_registration",
    "validate_fixture_references",
]
