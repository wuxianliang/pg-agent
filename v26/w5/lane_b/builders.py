"""Lane B fixture builders using Lane A's fixture-control surface only.

Builders seed fresh scratch databases through ``w5fx_*`` wrappers exposed by
``v26.w5.lane_a.control``.  They never copy or patch Lane A SQL and never treat
fixture-injected rows as runtime lifecycle writes.  Returned dictionaries are
JSON-compatible deterministic identity/input descriptors for Lane B drivers,
Lane C probes, and gate runners.
"""
from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Literal

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v26.w5.lane_a.control import (  # noqa: E402
    inverse_identity,
    restore_piece,
    seed_episode,
    write_acquire_intent,
    write_inverse,
    write_pinc_rely,
    write_target,
)
from v26.w5.lane_b.catalog import (  # noqa: E402
    FIXTURE_INPUT_BOUNDARY,
    abc_base_entry,
    catalog_entry,
    inverse_identity_payload,
)


TargetMutation = Literal["exact", "missing", "same_id_different_version"]


def _fixture_meta() -> dict[str, Any]:
    return {
        "evidence_origin": "fixture_injected",
        "runtime_usage_boundary": FIXTURE_INPUT_BOUNDARY,
        "not_runtime_lifecycle_write": True,
    }


def seed_abc_generations(fixture_conn: Any, *, target_mutation: TargetMutation = "exact") -> dict[str, Any]:
    """Seed the deterministic A→B→C three-generation inventory.

    The current committed target is generation C unless ``target_mutation``
    deliberately creates an ownership-failure input.  Every episode gets one
    pending PG-native inverse row; which inverse is consumed is a runtime
    decision outside this fixture builder.
    """
    entry = abc_base_entry()
    seed = entry["identity_seed"]
    fiber = seed["fiber"]
    stable_key = seed["stable_key"]
    episodes: dict[str, Any] = {}

    for generation, gen in seed["episodes"].items():
        seed_episode(
            fixture_conn,
            fiber,
            gen["episode"],
            state="Unloading",
            retire_requested=True,
            sealed=True,
            committed_view_digest=f"cv-w5-abc-{generation}",
            episode_version=int(gen["effect_version"]),
        )
        identity = inverse_identity_payload(
            fiber,
            gen["episode"],
            int(gen["inverse_seq"]),
            gen["effect_id"],
            int(gen["effect_version"]),
            [stable_key],
        )
        write_inverse(
            fixture_conn,
            fiber,
            gen["episode"],
            int(gen["inverse_seq"]),
            gen["effect_id"],
            int(gen["effect_version"]),
            [stable_key],
            {
                stable_key: restore_piece(
                    gen["restore_owner_effect_id"],
                    int(gen["restore_owner_effect_version"]),
                    int(gen["restore_target_version"]),
                    dict(gen["restore_payload"]),
                )
            },
            inverse_kind="pg_native_restore",
        )
        episodes[generation] = {
            **identity,
            "generation": generation,
            "forward_payload": dict(gen["forward_payload"]),
            "restore_payload": dict(gen["restore_payload"]),
            **_fixture_meta(),
        }

    current = dict(seed["current_target"])
    owner_version = int(current["owner_effect_version"])
    if target_mutation == "same_id_different_version":
        owner_version = 99
    if target_mutation != "missing":
        write_target(
            fixture_conn,
            stable_key,
            current["owner_effect_id"],
            owner_version,
            dict(current["payload"]),
            int(current["target_version"]),
        )

    return {
        "fixture_id": entry["fixture_id"],
        "fiber_id": fiber,
        "stable_key": stable_key,
        "episodes": episodes,
        "current_target": {
            "target_key": stable_key,
            "owner_effect_id": current["owner_effect_id"],
            "owner_effect_version": owner_version,
            "payload": dict(current["payload"]),
            "target_version": int(current["target_version"]),
            "present": target_mutation != "missing",
            **_fixture_meta(),
        },
        "target_mutation": target_mutation,
        **_fixture_meta(),
    }


def seed_partial_domain_fixture(fixture_conn: Any, *, variant: Literal["missing_key", "mismatched_key"]) -> dict[str, Any]:
    """Seed one two-key inverse where exactly one key is absent or mismatched."""
    if variant not in {"missing_key", "mismatched_key"}:
        raise ValueError(f"unsupported partial-domain variant {variant!r}")
    fixture_id = "abc-partial-domain-missing-key" if variant == "missing_key" else "abc-partial-domain-mismatched-key"
    entry = catalog_entry(fixture_id)
    seed = entry["identity_seed"]
    keys = sorted(seed["target_keys"])
    fiber = seed["fiber"]
    episode = seed["episode"]
    effect_id = seed["effect_id"]
    effect_version = int(seed["effect_version"])
    seq = int(seed["inverse_seq"])

    seed_episode(
        fixture_conn,
        fiber,
        episode,
        state="Unloading",
        retire_requested=True,
        sealed=True,
        committed_view_digest="cv-w5-abc-partial",
        episode_version=effect_version,
    )
    input_hash, descriptor_digest, observed_domain_digest = inverse_identity(
        fiber, episode, seq, effect_id, effect_version, keys
    )
    write_inverse(
        fixture_conn,
        fiber,
        episode,
        seq,
        effect_id,
        effect_version,
        keys,
        {
            key: restore_piece("eBefore-w5-abc-partial", 1, 0, {"state": "before", "key": key})
            for key in keys
        },
        inverse_kind="pg_native_restore",
    )

    first, second = keys
    write_target(fixture_conn, first, effect_id, effect_version, {"state": "match-a"}, 4)
    if variant == "mismatched_key":
        write_target(fixture_conn, second, "eOther-w5-abc-partial", effect_version, {"state": "mismatch-b"}, 4)

    return {
        "fixture_id": fixture_id,
        "variant": variant,
        "fiber_id": fiber,
        "episode_id": episode,
        "seq": seq,
        "effect_id": effect_id,
        "effect_version": effect_version,
        "target_keys": keys,
        "input_hash": input_hash,
        "descriptor_digest": descriptor_digest,
        "observed_domain_digest": observed_domain_digest,
        "expected_failure_key": second,
        **_fixture_meta(),
    }


def seed_external_compensation_fixture(
    fixture_conn: Any,
    stem: str,
    *,
    episode_state: str = "Unloading",
    retire_requested: bool = True,
    sealed: bool = True,
    target_present: bool = True,
    owner_version: int = 1,
    seq: int = 1,
) -> dict[str, Any]:
    """Seed one deterministic single-key ``external_fake`` inverse fixture."""
    if not stem or any(ch.isspace() for ch in stem):
        raise ValueError("compensation fixture stem must be nonempty and whitespace-free")
    seq = int(seq)
    if seq <= 0:
        raise ValueError("compensation inverse seq must be positive")
    fiber = f"F-w5b-{stem}"
    episode = f"epX-w5b-{stem}"
    key = f"K/w5b/{stem}"
    effect_id = f"eX-w5b-{stem}"
    effect_version = 1
    seed_episode(
        fixture_conn,
        fiber,
        episode,
        state=episode_state,
        retire_requested=retire_requested,
        sealed=sealed,
        committed_view_digest=f"cv-w5b-{stem}",
        episode_version=1,
    )
    if target_present:
        write_target(
            fixture_conn,
            key,
            effect_id,
            owner_version,
            {"state": "current", "stem": stem},
            owner_version,
        )
    input_hash, descriptor_digest, observed_domain_digest = inverse_identity(
        fiber, episode, seq, effect_id, effect_version, [key]
    )
    write_inverse(
        fixture_conn,
        fiber,
        episode,
        seq,
        effect_id,
        effect_version,
        [key],
        {key: restore_piece("eBefore-" + stem, 1, 0, {"state": "before", "stem": stem})},
        inverse_kind="external_fake",
    )
    return {
        "fixture_id": f"compensation-{stem}",
        "fiber_id": fiber,
        "episode_id": episode,
        "key": key,
        "seq": seq,
        "effect_id": effect_id,
        "effect_version": effect_version,
        "input_hash": input_hash,
        "descriptor_digest": descriptor_digest,
        "observed_domain_digest": observed_domain_digest,
        "execution_id": f"exec-w5b-{stem}",
        "attempt": 1,
        "idempotency_key": f"idem-w5b-{stem}",
        "fencing_token": 1,
        "external_condition_id": f"cond-w5b-{stem}",
        "episode_state": episode_state,
        "sealed": sealed,
        **_fixture_meta(),
    }


def seed_pg_native_suffix_inverse(fixture_conn: Any, compensation_spec: dict[str, Any]) -> dict[str, Any]:
    """Seed a lower-seq PG-native positional suffix for a compensation inverse.

    Inverse consumption is positional in seq-DESC order.  Callers therefore use
    a higher-seq ``external_fake`` inverse as position 1 and this lower-seq
    PG-native inverse as position 2.  The row is a valid pending input, not a
    runtime write: if the positional/debt guards did not block it, the ordinary
    ``RetirementTx`` probe would be physically able to consume it.
    """
    compensation_seq = int(compensation_spec["seq"])
    if compensation_seq < 2:
        raise ValueError("a positional suffix requires the compensation/debt inverse to use seq >= 2")
    suffix_seq = compensation_seq - 1
    fiber = compensation_spec["fiber_id"]
    episode = compensation_spec["episode_id"]
    key = compensation_spec["key"] + "/suffix"
    effect_id = compensation_spec["effect_id"] + "-suffix"
    effect_version = int(compensation_spec["effect_version"])
    write_target(
        fixture_conn,
        key,
        effect_id,
        effect_version,
        {"state": "current-suffix", "for_inverse_seq": suffix_seq},
        effect_version,
    )
    input_hash, descriptor_digest, observed_domain_digest = inverse_identity(
        fiber, episode, suffix_seq, effect_id, effect_version, [key]
    )
    write_inverse(
        fixture_conn,
        fiber,
        episode,
        suffix_seq,
        effect_id,
        effect_version,
        [key],
        {
            key: restore_piece(
                "eBefore-" + compensation_spec["fixture_id"] + "-suffix",
                1,
                0,
                {"state": "before-suffix", "for_inverse_seq": suffix_seq},
            )
        },
        inverse_kind="pg_native_restore",
    )
    return {
        "fixture_id": compensation_spec["fixture_id"] + "-pg-native-positional-suffix",
        "fiber_id": fiber,
        "episode_id": episode,
        "key": key,
        "seq": suffix_seq,
        "effect_id": effect_id,
        "effect_version": effect_version,
        "input_hash": input_hash,
        "descriptor_digest": descriptor_digest,
        "observed_domain_digest": observed_domain_digest,
        "inverse_kind": "pg_native_restore",
        "positional_construction": {
            "consumption_order": "seq DESC positional prefix",
            "debt_inverse_seq": compensation_seq,
            "debt_inverse_position": 1,
            "suffix_inverse_seq": suffix_seq,
            "suffix_inverse_position": 2,
        },
        **_fixture_meta(),
    }


def inject_active_acquisition_intent(fixture_conn: Any, spec: dict[str, Any], *, suffix: str = "active") -> dict[str, Any]:
    """Inject a fixture-only active acquisition intent for seal/defer scan inputs."""
    execution_id = f"fxacq-{spec['fiber_id']}-{suffix}"
    result = write_acquire_intent(
        fixture_conn,
        spec["fiber_id"],
        spec["episode_id"],
        execution_id=execution_id,
        status="dispatched",
    )
    return {
        "execution_id": execution_id,
        "attempt": 1,
        "status": "dispatched",
        "fixture_result": result,
        **_fixture_meta(),
    }


def seed_teardown_pin_fixture(
    fixture_conn: Any,
    *,
    provider_fiber: str,
    provider_episode: str,
    key: str,
    pin_id: str,
    relied: bool = True,
    pinned_payload: Any = None,
) -> dict[str, Any]:
    """Seed one scratch-only PinC/rely carrier for Lane C reader/race probes."""
    write_pinc_rely(
        fixture_conn,
        pin_id=pin_id,
        provider_fiber=provider_fiber,
        provider_episode=provider_episode,
        key=key,
        relied=relied,
        status="valid",
        pinned_payload={"state": "pinned", "key": key} if pinned_payload is None else pinned_payload,
        contract_digest="contract-w5b-fixture",
        pinned_digest="pin-digest-w5b-fixture",
    )
    return {
        "pin_id": pin_id,
        "provider_fiber": provider_fiber,
        "provider_episode": provider_episode,
        "key": key,
        "relied": relied,
        "contract_digest": "contract-w5b-fixture",
        "pinned_digest": "pin-digest-w5b-fixture",
        **_fixture_meta(),
    }
