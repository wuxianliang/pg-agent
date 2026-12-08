#!/usr/bin/env python3
"""Build canonical W9 Lane B machine-readable registers.

This generator is deliberately offline and source-indexed by Lane A. It writes
only generated artifacts under v26/w9/mapping/generated/.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from mappinglib import (
    artifact_ref,
    count_refs,
    find_repo_root,
    lane_a_baseline_refs,
    load_json,
    load_lane_a,
    sha256_file,
    utc_now,
    write_json,
)

W2F = "w2-20261205T030153Z-27505x711000"
W2R = "w2-20261205T030734Z-37372x945000"
W3F = "w3-20261205T065150Z-96589x299000"
W3H = "w3-20261205T065602Z-7313x989000"
W4F = "w4-20261205T203321Z-59514x324000"
W5F = "w5-20261206T055651Z-62778x419000"
W6F = "w6-20261206T183938Z-20241x904000"
INTF = "integration-20261207T152704Z-34454x617822"
W7F = "w7-20261207T190913Z-92515x722662"
W8F = "w8-20261208T052014Z-1478xfa7357"
W8BAD = "w8-20261208T043927Z-4553xb68411"

LANE_ORDER = {"w2": 0, "w3": 1, "w4": 2, "w5": 3, "w6": 4, "integration": 5, "w7": 6, "w8": 7}
FINAL_RUNS = {"w2": W2F, "w3": W3F, "w4": W4F, "w5": W5F, "w6": W6F, "integration": INTF, "w7": W7F, "w8": W8F}


def build() -> int:
    repo = find_repo_root()
    inventory, pins_doc, pin_by_path, run_by_id = load_lane_a(repo)
    generated = repo / "v26" / "w9" / "mapping" / "generated"

    def aref(path: str, evidence_class: str, role: str, **extra: Any) -> dict[str, Any]:
        extra.setdefault("role", role)
        extra.setdefault("evidence_class", evidence_class)
        return artifact_ref(pin_by_path, path, **extra)

    def summary_ref_for(run_id: str, evidence_class: str, role: str, **extra: Any) -> dict[str, Any]:
        run = run_by_id[run_id]
        if not run.get("summary_path"):
            raise ValueError(f"{run_id} has no summary path")
        return aref(run["summary_path"], evidence_class, role, run_id=run_id, **extra)

    def first_run_file(run_id: str, evidence_class: str, role: str, **extra: Any) -> dict[str, Any]:
        candidates = sorted(
            p["path"] for p in pin_by_path.values()
            if p.get("run_id") == run_id and p.get("entry_type") == "file" and p.get("availability") == "present"
        )
        if not candidates:
            raise ValueError(f"{run_id} has no present pinned file")
        return aref(candidates[0], evidence_class, role, run_id=run_id, **extra)

    def case(path: str, cls: str, role: str, ref_id: str, run_id: str, case_id: str, note: str, matrix_cell: str | None = None, executed: bool = True, review_cls: str | None = None) -> dict[str, Any]:
        return aref(
            path,
            cls,
            role,
            ref_id=ref_id,
            run_id=run_id,
            case_id=case_id,
            matrix_cell=matrix_cell or case_id,
            executed=executed,
            artifact_review_class=review_cls or cls,
            notes=note,
        )

    def matrix_summary(run_id: str, cls: str, role: str, ref_id: str, case_id: str, note: str, executed: bool = True, review_cls: str | None = None, matrix_cell: str | None = None) -> dict[str, Any]:
        ref = summary_ref_for(run_id, cls, role)
        ref.update({
            "ref_id": ref_id,
            "case_id": case_id,
            "matrix_cell": matrix_cell or case_id,
            "executed": executed,
            "artifact_review_class": review_cls or cls,
            "notes": note,
        })
        return ref

    w2root = f"v26/w2/evidence/{W2F}"
    w6root = f"v26/w6/evidence/{W6F}"
    introot = f"v26/integration/evidence/{INTF}/cases"
    w7root = f"v26/w7/evidence/{W7F}/cases"
    w8root = f"v26/w8/evidence/{W8F}/cases"

    w2red = [
        "w2-20261205T023710Z-52142x458000",
        "w2-20261205T023819Z-58731x833000",
        "w2-20261205T023944Z-63002x786000",
        "w2-20261205T024109Z-66824x118000",
        "w2-20261205T024206Z-69744x724000",
        "w2-20261205T024237Z-71345x914000",
    ]
    w3red = [
        "w3-20261205T052514Z-41722x696000", "w3-20261205T052739Z-45848x265000",
        "w3-20261205T053117Z-48525x372000", "w3-20261205T053423Z-53500x939000",
        "w3-20261205T053925Z-62700x524000", "w3-20261205T060513Z-5308x832000",
        "w3-20261205T060539Z-6539x210000", "w3-20261205T060613Z-7575x571000",
        "w3-20261205T060622Z-8200x513000", "w3-20261205T060937Z-14004x303000",
        "w3-20261205T061001Z-15033x621000", "w3-20261205T061219Z-21290x456000",
        "w3-20261205T061525Z-26339x493000", "w3-20261205T061601Z-28283x060000",
        "w3-20261205T062211Z-38831x839000", "w3-20261205T062302Z-41883x792000",
        "w3-20261205T063038Z-58445x468000", "w3-20261205T065006Z-94182x702000",
    ]
    w4red = [
        "w4-20261205T094330Z-13643x353000", "w4-20261205T094448Z-23803x178000",
        "w4-20261205T094525Z-25720x558000", "w4-20261205T094630Z-33217x461000",
        "w4-20261205T095123Z-67790x531000", "w4-20261205T095158Z-70208x459000",
        "w4-20261205T095244Z-74240x381000", "w4-20261205T101359Z-2952x325000",
        "w4-20261205T104323Z-12605x014000", "w4-20261205T105048Z-33534x273000",
        "w4-20261205T125151Z-81757x152000", "w4-20261205T125932Z-2603x136000",
        "w4-20261205T135323Z-41196x239000", "w4-20261205T140531Z-72855x495000",
        "w4-20261205T141521Z-82917x493000", "w4-20261205T165849Z-78643x235000",
    ]

    def red_refs(run_ids: list[str], prefix: str, prop: str) -> list[dict[str, Any]]:
        refs = []
        for idx, rid in enumerate(run_ids, 1):
            refs.append(summary_ref_for(
                rid, "E_counterevidence", "red_or_incomplete_superseded_run",
                ref_id=f"{prop}-CTR-{prefix}{idx:02d}",
                notes="Preserved negative/superseded run history; detailed disposition is in failure-register.json.",
            ))
        return refs

    controlled_categories = [
        "conditionally_feasible_spike_only",
        "feasible_spike_only",
        "insufficient_evidence",
        "not_feasible_observed_in_spike",
    ]

    rows = []

    rows.append({
        "row_id": "P1-EVIDENCE-ROW",
        "proposition": "P1",
        "proposition_scope": "guest runtime isolation/freshness only in zero-import offline spike environments; no production host imports, capabilities, callbacks, reentry, PostgreSQL executor, or production readiness conversion",
        "evidence_map_status": "mapped_for_adjudication_not_a_verdict",
        "controlled_verdict_categories": controlled_categories,
        "positive_evidence": [
            case(f"{w2root}/W2-POS-01.json", "B_direct_unreviewed", "positive_runtime", "P1-POS-001", W2F, "W2-POS-01", "Positive fresh Store/Instance zero-import execution evidence."),
            case(f"{w2root}/W2-04C.json", "B_direct_unreviewed", "positive_runtime", "P1-POS-002", W2F, "W2-04C", "Reference-level positive fresh-instance evidence across separate backend invocations; no inherited memory/global/table/handle markers."),
        ],
        "adversarial_evidence": [
            case(f"{w2root}/W2-ZI-01.json", "B_direct_unreviewed", "adversarial_runtime", "P1-ADV-001", W2F, "W2-ZI-01", "Nonzero-import guest artifact rejection control."),
            case(f"{w2root}/W2-01A.json", "B_direct_unreviewed", "adversarial_runtime", "P1-ADV-002", W2F, "W2-01A", "Artifact-source blob digest tamper rejected at the write-time constraint with catalog zero delta."),
            case(f"{w2root}/W2-01B.json", "B_direct_unreviewed", "adversarial_runtime", "P1-ADV-003", W2F, "W2-01B", "Artifact-source verification tamper stops before deserialize/guest entry and leaves receipt zero delta."),
            case(f"{w2root}/W2-02A.json", "B_direct_unreviewed", "adversarial_runtime", "P1-ADV-004", W2F, "W2-02A", "Artifact/build cwasm blob digest tamper rejected at the write-time constraint."),
            case(f"{w2root}/W2-02B.json", "B_direct_unreviewed", "adversarial_runtime", "P1-ADV-005", W2F, "W2-02B", "cwasm bytes verification tamper stops before deserialize/guest entry."),
            case(f"{w2root}/W2-02C.json", "B_direct_unreviewed", "adversarial_runtime", "P1-ADV-006", W2F, "W2-02C", "Attestation tamper rejected exactly at attestation_verify before deserialize/guest execution."),
            case(f"{w2root}/W2-03A.json", "B_direct_unreviewed", "adversarial_runtime", "P1-ADV-007", W2F, "W2-03A", "Build-coordinate tamper rejected exactly at build_coordinate_verify before deserialize/guest execution."),
            case(f"{w2root}/W2-03B.json", "B_direct_unreviewed", "adversarial_runtime", "P1-ADV-008", W2F, "W2-03B", "Second build-coordinate adversarial variant rejected before deserialize/guest execution."),
            case(f"{w2root}/W2-03C.json", "B_direct_unreviewed", "adversarial_runtime", "P1-ADV-009", W2F, "W2-03C", "Malformed/corrupt cwasm deserialize path fails closed before later phases."),
            case(f"{w2root}/W2-04A.json", "B_direct_unreviewed", "adversarial_runtime", "P1-ADV-010", W2F, "W2-04A", "Cross-step memory/global/table/handle freshness probes show no inherited markers in the candidate fresh path."),
            case(f"{w2root}/W2-04B.json", "B_direct_unreviewed", "adversarial_runtime", "P1-ADV-011", W2F, "W2-04B", "Cross-attempt freshness probes plus rollback zero-residual evidence show no inherited markers."),
            case(f"{w2root}/W2-04D.json", "B_direct_unreviewed", "adversarial_runtime", "P1-ADV-012", W2F, "W2-04D", "Known-reuse control distinguishes direct reuse from fresh-instance evidence."),
        ],
        "counterevidence": red_refs(w2red, "W2R", "P1") + [
            aref("docs/reviews/v26-integration-deviation-ledger-2026-12-07.md", "E_counterevidence", "open_negative_scope", ref_id="P1-CTR-INT-GAPS", notes="V26-INT-MISS-01/02 explicitly leave table/global semantic non-inheritance and deallocation/RSS evidence open."),
        ],
        "corroborating_evidence": [
            case(f"{introot}/V26-INT-P11-01.json", "D_corroborating", "corroborating_runtime", "P1-COR-001", INTF, "V26-INT-P11-01", "Offline adapter linear-memory freshness evidence.", review_cls="A_direct_reviewed"),
            case(f"{introot}/V26-INT-P12-01.json", "D_corroborating", "corroborating_runtime", "P1-COR-002", INTF, "V26-INT-P12-01", "Offline adapter reuse/freshness sequence evidence.", review_cls="A_direct_reviewed"),
            case(f"{introot}/V26-INT-KR01.json", "D_corroborating", "corroborating_control", "P1-COR-003", INTF, "V26-INT-KR01", "Known raw reuse control; not a fresh-instance pass.", review_cls="A_direct_reviewed"),
            case(f"{w7root}/W7-F01.json", "D_corroborating", "corroborating_runtime", "P1-COR-004", W7F, "W7-F01", "W7 fresh-instance/no residue composition control.", review_cls="A_direct_reviewed"),
            case(f"{w7root}/W7-F02.json", "D_corroborating", "corroborating_runtime", "P1-COR-005", W7F, "W7-F02", "W7 replay/freshness corroboration within host-mediated boundary.", review_cls="A_direct_reviewed"),
        ],
        "substitutions_and_missing_vectors": [
            {"id": "P1-MV-HOST-IMPORTS", "kind": "missing_vector", "status": "open", "affected_gap_ids": ["W6-MISS-04", "W9-MISS-05"], "explanation": "No real guest-visible host imports, capability propagation, callback firewall, reentry, or WASI shape is proven; W7 is explicitly host-mediated only.", "source_refs": [aref("v26/w7/README.md", "E_counterevidence", "boundary_statement", ref_id="P1-MV-HOST-IMPORTS-REF")]},
            {"id": "P1-MV-GLOBAL-TABLE-RSS", "kind": "missing_vector", "status": "open", "affected_gap_ids": ["V26-INT-MISS-01", "V26-INT-MISS-02"], "explanation": "WebAssembly-global/table semantic non-inheritance and independent deallocation/RSS evidence remain open.", "source_refs": [aref("docs/reviews/v26-integration-deviation-ledger-2026-12-07.md", "E_counterevidence", "gap_ledger", ref_id="P1-MV-INT-REF")]},
        ],
        "insufficiency_or_missing_side_explanation": "Positive and adversarial spike rows exist, but they are zero-import scratch/offline evidence only; missing host-import/capability/reentry/global-table/RSS vectors prevent production or broad-runtime inference.",
    })

    rows.append({
        "row_id": "P2-EVIDENCE-ROW",
        "proposition": "P2",
        "proposition_scope": "bounded execution/admission/fail-closed behavior in scratch PostgreSQL plus exact narrow offline re-proofs; W3 comparator green remains contested by unrepaired R01-R05",
        "evidence_map_status": "mapped_for_adjudication_not_a_verdict",
        "controlled_verdict_categories": controlled_categories,
        "positive_evidence": [
            matrix_summary(W3F, "C_contested", "positive_runtime", "P2-POS-001", "W3-01", "Guest trap N=30 loop typed guest_trap, no output, causal event order, fresh Store/Instance, and backend survival; comparator remains contested."),
            matrix_summary(W3F, "C_contested", "positive_runtime", "P2-POS-002", "W3-02A", "Protected ordinary PostgreSQL ERROR N=30 loop preserved source SQLSTATE 22012 and backend survival; comparator remains contested."),
            matrix_summary(W3F, "C_contested", "positive_runtime", "P2-POS-003", "W3-02B", "Outer PostgreSQL ERROR N=30 loop preserved raw SQLSTATE 38000 without typed-outcome laundering; comparator remains contested."),
            matrix_summary(W3F, "C_contested", "positive_runtime", "P2-POS-004", "W3-03A", "Explicit cancel N=30 loop hit the guest-active window with pre-trap checkpoint and backend survival; comparator remains contested."),
            matrix_summary(W3F, "C_contested", "positive_runtime", "P2-POS-005", "W3-03B", "Statement-timeout N=30 loop hit the controlled spike timeout window with raw 57014 and backend survival; comparator remains contested."),
        ],
        "adversarial_evidence": [
            matrix_summary(W3F, "C_contested", "adversarial_runtime", "P2-ADV-001", "W3-04A", "Missing/nonfinite fuel admission fail-closed before guest entry; R01 directly contests admission classification."),
            matrix_summary(W3F, "C_contested", "adversarial_runtime", "P2-ADV-002", "W3-04B", "Fuel exhaustion typed budget_exhausted with metering/fresh instance evidence; comparator remains contested."),
            matrix_summary(W3F, "C_contested", "adversarial_runtime", "P2-ADV-003", "W3-04C", "Invalid finite/nonfinite deadline admission fail-closed; hard wall-clock request remains missing and R04 contests timing accounting."),
            matrix_summary(W3F, "C_contested", "adversarial_runtime", "P2-ADV-004", "W3-04D", "Memory/table/input/output/serialization caps fail at the correct first stage typed budget_exhausted; comparator remains contested."),
            matrix_summary(W3F, "C_contested", "adversarial_runtime", "P2-ADV-005", "W3-04G", "Nested/reentry request shape remains closed in the frozen interface; this is a boundary control, not a host-import/reentry pass."),
        ],
        "counterevidence": [
            aref("docs/reviews/v26-w3-gate-defects-2026-12-05.md", "E_counterevidence", "unrepaired_comparator_defect_register", ref_id="P2-CTR-DEFECTS", notes="R01-R05 are unrepaired comparator defects; W3 final green is C_contested, not clean direct proof."),
            aref("v26/w3/handoff/w3-to-w7.json", "E_counterevidence", "handoff_provenance_mismatch", ref_id="P2-CTR-HANDOFF", notes="Handoff points at 065602 while README/conformance matrix cite 065150 as final; mismatch remains visible."),
        ] + red_refs(w3red, "W3R", "P2"),
        "corroborating_evidence": [
            case(f"{w7root}/W7-P01.json", "D_corroborating", "corroborating_runtime", "P2-COR-001", W7F, "W7-P01", "Exact mapped W7 zero-import success re-proof.", review_cls="A_direct_reviewed"),
            case(f"{w7root}/W7-P02.json", "D_corroborating", "corroborating_runtime", "P2-COR-002", W7F, "W7-P02", "Exact mapped W7 zero-import success re-proof.", review_cls="A_direct_reviewed"),
            case(f"{w7root}/W7-P14.json", "D_corroborating", "corroborating_runtime", "P2-COR-003", W7F, "W7-P14", "Exact mapped W7 budget fail-closed re-proof.", review_cls="A_direct_reviewed"),
            case(f"{w7root}/W7-P15.json", "D_corroborating", "corroborating_runtime", "P2-COR-004", W7F, "W7-P15", "Exact mapped W7 budget fail-closed re-proof.", review_cls="A_direct_reviewed"),
            case(f"{w7root}/W7-P16.json", "D_corroborating", "corroborating_runtime", "P2-COR-005", W7F, "W7-P16", "Exact mapped W7 guest-trap/fresh-instance re-proof.", review_cls="A_direct_reviewed"),
            case(f"{w7root}/W7-F03.json", "D_corroborating", "corroborating_runtime", "P2-COR-006", W7F, "W7-F03", "Exact mapped W7 guest-trap/fresh-instance re-proof.", review_cls="A_direct_reviewed"),
            case(f"{w7root}/W7-F04.json", "D_corroborating", "corroborating_runtime", "P2-COR-007", W7F, "W7-F04", "Exact mapped W7 backend-survival re-proof.", review_cls="A_direct_reviewed"),
            case(f"v26/w7/evidence/{W7F}/invalid-budget-preflight.json", "D_corroborating", "corroborating_runtime", "P2-COR-008", W7F, "W7-INVALID-BUDGET-PREFLIGHT", "Exact mapped invalid-budget pre-guest rejection re-proof.", review_cls="A_direct_reviewed"),
        ],
        "substitutions_and_missing_vectors": [
            {"id": "P2-SUB-W7-EXACT-REPROOF", "kind": "substitution", "status": "narrow_partial_only", "affected_gap_ids": ["W9-MISS-04"], "explanation": "W7 re-proves only the exact mapped behaviors listed in its README; it does not repair the W3 comparator or re-prove the whole W3 matrix.", "source_refs": [aref("v26/w7/README.md", "D_corroborating", "reproof_boundary", ref_id="P2-SUB-W7-REF")]},
            {"id": "P2-MV-PRODUCTION-BUDGETS", "kind": "missing_vector", "status": "open", "affected_gap_ids": ["W9-MISS-05"], "explanation": "Production epoch/hard wall-clock/nested/reentry/threaded-fiber budget semantics and production PostgreSQL executor integration remain outside the spike evidence.", "source_refs": [aref("docs/reviews/v26-w3-deviation-ledger-2026-12-05.md", "E_counterevidence", "gap_ledger", ref_id="P2-MV-W3-REF")]},
        ],
        "insufficiency_or_missing_side_explanation": "Positive and adversarial W3 rows exist but are C_contested; exact W7 corroboration is narrow and cannot repair R01-R05 or expand into production budget/executor claims.",
    })

    rows.append({
        "row_id": "P3-EVIDENCE-ROW",
        "proposition": "P3",
        "proposition_scope": "spike-level retirement/write-surface/authority-lock/inverse-drain behavior in scratch PostgreSQL and fake-external settlement fixtures; literal overlap remains a documented substitution/missing vector",
        "evidence_map_status": "mapped_for_adjudication_not_a_verdict",
        "controlled_verdict_categories": controlled_categories,
        "positive_evidence": [
            matrix_summary(W4F, "B_direct_unreviewed", "positive_runtime", "P3-POS-001", "W4-01", "Write-surface closure/no bypass writes passed in final repaired W4 run."),
            matrix_summary(W4F, "B_direct_unreviewed", "positive_runtime", "P3-POS-002", "W4-02", "Append drain-chain concurrent COMMIT schedule evidence passed in final repaired W4 run.", matrix_cell="append-vs-seal:COMMIT"),
            matrix_summary(W4F, "B_direct_unreviewed", "positive_runtime", "P3-POS-003", "W4-02", "Intent drain-chain concurrent COMMIT schedule evidence passed in final repaired W4 run.", matrix_cell="intent-vs-seal:COMMIT"),
            matrix_summary(W4F, "B_direct_unreviewed", "positive_runtime", "P3-POS-004", "W4-03", "Deterministic local inverse-error construct evidence passed in final repaired W4 run.", matrix_cell="deterministic_local_inverse_error"),
            matrix_summary(W5F, "B_direct_unreviewed", "positive_runtime", "P3-POS-005", "W5-01c-positive-current-owner", "Retirement inverse current-owner behavior passed in W5 final fake-external fixture."),
            matrix_summary(W5F, "B_direct_unreviewed", "positive_runtime", "P3-POS-006", "W5-02d-positive-exact-reclaim", "Exact reclaim inverse behavior passed in W5 final fixture."),
        ],
        "adversarial_evidence": [
            matrix_summary(W4F, "B_direct_unreviewed", "adversarial_runtime", "P3-ADV-001", "W4-01", "Unauthorized write-surface bypass probes executed in final repaired W4 run."),
            matrix_summary(W5F, "B_direct_unreviewed", "adversarial_runtime", "P3-ADV-002", "W5-01a-two-generation-stale", "Two-generation stale inverse adversarial behavior passed."),
            matrix_summary(W5F, "B_direct_unreviewed", "adversarial_runtime", "P3-ADV-003", "W5-02g-consumed-retry-adopt", "Exact-consumed retry/adopt adversarial behavior passed."),
            matrix_summary(W5F, "B_direct_unreviewed", "adversarial_runtime", "P3-ADV-004", "W5-02i-failed-resume-no-auto-retry", "Failed-resume/no-auto-retry adversarial behavior passed."),
            matrix_summary(W5F, "B_direct_unreviewed", "adversarial_runtime", "P3-ADV-005", "W5-02f-outer-abort-control", "Outer-abort zero-residue adversarial control passed."),
        ],
        "counterevidence": red_refs(w4red, "W4R", "P3") + [
            aref("docs/reviews/v26-w4-deviation-ledger-2026-12-05.md", "E_counterevidence", "literal_overlap_open_gap", ref_id="P3-CTR-W4-OVERLAP", notes="Literal holder×seal overlap remains W4-MISS-17/18; drain-chain evidence is substitution, not direct overlap closure."),
        ],
        "corroborating_evidence": [
            case(f"{w8root}/W8W-06-k0.json", "D_corroborating", "corroborating_runtime", "P3-COR-001", W8F, "W8W-06-k0", "Transaction-boundary idempotency/recovery corroboration for retirement-chain shape.", review_cls="A_direct_reviewed"),
            case(f"{w8root}/W8W-07-k3.json", "D_corroborating", "corroborating_runtime", "P3-COR-002", W8F, "W8W-07-k3", "Post-crash retry/adopt recovery corroboration.", review_cls="A_direct_reviewed"),
        ],
        "substitutions_and_missing_vectors": [
            {"id": "P3-SUB-W4-DRAIN-CHAIN", "kind": "substitution", "status": "adjudicated_spike_substitution_not_literal_closure", "affected_gap_ids": ["W4-MISS-17", "W4-MISS-18"], "explanation": "Adjudicated runtime holder → transition_unloading drain → seal chain substitutes for literal successful holder×seal overlap at spike level only.", "source_refs": [aref("docs/reviews/v26-w4-oracle-adjudication-2026-12-05.md", "F_context", "oracle_adjudication", ref_id="P3-SUB-W4-REF")]},
            {"id": "P3-MV-PRODUCTION-COMPENSATION", "kind": "missing_vector", "status": "open", "affected_gap_ids": ["W8-MISS-03", "W9-MISS-05"], "explanation": "W5 uses fake external settlement and W8 inverse/settlement semantics are fixture-constructed; no production compensation execution is proven.", "source_refs": [aref("docs/reviews/v26-w8-deviation-ledger-2026-12-08.md", "E_counterevidence", "gap_ledger", ref_id="P3-MV-W8-REF")]},
        ],
        "insufficiency_or_missing_side_explanation": "Positive/adversarial spike rows exist, but literal overlap is not directly closed and production compensation/roles/schema/isolation/retention semantics remain missing.",
    })

    rows.append({
        "row_id": "P4-EVIDENCE-ROW",
        "proposition": "P4",
        "proposition_scope": "C17 and C++20 language surfaces sharing a zero-import step ABI in one wasmtime Engine instance only; independent compiler/toolchain ecosystem diversity is not closed",
        "evidence_map_status": "mapped_for_adjudication_not_a_verdict",
        "controlled_verdict_categories": controlled_categories,
        "positive_evidence": [
            case(f"{w6root}/W6-CORPUS-C01-c17.json", "B_direct_unreviewed", "positive_runtime", "P4-POS-001", W6F, "W6-CORPUS-C01", "C17 artifact variant of exact corpus case W6-CORPUS-C01 passed."),
            case(f"{w6root}/W6-CORPUS-C01-cpp20.json", "B_direct_unreviewed", "positive_runtime", "P4-POS-002", W6F, "W6-CORPUS-C01", "C++20 artifact variant of exact corpus case W6-CORPUS-C01 passed."),
            matrix_summary(W6F, "B_direct_unreviewed", "positive_runtime", "P4-POS-003", "same_engine_primary", "Control/global hard cell same_engine_primary passed in final W6 run."),
        ],
        "adversarial_evidence": [
            case(f"{w6root}/W6-ABI-V01-GH.json", "B_direct_unreviewed", "adversarial_runtime", "P4-ADV-001", W6F, "W6-ABI-V01-GH", "ABI negative/variant control executed."),
            case(f"{w6root}/W6-ABI-V01-HG.json", "B_direct_unreviewed", "adversarial_runtime", "P4-ADV-002", W6F, "W6-ABI-V01-HG", "ABI negative/variant control executed."),
            case(f"{w6root}/W6-ABI-XP01.json", "B_direct_unreviewed", "adversarial_runtime", "P4-ADV-003", W6F, "W6-ABI-XP01", "Cross-product ABI adversarial control executed."),
            case(f"{w6root}/W6-SEM-01.json", "B_direct_unreviewed", "adversarial_runtime", "P4-ADV-004", W6F, "W6-SEM-01", "Semantic-negative control executed."),
        ],
        "counterevidence": [
            aref("v26/w6/evidence/w6-20261206T152452Z-6251x342000/W6-ABI-V01-GH.json", "E_counterevidence", "incomplete_superseded_run", ref_id="P4-CTR-W6-INCOMPLETE", run_id="w6-20261206T152452Z-6251x342000", notes="Serialization/crash-incomplete superseded W6 run; final green does not erase the negative process history."),
            aref("docs/reviews/v26-w6-deviation-ledger-2026-12-06.md", "E_counterevidence", "toolchain_independence_open_gap", ref_id="P4-CTR-W6-MISS09", notes="W6-MISS-09 remains open: C/C++ are same LLVM/Clang family and cannot close P4 independence."),
        ],
        "corroborating_evidence": [
            case(f"{introot}/V26-INT-P01.json", "D_corroborating", "corroborating_runtime", "P4-COR-001", INTF, "V26-INT-P01", "Offline adapter accepted execution using W6 artifacts/ABI ordering.", review_cls="A_direct_reviewed"),
            case(f"{introot}/V26-INT-L04.json", "D_corroborating", "corroborating_control", "P4-COR-002", INTF, "V26-INT-L04", "Stage-specific ABI/load control corroborates W6 byte/ABI/cwasm ordering.", review_cls="A_direct_reviewed"),
            case(f"{w7root}/W7-P01.json", "D_corroborating", "corroborating_runtime", "P4-COR-003", W7F, "W7-P01", "Host-mediated dual-language composition positive corroboration only.", review_cls="A_direct_reviewed"),
            case(f"{w7root}/W7-P02.json", "D_corroborating", "corroborating_runtime", "P4-COR-004", W7F, "W7-P02", "Host-mediated dual-language composition positive corroboration only.", review_cls="A_direct_reviewed"),
        ],
        "substitutions_and_missing_vectors": [
            {"id": "P4-MV-INDEPENDENT-TOOLCHAIN", "kind": "missing_vector", "status": "open", "affected_gap_ids": ["W6-MISS-05", "W6-MISS-09"], "explanation": "C17/C++20 evidence supports two language surfaces but not genuinely independent compiler ecosystems or other frontends.", "source_refs": [aref("docs/reviews/v26-w6-deviation-ledger-2026-12-06.md", "E_counterevidence", "gap_ledger", ref_id="P4-MV-W6-REF")]},
        ],
        "insufficiency_or_missing_side_explanation": "Positive/adversarial ABI/body evidence exists, but toolchain independence is explicitly open; spike evidence cannot be widened to multi-ecosystem feasibility.",
    })

    rows.append({
        "row_id": "P5-EVIDENCE-ROW",
        "proposition": "P5",
        "proposition_scope": "PostgreSQL transaction-boundary crash recovery only in single-backend/single-postmaster scratch matrix; no in-backend wasm executor or production compensation execution",
        "evidence_map_status": "mapped_for_adjudication_not_a_verdict",
        "controlled_verdict_categories": controlled_categories,
        "p5_contributor_accounting": {
            "source_ref": aref("v26/w8/README.md", "F_context", "w8_matrix_inventory", ref_id="P5-ACCOUNTING-README"),
            "backend_kill_cases": ["W8W-00", "W8W-00B", "W8W-01", "W8W-02", "W8W-05", "W8W-06-k0", "W8W-06-k1", "W8W-06-k2", "W8W-07-k3", "W8W-09a", "W8W-10-m1", "W8W-10-m2", "W8W-10-m3"],
            "deterministic_no_backend_kill_cases": ["W8W-02C", "W8W-03", "W8W-04", "W8W-07-positive", "W8W-08", "W8W-09b"],
            "adversarial_probe_cases": ["W8W-06-k0-out-of-order", "W8W-06-k1-duplicate", "W8W-06-k1-out-of-order", "W8W-06-k2-duplicate"],
            "explicitly_not_minimum_p5_evidence": ["W8W-04", "W8W-11", "W8-CLI01..04", "W8-W01..04"],
            "accounting_rule": "W8W-04 is positive control but excluded from P5 row accounting; W8W-11 is supplementary host-process evidence only; CLI/writer controls are control-only and never P5 evidence.",
        },
        "w8_commit_branch_inspection": {
            "final_run_id": W8F,
            "commit_in_flight_committed_branch_hit": False,
            "observed_branch": "rolled_back_zero_row_followed_by_explicit_retry",
            "evidence_bearing_hit_identity": "W8W-02-hit1",
            "exact_json_pointers": {
                "branch": "/recovery/branch",
                "hit_identity": "/injection/hit_clone_id",
                "first_hit_effect_rows": "/runtime/hit_attempt_records/0/effect_rows",
            },
            "observed_values": {"branch": "rolled_back_zero_rows", "hit_identity": "W8W-02-hit1", "first_hit_effect_rows": 0},
            "evidence_refs": [case(f"{w8root}/W8W-02.json", "E_counterevidence", "commit_branch_inspection", "P5-COMMIT-INSPECT-REF", W8F, "W8W-02", "Final W8W-02 artifact; committed in-flight branch was not hit/controlled.", review_cls="A_direct_reviewed")],
            "preservation_rule": "Lane D/E must carry false or indeterminate only; never infer true from PASS.",
        },
        "positive_evidence": [
            case(f"{w8root}/W8W-03.json", "A_direct_reviewed", "positive_runtime", "P5-POS-001", W8F, "W8W-03", "Deterministic no-backend-kill positive boundary/recovery case in final W8 matrix."),
            case(f"{w8root}/W8W-07-positive.json", "A_direct_reviewed", "positive_runtime", "P5-POS-002", W8F, "W8W-07-positive", "Separate positive control in the exact W8W-07 family."),
            case(f"{w8root}/W8W-08.json", "A_direct_reviewed", "positive_runtime", "P5-POS-003", W8F, "W8W-08", "Deterministic no-backend-kill recovery-chain positive case in final W8 matrix."),
            case(f"{w8root}/W8W-09b.json", "A_direct_reviewed", "positive_runtime", "P5-POS-004", W8F, "W8W-09b", "Deterministic no-backend-kill positive counterpart in final W8 matrix."),
        ],
        "adversarial_evidence": [
            case(f"{w8root}/W8W-00.json", "A_direct_reviewed", "adversarial_runtime", "P5-ADV-001", W8F, "W8W-00", "Backend-kill crash/recovery adversarial case."),
            case(f"{w8root}/W8W-01.json", "A_direct_reviewed", "adversarial_runtime", "P5-ADV-002", W8F, "W8W-01", "Backend-kill crash/recovery adversarial case."),
            case(f"{w8root}/W8W-02.json", "A_direct_reviewed", "adversarial_runtime", "P5-ADV-003", W8F, "W8W-02", "COMMIT-in-flight kill/crash probe; final run observed rolled-back/zero-row branch only."),
            case(f"{w8root}/W8W-05.json", "A_direct_reviewed", "adversarial_runtime", "P5-ADV-004", W8F, "W8W-05", "Backend-kill crash/recovery adversarial case."),
            case(f"{w8root}/W8W-06-k0.json", "A_direct_reviewed", "adversarial_runtime", "P5-ADV-005", W8F, "W8W-06-k0", "Idempotency key k0 crash/replay adversarial case."),
            case(f"{w8root}/W8W-06-k1.json", "A_direct_reviewed", "adversarial_runtime", "P5-ADV-006", W8F, "W8W-06-k1", "Idempotency key k1 crash/replay adversarial case."),
            case(f"{w8root}/W8W-06-k2.json", "A_direct_reviewed", "adversarial_runtime", "P5-ADV-007", W8F, "W8W-06-k2", "Idempotency key k2 crash/replay adversarial case."),
            case(f"{w8root}/W8W-07-k3.json", "A_direct_reviewed", "adversarial_runtime", "P5-ADV-008", W8F, "W8W-07-k3", "Terminal idempotency key k3 backend-kill adversarial case."),
            case(f"{w8root}/W8W-09a.json", "A_direct_reviewed", "adversarial_runtime", "P5-ADV-009", W8F, "W8W-09a", "Backend-kill/crash-window adversarial case."),
            case(f"{w8root}/W8W-10-m1.json", "A_direct_reviewed", "adversarial_runtime", "P5-ADV-010", W8F, "W8W-10-m1", "Backend-kill crash/recovery iteration m1."),
            case(f"{w8root}/W8W-06-k0-out-of-order.json", "A_direct_reviewed", "adversarial_runtime", "P5-ADV-011", W8F, "W8W-06-k0-out-of-order", "Out-of-order adversarial probe for k0."),
            case(f"{w8root}/W8W-06-k1-duplicate.json", "A_direct_reviewed", "adversarial_runtime", "P5-ADV-012", W8F, "W8W-06-k1-duplicate", "Duplicate adversarial probe for k1."),
        ],
        "counterevidence": [
            summary_ref_for(W8BAD, "E_counterevidence", "fail_reviewed_superseded_run", ref_id="P5-CTR-W8-PRIOR", notes="Prior gate-green-looking run was FAIL-reviewed because W8W-02 crash pod was missing and W1 multiset/target_delta semantics were malformed."),
            aref("docs/reviews/v26-w8-deviation-ledger-2026-12-08.md", "E_counterevidence", "commit_branch_missing_probe", ref_id="P5-CTR-W8-COMMIT", notes="COMMIT-in-flight committed branch was not controlled or observed in the final run; rolled-back/zero-row branch only."),
        ],
        "corroborating_evidence": [
            matrix_summary(W5F, "D_corroborating", "corroborating_runtime", "P5-COR-001", "W5-CS-07-unknown-reconcile-original", "W5 unknown-after-crash reconcile corroboration.", review_cls="B_direct_unreviewed"),
            matrix_summary(W5F, "D_corroborating", "corroborating_runtime", "P5-COR-002", "W5-CS-08-settle-response-lost-adopt", "W5 settle-response-lost/adopt recovery corroboration.", review_cls="B_direct_unreviewed"),
            matrix_summary(W4F, "D_corroborating", "corroborating_runtime", "P5-COR-003", "W4-02", "Inverse-consumer COMMIT drain-chain ordering corroboration.", review_cls="B_direct_unreviewed", matrix_cell="inverse-consumers:COMMIT"),
        ],
        "substitutions_and_missing_vectors": [
            {"id": "P5-MV-COMMIT-COMMITTED-BRANCH", "kind": "missing_vector", "status": "missing_probe_confirmed", "affected_gap_ids": ["W8-MISS-02"], "explanation": "Final W8 run observed only the rolled-back/zero-row COMMIT-in-flight branch followed by explicit retry; the committed in-flight branch was not hit/controlled. commit_in_flight_committed_branch_hit is false/indeterminate, never true by inference.", "source_refs": [case(f"{w8root}/W8W-02.json", "E_counterevidence", "missing_probe_evidence", "P5-MV-COMMIT-REF", W8F, "W8W-02", "Exact final W8W-02 case artifact establishing the branch limitation.")]},
            {"id": "P5-MV-IN-BACKEND-EXECUTOR", "kind": "missing_vector", "status": "open", "affected_gap_ids": ["W8-MISS-01", "W8-MISS-03", "W8-MISS-04", "W9-MISS-05"], "explanation": "No in-backend wasm executor, production compensation execution, or concurrent multi-connection whole-cluster crash matrix is proven.", "source_refs": [aref("docs/reviews/v26-w8-deviation-ledger-2026-12-08.md", "E_counterevidence", "gap_ledger", ref_id="P5-MV-W8-REF")]},
        ],
        "insufficiency_or_missing_side_explanation": "Positive and adversarial transaction-boundary rows exist and are reviewed, but the COMMIT-in-flight committed branch is a confirmed missing probe and broader executor/production crash semantics remain open.",
    })

    evidence_map = {
        "schema_version": "v26-w9-lane-b-evidence-map-v1",
        "lane": "v26-w9-lane-b",
        "generated_utc": utc_now(),
        "authorization_boundary": "offline_document_evidence_adjudication_only_not_production_not_implementation_authorization",
        "evidence_class_controlled_vocabulary": [
            "A_direct_reviewed", "B_direct_unreviewed", "C_contested", "D_corroborating", "E_counterevidence", "F_context",
        ],
        "lane_a_baselines": lane_a_baseline_refs(repo),
        "propositions": rows,
        "non_production_conversion_rule": "Spike evidence is never converted into production readiness. Categories are controlled but deliberately unassigned in this Lane B artifact.",
    }

    # Failure/contradiction register: first-class coverage of all Lane A run directories.
    entries: list[dict[str, Any]] = []
    pins_by_run: dict[str, list[dict[str, Any]]] = {}
    for p in pin_by_path.values():
        if p.get("run_id"):
            pins_by_run.setdefault(p["run_id"], []).append(p)

    def run_source_ref(run: dict[str, Any]) -> dict[str, Any]:
        rid = run["run_id"]
        if run.get("summary_path"):
            return aref(run["summary_path"], "F_context", "run_summary_source", run_id=rid)
        return first_run_file(rid, "F_context", "run_artifact_source")

    def final_ref_for(lane: str) -> dict[str, Any]:
        return summary_ref_for(FINAL_RUNS[lane], "F_context", "final_evidence_reference")

    final_limitations = {
        W2F: ("missing_probe", "missing", "accepted_scope_limit", ["P1"], "Final W2 is direct but has no separate independent implementation review and proves only zero-import scratch freshness, not production host imports/capabilities/reentry or production artifact policy."),
        W2R: ("missing_probe", "missing", "accepted_scope_limit", ["P1"], "Independent W2 rerun corroborates freshness but remains direct unreviewed zero-import spike evidence with production vectors absent."),
        W3F: ("known_defect", "contested", "open_contradiction", ["P2"], "Final W3 green remains contested because comparator defects R01-R05 are unrepaired; handoff provenance mismatch also remains visible."),
        W3H: ("known_defect", "contested", "open_contradiction", ["P2"], "Handoff-pointed W3 rerun is provenance-mismatched relative to the final-run README/matrix/ledger citation and cannot repair comparator defects."),
        W4F: ("missing_probe", "missing", "open_limitation", ["P3"], "Final W4 green is repaired direct evidence, but literal holder×seal overlap W4-MISS-17/18 was never directly closed and remains open beneath adjudicated drain-chain substitution."),
        W5F: ("missing_probe", "missing", "accepted_scope_limit", ["P3", "P5"], "Final W5 uses fake external settlement/scratch PostgreSQL and has no independent implementation-review artifact; production provider/network/compensation semantics remain outside scope."),
        W6F: ("missing_probe", "missing", "open_limitation", ["P4"], "Final W6 supports two language surfaces but W6-MISS-09 independent compiler/toolchain ecosystem diversity remains open."),
        INTF: ("missing_probe", "missing", "accepted_scope_limit", ["P1", "P2", "P4"], "Final integration is a reviewed offline adapter observation spike only; it cannot prove PostgreSQL executor/catalog/trust-chain integration or close its carried gaps."),
        W7F: ("missing_probe", "missing", "accepted_scope_limit", ["P1", "P2", "P4"], "Final W7 is reviewed host-mediated composition only; real host imports, capabilities, callbacks, reentry, nonzero nesting, and host SQL budgets remain outside scope."),
        W8F: ("missing_probe", "missing", "open_limitation", ["P5"], "Final W8 observed only rolled-back/zero-row COMMIT-in-flight behavior; committed in-flight branch was not hit/controlled and no in-backend wasm executor exists."),
    }

    runs_sorted = sorted(inventory["runs"], key=lambda r: (LANE_ORDER.get(r["lane"], 99), r["run_id"]))
    for idx, run in enumerate(runs_sorted, 1):
        rid = run["run_id"]
        lane = run["lane"]
        hint = run.get("run_status_hint") or "unclassified"
        counts = run.get("summary_counts") or {}
        result = run.get("summary_result")
        fail_count = counts.get("fail", counts.get("failed", 0)) or 0
        missing_count = counts.get("missing", counts.get("missing_cases", 0)) or 0

        if hint == "fail_reviewed_superseded":
            kind, observed, disposition = "fail_review", "fail", "closed_by_repair"
            impact = ["P5"] if lane == "w8" else ["P1", "P2", "P4"]
            notes = "Superseded run remains visible as fail-reviewed counterevidence even where superficial raw result fields looked green; final reviewed remediation does not rewrite this history."
        elif hint in {"red_or_incomplete_superseded", "incomplete_superseded"}:
            kind = "red_run"
            disposition = "open_contradiction" if lane == "w3" else "closed_by_repair"
            observed = "fail" if fail_count or (isinstance(result, str) and "FAIL" in result.upper()) else "incomplete"
            impact = {"w2": ["P1"], "w3": ["P2"], "w4": ["P3"], "w6": ["P4"], "integration": ["P1", "P2", "P4"], "w7": ["P1", "P2"], "w8": ["P5"]}.get(lane, [])
            if lane == "w3":
                notes = "Superseded red/incomplete W3 history remains open as contradiction-weighted counterevidence because the later green is C_contested by unrepaired R01-R05; it is not recorded as confidently repaired."
            else:
                notes = "Superseded red/incomplete run history preserved as counterevidence. Closure here means superseded by later final evidence only; it is not a positive inference about broader production scope."
        elif rid in final_limitations:
            kind, observed, disposition, impact, notes = final_limitations[rid]
        elif hint == "additional_local_evidence_unclassified":
            kind, observed, disposition = "known_defect", "incomplete", "accepted_scope_limit"
            impact = ["P4"]
            notes = "Local coordinator validation/spot-check artifact is explicitly not a gate, not a lane narrow test, and not authoritative evidence; represented so Lane A's discovered run directory is not silently dropped."
        elif hint in {"superseded_intermediate_green", "independent_rerun", "handoff_pointed_rerun"}:
            kind, observed, disposition = "known_defect", "incomplete", "accepted_scope_limit"
            impact = {"w2": ["P1"], "w3": ["P2"], "w4": ["P3"]}.get(lane, [])
            notes = "Superseded/non-authoritative green or rerun history is represented as an evidentiary coverage limitation, not as a runtime failure and not as independent final proof."
        else:
            kind, observed, disposition = "known_defect", "incomplete", "accepted_scope_limit"
            impact = []
            notes = "Unclassified Lane A run represented conservatively as non-authoritative evidence; no positive inference is made."

        source = run_source_ref(run)
        source.update({"evidence_class": "E_counterevidence" if kind in {"red_run", "fail_review"} else "F_context"})
        entry = {
            "id": f"FR-{idx:03d}",
            "kind": kind,
            "lane_or_gate": lane,
            "run_id": rid,
            "artifact_path": source["path"],
            "case_or_matrix_cell": None,
            "observed_status": observed,
            "disposition": disposition,
            "impact_on_P1_P5": impact,
            "repair_or_final_evidence_refs": [] if rid in FINAL_RUNS.values() or rid in {W2R, W3H} else [final_ref_for(lane)],
            "source_refs": [source],
            "notes": notes + f" Lane A status hint={hint}; summary_result={result!r}; fail_count={fail_count}; missing_count={missing_count}.",
            "run_coverage_status_hint": hint,
            "summary_result": result,
            "summary_counts": counts,
        }
        entries.append(entry)

    def add_fr(kind: str, lane: str, observed: str, disposition: str, impact: list[str], refs: list[dict[str, Any]], notes: str, run_id: str | None = None, cell: str | None = None) -> None:
        idx = len(entries) + 1
        entries.append({
            "id": f"FR-{idx:03d}",
            "kind": kind,
            "lane_or_gate": lane,
            "run_id": run_id,
            "artifact_path": refs[0]["path"],
            "case_or_matrix_cell": cell,
            "observed_status": observed,
            "disposition": disposition,
            "impact_on_P1_P5": impact,
            "repair_or_final_evidence_refs": [],
            "source_refs": refs,
            "notes": notes,
        })

    add_fr("missing_probe", "w2", "missing", "open_limitation", ["P1"], [aref("v26/w2/handoff", "E_counterevidence", "missing_lane_handoff_root")], "Lane A inventory records v26/w2/handoff as a missing protected lane-handoff root; W2/W3 process-history documentation remains incomplete even where local evidence directories exist.")
    w3def = aref("docs/reviews/v26-w3-gate-defects-2026-12-05.md", "E_counterevidence", "unrepaired_comparator_defects")
    for n, desc in [
        ("R01", "any !result.ok counted as admission fail-closed"),
        ("R02", "install cache verifies only source_digest, not artifact sha256/bytes"),
        ("R03", "scratch PostgreSQL stop/close failures do not make gate red"),
        ("R04", "invalid-timing documents skipped and attempt ceiling off by one"),
        ("R05", "SQL surface does not validate/qualify schema"),
    ]:
        add_fr("known_defect", "w3", "contested", "open_contradiction", ["P2"], [w3def], f"Unrepaired W3 comparator defect {n}: {desc}. Final green is contested and cannot be laundered into a clean pass.", run_id=W3F)
    add_fr("unresolved_contradiction", "w3", "contested", "open_contradiction", ["P2"], [aref("docs/reviews/v26-w3-conformance-matrix-2026-12-05.md", "E_counterevidence", "final_run_citation"), aref("v26/w3/handoff/w3-to-w7.json", "E_counterevidence", "handoff_run_citation")], "README/matrix/ledger cite final run 065150 while w3-to-w7 handoff points at 065602; provenance mismatch remains unresolved.", run_id=W3H)
    add_fr("missing_probe", "w4", "missing", "open_limitation", ["P3"], [aref("docs/reviews/v26-w4-deviation-ledger-2026-12-05.md", "E_counterevidence", "literal_overlap_gap")], "Literal successful holder×seal overlap W4-MISS-17/18 remains open; adjudicated drain-chain substitution is not direct closure.", run_id=W4F, cell="W4-MISS-17/18")
    add_fr("missing_probe", "w6", "missing", "open_limitation", ["P4"], [aref("docs/reviews/v26-w6-deviation-ledger-2026-12-06.md", "E_counterevidence", "toolchain_gap")], "Independent compiler/toolchain ecosystem evidence is absent; C17/C++20 share LLVM/Clang family.", run_id=W6F, cell="W6-MISS-09")
    add_fr("missing_probe", "integration", "missing", "accepted_scope_limit", ["P1", "P2", "P4"], [aref("docs/reviews/v26-integration-deviation-ledger-2026-12-07.md", "E_counterevidence", "offline_boundary")], "Offline integration cannot prove PostgreSQL executor/catalog/trust-chain integration; it corroborates adapter shape only.", run_id=INTF)
    add_fr("missing_probe", "w7", "missing", "accepted_scope_limit", ["P1", "P2", "P4"], [aref("v26/w7/README.md", "E_counterevidence", "host_mediated_boundary")], "W7 composition is host-mediated only; it is not evidence for real host imports, capabilities, callbacks, or reentry.", run_id=W7F)
    add_fr("missing_probe", "w8", "missing", "open_limitation", ["P5"], [aref(f"{w8root}/W8W-02.json", "E_counterevidence", "commit_branch_missing_probe", run_id=W8F, case_id="W8W-02"), aref("docs/reviews/v26-w8-deviation-ledger-2026-12-08.md", "E_counterevidence", "gap_ledger")], "Final W8 COMMIT-in-flight probe observed only rolled-back/zero-row branch followed by explicit retry; committed branch was not hit/controlled.", run_id=W8F, cell="W8W-02")

    failure_register = {
        "schema_version": "v26-w9-lane-b-failure-register-v1",
        "lane": "v26-w9-lane-b",
        "generated_utc": utc_now(),
        "authorization_boundary": "offline_document_evidence_adjudication_only_not_production",
        "register_semantics": "All 69 Lane A run directories are represented. Entries for green/non-authoritative runs are evidentiary limitations/coverage markers, not allegations of runtime failure. Red/fail-reviewed history remains visible even when raw result fields looked green.",
        "controlled_vocabulary": {
            "kind": ["fail_review", "known_defect", "missing_probe", "red_run", "stop_condition", "unresolved_contradiction"],
            "observed_status": ["contested", "fail", "incomplete", "missing", "red"],
            "disposition": ["accepted_scope_limit", "closed_by_repair", "open_contradiction", "open_limitation", "stop_condition_active"],
        },
        "entries": entries,
    }

    # Open-gap registry. Quotes are exact source rows/sentences, not paraphrases.
    def gap(gid: str, status: str, meaning: str, quote: str, source_path: str, carried_from: str, impacts: list[str], extra: dict[str, Any] | None = None) -> dict[str, Any]:
        out = {
            "id": gid,
            "status": status,
            "non_closed": True,
            "meaning": meaning,
            "canonical_quote": quote,
            "source_refs": [aref(source_path, "E_counterevidence", "canonical_gap_source")],
            "carried_from": carried_from,
            "affected_propositions": impacts,
            "closure_rule": "must not be treated as closed or converted into a pass in W9; formal-version/owner action required where noted",
        }
        if extra:
            out.update(extra)
        return out

    gaps: list[dict[str, Any]] = []
    w6q = {
        2: "| `W6-MISS-02` | clang `producers` custom section 是否区分 C17/C++20（只作 corroborating signal） | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |",
        3: "| `W6-MISS-03` | PostgreSQL catalog/executor integration | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |",
        4: "| `W6-MISS-04` | host imports / handwritten glue with host imports | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |",
        5: "| `W6-MISS-05` | other frontends / independent compiler ecosystems | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |",
        6: "| `W6-MISS-06` | performance/latency | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |",
        7: "| `W6-MISS-07` | C++ runtime features（exceptions/RTTI/libc++/threads/static constructors） | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |",
        8: "| `W6-MISS-08` | production canonical engine fingerprint inputs | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |",
        9: "| `W6-MISS-09` | P4 toolchain independence（C/C++ 同属 LLVM/Clang family） | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |",
    }
    w6mean = {
        2: "clang producers metadata does not distinguish C17/C++20 and is only a corroborating signal",
        3: "PostgreSQL catalog/executor integration absent",
        4: "host imports / handwritten host-import glue absent",
        5: "other frontends and independent compiler ecosystems absent",
        6: "performance/latency evidence absent",
        7: "full C++ runtime features absent",
        8: "production canonical engine fingerprint inputs absent",
        9: "P4 toolchain independence absent because C/C++ share LLVM/Clang family",
    }
    w6impact = {2: ["P4"], 3: ["P1", "P2", "P4"], 4: ["P1"], 5: ["P4"], 6: ["P2", "P4"], 7: ["P4"], 8: ["P4"], 9: ["P4"]}
    for i in range(2, 10):
        gaps.append(gap(f"W6-MISS-{i:02d}", "open_carried", w6mean[i], w6q[i], "docs/reviews/v26-w6-deviation-ledger-2026-12-06.md", "W6", w6impact[i]))

    intq = {
        1: "| `V26-INT-MISS-01` | OPEN | WebAssembly-global and table-content semantic non-inheritance probes are absent; linear-memory evidence does not close them. |",
        2: "| `V26-INT-MISS-02` | OPEN | Independent instance-deallocation/RSS evidence is absent. |",
        3: "| `V26-INT-MISS-03` | OPEN | Diagnostic-envelope serialization accounting remains incomplete; the local exemption is recorded rather than hidden. |",
        4: "| `V26-INT-MISS-04` | OPEN | Crash-time complete-summary/transactional multi-file evidence hardening is not claimed; partial/crashed runs are INCOMPLETE/non-PASS. |",
        5: "| `V26-INT-MISS-05` | OPEN DEVIATION | Owner-authorized wasmtime 44.0.0 post-trap re-entry semantics: KR03 proves re-entry refusal, impossible raw reuse controls KR04-KR06 are removed, and adapter-level branch evidence is carried by P14/P15. |",
    }
    intmean = {
        1: "global/table-content semantic non-inheritance probes absent",
        2: "independent instance-deallocation/RSS evidence absent",
        3: "diagnostic-envelope serialization accounting incomplete",
        4: "crash-time complete-summary/transactional multi-file evidence hardening not closed",
        5: "wasmtime post-trap re-entry semantic deviation remains open",
    }
    for i in range(1, 6):
        status = "partially_advanced_not_closed" if i == 4 else "open_carried"
        gaps.append(gap(f"V26-INT-MISS-{i:02d}", status, intmean[i], intq[i], "docs/reviews/v26-integration-deviation-ledger-2026-12-07.md", "offline integration", ["P1", "P2"]))

    w8q = {
        1: "| `W8-MISS-01` | OPEN | no in-backend wasm executor exists; W8 proves PostgreSQL transaction-boundary crash recovery only |",
        2: "| `W8-MISS-02` | OPEN | COMMIT-in-flight committed-vs-rolled-back branch is not controllable; this run observed rolled-back/zero-row branch followed by explicit retry |",
        3: "| `W8-MISS-03` | OPEN | inverse/settlement/intent/fake-send semantics are fixture-constructed, not production compensation execution |",
        4: "| `W8-MISS-04` | OPEN | single backend/single postmaster scratch matrix, not concurrent multi-connection crash matrix |",
    }
    w8mean = {
        1: "no in-backend wasm executor; transaction-boundary recovery only",
        2: "COMMIT-in-flight committed branch not controlled; final run observed rolled-back/zero-row branch only",
        3: "inverse/settlement/intent/fake-send semantics are fixture-constructed",
        4: "single backend/postmaster scratch matrix only",
    }
    for i in range(1, 5):
        status = "missing_probe_confirmed" if i == 2 else "open_carried"
        extra = None
        if i == 2:
            extra = {
                "inspection_result": {
                    "final_run_id": W8F,
                    "commit_in_flight_committed_branch_hit": False,
                    "branch_observed": "rolled_back_zero_row_followed_by_explicit_retry",
                    "evidence_refs": [aref(f"{w8root}/W8W-02.json", "E_counterevidence", "final_w8w02_case", run_id=W8F, case_id="W8W-02")],
                    "certainty": "source-reviewed_fact_for_lane_b; Lane D/E must preserve as missing probe rather than inferring branch coverage",
                }
            }
        gaps.append(gap(f"W8-MISS-{i:02d}", status, w8mean[i], w8q[i], "docs/reviews/v26-w8-deviation-ledger-2026-12-08.md", "W8", ["P3", "P5"] if i == 3 else ["P5"], extra))

    w9data = [
        ("W9-MISS-01", "W9 is document/evidence adjudication only; it does not execute upstream runtime vectors.", "- `W9-MISS-01`: W9 is document/evidence adjudication only; it does not execute upstream runtime vectors.", ["P1", "P2", "P3", "P4", "P5"]),
        ("W9-MISS-02", "some W2/W3 process history is incompletely documented in closeout artifacts even where local evidence directories exist.", "- `W9-MISS-02`: some W2/W3 process history is incompletely documented in closeout artifacts even where local evidence directories exist.", ["P1", "P2"]),
        ("W9-MISS-03", "W2–W6 do not all have separate final implementation-review artifacts comparable to integration/W7/W8; evidentiary weight is uneven.", "- `W9-MISS-03`: W2–W6 do not all have separate final implementation-review artifacts comparable to integration/W7/W8; W2 has no separate review artifact, W5 has no independent implementation-review artifact identified, and W6 plan/semantic reviews are not final implementation reviews. Evidentiary weight is therefore uneven even where final gates are green.", ["P1", "P2", "P3", "P4"]),
        ("W9-MISS-04", "W3 comparator green remains contested; W9 can weigh it but cannot repair it.", "- `W9-MISS-04`: W3 comparator green remains contested; W9 can weigh it but cannot repair it.", ["P2"]),
        ("W9-MISS-05", "verdict confidence is limited by offline/scratch/fake-executor boundaries and cannot be converted into production assurance.", "- `W9-MISS-05`: verdict confidence is limited by offline/scratch/fake-executor boundaries and cannot be converted into production assurance.", ["P1", "P2", "P3", "P4", "P5"]),
    ]
    for gid, meaning, quote, impacts in w9data:
        item = gap(gid, "open_w9_limitation", meaning, quote, "docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md", "W9 plan", impacts)
        if gid == "W9-MISS-02":
            item["source_refs"].append(aref("v26/w2/handoff", "E_counterevidence", "missing_lane_handoff_root"))
            item["lane_a_inventory_fact"] = "v26/w2/handoff is the one missing protected lane-handoff root in the Lane A baseline inventory"
        gaps.append(item)

    gap_registry = {
        "schema_version": "v26-w9-lane-b-open-gap-registry-v1",
        "lane": "v26-w9-lane-b",
        "generated_utc": utc_now(),
        "authorization_boundary": "offline_document_evidence_adjudication_only_not_production",
        "non_closure_rule": "Every gap in this registry is non-closed. partial advancement is not closure.",
        "gaps": gaps,
    }

    def ann(aid: str, title: str, quote: str, source_path: str, impacts: list[str], consequence: str, related: list[str], run_id: str | None = None) -> dict[str, Any]:
        ref_extra = {"run_id": run_id} if run_id else {}
        return {
            "id": aid,
            "title": title,
            "status": "preserved_open_not_laundered",
            "canonical_quote": quote,
            "source_refs": [aref(source_path, "E_counterevidence", "contradiction_source", **ref_extra)],
            "affected_propositions": impacts,
            "consequence": consequence,
            "related_gap_or_defect_ids": related,
            "preserved_as_pass": False,
            "non_laundering_rule": "must reduce/condition evidentiary weight or remain a missing/contradiction input; never silently becomes positive proof",
        }

    annotations = [
        ann("CA-W3-R01", "W3 admission fail-closed comparator defect", "| DEF-W3-R01 | High | `execution_adapter.py:1220,1227,1231`（另见 `:1250`、`:1306`） | 任何 `!result.ok` 都被算作 admission closed，基础设施失败可被记成 fail-closed 证据 |", "docs/reviews/v26-w3-gate-defects-2026-12-05.md", ["P2"], "W3 admission/fail-closed greens are C_contested where they depend on this comparator behavior.", ["W9-MISS-04"], W3F),
        ann("CA-W3-R02", "W3 install-cache artifact digest defect", "| DEF-W3-R02 | High | `install_cache.py:78-85`（meta 写入 `:110-116`） | 缓存命中只比对 `source_digest`，不校验缓存文件的 `sha256`/`bytes` |", "docs/reviews/v26-w3-gate-defects-2026-12-05.md", ["P2"], "Artifact integrity evidence in W3 is weakened because cached artifact bytes are not verified on hit.", ["W9-MISS-04"], W3F),
        ann("CA-W3-R03", "W3 scratch stop/close failure swallowing", "| DEF-W3-R03 | Medium-High | `pg_scratch.py:406-447`、`run_checks.py:432-439`、`:582` | fast/immediate stop 都失败时只记事件，`close_errors` 不参与 `result_pass` |", "docs/reviews/v26-w3-gate-defects-2026-12-05.md", ["P2"], "Cleanup/close failures can remain invisible to green, so process hygiene evidence is contested.", ["W9-MISS-04"], W3F),
        ann("CA-W3-R04", "W3 invalid-timing skip and off-by-one ceiling", "| DEF-W3-R04 | Medium | `matrix.py:764-765`（另见 `:708-724`、`run_checks.py:369`） | invalid-timing 文档的全部 cell 被跳过，且尝试上限差一（`max+1`） |", "docs/reviews/v26-w3-gate-defects-2026-12-05.md", ["P2"], "Timing/admission accounting cannot be treated as fully validated.", ["W9-MISS-04"], W3F),
        ann("CA-W3-R05", "W3 SQL surface schema non-validation", "| DEF-W3-R05 | High | `sql_surface.py:31-35,110-147,149-177` | 必需函数签名不校验 schema，运行期调用也不带 schema 限定 |", "docs/reviews/v26-w3-gate-defects-2026-12-05.md", ["P2"], "SQL-surface availability and invocation evidence is contested by missing schema qualification.", ["W9-MISS-04"], W3F),
        {
            "id": "CA-W3-HANDOFF-PROVENANCE",
            "title": "W3 final-run and handoff-run provenance mismatch",
            "status": "preserved_open_not_laundered",
            "canonical_quote": "最终 run：`w3-20261205T065150Z-96589x299000` / handoff `\"run_id\": \"w3-20261205T065602Z-7313x989000\"`",
            "source_refs": [aref("docs/reviews/v26-w3-conformance-matrix-2026-12-05.md", "E_counterevidence", "final_run_citation"), aref("v26/w3/handoff/w3-to-w7.json", "E_counterevidence", "handoff_run_citation", run_id=W3H)],
            "affected_propositions": ["P2"],
            "consequence": "W7 consumption/re-proof provenance must remain exact; it does not silently inherit the cited final W3 run or repair W3 defects.",
            "related_gap_or_defect_ids": ["W9-MISS-02", "W9-MISS-04"],
            "preserved_as_pass": False,
            "non_laundering_rule": "must reduce/condition evidentiary weight or remain a missing/contradiction input; never silently becomes positive proof",
        },
        ann("CA-W4-LITERAL-OVERLAP-SUBSTITUTION", "W4 literal overlap substituted by adjudicated drain chain", "| DEV-W4-16 | append/intent 字面 overlap 受 SQL admission/root-marker/intent-status 限制 | ADJUDICATED__PREAUTHORIZED_MISSING_REMAINS | 历史机器事实保留：`w4ep_invoke_inverse_write`/`w4ep_process_intent_planned` 要求 Active/unsealed，而 seal consume/compensation 要求 locked Unloading；runtime root entrypoints 曾共享 exclusive advisory root marker；`claimed/dispatched/unknown` 无 runtime transition writer。当前 final green 的 append/intent pass 依据 adjudicated drain-chain 替代证据；直接字面 overlap 仍开放为 `W4-MISS-17/18`，不得当成完整字面竞态证明 |", "docs/reviews/v26-w4-deviation-ledger-2026-12-05.md", ["P3"], "Drain-chain evidence can support only adjudicated spike substitution; literal overlap remains missing.", ["W4-MISS-17", "W4-MISS-18"], W4F),
        ann("CA-W6-TOOLCHAIN-INDEPENDENCE", "W6 language surfaces are not independent toolchains", "| `W6-MISS-09` | P4 toolchain independence（C/C++ 同属 LLVM/Clang family） | EMITTED_OPEN: present in summary and handoff; remains an open bounded gap, not a pass |", "docs/reviews/v26-w6-deviation-ledger-2026-12-06.md", ["P4"], "C17/C++20 may support narrow two-language-surface wording but cannot close independent compiler ecosystem diversity.", ["W6-MISS-05", "W6-MISS-09"], W6F),
        ann("CA-W7-HOST-MEDIATED-ONLY", "W7 composition is host-mediated only", "W7 证明的是 host-mediated 组合、pin/落账/replay 与 fresh-instance 语义，不证明真实 host import、capability 传播或 callback firewall。", "v26/w7/README.md", ["P1", "P2", "P4"], "W7 can corroborate host-mediated composition only; it is not host-import/capability/callback/reentry evidence.", ["W6-MISS-04", "W9-MISS-05"], W7F),
        ann("CA-INT-OFFLINE-ADAPTER-ONLY", "offline integration cannot prove PostgreSQL executor integration", "This review does not adjudicate C1, C4, production semantics, production readiness, W7, PostgreSQL integration, P1 host imports, release readiness, or owner gates in plan §15.2. A PASS here is only for this offline observation-spike exact source/run.", "docs/reviews/v26-integration-observation-spike-remediation-review-2026-12-07.md", ["P1", "P2", "P4"], "Integration evidence is corroborating adapter-shape evidence only, not PostgreSQL executor/catalog/trust-chain proof.", ["V26-INT-MISS-01", "V26-INT-MISS-02", "V26-INT-MISS-03", "V26-INT-MISS-04", "V26-INT-MISS-05", "W9-MISS-05"], INTF),
        ann("CA-W8-COMMIT-BRANCH-UNCERTAINTY", "W8 COMMIT-in-flight committed branch not hit", "- COMMIT-in-flight committed versus rolled-back branch is not controllable; this run observed the rolled-back/zero-row branch followed by explicit retry (`W8-MISS-02`).", "docs/reviews/v26-w8-implementation-review-2026-12-08.md", ["P5"], "The committed in-flight branch must be false/indeterminate, never inferred true; P5 remains transaction-boundary-only with a confirmed missing probe.", ["W8-MISS-02"], W8F),
    ]

    contradiction_annotations = {
        "schema_version": "v26-w9-lane-b-contradiction-annotations-v1",
        "lane": "v26-w9-lane-b",
        "generated_utc": utc_now(),
        "authorization_boundary": "offline_document_evidence_adjudication_only_not_production",
        "annotations": annotations,
    }

    # Decision-record support: stable contiguous IDs; verdict and debt rows are scaffolds only.
    records: list[dict[str, Any]] = []

    def decision(kind: str, subject: str, question: str, decision_text: str, rationale: str, refs: list[dict[str, Any]], status: str, final_state: str, impacts: list[str] | None = None, gaps: list[str] | None = None, debts: list[str] | None = None) -> None:
        idx = len(records) + 1
        records.append({
            "id": f"W9-DEC-{idx:03d}",
            "kind": kind,
            "subject": subject,
            "question": question,
            "decision": decision_text,
            "rationale": rationale,
            "source_refs": refs,
            "verdict_refs": [],
            "gap_refs": gaps or [],
            "debt_refs": debts or [],
            "status": status,
            "affected_propositions": impacts or [],
            "non_authorization": "This record is evidence adjudication support only and conveys no implementation or production authority, no owner-gate approval, no release approval, and no upstream rerun authorization.",
            "finalization": {"state": final_state, "machine_verdict_required": final_state == "requires_machine_verdict"},
        })

    prop_subjects = {
        "P1": "P1 guest isolation/freshness",
        "P2": "P2 bounded execution/admission",
        "P3": "P3 retirement/write-surface/inverse behavior",
        "P4": "P4 multi-language body feasibility",
        "P5": "P5 transaction-boundary crash recovery",
    }
    for pid in ["P1", "P2", "P3", "P4", "P5"]:
        decision(
            "verdict_adjudication", prop_subjects[pid], f"Which controlled spike-only verdict category should adjudicate {pid}?",
            "pending_final_machine_verdict_not_decided_in_lane_b",
            "Lane B supplies the evidence map, counterevidence, gap and contradiction inputs only. Lane D/E must finalize exactly one controlled category from the machine verdict; no category is assigned here.",
            [aref("docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md", "F_context", "governing_plan")],
            "scaffold_pending_machine_verdict", "requires_machine_verdict", [pid],
        )

    evidence_decisions = [
        ("W3 comparator weight", "How should W3 final green be weighed?", "decided_contested_weight", "R01-R05 are unrepaired, so W3 direct green is C_contested and cannot be a clean positive pass.", w3def, ["P2"], ["W9-MISS-04"]),
        ("W3 handoff provenance", "Can W3/W7 provenance be harmonized silently?", "decided_no_preserve_mismatch", "Final cited run and handoff-pointed run differ; provenance must remain explicit.", aref("v26/w3/handoff/w3-to-w7.json", "E_counterevidence", "handoff", run_id=W3H), ["P2"], ["W9-MISS-02"]),
        ("W4 substitution weight", "Can W4 drain-chain evidence close literal overlap?", "decided_substitution_only", "The drain chain is adjudicated spike substitution only; W4-MISS-17/18 remain open.", aref("docs/reviews/v26-w4-deviation-ledger-2026-12-05.md", "E_counterevidence", "w4_ledger"), ["P3"], []),
        ("W6 toolchain weight", "Does C17/C++20 evidence close independent toolchain diversity?", "decided_no_toolchain_independence_open", "Both bodies are in the LLVM/Clang family; only narrow language-surface wording is supported.", aref("docs/reviews/v26-w6-deviation-ledger-2026-12-06.md", "E_counterevidence", "w6_ledger"), ["P4"], ["W6-MISS-09"]),
        ("W7 composition weight", "Does W7 prove host imports/capabilities/callbacks?", "decided_host_mediated_only", "W7 is explicitly host-mediated and zero-import; it cannot evidence real host-import semantics.", aref("v26/w7/README.md", "E_counterevidence", "w7_boundary"), ["P1", "P2", "P4"], ["W9-MISS-05"]),
        ("offline integration weight", "Does offline integration prove PostgreSQL executor integration?", "decided_corroborating_only", "The reviewed PASS is exact offline adapter evidence only and cannot prove PostgreSQL executor/catalog/trust-chain integration.", aref("docs/reviews/v26-integration-observation-spike-remediation-review-2026-12-07.md", "E_counterevidence", "integration_review"), ["P1", "P2", "P4"], ["W9-MISS-05"]),
        ("W8 COMMIT branch inspection", "Was the COMMIT-in-flight committed branch observed in final W8?", "decided_not_observed_missing_probe", "Final W8 observed only the rolled-back/zero-row branch followed by explicit retry; committed in-flight branch hit is false/indeterminate, never inferred true.", aref(f"{w8root}/W8W-02.json", "E_counterevidence", "w8w02_final", run_id=W8F, case_id="W8W-02"), ["P5"], ["W8-MISS-02"]),
        ("production conversion boundary", "Can any P1-P5 spike evidence be converted into production readiness?", "decided_no_production_conversion", "All evidence remains scratch/offline/fake-executor/spike bounded; production readiness is expressly outside W9 adjudication.", aref("docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md", "F_context", "governing_plan"), ["P1", "P2", "P3", "P4", "P5"], ["W9-MISS-05"]),
    ]
    for subject, question, dec, rationale, ref, impacts, gapids in evidence_decisions:
        kind = "scope_boundary" if subject == "production conversion boundary" else "evidence_weight"
        decision(kind, subject, question, dec, rationale, [ref], "decided", "ready_for_final_decisions_json", impacts, gapids)

    for g in gaps:
        decision(
            "gap_disposition", g["id"], f"Is {g['id']} closed by W9?", "decided_non_closed",
            f"{g['id']} remains non-closed with status {g['status']}: {g['meaning']}",
            g["source_refs"], "decided", "ready_for_final_decisions_json",
            g.get("affected_propositions", []), [g["id"]],
        )

    debt_scaffolds = [
        (
            "D1 ledger/composition identity and single write authority",
            "D1",
            "What are the W7/W8-informed but undecided formal-version implications for canonical chain/step/attempt identity, singleton versus run-scoped evidence registries, and the single writer/authority model?",
        ),
        (
            "D2 receipt/effect-journal mapping",
            "D2",
            "What are the W7/W8-informed but undecided formal-version implications for durable receipt schema, observer projections, self-contained identity fields, idempotency-key ownership, and exact receipt/effect cardinality?",
        ),
        (
            "D3 host-import callback registration/context/capability/budget boundary",
            "D3",
            "What formal-version decision is required about whether host-mediated composition is sufficient or real imports/callbacks are required, including registration, context, capabilities, budget accounting, and reentry/firewall semantics?",
        ),
        (
            "D4 L3 host responsibilities and v25 reuse boundary",
            "D4",
            "What formal-version decision is required about ownership of admission, catalog, executor lifecycle, recovery, evidence retention, artifact trust, migration boundaries, and reuse of v25 host/runtime components?",
        ),
        (
            "D5 migration/coexistence path from v24/v25 to formal version",
            "D5",
            "What formal-version decision is required about coexistence, schema migration, artifact migration, evidence compatibility, rollback, and operational cutover?",
        ),
    ]
    for subject, debt_ref, question in debt_scaffolds:
        decision(
            "debt_finalization", subject, question, "pending_lane_c_machine_debt_finalization",
            "Lane B preserves the exact plan-defined debt question boundary: W7/W8 evidence may inform the question but does not answer it. Lane C must compute exact integration-debt implications in the machine debt model and explicitly record what remains not decided in v26; this scaffold does not edit the debt ledger.",
            [aref("v26/integration-debt.md", "F_context", "current_debt_baseline"), aref("docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md", "F_context", "governing_plan_debt_requirements")],
            "deferred_to_formal_version", "requires_lane_c_debt_model", [], [], [debt_ref],
        )

    decision_support = {
        "schema_version": "v26-w9-lane-b-decision-record-support-v1",
        "lane": "v26-w9-lane-b",
        "generated_utc": utc_now(),
        "artifact_semantics": "Source-backed support for later run-scoped decisions.json. This is not the final authoritative decisions.json and does not assign verdict categories.",
        "stable_id_policy": "IDs are contiguous and stable within this Lane B support artifact. Verdict-adjudication records are scaffolds until Lane D machine verdict finalization; debt records are scaffolds until Lane C machine debt finalization.",
        "controlled_verdict_categories": controlled_categories,
        "records": records,
    }

    outputs = {
        "evidence-map.json": evidence_map,
        "failure-register.json": failure_register,
        "open-gap-registry.json": gap_registry,
        "contradiction-annotations.json": contradiction_annotations,
        "decision-record-support.json": decision_support,
    }
    for name, data in outputs.items():
        write_json(generated / name, data)

    manifest = {
        "schema_version": "v26-w9-lane-b-manifest-v1",
        "generated_utc": utc_now(),
        "artifacts": {},
        "counts": {
            "evidence_map_rows": len(rows),
            "evidence_map_references": count_refs(evidence_map),
            "failure_entries": len(entries),
            "gap_entries": len(gaps),
            "contradiction_annotations": len(annotations),
            "decision_records_or_scaffolds": len(records),
        },
    }
    for name in outputs:
        path = generated / name
        manifest["artifacts"][name] = {"path": str(path.relative_to(repo)), "sha256": sha256_file(path), "bytes": path.stat().st_size}
    write_json(generated / "manifest.json", manifest)
    print(json.dumps({"written": sorted(outputs) + ["manifest.json"], "counts": manifest["counts"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(build())
