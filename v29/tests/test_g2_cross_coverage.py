#!/usr/bin/env python3
"""Pure synthetic V29 G2 cross-coverage validator tests.

No database, provider, network, pytest, or subprocess is used.  The canonical
matrix and M1.1 scope manifest are read as frozen contract inputs; runtime facts
and all mutations are synthetic in-memory values or files in a temporary dir.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import os
import stat
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Sequence
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29 import g2_cross_coverage as cc  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.g2_evidence import (  # noqa: E402
    G2_COMMAND,
    G2_GATE_SPECS,
    G2EvidenceError,
    derive_matrix_results_g2,
    green_gate_results_g2,
    matrix_row_set_digest_g2,
    parse_matrix_rows_g2,
)

CASES = 0


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def expect_rejection(label: str, operation: Callable[[], Any], match: str | None = None) -> None:
    global CASES
    CASES += 1
    try:
        operation()
    except G2EvidenceError as exc:
        if match is not None and match not in str(exc):
            raise AssertionError(label + f" rejected with unexpected message: {exc}") from exc
        return
    except Exception as exc:
        raise AssertionError(label + f" raised non-contract exception {type(exc).__name__}: {exc}") from exc
    raise AssertionError(label + " was not rejected")


def hx(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def load_contracts() -> tuple[Any, dict[str, Any]]:
    matrix_text = (ROOT / "docs/reviews/v29-g2-conformance-matrix.md").read_text(encoding="utf-8")
    matrix_rows = parse_matrix_rows_g2(matrix_text)
    manifest_bytes = (ROOT / "docs/reviews/v29-g2-core-scope-v1.json").read_bytes()
    manifest = cc.parse_scope_manifest_bytes(manifest_bytes, matrix_rows)
    return matrix_rows, manifest


def make_trusted(matrix_rows: Any, manifest: dict[str, Any]) -> cc.TrustedCrossCoverageInput:
    row_ids = [row.row_id for row in matrix_rows.rows]
    base_results = derive_matrix_results_g2(matrix_rows, green_gate_results_g2(), receipt_ready=True)
    base = cc.BaseObservation(
        run_id="11111111-2222-3333-4444-555555555555",
        receipt_digest=hx("trusted base receipt"),
        coverage_digest=hx("trusted base coverage"),
        gate_count=8,
        case_count=2585,
        coverage_verdict="incomplete",
        row_results=dict(zip(row_ids, base_results)),
        gate_set_digest=hx("trusted base gate set"),
    )
    supplemental = []
    for spec in cc.SUPPLEMENTAL_GATE_SPECS:
        supplemental.append(cc.SupplementalGateFact(
            gate=spec.gate,
            mode=spec.mode,
            profile=spec.profile,
            cases=spec.cases,
            exit_code=0,
            terminal_line=spec.terminal_line,
            entry_path=spec.entry_path,
            entry_sha256=hx("entry:" + spec.gate),
            binding_set_digest=cc.EXPECTED_BINDING_SET_DIGEST,
        ))
    source = cc.SourceFacts(
        head="a" * 40,
        head_tree_digest=hx("head tree"),
        tracked_source_digest=hx("tracked source"),
        binding_set_digest=cc.EXPECTED_BINDING_SET_DIGEST,
        candidate_source_digest=hx("candidate source"),
    )
    return cc.TrustedCrossCoverageInput(
        matrix_rows=matrix_rows,
        scope_manifest=manifest,
        run_id="22222222-3333-4444-5555-666666666666",
        started_at="2026-12-22T00:00:00Z",
        finished_at="2026-12-22T00:00:01Z",
        source=source,
        base=base,
        supplemental_gates=tuple(supplemental),
    )


def row(doc: dict[str, Any], row_id: str) -> dict[str, Any]:
    return next(item for item in doc["rows"] if item["row_id"] == row_id)


def scope_row(manifest: dict[str, Any], row_id: str) -> dict[str, Any]:
    return next(item for item in manifest["rows"] if item["row_id"] == row_id)


def test_strict_json_and_digest_vectors() -> None:
    parsed = cc.parse_strict_json_bytes(b'{\n  "a": 1, "b": [true, null]\n}', "strict positive")
    check(parsed == {"a": 1, "b": [True, None]}, "strict parser accepts ordinary whitespace JSON")
    check(type(parsed["a"]) is int, "strict parser preserves int type")
    check(type(parsed["b"][0]) is bool, "strict parser preserves bool type distinct from int")
    expect_rejection("duplicate JSON key", lambda: cc.parse_strict_json_bytes(b'{"a":1,"a":2}', "dup"), "duplicate")
    expect_rejection("float JSON number", lambda: cc.parse_strict_json_bytes(b'{"a":1.5}', "float"), "float")
    expect_rejection("exponent JSON number", lambda: cc.parse_strict_json_bytes(b'{"a":1e3}', "exp"), "float")
    expect_rejection("NaN JSON constant", lambda: cc.parse_strict_json_bytes(b'{"a":NaN}', "nan"), "constant")
    expect_rejection("invalid UTF-8", lambda: cc.parse_strict_json_bytes(b'{"a":"\xff"}', "utf8"), "UTF-8")
    unsafe = str(2**53).encode("ascii")
    expect_rejection("unsafe integer", lambda: cc.parse_strict_json_bytes(b'{"a":' + unsafe + b'}', "unsafe"), "safe integer")

    spec = cc.SUPPLEMENTAL_SPEC_BY_GATE["role_audit"]
    canonical_value = {"gate": spec.gate, "mode": spec.mode, "profile": spec.profile, "line": spec.terminal_line}
    expected = hashlib.sha256(b"v29-g2-cross-terminal-v1\x00" + canonical_json_bytes(canonical_value)).hexdigest()
    actual = cc.cross_terminal_digest(spec.gate, spec.mode, spec.profile, spec.terminal_line)
    check(actual == expected, "terminal digest matches independent fixed vector")
    check(actual != hashlib.sha256(canonical_json_bytes(canonical_value)).hexdigest(), "terminal digest is domain separated")
    expect_rejection(
        "terminal line with trailing newline",
        lambda: cc.cross_terminal_digest(spec.gate, spec.mode, spec.profile, spec.terminal_line + "\n"),
        "newline",
    )
    check(cc.completion_verdict(["pass", "pass"]) == "complete", "completion verdict is complete only for all-pass closure")
    check(cc.completion_verdict(["pass", "partial"]) == "incomplete", "partial row makes completion verdict incomplete")
    check(cc.completion_verdict(["pass", "not_run"]) == "incomplete", "not_run row makes completion verdict incomplete")
    summary = cc.summarize_results(["pass", "pass", "partial", "not_run", "not_applicable"])
    check(summary == {"pass": 2, "partial": 1, "not_run": 1, "not_applicable": 1}, "summary counts derive from row results")


def test_manifest_positive_and_negatives(matrix_rows: Any, manifest: dict[str, Any]) -> None:
    check(len(manifest["rows"]) == 22, "scope manifest positive has exactly 22 rows")
    check(sum(len(item["claims"]) for item in manifest["rows"]) == 98, "scope manifest positive has 98 claims")
    check(sum(len(item["evidence_bindings"]) for item in manifest["rows"]) == 73, "scope manifest positive has 73 bindings")
    check(sum(len(item["remaining_conditions"]) for item in manifest["rows"]) == 33, "scope manifest positive has 33 residuals")
    check(cc.scope_manifest_digest(manifest) == cc.EXPECTED_SCOPE_MANIFEST_DIGEST, "scope manifest matches pinned reviewed digest")
    cc.validate_scope_manifest(manifest, matrix_rows)
    check(True, "scope manifest positive validates")
    check(
        all(
            binding["lane"] in cc.FIXED_LANES_BY_GATE[binding["gate"]]
            for item in manifest["rows"]
            for binding in item["evidence_bindings"]
        ),
        "every positive manifest binding uses the fixed unconditional lane/gate vocabulary",
    )

    def mutated(mutator: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        value = copy.deepcopy(manifest)
        mutator(value)
        return value

    def reject(label: str, value: dict[str, Any], match: str | None = None) -> None:
        expect_rejection(label, lambda: cc.validate_scope_manifest(value, matrix_rows), match)

    reject("manifest missing row", mutated(lambda m: m["rows"].pop(0)), "row count")
    reject("manifest duplicate row", mutated(lambda m: m["rows"].__setitem__(1, copy.deepcopy(m["rows"][0]))), "row order")
    reject("manifest extra row", mutated(lambda m: m["rows"].append(copy.deepcopy(m["rows"][-1]))), "row count")
    def swap_rows(m: dict[str, Any]) -> None:
        m["rows"][0], m["rows"][1] = m["rows"][1], m["rows"][0]
    reject("manifest out-of-order rows", mutated(swap_rows), "row order")
    reject("manifest wrong matrix digest", mutated(lambda m: m.__setitem__("matrix_row_set_digest", "0" * 64)), "matrix row-set digest")
    def change_criterion(m: dict[str, Any]) -> None:
        m["rows"][7]["claims"][0]["criterion"] += " Materially changed."
    changed = mutated(change_criterion)
    check(cc.scope_manifest_digest(changed) != cc.EXPECTED_SCOPE_MANIFEST_DIGEST, "scope content mutation changes scope digest")
    reject("scope content mutation resealed externally", changed, "pinned digest")
    reject("manifest assessed_result unknown field", mutated(lambda m: m["rows"][7].__setitem__("assessed_result", "partial")), "unknown keys")
    reject("manifest bool v", mutated(lambda m: m.__setitem__("v", True)), "integer 1")
    def duplicate_source_ref(m: dict[str, Any]) -> None:
        m["rows"][0]["source_ref"].append(m["rows"][0]["source_ref"][0])
    reject("manifest duplicate source_ref", mutated(duplicate_source_ref), "not unique")
    def wrong_binding_mode(m: dict[str, Any]) -> None:
        m["rows"][7]["evidence_bindings"][0]["mode"] = "live"
    reject("manifest wrong gate mode", mutated(wrong_binding_mode), "mode")
    def nonclaim_two_claims(m: dict[str, Any]) -> None:
        m["rows"][0]["claims"].append(copy.deepcopy(m["rows"][0]["claims"][0]))
    reject("manifest non-claim multiple claims", mutated(nonclaim_two_claims))
    def executable_without_residual(m: dict[str, Any]) -> None:
        next(item for item in m["rows"] if item["row_id"] == "G2-SCANNER-DRIVER")["remaining_conditions"].clear()
    reject("manifest executable row drops all residuals", mutated(executable_without_residual), "concrete residuals")
    def vague_criterion(m: dict[str, Any]) -> None:
        m["rows"][7]["claims"][0]["criterion"] = "too vague"
    reject("manifest vague criterion", mutated(vague_criterion), "vague")
    def duplicate_binding(m: dict[str, Any]) -> None:
        row_value = next(item for item in m["rows"] if item["row_id"] == "G2-PIN-COEFFECT")
        row_value["evidence_bindings"].append(copy.deepcopy(row_value["evidence_bindings"][0]))
    reject("manifest duplicate binding relation", mutated(duplicate_binding), "duplicates")
    def unknown_gate(m: dict[str, Any]) -> None:
        m["rows"][7]["evidence_bindings"][0]["gate"] = "base.unknown"
    reject("manifest unknown gate", mutated(unknown_gate), "gate")
    def unknown_lane(m: dict[str, Any]) -> None:
        m["rows"][7]["evidence_bindings"][0]["lane"] = "free_text_lane"
    reject("manifest unknown lane", mutated(unknown_lane), "lane")
    reject("manifest free-text owner", mutated(lambda m: m["rows"][0]["owner"].__setitem__(0, "owner_free_text")), "controlled owner")
    def cross_row_binding(m: dict[str, Any]) -> None:
        debt = next(item for item in m["rows"] if item["row_id"] == "G2-PARK-DEBT-MATRIX")
        debt["evidence_bindings"].append({
            "claim_id": debt["claims"][0]["claim_id"],
            "gate": "terminal_barrier",
            "mode": "live",
            "lane": "terminal_barrier.debt_blocking_resolution",
        })
    reject("manifest cross-row unauthorized gate", mutated(cross_row_binding), "not authorized")
    def bad_residual_ref(m: dict[str, Any]) -> None:
        m["rows"][7]["remaining_conditions"][0]["claim_id"] = "missing.claim"
    reject("manifest residual reference lost", mutated(bad_residual_ref), "absent")
    def bad_binding_ref(m: dict[str, Any]) -> None:
        m["rows"][7]["evidence_bindings"][0]["claim_id"] = "missing.claim"
    reject("manifest binding reference lost", mutated(bad_binding_ref), "absent")
    def nonclaim_credit(m: dict[str, Any]) -> None:
        m["rows"][0]["evidence_bindings"].append({
            "claim_id": m["rows"][0]["claims"][0]["claim_id"],
            "gate": "role_audit",
            "mode": "live",
            "lane": "role_audit.effective_role_matrix",
        })
    reject("manifest non-claim pseudo credit", mutated(nonclaim_credit))


def test_trusted_input_validation(trusted: cc.TrustedCrossCoverageInput) -> None:
    cc.validate_trusted_input(trusted)
    check(True, "trusted synthetic positive input validates")

    def reject(label: str, value: cc.TrustedCrossCoverageInput, match: str | None = None) -> None:
        expect_rejection(label, lambda: cc.validate_trusted_input(value), match)

    reversed_results = dict(reversed(list(trusted.base.row_results.items())))
    reject("base row order mismatch", replace(trusted, base=replace(trusted.base, row_results=reversed_results)), "row order")
    missing_results = dict(trusted.base.row_results)
    missing_results.pop("G2-NC-01")
    reject("base row missing", replace(trusted, base=replace(trusted.base, row_results=missing_results)), "row order")
    changed_results = dict(trusted.base.row_results)
    changed_results["G2-INVERSE-TEARDOWN"] = "not_run"
    reject("base result tampered", replace(trusted, base=replace(trusted.base, row_results=changed_results)), "green base")
    reject("base bool gate_count", replace(trusted, base=replace(trusted.base, gate_count=True)), "int")
    reject("base wrong case count", replace(trusted, base=replace(trusted.base, case_count=2584)), "2585")
    reject("base wrong verdict", replace(trusted, base=replace(trusted.base, coverage_verdict="complete")), "incomplete")
    reject("supplemental order mismatch", replace(trusted, supplemental_gates=tuple(reversed(trusted.supplemental_gates))), "order")
    first = trusted.supplemental_gates[0]
    reject("supplemental wrong profile", replace(trusted, supplemental_gates=(replace(first, profile="g3"),) + trusted.supplemental_gates[1:]), "profile")
    reject("supplemental wrong cases", replace(trusted, supplemental_gates=(replace(first, cases=4564),) + trusted.supplemental_gates[1:]), "cases")
    reject("supplemental nonzero exit", replace(trusted, supplemental_gates=(replace(first, exit_code=1),) + trusted.supplemental_gates[1:]), "exit")
    reject("supplemental wrong terminal", replace(trusted, supplemental_gates=(replace(first, terminal_line="[passed] wrong"),) + trusted.supplemental_gates[1:]), "terminal")
    reject("supplemental wrong entry path", replace(trusted, supplemental_gates=(replace(first, entry_path="v29/tests/other.py"),) + trusted.supplemental_gates[1:]), "entry path")
    reject("supplemental binding mismatch", replace(trusted, supplemental_gates=(replace(first, binding_set_digest=hx("other binding")),) + trusted.supplemental_gates[1:]), "binding")
    reject("missing supplemental gate is whole-run failure", replace(trusted, supplemental_gates=trusted.supplemental_gates[:2]), "exactly A/S/T")
    reject("cross run time inverted", replace(trusted, started_at="2026-12-22T00:00:02Z", finished_at="2026-12-22T00:00:01Z"), "after")
    reject("cross uppercase run id", replace(trusted, run_id="22222222-3333-4444-5555-66666666666A"), "UUID")
    reject("source head malformed", replace(trusted, source=replace(trusted.source, head="A" * 40)), "HEAD")


def test_supplemental_classifier() -> None:
    for spec in cc.SUPPLEMENTAL_GATE_SPECS:
        observed = cc.classify_supplemental_gate_output(spec.gate, 0, "[evidence] synthetic precursor\n" + spec.terminal_line + "\n")
        check(observed.terminal_digest == cc.cross_terminal_digest(spec.gate, spec.mode, spec.profile, spec.terminal_line), spec.gate + " classifier positive digest")
        check((observed.mode, observed.profile, observed.cases, observed.exit_code) == (spec.mode, spec.profile, spec.cases, 0), spec.gate + " classifier positive facts")

    spec = cc.SUPPLEMENTAL_SPEC_BY_GATE["terminal_barrier"]
    good = spec.terminal_line
    def reject(label: str, gate: str, exit_code: int, output: str) -> None:
        expect_rejection(label, lambda: cc.classify_supplemental_gate_output(gate, exit_code, output))
    reject("failed terminal rejected", "terminal_barrier", 0, "[failed] synthetic\n")
    reject("not_run terminal rejected", "terminal_barrier", 2, "[not_run] postgresql_unavailable\n")
    reject("nonzero exit despite passed", "terminal_barrier", 1, good + "\n")
    reject("wrong case count", "terminal_barrier", 0, good.replace("cases=43", "cases=42") + "\n")
    reject("wrong terminal name", "terminal_barrier", 0, good.replace("terminal barrier", "terminal steer") + "\n")
    reject("barrier live false", "terminal_barrier", 0, good.replace("live=true", "live=false") + "\n")
    reject("slots static terminal", "slots", 0, "[passed] v29 g3s slots static; cases=277; vectors_pass=0\n")
    reject("missing terminal", "terminal_barrier", 0, "noise only\n")
    reject("duplicate terminal", "terminal_barrier", 0, good + "\n" + good + "\n")
    reject("conflicting passed terminals", "terminal_barrier", 0, good + "\n[passed] conflicting\n")
    reject("mixed passed then not_run", "terminal_barrier", 0, good + "\n[not_run] later\n")
    reject("trailing noise", "terminal_barrier", 0, good + "\ntail\n")
    reject("leading space terminal", "terminal_barrier", 0, " " + good + "\n")
    reject("trailing space terminal", "terminal_barrier", 0, good + " \n")
    reject("carriage return terminal", "terminal_barrier", 0, good + "\r\n")
    reject("lone surrogate output", "terminal_barrier", 0, "\ud800")
    expect_rejection("unknown supplemental gate", lambda: cc.classify_supplemental_gate_output("unknown", 0, good))
    expect_rejection("bool supplemental exit", lambda: cc.classify_supplemental_gate_output("terminal_barrier", True, good))


def test_derivation_positive(matrix_rows: Any, manifest: dict[str, Any], trusted: cc.TrustedCrossCoverageInput, doc: dict[str, Any]) -> None:
    check(doc["schema_id"] == cc.SCHEMA_ID_CROSS_COVERAGE_V1 and doc["v"] == 1, "derived document schema identity")
    check(doc["matrix_row_set_digest"] == matrix_row_set_digest_g2(matrix_rows.rows), "derived document matrix digest")
    check(doc["scope_manifest_digest"] == cc.EXPECTED_SCOPE_MANIFEST_DIGEST, "derived document scope digest")
    check(doc["base_summary"] == {"pass": 2, "partial": 2, "not_run": 11, "not_applicable": 7}, "base partition derives as 2/2/11/7")
    check(doc["assessed_summary"] == {"pass": 2, "partial": 7, "not_run": 6, "not_applicable": 7}, "assessed partition derives as 2/7/6/7")
    check(doc["core_verdict"] == "incomplete", "core verdict is closure-derived incomplete")
    check(doc["integrated_verdict"] == "incomplete", "integrated verdict is closure-derived incomplete")
    check(len(doc["rows"]) == 22, "derived document has 22 rows")
    check([item["row_id"] for item in doc["rows"]] == [item.row_id for item in matrix_rows.rows], "derived rows follow canonical matrix order")
    check(sum(len(item["evidence_refs"]) for item in doc["rows"]) == 73, "every manifest binding produces exactly one evidence reference")

    for index in range(1, 8):
        item = row(doc, f"G2-NC-{index:02d}")
        check(item["assessed_result"] == "not_applicable" and not item["evidence_refs"] and not item["unmet_claim_ids"] and not item["remaining_condition_ids"], f"non-claim {index} receives no credit")

    promoted = [
        "G2-PIN-COEFFECT",
        "G2-EVENT-MODES",
        "G2-CONCURRENCY-BYPASS",
        "G2-PARK-SUCCESSOR-READY",
        "G2-PARK-SUCCESSOR-CREATION",
    ]
    for row_id in promoted:
        item = row(doc, row_id)
        check(item["base_result"] == "not_run" and item["assessed_result"] == "partial", row_id + " is not_run to partial")
    for row_id in ("G2-COMMAND-API", "G2-LIFECYCLE-DEBT"):
        item = row(doc, row_id)
        check(item["base_result"] == "partial" and item["assessed_result"] == "partial", row_id + " retains partial support")
    for row_id in ("G2-INVERSE-TEARDOWN", "G2-RECEIPT-COVERAGE"):
        item = row(doc, row_id)
        check(item["base_result"] == "pass" and item["assessed_result"] == "pass", row_id + " inherits scoped pass")
    for row_id in ("G2-SCANNER-DRIVER", "G2-PORT-PROTOCOLS", "G2-PARK-DELIVERY-COMPLETION", "G2-PARK-DEBT-MATRIX", "G2-PARK-EXTERNAL-INVERSE", "G2-PARK-FRESH-INSTALL"):
        item = row(doc, row_id)
        check(item["assessed_result"] == "not_run" and not item["evidence_refs"], row_id + " remains not_run without binding")
    inverse = row(doc, "G2-INVERSE-TEARDOWN")
    check(all(ref["witness_digest"] == trusted.base.gate_set_digest for ref in inverse["evidence_refs"]), "base inverse evidence references the same-run gate set digest")
    ready = row(doc, "G2-PARK-SUCCESSOR-READY")
    terminal_fact = next(item for item in trusted.supplemental_gates if item.gate == "terminal_barrier")
    check(all(ref["witness_digest"] == terminal_fact.terminal_digest for ref in ready["evidence_refs"]), "terminal-barrier evidence references the current terminal digest")
    pin = row(doc, "G2-PIN-COEFFECT")
    check(len(pin["unmet_claim_ids"]) == 2 and len(pin["remaining_condition_ids"]) == 2, "pin unbound claims and residuals remain explicit")
    scanner = row(doc, "G2-SCANNER-DRIVER")
    check(len(scanner["unmet_claim_ids"]) == 4 and len(scanner["remaining_condition_ids"]) == 4, "scanner claims/residuals remain explicit")
    check(doc["document_digest"] == cc.cross_coverage_document_digest(doc), "derived document digest recomputes")
    cc.validate_cross_coverage_document(doc, trusted)
    check(True, "positive derived document validates as an object")

    with tempfile.TemporaryDirectory() as temp_dir:
        candidate = Path(temp_dir) / "candidate.json"
        candidate.write_bytes(canonical_json_bytes(doc))
        reparsed = cc.validate_cross_coverage_document_bytes(candidate.read_bytes(), trusted)
        check(reparsed == doc, "positive canonical document bytes round-trip in temporary directory")
        check(candidate.read_bytes() == canonical_json_bytes(doc), "positive round-trip leaves candidate bytes unchanged")


def test_document_tamper_negatives(trusted: cc.TrustedCrossCoverageInput, doc: dict[str, Any]) -> None:
    def reseal(value: dict[str, Any]) -> dict[str, Any]:
        value["document_digest"] = cc.cross_coverage_document_digest(value)
        return value

    def reject(label: str, mutator: Callable[[dict[str, Any]], None], *, resealed: bool = True, match: str | None = None) -> None:
        value = copy.deepcopy(doc)
        mutator(value)
        if resealed:
            reseal(value)
            check(value["document_digest"] == cc.cross_coverage_document_digest(value), label + " mutation was correctly resealed before validation")
        expect_rejection(label, lambda: cc.validate_cross_coverage_document(value, trusted), match)

    reject("base_result tampered", lambda d: row(d, "G2-INVERSE-TEARDOWN").__setitem__("base_result", "not_run"))
    reject("assessed_result tampered", lambda d: row(d, "G2-PIN-COEFFECT").__setitem__("assessed_result", "not_run"))
    reject("partial promoted to pass", lambda d: row(d, "G2-EVENT-MODES").__setitem__("assessed_result", "pass"))
    reject("evidence refs emptied", lambda d: row(d, "G2-PIN-COEFFECT").__setitem__("evidence_refs", []))
    slots_fact = next(item for item in trusted.supplemental_gates if item.gate == "slots")
    def wrong_terminal_witness(d: dict[str, Any]) -> None:
        row(d, "G2-PARK-SUCCESSOR-READY")["evidence_refs"][0]["witness_digest"] = slots_fact.terminal_digest
    reject("reference to non-current terminal", wrong_terminal_witness)
    reject("unmet claim deleted", lambda d: row(d, "G2-PIN-COEFFECT")["unmet_claim_ids"].pop())
    reject("remaining condition deleted", lambda d: row(d, "G2-PIN-COEFFECT")["remaining_condition_ids"].pop())
    reject("assessed summary count wrong", lambda d: d["assessed_summary"].__setitem__("partial", 6))
    reject("base summary count wrong", lambda d: d["base_summary"].__setitem__("not_run", 10))
    reject("core verdict forged complete", lambda d: d.__setitem__("core_verdict", "complete"))
    reject("integrated verdict forged complete", lambda d: d.__setitem__("integrated_verdict", "complete"))
    reject("re_owned automatic pass", lambda d: row(d, "G2-PARK-SUCCESSOR-READY").__setitem__("assessed_result", "pass"))
    reject("deferred converted to NA", lambda d: row(d, "G2-PARK-DELIVERY-COMPLETION").__setitem__("assessed_result", "not_applicable"))
    reject("non-claim promoted to pass", lambda d: row(d, "G2-NC-01").__setitem__("assessed_result", "pass"))
    def nonclaim_ref(d: dict[str, Any]) -> None:
        row(d, "G2-NC-01")["evidence_refs"].append({
            "claim_id": "nc_01.stage0_not_gate_evidence",
            "gate": "base_pair",
            "lane": "base_pair.cleanup_proof",
            "witness_digest": trusted.base.receipt_digest,
        })
    reject("non-claim pseudo evidence credit", nonclaim_ref)
    def cross_row_lane(d: dict[str, Any]) -> None:
        row(d, "G2-PARK-SUCCESSOR-READY")["evidence_refs"][0]["lane"] = "terminal_barrier.exact_replay_successor"
    reject("cross-row stolen terminal lane", cross_row_lane)
    def fixture_producer_credit(d: dict[str, Any]) -> None:
        target = row(d, "G2-PARK-DEBT-MATRIX")
        target["evidence_refs"].append({
            "claim_id": "park_debt_matrix.outstanding_producer_matrix",
            "gate": "terminal_barrier",
            "lane": "terminal_barrier.debt_blocking_resolution",
            "witness_digest": next(item for item in trusted.supplemental_gates if item.gate == "terminal_barrier").terminal_digest,
        })
        target["assessed_result"] = "partial"
    reject("fixture/consumer evidence masquerades as debt production", fixture_producer_credit)
    def scanner_no_event_credit(d: dict[str, Any]) -> None:
        target = row(d, "G2-SCANNER-DRIVER")
        target["evidence_refs"].append({
            "claim_id": "scanner_driver.keyset_scan",
            "gate": "terminal_barrier",
            "lane": "terminal_barrier.no_event_dispatch_children",
            "witness_digest": next(item for item in trusted.supplemental_gates if item.gate == "terminal_barrier").terminal_digest,
        })
    reject("terminal no-event-child does not prove scanner recovery", scanner_no_event_credit)
    def base_inverse_expansion(d: dict[str, Any]) -> None:
        target = row(d, "G2-PIN-COEFFECT")
        target["evidence_refs"].append({
            "claim_id": "pin_coeffect.closed_coeffect_edge_set",
            "gate": "base.inverse",
            "lane": "b5_inverse.strict_seq_desc",
            "witness_digest": trusted.base.receipt_digest,
        })
    reject("base pass does not expand into unrelated pin residual", base_inverse_expansion)
    reject("top-level unknown field", lambda d: d.__setitem__("unexpected", True))
    reject("matrix digest tampered", lambda d: d.__setitem__("matrix_row_set_digest", "0" * 64))
    reject("scope digest tampered", lambda d: d.__setitem__("scope_manifest_digest", "0" * 64))
    reject("document digest not resealed", lambda d: row(d, "G2-PIN-COEFFECT").__setitem__("assessed_result", "pass"), resealed=False, match="digest")
    reject("bool base case count", lambda d: d["base"].__setitem__("case_count", True), match="int")
    reject("unknown supplemental profile", lambda d: d["supplemental_gates"][0].__setitem__("profile", "bad"))
    def wrong_supplemental_digest(d: dict[str, Any]) -> None:
        d["supplemental_gates"][1]["terminal_digest"] = d["supplemental_gates"][2]["terminal_digest"]
    reject("supplemental terminal digests swapped", wrong_supplemental_digest)
    reject("source head uppercase", lambda d: d["source"].__setitem__("head", "A" * 40))
    def swap_document_rows(d: dict[str, Any]) -> None:
        d["rows"][0], d["rows"][1] = d["rows"][1], d["rows"][0]
    reject("document row order swapped", swap_document_rows)
    def evidence_ref_extra_key(d: dict[str, Any]) -> None:
        row(d, "G2-INVERSE-TEARDOWN")["evidence_refs"][0]["mode"] = "base"
    reject("evidence ref unknown field", evidence_ref_extra_key)
    def bad_residual_reference(d: dict[str, Any]) -> None:
        row(d, "G2-PIN-COEFFECT")["remaining_condition_ids"][0] = "missing.condition"
    reject("document residual reference invalid", bad_residual_reference)


def test_module_import_purity() -> None:
    source = (ROOT / "v29/g2_cross_coverage.py").read_text(encoding="utf-8")
    tree = ast.parse(source)

    class TopLevelIOVisitor(ast.NodeVisitor):
        def __init__(self) -> None:
            self.depth = 0
            self.offenders: list[str] = []

        def visit_FunctionDef(self, node: ast.AST) -> None:
            self.depth += 1
            self.generic_visit(node)
            self.depth -= 1

        def visit_AsyncFunctionDef(self, node: ast.AST) -> None:
            self.visit_FunctionDef(node)

        def visit_ClassDef(self, node: ast.AST) -> None:
            self.depth += 1
            self.generic_visit(node)
            self.depth -= 1

        def visit_Call(self, node: ast.Call) -> None:
            if self.depth == 0:
                name = ""
                if isinstance(node.func, ast.Attribute):
                    base = node.func.value.id if isinstance(node.func.value, ast.Name) else ""
                    name = base + "." + node.func.attr
                elif isinstance(node.func, ast.Name):
                    name = node.func.id
                if name in {"open", "os.open", "subprocess.Popen", "subprocess.run", "Path.read_bytes", "Path.read_text"}:
                    self.offenders.append(name)
            self.generic_visit(node)

    visitor = TopLevelIOVisitor()
    visitor.visit(tree)
    check(not visitor.offenders, "cross-coverage module performs no top-level I/O calls")
    check(cc.run_failure("base", "base_output").stage == "base", "public run failure stage is retained")


def source_record(path: str, content: str = "x", mode: str = "0o644") -> dict[str, Any]:
    data = content.encode("utf-8")
    return {"path": path, "type": "file", "mode": mode, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def make_source_snapshot(*, drift: bool = False) -> cc.SourceSnapshot:
    records = []
    for spec in cc.SUPPLEMENTAL_GATE_SPECS:
        records.append(source_record(spec.entry_path, "source:" + spec.gate))
    records.append(source_record("v29/migrations.py", "migrations"))
    suffix = "drift" if drift else "stable"
    return cc.SourceSnapshot(
        head="b" * 40,
        head_tree_digest=hx("tree" + suffix),
        tracked_source_digest=hx("tracked" + suffix),
        binding_set_digest=cc.EXPECTED_BINDING_SET_DIGEST,
        candidate_source_digest=hx("candidate" + suffix),
        dependency_records=tuple(records),
        tracked_paths=tuple(sorted(record["path"] for record in records)),
        untracked_shadows=(),
    )


def test_source_binding_pure_logic() -> None:
    records = [source_record("a.py", "one"), source_record("dir/b.sql", "two", "0o600")]
    digest = cc.binding_set_digest_from_records(records)
    check(digest == cc.binding_set_digest_from_records(list(reversed(records))), "binding digest is order-independent over sorted canonical records")
    check(digest != cc.binding_set_digest_from_records([source_record("a.py", "changed"), records[1]]), "binding digest changes with file bytes")
    check(digest != cc.binding_set_digest_from_records([dict(records[0], mode="0o600"), records[1]]), "binding digest changes with mode")
    check(digest != cc.tracked_source_digest_from_records(records), "binding and tracked-source digest domains differ")
    check(cc.candidate_source_digest_from_records(records) != cc.tracked_source_digest_from_records(records), "candidate and tracked digest domains differ")
    expect_rejection("inventory bad sha", lambda: cc.binding_set_digest_from_records([dict(records[0], sha256="bad")]))
    expect_rejection("inventory path escape", lambda: cc.binding_set_digest_from_records([dict(records[0], path="../x.py")]))
    expect_rejection("inventory absolute path", lambda: cc.binding_set_digest_from_records([dict(records[0], path="/x.py")]))
    check(cc.head_tree_digest_from_raw(b"tree") != cc.head_tree_digest_from_raw(b"tree2"), "HEAD tree raw bytes affect digest")
    check(cc.head_tree_digest_from_raw(b"tree") != hx("tree"), "HEAD tree digest is domain separated")
    # Fixed fixture vectors: SHA256(domain || NUL || sorted length-prefixed fields).
    check(digest == "3e3c9e78342f709fe48547c12b40ddd43b530d6479a813bf1c33386bb0f3622c", "binding digest fixed vector")
    check(cc.tracked_source_digest_from_records(records) == "00a8781f56fcfa26ce290c6ae62880a921ee2663b540d8e362dba006bc85b3b1", "tracked digest fixed vector")
    check(cc.candidate_source_digest_from_records(records) == "21ede6be70fb05eb3c91eb5e69868366824775242c5783b99ab96c36955db099", "candidate digest fixed vector")
    check(cc.head_tree_digest_from_raw(b"tree") == "a62a23c96267f2488eef8bb53d7c2a41c4e4e5aa54c0ab4b7ef82c6ffa67fa1b", "tree digest fixed vector")
    check(set(cc.G2_REQUIRED_ARTIFACT_PATHS) <= cc.SOURCE_EXACT_DEPENDENCIES, "source admission covers every receipt artifact")

    tracked = sorted(cc.SOURCE_EXACT_DEPENDENCIES)
    selected = cc.select_source_dependency_paths(tracked)
    check(set(cc.SOURCE_EXACT_DEPENDENCIES) <= set(selected), "selector includes every exact dependency")
    check(not any(path in cc.CANDIDATE_SOURCE_PATHS for path in selected), "selector excludes the three candidate files")
    tracked_extra = tracked + ["v29/runtime/new_runtime.py", "v29/runtime/notes.txt", "v29/g2_cross_coverage.py"]
    selected_extra = cc.select_source_dependency_paths(tracked_extra)
    check("v29/runtime/new_runtime.py" in selected_extra, "selector conservatively includes new runtime source")
    check("v29/runtime/notes.txt" not in selected_extra, "selector excludes non-source notes")
    check("v29/g2_cross_coverage.py" not in selected_extra, "candidate module is not self-included in binding set")
    missing = [path for path in tracked if path != sorted(cc.SOURCE_EXACT_DEPENDENCIES)[0]]
    expect_rejection("selector missing exact dependency", lambda: cc.select_source_dependency_paths(missing))
    shadow_tracked = [
        "pyproject.toml",
        "tools/compose_schema_v2.py",
        "v29/__init__.py",
        "v29/runtime/__init__.py",
        "v29/runtime/runner.py",
        "v29/tests/test_agent_loop.py",
    ]
    shadow_rejected = cc.detect_import_shadow_paths(shadow_tracked, [
        "v29/runtime/runner.py",
        "v29/cordis/runner.py",
        "tools/runner.py",
        "v29/tests/__init__.py",
        "v29/runtime/json.py",
        "v29/json.py",
        "uv.toml",
        "v29/runtime/shadow.cpython-312.pyc",
        "v29/runtime/runner.cpython-312.so",
        "runner.py",
    ])
    check(shadow_rejected == (
        "runner.py",
        "tools/runner.py",
        "uv.toml",
        "v29/cordis/runner.py",
        "v29/json.py",
        "v29/runtime/json.py",
        "v29/runtime/runner.cpython-312.so",
        "v29/runtime/runner.py",
        "v29/runtime/shadow.cpython-312.pyc",
        "v29/tests/__init__.py",
    ), "module-name, package __init__, root config, native and bytecode import shadows rejected")
    shadow_allowed = cc.detect_import_shadow_paths(shadow_tracked, [
        "v29/tests/fv2_final_migration_revalidation_harness.py",
        "v29/tests/test_fv2_validation.py",
        "v29/validation/__init__.py",
        "v29/validation/artifact_keys.py",
        "v29/validation/candidate/c2-input-bundle.c2-r1.json",
        "v29/runtime/runner.sql",
        "tools/unrelated_fixture.sql",
        "v29/runtime/__pycache__/runner.cpython-312.pyc",
        *cc.CANDIDATE_SOURCE_PATHS,
        "docs/note.md",
    ])
    check(shadow_allowed == (), "unrelated untracked tests, validation files and caches are not import shadows")
    before = make_source_snapshot()
    cc.assert_source_snapshot_stable(before, make_source_snapshot())
    check(True, "identical source snapshot positive")
    expect_rejection("source drift detected", lambda: cc.assert_source_snapshot_stable(before, make_source_snapshot(drift=True)))
    expect_rejection("unterminated NUL paths", lambda: cc._nul_paths(b"a.py"))
    check(cc._nul_paths(b"a.py\x00b.py\x00") == ("a.py", "b.py"), "NUL path list parses")


def test_environment_scrub_contract() -> None:
    from v29.environment_policy import child_environment

    env, proof = child_environment({
        "PATH": "/bin", "HOME": "/home/test", "PGHOST": "db", "DEEPSEEK_API_KEY": "secret",
        "CUSTOM": "x", "LC_ALL": "C", "PYTHONPATH": "python-injection", "PYTHONHOME": "other-home",
    })
    check(env.get("PATH") == "/bin" and env.get("HOME") == "/home/test", "environment scrub keeps required local keys")
    check("PGHOST" not in env and "DEEPSEEK_API_KEY" not in env and "CUSTOM" not in env, "PG/secret/non-allowlisted keys removed")
    check(not {"PYTHONPATH", "PYTHONHOME"} & env.keys(), "Python path injection settings removed")
    check(env.get("PYTHONDONTWRITEBYTECODE") == "1", "Python bytecode injection disabled in child environment")
    check(proof["key_values_copied"] is False and proof["key_names_copied"] is False, "environment proof copies no key names or values")
    check(proof["enforcement_state"] == "enforced", "environment proof is enforced")


def minimal_base_docs(matrix_rows: Any, run_id: str, receipt_digest: str, coverage_digest: str) -> tuple[dict[str, Any], dict[str, Any]]:
    started = "2026-12-22T00:00:00Z"
    finished = "2026-12-22T00:00:00Z"
    results = derive_matrix_results_g2(matrix_rows, green_gate_results_g2(), receipt_ready=True)
    receipt = {
        "run_id": run_id,
        "receipt_digest": receipt_digest,
        "gates": [{"name": spec.name, "case_count": spec.accepted_cases} for spec in G2_GATE_SPECS],
        "gate_set_digest": hx("fixture gate set"),
        "started_at": started,
        "finished_at": finished,
        "command": list(G2_COMMAND),
    }
    coverage = {
        "run_id": run_id,
        "receipt_digest": receipt_digest,
        "coverage_digest": coverage_digest,
        "matrix_row_set_digest": matrix_row_set_digest_g2(matrix_rows.rows),
        "started_at": started,
        "finished_at": finished,
        "command": list(G2_COMMAND),
        "verdict": "incomplete",
        "rows": [
            {"row_id": row.row_id, "result": result}
            for row, result in zip(matrix_rows.rows, results)
        ],
    }
    return receipt, coverage


def base_output_for(observation: cc.BaseOutputObservation) -> str:
    return (
        "noise\n"
        f"g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass started={observation.started_at}\n"
        f"g2_evidence=pass run_id={observation.run_id} gates=8 cases=2585 receipt_digest={observation.receipt_digest} "
        f"coverage_digest={observation.coverage_digest} matrix_row_set_digest={observation.matrix_row_set_digest}\n"
    )


def make_base_observation(matrix_rows: Any) -> cc.BaseOutputObservation:
    return cc.BaseOutputObservation(
        "2026-12-22T00:00:00Z",
        "44444444-aaaa-6666-7777-888888888888",
        hx("receipt"),
        hx("coverage"),
        matrix_row_set_digest_g2(matrix_rows.rows),
    )


def write_private_file(path: Path, payload: bytes) -> None:
    path.write_bytes(payload)
    os.chmod(path, 0o600)


def test_base_output_and_freshness(matrix_rows: Any) -> None:
    observation = make_base_observation(matrix_rows)
    output = base_output_for(observation)
    parsed = cc.parse_base_accept_output(output)
    check(parsed == observation, "base output positive parses exact terminal pair")
    expect_rejection("base duplicate evidence", lambda: cc.parse_base_accept_output(output + output.splitlines()[-1] + "\n"))
    expect_rejection("base trailing noise", lambda: cc.parse_base_accept_output(output + "tail\n"))
    expect_rejection("base reversed terminals", lambda: cc.parse_base_accept_output("\n".join(reversed(output.strip().splitlines()[-2:])) + "\n"))
    expect_rejection("base not_run rejected", lambda: cc.parse_base_accept_output("[not_run] postgresql_unavailable\n"))
    expect_rejection("base static preflight fail", lambda: cc.parse_base_accept_output("static_preflight=fail\n" + output))
    wrong = cc.BaseOutputObservation(observation.started_at, observation.run_id, "0" * 63, observation.coverage_digest, observation.matrix_row_set_digest)
    expect_rejection("base malformed digest", lambda: cc.parse_base_accept_output(base_output_for(wrong)))
    expect_rejection("base uppercase uuid", lambda: cc.parse_base_accept_output(base_output_for(replace(observation, run_id=observation.run_id.upper()))))

    receipt, coverage = minimal_base_docs(matrix_rows, observation.run_id, observation.receipt_digest, observation.coverage_digest)
    receipt_bytes = canonical_json_bytes(receipt)
    coverage_bytes = canonical_json_bytes(coverage)
    calls: list[tuple[Any, Any]] = []
    validated = cc.validate_base_pair_bytes(
        receipt_bytes, coverage_bytes, observation, matrix_rows,
        "2026-12-22T00:00:00Z", "2026-12-22T00:00:00Z",
        lambda r, c: calls.append((r, c)),
    )
    check(validated.base_observation().row_results["G2-INVERSE-TEARDOWN"] == "pass", "base freshness positive derives green row results")
    check(len(calls) == 1, "full pair validator invoked exactly once")
    expect_rejection("base rejects noncanonical bytes", lambda: cc.validate_base_pair_bytes(
        receipt_bytes + b"\n", coverage_bytes, observation, matrix_rows, observation.started_at, observation.started_at, lambda _r, _c: None,
    ))
    expect_rejection("terminal matrix digest mismatch even with correct pair", lambda: cc.validate_base_pair_bytes(
        receipt_bytes, coverage_bytes, replace(observation, matrix_row_set_digest=hx("wrong matrix")),
        matrix_rows, observation.started_at, observation.started_at, lambda _r, _c: None,
    ))

    def reject(label: str, mutate_receipt: Callable[[dict[str, Any]], None] | None = None, mutate_coverage: Callable[[dict[str, Any]], None] | None = None) -> None:
        r = copy.deepcopy(receipt)
        c = copy.deepcopy(coverage)
        if mutate_receipt: mutate_receipt(r)
        if mutate_coverage: mutate_coverage(c)
        expect_rejection(label, lambda: cc.validate_base_pair_bytes(
            canonical_json_bytes(r), canonical_json_bytes(c), observation, matrix_rows,
            "2026-12-22T00:00:00Z", "2026-12-22T00:00:00Z", lambda _r, _c: None,
        ))

    reject("base run_id mismatch", mutate_receipt=lambda r: r.__setitem__("run_id", "55555555-5555-5555-5555-555555555555"))
    reject("base coverage backlink wrong", mutate_coverage=lambda c: c.__setitem__("receipt_digest", "0" * 64))
    reject("base matrix digest wrong", mutate_coverage=lambda c: c.__setitem__("matrix_row_set_digest", "0" * 64))
    reject("base pair time mismatch", mutate_coverage=lambda c: c.__setitem__("finished_at", "2026-12-22T00:00:01Z"))
    reject("base outside invocation window", mutate_receipt=lambda r: r.__setitem__("started_at", "2026-12-21T23:59:59Z"))
    reject("base accept/receipt start mismatch", mutate_receipt=lambda r: r.__setitem__("started_at", "2026-12-22T00:00:01Z"))
    reject("base row result tampered", mutate_coverage=lambda c: c["rows"][8].__setitem__("result", "pass"))
    reject("base row missing", mutate_coverage=lambda c: c["rows"].pop())

    with tempfile.TemporaryDirectory() as temp_dir:
        receipt_dir = Path(temp_dir).resolve()
        receipt_name, coverage_name = cc.base_pair_names(observation.run_id)
        write_private_file(receipt_dir / receipt_name, receipt_bytes)
        write_private_file(receipt_dir / coverage_name, coverage_bytes)
        got = cc.read_fresh_base_pair(receipt_dir, frozenset(), observation)
        check(got == (receipt_bytes, coverage_bytes), "fresh base pair positive reads exact bytes")
        expect_rejection("base pre-existing run file", lambda: cc.read_fresh_base_pair(receipt_dir, frozenset({receipt_name}), observation))
        expect_rejection("base missing pair file", lambda: cc.read_fresh_base_pair(receipt_dir, frozenset(), replace(observation, run_id="55555555-5555-5555-5555-555555555555")))
        os.chmod(receipt_dir / receipt_name, 0o644)
        expect_rejection("base receipt wrong mode", lambda: cc.read_fresh_base_pair(receipt_dir, frozenset(), observation))
        os.chmod(receipt_dir / receipt_name, 0o600)
        os.unlink(receipt_dir / coverage_name)
        os.symlink(receipt_name, receipt_dir / coverage_name)
        expect_rejection("base coverage symlink", lambda: cc.read_fresh_base_pair(receipt_dir, frozenset(), observation))


def test_private_storage_contract() -> None:
    payload = canonical_json_bytes({"ok": True})
    digest = hashlib.sha256(payload).hexdigest()
    run_id = "66666666-7777-8888-9999-000000000000"
    with tempfile.TemporaryDirectory() as temp_dir_raw:
        temp_dir = os.path.realpath(temp_dir_raw)
        directory = Path(temp_dir) / "cross"
        calls: list[bytes] = []
        record = cc.write_cross_document_private(directory, run_id, payload, lambda data: calls.append(data))
        final = directory / (run_id + "-cross-coverage.json")
        check(record["sha256"] == digest and record["mode"] == 0o600, "storage positive record digest/mode")
        check(final.read_bytes() == payload and stat.S_IMODE(final.stat().st_mode) == 0o600, "storage final bytes and mode positive")
        check(stat.S_IMODE(directory.stat().st_mode) == 0o700, "storage directory mode is 0700")
        check(len(calls) == 2 and calls[0] == payload and calls[1] == payload, "staging and final readback validators both ran")
        check(not (directory / (run_id + "-cross-coverage.json.staging")).exists(), "staging removed after successful publish")
        before = final.read_bytes()
        expect_rejection("storage duplicate run id", lambda: cc.write_cross_document_private(directory, run_id, b"replacement", lambda _d: None))
        check(final.read_bytes() == before, "duplicate publish leaves existing bytes unchanged")
        other = "77777777-7777-7777-7777-777777777777"
        staging = directory / (other + "-cross-coverage.json.staging")
        staging.write_bytes(b"foreign")
        expect_rejection("foreign staging collision", lambda: cc.write_cross_document_private(directory, other, payload, lambda _d: None))
        check(staging.read_bytes() == b"foreign", "foreign pre-existing staging is not deleted")
        validator_failure = cc.run_failure("storage_verify", "validator")
        def bad_validator(_data: bytes) -> None:
            raise validator_failure
        another = "88888888-8888-8888-8888-888888888888"
        expect_rejection("validator failure cleans own staging", lambda: cc.write_cross_document_private(directory, another, payload, bad_validator))
        check(not (directory / (another + "-cross-coverage.json")).exists(), "failed validation leaves no final file")
        check(not (directory / (another + "-cross-coverage.json.staging")).exists(), "failed validation removes own staging")

    with tempfile.TemporaryDirectory() as temp_dir_raw:
        temp_dir = os.path.realpath(temp_dir_raw)
        directory = Path(temp_dir) / "cross"
        directory.mkdir(mode=0o755)
        os.chmod(directory, 0o755)
        expect_rejection("wrong evidence directory mode", lambda: cc.write_cross_document_private(directory, run_id, payload, lambda _d: None))
    with tempfile.TemporaryDirectory() as temp_dir_raw:
        temp_dir = os.path.realpath(temp_dir_raw)
        target = Path(temp_dir) / "target"
        target.mkdir(mode=0o700)
        link = Path(temp_dir) / "cross"
        os.symlink(target, link)
        expect_rejection("evidence directory symlink", lambda: cc.write_cross_document_private(link, run_id, payload, lambda _d: None))


def build_cross_run_fixture(matrix_rows: Any, manifest: dict[str, Any], temp_dir: Path) -> dict[str, Any]:
    temp_dir = Path(os.path.realpath(temp_dir))
    observation = make_base_observation(matrix_rows)
    receipt, coverage = minimal_base_docs(matrix_rows, observation.run_id, observation.receipt_digest, observation.coverage_digest)
    receipt_dir = temp_dir / "receipts"
    receipt_dir.mkdir(mode=0o700)
    receipt_name, coverage_name = cc.base_pair_names(observation.run_id)
    commands: list[tuple[str, ...]] = []
    supplemental_failures: dict[str, tuple[int, str]] = {}

    def command_runner(argv: Sequence[str], timeout: int) -> cc.LocalCommandResult:
        argv_tuple = tuple(argv)
        commands.append(argv_tuple)
        check(timeout in {cc.BASE_TIMEOUT_SECONDS, cc.SUPPLEMENTAL_TIMEOUT_SECONDS, cc.LOCAL_PREFLIGHT_TIMEOUT_SECONDS}, "runner receives finite fixed timeout")
        if argv_tuple == cc.BASE_ACCEPT_ARGV:
            write_private_file(receipt_dir / receipt_name, canonical_json_bytes(receipt))
            write_private_file(receipt_dir / coverage_name, canonical_json_bytes(coverage))
            return cc.LocalCommandResult(argv_tuple, 0, base_output_for(observation).encode())
        for spec in cc.SUPPLEMENTAL_GATE_SPECS:
            if argv_tuple == cc.fixed_supplemental_argv(spec):
                exit_code, output = supplemental_failures.get(spec.gate, (0, spec.terminal_line + "\n"))
                return cc.LocalCommandResult(argv_tuple, exit_code, output.encode())
        raise AssertionError("unexpected argv: " + repr(argv_tuple))

    source = make_source_snapshot()
    fixture = {
        "observation": observation,
        "receipt_dir": receipt_dir,
        "receipt_path": receipt_dir / receipt_name,
        "coverage_path": receipt_dir / coverage_name,
        "storage_dir": temp_dir / "cross",
        "commands": commands,
        "supplemental_failures": supplemental_failures,
        "source": source,
        "hooks": cc.CrossRunnerHooks(
            command_runner=command_runner,
            source_snapshotter=lambda: source,
            pair_validator=lambda _r, _c: None,
            storage_ignore_checker=lambda: True,
            uuid_factory=lambda: "99999999-aaaa-bbbb-cccc-dddddddddddd",
            clock=lambda: "2026-12-22T00:00:00Z",
        ),
        "matrix_rows": matrix_rows,
        "manifest": manifest,
    }
    return fixture


def execute_fixture(fixture: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    return cc.execute_cross_coverage(
        matrix_rows=fixture["matrix_rows"],
        scope_manifest=fixture["manifest"],
        hooks=fixture["hooks"],
        storage_directory=fixture["storage_dir"],
        receipt_directory=fixture["receipt_dir"],
    )


def test_cross_runner_orchestration(matrix_rows: Any, manifest: dict[str, Any]) -> None:
    with tempfile.TemporaryDirectory() as temp_raw:
        fixture = build_cross_run_fixture(matrix_rows, manifest, Path(temp_raw))
        line, document = execute_fixture(fixture)
        commands = fixture["commands"]
        expected = [cc.BASE_ACCEPT_ARGV] + [cc.fixed_supplemental_argv(spec) for spec in cc.SUPPLEMENTAL_GATE_SPECS]
        check(commands == expected, "runner executes base then A/S/T exactly once in serial order")
        check(line.startswith("g2_cross_coverage=pass run_id=99999999-aaaa-bbbb-cccc-dddddddddddd "), "success line uses fixed public format")
        check(document["assessed_summary"] == {"pass": 2, "partial": 7, "not_run": 6, "not_applicable": 7}, "orchestrated document derives 2/7/6/7")
        final = fixture["storage_dir"] / "99999999-aaaa-bbbb-cccc-dddddddddddd-cross-coverage.json"
        check(final.exists() and final.read_bytes() == canonical_json_bytes(document), "orchestrated run publishes exact private document")
        check(stat.S_IMODE(final.stat().st_mode) == 0o600, "orchestrated final evidence is 0600")
        check(commands[0] == (cc.PYTHON_INTERNAL, "-m", "v29.migrations", "accept", "--profile", "g2"), "base uses local Python directly")
        check(commands[1] == (cc.PYTHON_INTERNAL, "v29/tests/test_cordis_role_audit.py"), "role audit has no live flag")
        check(all(command[-1] == "--live" for command in commands[2:]), "slots and barrier explicitly request live")

    with tempfile.TemporaryDirectory() as temp_raw:
        fixture = build_cross_run_fixture(matrix_rows, manifest, Path(temp_raw))
        fixture["supplemental_failures"]["role_audit"] = (1, "[failed] synthetic role failure\n")
        error = None
        try:
            execute_fixture(fixture)
        except cc.G2CrossRunError as exc:
            error = exc
        check(error is not None and error.stage == "role_audit" and error.reason == "output_contract", "role failure surfaces fixed stage/reason")
        check(fixture["commands"] == [cc.BASE_ACCEPT_ARGV, cc.fixed_supplemental_argv(cc.SUPPLEMENTAL_SPEC_BY_GATE["role_audit"])], "role failure is fail-fast before slots/terminal")
        check(not list(fixture["storage_dir"].iterdir()), "failed terminal leaves no evidence")

    with tempfile.TemporaryDirectory() as temp_raw:
        fixture = build_cross_run_fixture(matrix_rows, manifest, Path(temp_raw))
        fixture["supplemental_failures"]["slots"] = (2, "[not_run] v29 g3s slots live; reason=postgresql_unavailable; cases=200; vectors_pass=0\n")
        error = None
        try:
            execute_fixture(fixture)
        except cc.G2CrossRunError as exc:
            error = exc
        check(error is not None and error.stage == "slots" and error.reason == "postgresql_unavailable", "PG unavailable maps to not_run stage/reason")
        check(len(fixture["commands"]) == 3, "slots PG failure stops before terminal barrier")

    with tempfile.TemporaryDirectory() as temp_raw:
        fixture = build_cross_run_fixture(matrix_rows, manifest, Path(temp_raw))
        drifted = make_source_snapshot(drift=True)
        calls = {"count": 0}
        def drifting_snapshot() -> cc.SourceSnapshot:
            calls["count"] += 1
            return fixture["source"] if calls["count"] == 1 else drifted
        fixture["hooks"] = replace(fixture["hooks"], source_snapshotter=drifting_snapshot)
        error = None
        try:
            execute_fixture(fixture)
        except cc.G2CrossRunError as exc:
            error = exc
        check(error is not None and error.stage == "stability" and error.reason == "source_drift", "post-base source drift is fail-fast")
        check(fixture["commands"] == [cc.BASE_ACCEPT_ARGV], "source drift prevents all supplemental gates")

    with tempfile.TemporaryDirectory() as temp_raw:
        fixture = build_cross_run_fixture(matrix_rows, manifest, Path(temp_raw))
        fixture["hooks"] = replace(fixture["hooks"], storage_ignore_checker=lambda: False)
        error = None
        try:
            execute_fixture(fixture)
        except cc.G2CrossRunError as exc:
            error = exc
        check(error is not None and error.stage == "storage_prepare" and error.reason == "not_ignored", "non-ignored storage root fails before execution")
        check(fixture["commands"] == [], "storage preflight failure executes no gates")

    with tempfile.TemporaryDirectory() as temp_raw:
        fixture = build_cross_run_fixture(matrix_rows, manifest, Path(temp_raw))
        final_name = "99999999-aaaa-bbbb-cccc-dddddddddddd-cross-coverage.json"
        fixture["storage_dir"].mkdir(mode=0o700)
        existing = fixture["storage_dir"] / final_name
        write_private_file(existing, b"existing")
        error = None
        try:
            execute_fixture(fixture)
        except cc.G2CrossRunError as exc:
            error = exc
        check(error is not None and error.stage == "storage_prepare" and error.reason == "duplicate_run_id", "existing final blocks execution before base")
        check(not fixture["commands"], "duplicate id launches no gate")
        check(existing.read_bytes() == b"existing", "duplicate final evidence bytes remain unchanged")

    with tempfile.TemporaryDirectory() as temp_raw:
        fixture = build_cross_run_fixture(matrix_rows, manifest, Path(temp_raw))
        original_runner = fixture["hooks"].command_runner
        def mutating_runner(argv: Sequence[str], timeout: int) -> cc.LocalCommandResult:
            result = original_runner(argv, timeout)
            if tuple(argv) == cc.fixed_supplemental_argv(cc.SUPPLEMENTAL_SPEC_BY_GATE["terminal_barrier"]):
                with fixture["receipt_path"].open("ab") as handle:
                    handle.write(b" ")
            return result
        fixture["hooks"] = replace(fixture["hooks"], command_runner=mutating_runner)
        error = None
        try:
            execute_fixture(fixture)
        except cc.G2CrossRunError as exc:
            error = exc
        check(error is not None and error.stage == "base" and error.reason == "base_mutated", "base pair mutation before publication is rejected")
        check(len(fixture["commands"]) == 4, "base mutation is detected after controlled gates without retry")


def test_source_snapshot_io() -> None:
    with tempfile.TemporaryDirectory() as temp_raw:
        root = Path(temp_raw).resolve()
        fixture_path = "v29/tests/cordis_b5_fixture.py"
        inputs = [fixture_path, *cc.CANDIDATE_SOURCE_PATHS, "unrelated-link"]
        for path in inputs[:-1]:
            candidate = root / path
            candidate.parent.mkdir(parents=True, exist_ok=True)
            candidate.write_bytes(b"x")
            candidate.chmod(0o644)
        (root / "unrelated-link").symlink_to("absent-target")
        tracked = inputs[:]
        ignored: list[str] = []

        def git(argv: Sequence[str], _timeout: float) -> cc.LocalCommandResult:
            if argv[1] == "rev-parse":
                data = b"a" * 40 + b"\n"
            elif argv[1] == "ls-tree":
                data = b"tree"
            else:
                paths = ignored if "--ignored" in argv else [] if "--others" in argv else tracked
                data = b"".join(path.encode() + b"\x00" for path in paths)
            return cc.LocalCommandResult(tuple(argv), 0, data)

        def snapshot() -> cc.SourceSnapshot:
            return cc.collect_source_snapshot(root, git)

        digest = cc.binding_set_digest_from_records([source_record(fixture_path)])
        with patch.object(cc, "SOURCE_EXACT_DEPENDENCIES", {fixture_path}), patch.object(cc, "EXPECTED_BINDING_SET_DIGEST", digest):
            baseline = snapshot()
            check(baseline.binding_set_digest == digest, "unrelated dangling tracked link hashes only the link")
            ignored.append("v29/__pycache__/cross.cpython-312.pyc")
            check(snapshot().binding_set_digest == digest, "ordinary __pycache__ bytecode cache is not an import shadow")
            ignored.append("v29/runtime/shadow.cpython-312.pyc")
            expect_rejection("sourceless bytecode outside __pycache__ shadow", snapshot, "source_shadow")
            ignored.clear()
            ignored.append("v29/runtime/evil.cpython-312.pyc")
            expect_rejection("ignored non-cache bytecode shadow", snapshot, "source_shadow")
            ignored.clear()
            untracked_extra = [
                "v29/tests/fv2_final_migration_revalidation_harness.py",
                "v29/tests/test_fv2_validation.py",
                "v29/validation/__init__.py",
                "v29/validation/artifact_keys.py",
            ]
            def git_with_untracked(argv: Sequence[str], timeout: float) -> cc.LocalCommandResult:
                if "--others" in argv and "--ignored" not in argv:
                    data = b"".join(path.encode() + b"\x00" for path in untracked_extra)
                    return cc.LocalCommandResult(tuple(argv), 0, data)
                return git(argv, timeout)
            check(
                cc.collect_source_snapshot(root, git_with_untracked).binding_set_digest == digest,
                "unrelated untracked test and validation files pass source snapshot admission",
            )
            untracked_extra.append("v29/tests/test_agent_loop.py")
            tracked.append("v29/tests/test_agent_loop.py")
            try:
                cc.collect_source_snapshot(root, git_with_untracked)
                raise AssertionError("same-module untracked shadow was not rejected")
            except cc.G2CrossRunError as exc:
                check(exc.reason == "source_shadow", "same-module untracked shadow rejected as source_shadow")
            tracked.pop()
            untracked_extra.pop()
            tracked.remove(fixture_path)
            expect_rejection("worktree dependency cannot substitute missing tracked identity", snapshot, "source_missing")
            tracked.append(fixture_path)
            (root / fixture_path).chmod(0o755)
            expect_rejection("entry mode drift fails preflight", snapshot, "source_mismatch")
            (root / fixture_path).chmod(0o644)
            (root / fixture_path).write_bytes(b"changed")
            expect_rejection("transitive fixture byte drift fails preflight", snapshot, "source_mismatch")
            (root / fixture_path).unlink()
            (root / fixture_path).symlink_to("../../unrelated-link")
            expect_rejection("tracked execution input may not be a symlink", snapshot, "symlink_denied")


def test_publish_failures(matrix_rows: Any, manifest: dict[str, Any]) -> None:
    with tempfile.TemporaryDirectory() as temp_raw:
        fixture = build_cross_run_fixture(matrix_rows, manifest, Path(temp_raw))
        initial = fixture["source"]
        seen = 0

        def final_drift() -> cc.SourceSnapshot:
            nonlocal seen
            seen += 1
            return initial if seen < 8 else replace(initial, head="d" * 40)

        fixture["hooks"] = replace(fixture["hooks"], source_snapshotter=final_drift)
        expect_rejection("post-link source drift", lambda: execute_fixture(fixture), "source_drift")
        check(seen == 8 and not list(fixture["storage_dir"].iterdir()), "post-link verification rolls back this publication")
        check(fixture["receipt_path"].exists() and fixture["coverage_path"].exists(), "post-link failure preserves base evidence")

    with tempfile.TemporaryDirectory() as temp_raw:
        directory = Path(temp_raw).resolve() / "cross"
        run_id = "66666666-7777-8888-9999-000000000000"
        final = directory / cc.cross_document_name(run_id)
        write = lambda validate: cc.write_cross_document_private(directory, run_id, b"data", validate)
        with patch.object(cc.os, "write", return_value=0):
            expect_rejection("zero-length write", lambda: write(lambda _b: None), "write_failed")
        check(not list(directory.iterdir()), "failed write leaves no staging")
        with patch.object(cc.os, "fsync", side_effect=OSError("synthetic failure")):
            expect_rejection("failed fsync cannot report verified rollback", lambda: write(lambda _b: None), "rollback_failed")
        check(not list(directory.iterdir()), "failed fsync leaves no final file")
        expect_rejection("publish race", lambda: write(lambda _b: final.write_bytes(b"existing")), "publish_exists")
        check(final.read_bytes() == b"existing" and len(list(directory.iterdir())) == 1, "no-clobber race retains existing bytes")


def test_process_failure_contract(matrix_rows: Any, manifest: dict[str, Any]) -> None:
    for fault in ("timeout", "output_limit", "output_decode", "output_contract", "spawn_failure", "interrupted"):
        with tempfile.TemporaryDirectory() as temp_raw:
            fixture = build_cross_run_fixture(matrix_rows, manifest, Path(temp_raw))
            run = fixture["hooks"].command_runner

            def child(argv: Sequence[str], timeout: float) -> cc.LocalCommandResult:
                if tuple(argv) == cc.BASE_ACCEPT_ARGV:
                    return run(argv, timeout)
                fixture["commands"].append(tuple(argv))
                if fault == "spawn_failure":
                    raise cc.run_failure("preflight", fault)
                if fault == "interrupted":
                    raise KeyboardInterrupt
                return cc.LocalCommandResult(
                    tuple(argv) if fault != "output_contract" else ("other",), 0, b"\xff",
                    timed_out=fault == "timeout", output_limited=fault == "output_limit",
                )

            fixture["hooks"] = replace(fixture["hooks"], command_runner=child)
            expect_rejection(fault, lambda: execute_fixture(fixture), "role_audit/" + fault)
            check(len(fixture["commands"]) == 2 and not list(fixture["storage_dir"].iterdir()), "child failure is fail-fast and emits no document")
    check(not cc._postgresql_unavailable("slots", 2, "[failed] incidental postgresql_unavailable\n"), "incidental PG text cannot downgrade failure")


def test_real_pair_validator_static_generation(matrix_rows: Any) -> None:
    import v29.g2_evidence as ev
    import v29.migrations as migrations
    from v29.tests import test_g2_evidence as tge

    registry = migrations._load_step_registry(profile="g2")
    manifest = migrations._load_g2_guarded_ddl_manifest()
    migrations._validate_g2_guarded_step(registry.steps[7])
    artifact_digests = migrations._g2_artifact_digests(ev)
    generation = {
        "command": ev.G2_GENERATION_COMMAND,
        "result": "pass",
        "schema_v2_sha256": artifact_digests["v29/cordis/schema_v2.sql"],
        "manifest_sha256": artifact_digests["v29/cordis/guarded_ddl_manifest.json"],
        "step_sha256": manifest["step_sha256"],
        "function_count": manifest["function_count"],
        "declared_function_count": len(manifest["functions"]),
        "stub_replacements": list(manifest.get("stub_replacements") or []),
    }
    static_context = migrations.G2StaticEvidenceContext(
        registry, manifest, matrix_rows, migrations._g2_migration_steps(registry), generation, artifact_digests,
    )
    validate_pair = cc.make_real_pair_validator(static_context)

    function_rows = tge.make_function_rows()
    acl_rows = tge.make_acl_rows(function_rows)
    generation_expected = {key: generation[key] for key in ev.EXPECTED_GENERATION_KEYS}
    # The expected context contract keeps its exact 3-digest generation keys.
    expected_context = ev.build_expected_context_g2(
        migration_steps=static_context.migration_steps,
        generation=generation_expected,
        function_rows=function_rows,
        function_live_count=len(function_rows),
        acl_rows=acl_rows,
        artifact_digests=artifact_digests,
        matrix_row_set=matrix_rows,
    )
    check(set(expected_context["generation"]) == set(ev.EXPECTED_GENERATION_KEYS), "expected context uses closed generation digest keys")

    cleanup = ev.expected_cleanup_proof_g2()
    cleanup.pop("proof_digest")
    gates = ev.expected_green_gate_entries_g2(artifact_digests)
    receipt = ev.build_receipt_g2(
        run_id="12345678-1234-4234-8234-123456789abc",
        started_at="2026-12-22T00:00:00Z",
        finished_at="2026-12-22T00:01:00Z",
        postgres={"server_version_num": 180004, "major_ok": True, "connection": "unix_socket_scratch", "dsn_recorded": False},
        migrations={
            "applied_versions": [1, 2, 3, 4, 5, 7],
            "reserved_hole_versions": [6],
            "reserved_hole_unmarked": True,
            "topological_order": [1, 2, 3, 4, 5, 7],
            "ledger_rows": 6,
            "replay_idempotent": True,
            "steps": static_context.migration_steps,
        },
        generation=dict(generation),
        function_inventory={"rows": function_rows, "declared_count": 174, "stub_replacement_count": 1, "live_count": len(function_rows)},
        acl_inventory={"rows": acl_rows},
        cleanup_proof=cleanup,
        gates=gates,
        artifact_digests=artifact_digests,
    )
    coverage = ev.build_coverage_g2(
        receipt=receipt, matrix_row_set=matrix_rows,
        gate_results={entry["name"]: entry["result"] for entry in gates}, receipt_ready=True,
    )
    validate_pair(receipt, coverage)
    check(True, "real pair validator accepts consistent pair against full static generation")

    def rebuild_with_generation(mutated_generation: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        r = ev.build_receipt_g2(
            run_id=receipt["run_id"], started_at=receipt["started_at"], finished_at=receipt["finished_at"],
            postgres=receipt["postgres"], migrations=receipt["migrations"], generation=mutated_generation,
            function_inventory={
                "rows": receipt["function_inventory"]["rows"],
                "declared_count": receipt["function_inventory"]["declared_count"],
                "stub_replacement_count": receipt["function_inventory"]["stub_replacement_count"],
                "live_count": receipt["function_inventory"]["live_count"],
            },
            acl_inventory={"rows": acl_rows}, cleanup_proof=cleanup, gates=gates,
            artifact_digests=artifact_digests,
        )
        c = ev.build_coverage_g2(
            receipt=r, matrix_row_set=matrix_rows,
            gate_results={entry["name"]: entry["result"] for entry in gates}, receipt_ready=True,
        )
        return r, c

    bad_command = dict(generation, command="other-command")
    r_bad, c_bad = rebuild_with_generation(bad_command)
    expect_rejection("pair validator rejects non-static generation command", lambda: validate_pair(r_bad, c_bad))

    bad_stubs = dict(generation, stub_replacements=[])
    r_bad, c_bad = rebuild_with_generation(bad_stubs)
    expect_rejection("pair validator rejects non-static stub replacements", lambda: validate_pair(r_bad, c_bad))

    r_missing = copy.deepcopy(receipt)
    r_missing["generation"].pop("result")
    expect_rejection("pair validator rejects missing generation key", lambda: validate_pair(r_missing, coverage))

    bad_static = migrations.G2StaticEvidenceContext(
        registry, manifest, matrix_rows, static_context.migration_steps,
        {"schema_v2_sha256": generation["schema_v2_sha256"]}, artifact_digests,
    )
    expect_rejection("pair validator builder rejects incomplete static generation", lambda: cc.make_real_pair_validator(bad_static))


def main() -> int:
    matrix_rows, manifest = load_contracts()
    trusted = make_trusted(matrix_rows, manifest)
    derived = cc.derive_cross_coverage_document(trusted)

    test_strict_json_and_digest_vectors()
    test_manifest_positive_and_negatives(matrix_rows, manifest)
    test_trusted_input_validation(trusted)
    test_supplemental_classifier()
    test_derivation_positive(matrix_rows, manifest, trusted, derived)
    test_document_tamper_negatives(trusted, derived)
    test_source_binding_pure_logic()
    test_environment_scrub_contract()
    test_base_output_and_freshness(matrix_rows)
    test_private_storage_contract()
    test_cross_runner_orchestration(matrix_rows, manifest)
    test_source_snapshot_io()
    test_publish_failures(matrix_rows, manifest)
    test_process_failure_contract(matrix_rows, manifest)
    test_real_pair_validator_static_generation(matrix_rows)
    test_module_import_purity()

    print(f"[passed] v29 g2 cross coverage pure validator; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
