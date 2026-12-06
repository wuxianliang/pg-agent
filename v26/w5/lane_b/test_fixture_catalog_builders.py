#!/usr/bin/env python3
"""Lane B narrow test: fixture catalog validation and builder identities.

NON_AUTHORITATIVE_NARROW_TEST — disposable scratch databases only; no gate run,
no authoritative evidence/handoff, no network, and no real provider.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import W5Scratch, inverse_identity, rows  # noqa: E402
from v26.w5.lane_b.builders import seed_abc_generations, seed_external_compensation_fixture, seed_partial_domain_fixture, seed_pg_native_suffix_inverse  # noqa: E402
from v26.w5.lane_b.catalog import abc_generation_identity, catalog_entry, catalog_facts, load_fixture_catalog  # noqa: E402
from v26.w5.lane_b.narrow import run_narrow  # noqa: E402

REQUIRED_FIXTURE_IDS = {
    "abc-three-generation-base",
    "abc-two-generation-stale",
    "abc-one-generation-stale",
    "abc-positive-exact-reclaim",
    "abc-missing-target",
    "abc-same-id-different-version",
    "abc-partial-domain-missing-key",
    "abc-partial-domain-mismatched-key",
    "compensation-conditional-success",
    "compensation-conditional-rejected",
    "compensation-stale-fence-rejected",
    "compensation-explicit-failure",
    "compensation-unknown",
    "crash-pre-dispatch-same-attempt",
    "crash-post-dispatch-pre-receipt-unknown",
    "crash-settle-response-lost-adopt",
    "control-stale-fence-revalidation",
    "degraded-audit-separated",
    "race-inflight-share-drain-commit",
    "race-inflight-share-drain-rollback",
    "reader-race-retire-requested-root-gap",
    "reader-race-provider-state-rejections",
}


def scratch_check(label: str, callback) -> dict:
    with W5Scratch(prefix="w5bf-") as scratch:
        return callback(scratch)


def main(t) -> None:
    facts = catalog_facts()
    document = load_fixture_catalog()
    entries = {entry["fixture_id"]: entry for entry in document["entries"]}
    t.check(
        "fixture_catalog",
        "catalog contains all required machine-readable A→B→C, CompensationSpan, crash-window, and race schedule inputs",
        REQUIRED_FIXTURE_IDS.issubset(set(entries)) and facts["entry_count"] == len(entries),
        missing=sorted(REQUIRED_FIXTURE_IDS - set(entries)),
        entry_count=facts["entry_count"],
    )
    t.check(
        "fixture_catalog",
        "every catalog entry is explicitly fixture_injected and declares not-runtime lifecycle write usage boundaries",
        all(
            entry.get("evidence_origin") == "fixture_injected"
            and entry.get("not_runtime_lifecycle_write") is True
            and bool(entry.get("runtime_usage_boundary"))
            for entry in entries.values()
        ),
        invalid=[
            fixture_id
            for fixture_id, entry in entries.items()
            if not (
                entry.get("evidence_origin") == "fixture_injected"
                and entry.get("not_runtime_lifecycle_write") is True
                and bool(entry.get("runtime_usage_boundary"))
            )
        ],
    )
    identity = abc_generation_identity("C")
    expected = inverse_identity(
        identity["fiber_id"], identity["episode_id"], identity["seq"], identity["effect_id"], identity["effect_version"], identity["target_keys"]
    )
    t.check(
        "fixture_catalog",
        "A→B→C builder identity formulas delegate to Lane A scratch helper formulas",
        (identity["input_hash"], identity["descriptor_digest"], identity["observed_domain_digest"]) == expected,
        generation="C",
        input_hash=identity["input_hash"],
        descriptor_digest=identity["descriptor_digest"],
    )

    def exact_case(scratch):
        fx = scratch.connect("w5_fixture", "w5b_fixture_exact")
        out = seed_abc_generations(fx, target_mutation="exact")
        auditor = scratch.connect("w5_auditor", "w5b_fixture_exact_auditor")
        inverse_rows = rows(
            auditor,
            "select fiber_id,episode_id,seq,status,inverse_kind,input_hash from w5spike.inverse_ledger where fiber_id='F-w5-abc' order by episode_id,seq",
            "abc inverse rows",
        )
        target = rows(auditor, "select owner_effect_id,owner_effect_version,target_version from w5spike.effect_target where target_key='K/w5/abc'", "abc target")
        return out, inverse_rows, target

    abc_out, inverse_rows, target = scratch_check("exact", exact_case)
    t.check(
        "fixture_builders",
        "A→B→C exact builder seeds three pending deterministic inverse rows plus the current-generation target",
        len(inverse_rows) == 3
        and all(row["status"] == "pending" and row["inverse_kind"] == "pg_native_restore" for row in inverse_rows)
        and target == [{"owner_effect_id": "eC-w5-abc", "owner_effect_version": "3", "target_version": "3"}]
        and abc_out["current_target"]["evidence_origin"] == "fixture_injected",
        inverse_row_count=len(inverse_rows),
        inverse_kinds=sorted({row["inverse_kind"] for row in inverse_rows}),
        target=target,
    )

    def missing_case(scratch):
        fx = scratch.connect("w5_fixture", "w5b_fixture_missing")
        out = seed_abc_generations(fx, target_mutation="missing")
        auditor = scratch.connect("w5_auditor", "w5b_fixture_missing_auditor")
        count = rows(auditor, "select count(*) as count from w5spike.effect_target where target_key='K/w5/abc'", "missing target count")[0]["count"]
        return out, count

    missing_out, missing_count = scratch_check("missing", missing_case)
    t.check(
        "fixture_builders",
        "missing-target mutation seeds no current target while preserving explicit fixture input provenance",
        missing_count == "0" and missing_out["current_target"]["present"] is False and missing_out["target_mutation"] == "missing",
        target_count=missing_count,
        target_mutation=missing_out["target_mutation"],
    )

    def version_case(scratch):
        fx = scratch.connect("w5_fixture", "w5b_fixture_version")
        out = seed_abc_generations(fx, target_mutation="same_id_different_version")
        auditor = scratch.connect("w5_auditor", "w5b_fixture_version_auditor")
        row = rows(auditor, "select owner_effect_id,owner_effect_version from w5spike.effect_target where target_key='K/w5/abc'", "version target")[0]
        return out, row

    version_out, version_row = scratch_check("version", version_case)
    t.check(
        "fixture_builders",
        "same-id/different-version mutation keeps owner id but changes owner version deterministically",
        version_row["owner_effect_id"] == "eC-w5-abc"
        and version_row["owner_effect_version"] == "99"
        and version_out["current_target"]["owner_effect_version"] == 99,
        row=version_row,
    )

    partial_results = {}
    for variant in ("missing_key", "mismatched_key"):
        def partial_case(scratch, variant=variant):
            fx = scratch.connect("w5_fixture", f"w5b_fixture_partial_{variant}")
            out = seed_partial_domain_fixture(fx, variant=variant)
            auditor = scratch.connect("w5_auditor", f"w5b_fixture_partial_{variant}_auditor")
            targets = rows(auditor, "select target_key,owner_effect_id from w5spike.effect_target where target_key like 'K/w5/abc-partial/%' order by target_key", "partial targets")
            inverse_count = rows(
                auditor,
                "select count(*) as count from w5spike.inverse_ledger where fiber_id=" + "'" + out["fiber_id"] + "'",
                "partial inverse count",
            )[0]["count"]
            return out, targets, inverse_count

        partial_results[variant] = scratch_check("partial" + variant, partial_case)

    missing_partial, missing_targets, missing_inverse_count = partial_results["missing_key"]
    mismatch_partial, mismatch_targets, mismatch_inverse_count = partial_results["mismatched_key"]
    t.check(
        "fixture_builders",
        "partial-domain builders seed two-key inverse identities with exactly one absent or mismatched target key",
        missing_inverse_count == "1"
        and mismatch_inverse_count == "1"
        and [row["target_key"] for row in missing_targets] == ["K/w5/abc-partial/a"]
        and [row["target_key"] for row in mismatch_targets] == ["K/w5/abc-partial/a", "K/w5/abc-partial/b"]
        and mismatch_targets[1]["owner_effect_id"] == "eOther-w5-abc-partial"
        and len(missing_partial["input_hash"]) == 64
        and len(mismatch_partial["descriptor_digest"]) == 64,
        missing_targets=missing_targets,
        mismatch_targets=mismatch_targets,
        missing_inverse_count=missing_inverse_count,
        mismatch_inverse_count=mismatch_inverse_count,
    )

    def compensation_case(scratch):
        fx = scratch.connect("w5_fixture", "w5b_fixture_comp")
        out = seed_external_compensation_fixture(fx, "fixture-contract", sealed=True)
        auditor = scratch.connect("w5_auditor", "w5b_fixture_comp_auditor")
        row = rows(
            auditor,
            "select inverse_kind,status,input_hash,descriptor_digest from w5spike.inverse_ledger where fiber_id='F-w5b-fixture-contract' and episode_id='epX-w5b-fixture-contract' and seq=1",
            "compensation inverse",
        )[0]
        return out, row

    comp_out, comp_row = scratch_check("comp", compensation_case)
    t.check(
        "fixture_builders",
        "CompensationSpan builder emits deterministic identities, condition ids, and external_fake fixture provenance",
        comp_row["inverse_kind"] == "external_fake"
        and comp_row["status"] == "pending"
        and comp_row["input_hash"] == comp_out["input_hash"]
        and comp_row["descriptor_digest"] == comp_out["descriptor_digest"]
        and comp_out["external_condition_id"] == "cond-w5b-fixture-contract"
        and comp_out["evidence_origin"] == "fixture_injected",
        row=comp_row,
        external_condition_id=comp_out["external_condition_id"],
        evidence_origin=comp_out["evidence_origin"],
    )
    def positional_suffix_case(scratch):
        fx = scratch.connect("w5_fixture", "w5b_fixture_suffix")
        comp = seed_external_compensation_fixture(fx, "positional-suffix", sealed=True, seq=2)
        suffix = seed_pg_native_suffix_inverse(fx, comp)
        auditor = scratch.connect("w5_auditor", "w5b_fixture_suffix_auditor")
        ledger_rows = rows(
            auditor,
            "select seq,inverse_kind,status,target_keys from w5spike.inverse_ledger where fiber_id='F-w5b-positional-suffix' and episode_id='epX-w5b-positional-suffix' order by seq desc",
            "positional inverse rows",
        )
        target = rows(auditor, "select target_key,owner_effect_id from w5spike.effect_target where target_key='K/w5b/positional-suffix/suffix'", "suffix target")
        return comp, suffix, ledger_rows, target

    comp_spec, suffix_spec, positional_rows, suffix_target = scratch_check("suffix", positional_suffix_case)
    t.check(
        "fixture_builders",
        "positional suffix builder physically seeds seq-DESC position 1 external compensation debt inverse and position 2 lower-seq PG-native suffix",
        comp_spec["seq"] == 2
        and suffix_spec["seq"] == 1
        and suffix_spec["inverse_kind"] == "pg_native_restore"
        and suffix_spec["positional_construction"]["debt_inverse_seq"] == 2
        and suffix_spec["positional_construction"]["debt_inverse_position"] == 1
        and suffix_spec["positional_construction"]["suffix_inverse_seq"] == 1
        and suffix_spec["positional_construction"]["suffix_inverse_position"] == 2
        and [(row["seq"], row["inverse_kind"], row["status"]) for row in positional_rows] == [("2", "external_fake", "pending"), ("1", "pg_native_restore", "pending")]
        and suffix_target == [{"target_key": "K/w5b/positional-suffix/suffix", "owner_effect_id": suffix_spec["effect_id"]}],
        suffix_spec={key: suffix_spec[key] for key in ("seq", "inverse_kind", "positional_construction", "evidence_origin")},
        positional_rows=positional_rows,
    )

    t.check(
        "fixture_catalog",
        "representative conditional/crash/race entries carry explicit runtime usage boundaries",
        all(bool(catalog_entry(fixture_id)["runtime_usage_boundary"]) for fixture_id in REQUIRED_FIXTURE_IDS),
        checked_count=len(REQUIRED_FIXTURE_IDS),
    )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_fixture_catalog_builders", main))
