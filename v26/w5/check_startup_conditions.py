#!/usr/bin/env python3
"""Offline validator for the v26 W5 startup-condition package.

This checker is intentionally stdlib-only.  It reads pinned local artifacts and
never opens network or database connections.  Exit code 0 means every startup
condition encoded by the W5 launch package holds; any violation is printed as a
specific failure and produces exit code 1.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUN_ID = "w4-20261205T203321Z-59514x324000"
EVIDENCE_DIR = Path(f"v26/w4/evidence/{RUN_ID}")
SUMMARY_PATH = EVIDENCE_DIR / "summary.json"
HANDOFF_PATH = Path("v26/w4/handoff/w4-to-w5.json")
MANIFEST_PATH = Path("v26/w5/input-manifest.json")
LAUNCH_DECISION_PATH = Path("docs/reviews/v26-w5-launch-decision-2026-12-06.md")
DEEP_PLAN_INPUT_PATH = Path("docs/plans/v26-w5-deep-plan-input-2026-12-06.md")
OWNER_AUTHORIZATION_PATH = Path("docs/reviews/v26-w5-startup-authorization-2026-12-06.md")

SUMMARY_SHA256 = "db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f"
HANDOFF_SHA256 = "f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9"
HARNESS_LOG_SHA256 = "3a19404375eaa5c4ccfc3dcbe66816638256a72f50a7a0271db2a372b48c01aa"
INDEX_SHA256 = "2b6878b5651c2cc3af68c2b57c6a9fabe96c142078708bd90dbdc0e8e1c4c13d"

EXPECTED_COUNTS = {"pass": 1093, "fail": 0, "missing": 9, "not_applicable": 0}
OWNER_QUOTE = "我授权你启动 orchestrate 工作流实现W5 的启动条件，但是W5 的 deep plan 必须用 deep plan 工作流。"
POSITION_TYPE_TOKEN = "position-type-difference: section14-example=numeric; actual-handoff=decimal-string"
EMITTED_MISSING = [
    "W4-MISS-04",
    "W4-MISS-06",
    "W4-MISS-08",
    "W4-MISS-09",
    "W4-MISS-10",
    "W4-MISS-15",
    "W4-MISS-16",
    "W4-MISS-17",
    "W4-MISS-18",
]
REGISTRY18 = [f"W4-MISS-{number:02d}" for number in range(1, 19)]
NOT_EMITTED = [item for item in REGISTRY18 if item not in EMITTED_MISSING]
FORBIDDEN_DEPENDENCIES = [
    "production_schema",
    "external_compensation_settlement",
    "compensation_retry_reconcile",
    "owner_repair",
    "retention_gc",
    "complete_observation_isolation",
    "pinc_relied_guard",
]
STALE_DOCS = [
    Path("docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md"),
    Path("v26/designs/feasibility-verdict-2026-12-05.md"),
    Path("v26/integration-debt.md"),
]
ADDENDUM_MARKER = "## 2026-12-06 W5 startup supersession addendum"
ALLOWED_W5_FILES = {"check_startup_conditions.py", "input-manifest.json"}
MISSING = object()


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def nested(value: Any, *keys: str) -> Any:
    current = value
    for key in keys:
        if not isinstance(current, dict):
            return MISSING
        current = current.get(key, MISSING)
    return current


class Checker:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.checked: list[str] = []
        self._json_cache: dict[Path, Any] = {}

    def fail(self, message: str) -> None:
        self.errors.append(message)

    def ok(self, message: str) -> None:
        self.checked.append(message)

    def path(self, relative: Path) -> Path:
        return ROOT / relative

    def read_text(self, relative: Path, label: str) -> str | None:
        path = self.path(relative)
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            self.fail(f"{label}: cannot read {relative}: {type(exc).__name__}: {exc}")
            return None

    def read_json(self, relative: Path, label: str) -> Any:
        if relative in self._json_cache:
            return self._json_cache[relative]
        text = self.read_text(relative, label)
        if text is None:
            return None
        try:
            value = json.loads(text)
        except json.JSONDecodeError as exc:
            self.fail(f"{label}: invalid JSON in {relative}: {exc}")
            return None
        self._json_cache[relative] = value
        return value

    def sha256_file(self, relative: Path, label: str) -> str | None:
        path = self.path(relative)
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as exc:
            self.fail(f"{label}: cannot hash {relative}: {type(exc).__name__}: {exc}")
            return None

    def expect_equal(self, actual: Any, expected: Any, label: str) -> None:
        if actual != expected:
            self.fail(f"{label}: expected {expected!r}, got {actual!r}")

    def evidence_key(self, evidence_path: str) -> str | None:
        prefix = f"{EVIDENCE_DIR.as_posix()}/"
        if not evidence_path.startswith(prefix):
            self.fail(f"evidence path {evidence_path!r} is outside pinned run evidence dir")
            return None
        return evidence_path[len(prefix) :]

    def validate_summary(self, summary: dict[str, Any]) -> None:
        self.expect_equal(summary.get("run_id"), RUN_ID, "summary run_id")
        self.expect_equal(summary.get("result"), "pass", "summary result")
        self.expect_equal(summary.get("cell_counts"), EXPECTED_COUNTS, "summary cell_counts")
        self.expect_equal(summary.get("preauthorized_missing"), EMITTED_MISSING, "summary emitted preauthorized_missing")
        self.expect_equal(summary.get("preauthorized_missing_count"), len(EMITTED_MISSING), "summary emitted missing count")
        self.expect_equal(summary.get("unexpected_missing"), [], "summary unexpected_missing")
        self.expect_equal(summary.get("unexpected_missing_count"), 0, "summary unexpected_missing_count")
        self.expect_equal(summary.get("schema_errors"), [], "summary schema_errors")
        self.expect_equal(summary.get("evidence_write_errors"), [], "summary evidence_write_errors")
        self.expect_equal(summary.get("infrastructure_errors"), [], "summary infrastructure_errors")

        case_states = summary.get("case_states")
        if not isinstance(case_states, dict) or not case_states:
            self.fail("summary case_states: expected nonempty object")
        else:
            for case_id, state in sorted(case_states.items()):
                if not isinstance(state, dict):
                    self.fail(f"summary case_states.{case_id}: expected object")
                    continue
                self.expect_equal(state.get("state"), "pass", f"summary case {case_id} state")
                self.expect_equal(state.get("fail_cells"), 0, f"summary case {case_id} fail_cells")
                self.expect_equal(state.get("unexpected_missing_cells"), 0, f"summary case {case_id} unexpected_missing_cells")

        hard_assertions = summary.get("hard_assertions")
        if not isinstance(hard_assertions, dict) or not hard_assertions:
            self.fail("summary hard_assertions: expected nonempty object")
        else:
            nonpass = sorted(name for name, row in hard_assertions.items() if not isinstance(row, dict) or row.get("state") != "pass")
            if nonpass:
                self.fail(f"summary hard_assertions non-pass entries: {nonpass}")

        actual_hash = self.sha256_file(SUMMARY_PATH, "summary hash")
        self.expect_equal(actual_hash, SUMMARY_SHA256, "summary sha256")
        self.ok("W4 authoritative summary is pass with zero fail/unexpected/schema/evidence/infra errors")

    def validate_secondary_provenance(self) -> None:
        for relative, expected, label in (
            (EVIDENCE_DIR / "harness-log.json", HARNESS_LOG_SHA256, "harness-log.json"),
            (EVIDENCE_DIR / "index.json", INDEX_SHA256, "index.json"),
        ):
            actual = self.sha256_file(relative, label)
            self.expect_equal(actual, expected, f"{label} sha256")
        self.ok("secondary W4 provenance files harness-log.json and index.json rehashed and pinned")

    def validate_owner_authorization(self) -> None:
        text = self.read_text(OWNER_AUTHORIZATION_PATH, "owner authorization")
        if text is None:
            return
        if OWNER_QUOTE not in text:
            self.fail("owner authorization file does not contain the exact owner quote relied on by the launch decision")
        self.ok("owner authorization file exists and contains the exact relied-upon owner quote")

    def validate_handoff(self, handoff: dict[str, Any]) -> None:
        self.expect_equal(handoff.get("schema_version"), "w4-to-w5-v1", "handoff schema_version")
        self.expect_equal(handoff.get("run_id"), RUN_ID, "handoff run_id")
        self.expect_equal(handoff.get("summary_sha256"), SUMMARY_SHA256, "handoff summary_sha256 alignment")
        self.expect_equal(handoff.get("gate_result"), "pass_green_spike_only", "handoff gate_result")
        self.expect_equal(handoff.get("authorization_boundary"), "spike_only_not_production", "handoff authorization_boundary")
        self.expect_equal(handoff.get("forbidden_dependencies"), FORBIDDEN_DEPENDENCIES, "handoff forbidden_dependencies")
        self.expect_equal(handoff.get("preauthorized_missing"), REGISTRY18, "handoff registry-18 preauthorized_missing")

        rosters = handoff.get("sealed_rosters")
        if not isinstance(rosters, list) or not rosters:
            self.fail("handoff sealed_rosters: expected nonempty list")
        else:
            lengths = []
            for index, roster in enumerate(rosters):
                if not isinstance(roster, dict):
                    self.fail(f"handoff sealed_rosters[{index}]: expected object")
                    continue
                rows = roster.get("seq_desc_roster")
                if not isinstance(rows, list) or not rows:
                    self.fail(f"handoff sealed_rosters[{index}].seq_desc_roster: expected nonempty list")
                    continue
                lengths.append(len(rows))
                for field in ("fixture_id", "prefix_points", "corrupt_variants"):
                    if field in roster:
                        self.fail(f"handoff sealed_rosters[{index}]: pinned fidelity expects {field} to remain absent")
                for row in rows:
                    if not isinstance(row, dict):
                        self.fail(f"handoff sealed_rosters[{index}] row: expected object")
                        continue
                    position = row.get("position")
                    if not isinstance(position, str) or not position.isdecimal() or str(int(position)) != position:
                        self.fail(f"handoff sealed_rosters[{index}] row: pinned fidelity expects position as a canonical decimal string, got {position!r}")
                    if "effect_version" in row:
                        self.fail(f"handoff sealed_rosters[{index}] row: pinned fidelity expects effect_version to remain absent")
            self.expect_equal(lengths, [3, 2], "handoff sealed roster lengths")

        lock_rows = handoff.get("lock_tier_evidence")
        if not isinstance(lock_rows, list) or not lock_rows:
            self.fail("handoff lock_tier_evidence: expected nonempty list")
        else:
            statuses = sorted({row.get("status") for row in lock_rows if isinstance(row, dict)})
            self.expect_equal(statuses, ["observed"], "handoff lock_tier_evidence actual status vocabulary")
            bad_refs = [index for index, row in enumerate(lock_rows) if not isinstance(row, dict) or not isinstance(row.get("evidence_ref"), dict)]
            if bad_refs:
                self.fail(f"handoff lock_tier_evidence evidence_ref entries not object-shaped at indexes {bad_refs}")

        actual_hash = self.sha256_file(HANDOFF_PATH, "handoff hash")
        self.expect_equal(actual_hash, HANDOFF_SHA256, "handoff sha256")
        self.ok("W4 handoff hash, green shape, registry semantics, and nonempty sealed rosters validated")

    def validate_manifest_basics(self, manifest: dict[str, Any]) -> None:
        self.expect_equal(manifest.get("schema_version"), "w5-startup-input-manifest-v1", "manifest schema_version")
        self.expect_equal(manifest.get("manifest_status"), "startup_input_pin_only_not_w5_implementation", "manifest status")

        auth = manifest.get("authorization")
        if not isinstance(auth, dict):
            self.fail("manifest authorization: expected object")
        else:
            self.expect_equal(auth.get("owner_authorization_path"), "docs/reviews/v26-w5-startup-authorization-2026-12-06.md", "manifest owner authorization path")
            self.expect_equal(auth.get("launch_decision_path"), LAUNCH_DECISION_PATH.as_posix(), "manifest launch decision path")
            self.expect_equal(auth.get("authorized_next_workflow"), "RepoPrompt Deep Plan", "manifest authorized next workflow")
            self.expect_equal(auth.get("implementation_authorized"), False, "manifest implementation_authorized")
            self.expect_equal(auth.get("orchestrate_authorized"), False, "manifest orchestrate_authorized")
            self.expect_equal(auth.get("sql_gate_or_evidence_generation_authorized"), False, "manifest SQL/gate/evidence authorization flag")

        prov = manifest.get("w4_provenance")
        if not isinstance(prov, dict):
            self.fail("manifest w4_provenance: expected object")
        else:
            expected = {
                "run_id": RUN_ID,
                "summary_sha256": SUMMARY_SHA256,
                "handoff_sha256": HANDOFF_SHA256,
                "harness_log_path": (EVIDENCE_DIR / "harness-log.json").as_posix(),
                "index_path": (EVIDENCE_DIR / "index.json").as_posix(),
                "harness_log_sha256": HARNESS_LOG_SHA256,
                "index_sha256": INDEX_SHA256,
                "gate_result": "pass_green_spike_only",
                "summary_result": "pass",
                "cell_counts": EXPECTED_COUNTS,
                "unexpected_missing_count": 0,
                "schema_errors": [],
                "evidence_write_errors": [],
                "infrastructure_errors": [],
                "authorization_boundary": "spike_only_not_production",
            }
            for key, value in expected.items():
                self.expect_equal(prov.get(key), value, f"manifest w4_provenance.{key}")

        missing_semantics = manifest.get("preauthorized_missing_semantics")
        if not isinstance(missing_semantics, dict):
            self.fail("manifest preauthorized_missing_semantics: expected object")
        else:
            self.expect_equal(missing_semantics.get("emitted_final_run_ids"), EMITTED_MISSING, "manifest emitted missing ids")
            self.expect_equal(missing_semantics.get("handoff_registry18_ids"), REGISTRY18, "manifest registry-18 ids")
            self.expect_equal(missing_semantics.get("registry_ids_not_emitted_in_final_run"), NOT_EMITTED, "manifest non-emitted registry ids")
            semantics = str(missing_semantics.get("handoff_registry18_semantics", ""))
            if "not the list" not in semantics:
                self.fail("manifest registry-18 semantics must state that the registry is not the emitted-cell list")

        forbidden = manifest.get("forbidden_dependencies")
        if not isinstance(forbidden, dict):
            self.fail("manifest forbidden_dependencies: expected object")
        else:
            self.expect_equal(forbidden.get("values"), FORBIDDEN_DEPENDENCIES, "manifest forbidden dependency values")
            semantics = str(forbidden.get("semantics", ""))
            if "trust boundary" not in semantics or "not a ban" not in semantics:
                self.fail("manifest forbidden dependency semantics must preserve the input trust-boundary interpretation")

    def validate_manifest_rosters(self, manifest: dict[str, Any], handoff: dict[str, Any]) -> None:
        sealed = manifest.get("sealed_rosters")
        handoff_rosters = handoff.get("sealed_rosters")
        if not isinstance(sealed, dict):
            self.fail("manifest sealed_rosters: expected object")
            return
        self.expect_equal(sealed.get("count"), 2, "manifest sealed roster count")
        self.expect_equal(sealed.get("roster_lengths"), [3, 2], "manifest sealed roster lengths")
        manifest_rosters = sealed.get("rosters")
        if manifest_rosters != handoff_rosters:
            self.fail("manifest sealed_rosters.rosters: not exact copies of handoff sealed_rosters")
        elif isinstance(manifest_rosters, list):
            expected_hashes = [canonical_sha256(row) for row in manifest_rosters]
            self.expect_equal(sealed.get("canonical_sha256"), expected_hashes, "manifest canonical roster hashes")

    def load_evidence_document(self, evidence_path: str, expected_sha: str, summary: dict[str, Any], label: str) -> Any:
        relative = Path(evidence_path)
        actual_sha = self.sha256_file(relative, label)
        self.expect_equal(actual_sha, expected_sha, f"{label} evidence sha256")
        key = self.evidence_key(evidence_path)
        if key is not None:
            summary_hash = (summary.get("evidence_sha256") or {}).get(key) if isinstance(summary.get("evidence_sha256"), dict) else None
            self.expect_equal(summary_hash, expected_sha, f"{label} summary evidence_sha256[{key}]")
        return self.read_json(relative, label)

    def validate_effect_version_mapping(self, manifest: dict[str, Any], handoff: dict[str, Any], summary: dict[str, Any]) -> None:
        field = nested(manifest, "handoff_fidelity", "field_dispositions", "effect_version")
        if not isinstance(field, dict):
            self.fail("manifest effect_version disposition: expected object")
            return
        self.expect_equal(field.get("status"), "evidence_derived", "effect_version disposition status")
        self.expect_equal(field.get("join_key"), ["fiber_id", "episode_id", "seq", "effect_id", "target_key", "input_hash", "descriptor_digest"], "effect_version join key")
        entries = field.get("per_roster")
        rosters = handoff.get("sealed_rosters") or []
        if not isinstance(entries, list) or len(entries) != len(rosters):
            self.fail("effect_version per_roster: expected one entry per handoff roster")
            return
        seen_indices: set[int] = set()
        for entry in entries:
            index = entry.get("roster_index")
            if not isinstance(index, int) or isinstance(index, bool) or index < 0 or index >= len(rosters):
                self.fail(f"effect_version entry has invalid roster_index {index!r}")
                continue
            if index in seen_indices:
                self.fail(f"effect_version entry has duplicate roster_index {index!r}")
                continue
            seen_indices.add(index)
            roster = rosters[index]
            for key in ("fiber_id", "episode_id", "schedule", "release", "iteration"):
                self.expect_equal(entry.get(key), roster.get(key), f"effect_version roster {index} {key}")
            doc = self.load_evidence_document(str(entry.get("evidence_path")), str(entry.get("evidence_sha256")), summary, f"effect_version roster {index}")
            rows = nested(doc, "lane_b_result", "lane_c_integration", "independent_post_commit_projection", "after_schedule_connections_closed", "inverse_ledger", "rows")
            if not isinstance(rows, list):
                self.fail(f"effect_version roster {index}: inverse_ledger.rows unavailable")
                continue
            handoff_rows = roster.get("seq_desc_roster") or []
            mapped_rows = entry.get("rows")
            if not isinstance(mapped_rows, list) or len(mapped_rows) != len(handoff_rows):
                self.fail(f"effect_version roster {index}: mapped row count mismatch")
                continue
            for mapped in mapped_rows:
                matches_handoff = [row for row in handoff_rows if int(row.get("position", 0)) == mapped.get("position") and row.get("seq") == mapped.get("seq") and row.get("effect_id") == mapped.get("effect_id")]
                if len(matches_handoff) != 1:
                    self.fail(f"effect_version roster {index} position {mapped.get('position')}: handoff row match count {len(matches_handoff)}")
                    continue
                hrow = matches_handoff[0]
                join_matches = [
                    row
                    for row in rows
                    if row.get("fiber_id") == roster.get("fiber_id")
                    and row.get("episode_id") == roster.get("episode_id")
                    and row.get("seq") == hrow.get("seq")
                    and row.get("effect_id") == hrow.get("effect_id")
                    and row.get("target_key") == hrow.get("target_key")
                    and row.get("input_hash") == hrow.get("input_hash")
                    and row.get("descriptor_digest") == hrow.get("descriptor_digest")
                ]
                self.expect_equal(mapped.get("source_join_match_count"), 1, f"effect_version roster {index} seq {mapped.get('seq')} manifest join count")
                self.expect_equal(len(join_matches), 1, f"effect_version roster {index} seq {mapped.get('seq')} recomputed join count")
                if len(join_matches) == 1:
                    self.expect_equal(mapped.get("effect_version"), join_matches[0].get("effect_version"), f"effect_version roster {index} seq {mapped.get('seq')}")
        if seen_indices != set(range(len(rosters))):
            self.fail(f"effect_version roster_index coverage mismatch: expected {sorted(range(len(rosters)))}, got {sorted(seen_indices)}")

    def validate_prefix_mapping(self, manifest: dict[str, Any], handoff: dict[str, Any], summary: dict[str, Any]) -> None:
        field = nested(manifest, "handoff_fidelity", "field_dispositions", "prefix_points")
        if not isinstance(field, dict):
            self.fail("manifest prefix_points disposition: expected object")
            return
        self.expect_equal(field.get("status"), "evidence_derived_projection", "prefix_points disposition status")
        entries = field.get("per_roster")
        rosters = handoff.get("sealed_rosters") or []
        if not isinstance(entries, list) or len(entries) != len(rosters):
            self.fail("prefix_points per_roster: expected one entry per handoff roster")
            return
        for entry in entries:
            index = entry.get("roster_index")
            if not isinstance(index, int) or index >= len(rosters):
                self.fail(f"prefix_points entry has invalid roster_index {index!r}")
                continue
            roster = rosters[index]
            rows = sorted(roster.get("seq_desc_roster") or [], key=lambda row: int(row.get("position", 0)))
            expected_points = [{"k": int(row["position"]) - 1, "next_position": int(row["position"]), "next_seq": row["seq"]} for row in rows]
            self.expect_equal(entry.get("derived_prefix_points"), expected_points, f"prefix_points roster {index} derived points")
            doc = self.load_evidence_document(str(entry.get("evidence_path")), str(entry.get("evidence_sha256")), summary, f"prefix_points roster {index}")
            progress_rows = nested(doc, "lane_b_result", "lane_c_integration", "independent_post_commit_projection", "after_schedule_connections_closed", "lifecycle_progress", "rows")
            if not isinstance(progress_rows, list):
                self.fail(f"prefix_points roster {index}: lifecycle_progress.rows unavailable")
                continue
            observed = []
            for progress in progress_rows:
                fact = progress.get("observed_fact") if isinstance(progress, dict) else None
                if progress.get("episode_id") == roster.get("episode_id") and isinstance(fact, dict) and isinstance(fact.get("observed_prefix"), dict):
                    observed.append(fact["observed_prefix"])
            self.expect_equal(len(observed), 1, f"prefix_points roster {index} observed_prefix count")
            if observed:
                self.expect_equal(entry.get("directly_observed_initial_prefix"), observed[0], f"prefix_points roster {index} directly observed initial prefix")
                first = rows[0] if rows else {}
                self.expect_equal(observed[0].get("k"), 0, f"prefix_points roster {index} observed k")
                self.expect_equal(observed[0].get("next_position"), 1, f"prefix_points roster {index} observed next_position")
                self.expect_equal(observed[0].get("next_seq"), first.get("seq"), f"prefix_points roster {index} observed next_seq")
                self.expect_equal(observed[0].get("ordering"), "seq_desc positional prefix", f"prefix_points roster {index} ordering")

    def validate_missing_field_dispositions(self, manifest: dict[str, Any], handoff: dict[str, Any], summary: dict[str, Any]) -> None:
        fields = nested(manifest, "handoff_fidelity", "field_dispositions")
        if not isinstance(fields, dict):
            self.fail("manifest field_dispositions: expected object")
            return
        fixture = fields.get("fixture_id")
        corrupt = fields.get("corrupt_variants")
        if not isinstance(fixture, dict):
            self.fail("fixture_id disposition: expected object")
        else:
            self.expect_equal(fixture.get("status"), "missing_unadjudicated_no_evidence_backed_value", "fixture_id disposition status")
            entries = fixture.get("per_roster_negative_evidence")
            rosters = handoff.get("sealed_rosters") or []
            if not isinstance(entries, list) or len(entries) != len(rosters):
                self.fail("fixture_id negative evidence: expected one entry per roster")
            else:
                for entry in entries:
                    index = entry.get("roster_index")
                    roster = rosters[index] if isinstance(index, int) and index < len(rosters) else {}
                    doc = self.load_evidence_document(str(entry.get("evidence_path")), str(entry.get("evidence_sha256")), summary, f"fixture_id roster {index}")
                    fixture_facts = doc.get("fixture") if isinstance(doc, dict) else None
                    self.expect_equal((fixture_facts or {}).get("fixture_ids"), [], f"fixture_id roster {index} fixture_ids in evidence")
                    self.expect_equal((fixture_facts or {}).get("episode_id"), roster.get("episode_id"), f"fixture_id roster {index} episode")
                    self.expect_equal((fixture_facts or {}).get("fiber_id"), roster.get("fiber_id"), f"fixture_id roster {index} fiber")
                    self.expect_equal(entry.get("evidence_origin_in_handoff"), roster.get("evidence_origin"), f"fixture_id roster {index} evidence origin")

        if not isinstance(corrupt, dict):
            self.fail("corrupt_variants disposition: expected object")
        else:
            self.expect_equal(corrupt.get("status"), "missing_unadjudicated_not_roster_attributable", "corrupt_variants disposition status")
            entries = corrupt.get("unattributed_corruption_evidence")
            if not isinstance(entries, list) or len(entries) != 6:
                self.fail("corrupt_variants unattributed evidence: expected six independent construct entries")
            else:
                roster_episodes = {row.get("episode_id") for row in handoff.get("sealed_rosters") or []}
                expected_constructs = {
                    "prefix_gap",
                    "consumed_below_pending",
                    "consumed_below_inverse_failed",
                    "consumed_below_compensated_unknown",
                    "duplicate_effect_identity",
                    "duplicate_settlement_evidence",
                }
                seen = set()
                for entry in entries:
                    construct = entry.get("construct")
                    seen.add(construct)
                    doc = self.load_evidence_document(str(entry.get("evidence_path")), str(entry.get("evidence_sha256")), summary, f"corrupt variant {construct}")
                    selection = nested(doc, "inverse_observation", "selection")
                    fixture_facts = doc.get("fixture") if isinstance(doc, dict) else {}
                    actual_construct = selection.get("construct") if isinstance(selection, dict) else fixture_facts.get("scenario")
                    self.expect_equal(actual_construct, construct, f"corrupt variant {construct} construct identity")
                    episode = fixture_facts.get("episode_id")
                    self.expect_equal(episode, entry.get("episode_id"), f"corrupt variant {construct} episode")
                    if episode in roster_episodes:
                        self.fail(f"corrupt variant {construct}: episode {episode!r} overlaps a sealed roster episode and cannot be treated as unattributed")
                self.expect_equal(seen, expected_constructs, "corrupt variant construct set")

    def validate_manifest_fidelity(self, manifest: dict[str, Any], handoff: dict[str, Any], summary: dict[str, Any]) -> None:
        fidelity = manifest.get("handoff_fidelity")
        if not isinstance(fidelity, dict):
            self.fail("manifest handoff_fidelity: expected object")
            return
        self.expect_equal(fidelity.get("overall_disposition"), "usable_only_as_pinned_weak_green_handoff_with_explicit_fidelity_limits", "manifest handoff fidelity overall disposition")
        literal = str(fidelity.get("literal_section14_nested_schema", ""))
        if not literal.startswith("missing_unadjudicated"):
            self.fail("manifest literal section-14 schema disposition must start missing_unadjudicated")
        lock_disp = fidelity.get("lock_tier_evidence_disposition")
        if not isinstance(lock_disp, dict):
            self.fail("manifest lock_tier_evidence_disposition: expected object")
        else:
            self.expect_equal(lock_disp.get("status_vocabulary_actual"), ["observed"], "manifest lock status actual vocabulary")
            self.expect_equal(lock_disp.get("evidence_ref_actual_type"), "object", "manifest lock evidence_ref actual type")
            if "unadjudicated_shape_difference" not in str(lock_disp.get("disposition")):
                self.fail("manifest lock_tier evidence shape difference must remain unadjudicated")
        position_disp = fidelity.get("roster_row_position_type_disposition")
        if not isinstance(position_disp, dict):
            self.fail("manifest roster_row_position_type_disposition: expected object")
        else:
            self.expect_equal(position_disp.get("section14_example_type"), "number", "manifest section-14 position example type")
            self.expect_equal(position_disp.get("actual_handoff_type"), "decimal string", "manifest actual handoff position type")
            actual_positions = [[row.get("position") for row in roster.get("seq_desc_roster") or []] for roster in handoff.get("sealed_rosters") or []]
            self.expect_equal(position_disp.get("actual_positions_by_roster"), actual_positions, "manifest actual position values by roster")
            if "unadjudicated_shape_difference" not in str(position_disp.get("disposition")):
                self.fail("manifest roster row position type difference must remain unadjudicated")
        self.validate_effect_version_mapping(manifest, handoff, summary)
        self.validate_prefix_mapping(manifest, handoff, summary)
        self.validate_missing_field_dispositions(manifest, handoff, summary)
        self.ok("input manifest consistency and evidence-derived/missing field dispositions validated")

    def validate_launch_decision(self) -> None:
        text = self.read_text(LAUNCH_DECISION_PATH, "launch decision")
        if text is None:
            return
        required = [
            "我授权你启动 orchestrate 工作流实现W5 的启动条件，但是W5 的 deep plan 必须用 deep plan 工作流。",
            f"w4-run-id: `{RUN_ID}`",
            f"summary-sha256: `{SUMMARY_SHA256}`",
            f"handoff-sha256: `{HANDOFF_SHA256}`",
            "handoff-fidelity-disposition: `effect_version=evidence-derived; prefix_points=evidence-derived-projection; fixture_id=missing-unadjudicated; corrupt_variants=missing-unadjudicated`",
            "stale-docs-supersession: `append-only-addenda-required`",
            "authorized-next-workflow: `Deep Plan only`",
            "implementation-authorized: `false`",
            "production-approval: `false`",
            "不授权 W5 implementation",
            POSITION_TYPE_TOKEN,
        ]
        for needle in required:
            if needle not in text:
                self.fail(f"launch decision missing required fact/statement: {needle}")
        self.ok("launch decision exists and records authorization, provenance, fidelity disposition, supersession, and Deep-Plan-only scope")

    def validate_deep_plan_input(self) -> None:
        text = self.read_text(DEEP_PLAN_INPUT_PATH, "W5 Deep Plan input")
        if text is None:
            return
        required = [
            "input-package-status: `curated-input-not-deep-plan`",
            "authorized-next-workflow: `Deep Plan only`",
            "implementation-authorized: `false`",
            "权威 A→B→C 反例有哪些，怎样映射为可核对的 effect ID、目标版本、观测域和 pin/episode？",
            "哪些目标在同一 `RetirementTx` 中按什么顺序锁定，所有权不匹配、目标缺失和普通逆失败各留下什么行？",
            "每次消费和最终关闭如何重读 seal、guard、relied 与账本，普通读面如何证明看不到可依赖的部分补偿前缀？",
            "如何证明失败逆未被自动跳过、重试或伪装成 consumed，并让降级证据与精确逆分开可审计？",
            "W4-MISS-01 production physical schema/列/命名/migration",
            "W4-MISS-18 intent direct successful-holder × seal-scanner overlap",
            "handoff-fidelity-disposition: `effect_version=evidence-derived; prefix_points=evidence-derived-projection; fixture_id=missing-unadjudicated; corrupt_variants=missing-unadjudicated`",
            "forbidden dependencies are input trust boundaries",
            POSITION_TYPE_TOKEN,
            "`W5-01`",
            "`W5-02`",
            "`W5-03`",
        ]
        for needle in required:
            if needle not in text:
                self.fail(f"W5 Deep Plan input missing required content: {needle}")
        self.ok("W5 Deep Plan input exists with W1 four questions, missing dispositions, vectors, and fidelity limits")

    def validate_stale_doc_addenda(self) -> None:
        for relative in STALE_DOCS:
            text = self.read_text(relative, "stale doc supersession addendum")
            if text is None:
                continue
            count = text.count(ADDENDUM_MARKER)
            if count != 1:
                self.fail(f"{relative}: expected exactly one supersession addendum marker, found {count}")
                continue
            tail = text[text.index(ADDENDUM_MARKER) :]
            required = [RUN_ID, "green spike-only", "Deep Plan", "implementation", "spike_only_not_production"]
            for needle in required:
                if needle not in tail:
                    self.fail(f"{relative}: supersession addendum missing {needle!r}")
        self.ok("stale schedule/verdict/integration-debt documents carry supersession addenda")

    def is_w5_named_path(self, relative: Path) -> bool:
        for part in relative.parts:
            lowered = part.lower()
            if "w4-to-w5" in lowered:
                continue
            tokens = [token for token in lowered.replace("-", "_").replace(".", "_").split("_") if token]
            if "w5" in tokens:
                return True
        return False

    def validate_no_w5_implementation(self) -> None:
        w5_dir = ROOT / "v26" / "w5"
        if not w5_dir.is_dir():
            self.fail("v26/w5: expected directory containing the two authorized startup files")
            return
        unexpected: list[str] = []
        for path in sorted(w5_dir.rglob("*")):
            rel = path.relative_to(w5_dir).as_posix()
            if path.is_symlink():
                unexpected.append(f"{rel} (symlink)")
            elif path.is_dir():
                unexpected.append(f"{rel}/ (directory)")
            elif path.is_file() and rel not in ALLOWED_W5_FILES:
                unexpected.append(rel)
        if unexpected:
            self.fail(f"v26/w5 contains files beyond the authorized startup artifacts: {unexpected}")
        for required in sorted(ALLOWED_W5_FILES):
            if not (w5_dir / required).is_file():
                self.fail(f"v26/w5 missing authorized startup file {required}")

        v26_dir = ROOT / "v26"
        outside_candidates: list[str] = []
        for path in sorted(v26_dir.rglob("*")):
            relative = path.relative_to(ROOT)
            relative_posix = relative.as_posix()
            if relative_posix == "v26/w5" or relative_posix.startswith("v26/w5/"):
                continue
            if self.is_w5_named_path(relative):
                outside_candidates.append(relative_posix)
        if outside_candidates:
            self.fail(f"W5-named implementation-scaffolding candidates outside v26/w5 under v26/: {outside_candidates}")
        forbidden_names = {"run_checks.py", "setup_db.py", "README.md"}
        for name in forbidden_names:
            if (w5_dir / name).exists():
                self.fail(f"v26/w5 contains implementation/scaffolding artifact {name}")
        self.ok("bounded negative scan passed: v26/w5 root contains only the two authorized startup files, and no W5-named implementation-scaffolding path was found elsewhere under v26/; this is not a repo-wide negative proof")

    def run(self) -> int:
        summary = self.read_json(SUMMARY_PATH, "W4 summary")
        handoff = self.read_json(HANDOFF_PATH, "W4 handoff")
        manifest = self.read_json(MANIFEST_PATH, "W5 input manifest")

        if isinstance(summary, dict):
            self.validate_summary(summary)
        else:
            self.fail("W4 summary unavailable or not an object")
        if isinstance(handoff, dict):
            self.validate_handoff(handoff)
        else:
            self.fail("W4 handoff unavailable or not an object")
        if isinstance(manifest, dict):
            self.validate_manifest_basics(manifest)
            if isinstance(handoff, dict):
                self.validate_manifest_rosters(manifest, handoff)
            if isinstance(handoff, dict) and isinstance(summary, dict):
                self.validate_manifest_fidelity(manifest, handoff, summary)
        else:
            self.fail("W5 input manifest unavailable or not an object")

        self.validate_secondary_provenance()
        self.validate_owner_authorization()
        self.validate_launch_decision()
        self.validate_deep_plan_input()
        self.validate_stale_doc_addenda()
        self.validate_no_w5_implementation()

        if self.errors:
            print("W5 startup conditions: FAIL")
            for message in self.errors:
                print(f"FAIL: {message}")
            print(f"checked_groups={len(self.checked)} failures={len(self.errors)}")
            return 1
        print("W5 startup conditions: PASS")
        for message in self.checked:
            print(f"PASS: {message}")
        print(f"run_id={RUN_ID}")
        print(f"summary_sha256={SUMMARY_SHA256}")
        print(f"handoff_sha256={HANDOFF_SHA256}")
        print("scope=Deep Plan input only; implementation unauthorized; validated_negative_scope=exact v26/w5 file set plus W5-named path scan elsewhere under v26/ (not repo-wide)")
        return 0


def main() -> int:
    return Checker().run()


if __name__ == "__main__":
    sys.exit(main())
